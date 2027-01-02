#!/usr/bin/env python3
"""Deterministic end-to-end integration benchmark for XSX Studio V1.

Real workflow through StudioController + the canonical schema-v2
Project: create, import assets, draw a bitmap stroke, build and
evaluate a node graph, edit Timeline Pro, add a WAV clip and mix
down, build a comp stack, validate a character template, run a sim
preview, save/close/reopen and verify exact values, run DirectorQC,
and render/export an MP4 through the real desktop render path
(StudioController.export_video -> RenderJob -> ffmpeg), verified
with ffprobe.

Usage:
  python3 scripts/benchmark_integration.py [--out DIR]

Default output: ~/workspace/your_files/xsx-studio-v1-integration/benchmark
Writes evidence.json (hashes, dimensions, fps, duration, warnings)
beside the produced project/media.  Exit 0 only if every check
passes; failures raise with the exact mismatch.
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform" / "desktop"))

from xsx_desktop.controller import StudioController  # noqa: E402

DEFAULT_OUT = (Path.home() / "workspace" / "your_files"
               / "xsx-studio-v1-integration" / "benchmark")
FPS = 12.0
DURATION = 1.0


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def write_wav(path, seconds=1.0, rate=48000):
    """Deterministic 440 Hz sine, 16-bit mono."""
    frames = b"".join(
        struct.pack("<h", int(8000 * math.sin(
            2 * math.pi * 440 * i / rate)))
        for i in range(int(seconds * rate)))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames)
    return path


def ffprobe(path):
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries",
         "stream=codec_name,width,height,r_frame_rate,nb_frames",
         "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60)
    check(proc.returncode == 0, f"ffprobe failed: {proc.stderr}")
    data = json.loads(proc.stdout)
    stream = data["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    return {
        "codec": stream["codec_name"],
        "width": stream["width"],
        "height": stream["height"],
        "fps": float(num) / float(den),
        "frames": int(stream["nb_frames"]),
        "duration": float(data["format"]["duration"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    # Recreate only this benchmark's own known outputs.
    for name in ("project", "render", "sim", "inputs"):
        target = out / name
        if target.exists():
            shutil.rmtree(target)
    inputs = out / "inputs"
    inputs.mkdir(parents=True)
    project_dir = out / "project"
    warnings = [
        "Workflow/inputs deterministic; project manifest hash "
        "varies between runs (asset imported_at/updated_at "
        "timestamps and generated bitmap cel/layer ids); MP4 "
        "encoder bytes may also vary between runs. Draw/comp/mix "
        "hashes are run-stable."]

    # --- create (canonical schema v2) -------------------------------
    c = StudioController(out / "recent.json")
    project = c.new_project("Integration Benchmark", dimension="2d")
    project.duration = DURATION
    project.fps = FPS
    check(project.schema_version == 2,
          f"schema_version {project.schema_version} != 2")
    for field in ("node_graph", "timeline_pro", "bitmap",
                  "audio_workspace", "comp_stack", "asset_library",
                  "character_templates", "sim_vfx"):
        check(getattr(project, field) is not None,
              f"canonical field {field} is None")
    c.save(project_dir)

    # --- import assets ----------------------------------------------
    from PIL import Image
    sprite = inputs / "sprite.png"
    Image.new("RGBA", (64, 64), (200, 30, 30, 255)).save(sprite)
    sprite_record = c.asset_library_import(
        sprite, tags=["benchmark", "sprite"])
    wav = write_wav(inputs / "tone.wav")
    wav_record = c.asset_library_import(wav, tags=["benchmark",
                                                  "music"])
    check(not sprite_record["missing"] and not wav_record["missing"],
          "imported asset reported missing")

    # --- bitmap stroke ----------------------------------------------
    stroke = c.draw_stroke_composite(
        [(10, 10), (300, 200), (600, 80)], size=24,
        colour="#ff0000")
    check(stroke["changed"], "bitmap stroke did not change composite")
    # Bright band so DirectorQC sees a non-black frame (the red
    # stroke alone is under QC's near-black threshold).
    c.draw_stroke_composite([(0, 700), (1200, 700)], size=400,
                            colour="#ffffff")
    draw_png = Path(c.export_draw_png(out / "draw.png"))
    bitmap_state = c.bitmap_state()
    check(bitmap_state["canonical_field"] == "bitmap",
          f"bitmap storage {bitmap_state['canonical_field']!r}")

    # --- node graph ---------------------------------------------------
    c.add_node("animation.constant", "k")
    c.set_node_param("k", "value", "2.5")
    c.add_node("animation.ease", "e")
    c.connect_first_compatible("k", "e")
    c.move_node("k", 111, 55)
    evaluated = c.evaluate_node_graph(0.5)
    check(evaluated["ok"], f"node evaluation failed: {evaluated}")
    check("k" in evaluated["outputs"], "node output for k missing")

    # --- timeline pro -------------------------------------------------
    element = c.project.canvas.elements[0].id
    c.timeline_pro_add_key(f"{element}.x", 0, 0)
    c.timeline_pro_add_key(f"{element}.x", 1, 960)
    c.timeline_pro_add_clip("clip1", "main", 0, 1)
    c.timeline_pro_move_clip("clip1", 0.5)
    c.timeline_pro_add_marker(0.5, "beat")
    c.set_time(1.0)
    sample = c.timeline_pro_sample()["values"][f"{element}.x"]
    check(sample == 960.0, f"timeline sample {sample} != 960.0")

    # --- audio WAV clip + mixdown ------------------------------------
    c.audio_ws_add_track("music1")
    c.audio_ws_add_clip("music1", "clipA", wav_record["id"],
                        start=0, duration=1)
    c.audio_ws_set_track("music1", gain_db=-6)
    c.audio_ws_set_master(-3)
    mix = c.audio_ws_mixdown(out / "mix.wav")
    check(mix["frames"] == 48000, f"mixdown frames {mix['frames']}")

    # --- comp stack ----------------------------------------------------
    c.comp_add_solid_layer("bg", "#102040")
    c.comp_add_cel_layer("cel")
    c.comp_set_layer("cel", opacity=1.0, blend_mode="screen")
    comp_png = Path(c.export_comp_png(out / "comp.png"))
    check(comp_png.is_file(), "comp export missing")

    # --- character template -------------------------------------------
    added = c.character_add_from_template("Hero", "humanoid")
    check(added["bone_count"] > 10, "character bone_count too small")
    check(added["validation"]["ok"],
          f"character validation failed: {added['validation']}")

    # --- sim preview ----------------------------------------------------
    c.sim_add_request("burst", "particles", seed=7)
    sim = c.sim_run("burst", out_dir=str(out / "sim"),
                    quality="preview")
    check(sim["executed"] and sim["frames"] > 0,
          f"sim preview did not execute: {sim}")

    # --- save / close / reopen, exact values ---------------------------
    c.save(project_dir)
    check(not c.is_dirty, "project still dirty after save")
    manifest = json.loads(
        (project_dir / "project.xsx.json").read_text())
    fresh = StudioController(out / "recent.json")
    reopened = fresh.open_project(project_dir)
    check(reopened.schema_version == 2, "reopened schema != 2")
    check(reopened.duration == DURATION and reopened.fps == FPS,
          "reopened duration/fps mismatch")
    nodes = {n["id"]: n
             for n in fresh.node_graph_state()["nodes"]}
    check(set(nodes) == {"k", "e"}, f"reopened nodes {set(nodes)}")
    check(nodes["k"]["params"]["value"] == 2.5,
          "reopened node param != 2.5")
    check(nodes["k"]["position"] == [111.0, 55.0],
          "reopened node position mismatch")
    check(len(fresh.node_graph_state()["connections"]) == 1,
          "reopened node connections != 1")
    check(fresh.evaluate_node_graph(0)["ok"],
          "reopened node graph does not evaluate")
    timeline = fresh.timeline_pro_state()
    check(timeline["clips"][0]["start"] == 0.5,
          "reopened timeline clip start != 0.5")
    check(timeline["markers"][0]["name"] == "beat",
          "reopened timeline marker mismatch")
    audio = fresh.audio_workspace_state()
    check(audio["tracks"][0]["gain_db"] == -6,
          "reopened audio track gain != -6")
    check(audio["master_gain_db"] == -3,
          "reopened audio master gain != -3")
    layers = fresh.comp_state()["layers"]
    check([layer["id"] for layer in layers] == ["bg", "cel"],
          "reopened comp layer order mismatch")
    check(layers[1]["blend_mode"] == "screen",
          "reopened comp blend_mode mismatch")
    records = {r["id"]: r
               for r in fresh.asset_library_state()["records"]}
    check(records[sprite_record["id"]]["tags"]
          == ["benchmark", "sprite"],
          "reopened sprite tags mismatch")
    check([ch["name"] for ch in
           fresh.character_state()["characters"]] == ["Hero"],
          "reopened character mismatch")
    check(fresh.character_validate("Hero")["ok"],
          "reopened character does not validate")
    sim_state = fresh.sim_state()
    check({r["id"] for r in sim_state["requests"]} == {"burst"},
          "reopened sim requests mismatch")
    check(sim_state["last_result"]["request_id"] == "burst",
          "reopened sim last_result mismatch")
    check(fresh.bitmap_state()["editor"]["width"]
          == stroke["composite"].width,
          "reopened bitmap width mismatch")

    # --- DirectorQC ------------------------------------------------------
    qc = fresh.run_qc()
    check(qc["frames_checked"] >= 1, "QC checked no frames")
    for issue in qc["issues"]:
        check(issue.get("action"),
              f"QC issue without action: {issue}")
        warnings.append(f"QC {issue['severity']} {issue['code']}: "
                        f"{issue['message']}")

    # --- render / export MP4 (real desktop render path) -----------------
    export = fresh.export_video(out / "export.mp4",
                                outdir=str(out / "render"))
    probe = ffprobe(export["path"])
    check(probe["codec"] == "h264", f"codec {probe['codec']}")
    check(probe["width"] > 0 and probe["height"] > 0,
          "export dimensions invalid")
    check(abs(probe["fps"] - FPS) < 0.01,
          f"export fps {probe['fps']} != {FPS}")
    check(abs(probe["duration"] - DURATION) < 0.2,
          f"export duration {probe['duration']} != {DURATION}")
    check(probe["frames"] == int(DURATION * FPS),
          f"export frames {probe['frames']}")

    files = {}
    for rel in ("draw.png", "comp.png", "mix.wav", "export.mp4",
                "project/project.xsx.json", "inputs/sprite.png",
                "inputs/tone.wav"):
        path = out / rel
        files[rel] = {"sha256": sha256(path),
                      "size": path.stat().st_size}

    evidence = {
        "benchmark": "xsx-studio-v1-integration",
        "date": "2027-01-02",
        "branch": "feat/xsx-v1-full-integration-hardening",
        "schema_version": reopened.schema_version,
        "manifest_format_version": manifest.get("format_version",
                                                manifest.get("version")),
        "project": {"name": reopened.name, "duration": DURATION,
                    "fps": FPS,
                    "canvas": [reopened.canvas.width,
                               reopened.canvas.height]},
        "checks": {
            "asset_import": [sprite_record["id"], wav_record["id"]],
            "bitmap_stroke_changed": bool(stroke["changed"]),
            "bitmap_editor_width":
                fresh.bitmap_state()["editor"]["width"],
            "node_outputs": sorted(evaluated["outputs"]),
            "timeline_sample_x": sample,
            "audio_mixdown_frames": mix["frames"],
            "comp_layers": [layer["id"] for layer in layers],
            "character_bone_count": added["bone_count"],
            "character_validation_ok": True,
            "sim_frames": sim["frames"],
            "sim_executed": bool(sim["executed"]),
            "reopen_exact_values": True,
            "qc_frames_checked": qc["frames_checked"],
            "qc_passed": qc["passed"],
            "qc_issue_codes": [i["code"] for i in qc["issues"]],
        },
        "export": probe,
        "files": files,
        "warnings": warnings,
        "not_tested": ["Windows launch", "Android device run",
                       "Blender execution"],
    }
    (out / "evidence.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    print(json.dumps(evidence, indent=2, sort_keys=True))
    print(f"BENCHMARK PASS -> {out / 'evidence.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
