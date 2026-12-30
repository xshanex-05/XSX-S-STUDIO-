"""Material families -- physical surface params for the handmade world.

rendering/materials.py describes how the 2D painterly pass brushes a
surface (stroke length/alpha per zone).  This module is the 3D side:
each family is the parameter set a Principled-BSDF-style shader needs
to read as felt, clay, yarn, moss, wet stone and so on at miniature
scale, plus how the surface answers light:

  roughness / metallic / ior / transmission / clearcoat
  subsurface (+ radius tint) for skin, clay, snow, wax-like felt
  sheen for fabric, felt, fur rims
  bump_scale/strength, displacement_scale/strength (metres at the
    ~3 m diorama scale; displacement is real geometry displacement)
  micro_scale / micro_roughness_variation / glint: the fine grain
    that stops a surface reading as smooth CG plastic
  light response: diffuse_wrap (soft terminator), fresnel_strength,
    translucency (backlit glow), specular_intensity

Pure data + math, no bpy: principled_bsdf_params() maps a family to
Blender Principled input names for a scene builder to apply, and
evaluate_light_response() is a small analytic preview (wrap diffuse +
Fresnel specular) so tests and look-dev can reason without rendering.

"wet" is both a family (generic wet surface) and a modifier:
wet_variant(family, wetness) darkens albedo, drops roughness, adds
clearcoat and calms displacement -- apply it to stone/wood/fabric
for rain scenes instead of authoring wet copies of everything.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace


def _clamp01(x):
    return max(0.0, min(1.0, x))


def _lerp(a, b, f):
    return a + (b - a) * f


def _lerp3(a, b, f):
    return tuple(_lerp(a[i], b[i], f) for i in range(3))


@dataclass(frozen=True)
class MaterialFamily:
    name: str
    base_color: tuple            # linear RGB 0..1
    roughness: float             # 0 mirror .. 1 fully matte
    metallic: float = 0.0
    ior: float = 1.45
    transmission: float = 0.0    # 0 opaque .. 1 glass-like
    clearcoat: float = 0.0
    clearcoat_roughness: float = 0.25
    subsurface: float = 0.0
    subsurface_color: tuple = (1.0, 0.6, 0.45)
    subsurface_radius: float = 0.01   # metres
    sheen: float = 0.0
    sheen_color: tuple = (1.0, 0.95, 0.9)
    bump_scale: float = 0.02          # feature size, metres
    bump_strength: float = 0.3        # 0..1
    displacement_scale: float = 0.05  # feature size, metres
    displacement_strength: float = 0.0  # metres of relief
    micro_scale: float = 0.002        # fine grain size, metres
    micro_roughness_variation: float = 0.15  # +/- roughness at micro
    glint: float = 0.0           # sparkle: snow, wet stone, sand
    diffuse_wrap: float = 0.15   # terminator softness 0..1
    fresnel_strength: float = 0.5
    translucency: float = 0.0    # backlit through-glow 0..1
    specular_intensity: float = 0.5
    anisotropy: float = 0.0      # brushed metal, hair, yarn direction
    notes: str = ""

    def __post_init__(self):
        object.__setattr__(self, "base_color", tuple(self.base_color))
        for key in ("roughness", "metallic", "transmission",
                    "clearcoat", "clearcoat_roughness", "subsurface",
                    "sheen", "bump_strength", "micro_roughness_variation",
                    "glint", "diffuse_wrap", "fresnel_strength",
                    "translucency", "specular_intensity", "anisotropy"):
            value = getattr(self, key)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{self.name}: {key}={value} outside 0..1")
        if not 1.0 <= self.ior <= 2.5:
            raise ValueError(f"{self.name}: ior={self.ior} outside 1..2.5")
        for key in ("bump_scale", "displacement_scale", "micro_scale",
                    "subsurface_radius"):
            if getattr(self, key) <= 0:
                raise ValueError(f"{self.name}: {key} must be > 0")
        if self.displacement_strength < 0:
            raise ValueError(f"{self.name}: displacement_strength < 0")
        if len(self.base_color) != 3 or any(
                not 0.0 <= c <= 1.0 for c in self.base_color):
            raise ValueError(f"{self.name}: base_color must be RGB 0..1")


# Base colours are starting tints for look-dev, not brand colours;
# scene code multiplies/replaces them per prop.
FAMILIES = {fam.name: fam for fam in (
    MaterialFamily(
        "felt", (0.62, 0.30, 0.24), roughness=0.96, sheen=0.85,
        sheen_color=(1.0, 0.82, 0.72), subsurface=0.18,
        subsurface_color=(0.95, 0.55, 0.42), subsurface_radius=0.006,
        bump_scale=0.006, bump_strength=0.55, displacement_scale=0.03,
        displacement_strength=0.0015, micro_scale=0.0012,
        micro_roughness_variation=0.22, diffuse_wrap=0.45,
        fresnel_strength=0.35, translucency=0.18,
        specular_intensity=0.22,
        notes="matte fibre, strong sheen rim, soft terminator"),
    MaterialFamily(
        "clay", (0.72, 0.52, 0.40), roughness=0.62, subsurface=0.32,
        subsurface_color=(0.98, 0.62, 0.48), subsurface_radius=0.012,
        bump_scale=0.010, bump_strength=0.42, displacement_scale=0.04,
        displacement_strength=0.0025, micro_scale=0.0018,
        micro_roughness_variation=0.18, diffuse_wrap=0.38,
        fresnel_strength=0.42, translucency=0.10,
        specular_intensity=0.38,
        notes="plasticine: fingerprint bump, waxy subsurface"),
    MaterialFamily(
        "yarn", (0.78, 0.58, 0.30), roughness=0.94, sheen=0.95,
        sheen_color=(1.0, 0.90, 0.74), subsurface=0.12,
        subsurface_radius=0.005, bump_scale=0.004, bump_strength=0.80,
        displacement_scale=0.012, displacement_strength=0.002,
        micro_scale=0.0009, micro_roughness_variation=0.26,
        diffuse_wrap=0.50, fresnel_strength=0.30, translucency=0.22,
        specular_intensity=0.18, anisotropy=0.55,
        notes="twisted fibre ridges, directional sheen"),
    MaterialFamily(
        "wood", (0.48, 0.32, 0.18), roughness=0.72,
        bump_scale=0.030, bump_strength=0.50, displacement_scale=0.08,
        displacement_strength=0.003, micro_scale=0.0025,
        micro_roughness_variation=0.20, diffuse_wrap=0.22,
        fresnel_strength=0.45, specular_intensity=0.42,
        anisotropy=0.35,
        notes="grain bump along length, satin worn edges"),
    MaterialFamily(
        "moss", (0.24, 0.46, 0.20), roughness=0.98, sheen=0.55,
        sheen_color=(0.72, 0.95, 0.55), subsurface=0.28,
        subsurface_color=(0.55, 0.90, 0.40), subsurface_radius=0.008,
        bump_scale=0.008, bump_strength=0.90, displacement_scale=0.025,
        displacement_strength=0.006, micro_scale=0.0015,
        micro_roughness_variation=0.30, diffuse_wrap=0.55,
        fresnel_strength=0.28, translucency=0.30,
        specular_intensity=0.15,
        notes="deep matte cushion, backlit green glow"),
    MaterialFamily(
        "stone", (0.46, 0.47, 0.50), roughness=0.88,
        bump_scale=0.040, bump_strength=0.75, displacement_scale=0.10,
        displacement_strength=0.010, micro_scale=0.003,
        micro_roughness_variation=0.24, glint=0.12, diffuse_wrap=0.18,
        fresnel_strength=0.48, specular_intensity=0.40,
        notes="rough mineral, faint crystal glint"),
    MaterialFamily(
        "water", (0.10, 0.32, 0.44), roughness=0.06, ior=1.33,
        transmission=0.92, clearcoat=0.6, clearcoat_roughness=0.08,
        bump_scale=0.060, bump_strength=0.35, displacement_scale=0.15,
        displacement_strength=0.004, micro_scale=0.004,
        micro_roughness_variation=0.06, glint=0.55, diffuse_wrap=0.05,
        fresnel_strength=0.95, translucency=0.45,
        specular_intensity=1.0,
        notes="near-mirror surface, Fresnel does the work"),
    MaterialFamily(
        "glass", (0.92, 0.96, 0.98), roughness=0.05, ior=1.50,
        transmission=1.0, clearcoat=0.4, clearcoat_roughness=0.05,
        bump_scale=0.020, bump_strength=0.06, displacement_scale=0.05,
        displacement_strength=0.0, micro_scale=0.002,
        micro_roughness_variation=0.03, glint=0.35, diffuse_wrap=0.02,
        fresnel_strength=0.92, translucency=0.60,
        specular_intensity=1.0,
        notes="lantern panes, jars; keep bump near zero"),
    MaterialFamily(
        "metal", (0.72, 0.58, 0.34), roughness=0.32, metallic=1.0,
        bump_scale=0.012, bump_strength=0.25, displacement_scale=0.04,
        displacement_strength=0.0008, micro_scale=0.0015,
        micro_roughness_variation=0.16, glint=0.30, diffuse_wrap=0.0,
        fresnel_strength=1.0, specular_intensity=1.0, anisotropy=0.45,
        notes="brass/iron: tinted reflection, brushed micro"),
    MaterialFamily(
        "skin", (0.92, 0.68, 0.54), roughness=0.48, subsurface=0.55,
        subsurface_color=(0.98, 0.45, 0.34), subsurface_radius=0.014,
        sheen=0.18, sheen_color=(1.0, 0.85, 0.78),
        bump_scale=0.004, bump_strength=0.22, displacement_scale=0.03,
        displacement_strength=0.0006, micro_scale=0.0008,
        micro_roughness_variation=0.14, diffuse_wrap=0.42,
        fresnel_strength=0.55, translucency=0.16,
        specular_intensity=0.55,
        notes="clay-character skin: red subsurface, satin spec"),
    MaterialFamily(
        "fabric", (0.34, 0.42, 0.62), roughness=0.90, sheen=0.70,
        sheen_color=(0.85, 0.90, 1.0), subsurface=0.08,
        subsurface_radius=0.004, bump_scale=0.005, bump_strength=0.65,
        displacement_scale=0.03, displacement_strength=0.0018,
        micro_scale=0.001, micro_roughness_variation=0.20,
        diffuse_wrap=0.40, fresnel_strength=0.34, translucency=0.14,
        specular_intensity=0.24, anisotropy=0.30,
        notes="woven cloth: weave bump, soft sheen"),
    MaterialFamily(
        "fur", (0.55, 0.38, 0.24), roughness=0.95, sheen=1.0,
        sheen_color=(1.0, 0.88, 0.70), subsurface=0.10,
        subsurface_radius=0.005, bump_scale=0.006, bump_strength=0.85,
        displacement_scale=0.02, displacement_strength=0.004,
        micro_scale=0.0007, micro_roughness_variation=0.28,
        diffuse_wrap=0.52, fresnel_strength=0.38, translucency=0.26,
        specular_intensity=0.30, anisotropy=0.75,
        notes="strand direction matters; halo rim from sheen"),
    MaterialFamily(
        "snow", (0.94, 0.96, 1.0), roughness=0.55, subsurface=0.45,
        subsurface_color=(0.75, 0.85, 1.0), subsurface_radius=0.020,
        bump_scale=0.015, bump_strength=0.40, displacement_scale=0.06,
        displacement_strength=0.005, micro_scale=0.0012,
        micro_roughness_variation=0.20, glint=0.85, diffuse_wrap=0.48,
        fresnel_strength=0.60, translucency=0.32,
        specular_intensity=0.65,
        notes="blue subsurface, crystal sparkle glints"),
    MaterialFamily(
        "wet", (0.30, 0.33, 0.38), roughness=0.18, clearcoat=0.85,
        clearcoat_roughness=0.12, bump_scale=0.025, bump_strength=0.35,
        displacement_scale=0.06, displacement_strength=0.002,
        micro_scale=0.002, micro_roughness_variation=0.10, glint=0.45,
        diffuse_wrap=0.12, fresnel_strength=0.90,
        specular_intensity=0.90,
        notes="generic rain-wet surface; prefer wet_variant() on a "
              "real family when the dry material is known"),
)}

FAMILY_NAMES = tuple(FAMILIES.keys())


def get_family(name):
    if name not in FAMILIES:
        raise KeyError(f"unknown material family {name!r}; "
                       f"{list(FAMILY_NAMES)}")
    return FAMILIES[name]


def blend_families(a, b, f, name=None):
    """Interpolate two families (muddy moss-stone, damp felt...).

    Numeric fields lerp, colours lerp, notes follow the nearer side.
    Accepts names or MaterialFamily objects.
    """
    if isinstance(a, str):
        a = get_family(a)
    if isinstance(b, str):
        b = get_family(b)
    f = _clamp01(f)
    if f == 0.0 and name is None:
        return a
    if f == 1.0 and name is None:
        return b
    numeric = (
        "roughness", "metallic", "ior", "transmission", "clearcoat",
        "clearcoat_roughness", "subsurface", "subsurface_radius",
        "sheen", "bump_scale", "bump_strength", "displacement_scale",
        "displacement_strength", "micro_scale",
        "micro_roughness_variation", "glint", "diffuse_wrap",
        "fresnel_strength", "translucency", "specular_intensity",
        "anisotropy")
    values = {key: _lerp(getattr(a, key), getattr(b, key), f)
              for key in numeric}
    return MaterialFamily(
        name=name or f"{a.name}_{b.name}_blend",
        base_color=_lerp3(a.base_color, b.base_color, f),
        subsurface_color=_lerp3(a.subsurface_color,
                                b.subsurface_color, f),
        sheen_color=_lerp3(a.sheen_color, b.sheen_color, f),
        notes=a.notes if f < 0.5 else b.notes,
        **values)


def wet_variant(family, wetness=1.0):
    """Rain-soaked version of a family.

    Wetness 0 returns the family unchanged; 1 is fully soaked:
    albedo darkens (~45%), roughness collapses toward a water film,
    clearcoat rises, bump/displacement calm (water fills the grain),
    glint and Fresnel strengthen.  Transmission/metallic are physical
    identity and do not change.
    """
    if isinstance(family, str):
        family = get_family(family)
    w = _clamp01(wetness)
    if w == 0.0:
        return family
    darkened = tuple(c * (1.0 - 0.45 * w) for c in family.base_color)
    return replace(
        family,
        name=f"{family.name}_wet" if w > 0.5 else family.name,
        base_color=darkened,
        roughness=_lerp(family.roughness,
                        min(family.roughness, 0.14), w),
        clearcoat=_lerp(family.clearcoat, 0.9, w),
        clearcoat_roughness=_lerp(family.clearcoat_roughness, 0.10, w),
        bump_strength=family.bump_strength * (1.0 - 0.45 * w),
        displacement_strength=family.displacement_strength
        * (1.0 - 0.35 * w),
        micro_roughness_variation=family.micro_roughness_variation
        * (1.0 - 0.5 * w),
        glint=_clamp01(_lerp(family.glint, 0.6, w)),
        fresnel_strength=_clamp01(_lerp(family.fresnel_strength,
                                        0.92, w)),
        specular_intensity=_clamp01(_lerp(family.specular_intensity,
                                          0.92, w)),
        diffuse_wrap=family.diffuse_wrap * (1.0 - 0.5 * w),
        notes=(family.notes + "; rain-wet").strip("; "))


def principled_bsdf_params(family):
    """Map a family to Blender Principled BSDF input names (pure data).

    A scene builder assigns these to node inputs; bump/displacement/
    micro fields are returned under their own keys for the texture
    nodes that feed Normal/Displacement.
    """
    if isinstance(family, str):
        family = get_family(family)
    return {
        "Base Color": (*family.base_color, 1.0),
        "Roughness": family.roughness,
        "Metallic": family.metallic,
        "IOR": family.ior,
        "Transmission Weight": family.transmission,
        "Coat Weight": family.clearcoat,
        "Coat Roughness": family.clearcoat_roughness,
        "Subsurface Weight": family.subsurface,
        "Subsurface Radius": tuple(
            family.subsurface_radius * c
            for c in family.subsurface_color),
        "Sheen Weight": family.sheen,
        "Sheen Color": (*family.sheen_color, 1.0),
        "Specular IOR Level": family.specular_intensity,
        "Anisotropic": family.anisotropy,
        # texture-node side, not Principled inputs:
        "_bump_scale": family.bump_scale,
        "_bump_strength": family.bump_strength,
        "_displacement_scale": family.displacement_scale,
        "_displacement_strength": family.displacement_strength,
        "_micro_scale": family.micro_scale,
        "_micro_roughness_variation":
            family.micro_roughness_variation,
        "_glint": family.glint,
    }


def evaluate_light_response(family, n_dot_l, n_dot_v=1.0,
                            backlit=0.0):
    """Analytic preview of how a family answers one light.

    n_dot_l: cosine between surface normal and light direction
    (-1..1).  n_dot_v: normal/view cosine (1 head-on, 0 grazing).
    backlit: 0..1 how directly the light sits behind the surface.
    Returns diffuse (wrap-softened), specular (Fresnel-weighted,
    roughness-shaped), translucency glow and their total.  This is a
    look-dev estimate, not a renderer.
    """
    if isinstance(family, str):
        family = get_family(family)
    ndl = max(-1.0, min(1.0, n_dot_l))
    ndv = _clamp01(n_dot_v)
    wrap = family.diffuse_wrap
    diffuse = _clamp01((ndl + wrap) / (1.0 + wrap)) \
        * (1.0 - family.metallic) * (1.0 - family.transmission)
    # Schlick Fresnel with F0 from IOR, scaled by family intent
    f0 = ((family.ior - 1.0) / (family.ior + 1.0)) ** 2
    fresnel = f0 + (1.0 - f0) * (1.0 - ndv) ** 5
    fresnel = _lerp(f0, fresnel, family.fresnel_strength)
    if family.metallic > 0.0:
        fresnel = _lerp(fresnel, 1.0, family.metallic)
    spec_power = 2.0 + 220.0 * (1.0 - family.roughness) ** 2
    specular = (family.specular_intensity * fresnel
                * _clamp01(ndl) ** 0.5
                * math.exp(-(1.0 - _clamp01(ndl)) * spec_power / 40.0))
    glow = family.translucency * _clamp01(backlit) \
        * (0.35 + 0.65 * family.subsurface)
    sheen_rim = family.sheen * (1.0 - ndv) ** 3 * _clamp01(ndl + 0.3)
    return {
        "diffuse": diffuse,
        "specular": specular,
        "fresnel": fresnel,
        "translucency": glow,
        "sheen_rim": sheen_rim,
        "total": diffuse + specular + glow + sheen_rim,
    }


def family_errors(family):
    """Cross-field sanity problems ([] means plausible).

    Catches combinations the per-field ranges cannot: e.g. a fully
    transmissive surface with heavy displacement, or metal with
    subsurface (metals do not scatter under the surface).
    """
    if isinstance(family, str):
        family = get_family(family)
    errors = []
    if family.transmission > 0.5 and family.displacement_strength > 0.01:
        errors.append("transmissive family with heavy displacement")
    if family.metallic > 0.5 and family.subsurface > 0.1:
        errors.append("metallic family with subsurface scattering")
    if family.metallic > 0.5 and family.transmission > 0.1:
        errors.append("metallic family with transmission")
    if family.roughness < 0.1 and family.bump_strength > 0.6:
        errors.append("mirror-smooth family with strong bump")
    if family.micro_scale >= family.bump_scale:
        errors.append("micro grain must be finer than bump features")
    if family.bump_scale >= family.displacement_scale:
        errors.append("bump features must be finer than displacement")
    return errors


__all__ = [
    "MaterialFamily", "FAMILIES", "FAMILY_NAMES", "get_family",
    "blend_families", "wet_variant", "principled_bsdf_params",
    "evaluate_light_response", "family_errors",
]
