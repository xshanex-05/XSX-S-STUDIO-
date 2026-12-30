#!/usr/bin/env python3
"""XSX Studio v6 -- Phase 1 face + Phase 2 hand + Phase 3 coat/scarf
+ Phase 4 painterly pipeline.

Renders:
  output/final/face-sheet-v6-r3.png        12-cell face rig sheet
  output/final/detective-face-hero-v6-r3.png  three-quarter portrait
  output/final/hand-sheet-v6.png           6-cell hand rig sheet
  output/final/detective-hand-hero-v6.png  hand gripping the envelope
  output/final/coat-scarf-sheet-v6.png     6-cell coat/scarf physics sheet
  output/final/detective-coat-hero-v6.png  upper-body character hero
  output/final/painterly-sheet-v6.png      before/after + materials
  output/final/detective-painterly-hero-v6.png  layered noir scene

Run:  cd xsx_studio && python3 main.py          (face r3 + hand + coat)
      cd xsx_studio && python3 main.py hand     (hand only)
      cd xsx_studio && python3 main.py coat     (coat/scarf only)
      cd xsx_studio && python3 main.py painterly (Phase 4 only)
      cd xsx_studio && python3 main.py walk     (Phase 5 sheets + video)
      cd xsx_studio && python3 main.py walk-sheet / envelope-sheet
      cd xsx_studio && python3 main.py film     (Phase 6 hero + test film)
      cd xsx_studio && python3 main.py film-preview  (Phase 6 QC stills)
      cd xsx_studio && python3 main.py hero6    (Phase 6 hero poster only)
      cd xsx_studio && python3 main.py v61      (v6.1 hero + excerpt film)
      cd xsx_studio && python3 main.py hero61   (v6.1 hero poster only)
      cd xsx_studio && python3 main.py v62      (v6.2 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face62   (v6.2 face closeup only)
      cd xsx_studio && python3 main.py v63      (v6.3 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face63   (v6.3 face closeup only)
      cd xsx_studio && python3 main.py v64      (v6.4 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face64   (v6.4 face closeup only)
      cd xsx_studio && python3 main.py v65      (v6.5 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face65   (v6.5 face closeup only)
      cd xsx_studio && python3 main.py hero65   (v6.5 hero poster only)
      cd xsx_studio && python3 main.py v66      (v6.6 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face66   (v6.6 face closeup only)
      cd xsx_studio && python3 main.py hero66   (v6.6 hero poster only)
      cd xsx_studio && python3 main.py v67      (v6.7 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face67   (v6.7 face closeup only)
      cd xsx_studio && python3 main.py hero67   (v6.7 hero poster only)
      cd xsx_studio && python3 main.py v68      (v6.8 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face68   (v6.8 face closeup only)
      cd xsx_studio && python3 main.py hero68   (v6.8 hero poster only)
      cd xsx_studio && python3 main.py v69      (v6.9 face closeup + hero
                                                 + full 24 s film)
      cd xsx_studio && python3 main.py face69   (v6.9 face closeup only)
      cd xsx_studio && python3 main.py hero69   (v6.9 hero poster only)
      cd xsx_studio && python3 main.py r3       (face only, suffixed)
      cd xsx_studio && python3 main.py v7       (Phase 7 GPTWeb proof
                                                 package, via core/cli)
      cd xsx_studio && python3 main.py head3d   (Phase 7 sheet + hero)
      cd xsx_studio && python3 main.py v7proof  (proof sheets + videos)
      cd xsx_studio && python3 main.py speaking (speaking proof video)
      cd xsx_studio && python3 main.py turntable (turntable video)
Everything is procedural Python/PIL geometry -- no AI images or textures.
"""
from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from character.coat import draw_character, simulate_character
from character.face_rig import PRESETS, FaceRig
from character.hands import draw_envelope, draw_hand, draw_pocket_front
from character.head import draw_head
from core.renderer import Canvas, Transform
from physics.wind import WindField

ROOT = os.path.dirname(os.path.abspath(__file__))
FINAL = os.path.join(ROOT, "output", "final")

CELLS = [
    ("FRONT / NEUTRAL", 0.0, "neutral"),
    ("THREE-QUARTER / DETERMINED", 0.55, "determined"),
    ("PROFILE / DETERMINED", 1.0, "determined"),
    ("YAW 0.80 / DETERMINED", 0.80, "determined"),
    ("THREE-QUARTER / ANGRY", 0.55, "angry"),
    ("THREE-QUARTER / GRIEF", 0.55, "grief"),
    ("THREE-QUARTER / SURPRISED", 0.55, "surprised"),
    ("THREE-QUARTER / SMILE", 0.55, "smile"),
    ("THREE-QUARTER / SHOUT", 0.55, "shout"),
    ("PROFILE / ANGRY", 1.0, "angry"),
    ("FRONT / SMILE", 0.0, "smile"),
    ("THREE-QUARTER / TIRED", 0.55, "tired"),
]


def _font(size, bold=True):
    path = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    return ImageFont.truetype(path, size)


def _backdrop(canvas, seed=3):
    """Night-city backdrop: gradient, moon glow, skyline, rain streaks."""
    canvas.vertical_gradient((10, 20, 38), (4, 8, 16))
    ss = canvas.ss
    glow = Image.new("RGBA", canvas.img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([canvas.w * ss * 0.55, -canvas.h * ss * 0.25,
                canvas.w * ss * 1.25, canvas.h * ss * 0.45],
               fill=(255, 190, 115, 52))
    gd.ellipse([-canvas.w * ss * 0.35, canvas.h * ss * 0.1,
                canvas.w * ss * 0.4, canvas.h * ss * 0.75],
               fill=(80, 170, 220, 40))
    canvas.img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(60 * ss)))
    d = canvas.draw
    r = random.Random(seed)
    x = -20
    while x < canvas.w + 20:                      # distant skyline
        bw = r.uniform(40, 95)
        bh = r.uniform(canvas.h * 0.35, canvas.h * 0.78)
        top = canvas.h - bh
        d.rectangle([x * ss, top * ss, (x + bw) * ss, canvas.h * ss],
                    fill=(9, 17, 30, 235))
        for _ in range(int(bw * bh / 2600)):
            wx, wy = x + r.uniform(6, bw - 12), top + r.uniform(14, bh - 20)
            warm = r.choice([(255, 196, 120), (170, 220, 255), (255, 220, 165)])
            d.rectangle([wx * ss, wy * ss, (wx + 5) * ss, (wy + 7) * ss],
                        fill=warm + (r.randint(70, 160),))
        x += bw + r.uniform(2, 14)
    for _ in range(90):                           # rain
        rx, ry = r.uniform(0, canvas.w), r.uniform(0, canvas.h)
        ln = r.uniform(14, 34)
        d.line([rx * ss, ry * ss, (rx - ln * 0.22) * ss, (ry + ln) * ss],
               fill=(185, 220, 240, r.randint(36, 95)), width=max(1, ss))


def render_cell(width, height, yaw, preset, seed=3):
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=seed)
    # head occupies most of the cell: hat top -0.34 .. shoulders 2.42
    scale = height / 3.05
    tr = Transform(cx=width / 2, top=height * 0.145, scale=scale, ss=2)
    draw_head(canvas, tr, FaceRig(yaw=yaw, expression=PRESETS[preset]))
    return canvas.finish()


def render_sheet(path, round_label=""):
    cols, rows = 4, 3
    cw, ch, header, label_h = 540, 700, 104, 44
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 26), "XSX STUDIO  v6  -  PHASE 1  FACE RIG" + round_label,
           font=_font(40), fill=(240, 232, 220))
    d.text((38, 72), "procedural code only  -  morph-target landmarks, "
                     "expression controls, painterly planes",
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i, (label, yaw, preset) in enumerate(CELLS):
        cell = render_cell(cw, ch, yaw, preset, seed=3 + i * 7)
        x, y = (i % cols) * cw, header + (i // cols) * (ch + label_h)
        sheet.paste(cell, (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h], fill=(10, 16, 28))
        d.text((x + 18, y + ch + 10), label, font=_font(22), fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def render_hero(path):
    img = render_cell(1080, 1350, 0.55, "determined", seed=23)
    img.save(path)
    return path


# --- Phase 2: hand rig -------------------------------------------------------
HAND_CELLS = [
    "OPEN / PALM", "RELAXED / BACK", "GRIP / ENVELOPE",
    "FIST / BACK", "POINTING / BACK", "POCKET INSERT",
]


def render_hand_cell(width, height, index, seed=3):
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=seed)
    cx = width / 2
    if index == 0:      # open palm, fingers up
        draw_hand(canvas, (cx, height * 0.66), height * 0.30,
                  rotation=-4, pose="open", view="palm")
    elif index == 1:    # relaxed dorsal
        draw_hand(canvas, (cx, height * 0.64), height * 0.30,
                  rotation=5, pose="relaxed", view="back")
    elif index == 2:    # grip envelope: behind -> envelope -> front
        # knuckle row sits just below the envelope top edge so the
        # middle/distal segments hook down the front face
        scale = height * 0.30
        origin = (cx - width * 0.04, height * 0.475)
        draw_hand(canvas, origin, scale, rotation=-7,
                  pose="grip_envelope", view="back", layer="behind")
        draw_envelope(canvas, (cx + width * 0.02, height * 0.335),
                      width * 0.86, rotation=-6)
        draw_hand(canvas, origin, scale, rotation=-7,
                  pose="grip_envelope", view="back", layer="front")
    elif index == 3:    # fist
        draw_hand(canvas, (cx, height * 0.62), height * 0.32,
                  rotation=-3, pose="fist", view="back")
    elif index == 4:    # pointing
        draw_hand(canvas, (cx, height * 0.68), height * 0.30,
                  rotation=4, pose="pointing", view="back")
    else:               # pocket insertion: fingers down into coat pocket
        scale = height * 0.285
        draw_hand(canvas, (cx, height * 0.355), scale, rotation=176,
                  pose="pocket", view="back")
        draw_pocket_front(canvas, (cx, height * 0.83), width * 0.54,
                          rotation=-2)
    return canvas.finish()


def render_hand_sheet(path):
    cols, rows = 3, 2
    cw, ch, header, label_h = 720, 760, 104, 44
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 26), "XSX STUDIO  v6  -  PHASE 2  HAND RIG",
           font=_font(40), fill=(240, 232, 220))
    d.text((38, 72), "procedural code only  -  palm planes, 4 fingers x 3 "
                     "phalanges, opposed thumb, joint curl projection",
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i, label in enumerate(HAND_CELLS):
        cell = render_hand_cell(cw, ch, i, seed=11 + i * 13)
        x, y = (i % cols) * cw, header + (i // cols) * (ch + label_h)
        sheet.paste(cell, (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h], fill=(10, 16, 28))
        d.text((x + 18, y + ch + 10), label, font=_font(22),
               fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def render_hand_hero(path):
    width, height = 1080, 1350
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=31)
    scale = height * 0.335
    origin = (width * 0.44, height * 0.52)
    draw_hand(canvas, origin, scale, rotation=-9,
              pose="grip_envelope", view="back", layer="behind")
    draw_envelope(canvas, (width * 0.52, height * 0.345),
                  width * 0.88, rotation=-6)
    draw_hand(canvas, origin, scale, rotation=-9,
              pose="grip_envelope", view="back", layer="front")
    canvas.finish().save(path)
    return path


# --- Phase 3: coat / scarf physics -------------------------------------------
# (label, wind, walk_phase) -- each cell is a fresh 2.6 s cloth simulation
COAT_CELLS = [
    ("STILL AIR", WindField.calm(), None),
    ("WIND FROM LEFT", WindField.from_left(4.4, seed=7), None),
    ("WIND FROM RIGHT", WindField.from_right(4.4, seed=13), None),
    ("WALK SWAY A", WindField.from_left(1.1, seed=19), 0.7),
    ("WALK SWAY B", WindField.from_left(1.1, seed=23), 2.5),
    ("POCKET / HAND CLOSEUP", WindField.from_left(1.6, seed=29), 1.6),
]


def render_coat_cell(width, height, wind, walk_phase, seed=3,
                     closeup=False):
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=seed)
    coat = simulate_character(wind=wind, walk_phase=walk_phase)
    if closeup:
        # waist-to-hem crop: belt, pocket hand, envelope grip, hem folds
        scale = height / 2.15
        tr = Transform(cx=width * 0.47, top=-height * 1.50,
                       scale=scale, ss=2)
    else:
        # hat top -0.34 .. shoes 6.25
        scale = height / 6.85
        tr = Transform(cx=width / 2, top=height * 0.055,
                       scale=scale, ss=2)
    draw_character(canvas, tr, coat)
    # wet-street reflection smear under the shoes
    if not closeup:
        from PIL import ImageFilter as _F
        img = canvas.finish()
        strip = img.crop((0, int(height * 0.90), width, height))
        strip = strip.resize((width, max(8, height // 14))).filter(
            _F.GaussianBlur(6))
        img.paste(strip, (0, int(height * 0.965)))
        return img
    return canvas.finish()


def render_coat_sheet(path):
    cols, rows = 3, 2
    cw, ch, header, label_h = 720, 900, 104, 44
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 26), "XSX STUDIO  v6  -  PHASE 3  COAT / SCARF PHYSICS",
           font=_font(38), fill=(240, 232, 220))
    d.text((38, 72), "verlet cloth grid + scarf chains  -  wind gusts, "
                     "gravity, body collision, walk-sway lag",
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i, (label, wind, phase) in enumerate(COAT_CELLS):
        cell = render_coat_cell(cw, ch, wind, phase, seed=17 + i * 11,
                                closeup=(i == 5))
        x, y = (i % cols) * cw, header + (i // cols) * (ch + label_h)
        sheet.paste(cell, (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(10, 16, 28))
        d.text((x + 18, y + ch + 10), label, font=_font(22),
               fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def render_coat_hero(path):
    # upper-body hero (hat to hem): at full-body scale the face-rig head
    # proportions read bobblehead; the sheet cells show legs/walk
    width, height = 1080, 1600
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=37)
    coat = simulate_character(wind=WindField.from_left(2.6, seed=7),
                              walk_phase=0.9)
    scale = height / 5.95
    tr = Transform(cx=width / 2, top=height * 0.045, scale=scale, ss=2)
    draw_character(canvas, tr, coat)
    canvas.finish().save(path)
    return path


def render_face_closeup_v62(path, version="v6.2",
                            subtitle="profile planes, ear anatomy, "
                                     "side-hair clumps  -  "
                                     "procedural code only"):
    """v6.2 face closeup sheet: profile / three-quarter x expressions,
    head large enough that planes, ear and hair construction are
    actually inspectable (the Phase 1 sheet cells are too small)."""
    cells = [("PROFILE / DETERMINED", 1.0, "determined"),
             ("THREE-QUARTER / DETERMINED", 0.55, "determined"),
             ("PROFILE / ANGRY", 1.0, "angry"),
             ("THREE-QUARTER / GRIEF", 0.55, "grief"),
             ("PROFILE / TIRED", 1.0, "tired"),
             ("THREE-QUARTER / SMILE", 0.55, "smile")]
    cols, rows = 3, 2
    cw, ch, header, label_h = 720, 860, 104, 44
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 26), f"XSX STUDIO  {version}  -  FACE CLOSEUP",
           font=_font(40), fill=(240, 232, 220))
    d.text((38, 72), subtitle,
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i, (label, yaw, preset) in enumerate(cells):
        canvas = Canvas(cw, ch, ss=2)
        _backdrop(canvas, seed=101 + i * 7)
        tr = Transform(cx=cw * 0.48, top=ch * 0.10, scale=ch / 2.72, ss=2)
        draw_head(canvas, tr, FaceRig(yaw=yaw, expression=PRESETS[preset]))
        x, y = (i % cols) * cw, header + (i // cols) * (ch + label_h)
        sheet.paste(canvas.finish(), (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(10, 16, 28))
        d.text((x + 18, y + ch + 10), label, font=_font(22),
               fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def main():
    # Revision rounds: `python3 main.py r1|r2|r3` writes suffixed outputs
    # so each round stays comparable; bare `python3 main.py` reproduces
    # the latest round (r3).  Original v6 outputs are never overwritten.
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(FINAL, exist_ok=True)
    # Phase 7+ commands dispatch through core/cli.py so this legacy
    # v6 script does not grow into a larger monolith (GPTWeb).
    from core.cli import run_phase7
    if run_phase7(arg, FINAL):
        return
    if arg == "face62":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-2.png")))
        return
    if arg == "face63":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-3.png"), version="v6.3",
            subtitle="sloped forehead profile, rounded nose, soft cheek "
                     "planes, irregular hair masses  -  procedural only"))
        return
    if arg == "face69":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-9.png"), version="v6.9",
            subtitle="asymmetric diagonal scarf wrap, hair value "
                     "bands  -  procedural only"))
        return
    if arg == "face68":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-8.png"), version="v6.8",
            subtitle="wrap-over scarf flap, upper hair locks  -  "
                     "procedural only"))
        return
    if arg == "face67":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-7.png"), version="v6.7",
            subtitle="scarf under chin, lock hair, no rim arcs  -  "
                     "procedural only"))
        return
    if arg == "face66":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-6.png"), version="v6.6",
            subtitle="soft scarf cloth, helix ear, warm hair mass  -  "
                     "procedural only"))
        return
    if arg == "face65":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-5.png"), version="v6.5",
            subtitle="crossing scarf bands, seated ear, soft nape  -  "
                     "procedural only"))
        return
    if arg == "face64":
        print("wrote", render_face_closeup_v62(
            os.path.join(FINAL, "face-closeup-v6-4.png"), version="v6.4",
            subtitle="strand hair, seated ear, tapered lips  -  "
                     "procedural only"))
        return
    if arg in ("film", "film-preview", "hero6", "v61", "hero61", "v62",
               "v63", "v64", "hero64", "v65", "hero65", "v66", "hero66",
               "v67", "hero67", "v68", "hero68", "v69", "hero69"):
        from animation.film import render_film, render_hero, render_preview
        if arg in ("v69", "hero69"):
            # v6.9 round: face closeup + hero poster + FULL film
            if arg == "v69":
                print("wrote", render_face_closeup_v62(
                    os.path.join(FINAL, "face-closeup-v6-9.png"),
                    version="v6.9",
                    subtitle="asymmetric diagonal scarf wrap, hair "
                             "value bands  -  procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-9-hero.png")))
            if arg == "v69":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-9-test-film.mp4"),
                    excerpt=False))
            return
        if arg in ("v68", "hero68"):
            # v6.8 round: face closeup + hero poster + FULL film
            if arg == "v68":
                print("wrote", render_face_closeup_v62(
                    os.path.join(FINAL, "face-closeup-v6-8.png"),
                    version="v6.8",
                    subtitle="wrap-over scarf flap, upper hair "
                             "locks  -  procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-8-hero.png")))
            if arg == "v68":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-8-test-film.mp4"),
                    excerpt=False))
            return
        if arg in ("v67", "hero67"):
            # v6.7 round: face closeup + hero poster + FULL film
            if arg == "v67":
                print("wrote", render_face_closeup_v62(
                    os.path.join(FINAL, "face-closeup-v6-7.png"),
                    version="v6.7",
                    subtitle="scarf under chin, lock hair, no rim "
                             "arcs  -  procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-7-hero.png")))
            if arg == "v67":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-7-test-film.mp4"),
                    excerpt=False))
            return
        if arg in ("v66", "hero66"):
            # v6.6 round: face closeup + hero poster + FULL film
            if arg == "v66":
                print("wrote", render_face_closeup_v62(
                    os.path.join(FINAL, "face-closeup-v6-6.png"),
                    version="v6.6",
                    subtitle="soft scarf cloth, helix ear, warm hair "
                             "mass  -  procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-6-hero.png")))
            if arg == "v66":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-6-test-film.mp4"),
                    excerpt=False))
            return
        if arg in ("v65", "hero65"):
            # v6.5 round: face closeup + hero poster + FULL film
            if arg == "v65":
                print("wrote", render_face_closeup_v62(
                    os.path.join(FINAL, "face-closeup-v6-5.png"),
                    version="v6.5",
                    subtitle="crossing scarf bands, seated ear, soft "
                             "nape  -  procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-5-hero.png")))
            if arg == "v65":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-5-test-film.mp4"),
                    excerpt=False))
            return
        if arg in ("v64", "hero64"):
            # v6.4 round: face closeup + hero poster + FULL film
            if arg == "v64":
                print("wrote", render_face_closeup_v62(
                    os.path.join(FINAL, "face-closeup-v6-4.png"),
                    version="v6.4",
                    subtitle="strand hair, seated ear, tapered lips  -  "
                             "procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-4-hero.png")))
            if arg == "v64":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-4-test-film.mp4"),
                    excerpt=False))
            return
        if arg == "v63":
            # v6.3 round: face closeup + hero poster + FULL film
            print("wrote", render_face_closeup_v62(
                os.path.join(FINAL, "face-closeup-v6-3.png"),
                version="v6.3",
                subtitle="sloped forehead profile, rounded nose, soft "
                         "cheek planes, irregular hair masses  -  "
                         "procedural only"))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-3-hero.png")))
            print("wrote", render_film(
                os.path.join(FINAL, "xsx-studio-v6-3-test-film.mp4"),
                excerpt=False))
            return
        if arg == "v62":
            # v6.2 round: face closeup sheet + hero poster + FULL film
            print("wrote", render_face_closeup_v62(
                os.path.join(FINAL, "face-closeup-v6-2.png")))
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-2-hero.png")))
            print("wrote", render_film(
                os.path.join(FINAL, "xsx-studio-v6-2-test-film.mp4"),
                excerpt=False))
            return
        if arg in ("v61", "hero61"):
            # v6.1 improvement round: hero poster + 11.5 s excerpt film
            print("wrote", render_hero(os.path.join(
                FINAL, "detective-v6-1-hero.png")))
            if arg == "v61":
                print("wrote", render_film(
                    os.path.join(FINAL, "xsx-studio-v6-1-test-film.mp4"),
                    excerpt=True))
            return
        if arg == "film-preview":
            for p in render_preview(os.path.join(ROOT, "output",
                                                 "preview")):
                print("wrote", p)
            return
        print("wrote", render_hero(os.path.join(
            FINAL, "detective-v6-hero.png")))
        if arg == "film":
            print("wrote", render_film(os.path.join(
                FINAL, "xsx-studio-v6-test-film.mp4")))
        return
    if arg in ("walk", "walk-sheet", "envelope-sheet"):
        if arg != "envelope-sheet":
            print("wrote", render_walk_sheet(
                os.path.join(FINAL, "walk-sheet-v6.png")))
        if arg != "walk-sheet":
            print("wrote", render_envelope_sheet(
                os.path.join(FINAL, "envelope-sheet-v6.png")))
        if arg == "walk":
            print("wrote", render_walk_video(
                os.path.join(FINAL, "detective-walk-v6.mp4")))
        return
    if arg == "painterly":
        import time
        t0 = time.time()
        after = render_painterly_scene()
        print(f"painterly scene {time.time() - t0:.1f}s")
        after.save(os.path.join(FINAL, "detective-painterly-hero-v6.png"))
        print("wrote", os.path.join(FINAL, "detective-painterly-hero-v6.png"))
        print("wrote", render_painterly_sheet(
            os.path.join(FINAL, "painterly-sheet-v6.png"), after=after))
        return
    if arg == "coat":
        print("wrote", render_coat_sheet(
            os.path.join(FINAL, "coat-scarf-sheet-v6.png")))
        print("wrote", render_coat_hero(
            os.path.join(FINAL, "detective-coat-hero-v6.png")))
        return
    if arg != "hand":
        suffix = "r3" if arg == "all" else arg
        sheet = render_sheet(os.path.join(FINAL, f"face-sheet-v6-{suffix}.png"),
                             round_label=f"  {suffix.upper()}")
        hero = render_hero(os.path.join(
            FINAL, f"detective-face-hero-v6-{suffix}.png"))
        print("wrote", sheet)
        print("wrote", hero)
    if arg in ("all", "hand"):
        print("wrote", render_hand_sheet(
            os.path.join(FINAL, "hand-sheet-v6.png")))
        print("wrote", render_hand_hero(
            os.path.join(FINAL, "detective-hand-hero-v6.png")))
    if arg == "all":
        print("wrote", render_coat_sheet(
            os.path.join(FINAL, "coat-scarf-sheet-v6.png")))
        print("wrote", render_coat_hero(
            os.path.join(FINAL, "detective-coat-hero-v6.png")))
        after = render_painterly_scene()
        after.save(os.path.join(FINAL, "detective-painterly-hero-v6.png"))
        print("wrote", os.path.join(FINAL, "detective-painterly-hero-v6.png"))
        print("wrote", render_painterly_sheet(
            os.path.join(FINAL, "painterly-sheet-v6.png"), after=after))
        print("wrote", render_walk_sheet(
            os.path.join(FINAL, "walk-sheet-v6.png")))
        print("wrote", render_envelope_sheet(
            os.path.join(FINAL, "envelope-sheet-v6.png")))




# --- Phase 4: painterly rendering pipeline -----------------------------------
# Same character, same framing as the Phase 3 coat hero, rebuilt as a
# depth-layered scene: far city (fogged, blurred, neon) -> mid street
# (lamp, near silhouettes) -> character (sharp, found edges) ->
# foreground rain (out of focus).  Then atmosphere, wet-street
# reflection, highlight bloom, split-tone grade and the subtle print
# finish (shadow halftone + grain + vignette).  Ambient motion (rain
# phase, lamp breath, neon flicker) is sampled from the timeline, so
# the hero is one moment of a living scene.

def _finish_alpha(canvas):
    """Downsample an RGBA canvas without dark fringing: resize in
    premultiplied space, then un-premultiply."""
    import numpy as np
    a = np.asarray(canvas.img).astype(np.float32)
    alpha = a[..., 3:4] / 255.0
    prem = np.concatenate([a[..., :3] * alpha, a[..., 3:4]], axis=2)
    small = Image.fromarray(np.clip(prem, 0, 255).astype("uint8"), "RGBA")
    small = small.resize((canvas.w, canvas.h), Image.LANCZOS)
    b = np.asarray(small).astype(np.float32)
    al = np.maximum(b[..., 3:4] / 255.0, 1e-4)
    rgb = np.where(b[..., 3:4] > 2, b[..., :3] / al, 0)
    out = np.concatenate([np.clip(rgb, 0, 255), b[..., 3:4]], axis=2)
    return Image.fromarray(out.astype("uint8"), "RGBA")


def _far_city_layer(width, height, lamp_breath, neon):
    from rendering.compositing import neon_sign
    img = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    d = ImageDraw.Draw(img, "RGBA")
    # night sky gradient
    for y in range(0, height, 4):
        f = y / height
        col = (int(13 + 6 * f), int(24 + 4 * f), int(44 - 16 * f))
        d.rectangle([0, y, width, y + 4], fill=col + (255,))
    # amber lamp glow, screen right (the key light source, in-scene)
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    r = int(width * 0.62 * lamp_breath)
    gd.ellipse([width * 1.02 - r, height * 0.16 - r,
                width * 1.02 + r, height * 0.16 + r],
               fill=(255, 186, 112, int(50 * lamp_breath)))
    gd.ellipse([-width * 0.42, height * 0.05,
                width * 0.30, height * 0.62],
               fill=(72, 160, 214, 42))          # cyan city wash, left
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(90)))
    d = ImageDraw.Draw(img, "RGBA")
    # far skyline, low contrast (fog will take more)
    r = random.Random(53)
    x = -30
    while x < width + 30:
        bw = r.uniform(56, 128)
        bh = r.uniform(height * 0.34, height * 0.72)
        top = height * 0.94 - bh
        d.rectangle([x, top, x + bw, height], fill=(14, 24, 42, 255))
        for _ in range(int(bw * bh / 5200)):
            wx, wy = x + r.uniform(8, bw - 16), top + r.uniform(16, bh - 24)
            warm = r.choice([(255, 198, 124), (168, 218, 255),
                             (255, 222, 168)])
            d.rectangle([wx, wy, wx + 6, wy + 8],
                        fill=warm + (r.randint(60, 150),))
        x += bw + r.uniform(3, 18)
    # neon signs at the frame edges, clear of the character
    img.alpha_composite(neon_sign(width, height, "HOTEL",
                                  (width * 0.085, height * 0.34), 54,
                                  (255, 176, 92), intensity=neon,
                                  vertical=True))
    img.alpha_composite(neon_sign(width, height, "BAR",
                                  (width * 0.855, height * 0.145), 46,
                                  (110, 212, 255),
                                  intensity=0.85 * neon))
    return img


def _mid_street_layer(width, height, lamp_breath):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    # near building silhouettes framing the edges (darker, sharper)
    d.rectangle([0, height * 0.46, width * 0.115, height],
                fill=(7, 13, 25, 255))
    d.rectangle([width * 0.905, height * 0.40, width, height],
                fill=(7, 13, 25, 255))
    r = random.Random(71)
    for bx0, bx1 in ((0, width * 0.115), (width * 0.905, width)):
        for _ in range(26):
            wx = r.uniform(bx0 + 10, bx1 - 20)
            wy = r.uniform(height * 0.48, height * 0.92)
            warm = r.choice([(255, 198, 124), (168, 218, 255)])
            d.rectangle([wx, wy, wx + 7, wy + 9],
                        fill=warm + (r.randint(70, 170),))
    # street: dark wet asphalt from the horizon down
    horizon = int(height * 0.905)
    for y in range(horizon, height, 3):
        f = (y - horizon) / max(height - horizon, 1)
        col = (int(10 - 4 * f), int(16 - 6 * f), int(28 - 10 * f))
        d.rectangle([0, y, width, y + 3], fill=col + (255,))
    # street lamp, right edge: post, arm, glowing head, light cone
    lx = width * 0.935
    d.line([lx, height * 0.905, lx, height * 0.235],
           fill=(10, 16, 28, 255), width=9)
    d.line([lx, height * 0.235, lx - width * 0.075, height * 0.225],
           fill=(10, 16, 28, 255), width=8)
    hx, hy = lx - width * 0.085, height * 0.235
    cone = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cone)
    cd.polygon([(hx, hy), (hx - width * 0.30, height * 0.93),
                (hx + width * 0.16, height * 0.93)],
               fill=(255, 196, 128, int(26 * lamp_breath)))
    img.alpha_composite(cone.filter(ImageFilter.GaussianBlur(36)))
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for rad, alpha in ((64, 70), (34, 120), (15, 235)):
        gd.ellipse([hx - rad, hy - rad, hx + rad, hy + rad],
                   fill=(255, 205, 140, int(alpha * lamp_breath)))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(img, "RGBA")
    d.line([lx, height * 0.905, lx, height * 0.235],
           fill=(6, 10, 20, 255), width=10)
    d.line([lx, height * 0.235, hx, hy - 14],
           fill=(6, 10, 20, 255), width=9)
    d.polygon([(hx - 26, hy - 12), (hx + 26, hy - 12), (hx + 13, hy - 30),
               (hx - 13, hy - 30)], fill=(6, 10, 20, 255))
    d.ellipse([hx - 9, hy - 9, hx + 9, hy + 9],
              fill=(255, 232, 190, 255))
    return img


def render_painterly_scene(width=1080, height=1600, t=1.18,
                           finish=True):
    """Phase 4 hero scene.  finish=False returns the layered composite
    before atmosphere/bloom/grade/print (for pipeline comparison)."""
    from core.camera import Camera
    from core.color_pipeline import grade_image
    from core.layer_manager import LayerManager
    from core.timeline import noir_scene_timeline
    from rendering.compositing import (atmosphere, foreground_rain,
                                       highlight_bloom, wet_reflection)
    from rendering.halftone import print_finish

    tl = noir_scene_timeline()
    rain_phase = tl.sample("rain_phase", t)
    lamp = tl.sample("lamp_breath", t)
    neon = tl.sample("neon_flicker", t)

    layers = LayerManager(width, height)
    layers.add("far city + neon", _far_city_layer(width, height, lamp, neon),
               depth=0.0, blur=2.6)
    layers.add("mid street + lamp",
               _mid_street_layer(width, height, lamp),
               depth=0.35, blur=1.1)

    # character on transparency, sharp (found edges against lost bg)
    canvas = Canvas(width, height, ss=2, bg=(0, 0, 0, 0))
    coat = simulate_character(wind=WindField.from_left(2.6, seed=7),
                              walk_phase=0.9)
    tr = Camera.upper_body(ss=2).transform(width, height)
    draw_character(canvas, tr, coat)
    # Phase 4 contact/edge pass on the character layer: AO where chin
    # meets scarf, envelope cast shadow on the coat, lost-and-found
    # broken strokes on the coat silhouette, falloff edge light down
    # the scarf tail -- edges dissolve and return instead of outlining
    from rendering import shadows
    from rendering.lighting import LightRig
    from rendering.painterly import broken_edge_strokes
    sway, bob = coat.sway_x, coat.bob_y
    shadows.ao_blob(canvas, tr, (sway, 2.04 + bob), 0.44, 0.13,
                    alpha=52, blur=9.0, colour=(40, 6, 12))
    shadows.cast_shadow(
        canvas, tr,
        [(0.52 + sway, 4.02 + bob), (1.42 + sway, 3.90 + bob),
         (1.46 + sway, 4.08 + bob), (0.58 + sway, 4.22 + bob)],
        throw=(-0.05, 0.05), alpha=64, blur=10.0)
    broken_edge_strokes(
        canvas, tr,
        [(-0.94 + sway, 2.55 + bob), (-1.01 + sway, 3.45 + bob),
         (-0.93 + sway, 4.40 + bob), (-0.88 + sway, 5.02 + bob)],
        (120, 205, 245), seed=13, count=30, alpha=(26, 72))
    broken_edge_strokes(
        canvas, tr,
        [(0.94 + sway, 3.80 + bob), (0.96 + sway, 4.55 + bob),
         (0.90 + sway, 5.02 + bob)],
        (255, 196, 132), seed=21, count=20, alpha=(24, 64))
    LightRig().edge_light_path(
        canvas, tr,
        [(0.50 + sway, 2.55 + bob), (0.68 + sway, 3.25 + bob),
         (0.84 + sway, 3.92 + bob)],
        side="key", width=0.009, alpha=74)
    layers.add("character", _finish_alpha(canvas), depth=0.65)

    layers.add("foreground rain",
               foreground_rain(width, height, phase=rain_phase, seed=7),
               depth=1.0, opacity=0.92)
    img = layers.composite()
    if not finish:
        return img
    img = atmosphere(img, amount=0.21, horizon_frac=0.70)
    img = wet_reflection(img, horizon_frac=0.92, strength=0.26)
    img = highlight_bloom(img, threshold=0.58, radius=15, strength=0.46)
    img = grade_image(img, contrast=1.09, warm_highlights=0.12)
    img = print_finish(img, seed=7, halftone=0.13, grain_amount=3.8, vignette_strength=0.30)
    return img


def render_before_scene(width=1080, height=1600):
    """Phase 3 look, same framing: flat backdrop + character, no
    pipeline.  The honest 'before' for the comparison sheet."""
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=37)
    coat = simulate_character(wind=WindField.from_left(2.6, seed=7),
                              walk_phase=0.9)
    scale = height / 5.95
    tr = Transform(cx=width / 2, top=height * 0.045, scale=scale, ss=2)
    draw_character(canvas, tr, coat)
    return canvas.finish()


def _material_swatch(material, width=272, height=150):
    """One material proof tile: albedo gradient + its own brush +
    specular glint scaled by the material's specular value."""
    from rendering.lighting import LightRig
    canvas = Canvas(width, height, ss=2)
    canvas.vertical_gradient(material.albedo, material.shadow)
    tr = Transform(cx=0, top=0, scale=width / 2.0, ss=2)
    mask = canvas.mask_of(tr, [(0, 0), (2, 0), (2, height / (width / 2)),
                               (0, height / (width / 2))])
    angle = {"skin": 0.35, "coat wool": 1.42, "scarf silk": 0.72,
             "envelope paper": 0.04, "brass": 0.5,
             "hat felt": 0.2}[material.name]
    from rendering.painterly import brush_zones
    hh = height / (width / 2)
    brush_zones(canvas, tr, mask, [
        (material, (0, 0, 2, hh * 0.58), angle, 110, 17),
        (material, (0, hh * 0.42, 2, hh), angle + 0.22, 110, 29),
    ])
    LightRig().selective_highlight(
        canvas, tr, (1.42, height / width * 0.60), 0.52, 0.10,
        material=material, alpha=82, blur=6.0, mask=mask)
    return canvas.finish()


def render_painterly_sheet(path, before=None, after=None):
    from rendering.materials import MATERIALS
    before = before or render_before_scene()
    after = after or render_painterly_scene()
    header, label_h, strip_h = 104, 46, 252
    cell_w, cell_h = 864, 1080          # top crop of the 1080x1600 hero
    sheet_w = cell_w * 2
    sheet = Image.new("RGB", (sheet_w, header + cell_h + label_h + strip_h),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 24), "XSX STUDIO  v6  -  PHASE 4  PAINTERLY PIPELINE",
           font=_font(38), fill=(240, 232, 220))
    d.text((38, 70), "depth layers, materials, atmosphere, bloom, grade, "
                     "shadow halftone + grain  -  same character, same frame",
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i, (img, label) in enumerate((
            (before, "BEFORE  -  PHASE 3 FLAT BACKDROP"),
            (after, "AFTER  -  PHASE 4 PIPELINE"))):
        crop = img.crop((0, 0, 1080, 1350)).resize(
            (cell_w, cell_h), Image.LANCZOS)
        x = i * cell_w
        sheet.paste(crop, (x, header))
        d.rectangle([x, header + cell_h, x + cell_w,
                     header + cell_h + label_h], fill=(10, 16, 28))
        d.text((x + 18, header + cell_h + 11), label, font=_font(22),
               fill=(235, 220, 200))
        d.rectangle([x, header, x + cell_w - 1,
                     header + cell_h + label_h - 1],
                    outline=(38, 56, 80), width=2)
    # material proof strip
    sy = header + cell_h + label_h
    d.text((36, sy + 14), "MATERIALS  -  each surface takes its own brush",
           font=_font(22), fill=(235, 220, 200))
    sw = sheet_w // len(MATERIALS)
    for i, material in enumerate(MATERIALS):
        tile = _material_swatch(material, width=sw - 16, height=150)
        x = i * sw + 8
        sheet.paste(tile, (x, sy + 54))
        d.rectangle([x, sy + 54, x + sw - 17, sy + 203],
                    outline=(38, 56, 80), width=2)
        d.text((x + 4, sy + 212), material.name.upper(), font=_font(19),
               fill=(200, 214, 230))
    sheet.save(path)
    return path


def render_painterly_hero(path):
    render_painterly_scene().save(path)
    return path


# --- Phase 5: walk cycle + envelope interaction ------------------------------
# Full-body figure at ~7.3 heads (character/skeleton.py): the Phase 1
# head rig drawn at head-unit scale, skeleton/IK limbs, verlet scarf +
# coat hem stepped across frames, profile grip on the envelope, then
# the pocket performance.  Sheets prove the poses; the video proves
# the motion (stance feet travel backward at street-scroll speed).

def _street_cell(width, height, seed=3, ground_frac=0.917):
    canvas = Canvas(width, height, ss=2)
    _backdrop(canvas, seed=seed)
    d = canvas.draw
    ss = canvas.ss
    # depth veil: city windows sit back, the figure reads first
    d.rectangle([0, 0, width * ss, height * ss], fill=(5, 9, 17, 16))
    gy = height * ground_frac
    d.rectangle([0, gy * ss, width * ss, height * ss], fill=(7, 12, 22, 255))
    d.line([0, gy * ss, width * ss, gy * ss],
           fill=(255, 196, 128, 70), width=2 * ss)
    r = random.Random(seed * 31)
    for _ in range(46):     # broken wet-street streaks
        x = r.uniform(0, width)
        y = gy + r.uniform(4, height - gy - 6)
        ln = r.uniform(14, 64) * (0.5 + (y - gy) / max(height - gy, 1))
        col = r.choice([(255, 196, 128), (110, 210, 255), (196, 60, 72)])
        d.line([x * ss, y * ss, (x + ln) * ss, y * ss],
               fill=col + (r.randint(26, 84),), width=max(1, ss))
    return canvas


def render_walk_cell(width, height, phase, seed=3):
    from animation.head_motion import head_state
    from animation.walk_cycle import walk_pose
    from character.body import WalkCloth, draw_body, draw_shadow
    cloth = WalkCloth()
    cloth.warm_up(lambda f: walk_pose(phase - 0.74 * (1 - f)), seconds=1.4)
    pose = walk_pose(phase)
    canvas = _street_cell(width, height, seed=seed)
    tr = Transform(cx=width * 0.46, top=height * 0.034,
                   scale=height / 8.26, ss=2)
    draw_shadow(canvas, tr, pose)
    draw_body(canvas, tr, pose, cloth,
              head_state(phase * 1.9, walk_phase=phase))
    return canvas.finish()


def render_walk_sheet(path):
    from animation.walk_cycle import PHASE_NAMES
    cols, rows = 4, 2
    cw, ch, header, label_h = 540, 760, 104, 44
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 26), "XSX STUDIO  v6  -  PHASE 5  WALK CYCLE",
           font=_font(40), fill=(240, 232, 220))
    d.text((38, 72), "7.3-head full body  -  contact/down/passing/up, "
                     "IK knees, counter-rotation, verlet scarf + coat hem",
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i in range(8):
        phase = i / 8
        cell = render_walk_cell(cw, ch, phase, seed=41 + i * 7)
        x, y = (i % cols) * cw, header + (i // cols) * (ch + label_h)
        sheet.paste(cell, (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(10, 16, 28))
        d.text((x + 18, y + ch + 10),
               f"{i + 1}  {PHASE_NAMES[i]}  {phase:.3f}",
               font=_font(22), fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def render_envelope_cell(width, height, u, seed=3):
    from animation.envelope_action import envelope_state
    from animation.head_motion import head_state
    from animation.walk_cycle import standing_pose
    from character.body import WalkCloth, draw_body
    cloth = WalkCloth()
    cloth.warm_up(lambda f: standing_pose(), seconds=0.9)
    pose = standing_pose()
    canvas = _street_cell(width, height, seed=seed, ground_frac=0.985)
    # waist closeup: pocket + hand + letter large, coat fills the frame
    tr = Transform(cx=width * 0.44, top=-height * 0.60,
                   scale=height / 3.45, ss=2)
    draw_body(canvas, tr, pose, cloth,
              head_state(8.0, amplitude=0.0, gaze_down=1.0),
              env=envelope_state(u))
    return canvas.finish()


def render_envelope_sheet(path):
    from animation.envelope_action import STAGES
    cols, rows = 3, 2
    cw, ch, header, label_h = 720, 760, 104, 44
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (6, 10, 18))
    d = ImageDraw.Draw(sheet)
    d.text((36, 26), "XSX STUDIO  v6  -  PHASE 5  ENVELOPE ACTION",
           font=_font(38), fill=(240, 232, 220))
    d.text((38, 72), "grip, lift, fingers adjust, slide into pocket, "
                     "flap settle, withdraw, pat",
           font=_font(21, bold=False), fill=(150, 175, 200))
    for i, (u, label) in enumerate(STAGES):
        cell = render_envelope_cell(cw, ch, u, seed=61 + i * 11)
        x, y = (i % cols) * cw, header + (i // cols) * (ch + label_h)
        sheet.paste(cell, (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(10, 16, 28))
        d.text((x + 18, y + ch + 10), f"{i + 1}  {label}",
               font=_font(22), fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def _video_plate(width=2600, height=1920):
    """Scrolling street plate: far city + neon, lamps, wet asphalt.
    Cropped with a moving window while he walks; scroll speed matches
    stance-foot speed so planted feet do not slide."""
    from rendering.compositing import atmosphere
    img = _far_city_layer(width, height, 1.0, 1.0)
    # mute the skyline so windows sit behind the figure, not on him
    veil = Image.new("RGBA", (width, height), (7, 13, 25, 92))
    img.alpha_composite(veil)
    d = ImageDraw.Draw(img, "RGBA")
    horizon = int(height * 0.905)
    for y in range(horizon, height, 3):
        f = (y - horizon) / max(height - horizon, 1)
        col = (int(11 - 5 * f), int(17 - 7 * f), int(30 - 11 * f))
        d.rectangle([0, y, width, y + 3], fill=col + (255,))
    d.line([0, horizon, width, horizon], fill=(255, 196, 128, 60), width=3)
    r = random.Random(83)
    for _ in range(150):    # wet streak reflections on the asphalt
        x = r.uniform(0, width)
        y = horizon + r.uniform(6, height - horizon - 8)
        ln = r.uniform(18, 110) * (0.4 + (y - horizon) / (height - horizon))
        col = r.choice([(255, 196, 128), (110, 210, 255), (196, 60, 72),
                        (255, 220, 168)])
        d.line([x, y, x + ln, y], fill=col + (r.randint(12, 42),),
               width=r.randint(2, 4))
    for lx in range(420, width, 760):   # repeating street lamps
        d.line([lx, horizon, lx, height * 0.24], fill=(6, 10, 20, 255),
               width=10)
        d.line([lx, height * 0.24, lx - 82, height * 0.232],
               fill=(6, 10, 20, 255), width=9)
        glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        hx, hy = lx - 92, height * 0.242
        for rad, alpha in ((88, 46), (44, 86), (17, 220)):
            gd.ellipse([hx - rad, hy - rad, hx + rad, hy + rad],
                       fill=(255, 205, 140, alpha))
        cone = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cone)
        cd.polygon([(hx, hy), (hx - 330, horizon + 30),
                    (hx + 190, horizon + 30)], fill=(255, 196, 128, 22))
        img.alpha_composite(cone.filter(ImageFilter.GaussianBlur(38)))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(12)))
        d = ImageDraw.Draw(img, "RGBA")
        d.polygon([(hx - 28, hy - 13), (hx + 28, hy - 13),
                   (hx + 14, hy - 32), (hx - 14, hy - 32)],
                  fill=(6, 10, 20, 255))
        d.ellipse([hx - 10, hy - 10, hx + 10, hy + 10],
                  fill=(255, 232, 190, 255))
        d.line([lx, horizon, lx, height * 0.24], fill=(6, 10, 20, 255),
               width=10)
    return atmosphere(img.convert("RGB"), amount=0.16, horizon_frac=0.72)


def render_walk_video(path, seconds=11.6, fps=30):
    """Walk holding the envelope, slow to a stop, pocket performance
    with a gentle push-in.  1080x1920 H.264 faststart, no audio."""
    import subprocess

    import numpy as np

    from animation.envelope_action import envelope_state
    from animation.head_motion import head_state
    from animation.walk_cycle import CYCLE_SECONDS, SCROLL_SPEED, walk_pose
    from character.body import WalkCloth, draw_body, draw_shadow
    from character.skeleton import smoothstep
    from core.color_pipeline import grade_image
    from rendering.compositing import foreground_rain

    width, height = 1080, 1920
    plate = _video_plate()
    # vignette + grain overlays, precomputed once
    yy, xx = np.mgrid[0:height, 0:width]
    dist = np.sqrt(((xx - width / 2) / (width * 0.72)) ** 2
                   + ((yy - height / 2) / (height * 0.72)) ** 2)
    vignette = (1 - 0.30 * np.clip(dist - 0.55, 0, 1) ** 1.6)[..., None].astype(np.float32)
    rng = np.random.default_rng(7)
    grains = [rng.normal(0, 2.6, (height, width, 1)).astype(np.float32)
              for _ in range(4)]

    cloth = WalkCloth()
    cloth.warm_up(lambda f: walk_pose(-0.74 * (1 - f)), seconds=1.4)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-profile:v", "high",
         "-movflags", "+faststart", "-g", str(fps * 2), path],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    phase = 0.0
    scroll = 0.0
    frames = int(seconds * fps)
    try:
        for frame in range(frames):
            t = frame / fps
            if t < 5.7:
                amp = 1.0
            elif t < 7.0:
                amp = 1.0 - smoothstep((t - 5.7) / 1.3)
            else:
                amp = 0.0
            if frame > 0:
                phase += amp / CYCLE_SECONDS / fps
                scroll += SCROLL_SPEED * amp * 208 / fps
            pose = walk_pose(phase, amplitude=amp)
            cloth.step(1 / fps, pose, speed=amp)
            env = None
            gaze = 0.0
            if t >= 7.0:
                u = min((t - 7.0) / 4.6, 1.0)
                env = envelope_state(u)
                gaze = smoothstep((t - 7.0) / 0.9) * (
                    1 - smoothstep((t - 11.15) / 0.45))
            head = head_state(t, walk_phase=phase, amplitude=amp,
                              gaze_down=gaze)
            # camera: full figure walking, push to waist closeup
            push = smoothstep((t - 7.0) / 1.3) if t >= 7.0 else 0.0
            scale = 208 + 54 * push
            cx = 500 - 68 * push
            top = 210 - 172 * push
            crop_w = int(width / (1 + 0.25 * push))
            crop_h = int(height / (1 + 0.25 * push))
            sx = int(min(scroll, plate.width - crop_w))
            sy = int((height - crop_h) * 0.72)
            bg = plate.crop((sx, sy, sx + crop_w, sy + crop_h)).resize(
                (width, height), Image.LANCZOS)
            canvas = Canvas(width, height, ss=1, bg=(0, 0, 0, 0))
            tr = Transform(cx=cx, top=top, scale=scale, ss=1)
            if push < 0.6:
                draw_shadow(canvas, tr, pose)
            draw_body(canvas, tr, pose, cloth, head, env=env)
            frame_img = bg.convert("RGBA")
            frame_img.alpha_composite(canvas.img)
            frame_img.alpha_composite(
                foreground_rain(width, height, phase=(t * 0.55) % 1.0,
                                count=110, seed=7))
            img = grade_image(frame_img.convert("RGB"),
                              contrast=1.08, warm_highlights=0.11)
            a = np.asarray(img).astype(np.float32)
            a = np.clip(a * vignette + grains[frame % 4], 0, 255)
            proc.stdin.write(a.astype("uint8").tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed rc={proc.returncode}")
    return path


if __name__ == "__main__":
    main()
