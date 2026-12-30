"""Owner-take intake for lip-sync (XSX Studio).

Drop in a WAV voice take, get back:
  * a PASS / WARN / FAIL intake report (format, level, clipping,
    silence, leading/trailing silence, duration),
  * a normalized working copy: mono, 16 kHz, 16-bit PCM, peak
    normalized to -3 dBFS (gain capped at +24 dB).  16 kHz is
    enough for mouth shapes -- lipsync.py's spectral bins top out
    at 7 kHz, under the 8 kHz Nyquist -- and it keeps the analysis
    fast.  The original file is never modified; the working copy
    is for analysis, not for final audio in a short.
  * the mouth-shape timeline JSON from audio.lipsync, with the
    intake result embedded under "prep",
  * a segment timing CSV (start/end/duration/shape/frames/jaw)
    for eyeballing against the take,
  * Blender exports from audio.lipsync_blender: a
    ReplacementFaces schedule JSON (mouth_* variants, frame-grid
    quantised) and a per-frame CSV with shape weights.

Normalization uses ffmpeg when available (better resampling),
otherwise a stdlib `wave` fallback with linear-interpolation
resampling.  Either way the verdict is judged on the ORIGINAL
take: boosting a quiet or clipped recording does not turn it
into a PASS.

Honest limits: intake checks prove the file is usable input.
They do NOT prove the lip-sync looks right.  That still needs a
real owner take reviewed at phone size; synthetic-tone tests
prove the plumbing only (see docs/LIPSYNC-OWNER-TAKE.md).

CLI:
    python3 -m audio.lipsync_prep owner_take_my.wav
    python3 -m audio.lipsync_prep take.wav --out-dir out/ \\
        --text "မနက်ဖြန် ပွဲမှာ ..."
    python3 audio/lipsync_prep.py take.wav --no-ffmpeg

Exit codes: 0 = PASS or WARN (usable), 1 = FAIL (outputs still
written for diagnosis), 2 = input error (missing / corrupt /
non-WAV / no samples; no outputs, no traceback).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave

try:
    from audio import lipsync, lipsync_blender
except ImportError:                       # run as a plain script
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lipsync
    import lipsync_blender

TARGET_RATE = 16000
TARGET_PEAK_DBFS = -3.0
MAX_GAIN_DB = 24.0
SILENCE_FRAME_S = 0.040                   # matches lipsync frame_ms
SILENCE_RMS = 10 ** (-50.0 / 20.0)        # -50 dBFS frame RMS


class PrepError(Exception):
    """Input problem the owner can fix; shown without a traceback."""


def _dbfs(x: float) -> float:
    return 20 * math.log10(x) if x > 0 else -120.0


# ------------------------------------------------------------------ WAV
def _read_interleaved(path: str):
    """PCM WAV -> (interleaved float samples, rate, channels, width).

    Keeps channels separate so clipping in either ear is caught;
    lipsync.load_wav mixes to mono first, which can mask it.
    Raises PrepError with an owner-readable message.
    """
    if not os.path.exists(path):
        raise PrepError(f"file not found: {path}")
    if os.path.isdir(path):
        raise PrepError(f"that is a folder, not a WAV file: {path}")
    with open(path, "rb") as fh:
        head = fh.read(12)
    if len(head) == 0:
        raise PrepError(f"file is empty (0 bytes): {path}")
    if len(head) < 12 or head[0:4] != b"RIFF" or head[8:12] != b"WAVE":
        raise PrepError(
            f"not a WAV file: {path} -- record/export as WAV (PCM), "
            "not m4a/mp3/aac. See docs/LIPSYNC-OWNER-TAKE.md")
    try:
        with wave.open(path, "rb") as w:
            channels, width = w.getnchannels(), w.getsampwidth()
            rate, n = w.getframerate(), w.getnframes()
            comptype = w.getcomptype()
            raw = w.readframes(n)
    except (wave.Error, EOFError) as exc:
        raise PrepError(
            f"corrupt or unsupported WAV: {path} ({exc}). "
            "Re-export as uncompressed PCM WAV and try again.") from exc
    except OSError as exc:
        raise PrepError(f"cannot read {path}: {exc}") from exc
    if comptype != "NONE":
        raise PrepError(
            f"compressed WAV ({comptype}) is not supported: {path} -- "
            "re-export as uncompressed PCM WAV.")
    if channels < 1 or rate <= 0:
        raise PrepError(f"corrupt WAV header (channels={channels}, "
                        f"rate={rate}): {path}")
    expected = n * channels * width
    if n == 0 or len(raw) == 0:
        raise PrepError(f"WAV contains no audio samples: {path} -- "
                        "the recording is empty, record it again.")
    if len(raw) < expected:
        raise PrepError(
            f"truncated WAV: header promises {n} frames but only "
            f"{len(raw) // max(1, channels * width)} are present: {path}")
    if width == 1:                        # unsigned 8-bit
        vals = [(b - 128) / 128.0 for b in raw]
    elif width == 2:
        vals = [v / 32768.0
                for v in struct.unpack("<%dh" % (len(raw) // 2), raw)]
    elif width == 3:
        vals = []
        for i in range(0, len(raw) - 2, 3):
            v = raw[i] | (raw[i + 1] << 8) | (raw[i + 2] << 16)
            if v & 0x800000:
                v -= 1 << 24
            vals.append(v / 8388608.0)
    elif width == 4:
        vals = [v / 2147483648.0
                for v in struct.unpack("<%di" % (len(raw) // 4), raw)]
    else:
        raise PrepError(f"unsupported WAV sample width "
                        f"({width} bytes): {path}")
    return vals, rate, channels, width


# ------------------------------------------------------------ validation
def validate_wav(path: str) -> dict:
    """Intake stats + per-check PASS/WARN/FAIL for one WAV take."""
    vals, rate, channels, width = _read_interleaved(path)
    frames = len(vals) // channels
    duration = frames / rate
    mono = ([sum(vals[i:i + channels]) / channels
             for i in range(0, frames * channels, channels)]
            if channels > 1 else list(vals))

    peak = max(abs(v) for v in vals)
    rms = math.sqrt(sum(v * v for v in vals) / len(vals))
    clipped = sum(1 for v in vals if abs(v) >= 0.999)
    clipping_pct = 100.0 * clipped / len(vals)
    dc_offset = sum(mono) / len(mono) if mono else 0.0

    frame_len = max(1, int(round(rate * SILENCE_FRAME_S)))
    silent_flags = []
    voiced_sq, voiced_n = 0.0, 0
    for start in range(0, len(mono), frame_len):
        seg = mono[start:start + frame_len]
        seg_rms = math.sqrt(sum(x * x for x in seg) / len(seg))
        silent_flags.append(seg_rms < SILENCE_RMS)
        if seg_rms >= SILENCE_RMS:
            voiced_sq += sum(x * x for x in seg)
            voiced_n += len(seg)
    silence_pct = (100.0 * sum(silent_flags) / len(silent_flags)
                   if silent_flags else 100.0)
    voiced_s = duration * (1.0 - silence_pct / 100.0)
    voiced_rms = math.sqrt(voiced_sq / voiced_n) if voiced_n else 0.0
    if all(silent_flags):
        leading_s = trailing_s = duration
    else:
        first = silent_flags.index(False)
        last = len(silent_flags) - 1 - silent_flags[::-1].index(False)
        leading_s = first * frame_len / rate
        trailing_s = max(0.0, duration - (last + 1) * frame_len / rate)

    checks = []

    def check(name, status, detail):
        checks.append(dict(name=name, status=status, detail=detail))

    if duration < 1.0:
        check("duration", "FAIL",
              f"{duration:.2f}s -- too short, record the full line "
              "(aim 2-6s per line)")
    elif duration < 2.0 or duration > 30.0:
        check("duration", "WARN",
              f"{duration:.2f}s -- usable, but 2-6s per line is ideal")
    else:
        check("duration", "PASS", f"{duration:.2f}s")

    if rate < 8000:
        check("sample_rate", "FAIL",
              f"{rate} Hz -- too low, record at 16 kHz or higher")
    elif rate < 16000:
        check("sample_rate", "WARN",
              f"{rate} Hz -- narrowband, 44.1/48 kHz is better")
    else:
        check("sample_rate", "PASS", f"{rate} Hz")

    if channels == 1:
        check("channels", "PASS", "mono")
    elif channels == 2:
        check("channels", "PASS", "stereo (downmixed for analysis)")
    else:
        check("channels", "WARN",
              f"{channels} channels (downmixed for analysis)")

    if width == 1:
        check("sample_width", "WARN", "8-bit (noisy; 16-bit is better)")
    else:
        check("sample_width", "PASS", f"{width * 8}-bit PCM")

    if peak == 0.0:
        check("level", "FAIL",
              "no signal at all (digital silence) -- check the mic")
    elif _dbfs(peak) < -30.0:
        check("level", "FAIL",
              f"peak {_dbfs(peak):.1f} dBFS -- too quiet, move closer "
              "to the phone (15-20 cm) and use a normal speaking voice")
    elif _dbfs(peak) < -12.0:
        check("level", "WARN",
              f"peak {_dbfs(peak):.1f} dBFS -- quiet; closer / a bit "
              "louder would help (working copy is boosted, original "
              "noise is boosted with it)")
    elif _dbfs(peak) > -1.0 and clipping_pct < 0.05:
        check("level", "WARN",
              f"peak {_dbfs(peak):.1f} dBFS -- very hot, back off "
              "slightly to stay clear of clipping")
    else:
        check("level", "PASS",
              f"peak {_dbfs(peak):.1f} dBFS, RMS {_dbfs(rms):.1f} dBFS")

    if clipping_pct > 1.0:
        check("clipping", "FAIL",
              f"{clipping_pct:.2f}% of samples clipped -- distorted; "
              "move back / speak softer and re-record (boosting or "
              "lowering later cannot un-clip it)")
    elif clipping_pct >= 0.05:
        check("clipping", "WARN",
              f"{clipping_pct:.3f}% of samples clipped -- slight "
              "distortion on the loudest peaks")
    else:
        check("clipping", "PASS", f"{clipping_pct:.3f}% clipped")

    if silence_pct > 85.0 or voiced_s < 0.4:
        check("silence", "FAIL",
              f"{silence_pct:.0f}% silence, only {voiced_s:.2f}s of "
              "voice -- too much silence / almost no speech")
    elif silence_pct > 55.0:
        check("silence", "WARN",
              f"{silence_pct:.0f}% silence ({voiced_s:.2f}s voiced) -- "
              "long pauses; trim the ends or re-record tighter")
    else:
        check("silence", "PASS",
              f"{silence_pct:.0f}% silence, {voiced_s:.2f}s voiced")

    for name, secs in (("leading_silence", leading_s),
                       ("trailing_silence", trailing_s)):
        if secs > 1.5:
            check(name, "WARN",
                  f"{secs:.2f}s -- start speaking ~0.5s after record, "
                  "stop ~0.5s after the line")
        else:
            check(name, "PASS", f"{secs:.2f}s")

    order = {"PASS": 0, "WARN": 1, "FAIL": 2}
    verdict = max((c["status"] for c in checks), key=order.get)
    return dict(
        path=path, sample_rate=rate, channels=channels,
        sample_width_bits=width * 8, duration_s=round(duration, 4),
        peak=round(peak, 6), peak_dbfs=round(_dbfs(peak), 2),
        rms=round(rms, 6), rms_dbfs=round(_dbfs(rms), 2),
        voiced_rms_dbfs=round(_dbfs(voiced_rms), 2),
        clipping_pct=round(clipping_pct, 4),
        silence_pct=round(silence_pct, 2),
        voiced_s=round(voiced_s, 4),
        leading_silence_s=round(leading_s, 4),
        trailing_silence_s=round(trailing_s, 4),
        dc_offset=round(dc_offset, 6),
        checks=checks, verdict=verdict)


# ---------------------------------------------------------- normalization
def _gain_db(peak: float) -> float:
    if peak <= 0:
        return 0.0
    return max(-24.0, min(MAX_GAIN_DB, TARGET_PEAK_DBFS - _dbfs(peak)))


def _normalize_wave_fallback(src: str, dst: str, gain_db: float) -> None:
    """Stdlib path: mono mix, linear resample to 16 kHz, gain, s16le."""
    wav = lipsync.load_wav(src)
    gain = 10 ** (gain_db / 20.0)
    n_out = max(1, int(round(len(wav.samples) * TARGET_RATE
                             / wav.sample_rate)))
    out = []
    for i in range(n_out):
        pos = i * wav.sample_rate / TARGET_RATE
        lo = min(int(pos), len(wav.samples) - 1)
        hi = min(lo + 1, len(wav.samples) - 1)
        frac = pos - int(pos)
        v = (wav.samples[lo] * (1 - frac) + wav.samples[hi] * frac) * gain
        out.append(int(max(-1.0, min(1.0, v)) * 32767))
    with wave.open(dst, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TARGET_RATE)
        w.writeframes(struct.pack("<%dh" % len(out), *out))


def normalize_wav(src: str, dst: str, peak: float,
                  use_ffmpeg: bool = True) -> dict:
    """Write the mono 16 kHz peak-normalized working copy."""
    gain_db = _gain_db(peak)
    method = "wave-fallback"
    if use_ffmpeg and shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", src,
               "-map", "0:a:0", "-ac", "1", "-ar", str(TARGET_RATE),
               "-af", f"volume={gain_db:.2f}dB",
               "-c:a", "pcm_s16le", dst]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0 and os.path.exists(dst):
            method = "ffmpeg"
        else:                     # validated input; never hard-fail here
            _normalize_wave_fallback(src, dst, gain_db)
            method = "wave-fallback (ffmpeg failed)"
    else:
        _normalize_wave_fallback(src, dst, gain_db)
    check = lipsync.load_wav(dst)
    return dict(path=dst, method=method, sample_rate=check.sample_rate,
                channels=check.channels,
                duration_s=round(check.duration, 4),
                gain_db=round(gain_db, 2),
                target_peak_dbfs=TARGET_PEAK_DBFS)


# ------------------------------------------------------------------- run
def _write_csv(timeline: dict, path: str) -> None:
    frames = timeline["frames"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["start_s", "end_s", "duration_s", "shape",
                         "frames", "mean_jaw_open"])
        idx = 0
        for seg in timeline["segments"]:
            seg_frames = frames[idx:idx + seg["frames"]]
            idx += seg["frames"]
            mean_jaw = (sum(f["jaw_open"] for f in seg_frames)
                        / len(seg_frames)) if seg_frames else 0.0
            writer.writerow([f"{seg['start']:.3f}", f"{seg['end']:.3f}",
                             f"{seg['end'] - seg['start']:.3f}",
                             seg["shape"], seg["frames"],
                             f"{mean_jaw:.3f}"])


def run_prep(path: str, out_dir: str | None = None,
             text: str | None = None, frame_ms: float = 40.0,
             use_ffmpeg: bool = True, phonemes=None,
             offset_ms: float = 0.0, coarticulation_ms: float = 60.0,
             closure_max_ms: float = 120.0,
             silence_closure_ms: float = 80.0,
             min_hold_ms: float = 80.0, fps: float = 12.0) -> dict:
    """Validate, normalize, lip-sync; return the full result dict.

    Timing/coarticulation options pass through to lipsync.analyze;
    fps is the Blender frame grid for the schedule/CSV exports
    (12 = studio stop-motion rate).
    """
    intake = validate_wav(path)
    out_dir = out_dir or os.path.dirname(os.path.abspath(path))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    working = os.path.join(out_dir, stem + "_16k_mono.wav")
    json_path = os.path.join(out_dir, stem + "_lipsync.json")
    csv_path = os.path.join(out_dir, stem + "_timing.csv")
    blender_json = os.path.join(out_dir, stem + "_blender.json")
    blender_csv = os.path.join(out_dir, stem + "_blender.csv")

    normalized = normalize_wav(path, working, intake["peak"],
                               use_ffmpeg=use_ffmpeg)
    timeline = lipsync.analyze(
        lipsync.load_wav(working), frame_ms=frame_ms, text=text,
        phonemes=phonemes, source=path, offset_ms=offset_ms,
        coarticulation_ms=coarticulation_ms,
        closure_max_ms=closure_max_ms,
        silence_closure_ms=silence_closure_ms,
        min_hold_ms=min_hold_ms)
    timeline["prep"] = dict(intake=intake, normalized=normalized,
                            verdict=intake["verdict"],
                            note=("Intake PASS means usable input only; "
                                  "lip-sync quality still needs review "
                                  "on the real take at phone size."))
    with open(json_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n")
    _write_csv(timeline, csv_path)
    blender = lipsync_blender.write_blender_json(
        timeline, blender_json, fps=fps)
    lipsync_blender.write_blender_csv(timeline, blender_csv, fps=fps)
    return dict(intake=intake, normalized=normalized,
                verdict=intake["verdict"], timeline=timeline,
                blender=blender,
                outputs=dict(working_copy=working, json=json_path,
                             csv=csv_path, blender_json=blender_json,
                             blender_csv=blender_csv))


def format_report(result: dict) -> str:
    intake, norm = result["intake"], result["normalized"]
    counts = result["timeline"]["shape_frame_counts"]
    lines = [
        "XSX lip-sync intake",
        f"  file:      {intake['path']}",
        f"  format:    {intake['sample_rate']} Hz, "
        f"{intake['channels']} ch, {intake['sample_width_bits']}-bit, "
        f"{intake['duration_s']:.2f}s",
        f"  level:     peak {intake['peak_dbfs']:.1f} dBFS, "
        f"RMS {intake['rms_dbfs']:.1f} dBFS, "
        f"clipping {intake['clipping_pct']:.3f}%",
        f"  silence:   {intake['silence_pct']:.0f}% "
        f"(leading {intake['leading_silence_s']:.2f}s, "
        f"trailing {intake['trailing_silence_s']:.2f}s, "
        f"voiced {intake['voiced_s']:.2f}s)",
        "  checks:",
    ]
    lines += [f"    [{c['status']}] {c['name']}: {c['detail']}"
              for c in intake["checks"]]
    lines += [
        f"  working:   {norm['path']} (mono {norm['sample_rate']} Hz, "
        f"gain {norm['gain_db']:+.1f} dB, via {norm['method']})",
        f"  shapes:    {counts}",
        f"  json:      {result['outputs']['json']}",
        f"  csv:       {result['outputs']['csv']}",
        f"  blender:   {result['outputs']['blender_json']} + "
        f"{result['outputs']['blender_csv']}",
        "  variants:  "
        + (", ".join(result['blender']['required_variants'])
           or "(none -- all REST)"),
        f"VERDICT: {result['verdict']}"
        + (" -- usable take" if result["verdict"] == "PASS" else
           " -- usable, see WARN checks above"
           if result["verdict"] == "WARN" else
           " -- re-record; outputs written for diagnosis only"),
        "Note: intake checks format/level only. Lip-sync quality is "
        "NOT proven until the real take is reviewed at phone size.",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Validate an owner voice WAV and produce "
                    "lip-sync JSON + timing CSV")
    ap.add_argument("wav", help="input PCM WAV (owner voice take)")
    ap.add_argument("--out-dir",
                    help="output folder (default: beside the input)")
    ap.add_argument("--text",
                    help="optional EN/Burmese hint text (the line read)")
    ap.add_argument("--text-file",
                    help="read hint text from file (UTF-8)")
    ap.add_argument("--phonemes",
                    help="optional ARPAbet hint list, e.g. 'HH AH L OW'")
    ap.add_argument("--frame-ms", type=float, default=40.0)
    ap.add_argument("--offset-ms", type=float, default=0.0,
                    help="shift timeline; positive = mouth later")
    ap.add_argument("--coarticulation-ms", type=float, default=60.0,
                    help="smoothing half-window (0 = hard shapes)")
    ap.add_argument("--closure-max-ms", type=float, default=120.0,
                    help="longest flanked gap read as MBP closure")
    ap.add_argument("--silence-closure-ms", type=float, default=80.0,
                    help="CLOSED beat at the start of a pause (0=off)")
    ap.add_argument("--min-hold-ms", type=float, default=80.0,
                    help="absorb vowel segments shorter than this")
    ap.add_argument("--fps", type=float, default=12.0,
                    help="Blender frame grid (default 12)")
    ap.add_argument("--no-ffmpeg", action="store_true",
                    help="force the stdlib wave normalization path")
    args = ap.parse_args(argv)
    text = args.text
    try:
        if args.text_file:
            with open(args.text_file, encoding="utf-8") as fh:
                text = fh.read().strip()
        result = run_prep(args.wav, out_dir=args.out_dir, text=text,
                          frame_ms=args.frame_ms,
                          use_ffmpeg=not args.no_ffmpeg,
                          phonemes=args.phonemes,
                          offset_ms=args.offset_ms,
                          coarticulation_ms=args.coarticulation_ms,
                          closure_max_ms=args.closure_max_ms,
                          silence_closure_ms=args.silence_closure_ms,
                          min_hold_ms=args.min_hold_ms, fps=args.fps)
    except PrepError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2
    print(format_report(result))
    return 1 if result["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
