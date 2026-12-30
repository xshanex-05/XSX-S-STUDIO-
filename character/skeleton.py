"""Full-body skeleton + proportions (Phase 5).

Body space is measured in HEAD UNITS so proportion is explicit and
auditable: crown y=0.28 (hat above it), chin y=1.28, sole y=7.25.
Crown-to-sole is 6.97 head units and hat-to-sole ~7.3 -- the Phase 3/4
upper-body framing reused face-rig scale for the whole figure and read
bobblehead (~3.6 heads); here the head rig is drawn at HEAD_RIG_SCALE
of body scale so its 1.84-unit crown-to-chin becomes exactly 1.0 head
unit, keeping the long tapered face at believable full-body size.

x is forward (the detective walks toward screen right), y is down.
Near side = camera side, far side is offset back/up slightly and
shaded darker by the body renderer -- a profile walk with a
three-quarter read, not a flat paper cut-out.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

HEAD_UNITS_TALL = 7.3          # hat crown to sole, in head lengths
CROWN_Y = 0.28
CHIN_Y = 1.28                  # crown->chin = 1.00 head unit
NECK_Y = 1.46
SHOULDER_Y = 1.62
WAIST_Y = 2.86
HIP_Y = 3.38
KNEE_Y = 5.02
ANKLE_Y = 6.94
SOLE_Y = 7.25
HEAD_RIG_SCALE = 1.0 / 1.84    # face-rig units -> body head units

THIGH = 1.82
SHIN = 1.84
UPPER_ARM = 1.12
FOREARM = 1.04
STRIDE = 0.56                  # half stride length, head units
GROUND_Y = SOLE_Y


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def two_bone_ik(root, target, len_a, len_b, bend=1.0):
    """Knee/elbow position for a two-segment limb.

    bend=+1 puts the middle joint forward of the root->target line
    (knee), bend=-1 behind it (elbow when the forearm reaches forward).
    The target is pulled inside reach so the limb never hyperextends
    or pops straight -- a locked-straight leg is the classic stiff-walk
    tell, so reach is capped at 97% of full extension.
    """
    dx, dy = target[0] - root[0], target[1] - root[1]
    dist = math.hypot(dx, dy) or 1e-9
    max_reach = (len_a + len_b) * 0.995
    min_reach = abs(len_a - len_b) * 1.05 + 0.05
    dist = clamp(dist, min_reach, max_reach)
    ux, uy = dx / (math.hypot(dx, dy) or 1e-9), dy / (math.hypot(dx, dy) or 1e-9)
    # distance from root to the foot of the perpendicular
    a = (len_a ** 2 - len_b ** 2 + dist ** 2) / (2 * dist)
    h = math.sqrt(max(len_a ** 2 - a ** 2, 0.0))
    # perpendicular, rotated so bend=+1 is screen-forward (+x side)
    px, py = uy * bend, -ux * bend
    return (root[0] + ux * a + px * h, root[1] + uy * a + py * h)


@dataclass
class Limb:
    root: tuple
    mid: tuple          # knee / elbow
    end: tuple          # ankle / wrist
    foot_angle: float = 0.0     # degrees, + = toe down (toe-off)
    contact: float = 0.0        # 0 swing .. 1 full weight on this foot
    toe: tuple = (0.0, 0.0)
    heel: tuple = (0.0, 0.0)


@dataclass
class Pose:
    """One posed frame of the skeleton, all in body space."""
    phase: float = 0.0              # walk cycle 0..1
    amplitude: float = 1.0          # 1 full stride .. 0 standing
    hip: tuple = (0.0, HIP_Y)
    shoulder_c: tuple = (0.0, SHOULDER_Y)
    neck: tuple = (0.02, NECK_Y)
    head_c: tuple = (0.02, CROWN_Y)     # crown anchor for the head rig
    torso_lean: float = 0.0             # radians, + forward
    hip_roll: float = 0.0               # counter-rotation read (profile)
    shoulder_roll: float = 0.0
    weight_shift: float = 0.0           # -1 far foot .. +1 near foot
    bob: float = 0.0
    leg_near: Limb = None
    leg_far: Limb = None
    arm_near: Limb = None
    arm_far: Limb = None
    label: str = "STANDING"
    joints: dict = field(default_factory=dict)

    def joint(self, name):
        return self.joints[name]
