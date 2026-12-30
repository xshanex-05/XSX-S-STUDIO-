"""Bloom + vignette + grain compositing for Blender proof renders (PIL)."""
import os, glob, sys
import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")

def grade(path, out_path, seed=3):
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(np.float32) / 255.0
    # bright pass bloom (screen blend, two scales)
    lum = a.max(axis=2, keepdims=True)
    bright = np.clip((lum - 0.55) / 0.45, 0, 1) ** 1.5 * a
    bimg = Image.fromarray((bright * 255).astype(np.uint8))
    bloom = np.zeros_like(a)
    for radius, weight in ((6, 0.55), (22, 0.4), (60, 0.25)):
        blurred = bimg.filter(ImageFilter.GaussianBlur(radius))
        bloom += np.asarray(blurred).astype(np.float32) / 255.0 * weight
    a = 1 - (1 - a) * (1 - np.clip(bloom, 0, 1))
    # teal-shadow / warm-highlight split tone
    l = a.mean(axis=2, keepdims=True)
    a[..., 0] += (l[..., 0] - 0.5) * 0.03
    a[..., 2] += (0.5 - l[..., 0]) * 0.045
    # vignette
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    d = np.sqrt(((x - w / 2) / (w * 0.72)) ** 2 + ((y - h / 2) / (h * 0.72)) ** 2)
    a *= np.clip(1 - 0.42 * np.clip(d - 0.55, 0, 1) ** 1.6, 0, 1)[..., None]
    # grain
    rng = np.random.default_rng(seed)
    a += rng.normal(0, 0.008, a.shape[:2])[..., None]
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(out_path)

if __name__ == "__main__":
    still = os.path.join(OUT, "xsx-blender-noir-still.png")
    if os.path.exists(still):
        grade(still, os.path.join(OUT, "xsx-blender-noir-still-graded.png"))
        print("still graded")
    frames = sorted(glob.glob(os.path.join(OUT, "frames", "f_*.png")))
    os.makedirs(os.path.join(OUT, "frames-graded"), exist_ok=True)
    for i, f in enumerate(frames):
        grade(f, os.path.join(OUT, "frames-graded", os.path.basename(f)), seed=i)
    print("frames graded", len(frames))
