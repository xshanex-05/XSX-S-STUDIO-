"""Multi-shot director system: shot lists with continuity law.

Pure Python, no bpy, no renderer imports.  A story's coverage is
data: an ordered list of Shots that must tile the film's duration
exactly and obey the continuity rules that keep cuts readable --

  * contiguous coverage: first shot starts at 0, last ends at the
    duration, every cut is butt-joined (no gaps, no overlaps)
  * minimum shot length (a shot too short to read is a mistake,
    not a style, unless the list explicitly lowers the floor)
  * the 180-degree rule: every camera stays on the established
    side of the axis of action; a shot that crosses must be
    flagged ``crosses_axis`` and re-establishes the new side
  * eyeline / screen side: a subject framed left looks right
    (into frame), framed right looks left, framed centre looks
    near lens; inserts are exempt (a prop has no eyeline)
  * match-on-action: at a cut on the same subject, the incoming
    action phase continues the outgoing phase within tolerance;
    a flagged insert between beats is exempt
  * shot-scale progression: adjacent shots of one subject change
    scale (same scale = jump cut) and never leap more than
    ``max_scale_jump`` steps (wide -> extreme close-up in one cut
    loses the viewer); inserts are exempt

Sampling is deterministic: ``ShotList.sample(t)`` returns the
active shot, local time, and the camera interpolated inside the
shot (smooth dolly cam_start -> cam_end, target and lens likewise,
smootherstep by default so moves ease in and out like
``production.kit.Shot``).  ``cut_list()`` and
``continuity_report()`` expose the same checks as plain dicts for
reports and review tooling.

Conventions match ``cinematography.camera_rig``: positions are
(x, y, z) metres, camera at -Y looking toward +Y is the default
setup, lens is focal length in mm.  The default axis of action is
the X axis through the origin, so a -Y camera has side sign -1.
``ShotSample.camera_state()`` bridges to camera_rig's CameraState
with a lazy import; nothing else here depends on it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Vec3 = tuple

# Shot scales, widest to closest.  Names match camera_rig
# SHOT_TYPES; ranks drive the progression rule.  Special framings
# share the rank of the coverage they read as on screen.
SHOT_SCALE_RANKS = {
    "extreme_wide": 0,
    "wide": 1,
    "top_down": 1,
    "full": 2,
    "two_shot": 2,
    "medium": 3,
    "over_shoulder": 3,
    "pov": 3,
    "medium_close_up": 4,
    "close_up": 5,
    "insert": 5,
    "extreme_close_up": 6,
}
SHOT_SCALES = tuple(sorted(SHOT_SCALE_RANKS,
                           key=lambda s: (SHOT_SCALE_RANKS[s], s)))
SCREEN_SIDES = ("left", "center", "right")
EASINGS = ("smooth", "linear")

__all__ = [
    "Vec3", "SHOT_SCALE_RANKS", "SHOT_SCALES", "SCREEN_SIDES",
    "EASINGS", "Shot", "ShotList", "ShotSample",
    "scale_rank", "camera_side_sign", "validate_shots",
    "continuity_report",
]


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return out


def _vec3(value, name):
    try:
        items = tuple(value)
    except TypeError:
        raise ValueError(f"{name} must be an (x, y, z) tuple, "
                         f"got {value!r}") from None
    if len(items) != 3:
        raise ValueError(f"{name} must have 3 components, "
                         f"got {value!r}")
    return tuple(_finite(c, f"{name}[{i}]")
                 for i, c in enumerate(items))


def _lerp(a, b, f):
    return a + (b - a) * f


def _vec_lerp(a, b, f):
    return tuple(_lerp(a[i], b[i], f) for i in range(3))


def _ease(name, f):
    f = max(0.0, min(1.0, f))
    if name == "linear":
        return f
    # smootherstep: zero velocity and acceleration at both ends
    return f * f * f * (f * (f * 6.0 - 15.0) + 10.0)


def scale_rank(scale):
    """Rank of a shot scale (0 = widest).  ValueError if unknown."""
    if scale not in SHOT_SCALE_RANKS:
        raise ValueError(f"unknown shot scale {scale!r}; "
                         f"known: {sorted(SHOT_SCALE_RANKS)}")
    return SHOT_SCALE_RANKS[scale]


# ------------------------------------------------------------------- shot
@dataclass(frozen=True)
class Shot:
    """One shot: a span of the timeline, one camera move, one beat.

    ``action_phase`` is (phase_in, phase_out), each 0..1 across the
    action this shot covers (a bare float means a held phase).
    ``eyeline_deg`` is where the subject looks on screen: positive
    looks screen-right, negative screen-left, 0 into the lens;
    +/-90 is full profile.  ``cam_end``/``target_end``/
    ``lens_end_mm`` default to the start values (static shot).
    """
    id: str
    start: float
    end: float
    subject: str
    purpose: str
    scale: str = "medium"
    cam_start: Vec3 = (0.0, -6.0, 1.6)
    cam_end: Vec3 | None = None
    target: Vec3 = (0.0, 0.0, 1.2)
    target_end: Vec3 | None = None
    lens_mm: float = 50.0
    lens_end_mm: float | None = None
    eyeline_deg: float = 0.0
    screen_side: str = "center"
    action_phase: tuple = (0.0, 0.0)
    crosses_axis: bool = False
    is_insert: bool = False
    easing: str = "smooth"

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("shot id must be a non-empty string")
        if not isinstance(self.subject, str) \
                or not self.subject.strip():
            raise ValueError(f"shot {self.id!r}: subject must be a "
                             f"non-empty string")
        if not isinstance(self.purpose, str) \
                or not self.purpose.strip():
            raise ValueError(f"shot {self.id!r}: purpose must be "
                             f"stated (why does this shot exist?)")
        start = _finite(self.start, f"shot {self.id!r} start")
        end = _finite(self.end, f"shot {self.id!r} end")
        if end <= start:
            raise ValueError(f"shot {self.id!r}: end ({end}) must "
                             f"be after start ({start})")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        scale_rank(self.scale)  # raises with the known list
        if self.screen_side not in SCREEN_SIDES:
            raise ValueError(f"shot {self.id!r}: screen_side "
                             f"{self.screen_side!r} not in "
                             f"{SCREEN_SIDES}")
        if self.easing not in EASINGS:
            raise ValueError(f"shot {self.id!r}: easing "
                             f"{self.easing!r} not in {EASINGS}")
        cam_start = _vec3(self.cam_start, f"shot {self.id!r} cam_start")
        cam_end = cam_start if self.cam_end is None else _vec3(
            self.cam_end, f"shot {self.id!r} cam_end")
        target = _vec3(self.target, f"shot {self.id!r} target")
        target_end = target if self.target_end is None else _vec3(
            self.target_end, f"shot {self.id!r} target_end")
        object.__setattr__(self, "cam_start", cam_start)
        object.__setattr__(self, "cam_end", cam_end)
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "target_end", target_end)
        lens = _finite(self.lens_mm, f"shot {self.id!r} lens_mm")
        lens_end = lens if self.lens_end_mm is None else _finite(
            self.lens_end_mm, f"shot {self.id!r} lens_end_mm")
        if lens <= 0 or lens_end <= 0:
            raise ValueError(f"shot {self.id!r}: lens_mm must be "
                             f"> 0, got {lens} -> {lens_end}")
        object.__setattr__(self, "lens_mm", lens)
        object.__setattr__(self, "lens_end_mm", lens_end)
        eyeline = _finite(self.eyeline_deg,
                          f"shot {self.id!r} eyeline_deg")
        if not -90.0 <= eyeline <= 90.0:
            raise ValueError(f"shot {self.id!r}: eyeline_deg must "
                             f"be in [-90, 90] (screen direction), "
                             f"got {eyeline}")
        object.__setattr__(self, "eyeline_deg", eyeline)
        phase = self.action_phase
        if isinstance(phase, (int, float)) \
                and not isinstance(phase, bool):
            phase = (phase, phase)
        try:
            phase = tuple(phase)
        except TypeError:
            raise ValueError(f"shot {self.id!r}: action_phase must "
                             f"be a float or (in, out) pair, got "
                             f"{self.action_phase!r}") from None
        if len(phase) != 2:
            raise ValueError(f"shot {self.id!r}: action_phase must "
                             f"be (phase_in, phase_out), got "
                             f"{self.action_phase!r}")
        phase_in = _finite(phase[0], f"shot {self.id!r} phase_in")
        phase_out = _finite(phase[1], f"shot {self.id!r} phase_out")
        for label, value in (("phase_in", phase_in),
                             ("phase_out", phase_out)):
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"shot {self.id!r}: {label} must "
                                 f"be in [0, 1], got {value}")
        if phase_out < phase_in:
            raise ValueError(f"shot {self.id!r}: action_phase runs "
                             f"backwards ({phase_in} -> {phase_out})")
        object.__setattr__(self, "action_phase",
                           (phase_in, phase_out))

    @property
    def duration(self):
        return self.end - self.start

    @property
    def phase_in(self):
        return self.action_phase[0]

    @property
    def phase_out(self):
        return self.action_phase[1]

    @property
    def is_static(self):
        return self.cam_start == self.cam_end \
            and self.target == self.target_end \
            and self.lens_mm == self.lens_end_mm

    def camera_at(self, local_time):
        """(position, target, lens_mm, eased_fraction) at a local
        time inside the shot; times outside clamp to the ends."""
        fraction = max(0.0, min(1.0, local_time / self.duration))
        eased = _ease(self.easing, fraction)
        return (_vec_lerp(self.cam_start, self.cam_end, eased),
                _vec_lerp(self.target, self.target_end, eased),
                _lerp(self.lens_mm, self.lens_end_mm, eased),
                eased)

    def phase_at(self, local_time):
        fraction = max(0.0, min(1.0, local_time / self.duration))
        return _lerp(self.phase_in, self.phase_out, fraction)


def camera_side_sign(position, axis_a=(-1.0, 0.0, 0.0),
                     axis_b=(1.0, 0.0, 0.0), eps=1e-9):
    """Which side of the axis of action a camera sits on.

    Ground-plane (x, y) cross product of axis direction with
    axis_a -> camera: +1, -1, or 0 for a neutral on-axis camera
    (a legitimate reset shot, e.g. head-on POV).
    """
    ax, ay = axis_b[0] - axis_a[0], axis_b[1] - axis_a[1]
    if ax * ax + ay * ay <= eps:
        raise ValueError("axis_a and axis_b must differ in the "
                         "ground plane")
    cross = ax * (position[1] - axis_a[1]) \
        - ay * (position[0] - axis_a[0])
    if cross > eps:
        return 1
    if cross < -eps:
        return -1
    return 0


# -------------------------------------------------------------- validation
def _check(shots, duration, *, min_shot_length, axis_a, axis_b,
           phase_tolerance, max_scale_jump, eyeline_min_deg,
           center_eyeline_max_deg, eps):
    """All continuity checks; returns (errors, report parts)."""
    errors = []
    gaps, overlaps = [], []
    axis_violations, crossings, neutral = [], [], []
    eyeline_violations, phase_jumps = [], []
    established_side = 0

    if duration <= 0:
        errors.append(f"duration must be > 0, got {duration}")
    if not shots:
        errors.append("shot list is empty: no coverage of "
                      f"{duration}s")
        return errors, locals()
    seen_ids = set()
    for shot in shots:
        if shot.id in seen_ids:
            errors.append(f"duplicate shot id {shot.id!r}")
        seen_ids.add(shot.id)
        if shot.duration < min_shot_length - eps:
            errors.append(
                f"shot {shot.id!r} is {shot.duration:.3f}s, below "
                f"the minimum shot length {min_shot_length}s")
        if shot.start < -eps or shot.end > duration + eps:
            errors.append(
                f"shot {shot.id!r} spans {shot.start}..{shot.end}, "
                f"outside the film duration 0..{duration}")

    if abs(shots[0].start) > eps:
        errors.append(f"coverage gap at the head: first shot "
                      f"{shots[0].id!r} starts at {shots[0].start}, "
                      f"not 0")
        gaps.append({"from": 0.0, "to": shots[0].start})
    if abs(shots[-1].end - duration) > eps:
        errors.append(f"coverage does not reach the end: last "
                      f"shot {shots[-1].id!r} ends at "
                      f"{shots[-1].end}, duration is {duration}")
        if shots[-1].end < duration:
            gaps.append({"from": shots[-1].end, "to": duration})
    for prev, nxt in zip(shots, shots[1:]):
        delta = nxt.start - prev.end
        if delta > eps:
            errors.append(f"coverage gap of {delta:.3f}s between "
                          f"shot {prev.id!r} (ends {prev.end}) and "
                          f"shot {nxt.id!r} (starts {nxt.start})")
            gaps.append({"from": prev.end, "to": nxt.start,
                         "after": prev.id, "before": nxt.id})
        elif delta < -eps:
            errors.append(f"shots {prev.id!r} and {nxt.id!r} "
                          f"overlap by {-delta:.3f}s "
                          f"({prev.id!r} ends {prev.end}, "
                          f"{nxt.id!r} starts {nxt.start})")
            overlaps.append({"from": nxt.start, "to": prev.end,
                             "shots": [prev.id, nxt.id]})

    # 180-degree rule, walking the established side shot by shot.
    for shot in shots:
        start_side = camera_side_sign(shot.cam_start, axis_a, axis_b)
        end_side = camera_side_sign(shot.cam_end, axis_a, axis_b)
        if start_side == 0 and end_side == 0:
            neutral.append(shot.id)
            continue
        if start_side != 0 and end_side != 0 \
                and start_side != end_side:
            if shot.crosses_axis:
                crossings.append(shot.id)
                established_side = end_side
            else:
                msg = (f"shot {shot.id!r} crosses the axis of "
                       f"action during the shot (side {start_side} "
                       f"-> {end_side}) but is not flagged "
                       f"crosses_axis (180-degree rule)")
                errors.append(msg)
                axis_violations.append(shot.id)
            continue
        side = end_side or start_side
        if established_side == 0:
            established_side = side
        elif side != established_side:
            if shot.crosses_axis:
                crossings.append(shot.id)
                established_side = side
            else:
                msg = (f"shot {shot.id!r} is on side {side} of "
                       f"the axis but the established side is "
                       f"{established_side} and the shot is not "
                       f"flagged crosses_axis (180-degree rule)")
                errors.append(msg)
                axis_violations.append(shot.id)

    # Eyeline must look into frame from its screen side.
    for shot in shots:
        if shot.is_insert:
            continue
        eye = shot.eyeline_deg
        bad = (shot.screen_side == "left"
               and eye < eyeline_min_deg) \
            or (shot.screen_side == "right"
                and eye > -eyeline_min_deg) \
            or (shot.screen_side == "center"
                and abs(eye) > center_eyeline_max_deg)
        if bad:
            want = {"left": f">= +{eyeline_min_deg} (look right, "
                            f"into frame)",
                    "right": f"<= -{eyeline_min_deg} (look left, "
                             f"into frame)",
                    "center": f"within +/-{center_eyeline_max_deg} "
                              f"of lens"}[shot.screen_side]
            msg = (f"shot {shot.id!r}: subject framed "
                   f"{shot.screen_side} but eyeline_deg is {eye}; "
                   f"expected {want}")
            errors.append(msg)
            eyeline_violations.append(shot.id)

    # Match-on-action and scale progression at each cut.
    for prev, nxt in zip(shots, shots[1:]):
        if prev.subject == nxt.subject \
                and not prev.is_insert and not nxt.is_insert:
            delta = nxt.phase_in - prev.phase_out
            if abs(delta) > phase_tolerance + eps:
                msg = (f"match-on-action break at cut "
                       f"{prev.id!r} -> {nxt.id!r}: action phase "
                       f"jumps {prev.phase_out} -> {nxt.phase_in} "
                       f"(delta {delta:+.3f}, tolerance "
                       f"{phase_tolerance}); flag an insert or "
                       f"re-time the cut")
                errors.append(msg)
                phase_jumps.append({"from": prev.id, "to": nxt.id,
                                    "delta": delta})
            if scale_rank(prev.scale) == scale_rank(nxt.scale):
                errors.append(
                    f"jump cut at {prev.id!r} -> {nxt.id!r}: same "
                    f"subject {prev.subject!r} at the same scale "
                    f"({prev.scale}); change scale or angle")
        if not prev.is_insert and not nxt.is_insert:
            jump = abs(scale_rank(nxt.scale)
                       - scale_rank(prev.scale))
            if jump > max_scale_jump:
                errors.append(
                    f"shot scale leap at cut {prev.id!r} "
                    f"({prev.scale}) -> {nxt.id!r} ({nxt.scale}): "
                    f"{jump} steps exceeds max_scale_jump "
                    f"{max_scale_jump}; add intermediate coverage "
                    f"or an insert")
    return errors, locals()


def validate_shots(shots, duration, **options):
    """Continuity errors for a shot sequence ([] means clean).

    Options mirror ShotList's: min_shot_length, axis_a, axis_b,
    phase_tolerance, max_scale_jump, eyeline_min_deg,
    center_eyeline_max_deg, eps.
    """
    opts = _options(options)
    errors, _ = _check(tuple(shots), _finite(duration, "duration"),
                       **opts)
    return errors


def _options(options):
    opts = dict(min_shot_length=0.75,
                axis_a=(-1.0, 0.0, 0.0), axis_b=(1.0, 0.0, 0.0),
                phase_tolerance=0.08, max_scale_jump=2,
                eyeline_min_deg=5.0, center_eyeline_max_deg=25.0,
                eps=1e-6)
    unknown = set(options) - set(opts)
    if unknown:
        raise ValueError(f"unknown director option(s) "
                         f"{sorted(unknown)}; known: {sorted(opts)}")
    opts.update(options)
    if opts["min_shot_length"] <= 0:
        raise ValueError("min_shot_length must be > 0")
    if opts["phase_tolerance"] < 0:
        raise ValueError("phase_tolerance must be >= 0")
    if opts["max_scale_jump"] < 1:
        raise ValueError("max_scale_jump must be >= 1")
    opts["axis_a"] = _vec3(opts["axis_a"], "axis_a")
    opts["axis_b"] = _vec3(opts["axis_b"], "axis_b")
    camera_side_sign(opts["axis_a"], opts["axis_a"], opts["axis_b"])
    return opts


def continuity_report(shots, duration, **options):
    """Plain-dict continuity report; never raises for bad coverage
    (problems land in ``errors``), so review tooling can show them."""
    shots = tuple(shots)
    duration = _finite(duration, "duration")
    opts = _options(options)
    errors, parts = _check(shots, duration, **opts)
    warnings = []
    for shot in shots:
        if shot.is_static and shot.duration > 8.0:
            warnings.append(f"shot {shot.id!r} is static for "
                            f"{shot.duration:.1f}s; consider a "
                            f"slow dolly")
    covered = sum(s.duration for s in shots)
    return {
        "ok": not errors,
        "duration": duration,
        "shot_count": len(shots),
        "coverage": {
            "start": shots[0].start if shots else None,
            "end": shots[-1].end if shots else None,
            "covered_seconds": covered,
            "gaps": parts.get("gaps", []),
            "overlaps": parts.get("overlaps", []),
        },
        "axis": {
            "established_side": parts.get("established_side", 0),
            "crossings": parts.get("crossings", []),
            "neutral_shots": parts.get("neutral", []),
            "violations": parts.get("axis_violations", []),
        },
        "eyeline_violations": parts.get("eyeline_violations", []),
        "phase_jumps": parts.get("phase_jumps", []),
        "scale_progression": [
            {"id": s.id, "scale": s.scale,
             "rank": scale_rank(s.scale)} for s in shots],
        "errors": errors,
        "warnings": warnings,
    }


# --------------------------------------------------------------- sampling
@dataclass(frozen=True)
class ShotSample:
    """The film at one instant: active shot + interpolated camera."""
    shot: Shot
    shot_index: int
    time: float
    local_time: float        # seconds into the shot
    fraction: float          # 0..1 through the shot (linear)
    eased_fraction: float    # after the shot's easing
    camera_position: Vec3
    target: Vec3
    lens_mm: float
    action_phase: float
    time_to_cut: float       # seconds until the next cut / end

    def camera_state(self):
        """Bridge to cinematography.camera_rig.CameraState."""
        from cinematography.camera_rig import CameraState
        return CameraState.look_at(self.camera_position, self.target,
                                   focal_mm=self.lens_mm)

    def as_dict(self):
        return {
            "shot_id": self.shot.id, "shot_index": self.shot_index,
            "time": self.time, "local_time": self.local_time,
            "fraction": self.fraction,
            "camera_position": self.camera_position,
            "target": self.target, "lens_mm": self.lens_mm,
            "action_phase": self.action_phase,
            "time_to_cut": self.time_to_cut,
        }


class ShotList:
    """An ordered, validated coverage plan for one film/sequence.

    Construction validates and raises ValueError listing every
    continuity problem found (pass ``strict=False`` to build a
    broken list anyway and inspect ``continuity_report()``).
    """

    def __init__(self, shots, duration, *, strict=True, **options):
        self.shots = tuple(shots)
        for shot in self.shots:
            if not isinstance(shot, Shot):
                raise ValueError(f"shots must be Shot objects, "
                                 f"got {shot!r}")
        self.duration = _finite(duration, "duration")
        self.options = _options(options)
        errors = validate_shots(self.shots, self.duration,
                                **self.options)
        if strict and errors:
            raise ValueError(
                f"invalid shot list ({len(errors)} problem(s)): "
                + "; ".join(errors))

    def __len__(self):
        return len(self.shots)

    def __iter__(self):
        return iter(self.shots)

    def validate(self):
        """Continuity errors ([] means clean); never raises."""
        return validate_shots(self.shots, self.duration,
                              **self.options)

    def continuity_report(self):
        return continuity_report(self.shots, self.duration,
                                 **self.options)

    def sample(self, t):
        """Active shot + camera at film time t.

        A time exactly on a cut belongs to the incoming shot;
        t == duration samples the last shot's final frame.
        """
        t = _finite(t, "t")
        if not self.shots:
            raise ValueError("cannot sample an empty shot list")
        if t < 0.0 or t > self.duration:
            raise ValueError(f"sample time {t} outside the film "
                             f"0..{self.duration}")
        index = len(self.shots) - 1
        for i, shot in enumerate(self.shots):
            if t < shot.end or i == len(self.shots) - 1:
                index = i
                break
        shot = self.shots[index]
        local = max(0.0, min(shot.duration, t - shot.start))
        position, target, lens, eased = shot.camera_at(local)
        return ShotSample(
            shot=shot, shot_index=index, time=t, local_time=local,
            fraction=local / shot.duration, eased_fraction=eased,
            camera_position=position, target=target, lens_mm=lens,
            action_phase=shot.phase_at(local),
            time_to_cut=shot.end - t)

    def cut_list(self):
        """One dict per cut, in order: where, from/to, and the
        continuity facts a reviewer checks at that cut."""
        axis_a = self.options["axis_a"]
        axis_b = self.options["axis_b"]
        cuts = []
        for i, (prev, nxt) in enumerate(
                zip(self.shots, self.shots[1:])):
            cuts.append({
                "index": i,
                "time": nxt.start,
                "from_shot": prev.id,
                "to_shot": nxt.id,
                "same_subject": prev.subject == nxt.subject,
                "phase_delta": nxt.phase_in - prev.phase_out,
                "scale_from": prev.scale,
                "scale_to": nxt.scale,
                "scale_steps": scale_rank(nxt.scale)
                - scale_rank(prev.scale),
                "axis_crossing": bool(nxt.crosses_axis),
                "insert": bool(prev.is_insert or nxt.is_insert),
                "side_from": camera_side_sign(prev.cam_end,
                                              axis_a, axis_b),
                "side_to": camera_side_sign(nxt.cam_start,
                                            axis_a, axis_b),
            })
        return cuts

    def timeline(self):
        """One summary dict per shot (for logs / review sheets)."""
        return [{
            "id": s.id, "start": s.start, "end": s.end,
            "duration": s.duration, "scale": s.scale,
            "subject": s.subject, "purpose": s.purpose,
            "lens_mm": s.lens_mm, "screen_side": s.screen_side,
            "eyeline_deg": s.eyeline_deg,
            "action_phase": s.action_phase,
            "crosses_axis": s.crosses_axis,
            "is_insert": s.is_insert,
        } for s in self.shots]
