"""Character motion layer: centre of mass, weight/support,
foot lock + heel-toe roll, hip/shoulder counter-rotation, head
stabilisation and delayed arms -- on top of the walk cycle.

Pure python, deterministic.  ``walk_cycle.walk_pose`` authors the
pose; this module *reads* that pose the way an animator checks
it: where is the mass, which foot is carrying it, is the planted
foot actually locked to the ground, does the head ride stable
over the bob, do the arms lag the shoulders.  Renderers and
proofs consume ``MotionState``; nothing here draws.

Spaces: body space as in ``character.skeleton`` (x forward,
y down, head units) plus a lateral z (+ toward the near/camera
side) for COM and the support polygon, which are meaningless in
pure profile.  Feet sit at z = +/- FOOT_STANCE_Z (scaled by
amplitude toward standing width).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from animation.head_motion import head_state
from animation.walk_cycle import (CYCLE_SECONDS, SCROLL_SPEED, STANCE,
                                  walk_pose)
from character.skeleton import GROUND_Y, clamp, lerp

FOOT_STANCE_Z = 0.16       # lateral foot offset at full stride
FOOT_WIDTH = 0.13          # support-polygon half width per foot
# Segment masses (fraction of body mass) for the COM estimate:
# torso dominates, head is heavy for its size, arms swing light.
_MASSES = {"torso": 0.46, "head": 0.08, "pelvis": 0.14,
           "thigh": 0.10, "shin_foot": 0.06,
           "upper_arm": 0.03, "forearm_hand": 0.02}


# ------------------------------------------------------------ feet
@dataclass(frozen=True)
class FootState:
    side: str                 # "near" / "far"
    phase_u: float            # this leg's cycle phase, 0=heel strike
    ankle: tuple              # (x, y) body space
    heel: tuple
    toe: tuple
    z: float                  # lateral offset
    pitch_deg: float          # + toe down (toe-off), - toe up
    load: float               # share of body weight, 0..1
    planted: bool
    roll_stage: str           # heel_strike/flat/heel_rise/toe_off/swing
    contact_point: tuple      # (x, z) centre of pressure on ground
    ground_velocity: float    # planted foot speed vs ground (~0)
    heel_height: float        # heel clearance above ground
    toe_height: float


def heel_toe_roll(u, pitch_deg=None):
    """Roll stage + centre-of-pressure travel for leg phase u.

    The contact point walks heel -> flat -> toe through stance;
    that progression (not the pitch alone) is what sells weight
    rolling over the foot.  Returns (stage, cop_fraction) where
    cop_fraction is 0 at the heel, 1 at the toe.  Thresholds
    mirror walk_cycle._foot_trajectory's pitch segments.
    """
    u %= 1.0
    if u >= STANCE:
        return "swing", 1.0
    f = u / STANCE
    if f < 0.14:
        return "heel_strike", lerp(0.0, 0.35, f / 0.14)
    if f < 0.62:
        return "flat", lerp(0.35, 0.62, (f - 0.14) / 0.48)
    if f < 0.92:
        return "heel_rise", lerp(0.62, 0.92, (f - 0.62) / 0.30)
    return "toe_off", lerp(0.92, 1.0, (f - 0.92) / 0.08)


def _foot_state(side, limb, u, amplitude, z_sign):
    u %= 1.0
    planted = u < STANCE and amplitude > 0.05
    stage, cop = heel_toe_roll(u)
    load = clamp(limb.contact, 0.0, 1.0)
    if amplitude <= 0.05:
        stage, planted, load = "flat", True, 0.5
    z = z_sign * lerp(0.11, FOOT_STANCE_Z, amplitude)
    cop_x = lerp(limb.heel[0], limb.toe[0], cop)
    # stance foot travels backward at SCROLL_SPEED in body space;
    # the ground scrolls forward under it at the same rate, so a
    # locked plant has ~zero velocity against the ground.  Swing
    # feet report their body-space speed instead (not locked).
    if planted:
        ground_v = -SCROLL_SPEED * amplitude + SCROLL_SPEED * amplitude
    else:
        ground_v = 0.0
    return FootState(
        side=side, phase_u=u, ankle=limb.end, heel=limb.heel,
        toe=limb.toe, z=z, pitch_deg=limb.foot_angle,
        load=load, planted=planted,
        roll_stage=stage, contact_point=(cop_x, z),
        ground_velocity=ground_v,
        heel_height=max(0.0, GROUND_Y - limb.heel[1]),
        toe_height=max(0.0, GROUND_Y - limb.toe[1]))


class FootLock:
    """World-space foot lock: while planted, the foot does not
    move in the world however the root translates.

    lock(local_pos, root_pos) at plant; update(root_pos) returns
    the foot's local position that keeps it world-fixed (this is
    the anti-skate constraint a renderer applies to the ankle
    target); release() at toe-off.  Deterministic, no state
    beyond the locked world point.
    """

    def __init__(self):
        self._world = None

    @property
    def locked(self):
        return self._world is not None

    @property
    def world_position(self):
        return self._world

    def lock(self, local_pos, root_pos):
        self._world = tuple(l + r for l, r in zip(local_pos, root_pos))
        return self

    def update(self, root_pos):
        if self._world is None:
            return None
        return tuple(w - r for w, r in zip(self._world, root_pos))

    def slip(self, local_pos, root_pos):
        """How far a posed foot is from its locked world point
        (0 = perfect lock).  The skate metric."""
        if self._world is None:
            return 0.0
        return math.dist(tuple(l + r for l, r in zip(local_pos, root_pos)),
                         self._world)

    def release(self):
        self._world = None
        return self


# ------------------------------------------------------------ weight
def weight_distribution(phase, amplitude=1.0):
    """(near, far) weight shares at walk phase; sums to 1.

    Plateau through single support, crossing during double
    support -- read from the pose's graded limb contact so this
    can never disagree with the walk cycle's own transfer.
    Standing shares evenly.
    """
    if amplitude <= 0.05:
        return 0.5, 0.5
    pose = walk_pose(phase, amplitude)
    near = clamp(pose.leg_near.contact, 0.0, 1.0)
    far = clamp(pose.leg_far.contact, 0.0, 1.0)
    total = near + far
    if total <= 1e-9:
        return 0.5, 0.5
    return near / total, far / total


def support_mode(phase, amplitude=1.0):
    """'double' / 'near' / 'far': which feet are planted.

    Stance is 62% of the cycle, so double support is real (the
    0.12 after each contact), not a blend artefact.
    """
    if amplitude <= 0.05:
        return "double"
    near = (phase % 1.0) < STANCE
    far = ((phase + 0.5) % 1.0) < STANCE
    if near and far:
        return "double"
    return "near" if near else "far"


def support_polygon(feet):
    """Ground support polygon (x, z) corners from planted feet:
    heel-toe extent per foot, widened by FOOT_WIDTH.  Convex hull
    of the planted feet's ground rectangles (1 foot = its rect,
    2 feet = the hull spanning both)."""
    pts = []
    for foot in feet:
        if not foot.planted:
            continue
        for x in (foot.heel[0], foot.toe[0]):
            pts.append((x, foot.z - FOOT_WIDTH))
            pts.append((x, foot.z + FOOT_WIDTH))
    if not pts:
        return ()
    pts = sorted(set(pts))
    if len(pts) <= 2:
        return tuple(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) \
            - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return tuple(lower[:-1] + upper[:-1])


def _point_polygon_margin(point, polygon):
    """Signed distance to polygon: + inside (distance to nearest
    edge), - outside.  The balance margin of the COM projection."""
    if len(polygon) < 3:
        return -math.inf
    px, pz = point
    inside = False
    best = math.inf
    for (x0, z0), (x1, z1) in zip(polygon, polygon[1:] + polygon[:1]):
        # ray cast for inside test
        if (z0 > pz) != (z1 > pz):
            x_hit = x0 + (pz - z0) * (x1 - x0) / (z1 - z0)
            if px < x_hit:
                inside = not inside
        # distance to segment
        dx, dz = x1 - x0, z1 - z0
        seg2 = dx * dx + dz * dz
        k = 0.0 if seg2 == 0 else clamp(
            ((px - x0) * dx + (pz - z0) * dz) / seg2, 0.0, 1.0)
        best = min(best, math.hypot(px - (x0 + k * dx),
                                    pz - (z0 + k * dz)))
    return best if inside else -best


def centre_of_mass(pose, amplitude=1.0):
    """COM (x, y, z) from segment masses over the posed joints.

    Lateral z: near limbs +, far -, torso/pelvis shifted by the
    weight transfer so the mass actually travels over the stance
    foot instead of hovering on the centreline.
    """
    amp = clamp(amplitude, 0.0, 1.0)
    z_near = lerp(0.11, FOOT_STANCE_Z, amp)
    torso_c = ((pose.hip[0] + pose.shoulder_c[0]) / 2.0,
               (pose.hip[1] + pose.shoulder_c[1]) / 2.0,
               pose.weight_shift * 0.09)
    parts = [
        (_MASSES["torso"], torso_c),
        (_MASSES["pelvis"], (pose.hip[0], pose.hip[1],
                             pose.weight_shift * 0.11)),
        (_MASSES["head"], (pose.head_c[0] + 0.05, pose.head_c[1] + 0.5,
                           pose.weight_shift * 0.05)),
    ]
    for leg, arm, z in ((pose.leg_near, pose.arm_near, z_near),
                        (pose.leg_far, pose.arm_far, -z_near)):
        thigh_c = ((leg.root[0] + leg.mid[0]) / 2.0,
                   (leg.root[1] + leg.mid[1]) / 2.0, z * 0.8)
        shin_c = ((leg.mid[0] + leg.end[0]) / 2.0,
                  (leg.mid[1] + leg.end[1]) / 2.0, z)
        upper_c = ((arm.root[0] + arm.mid[0]) / 2.0,
                   (arm.root[1] + arm.mid[1]) / 2.0, z * 1.15)
        fore_c = ((arm.mid[0] + arm.end[0]) / 2.0,
                  (arm.mid[1] + arm.end[1]) / 2.0, z * 1.15)
        parts += [(_MASSES["thigh"], thigh_c),
                  (_MASSES["shin_foot"], shin_c),
                  (_MASSES["upper_arm"], upper_c),
                  (_MASSES["forearm_hand"], fore_c)]
    total = sum(m for m, _ in parts)
    return tuple(sum(m * p[i] for m, p in parts) / total
                 for i in range(3))


# ------------------------------------------------------------ arms/head
@dataclass(frozen=True)
class ArmState:
    side: str
    shoulder_swing: float     # driving signal, -1 back .. 1 fwd
    elbow_swing: float        # lagged
    wrist_swing: float        # lagged further (follow-through)
    elbow_flex_deg: float     # from posed geometry
    wrist: tuple
    elbow: tuple
    delay_phase: float        # wrist lag behind shoulder, in cycles


@dataclass(frozen=True)
class HeadStabilisation:
    position: tuple           # stabilised crown anchor (x, y)
    yaw: float                # face-rig yaw 0 front .. 1 profile
    pitch_deg: float
    roll_deg: float
    bob_residual: float       # head bob left after stabilisation
    body_bob: float           # pelvis bob it is cancelling
    stabilisation: float      # 0 glued to body .. 1 perfectly still
    blink: float
    expression: str


@dataclass(frozen=True)
class MotionState:
    phase: float
    amplitude: float
    pose: object              # walk_cycle Pose
    com: tuple                # (x, y, z)
    com_velocity: tuple       # head units / second
    weight_near: float
    weight_far: float
    support: str              # double / near / far
    support_foot: str         # primary load bearer
    polygon: tuple            # support polygon (x, z) corners
    com_projection: tuple     # (x, z) ground projection of COM
    balance_margin: float     # signed; + COM over support
    hip_roll: float
    shoulder_roll: float     # counter-rotates, lagged
    hip_yaw_deg: float
    shoulder_yaw_deg: float   # opposite sign to hip yaw
    head: HeadStabilisation
    arm_near: ArmState
    arm_far: ArmState
    foot_near: FootState
    foot_far: FootState
    label: str


def _arm_state(side, limb, swing_phase, amplitude):
    """Delayed arm: shoulder drives, elbow answers late, wrist
    later still.  Lag is in cycle phase so it scales with cadence
    (a fixed time lag would swim at other speeds)."""
    w = swing_phase * math.tau
    shoulder = math.cos(w) * amplitude
    elbow = math.cos(w - 0.30) * amplitude
    wrist = math.cos(w - 0.55) * amplitude
    # elbow flexion from geometry: 180 - interior angle
    ux, uy = limb.root[0] - limb.mid[0], limb.root[1] - limb.mid[1]
    vx, vy = limb.end[0] - limb.mid[0], limb.end[1] - limb.mid[1]
    nu = math.hypot(ux, uy) or 1e-9
    nv = math.hypot(vx, vy) or 1e-9
    cosang = clamp((ux * vx + uy * vy) / (nu * nv), -1.0, 1.0)
    flex = 180.0 - math.degrees(math.acos(cosang))
    return ArmState(side=side, shoulder_swing=shoulder,
                    elbow_swing=elbow, wrist_swing=wrist,
                    elbow_flex_deg=flex, wrist=limb.end,
                    elbow=limb.mid, delay_phase=0.55 / math.tau)


_STABILISATION = None


def _stabilisation_ratio():
    """Fraction of pelvis-bob RMS the head cancels over a cycle
    (residual head bob vs body bob).  A per-instant ratio is
    meaningless at bob zero-crossings, so this is measured over
    the whole cycle once and cached; both bobs scale with
    amplitude, so the ratio is amplitude-independent."""
    global _STABILISATION
    if _STABILISATION is None:
        body, head = [], []
        for i in range(120):
            p = i / 120
            body.append(walk_pose(p, 1.0).bob)
            head.append(head_state(p * CYCLE_SECONDS, walk_phase=p,
                                   amplitude=1.0).bob)

        def rms(values):
            return math.sqrt(sum(v * v for v in values) / len(values))

        _STABILISATION = clamp(1.0 - rms(head) / rms(body), 0.0, 1.0)
    return _STABILISATION


def character_motion_at(phase, amplitude=1.0, envelope=True, t=None):
    """Full motion state at walk phase.

    ``t`` (seconds) drives head scan/blink; defaults to the
    phase's position in the cycle so phase-only sampling is
    still deterministic and continuous.
    """
    phase %= 1.0
    amp = clamp(amplitude, 0.0, 1.0)
    if t is None:
        t = phase * CYCLE_SECONDS
    pose = walk_pose(phase, amp, envelope=envelope)
    w = phase * math.tau

    foot_near = _foot_state("near", pose.leg_near, phase, amp, +1.0)
    foot_far = _foot_state("far", pose.leg_far, phase + 0.5, amp, -1.0)
    weight_near, weight_far = weight_distribution(phase, amp)
    support = support_mode(phase, amp)
    support_foot = "near" if weight_near >= weight_far else "far"
    polygon = support_polygon((foot_near, foot_far))

    com = centre_of_mass(pose, amp)
    # COM velocity by central difference over phase (analytic
    # enough at this scale, exact sign/phase for capture checks)
    eps = 0.002
    com_a = centre_of_mass(walk_pose(phase - eps, amp,
                                     envelope=envelope), amp)
    com_b = centre_of_mass(walk_pose(phase + eps, amp,
                                     envelope=envelope), amp)
    com_velocity = tuple((b - a) / (2 * eps * CYCLE_SECONDS)
                         for a, b in zip(com_a, com_b))
    projection = (com[0], com[2])
    margin = _point_polygon_margin(projection, polygon)

    # counter-rotation: hips yaw with the stride, shoulders oppose
    # lagged (dragged through the spine); rolls come from the pose
    hip_yaw = 7.0 * math.sin(w - 0.2) * amp
    shoulder_yaw = -8.5 * math.sin(w - 0.2 - 0.45) * amp

    hs = head_state(t, walk_phase=phase, amplitude=amp)
    head_pos = (pose.head_c[0] + hs.sway, pose.head_c[1] + hs.bob)
    body_bob = pose.bob
    stabilisation = _stabilisation_ratio() if amp > 0.05 else 1.0
    head = HeadStabilisation(
        position=head_pos, yaw=hs.yaw, pitch_deg=hs.pitch_deg,
        roll_deg=hs.roll_deg, bob_residual=hs.bob, body_bob=body_bob,
        stabilisation=stabilisation, blink=hs.blink,
        expression=hs.expression)

    # arms swing opposite the same-side leg; near arm is the
    # envelope arm by default but its delay signals still report
    arm_far = _arm_state("far", pose.arm_far, phase - 0.35 / math.tau,
                         amp)
    arm_near = _arm_state("near", pose.arm_near,
                          phase + 0.5 - 0.35 / math.tau, amp)

    return MotionState(
        phase=phase, amplitude=amp, pose=pose, com=com,
        com_velocity=com_velocity, weight_near=weight_near,
        weight_far=weight_far, support=support,
        support_foot=support_foot, polygon=polygon,
        com_projection=projection, balance_margin=margin,
        hip_roll=pose.hip_roll, shoulder_roll=pose.shoulder_roll,
        hip_yaw_deg=hip_yaw, shoulder_yaw_deg=shoulder_yaw,
        head=head, arm_near=arm_near, arm_far=arm_far,
        foot_near=foot_near, foot_far=foot_far, label=pose.label)


# Alias matching the walk_cycle naming style.
motion_at = character_motion_at


def motion_track(phases, amplitude=1.0, envelope=True):
    """Motion states for an iterable of phases (one cycle sample
    set for proofs/tests)."""
    return [character_motion_at(p, amplitude, envelope)
            for p in phases]
