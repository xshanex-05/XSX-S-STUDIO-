#!/usr/bin/env python3
"""XSX Leap 3 -- The Day Keeper score (8s, stereo 48kHz, synthesized).

One day in sound: dawn birds + soft pad, golden wind + footsteps,
dusk lantern chime, night crickets + music-box. No external samples.
Output: output/leap3/leap3-audio.wav
"""
import math, os
import numpy as np
import wave

SR, DUR = 48000, 8.0
N = int(SR * DUR)
t = np.arange(N) / SR
rng = np.random.default_rng(20261230)
L = np.zeros(N); R = np.zeros(N)

def add(sig, pan=0.0):
    global L, R
    L += sig * (1 - max(0.0, pan)) * 0.9
    R += sig * (1 - max(0.0, -pan)) * 0.9

def env(a, b, attack=0.4, release=0.6):
    e = np.clip((t - a) / attack, 0, 1) * np.clip((b - t) / release, 0, 1)
    return e * e * (3 - 2 * e)

def tone(freq, a, b, amp=0.12, decay=None):
    seg = (t >= a) & (t < b)
    sig = np.zeros(N)
    tt = t[seg] - a
    e = np.exp(-tt / decay) if decay else env(a, b)[seg]
    sig[seg] = np.sin(2 * math.pi * freq * tt) * e * amp
    sig[seg] += np.sin(4 * math.pi * freq * tt) * e * amp * 0.25
    return sig

# pad chords: dawn F, golden C, dusk Dm, night F add9 (Hz)
chords = [(0.0, 2.6, [174.61, 220.0, 261.63]),
          (2.4, 5.0, [196.0, 261.63, 329.63]),
          (4.8, 6.8, [146.83, 220.0, 293.66]),
          (6.6, 8.0, [174.61, 220.0, 261.63, 392.0])]
for a, b, freqs in chords:
    for f in freqs:
        add(tone(f, a, b, amp=0.045), pan=-0.15)
        add(tone(f * 2, a, b, amp=0.012), pan=0.15)

# wind: filtered noise, gusts through the day, easing at night
noise = rng.normal(0, 1, N)
kernel = np.exp(-np.arange(2400) / 700.0); kernel /= kernel.sum()
wind = np.convolve(noise, kernel, mode="same") * 2.4
gust = 0.55 + 0.45 * np.sin(t * 0.9) * np.sin(t * 0.37 + 1.0)
add(wind * gust * env(0, 8, 0.8, 1.2) * 0.10, pan=0.1)

# dawn birds: little chirps 0.3-2.4s
for i in range(9):
    a = 0.3 + i * 0.24 + rng.uniform(-0.05, 0.05)
    f0 = rng.uniform(2400, 3400)
    seg = (t >= a) & (t < a + 0.16)
    tt = t[seg] - a
    sig = np.zeros(N)
    sig[seg] = np.sin(2 * math.pi * (f0 + 700 * np.sin(tt * 55)) * tt) \
        * np.exp(-tt / 0.05) * 0.035
    add(sig, pan=rng.uniform(-0.6, 0.6))

# footsteps on grass/stone while she walks in (0.2-2.3s)
for i in range(8):
    a = 0.25 + i * 0.27
    seg = (t >= a) & (t < a + 0.12)
    tt = t[seg] - a
    sig = np.zeros(N)
    sig[seg] = (rng.normal(0, 1, seg.sum()) * np.exp(-tt / 0.03) * 0.05
                + np.sin(2 * math.pi * 82 * tt) * np.exp(-tt / 0.05) * 0.06)
    add(sig, pan=-0.3 if i % 2 else 0.3)

# lantern chime at dusk raise + answering sparkles
for i, f in enumerate([1046.5, 1318.5, 1568.0, 2093.0]):
    add(tone(f, 4.9 + i * 0.22, 7.2, amp=0.055, decay=0.9),
        pan=-0.3 + i * 0.2)

# night crickets + music box
for i in range(26):
    a = 6.2 + rng.uniform(0, 1.6)
    seg = (t >= a) & (t < a + 0.07)
    tt = t[seg] - a
    sig = np.zeros(N)
    sig[seg] = np.sin(2 * math.pi * 4200 * tt) * np.exp(-tt / 0.02) * 0.012
    add(sig, pan=rng.uniform(-0.8, 0.8))
for i, f in enumerate([698.46, 880.0, 1046.5, 880.0]):
    add(tone(f, 6.7 + i * 0.3, 8.0, amp=0.04, decay=0.7), pan=0.1)

# master: gentle fade, soft clip, write 16-bit stereo
fade = env(0, 8, 0.05, 0.35)
L = np.tanh(L * fade * 1.15) * 0.82
R = np.tanh(R * fade * 1.15) * 0.82
pcm = np.stack([L, R], axis=1)
pcm = (np.clip(pcm, -1, 1) * 32767).astype(np.int16)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "output", "leap3", "leap3-audio.wav")
os.makedirs(os.path.dirname(out), exist_ok=True)
with wave.open(out, "wb") as wf:
    wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
    wf.writeframes(pcm.tobytes())
print("WROTE", out)
