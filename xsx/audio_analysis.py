"""Audio waveform analysis for XSX Studio (pure Python, stdlib).

The audio timeline model (``xsx.specs.AudioSpec``) could place,
trim and mux clips but the core knew nothing about the sound
itself: no waveform for the editor, no loudness figures, no
silence detection for trimming voice takes, no limiter maths for
the export mix.  This module reads PCM WAV files (8/16/24/32-bit,
any channel count) and computes:

- per-bucket min/max peaks for waveform display (mono mixdown
  plus per-channel peaks);
- peak and RMS level in dBFS;
- silence ranges below a threshold (for auto-trim suggestions);
- the gain a limiter/normaliser must apply to hit a ceiling.

Honest limits: WAV/PCM only (other containers are decoded by
ffmpeg in the export path, not here), analysis only — no
recording, no effects chain, and nothing here is ear-verified.
"""
from __future__ import annotations

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence, Union

from .errors import ValidationError, finite, positive

SILENCE_DBFS = -120.0


def _dbfs(linear: float) -> float:
    if linear <= 0.0:
        return SILENCE_DBFS
    return max(SILENCE_DBFS, 20.0 * math.log10(linear))


@dataclass
class Waveform:
    """Waveform peaks + levels for one audio file.

    ``peaks`` is one ``(min, max)`` pair per bucket over the mono
    mixdown, normalised to -1..1.  ``channel_peaks`` keeps the
    same per channel.  Bucket ``i`` covers
    ``[i * duration / buckets, (i+1) * duration / buckets)``.
    """
    sample_rate: int
    channels: int
    frames: int
    duration: float
    peaks: list[tuple[float, float]]
    channel_peaks: list[list[tuple[float, float]]]
    peak_dbfs: float
    rms_dbfs: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "frames": self.frames,
            "duration": self.duration,
            "peaks": [list(p) for p in self.peaks],
            "channel_peaks": [[list(p) for p in channel]
                              for channel in self.channel_peaks],
            "peak_dbfs": self.peak_dbfs,
            "rms_dbfs": self.rms_dbfs,
        }


def peaks_from_samples(samples: Sequence[float],
                       buckets: int) -> list[tuple[float, float]]:
    """Min/max peaks of normalised samples, ``buckets`` wide.

    Empty buckets (more buckets than samples) report the nearest
    sample so the waveform never has holes.
    """
    if isinstance(buckets, bool) or not isinstance(buckets, int) \
            or buckets < 1:
        raise ValidationError("waveform buckets must be an int >= 1")
    values = [finite(s, "sample") for s in samples]
    if not values:
        return [(0.0, 0.0)] * buckets
    peaks: list[tuple[float, float]] = []
    total = len(values)
    for bucket in range(buckets):
        start = bucket * total // buckets
        end = max(start + 1, (bucket + 1) * total // buckets)
        window = values[start:min(end, total)]
        peaks.append((min(window), max(window)))
    return peaks


def _decode_pcm(raw: bytes, sample_width: int,
                channels: int) -> list[list[float]]:
    """Interleaved PCM bytes -> per-channel normalised samples."""
    if sample_width == 1:      # unsigned 8-bit
        flat = [(byte - 128) / 128.0 for byte in raw]
    elif sample_width == 2:
        count = len(raw) // 2
        flat = [value / 32768.0
                for value in struct.unpack(f"<{count}h", raw[:count * 2])]
    elif sample_width == 3:    # signed 24-bit little endian
        flat = []
        for offset in range(0, len(raw) - 2, 3):
            value = raw[offset] | (raw[offset + 1] << 8) \
                | (raw[offset + 2] << 16)
            if value >= 1 << 23:
                value -= 1 << 24
            flat.append(value / 8388608.0)
    elif sample_width == 4:
        count = len(raw) // 4
        flat = [value / 2147483648.0
                for value in struct.unpack(f"<{count}i", raw[:count * 4])]
    else:
        raise ValidationError(
            f"unsupported WAV sample width {sample_width} bytes")
    return [flat[channel::channels] for channel in range(channels)]


def analyze_wav(path: Union[str, Path],
                buckets: int = 200) -> Waveform:
    """Waveform + levels for a PCM WAV file."""
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            sample_width = handle.getsampwidth()
            sample_rate = handle.getframerate()
            frames = handle.getnframes()
            raw = handle.readframes(frames)
    except (OSError, wave.Error, EOFError) as exc:
        raise ValidationError(f"cannot read WAV file {path}: {exc}") \
            from exc
    if channels < 1 or sample_rate < 1:
        raise ValidationError(f"WAV file {path} has no audio stream")
    per_channel = _decode_pcm(raw, sample_width, channels)
    frames = min((len(c) for c in per_channel), default=0)
    mono = [sum(per_channel[c][i] for c in range(channels)) / channels
            for i in range(frames)]
    peak = max((abs(s) for s in mono), default=0.0)
    rms = math.sqrt(sum(s * s for s in mono) / frames) if frames else 0.0
    return Waveform(
        sample_rate=sample_rate, channels=channels, frames=frames,
        duration=frames / sample_rate,
        peaks=peaks_from_samples(mono, buckets),
        channel_peaks=[peaks_from_samples(c, buckets)
                       for c in per_channel],
        peak_dbfs=_dbfs(peak), rms_dbfs=_dbfs(rms))


def silence_ranges(waveform: Waveform,
                   threshold_dbfs: float = -50.0,
                   min_duration: float = 0.25) \
        -> list[tuple[float, float]]:
    """(start, end) seconds where every bucket peak stays below
    ``threshold_dbfs`` for at least ``min_duration`` seconds.

    Bucket granularity: ranges are accurate to one bucket
    (``duration / len(peaks)``), which is the right precision for
    suggesting voice-take trims, not for sample-exact edits.
    """
    threshold_dbfs = finite(threshold_dbfs, "threshold_dbfs")
    min_duration = positive(min_duration, "min_duration")
    if not waveform.peaks or waveform.duration <= 0.0:
        return []
    limit = 10.0 ** (threshold_dbfs / 20.0)
    bucket_seconds = waveform.duration / len(waveform.peaks)
    ranges: list[tuple[float, float]] = []
    start: Optional[int] = None
    for index, (low, high) in enumerate(waveform.peaks):
        quiet = max(abs(low), abs(high)) <= limit
        if quiet and start is None:
            start = index
        elif not quiet and start is not None:
            if (index - start) * bucket_seconds >= min_duration:
                ranges.append((start * bucket_seconds,
                               index * bucket_seconds))
            start = None
    if start is not None and \
            (len(waveform.peaks) - start) * bucket_seconds \
            >= min_duration:
        ranges.append((start * bucket_seconds, waveform.duration))
    return ranges


def trim_suggestion(waveform: Waveform,
                    threshold_dbfs: float = -50.0,
                    padding: float = 0.05) -> tuple[float, float]:
    """(start, end) seconds to keep: first/last non-silent bucket
    plus ``padding`` each side, clamped to the file.  An all-silent
    file suggests keeping everything (never trim to nothing)."""
    padding = finite(padding, "padding")
    if padding < 0.0:
        raise ValidationError("padding must be >= 0")
    if not waveform.peaks or waveform.duration <= 0.0:
        return (0.0, waveform.duration)
    limit = 10.0 ** (finite(threshold_dbfs, "threshold_dbfs") / 20.0)
    bucket_seconds = waveform.duration / len(waveform.peaks)
    loud = [i for i, (low, high) in enumerate(waveform.peaks)
            if max(abs(low), abs(high)) > limit]
    if not loud:
        return (0.0, waveform.duration)
    start = max(0.0, loud[0] * bucket_seconds - padding)
    end = min(waveform.duration,
              (loud[-1] + 1) * bucket_seconds + padding)
    return (start, end)


def limiter_gain_db(peak_dbfs: float,
                    ceiling_dbfs: float = -1.0) -> float:
    """Gain (dB, <= 0) a limiter must apply so ``peak_dbfs`` lands
    on ``ceiling_dbfs``.  Already under the ceiling: 0 dB (a
    limiter never turns audio up; that is normalisation)."""
    peak_dbfs = finite(peak_dbfs, "peak_dbfs")
    ceiling_dbfs = finite(ceiling_dbfs, "ceiling_dbfs")
    if ceiling_dbfs > 0.0:
        raise ValidationError("limiter ceiling must be <= 0 dBFS")
    return min(0.0, ceiling_dbfs - peak_dbfs)


def normalize_gain_db(peak_dbfs: float,
                      target_dbfs: float = -1.0,
                      max_gain_db: float = 24.0) -> float:
    """Gain (dB) to bring ``peak_dbfs`` to ``target_dbfs``, capped
    at ``max_gain_db`` so a near-silent take is not amplified into
    noise.  Silence (peak at the floor) gets 0 dB."""
    peak_dbfs = finite(peak_dbfs, "peak_dbfs")
    target_dbfs = finite(target_dbfs, "target_dbfs")
    max_gain_db = positive(max_gain_db, "max_gain_db")
    if target_dbfs > 0.0:
        raise ValidationError("normalize target must be <= 0 dBFS")
    if peak_dbfs <= SILENCE_DBFS:
        return 0.0
    return min(target_dbfs - peak_dbfs, max_gain_db)


def read_wav_samples(path: Union[str, Path]):
    """(sample_rate, per-channel normalised samples) for a PCM WAV."""
    try:
        with wave.open(str(path), "rb") as handle:
            channels, width = handle.getnchannels(), handle.getsampwidth()
            rate, frames = handle.getframerate(), handle.getnframes()
            raw = handle.readframes(frames)
    except (OSError, wave.Error, EOFError) as exc:
        raise ValidationError(f"cannot read WAV file {path}: {exc}") \
            from exc
    if channels < 1 or rate < 1:
        raise ValidationError(f"WAV file {path} has no audio stream")
    return rate, _decode_pcm(raw, width, channels)


def mix_wavs(clips: Sequence[dict[str, Any]],
             out_path: Union[str, Path],
             ceiling_dbfs: float = -1.0) -> dict[str, Any]:
    """Render a real mixdown WAV from timeline clips.

    Each clip: ``path``, ``start`` s, ``gain_db``, ``fade_in`` /
    ``fade_out`` s, ``pan`` -1..1 (stereo out), optional
    ``source_in`` / ``duration`` s.  Sample rates must match.
    A limiter gain keeps the peak at ``ceiling_dbfs``; the applied
    gain is reported, never hidden.
    """
    if not clips:
        raise ValidationError("mix needs at least one clip")
    rate = None; tracks = []
    for clip in clips:
        clip_rate, channels = read_wav_samples(clip["path"])
        if rate is None:
            rate = clip_rate
        elif clip_rate != rate:
            raise ValidationError(
                f"sample rate mismatch {clip_rate} != {rate}")
        mono = [sum(ch[i] for ch in channels) / len(channels)
                for i in range(min(len(c) for c in channels))]
        start = max(0.0, finite(clip.get("start", 0.0), "clip start"))
        source_in = max(0.0, finite(clip.get("source_in", 0.0),
                                    "clip source_in"))
        first = int(source_in * rate)
        mono = mono[first:]
        if clip.get("duration") is not None:
            mono = mono[:int(positive(clip["duration"],
                                      "clip duration") * rate)]
        gain = 10.0 ** (finite(clip.get("gain_db", 0.0),
                               "clip gain_db") / 20.0)
        pan = max(-1.0, min(1.0, finite(clip.get("pan", 0.0),
                                        "clip pan")))
        fade_in = max(0.0, finite(clip.get("fade_in", 0.0), "fade_in"))
        fade_out = max(0.0, finite(clip.get("fade_out", 0.0),
                                   "fade_out"))
        tracks.append((int(start * rate), mono, gain, pan,
                       fade_in, fade_out))
    total = max(off + len(mono) for off, mono, *_ in tracks)
    left, right = [0.0] * total, [0.0] * total
    for offset, mono, gain, pan, fade_in, fade_out in tracks:
        gl = gain * (1.0 - max(0.0, pan)); gr = gain * (1.0 + min(0.0, pan))
        for i, sample in enumerate(mono):
            env = 1.0
            if fade_in and i < fade_in * rate:
                env = min(env, i / (fade_in * rate))
            remain = len(mono) - i
            if fade_out and remain < fade_out * rate:
                env = min(env, remain / (fade_out * rate))
            left[offset + i] += sample * gl * env
            right[offset + i] += sample * gr * env
    peak = max((abs(s) for s in left + right), default=0.0)
    limit_db = limiter_gain_db(_dbfs(peak), ceiling_dbfs)
    scale = 10.0 ** (limit_db / 20.0)
    frames = bytearray()
    for l, r in zip(left, right):
        for s in (l, r):
            v = int(max(-1.0, min(1.0, s * scale)) * 32767)
            frames += struct.pack("<h", v)
    out = Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as handle:
        handle.setnchannels(2); handle.setsampwidth(2)
        handle.setframerate(rate); handle.writeframes(bytes(frames))
    return {"path": str(out), "sample_rate": rate, "channels": 2,
            "frames": total, "duration": total / rate,
            "peak_dbfs_before": _dbfs(peak),
            "limiter_gain_db": limit_db}


__all__ = [
    "SILENCE_DBFS", "Waveform", "peaks_from_samples", "analyze_wav",
    "silence_ranges", "trim_suggestion", "limiter_gain_db",
    "normalize_gain_db", "read_wav_samples", "mix_wavs",
]
