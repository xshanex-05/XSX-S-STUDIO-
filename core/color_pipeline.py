"""Colour pipeline: palette, mixing and light-based plane shading.

All colour in the engine is procedural.  A surface plane is described by a
base albedo plus a facing value (-1 shadow side .. +1 key-light side); the
pipeline resolves it against the scene light rig so every plane of the face,
coat or city is lit by the same amber key / cyan rim setup.
"""
from __future__ import annotations


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    t = clamp(t)
    return tuple(int(round(lerp(a, b, t))) for a, b in zip(c1, c2))


def scale(c, f):
    return tuple(int(round(clamp(v * f, 0, 255))) for v in c)


def rgba(c, a=255):
    return tuple(c[:3]) + (int(clamp(a, 0, 255)),)


# --- detective palette (warm tan skin, noir wardrobe) -----------------------
SKIN = (201, 141, 99)          # base albedo
SKIN_LIGHT = (238, 186, 140)   # key-light plane
SKIN_HIGH = (252, 219, 182)    # specular / rim-kissed plane
SKIN_SHADOW = (128, 79, 55)    # form shadow
SKIN_DEEP = (82, 48, 36)       # occlusion (socket, under jaw, nostril)
SKIN_COOL = (110, 82, 78)      # cyan-fill side, desaturated
LIP_UPPER = (128, 64, 54)
LIP_LOWER = (174, 98, 79)
LIP_LINE = (74, 38, 34)
IRIS = (96, 58, 30)
HAIR = (30, 22, 19)
HAT = (43, 55, 76)
HAT_DARK = (16, 22, 34)
HAT_BAND = (140, 28, 42)
SCARF = (196, 36, 48)
SCARF_DARK = (112, 16, 28)
COAT = (38, 56, 80)
COAT_DARK = (14, 22, 38)

KEY_LIGHT = (255, 196, 128)    # amber street lamp, screen right
RIM_LIGHT = (110, 210, 255)    # cyan city rim, screen left
AMBIENT = (36, 52, 76)         # blue night ambient


def shade(albedo, facing, warmth=0.5):
    """Resolve a plane colour from its facing value.

    facing: -1 = turned fully away from key light, 0 = half-tone,
    +1 = square to the key light.  Shadow planes pick up cool ambient,
    lit planes pick up amber; this warm/cool split is what gives the
    procedural planes their painted depth instead of flat fills.
    """
    f = clamp(facing, -1.0, 1.0)
    if f >= 0:
        col = mix(albedo, SKIN_LIGHT if albedo == SKIN else scale(albedo, 1.35), f * 0.85)
        col = mix(col, KEY_LIGHT, f * 0.16 * warmth)
    else:
        col = mix(albedo, SKIN_SHADOW if albedo == SKIN else scale(albedo, 0.55), -f * 0.9)
        col = mix(col, AMBIENT, -f * 0.22)
    return col


def gradient_stops(top, bottom, steps=24):
    return [mix(top, bottom, i / max(1, steps - 1)) for i in range(steps)]


# --- scene grade (Phase 4) ---------------------------------------------------
# One consistent grade for every finished frame so face, hand, coat and
# city sit in the same film: shadows lift toward blue ambient (never
# crushed to neutral black), highlights warm toward the amber key,
# midtone contrast rises slightly, saturation is protected in the reds
# (scarf/seal) and eased in the blues (coat/city) so they stop fighting.

def grade_image(img, contrast=1.06, shadow_lift=0.035,
                warm_highlights=0.10, cool_shadows=0.12):
    """Split-tone filmic grade on a finished RGB PIL image (numpy)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img.convert("RGB")).astype(np.float32) / 255.0
    lum = (a @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    # gentle S-curve around the midtones, highlights roll off
    a = np.clip((a - 0.5) * contrast + 0.5, 0, 1)
    a = a + shadow_lift * (1 - a) * (1 - lum)
    # split tone: cool blue into shadows, amber into highlights
    sh = np.clip(1 - lum * 2.2, 0, 1)
    hi = np.clip((lum - 0.55) / 0.45, 0, 1)
    a = a * (1 - cool_shadows * sh) + \
        np.array(AMBIENT, np.float32) / 255.0 * (cool_shadows * sh)
    a = a * (1 - warm_highlights * hi) + \
        np.array(KEY_LIGHT, np.float32) / 255.0 * (warm_highlights * hi)
    # selective saturation: reds keep theirs, blues ease off
    lum2 = (a @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    redness = np.clip((a[..., 0:1] - a[..., 2:3]) * 2.2, 0, 1)
    sat = 1.04 + 0.10 * redness - 0.06 * (1 - redness)
    a = lum2 + (a - lum2) * sat
    return Image.fromarray(
        (np.clip(a, 0, 1) * 255).astype("uint8"), "RGB")
