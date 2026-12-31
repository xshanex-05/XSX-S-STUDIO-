"""Motion, timeline, procedural nodes and animation graph.

Sampling is delegated to the existing ``animation.clip_engine``
(tracks, layers, additive/override blending, masks, loop/reverse/
retime, events) and ``animation.curves`` (easings, deterministic
noise) and ``animation.stop_motion`` (pose-rate quantisation).  This
module adds the editable, serializable authoring layer on top:
keyframe editing, timeline placements, procedural channels and a
deterministic state machine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Union

from .errors import (ValidationError, choice, finite, non_negative,
                     require_name, unit_interval)

PoseValue = Union[float, tuple[float, ...]]
Pose = dict[str, PoseValue]
LOOP_MODES = ("once", "loop", "pingpong")
BLEND_MODES = ("override", "additive")
MASK_GROUPS = ("full", "upper", "lower", "face", "secondary")


def _pose_value(value: Any, field_name: str) -> PoseValue:
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a number or tuple")
    if isinstance(value, (int, float)):
        return finite(value, field_name)
    if isinstance(value, (tuple, list)) and value:
        return tuple(finite(v, f"{field_name}[{i}]")
                     for i, v in enumerate(value))
    raise ValidationError(f"{field_name} must be a number or non-empty tuple")


def _mask_to_json(mask: Any) -> Any:
    if mask is None or isinstance(mask, str):
        return mask
    if isinstance(mask, dict):
        return {str(k): finite(v, f"mask[{k!r}]") for k, v in mask.items()}
    return sorted(str(m) for m in mask)


def _validate_mask(mask: Any) -> Any:
    if mask is None:
        return None
    if isinstance(mask, str):
        return choice(mask, "mask", MASK_GROUPS)
    if isinstance(mask, dict):
        return {require_name(k, "mask channel"): unit_interval(v, "mask weight")
                for k, v in mask.items()}
    try:
        return tuple(sorted(require_name(m, "mask channel") for m in mask))
    except TypeError:
        raise ValidationError(
            "mask must be None, a group name, a channel list, or a "
            "channel->weight dict") from None


@dataclass(frozen=True)
class Key:
    time: float
    value: PoseValue
    interp: str = "smooth"

    def __post_init__(self) -> None:
        object.__setattr__(self, "time", non_negative(self.time, "key time"))
        object.__setattr__(self, "value", _pose_value(self.value, "key value"))
        object.__setattr__(self, "interp",
                           require_name(self.interp, "interp").lower()
                           .replace("-", "_").replace(" ", "_"))

    def to_dict(self) -> dict[str, Any]:
        value = list(self.value) if isinstance(self.value, tuple) else self.value
        return {"time": self.time, "value": value, "interp": self.interp}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Key":
        return cls(time=data["time"], value=data["value"],
                   interp=data.get("interp", "smooth"))


@dataclass(frozen=True)
class EventSpec:
    time: float
    name: str
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "time", non_negative(self.time, "event time"))
        object.__setattr__(self, "name", require_name(self.name, "event name"))
        if not isinstance(self.payload, dict):
            raise ValidationError("event payload must be a dict")

    def to_dict(self) -> dict[str, Any]:
        return {"time": self.time, "name": self.name, "payload": self.payload}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EventSpec":
        return cls(time=data["time"], name=data["name"],
                   payload=dict(data.get("payload", {})))


@dataclass
class Motion:
    """An editable animation clip: named channels of keys, markers
    and events.  ``sample`` / timeline playback go through
    ``animation.clip_engine.Clip`` so blending semantics match the
    rest of the studio exactly."""

    name: str
    duration: float = 1.0
    tracks: dict[str, list[Key]] = field(default_factory=dict)
    markers: list[EventSpec] = field(default_factory=list)
    events: list[EventSpec] = field(default_factory=list)
    quat_channels: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "motion name")
        self.duration = non_negative(self.duration, "motion duration")
        normalised: dict[str, list[Key]] = {}
        for channel, keys in self.tracks.items():
            channel = require_name(channel, "channel")
            key_list = [k if isinstance(k, Key) else Key(*k) if isinstance(k, tuple)
                        else Key.from_dict(k) for k in keys]
            if not key_list:
                raise ValidationError(f"track {channel!r} needs at least one key")
            key_list.sort(key=lambda k: k.time)
            for prev, cur in zip(key_list, key_list[1:]):
                if cur.time <= prev.time:
                    raise ValidationError(
                        f"track {channel!r} has duplicate key time {cur.time}")
            shapes = {isinstance(k.value, tuple) for k in key_list}
            if len(shapes) > 1:
                raise ValidationError(f"track {channel!r} mixes scalar/tuple values")
            if key_list[-1].time > self.duration:
                raise ValidationError(
                    f"track {channel!r} key at {key_list[-1].time} exceeds "
                    f"motion duration {self.duration}")
            normalised[channel] = key_list
        self.tracks = normalised
        for label, items in (("markers", self.markers), ("events", self.events)):
            converted = [e if isinstance(e, EventSpec) else EventSpec.from_dict(e)
                         for e in items]
            for event in converted:
                if event.time > self.duration:
                    raise ValidationError(
                        f"{label[:-1]} {event.name!r} at {event.time} exceeds "
                        f"motion duration {self.duration}")
            setattr(self, label, sorted(converted, key=lambda e: e.time))
        self.quat_channels = tuple(sorted(
            require_name(c, "quat channel") for c in self.quat_channels))
        # Build once so bad interps / quat shapes fail at authoring time.
        self.to_clip()

    # ---------------------------------------------------------- editing
    @property
    def channels(self) -> tuple[str, ...]:
        return tuple(sorted(self.tracks))

    def set_key(self, channel: str, time: float, value: Any,
                interp: str = "smooth") -> Key:
        """Insert a key, replacing any key at exactly ``time``."""
        channel = require_name(channel, "channel")
        key = Key(time=time, value=value, interp=interp)
        if key.time > self.duration:
            raise ValidationError(
                f"key time {key.time} exceeds motion duration {self.duration}")
        keys = [k for k in self.tracks.get(channel, []) if k.time != key.time]
        keys.append(key)
        keys.sort(key=lambda k: k.time)
        candidate = dict(self.tracks)
        candidate[channel] = keys
        previous = self.tracks
        self.tracks = candidate
        try:
            self.to_clip()
        except Exception:
            self.tracks = previous
            raise
        return key

    def delete_key(self, channel: str, time: float) -> Key:
        keys = self.tracks.get(channel)
        if not keys:
            raise ValidationError(f"motion {self.name!r} has no track {channel!r}")
        for key in keys:
            if key.time == time:
                if len(keys) == 1:
                    raise ValidationError(
                        f"deleting the last key of {channel!r} would leave "
                        "an empty track; delete the track instead")
                keys.remove(key)
                return key
        raise ValidationError(f"no key on {channel!r} at time {time}")

    def move_key(self, channel: str, old_time: float, new_time: float) -> Key:
        keys = self.tracks.get(channel)
        if not keys:
            raise ValidationError(f"motion {self.name!r} has no track {channel!r}")
        moving = next((k for k in keys if k.time == old_time), None)
        if moving is None:
            raise ValidationError(f"no key on {channel!r} at time {old_time}")
        if any(k.time == new_time for k in keys):
            raise ValidationError(
                f"track {channel!r} already has a key at {new_time}")
        remaining = [k for k in keys if k.time != old_time]
        if remaining:
            self.tracks[channel] = remaining
        else:
            del self.tracks[channel]
        return self.set_key(channel, new_time, moving.value, moving.interp)

    def delete_track(self, channel: str) -> None:
        if channel not in self.tracks:
            raise ValidationError(f"motion {self.name!r} has no track {channel!r}")
        del self.tracks[channel]

    def add_event(self, time: float, name: str,
                  payload: Optional[dict[str, Any]] = None) -> EventSpec:
        event = EventSpec(time=time, name=name, payload=payload or {})
        if event.time > self.duration:
            raise ValidationError("event time exceeds motion duration")
        self.events.append(event)
        self.events.sort(key=lambda e: e.time)
        return event

    def retimed(self, speed: float, name: Optional[str] = None) -> "Motion":
        """A copy played at ``speed`` (2 = twice as fast, half the
        duration).  Keys, markers and events scale together."""
        speed = finite(speed, "speed")
        if speed <= 0:
            raise ValidationError("retime speed must be > 0")
        return Motion(
            name=name or self.name, duration=self.duration / speed,
            tracks={channel: [Key(k.time / speed, k.value, k.interp)
                              for k in keys]
                    for channel, keys in self.tracks.items()},
            markers=[EventSpec(e.time / speed, e.name, dict(e.payload))
                     for e in self.markers],
            events=[EventSpec(e.time / speed, e.name, dict(e.payload))
                    for e in self.events],
            quat_channels=self.quat_channels)

    def reversed(self, name: Optional[str] = None) -> "Motion":
        """A copy with time mirrored (last pose first)."""
        tracks = {}
        for channel, keys in self.tracks.items():
            mirrored = [Key(self.duration - k.time, k.value, k.interp)
                        for k in reversed(keys)]
            # Interp shapes the segment starting at a key; after
            # mirroring, each segment inherits the interp of the key
            # that originally ended it.
            tracks[channel] = mirrored
        return Motion(
            name=name or f"{self.name}_reversed", duration=self.duration,
            tracks=tracks,
            markers=[EventSpec(self.duration - e.time, e.name, dict(e.payload))
                     for e in self.markers],
            events=[EventSpec(self.duration - e.time, e.name, dict(e.payload))
                    for e in self.events],
            quat_channels=self.quat_channels)

    # ---------------------------------------------------------- sampling
    def to_clip(self):
        from animation.clip_engine import Clip, Marker, Track

        tracks = tuple(
            Track(channel, tuple((k.time, k.value, k.interp) for k in keys),
                  quat=channel in self.quat_channels)
            for channel, keys in sorted(self.tracks.items()))
        return Clip(
            self.name, tracks=tracks, duration=self.duration,
            markers=tuple(Marker(e.time, e.name, dict(e.payload))
                          for e in self.markers),
            events=tuple(Marker(e.time, e.name, dict(e.payload))
                         for e in self.events),
            quat_channels=frozenset(self.quat_channels))

    @classmethod
    def from_clip(cls, clip: Any) -> "Motion":
        tracks: dict[str, list[Key]] = {}
        for track in clip.tracks:
            tracks[track.channel] = [
                Key(time=key[0], value=key[1], interp=key[2])
                for key in track.keys]
        return cls(
            name=clip.name, duration=clip.duration, tracks=tracks,
            markers=[EventSpec(m.time, m.name, dict(m.payload))
                     for m in clip.markers],
            events=[EventSpec(e.time, e.name, dict(e.payload))
                    for e in clip.events],
            quat_channels=tuple(sorted(clip.quat_channels)))

    def sample(self, time: float) -> Pose:
        return self.to_clip().sample(finite(time, "time"))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "duration": self.duration,
                "tracks": {channel: [k.to_dict() for k in keys]
                           for channel, keys in sorted(self.tracks.items())},
                "markers": [e.to_dict() for e in self.markers],
                "events": [e.to_dict() for e in self.events],
                "quat_channels": list(self.quat_channels)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Motion":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("motion entry must be an object with a name")
        return cls(
            name=data["name"], duration=data.get("duration", 1.0),
            tracks={channel: [Key.from_dict(k) for k in keys]
                    for channel, keys in data.get("tracks", {}).items()},
            markers=[EventSpec.from_dict(e) for e in data.get("markers", [])],
            events=[EventSpec.from_dict(e) for e in data.get("events", [])],
            quat_channels=tuple(data.get("quat_channels", ())))


@dataclass
class ProceduralNode:
    """A deterministic procedural channel: sine / noise / ramp /
    step / constant, blended additively or as an override."""

    id: str
    channel: str
    kind: str = "sine"
    amplitude: float = 1.0
    bias: float = 0.0
    frequency: float = 1.0  # Hz for sine/noise
    phase: float = 0.0
    seed: int = 0
    start: float = 0.0
    end: Optional[float] = None
    mode: str = "additive"
    weight: float = 1.0

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "procedural node id")
        self.channel = require_name(self.channel, "channel")
        self.kind = choice(self.kind, "procedural kind",
                           ("sine", "noise", "ramp", "step", "constant"))
        self.amplitude = finite(self.amplitude, "amplitude")
        self.bias = finite(self.bias, "bias")
        self.frequency = non_negative(self.frequency, "frequency")
        self.phase = finite(self.phase, "phase")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValidationError("seed must be an int")
        self.start = non_negative(self.start, "start")
        if self.end is not None:
            self.end = finite(self.end, "end")
            if self.end <= self.start:
                raise ValidationError("procedural end must be after start")
        self.mode = choice(self.mode, "mode", BLEND_MODES)
        self.weight = unit_interval(self.weight, "weight")

    def is_active(self, time: float) -> bool:
        return time >= self.start and (self.end is None or time <= self.end)

    def value_at(self, time: float) -> float:
        time = finite(time, "time")
        local = time - self.start
        if self.kind == "constant":
            shaped = 0.0
        elif self.kind == "sine":
            shaped = math.sin(2.0 * math.pi * self.frequency * local
                              + self.phase)
        elif self.kind == "noise":
            from animation.curves import fbm_1d

            shaped = fbm_1d(local * self.frequency + self.phase,
                            seed=self.seed)
        elif self.kind == "ramp":
            span = (self.end - self.start) if self.end else 1.0
            shaped = max(0.0, min(1.0, local / span)) * 2.0 - 1.0
        else:  # step
            shaped = 1.0 if local >= self.phase else -1.0
        return self.bias + self.amplitude * shaped

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "channel": self.channel, "kind": self.kind,
                "amplitude": self.amplitude, "bias": self.bias,
                "frequency": self.frequency, "phase": self.phase,
                "seed": self.seed, "start": self.start, "end": self.end,
                "mode": self.mode, "weight": self.weight}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProceduralNode":
        return cls(id=data["id"], channel=data["channel"],
                   kind=data.get("kind", "sine"),
                   amplitude=data.get("amplitude", 1.0),
                   bias=data.get("bias", 0.0),
                   frequency=data.get("frequency", 1.0),
                   phase=data.get("phase", 0.0), seed=data.get("seed", 0),
                   start=data.get("start", 0.0), end=data.get("end"),
                   mode=data.get("mode", "additive"),
                   weight=data.get("weight", 1.0))


@dataclass
class Placement:
    """A motion placed on the timeline: start, speed (retime),
    reverse, loop/pingpong, repeats, offset, blend envelope, layer
    blend mode, mask and an optional piecewise time remap."""

    id: str
    motion: str
    start: float = 0.0
    speed: float = 1.0
    reverse: bool = False
    loop: str = "once"
    repeats: Optional[int] = None
    offset: float = 0.0
    blend_in: float = 0.0
    blend_out: float = 0.0
    weight: float = 1.0
    mode: str = "override"
    mask: Any = None
    remap: Optional[tuple[tuple[float, float], ...]] = None
    end: Optional[float] = None
    reference: Optional[dict[str, PoseValue]] = None

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "placement id")
        self.motion = require_name(self.motion, "motion")
        self.start = non_negative(self.start, "start")
        self.speed = finite(self.speed, "speed")
        if self.speed == 0:
            raise ValidationError("placement speed must be non-zero")
        self.loop = choice(self.loop, "loop", LOOP_MODES)
        if self.repeats is not None:
            if isinstance(self.repeats, bool) \
                    or not isinstance(self.repeats, int) or self.repeats < 1:
                raise ValidationError("repeats must be an int >= 1")
            if self.loop == "once" and self.repeats != 1:
                raise ValidationError("repeats > 1 needs loop/pingpong")
        self.offset = finite(self.offset, "offset")
        self.blend_in = non_negative(self.blend_in, "blend_in")
        self.blend_out = non_negative(self.blend_out, "blend_out")
        self.weight = unit_interval(self.weight, "weight")
        self.mode = choice(self.mode, "mode", BLEND_MODES)
        self.mask = _validate_mask(self.mask)
        if self.remap is not None:
            keys = tuple((finite(k[0], "remap in"), finite(k[1], "remap out"))
                         for k in self.remap)
            from animation.clip_engine import TimeRemap

            TimeRemap(keys)  # validates span/monotonicity loudly
            self.remap = keys
        if self.end is not None:
            self.end = finite(self.end, "end")
            if self.end <= self.start:
                raise ValidationError("placement end must be after start")
        if self.reference is not None:
            self.reference = {require_name(k, "reference channel"):
                              _pose_value(v, "reference value")
                              for k, v in self.reference.items()}

    def to_instance(self, motion: Motion):
        from animation.clip_engine import ClipInstance, TimeRemap

        return ClipInstance(
            clip=motion.to_clip(), start_time=self.start, speed=self.speed,
            reverse=bool(self.reverse), loop=self.loop, repeats=self.repeats,
            offset=self.offset, blend_in=self.blend_in,
            blend_out=self.blend_out, weight=self.weight, mode=self.mode,
            mask=self.mask, reference=self.reference,
            remap=TimeRemap(self.remap) if self.remap else None,
            end_time=self.end)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "motion": self.motion, "start": self.start,
                "speed": self.speed, "reverse": bool(self.reverse),
                "loop": self.loop, "repeats": self.repeats,
                "offset": self.offset, "blend_in": self.blend_in,
                "blend_out": self.blend_out, "weight": self.weight,
                "mode": self.mode, "mask": _mask_to_json(self.mask),
                "remap": [list(k) for k in self.remap] if self.remap else None,
                "end": self.end,
                "reference": ({k: list(v) if isinstance(v, tuple) else v
                               for k, v in self.reference.items()}
                              if self.reference else None)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Placement":
        return cls(
            id=data["id"], motion=data["motion"], start=data.get("start", 0.0),
            speed=data.get("speed", 1.0), reverse=bool(data.get("reverse", False)),
            loop=data.get("loop", "once"), repeats=data.get("repeats"),
            offset=data.get("offset", 0.0), blend_in=data.get("blend_in", 0.0),
            blend_out=data.get("blend_out", 0.0),
            weight=data.get("weight", 1.0), mode=data.get("mode", "override"),
            mask=data.get("mask"),
            remap=tuple(tuple(k) for k in data["remap"]) if data.get("remap") else None,
            end=data.get("end"), reference=data.get("reference"))


@dataclass
class TimelineLayer:
    name: str
    placements: list[Placement] = field(default_factory=list)
    procedural: list[ProceduralNode] = field(default_factory=list)
    weight: float = 1.0
    mask: Any = None
    enabled: bool = True

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "layer name")
        self.weight = unit_interval(self.weight, "layer weight")
        self.mask = _validate_mask(self.mask)
        ids = [p.id for p in self.placements]
        if len(set(ids)) != len(ids):
            raise ValidationError(f"layer {self.name!r} has duplicate placements")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name,
                "placements": [p.to_dict() for p in self.placements],
                "procedural": [n.to_dict() for n in self.procedural],
                "weight": self.weight, "mask": _mask_to_json(self.mask),
                "enabled": bool(self.enabled)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TimelineLayer":
        return cls(name=data["name"],
                   placements=[Placement.from_dict(p)
                               for p in data.get("placements", [])],
                   procedural=[ProceduralNode.from_dict(n)
                               for n in data.get("procedural", [])],
                   weight=data.get("weight", 1.0), mask=data.get("mask"),
                   enabled=bool(data.get("enabled", True)))


@dataclass
class Timeline:
    """Layered timeline over named motions.  ``sample`` returns one
    blended pose dict; ``events_between`` returns fired events;
    ``sample_frame`` is the scrub entry point."""

    duration: float = 4.0
    fps: float = 24.0
    layers: list[TimelineLayer] = field(default_factory=list)
    stop_motion_pose_fps: Optional[float] = None

    def __post_init__(self) -> None:
        self.duration = finite(self.duration, "timeline duration")
        if self.duration <= 0:
            raise ValidationError("timeline duration must be > 0")
        self.fps = finite(self.fps, "fps")
        if self.fps <= 0:
            raise ValidationError("fps must be > 0")
        names = [layer.name for layer in self.layers]
        if len(set(names)) != len(names):
            raise ValidationError("duplicate timeline layer names")
        placement_ids = [p.id for layer in self.layers for p in layer.placements]
        if len(set(placement_ids)) != len(placement_ids):
            raise ValidationError("duplicate placement ids across layers")
        if self.stop_motion_pose_fps is not None:
            self.stop_motion_pose_fps = finite(
                self.stop_motion_pose_fps, "stop_motion_pose_fps")
            if self.stop_motion_pose_fps <= 0:
                raise ValidationError("stop_motion_pose_fps must be > 0")
            if self.stop_motion_pose_fps > self.fps:
                raise ValidationError(
                    "stop-motion pose rate above output fps would drop poses")

    @property
    def frame_count(self) -> int:
        return int(math.ceil(self.duration * self.fps - 1e-9))

    def frame_time(self, frame: int) -> float:
        if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
            raise ValidationError("frame must be an int >= 0")
        return frame / self.fps

    def _engine(self, motions: Mapping[str, Motion]):
        from animation.clip_engine import ClipEngine, Layer

        engine = ClipEngine()
        for layer in self.layers:
            clip_layer = Layer(layer.name, weight=layer.weight,
                               mask=layer.mask, enabled=layer.enabled)
            for placement in layer.placements:
                motion = motions.get(placement.motion)
                if motion is None:
                    raise ValidationError(
                        f"placement {placement.id!r} references unknown "
                        f"motion {placement.motion!r}")
                clip_layer.add(placement.to_instance(motion))
            engine.add_layer(clip_layer)
        return engine

    def sample(self, time: float, motions: Mapping[str, Motion],
               base_pose: Optional[Pose] = None) -> Pose:
        from animation.clip_engine import blend_poses

        time = finite(time, "time")
        if time < 0 or time > self.duration:
            raise ValidationError(
                f"sample time {time} outside timeline 0..{self.duration}")
        sample_time = time
        if self.stop_motion_pose_fps is not None:
            from animation.stop_motion import quantize_time

            sample_time = min(quantize_time(time, self.stop_motion_pose_fps),
                              self.duration)
        pose = self._engine(motions).sample(sample_time,
                                            base_pose=base_pose or {})
        for layer in self.layers:
            if not layer.enabled:
                continue
            for node in layer.procedural:
                if not node.is_active(sample_time):
                    continue
                weight = node.weight * layer.weight
                if weight == 0:
                    continue
                pose = blend_poses(
                    pose, {node.channel: node.value_at(sample_time)},
                    weight=weight, mode=node.mode)
        return pose

    def sample_frame(self, frame: int, motions: Mapping[str, Motion],
                     base_pose: Optional[Pose] = None) -> Pose:
        """Scrub: pose at an output frame number."""
        return self.sample(min(self.frame_time(frame), self.duration),
                           motions, base_pose=base_pose)

    def events_between(self, t0: float, t1: float,
                       motions: Mapping[str, Motion]) -> list[dict[str, Any]]:
        t0, t1 = finite(t0, "t0"), finite(t1, "t1")
        if t1 < t0:
            raise ValidationError("events_between needs t0 <= t1")
        out = []
        for global_time, clip_name, event in self._engine(motions) \
                .events_between(t0, t1):
            out.append({"time": global_time, "motion": clip_name,
                        "name": event.name, "payload": dict(event.payload)})
        return out

    def to_dict(self) -> dict[str, Any]:
        return {"duration": self.duration, "fps": self.fps,
                "layers": [layer.to_dict() for layer in self.layers],
                "stop_motion_pose_fps": self.stop_motion_pose_fps}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Timeline":
        if not isinstance(data, dict):
            raise ValidationError("timeline must be an object")
        return cls(duration=data.get("duration", 4.0),
                   fps=data.get("fps", 24.0),
                   layers=[TimelineLayer.from_dict(x)
                           for x in data.get("layers", [])],
                   stop_motion_pose_fps=data.get("stop_motion_pose_fps"))


# --------------------------------------------------------- animation graph

@dataclass(frozen=True)
class GraphState:
    name: str
    motion: str
    loop: str = "loop"
    speed: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_name(self.name, "state name"))
        object.__setattr__(self, "motion", require_name(self.motion, "motion"))
        object.__setattr__(self, "loop", choice(self.loop, "loop", LOOP_MODES))
        speed = finite(self.speed, "speed")
        if speed <= 0:
            raise ValidationError("state speed must be > 0")
        object.__setattr__(self, "speed", speed)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "motion": self.motion,
                "loop": self.loop, "speed": self.speed}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GraphState":
        return cls(name=data["name"], motion=data["motion"],
                   loop=data.get("loop", "loop"), speed=data.get("speed", 1.0))


@dataclass(frozen=True)
class Transition:
    """``parameter <op> value`` moves ``source`` -> ``destination``.
    ``source="*"`` means any state.  Lower priority number wins;
    ties break by authored order, so evaluation is deterministic."""

    source: str
    destination: str
    parameter: str
    operator: str = "=="
    value: Union[float, bool, str] = True
    duration: float = 0.25
    priority: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", require_name(self.source, "source"))
        object.__setattr__(self, "destination",
                           require_name(self.destination, "destination"))
        object.__setattr__(self, "parameter",
                           require_name(self.parameter, "parameter"))
        object.__setattr__(self, "operator", choice(
            self.operator, "operator", ("==", "!=", ">", ">=", "<", "<=")))
        object.__setattr__(self, "duration",
                           non_negative(self.duration, "transition duration"))
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValidationError("priority must be an int")

    def matches(self, parameters: Mapping[str, Any]) -> bool:
        if self.parameter not in parameters:
            raise ValidationError(
                f"transition parameter {self.parameter!r} was not supplied")
        actual = parameters[self.parameter]
        if self.operator == "==":
            return actual == self.value
        if self.operator == "!=":
            return actual != self.value
        try:
            if self.operator == ">":
                return actual > self.value  # type: ignore[operator]
            if self.operator == ">=":
                return actual >= self.value  # type: ignore[operator]
            if self.operator == "<":
                return actual < self.value  # type: ignore[operator]
            return actual <= self.value  # type: ignore[operator]
        except TypeError:
            raise ValidationError(
                f"cannot compare parameter {self.parameter!r}={actual!r} "
                f"with {self.value!r}") from None

    def to_dict(self) -> dict[str, Any]:
        return {"source": self.source, "destination": self.destination,
                "parameter": self.parameter, "operator": self.operator,
                "value": self.value, "duration": self.duration,
                "priority": self.priority}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transition":
        return cls(source=data["source"], destination=data["destination"],
                   parameter=data["parameter"],
                   operator=data.get("operator", "=="),
                   value=data.get("value", True),
                   duration=data.get("duration", 0.25),
                   priority=data.get("priority", 0))


@dataclass
class AnimationGraph:
    """Deterministic state machine over motions (idle/walk/run...).
    The spec is serializable; ``player`` is the runtime."""

    states: list[GraphState] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    entry: Optional[str] = None

    def __post_init__(self) -> None:
        names = [s.name for s in self.states]
        if len(set(names)) != len(names):
            raise ValidationError("duplicate graph state names")
        known = set(names)
        if self.entry is not None and self.entry not in known:
            raise ValidationError(f"entry state {self.entry!r} does not exist")
        if self.entry is None and names:
            self.entry = names[0]
        for transition in self.transitions:
            if transition.source != "*" and transition.source not in known:
                raise ValidationError(
                    f"transition source {transition.source!r} does not exist")
            if transition.destination not in known:
                raise ValidationError(
                    f"transition destination {transition.destination!r} "
                    "does not exist")

    def state(self, name: str) -> GraphState:
        for state in self.states:
            if state.name == name:
                return state
        raise ValidationError(f"unknown graph state {name!r}")

    def next_state(self, current: str,
                   parameters: Mapping[str, Any]) -> Optional[Transition]:
        """The transition that fires from ``current``, or None.
        Pure and deterministic for a given parameter set."""
        self.state(current)
        candidates = [(t.priority, index, t)
                      for index, t in enumerate(self.transitions)
                      if t.source in (current, "*")
                      and t.destination != current]
        for _, _, transition in sorted(candidates,
                                       key=lambda item: (item[0], item[1])):
            if transition.matches(parameters):
                return transition
        return None

    def player(self, motions: Mapping[str, Motion]) -> "GraphPlayer":
        if self.entry is None:
            raise ValidationError("animation graph has no states")
        for state in self.states:
            if state.motion not in motions:
                raise ValidationError(
                    f"state {state.name!r} references unknown motion "
                    f"{state.motion!r}")
        return GraphPlayer(self, motions)

    def to_dict(self) -> dict[str, Any]:
        return {"states": [s.to_dict() for s in self.states],
                "transitions": [t.to_dict() for t in self.transitions],
                "entry": self.entry}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnimationGraph":
        if not isinstance(data, dict):
            raise ValidationError("animation graph must be an object")
        return cls(states=[GraphState.from_dict(s)
                           for s in data.get("states", [])],
                   transitions=[Transition.from_dict(t)
                                for t in data.get("transitions", [])],
                   entry=data.get("entry"))


class GraphPlayer:
    """Runtime for an AnimationGraph.  ``update(dt, parameters)``
    advances local state time, fires at most one transition, and
    crossfades over the transition duration.  Same dt/parameter
    sequence always produces the same poses."""

    def __init__(self, graph: AnimationGraph, motions: Mapping[str, Motion]):
        self.graph = graph
        self.motions = dict(motions)
        self.current: str = graph.entry  # type: ignore[assignment]
        self.local_time = 0.0
        self._from_state: Optional[str] = None
        self._from_time = 0.0
        self._blend_total = 0.0
        self._blend_elapsed = 0.0

    def _state_pose(self, state_name: str, local_time: float) -> Pose:
        state = self.graph.state(state_name)
        motion = self.motions[state.motion]
        duration = motion.duration
        if duration == 0:
            return motion.sample(0.0)
        played = local_time * state.speed
        if state.loop == "loop":
            phase = played % duration
        elif state.loop == "pingpong":
            cycle = duration * 2.0
            p = played % cycle
            phase = p if p <= duration else cycle - p
        else:
            phase = min(played, duration)
        return motion.sample(phase)

    def update(self, dt: float, parameters: Mapping[str, Any]) -> Pose:
        from animation.clip_engine import blend_poses

        dt = non_negative(dt, "dt")
        self.local_time += dt
        if self._from_state is not None:
            self._from_time += dt
            self._blend_elapsed += dt
            if self._blend_elapsed >= self._blend_total:
                self._from_state = None
        transition = self.graph.next_state(self.current, parameters)
        if transition is not None:
            self._from_state = self.current
            self._from_time = self.local_time
            self.current = transition.destination
            self.local_time = 0.0
            self._blend_total = transition.duration
            self._blend_elapsed = 0.0
            if self._blend_total == 0:
                self._from_state = None
        pose = self._state_pose(self.current, self.local_time)
        if self._from_state is not None and self._blend_total > 0:
            from animation.curves import smootherstep

            weight = smootherstep(self._blend_elapsed / self._blend_total)
            previous = self._state_pose(self._from_state, self._from_time)
            pose = blend_poses(previous, pose, weight=weight)
        return pose
