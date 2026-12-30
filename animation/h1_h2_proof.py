"""H1+H2 evidence renders (GPTWeb review scope).

H2 face anatomy proofs + before/after vs v7.1 checkpoints
(checkpoints are read, never overwritten).  New outputs only:
output/final/h2-*.png.  No Part 1 integration.

Run:  python3 -m animation.h1_h2_proof
"""
from __future__ import annotations

import os

from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from character.head3d import compose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")


def _fit(path, size):
    img = Image.open(path).convert("RGB")
    img.thumbnail(size)
    out = Image.new("RGB", size, (13, 18, 30))
    out.paste(img, ((size[0] - img.width) // 2,
                    (size[1] - img.height) // 2))
    return out


def render_all(final_dir=FINAL):
    os.makedirs(final_dir, exist_ok=True)
    det = compose("determined")
    # front / three-quarter / side, colour + clay
    cw, ch = 560, 700
    cells = []
    for label, yaw in (("FRONT", 0), ("THREE-QUARTER", 38),
                       ("SIDE profile", 84)):
        cells.append((label + " colour",
                      cell((cw, ch), det, yaw=yaw, mode="painterly",
                           wardrobe="full", finish=True)))
    for label, yaw in (("FRONT", 0), ("THREE-QUARTER", 38),
                       ("SIDE profile", 84)):
        cells.append((label + " clay (geometry, no post)",
                      cell((cw, ch), det, yaw=yaw, mode="clay",
                           wardrobe="sculpt")))
    sheet(os.path.join(final_dir, "h2-face-views.png"),
          "XSX STUDIO H2 - FACE VIEWS",
          "front / three-quarter / side, colour over clay geometry",
          cells, cols=3, cw=cw, ch=ch)
    # eye + mouth closeups
    cw, ch = 640, 560
    cells = [
        ("EYE front colour", cell((cw, ch), det, yaw=8,
                                  mode="painterly", wardrobe="sculpt",
                                  focal_mult=2.6, center=(0.18, 0.02))),
        ("EYE three-quarter clay", cell((cw, ch), det, yaw=42,
                                        mode="clay", wardrobe="sculpt",
                                        focal_mult=2.6,
                                        center=(0.18, 0.02))),
        ("EYE blink clay (lids shut)", cell(
            (cw, ch), compose("neutral", blink=1.0), yaw=18, mode="clay",
            wardrobe="sculpt", focal_mult=2.6, center=(0.18, 0.02))),
        ("MOUTH front colour", cell((cw, ch), det, yaw=6,
                                    mode="painterly", wardrobe="sculpt",
                                    focal_mult=2.6,
                                    center=(0, -0.58))),
        ("MOUTH profile clay", cell((cw, ch), det, yaw=84,
                                    mode="clay", wardrobe="sculpt",
                                    focal_mult=2.6,
                                    center=(0, -0.52))),
        ("MOUTH viseme O colour", cell(
            (cw, ch), compose("neutral", "O"), yaw=14,
            mode="painterly", wardrobe="sculpt", focal_mult=2.6,
            center=(0, -0.58))),
    ]
    sheet(os.path.join(final_dir, "h2-eye-mouth-closeups.png"),
          "XSX STUDIO H2 - EYE / MOUTH CLOSEUPS",
          "embedded lips, lid-sphere = eyeball centre, curved nose",
          cells, cols=3, cw=cw, ch=ch)
    # before / after: v7.1 checkpoint renders (read-only) vs H2
    cw, ch = 640, 800
    cells = [
        ("BEFORE v7.1 hero (checkpoint)",
         _fit(os.path.join(final_dir,
                           "detective-head3d-hero-v7-1.png"),
              (cw, ch))),
        ("AFTER H2 three-quarter",
         cell((cw, ch), det, yaw=38, mode="painterly",
              wardrobe="full", finish=True)),
        ("BEFORE v7.1 mouth closeup sheet (checkpoint)",
         _fit(os.path.join(final_dir,
                           "head3d-mouth-closeup-v7-1.png"),
              (cw, ch))),
        ("AFTER H2 mouth closeup",
         cell((cw, ch), det, yaw=10, mode="painterly",
              wardrobe="sculpt", focal_mult=2.4, center=(0, -0.55))),
    ]
    sheet(os.path.join(final_dir, "h2-before-after.png"),
          "XSX STUDIO H2 - BEFORE / AFTER",
          "before = v7.1 checkpoint renders, unmodified; "
          "after = H2 same character preset",
          cells, cols=2, cw=cw, ch=ch)
    print("wrote h2-face-views.png h2-eye-mouth-closeups.png "
          "h2-before-after.png")


if __name__ == "__main__":
    render_all()
