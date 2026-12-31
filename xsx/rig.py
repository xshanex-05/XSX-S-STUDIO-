"""Character and rig specifications, with adapters to the existing
pure-Python IK, facial and hand systems.

A rig here is a *spec*: bones, joint limits, IK/FK chains with pole
targets, foot/hand controls, finger joints and facial channels.  The
Blender layer builds an armature from it; the adapters below let the
core solve two-bone IK, facial poses and hand grips today using
``animation.ik`` / ``animation.facial`` / ``animation.hand_system``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import (ValidationError, choice, finite, non_negative,
                     require_name, unit_interval, vec3)

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
SIDES = ("L", "R")


def _dist(a: tuple, b: tuple) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


@dataclass(frozen=True)
class Bone:
    name: str
    parent: Optional[str] = None
    head: tuple[float, float, float] = (0.0, 0.0, 0.0)
    tail: tuple[float, float, float] = (0.0, 0.0, 0.1)
    roll_deg: float = 0.0
    deform: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_name(self.name, "bone name"))
        if self.parent is not None:
            object.__setattr__(self, "parent",
                               require_name(self.parent, "bone parent"))
            if self.parent == self.name:
                raise ValidationError(f"bone {self.name!r} cannot parent itself")
        object.__setattr__(self, "head", vec3(self.head, "bone head"))
        object.__setattr__(self, "tail", vec3(self.tail, "bone tail"))
        object.__setattr__(self, "roll_deg", finite(self.roll_deg, "roll_deg"))
        if self.length <= 1e-9:
            raise ValidationError(f"bone {self.name!r} has zero length")

    @property
    def length(self) -> float:
        return _dist(self.head, self.tail)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "parent": self.parent,
                "head": list(self.head), "tail": list(self.tail),
                "roll_deg": self.roll_deg, "deform": bool(self.deform)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Bone":
        return cls(name=data["name"], parent=data.get("parent"),
                   head=data.get("head", (0, 0, 0)),
                   tail=data.get("tail", (0, 0, 0.1)),
                   roll_deg=data.get("roll_deg", 0.0),
                   deform=bool(data.get("deform", True)))


@dataclass(frozen=True)
class JointLimit:
    """Flexion limit in degrees for one bone axis (0 = straight)."""

    bone: str
    axis: str = "x"
    min_deg: float = 0.0
    max_deg: float = 150.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "bone", require_name(self.bone, "limit bone"))
        object.__setattr__(self, "axis",
                           choice(self.axis, "limit axis", ("x", "y", "z")))
        object.__setattr__(self, "min_deg", finite(self.min_deg, "min_deg"))
        object.__setattr__(self, "max_deg", finite(self.max_deg, "max_deg"))
        if self.min_deg > self.max_deg:
            raise ValidationError(
                f"joint limit for {self.bone!r}: min_deg > max_deg")

    def clamp(self, flexion_deg: float) -> float:
        value = finite(flexion_deg, "flexion_deg")
        return max(self.min_deg, min(self.max_deg, value))

    def to_dict(self) -> dict[str, Any]:
        return {"bone": self.bone, "axis": self.axis,
                "min_deg": self.min_deg, "max_deg": self.max_deg}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JointLimit":
        return cls(bone=data["bone"], axis=data.get("axis", "x"),
                   min_deg=data.get("min_deg", 0.0),
                   max_deg=data.get("max_deg", 150.0))


@dataclass(frozen=True)
class IKChain:
    """A two-bone (or longer, spec-only) IK chain with pole target
    and an IK/FK blend weight (0 = FK, 1 = IK)."""

    name: str
    bones: tuple[str, ...]
    pole: Optional[tuple[float, float, float]] = None
    target: Optional[tuple[float, float, float]] = None
    ik_fk: float = 1.0
    stretch: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_name(self.name, "chain name"))
        bones = tuple(require_name(b, "chain bone") for b in self.bones)
        if len(bones) < 2:
            raise ValidationError(f"IK chain {self.name!r} needs >= 2 bones")
        if len(set(bones)) != len(bones):
            raise ValidationError(f"IK chain {self.name!r} repeats a bone")
        object.__setattr__(self, "bones", bones)
        if self.pole is not None:
            object.__setattr__(self, "pole", vec3(self.pole, "pole"))
        if self.target is not None:
            object.__setattr__(self, "target", vec3(self.target, "target"))
        object.__setattr__(self, "ik_fk", unit_interval(self.ik_fk, "ik_fk"))
        object.__setattr__(self, "stretch",
                           unit_interval(self.stretch, "stretch"))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "bones": list(self.bones),
                "pole": list(self.pole) if self.pole else None,
                "target": list(self.target) if self.target else None,
                "ik_fk": self.ik_fk, "stretch": self.stretch}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IKChain":
        return cls(name=data["name"], bones=tuple(data["bones"]),
                   pole=data.get("pole"), target=data.get("target"),
                   ik_fk=data.get("ik_fk", 1.0),
                   stretch=data.get("stretch", 0.0))


@dataclass(frozen=True)
class FootControl:
    side: str
    bone: str
    heel_roll_deg: float = 0.0
    toe_roll_deg: float = 0.0
    bank_deg: float = 0.0
    planted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", choice(self.side, "side", SIDES))
        object.__setattr__(self, "bone", require_name(self.bone, "foot bone"))
        for name in ("heel_roll_deg", "toe_roll_deg", "bank_deg"):
            object.__setattr__(self, name, finite(getattr(self, name), name))

    def to_dict(self) -> dict[str, Any]:
        return {"side": self.side, "bone": self.bone,
                "heel_roll_deg": self.heel_roll_deg,
                "toe_roll_deg": self.toe_roll_deg, "bank_deg": self.bank_deg,
                "planted": bool(self.planted)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FootControl":
        return cls(side=data["side"], bone=data["bone"],
                   heel_roll_deg=data.get("heel_roll_deg", 0.0),
                   toe_roll_deg=data.get("toe_roll_deg", 0.0),
                   bank_deg=data.get("bank_deg", 0.0),
                   planted=bool(data.get("planted", False)))


@dataclass(frozen=True)
class HandControl:
    side: str
    bone: str
    grip: float = 0.0
    spread: float = 0.42
    cup: float = 0.3

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", choice(self.side, "side", SIDES))
        object.__setattr__(self, "bone", require_name(self.bone, "hand bone"))
        for name in ("grip", "spread", "cup"):
            object.__setattr__(self, name, unit_interval(getattr(self, name), name))

    def to_dict(self) -> dict[str, Any]:
        return {"side": self.side, "bone": self.bone, "grip": self.grip,
                "spread": self.spread, "cup": self.cup}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HandControl":
        return cls(side=data["side"], bone=data["bone"],
                   grip=data.get("grip", 0.0), spread=data.get("spread", 0.42),
                   cup=data.get("cup", 0.3))


@dataclass(frozen=True)
class FingerSpec:
    side: str
    finger: str
    bones: tuple[str, str, str]  # base / mid / tip
    max_curl_deg: tuple[float, float, float] = (90.0, 110.0, 70.0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", choice(self.side, "side", SIDES))
        object.__setattr__(self, "finger",
                           choice(self.finger, "finger", FINGERS))
        bones = tuple(require_name(b, "finger bone") for b in self.bones)
        if len(bones) != 3:
            raise ValidationError("finger spec needs base/mid/tip bones")
        object.__setattr__(self, "bones", bones)
        curl = tuple(non_negative(v, "max_curl_deg") for v in self.max_curl_deg)
        if len(curl) != 3 or any(v > 180.0 for v in curl):
            raise ValidationError("max_curl_deg must be three values in 0..180")
        object.__setattr__(self, "max_curl_deg", curl)

    def to_dict(self) -> dict[str, Any]:
        return {"side": self.side, "finger": self.finger,
                "bones": list(self.bones),
                "max_curl_deg": list(self.max_curl_deg)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FingerSpec":
        return cls(side=data["side"], finger=data["finger"],
                   bones=tuple(data["bones"]),
                   max_curl_deg=tuple(data.get("max_curl_deg",
                                               (90.0, 110.0, 70.0))))


@dataclass(frozen=True)
class FacialChannel:
    name: str
    minimum: float = 0.0
    maximum: float = 1.0
    default: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name",
                           require_name(self.name, "facial channel"))
        for name in ("minimum", "maximum", "default"):
            object.__setattr__(self, name, finite(getattr(self, name), name))
        if self.minimum > self.maximum:
            raise ValidationError(f"facial channel {self.name!r}: min > max")
        if not self.minimum <= self.default <= self.maximum:
            raise ValidationError(
                f"facial channel {self.name!r}: default outside range")

    def clamp(self, value: float) -> float:
        return max(self.minimum, min(self.maximum, finite(value, self.name)))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "minimum": self.minimum,
                "maximum": self.maximum, "default": self.default}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FacialChannel":
        return cls(name=data["name"], minimum=data.get("minimum", 0.0),
                   maximum=data.get("maximum", 1.0),
                   default=data.get("default", 0.0))


@dataclass
class Rig:
    """A validated rig spec.  Construction fails loudly on missing
    parents, cycles, broken IK chains, or unknown control bones."""

    name: str
    bones: list[Bone] = field(default_factory=list)
    limits: list[JointLimit] = field(default_factory=list)
    ik_chains: list[IKChain] = field(default_factory=list)
    feet: list[FootControl] = field(default_factory=list)
    hands: list[HandControl] = field(default_factory=list)
    fingers: list[FingerSpec] = field(default_factory=list)
    facial: list[FacialChannel] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "rig name")
        self.validate()

    @property
    def bone_names(self) -> tuple[str, ...]:
        return tuple(b.name for b in self.bones)

    def bone(self, name: str) -> Bone:
        for bone in self.bones:
            if bone.name == name:
                return bone
        raise ValidationError(f"rig {self.name!r} has no bone {name!r}")

    def chain(self, name: str) -> IKChain:
        for chain in self.ik_chains:
            if chain.name == name:
                return chain
        raise ValidationError(f"rig {self.name!r} has no IK chain {name!r}")

    def validate(self) -> None:
        names = [b.name for b in self.bones]
        if len(set(names)) != len(names):
            raise ValidationError(f"rig {self.name!r} has duplicate bones")
        known = set(names)
        parent_of = {b.name: b.parent for b in self.bones}
        for bone in self.bones:
            if bone.parent is not None and bone.parent not in known:
                raise ValidationError(
                    f"bone {bone.name!r} parent {bone.parent!r} is missing")
            seen, current = set(), bone.name
            while current is not None:
                if current in seen:
                    raise ValidationError(f"bone cycle at {current!r}")
                seen.add(current)
                current = parent_of[current]
        for limit in self.limits:
            if limit.bone not in known:
                raise ValidationError(f"joint limit bone {limit.bone!r} missing")
        chain_names = [c.name for c in self.ik_chains]
        if len(set(chain_names)) != len(chain_names):
            raise ValidationError("duplicate IK chain names")
        for chain in self.ik_chains:
            for bone_name in chain.bones:
                if bone_name not in known:
                    raise ValidationError(
                        f"IK chain {chain.name!r} bone {bone_name!r} missing")
            for parent, child in zip(chain.bones, chain.bones[1:]):
                if parent_of[child] != parent:
                    raise ValidationError(
                        f"IK chain {chain.name!r}: {child!r} is not a "
                        f"direct child of {parent!r}")
        for control in list(self.feet) + list(self.hands):
            if control.bone not in known:
                raise ValidationError(f"control bone {control.bone!r} missing")
        finger_keys = [(f.side, f.finger) for f in self.fingers]
        if len(set(finger_keys)) != len(finger_keys):
            raise ValidationError("duplicate finger specs")
        for finger in self.fingers:
            for bone_name in finger.bones:
                if bone_name not in known:
                    raise ValidationError(f"finger bone {bone_name!r} missing")
        facial_names = [c.name for c in self.facial]
        if len(set(facial_names)) != len(facial_names):
            raise ValidationError("duplicate facial channels")

    def facial_defaults(self) -> dict[str, float]:
        return {c.name: c.default for c in self.facial}

    def clamp_facial(self, values: dict[str, float]) -> dict[str, float]:
        channels = {c.name: c for c in self.facial}
        out = self.facial_defaults()
        for name, value in values.items():
            if name not in channels:
                raise ValidationError(
                    f"unknown facial channel {name!r} for rig {self.name!r}")
            out[name] = channels[name].clamp(value)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name,
                "bones": [b.to_dict() for b in self.bones],
                "limits": [limit.to_dict() for limit in self.limits],
                "ik_chains": [c.to_dict() for c in self.ik_chains],
                "feet": [f.to_dict() for f in self.feet],
                "hands": [h.to_dict() for h in self.hands],
                "fingers": [f.to_dict() for f in self.fingers],
                "facial": [c.to_dict() for c in self.facial]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rig":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("rig entry must be an object with a name")
        return cls(
            name=data["name"],
            bones=[Bone.from_dict(b) for b in data.get("bones", [])],
            limits=[JointLimit.from_dict(x) for x in data.get("limits", [])],
            ik_chains=[IKChain.from_dict(x) for x in data.get("ik_chains", [])],
            feet=[FootControl.from_dict(x) for x in data.get("feet", [])],
            hands=[HandControl.from_dict(x) for x in data.get("hands", [])],
            fingers=[FingerSpec.from_dict(x) for x in data.get("fingers", [])],
            facial=[FacialChannel.from_dict(x) for x in data.get("facial", [])])


@dataclass
class Character:
    name: str
    rig: Rig
    height_m: float = 1.7
    asset_id: Optional[str] = None
    node_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "character name")
        if not isinstance(self.rig, Rig):
            raise ValidationError("character rig must be a Rig")
        self.height_m = finite(self.height_m, "height_m")
        if self.height_m <= 0:
            raise ValidationError("height_m must be > 0")
        for field_name in ("asset_id", "node_id"):
            value = getattr(self, field_name)
            if value is not None:
                setattr(self, field_name, require_name(value, field_name))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "rig": self.rig.to_dict(),
                "height_m": self.height_m, "asset_id": self.asset_id,
                "node_id": self.node_id, "metadata": self.metadata}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Character":
        if not isinstance(data, dict) or "name" not in data or "rig" not in data:
            raise ValidationError("character entry needs name and rig")
        return cls(name=data["name"], rig=Rig.from_dict(data["rig"]),
                   height_m=data.get("height_m", 1.7),
                   asset_id=data.get("asset_id"), node_id=data.get("node_id"),
                   metadata=dict(data.get("metadata", {})))


def humanoid_rig(name: str = "humanoid") -> Rig:
    """A complete biped rig spec: spine, arms, legs, 5 fingers per
    hand, foot/hand controls, IK chains with poles, joint limits,
    and the facial channel set from ``animation.facial``."""
    from animation.facial import CHANNELS, _DEFAULTS

    bones: list[Bone] = [
        Bone("root", None, (0, 0, 0), (0, 0, 0.15), deform=False),
        Bone("pelvis", "root", (0, 0, 0.95), (0, 0, 1.08)),
        Bone("spine", "pelvis", (0, 0, 1.08), (0, 0, 1.28)),
        Bone("chest", "spine", (0, 0, 1.28), (0, 0, 1.45)),
        Bone("neck", "chest", (0, 0, 1.45), (0, 0, 1.55)),
        Bone("head", "neck", (0, 0, 1.55), (0, 0, 1.78)),
    ]
    limits = [JointLimit("spine", "x", -30, 45),
              JointLimit("chest", "x", -25, 35),
              JointLimit("neck", "x", -40, 40),
              JointLimit("head", "x", -35, 35)]
    chains: list[IKChain] = []
    feet: list[FootControl] = []
    hands: list[HandControl] = []
    fingers: list[FingerSpec] = []
    for side, sign in (("L", 1.0), ("R", -1.0)):
        bones += [
            Bone(f"clavicle.{side}", "chest",
                 (0.05 * sign, 0, 1.42), (0.22 * sign, 0, 1.42)),
            Bone(f"upper_arm.{side}", f"clavicle.{side}",
                 (0.22 * sign, 0, 1.42), (0.48 * sign, 0, 1.16)),
            Bone(f"forearm.{side}", f"upper_arm.{side}",
                 (0.48 * sign, 0, 1.16), (0.70 * sign, 0, 0.94)),
            Bone(f"hand.{side}", f"forearm.{side}",
                 (0.70 * sign, 0, 0.94), (0.82 * sign, 0, 0.84)),
            Bone(f"thigh.{side}", "pelvis",
                 (0.11 * sign, 0, 0.95), (0.12 * sign, 0, 0.52)),
            Bone(f"shin.{side}", f"thigh.{side}",
                 (0.12 * sign, 0, 0.52), (0.12 * sign, 0, 0.10)),
            Bone(f"foot.{side}", f"shin.{side}",
                 (0.12 * sign, 0, 0.10), (0.12 * sign, 0.16, 0.03)),
            Bone(f"toe.{side}", f"foot.{side}",
                 (0.12 * sign, 0.16, 0.03), (0.12 * sign, 0.24, 0.02)),
        ]
        limits += [JointLimit(f"forearm.{side}", "x", 2, 150),
                   JointLimit(f"shin.{side}", "x", 2, 145),
                   JointLimit(f"foot.{side}", "x", -45, 45)]
        chains += [
            IKChain(f"arm.{side}", (f"upper_arm.{side}", f"forearm.{side}"),
                    pole=(0.55 * sign, -0.5, 1.0),
                    target=(0.70 * sign, 0, 0.94)),
            IKChain(f"leg.{side}", (f"thigh.{side}", f"shin.{side}"),
                    pole=(0.12 * sign, 0.6, 0.52),
                    target=(0.12 * sign, 0, 0.10)),
        ]
        feet.append(FootControl(side, f"foot.{side}"))
        hands.append(HandControl(side, f"hand.{side}"))
        for index, finger in enumerate(FINGERS):
            base_x = (0.82 + 0.012 * index) * sign
            parent = f"hand.{side}"
            finger_bones = []
            z = 0.84
            for joint, length in enumerate((0.045, 0.032, 0.024)):
                bone_name = f"{finger}_{joint + 1}.{side}"
                bones.append(Bone(bone_name, parent, (base_x, 0, z),
                                  (base_x, 0, z - length)))
                finger_bones.append(bone_name)
                parent = bone_name
                z -= length
            fingers.append(FingerSpec(
                side, finger,
                (finger_bones[0], finger_bones[1], finger_bones[2])))
    facial = [FacialChannel(name, lo, hi, _DEFAULTS[name])
              for name, (lo, hi) in CHANNELS.items()]
    return Rig(name=name, bones=bones, limits=limits, ik_chains=chains,
               feet=feet, hands=hands, fingers=fingers, facial=facial)


# --------------------------------------------------------------- adapters

def solve_chain_ik(rig: Rig, chain_name: str, target: Any,
                   pole: Any = None) -> dict[str, Any]:
    """Solve a rig's two-bone IK chain via ``animation.ik``.

    Returns plain data (root/mid/end, reached, limited, flexion) so
    callers never depend on the solver's dataclasses.
    """
    from animation.ik import JointLimits, two_bone_ik

    chain = rig.chain(chain_name)
    if len(chain.bones) != 2:
        raise ValidationError(
            f"chain {chain_name!r} has {len(chain.bones)} bones; the core "
            "solver is two-bone (longer chains are spec-only for Blender)")
    first, second = (rig.bone(chain.bones[0]), rig.bone(chain.bones[1]))
    limit = next((x for x in rig.limits if x.bone == chain.bones[1]), None)
    limits = (JointLimits(max(0.0, limit.min_deg),
                          min(180.0, limit.max_deg))
              if limit is not None else JointLimits())
    result = two_bone_ik(
        first.head, vec3(target, "ik target"), first.length, second.length,
        pole=vec3(pole, "pole") if pole is not None else chain.pole,
        limits=limits)
    return {"chain": chain_name, "root": result.root, "mid": result.mid,
            "end": result.end, "target": result.target,
            "reached": result.reached, "limited": result.limited,
            "flexion_deg": result.flexion_deg,
            "extension": result.extension, "ik_fk": chain.ik_fk}


def facial_pose(rig: Rig, expression: str = "neutral",
                viseme: Optional[str] = None,
                viseme_weight: float = 1.0) -> dict[str, float]:
    """Expression (+ optional viseme) channels via ``animation.facial``,
    clamped to the rig's facial channel ranges."""
    from animation.facial import apply_viseme, expression_channels

    channels = expression_channels(expression)
    if viseme is not None:
        channels = apply_viseme(channels, viseme, viseme_weight)
    known = {c.name for c in rig.facial}
    return rig.clamp_facial({k: v for k, v in channels.items()
                             if k in known})


def hand_pose_channels(side: str, grip: float, spread: float = 0.42) -> dict[str, float]:
    """Finger curl channels for a grip amount via
    ``animation.hand_system``: ``finger.<side>.<finger>.<joint>_deg``
    plus thumb opposition and palm cup."""
    from animation.hand_system import JOINT_NAMES, grip_pose

    side = choice(side, "side", SIDES)
    pose = grip_pose(unit_interval(grip, "grip"),
                     spread=unit_interval(spread, "spread"))
    out: dict[str, float] = {}
    for finger, finger_pose in zip(
            ("index", "middle", "ring", "pinky"), pose.fingers):
        for joint, curl in zip(JOINT_NAMES, finger_pose.curls):
            out[f"finger.{side}.{finger}.{joint}_deg"] = curl
        out[f"finger.{side}.{finger}.spread_deg"] = finger_pose.spread_deg
    out[f"thumb.{side}.base_deg"] = pose.thumb.base_deg
    out[f"thumb.{side}.tip_deg"] = pose.thumb.tip_deg
    out[f"thumb.{side}.oppose"] = pose.thumb.oppose
    out[f"hand.{side}.cup"] = pose.cup
    out[f"hand.{side}.grip"] = pose.grip
    return out
