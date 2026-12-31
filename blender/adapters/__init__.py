"""Blender adapters: pure-python animation systems -> contracts.

Import-safe: importing this package never imports bpy, never
touches a scene, and never seeds global state.  It requires the
repo root on sys.path (the same requirement as ``animation.*``,
``physics.*`` etc.); inside Blender::

    import sys
    sys.path.insert(0, "/path/to/xsx-studio")
    from blender.adapters import ShotSampler, SpaceMapping
    from blender.adapters.apply import require_bpy, apply_pose_frame

Layout:
  contracts   frozen dataclass vocabulary + SpaceMapping
  pose        curves / clip_engine / character_motion / stop_motion
  ik_hand     two-bone IK targets + finger-level hand grips
  facial      shape keys + replacement parts
  physics     cloth bake sampling + hair bake sampling
  environment weather, VFX particles, depth layers, set props
  lighting    lighting preset timeline (pure data, no bpy)
  camera      cinematography camera rig + shot framing
  shot        ShotSampler: every system on one clock
  apply       duck-typed scene application; bpy imported lazily
"""
from .contracts import (  # noqa: F401
    CameraContract, EventContract, FacialReplacementContract,
    FingerContract, FrameTiming, HairFrameContract,
    HandGripContract, IKTargetContract, LayerContract,
    LightContract, LightingFrameContract, ParticleContract,
    ParticleFrameContract, PointFrameContract, PoseFrame,
    PropContract, SpaceMapping, ThumbContract, Transform,
    WeatherContract,
)
from .pose import (  # noqa: F401
    clip_events, curve_to_fcurve_points, easing_to_blender_interp,
    frame_timing, imperfection_to_transform, motion_state_to_frame,
    motion_state_to_pose, pose_to_frame, pose_to_transform_dict,
    sample_clip_frame, sample_curve, sample_stop_motion_frame,
    track_to_fcurve_points, transform_dict_to_pose,
)
from .ik_hand import (  # noqa: F401
    fit_grip_contract, grip_contract, grip_from_event,
    hand_pose_to_contract, hand_system_contract,
    ik_result_to_contract, limb_solution_to_contract,
    solve_foot_target, solve_hand_target, solve_two_bone,
)
from .facial import (  # noqa: F401
    channels_to_parts, channels_to_shape_keys, facial_contract_at,
    facial_state_to_contract,
)
from .physics import (  # noqa: F401
    bake_cloth, bake_hair, cloth_bake_frames, cloth_frame_at,
    hair_bake_frames, hair_frame_at, sample_cloth_bake,
    sample_hair_bake,
)
from .environment import (  # noqa: F401
    layer_contracts, particle_bake_frames,
    particle_frame_contract, particle_snapshot_to_contract,
    prop_to_contract, props_to_contracts, rgb255,
    sample_particle_bake, sample_weather_particles,
    weather_contract_at, weather_emitter_config,
    weather_emitter_preset,
)
from .lighting import (  # noqa: F401
    lighting_contract_at, lighting_timeline, preset_dict_to_contract,
)
from .camera import (  # noqa: F401
    camera_contract_at, camera_state_to_contract,
    contract_to_camera_state, core_camera_contract,
    sample_camera_move, sample_camera_stop_motion,
    sample_camera_trajectory, shot_camera_contract,
)
from .shot import ShotSample, ShotSampler  # noqa: F401
from . import apply  # noqa: F401

__all__ = [
    "SpaceMapping", "Transform", "EventContract", "PoseFrame",
    "IKTargetContract", "FingerContract", "ThumbContract",
    "HandGripContract", "FacialReplacementContract",
    "PointFrameContract", "HairFrameContract", "ParticleContract",
    "ParticleFrameContract", "WeatherContract", "PropContract",
    "LayerContract", "LightContract", "LightingFrameContract",
    "CameraContract", "FrameTiming",
    "pose_to_transform_dict", "pose_to_frame",
    "transform_dict_to_pose", "sample_clip_frame", "clip_events",
    "easing_to_blender_interp", "curve_to_fcurve_points",
    "track_to_fcurve_points", "sample_curve",
    "motion_state_to_pose", "motion_state_to_frame", "frame_timing",
    "sample_stop_motion_frame", "imperfection_to_transform",
    "ik_result_to_contract", "limb_solution_to_contract",
    "solve_hand_target", "solve_foot_target", "solve_two_bone",
    "hand_pose_to_contract", "grip_contract", "fit_grip_contract",
    "hand_system_contract", "grip_from_event",
    "facial_state_to_contract", "facial_contract_at",
    "channels_to_shape_keys", "channels_to_parts",
    "cloth_frame_at", "cloth_bake_frames", "sample_cloth_bake",
    "bake_cloth", "hair_frame_at", "hair_bake_frames",
    "sample_hair_bake", "bake_hair",
    "rgb255", "weather_contract_at", "weather_emitter_preset",
    "weather_emitter_config", "sample_weather_particles",
    "particle_snapshot_to_contract", "particle_frame_contract",
    "particle_bake_frames", "sample_particle_bake",
    "layer_contracts", "prop_to_contract", "props_to_contracts",
    "lighting_contract_at", "lighting_timeline",
    "preset_dict_to_contract",
    "camera_state_to_contract", "contract_to_camera_state",
    "sample_camera_move", "sample_camera_trajectory",
    "sample_camera_stop_motion", "camera_contract_at",
    "shot_camera_contract", "core_camera_contract",
    "ShotSample", "ShotSampler", "apply",
]
