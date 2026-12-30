"""Engine v9 part A proof: hair crown masses, ear de-targeting,
nose tip domes + 2D hand dorsal planes / PIP / palm silhouette.

Same-camera before/after, adapted from animation/v8_face_proof.py.
`before` renders on the v8 checkpoint extract (copy this file
into the extract's animation/ and point XSX_PREVIEW_DIR at the
package output/preview), `after` on the live tree, then
`sheets` assembles face-v9-sheet, face-v9-before-after and
hands-v9-before-after in output/final.  Hands cells are the 2D
painter (character/hands.py, this part's scope); the 3D hand in
character/body3d.py is untouched.  No demo render.

  XSX_PREVIEW_DIR=<pkg>/output/preview python3 -m animation.v9_face_proof before
  python3 -m animation.v9_face_proof after
  python3 -m animation.v9_face_proof sheets
"""
from __future__ import annotations

import os
import sys

from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.face_v5_proof import CELLS as FACE_CELLS
from animation.hands_v5_proof import cell2d
from character.head3d import compose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)

EXTRA_FACE_CELLS = [
    ("nose-close", "NOSE close three-quarter colour",
     dict(state=compose("neutral"), yaw=34, mode="painterly",
          wardrobe="sculpt", focal_mult=3.0, center=(0.12, -0.30))),
    ("nose-profile-clay", "NOSE profile clay (tip plateau)",
     dict(state=compose("neutral"), yaw=86, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0.48, -0.42))),
    ("ear-clay", "EAR close clay profile",
     dict(state=compose("neutral"), yaw=86, mode="clay",
          wardrobe="sculpt", focal_mult=2.8, center=(-0.02, 0.02))),
    ("hair-crown", "HAIR crown three-quarter colour",
     dict(state=compose("neutral"), yaw=24, pitch=16,
          mode="painterly", wardrobe="sculpt", focal_mult=1.7,
          center=(0, 0.30))),
]
ALL_FACE_CELLS = FACE_CELLS + EXTRA_FACE_CELLS

HAND_CELLS = [
    ("fist-dorsal", "2D FIST dorsal wrap + thumb",
     lambda: cell2d("fist")),
    ("fist-palm", "2D FIST palm side",
     lambda: cell2d("fist", view="palm")),
    ("open-dorsal", "2D OPEN dorsal metacarpal planes",
     lambda: cell2d("open")),
    ("open-palm", "2D OPEN palm mounds + creases",
     lambda: cell2d("open", view="palm")),
    ("pointing", "2D POINTING folded wrap",
     lambda: cell2d("pointing")),
    ("grip-envelope", "2D GRIP envelope contact",
     lambda: cell2d("grip_envelope", envelope=True)),
    ("relaxed-dorsal", "2D RELAXED dorsal PIP planes",
     lambda: cell2d("relaxed")),
    ("relaxed-palm", "2D RELAXED palm side",
     lambda: cell2d("relaxed", view="palm")),
]


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v9-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in ALL_FACE_CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)
    out = os.path.join(PREVIEW, f"hands-v9-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, fn in HAND_CELLS:
        fn().save(os.path.join(out, name + ".png"))
        print(tag, "hands", name, flush=True)


def _load(kind, tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"{kind}-v9-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v9-sheet.png"),
          "XSX STUDIO FACE v9 - HAIR / EAR / NOSE TIP",
          "crown lock masses, de-targeted ear, twin tip domes; "
          "clay = geometry",
          [(label, _load("face", "after", name))
           for name, label, _ in ALL_FACE_CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in ALL_FACE_CELLS:
        pairs.append((f"v8 {label}", _load("face", "before", name)))
        pairs.append((f"v9 {label}", _load("face", "after", name)))
    sheet(os.path.join(FINAL, "face-v9-before-after.png"),
          "XSX STUDIO FACE v9 - SAME-CAMERA v8 / v9",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    hpairs = []
    for name, label, _ in HAND_CELLS:
        hpairs.append((f"v8 {label}",
                       _load("hands", "before", name)))
        hpairs.append((f"v9 {label}",
                       _load("hands", "after", name)))
    sheet(os.path.join(FINAL, "hands-v9-before-after.png"),
          "XSX STUDIO HANDS v9 - SAME-CAMERA v8 / v9 (2D)",
          "soft metacarpal planes, flattened PIP facets, "
          "straighter palm silhouette",
          hpairs, cols=4, cw=560, ch=640)
    for src in ("face-v9-sheet.png", "face-v9-before-after.png",
                "hands-v9-before-after.png"):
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
