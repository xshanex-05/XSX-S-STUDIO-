"""Finger-level hand system: curl / spread / grip / relax /
contact / release, plus prop-fit checking.

Pure python, deterministic.  This is the *control* layer above
``character.hands`` (which paints): anatomy constants (finger
lengths, segment ratios, knuckle positions) mirror that module so
a pose produced here drives the painter's HandPose curls/spread
directly, but nothing here imports PIL.

Model
-----
Each finger is base (MCP) / mid (PIP) / tip (DIP) flexion in
degrees plus a spread angle away from the middle-finger axis.
A single ``grip`` amount 0..1 drives all joints through per-joint
windows (base leads, tip finishes last -- fingers wrap an object
knuckle-first, they do not fold as one hinge), with a per-finger
phase offset (index commits first, pinky trails, as in
``hand_actions.finger_adjust``).  Release reverses the order:
tips peel first, base opens last.

``HandSystem`` is the stateful performance layer: grip / relax /
contact / release are *states* with rate-limited travel toward
their targets, so contact can hold a prop (grip stops at the
prop-fit amount instead of crushing through it) and release
peels open over time instead of snapping.

Prop fit is geometric: finger pad points (mid and tip joints)
are measured against a cylindrical prop -- a handle, cup or
railing whose axis runs across the palm (the u direction), so
clearance is measured in the (v, depth) wrap plane and every
finger can seat on it at once.  Clearance is distance - radius:
negative is penetration, ~0 is contact, positive is a loose
grip.  ``fit_grip_to_prop`` searches the grip amount that seats
the fingers on the prop surface.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from character.skeleton import clamp, lerp, smoothstep

# Anatomy mirrors character/hands.py (palm length = 1.0 unit).
FINGER_NAMES = ("index", "middle", "ring", "pinky")
FINGER_BASE_U = (-0.315, -0.105, 0.105, 0.298)   # across palm
FINGER_BASE_V = (0.965, 1.02, 0.985, 0.865)      # knuckle arc
FINGER_LENGTH = (0.76, 0.90, 0.83, 0.60)
SEG_RATIO = (0.45, 0.32, 0.23)                   # base/mid/tip
# Full-grip joint angles per finger (from the painter's fist pose).
_MAX_CURL = ((82.0, 104.0, 62.0), (86.0, 108.0, 64.0),
             (88.0, 110.0, 66.0), (90.0, 112.0, 68.0))
# Relaxed resting curl (painter's relaxed pose): fingers are never
# perfectly straight at rest.
_RELAX_CURL = ((16.0, 26.0, 16.0), (19.0, 30.0, 18.0),
               (22.0, 33.0, 19.0), (27.0, 38.0, 22.0))
# Spread direction per finger: index fans one way, pinky the other,
# middle is the axis.  Degrees at spread=1.
_SPREAD_MAX = (-13.0, -4.0, 5.0, 14.0)
# Per-finger grip phase: index leads, pinky trails.
_FINGER_PHASE = (0.0, 0.05, 0.10, 0.16)
# Per-joint windows within a finger's grip travel: base starts
# immediately, mid follows, tip finishes the wrap.
_JOINT_WINDOW = ((0.0, 0.78), (0.10, 0.92), (0.30, 1.0))

JOINT_NAMES = ("base", "mid", "tip")


@dataclass(frozen=True)
class FingerPose:
    base_deg: float = 0.0
    mid_deg: float = 0.0
    tip_deg: float = 0.0
    spread_deg: float = 0.0

    @property
    def curls(self):
        return (self.base_deg, self.mid_deg, self.tip_deg)

    @property
    def total_curl_deg(self):
        return self.base_deg + self.mid_deg + self.tip_deg


@dataclass(frozen=True)
class ThumbPose:
    base_deg: float = 12.0     # MCP flexion
    tip_deg: float = 14.0      # IP flexion
    oppose: float = 0.15       # 0 beside palm .. 1 across the front
    angle_deg: float = 38.0    # from finger axis, toward thumb side


@dataclass(frozen=True)
class HandPoseState:
    """A complete finger-level pose.  ``fingers`` is index..pinky.
    ``grip`` records the grip amount that produced it (0 open ..
    1 fist) when known; ``contact`` is 0..1 how seated the fingers
    are on a prop (set by contact/fit, not by curl alone)."""
    fingers: tuple
    thumb: ThumbPose = ThumbPose()
    spread: float = 0.42
    cup: float = 0.3
    grip: float = 0.0
    contact: float = 0.0
    name: str = "custom"

    def finger(self, name):
        return self.fingers[FINGER_NAMES.index(name)]

    def painter_curls(self):
        """Curls tuple in character.hands.HandPose format."""
        return tuple(f.curls for f in self.fingers)


def _window(u, lo, hi):
    return smoothstep(clamp((u - lo) / max(hi - lo, 1e-9), 0.0, 1.0))


def finger_curl(grip, finger_index, relax_floor=True):
    """(base, mid, tip) degrees for one finger at grip 0..1.

    With ``relax_floor`` grip 0 is the relaxed resting curl, not
    a straight finger; the travel to full grip is sequenced
    base -> mid -> tip through joint windows.
    """
    g = clamp(grip, 0.0, 1.0)
    # per-finger phase: remap so trailing fingers finish together
    phase = _FINGER_PHASE[finger_index]
    local = clamp((g - phase * 0.35) / (1.0 - phase * 0.35), 0.0, 1.0)
    out = []
    for j in range(3):
        lo, hi = _JOINT_WINDOW[j]
        k = _window(local, lo, hi)
        floor = _RELAX_CURL[finger_index][j] if relax_floor else 0.0
        out.append(lerp(floor, _MAX_CURL[finger_index][j], k))
    return tuple(out)


def spread_angles(spread, grip=0.0):
    """Per-finger spread degrees.  Spread collapses as grip closes
    (fingers bunch around a held object) unless held open."""
    s = clamp(spread, 0.0, 1.0) * (1.0 - 0.75 * clamp(grip, 0.0, 1.0))
    return tuple(m * s for m in _SPREAD_MAX)


def grip_pose(grip, spread=0.42, name=None):
    """Pose at a grip amount: 0 relaxed-open .. 1 fist.  Thumb
    opposition and palm cup follow the grip (the thumb wraps
    across as the fingers close; it does not stay parked)."""
    g = clamp(grip, 0.0, 1.0)
    spreads = spread_angles(spread, g)
    fingers = tuple(
        FingerPose(*finger_curl(g, i), spread_deg=spreads[i])
        for i in range(4))
    thumb = ThumbPose(
        base_deg=lerp(12.0, 40.0, _window(g, 0.15, 0.95)),
        tip_deg=lerp(14.0, 44.0, _window(g, 0.3, 1.0)),
        oppose=lerp(0.15, 1.0, _window(g, 0.1, 0.9)),
        angle_deg=lerp(38.0, 24.0, g),
    )
    return HandPoseState(
        fingers=fingers, thumb=thumb, spread=clamp(spread, 0.0, 1.0),
        cup=lerp(0.3, 0.8, g), grip=g,
        name=name or ("fist" if g >= 0.999 else
                      "relaxed" if g <= 0.001 else "grip"))


def relaxed_pose():
    return grip_pose(0.0, spread=0.42, name="relaxed")


def open_pose():
    """Fully open palm: straighter than relaxed, full fan."""
    spreads = spread_angles(1.0, 0.0)
    fingers = tuple(
        FingerPose(4.0 + 2.0 * i, 7.0 + 2.0 * i, 5.0 + i,
                   spread_deg=spreads[i])
        for i in range(4))
    return HandPoseState(
        fingers=fingers,
        thumb=ThumbPose(4.0, 6.0, oppose=0.0, angle_deg=43.0),
        spread=1.0, cup=0.05, grip=0.0, name="open")


def pointing_pose():
    """Index extended, others folded, thumb across -- the gesture
    that proves fingers are individually addressable."""
    base = grip_pose(1.0, spread=0.08, name="pointing")
    fingers = (FingerPose(3.0, 5.0, 4.0, spread_deg=-2.0),) \
        + base.fingers[1:]
    return HandPoseState(fingers=fingers, thumb=base.thumb,
                         spread=0.08, cup=0.7, grip=0.75,
                         name="pointing")


def blend_hand_poses(a, b, weight):
    """Lerp two poses joint by joint (weight 0=a .. 1=b)."""
    w = clamp(weight, 0.0, 1.0)
    fingers = tuple(
        FingerPose(*(lerp(x, y, w) for x, y in zip(fa.curls, fb.curls)),
                   spread_deg=lerp(fa.spread_deg, fb.spread_deg, w))
        for fa, fb in zip(a.fingers, b.fingers))
    thumb = ThumbPose(
        base_deg=lerp(a.thumb.base_deg, b.thumb.base_deg, w),
        tip_deg=lerp(a.thumb.tip_deg, b.thumb.tip_deg, w),
        oppose=lerp(a.thumb.oppose, b.thumb.oppose, w),
        angle_deg=lerp(a.thumb.angle_deg, b.thumb.angle_deg, w))
    return HandPoseState(
        fingers=fingers, thumb=thumb,
        spread=lerp(a.spread, b.spread, w), cup=lerp(a.cup, b.cup, w),
        grip=lerp(a.grip, b.grip, w),
        contact=lerp(a.contact, b.contact, w),
        name=a.name if w < 0.5 else b.name)


# ------------------------------------------------------------ geometry
def finger_joint_points(pose, finger_index):
    """Knuckle -> base joint -> mid joint -> fingertip in palm
    space (u across, v along, wrist at origin), curling toward
    the palm front (+v folds back over -v as curl passes 90).
    Points are the 2D projection the painter uses: a segment at
    cumulative curl c advances by cos(c) along the finger axis
    and the fold depth is reported separately by
    ``finger_depths``."""
    f = pose.fingers[finger_index]
    u = FINGER_BASE_U[finger_index]
    v = FINGER_BASE_V[finger_index]
    points = [(u, v)]
    # spread rotates the finger axis in the palm plane
    axis = math.radians(f.spread_deg)
    direction = (math.sin(axis), math.cos(axis))
    cumulative = 0.0
    for j, curl in enumerate(f.curls):
        cumulative += curl
        seg = FINGER_LENGTH[finger_index] * SEG_RATIO[j]
        advance = seg * math.cos(math.radians(cumulative))
        u += direction[0] * advance
        v += direction[1] * advance
        points.append((u, v))
    return points


def finger_depths(pose, finger_index):
    """Out-of-palm-plane depth of each joint (0 at knuckle,
    positive toward the palm front / viewer).  This is the axis
    a gripped prop sits on: fingers wrap *around* it in depth."""
    f = pose.fingers[finger_index]
    depths = [0.0]
    depth = 0.0
    cumulative = 0.0
    for j, curl in enumerate(f.curls):
        cumulative += curl
        seg = FINGER_LENGTH[finger_index] * SEG_RATIO[j]
        depth += seg * math.sin(math.radians(cumulative))
        depths.append(depth)
    return depths


def fingertip_positions(pose):
    """{finger_name: (u, v)} projected fingertip positions."""
    return {name: finger_joint_points(pose, i)[-1]
            for i, name in enumerate(FINGER_NAMES)}


def _pad_points_3d(pose):
    """Finger pad points in (u, v, depth): base, mid and tip
    joints of each finger -- the surfaces that actually touch a
    prop as it seats into the palm."""
    pads = []
    for i in range(4):
        pts = finger_joint_points(pose, i)
        deps = finger_depths(pose, i)
        for j in (1, 2, 3):                 # base, mid, fingertip
            pads.append((FINGER_NAMES[i], JOINT_NAMES[j - 1],
                         (pts[j][0], pts[j][1], deps[j])))
    return pads


# ------------------------------------------------------------ prop fit
@dataclass(frozen=True)
class PropFit:
    """Geometric fit of a pose around a round prop.

    ``clearances`` are per-pad (distance - radius): negative is
    penetration depth, ~0 contact, positive a gap.  ``verdict``
    is penetrating / contact / loose / no_contact; ``wrap_deg``
    is the angular coverage of contacting pads around the prop
    centre in the (v, depth) wrap plane -- a grip that only
    touches on one side is a push, not a hold."""
    clearances: tuple          # ((finger, joint, clearance), ...)
    min_clearance: float
    mean_clearance: float
    penetration: float         # deepest penetration, >= 0
    contact_count: int
    wrap_deg: float
    score: float               # 0..1, 1 = seated all round
    verdict: str


def check_prop_fit(pose, prop_center, prop_radius, tolerance=0.03):
    """Measure a pose against a round prop.

    ``prop_center`` is (u, v, depth) in palm space (u is the
    cylinder axis position and does not affect clearance),
    radius in palm-length units.  Contact is
    |clearance| <= tolerance.
    """
    if prop_radius <= 0:
        raise ValueError("prop radius must be positive")
    _cx, cy, cz = prop_center
    clearances = []
    angles = []
    for finger, joint, (u, v, d) in _pad_points_3d(pose):
        dist = math.hypot(v - cy, d - cz)
        clearance = dist - prop_radius
        clearances.append((finger, joint, clearance))
        if abs(clearance) <= tolerance:
            angles.append(math.degrees(math.atan2(d - cz, v - cy)))
    values = [c for _, _, c in clearances]
    penetration = max(0.0, -min(values))
    contact_count = len(angles)
    if len(angles) >= 2:
        angles.sort()
        gaps = [b - a for a, b in zip(angles, angles[1:])]
        gaps.append(angles[0] + 360.0 - angles[-1])
        wrap = 360.0 - max(gaps)
    else:
        wrap = 0.0
    mean_clearance = sum(values) / len(values)
    # score: contact share, wrap coverage, penetration penalty
    score = clamp(0.55 * contact_count / len(values)
                  + 0.45 * clamp(wrap / 180.0, 0.0, 1.0)
                  - 2.0 * penetration, 0.0, 1.0)
    if penetration > tolerance:
        verdict = "penetrating"
    elif contact_count >= 4 and wrap >= 60.0:
        verdict = "contact"
    elif contact_count > 0:
        verdict = "loose"
    else:
        verdict = "no_contact"
    return PropFit(tuple(clearances), min(values), mean_clearance,
                   penetration, contact_count, wrap, score, verdict)


def fit_grip_to_prop(prop_center, prop_radius, spread=0.16,
                     tolerance=0.03):
    """Search the grip amount that best seats fingers on a prop.

    Deterministic grid + refine over grip 0..1.  Cost rewards
    contact count and wrap (a hold, not a touch), penalises
    penetration hard (a fit that crushes through the prop is
    never chosen over a looser one), and uses capped clearance
    so one far fingertip cannot outvote the seated pads.
    Returns (pose, PropFit); pose.contact reflects the fit score.
    """
    def cost(grip):
        fit = check_prop_fit(grip_pose(grip, spread=spread),
                             prop_center, prop_radius, tolerance)
        capped = sum(min(abs(c), 0.25) for _, _, c in fit.clearances) \
            / len(fit.clearances)
        return (3.0 * fit.penetration + 0.5 * (1.0 - fit.score)
                + 0.5 * capped), fit

    best_grip, (best_cost, best_fit) = 0.0, cost(0.0)
    step = 0.02
    grip = step
    while grip <= 1.0 + 1e-9:
        c, fit = cost(min(grip, 1.0))
        if c < best_cost:
            best_grip, best_cost, best_fit = min(grip, 1.0), c, fit
        grip += step
    for _ in range(3):                      # refine around the best
        step /= 5.0
        for cand in (best_grip - step, best_grip + step):
            if 0.0 <= cand <= 1.0:
                c, fit = cost(cand)
                if c < best_cost:
                    best_grip, best_cost, best_fit = cand, c, fit
    pose = grip_pose(best_grip, spread=spread, name="grip_contact")
    pose = HandPoseState(pose.fingers, pose.thumb, pose.spread,
                         pose.cup, pose.grip, contact=best_fit.score,
                         name="grip_contact")
    return pose, best_fit


# ------------------------------------------------------------ stateful
STATES = ("relaxed", "gripping", "contact", "releasing", "open")


@dataclass
class HandSystem:
    """Stateful hand performance: states travel, they do not snap.

    grip(amount)   close toward an amount (fist = 1)
    contact(center, radius)  close until seated on the prop, then
                             HOLD that amount (contact state)
    release()      peel open (tips first via the joint windows
                   running in reverse) back to relaxed
    relax()        settle to the resting curl
    open()         fan fully open

    update(dt) advances the current grip toward its target at
    ``rate`` grip-units/second (closing faster than opening --
    a release is a peel, not a spring) and returns the pose.
    Fully deterministic: same calls, same poses.
    """
    grip_amount: float = 0.0
    spread: float = 0.42
    state: str = "relaxed"
    _target: float = 0.0
    _spread_target: float = 0.42
    _contact_pose: object = field(default=None, repr=False)
    close_rate: float = 2.6     # grip units / second
    open_rate: float = 1.7

    def grip(self, amount=1.0):
        self._target = clamp(amount, 0.0, 1.0)
        self._contact_pose = None
        self.state = "gripping"
        return self

    def contact(self, prop_center, prop_radius):
        pose, fit = fit_grip_to_prop(prop_center, prop_radius,
                                     spread=min(self.spread, 0.2))
        self._target = pose.grip
        self._contact_pose = pose
        self.state = "contact"
        return fit

    def release(self):
        self._target = 0.0
        self._spread_target = 0.42
        self._contact_pose = None
        self.state = "releasing"
        return self

    def relax(self):
        self._target = 0.0
        self._spread_target = 0.42
        self._contact_pose = None
        self.state = "relaxed"
        return self

    def open(self):
        self._target = 0.0
        self._spread_target = 1.0
        self._contact_pose = None
        self.state = "open"
        return self

    @property
    def settled(self):
        return abs(self.grip_amount - self._target) < 1e-6 \
            and abs(self.spread - self._spread_target) < 1e-6

    def update(self, dt):
        if dt < 0:
            raise ValueError("dt must be >= 0")
        rate = self.close_rate if self._target > self.grip_amount \
            else self.open_rate
        step = rate * dt
        if abs(self._target - self.grip_amount) <= step:
            self.grip_amount = self._target
        else:
            self.grip_amount += math.copysign(step, self._target
                                              - self.grip_amount)
        spread_step = 2.0 * dt
        if abs(self._spread_target - self.spread) <= spread_step:
            self.spread = self._spread_target
        else:
            self.spread += math.copysign(
                spread_step, self._spread_target - self.spread)
        if self.settled and self.state == "releasing":
            self.state = "relaxed"
        return self.pose()

    def pose(self):
        if self.state == "open" and self.settled:
            return open_pose()
        pose = grip_pose(self.grip_amount, spread=self.spread,
                         name=self.state)
        if self._contact_pose is not None:
            # contact seating fades in as the grip arrives
            k = 1.0 if self._target <= 0 else clamp(
                self.grip_amount / self._target, 0.0, 1.0)
            pose = HandPoseState(
                pose.fingers, pose.thumb, pose.spread, pose.cup,
                pose.grip, contact=self._contact_pose.contact * k,
                name="contact")
        return pose
