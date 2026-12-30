"""H2 visual correction proofs (GPTWeb H2 revision scope ONLY).

Renders a fixed cell set with fixed cameras.  Run BEFORE the head3d
edit and AFTER it with different output dirs; the comparison sheet
is then assembled from identical-camera pairs, so before/after is
pixel-matched in framing, lighting and background.

  python3 -m animation.h2_revision_proof before
  python3 -m animation.h2_revision_proof after
  python3 -m animation.h2_revision_proof sheets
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

# (name, label, kwargs) -- cameras frozen for before/after parity
CELLS = [
    ("face-front-colour", "FRONT colour",
     dict(state=compose("determined"), yaw=0, mode="painterly",
          wardrobe="full", finish=True, center=(0, -0.30))),
    ("face-34-colour", "THREE-QUARTER colour",
     dict(state=compose("determined"), yaw=38, mode="painterly",
          wardrobe="full", finish=True, center=(0, -0.30))),
    ("face-profile-colour", "PROFILE colour",
     dict(state=compose("determined"), yaw=84, mode="painterly",
          wardrobe="full", finish=True, center=(0, -0.30))),
    ("face-front-clay", "FRONT clay",
     dict(state=compose("neutral"), yaw=0, mode="clay",
          wardrobe="sculpt", center=(0, -0.28))),
    ("face-34-clay", "THREE-QUARTER clay",
     dict(state=compose("neutral"), yaw=38, mode="clay",
          wardrobe="sculpt", center=(0, -0.28))),
    ("face-profile-clay", "PROFILE clay",
     dict(state=compose("neutral"), yaw=84, mode="clay",
          wardrobe="sculpt", center=(0, -0.28))),
    ("eye-open-colour", "EYE open colour",
     dict(state=compose("neutral"), yaw=8, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0.18, 0.02))),
    ("eye-half-clay", "EYE half-blink clay",
     dict(state=compose("neutral", blink=0.5), yaw=18, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0.18, 0.02))),
    ("eye-closed-clay", "EYE closed clay (blink)",
     dict(state=compose("neutral", blink=1.0), yaw=18, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0.18, 0.02))),
    ("eye-closed-colour", "EYE closed colour (blink)",
     dict(state=compose("neutral", blink=1.0), yaw=8,
          mode="painterly", wardrobe="sculpt", focal_mult=2.6,
          center=(0.18, 0.02))),
    ("mouth-rest-colour", "MOUTH rest colour",
     dict(state=compose("neutral"), yaw=6, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0, -0.55))),
    ("mouth-rest-clay", "MOUTH rest clay",
     dict(state=compose("neutral"), yaw=10, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0, -0.55))),
    ("mouth-o-colour", "MOUTH viseme O colour",
     dict(state=compose("neutral", "O"), yaw=10, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0, -0.55))),
    ("mouth-o-clay", "MOUTH viseme O clay",
     dict(state=compose("neutral", "O"), yaw=10, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0, -0.55))),
    ("mouth-u-colour", "MOUTH viseme U colour",
     dict(state=compose("neutral", "U"), yaw=10, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0, -0.55))),
    ("mouth-profile-clay", "MOUTH+NOSE profile clay",
     dict(state=compose("neutral"), yaw=86, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0.42, -0.42))),
    ("nose-profile-colour", "NOSE profile colour",
     dict(state=compose("neutral"), yaw=86, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(0.42, -0.35))),
    ("nose-34-clay", "NOSE three-quarter clay",
     dict(state=compose("neutral"), yaw=34, mode="clay",
          wardrobe="sculpt", focal_mult=3.0, center=(0.12, -0.30))),
]
SIZE = (640, 640)


def render_set(tag):
    out = os.path.join(PREVIEW, f"h2rev-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in CELLS:
        img = cell(SIZE, **kw)
        img.save(os.path.join(out, name + ".png"))
        print(tag, name, flush=True)
    return out


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"h2rev-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    cw, ch = SIZE
    # same-camera before/after pairs
    pairs = []
    for name, label, _kw in CELLS:
        pairs.append((f"BEFORE {label}", _load("before", name)))
        pairs.append((f"AFTER {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "h2rev-before-after.png"),
          "XSX STUDIO H2 REVISION - SAME-CAMERA BEFORE / AFTER",
          "identical camera, framing, lighting, background; "
          "before = pre-revision head3d, after = H2 correction",
          pairs, cols=4, cw=cw, ch=ch)
    # after-only required views
    views = [(label, _load("after", name)) for name, label, _ in CELLS
             if name.startswith("face-")]
    sheet(os.path.join(FINAL, "h2rev-face-views.png"),
          "XSX STUDIO H2 REVISION - FACE VIEWS",
          "front / three-quarter / profile, colour over clay",
          views, cols=3, cw=cw, ch=ch)
    close = [(label, _load("after", name)) for name, label, _ in CELLS
             if not name.startswith("face-")]
    sheet(os.path.join(FINAL, "h2rev-eye-mouth-closeups.png"),
          "XSX STUDIO H2 REVISION - EYE / MOUTH / NOSE CLOSEUPS",
          "blink open/half/closed, rest/O/U mouth, nose profile; "
          "clay = geometry with no post hiding it",
          close, cols=4, cw=cw, ch=ch)
    # phone-size check strip (390px wide renders of key cells)
    keys = ["face-34-colour", "eye-closed-clay", "mouth-rest-colour",
            "mouth-o-colour"]
    strip = Image.new("RGB", (390 * len(keys), 390), (8, 12, 22))
    for i, name in enumerate(keys):
        strip.paste(_load("after", name).resize((390, 390),
                                                Image.LANCZOS),
                    (i * 390, 0))
    strip.save(os.path.join(PREVIEW, "h2rev-phone390.png"))
    print("sheets done")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    else:
        raise SystemExit(f"unknown command {cmd}")
