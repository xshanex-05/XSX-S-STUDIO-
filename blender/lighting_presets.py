"""XSX Lighting Presets -- pure-data mood library (no bpy, unit-testable).

Every handmade world used to hand-place 3 area lights and a flat world
colour. This module is the shared vocabulary instead: a preset is one
complete lighting + sky + atmosphere state, and any two presets can be
interpolated (dawn -> golden -> dusk -> night) with lerp_preset().

Preset schema (all colours linear-ish RGB tuples, energies in Blender
units for the ~3 m miniature diorama scale used by the Leap worlds):

  sky          4 gradient stops, horizon -> zenith
  sky_strength world background strength
  sun_color / sun_strength / sun_dir   disc + glow in the sky shader,
               sun_dir is a unit vector pointing TOWARD the sun/moon
  key/rim/fill/bounce  dicts: color, energy, pos (area-light rig)
  fog_color / fog_density              volume haze cube
  exposure     view-transform exposure offset
  practical    multiplier for lantern/window point lights + emissives
  stars        0..1 star-field emission
  godray       0..1 god-ray cone opacity multiplier
  cloud        cloud-puff base colour (lit side reads from key light)
  horizon_glow colour of the horizon glow band in the sky shader

lighting_system.py consumes these; nothing here imports bpy so the
interpolation math is covered by tests/test_lighting_presets.py.
"""
import math

# ---------------------------------------------------------------- helpers
def clamp01(x):
    return max(0.0, min(1.0, x))

def smooth(x):
    x = clamp01(x)
    return x * x * (3.0 - 2.0 * x)

def lerp(a, b, f):
    return a + (b - a) * f

def lerp3(a, b, f):
    return tuple(lerp(a[i], b[i], f) for i in range(3))

def _norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)

def _lerp_light(a, b, f):
    return {
        "color": lerp3(a["color"], b["color"], f),
        "energy": lerp(a["energy"], b["energy"], f),
        "pos": lerp3(a["pos"], b["pos"], f),
    }

def lerp_preset(a, b, f):
    """Interpolate two presets. f is smoothstepped by the caller if a
    held stop-motion ease is wanted; here f is used raw (clamped)."""
    f = clamp01(f)
    if f == 0.0:
        a, b = a, a
    elif f == 1.0:
        a = b
    sun_dir = _norm(lerp3(a["sun_dir"], b["sun_dir"], f))
    return {
        "sky": [lerp3(a["sky"][i], b["sky"][i], f) for i in range(4)],
        "sky_strength": lerp(a["sky_strength"], b["sky_strength"], f),
        "sun_color": lerp3(a["sun_color"], b["sun_color"], f),
        "sun_strength": lerp(a["sun_strength"], b["sun_strength"], f),
        "sun_dir": sun_dir,
        "key": _lerp_light(a["key"], b["key"], f),
        "rim": _lerp_light(a["rim"], b["rim"], f),
        "fill": _lerp_light(a["fill"], b["fill"], f),
        "bounce": _lerp_light(a["bounce"], b["bounce"], f),
        "fog_color": lerp3(a["fog_color"], b["fog_color"], f),
        "fog_density": lerp(a["fog_density"], b["fog_density"], f),
        "exposure": lerp(a["exposure"], b["exposure"], f),
        "practical": lerp(a["practical"], b["practical"], f),
        "stars": lerp(a["stars"], b["stars"], f),
        "godray": lerp(a["godray"], b["godray"], f),
        "cloud": lerp3(a["cloud"], b["cloud"], f),
        "horizon_glow": lerp3(a["horizon_glow"], b["horizon_glow"], f),
    }

def preset_at(timeline, t):
    """timeline: [(t_seconds, preset_name), ...] sorted. Returns the
    interpolated preset dict at time t (holds ends)."""
    if t <= timeline[0][0]:
        return lerp_preset(PRESETS[timeline[0][1]], PRESETS[timeline[0][1]], 0)
    for (ta, na), (tb, nb) in zip(timeline, timeline[1:]):
        if ta <= t <= tb:
            f = smooth((t - ta) / max(1e-6, tb - ta))
            return lerp_preset(PRESETS[na], PRESETS[nb], f)
    last = timeline[-1][1]
    return lerp_preset(PRESETS[last], PRESETS[last], 0)

# ---------------------------------------------------------------- presets
# Rig positions are for a subject near origin, camera at -Y looking +Y,
# backdrop at +Y (the Leap convention). Key camera-left, rim behind,
# fill camera-right, bounce low in front (ground bounce card).
PRESETS = {
    "dawn": {
        "sky": [(0.96, 0.40, 0.18), (0.80, 0.38, 0.36),
                (0.22, 0.30, 0.62), (0.05, 0.09, 0.32)],
        "sky_strength": 0.42,
        "sun_color": (1.0, 0.55, 0.28), "sun_strength": 3.2,
        "sun_dir": _norm((0.55, 1.0, 0.16)),
        "key":    {"color": (1.0, 0.62, 0.40), "energy": 200,
                   "pos": (-3.4, -3.6, 2.2)},
        "rim":    {"color": (1.0, 0.58, 0.30), "energy": 420,
                   "pos": (2.6, 4.2, 2.6)},
        "fill":   {"color": (0.55, 0.65, 0.90), "energy": 55,
                   "pos": (3.4, -3.6, 1.8)},
        "bounce": {"color": (1.0, 0.70, 0.50), "energy": 26,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.92, 0.62, 0.48), "fog_density": 0.008,
        "exposure": 0.0, "practical": 0.55, "stars": 0.06,
        "godray": 0.75, "cloud": (0.98, 0.78, 0.68),
        "horizon_glow": (1.0, 0.58, 0.30),
    },
    "golden": {
        "sky": [(1.0, 0.62, 0.30), (0.92, 0.66, 0.42),
                (0.38, 0.56, 0.86), (0.14, 0.34, 0.74)],
        "sky_strength": 0.52,
        "sun_color": (1.0, 0.74, 0.42), "sun_strength": 3.6,
        "sun_dir": _norm((-0.45, 1.0, 0.42)),
        "key":    {"color": (1.0, 0.78, 0.52), "energy": 300,
                   "pos": (-3.6, -3.8, 3.4)},
        "rim":    {"color": (1.0, 0.72, 0.40), "energy": 380,
                   "pos": (-2.6, 4.4, 3.4)},
        "fill":   {"color": (0.60, 0.72, 0.95), "energy": 75,
                   "pos": (3.4, -3.6, 2.0)},
        "bounce": {"color": (1.0, 0.80, 0.58), "energy": 34,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.96, 0.78, 0.58), "fog_density": 0.005,
        "exposure": 0.05, "practical": 0.35, "stars": 0.0,
        "godray": 0.55, "cloud": (1.0, 0.90, 0.80),
        "horizon_glow": (1.0, 0.72, 0.40),
    },
    "midday": {
        "sky": [(0.75, 0.85, 0.98), (0.55, 0.75, 0.98),
                (0.32, 0.58, 0.95), (0.16, 0.42, 0.88)],
        "sky_strength": 0.85,
        "sun_color": (1.0, 0.96, 0.88), "sun_strength": 2.6,
        "sun_dir": _norm((-0.30, 0.55, 1.0)),
        "key":    {"color": (1.0, 0.95, 0.86), "energy": 340,
                   "pos": (-2.8, -3.4, 5.2)},
        "rim":    {"color": (0.85, 0.92, 1.0), "energy": 240,
                   "pos": (-1.8, 4.4, 4.6)},
        "fill":   {"color": (0.65, 0.78, 0.98), "energy": 95,
                   "pos": (3.4, -3.6, 2.4)},
        "bounce": {"color": (0.90, 0.92, 0.85), "energy": 40,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.80, 0.88, 0.98), "fog_density": 0.006,
        "exposure": 0.0, "practical": 0.18, "stars": 0.0,
        "godray": 0.25, "cloud": (1.0, 0.99, 0.97),
        "horizon_glow": (0.85, 0.90, 1.0),
    },
    "dusk": {
        "sky": [(0.94, 0.34, 0.22), (0.62, 0.28, 0.44),
                (0.22, 0.22, 0.52), (0.05, 0.08, 0.30)],
        "sky_strength": 0.40,
        "sun_color": (1.0, 0.42, 0.22), "sun_strength": 3.4,
        "sun_dir": _norm((-0.62, 1.0, 0.10)),
        "key":    {"color": (1.0, 0.55, 0.36), "energy": 165,
                   "pos": (-3.6, -3.4, 1.9)},
        "rim":    {"color": (1.0, 0.48, 0.26), "energy": 460,
                   "pos": (-2.8, 4.2, 2.2)},
        "fill":   {"color": (0.42, 0.50, 0.82), "energy": 48,
                   "pos": (3.4, -3.6, 1.7)},
        "bounce": {"color": (0.95, 0.58, 0.42), "energy": 22,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.78, 0.46, 0.46), "fog_density": 0.009,
        "exposure": 0.05, "practical": 0.85, "stars": 0.35,
        "godray": 0.65, "cloud": (0.88, 0.60, 0.62),
        "horizon_glow": (1.0, 0.45, 0.24),
    },
    "moon_night": {
        "sky": [(0.06, 0.16, 0.22), (0.03, 0.10, 0.20),
                (0.01, 0.05, 0.15), (0.002, 0.015, 0.07)],
        "sky_strength": 0.42,
        "sun_color": (0.92, 0.94, 0.88), "sun_strength": 1.5,
        "sun_dir": _norm((0.48, 1.0, 0.62)),
        "key":    {"color": (1.0, 0.76, 0.52), "energy": 150,
                   "pos": (-3.2, -4.2, 3.4)},
        "rim":    {"color": (0.55, 0.75, 1.0), "energy": 360,
                   "pos": (2.4, 4.5, 4.2)},
        "fill":   {"color": (0.42, 0.60, 0.82), "energy": 52,
                   "pos": (3.4, -3.6, 1.8)},
        "bounce": {"color": (0.55, 0.65, 0.80), "energy": 14,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.16, 0.30, 0.38), "fog_density": 0.010,
        "exposure": 0.10, "practical": 1.35, "stars": 1.0,
        "godray": 0.18, "cloud": (0.42, 0.52, 0.68),
        "horizon_glow": (0.30, 0.55, 0.55),
    },
    "snow_night": {
        "sky": [(0.16, 0.28, 0.42), (0.10, 0.20, 0.38),
                (0.05, 0.12, 0.30), (0.02, 0.05, 0.18)],
        "sky_strength": 0.55,
        "sun_color": (0.88, 0.92, 1.0), "sun_strength": 1.2,
        "sun_dir": _norm((-0.40, 1.0, 0.70)),
        "key":    {"color": (0.62, 0.76, 1.0), "energy": 210,
                   "pos": (-3.6, -4.4, 4.2)},
        "rim":    {"color": (0.70, 0.85, 1.0), "energy": 300,
                   "pos": (-2.4, 4.5, 4.4)},
        "fill":   {"color": (1.0, 0.72, 0.45), "energy": 58,
                   "pos": (3.6, -3.8, 2.0)},
        "bounce": {"color": (0.75, 0.85, 1.0), "energy": 30,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.42, 0.58, 0.78), "fog_density": 0.024,
        "exposure": 0.08, "practical": 1.45, "stars": 0.8,
        "godray": 0.10, "cloud": (0.55, 0.65, 0.82),
        "horizon_glow": (0.45, 0.65, 0.85),
    },
    "storm": {
        "sky": [(0.42, 0.48, 0.52), (0.34, 0.40, 0.48),
                (0.20, 0.26, 0.36), (0.10, 0.14, 0.24)],
        "sky_strength": 0.42,
        "sun_color": (0.80, 0.85, 0.90), "sun_strength": 0.5,
        "sun_dir": _norm((0.2, 1.0, 0.5)),
        "key":    {"color": (0.75, 0.82, 0.92), "energy": 150,
                   "pos": (-3.4, -3.8, 4.4)},
        "rim":    {"color": (0.65, 0.78, 0.95), "energy": 260,
                   "pos": (2.2, 4.4, 3.8)},
        "fill":   {"color": (0.50, 0.60, 0.75), "energy": 44,
                   "pos": (3.4, -3.6, 1.9)},
        "bounce": {"color": (0.55, 0.62, 0.70), "energy": 16,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.48, 0.56, 0.64), "fog_density": 0.034,
        "exposure": 0.0, "practical": 0.9, "stars": 0.0,
        "godray": 0.05, "cloud": (0.48, 0.54, 0.62),
        "horizon_glow": (0.60, 0.68, 0.75),
    },
    "interior_warm": {
        "sky": [(0.30, 0.18, 0.10), (0.24, 0.14, 0.09),
                (0.16, 0.10, 0.07), (0.08, 0.05, 0.04)],
        "sky_strength": 0.30,
        "sun_color": (1.0, 0.72, 0.42), "sun_strength": 0.8,
        "sun_dir": _norm((-0.7, 0.6, 0.55)),
        "key":    {"color": (1.0, 0.74, 0.46), "energy": 230,
                   "pos": (-3.0, -3.6, 3.2)},
        "rim":    {"color": (1.0, 0.62, 0.32), "energy": 210,
                   "pos": (2.4, 3.6, 3.0)},
        "fill":   {"color": (0.95, 0.80, 0.62), "energy": 42,
                   "pos": (3.2, -3.4, 1.9)},
        "bounce": {"color": (1.0, 0.76, 0.52), "energy": 30,
                   "pos": (0.0, -2.4, 0.3)},
        "fog_color": (0.52, 0.36, 0.22), "fog_density": 0.008,
        "exposure": 0.05, "practical": 1.25, "stars": 0.0,
        "godray": 0.35, "cloud": (0.72, 0.55, 0.42),
        "horizon_glow": (1.0, 0.68, 0.36),
    },
    "neon_noir": {
        "sky": [(0.05, 0.10, 0.16), (0.04, 0.07, 0.14),
                (0.02, 0.04, 0.10), (0.01, 0.02, 0.06)],
        "sky_strength": 0.38,
        "sun_color": (0.55, 0.80, 1.0), "sun_strength": 0.7,
        "sun_dir": _norm((0.5, 1.0, 0.45)),
        "key":    {"color": (1.0, 0.62, 0.34), "energy": 190,
                   "pos": (-3.4, -3.8, 3.2)},
        "rim":    {"color": (0.30, 0.75, 1.0), "energy": 420,
                   "pos": (2.6, 4.2, 3.6)},
        "fill":   {"color": (1.0, 0.35, 0.55), "energy": 46,
                   "pos": (3.4, -3.4, 2.0)},
        "bounce": {"color": (0.35, 0.55, 0.85), "energy": 18,
                   "pos": (0.0, -2.6, 0.25)},
        "fog_color": (0.12, 0.22, 0.34), "fog_density": 0.026,
        "exposure": 0.08, "practical": 1.5, "stars": 0.25,
        "godray": 0.12, "cloud": (0.30, 0.40, 0.55),
        "horizon_glow": (0.25, 0.60, 0.85),
    },
}

PRESET_NAMES = tuple(PRESETS.keys())
