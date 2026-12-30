#!/usr/bin/env python3
"""Synthesize PLACEHOLDER ambient audio for XSX Studio Part 1.

PLACEHOLDER ONLY -- NOT FINAL, NOT PUBLISHABLE.
This track contains NO voice and NO text-to-speech. It is a deterministic
synth ambient score (filtered rain noise, a low drone pad chord
progression, sparse piano-like plucks, a distant siren swell, and a
heartbeat-ish pulse in the chase section) whose only job is to let the
63-second Part 1 cut be reviewed with sound before the owner records the
real Burmese voiceover. Replace it with the real voice take (plus a real
mix) before any publish; see docs/PART1-PLACEHOLDER-AUDIO.md.

Standard library only (wave, math, random, array, argparse). The same
--seed, --duration and --sample-rate always produce byte-identical WAV
output. Intensity follows the Part 1 story-beat boundaries at
5, 13.5, 23.2, 27, 32.3, 42.2, 51.8 and 63 seconds; for a --duration
other than 63 those boundaries scale proportionally so short test renders
still exercise every section.

Usage:
    python3 make_placeholder_audio.py --out part1-placeholder-audio.wav
    python3 make_placeholder_audio.py --out /tmp/test.wav --duration 3
"""

import argparse
import math
import os
import random
import sys
import wave
from array import array

REFERENCE_DURATION = 63.0
TABLE_SIZE = 8192
TABLE_MASK = TABLE_SIZE - 1
TARGET_PEAK_DBFS = -1.5

# Story beats (seconds in the 63 s reference cut):
#   0-5 opening | 5 last human | 13.5 memories erased | 23.2 drone letter
#   27 letter warning / tracker | 32.3 blackout, robot eyes
#   42.2 chase | 51.8 final question | 59.5 end card | 63 end
# Keyframes: (t, rain, pad, siren, master), linearly interpolated.
INTENSITY_KEYS = [
    (0.0, 0.55, 0.50, 0.00, 0.50),
    (5.0, 0.60, 0.60, 0.00, 0.62),
    (13.5, 0.55, 0.70, 0.25, 0.70),
    (23.2, 0.50, 0.55, 0.10, 0.62),
    (27.0, 0.45, 0.75, 0.15, 0.78),
    (32.3, 0.40, 0.80, 0.30, 0.85),
    (42.2, 0.75, 0.85, 0.45, 1.00),
    (51.8, 0.55, 0.60, 0.15, 0.72),
    (59.5, 0.45, 0.50, 0.00, 0.60),
    (63.0, 0.40, 0.45, 0.00, 0.55),
]

# Pad chord per section, four voices each (Hz). Voices glide to the next
# chord over ~2.5 s at each boundary, so there are no clicks.
CHORDS = [
    (0.0, (73.42, 110.00, 146.83, 174.61)),    # Dm
    (5.0, (73.42, 110.00, 146.83, 164.81)),    # Dm(add9)
    (13.5, (58.27, 87.31, 146.83, 220.00)),    # Bbmaj7
    (23.2, (87.31, 130.81, 164.81, 220.00)),   # Fmaj7
    (27.0, (55.00, 82.41, 98.00, 146.83)),     # A7sus (tension)
    (32.3, (73.42, 110.00, 174.61, 220.00)),   # Dm, darker voicing
    (42.2, (98.00, 146.83, 196.00, 233.08)),   # Gm (chase drive)
    (51.8, (73.42, 110.00, 146.83, 174.61)),   # Dm resolve
]
VOICE_GAIN = (0.90, 0.65, 0.50, 0.38)
VOICE_PAN_L = (1.00, 0.85, 0.95, 0.80)
VOICE_PAN_R = (0.85, 1.00, 0.80, 0.95)

# Blackout dip around 32.3 s: (t, multiplier), piecewise linear.
DIP_KEYS = [
    (32.15, 1.00),
    (32.40, 0.07),
    (33.30, 0.10),
    (35.00, 0.55),
    (37.50, 1.00),
]

# Sparse plucks per section: (start, end, count, amplitude).
PLUCK_SECTIONS = [
    (0.8, 5.0, 2, 0.16),
    (5.0, 13.5, 4, 0.18),
    (13.5, 23.2, 4, 0.16),
    (23.2, 27.0, 3, 0.22),
    (27.0, 32.3, 2, 0.18),
    (34.5, 42.2, 3, 0.15),
    (42.2, 51.8, 6, 0.14),
    (51.8, 59.5, 4, 0.20),
    (59.5, 62.0, 1, 0.18),
]
PLUCK_NOTES = (293.66, 349.23, 440.00, 523.25, 587.33, 698.46)  # D minor pent.
PLUCK_WEIGHTS = (3, 3, 3, 2, 2, 1)

CHASE_START = 42.2
CHASE_END = 51.8


def _interp_keys(keys, t, scale):
    """Linear-interpolate a (t, v...) keyframe table at scaled time t."""
    if t <= keys[0][0] * scale:
        return keys[0][1:]
    for i in range(1, len(keys)):
        t1 = keys[i][0] * scale
        if t <= t1:
            t0 = keys[i - 1][0] * scale
            frac = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return tuple(
                a + (b - a) * frac
                for a, b in zip(keys[i - 1][1:], keys[i][1:])
            )
    return keys[-1][1:]


def _dip(t, scale):
    if t < DIP_KEYS[0][0] * scale or t > DIP_KEYS[-1][0] * scale:
        return 1.0
    return _interp_keys(DIP_KEYS, t, scale)[0]


def _chord_freqs(t, scale, glide):
    """Four pad voice frequencies at time t, gliding between chords."""
    idx = 0
    for i, (ct, _) in enumerate(CHORDS):
        if t >= ct * scale:
            idx = i
    cur = CHORDS[idx][1]
    if idx == 0:
        return cur
    since = t - CHORDS[idx][0] * scale
    if since >= glide:
        return cur
    prev = CHORDS[idx - 1][1]
    frac = since / glide
    frac = frac * frac * (3.0 - 2.0 * frac)  # smoothstep
    return tuple(p + (c - p) * frac for p, c in zip(prev, cur))


def _smoothstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def synthesize(duration, sample_rate, seed):
    """Return (left, right) array('f') buffers, peak-normalized."""
    scale = duration / REFERENCE_DURATION
    n = int(round(duration * sample_rate))
    left = array("f", bytes(4 * n))
    right = array("f", bytes(4 * n))

    sine = [math.sin(2.0 * math.pi * i / TABLE_SIZE) for i in range(TABLE_SIZE)]
    rng = random.Random(seed)
    rand = rng.random

    fade_in = min(1.8 * scale, duration / 4.0)
    fade_out = min(3.2 * scale, duration / 4.0)
    glide = min(2.5 * scale, duration / 4.0) or 0.01
    block = 512

    # Oscillator phases (in table-index units) and rain filter state.
    phase = [0.0, 0.0, 0.0, 0.0]
    siren_phase = 0.0
    lp_l = 0.0
    lp_r = 0.0

    rain_gain = pad_gain = siren_gain = master = 0.0
    inc = [0.0, 0.0, 0.0, 0.0]
    siren_inc = 0.0

    for i in range(n):
        if i % block == 0:
            t = i / sample_rate
            rain_i, pad_i, siren_i, master_i = _interp_keys(
                INTENSITY_KEYS, t, scale)
            dip = _dip(t, scale)
            fade = _smoothstep(t / fade_in) if fade_in > 0 else 1.0
            remaining = duration - t
            if remaining < fade_out:
                fade *= _smoothstep(remaining / fade_out)
            master = master_i * dip * fade
            # Slow breathing so the bed never sits perfectly still.
            rain_gain = 0.34 * rain_i * (0.90 + 0.10 * math.sin(
                2.0 * math.pi * t / 11.0))
            pad_gain = 0.16 * pad_i * (0.85 + 0.15 * math.sin(
                2.0 * math.pi * t / 9.0 + 1.3))
            siren_gain = 0.035 * siren_i
            freqs = _chord_freqs(t, scale, glide)
            for v in range(4):
                inc[v] = freqs[v] * TABLE_SIZE / sample_rate
            # Distant siren: slow 620-980 Hz sweep, ~6.5 s period.
            siren_freq = 800.0 + 180.0 * math.sin(2.0 * math.pi * t / 6.5)
            siren_inc = siren_freq * TABLE_SIZE / sample_rate

        # Rain: white noise through a one-pole lowpass, plus a little
        # unfiltered hiss on top. Independent per channel for width.
        x_l = rand() * 2.0 - 1.0
        x_r = rand() * 2.0 - 1.0
        lp_l += 0.12 * (x_l - lp_l)
        lp_r += 0.12 * (x_r - lp_r)
        rain_l = (lp_l * 1.6 + (x_l - lp_l) * 0.18) * rain_gain
        rain_r = (lp_r * 1.6 + (x_r - lp_r) * 0.18) * rain_gain

        pad_l = 0.0
        pad_r = 0.0
        for v in range(4):
            s = sine[int(phase[v]) & TABLE_MASK] * VOICE_GAIN[v]
            pad_l += s * VOICE_PAN_L[v]
            pad_r += s * VOICE_PAN_R[v]
            phase[v] += inc[v]
            if phase[v] >= TABLE_SIZE:
                phase[v] -= TABLE_SIZE * int(phase[v] / TABLE_SIZE)
        pad_l *= pad_gain
        pad_r *= pad_gain

        siren = sine[int(siren_phase) & TABLE_MASK] * siren_gain
        siren_phase += siren_inc
        if siren_phase >= TABLE_SIZE:
            siren_phase -= TABLE_SIZE * int(siren_phase / TABLE_SIZE)

        left[i] = (rain_l + pad_l + siren * 0.8) * master
        right[i] = (rain_r + pad_r + siren) * master

    _add_plucks(left, right, duration, sample_rate, scale, seed, sine)
    _add_heartbeat(left, right, duration, sample_rate, scale, sine)

    peak = 0.0
    for buf in (left, right):
        for v in buf:
            av = -v if v < 0 else v
            if av > peak:
                peak = av
    if peak <= 0.0:
        raise ValueError("synthesized silence; check duration/seed")
    target = 10.0 ** (TARGET_PEAK_DBFS / 20.0)
    gain = target / peak
    for buf in (left, right):
        for i in range(n):
            buf[i] *= gain
    return left, right


def _add_plucks(left, right, duration, sample_rate, scale, seed, sine):
    """Sparse piano-like plucks: composite-harmonic tone, exp decay."""
    rng = random.Random(seed + 1)
    # One-cycle composite wavetable (fundamental + decaying harmonics).
    table = []
    for i in range(TABLE_SIZE):
        ph = 2.0 * math.pi * i / TABLE_SIZE
        table.append(math.sin(ph) + 0.45 * math.sin(2.0 * ph)
                     + 0.15 * math.sin(3.0 * ph))
    norm = 1.0 / 1.6
    table = [v * norm for v in table]

    events = []
    for start, end, count, amp in PLUCK_SECTIONS:
        times = []
        attempts = 0
        while len(times) < count and attempts < 200:
            attempts += 1
            t = rng.uniform(start, end) * scale
            if all(abs(t - u) > 0.9 * scale for u in times):
                times.append(t)
        for t in sorted(times):
            note = rng.choices(PLUCK_NOTES, weights=PLUCK_WEIGHTS)[0]
            pan = rng.uniform(-0.5, 0.5)
            events.append((t, note, amp, pan))

    n = len(left)
    decay_len = int(1.6 * sample_rate)
    for t, freq, amp, pan in events:
        start_i = int(t * sample_rate)
        if start_i >= n:
            continue
        # Section master/dip/fade approximation so plucks sit in the mix.
        _, _, _, master_i = _interp_keys(INTENSITY_KEYS, t, scale)
        gain = amp * master_i * _dip(t, scale)
        fade_out = min(3.2 * scale, duration / 4.0)
        if duration - t < fade_out:
            gain *= _smoothstep((duration - t) / fade_out)
        gain_l = gain * (1.0 - max(0.0, pan))
        gain_r = gain * (1.0 + min(0.0, pan))
        inc = freq * TABLE_SIZE / sample_rate
        phase = 0.0
        env = 1.0
        decay = math.exp(-3.2 / (1.6 * sample_rate))  # ~ -28 dB by 1.6 s
        attack = max(1, int(0.004 * sample_rate))
        for j in range(min(decay_len, n - start_i)):
            a = env * (j / attack if j < attack else 1.0)
            s = table[int(phase) & TABLE_MASK] * a
            left[start_i + j] += s * gain_l
            right[start_i + j] += s * gain_r
            phase += inc
            if phase >= TABLE_SIZE:
                phase -= TABLE_SIZE * int(phase / TABLE_SIZE)
            env *= decay


def _add_heartbeat(left, right, duration, sample_rate, scale, sine):
    """Heartbeat-ish double thump through the chase section only."""
    n = len(left)
    start = CHASE_START * scale
    end = CHASE_END * scale
    interval = 0.62  # ~97 bpm, fixed regardless of test-render scaling
    beat = start + 0.15
    index = 0
    total = max(1, int((end - start) / interval))
    while beat < end:
        ramp = min(1.0, (index + 1) / 2.0, (total - index) / 2.0)
        for offset, freq, amp in ((0.0, 52.0, 0.42), (0.21, 48.0, 0.28)):
            start_i = int((beat + offset) * sample_rate)
            length = int(0.28 * sample_rate)
            inc = freq * TABLE_SIZE / sample_rate
            phase = 0.0
            env = 1.0
            decay = math.exp(-1.0 / (0.07 * sample_rate))
            attack = max(1, int(0.008 * sample_rate))
            for j in range(min(length, n - start_i)):
                a = env * (j / attack if j < attack else 1.0)
                s = sine[int(phase) & TABLE_MASK] * a * amp * ramp
                left[start_i + j] += s
                right[start_i + j] += s
                phase += inc
                if phase >= TABLE_SIZE:
                    phase -= TABLE_SIZE * int(phase / TABLE_SIZE)
                env *= decay
        beat += interval
        index += 1


def write_wav(path, left, right, sample_rate):
    """Write interleaved 16-bit PCM WAV; return (peak_dbfs, rms_dbfs)."""
    frames = array("h")
    append = frames.append
    peak = 0.0
    sumsq = 0.0
    for l_val, r_val in zip(left, right):
        for v in (l_val, r_val):
            av = -v if v < 0 else v
            if av > peak:
                peak = av
            sumsq += v * v
            q = int(round(max(-1.0, min(1.0, v)) * 32767.0))
            append(q)
    count = len(left) * 2
    rms = math.sqrt(sumsq / count) if count else 0.0
    peak_db = 20.0 * math.log10(peak) if peak > 0 else float("-inf")
    rms_db = 20.0 * math.log10(rms) if rms > 0 else float("-inf")

    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with wave.open(path, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(frames.tobytes())
    return peak_db, rms_db


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Synthesize the Part 1 PLACEHOLDER ambient score "
                    "(no voice, no TTS, not publishable).")
    parser.add_argument("--out", required=True, help="output WAV path")
    parser.add_argument("--duration", type=float, default=63.0,
                        help="duration in seconds (default 63.0)")
    parser.add_argument("--sample-rate", type=int, default=48000,
                        help="sample rate in Hz (default 48000)")
    parser.add_argument("--seed", type=int, default=20261231,
                        help="deterministic seed (default 20261231)")
    args = parser.parse_args(argv)

    if not (0.0 < args.duration <= 600.0):
        parser.error("--duration must be in (0, 600]")
    if args.sample_rate < 8000:
        parser.error("--sample-rate must be at least 8000")

    left, right = synthesize(args.duration, args.sample_rate, args.seed)
    peak_db, rms_db = write_wav(args.out, left, right, args.sample_rate)
    print("PLACEHOLDER audio (no voice, not final): %s" % args.out)
    print("duration=%.3fs sample_rate=%d channels=2 seed=%d"
          % (args.duration, args.sample_rate, args.seed))
    print("peak=%.2f dBFS rms=%.2f dBFS" % (peak_db, rms_db))
    return 0


if __name__ == "__main__":
    sys.exit(main())
