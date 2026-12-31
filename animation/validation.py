"""Motion / stop-motion / lighting validation (pure python).

Automated checks only; visual review is separate and never implied.

Two layers:

* The original small helpers (``frame_jumps``, ``foot_slide``,
  ``ground_penetration``, ``loop_continuity``,
  ``held_frame_consistency``, ``brightness_pops``,
  ``validate_motion``) operating on bare sequences.  Their
  signatures and return shapes are unchanged.
* Frame-sequence validators for the cinematic rebuild:
  ``validate_frame_sequence(frames, config)`` plus the individual
  ``check_*`` functions it aggregates.  They operate on plain
  dicts / dataclasses -- no Blender import, no scene access --
  and return structured :class:`Issue` objects instead of bare
  tuples, so a caller can log, count and gate on them.

Frame format
------------
Each frame may be a dict, a dataclass, or any object with the
attributes below (``ShotSample``, ``PoseFrame``, ``MotionState``
and their ``to_dict()`` shapes are all understood; see
:func:`normalize_frame` for the exact extraction).  Every field
is optional; a check with no data to read is skipped, never
passed-by-default in disguise -- the report lists which checks
actually ran.

    {
      "frame": 12, "time": 0.5,          # timing (either/both)
      "cut": False,                      # intentional cut BEFORE
                                         # this frame: discontinuity
                                         # checks skip the seam
      "pose_index": 6,                   # or timing.pose_index
      "positions": {"hips": (x, y, z)},  # world-space points
      "transforms": [{"name": ..., "location": (x, y, z),
                      "rotation_quaternion": (w, x, y, z)}],
      "pose": {...},                     # PoseFrame(-dict) or a
                                         # clip pose channel dict
      "channels": {"blink": 0.0, "arm_raise": 12.0},
      "feet": {"L": {"position": (x, y, z),   # sole anchor,
                     "heel": (...), "toe": (...),
                     "planted": True, "load": 0.8}},
      "ik": [{"name": "arm_R", "root": (...), "mid": (...),
              "end": (...), "target": (...),
              "flexion_deg": 40.0, "reached": True,
              "limited": False,
              "limits": (2.0, 150.0)}],      # optional per chain
      "hand": {"position": (...), "prop_position": (...),
               "prop_radius": 0.04, "hand_radius": 0.03,
               "holding": True,
               "prop_penetration": 0.0,     # explicit fit result
               "prop_verdict": "contact"},
      "camera": {"location": (...),
                 "rotation_quaternion": (w, x, y, z),
                 "lens_mm": 50.0, "focus_distance": 6.0},
      "exposure": 1.0,                   # or lighting.exposure
      "lighting": {"exposure": 0.0,
                   "lights": [{"name": "key", "energy": 100}]},
    }

Spaces and units (read this before wiring sampled frames)
---------------------------------------------------------
Defaults assume Blender-style world space: Z up, ground plane
``z = 0``, metres-ish units, ~24 fps output.  Thresholds are
per-output-frame steps, so they scale with frame rate and with
the size of the character; treat the defaults as a starting
point per shot, not as physical law.

Body space (``animation.character_motion``, x forward / y down,
head units, sole at y = 7.25) needs
``ValidationConfig(ground=7.25, ground_axis=1, up_sign=-1, ...)``
and world-space feet: a planted foot in body space travels
backward as the ground scrolls under it, so add the root offset
before slide-checking it, or every honest stance will read as
skate.  Likewise the explicit ``prop_penetration`` fit value is
in palm-length units (``animation.hand_system`` tolerance 0.03)
while the sphere-proxy penetration is in world units; they have
separate thresholds for exactly that reason.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field, is_dataclass, replace

__all__ = [
    # legacy helpers
    "frame_jumps", "foot_slide", "ground_penetration",
    "loop_continuity", "held_frame_consistency",
    "brightness_pops", "validate_motion",
    # frame-sequence layer
    "Issue", "ValidationReport", "ValidationConfig",
    "normalize_frame", "normalize_frames",
    "check_finite", "check_frame_timing",
    "check_frame_jumps", "check_velocity_discontinuities",
    "check_planted_foot_slide", "check_ground_penetration",
    "check_ik_chains", "check_hand_prop_contact",
    "check_camera_continuity", "check_exposure_continuity",
    "check_stop_motion_holds",
    "validate_frame_sequence",
    "frame_fingerprint", "compare_frame_sequences",
    "check_repeatability",
]


# ------------------------------------------------------------------ legacy

def frame_jumps(positions, max_step):
    """Indices where consecutive positions jump more than max_step."""
    bad = []
    for i in range(1, len(positions)):
        d = math.dist(positions[i - 1], positions[i])
        if d > max_step:
            bad.append((i, d))
    return bad


def foot_slide(foot_positions, planted, max_slide=0.01):
    """Planted frames where the foot moved: slide defects."""
    bad = []
    for i in range(1, len(foot_positions)):
        if planted[i] and planted[i - 1]:
            d = math.dist(foot_positions[i - 1], foot_positions[i])
            if d > max_slide:
                bad.append((i, d))
    return bad


def ground_penetration(ys, ground=0.0, tol=0.001):
    return [(i, y) for i, y in enumerate(ys) if y < ground - tol]


def loop_continuity(first, last, tol=1e-6):
    return math.dist(first, last) <= tol


def held_frame_consistency(frames, hold=2):
    """Stop-motion on twos: frames in each hold group must be identical."""
    bad = []
    for g in range(0, len(frames) - hold + 1, hold):
        if any(frames[g + k] != frames[g] for k in range(1, hold)):
            bad.append(g)
    return bad


def brightness_pops(values, max_delta=0.25):
    return [(i, values[i] - values[i - 1])
            for i in range(1, len(values))
            if abs(values[i] - values[i - 1]) > max_delta]


def validate_motion(positions, max_step=0.5):
    jumps = frame_jumps(positions, max_step)
    return {"ok": not jumps, "jumps": jumps, "frames": len(positions)}


# ------------------------------------------------------------- issue/report

@dataclass(frozen=True)
class Issue:
    """One validation defect.  ``index`` is the position in the
    sampled sequence, ``frame`` the frame number if the frame
    carried one (else the index), ``channel`` the point / chain /
    channel at fault, ``value`` the measured quantity and
    ``limit`` the threshold it broke (either may be None for
    structural defects)."""
    code: str
    message: str
    index: int | None = None
    frame: int | None = None
    channel: str | None = None
    value: float | None = None
    limit: float | None = None

    def to_dict(self):
        return {"code": self.code, "message": self.message,
                "index": self.index, "frame": self.frame,
                "channel": self.channel, "value": self.value,
                "limit": self.limit}

    def __str__(self):
        where = self.frame if self.frame is not None else self.index
        return "[%s] frame %s %s: %s" % (
            self.code, where, self.channel or "-", self.message)


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple = ()
    frames: int = 0
    checks: tuple = ()

    @property
    def ok(self):
        return not self.issues

    def codes(self):
        return tuple(issue.code for issue in self.issues)

    def by_code(self, code):
        return tuple(i for i in self.issues if i.code == code)

    def summary(self):
        if self.ok:
            return ("OK: %d frames, checks %s"
                    % (self.frames, ", ".join(self.checks) or "none"))
        lines = ["%d issue(s) over %d frames (checks: %s):"
                 % (len(self.issues), self.frames,
                    ", ".join(self.checks) or "none")]
        lines += ["  " + str(issue) for issue in self.issues]
        return "\n".join(lines)

    def assert_ok(self):
        if not self.ok:
            raise AssertionError(self.summary())
        return self

    def to_dict(self):
        return {"ok": self.ok, "frames": self.frames,
                "checks": list(self.checks),
                "issues": [i.to_dict() for i in self.issues]}

    def __iter__(self):
        return iter(self.issues)

    def __len__(self):
        return len(self.issues)


@dataclass
class ValidationConfig:
    """Thresholds for :func:`validate_frame_sequence`.

    Defaults: Blender Z-up world, ground z=0, metres-ish, 24 fps.
    A threshold of None disables that sub-check.  ``cuts`` holds
    sequence indices whose incoming transition is an intentional
    cut.  ``channel_limits`` maps scalar channel names to their
    own per-frame step limit (degrees and 0..1 channels cannot
    share one number); ``ik_limits`` is a (min, max) flexion pair
    or {chain name: (min, max)}; ``segment_lengths`` is
    {chain name: (len_a, len_b)} for stretch checks against
    authored lengths (length *changes* are always checked).
    """
    # discontinuities
    max_position_step: float | None = 0.35
    max_acceleration: float | None = 0.5
    max_scalar_step: float | None = None
    channel_limits: dict = field(default_factory=dict)
    max_rotation_deg: float | None = 25.0
    flag_channel_dropout: bool = True
    ignore_channels: tuple = ()
    cuts: tuple = ()
    # feet / ground
    max_foot_slide: float = 0.01
    max_foot_drift: float | None = 0.03
    foot_vertical_tol: float = 0.02
    min_foot_load: float = 0.0
    ground: float = 0.0
    ground_axis: int = 2
    up_sign: float = 1.0
    ground_tol: float = 0.005
    max_planted_float: float | None = None
    include_ik_ground: bool = False
    # IK
    max_ik_error: float = 0.02
    ik_length_tol: float = 0.01
    ik_limits: object = None
    segment_lengths: dict = field(default_factory=dict)
    flag_ik_limited: bool = True
    check_pole_flip: bool = True
    # hand / prop
    max_hand_prop_distance: float = 0.05
    max_prop_penetration: float = 0.005
    max_explicit_penetration: float = 0.03
    max_grip_slip: float | None = 0.02
    # camera / exposure
    max_camera_step: float | None = 0.5
    max_camera_rotation_deg: float | None = 15.0
    max_lens_step_mm: float | None = None
    max_focus_step: float | None = None
    max_target_step: float | None = None
    max_exposure_delta: float | None = 0.10
    max_exposure_relative_delta: float | None = None
    max_light_energy_relative_delta: float | None = 0.35
    # stop motion / timing
    hold_frames: int | None = None
    hold_tol: float = 1e-6
    require_pose_change: bool = False
    check_timing: bool = True
    expected_frame_step: int | None = 1


# ------------------------------------------------------------ normalization

_MISSING = object()


def _get(obj, *names, default=None):
    """First present field among ``names`` on a dict or object."""
    for name in names:
        if isinstance(obj, dict):
            if name in obj and obj[name] is not None:
                return obj[name]
        elif obj is not None and hasattr(obj, name):
            value = getattr(obj, name)
            if value is not None:
                return value
    return default


def _num(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("%s must be a number, got %s"
                        % (name, type(value).__name__))
    return float(value)          # nan/inf pass through: flagged


def _vec(value, name, lengths=(2, 3)):
    if value is None:
        return None
    if isinstance(value, (str, bytes)) \
            or not isinstance(value, (tuple, list)):
        raise TypeError("%s must be a tuple/list point" % name)
    if len(value) not in lengths:
        raise ValueError("%s must have length in %s, got %d"
                         % (name, lengths, len(value)))
    return tuple(_num(v, "%s[%d]" % (name, i))
                 for i, v in enumerate(value))


def _pairs(value):
    """dict or iterable of (key, value) pairs -> dict."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    return {str(k): v for k, v in value}


def _add_channel(positions, scalars, quats, name, value):
    """Route one pose channel value by shape/name."""
    if isinstance(value, bool):
        scalars[name] = float(value)
    elif isinstance(value, (int, float)):
        scalars[name] = _num(value, name)
    elif isinstance(value, (tuple, list)):
        if len(value) == 4 and name.endswith(("_quat", ".quat")):
            quats[name] = _vec(value, name, lengths=(4,))
        elif len(value) in (2, 3):
            positions[name] = _vec(value, name)
        else:
            for i, component in enumerate(value):
                scalars["%s[%d]" % (name, i)] = _num(component, name)
    else:
        raise TypeError("channel %r must be a number or tuple, "
                        "got %s" % (name, type(value).__name__))


def _add_transforms(positions, quats, transforms):
    if transforms is None:
        return
    items = transforms.items() if isinstance(transforms, dict) \
        else ((None, t) for t in transforms)
    for key, item in items:
        name = _get(item, "name", default=key)
        if name is None:
            raise TypeError("transform without a name")
        name = str(name)
        location = _get(item, "location", "position")
        if location is not None:
            positions[name] = _vec(location, name + ".location")
        quat = _get(item, "rotation_quaternion", "quaternion")
        if quat is not None:
            quats[name] = _vec(quat, name + ".quaternion",
                               lengths=(4,))


def _normalize_foot(name, foot):
    points = {}
    anchor = _get(foot, "position", "sole", "anchor")
    if anchor is not None:
        points["position"] = _vec(anchor, name + ".position")
    for point_name in ("heel", "toe", "ankle"):
        point = _get(foot, point_name)
        if point is None and point_name == "ankle":
            point = _get(foot, "end")
        if point is not None:
            points[point_name] = _vec(point, name + "." + point_name)
    planted = _get(foot, "planted")
    load = _get(foot, "load", "weight")
    contact = _get(foot, "contact")
    if isinstance(contact, bool):
        if planted is None:
            planted = contact
    elif contact is not None and load is None:
        load = contact            # graded limb contact = load
    if planted is None:
        planted = bool(load) if load is not None else False
    return {"name": str(name), "points": points,
            "planted": bool(planted),
            "load": None if load is None else _num(load, name + ".load")}


def _normalize_ik(name, chain):
    # LimbSolution wraps the solver result in .ik
    inner = _get(chain, "ik")
    source = inner if inner is not None and _get(chain, "root") is None \
        else chain
    limits = _get(chain, "limits", default=_get(source, "limits"))
    if limits is None:
        lo = _get(chain, "min_flexion_deg",
                  default=_get(source, "min_flexion_deg"))
        hi = _get(chain, "max_flexion_deg",
                  default=_get(source, "max_flexion_deg"))
        if lo is not None or hi is not None:
            limits = (0.0 if lo is None else _num(lo, "min_flexion"),
                      180.0 if hi is None else _num(hi, "max_flexion"))
    elif hasattr(limits, "min_flexion_deg"):
        limits = (float(limits.min_flexion_deg),
                  float(limits.max_flexion_deg))
    elif limits is not None:
        limits = tuple(_num(v, "ik limits") for v in limits)
        if len(limits) != 2:
            raise ValueError("ik limits must be (min, max) flexion")
    out = {"name": str(_get(chain, "name", default=name or "ik")),
           "limits": limits}
    for point_name in ("root", "mid", "end", "target"):
        point = _get(source, point_name)
        out[point_name] = None if point is None else _vec(
            point, out["name"] + "." + point_name)
    for field_name in ("flexion_deg", "extension"):
        value = _get(chain, field_name, default=_get(source, field_name))
        out[field_name] = None if value is None else _num(
            value, out["name"] + "." + field_name)
    if out["flexion_deg"] == 0.0:
        # IKTargetContract defaults flexion_deg to 0.0; a bent
        # chain reporting exactly 0 is that default, not a solver
        # claim (a truly straight chain matches geometry anyway).
        out["flexion_deg"] = None
    for field_name in ("reached", "limited"):
        value = _get(chain, field_name, default=_get(source, field_name))
        out[field_name] = None if value is None else bool(value)
    for field_name, aliases in (("len_a", ("len_a", "length_a")),
                                ("len_b", ("len_b", "length_b"))):
        value = _get(chain, *aliases, default=_get(source, *aliases))
        out[field_name] = None if value is None else _num(
            value, out["name"] + "." + field_name)
    return out


def _normalize_contact(name, hand, prop):
    def pick(*names, default=None):
        value = _get(hand, *names)
        return default if value is None else value

    hand_point = pick("position", "palm", "wrist", "hand_position",
                      "grip_point")
    prop_point = pick("prop_position", "prop_center", "prop_centre")
    prop_radius = pick("prop_radius")
    if prop is not None:
        if prop_point is None:
            transform = _get(prop, "transform")
            prop_point = _get(prop, "position", "center", "centre",
                              "location")
            if prop_point is None and transform is not None:
                prop_point = _get(transform, "location", "position")
        if prop_radius is None:
            prop_radius = _get(prop, "radius", "prop_radius")
            if prop_radius is None:
                prop_radius = _pairs(_get(prop, "params")).get("radius")
    holding = pick("holding")
    if holding is None:
        # HandGripContract.holding is a property: present only
        # when a prop fit seated the fingers.
        holding = _get(hand, "holding")
    expected = pick("expected", "contact_expected", "expect_contact")
    if expected is None:
        expected = holding
    penetration = pick("prop_penetration", "penetration")
    verdict = pick("prop_verdict", "verdict", default="")
    return {
        "name": str(name),
        "hand": None if hand_point is None else _vec(hand_point, "hand"),
        "prop": None if prop_point is None else _vec(prop_point, "prop"),
        "hand_radius": _num(pick("hand_radius", "palm_radius",
                                 default=0.0), "hand_radius"),
        "prop_radius": None if prop_radius is None
                       else _num(prop_radius, "prop_radius"),
        "holding": None if holding is None else bool(holding),
        "expected": None if expected is None else bool(expected),
        "penetration": None if penetration is None
                       else _num(penetration, "prop_penetration"),
        "verdict": str(verdict or ""),
        "grip": None if pick("grip") is None else _num(pick("grip"), "grip"),
    }


def normalize_frame(frame, index=0):
    """Extract the comparable state of one frame into a plain dict.

    This is the wiring contract: whatever the sampler emits --
    dict, ``ShotSample``/``PoseFrame`` dataclass, ``to_dict()``
    output, clip pose dict, ``MotionState`` -- the checks read
    only this normalized shape.  Malformed numbers/points raise
    TypeError/ValueError loudly; NaN/inf pass through and are
    reported by :func:`check_finite` as issues.
    """
    if frame is None:
        raise TypeError("frame %d is None" % index)
    positions, scalars, quats = {}, {}, {}

    for source_name in ("positions", "joints", "points"):
        for name, point in _pairs(_get(frame, source_name)).items():
            positions[str(name)] = _vec(point, str(name))
    _add_transforms(positions, quats, _get(frame, "transforms"))

    pose = _get(frame, "pose")
    if pose is not None:
        pose_transforms = _get(pose, "transforms")
        if pose_transforms is not None:
            _add_transforms(positions, quats, pose_transforms)
            for name, value in _pairs(_get(pose, "scalars")).items():
                scalars[str(name)] = _num(value, str(name))
        elif isinstance(pose, dict):
            for name, value in pose.items():
                _add_channel(positions, scalars, quats, str(name), value)
    for source_name in ("channels", "scalars"):
        for name, value in _pairs(_get(frame, source_name)).items():
            _add_channel(positions, scalars, quats, str(name), value)

    # MotionState-style attributes (body space; see module docstring)
    com = _get(frame, "com")
    if com is not None:
        positions.setdefault("com", _vec(com, "com"))
    head = _get(frame, "head")
    if head is not None and _get(head, "position") is not None:
        positions.setdefault(
            "head", _vec(_get(head, "position"), "head.position"))

    feet = {}
    raw_feet = _get(frame, "feet")
    if isinstance(raw_feet, dict):
        feet_items = raw_feet.items()
    elif raw_feet is not None:
        feet_items = ((_get(f, "name", "side", default=str(i)), f)
                      for i, f in enumerate(raw_feet))
    else:
        feet_items = ()
    for name, foot in feet_items:
        feet[str(name)] = _normalize_foot(str(name), foot)
    for side in ("near", "far", "left", "right", "L", "R"):
        foot = _get(frame, "foot_" + side)
        if foot is not None and side not in feet:
            feet[side] = _normalize_foot(side, foot)

    ik = []
    raw_ik = _get(frame, "ik", "ik_chains", "chains")
    if isinstance(raw_ik, dict) and _get(raw_ik, "root") is not None:
        ik.append(_normalize_ik(_get(raw_ik, "name", default="ik"), raw_ik))
    elif isinstance(raw_ik, dict):
        ik += [_normalize_ik(name, chain)
               for name, chain in raw_ik.items()]
    elif raw_ik is not None:
        ik += [_normalize_ik(_get(c, "name", default="ik%d" % i), c)
               for i, c in enumerate(raw_ik)]

    contacts = []
    raw_contacts = _get(frame, "contacts")
    if raw_contacts is not None:
        items = raw_contacts.items() if isinstance(raw_contacts, dict) \
            else ((None, c) for c in raw_contacts)
        for name, contact in items:
            contacts.append(_normalize_contact(
                name or _get(contact, "name", default="hand"),
                contact, _get(contact, "prop")))
    hand = _get(frame, "hand")
    if hand is not None:
        contacts.append(_normalize_contact(
            _get(hand, "name", default="hand"), hand,
            _get(frame, "prop")))

    camera = None
    raw_camera = _get(frame, "camera")
    if raw_camera is not None:
        quat = _get(raw_camera, "rotation_quaternion", "quaternion")
        euler = _get(raw_camera, "rotation_euler_deg", "euler_deg")
        camera = {
            "location": _vec(_get(raw_camera, "location", "position"),
                             "camera.location"),
            "quaternion": None if quat is None else _vec(
                quat, "camera.quaternion", lengths=(4,)),
            "euler_deg": None if euler is None else _vec(
                euler, "camera.euler_deg", lengths=(3,)),
            "target": _vec(_get(raw_camera, "target"), "camera.target"),
            "lens_mm": _get(raw_camera, "lens_mm", "lens"),
            "focus_distance": _get(raw_camera, "focus_distance",
                                   "focus"),
        }
        for key in ("lens_mm", "focus_distance"):
            if camera[key] is not None:
                camera[key] = _num(camera[key], "camera." + key)

    exposures = {}
    exposure = _get(frame, "exposure")
    if exposure is not None:
        exposures["exposure"] = _num(exposure, "exposure")
    lighting = _get(frame, "lighting")
    light_energies = {}
    if lighting is not None:
        lit_exposure = _get(lighting, "exposure")
        if lit_exposure is not None:
            exposures["lighting_exposure"] = _num(lit_exposure,
                                                  "lighting.exposure")
        lights = _get(lighting, "lights")
        if lights is not None:
            items = lights.items() if isinstance(lights, dict) \
                else ((_get(l, "name", default="light%d" % i), l)
                      for i, l in enumerate(lights))
            for name, light in items:
                energy = _get(light, "energy") \
                    if not isinstance(light, (int, float)) else light
                if energy is not None:
                    light_energies[str(name)] = _num(
                        energy, "light %s energy" % name)
    if raw_camera is not None and _get(raw_camera, "exposure") is not None:
        exposures.setdefault(
            "camera_exposure",
            _num(_get(raw_camera, "exposure"), "camera.exposure"))

    timing = _get(frame, "timing")
    pose_index = _get(frame, "pose_index")
    if pose_index is None and timing is not None:
        pose_index = _get(timing, "pose_index")
    frame_number = _get(frame, "frame", "frame_number", "index")
    time = _get(frame, "time", "t")
    return {
        "index": index,
        "frame": None if frame_number is None else int(frame_number),
        "time": None if time is None else _num(time, "time"),
        "cut": bool(_get(frame, "cut", "is_cut", default=False)),
        "pose_index": None if pose_index is None else int(pose_index),
        "positions": positions, "scalars": scalars, "quats": quats,
        "feet": feet, "ik": ik, "contacts": contacts,
        "camera": camera, "exposures": exposures,
        "light_energies": light_energies,
    }


def normalize_frames(frames):
    return [normalize_frame(frame, i) for i, frame in enumerate(frames)]


def _issue(code, nf, message, channel=None, value=None, limit=None):
    return Issue(code=code, message=message, index=nf["index"],
                 frame=nf["frame"] if nf["frame"] is not None
                 else nf["index"],
                 channel=channel, value=value, limit=limit)


def _is_cut(nf, cuts):
    return nf["cut"] or nf["index"] in cuts


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _quat_angle_deg(a, b):
    """Angle between two quaternions (w, x, y, z), degrees.
    Sign-insensitive: q and -q are the same rotation."""
    na = math.sqrt(sum(v * v for v in a))
    nb = math.sqrt(sum(v * v for v in b))
    if na == 0.0 or nb == 0.0:
        return math.inf
    dot = abs(sum(x * y for x, y in zip(a, b))) / (na * nb)
    return math.degrees(2.0 * math.acos(min(1.0, dot)))


def _flexion_deg(root, mid, end):
    """Bend at mid: 0 straight, 180 folded flat (ik.py convention)."""
    u = tuple(r - m for r, m in zip(root, mid))
    v = tuple(e - m for e, m in zip(end, mid))
    nu = math.sqrt(sum(x * x for x in u))
    nv = math.sqrt(sum(x * x for x in v))
    if nu == 0.0 or nv == 0.0:
        return 0.0
    dot = sum(x * y for x, y in zip(u, v)) / (nu * nv)
    interior = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
    return 180.0 - interior


def _flatten_normalized(nf):
    """Comparable path -> float map of one normalized frame,
    excluding frame/time/cut (identity, not performance)."""
    flat = {}
    for name, point in nf["positions"].items():
        for i, v in enumerate(point):
            flat["pos.%s[%d]" % (name, i)] = v
    for name, value in nf["scalars"].items():
        flat["scalar." + name] = value
    for name, quat in nf["quats"].items():
        # canonical sign so q / -q compare equal
        sign = -1.0 if next((v for v in quat if v != 0.0), 1.0) < 0 else 1.0
        for i, v in enumerate(quat):
            flat["quat.%s[%d]" % (name, i)] = sign * v
    for side, foot in nf["feet"].items():
        flat["foot.%s.planted" % side] = 1.0 if foot["planted"] else 0.0
        for point_name, point in foot["points"].items():
            for i, v in enumerate(point):
                flat["foot.%s.%s[%d]" % (side, point_name, i)] = v
    for chain in nf["ik"]:
        for point_name in ("root", "mid", "end", "target"):
            point = chain[point_name]
            if point is not None:
                for i, v in enumerate(point):
                    flat["ik.%s.%s[%d]" % (chain["name"], point_name, i)] = v
    for contact in nf["contacts"]:
        for point_name in ("hand", "prop"):
            point = contact[point_name]
            if point is not None:
                for i, v in enumerate(point):
                    flat["contact.%s.%s[%d]"
                         % (contact["name"], point_name, i)] = v
    if nf["camera"] is not None:
        for key in ("location", "quaternion", "euler_deg", "target"):
            point = nf["camera"][key]
            if point is not None:
                for i, v in enumerate(point):
                    flat["camera.%s[%d]" % (key, i)] = v
        for key in ("lens_mm", "focus_distance"):
            if nf["camera"][key] is not None:
                flat["camera." + key] = nf["camera"][key]
    for name, value in nf["exposures"].items():
        flat[name] = value
    for name, value in nf["light_energies"].items():
        flat["light.%s.energy" % name] = value
    return flat


# ------------------------------------------------------------------- checks

def check_finite(frames):
    """NaN/inf anywhere in the comparable state.  A NaN step
    compares False against every threshold, so without this
    check poisoned motion would sail through all the others."""
    issues = []
    for nf in normalize_frames(frames):
        for path, value in sorted(_flatten_normalized(nf).items()):
            if not math.isfinite(value):
                issues.append(_issue(
                    "non_finite", nf,
                    "%s is %r" % (path, value), channel=path,
                    value=value))
    return issues


def check_frame_timing(frames, expected_frame_step=1):
    """Frame numbers advance by ``expected_frame_step`` (None =
    any forward step) and time strictly increases.  A duplicate
    or reversed frame is a sampling bug, not a hold."""
    issues = []
    normalized = normalize_frames(frames)
    for prev, cur in zip(normalized, normalized[1:]):
        if prev["frame"] is not None and cur["frame"] is not None:
            step = cur["frame"] - prev["frame"]
            if step <= 0 or (expected_frame_step is not None
                             and step != expected_frame_step):
                issues.append(_issue(
                    "frame_timing", cur,
                    "frame number step %d (expected %s)"
                    % (step, expected_frame_step),
                    value=float(step),
                    limit=None if expected_frame_step is None
                    else float(expected_frame_step)))
        if prev["time"] is not None and cur["time"] is not None \
                and cur["time"] <= prev["time"]:
            issues.append(_issue(
                "frame_timing", cur,
                "time does not increase: %g -> %g"
                % (prev["time"], cur["time"]),
                value=cur["time"] - prev["time"], limit=0.0))
    return issues


def check_frame_jumps(frames, max_step=0.35, max_scalar_step=None,
                      channel_limits=None, max_rotation_deg=25.0,
                      flag_channel_dropout=True, ignore=(), cuts=()):
    """Per-frame discontinuities: point steps, scalar channel
    steps (per-channel limits win over ``max_scalar_step``),
    quaternion rotation steps, and channels appearing/vanishing
    mid-shot (pop-in).  Transitions into a cut frame are exempt.
    """
    issues = []
    normalized = normalize_frames(frames)
    ignore = set(ignore)
    channel_limits = dict(channel_limits or {})
    cuts = set(cuts)
    for prev, cur in zip(normalized, normalized[1:]):
        if _is_cut(cur, cuts):
            continue
        for name in sorted(set(prev["positions"])
                           | set(cur["positions"])):
            if name in ignore:
                continue
            a, b = prev["positions"].get(name), cur["positions"].get(name)
            if a is None or b is None:
                if flag_channel_dropout:
                    issues.append(_issue(
                        "channel_dropout", cur,
                        "position %r %s mid-shot"
                        % (name, "appears" if a is None else "vanishes"),
                        channel=name))
                continue
            if max_step is not None and len(a) == len(b):
                step = _dist(a, b)
                if step > max_step:
                    issues.append(_issue(
                        "frame_jump", cur,
                        "%r moved %.4g in one frame (limit %.4g)"
                        % (name, step, max_step),
                        channel=name, value=step, limit=max_step))
        for name in sorted(set(prev["scalars"]) | set(cur["scalars"])):
            if name in ignore:
                continue
            a, b = prev["scalars"].get(name), cur["scalars"].get(name)
            if a is None or b is None:
                if flag_channel_dropout:
                    issues.append(_issue(
                        "channel_dropout", cur,
                        "scalar %r %s mid-shot"
                        % (name, "appears" if a is None else "vanishes"),
                        channel=name))
                continue
            limit = channel_limits.get(name, max_scalar_step)
            if limit is not None and abs(b - a) > limit:
                issues.append(_issue(
                    "scalar_jump", cur,
                    "%r stepped %.4g in one frame (limit %.4g)"
                    % (name, b - a, limit),
                    channel=name, value=abs(b - a), limit=limit))
        if max_rotation_deg is not None:
            for name in sorted(set(prev["quats"]) & set(cur["quats"])):
                if name in ignore:
                    continue
                angle = _quat_angle_deg(prev["quats"][name],
                                        cur["quats"][name])
                if angle > max_rotation_deg:
                    issues.append(_issue(
                        "rotation_jump", cur,
                        "%r rotated %.3g deg in one frame (limit %.3g)"
                        % (name, angle, max_rotation_deg),
                        channel=name, value=angle,
                        limit=max_rotation_deg))
    return issues


def check_velocity_discontinuities(frames, max_acceleration=0.5,
                                   max_scalar_acceleration=None,
                                   ignore=(), cuts=()):
    """Second-difference pops: teleport-and-return or a velocity
    kink whose individual steps each stay under the jump limit
    but whose direction/speed snaps.  |p[i] - 2p[i-1] + p[i-2]|
    per point (units per frame^2)."""
    issues = []
    normalized = normalize_frames(frames)
    ignore = set(ignore)
    cuts = set(cuts)
    for i in range(2, len(normalized)):
        a, b, c = normalized[i - 2], normalized[i - 1], normalized[i]
        if _is_cut(b, cuts) or _is_cut(c, cuts):
            continue
        if max_acceleration is not None:
            for name in sorted(set(a["positions"])
                               & set(b["positions"])
                               & set(c["positions"])):
                if name in ignore:
                    continue
                pa, pb, pc = (a["positions"][name], b["positions"][name],
                              c["positions"][name])
                if not (len(pa) == len(pb) == len(pc)):
                    continue
                accel = math.sqrt(sum(
                    (pc[k] - 2.0 * pb[k] + pa[k]) ** 2
                    for k in range(len(pa))))
                if accel > max_acceleration:
                    issues.append(_issue(
                        "velocity_discontinuity", c,
                        "%r velocity snapped: second difference %.4g "
                        "(limit %.4g)" % (name, accel, max_acceleration),
                        channel=name, value=accel,
                        limit=max_acceleration))
        if max_scalar_acceleration is not None:
            for name in sorted(set(a["scalars"]) & set(b["scalars"])
                               & set(c["scalars"])):
                if name in ignore:
                    continue
                accel = abs(c["scalars"][name] - 2.0 * b["scalars"][name]
                            + a["scalars"][name])
                if accel > max_scalar_acceleration:
                    issues.append(_issue(
                        "velocity_discontinuity", c,
                        "scalar %r velocity snapped: second difference "
                        "%.4g (limit %.4g)"
                        % (name, accel, max_scalar_acceleration),
                        channel=name, value=accel,
                        limit=max_scalar_acceleration))
    return issues


def check_planted_foot_slide(frames, max_slide=0.01, max_drift=0.03,
                             vertical_tol=0.02, min_load=0.0,
                             ground=None, ground_axis=2, up_sign=1.0,
                             contact_tol=0.02, cuts=()):
    """Planted-foot skate, in world space.

    Per-frame slide while planted on both frames, plus cumulative
    drift from where the foot planted -- slow skate under the
    per-frame threshold is still skate.  The sole ``position``
    anchor is checked on the ground plane.  Heel/toe points are
    checked only while settled (vertical movement within
    ``vertical_tol``, and near ``ground`` when a ground plane is
    given for their dimension), so heel-strike lowering and
    heel-rise roll -- where the point legitimately travels --
    are not flagged, while a settled heel/toe dragging sideways
    is.  Feet carrying less than ``min_load`` are exempt.
    """
    issues = []
    normalized = normalize_frames(frames)
    cuts = set(cuts)
    # (side, point) -> (anchor point, plant index) for drift
    anchors = {}
    for i, nf in enumerate(normalized):
        prev = normalized[i - 1] if i else None
        for side, foot in sorted(nf["feet"].items()):
            load_ok = foot["load"] is None or foot["load"] >= min_load
            active = foot["planted"] and load_ok
            for point_name, point in sorted(foot["points"].items()):
                key = (side, point_name)
                if not active or _is_cut(nf, cuts):
                    anchors.pop(key, None)
                    continue
                axis = ground_axis if len(point) > ground_axis \
                    else len(point) - 1
                ground_axes = [k for k in range(len(point)) if k != axis]
                settled = True
                if point_name in ("heel", "toe"):
                    if ground is not None and len(point) > ground_axis:
                        height = (point[axis] - ground) * up_sign
                        settled = height <= contact_tol
                prev_point = None
                if prev is not None:
                    prev_foot = prev["feet"].get(side)
                    if prev_foot is not None and prev_foot["planted"] \
                            and (prev_foot["load"] is None
                                 or prev_foot["load"] >= min_load):
                        prev_point = prev_foot["points"].get(point_name)
                if prev_point is not None and len(prev_point) == len(point):
                    if point_name in ("heel", "toe") and abs(
                            point[axis] - prev_point[axis]) > vertical_tol:
                        settled = False       # rolling/lowering
                    if settled:
                        slide = math.sqrt(sum(
                            (point[k] - prev_point[k]) ** 2
                            for k in ground_axes))
                        if slide > max_slide:
                            issues.append(_issue(
                                "foot_slide", nf,
                                "planted %s %s slid %.4g in one frame "
                                "(limit %.4g)"
                                % (side, point_name, slide, max_slide),
                                channel="%s.%s" % (side, point_name),
                                value=slide, limit=max_slide))
                if not settled:
                    anchors.pop(key, None)
                elif key not in anchors:
                    anchors[key] = point
                elif max_drift is not None:
                    anchor = anchors[key]
                    if len(anchor) == len(point):
                        drift = math.sqrt(sum(
                            (point[k] - anchor[k]) ** 2
                            for k in ground_axes))
                        if drift > max_drift:
                            issues.append(_issue(
                                "foot_drift", nf,
                                "planted %s %s drifted %.4g from its "
                                "plant point (limit %.4g)"
                                % (side, point_name, drift, max_drift),
                                channel="%s.%s" % (side, point_name),
                                value=drift, limit=max_drift))
                            anchors[key] = point   # report once/step
        # feet that vanished lose their anchor
        for key in [k for k in anchors if k[0] not in nf["feet"]]:
            anchors.pop(key, None)
    return issues


def check_ground_penetration(frames, ground=0.0, axis=2, up_sign=1.0,
                             tol=0.005, ignore=(), include_ik=False,
                             max_planted_float=None):
    """Points below the ground plane: height
    ``(coord - ground) * up_sign < -tol``.  ``up_sign=-1`` is
    y-down body space.  Points whose dimension has no ``axis``
    are skipped (configure the axis for the space you sampled).
    With ``max_planted_float``, a planted sole anchor hovering
    above the ground is flagged too."""
    issues = []
    ignore = set(ignore)
    for nf in normalize_frames(frames):
        points = dict(nf["positions"])
        for side, foot in nf["feet"].items():
            for point_name, point in foot["points"].items():
                points["%s.%s" % (side, point_name)] = point
            if max_planted_float is not None and foot["planted"]:
                anchor = foot["points"].get("position")
                if anchor is not None and len(anchor) > axis:
                    height = (anchor[axis] - ground) * up_sign
                    if height > max_planted_float:
                        issues.append(_issue(
                            "foot_float", nf,
                            "planted %s sole floats %.4g above ground "
                            "(limit %.4g)"
                            % (side, height, max_planted_float),
                            channel=side, value=height,
                            limit=max_planted_float))
        if include_ik:
            for chain in nf["ik"]:
                for point_name in ("root", "mid", "end"):
                    if chain[point_name] is not None:
                        points["%s.%s" % (chain["name"], point_name)] \
                            = chain[point_name]
        for name, point in sorted(points.items()):
            if name in ignore or len(point) <= axis:
                continue
            height = (point[axis] - ground) * up_sign
            if height < -tol:
                issues.append(_issue(
                    "ground_penetration", nf,
                    "%r is %.4g below ground (tol %.4g)"
                    % (name, -height, tol),
                    channel=name, value=-height, limit=tol))
    return issues


def _resolve_ik_limits(chain, limits):
    if chain["limits"] is not None:
        return chain["limits"]
    if limits is None:
        return None
    if isinstance(limits, dict):
        value = limits.get(chain["name"])
        return None if value is None else tuple(value)
    return tuple(limits)


def check_ik_chains(frames, max_error=0.02, length_tol=0.01,
                    limits=None, segment_lengths=None,
                    flag_limited=True, check_pole_flip=True, cuts=()):
    """IK reachability and joint limits, from geometry -- the
    reported flags are cross-checked, never trusted alone:

    * target beyond (or inside) the chain's reach -> unreachable
    * end point missing the target -> ik_error
    * flexion (computed from root/mid/end) outside limits ->
      joint_limit; reported flexion disagreeing with geometry ->
      flexion_mismatch
    * segment lengths changing across the sequence, or differing
      from authored ``segment_lengths`` / per-chain len_a/len_b ->
      segment_stretch
    * solver ``limited`` flag set -> ik_limited (disable with
      ``flag_limited=False`` for intentional full reaches)
    * mid joint flipping to the other side of the root->end line
      between frames -> pole_flip (knee/elbow pop)
    """
    issues = []
    normalized = normalize_frames(frames)
    segment_lengths = dict(segment_lengths or {})
    cuts = set(cuts)
    first_lengths = {}
    prev_poles = {}
    for nf in normalized:
        if _is_cut(nf, cuts):
            first_lengths.clear()
            prev_poles.clear()
        for chain in nf["ik"]:
            name = chain["name"]
            root, mid, end, target = (chain["root"], chain["mid"],
                                      chain["end"], chain["target"])
            if root is None or mid is None or end is None:
                issues.append(_issue(
                    "ik_incomplete", nf,
                    "chain %r missing root/mid/end" % name,
                    channel=name))
                continue
            len_a = _dist(root, mid)
            len_b = _dist(mid, end)
            expected = segment_lengths.get(name)
            if expected is None and chain["len_a"] is not None \
                    and chain["len_b"] is not None:
                expected = (chain["len_a"], chain["len_b"])
            if expected is not None:
                for label, measured, want in (
                        ("len_a", len_a, expected[0]),
                        ("len_b", len_b, expected[1])):
                    if abs(measured - want) > length_tol:
                        issues.append(_issue(
                            "segment_stretch", nf,
                            "%r %s is %.4g, authored %.4g (tol %.4g)"
                            % (name, label, measured, want, length_tol),
                            channel=name, value=abs(measured - want),
                            limit=length_tol))
            elif name in first_lengths:
                for label, measured, want in (
                        ("len_a", len_a, first_lengths[name][0]),
                        ("len_b", len_b, first_lengths[name][1])):
                    if abs(measured - want) > length_tol:
                        issues.append(_issue(
                            "segment_stretch", nf,
                            "%r %s changed %.4g -> %.4g (tol %.4g)"
                            % (name, label, want, measured, length_tol),
                            channel=name, value=abs(measured - want),
                            limit=length_tol))
            else:
                first_lengths[name] = (len_a, len_b)

            flexion = _flexion_deg(root, mid, end)
            chain_limits = _resolve_ik_limits(chain, limits)
            if chain_limits is not None:
                lo, hi = chain_limits
                if flexion < lo - 1e-6 or flexion > hi + 1e-6:
                    issues.append(_issue(
                        "joint_limit", nf,
                        "%r flexion %.3g deg outside [%.3g, %.3g]"
                        % (name, flexion, lo, hi),
                        channel=name, value=flexion,
                        limit=lo if flexion < lo else hi))
            if chain["flexion_deg"] is not None and abs(
                    chain["flexion_deg"] - flexion) > 1.0:
                issues.append(_issue(
                    "flexion_mismatch", nf,
                    "%r reports flexion %.3g deg, geometry says %.3g"
                    % (name, chain["flexion_deg"], flexion),
                    channel=name,
                    value=abs(chain["flexion_deg"] - flexion),
                    limit=1.0))

            if target is not None:
                reach = _dist(root, target)
                if reach > len_a + len_b + length_tol or \
                        reach < abs(len_a - len_b) - length_tol:
                    issues.append(_issue(
                        "ik_unreachable", nf,
                        "%r target %.4g from root, chain reach "
                        "[%.4g, %.4g]"
                        % (name, reach, abs(len_a - len_b),
                           len_a + len_b),
                        channel=name, value=reach,
                        limit=len_a + len_b))
                error = _dist(end, target)
                if error > max_error:
                    issues.append(_issue(
                        "ik_error", nf,
                        "%r end misses target by %.4g (limit %.4g)%s"
                        % (name, error, max_error,
                           "; solver claimed reached"
                           if chain["reached"] else ""),
                        channel=name, value=error, limit=max_error))
            if flag_limited and chain["limited"]:
                issues.append(_issue(
                    "ik_limited", nf,
                    "%r solve was clamped by joint limits/reach" % name,
                    channel=name))

            if check_pole_flip:
                axis_vec = tuple(e - r for e, r in zip(end, root))
                axis_len = math.sqrt(sum(v * v for v in axis_vec))
                if axis_len > 1e-9:
                    unit = tuple(v / axis_len for v in axis_vec)
                    rel = tuple(m - r for m, r in zip(mid, root))
                    along = sum(x * y for x, y in zip(rel, unit))
                    perp = tuple(x - along * y
                                 for x, y in zip(rel, unit))
                    perp_len = math.sqrt(sum(v * v for v in perp))
                    if perp_len > 1e-6:
                        pole = tuple(v / perp_len for v in perp)
                        prev_pole = prev_poles.get(name)
                        if prev_pole is not None and len(prev_pole) \
                                == len(pole) and sum(
                                    x * y for x, y
                                    in zip(pole, prev_pole)) < 0.0:
                            issues.append(_issue(
                                "pole_flip", nf,
                                "%r mid joint flipped across the "
                                "root->end line" % name, channel=name))
                        prev_poles[name] = pole
    return issues


def check_hand_prop_contact(frames, max_distance=0.05,
                            max_penetration=0.005,
                            max_explicit_penetration=0.03,
                            max_grip_slip=0.02, cuts=()):
    """Hand-prop contact distance and penetration proxy.

    With hand/prop points and radii, the prop is a sphere proxy:
    surface distance = centre distance - prop_radius -
    hand_radius must be <= ``max_distance`` while contact is
    expected (``holding``/``expected``), and sphere overlap
    (radii sum - centre distance) must stay <=
    ``max_penetration`` whether holding or not -- a hand passing
    through the prop is wrong even empty-handed.  Without radii,
    centre distance is compared to ``max_distance`` directly.
    An explicit fit result (``prop_penetration`` /
    ``prop_verdict`` from hand_system, palm units) is checked
    against ``max_explicit_penetration``; a "penetrating" verdict
    always flags, and "no_contact"/"loose" flag when contact was
    expected.  While holding across frames, the hand->prop offset
    must not wander more than ``max_grip_slip`` (prop slipping
    in the grip).  A hand legitimately away from the prop with
    no contact expected is not flagged for distance.
    """
    issues = []
    normalized = normalize_frames(frames)
    cuts = set(cuts)
    prev_offsets = {}
    for nf in normalized:
        if _is_cut(nf, cuts):
            prev_offsets.clear()
        for contact in nf["contacts"]:
            name = contact["name"]
            if contact["penetration"] is not None and \
                    contact["penetration"] > max_explicit_penetration:
                issues.append(_issue(
                    "prop_penetration", nf,
                    "%r fit penetration %.4g (palm units, limit %.4g)"
                    % (name, contact["penetration"],
                       max_explicit_penetration),
                    channel=name, value=contact["penetration"],
                    limit=max_explicit_penetration))
            verdict = contact["verdict"]
            if verdict == "penetrating":
                issues.append(_issue(
                    "prop_penetration", nf,
                    "%r prop fit verdict is 'penetrating'" % name,
                    channel=name))
            elif verdict in ("no_contact", "loose") \
                    and contact["expected"]:
                issues.append(_issue(
                    "hand_prop_distance", nf,
                    "%r expected contact but fit verdict is %r"
                    % (name, verdict), channel=name))
            hand, prop = contact["hand"], contact["prop"]
            if hand is None or prop is None or len(hand) != len(prop):
                prev_offsets.pop(name, None)
                continue
            centre = _dist(hand, prop)
            radii = contact["hand_radius"] + (contact["prop_radius"]
                                              or 0.0)
            if contact["prop_radius"] is not None:
                overlap = radii - centre
                if overlap > max_penetration:
                    issues.append(_issue(
                        "prop_penetration", nf,
                        "%r hand sphere overlaps prop by %.4g "
                        "(limit %.4g)" % (name, overlap, max_penetration),
                        channel=name, value=overlap,
                        limit=max_penetration))
                surface = centre - radii
            else:
                surface = centre
            if contact["expected"] and surface > max_distance:
                issues.append(_issue(
                    "hand_prop_distance", nf,
                    "%r hand is %.4g from prop surface while holding "
                    "(limit %.4g)" % (name, surface, max_distance),
                    channel=name, value=surface, limit=max_distance))
            offset = tuple(p - h for p, h in zip(prop, hand))
            if contact["holding"] and max_grip_slip is not None:
                prev_offset = prev_offsets.get(name)
                if prev_offset is not None \
                        and len(prev_offset) == len(offset):
                    slip = _dist(offset, prev_offset)
                    if slip > max_grip_slip:
                        issues.append(_issue(
                            "grip_slip", nf,
                            "%r prop slipped %.4g inside the grip in "
                            "one frame (limit %.4g)"
                            % (name, slip, max_grip_slip),
                            channel=name, value=slip,
                            limit=max_grip_slip))
                prev_offsets[name] = offset
            else:
                prev_offsets.pop(name, None)
    return issues


def check_camera_continuity(frames, max_step=0.5,
                            max_rotation_deg=15.0,
                            max_lens_step_mm=None,
                            max_focus_step=None, max_target_step=None,
                            cuts=()):
    """Camera discontinuities: location step, rotation step
    (quaternion angle, or euler delta), lens/focus/target steps,
    and the camera vanishing mid-shot.  Cut seams are exempt."""
    issues = []
    normalized = normalize_frames(frames)
    cuts = set(cuts)
    for prev, cur in zip(normalized, normalized[1:]):
        if _is_cut(cur, cuts):
            continue
        a, b = prev["camera"], cur["camera"]
        if a is None and b is None:
            continue
        if a is None or b is None:
            issues.append(_issue(
                "camera_dropout", cur,
                "camera %s mid-shot"
                % ("appears" if a is None else "vanishes"),
                channel="camera"))
            continue
        if max_step is not None and a["location"] is not None \
                and b["location"] is not None:
            step = _dist(a["location"], b["location"])
            if step > max_step:
                issues.append(_issue(
                    "camera_jump", cur,
                    "camera moved %.4g in one frame (limit %.4g)"
                    % (step, max_step),
                    channel="camera.location", value=step,
                    limit=max_step))
        if max_rotation_deg is not None:
            angle = None
            if a["quaternion"] is not None and b["quaternion"] is not None:
                angle = _quat_angle_deg(a["quaternion"], b["quaternion"])
            elif a["euler_deg"] is not None and b["euler_deg"] is not None:
                angle = math.sqrt(sum(
                    ((y - x + 180.0) % 360.0 - 180.0) ** 2
                    for x, y in zip(a["euler_deg"], b["euler_deg"])))
            if angle is not None and angle > max_rotation_deg:
                issues.append(_issue(
                    "camera_rotation_jump", cur,
                    "camera rotated %.3g deg in one frame (limit %.3g)"
                    % (angle, max_rotation_deg),
                    channel="camera.rotation", value=angle,
                    limit=max_rotation_deg))
        for key, limit, code in (
                ("lens_mm", max_lens_step_mm, "lens_jump"),
                ("focus_distance", max_focus_step, "focus_jump")):
            if limit is not None and a[key] is not None \
                    and b[key] is not None \
                    and abs(b[key] - a[key]) > limit:
                issues.append(_issue(
                    code, cur,
                    "camera %s stepped %.4g in one frame (limit %.4g)"
                    % (key, b[key] - a[key], limit),
                    channel="camera." + key,
                    value=abs(b[key] - a[key]), limit=limit))
        if max_target_step is not None and a["target"] is not None \
                and b["target"] is not None:
            step = _dist(a["target"], b["target"])
            if step > max_target_step:
                issues.append(_issue(
                    "camera_target_jump", cur,
                    "camera target moved %.4g in one frame (limit %.4g)"
                    % (step, max_target_step),
                    channel="camera.target", value=step,
                    limit=max_target_step))
    return issues


def check_exposure_continuity(frames, max_delta=0.10,
                              max_relative_delta=None,
                              max_light_energy_relative_delta=0.35,
                              cuts=()):
    """Exposure pops: per-frame delta of each exposure channel
    (frame exposure, lighting exposure and camera exposure are
    separate scales and are never mixed), optional relative
    delta, and light-energy relative steps.  Cut seams exempt --
    a new shot may legitimately relight."""
    issues = []
    normalized = normalize_frames(frames)
    cuts = set(cuts)
    for prev, cur in zip(normalized, normalized[1:]):
        if _is_cut(cur, cuts):
            continue
        for name in sorted(set(prev["exposures"])
                           & set(cur["exposures"])):
            a, b = prev["exposures"][name], cur["exposures"][name]
            delta = abs(b - a)
            if max_delta is not None and delta > max_delta:
                issues.append(_issue(
                    "exposure_pop", cur,
                    "%s stepped %.4g in one frame (limit %.4g)"
                    % (name, b - a, max_delta),
                    channel=name, value=delta, limit=max_delta))
            if max_relative_delta is not None:
                relative = delta / max(abs(a), 1e-9)
                if relative > max_relative_delta:
                    issues.append(_issue(
                        "exposure_pop", cur,
                        "%s stepped %.3g%% in one frame (limit %.3g%%)"
                        % (name, relative * 100.0,
                           max_relative_delta * 100.0),
                        channel=name, value=relative,
                        limit=max_relative_delta))
        if max_light_energy_relative_delta is not None:
            for name in sorted(set(prev["light_energies"])
                               & set(cur["light_energies"])):
                a = prev["light_energies"][name]
                b = cur["light_energies"][name]
                relative = abs(b - a) / max(abs(a), 1e-9)
                if relative > max_light_energy_relative_delta:
                    issues.append(_issue(
                        "light_energy_pop", cur,
                        "light %r energy stepped %.3g%% in one frame "
                        "(limit %.3g%%)"
                        % (name, relative * 100.0,
                           max_light_energy_relative_delta * 100.0),
                        channel="light." + name, value=relative,
                        limit=max_light_energy_relative_delta))
    return issues


def check_stop_motion_holds(frames, hold=None, tol=1e-6,
                            require_pose_change=False):
    """Stop-motion hold consistency.

    Grouping: by ``pose_index`` when frames carry one (the
    ShotSample timing contract -- holds may alternate 2,1,2,1
    at 15-into-24, so group *sizes* are not judged), else by
    fixed ``hold``-frame chunks from the first frame.  Every
    frame inside a hold must carry identical comparable state
    (positions, scalars, quats, feet, IK, contacts, camera,
    exposure) within ``tol`` -- smooth subframe motion leaking
    into a held pose is exactly what this catches.  Pose indices
    must advance monotonically by at most one: a jump drops an
    authored pose, a decrease replays one.  With
    ``require_pose_change``, consecutive holds that are identical
    flag as a frozen/duplicated pose (off by default: authored
    stillness is legitimate).
    """
    issues = []
    normalized = normalize_frames(frames)
    if not normalized:
        return issues
    has_pose_index = any(nf["pose_index"] is not None
                         for nf in normalized)
    if has_pose_index:
        for prev, cur in zip(normalized, normalized[1:]):
            a, b = prev["pose_index"], cur["pose_index"]
            if a is None or b is None:
                continue
            if b < a:
                issues.append(_issue(
                    "pose_index_reversed", cur,
                    "pose_index went %d -> %d" % (a, b),
                    value=float(b - a), limit=0.0))
            elif b > a + 1:
                issues.append(_issue(
                    "pose_dropped", cur,
                    "pose_index jumped %d -> %d: authored pose(s) "
                    "never shown" % (a, b),
                    value=float(b - a), limit=1.0))
        groups = []
        for nf in normalized:
            if groups and groups[-1][0]["pose_index"] == nf["pose_index"]:
                groups[-1].append(nf)
            else:
                groups.append([nf])
    elif hold is not None:
        if isinstance(hold, bool) or not isinstance(hold, int) \
                or hold < 1:
            raise ValueError("hold must be an int >= 1")
        groups = [normalized[i:i + hold]
                  for i in range(0, len(normalized), hold)]
    else:
        return issues

    flats = [_flatten_normalized(nf) for nf in normalized]
    flat_by_index = {nf["index"]: flat
                     for nf, flat in zip(normalized, flats)}
    group_flats = []
    for group in groups:
        reference = flat_by_index[group[0]["index"]]
        group_flats.append(reference)
        for nf in group[1:]:
            flat = flat_by_index[nf["index"]]
            worst_path, worst = None, 0.0
            for path in set(reference) | set(flat):
                a, b = reference.get(path), flat.get(path)
                if a is None or b is None:
                    worst_path, worst = path, math.inf
                    break
                if abs(b - a) > worst:
                    worst_path, worst = path, abs(b - a)
            if worst > tol:
                issues.append(_issue(
                    "hold_inconsistency", nf,
                    "held pose changed inside its hold: %s moved "
                    "%.4g (tol %.4g)" % (worst_path, worst, tol),
                    channel=worst_path, value=worst, limit=tol))
    if require_pose_change:
        for prev_group, group, prev_flat, flat in zip(
                groups, groups[1:], group_flats, group_flats[1:]):
            if set(prev_flat) == set(flat) and all(
                    abs(flat[p] - prev_flat[p]) <= tol for p in flat):
                issues.append(_issue(
                    "frozen_pose", group[0],
                    "consecutive holds are identical: duplicated or "
                    "frozen pose"))
    return issues


# ---------------------------------------------------------------- aggregate

def validate_frame_sequence(frames, config=None, **overrides):
    """Run every applicable check over a sampled frame sequence.

    ``frames`` is any iterable of frame dicts/dataclasses (see
    module docstring); ``config`` a :class:`ValidationConfig`,
    with keyword overrides applied on top.  Returns a
    :class:`ValidationReport`; ``report.ok``, ``report.issues``,
    ``report.summary()``, ``report.assert_ok()``.  An empty
    sequence is an issue, not a pass.
    """
    cfg = config or ValidationConfig()
    if overrides:
        cfg = replace(cfg, **overrides)
    frames = list(frames)
    if not frames:
        return ValidationReport(
            issues=(Issue("empty_sequence",
                          "no frames sampled: nothing was validated"),),
            frames=0, checks=())
    normalized = normalize_frames(frames)
    issues = []
    checks = []

    def run(name, applicable, fn):
        if applicable:
            checks.append(name)
            issues.extend(fn())

    run("finite", True, lambda: check_finite(frames))
    run("timing", cfg.check_timing,
        lambda: check_frame_timing(frames, cfg.expected_frame_step))
    run("frame_jumps", True, lambda: check_frame_jumps(
        frames, max_step=cfg.max_position_step,
        max_scalar_step=cfg.max_scalar_step,
        channel_limits=cfg.channel_limits,
        max_rotation_deg=cfg.max_rotation_deg,
        flag_channel_dropout=cfg.flag_channel_dropout,
        ignore=cfg.ignore_channels, cuts=cfg.cuts))
    run("velocity", cfg.max_acceleration is not None,
        lambda: check_velocity_discontinuities(
            frames, max_acceleration=cfg.max_acceleration,
            ignore=cfg.ignore_channels, cuts=cfg.cuts))
    run("foot_slide", any(nf["feet"] for nf in normalized),
        lambda: check_planted_foot_slide(
            frames, max_slide=cfg.max_foot_slide,
            max_drift=cfg.max_foot_drift,
            vertical_tol=cfg.foot_vertical_tol,
            min_load=cfg.min_foot_load, ground=cfg.ground,
            ground_axis=cfg.ground_axis, up_sign=cfg.up_sign,
            cuts=cfg.cuts))
    run("ground", True, lambda: check_ground_penetration(
        frames, ground=cfg.ground, axis=cfg.ground_axis,
        up_sign=cfg.up_sign, tol=cfg.ground_tol,
        ignore=cfg.ignore_channels, include_ik=cfg.include_ik_ground,
        max_planted_float=cfg.max_planted_float))
    run("ik", any(nf["ik"] for nf in normalized),
        lambda: check_ik_chains(
            frames, max_error=cfg.max_ik_error,
            length_tol=cfg.ik_length_tol, limits=cfg.ik_limits,
            segment_lengths=cfg.segment_lengths,
            flag_limited=cfg.flag_ik_limited,
            check_pole_flip=cfg.check_pole_flip, cuts=cfg.cuts))
    run("hand_prop", any(nf["contacts"] for nf in normalized),
        lambda: check_hand_prop_contact(
            frames, max_distance=cfg.max_hand_prop_distance,
            max_penetration=cfg.max_prop_penetration,
            max_explicit_penetration=cfg.max_explicit_penetration,
            max_grip_slip=cfg.max_grip_slip, cuts=cfg.cuts))
    run("camera", any(nf["camera"] is not None for nf in normalized),
        lambda: check_camera_continuity(
            frames, max_step=cfg.max_camera_step,
            max_rotation_deg=cfg.max_camera_rotation_deg,
            max_lens_step_mm=cfg.max_lens_step_mm,
            max_focus_step=cfg.max_focus_step,
            max_target_step=cfg.max_target_step, cuts=cfg.cuts))
    run("exposure",
        any(nf["exposures"] or nf["light_energies"]
            for nf in normalized),
        lambda: check_exposure_continuity(
            frames, max_delta=cfg.max_exposure_delta,
            max_relative_delta=cfg.max_exposure_relative_delta,
            max_light_energy_relative_delta=(
                cfg.max_light_energy_relative_delta),
            cuts=cfg.cuts))
    run("holds",
        cfg.hold_frames is not None
        or any(nf["pose_index"] is not None for nf in normalized),
        lambda: check_stop_motion_holds(
            frames, hold=cfg.hold_frames, tol=cfg.hold_tol,
            require_pose_change=cfg.require_pose_change))
    return ValidationReport(issues=tuple(issues), frames=len(frames),
                            checks=tuple(checks))


# ------------------------------------------------------- repeatability

def _flatten_any(value, path, out):
    """Deep-flatten plain data / dataclasses / objects with
    __dict__ into path -> scalar, for exact comparison."""
    if value is None or isinstance(value, (str, bool)):
        out[path] = value
    elif isinstance(value, (int, float)):
        out[path] = float(value)
    elif isinstance(value, dict):
        for key in sorted(value, key=str):
            _flatten_any(value[key], "%s.%s" % (path, key), out)
    elif isinstance(value, (tuple, list)):
        for i, item in enumerate(value):
            _flatten_any(item, "%s[%d]" % (path, i), out)
    elif is_dataclass(value):
        for name in value.__dataclass_fields__:
            _flatten_any(getattr(value, name), "%s.%s" % (path, name),
                         out)
    elif hasattr(value, "__dict__"):
        for name in sorted(vars(value)):
            if not name.startswith("_"):
                _flatten_any(vars(value)[name],
                             "%s.%s" % (path, name), out)
    else:
        out[path] = repr(value)


def _compare_flat(a, b, tol):
    """(worst_path, worst_diff) between two flattened frames;
    structural differences report inf."""
    worst_path, worst = None, 0.0
    for path in set(a) | set(b):
        va, vb = a.get(path, _MISSING), b.get(path, _MISSING)
        if va is _MISSING or vb is _MISSING:
            return path, math.inf
        if isinstance(va, float) and isinstance(vb, float):
            if math.isnan(va) and math.isnan(vb):
                continue
            diff = abs(va - vb)
        else:
            diff = 0.0 if va == vb else math.inf
        if diff > worst:
            worst_path, worst = path, diff
    return worst_path, worst


def frame_fingerprint(frame, precision=9):
    """Stable SHA-256 fingerprint of one frame's full state.

    Canonical (sorted paths, rounded floats, -0.0 normalised,
    no salted hash()), so the same sampled frame fingerprints
    identically across runs and machines -- the cheap way to
    prove a re-render/resume reproduced the same performance.
    """
    flat = {}
    _flatten_any(frame, "frame", flat)
    parts = []
    for path in sorted(flat):
        value = flat[path]
        if isinstance(value, float):
            value = round(value, precision) + 0.0
        parts.append("%s=%r" % (path, value))
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def compare_frame_sequences(a, b, tol=1e-9):
    """Issue list for two samplings of the same shot differing:
    length mismatch, or per-frame worst-path difference > tol."""
    a, b = list(a), list(b)
    issues = []
    if len(a) != len(b):
        issues.append(Issue(
            "sequence_length",
            "sequence lengths differ: %d vs %d" % (len(a), len(b)),
            value=float(abs(len(a) - len(b))), limit=0.0))
    for i, (fa, fb) in enumerate(zip(a, b)):
        flat_a, flat_b = {}, {}
        _flatten_any(fa, "frame", flat_a)
        _flatten_any(fb, "frame", flat_b)
        path, diff = _compare_flat(flat_a, flat_b, tol)
        if diff > tol:
            frame_number = _get(fa, "frame", "frame_number",
                                default=i)
            issues.append(Issue(
                "non_deterministic",
                "frame differs between samplings: %s diff %.4g "
                "(tol %.4g)" % (path, diff, tol),
                index=i, frame=int(frame_number), channel=path,
                value=diff, limit=tol))
    return issues


def check_repeatability(sample_fn, keys, tol=1e-9, repeats=2):
    """Deterministic-repeatability helper.

    Calls ``sample_fn(key)`` for every key in ``keys`` (frame
    numbers or times), then re-samples in reverse order (and
    alternates direction for further repeats), comparing each
    key's frame against its first sampling.  Reverse order is
    the point: a sampler with hidden advancing state -- the
    scrub-unsafe kind -- agrees with itself sampled forward
    twice but not backward.  Returns a ValidationReport.
    """
    if not callable(sample_fn):
        raise TypeError("sample_fn must be callable")
    if isinstance(repeats, bool) or not isinstance(repeats, int) \
            or repeats < 2:
        raise ValueError("repeats must be an int >= 2")
    keys = list(keys)
    if not keys:
        return ValidationReport(
            issues=(Issue("empty_sequence",
                          "no keys given: nothing was sampled"),),
            frames=0, checks=("repeatability",))
    first = {key: sample_fn(key) for key in keys}
    issues = []
    for repeat in range(1, repeats):
        order = list(reversed(keys)) if repeat % 2 else list(keys)
        for key in order:
            again = sample_fn(key)
            flat_a, flat_b = {}, {}
            _flatten_any(first[key], "frame", flat_a)
            _flatten_any(again, "frame", flat_b)
            path, diff = _compare_flat(flat_a, flat_b, tol)
            if diff > tol:
                issues.append(Issue(
                    "non_deterministic",
                    "sampling %r again (pass %d, %s order) differs: "
                    "%s diff %.4g (tol %.4g)"
                    % (key, repeat + 1,
                       "reverse" if repeat % 2 else "forward",
                       path, diff, tol),
                    index=keys.index(key),
                    frame=key if isinstance(key, int) else None,
                    channel=path, value=diff, limit=tol))
    return ValidationReport(issues=tuple(issues), frames=len(keys),
                            checks=("repeatability",))
