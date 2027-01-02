"""Sample-based audio workspace for XSX Studio.

The project audio model (``xsx.specs.AudioSpec``) is authored in
seconds for the ``.xsx.json`` manifest.  Editing, however, is a
sample-domain job: trims land on samples, fades have sample
lengths, automation points sit on samples and a mixdown either
clips on a sample or it does not.  This module is that editing
layer:

- tracks of clips with sample-exact placement, source in/out
  trim, per-clip and per-track gain/pan, fades (linear or
  equal-power) and gain/pan automation lanes;
- waveform peaks for a file, a sample range, or a trimmed clip;
- a real sample-based stereo mixdown to WAV (mono panned with a
  constant-power law, stereo balanced, automation and fades
  evaluated per sample, optional limiter gain to a ceiling --
  reported, never hidden);
- a loudness report: RMS, sample peak, an oversampled
  true-peak *approximation* (Catmull-Rom interpolation; this is
  not a BS.1770 meter and no LUFS figure is claimed), clipping
  count/runs and the gain needed to hit a ceiling;
- audio/video sync helpers: frame <-> sample conversion, clip
  alignment to a frame boundary, sync points and a sync report.

Honest limits: PCM WAV sources only (other containers are decoded
by ffmpeg in the export path), all sources must already share the
workspace sample rate (no resampling is faked), and nothing here
is ear-verified.
"""
from __future__ import annotations

import bisect
import math
import struct
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from .audio_analysis import SILENCE_DBFS, peaks_from_samples, read_wav_samples
from .errors import (ValidationError, choice, finite, non_negative,
                     positive, require_name)
from .specs import AudioClipSpec, AudioSpec, AudioTrackSpec

AUTOMATION_PARAMETERS = ("gain_db", "pan")
AUTOMATION_CURVES = ("linear", "hold", "smooth")
FADE_CURVES = ("linear", "equal_power")
TRACK_KINDS = ("music", "dialogue", "effects", "ambience")


def _sample(value: Any, field_name: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(
            f"{field_name} must be an int sample position, got {value!r}")
    if value < minimum:
        raise ValidationError(
            f"{field_name} must be >= {minimum}, got {value}")
    return value


def _gain_db(value: Any, field_name: str) -> float:
    out = finite(value, field_name)
    if not -60.0 <= out <= 24.0:
        raise ValidationError(f"{field_name} must be in -60..24 dB, got {out}")
    return out


def _pan(value: Any, field_name: str = "pan") -> float:
    out = finite(value, field_name)
    if not -1.0 <= out <= 1.0:
        raise ValidationError(f"{field_name} must be in -1..1, got {out}")
    return out


def _dbfs(linear: float) -> float:
    if linear <= 0.0:
        return SILENCE_DBFS
    return max(SILENCE_DBFS, 20.0 * math.log10(linear))


def seconds_to_sample(seconds: float, sample_rate: int) -> int:
    """Round seconds to the nearest sample (half rounds up)."""
    rate = _sample(sample_rate, "sample_rate", 1)
    seconds = non_negative(seconds, "seconds")
    return int(math.floor(seconds * rate + 0.5))


def sample_to_seconds(sample: int, sample_rate: int) -> float:
    return _sample(sample, "sample") / _sample(sample_rate, "sample_rate", 1)


def frame_to_sample(frame: int, fps: float, sample_rate: int) -> int:
    """Timeline sample where 1-based ``frame`` starts (frame 1 = t 0,
    matching Project.sample_frame)."""
    frame = _sample(frame, "frame", 1)
    return seconds_to_sample((frame - 1) / positive(fps, "fps"), sample_rate)


def sample_to_frame(sample: int, fps: float,
                    sample_rate: int) -> dict[str, Any]:
    """Which 1-based frame a sample falls in, and how far into that
    frame it sits (samples / seconds / milliseconds)."""
    sample = _sample(sample, "sample")
    fps = positive(fps, "fps")
    rate = _sample(sample_rate, "sample_rate", 1)
    frame = int(sample * fps / rate) + 1
    offset = sample - frame_to_sample(frame, fps, rate)
    # Rounding in frame_to_sample can put the boundary one sample
    # either side; keep the reported offset inside the frame.
    if offset < 0:
        frame -= 1
        offset = sample - frame_to_sample(frame, fps, rate)
    return {"frame": frame, "offset_samples": offset,
            "offset_seconds": offset / rate,
            "offset_ms": offset * 1000.0 / rate}


# ------------------------------------------------------------- automation
@dataclass
class AutomationPoint:
    """One automation breakpoint.  ``curve`` shapes the segment
    from this point to the next one."""

    sample: int
    value: float
    curve: str = "linear"

    def __post_init__(self) -> None:
        self.sample = _sample(self.sample, "automation sample")
        self.value = finite(self.value, "automation value")
        self.curve = choice(self.curve, "automation curve", AUTOMATION_CURVES)

    def to_dict(self) -> dict[str, Any]:
        return {"sample": self.sample, "value": self.value,
                "curve": self.curve}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AutomationPoint":
        if not isinstance(data, dict) or "sample" not in data:
            raise ValidationError("automation point must be an object "
                                  "with a sample")
        return cls(sample=data["sample"], value=data.get("value", 0.0),
                   curve=data.get("curve", "linear"))


@dataclass
class AutomationLane:
    """Breakpoints for one parameter (``gain_db`` or ``pan``).

    Clip lanes are addressed in clip-local samples; track and
    master lanes in timeline samples.  Before the first point and
    after the last, the nearest point's value holds.  An empty
    lane yields the caller's default (the static gain/pan)."""

    parameter: str
    points: list[AutomationPoint] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.parameter = choice(self.parameter, "automation parameter",
                                AUTOMATION_PARAMETERS)
        validate = _gain_db if self.parameter == "gain_db" else _pan
        for point in self.points:
            point.value = validate(point.value, f"{self.parameter} automation")
        self.points = sorted(self.points, key=lambda p: p.sample)
        samples = [p.sample for p in self.points]
        if len(set(samples)) != len(samples):
            raise ValidationError(
                f"duplicate automation samples on {self.parameter} lane")

    def add_point(self, sample: int, value: float,
                  curve: str = "linear") -> AutomationPoint:
        """Add a breakpoint, replacing any point on the same sample
        (the usual editor behaviour when re-drawing a lane)."""
        point = AutomationPoint(sample=sample, value=value, curve=curve)
        validate = _gain_db if self.parameter == "gain_db" else _pan
        point.value = validate(point.value, f"{self.parameter} automation")
        self.points = [p for p in self.points if p.sample != point.sample]
        self.points.append(point)
        self.points.sort(key=lambda p: p.sample)
        return point

    def remove_point(self, sample: int) -> AutomationPoint:
        for point in self.points:
            if point.sample == sample:
                self.points.remove(point)
                return point
        raise ValidationError(
            f"no {self.parameter} automation point at sample {sample}")

    def value_at(self, sample: int, default: float) -> float:
        sample = _sample(sample, "sample")
        if not self.points:
            return finite(default, "automation default")
        if sample <= self.points[0].sample:
            return self.points[0].value
        if sample >= self.points[-1].sample:
            return self.points[-1].value
        index = bisect.bisect_right(
            self.points, sample, key=lambda p: p.sample) - 1
        left, right = self.points[index], self.points[index + 1]
        if left.curve == "hold":
            return left.value
        fraction = (sample - left.sample) / (right.sample - left.sample)
        if left.curve == "smooth":
            fraction = fraction * fraction * (3.0 - 2.0 * fraction)
        return left.value + (right.value - left.value) * fraction

    def split_at(self, sample: int) -> tuple["AutomationLane",
                                             "AutomationLane"]:
        """Two lanes split at ``sample`` (clip-local), each carrying
        an interpolated breakpoint at the cut so the value is
        continuous across the split."""
        sample = _sample(sample, "split sample")
        if not self.points:
            return (AutomationLane(self.parameter),
                    AutomationLane(self.parameter))
        cut_value = self.value_at(sample, self.points[0].value)
        left = [AutomationPoint(p.sample, p.value, p.curve)
                for p in self.points if p.sample < sample]
        left.append(AutomationPoint(sample, cut_value))
        right = [AutomationPoint(0, cut_value)]
        right.extend(AutomationPoint(p.sample - sample, p.value, p.curve)
                     for p in self.points if p.sample > sample)
        return (AutomationLane(self.parameter, left),
                AutomationLane(self.parameter, right))

    def to_dict(self) -> dict[str, Any]:
        return {"parameter": self.parameter,
                "points": [p.to_dict() for p in self.points]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AutomationLane":
        if not isinstance(data, dict) or "parameter" not in data:
            raise ValidationError("automation lane must be an object "
                                  "with a parameter")
        return cls(parameter=data["parameter"],
                   points=[AutomationPoint.from_dict(p)
                           for p in data.get("points", [])])


def _lanes_from(data: Any) -> list[AutomationLane]:
    lanes = [AutomationLane.from_dict(entry) for entry in (data or [])]
    params = [lane.parameter for lane in lanes]
    if len(set(params)) != len(params):
        raise ValidationError("duplicate automation lanes for a parameter")
    return lanes


def _lane_value(lanes: Sequence[AutomationLane], parameter: str,
                sample: int, default: float) -> float:
    for lane in lanes:
        if lane.parameter == parameter:
            return lane.value_at(sample, default)
    return default


def _get_or_add_lane(lanes: list[AutomationLane],
                     parameter: str) -> AutomationLane:
    for lane in lanes:
        if lane.parameter == parameter:
            return lane
    lane = AutomationLane(parameter)
    lanes.append(lane)
    return lane


# ------------------------------------------------------------------- clip
@dataclass
class WorkspaceClip:
    """A clip placed on the timeline in samples.

    ``source`` is a source id resolved through the mapping handed
    to the mixdown (or a WAV path directly).  ``source_in_sample``
    / ``source_out_sample`` trim the source (out is exclusive;
    None plays to the end of the source, or loops the trimmed
    region when ``loop`` is set).  Automation lanes are clip-local.
    """

    id: str
    source: str
    start_sample: int = 0
    source_in_sample: int = 0
    source_out_sample: Optional[int] = None
    gain_db: float = 0.0
    pan: float = 0.0
    fade_in_samples: int = 0
    fade_out_samples: int = 0
    fade_curve: str = "linear"
    muted: bool = False
    loop: bool = False
    automation: list[AutomationLane] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "clip id")
        self.source = require_name(self.source, "clip source")
        self.start_sample = _sample(self.start_sample, "clip start_sample")
        self.source_in_sample = _sample(self.source_in_sample,
                                        "clip source_in_sample")
        if self.source_out_sample is not None:
            self.source_out_sample = _sample(self.source_out_sample,
                                             "clip source_out_sample")
            if self.source_out_sample <= self.source_in_sample:
                raise ValidationError(
                    f"clip {self.id!r} source_out_sample "
                    f"({self.source_out_sample}) must be after "
                    f"source_in_sample ({self.source_in_sample})")
        self.gain_db = _gain_db(self.gain_db, "clip gain_db")
        self.pan = _pan(self.pan, "clip pan")
        self.fade_in_samples = _sample(self.fade_in_samples,
                                       "clip fade_in_samples")
        self.fade_out_samples = _sample(self.fade_out_samples,
                                        "clip fade_out_samples")
        self.fade_curve = choice(self.fade_curve, "fade curve", FADE_CURVES)
        duration = self.duration_samples
        if duration is not None and not self.loop and \
                self.fade_in_samples + self.fade_out_samples > duration:
            raise ValidationError(
                f"clip {self.id!r} fades ({self.fade_in_samples}+"
                f"{self.fade_out_samples}) exceed its duration "
                f"{duration} samples")
        params = [lane.parameter for lane in self.automation]
        if len(set(params)) != len(params):
            raise ValidationError(
                f"clip {self.id!r} has duplicate automation lanes")

    @property
    def duration_samples(self) -> Optional[int]:
        """Trimmed source length, or None when open-ended.  A
        looping clip's timeline length is decided by the workspace
        duration, so this stays the loop-region length."""
        if self.source_out_sample is None:
            return None
        return self.source_out_sample - self.source_in_sample

    @property
    def end_sample(self) -> Optional[int]:
        duration = self.duration_samples
        if duration is None or self.loop:
            return None
        return self.start_sample + duration

    def trim(self, *, source_in_sample: Optional[int] = None,
             source_out_sample: Optional[int] = None,
             start_sample: Optional[int] = None,
             keep_content_position: bool = False) -> "WorkspaceClip":
        """Trim source in/out (and optionally move the start).
        With ``keep_content_position`` a head trim also moves the
        start by the same amount, so the surviving audio stays at
        the same timeline position.  Re-validates; on error the
        clip is left unchanged."""
        data = self.to_dict()
        if source_in_sample is not None:
            if keep_content_position and start_sample is None:
                data["start_sample"] = self.start_sample + (
                    _sample(source_in_sample, "source_in_sample")
                    - self.source_in_sample)
            data["source_in_sample"] = source_in_sample
        if source_out_sample is not None:
            data["source_out_sample"] = source_out_sample
        if start_sample is not None:
            data["start_sample"] = start_sample
        new = WorkspaceClip.from_dict(data)
        self.__dict__.update(new.__dict__)
        return self

    def fade_envelope(self, local_sample: int, duration: int) -> float:
        """Fade gain 0..1 at a clip-local sample of a clip rendered
        for ``duration`` samples.  Linear fades start/end at
        exactly 0 on the first/last sample; equal-power follows a
        quarter sine."""
        factor = 1.0
        if self.fade_in_samples and local_sample < self.fade_in_samples:
            x = local_sample / self.fade_in_samples
            factor = min(factor, math.sin(x * math.pi / 2.0)
                         if self.fade_curve == "equal_power" else x)
        if self.fade_out_samples:
            remaining = duration - 1 - local_sample
            if remaining < self.fade_out_samples:
                x = max(0.0, remaining / self.fade_out_samples)
                factor = min(factor, math.sin(x * math.pi / 2.0)
                             if self.fade_curve == "equal_power" else x)
        return factor

    def automation_value(self, parameter: str, local_sample: int,
                         default: float) -> float:
        return _lane_value(self.automation, parameter, local_sample, default)

    def add_automation_point(self, parameter: str, local_sample: int,
                             value: float,
                             curve: str = "linear") -> AutomationPoint:
        return _get_or_add_lane(self.automation, parameter).add_point(
            local_sample, value, curve)

    def validate_against_source(self, source_length: int) -> None:
        source_length = _sample(source_length, "source_length")
        if self.source_in_sample >= source_length:
            raise ValidationError(
                f"clip {self.id!r} source_in_sample "
                f"{self.source_in_sample} is beyond its source "
                f"({source_length} samples)")
        if self.source_out_sample is not None and \
                self.source_out_sample > source_length:
            raise ValidationError(
                f"clip {self.id!r} source_out_sample "
                f"{self.source_out_sample} exceeds its source "
                f"({source_length} samples)")

    @classmethod
    def from_seconds(cls, clip_id: str, source: str, sample_rate: int, *,
                     start: float = 0.0, source_in: float = 0.0,
                     source_out: Optional[float] = None,
                     duration: Optional[float] = None,
                     fade_in: float = 0.0, fade_out: float = 0.0,
                     **kwargs: Any) -> "WorkspaceClip":
        if source_out is not None and duration is not None:
            raise ValidationError("pass source_out or duration, not both")
        out_sample = None
        if source_out is not None:
            out_sample = seconds_to_sample(source_out, sample_rate)
        elif duration is not None:
            out_sample = (seconds_to_sample(source_in, sample_rate)
                          + seconds_to_sample(
                              positive(duration, "clip duration"),
                              sample_rate))
        return cls(id=clip_id, source=source,
                   start_sample=seconds_to_sample(start, sample_rate),
                   source_in_sample=seconds_to_sample(source_in, sample_rate),
                   source_out_sample=out_sample,
                   fade_in_samples=seconds_to_sample(fade_in, sample_rate),
                   fade_out_samples=seconds_to_sample(fade_out, sample_rate),
                   **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "source": self.source,
                "start_sample": self.start_sample,
                "source_in_sample": self.source_in_sample,
                "source_out_sample": self.source_out_sample,
                "gain_db": self.gain_db, "pan": self.pan,
                "fade_in_samples": self.fade_in_samples,
                "fade_out_samples": self.fade_out_samples,
                "fade_curve": self.fade_curve,
                "muted": bool(self.muted), "loop": bool(self.loop),
                "automation": [lane.to_dict() for lane in self.automation]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkspaceClip":
        if not isinstance(data, dict) or "id" not in data \
                or "source" not in data:
            raise ValidationError("workspace clip must be an object "
                                  "with id and source")
        return cls(id=data["id"], source=data["source"],
                   start_sample=data.get("start_sample", 0),
                   source_in_sample=data.get("source_in_sample", 0),
                   source_out_sample=data.get("source_out_sample"),
                   gain_db=data.get("gain_db", 0.0),
                   pan=data.get("pan", 0.0),
                   fade_in_samples=data.get("fade_in_samples", 0),
                   fade_out_samples=data.get("fade_out_samples", 0),
                   fade_curve=data.get("fade_curve", "linear"),
                   muted=bool(data.get("muted", False)),
                   loop=bool(data.get("loop", False)),
                   automation=_lanes_from(data.get("automation")))


@dataclass
class WorkspaceTrack:
    """A track: static gain/pan, mute/solo, timeline automation
    lanes and clips (kept sorted by start)."""

    id: str
    kind: str = "music"
    gain_db: float = 0.0
    pan: float = 0.0
    muted: bool = False
    solo: bool = False
    clips: list[WorkspaceClip] = field(default_factory=list)
    automation: list[AutomationLane] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "track id")
        self.kind = choice(self.kind, "track kind", TRACK_KINDS)
        self.gain_db = _gain_db(self.gain_db, "track gain_db")
        self.pan = _pan(self.pan, "track pan")
        ids = [c.id for c in self.clips]
        if len(set(ids)) != len(ids):
            raise ValidationError(f"duplicate clip ids on track {self.id!r}")
        self.clips.sort(key=lambda c: (c.start_sample, c.id))
        params = [lane.parameter for lane in self.automation]
        if len(set(params)) != len(params):
            raise ValidationError(
                f"track {self.id!r} has duplicate automation lanes")

    def clip(self, clip_id: str) -> WorkspaceClip:
        for clip in self.clips:
            if clip.id == clip_id:
                return clip
        raise ValidationError(f"unknown clip {clip_id!r} on track {self.id!r}")

    def add_automation_point(self, parameter: str, sample: int,
                             value: float,
                             curve: str = "linear") -> AutomationPoint:
        return _get_or_add_lane(self.automation, parameter).add_point(
            sample, value, curve)

    def automation_value(self, parameter: str, sample: int,
                         default: float) -> float:
        return _lane_value(self.automation, parameter, sample, default)

    def overlaps(self) -> list[tuple[str, str]]:
        """Pairs of clips on this track whose known timeline ranges
        overlap (open-ended/looping clips are skipped: their end
        is not known here)."""
        pairs = []
        known = [c for c in self.clips if c.end_sample is not None]
        for i, first in enumerate(known):
            for second in known[i + 1:]:
                if first.start_sample < second.end_sample and \
                        second.start_sample < first.end_sample:
                    pairs.append((first.id, second.id))
        return pairs

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "gain_db": self.gain_db,
                "pan": self.pan, "muted": bool(self.muted),
                "solo": bool(self.solo),
                "clips": [c.to_dict() for c in self.clips],
                "automation": [lane.to_dict() for lane in self.automation]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkspaceTrack":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("workspace track must be an object "
                                  "with an id")
        return cls(id=data["id"], kind=data.get("kind", "music"),
                   gain_db=data.get("gain_db", 0.0),
                   pan=data.get("pan", 0.0),
                   muted=bool(data.get("muted", False)),
                   solo=bool(data.get("solo", False)),
                   clips=[WorkspaceClip.from_dict(c)
                          for c in data.get("clips", [])],
                   automation=_lanes_from(data.get("automation")))


@dataclass
class SyncPoint:
    """A named audio/video sync anchor: this timeline sample should
    land on this 1-based video frame."""

    name: str
    sample: int
    frame: Optional[int] = None
    note: str = ""

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "sync point name")
        self.sample = _sample(self.sample, "sync point sample")
        if self.frame is not None:
            self.frame = _sample(self.frame, "sync point frame", 1)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "sample": self.sample,
                "frame": self.frame, "note": self.note}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SyncPoint":
        return cls(name=data["name"], sample=data["sample"],
                   frame=data.get("frame"), note=data.get("note", ""))


@dataclass
class AudioWorkspace:
    """The editing session: tracks, master gain/automation, an
    optional timeline length and frame rate, and sync points."""

    sample_rate: int = 48000
    tracks: list[WorkspaceTrack] = field(default_factory=list)
    master_gain_db: float = 0.0
    master_automation: list[AutomationLane] = field(default_factory=list)
    duration_samples: Optional[int] = None
    fps: Optional[float] = None
    sync_points: list[SyncPoint] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.sample_rate = _sample(self.sample_rate, "sample_rate", 1)
        self.master_gain_db = _gain_db(self.master_gain_db,
                                       "master_gain_db")
        if self.duration_samples is not None:
            self.duration_samples = _sample(self.duration_samples,
                                            "duration_samples", 1)
        if self.fps is not None:
            self.fps = positive(self.fps, "fps")
        track_ids = [t.id for t in self.tracks]
        if len(set(track_ids)) != len(track_ids):
            raise ValidationError("duplicate audio track ids")
        clip_ids = [c.id for t in self.tracks for c in t.clips]
        if len(set(clip_ids)) != len(clip_ids):
            raise ValidationError("duplicate audio clip ids")
        names = [s.name for s in self.sync_points]
        if len(set(names)) != len(names):
            raise ValidationError("duplicate sync point names")

    # ------------------------------------------------------------ lookup
    def track(self, track_id: str) -> WorkspaceTrack:
        for track in self.tracks:
            if track.id == track_id:
                return track
        raise ValidationError(f"unknown audio track {track_id!r}")

    def audible_tracks(self) -> list[WorkspaceTrack]:
        if any(t.solo for t in self.tracks):
            return [t for t in self.tracks if t.solo and not t.muted]
        return [t for t in self.tracks if not t.muted]

    def end_sample(self) -> Optional[int]:
        """Latest known audible clip end; None when an audible clip
        is open-ended or looping (its end needs a duration)."""
        ends = []
        for track in self.audible_tracks():
            for clip in track.clips:
                if clip.muted:
                    continue
                if clip.end_sample is None:
                    return None
                ends.append(clip.end_sample)
        return max(ends) if ends else 0

    # -------------------------------------------------------- operations
    def add_track(self, track: WorkspaceTrack) -> WorkspaceTrack:
        if any(t.id == track.id for t in self.tracks):
            raise ValidationError(f"audio track {track.id!r} already exists")
        self.tracks.append(track)
        self.__post_init__()
        return track

    def remove_track(self, track_id: str) -> WorkspaceTrack:
        track = self.track(track_id)
        self.tracks.remove(track)
        return track

    def add_clip(self, track_id: str,
                 clip: WorkspaceClip) -> WorkspaceClip:
        track = self.track(track_id)
        if any(c.id == clip.id for t in self.tracks for c in t.clips):
            raise ValidationError(f"audio clip {clip.id!r} already exists")
        track.clips.append(clip)
        track.clips.sort(key=lambda c: (c.start_sample, c.id))
        return clip

    def remove_clip(self, track_id: str, clip_id: str) -> WorkspaceClip:
        track = self.track(track_id)
        clip = track.clip(clip_id)
        track.clips.remove(clip)
        return clip

    def move_clip(self, track_id: str, clip_id: str,
                  start_sample: int) -> WorkspaceClip:
        clip = self.track(track_id).clip(clip_id)
        clip.start_sample = _sample(start_sample, "clip start_sample")
        self.track(track_id).clips.sort(
            key=lambda c: (c.start_sample, c.id))
        return clip

    def trim_clip(self, track_id: str, clip_id: str, **kwargs: Any) \
            -> WorkspaceClip:
        """Trim source in/out; see WorkspaceClip.trim."""
        clip = self.track(track_id).clip(clip_id)
        clip.trim(**kwargs)
        self.track(track_id).clips.sort(
            key=lambda c: (c.start_sample, c.id))
        return clip

    def update_clip(self, track_id: str, clip_id: str,
                    **changes: Any) -> WorkspaceClip:
        """Validated edit of clip fields (gain_db, pan, fades,
        muted, loop, ...).  Unknown fields are an error."""
        track = self.track(track_id)
        clip = track.clip(clip_id)
        data = clip.to_dict()
        unknown = set(changes) - set(data)
        if unknown:
            raise ValidationError(f"unknown clip fields {sorted(unknown)}")
        data.update(changes)
        new = WorkspaceClip.from_dict(data)
        track.clips[track.clips.index(clip)] = new
        track.clips.sort(key=lambda c: (c.start_sample, c.id))
        return new

    def update_track(self, track_id: str, **changes: Any) -> WorkspaceTrack:
        track = self.track(track_id)
        data = track.to_dict()
        unknown = set(changes) - set(data)
        if unknown:
            raise ValidationError(f"unknown track fields {sorted(unknown)}")
        data.update(changes)
        new = WorkspaceTrack.from_dict(data)
        self.tracks[self.tracks.index(track)] = new
        return new

    def split_clip(self, track_id: str, clip_id: str, at_sample: int,
                   new_clip_id: Optional[str] = None) \
            -> tuple[WorkspaceClip, WorkspaceClip]:
        """Split at a timeline sample strictly inside a clip with a
        known duration.  Left keeps the fade-in, right keeps the
        fade-out; automation lanes split with a breakpoint at the
        cut so values stay continuous."""
        track = self.track(track_id)
        clip = track.clip(clip_id)
        at_sample = _sample(at_sample, "split sample")
        if clip.duration_samples is None or clip.loop:
            raise ValidationError(
                f"clip {clip_id!r} has no fixed duration to split within")
        offset = at_sample - clip.start_sample
        if not 0 < offset < clip.duration_samples:
            raise ValidationError(
                f"split sample {at_sample} is outside clip {clip_id!r} "
                f"({clip.start_sample}..{clip.end_sample})")
        right_id = new_clip_id or f"{clip_id}_b"
        if any(c.id == right_id for t in self.tracks for c in t.clips):
            raise ValidationError(f"audio clip {right_id!r} already exists")
        left_lanes, right_lanes = [], []
        for lane in clip.automation:
            left, right = lane.split_at(offset)
            left_lanes.append(left)
            right_lanes.append(right)
        right = WorkspaceClip(
            id=right_id, source=clip.source, start_sample=at_sample,
            source_in_sample=clip.source_in_sample + offset,
            source_out_sample=clip.source_out_sample,
            gain_db=clip.gain_db, pan=clip.pan, fade_in_samples=0,
            fade_out_samples=clip.fade_out_samples,
            fade_curve=clip.fade_curve, muted=clip.muted, loop=False,
            automation=right_lanes)
        clip.source_out_sample = clip.source_in_sample + offset
        clip.fade_out_samples = 0
        clip.automation = left_lanes
        track.clips.append(right)
        track.clips.sort(key=lambda c: (c.start_sample, c.id))
        return clip, right

    def duplicate_clip(self, track_id: str, clip_id: str,
                       new_clip_id: str,
                       start_sample: int) -> WorkspaceClip:
        clip = self.track(track_id).clip(clip_id)
        data = clip.to_dict()
        data.update(id=new_clip_id, start_sample=start_sample)
        return self.add_clip(track_id, WorkspaceClip.from_dict(data))

    def add_master_automation_point(self, sample: int, value: float,
                                    curve: str = "linear") \
            -> AutomationPoint:
        return _get_or_add_lane(self.master_automation,
                                "gain_db").add_point(sample, value, curve)

    def master_gain_at(self, sample: int) -> float:
        return _lane_value(self.master_automation, "gain_db", sample,
                           self.master_gain_db)

    # ---------------------------------------------------------------- sync
    def _fps(self, fps: Optional[float]) -> float:
        rate = fps if fps is not None else self.fps
        if rate is None:
            raise ValidationError(
                "sync needs an fps (pass fps= or set workspace.fps)")
        return positive(rate, "fps")

    def align_clip_to_frame(self, track_id: str, clip_id: str, frame: int,
                            fps: Optional[float] = None) -> WorkspaceClip:
        """Move a clip so its start lands exactly on a frame."""
        return self.move_clip(
            track_id, clip_id,
            frame_to_sample(frame, self._fps(fps), self.sample_rate))

    def add_sync_point(self, name: str, sample: int,
                       frame: Optional[int] = None,
                       note: str = "") -> SyncPoint:
        point = SyncPoint(name=name, sample=sample, frame=frame, note=note)
        if any(s.name == point.name for s in self.sync_points):
            raise ValidationError(f"sync point {point.name!r} already exists")
        self.sync_points.append(point)
        return point

    def sync_report(self, fps: Optional[float] = None,
                    duration_frames: Optional[int] = None) -> dict[str, Any]:
        """Where every clip and sync point sits against the picture:
        start/end frames, offset from the frame boundary in ms,
        sync-point drift, clips running past the picture, and
        same-track overlaps.  ``in_sync`` is True only when every
        sync point is within half a frame of its target and no
        clip runs past a known picture duration."""
        fps = self._fps(fps)
        if duration_frames is not None:
            duration_frames = _sample(duration_frames, "duration_frames", 1)
        picture_end = (frame_to_sample(duration_frames + 1, fps,
                                       self.sample_rate)
                       if duration_frames else self.duration_samples)
        clips = []
        past_picture = []
        for track in self.tracks:
            for clip in track.clips:
                start = sample_to_frame(clip.start_sample, fps,
                                        self.sample_rate)
                entry = {"track": track.id, "clip": clip.id,
                         "start_sample": clip.start_sample,
                         "start_frame": start["frame"],
                         "start_offset_ms": start["offset_ms"],
                         "end_sample": clip.end_sample,
                         "end_frame": None, "muted": bool(clip.muted)}
                if clip.end_sample is not None:
                    # End is exclusive: report the last frame the
                    # clip is audible in.
                    entry["end_frame"] = sample_to_frame(
                        max(clip.start_sample, clip.end_sample - 1),
                        fps, self.sample_rate)["frame"]
                    if picture_end is not None and \
                            clip.end_sample > picture_end:
                        past_picture.append(clip.id)
                clips.append(entry)
        points = []
        half_frame_ms = 500.0 / fps
        for point in self.sync_points:
            entry = {"name": point.name, "sample": point.sample,
                     "frame": point.frame, "drift_samples": None,
                     "drift_ms": None, "within_half_frame": None}
            if point.frame is not None:
                expected = frame_to_sample(point.frame, fps,
                                           self.sample_rate)
                drift = point.sample - expected
                entry["drift_samples"] = drift
                entry["drift_ms"] = drift * 1000.0 / self.sample_rate
                entry["within_half_frame"] = \
                    abs(entry["drift_ms"]) <= half_frame_ms
            points.append(entry)
        overlaps = {t.id: [list(pair) for pair in t.overlaps()]
                    for t in self.tracks if t.overlaps()}
        in_sync = all(p["within_half_frame"] in (True, None)
                      for p in points) and not past_picture
        return {"sample_rate": self.sample_rate, "fps": fps,
                "duration_frames": duration_frames,
                "picture_end_sample": picture_end,
                "clips": clips, "sync_points": points,
                "clips_past_picture": past_picture,
                "track_overlaps": overlaps, "in_sync": in_sync}

    # ------------------------------------------------------- serialization
    def to_dict(self) -> dict[str, Any]:
        return {"sample_rate": self.sample_rate,
                "tracks": [t.to_dict() for t in self.tracks],
                "master_gain_db": self.master_gain_db,
                "master_automation": [lane.to_dict()
                                      for lane in self.master_automation],
                "duration_samples": self.duration_samples,
                "fps": self.fps,
                "sync_points": [s.to_dict() for s in self.sync_points]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AudioWorkspace":
        if not isinstance(data, dict):
            raise ValidationError("audio workspace must be an object")
        return cls(sample_rate=data.get("sample_rate", 48000),
                   tracks=[WorkspaceTrack.from_dict(t)
                           for t in data.get("tracks", [])],
                   master_gain_db=data.get("master_gain_db", 0.0),
                   master_automation=_lanes_from(
                       data.get("master_automation")),
                   duration_samples=data.get("duration_samples"),
                   fps=data.get("fps"),
                   sync_points=[SyncPoint.from_dict(s)
                                for s in data.get("sync_points", [])])

    # ---------------------------------------------------- project (.xsx) sync
    def to_audio_spec(self, asset_ids: Optional[Mapping[str, str]] = None,
                      strict: bool = False) -> AudioSpec:
        """Convert to the seconds-based project AudioSpec stored in
        ``.xsx.json``.  Track pan/gain and clip trim/fades/gain
        carry over; clip pan and automation have no field there --
        with ``strict=True`` their presence is an error instead of
        a silent loss.  A looping clip converts with no duration
        (the export caps it at the picture length), so its loop
        region length is not preserved.  ``asset_ids`` maps clip
        source -> asset id
        (default: the source string itself is the asset id)."""
        asset_ids = dict(asset_ids or {})
        tracks = []
        for track in self.tracks:
            if strict and track.automation:
                raise ValidationError(
                    f"track {track.id!r} automation cannot be stored "
                    "in AudioSpec (strict conversion)")
            clips = []
            for clip in track.clips:
                if strict and (clip.pan or clip.automation):
                    raise ValidationError(
                        f"clip {clip.id!r} pan/automation cannot be "
                        "stored in AudioSpec (strict conversion)")
                clips.append(AudioClipSpec(
                    id=clip.id,
                    asset_id=asset_ids.get(clip.source, clip.source),
                    start=clip.start_sample / self.sample_rate,
                    source_in=clip.source_in_sample / self.sample_rate,
                    duration=(clip.duration_samples / self.sample_rate
                              if clip.duration_samples is not None
                              and not clip.loop else None),
                    gain_db=clip.gain_db,
                    fade_in=clip.fade_in_samples / self.sample_rate,
                    fade_out=clip.fade_out_samples / self.sample_rate,
                    muted=clip.muted, loop=clip.loop))
            tracks.append(AudioTrackSpec(
                id=track.id, kind=track.kind, gain_db=track.gain_db,
                muted=track.muted, solo=track.solo, pan=track.pan,
                clips=clips))
        if strict and self.master_automation:
            raise ValidationError(
                "master automation cannot be stored in AudioSpec "
                "(strict conversion)")
        return AudioSpec(tracks=tracks, sample_rate=self.sample_rate,
                         master_gain_db=self.master_gain_db)

    @classmethod
    def from_audio_spec(cls, spec: AudioSpec,
                        fps: Optional[float] = None) -> "AudioWorkspace":
        """Build a workspace from a project's AudioSpec (seconds ->
        samples at the spec's sample rate)."""
        rate = spec.sample_rate
        tracks = []
        for track in spec.tracks:
            clips = []
            for clip in track.effective_clips():
                if clip.asset_id is None:
                    continue  # unplaced clip: nothing to edit yet
                clips.append(WorkspaceClip.from_seconds(
                    clip.id, clip.asset_id, rate, start=clip.start,
                    source_in=clip.source_in, duration=clip.duration,
                    fade_in=clip.fade_in, fade_out=clip.fade_out,
                    gain_db=clip.gain_db, muted=clip.muted,
                    loop=clip.loop))
            tracks.append(WorkspaceTrack(
                id=track.id, kind=track.kind, gain_db=track.gain_db,
                pan=track.pan, muted=track.muted, solo=track.solo,
                clips=clips))
        return cls(sample_rate=rate, tracks=tracks,
                   master_gain_db=spec.master_gain_db, fps=fps)


# --------------------------------------------------------------- waveform
@dataclass
class WaveformPeaks:
    """Min/max peaks per bucket over a sample range (mono mixdown
    plus per-channel), with the exact range they cover."""

    sample_rate: int
    channels: int
    start_sample: int
    end_sample: int
    peaks: list[tuple[float, float]]
    channel_peaks: list[list[tuple[float, float]]]

    @property
    def frames(self) -> int:
        return self.end_sample - self.start_sample

    @property
    def duration(self) -> float:
        return self.frames / self.sample_rate if self.sample_rate else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"sample_rate": self.sample_rate, "channels": self.channels,
                "start_sample": self.start_sample,
                "end_sample": self.end_sample, "frames": self.frames,
                "duration": self.duration,
                "peaks": [list(p) for p in self.peaks],
                "channel_peaks": [[list(p) for p in channel]
                                  for channel in self.channel_peaks]}


def waveform_peaks_from_samples(
        channels: Sequence[Sequence[float]], sample_rate: int,
        buckets: int = 200, start_sample: int = 0,
        end_sample: Optional[int] = None) -> WaveformPeaks:
    if not channels:
        raise ValidationError("waveform needs at least one channel")
    sample_rate = _sample(sample_rate, "sample_rate", 1)
    start_sample = _sample(start_sample, "start_sample")
    total = min(len(c) for c in channels)
    if start_sample > total:
        raise ValidationError(
            f"start_sample {start_sample} beyond {total} samples")
    end = total if end_sample is None else _sample(end_sample, "end_sample")
    if end < start_sample or end > total:
        raise ValidationError(
            f"end_sample {end} outside {start_sample}..{total}")
    sliced = [[finite(s, "sample") for s in channel[start_sample:end]]
              for channel in channels]
    frames = end - start_sample
    mono = [sum(sliced[c][i] for c in range(len(sliced))) / len(sliced)
            for i in range(frames)]
    return WaveformPeaks(
        sample_rate=sample_rate, channels=len(sliced),
        start_sample=start_sample, end_sample=end,
        peaks=peaks_from_samples(mono, buckets),
        channel_peaks=[peaks_from_samples(c, buckets) for c in sliced])


def waveform_peaks(path: Union[str, Path], buckets: int = 200,
                   start_sample: int = 0,
                   end_sample: Optional[int] = None) -> WaveformPeaks:
    """Waveform peaks for a PCM WAV file or a sample range of it."""
    rate, channels = read_wav_samples(path)
    return waveform_peaks_from_samples(channels, rate, buckets,
                                       start_sample, end_sample)


def clip_waveform_peaks(clip: WorkspaceClip, source_path: Union[str, Path],
                        buckets: int = 200) -> WaveformPeaks:
    """Peaks over exactly the trimmed region a clip plays."""
    rate, channels = read_wav_samples(source_path)
    total = min((len(c) for c in channels), default=0)
    clip.validate_against_source(total)
    return waveform_peaks_from_samples(
        channels, rate, buckets, clip.source_in_sample,
        clip.source_out_sample)


# --------------------------------------------------------------- loudness
@dataclass
class LoudnessReport:
    """RMS / peak / true-peak-approx / clipping for a buffer.

    ``true_peak_dbfs`` comes from Catmull-Rom interpolation
    between samples (``oversample`` subdivisions): a useful
    approximation of inter-sample peaks, not a certified
    BS.1770 true-peak measurement.  No LUFS is claimed."""

    sample_rate: int
    channels: int
    frames: int
    peak_linear: float
    peak_dbfs: float
    rms_linear: float
    rms_dbfs: float
    true_peak_linear: float
    true_peak_dbfs: float
    crest_factor_db: float
    max_short_term_rms_dbfs: float
    clipped_samples: int
    clipping_ranges: list[dict[str, Any]]
    longest_clip_run: int
    ceiling_dbfs: float
    headroom_db: float
    recommended_gain_db: float

    @property
    def duration(self) -> float:
        return self.frames / self.sample_rate if self.sample_rate else 0.0

    @property
    def clipping(self) -> bool:
        return self.clipped_samples > 0

    def to_dict(self) -> dict[str, Any]:
        return {"sample_rate": self.sample_rate, "channels": self.channels,
                "frames": self.frames, "duration": self.duration,
                "peak_linear": self.peak_linear, "peak_dbfs": self.peak_dbfs,
                "rms_linear": self.rms_linear, "rms_dbfs": self.rms_dbfs,
                "true_peak_linear": self.true_peak_linear,
                "true_peak_dbfs": self.true_peak_dbfs,
                "true_peak_is_approximation": True,
                "crest_factor_db": self.crest_factor_db,
                "max_short_term_rms_dbfs": self.max_short_term_rms_dbfs,
                "clipped_samples": self.clipped_samples,
                "clipping": self.clipping,
                "clipping_ranges": self.clipping_ranges,
                "longest_clip_run": self.longest_clip_run,
                "ceiling_dbfs": self.ceiling_dbfs,
                "headroom_db": self.headroom_db,
                "recommended_gain_db": self.recommended_gain_db}


def _true_peak(channel: Sequence[float], oversample: int) -> float:
    """Max |value| of the Catmull-Rom curve through the samples."""
    if not channel:
        return 0.0
    peak = max(abs(s) for s in channel)
    if oversample < 2 or len(channel) < 2:
        return peak
    for i in range(len(channel) - 1):
        p0 = channel[i - 1] if i > 0 else channel[i]
        p1, p2 = channel[i], channel[i + 1]
        p3 = channel[i + 2] if i + 2 < len(channel) else p2
        for step in range(1, oversample):
            t = step / oversample
            t2, t3 = t * t, t * t * t
            value = 0.5 * ((2.0 * p1) + (-p0 + p2) * t
                           + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                           + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
            if abs(value) > peak:
                peak = abs(value)
    return peak


def loudness_report(channels: Sequence[Sequence[float]], sample_rate: int,
                    ceiling_dbfs: float = -1.0,
                    clip_threshold: float = 0.999,
                    oversample: int = 4) -> LoudnessReport:
    """Loudness/clipping report for per-channel sample buffers."""
    if not channels:
        raise ValidationError("loudness needs at least one channel")
    sample_rate = _sample(sample_rate, "sample_rate", 1)
    ceiling_dbfs = finite(ceiling_dbfs, "ceiling_dbfs")
    if ceiling_dbfs > 0.0:
        raise ValidationError("ceiling_dbfs must be <= 0")
    clip_threshold = positive(clip_threshold, "clip_threshold")
    if isinstance(oversample, bool) or not isinstance(oversample, int) \
            or oversample < 1:
        raise ValidationError("oversample must be an int >= 1")
    buffers = [[finite(s, "sample") for s in channel]
               for channel in channels]
    frames = min((len(c) for c in buffers), default=0)
    buffers = [c[:frames] for c in buffers]
    total = frames * len(buffers)
    peak = max((abs(s) for c in buffers for s in c), default=0.0)
    energy = sum(s * s for c in buffers for s in c)
    rms = math.sqrt(energy / total) if total else 0.0
    true_peak = max((_true_peak(c, oversample) for c in buffers),
                    default=0.0)
    # Short-term RMS: 400 ms windows hopping 100 ms (whole buffer
    # when shorter), energy averaged across channels.
    frame_energy = [sum(buffers[c][i] ** 2 for c in range(len(buffers)))
                    / len(buffers) for i in range(frames)]
    window = max(1, min(frames, int(round(0.4 * sample_rate))))
    hop = max(1, int(round(0.1 * sample_rate)))
    prefix = [0.0]
    for value in frame_energy:
        prefix.append(prefix[-1] + value)
    short_term = 0.0
    if frames:
        starts = list(range(0, max(1, frames - window + 1), hop))
        if starts[-1] != frames - window:
            starts.append(frames - window)
        short_term = max(
            math.sqrt((prefix[s + window] - prefix[s]) / window)
            for s in starts)
    ranges: list[dict[str, Any]] = []
    clipped = 0
    longest = 0
    for channel_index, channel in enumerate(buffers):
        run_start: Optional[int] = None
        for i, sample in enumerate(channel):
            if abs(sample) >= clip_threshold:
                clipped += 1
                if run_start is None:
                    run_start = i
            elif run_start is not None:
                ranges.append({"channel": channel_index,
                               "start_sample": run_start,
                               "end_sample": i,
                               "length": i - run_start})
                longest = max(longest, i - run_start)
                run_start = None
        if run_start is not None:
            ranges.append({"channel": channel_index,
                           "start_sample": run_start,
                           "end_sample": frames,
                           "length": frames - run_start})
            longest = max(longest, frames - run_start)
    peak_db, rms_db = _dbfs(peak), _dbfs(rms)
    true_peak_db = _dbfs(true_peak)
    return LoudnessReport(
        sample_rate=sample_rate, channels=len(buffers), frames=frames,
        peak_linear=peak, peak_dbfs=peak_db, rms_linear=rms,
        rms_dbfs=rms_db, true_peak_linear=true_peak,
        true_peak_dbfs=true_peak_db,
        crest_factor_db=(peak_db - rms_db) if rms > 0 else 0.0,
        max_short_term_rms_dbfs=_dbfs(short_term),
        clipped_samples=clipped, clipping_ranges=ranges,
        longest_clip_run=longest, ceiling_dbfs=ceiling_dbfs,
        headroom_db=ceiling_dbfs - true_peak_db,
        recommended_gain_db=min(0.0, ceiling_dbfs - true_peak_db))


def loudness_report_wav(path: Union[str, Path], **kwargs: Any) \
        -> LoudnessReport:
    rate, channels = read_wav_samples(path)
    return loudness_report(channels, rate, **kwargs)


# --------------------------------------------------------------- mixdown
def write_wav(path: Union[str, Path],
              channels: Sequence[Sequence[float]], sample_rate: int,
              bit_depth: int = 16) -> Path:
    """Write interleaved PCM WAV (16- or 24-bit).  Samples outside
    -1..1 are hard-clipped on write; callers that care measure
    that first with loudness_report (render_mixdown does)."""
    if not channels:
        raise ValidationError("write_wav needs at least one channel")
    if bit_depth not in (16, 24):
        raise ValidationError("bit_depth must be 16 or 24")
    sample_rate = _sample(sample_rate, "sample_rate", 1)
    frames = min(len(c) for c in channels)
    scale = 32767 if bit_depth == 16 else 8388607
    raw = bytearray()
    for i in range(frames):
        for channel in channels:
            value = int(round(max(-1.0, min(1.0, finite(
                channel[i], "sample"))) * scale))
            if bit_depth == 16:
                raw += struct.pack("<h", value)
            else:
                raw += struct.pack("<i", value)[:3]
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as handle:
        handle.setnchannels(len(channels))
        handle.setsampwidth(bit_depth // 8)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(raw))
    return out


@dataclass
class MixdownReport:
    path: Optional[str]
    sample_rate: int
    channels: int
    frames: int
    limiter_gain_db: float
    loudness_before: LoudnessReport
    loudness_after: LoudnessReport
    rendered_clips: list[dict[str, Any]]
    skipped_clips: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.frames / self.sample_rate if self.sample_rate else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "sample_rate": self.sample_rate,
                "channels": self.channels, "frames": self.frames,
                "duration": self.duration,
                "limiter_gain_db": self.limiter_gain_db,
                "loudness_before": self.loudness_before.to_dict(),
                "loudness_after": self.loudness_after.to_dict(),
                "rendered_clips": self.rendered_clips,
                "skipped_clips": self.skipped_clips,
                "warnings": list(self.warnings)}


def _pan_gains(pan: float, source_channels: int) -> tuple[float, float]:
    """(left, right) gains for a pan position.  Mono sources use a
    constant-power law (centre = -3 dB each side); stereo sources
    use balance (centre = unity, the far side attenuates)."""
    pan = max(-1.0, min(1.0, pan))
    if source_channels == 1:
        angle = (pan + 1.0) * math.pi / 4.0
        return math.cos(angle), math.sin(angle)
    if pan < 0:
        return 1.0, 1.0 + pan
    return 1.0 - pan, 1.0


def mixdown_samples(workspace: AudioWorkspace,
                    sources: Optional[Mapping[str, Union[str, Path]]] = None,
                    duration_samples: Optional[int] = None) \
        -> tuple[list[float], list[float], dict[str, Any]]:
    """Render the workspace to stereo float buffers, sample by
    sample.  ``sources`` maps clip source id -> WAV path (a clip
    whose source is itself a path needs no entry).  Returns
    (left, right, info) with rendered/skipped clip records; no
    limiter or clipping is applied here."""
    sources = dict(sources or {})
    cache: dict[str, tuple[int, list[list[float]]]] = {}

    def load(source: str) -> list[list[float]]:
        path = str(sources.get(source, source))
        if path not in cache:
            rate, channels = read_wav_samples(path)
            if rate != workspace.sample_rate:
                raise ValidationError(
                    f"source {source!r} sample rate {rate} != workspace "
                    f"{workspace.sample_rate}; resample it before import "
                    "(the workspace does not resample)")
            cache[path] = (rate, channels)
        return cache[path][1]

    audible = workspace.audible_tracks()
    audible_ids = {t.id for t in audible}
    skipped: list[dict[str, Any]] = []
    plan: list[tuple[WorkspaceTrack, WorkspaceClip,
                     list[list[float]], int]] = []
    for track in workspace.tracks:
        for clip in track.clips:
            if track.id not in audible_ids:
                skipped.append({"track": track.id, "clip": clip.id,
                                "reason": "track muted or not soloed"})
                continue
            if clip.muted:
                skipped.append({"track": track.id, "clip": clip.id,
                                "reason": "clip muted"})
                continue
            channels = load(clip.source)
            source_length = min((len(c) for c in channels), default=0)
            clip.validate_against_source(source_length)
            segment = (clip.source_out_sample - clip.source_in_sample
                       if clip.source_out_sample is not None
                       else source_length - clip.source_in_sample)
            if clip.loop:
                total = duration_samples or workspace.duration_samples
                if total is None:
                    raise ValidationError(
                        f"looping clip {clip.id!r} needs a mixdown "
                        "duration (duration_samples= or "
                        "workspace.duration_samples)")
                length = max(0, total - clip.start_sample)
            else:
                length = segment
            plan.append((track, clip, channels, length))

    if duration_samples is not None:
        total_frames = _sample(duration_samples, "duration_samples", 1)
    elif workspace.duration_samples is not None:
        total_frames = workspace.duration_samples
    elif plan:
        total_frames = max(clip.start_sample + length
                           for _t, clip, _c, length in plan)
    else:
        raise ValidationError(
            "mixdown has no audible clips and no duration; nothing "
            "to render")
    left = [0.0] * total_frames
    right = [0.0] * total_frames
    rendered: list[dict[str, Any]] = []
    warnings: list[str] = []
    for track, clip, channels, length in plan:
        source_length = min(len(c) for c in channels)
        segment = (clip.source_out_sample - clip.source_in_sample
                   if clip.source_out_sample is not None
                   else source_length - clip.source_in_sample)
        audible_length = min(length, total_frames - clip.start_sample)
        if audible_length <= 0:
            skipped.append({"track": track.id, "clip": clip.id,
                            "reason": "starts at or after mixdown end"})
            continue
        if audible_length < length:
            warnings.append(
                f"clip {clip.id!r} truncated by mixdown duration "
                f"({length} -> {audible_length} samples)")
        if clip.fade_in_samples + clip.fade_out_samples > audible_length:
            warnings.append(
                f"clip {clip.id!r} fades overlap at rendered length "
                f"{audible_length}; envelope takes the lower fade")
        for local in range(audible_length):
            timeline = clip.start_sample + local
            source_index = clip.source_in_sample + (
                local % segment if clip.loop else local)
            # Gain automation lanes are absolute: a lane's value
            # replaces that stage's static gain (the static value
            # is the lane default).  Pan lanes add: clip pan is an
            # offset on the track pan, clamped to -1..1.
            gain_db = (clip.automation_value("gain_db", local,
                                             clip.gain_db)
                       + track.automation_value("gain_db", timeline,
                                                track.gain_db)
                       + workspace.master_gain_at(timeline))
            gain = 10.0 ** (gain_db / 20.0) \
                * clip.fade_envelope(local, audible_length)
            pan = max(-1.0, min(1.0,
                                clip.automation_value("pan", local,
                                                      clip.pan)
                                + track.automation_value("pan", timeline,
                                                         track.pan)))
            gain_left, gain_right = _pan_gains(pan, len(channels))
            if len(channels) == 1:
                sample = channels[0][source_index]
                left[timeline] += sample * gain * gain_left
                right[timeline] += sample * gain * gain_right
            elif len(channels) == 2:
                left[timeline] += channels[0][source_index] \
                    * gain * gain_left
                right[timeline] += channels[1][source_index] \
                    * gain * gain_right
            else:  # >2 channels: mono downmix, then pan
                sample = sum(c[source_index] for c in channels) \
                    / len(channels)
                gain_left, gain_right = _pan_gains(pan, 1)
                left[timeline] += sample * gain * gain_left
                right[timeline] += sample * gain * gain_right
        rendered.append({"track": track.id, "clip": clip.id,
                         "start_sample": clip.start_sample,
                         "end_sample": clip.start_sample + audible_length,
                         "source_in_sample": clip.source_in_sample,
                         "source_out_sample": clip.source_out_sample,
                         "loop": bool(clip.loop)})
    info = {"rendered_clips": rendered, "skipped_clips": skipped,
            "warnings": warnings, "frames": total_frames}
    return left, right, info


def render_mixdown(workspace: AudioWorkspace,
                   out_path: Union[str, Path],
                   sources: Optional[Mapping[str, Union[str, Path]]] = None,
                   duration_samples: Optional[int] = None,
                   ceiling_dbfs: Optional[float] = -1.0,
                   bit_depth: int = 16) -> MixdownReport:
    """Mix down to a stereo WAV file.

    With a ceiling (default -1 dBFS) a single limiter gain brings
    the sample peak to the ceiling -- gain reduction only, never
    a boost, and the applied gain is in the report.  With
    ``ceiling_dbfs=None`` authored levels are written as-is and
    anything past full scale hard-clips; the report's
    loudness_before clipping figures say exactly how much."""
    left, right, info = mixdown_samples(workspace, sources,
                                        duration_samples)
    ceiling = -1.0 if ceiling_dbfs is None else ceiling_dbfs
    before = loudness_report([left, right], workspace.sample_rate,
                             ceiling_dbfs=ceiling)
    limiter_db = 0.0
    if ceiling_dbfs is not None:
        if finite(ceiling_dbfs, "ceiling_dbfs") > 0.0:
            raise ValidationError("ceiling_dbfs must be <= 0")
        limiter_db = min(0.0, ceiling_dbfs - before.peak_dbfs) \
            if before.peak_linear > 0 else 0.0
    scale = 10.0 ** (limiter_db / 20.0)
    out_left = [s * scale for s in left]
    out_right = [s * scale for s in right]
    after = loudness_report([out_left, out_right], workspace.sample_rate,
                            ceiling_dbfs=ceiling)
    path = write_wav(out_path, [out_left, out_right],
                     workspace.sample_rate, bit_depth=bit_depth)
    return MixdownReport(
        path=str(path), sample_rate=workspace.sample_rate, channels=2,
        frames=len(out_left), limiter_gain_db=limiter_db,
        loudness_before=before, loudness_after=after,
        rendered_clips=info["rendered_clips"],
        skipped_clips=info["skipped_clips"], warnings=info["warnings"])


__all__ = [
    "AUTOMATION_PARAMETERS", "AUTOMATION_CURVES", "FADE_CURVES",
    "TRACK_KINDS", "AutomationPoint", "AutomationLane",
    "WorkspaceClip", "WorkspaceTrack", "SyncPoint", "AudioWorkspace",
    "WaveformPeaks", "waveform_peaks", "waveform_peaks_from_samples",
    "clip_waveform_peaks", "LoudnessReport", "loudness_report",
    "loudness_report_wav", "MixdownReport", "mixdown_samples",
    "render_mixdown", "write_wav", "seconds_to_sample",
    "sample_to_seconds", "frame_to_sample", "sample_to_frame",
]
