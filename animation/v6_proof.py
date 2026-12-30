"""Engine v6 proof: face proportions/skin/hair/eyes + hands.

Same-camera before/after.  Render `before` on v5 code, edit,
render `after`, then `sheets` assembles face-v6 + hands-v6
sheets and the consolidated props-sound v6 before/after
(poster frames rendered by the demo module separately).

  python3 -m animation.v6_proof before
  python3 -m animation.v6_proof after
  python3 -m animation.v6_proof sheets
"""
from __future__ import annotations

import os
import sys

from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.face_v5_proof import CELLS as FACE_CELLS
from animation.hands_v5_proof import cell2d, cell3d
from character.head3d import compose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.path.join(ROOT, "output", "preview")
SIZE = (640, 640)

HAND_CELLS = [
    ("fist-dorsal", "3D FIST dorsal grip 1.0",
     lambda: cell3d(1.0)),
    ("fist-front", "3D FIST front wrap + thumb",
     lambda: cell3d(1.0, palm=True, yaw=18, pitch=6)),
    ("open-palm", "3D OPEN palm side",
     lambda: cell3d(0.05, palm=True)),
    ("open-dorsal", "3D OPEN dorsal",
     lambda: cell3d(0.05)),
    ("fist-clay", "3D FIST clay geometry",
     lambda: cell3d(1.0, palm=True, yaw=24, clay=True)),
    ("open-clay", "3D OPEN clay geometry",
     lambda: cell3d(0.05, clay=True)),
]


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v6-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in FACE_CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)
    out = os.path.join(PREVIEW, f"hands-v6-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, fn in HAND_CELLS:
        fn().save(os.path.join(out, name + ".png"))
        print(tag, "hands", name, flush=True)


def _load(kind, tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"{kind}-v6-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v6-sheet.png"),
          "XSX STUDIO FACE v6 - PROPORTIONS / SKIN / HAIR / EYES",
          "larger aperture eyes, shorter nose, wider mouth, "
          "desaturated skin, side-swept hair; clay = geometry",
          [(label, _load("face", "after", name))
           for name, label, _ in FACE_CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in FACE_CELLS:
        pairs.append((f"v5 {label}", _load("face", "before", name)))
        pairs.append((f"v6 {label}", _load("face", "after", name)))
    sheet(os.path.join(FINAL, "face-v6-before-after.png"),
          "XSX STUDIO FACE v6 - SAME-CAMERA v5 / v6",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    hpairs = []
    for name, label, _ in HAND_CELLS:
        hpairs.append((f"v5 {label}",
                       _load("hands", "before", name)))
        hpairs.append((f"v6 {label}",
                       _load("hands", "after", name)))
    sheet(os.path.join(FINAL, "hands-v6-before-after.png"),
          "XSX STUDIO HANDS v6 - SAME-CAMERA v5 / v6",
          "flattened palm loft, knuckle row, finger taper; "
          "clay = geometry only",
          hpairs, cols=4, cw=560, ch=640)
    for src in ("face-v6-sheet.png", "face-v6-before-after.png",
                "hands-v6-before-after.png"):
        img = Image.open(os.path.join(FINAL, src))
        img.resize((390, int(img.height * 390 / img.width)),
                   Image.LANCZOS).save(os.path.join(
                       PREVIEW, src.replace(".png", "-390.png")))
        print("wrote", src, flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    else:
        raise SystemExit(f"unknown command {cmd}")
