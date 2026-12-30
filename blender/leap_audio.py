#!/usr/bin/env python3
"""
Leap Seedkeeper -- handmade forest ambience (8 s, stereo, 48 kHz WAV).

Pure Python standard library only; no external files, samples, or assets.
Everything is synthesised sample by sample:

  * soft warm pad chords in C major pentatonic (C D E G A)
  * gentle wind: one-pole low-passed noise with slow gust modulation,
    plus a faint leaf-rustle band derived from two filter states
  * occasional bird chirps: short frequency-swept syllables, panned
  * soft footsteps from 0.2 s to 2.6 s: low thump + filtered-noise crunch,
    alternating left/right
  * seed chime arpeggio at 5.6 s (the sprout): inharmonic bell partials
    climbing C5-E5-G5-A5-C6, panning left to right
  * warm final chord at 7.0 s, fading out to silence by 8.0 s

Output: output/leap/leap-audio.wav next to this script (16-bit PCM).
Run:    python3 leap_audio.py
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
rng = random.Random(20261230)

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
# Warm pad voices
# --------------------------------------------------------------------------

def add_pad_note(freq, start, dur, amp, pan, attack=1.1, release=1.1):
    """One pad voice: fundamental + rolled-off harmonics, a gently detuned
    second oscillator for warmth, and a slow breathing tremolo."""
    gl, gr = pan_gains(pan)
    i0 = int(start * SAMPLE_RATE)
    i1 = min(N, int((start + dur) * SAMPLE_RATE))
    detune = 1.0 + 4.0 / 1200.0          # +4 cents-ish, in ratio terms
    lfo_rate = 0.07 + 0.05 * rng.random()  # 0.07-0.12 Hz breathing
    lfo_phase = rng.random() * math.tau
    w = math.tau * freq / SAMPLE_RATE
    w_det = w * detune
    for i in range(i0, i1):
        t = (i - i0) / SAMPLE_RATE
        env = envelope(t, dur, attack, release)
        if env <= 0.0:
            continue
        breathe = 0.82 + 0.18 * math.sin(math.tau * lfo_rate * t + lfo_phase)
        phase = w * (i - i0)
        voice = (
            math.sin(phase)
            + 0.45 * math.sin(phase * 2.0)       # octave, softer
            + 0.14 * math.sin(phase * 3.0)       # fifth above that, faint
            + 0.55 * math.sin(w_det * (i - i0))  # detuned twin
        ) / 2.14
        s = amp * env * breathe * voice
        left[i] += s * gl
        right[i] += s * gr


def add_pad_chord(notes, start, dur, amp, attack=1.1, release=1.1):
    """notes: list of (freq, pan). Lower notes a touch louder."""
    for idx, (freq, pan) in enumerate(notes):
        weight = 1.0 - 0.10 * idx
        add_pad_note(freq, start, dur, amp * weight, pan, attack, release)


# C major pentatonic: C D E G A. Slow overlapping chords, no F/B anywhere.
#   0.0 s  C add6      C3  G3  E4  A4
#   2.4 s  A minor 7   A2  E3  C4  G4
#   4.8 s  D sus       D3  A3  E4  G4   (lifts toward the sprout)
#   7.0 s  final C     C3  G3  E4  A4  C5  (see add_final_chord)
add_pad_chord(
    [(130.81, -0.25), (196.00, 0.20), (329.63, -0.35), (440.00, 0.35)],
    start=0.0, dur=3.4, amp=0.105, attack=1.4, release=1.4,
)
add_pad_chord(
    [(110.00, 0.20), (164.81, -0.20), (261.63, 0.35), (392.00, -0.35)],
    start=2.4, dur=3.4, amp=0.100, attack=1.4, release=1.4,
)
add_pad_chord(
    [(146.83, -0.20), (220.00, 0.25), (329.63, -0.30), (392.00, 0.30)],
    start=4.8, dur=2.8, amp=0.095, attack=1.2, release=1.3,
)


def add_final_chord():
    """Warm C-major landing at 7.0 s: a little stronger and brighter than
    the bed pads, then a long release into silence by 8.0 s."""
    add_pad_chord(
        [(130.81, -0.15), (196.00, 0.15), (329.63, -0.30),
         (440.00, 0.30), (523.25, 0.0)],
        start=7.0, dur=1.0, amp=0.130, attack=0.22, release=0.85,
    )


# --------------------------------------------------------------------------
# Wind + leaf rustle (filtered noise)
# --------------------------------------------------------------------------

def add_wind():
    """One-pole low-passed noise per ear. A very low cutoff gives the deep
    body of the wind; the difference between a faster and a slower filter
    state gives a soft high rustle band, like leaves. Slow summed-sine
    gusts keep it breathing rather than constant."""
    # Filter states: body (slow) and rustle (faster) for each channel.
    body_l = body_r = fast_l = fast_r = 0.0
    a_body = 0.012    # deep, lowpass-ish
    a_fast = 0.10     # rustle band upper edge
    for i in range(N):
        t = i / SAMPLE_RATE
        # Fade the whole forest in over the first 0.5 s.
        fade_in = smoothstep(t / 0.5)
        # Gusts: two slow incommensurate sines, always positive.
        gust = 0.55 + 0.28 * math.sin(math.tau * 0.11 * t + 1.3) \
                    + 0.17 * math.sin(math.tau * 0.043 * t + 4.0)
        gust = max(0.15, gust)
        # Rustle follows its own, slightly quicker swell.
        rustle_gain = 0.5 + 0.5 * math.sin(math.tau * 0.23 * t + 0.6)

        noise_l = rng.uniform(-1.0, 1.0)
        noise_r = rng.uniform(-1.0, 1.0)
        body_l += a_body * (noise_l - body_l)
        body_r += a_body * (noise_r - body_r)
        fast_l += a_fast * (noise_l - fast_l)
        fast_r += a_fast * (noise_r - fast_r)

        # Body state is small in amplitude after such a low cutoff; the
        # gains below bring it to a gentle, audible level.
        wind_l = body_l * 1.55 * gust + (fast_l - body_l) * 0.10 * rustle_gain
        wind_r = body_r * 1.55 * gust + (fast_r - body_r) * 0.10 * rustle_gain
        left[i] += 0.16 * fade_in * wind_l
        right[i] += 0.16 * fade_in * wind_r


# --------------------------------------------------------------------------
# Bird chirps
# --------------------------------------------------------------------------

def add_chirp(start, base_freq, pan, syllables=3, amp=0.032):
    """A few short swept syllables. Phase is integrated so the frequency
    glide (up then down inside each syllable) stays click-free."""
    gl, gr = pan_gains(pan)
    syllable_dur = 0.11
    gap = 0.055
    phase = 0.0
    for s_idx in range(syllables):
        s_start = start + s_idx * (syllable_dur + gap)
        # Each syllable a little higher, like a bird answering itself.
        f0 = base_freq * (1.0 + 0.06 * s_idx)
        i0 = int(s_start * SAMPLE_RATE)
        count = int(syllable_dur * SAMPLE_RATE)
        for j in range(count):
            i = i0 + j
            if i >= N:
                break
            u = j / count
            freq = f0 * (1.0 + 0.28 * math.sin(math.pi * u) - 0.12 * u)
            phase += math.tau * freq / SAMPLE_RATE
            env = math.sin(math.pi * u) ** 2
            tone = math.sin(phase) + 0.18 * math.sin(phase * 2.0)
            s = amp * env * tone / 1.18
            left[i] += s * gl
            right[i] += s * gr


# Occasional, sparse, and kept clear of the 5.6 s sprout chime.
add_chirp(0.95, 3400.0, pan=-0.55, syllables=3)
add_chirp(2.05, 2950.0, pan=0.60, syllables=2, amp=0.027)
add_chirp(3.35, 3650.0, pan=0.35, syllables=3, amp=0.030)
add_chirp(4.45, 3100.0, pan=-0.65, syllables=2, amp=0.025)
add_chirp(6.45, 3500.0, pan=0.55, syllables=2, amp=0.024)


# --------------------------------------------------------------------------
# Soft footsteps, 0.2-2.6 s
# --------------------------------------------------------------------------

def add_footstep(start, pan, amp=0.10):
    """Soft step on forest floor: a low sine thump whose pitch falls
    95 -> 55 Hz, plus a short low-passed noise crunch (twigs/leaves)."""
    gl, gr = pan_gains(pan)
    i0 = int(start * SAMPLE_RATE)

    # Thump.
    dur = 0.16
    count = int(dur * SAMPLE_RATE)
    phase = 0.0
    for j in range(count):
        i = i0 + j
        if i >= N:
            break
        t = j / SAMPLE_RATE
        freq = 55.0 + 40.0 * math.exp(-t * 28.0)
        phase += math.tau * freq / SAMPLE_RATE
        env = math.exp(-t * 22.0) * smoothstep(t / 0.006)
        s = amp * env * math.sin(phase)
        left[i] += s * gl
        right[i] += s * gr

    # Crunch: noise through a one-pole low-pass, quick attack, fast decay.
    dur = 0.10
    count = int(dur * SAMPLE_RATE)
    state = 0.0
    for j in range(count):
        i = i0 + j
        if i >= N:
            break
        t = j / SAMPLE_RATE
        state += 0.16 * (rng.uniform(-1.0, 1.0) - state)
        env = math.exp(-t * 45.0) * smoothstep(t / 0.004)
        s = amp * 0.55 * env * state * 2.2
        left[i] += s * gl
        right[i] += s * gr


# A gentle walking pace, alternating feet, easing off as they arrive.
for step_idx, step_time in enumerate(
        [0.2, 0.6, 1.0, 1.4, 1.8, 2.2, 2.6]):
    pan = -0.28 if step_idx % 2 == 0 else 0.28
    amp = 0.10 - 0.005 * step_idx
    add_footstep(step_time, pan, amp=amp)


# --------------------------------------------------------------------------
# Seed chime arpeggio at the sprout (5.6 s)
# --------------------------------------------------------------------------

def add_chime(freq, start, pan, amp=0.11):
    """Small bell: fundamental plus inharmonic partials (x2.99, x5.40)
    that decay faster than the fundamental, with a soft octave shimmer."""
    gl, gr = pan_gains(pan)
    dur = 1.15
    i0 = int(start * SAMPLE_RATE)
    count = min(int(dur * SAMPLE_RATE), N - i0)
    partials = [(1.0, 1.0, 3.2), (2.0, 0.32, 5.5),
                (2.99, 0.22, 9.0), (5.40, 0.08, 16.0)]
    for j in range(count):
        i = i0 + j
        t = j / SAMPLE_RATE
        attack = smoothstep(t / 0.004)
        tone = 0.0
        for ratio, weight, decay in partials:
            tone += weight * math.exp(-t * decay) * math.sin(
                math.tau * freq * ratio * t)
        s = amp * attack * tone / 1.45
        left[i] += s * gl
        right[i] += s * gr


# C5 E5 G5 A5 C6 climbing as the sprout opens, panning left to right.
for idx, freq in enumerate([523.25, 659.25, 783.99, 880.00, 1046.50]):
    add_chime(freq, start=5.6 + idx * 0.11,
              pan=-0.45 + idx * 0.225, amp=0.100 - idx * 0.007)


# --------------------------------------------------------------------------
# Final chord, master fade, normalise, write
# --------------------------------------------------------------------------

add_wind()
add_final_chord()


def master_and_write():
    # Tiny fade-in (anti-click) and a gentle fade-out over the last 0.35 s
    # so the final chord rings, then settles into true silence.
    fade_in = int(0.03 * SAMPLE_RATE)
    fade_out = int(0.35 * SAMPLE_RATE)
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

    out_path = Path(__file__).resolve().parent / "output" / "leap" / "leap-audio.wav"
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
