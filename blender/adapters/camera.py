"""Camera rig -> CameraContract.

``cinematography.camera_rig`` already speaks Blender space
(quaternion -Z forward, focal mm, f-stop), so this adapter is a
typed transcription plus the sampling helpers a scene builder
needs: trajectory, stop-motion held sampling, handheld, and shot
framing.  ``core.camera`` (the 2D sheet framing) is duck-typed,
not imported: it drags the 2D renderer behind it, and a zoom /
centre / headroom triple is all the contract needs from it.
"""
from __future__ import annotations

import math

from cinematography.camera_rig import (
    CameraMove, CameraState, apply_handheld, frame_subject,
    sample_move, sample_stop_motion, sample_trajectory,
)

from .contracts import CameraContract, finite

__all__ = [
    "camera_state_to_contract", "contract_to_camera_state",
    "sample_camera_move", "sample_camera_trajectory",
    "sample_camera_stop_motion", "camera_contract_at",
    "shot_camera_contract", "core_camera_contract",
]


def camera_state_to_contract(state, name="Cam", frame=None, time=None,
                             clip_start=0.05, clip_end=200.0):
    if not isinstance(state, CameraState):
        raise TypeError("state must be a CameraState")
    return CameraContract(
        name=name, location=state.position,
        rotation_quaternion=state.quaternion, target=state.target,
        lens_mm=state.focal_mm,
        sensor_width_mm=state.sensor_width_mm,
        sensor_height_mm=state.sensor_height_mm,
        aperture_fstop=state.aperture,
        focus_distance=state.focus_distance,
        clip_start=clip_start, clip_end=clip_end,
        frame=frame, time=time)


def contract_to_camera_state(contract):
    """Inverse transcription, for feeding a stored contract back
    into camera_rig moves."""
    return CameraState(
        position=contract.location,
        quaternion=contract.rotation_quaternion,
        target=contract.target, focal_mm=contract.lens_mm,
        aperture=contract.aperture_fstop,
        focus_distance=contract.focus_distance,
        sensor_width_mm=contract.sensor_width_mm,
        sensor_height_mm=contract.sensor_height_mm)


def _frame_at(t, fps, frame_start):
    return frame_start + int(math.floor(t * fps + 1e-9))


def sample_camera_move(state, move, t, name="Cam", fps=24.0,
                       frame_start=0):
    if not isinstance(move, CameraMove):
        raise TypeError("move must be a CameraMove")
    return camera_state_to_contract(
        sample_move(state, move, t), name=name,
        frame=_frame_at(t, fps, frame_start), time=t)


def sample_camera_trajectory(state, moves, t, name="Cam", fps=24.0,
                             frame_start=0, handheld=False, seed=0,
                             handheld_amplitude=1.0):
    """Sequential moves at ``t``; optional deterministic handheld
    layered on the sampled pose (never on the authored state)."""
    sampled = sample_trajectory(state, list(moves), t)
    if handheld:
        sampled = apply_handheld(sampled, t, seed=seed,
                                 amplitude=handheld_amplitude)
    return camera_state_to_contract(
        sampled, name=name, frame=_frame_at(t, fps, frame_start),
        time=t)


def sample_camera_stop_motion(state, moves, t, name="Cam", fps=24.0,
                              frame_start=0, pose_fps=12.0,
                              hold_frames=2, seed=0, jitter=1.0):
    """Held-pose camera: trajectory sampled on stop-motion holds
    plus per-hold rig imperfection, so the camera boils with the
    puppet instead of gliding over it."""
    sampled = sample_stop_motion(state, list(moves), t, fps=pose_fps,
                                 hold_frames=hold_frames, seed=seed,
                                 jitter=jitter)
    return camera_state_to_contract(
        sampled, name=name, frame=_frame_at(t, fps, frame_start),
        time=t)


def camera_contract_at(state, moves, t, stop_motion=False, **kw):
    """One entry point: smooth trajectory or held sampling."""
    if stop_motion:
        return sample_camera_stop_motion(state, moves, t, **kw)
    return sample_camera_trajectory(state, moves, t, **kw)


def shot_camera_contract(shot, subject_position=(0.0, 0.0, 0.0),
                         subject_height=1.7, azimuth_deg=0.0,
                         name="Cam", frame=None, time=None):
    """Shot-type framing (medium, close_up, ...) as a contract."""
    state = frame_subject(shot, subject_position=subject_position,
                          subject_height=subject_height,
                          azimuth_deg=azimuth_deg)
    return camera_state_to_contract(state, name=name, frame=frame,
                                    time=time)


def core_camera_contract(camera, subject_position=(0.0, 0.0, 0.0),
                         character_height=None, name="Cam",
                         frame=None, time=None, distance=6.0):
    """core.camera.Camera (duck-typed: zoom, cx_frac,
    headroom_frac, character_height) -> an approximate Blender
    camera looking at the subject.

    The 2D framing has no true 3D position; this places a 50 mm
    camera at ``distance / zoom`` on -Y, shifted so the subject
    centre lands at cx_frac, aimed at a height that honours the
    headroom fraction.  It is a framing translation for previews,
    documented as approximate -- authored 3D shots should use
    camera_rig states directly."""
    zoom = finite(getattr(camera, "zoom"), "zoom")
    if zoom <= 0:
        raise ValueError("camera zoom must be > 0")
    cx_frac = finite(getattr(camera, "cx_frac", 0.5), "cx_frac")
    headroom = finite(getattr(camera, "headroom_frac", 0.055),
                      "headroom_frac")
    height = finite(character_height
                    if character_height is not None
                    else getattr(camera, "character_height", 1.7),
                    "character_height")
    sx, sy, sz = (float(v) for v in subject_position)
    dist = distance / zoom
    # subject centre fraction -> lateral camera shift (opposite)
    shift_x = (0.5 - cx_frac) * height * 0.9
    target_z = sz + height * (0.5 - headroom)
    state = CameraState.look_at(
        (sx + shift_x, sy - dist, target_z), (sx, sy, target_z),
        focal_mm=50.0, aperture=2.8)
    return camera_state_to_contract(state, name=name, frame=frame,
                                    time=time)
