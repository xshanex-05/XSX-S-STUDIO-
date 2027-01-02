"""XSX Studio platform core: a general-purpose animation coding
studio API.

    from xsx import Project, Scene, Character, Motion, Rig, Timeline
    from xsx import Camera, preview, render

Pure Python, no Blender import.  Backends (Blender for 3D, the
built-in pure-Python vector backend for 2D) execute the validated
job plans this package produces.  See docs/XSX-API.md.
"""
from __future__ import annotations

from .backends import Backend, BlenderBackend, Vector2DBackend
from .camera import Camera, Director, ShotSpec
from .capabilities import (CAPABILITIES, PROJECT_TYPE_COVERAGE,
                           capability_report, project_type_report)
from .deform import DeformerSpec, SkinWeights
from .errors import (ProjectFormatError, RenderError, ValidationError,
                     XsxError)
from .extensions import (get_backend, get_exporter, get_rig_template,
                         list_backends, list_exporters,
                         list_rig_templates, register_backend,
                         register_exporter, register_rig_template)
from .look import LightSpec, LightingRig, MaterialSpec, material_family_names
from .motion import (AnimationGraph, EventSpec, GraphPlayer, GraphState,
                     Key, Motion, Placement, ProceduralNode, Timeline,
                     TimelineLayer, Transition)
from .project import (FORMAT_VERSION, PROJECT_SCHEMA_VERSION,
                      SCHEMA_VERSION, Asset, Project, SimVfxConfig,
                      preview, render)
# Schema-v2 subsystem types held first-class on Project.
from .asset_library import (INTERCHANGE_ADAPTERS, SvgDocument,
                            detect_capabilities, read_svg,
                            require_capability, write_svg)
from .audio_workspace import AudioWorkspace
from .bitmap_editor import BitmapEditor
from .character_pipeline import CharacterTemplate
from .compositing import CompStack
from .node_graph import NodeGraph
from .sim_vfx import SimRequest
from .timeline_pro import TimelinePro
from .render import (ExportSpec, FrameRange, JobPlan, ProbeResult,
                     RenderQueue, RenderSpec, ffmpeg_command,
                     ffmpeg_mux_command, ffprobe_command, parse_ffprobe)
from .asset_library import AssetLibrary, AssetRecord
from .simulation import (bake_entry, bake_status, build_bake_manifest,
                         build_preview, cache_status,
                         diff_bake_manifests, load_bake_manifest,
                         rebake_entry, record_bake, run_preview,
                         simulation_capabilities,
                         validate_physics_parameters,
                         validate_simulation_settings,
                         validate_vfx_parameters, write_bake_manifest)
from .rig import (Bone, Character, FacialChannel, FingerSpec,
                  FootControl, HandControl, IKChain, JointLimit, Rig,
                  facial_pose, hand_pose_channels, humanoid_rig,
                  solve_chain_ik)
from .rig_templates import (bird_rig, build_template, cartoon_rig,
                            custom_rig, facial_morph_rig,
                            mechanical_rig, quadruped_rig, rig_from_bvh,
                            rig_from_dict)
from .samples import (SAMPLE_BUILDERS, build_sample_project,
                      sample_2d_motion_graphics, sample_3d_character,
                      sample_3d_mechanical_product,
                      sample_3d_quadruped_creature)
from .scene import Node, Scene, SceneGraph, Transform
from .specs import (ArtDirection, AudioClipSpec, AudioSpec,
                    AudioTrackSpec, BehaviourSpec, EnvironmentSpec,
                    PhysicsBodySpec, PhysicsSpec, VFXSpec)
from .audio_analysis import (Waveform, analyze_wav, limiter_gain_db,
                             mix_wavs, normalize_gain_db,
                             peaks_from_samples, read_wav_samples,
                             silence_ranges, trim_suggestion)
from .solver import (BoxCollider, ClothGrid, FluidParticles,
                     HairStrand, HairSystem, ParticleEmitter,
                     PlaneCollider, RigidBody, RigidWorld,
                     SmokeParticles, SphereCollider, execute_bake,
                     load_bake_file, run_bake, write_bake_file)
from .two_d import Canvas2D, CelSequence, Element2D

__version__ = "1.0.0"

__all__ = [
    # headline API
    "Project", "Scene", "Character", "Motion", "Rig", "Timeline",
    "Camera", "preview", "render",
    # schema v2: version + first-class subsystem types on Project
    "SCHEMA_VERSION", "PROJECT_SCHEMA_VERSION", "FORMAT_VERSION",
    "NodeGraph", "TimelinePro", "BitmapEditor", "AudioWorkspace",
    "CompStack", "CharacterTemplate", "SimVfxConfig", "SimRequest",
    "AssetRecord", "SvgDocument", "INTERCHANGE_ADAPTERS",
    "detect_capabilities", "require_capability", "read_svg",
    "write_svg",
    # errors
    "XsxError", "ValidationError", "ProjectFormatError", "RenderError",
    # project / assets / specs
    "Asset", "ArtDirection", "EnvironmentSpec", "AudioSpec",
    "AudioTrackSpec", "AudioClipSpec", "VFXSpec", "PhysicsSpec",
    "PhysicsBodySpec", "BehaviourSpec",
    # simulation validation + bake manifest
    "validate_vfx_parameters", "validate_physics_parameters",
    "build_bake_manifest", "diff_bake_manifests", "bake_status",
    "record_bake", "write_bake_manifest", "load_bake_manifest",
    # core solver (rigid/cloth/hair/particles) + bake execution
    "RigidBody", "RigidWorld", "PlaneCollider", "SphereCollider",
    "BoxCollider", "FluidParticles", "SmokeParticles",
    "ClothGrid", "HairStrand", "HairSystem", "ParticleEmitter",
    "run_bake", "write_bake_file", "load_bake_file", "execute_bake",
    # audio waveform analysis
    "Waveform", "analyze_wav", "peaks_from_samples", "silence_ranges",
    "trim_suggestion", "limiter_gain_db", "normalize_gain_db",
    "read_wav_samples", "mix_wavs",
    # scene
    "SceneGraph", "Node", "Transform",
    # rig / character / deform
    "Bone", "JointLimit", "IKChain", "FootControl", "HandControl",
    "FingerSpec", "FacialChannel", "humanoid_rig", "cartoon_rig",
    "quadruped_rig", "bird_rig", "mechanical_rig", "facial_morph_rig",
    "custom_rig", "rig_from_dict", "rig_from_bvh", "build_template",
    "solve_chain_ik", "facial_pose", "hand_pose_channels",
    "DeformerSpec", "SkinWeights",
    # motion
    "Key", "EventSpec", "Placement", "TimelineLayer", "ProceduralNode",
    "AnimationGraph", "GraphState", "Transition", "GraphPlayer",
    # camera / look
    "Director", "ShotSpec", "MaterialSpec", "LightSpec", "LightingRig",
    "material_family_names",
    # 2d
    "Canvas2D", "Element2D", "CelSequence",
    # render / backends / extensions
    "RenderSpec", "ExportSpec", "FrameRange", "JobPlan", "RenderQueue",
    "ProbeResult", "ffmpeg_command", "ffmpeg_mux_command",
    "ffprobe_command", "parse_ffprobe",
    "Backend", "BlenderBackend", "Vector2DBackend",
    "register_backend", "get_backend", "list_backends",
    "register_rig_template", "get_rig_template", "list_rig_templates",
    "register_exporter", "get_exporter", "list_exporters",
    # capabilities / samples
    "CAPABILITIES", "PROJECT_TYPE_COVERAGE", "capability_report",
    "project_type_report", "SAMPLE_BUILDERS", "build_sample_project",
    "sample_2d_motion_graphics", "sample_3d_character",
    "sample_3d_mechanical_product", "sample_3d_quadruped_creature",
    "__version__", "project_assets",
]

from . import project_assets  # external binary asset refs (sync)

# Built-in backends are available through the registry from import.
from .backends import register_builtin_backends as _register_builtins

_register_builtins()
