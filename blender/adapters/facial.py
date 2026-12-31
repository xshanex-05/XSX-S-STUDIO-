"""Facial performance -> shape keys + replacement parts.

Two Blender dialects, one contract (see FacialReplacementContract):

* Morph rig: signed channels split into 0..1 shape keys.  A smile
  channel of -0.4 is ``face_frown = 0.4``, never a negative shape
  key value (Blender allows those, but a rig authored 0..1 reads
  negative as a bug, and replacement parts cannot be negative).
* Replacement animation (clay / cut-out / printed parts): the face
  is a set of discrete pieces swapped on held poses.  Mouth part
  follows the viseme first (dialogue owns the mouth), then the
  expression's mouth shape; brow/eye/gaze parts follow thresholds
  with a dead zone, so a channel drifting 0.49 -> 0.51 across a
  hold does not flicker parts every pose.

Thresholds are module constants, not magic numbers buried in code,
because they are art direction: a production that wants a wider
dead zone changes one place and every shot follows.
"""
from __future__ import annotations

from animation.facial import FacialState, facial_state_at

from .contracts import FacialReplacementContract, clamp01

__all__ = [
    "facial_state_to_contract", "facial_contract_at",
    "channels_to_shape_keys", "channels_to_parts",
    "SHAPE_KEY_PREFIX",
]

SHAPE_KEY_PREFIX = "face_"

# Replacement-part thresholds (channel units, see animation.facial
# CHANNELS ranges).  Between the paired values the part holds its
# neutral piece -- the dead zone.
BROW_ANGER_AT = 0.45
BROW_SAD_AT = 0.45
BROW_RAISE_AT = 0.45
BROW_LOWER_AT = -0.35
EYES_CLOSED_AT = 0.18      # lid_open at/below -> closed piece
EYES_HALF_AT = 0.55
EYES_WIDE_AT = 1.05
GAZE_SIDE_AT = 0.45        # |gaze_x| beyond -> side piece
GAZE_UP_AT = -0.4
GAZE_DOWN_AT = 0.45
MOUTH_OPEN_AT = 0.55
MOUTH_SLIGHT_AT = 0.18
SMILE_AT = 0.4
FROWN_AT = -0.35
LIP_PRESS_AT = 0.6
LIP_ROUND_AT = 0.55
LIP_SPREAD_AT = 0.55


def channels_to_shape_keys(channels):
    """Signed facial channels -> {shape_key_name: 0..1}."""
    c = dict(channels)

    def pos(name):
        return clamp01(c.get(name, 0.0))

    def neg(name):
        return clamp01(-c.get(name, 0.0))

    keys = {
        "brow_raise": pos("brow_raise"),
        "brow_lower": neg("brow_raise"),
        "brow_anger": pos("brow_anger"),
        "brow_sad": pos("brow_sad"),
        # lid_open 1 = open, so the morph is the closure amount;
        # >1 (startled) becomes its own wide key
        "lid_close": clamp01(1.0 - c.get("lid_open", 1.0)),
        "lid_wide": clamp01(c.get("lid_open", 1.0) - 1.0),
        "lid_lower_raise": pos("lid_lower_raise"),
        "gaze_right": pos("gaze_x"),
        "gaze_left": neg("gaze_x"),
        "gaze_down": pos("gaze_y"),
        "gaze_up": neg("gaze_y"),
        "smile": pos("smile"),
        "frown": neg("smile"),
        "mouth_open": pos("mouth_open"),
        "jaw_drop": pos("jaw_drop"),
        "nose_wrinkle": pos("nose_wrinkle"),
        "cheek_raise": pos("cheek_raise"),
        "lip_press": pos("lip_press"),
        "lip_round": pos("lip_round"),
        "lip_spread": pos("lip_spread"),
    }
    return {SHAPE_KEY_PREFIX + name: value
            for name, value in sorted(keys.items())}


def _mouth_part(channels, viseme):
    # Dialogue owns the mouth: a real viseme piece beats whatever
    # the expression channels suggest.
    if viseme and viseme not in ("rest",):
        return "mouth_viseme_" + str(viseme).lower()
    c = channels
    if c.get("lip_press", 0.0) >= LIP_PRESS_AT:
        return "mouth_pressed"
    if c.get("lip_round", 0.0) >= LIP_ROUND_AT:
        return "mouth_round"
    if c.get("mouth_open", 0.0) >= MOUTH_OPEN_AT:
        return "mouth_open"
    if c.get("smile", 0.0) >= SMILE_AT:
        return "mouth_smile"
    if c.get("smile", 0.0) <= FROWN_AT:
        return "mouth_frown"
    if c.get("lip_spread", 0.0) >= LIP_SPREAD_AT:
        return "mouth_spread"
    if c.get("mouth_open", 0.0) >= MOUTH_SLIGHT_AT:
        return "mouth_slight"
    return "mouth_rest"


def _brow_part(channels):
    c = channels
    # Strongest signal wins; anger/sadness are shapes, raise/lower
    # are positions, and a raised angry brow reads angry first.
    candidates = (
        (c.get("brow_anger", 0.0) - BROW_ANGER_AT, "brow_angry"),
        (c.get("brow_sad", 0.0) - BROW_SAD_AT, "brow_sad"),
        (c.get("brow_raise", 0.0) - BROW_RAISE_AT, "brow_raised"),
        (BROW_LOWER_AT - c.get("brow_raise", 0.0), "brow_lowered"),
    )
    best = max(candidates)
    return best[1] if best[0] >= 0.0 else "brow_neutral"


def _eye_part(channels):
    lid = channels.get("lid_open", 1.0)
    if lid <= EYES_CLOSED_AT:
        return "eyes_closed"
    if lid <= EYES_HALF_AT:
        return "eyes_half"
    if lid >= EYES_WIDE_AT:
        return "eyes_wide"
    return "eyes_open"


def _gaze_part(gaze):
    x, y = gaze
    if y <= GAZE_UP_AT:
        vertical = "up"
    elif y >= GAZE_DOWN_AT:
        vertical = "down"
    else:
        vertical = ""
    if x >= GAZE_SIDE_AT:
        horizontal = "right"
    elif x <= -GAZE_SIDE_AT:
        horizontal = "left"
    else:
        horizontal = ""
    parts = [p for p in (vertical, horizontal) if p]
    return "gaze_" + ("_".join(parts) if parts else "centre")


def channels_to_parts(channels, viseme="rest", gaze=(0.3, 0.0)):
    """(mouth, brow, eye, gaze) replacement part names."""
    return (_mouth_part(channels, viseme), _brow_part(channels),
            _eye_part(channels), _gaze_part(gaze))


def facial_state_to_contract(state, frame=None, time=None):
    """FacialState -> FacialReplacementContract."""
    if not isinstance(state, FacialState):
        raise TypeError("state must be a FacialState")
    mouth, brow, eye, gaze = channels_to_parts(
        state.channels, viseme=state.viseme, gaze=state.gaze)
    return FacialReplacementContract(
        expression=state.expression, viseme=state.viseme,
        mode=state.mode, channels=dict(state.channels),
        shape_keys=channels_to_shape_keys(state.channels),
        mouth_part=mouth, brow_part=brow, eye_part=eye,
        gaze_part=gaze, blink=state.blink, gaze=state.gaze,
        frame=frame, time=time)


def facial_contract_at(t, frame=None, **facial_kw):
    """Sample animation.facial at ``t`` straight to a contract.
    Keyword arguments pass through to facial_state_at (expression,
    expression_keys, viseme_keys, mode, seed, ...).  Replacement
    mode is the stop-motion default the caller opts into; smooth
    stays available for dialogue."""
    state = facial_state_at(t, **facial_kw)
    return facial_state_to_contract(state, frame=frame, time=t)
