"""Cinematography camera rig -- pure-math 3D moves (no bpy).

core/camera.py frames the 2D character space (zoom / pan_x / headroom)
for sheets and heroes.  This module is the other half: a 3D miniature-
set camera whose orientation is a quaternion, never Euler angles, so
pans, tilts, orbits and look-ats cannot gimbal-flip or wrap through a
180-degree discontinuity.  Quaternion sign continuity is enforced
(q and -q are the same rotation; slerp always takes the short arc).

Convention (Blender): camera looks down its local -Z, +Y is up, +X is
right.  Positions/targets are plain (x, y, z) tuples in metres at the
~3 m diorama scale; angles are degrees at the API surface.

Moves come in two flavours:
  instant transforms   dolly/truck/pedestal/pan/tilt/roll/crane/orbit
                       return a new CameraState
  sampled moves        CameraMove + sample_move()/sample_trajectory()
                       ease a move over time; push_in/pull_out move
                       the camera, zoom() only changes focal length --
                       the distinction the shot list cares about

Plus focus/DOF math, a lens table, deterministic handheld shake and
stop-motion time quantisation with per-held-frame imperfection.
Everything is a pure function; a Blender layer only has to copy
position + quaternion (w, x, y, z) onto the camera object.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

Vec3 = tuple
Quat = tuple  # (w, x, y, z), unit length

# ------------------------------------------------------------------ vectors
def vec_add(a, b):
    return tuple(a[i] + b[i] for i in range(3))


def vec_sub(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def vec_scale(a, s):
    return tuple(c * s for c in a)


def vec_dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def vec_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def vec_len(a):
    return math.sqrt(vec_dot(a, a))


def vec_norm(a):
    n = vec_len(a)
    if n < 1e-12:
        raise ValueError(f"cannot normalise near-zero vector {a!r}")
    return tuple(c / n for c in a)


def vec_lerp(a, b, f):
    return tuple(a[i] + (b[i] - a[i]) * f for i in range(3))


# --------------------------------------------------------------- quaternions
def quat_norm(q):
    n = math.sqrt(sum(c * c for c in q))
    if n < 1e-12:
        raise ValueError(f"cannot normalise near-zero quaternion {q!r}")
    return tuple(c / n for c in q)


def quat_mul(a, b):
    """Hamilton product a*b: applies b first, then a."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def quat_conjugate(q):
    return (q[0], -q[1], -q[2], -q[3])


def quat_from_axis_angle(axis, angle_deg):
    axis = vec_norm(axis)
    half = math.radians(angle_deg) / 2.0
    s = math.sin(half)
    return (math.cos(half), axis[0] * s, axis[1] * s, axis[2] * s)


def quat_rotate(q, v):
    """Rotate vector v by unit quaternion q."""
    q = quat_norm(q)
    return quat_mul(quat_mul(q, (0.0, *v)), quat_conjugate(q))[1:]


def quat_continuity(reference, q):
    """Return q or -q, whichever is the same hemisphere as reference.

    This is the no-flip guarantee: consecutive keyframes handed to an
    interpolator never jump sign.
    """
    dot = sum(reference[i] * q[i] for i in range(4))
    return q if dot >= 0.0 else tuple(-c for c in q)


def quat_slerp(a, b, f):
    """Shortest-arc spherical interpolation; f clamped to 0..1."""
    f = max(0.0, min(1.0, f))
    a, b = quat_norm(a), quat_norm(b)
    b = quat_continuity(a, b)
    dot = max(-1.0, min(1.0, sum(a[i] * b[i] for i in range(4))))
    if dot > 0.9995:  # tiny angle: lerp + renormalise is stable
        return quat_norm(tuple(a[i] + (b[i] - a[i]) * f
                               for i in range(4)))
    theta = math.acos(dot)
    sin_theta = math.sin(theta)
    wa = math.sin((1.0 - f) * theta) / sin_theta
    wb = math.sin(f * theta) / sin_theta
    return tuple(wa * a[i] + wb * b[i] for i in range(4))


def quat_angle_between(a, b):
    """Smallest rotation angle between orientations, degrees 0..180."""
    dot = abs(sum(quat_norm(a)[i] * quat_norm(b)[i] for i in range(4)))
    return math.degrees(2.0 * math.acos(max(-1.0, min(1.0, dot))))


def _quat_from_basis(right, up, back):
    """Quaternion from orthonormal camera axes (columns of R)."""
    # R = [right | up | back]; trace-based branch selection.
    m00, m10, m20 = right
    m01, m11, m21 = up
    m02, m12, m22 = back
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        q = (0.25 * s, (m21 - m12) / s, (m02 - m20) / s,
             (m10 - m01) / s)
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        q = ((m21 - m12) / s, 0.25 * s, (m01 + m10) / s,
             (m02 + m20) / s)
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        q = ((m02 - m20) / s, (m01 + m10) / s, 0.25 * s,
             (m12 + m21) / s)
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        q = ((m10 - m01) / s, (m02 + m20) / s, (m12 + m21) / s,
             0.25 * s)
    return quat_norm(q)


def quat_look_at(position, target, up_hint=(0.0, 0.0, 1.0),
                 reference=None):
    """Orientation looking from position toward target (-Z forward).

    Degenerate up hints (looking straight up/down) fall back to a
    stable axis instead of flipping.  Pass the previous quaternion as
    `reference` to guarantee sign continuity frame to frame.
    """
    forward = vec_norm(vec_sub(target, position))
    back = vec_scale(forward, -1.0)
    right = vec_cross(up_hint, back)
    if vec_len(right) < 1e-6:
        # forward parallel to up_hint: pick any stable right axis
        alt = (1.0, 0.0, 0.0) if abs(forward[0]) < 0.9 else (0.0, 1.0, 0.0)
        right = vec_cross(alt, back)
    right = vec_norm(right)
    up = vec_cross(back, right)
    q = _quat_from_basis(right, up, back)
    return quat_continuity(reference, q) if reference else q


# ------------------------------------------------------------------- lenses
@dataclass(frozen=True)
class LensConfig:
    name: str
    focal_mm: float
    max_aperture: float      # widest f-stop
    sensor_width_mm: float = 36.0
    sensor_height_mm: float = 24.0

    def __post_init__(self):
        if self.focal_mm <= 0 or self.max_aperture <= 0:
            raise ValueError("focal_mm and max_aperture must be > 0")

    @property
    def horizontal_fov_deg(self):
        return math.degrees(
            2.0 * math.atan(self.sensor_width_mm / (2.0 * self.focal_mm)))

    @property
    def vertical_fov_deg(self):
        return math.degrees(
            2.0 * math.atan(self.sensor_height_mm
                            / (2.0 * self.focal_mm)))


LENSES = {lens.name: lens for lens in (
    LensConfig("ultra_wide_18", 18.0, 2.8),
    LensConfig("wide_24", 24.0, 2.0),
    LensConfig("wide_35", 35.0, 1.8),
    LensConfig("normal_50", 50.0, 1.4),
    LensConfig("portrait_85", 85.0, 1.8),
    LensConfig("tele_135", 135.0, 2.0),
    LensConfig("macro_100", 100.0, 2.8),
)}


def focal_from_fov(fov_deg, sensor_mm=36.0):
    if not 0.0 < fov_deg < 180.0:
        raise ValueError("fov_deg must be in (0, 180)")
    return sensor_mm / (2.0 * math.tan(math.radians(fov_deg) / 2.0))


# -------------------------------------------------------------------- state
@dataclass(frozen=True)
class CameraState:
    """One camera pose.  Quaternion is authoritative for orientation;
    target is kept for focus/tracking math and may be None."""
    position: Vec3 = (0.0, -6.0, 1.6)
    quaternion: Quat = (1.0, 0.0, 0.0, 0.0)
    target: Vec3 | None = (0.0, 0.0, 1.2)
    focal_mm: float = 50.0
    aperture: float = 2.8        # f-stop
    focus_distance: float = 6.0  # metres from camera
    sensor_width_mm: float = 36.0
    sensor_height_mm: float = 24.0

    def __post_init__(self):
        object.__setattr__(self, "position", tuple(self.position))
        object.__setattr__(self, "quaternion",
                           quat_norm(tuple(self.quaternion)))
        if self.target is not None:
            object.__setattr__(self, "target", tuple(self.target))
        if self.focal_mm <= 0 or self.aperture <= 0 \
                or self.focus_distance <= 0:
            raise ValueError(
                "focal_mm, aperture, focus_distance must be > 0")

    @classmethod
    def look_at(cls, position, target, up_hint=(0.0, 0.0, 1.0),
                **kwargs):
        state = cls(position=position,
                    quaternion=quat_look_at(position, target, up_hint),
                    target=target, **kwargs)
        if "focus_distance" not in kwargs:
            state = replace(
                state,
                focus_distance=max(0.05, vec_len(
                    vec_sub(target, position))))
        return state

    @property
    def forward(self):
        return quat_rotate(self.quaternion, (0.0, 0.0, -1.0))

    @property
    def right(self):
        return quat_rotate(self.quaternion, (1.0, 0.0, 0.0))

    @property
    def up(self):
        return quat_rotate(self.quaternion, (0.0, 1.0, 0.0))

    @property
    def horizontal_fov_deg(self):
        return math.degrees(2.0 * math.atan(
            self.sensor_width_mm / (2.0 * self.focal_mm)))

    @property
    def vertical_fov_deg(self):
        return math.degrees(2.0 * math.atan(
            self.sensor_height_mm / (2.0 * self.focal_mm)))

    def with_lens(self, lens):
        """Adopt a LensConfig (clamps aperture to its widest)."""
        if isinstance(lens, str):
            lens = LENSES[lens]
        return replace(self, focal_mm=lens.focal_mm,
                       aperture=max(self.aperture, lens.max_aperture),
                       sensor_width_mm=lens.sensor_width_mm,
                       sensor_height_mm=lens.sensor_height_mm)


# --------------------------------------------------------- instant transforms
def dolly(state, distance):
    """Move along the view axis; positive pushes toward the subject."""
    return replace(state, position=vec_add(
        state.position, vec_scale(state.forward, distance)))


def truck(state, distance):
    """Move sideways along camera-right; positive trucks right."""
    return replace(state, position=vec_add(
        state.position, vec_scale(state.right, distance)))


def pedestal(state, distance):
    """Move vertically in world space; positive rises."""
    return replace(state, position=vec_add(
        state.position, (0.0, 0.0, distance)))


def pan(state, angle_deg):
    """Yaw about world up; positive pans left (toward camera-left)."""
    q = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), angle_deg),
                 state.quaternion)
    return replace(state, quaternion=quat_continuity(
        state.quaternion, quat_norm(q)))


def tilt(state, angle_deg):
    """Pitch about camera-right; positive tilts up."""
    q = quat_mul(state.quaternion,
                 quat_from_axis_angle((1.0, 0.0, 0.0), angle_deg))
    return replace(state, quaternion=quat_continuity(
        state.quaternion, quat_norm(q)))


def roll(state, angle_deg):
    """Roll about the view axis; positive rolls clockwise on screen."""
    q = quat_mul(state.quaternion,
                 quat_from_axis_angle((0.0, 0.0, -1.0), angle_deg))
    return replace(state, quaternion=quat_continuity(
        state.quaternion, quat_norm(q)))


def crane(state, height, forward=0.0, keep_target=True):
    """Crane up/down (and optionally in/out), re-aiming at target."""
    pos = vec_add(state.position,
                  vec_add((0.0, 0.0, height),
                          vec_scale(state.forward, forward)))
    moved = replace(state, position=pos)
    if keep_target and state.target is not None:
        moved = replace(moved, quaternion=quat_look_at(
            pos, state.target, reference=state.quaternion))
    return moved


def orbit(state, center, angle_deg, axis=(0.0, 0.0, 1.0)):
    """Orbit position around center, always re-aimed at center.

    Distance to center is preserved exactly (rotation, not lerp), and
    the quaternion is sign-continuous with the start pose.
    """
    q = quat_from_axis_angle(axis, angle_deg)
    offset = quat_rotate(q, vec_sub(state.position, center))
    pos = vec_add(center, offset)
    return replace(state, position=pos, target=tuple(center),
                   quaternion=quat_look_at(
                       pos, center, up_hint=axis,
                       reference=state.quaternion))


def track_to(state, target, keep_offset=True):
    """Tracking shot: move with the subject, re-aim at it.

    keep_offset preserves the camera->subject offset (parallel
    tracking); otherwise the camera stays and only re-aims (a pan).
    """
    if keep_offset and state.target is not None:
        offset = vec_sub(state.position, state.target)
        pos = vec_add(target, offset)
    else:
        pos = state.position
    return replace(state, position=pos, target=tuple(target),
                   quaternion=quat_look_at(
                       pos, target, reference=state.quaternion),
                   focus_distance=max(0.05, vec_len(
                       vec_sub(target, pos))))


def push_in(state, fraction, focal_mm=None):
    """Dolly toward the target by `fraction` of the remaining gap.

    Optionally also lengthen the lens (the classic push).  fraction
    is clamped below 1 so the camera never passes through the subject.
    """
    if state.target is None:
        raise ValueError("push_in needs a target")
    f = max(0.0, min(0.95, fraction))
    pos = vec_lerp(state.position, state.target, f)
    out = replace(state, position=pos, focus_distance=max(
        0.05, vec_len(vec_sub(state.target, pos))))
    if focal_mm is not None:
        out = replace(out, focal_mm=focal_mm)
    return out


def pull_out(state, fraction, focal_mm=None):
    """Dolly away from the target; fraction of the current gap."""
    if state.target is None:
        raise ValueError("pull_out needs a target")
    f = max(0.0, fraction)
    offset = vec_sub(state.position, state.target)
    pos = vec_add(state.target, vec_scale(offset, 1.0 + f))
    out = replace(state, position=pos, focus_distance=max(
        0.05, vec_len(vec_sub(state.target, pos))))
    if focal_mm is not None:
        out = replace(out, focal_mm=focal_mm)
    return out


def zoom(state, focal_mm):
    """Change focal length only -- camera does not move (not a push)."""
    if focal_mm <= 0:
        raise ValueError("focal_mm must be > 0")
    return replace(state, focal_mm=float(focal_mm))


# -------------------------------------------------------------------- focus
def focus_on(state, point):
    return replace(state, target=tuple(point), focus_distance=max(
        0.05, vec_len(vec_sub(point, state.position))))


def rack_focus(state, from_distance, to_distance, f):
    """Focus pull between two distances; eased by caller or smooth."""
    f = max(0.0, min(1.0, f))
    eased = f * f * (3.0 - 2.0 * f)
    return replace(state, focus_distance=max(
        0.05, from_distance + (to_distance - from_distance) * eased))


def depth_of_field(state, circle_of_confusion_mm=0.029):
    """DOF limits for the state's lens/aperture/focus.

    Returns dict with hyperfocal_m, near_m, far_m (math.inf when the
    far limit runs to infinity) and total_m.
    """
    focal = state.focal_mm / 1000.0
    coc = circle_of_confusion_mm / 1000.0
    focus = state.focus_distance
    hyperfocal = focal + focal * focal / (state.aperture * coc)
    near = focus * (hyperfocal - focal) / (hyperfocal + focus - 2 * focal)
    if focus >= hyperfocal:
        far = math.inf
    else:
        far = focus * (hyperfocal - focal) / (hyperfocal - focus)
    return {"hyperfocal_m": hyperfocal, "near_m": near, "far_m": far,
            "total_m": far - near}


# ------------------------------------------------------------------- easing
EASINGS = {
    "linear": lambda f: f,
    "smooth": lambda f: f * f * (3.0 - 2.0 * f),
    "ease_in": lambda f: f * f,
    "ease_out": lambda f: 1.0 - (1.0 - f) ** 2,
    "ease_in_out": lambda f: (2 * f * f if f < 0.5
                              else 1.0 - (-2 * f + 2) ** 2 / 2.0),
}


def ease(name, f):
    if name not in EASINGS:
        raise KeyError(f"unknown easing {name!r}; {sorted(EASINGS)}")
    return EASINGS[name](max(0.0, min(1.0, f)))


# ------------------------------------------------------------- sampled moves
MOVE_KINDS = ("dolly", "truck", "pedestal", "pan", "tilt", "roll",
              "crane", "orbit", "push_in", "pull_out", "zoom",
              "rack_focus", "tracking")


@dataclass(frozen=True)
class CameraMove:
    """One eased move.  `amount` is metres, degrees, fraction or mm
    depending on kind; `center` serves orbit, `target` serves
    tracking/rack_focus (rack_focus: amount = end focus distance)."""
    kind: str
    amount: float
    duration: float = 2.0
    easing: str = "smooth"
    center: Vec3 | None = None
    target: Vec3 | None = None
    focal_mm: float | None = None

    def __post_init__(self):
        if self.kind not in MOVE_KINDS:
            raise ValueError(
                f"unknown move {self.kind!r}; kinds={MOVE_KINDS}")
        if self.duration <= 0:
            raise ValueError("duration must be > 0")
        if self.easing not in EASINGS:
            raise ValueError(f"unknown easing {self.easing!r}")


def sample_move(state, move, t):
    """State at time t (seconds into the move); ends hold."""
    f = ease(move.easing, t / move.duration)
    a = move.amount * f
    kind = move.kind
    if kind == "dolly":
        return dolly(state, a)
    if kind == "truck":
        return truck(state, a)
    if kind == "pedestal":
        return pedestal(state, a)
    if kind == "pan":
        return pan(state, a)
    if kind == "tilt":
        return tilt(state, a)
    if kind == "roll":
        return roll(state, a)
    if kind == "crane":
        return crane(state, a)
    if kind == "orbit":
        center = move.center if move.center is not None else state.target
        if center is None:
            raise ValueError("orbit move needs center or state target")
        return orbit(state, center, a)
    if kind == "push_in":
        focal = None
        if move.focal_mm is not None:
            focal = state.focal_mm + (move.focal_mm
                                      - state.focal_mm) * f
        return push_in(state, a, focal_mm=focal)
    if kind == "pull_out":
        focal = None
        if move.focal_mm is not None:
            focal = state.focal_mm + (move.focal_mm
                                      - state.focal_mm) * f
        return pull_out(state, a, focal_mm=focal)
    if kind == "zoom":
        return zoom(state, state.focal_mm
                    + (move.amount - state.focal_mm) * f)
    if kind == "rack_focus":
        return rack_focus(state, state.focus_distance, move.amount, f)
    if kind == "tracking":
        if move.target is None or state.target is None:
            raise ValueError("tracking move needs target and state target")
        return track_to(state, vec_lerp(state.target, move.target, f))
    raise ValueError(f"unhandled move {kind!r}")  # pragma: no cover


def sample_trajectory(state, moves, t):
    """Sequential moves: each starts where the previous ended.

    Times before 0 hold the start pose; after the last move, its end.
    """
    remaining = max(0.0, t)
    current = state
    for move in moves:
        if remaining <= move.duration:
            return sample_move(current, move, remaining)
        current = sample_move(current, move, move.duration)
        remaining -= move.duration
    return current


def interpolate_state(a, b, f, easing="smooth"):
    """Blend two poses: position/focal/focus lerp, orientation slerp."""
    e = ease(easing, f)
    target = None
    if a.target is not None and b.target is not None:
        target = vec_lerp(a.target, b.target, e)
    return replace(
        a, position=vec_lerp(a.position, b.position, e),
        quaternion=quat_slerp(a.quaternion, b.quaternion, e),
        target=target,
        focal_mm=a.focal_mm + (b.focal_mm - a.focal_mm) * e,
        aperture=a.aperture + (b.aperture - a.aperture) * e,
        focus_distance=a.focus_distance
        + (b.focus_distance - a.focus_distance) * e)


# ------------------------------------------------- handheld + stop-motion
def _hash01(seed, index):
    x = (int(seed) * 0x9E3779B97F4A7C15 + int(index) * 0xBF58476D1CE4E5B9
         + 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    x ^= x >> 31
    return x / 18446744073709551616.0


def handheld_offset(t, seed=0, amplitude=1.0):
    """Deterministic handheld shake: (position_offset, euler-ish
    (pan, tilt, roll) degrees).  Smooth layered sines, no jumps;
    amplitude 1.0 is a gentle handheld at miniature scale (~4 mm)."""
    p = [_hash01(seed, i) * math.tau for i in range(6)]
    pos = tuple(
        amplitude * 0.004 * (math.sin(1.7 * t + p[i])
                             + 0.6 * math.sin(3.9 * t + p[i + 3]))
        for i in range(3))
    rot = tuple(
        amplitude * 0.35 * (math.sin(1.3 * t + p[i + 3])
                            + 0.5 * math.sin(3.1 * t + p[i]))
        for i in range(3))
    return pos, rot


def apply_handheld(state, t, seed=0, amplitude=1.0):
    pos_off, (pan_deg, tilt_deg, roll_deg) = handheld_offset(
        t, seed=seed, amplitude=amplitude)
    moved = replace(state, position=vec_add(state.position, pos_off))
    moved = roll(tilt(pan(moved, pan_deg), tilt_deg), roll_deg)
    return replace(moved, quaternion=quat_continuity(
        state.quaternion, moved.quaternion))


def quantize_time(t, fps=12.0, hold_frames=2):
    """Stop-motion held time: t snapped down to a held frame.

    At 12 fps with hold_frames=2 (shooting on twos) every pose holds
    for 1/6 s, the classic handmade cadence.
    """
    if fps <= 0 or hold_frames < 1:
        raise ValueError("fps must be > 0 and hold_frames >= 1")
    step = hold_frames / fps
    return math.floor(t / step) * step


def stop_motion_variation(state, t, fps=12.0, hold_frames=2, seed=0,
                          jitter=1.0):
    """Apply the tiny per-held-frame imperfection of a real stop-motion
    rig: each held frame gets its own small deterministic offset
    (constant within the hold, different on the next), on top of the
    pose sampled at quantize_time(t) by the caller."""
    step = hold_frames / fps
    frame = math.floor(t / step)
    pos_off = tuple(
        jitter * 0.0015 * (2.0 * _hash01(seed, frame * 3 + i) - 1.0)
        for i in range(3))
    rot = tuple(
        jitter * 0.12 * (2.0 * _hash01(seed + 977, frame * 3 + i) - 1.0)
        for i in range(3))
    moved = replace(state, position=vec_add(state.position, pos_off))
    moved = roll(tilt(pan(moved, rot[0]), rot[1]), rot[2])
    return replace(moved, quaternion=quat_continuity(
        state.quaternion, moved.quaternion))


def sample_stop_motion(state, moves, t, fps=12.0, hold_frames=2,
                       seed=0, jitter=1.0):
    """Trajectory sampled on held frames + rig imperfection."""
    held = quantize_time(t, fps=fps, hold_frames=hold_frames)
    pose = sample_trajectory(state, moves, held)
    return stop_motion_variation(pose, t, fps=fps,
                                 hold_frames=hold_frames, seed=seed,
                                 jitter=jitter)


# ---------------------------------------------------------------- shot types
@dataclass(frozen=True)
class ShotConfig:
    name: str
    subject_height_fraction: float  # of frame height, at the subject
    focal_mm: float
    aperture: float
    camera_height_fraction: float   # of subject height (eye line ~0.9)
    typical_move: str
    notes: str = ""

    def __post_init__(self):
        if not 0.0 < self.subject_height_fraction <= 2.0:
            raise ValueError("subject_height_fraction in (0, 2]")
        if self.typical_move not in MOVE_KINDS:
            raise ValueError(f"typical_move {self.typical_move!r} "
                             f"not in {MOVE_KINDS}")


SHOT_TYPES = {shot.name: shot for shot in (
    ShotConfig("extreme_wide", 0.12, 24.0, 5.6, 0.55, "crane",
               "world first, character small in it"),
    ShotConfig("wide", 0.35, 35.0, 4.0, 0.60, "tracking",
               "full set, subject placed in space"),
    ShotConfig("full", 0.85, 50.0, 2.8, 0.55, "dolly",
               "whole figure head to feet"),
    ShotConfig("medium", 1.35, 50.0, 2.8, 0.78, "push_in",
               "waist up; the dialogue workhorse"),
    ShotConfig("medium_close_up", 1.80, 85.0, 2.0, 0.88, "push_in",
               "chest up, face carries the scene"),
    ShotConfig("close_up", 2.00, 85.0, 1.8, 0.92, "rack_focus",
               "head and shoulders; eyes on the upper third"),
    ShotConfig("extreme_close_up", 2.00, 100.0, 2.8, 0.95, "rack_focus",
               "eyes/hands only; fraction capped, distance does it"),
    ShotConfig("over_shoulder", 1.20, 50.0, 2.8, 0.85, "truck",
               "foreground shoulder frames the speaker"),
    ShotConfig("two_shot", 1.10, 35.0, 4.0, 0.80, "orbit",
               "both figures, relationship in one frame"),
    ShotConfig("pov", 1.00, 35.0, 4.0, 0.92, "tracking",
               "camera is the character's eyes"),
    ShotConfig("insert", 0.25, 100.0, 2.8, 0.45, "push_in",
               "prop detail: letter, lantern, key"),
    ShotConfig("top_down", 0.60, 35.0, 5.6, 3.20, "crane",
               "overhead miniature-set reveal"),
)}


def shot_config(name):
    if name not in SHOT_TYPES:
        raise KeyError(f"unknown shot {name!r}; {sorted(SHOT_TYPES)}")
    return SHOT_TYPES[name]


def frame_subject(shot, subject_position=(0.0, 0.0, 0.0),
                  subject_height=1.7, azimuth_deg=0.0):
    """CameraState framing a subject per a shot type.

    Distance is solved from focal length + sensor height so the
    subject fills subject_height_fraction of the frame height
    (fraction > 1 crops into the subject: medium and closer);
    azimuth 0 places the camera at -Y (the Leap convention).  The
    solved distance is the slant range, so a high camera_height_
    fraction (top_down) pulls the camera overhead instead of merely
    raising it at the same horizontal offset.
    """
    if isinstance(shot, str):
        shot = shot_config(shot)
    if subject_height <= 0:
        raise ValueError("subject_height must be > 0")
    visible_height = subject_height / shot.subject_height_fraction
    distance = (visible_height / 2.0) / math.tan(math.radians(
        LensConfig("tmp", shot.focal_mm, shot.aperture)
        .vertical_fov_deg) / 2.0)
    azimuth = math.radians(azimuth_deg)
    cam_height = subject_position[2] + shot.camera_height_fraction \
        * subject_height
    target = (subject_position[0], subject_position[1],
              subject_position[2] + 0.55 * subject_height)
    rise = cam_height - target[2]
    horizontal = math.sqrt(max(distance * distance - rise * rise,
                               (0.12 * distance) ** 2))
    position = (subject_position[0] + horizontal * math.sin(azimuth),
                subject_position[1] - horizontal * math.cos(azimuth),
                cam_height)
    return CameraState.look_at(position, target,
                               focal_mm=shot.focal_mm,
                               aperture=shot.aperture)


__all__ = [
    "Vec3", "Quat", "vec_add", "vec_sub", "vec_scale", "vec_dot",
    "vec_cross", "vec_len", "vec_norm", "vec_lerp",
    "quat_norm", "quat_mul", "quat_conjugate", "quat_from_axis_angle",
    "quat_rotate", "quat_continuity", "quat_slerp",
    "quat_angle_between", "quat_look_at",
    "LensConfig", "LENSES", "focal_from_fov",
    "CameraState", "dolly", "truck", "pedestal", "pan", "tilt",
    "roll", "crane", "orbit", "track_to", "push_in", "pull_out",
    "zoom", "focus_on", "rack_focus", "depth_of_field",
    "EASINGS", "ease", "MOVE_KINDS", "CameraMove", "sample_move",
    "sample_trajectory", "interpolate_state",
    "handheld_offset", "apply_handheld", "quantize_time",
    "stop_motion_variation", "sample_stop_motion",
    "ShotConfig", "SHOT_TYPES", "shot_config", "frame_subject",
]
