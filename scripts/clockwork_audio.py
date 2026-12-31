"""Synthesized score for The Clockwork Garden (16s, stereo WAV).

Music-box arpeggio in C major pentatonic, soft pad, water noise
during pump flow (9-12.3s), bloom chime arpeggio (12.8-14.5s),
gentle master limiter.  Deterministic, stdlib only.  Synthesized
sound is NOT ear-verified; label it as such wherever shipped.

Usage: python3 scripts/clockwork_audio.py --out score.wav
"""
import argparse
import math
import random
import struct
import wave

SR = 48000
DUR = 16.0
NOTES = {"C4": 261.63, "D4": 293.66, "E4": 329.63, "G4": 392.0,
         "A4": 440.0, "C5": 523.25, "D5": 587.33, "E5": 659.25,
         "G5": 783.99, "A5": 880.0, "C6": 1046.5}
MELODY = [(0.0, "E4"), (0.5, "G4"), (1.0, "A4"), (1.5, "G4"),
          (2.0, "E4"), (2.5, "D4"), (3.0, "C4"), (3.5, "D4"),
          (4.0, "E4"), (4.5, "G4"), (5.0, "C5"), (5.5, "A4"),
          (6.0, "G4"), (6.5, "E4"), (7.0, "D4"), (7.5, "E4"),
          (8.0, "G4"), (8.5, "A4"), (9.0, "C5"), (9.5, "D5"),
          (10.0, "E5"), (10.5, "D5"), (11.0, "C5"), (11.5, "A4"),
          (12.0, "G4"), (12.5, "A4"), (13.0, "C5"), (13.5, "E5"),
          (14.0, "G5"), (14.5, "E5"), (15.0, "C5")]
PAD = [(0.0, "C4"), (4.0, "A4"), (8.0, "G4"), (12.0, "C5")]
CHIME = [(12.8, "C6"), (13.1, "A5"), (13.4, "G5"), (13.8, "E5")]


def render():
    n = int(SR * DUR)
    left = [0.0] * n
    right = [0.0] * n

    def add_note(t0, freq, amp, decay, pan=0.0):
        start = int(t0 * SR)
        length = int(decay * SR)
        for i in range(length):
            idx = start + i
            if idx >= n:
                break
            t = i / SR
            env = math.exp(-3.2 * t / decay) * min(1.0, t * 90)
            v = amp * env * (math.sin(2 * math.pi * freq * t)
                             + 0.35 * math.sin(4 * math.pi * freq * t)
                             + 0.12 * math.sin(6 * math.pi * freq * t))
            left[idx] += v * (1 - max(pan, 0) * 0.6)
            right[idx] += v * (1 + min(pan, 0) * 0.6)

    for i, (t0, name) in enumerate(MELODY):
        add_note(t0, NOTES[name], 0.20, 1.1,
                 pan=0.25 if i % 2 else -0.25)
    for t0, name in PAD:
        add_note(t0, NOTES[name] / 2, 0.10, 4.2)
        add_note(t0, NOTES[name] * 0.75, 0.05, 4.2)
    for t0, name in CHIME:
        add_note(t0, NOTES[name], 0.16, 1.6, pan=0.2)
    # crank clicks 8.55-11.9 (3 turns, 8 clicks/turn)
    for k in range(24):
        add_note(8.55 + k * (3.35 / 24), 1800 + (k % 3) * 300,
                 0.05, 0.06, pan=-0.4)
    # water noise 9.0-12.3, lowpassed by one-pole filter
    rng = random.Random(7)
    lp = 0.0
    for i in range(n):
        t = i / SR
        if 9.0 <= t <= 12.3:
            env = min(1.0, (t - 9.0) / 0.6, (12.3 - t) / 0.7)
            lp += 0.08 * (rng.uniform(-1, 1) - lp)
            v = lp * 0.55 * max(env, 0.0)
            left[i] += v
            right[i] += v * 0.9
    # master: soft clip + fade
    out = bytearray()
    for i in range(n):
        fade = min(1.0, i / (0.05 * SR), (n - i) / (0.4 * SR))
        for ch in (left[i], right[i]):
            v = math.tanh(ch * 1.15) * 0.82 * fade
            out += struct.pack("<h", int(max(-1, min(1, v)) * 32767))
    return bytes(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    with wave.open(a.out, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(render())
    print("AUDIO_DONE", a.out, DUR, "s (synthesized, not "
          "ear-verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
