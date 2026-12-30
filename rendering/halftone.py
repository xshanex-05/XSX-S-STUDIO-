"""Print finish: halftone dots in the shadows, film grain, vignette.

Spider-Verse's signature is print texture, but a heavy dot screen over
everything turns a noir portrait into a comic panel.  Here the halftone
lives ONLY in the shadow values (dot radius grows as luminance falls,
highlights stay clean paint), grain is luminance noise at a few percent,
and the vignette is a gentle corner falloff.  Subtle is the point: at
390px phone width it should read as texture, not pattern.

All numpy on the finished RGB image; deterministic per seed.
"""
from __future__ import annotations

import numpy as np
from PIL import Image


def _arr(img):
    return np.asarray(img.convert("RGB")).astype(np.float32)


def _img(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")


def halftone_shadows(img, cell=7, angle_deg=24.0, strength=0.16,
                     shadow_ceiling=0.42):
    """Dot screen whose radius follows darkness.  Rotated grid so the
    dots do not align with the pixel rows (moiré at phone size)."""
    a = _arr(img)
    h, w = a.shape[:2]
    lum = (a @ np.array([0.299, 0.587, 0.114], np.float32)) / 255.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    th = np.deg2rad(angle_deg)
    u = (xx * np.cos(th) + yy * np.sin(th)) / cell
    v = (-xx * np.sin(th) + yy * np.cos(th)) / cell
    du = np.abs(u - np.round(u)) * cell
    dv = np.abs(v - np.round(v)) * cell
    dist = np.sqrt(du * du + dv * dv)
    # darkness 0 at shadow_ceiling luminance .. 1 at black
    dark = np.clip((shadow_ceiling - lum) / shadow_ceiling, 0, 1)
    radius = dark * cell * 0.46
    dot = np.clip((radius - dist) / 1.4 + 0.5, 0, 1)   # soft dot edge
    # dots darken toward a deep blue-black, slightly cooling shadows
    ink = np.array([6, 10, 22], np.float32)
    k = (dot * strength * dark)[..., None]
    return _img(a * (1 - k) + ink * k)


def grain(img, amount=5.0, seed=7):
    """Monochrome film grain, stronger in midtones than in highlights
    (real grain hides in bright paint and shows in the darks)."""
    a = _arr(img)
    rng = np.random.default_rng(seed)
    lum = (a @ np.array([0.299, 0.587, 0.114], np.float32)) / 255.0
    weight = 1.0 - 0.55 * np.clip(lum - 0.55, 0, 1) / 0.45
    noise = rng.normal(0, amount, lum.shape).astype(np.float32) * weight
    return _img(a + noise[..., None])


def vignette(img, strength=0.34, radius=0.78, colour=(3, 5, 12)):
    """Corner falloff toward a blue-black, centred slightly above the
    middle so the face keeps its light."""
    a = _arr(img)
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xx / w - 0.5) * 2
    dy = (yy / h - 0.44) * 2 * (h / w) * 0.62
    d = np.sqrt(dx * dx + dy * dy)
    k = np.clip((d - radius) / (1.45 - radius), 0, 1) ** 1.6 * strength
    ink = np.array(colour, np.float32)
    return _img(a * (1 - k[..., None]) + ink * k[..., None])


def print_finish(img, seed=7, halftone=0.16, grain_amount=4.5,
                 vignette_strength=0.34):
    """The full subtle print pass, in order: dots, grain, vignette."""
    img = halftone_shadows(img, strength=halftone)
    img = grain(img, amount=grain_amount, seed=seed)
    img = vignette(img, strength=vignette_strength)
    return img
