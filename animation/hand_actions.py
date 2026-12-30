"""Hand actions + timing curves (Phase 5, animation v3).

The Phase 2 hand rig is joint-driven; here are the *performances*:
how hard the fingers grip through the envelope action, the small
finger-adjust shuffle before the slide, the open-palm pat that
settles the pocket, and wrist paths as keyframed trajectories.

v3 timing: smoothstep between every key makes velocity zero at
EVERY key -- hands stop dead at each keyframe and restart, the
classic robotic tell.  Segments now carry their own easing
(anticipation undershoot, overshoot settle, hard ease-out thrust),
and a Catmull-Rom track keeps velocity continuous through keys for
wrist paths.  keyframe_track(keys, u) with plain (u, value) keys
behaves exactly as before (smoothstep), so existing callers
(envelope_action) are unchanged unless they opt in per segment:
keys may be (u, value, "ease_name") where the ease shapes the
segment STARTING at that key.
"""
from __future__ import annotations

import math

from character.skeleton import clamp, lerp, smoothstep


# ---------------------------------------------------------------- easing
def _ease_linear(u):
    return u


def _ease_smooth(u):
    return smoothstep(u)


def _ease_smoother(u):
    u = clamp(u, 0.0, 1.0)
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def _ease_in(u):
    return u * u * u


def _ease_out(u):
    return 1.0 - (1.0 - u) ** 3


def _ease_in_out(u):
    return 4.0 * u ** 3 if u < 0.5 else 1.0 - (-2.0 * u + 2.0) ** 3 / 2.0


def _ease_back_out(u, s=1.35):
    """Overshoot past the target, then settle back onto it.
    Peak ~1.06 at u~0.75 for s=1.35: a hand arriving with weight,
    not a slider stopping on a number."""
    u = clamp(u, 0.0, 1.0)
    return 1.0 + (s + 1.0) * (u - 1.0) ** 3 + s * (u - 1.0) ** 2


def _ease_anticipate(u, s=1.35):
    """Pull back opposite the move first (undershoot below 0),
    then commit.  The wind-up before a thrust/lift."""
    u = clamp(u, 0.0, 1.0)
    return (s + 1.0) * u ** 3 - s * u ** 2


def _ease_settle(u):
    """Damped spring arrival: fast approach, one small overshoot,
    decaying ring onto the target.  For weight landing (envelope
    reaching the chest, foot plant absorbed by the body)."""
    u = clamp(u, 0.0, 1.0)
    if u >= 1.0:
        return 1.0
    return 1.0 - math.exp(-5.5 * u) * math.cos(9.0 * u)


EASINGS = {
    "linear": _ease_linear,
    "smooth": _ease_smooth,
    "smoother": _ease_smoother,
    "ease_in": _ease_in,
    "ease_out": _ease_out,
    "ease_in_out": _ease_in_out,
    "back_out": _ease_back_out,
    "anticipate": _ease_anticipate,
    "settle": _ease_settle,
}


def ease(name, u):
    """Sample a named easing curve at u 0..1."""
    return EASINGS[name](clamp(u, 0.0, 1.0))


def keyframe_track(keys, u, default_ease="smooth"):
    """Sample [(u, value), ...] or [(u, value, ease_name), ...].

    The ease named on a key shapes the segment starting at that
    key; unnamed segments use default_ease ("smooth" = the original
    smoothstep behaviour, bit-identical for legacy callers).
    Values may be scalars or equal-length tuples."""
    if u <= keys[0][0]:
        return keys[0][1]
    for a, b in zip(keys, keys[1:]):
        u0, v0 = a[0], a[1]
        u1, v1 = b[0], b[1]
        if u <= u1:
            name = a[2] if len(a) > 2 else default_ease
            f = EASINGS[name]((u - u0) / max(u1 - u0, 1e-9))
            if isinstance(v0, tuple):
                return tuple(lerp(x, y, f) for x, y in zip(v0, v1))
            return lerp(v0, v1, f)
    return keys[-1][1]


def catmull_track(keys, u):
    """Scalar Catmull-Rom through [(u, value), ...]: velocity is
    continuous through interior keys, so a wrist path flows through
    its keys instead of stopping on each one.  Endpoints are held
    (duplicated) so the curve starts/ends at rest."""
    if u <= keys[0][0]:
        return keys[0][1]
    if u >= keys[-1][0]:
        return keys[-1][1]
    pts = [keys[0]] + list(keys) + [keys[-1]]
    for i in range(1, len(pts) - 2):
        (u0, v0), (u1, v1) = pts[i], pts[i + 1]
        if u <= u1:
            vm = pts[i - 1][1]
            vp = pts[i + 2][1]
            f = (u - u0) / max(u1 - u0, 1e-9)
            # tangents scaled by segment length ratio (non-uniform)
            m0 = 0.5 * (v1 - vm)
            m1 = 0.5 * (vp - v0)
            f2, f3 = f * f, f * f * f
            return ((2 * f3 - 3 * f2 + 1) * v0
                    + (f3 - 2 * f2 + f) * m0
                    + (-2 * f3 + 3 * f2) * v1
                    + (f3 - f2) * m1)
    return keys[-1][1]


def damped_oscillation(t, t0, amplitude=1.0, freq=2.2, decay=3.2):
    """Settle ring after an arrival at t0: 0 before, then a decaying
    sine (follow-through of mass: coat hem, envelope, shoulders)."""
    dt = t - t0
    if dt <= 0.0:
        return 0.0
    return amplitude * math.exp(-decay * dt) * math.sin(
        math.tau * freq * dt)


# ---------------------------------------------------------------- grip
def grip_curl(u):
    """Finger curl 0 open .. 1 full grip across the envelope action.

    v3 beats: squeeze BEFORE the lift (anticipation -- fingers test
    the letter), loosen-and-regrip in the adjust with a regrip
    overshoot that settles, firm slide, then release in two stages
    (fingers peel, then open) before the flat pat."""
    return keyframe_track([
        (0.00, 0.80, "ease_in_out"),
        (0.09, 0.89, "ease_out"),       # anticipation squeeze
        (0.17, 0.83, "ease_in_out"),    # lift, grip carries
        (0.25, 0.52, "back_out"),       # adjust: loosen...
        (0.33, 0.95, "settle"),         # ...regrip overshoot
        (0.43, 0.88, "ease_in_out"),    # settled carry
        (0.56, 0.92, "ease_in_out"),    # slide into pocket
        (0.64, 0.70, "ease_out"),       # peel begins
        (0.72, 0.30, "ease_out"),       # release
        (0.80, 0.13, "ease_in_out"),    # withdraw, fingers trail
        (0.87, 0.05, "ease_in_out"),    # flat palm
        (1.00, 0.08),
    ], u)


def finger_adjust(u):
    """Per-finger phase offsets for the adjust shuffle (0.20..0.40):
    fingers re-seat one after another, index first -- a real regrip,
    not all four fingers moving as one block.  v3: each finger lifts
    fast and re-seats slowly (asymmetric bump) with a small rebound
    ring, and the pinky-side fingers travel less than the index."""
    out = []
    for i in range(4):
        start = 0.20 + i * 0.035
        f = clamp((u - start) / 0.11, 0.0, 1.0)
        if f <= 0.0 or f >= 1.0:
            out.append(0.0)
            continue
        # fast lift (peak at f=0.32), slow re-seat, tiny rebound
        bump = math.sin(math.pi * f ** 0.72) ** 1.2
        rebound = 0.10 * math.sin((f - 0.55) * math.tau) \
            * math.exp(-3.0 * max(f - 0.55, 0.0)) if f > 0.55 else 0.0
        travel = 1.0 - 0.13 * i
        out.append(clamp((bump + rebound) * travel, 0.0, 1.0))
    return out


def pat_press(u):
    """Pocket pat: two presses with a rebound between them.
    Returns press depth 0..1 (palm flattening the pocket flap).
    v3: sharper attack than release (palm lands, then peels)."""
    total = 0.0
    for centre, width, depth in ((0.86, 0.045, 1.0), (0.95, 0.04, 0.75)):
        d = (u - centre) / width
        if abs(d) < 1.0:
            # skew: peak shifted early, longer tail on release
            shape = 0.5 + 0.5 * math.cos(
                math.pi * clamp(d * (0.82 if d < 0 else 1.0),
                                -1.0, 1.0))
            total = max(total, depth * shape ** 1.25)
    return total


def pat_lift(u):
    """Palm height above the pocket between pats (anticipation):
    the hand rises before each press so the pat has a wind-up,
    higher before the first, lower before the second.  0..1."""
    return keyframe_track([
        (0.78, 0.15, "ease_out"),
        (0.825, 1.0, "ease_in"),        # wind up...
        (0.86, 0.0, "ease_out"),        # ...land (pat_press peak)
        (0.905, 0.62, "ease_in"),       # smaller second wind-up
        (0.95, 0.0, "ease_out"),        # second pat
        (1.00, 0.35),
    ], u)
