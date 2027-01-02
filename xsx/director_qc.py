"""Director QC for XSX Studio (additive v1 module).

Automated checks a director/editor would otherwise eyeball:

* shot continuity (180-degree rule, screen direction, character/prop
  continuity, jump cuts, shot duration),
* foot slide / penetration / floating contact from foot samples,
* character/prop AABB clipping and out-of-frame bounds,
* rendered-frame metrics via Pillow (black / blown / duplicate /
  flicker frames, luminance, sharpness),
* audio clipping / silence / DC offset from samples or a WAV file,
* export-spec mismatch (resolution, fps, duration, codec, audio),
* contact-sheet generation from frames,
* an optional AI-QC provider interface that is privacy-first: the
  built-in provider is local and deterministic, and any provider that
  requires uploading frames is refused unless the caller explicitly
  opts in through ``PrivacyPolicy``.  This module contains no network
  code at all; an upload-capable provider would have to bring its own
  transport and still pass the policy gate here.

Everything is deterministic and local.  Issues carry severity, a
stable code, and frame/time where applicable so a UI can seek to them.
"""
from __future__ import annotations

import math
import statistics
import struct
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import (Any, Iterable, Mapping, Optional, Protocol, Sequence,
                    Union, runtime_checkable)

from .errors import ValidationError, finite, require_name

try:  # Pillow is a declared runtime dependency; fail loudly if absent.
    from PIL import Image, ImageDraw
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "xsx.director_qc needs Pillow (declared in requirements.txt)") from exc

SEVERITIES = ("error", "warning", "info")


class QCError(ValidationError):
    """QC input is malformed (as opposed to a QC finding)."""


@dataclass(frozen=True)
class QCIssue:
    severity: str
    code: str
    message: str
    frame: Optional[int] = None
    time: Optional[float] = None
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise QCError(f"severity must be one of {SEVERITIES}")

    def to_dict(self) -> dict[str, Any]:
        return {"severity": self.severity, "code": self.code,
                "message": self.message, "frame": self.frame,
                "time": self.time, "details": dict(self.details)}


@dataclass
class QCReport:
    issues: list[QCIssue] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def add(self, severity: str, code: str, message: str,
            frame: Optional[int] = None, time: Optional[float] = None,
            **details: Any) -> QCIssue:
        issue = QCIssue(severity, code, message, frame, time, details)
        self.issues.append(issue)
        return issue

    def extend(self, other: "QCReport") -> "QCReport":
        self.issues.extend(other.issues)
        self.metrics.update(other.metrics)
        return self

    @property
    def errors(self) -> list[QCIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[QCIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def passed(self) -> bool:
        return not self.errors

    def by_code(self, code: str) -> list[QCIssue]:
        return [i for i in self.issues if i.code == code]

    def summary(self) -> str:
        return (f"{'PASS' if self.passed else 'FAIL'}: "
                f"{len(self.errors)} error(s), {len(self.warnings)} "
                f"warning(s), {len(self.issues)} issue(s) total")

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "summary": self.summary(),
                "issues": [i.to_dict() for i in self.issues],
                "metrics": self.metrics}


# ----------------------------------------------------------------------
# Shot continuity
# ----------------------------------------------------------------------

@dataclass
class Shot:
    name: str
    start_frame: int
    end_frame: int  # exclusive
    camera: str = ""
    characters: tuple = ()
    props: Mapping[str, str] = field(default_factory=dict)  # prop -> state
    screen_direction: str = "neutral"  # "left_to_right"|"right_to_left"|"neutral"
    axis_side: str = "neutral"  # "left"|"right"|"neutral" of the action axis
    framing: str = ""  # e.g. "wide", "medium", "closeup"
    fps: float = 24.0

    def __post_init__(self) -> None:
        require_name(self.name, "shot name")
        if self.end_frame <= self.start_frame:
            raise QCError(f"shot {self.name!r} end_frame must exceed start_frame")
        if self.screen_direction not in ("left_to_right", "right_to_left",
                                         "neutral"):
            raise QCError(f"shot {self.name!r} bad screen_direction "
                          f"{self.screen_direction!r}")
        if self.axis_side not in ("left", "right", "neutral"):
            raise QCError(f"shot {self.name!r} bad axis_side {self.axis_side!r}")
        self.characters = tuple(self.characters)

    @property
    def duration_frames(self) -> int:
        return self.end_frame - self.start_frame

    @property
    def duration_seconds(self) -> float:
        return self.duration_frames / self.fps


def check_shot_continuity(shots: Sequence[Shot],
                          min_shot_seconds: float = 0.5,
                          max_shot_seconds: Optional[float] = None,
                          ) -> QCReport:
    """Continuity across an ordered shot list (assumed in edit order)."""
    report = QCReport()
    ordered = sorted(shots, key=lambda s: (s.start_frame, s.name))
    if [s.name for s in ordered] != [s.name for s in shots]:
        report.add("warning", "shots_out_of_order",
                   "shot list was not in start_frame order; checked sorted")
    for shot in ordered:
        if shot.duration_seconds < min_shot_seconds:
            report.add("warning", "shot_too_short",
                       f"shot {shot.name!r} is {shot.duration_seconds:.2f}s "
                       f"(< {min_shot_seconds}s); may read as a flash frame",
                       frame=shot.start_frame,
                       duration_seconds=shot.duration_seconds)
        if max_shot_seconds is not None and \
                shot.duration_seconds > max_shot_seconds:
            report.add("info", "shot_very_long",
                       f"shot {shot.name!r} runs "
                       f"{shot.duration_seconds:.1f}s "
                       f"(> {max_shot_seconds}s)",
                       frame=shot.start_frame,
                       duration_seconds=shot.duration_seconds)
    for prev, nxt in zip(ordered, ordered[1:]):
        if nxt.start_frame < prev.end_frame:
            report.add("error", "shots_overlap",
                       f"shots {prev.name!r} and {nxt.name!r} overlap in time",
                       frame=nxt.start_frame)
        elif nxt.start_frame > prev.end_frame:
            report.add("warning", "timeline_gap",
                       f"gap of {nxt.start_frame - prev.end_frame} frame(s) "
                       f"between {prev.name!r} and {nxt.name!r}",
                       frame=prev.end_frame,
                       gap_frames=nxt.start_frame - prev.end_frame)
        # 180-degree rule: camera crosses the action axis.
        if prev.axis_side != "neutral" and nxt.axis_side != "neutral" \
                and prev.axis_side != nxt.axis_side:
            report.add("warning", "axis_crossed",
                       f"camera crosses the 180-degree axis between "
                       f"{prev.name!r} ({prev.axis_side}) and "
                       f"{nxt.name!r} ({nxt.axis_side}); screen positions "
                       "will flip", frame=nxt.start_frame)
        # Screen direction reversal without a neutral shot between.
        if prev.screen_direction != "neutral" \
                and nxt.screen_direction != "neutral" \
                and prev.screen_direction != nxt.screen_direction:
            report.add("warning", "screen_direction_flip",
                       f"screen direction flips {prev.screen_direction} -> "
                       f"{nxt.screen_direction} between {prev.name!r} and "
                       f"{nxt.name!r} with no neutral shot between",
                       frame=nxt.start_frame)
        # Jump cut: same camera + same framing, adjacent.
        if prev.camera and prev.camera == nxt.camera \
                and prev.framing and prev.framing == nxt.framing \
                and set(prev.characters) == set(nxt.characters):
            report.add("warning", "possible_jump_cut",
                       f"{prev.name!r} -> {nxt.name!r}: same camera "
                       f"{prev.camera!r}, same framing {prev.framing!r}, "
                       "same characters; check for a jump cut",
                       frame=nxt.start_frame)
        # Character continuity.
        vanished = set(prev.characters) - set(nxt.characters)
        appeared = set(nxt.characters) - set(prev.characters)
        for character in sorted(vanished):
            report.add("info", "character_exits",
                       f"{character!r} is in {prev.name!r} but not "
                       f"{nxt.name!r}; confirm the exit is motivated",
                       frame=nxt.start_frame, character=character)
        for character in sorted(appeared):
            report.add("info", "character_enters",
                       f"{character!r} appears in {nxt.name!r} without "
                       f"being in {prev.name!r}; confirm the entrance",
                       frame=nxt.start_frame, character=character)
        # Prop state continuity (e.g. cup full -> empty with no action).
        for prop in sorted(set(prev.props) & set(nxt.props)):
            if prev.props[prop] != nxt.props[prop]:
                report.add("warning", "prop_state_change",
                           f"prop {prop!r} changes {prev.props[prop]!r} -> "
                           f"{nxt.props[prop]!r} between {prev.name!r} and "
                           f"{nxt.name!r}", frame=nxt.start_frame, prop=prop)
        for prop in sorted(set(prev.props) - set(nxt.props)):
            report.add("info", "prop_disappears",
                       f"prop {prop!r} ({prev.props[prop]!r}) is gone in "
                       f"{nxt.name!r}", frame=nxt.start_frame, prop=prop)
    report.metrics["shot_count"] = len(ordered)
    report.metrics["total_frames"] = (
        ordered[-1].end_frame - ordered[0].start_frame) if ordered else 0
    return report


# ----------------------------------------------------------------------
# Foot slide / contact
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class FootSample:
    frame: int
    foot: str  # "left" | "right" | any label
    x: float
    y: float  # height above floor plane (floor_y)
    z: float = 0.0
    contact: bool = False


def check_foot_slide(samples: Sequence[FootSample], fps: float = 24.0,
                     floor_y: float = 0.0,
                     max_slide_speed: float = 0.05,
                     penetration_tolerance: float = 0.01,
                     float_tolerance: float = 0.02) -> QCReport:
    """Slide = horizontal motion while the foot claims ground contact.

    ``max_slide_speed`` is in world units/second.  Consecutive sliding
    frames are grouped into one issue per run, with the worst speed.
    """
    if fps <= 0:
        raise QCError("fps must be > 0")
    report = QCReport()
    by_foot: dict[str, list[FootSample]] = {}
    for sample in samples:
        finite(sample.x, "foot x")
        finite(sample.y, "foot y")
        finite(sample.z, "foot z")
        by_foot.setdefault(sample.foot, []).append(sample)
    worst = 0.0
    for foot in sorted(by_foot):
        track = sorted(by_foot[foot], key=lambda s: s.frame)
        run: list[tuple[int, float]] = []  # (frame, speed)

        def flush() -> None:
            if run:
                peak = max(speed for _, speed in run)
                report.add(
                    "warning", "foot_slide",
                    f"{foot} foot slides during contact on frames "
                    f"{run[0][0]}-{run[-1][0]} (peak {peak:.3f} u/s > "
                    f"{max_slide_speed} u/s)",
                    frame=run[0][0], foot=foot,
                    start_frame=run[0][0], end_frame=run[-1][0],
                    peak_speed=peak)
                run.clear()

        for prev, cur in zip(track, track[1:]):
            dt_frames = cur.frame - prev.frame
            if dt_frames <= 0:
                raise QCError(
                    f"duplicate/out-of-order foot sample for {foot!r} "
                    f"at frame {cur.frame}")
            if prev.contact and cur.contact:
                dist = math.hypot(cur.x - prev.x, cur.z - prev.z)
                speed = dist * fps / dt_frames
                worst = max(worst, speed)
                if speed > max_slide_speed:
                    if not run:
                        run.append((prev.frame, speed))
                    run.append((cur.frame, speed))
                    continue
            flush()
        flush()
        for sample in track:
            height = sample.y - floor_y
            if height < -penetration_tolerance:
                report.add("error", "foot_penetration",
                           f"{foot} foot is {-height:.3f} below the floor "
                           f"at frame {sample.frame}",
                           frame=sample.frame, foot=foot, depth=-height)
            elif sample.contact and height > float_tolerance:
                report.add("warning", "foot_floating",
                           f"{foot} foot claims contact but floats "
                           f"{height:.3f} above the floor at frame "
                           f"{sample.frame}",
                           frame=sample.frame, foot=foot, height=height)
    report.metrics["foot_samples"] = len(samples)
    report.metrics["peak_contact_speed"] = worst
    return report


# ----------------------------------------------------------------------
# Clipping (AABB overlap + frame bounds)
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class Box:
    name: str
    frame: int
    minimum: tuple  # (x, y, z)
    maximum: tuple

    def __post_init__(self) -> None:
        if len(self.minimum) != 3 or len(self.maximum) != 3:
            raise QCError(f"box {self.name!r} needs 3D min/max")
        for k in range(3):
            finite(self.minimum[k], "box min")
            finite(self.maximum[k], "box max")
            if self.minimum[k] > self.maximum[k]:
                raise QCError(f"box {self.name!r} min exceeds max on axis {k}")

    def overlap_volume(self, other: "Box") -> float:
        volume = 1.0
        for k in range(3):
            overlap = min(self.maximum[k], other.maximum[k]) \
                - max(self.minimum[k], other.minimum[k])
            if overlap <= 0:
                return 0.0
            volume *= overlap
        return volume


def check_box_clipping(boxes: Sequence[Box],
                       ignore_pairs: Iterable[tuple] = (),
                       min_overlap_volume: float = 1e-6) -> QCReport:
    """Interpenetration between named AABBs sharing a frame."""
    ignored = {frozenset(pair) for pair in ignore_pairs}
    report = QCReport()
    by_frame: dict[int, list[Box]] = {}
    for box in boxes:
        by_frame.setdefault(box.frame, []).append(box)
    worst = 0.0
    for frame in sorted(by_frame):
        frame_boxes = sorted(by_frame[frame], key=lambda b: b.name)
        for i, a in enumerate(frame_boxes):
            for b in frame_boxes[i + 1:]:
                if frozenset((a.name, b.name)) in ignored:
                    continue
                volume = a.overlap_volume(b)
                if volume > min_overlap_volume:
                    worst = max(worst, volume)
                    report.add("warning", "box_clipping",
                               f"{a.name!r} interpenetrates {b.name!r} at "
                               f"frame {frame} (overlap volume "
                               f"{volume:.4f})",
                               frame=frame, a=a.name, b=b.name,
                               overlap_volume=volume)
    report.metrics["boxes_checked"] = len(boxes)
    report.metrics["worst_overlap_volume"] = worst
    return report


def check_frame_bounds(points: Sequence[Mapping[str, Any]],
                       margin: float = 0.0) -> QCReport:
    """Normalized screen points {name, frame, x, y} must stay in frame.

    x/y are 0..1 across the frame; ``margin`` shrinks the safe area.
    """
    report = QCReport()
    for point in points:
        x, y = finite(point["x"], "point x"), finite(point["y"], "point y")
        name = str(point.get("name", "point"))
        frame = point.get("frame")
        if not (margin <= x <= 1 - margin and margin <= y <= 1 - margin):
            report.add("warning", "out_of_frame",
                       f"{name!r} at ({x:.2f}, {y:.2f}) is outside the "
                       f"safe frame (margin {margin})",
                       frame=frame, x=x, y=y)
    report.metrics["points_checked"] = len(points)
    return report


# ----------------------------------------------------------------------
# Frame metrics via Pillow
# ----------------------------------------------------------------------

FrameInput = Union[str, Path, "Image.Image"]


@dataclass(frozen=True)
class FrameMetric:
    index: int
    width: int
    height: int
    mean_luminance: float  # 0..255
    black_fraction: float  # pixels <= 8
    white_fraction: float  # pixels >= 247
    sharpness: float       # mean gradient magnitude, 0..255 scale
    diff_from_previous: Optional[float]  # mean abs luminance diff

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "width": self.width,
                "height": self.height,
                "mean_luminance": self.mean_luminance,
                "black_fraction": self.black_fraction,
                "white_fraction": self.white_fraction,
                "sharpness": self.sharpness,
                "diff_from_previous": self.diff_from_previous}


def _load_frame(frame: FrameInput) -> "Image.Image":
    if isinstance(frame, Image.Image):
        return frame
    path = Path(frame)
    if not path.exists():
        raise QCError(f"frame file does not exist: {path}")
    with Image.open(path) as image:
        return image.copy()


def analyze_frames(frames: Sequence[FrameInput],
                   thumb_size: int = 160) -> list[FrameMetric]:
    """Per-frame luminance/black/white/sharpness/diff metrics.

    Analysis runs on a grayscale thumbnail (longest side
    ``thumb_size``) so full-res sequences stay cheap; metrics are
    comparative, which is what black/duplicate/flicker detection needs.
    """
    metrics: list[FrameMetric] = []
    previous: Optional[list[int]] = None
    previous_size: Optional[tuple] = None
    for index, frame in enumerate(frames):
        image = _load_frame(frame)
        width, height = image.size
        gray = image.convert("L")
        if max(gray.size) > thumb_size:
            gray.thumbnail((thumb_size, thumb_size))
        pixels = list(gray.getdata())
        count = len(pixels)
        mean = sum(pixels) / count
        black = sum(1 for p in pixels if p <= 8) / count
        white = sum(1 for p in pixels if p >= 247) / count
        w, h = gray.size
        gradient = 0.0
        gradient_count = 0
        for row in range(h):
            base = row * w
            for col in range(w - 1):
                gradient += abs(pixels[base + col + 1] - pixels[base + col])
                gradient_count += 1
        sharpness = gradient / gradient_count if gradient_count else 0.0
        diff = None
        if previous is not None and previous_size == gray.size:
            diff = sum(abs(a - b) for a, b in zip(pixels, previous)) / count
        metrics.append(FrameMetric(index, width, height, mean, black,
                                   white, sharpness, diff))
        previous, previous_size = pixels, gray.size
    return metrics


def check_frames(frames: Sequence[FrameInput],
                 black_mean_threshold: float = 4.0,
                 black_fraction_threshold: float = 0.98,
                 blown_fraction_threshold: float = 0.98,
                 duplicate_diff_threshold: float = 0.05,
                 flicker_jump: float = 18.0,
                 expected_size: Optional[tuple] = None,
                 ) -> tuple[QCReport, list[FrameMetric]]:
    """Black/blown/duplicate/flicker/resolution checks over frames."""
    report = QCReport()
    metrics = analyze_frames(frames)
    sizes = {(m.width, m.height) for m in metrics}
    if len(sizes) > 1:
        report.add("error", "frame_size_varies",
                   f"frame sizes vary across the sequence: {sorted(sizes)}")
    if expected_size is not None:
        for m in metrics:
            if (m.width, m.height) != tuple(expected_size):
                report.add("error", "frame_size_mismatch",
                           f"frame {m.index} is {m.width}x{m.height}, "
                           f"expected {expected_size[0]}x{expected_size[1]}",
                           frame=m.index)
    for m in metrics:
        if m.mean_luminance <= black_mean_threshold \
                or m.black_fraction >= black_fraction_threshold:
            report.add("error", "black_frame",
                       f"frame {m.index} is black (mean luminance "
                       f"{m.mean_luminance:.1f}, {m.black_fraction:.0%} "
                       "near-black pixels)", frame=m.index,
                       mean_luminance=m.mean_luminance)
        elif m.white_fraction >= blown_fraction_threshold:
            report.add("warning", "blown_frame",
                       f"frame {m.index} is blown out "
                       f"({m.white_fraction:.0%} near-white pixels)",
                       frame=m.index)
        if m.diff_from_previous is not None \
                and m.diff_from_previous <= duplicate_diff_threshold \
                and m.mean_luminance > black_mean_threshold:
            report.add("warning", "duplicate_frame",
                       f"frame {m.index} duplicates frame {m.index - 1} "
                       f"(mean diff {m.diff_from_previous:.3f}); frozen "
                       "or held frame?", frame=m.index,
                       diff=m.diff_from_previous)
    # Flicker: luminance jumps one way then back on the next frame.
    for a, b, c in zip(metrics, metrics[1:], metrics[2:]):
        jump1 = b.mean_luminance - a.mean_luminance
        jump2 = c.mean_luminance - b.mean_luminance
        if abs(jump1) >= flicker_jump and abs(jump2) >= flicker_jump \
                and (jump1 > 0) != (jump2 > 0):
            report.add("warning", "flicker",
                       f"luminance flickers at frame {b.index}: "
                       f"{a.mean_luminance:.0f} -> {b.mean_luminance:.0f} "
                       f"-> {c.mean_luminance:.0f}", frame=b.index,
                       jump=jump1)
    if metrics:
        report.metrics["frame_count"] = len(metrics)
        report.metrics["mean_luminance"] = statistics.fmean(
            m.mean_luminance for m in metrics)
        report.metrics["mean_sharpness"] = statistics.fmean(
            m.sharpness for m in metrics)
    return report, metrics


# ----------------------------------------------------------------------
# Audio
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class AudioMetrics:
    sample_count: int
    peak: float            # 0..1+ (1.0 = full scale)
    peak_dbfs: float
    rms: float
    rms_dbfs: float
    clipped_fraction: float
    silence_fraction: float
    dc_offset: float

    def to_dict(self) -> dict[str, Any]:
        return {"sample_count": self.sample_count, "peak": self.peak,
                "peak_dbfs": self.peak_dbfs, "rms": self.rms,
                "rms_dbfs": self.rms_dbfs,
                "clipped_fraction": self.clipped_fraction,
                "silence_fraction": self.silence_fraction,
                "dc_offset": self.dc_offset}


def analyze_audio(samples: Sequence[float],
                  clip_threshold: float = 0.999,
                  silence_threshold: float = 0.001) -> AudioMetrics:
    if not samples:
        raise QCError("audio has no samples")
    values = [finite(s, "audio sample") for s in samples]
    peak = max(abs(v) for v in values)
    rms = math.sqrt(sum(v * v for v in values) / len(values))
    clipped = sum(1 for v in values if abs(v) >= clip_threshold) / len(values)
    silence = sum(1 for v in values if abs(v) <= silence_threshold) / len(values)
    return AudioMetrics(
        sample_count=len(values), peak=peak,
        peak_dbfs=20 * math.log10(peak) if peak > 0 else -math.inf,
        rms=rms, rms_dbfs=20 * math.log10(rms) if rms > 0 else -math.inf,
        clipped_fraction=clipped, silence_fraction=silence,
        dc_offset=sum(values) / len(values))


def read_wav_samples(path: Union[str, Path]) -> tuple[list[float], int, int]:
    """Read a PCM WAV to normalized float samples (mono mixdown).

    Returns (samples, sample_rate, channels).  Supports 8/16/24/32-bit
    integer PCM via the stdlib ``wave`` module.
    """
    path = Path(path)
    if not path.exists():
        raise QCError(f"audio file does not exist: {path}")
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    if width == 1:
        ints = [b - 128 for b in raw]
        scale = 128.0
    elif width == 2:
        ints = list(struct.unpack(f"<{len(raw) // 2}h", raw))
        scale = 32768.0
    elif width == 3:
        ints = [int.from_bytes(raw[i:i + 3], "little", signed=True)
                for i in range(0, len(raw) - 2, 3)]
        scale = 8388608.0
    elif width == 4:
        ints = list(struct.unpack(f"<{len(raw) // 4}i", raw))
        scale = 2147483648.0
    else:
        raise QCError(f"unsupported WAV sample width {width} bytes")
    if channels > 1:
        mono = []
        for i in range(0, len(ints) - channels + 1, channels):
            mono.append(sum(ints[i:i + channels]) / channels / scale)
        return mono, rate, channels
    return [v / scale for v in ints], rate, channels


def check_audio(samples: Optional[Sequence[float]] = None,
                wav_path: Optional[Union[str, Path]] = None,
                max_clipped_fraction: float = 0.001,
                peak_ceiling_dbfs: float = -0.3,
                max_silence_fraction: float = 0.95,
                max_dc_offset: float = 0.01,
                ) -> tuple[QCReport, AudioMetrics]:
    if (samples is None) == (wav_path is None):
        raise QCError("pass exactly one of samples= or wav_path=")
    rate = None
    if wav_path is not None:
        samples, rate, _channels = read_wav_samples(wav_path)
    assert samples is not None
    metrics = analyze_audio(samples)
    report = QCReport()
    if metrics.clipped_fraction > max_clipped_fraction:
        report.add("error", "audio_clipping",
                   f"{metrics.clipped_fraction:.2%} of samples are at "
                   "full scale (clipping)", clipped_fraction=metrics.clipped_fraction)
    elif metrics.peak_dbfs > peak_ceiling_dbfs:
        report.add("warning", "audio_hot",
                   f"peak {metrics.peak_dbfs:.1f} dBFS is above the "
                   f"{peak_ceiling_dbfs} dBFS ceiling; true-peak "
                   "overshoot is likely on encode",
                   peak_dbfs=metrics.peak_dbfs)
    if metrics.silence_fraction > max_silence_fraction:
        report.add("warning", "audio_mostly_silent",
                   f"{metrics.silence_fraction:.0%} of the audio is "
                   "near-silent; wrong track or muted export?",
                   silence_fraction=metrics.silence_fraction)
    if abs(metrics.dc_offset) > max_dc_offset:
        report.add("warning", "audio_dc_offset",
                   f"DC offset {metrics.dc_offset:.4f} exceeds "
                   f"{max_dc_offset}", dc_offset=metrics.dc_offset)
    report.metrics["audio"] = metrics.to_dict()
    if rate is not None:
        report.metrics["audio"]["sample_rate"] = rate
        report.metrics["audio"]["duration_seconds"] = \
            metrics.sample_count / rate
    return report, metrics


# ----------------------------------------------------------------------
# Export mismatch
# ----------------------------------------------------------------------

def check_export(expected: Mapping[str, Any], actual: Mapping[str, Any],
                 fps_tolerance: float = 0.01,
                 duration_tolerance_frames: int = 1) -> QCReport:
    """Compare an intended export spec against the produced file's.

    Recognized keys: width, height, fps, duration_frames (or
    duration_seconds), codec, has_audio, audio_sample_rate.  Unknown
    expected keys are compared for exact equality; missing actual keys
    are errors (the probe did not report them).
    """
    report = QCReport()
    for key in sorted(expected):
        want = expected[key]
        if key not in actual:
            report.add("error", "export_missing_field",
                       f"export does not report {key!r} (expected {want!r})",
                       field=key)
            continue
        got = actual[key]
        if key == "fps":
            if abs(float(got) - float(want)) > fps_tolerance:
                report.add("error", "export_fps_mismatch",
                           f"fps is {got}, expected {want}",
                           expected=want, actual=got)
        elif key == "duration_frames":
            if abs(int(got) - int(want)) > duration_tolerance_frames:
                report.add("error", "export_duration_mismatch",
                           f"duration is {got} frames, expected {want} "
                           f"(tolerance {duration_tolerance_frames})",
                           expected=want, actual=got)
        elif key == "duration_seconds":
            fps = float(expected.get("fps", actual.get("fps", 24.0)))
            if abs(float(got) - float(want)) * fps > duration_tolerance_frames:
                report.add("error", "export_duration_mismatch",
                           f"duration is {got}s, expected {want}s",
                           expected=want, actual=got)
        elif got != want:
            report.add("error", f"export_{key}_mismatch",
                       f"{key} is {got!r}, expected {want!r}",
                       expected=want, actual=got)
    report.metrics["export_checked_fields"] = sorted(expected)
    return report


# ----------------------------------------------------------------------
# Contact sheet
# ----------------------------------------------------------------------

def make_contact_sheet(frames: Sequence[FrameInput], columns: int = 4,
                       thumb_width: int = 320, thumb_height: int = 180,
                       labels: Optional[Sequence[str]] = None,
                       background: tuple = (24, 24, 28),
                       label_height: int = 18) -> "Image.Image":
    """Grid of thumbnails (letterboxed), optional label strip per cell."""
    if not frames:
        raise QCError("contact sheet needs at least one frame")
    if columns <= 0 or thumb_width <= 0 or thumb_height <= 0:
        raise QCError("columns/thumb size must be > 0")
    if labels is not None and len(labels) != len(frames):
        raise QCError("labels must match the frame count")
    rows = math.ceil(len(frames) / columns)
    cell_height = thumb_height + (label_height if labels else 0)
    sheet = Image.new("RGB", (columns * thumb_width, rows * cell_height),
                      background)
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(frames):
        image = _load_frame(frame).convert("RGB")
        image.thumbnail((thumb_width, thumb_height))
        col, row = index % columns, index // columns
        x = col * thumb_width + (thumb_width - image.width) // 2
        y = row * cell_height + (thumb_height - image.height) // 2
        sheet.paste(image, (x, y))
        if labels:
            draw.text((col * thumb_width + 4,
                       row * cell_height + thumb_height + 3),
                      str(labels[index]), fill=(235, 235, 235))
    return sheet


def save_contact_sheet(frames: Sequence[FrameInput],
                       path: Union[str, Path], **kwargs: Any) -> Path:
    sheet = make_contact_sheet(frames, **kwargs)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(target)
    return target


# ----------------------------------------------------------------------
# Optional AI QC provider (privacy-first, no upload by default)
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class PrivacyPolicy:
    """What an AI QC provider is allowed to do with project material.

    Defaults are the safe ones: nothing leaves the machine.  Even with
    ``allow_upload=True`` this module performs no network I/O itself;
    the flag merely permits calling a provider that declares it needs
    an upload, and that provider owns its transport and disclosure.
    """
    allow_upload: bool = False
    allow_frame_pixels: bool = False  # providers get metrics, not pixels
    max_frames: int = 0


@runtime_checkable
class AIQCProvider(Protocol):
    name: str
    requires_upload: bool

    def analyze(self, context: Mapping[str, Any]) -> list[QCIssue]:
        """Return findings from a metrics/context mapping (no pixels
        unless the policy explicitly allowed them)."""
        ...


class LocalHeuristicProvider:
    """Deterministic local 'AI-style' reviewer over QC metrics.

    No model, no network: rules over the same metrics the checks
    produce, phrased as director notes.  This is the default provider
    and the reference for the interface.
    """

    name = "local-heuristic"
    requires_upload = False

    def analyze(self, context: Mapping[str, Any]) -> list[QCIssue]:
        issues: list[QCIssue] = []
        frames = context.get("frame_metrics", [])
        if frames:
            sharpness = [f["sharpness"] for f in frames]
            median = statistics.median(sharpness)
            for metric in frames:
                if median > 0 and metric["sharpness"] < 0.35 * median:
                    issues.append(QCIssue(
                        "warning", "ai_soft_frame",
                        f"frame {metric['index']} is much softer than the "
                        f"sequence median (sharpness "
                        f"{metric['sharpness']:.1f} vs {median:.1f}); "
                        "focus pull, motion blur, or a bad render?",
                        frame=metric["index"]))
            luminance = [f["mean_luminance"] for f in frames]
            if len(luminance) >= 2:
                drift = luminance[-1] - luminance[0]
                if abs(drift) > 60:
                    issues.append(QCIssue(
                        "info", "ai_exposure_drift",
                        f"mean luminance drifts {drift:+.0f} across the "
                        "sequence; confirm the exposure change is "
                        "motivated", frame=frames[-1]["index"]))
        audio = context.get("audio")
        if audio and audio.get("rms_dbfs", -99) < -35:
            issues.append(QCIssue(
                "warning", "ai_audio_quiet",
                f"audio RMS is {audio['rms_dbfs']:.1f} dBFS; likely too "
                "quiet for platform loudness targets"))
        shots = context.get("shots", [])
        if len(shots) >= 3:
            durations = [s["duration_seconds"] for s in shots]
            if statistics.pstdev(durations) < 0.05:
                issues.append(QCIssue(
                    "info", "ai_metronomic_cutting",
                    "every shot is nearly the same length; consider "
                    "varying the cutting rhythm"))
        return issues


def run_ai_qc(provider: AIQCProvider, context: Mapping[str, Any],
              policy: Optional[PrivacyPolicy] = None) -> QCReport:
    """Run a provider under a privacy policy; refuse unsafe requests.

    The context handed to the provider is scrubbed: frame pixels are
    stripped unless the policy allows them, and upload-requiring
    providers are refused (as a report issue, not an exception, so a
    QC run still completes) unless ``allow_upload`` is set.
    """
    policy = policy or PrivacyPolicy()
    report = QCReport()
    if getattr(provider, "requires_upload", False) and not policy.allow_upload:
        report.add("warning", "ai_provider_blocked_privacy",
                   f"provider {provider.name!r} requires uploading "
                   "project material; blocked by privacy policy "
                   "(allow_upload=False). Nothing was sent.")
        return report
    scrubbed = dict(context)
    if not policy.allow_frame_pixels:
        scrubbed.pop("frames", None)
        scrubbed.pop("frame_pixels", None)
    elif policy.max_frames >= 0 and "frames" in scrubbed:
        scrubbed["frames"] = list(scrubbed["frames"])[:policy.max_frames]
    for issue in provider.analyze(scrubbed):
        if not isinstance(issue, QCIssue):
            raise QCError(
                f"provider {provider.name!r} returned a non-QCIssue: "
                f"{issue!r}")
        report.issues.append(issue)
    report.metrics["ai_provider"] = provider.name
    report.metrics["ai_upload_allowed"] = policy.allow_upload
    return report


# ----------------------------------------------------------------------
# Aggregate
# ----------------------------------------------------------------------

def run_director_qc(shots: Optional[Sequence[Shot]] = None,
                    foot_samples: Optional[Sequence[FootSample]] = None,
                    boxes: Optional[Sequence[Box]] = None,
                    frames: Optional[Sequence[FrameInput]] = None,
                    audio_samples: Optional[Sequence[float]] = None,
                    wav_path: Optional[Union[str, Path]] = None,
                    expected_export: Optional[Mapping[str, Any]] = None,
                    actual_export: Optional[Mapping[str, Any]] = None,
                    ai_provider: Optional[AIQCProvider] = None,
                    privacy: Optional[PrivacyPolicy] = None,
                    fps: float = 24.0) -> QCReport:
    """Run every supplied check and merge into one report."""
    report = QCReport()
    frame_metrics: list[FrameMetric] = []
    if shots:
        report.extend(check_shot_continuity(shots))
    if foot_samples:
        report.extend(check_foot_slide(foot_samples, fps=fps))
    if boxes:
        report.extend(check_box_clipping(boxes))
    if frames:
        frame_report, frame_metrics = check_frames(frames)
        report.extend(frame_report)
    audio_metrics = None
    if audio_samples is not None or wav_path is not None:
        audio_report, audio_metrics = check_audio(
            samples=audio_samples, wav_path=wav_path)
        report.extend(audio_report)
    if expected_export is not None and actual_export is not None:
        report.extend(check_export(expected_export, actual_export))
    if ai_provider is not None:
        context: dict[str, Any] = {
            "frame_metrics": [m.to_dict() for m in frame_metrics],
            "shots": [{"name": s.name,
                       "duration_seconds": s.duration_seconds}
                      for s in (shots or [])],
        }
        if audio_metrics is not None:
            context["audio"] = audio_metrics.to_dict()
        report.extend(run_ai_qc(ai_provider, context, privacy))
    return report


__all__ = [
    "SEVERITIES", "QCError", "QCIssue", "QCReport", "Shot",
    "check_shot_continuity", "FootSample", "check_foot_slide",
    "Box", "check_box_clipping", "check_frame_bounds",
    "FrameMetric", "analyze_frames", "check_frames",
    "AudioMetrics", "analyze_audio", "read_wav_samples", "check_audio",
    "check_export", "make_contact_sheet", "save_contact_sheet",
    "PrivacyPolicy", "AIQCProvider", "LocalHeuristicProvider",
    "run_ai_qc", "run_director_qc",
]
