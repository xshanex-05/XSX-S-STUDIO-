#!/usr/bin/env python3
"""
XSX Studio Leap 2 -- "The First Light" (8 s, stereo, 48 kHz WAV).

Handmade stop-motion snow-village ambience, synthesised sample by sample
with the Python standard library only. No external files or samples.

  * winter wind: low-passed noise body plus a breathy band-noise whistle,
    shaped into distinct gusts that ease as the village lights come on
  * snow-crunch footsteps, 0.2-3.0 s, alternating left/right: a soft low
    thump under a two-stage crunch of filtered noise and micro-crackles
    (compression, then settling snow)
  * soft felt-piano pad chords and a sparse music-box melody, all in
    F major pentatonic (F G A C D)
  * lantern chimes cascading 4.8-6.8 s, one per window lighting across
    the village, panning left to right and climbing the pentatonic scale
  * warm final F add9 chord at 6.9 s, fading to silence by 8.0 s

Output: output/leap2/leap2-audio.wav next to this script (16-bit PCM).
Run:    python3 leap2_audio.py
"""

import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 48000
DURATION = 8.0
CHANNELS = 2
N = int(SAMPLE_RATE * DURATION)

# Deterministic so every render is identical.
rng = random.Random(20261231)

left = [0.0] * N
right = [0.0] * N


def pan_gains(pan):
    """Constant-power pan law. pan in [-1, 1], -1 = hard left."""
    angle = (pan + 1.0) * math.pi / 4.0
    return math.cos(angle), math.sin(angle)


def smoothstep(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


def envelope(t, dur, attack, release):
    """Raised attack / release envelope, t seconds into the note."""
    if t < attack:
        return smoothstep(t / attack)
    if t > dur - release:
        return smoothstep((dur - t) / release)
    return 1.0


# --------------------------------------------------------------------------
# Felt-piano pad voices
# --------------------------------------------------------------------------

def add_pad_note(freq, start, dur, amp, pan, attack=1.2, release=1.2):
    """One felt pad voice: mellow fundamental, quickly rolled-off
    harmonics, a gently detuned twin, and a slow breathing tremolo.
    Softer and darker than a synth pad, like felt on piano strings."""
    gl, gr = pan_gains(pan)
    i0 = int(start * SAMPLE_RATE)
    i1 = min(N, int((start + dur) * SAMPLE_RATE))
    detune = 1.0 + 3.0 / 1200.0
    lfo_rate = 0.06 + 0.05 * rng.random()
    lfo_phase = rng.random() * math.tau
    w = math.tau * freq / SAMPLE_RATE
    w_det = w * detune
    for i in range(i0, i1):
        t = (i - i0) / SAMPLE_RATE
        env = envelope(t, dur, attack, release)
        if env <= 0.0:
            continue
        breathe = 0.84 + 0.16 * math.sin(math.tau * lfo_rate * t + lfo_phase)
        phase = w * (i - i0)
        voice = (
            math.sin(phase)
            + 0.32 * math.sin(phase * 2.0)
            + 0.08 * math.sin(phase * 3.0)
            + 0.50 * math.sin(w_det * (i - i0))
        ) / 1.90
        s = amp * env * breathe * voice
        left[i] += s * gl
        right[i] += s * gr


def add_pad_chord(notes, start, dur, amp, attack=1.2, release=1.2):
    """notes: list of (freq, pan). Lower notes a touch louder."""
    for idx, (freq, pan) in enumerate(notes):
        weight = 1.0 - 0.10 * idx
        add_pad_note(freq, start, dur, amp * weight, pan, attack, release)


# F major pentatonic: F G A C D. Slow overlapping chords, nothing else.
#   0.0 s  F add9    F3  C4  G4  A4
#   2.3 s  D minor 7 D3  A3  C4  F4
#   4.6 s  C sus     C3  G3  D4  A4   (lifts into the lantern cascade)
#   6.9 s  final F   F2  F3  C4  A4  D5  (see add_final_chord)
add_pad_chord(
    [(174.61, -0.25), (261.63, 0.20), (392.00, -0.35), (440.00, 0.35)],
    start=0.0, dur=3.2, amp=0.095, attack=1.5, release=1.4,
)
add_pad_chord(
    [(146.83, 0.20), (220.00, -0.20), (261.63, 0.35), (349.23, -0.35)],
    start=2.3, dur=3.2, amp=0.090, attack=1.4, release=1.4,
)
add_pad_chord(
    [(130.81, -0.20), (196.00, 0.25), (293.66, -0.30), (440.00, 0.30)],
    start=4.6, dur=2.7, amp=0.085, attack=1.1, release=1.3,
)


def add_final_chord():
    """Warm F add9 landing at 6.9 s as the last window lights: a little
    stronger and brighter than the bed pads, with a low F root for hearth
    warmth, releasing into silence by 8.0 s."""
    add_pad_chord(
        [(87.31, 0.0), (174.61, -0.15), (261.63, 0.15),
         (440.00, -0.30), (587.33, 0.30)],
        start=6.9, dur=1.1, amp=0.120, attack=0.20, release=0.88,
    )


# --------------------------------------------------------------------------
# Music-box / felt-piano plucks
# --------------------------------------------------------------------------

def add_pluck(freq, start, pan, amp=0.05, dur=1.6, decay=3.0,
              brightness=0.30):
    """A single struck note: fast soft attack, exponential decay, and
    harmonics that die away faster than the fundamental. Low brightness
    and slow decay read as felt piano; higher and quicker, music box."""
    gl, gr = pan_gains(pan)
    i0 = int(start * SAMPLE_RATE)
    count = min(int(dur * SAMPLE_RATE), N - i0)
    partials = [(1.0, 1.0, 1.0),
                (2.0, brightness, 1.9),
                (3.0, brightness * 0.35, 3.2),
                (4.01, brightness * 0.12, 5.0)]
    for j in range(count):
        i = i0 + j
        t = j / SAMPLE_RATE
        attack = smoothstep(t / 0.006)
        tone = 0.0
        for ratio, weight, decay_mult in partials:
            tone += weight * math.exp(-t * decay * decay_mult) * math.sin(
                math.tau * freq * ratio * t)
        s = amp * attack * tone / (1.0 + brightness * 1.47)
        left[i] += s * gl
        right[i] += s * gr


# Felt-piano roots under each pad change.
add_pluck(174.61, start=0.05, pan=-0.15, amp=0.070, dur=2.4,
          decay=1.5, brightness=0.22)
add_pluck(146.83, start=2.35, pan=0.15, amp=0.065, dur=2.4,
          decay=1.5, brightness=0.22)
add_pluck(130.81, start=4.65, pan=-0.10, amp=0.060, dur=2.0,
          decay=1.6, brightness=0.22)
add_pluck(174.61, start=6.90, pan=0.0, amp=0.075, dur=1.1,
          decay=2.2, brightness=0.26)

# Sparse music-box melody drifting over the walk, settling down toward
# the first lantern: C6 A5 G5 F5 D5 C5.
for start, freq, pan in [
        (0.70, 1046.50, -0.30),
        (1.55, 880.00, 0.30),
        (2.40, 783.99, -0.20),
        (3.20, 698.46, 0.25),
        (3.95, 587.33, -0.25),
        (4.40, 523.25, 0.10)]:
    add_pluck(freq, start=start, pan=pan, amp=0.042, dur=1.5,
              decay=3.4, brightness=0.38)


# --------------------------------------------------------------------------
# Winter wind gusts (filtered noise)
# --------------------------------------------------------------------------

def gust_level(t):
    """Gust shape over the scene: a cold opening swell, a stronger gust
    mid-walk, one last push just before the lanterns, then calm warmth.
    Sum of soft gaussian swells over a low constant bed."""
    level = 0.32
    for centre, width, height in [(0.9, 0.75, 0.55),
                                  (2.9, 0.85, 0.75),
                                  (4.25, 0.55, 0.45)]:
        level += height * math.exp(-((t - centre) / width) ** 2)
    # After the windows light, the wind drops away.
    if t > 5.2:
        level *= 1.0 - 0.55 * smoothstep((t - 5.2) / 1.6)
    return level


def add_wind():
    """One-pole low-passed noise per ear. A very low cutoff gives the deep
    body of the wind; the difference between faster and slower filter
    states gives a breathy whistle band that only speaks up inside a
    gust (gain follows gust squared), like wind around eaves."""
    body_l = body_r = fast_l = fast_r = 0.0
    a_body = 0.010    # deep, lowpass-ish
    a_fast = 0.075    # whistle band upper edge
    for i in range(N):
        t = i / SAMPLE_RATE
        fade_in = smoothstep(t / 0.6)
        gust = gust_level(t)
        whistle_gain = 0.35 * gust * gust

        noise_l = rng.uniform(-1.0, 1.0)
        noise_r = rng.uniform(-1.0, 1.0)
        body_l += a_body * (noise_l - body_l)
        body_r += a_body * (noise_r - body_r)
        fast_l += a_fast * (noise_l - fast_l)
        fast_r += a_fast * (noise_r - fast_r)

        wind_l = body_l * 1.70 * gust + (fast_l - body_l) * whistle_gain
        wind_r = body_r * 1.70 * gust + (fast_r - body_r) * whistle_gain
        left[i] += 0.17 * fade_in * wind_l
        right[i] += 0.17 * fade_in * wind_r


# --------------------------------------------------------------------------
# Snow-crunch footsteps, 0.2-3.0 s
# --------------------------------------------------------------------------

def add_footstep(start, pan, amp=0.10):
    """One step in fresh snow: a soft low thump (70 -> 45 Hz) under a
    two-stage crunch. Stage one is the bright compression crunch as the
    boot sinks; stage two is a quieter, duller settling as weight rolls
    over. A handful of tiny noise crackles ride on top, like ice crystals
    snapping. Brighter and longer than a forest-floor step."""
    gl, gr = pan_gains(pan)
    i0 = int(start * SAMPLE_RATE)

    # Thump.
    dur = 0.18
    count = int(dur * SAMPLE_RATE)
    phase = 0.0
    for j in range(count):
        i = i0 + j
        if i >= N:
            break
        t = j / SAMPLE_RATE
        freq = 45.0 + 25.0 * math.exp(-t * 26.0)
        phase += math.tau * freq / SAMPLE_RATE
        env = math.exp(-t * 20.0) * smoothstep(t / 0.008)
        s = amp * 0.8 * env * math.sin(phase)
        left[i] += s * gl
        right[i] += s * gr

    # Crunch: noise split into a bright band (raw minus low-passed) for
    # the compression squeak-crunch and the low-passed body beneath it.
    dur = 0.24
    count = int(dur * SAMPLE_RATE)
    state = 0.0
    # Micro-crackle burst times/amplitudes for this step (deterministic).
    crackles = [(rng.uniform(0.0, 0.13), rng.uniform(0.4, 1.0))
                for _ in range(6)]
    for j in range(count):
        i = i0 + j
        if i >= N:
            break
        t = j / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        state += 0.22 * (noise - state)
        bright = noise - state
        # Stage envelopes: sharp compression, then a softer settle bump.
        compress = math.exp(-t * 30.0) * smoothstep(t / 0.005)
        settle = 0.45 * math.exp(-((t - 0.13) / 0.05) ** 2)
        crackle = 0.0
        for c_start, c_amp in crackles:
            ct = t - c_start
            if 0.0 <= ct < 0.012:
                crackle += c_amp * math.exp(-ct * 420.0) * bright
        s = amp * (0.85 * compress * (bright * 0.75 + state * 1.6)
                   + settle * state * 1.6
                   + 0.35 * crackle)
        left[i] += s * gl
        right[i] += s * gr


# A gentle walking pace through snow, alternating feet, steps drawing
# toward centre and softening as they arrive at the village at 3.0 s.
for step_idx, step_time in enumerate(
        [0.2, 0.6, 1.0, 1.4, 1.8, 2.2, 2.6, 3.0]):
    side = -1.0 if step_idx % 2 == 0 else 1.0
    pan = side * (0.38 - 0.025 * step_idx)
    amp = 0.105 - 0.006 * step_idx
    add_footstep(step_time, pan, amp=amp)


# --------------------------------------------------------------------------
# Lantern chimes, 4.8-6.8 s: windows lighting one by one
# --------------------------------------------------------------------------

def add_chime(freq, start, pan, amp=0.09):
    """Small glass lantern bell: fundamental plus inharmonic partials
    (x2.76, x5.40) decaying faster than the fundamental, a soft octave
    shimmer, and a faint strike tick of filtered noise at the attack,
    like a match catching before the glow."""
    gl, gr = pan_gains(pan)
    dur = 1.30
    i0 = int(start * SAMPLE_RATE)
    count = min(int(dur * SAMPLE_RATE), N - i0)
    partials = [(1.0, 1.0, 2.6), (2.0, 0.30, 4.8),
                (2.76, 0.20, 8.0), (5.40, 0.07, 15.0)]
    state = 0.0
    for j in range(count):
        i = i0 + j
        t = j / SAMPLE_RATE
        attack = smoothstep(t / 0.004)
        tone = 0.0
        for ratio, weight, decay in partials:
            tone += weight * math.exp(-t * decay) * math.sin(
                math.tau * freq * ratio * t)
        # Strike tick: 25 ms of bright noise, gone almost at once.
        noise = rng.uniform(-1.0, 1.0)
        state += 0.30 * (noise - state)
        tick = 0.10 * math.exp(-t * 160.0) * (noise - state)
        s = amp * (attack * tone / 1.42 + tick)
        left[i] += s * gl
        right[i] += s * gr


# Nine windows light across the village, left to right, climbing the
# F pentatonic scale (F5 G5 A5 C6 D6 F6, then settling G6 A6 F6 as the
# last, largest window glows). Spacing tightens slightly as the cascade
# gathers, then the final chime lands just before the warm chord.
lanterns = [
    (4.80, 698.46, -0.70),
    (5.08, 783.99, -0.52),
    (5.34, 880.00, -0.35),
    (5.58, 1046.50, -0.18),
    (5.80, 1174.66, 0.00),
    (6.02, 1396.91, 0.18),
    (6.24, 1567.98, 0.38),
    (6.48, 1760.00, 0.58),
    (6.80, 1396.91, 0.35),
]
for idx, (start, freq, pan) in enumerate(lanterns):
    amp = 0.085 + 0.004 * idx if idx < 8 else 0.105
    add_chime(freq, start=start, pan=pan, amp=amp)


# --------------------------------------------------------------------------
# Final chord, master fade, normalise, write
# --------------------------------------------------------------------------

add_wind()
add_final_chord()


def master_and_write():
    # Tiny fade-in (anti-click) and a gentle fade-out over the last 0.4 s
    # so the final chord rings, then settles into true silence.
    fade_in = int(0.03 * SAMPLE_RATE)
    fade_out = int(0.40 * SAMPLE_RATE)
    for i in range(fade_in):
        g = smoothstep(i / fade_in)
        left[i] *= g
        right[i] *= g
    for j in range(fade_out):
        i = N - fade_out + j
        g = smoothstep(1.0 - j / fade_out)
        left[i] *= g
        right[i] *= g

    peak = max(max(abs(v) for v in left), max(abs(v) for v in right))
    target_peak = 0.82  # about -1.7 dBFS: warm, with headroom
    gain = target_peak / peak if peak > 0.0 else 1.0

    frames = bytearray()
    pack = struct.Struct("<hh").pack
    for i in range(N):
        l = max(-1.0, min(1.0, left[i] * gain))
        r = max(-1.0, min(1.0, right[i] * gain))
        frames += pack(int(round(l * 32767)), int(round(r * 32767)))

    out_path = (Path(__file__).resolve().parent
                / "output" / "leap2" / "leap2-audio.wav")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(2)  # 16-bit PCM
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(bytes(frames))

    rms = math.sqrt(
        (sum(v * v for v in left) + sum(v * v for v in right)) / (2 * N)
    ) * gain
    print(f"wrote {out_path}")
    print(f"duration {DURATION:.3f}s  sample_rate {SAMPLE_RATE}  "
          f"channels {CHANNELS}  frames {N}")
    print(f"peak {target_peak:.3f} ({20 * math.log10(target_peak):.2f} dBFS)  "
          f"rms {rms:.4f} ({20 * math.log10(rms):.2f} dBFS)  "
          f"pre-normalise peak {peak:.3f}")


if __name__ == "__main__":
    master_and_write()
