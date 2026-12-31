#!/usr/bin/env python3
"""Package Lantern Keeper v3 evidence: contact sheets, comparison, probes, hashes.

Usage:
    python3 scripts/package_v3_evidence.py \
        --v3-dir DIR --v2-dir DIR --out DIR

Produces in --out:
    contact-v3-stop-phone390.png      2x4 grid, width 390, labelled by time
    contact-v3-smooth-phone390.png    2x4 grid, width 390, labelled by time
    compare-v2-vs-v3-stop-phone390.png  v2 (left) vs v3 (right), same indices
    ffprobe-v3-stop.json / ffprobe-v3-smooth.json
    summary.json   resolution/fps/duration/frames/codec/hash per video + report
    SHA256SUMS.txt hashes of every produced file (verify: sha256sum -c)

Robust by design: missing dirs/frames/videos, corrupt frames, or a missing
ffprobe/ffmpeg are recorded in summary.json ("missing"/"warnings") and the
run still completes with exit code 0. If a v3-named video is absent but an
earlier lantern-keeper-*-<kind>.mp4 exists in the same dir (e.g. testing
against the v2 dir), that file is probed instead and flagged as a fallback.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # sheets are skipped, everything else still runs
    Image = ImageDraw = ImageFont = None

FRAME_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_KINDS = ("stop", "smooth")
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
)


# ---------------------------------------------------------------- helpers

def sha256_of(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def natural_key(path: Path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", path.name)]


def list_frames(frame_dir: Path) -> list[Path]:
    if not frame_dir.is_dir():
        return []
    return sorted(
        (p for p in frame_dir.iterdir() if p.suffix.lower() in FRAME_EXTS),
        key=natural_key,
    )


def pick_indices(count: int, want: int = 8) -> list[int]:
    """`want` evenly spaced indices into `count` frames, ends included."""
    if count <= 0:
        return []
    if count <= want:
        return list(range(count))
    return sorted({round(i * (count - 1) / (want - 1)) for i in range(want)})


def load_font(size: int):
    if ImageFont is None:
        return None
    for cand in FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except OSError:
                pass
    return ImageFont.load_default()


def run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def parse_rate(rate: str | None) -> float | None:
    if not rate:
        return None
    try:
        value = float(Fraction(rate))
    except (ValueError, ZeroDivisionError):
        return None
    return value or None


def fmt_time(seconds: float | None) -> str:
    if seconds is None:
        return "t=?"
    return f"t={seconds:05.2f}s"


# ---------------------------------------------------------------- videos

def find_video(v3_dir: Path, kind: str) -> tuple[Path, bool]:
    """Return (path, is_fallback). Path may not exist if nothing was found."""
    wanted = v3_dir / f"lantern-keeper-v3-{kind}.mp4"
    if wanted.is_file():
        return wanted, False
    if v3_dir.is_dir():
        # e.g. lantern-keeper-v2-stop.mp4 / lantern-keeper-stop.mp4
        candidates = sorted(
            v3_dir.glob(f"lantern-keeper*-{kind}.mp4"), key=natural_key
        )
        if candidates:
            return candidates[-1], True
    return wanted, False


def probe_video(v3_dir: Path, kind: str, out_dir: Path,
                decode_check: bool, missing: list, warnings: list) -> dict:
    path, is_fallback = find_video(v3_dir, kind)
    info: dict = {
        "kind": kind,
        "requested_file": f"lantern-keeper-v3-{kind}.mp4",
        "file": path.name,
        "path": str(path),
        "exists": path.is_file(),
        "fallback": is_fallback,
        "resolution": None,
        "width": None,
        "height": None,
        "fps": None,
        "duration_s": None,
        "frames": None,
        "codec": None,
        "size_bytes": None,
        "sha256": None,
        "decode_ok": None,
        "ffprobe_json": f"ffprobe-v3-{kind}.json",
    }
    probe_path = out_dir / info["ffprobe_json"]

    if is_fallback:
        missing.append(str(v3_dir / info["requested_file"]))
        warnings.append(
            f"{info['requested_file']} missing; probed fallback {path.name} instead"
        )
    if not info["exists"]:
        missing.append(str(path))
        probe_path.write_text(json.dumps(
            {"error": "file missing", "file": path.name, "exists": False},
            indent=2) + "\n")
        return info

    info["size_bytes"] = path.stat().st_size
    info["sha256"] = sha256_of(path)

    proc = run(["ffprobe", "-v", "error", "-show_format", "-show_streams",
                "-of", "json", str(path)])
    if proc is None or proc.returncode != 0 or not proc.stdout.strip():
        err = (proc.stderr.strip() if proc else "ffprobe not found / timed out")
        warnings.append(f"ffprobe failed for {path.name}: {err[:300]}")
        probe_path.write_text(json.dumps(
            {"error": "ffprobe failed", "file": path.name, "detail": err[:1000]},
            indent=2) + "\n")
        return info

    probe_path.write_text(proc.stdout if proc.stdout.endswith("\n")
                          else proc.stdout + "\n")
    try:
        probe = json.loads(proc.stdout)
    except json.JSONDecodeError:
        warnings.append(f"ffprobe output for {path.name} was not valid JSON")
        return info

    stream = next((s for s in probe.get("streams", [])
                   if s.get("codec_type") == "video"), {})
    info["codec"] = stream.get("codec_name")
    info["width"] = stream.get("width")
    info["height"] = stream.get("height")
    if info["width"] and info["height"]:
        info["resolution"] = f"{info['width']}x{info['height']}"
    info["fps"] = (parse_rate(stream.get("avg_frame_rate"))
                   or parse_rate(stream.get("r_frame_rate")))
    duration = stream.get("duration") or probe.get("format", {}).get("duration")
    info["duration_s"] = float(duration) if duration else None
    nb = stream.get("nb_frames")
    if nb and str(nb).isdigit():
        info["frames"] = int(nb)
    elif info["fps"] and info["duration_s"]:
        info["frames"] = round(info["fps"] * info["duration_s"])

    if decode_check:
        dec = run(["ffmpeg", "-v", "error", "-i", str(path),
                   "-f", "null", "-"], timeout=300)
        info["decode_ok"] = bool(dec and dec.returncode == 0)
        if not info["decode_ok"]:
            detail = dec.stderr.strip()[:300] if dec else "ffmpeg not found"
            warnings.append(f"ffmpeg decode check failed for {path.name}: {detail}")
    return info


# ---------------------------------------------------------------- sheets

def cell_image(frame: Path | None, cell_w: int, cell_h: int,
               warnings: list) -> "Image.Image":
    """Frame fitted into cell_w x cell_h (cover-crop), or a placeholder."""
    if frame is not None and frame.is_file():
        try:
            with Image.open(frame) as src:
                img = src.convert("RGB")
            scale = max(cell_w / img.width, cell_h / img.height)
            img = img.resize((max(cell_w, round(img.width * scale)),
                              max(cell_h, round(img.height * scale))),
                             Image.LANCZOS)
            x = (img.width - cell_w) // 2
            y = (img.height - cell_h) // 2
            return img.crop((x, y, x + cell_w, y + cell_h))
        except Exception as exc:  # corrupt frame must not kill the run
            warnings.append(f"could not read frame {frame}: {exc}")
    img = Image.new("RGB", (cell_w, cell_h), (38, 38, 44))
    draw = ImageDraw.Draw(img)
    draw.text((8, cell_h // 2 - 8), "missing", fill=(200, 200, 200),
              font=load_font(14))
    return img


def make_sheet(cells: list[tuple[Path | None, str]], title: str,
               out_path: Path, width: int, cols: int,
               warnings: list) -> dict:
    """Grid of labelled cells; total image width is exactly `width`."""
    pad, label_h, title_h = 4, 20, 30
    cell_w = (width - pad * (cols + 1)) // cols
    # Keep the source aspect (9:16 verticals); fall back to 16:9-ish cells.
    aspect = 16 / 9
    for frame, _ in cells:
        if frame is not None and frame.is_file():
            try:
                with Image.open(frame) as src:
                    aspect = src.height / src.width
                break
            except Exception:
                continue
    cell_h = round(cell_w * aspect)
    rows = (len(cells) + cols - 1) // cols
    height = title_h + rows * (cell_h + label_h + pad) + pad

    sheet = Image.new("RGB", (width, height), (16, 16, 20))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad + 2, 7), title, fill=(255, 255, 255), font=load_font(15))
    label_font = load_font(13)
    for i, (frame, label) in enumerate(cells):
        r, c = divmod(i, cols)
        x = pad + c * (cell_w + pad)
        y = title_h + pad + r * (cell_h + label_h + pad)
        sheet.paste(cell_image(frame, cell_w, cell_h, warnings), (x, y))
        draw.text((x + 2, y + cell_h + 3), label,
                  fill=(230, 230, 230), font=label_font)
    sheet.save(out_path)
    return {"file": out_path.name, "width": width, "height": height,
            "cells": len(cells), "sha256": sha256_of(out_path)}


def frame_time(index: int, total: int, duration_s: float | None) -> float | None:
    if duration_s and total > 0:
        return index * duration_s / total
    return index / 24.0  # assumed 24 fps when no video duration is known


def contact_sheet(frame_dir: Path, kind: str, duration_s: float | None,
                  out_dir: Path, width: int, want: int,
                  missing: list, warnings: list) -> dict:
    frames = list_frames(frame_dir)
    result = {"source_dir": str(frame_dir), "frame_count": len(frames),
              "picked_indices": [], "sheet": None}
    if not frames:
        missing.append(str(frame_dir))
        warnings.append(f"no frames found in {frame_dir}")
        return result
    if Image is None:
        warnings.append("PIL not available; contact sheet skipped")
        return result
    indices = pick_indices(len(frames), want)
    result["picked_indices"] = indices
    cells = [
        (frames[i],
         f"{fmt_time(frame_time(i, len(frames), duration_s))}  f{i:04d}")
        for i in indices
    ]
    result["sheet"] = make_sheet(
        cells, f"v3 {kind} contact (phone{width})",
        out_dir / f"contact-v3-{kind}-phone{width}.png",
        width, cols=2, warnings=warnings)
    return result


def comparison_sheet(v2_dir: Path, v3_dir: Path, duration_s: float | None,
                     out_dir: Path, width: int, want: int,
                     missing: list, warnings: list) -> dict:
    v2_frames = list_frames(v2_dir / "frames-stop")
    v3_frames = list_frames(v3_dir / "frames-stop")
    result = {"v2_frame_count": len(v2_frames),
              "v3_frame_count": len(v3_frames),
              "picked_indices": [], "sheet": None}
    for label, frames, d in (("v2", v2_frames, v2_dir),
                             ("v3", v3_frames, v3_dir)):
        if not frames:
            missing.append(str(d / "frames-stop"))
            warnings.append(f"no {label} frames-stop frames in {d}")
    if Image is None:
        warnings.append("PIL not available; comparison sheet skipped")
        return result
    total = max(len(v2_frames), len(v3_frames))
    if total == 0:
        return result
    indices = pick_indices(total, want)
    result["picked_indices"] = indices
    cells: list[tuple[Path | None, str]] = []
    for i in indices:
        t = fmt_time(frame_time(i, total, duration_s))
        cells.append((v2_frames[i] if i < len(v2_frames) else None,
                      f"v2 {t} f{i:04d}"))
        cells.append((v3_frames[i] if i < len(v3_frames) else None,
                      f"v3 {t} f{i:04d}"))
    result["sheet"] = make_sheet(
        cells, f"v2 vs v3 stop (phone{width})",
        out_dir / f"compare-v2-vs-v3-stop-phone{width}.png",
        width, cols=2, warnings=warnings)
    return result


# ---------------------------------------------------------------- main

def _int_at_least(minimum: int):
    """argparse type: int >= minimum, else a clear usage error (exit 2)
    instead of a crash deep in sheet layout (e.g. --width 0, --frames 0
    dividing by zero in pick_indices / cell geometry)."""
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"not an integer: {text!r}")
        if value < minimum:
            raise argparse.ArgumentTypeError(
                f"must be >= {minimum}, got {value}")
        return value
    return parse


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--v3-dir", required=True, type=Path)
    ap.add_argument("--v2-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--width", type=_int_at_least(50), default=390,
                    help="contact sheet width in px (default 390, min 50)")
    ap.add_argument("--frames", type=_int_at_least(1), default=8,
                    help="frames picked per sheet (default 8, min 1)")
    ap.add_argument("--no-decode-check", action="store_true",
                    help="skip the ffmpeg full-decode check")
    args = ap.parse_args(argv)

    v3_dir, v2_dir, out_dir = args.v3_dir, args.v2_dir, args.out
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot create --out {out_dir}: {exc}", file=sys.stderr)
        return 2

    missing: list[str] = []
    warnings: list[str] = []
    for label, d in (("v3", v3_dir), ("v2", v2_dir)):
        if not d.is_dir():
            missing.append(str(d))
            warnings.append(f"{label} dir does not exist: {d}")

    videos = {
        kind: probe_video(v3_dir, kind, out_dir,
                          decode_check=not args.no_decode_check,
                          missing=missing, warnings=warnings)
        for kind in VIDEO_KINDS
    }
    sheets = {
        kind: contact_sheet(v3_dir / f"frames-{kind}", kind,
                            videos[kind]["duration_s"], out_dir,
                            args.width, args.frames, missing, warnings)
        for kind in VIDEO_KINDS
    }
    comparison = comparison_sheet(v2_dir, v3_dir,
                                  videos["stop"]["duration_s"], out_dir,
                                  args.width, args.frames, missing, warnings)

    outputs = sorted(p.name for p in out_dir.iterdir()
                     if p.is_file() and p.name != "SHA256SUMS.txt")
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "v3_dir": str(v3_dir),
        "v2_dir": str(v2_dir),
        "out_dir": str(out_dir),
        "videos": videos,
        "contact_sheets": sheets,
        "comparison": comparison,
        "missing": sorted(set(missing)),
        "warnings": warnings,
        "outputs": sorted(set(outputs) | {"summary.json", "SHA256SUMS.txt"}),
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n")

    # Hash every produced file except the sums file itself, so that
    # `cd <out> && sha256sum -c SHA256SUMS.txt` verifies the package.
    lines = []
    for name in sorted(p.name for p in out_dir.iterdir()
                       if p.is_file() and p.name != "SHA256SUMS.txt"):
        digest = sha256_of(out_dir / name)
        if digest:
            lines.append(f"{digest}  {name}")
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")

    for kind in VIDEO_KINDS:
        v = videos[kind]
        print(f"{kind}: {v['file']} exists={v['exists']} "
              f"fallback={v['fallback']} {v['resolution']} "
              f"fps={v['fps']} duration={v['duration_s']} "
              f"frames={v['frames']} codec={v['codec']} "
              f"decode_ok={v['decode_ok']}")
    for name in summary["outputs"]:
        print(f"wrote {out_dir / name}")
    for item in summary["missing"]:
        print(f"missing: {item}")
    for warn in warnings:
        print(f"warning: {warn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
