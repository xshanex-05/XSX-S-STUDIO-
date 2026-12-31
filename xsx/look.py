"""Material and lighting specifications (per-project art direction).

Materials adapt ``rendering.material_families``: a spec names a
physical family (felt, clay, metal, glass, skin, fabric...), an
optional wetness and validated parameter overrides, and can emit
Principled-BSDF parameter data for a backend.  Families are starting
points, not a style lock: any project can override colour/roughness
etc. or define its own family parameters through overrides.

Lighting is a backend-neutral spec (sun/point/spot/area + ambient/
world).  ``rendering.lighting`` is the legacy 2D painter's rim/key
helper and is intentionally not imported here (see docs/XSX-API.md
classification table).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import (ValidationError, choice, color, finite,
                     non_negative, positive, require_name, unit_interval,
                     vec3)

# Override keys accepted on a MaterialSpec, with their valid ranges.
_UNIT_OVERRIDES = ("roughness", "metallic", "transmission", "clearcoat",
                   "clearcoat_roughness", "subsurface", "sheen",
                   "bump_strength", "micro_roughness_variation", "glint",
                   "diffuse_wrap", "fresnel_strength", "translucency",
                   "specular_intensity", "anisotropy")
_POSITIVE_OVERRIDES = ("bump_scale", "displacement_scale", "micro_scale",
                       "subsurface_radius")
_COLOR_OVERRIDES = ("base_color", "subsurface_color", "sheen_color")
OVERRIDE_KEYS = _UNIT_OVERRIDES + _POSITIVE_OVERRIDES + _COLOR_OVERRIDES \
    + ("ior", "displacement_strength")


def material_family_names() -> tuple[str, ...]:
    from rendering.material_families import FAMILY_NAMES

    return tuple(FAMILY_NAMES)


@dataclass
class MaterialSpec:
    name: str
    family: str = "clay"
    wetness: float = 0.0
    overrides: dict[str, Any] = field(default_factory=dict)
    texture_asset_id: Optional[str] = None
    normal_asset_id: Optional[str] = None

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "material name")
        self.family = require_name(self.family, "material family")
        self.wetness = unit_interval(self.wetness, "wetness")
        if not isinstance(self.overrides, dict):
            raise ValidationError("material overrides must be a dict")
        cleaned: dict[str, Any] = {}
        for key, value in self.overrides.items():
            if key not in OVERRIDE_KEYS:
                raise ValidationError(
                    f"unknown material override {key!r}; "
                    f"known: {sorted(OVERRIDE_KEYS)}")
            if key in _UNIT_OVERRIDES:
                cleaned[key] = unit_interval(value, key)
            elif key in _POSITIVE_OVERRIDES:
                cleaned[key] = positive(value, key)
            elif key in _COLOR_OVERRIDES:
                cleaned[key] = list(color(value, key))
            elif key == "ior":
                ior = finite(value, "ior")
                if not 1.0 <= ior <= 2.5:
                    raise ValidationError("ior must be in 1..2.5")
                cleaned[key] = ior
            else:  # displacement_strength
                cleaned[key] = non_negative(value, key)
        self.overrides = cleaned
        for field_name in ("texture_asset_id", "normal_asset_id"):
            value = getattr(self, field_name)
            if value is not None:
                setattr(self, field_name, require_name(value, field_name))
        # Resolve the family now: unknown families fail at authoring.
        self.to_family()

    def to_family(self):
        """The resolved ``rendering.material_families.MaterialFamily``
        (wet variant + overrides applied)."""
        from dataclasses import replace

        from rendering.material_families import get_family, wet_variant

        try:
            family = get_family(self.family)
        except KeyError as exc:
            raise ValidationError(str(exc)) from exc
        if self.wetness > 0:
            family = wet_variant(family, self.wetness)
        if self.overrides:
            values = {k: tuple(v) if k in _COLOR_OVERRIDES else v
                      for k, v in self.overrides.items()}
            family = replace(family, name=self.name, **values)
        return family

    def principled_params(self) -> dict[str, Any]:
        """Principled-BSDF parameter data for a 3D backend."""
        from rendering.material_families import principled_bsdf_params

        return principled_bsdf_params(self.to_family())

    def errors(self) -> list[str]:
        """Cross-field plausibility problems ([] = plausible)."""
        from rendering.material_families import family_errors

        return list(family_errors(self.to_family()))

    def light_response(self, n_dot_l: float, n_dot_v: float = 1.0,
                       backlit: float = 0.0) -> dict[str, float]:
        from rendering.material_families import evaluate_light_response

        return evaluate_light_response(self.to_family(), n_dot_l,
                                       n_dot_v, backlit)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "family": self.family,
                "wetness": self.wetness, "overrides": self.overrides,
                "texture_asset_id": self.texture_asset_id,
                "normal_asset_id": self.normal_asset_id}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MaterialSpec":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("material entry must be an object with a name")
        return cls(name=data["name"], family=data.get("family", "clay"),
                   wetness=data.get("wetness", 0.0),
                   overrides=dict(data.get("overrides", {})),
                   texture_asset_id=data.get("texture_asset_id"),
                   normal_asset_id=data.get("normal_asset_id"))


LIGHT_KINDS = ("sun", "point", "spot", "area")


@dataclass
class LightSpec:
    name: str
    kind: str = "point"
    position: tuple[float, float, float] = (2.0, -2.0, 3.0)
    target: tuple[float, float, float] = (0.0, 0.0, 1.0)
    color: tuple[float, float, float] = (1.0, 0.9, 0.8)
    intensity: float = 100.0
    angle_deg: float = 45.0       # spot cone / sun angular size
    radius: float = 0.1           # soft-shadow source size, metres
    cast_shadow: bool = True

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "light name")
        self.kind = choice(self.kind, "light kind", LIGHT_KINDS)
        self.position = vec3(self.position, "light position")
        self.target = vec3(self.target, "light target")
        self.color = color(self.color, "light color")
        self.intensity = non_negative(self.intensity, "intensity")
        self.angle_deg = finite(self.angle_deg, "angle_deg")
        if not 0.0 < self.angle_deg <= 180.0:
            raise ValidationError("angle_deg must be in (0, 180]")
        self.radius = non_negative(self.radius, "radius")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind,
                "position": list(self.position), "target": list(self.target),
                "color": list(self.color), "intensity": self.intensity,
                "angle_deg": self.angle_deg, "radius": self.radius,
                "cast_shadow": bool(self.cast_shadow)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LightSpec":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("light entry must be an object with a name")
        return cls(name=data["name"], kind=data.get("kind", "point"),
                   position=data.get("position", (2, -2, 3)),
                   target=data.get("target", (0, 0, 1)),
                   color=data.get("color", (1, 0.9, 0.8)),
                   intensity=data.get("intensity", 100.0),
                   angle_deg=data.get("angle_deg", 45.0),
                   radius=data.get("radius", 0.1),
                   cast_shadow=bool(data.get("cast_shadow", True)))


@dataclass
class LightingRig:
    """A named set of lights plus ambient/world and exposure.
    Art direction is per project: build the rig the project needs,
    there is no house lighting lock."""

    name: str = "default"
    lights: list[LightSpec] = field(default_factory=list)
    ambient_color: tuple[float, float, float] = (0.2, 0.25, 0.35)
    ambient_intensity: float = 0.3
    world_color: tuple[float, float, float] = (0.05, 0.07, 0.12)
    exposure: float = 1.0

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "lighting rig name")
        names = [light.name for light in self.lights]
        if len(set(names)) != len(names):
            raise ValidationError("duplicate light names")
        self.ambient_color = color(self.ambient_color, "ambient_color")
        self.ambient_intensity = non_negative(self.ambient_intensity,
                                              "ambient_intensity")
        self.world_color = color(self.world_color, "world_color")
        self.exposure = positive(self.exposure, "exposure")

    def light(self, name: str) -> LightSpec:
        for light in self.lights:
            if light.name == name:
                return light
        raise ValidationError(f"no light {name!r} in rig {self.name!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name,
                "lights": [light.to_dict() for light in self.lights],
                "ambient_color": list(self.ambient_color),
                "ambient_intensity": self.ambient_intensity,
                "world_color": list(self.world_color),
                "exposure": self.exposure}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LightingRig":
        if not isinstance(data, dict):
            raise ValidationError("lighting rig must be an object")
        return cls(name=data.get("name", "default"),
                   lights=[LightSpec.from_dict(x)
                           for x in data.get("lights", [])],
                   ambient_color=data.get("ambient_color", (0.2, 0.25, 0.35)),
                   ambient_intensity=data.get("ambient_intensity", 0.3),
                   world_color=data.get("world_color", (0.05, 0.07, 0.12)),
                   exposure=data.get("exposure", 1.0))
