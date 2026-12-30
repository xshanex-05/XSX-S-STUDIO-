"""Generic story renderer: any StoryConfig -> finished MP4.

Frame pipeline (shared by all stories): story frame_fn(t)
returns world meshes -> camera orbit -> depth-buffer render
with the story LightRig -> story grade -> painterly finish ->
fade.  Audio: story score -> two-pass loudnorm mux to
-14 LUFS / TP <= -1.5, verified on the delivered file
(same method as the v15/v16 demo).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from production.kit import apply_camera, fade, shot_at
from rendering.mesh_renderer import painterly_finish, render_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final", "production")
SIZE = (1080, 1920)
FPS = 30


@dataclass
class StoryConfig:
    name: str                 # registry key / file stem
    title: str
    duration: float
    shots: list               # list[kit.Shot]
    frame_fn: object          # t -> (meshes, background Image)
    audio_fn: object          # duration -> stereo float buffer
    grade_fn: object          # Image -> Image
    light_rig: object         # mesh_renderer.LightRig
    poster_t: float = 5.0
    strip_times: dict = field(default_factory=dict)
    contact_times: list = field(default_factory=list)


def render_frame(config: StoryConfig, t: float) -> Image.Image:
    meshes, bg = config.frame_fn(t)
    cam = shot_at(config.shots, t).camera_at(t)
    meshes = apply_camera(meshes, cam)
    img = render_meshes(
        meshes, SIZE, focal=SIZE[1] * cam["focal_k"],
        center=(cam["cx"], cam["cy"]), cam_dist=cam["cam_dist"],
        background=bg, mode="painterly",
        light_rig=config.light_rig)
    img = painterly_finish(config.grade_fn(img), grain=2.2,
                           vignette=0.34)
    # fade in/out only; shot changes are hard cinematic cuts
    k = min(t / 0.6, (config.duration - t) / 0.9, 1.0)
    return fade(img, max(k, 0.0))


def _measure(path):
    meas = subprocess.run(
        ["ffmpeg", "-i", path, "-map", "0:a", "-af",
         "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    return json.loads(meas.stderr[meas.stderr.rindex("{"):
                                   meas.stderr.rindex("}") + 1])


def loudnorm_mux(silent_mp4, wav, out_mp4, metrics_path):
    """Loudnorm to -14 LUFS, verify delivered file, correct."""
    stats = _measure(wav)
    print("source measured:", stats["input_i"], "LUFS, TP",
          stats["input_tp"], flush=True)
    gain = 0.15
    delivered = None
    for attempt in range(4):
        filt = ("loudnorm=I=-12.65:TP=-2.45:LRA=11"
                f",volume={gain:.2f}dB")
        subprocess.run(
            ["ffmpeg", "-y", "-i", silent_mp4, "-i", wav,
             "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-af", filt, "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", "-shortest",
             "-movflags", "+faststart", out_mp4],
            check=True, capture_output=True, text=True)
        delivered = _measure(out_mp4)
        i_val, tp_val = float(delivered["input_i"]), \
            float(delivered["input_tp"])
        print(f"attempt {attempt}: delivered {i_val} LUFS, "
              f"TP {tp_val} dBTP, gain {gain:.2f} dB", flush=True)
        if abs(i_val + 14.0) <= 0.3 and tp_val <= -1.5:
            break
        step = -14.0 - i_val
        if tp_val + step > -1.6:
            step = -1.6 - tp_val
        gain += step
    metrics = {"method": "ffmpeg loudnorm analysis pass on "
                         "delivered file",
               "target_lufs": -14.0, "tp_ceiling_dbtp": -1.5,
               "delivered": delivered, "gain_db": gain}
    with open(metrics_path, "w") as fh:
        json.dump(metrics, fh, indent=1)
    return metrics


_WORKER = {}


def _init_worker(story_name, frame_dir):
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    from production.stories import STORIES
    _WORKER["config"] = STORIES[story_name]
    _WORKER["dir"] = frame_dir


def _render_one(i):
    path = os.path.join(_WORKER["dir"], f"frame_{i:04d}.jpg")
    if not os.path.exists(path):
        render_frame(_WORKER["config"], i / FPS).save(
            path, quality=92)
    return path


def render_story(config: StoryConfig, workers=4,
                 frames_only=False):
    from multiprocessing import Pool

    from production.score import write_wav
    os.makedirs(FINAL, exist_ok=True)
    frame_dir = os.path.join(ROOT, "output", "preview",
                             f"{config.name}-frames")
    os.makedirs(frame_dir, exist_ok=True)
    n = int(config.duration * FPS)
    with Pool(workers, initializer=_init_worker,
              initargs=(config.name, frame_dir)) as pool:
        for done, _ in enumerate(pool.imap(_render_one,
                                           range(n))):
            if done % 90 == 0:
                print(f"{config.name} frame {done}/{n}",
                      flush=True)
    poster = os.path.join(FINAL, f"{config.name}-poster.png")
    Image.open(os.path.join(
        frame_dir,
        f"frame_{int(config.poster_t * FPS):04d}.jpg")).save(poster)
    if frames_only:
        return {"frames": n, "frame_dir": frame_dir,
                "poster": poster}
    silent = f"/tmp/{config.name}-silent.mp4"
    wav = f"/tmp/{config.name}.wav"
    out = os.path.join(FINAL, f"{config.name}.mp4")
    write_wav(wav, config.audio_fn(config.duration))
    subprocess.run(
        ["ffmpeg", "-y", "-framerate", str(FPS), "-i",
         os.path.join(frame_dir, "frame_%04d.jpg"),
         "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-profile:v", "high", "-crf", "17", "-preset", "medium",
         "-g", str(FPS * 2), silent],
        check=True, capture_output=True, text=True)
    metrics = loudnorm_mux(
        silent, wav, out,
        os.path.join(FINAL, f"{config.name}-audio-metrics.json"))
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries",
         "format=duration,size:stream=codec_name,width,height,"
         "r_frame_rate,channels,sample_rate", "-of", "json", out],
        capture_output=True, text=True)
    info = json.loads(probe.stdout)
    with open(os.path.join(FINAL,
                           f"{config.name}-ffprobe.json"),
              "w") as fh:
        json.dump(info, fh, indent=1)
    print("wrote", out, info["format"], flush=True)
    return {"mp4": out, "poster": poster, "metrics": metrics,
            "ffprobe": info, "frame_dir": frame_dir}


if __name__ == "__main__":
    from production.stories import STORIES
    names = [a for a in sys.argv[1:] if not a.startswith("-")] \
        or list(STORIES)
    for name in names:
        print(render_story(STORIES[name],
                           frames_only="--frames-only"
                           in sys.argv))
