"""H4 proof: rendering quality, same-camera before/after.

Before = plain painterly mesh render + grain/vignette (v7.2 path).
After  = object-anchored stroke field + depth fog + contact
shadow + neon bloom + split-tone grade.  Identical meshes/camera.

Run: python3 -m animation.h4_proof
"""
from __future__ import annotations

import os

from PIL import Image

from animation.clips import CLIPS
from animation.cycle3_head_proof import sheet
from character.body3d import assemble_character, transform_meshes
from presets.detective import PRESETS
from rendering.grade import contact_shadow_mesh, final_grade
from rendering.mesh_renderer import painterly_finish, render_meshes
from rendering.stroke_field import stroke_field_finish
from scene.street3d import apply_fog, street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
SIZE = (720, 960)
FOCAL = SIZE[1] * 1.45
CENTER = (0, 2.75)
CAM = 12.5
BG = (13, 18, 30)


def _meshes(clip, t, yaw, shadow=False):
    p, wd = PRESETS["detective"]
    pose, st = CLIPS[clip](t)
    pose.time = t
    meshes = street_meshes(time=t)
    if shadow:
        meshes = meshes + [contact_shadow_mesh()]
    meshes += transform_meshes(assemble_character(p, wd, st, pose),
                               yaw=yaw)
    return meshes


def before(clip, t, yaw):
    img = render_meshes(_meshes(clip, t, yaw), SIZE, focal=FOCAL,
                        center=CENTER, cam_dist=CAM,
                        background=Image.new("RGB", SIZE, BG),
                        mode="painterly")
    return painterly_finish(img, grain=4.0, vignette=0.28)


def after(clip, t, yaw):
    meshes = _meshes(clip, t, yaw, shadow=True)
    img = stroke_field_finish(
        meshes, SIZE, focal=FOCAL, center=CENTER, cam_dist=CAM,
        background=Image.new("RGB", SIZE, BG))
    # depth fog from a depth render of the same meshes/camera
    _base, depth = render_meshes(
        meshes, SIZE, focal=FOCAL, center=CENTER, cam_dist=CAM,
        background=Image.new("RGB", SIZE, BG), mode="clay",
        return_depth=True)
    img = apply_fog(img, depth, cam_dist=CAM)
    img = final_grade(img)
    return painterly_finish(img, grain=3.0, vignette=0.30)


def main():
    os.makedirs(FINAL, exist_ok=True)
    cells = []
    for label, clip, t, yaw in (
            ("STREET HERO hold-envelope", "hold-envelope", 1.8, 16),
            ("STREET WALK", "walk", 0.6, 38),
            ("DIALOGUE gesture", "dialogue", 1.5, 18)):
        cells.append((label + " / BEFORE", before(clip, t, yaw)))
        cells.append((label + " / AFTER H4", after(clip, t, yaw)))
    sheet(os.path.join(FINAL, "h4-rendering-before-after.png"),
          "XSX STUDIO H4 - RENDERING QUALITY (SAME CAMERA)",
          "before: painterly+grain | after: anchored stroke field "
          "+ depth fog + contact shadow + neon bloom + split-tone",
          cells, cols=2, cw=SIZE[0], ch=SIZE[1])
    # hero still at production size
    hero = after("hold-envelope", 1.8, 16)
    hero = hero.resize((1080, 1440), Image.LANCZOS)
    hero.save(os.path.join(FINAL, "h4-hero.png"))
    print("h4 proof done")


if __name__ == "__main__":
    main()
