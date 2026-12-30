"""Head motion (Phase 5, animation v3): the head leads, the body
follows.

While walking the head stays comparatively stable in space -- small
counter-bob against the body, a slow scan between three-quarter and
near-profile as he checks the street, and blinks at irregular
intervals.  During the envelope action the gaze drops to the pocket:
pitch leads, yaw follows, roll settles last (a head does not rotate
on all axes at once).

Yaw feeds the Phase 1 face rig directly (0 front .. 1 profile).

v3 fixes vs the original:
  * Blinks never stop.  The old train ended at t=11.1s -- after
    that the character stared forever.  Blinks are now a seeded,
    irregular train (2.1-4.8s gaps, occasional double) that runs
    for any t, with an asymmetric lid shape (close fast, open slow).
  * Scan dwells at its extremes (shaped sine) instead of sweeping
    at constant rate like a radar.
  * Counter-rotation against the shoulders and a phase-lagged
    counter-bob, so the head reads stabilised, not glued on.
  * Breathing micro-pitch when standing; roll toward the pocket
    when gaze drops.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from character.skeleton import clamp, lerp, smoothstep


@dataclass
class HeadState:
    yaw: float = 0.80          # face-rig yaw
    pitch_deg: float = 0.0     # + looks down (sprite rotation)
    bob: float = 0.0           # extra y offset, head units
    sway: float = 0.0          # extra x offset
    blink: float = 0.0         # 0 open .. 1 closed
    gaze_down: float = 0.0     # 0 street ahead .. 1 pocket
    expression: str = "determined"   # face-rig preset (Phase 6 beats)
    roll_deg: float = 0.0      # v3: head tilt, + toward his left
    breath: float = 0.0        # v3: 0 exhaled .. 1 inhaled


# ---------------------------------------------------------------- blinks
def _blink_starts(upto):
    """Deterministic irregular blink starts up to time `upto`.

    Seeded LCG gaps 2.1..4.8s; ~1 in 5 blinks is a double (second
    closure 0.38s later).  First blink kept near the original 1.35s
    so existing proof timings still read the same."""
    starts = [1.35]
    seed = 0x2F6E2B1
    t = 1.35
    while t < upto:
        seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
        gap = 2.1 + 2.7 * (seed / 0x7FFFFFFF)
        t += gap
        starts.append(t)
        seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
        if seed / 0x7FFFFFFF < 0.20:
            starts.append(t + 0.38)
            t += 0.38
    return starts


def blink_at(t):
    """Blink closure 0..1 at time t.  Asymmetric: lids close in
    ~35% of the 0.24s blink and reopen over the remaining 65% --
    a symmetric sine blink reads as a slow squeeze."""
    for start in _blink_starts(t):
        dt = t - start
        if 0.0 <= dt <= 0.24:
            f = dt / 0.24
            if f < 0.35:
                return math.sin(f / 0.35 * math.pi / 2) ** 1.3
            return math.cos((f - 0.35) / 0.65 * math.pi / 2) ** 1.1
    return 0.0


def breath_at(t, period=4.3):
    """Breath phase 0 exhaled .. 1 inhaled.  Inhale takes ~38% of
    the cycle, exhale the rest with a pause at the bottom -- a sine
    breath is a metronome, this is a chest."""
    f = (t / period) % 1.0
    if f < 0.38:
        return smoothstep(f / 0.38)
    if f < 0.88:
        return 1.0 - smoothstep((f - 0.38) / 0.50)
    return 0.0


def _dwell_sine(x, k=1.7):
    """Sine reshaped to dwell near its extremes (gaze holds, then
    moves, then holds) while staying smooth and periodic."""
    return math.tanh(k * math.sin(x)) / math.tanh(k)


def head_state(t, walk_phase=0.0, amplitude=1.0, gaze_down=0.0):
    """Head state at time t.  gaze_down 0..1 blends street-scan to
    looking down at the pocket (envelope action)."""
    w = walk_phase * math.tau
    amp = clamp(amplitude, 0.0, 1.0)
    gd = clamp(gaze_down, 0.0, 1.0)
    breath = breath_at(t)

    # slow scan with dwell + counter-rotation against the shoulder
    # swing (shoulders yaw with the stride; the head cancels part of
    # it so the gaze stays on the street, lagging slightly)
    yaw_walk = (0.80 + 0.085 * _dwell_sine(t * 0.50)
                + 0.020 * _dwell_sine(t * 0.23 + 1.7)
                - 0.028 * math.sin(w - 0.45) * amp)
    # gaze sequence: pitch leads, yaw follows, roll last
    pitch_k = smoothstep(clamp(gd / 0.72, 0.0, 1.0))
    yaw_k = smoothstep(clamp((gd - 0.18) / 0.72, 0.0, 1.0))
    roll_k = smoothstep(clamp((gd - 0.38) / 0.62, 0.0, 1.0))
    yaw = lerp(yaw_walk, 0.62, yaw_k)

    # pitch: nod twice per cycle lagging the body bob (head absorbs
    # the plant), plus breath lift when standing
    pitch_walk = (1.0 + 1.9 * math.sin(2 * w - 0.85) * amp
                  + (breath - 0.5) * 1.1 * (1.0 - amp))
    pitch = lerp(pitch_walk, 13.0, pitch_k)

    # stabilisation: head cancels ~60% of body bob with a phase lag
    # (it rides over the plant instead of dropping with the hips);
    # sway lags the weight transfer the same way
    bob = (-0.030 * math.cos(2 * w - 0.15) * amp
           - (breath - 0.5) * 0.008 * (1.0 - amp))
    sway = 0.018 * math.sin(w - 0.85) * amp

    # roll: small counter-roll against shoulder roll while walking,
    # settling into a tilt toward the pocket as gaze drops
    roll = lerp(-1.6 * math.sin(w - 0.5) * amp, 3.5, roll_k)

    expr = "grief" if gd > 0.62 else "determined"
    return HeadState(yaw=clamp(yaw, 0.45, 0.97), pitch_deg=pitch,
                     bob=bob, sway=sway, blink=blink_at(t),
                     gaze_down=gd, expression=expr,
                     roll_deg=roll, breath=breath)
