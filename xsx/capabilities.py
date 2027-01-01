"""Honest capability coverage for XSX Studio.

Status meanings:
  Implemented  works in the core today, covered by tests.
  Partial      data model + validation exist and some execution
               path works, but a named piece is missing.
  Not          declared in the data model only, or not present;
               nothing here pretends otherwise.

This matrix is the contract reviewers should hold the code to.
Update it in the same change that changes a capability.
"""
from __future__ import annotations

IMPLEMENTED = "Implemented"
PARTIAL = "Partial"
NOT = "Not"

# subsystem -> (status, what works, limitation)
CAPABILITIES: dict[str, tuple[str, str, str]] = {
    "project_lifecycle": (
        IMPLEMENTED,
        "create/open/save/save-as/reopen, versioned .xsx.json manifest "
        "(file or project directory), deterministic serialization + "
        "content hash, asset relink with missing/ambiguous report",
        "single-file manifest; no incremental/binary project format"),
    "asset_management": (
        PARTIAL,
        "asset registry with relative paths, kinds, checksums, "
        "import (copy into project) and relink search",
        "no thumbnail/proxy generation, no dependency graph beyond "
        "direct references"),
    "scene_graph_3d": (
        IMPLEMENTED,
        "typed nodes, hierarchy with cycle-safe reparenting, local/"
        "world transforms (matrix composition)",
        "no geometry/mesh data model in core; meshes are assets a "
        "backend loads"),
    "scene_2d_vector": (
        IMPLEMENTED,
        "vector elements (rect/circle/ellipse/line/polygon/path/text/"
        "image), pivot/parent rigging, channel bindings, cel "
        "sequences, SVG + PNG frame rendering in the pure-Python "
        "backend",
        "path rendering is SVG-native; PNG path/text rendering is "
        "basic (Pillow), no gradients/blur/masks yet"),
    "character_rig": (
        PARTIAL,
        "rig specs (bones, limits, IK/FK chains+poles, foot/hand/"
        "finger/facial controls) and templates: humanoid, cartoon, "
        "quadruped, bird, mechanical, facial-morph, custom, BVH "
        "hierarchy import; two-bone IK solving in core",
        "no full-body IK, no constraint solver (aim/copy-rotation), "
        "BVH motion retargeting not implemented"),
    "deform": (
        PARTIAL,
        "deformer stack spec + validated skin weights (normalized, "
        "rig-checked)",
        "deformation evaluation runs in a backend (Blender "
        "modifiers); core does not deform geometry"),
    "animation_timeline": (
        IMPLEMENTED,
        "editable keyframes, clips, layers, additive/override, "
        "masks, retime/speed/remap, loop/pingpong, reverse, events, "
        "procedural nodes, scrub/sample, stop-motion pose rates",
        "no graph-editor UI in core (API only); no NLA-style strip "
        "blending beyond layers"),
    "animation_graph": (
        IMPLEMENTED,
        "deterministic state machine with parameter transitions, "
        "priority ordering and crossfades",
        "no blend trees (1D/2D parameter blending) yet"),
    "facial_hand": (
        PARTIAL,
        "facial expression/viseme channels and finger-level hand "
        "grip poses via existing animation.facial/hand_system",
        "no lip-sync from audio in core; hand prop-fit exists in "
        "hand_system but is not exposed as a timeline node"),
    "camera_director": (
        IMPLEMENTED,
        "camera spec + lens math, director shot lists with "
        "continuity validation (coverage/180/eyeline/match-on-"
        "action/scale) and camera sampling",
        "no camera path/curve authoring beyond shot start/end"),
    "materials_lighting": (
        PARTIAL,
        "physical material families + overrides + Principled "
        "parameter export, lighting rig spec",
        "no shader graph authoring; texture painting not in core"),
    "physics": (
        PARTIAL,
        "physics body/world spec with typed per-kind parameter "
        "schemas (cloth/soft/fluid/rigid), damping/gravity/time-scale, "
        "deterministic simulation bake manifest with hash "
        "invalidation + fresh/stale/partial/missing status; Blender "
        "add-on operators apply real cloth/collision/soft/rigid-body "
        "settings idempotently (headless-tested); core solver "
        "(xsx.solver) actually simulates rigid spheres, Verlet "
        "cloth grids and hair strands vs plane/sphere colliders "
        "and execute_bake runs a manifest entry to fresh with "
        "hash-verified frames on disk",
        "core collision shapes are spheres/planes/AABB boxes only, "
        "angular dynamics is axis-angle spin (no inertia tensor/"
        "torque), no mesh/convex or self-collision; fluid is "
        "SPH-lite preview grade; "
        "high-end simulation is still Blender's"),
    "vfx": (
        PARTIAL,
        "VFX declarations with typed per-kind parameter schemas "
        "(particles/smoke/fire/water/cloth/hair/destruction/glow/"
        "weather/magic), bake-manifest entries per effect; Blender "
        "operators create real hair + emitter particle systems with "
        "count/length/velocity/gravity/seed settings; core solver "
        "runs seeded deterministic particle emitters (rate, "
        "lifetime/velocity randomness, drag, wind, plane bounce, "
        "hard cap) plus cloth/hair, all bakeable via execute_bake",
        "fluid is SPH-lite and smoke is buoyant particles (preview "
        "grade, core solver); fire/water remain validated specs, "
        "no fluid-domain operator yet"),
    "audio": (
        PARTIAL,
        "audio timeline model: tracks (kind/gain/pan/mute/solo) of "
        "clips (start/source-in/duration/fades/gain/loop) with "
        "add/move/trim/split/duplicate/remove ops, solo/mute-aware "
        "audibility, legacy flat tracks as implicit clips; export "
        "muxes the timeline through ffmpeg (atrim/afade/volume/pan/"
        "adelay/amix, real-mux tested); Blender operator places "
        "trimmed/gained/panned sequencer sound strips; waveform "
        "analysis (xsx.audio_analysis): PCM WAV peaks per bucket/"
        "channel, peak+RMS dBFS, silence ranges, trim suggestion, "
        "limiter/normalize gain maths",
        "WAV/PCM only in core (other containers via ffmpeg); no "
        "recording; mix_wavs renders gain/pan/fade mixdown with "
        "limiter gain, no effects chain beyond that"),
    "render_export": (
        PARTIAL,
        "validated preview/render/export job plans, deterministic "
        "cache keys, resumable queue executing a frame-provider "
        "callback, ffmpeg command builder, ffprobe parser; 2D "
        "backend renders real SVG/PNG frames",
        "3D pixel rendering requires the Blender backend layer "
        "(separate builder); core alone does not render 3D"),
    "backends": (
        PARTIAL,
        "backend protocol + registry; pure-Python 2D/vector backend "
        "executes; Blender backend produces plans and validates "
        "3D projects",
        "Blender execution layer (scene build + render) lives "
        "outside core and is not in this package"),
    "extension_api": (
        PARTIAL,
        "in-process registry for backends, rig templates and "
        "exporters with duplicate/type validation",
        "no plugin packaging/discovery (entry points) yet"),
    "ui": (
        NOT,
        "nothing",
        "no editor UI in this package; the API is the interface a "
        "UI (Blender add-on or standalone) drives"),
}

# project type -> (status, note).  "Implemented" means a project of
# this type can be authored, saved, sampled and preview/export
# planned end-to-end through the public API today; pixel rendering
# still depends on the backend column above.
PROJECT_TYPE_COVERAGE: dict[str, tuple[str, str]] = {
    "2d_frame_by_frame": (PARTIAL, "cel sequences + timing; drawing "
                                   "tools are external"),
    "2d_vector": (IMPLEMENTED, "elements, bindings, SVG/PNG frames"),
    "2d_rigged": (IMPLEMENTED, "parent/pivot element hierarchy + "
                               "timeline channels"),
    "3d_stylized": (PARTIAL, "full project data; rendering via "
                             "Blender backend layer"),
    "3d_anime": (PARTIAL, "cel-style materials are overrides; toon "
                          "shader graph not in core"),
    "3d_realistic": (PARTIAL, "physical materials/lighting spec; "
                              "render quality is the backend's"),
    "3d_cartoon": (PARTIAL, "cartoon rig template + project data"),
    "creature": (PARTIAL, "quadruped/bird/custom rigs; sculpting "
                          "external"),
    "human": (PARTIAL, "humanoid rig + facial/hand; skin/hair "
                       "simulation not in core"),
    "fantasy": (PARTIAL, "art direction + VFX spec; effects "
                         "simulation in backend"),
    "sci_fi": (PARTIAL, "mechanical rigs, emissive-style overrides"),
    "mechanical": (PARTIAL, "mechanical rig template, hinge limits"),
    "vehicle": (PARTIAL, "custom/mechanical rig; wheel/steering "
                         "constraints not modelled"),
    "product": (PARTIAL, "scene/material/camera/turntable-style "
                         "shots; rendering via backend"),
    "motion_graphics": (IMPLEMENTED, "2D vector + procedural + "
                                     "timeline, real frame export"),
    "physics": (PARTIAL, "spec only in core; solver in backend"),
    "vfx": (PARTIAL, "spec only in core; simulation in backend"),
    "multi_character": (PARTIAL, "multiple characters/scenes; crowd "
                                 "system not present"),
    "scene": (PARTIAL, "scene graph + environment spec; set "
                       "building in backend/assets"),
    "stop_motion": (PARTIAL, "pose-rate timing + imperfection via "
                              "animation.stop_motion; capture "
                              "workflow not in core"),
    "mixed_media": (PARTIAL, "hybrid dimension + 2D canvas + 3D "
                             "scene in one project; compositing "
                             "not in core"),
}


def capability_report() -> dict[str, dict[str, str]]:
    return {name: {"status": status, "works": works, "limitation": limit}
            for name, (status, works, limit) in CAPABILITIES.items()}


def project_type_report() -> dict[str, dict[str, str]]:
    return {name: {"status": status, "note": note}
            for name, (status, note) in PROJECT_TYPE_COVERAGE.items()}
