"""Synthesized score for The Night Ferry (12s, stereo WAV).

Music-box in A minor pentatonic over soft water noise, pole
splashes on the stroke cycle, a chime arpeggio at the star
release (8.15s), gentle limiter. Deterministic, stdlib only.
Synthesized sound is NOT ear-verified; label it as such.

Usage: python3 scripts/ferry_audio.py --out score.wav
"""
import argparse
import math
import random
import struct
import wave

SR = 48000
DUR = 12.0
NOTES = {"A3": 220.0, "C4": 261.63, "D4": 293.66, "E4": 329.63,
         "G4": 392.0, "A4": 440.0, "C5": 523.25, "E5": 659.25,
         "G5": 783.99, "A5": 880.0, "C6": 1046.5}
MELODY = [(0.0, "A4"), (0.6, "C5"), (1.2, "E5"), (1.8, "C5"),
          (2.4, "A4"), (3.0, "G4"), (3.6, "E4"), (4.2, "A4"),
          (4.8, "C5"), (5.4, "E5"), (6.0, "G5"), (6.6, "E5"),
          (7.2, "C5"), (7.8, "A4"), (8.4, "E5"), (9.0, "G5"),
          (9.6, "A5"), (10.2, "G5"), (10.8, "E5"),
          (11.4, "C5")]
PAD = [(0.0, "A3"), (4.0, "C4"), (8.0, "E4")]
CHIME = [(8.15, "C6"), (8.45, "A5"), (8.75, "G5"), (9.1, "E5")]


def render():
    n = int(SR * DUR)
    left = [0.0] * n
    right = [0.0] * n
    rng = random.Random(7)

    def add_note(t0, freq, amp, decay, pan=0.0):
        start = int(t0 * SR)
        for i in range(int(decay * SR)):
            idx = start + i
            if idx >= n:
                break
            t = i / SR
            env = math.exp(-3.0 * t / decay) * min(1.0, t * 90)
            v = amp * env * (math.sin(2 * math.pi * freq * t)
                             + 0.32 * math.sin(4 * math.pi * freq * t)
                             + 0.10 * math.sin(6 * math.pi * freq * t))
            left[idx] += v * (1 - max(pan, 0) * 0.6)
            right[idx] += v * (1 + min(pan, 0) * 0.6)

    for i, (t0, name) in enumerate(MELODY):
        add_note(t0, NOTES[name], 0.19, 1.15,
                 pan=0.25 if i % 2 else -0.25)
    for t0, name in PAD:
        add_note(t0, NOTES[name] / 2, 0.10, 4.4)
        add_note(t0, NOTES[name] * 0.75, 0.05, 4.4)
    for t0, name in CHIME:
        add_note(t0, NOTES[name], 0.16, 1.7, pan=0.2)
    # water: filtered noise swell + pole splashes every 2.4s
    lp = 0.0
    for i in range(n):
        t = i / SR
        white = rng.uniform(-1, 1)
        lp += 0.04 * (white - lp)
        swell = 0.05 + 0.025 * math.sin(2 * math.pi * t / 3.1)
        left[i] += lp * swell
        right[i] += lp * swell * 0.92
    for t0 in (0.6, 3.0, 5.4, 7.8):
        start = int(t0 * SR)
        for i in range(int(0.5 * SR)):
            idx = start + i
            if idx >= n:
                break
            t = i / SR
            env = math.exp(-7 * t) * min(1.0, t * 60)
            v = 0.10 * env * rng.uniform(-1, 1)
            left[idx] += v
            right[idx] += v * 0.9
    # gentle limiter + fade
    peak = max(max(abs(v) for v in left),
               max(abs(v) for v in right), 1e-9)
    gain = min(1.0, 0.82 / peak)
    frames = bytearray()
    for i in range(n):
        fade = min(1.0, i / (0.4 * SR),
                   (n - i) / (0.8 * SR))
        for ch in (left, right):
            v = max(-1.0, min(1.0, ch[i] * gain * fade))
            frames += struct.pack("<h", int(v * 32767))
    return bytes(frames)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with wave.open(a.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(render())
    print("WROTE", a.out)


if __name__ == "__main__":
    main()
