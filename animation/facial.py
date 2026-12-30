"""Facial performance: expression library, gaze saccades, blink,
brows, jaw and viseme blending.

Pure python, deterministic (seeded LCG, same family as
``head_motion``'s blink train).  Channels mirror
``character.face_rig.Expression`` so a state produced here can be
handed to the face rig field-for-field, plus lip channels the
visemes need (press / round / spread).  Viseme names match
``animation.dialogue_timing`` / ``character.head3d`` exactly
(rest, closed, MBP, A, E, I, O, U, FV) so dialogue timelines
drive this layer without translation.

Two performance modes, because they read completely differently:

* ``"smooth"`` -- channels crossfade / ease toward targets.
  Naturalistic; the default for dialogue.
* ``"replacement"`` -- held poses swapped instantly at key times
  (replacement animation: clay / cut-out / stepped 2D).  No
  in-betweens are invented; the pose *is* the key until the next
  key replaces it.  Blink and saccades still run (they are
  life, not pose), but expression/viseme changes snap.

Composition order in ``facial_state_at``: expression base ->
viseme overlay on the mouth/jaw channels (brows and gaze stay
with the expression -- talking does not reset the brows) ->
gaze saccade offset -> blink scaling the lids.  Jaw is the max
of expression and viseme demand, never their sum (a shout plus
an "A" is not a dislocated jaw).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from animation.head_motion import blink_at
from character.skeleton import clamp, lerp, smoothstep

# Channel ranges: (min, max).  Mirrors face_rig.Expression plus
# lip_press / lip_round / lip_spread for visemes.
CHANNELS = {
    "brow_raise": (-1.0, 1.0),     # both brows up / down
    "brow_anger": (0.0, 1.0),      # inner brows down + together
    "brow_sad": (0.0, 1.0),        # inner brows up
    "lid_open": (0.0, 1.25),       # 0 closed .. 1 wide, >1 startled
    "lid_lower_raise": (0.0, 1.0),  # cheek push: smile / squint
    "gaze_x": (-1.0, 1.0),         # -1 left .. 1 right (facing dir)
    "gaze_y": (-1.0, 1.0),         # -1 up .. 1 down
    "smile": (-1.0, 1.0),          # corners up/out; negative frown
    "mouth_open": (0.0, 1.0),
    "jaw_drop": (0.0, 1.0),
    "nose_wrinkle": (0.0, 1.0),
    "cheek_raise": (0.0, 1.0),
    "lip_press": (0.0, 1.0),       # lips pressed together (MBP)
    "lip_round": (0.0, 1.0),       # pursed / rounded (O, U)
    "lip_spread": (0.0, 1.0),      # wide spread (E, I)
}
_DEFAULTS = {name: 0.0 for name in CHANNELS}
_DEFAULTS.update({"lid_open": 1.0, "gaze_x": 0.3})

# Mouth/jaw channels a viseme is allowed to drive.  Everything
# else (brows, lids, gaze, cheeks) belongs to the expression.
MOUTH_CHANNELS = ("mouth_open", "jaw_drop", "lip_press",
                  "lip_round", "lip_spread", "smile")

MODES = ("smooth", "replacement")


def _full(channels):
    out = dict(_DEFAULTS)
    for name, value in (channels or {}).items():
        if name not in CHANNELS:
            raise ValueError("unknown facial channel %r" % name)
        lo, hi = CHANNELS[name]
        out[name] = clamp(float(value), lo, hi)
    return out


# ------------------------------------------------------------ library
# Existing face_rig presets first (same values), then the wider
# library.  Each entry lists only non-default channels.
EXPRESSIONS = {
    "neutral": {"gaze_x": 0.3},
    "determined": {"brow_anger": 0.45, "lid_open": 0.82,
                   "gaze_x": 0.55, "smile": -0.08, "cheek_raise": 0.15},
    "angry": {"brow_anger": 1.0, "lid_open": 0.72, "gaze_x": 0.7,
              "smile": -0.35, "nose_wrinkle": 0.7, "mouth_open": 0.12},
    "grief": {"brow_sad": 1.0, "brow_raise": 0.25, "lid_open": 0.62,
              "gaze_x": 0.1, "gaze_y": 0.55, "smile": -0.55},
    "surprised": {"brow_raise": 1.0, "lid_open": 1.18, "gaze_x": 0.35,
                  "mouth_open": 0.42, "jaw_drop": 0.35},
    "smile": {"brow_raise": 0.18, "lid_open": 0.88,
              "lid_lower_raise": 0.7, "gaze_x": 0.4, "smile": 0.85,
              "cheek_raise": 0.8},
    "shout": {"brow_anger": 0.8, "lid_open": 0.95, "gaze_x": 0.65,
              "mouth_open": 1.0, "jaw_drop": 0.9, "nose_wrinkle": 0.4},
    "tired": {"brow_raise": -0.15, "lid_open": 0.16, "gaze_x": 0.15,
              "gaze_y": 0.4, "smile": -0.15},
    "focused": {"brow_anger": 0.3, "lid_open": 0.78, "gaze_x": 0.6,
                "lip_press": 0.35, "smile": -0.05},
    "calm": {"brow_raise": 0.08, "lid_open": 0.85, "gaze_x": 0.35,
             "smile": 0.18, "cheek_raise": 0.25},
    "fear": {"brow_raise": 0.75, "brow_sad": 0.55, "lid_open": 1.15,
             "gaze_x": 0.45, "mouth_open": 0.3, "jaw_drop": 0.25,
             "smile": -0.3, "lip_spread": 0.5},
    "disgust": {"brow_anger": 0.55, "lid_open": 0.7,
                "nose_wrinkle": 1.0, "smile": -0.45,
                "lid_lower_raise": 0.4, "gaze_x": 0.4},
    "contempt": {"brow_raise": 0.25, "lid_open": 0.75,
                 "nose_wrinkle": 0.35, "smile": 0.3,
                 "lip_press": 0.3, "gaze_x": 0.5, "gaze_y": 0.15},
    "suspicious": {"brow_anger": 0.35, "brow_raise": -0.2,
                   "lid_open": 0.55, "lid_lower_raise": 0.35,
                   "gaze_x": 0.65, "lip_press": 0.45, "smile": -0.12},
    "relief": {"brow_raise": 0.3, "brow_sad": 0.2, "lid_open": 0.7,
               "gaze_y": 0.2, "smile": 0.45, "cheek_raise": 0.4,
               "mouth_open": 0.15, "jaw_drop": 0.1},
}

# Viseme mouth shapes.  Jaw values mirror dialogue_timing.VISEME_JAW.
VISEMES = {
    "rest": {},
    "closed": {"lip_press": 0.55},
    "MBP": {"lip_press": 1.0, "mouth_open": 0.0, "jaw_drop": 0.0},
    "A": {"mouth_open": 0.9, "jaw_drop": 0.85, "lip_spread": 0.15},
    "E": {"mouth_open": 0.45, "jaw_drop": 0.35, "lip_spread": 0.65,
          "smile": 0.2},
    "I": {"mouth_open": 0.3, "jaw_drop": 0.22, "lip_spread": 0.85,
          "smile": 0.3},
    "O": {"mouth_open": 0.65, "jaw_drop": 0.62, "lip_round": 0.85},
    "U": {"mouth_open": 0.3, "jaw_drop": 0.22, "lip_round": 1.0},
    "FV": {"mouth_open": 0.18, "jaw_drop": 0.18, "lip_press": 0.4,
           "lip_spread": 0.3},
}
VISEME_JAW = {name: shape.get("jaw_drop", 0.0)
              for name, shape in VISEMES.items()}


def expression_channels(name):
    """Full channel dict for a library expression."""
    if name not in EXPRESSIONS:
        raise ValueError("unknown expression %r (have: %s)"
                         % (name, ", ".join(sorted(EXPRESSIONS))))
    return _full(EXPRESSIONS[name])


def viseme_channels(name):
    if name not in VISEMES:
        raise ValueError("unknown viseme %r (have: %s)"
                         % (name, ", ".join(sorted(VISEMES))))
    return _full(VISEMES[name])


def blend_channels(a, b, weight):
    """Lerp two channel dicts (partial dicts allowed), clamped."""
    w = clamp(weight, 0.0, 1.0)
    fa, fb = _full(a), _full(b)
    return {name: clamp(lerp(fa[name], fb[name], w), *CHANNELS[name])
            for name in CHANNELS}


def weighted_expressions(weights):
    """Weighted sum of library expressions, normalised.  Weights
    need not sum to 1; a zero/empty sum is neutral.  This is how
    'determined but tired' is authored: {determined: 2, tired: 1}."""
    total = sum(max(w, 0.0) for w in weights.values())
    if total <= 0:
        return expression_channels("neutral")
    out = {name: 0.0 for name in CHANNELS}
    for name, w in weights.items():
        if w <= 0:
            continue
        chans = expression_channels(name)
        for ch in CHANNELS:
            out[ch] += chans[ch] * (w / total)
    return {ch: clamp(out[ch], *CHANNELS[ch]) for ch in CHANNELS}


# ------------------------------------------------------------ state
@dataclass(frozen=True)
class FacialState:
    channels: dict
    expression: str = "neutral"
    viseme: str = "rest"
    viseme_weight: float = 0.0
    blink: float = 0.0            # 0 open .. 1 closed
    gaze: tuple = (0.3, 0.0)      # final gaze incl. saccades
    saccading: bool = False
    mode: str = "smooth"

    def __getitem__(self, channel):
        return self.channels[channel]

    @property
    def jaw_drop(self):
        return self.channels["jaw_drop"]

    @property
    def lid_open(self):
        return self.channels["lid_open"]

    def brow_state(self):
        return brow_state(self.channels)

    def to_face_rig_kwargs(self):
        """Kwargs for character.face_rig.Expression (lip channels
        dropped -- the 2D rig has no lip morphs yet)."""
        keep = ("brow_raise", "brow_anger", "brow_sad", "lid_open",
                "lid_lower_raise", "gaze_x", "gaze_y", "smile",
                "mouth_open", "jaw_drop", "nose_wrinkle",
                "cheek_raise")
        return {k: self.channels[k] for k in keep}


def brow_state(channels):
    """Derived brow geometry from channels: inner/outer brow
    height offsets (positive = raised) and inner-brow squeeze.
    Anger pulls inners down+together, sadness raises inners,
    raise lifts the whole brow (outer more than inner)."""
    c = _full(channels)
    inner = (0.55 * c["brow_raise"] - 0.9 * c["brow_anger"]
             + 0.85 * c["brow_sad"])
    outer = (0.85 * c["brow_raise"] - 0.25 * c["brow_anger"]
             - 0.35 * c["brow_sad"])
    return {"inner_raise": clamp(inner, -1.0, 1.0),
            "outer_raise": clamp(outer, -1.0, 1.0),
            "squeeze": clamp(c["brow_anger"] - 0.4 * c["brow_sad"],
                             0.0, 1.0),
            "asymmetry": clamp(outer - inner, -1.0, 1.0)}


def jaw_open(channels, viseme=None, viseme_weight=1.0):
    """Jaw opening 0..1: max of expression and viseme demand."""
    jaw = _full(channels)["jaw_drop"]
    if viseme is not None:
        jaw = max(jaw, VISEME_JAW[viseme]
                  * clamp(viseme_weight, 0.0, 1.0))
    return clamp(jaw, 0.0, 1.0)


# ------------------------------------------------------------ gaze
@dataclass(frozen=True)
class GazeState:
    x: float
    y: float
    saccading: bool = False       # mid-jump between fixations
    fixation: int = 0             # index of current fixation


def _lcg(seed):
    return (1103515245 * seed + 12345) & 0x7FFFFFFF


def _fixations(upto, seed):
    """Deterministic fixation schedule: (start, dx, dy) offsets
    around the gaze target.  Fixations last 0.7-2.3s (reading a
    face/street, not a radar sweep); offsets stay within +-0.22
    so saccades read as eye darts, not head turns."""
    out = [(0.0, 0.0, 0.0)]
    t = 0.0
    s = seed & 0x7FFFFFFF or 1
    while t < upto:
        s = _lcg(s)
        t += 0.7 + 1.6 * (s / 0x7FFFFFFF)
        s = _lcg(s)
        dx = (s / 0x7FFFFFFF - 0.5) * 0.44
        s = _lcg(s)
        dy = (s / 0x7FFFFFFF - 0.5) * 0.26
        out.append((t, dx, dy))
    return out


SACCADE_SECONDS = 0.045    # a real saccade is a ~30-50ms jump


def gaze_at(t, target=(0.3, 0.0), seed=0x51AB3, saccades=True):
    """Gaze point at time t around a target.  Between fixations
    the eye jumps in SACCADE_SECONDS (smoothstepped so the ends
    are not velocity pops); during fixation it holds still --
    eyes do not drift smoothly, that is the dead-eye tell."""
    tx, ty = target
    if not saccades or t <= 0:
        return GazeState(clamp(tx, -1.0, 1.0), clamp(ty, -1.0, 1.0))
    fixes = _fixations(t, seed)
    idx = max(i for i, f in enumerate(fixes) if f[0] <= t)
    start, dx, dy = fixes[idx]
    prev_dx, prev_dy = (fixes[idx - 1][1], fixes[idx - 1][2]) \
        if idx > 0 else (dx, dy)
    dt = t - start
    if idx > 0 and dt < SACCADE_SECONDS:
        k = smoothstep(dt / SACCADE_SECONDS)
        ox, oy = lerp(prev_dx, dx, k), lerp(prev_dy, dy, k)
        saccading = True
    else:
        ox, oy, saccading = dx, dy, False
    return GazeState(clamp(tx + ox, -1.0, 1.0),
                     clamp(ty + oy, -1.0, 1.0),
                     saccading=saccading, fixation=idx)


# ------------------------------------------------------------ tracks
def _check_mode(mode):
    if mode not in MODES:
        raise ValueError("mode must be one of %r, got %r"
                         % (MODES, mode))
    return mode


def sample_track(keys, t, mode="smooth", blend_seconds=0.18):
    """Sample a [(time, name), ...] key track.

    Returns (prev_name, current_name, weight) where weight is the
    blend toward current.  Smooth: weight eases 0->1 over
    blend_seconds after each key.  Replacement: weight is 1 from
    the key instant (held pose, instant swap) and prev == current.
    Before the first key the first name holds at weight 1.
    """
    _check_mode(mode)
    if not keys:
        raise ValueError("track needs at least one key")
    prev, cur, t_cur = keys[0][1], keys[0][1], keys[0][0]
    for start, name in keys:
        if t >= start:
            prev, cur, t_cur = cur, name, start
    if mode == "replacement" or t < keys[0][0]:
        return cur, cur, 1.0
    if blend_seconds <= 0:
        return cur, cur, 1.0
    return prev, cur, smoothstep((t - t_cur) / blend_seconds)


def expression_at(t, keys, mode="smooth", blend_seconds=0.35):
    """(channels, dominant_name, weight) for an expression track.
    Expression blends are slower than viseme blends by default --
    a mood change over 80ms reads as a glitch, not a feeling."""
    prev, cur, w = sample_track(keys, t, mode, blend_seconds)
    if prev == cur or w >= 1.0:
        return expression_channels(cur), cur, 1.0
    return blend_channels(expression_channels(prev),
                          expression_channels(cur), w), cur, w


def viseme_at(t, keys, mode="smooth", blend_seconds=0.09):
    """(mouth_channels, dominant_viseme, weight) for a viseme
    track [(time, viseme), ...].  Only MOUTH_CHANNELS are
    returned meaningful; coarticulation is the smooth blend."""
    prev, cur, w = sample_track(keys, t, mode, blend_seconds)
    if prev == cur or w >= 1.0:
        return viseme_channels(cur), cur, 1.0
    return blend_channels(viseme_channels(prev),
                          viseme_channels(cur), w), cur, w


def apply_viseme(channels, viseme, weight=1.0):
    """Overlay a viseme's mouth shape on expression channels.
    Mouth channels move toward the viseme by weight; jaw takes
    the max (see module docstring); brows/gaze/lids untouched."""
    out = _full(channels)
    shape = viseme_channels(viseme)
    w = clamp(weight, 0.0, 1.0)
    for ch in MOUTH_CHANNELS:
        if ch == "jaw_drop":
            out[ch] = max(out[ch], shape[ch] * w)
        elif ch == "smile":
            # viseme smile only adds; an expression frown survives
            out[ch] = clamp(out[ch] + shape[ch] * w * 0.6, -1.0, 1.0)
        else:
            out[ch] = lerp(out[ch], shape[ch], w)
    return out


def apply_blink(channels, blink):
    """Scale lids by blink closure 0..1.  A blink on already
    half-closed (tired/grief) lids closes what remains."""
    out = _full(channels)
    out["lid_open"] = clamp(out["lid_open"]
                            * (1.0 - clamp(blink, 0.0, 1.0)), 0.0, 1.25)
    return out


def facial_state_at(t, expression="determined", expression_keys=None,
                    viseme_keys=None, gaze_target=None,
                    mode="smooth", seed=0x51AB3, blink=True,
                    saccades=True):
    """Compose the full facial state at time t.

    ``expression`` is a library name or a channel dict;
    ``expression_keys`` / ``viseme_keys`` are timed tracks that
    override it.  Gaze target defaults to the expression's gaze.
    """
    _check_mode(mode)
    if expression_keys:
        channels, expr_name, _ = expression_at(t, expression_keys, mode)
    elif isinstance(expression, dict):
        channels, expr_name = _full(expression), "custom"
    else:
        channels, expr_name = expression_channels(expression), expression

    viseme_name, viseme_w = "rest", 0.0
    if viseme_keys:
        mouth, viseme_name, viseme_w = viseme_at(t, viseme_keys, mode)
        # overlay the blended mouth shape channel-wise
        for ch in MOUTH_CHANNELS:
            if ch == "jaw_drop":
                channels[ch] = max(channels[ch], mouth[ch])
            elif ch == "smile":
                channels[ch] = clamp(channels[ch]
                                     + mouth[ch] * 0.6, -1.0, 1.0) \
                    if mouth[ch] > 0 else channels[ch]
            else:
                channels[ch] = mouth[ch]

    target = gaze_target if gaze_target is not None else (
        channels["gaze_x"], channels["gaze_y"])
    gaze = gaze_at(t, target, seed=seed, saccades=saccades)
    channels["gaze_x"], channels["gaze_y"] = gaze.x, gaze.y

    blink_amount = blink_at(t) if blink else 0.0
    channels = apply_blink(channels, blink_amount)
    return FacialState(channels=channels, expression=expr_name,
                       viseme=viseme_name, viseme_weight=viseme_w,
                       blink=blink_amount, gaze=(gaze.x, gaze.y),
                       saccading=gaze.saccading, mode=mode)


# ------------------------------------------------------------ controller
@dataclass
class FacialController:
    """Stateful performer.  set_expression / set_viseme name the
    target; update(dt) travels there -- eased at ``rate`` in
    smooth mode, instant swap in replacement mode.  Blink and
    saccades layer on top in both modes (life, not pose)."""
    mode: str = "smooth"
    expression: str = "determined"
    viseme: str = "rest"
    rate: float = 6.0           # smooth approach rate, 1/second
    seed: int = 0x51AB3
    _channels: dict = field(default=None, repr=False)
    _target: dict = field(default=None, repr=False)
    _time: float = 0.0
    _viseme_weight: float = 0.0

    def __post_init__(self):
        _check_mode(self.mode)
        self._channels = expression_channels(self.expression)
        self._target = dict(self._channels)

    def set_expression(self, name):
        self.expression = name
        self._retarget()
        return self

    def set_viseme(self, name, weight=1.0):
        if name not in VISEMES:
            raise ValueError("unknown viseme %r" % name)
        self.viseme = name
        self._viseme_weight = clamp(weight, 0.0, 1.0)
        self._retarget()
        return self

    def _retarget(self):
        target = expression_channels(self.expression)
        if self._viseme_weight > 0:
            target = apply_viseme(target, self.viseme,
                                  self._viseme_weight)
        self._target = target
        if self.mode == "replacement":
            self._channels = dict(target)

    def update(self, dt):
        if dt < 0:
            raise ValueError("dt must be >= 0")
        self._time += dt
        if self.mode == "smooth" and dt > 0:
            # exponential approach: fast start, soft arrival, no
            # overshoot, frame-rate independent
            k = 1.0 - math.exp(-self.rate * dt)
            self._channels = blend_channels(self._channels,
                                            self._target, k)
        channels = dict(self._channels)
        gaze = gaze_at(self._time,
                       (channels["gaze_x"], channels["gaze_y"]),
                       seed=self.seed)
        channels["gaze_x"], channels["gaze_y"] = gaze.x, gaze.y
        blink_amount = blink_at(self._time)
        channels = apply_blink(channels, blink_amount)
        return FacialState(channels=channels,
                           expression=self.expression,
                           viseme=self.viseme,
                           viseme_weight=self._viseme_weight,
                           blink=blink_amount, gaze=(gaze.x, gaze.y),
                           saccading=gaze.saccading, mode=self.mode)
