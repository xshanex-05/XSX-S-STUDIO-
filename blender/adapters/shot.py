"""Compose every pure-python system into one shot sample.

A scene builder should not have to know that the clip engine, the
hand, the cloth bake and the lighting timeline each keep their own
clock.  :class:`ShotSampler` holds whichever systems a shot uses
(all optional, all explicit) and ``sample(t)`` returns one
:class:`ShotSample` of contracts on a shared frame/time.

Composition order and conflict rules (fixed, documented):
  character motion (base body) -> clip pose (overrides by name)
  -> IK targets (solved from authored targets, not from the pose)
  -> hand grip (a prop-grab event in the sampled interval beats
     the grip function: the event is the performance)
  -> facial / cloth / hair / weather / particles / lighting /
     camera, each sampled on the same t, held to the pose rate
     when stop-motion timing is on.

State: sampling is scrub-safe.  Cloth/hair/weather particles come
from bakes, the hand from a grip function or an event, facial from
timed keys -- nothing here advances hidden state between samples,
so frame 40 sampled before frame 4 is identical either way.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from animation.character_motion import character_motion_at
from animation.stop_motion import (
    ImperfectionEngine, apply_imperfection, profile_for_fps,
    quantize_time,
)

from .camera import sample_camera_stop_motion, sample_camera_trajectory
from .contracts import PoseFrame, SpaceMapping
from .environment import sample_weather_particles, weather_contract_at
from .facial import facial_contract_at
from .ik_hand import (
    PROP_EVENT_NAMES, PROP_RELEASE_NAMES, grip_contract,
    grip_from_event, solve_foot_target, solve_hand_target,
)
from .lighting import lighting_contract_at
from .physics import cloth_frame_at, hair_frame_at
from .pose import (
    clip_events, frame_timing, imperfection_to_transform,
    motion_state_to_frame, pose_to_frame,
)

__all__ = ["ShotSample", "ShotSampler"]


@dataclass(frozen=True)
class ShotSample:
    time: float
    frame: int
    timing: object = None            # FrameTiming | None
    pose: PoseFrame = None
    ik: tuple = ()                   # IKTargetContract...
    hand: object = None              # HandGripContract | None
    facial: object = None            # FacialReplacementContract
    cloth: object = None             # PointFrameContract
    hair: object = None              # HairFrameContract
    weather: object = None           # WeatherContract
    particles: object = None         # ParticleFrameContract
    lighting: object = None          # LightingFrameContract
    camera: object = None            # CameraContract
    registration: object = None      # Transform (imperfection)
    exposure: float = 1.0

    @property
    def events(self):
        return self.pose.events if self.pose is not None else ()

    def to_dict(self):
        def dump(value):
            return None if value is None else value.to_dict()
        return {
            "time": self.time, "frame": self.frame,
            "timing": dump(self.timing), "pose": dump(self.pose),
            "ik": [item.to_dict() for item in self.ik],
            "hand": dump(self.hand), "facial": dump(self.facial),
            "cloth": dump(self.cloth), "hair": dump(self.hair),
            "weather": dump(self.weather),
            "particles": dump(self.particles),
            "lighting": dump(self.lighting),
            "camera": dump(self.camera),
            "registration": dump(self.registration),
            "exposure": self.exposure,
        }


class ShotSampler:
    """All systems optional; pass only what the shot uses.

    pose_source     Clip, ClipEngine, or callable t -> pose dict
    motion_phase    callable t -> walk phase, or a float phase;
                    motion_amplitude float or callable t -> float
    hand_ik         dict(shoulder=, target=|target_fn=,
                    upper_arm=, forearm=, name=, side=)
    foot_ik         dict(hip=, target=|target_fn=, thigh=, shin=)
    grip            float amount or callable t -> amount
    facial          dict of facial_state_at kwargs, or callable
                    t -> FacialReplacementContract
    cloth_bake / hair_bake   bakes from physics adapters' inputs
    weather         WeatherSystem; weather_particles=(duration,
                    seed) pre-bakes its particle frames
    lighting        [(time, preset_name), ...] timeline
    camera          (CameraState, [CameraMove, ...])
    stop_motion     pose fps (12/15/18) or None for smooth;
                    imperfection an ImperfectionEngine or None
    """

    def __init__(self, pose_source=None, motion_phase=None,
                 motion_amplitude=1.0, hand_ik=None, foot_ik=None,
                 grip=None, facial=None, cloth_bake=None,
                 cloth_name="cloth", cloth_pinned=(),
                 hair_bake=None, weather=None,
                 weather_particles=None, lighting=None,
                 camera=None, mapping=None, output_fps=24.0,
                 frame_start=0, stop_motion=None,
                 imperfection=None, channel_map=None):
        self.pose_source = pose_source
        self.motion_phase = motion_phase
        self.motion_amplitude = motion_amplitude
        self.hand_ik = hand_ik
        self.foot_ik = foot_ik
        self.grip = grip
        self.facial = facial
        self.cloth_bake = cloth_bake
        self.cloth_name = cloth_name
        self.cloth_pinned = tuple(cloth_pinned)
        self.hair_bake = hair_bake
        self.weather = weather
        self.lighting = lighting
        self.camera = camera
        self.mapping = mapping or SpaceMapping()
        self.output_fps = float(output_fps)
        if self.output_fps <= 0:
            raise ValueError("output_fps must be > 0")
        self.frame_start = int(frame_start)
        self.profile = (profile_for_fps(stop_motion)
                        if stop_motion is not None else None)
        if imperfection is not None and not isinstance(
                imperfection, ImperfectionEngine):
            raise TypeError("imperfection must be an "
                            "ImperfectionEngine")
        self.imperfection = imperfection
        self.channel_map = channel_map
        self._particle_frames = None
        if weather is not None and weather_particles is not None:
            duration, seed = weather_particles
            frames, _weather = sample_weather_particles(
                weather, duration, fps=self.output_fps, seed=seed,
                mapping=self.mapping, frame_start=self.frame_start)
            self._particle_frames = frames

    # -- helpers ---------------------------------------------------
    def _frame(self, t):
        return self.frame_start + int(
            math.floor(t * self.output_fps + 1e-9))

    def _held_time(self, t):
        if self.profile is None:
            return t
        return quantize_time(t, self.profile)

    @staticmethod
    def _resolve(value, t):
        return value(t) if callable(value) else value

    def _pose(self, t, pose_t, previous_t, frame, event_until=None):
        transforms = {}
        scalars = {}
        label = ""
        if self.motion_phase is not None:
            phase = self._resolve(self.motion_phase, pose_t)
            amplitude = self._resolve(self.motion_amplitude, pose_t)
            state = character_motion_at(phase, amplitude=amplitude,
                                        t=pose_t)
            motion = motion_state_to_frame(
                state, pose_t, frame=frame, mapping=self.mapping)
            transforms.update(motion.transform_dict())
            scalars.update(motion.scalar_dict())
            label = motion.label
        events = ()
        if self.pose_source is not None:
            source = self.pose_source
            if callable(source) and not hasattr(source, "sample"):
                pose = source(pose_t)
            else:
                pose = source.sample(pose_t)
                if event_until is not None and event_until > t:
                    # frame interval [t, event_until): an event on
                    # the frame's first instant belongs to this frame
                    events = clip_events(
                        source, t, event_until, fps=self.output_fps,
                        frame_start=self.frame_start)
                elif previous_t is not None and previous_t < t:
                    events = clip_events(
                        source, previous_t, t, fps=self.output_fps,
                        frame_start=self.frame_start)
            if self.imperfection is not None \
                    and self.profile is not None:
                pose_index = int(math.floor(
                    pose_t * self.profile.pose_fps + 1e-9))
                imp = self.imperfection.for_pose(pose_index,
                                                 pose.keys())
                pose = apply_imperfection(pose, imp)
            clip_frame = pose_to_frame(
                pose, pose_t, frame=frame, mapping=self.mapping,
                channel_map=self.channel_map, events=events)
            transforms.update(clip_frame.transform_dict())
            scalars.update(clip_frame.scalar_dict())
            label = clip_frame.label or label
        return PoseFrame(time=t, frame=frame,
                         transforms=tuple(transforms.values()),
                         scalars=scalars, events=events,
                         label=label)

    def _ik(self, pose_t, frame):
        out = []
        if self.hand_ik:
            spec = dict(self.hand_ik)
            spec.pop("side", None)
            target = spec.pop("target", None)
            target_fn = spec.pop("target_fn", None)
            if target_fn is not None:
                target = target_fn(pose_t)
            out.append(solve_hand_target(
                spec.pop("shoulder"), target,
                spec.pop("upper_arm"), spec.pop("forearm"),
                mapping=self.mapping, frame=frame, time=pose_t,
                **spec))
        if self.foot_ik:
            spec = dict(self.foot_ik)
            spec.pop("side", None)
            target = spec.pop("target", None)
            target_fn = spec.pop("target_fn", None)
            if target_fn is not None:
                target = target_fn(pose_t)
            out.append(solve_foot_target(
                spec.pop("hip"), target, spec.pop("thigh"),
                spec.pop("shin"), mapping=self.mapping, frame=frame,
                time=pose_t, **spec))
        return tuple(out)

    def _hand(self, t, pose_t, frame, events):
        side = "R"
        if self.hand_ik:
            side = self.hand_ik.get("side", side)
        # A grab latches: the latest prop event at or before t
        # owns the hand until a release.  Looking it up from the
        # clip (instead of remembering state) keeps sampling
        # scrub-safe -- frame 40 before frame 4 agrees either way.
        latest = None
        source = self.pose_source
        if source is not None and hasattr(source, "events_between"):
            try:
                crossed = clip_events(source, 0.0, t + 1e-9,
                                      fps=self.output_fps,
                                      frame_start=self.frame_start)
            except (TypeError, ValueError):
                crossed = ()
            for event in crossed:
                if event.name in PROP_EVENT_NAMES \
                        + PROP_RELEASE_NAMES:
                    latest = event
        for event in events:
            if event.name in PROP_EVENT_NAMES + PROP_RELEASE_NAMES:
                latest = event
        if latest is not None \
                and latest.name not in PROP_RELEASE_NAMES:
            grip = grip_from_event(latest, side=side, frame=frame,
                                   time=pose_t)
            if grip is not None:
                return grip
        # after a release (or with no prop event) the authored
        # grip function owns the hand again
        if self.grip is None:
            return None
        amount = self._resolve(self.grip, pose_t)
        return grip_contract(amount, side=side, frame=frame,
                             time=pose_t)

    # -- main --------------------------------------------------------
    def sample(self, t, previous_t=None, event_until=None):
        """Sample every system at ``t`` seconds.

        Events: pass ``previous_t`` for the interval
        [previous_t, t) when chaining continuous samples, or
        ``event_until`` for the frame interval [t, event_until)
        when sampling frames.  Either way each event fires on
        exactly one chained sample."""
        if t < 0:
            raise ValueError("time must be >= 0")
        frame = self._frame(t)
        pose_t = self._held_time(t)
        timing = None
        registration = None
        exposure = 1.0
        if self.profile is not None:
            timing = frame_timing(frame - self.frame_start,
                                  self.profile, self.output_fps)
            if self.imperfection is not None:
                imp = self.imperfection.for_pose(timing.pose_index)
                registration = imperfection_to_transform(
                    imp, frame=frame, time=t, mapping=self.mapping)
                exposure = imp.exposure
        pose = self._pose(t, pose_t, previous_t, frame,
                          event_until=event_until)
        ik = self._ik(pose_t, frame)
        hand = self._hand(t, pose_t, frame, pose.events)
        facial = None
        if self.facial is not None:
            if callable(self.facial):
                facial = self.facial(pose_t)
            else:
                facial = facial_contract_at(pose_t, frame=frame,
                                            **self.facial)
        held = self.profile is not None
        hold_fps = self.profile.pose_fps if held else 12.0
        cloth = None
        if self.cloth_bake is not None:
            cloth = cloth_frame_at(
                self.cloth_bake, t, name=self.cloth_name,
                mapping=self.mapping, pinned=self.cloth_pinned,
                held=held, hold_fps=hold_fps, fps=self.output_fps,
                frame_start=self.frame_start)
        hair = None
        if self.hair_bake is not None:
            hair = hair_frame_at(
                self.hair_bake, t, mapping=self.mapping, held=held,
                hold_fps=hold_fps, fps=self.output_fps,
                frame_start=self.frame_start)
        # Hold policy (v3): EVERY animated system samples pose_t in
        # stop-motion mode -- weather, particles and lighting too.
        # Sampling them at output t leaked smooth subframe motion
        # into held poses.  Particle bake index derives from pose_t
        # so both output frames of a held pose show identical data.
        weather = None
        particles = None
        if self.weather is not None:
            weather = weather_contract_at(self.weather, pose_t,
                                          mapping=self.mapping,
                                          frame=frame)
            if self._particle_frames is not None:
                index = min(int(math.floor(
                    pose_t * self.output_fps + 1e-9)),
                    len(self._particle_frames) - 1)
                particles = self._particle_frames[max(index, 0)]
        lighting = None
        if self.lighting is not None:
            lighting = lighting_contract_at(
                self.lighting, pose_t, fps=self.output_fps,
                frame_start=self.frame_start, weather=weather)
        camera = None
        if self.camera is not None:
            state, moves = self.camera
            if held:
                # hold_frames=1 at the pose rate: the held step is
                # exactly one pose duration at any pose rate
                # (12/15/18), matching the body's holds
                camera = sample_camera_stop_motion(
                    state, moves, t, fps=self.output_fps,
                    frame_start=self.frame_start,
                    pose_fps=self.profile.pose_fps, hold_frames=1)
            else:
                camera = sample_camera_trajectory(
                    state, moves, t, fps=self.output_fps,
                    frame_start=self.frame_start)
        return ShotSample(
            time=t, frame=frame, timing=timing, pose=pose, ik=ik,
            hand=hand, facial=facial, cloth=cloth, hair=hair,
            weather=weather, particles=particles,
            lighting=lighting, camera=camera,
            registration=registration, exposure=exposure)

    def sample_frame(self, output_frame):
        """Sample by output frame number, with the event interval
        covering exactly that frame."""
        if isinstance(output_frame, bool) \
                or not isinstance(output_frame, int) \
                or output_frame < 0:
            raise ValueError("output_frame must be an int >= 0")
        t = output_frame / self.output_fps
        return self.sample(t, event_until=t + 1.0 / self.output_fps)

    def sample_range(self, duration, fps=None):
        """Every frame of a duration, events chained frame to
        frame (each event fires on exactly one sample)."""
        rate = fps or self.output_fps
        count = int(round(duration * rate)) + 1
        return tuple(
            self.sample(i / rate, event_until=(i + 1) / rate)
            for i in range(count))
