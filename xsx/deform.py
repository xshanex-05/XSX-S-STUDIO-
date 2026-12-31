"""Deformation specifications: skinning weights and deformer stack.

Modular and character-independent: a deformer targets a scene node
(or a 2D element) and names its driver (rig, bone, channel).  The
core validates the stack and skin weights; evaluating deformation
on geometry is a backend job (Blender armature/lattice/modifiers,
or the 2D backend's element hierarchy).  Capability: Partial.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from .errors import (ValidationError, choice, finite, require_name,
                     unit_interval)

DEFORMER_KINDS = ("armature_skin", "lattice", "bend", "twist",
                  "taper", "wave", "displace", "morph", "custom")


@dataclass
class SkinWeights:
    """Vertex-group -> {bone: weight} mapping.  Weights per group
    must be non-negative and sum to 1 (within tolerance): an
    unnormalized group deforms unpredictably in every backend."""

    groups: dict[str, dict[str, float]] = field(default_factory=dict)
    tolerance: float = 1e-3

    def __post_init__(self) -> None:
        cleaned: dict[str, dict[str, float]] = {}
        for group, weights in self.groups.items():
            group = require_name(group, "vertex group")
            if not weights:
                raise ValidationError(f"skin group {group!r} has no weights")
            cleaned_weights = {}
            for bone, weight in weights.items():
                bone = require_name(bone, "bone")
                value = finite(weight, f"weight[{bone!r}]")
                if value < 0:
                    raise ValidationError("skin weights must be >= 0")
                cleaned_weights[bone] = value
            total = sum(cleaned_weights.values())
            if abs(total - 1.0) > self.tolerance:
                raise ValidationError(
                    f"skin group {group!r} weights sum to {total}, not 1; "
                    "normalize them (SkinWeights.normalized helps)")
            cleaned[group] = cleaned_weights
        self.groups = cleaned

    @classmethod
    def normalized(cls, groups: Mapping[str, Mapping[str, float]]) -> "SkinWeights":
        out = {}
        for group, weights in groups.items():
            total = sum(weights.values())
            if total <= 0:
                raise ValidationError(
                    f"skin group {group!r} weights sum to {total}")
            out[group] = {bone: weight / total
                          for bone, weight in weights.items()}
        return cls(groups=out)

    def bones_used(self) -> tuple[str, ...]:
        return tuple(sorted({bone for weights in self.groups.values()
                             for bone in weights}))

    def validate_against_rig(self, rig: Any) -> None:
        known = set(rig.bone_names)
        missing = [b for b in self.bones_used() if b not in known]
        if missing:
            raise ValidationError(
                f"skin weights reference bones not in rig "
                f"{rig.name!r}: {missing}")

    def to_dict(self) -> dict[str, Any]:
        return {"groups": {g: dict(w) for g, w in sorted(self.groups.items())}}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SkinWeights":
        if not isinstance(data, dict):
            raise ValidationError("skin weights must be an object")
        return cls(groups={g: dict(w)
                           for g, w in data.get("groups", {}).items()})


@dataclass
class DeformerSpec:
    id: str
    kind: str = "armature_skin"
    target_node_id: Optional[str] = None
    target_element_id: Optional[str] = None
    rig_name: Optional[str] = None
    driver_channel: Optional[str] = None
    strength: float = 1.0
    parameters: dict[str, Any] = field(default_factory=dict)
    skin: Optional[SkinWeights] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "deformer id")
        self.kind = choice(self.kind, "deformer kind", DEFORMER_KINDS)
        if self.target_node_id is None and self.target_element_id is None:
            raise ValidationError(
                "deformer needs a target_node_id or target_element_id")
        for field_name in ("target_node_id", "target_element_id",
                           "rig_name", "driver_channel"):
            value = getattr(self, field_name)
            if value is not None:
                setattr(self, field_name, require_name(value, field_name))
        if self.kind == "armature_skin" and self.rig_name is None:
            raise ValidationError("armature_skin deformer needs a rig_name")
        self.strength = unit_interval(self.strength, "strength")
        if not isinstance(self.parameters, dict):
            raise ValidationError("deformer parameters must be a dict")

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind,
                "target_node_id": self.target_node_id,
                "target_element_id": self.target_element_id,
                "rig_name": self.rig_name,
                "driver_channel": self.driver_channel,
                "strength": self.strength, "parameters": self.parameters,
                "skin": self.skin.to_dict() if self.skin else None,
                "enabled": bool(self.enabled)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeformerSpec":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("deformer entry must be an object with an id")
        return cls(id=data["id"], kind=data.get("kind", "armature_skin"),
                   target_node_id=data.get("target_node_id"),
                   target_element_id=data.get("target_element_id"),
                   rig_name=data.get("rig_name"),
                   driver_channel=data.get("driver_channel"),
                   strength=data.get("strength", 1.0),
                   parameters=dict(data.get("parameters", {})),
                   skin=(SkinWeights.from_dict(data["skin"])
                         if data.get("skin") else None),
                   enabled=bool(data.get("enabled", True)))
