"""Cycle 3 / workstream A proof: HEAD SCULPT ONLY (v7.3 candidate).

Clay-first closeups (eye / nose / mouth / hair-back / ear / neck
profile) + clay turntable cells + expressions/visemes recheck +
full-wardrobe hero check.  Renders ONLY to output/preview/
v73-head-*.png -- no output/final checkpoint is touched and
nothing is integrated into Part 1.

Run:  python3 -m animation.cycle3_head_proof
"""
from __future__ import annotations

import math
import os
from dataclasses import replace

from PIL import Image, ImageDraw, ImageFont

from character.head3d import compose, pose_character
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "output", "preview")
BG = (18, 23, 34)


def _font(size, bold=True):
    path = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    return ImageFont.truetype(path, size)


def cell(size=(560, 640), state=None, yaw=0, pitch=0, roll=0,
         mode="clay", focal_mult=1.0, center=(0, -0.30),
         wardrobe="sculpt", finish=False):
    """wardrobe: 'sculpt' = coat only (no hat/scarf hiding the
    sculpt), 'full' = detective kit as shipped, 'bare' = none."""
    p, wd = PRESETS["detective"]
    if wardrobe == "sculpt":
        wd = replace(wd, hat=False, scarf=False, coat=True)
    elif wardrobe == "bare":
        wd = replace(wd, hat=False, scarf=False, coat=False)
    st = state or compose("neutral")
    meshes = pose_character(p, wd, st, yaw, pitch, roll)
    w, h = size
    bg = Image.new("RGB", size, BG)
    img = render_meshes(meshes, size, focal=h * 1.82 * focal_mult,
                        center=center, background=bg, mode=mode)
    if finish and mode == "painterly":
        img = painterly_finish(img, grain=4.5, vignette=0.30)
    return img


def sheet(path, title, subtitle, cells, cols, cw, ch):
    rows = math.ceil(len(cells) / cols)
    header, label_h = 104, 44
    out = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                    (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 18), title, font=_font(34), fill=(240, 228, 205))
    d.text((30, 62), subtitle, font=_font(19, bold=False),
           fill=(158, 178, 205))
    for i, (label, img) in enumerate(cells):
        x = (i % cols) * cw
        y = header + (i // cols) * (ch + label_h)
        out.paste(img.resize((cw, ch), Image.LANCZOS), (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(13, 19, 33))
        d.text((x + 14, y + ch + 10), label, font=_font(21),
               fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    out.save(path)
    print("wrote", path, flush=True)
    return path


def render_clay(path):
    cw, ch = 560, 640
    cells = []
    for label, yaw in (("CLAY FRONT (no hat/scarf)", 0),
                       ("CLAY THREE-QUARTER", 38),
                       ("CLAY PROFILE", 84),
                       ("CLAY BACK", 172)):
        cells.append((label, cell((cw, ch), yaw=yaw, mode="clay",
                                  center=(0, -0.28))))
    cells.append(("CLAY PROFILE pitch +14 (nose underside)",
                  cell((cw, ch), yaw=84, pitch=14, mode="clay",
                       center=(0, -0.28))))
    cells.append(("CLAY BLINK (lids shut, no iris)",
                  cell((cw, ch), yaw=24,
                       state=compose("neutral", blink=1.0),
                       mode="clay", center=(0, -0.28))))
    return sheet(path, "XSX STUDIO v7.3 HEAD - CLAY SCULPT",
                 "coat only, no hat/scarf: geometry with nothing "
                 "hiding it | detective preset, neutral",
                 cells, cols=3, cw=cw, ch=ch)


def render_closeups(path):
    cw, ch = 560, 560
    cells = [
        ("EYE clay front", cell((cw, ch), yaw=6, mode="clay",
                                focal_mult=3.4, center=(0.30, 0.02))),
        ("EYE colour front (iris/lids/catchlight)",
         cell((cw, ch), yaw=6, mode="painterly",
              focal_mult=3.4, center=(0.30, 0.02))),
        ("NOSE clay three-quarter", cell((cw, ch), yaw=34, mode="clay",
                                         focal_mult=3.0,
                                         center=(0.12, -0.30))),
        ("NOSE+MOUTH clay profile", cell((cw, ch), yaw=86, mode="clay",
                                         focal_mult=2.6,
                                         center=(0.48, -0.42))),
        ("MOUTH clay front", cell((cw, ch), yaw=10, mode="clay",
                                  focal_mult=3.2, center=(0, -0.58))),
        ("MOUTH colour front", cell((cw, ch), yaw=10, mode="painterly",
                                    focal_mult=3.2, center=(0, -0.58))),
        ("EAR+HAIR clay profile", cell((cw, ch), yaw=86, mode="clay",
                                       focal_mult=2.8,
                                       center=(-0.02, 0.02))),
        ("HAIR BACK clay", cell((cw, ch), yaw=176, pitch=8, mode="clay",
                                focal_mult=1.5, center=(0, 0.18))),
        ("NECK/JAW clay profile", cell((cw, ch), yaw=86, mode="clay",
                                       focal_mult=1.9,
                                       center=(0.05, -1.02))),
    ]
    return sheet(path, "XSX STUDIO v7.3 HEAD - CLAY CLOSEUPS",
                 "eye / nose / mouth / ear / hair-back / neck at "
                 "inspection distance, clay first then colour",
                 cells, cols=3, cw=cw, ch=ch)


def render_expr_viseme(path):
    cw, ch = 420, 480
    cells = []
    for name in ("neutral", "determined", "angry", "grief",
                 "smile", "tired"):
        cells.append((f"EXPR {name}", cell(
            (cw, ch), yaw=22, pitch=3, mode="painterly",
            state=compose(name), focal_mult=1.35,
            center=(0, -0.22), finish=True)))
    for name in ("rest", "MBP", "A", "E", "I", "O", "U", "FV"):
        cells.append((f"VISEME {name}", cell(
            (cw, ch), yaw=16, pitch=2, mode="painterly",
            state=compose("neutral", name), focal_mult=1.7,
            center=(0, -0.38), finish=True)))
    cells.append(("SMILE + A (compose)", cell(
        (cw, ch), yaw=16, pitch=2, mode="painterly",
        state=compose("smile", "A"), focal_mult=1.7,
        center=(0, -0.38), finish=True)))
    cells.append(("CLAY VISEME O profile", cell(
        (cw, ch), yaw=86, mode="clay",
        state=compose("neutral", "O"), focal_mult=2.2,
        center=(0.42, -0.52))))
    cells.append(("CLAY VISEME A profile", cell(
        (cw, ch), yaw=86, mode="clay",
        state=compose("neutral", "A"), focal_mult=2.2,
        center=(0.42, -0.52))))
    return sheet(path, "XSX STUDIO v7.3 HEAD - EXPRESSIONS + VISEMES",
                 "recheck after sculpt: O/U rounding distinct, A "
                 "cavity open, MBP pressed, blink/expr intact",
                 cells, cols=4, cw=cw, ch=ch)


def render_hero(path):
    cw, ch = 640, 760
    cells = [
        ("FULL KIT three-quarter (determined)", cell(
            (cw, ch), yaw=32, pitch=2, mode="painterly",
            state=compose("determined"), wardrobe="full",
            center=(0, -0.34), finish=True)),
        ("FULL KIT profile (determined)", cell(
            (cw, ch), yaw=84, pitch=2, mode="painterly",
            state=compose("determined"), wardrobe="full",
            center=(0, -0.34), finish=True)),
        ("NO HAT front (neutral)", cell(
            (cw, ch), yaw=0, mode="painterly",
            state=compose("neutral"), center=(0, -0.30),
            finish=True)),
    ]
    return sheet(path, "XSX STUDIO v7.3 HEAD - HERO CHECK",
                 "sculpt under the shipped wardrobe (proof only, "
                 "not Part 1 integration)",
                 cells, cols=3, cw=cw, ch=ch)


def main():
    os.makedirs(PREVIEW, exist_ok=True)
    render_clay(os.path.join(PREVIEW, "v73-head-clay.png"))
    render_closeups(os.path.join(PREVIEW, "v73-head-closeups.png"))
    render_expr_viseme(os.path.join(
        PREVIEW, "v73-head-expressions-visemes.png"))
    render_hero(os.path.join(PREVIEW, "v73-head-hero.png"))


if __name__ == "__main__":
    main()
