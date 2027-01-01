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
import os
import re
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
        self.fps = positive(self.fps, "fps")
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
        self.pix_fmt = require_name(self.pix_fmt, "pix_fmt")
        if self.audio_path is not None:
            self.audio_path = require_name(self.audio_path, "audio_path")
            if os.path.isabs(self.audio_path):
                raise ValidationError("audio_path must be relative")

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
    command += ["-frames:v", str(len(frame_range)),
                "-c:v", export.codec]
    if export.codec not in ("copy", "gif", "prores_ks"):
        command += ["-crf", str(export.crf), "-preset", export.preset]
    command += ["-pix_fmt", export.pix_fmt, "-r", _num(spec.fps)]
    if export.audio_path:
        command += ["-c:a", export.audio_codec,
                    "-b:a", export.audio_bitrate, "-shortest"]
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
                usable.append((track, clip, path))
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
                "-t", _fmt_num(video_seconds),
                "-c:v", export.codec]
    if export.codec not in ("copy", "gif", "prores_ks"):
        command += ["-crf", str(export.crf), "-preset", export.preset]
    command += ["-pix_fmt", export.pix_fmt, "-r", _num(spec.fps),
                "-c:a", export.audio_codec,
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
    if not isinstance(streams, list) or not streams:
        raise RenderError("ffprobe output has an empty stream list")
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise RenderError("ffprobe output has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {}) if isinstance(data.get("format"), dict) else {}

    def _float_or_none(value: Any) -> Optional[float]:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    fps = None
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate")
    if isinstance(rate, str) and "/" in rate:
        numerator, denominator = rate.split("/", 1)
        try:
            denominator_value = float(denominator)
            if denominator_value:
                fps = float(numerator) / denominator_value
        except ValueError:
            fps = None
    frame_count = None
    if video.get("nb_frames") is not None:
        try:
            frame_count = int(video["nb_frames"])
        except (TypeError, ValueError):
            frame_count = None
    return ProbeResult(
        path=fmt.get("filename"),
        duration=_float_or_none(fmt.get("duration", video.get("duration"))),
        width=video.get("width"), height=video.get("height"), fps=fps,
        video_codec=video.get("codec_name"),
        audio_codec=audio.get("codec_name") if audio else None,
        frame_count=frame_count, streams=tuple(streams))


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
            "frame": frame, "time": (frame - 1) / float(self.render_spec.get("fps", 24) or 24),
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
        if self.state_path and self.state_path.exists():
            try:
                loaded = json.loads(self.state_path.read_text("utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise RenderError(
                    f"render queue state {self.state_path} is unreadable: "
                    f"{exc}") from exc
            if not isinstance(loaded, dict) or "jobs" not in loaded:
                raise RenderError("render queue state has no jobs table")
            self._state = loaded

    def add(self, plan: JobPlan) -> JobPlan:
        if any(existing.id == plan.id for existing in self.plans):
            raise RenderError(f"job {plan.id} is already queued")
        self.plans.append(plan)
        return plan

    def _save_state(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(self._state, sort_keys=True, indent=2),
                       encoding="utf-8")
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
        if not record or record.get("cache_key") != plan.cache_key(frame):
            return False
        if not output.exists() or output.stat().st_size == 0:
            return False
        digest = hashlib.sha256(output.read_bytes()).hexdigest()
        return digest == record.get("sha256")

    def execute(self, provider: FrameProvider, *,
                max_frames: Optional[int] = None,
                continue_on_error: bool = False,
                should_cancel: Optional[Callable[[], bool]] = None,
                on_progress: Optional[Callable[[dict[str, Any]], None]] = None) -> dict[str, Any]:
        """Run queued jobs.  Returns a report with completed /
        skipped (cache) / failed / remaining frame lists per job.
        ``max_frames`` bounds this call (the resume mechanism)."""
        if not callable(provider):
            raise RenderError(
                "render queue needs a frame provider callback; the core "
                "does not render pixels itself")
        if max_frames is not None and max_frames < 1:
            raise RenderError("max_frames must be >= 1")
        report: dict[str, Any] = {"jobs": {}, "completed": 0,
                                  "skipped": 0, "failed": 0, "remaining": 0}
        budget = max_frames
        for plan in self.plans:
            job_report = {"completed": [], "skipped": [], "failed": [],
                          "remaining": []}
            records = self._state["jobs"].setdefault(plan.id, {})
            for frame in plan.frames:
                if should_cancel and should_cancel():
                    job_report["remaining"].extend(
                        f for f in plan.frames if f not in job_report["completed"]
                        and f not in job_report["skipped"] and f not in job_report["remaining"])
                    job_report["cancelled"] = True
                    break
                relative = plan.output_paths.get(frame)
                output = self._output_path(plan, frame)
                if self._cached(plan, frame, output):
                    job_report["skipped"].append(frame)
                    continue
                if budget is not None and budget <= 0:
                    job_report["remaining"].append(frame)
                    continue
                if budget is not None:
                    budget -= 1
                output.parent.mkdir(parents=True, exist_ok=True)
                try:
                    result = provider(plan, frame, output)
                    if isinstance(result, (bytes, bytearray)):
                        if not result:
                            raise RenderError(
                                f"provider returned empty bytes for "
                                f"frame {frame}")
                        output.write_bytes(bytes(result))
                    elif isinstance(result, (str, Path)):
                        source = Path(result)
                        if source.resolve() != output.resolve():
                            output.write_bytes(source.read_bytes())
                    if not output.exists() or output.stat().st_size == 0:
                        raise RenderError(
                            f"provider produced no output for frame {frame} "
                            f"at {output}")
                except Exception as exc:  # provider failure is data
                    job_report["failed"].append(
                        {"frame": frame, "error": f"{type(exc).__name__}: {exc}"})
                    self._save_state()
                    if not continue_on_error:
                        job_report["remaining"].extend(
                            f for f in plan.frames
                            if f not in job_report["completed"]
                            and f not in job_report["skipped"]
                            and f != frame
                            and f not in job_report["remaining"])
                        report["jobs"][plan.id] = job_report
                        self._tally(report)
                        return report
                    continue
                records[str(frame)] = {
                    "cache_key": plan.cache_key(frame),
                    "sha256": hashlib.sha256(
                        output.read_bytes()).hexdigest(),
                    "path": relative}
                self._save_state()
                job_report["completed"].append(frame)
                if on_progress:
                    done = len(job_report["completed"]) + len(job_report["skipped"])
                    on_progress({"job": plan.id, "frame": frame, "done": done,
                                 "total": len(plan.frames),
                                 "fraction": done / len(plan.frames)})
            report["jobs"][plan.id] = job_report
        self._tally(report)
        return report

    @staticmethod
    def _tally(report: dict[str, Any]) -> None:
        for key in ("completed", "skipped", "failed", "remaining"):
            report[key] = sum(len(job[key]) for job in report["jobs"].values())

    def pending_frames(self, plan: JobPlan) -> tuple[int, ...]:
        out = []
        for frame in plan.frames:
            output = self._output_path(plan, frame)
            if not self._cached(plan, frame, output):
                out.append(frame)
        return tuple(out)
