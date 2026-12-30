"""Interpolation and easing curves (pure Python, no Blender).

This is the shared curve vocabulary for the clip engine and the
stop-motion layer.  Everything here is a pure function of its
inputs: no clocks, no global RNG state, no renderer types.  A
pose sampled at time ``t`` today samples identically tomorrow,
which is what makes held stop-motion poses and seeded
imperfections reproducible.

Conventions
-----------
* ``t`` / ``u`` is a normalised segment parameter, clamped to
  0..1 by the easing functions (the same contract as
  ``animation.hand_actions.ease``).  Values may overshoot 0..1
  (back / elastic / spring) -- that overshoot is the point --
  but the *input* never extrapolates.
* Vectors are equal-length tuples of finite numbers.
* Quaternions are ``(w, x, y, z)`` tuples.  ``quat_slerp``
  always takes the shortest arc and normalises its inputs, so
  a slightly unnormalised authored key cannot shear a pose.
* Bad input raises ``TypeError`` / ``ValueError`` immediately.
  NaN in a keyframe is an authoring bug; silently propagating
  it would poison every downstream pose, so it is rejected at
  the boundary instead.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

__all__ = [
    "clamp", "clamp01", "lerp", "inverse_lerp", "remap",
    "stepped", "linear", "smooth", "smoothstep", "smoother",
    "smootherstep", "hermite", "hermite_interp",
    "cubic_bezier", "bezier_ease", "bezier_point",
    "ease_in_quad", "ease_out_quad", "ease_in_out_quad",
    "ease_in_cubic", "ease_out_cubic", "ease_in_out_cubic",
    "ease_in_quart", "ease_out_quart", "ease_in_out_quart",
    "ease_in_sine", "ease_out_sine", "ease_in_out_sine",
    "ease_in_expo", "ease_out_expo", "ease_in_out_expo",
    "ease_in_circ", "ease_out_circ", "ease_in_out_circ",
    "ease_in_back", "ease_out_back", "ease_in_out_back",
    "ease_in_elastic", "ease_out_elastic", "ease_in_out_elastic",
    "ease_out_bounce", "spring_ease", "elastic_ease",
    "EASINGS", "ease", "interpolate",
    "value_noise_1d", "fbm_1d", "noise_envelope",
    "vec_lerp", "vec_add", "vec_sub", "vec_scale", "vec_slerp",
    "quat_normalize", "quat_conjugate", "quat_multiply",
    "quat_slerp", "quat_nlerp", "IDENTITY_QUAT",
    "Keyframe", "ScalarCurve", "validate_keys",
]

IDENTITY_QUAT = (1.0, 0.0, 0.0, 0.0)


# ------------------------------------------------------------ validation

def _finite(value, name="value"):
    """Return ``value`` as float, rejecting bool / NaN / inf."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number, got "
                        f"{type(value).__name__}")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return out


def _vec(value, name="vector", length=None):
    if isinstance(value, (str, bytes)) or not hasattr(value, "__iter__"):
        raise TypeError(f"{name} must be a sequence of numbers")
    out = tuple(_finite(v, f"{name}[{i}]")
                for i, v in enumerate(value))
    if not out:
        raise ValueError(f"{name} must not be empty")
    if length is not None and len(out) != length:
        raise ValueError(f"{name} must have length {length}, "
                         f"got {len(out)}")
    return out


def _pair(a, b):
    va, vb = _vec(a, "a"), _vec(b, "b")
    if len(va) != len(vb):
        raise ValueError(f"vector length mismatch: "
                         f"{len(va)} != {len(vb)}")
    return va, vb


def clamp(x, lo, hi):
    x, lo, hi = _finite(x, "x"), _finite(lo, "lo"), _finite(hi, "hi")
    if lo > hi:
        raise ValueError(f"clamp lo {lo} > hi {hi}")
    return lo if x < lo else hi if x > hi else x


def clamp01(x):
    return clamp(x, 0.0, 1.0)


def lerp(a, b, t):
    """Scalar linear interpolation; ``t`` is NOT clamped, so
    callers can extrapolate deliberately.  Easing functions
    clamp their own input before they get here."""
    a, b, t = _finite(a, "a"), _finite(b, "b"), _finite(t, "t")
    return a + (b - a) * t


def inverse_lerp(a, b, x):
    a, b, x = _finite(a, "a"), _finite(b, "b"), _finite(x, "x")
    if a == b:
        raise ValueError("inverse_lerp needs a != b")
    return (x - a) / (b - a)


def remap(x, in_lo, in_hi, out_lo, out_hi, clamp_input=False):
    u = inverse_lerp(in_lo, in_hi, x)
    if clamp_input:
        u = clamp01(u)
    return lerp(out_lo, out_hi, u)


# ------------------------------------------------------- basic shapings

def stepped(t, steps=1):
    """Quantise ``t`` into ``steps`` flat holds.

    stepped(t, 1) is a hard cut at the segment end (hold the
    start value, jump at t=1); stepped(t, 4) holds at
    0, .25, .5, .75 then lands on 1.  This is the curve-level
    version of stop-motion holds: the value is constant inside
    a step, never drifting.
    """
    if isinstance(steps, bool) or not isinstance(steps, int):
        raise TypeError("steps must be an int")
    if steps < 1:
        raise ValueError("steps must be >= 1")
    t = clamp01(t)
    if t >= 1.0:
        return 1.0
    return math.floor(t * steps) / steps


def linear(t):
    return clamp01(t)


def smoothstep(t):
    """Classic 3t^2-2t^3: zero velocity at both ends."""
    t = clamp01(t)
    return t * t * (3.0 - 2.0 * t)


smooth = smoothstep


def smootherstep(t):
    """Perlin's 6t^5-15t^4+10t^3: zero velocity AND zero
    acceleration at both ends, so joins do not kink."""
    t = clamp01(t)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


smoother = smootherstep


def hermite(t, m0=0.0, m1=0.0):
    """Cubic Hermite easing 0 -> 1 with endpoint tangents
    ``m0`` / ``m1`` (slope in value-per-unit-t).  m0=m1=0 is
    smoothstep; m0=m1=1 is close to linear with soft ends;
    a large m0 gives a fast attack that still lands exactly."""
    t = clamp01(t)
    m0, m1 = _finite(m0, "m0"), _finite(m1, "m1")
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * 0.0
            + (t3 - 2 * t2 + t) * m0
            + (-2 * t3 + 3 * t2) * 1.0
            + (t3 - t2) * m1)


def hermite_interp(p0, p1, m0, m1, t, duration=1.0):
    """Hermite between values ``p0``/``p1`` with tangents
    ``m0``/``m1`` in value-per-second over a segment of
    ``duration`` seconds; ``t`` is normalised 0..1."""
    p0, p1 = _finite(p0, "p0"), _finite(p1, "p1")
    m0, m1 = _finite(m0, "m0"), _finite(m1, "m1")
    duration = _finite(duration, "duration")
    if duration <= 0:
        raise ValueError("duration must be > 0")
    t = clamp01(t)
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * p0
            + (t3 - 2 * t2 + t) * duration * m0
            + (-2 * t3 + 3 * t2) * p1
            + (t3 - t2) * duration * m1)


# ---------------------------------------------------------------- bezier

def bezier_point(t, p0, p1, p2, p3):
    """Point on a cubic Bezier at parameter ``t`` (2D points).
    This is the raw parametric curve; ``cubic_bezier`` below
    is the easing form, which inverts x(t) first."""
    t = clamp01(t)
    pts = [_vec(p, f"p{i}", 2) for i, p in enumerate((p0, p1, p2, p3))]
    mt = 1.0 - t
    w = (mt ** 3, 3 * mt * mt * t, 3 * mt * t * t, t ** 3)
    return tuple(sum(w[i] * pts[i][axis] for i in range(4))
                 for axis in range(2))


def cubic_bezier(t, x1, y1, x2, y2):
    """CSS-style cubic-bezier easing: control points
    (x1, y1), (x2, y2) between fixed (0,0) and (1,1).

    x controls must lie in 0..1 (so x(t) is monotonic and the
    easing is a function); y controls may overshoot for
    anticipation / settle shapes.  Solved by Newton iteration
    with a bisection fallback -- deterministic, no sampling
    table, exact at both ends.
    """
    t = clamp01(t)
    x1, x2 = _finite(x1, "x1"), _finite(x2, "x2")
    y1, y2 = _finite(y1, "y1"), _finite(y2, "y2")
    for name, x in (("x1", x1), ("x2", x2)):
        if not 0.0 <= x <= 1.0:
            raise ValueError(f"{name} must be in 0..1, got {x}")
    if t in (0.0, 1.0):
        return t

    def axis(u, c1, c2):
        mt = 1.0 - u
        return 3 * mt * mt * u * c1 + 3 * mt * u * u * c2 + u ** 3

    def axis_deriv(u, c1, c2):
        mt = 1.0 - u
        return (3 * mt * mt * c1 + 6 * mt * u * (c2 - c1)
                + 3 * u * u * (1.0 - c2))

    u = t
    for _ in range(8):
        err = axis(u, x1, x2) - t
        if abs(err) < 1e-9:
            return axis(u, y1, y2)
        d = axis_deriv(u, x1, x2)
        if abs(d) < 1e-9:
            break
        u -= err / d
        if not 0.0 <= u <= 1.0:
            break
    lo, hi = 0.0, 1.0
    for _ in range(48):
        u = 0.5 * (lo + hi)
        if axis(u, x1, x2) < t:
            lo = u
        else:
            hi = u
    return axis(0.5 * (lo + hi), y1, y2)


bezier_ease = cubic_bezier


# ----------------------------------------------------------------- eases
# Standard Penner family.  Every ease maps 0->0 and 1->1
# exactly (spring is the one documented exception: it is a
# physical response and only approaches 1).

def _power_ease(t, power, mode):
    t = clamp01(t)
    if mode == "in":
        return t ** power
    if mode == "out":
        return 1.0 - (1.0 - t) ** power
    return (0.5 * (2 * t) ** power if t < 0.5
            else 1.0 - 0.5 * (2 - 2 * t) ** power)


def ease_in_quad(t): return _power_ease(t, 2, "in")
def ease_out_quad(t): return _power_ease(t, 2, "out")
def ease_in_out_quad(t): return _power_ease(t, 2, "in_out")
def ease_in_cubic(t): return _power_ease(t, 3, "in")
def ease_out_cubic(t): return _power_ease(t, 3, "out")
def ease_in_out_cubic(t): return _power_ease(t, 3, "in_out")
def ease_in_quart(t): return _power_ease(t, 4, "in")
def ease_out_quart(t): return _power_ease(t, 4, "out")
def ease_in_out_quart(t): return _power_ease(t, 4, "in_out")


def ease_in_sine(t):
    return 1.0 - math.cos(clamp01(t) * math.pi / 2.0)


def ease_out_sine(t):
    return math.sin(clamp01(t) * math.pi / 2.0)


def ease_in_out_sine(t):
    return 0.5 - 0.5 * math.cos(math.pi * clamp01(t))


def ease_in_expo(t):
    t = clamp01(t)
    return 0.0 if t == 0.0 else 2.0 ** (10.0 * t - 10.0)


def ease_out_expo(t):
    t = clamp01(t)
    return 1.0 if t == 1.0 else 1.0 - 2.0 ** (-10.0 * t)


def ease_in_out_expo(t):
    t = clamp01(t)
    if t in (0.0, 1.0):
        return t
    return (0.5 * 2.0 ** (20.0 * t - 10.0) if t < 0.5
            else 1.0 - 0.5 * 2.0 ** (-20.0 * t + 10.0))


def ease_in_circ(t):
    t = clamp01(t)
    return 1.0 - math.sqrt(max(0.0, 1.0 - t * t))


def ease_out_circ(t):
    t = clamp01(t)
    return math.sqrt(max(0.0, 1.0 - (t - 1.0) ** 2))


def ease_in_out_circ(t):
    t = clamp01(t)
    if t < 0.5:
        return 0.5 * (1.0 - math.sqrt(max(0.0, 1.0 - 4 * t * t)))
    return 0.5 * (math.sqrt(max(0.0, 1.0 - (2 * t - 2) ** 2)) + 1.0)


def ease_in_back(t, overshoot=1.70158):
    """Anticipation: pulls back below 0 before committing."""
    t = clamp01(t)
    s = _finite(overshoot, "overshoot")
    return (s + 1.0) * t ** 3 - s * t * t


def ease_out_back(t, overshoot=1.70158):
    """Overshoots past 1 then settles back onto it."""
    t = clamp01(t) - 1.0
    s = _finite(overshoot, "overshoot")
    return 1.0 + (s + 1.0) * t ** 3 + s * t * t


def ease_in_out_back(t, overshoot=1.70158):
    t = clamp01(t)
    s = _finite(overshoot, "overshoot") * 1.525
    if t < 0.5:
        u = 2 * t
        return 0.5 * ((s + 1.0) * u ** 3 - s * u * u)
    u = 2 * t - 2
    return 0.5 * (2.0 + (s + 1.0) * u ** 3 + s * u * u)


def _elastic_params(amplitude, period):
    amplitude = _finite(amplitude, "amplitude")
    period = _finite(period, "period")
    if amplitude < 1.0:
        raise ValueError("elastic amplitude must be >= 1")
    if period <= 0:
        raise ValueError("elastic period must be > 0")
    phase = period / math.tau * math.asin(1.0 / amplitude)
    return amplitude, period, phase


def ease_out_elastic(t, amplitude=1.0, period=0.3):
    """Springy arrival: overshoots and rings down onto 1.
    ``period`` is in normalised t units (0.3 = ~3 rings)."""
    t = clamp01(t)
    if t in (0.0, 1.0):
        return t
    a, p, phase = _elastic_params(amplitude, period)
    return (a * 2.0 ** (-10.0 * t)
            * math.sin((t - phase) * math.tau / p) + 1.0)


def ease_in_elastic(t, amplitude=1.0, period=0.3):
    t = clamp01(t)
    if t in (0.0, 1.0):
        return t
    a, p, phase = _elastic_params(amplitude, period)
    u = t - 1.0
    return -(a * 2.0 ** (10.0 * u)
             * math.sin((u - phase) * math.tau / p))


def ease_in_out_elastic(t, amplitude=1.0, period=0.45):
    t = clamp01(t)
    if t in (0.0, 1.0):
        return t
    a, p, phase = _elastic_params(amplitude, period)
    u = 2.0 * t - 1.0
    ring = a * math.sin((u - phase) * math.tau / p)
    if u < 0:                            # ring grows into midpoint
        return -0.5 * ring * 2.0 ** (10.0 * u)
    return 0.5 * ring * 2.0 ** (-10.0 * u) + 1.0


elastic_ease = ease_out_elastic


def ease_out_bounce(t):
    t = clamp01(t)
    n1, d1 = 7.5625, 2.75
    if t < 1.0 / d1:
        return n1 * t * t
    if t < 2.0 / d1:
        u = t - 1.5 / d1
        return n1 * u * u + 0.75
    if t < 2.5 / d1:
        u = t - 2.25 / d1
        return n1 * u * u + 0.9375
    u = t - 2.625 / d1
    return n1 * u * u + 0.984375


def spring_ease(t, stiffness=120.0, damping=14.0, mass=1.0,
                duration=1.0):
    """Analytic damped-spring step response 0 -> 1.

    ``t`` is normalised; the spring runs for ``duration``
    seconds of simulated time across the segment, so a longer
    duration (or stiffer spring) settles closer to 1 by t=1.
    Under-damped springs overshoot and ring -- that is the
    follow-through/settle behaviour, not an error -- so the
    value at t=1 is near but not forced to exactly 1.  Use
    ``ease_out_elastic`` when an exact landing is required.
    """
    t = clamp01(t)
    k = _finite(stiffness, "stiffness")
    c = _finite(damping, "damping")
    m = _finite(mass, "mass")
    duration = _finite(duration, "duration")
    if k <= 0 or m <= 0 or duration <= 0:
        raise ValueError("stiffness, mass, duration must be > 0")
    if c < 0:
        raise ValueError("damping must be >= 0")
    if t == 0.0:
        return 0.0
    x = t * duration
    omega = math.sqrt(k / m)
    zeta = c / (2.0 * math.sqrt(k * m))
    if zeta < 1.0:                       # under-damped: rings
        wd = omega * math.sqrt(1.0 - zeta * zeta)
        env = math.exp(-zeta * omega * x)
        return 1.0 - env * (math.cos(wd * x)
                            + zeta * omega / wd * math.sin(wd * x))
    if zeta == 1.0:                      # critically damped
        return 1.0 - math.exp(-omega * x) * (1.0 + omega * x)
    # over-damped: two real roots, no overshoot, slower tail
    root = omega * math.sqrt(zeta * zeta - 1.0)
    r1, r2 = -zeta * omega + root, -zeta * omega - root
    return 1.0 - (r2 * math.exp(r1 * x)
                  - r1 * math.exp(r2 * x)) / (r2 - r1)


# Aliases match hand_actions vocabulary ("smooth", "settle",
# "anticipate", "ease_in_out") so authored keys read the same
# in both systems.
EASINGS = {
    "stepped": lambda t: stepped(t, 1),
    "hold": lambda t: stepped(t, 1),
    "linear": linear,
    "smooth": smoothstep,
    "smoothstep": smoothstep,
    "smoother": smootherstep,
    "smootherstep": smootherstep,
    "hermite": lambda t: hermite(t),
    "ease_in": ease_in_cubic,
    "ease_out": ease_out_cubic,
    "ease_in_out": ease_in_out_cubic,
    "ease_in_quad": ease_in_quad,
    "ease_out_quad": ease_out_quad,
    "ease_in_out_quad": ease_in_out_quad,
    "ease_in_cubic": ease_in_cubic,
    "ease_out_cubic": ease_out_cubic,
    "ease_in_out_cubic": ease_in_out_cubic,
    "ease_in_quart": ease_in_quart,
    "ease_out_quart": ease_out_quart,
    "ease_in_out_quart": ease_in_out_quart,
    "ease_in_sine": ease_in_sine,
    "ease_out_sine": ease_out_sine,
    "ease_in_out_sine": ease_in_out_sine,
    "ease_in_expo": ease_in_expo,
    "ease_out_expo": ease_out_expo,
    "ease_in_out_expo": ease_in_out_expo,
    "ease_in_circ": ease_in_circ,
    "ease_out_circ": ease_out_circ,
    "ease_in_out_circ": ease_in_out_circ,
    "ease_in_back": ease_in_back,
    "ease_out_back": ease_out_back,
    "ease_in_out_back": ease_in_out_back,
    "anticipate": ease_in_back,
    "back_out": ease_out_back,
    "settle": ease_out_back,
    "ease_in_elastic": ease_in_elastic,
    "ease_out_elastic": ease_out_elastic,
    "ease_in_out_elastic": ease_in_out_elastic,
    "elastic": ease_out_elastic,
    "bounce": ease_out_bounce,
    "ease_out_bounce": ease_out_bounce,
    "spring": spring_ease,
}


def _normalise_name(name):
    if not isinstance(name, str) or not name.strip():
        raise TypeError("curve name must be a non-empty string")
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def ease(name, t, **params):
    """Sample a named easing.  Extra ``params`` are forwarded
    to parameterised curves (overshoot=, steps=, stiffness=,
    control points for "bezier": x1/y1/x2/y2)."""
    key = _normalise_name(name)
    if key in ("bezier", "cubic_bezier"):
        try:
            return cubic_bezier(t, params.pop("x1"), params.pop("y1"),
                                params.pop("x2"), params.pop("y2"))
        except KeyError as exc:
            raise ValueError("bezier ease needs x1, y1, x2, y2") \
                from exc
    if key == "stepped" and "steps" in params:
        return stepped(t, params.pop("steps"))
    fn = EASINGS.get(key)
    if fn is None:
        raise ValueError(f"unknown easing {name!r}; known: "
                         + ", ".join(sorted(EASINGS)))
    try:
        return fn(t, **params)
    except TypeError as exc:
        raise ValueError(f"bad params for easing {name!r}: {exc}") \
            from exc


# ------------------------------------------------- deterministic noise
# Hash-based value noise: the seed is hashed with SHA-256, never
# Python's salted hash(), so values are identical across runs,
# processes and machines.  Stop-motion imperfection depends on
# this stability.

def _hash_unit(*parts):
    digest = hashlib.sha256(
        "\x1f".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def value_noise_1d(x, seed=0):
    """Smooth 1D value noise in -1..1, deterministic in seed.
    Lattice points are hashed; between them smootherstep
    interpolation keeps velocity continuous."""
    x = _finite(x, "x")
    i = math.floor(x)
    f = x - i
    a = _hash_unit("noise", seed, i) * 2.0 - 1.0
    b = _hash_unit("noise", seed, i + 1) * 2.0 - 1.0
    return lerp(a, b, smootherstep(f))


def fbm_1d(x, seed=0, octaves=3, lacunarity=2.0, gain=0.5):
    """Fractal sum of value noise, normalised to about -1..1."""
    if isinstance(octaves, bool) or not isinstance(octaves, int) \
            or octaves < 1:
        raise ValueError("octaves must be an int >= 1")
    lacunarity = _finite(lacunarity, "lacunarity")
    gain = _finite(gain, "gain")
    if lacunarity <= 0 or not 0.0 < gain < 1.0:
        raise ValueError("lacunarity > 0 and 0 < gain < 1 required")
    total, amp, norm, freq = 0.0, 1.0, 0.0, 1.0
    for octave in range(octaves):
        total += amp * value_noise_1d(x * freq,
                                      seed=f"{seed}:{octave}")
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm


def noise_envelope(t, seed=0, frequency=3.0, octaves=3,
                   attack=0.15, release=0.15, amplitude=1.0):
    """Noise shaped by an attack/release envelope, in
    ``-amplitude..amplitude``.

    The envelope is exactly 0 at t=0 and t=1 (when attack /
    release are > 0), so a noise-driven secondary channel
    (coat flutter, hand tremor, exposure flicker) can be
    layered over a clip without popping at either end.
    """
    t = clamp01(t)
    frequency = _finite(frequency, "frequency")
    attack = _finite(attack, "attack")
    release = _finite(release, "release")
    amplitude = _finite(amplitude, "amplitude")
    if frequency < 0 or amplitude < 0:
        raise ValueError("frequency and amplitude must be >= 0")
    if not 0.0 <= attack <= 1.0 or not 0.0 <= release <= 1.0:
        raise ValueError("attack and release must be in 0..1")
    if attack + release > 1.0:
        raise ValueError("attack + release must be <= 1")
    env = 1.0
    if attack > 0:
        env = min(env, smootherstep(t / attack))
    if release > 0:
        env = min(env, smootherstep((1.0 - t) / release))
    return amplitude * env * fbm_1d(t * frequency, seed=seed,
                                     octaves=octaves)


# ---------------------------------------------------------------- vectors

def vec_lerp(a, b, t):
    va, vb = _pair(a, b)
    t = _finite(t, "t")
    return tuple(lerp(x, y, t) for x, y in zip(va, vb))


def vec_add(a, b):
    va, vb = _pair(a, b)
    return tuple(x + y for x, y in zip(va, vb))


def vec_sub(a, b):
    va, vb = _pair(a, b)
    return tuple(x - y for x, y in zip(va, vb))


def vec_scale(a, s):
    va = _vec(a, "a")
    s = _finite(s, "s")
    return tuple(x * s for x in va)


def _dot(va, vb):
    return sum(x * y for x, y in zip(va, vb))


def vec_slerp(a, b, t):
    """Spherical interpolation of direction, magnitude lerped.

    For aim / look directions and limb orientations authored
    as vectors: the direction rotates at constant angular
    speed instead of cutting the chord (which visibly shrinks
    and speeds up mid-swing under plain lerp).  Parallel and
    antiparallel inputs fall back to lerp -- there is no
    unique rotation plane to slerp in.
    """
    va, vb = _pair(a, b)
    t = clamp01(t)
    ma = math.sqrt(_dot(va, va))
    mb = math.sqrt(_dot(vb, vb))
    if ma == 0.0 or mb == 0.0:
        return vec_lerp(va, vb, t)
    cosang = clamp(_dot(va, vb) / (ma * mb), -1.0, 1.0)
    angle = math.acos(cosang)
    if angle < 1e-9 or math.pi - angle < 1e-6:
        return vec_lerp(va, vb, t)
    sinang = math.sin(angle)
    wa = math.sin((1.0 - t) * angle) / sinang
    wb = math.sin(t * angle) / sinang
    mag = lerp(ma, mb, t)
    return tuple(mag * (wa * x / ma + wb * y / mb)
                 for x, y in zip(va, vb))


# ------------------------------------------------------------- quaternions

def quat_normalize(q):
    v = _vec(q, "quaternion", 4)
    n = math.sqrt(_dot(v, v))
    if n == 0.0:
        raise ValueError("zero quaternion has no orientation")
    return tuple(x / n for x in v)


def quat_conjugate(q):
    w, x, y, z = _vec(q, "quaternion", 4)
    return (w, -x, -y, -z)


def quat_multiply(a, b):
    """Hamilton product a*b: applies b first, then a."""
    aw, ax, ay, az = _vec(a, "a", 4)
    bw, bx, by, bz = _vec(b, "b", 4)
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_slerp(a, b, t):
    """Shortest-arc spherical interpolation between rotations.
    Constant angular velocity; q and -q are the same rotation
    and never cause a long-way spin."""
    qa, qb = quat_normalize(a), quat_normalize(b)
    t = clamp01(t)
    dot = _dot(qa, qb)
    if dot < 0.0:
        qb = tuple(-x for x in qb)
        dot = -dot
    if dot > 0.9995:                     # nearly identical: nlerp
        return quat_normalize(vec_lerp(qa, qb, t))
    angle = math.acos(clamp(dot, -1.0, 1.0))
    sinang = math.sin(angle)
    wa = math.sin((1.0 - t) * angle) / sinang
    wb = math.sin(t * angle) / sinang
    return tuple(wa * x + wb * y for x, y in zip(qa, qb))


def quat_nlerp(a, b, t):
    """Normalised lerp: cheaper than slerp, slight angular
    easing; fine for small blend weights (layered blending)."""
    qa, qb = quat_normalize(a), quat_normalize(b)
    if _dot(qa, qb) < 0.0:
        qb = tuple(-x for x in qb)
    return quat_normalize(vec_lerp(qa, qb, clamp01(t)))


# ------------------------------------------------------------ interpolate

def interpolate(a, b, t, mode="linear", **params):
    """Interpolate scalars, vectors or quaternions by ``mode``.

    ``mode`` is any easing name (applied to t first) plus:
      "quat" / "slerp"  quaternion slerp (4-tuples)
      "vec_slerp"       direction slerp for vectors
      "stepped"         hold a, jump to b at t=1 (steps= for
                        intermediate holds, scalars/vectors)
    """
    key = _normalise_name(mode)
    if key in ("quat", "quaternion", "quat_slerp", "slerp"):
        return quat_slerp(a, b, t)
    if key in ("quat_nlerp", "nlerp"):
        return quat_nlerp(a, b, t)
    a_num = isinstance(a, (int, float)) and not isinstance(a, bool)
    b_num = isinstance(b, (int, float)) and not isinstance(b, bool)
    if a_num != b_num:
        raise TypeError("cannot interpolate scalar with vector")
    if key == "vec_slerp":
        if a_num:
            raise TypeError("vec_slerp needs vectors")
        return vec_slerp(a, b, t)
    u = ease(key, t, **params)
    if a_num:
        return lerp(a, b, u)
    return vec_lerp(a, b, u)


# ------------------------------------------------------------- key curves

@dataclass(frozen=True)
class Keyframe:
    """One authored key.  ``interp`` shapes the segment that
    STARTS at this key (hand_actions convention).  ``tangent``
    is the Hermite slope (value/sec) at this key; ``controls``
    is (x1, y1, x2, y2) for interp="bezier"."""
    time: float
    value: float
    interp: str = "smooth"
    tangent: float | None = None
    controls: tuple | None = None

    def __post_init__(self):
        object.__setattr__(self, "time", _finite(self.time, "time"))
        object.__setattr__(self, "value", _finite(self.value, "value"))
        object.__setattr__(self, "interp",
                           _normalise_name(self.interp))
        if self.tangent is not None:
            object.__setattr__(self, "tangent",
                               _finite(self.tangent, "tangent"))
        if self.controls is not None:
            controls = _vec(self.controls, "controls", 4)
            if not (0.0 <= controls[0] <= 1.0
                    and 0.0 <= controls[2] <= 1.0):
                raise ValueError("bezier x controls must be in 0..1")
            object.__setattr__(self, "controls", controls)


def validate_keys(keys):
    """Validate a key sequence, returning it as a tuple of
    Keyframe.  Accepts Keyframe objects or (time, value) /
    (time, value, interp) tuples.  Times must be strictly
    increasing -- two keys at one instant is an authoring
    error, not a step (use interp="stepped" for a hold)."""
    if isinstance(keys, (str, bytes)) or not hasattr(keys, "__iter__"):
        raise TypeError("keys must be an iterable of keyframes")
    out = []
    for i, key in enumerate(keys):
        if isinstance(key, Keyframe):
            out.append(key)
        elif isinstance(key, (tuple, list)) and len(key) in (2, 3):
            out.append(Keyframe(key[0], key[1],
                                key[2] if len(key) == 3 else "smooth"))
        else:
            raise TypeError(f"key {i} is not a Keyframe or "
                            f"(time, value[, interp]) tuple")
    if not out:
        raise ValueError("a curve needs at least one key")
    for prev, cur in zip(out, out[1:]):
        if cur.time <= prev.time:
            raise ValueError(
                f"key times must strictly increase: "
                f"{prev.time} then {cur.time}")
    for key in out:
        if key.interp not in EASINGS and key.interp not in (
                "bezier", "cubic_bezier"):
            raise ValueError(f"unknown interp {key.interp!r}")
        if key.interp in ("bezier", "cubic_bezier") \
                and key.controls is None:
            raise ValueError("bezier key needs controls=(x1,y1,x2,y2)")
    return tuple(out)


@dataclass(frozen=True)
class ScalarCurve:
    """A validated keyframed scalar curve, held flat outside
    its key range (clips clamp, they do not extrapolate)."""
    keys: tuple = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "keys", validate_keys(self.keys))

    @property
    def start(self):
        return self.keys[0].time

    @property
    def end(self):
        return self.keys[-1].time

    @property
    def duration(self):
        return self.end - self.start

    def sample(self, time):
        time = _finite(time, "time")
        keys = self.keys
        if time <= keys[0].time:
            return keys[0].value
        if time >= keys[-1].time:
            return keys[-1].value
        for a, b in zip(keys, keys[1:]):
            if time <= b.time:
                u = (time - a.time) / (b.time - a.time)
                if a.interp == "hermite" and (
                        a.tangent is not None
                        or b.tangent is not None):
                    return hermite_interp(
                        a.value, b.value, a.tangent or 0.0,
                        b.tangent or 0.0, u,
                        duration=b.time - a.time)
                if a.interp in ("bezier", "cubic_bezier"):
                    x1, y1, x2, y2 = a.controls
                    u = cubic_bezier(u, x1, y1, x2, y2)
                else:
                    u = ease(a.interp, u)
                return lerp(a.value, b.value, u)
        return keys[-1].value          # unreachable, kept explicit

    __call__ = sample
