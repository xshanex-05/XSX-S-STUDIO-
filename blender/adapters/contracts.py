"""Stable Blender-safe contracts for the pure-python animation systems.

This module is the boundary.  Everything on the pure-python side
(``animation.*``, ``physics.*``, ``environment.*``, ``vfx.*``,
``cinematography.*``, ``blender.lighting_presets``) speaks its own
dialect; everything on the Blender side wants locations, quaternion
rotations, shape-key values, light energies and camera lenses at a
frame.  The dataclasses here are the one vocabulary both sides agree
on, so a shot can be sampled, tested, diffed and serialised with no
Blender installed, and ``blender.adapters.apply`` can push the same
values into a live scene later.

Import safety: no ``bpy`` (or ``mathutils``) import anywhere in this
package at import time.  ``apply.require_bpy()`` imports it lazily,
inside the call that actually needs a scene.

Conventions (fixed; changing one is a breaking change)
------------------------------------------------------
* Blender space: Z up, camera looks along -Z with +Y up in camera
  space, the Leap miniature-set convention (subject near origin,
  camera at -Y looking toward +Y, backdrop at +Y).
* Quaternions are ``(w, x, y, z)``, normalised, matching
  ``animation.curves`` and ``cinematography.camera_rig`` and
  Blender's own ``rotation_quaternion`` order.
* Colours are linear-ish RGB(A) floats in 0..1 (Blender convention).
  The 0..255 tuples used by ``environment``/``vfx`` are converted at
  this boundary, never passed through.
* Body space (character_motion / cloth / hair) is x forward, y DOWN,
  z lateral toward the camera.  :class:`SpaceMapping` converts it;
  nothing else in the package guesses at axes.
* Times are seconds (float), frames are ints.  A contract carries
  both when known so a held stop-motion pose can be keyed on its
  first output frame and left alone for the rest of the hold.
* Contracts are frozen dataclasses of tuples/floats/strings: equal
  inputs produce equal (and hashable, where payloads allow) values,
  and ``to_dict()`` is JSON-serialisable for golden-file diffs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

__all__ = [
    "Vec2", "Vec3", "Quat", "RGB", "RGBA", "IDENTITY_QUAT",
    "finite", "vec2", "vec3", "quat", "rgb", "rgba", "clamp01",
    "quat_multiply", "quat_rotate", "quat_from_euler_deg",
    "quat_look_at", "euler_deg_from_quat",
    "SpaceMapping",
    "Transform", "EventContract", "PoseFrame",
    "IKTargetContract", "FingerContract", "ThumbContract",
    "HandGripContract", "FacialReplacementContract",
    "PointFrameContract", "HairFrameContract",
    "ParticleContract", "ParticleFrameContract",
    "WeatherContract", "PropContract", "LayerContract",
    "LightContract", "LightingFrameContract", "CameraContract",
    "FrameTiming",
]

Vec2 = tuple
Vec3 = tuple
Quat = tuple
RGB = tuple
RGBA = tuple
IDENTITY_QUAT = (1.0, 0.0, 0.0, 0.0)


# ------------------------------------------------------------ validation
def finite(value, name="value"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("%s must be a number, got %s"
                        % (name, type(value).__name__))
    out = float(value)
    if not math.isfinite(out):
        raise ValueError("%s must be finite, got %r" % (name, value))
    return out


def _vec(value, length, name):
    if isinstance(value, (str, bytes)) or not hasattr(value, "__len__"):
        raise TypeError("%s must be a %d-tuple" % (name, length))
    items = tuple(value)
    if len(items) != length:
        raise ValueError("%s must have %d components, got %d"
                         % (name, length, len(items)))
    return tuple(finite(v, "%s[%d]" % (name, i))
                 for i, v in enumerate(items))


def vec2(value, name="vec2"):
    return _vec(value, 2, name)


def vec3(value, name="vec3"):
    return _vec(value, 3, name)


def clamp01(value):
    return max(0.0, min(1.0, finite(value)))


def quat(value, name="quaternion"):
    q = _vec(value, 4, name)
    norm = math.sqrt(sum(c * c for c in q))
    if norm < 1e-12:
        raise ValueError("%s must not be the zero quaternion" % name)
    return tuple(c / norm for c in q)


def rgb(value, name="colour"):
    """RGB floats, clamped into 0..1 (values above 1 are a caller
    passing 0..255 by mistake only if they exceed 1 by a lot; the
    clamp keeps a slightly-hot emissive tint from breaking a bake,
    and ``rgb255`` in environment.py is the explicit 255 path)."""
    return tuple(clamp01(c) for c in _vec(value, 3, name))


def rgba(value, name="colour"):
    items = tuple(value)
    if len(items) == 3:
        return rgb(items, name) + (1.0,)
    return tuple(clamp01(c) for c in _vec(items, 4, name))


def _name(value, what="name"):
    if not isinstance(value, str) or not value:
        raise TypeError("%s must be a non-empty string" % what)
    return value


def _frame(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("frame must be an int or None")
    return value


def _time(value):
    return None if value is None else finite(value, "time")


# ------------------------------------------------------------ quaternions
def quat_multiply(a, b):
    aw, ax, ay, az = quat(a)
    bw, bx, by, bz = quat(b)
    return quat((
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw))


def quat_rotate(q, v):
    w, x, y, z = quat(q)
    vx, vy, vz = vec3(v)
    # v' = v + 2 * cross(q_xyz, cross(q_xyz, v) + w * v)
    cx = y * vz - z * vy + w * vx
    cy = z * vx - x * vz + w * vy
    cz = x * vy - y * vx + w * vz
    return (vx + 2.0 * (y * cz - z * cy),
            vy + 2.0 * (z * cx - x * cz),
            vz + 2.0 * (x * cy - y * cx))


def _axis_quat(axis, angle_rad):
    half = angle_rad / 2.0
    s = math.sin(half)
    return (math.cos(half), axis[0] * s, axis[1] * s, axis[2] * s)


def quat_from_euler_deg(euler_deg, order="XYZ"):
    """Euler degrees -> quaternion.  ``order`` names the intrinsic
    application order as in Blender (``XYZ`` applies X, then Y, then
    Z in local space), so the composed quaternion is qz * qy * qx."""
    ex, ey, ez = (math.radians(v) for v in vec3(euler_deg, "euler_deg"))
    parts = {"X": _axis_quat((1.0, 0.0, 0.0), ex),
             "Y": _axis_quat((0.0, 1.0, 0.0), ey),
             "Z": _axis_quat((0.0, 0.0, 1.0), ez)}
    if sorted(order) != ["X", "Y", "Z"]:
        raise ValueError("euler order must be a permutation of XYZ")
    out = IDENTITY_QUAT
    for axis in order:
        out = quat_multiply(parts[axis], out)
    return out


def euler_deg_from_quat(q):
    """XYZ euler degrees for display/inspection (gimbal-clamped)."""
    w, x, y, z = quat(q)
    sinr = 2.0 * (w * x + y * z)
    cosr = 1.0 - 2.0 * (x * x + y * y)
    roll = math.atan2(sinr, cosr)
    sinp = max(-1.0, min(1.0, 2.0 * (w * y - z * x)))
    pitch = math.asin(sinp)
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    yaw = math.atan2(siny, cosy)
    return (math.degrees(roll), math.degrees(pitch),
            math.degrees(yaw))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _norm3(v, fallback=None):
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-12:
        if fallback is None:
            raise ValueError("cannot normalise a zero vector")
        return fallback
    return tuple(c / n for c in v)


def quat_look_at(position, target, up_hint=(0.0, 0.0, 1.0)):
    """Orientation whose -Z points from ``position`` to ``target``
    (Blender camera/light convention), +Y as close to ``up_hint``
    as the geometry allows.  Implemented here, not imported from
    cinematography, so contracts stay dependency-free; the camera
    adapter cross-checks the two agree."""
    pos, tgt = vec3(position, "position"), vec3(target, "target")
    forward = _norm3(tuple(t - p for t, p in zip(tgt, pos)))
    back = tuple(-c for c in forward)
    up = vec3(up_hint, "up_hint")
    right = _cross(up, back)
    if math.sqrt(sum(c * c for c in right)) < 1e-9:
        # looking straight along the up hint: pick any stable right
        alt = (0.0, 1.0, 0.0) if abs(back[1]) < 0.9 else (1.0, 0.0, 0.0)
        right = _cross(alt, back)
    right = _norm3(right)
    true_up = _cross(back, right)
    # rotation matrix columns are the local axes in world space
    m = ((right[0], true_up[0], back[0]),
         (right[1], true_up[1], back[1]),
         (right[2], true_up[2], back[2]))
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        q = (0.25 * s, (m[2][1] - m[1][2]) / s,
             (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2.0
        q = ((m[2][1] - m[1][2]) / s, 0.25 * s,
             (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s)
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2.0
        q = ((m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s,
             0.25 * s, (m[1][2] + m[2][1]) / s)
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2.0
        q = ((m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s,
             (m[1][2] + m[2][1]) / s, 0.25 * s)
    return quat(q)


# ------------------------------------------------------------ space mapping
@dataclass(frozen=True)
class SpaceMapping:
    """Body space (x forward, y down, z toward camera) -> Blender.

    ``scale`` is Blender units per body unit (the detective is ~7
    head-units tall; scale 0.25 makes a ~1.75 m figure).  ``origin``
    is where body-space (0, ground_y, 0) lands.  ``ground_y`` is the
    body-space y of the floor, so feet authored on the ground sit at
    ``origin[2]`` instead of below it.  Lateral body z (toward the
    camera) maps to -Y, because the set camera sits at -Y.
    ``flip_x`` mirrors forward for a character authored facing -X.
    """
    scale: float = 1.0
    origin: Vec3 = (0.0, 0.0, 0.0)
    ground_y: float = 0.0
    flip_x: bool = False

    def __post_init__(self):
        scale = finite(self.scale, "scale")
        if scale <= 0:
            raise ValueError("scale must be > 0")
        object.__setattr__(self, "scale", scale)
        object.__setattr__(self, "origin", vec3(self.origin, "origin"))
        object.__setattr__(self, "ground_y",
                           finite(self.ground_y, "ground_y"))
        object.__setattr__(self, "flip_x", bool(self.flip_x))

    def point2d(self, point, lateral=0.0):
        x, y = vec2(point, "point2d")
        lat = finite(lateral, "lateral")
        sx = -self.scale if self.flip_x else self.scale
        return (self.origin[0] + sx * x,
                self.origin[1] - self.scale * lat,
                self.origin[2] + self.scale * (self.ground_y - y))

    def point3d(self, point):
        """Body-space (x, y_down, z_lateral) -> Blender."""
        x, y, z = vec3(point, "point3d")
        return self.point2d((x, y), lateral=z)

    def direction2d(self, direction, lateral=0.0):
        """A body-space direction (no origin/ground offset)."""
        x, y = vec2(direction, "direction2d")
        lat = finite(lateral, "lateral")
        sx = -1.0 if self.flip_x else 1.0
        return _norm3((sx * x, -lat, -y), fallback=(1.0, 0.0, 0.0))

    def inverse2d(self, blender_point):
        x, y, z = vec3(blender_point, "blender_point")
        sx = -self.scale if self.flip_x else self.scale
        return ((x - self.origin[0]) / sx,
                self.ground_y - (z - self.origin[2]) / self.scale,
                -(y - self.origin[1]) / self.scale)

    def length(self, body_length):
        return finite(body_length, "length") * self.scale


# ------------------------------------------------------------ transforms
@dataclass(frozen=True)
class Transform:
    """One object's placement at one instant: the pose->transform
    dict value.  ``name`` is the Blender object/bone/empty name the
    caller will look up; the adapter never creates objects."""
    name: str
    location: Vec3 = (0.0, 0.0, 0.0)
    rotation_quaternion: Quat = IDENTITY_QUAT
    scale: Vec3 = (1.0, 1.0, 1.0)
    frame: int = None
    time: float = None

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name))
        object.__setattr__(self, "location",
                           vec3(self.location, "location"))
        object.__setattr__(self, "rotation_quaternion",
                           quat(self.rotation_quaternion))
        scale = self.scale
        if isinstance(scale, (int, float)) and not isinstance(scale, bool):
            scale = (scale, scale, scale)
        object.__setattr__(self, "scale", vec3(scale, "scale"))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    @property
    def rotation_euler_deg(self):
        return euler_deg_from_quat(self.rotation_quaternion)

    def with_frame(self, frame, time=None):
        return Transform(self.name, self.location,
                         self.rotation_quaternion, self.scale,
                         frame, self.time if time is None else time)

    def to_dict(self):
        return {"name": self.name, "location": list(self.location),
                "rotation_quaternion": list(self.rotation_quaternion),
                "scale": list(self.scale), "frame": self.frame,
                "time": self.time}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], tuple(data["location"]),
                   tuple(data["rotation_quaternion"]),
                   tuple(data["scale"]), data.get("frame"),
                   data.get("time"))


@dataclass(frozen=True)
class EventContract:
    """A clip event that fired (prop grab, footstep, settle...).
    ``payload`` is stored as sorted (key, value) pairs so the
    contract stays comparable; values must be scalars/tuples."""
    name: str
    time: float
    frame: int = None
    clip: str = ""
    payload: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name, "event name"))
        object.__setattr__(self, "time", finite(self.time, "time"))
        object.__setattr__(self, "frame", _frame(self.frame))
        raw = self.payload
        if isinstance(raw, dict):
            items = sorted(raw.items())
        else:
            items = sorted(tuple(raw))
        clean = []
        for key, value in items:
            if isinstance(value, (list, tuple)):
                value = tuple(finite(v, "payload value")
                              if isinstance(v, (int, float))
                              and not isinstance(v, bool) else v
                              for v in value)
            elif isinstance(value, (int, float)) \
                    and not isinstance(value, bool):
                value = finite(value, "payload value")
            elif not isinstance(value, (str, bool)) and value is not None:
                raise TypeError("event payload values must be scalars "
                                "or tuples, got %s"
                                % type(value).__name__)
            clean.append((str(key), value))
        object.__setattr__(self, "payload", tuple(clean))

    def payload_dict(self):
        return dict(self.payload)

    def to_dict(self):
        return {"name": self.name, "time": self.time,
                "frame": self.frame, "clip": self.clip,
                "payload": {k: list(v) if isinstance(v, tuple) else v
                            for k, v in self.payload}}


@dataclass(frozen=True)
class PoseFrame:
    """A whole sampled pose: named transforms + scalar channels +
    the events that fired arriving at this frame.  Scalars are the
    channels with no transform home (grip amount, blink, weight) --
    kept, never dropped, so nothing authored is silently lost."""
    time: float
    frame: int = None
    transforms: tuple = ()
    scalars: tuple = ()
    events: tuple = ()
    label: str = ""

    def __post_init__(self):
        object.__setattr__(self, "time", finite(self.time, "time"))
        object.__setattr__(self, "frame", _frame(self.frame))
        transforms = tuple(self.transforms)
        for item in transforms:
            if not isinstance(item, Transform):
                raise TypeError("transforms must be Transform objects")
        names = [t.name for t in transforms]
        if len(set(names)) != len(names):
            raise ValueError("duplicate transform names: %s" % names)
        object.__setattr__(self, "transforms",
                           tuple(sorted(transforms,
                                        key=lambda t: t.name)))
        raw = self.scalars
        items = raw.items() if isinstance(raw, dict) else raw
        object.__setattr__(self, "scalars", tuple(sorted(
            (str(k), finite(v, "scalar %s" % k)) for k, v in items)))
        events = tuple(self.events)
        for item in events:
            if not isinstance(item, EventContract):
                raise TypeError("events must be EventContract objects")
        object.__setattr__(self, "events", events)

    def transform_dict(self):
        return {t.name: t for t in self.transforms}

    def scalar_dict(self):
        return dict(self.scalars)

    def to_dict(self):
        return {"time": self.time, "frame": self.frame,
                "label": self.label,
                "transforms": [t.to_dict() for t in self.transforms],
                "scalars": dict(self.scalars),
                "events": [e.to_dict() for e in self.events]}


# ------------------------------------------------------------ IK / hand
@dataclass(frozen=True)
class IKTargetContract:
    """A solved two-bone chain in Blender space, plus the target it
    was solved for.  ``reached``/``limited`` are carried through so
    a scene builder can warn instead of silently stretching a limb.
    Pitch/yaw/roll are the end-effector frame (foot roll, hand
    orientation) in degrees."""
    name: str
    root: Vec3
    mid: Vec3
    end: Vec3
    target: Vec3
    pole_direction: Vec3 = (0.0, 0.0, 1.0)
    flexion_deg: float = 0.0
    extension: float = 0.0
    reached: bool = True
    limited: bool = False
    weight: float = 1.0
    pitch_deg: float = 0.0
    yaw_deg: float = 0.0
    roll_deg: float = 0.0
    frame: int = None
    time: float = None

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name))
        for field_name in ("root", "mid", "end", "target"):
            object.__setattr__(self, field_name,
                               vec3(getattr(self, field_name),
                                    field_name))
        object.__setattr__(self, "pole_direction",
                           _norm3(vec3(self.pole_direction,
                                       "pole_direction"),
                                  fallback=(0.0, 0.0, 1.0)))
        for field_name in ("flexion_deg", "extension", "weight",
                           "pitch_deg", "yaw_deg", "roll_deg"):
            object.__setattr__(self, field_name,
                               finite(getattr(self, field_name),
                                      field_name))
        object.__setattr__(self, "reached", bool(self.reached))
        object.__setattr__(self, "limited", bool(self.limited))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    @property
    def error(self):
        return math.sqrt(sum((a - b) ** 2
                             for a, b in zip(self.end, self.target)))

    def transforms(self, root_name=None, mid_name=None, end_name=None):
        """Joint empties/bone targets for the chain, end effector
        carrying the pitch/yaw/roll orientation."""
        end_quat = quat_from_euler_deg(
            (self.pitch_deg, self.yaw_deg, self.roll_deg))
        return (
            Transform(root_name or self.name + "_root", self.root,
                      frame=self.frame, time=self.time),
            Transform(mid_name or self.name + "_mid", self.mid,
                      frame=self.frame, time=self.time),
            Transform(end_name or self.name + "_end", self.end,
                      end_quat, frame=self.frame, time=self.time),
        )

    def to_dict(self):
        return {"name": self.name, "root": list(self.root),
                "mid": list(self.mid), "end": list(self.end),
                "target": list(self.target),
                "pole_direction": list(self.pole_direction),
                "flexion_deg": self.flexion_deg,
                "extension": self.extension,
                "reached": self.reached, "limited": self.limited,
                "weight": self.weight, "pitch_deg": self.pitch_deg,
                "yaw_deg": self.yaw_deg, "roll_deg": self.roll_deg,
                "frame": self.frame, "time": self.time}


@dataclass(frozen=True)
class FingerContract:
    name: str
    base_deg: float
    mid_deg: float
    tip_deg: float
    spread_deg: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name, "finger"))
        for field_name in ("base_deg", "mid_deg", "tip_deg",
                           "spread_deg"):
            object.__setattr__(self, field_name,
                               finite(getattr(self, field_name),
                                      field_name))

    @property
    def curls_deg(self):
        return (self.base_deg, self.mid_deg, self.tip_deg)

    def joint_rotations_rad(self, side="R"):
        """{bone_name: (x, y, z) euler radians} for this finger.

        Convention: flexion rotates about local X, spread about
        local Z on the base joint only.  A rig whose finger bones
        flex about another axis remaps here, in one place, instead
        of every scene script re-deriving it.  ``side`` is the
        Blender bone suffix convention (``.L`` / ``.R``); pass
        ``""`` for unsuffixed rigs."""
        suffix = ("." + side) if side else ""
        return {
            "finger_%s_base%s" % (self.name, suffix):
                (math.radians(self.base_deg), 0.0,
                 math.radians(self.spread_deg)),
            "finger_%s_mid%s" % (self.name, suffix):
                (math.radians(self.mid_deg), 0.0, 0.0),
            "finger_%s_tip%s" % (self.name, suffix):
                (math.radians(self.tip_deg), 0.0, 0.0),
        }

    def to_dict(self):
        return {"name": self.name, "base_deg": self.base_deg,
                "mid_deg": self.mid_deg, "tip_deg": self.tip_deg,
                "spread_deg": self.spread_deg}


@dataclass(frozen=True)
class ThumbContract:
    base_deg: float = 12.0
    tip_deg: float = 14.0
    oppose: float = 0.15
    angle_deg: float = 38.0

    def __post_init__(self):
        for field_name in ("base_deg", "tip_deg", "oppose",
                           "angle_deg"):
            object.__setattr__(self, field_name,
                               finite(getattr(self, field_name),
                                      field_name))

    def joint_rotations_rad(self, side="R"):
        suffix = ("." + side) if side else ""
        return {
            "thumb_base%s" % suffix:
                (math.radians(self.base_deg), 0.0,
                 math.radians(self.angle_deg)),
            "thumb_tip%s" % suffix:
                (math.radians(self.tip_deg), 0.0, 0.0),
        }

    def to_dict(self):
        return {"base_deg": self.base_deg, "tip_deg": self.tip_deg,
                "oppose": self.oppose, "angle_deg": self.angle_deg}


@dataclass(frozen=True)
class HandGripContract:
    """A finger-level hand pose, optionally seated on a prop.

    ``prop_*`` fields are the geometric fit verdict from
    ``hand_system.check_prop_fit`` when a prop was involved, else
    empty/None: a grip that merely closes (no prop) and a grip that
    holds (contact, wrap, no penetration) must not look the same
    downstream, because only the second may parent the prop."""
    side: str = "R"
    grip: float = 0.0
    contact: float = 0.0
    spread: float = 0.42
    cup: float = 0.3
    fingers: tuple = ()
    thumb: ThumbContract = field(default_factory=ThumbContract)
    state: str = "custom"
    prop_verdict: str = ""
    prop_score: float = None
    prop_wrap_deg: float = None
    prop_penetration: float = None
    prop_contact_count: int = None
    frame: int = None
    time: float = None

    def __post_init__(self):
        if self.side not in ("L", "R", ""):
            raise ValueError("side must be 'L', 'R' or ''")
        for field_name in ("grip", "contact", "spread", "cup"):
            object.__setattr__(self, field_name,
                               clamp01(getattr(self, field_name)))
        fingers = tuple(self.fingers)
        for finger in fingers:
            if not isinstance(finger, FingerContract):
                raise TypeError("fingers must be FingerContract objects")
        object.__setattr__(self, "fingers", fingers)
        if not isinstance(self.thumb, ThumbContract):
            raise TypeError("thumb must be a ThumbContract")
        for field_name in ("prop_score", "prop_wrap_deg",
                           "prop_penetration"):
            value = getattr(self, field_name)
            object.__setattr__(self, field_name,
                               None if value is None
                               else finite(value, field_name))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    @property
    def holding(self):
        """True only when a prop fit says the fingers seat on it."""
        return self.prop_verdict == "contact" and self.contact > 0.0

    def joint_rotations_rad(self):
        out = {}
        for finger in self.fingers:
            out.update(finger.joint_rotations_rad(self.side))
        out.update(self.thumb.joint_rotations_rad(self.side))
        return out

    def to_dict(self):
        return {"side": self.side, "grip": self.grip,
                "contact": self.contact, "spread": self.spread,
                "cup": self.cup, "state": self.state,
                "fingers": [f.to_dict() for f in self.fingers],
                "thumb": self.thumb.to_dict(),
                "prop_verdict": self.prop_verdict,
                "prop_score": self.prop_score,
                "prop_wrap_deg": self.prop_wrap_deg,
                "prop_penetration": self.prop_penetration,
                "prop_contact_count": self.prop_contact_count,
                "frame": self.frame, "time": self.time}


# ------------------------------------------------------------ facial
@dataclass(frozen=True)
class FacialReplacementContract:
    """Facial performance in both Blender dialects at once:

    * ``shape_keys`` -- continuous 0..1 values for a morph rig
      (signed channels split into positive/negative keys, e.g.
      smile/frown, brow_raise/brow_lower, gaze_left/gaze_right).
    * replacement parts -- discrete named pieces (``mouth_part``,
      ``brow_part``, ``eye_part``, ``gaze_part``) for clay/cut-out
      replacement animation, where the pose is swapped, never
      in-betweened.  ``replacement_key`` is the combined part-set
      name a scene builder toggles visibility on.

    ``channels`` keeps the raw signed values so nothing is lost in
    either translation."""
    expression: str = "neutral"
    viseme: str = "rest"
    mode: str = "smooth"
    channels: tuple = ()
    shape_keys: tuple = ()
    mouth_part: str = "mouth_rest"
    brow_part: str = "brow_neutral"
    eye_part: str = "eyes_open"
    gaze_part: str = "gaze_centre"
    blink: float = 0.0
    gaze: Vec2 = (0.3, 0.0)
    frame: int = None
    time: float = None

    def __post_init__(self):
        if self.mode not in ("smooth", "replacement"):
            raise ValueError("mode must be 'smooth' or 'replacement'")
        for attr in ("channels", "shape_keys"):
            raw = getattr(self, attr)
            items = raw.items() if isinstance(raw, dict) else raw
            object.__setattr__(self, attr, tuple(sorted(
                (str(k), finite(v, "%s %s" % (attr, k)))
                for k, v in items)))
        object.__setattr__(self, "blink", clamp01(self.blink))
        object.__setattr__(self, "gaze", vec2(self.gaze, "gaze"))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    @property
    def replacement_key(self):
        return "%s|%s|%s|%s" % (self.mouth_part, self.brow_part,
                                self.eye_part, self.gaze_part)

    def channel_dict(self):
        return dict(self.channels)

    def shape_key_dict(self):
        return dict(self.shape_keys)

    def visible_parts(self):
        return (self.mouth_part, self.brow_part, self.eye_part,
                self.gaze_part)

    def to_dict(self):
        return {"expression": self.expression, "viseme": self.viseme,
                "mode": self.mode, "channels": dict(self.channels),
                "shape_keys": dict(self.shape_keys),
                "mouth_part": self.mouth_part,
                "brow_part": self.brow_part,
                "eye_part": self.eye_part,
                "gaze_part": self.gaze_part,
                "replacement_key": self.replacement_key,
                "blink": self.blink, "gaze": list(self.gaze),
                "frame": self.frame, "time": self.time}


# ------------------------------------------------------------ points / hair
@dataclass(frozen=True)
class PointFrameContract:
    """One baked cloth (or generic point-set) frame in Blender
    space.  ``pinned`` marks anchors so an applier can leave them
    to the rig instead of the bake."""
    name: str
    points: tuple
    pinned: tuple = ()
    profile: str = ""
    frame: int = None
    time: float = None

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name))
        points = tuple(vec3(p, "point") for p in self.points)
        if not points:
            raise ValueError("a point frame needs at least one point")
        object.__setattr__(self, "points", points)
        pinned = tuple(bool(p) for p in self.pinned)
        if pinned and len(pinned) != len(points):
            raise ValueError("pinned must match the point count")
        object.__setattr__(self, "pinned",
                           pinned or (False,) * len(points))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    def to_dict(self):
        return {"name": self.name,
                "points": [list(p) for p in self.points],
                "pinned": list(self.pinned), "profile": self.profile,
                "frame": self.frame, "time": self.time}


@dataclass(frozen=True)
class HairFrameContract:
    """One baked hair frame: ``groups`` is ((group_name, strands),)
    with each strand a tuple of Blender-space points root->tip --
    exactly the shape a curve object per strand consumes."""
    groups: tuple
    mode: str = "smooth"
    frame: int = None
    time: float = None

    def __post_init__(self):
        if self.mode not in ("smooth", "held"):
            raise ValueError("mode must be 'smooth' or 'held'")
        raw = self.groups
        items = raw.items() if isinstance(raw, dict) else raw
        groups = []
        for name, strands in items:
            clean = tuple(tuple(vec3(p, "hair point") for p in strand)
                          for strand in strands)
            if not clean or any(len(s) < 2 for s in clean):
                raise ValueError("hair group %r needs strands of "
                                 ">= 2 points" % name)
            groups.append((str(name), clean))
        if not groups:
            raise ValueError("a hair frame needs at least one group")
        object.__setattr__(self, "groups", tuple(sorted(groups)))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    def group_dict(self):
        return dict(self.groups)

    @property
    def strand_count(self):
        return sum(len(strands) for _, strands in self.groups)

    def to_dict(self):
        return {"mode": self.mode, "frame": self.frame,
                "time": self.time,
                "groups": {name: [[list(p) for p in strand]
                                  for strand in strands]
                           for name, strands in self.groups}}


# ------------------------------------------------------------ particles
@dataclass(frozen=True)
class ParticleContract:
    location: Vec3
    velocity: Vec3 = (0.0, 0.0, 0.0)
    size: float = 0.02
    opacity: float = 1.0
    colour: RGBA = (1.0, 1.0, 1.0, 1.0)
    rotation_rad: float = 0.0
    layer: str = ""
    age: float = 0.0
    fraction: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, "location",
                           vec3(self.location, "location"))
        object.__setattr__(self, "velocity",
                           vec3(self.velocity, "velocity"))
        size = finite(self.size, "size")
        if size < 0:
            raise ValueError("particle size must be >= 0")
        object.__setattr__(self, "size", size)
        object.__setattr__(self, "opacity", clamp01(self.opacity))
        object.__setattr__(self, "colour", rgba(self.colour))
        object.__setattr__(self, "rotation_rad",
                           finite(self.rotation_rad, "rotation_rad"))
        object.__setattr__(self, "age", finite(self.age, "age"))
        object.__setattr__(self, "fraction", clamp01(self.fraction))

    def to_dict(self):
        return {"location": list(self.location),
                "velocity": list(self.velocity), "size": self.size,
                "opacity": self.opacity,
                "colour": list(self.colour),
                "rotation_rad": self.rotation_rad,
                "layer": self.layer, "age": self.age,
                "fraction": self.fraction}


@dataclass(frozen=True)
class ParticleFrameContract:
    name: str
    particles: tuple = ()
    frame: int = None
    time: float = None

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name))
        particles = tuple(self.particles)
        for particle in particles:
            if not isinstance(particle, ParticleContract):
                raise TypeError("particles must be ParticleContract "
                                "objects")
        object.__setattr__(self, "particles", particles)
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    def __len__(self):
        return len(self.particles)

    def to_dict(self):
        return {"name": self.name, "frame": self.frame,
                "time": self.time,
                "particles": [p.to_dict() for p in self.particles]}


# ------------------------------------------------------------ environment
@dataclass(frozen=True)
class WeatherContract:
    """Weather at one instant, in Blender units: wind is a Blender
    -space vector, colours are 0..1, ``emission_rate`` is particles
    per second for the named emitter preset."""
    profile: str
    particle: str = "none"
    intensity: float = 1.0
    emission_rate: float = 0.0
    fall_speed: float = 0.0
    wind: Vec3 = (0.0, 0.0, 0.0)
    turbulence: float = 0.0
    size: float = 0.02
    opacity: float = 0.7
    colour: RGB = (0.78, 0.82, 0.88)
    fog_density: float = 0.0
    fog_colour: RGB = (0.67, 0.71, 0.78)
    glow: float = 0.0
    flutter: float = 0.0
    swirl: float = 0.0
    lightning_flash: float = 0.0
    ambient_dim: float = 0.0
    frame: int = None
    time: float = None

    def __post_init__(self):
        object.__setattr__(self, "profile",
                           _name(self.profile, "weather profile"))
        for field_name in ("intensity", "emission_rate",
                           "fall_speed", "turbulence", "size",
                           "fog_density", "glow", "flutter", "swirl"):
            object.__setattr__(self, field_name,
                               finite(getattr(self, field_name),
                                      field_name))
        object.__setattr__(self, "wind", vec3(self.wind, "wind"))
        object.__setattr__(self, "opacity", clamp01(self.opacity))
        object.__setattr__(self, "colour", rgb(self.colour))
        object.__setattr__(self, "fog_colour", rgb(self.fog_colour))
        object.__setattr__(self, "lightning_flash",
                           clamp01(self.lightning_flash))
        object.__setattr__(self, "ambient_dim",
                           clamp01(self.ambient_dim))
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    def to_dict(self):
        return {"profile": self.profile, "particle": self.particle,
                "intensity": self.intensity,
                "emission_rate": self.emission_rate,
                "fall_speed": self.fall_speed,
                "wind": list(self.wind),
                "turbulence": self.turbulence, "size": self.size,
                "opacity": self.opacity,
                "colour": list(self.colour),
                "fog_density": self.fog_density,
                "fog_colour": list(self.fog_colour),
                "glow": self.glow, "flutter": self.flutter,
                "swirl": self.swirl,
                "lightning_flash": self.lightning_flash,
                "ambient_dim": self.ambient_dim,
                "frame": self.frame, "time": self.time}


@dataclass(frozen=True)
class PropContract:
    """A procedurally scattered set prop as a placement: kind and
    variant name the asset, the transform places it, ``params``
    carries the generator's per-prop detail as sorted pairs."""
    kind: str
    variant: str
    transform: Transform
    colour: RGB = (1.0, 1.0, 1.0)
    depth: float = 0.0
    band: str = "midground"
    seed: int = 0
    params: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "kind", _name(self.kind, "prop kind"))
        if not isinstance(self.transform, Transform):
            raise TypeError("transform must be a Transform")
        object.__setattr__(self, "colour", rgb(self.colour))
        object.__setattr__(self, "depth", finite(self.depth, "depth"))
        raw = self.params
        items = raw.items() if isinstance(raw, dict) else raw
        object.__setattr__(self, "params", tuple(sorted(
            (str(k), v) for k, v in items)))

    def to_dict(self):
        return {"kind": self.kind, "variant": self.variant,
                "transform": self.transform.to_dict(),
                "colour": list(self.colour), "depth": self.depth,
                "band": self.band, "seed": self.seed,
                "params": dict(self.params)}


@dataclass(frozen=True)
class LayerContract:
    """Depth-layer treatment for one plane: where it sits (Blender
    Y), and the parallax/haze/DOF numbers a compositor or scene
    builder applies.  Derived by environment.layers, carried here
    so the scene builder does not re-derive them."""
    name: str
    depth: float
    band: str
    location_y: float
    opacity: float = 1.0
    parallax_factor: float = 1.0
    parallax_offset: Vec2 = (0.0, 0.0)
    scale_factor: float = 1.0
    haze_factor: float = 0.0
    dof_factor: float = 0.0
    blur_radius: float = 0.0
    occlusion_factor: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name, "layer"))
        for field_name in ("depth", "location_y", "parallax_factor",
                           "scale_factor", "blur_radius"):
            object.__setattr__(self, field_name,
                               finite(getattr(self, field_name),
                                      field_name))
        for field_name in ("opacity", "haze_factor", "dof_factor",
                           "occlusion_factor"):
            object.__setattr__(self, field_name,
                               clamp01(getattr(self, field_name)))
        object.__setattr__(self, "parallax_offset",
                           vec2(self.parallax_offset,
                                "parallax_offset"))

    def to_dict(self):
        return {"name": self.name, "depth": self.depth,
                "band": self.band, "location_y": self.location_y,
                "opacity": self.opacity,
                "parallax_factor": self.parallax_factor,
                "parallax_offset": list(self.parallax_offset),
                "scale_factor": self.scale_factor,
                "haze_factor": self.haze_factor,
                "dof_factor": self.dof_factor,
                "blur_radius": self.blur_radius,
                "occlusion_factor": self.occlusion_factor}


# ------------------------------------------------------------ lighting
@dataclass(frozen=True)
class LightContract:
    """One light: Blender type name, placement, colour, energy.
    ``rotation_quaternion`` aims -Z at ``target`` when one is given
    (area/spot/sun convention), else identity."""
    name: str
    kind: str = "AREA"
    location: Vec3 = (0.0, 0.0, 0.0)
    colour: RGB = (1.0, 1.0, 1.0)
    energy: float = 100.0
    target: Vec3 = None
    rotation_quaternion: Quat = None
    size: float = 1.0

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name, "light"))
        kind = str(self.kind).upper()
        if kind not in ("AREA", "POINT", "SUN", "SPOT"):
            raise ValueError("light kind must be AREA/POINT/SUN/SPOT")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "location",
                           vec3(self.location, "location"))
        object.__setattr__(self, "colour", rgb(self.colour))
        energy = finite(self.energy, "energy")
        if energy < 0:
            raise ValueError("light energy must be >= 0")
        object.__setattr__(self, "energy", energy)
        target = None if self.target is None else vec3(self.target,
                                                        "target")
        object.__setattr__(self, "target", target)
        if self.rotation_quaternion is not None:
            rotation = quat(self.rotation_quaternion)
        elif target is not None:
            rotation = quat_look_at(self.location, target)
        else:
            rotation = IDENTITY_QUAT
        object.__setattr__(self, "rotation_quaternion", rotation)
        size = finite(self.size, "size")
        if size <= 0:
            raise ValueError("light size must be > 0")
        object.__setattr__(self, "size", size)

    def transform(self, frame=None, time=None):
        return Transform(self.name, self.location,
                         self.rotation_quaternion,
                         frame=frame, time=time)

    def to_dict(self):
        return {"name": self.name, "kind": self.kind,
                "location": list(self.location),
                "colour": list(self.colour), "energy": self.energy,
                "target": (None if self.target is None
                           else list(self.target)),
                "rotation_quaternion":
                    list(self.rotation_quaternion),
                "size": self.size}


@dataclass(frozen=True)
class LightingFrameContract:
    """A whole lighting state at one instant: sky gradient, sun,
    the area-light rig, atmosphere and grade hints.  This is
    ``blender.lighting_presets.preset_at`` output made typed, so
    ``lighting_system.LightingWorld`` (or any scene builder) can
    consume it without re-reading preset dicts."""
    time: float
    frame: int = None
    sky: tuple = ()
    sky_strength: float = 0.0
    sun_colour: RGB = (1.0, 1.0, 1.0)
    sun_strength: float = 0.0
    sun_direction: Vec3 = (0.0, 1.0, 0.0)
    lights: tuple = ()
    fog_colour: RGB = (0.5, 0.5, 0.5)
    fog_density: float = 0.0
    exposure: float = 0.0
    practical: float = 0.0
    stars: float = 0.0
    godray: float = 0.0
    cloud: RGB = (1.0, 1.0, 1.0)
    horizon_glow: RGB = (1.0, 1.0, 1.0)

    def __post_init__(self):
        object.__setattr__(self, "time", finite(self.time, "time"))
        object.__setattr__(self, "frame", _frame(self.frame))
        sky = tuple(rgb(stop, "sky stop") for stop in self.sky)
        if sky and len(sky) != 4:
            raise ValueError("sky gradient needs exactly 4 stops")
        object.__setattr__(self, "sky", sky)
        for field_name in ("sky_strength", "sun_strength",
                           "fog_density", "exposure", "practical",
                           "godray"):
            object.__setattr__(self, field_name,
                               finite(getattr(self, field_name),
                                      field_name))
        object.__setattr__(self, "sun_colour", rgb(self.sun_colour))
        object.__setattr__(self, "sun_direction",
                           _norm3(vec3(self.sun_direction,
                                       "sun_direction"),
                                  fallback=(0.0, 1.0, 0.0)))
        lights = tuple(self.lights)
        for light in lights:
            if not isinstance(light, LightContract):
                raise TypeError("lights must be LightContract objects")
        object.__setattr__(self, "lights", lights)
        object.__setattr__(self, "fog_colour", rgb(self.fog_colour))
        object.__setattr__(self, "stars", clamp01(self.stars))
        object.__setattr__(self, "cloud", rgb(self.cloud))
        object.__setattr__(self, "horizon_glow",
                           rgb(self.horizon_glow))

    def light_dict(self):
        return {light.name: light for light in self.lights}

    def to_dict(self):
        return {"time": self.time, "frame": self.frame,
                "sky": [list(s) for s in self.sky],
                "sky_strength": self.sky_strength,
                "sun_colour": list(self.sun_colour),
                "sun_strength": self.sun_strength,
                "sun_direction": list(self.sun_direction),
                "lights": [light.to_dict() for light in self.lights],
                "fog_colour": list(self.fog_colour),
                "fog_density": self.fog_density,
                "exposure": self.exposure,
                "practical": self.practical, "stars": self.stars,
                "godray": self.godray, "cloud": list(self.cloud),
                "horizon_glow": list(self.horizon_glow)}


# ------------------------------------------------------------ camera
@dataclass(frozen=True)
class CameraContract:
    """Camera placement + lens, ready for a Blender camera object:
    location, quaternion (-Z forward), focal length and sensor in
    mm, f-stop, focus distance in Blender units."""
    name: str = "Cam"
    location: Vec3 = (0.0, -6.0, 1.6)
    rotation_quaternion: Quat = IDENTITY_QUAT
    target: Vec3 = None
    lens_mm: float = 50.0
    sensor_width_mm: float = 36.0
    sensor_height_mm: float = 24.0
    aperture_fstop: float = 2.8
    focus_distance: float = 6.0
    clip_start: float = 0.05
    clip_end: float = 200.0
    frame: int = None
    time: float = None

    def __post_init__(self):
        object.__setattr__(self, "name", _name(self.name, "camera"))
        object.__setattr__(self, "location",
                           vec3(self.location, "location"))
        object.__setattr__(self, "rotation_quaternion",
                           quat(self.rotation_quaternion))
        object.__setattr__(self, "target",
                           None if self.target is None
                           else vec3(self.target, "target"))
        for field_name in ("lens_mm", "sensor_width_mm",
                           "sensor_height_mm", "aperture_fstop",
                           "focus_distance", "clip_start",
                           "clip_end"):
            value = finite(getattr(self, field_name), field_name)
            if value <= 0:
                raise ValueError("%s must be > 0" % field_name)
            object.__setattr__(self, field_name, value)
        if self.clip_end <= self.clip_start:
            raise ValueError("clip_end must exceed clip_start")
        object.__setattr__(self, "frame", _frame(self.frame))
        object.__setattr__(self, "time", _time(self.time))

    @property
    def forward(self):
        return quat_rotate(self.rotation_quaternion, (0.0, 0.0, -1.0))

    @property
    def right(self):
        return quat_rotate(self.rotation_quaternion, (1.0, 0.0, 0.0))

    @property
    def up(self):
        return quat_rotate(self.rotation_quaternion, (0.0, 1.0, 0.0))

    @property
    def horizontal_fov_deg(self):
        return math.degrees(2.0 * math.atan(
            self.sensor_width_mm / (2.0 * self.lens_mm)))

    @property
    def vertical_fov_deg(self):
        return math.degrees(2.0 * math.atan(
            self.sensor_height_mm / (2.0 * self.lens_mm)))

    def transform(self):
        return Transform(self.name, self.location,
                         self.rotation_quaternion,
                         frame=self.frame, time=self.time)

    def to_dict(self):
        return {"name": self.name, "location": list(self.location),
                "rotation_quaternion":
                    list(self.rotation_quaternion),
                "target": (None if self.target is None
                           else list(self.target)),
                "lens_mm": self.lens_mm,
                "sensor_width_mm": self.sensor_width_mm,
                "sensor_height_mm": self.sensor_height_mm,
                "aperture_fstop": self.aperture_fstop,
                "focus_distance": self.focus_distance,
                "clip_start": self.clip_start,
                "clip_end": self.clip_end,
                "frame": self.frame, "time": self.time}


# ------------------------------------------------------------ timing
@dataclass(frozen=True)
class FrameTiming:
    """How one output frame maps to held stop-motion time: the
    output frame/time, which authored pose it shows, that pose's
    authored time, and the first output frame of the hold (the only
    frame that needs a keyframe)."""
    output_frame: int
    output_fps: float
    pose_index: int
    pose_time: float
    pose_fps: float
    first_frame_of_hold: int = None

    def __post_init__(self):
        for field_name in ("output_frame", "pose_index"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value < 0:
                raise ValueError("%s must be an int >= 0" % field_name)
        for field_name in ("output_fps", "pose_fps"):
            value = finite(getattr(self, field_name), field_name)
            if value <= 0:
                raise ValueError("%s must be > 0" % field_name)
            object.__setattr__(self, field_name, value)
        object.__setattr__(self, "pose_time",
                           finite(self.pose_time, "pose_time"))
        first = self.first_frame_of_hold
        if first is None:
            first = self.output_frame
        if isinstance(first, bool) or not isinstance(first, int) \
                or first < 0 or first > self.output_frame:
            raise ValueError("first_frame_of_hold must be an int in "
                             "[0, output_frame]")
        object.__setattr__(self, "first_frame_of_hold", first)

    @property
    def output_time(self):
        return self.output_frame / self.output_fps

    @property
    def is_first_of_hold(self):
        return self.output_frame == self.first_frame_of_hold

    def to_dict(self):
        return {"output_frame": self.output_frame,
                "output_fps": self.output_fps,
                "output_time": self.output_time,
                "pose_index": self.pose_index,
                "pose_time": self.pose_time,
                "pose_fps": self.pose_fps,
                "first_frame_of_hold": self.first_frame_of_hold,
                "is_first_of_hold": self.is_first_of_hold}
