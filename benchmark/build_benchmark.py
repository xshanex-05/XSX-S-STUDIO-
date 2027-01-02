#!/usr/bin/env python3
"""Original multi-shot benchmark project generator.

Builds "The Signal Garden" -- a short original film authored
entirely with XSX modules -- and renders it end to end:

1. a real XSX project (``project.xsx.json``) with a humanoid
   courier and a mechanical gate arm (character_pipeline
   templates), library motions retimed onto a timeline, a
   three-shot director cut list (wide -> medium -> close-up),
   VFX/physics specs and an audio timeline;
2. simulation bakes through the custom solver backend
   (``xsx.sim_vfx``): seeded signal particles and a cloth banner,
   with bake metadata hashes;
3. frames composited with PIL: gradient sky, gate, the courier
   posed by two-bone IK (arms/legs, foot targets from the walk
   motion, hand target + grip from the reach motion, facial
   expression channels), the mechanical arm, cloth banner points
   and particle effects -- with hard camera cuts between shots
   (different framing/palette) and a dolly inside each shot;
4. synthesized WAV stems mixed with ``xsx.audio_analysis.mix_wavs``;
5. an MP4 export via ffmpeg, verified with ffprobe
   (``xsx.render.parse_ffprobe``);
6. an evidence manifest (``evidence.json``) recording file hashes,
   the project content hash, bake hashes, probe results and
   pass/fail checks.  Nothing in the manifest is claimed that was
   not measured from the files just written.

Everything is deterministic for a given seed/size: same inputs,
same frames, same hashes (ffmpeg encoder metadata aside).

Usage:
    python benchmark/build_benchmark.py --out /tmp/signal-garden
    python benchmark/build_benchmark.py --out out --width 640 \
        --height 360 --fps 24 --frames-per-shot 24
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any, Optional

# Runnable as a plain script from anywhere: repo root on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xsx.audio_analysis import analyze_wav, mix_wavs  # noqa: E402
from xsx.camera import Camera, Director, ShotSpec  # noqa: E402
from xsx.character_pipeline import (MotionLibrary, character_template,  # noqa: E402
                                    expression_pose, retime_motion,
                                    solve_limb, validate_rig)
from xsx.deform import DeformerSpec, SkinWeights  # noqa: E402
from xsx.errors import ValidationError  # noqa: E402
from xsx.look import LightSpec, LightingRig, MaterialSpec  # noqa: E402
from xsx.motion import Placement, Timeline, TimelineLayer  # noqa: E402
from xsx.project import Asset, Project  # noqa: E402
from xsx.render import ExportSpec, RenderSpec, ffprobe_command, parse_ffprobe  # noqa: E402
from xsx.scene import Node, Scene, SceneGraph, Transform  # noqa: E402
from xsx.sim_vfx import CustomSolverBackend, SimRequest, plan_bakes  # noqa: E402
from xsx.specs import (ArtDirection, AudioClipSpec, AudioSpec,  # noqa: E402
                       AudioTrackSpec, BehaviourSpec, EnvironmentSpec,
                       PhysicsBodySpec, PhysicsSpec, VFXSpec)

TITLE = "The Signal Garden"
SAMPLE_RATE = 22050

# Shot design: (id, scale, purpose, palette top, palette bottom,
#               camera centre x, camera scale, lens mm)
SHOTS = (
    ("establish", "wide", "establish the garden gate and courier",
     (24, 38, 74), (86, 128, 116), 0.0, 0.62, 32.0),
    ("handoff", "medium", "courier hands the signal seed to the arm",
     (38, 30, 78), (122, 96, 92), 0.35, 1.0, 50.0),
    ("signal", "close_up", "the seed lights and particles rise",
     (16, 24, 58), (70, 92, 110), 0.62, 1.2, 85.0),
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_entry(root: Path, path: Path) -> dict[str, Any]:
    return {"path": str(path.relative_to(root)),
            "bytes": path.stat().st_size, "sha256": _sha256(path)}


# ------------------------------------------------------------- project
def build_project(width: int, height: int, fps: float,
                  frames_per_shot: int,
                  asset_hashes: dict[str, str]) -> Project:
    """The benchmark project, authored through the public XSX API."""
    shot_seconds = frames_per_shot / fps
    duration = shot_seconds * len(SHOTS)
    courier_template = character_template("humanoid", "courier_rig")
    arm_template = character_template("mechanical", "gate_arm_rig",
                                      joints=3)
    for template in (courier_template, arm_template):
        validate_rig(template.rig).raise_if_invalid()
    courier = courier_template.build("courier")
    courier.node_id = "courier_node"
    gate_arm = arm_template.build("gate_arm")
    gate_arm.node_id = "gate_arm_node"

    library = MotionLibrary()
    walk = retime_motion(library.get("walk_in_place"),
                         target_duration=shot_seconds,
                         name="courier_walk")
    reach = retime_motion(library.get("reach_grasp"),
                          target_duration=shot_seconds,
                          name="courier_reach")
    sweep = retime_motion(library.get("mechanical_sweep"),
                          target_duration=duration, name="arm_sweep")
    idle = retime_motion(library.get("idle_breath"),
                         target_duration=shot_seconds,
                         name="courier_idle")
    timeline = Timeline(duration=duration, fps=fps, layers=[
        TimelineLayer(name="courier", placements=[
            Placement(id="walk_a", motion="courier_walk", start=0.0),
            Placement(id="reach_a", motion="courier_reach",
                      start=shot_seconds),
            Placement(id="idle_a", motion="courier_idle",
                      start=shot_seconds * 2),
        ]),
        TimelineLayer(name="gate_arm", placements=[
            Placement(id="sweep_a", motion="arm_sweep", start=0.0),
        ]),
    ])
    shots = []
    for index, (shot_id, scale, purpose, _top, _bottom,
                centre_x, _zoom, lens) in enumerate(SHOTS):
        start = index * shot_seconds
        shots.append(ShotSpec(
            id=shot_id, start=start, end=start + shot_seconds,
            subject="courier", purpose=purpose, scale=scale,
            camera_id="cam_main", scene_id="garden",
            cam_start=(centre_x - 0.4, -6.5 + index * 1.6, 1.7),
            cam_end=(centre_x - 0.1, -5.8 + index * 1.6, 1.6),
            target=(centre_x, 0.0, 1.1), lens_mm=lens,
            action_phase=(index / len(SHOTS),
                          (index + 1) / len(SHOTS))))
    # Short benchmark renders use shots under the director's 0.75s
    # readability floor; that is an explicit, serialized choice for
    # this generator, not a silent validation bypass.
    director = Director(
        shots=shots, duration=duration,
        options={"min_shot_length": min(0.75, shot_seconds)})
    director.require_valid()

    scene = Scene(name="garden", camera_id="cam_main",
                  duration=duration, graph=SceneGraph([
                      Node(id="set", kind="group"),
                      Node(id="ground", kind="mesh", parent_id="set",
                           material_id="ground_mat"),
                      Node(id="gate", kind="mesh", parent_id="set",
                           material_id="gate_mat",
                           transform=Transform(location=(1.1, 0, 0))),
                      Node(id="courier_node", kind="character",
                           parent_id="set", character_id="courier"),
                      Node(id="gate_arm_node", kind="character",
                           parent_id="set", character_id="gate_arm",
                           transform=Transform(location=(1.1, 0, 0))),
                      Node(id="seed", kind="prop", parent_id="set",
                           material_id="seed_mat",
                           transform=Transform(
                               location=(0.75, 0.2, 1.25))),
                      Node(id="signal_emitter", kind="empty",
                           parent_id="set",
                           transform=Transform(
                               location=(0.75, 0.2, 1.3))),
                      Node(id="banner", kind="mesh", parent_id="set",
                           material_id="banner_mat",
                           transform=Transform(
                               location=(0.55, 0, 2.05))),
                      Node(id="key_light_node", kind="light",
                           parent_id="set", light_id="key",
                           transform=Transform(
                               location=(2.5, -2.0, 3.2))),
                  ]))
    assets = [Asset(id=asset_id, kind="audio",
                    path=f"assets/{asset_id}.wav",
                    sha256=digest)
              for asset_id, digest in sorted(asset_hashes.items())]
    audio = AudioSpec(sample_rate=SAMPLE_RATE, tracks=[
        AudioTrackSpec(id="pad", kind="music", pan=-0.15, clips=[
            AudioClipSpec(id="pad_main", asset_id="pad", start=0.0,
                          duration=duration, gain_db=-9.0,
                          fade_in=min(0.3, duration / 4),
                          fade_out=min(0.4, duration / 4))]),
        AudioTrackSpec(id="pluck", kind="effects", pan=0.25, clips=[
            AudioClipSpec(id="pluck_main", asset_id="pluck",
                          start=shot_seconds, duration=shot_seconds,
                          gain_db=-6.0)]),
        AudioTrackSpec(id="servo", kind="effects", pan=0.45, clips=[
            AudioClipSpec(id="servo_main", asset_id="servo",
                          start=shot_seconds * 2,
                          duration=shot_seconds, gain_db=-12.0)]),
    ])
    return Project(
        name=TITLE,
        idea="A courier carries a glowing signal seed through a "
             "garden gate tended by a mechanical arm.",
        dimension="3d",
        project_types=("3d_stylized", "human", "mechanical", "vfx",
                       "multi_character", "scene"),
        fps=fps, duration=duration,
        art_direction=ArtDirection(
            style="flat-shaded storybook night garden",
            tags=("stylized", "painterly"),
            palette=((0.10, 0.16, 0.32), (0.36, 0.52, 0.46),
                     (0.98, 0.78, 0.35)),
            mood="quiet wonder"),
        environment=EnvironmentSpec(
            name="signal garden", kind="exterior",
            description="hedge gate, stone path, night sky",
            time_of_day="night"),
        assets=assets, scenes=[scene],
        characters=[courier, gate_arm],
        motions=[walk, reach, sweep, idle], timeline=timeline,
        behaviours=[BehaviourSpec(character_id="courier",
                                  parameters={"carrying": "seed"})],
        cameras=[Camera(name="cam_main", position=(0, -6.5, 1.7),
                        target=(0, 0, 1.1), lens_mm=40.0)],
        director=director,
        materials=[MaterialSpec(name="ground_mat", family="clay",
                                overrides={"base_color": (0.2, 0.34, 0.26)}),
                   MaterialSpec(name="gate_mat", family="wood",
                                overrides={"base_color": (0.32, 0.22, 0.14)}),
                   MaterialSpec(name="seed_mat", family="clay",
                                overrides={"base_color": (0.98, 0.78, 0.35)}),
                   MaterialSpec(name="banner_mat", family="fabric",
                                overrides={"base_color": (0.55, 0.2, 0.3)})],
        lighting=LightingRig(name="night", lights=[
            LightSpec(name="key", kind="area", position=(2.5, -2, 3.2),
                      intensity=500.0),
            LightSpec(name="rim", kind="spot", position=(-2, 2.5, 2.4),
                      color=(0.6, 0.8, 1.0), intensity=260.0)]),
        audio=audio,
        vfx=[VFXSpec(id="signal_particles", kind="magic",
                     emitter_node_id="signal_emitter",
                     start=shot_seconds * 2, end=duration, seed=11,
                     parameters={"count": 180, "velocity": 0.9,
                                 "size": 0.035,
                                 "color": [1.0, 0.82, 0.4]}),
             VFXSpec(id="gate_banner", kind="cloth",
                     emitter_node_id="banner", seed=5,
                     parameters={"quality": 5, "mass": 0.25})],
        physics=PhysicsSpec(bodies=[
            PhysicsBodySpec(node_id="seed", kind="rigid", mass_kg=0.2,
                            collision_shape="sphere",
                            restitution=0.35)]),
        deformers=[DeformerSpec(
            id="courier_skin", kind="armature_skin",
            target_node_id="courier_node", rig_name="courier_rig",
            skin=SkinWeights.normalized({
                "torso": {"spine": 0.6, "chest": 0.4},
                "arm_R": {"upper_arm.R": 0.7, "forearm.R": 0.3}}))],
        render_spec=RenderSpec(width=width, height=height, fps=fps,
                               engine="vector2d", samples=1,
                               output_dir="frames"),
        export_spec=ExportSpec(output_path="export/signal_garden.mp4"),
        backend="custom",
        metadata={"benchmark": True,
                  "generator": "benchmark/build_benchmark.py",
                  "shots": [s[0] for s in SHOTS]})


# --------------------------------------------------------------- audio
def _write_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(
        struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767))
        for s in samples)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(frames)


def synthesize_stems(out: Path, duration: float,
                     shot_seconds: float) -> dict[str, Path]:
    """Deterministic synthesized stems (no external audio)."""
    total = int(duration * SAMPLE_RATE)
    shot = int(shot_seconds * SAMPLE_RATE)
    pad, pluck, servo = [], [], []
    state = 0x5EED
    for index in range(total):
        t = index / SAMPLE_RATE
        pad.append(0.32 * math.sin(2 * math.pi * 196.0 * t)
                   + 0.22 * math.sin(2 * math.pi * 294.0 * t + 0.4)
                   + 0.14 * math.sin(2 * math.pi * 392.0 * t + 0.9))
    for index in range(shot):
        t = index / SAMPLE_RATE
        envelope = math.exp(-3.0 * t / max(shot_seconds, 0.01))
        pluck.append(envelope * (
            0.6 * math.sin(2 * math.pi * 659.25 * t)
            + 0.3 * math.sin(2 * math.pi * 987.77 * t)))
        state = (1103515245 * state + 12345) % (2 ** 31)
        noise = state / 2 ** 30 - 1.0
        servo.append(0.18 * math.sin(
            2 * math.pi * (90.0 + 140.0 * t / max(shot_seconds, 0.01))
            * t) + 0.05 * noise)
    paths = {}
    for name, samples in (("pad", pad), ("pluck", pluck),
                          ("servo", servo)):
        path = out / "assets" / f"{name}.wav"
        _write_wav(path, samples)
        paths[name] = path
    return paths


# -------------------------------------------------------------- frames
class _Camera2D:
    """World (x, z) metres -> screen pixels for one shot, with a
    slow dolly (centre/scale ease across the shot)."""

    def __init__(self, width: int, height: int, centre_x: float,
                 zoom: float, progress: float) -> None:
        self.width, self.height = width, height
        self.centre_x = centre_x + 0.18 * progress
        self.scale = (height / 2.6) * zoom * (1.0 + 0.08 * progress)
        self.ground_y = height * 0.86

    def point(self, x: float, z: float) -> tuple[float, float]:
        return (self.width / 2 + (x - self.centre_x) * self.scale,
                self.ground_y - z * self.scale)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix_colour(a: tuple[int, int, int], b: tuple[int, int, int],
                t: float) -> tuple[int, int, int]:
    return tuple(int(_lerp(a[i], b[i], t)) for i in range(3))  # type: ignore[return-value]


def render_frames(out: Path, project: Project, width: int,
                  height: int, fps: float, frames_per_shot: int,
                  particle_frames: list[dict[str, Any]],
                  cloth_frames: list[dict[str, Any]],
                  seed: int) -> list[Path]:
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise ValidationError(
            "benchmark frame rendering needs Pillow (PIL); "
            f"import failed: {exc}") from exc
    courier_rig = project.character("courier").rig
    motions = project.motions_by_name
    shot_seconds = frames_per_shot / fps
    total_frames = frames_per_shot * len(SHOTS)
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for frame_index in range(total_frames):
        shot_index = min(frame_index // frames_per_shot,
                         len(SHOTS) - 1)
        local = (frame_index % frames_per_shot) / frames_per_shot
        time = frame_index / fps
        shot_id, _scale_name, _purpose, top, bottom, centre_x, \
            zoom, _lens = SHOTS[shot_index]
        cam = _Camera2D(width, height, centre_x, zoom, local)
        image = Image.new("RGB", (width, height), top)
        draw = ImageDraw.Draw(image, "RGBA")
        for row in range(height):  # vertical gradient sky
            draw.line([(0, row), (width, row)],
                      fill=_mix_colour(top, bottom, row / height))
        # Stars (deterministic per seed).
        state = seed + 97
        for _ in range(70):
            state = (1103515245 * state + 12345) % (2 ** 31)
            sx = state % width
            state = (1103515245 * state + 12345) % (2 ** 31)
            sy = state % max(1, int(height * 0.55))
            draw.point((sx, sy), fill=(235, 240, 255, 200))
        # Moon + hills + ground.
        moon = cam.point(centre_x - 1.5, 2.45)
        r = max(6, int(height * 0.055))
        draw.ellipse([moon[0] - r, moon[1] - r, moon[0] + r,
                      moon[1] + r], fill=(238, 232, 205))
        draw.rectangle([0, cam.ground_y, width, height],
                       fill=(34, 58, 44))
        for hill_x, hill_h in ((-1.8, 0.55), (0.2, 0.4), (2.0, 0.62)):
            base = cam.point(hill_x, 0.0)
            peak = cam.point(hill_x, hill_h)
            draw.polygon([(base[0] - cam.scale, base[1]),
                          (peak[0], peak[1]),
                          (base[0] + cam.scale, base[1])],
                         fill=(44, 76, 62, 220))
        # Gate arch at x=1.1.
        gate_l = cam.point(0.55, 0.0)
        gate_r = cam.point(1.65, 0.0)
        gate_top = cam.point(1.1, 2.15)
        post_w = max(3, int(cam.scale * 0.07))
        draw.line([gate_l, (gate_l[0], gate_top[1])],
                  fill=(92, 64, 40), width=post_w)
        draw.line([gate_r, (gate_r[0], gate_top[1])],
                  fill=(92, 64, 40), width=post_w)
        draw.line([(gate_l[0], gate_top[1]),
                   (gate_r[0], gate_top[1])],
                  fill=(92, 64, 40), width=post_w)
        # Cloth banner from the sim bake (grid points -> polygon).
        cloth_state = cloth_frames[min(frame_index,
                                       len(cloth_frames) - 1)]["state"]
        positions = cloth_state.get("positions", [])
        cols = cloth_state.get("cols", 0)
        if positions and cols:
            rows = len(positions) // cols
            outline = [cam.point(p[0], p[2])
                       for p in positions[:cols]]
            outline += [cam.point(positions[(rows - 1) * cols + c][0],
                                  positions[(rows - 1) * cols + c][2])
                        for c in reversed(range(cols))]
            draw.polygon(outline, fill=(150, 54, 76, 235))

        # --- courier, posed by IK from the library motions
        if shot_index == 0:
            courier_x = _lerp(-0.9, 0.15, local)
            walk_pose = motions["courier_walk"].sample(
                local * shot_seconds)
            foot_l = walk_pose.get("foot.L.target", (0.12, 0, 0.02))
            foot_r = walk_pose.get("foot.R.target", (-0.12, 0, 0.02))
            root = walk_pose.get("root.position", (0, 0, 0.93))
            hand_target = (courier_x + 0.38, 0.25, 1.18)
            grip = 0.7
            expression = "determined"
        elif shot_index == 1:
            courier_x = 0.15
            reach_pose = motions["courier_reach"].sample(
                local * shot_seconds)
            target = reach_pose.get("hand.R.target", (0.15, 0.5, 1.2))
            hand_target = (courier_x + float(target[0]) + 0.25,
                           float(target[1]), float(target[2]))
            grip = float(reach_pose.get("hand.R.grip", 0.2))
            foot_l, foot_r = (0.12, 0, 0.02), (-0.12, 0, 0.02)
            root = (0, 0, 0.95)
            expression = "focused"
        else:
            courier_x = 0.3
            hand_target = (courier_x + 0.45, 0.3, 1.32)
            grip = 0.15
            foot_l, foot_r = (0.12, 0, 0.02), (-0.12, 0, 0.02)
            root = (0, 0, 0.95)
            expression = "smile"
        root_z = float(root[2]) if isinstance(root, tuple) else 0.95
        pelvis = (courier_x, 0.0, root_z)
        chest = (courier_x + 0.03, 0.0, root_z + 0.48)
        head = (courier_x + 0.05, 0.0, root_z + 0.72)
        limb_w = max(3, int(cam.scale * 0.055))
        # Legs: hip -> knee (IK) -> ankle, from walk foot targets.
        for side, foot in (("L", foot_l), ("R", foot_r)):
            ankle = (courier_x + float(foot[1]) * 0.9, 0.0,
                     max(0.05, float(foot[2]) + 0.05))
            hip = (courier_x, 0.0, root_z)
            solve = solve_limb(courier_rig, f"leg.{side}", ankle,
                               pole=(courier_x + 0.6, 0.0, root_z - 0.4),
                               root=hip)
            points = [cam.point(p[0], p[2]) for p in solve.points]
            draw.line(points, fill=(46, 52, 84), width=limb_w,
                      joint="curve")
            toe = cam.point(ankle[0] + 0.13, max(0.02, ankle[2] - 0.04))
            draw.line([points[-1], toe], fill=(30, 30, 40),
                      width=max(2, limb_w - 1))
        # Torso + coat.
        draw.line([cam.point(pelvis[0], pelvis[2]),
                   cam.point(chest[0], chest[2])],
                  fill=(196, 92, 64), width=int(limb_w * 2.2))
        # Arms: right hand to the target, left arm counter-swing.
        shoulder_r = (chest[0], 0.0, chest[2] + 0.04)
        solve_r = solve_limb(courier_rig, "arm.R", hand_target,
                             pole=(courier_x - 0.2, -0.6, 0.9),
                             root=shoulder_r)
        draw.line([cam.point(p[0], p[2]) for p in solve_r.points],
                  fill=(196, 92, 64), width=limb_w, joint="curve")
        swing = 0.22 * math.sin(2 * math.pi * local * 2) \
            if shot_index == 0 else -0.08
        hand_l = (courier_x - 0.3 + swing, 0.0, 0.92)
        solve_l = solve_limb(courier_rig, "arm.L", hand_l,
                             pole=(courier_x - 0.5, -0.6, 0.9),
                             root=shoulder_r)
        draw.line([cam.point(p[0], p[2]) for p in solve_l.points],
                  fill=(168, 76, 54), width=limb_w, joint="curve")
        # Head + face from expression channels.
        face = expression_pose(courier_rig, expression)
        head_px = cam.point(head[0], head[2])
        head_r = max(7, int(cam.scale * 0.14))
        draw.ellipse([head_px[0] - head_r, head_px[1] - head_r,
                      head_px[0] + head_r, head_px[1] + head_r],
                     fill=(232, 190, 158))
        draw.arc([head_px[0] - head_r, head_px[1] - head_r * 1.15,
                  head_px[0] + head_r, head_px[1] + head_r * 0.4],
                 start=180, end=360, fill=(52, 38, 34),
                 width=max(2, head_r // 3))
        eye_y = head_px[1] - head_r * 0.1
        for eye_x in (head_px[0] + head_r * 0.18,
                      head_px[0] + head_r * 0.55):
            lid = max(0.15, face.get("lid_open", 1.0))
            draw.ellipse([eye_x - 2, eye_y - 3 * lid,
                          eye_x + 2, eye_y + 3 * lid],
                         fill=(30, 26, 30))
        smile = face.get("smile", 0.0)
        mouth_y = head_px[1] + head_r * 0.42
        draw.arc([head_px[0] + head_r * 0.05,
                  mouth_y - head_r * 0.28 * abs(smile),
                  head_px[0] + head_r * 0.62,
                  mouth_y + head_r * 0.34 * abs(smile) + 2],
                 start=15 if smile >= 0 else 195,
                 end=165 if smile >= 0 else 345,
                 fill=(120, 62, 52), width=2)
        # Signal seed in the right hand (glow grows in shot 3).
        hand_px = cam.point(solve_r.end[0], solve_r.end[2])
        glow = 0.35 + (0.65 * local if shot_index == 2 else 0.25)
        for radius, alpha in ((26, 36), (17, 60), (10, 110)):
            rr = radius * glow * (height / 360.0 + 0.4)
            draw.ellipse([hand_px[0] - rr, hand_px[1] - rr,
                          hand_px[0] + rr, hand_px[1] + rr],
                         fill=(255, 205, 92, alpha))
        seed_r = max(3, int(cam.scale * 0.045))
        draw.ellipse([hand_px[0] - seed_r, hand_px[1] - seed_r,
                      hand_px[0] + seed_r, hand_px[1] + seed_r],
                     fill=(255, 220, 130))

        # --- mechanical gate arm (FK from the sweep motion)
        sweep_pose = motions["arm_sweep"].sample(
            min(time, motions["arm_sweep"].duration))
        turret = sweep_pose.get("turret.rotation_deg", (0, 0, 0))
        yaw = math.radians(float(turret[2]) if isinstance(turret, tuple)
                           else 0.0)
        gripper_open = float(sweep_pose.get("gripper.open", 1.0))
        base_x = 1.35
        base = cam.point(base_x, 0.0)
        draw.rectangle([base[0] - cam.scale * 0.16, base[1] - cam.scale * 0.3,
                        base[0] + cam.scale * 0.16, base[1]],
                       fill=(88, 96, 112))
        joint = (base_x, 0.32)
        reach_down = 0.55 + 0.3 * math.sin(math.pi * min(1.0, local
                                        + shot_index * 0.33))
        elbow = (base_x - 0.42, 0.32 + reach_down)
        wrist = (elbow[0] - 0.34 + 0.1 * math.sin(yaw),
                 elbow[1] - 0.28 + 0.12 * math.cos(yaw))
        arm_points = [cam.point(base_x, 0.3), cam.point(*joint),
                      cam.point(*elbow), cam.point(*wrist)]
        draw.line(arm_points, fill=(150, 160, 178),
                  width=max(3, int(cam.scale * 0.07)), joint="curve")
        for point in arm_points[1:]:
            jr = max(3, int(cam.scale * 0.045))
            draw.ellipse([point[0] - jr, point[1] - jr,
                          point[0] + jr, point[1] + jr],
                         fill=(210, 170, 80))
        # Gripper fingers open/close with the motion channel.
        spread = 0.04 + 0.09 * gripper_open
        for sign in (-1, 1):
            tip = cam.point(wrist[0] - 0.14, wrist[1] + sign * spread)
            draw.line([arm_points[-1], tip], fill=(120, 128, 144),
                      width=max(2, limb_w - 1))

        # --- signal particles from the sim bake.  The effect's
        # authored start is shot 3, so earlier frames show none
        # even though the bake itself covers the whole timeline.
        particle_state = particle_frames[
            min(frame_index, len(particle_frames) - 1)]["state"]
        visible_particles = (particle_state.get("particles", [])
                             if shot_index == len(SHOTS) - 1 else [])
        for particle in visible_particles:
            pos = particle["position"]
            px, py = cam.point(pos[0], pos[2])
            if not (0 <= px < width and 0 <= py < height):
                continue
            age_ratio = particle["age"] / max(particle["lifetime"], 1e-6)
            alpha = int(230 * max(0.0, 1.0 - age_ratio))
            pr = max(1, min(4, int(particle["size"] * cam.scale)))
            draw.ellipse([px - pr, py - pr, px + pr, py + pr],
                         fill=(255, 214, 110, alpha))
        # Shot label (small, bottom-left) + letterbox-safe border.
        draw.text((8, height - 16),
                  f"{shot_index + 1}. {shot_id}",
                  fill=(235, 238, 245, 220))
        path = frames_dir / f"frame_{frame_index + 1:04d}.png"
        image.save(path)
        written.append(path)
    return written


# -------------------------------------------------------------- export
def export_mp4(out: Path, frames_dir: Path, audio_path: Path,
               fps: float, frame_count: int) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValidationError(
            "benchmark export needs ffmpeg on PATH; not found")
    target = out / "export" / "signal_garden.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    duration = frame_count / fps
    command = [ffmpeg, "-y", "-framerate", str(fps),
               "-start_number", "1",
               "-i", str(frames_dir / "frame_%04d.png"),
               "-i", str(audio_path),
               "-frames:v", str(frame_count),
               "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-r", str(fps), "-c:a", "aac", "-b:a", "128k",
               "-t", f"{duration:.6f}", str(target)]
    completed = subprocess.run(command, capture_output=True,
                               text=True, timeout=300)
    if completed.returncode != 0 or not target.exists():
        raise ValidationError(
            "ffmpeg export failed: "
            + (completed.stderr or completed.stdout)[-2000:])
    return target


def probe_mp4(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise ValidationError(
            "benchmark verification needs ffprobe on PATH; not found")
    completed = subprocess.run(ffprobe_command(str(path), ffprobe),
                               capture_output=True, text=True,
                               timeout=60)
    if completed.returncode != 0:
        raise ValidationError(
            f"ffprobe failed: {completed.stderr[-1000:]}")
    result = parse_ffprobe(completed.stdout)
    return {"duration": result.duration, "width": result.width,
            "height": result.height, "fps": result.fps,
            "video_codec": result.video_codec,
            "audio_codec": result.audio_codec,
            "frame_count": result.frame_count,
            "stream_count": len(result.streams)}


# ---------------------------------------------------------------- main
def build_benchmark(out_dir: Union[str, Path], *, width: int = 480,
                    height: int = 270, fps: float = 12.0,
                    frames_per_shot: int = 16,
                    seed: int = 11) -> dict[str, Any]:
    """Generate the whole benchmark; returns the evidence manifest."""
    if width < 64 or height < 64 or width % 2 or height % 2:
        raise ValidationError(
            "benchmark width/height must be even and >= 64 "
            "(yuv420p export)")
    if fps <= 0 or frames_per_shot < 2:
        raise ValidationError("fps > 0 and frames_per_shot >= 2 needed")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shot_seconds = frames_per_shot / fps
    duration = shot_seconds * len(SHOTS)
    total_frames = frames_per_shot * len(SHOTS)

    stems = synthesize_stems(out, duration, shot_seconds)
    asset_hashes = {name: _sha256(path)
                    for name, path in stems.items()}
    project = build_project(width, height, fps, frames_per_shot,
                            asset_hashes)
    project_path = project.save(out / "project")
    # Reopen proves the saved JSON round-trips through the loader.
    reopened = Project.open(out / "project")

    backend = CustomSolverBackend()
    particle_request = SimRequest(
        id="signal_particles", kind="magic", seed=seed,
        node_id="signal_emitter", start=shot_seconds * 2,
        end=duration,
        parameters={"count": 180, "velocity": 0.9, "size": 0.035,
                    "color": [1.0, 0.82, 0.4]},
        execution={"origin": (0.78, 0.2, 1.32),
                   "direction": (0.15, 0.0, 1.0), "rate": 90.0,
                   "spread_degrees": 38.0})
    cloth_request = SimRequest(
        id="gate_banner", kind="cloth", seed=5, node_id="banner",
        parameters={"quality": 5, "mass": 0.25},
        execution={"origin": (0.62, 0.0, 2.08), "cols": 7,
                   "rows": 4, "spacing": 0.13,
                   "wind": (0.35, 0.0, 0.05)})
    metadata = plan_bakes([particle_request, cloth_request],
                          backend="custom", quality="final", fps=fps,
                          duration=duration)
    particle_bake = backend.run(
        particle_request, quality="final", fps=fps,
        duration=duration, out_dir=out / "cache" / "sim")
    cloth_bake = backend.run(
        cloth_request, quality="final", fps=fps, duration=duration,
        out_dir=out / "cache" / "sim")

    frame_paths = render_frames(
        out, project, width, height, fps, frames_per_shot,
        particle_bake.document["frames"],
        cloth_bake.document["frames"], seed)

    mix_path = out / "audio" / "mix.wav"
    mix = mix_wavs([
        {"path": str(stems["pad"]), "start": 0.0, "gain_db": -9.0,
         "pan": -0.15, "fade_in": min(0.3, duration / 4),
         "fade_out": min(0.4, duration / 4), "duration": duration},
        {"path": str(stems["pluck"]), "start": shot_seconds,
         "gain_db": -6.0, "pan": 0.25, "duration": shot_seconds},
        {"path": str(stems["servo"]), "start": shot_seconds * 2,
         "gain_db": -12.0, "pan": 0.45, "duration": shot_seconds},
    ], mix_path)
    waveform = analyze_wav(mix_path)

    mp4_path = export_mp4(out, out / "frames", mix_path, fps,
                          total_frames)
    probe = probe_mp4(mp4_path)

    shot_frame_hashes = {}
    for index, shot in enumerate(SHOTS):
        first = frame_paths[index * frames_per_shot]
        shot_frame_hashes[shot[0]] = _sha256(first)
    checks = {
        "project_round_trip": reopened.content_hash()
        == project.content_hash(),
        "director_valid": project.director.validate() == [],
        "frame_count": len(frame_paths) == total_frames,
        "shots_visually_distinct":
            len(set(shot_frame_hashes.values())) == len(SHOTS),
        "particle_bake_executed": particle_bake.executed
        and len(particle_bake.document["frames"]) == total_frames,
        "cloth_bake_executed": cloth_bake.executed
        and len(cloth_bake.document["frames"]) == total_frames,
        "audio_mix_duration": abs(mix["duration"] - duration) < 0.05,
        "audio_not_silent": waveform.peak_dbfs > -40.0,
        "mp4_video_stream": probe["video_codec"] == "h264"
        and probe["width"] == width and probe["height"] == height,
        "mp4_audio_stream": probe["audio_codec"] == "aac",
        "mp4_duration": probe["duration"] is not None
        and abs(probe["duration"] - duration) < 0.35,
    }
    evidence = {
        "format": "xsx-benchmark-evidence", "version": 1,
        "title": TITLE,
        "parameters": {"width": width, "height": height, "fps": fps,
                       "frames_per_shot": frames_per_shot,
                       "shots": [s[0] for s in SHOTS],
                       "total_frames": total_frames,
                       "duration_seconds": duration, "seed": seed},
        "project": {"file": _file_entry(out, project_path),
                    "content_hash": project.content_hash(),
                    "characters": [c.name for c in project.characters],
                    "motions": [m.name for m in project.motions],
                    "director_cuts": project.director.cut_list()},
        "bakes": [m.to_dict() for m in metadata],
        "bake_files": [
            _file_entry(out, Path(particle_bake.frames_path)),
            _file_entry(out, Path(cloth_bake.frames_path))],
        "frames": {"count": len(frame_paths),
                   "first": _file_entry(out, frame_paths[0]),
                   "last": _file_entry(out, frame_paths[-1]),
                   "shot_first_frame_sha256": shot_frame_hashes},
        "audio": {"stems": {name: _file_entry(out, path)
                            for name, path in sorted(stems.items())},
                  "mix": _file_entry(out, mix_path),
                  "mix_report": mix,
                  "peak_dbfs": waveform.peak_dbfs,
                  "rms_dbfs": waveform.rms_dbfs},
        "export": {"file": _file_entry(out, mp4_path),
                   "ffprobe": probe},
        "checks": checks,
        "ok": all(checks.values()),
    }
    evidence_path = out / "evidence.json"
    evidence_path.write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    if not evidence["ok"]:
        failed = [name for name, passed in checks.items() if not passed]
        raise ValidationError(
            f"benchmark checks failed: {failed} "
            f"(evidence written to {evidence_path})")
    return evidence


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the original multi-shot XSX benchmark "
                    "project, render it, export MP4 and write an "
                    "evidence manifest.")
    parser.add_argument("--out", default="benchmark-output",
                        help="output directory")
    parser.add_argument("--width", type=int, default=480)
    parser.add_argument("--height", type=int, default=270)
    parser.add_argument("--fps", type=float, default=12.0)
    parser.add_argument("--frames-per-shot", type=int, default=16)
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args(argv)
    evidence = build_benchmark(
        args.out, width=args.width, height=args.height, fps=args.fps,
        frames_per_shot=args.frames_per_shot, seed=args.seed)
    print(f"{TITLE}: {evidence['parameters']['total_frames']} frames, "
          f"{evidence['parameters']['duration_seconds']:.2f}s, "
          f"checks ok={evidence['ok']}")
    print(f"project: {Path(args.out) / 'project' / 'project.xsx.json'}")
    print(f"export:  {Path(args.out) / evidence['export']['file']['path']}")
    print(f"evidence: {Path(args.out) / 'evidence.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
