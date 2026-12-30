"""Hands v5 proof (workstream C): fist wrap + palm anatomy,
2D painter (character/hands.py) and 3D (character/body3d.py).

Run: python3 -m animation.hands_v5_proof [before]
Default writes output/final/hands-v5-sheet.png and
hands-v5-before-after.png (before cells come from
output/preview/hands-v5-before/*.png rendered with the v4 code
via the `before` argument).  No demo render.
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from character.body3d import _envelope_grip_meshes, _hand
from character.hands import draw_envelope, draw_hand
from core.renderer import Canvas
from rendering.mesh_renderer import Mesh, painterly_finish, render_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
BEFORE = os.path.join(ROOT, "output", "preview", "hands-v5-before")
BG = (13, 18, 30)
SKIN = np.array([196, 152, 118.0])   # v6 preset skin
CW, CH = 560, 640


def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(
        f"/usr/share/fonts/truetype/dejavu/{name}", size)


# ---------------------------------------------------------------- 2D cells
def cell2d(pose, view="back", envelope=False, rotation=3):
    c = Canvas(CW, CH, ss=2, bg=BG + (255,))
    if envelope:
        draw_hand(c, (255, 330), 175, rotation=-7, pose=pose,
                  view=view, layer="behind")
        draw_envelope(c, (290, 255), 480, rotation=-6)
        draw_hand(c, (255, 330), 175, rotation=-7, pose=pose,
                  view=view, layer="front")
    else:
        draw_hand(c, (CW / 2, 470), 175, rotation=rotation,
                  pose=pose, view=view)
    return c.finish().convert("RGB")


# ---------------------------------------------------------------- 3D cells
def _rot(meshes, yaw=0.0, pitch=0.0, roll=0.0):
    def m(axis, deg):
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        if axis == "y":
            return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        if axis == "x":
            return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
        return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    r = m("z", roll) @ m("x", pitch) @ m("y", yaw)
    return [Mesh(mesh.verts @ r.T, mesh.faces, mesh.colors,
                 mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name) for mesh in meshes]


def cell3d(grip, palm=False, yaw=0.0, pitch=0.0, clay=False):
    """Free hand, fingers up.  _hand forward +z / dorsal +y, so
    pitch -78 stands it up dorsal-to-camera; palm flips yaw 180."""
    meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
                   grip=grip)
    if palm:      # pitch -78: fingers up, palm to camera
        meshes = _rot(meshes, yaw=yaw, pitch=-78 + pitch, roll=4)
    else:         # yaw 180 + pitch 78: fingers up, dorsal out
        meshes = _rot(meshes, yaw=180)
        meshes = _rot(meshes, yaw=yaw, pitch=78 + pitch, roll=-4)
    img = render_meshes(
        meshes, (CW, CH), focal=CH * 4.4, center=(0, 0.14),
        cam_dist=3.2, background=Image.new("RGB", (CW, CH), BG),
        mode="clay" if clay else "painterly")
    return painterly_finish(img, grain=3.5, vignette=0.25) \
        if not clay else img


def cell3d_grip(yaw=0.0, clay=False):
    meshes = _rot(_envelope_grip_meshes(np.zeros(3), SKIN,
                                        tightness=0.85), yaw=yaw)
    img = render_meshes(
        meshes, (CW, CH), focal=CH * 3.3, center=(0, 0.0),
        cam_dist=3.2, background=Image.new("RGB", (CW, CH), BG),
        mode="clay" if clay else "painterly")
    return painterly_finish(img, grain=3.5, vignette=0.25) \
        if not clay else img


CELLS = [
    ("2D FIST dorsal: wrap + thumb across",
     lambda: cell2d("fist")),
    ("2D FIST palm side",
     lambda: cell2d("fist", view="palm")),
    ("2D OPEN palm: mounds + creases",
     lambda: cell2d("open", view="palm")),
    ("2D OPEN dorsal close",
     lambda: cell2d("open")),
    ("2D GRIP envelope contact",
     lambda: cell2d("grip_envelope", envelope=True)),
    ("2D POINTING folded wrap",
     lambda: cell2d("pointing")),
    ("3D FIST dorsal grip 1.0",
     lambda: cell3d(1.0)),
    ("3D FIST front: wrap + thumb across",
     lambda: cell3d(1.0, palm=True, yaw=18, pitch=6)),
    ("3D OPEN palm side",
     lambda: cell3d(0.05, palm=True)),
    ("3D OPEN dorsal",
     lambda: cell3d(0.05)),
    ("3D ENVELOPE GRIP front",
     lambda: cell3d_grip()),
    ("3D FIST front clay geometry",
     lambda: cell3d(1.0, palm=True, yaw=24, clay=True)),
]


def sheet(path, title, subtitle, cells, cols=4):
    rows = math.ceil(len(cells) / cols)
    header, label_h = 104, 44
    out = Image.new("RGB", (cols * CW,
                            header + rows * (CH + label_h)),
                    (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 22), title, font=_font(34), fill=(240, 230, 210))
    d.text((28, 66), subtitle, font=_font(19, bold=False),
           fill=(150, 170, 200))
    for i, (label, img) in enumerate(cells):
        x = (i % cols) * CW
        y = header + (i // cols) * (CH + label_h)
        out.paste(img.resize((CW, CH)), (x, y))
        d.rectangle([x, y + CH, x + CW, y + CH + label_h],
                    fill=(10, 16, 28))
        d.text((x + 14, y + CH + 11), label, font=_font(19),
               fill=(235, 225, 205))
        d.rectangle([x, y, x + CW - 1, y + CH + label_h - 1],
                    outline=(38, 58, 84), width=2)
    out.save(path)
    print("wrote", path, out.size)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "before":
        os.makedirs(BEFORE, exist_ok=True)
        for i, (label, fn) in enumerate(CELLS):
            fn().save(os.path.join(BEFORE, f"{i:02d}.png"))
        print("before cells:", len(CELLS))
        return
    os.makedirs(FINAL, exist_ok=True)
    after = [(label, fn()) for label, fn in CELLS]
    sheet(os.path.join(FINAL, "hands-v5-sheet.png"),
          "XSX STUDIO HANDS v5 - FIST + PALM",
          "fist finger wrap, thumb across fingers, knuckle "
          "variation; palm mounds/creases; tapered digits, "
          "nail beds; envelope grip contact kept",
          after)
    # before/after: fist + palm + grip pairs, both engines
    pick = [0, 2, 4, 6, 8, 10]
    pairs = []
    for i in pick:
        before_path = os.path.join(BEFORE, f"{i:02d}.png")
        if os.path.exists(before_path):
            pairs.append((f"BEFORE v4 - {CELLS[i][0]}",
                          Image.open(before_path).convert("RGB")))
        pairs.append((f"AFTER v5 - {CELLS[i][0]}", after[i][1]))
    sheet(os.path.join(FINAL, "hands-v5-before-after.png"),
          "XSX STUDIO HANDS v5 - BEFORE / AFTER",
          "v4 (knuckle-ball row, oval palm, caterpillar "
          "segments) vs v5 fist wrap + palm anatomy",
          pairs, cols=4)


if __name__ == "__main__":
    main()
