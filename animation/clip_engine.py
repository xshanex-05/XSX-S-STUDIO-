"""Clip engine: tracks, markers/events, playback and blending
over plain pose dicts (pure Python, no Blender).

A *pose* is ``dict[str, float | tuple]``: channel name ->
scalar, vector tuple, or quaternion tuple.  Channels whose
name ends in ``_quat`` / ``.quat`` (or that are listed in a
clip's ``quat_channels``) blend by slerp; everything else
lerps component-wise.  This dict is the interchange format --
``animation.clips`` BodyPose/FaceState, Blender bones and the
stop-motion layer can all be adapted to/from it without this
module importing any of them.

Layers of the design
--------------------
Track        one channel, keyframed, sampled at clip time.
Clip         named set of tracks + markers + events + duration.
ClipInstance a clip placed on a timeline: start, speed,
             reverse, loop mode, time remap, blend in/out,
             layer, blend mode (override/additive) and mask.
Layer        ordered stack of instances sharing weight/mode/
             mask defaults (base, upper-body, face, secondary).
ClipEngine   samples the whole stack at a global time and
             reports the events crossed between two times.

Blending rules that matter on screen:
  * Override blends toward the overlay by weight; a channel
    the base lacks blends in from its rest value (0 / zero
    vector / identity quat) so a fading-in layer never pops.
  * Additive adds (overlay - reference) * weight, so a
    breathing or coat-flutter clip authored around a rest
    pose can ride on top of any base performance.  Quaternion
    additive composes the delta rotation instead of adding
    components.
  * Masks are per-channel weights, so upper/lower/face/
    secondary splits feather at the boundary (spine 0.5)
    instead of cutting the body in half.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from animation.curves import (IDENTITY_QUAT, Keyframe, clamp,
                              clamp01, ease, hermite_interp,
                              cubic_bezier, lerp, quat_conjugate,
                              quat_multiply, quat_normalize,
                              quat_slerp, smootherstep, vec_lerp)

__all__ = [
    "Track", "Marker", "Event", "Clip", "TimeRemap",
    "ClipInstance", "Layer", "ClipEngine",
    "CHANNEL_GROUPS", "channel_group", "resolve_mask",
    "is_quat_channel", "rest_value", "blend_poses",
    "blend_layers", "crossfade_poses", "additive_pose",
]

LOOP_MODES = ("once", "loop", "pingpong")
BLEND_MODES = ("override", "additive")

# Channel-name heuristics for group masks.  Explicit masks
# always win; these only classify names like "arm_l_raise",
# "face.blink", "coat_hem_sway" when a caller asks for the
# "upper" / "face" / "secondary" group.
_FACE_TOKENS = ("face", "eye", "brow", "mouth", "jaw", "blink",
                "gaze", "lip", "cheek", "nose", "viseme")
_SECONDARY_TOKENS = ("secondary", "coat", "scarf", "hair",
                     "cloth", "hem", "flutter", "tail")
_LOWER_TOKENS = ("leg", "hip", "foot", "feet", "knee", "ankle",
                 "pelvis", "thigh", "shin", "toe", "heel")
_UPPER_TOKENS = ("arm", "shoulder", "elbow", "wrist", "hand",
                 "finger", "torso", "chest", "spine", "neck",
                 "head", "lean", "twist", "bob")

CHANNEL_GROUPS = ("full", "upper", "lower", "face", "secondary")


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite")
    return out


def channel_group(name):
    """Classify a channel name into face / secondary / lower /
    upper / full (unclassified).  Face wins over upper so
    "head" is upper but "face.head_pitch" style names and
    blink/gaze channels stay in the face layer."""
    if not isinstance(name, str) or not name:
        raise TypeError("channel name must be a non-empty string")
    low = name.lower()
    for group, tokens in (("face", _FACE_TOKENS),
                          ("secondary", _SECONDARY_TOKENS),
                          ("lower", _LOWER_TOKENS),
                          ("upper", _UPPER_TOKENS)):
        if any(tok in low for tok in tokens):
            return group
    return "full"


def resolve_mask(mask, channels):
    """Resolve a mask spec to {channel: weight 0..1}.

    ``mask`` may be None / "full" (all 1), a group name
    ("upper", "lower", "face", "secondary"), an iterable of
    channel names (weight 1), or a dict of explicit weights
    (channels not listed get 0 -- an explicit dict is a
    whitelist, which is what feathered spine splits need).
    """
    channels = list(channels)
    if mask is None or mask == "full":
        return {c: 1.0 for c in channels}
    if isinstance(mask, str):
        if mask not in CHANNEL_GROUPS:
            raise ValueError(f"unknown mask group {mask!r}; "
                             f"known: {CHANNEL_GROUPS}")
        return {c: 1.0 if channel_group(c) == mask else 0.0
                for c in channels}
    if isinstance(mask, dict):
        out = {}
        for c in channels:
            w = _finite(mask.get(c, 0.0), f"mask[{c!r}]")
            out[c] = clamp01(w)
        return out
    try:
        allowed = set(mask)
    except TypeError:
        raise TypeError("mask must be None, a group name, an "
                        "iterable of channels, or a weight dict") \
            from None
    return {c: 1.0 if c in allowed else 0.0 for c in channels}


def is_quat_channel(name, quat_channels=()):
    return name in quat_channels or name.endswith(("_quat", ".quat"))


def rest_value(value, is_quat=False):
    """Rest pose for a channel value: 0 / zero vector /
    identity quaternion."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return 0.0
    seq = tuple(value)
    if is_quat and len(seq) == 4:
        return IDENTITY_QUAT
    return tuple(0.0 for _ in seq)


def _validate_value(value, name):
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a number or tuple")
    if isinstance(value, (int, float)):
        return _finite(value, name)
    if isinstance(value, (tuple, list)):
        if not value:
            raise ValueError(f"{name} tuple must not be empty")
        return tuple(_finite(v, f"{name}[{i}]")
                     for i, v in enumerate(value))
    raise TypeError(f"{name} must be a number or tuple, got "
                    f"{type(value).__name__}")


def validate_pose(pose, name="pose"):
    if not isinstance(pose, dict):
        raise TypeError(f"{name} must be a dict of channels")
    return {str(k): _validate_value(v, f"{name}[{k!r}]")
            for k, v in pose.items()}


# ------------------------------------------------------------------ track

@dataclass(frozen=True)
class Track:
    """One keyframed channel.  Keys are (time, value[, interp])
    or Keyframe objects; values scalar or equal-length tuples
    (vectors, quaternions).  ``interp`` on a key shapes the
    segment starting at that key.  Sampling clamps flat
    outside the key range."""
    channel: str
    keys: tuple
    quat: bool = False

    def __post_init__(self):
        if not isinstance(self.channel, str) or not self.channel:
            raise TypeError("track channel must be a non-empty string")
        raw = list(self.keys)
        if not raw:
            raise ValueError(f"track {self.channel!r} needs keys")
        keys = []
        for i, key in enumerate(raw):
            if isinstance(key, Keyframe):
                keys.append(key)
            elif isinstance(key, (tuple, list)) and len(key) in (2, 3):
                keys.append((key[0], key[1],
                             key[2] if len(key) == 3 else "smooth"))
            else:
                raise TypeError(f"track {self.channel!r} key {i} "
                                f"is not (time, value[, interp])")
        norm = []
        for key in keys:
            if isinstance(key, Keyframe):
                time, value, interp = key.time, key.value, key.interp
                tangent, controls = key.tangent, key.controls
            else:
                time, value, interp = key
                tangent = controls = None
            norm.append((_finite(time, "key time"),
                         _validate_value(value, "key value"),
                         str(interp).lower().replace("-", "_"),
                         tangent, controls))
        for prev, cur in zip(norm, norm[1:]):
            if cur[0] <= prev[0]:
                raise ValueError(f"track {self.channel!r} key times "
                                 f"must strictly increase")
        shapes = {type(v) is float for _, v, *_ in norm}
        if len(shapes) > 1:
            raise ValueError(f"track {self.channel!r} mixes scalar "
                             f"and tuple values")
        lengths = {len(v) for _, v, *_ in norm
                   if isinstance(v, tuple)}
        if len(lengths) > 1:
            raise ValueError(f"track {self.channel!r} tuple lengths "
                             f"differ: {sorted(lengths)}")
        quat = bool(self.quat) or is_quat_channel(self.channel)
        if quat and lengths != {4}:
            raise ValueError(f"quat track {self.channel!r} needs "
                             f"4-tuples")
        object.__setattr__(self, "keys", tuple(norm))
        object.__setattr__(self, "quat", quat)

    @property
    def start(self):
        return self.keys[0][0]

    @property
    def end(self):
        return self.keys[-1][0]

    def sample(self, time):
        time = _finite(time, "time")
        keys = self.keys
        if time <= keys[0][0]:
            return keys[0][1]
        if time >= keys[-1][0]:
            return keys[-1][1]
        for a, b in zip(keys, keys[1:]):
            if time <= b[0]:
                u = (time - a[0]) / (b[0] - a[0])
                interp = a[2]
                if self.quat:
                    # Ease the parameter, then slerp: easing a
                    # rotation must change its speed, never its
                    # path off the unit sphere.
                    return quat_slerp(a[1], b[1], ease(interp, u)
                                      if interp != "slerp" else u)
                if interp == "hermite" and isinstance(a[1], float) \
                        and (a[3] is not None or b[3] is not None):
                    return hermite_interp(a[1], b[1], a[3] or 0.0,
                                          b[3] or 0.0, u,
                                          duration=b[0] - a[0])
                if interp in ("bezier", "cubic_bezier"):
                    if a[4] is None:
                        raise ValueError("bezier key needs controls")
                    u = cubic_bezier(u, *a[4])
                else:
                    u = ease(interp, u)
                if isinstance(a[1], float):
                    return lerp(a[1], b[1], u)
                return vec_lerp(a[1], b[1], u)
        return keys[-1][1]


# ----------------------------------------------------------- markers/events

@dataclass(frozen=True)
class Marker:
    """A named point in clip time (contact, apex, settle...).
    Markers are for authoring/inspection; events are markers
    that fire during playback (footstep sound, prop grab)."""
    time: float
    name: str
    payload: dict = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "time", _finite(self.time, "time"))
        if not isinstance(self.name, str) or not self.name:
            raise TypeError("marker name must be a non-empty string")
        if not isinstance(self.payload, dict):
            raise TypeError("marker payload must be a dict")


Event = Marker


# ------------------------------------------------------------------- clip

@dataclass(frozen=True)
class Clip:
    """A named animation: tracks + markers + events.

    ``duration`` defaults to the last key/marker/event time.
    An explicit longer duration holds the final pose (a beat
    of stillness is authored time, not missing keys)."""
    name: str
    tracks: tuple = ()
    duration: float | None = None
    markers: tuple = ()
    events: tuple = ()
    quat_channels: frozenset = frozenset()

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise TypeError("clip name must be a non-empty string")
        tracks = tuple(self.tracks)
        for track in tracks:
            if not isinstance(track, Track):
                raise TypeError("clip tracks must be Track objects")
        channels = [t.channel for t in tracks]
        if len(set(channels)) != len(channels):
            raise ValueError(f"clip {self.name!r} has duplicate "
                             f"track channels")
        markers = tuple(self.markers)
        events = tuple(self.events)
        for item in markers + events:
            if not isinstance(item, Marker):
                raise TypeError("markers/events must be Marker objects")
        object.__setattr__(self, "tracks", tracks)
        object.__setattr__(self, "markers",
                           tuple(sorted(markers, key=lambda m: m.time)))
        object.__setattr__(self, "events",
                           tuple(sorted(events, key=lambda m: m.time)))
        object.__setattr__(self, "quat_channels",
                           frozenset(self.quat_channels)
                           | {t.channel for t in tracks if t.quat})
        if self.duration is None:
            ends = [t.end for t in tracks] \
                + [m.time for m in markers + events] + [0.0]
            object.__setattr__(self, "duration", max(ends))
        else:
            duration = _finite(self.duration, "duration")
            if duration < 0:
                raise ValueError("clip duration must be >= 0")
            object.__setattr__(self, "duration", duration)
        for item in self.markers + self.events:
            if not 0.0 <= item.time <= self.duration:
                raise ValueError(
                    f"{item.name!r} at {item.time} outside clip "
                    f"{self.name!r} duration {self.duration}")

    @property
    def channels(self):
        return tuple(t.channel for t in self.tracks)

    def sample(self, time):
        """Pose dict at clip-local ``time`` (clamped to the
        clip range; looping/reverse live in ClipInstance)."""
        time = clamp(_finite(time, "time"), 0.0, self.duration) \
            if self.duration > 0 else 0.0
        return {t.channel: t.sample(time) for t in self.tracks}

    def events_between(self, t0, t1, include_start=True):
        """Events in clip time [t0, t1) (or (t0, t1) with
        include_start=False).  Half-open so chained frame
        queries never double-fire."""
        t0, t1 = _finite(t0, "t0"), _finite(t1, "t1")
        if t1 < t0:
            raise ValueError("events_between needs t0 <= t1")
        return [e for e in self.events
                if (e.time >= t0 if include_start else e.time > t0)
                and e.time < t1]

    def marker(self, name):
        for m in self.markers:
            if m.name == name:
                return m
        raise KeyError(f"clip {self.name!r} has no marker {name!r}")


# -------------------------------------------------------------- time remap

@dataclass(frozen=True)
class TimeRemap:
    """Piecewise-linear time warp: keys map normalised input
    0..1 to normalised output 0..1 (slow-in, hold, fast-out
    retiming without re-keying).  Output must be monotonic
    non-decreasing -- time may hold but never run backward
    inside a remap (use reverse playback for that)."""
    keys: tuple

    def __post_init__(self):
        keys = tuple((_finite(k[0], "remap in"),
                      _finite(k[1], "remap out")) for k in self.keys)
        if len(keys) < 2:
            raise ValueError("time remap needs at least two keys")
        if keys[0][0] != 0.0 or keys[-1][0] != 1.0:
            raise ValueError("time remap keys must span 0..1 input")
        for prev, cur in zip(keys, keys[1:]):
            if cur[0] <= prev[0]:
                raise ValueError("remap input must strictly increase")
            if cur[1] < prev[1]:
                raise ValueError("remap output must not decrease")
        for _, out in keys:
            if not 0.0 <= out <= 1.0:
                raise ValueError("remap output must be in 0..1")
        object.__setattr__(self, "keys", keys)

    def __call__(self, u):
        u = clamp01(u)
        for a, b in zip(self.keys, self.keys[1:]):
            if u <= b[0]:
                f = (u - a[0]) / (b[0] - a[0])
                return lerp(a[1], b[1], f)


# ---------------------------------------------------------------- blending

def _blend_value(base, overlay, weight, mode, reference, is_quat):
    if mode == "additive":
        ref = rest_value(overlay, is_quat) if reference is None \
            else reference
        if is_quat:
            delta = quat_multiply(quat_normalize(overlay),
                                  quat_conjugate(quat_normalize(ref)))
            partial = quat_slerp(IDENTITY_QUAT, delta, weight)
            base_q = IDENTITY_QUAT if base is None else base
            return quat_normalize(quat_multiply(partial, base_q))
        if isinstance(overlay, float):
            return (0.0 if base is None else base) \
                + (overlay - ref) * weight
        base_v = rest_value(overlay) if base is None else base
        return tuple(b + (o - r) * weight
                     for b, o, r in zip(base_v, overlay, ref))
    # override
    if is_quat:
        base_q = IDENTITY_QUAT if base is None else base
        return quat_slerp(base_q, overlay, weight)
    if isinstance(overlay, float):
        return lerp(0.0 if base is None else base, overlay, weight)
    base_v = rest_value(overlay) if base is None else base
    return vec_lerp(base_v, overlay, weight)


def blend_poses(base, overlay, weight=1.0, mode="override",
                mask=None, reference=None, quat_channels=()):
    """Blend ``overlay`` onto ``base``; returns a new dict,
    inputs untouched.  ``weight`` is clamped 0..1; per-channel
    effective weight is weight * mask[channel].  Channels only
    in base pass through; channels only in overlay blend in
    from rest (override) or from their delta (additive)."""
    if mode not in BLEND_MODES:
        raise ValueError(f"blend mode must be one of {BLEND_MODES}")
    weight = clamp01(_finite(weight, "weight"))
    base = validate_pose(base or {}, "base")
    overlay = validate_pose(overlay or {}, "overlay")
    reference = validate_pose(reference, "reference") \
        if reference is not None else None
    masks = resolve_mask(mask, overlay.keys())
    out = dict(base)
    for channel, value in overlay.items():
        w = weight * masks[channel]
        if w == 0.0:
            continue
        ref = reference.get(channel) if reference else None
        out[channel] = _blend_value(
            base.get(channel), value, w, mode, ref,
            is_quat_channel(channel, quat_channels)
            and isinstance(value, tuple) and len(value) == 4)
    return out


def additive_pose(pose, reference=None, quat_channels=()):
    """The delta of ``pose`` from ``reference`` (rest by
    default), as a pose dict usable for inspection/debug."""
    pose = validate_pose(pose)
    reference = validate_pose(reference, "reference") \
        if reference is not None else {}
    out = {}
    for channel, value in pose.items():
        ref = reference.get(channel, rest_value(
            value, is_quat_channel(channel, quat_channels)))
        if is_quat_channel(channel, quat_channels) \
                and isinstance(value, tuple) and len(value) == 4:
            out[channel] = quat_multiply(
                quat_normalize(value),
                quat_conjugate(quat_normalize(ref)))
        elif isinstance(value, float):
            out[channel] = value - ref
        else:
            out[channel] = tuple(v - r for v, r in zip(value, ref))
    return out


def crossfade_poses(a, b, u, mask=None, quat_channels=()):
    """Blend pose a -> b by eased u (smootherstep, so the
    crossfade itself has no velocity kink at either end)."""
    return blend_poses(a, b, smootherstep(u), "override",
                       mask, quat_channels=quat_channels)


def blend_layers(base, layers, quat_channels=()):
    """Apply an ordered list of (pose, weight, mode, mask)
    tuples (mask optional) onto ``base``, first to last."""
    out = validate_pose(base or {}, "base")
    for layer in layers:
        if len(layer) == 3:
            pose, weight, mode = layer
            mask = None
        elif len(layer) == 4:
            pose, weight, mode, mask = layer
        else:
            raise ValueError("layer tuple is "
                             "(pose, weight, mode[, mask])")
        out = blend_poses(out, pose, weight, mode, mask,
                          quat_channels=quat_channels)
    return out


# --------------------------------------------------------------- instance

@dataclass
class ClipInstance:
    """A clip placed on a global timeline.

    Playback: local time advances at ``speed`` (negative speed
    or ``reverse=True`` plays backward), starting at
    ``start_time + offset``.  ``loop`` is "once" (holds ends,
    inactive outside), "loop" or "pingpong"; ``repeats`` caps
    loop/pingpong cycles (None = forever, until ``end_time``).
    ``blend_in`` / ``blend_out`` are seconds of smootherstep
    weight envelope at the instance's head/tail -- blend_out
    only applies when the instance actually ends (once mode,
    finite repeats, or end_time set), never mid-loop.
    """
    clip: Clip
    start_time: float = 0.0
    speed: float = 1.0
    reverse: bool = False
    loop: str = "once"
    repeats: int | None = None
    offset: float = 0.0
    blend_in: float = 0.0
    blend_out: float = 0.0
    weight: float = 1.0
    layer: int = 0
    mode: str = "override"
    mask: object = None
    reference: dict | None = None
    remap: TimeRemap | None = None
    end_time: float | None = None

    def __post_init__(self):
        if not isinstance(self.clip, Clip):
            raise TypeError("instance clip must be a Clip")
        self.start_time = _finite(self.start_time, "start_time")
        self.speed = _finite(self.speed, "speed")
        if self.speed == 0.0:
            raise ValueError("speed must be non-zero")
        self.offset = _finite(self.offset, "offset")
        if self.loop not in LOOP_MODES:
            raise ValueError(f"loop must be one of {LOOP_MODES}")
        if self.repeats is not None:
            if isinstance(self.repeats, bool) \
                    or not isinstance(self.repeats, int) \
                    or self.repeats < 1:
                raise ValueError("repeats must be an int >= 1")
            if self.loop == "once" and self.repeats != 1:
                raise ValueError("repeats > 1 needs loop/pingpong")
        for name in ("blend_in", "blend_out"):
            value = _finite(getattr(self, name), name)
            if value < 0:
                raise ValueError(f"{name} must be >= 0")
            setattr(self, name, value)
        self.weight = clamp01(_finite(self.weight, "weight"))
        if self.mode not in BLEND_MODES:
            raise ValueError(f"mode must be one of {BLEND_MODES}")
        if self.remap is not None and not callable(self.remap):
            raise TypeError("remap must be callable (TimeRemap)")
        if self.end_time is not None:
            self.end_time = _finite(self.end_time, "end_time")
            if self.end_time <= self.start_time:
                raise ValueError("end_time must be after start_time")
        if self.clip.duration == 0 and self.loop != "once":
            raise ValueError("cannot loop a zero-duration clip")

    @property
    def _direction(self):
        return -1.0 if (self.reverse or self.speed < 0) else 1.0

    @property
    def cycle_duration(self):
        """Global seconds per play-through (pingpong: there
        and back)."""
        base = self.clip.duration / abs(self.speed)
        return base * 2.0 if self.loop == "pingpong" else base

    @property
    def total_duration(self):
        """Global seconds until the instance ends, or None if
        it runs forever (loop without repeats/end_time)."""
        if self.end_time is not None:
            return self.end_time - self.start_time
        if self.loop == "once":
            return self.cycle_duration
        if self.repeats is not None:
            return self.cycle_duration * self.repeats
        return None

    @property
    def finish_time(self):
        total = self.total_duration
        return None if total is None else self.start_time + total

    def is_active(self, time):
        time = _finite(time, "time")
        if time < self.start_time:
            return False
        finish = self.finish_time
        return finish is None or time <= finish

    def local_time(self, time):
        """Clip-local time at global ``time`` (clamped into
        the clip; check is_active for once-mode bounds)."""
        time = _finite(time, "time")
        elapsed = max(0.0, time - self.start_time) + self.offset
        raw = elapsed * abs(self.speed)      # clip-seconds played
        duration = self.clip.duration
        if duration == 0:
            return 0.0
        if self.loop == "once":
            phase = clamp(raw, 0.0, duration)
        elif self.loop == "loop":
            if self.repeats is not None \
                    and raw >= duration * self.repeats:
                phase = duration
            else:
                phase = raw % duration
        else:                                # pingpong
            cycle = duration * 2.0
            if self.repeats is not None and raw >= cycle * self.repeats:
                phase = 0.0                  # ends back at start
            else:
                p = raw % cycle
                phase = p if p <= duration else cycle - p
        if self.remap is not None:
            phase = self.remap(phase / duration) * duration
        if self._direction < 0:
            phase = duration - phase
        return clamp(phase, 0.0, duration)

    def weight_at(self, time):
        """Blend envelope weight at global ``time``: 0 outside
        the instance, smootherstep ramps for blend in/out."""
        time = _finite(time, "time")
        if not self.is_active(time):
            return 0.0
        w = self.weight
        if self.blend_in > 0:
            w *= smootherstep((time - self.start_time)
                              / self.blend_in)
        finish = self.finish_time
        if self.blend_out > 0 and finish is not None:
            w *= smootherstep((finish - time) / self.blend_out)
        return clamp01(w)

    def sample(self, time):
        """(pose, weight) at global time; pose is {} and
        weight 0 when inactive."""
        w = self.weight_at(time)
        if w == 0.0 and not self.is_active(time):
            return {}, 0.0
        return self.clip.sample(self.local_time(time)), w

    def events_between(self, t0, t1):
        """[(global_time, event)] crossed in [t0, t1),
        chronological.  Handles speed, reverse, loop and
        pingpong expansion; the interval must be finite and
        the expansion is capped so a pathological query
        (looping clip, century-wide window) fails loudly
        instead of hanging."""
        t0, t1 = _finite(t0, "t0"), _finite(t1, "t1")
        if t1 < t0:
            raise ValueError("events_between needs t0 <= t1")
        if t1 == t0 or not self.clip.events:
            return []
        duration = self.clip.duration
        if duration == 0:
            return []
        # Played clip-seconds at the window bounds.  Events
        # are located in "played" space (monotonic even when
        # reversed/pingpong), then mapped back to global time.
        def played(time):
            return (max(0.0, time - self.start_time)
                    + self.offset) * abs(self.speed)

        lo = played(max(t0, self.start_time))
        hi = played(t1)
        end_played = None
        if self.finish_time is not None:
            # cap played time at the instance's real end; an
            # event exactly at the end still fires when the
            # query window extends past it (global check below)
            end_played = (self.finish_time - self.start_time
                          + self.offset) * abs(self.speed)
            hi = min(hi, end_played)
        if hi < lo:
            return []
        cycles = int(hi // duration) - int(lo // duration) + 2
        if cycles > 10000:
            raise ValueError("event window spans too many cycles")
        out = []
        seen = set()       # boundary events map twice (loop seam)
        first_cycle = int(lo // duration)
        for cycle in range(first_cycle, first_cycle + cycles + 1):
            for event in self.clip.events:
                # Position of this event in played space for
                # this cycle, honouring reverse / pingpong.
                if self.loop == "pingpong":
                    # cycle here counts half-cycles (one leg)
                    leg = cycle
                    if self.repeats is not None \
                            and leg >= self.repeats * 2:
                        continue
                    pos = leg * duration + (
                        event.time if leg % 2 == 0
                        else duration - event.time)
                    if self._direction < 0:
                        # reverse flips each leg's local mapping
                        pos = leg * duration + (
                            duration - event.time if leg % 2 == 0
                            else event.time)
                elif self._direction < 0:
                    if self.loop == "once" and cycle > 0:
                        continue
                    if self.repeats is not None \
                            and cycle >= self.repeats:
                        continue
                    pos = cycle * duration + (duration - event.time)
                else:
                    if self.loop == "once" and cycle > 0:
                        continue
                    if self.repeats is not None \
                            and cycle >= self.repeats:
                        continue
                    pos = cycle * duration + event.time
                if lo <= pos < hi or (end_played is not None
                                      and pos == end_played
                                      and pos >= lo):
                    global_t = self.start_time \
                        + (pos / abs(self.speed) - self.offset)
                    key = (round(pos, 9), id(event))
                    if t0 <= global_t < t1 and key not in seen:
                        seen.add(key)
                        out.append((global_t, event))
        out.sort(key=lambda item: item[0])
        return out


# ------------------------------------------------------------------- layer

@dataclass
class Layer:
    """An ordered stack level: instances sampled in list
    order, then the layer's own weight/mode/mask defaults
    apply where an instance does not override them... in
    practice instance settings win; layer weight multiplies,
    layer mask intersects (per-channel min)."""
    name: str
    instances: list = field(default_factory=list)
    weight: float = 1.0
    mask: object = None
    enabled: bool = True

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise TypeError("layer name must be a non-empty string")
        self.weight = clamp01(_finite(self.weight, "weight"))
        for inst in self.instances:
            if not isinstance(inst, ClipInstance):
                raise TypeError("layer instances must be ClipInstance")

    def add(self, instance):
        if not isinstance(instance, ClipInstance):
            raise TypeError("layer instances must be ClipInstance")
        self.instances.append(instance)
        return instance


# ------------------------------------------------------------------ engine

class ClipEngine:
    """Samples layered clip instances into one pose.

    Layers apply in the order added (base first, then
    upper-body, face, secondary -- later layers win where
    they override).  Instances added directly get an
    implicit layer keyed by their ``layer`` index.
    """

    def __init__(self, base_pose=None):
        self.base_pose = validate_pose(base_pose or {}, "base_pose")
        self.layers = []

    def add_layer(self, layer):
        if not isinstance(layer, Layer):
            raise TypeError("add_layer needs a Layer")
        self.layers.append(layer)
        return layer

    def add(self, instance, layer_name=None):
        """Add an instance to a named layer (created at the
        end if missing) or to its numeric layer."""
        if not isinstance(instance, ClipInstance):
            raise TypeError("add needs a ClipInstance")
        name = layer_name or f"layer-{instance.layer}"
        for layer in self.layers:
            if layer.name == name:
                layer.add(instance)
                return instance
        layer = Layer(name, [instance])
        # numeric layers stay sorted among themselves
        self.layers.append(layer)
        self.layers.sort(key=lambda l: (0, int(l.name[6:]))
                         if l.name.startswith("layer-")
                         and l.name[6:].isdigit() else (1, 0))
        return instance

    def sample(self, time, base_pose=None):
        time = _finite(time, "time")
        pose = validate_pose(
            self.base_pose if base_pose is None else base_pose,
            "base_pose")
        for layer in self.layers:
            if not layer.enabled or layer.weight == 0.0:
                continue
            for inst in layer.instances:
                sampled, w = inst.sample(time)
                w *= layer.weight
                if w == 0.0 or not sampled:
                    continue
                mask = inst.mask
                if layer.mask is not None:
                    layer_mask = resolve_mask(layer.mask,
                                              sampled.keys())
                    inst_mask = resolve_mask(mask, sampled.keys())
                    mask = {c: min(layer_mask[c], inst_mask[c])
                            for c in sampled}
                pose = blend_poses(
                    pose, sampled, w, inst.mode, mask,
                    reference=inst.reference,
                    quat_channels=inst.clip.quat_channels)
        return pose

    __call__ = sample

    def events_between(self, t0, t1):
        """All instances' events in [t0, t1), chronological,
        as (global_time, clip_name, event)."""
        out = []
        for layer in self.layers:
            if not layer.enabled:
                continue
            for inst in layer.instances:
                for global_t, event in inst.events_between(t0, t1):
                    out.append((global_t, inst.clip.name, event))
        out.sort(key=lambda item: item[0])
        return out
