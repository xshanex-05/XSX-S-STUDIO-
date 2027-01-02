"""Render/export specifications, job plans and the resumable queue.

The core never renders pixels itself (that is a backend's job) and
never pretends to: ``preview``/``render`` in :mod:`xsx.project`
produce validated :class:`JobPlan` objects, and :class:`RenderQueue`
executes a plan through a caller-supplied frame provider callback
with content-hash cache keys and on-disk resume state.  ffmpeg
command construction and ffprobe output parsing are real and tested
against the documented CLI shapes; running ffmpeg is the caller's
choice.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Union

from .errors import (RenderError, ValidationError, choice, content_hash,
                     finite, non_negative, positive, require_name,
                     unit_interval)

ENGINES = ("cycles", "eevee", "workbench", "vector2d", "custom")
IMAGE_FORMATS = ("png", "exr", "jpeg", "tiff", "svg")
CONTAINERS = ("mp4", "mov", "mkv", "webm", "gif")
CODECS = ("libx264", "libx265", "libvpx-vp9", "prores_ks", "mpeg4",
          "gif", "copy")
X264_PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast",
                "medium", "slow", "slower", "veryslow", "placebo")
# Container -> codecs that actually mux into it.  Catching e.g.
# webm+libx264 or mp4+gif here gives an actionable message instead of
# an opaque ffmpeg failure after every frame has rendered.
CONTAINER_CODECS = {
    "mp4": ("libx264", "libx265", "mpeg4"),
    "mov": ("libx264", "libx265", "prores_ks", "mpeg4", "copy"),
    "mkv": ("libx264", "libx265", "libvpx-vp9", "prores_ks", "mpeg4",
            "copy"),
    "webm": ("libvpx-vp9",),
    "gif": ("gif",),
}
CODEC_PIX_FMTS = {
    "libx264": ("yuv420p", "yuvj420p", "yuv422p", "yuv444p",
                "yuv420p10le", "yuv422p10le", "yuv444p10le", "nv12"),
    "libx265": ("yuv420p", "yuvj420p", "yuv422p", "yuv444p",
                "yuv420p10le", "yuv422p10le", "yuv444p10le", "nv12"),
    "libvpx-vp9": ("yuv420p", "yuv422p", "yuv444p", "yuv420p10le",
                   "yuv422p10le", "yuv444p10le"),
    "prores_ks": ("yuv422p10le", "yuv444p10le", "yuva444p10le"),
    "mpeg4": ("yuv420p",),
    "gif": ("rgb8", "bgr8"),
    "copy": (),
}
AUDIO_CODECS = ("aac", "libmp3lame", "libopus", "libvorbis",
                "pcm_s16le", "copy")
# Probed codec name for each encoder, for ffprobe validation.
PROBED_CODEC = {"libx264": "h264", "libx265": "hevc",
                "libvpx-vp9": "vp9", "prores_ks": "prores",
                "mpeg4": "mpeg4", "gif": "gif"}
MAX_DIMENSION = 16384
MAX_FPS = 240.0
MAX_PARSED_FRAMES = 1_000_000


class RenderCancelled(RenderError):
    """Export/queue cancelled by the caller; frames already rendered
    stay cached, so re-running resumes instead of starting over."""


def _contained_relative(value: Any, field_name: str) -> str:
    """A project-relative output path that cannot escape the project.

    Backslashes are rejected outright (they are separators on
    Windows, so ``..\\evil`` must not slip past a POSIX check), as
    are absolute paths, drive prefixes and any ``..`` component --
    even one that would nominally cancel out, e.g. ``a/../b``."""
    path = require_name(value, field_name)
    if "\\" in path:
        raise ValidationError(
            f"{field_name} must use '/' separators, got {value!r}")
    if os.path.isabs(path) or re.match(r"^[A-Za-z]:", path):
        raise ValidationError(
            f"{field_name} must be relative to the project directory, "
            f"got {value!r}")
    if ".." in path.split("/"):
        raise ValidationError(
            f"{field_name} must stay inside the project directory "
            f"(no '..' components), got {value!r}")
    return path


@dataclass(frozen=True)
class FrameRange:
    """Inclusive frame range, e.g. FrameRange(1, 48) or parsed from
    "1-10,15,20-22" (multiple ranges keep authored order, duplicates
    are removed keeping first occurrence)."""

    start: int
    end: int

    def __post_init__(self) -> None:
        for name in ("start", "end"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError(f"frame {name} must be an int")
            if value < 1:
                # Frames are 1-based: frame 1 is t=0 (see
                # Project.sample_frame / JobPlan.cache_key).
                raise ValidationError(
                    f"frame {name} must be >= 1, got {value}")
        if self.end < self.start:
            raise ValidationError(
                f"frame range end {self.end} before start {self.start}")

    @property
    def frames(self) -> tuple[int, ...]:
        return tuple(range(self.start, self.end + 1))

    def __len__(self) -> int:
        return self.end - self.start + 1

    def chunks(self, size: int) -> list["FrameRange"]:
        if isinstance(size, bool) or not isinstance(size, int) or size < 1:
            raise ValidationError("chunk size must be an int >= 1")
        out = []
        start = self.start
        while start <= self.end:
            out.append(FrameRange(start, min(start + size - 1, self.end)))
            start += size
        return out

    @classmethod
    def parse(cls, text: str) -> tuple[int, ...]:
        """Parse "1-10,15,20-22" into a frame tuple."""
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("frame range text must be non-empty")
        frames: list[int] = []
        for part in text.split(","):
            part = part.strip()
            match = re.fullmatch(r"(-?\d+)(?:\s*-\s*(-?\d+))?", part)
            if not match:
                raise ValidationError(f"bad frame range part {part!r}")
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else start
            # Check before materialising: "1-999999999" must be a
            # validation error, not an out-of-memory crash.
            if end - start + 1 > MAX_PARSED_FRAMES or \
                    len(frames) + (end - start + 1) > MAX_PARSED_FRAMES:
                raise ValidationError(
                    f"frame range {text!r} exceeds "
                    f"{MAX_PARSED_FRAMES} frames; render in chunks")
            frames.extend(cls(start, end).frames)
        seen: set[int] = set()
        unique = []
        for frame in frames:
            if frame not in seen:
                seen.add(frame)
                unique.append(frame)
        return tuple(unique)

    def to_dict(self) -> dict[str, Any]:
        return {"start": self.start, "end": self.end}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FrameRange":
        return cls(start=data["start"], end=data["end"])


@dataclass
class RenderSpec:
    width: int = 1080
    height: int = 1920
    fps: float = 24.0
    frame_start: int = 1
    frame_end: Optional[int] = None  # None = derive from duration
    engine: str = "cycles"
    samples: int = 64
    denoise: bool = True
    motion_blur: float = 0.0        # shutter fraction 0..1
    transparent: bool = False
    image_format: str = "png"
    output_dir: str = "render"
    frame_pattern: str = "frame_%04d.png"
    seed: int = 0
    color_management: str = "AgX"
    stop_motion_pose_fps: Optional[float] = None
    device: str = "cpu"             # cpu/gpu: backend decides support

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"render {name} must be a positive int")
            if value > MAX_DIMENSION:
                raise ValidationError(
                    f"render {name} {value} exceeds {MAX_DIMENSION}")
        self.fps = positive(self.fps, "fps")
        if self.fps > MAX_FPS:
            raise ValidationError(
                f"fps {self.fps} exceeds {MAX_FPS:g}; check for a "
                "frame-count-instead-of-fps typo")
        for name in ("denoise", "transparent"):
            if not isinstance(getattr(self, name), bool):
                raise ValidationError(f"{name} must be a bool")
        self.color_management = require_name(
            self.color_management, "color_management")
        if isinstance(self.frame_start, bool) \
                or not isinstance(self.frame_start, int):
            raise ValidationError("frame_start must be an int")
        if self.frame_start < 1:
            raise ValidationError(
                f"frame_start must be >= 1, got {self.frame_start}")
        if self.frame_end is not None:
            if isinstance(self.frame_end, bool) \
                    or not isinstance(self.frame_end, int):
                raise ValidationError("frame_end must be an int")
            if self.frame_end < 1:
                raise ValidationError(
                    f"frame_end must be >= 1, got {self.frame_end}")
            if self.frame_end < self.frame_start:
                raise ValidationError("frame_end before frame_start")
        self.engine = choice(self.engine, "engine", ENGINES)
        if isinstance(self.samples, bool) or not isinstance(self.samples, int) \
                or self.samples < 1:
            raise ValidationError("samples must be an int >= 1")
        self.motion_blur = unit_interval(self.motion_blur, "motion_blur")
        self.image_format = choice(self.image_format, "image_format",
                                   IMAGE_FORMATS)
        self.output_dir = _contained_relative(self.output_dir, "output_dir")
        self.frame_pattern = _contained_relative(
            self.frame_pattern, "frame_pattern")
        if not re.search(r"%0\d+d", self.frame_pattern):
            raise ValidationError(
                "frame_pattern must contain a %0Nd frame placeholder, "
                f"got {self.frame_pattern!r}")
        try:
            # Trial-format: catches '%%04d' (literal % + no arg
            # consumed), extra placeholders, '%s', etc. here as a
            # ValidationError instead of a raw TypeError at render.
            self.frame_pattern % 1
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                "frame_pattern must contain exactly one %0Nd frame "
                f"placeholder, got {self.frame_pattern!r}: {exc}") from exc
        extensions = {"png": (".png",), "exr": (".exr",),
                      "jpeg": (".jpg", ".jpeg"),
                      "tiff": (".tif", ".tiff"), "svg": (".svg",)}
        if not self.frame_pattern.lower().endswith(
                extensions[self.image_format]):
            raise ValidationError(
                f"frame_pattern {self.frame_pattern!r} extension does "
                f"not match image_format {self.image_format!r} "
                f"(expected {'/'.join(extensions[self.image_format])}); "
                "ffmpeg and other tools sniff by extension")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValidationError("seed must be an int")
        if self.stop_motion_pose_fps is not None:
            self.stop_motion_pose_fps = positive(
                self.stop_motion_pose_fps, "stop_motion_pose_fps")
            if self.stop_motion_pose_fps > self.fps:
                raise ValidationError(
                    "stop-motion pose rate above fps would drop poses")
        self.device = choice(self.device, "device", ("cpu", "gpu"))

    def frame_range_for_duration(self, duration: float) -> FrameRange:
        duration = positive(duration, "duration")
        end = self.frame_end
        if end is None:
            count = int(round(duration * self.fps))
            if count < 1:
                raise ValidationError("duration/fps produce zero frames")
            end = self.frame_start + count - 1
        return FrameRange(self.frame_start, end)

    def frame_path(self, frame: int) -> str:
        if isinstance(frame, bool) or not isinstance(frame, int) \
                or frame < 1:
            raise ValidationError(f"frame must be an int >= 1, got {frame!r}")
        try:
            name = self.frame_pattern % frame
        except (TypeError, ValueError) as exc:
            # frame_pattern mutated after construction bypasses
            # __post_init__; still fail as ValidationError.
            raise ValidationError(
                f"bad frame_pattern {self.frame_pattern!r}: {exc}") from exc
        return f"{self.output_dir}/{name}"

    def to_dict(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height, "fps": self.fps,
                "frame_start": self.frame_start, "frame_end": self.frame_end,
                "engine": self.engine, "samples": self.samples,
                "denoise": bool(self.denoise), "motion_blur": self.motion_blur,
                "transparent": bool(self.transparent),
                "image_format": self.image_format,
                "output_dir": self.output_dir,
                "frame_pattern": self.frame_pattern, "seed": self.seed,
                "color_management": self.color_management,
                "stop_motion_pose_fps": self.stop_motion_pose_fps,
                "device": self.device}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RenderSpec":
        if not isinstance(data, dict):
            raise ValidationError("render spec must be an object")
        return cls(**{k: data[k] for k in data if k in {
            "width", "height", "fps", "frame_start", "frame_end", "engine",
            "samples", "denoise", "motion_blur", "transparent",
            "image_format", "output_dir", "frame_pattern", "seed",
            "color_management", "stop_motion_pose_fps", "device"}})


@dataclass
class ExportSpec:
    output_path: str = "export/final.mp4"
    container: str = "mp4"
    codec: str = "libx264"
    crf: int = 18
    preset: str = "medium"
    pix_fmt: str = "yuv420p"
    audio_path: Optional[str] = None
    audio_codec: str = "aac"
    audio_bitrate: str = "192k"

    def __post_init__(self) -> None:
        self.output_path = _contained_relative(
            self.output_path, "export output_path")
        self.container = choice(self.container, "container", CONTAINERS)
        self.codec = choice(self.codec, "codec", CODECS)
        if isinstance(self.crf, bool) or not isinstance(self.crf, int) \
                or not 0 <= self.crf <= 51:
            raise ValidationError("crf must be an int in 0..51")
        self.preset = require_name(self.preset, "preset")
        if self.codec in ("libx264", "libx265") \
                and self.preset not in X264_PRESETS:
            raise ValidationError(
                f"preset {self.preset!r} is not an x264/x265 preset "
                f"({'/'.join(X264_PRESETS)})")
        self.pix_fmt = require_name(self.pix_fmt, "pix_fmt")
        if self.codec not in CONTAINER_CODECS[self.container]:
            raise ValidationError(
                f"codec {self.codec} cannot be muxed into "
                f".{self.container} (allowed: "
                f"{', '.join(CONTAINER_CODECS[self.container])})")
        allowed_pix = CODEC_PIX_FMTS[self.codec]
        if allowed_pix and self.pix_fmt not in allowed_pix:
            raise ValidationError(
                f"pix_fmt {self.pix_fmt!r} is not supported by "
                f"{self.codec} (allowed: {', '.join(allowed_pix)})")
        if not self.output_path.lower().endswith("." + self.container):
            raise ValidationError(
                f"export output_path {self.output_path!r} must end "
                f"with .{self.container} so ffmpeg picks the right "
                "muxer and players sniff the right container")
        self.audio_codec = choice(self.audio_codec, "audio_codec",
                                  AUDIO_CODECS)
        self.audio_bitrate = require_name(self.audio_bitrate,
                                          "audio_bitrate")
        if not re.fullmatch(r"\d{2,4}k", self.audio_bitrate):
            raise ValidationError(
                f"audio_bitrate {self.audio_bitrate!r} must look "
                "like '192k'")
        if self.audio_path is not None:
            # Same containment as output paths: no absolute, drive,
            # backslash or '..' escape from the project directory.
            self.audio_path = _contained_relative(
                self.audio_path, "audio_path")

    def to_dict(self) -> dict[str, Any]:
        return {"output_path": self.output_path, "container": self.container,
                "codec": self.codec, "crf": self.crf, "preset": self.preset,
                "pix_fmt": self.pix_fmt, "audio_path": self.audio_path,
                "audio_codec": self.audio_codec,
                "audio_bitrate": self.audio_bitrate}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExportSpec":
        if not isinstance(data, dict):
            raise ValidationError("export spec must be an object")
        return cls(**{k: data[k] for k in data if k in {
            "output_path", "container", "codec", "crf", "preset", "pix_fmt",
            "audio_path", "audio_codec", "audio_bitrate"}})


@dataclass(frozen=True)
class RenderPreset:
    """A named preview/final quality bundle.

    ``scale`` multiplies the authored resolution (rounded down to
    even dimensions, which yuv420p requires), ``samples_cap`` bounds
    renderer samples, and crf/encoder_preset tune the export encode.
    Presets never change fps, frame range, output paths or format:
    a preview is the same shot, cheaper -- not a different shot."""

    name: str
    scale: float
    samples_cap: Optional[int]
    crf: int
    encoder_preset: str
    description: str


RENDER_PRESETS = {
    "preview": RenderPreset(
        "preview", 0.5, 16, 23, "veryfast",
        "Half resolution, capped samples, fast encode for review."),
    "final": RenderPreset(
        "final", 1.0, None, 18, "medium",
        "Authored resolution and samples, quality encode."),
}


def apply_render_preset(spec: RenderSpec, export: Optional[ExportSpec],
                        name: str) -> tuple[RenderSpec,
                                             Optional[ExportSpec]]:
    """Return (render_spec, export_spec) copies with preset applied.

    The inputs are not mutated, so the authored project spec stays
    the final-quality source of truth."""
    preset = RENDER_PRESETS.get(name)
    if preset is None:
        raise ValidationError(
            f"unknown render preset {name!r} "
            f"(choose {'/'.join(RENDER_PRESETS)})")
    data = spec.to_dict()
    if preset.scale != 1.0:
        for key in ("width", "height"):
            scaled = int(data[key] * preset.scale)
            data[key] = max(2, scaled - scaled % 2)
    if preset.samples_cap is not None:
        data["samples"] = min(data["samples"], preset.samples_cap)
    new_spec = RenderSpec.from_dict(data)
    new_export = None
    if export is not None:
        export_data = export.to_dict()
        if export_data["codec"] in ("libx264", "libx265",
                                     "libvpx-vp9", "mpeg4"):
            export_data["crf"] = preset.crf
        if export_data["codec"] in ("libx264", "libx265"):
            export_data["preset"] = preset.encoder_preset
        new_export = ExportSpec.from_dict(export_data)
    return new_spec, new_export


def _encode_args(spec: RenderSpec, export: ExportSpec) -> list[str]:
    """Shared video-encode argv tail for both ffmpeg builders, so
    the plain and audio-timeline paths can never drift apart."""
    if export.pix_fmt in ("yuv420p", "yuvj420p", "nv12") and \
            (spec.width % 2 or spec.height % 2):
        raise ValidationError(
            f"{export.pix_fmt} needs even dimensions, got "
            f"{spec.width}x{spec.height}; use an even resolution or "
            "the preview preset (which rounds down to even)")
    args = ["-c:v", export.codec]
    if export.codec not in ("copy", "gif", "prores_ks"):
        args += ["-crf", str(export.crf)]
    if export.codec in ("libx264", "libx265"):
        args += ["-preset", export.preset]
    if export.codec != "copy":
        args += ["-pix_fmt", export.pix_fmt]
    args += ["-r", _num(spec.fps)]
    if export.container in ("mp4", "mov"):
        # Moov atom first: the file plays while downloading and
        # previews in chat/social apps without a full download.
        args += ["-movflags", "+faststart"]
    return args


def ffmpeg_command(spec: RenderSpec, export: ExportSpec,
                   frame_range: FrameRange,
                   ffmpeg: str = "ffmpeg") -> list[str]:
    """The exact ffmpeg argv to encode rendered frames (+ optional
    audio) into the export file.  Pure construction; running it is
    the caller's decision."""
    pattern = f"{spec.output_dir}/{spec.frame_pattern}"
    command = [ffmpeg, "-y", "-framerate", _num(spec.fps),
               "-start_number", str(frame_range.start),
               "-i", pattern]
    if export.audio_path:
        command += ["-i", export.audio_path]
        command += ["-map", "0:v", "-map", "1:a"]
    command += ["-frames:v", str(len(frame_range))]
    command += _encode_args(spec, export)
    if export.audio_path:
        # Never -shortest: a short audio file must not truncate the
        # video.  Pad audio with silence and cap both streams at the
        # exact video duration instead.
        video_seconds = len(frame_range) / spec.fps
        command += ["-af", "apad",
                    "-c:a", export.audio_codec,
                    "-b:a", export.audio_bitrate,
                    "-t", _fmt_num(video_seconds)]
    command.append(export.output_path)
    return command


def _fmt_num(value: float) -> str:
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def ffmpeg_mux_command(spec: RenderSpec, export: ExportSpec,
                       frame_range: FrameRange, audio: Any,
                       asset_paths: dict[str, str],
                       ffmpeg: str = "ffmpeg") -> list[str]:
    """ffmpeg argv encoding frames + the project's audio timeline.

    ``audio`` is an AudioSpec (duck-typed); ``asset_paths`` maps
    asset id -> project-relative file path.  Every audible clip
    becomes an input trimmed to source_in/duration, faded, gained
    (clip + track + master dB), panned, delayed to its timeline
    start, then mixed with amix normalize=0 (authored levels are
    preserved; there is deliberately no hidden limiter).  Looping
    clips use -stream_loop and are capped by their duration or the
    video length.  With no usable clips this is exactly
    ffmpeg_command's legacy behaviour."""
    usable: list[tuple[Any, Any, str]] = []
    for track in audio.audible_tracks():
        for clip in track.effective_clips():
            if clip.muted or clip.asset_id is None:
                continue
            path = asset_paths.get(clip.asset_id)
            if path:
                # Asset paths come from the project file; a crafted
                # project must not point ffmpeg outside the project.
                usable.append((track, clip, _contained_relative(
                    path, f"audio asset {clip.asset_id} path")))
    if not usable:
        return ffmpeg_command(spec, export, frame_range, ffmpeg=ffmpeg)

    video_seconds = len(frame_range) / spec.fps
    pattern = f"{spec.output_dir}/{spec.frame_pattern}"
    command = [ffmpeg, "-y", "-framerate", _num(spec.fps),
               "-start_number", str(frame_range.start), "-i", pattern]
    for _track, clip, path in usable:
        if clip.loop:
            command += ["-stream_loop", "-1"]
        command += ["-i", path]

    filters: list[str] = []
    labels: list[str] = []
    for index, (track, clip, _path) in enumerate(usable, start=1):
        chain = []
        end = None
        if clip.duration is not None:
            end = clip.source_in + clip.duration
        elif clip.loop:
            end = clip.source_in + max(0.0, video_seconds - clip.start)
        trim = f"atrim=start={_fmt_num(clip.source_in)}"
        if end is not None:
            trim += f":end={_fmt_num(end)}"
        chain.append(trim)
        chain.append("asetpts=PTS-STARTPTS")
        gain = clip.gain_db + track.gain_db + audio.master_gain_db
        if gain:
            chain.append(f"volume={_fmt_num(gain)}dB")
        if clip.fade_in:
            chain.append(f"afade=t=in:st=0:d={_fmt_num(clip.fade_in)}")
        if clip.fade_out and clip.duration is not None:
            fade_start = max(0.0, clip.duration - clip.fade_out)
            chain.append(
                f"afade=t=out:st={_fmt_num(fade_start)}"
                f":d={_fmt_num(clip.fade_out)}")
        if track.pan:
            chain.append(
                f"stereotools=balance_in={_fmt_num(track.pan)}")
        if clip.start:
            delay_ms = int(round(clip.start * 1000))
            chain.append(f"adelay={delay_ms}|{delay_ms}")
        label = f"a{index}"
        filters.append(f"[{index}:a]" + ",".join(chain) + f"[{label}]")
        labels.append(f"[{label}]")
    if len(labels) == 1:
        filters.append(f"{labels[0]}aresample={audio.sample_rate}[aout]")
    else:
        filters.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:duration=longest:normalize=0,"
            + f"aresample={audio.sample_rate}[aout]")

    command += ["-filter_complex", ";".join(filters),
                "-map", "0:v", "-map", "[aout]",
                "-frames:v", str(len(frame_range)),
                "-t", _fmt_num(video_seconds)]
    command += _encode_args(spec, export)
    command += ["-c:a", export.audio_codec,
                "-b:a", export.audio_bitrate,
                export.output_path]
    return command


def ffprobe_command(path: str, ffprobe: str = "ffprobe") -> list[str]:
    if not path:
        raise ValidationError("ffprobe path must be non-empty")
    return [ffprobe, "-v", "error", "-show_format", "-show_streams",
            "-of", "json", path]


def _num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else repr(float(value))


@dataclass(frozen=True)
class ProbeResult:
    path: Optional[str]
    duration: Optional[float]
    width: Optional[int]
    height: Optional[int]
    fps: Optional[float]
    video_codec: Optional[str]
    audio_codec: Optional[str]
    frame_count: Optional[int]
    streams: tuple[dict[str, Any], ...]


def parse_ffprobe(data: Union[str, dict[str, Any]]) -> ProbeResult:
    """Parse ``ffprobe -of json`` output.  Loud on malformed input
    or a file with no video stream."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            raise RenderError(f"ffprobe output is not JSON: {exc}") from exc
    if not isinstance(data, dict) or "streams" not in data:
        raise RenderError("ffprobe output has no streams")
    streams = data["streams"]
    if not isinstance(streams, list) or not streams or \
            not all(isinstance(s, dict) for s in streams):
        raise RenderError("ffprobe output has an empty stream list")
    # Skip attached pictures (cover art): they report codec_type
    # video but are not the movie.
    video = next((s for s in streams
                  if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get(
                      "attached_pic")), None)
    if video is None:
        raise RenderError("ffprobe output has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {}) if isinstance(data.get("format"), dict) else {}

    def _float_or_none(value: Any) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) and number >= 0 else None

    def _int_or_none(value: Any) -> Optional[int]:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    fps = None
    for rate in (video.get("avg_frame_rate"), video.get("r_frame_rate")):
        if isinstance(rate, str) and "/" in rate:
            numerator, denominator = rate.split("/", 1)
            try:
                denominator_value = float(denominator)
                if denominator_value:
                    fps = float(numerator) / denominator_value
            except ValueError:
                fps = None
        if fps:  # "0/0" is ffprobe for unknown; try the next field
            break
        fps = None
    return ProbeResult(
        path=fmt.get("filename"),
        duration=_float_or_none(fmt.get("duration", video.get("duration"))),
        width=_int_or_none(video.get("width")),
        height=_int_or_none(video.get("height")), fps=fps,
        video_codec=video.get("codec_name"),
        audio_codec=audio.get("codec_name") if audio else None,
        frame_count=_int_or_none(video.get("nb_frames")),
        streams=tuple(streams))


def validate_probe(probe: ProbeResult, spec: RenderSpec,
                   export: ExportSpec, frame_range: FrameRange,
                   expect_audio: bool = False) -> list[str]:
    """Problems list comparing an ffprobe result with what was asked
    for.  Empty means the export is what the spec promised."""
    problems = []
    if (probe.width, probe.height) != (spec.width, spec.height):
        problems.append(
            f"resolution {probe.width}x{probe.height} != "
            f"{spec.width}x{spec.height}")
    if probe.fps is None or abs(probe.fps - spec.fps) > 0.01:
        problems.append(f"fps {probe.fps} != {spec.fps}")
    expected_codec = PROBED_CODEC.get(export.codec)
    if expected_codec and probe.video_codec != expected_codec:
        problems.append(
            f"video codec {probe.video_codec!r} != {expected_codec!r}")
    if probe.frame_count is not None and \
            probe.frame_count != len(frame_range):
        problems.append(
            f"frame count {probe.frame_count} != {len(frame_range)}")
    expected_seconds = len(frame_range) / spec.fps
    if probe.duration is None or abs(
            probe.duration - expected_seconds) > 1 / spec.fps + 0.15:
        problems.append(
            f"duration {probe.duration}s != ~{expected_seconds:.3f}s")
    if expect_audio and not probe.audio_codec:
        problems.append("audio stream missing from export")
    if not expect_audio and probe.audio_codec:
        problems.append(
            f"unexpected audio stream ({probe.audio_codec}) in export")
    return problems


def _png_dimensions(path: Path) -> Optional[tuple[int, int]]:
    try:
        with open(path, "rb") as handle:
            header = handle.read(24)
    except OSError:
        return None
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or \
            header[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", header[16:24])


def validate_frame_sequence(root: Union[str, Path], spec: RenderSpec,
                            frames: Union[FrameRange,
                                          tuple[int, ...]]) -> dict:
    """Preflight a PNG/image sequence before encoding.

    Reports missing/empty/corrupt/wrong-size frames in frame order
    and ``extra`` files matching the pattern outside the requested
    range (stale frames from an earlier, longer render).  Nothing
    is deleted: extras are surfaced so the caller can decide."""
    frame_tuple = frames.frames if isinstance(frames, FrameRange) \
        else tuple(sorted(frames))
    root = Path(root)
    missing, empty, corrupt, wrong_size, ordered = [], [], [], [], []
    for frame in frame_tuple:
        relative = spec.frame_path(frame)
        ordered.append(relative)
        path = root / relative
        if not path.is_file():
            missing.append(frame)
        elif path.stat().st_size == 0:
            empty.append(frame)
        elif spec.image_format == "png":
            dimensions = _png_dimensions(path)
            if dimensions is None:
                corrupt.append(frame)
            elif dimensions != (spec.width, spec.height):
                wrong_size.append(
                    {"frame": frame, "size": list(dimensions)})
    extra = []
    pattern_name = Path(spec.frame_pattern).name
    regex = re.compile(
        "^" + re.escape(pattern_name).replace(
            re.escape(re.search(r"%0\d+d", pattern_name).group(0)),
            r"(\d+)") + "$")
    directory = root / spec.output_dir / Path(spec.frame_pattern).parent
    if directory.is_dir():
        wanted = {Path(p).name for p in ordered}
        for entry in sorted(directory.iterdir()):
            match = regex.match(entry.name)
            if match and entry.name not in wanted and entry.is_file():
                extra.append(entry.name)
    return {"ok": not (missing or empty or corrupt or wrong_size),
            "frames": list(frame_tuple), "ordered_paths": ordered,
            "missing": missing, "empty": empty, "corrupt": corrupt,
            "wrong_size": wrong_size, "extra": extra}


def _ffmpeg_failure_hint(stderr_tail: str) -> str:
    hints = (
        ("Unknown encoder", "this ffmpeg build lacks the requested "
         "encoder; install a full ffmpeg build or pick libx264"),
        ("height not divisible", "resolution must be even for this "
         "pixel format"),
        ("width not divisible", "resolution must be even for this "
         "pixel format"),
        ("No such file or directory", "an input frame or audio file "
         "is missing; re-render the sequence first"),
        ("Permission denied", "the export folder is not writable"),
        ("Invalid argument", "ffmpeg rejected the encode settings; "
         "check codec/container/pixel-format combination"),
    )
    for needle, hint in hints:
        if needle in stderr_tail:
            return hint
    return "see the ffmpeg output above"


def execute_export(spec: RenderSpec, export: ExportSpec,
                   frame_range: FrameRange,
                   root: Union[str, Path] = ".",
                   command: Optional[list[str]] = None,
                   ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe",
                   expect_audio: Optional[bool] = None,
                   on_progress: Optional[Callable[[dict], None]] = None,
                   should_cancel: Optional[Callable[[], bool]] = None,
                   timeout: Optional[float] = None) -> dict[str, Any]:
    """Encode a rendered sequence to MP4/etc. and prove the result.

    Preflights the frame sequence (missing/corrupt frames fail
    before ffmpeg runs and before any existing export is touched),
    encodes to a ``.partial`` sibling with real ``-progress``
    reporting, validates the result with ffprobe against the spec,
    and only then atomically replaces the final file.  A failure or
    cancel therefore never leaves a truncated file at the final
    path, and the rendered frames stay cached for a resume.
    ``command`` overrides the argv (e.g. a plan's audio-mux command);
    its last element must be the export output path."""
    root = Path(root)
    if should_cancel and should_cancel():
        raise RenderCancelled(
            "export cancelled before encoding started; rendered "
            "frames are cached, re-run to resume")
    sequence = validate_frame_sequence(root, spec, frame_range)
    if not sequence["ok"]:
        details = "; ".join(
            f"{key}={sequence[key][:8]}"
            for key in ("missing", "empty", "corrupt", "wrong_size")
            if sequence[key])
        raise RenderError(
            f"cannot export: frame sequence under "
            f"{root / spec.output_dir} is incomplete ({details}). "
            "Re-render those frames, then export again.")
    if expect_audio is None:
        expect_audio = bool(export.audio_path) or bool(
            command and "-filter_complex" in command)
    if command is None:
        if export.audio_path and not (root / export.audio_path).is_file():
            raise RenderError(
                f"cannot export: audio file {export.audio_path!r} "
                f"not found under {root}")
        command = ffmpeg_command(spec, export, frame_range,
                                 ffmpeg=ffmpeg)
    if not command or command[-1] != export.output_path:
        raise RenderError(
            "export command must end with the export output path "
            f"{export.output_path!r}")
    executable = command[0]
    if shutil.which(executable) is None and not Path(executable).exists():
        raise RenderError(
            f"ffmpeg not found ({executable!r}); install ffmpeg and "
            "make sure it is on PATH, then export again")
    if shutil.which(ffprobe) is None and not Path(ffprobe).exists():
        raise RenderError(
            f"ffprobe not found ({ffprobe!r}); it ships with ffmpeg "
            "and is required to validate the export")

    output = root / export.output_path
    output.parent.mkdir(parents=True, exist_ok=True)
    partial_name = output.stem + ".partial" + output.suffix
    partial = output.with_name(partial_name)
    partial.unlink(missing_ok=True)
    argv = [command[0], "-nostats", "-progress", "pipe:1"] + \
        list(command[1:-1]) + [str(Path(export.output_path).parent /
                                   partial_name)]
    started = time.monotonic()
    stderr_file = tempfile.TemporaryFile(mode="w+")
    try:
        process = subprocess.Popen(argv, cwd=root,
                                   stdout=subprocess.PIPE,
                                   stderr=stderr_file, text=True)
    except OSError as exc:
        raise RenderError(f"could not start ffmpeg: {exc}") from exc
    total = len(frame_range)
    progress: dict[str, Any] = {}
    cancelled = False
    timed_out = False
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if should_cancel and should_cancel():
                cancelled = True
                process.terminate()
                break
            if timeout and time.monotonic() - started > timeout:
                timed_out = True
                process.terminate()
                break
            key, _, value = line.strip().partition("=")
            if key in ("frame", "fps", "speed", "out_time", "progress"):
                progress[key] = value
            if key == "frame" and on_progress:
                try:
                    done = int(value)
                except ValueError:
                    continue
                on_progress({
                    "frame": done, "total": total,
                    "fraction": min(1.0, done / total),
                    "fps": progress.get("fps"),
                    "speed": progress.get("speed"),
                    "elapsed": time.monotonic() - started})
        if process.stdout:
            process.stdout.close()
        try:
            returncode = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            returncode = process.wait()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    stderr_file.seek(0)
    stderr_tail = stderr_file.read()[-3000:]
    stderr_file.close()
    if cancelled:
        partial.unlink(missing_ok=True)
        raise RenderCancelled(
            "export cancelled; partial file removed, rendered "
            "frames are cached, re-run to resume")
    if timed_out:
        partial.unlink(missing_ok=True)
        raise RenderError(
            f"export timed out after {timeout}s; partial file "
            "removed, frames are cached, re-run to resume or use "
            "the preview preset")
    if returncode != 0 or not partial.is_file() or \
            partial.stat().st_size == 0:
        partial.unlink(missing_ok=True)
        raise RenderError(
            f"ffmpeg export failed (exit {returncode}): "
            f"{_ffmpeg_failure_hint(stderr_tail)}\n{stderr_tail}")
    probe_run = subprocess.run(
        ffprobe_command(str(partial), ffprobe=ffprobe),
        capture_output=True, text=True, timeout=60)
    if probe_run.returncode != 0:
        partial.unlink(missing_ok=True)
        raise RenderError(
            "ffprobe could not read the encoded export: "
            + probe_run.stderr.strip()[-1000:])
    probe = parse_ffprobe(probe_run.stdout)
    problems = validate_probe(probe, spec, export, frame_range,
                              expect_audio=expect_audio)
    if problems:
        partial.unlink(missing_ok=True)
        raise RenderError(
            "export failed validation (previous export, if any, "
            "was left untouched): " + "; ".join(problems))
    os.replace(partial, output)
    return {"ok": True, "output": str(output),
            "size": output.stat().st_size,
            "elapsed": time.monotonic() - started,
            "extra_frames": sequence["extra"],
            "probe": {"width": probe.width, "height": probe.height,
                      "fps": probe.fps, "duration": probe.duration,
                      "frame_count": probe.frame_count,
                      "video_codec": probe.video_codec,
                      "audio_codec": probe.audio_codec}}


@dataclass
class JobPlan:
    """A validated, deterministic render/preview/export plan.

    ``id`` and per-frame ``cache_keys`` derive from the project
    content hash + specs + frame, so re-planning an unchanged
    project reproduces the identical plan and the queue can skip
    cached frames safely."""

    kind: str  # preview / render / export
    project_name: str
    project_hash: str
    frames: tuple[int, ...]
    render_spec: dict[str, Any]
    export_spec: Optional[dict[str, Any]] = None
    backend: str = "blender"
    scene_name: Optional[str] = None
    output_paths: dict[int, str] = field(default_factory=dict)
    ffmpeg: Optional[list[str]] = None
    warnings: tuple[str, ...] = ()
    asset_hashes: dict[str, str] = field(default_factory=dict)
    backend_version: str = "1"
    scene_state_hash: str = ""
    revision: int = 0

    def __post_init__(self) -> None:
        self.kind = choice(self.kind, "job kind",
                           ("preview", "render", "export"))
        self.project_name = require_name(self.project_name, "project_name")
        if not self.frames:
            raise ValidationError("job plan needs at least one frame")
        if any(isinstance(f, bool) or not isinstance(f, int) or f < 1
               for f in self.frames):
            raise ValidationError(
                f"job plan frames must be ints >= 1, got {self.frames!r}")
        if len(set(self.frames)) != len(self.frames):
            raise ValidationError("job plan frames contain duplicates")
        self.project_hash = require_name(self.project_hash,
                                         "project_hash")
        self.backend = require_name(self.backend, "backend")
        if not isinstance(self.render_spec, dict):
            raise ValidationError("job plan render_spec must be an object")
        fps = self.render_spec.get("fps", 24)
        if isinstance(fps, bool) or not isinstance(fps, (int, float)) \
                or not math.isfinite(fps) or fps <= 0:
            raise ValidationError(
                f"job plan render_spec fps must be positive, got {fps!r}")

    @property
    def ordered_frames(self) -> tuple[int, ...]:
        """Frames in render order: always ascending, whatever order
        they were authored in, so sequences and progress are stable."""
        return tuple(sorted(self.frames))

    @property
    def is_contiguous(self) -> bool:
        ordered = self.ordered_frames
        return ordered == tuple(range(ordered[0], ordered[-1] + 1))

    @property
    def id(self) -> str:
        return content_hash({
            "kind": self.kind, "project_hash": self.project_hash,
            "frames": list(self.frames), "render": self.render_spec,
            "export": self.export_spec, "backend": self.backend,
            "scene": self.scene_name})[:16]

    def cache_key(self, frame: int) -> str:
        if frame not in self.frames:
            raise ValidationError(f"frame {frame} is not in this job plan")
        return content_hash({
            "project_hash": self.project_hash, "revision": self.revision,
            # Frame 1 is t=0, matching Project.sample_frame and the
            # desktop renderer's frame_0001.
            "frame": frame, "time": (frame - 1) / float(self.render_spec.get("fps", 24)),
            "render": self.render_spec, "backend": self.backend,
            "backend_version": self.backend_version,
            "assets": self.asset_hashes,
            "scene_state": self.scene_state_hash,
            "scene": self.scene_name})

    @property
    def cache_keys(self) -> dict[int, str]:
        return {frame: self.cache_key(frame) for frame in self.frames}

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind,
                "project_name": self.project_name,
                "project_hash": self.project_hash,
                "frames": list(self.frames),
                "render_spec": self.render_spec,
                "export_spec": self.export_spec, "backend": self.backend,
                "scene_name": self.scene_name,
                "output_paths": {str(k): v for k, v in self.output_paths.items()},
                "cache_keys": {str(k): v for k, v in self.cache_keys.items()},
                "ffmpeg": self.ffmpeg, "warnings": list(self.warnings)}


# Frame provider: (plan, frame, output_path) -> bytes | path | None.
# Returning bytes writes them; returning a path copies that file;
# returning None means the provider already wrote output_path.
FrameProvider = Callable[[JobPlan, int, Path], Union[bytes, str, Path, None]]


class RenderQueue:
    """Executes job plans through a frame provider, with cache
    skipping and resumable state.

    State (per job id: completed frames with cache key + file hash)
    is written atomically after every frame when ``state_path`` is
    given, so an interrupted render resumes exactly where it stopped
    and a changed project (different cache keys) re-renders instead
    of serving stale frames.
    """

    def __init__(self, plans: Optional[list[JobPlan]] = None,
                 state_path: Optional[Union[str, Path]] = None,
                 root: Optional[Union[str, Path]] = None) -> None:
        self.plans: list[JobPlan] = list(plans or [])
        self.state_path = Path(state_path) if state_path else None
        self.root = Path(root) if root else Path(".")
        self._state: dict[str, Any] = {"jobs": {}}
        # Set when a corrupt state file was quarantined and the
        # queue started fresh (safe: everything re-renders, nothing
        # stale is served).  Surfaced in status()/execute reports.
        self.state_recovered: Optional[str] = None
        if self.state_path and self.state_path.exists():
            try:
                loaded = json.loads(self.state_path.read_text("utf-8"))
                if not isinstance(loaded, dict) or \
                        not isinstance(loaded.get("jobs"), dict) or \
                        not all(isinstance(v, dict)
                                for v in loaded["jobs"].values()):
                    raise ValueError("state has no valid jobs table")
                self._state = loaded
            except (OSError, ValueError) as exc:
                backup = self.state_path.with_suffix(
                    self.state_path.suffix + ".corrupt")
                counter = 1
                while backup.exists():
                    backup = self.state_path.with_suffix(
                        f"{self.state_path.suffix}.corrupt{counter}")
                    counter += 1
                try:
                    os.replace(self.state_path, backup)
                except OSError as move_exc:
                    raise RenderError(
                        f"render queue state {self.state_path} is "
                        f"unreadable ({exc}) and could not be "
                        f"quarantined: {move_exc}") from move_exc
                self.state_recovered = (
                    f"corrupt queue state quarantined to {backup} "
                    f"({exc}); starting fresh, frames will re-render")

    def add(self, plan: JobPlan) -> JobPlan:
        if any(existing.id == plan.id for existing in self.plans):
            raise RenderError(f"job {plan.id} is already queued")
        self.plans.append(plan)
        return plan

    def _save_state(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        # Per-process temp name + fsync before replace: a crash or a
        # second queue instance can never leave a torn state file.
        tmp = self.state_path.with_suffix(
            f"{self.state_path.suffix}.tmp{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(self._state, sort_keys=True,
                                    indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.state_path)

    def _output_path(self, plan: JobPlan, frame: int) -> Path:
        relative = plan.output_paths.get(frame)
        if not relative:
            raise RenderError(
                f"job {plan.id} frame {frame} has no output path")
        root = self.root.resolve()
        output = (root / relative).resolve()
        if output != root and root not in output.parents:
            raise RenderError(
                f"job {plan.id} frame {frame} output path "
                f"{relative!r} escapes the render root")
        return output

    def _cached(self, plan: JobPlan, frame: int, output: Path) -> bool:
        record = self._state["jobs"].get(plan.id, {}).get(str(frame))
        if not isinstance(record, dict) or \
                record.get("cache_key") != plan.cache_key(frame):
            return False
        if not output.is_file() or output.stat().st_size == 0:
            return False
        if record.get("bytes") not in (None, output.stat().st_size):
            return False
        digest = hashlib.sha256(output.read_bytes()).hexdigest()
        return digest == record.get("sha256")

    def status(self) -> dict[str, Any]:
        """Queue visibility snapshot for a UI: per-job cached /
        pending frames and overall completion, without rendering."""
        jobs = []
        total = cached_total = 0
        for plan in self.plans:
            pending = list(self.pending_frames(plan))
            cached = [f for f in plan.ordered_frames
                      if f not in pending]
            total += len(plan.frames)
            cached_total += len(cached)
            jobs.append({
                "id": plan.id, "kind": plan.kind,
                "project_name": plan.project_name,
                "scene_name": plan.scene_name, "backend": plan.backend,
                "frames": list(plan.ordered_frames),
                "total": len(plan.frames), "cached": cached,
                "pending": pending,
                "contiguous": plan.is_contiguous,
                "output_paths": {str(k): v for k, v in
                                 plan.output_paths.items()},
                "warnings": list(plan.warnings)})
        return {"jobs": jobs, "jobs_total": len(self.plans),
                "frames_total": total, "frames_cached": cached_total,
                "frames_pending": total - cached_total,
                "fraction_cached": cached_total / total if total else 1.0,
                "state_path": str(self.state_path)
                if self.state_path else None,
                "state_recovered": self.state_recovered}

    def execute(self, provider: FrameProvider, *,
                max_frames: Optional[int] = None,
                continue_on_error: bool = False,
                should_cancel: Optional[Callable[[], bool]] = None,
                on_progress: Optional[Callable[[dict[str, Any]], None]] = None) -> dict[str, Any]:
        """Run queued jobs in ascending frame order per job.

        Returns a report with completed / skipped (cache) / failed /
        remaining frame lists per job, overall totals, elapsed time
        and cancellation state.  ``max_frames`` bounds this call
        (the resume mechanism).  Progress callbacks fire for cached,
        completed and failed frames with per-job and overall
        fractions plus an ETA from frames actually rendered in this
        call (None until one completes).  A non-cached frame's stale
        file is removed before the provider runs and any partial
        output is removed on failure, so a failed/cancelled render
        can never leave a stale frame in the sequence."""
        if not callable(provider):
            raise RenderError(
                "render queue needs a frame provider callback; the core "
                "does not render pixels itself")
        if max_frames is not None and max_frames < 1:
            raise RenderError("max_frames must be >= 1")
        started = time.monotonic()
        report: dict[str, Any] = {
            "jobs": {}, "completed": 0, "skipped": 0, "failed": 0,
            "remaining": 0, "cancelled": False,
            "state_recovered": self.state_recovered}
        budget = max_frames
        overall_total = sum(len(p.frames) for p in self.plans)
        overall_done = 0
        rendered = 0

        def emit(plan, frame, event, job_report):
            nonlocal overall_done
            if event in ("completed", "skipped"):
                overall_done += 1
            if not on_progress:
                return
            done = len(job_report["completed"]) + \
                len(job_report["skipped"])
            elapsed = time.monotonic() - started
            eta = None
            if rendered:
                eta = elapsed / rendered * max(
                    0, overall_total - overall_done)
            try:
                on_progress({
                    "job": plan.id, "frame": frame, "event": event,
                    "done": done, "total": len(plan.frames),
                    "fraction": done / len(plan.frames),
                    "overall_done": overall_done,
                    "overall_total": overall_total,
                    "overall_fraction": overall_done / overall_total
                    if overall_total else 1.0,
                    "elapsed": elapsed, "eta_seconds": eta})
            except Exception as exc:  # a UI callback must not kill
                report.setdefault(  # the render; surface it instead
                    "progress_error", f"{type(exc).__name__}: {exc}")

        def remaining_of(plan, job_report):
            settled = (set(job_report["completed"])
                       | set(job_report["skipped"])
                       | {f["frame"] for f in job_report["failed"]}
                       | set(job_report["remaining"]))
            return [f for f in plan.ordered_frames if f not in settled]

        stop = False
        for plan in self.plans:
            job_report: dict[str, Any] = {
                "completed": [], "skipped": [], "failed": [],
                "remaining": [], "cancelled": False}
            report["jobs"][plan.id] = job_report
            if stop:
                job_report["remaining"] = list(plan.ordered_frames)
                job_report["cancelled"] = report["cancelled"]
                continue
            records = self._state["jobs"].setdefault(plan.id, {})
            for frame in plan.ordered_frames:
                try:
                    cancelled = bool(should_cancel and should_cancel())
                except Exception as exc:
                    job_report["failed"].append({
                        "frame": frame,
                        "error": f"cancel check failed: "
                                 f"{type(exc).__name__}: {exc}"})
                    job_report["remaining"] = remaining_of(
                        plan, job_report)
                    stop = True
                    break
                if cancelled:
                    job_report["remaining"] = remaining_of(
                        plan, job_report)
                    job_report["cancelled"] = True
                    report["cancelled"] = True
                    stop = True
                    break
                relative = plan.output_paths.get(frame)
                output = self._output_path(plan, frame)
                if self._cached(plan, frame, output):
                    job_report["skipped"].append(frame)
                    emit(plan, frame, "skipped", job_report)
                    continue
                if budget is not None and budget <= 0:
                    job_report["remaining"].append(frame)
                    continue
                if budget is not None:
                    budget -= 1
                output.parent.mkdir(parents=True, exist_ok=True)
                # Stale frame from an earlier project state: remove
                # before rendering so failure leaves a gap (which
                # export preflight reports), never a wrong frame.
                output.unlink(missing_ok=True)
                try:
                    result = provider(plan, frame, output)
                    if isinstance(result, (bytes, bytearray)):
                        if not result:
                            raise RenderError(
                                f"provider returned empty bytes for "
                                f"frame {frame}")
                        self._write_atomic(output, bytes(result))
                    elif isinstance(result, (str, Path)):
                        source = Path(result)
                        if source.resolve() != output.resolve():
                            self._write_atomic(
                                output, source.read_bytes())
                    elif result is not None:
                        raise RenderError(
                            f"provider returned {type(result).__name__} "
                            f"for frame {frame}; expected bytes, a "
                            "path, or None after writing the output")
                    if not output.is_file() or \
                            output.stat().st_size == 0:
                        raise RenderError(
                            f"provider produced no output for frame "
                            f"{frame} at {output}")
                except Exception as exc:  # provider failure is data
                    output.unlink(missing_ok=True)  # partial frame
                    records.pop(str(frame), None)
                    job_report["failed"].append(
                        {"frame": frame,
                         "error": f"{type(exc).__name__}: {exc}",
                         "hint": "frame removed; fix the cause and "
                                 "re-run, completed frames are cached"})
                    self._save_state()
                    emit(plan, frame, "failed", job_report)
                    if not continue_on_error:
                        job_report["remaining"] = remaining_of(
                            plan, job_report)
                        stop = True
                        break
                    continue
                records[str(frame)] = {
                    "cache_key": plan.cache_key(frame),
                    "sha256": hashlib.sha256(
                        output.read_bytes()).hexdigest(),
                    "bytes": output.stat().st_size,
                    "path": relative}
                self._save_state()
                job_report["completed"].append(frame)
                rendered += 1
                emit(plan, frame, "completed", job_report)
        self._tally(report)
        report["elapsed"] = time.monotonic() - started
        report["ok"] = not report["failed"] and not report["remaining"]
        return report

    @staticmethod
    def _write_atomic(output: Path, data: bytes) -> None:
        tmp = output.with_name(output.name + f".tmp{os.getpid()}")
        tmp.write_bytes(data)
        os.replace(tmp, output)

    @staticmethod
    def _tally(report: dict[str, Any]) -> None:
        for key in ("completed", "skipped", "failed", "remaining"):
            report[key] = sum(len(job[key]) for job in report["jobs"].values())

    def pending_frames(self, plan: JobPlan) -> tuple[int, ...]:
        out = []
        for frame in plan.ordered_frames:
            output = self._output_path(plan, frame)
            if not self._cached(plan, frame, output):
                out.append(frame)
        return tuple(out)
