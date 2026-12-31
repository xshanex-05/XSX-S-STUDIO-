"""Pose dicts, clips, curves, character motion and stop-motion
timing -> transform contracts.

Channel naming convention (the contract between clip authors and
scene builders).  A pose is ``dict[str, float | tuple]`` as in
``animation.clip_engine``; channel names route as:

    <name>.location            vec3, Blender space      -> Transform
    <name>.location_2d         vec2, body space         -> Transform
    <name>.location_3d_body    (x, y_down, z_lateral)   -> Transform
    <name>.rotation_quat       (w, x, y, z)             -> Transform
    <name>_quat / <name>.quat  (w, x, y, z)             -> Transform
    <name>.rotation_euler_deg  vec3 degrees, XYZ        -> Transform
    <name>.scale               vec3 or scalar           -> Transform
    anything else, scalar      kept as a PoseFrame scalar
    anything else, tuple       kept as scalars <channel>[i]

``channel_map`` overrides routing per channel:
``{"arm_raise": ("Arm.R", "rotation_euler_deg")}`` where the second
element is one of location / location_2d / location_3d_body /
rotation_quat / rotation_euler_deg / scale / scalar.  Unknown
tuple channels are never dropped: dropping authored motion silently
is how a coat stops fluttering and nobody knows why.
"""
from __future__ import annotations

import math

from animation.clip_engine import validate_pose
from animation.curves import ease as _curve_ease

from .contracts import (
    EventContract, FrameTiming, PoseFrame, SpaceMapping, Transform,
    finite, quat_from_euler_deg,
)

__all__ = [
    "pose_to_transform_dict", "pose_to_frame",
    "transform_dict_to_pose",
    "sample_clip_frame", "clip_events",
    "easing_to_blender_interp", "curve_to_fcurve_points",
    "track_to_fcurve_points", "sample_curve",
    "motion_state_to_pose", "motion_state_to_frame",
    "frame_timing", "sample_stop_motion_frame",
    "imperfection_to_transform",
]

_ROUTES = ("location", "location_2d", "location_3d_body",
           "rotation_quat", "rotation_euler_deg", "scale", "scalar")

_SUFFIX_ROUTES = (
    (".location_3d_body", "location_3d_body"),
    (".location_2d", "location_2d"),
    (".rotation_euler_deg", "rotation_euler_deg"),
    (".rotation_quat", "rotation_quat"),
    (".location", "location"),
    (".scale", "scale"),
    (".quat", "rotation_quat"),
    ("_quat", "rotation_quat"),
)


def _route(channel, channel_map):
    if channel_map and channel in channel_map:
        name, route = channel_map[channel]
        if route not in _ROUTES:
            raise ValueError("channel_map route %r not in %s"
                             % (route, _ROUTES))
        return name, route
    for suffix, route in _SUFFIX_ROUTES:
        if channel.endswith(suffix) and len(channel) > len(suffix):
            return channel[:-len(suffix)], route
    return channel, "scalar"


def pose_to_transform_dict(pose, mapping=None, frame=None, time=None,
                           channel_map=None, base=None):
    """Pose dict -> ``{object_name: Transform}``.

    ``base`` is an optional ``{name: Transform}`` of rest placements
    merged under the pose, so a clip that only keys rotation does
    not teleport its object to the origin."""
    pose = validate_pose(pose)
    mapping = mapping or SpaceMapping()
    parts = {}
    if base:
        for name, transform in base.items():
            parts[name] = {"location": transform.location,
                           "rotation_quaternion":
                               transform.rotation_quaternion,
                           "scale": transform.scale}
    for channel in sorted(pose):
        value = pose[channel]
        name, route = _route(channel, channel_map)
        if route == "scalar":
            continue
        part = parts.setdefault(name, {})
        if route == "location":
            if not isinstance(value, tuple) or len(value) != 3:
                raise ValueError("channel %r needs a vec3" % channel)
            part["location"] = value
        elif route == "location_2d":
            if not isinstance(value, tuple) or len(value) != 2:
                raise ValueError("channel %r needs a vec2" % channel)
            part["location"] = mapping.point2d(value)
        elif route == "location_3d_body":
            if not isinstance(value, tuple) or len(value) != 3:
                raise ValueError("channel %r needs a body vec3"
                                 % channel)
            part["location"] = mapping.point3d(value)
        elif route == "rotation_quat":
            if not isinstance(value, tuple) or len(value) != 4:
                raise ValueError("channel %r needs a quaternion"
                                 % channel)
            part["rotation_quaternion"] = value
        elif route == "rotation_euler_deg":
            if not isinstance(value, tuple) or len(value) != 3:
                raise ValueError("channel %r needs euler degrees"
                                 % channel)
            part["rotation_quaternion"] = quat_from_euler_deg(value)
        elif route == "scale":
            part["scale"] = value
    return {name: Transform(name,
                            part.get("location", (0.0, 0.0, 0.0)),
                            part.get("rotation_quaternion",
                                     (1.0, 0.0, 0.0, 0.0)),
                            part.get("scale", (1.0, 1.0, 1.0)),
                            frame=frame, time=time)
            for name, part in sorted(parts.items())}


def _scalars_of(pose, channel_map):
    scalars = {}
    for channel in sorted(pose):
        value = pose[channel]
        _name, route = _route(channel, channel_map)
        if route != "scalar":
            continue
        if isinstance(value, tuple):
            for i, component in enumerate(value):
                scalars["%s[%d]" % (channel, i)] = component
        else:
            scalars[channel] = value
    return scalars


def pose_to_frame(pose, time, frame=None, mapping=None,
                  channel_map=None, base=None, events=(), label=""):
    """Pose dict -> PoseFrame (transforms + scalars + events)."""
    pose = validate_pose(pose)
    transforms = pose_to_transform_dict(
        pose, mapping=mapping, frame=frame, time=time,
        channel_map=channel_map, base=base)
    return PoseFrame(time=time, frame=frame,
                     transforms=tuple(transforms.values()),
                     scalars=_scalars_of(pose, channel_map),
                     events=tuple(events), label=label)


def transform_dict_to_pose(transforms):
    """Inverse of pose_to_transform_dict for the Blender-space
    routes (location / rotation_quat / scale), for round-tripping a
    scene placement back into a clip pose."""
    pose = {}
    items = transforms.values() if isinstance(transforms, dict) \
        else transforms
    for transform in items:
        pose[transform.name + ".location"] = transform.location
        pose[transform.name + ".rotation_quat"] = \
            transform.rotation_quaternion
        pose[transform.name + ".scale"] = transform.scale
    return pose


# ------------------------------------------------------------ clips
def clip_events(source, t0, t1, fps=None, frame_start=0):
    """Events crossed in [t0, t1) as EventContracts.

    ``source`` is a ClipEngine (events carry clip names) or a Clip
    (clip-local times).  Half-open, matching clip_engine, so chained
    frame queries never double-fire a prop grab."""
    out = []
    if hasattr(source, "events_between") and hasattr(source, "layers"):
        crossed = source.events_between(t0, t1)
        for global_t, clip_name, event in crossed:
            out.append((global_t, clip_name, event))
    else:
        for event in source.events_between(t0, t1):
            out.append((event.time, getattr(source, "name", ""), event))
    contracts = []
    for when, clip_name, event in out:
        frame = None
        if fps is not None:
            frame = frame_start + int(math.floor(when * fps + 1e-9))
        contracts.append(EventContract(
            event.name, when, frame=frame, clip=clip_name,
            payload=dict(getattr(event, "payload", {}) or {})))
    return tuple(contracts)


def sample_clip_frame(source, time, fps=24.0, frame_start=0,
                      previous_time=None, event_until=None,
                      mapping=None, channel_map=None, base=None,
                      label=""):
    """Sample a Clip or ClipEngine at ``time`` into a PoseFrame.

    The frame number is ``frame_start + floor(time * fps)`` (the
    frame the pose first appears on).  Events ride along from one
    half-open interval: ``[previous_time, time)`` when chaining
    continuous samples, or ``[time, event_until)`` when sampling a
    frame (an event on the frame's first instant belongs to that
    frame -- that is how a prop-grab reaches the hand adapter in
    the same sample that poses the arm)."""
    time = finite(time, "time")
    pose = source.sample(time)
    frame = frame_start + int(math.floor(time * fps + 1e-9))
    events = ()
    if event_until is not None and event_until > time:
        events = clip_events(source, time, event_until, fps=fps,
                             frame_start=frame_start)
    elif previous_time is not None and previous_time < time:
        events = clip_events(source, previous_time, time, fps=fps,
                             frame_start=frame_start)
    return pose_to_frame(pose, time, frame=frame, mapping=mapping,
                         channel_map=channel_map, base=base,
                         events=events,
                         label=label or getattr(source, "name", ""))


# ------------------------------------------------------------ curves
# Blender FCurve interpolation modes.  Easing families Blender has
# no native curve for still key as BEZIER: the baked key values are
# exact (sampled from curves.py), only the between-key shape is
# approximated -- and at stop-motion pose rates there is no
# between-key shape on screen anyway.
_INTERP = {
    "linear": "LINEAR",
    "stepped": "CONSTANT", "step": "CONSTANT", "hold": "CONSTANT",
    "constant": "CONSTANT",
    "sine": "SINE", "ease_in_sine": "SINE", "ease_out_sine": "SINE",
    "ease_in_out_sine": "SINE",
    "quad": "QUAD", "ease_in_quad": "QUAD", "ease_out_quad": "QUAD",
    "ease_in_out_quad": "QUAD",
    "cubic": "CUBIC", "ease_in_cubic": "CUBIC",
    "ease_out_cubic": "CUBIC", "ease_in_out_cubic": "CUBIC",
    "quart": "QUART", "ease_in_quart": "QUART",
    "ease_out_quart": "QUART", "ease_in_out_quart": "QUART",
    "expo": "EXPO", "ease_in_expo": "EXPO", "ease_out_expo": "EXPO",
    "ease_in_out_expo": "EXPO",
    "circ": "CIRC", "ease_in_circ": "CIRC", "ease_out_circ": "CIRC",
    "ease_in_out_circ": "CIRC",
    "back": "BACK", "ease_in_back": "BACK", "ease_out_back": "BACK",
    "ease_in_out_back": "BACK", "anticipate": "BACK",
    "settle": "BACK",
    "elastic": "ELASTIC", "ease_in_elastic": "ELASTIC",
    "ease_out_elastic": "ELASTIC", "ease_in_out_elastic": "ELASTIC",
    "bounce": "BOUNCE", "ease_out_bounce": "BOUNCE",
}


def easing_to_blender_interp(name):
    """curves.py easing name -> Blender FCurve interpolation mode.
    Smooth-family curves (smoothstep, hermite, bezier, spring) map
    to BEZIER, Blender's default smooth key."""
    key = str(name).strip().lower().replace("-", "_").replace(" ", "_")
    return _INTERP.get(key, "BEZIER")


def sample_curve(name, t, **params):
    """One named easing sample (curves.ease), for scene scripts
    that want the pure-python curve without importing animation."""
    return _curve_ease(name, t, **params)


def curve_to_fcurve_points(curve, fps=24.0, frame_start=0):
    """ScalarCurve -> ((frame, value, blender_interp), ...).

    The interp on each point is the mode for the segment STARTING
    at that key, matching both curves.Keyframe and Blender."""
    points = []
    for key in curve.keys:
        frame = frame_start + int(round(key.time * fps))
        points.append((frame, float(key.value),
                       easing_to_blender_interp(key.interp)))
    return tuple(points)


def track_to_fcurve_points(track, fps=24.0, frame_start=0,
                           component=None):
    """clip_engine Track -> FCurve points.  Scalar tracks directly;
    tuple tracks need ``component`` (which axis this FCurve is)."""
    points = []
    for key_time, value, interp, _tangent, _controls in track.keys:
        if isinstance(value, tuple):
            if component is None:
                raise ValueError("tuple track %r needs component="
                                 % track.channel)
            value = value[component]
        frame = frame_start + int(round(key_time * fps))
        points.append((frame, float(value),
                       easing_to_blender_interp(interp)))
    return tuple(points)


# ------------------------------------------------------------ character motion
def motion_state_to_pose(state):
    """MotionState -> pose dict in body space (location_2d routes).

    Joints, feet (with lateral offset as a scalar, since profile
    body space has no depth per joint), head, COM and the weight /
    balance scalars an animator checks.  Feed through
    pose_to_frame with a SpaceMapping for Blender transforms."""
    pose = {}
    for name, point in sorted(state.pose.joints.items()):
        pose[name + ".location_2d"] = tuple(point)
    pose["com.location_3d_body"] = tuple(state.com)
    pose["head.location_2d"] = tuple(state.head.position)
    for foot in (state.foot_near, state.foot_far):
        pose["foot_%s.location_2d" % foot.side] = tuple(foot.ankle)
        pose["foot_%s_lateral" % foot.side] = foot.z
        pose["foot_%s_pitch_deg" % foot.side] = foot.pitch_deg
        pose["foot_%s_load" % foot.side] = foot.load
    for arm in (state.arm_near, state.arm_far):
        pose["hand_%s.location_2d" % arm.side] = tuple(arm.wrist)
        pose["elbow_%s.location_2d" % arm.side] = tuple(arm.elbow)
        pose["elbow_%s_flex_deg" % arm.side] = arm.elbow_flex_deg
    pose.update({
        "phase": state.phase,
        "amplitude": state.amplitude,
        "weight_near": state.weight_near,
        "weight_far": state.weight_far,
        "balance_margin": state.balance_margin,
        "hip_roll": state.hip_roll,
        "shoulder_roll": state.shoulder_roll,
        "hip_yaw_deg": state.hip_yaw_deg,
        "shoulder_yaw_deg": state.shoulder_yaw_deg,
        "head_yaw": state.head.yaw,
        "head_pitch_deg": state.head.pitch_deg,
        "head_roll_deg": state.head.roll_deg,
        "blink": state.head.blink,
        "bob": state.pose.bob,
        "torso_lean": state.pose.torso_lean,
    })
    secondary = getattr(state.pose, "secondary", None) or {}
    for name, value in sorted(secondary.items()):
        pose["secondary_" + name] = float(value)
    return pose


def motion_state_to_frame(state, time, frame=None, mapping=None):
    """MotionState -> PoseFrame.  Foot transforms are re-placed at
    their lateral offset (near foot toward camera, far foot away)
    so the pair does not collapse onto one plane."""
    mapping = mapping or SpaceMapping()
    pose = motion_state_to_pose(state)
    pose_frame = pose_to_frame(pose, time, frame=frame,
                               mapping=mapping, label=state.label)
    transforms = pose_frame.transform_dict()
    for foot in (state.foot_near, state.foot_far):
        name = "foot_" + foot.side
        transforms[name] = Transform(
            name, mapping.point2d(foot.ankle, lateral=foot.z),
            quat_from_euler_deg((0.0, foot.pitch_deg, foot.roll_deg
                                 if hasattr(foot, "roll_deg") else 0.0)),
            frame=frame, time=time)
    return PoseFrame(time=time, frame=frame,
                     transforms=tuple(transforms.values()),
                     scalars=pose_frame.scalars,
                     events=pose_frame.events, label=state.label)


# ------------------------------------------------------------ stop motion
def frame_timing(output_frame, profile=12, output_fps=24):
    """FrameTiming for one output frame under a stop-motion
    profile (pose rate, name or StopMotionProfile)."""
    from animation.stop_motion import frame_schedule
    if isinstance(output_frame, bool) \
            or not isinstance(output_frame, int) or output_frame < 0:
        raise ValueError("output_frame must be an int >= 0")
    duration = (output_frame + 1) / float(output_fps)
    schedule = frame_schedule(duration, profile, output_fps)
    mapping = schedule[output_frame]
    first = output_frame
    while first > 0 and schedule[first - 1].pose_index == \
            mapping.pose_index:
        first -= 1
    if mapping.pose_time > 0:
        pose_fps = mapping.pose_index / mapping.pose_time
    elif hasattr(profile, "pose_fps"):
        pose_fps = profile.pose_fps
    elif isinstance(profile, (int, float)):
        from animation.stop_motion import profile_for_fps
        pose_fps = profile_for_fps(profile).pose_fps
    else:
        # profile name: match against the named 12/15/18 profiles
        from animation.stop_motion import FPS_PROFILES
        pose_fps = next(
            p.pose_fps for p in FPS_PROFILES.values()
            if str(profile).lower() in (p.name, str(int(p.pose_fps))))
    return FrameTiming(output_frame=output_frame,
                       output_fps=float(output_fps),
                       pose_index=mapping.pose_index,
                       pose_time=mapping.pose_time,
                       pose_fps=float(pose_fps),
                       first_frame_of_hold=first)


def imperfection_to_transform(imperfection, name="registration",
                              frame=None, time=None, mapping=None):
    """Stop-motion imperfection -> a registration Transform
    (dx/dy in body units, rotation about the camera axis, uniform
    scale).  Exposure stays a scalar on the caller: it belongs to
    the grade, not the rig."""
    mapping = mapping or SpaceMapping()
    location = (mapping.origin[0] + mapping.scale * imperfection.dx,
                mapping.origin[1],
                mapping.origin[2] - mapping.scale * imperfection.dy)
    # rotation in the picture plane is about Blender Y (camera axis
    # for a camera at -Y looking +Y); sign keeps +deg clockwise on
    # screen, as authored in y-down body space
    rotation = quat_from_euler_deg((0.0, imperfection.rotation_deg,
                                    0.0))
    return Transform(name, location, rotation,
                     scale=(imperfection.scale,) * 3,
                     frame=frame, time=time)


def sample_stop_motion_frame(sampler, output_frame, mapping=None,
                             channel_map=None, base=None):
    """StopMotionSampler + output frame -> (PoseFrame, FrameTiming,
    imperfection Transform | None, exposure float).

    Every output frame of a hold returns the identical pose; only
    ``timing.is_first_of_hold`` frames need keyframes in Blender."""
    pose, imperfection, pose_index = sampler.sample_frame(output_frame)
    timing = frame_timing(output_frame, sampler.profile,
                          sampler.output_fps)
    pose_frame = pose_to_frame(
        pose, timing.output_time, frame=output_frame,
        mapping=mapping, channel_map=channel_map, base=base,
        label="pose-%d" % pose_index)
    registration = None
    exposure = 1.0
    if imperfection is not None:
        registration = imperfection_to_transform(
            imperfection, frame=output_frame,
            time=timing.output_time, mapping=mapping)
        exposure = imperfection.exposure
    return pose_frame, timing, registration, exposure
