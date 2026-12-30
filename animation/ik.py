"""Two-bone IK with pole control, joint limits and FK/IK blending.

Pure python, deterministic, dimension-agnostic: points are 2- or
3-tuples and every solve stays in the caller's space.  This is the
general solver the character-motion / hand / facial layers build
on; ``character.skeleton.two_bone_ik`` remains the small 2D helper
the walk cycle already uses (it returns only the mid joint and
caps reach at 99.5% -- here the caller gets the clamped end point,
whether the target was reached, and *why* not).

Conventions
-----------
* ``flexion_deg`` is the bend at the mid joint: 0 = straight limb,
  larger = more folded.  Joint limits are expressed in flexion,
  which is how knees/elbows/fingers are actually art-directed.
* ``pole`` is a *point* the mid joint is pulled toward (the classic
  pole-vector target: in front of the knee, behind/below the
  elbow).  Without a pole, ``bend`` picks a side: in 2D, +1 puts
  the mid joint screen-forward of the root->target line (knee),
  -1 behind it (elbow), matching ``character.skeleton``.  In 3D
  without a pole the bend plane is built from ``bend_axis``.
* Targets outside reach (or inside the fold limit) are clamped
  along the root->target line; the result reports ``reached`` and
  ``limited`` instead of silently stretching the limb.  Segment
  lengths in a result are always exact.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from character.skeleton import clamp, lerp

_EPS = 1e-9


# ------------------------------------------------------------ vectors
def _check(*points):
    dim = len(points[0])
    if dim not in (2, 3):
        raise ValueError("points must be 2D or 3D, got %dD" % dim)
    for p in points:
        if len(p) != dim:
            raise ValueError("point dimensions do not match")
    return dim


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _scale(a, s):
    return tuple(x * s for x in a)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _len(a):
    return math.sqrt(_dot(a, a))


def _unit(a, fallback=None):
    n = _len(a)
    if n < _EPS:
        return fallback
    return _scale(a, 1.0 / n)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def distance(a, b):
    _check(a, b)
    return _len(_sub(a, b))


def lerp_point(a, b, t):
    _check(a, b)
    return tuple(lerp(x, y, t) for x, y in zip(a, b))


# ------------------------------------------------------------ limits
@dataclass(frozen=True)
class JointLimits:
    """Flexion limits at the mid joint, degrees (0 = straight).

    The defaults keep a whisper of bend at full reach (a locked
    straight knee/elbow reads stiff and pops through the pole
    plane) and stop the fold before the segments interpenetrate.
    Pass ``limits=None`` to a solve for the mathematical limits.
    """
    min_flexion_deg: float = 2.0
    max_flexion_deg: float = 160.0

    def __post_init__(self):
        if not 0.0 <= self.min_flexion_deg <= self.max_flexion_deg <= 180.0:
            raise ValueError("need 0 <= min <= max <= 180 flexion")

    def clamp_flexion(self, flexion_deg):
        return clamp(flexion_deg, self.min_flexion_deg,
                     self.max_flexion_deg)

    def reach_range(self, len_a, len_b):
        """(min, max) root->end distance these limits allow.

        dist^2 = a^2 + b^2 + 2ab*cos(flexion): straight (flexion 0)
        is full reach, folding brings the end closer.
        """
        def dist(flex_deg):
            c = math.cos(math.radians(flex_deg))
            return math.sqrt(max(len_a ** 2 + len_b ** 2
                                 + 2.0 * len_a * len_b * c, 0.0))
        return dist(self.max_flexion_deg), dist(self.min_flexion_deg)


# Anatomical presets (flexion degrees).  Knees/elbows hyperextend
# a few degrees in life; the small positive minimum is the
# anti-pop guard, not anatomy.
KNEE_LIMITS = JointLimits(2.0, 145.0)
ELBOW_LIMITS = JointLimits(2.0, 150.0)
FINGER_LIMITS = JointLimits(0.0, 110.0)


def flexion_angle(root, mid, end):
    """Flexion at ``mid`` in degrees: 0 straight, 180 folded flat."""
    _check(root, mid, end)
    u = _unit(_sub(root, mid))
    v = _unit(_sub(end, mid))
    if u is None or v is None:
        return 0.0
    interior = math.degrees(math.acos(clamp(_dot(u, v), -1.0, 1.0)))
    return 180.0 - interior


def apply_joint_limits(flexion_deg, limits):
    """Clamp a flexion angle; returns (clamped, was_limited)."""
    if limits is None:
        return clamp(flexion_deg, 0.0, 180.0), False
    out = limits.clamp_flexion(flexion_deg)
    return out, out != flexion_deg


# ------------------------------------------------------------ solver
@dataclass(frozen=True)
class IKResult:
    root: tuple
    mid: tuple            # knee / elbow
    end: tuple            # clamped end actually achieved
    target: tuple         # target as requested
    reached: bool         # end == target (within tolerance)
    limited: bool         # joint limits / reach clamped the target
    flexion_deg: float
    extension: float      # root->end / (len_a + len_b), 0..1
    pole_direction: tuple  # unit dir root->target line -> mid joint

    @property
    def chain(self):
        return (self.root, self.mid, self.end)

    @property
    def error(self):
        return distance(self.end, self.target)


def _pole_direction(root, target, axis, pole, bend, bend_axis):
    """Unit direction perpendicular to ``axis`` toward the pole."""
    dim = len(root)
    if pole is not None:
        # component of (pole - root) perpendicular to the limb axis
        rel = _sub(pole, root)
        perp = _sub(rel, _scale(axis, _dot(rel, axis)))
        unit = _unit(perp)
        if unit is not None:
            return unit
        # pole on the limb line: fall through to the bend side
    if dim == 2:
        # bend=+1 forward (+x side of a downward limb), as skeleton
        return (axis[1] * bend, -axis[0] * bend)
    ref = bend_axis if bend_axis is not None else (0.0, 0.0, 1.0)
    perp = _sub(ref, _scale(axis, _dot(ref, axis)))
    unit = _unit(perp)
    if unit is None:                      # axis parallel to ref
        ref = (0.0, 1.0, 0.0)
        perp = _sub(ref, _scale(axis, _dot(ref, axis)))
        unit = _unit(perp, fallback=(1.0, 0.0, 0.0))
    return _scale(unit, 1.0 if bend >= 0 else -1.0)


def two_bone_ik(root, target, len_a, len_b, pole=None, bend=1.0,
                bend_axis=None, limits=JointLimits()):
    """Solve a two-segment chain root -> mid -> end toward target.

    ``pole`` (a point) orients the bend plane; ``bend`` (+1/-1) is
    the fallback side when no pole is given or the pole lies on
    the limb line.  ``limits`` clamps flexion (hence reach); the
    returned end is the closest legal point on the root->target
    line and ``reached`` says whether that is the target itself.
    """
    dim = _check(root, target)
    if pole is not None:
        _check(root, pole)
    if len_a <= 0 or len_b <= 0:
        raise ValueError("segment lengths must be positive")
    root = tuple(float(v) for v in root)
    target = tuple(float(v) for v in target)

    delta = _sub(target, root)
    dist = _len(delta)
    if dist < _EPS:
        # target on the root: fold toward the pole side, end held
        # at the minimum legal reach along the pole direction
        axis = _pole_direction(root, target, (1.0,) + (0.0,) * (dim - 1),
                               pole, bend, bend_axis)
        dist = 0.0
    else:
        axis = _scale(delta, 1.0 / dist)

    if limits is None:
        min_reach, max_reach = abs(len_a - len_b), len_a + len_b
    else:
        min_reach, max_reach = limits.reach_range(len_a, len_b)
    clamped = clamp(dist, min_reach, max_reach)
    limited = abs(clamped - dist) > 1e-9
    end = _add(root, _scale(axis, clamped))

    # law of cosines: foot of perpendicular + height off the line
    a = (len_a ** 2 - len_b ** 2 + clamped ** 2) / (2.0 * clamped) \
        if clamped > _EPS else 0.0
    h = math.sqrt(max(len_a ** 2 - a ** 2, 0.0))
    pole_dir = _pole_direction(root, target, axis, pole, bend, bend_axis)
    mid = _add(_add(root, _scale(axis, a)), _scale(pole_dir, h))

    return IKResult(
        root=root, mid=mid, end=end, target=target,
        reached=distance(end, target) <= 1e-9,
        limited=limited,
        flexion_deg=flexion_angle(root, mid, end),
        extension=clamped / (len_a + len_b),
        pole_direction=pole_dir,
    )


# ------------------------------------------------------------ FK + blend
@dataclass(frozen=True)
class FKPose:
    root: tuple
    mid: tuple
    end: tuple
    flexion_deg: float

    @property
    def chain(self):
        return (self.root, self.mid, self.end)


def fk_chain(root, len_a, len_b, root_angle_deg, flexion_deg,
             bend=1.0, limits=None):
    """2D forward kinematics.  Angles are degrees from +x, turning
    toward +y (screen-clockwise in body space, y down).  Positive
    flexion folds the second segment back against ``bend``: with
    bend=+1 (knee) the shin trails behind the thigh direction."""
    _check(root)
    if len(root) != 2:
        raise ValueError("fk_chain is 2D; use explicit points in 3D")
    flex, _ = apply_joint_limits(flexion_deg, limits)
    a0 = math.radians(root_angle_deg)
    a1 = a0 - bend * math.radians(flex)
    mid = (root[0] + len_a * math.cos(a0), root[1] + len_a * math.sin(a0))
    end = (mid[0] + len_b * math.cos(a1), mid[1] + len_b * math.sin(a1))
    return FKPose(tuple(root), mid, end, flex)


def _chain_of(pose):
    if isinstance(pose, (IKResult, FKPose)):
        return pose.chain
    root, mid, end = pose
    return tuple(root), tuple(mid), tuple(end)


def blend_fk_ik(fk, ik, weight, len_a=None, len_b=None, limits=None):
    """Blend an FK chain and an IK chain, weight 0=FK .. 1=IK.

    A naive point lerp shrinks both segments mid-blend.  Instead
    the blended end point is solved exactly with the blended mid
    point as pole, so segment lengths stay exact at every weight
    and weight 0 / 1 reproduce the FK / IK chains.  Lengths are
    measured from the FK chain unless given.
    """
    w = clamp(weight, 0.0, 1.0)
    f_root, f_mid, f_end = _chain_of(fk)
    i_root, i_mid, i_end = _chain_of(ik)
    _check(f_root, i_root)
    if len_a is None:
        len_a = distance(f_root, f_mid)
    if len_b is None:
        len_b = distance(f_mid, f_end)
    root = lerp_point(f_root, i_root, w)
    end = lerp_point(f_end, i_end, w)
    pole = lerp_point(f_mid, i_mid, w)
    return two_bone_ik(root, end, len_a, len_b, pole=pole,
                       limits=limits)


# ------------------------------------------------------------ targets
@dataclass(frozen=True)
class FootTarget:
    """Where a foot should plant.  ``position`` is the sole contact
    point; ``ankle_offset`` (caller space) lifts it to the ankle
    joint the leg chain actually reaches for -- e.g. (0, -0.31) in
    2D body space (y down), (0, 0.17, 0) in 3D (y up).  Pitch is
    heel-toe roll (+ toe down / toe-off), roll is lateral tilt;
    ``weight`` is the FK/IK blend weight for this target."""
    position: tuple
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    weight: float = 1.0
    ankle_offset: tuple = None

    def ankle(self):
        if self.ankle_offset is None:
            return tuple(self.position)
        return _add(self.position, self.ankle_offset)


@dataclass(frozen=True)
class HandTarget:
    """Where a hand should reach.  ``position`` is the palm/grip
    point; ``wrist_offset`` shifts it to the wrist joint.
    ``orientation`` is (pitch, yaw, roll) degrees for the hand
    frame; ``weight`` is the FK/IK blend weight."""
    position: tuple
    orientation: tuple = (0.0, 0.0, 0.0)
    weight: float = 1.0
    wrist_offset: tuple = None

    def wrist(self):
        if self.wrist_offset is None:
            return tuple(self.position)
        return _add(self.position, self.wrist_offset)


@dataclass(frozen=True)
class LimbSolution:
    """An IK result plus the end-effector frame it was solved for."""
    ik: IKResult
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    yaw_deg: float = 0.0
    weight: float = 1.0

    @property
    def root(self):
        return self.ik.root

    @property
    def mid(self):
        return self.ik.mid

    @property
    def end(self):
        return self.ik.end

    @property
    def reached(self):
        return self.ik.reached


def solve_foot_ik(hip, target, thigh, shin, pole=None, fk=None,
                  limits=KNEE_LIMITS):
    """Leg IK to a FootTarget.  Default pole is in front of the
    knee (bend=+1).  With ``fk`` (a chain/FKPose) the target's
    weight blends FK->IK instead of snapping to the plant."""
    ankle = target.ankle()
    if fk is not None and target.weight < 1.0:
        result = blend_fk_ik(
            fk, two_bone_ik(hip, ankle, thigh, shin, pole=pole,
                            bend=1.0, limits=limits),
            target.weight, thigh, shin, limits=limits)
    else:
        result = two_bone_ik(hip, ankle, thigh, shin, pole=pole,
                             bend=1.0, limits=limits)
    return LimbSolution(result, pitch_deg=target.pitch_deg,
                        roll_deg=target.roll_deg,
                        weight=clamp(target.weight, 0.0, 1.0))


def solve_hand_ik(shoulder, target, upper_arm, forearm, pole=None,
                  fk=None, limits=ELBOW_LIMITS):
    """Arm IK to a HandTarget.  Default pole is behind/below the
    elbow (bend=-1 in 2D body space).  ``fk`` + target weight
    blends the authored arm into the reach."""
    wrist = target.wrist()
    if fk is not None and target.weight < 1.0:
        result = blend_fk_ik(
            fk, two_bone_ik(shoulder, wrist, upper_arm, forearm,
                            pole=pole, bend=-1.0, limits=limits),
            target.weight, upper_arm, forearm, limits=limits)
    else:
        result = two_bone_ik(shoulder, wrist, upper_arm, forearm,
                             pole=pole, bend=-1.0, limits=limits)
    pitch, yaw, roll = target.orientation
    return LimbSolution(result, pitch_deg=pitch, yaw_deg=yaw,
                        roll_deg=roll,
                        weight=clamp(target.weight, 0.0, 1.0))
