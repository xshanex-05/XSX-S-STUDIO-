"""Stage A-G proof + production demo renders (continuous directive).

A v7.1 head refinement proofs (clay first, comparisons vs v7 crops)
B/C full character views + walk phases (head attached, angle continuity)
D second preset through identical clips
E reusable clips sheet (idle/walk/wave/point/envelope/dialogue)
F multi-character street scene, camera angles
G 12s original demo film driven by story/episode.py DEMO config

All procedural, depth-buffered renderer, detective/alt presets are
data.  Historical v6.9/v7 outputs are only read (comparison crops),
never overwritten; every output here carries a v7-1 / stage suffix.
"""
from __future__ import annotations

import math
import os

import numpy as np
from PIL import Image

from animation.clips import CLIPS
from animation.head3d_motion import blink_train, noir_backdrop, track
from animation.head3d_proof import _overlay, _sheet, _write_video, \
    render_cell
from character.body3d import _box, assemble_character, transform_meshes
from character.head3d import compose, pose_character
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes
from scene.street3d import street_meshes
from story.episode import DEMO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")


def _crop_sheet(name, cols, cw, ch, index):
    """Crop one cell image from a shipped v7 proof sheet."""
    img = Image.open(os.path.join(FINAL, name))
    header, label_h = 112, 48
    x = (index % cols) * cw
    y = header + (index // cols) * (ch + label_h)
    return img.crop((x, y, x + cw, y + ch))


# ---------------------------------------------------------------- Stage A

def render_wireframe_v71(path):
    cw, ch = 640, 720
    cells = []
    for label, yaw in (("HEAD ONLY / FRONT", 0),
                       ("HEAD ONLY / THREE-QUARTER", 38),
                       ("HEAD ONLY / PROFILE", 82)):
        cells.append((label, render_cell(
            (cw, ch), yaw=yaw, mode="clay", wireframe=True,
            wire_stride=5, finish=False,
            mesh_names=("head", "ear", "inner-ear", "lid-upper",
                        "lid-lower", "lip-upper", "lip-lower",
                        "eyeball"))))
    for label, yaw in (("FULL / FRONT", 0),
                       ("FULL / THREE-QUARTER", 38),
                       ("FULL / PROFILE", 82)):
        cells.append((label, render_cell(
            (cw, ch), yaw=yaw, mode="clay", wireframe=True,
            wire_stride=5, finish=False)))
    p, wd = PRESETS["detective"]
    meshes = pose_character(p, wd, compose("determined"))
    head = [m for m in meshes if m.name == "head"][0]
    stats = (f"head {len(head.verts):,} verts / {len(head.faces):,} tris | "
             "150 density-warped rows (v7: 92+46=138) x 120 front-warped "
             "columns + local lid/lip patch topology")
    return _sheet(path, "XSX STUDIO v7.1 - HEAD TOPOLOGY / WIREFRAME",
                  stats, cells, cols=3, cw=cw, ch=ch)


def render_clay_v71(path):
    cw, ch = 640, 720
    cells = []
    for label, yaw in (("CLAY / FRONT", 0), ("CLAY / THREE-QUARTER", 38),
                       ("CLAY / PROFILE", 82), ("CLAY / BACK 170", 170)):
        cells.append((label, render_cell((cw, ch), yaw=yaw,
                                         mode="clay", finish=False)))
    cells.append(("NORMALS / THREE-QUARTER", render_cell(
        (cw, ch), yaw=38, mode="normals", finish=False)))
    cells.append(("CLAY / BLINK (lids shut, no iris)", render_cell(
        (cw, ch), yaw=20, mode="clay", finish=False,
        state=compose("neutral", blink=1.0))))
    return _sheet(path, "XSX STUDIO v7.1 - CLAY GEOMETRY PROOF",
                  "clay first: no grain/blur/lighting hiding anatomy",
                  cells, cols=3, cw=cw, ch=ch)


def render_eye_closeup(path):
    cw, ch = 640, 560
    cells = []
    for label, st in (
            ("OPEN / gaze centre", compose("neutral")),
            ("BLINK shut (lid follows ball)",
             compose("neutral", blink=1.0)),
            ("HALF BLINK", compose("neutral", blink=0.5)),
            ("GAZE LEFT", compose("neutral", gaze=(-0.9, 0))),
            ("GAZE RIGHT+UP", compose("neutral", gaze=(0.9, 0.7))),
            ("ANGRY lids", compose("angry"))):
        cells.append((label, render_cell(
            (cw, ch), state=st, yaw=10, focal_mult=3.1,
            center=(0.16, 0.10), finish=False)))
    cells.append(("CLAY EYE open", render_cell(
        (cw, ch), state=compose("neutral"), yaw=24, mode="clay",
        focal_mult=3.1, center=(0.16, 0.10), finish=False)))
    cells.append(("CLAY EYE blink", render_cell(
        (cw, ch), state=compose("neutral", blink=1.0), yaw=24,
        mode="clay", focal_mult=3.1, center=(0.16, 0.10),
        finish=False)))
    return _sheet(path, "XSX STUDIO v7.1 - EYE CLOSE-UP",
                  "socket depth, seated eyeball, spherical lid patches",
                  cells, cols=4, cw=cw, ch=ch)


def render_nose_closeup(path):
    cw, ch = 640, 640
    cells = []
    for label, yaw, mode in (
            ("FRONT", 0, "painterly"), ("THREE-QUARTER", 38, "painterly"),
            ("PROFILE", 84, "painterly"), ("CLAY FRONT", 0, "clay"),
            ("CLAY PROFILE", 84, "clay"),
            ("PITCH DOWN (nostrils)", 18, "painterly")):
        cells.append((label, render_cell(
            (cw, ch), yaw=yaw, pitch=22 if "PITCH" in label else 4,
            mode=mode, focal_mult=2.7, center=(0, -0.16),
            finish=False)))
    return _sheet(path, "XSX STUDIO v7.1 - NOSE CLOSE-UP",
                  "concave bridge, rounded tip volume, alar wings, "
                  "nostril wells, columella",
                  cells, cols=3, cw=cw, ch=ch)


def render_mouth_closeup(path):
    cw, ch = 640, 560
    cells = []
    for name in ("rest", "MBP", "A", "E", "I", "O", "U", "FV"):
        cells.append((f"VISEME {name}", render_cell(
            (cw, ch), state=compose("neutral", name), yaw=14,
            focal_mult=3.0, center=(0, -0.40), finish=False)))
    return _sheet(path, "XSX STUDIO v7.1 - MOUTH CLOSE-UP",
                  "lip tube geometry: O/U round ring, E/I wide thin, "
                  "MBP pressed, A jaw+cavity+teeth",
                  cells, cols=4, cw=cw, ch=ch)


def render_expressions_v71(path):
    cw, ch = 540, 620
    bg = noir_backdrop((cw, ch), seed=5)
    names = ("neutral", "determined", "angry", "grief",
             "smile", "tired", "surprised")
    cells = []
    for i, name in enumerate(names):
        cells.append((f"v7 {name.upper()}",
                      _crop_sheet("head3d-expressions-v7.png",
                                  4, cw, ch, i)))
        cells.append((f"v7.1 {name.upper()}", render_cell(
            (cw, ch), state=compose(name), yaw=24, pitch=3,
            backdrop=bg)))
    cells.append(("v7 BLINK", _crop_sheet(
        "head3d-expressions-v7.png", 4, cw, ch, 7)))
    cells.append(("v7.1 BLINK", render_cell(
        (cw, ch), state=compose("neutral", blink=1.0), yaw=24,
        pitch=3, backdrop=bg)))
    return _sheet(path, "XSX STUDIO - EXPRESSIONS v7 vs v7.1",
                  "same camera; left/top historical v7 crop, "
                  "v7.1 re-render (geometry changed, not post)",
                  cells, cols=4, cw=cw, ch=ch)


def render_visemes_v71(path):
    cw, ch = 432, 500
    bg = noir_backdrop((cw, ch), seed=5)
    names = ("rest", "MBP", "A", "E", "I", "O", "U", "FV", "closed")
    cells = []
    for i, name in enumerate(names):
        cells.append((f"v7 {name}", _crop_sheet(
            "head3d-visemes-v7.png", 5, cw, ch, i)))
        cells.append((f"v7.1 {name}", render_cell(
            (cw, ch), state=compose("neutral", name), yaw=16, pitch=2,
            backdrop=bg, focal_mult=1.22, center=(0, -0.16))))
    return _sheet(path, "XSX STUDIO - VISEMES v7 vs v7.1",
                  "O/U now round and protrude; E/I wide; MBP pressed; "
                  "no moustache shadow",
                  cells, cols=6, cw=cw, ch=ch)


def render_hero_v71(path):
    from animation.head3d_motion import render_pose
    img = render_pose("detective",
                      compose("determined", gaze=(0.25, 0.05)),
                      yaw=34, pitch=-3, roll=2, size=(1080, 1350),
                      supersample=2)
    img.save(path)
    return path


def render_turntable_v71(path, seconds=8.0, fps=30, size=(1080, 1920)):
    bg = noir_backdrop(size, seed=11)

    def frames():
        for i in range(int(seconds * fps)):
            t = i / fps
            if t < 4.0:
                yaw = track(t, [(0, -80), (4.0, 80)])
                pitch = roll = 0.0
                label = f"v7.1 TURNTABLE - YAW {yaw:+.0f} deg"
            elif t < 5.0:
                yaw = track(t, [(4.0, 80), (5.0, 24)])
                pitch = roll = 0.0
                label = "v7.1 TURNTABLE - RETURN"
            elif t < 6.4:
                yaw, roll = 24.0, 0.0
                pitch = track(t, [(5.0, 0), (5.5, 24), (6.0, -14),
                                  (6.4, 0)])
                label = f"PITCH {pitch:+.0f} deg (yaw held +24)"
            elif t < 7.4:
                yaw, pitch = 24.0, 0.0
                roll = track(t, [(6.4, 0), (6.8, -16), (7.15, 16),
                                 (7.4, 0)])
                label = f"ROLL {roll:+.0f} deg (yaw held +24)"
            else:
                yaw = track(t, [(7.4, 24), (8.0, 34)])
                pitch, roll = -3.0, 2.0
                label = "SETTLE - DETERMINED"
            st = compose("determined", blink=blink_train(
                t, starts=(1.4, 3.6, 5.8, 7.6)))
            img = render_cell(size, state=st, yaw=yaw, pitch=pitch,
                              roll=roll, backdrop=bg)
            yield _overlay(img, label, "XSX v7.1 - refined 3D head")
    return _write_video(path, frames(), size, fps)


def render_speaking_v71(path, fps=30, size=(1080, 1350)):
    from animation.head3d_motion import viseme_at
    from story.episode import SPEAKING_PROOF
    ep = SPEAKING_PROOF
    bg = noir_backdrop(size, signs=ep.signs, seed=7)

    def frames():
        for i in range(int(ep.seconds * fps)):
            t = i / fps
            prev, cur, w = viseme_at(t, dialogue=ep.dialogue)
            expr = "determined" if t >= 5.6 else "neutral"
            ew = 1.0 if t < 5.6 else min(1.0, (t - 5.6) / 0.5)
            blink = blink_train(t, starts=(0.9, 2.6, 4.3, 5.9))
            gaze = (track(t, [(0, 0), (2.0, -0.45), (3.8, 0.4),
                              (5.6, 0.1), (6.5, 0.25)]),
                    track(t, [(0, 0), (3.0, -0.25), (5.6, 0.15)]))
            st = compose(expr, prev, expr_w=ew, blink=blink,
                         gaze=gaze).blended(
                compose(expr, cur, expr_w=ew, blink=blink, gaze=gaze), w)
            yaw = track(t, [(0, -10), (2.2, 12), (4.4, -6), (6.5, 18)])
            pitch = track(t, [(0, 3), (1.8, 7), (3.6, 0),
                              (5.6, 2), (6.5, -3)])
            roll = track(t, [(0, 0), (2.6, -4), (4.8, 3), (6.5, 0)])
            img = render_cell(size, preset=ep.preset, state=st,
                              yaw=yaw, pitch=pitch, roll=roll,
                              backdrop=bg, focal_mult=1.12,
                              center=(0, -0.22))
            yield _overlay(img, "v7.1 SPEAKING - VISEME LIP-SYNC (silent)",
                           f"viseme {cur}   expression {expr}   t={t:.1f}s")
    return _write_video(path, frames(), size, fps)


# ------------------------------------------------------------- Stages B-F

def render_full(preset, clip, t, size=(640, 860), yaw=0, scene=False,
                offset=(0, 0, 0), prop=None, focal_mult=1.52,
                center_y=2.52, mode="painterly"):
    p, wd = PRESETS[preset]
    pose, st = CLIPS[clip](t)
    meshes = transform_meshes(assemble_character(p, wd, st, pose),
                              yaw=yaw, offset=offset)
    if prop == "envelope" and pose.hold_envelope == 0:
        env = _box((0, 3.70, 0.60), (0.62, 0.42, 0.045),
                   (232, 220, 196), name="envelope-prop")
        meshes += transform_meshes([env], yaw=yaw, offset=offset)
    if scene:
        meshes = street_meshes() + meshes
    img = render_meshes(meshes, size, focal=size[1] * focal_mult,
                        center=(offset[0], center_y), cam_dist=11.5,
                        background=Image.new("RGB", size, (13, 18, 30)),
                        mode=mode)
    if mode == "painterly":
        img = painterly_finish(img, grain=4.0, vignette=0.28)
    return img


def render_character_sheet(path):
    cw, ch = 640, 860
    cells = [
        ("FRONT idle", render_full("detective", "idle", 1.0)),
        ("THREE-QUARTER walk", render_full("detective", "walk", 0.45,
                                           yaw=32)),
        ("PROFILE walk", render_full("detective", "walk", 0.75, yaw=82)),
        ("BACK walk", render_full("detective", "walk", 0.45, yaw=168)),
        ("WALK phase A", render_full("detective", "walk", 0.15, yaw=55)),
        ("WALK phase B", render_full("detective", "walk", 0.45, yaw=55)),
        ("WALK phase C", render_full("detective", "walk", 0.75, yaw=55)),
        ("WALK phase D", render_full("detective", "walk", 1.05, yaw=55)),
    ]
    return _sheet(path, "XSX STUDIO Stage B/C - FULL CHARACTER",
                  "head seated at neck pivot during movement; front/"
                  "3-4/profile/back continuity; walk phases",
                  cells, cols=4, cw=cw, ch=ch)


def render_second_character_sheet(path):
    cw, ch = 640, 860
    cells = []
    for clip, t in (("idle", 1.0), ("wave", 1.2), ("dialogue", 1.4)):
        cells.append((f"DETECTIVE {clip}",
                      render_full("detective", clip, t, yaw=16)))
        cells.append((f"ALT-GIRL {clip} (same engine/clips)",
                      render_full("alt-girl", clip, t, yaw=16)))
    return _sheet(path, "XSX STUDIO Stage D - REUSABLE CHARACTER SYSTEM",
                  "second preset: different proportions/wardrobe, zero "
                  "core changes, identical clips",
                  cells, cols=3, cw=cw, ch=ch)


def render_clips_sheet(path):
    cw, ch = 640, 860
    cells = [
        ("IDLE", render_full("detective", "idle", 1.0, yaw=14)),
        ("WALK", render_full("detective", "walk", 0.6, yaw=48)),
        ("WAVE (alt)", render_full("alt-girl", "wave", 1.2, yaw=10)),
        ("POINT", render_full("detective", "point", 1.2, yaw=20)),
        ("HOLD ENVELOPE (prop)", render_full(
            "detective", "hold-envelope", 1.8, yaw=16, prop="envelope")),
        ("DIALOGUE lip-sync+gesture", render_full(
            "detective", "dialogue", 1.5, yaw=18)),
    ]
    return _sheet(path, "XSX STUDIO Stage E - REUSABLE ACTION CLIPS",
                  "clips produce BodyPose+FaceState for any preset; "
                  "object interaction prop at hand anchor",
                  cells, cols=3, cw=cw, ch=ch)


def render_scene_sheet(path):
    cw, ch = 860, 760

    def scene_cell(yaw, focal=1.35):
        meshes = street_meshes()
        for preset, clip, t, off, cyaw in (
                ("detective", "dialogue", 1.5, (-1.05, 0, 0), 22),
                ("alt-girl", "wave", 1.2, (1.15, 0, -0.5), -18)):
            p, wd = PRESETS[preset]
            pose, st = CLIPS[clip](t)
            meshes += transform_meshes(
                assemble_character(p, wd, st, pose),
                yaw=cyaw + yaw, offset=off)
        img = render_meshes(meshes, (cw, ch), focal=ch * focal,
                            center=(0, 2.45), cam_dist=12.5,
                            background=Image.new("RGB", (cw, ch),
                                                 (11, 16, 28)))
        return painterly_finish(img, grain=4.0, vignette=0.30)

    cells = [("STREET / two characters / dialogue+wave", scene_cell(0)),
             ("STREET / wider camera", scene_cell(0, focal=1.02)),
             ("STREET / closer camera", scene_cell(0, focal=1.75))]
    return _sheet(path, "XSX STUDIO Stage F - SCENE / STORY SYSTEM",
                  "3D street kit + multi-character scene from episode "
                  "config data; camera focal presets",
                  cells, cols=3, cw=cw, ch=ch)


# ---------------------------------------------------------------- Stage G

def render_demo(path, fps=30, size=(1080, 1920)):
    """12s original demo from DEMO episode config: detective walks
    the street holding the envelope, stops, speaks (visemes +
    gesture), alt character enters and waves, both settle to camera.
    Silent; no text intro/outro."""
    ep = DEMO
    street = street_meshes(seed=ep.seed, signs=ep.signs)

    def char(preset, clip, t, yaw, offset, prop=False):
        p, wd = PRESETS[preset]
        pose, st = CLIPS[clip](t)
        meshes = transform_meshes(assemble_character(p, wd, st, pose),
                                  yaw=yaw, offset=offset)
        if prop:
            env = _box((0, 3.70, 0.60), (0.62, 0.42, 0.045),
                       (232, 220, 196), name="envelope-prop")
            meshes += transform_meshes([env], yaw=yaw, offset=offset)
        return meshes

    def frames():
        for i in range(int(ep.seconds * fps)):
            t = i / fps
            if t < 4.0:      # walk in from left, envelope in hands
                x = track(t, [(0, -2.6), (4.0, -0.85)])
                meshes = street + char("detective", "walk", t, 68,
                                       (x, 0, 0))
                label = "XSX STUDIO DEMO - walk"
            elif t < 5.0:    # stop, turn, raise envelope
                yaw = track(t, [(4.0, 68), (5.0, 18)])
                meshes = street + char("detective", "hold-envelope",
                                       t - 4.0 + 0.6, yaw, (-0.85, 0, 0),
                                       prop=True)
                label = "the letter"
            elif t < 8.6:    # dialogue close-ish, gesture + visemes
                meshes = street + char("detective", "dialogue",
                                       t - 5.0, 14, (-0.85, 0, 0))
                label = "dialogue - lip-sync + body"
            elif t < 10.6:   # alt enters right, waves; detective looks
                x = track(t, [(8.6, 3.1), (10.0, 1.25), (10.6, 1.25)])
                clip = "walk" if t < 10.0 else "wave"
                ct = t - 8.6 if t < 10.0 else t - 10.0 + 0.5
                meshes = street + char("detective", "idle", t, 38,
                                       (-0.85, 0, 0)) + char(
                    "alt-girl", clip, ct, -30 if t < 10 else -14,
                    (x, 0, -0.4))
                label = "second character - same engine"
            else:            # settle both to camera
                meshes = street + char("detective", "idle", t, 12,
                                       (-0.85, 0, 0)) + char(
                    "alt-girl", "idle", t, -10, (1.25, 0, -0.4))
                label = "XSX STUDIO - Experiment. Study. Execute."
            focal = size[1] * track(t, [(0, 1.30), (5.0, 1.55),
                                        (8.6, 1.62), (12.0, 1.38)])
            img = render_meshes(
                meshes, size, focal=focal, center=(0, 2.50),
                cam_dist=12.5,
                background=Image.new("RGB", size, (11, 16, 28)))
            img = painterly_finish(img, grain=4.0, vignette=0.30)
            yield _overlay(img, label, f"t={t:.1f}s  silent demo")
    return _write_video(path, frames(), size, fps)


def render_demo_poster(path):
    meshes = street_meshes(seed=DEMO.seed, signs=DEMO.signs)
    for preset, clip, t, yaw, off in (
            ("detective", "dialogue", 1.5, 16, (-0.9, 0, 0)),
            ("alt-girl", "wave", 1.2, -14, (1.2, 0, -0.4))):
        p, wd = PRESETS[preset]
        pose, st = CLIPS[clip](t)
        meshes += transform_meshes(assemble_character(p, wd, st, pose),
                                   yaw=yaw, offset=off)
    size = (1080, 1920)
    img = render_meshes(meshes, size, focal=size[1] * 1.45,
                        center=(0, 2.50), cam_dist=12.5,
                        background=Image.new("RGB", size, (11, 16, 28)))
    img = painterly_finish(img, grain=4.0, vignette=0.30)
    img.save(path)
    return path


STAGE_SHEETS = [
    ("head3d-wireframe-v7-1.png", render_wireframe_v71),
    ("head3d-clay-v7-1.png", render_clay_v71),
    ("head3d-eye-closeup-v7-1.png", render_eye_closeup),
    ("head3d-nose-closeup-v7-1.png", render_nose_closeup),
    ("head3d-mouth-closeup-v7-1.png", render_mouth_closeup),
    ("head3d-expressions-v7-1.png", render_expressions_v71),
    ("head3d-visemes-v7-1.png", render_visemes_v71),
    ("detective-head3d-hero-v7-1.png", render_hero_v71),
    ("character-sheet-stage-c.png", render_character_sheet),
    ("second-character-stage-d.png", render_second_character_sheet),
    ("clips-sheet-stage-e.png", render_clips_sheet),
    ("scene-sheet-stage-f.png", render_scene_sheet),
    ("demo-poster-stage-g.png", render_demo_poster),
]


def render_all_stages(final_dir=FINAL, videos=True):
    os.makedirs(final_dir, exist_ok=True)
    out = []
    for name, fn in STAGE_SHEETS:
        out.append(fn(os.path.join(final_dir, name)))
        print("wrote", out[-1], flush=True)
    if videos:
        for name, fn in (("head3d-turntable-v7-1.mp4",
                          render_turntable_v71),
                         ("head3d-speaking-v7-1.mp4",
                          render_speaking_v71),
                         ("xsx-studio-demo-stage-g.mp4", render_demo)):
            out.append(fn(os.path.join(final_dir, name)))
            print("wrote", out[-1], flush=True)
    return out
