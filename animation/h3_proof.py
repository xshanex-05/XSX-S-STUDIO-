"""H3 proof: character anatomy, deformation, foot IK, prop grip.

Run: python3 -m animation.h3_proof
Outputs output/final/h3-character-sheet.png,
h3-envelope-grip.png, h3-walk.mp4 (silent).
"""
from __future__ import annotations

import math
import os

from PIL import Image

from animation.clips import CLIPS
from animation.cycle3_head_proof import sheet
from animation.head3d_proof import _write_video
from character.body3d import assemble_character, ground_speed, \
    transform_meshes
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes
from scene.street3d import street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")


def full(clip, t, size=(640, 860), yaw=0, mode="painterly",
         focal_mult=1.52, center_y=2.52, scene=False, preset="detective"):
    p, wd = PRESETS[preset]
    pose, st = CLIPS[clip](t)
    pose.time = t
    meshes = transform_meshes(assemble_character(p, wd, st, pose),
                              yaw=yaw)
    if scene:
        meshes = street_meshes(time=t) + meshes
    img = render_meshes(meshes, size, focal=size[1] * focal_mult,
                        center=(0, center_y), cam_dist=11.5,
                        background=Image.new("RGB", size, (13, 18, 30)),
                        mode=mode)
    if mode == "painterly":
        img = painterly_finish(img, grain=4.0, vignette=0.28)
    return img


def main():
    os.makedirs(FINAL, exist_ok=True)
    cw, ch = 640, 860
    cells = [
        ("FRONT idle", full("idle", 1.0)),
        ("THREE-QUARTER walk", full("walk", 0.45, yaw=32)),
        ("PROFILE walk (foot IK)", full("walk", 0.75, yaw=82)),
        ("BACK walk", full("walk", 0.45, yaw=168)),
        ("WALK phase A", full("walk", 0.15, yaw=55)),
        ("WALK phase B", full("walk", 0.45, yaw=55)),
        ("WALK phase C", full("walk", 0.75, yaw=55)),
        ("WALK phase D", full("walk", 1.05, yaw=55)),
    ]
    sheet(os.path.join(FINAL, "h3-character-sheet.png"),
          "XSX STUDIO H3 - CHARACTER ANATOMY / DEFORMATION / FOOT IK",
          "clavicles, deltoid/knee masses, ankle; stance foot "
          "ground-locked by two-bone IK, heel-strike to toe-off",
          cells, cols=4, cw=cw, ch=ch)
    cw, ch = 720, 720
    cells = [
        ("ENVELOPE GRIP front (arm IK)",
         full("hold-envelope", 1.8, size=(cw, ch), yaw=0,
              focal_mult=2.6, center_y=4.15)),
        ("ENVELOPE GRIP three-quarter",
         full("hold-envelope", 1.8, size=(cw, ch), yaw=34,
              focal_mult=2.6, center_y=4.15)),
        ("ENVELOPE GRIP profile",
         full("hold-envelope", 1.8, size=(cw, ch), yaw=80,
              focal_mult=2.6, center_y=4.15)),
        ("ENVELOPE GRIP clay (geometry)",
         full("hold-envelope", 1.8, size=(cw, ch), yaw=20,
              mode="clay", focal_mult=2.6, center_y=4.15)),
        ("FULL hold-envelope",
         full("hold-envelope", 1.8, size=(cw, ch), yaw=16)),
        ("ALT-GIRL same grip code",
         full("hold-envelope", 1.8, size=(cw, ch), yaw=16,
              preset="alt-girl")),
    ]
    sheet(os.path.join(FINAL, "h3-envelope-grip.png"),
          "XSX STUDIO H3 - PROP GRIP (ARM IK + FINGER WRAP)",
          "palms behind envelope, fingers wrap side edges onto "
          "front face, thumbs diagonal, contact shadows",
          cells, cols=3, cw=cw, ch=ch)

    # walk video: camera/world scroll at ground_speed so stance
    # feet stay planted against the street (silent proof)
    fps, size = 30, (720, 1280)

    def frames():
        for i in range(int(4.0 * fps)):
            t = i / fps
            p, wd = PRESETS["detective"]
            pose, st = CLIPS["walk"](t)
            pose.time = t
            # character walks in place; street scrolls back at
            # exactly ground_speed() -- planted foot = no skate
            meshes = street_meshes(time=t, scroll=ground_speed() * t)
            meshes += assemble_character(p, wd, st, pose)
            img = render_meshes(
                meshes, size, focal=size[1] * 1.35,
                center=(0, 2.7), cam_dist=12.5,
                background=Image.new("RGB", size, (13, 18, 30)),
                mode="painterly")
            yield painterly_finish(img, grain=4.0, vignette=0.28)

    _write_video(os.path.join(FINAL, "h3-walk.mp4"), frames(),
                 size, fps)
    print("h3 proof done")


if __name__ == "__main__":
    main()
