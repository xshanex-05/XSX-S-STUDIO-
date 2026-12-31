"""IK targets and hand grips -> contracts.

The pure solvers (``animation.ik``, ``animation.hand_system``) work
in body space (2D profile or 3D x/y-down/z-lateral).  This adapter
solves there, then converts the result once, through a
SpaceMapping, so Blender code only ever sees Blender-space chains
and finger rotations.

Prop events: a clip event named e.g. ``prop_grab`` (payload:
``prop``, ``prop_center`` in palm space, ``prop_radius``, ``side``)
is turned by :func:`grip_from_event` into a seated HandGripContract
plus the decision of whether the prop may be parented to the hand.
That decision is geometric (contact verdict), never assumed from
the event alone: an event that fires while the fingers penetrate
or miss the prop reports ``holding=False`` and the scene builder
can warn instead of parenting a floating prop.
"""
from __future__ import annotations

from animation.hand_system import (
    FINGER_NAMES, HandSystem, check_prop_fit, fit_grip_to_prop,
    grip_pose,
)
from animation.ik import (
    FootTarget, HandTarget, LimbSolution, solve_foot_ik,
    solve_hand_ik, two_bone_ik,
)

from .contracts import (
    FingerContract, HandGripContract, IKTargetContract, SpaceMapping,
    ThumbContract,
)

__all__ = [
    "ik_result_to_contract", "limb_solution_to_contract",
    "solve_hand_target", "solve_foot_target", "solve_two_bone",
    "hand_pose_to_contract", "grip_contract",
    "fit_grip_contract", "hand_system_contract",
    "grip_from_event", "prop_event_names", "PROP_EVENT_NAMES",
    "PROP_RELEASE_NAMES",
]

PROP_EVENT_NAMES = ("prop_grab", "prop_contact", "grab", "pickup")
PROP_RELEASE_NAMES = ("prop_release", "release", "drop")


def prop_event_names():
    return PROP_EVENT_NAMES


def _convert_point(point, mapping):
    if len(point) == 2:
        return mapping.point2d(point)
    return mapping.point3d(point)


def _convert_direction(direction, mapping):
    if len(direction) == 2:
        return mapping.direction2d(direction)
    return mapping.direction2d((direction[0], direction[1]),
                               lateral=direction[2])


def ik_result_to_contract(result, name, mapping=None, frame=None,
                          time=None, pitch_deg=0.0, yaw_deg=0.0,
                          roll_deg=0.0, weight=1.0):
    """IKResult (body space) -> IKTargetContract (Blender space)."""
    mapping = mapping or SpaceMapping()
    return IKTargetContract(
        name=name,
        root=_convert_point(result.root, mapping),
        mid=_convert_point(result.mid, mapping),
        end=_convert_point(result.end, mapping),
        target=_convert_point(result.target, mapping),
        pole_direction=_convert_direction(result.pole_direction,
                                          mapping),
        flexion_deg=result.flexion_deg,
        extension=result.extension,
        reached=result.reached, limited=result.limited,
        weight=weight, pitch_deg=pitch_deg, yaw_deg=yaw_deg,
        roll_deg=roll_deg, frame=frame, time=time)


def limb_solution_to_contract(solution, name, mapping=None,
                              frame=None, time=None):
    if not isinstance(solution, LimbSolution):
        raise TypeError("solution must be a LimbSolution")
    return ik_result_to_contract(
        solution.ik, name, mapping=mapping, frame=frame, time=time,
        pitch_deg=solution.pitch_deg, yaw_deg=solution.yaw_deg,
        roll_deg=solution.roll_deg, weight=solution.weight)


def solve_hand_target(shoulder, target, upper_arm, forearm,
                      name="hand_ik", mapping=None, pole=None,
                      fk=None, frame=None, time=None, **solve_kw):
    """Solve arm IK to a HandTarget (or a plain position tuple) and
    return the Blender-space contract.  Segment lengths are body
    units; positions body space."""
    if not isinstance(target, HandTarget):
        target = HandTarget(tuple(target))
    solution = solve_hand_ik(shoulder, target, upper_arm, forearm,
                             pole=pole, fk=fk, **solve_kw)
    return limb_solution_to_contract(solution, name, mapping=mapping,
                                     frame=frame, time=time)


def solve_foot_target(hip, target, thigh, shin, name="foot_ik",
                      mapping=None, pole=None, fk=None, frame=None,
                      time=None, **solve_kw):
    """Solve leg IK to a FootTarget (or a plain sole position)."""
    if not isinstance(target, FootTarget):
        target = FootTarget(tuple(target))
    solution = solve_foot_ik(hip, target, thigh, shin, pole=pole,
                             fk=fk, **solve_kw)
    return limb_solution_to_contract(solution, name, mapping=mapping,
                                     frame=frame, time=time)


def solve_two_bone(root, target, len_a, len_b, name="ik",
                   mapping=None, frame=None, time=None, **solve_kw):
    """Generic two-bone solve straight to a contract."""
    result = two_bone_ik(root, target, len_a, len_b, **solve_kw)
    return ik_result_to_contract(result, name, mapping=mapping,
                                 frame=frame, time=time)


# ------------------------------------------------------------ hands
def hand_pose_to_contract(pose, side="R", fit=None, frame=None,
                          time=None):
    """HandPoseState -> HandGripContract.  Pass the PropFit when
    the pose was seated on (or checked against) a prop."""
    fingers = tuple(
        FingerContract(name, finger.base_deg, finger.mid_deg,
                       finger.tip_deg, finger.spread_deg)
        for name, finger in zip(FINGER_NAMES, pose.fingers))
    thumb = ThumbContract(pose.thumb.base_deg, pose.thumb.tip_deg,
                          pose.thumb.oppose, pose.thumb.angle_deg)
    return HandGripContract(
        side=side, grip=pose.grip, contact=pose.contact,
        spread=pose.spread, cup=pose.cup, fingers=fingers,
        thumb=thumb, state=pose.name,
        prop_verdict=fit.verdict if fit is not None else "",
        prop_score=fit.score if fit is not None else None,
        prop_wrap_deg=fit.wrap_deg if fit is not None else None,
        prop_penetration=(fit.penetration if fit is not None
                          else None),
        prop_contact_count=(fit.contact_count if fit is not None
                            else None),
        frame=frame, time=time)


def grip_contract(grip, side="R", spread=0.42, prop_center=None,
                  prop_radius=None, frame=None, time=None):
    """Grip amount -> contract, optionally fit-checked against a
    prop in palm space (centre (u, v, depth), radius in palm
    lengths, as in hand_system)."""
    pose = grip_pose(grip, spread=spread)
    fit = None
    if prop_center is not None:
        if prop_radius is None:
            raise ValueError("prop_radius is required with "
                             "prop_center")
        fit = check_prop_fit(pose, tuple(prop_center), prop_radius)
    return hand_pose_to_contract(pose, side=side, fit=fit,
                                 frame=frame, time=time)


def fit_grip_contract(prop_center, prop_radius, side="R",
                      spread=0.16, frame=None, time=None):
    """Search the grip that seats on the prop; return its contract
    (``holding`` tells the caller whether parenting is safe)."""
    pose, fit = fit_grip_to_prop(tuple(prop_center), prop_radius,
                                 spread=spread)
    return hand_pose_to_contract(pose, side=side, fit=fit,
                                 frame=frame, time=time)


def hand_system_contract(system, side="R", frame=None, time=None):
    """Current pose of a stateful HandSystem as a contract.  The
    contact fit is re-checked only if the system is holding a
    contact pose; otherwise the contract carries state + grip."""
    if not isinstance(system, HandSystem):
        raise TypeError("system must be a HandSystem")
    pose = system.pose()
    contract = hand_pose_to_contract(pose, side=side, frame=frame,
                                     time=time)
    if system.state == "contact" and pose.contact > 0.0:
        # pose.contact came from a real fit; carry the verdict so
        # `holding` works without re-running the search
        contract = HandGripContract(
            side=contract.side, grip=contract.grip,
            contact=contract.contact, spread=contract.spread,
            cup=contract.cup, fingers=contract.fingers,
            thumb=contract.thumb, state=contract.state,
            prop_verdict="contact", prop_score=pose.contact,
            frame=frame, time=time)
    return contract


def grip_from_event(event, side="R", frame=None, time=None):
    """Clip event -> HandGripContract, or None if the event is not
    a prop-grab event.

    Payload keys (all optional except as noted): ``prop_center``
    (palm-space tuple) and ``prop_radius`` trigger a real fit
    search; ``grip`` alone closes to an amount with no prop claim;
    ``side`` overrides the argument.  A grab event with neither
    fits nothing and reports ``holding=False`` -- the event fired,
    but no geometry says the prop is held."""
    name = getattr(event, "name", None)
    if name in PROP_RELEASE_NAMES:
        payload = {}
        if hasattr(event, "payload_dict"):
            payload = event.payload_dict()
        elif isinstance(getattr(event, "payload", None), dict):
            payload = dict(event.payload)
        return grip_contract(
            0.0, side=payload.get("side", side),
            frame=frame if frame is not None
            else getattr(event, "frame", None),
            time=time if time is not None
            else getattr(event, "time", None))
    if name not in PROP_EVENT_NAMES:
        return None
    payload = {}
    if hasattr(event, "payload_dict"):
        payload = event.payload_dict()
    elif isinstance(getattr(event, "payload", None), dict):
        payload = dict(event.payload)
    side = payload.get("side", side)
    when = time if time is not None else getattr(event, "time", None)
    frame = frame if frame is not None else getattr(event, "frame",
                                                    None)
    center = payload.get("prop_center")
    radius = payload.get("prop_radius")
    if center is not None and radius is not None:
        return fit_grip_contract(tuple(center), float(radius),
                                 side=side, frame=frame, time=when)
    grip = float(payload.get("grip", 1.0))
    return grip_contract(grip, side=side, frame=frame, time=when)
