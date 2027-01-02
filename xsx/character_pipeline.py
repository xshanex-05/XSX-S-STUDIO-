"""Character pipeline: modular character templates, rig validation,
IK/FK + pole + foot-lock + hand-contact solving, facial expressions,
pose/motion libraries, BVH parsing/retargeting and motion
transfer/retiming.

This module is the *authoring* layer above :mod:`xsx.rig`,
:mod:`xsx.rig_templates` and :mod:`xsx.motion`.  It deliberately
reuses the existing solvers (``animation.ik`` two-bone IK with pole
control and exact-length FK/IK blending, ``animation.facial``
expression/viseme channels, ``animation.hand_system`` finger curl
and prop-fit search) instead of reimplementing them, and adds what
those layers do not own:

* modular parts (a character is a rig plus named, swappable parts
  that own bones / skin groups and attach to a bone),
* a non-raising rig validation *report* that can inspect raw dicts
  (so missing parents, duplicate bones and bad skin weights are all
  listed at once instead of failing on the first one),
* foot locking (a planted foot does not slide) and hand contact
  (grip fitted to a round prop, finger curls clamped to the rig),
* pose and motion libraries with built-in, original entries,
* a real BVH parser (hierarchy *and* motion channels) with forward
  kinematics and retargeting onto an XSX rig, and
* motion transfer between rigs (channel/bone remapping with
  translation scaling) and retiming (speed, target duration, or a
  piecewise-linear time warp).

Honest limits: IK is two-bone (longer chains are spec-only for a
backend, as in :mod:`xsx.rig`); BVH retargeting copies local Euler
rotations (with root translation scaled) -- it does not do
world-space orientation matching, foot cleanup or IK correction, so
proportions that differ a lot will still need cleanup in a backend.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

from .deform import SkinWeights
from .errors import (ValidationError, choice, finite, non_negative,
                     positive, require_name, unit_interval, vec3)
from .motion import EventSpec, Key, Motion
from .rig import Character, Rig, facial_pose, hand_pose_channels
from .rig_templates import build_template

Vec3 = tuple[float, float, float]

PART_KINDS = ("torso", "head", "arm", "leg", "hand", "foot", "tail",
              "wing", "mechanical", "prop", "custom")


# ------------------------------------------------------------------ vec
def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _length(a: Vec3) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Vec3, label: str) -> Vec3:
    n = _length(a)
    if n <= 1e-12:
        raise ValidationError(f"{label} must be a non-zero direction")
    return _scale(a, 1.0 / n)


def _lerp3(a: Vec3, b: Vec3, t: float) -> Vec3:
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def smooth_weight(weight: float) -> float:
    """Smoothstep-eased blend weight (0 and 1 are exact)."""
    w = unit_interval(weight, "weight")
    return w * w * (3.0 - 2.0 * w)


# ------------------------------------------------------- modular parts
@dataclass
class PartSpec:
    """One modular part of a character: the bones it owns, the bone
    it attaches to, and the skin groups it deforms.  Parts are how a
    character is assembled/swapped (a mechanical arm on a humanoid
    torso, a tail on a quadruped) without rebuilding the rig."""

    name: str
    kind: str = "custom"
    bones: tuple[str, ...] = ()
    attach_bone: Optional[str] = None
    parent_part: Optional[str] = None
    skin_groups: tuple[str, ...] = ()
    mirror_of: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "part name")
        self.kind = choice(self.kind, "part kind", PART_KINDS)
        self.bones = tuple(require_name(b, "part bone") for b in self.bones)
        if len(set(self.bones)) != len(self.bones):
            raise ValidationError(f"part {self.name!r} repeats a bone")
        for label in ("attach_bone", "parent_part", "mirror_of"):
            value = getattr(self, label)
            if value is not None:
                setattr(self, label, require_name(value, label))
        self.skin_groups = tuple(
            require_name(g, "skin group") for g in self.skin_groups)
        if not isinstance(self.metadata, dict):
            raise ValidationError("part metadata must be a dict")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind,
                "bones": list(self.bones),
                "attach_bone": self.attach_bone,
                "parent_part": self.parent_part,
                "skin_groups": list(self.skin_groups),
                "mirror_of": self.mirror_of,
                "metadata": dict(self.metadata)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PartSpec":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("part entry must be an object with a name")
        return cls(name=data["name"], kind=data.get("kind", "custom"),
                   bones=tuple(data.get("bones", ())),
                   attach_bone=data.get("attach_bone"),
                   parent_part=data.get("parent_part"),
                   skin_groups=tuple(data.get("skin_groups", ())),
                   mirror_of=data.get("mirror_of"),
                   metadata=dict(data.get("metadata", {})))


def _mirror_name(name: str) -> str:
    for left, right in ((".L", ".R"), ("_L", "_R"), ("Left", "Right"),
                        ("left", "right")):
        if name.endswith(left):
            return name[: -len(left)] + right
        if name.endswith(right):
            return name[: -len(right)] + left
    raise ValidationError(
        f"cannot mirror {name!r}: no .L/.R (or Left/Right) suffix")


def _mirror_if_sided(name: Optional[str]) -> Optional[str]:
    if name is None:
        return None
    try:
        return _mirror_name(name)
    except ValidationError:
        return name  # centre bones (chest, pelvis) stay put


def mirror_part(part: PartSpec, name: Optional[str] = None) -> PartSpec:
    """The opposite-side copy of a sided part (bones mirrored;
    a centre attach bone like ``chest`` is kept as-is)."""
    return PartSpec(
        name=name or _mirror_name(part.name), kind=part.kind,
        bones=tuple(_mirror_name(b) for b in part.bones),
        attach_bone=_mirror_if_sided(part.attach_bone),
        parent_part=part.parent_part,
        skin_groups=tuple(_mirror_name(g) if g.endswith((".L", ".R"))
                          else g for g in part.skin_groups),
        mirror_of=part.name, metadata=dict(part.metadata))


def _classify_bone(name: str) -> str:
    low = name.lower()
    if any(t in low for t in ("thumb", "index", "middle", "ring",
                              "pinky", "gripper", "hand")):
        return "hand"
    if any(t in low for t in ("foot", "toe", "paw")):
        return "foot"
    if any(t in low for t in ("upper_arm", "forearm", "clavicle",
                              "wing")):
        return "wing" if "wing" in low else "arm"
    if any(t in low for t in ("thigh", "shin", "leg")):
        return "leg"
    if any(t in low for t in ("head", "neck", "jaw", "beak", "ear")):
        return "head"
    if "tail" in low:
        return "tail"
    if any(t in low for t in ("segment", "turret", "base", "wrist")):
        return "mechanical"
    return "torso"


def parts_from_rig(rig: Rig) -> list[PartSpec]:
    """Derive modular parts from a rig's bone names: one part per
    (kind, side), attached to the parent of its first bone."""
    parent_of = {b.name: b.parent for b in rig.bones}
    groups: dict[str, list[str]] = {}
    kinds: dict[str, str] = {}
    for bone in rig.bones:
        if bone.name == "root":
            continue
        kind = _classify_bone(bone.name)
        side = bone.name.rsplit(".", 1)[-1] if bone.name.endswith(
            (".L", ".R")) else ""
        key = f"{kind}.{side}" if side else kind
        groups.setdefault(key, []).append(bone.name)
        kinds[key] = kind
    parts: list[PartSpec] = []
    for key in sorted(groups):
        bones = tuple(groups[key])
        attach = parent_of.get(bones[0])
        if attach in bones:
            attach = None
        parts.append(PartSpec(name=key, kind=kinds[key], bones=bones,
                              attach_bone=attach))
    return parts


@dataclass
class CharacterTemplate:
    """A rig plus its modular parts (and optional skin weights):
    the reusable starting point a character is built from."""

    name: str
    rig: Rig
    parts: list[PartSpec] = field(default_factory=list)
    skin: Optional[SkinWeights] = None
    height_m: float = 1.7
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "template name")
        if not isinstance(self.rig, Rig):
            raise ValidationError("template rig must be a Rig")
        self.height_m = positive(self.height_m, "height_m")
        if not self.parts:
            self.parts = parts_from_rig(self.rig)
        errors = self._part_errors()
        if errors:
            raise ValidationError(
                f"character template {self.name!r} is invalid: "
                + "; ".join(errors))
        if self.skin is not None:
            self.skin.validate_against_rig(self.rig)

    def _part_errors(self) -> list[str]:
        errors: list[str] = []
        known = set(self.rig.bone_names)
        names = [p.name for p in self.parts]
        if len(set(names)) != len(names):
            errors.append("duplicate part names")
        owner: dict[str, str] = {}
        for part in self.parts:
            for bone in part.bones:
                if bone not in known:
                    errors.append(
                        f"part {part.name!r} bone {bone!r} not in rig")
                elif bone in owner:
                    errors.append(
                        f"bone {bone!r} owned by both "
                        f"{owner[bone]!r} and {part.name!r}")
                owner[bone] = part.name
            if part.attach_bone is not None \
                    and part.attach_bone not in known:
                errors.append(
                    f"part {part.name!r} attach bone "
                    f"{part.attach_bone!r} not in rig")
            if part.parent_part is not None \
                    and part.parent_part not in set(names):
                errors.append(
                    f"part {part.name!r} parent part "
                    f"{part.parent_part!r} missing")
            if part.mirror_of is not None \
                    and part.mirror_of not in set(names):
                errors.append(
                    f"part {part.name!r} mirror_of "
                    f"{part.mirror_of!r} missing")
        return errors

    def part(self, name: str) -> PartSpec:
        for part in self.parts:
            if part.name == name:
                return part
        raise ValidationError(
            f"template {self.name!r} has no part {name!r}")

    def with_part(self, part: PartSpec) -> "CharacterTemplate":
        """A copy with ``part`` added or replacing the same-named
        part (the modular swap).  The rig itself is unchanged, so
        the part's bones must already exist in it."""
        parts = [p for p in self.parts if p.name != part.name] + [part]
        return CharacterTemplate(
            name=self.name, rig=self.rig, parts=parts, skin=self.skin,
            height_m=self.height_m, metadata=dict(self.metadata))

    def without_part(self, name: str) -> "CharacterTemplate":
        self.part(name)  # raises if absent
        return CharacterTemplate(
            name=self.name, rig=self.rig,
            parts=[p for p in self.parts if p.name != name],
            skin=self.skin, height_m=self.height_m,
            metadata=dict(self.metadata))

    def build(self, character_name: Optional[str] = None) -> Character:
        return Character(
            name=character_name or self.name, rig=self.rig,
            height_m=self.height_m,
            metadata={"template": self.name,
                      "parts": [p.to_dict() for p in self.parts],
                      **self.metadata})

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "rig": self.rig.to_dict(),
                "parts": [p.to_dict() for p in self.parts],
                "skin": self.skin.to_dict() if self.skin else None,
                "height_m": self.height_m,
                "metadata": dict(self.metadata)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CharacterTemplate":
        if not isinstance(data, dict) or "name" not in data \
                or "rig" not in data:
            raise ValidationError(
                "character template entry needs name and rig")
        return cls(
            name=data["name"], rig=Rig.from_dict(data["rig"]),
            parts=[PartSpec.from_dict(p) for p in data.get("parts", [])],
            skin=(SkinWeights.from_dict(data["skin"])
                  if data.get("skin") else None),
            height_m=data.get("height_m", 1.7),
            metadata=dict(data.get("metadata", {})))


TEMPLATE_KINDS = ("humanoid", "cartoon", "quadruped", "bird",
                  "mechanical", "facial_morph")


def character_template(kind: str = "humanoid",
                       name: Optional[str] = None,
                       **rig_kwargs: Any) -> CharacterTemplate:
    """A modular character template from a rig-template kind."""
    kind = choice(kind, "template kind", TEMPLATE_KINDS)
    rig = build_template(kind, name or kind, **rig_kwargs)
    heights = {"humanoid": 1.7, "cartoon": 1.2, "quadruped": 0.9,
               "bird": 0.7, "mechanical": 1.9, "facial_morph": 0.35}
    return CharacterTemplate(name=name or kind, rig=rig,
                             height_m=heights[kind],
                             metadata={"kind": kind})


def assemble_character(name: str, kind: str = "humanoid",
                       parts: Optional[Sequence[PartSpec]] = None,
                       skin: Optional[SkinWeights] = None,
                       **rig_kwargs: Any) -> CharacterTemplate:
    """Assemble a character template, optionally with explicit
    modular parts / skin weights instead of the derived ones."""
    template = character_template(kind, name, **rig_kwargs)
    if parts is not None:
        template = CharacterTemplate(
            name=name, rig=template.rig, parts=list(parts), skin=skin,
            height_m=template.height_m, metadata=template.metadata)
    elif skin is not None:
        template = CharacterTemplate(
            name=name, rig=template.rig, parts=template.parts,
            skin=skin, height_m=template.height_m,
            metadata=template.metadata)
    return template


# ------------------------------------------------------- rig validation
@dataclass
class RigValidationReport:
    """Every rig problem found in one pass (never raises)."""

    rig_name: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    missing_bones: list[str] = field(default_factory=list)
    missing_parents: list[str] = field(default_factory=list)
    duplicate_bones: list[str] = field(default_factory=list)
    weight_issues: list[str] = field(default_factory=list)
    bone_count: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_if_invalid(self) -> "RigValidationReport":
        if self.errors:
            raise ValidationError(
                f"rig {self.rig_name!r} is invalid "
                f"({len(self.errors)} problem(s)): "
                + "; ".join(self.errors))
        return self

    def to_dict(self) -> dict[str, Any]:
        return {"rig_name": self.rig_name, "ok": self.ok,
                "errors": list(self.errors),
                "warnings": list(self.warnings),
                "missing_bones": list(self.missing_bones),
                "missing_parents": list(self.missing_parents),
                "duplicate_bones": list(self.duplicate_bones),
                "weight_issues": list(self.weight_issues),
                "bone_count": self.bone_count}


def _weight_groups(skin: Any) -> dict[str, dict[str, float]]:
    if skin is None:
        return {}
    if isinstance(skin, SkinWeights):
        return {g: dict(w) for g, w in skin.groups.items()}
    if isinstance(skin, Mapping):
        groups = skin.get("groups", skin)
        return {str(g): dict(w) for g, w in groups.items()}
    raise ValidationError("skin weights must be SkinWeights or a dict")


def validate_rig(rig: Any, *,
                 required_bones: Sequence[str] = (),
                 skin: Any = None,
                 max_influences: int = 4,
                 weight_tolerance: float = 1e-3) -> RigValidationReport:
    """Validate a Rig *or a raw rig dict* and report everything.

    Raw dicts are inspected as-is, so a missing parent, a duplicate
    bone and an unnormalized skin group are all reported together --
    exactly the state an imported/broken rig arrives in, before the
    strict :class:`~xsx.rig.Rig` constructor would reject it.
    """
    if isinstance(rig, Rig):
        data = rig.to_dict()
    elif isinstance(rig, Mapping):
        data = dict(rig)
    else:
        raise ValidationError("validate_rig needs a Rig or a rig dict")
    if isinstance(max_influences, bool) \
            or not isinstance(max_influences, int) or max_influences < 1:
        raise ValidationError("max_influences must be an int >= 1")
    report = RigValidationReport(rig_name=str(data.get("name", "?")))
    bones = data.get("bones", [])
    if not isinstance(bones, list) or not bones:
        report.errors.append("rig has no bones")
        return report
    names: list[str] = []
    parent_of: dict[str, Optional[str]] = {}
    for entry in bones:
        if not isinstance(entry, Mapping) or not entry.get("name"):
            report.errors.append(f"bone entry without a name: {entry!r}")
            continue
        name = str(entry["name"])
        if name in parent_of:
            report.duplicate_bones.append(name)
        names.append(name)
        parent = entry.get("parent")
        parent_of[name] = str(parent) if parent else None
        try:
            head = vec3(entry.get("head", (0, 0, 0)), "bone head")
            tail = vec3(entry.get("tail", (0, 0, 0.1)), "bone tail")
            if _length(_sub(tail, head)) <= 1e-9:
                report.errors.append(f"bone {name!r} has zero length")
        except ValidationError as exc:
            report.errors.append(f"bone {name!r}: {exc}")
    report.bone_count = len(names)
    known = set(names)
    for dup in sorted(set(report.duplicate_bones)):
        report.errors.append(f"duplicate bone {dup!r}")
    report.duplicate_bones = sorted(set(report.duplicate_bones))
    roots = []
    for name in names:
        parent = parent_of[name]
        if parent is None:
            roots.append(name)
        elif parent == name:
            report.errors.append(f"bone {name!r} parents itself")
        elif parent not in known:
            report.missing_parents.append(parent)
            report.errors.append(
                f"bone {name!r} parent {parent!r} is missing")
    report.missing_parents = sorted(set(report.missing_parents))
    if len(roots) > 1:
        report.warnings.append(
            f"rig has {len(roots)} root bones {sorted(roots)}; "
            "most backends expect one")
    if not roots:
        report.errors.append("rig has no root bone (cycle?)")
    for name in names:  # cycle walk, tolerant of missing parents
        seen: set[str] = set()
        current: Optional[str] = name
        while current is not None and current in parent_of:
            if current in seen:
                report.errors.append(f"bone cycle at {current!r}")
                break
            seen.add(current)
            current = parent_of[current]
    for required in required_bones:
        if required not in known:
            report.missing_bones.append(str(required))
            report.errors.append(f"required bone {required!r} is missing")

    def _refs(label: str, refs: Iterable[Any]) -> None:
        for ref in refs:
            if ref is not None and str(ref) not in known:
                report.missing_bones.append(str(ref))
                report.errors.append(
                    f"{label} references missing bone {ref!r}")

    _refs("joint limit",
          (x.get("bone") for x in data.get("limits", [])
           if isinstance(x, Mapping)))
    for chain in data.get("ik_chains", []):
        if isinstance(chain, Mapping):
            _refs(f"IK chain {chain.get('name')!r}",
                  chain.get("bones", []))
            chain_bones = list(chain.get("bones", []))
            for parent, child in zip(chain_bones, chain_bones[1:]):
                if child in parent_of and parent_of[child] != parent:
                    report.errors.append(
                        f"IK chain {chain.get('name')!r}: {child!r} "
                        f"is not a direct child of {parent!r}")
    _refs("foot control",
          (x.get("bone") for x in data.get("feet", [])
           if isinstance(x, Mapping)))
    _refs("hand control",
          (x.get("bone") for x in data.get("hands", [])
           if isinstance(x, Mapping)))
    for finger in data.get("fingers", []):
        if isinstance(finger, Mapping):
            _refs("finger", finger.get("bones", []))
    facial = [str(c.get("name")) for c in data.get("facial", [])
              if isinstance(c, Mapping) and c.get("name")]
    if len(set(facial)) != len(facial):
        report.errors.append("duplicate facial channels")

    # ---- skin weights: missing bones, sums, signs, influence cap
    used: set[str] = set()
    for group, weights in sorted(_weight_groups(skin).items()):
        if not weights:
            report.weight_issues.append(f"skin group {group!r} is empty")
            continue
        total = 0.0
        influences = 0
        for bone, weight in sorted(weights.items()):
            used.add(bone)
            if bone not in known:
                report.missing_bones.append(bone)
                report.weight_issues.append(
                    f"skin group {group!r} weights missing bone "
                    f"{bone!r}")
            try:
                value = finite(weight, f"weight[{bone!r}]")
            except ValidationError as exc:
                report.weight_issues.append(
                    f"skin group {group!r}: {exc}")
                continue
            if value < 0:
                report.weight_issues.append(
                    f"skin group {group!r} bone {bone!r} weight "
                    f"{value} is negative")
            if value == 0:
                report.warnings.append(
                    f"skin group {group!r} bone {bone!r} has zero "
                    "weight (dead influence)")
            else:
                influences += 1
            total += value
        if abs(total - 1.0) > weight_tolerance:
            report.weight_issues.append(
                f"skin group {group!r} weights sum to {total:.6g}, "
                "not 1")
        if influences > max_influences:
            report.weight_issues.append(
                f"skin group {group!r} has {influences} influences, "
                f"over the cap of {max_influences}")
    report.errors.extend(report.weight_issues)
    report.missing_bones = sorted(set(report.missing_bones))
    deform = {str(b["name"]) for b in bones
              if isinstance(b, Mapping) and b.get("name")
              and b.get("deform", True)}
    if skin is not None:
        unused = sorted(deform - used - {"root"})
        if unused:
            report.warnings.append(
                f"deform bones with no skin weights: {unused}")
    # Deduplicate while keeping order (cycle walk can repeat).
    report.errors = list(dict.fromkeys(report.errors))
    report.warnings = list(dict.fromkeys(report.warnings))
    return report


# ------------------------------------------------------------- IK / FK
@dataclass(frozen=True)
class LimbSolve:
    """A solved two-bone limb: exact segment lengths at any blend."""

    chain: str
    root: Vec3
    mid: Vec3
    end: Vec3
    target: Vec3
    pole: Optional[Vec3]
    ik_fk: float
    reached: bool
    limited: bool
    flexion_deg: float
    extension: float

    @property
    def points(self) -> tuple[Vec3, Vec3, Vec3]:
        return (self.root, self.mid, self.end)

    def to_dict(self) -> dict[str, Any]:
        return {"chain": self.chain, "root": list(self.root),
                "mid": list(self.mid), "end": list(self.end),
                "target": list(self.target),
                "pole": list(self.pole) if self.pole else None,
                "ik_fk": self.ik_fk, "reached": self.reached,
                "limited": self.limited,
                "flexion_deg": self.flexion_deg,
                "extension": self.extension}


def fk_chain_3d(root: Any, len_a: float, len_b: float,
                direction: Any, bend_direction: Any,
                flexion_deg: float) -> tuple[Vec3, Vec3, Vec3]:
    """3D forward kinematics for a two-bone chain.

    ``direction`` is where the first segment points;
    ``bend_direction`` is the side the mid joint bends toward (the
    pole side).  ``flexion_deg`` 0 = straight.  Segment lengths are
    exact by construction.
    """
    root_v = vec3(root, "fk root")
    len_a = positive(len_a, "len_a")
    len_b = positive(len_b, "len_b")
    axis = _unit(vec3(direction, "fk direction"), "fk direction")
    bend = vec3(bend_direction, "bend direction")
    perp = _sub(bend, _scale(axis, _dot(bend, axis)))
    perp = _unit(perp, "bend direction (parallel to direction?)")
    flex = math.radians(max(0.0, min(180.0,
                                     finite(flexion_deg, "flexion"))))
    mid = _add(root_v, _scale(axis, len_a))
    # Second segment rotates from `axis` toward -perp as it folds
    # (the mid joint itself sits on the +perp / pole side).
    second = _add(_scale(axis, math.cos(flex)),
                  _scale(perp, -math.sin(flex)))
    end = _add(mid, _scale(second, len_b))
    return (root_v, mid, end)


def pole_position(root: Any, end: Any, bend_direction: Any,
                  distance: float = 0.5) -> Vec3:
    """A pole target point: midpoint of root->end pushed out along
    the bend side.  This is the point an animator drags; the solver
    only needs its direction off the limb axis."""
    root_v, end_v = vec3(root, "root"), vec3(end, "end")
    distance = non_negative(distance, "pole distance")
    axis = _sub(end_v, root_v)
    if _length(axis) <= 1e-12:
        raise ValidationError("pole needs distinct root and end")
    axis = _unit(axis, "limb axis")
    bend = vec3(bend_direction, "bend direction")
    perp = _unit(_sub(bend, _scale(axis, _dot(bend, axis))),
                 "bend direction (parallel to limb?)")
    return _add(_scale(_add(root_v, end_v), 0.5),
                _scale(perp, distance))


def blend_chains(fk: Sequence[Any], ik: Sequence[Any], weight: float,
                 len_a: Optional[float] = None,
                 len_b: Optional[float] = None) -> tuple[Vec3, Vec3, Vec3]:
    """Blend FK and IK chains (0 = FK, 1 = IK) with exact segment
    lengths at every weight (delegates to ``animation.ik``)."""
    from animation.ik import blend_fk_ik

    if len(fk) != 3 or len(ik) != 3:
        raise ValidationError("chains are (root, mid, end) triples")
    fk_t = tuple(vec3(p, "fk point") for p in fk)
    ik_t = tuple(vec3(p, "ik point") for p in ik)
    result = blend_fk_ik(fk_t, ik_t, unit_interval(weight, "weight"),
                         len_a=len_a, len_b=len_b, limits=None)
    return (tuple(result.root), tuple(result.mid), tuple(result.end))  # type: ignore[return-value]


def solve_limb(rig: Rig, chain_name: str, target: Any, *,
               pole: Any = None, ik_fk: Optional[float] = None,
               fk_chain: Optional[Sequence[Any]] = None,
               root: Any = None) -> LimbSolve:
    """Solve a rig's two-bone chain toward ``target``.

    ``ik_fk`` blends the authored FK chain into the IK solve
    (0 = pure FK, 1 = pure IK; default is the chain's own weight).
    Without an explicit ``fk_chain`` the FK pose is the rig's rest
    pose.  ``pole`` overrides the chain's pole target.
    """
    from animation.ik import JointLimits, two_bone_ik

    chain = rig.chain(chain_name)
    if len(chain.bones) != 2:
        raise ValidationError(
            f"chain {chain_name!r} has {len(chain.bones)} bones; "
            "the core solver is two-bone")
    first, second = rig.bone(chain.bones[0]), rig.bone(chain.bones[1])
    root_v = vec3(root, "limb root") if root is not None else first.head
    target_v = vec3(target, "ik target")
    pole_v = vec3(pole, "pole") if pole is not None else chain.pole
    weight = chain.ik_fk if ik_fk is None else unit_interval(ik_fk, "ik_fk")
    limit = next((x for x in rig.limits if x.bone == chain.bones[1]),
                 None)
    limits = (JointLimits(max(0.0, limit.min_deg),
                          min(180.0, limit.max_deg))
              if limit is not None else JointLimits())
    ik = two_bone_ik(root_v, target_v, first.length, second.length,
                     pole=pole_v, limits=limits)
    if weight >= 1.0:
        points = (tuple(ik.root), tuple(ik.mid), tuple(ik.end))
        flexion, extension = ik.flexion_deg, ik.extension
        reached, limited = ik.reached, ik.limited
    else:
        if fk_chain is None:
            fk_points = (root_v,
                         _add(root_v, _sub(first.tail, first.head)),
                         _add(root_v, _add(_sub(first.tail, first.head),
                                           _sub(second.tail,
                                                second.head))))
        else:
            if len(fk_chain) != 3:
                raise ValidationError("fk_chain is (root, mid, end)")
            fk_points = tuple(vec3(p, "fk point") for p in fk_chain)
        from animation.ik import blend_fk_ik, flexion_angle

        blended = blend_fk_ik(fk_points, ik.chain, weight,
                              first.length, second.length, limits=limits)
        points = (tuple(blended.root), tuple(blended.mid),
                  tuple(blended.end))
        flexion = flexion_angle(*points)
        extension = blended.extension
        reached = _length(_sub(points[2], target_v)) <= 1e-9
        limited = ik.limited
    return LimbSolve(
        chain=chain_name, root=points[0], mid=points[1],  # type: ignore[arg-type]
        end=points[2], target=target_v, pole=pole_v, ik_fk=weight,
        reached=reached, limited=limited, flexion_deg=flexion,
        extension=extension)


# ------------------------------------------------------------ foot lock
@dataclass
class FootLock:
    """A planted foot.  While locked, the ankle target is the plant
    position no matter what the animation proposes -- that is what
    stops foot slide.  ``strength`` blends the lock in/out so a
    plant/release can ease instead of popping."""

    side: str
    position: Vec3  # sole contact point
    ankle_offset: Vec3 = (0.0, 0.0, 0.09)
    heel_roll_deg: float = 0.0
    toe_roll_deg: float = 0.0
    bank_deg: float = 0.0
    strength: float = 1.0
    planted_at: float = 0.0

    def __post_init__(self) -> None:
        self.side = choice(self.side, "side", ("L", "R"))
        self.position = vec3(self.position, "foot position")
        self.ankle_offset = vec3(self.ankle_offset, "ankle_offset")
        for label in ("heel_roll_deg", "toe_roll_deg", "bank_deg",
                      "planted_at"):
            setattr(self, label, finite(getattr(self, label), label))
        self.strength = unit_interval(self.strength, "strength")

    @property
    def ankle(self) -> Vec3:
        return _add(self.position, self.ankle_offset)

    @property
    def pitch_deg(self) -> float:
        """Heel-toe pitch: toe roll dominates once the heel lifts."""
        return self.toe_roll_deg - self.heel_roll_deg

    def locked_target(self, proposed: Any) -> tuple[Vec3, float]:
        """(ankle target, slide prevented in metres)."""
        proposed_v = vec3(proposed, "proposed ankle")
        target = _lerp3(proposed_v, self.ankle, self.strength)
        slide = _length(_sub(proposed_v, self.ankle)) * self.strength
        return target, slide


class FootLocker:
    """Stateful per-side foot locking over time."""

    def __init__(self) -> None:
        self._locks: dict[str, FootLock] = {}

    def plant(self, side: str, position: Any, time: float = 0.0,
              **kwargs: Any) -> FootLock:
        lock = FootLock(side=side, position=vec3(position, "position"),
                        planted_at=finite(time, "time"), **kwargs)
        self._locks[lock.side] = lock
        return lock

    def release(self, side: str) -> Optional[FootLock]:
        return self._locks.pop(choice(side, "side", ("L", "R")), None)

    def lock(self, side: str) -> Optional[FootLock]:
        return self._locks.get(choice(side, "side", ("L", "R")))

    def is_planted(self, side: str) -> bool:
        return self.lock(side) is not None

    def solve(self, rig: Rig, side: str, hip: Any, proposed_ankle: Any,
              *, pole: Any = None, ik_fk: float = 1.0) -> dict[str, Any]:
        """Leg solve honouring the plant (if any) for ``side``."""
        side = choice(side, "side", ("L", "R"))
        lock = self._locks.get(side)
        if lock is None:
            target, slide = vec3(proposed_ankle, "ankle"), 0.0
        else:
            target, slide = lock.locked_target(proposed_ankle)
        chain_name = next(
            (c.name for c in rig.ik_chains
             if c.name in (f"leg.{side}", f"leg_front.{side}")),
            None)
        if chain_name is None:
            raise ValidationError(
                f"rig {rig.name!r} has no leg chain for side {side}")
        solve = solve_limb(rig, chain_name, target, pole=pole,
                           ik_fk=ik_fk, root=hip)
        return {"side": side, "planted": lock is not None,
                "ankle_target": target, "slide_prevented_m": slide,
                "pitch_deg": lock.pitch_deg if lock else 0.0,
                "bank_deg": lock.bank_deg if lock else 0.0,
                "solve": solve}


# ------------------------------------------------- hand contact / grasp
def finger_grasp_pose(rig: Rig, side: str, grip: float,
                      spread: float = 0.42) -> dict[str, float]:
    """Finger curl channels for a grasp, clamped to the rig's own
    per-finger joint limits (a mechanical gripper curls less than a
    human hand, and the pose must respect that)."""
    side = choice(side, "side", ("L", "R"))
    channels = hand_pose_channels(side, unit_interval(grip, "grip"),
                                  spread=unit_interval(spread, "spread"))
    specs = {(f.side, f.finger): f for f in rig.fingers}
    joints = ("base", "mid", "tip")
    for (spec_side, finger), spec in specs.items():
        if spec_side != side:
            continue
        for index, joint in enumerate(joints):
            key = f"finger.{side}.{finger}.{joint}_deg"
            if key in channels:
                channels[key] = max(
                    0.0, min(spec.max_curl_deg[index], channels[key]))
    return channels


def grasp_for_prop(rig: Rig, side: str, prop_center: Any,
                   prop_radius: float,
                   spread: float = 0.16) -> dict[str, Any]:
    """Fit the grasp to a round prop (palm-space centre/radius, as
    in ``animation.hand_system``) and report the contact quality.

    Returns the fitted grip amount, the clamped finger channels and
    the prop-fit verdict/score -- a penetrating or no-contact fit is
    reported as such, never dressed up as a hold.
    """
    from animation.hand_system import fit_grip_to_prop

    side = choice(side, "side", ("L", "R"))
    center = vec3(prop_center, "prop center")
    radius = positive(prop_radius, "prop radius")
    pose, fit = fit_grip_to_prop(center, radius,
                                 spread=unit_interval(spread, "spread"))
    return {"side": side, "grip": pose.grip,
            "channels": finger_grasp_pose(rig, side, pose.grip,
                                          spread=spread),
            "contact_score": fit.score, "verdict": fit.verdict,
            "contact_count": fit.contact_count,
            "wrap_deg": fit.wrap_deg,
            "penetration": fit.penetration,
            "mean_clearance": fit.mean_clearance}


def hand_contact_solve(rig: Rig, side: str, shoulder: Any,
                       target: Any, *, pole: Any = None,
                       ik_fk: float = 1.0,
                       fk_chain: Optional[Sequence[Any]] = None,
                       prop_center: Any = None,
                       prop_radius: Optional[float] = None,
                       grip: Optional[float] = None) -> dict[str, Any]:
    """Arm IK to a hand target plus the grasp that goes with it.

    With a prop, the grip is fitted to the prop; with an explicit
    ``grip`` that amount is used; otherwise the hand stays relaxed.
    """
    side = choice(side, "side", ("L", "R"))
    chain_name = f"arm.{side}"
    if chain_name not in {c.name for c in rig.ik_chains}:
        raise ValidationError(
            f"rig {rig.name!r} has no arm chain for side {side}")
    solve = solve_limb(rig, chain_name, target, pole=pole,
                       ik_fk=ik_fk, fk_chain=fk_chain, root=shoulder)
    if prop_center is not None:
        if prop_radius is None:
            raise ValidationError("prop contact needs prop_radius")
        grasp = grasp_for_prop(rig, side, prop_center, prop_radius)
    else:
        amount = 0.0 if grip is None else unit_interval(grip, "grip")
        grasp = {"side": side, "grip": amount,
                 "channels": finger_grasp_pose(rig, side, amount),
                 "contact_score": None, "verdict": "no_prop"}
    return {"side": side, "solve": solve, "grasp": grasp,
            "reached": solve.reached}


# ------------------------------------------------------------- facial
def expression_names() -> tuple[str, ...]:
    from animation.facial import EXPRESSIONS

    return tuple(sorted(EXPRESSIONS))


def viseme_names() -> tuple[str, ...]:
    from animation.facial import VISEMES

    return tuple(sorted(VISEMES))


def expression_pose(rig: Rig, expression: str = "neutral", *,
                    weight: float = 1.0, viseme: Optional[str] = None,
                    viseme_weight: float = 1.0,
                    blink: float = 0.0) -> dict[str, float]:
    """Facial channels for an expression, blended from the rig's
    defaults by ``weight``, with optional viseme overlay and blink
    (blink scales the lids toward closed)."""
    weight = unit_interval(weight, "weight")
    blink = unit_interval(blink, "blink")
    full = facial_pose(rig, expression, viseme=viseme,
                       viseme_weight=viseme_weight)
    defaults = rig.facial_defaults()
    out = {name: defaults.get(name, 0.0)
           + (value - defaults.get(name, 0.0)) * weight
           for name, value in full.items()}
    if blink and "lid_open" in out:
        out["lid_open"] = out["lid_open"] * (1.0 - blink)
    return rig.clamp_facial(out)


def blend_expressions(rig: Rig, weights: Mapping[str, float], *,
                      viseme: Optional[str] = None,
                      viseme_weight: float = 1.0) -> dict[str, float]:
    """Weighted mix of library expressions (``determined`` +
    ``tired``), clamped to the rig's channels."""
    from animation.facial import apply_viseme, weighted_expressions

    channels = weighted_expressions(dict(weights))
    if viseme is not None:
        channels = apply_viseme(channels, viseme, viseme_weight)
    known = {c.name for c in rig.facial}
    return rig.clamp_facial(
        {k: v for k, v in channels.items() if k in known})


# ------------------------------------------------------ pose library
@dataclass
class Pose:
    """A named pose: scalar/tuple channels plus optional facial and
    IK-target channels.  Channel naming follows the motion library
    (``root.position``, ``spine.rotation_deg``, ``hand.L.target``,
    ``face.smile`` ...)."""

    name: str
    channels: dict[str, Any] = field(default_factory=dict)
    facial: dict[str, float] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "pose name")
        cleaned: dict[str, Any] = {}
        for channel, value in self.channels.items():
            channel = require_name(channel, "pose channel")
            if isinstance(value, (tuple, list)):
                cleaned[channel] = tuple(
                    finite(v, channel) for v in value)
            else:
                cleaned[channel] = finite(value, channel)
        self.channels = cleaned
        self.facial = {require_name(k, "facial channel"):
                       finite(v, k) for k, v in self.facial.items()}

    def blended(self, other: "Pose", weight: float,
                name: Optional[str] = None) -> "Pose":
        w = unit_interval(weight, "weight")
        channels: dict[str, Any] = {}
        for channel in sorted(set(self.channels) | set(other.channels)):
            a = self.channels.get(channel)
            b = other.channels.get(channel)
            if a is None:
                channels[channel] = b
            elif b is None:
                channels[channel] = a
            elif isinstance(a, tuple) and isinstance(b, tuple):
                if len(a) != len(b):
                    raise ValidationError(
                        f"pose channel {channel!r} shape mismatch")
                channels[channel] = tuple(
                    x + (y - x) * w for x, y in zip(a, b))
            elif isinstance(a, tuple) or isinstance(b, tuple):
                raise ValidationError(
                    f"pose channel {channel!r} mixes scalar/tuple")
            else:
                channels[channel] = a + (b - a) * w
        facial = {}
        for channel in sorted(set(self.facial) | set(other.facial)):
            a = self.facial.get(channel, 0.0)
            b = other.facial.get(channel, 0.0)
            facial[channel] = a + (b - a) * w
        return Pose(name=name or f"{self.name}_to_{other.name}",
                    channels=channels, facial=facial)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name,
                "channels": {k: list(v) if isinstance(v, tuple) else v
                             for k, v in sorted(self.channels.items())},
                "facial": dict(sorted(self.facial.items())),
                "metadata": dict(self.metadata)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Pose":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("pose entry must be an object with a name")
        return cls(name=data["name"],
                   channels=dict(data.get("channels", {})),
                   facial=dict(data.get("facial", {})),
                   metadata=dict(data.get("metadata", {})))


def builtin_poses() -> dict[str, Pose]:
    """Original starter poses (channel values, not copied assets)."""
    poses = [
        Pose("neutral", {"root.position": (0.0, 0.0, 0.95),
                         "spine.rotation_deg": (0.0, 0.0, 0.0),
                         "hand.L.grip": 0.1, "hand.R.grip": 0.1}),
        Pose("t_pose", {"arm.L.raise_deg": 90.0, "arm.R.raise_deg": 90.0,
                        "hand.L.grip": 0.0, "hand.R.grip": 0.0}),
        Pose("crouch", {"root.position": (0.0, 0.0, 0.62),
                        "spine.rotation_deg": (28.0, 0.0, 0.0),
                        "leg.L.flexion_deg": 95.0,
                        "leg.R.flexion_deg": 95.0}),
        Pose("reach_forward", {"spine.rotation_deg": (12.0, 0.0, 0.0),
                               "hand.R.target": (0.25, 0.55, 1.25),
                               "hand.R.grip": 0.2}),
        Pose("point", {"hand.R.target": (0.3, 0.6, 1.45),
                       "hand.R.grip": 0.75,
                       "head.rotation_deg": (0.0, 0.0, -18.0)}),
        Pose("wave", {"arm.R.raise_deg": 145.0, "hand.R.grip": 0.0},
             facial={"smile": 0.7, "cheek_raise": 0.6}),
        Pose("guard", {"root.position": (0.0, 0.0, 0.85),
                       "hand.L.target": (0.18, 0.35, 1.35),
                       "hand.R.target": (-0.18, 0.35, 1.25),
                       "hand.L.grip": 0.85, "hand.R.grip": 0.85},
             facial={"brow_anger": 0.5, "lid_open": 0.8}),
        Pose("bow", {"spine.rotation_deg": (42.0, 0.0, 0.0),
                     "head.rotation_deg": (18.0, 0.0, 0.0)}),
    ]
    return {pose.name: pose for pose in poses}


class PoseLibrary:
    """Named poses with register/get/blend; built-ins included."""

    def __init__(self, include_builtin: bool = True) -> None:
        self._poses: dict[str, Pose] = (builtin_poses()
                                        if include_builtin else {})

    def register(self, pose: Pose, replace: bool = False) -> Pose:
        if not isinstance(pose, Pose):
            raise ValidationError("pose library registers Pose objects")
        if pose.name in self._poses and not replace:
            raise ValidationError(f"pose {pose.name!r} already registered")
        self._poses[pose.name] = pose
        return pose

    def get(self, name: str) -> Pose:
        try:
            return self._poses[name]
        except KeyError:
            raise ValidationError(
                f"unknown pose {name!r}; have {self.names()}") from None

    def names(self) -> list[str]:
        return sorted(self._poses)

    def blend(self, a: str, b: str, weight: float) -> Pose:
        return self.get(a).blended(self.get(b), weight)

    def to_dict(self) -> dict[str, Any]:
        return {"poses": [self._poses[n].to_dict() for n in self.names()]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PoseLibrary":
        library = cls(include_builtin=False)
        for entry in data.get("poses", []):
            library.register(Pose.from_dict(entry))
        return library


# ---------------------------------------------------- motion library
def _keys(*pairs: tuple[float, Any]) -> list[Key]:
    return [Key(time=t, value=v) for t, v in pairs]


def builtin_motions() -> dict[str, Motion]:
    """Original starter motions generated from keys (no mocap)."""
    motions = [
        Motion(name="idle_breath", duration=2.0, tracks={
            "chest.expand": _keys((0.0, 0.0), (1.0, 1.0), (2.0, 0.0)),
            "spine.rotation_deg": _keys((0.0, (0.0, 0.0, 0.0)),
                                        (1.0, (1.5, 0.0, 0.0)),
                                        (2.0, (0.0, 0.0, 0.0))),
            "face.blink": _keys((0.0, 0.0), (1.7, 0.0), (1.8, 1.0),
                                (1.9, 0.0), (2.0, 0.0))}),
        Motion(name="wave", duration=2.0, tracks={
            "arm.R.raise_deg": _keys((0.0, 5.0), (0.5, 145.0),
                                     (1.0, 128.0), (1.5, 145.0),
                                     (2.0, 5.0)),
            "face.smile": _keys((0.0, 0.1), (0.5, 0.8), (2.0, 0.2))},
            events=[EventSpec(0.5, "wave_start")]),
        Motion(name="walk_in_place", duration=1.0, tracks={
            "foot.L.target": _keys(
                (0.0, (0.12, 0.22, 0.02)), (0.25, (0.12, 0.0, 0.14)),
                (0.5, (0.12, -0.22, 0.02)), (0.75, (0.12, 0.0, 0.02)),
                (1.0, (0.12, 0.22, 0.02))),
            "foot.R.target": _keys(
                (0.0, (-0.12, -0.22, 0.02)), (0.25, (-0.12, 0.0, 0.02)),
                (0.5, (-0.12, 0.22, 0.02)), (0.75, (-0.12, 0.0, 0.14)),
                (1.0, (-0.12, -0.22, 0.02))),
            "root.position": _keys(
                (0.0, (0.0, 0.0, 0.93)), (0.25, (0.0, 0.0, 0.96)),
                (0.5, (0.0, 0.0, 0.93)), (0.75, (0.0, 0.0, 0.96)),
                (1.0, (0.0, 0.0, 0.93)))},
            events=[EventSpec(0.0, "footfall_L"),
                    EventSpec(0.5, "footfall_R")]),
        Motion(name="reach_grasp", duration=1.6, tracks={
            "hand.R.target": _keys(
                (0.0, (-0.35, 0.1, 0.95)), (0.7, (0.1, 0.45, 1.2)),
                (1.0, (0.15, 0.52, 1.22)), (1.6, (0.0, 0.35, 1.35))),
            "hand.R.grip": _keys((0.0, 0.1), (0.7, 0.05),
                                 (1.0, 0.85), (1.6, 0.85))},
            events=[EventSpec(1.0, "grasp_contact")]),
        Motion(name="head_turn", duration=1.2, tracks={
            "head.rotation_deg": _keys(
                (0.0, (0.0, 0.0, 0.0)), (0.4, (0.0, 0.0, -32.0)),
                (0.8, (0.0, 0.0, 24.0)), (1.2, (0.0, 0.0, 0.0))),
            "face.gaze_x": _keys((0.0, 0.3), (0.4, -0.7),
                                 (0.8, 0.8), (1.2, 0.3))}),
        Motion(name="mechanical_sweep", duration=2.4, tracks={
            "turret.rotation_deg": _keys(
                (0.0, (0.0, 0.0, -40.0)), (1.2, (0.0, 0.0, 40.0)),
                (2.4, (0.0, 0.0, -40.0))),
            "segment_1.rotation_deg": _keys(
                (0.0, (0.0, 18.0, 0.0)), (1.2, (0.0, -12.0, 0.0)),
                (2.4, (0.0, 18.0, 0.0))),
            "gripper.open": _keys((0.0, 1.0), (1.0, 0.15),
                                  (1.6, 0.15), (2.4, 1.0))},
            events=[EventSpec(1.0, "grip_close"),
                    EventSpec(1.6, "grip_open")]),
    ]
    return {motion.name: motion for motion in motions}


class MotionLibrary:
    """Named motions with register/get/sample; built-ins included."""

    def __init__(self, include_builtin: bool = True) -> None:
        self._motions: dict[str, Motion] = (builtin_motions()
                                            if include_builtin else {})

    def register(self, motion: Motion, replace: bool = False) -> Motion:
        if not isinstance(motion, Motion):
            raise ValidationError("motion library registers Motion objects")
        if motion.name in self._motions and not replace:
            raise ValidationError(
                f"motion {motion.name!r} already registered")
        self._motions[motion.name] = motion
        return motion

    def get(self, name: str) -> Motion:
        try:
            return self._motions[name]
        except KeyError:
            raise ValidationError(
                f"unknown motion {name!r}; have {self.names()}") from None

    def names(self) -> list[str]:
        return sorted(self._motions)

    def sample(self, name: str, time: float) -> dict[str, Any]:
        return self.get(name).sample(time)

    def to_dict(self) -> dict[str, Any]:
        return {"motions": [self._motions[n].to_dict()
                            for n in self.names()]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MotionLibrary":
        library = cls(include_builtin=False)
        for entry in data.get("motions", []):
            library.register(Motion.from_dict(entry))
        return library


# ------------------------------------------------------------ BVH
BVH_CHANNELS = ("Xposition", "Yposition", "Zposition",
                "Xrotation", "Yrotation", "Zrotation")


@dataclass
class BVHJoint:
    name: str
    parent: Optional[str]
    offset: Vec3
    channels: tuple[str, ...] = ()
    end_site_offset: Optional[Vec3] = None

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "parent": self.parent,
                "offset": list(self.offset),
                "channels": list(self.channels),
                "end_site_offset": (list(self.end_site_offset)
                                    if self.end_site_offset else None)}


@dataclass
class BVHData:
    """Parsed BVH: hierarchy, channel layout and motion frames."""

    joints: list[BVHJoint]
    frames: list[list[float]] = field(default_factory=list)
    frame_time: float = 1.0 / 24.0

    def __post_init__(self) -> None:
        if not self.joints:
            raise ValidationError("BVH data needs at least one joint")
        names = [j.name for j in self.joints]
        if len(set(names)) != len(names):
            raise ValidationError("BVH joint names must be unique")
        known = set(names)
        for joint in self.joints:
            if joint.parent is not None and joint.parent not in known:
                raise ValidationError(
                    f"BVH joint {joint.name!r} parent "
                    f"{joint.parent!r} missing")
            for channel in joint.channels:
                if channel not in BVH_CHANNELS:
                    raise ValidationError(
                        f"unknown BVH channel {channel!r}")
        self.frame_time = positive(self.frame_time, "frame_time")
        width = self.channel_count
        for index, frame in enumerate(self.frames):
            if len(frame) != width:
                raise ValidationError(
                    f"BVH frame {index} has {len(frame)} values, "
                    f"channel layout needs {width}")
            for value in frame:
                finite(value, "BVH frame value")

    @property
    def channel_count(self) -> int:
        return sum(len(j.channels) for j in self.joints)

    @property
    def joint_names(self) -> tuple[str, ...]:
        return tuple(j.name for j in self.joints)

    @property
    def duration(self) -> float:
        return max(0, len(self.frames) - 1) * self.frame_time

    @property
    def fps(self) -> float:
        return 1.0 / self.frame_time

    def joint(self, name: str) -> BVHJoint:
        for joint in self.joints:
            if joint.name == name:
                return joint
        raise ValidationError(f"BVH has no joint {name!r}")

    def _channel_values(self, frame: Sequence[float]) -> dict[str, dict[str, float]]:
        if len(frame) != self.channel_count:
            raise ValidationError(
                f"BVH frame has {len(frame)} values, "
                f"needs {self.channel_count}")
        out: dict[str, dict[str, float]] = {}
        cursor = 0
        for joint in self.joints:
            values = {}
            for channel in joint.channels:
                values[channel] = float(frame[cursor])
                cursor += 1
            out[joint.name] = values
        return out

    def local_rotation_deg(self, frame_index: int,
                           joint_name: str) -> Vec3:
        """Local Euler XYZ degrees for one joint in one frame
        (missing rotation channels are 0)."""
        if not 0 <= frame_index < len(self.frames):
            raise ValidationError(
                f"BVH frame index {frame_index} out of range "
                f"0..{len(self.frames) - 1}")
        values = self._channel_values(self.frames[frame_index])[joint_name] \
            if joint_name in self.joint_names else None
        if values is None:
            raise ValidationError(f"BVH has no joint {joint_name!r}")
        return (values.get("Xrotation", 0.0),
                values.get("Yrotation", 0.0),
                values.get("Zrotation", 0.0))

    def joint_positions(self, frame_index: int) -> dict[str, Vec3]:
        """World joint positions for one frame (forward kinematics
        through the hierarchy, rotations in channel order)."""
        if not self.frames:
            # Rest pose: offsets only.
            frame: Sequence[float] = [0.0] * self.channel_count
            if frame_index != 0:
                raise ValidationError("BVH has no motion frames")
        else:
            if not 0 <= frame_index < len(self.frames):
                raise ValidationError(
                    f"BVH frame index {frame_index} out of range")
            frame = self.frames[frame_index]
        values = self._channel_values(frame)
        positions: dict[str, Vec3] = {}
        rotations: dict[str, tuple[Vec3, Vec3, Vec3]] = {}
        for joint in self.joints:  # parents precede children
            local = _rotation_matrix(
                [(channel[0].lower(),
                  values[joint.name].get(channel, 0.0))
                 for channel in joint.channels
                 if channel.endswith("rotation")])
            offset = joint.offset
            pos_channels = values[joint.name]
            if any(c.endswith("position") for c in joint.channels):
                offset = _add(offset, (
                    pos_channels.get("Xposition", 0.0),
                    pos_channels.get("Yposition", 0.0),
                    pos_channels.get("Zposition", 0.0)))
            if joint.parent is None:
                positions[joint.name] = offset
                rotations[joint.name] = local
            else:
                parent_rot = rotations[joint.parent]
                positions[joint.name] = _add(
                    positions[joint.parent],
                    _mat_vec(parent_rot, offset))
                rotations[joint.name] = _mat_mul(parent_rot, local)
        return positions

    def to_rig(self, name: str = "bvh_rig",
               scale: float = 1.0) -> Rig:
        """An XSX rig from the BVH hierarchy (rest-pose positions)."""
        from .rig import Bone

        scale = positive(scale, "scale")
        positions = self.joint_positions(0)
        children: dict[str, list[str]] = {}
        for joint in self.joints:
            if joint.parent:
                children.setdefault(joint.parent, []).append(joint.name)
        bones = []
        for joint in self.joints:
            head = _scale(positions[joint.name], scale)
            if children.get(joint.name):
                tail = _scale(positions[children[joint.name][0]], scale)
            elif joint.end_site_offset is not None:
                tail = _scale(_add(positions[joint.name],
                                   joint.end_site_offset), scale)
            else:
                tail = _add(head, (0.0, 0.0, 0.05 * scale))
            if _length(_sub(tail, head)) <= 1e-9:
                tail = _add(head, (0.0, 0.0, 0.05 * scale))
            bones.append(Bone(joint.name, joint.parent, head, tail))
        return Rig(name=name, bones=bones)

    def to_dict(self) -> dict[str, Any]:
        return {"joints": [j.to_dict() for j in self.joints],
                "frame_time": self.frame_time,
                "frame_count": len(self.frames),
                "channel_count": self.channel_count,
                "duration": self.duration}


def _rotation_matrix(
        axis_angles: Sequence[tuple[str, float]]
) -> tuple[Vec3, Vec3, Vec3]:
    """3x3 rotation from ordered (axis, degrees) rotations."""
    result: tuple[Vec3, Vec3, Vec3] = ((1.0, 0.0, 0.0),
                                       (0.0, 1.0, 0.0),
                                       (0.0, 0.0, 1.0))
    for axis, degrees in axis_angles:
        angle = math.radians(degrees)
        c, s = math.cos(angle), math.sin(angle)
        if axis == "x":
            rot = ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))
        elif axis == "y":
            rot = ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))
        elif axis == "z":
            rot = ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))
        else:
            raise ValidationError(f"unknown rotation axis {axis!r}")
        result = _mat_mul(result, rot)  # type: ignore[arg-type]
    return result


def _mat_mul(a: tuple[Vec3, Vec3, Vec3],
             b: tuple[Vec3, Vec3, Vec3]) -> tuple[Vec3, Vec3, Vec3]:
    return tuple(  # type: ignore[return-value]
        tuple(sum(a[r][k] * b[k][c] for k in range(3))
              for c in range(3)) for r in range(3))


def _mat_vec(m: tuple[Vec3, Vec3, Vec3], v: Vec3) -> Vec3:
    return tuple(sum(m[r][k] * v[k] for k in range(3))  # type: ignore[return-value]
                 for r in range(3))


def parse_bvh(text: str) -> BVHData:
    """Parse BVH text: HIERARCHY (ROOT/JOINT/OFFSET/CHANNELS/End
    Site) and MOTION (Frames/Frame Time + channel rows).

    Malformed input fails loudly with the offending construct named:
    unknown channels, channel-count mismatches, non-numeric frame
    values and unbalanced braces are all errors, never guesses.
    """
    if not isinstance(text, str) or "HIERARCHY" not in text:
        raise ValidationError("BVH import needs HIERARCHY text")
    hierarchy, _, motion_text = text.partition("MOTION")
    tokens = re.findall(r"\{|\}|[^\s{}]+", hierarchy)
    joints: list[BVHJoint] = []
    # Open blocks: {"joint": BVHJoint|None, "end_site": bool}.  A
    # joint's OFFSET/CHANNELS lines arrive *inside* its block, after
    # the '{', so they are applied to the top frame directly --
    # a child JOINT must never clobber its parent's values.
    stack: list[dict[str, Any]] = []
    pending: Optional[dict[str, Any]] = None  # awaiting its '{'
    index = 0

    def _numbers(start: int, count: int, label: str) -> list[float]:
        try:
            return [float(tokens[start + i]) for i in range(count)]
        except (IndexError, ValueError):
            raise ValidationError(
                f"BVH {label} needs {count} numbers") from None

    while index < len(tokens):
        token = tokens[index]
        if token in ("ROOT", "JOINT"):
            if index + 1 >= len(tokens):
                raise ValidationError("BVH joint without a name")
            if pending is not None:
                raise ValidationError(
                    "BVH joint block missing its '{'")
            pending = {"name": tokens[index + 1], "end_site": False}
            index += 2
        elif token == "End":
            if index + 1 >= len(tokens) or tokens[index + 1] != "Site":
                raise ValidationError("BVH 'End' must be 'End Site'")
            if not stack or stack[-1]["end_site"]:
                raise ValidationError("BVH End Site outside any joint")
            pending = {"name": None, "end_site": True}
            index += 2
        elif token == "OFFSET":
            if not stack:
                raise ValidationError("BVH OFFSET outside a joint block")
            offset = tuple(_numbers(index + 1, 3, "OFFSET"))
            frame = stack[-1]
            if frame["end_site"]:
                frame["joint"].end_site_offset = offset  # type: ignore[assignment]
            else:
                frame["joint"].offset = offset  # type: ignore[assignment]
            index += 4
        elif token == "CHANNELS":
            if not stack or stack[-1]["end_site"]:
                raise ValidationError(
                    "BVH CHANNELS outside a joint block")
            try:
                count = int(tokens[index + 1])
            except (IndexError, ValueError):
                raise ValidationError(
                    "BVH CHANNELS needs a count") from None
            channels = tuple(tokens[index + 2:index + 2 + count])
            if len(channels) != count:
                raise ValidationError("BVH CHANNELS list is truncated")
            for channel in channels:
                if channel not in BVH_CHANNELS:
                    raise ValidationError(
                        f"unknown BVH channel {channel!r}")
            stack[-1]["joint"].channels = channels
            index += 2 + count
        elif token == "{":
            if pending is None:
                raise ValidationError("BVH block without a joint name")
            if pending["end_site"]:
                stack.append({"joint": stack[-1]["joint"],
                              "end_site": True})
            else:
                if pending["name"] in {j.name for j in joints}:
                    raise ValidationError(
                        f"duplicate BVH joint {pending['name']!r}")
                parent = (stack[-1]["joint"].name
                          if stack and not stack[-1]["end_site"]
                          else None)
                joint = BVHJoint(name=pending["name"], parent=parent,
                                 offset=(0.0, 0.0, 0.0), channels=())
                joints.append(joint)
                stack.append({"joint": joint, "end_site": False})
            pending = None
            index += 1
        elif token == "}":
            if not stack:
                raise ValidationError("BVH hierarchy has an extra '}'")
            stack.pop()
            index += 1
        elif token == "HIERARCHY":
            index += 1
        else:
            raise ValidationError(f"unexpected BVH token {token!r}")
    if stack or pending is not None:
        open_names = [f["joint"].name for f in stack]
        raise ValidationError(
            f"BVH hierarchy is missing closing braces for {open_names}")
    if not joints:
        raise ValidationError("BVH hierarchy contained no joints")

    frames: list[list[float]] = []
    frame_time = 1.0 / 24.0
    if motion_text.strip():
        declared: Optional[int] = None
        rows: list[list[float]] = []
        for line in motion_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("Frames:"):
                try:
                    declared = int(stripped.split(":", 1)[1])
                except ValueError:
                    raise ValidationError(
                        "BVH Frames: needs an integer") from None
            elif stripped.startswith("Frame Time:"):
                try:
                    frame_time = float(stripped.split(":", 1)[1])
                except ValueError:
                    raise ValidationError(
                        "BVH Frame Time: needs a number") from None
            else:
                try:
                    rows.append([float(v) for v in stripped.split()])
                except ValueError:
                    raise ValidationError(
                        f"BVH motion row is not numeric: "
                        f"{stripped!r}") from None
        if declared is not None and declared != len(rows):
            raise ValidationError(
                f"BVH declares {declared} frames but contains "
                f"{len(rows)} motion rows")
        frames = rows
    return BVHData(joints=joints, frames=frames, frame_time=frame_time)


# Common mocap joint names -> XSX humanoid bone names.
BVH_ALIASES = {
    "hips": "pelvis", "pelvis": "pelvis", "spine": "spine",
    "spine1": "chest", "chest": "chest", "neck": "neck",
    "head": "head",
    "leftarm": "upper_arm.L", "leftforearm": "forearm.L",
    "lefthand": "hand.L", "rightarm": "upper_arm.R",
    "rightforearm": "forearm.R", "righthand": "hand.R",
    "leftupleg": "thigh.L", "leftleg": "shin.L",
    "leftfoot": "foot.L", "lefttoe": "toe.L",
    "rightupleg": "thigh.R", "rightleg": "shin.R",
    "rightfoot": "foot.R", "righttoe": "toe.R",
    "leftshoulder": "clavicle.L", "rightshoulder": "clavicle.R",
}


def _normalized_joint(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def auto_bone_map(source_names: Sequence[str],
                  target_rig: Rig) -> dict[str, str]:
    """Best-effort source->target bone map: exact name, then the
    common mocap aliases, only when the target bone exists."""
    known = set(target_rig.bone_names)
    mapping: dict[str, str] = {}
    for name in source_names:
        if name in known:
            mapping[name] = name
            continue
        alias = BVH_ALIASES.get(_normalized_joint(name))
        if alias and alias in known:
            mapping[name] = alias
    return mapping


@dataclass
class RetargetResult:
    motion: Motion
    mapped: dict[str, str]
    unmapped_source: list[str]
    scale: float
    root_bone: Optional[str]

    def to_dict(self) -> dict[str, Any]:
        return {"motion": self.motion.name,
                "duration": self.motion.duration,
                "mapped": dict(self.mapped),
                "unmapped_source": list(self.unmapped_source),
                "scale": self.scale, "root_bone": self.root_bone}


def retarget_bvh(bvh: BVHData, target_rig: Rig, *,
                 mapping: Optional[Mapping[str, str]] = None,
                 name: str = "retargeted",
                 scale: Optional[float] = None,
                 target_height_m: Optional[float] = None) -> RetargetResult:
    """Retarget BVH motion onto an XSX rig as a :class:`Motion`.

    Each mapped joint becomes a ``<bone>.rotation_deg`` tuple track
    (local Euler XYZ); the root joint's position becomes
    ``<bone>.position``, scaled by ``scale`` or by
    target/source height when ``target_height_m`` is given (source
    height is measured from the rest-pose joint span).  Unmapped
    source joints are reported, not silently dropped; a mapping
    that names a missing target bone is an error.
    """
    if not bvh.frames:
        raise ValidationError("BVH has no motion frames to retarget")
    bone_map = dict(mapping) if mapping is not None else auto_bone_map(
        bvh.joint_names, target_rig)
    known = set(target_rig.bone_names)
    for source, target in bone_map.items():
        if source not in bvh.joint_names:
            raise ValidationError(
                f"retarget map source {source!r} is not a BVH joint")
        if target not in known:
            raise ValidationError(
                f"retarget map target {target!r} is not in rig "
                f"{target_rig.name!r}")
    if not bone_map:
        raise ValidationError(
            "no BVH joints map onto the target rig; pass mapping=")
    if scale is None:
        if target_height_m is not None:
            positions = bvh.joint_positions(0)
            span = max(p[2] for p in positions.values()) - min(
                p[2] for p in positions.values())
            if span <= 1e-9:
                raise ValidationError(
                    "cannot measure BVH height for scaling")
            scale = positive(target_height_m, "target_height_m") / span
        else:
            scale = 1.0
    scale = positive(scale, "scale")
    root_joint = next((j for j in bvh.joints if j.parent is None), None)
    tracks: dict[str, list[Key]] = {}
    for frame_index in range(len(bvh.frames)):
        time = frame_index * bvh.frame_time
        for source, target in bone_map.items():
            rotation = bvh.local_rotation_deg(frame_index, source)
            tracks.setdefault(f"{target}.rotation_deg", []).append(
                Key(time=time, value=rotation))
    root_bone = None
    if root_joint is not None and root_joint.name in bone_map:
        root_bone = bone_map[root_joint.name]
        keys = []
        for frame_index, frame in enumerate(bvh.frames):
            values = bvh._channel_values(frame)[root_joint.name]
            position = _scale(_add(root_joint.offset, (
                values.get("Xposition", 0.0),
                values.get("Yposition", 0.0),
                values.get("Zposition", 0.0))), scale)
            keys.append(Key(time=frame_index * bvh.frame_time,
                            value=position))
        tracks[f"{root_bone}.position"] = keys
    duration = max(bvh.duration, bvh.frame_time)
    motion = Motion(name=name, duration=duration, tracks=tracks)
    return RetargetResult(
        motion=motion, mapped=bone_map,
        unmapped_source=sorted(set(bvh.joint_names) - set(bone_map)),
        scale=scale, root_bone=root_bone)


# ---------------------------------------------- transfer and retiming
@dataclass
class TransferResult:
    motion: Motion
    channel_map: dict[str, str]
    dropped_channels: list[str]
    scale: float

    def to_dict(self) -> dict[str, Any]:
        return {"motion": self.motion.name,
                "channel_map": dict(self.channel_map),
                "dropped_channels": list(self.dropped_channels),
                "scale": self.scale}


def transfer_motion(motion: Motion, *,
                    target_rig: Optional[Rig] = None,
                    bone_map: Optional[Mapping[str, str]] = None,
                    channel_map: Optional[Mapping[str, str]] = None,
                    scale: float = 1.0,
                    name: Optional[str] = None,
                    drop_unmapped: bool = False) -> TransferResult:
    """Transfer a motion to another rig/character.

    Bone-prefixed channels (``upper_arm.L.rotation_deg``) are
    renamed through ``bone_map``; whole channels through
    ``channel_map`` (which wins).  Translation channels
    (``*.position`` / ``*.target`` tuple values) are scaled by
    ``scale`` (the height ratio between characters); rotations and
    scalars are not.  With ``target_rig``, bone channels whose bone
    does not exist on the target are dropped and reported (or kept
    when ``drop_unmapped`` is False and no target rig is given).
    """
    scale = positive(scale, "scale")
    bone_map = dict(bone_map or {})
    channel_map = dict(channel_map or {})
    known = set(target_rig.bone_names) if target_rig else None
    tracks: dict[str, list[Key]] = {}
    applied: dict[str, str] = {}
    dropped: list[str] = []
    for channel, keys in motion.tracks.items():
        if channel in channel_map:
            new_channel = channel_map[channel]
        else:
            prefix, _, suffix = channel.rpartition(".")
            # Bone names themselves contain dots (upper_arm.L), so
            # try the longest known/mapped prefix first.
            new_channel = channel
            parts = channel.split(".")
            for cut in range(len(parts) - 1, 0, -1):
                candidate = ".".join(parts[:cut])
                if candidate in bone_map:
                    new_channel = (bone_map[candidate] + "."
                                   + ".".join(parts[cut:]))
                    break
            else:
                if prefix in bone_map:
                    new_channel = bone_map[prefix] + "." + suffix
        if known is not None:
            parts = new_channel.split(".")
            bone_prefix = next(
                (".".join(parts[:cut])
                 for cut in range(len(parts), 0, -1)
                 if ".".join(parts[:cut]) in known), None)
            looks_like_bone = any(
                new_channel.endswith(suffix) for suffix in
                (".rotation_deg", ".position", ".target",
                 ".flexion_deg", ".raise_deg", ".grip"))
            if bone_prefix is None and looks_like_bone \
                    and not new_channel.startswith(
                        ("face.", "hand.", "foot.", "arm.", "leg.",
                         "root.", "chest.", "gripper.", "turret.")):
                dropped.append(channel)
                continue
            if drop_unmapped and bone_prefix is None \
                    and channel not in channel_map:
                dropped.append(channel)
                continue
        is_translation = new_channel.endswith((".position", ".target"))
        new_keys = []
        for key in keys:
            value = key.value
            if is_translation and isinstance(value, tuple):
                value = tuple(v * scale for v in value)
            new_keys.append(Key(time=key.time, value=value,
                                interp=key.interp))
        if new_channel in tracks:
            raise ValidationError(
                f"transfer maps two channels onto {new_channel!r}")
        tracks[new_channel] = new_keys
        applied[channel] = new_channel
    transferred = Motion(
        name=name or motion.name, duration=motion.duration,
        tracks=tracks,
        markers=[EventSpec(e.time, e.name, dict(e.payload))
                 for e in motion.markers],
        events=[EventSpec(e.time, e.name, dict(e.payload))
                for e in motion.events],
        quat_channels=tuple(
            applied[c] for c in motion.quat_channels if c in applied))
    return TransferResult(motion=transferred, channel_map=applied,
                          dropped_channels=sorted(dropped),
                          scale=scale)


def retime_motion(motion: Motion, *, speed: Optional[float] = None,
                  target_duration: Optional[float] = None,
                  warp: Optional[Sequence[tuple[float, float]]] = None,
                  name: Optional[str] = None) -> Motion:
    """Retime a motion by speed, to a target duration, or through a
    piecewise-linear time warp ``[(source_t, dest_t), ...]`` (for
    ease-in/out holds: two source times may map to one dest time
    only if no keys collide -- collisions are an error, not a
    silent merge).  Exactly one mode must be given."""
    modes = sum(x is not None for x in (speed, target_duration, warp))
    if modes != 1:
        raise ValidationError(
            "retime needs exactly one of speed / target_duration / warp")
    if speed is not None:
        return motion.retimed(positive(speed, "speed"),
                              name=name or motion.name)
    if target_duration is not None:
        target = positive(target_duration, "target_duration")
        if motion.duration <= 0:
            raise ValidationError("cannot retime a zero-duration motion")
        return motion.retimed(motion.duration / target,
                              name=name or motion.name)
    points = [(finite(a, "warp source"), finite(b, "warp dest"))
              for a, b in warp or ()]
    if len(points) < 2:
        raise ValidationError("time warp needs at least two points")
    points.sort()
    for (a0, b0), (a1, b1) in zip(points, points[1:]):
        if a1 <= a0:
            raise ValidationError("warp source times must increase")
        if b1 < b0:
            raise ValidationError(
                "warp dest times must not go backwards")
    if points[0][0] > 0.0 or points[-1][0] < motion.duration:
        raise ValidationError(
            "warp must cover the whole motion "
            f"[0, {motion.duration}]")

    def map_time(t: float) -> float:
        if t <= points[0][0]:
            return points[0][1]
        for (a0, b0), (a1, b1) in zip(points, points[1:]):
            if t <= a1:
                return b0 + (b1 - b0) * (t - a0) / (a1 - a0)
        return points[-1][1]

    tracks: dict[str, list[Key]] = {}
    for channel, keys in motion.tracks.items():
        mapped = [Key(time=map_time(k.time), value=k.value,
                      interp=k.interp) for k in keys]
        times = [k.time for k in mapped]
        if len(set(times)) != len(times):
            raise ValidationError(
                f"time warp collapses keys on {channel!r} onto one "
                "instant; adjust the warp")
        tracks[channel] = mapped
    return Motion(
        name=name or motion.name, duration=map_time(motion.duration),
        tracks=tracks,
        markers=[EventSpec(map_time(e.time), e.name, dict(e.payload))
                 for e in motion.markers],
        events=[EventSpec(map_time(e.time), e.name, dict(e.payload))
                for e in motion.events],
        quat_channels=motion.quat_channels)


__all__ = [
    "PART_KINDS", "TEMPLATE_KINDS", "PartSpec", "CharacterTemplate",
    "mirror_part", "parts_from_rig", "character_template",
    "assemble_character", "RigValidationReport", "validate_rig",
    "LimbSolve", "fk_chain_3d", "pole_position", "blend_chains",
    "solve_limb", "smooth_weight", "FootLock", "FootLocker",
    "finger_grasp_pose", "grasp_for_prop", "hand_contact_solve",
    "expression_names", "viseme_names", "expression_pose",
    "blend_expressions", "Pose", "builtin_poses", "PoseLibrary",
    "builtin_motions", "MotionLibrary", "BVH_CHANNELS", "BVHJoint",
    "BVHData", "parse_bvh", "BVH_ALIASES", "auto_bone_map",
    "RetargetResult", "retarget_bvh", "TransferResult",
    "transfer_motion", "retime_motion",
]
