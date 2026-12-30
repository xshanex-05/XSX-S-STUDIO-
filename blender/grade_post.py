"""XSX Grade Post -- reusable cinematic grade for rendered frames.

Why not Blender's compositor? Verified 30 Dec 2026 on this VM:
assigning ANY compositing_node_group (even passthrough) aborts the
headless render (exit 134, libEGL missing -- GPU compositor path).
So the grade lives here instead, pure PIL + numpy, applied to PNG
frames after render: identical look, works everywhere, unit-testable.

  bloom        bright-pass gaussian glow, screen-blended
  saturation   gentle colour push
  vignette     radial darkening
  grain        fine film grain (seeded per frame, stop-motion feel)
  warmth       warm/cool split-tone nudge

grade_frame(img, ...) -> PIL Image. grade_dir(in, out, ...) batches.
"""
import os
import numpy as np
from PIL import Image, ImageFilter


def grade_frame(img, bloom=0.55, threshold=0.62, saturation=1.07,
                vignette=0.30, grain=5.0, warmth=0.03, seed=0):
    img = img.convert("RGB")
    w, h = img.size
    arr = np.asarray(img).astype(np.float32) / 255.0
    # saturation around luma
    luma = (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1]
            + 0.0722 * arr[..., 2])[..., None]
    arr = np.clip(luma + (arr - luma) * saturation, 0, 1)
    # warmth split-tone: warm highlights, cool shadows
    arr[..., 0] = np.clip(arr[..., 0] + warmth * (luma[..., 0] - 0.5), 0, 1)
    arr[..., 2] = np.clip(arr[..., 2] - warmth * (luma[..., 0] - 0.5), 0, 1)
    out = Image.fromarray((arr * 255).astype(np.uint8))
    # bloom: bright pass -> blur -> screen blend
    if bloom > 0:
        bright = np.clip((arr - threshold) / max(1e-6, 1 - threshold), 0, 1)
        bright = bright * bright
        bimg = Image.fromarray((bright * 255).astype(np.uint8))
        radius = max(4, int(min(w, h) * 0.035))
        bimg = bimg.filter(ImageFilter.GaussianBlur(radius))
        bimg = bimg.filter(ImageFilter.GaussianBlur(radius * 2))
        barr = np.asarray(bimg).astype(np.float32) / 255.0
        arr2 = 1.0 - (1.0 - arr) * (1.0 - barr * bloom)
        out = Image.fromarray((np.clip(arr2, 0, 1) * 255).astype(np.uint8))
        arr = arr2
    # vignette
    if vignette > 0:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        dx = (xx / w - 0.5) * 2.0
        dy = (yy / h - 0.5) * 2.0
        d = np.sqrt(dx * dx * 0.72 + dy * dy)
        mask = 1.0 - vignette * np.clip((d - 0.55) / 0.85, 0, 1) ** 2
        arr = arr * mask[..., None]
        out = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))
    # film grain
    if grain > 0:
        rng = np.random.default_rng(seed)
        noise = rng.normal(0, grain / 255.0, (h, w, 1)).astype(np.float32)
        arr = np.clip(arr + noise, 0, 1)
        out = Image.fromarray((arr * 255).astype(np.uint8))
    return out


def grade_dir(in_dir, out_dir, pattern="f_", **kwargs):
    os.makedirs(out_dir, exist_ok=True)
    names = sorted(n for n in os.listdir(in_dir)
                   if n.startswith(pattern) and n.endswith(".png"))
    for i, name in enumerate(names):
        img = Image.open(os.path.join(in_dir, name))
        graded = grade_frame(img, seed=1000 + i, **kwargs)
        graded.save(os.path.join(out_dir, name))
    return names
