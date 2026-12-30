"""Compositing: depth atmosphere, bloom, wet street, foreground rain.

The painterly pipeline's final assembly.  Character, city and rain are
rendered as separate layers (core/layer_manager.py) and married here:
far layers take blue fog and lose contrast, bright neon/lamp areas
bloom, the street mirrors the scene in broken streaks, and out-of-focus
rain crosses in FRONT of the detective so he stands inside the weather
instead of in front of a backdrop.  Everything is procedural numpy/PIL
on rendered layers -- no photographic textures.
"""
from __future__ import annotations

import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def atmosphere(img, fog_colour=(26, 44, 72), amount=0.35,
               horizon_frac=0.62):
    """Blue depth fog, strongest at the horizon band and the frame
    bottom (street mist), weakest at the top sky."""
    a = np.asarray(img.convert("RGB")).astype(np.float32)
    h = a.shape[0]
    y = np.linspace(0, 1, h, dtype=np.float32)
    band = np.exp(-((y - horizon_frac) ** 2) / (2 * 0.16 ** 2))
    ground = np.clip((y - 0.78) / 0.22, 0, 1) ** 1.5
    k = np.clip(amount * (0.55 * band + 0.75 * ground), 0, 0.8)
    fog = np.array(fog_colour, np.float32)
    a = a * (1 - k[:, None, None]) + fog * k[:, None, None]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"), "RGB")


def highlight_bloom(img, threshold=0.62, radius=14, strength=0.55):
    """Screen-blend a blurred bright-pass: neon, lamp, envelope paper
    and speculars glow; midtones and shadows are untouched."""
    a = np.asarray(img.convert("RGB")).astype(np.float32) / 255.0
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    mask = np.clip((lum - threshold) / max(1 - threshold, 1e-6), 0, 1)
    bright = Image.fromarray(
        (np.clip(a * mask[..., None], 0, 1) * 255).astype("uint8"))
    glow = bright.filter(ImageFilter.GaussianBlur(radius))
    g = np.asarray(glow).astype(np.float32) / 255.0 * strength
    out = 1 - (1 - a) * (1 - g)          # screen blend
    return Image.fromarray(
        (np.clip(out, 0, 1) * 255).astype("uint8"), "RGB")


def wet_reflection(img, horizon_frac=0.905, strength=0.34, seed=7):
    """Mirror the scene below the horizon in broken horizontal bands:
    each reflected row is offset and dimmed, gaps of dark asphalt show
    through -- a clean mirror reads as a lake, broken reads as street."""
    a = np.asarray(img.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    horizon = int(h * horizon_frac)
    depth = h - horizon
    if depth < 8:
        return img
    rng = np.random.default_rng(seed)
    refl = np.zeros_like(a[horizon:])
    for i in range(depth):
        src = horizon - 1 - int(i * 1.35)
        if src < 0:
            break
        shift = int(rng.normal(0, 2.2 + i * 0.05))
        row = np.roll(a[src], shift, axis=0)
        fade = strength * (1 - i / depth) ** 1.4
        # broken bands: some rows nearly vanish into the asphalt
        if rng.random() < 0.30:
            fade *= rng.uniform(0.15, 0.45)
        refl[i] = a[horizon + i] * (1 - fade) + row * fade
    a[horizon:] = refl
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"), "RGB")


def foreground_rain(width, height, phase=0.0, count=130, seed=7,
                    colour=(190, 224, 244)):
    """Out-of-focus rain layer (RGBA): two depths of slanted streaks
    plus a few large soft bokeh drops near the lens.  `phase` (0..1,
    from the timeline) scrolls the fall so stills can sample motion."""
    r = random.Random(seed)
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i in range(count):
        near = i >= count * 0.78
        x = r.uniform(-40, width + 40)
        y = (r.uniform(0, height) + phase * height *
             (0.55 if near else 0.34)) % (height + 80) - 40
        ln = r.uniform(46, 96) if near else r.uniform(22, 48)
        slant = ln * 0.20
        alpha = r.randint(70, 150) if near else r.randint(34, 84)
        # keep the face clear: rain crosses the coat, not the eyes/mouth
        fx = (x - width * 0.50) / (width * 0.23)
        fy = (y + ln / 2 - height * 0.30) / (height * 0.21)
        if fx * fx + fy * fy < 1.0 and r.random() < 0.85:
            continue
        d.line([x, y, x - slant, y + ln], fill=colour + (alpha,),
               width=3 if near else 2)
    layer = layer.filter(ImageFilter.GaussianBlur(1.6))
    # bokeh drops: big, faint, very soft
    drops = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dd = ImageDraw.Draw(drops)
    for _ in range(14):
        x, y = r.uniform(0, width), r.uniform(0, height)
        rad = r.uniform(7, 20)
        dd.ellipse([x - rad, y - rad, x + rad, y + rad],
                   fill=colour + (r.randint(10, 26),))
    drops = drops.filter(ImageFilter.GaussianBlur(6))
    layer.alpha_composite(drops)
    return layer


def neon_sign(width, height, text, centre, size, colour, intensity=1.0,
              vertical=False):
    """Glowing neon lettering layer: blurred halo copies under a crisp
    core, intensity from the timeline flicker track.  Procedural text
    (DejaVu), no image assets."""
    from PIL import ImageFont
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
    letters = list(text)
    if vertical:
        step = size * 1.08
        total = step * len(letters)
        positions = [(centre[0], centre[1] - total / 2 + i * step)
                     for i in range(len(letters))]
        draw_text = [(ch, pos) for ch, pos in zip(letters, positions)]
    else:
        draw_text = [(text, centre)]
    for blur, alpha in ((16, 90), (7, 130), (0, 235)):
        glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for s, (x, y) in draw_text:
            gd.text((x, y), s, font=font, anchor="mm",
                    fill=colour + (int(alpha * intensity),))
        if blur:
            glow = glow.filter(ImageFilter.GaussianBlur(blur))
        layer.alpha_composite(glow)
    return layer
