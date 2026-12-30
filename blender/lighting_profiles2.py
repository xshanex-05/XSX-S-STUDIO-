"""XSX Lighting Profiles 2 -- extended mood library (pure data, no bpy).

Extends lighting_presets.py instead of replacing it.  Every profile here
carries the full lighting_presets schema (sky / sun / key-rim-fill-bounce
rig / fog / exposure / practical / stars / godray / cloud /
horizon_glow), so lighting_system.py and LP.lerp_preset() consume these
unchanged, plus a second layer of mood fields:

  mood               human label for the look
  saturation/contrast/vignette/bloom   grade intent, 0..~1.3
  aurora/rain/wetness                  0..1 effect + surface state
  shadow_softness    0 hard-edged .. 1 fully diffused
  particle_kind/density                dust|fireflies|embers|snow|
                                       rain|petals|none, 0..1 density
  color_temp_k       approximate key-light temperature (intent only)

Naming: the brief listed 13 names for "14 profiles" and one of them,
"storm", already exists in lighting_presets.PRESETS.  Rather than
re-author (duplicate) it, PROFILES["storm"] is that preset extended
with the mood fields above, and the 14th profile is "aurora_night"
(the aurora timeline below needs a home look).  merged_profiles()
namespaces the extended storm as "storm_v2" so merging never silently
overwrites the original.

Animated timelines are pure functions of time: dawn -> night, a
lantern cascade (staggered ignition), fire flicker, lightning strikes
and aurora bands.  Everything is deterministic for a given seed, so a
held stop-motion frame re-renders identically.  Nothing imports bpy at
module level; apply_profile() imports it lazily and only ever creates
or updates its own XSX2_* lights -- it deletes nothing.
"""
from __future__ import annotations

import copy
import math

try:  # blender/ on sys.path (the lighting_system convention)
    import lighting_presets as LP
except ImportError:  # imported as blender.lighting_profiles2 from repo root
    from blender import lighting_presets as LP

clamp01 = LP.clamp01
smooth = LP.smooth
lerp = LP.lerp
lerp3 = LP.lerp3

# ------------------------------------------------------------------ schema
BASE_KEYS = frozenset({
    "sky", "sky_strength", "sun_color", "sun_strength", "sun_dir",
    "key", "rim", "fill", "bounce", "fog_color", "fog_density",
    "exposure", "practical", "stars", "godray", "cloud",
    "horizon_glow",
})
MOOD_KEYS = frozenset({
    "mood", "saturation", "contrast", "vignette", "bloom", "aurora",
    "rain", "wetness", "shadow_softness", "particle_kind",
    "particle_density", "color_temp_k",
})
PROFILE_KEYS = BASE_KEYS | MOOD_KEYS
PARTICLE_KINDS = ("none", "dust", "fireflies", "embers", "snow",
                  "rain", "petals")

_MOOD_DEFAULTS = {
    "mood": "", "saturation": 1.0, "contrast": 1.0, "vignette": 0.25,
    "bloom": 0.3, "aurora": 0.0, "rain": 0.0, "wetness": 0.0,
    "shadow_softness": 0.5, "particle_kind": "dust",
    "particle_density": 0.3, "color_temp_k": 5600.0,
}


def _norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


def _light(spec):
    color, energy, pos = spec
    return {"color": tuple(color), "energy": float(energy),
            "pos": tuple(pos)}


def _profile(sky, sky_strength, sun_color, sun_strength, sun_dir,
             key, rim, fill, bounce, fog_color, fog_density, exposure,
             practical, stars, godray, cloud, horizon_glow, **mood):
    p = {
        "sky": [tuple(c) for c in sky],
        "sky_strength": float(sky_strength),
        "sun_color": tuple(sun_color),
        "sun_strength": float(sun_strength),
        "sun_dir": _norm(sun_dir),
        "key": _light(key), "rim": _light(rim),
        "fill": _light(fill), "bounce": _light(bounce),
        "fog_color": tuple(fog_color),
        "fog_density": float(fog_density),
        "exposure": float(exposure), "practical": float(practical),
        "stars": float(stars), "godray": float(godray),
        "cloud": tuple(cloud), "horizon_glow": tuple(horizon_glow),
    }
    p.update(_MOOD_DEFAULTS)
    unknown = set(mood) - MOOD_KEYS
    if unknown:
        raise ValueError(f"unknown mood fields: {sorted(unknown)}")
    p.update(mood)
    return p


def _extend(base, **mood):
    """Copy a lighting_presets preset and add the mood layer."""
    p = copy.deepcopy(base)
    p.update(_MOOD_DEFAULTS)
    unknown = set(mood) - MOOD_KEYS
    if unknown:
        raise ValueError(f"unknown mood fields: {sorted(unknown)}")
    p.update(mood)
    return p


# Rig convention matches lighting_presets: subject near origin, camera
# at -Y looking +Y, key camera-left, rim behind, fill camera-right,
# bounce low in front.  Energies are for the ~3 m miniature scale.
PROFILES = {
    "soft_morning": _profile(
        [(0.98, 0.82, 0.62), (0.92, 0.80, 0.70), (0.58, 0.72, 0.92),
         (0.30, 0.52, 0.88)],
        0.62, (1.0, 0.86, 0.66), 2.2, (0.62, 1.0, 0.34),
        ((1.0, 0.86, 0.68), 230, (-3.4, -3.8, 2.8)),
        ((1.0, 0.80, 0.56), 300, (2.6, 4.2, 3.0)),
        ((0.68, 0.78, 0.96), 70, (3.4, -3.6, 2.0)),
        ((1.0, 0.88, 0.72), 34, (0.0, -2.6, 0.25)),
        (0.94, 0.84, 0.72), 0.010, 0.05, 0.30, 0.0, 0.45,
        (1.0, 0.94, 0.88), (1.0, 0.82, 0.58),
        mood="gentle first light, everything forgiven",
        saturation=0.96, contrast=0.92, vignette=0.18, bloom=0.35,
        shadow_softness=0.78, particle_kind="dust",
        particle_density=0.45, color_temp_k=4300.0),
    "blue_hour": _profile(
        [(0.98, 0.52, 0.30), (0.55, 0.42, 0.62), (0.16, 0.28, 0.62),
         (0.04, 0.10, 0.34)],
        0.44, (1.0, 0.50, 0.30), 1.6, (-0.70, 1.0, 0.05),
        ((0.72, 0.78, 1.0), 150, (-3.4, -3.8, 3.0)),
        ((1.0, 0.52, 0.30), 380, (-2.8, 4.2, 2.0)),
        ((0.45, 0.58, 0.90), 58, (3.4, -3.6, 1.9)),
        ((0.95, 0.62, 0.45), 20, (0.0, -2.6, 0.25)),
        (0.42, 0.46, 0.68), 0.012, 0.06, 1.05, 0.45, 0.30,
        (0.62, 0.58, 0.78), (1.0, 0.50, 0.28),
        mood="sun gone, sky still glowing, windows waking",
        saturation=1.08, contrast=1.02, vignette=0.32, bloom=0.45,
        shadow_softness=0.66, particle_kind="fireflies",
        particle_density=0.35, color_temp_k=6800.0),
    "moonlight": _profile(
        [(0.10, 0.20, 0.30), (0.05, 0.13, 0.26), (0.02, 0.07, 0.18),
         (0.005, 0.03, 0.10)],
        0.40, (0.90, 0.94, 1.0), 1.9, (0.42, 1.0, 0.78),
        ((0.62, 0.76, 1.0), 190, (-3.4, -4.0, 4.4)),
        ((0.78, 0.88, 1.0), 340, (2.4, 4.5, 4.6)),
        ((0.40, 0.55, 0.82), 44, (3.4, -3.6, 1.9)),
        ((0.55, 0.68, 0.92), 18, (0.0, -2.6, 0.25)),
        (0.20, 0.34, 0.48), 0.011, 0.10, 0.85, 1.0, 0.22,
        (0.46, 0.58, 0.76), (0.42, 0.64, 0.82),
        mood="silver-blue night, one clear moon",
        saturation=0.88, contrast=1.06, vignette=0.38, bloom=0.40,
        shadow_softness=0.42, particle_kind="fireflies",
        particle_density=0.30, color_temp_k=7600.0),
    "candle": _profile(
        [(0.16, 0.09, 0.05), (0.12, 0.07, 0.05), (0.07, 0.05, 0.05),
         (0.03, 0.02, 0.03)],
        0.16, (1.0, 0.62, 0.30), 0.5, (-0.55, 0.45, 0.35),
        ((1.0, 0.66, 0.34), 120, (-1.8, -2.4, 1.7)),
        ((1.0, 0.55, 0.26), 90, (2.0, 3.0, 2.2)),
        ((0.85, 0.55, 0.38), 16, (3.0, -3.2, 1.6)),
        ((1.0, 0.70, 0.42), 26, (0.0, -2.0, 0.35)),
        (0.30, 0.18, 0.10), 0.006, 0.08, 1.60, 0.0, 0.10,
        (0.45, 0.32, 0.24), (1.0, 0.60, 0.28),
        mood="one flame, faces half in shadow",
        saturation=1.05, contrast=1.14, vignette=0.55, bloom=0.55,
        shadow_softness=0.55, particle_kind="dust",
        particle_density=0.25, color_temp_k=1900.0),
    "lantern_village": _profile(
        [(0.24, 0.20, 0.34), (0.12, 0.16, 0.36), (0.05, 0.10, 0.28),
         (0.02, 0.04, 0.16)],
        0.36, (0.85, 0.88, 1.0), 0.7, (0.55, 1.0, 0.55),
        ((1.0, 0.74, 0.44), 210, (-3.2, -4.0, 3.2)),
        ((0.55, 0.72, 1.0), 300, (2.5, 4.4, 3.8)),
        ((1.0, 0.66, 0.38), 62, (3.5, -3.6, 1.9)),
        ((1.0, 0.76, 0.50), 30, (0.0, -2.6, 0.25)),
        (0.30, 0.36, 0.52), 0.016, 0.10, 1.90, 0.85, 0.12,
        (0.44, 0.50, 0.68), (0.95, 0.62, 0.34),
        mood="paper lanterns against a deep blue village night",
        saturation=1.12, contrast=1.04, vignette=0.36, bloom=0.70,
        shadow_softness=0.60, particle_kind="embers",
        particle_density=0.40, color_temp_k=2900.0),
    "foggy_forest": _profile(
        [(0.62, 0.72, 0.66), (0.50, 0.64, 0.60), (0.34, 0.50, 0.50),
         (0.20, 0.34, 0.38)],
        0.50, (0.92, 0.98, 0.88), 0.9, (-0.35, 1.0, 0.55),
        ((0.82, 0.94, 0.84), 170, (-3.4, -3.8, 3.6)),
        ((0.70, 0.92, 0.78), 240, (2.4, 4.4, 3.4)),
        ((0.55, 0.72, 0.68), 52, (3.4, -3.6, 2.0)),
        ((0.70, 0.84, 0.72), 22, (0.0, -2.6, 0.25)),
        (0.58, 0.70, 0.64), 0.052, 0.04, 0.45, 0.0, 0.50,
        (0.78, 0.86, 0.80), (0.72, 0.88, 0.72),
        mood="green mist, trees fading in layers",
        saturation=0.86, contrast=0.90, vignette=0.30, bloom=0.30,
        shadow_softness=0.90, particle_kind="dust",
        particle_density=0.55, color_temp_k=6200.0),
    "heavy_rain": _profile(
        [(0.38, 0.46, 0.54), (0.30, 0.40, 0.52), (0.18, 0.28, 0.42),
         (0.09, 0.16, 0.30)],
        0.40, (0.78, 0.86, 0.96), 0.45, (0.15, 1.0, 0.60),
        ((0.70, 0.82, 0.96), 150, (-3.4, -3.8, 4.2)),
        ((0.60, 0.78, 0.98), 280, (2.3, 4.4, 3.9)),
        ((1.0, 0.74, 0.48), 50, (3.5, -3.6, 1.9)),
        ((0.55, 0.68, 0.84), 24, (0.0, -2.6, 0.25)),
        (0.44, 0.56, 0.68), 0.040, 0.02, 1.10, 0.0, 0.04,
        (0.46, 0.56, 0.68), (0.62, 0.74, 0.88),
        mood="rain sheets, wet ground mirroring the lamps",
        saturation=0.90, contrast=1.05, vignette=0.40, bloom=0.48,
        rain=1.0, wetness=1.0, shadow_softness=0.82,
        particle_kind="rain", particle_density=1.0,
        color_temp_k=7200.0),
    # Extended, not re-authored: see module docstring.
    "storm": _extend(
        LP.PRESETS["storm"],
        mood="storm front, lightning about to break",
        saturation=0.88, contrast=1.10, vignette=0.44, bloom=0.42,
        rain=0.85, wetness=0.90, shadow_softness=0.75,
        particle_kind="rain", particle_density=0.85,
        color_temp_k=7000.0),
    "neon_night": _profile(
        [(0.10, 0.06, 0.22), (0.07, 0.05, 0.20), (0.04, 0.03, 0.14),
         (0.015, 0.01, 0.07)],
        0.34, (0.45, 0.85, 1.0), 0.8, (0.60, 1.0, 0.40),
        ((1.0, 0.36, 0.62), 200, (-3.4, -3.8, 3.1)),
        ((0.22, 0.85, 1.0), 440, (2.6, 4.2, 3.5)),
        ((0.55, 0.40, 1.0), 54, (3.4, -3.4, 2.0)),
        ((0.30, 0.70, 0.95), 22, (0.0, -2.6, 0.25)),
        (0.14, 0.12, 0.30), 0.030, 0.08, 1.70, 0.20, 0.10,
        (0.30, 0.28, 0.48), (1.0, 0.34, 0.62),
        mood="magenta and cyan signage on wet streets",
        saturation=1.28, contrast=1.12, vignette=0.42, bloom=0.85,
        wetness=0.80, shadow_softness=0.48, particle_kind="rain",
        particle_density=0.35, color_temp_k=5200.0),
    "magical": _profile(
        [(0.36, 0.24, 0.62), (0.24, 0.22, 0.58), (0.12, 0.16, 0.48),
         (0.05, 0.07, 0.30)],
        0.46, (0.95, 0.80, 1.0), 1.4, (0.35, 1.0, 0.50),
        ((0.92, 0.74, 1.0), 220, (-3.3, -3.9, 3.4)),
        ((0.42, 0.95, 0.88), 380, (2.5, 4.4, 3.9)),
        ((1.0, 0.78, 0.52), 60, (3.4, -3.6, 1.9)),
        ((0.80, 0.68, 1.0), 28, (0.0, -2.6, 0.25)),
        (0.40, 0.34, 0.68), 0.022, 0.08, 1.30, 0.90, 0.40,
        (0.66, 0.58, 0.88), (0.92, 0.58, 1.0),
        mood="violet air, teal rim, sparkles in the fog",
        saturation=1.22, contrast=1.00, vignette=0.34, bloom=0.80,
        aurora=0.35, shadow_softness=0.62,
        particle_kind="fireflies", particle_density=0.85,
        color_temp_k=4800.0),
    "silhouette": _profile(
        [(1.0, 0.58, 0.26), (0.88, 0.42, 0.34), (0.34, 0.30, 0.58),
         (0.10, 0.14, 0.40)],
        0.46, (1.0, 0.62, 0.30), 4.2, (0.0, 1.0, 0.14),
        ((1.0, 0.70, 0.46), 36, (-3.4, -3.8, 2.4)),
        ((1.0, 0.58, 0.30), 520, (0.4, 4.6, 2.2)),
        ((0.45, 0.55, 0.85), 18, (3.4, -3.6, 1.8)),
        ((0.90, 0.60, 0.44), 8, (0.0, -2.6, 0.25)),
        (0.88, 0.54, 0.40), 0.014, 0.0, 0.25, 0.15, 0.85,
        (0.90, 0.62, 0.56), (1.0, 0.56, 0.26),
        mood="subject black against a burning horizon",
        saturation=1.14, contrast=1.22, vignette=0.46, bloom=0.60,
        shadow_softness=0.30, particle_kind="dust",
        particle_density=0.30, color_temp_k=3400.0),
    "dreamlike": _profile(
        [(0.98, 0.78, 0.82), (0.86, 0.72, 0.90), (0.54, 0.62, 0.98),
         (0.30, 0.42, 0.88)],
        0.58, (1.0, 0.88, 0.86), 1.8, (-0.45, 1.0, 0.42),
        ((1.0, 0.86, 0.84), 210, (-3.4, -3.8, 3.2)),
        ((0.78, 0.86, 1.0), 300, (-2.5, 4.4, 3.6)),
        ((0.92, 0.78, 0.96), 66, (3.4, -3.6, 2.0)),
        ((1.0, 0.90, 0.86), 36, (0.0, -2.6, 0.25)),
        (0.92, 0.80, 0.90), 0.028, 0.10, 0.55, 0.35, 0.55,
        (1.0, 0.92, 0.96), (1.0, 0.76, 0.80),
        mood="pastel haze, edges never quite sharp",
        saturation=0.94, contrast=0.86, vignette=0.26, bloom=0.75,
        shadow_softness=0.95, particle_kind="petals",
        particle_density=0.60, color_temp_k=4600.0),
    "cold_winter": _profile(
        [(0.72, 0.82, 0.94), (0.58, 0.72, 0.92), (0.40, 0.58, 0.88),
         (0.24, 0.42, 0.80)],
        0.66, (1.0, 0.92, 0.80), 1.7, (-0.55, 1.0, 0.30),
        ((0.86, 0.92, 1.0), 240, (-3.5, -4.0, 3.4)),
        ((0.92, 0.96, 1.0), 320, (-2.5, 4.5, 3.8)),
        ((1.0, 0.78, 0.54), 54, (3.5, -3.7, 1.9)),
        ((0.88, 0.94, 1.0), 44, (0.0, -2.6, 0.25)),
        (0.76, 0.86, 0.98), 0.026, 0.06, 0.70, 0.05, 0.18,
        (0.92, 0.95, 1.0), (0.86, 0.92, 1.0),
        mood="pale winter day, snow bounce everywhere",
        saturation=0.84, contrast=0.96, vignette=0.24, bloom=0.38,
        shadow_softness=0.70, particle_kind="snow",
        particle_density=0.70, color_temp_k=7800.0),
    "aurora_night": _profile(
        [(0.08, 0.30, 0.30), (0.04, 0.22, 0.34), (0.02, 0.12, 0.30),
         (0.01, 0.05, 0.20)],
        0.42, (0.80, 1.0, 0.88), 0.9, (0.30, 1.0, 0.66),
        ((0.55, 0.92, 0.78), 170, (-3.4, -4.0, 4.0)),
        ((0.42, 1.0, 0.72), 360, (2.4, 4.5, 4.4)),
        ((0.55, 0.50, 0.95), 48, (3.4, -3.6, 1.9)),
        ((0.60, 0.90, 0.80), 20, (0.0, -2.6, 0.25)),
        (0.16, 0.40, 0.40), 0.014, 0.10, 0.80, 1.0, 0.15,
        (0.40, 0.62, 0.62), (0.36, 0.95, 0.66),
        mood="green ribbons over a silent snowfield",
        saturation=1.10, contrast=1.04, vignette=0.36, bloom=0.65,
        aurora=1.0, shadow_softness=0.58, particle_kind="snow",
        particle_density=0.35, color_temp_k=6400.0),
}

PROFILE_NAMES = tuple(PROFILES.keys())


def get_profile(name):
    """Profile by name: profiles2 first, then lighting_presets (with
    mood defaults filled in).  Returns a deep copy; callers may mutate.
    """
    if name in PROFILES:
        return copy.deepcopy(PROFILES[name])
    if name in LP.PRESETS:
        return _extend(LP.PRESETS[name], mood=name.replace("_", " "))
    raise KeyError(
        f"unknown lighting profile {name!r}; "
        f"profiles2={list(PROFILE_NAMES)} presets={list(LP.PRESET_NAMES)}")


def merged_profiles():
    """All looks in one dict.  The extended storm is namespaced
    "storm_v2" so the original lighting_presets storm is not lost."""
    merged = {name: get_profile(name) for name in LP.PRESET_NAMES}
    for name in PROFILE_NAMES:
        merged["storm_v2" if name == "storm" else name] = \
            get_profile(name)
    return merged


def profile_errors(p):
    """Schema/range problems in a profile dict ([] means valid)."""
    errors = []
    if set(p.keys()) != PROFILE_KEYS:
        errors.append(
            f"keys {sorted(set(p.keys()) ^ PROFILE_KEYS)} differ")
        return errors
    if len(p["sky"]) != 4 or any(len(c) != 3 for c in p["sky"]):
        errors.append("sky must be 4 RGB stops")
    for role in ("key", "rim", "fill", "bounce"):
        light = p[role]
        if set(light.keys()) != {"color", "energy", "pos"}:
            errors.append(f"{role} light keys wrong")
        elif light["energy"] <= 0:
            errors.append(f"{role} energy must be > 0")
    if abs(math.sqrt(sum(c * c for c in p["sun_dir"])) - 1.0) > 1e-5:
        errors.append("sun_dir must be a unit vector")
    for key in ("stars", "godray", "aurora", "rain", "wetness",
                "shadow_softness", "particle_density"):
        if not 0.0 <= p[key] <= 1.0:
            errors.append(f"{key}={p[key]} outside 0..1")
    if p["fog_density"] <= 0:
        errors.append("fog_density must be > 0")
    if p["particle_kind"] not in PARTICLE_KINDS:
        errors.append(f"particle_kind {p['particle_kind']!r} unknown")
    if not 1000.0 <= p["color_temp_k"] <= 12000.0:
        errors.append("color_temp_k outside 1000..12000")
    return errors


def validate_profile(p):
    errors = profile_errors(p)
    if errors:
        raise ValueError("invalid lighting profile: " + "; ".join(errors))
    return p


# ------------------------------------------------------------ interpolation
def _lerp_value(a, b, f):
    if isinstance(a, bool) or isinstance(b, bool):
        return a if f < 0.5 else b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return lerp(float(a), float(b), f)
    if isinstance(a, dict) and isinstance(b, dict):
        return {k: _lerp_value(a[k], b[k], f) for k in a}
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        out = [_lerp_value(x, y, f) for x, y in zip(a, b)]
        return tuple(out) if isinstance(a, tuple) else out
    return a if f < 0.5 else b  # strings / kinds step at the midpoint


def lerp_profile(a, b, f):
    """Interpolate two full profiles (base + mood fields).

    f is clamped; endpoints reproduce a/b exactly (sun_dir is
    renormalised, which is a no-op for valid profiles).  String fields
    (mood, particle_kind) step at f=0.5.
    """
    f = clamp01(f)
    if f == 0.0:
        return copy.deepcopy(a)
    if f == 1.0:
        return copy.deepcopy(b)
    out = {k: _lerp_value(a[k], b[k], f) for k in a}
    out["sun_dir"] = _norm(out["sun_dir"])
    return out


def profile_at(timeline, t):
    """Interpolated profile at time t for [(t_seconds, name), ...].

    Names may come from either library; ends hold; segment easing is
    smoothstep, matching lighting_presets.preset_at.
    """
    if not timeline:
        raise ValueError("timeline must not be empty")
    stops = sorted(timeline)
    if t <= stops[0][0]:
        return get_profile(stops[0][1])
    for (ta, na), (tb, nb) in zip(stops, stops[1:]):
        if ta <= t <= tb:
            f = smooth((t - ta) / max(1e-6, tb - ta))
            return lerp_profile(get_profile(na), get_profile(nb), f)
    return get_profile(stops[-1][1])


# ---------------------------------------------------------------- timelines
def dawn_to_night_timeline(duration=60.0):
    """One full day arc: dawn (presets) -> soft morning -> midday ->
    golden -> dusk -> blue hour -> lantern village -> moonlight."""
    if duration <= 0:
        raise ValueError("duration must be > 0")
    stops = [(0.00, "dawn"), (0.12, "soft_morning"), (0.32, "midday"),
             (0.52, "golden"), (0.68, "dusk"), (0.80, "blue_hour"),
             (0.90, "lantern_village"), (1.00, "moonlight")]
    return [(frac * duration, name) for frac, name in stops]


TIMELINES = {
    "dawn_to_night": dawn_to_night_timeline(60.0),
    "lantern_festival": [(0.0, "blue_hour"), (4.0, "lantern_village"),
                         (10.0, "lantern_village"), (14.0, "moonlight")],
    "storm_front": [(0.0, "foggy_forest"), (5.0, "heavy_rain"),
                    (9.0, "storm"), (14.0, "blue_hour")],
    "winter_night": [(0.0, "cold_winter"), (6.0, "blue_hour"),
                     (11.0, "aurora_night"), (16.0, "moonlight")],
    "candle_to_dream": [(0.0, "candle"), (6.0, "magical"),
                        (12.0, "dreamlike")],
}


# ------------------------------------------------------------- animated fx
def _hash01(seed, index):
    """Deterministic 0..1 hash (splitmix64); stable across runs."""
    x = (int(seed) * 0x9E3779B97F4A7C15 + int(index) * 0xBF58476D1CE4E5B9
         + 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    x ^= x >> 31
    return x / 18446744073709551616.0


def fire_flicker(t, seed=0):
    """Flame intensity multiplier at time t, roughly 0.68..1.22.

    Layered incommensurate sines + a slow breathing dip; deterministic
    in (t, seed) so held frames match between renders.
    """
    phase = _hash01(seed, 7919) * math.tau
    v = (1.0
         + 0.10 * math.sin(11.3 * t + phase)
         + 0.07 * math.sin(23.7 * t + 1.7 * phase)
         + 0.05 * math.sin(5.1 * t + 0.6 * phase)
         - 0.10 * max(0.0, math.sin(1.9 * t + phase)) ** 3)
    return max(0.62, min(1.25, v))


def lantern_cascade(t, count=12, start=0.0, stagger=0.35, ramp=0.8,
                    seed=0):
    """Per-lantern intensity list: lanterns ignite one after another.

    Lantern i starts at start + i*stagger, ramps in with smoothstep
    over `ramp` seconds, then breathes with its own fire flicker.
    Before ignition a lantern is exactly 0.
    """
    if count < 0:
        raise ValueError("count must be >= 0")
    if stagger < 0 or ramp <= 0:
        raise ValueError("stagger must be >= 0 and ramp > 0")
    out = []
    for i in range(count):
        ignite = smooth((t - start - i * stagger) / ramp)
        glow = 0.90 + 0.10 * fire_flicker(t, seed=seed + i * 131)
        out.append(ignite * glow)
    return out


def lightning_schedule(duration, seed=0, mean_interval=4.5):
    """Deterministic strike times within [0, duration)."""
    if duration <= 0 or mean_interval <= 0:
        raise ValueError("duration and mean_interval must be > 0")
    times, t, i = [], _hash01(seed, 104729) * mean_interval, 0
    while t < duration:
        times.append(t)
        # exponential-ish gaps, floored so strikes never machine-gun
        gap = 0.8 + mean_interval * (-math.log(1.0 - 0.92
                                               * _hash01(seed, i)))
        t += gap
        i += 1
    return times


def lightning_intensity(t, strike_times=None, seed=0):
    """Flash envelope 0..~1.15 at time t (triple-pulse decay).

    Pass explicit strike_times for authored strikes; otherwise the
    seeded schedule is used.
    """
    if strike_times is None:
        strike_times = lightning_schedule(max(t + 1.0, 1.0), seed=seed)
    total = 0.0
    for strike in strike_times:
        dt = t - strike
        if 0.0 <= dt <= 0.65:
            total += (math.exp(-dt / 0.045)
                      + 0.65 * math.exp(-max(0.0, dt - 0.09) / 0.05)
                      * (1.0 if dt >= 0.09 else 0.0)
                      + 0.35 * math.exp(-max(0.0, dt - 0.22) / 0.08)
                      * (1.0 if dt >= 0.22 else 0.0))
    return min(1.15, total)


_AURORA_COLORS = ((0.30, 1.0, 0.55), (0.25, 0.85, 0.90),
                  (0.62, 0.42, 1.0))


def aurora_state(t, intensity=1.0, seed=0):
    """Aurora ribbons at time t: overall intensity + 3 animated bands.

    Each band: colour, phase/offset (radians / sky fraction),
    amplitude and width.  Intensity breathes slowly and is scaled by
    the caller's `intensity` (usually the profile's aurora field).
    """
    breathe = 0.72 + 0.28 * math.sin(0.23 * t + _hash01(seed, 31)
                                     * math.tau)
    bands = []
    for i, color in enumerate(_AURORA_COLORS):
        phase = 0.16 * (i + 1) * t + i * 2.1 + _hash01(seed, i) * 3.0
        bands.append({
            "color": color,
            "phase": phase % math.tau,
            "offset": 0.55 + 0.13 * i + 0.05 * math.sin(phase),
            "amplitude": (0.20 - 0.045 * i)
                         * (0.8 + 0.2 * math.sin(0.31 * t + i)),
            "width": 0.10 + 0.03 * i,
        })
    return {"intensity": clamp01(intensity) * breathe, "bands": bands}


def animated_state(t, timeline=None, seed=0, lantern_count=12,
                   effects=("lantern", "fire", "lightning", "aurora")):
    """Profile at time t with animated effects folded in.

    Returns {"t", "profile", "effects"} where effects reports the raw
    lantern list, fire/lightning/aurora values used.  Lantern cascade
    scales `practical`, fire flicker modulates it further, lightning
    lifts exposure and the key/rim energies and brightens fog, aurora
    raises the profile's aurora field in proportion to darkness
    (stars).  The base profile dicts are never mutated.
    """
    if timeline is None:
        timeline = TIMELINES["dawn_to_night"]
    profile = profile_at(timeline, t)
    fx = {"lanterns": [], "fire": 1.0, "lightning": 0.0,
          "aurora": {"intensity": 0.0, "bands": []}}
    if "lantern" in effects:
        fx["lanterns"] = lantern_cascade(t, count=lantern_count,
                                         seed=seed)
        if fx["lanterns"]:
            mean = sum(fx["lanterns"]) / len(fx["lanterns"])
            profile["practical"] *= 0.35 + 0.65 * mean
    if "fire" in effects:
        fx["fire"] = fire_flicker(t, seed=seed)
        profile["practical"] *= fx["fire"]
    if "lightning" in effects and profile["rain"] > 0.25:
        fx["lightning"] = lightning_intensity(t, seed=seed)
        flash = fx["lightning"]
        if flash > 0.0:
            profile["exposure"] += 0.85 * flash
            for role in ("key", "rim"):
                profile[role]["energy"] *= 1.0 + 1.6 * flash
            profile["fog_color"] = lerp3(
                profile["fog_color"], (0.85, 0.90, 1.0),
                clamp01(0.7 * flash))
    if "aurora" in effects:
        fx["aurora"] = aurora_state(
            t, intensity=max(profile["aurora"], profile["stars"]),
            seed=seed)
        profile["aurora"] = max(
            profile["aurora"],
            fx["aurora"]["intensity"] * profile["stars"])
    return {"t": float(t), "profile": profile, "effects": fx}


# --------------------------------------------------------------- bpy apply
def apply_profile(profile, scene=None, bpy_module=None, prefix="XSX2"):
    """Apply a profile to a Blender scene (bpy imported lazily).

    Non-destructive: creates or updates only f"{prefix}_{role}" area
    lights, the world background colour/strength and view exposure.
    Deletes nothing, touches no other objects.  Returns a summary dict
    of what was set.  `bpy_module` is injectable for tests.
    """
    validate_profile(profile)
    if bpy_module is None:
        try:
            import bpy as bpy_module
        except ImportError as exc:
            raise ImportError(
                "apply_profile needs Blender's bpy; the profile data "
                "itself is pure Python") from exc
    bpy = bpy_module
    if scene is None:
        scene = bpy.context.scene
    applied = {"lights": {}, "exposure": None, "world": None}

    view = getattr(scene, "view_settings", None)
    if view is not None and hasattr(view, "exposure"):
        view.exposure = profile["exposure"]
        applied["exposure"] = profile["exposure"]

    world = getattr(scene, "world", None)
    if world is not None:
        # sky[1] is the mid-sky stop: the closest single colour to how
        # the gradient reads overall.
        if hasattr(world, "color"):
            world.color = profile["sky"][1]
        node_tree = getattr(world, "node_tree", None)
        if node_tree is not None:
            for node in node_tree.nodes:
                if getattr(node, "type", "") == "BACKGROUND":
                    node.inputs[0].default_value = (
                        *profile["sky"][1], 1.0)
                    node.inputs[1].default_value = \
                        profile["sky_strength"]
        applied["world"] = {"color": profile["sky"][1],
                            "strength": profile["sky_strength"]}

    for role in ("key", "rim", "fill", "bounce"):
        spec = profile[role]
        name = f"{prefix}_{role}"
        obj = bpy.data.objects.get(name)
        if obj is None:
            data = bpy.data.lights.new(name=name, type="AREA")
            obj = bpy.data.objects.new(name, data)
            scene.collection.objects.link(obj)
        obj.location = spec["pos"]
        obj.data.energy = spec["energy"]
        obj.data.color = spec["color"]
        applied["lights"][role] = {"name": name,
                                   "energy": spec["energy"],
                                   "color": spec["color"],
                                   "pos": spec["pos"]}
    return applied


__all__ = [
    "PROFILES", "PROFILE_NAMES", "PROFILE_KEYS", "BASE_KEYS",
    "MOOD_KEYS", "PARTICLE_KINDS", "TIMELINES", "get_profile",
    "merged_profiles", "profile_errors", "validate_profile",
    "lerp_profile", "profile_at", "dawn_to_night_timeline",
    "fire_flicker", "lantern_cascade", "lightning_schedule",
    "lightning_intensity", "aurora_state", "animated_state",
    "apply_profile",
]
