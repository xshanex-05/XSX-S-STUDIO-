"""Professional timeline editing model for XSX Studio (additive v1).

Tracks of keyframes with stepped / linear / cubic-bezier / eased
interpolation, graph-editor and dope-sheet style key operations
(copy, shift, scale, retime, delete ranges), clips with trim / loop /
reverse / speed / blend fades, markers, and crash-safe autosave
(temp file + fsync + atomic replace + checksum + last-good backup).

Pure Python and deterministic: every operation is a function of the
authored data and injected times, never the wall clock (autosave
timestamps are passed in by the caller).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence, Union

from .errors import ValidationError, canonical_json, finite, jsonable, require_name

TIMELINE_SCHEMA_VERSION = 2
INTERPOLATIONS = ("stepped", "linear", "bezier", "ease_in", "ease_out",
                  "ease_in_out", "smoothstep")

Value = Union[float, tuple]  # float, or tuple of floats (vec/color)


class TimelineError(ValidationError):
    """Timeline structure or edit failure; message names the track/clip."""


def _check_value(value: Any, field_name: str) -> Value:
    if isinstance(value, bool):
        raise TimelineError(f"{field_name} must be a number or tuple of numbers")
    if isinstance(value, (int, float)):
        return finite(value, field_name)
    if isinstance(value, (list, tuple)) and value:
        return tuple(finite(v, f"{field_name}[{i}]")
                     for i, v in enumerate(value))
    raise TimelineError(f"{field_name} must be a number or tuple of numbers")


def _lerp_value(a: Value, b: Value, t: float) -> Value:
    if isinstance(a, tuple):
        if not isinstance(b, tuple) or len(a) != len(b):
            raise TimelineError(
                f"cannot interpolate mismatched values {a!r} and {b!r}")
        return tuple(x + (y - x) * t for x, y in zip(a, b))
    if isinstance(b, tuple):
        raise TimelineError(f"cannot interpolate mismatched values {a!r} and {b!r}")
    return a + (b - a) * t


def _ease(mode: str, t: float) -> float:
    t = min(1.0, max(0.0, t))
    if mode == "linear":
        return t
    if mode == "ease_in":
        return t * t
    if mode == "ease_out":
        return 1.0 - (1.0 - t) ** 2
    if mode == "ease_in_out":
        return 2 * t * t if t < 0.5 else 1.0 - ((-2 * t + 2) ** 2) / 2
    if mode == "smoothstep":
        return t * t * (3 - 2 * t)
    raise TimelineError(f"unknown interpolation {mode!r}")


def cubic_bezier(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    u = 1.0 - t
    return (u ** 3 * p0 + 3 * u * u * t * p1
            + 3 * u * t * t * p2 + t ** 3 * p3)


def _bezier_factor(t: float, out_handle: tuple, in_handle: tuple,
                   span: float) -> float:
    """Solve a cubic bezier timing curve for normalized progress.

    Handles are (dt, dv) offsets from their key, in segment units:
    control points are (0,0), out_handle, (1,1)+in_handle, (1,1) after
    normalizing dt by the segment span.  The x curve is inverted with
    bisection (monotonic for clamped handle x), then y is read off.
    dv is expressed as a fraction of the value delta, so the result is
    the interpolation factor (it may overshoot 0..1 on purpose).
    """
    x1 = min(1.0, max(0.0, out_handle[0] / span)) if span > 0 else 0.0
    x2 = min(1.0, max(0.0, 1.0 + in_handle[0] / span)) if span > 0 else 1.0
    y1, y2 = out_handle[1], 1.0 + in_handle[1]
    lo, hi = 0.0, 1.0
    for _ in range(48):
        mid = (lo + hi) / 2
        if cubic_bezier(0.0, x1, x2, 1.0, mid) < t:
            lo = mid
        else:
            hi = mid
    return cubic_bezier(0.0, y1, y2, 1.0, (lo + hi) / 2)


@dataclass
class Keyframe:
    time: float
    value: Value
    interpolation: str = "linear"  # how this key blends to the NEXT key
    out_handle: tuple = (0.25, 0.25)   # (dt seconds, dv fraction)
    in_handle: tuple = (-0.25, -0.25)

    def __post_init__(self) -> None:
        self.time = finite(self.time, "keyframe time")
        if self.time < 0:
            raise TimelineError(f"keyframe time must be >= 0, got {self.time}")
        self.value = _check_value(self.value, "keyframe value")
        if self.interpolation not in INTERPOLATIONS:
            raise TimelineError(
                f"interpolation must be one of {INTERPOLATIONS}, "
                f"got {self.interpolation!r}")
        for label, handle in (("out_handle", self.out_handle),
                              ("in_handle", self.in_handle)):
            items = tuple(handle)
            if len(items) != 2:
                raise TimelineError(f"{label} must be a (dt, dv) pair")
            finite(items[0], f"{label} dt")
            finite(items[1], f"{label} dv")
            setattr(self, label, (float(items[0]), float(items[1])))

    def clone(self, time: Optional[float] = None) -> "Keyframe":
        return Keyframe(time=self.time if time is None else time,
                        value=copy.deepcopy(self.value),
                        interpolation=self.interpolation,
                        out_handle=self.out_handle, in_handle=self.in_handle)

    def to_dict(self) -> dict[str, Any]:
        return {"time": self.time, "value": jsonable(self.value),
                "interpolation": self.interpolation,
                "out_handle": list(self.out_handle),
                "in_handle": list(self.in_handle)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Keyframe":
        return cls(time=data["time"], value=data["value"],
                   interpolation=data.get("interpolation", "linear"),
                   out_handle=tuple(data.get("out_handle", (0.25, 0.25))),
                   in_handle=tuple(data.get("in_handle", (-0.25, -0.25))))


@dataclass
class Track:
    """One animated channel: sorted keyframes, sampled at any time."""
    name: str
    keys: list[Keyframe] = field(default_factory=list)
    muted: bool = False
    locked: bool = False

    def __post_init__(self) -> None:
        require_name(self.name, "track name")
        self.keys = sorted(self.keys, key=lambda k: k.time)
        for a, b in zip(self.keys, self.keys[1:]):
            if a.time == b.time:
                raise TimelineError(
                    f"track {self.name!r} has two keys at t={a.time}")

    def _guard(self) -> None:
        if self.locked:
            raise TimelineError(f"track {self.name!r} is locked")

    def key_at(self, time: float) -> Optional[Keyframe]:
        return next((k for k in self.keys if k.time == time), None)

    def add_key(self, time: float, value: Value,
                interpolation: str = "linear",
                out_handle: tuple = (0.25, 0.25),
                in_handle: tuple = (-0.25, -0.25),
                replace: bool = True) -> Keyframe:
        self._guard()
        existing = self.key_at(finite(time, "key time"))
        if existing is not None:
            if not replace:
                raise TimelineError(
                    f"track {self.name!r} already has a key at t={time}")
            self.keys.remove(existing)
        key = Keyframe(time=time, value=value, interpolation=interpolation,
                       out_handle=out_handle, in_handle=in_handle)
        self.keys.append(key)
        self.keys.sort(key=lambda k: k.time)
        return key

    def delete_key(self, time: float) -> Keyframe:
        self._guard()
        key = self.key_at(time)
        if key is None:
            raise TimelineError(f"track {self.name!r} has no key at t={time}")
        self.keys.remove(key)
        return key

    def move_key(self, old_time: float, new_time: float) -> Keyframe:
        self._guard()
        key = self.key_at(old_time)
        if key is None:
            raise TimelineError(f"track {self.name!r} has no key at t={old_time}")
        if new_time < 0:
            raise TimelineError("key time must be >= 0")
        clash = self.key_at(new_time)
        if clash is not None and clash is not key:
            raise TimelineError(
                f"track {self.name!r} already has a key at t={new_time}")
        key.time = finite(new_time, "key time")
        self.keys.sort(key=lambda k: k.time)
        return key

    def keys_between(self, t0: float, t1: float) -> list[Keyframe]:
        if t1 < t0:
            raise TimelineError("keys_between requires t0 <= t1")
        return [k for k in self.keys if t0 <= k.time <= t1]

    def sample(self, time: float) -> Optional[Value]:
        """Value at time; clamps to the end keys outside the key range."""
        if not self.keys or self.muted:
            return None
        t = finite(time, "sample time")
        if t <= self.keys[0].time:
            return copy.deepcopy(self.keys[0].value)
        if t >= self.keys[-1].time:
            return copy.deepcopy(self.keys[-1].value)
        for a, b in zip(self.keys, self.keys[1:]):
            if a.time <= t <= b.time:
                if a.interpolation == "stepped":
                    return copy.deepcopy(a.value)
                span = b.time - a.time
                local = (t - a.time) / span
                if a.interpolation == "bezier":
                    factor = _bezier_factor(local, a.out_handle,
                                            b.in_handle, span)
                else:
                    factor = _ease(a.interpolation, local)
                return _lerp_value(a.value, b.value, factor)
        return copy.deepcopy(self.keys[-1].value)  # pragma: no cover

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "muted": self.muted, "locked": self.locked,
                "keys": [k.to_dict() for k in self.keys]}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Track":
        return cls(name=data["name"],
                   keys=[Keyframe.from_dict(k) for k in data.get("keys", [])],
                   muted=bool(data.get("muted", False)),
                   locked=bool(data.get("locked", False)))


@dataclass
class Marker:
    time: float
    name: str
    color: str = "yellow"
    note: str = ""

    def __post_init__(self) -> None:
        self.time = finite(self.time, "marker time")
        if self.time < 0:
            raise TimelineError("marker time must be >= 0")
        require_name(self.name, "marker name")

    def to_dict(self) -> dict[str, Any]:
        return {"time": self.time, "name": self.name,
                "color": self.color, "note": self.note}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Marker":
        return cls(time=data["time"], name=data["name"],
                   color=data.get("color", "yellow"),
                   note=data.get("note", ""))


@dataclass
class Clip:
    """A placed piece of source animation on a lane.

    ``source_in``/``source_out`` trim the source; ``speed`` scales
    playback; ``loop`` wraps inside the trimmed source; ``reverse``
    plays the trimmed range backwards; ``blend_in``/``blend_out`` are
    fade durations (seconds of timeline time) at the clip edges.
    """
    name: str
    lane: str
    start: float
    duration: float
    source: str = ""
    source_in: float = 0.0
    source_duration: Optional[float] = None  # full source length, if known
    speed: float = 1.0
    loop: bool = False
    loop_length: Optional[float] = None  # source seconds per loop pass
    reverse: bool = False
    blend_in: float = 0.0
    blend_out: float = 0.0
    weight: float = 1.0
    muted: bool = False

    def __post_init__(self) -> None:
        require_name(self.name, "clip name")
        require_name(self.lane, "clip lane")
        self.start = finite(self.start, "clip start")
        self.duration = finite(self.duration, "clip duration")
        self.source_in = finite(self.source_in, "clip source_in")
        self.speed = finite(self.speed, "clip speed")
        if self.start < 0:
            raise TimelineError(f"clip {self.name!r} start must be >= 0")
        if self.duration <= 0:
            raise TimelineError(f"clip {self.name!r} duration must be > 0")
        if self.source_in < 0:
            raise TimelineError(f"clip {self.name!r} source_in must be >= 0")
        if self.speed <= 0:
            raise TimelineError(f"clip {self.name!r} speed must be > 0")
        if self.source_duration is not None:
            self.source_duration = finite(self.source_duration,
                                          "clip source_duration")
            if self.source_duration <= 0:
                raise TimelineError("clip source_duration must be > 0")
            if self.source_in >= self.source_duration:
                raise TimelineError(
                    f"clip {self.name!r} source_in is past the source end")
        if self.loop_length is not None:
            self.loop_length = finite(self.loop_length, "clip loop_length")
            if self.loop_length <= 0:
                raise TimelineError("clip loop_length must be > 0")
        for label in ("blend_in", "blend_out"):
            value = finite(getattr(self, label), f"clip {label}")
            if value < 0:
                raise TimelineError(f"clip {label} must be >= 0")
            setattr(self, label, value)
        if self.blend_in + self.blend_out > self.duration:
            raise TimelineError(
                f"clip {self.name!r} blend fades exceed its duration")
        self.weight = finite(self.weight, "clip weight")
        if not 0.0 <= self.weight <= 1.0:
            raise TimelineError("clip weight must be in 0..1")

    @property
    def end(self) -> float:
        return self.start + self.duration

    @property
    def source_span(self) -> float:
        """Source seconds consumed by one pass (before looping)."""
        return self.duration * self.speed

    @property
    def source_out(self) -> float:
        return self.source_in + self.source_span

    @property
    def loop_span(self) -> float:
        """Source seconds in one loop pass.

        Explicit ``loop_length`` wins; otherwise the trimmed source
        (source_in..source_duration); otherwise one full pass.
        """
        if self.loop_length is not None:
            return self.loop_length
        if self.source_duration is not None:
            return self.source_duration - self.source_in
        return self.source_span

    def is_active(self, time: float) -> bool:
        return not self.muted and self.start <= time < self.end

    def source_time_at(self, time: float) -> Optional[float]:
        """Map timeline time to source time; None outside the clip."""
        if not self.is_active(time):
            return None
        local = (time - self.start) * self.speed
        if self.loop:
            span = self.loop_span
            local = local % span
        else:
            span = self.source_span
            local = min(local, span)
        if self.reverse:
            local = span - local
        return self.source_in + local

    def blend_weight_at(self, time: float) -> float:
        """Fade weight 0..1 (smoothstep ramps), times clip weight."""
        if not self.is_active(time):
            return 0.0
        w = 1.0
        if self.blend_in > 0 and time < self.start + self.blend_in:
            w = min(w, _ease("smoothstep", (time - self.start) / self.blend_in))
        if self.blend_out > 0 and time > self.end - self.blend_out:
            w = min(w, _ease("smoothstep", (self.end - time) / self.blend_out))
        return w * self.weight

    def trim(self, start_delta: float = 0.0, end_delta: float = 0.0) -> "Clip":
        """Trim/extend edges; start trim also advances source_in."""
        new_start = self.start + start_delta
        new_duration = self.duration - start_delta + end_delta
        new_source_in = self.source_in + start_delta * self.speed
        if new_start < 0 or new_duration <= 0 or new_source_in < 0:
            raise TimelineError(
                f"trim would make clip {self.name!r} invalid "
                f"(start={new_start}, duration={new_duration}, "
                f"source_in={new_source_in})")
        if self.source_duration is not None and not self.loop and \
                new_source_in + new_duration * self.speed > self.source_duration:
            raise TimelineError(
                f"trim extends clip {self.name!r} past its source end; "
                "enable loop or shorten it")
        self.start, self.duration, self.source_in = (
            new_start, new_duration, new_source_in)
        self.__post_init__()
        return self

    def split(self, at: float) -> tuple["Clip", "Clip"]:
        """Split into two clips at a timeline time inside this clip."""
        if not (self.start < at < self.end):
            raise TimelineError(
                f"split time {at} is outside clip {self.name!r} "
                f"[{self.start}, {self.end})")
        left = copy.deepcopy(self)
        right = copy.deepcopy(self)
        left.duration = at - self.start
        left.blend_out = 0.0
        right.name = f"{self.name}_b"
        right.start = at
        right.duration = self.end - at
        right.source_in = self.source_in + (at - self.start) * self.speed
        right.blend_in = 0.0
        left.__post_init__()
        right.__post_init__()
        return left, right

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "lane": self.lane, "start": self.start,
                "duration": self.duration, "source": self.source,
                "source_in": self.source_in,
                "source_duration": self.source_duration,
                "speed": self.speed, "loop": self.loop,
                "loop_length": self.loop_length,
                "reverse": self.reverse, "blend_in": self.blend_in,
                "blend_out": self.blend_out, "weight": self.weight,
                "muted": self.muted}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Clip":
        return cls(**{k: data[k] for k in (
            "name", "lane", "start", "duration", "source", "source_in",
            "source_duration", "speed", "loop", "loop_length",
            "reverse", "blend_in",
            "blend_out", "weight", "muted") if k in data})


class TimelinePro:
    """Tracks + clips + markers with graph/dope-sheet edit operations."""

    def __init__(self, name: str = "timeline", fps: float = 24.0,
                 duration: float = 10.0) -> None:
        self.name = require_name(name, "timeline name")
        self.fps = finite(fps, "fps")
        if self.fps <= 0:
            raise TimelineError("fps must be > 0")
        self.duration = finite(duration, "duration")
        if self.duration <= 0:
            raise TimelineError("duration must be > 0")
        self.tracks: dict[str, Track] = {}
        self.clips: list[Clip] = []
        self.markers: list[Marker] = []

    # -- tracks -------------------------------------------------------
    def add_track(self, name: str) -> Track:
        if name in self.tracks:
            raise TimelineError(f"track {name!r} already exists")
        track = Track(name=name)
        self.tracks[name] = track
        return track

    def track(self, name: str) -> Track:
        try:
            return self.tracks[name]
        except KeyError:
            raise TimelineError(f"unknown track {name!r}") from None

    def remove_track(self, name: str) -> Track:
        track = self.track(name)
        del self.tracks[name]
        return track

    def duplicate_track(self, name: str, new_name: str) -> Track:
        if new_name in self.tracks:
            raise TimelineError(f"track {new_name!r} already exists")
        clone = Track.from_dict(self.track(name).to_dict())
        clone.name = new_name
        clone.locked = False
        self.tracks[new_name] = clone
        return clone

    def sample(self, time: float) -> dict[str, Value]:
        """All track values at time (muted/empty tracks omitted)."""
        out: dict[str, Value] = {}
        for name in sorted(self.tracks):
            value = self.tracks[name].sample(time)
            if value is not None:
                out[name] = value
        return out

    def sample_frame(self, frame: int) -> dict[str, Value]:
        if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
            raise TimelineError("frame must be a non-negative int")
        return self.sample(frame / self.fps)

    @property
    def frame_count(self) -> int:
        return int(round(self.duration * self.fps))

    # -- graph / dope-sheet key operations ----------------------------
    def copy_keys(self, track: str, t0: float, t1: float, dest_time: float,
                  dest_track: Optional[str] = None,
                  replace: bool = True) -> list[Keyframe]:
        """Copy keys in [t0, t1] so the range start lands at dest_time."""
        source = self.track(track)
        target = self.track(dest_track) if dest_track else source
        target._guard()
        offset = dest_time - t0
        copied = []
        for key in source.keys_between(t0, t1):
            new_time = key.time + offset
            if new_time < 0:
                raise TimelineError("copy would place a key before t=0")
            copied.append(target.add_key(
                new_time, copy.deepcopy(key.value),
                interpolation=key.interpolation,
                out_handle=key.out_handle, in_handle=key.in_handle,
                replace=replace))
        return copied

    def shift_keys(self, track: str, dt: float,
                   t0: Optional[float] = None,
                   t1: Optional[float] = None) -> list[Keyframe]:
        """Move keys (all, or those in [t0, t1]) by dt seconds."""
        tr = self.track(track)
        tr._guard()
        selected = [k for k in tr.keys
                    if (t0 is None or k.time >= t0)
                    and (t1 is None or k.time <= t1)]
        selected_ids = {id(k) for k in selected}
        new_times = [k.time + dt for k in selected]
        if any(t < 0 for t in new_times):
            raise TimelineError("shift would move a key before t=0")
        others = {k.time for k in tr.keys if id(k) not in selected_ids}
        if others & set(new_times):
            raise TimelineError("shift would collide with an unmoved key")
        for key, new_time in zip(selected, new_times):
            key.time = new_time
        tr.keys.sort(key=lambda k: k.time)
        return selected

    def scale_keys(self, track: str, factor: float, anchor: float = 0.0,
                   t0: Optional[float] = None,
                   t1: Optional[float] = None) -> list[Keyframe]:
        """Scale key times about an anchor (graph-editor time scale)."""
        if finite(factor, "scale factor") <= 0:
            raise TimelineError("scale factor must be > 0")
        tr = self.track(track)
        tr._guard()
        selected = [k for k in tr.keys
                    if (t0 is None or k.time >= t0)
                    and (t1 is None or k.time <= t1)]
        selected_ids = {id(k) for k in selected}
        new_times = [anchor + (k.time - anchor) * factor for k in selected]
        if any(t < 0 for t in new_times):
            raise TimelineError("scale would move a key before t=0")
        others = {k.time for k in tr.keys if id(k) not in selected_ids}
        if others & set(new_times):
            raise TimelineError("scale would collide with an unmoved key")
        for key, new_time in zip(selected, new_times):
            key.time = new_time
            key.out_handle = (key.out_handle[0] * factor, key.out_handle[1])
            key.in_handle = (key.in_handle[0] * factor, key.in_handle[1])
        tr.keys.sort(key=lambda k: k.time)
        return selected

    def delete_keys(self, track: str, t0: float, t1: float) -> list[Keyframe]:
        tr = self.track(track)
        tr._guard()
        removed = tr.keys_between(t0, t1)
        tr.keys = [k for k in tr.keys if k not in removed]
        return removed

    def retime(self, factor: float) -> "TimelinePro":
        """Scale the whole timeline (keys, clips, markers, duration).

        factor > 1 makes everything longer/slower.  Clip source_in is
        source time and does not move; clip speed absorbs the change so
        the same source range still plays.
        """
        if finite(factor, "retime factor") <= 0:
            raise TimelineError("retime factor must be > 0")
        for tr in self.tracks.values():
            tr._guard()
        for tr in self.tracks.values():
            for key in tr.keys:
                key.time *= factor
                key.out_handle = (key.out_handle[0] * factor, key.out_handle[1])
                key.in_handle = (key.in_handle[0] * factor, key.in_handle[1])
        for clip in self.clips:
            clip.start *= factor
            clip.duration *= factor
            clip.speed /= factor
            clip.blend_in *= factor
            clip.blend_out *= factor
        for marker in self.markers:
            marker.time *= factor
        self.duration *= factor
        return self

    # -- clips --------------------------------------------------------
    def add_clip(self, clip: Clip) -> Clip:
        if any(c.name == clip.name for c in self.clips):
            raise TimelineError(f"clip {clip.name!r} already exists")
        self.clips.append(clip)
        self.clips.sort(key=lambda c: (c.lane, c.start, c.name))
        return clip

    def clip(self, name: str) -> Clip:
        for clip in self.clips:
            if clip.name == name:
                return clip
        raise TimelineError(f"unknown clip {name!r}")

    def remove_clip(self, name: str) -> Clip:
        clip = self.clip(name)
        self.clips.remove(clip)
        return clip

    def split_clip(self, name: str, at: float) -> tuple[Clip, Clip]:
        clip = self.clip(name)
        left, right = clip.split(at)
        if any(c.name == right.name for c in self.clips if c is not clip):
            raise TimelineError(f"split would duplicate clip {right.name!r}")
        self.clips.remove(clip)
        self.add_clip(left)
        self.add_clip(right)
        return left, right

    def clips_at(self, time: float, lane: Optional[str] = None) -> list[Clip]:
        return [c for c in self.clips
                if c.is_active(time) and (lane is None or c.lane == lane)]

    def overlapping_clips(self, lane: str) -> list[tuple[Clip, Clip]]:
        lane_clips = sorted((c for c in self.clips if c.lane == lane),
                            key=lambda c: c.start)
        pairs = []
        for a, b in zip(lane_clips, lane_clips[1:]):
            if b.start < a.end:
                pairs.append((a, b))
        return pairs

    def sample_lane(self, lane: str, time: float,
                    value_fn: Callable[[Clip, float], Value]
                    ) -> Optional[tuple[Value, float]]:
        """Blend active clips on a lane by their fade weights.

        ``value_fn(clip, source_time)`` supplies each clip's value.
        Returns (blended value, total weight) or None if no clip is
        active / all weights are zero.  Weights are normalized for the
        value; the raw total is returned so callers can blend against
        a base pose when total < 1.
        """
        weighted: list[tuple[Value, float]] = []
        for clip in self.clips_at(time, lane):
            weight = clip.blend_weight_at(time)
            if weight <= 0:
                continue
            source_time = clip.source_time_at(time)
            assert source_time is not None
            weighted.append((_check_value(value_fn(clip, source_time),
                                          "clip value"), weight))
        if not weighted:
            return None
        total = sum(w for _, w in weighted)
        first = weighted[0][0]
        if isinstance(first, tuple):
            blended: Value = tuple(
                sum(v[k] * w for v, w in weighted) / total  # type: ignore[index]
                for k in range(len(first)))
        else:
            blended = sum(v * w for v, w in weighted) / total  # type: ignore[operator]
        return blended, total

    # -- markers ------------------------------------------------------
    def add_marker(self, time: float, name: str, color: str = "yellow",
                   note: str = "") -> Marker:
        marker = Marker(time=time, name=name, color=color, note=note)
        self.markers.append(marker)
        self.markers.sort(key=lambda m: (m.time, m.name))
        return marker

    def remove_marker(self, name: str, time: Optional[float] = None) -> Marker:
        for marker in self.markers:
            if marker.name == name and (time is None or marker.time == time):
                self.markers.remove(marker)
                return marker
        raise TimelineError(f"unknown marker {name!r}")

    def markers_between(self, t0: float, t1: float) -> list[Marker]:
        return [m for m in self.markers if t0 <= m.time <= t1]

    def next_marker(self, time: float) -> Optional[Marker]:
        return next((m for m in self.markers if m.time > time), None)

    def previous_marker(self, time: float) -> Optional[Marker]:
        prev = None
        for marker in self.markers:
            if marker.time < time:
                prev = marker
        return prev

    # -- serialization ------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": TIMELINE_SCHEMA_VERSION,
                "name": self.name, "fps": self.fps,
                "duration": self.duration,
                "tracks": [self.tracks[n].to_dict() for n in sorted(self.tracks)],
                "clips": [c.to_dict() for c in self.clips],
                "markers": [m.to_dict() for m in self.markers]}

    def content_hash(self) -> str:
        return hashlib.sha256(
            canonical_json(self.to_dict()).encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TimelinePro":
        migrated = migrate_timeline_dict(data)
        timeline = cls(name=migrated.get("name", "timeline"),
                       fps=migrated.get("fps", 24.0),
                       duration=migrated.get("duration", 10.0))
        for entry in migrated.get("tracks", []):
            track = Track.from_dict(entry)
            if track.name in timeline.tracks:
                raise TimelineError(f"duplicate track {track.name!r} in file")
            timeline.tracks[track.name] = track
        for entry in migrated.get("clips", []):
            timeline.add_clip(Clip.from_dict(entry))
        for entry in migrated.get("markers", []):
            timeline.markers.append(Marker.from_dict(entry))
        timeline.markers.sort(key=lambda m: (m.time, m.name))
        return timeline


def migrate_timeline_dict(data: Mapping[str, Any]) -> dict[str, Any]:
    """v1: tracks as {name: [[time, value], ...]}, no clips/markers."""
    if not isinstance(data, Mapping):
        raise TimelineError("timeline data must be a mapping")
    version = data.get("schema_version", data.get("version"))
    if version == TIMELINE_SCHEMA_VERSION:
        return copy.deepcopy(dict(data))
    if version == 1:
        tracks = []
        raw_tracks = data.get("tracks", {})
        if isinstance(raw_tracks, Mapping):
            items = sorted(raw_tracks.items())
        else:
            items = [(t["name"], t.get("keys", [])) for t in raw_tracks]
        for name, keys in items:
            tracks.append({
                "name": name, "muted": False, "locked": False,
                "keys": [{"time": k[0], "value": k[1],
                          "interpolation": k[2] if len(k) > 2 else "linear"}
                         for k in keys]})
        return {"schema_version": TIMELINE_SCHEMA_VERSION,
                "name": data.get("name", "timeline"),
                "fps": data.get("fps", 24.0),
                "duration": data.get("duration", 10.0),
                "tracks": tracks, "clips": list(data.get("clips", [])),
                "markers": list(data.get("markers", []))}
    raise TimelineError(
        f"unsupported timeline schema version {version!r}; "
        f"this build reads 1..{TIMELINE_SCHEMA_VERSION}")


# ----------------------------------------------------------------------
# Crash-safe autosave
# ----------------------------------------------------------------------

class Autosaver:
    """Atomic, checksummed autosave with last-good backup recovery.

    save(): serialize -> envelope {version, saved_at, checksum,
    payload} -> write temp file in the same directory -> fsync ->
    copy current good file to ``.bak`` -> os.replace temp over the
    target -> fsync directory.  A crash at any point leaves either the
    old file, the new file, or a recoverable backup; a torn temp file
    is never promoted.  load() verifies the checksum and falls back to
    the backup, reporting which source was used.
    """

    def __init__(self, path: Union[str, Path],
                 interval_seconds: float = 60.0) -> None:
        self.path = Path(path)
        self.backup_path = self.path.with_name(self.path.name + ".bak")
        self.interval_seconds = finite(interval_seconds, "autosave interval")
        if self.interval_seconds < 0:
            raise TimelineError("autosave interval must be >= 0")
        self._last_saved_at: Optional[float] = None
        self._last_hash: Optional[str] = None

    def _envelope(self, timeline: TimelinePro, saved_at: float) -> bytes:
        payload = timeline.to_dict()
        envelope = {
            "autosave_version": 1,
            "saved_at": saved_at,
            "checksum": hashlib.sha256(
                canonical_json(payload).encode("utf-8")).hexdigest(),
            "payload": payload,
        }
        return (json.dumps(envelope, sort_keys=True, ensure_ascii=False,
                           allow_nan=False) + "\n").encode("utf-8")

    @staticmethod
    def _read_envelope(path: Path) -> TimelinePro:
        raw = path.read_bytes()
        envelope = json.loads(raw.decode("utf-8"))
        payload = envelope["payload"]
        expected = hashlib.sha256(
            canonical_json(payload).encode("utf-8")).hexdigest()
        if envelope.get("checksum") != expected:
            raise TimelineError(f"autosave checksum mismatch in {path}")
        return TimelinePro.from_dict(payload)

    def save(self, timeline: TimelinePro, saved_at: float) -> Path:
        finite(saved_at, "saved_at")
        data = self._envelope(timeline, saved_at)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.path.parent), prefix=self.path.name + ".tmp-")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            if self.path.exists():
                # Preserve the previous good file before replacing it.
                try:
                    self._read_envelope(self.path)
                except Exception:
                    pass  # current file already bad; keep older backup
                else:
                    backup_tmp = self.backup_path.with_name(
                        self.backup_path.name + ".tmp")
                    backup_tmp.write_bytes(self.path.read_bytes())
                    os.replace(backup_tmp, self.backup_path)
            os.replace(tmp_path, self.path)
            dir_fd = os.open(str(self.path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        self._last_saved_at = saved_at
        self._last_hash = timeline.content_hash()
        return self.path

    def maybe_save(self, timeline: TimelinePro, now: float,
                   force: bool = False) -> bool:
        """Save if dirty and the interval elapsed (injected clock)."""
        finite(now, "now")
        if not force:
            if self._last_hash == timeline.content_hash():
                return False
            if self._last_saved_at is not None and \
                    now - self._last_saved_at < self.interval_seconds:
                return False
        self.save(timeline, saved_at=now)
        return True

    def load(self) -> tuple[TimelinePro, str]:
        """Return (timeline, source) where source is 'main' or 'backup'."""
        errors = []
        for label, candidate in (("main", self.path),
                                 ("backup", self.backup_path)):
            if not candidate.exists():
                errors.append(f"{label}: missing")
                continue
            try:
                return self._read_envelope(candidate), label
            except Exception as exc:  # corrupt JSON / checksum / schema
                errors.append(f"{label}: {exc}")
        raise TimelineError(
            "no readable autosave (" + "; ".join(errors) + ")")

    def recoverable(self) -> bool:
        try:
            self.load()
            return True
        except TimelineError:
            return False


__all__ = [
    "TIMELINE_SCHEMA_VERSION", "INTERPOLATIONS", "TimelineError",
    "Keyframe", "Track", "Marker", "Clip", "TimelinePro",
    "migrate_timeline_dict", "cubic_bezier", "Autosaver",
]
