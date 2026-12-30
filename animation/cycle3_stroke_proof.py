"""Cycle 3 workstream B proof: object-space stroke anchoring.

Turntable yaw -40..+40 with anchored dabs (contact sheet + face
crops), a same-pose-twice determinism check, and anchor tracking
across yaw: the same anchor ids must ride the surface (screen
positions move smoothly with the turn), where the old fixed
screen-space grid moved 0 px by construction.

Outputs (preview only, no final checkpoints touched):
  output/preview/v73-stroke-turntable.png
  output/preview/v73-stroke-face-crops.png
  output/preview/v73-stroke-hero.png
Run: python3 -m animation.cycle3_stroke_proof
"""
from __future__ import annotations

import hashlib
import os

import numpy as np
from PIL import Image

from animation.clips import CLIPS
from animation.head3d_proof import _sheet
from character.body3d import assemble_character, transform_meshes
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes
from rendering.stroke_field import (anchored_dab_positions,
                                    stroke_field_finish)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "output", "preview")
BG = (13, 18, 30)
SIZE = (720, 900)
CENTER = (0, 4.35)
FOCAL = SIZE[1] * 1.95
CAM_DIST = 12.5
YAWS = (-40, -20, 0, 20, 40)


def _char(yaw):
    p, wd = PRESETS["detective"]
    pose, st = CLIPS["dialogue"](1.5)
    pose.time = 1.5
    return transform_meshes(assemble_character(p, wd, st, pose),
                            yaw=yaw)


def _stroke(meshes, size=SIZE, focal=FOCAL, center=CENTER):
    img = stroke_field_finish(
        meshes, size, focal=focal, center=center,
        cam_dist=CAM_DIST,
        background=Image.new("RGB", size, BG))
    return painterly_finish(img, grain=3.0, vignette=0.26)


def render_turntable(path):
    cells = []
    for yaw in YAWS:
        cells.append((f"YAW {yaw:+d} anchored dabs",
                      _stroke(_char(yaw))))
    # base beside yaw 0 so dab contribution is readable
    base = render_meshes(
        _char(0), SIZE, focal=FOCAL, center=CENTER,
        cam_dist=CAM_DIST, background=Image.new("RGB", SIZE, BG))
    cells.append(("YAW +0 painterly base (no dabs)",
                  painterly_finish(base, grain=3.0, vignette=0.26)))
    return _sheet(
        path, "XSX STUDIO v7.3 - OBJECT-SPACE STROKE ANCHORING",
        "same anchor set rides the surface through yaw; fine quiet "
        "dabs on skin, broad+main on coat, none on eyes/lips/brows",
        cells, cols=3, cw=SIZE[0], ch=SIZE[1])


def render_face_crops(path):
    # head centre projects near (360, 290) at this framing
    box = (205, 105, 515, 475)
    cells = []
    for yaw in YAWS:
        crop = _stroke(_char(yaw)).crop(box)
        cells.append((f"FACE YAW {yaw:+d}",
                      crop.resize((620, 740), Image.LANCZOS)))
    return _sheet(
        path, "XSX STUDIO v7.3 - FACE BLOTCH CHECK (2x crop)",
        "skin dabs small/low-alpha; eyes, lips, brows carry no dabs",
        cells, cols=5, cw=620, ch=740)


def render_hero(path, size=(1080, 1350)):
    img = _stroke(_char(20), size=size, focal=size[1] * 1.95)
    img.save(path)
    return path


def stability_metrics():
    """Determinism + anchor tracking numbers (printed, not drawn)."""
    print("== determinism: same pose rendered twice ==")
    a = _stroke(_char(0))
    b = _stroke(_char(0))
    ha = hashlib.sha256(np.asarray(a).tobytes()).hexdigest()[:16]
    hb = hashlib.sha256(np.asarray(b).tobytes()).hexdigest()[:16]
    diff = int(np.abs(np.asarray(a, int)
                      - np.asarray(b, int)).max())
    print(f"  sha256[:16] run1={ha} run2={hb} "
          f"max|diff|={diff} identical={ha == hb}")

    print("== anchor tracking across yaw ==")
    per_yaw = []
    for yaw in YAWS:
        pos = anchored_dab_positions(
            _char(yaw), SIZE, focal=FOCAL, center=CENTER,
            cam_dist=CAM_DIST)
        per_yaw.append({aid: (x, y, ln) for aid, x, y, ln in pos})
        print(f"  yaw {yaw:+3d}: {len(pos)} visible anchored dabs")
    common = set(per_yaw[0])
    for d in per_yaw[1:]:
        common &= set(d)
    print(f"  anchors visible at ALL five yaws: {len(common)}")
    # a few named examples: head + torso anchors spread over frame
    picks = []
    for prefix in ("head#", "torso#", "hair#", "coat-skirt"):
        cand = sorted(a for a in common if a.startswith(prefix))
        if cand:
            picks.append(cand[len(cand) // 2])
    for aid in picks:
        pts = [per_yaw[i][aid] for i in range(len(YAWS))]
        steps = [float(np.hypot(pts[i + 1][0] - pts[i][0],
                                pts[i + 1][1] - pts[i][1]))
                 for i in range(len(pts) - 1)]
        track = "  ".join(f"({x:6.1f},{y:6.1f})" for x, y, _ in pts)
        print(f"  {aid:28s} {track}")
        print(f"  {'':28s} step px per 20deg: "
              + " ".join(f"{s:.1f}" for s in steps)
              + f"  len px {pts[0][2]:.1f}->{pts[-1][2]:.1f}")
    # population motion: mean displacement -40 -> +40 and mean
    # per-step move; a fixed screen grid scores exactly 0 / 0
    disp, step = [], []
    for aid in common:
        pts = [per_yaw[i][aid][:2] for i in range(len(YAWS))]
        disp.append(np.hypot(pts[-1][0] - pts[0][0],
                             pts[-1][1] - pts[0][1]))
        step += [np.hypot(pts[i + 1][0] - pts[i][0],
                          pts[i + 1][1] - pts[i][1])
                 for i in range(len(pts) - 1)]
    print(f"  common anchors: mean |pos(+40)-pos(-40)| = "
          f"{np.mean(disp):.1f}px, mean step/20deg = "
          f"{np.mean(step):.1f}px, max step = {np.max(step):.1f}px")
    print("  old screen-space grid baseline: 0.0px / 0.0px "
          "(layout fixed in screen space, form moved through it)")
    return ha == hb and diff == 0


def main():
    os.makedirs(PREVIEW, exist_ok=True)
    for name, fn in (
            ("v73-stroke-turntable.png", render_turntable),
            ("v73-stroke-face-crops.png", render_face_crops),
            ("v73-stroke-hero.png", render_hero)):
        print("wrote", fn(os.path.join(PREVIEW, name)), flush=True)
    ok = stability_metrics()
    print("determinism:", "PASS" if ok else "FAIL")


if __name__ == "__main__":
    main()
