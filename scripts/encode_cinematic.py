#!/usr/bin/env python3
"""Encode a rendered frame sequence to H.264 MP4 with verified evidence.

Portable replacement for the ad-hoc ffmpeg calls in blender/*_post.py,
which assert only a frame *count* (a gap plus a stale extra still passes,
and ffmpeg then silently stops at the gap), never pass -start_number
(partial renders starting e.g. at f_0025 are misread), and rely on
-shortest / a hard-coded -t for audio sync.

Usage:
    python3 scripts/encode_cinematic.py \
        --frames-dir DIR --out movie.mp4 --fps 24 --expected-frames 288 \
        [--audio score.wav] [--crf 18] [--preset medium] \
        [--evidence PATH] [--ffmpeg PATH] [--ffprobe PATH]

Guarantees (fails loudly, exit != 0, on any violation):
  * frames form ONE contiguous sequence: single prefix/extension/padding,
    no gaps, no duplicates, exactly --expected-frames files (stale extras
    from an earlier longer render are named, not silently encoded);
  * any start index is accepted (0-, 1- or partial-render based) and is
    passed to ffmpeg via -start_number;
  * output is H.264, yuv420p, +faststart; odd dimensions are padded to
    even, never cropped;
  * audio (if given) is padded with silence / trimmed to the exact video
    duration (expected_frames / fps) instead of -shortest guesswork;
  * the encode goes to a temp file, is ffprobe-verified (codec, pix_fmt,
    frame count via -count_frames, fps, duration) and only then moved
    into place; a failed encode is kept as <out>.failed.mp4 for inspection;
  * a JSON evidence file (default <out>.evidence.json, next to the output)
    records duration, fps, frames, resolution, sha256 and every check.

Exit codes: 0 ok, 2 usage/validation error, 1 encode/probe mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ppm", ".tif", ".tiff"}
_FRAME_RE = re.compile(r"^(?P<prefix>.*?)(?P<index>\d+)(?P<ext>\.[^.]+)$")


class ValidationError(ValueError):
    """User-fixable input problem; reported without a traceback."""


@dataclass(frozen=True)
class FrameSequence:
    prefix: str
    ext: str
    width: int
    start: int
    count: int

    @property
    def end(self) -> int:
        return self.start + self.count - 1

    @property
    def pattern_name(self) -> str:
        return f"{self.prefix}%0{self.width}d{self.ext}"


# ------------------------------------------------------------ pure helpers

def parse_fps(text: str) -> Fraction:
    """Parse '24', '23.976' or '30000/1001' into an exact positive Fraction."""
    try:
        fps = Fraction(text.strip())
    except (ValueError, ZeroDivisionError):
        raise ValidationError(f"--fps {text!r} is not a number or fraction")
    if fps <= 0 or fps > 1000:
        raise ValidationError(f"--fps must be in (0, 1000], got {text!r}")
    return fps


def parse_frame_name(name: str) -> tuple[str, int, int, str] | None:
    """'f_0025.png' -> ('f_', 25, 4, '.png'); None if not a numbered image."""
    m = _FRAME_RE.match(name)
    if not m or m.group("ext").lower() not in IMAGE_EXTS:
        return None
    return (m.group("prefix"), int(m.group("index")),
            len(m.group("index")), m.group("ext"))


def validate_frame_sequence(names: list[str],
                            expected_frames: int) -> FrameSequence:
    """Validate frame file *names* as one contiguous sequence.

    Pure (no filesystem) so it is unit-testable without ffmpeg. Raises
    ValidationError naming the exact gap / stale extra / mixed naming.
    """
    if expected_frames <= 0:
        raise ValidationError(
            f"--expected-frames must be positive, got {expected_frames}")
    parsed = []
    unnumbered = []
    for name in names:
        p = parse_frame_name(name)
        if p is None:
            if Path(name).suffix.lower() in IMAGE_EXTS:
                unnumbered.append(name)
            continue  # non-image files (notes, .DS_Store) are not frames
        parsed.append((name, *p))
    if unnumbered:
        raise ValidationError(
            "image files without a frame number would be ignored by the "
            f"sequence pattern; remove or rename: {sorted(unnumbered)}")
    if not parsed:
        raise ValidationError("no numbered frame images found")
    shapes = {(prefix, width, ext) for _, prefix, _, width, ext in parsed}
    if len(shapes) > 1:
        raise ValidationError(
            "mixed frame naming (prefix/padding/extension differ), likely "
            f"stale frames from another render: {sorted(shapes)}")
    prefix, width, ext = next(iter(shapes))
    indices = sorted(idx for _, _, idx, _, _ in parsed)
    if len(set(indices)) != len(indices):
        dupes = sorted({i for i in indices if indices.count(i) > 1})
        raise ValidationError(f"duplicate frame indices: {dupes}")
    start = indices[0]
    present = set(indices)
    wanted = set(range(start, start + expected_frames))
    gaps = sorted(wanted - present)
    extras = sorted(present - wanted)
    if gaps:
        raise ValidationError(
            f"frame sequence has gaps (ffmpeg would silently stop at the "
            f"first one): missing indices {gaps} "
            f"(start={start}, expected={expected_frames})")
    if extras:
        raise ValidationError(
            f"stale extra frames beyond the expected {expected_frames} "
            f"(indices {extras}); delete them or fix --expected-frames")
    return FrameSequence(prefix=prefix, ext=ext, width=width,
                         start=start, count=expected_frames)


def expected_duration_s(expected_frames: int, fps: Fraction) -> float:
    return expected_frames / float(fps)


def build_ffmpeg_cmd(ffmpeg: str, frames_dir: Path, seq: FrameSequence,
                     fps: Fraction, expected_frames: int,
                     audio: Path | None, out: Path,
                     crf: int = 18, preset: str = "medium") -> list[str]:
    """Pure argv construction (unit-testable)."""
    duration = expected_duration_s(expected_frames, fps)
    cmd = [ffmpeg, "-y", "-framerate", f"{fps.numerator}/{fps.denominator}",
           "-start_number", str(seq.start),
           "-i", str(frames_dir / seq.pattern_name)]
    if audio is not None:
        cmd += ["-i", str(audio)]
    # Pad odd dimensions up to even for yuv420p; never crop picture away.
    vf = "pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p"
    if audio is not None:
        # apad + exact -t: short audio gets trailing silence, long audio
        # is trimmed; the video length is never decided by the audio.
        cmd += ["-filter_complex", f"[0:v]{vf}[v];[1:a]apad[a]",
                "-map", "[v]", "-map", "[a]",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    else:
        cmd += ["-vf", vf, "-an"]
    cmd += ["-c:v", "libx264", "-crf", str(crf), "-preset", preset,
            "-r", f"{fps.numerator}/{fps.denominator}",
            "-frames:v", str(expected_frames),
            "-t", f"{duration:.6f}",
            "-movflags", "+faststart", str(out)]
    return cmd


def parse_rate(rate: str | None) -> float | None:
    if not rate:
        return None
    try:
        value = float(Fraction(rate))
    except (ValueError, ZeroDivisionError):
        return None
    return value or None


def summarise_probe(probe: dict) -> dict:
    """Extract the evidence fields from an ffprobe JSON dict. Pure."""
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = probe.get("format", {})
    frames = video.get("nb_read_frames") or video.get("nb_frames")
    duration = video.get("duration") or fmt.get("duration")
    return {
        "codec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "width": video.get("width"),
        "height": video.get("height"),
        "resolution": (f"{video['width']}x{video['height']}"
                       if video.get("width") and video.get("height")
                       else None),
        "fps": (parse_rate(video.get("avg_frame_rate"))
                or parse_rate(video.get("r_frame_rate"))),
        "frames": int(frames) if str(frames).isdigit() else None,
        "duration_s": float(duration) if duration else None,
        "format_duration_s": (float(fmt["duration"])
                              if fmt.get("duration") else None),
        "audio_codec": audio.get("codec_name") if audio else None,
        "size_bytes": int(fmt["size"]) if str(fmt.get("size")).isdigit()
                      else None,
    }


def check_probe(info: dict, expected_frames: int, fps: Fraction,
                want_audio: bool) -> list[str]:
    """Return mismatch descriptions (empty = verified). Pure."""
    errors = []
    if info.get("codec") != "h264":
        errors.append(f"codec is {info.get('codec')!r}, expected 'h264'")
    if info.get("pix_fmt") != "yuv420p":
        errors.append(f"pix_fmt is {info.get('pix_fmt')!r}, expected 'yuv420p'")
    if info.get("frames") != expected_frames:
        errors.append(f"frame count is {info.get('frames')}, "
                      f"expected {expected_frames}")
    want_fps = float(fps)
    if not info.get("fps") or not math.isclose(info["fps"], want_fps,
                                               rel_tol=0.01):
        errors.append(f"fps is {info.get('fps')}, expected {want_fps}")
    want_dur = expected_duration_s(expected_frames, fps)
    # AAC priming/padding can stretch container duration by ~20-50ms;
    # video stream duration is the sync-critical one.
    tol = max(0.1, 1.5 / want_fps)
    for key in ("duration_s", "format_duration_s"):
        got = info.get(key)
        if got is None or abs(got - want_dur) > tol:
            errors.append(f"{key} is {got}, expected {want_dur:.3f} "
                          f"(+/- {tol:.3f})")
            break
    if want_audio and not info.get("audio_codec"):
        errors.append("audio stream missing")
    if not want_audio and info.get("audio_codec"):
        errors.append(f"unexpected audio stream {info['audio_codec']!r}")
    return errors


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# -------------------------------------------------------------------- main

def _fail(msg: str, code: int = 2) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--frames-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--fps", required=True,
                    help="frames per second, e.g. 24 or 30000/1001")
    ap.add_argument("--expected-frames", required=True, type=int)
    ap.add_argument("--audio", type=Path, default=None)
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--preset", default="medium")
    ap.add_argument("--evidence", type=Path, default=None,
                    help="default: <out>.evidence.json next to --out")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--ffprobe", default="ffprobe")
    args = ap.parse_args(argv)

    # Validate everything user-fixable BEFORE requiring ffmpeg, so input
    # errors are reported identically on machines without it.
    try:
        fps = parse_fps(args.fps)
        if not 0 <= args.crf <= 51:
            raise ValidationError(f"--crf must be 0-51, got {args.crf}")
        if args.out.suffix.lower() != ".mp4":
            raise ValidationError(f"--out must end in .mp4, got {args.out}")
        if not args.frames_dir.is_dir():
            raise ValidationError(
                f"--frames-dir is not a directory: {args.frames_dir}")
        if args.audio is not None and not args.audio.is_file():
            raise ValidationError(f"--audio not found: {args.audio}")
        if args.audio is not None and \
                args.audio.resolve() == args.out.resolve():
            raise ValidationError("--audio and --out are the same file")
        names = [p.name for p in args.frames_dir.iterdir() if p.is_file()]
        seq = validate_frame_sequence(names, args.expected_frames)
    except ValidationError as exc:
        return _fail(str(exc))

    for tool in (args.ffmpeg, args.ffprobe):
        if shutil.which(tool) is None and not Path(tool).is_file():
            return _fail(f"{tool} not found on PATH; install ffmpeg or "
                         f"pass --ffmpeg/--ffprobe")

    out = args.out
    evidence_path = args.evidence or out.with_name(out.name + ".evidence.json")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return _fail(f"cannot create output directory: {exc}")

    tmp_out = out.with_name(f".{out.stem}.tmp{out.suffix}")
    cmd = build_ffmpeg_cmd(args.ffmpeg, args.frames_dir, seq, fps,
                           args.expected_frames, args.audio, tmp_out,
                           crf=args.crf, preset=args.preset)
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    evidence: dict = {
        "ok": False,
        "out": str(out),
        "frames_dir": str(args.frames_dir),
        "frame_pattern": seq.pattern_name,
        "frame_start": seq.start,
        "frame_end": seq.end,
        "expected_frames": args.expected_frames,
        "expected_fps": float(fps),
        "expected_duration_s": expected_duration_s(args.expected_frames, fps),
        "audio": str(args.audio) if args.audio else None,
        "errors": [],
    }
    if proc.returncode != 0 or not tmp_out.is_file():
        evidence["errors"].append(
            f"ffmpeg exited {proc.returncode}: {proc.stderr.strip()[-2000:]}")
        tmp_out.unlink(missing_ok=True)
        evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")
        return _fail(evidence["errors"][0], code=1)

    probe_proc = subprocess.run(
        [args.ffprobe, "-v", "error", "-count_frames", "-show_streams",
         "-show_format", "-of", "json", str(tmp_out)],
        capture_output=True, text=True)
    if probe_proc.returncode != 0:
        evidence["errors"].append(
            f"ffprobe exited {probe_proc.returncode}: "
            f"{probe_proc.stderr.strip()[-1000:]}")
    else:
        info = summarise_probe(json.loads(probe_proc.stdout))
        evidence.update(info)
        evidence["errors"] = check_probe(info, args.expected_frames, fps,
                                         want_audio=args.audio is not None)
    evidence["sha256"] = sha256_of(tmp_out)

    if evidence["errors"]:
        failed = out.with_name(out.stem + ".failed" + out.suffix)
        os.replace(tmp_out, failed)
        evidence["failed_file"] = str(failed)
        evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")
        for err in evidence["errors"]:
            print(f"error: probe mismatch: {err}", file=sys.stderr)
        print(f"error: kept failed encode at {failed}; "
              f"evidence at {evidence_path}", file=sys.stderr)
        return 1

    os.replace(tmp_out, out)
    evidence["ok"] = True
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"OK {out} {evidence['resolution']} fps={evidence['fps']} "
          f"frames={evidence['frames']} "
          f"duration={evidence['duration_s']}s sha256={evidence['sha256']}")
    print(f"evidence: {evidence_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
