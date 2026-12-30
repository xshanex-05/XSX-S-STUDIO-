"""Face v5 near-real push proof (workstream B).

Same-camera before/after: render `before` on the v4 head, edit
head3d, render `after`, then `sheets` assembles
output/final/face-v5-sheet.png (after views) and
output/final/face-v5-before-after.png (identical-camera pairs).
No full demo render.

  python3 -m animation.face_v5_proof before
  python3 -m animation.face_v5_proof after
  python3 -m animation.face_v5_proof sheets
"""
from __future__ import annotations

import os
import sys

from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from character.head3d import compose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.path.join(ROOT, "output", "preview")

CELLS = [
    ("front-full", "FRONT colour determined (full kit)",
     dict(state=compose("determined"), yaw=0, mode="painterly",
          wardrobe="full", finish=True, center=(0, -0.30))),
    ("front-nohat", "FRONT colour neutral (hairline/brows)",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt", finish=True, center=(0, -0.28))),
    ("three-quarter", "THREE-QUARTER colour",
     dict(state=compose("determined"), yaw=38, mode="painterly",
          wardrobe="sculpt", finish=True, center=(0, -0.28))),
    ("profile", "PROFILE colour",
     dict(state=compose("determined"), yaw=84, mode="painterly",
          wardrobe="sculpt", finish=True, center=(0, -0.28))),
    ("front-clay", "FRONT clay neutral",
     dict(state=compose("neutral"), yaw=0, mode="clay",
          wardrobe="sculpt", center=(0, -0.28))),
    ("three-quarter-clay", "THREE-QUARTER clay",
     dict(state=compose("neutral"), yaw=38, mode="clay",
          wardrobe="sculpt", center=(0, -0.28))),
    ("eye-close", "EYE+BROW close colour",
     dict(state=compose("neutral"), yaw=8, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0.18, 0.06))),
    ("eye-clay-blink", "EYE close clay blink",
     dict(state=compose("neutral", blink=1.0), yaw=18, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0.18, 0.02))),
    ("mouth-smile", "MOUTH close colour smile",
     dict(state=compose("smile"), yaw=6, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0, -0.52))),
    ("viseme-o", "VISEME O colour",
     dict(state=compose("neutral", "O"), yaw=10, mode="painterly",
          wardrobe="sculpt", focal_mult=2.2, center=(0, -0.42))),
    ("ear-hair", "EAR+HAIR profile colour",
     dict(state=compose("neutral"), yaw=86, mode="painterly",
          wardrobe="sculpt", focal_mult=2.4, center=(-0.02, 0.02))),
    ("angry", "EXPR angry colour (brow morph)",
     dict(state=compose("angry"), yaw=14, mode="painterly",
          wardrobe="sculpt", finish=True, center=(0, -0.28))),
]
SIZE = (640, 640)


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v5-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v5-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    cw, ch = SIZE
    sheet(os.path.join(FINAL, "face-v5-sheet.png"),
          "XSX STUDIO FACE v5 - NEAR-REAL PUSH",
          "strand brows / skin zones+asymmetry / tear line / plane "
          "breaks / lip+hair+ear detail; clay = geometry only",
          [(label, _load("after", name)) for name, label, _ in CELLS],
          cols=4, cw=cw, ch=ch)
    pairs = []
    for name, label, _ in CELLS:
        pairs.append((f"v4 {label}", _load("before", name)))
        pairs.append((f"v5 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v5-before-after.png"),
          "XSX STUDIO FACE v5 - SAME-CAMERA v4 / v5",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=cw, ch=ch)
    # phone-size checks
    for src, dst in (("face-v5-sheet.png", "face-v5-sheet-390.png"),
                     ("face-v5-before-after.png",
                      "face-v5-before-after-390.png")):
        img = Image.open(os.path.join(FINAL, src))
        img.resize((390, int(img.height * 390 / img.width)),
                   Image.LANCZOS).save(os.path.join(PREVIEW, dst))
        print("wrote", dst, flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    else:
        raise SystemExit(f"unknown command {cmd}")
