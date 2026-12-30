"""Cycle 2 proofs (v7.2): Stage C2 body anatomy + ground-lock walk,
painterly stroke-field vs clay, Stage F2 readable-neon street.

Versioned outputs only; v5/v6.9/v7/v7.1 checkpoints untouched.
No Part 1 film integration (reviewer verdict pending).
"""
from __future__ import annotations

import math
import os

import numpy as np
from PIL import Image

from animation.clips import CLIPS
from animation.head3d_proof import _overlay, _sheet, _write_video
from character.body3d import (BodyPose, _box, assemble_character,
                              foot_trajectory, ground_speed,
                              transform_meshes)
from character.head3d import compose
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes
from rendering.stroke_field import stroke_field_finish
from scene.street3d import apply_fog, street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
BG = (13, 18, 30)


def _char(preset, clip, t, yaw=0, offset=(0, 0, 0), pose_kw=None):
    p, wd = PRESETS[preset]
    pose, st = CLIPS[clip](t)
    pose.time = t
    if pose_kw:
        for k, v in pose_kw.items():
            setattr(pose, k, v)
    return transform_meshes(assemble_character(p, wd, st, pose),
                            yaw=yaw, offset=offset)


def _render(meshes, size, center=(0, 3.02), focal_mult=1.62,
            mode="painterly", finish=True, fog=False):
    img, depth = render_meshes(
        meshes, size, focal=size[1] * focal_mult, center=center,
        cam_dist=12.5, background=Image.new("RGB", size, BG),
        mode=mode, return_depth=True)
    if fog:
        img = apply_fog(img, depth)
    if finish and mode == "painterly":
        img = painterly_finish(img, grain=4.0, vignette=0.28)
    return img


def render_body_sheet(path):
    cw, ch = 640, 960
    cells = [
        ("FRONT idle (clay geometry)",
         _render(_char("detective", "idle", 1.0), (cw, ch),
                 mode="clay", finish=False)),
        ("FRONT idle ~7 heads",
         _render(_char("detective", "idle", 1.0), (cw, ch))),
        ("THREE-QUARTER walk",
         _render(_char("detective", "walk", 0.45, yaw=32), (cw, ch))),
        ("PROFILE walk heel-strike",
         _render(_char("detective", "walk", 0.02, yaw=84), (cw, ch))),
        ("BACK walk",
         _render(_char("detective", "walk", 0.45, yaw=168), (cw, ch))),
        ("WALK passing (swing clearance)",
         _render(_char("detective", "walk", 0.32, yaw=84), (cw, ch))),
        ("WALK toe-off / cloth trail",
         _render(_char("detective", "walk", 0.62, yaw=84), (cw, ch))),
        ("ALT-GIRL same body code",
         _render(_char("alt-girl", "idle", 1.0, yaw=18), (cw, ch))),
    ]
    return _sheet(path, "XSX STUDIO v7.2 Stage C2 - BODY ANATOMY",
                  "7-head proportions, deltoid/pelvis masses, tapered "
                  "muscle-profile limbs, IK planted feet, verlet "
                  "coat skirt + scarf ribbon",
                  cells, cols=4, cw=cw, ch=ch)


def render_hand_sheet(path):
    """Hand/finger deformation proof: grip range + envelope hold,
    cropped at chest height with a long focal."""
    cw, ch = 640, 640
    cells = []
    for label, grip in (("grip 0.0 open", 0.0), ("grip 0.45", 0.45),
                        ("grip 0.8", 0.8), ("grip 1.0 fist", 1.0)):
        meshes = _char("detective", "hold-envelope", 1.8, yaw=14,
                       pose_kw={"grip_l": grip, "grip_r": grip})
        env = _box((0, 4.62, 0.62), (0.66, 0.44, 0.045),
                   (232, 220, 196), name="envelope-prop")
        meshes += transform_meshes([env], yaw=14)
        cells.append((label, _render(meshes, (cw, ch),
                                     center=(0, 4.72),
                                     focal_mult=3.5)))
    return _sheet(path, "XSX STUDIO v7.2 - HAND / FINGER DEFORMATION",
                  "3 phalanges per finger, knuckle masses, thenar "
                  "mound, opposed thumb; grip curls every joint",
                  cells, cols=4, cw=cw, ch=ch)


def _hero_meshes():
    return _char("detective", "dialogue", 1.5, yaw=24)


def render_stroke_sheet(path):
    cw, ch = 720, 900
    meshes = _hero_meshes()
    clay = _render(meshes, (cw, ch), center=(0, 4.35),
                   focal_mult=1.95, mode="clay", finish=False)
    base = _render(meshes, (cw, ch), center=(0, 4.35),
                   focal_mult=1.95)
    stroke = stroke_field_finish(
        meshes, (cw, ch), focal=ch * 1.95, center=(0, 4.35),
        cam_dist=12.5, background=Image.new("RGB", (cw, ch), BG))
    stroke = painterly_finish(stroke, grain=3.0, vignette=0.26)
    cells = [("CLAY - geometry unchanged, no post", clay),
             ("PAINTERLY base shading", base),
             ("STROKE-FIELD dabs over same mesh", stroke)]
    return _sheet(path, "XSX STUDIO v7.2 - STROKE-FIELD SHADING",
                  "directional tapered dabs from normal/light field; "
                  "clay beside it proves anatomy is not hidden",
                  cells, cols=3, cw=cw, ch=ch)


def render_stroke_hero(path, size=(1080, 1350)):
    meshes = _char("detective", "dialogue", 1.5, yaw=24)
    img = stroke_field_finish(
        meshes, size, focal=size[1] * 2.25, center=(0, 4.55),
        cam_dist=12.5, background=Image.new("RGB", size, BG),
        dab_scale=size[1] / 900)
    img = painterly_finish(img, grain=3.0, vignette=0.26)
    img.save(path)
    return path


def _scene_cell(size, t, focal_mult=1.42, center=(0, 3.15)):
    meshes = street_meshes(time=t)
    meshes += _char("detective", "walk", t, yaw=30,
                    offset=(-1.05, 0, 0))
    meshes += _char("alt-girl", "wave", t, yaw=-16,
                    offset=(1.35, 0, -0.9))
    return _render(meshes, size, center=center,
                   focal_mult=focal_mult, fog=True)


def render_scene_sheet(path):
    cw, ch = 860, 860
    cells = [
        ("STREET t=1.3 readable HOTEL/BAR/JAZZ, rain, pools",
         _scene_cell((cw, ch), 1.3)),
        ("STREET t=2.6 rain/flicker moved, wider",
         _scene_cell((cw, ch), 2.6, focal_mult=1.12)),
        ("SIGN close crop (letter geometry)",
         _scene_cell((cw, ch), 1.3, focal_mult=2.5,
                     center=(-3.0, 4.6))),
    ]
    return _sheet(path, "XSX STUDIO v7.2 Stage F2 - 3D STREET",
                  "neon letters are extruded geometry; rain streak "
                  "meshes; lamp/sign light pools; depth fog; two "
                  "characters, one scene config",
                  cells, cols=3, cw=cw, ch=ch)


def render_walk_video(path, seconds=4.84, fps=30,
                      size=(1080, 1920)):
    """Ground-lock proof: profile walk, camera follows at exactly
    ground_speed(); ground dashes/lamps scroll past at the same
    rate, so a planted stance foot stays fixed against the dashes
    while the swing foot arcs.  Overlay shows phase + foot state."""
    v = ground_speed()
    p, wd = PRESETS["detective"]

    def frames():
        for i in range(int(seconds * fps)):
            t = i / fps
            pose, st = CLIPS["walk"](t)
            pose.time = t
            x = v * t
            meshes = []
            # scrolling ground furniture, wrapped every 6 units
            for k in range(-2, 5):
                gx = k * 3.0 + 3.0 * math.floor(x / 3.0)
                dash = _box((gx, 0.012, 0.0), (0.55, 0.024, 0.16),
                            (92, 104, 124), name="ground-dash")
                meshes.append(dash)
                if k % 2 == 0:
                    meshes.append(_box(
                        (gx + 1.4, 2.65, -2.6), (0.09, 5.3, 0.09),
                        (30, 36, 48), name="lamp-pole"))
                    meshes.append(_box(
                        (gx + 1.4, 5.35, -2.6), (0.34, 0.26, 0.34),
                        (255, 214, 150), name="lamp-head"))
            ground = _box((x, -0.03, -1.0), (26, 0.05, 9),
                          (19, 26, 38), name="ground")
            meshes.append(ground)
            meshes += transform_meshes(
                assemble_character(p, wd, st, pose),
                yaw=84, offset=(x, 0, 0))
            img = render_meshes(
                meshes, size, focal=size[1] * 1.52,
                center=(x, 3.02), cam_dist=12.5,
                background=Image.new("RGB", size, (11, 16, 28)))
            img = painterly_finish(img, grain=3.5, vignette=0.28)
            zl, yl, _ = foot_trajectory(pose.walk_phase, -1, 1.0)
            zr, yr, _ = foot_trajectory(pose.walk_phase, 1, 1.0)
            state = ("L stance / R swing" if yl < yr else
                     "R stance / L swing")
            yield _overlay(
                img, "v7.2 WALK - IK FEET, GROUND LOCK",
                f"t={t:.1f}s  ground {v:.2f} u/s  {state}")
    return _write_video(path, frames(), size, fps)


def render_all_cycle2(final_dir=FINAL, videos=True):
    os.makedirs(final_dir, exist_ok=True)
    jobs = [
        ("character-sheet-v7-2.png", render_body_sheet),
        ("hand-sheet-v7-2.png", render_hand_sheet),
        ("stroke-field-sheet-v7-2.png", render_stroke_sheet),
        ("detective-stroke-hero-v7-2.png", render_stroke_hero),
        ("scene-sheet-v7-2.png", render_scene_sheet),
    ]
    for name, fn in jobs:
        print("wrote", fn(os.path.join(final_dir, name)), flush=True)
    if videos:
        print("wrote", render_walk_video(
            os.path.join(final_dir, "detective-walk-v7-2.mp4")),
            flush=True)
    return final_dir
