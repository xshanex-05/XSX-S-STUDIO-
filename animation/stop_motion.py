"""Stop-motion timing and imperfection (pure Python, no
Blender).

Two jobs:

1. Timing.  Authored motion is quantised to a pose rate --
   12 / 15 / 18 poses per second, or "on twos" / "on ones"
   relative to an output frame rate -- and each pose is HELD
   for whole output frames.  The mapping never drops a pose:
   when the pose rate does not divide the output rate (15
   poses into 24 fps), hold lengths alternate 2,1,2,1... by
   a Bresenham distribution instead of skipping poses to
   keep a constant hold.  If the output rate is lower than
   the pose rate the schedule refuses rather than silently
   dropping authored poses.

2. Imperfection.  Real stop motion is alive because no two
   poses sit exactly where the animator intended: tiny
   registration shifts, rotation settling, exposure flicker.
   ``ImperfectionEngine`` generates those offsets
   deterministically from (project, shot, pose index) --
   seeded by SHA-256, never by salted hash() or wall-clock
   RNG -- so a re-render, a different machine, or a resumed
   batch produces the identical performance.  Quality
   profiles (classic / refined / hybrid) scale how handmade
   it feels; hybrid keeps the body refined while secondary
   elements (coat, scarf, hair) stay classic-loose, which is
   where the handmade read mostly lives.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from animation.clip_engine import channel_group, validate_pose
from animation.curves import clamp, value_noise_1d

__all__ = [
    "StopMotionProfile", "FPS_PROFILES", "profile_for_fps",
    "hold_profile", "FrameMapping", "pose_index_at_time",
    "quantize_time", "frame_schedule", "pose_frame_ranges",
    "allocate_holds",
    "QualityProfile", "QUALITY_PROFILES", "quality_profile",
    "Imperfection", "ImperfectionEngine", "apply_imperfection",
    "StopMotionSampler",
]

POSE_RATES = (12, 15, 18)


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite")
    return out


def _positive_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int) \
            or value < 1:
        raise ValueError(f"{name} must be an int >= 1")
    return value


# ---------------------------------------------------------------- profiles

@dataclass(frozen=True)
class StopMotionProfile:
    """A pose rate.  ``pose_fps`` authored poses per second;
    at output rate R each pose holds R/pose_fps frames on
    average (exactly 2 for 12-into-24, the classic twos)."""
    name: str
    pose_fps: float

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise TypeError("profile name must be a non-empty string")
        fps = _finite(self.pose_fps, "pose_fps")
        if fps <= 0:
            raise ValueError("pose_fps must be > 0")
        object.__setattr__(self, "pose_fps", fps)

    @property
    def pose_duration(self):
        return 1.0 / self.pose_fps

    def hold_frames(self, output_fps):
        """Average output frames per pose (may be fractional;
        the schedule distributes whole frames around it)."""
        output_fps = _finite(output_fps, "output_fps")
        if output_fps <= 0:
            raise ValueError("output_fps must be > 0")
        return output_fps / self.pose_fps


FPS_PROFILES = {
    12: StopMotionProfile("classic-12", 12),
    15: StopMotionProfile("standard-15", 15),
    18: StopMotionProfile("smooth-18", 18),
}


def profile_for_fps(pose_fps):
    """The named 12/15/18 profile, or a custom profile for
    any other positive rate (named by its rate)."""
    fps = _finite(pose_fps, "pose_fps")
    if fps <= 0:
        raise ValueError("pose_fps must be > 0")
    for rate, profile in FPS_PROFILES.items():
        if fps == rate:
            return profile
    return StopMotionProfile(f"custom-{fps:g}", fps)


def _as_profile(profile):
    if isinstance(profile, StopMotionProfile):
        return profile
    if isinstance(profile, (int, float)) \
            and not isinstance(profile, bool):
        return profile_for_fps(profile)
    if isinstance(profile, str):
        for p in FPS_PROFILES.values():
            if profile.lower() in (p.name, str(int(p.pose_fps))):
                return p
        raise ValueError(f"unknown stop-motion profile "
                         f"{profile!r}; known: 12, 15, 18")
    raise TypeError("profile must be a StopMotionProfile, "
                    "a pose rate, or a profile name")


def hold_profile(hold, output_fps=24):
    """Profile from a hold count: on ones (hold=1), twos
    (hold=2), threes... at the given output rate.  On twos at
    24 fps is the 12 pose-fps classic profile."""
    hold = _positive_int(hold, "hold")
    output_fps = _finite(output_fps, "output_fps")
    if output_fps <= 0:
        raise ValueError("output_fps must be > 0")
    names = {1: "ones", 2: "twos", 3: "threes", 4: "fours"}
    name = names.get(hold, f"hold-{hold}")
    return StopMotionProfile(f"{name}@{output_fps:g}",
                             output_fps / hold)


# ----------------------------------------------------------------- mapping

def pose_index_at_time(time, profile):
    """Which authored pose is on screen at ``time`` seconds.
    Pose i covers [i/pose_fps, (i+1)/pose_fps)."""
    profile = _as_profile(profile)
    time = _finite(time, "time")
    if time < 0:
        raise ValueError("time must be >= 0")
    return int(math.floor(time * profile.pose_fps + 1e-9))


def quantize_time(time, profile):
    """Snap a continuous time to the start of its held pose:
    the time the pose was authored/sampled at.  Sampling a
    clip at quantize_time(t) is what makes the pose hold."""
    profile = _as_profile(profile)
    return pose_index_at_time(time, profile) / profile.pose_fps


@dataclass(frozen=True)
class FrameMapping:
    """One output frame: which pose it shows and that pose's
    authored time.  Consecutive frames sharing a pose_index
    are the hold."""
    output_frame: int
    pose_index: int
    pose_time: float
    output_fps: float

    @property
    def output_time(self):
        return self.output_frame / self.output_fps


def frame_schedule(duration, profile, output_fps=24):
    """Map every output frame of a ``duration``-second shot
    to its held pose.

    No pose is dropped: output_fps must be >= pose_fps (each
    pose gets at least one frame), and pose indices advance
    by at most one per frame.  Holds distribute evenly --
    15-into-24 alternates 2,1,2,1 frames rather than holding
    2 and skipping every fifth pose.
    """
    profile = _as_profile(profile)
    duration = _finite(duration, "duration")
    output_fps = _finite(output_fps, "output_fps")
    if duration < 0:
        raise ValueError("duration must be >= 0")
    if output_fps <= 0:
        raise ValueError("output_fps must be > 0")
    if output_fps < profile.pose_fps:
        raise ValueError(
            f"output {output_fps:g} fps cannot show "
            f"{profile.pose_fps:g} poses/sec without dropping "
            f"poses; raise output_fps or lower the pose rate")
    frame_count = int(math.ceil(duration * output_fps - 1e-9))
    schedule = []
    for frame in range(frame_count):
        pose = int(math.floor(
            frame * profile.pose_fps / output_fps + 1e-9))
        schedule.append(FrameMapping(
            frame, pose, pose / profile.pose_fps, output_fps))
    return schedule


def pose_frame_ranges(pose_count, profile, output_fps=24):
    """[(pose_index, first_frame, frame_count)] for
    ``pose_count`` authored poses.  Every pose appears with
    frame_count >= 1 -- the no-dropped-poses guarantee in
    range form, for renderers that iterate poses."""
    pose_count = _positive_int(pose_count, "pose_count")
    profile = _as_profile(profile)
    duration = pose_count / profile.pose_fps
    schedule = frame_schedule(duration, profile, output_fps)
    ranges = []
    for mapping in schedule:
        if ranges and ranges[-1][0] == mapping.pose_index:
            idx, first, count = ranges[-1]
            ranges[-1] = (idx, first, count + 1)
        else:
            ranges.append((mapping.pose_index,
                           mapping.output_frame, 1))
    if len(ranges) != pose_count:      # defensive; see schedule
        raise AssertionError("schedule dropped a pose")
    return ranges


def allocate_holds(pose_count, total_frames):
    """Distribute ``total_frames`` output frames over
    ``pose_count`` poses as evenly as possible (Bresenham):
    every pose gets >= 1 frame, holds differ by at most one.
    Refuses total_frames < pose_count -- that would drop
    poses, which is a timing decision for the animator, not
    something to do silently."""
    pose_count = _positive_int(pose_count, "pose_count")
    total_frames = _positive_int(total_frames, "total_frames")
    if total_frames < pose_count:
        raise ValueError(
            f"{total_frames} frames cannot show {pose_count} "
            f"poses without dropping some")
    holds = []
    for i in range(pose_count):
        start = round(i * total_frames / pose_count)
        end = round((i + 1) * total_frames / pose_count)
        holds.append(end - start)
    return holds


# ------------------------------------------------------------- imperfection

@dataclass(frozen=True)
class QualityProfile:
    """How handmade the imperfection feels.  Amplitudes are
    peak offsets: position in pose units (metres-ish, matched
    to channel scale), rotation in degrees, scale as a
    fraction, exposure as a brightness fraction, timing as
    seconds of pose-boundary jitter.  ``group_scale`` feathers
    by channel group (face usually wants less than coat)."""
    name: str
    position: float
    rotation: float
    scale: float
    exposure: float
    timing: float
    correlation: float          # poses over which noise drifts
    group_scale: dict = field(default_factory=dict)

    def __post_init__(self):
        for name in ("position", "rotation", "scale",
                     "exposure", "timing"):
            value = _finite(getattr(self, name), name)
            if value < 0:
                raise ValueError(f"{name} amplitude must be >= 0")
            object.__setattr__(self, name, value)
        correlation = _finite(self.correlation, "correlation")
        if correlation <= 0:
            raise ValueError("correlation must be > 0")
        object.__setattr__(self, "correlation", correlation)
        object.__setattr__(self, "group_scale", {
            str(k): clamp(_finite(v, "group_scale"), 0.0, 4.0)
            for k, v in dict(self.group_scale).items()})


QUALITY_PROFILES = {
    # Handmade clay: visible registration wander, the pose
    # never quite repeats, exposure breathes.
    "classic": QualityProfile(
        "classic", position=0.012, rotation=0.9, scale=0.008,
        exposure=0.035, timing=0.006, correlation=2.5,
        group_scale={"face": 0.55, "secondary": 1.35,
                     "upper": 1.0, "lower": 0.8, "full": 1.0}),
    # Replacement / printed parts: same life, a third of the
    # wander; reads as premium stop motion, not CG.
    "refined": QualityProfile(
        "refined", position=0.004, rotation=0.3, scale=0.003,
        exposure=0.012, timing=0.002, correlation=3.5,
        group_scale={"face": 0.4, "secondary": 1.1,
                     "upper": 0.85, "lower": 0.7, "full": 0.85}),
    # Body refined, secondary classic: the coat/scarf/hair
    # carry the handmade read while the performance stays
    # clean -- the XSX house style for hero shots.
    "hybrid": QualityProfile(
        "hybrid", position=0.006, rotation=0.45, scale=0.004,
        exposure=0.018, timing=0.003, correlation=3.0,
        group_scale={"face": 0.35, "secondary": 1.8,
                     "upper": 0.7, "lower": 0.6, "full": 0.8}),
}


def quality_profile(name):
    if isinstance(name, QualityProfile):
        return name
    if not isinstance(name, str) or name.lower() not in QUALITY_PROFILES:
        raise ValueError(f"unknown quality profile {name!r}; "
                         f"known: {sorted(QUALITY_PROFILES)}")
    return QUALITY_PROFILES[name.lower()]


@dataclass(frozen=True)
class Imperfection:
    """Offsets for one held pose.  All zero = the authored
    pose exactly (quality amplitudes of 0, or scale=0)."""
    pose_index: int
    dx: float = 0.0
    dy: float = 0.0
    rotation_deg: float = 0.0
    scale: float = 1.0
    exposure: float = 1.0
    timing_offset: float = 0.0
    channel_offsets: dict = field(default_factory=dict)


class ImperfectionEngine:
    """Deterministic per-pose imperfection, seeded by
    (project, shot, pose index).

    The same triple always yields the same offsets -- across
    runs, machines and render resumes -- while a different
    shot or project re-rolls the performance.  Offsets are
    value-noise over pose index (correlation length from the
    quality profile), so consecutive poses drift like a real
    animator's hands instead of teleporting: the wander is
    smooth at pose rate, which is exactly the stop-motion
    boil.  ``scale`` is a master multiplier (0 = clean).
    """

    def __init__(self, project="xsx", shot="shot-01",
                 quality="hybrid", scale=1.0):
        if not isinstance(project, str) or not project:
            raise TypeError("project must be a non-empty string")
        if not isinstance(shot, str) or not shot:
            raise TypeError("shot must be a non-empty string")
        self.project = project
        self.shot = shot
        self.quality = quality_profile(quality)
        scale = _finite(scale, "scale")
        if scale < 0:
            raise ValueError("scale must be >= 0")
        self.scale = scale

    @property
    def seed(self):
        return f"{self.project}\x1f{self.shot}"

    def _noise(self, channel, pose_index):
        """Correlated -1..1 noise for one channel at a pose."""
        q = self.quality
        return value_noise_1d(
            pose_index / q.correlation,
            seed=f"{self.seed}\x1f{channel}")

    def for_pose(self, pose_index, channels=()):
        """Imperfection for ``pose_index``; ``channels`` names
        pose channels to also receive per-channel offsets
        (scaled by their group's quality multiplier)."""
        if isinstance(pose_index, bool) \
                or not isinstance(pose_index, int) or pose_index < 0:
            raise ValueError("pose_index must be an int >= 0")
        q, s = self.quality, self.scale
        offsets = {}
        for channel in channels:
            group = channel_group(channel)
            group_scale = q.group_scale.get(group, 1.0)
            offsets[channel] = (self._noise(channel, pose_index)
                                * self._channel_amplitude(channel)
                                * group_scale * s)
        return Imperfection(
            pose_index=pose_index,
            dx=self._noise("registration.x", pose_index)
               * q.position * s,
            dy=self._noise("registration.y", pose_index)
               * q.position * s,
            rotation_deg=self._noise("registration.rot", pose_index)
                         * q.rotation * s,
            scale=1.0 + self._noise("registration.scale", pose_index)
                  * q.scale * s,
            exposure=1.0 + self._noise("exposure", pose_index)
                     * q.exposure * s,
            timing_offset=self._noise("timing", pose_index)
                          * q.timing * s,
            channel_offsets=offsets)

    @staticmethod
    def _channel_amplitude(channel):
        """Peak offset by channel kind: rotations are degrees,
        0..1 face/weight channels move a little, positions
        move in pose units."""
        low = channel.lower()
        if any(tok in low for tok in ("rot", "yaw", "pitch",
                                      "roll", "lean", "twist",
                                      "raise", "elbow", "angle")):
            return 0.6                  # degrees
        if any(tok in low for tok in ("blink", "grip", "weight",
                                      "hold", "viseme", "gaze")):
            return 0.02                 # 0..1 channels
        return 0.008                    # positions / misc

    def jittered_pose_time(self, pose_index, profile):
        """Authored sample time for a pose, nudged by the
        timing imperfection but kept inside the pose's own
        interval [start, start + half duration): a nudge
        across the start boundary would sample the previous
        pose, changing which pose this is."""
        profile = _as_profile(profile)
        base = pose_index / profile.pose_fps
        offset = self.for_pose(pose_index).timing_offset
        half = 0.5 / profile.pose_fps
        return base + clamp(offset, 0.0, half)


def apply_imperfection(pose, imperfection):
    """Return a new pose dict with per-channel offsets added
    to scalar channels.  Registration/exposure/scale stay on
    the Imperfection for the caller (they belong to the
    camera/composite, not the rig); tuple channels are
    skipped -- author scalar channels as imperfection
    targets."""
    pose = validate_pose(pose)
    if not isinstance(imperfection, Imperfection):
        raise TypeError("imperfection must be an Imperfection")
    out = dict(pose)
    for channel, offset in imperfection.channel_offsets.items():
        value = out.get(channel)
        if isinstance(value, float):
            out[channel] = value + offset
    return out


# ------------------------------------------------------------------ sampler

class StopMotionSampler:
    """Wraps a continuous pose function ``pose_fn(time) ->
    dict`` and samples it as stop motion: time quantises to
    the held pose, imperfection applies once per pose, so
    every output frame of a hold is identical (the pose does
    not boil inside its own hold -- boil is pose-to-pose)."""

    def __init__(self, pose_fn, profile=12, output_fps=24,
                 imperfection=None):
        if not callable(pose_fn):
            raise TypeError("pose_fn must be callable")
        self.pose_fn = pose_fn
        self.profile = _as_profile(profile)
        output_fps = _finite(output_fps, "output_fps")
        if output_fps < self.profile.pose_fps:
            raise ValueError(
                "output_fps below pose rate would drop poses")
        self.output_fps = output_fps
        if imperfection is not None and not isinstance(
                imperfection, ImperfectionEngine):
            raise TypeError("imperfection must be an "
                            "ImperfectionEngine or None")
        self.imperfection = imperfection

    def pose_at(self, pose_index):
        """(pose dict, Imperfection | None) for an authored
        pose index."""
        if isinstance(pose_index, bool) \
                or not isinstance(pose_index, int) or pose_index < 0:
            raise ValueError("pose_index must be an int >= 0")
        if self.imperfection is not None:
            time = self.imperfection.jittered_pose_time(
                pose_index, self.profile)
        else:
            time = pose_index / self.profile.pose_fps
        pose = validate_pose(self.pose_fn(time))
        imp = None
        if self.imperfection is not None:
            imp = self.imperfection.for_pose(pose_index,
                                             pose.keys())
            pose = apply_imperfection(pose, imp)
        return pose, imp

    def sample_frame(self, output_frame):
        """(pose, imperfection, pose_index) for an output
        frame number at output_fps."""
        if isinstance(output_frame, bool) \
                or not isinstance(output_frame, int) \
                or output_frame < 0:
            raise ValueError("output_frame must be an int >= 0")
        pose_index = int(math.floor(
            output_frame * self.profile.pose_fps / self.output_fps
            + 1e-9))
        pose, imp = self.pose_at(pose_index)
        return pose, imp, pose_index

    def sample_time(self, time):
        """(pose, imperfection, pose_index) at a continuous
        time, quantised to its held pose."""
        pose_index = pose_index_at_time(time, self.profile)
        pose, imp = self.pose_at(pose_index)
        return pose, imp, pose_index

    def schedule(self, duration):
        return frame_schedule(duration, self.profile,
                              self.output_fps)
