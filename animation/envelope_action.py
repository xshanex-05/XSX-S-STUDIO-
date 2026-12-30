"""Envelope interaction (Phase 5): grip -> pocket -> pat.

One continuous performance sampled by u 0..1:
  0.00-0.16  grip firms, letter lifts from carry height
  0.16-0.36  fingers adjust (loosen, shuffle, regrip), letter turns
             upright and aligns with the pocket mouth
  0.36-0.62  slide into the coat pocket, pocket flap lifted by the
             letter's corner, visible length shrinking
  0.62-0.76  fingers release, hand withdraws, flap settles with a
             small overshoot bounce
  0.76-1.00  open palm pats the pocket twice, letter gone inside

Positions are body space (head units, x forward).  The pocket mouth
sits on the near hip; the renderer clips the letter behind the pocket
front panel by `visible` and draws the flap at `pocket_flap` lift.
"""
from __future__ import annotations

from dataclasses import dataclass

from animation.hand_actions import finger_adjust, grip_curl, keyframe_track, pat_press

POCKET = (0.36, 3.66)          # pocket mouth centre, near hip
CARRY = (0.74, 3.06)           # envelope centre while walking
ENVELOPE_W = 0.86              # head units (Phase 6: 0.98 read as a
ENVELOPE_H = 0.56              # placard against a 1.0-unit-wide torso)

STAGES = [
    (0.00, "GRIP / CARRY"),
    (0.20, "LIFT"),
    (0.40, "FINGERS ADJUST"),
    (0.58, "SLIDE INTO POCKET"),
    (0.78, "WITHDRAW / FLAP SETTLE"),
    (0.96, "PAT POCKET"),
]


@dataclass
class EnvelopeState:
    centre: tuple = CARRY
    angle: float = -10.0        # degrees, + clockwise on screen
    visible: float = 1.0        # fraction outside the pocket
    flap_lift: float = 0.0      # envelope's own flap corner lifting
    pocket_flap: float = 0.0    # coat pocket flap lift 0..1 (+overshoot)
    wrist: tuple = (0.56, 3.10)
    hand_angle: float = -8.0
    curl: float = 0.82
    adjust: tuple = (0.0, 0.0, 0.0, 0.0)
    pat: float = 0.0
    in_pocket: bool = False


def envelope_state(u):
    u = max(0.0, min(1.0, u))
    centre = keyframe_track([
        (0.00, CARRY),
        (0.16, (0.78, 2.86)),                 # lift
        (0.36, (0.66, 3.02)),                 # turn + align
        (0.50, (0.50, 3.42)),                 # corner enters mouth
        (0.62, (0.385, 3.98)),                # slid home, top below mouth
        (1.00, (0.385, 4.02)),                # settled inside
    ], u)
    angle = keyframe_track([
        (0.00, -10.0), (0.16, -18.0), (0.36, -78.0),
        (0.50, -85.0), (0.62, -88.0), (1.00, -88.0),
    ], u)
    visible = keyframe_track([
        (0.00, 1.0), (0.44, 1.0), (0.62, 0.16), (0.70, 0.05), (1.00, 0.0),
    ], u)
    # wrist rides the letter's top edge while gripping, then leaves:
    # up and back, returning flat over the pocket for the pat
    wrist = keyframe_track([
        (0.00, (0.47, 3.12)),
        (0.16, (0.52, 2.94)),
        (0.36, (0.46, 2.80)),
        (0.50, (0.40, 3.12)),
        (0.62, (0.37, 3.44)),
        (0.74, (0.58, 3.18)),                 # withdraw clear
        (0.84, (0.44, 3.58)),                 # palm over pocket
        (1.00, (0.46, 3.56)),
    ], u)
    hand_angle = keyframe_track([
        (0.00, -8.0), (0.36, -52.0), (0.62, -68.0),
        (0.74, -30.0), (0.84, 6.0), (1.00, 4.0),
    ], u)
    pocket_flap = keyframe_track([
        (0.00, 0.0), (0.44, 0.05), (0.54, 0.85),   # letter lifts flap
        (0.64, 0.55), (0.72, -0.10),               # settle overshoot
        (0.80, 0.04), (0.88, 0.0), (1.00, 0.0),
    ], u)
    flap_lift = keyframe_track([
        (0.00, 0.0), (0.22, 0.35), (0.34, 0.08), (1.00, 0.0),
    ], u)
    pat = pat_press(u)
    if pat > 0:      # palm presses INTO the pocket on each pat
        wrist = (wrist[0] - 0.035 * pat, wrist[1] + 0.045 * pat)
    return EnvelopeState(
        centre=centre, angle=angle, visible=visible, flap_lift=flap_lift,
        pocket_flap=pocket_flap, wrist=wrist, hand_angle=hand_angle,
        curl=grip_curl(u), adjust=tuple(finger_adjust(u)), pat=pat,
        in_pocket=visible < 0.06)


# ------------------------------------------------- v16 pocket insertion
# The v15 demo slid the envelope down-right to the hip while its
# alpha faded (body3d centre chest -> [0.26, 3.55, 0.20], prop_a
# 1-a^3): it read as a slide to the hip, not into a pocket, and the
# grip/normal hands alpha-crossfaded (ghost double hands).
#
# v16 choreography, authored here in body-rest coordinates
# (x right, y up, z front; coat pocket flaps sit at x=+-0.395,
# y=3.42 in character/body3d).  The LEFT pocket is used: the scarf
# tail hangs over the right/centre front and would hide the insert.
#   7.70-8.02  both hands carry the envelope down-left, rolling it
#              so the bottom-left corner leads toward the mouth
#   8.02-8.20  align: leading corner touches the pocket mouth,
#              flap lifts
#   8.08-8.34  left hand releases (single-mesh pose blend in the
#              demo: normal hand morphs from the grip pose while
#              its wrist withdraws and the curl opens -- no alpha
#              crossfade of two hands)
#   8.20-8.62  right hand pushes the envelope along the pocket
#              axis (down, slightly left, back into the coat);
#              the demo clips envelope geometry at the mouth
#              plane, so the visible length shrinks progressively
#              behind the flap/coat front -- occlusion, not alpha
#   8.35-8.60  right fingers slip off the top edge and hover at
#              the mouth while the last stub slides in
#   8.45-8.72  right hand releases the same way, withdraws
#              (morph completes before body3d stops emitting
#              grip meshes at envelope_away ~0.997)
#   8.62-8.88  flap settles shut
#   8.78-9.20  left palm pats the pocket twice, then hangs
# The envelope never fades and never pops: its clipped visible
# area shrinks continuously to zero at the mouth plane.

POCKET_MOUTH = (-0.395, 3.47, 0.36)   # left coat pocket mouth
POCKET_FLAP_CENTRE = (-0.395, 3.42, 0.30)
# slide direction into the pocket (down, slightly left, back)
POCKET_AXIS = (-0.113, -0.939, -0.329)
# clip plane through the mouth; keep the side the normal points
# to (up/front, out of the pocket).  Near-horizontal line in
# projection, aligned with the flap's top edge.
POCKET_CLIP_NORMAL = (0.12, 1.0, 0.35)
ENVELOPE_CHEST = (0.0, 4.18, 0.55)    # body3d chest-read centre
INSERT_T0, INSERT_T1 = 7.70, 9.20     # authored window


def _ss(a, b, x):
    k = max(0.0, min(1.0, (x - a) / (b - a)))
    return k * k * k * (k * (k * 6 - 15) + 10)


@dataclass
class PocketInsertion:
    centre: tuple = ENVELOPE_CHEST
    roll_deg: float = 0.0        # + = right edge up, left corner leads
    clip_active: bool = False    # clip at the mouth plane
    flap_lift: float = 0.0       # 0 shut .. 1 lifted clear
    left_release: float = 0.0    # 0 grip pose .. 1 normal hand
    right_release: float = 0.0
    right_decouple: float = 0.0  # fingers slip off the top edge
    pat: float = 0.0             # palm press amount over the pocket
    stage: str = "READ"


def pocket_insertion(t):
    """Authored put-away state at demo time t (seconds)."""
    contact = (-0.251, 3.849, 0.50)
    gone = tuple(contact[i] + POCKET_AXIS[i] * 0.88
                 for i in range(3))
    # insert segment is LINEAR: a smootherstep slide barely
    # moves for the first third then collapses the visible stub
    # in ~6 frames; a steady push shrinks it gradually, and the
    # right fingers decoupling masks the end of the slide
    centre = keyframe_track([
        (7.70, ENVELOPE_CHEST, "smoother"),
        (8.02, (-0.10, 3.92, 0.56), "smoother"),
        (8.20, contact, "linear"),
        (8.62, gone, "smoother"),
        (9.20, gone),
    ], t)
    roll = keyframe_track([
        (7.70, 0.0, "smoother"), (8.02, 28.0, "smoother"),
        (8.20, 35.0, "linear"), (8.62, 60.0, "smoother"),
        (9.20, 60.0),
    ], t)
    flap = _ss(8.02, 8.25, t) * (1.0 - _ss(8.62, 8.88, t))
    # two pat presses once the flap has settled
    pat = 0.0
    for tc in (8.94, 9.06):
        d = (t - tc) / 0.07
        if abs(d) < 1.0:
            pat = max(pat, 1.0 - d * d)
    if t < 7.70:
        stage = "READ"
    elif t < 8.02:
        stage = "APPROACH POCKET"
    elif t < 8.20:
        stage = "CORNER AT MOUTH"
    elif t < 8.62:
        stage = "INSERT"
    elif t < 8.88:
        stage = "RELEASE / FLAP SETTLE"
    elif t < 9.20:
        stage = "PAT POCKET"
    else:
        stage = "AWAY"
    return PocketInsertion(
        centre=tuple(centre), roll_deg=roll,
        clip_active=t >= 8.18, flap_lift=flap,
        left_release=_ss(8.08, 8.34, t),
        right_release=_ss(8.45, 8.72, t),
        right_decouple=_ss(8.35, 8.60, t),
        pat=pat, stage=stage)


def pocket_takeout(t):
    """Symmetric take-out: the insertion played in reverse over
    the same window (the demo has no take-out beat; this keeps the
    reverse performance authored and testable rather than ad hoc).
    Releases become grips in reverse order automatically."""
    return pocket_insertion(INSERT_T0 + INSERT_T1 - t)
