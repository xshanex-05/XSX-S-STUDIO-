"""Character-independent rig templates.

A template is a starting skeleton + controls for a *kind* of
performer, not a specific character: humanoid, cartoon (exaggerated
proportions), quadruped, bird, mechanical (hinges/pistons), facial
morph-only, a custom skeleton from an explicit bone list, and import
from an XSX rig dict or a BVH hierarchy.  Every template returns the
same :class:`~xsx.rig.Rig` type, so timeline/graph/backend code does
not care which template a character came from.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from .errors import ValidationError, require_name
from .rig import (Bone, FacialChannel, FingerSpec, FootControl,
                  HandControl, IKChain, JointLimit, Rig, humanoid_rig)

TEMPLATE_NAMES = ("humanoid", "cartoon", "quadruped", "bird",
                  "mechanical", "facial_morph", "custom", "imported")


def cartoon_rig(name: str = "cartoon", head_scale: float = 1.6,
                limb_scale: float = 0.8) -> Rig:
    """Humanoid topology with cartoon proportions: bigger head,
    shorter limbs.  Same bone names, so motions retarget 1:1."""
    if head_scale <= 0 or limb_scale <= 0:
        raise ValidationError("cartoon scales must be > 0")
    base = humanoid_rig(name)
    bones = []
    for bone in base.bones:
        head, tail = bone.head, bone.tail
        if bone.name in ("head", "neck"):
            tail = (tail[0], tail[1],
                    head[2] + (tail[2] - head[2]) * head_scale)
        if any(token in bone.name for token in
               ("arm", "forearm", "thigh", "shin")):
            head = (head[0] * limb_scale, head[1], head[2])
            tail = (tail[0] * limb_scale, tail[1],
                    head[2] + (tail[2] - bone.head[2]) * limb_scale)
        bones.append(Bone(bone.name, bone.parent, head, tail,
                          bone.roll_deg, bone.deform))
    return Rig(name=name, bones=bones, limits=base.limits,
               ik_chains=base.ik_chains, feet=base.feet, hands=base.hands,
               fingers=base.fingers, facial=base.facial)


def quadruped_rig(name: str = "quadruped") -> Rig:
    """Four-legged creature: spine chain, neck/head/jaw, ears, tail
    chain, front/hind legs with IK + poles, toe bones."""
    bones = [
        Bone("root", None, (0, 0, 0), (0, 0, 0.12), deform=False),
        Bone("pelvis", "root", (0, -0.42, 0.72), (0, -0.28, 0.74)),
        Bone("spine", "pelvis", (0, -0.28, 0.74), (0, 0.02, 0.76)),
        Bone("chest", "spine", (0, 0.02, 0.76), (0, 0.30, 0.78)),
        Bone("neck", "chest", (0, 0.30, 0.78), (0, 0.48, 0.95)),
        Bone("head", "neck", (0, 0.48, 0.95), (0, 0.68, 0.98)),
        Bone("jaw", "head", (0, 0.52, 0.88), (0, 0.68, 0.86)),
        Bone("tail_1", "pelvis", (0, -0.42, 0.74), (0, -0.62, 0.82)),
        Bone("tail_2", "tail_1", (0, -0.62, 0.82), (0, -0.80, 0.78)),
        Bone("tail_3", "tail_2", (0, -0.80, 0.78), (0, -0.94, 0.66)),
    ]
    limits = [JointLimit("neck", "x", -45, 45),
              JointLimit("head", "x", -35, 35),
              JointLimit("jaw", "x", 0, 40)]
    chains: list[IKChain] = []
    feet: list[FootControl] = []
    for side, sign in (("L", 1.0), ("R", -1.0)):
        bones += [
            Bone(f"ear.{side}", "head",
                 (0.07 * sign, 0.46, 1.02), (0.10 * sign, 0.42, 1.16)),
            # front leg: upper / forearm / paw
            Bone(f"upper_front.{side}", "chest",
                 (0.14 * sign, 0.26, 0.72), (0.15 * sign, 0.24, 0.40)),
            Bone(f"forearm_front.{side}", f"upper_front.{side}",
                 (0.15 * sign, 0.24, 0.40), (0.15 * sign, 0.26, 0.10)),
            Bone(f"paw_front.{side}", f"forearm_front.{side}",
                 (0.15 * sign, 0.26, 0.10), (0.15 * sign, 0.36, 0.03)),
            # hind leg: thigh / shin / paw (hock bends backward)
            Bone(f"thigh_hind.{side}", "pelvis",
                 (0.15 * sign, -0.36, 0.70), (0.16 * sign, -0.28, 0.38)),
            Bone(f"shin_hind.{side}", f"thigh_hind.{side}",
                 (0.16 * sign, -0.28, 0.38), (0.16 * sign, -0.40, 0.12)),
            Bone(f"paw_hind.{side}", f"shin_hind.{side}",
                 (0.16 * sign, -0.40, 0.12), (0.16 * sign, -0.30, 0.03)),
        ]
        limits += [JointLimit(f"forearm_front.{side}", "x", 2, 150),
                   JointLimit(f"shin_hind.{side}", "x", 2, 150)]
        chains += [
            IKChain(f"leg_front.{side}",
                    (f"upper_front.{side}", f"forearm_front.{side}"),
                    pole=(0.15 * sign, -0.3, 0.4),
                    target=(0.15 * sign, 0.26, 0.10)),
            IKChain(f"leg_hind.{side}",
                    (f"thigh_hind.{side}", f"shin_hind.{side}"),
                    pole=(0.16 * sign, 0.2, 0.38),
                    target=(0.16 * sign, -0.40, 0.12)),
        ]
        feet.append(FootControl(side, f"paw_front.{side}"))
    return Rig(name=name, bones=bones, limits=limits, ik_chains=chains,
               feet=feet)


def bird_rig(name: str = "bird") -> Rig:
    """Bird: body, neck/head/beak, two 3-segment wings, tail fan
    base, two legs with toes."""
    bones = [
        Bone("root", None, (0, 0, 0), (0, 0, 0.08), deform=False),
        Bone("body", "root", (0, -0.16, 0.42), (0, 0.14, 0.50)),
        Bone("neck", "body", (0, 0.14, 0.50), (0, 0.24, 0.66)),
        Bone("head", "neck", (0, 0.24, 0.66), (0, 0.34, 0.70)),
        Bone("beak", "head", (0, 0.34, 0.68), (0, 0.46, 0.66)),
        Bone("tail", "body", (0, -0.16, 0.42), (0, -0.40, 0.50)),
    ]
    limits = [JointLimit("neck", "x", -50, 50),
              JointLimit("head", "x", -40, 40),
              JointLimit("beak", "x", 0, 35)]
    chains: list[IKChain] = []
    feet: list[FootControl] = []
    for side, sign in (("L", 1.0), ("R", -1.0)):
        bones += [
            Bone(f"wing_upper.{side}", "body",
                 (0.08 * sign, 0.06, 0.52), (0.34 * sign, 0.02, 0.56)),
            Bone(f"wing_forearm.{side}", f"wing_upper.{side}",
                 (0.34 * sign, 0.02, 0.56), (0.56 * sign, -0.04, 0.54)),
            Bone(f"wing_tip.{side}", f"wing_forearm.{side}",
                 (0.56 * sign, -0.04, 0.54), (0.78 * sign, -0.14, 0.50)),
            Bone(f"thigh.{side}", "body",
                 (0.07 * sign, -0.02, 0.40), (0.08 * sign, 0.02, 0.22)),
            Bone(f"shin.{side}", f"thigh.{side}",
                 (0.08 * sign, 0.02, 0.22), (0.08 * sign, -0.02, 0.05)),
            Bone(f"foot.{side}", f"shin.{side}",
                 (0.08 * sign, -0.02, 0.05), (0.08 * sign, 0.08, 0.02)),
            Bone(f"toe.{side}", f"foot.{side}",
                 (0.08 * sign, 0.08, 0.02), (0.08 * sign, 0.16, 0.01)),
        ]
        limits += [JointLimit(f"wing_forearm.{side}", "z", -10, 160),
                   JointLimit(f"shin.{side}", "x", 2, 150)]
        chains.append(IKChain(f"leg.{side}",
                              (f"thigh.{side}", f"shin.{side}"),
                              pole=(0.08 * sign, 0.3, 0.22),
                              target=(0.08 * sign, -0.02, 0.05)))
        feet.append(FootControl(side, f"foot.{side}"))
    return Rig(name=name, bones=bones, limits=limits, ik_chains=chains,
               feet=feet)


def mechanical_rig(name: str = "mechanical", joints: int = 4) -> Rig:
    """Articulated machine: rotating base, a chain of hinge joints
    (robot arm / crane / vehicle turret style), gripper fingers.
    ``joints`` is the number of arm segments (>= 2)."""
    if isinstance(joints, bool) or not isinstance(joints, int) or joints < 2:
        raise ValidationError("mechanical rig needs joints >= 2")
    bones = [
        Bone("root", None, (0, 0, 0), (0, 0, 0.10), deform=False),
        Bone("base", "root", (0, 0, 0.10), (0, 0, 0.30)),
        Bone("turret", "base", (0, 0, 0.30), (0, 0, 0.48)),
    ]
    limits = [JointLimit("turret", "z", -180, 180)]
    parent = "turret"
    z = 0.48
    segment_names = []
    for index in range(joints):
        bone_name = f"segment_{index + 1}"
        length = 0.42 - 0.04 * index
        bones.append(Bone(bone_name, parent, (0, 0, z), (0, 0, z + length)))
        limits.append(JointLimit(bone_name, "y", -120, 120))
        segment_names.append(bone_name)
        parent = bone_name
        z += length
    bones.append(Bone("wrist", parent, (0, 0, z), (0, 0, z + 0.14)))
    limits.append(JointLimit("wrist", "z", -180, 180))
    fingers: list[FingerSpec] = []
    for side, sign in (("L", 1.0), ("R", -1.0)):
        parent = "wrist"
        finger_bones = []
        finger_z = z + 0.14
        for joint in range(3):
            bone_name = f"gripper_{joint + 1}.{side}"
            bones.append(Bone(bone_name, parent,
                              (0.05 * sign, 0, finger_z),
                              (0.05 * sign, 0, finger_z + 0.09)))
            finger_bones.append(bone_name)
            parent = bone_name
            finger_z += 0.09
        fingers.append(FingerSpec(
            side, "index",
            (finger_bones[0], finger_bones[1], finger_bones[2]),
            max_curl_deg=(70.0, 70.0, 70.0)))
    chains = [IKChain("arm", (segment_names[0], segment_names[1]),
                      pole=(0, -0.6, 0.9), target=(0, 0, z))]
    return Rig(name=name, bones=bones, limits=limits, ik_chains=chains,
               fingers=fingers)


def facial_morph_rig(name: str = "facial_morph",
                     channels: Optional[Iterable[str]] = None) -> Rig:
    """Morph-target face rig: one head bone plus facial channels
    (the full ``animation.facial`` set by default).  For dialogue /
    expression work without a body skeleton."""
    from animation.facial import CHANNELS, _DEFAULTS

    names = list(channels) if channels is not None else list(CHANNELS)
    facial = []
    for channel in names:
        if channel in CHANNELS:
            lo, hi = CHANNELS[channel]
            facial.append(FacialChannel(channel, lo, hi, _DEFAULTS[channel]))
        else:
            facial.append(FacialChannel(require_name(channel, "channel"),
                                        0.0, 1.0, 0.0))
    bones = [Bone("root", None, (0, 0, 0), (0, 0, 0.1), deform=False),
             Bone("head", "root", (0, 0, 0.1), (0, 0, 0.34)),
             Bone("jaw", "head", (0, 0.02, 0.16), (0, 0.10, 0.12))]
    return Rig(name=name, bones=bones,
               limits=[JointLimit("jaw", "x", 0, 40)], facial=facial)


def custom_rig(name: str, bones: Iterable[Bone], **kwargs: Any) -> Rig:
    """A rig from an explicit bone list (any creature/machine the
    templates do not cover).  Extra Rig fields pass through."""
    bone_list = list(bones)
    if not bone_list:
        raise ValidationError("custom rig needs at least one bone")
    return Rig(name=name, bones=bone_list, **kwargs)


def rig_from_dict(data: dict[str, Any]) -> Rig:
    """Import a rig from its XSX dict form (round-trips to_dict)."""
    return Rig.from_dict(data)


def rig_from_bvh(text: str, name: str = "imported") -> Rig:
    """Import a skeleton from BVH hierarchy text.

    Parses ROOT/JOINT/OFFSET/End Site structure into bones whose
    head is the accumulated offset and whose tail points at the
    first child (or extends the parent direction for end sites).
    Motion data is ignored: this imports the *skeleton*, retargeting
    BVH motion is a backend/importer task (capability: partial).
    """
    if not isinstance(text, str) or "HIERARCHY" not in text:
        raise ValidationError("BVH import needs HIERARCHY text")
    tokens = re.findall(r"\{|\}|[^\s{}]+", text)
    bones: list[Bone] = []
    stack: list[tuple[str, tuple[float, float, float]]] = []
    pending_name: Optional[str] = None
    pending_offset: Optional[tuple[float, float, float]] = None
    index = 0
    positions: dict[str, tuple[float, float, float]] = {}
    order: list[tuple[str, Optional[str]]] = []
    while index < len(tokens):
        token = tokens[index]
        if token in ("ROOT", "JOINT"):
            if index + 1 >= len(tokens):
                raise ValidationError("BVH joint without a name")
            pending_name = tokens[index + 1]
            index += 2
            continue
        if token == "End":
            pending_name = (stack[-1][0] + "_end") if stack else "end"
            index += 2  # skip 'Site'
            continue
        if token == "OFFSET":
            try:
                pending_offset = tuple(
                    float(tokens[index + 1 + i]) for i in range(3))  # type: ignore[assignment]
            except (IndexError, ValueError):
                raise ValidationError("BVH OFFSET needs three numbers") from None
            index += 4
            continue
        if token == "{":
            if pending_name is None:
                raise ValidationError("BVH block without a joint name")
            parent = stack[-1][0] if stack else None
            parent_pos = stack[-1][1] if stack else (0.0, 0.0, 0.0)
            offset = pending_offset or (0.0, 0.0, 0.0)
            position = tuple(parent_pos[i] + offset[i] for i in range(3))
            if pending_name in positions:
                raise ValidationError(f"duplicate BVH joint {pending_name!r}")
            positions[pending_name] = position  # type: ignore[assignment]
            order.append((pending_name, parent))
            stack.append((pending_name, position))  # type: ignore[arg-type]
            pending_name = None
            pending_offset = None
            index += 1
            continue
        if token == "}":
            if stack:
                stack.pop()
            index += 1
            continue
        if token == "MOTION":
            break
        index += 1
    if not order:
        raise ValidationError("BVH hierarchy contained no joints")
    children: dict[str, list[str]] = {}
    for joint, parent in order:
        if parent:
            children.setdefault(parent, []).append(joint)
    for joint, parent in order:
        head = positions[joint]
        if children.get(joint):
            tail = positions[children[joint][0]]
            if tail == head:
                tail = (head[0], head[1], head[2] + 0.05)
        elif parent:
            parent_pos = positions[parent]
            direction = tuple(head[i] - parent_pos[i] for i in range(3))
            if direction == (0.0, 0.0, 0.0):
                direction = (0.0, 0.0, 0.05)
            tail = tuple(head[i] + direction[i] for i in range(3))
        else:
            tail = (head[0], head[1], head[2] + 0.1)
        bones.append(Bone(joint, parent, head, tail))  # type: ignore[arg-type]
    return Rig(name=name, bones=bones)


def build_template(template: str, name: Optional[str] = None,
                   **kwargs: Any) -> Rig:
    """Build a rig by template name."""
    builders = {"humanoid": humanoid_rig, "cartoon": cartoon_rig,
                "quadruped": quadruped_rig, "bird": bird_rig,
                "mechanical": mechanical_rig,
                "facial_morph": facial_morph_rig}
    if template not in builders:
        raise ValidationError(
            f"unknown rig template {template!r}; known: "
            f"{sorted(builders)} plus custom/imported constructors")
    return builders[template](name or template, **kwargs)
