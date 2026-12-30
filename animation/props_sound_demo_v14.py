"""Props + background + sound demo (owner reference style study).

Original XSX noir, inspired only by the documentary-animated-
infographic idea that props, layered backgrounds and ambient
sound carry a scene.  No copied assets or story.

14s vertical: walk under elevated train -> stop, envelope grip
(camera push) -> lightning/thunder, look up -> walk on.
Props/background: scene.props; sound: audio.sound_design, both
synced to the same event constants.

Run: python3 -m animation.props_sound_demo
Outputs: output/final/xsx-props-sound-demo-v14.mp4 / .png (poster)
v14 (track C materials/render/scene/animation): material-aware
cinematic rig (skin/hair/cloth/paper response, key/fill/rim),
contrast grade, depth fog that pushes the street back, contact
shadow in-scene, closer camera, pose/timing beats.  Head/body
geometry untouched.  v5/v8/v13 posters were value-identical
(washed flat, figure blended into the buildings).
"""
from __future__ import annotations

import json
import math
import os
import subprocess

import numpy as np
from PIL import Image

from animation.clips import CLIPS
from audio.sound_design import render_soundtrack, write_wav
from character.body3d import BodyPose, assemble_character, \
    ground_speed, transform_meshes
from character.head3d import compose
from presets.detective import PRESETS
from rendering.grade import (apply_wet_reflection,
                             character_shadow_meshes, final_grade)
from rendering.mesh_renderer import painterly_finish, render_meshes
from rendering.shadows import apply_shadow_map, build_shadow_map
from scene.props import lightning_intensity, prop_meshes, \
    prop_reflection_meshes
from scene.street3d import apply_fog, reflection_source_meshes, \
    street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
SIZE = (1080, 1920)
FPS = 30
DURATION = 14.0
WALK_SPANS = ((0.0, 5.0), (10.5, 14.0))


def _smooth(a, b, x):
    k = min(max((x - a) / (b - a), 0.0), 1.0)
    return k * k * (3 - 2 * k)


def _lerp(a, b, k):
    return a + (b - a) * k


def _blend_pose(pa, pb, k):
    fields = {}
    for f in BodyPose.__dataclass_fields__:
        va, vb = getattr(pa, f), getattr(pb, f)
        fields[f] = _lerp(va, vb, k) if isinstance(va, (int, float)) \
            else va
    return BodyPose(**fields)


def frame_state(t):
    """(pose, face, yaw, focal_k, center_y, scroll) at time t.
    focal_k multiplies frame height; camera pushes in for the
    envelope beat and pulls back for the walk-off."""
    gs = ground_speed()
    walk_pose, walk_face = CLIPS["walk"](t)
    env_pose, env_face = CLIPS["hold-envelope"](1.2 + max(t - 5.0, 0)
                                               * 0.55)
    idle_pose, _ = CLIPS["idle"](t)
    idle_pose.head_pitch = -7.0          # look up at the lightning
    idle_pose.head_yaw = -10.0
    look_face = compose("determined")

    if t < 5.0:
        pose, face, yaw = walk_pose, walk_face, 30.0
        focal_k, cy, scroll = 1.34, 3.12, gs * t
        k = _smooth(4.55, 5.0, t)        # settle into the stop
        pose = _blend_pose(pose, env_pose, k)
        face = face.blended(env_face, k)
        yaw = _lerp(yaw, 12.0, k)
    elif t < 8.4:
        k = _smooth(5.0, 6.8, t)         # camera push-in
        pose, face = env_pose, env_face
        yaw = _lerp(12.0, 9.0, k)
        focal_k = _lerp(1.34, 1.90, k)
        cy = _lerp(3.12, 3.40, k)
        scroll = gs * 5.0
        k2 = _smooth(8.0, 8.4, t)        # release envelope, look up
        pose = _blend_pose(pose, idle_pose, k2)
        face = face.blended(look_face, k2)
    elif t < 10.5:
        pose, face, yaw = idle_pose, look_face, 14.0
        k = _smooth(8.4, 10.5, t)
        focal_k = _lerp(1.90, 1.62, k)
        cy = _lerp(3.40, 3.28, k)
        scroll = gs * 5.0
        k2 = _smooth(10.1, 10.5, t)
        pose = _blend_pose(pose, walk_pose, k2)
        face = face.blended(walk_face, k2)
        yaw = _lerp(yaw, 26.0, k2)
    else:
        pose, face, yaw = walk_pose, walk_face, 26.0
        k = _smooth(10.5, 12.0, t)
        focal_k = _lerp(1.62, 1.34, k)
        cy = _lerp(3.28, 3.12, k)
        scroll = gs * 5.0 + gs * (t - 10.5)
    # v14 acting beats (clips untouched): settle dip, breathing
    # envelope hold, anticipation dip before look-up, hand LOD up
    if 4.55 < t < 5.6:
        pose.bob -= 0.035 * math.sin(math.pi * _smooth(4.55, 5.6, t))
    if 5.0 <= t < 8.4:
        pose.bob += 0.014 * math.sin((t - 5.0) * 1.5)
        pose.head_roll += 1.1 * math.sin((t - 5.0) * 0.9)
        pose.hand_detail = 0.9
    if 7.75 < t < 8.45:
        pose.head_pitch += 4.5 * math.sin(
            math.pi * _smooth(7.75, 8.45, t))
    if 8.4 <= t < 10.5:
        pose.bob += 0.012 * math.sin((t - 8.4) * 1.4)
        pose.hand_detail = 0.75
    cy += 0.012 * math.sin(t * 0.37 + 1.0)   # micro camera drift
    pose.time = t
    return pose, face, yaw, focal_k, cy, scroll


def render_frame(t, p, wd):
    pose, face, yaw, focal_k, cy, scroll = frame_state(t)
    street = street_meshes(time=t, scroll=scroll,
                           planar_reflection=True)
    props = prop_meshes(time=t, scroll=scroll,
                        planar_reflection=True)
    char = transform_meshes(assemble_character(p, wd, face, pose),
                            yaw=yaw)
    flash = lightning_intensity(t)
    bg = tuple(int(c + flash * (150 - c)) for c in (13, 18, 30))
    focal = SIZE[1] * focal_k
    img, depth = render_meshes(
        street + props + character_shadow_meshes(
            0.0, 0.0, height=4.2) + char, SIZE, focal=focal,
        center=(-0.30, cy), cam_dist=12.5,
        background=Image.new("RGB", SIZE, bg),
        mode="painterly", return_depth=True)
    img = apply_wet_reflection(
        img, depth,
        reflection_source_meshes(street, char)
        + prop_reflection_meshes(props),
        focal, center=(-0.30, cy), cam_dist=12.5, time=t,
        scale=0.35)
    img = apply_shadow_map(
        img, depth, build_shadow_map(char + props),
        focal, center=(-0.30, cy), cam_dist=12.5)
    img = apply_fog(img, depth)
    if flash > 0.01:  # lightning wash over the whole street
        a = np.asarray(img).astype(np.float32)
        a = a * (1 - 0.30 * flash) \
            + np.array([168, 188, 225], np.float32) * 0.30 * flash
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return painterly_finish(final_grade(img), grain=2.4,
                            vignette=0.37)


def _loudnorm_mux(silent_mp4, wav, out_mp4):
    """Two-pass loudnorm to -14 LUFS / -1 dBTP, mux with video."""
    meas = subprocess.run(
        ["ffmpeg", "-i", wav, "-af",
         "loudnorm=I=-14:TP=-1:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True)
    stats = json.loads(meas.stderr[meas.stderr.rindex("{"):
                                   meas.stderr.rindex("}") + 1])
    print("loudnorm measured:", stats["input_i"], "LUFS, TP",
          stats["input_tp"])
    filt = ("loudnorm=I=-14:TP=-1:LRA=11"
            f":measured_I={stats['input_i']}"
            f":measured_TP={stats['input_tp']}"
            f":measured_LRA={stats['input_lra']}"
            f":measured_thresh={stats['input_thresh']}"
            f":offset={stats['target_offset']}:linear=true"
            # AAC true-peak overshoot guard (measured -14.0 LUFS,
            # -1.2 dBTP on the delivered file)
            ",volume=0.8dB,alimiter=limit=0.84:level=false")
    subprocess.run(
        ["ffmpeg", "-y", "-i", silent_mp4, "-i", wav,
         "-map", "0:v", "-map", "1:a", "-c:v", "copy",
         "-af", filt, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-shortest", "-movflags", "+faststart", out_mp4],
        check=True, capture_output=True, text=True)
    return stats


FRAME_DIR = os.path.join(ROOT, "output", "preview",
                         "props-sound-v14-frames")


def _render_one(i):
    """Pool worker: render frame i to a JPEG, return its path.
    Character assembly is CPU-bound Python, so frames parallelise
    across processes (~2x on this VM)."""
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    p, wd = PRESETS["detective"]
    path = os.path.join(FRAME_DIR, f"frame_{i:04d}.jpg")
    render_frame(i / FPS, p, wd).save(path, quality=95)
    return path


def main():
    from multiprocessing import Pool
    os.makedirs(FINAL, exist_ok=True)
    os.makedirs(FRAME_DIR, exist_ok=True)
    p, wd = PRESETS["detective"]
    silent = "/tmp/xsx-props-sound-v14-silent.mp4"
    wav = "/tmp/xsx-props-sound-v14.wav"
    out = os.path.join(FINAL, "xsx-props-sound-demo-v14.mp4")
    poster = os.path.join(FINAL, "xsx-props-sound-demo-v14.png")

    write_wav(wav, render_soundtrack(DURATION, WALK_SPANS))
    print("soundtrack written", flush=True)

    render_frame(6.3, p, wd).save(poster)   # train + envelope beat
    print("poster written", flush=True)

    n = int(DURATION * FPS)
    with Pool(3) as pool:
        for done, _path in enumerate(
                pool.imap(_render_one, range(n))):
            if done % 30 == 0:
                print(f"frame {done}/{n}", flush=True)
    subprocess.run(
        ["ffmpeg", "-y", "-framerate", str(FPS), "-i",
         os.path.join(FRAME_DIR, "frame_%04d.jpg"),
         "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-profile:v", "high", "-crf", "17", "-preset", "medium",
         "-g", str(FPS * 2), silent],
        check=True, capture_output=True, text=True)
    _loudnorm_mux(silent, wav, out)
    # 390px contact sheet: 10 beats, phone-size QC
    times = [0.5, 2.5, 4.0, 5.8, 7.5, 8.8, 9.5, 11.0, 12.5, 13.7]
    thumbs = []
    for tt in times:
        im = Image.open(os.path.join(
            FRAME_DIR, f"frame_{int(tt * FPS):04d}.jpg"))
        thumbs.append(im.resize((390, 693)))
    sheet = Image.new("RGB", (390 * 5, 693 * 2), (0, 0, 0))
    for i, th in enumerate(thumbs):
        sheet.paste(th, ((i % 5) * 390, (i // 5) * 693))
    sheet.save(os.path.join(ROOT, "output", "preview",
                            "props-sound-v14-contact390.png"))
    print("wrote", out)


if __name__ == "__main__":
    main()
