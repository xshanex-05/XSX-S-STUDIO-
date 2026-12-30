"""Engine v8 part A proof: face thirds/nose/hair/ear + knuckles.

Same-camera before/after, adapted from animation/v7_proof.py.
`before` renders on the v7 checkpoint extract (copy this file
into the extract's animation/ and point XSX_PREVIEW_DIR at the
package output/preview), `after` on the live tree, then
`sheets` assembles face-v8-sheet, face-v8-before-after and
hands-v8-before-after in output/final.  No demo render.

  XSX_PREVIEW_DIR=<pkg>/output/preview python3 -m animation.v8_face_proof before
  python3 -m animation.v8_face_proof after
  python3 -m animation.v8_face_proof sheets
"""
from __future__ import annotations

import os
import sys

from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.face_v5_proof import CELLS as FACE_CELLS
from animation.hands_v5_proof import cell3d

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)

HAND_CELLS = [
    ("fist-dorsal", "3D FIST dorsal grip 1.0",
     lambda: cell3d(1.0)),
    ("fist-dorsal-3q", "3D FIST dorsal three-quarter",
     lambda: cell3d(1.0, yaw=32, pitch=-14)),
    ("fist-front", "3D FIST front wrap + thumb",
     lambda: cell3d(1.0, palm=True, yaw=18, pitch=6)),
    ("open-palm", "3D OPEN palm side",
     lambda: cell3d(0.05, palm=True)),
    ("open-dorsal", "3D OPEN dorsal",
     lambda: cell3d(0.05)),
    ("fist-clay", "3D FIST clay geometry",
     lambda: cell3d(1.0, palm=True, yaw=24, clay=True)),
    ("fist-dorsal-clay", "3D FIST dorsal clay geometry",
     lambda: cell3d(1.0, yaw=32, pitch=-14, clay=True)),
    ("open-clay", "3D OPEN clay geometry",
     lambda: cell3d(0.05, clay=True)),
]


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v8-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in FACE_CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)
    out = os.path.join(PREVIEW, f"hands-v8-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, fn in HAND_CELLS:
        fn().save(os.path.join(out, name + ".png"))
        print(tag, "hands", name, flush=True)


def _load(kind, tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"{kind}-v8-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v8-sheet.png"),
          "XSX STUDIO FACE v8 - THIRDS / NOSE / HAIR / EAR",
          "equalised thirds, curved nose profile, strand-lock "
          "fringe, deep ear; clay = geometry",
          [(label, _load("face", "after", name))
           for name, label, _ in FACE_CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in FACE_CELLS:
        pairs.append((f"v7 {label}", _load("face", "before", name)))
        pairs.append((f"v8 {label}", _load("face", "after", name)))
    sheet(os.path.join(FINAL, "face-v8-before-after.png"),
          "XSX STUDIO FACE v8 - SAME-CAMERA v7 / v8",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    hpairs = []
    for name, label, _ in HAND_CELLS:
        hpairs.append((f"v7 {label}",
                       _load("hands", "before", name)))
        hpairs.append((f"v8 {label}",
                       _load("hands", "after", name)))
    sheet(os.path.join(FINAL, "hands-v8-before-after.png"),
          "XSX STUDIO HANDS v8 - SAME-CAMERA v7 / v8",
          "elongated blended knuckles, visible metacarpal "
          "planes; clay = geometry only",
          hpairs, cols=4, cw=560, ch=640)
    for src in ("face-v8-sheet.png", "face-v8-before-after.png",
                "hands-v8-before-after.png"):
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
