"""Project: the canonical XSX Studio document and its lifecycle.

Lifecycle: ``Project.create`` -> author through the public API ->
``save`` / ``save_as`` -> ``Project.open`` / ``reopen``.  A project
is a directory containing ``project.xsx.json`` (plus imported
assets), or a single ``*.xsx.json`` manifest file.  The manifest is
versioned, deterministically serialized, and carries a content hash
that is verified on open.

A project declares everything a production needs: idea, dimension
and type(s), art direction, cast (characters + rigs), environment,
scenes, motions, timeline, animation graph, behaviour, camera/
director shots, materials, lighting, audio, VFX, physics,
deformers, 2D canvas, render/export specs and backend choice.

SCHEMA V2 (canonical field/serialization map -- other modules and
front ends should use exactly these names):

===================  ============================  ==================
Project field        Type                          to_dict() key
===================  ============================  ==================
``schema_version``   ``int`` (always 2 in memory)  ``schema_version``
``node_graph``       ``xsx.node_graph.NodeGraph``  ``node_graph``
``timeline_pro``     ``xsx.timeline_pro.TimelinePro`` ``timeline_pro``
``bitmap``           ``xsx.bitmap_editor.BitmapEditor`` ``bitmap``
``audio_workspace``  ``xsx.audio_workspace.AudioWorkspace`` ``audio_workspace``
``comp_stack``       ``xsx.compositing.CompStack`` ``comp_stack``
``asset_library``    ``list[xsx.asset_library.AssetRecord]``
                                                   ``asset_library``
                                                   (``{"records": [...]}``)
``character_templates`` ``list[xsx.character_pipeline.CharacterTemplate]``
                                                   ``character_templates``
``sim_vfx``          ``SimVfxConfig`` (this module) ``sim_vfx``
``characters``       ``list[xsx.rig.Character]`` (rig data inline)
                                                   ``characters``
``render_spec`` / ``export_spec`` (unchanged)      same names
===================  ============================  ==================

Every subsystem field is always present (never ``None``) after
construction: omitted fields get safe defaults sized from the
project (fps/duration, canvas, render spec, audio sample rate).
Each subsystem serializes through its own ``to_dict``/``from_dict``
where it has one; bitmap pixels embed as base64 PNG inside
``bitmap`` so the manifest is self-contained.

Migration: schema v1 and unversioned project dicts/manifests open
with those defaults.  Legacy v1 stashes are migrated, not dropped:
``metadata["audio_workspace"]`` -> ``audio_workspace`` and
``metadata["compositing"]`` (or a top-level ``compositing`` key) ->
``comp_stack``.  Unknown top-level keys, unsupported versions and
invalid subsystem data raise a named error instead of being
silently dropped.  Saving always writes schema/manifest v2.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

from .asset_library import AssetRecord
from .audio_workspace import AudioWorkspace
from .bitmap_editor import BitmapEditor
from .camera import Camera, Director
from .character_pipeline import CharacterTemplate
from .compositing import CompStack
from .deform import DeformerSpec
from .errors import (ProjectFormatError, ValidationError, canonical_json,
                     choice, content_hash, finite, jsonable, require_name)
from .look import LightingRig, MaterialSpec
from .motion import AnimationGraph, Motion, Timeline
from .node_graph import NodeGraph
from .render import (ExportSpec, FrameRange, JobPlan, RenderSpec,
                     ffmpeg_command, ffmpeg_mux_command)
from .sim_vfx import BACKENDS as _SIM_BACKENDS
from .sim_vfx import QUALITIES as _SIM_QUALITIES
from .sim_vfx import SimRequest
from .simulation import bake_status, build_bake_manifest
from .rig import Character
from .scene import Scene
from .specs import (DIMENSIONS, PROJECT_TYPES, ArtDirection, AudioSpec,
                    BehaviourSpec, EnvironmentSpec, PhysicsSpec, VFXSpec)
from .timeline_pro import TimelinePro
from .two_d import Canvas2D

FORMAT = "xsx-project"
# Manifest envelope version and project schema version move together:
# v2 added the first-class subsystem fields documented above.
FORMAT_VERSION = 2
SCHEMA_VERSION = 2
PROJECT_SCHEMA_VERSION = SCHEMA_VERSION
SUPPORTED_FORMAT_VERSIONS = (1, 2)
SUPPORTED_SCHEMA_VERSIONS = (1, 2)
MANIFEST_NAME = "project.xsx.json"
ASSET_KINDS = ("mesh", "texture", "image", "audio", "video", "rig",
               "motion", "reference", "font", "other")


def _relative_path(value: Any, field_name: str) -> str:
    path = require_name(value, field_name).replace("\\", "/")
    if os.path.isabs(path) or (len(path) > 1 and path[1] == ":"):
        raise ValidationError(
            f"{field_name} must be a relative path, got {value!r}; "
            "import the asset into the project instead")
    return path


@dataclass
class Asset:
    id: str
    kind: str = "other"
    path: str = ""
    sha256: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "asset id")
        self.kind = choice(self.kind, "asset kind", ASSET_KINDS)
        self.path = _relative_path(self.path, "asset path")
        if self.sha256 is not None:
            digest = require_name(self.sha256, "sha256").lower()
            if len(digest) != 64 or any(c not in "0123456789abcdef"
                                        for c in digest):
                raise ValidationError("sha256 must be 64 hex characters")
            self.sha256 = digest

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "path": self.path,
                "sha256": self.sha256, "metadata": self.metadata}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Asset":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("asset entry must be an object with an id")
        return cls(id=data["id"], kind=data.get("kind", "other"),
                   path=data.get("path", ""), sha256=data.get("sha256"),
                   metadata=dict(data.get("metadata", {})))


@dataclass
class SimVfxConfig:
    """Project-level simulation/VFX configuration (``Project.sim_vfx``,
    serialized under ``"sim_vfx"``): which backend/quality bakes run
    at, the world settings fed into bake hashes, and the typed
    ``xsx.sim_vfx.SimRequest`` list.  ``xsx.sim_vfx`` has request
    serialization but no project-level config object, so this small
    adapter lives here rather than editing that module."""

    backend: str = "custom"
    quality: str = "final"
    world: dict[str, Any] = field(default_factory=dict)
    requests: list[SimRequest] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.backend = choice(self.backend, "sim_vfx backend",
                              _SIM_BACKENDS)
        self.quality = choice(self.quality, "sim_vfx quality",
                              _SIM_QUALITIES)
        if not isinstance(self.world, dict):
            raise ValidationError("sim_vfx world must be an object")
        self.world = jsonable(dict(self.world))
        self.requests = [
            request if isinstance(request, SimRequest)
            else SimRequest.from_dict(request)
            for request in self.requests]
        ids = [request.id for request in self.requests]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate sim_vfx request ids")

    def to_dict(self) -> dict[str, Any]:
        return {"backend": self.backend, "quality": self.quality,
                "world": self.world,
                "requests": [r.to_dict() for r in self.requests]}

    @classmethod
    def from_dict(cls, data: Any) -> "SimVfxConfig":
        if data is None:
            return cls()
        if isinstance(data, list):  # bare request list (tolerated)
            return cls(requests=data)
        if not isinstance(data, dict):
            raise ValidationError(
                f"sim_vfx must be an object, got {type(data).__name__}")
        unknown = set(data) - {"backend", "quality", "world", "requests"}
        if unknown:
            raise ValidationError(
                f"sim_vfx has unknown key(s) {sorted(unknown)}; "
                "known: backend, quality, world, requests")
        requests = data.get("requests", [])
        if not isinstance(requests, list):
            raise ValidationError("sim_vfx requests must be a list")
        return cls(backend=data.get("backend", "custom"),
                   quality=data.get("quality", "final"),
                   world=dict(data.get("world", {})),
                   requests=requests)


def _parse_field(field_name: str, factory, value: Any) -> Any:
    """Run one subsystem ``from_dict``; re-raise any failure as a
    ValidationError naming the project field, so corrupt data is
    understandable instead of a bare KeyError/TypeError deep in a
    subsystem, and never silently replaced with defaults."""
    try:
        return factory(value)
    except ValidationError as exc:
        raise ValidationError(
            f"invalid project field {field_name!r}: {exc}") from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValidationError(
            f"invalid project field {field_name!r}: "
            f"{type(exc).__name__}: {exc}") from exc


def _require_list(field_name: str, value: Any) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError(
            f"project field {field_name!r} must be a list, "
            f"got {type(value).__name__}")
    return value


def _require_dict(field_name: str, value: Any) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationError(
            f"project field {field_name!r} must be an object, "
            f"got {type(value).__name__}")
    return value


def _asset_library_from(value: Any) -> list[AssetRecord]:
    """``asset_library`` accepts ``{"records": [...]}`` (the
    serialized form, mirroring AssetLibrary.to_dict) or a bare list
    of AssetRecord dicts/objects."""
    if value is None:
        return []
    if isinstance(value, dict):
        unknown = set(value) - {"records", "format", "version",
                                "content_hash"}
        if unknown:
            raise ValidationError(
                f"asset_library has unknown key(s) {sorted(unknown)}")
        value = value.get("records", [])
    records = []
    for entry in _require_list("asset_library", value):
        records.append(entry if isinstance(entry, AssetRecord)
                       else AssetRecord.from_dict(entry))
    return records


def _audio_workspace_is_empty(workspace: AudioWorkspace) -> bool:
    return (not workspace.tracks and not workspace.master_automation
            and not workspace.sync_points
            and workspace.master_gain_db == 0.0)


def _comp_stack_is_empty(stack: CompStack) -> bool:
    return not stack.layers and stack.grade is None


@dataclass
class Project:
    name: str
    idea: str = ""
    dimension: str = "3d"
    project_types: tuple[str, ...] = ()
    fps: float = 24.0
    duration: float = 4.0
    art_direction: ArtDirection = field(default_factory=ArtDirection)
    environment: EnvironmentSpec = field(default_factory=EnvironmentSpec)
    assets: list[Asset] = field(default_factory=list)
    scenes: list[Scene] = field(default_factory=list)
    characters: list[Character] = field(default_factory=list)
    motions: list[Motion] = field(default_factory=list)
    timeline: Timeline = field(default_factory=Timeline)
    graph: AnimationGraph = field(default_factory=AnimationGraph)
    behaviours: list[BehaviourSpec] = field(default_factory=list)
    cameras: list[Camera] = field(default_factory=list)
    director: Director = field(default_factory=Director)
    materials: list[MaterialSpec] = field(default_factory=list)
    lighting: LightingRig = field(default_factory=LightingRig)
    audio: AudioSpec = field(default_factory=AudioSpec)
    vfx: list[VFXSpec] = field(default_factory=list)
    physics: PhysicsSpec = field(default_factory=PhysicsSpec)
    deformers: list[DeformerSpec] = field(default_factory=list)
    canvas: Optional[Canvas2D] = None
    render_spec: RenderSpec = field(default_factory=RenderSpec)
    export_spec: ExportSpec = field(default_factory=ExportSpec)
    backend: str = "blender"
    metadata: dict[str, Any] = field(default_factory=dict)
    # --- schema v2 first-class subsystems (see module docstring).
    # ``None`` means "use the safe default"; __post_init__ replaces
    # it, so these are never None on a constructed project.  Dict
    # values are coerced through each subsystem's from_dict.
    # compare=False: subsystem objects have identity equality, so
    # project equality/hash identity is via to_dict()/content_hash().
    schema_version: int = SCHEMA_VERSION
    node_graph: Optional[NodeGraph] = field(default=None, compare=False)
    timeline_pro: Optional[TimelinePro] = field(default=None,
                                                compare=False)
    bitmap: Optional[BitmapEditor] = field(default=None, compare=False)
    audio_workspace: Optional[AudioWorkspace] = field(default=None,
                                                      compare=False)
    comp_stack: Optional[CompStack] = field(default=None, compare=False)
    asset_library: list[AssetRecord] = field(default_factory=list)
    character_templates: list[CharacterTemplate] = field(
        default_factory=list)
    sim_vfx: Optional[SimVfxConfig] = field(default=None, compare=False)
    # Runtime-only: where this project was opened from / saved to.
    _path: Optional[Path] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "project name")
        self.dimension = choice(self.dimension, "dimension", DIMENSIONS)
        self.project_types = tuple(
            choice(t, "project type", PROJECT_TYPES)
            for t in self.project_types)
        self.fps = finite(self.fps, "fps")
        self.duration = finite(self.duration, "duration")
        if self.fps <= 0 or self.duration <= 0:
            raise ValidationError("project fps and duration must be > 0")
        self.backend = require_name(self.backend, "backend")
        if isinstance(self.schema_version, bool) \
                or not isinstance(self.schema_version, int) \
                or self.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            raise ProjectFormatError(
                f"unsupported project schema_version "
                f"{self.schema_version!r}; this studio reads "
                f"{SUPPORTED_SCHEMA_VERSIONS} and writes "
                f"{SCHEMA_VERSION}")
        # In-memory projects are always canonical v2; v1 input was
        # migrated by from_dict/open before reaching here.
        self.schema_version = SCHEMA_VERSION
        self._init_subsystems()
        self.validate()

    def _init_subsystems(self) -> None:
        """Fill/coerce the schema-v2 subsystem fields.  Defaults are
        sized from the project and deterministic (fixed bitmap
        cel/layer ids) so two identical projects serialize
        byte-identically."""
        if self.node_graph is None:
            self.node_graph = NodeGraph(name="node_graph")
        elif isinstance(self.node_graph, dict):
            self.node_graph = _parse_field(
                "node_graph", NodeGraph.from_dict, self.node_graph)
        elif not isinstance(self.node_graph, NodeGraph):
            raise ValidationError(
                "node_graph must be a NodeGraph or its dict form")
        if self.timeline_pro is None:
            self.timeline_pro = TimelinePro(
                name="timeline_pro", fps=self.fps,
                duration=self.duration)
        elif isinstance(self.timeline_pro, dict):
            self.timeline_pro = _parse_field(
                "timeline_pro", TimelinePro.from_dict, self.timeline_pro)
        elif not isinstance(self.timeline_pro, TimelinePro):
            raise ValidationError(
                "timeline_pro must be a TimelinePro or its dict form")
        if self.bitmap is None:
            if self.canvas is not None:
                width, height = self.canvas.width, self.canvas.height
            else:
                width, height = 640, 360
            bitmap = BitmapEditor(width, height, name="Bitmap",
                                  fps=self.fps)
            bitmap.cels[0].id = "cel-1"
            bitmap.cels[0].layers[0].id = "layer-1"
            self.bitmap = bitmap
        elif isinstance(self.bitmap, dict):
            self.bitmap = _parse_field(
                "bitmap", BitmapEditor.from_dict, self.bitmap)
        elif not isinstance(self.bitmap, BitmapEditor):
            raise ValidationError(
                "bitmap must be a BitmapEditor or its dict form")
        if self.audio_workspace is None:
            rate = self.audio.sample_rate
            self.audio_workspace = AudioWorkspace(
                sample_rate=rate, fps=self.fps,
                duration_samples=int(round(self.duration * rate)))
        elif isinstance(self.audio_workspace, dict):
            self.audio_workspace = _parse_field(
                "audio_workspace", AudioWorkspace.from_dict,
                self.audio_workspace)
        elif not isinstance(self.audio_workspace, AudioWorkspace):
            raise ValidationError(
                "audio_workspace must be an AudioWorkspace or its "
                "dict form")
        if self.comp_stack is None:
            self.comp_stack = CompStack(
                width=self.render_spec.width,
                height=self.render_spec.height)
        elif isinstance(self.comp_stack, dict):
            self.comp_stack = _parse_field(
                "comp_stack", CompStack.from_dict, self.comp_stack)
        elif not isinstance(self.comp_stack, CompStack):
            raise ValidationError(
                "comp_stack must be a CompStack or its dict form")
        self.asset_library = _parse_field(
            "asset_library", _asset_library_from, self.asset_library)
        templates = self.character_templates
        if isinstance(templates, dict):
            # {"templates": [...]} / {"items": [...]} section form.
            templates = templates.get("templates",
                                      templates.get("items", []))
        self.character_templates = [
            template if isinstance(template, CharacterTemplate)
            else _parse_field("character_templates",
                              CharacterTemplate.from_dict, template)
            for template in _require_list("character_templates",
                                          templates)]
        if self.sim_vfx is None:
            self.sim_vfx = SimVfxConfig()
        elif isinstance(self.sim_vfx, (dict, list)):
            self.sim_vfx = _parse_field(
                "sim_vfx", SimVfxConfig.from_dict, self.sim_vfx)
        elif not isinstance(self.sim_vfx, SimVfxConfig):
            raise ValidationError(
                "sim_vfx must be a SimVfxConfig or its dict form")

    # Aliases other code historically used for these subsystems.
    @property
    def compositing(self) -> CompStack:
        """Alias for ``comp_stack`` (the canonical field)."""
        return self.comp_stack

    @compositing.setter
    def compositing(self, value: CompStack) -> None:
        self.comp_stack = value

    @property
    def bitmap_editor(self) -> BitmapEditor:
        """Alias for ``bitmap`` (the canonical field)."""
        return self.bitmap

    @bitmap_editor.setter
    def bitmap_editor(self, value: BitmapEditor) -> None:
        self.bitmap = value

    # ------------------------------------------------------------ lookup
    @property
    def motions_by_name(self) -> dict[str, Motion]:
        return {motion.name: motion for motion in self.motions}

    def asset(self, asset_id: str) -> Asset:
        for asset in self.assets:
            if asset.id == asset_id:
                return asset
        raise ValidationError(f"unknown asset {asset_id!r}")

    def character(self, name: str) -> Character:
        for character in self.characters:
            if character.name == name:
                return character
        raise ValidationError(f"unknown character {name!r}")

    def scene(self, name: str) -> Scene:
        for scene in self.scenes:
            if scene.name == name:
                return scene
        raise ValidationError(f"unknown scene {name!r}")

    def camera(self, name: str) -> Camera:
        for camera in self.cameras:
            if camera.name == name:
                return camera
        raise ValidationError(f"unknown camera {name!r}")

    # ---------------------------------------------------------- validate
    def validate(self) -> None:
        """Cross-reference validation.  Raises ValidationError
        listing every problem found.

        Dict/list forms assigned directly to a subsystem field
        (``project.node_graph = graph.to_dict()``) are coerced to
        the canonical object first, so front ends can store either
        form and always read back the typed field."""
        self._init_subsystems()
        errors: list[str] = []

        def unique(items: list, label: str, key) -> set:
            seen: set = set()
            for item in items:
                value = key(item)
                if value in seen:
                    errors.append(f"duplicate {label} {value!r}")
                seen.add(value)
            return seen

        asset_ids = unique(self.assets, "asset id", lambda a: a.id)
        scene_names = unique(self.scenes, "scene", lambda s: s.name)
        character_names = unique(self.characters, "character",
                                 lambda c: c.name)
        motion_names = unique(self.motions, "motion", lambda m: m.name)
        camera_names = unique(self.cameras, "camera", lambda c: c.name)
        material_names = unique(self.materials, "material", lambda m: m.name)
        light_names = {light.name for light in self.lighting.lights}
        unique(self.vfx, "vfx id", lambda v: v.id)
        unique(self.deformers, "deformer id", lambda d: d.id)

        node_ids: set[str] = set()
        for scene in self.scenes:
            if scene.camera_id and scene.camera_id not in camera_names:
                errors.append(
                    f"scene {scene.name!r} camera {scene.camera_id!r} missing")
            for node in scene.graph:
                node_ids.add(node.id)
                for label, ref, known in (
                        ("asset", node.asset_id, asset_ids),
                        ("character", node.character_id, character_names),
                        ("material", node.material_id, material_names),
                        ("camera", node.camera_id, camera_names),
                        ("light", node.light_id, light_names)):
                    if ref and ref not in known:
                        errors.append(
                            f"node {node.id!r} {label} {ref!r} does not exist")
        for character in self.characters:
            if character.asset_id and character.asset_id not in asset_ids:
                errors.append(
                    f"character {character.name!r} asset "
                    f"{character.asset_id!r} missing")
            if character.node_id and character.node_id not in node_ids:
                errors.append(
                    f"character {character.name!r} node "
                    f"{character.node_id!r} missing")
        for layer in self.timeline.layers:
            for placement in layer.placements:
                if placement.motion not in motion_names:
                    errors.append(
                        f"placement {placement.id!r} motion "
                        f"{placement.motion!r} missing")
        for state in self.graph.states:
            if state.motion not in motion_names:
                errors.append(
                    f"graph state {state.name!r} motion {state.motion!r} "
                    "missing")
        for behaviour in self.behaviours:
            if behaviour.character_id not in character_names:
                errors.append(
                    f"behaviour character {behaviour.character_id!r} missing")
            if behaviour.graph_entry and self.graph.states and \
                    behaviour.graph_entry not in {
                        s.name for s in self.graph.states}:
                errors.append(
                    f"behaviour graph entry {behaviour.graph_entry!r} "
                    "is not a graph state")
        for shot in self.director.shots:
            if shot.camera_id and shot.camera_id not in camera_names:
                errors.append(
                    f"shot {shot.id!r} camera {shot.camera_id!r} missing")
            if shot.scene_id and shot.scene_id not in scene_names:
                errors.append(
                    f"shot {shot.id!r} scene {shot.scene_id!r} missing")
        for material in self.materials:
            for ref in (material.texture_asset_id, material.normal_asset_id):
                if ref and ref not in asset_ids:
                    errors.append(
                        f"material {material.name!r} asset {ref!r} missing")
        for track in self.audio.tracks:
            if track.asset_id and track.asset_id not in asset_ids:
                errors.append(f"audio track {track.id!r} asset "
                              f"{track.asset_id!r} missing")
            for clip in track.clips:
                if clip.asset_id and clip.asset_id not in asset_ids:
                    errors.append(f"audio clip {clip.id!r} asset "
                                  f"{clip.asset_id!r} missing")
        for asset_id in self.environment.asset_ids:
            if asset_id not in asset_ids:
                errors.append(f"environment asset {asset_id!r} missing")
        element_ids = {e.id for e in self.canvas.elements} if self.canvas \
            else set()
        if self.canvas:
            for element in self.canvas.elements:
                if element.asset_id and element.asset_id not in asset_ids:
                    errors.append(
                        f"2D element {element.id!r} asset "
                        f"{element.asset_id!r} missing")
            for cel in self.canvas.cels:
                for asset_id in cel.asset_ids:
                    if asset_id not in asset_ids:
                        errors.append(
                            f"cel sequence {cel.id!r} asset {asset_id!r} "
                            "missing")
        rig_names = {c.rig.name for c in self.characters}
        for deformer in self.deformers:
            if deformer.target_node_id and \
                    deformer.target_node_id not in node_ids:
                errors.append(
                    f"deformer {deformer.id!r} node "
                    f"{deformer.target_node_id!r} missing")
            if deformer.target_element_id and \
                    deformer.target_element_id not in element_ids:
                errors.append(
                    f"deformer {deformer.id!r} element "
                    f"{deformer.target_element_id!r} missing")
            if deformer.rig_name and deformer.rig_name not in rig_names:
                errors.append(
                    f"deformer {deformer.id!r} rig {deformer.rig_name!r} "
                    "is not a character rig in this project")
            if deformer.skin and deformer.rig_name in rig_names:
                rig = next(c.rig for c in self.characters
                           if c.rig.name == deformer.rig_name)
                try:
                    deformer.skin.validate_against_rig(rig)
                except ValidationError as exc:
                    errors.append(str(exc))
        for body in self.physics.bodies:
            if body.node_id not in node_ids:
                errors.append(f"physics body node {body.node_id!r} missing")
        for effect in self.vfx:
            if effect.emitter_node_id and \
                    effect.emitter_node_id not in node_ids:
                errors.append(
                    f"vfx {effect.id!r} emitter node "
                    f"{effect.emitter_node_id!r} missing")
        # --- schema v2 subsystems
        for field_name, value, kind in (
                ("node_graph", self.node_graph, NodeGraph),
                ("timeline_pro", self.timeline_pro, TimelinePro),
                ("bitmap", self.bitmap, BitmapEditor),
                ("audio_workspace", self.audio_workspace, AudioWorkspace),
                ("comp_stack", self.comp_stack, CompStack),
                ("sim_vfx", self.sim_vfx, SimVfxConfig)):
            if not isinstance(value, kind):
                errors.append(
                    f"{field_name} must be a {kind.__name__}, "
                    f"got {type(value).__name__}")
        if errors and any(not isinstance(getattr(self, name), kind)
                          for name, kind in (
                              ("node_graph", NodeGraph),
                              ("bitmap", BitmapEditor),
                              ("audio_workspace", AudioWorkspace),
                              ("comp_stack", CompStack),
                              ("sim_vfx", SimVfxConfig))):
            raise ValidationError(
                f"project {self.name!r} is invalid "
                f"({len(errors)} problem(s)): " + "; ".join(errors))
        unique(self.asset_library, "asset library id", lambda r: r.id)
        library_ids = {r.id for r in self.asset_library}
        for record in self.asset_library:
            for dependency in record.dependencies:
                if dependency == record.id:
                    errors.append(
                        f"asset library record {record.id!r} depends "
                        "on itself")
                elif dependency not in library_ids \
                        and dependency not in asset_ids:
                    errors.append(
                        f"asset library record {record.id!r} dependency "
                        f"{dependency!r} is not in the asset library "
                        "or project assets")
        unique(self.character_templates, "character template",
               lambda t: t.name)
        for issue in self.node_graph.validate():
            if issue.severity == "error":
                errors.append(f"node_graph: {issue.message}")
        try:
            self.bitmap.validate_state()
        except ValueError as exc:
            errors.append(f"bitmap: {exc}")
        # Re-run subsystem invariants that direct mutation could
        # have broken (duplicate ids etc.).
        try:
            AudioWorkspace.from_dict(self.audio_workspace.to_dict())
        except Exception as exc:  # noqa: BLE001 - reported, not hidden
            errors.append(f"audio_workspace: {exc}")
        try:
            CompStack.from_dict(self.comp_stack.to_dict())
        except Exception as exc:  # noqa: BLE001
            errors.append(f"comp_stack: {exc}")
        graph_node_ids = set(self.node_graph.nodes)
        for request in self.sim_vfx.requests:
            if request.node_id and request.node_id not in node_ids \
                    and request.node_id not in graph_node_ids:
                errors.append(
                    f"sim_vfx request {request.id!r} node "
                    f"{request.node_id!r} is not a scene node or "
                    "node_graph node")
        if self.dimension in ("2d", "hybrid") and self.canvas is None:
            errors.append(
                f"dimension {self.dimension!r} project needs a 2D canvas")
        if errors:
            raise ValidationError(
                f"project {self.name!r} is invalid "
                f"({len(errors)} problem(s)): " + "; ".join(errors))

    # ------------------------------------------------------- serialization
    def _canonical_metadata_and_subsystems(self):
        """(metadata, audio_workspace, comp_stack) for serialization.

        A legacy v1 metadata stash (``metadata["audio_workspace"]`` /
        ``metadata["compositing"]``, as templates used to write) is
        migrated into the first-class field when that field is still
        the empty default, and removed from serialized metadata so
        the two can never diverge.  If both carry real data that is
        a conflict and raises instead of silently dropping either.
        """
        metadata = dict(self.metadata)
        audio_workspace = self.audio_workspace
        comp_stack = self.comp_stack
        if "audio_workspace" in metadata:
            legacy = metadata.pop("audio_workspace")
            if not _audio_workspace_is_empty(audio_workspace):
                raise ValidationError(
                    "both metadata['audio_workspace'] (legacy) and "
                    "Project.audio_workspace carry data; keep only "
                    "the first-class field")
            if isinstance(legacy, dict) \
                    and legacy.get("placeholder_sources"):
                metadata["audio_workspace_placeholder_sources"] = True
            audio_workspace = _parse_field(
                "audio_workspace", AudioWorkspace.from_dict, legacy)
        if "compositing" in metadata:
            legacy = metadata.pop("compositing")
            if not _comp_stack_is_empty(comp_stack):
                raise ValidationError(
                    "both metadata['compositing'] (legacy) and "
                    "Project.comp_stack carry data; keep only the "
                    "first-class field")
            comp_stack = _parse_field(
                "comp_stack", CompStack.from_dict, legacy)
        return metadata, audio_workspace, comp_stack

    def to_dict(self) -> dict[str, Any]:
        self._init_subsystems()  # coerce dict-form assignments
        metadata, audio_workspace, comp_stack = \
            self._canonical_metadata_and_subsystems()
        return jsonable({
            "schema_version": SCHEMA_VERSION,
            "name": self.name, "idea": self.idea,
            "dimension": self.dimension,
            "project_types": list(self.project_types),
            "fps": self.fps, "duration": self.duration,
            "art_direction": self.art_direction.to_dict(),
            "environment": self.environment.to_dict(),
            "assets": [a.to_dict() for a in self.assets],
            "scenes": [s.to_dict() for s in self.scenes],
            "characters": [c.to_dict() for c in self.characters],
            "motions": [m.to_dict() for m in self.motions],
            "timeline": self.timeline.to_dict(),
            "graph": self.graph.to_dict(),
            "behaviours": [b.to_dict() for b in self.behaviours],
            "cameras": [c.to_dict() for c in self.cameras],
            "director": self.director.to_dict(),
            "materials": [m.to_dict() for m in self.materials],
            "lighting": self.lighting.to_dict(),
            "audio": self.audio.to_dict(),
            "vfx": [v.to_dict() for v in self.vfx],
            "physics": self.physics.to_dict(),
            "deformers": [d.to_dict() for d in self.deformers],
            "canvas": self.canvas.to_dict() if self.canvas else None,
            "render_spec": self.render_spec.to_dict(),
            "export_spec": self.export_spec.to_dict(),
            "backend": self.backend, "metadata": metadata,
            # schema v2 first-class subsystems
            "node_graph": self.node_graph.to_dict(),
            "timeline_pro": self.timeline_pro.to_dict(),
            "bitmap": self.bitmap.to_dict(),
            "audio_workspace": audio_workspace.to_dict(),
            "comp_stack": comp_stack.to_dict(),
            "asset_library": {
                "records": [r.to_dict() for r in self.asset_library]},
            "character_templates": [
                t.to_dict() for t in self.character_templates],
            "sim_vfx": self.sim_vfx.to_dict()})

    # Keys a project dict may carry.  Anything else is rejected
    # loudly (never silently dropped); "compositing" is the legacy
    # v1 alias for comp_stack and "version" the legacy spelling of
    # schema_version.
    _KNOWN_KEYS = frozenset({
        "schema_version", "version", "name", "idea", "dimension",
        "project_types", "fps", "duration", "art_direction",
        "environment", "assets", "scenes", "characters", "motions",
        "timeline", "graph", "behaviours", "cameras", "director",
        "materials", "lighting", "audio", "vfx", "physics",
        "deformers", "canvas", "render_spec", "export_spec",
        "backend", "metadata", "node_graph", "timeline_pro",
        "bitmap", "audio_workspace", "comp_stack", "compositing",
        "asset_library", "character_templates", "sim_vfx"})

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        """Build a project from its dict form, migrating v1 /
        unversioned data (missing subsystem fields get safe
        defaults; legacy metadata stashes move into the first-class
        fields).  Unsupported versions, unknown keys and invalid
        field data raise named errors -- nothing is silently
        dropped or replaced with defaults."""
        if not isinstance(data, dict) or "name" not in data:
            raise ProjectFormatError(
                "project data must be an object with a name")
        unknown = set(data) - cls._KNOWN_KEYS
        if unknown:
            raise ProjectFormatError(
                f"project data has unknown key(s) {sorted(unknown)}; "
                "refusing to silently drop them (known keys: "
                f"{sorted(cls._KNOWN_KEYS)})")
        version = data.get("schema_version", data.get("version"))
        if version is not None and (
                isinstance(version, bool)
                or not isinstance(version, int)
                or version not in SUPPORTED_SCHEMA_VERSIONS):
            raise ProjectFormatError(
                f"unsupported project schema_version {version!r}; "
                f"this studio reads {SUPPORTED_SCHEMA_VERSIONS} "
                f"(unversioned data is treated as v1) and writes "
                f"{SCHEMA_VERSION}")
        metadata = dict(_require_dict("metadata", data.get("metadata")))
        # Legacy migration: metadata stashes -> first-class fields.
        audio_workspace = data.get("audio_workspace")
        if "audio_workspace" in metadata:
            legacy = metadata.pop("audio_workspace")
            if audio_workspace is not None:
                raise ValidationError(
                    "project carries both 'audio_workspace' and "
                    "legacy metadata['audio_workspace']; keep only "
                    "the first-class field")
            if isinstance(legacy, dict) \
                    and legacy.get("placeholder_sources"):
                metadata["audio_workspace_placeholder_sources"] = True
            audio_workspace = legacy
        comp_stack = data.get("comp_stack", data.get("compositing"))
        if "compositing" in metadata:
            legacy = metadata.pop("compositing")
            if comp_stack is not None:
                raise ValidationError(
                    "project carries both 'comp_stack' and legacy "
                    "metadata['compositing']; keep only the "
                    "first-class field")
            comp_stack = legacy
        if "comp_stack" in data and "compositing" in data:
            raise ValidationError(
                "project carries both 'comp_stack' and legacy "
                "'compositing'; keep only 'comp_stack'")

        def parse(field_name, factory, value):
            return _parse_field(field_name, factory, value)

        def parse_list(field_name, factory, value):
            return [parse(field_name, factory, entry)
                    for entry in _require_list(field_name, value)]

        project_types = data.get("project_types", ())
        if isinstance(project_types, str) \
                or not isinstance(project_types, (list, tuple)):
            raise ValidationError(
                "project field 'project_types' must be a list")
        return cls(
            name=data["name"], idea=data.get("idea", ""),
            dimension=data.get("dimension", "3d"),
            project_types=tuple(project_types),
            fps=data.get("fps", 24.0), duration=data.get("duration", 4.0),
            art_direction=parse("art_direction", ArtDirection.from_dict,
                                _require_dict("art_direction",
                                              data.get("art_direction"))),
            environment=parse("environment", EnvironmentSpec.from_dict,
                              _require_dict("environment",
                                            data.get("environment"))),
            assets=parse_list("assets", Asset.from_dict,
                              data.get("assets")),
            scenes=parse_list("scenes", Scene.from_dict,
                              data.get("scenes")),
            characters=parse_list("characters", Character.from_dict,
                                  data.get("characters")),
            motions=parse_list("motions", Motion.from_dict,
                               data.get("motions")),
            timeline=parse("timeline", Timeline.from_dict,
                           _require_dict("timeline",
                                         data.get("timeline"))),
            graph=parse("graph", AnimationGraph.from_dict,
                        _require_dict("graph", data.get("graph"))),
            behaviours=parse_list("behaviours", BehaviourSpec.from_dict,
                                  data.get("behaviours")),
            cameras=parse_list("cameras", Camera.from_dict,
                               data.get("cameras")),
            director=parse("director", Director.from_dict,
                           _require_dict("director",
                                         data.get("director"))),
            materials=parse_list("materials", MaterialSpec.from_dict,
                                 data.get("materials")),
            lighting=parse("lighting", LightingRig.from_dict,
                           _require_dict("lighting",
                                         data.get("lighting"))),
            audio=parse("audio", AudioSpec.from_dict,
                        _require_dict("audio", data.get("audio"))),
            vfx=parse_list("vfx", VFXSpec.from_dict, data.get("vfx")),
            physics=parse("physics", PhysicsSpec.from_dict,
                          _require_dict("physics", data.get("physics"))),
            deformers=parse_list("deformers", DeformerSpec.from_dict,
                                 data.get("deformers")),
            canvas=(parse("canvas", Canvas2D.from_dict, data["canvas"])
                    if data.get("canvas") else None),
            render_spec=parse("render_spec", RenderSpec.from_dict,
                              _require_dict("render_spec",
                                            data.get("render_spec"))),
            export_spec=parse("export_spec", ExportSpec.from_dict,
                              _require_dict("export_spec",
                                            data.get("export_spec"))),
            backend=data.get("backend", "blender"),
            metadata=metadata,
            schema_version=SCHEMA_VERSION,
            node_graph=(parse("node_graph", NodeGraph.from_dict,
                              data["node_graph"])
                        if data.get("node_graph") is not None else None),
            timeline_pro=(parse("timeline_pro", TimelinePro.from_dict,
                                data["timeline_pro"])
                          if data.get("timeline_pro") is not None
                          else None),
            bitmap=(parse("bitmap", BitmapEditor.from_dict,
                          data["bitmap"])
                    if data.get("bitmap") is not None else None),
            audio_workspace=(parse("audio_workspace",
                                   AudioWorkspace.from_dict,
                                   audio_workspace)
                             if audio_workspace is not None else None),
            comp_stack=(parse("comp_stack", CompStack.from_dict,
                              comp_stack)
                        if comp_stack is not None else None),
            asset_library=parse("asset_library", _asset_library_from,
                                data.get("asset_library")),
            character_templates=parse_list(
                "character_templates", CharacterTemplate.from_dict,
                data.get("character_templates")),
            sim_vfx=(parse("sim_vfx", SimVfxConfig.from_dict,
                           data["sim_vfx"])
                     if data.get("sim_vfx") is not None else None))

    def content_hash(self) -> str:
        return content_hash(self.to_dict())

    def manifest(self) -> dict[str, Any]:
        data = self.to_dict()
        return {"format": FORMAT, "version": FORMAT_VERSION,
                "content_hash": content_hash(data), "project": data}

    # ------------------------------------------------------------ lifecycle
    @classmethod
    def create(cls, name: str, **kwargs: Any) -> "Project":
        """Create a new in-memory project (not yet saved)."""
        return cls(name=name, **kwargs)

    @property
    def path(self) -> Optional[Path]:
        return self._path

    @property
    def root(self) -> Optional[Path]:
        if self._path is None:
            return None
        return self._path if self._path.is_dir() else self._path.parent

    def _manifest_path(self, target: Path) -> Path:
        if target.suffix == ".json" or target.name.endswith(".xsx.json"):
            return target
        return target / MANIFEST_NAME

    def save(self, path: Optional[Union[str, Path]] = None) -> Path:
        """Save to ``path`` (directory or .xsx.json file), or back
        to where the project was opened from.  Returns the manifest
        path.  Writes atomically."""
        self.validate()
        if path is None:
            if self._path is None:
                raise ValidationError(
                    "project has no path yet; pass one to save(path) "
                    "or save_as(path)")
            target = self._path
        else:
            target = Path(path)
        manifest_path = self._manifest_path(target)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.manifest(), sort_keys=True, indent=2,
                          ensure_ascii=False, allow_nan=False) + "\n"
        tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, manifest_path)
        self._path = target
        return manifest_path

    def save_as(self, path: Union[str, Path]) -> Path:
        """Save to a new location and continue working there.
        Imported asset files are copied when saving a project
        directory to a new directory.

        Only assets contained in the old root are copied, and only
        to a destination contained in the new root.  An asset whose
        path escapes the root -- the ``../`` paths relink_assets
        deliberately produces for files living outside the project
        -- is left pointing where it points and is NOT copied:
        save_as must never write outside the new project root (nor
        read-copy an outside file into an outside destination)."""
        target = Path(path)
        old_root = self.root
        manifest_path = self.save(target)
        new_root = self.root
        if old_root and new_root and old_root != new_root:
            old_resolved = old_root.resolve()
            new_resolved = new_root.resolve()
            for asset in self.assets:
                source = (old_resolved / asset.path).resolve()
                destination = (new_resolved / asset.path).resolve()
                if old_resolved not in source.parents \
                        or new_resolved not in destination.parents:
                    continue  # external (relinked) asset: do not copy
                if source.is_file() and not destination.exists():
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, destination)
        return manifest_path

    @classmethod
    def open(cls, path: Union[str, Path]) -> "Project":
        """Open a project directory or .xsx.json manifest.

        Schema v2, v1 and unversioned manifests all open (v1 /
        unversioned migrate to v2 defaults in memory; the next
        ``save`` writes v2).  A bare project dict (no manifest
        envelope) is also accepted as unversioned v1 data.  A
        recorded content hash, when present, is always verified."""
        target = Path(path)
        manifest_path = target / MANIFEST_NAME if target.is_dir() else target
        if not manifest_path.exists():
            raise ProjectFormatError(f"no XSX project manifest at {target}")
        try:
            manifest = json.loads(manifest_path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProjectFormatError(
                f"cannot read project manifest {manifest_path}: {exc}"
            ) from exc
        if not isinstance(manifest, dict):
            raise ProjectFormatError(
                f"{manifest_path} is not an {FORMAT} manifest")
        if manifest.get("format") is None and "name" in manifest \
                and "project" not in manifest:
            # Bare (unversioned/v1) project dict, no envelope.
            project = cls.from_dict(manifest)
            project._path = target
            return project
        if manifest.get("format") != FORMAT:
            raise ProjectFormatError(
                f"{manifest_path} is not an {FORMAT} manifest")
        version = manifest.get("version")
        if version is not None and (
                isinstance(version, bool)
                or not isinstance(version, int)
                or version not in SUPPORTED_FORMAT_VERSIONS):
            raise ProjectFormatError(
                f"unsupported project format version {version!r}; "
                f"this studio reads {SUPPORTED_FORMAT_VERSIONS} "
                f"(unversioned manifests are treated as v1) and "
                f"writes {FORMAT_VERSION}")
        data = manifest.get("project")
        if not isinstance(data, dict):
            raise ProjectFormatError("manifest has no project object")
        recorded = manifest.get("content_hash")
        if recorded is not None:
            actual = content_hash(data)
            if recorded != actual:
                raise ProjectFormatError(
                    "project manifest content hash mismatch "
                    f"(recorded {recorded!r}, actual {actual!r}); "
                    "the file was edited or corrupted outside the "
                    "studio")
        elif version == FORMAT_VERSION:
            raise ProjectFormatError(
                "v2 project manifest has no content_hash; refusing "
                "to open an unverifiable manifest")
        project = cls.from_dict(data)
        project._path = target
        return project

    def reopen(self) -> "Project":
        """Re-read this project from disk, discarding in-memory edits."""
        if self._path is None:
            raise ValidationError("project was never saved; nothing to reopen")
        return Project.open(self._path)

    # --------------------------------------------------------------- assets
    def import_asset(self, source: Union[str, Path], asset_id: str,
                     kind: str = "other", subdir: str = "assets") -> Asset:
        """Copy an external file into the project and register it.
        Requires a saved project directory so the relative path is
        meaningful.  Records the file's sha256."""
        if self.root is None:
            raise ValidationError(
                "save the project to a directory before importing assets")
        source_path = Path(source)
        if not source_path.is_file():
            raise ValidationError(f"asset source {source_path} is not a file")
        if any(a.id == asset_id for a in self.assets):
            raise ValidationError(f"asset id {asset_id!r} already exists")
        # Split on both separators: '..\\evil' is an escape on
        # Windows and _relative_path would normalise it to '../evil'.
        if ".." in str(subdir).replace("\\", "/").split("/") \
                or Path(subdir).is_absolute() \
                or (len(str(subdir)) > 1 and str(subdir)[1] == ":"):
            raise ValidationError("asset subdir must stay inside project")
        relative = _relative_path(f"{subdir}/{source_path.name}", "asset path")
        destination = self.root / relative
        if destination.exists() and \
                destination.resolve() != source_path.resolve():
            raise ValidationError(
                f"import destination {relative} already exists")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.resolve() != source_path.resolve():
            shutil.copyfile(source_path, destination)
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        asset = Asset(id=asset_id, kind=kind, path=relative, sha256=digest)
        self.assets.append(asset)
        self.validate()
        return asset

    def missing_assets(self, root: Optional[Union[str, Path]] = None) \
            -> list[Asset]:
        base = Path(root) if root is not None else self.root
        if base is None:
            raise ValidationError(
                "missing_assets needs a project root (save/open first "
                "or pass root=)")
        return [asset for asset in self.assets
                if not (base / asset.path).exists()]

    def verify_assets(self, root: Optional[Union[str, Path]] = None) \
            -> dict[str, str]:
        """asset id -> 'ok' / 'missing' / 'checksum_mismatch' /
        'no_checksum'."""
        base = Path(root) if root is not None else self.root
        if base is None:
            raise ValidationError("verify_assets needs a project root")
        report: dict[str, str] = {}
        for asset in self.assets:
            path = base / asset.path
            if not path.exists():
                report[asset.id] = "missing"
            elif asset.sha256 is None:
                report[asset.id] = "no_checksum"
            elif hashlib.sha256(path.read_bytes()).hexdigest() == asset.sha256:
                report[asset.id] = "ok"
            else:
                report[asset.id] = "checksum_mismatch"
        return report

    def relink_assets(self, search_dirs: list[Union[str, Path]],
                      root: Optional[Union[str, Path]] = None) \
            -> dict[str, Any]:
        """Find missing assets by file name under ``search_dirs``
        (recursive, deterministic order) and rewrite their paths
        relative to the project root.  Ambiguous matches (same name
        in several places) are reported, not guessed."""
        base = Path(root) if root is not None else self.root
        if base is None:
            raise ValidationError("relink_assets needs a project root")
        report: dict[str, Any] = {"relinked": {}, "missing": [],
                                  "ambiguous": {}}
        for asset in self.missing_assets(base):
            filename = Path(asset.path).name
            candidates: list[Path] = []
            for directory in search_dirs:
                directory = Path(directory)
                if not directory.exists():
                    raise ValidationError(
                        f"relink search directory {directory} does not exist")
                candidates.extend(sorted(
                    p for p in directory.rglob(filename) if p.is_file()))
            candidates = sorted(set(candidates))
            if not candidates:
                report["missing"].append(asset.id)
            elif len(candidates) > 1:
                report["ambiguous"][asset.id] = [str(c) for c in candidates]
            else:
                relative = os.path.relpath(candidates[0], base)
                asset.path = _relative_path(relative, "asset path")
                report["relinked"][asset.id] = asset.path
        self.validate()
        return report

    # ------------------------------------------------------------- sampling
    def sample(self, time: float) -> dict[str, Any]:
        """The project at one instant: timeline pose, active shot,
        and (for 2D) resolved canvas element ids."""
        self.validate()
        pose = self.timeline.sample(time, self.motions_by_name)
        result: dict[str, Any] = {"time": time, "pose": pose}
        if self.director.shots:
            result["shot"] = self.director.sample(time)
        if self.canvas is not None:
            result["elements"] = [
                element.resolved(pose).id
                for element in self.canvas.ordered_elements()
                if element.visible]
            result["cels"] = {cel.id: cel.asset_at(time)
                              for cel in self.canvas.cels}
        return result

    def sample_frame(self, frame: int) -> dict[str, Any]:
        """Project at an output frame.  Frames are 1-based: frame 1
        is t=0, frame N is (N-1)/fps -- the same convention as the
        desktop renderer's frame_0001 and JobPlan.cache_key.
        (Timeline.frame_time/sample_frame stay 0-based scrub
        helpers: frame 0 there is also t=0.)"""
        if isinstance(frame, bool) or not isinstance(frame, int) \
                or frame < 1:
            raise ValidationError(f"frame must be an int >= 1, got {frame!r}")
        return self.sample(min((frame - 1) / self.fps, self.duration))

    # ------------------------------------------------------- simulation
    def simulation_bake_manifest(self) -> dict[str, Any]:
        """Deterministic bake manifest for this project's physics
        bodies + VFX (see xsx.simulation).  Asset checksums are part
        of the hash inputs, so replacing a referenced asset
        invalidates its entries."""
        self.validate()
        return build_bake_manifest(
            self.physics.to_dict(),
            [effect.to_dict() for effect in self.vfx],
            fps=self.fps, duration=self.duration,
            asset_hashes={a.id: a.sha256 for a in self.assets},
            cache_dir=self.physics.cache_dir)

    def simulation_bake_status(
            self, root: Optional[Union[str, Path]] = None) \
            -> dict[str, str]:
        """entry id -> fresh/stale/partial/missing under ``root``
        (default: the project directory)."""
        base = Path(root) if root is not None else self.root
        if base is None:
            raise ValidationError(
                "simulation_bake_status needs a project root "
                "(save/open first or pass root=)")
        return bake_status(self.simulation_bake_manifest(), base)


def _plan(project: Project, kind: str, frames: tuple[int, ...],
          render_spec: RenderSpec, export: bool,
          scene_name: Optional[str]) -> JobPlan:
    project.validate()
    warnings: list[str] = []
    if project.director.shots:
        errors = project.director.validate()
        if errors:
            raise ValidationError(
                "director shot list is invalid: " + "; ".join(errors))
    missing = []
    if project.root is not None:
        missing = [a.id for a in project.missing_assets()]
    if missing:
        warnings.append(f"missing assets: {missing}")
    output_paths = {frame: render_spec.frame_path(frame) for frame in frames}
    ffmpeg = None
    if export:
        frame_range = FrameRange(min(frames), max(frames))
        if tuple(frame_range.frames) != tuple(sorted(frames)):
            warnings.append(
                "non-contiguous frames: ffmpeg export command omitted "
                "(image-sequence input needs a contiguous range)")
        else:
            asset_paths = {a.id: a.path for a in project.assets}
            audible_clips = [
                clip for track in project.audio.audible_tracks()
                for clip in track.effective_clips() if not clip.muted]
            unplaced = [c.id for c in audible_clips
                        if c.asset_id is None
                        or c.asset_id not in asset_paths]
            if unplaced:
                warnings.append(
                    f"audio clips without a resolvable asset are not "
                    f"muxed: {unplaced}")
            if any(c.asset_id in asset_paths for c in audible_clips):
                if project.export_spec.audio_path:
                    warnings.append(
                        "export audio_path ignored: the project audio "
                        "timeline is muxed instead")
                ffmpeg = ffmpeg_mux_command(
                    render_spec, project.export_spec, frame_range,
                    project.audio, asset_paths)
            else:
                ffmpeg = ffmpeg_command(render_spec, project.export_spec,
                                        frame_range)
    return JobPlan(
        kind=kind, project_name=project.name,
        project_hash=project.content_hash(), frames=tuple(frames),
        render_spec=render_spec.to_dict(),
        export_spec=project.export_spec.to_dict() if export else None,
        backend=project.backend, scene_name=scene_name,
        output_paths=output_paths, ffmpeg=ffmpeg,
        warnings=tuple(warnings))


def preview(project: Project, frame: int = 1,
            scene_name: Optional[str] = None,
            scale: float = 0.5) -> JobPlan:
    """A validated single-frame preview plan at reduced resolution/
    samples.  Execution is a backend/queue concern."""
    if not isinstance(project, Project):
        raise ValidationError("preview needs a Project")
    if isinstance(frame, bool) or not isinstance(frame, int) or frame < 1:
        raise ValidationError("preview frame must be an int >= 1")
    if not 0 < scale <= 1:
        raise ValidationError("preview scale must be in (0, 1]")
    spec = RenderSpec.from_dict(project.render_spec.to_dict())
    spec.width = max(1, int(round(spec.width * scale)))
    spec.height = max(1, int(round(spec.height * scale)))
    spec.samples = max(1, spec.samples // 4)
    spec.output_dir = "preview"
    return _plan(project, "preview", (frame,), spec, export=False,
                 scene_name=scene_name)


def render(project: Project,
           frames: Optional[Union[str, FrameRange, tuple[int, ...]]] = None,
           scene_name: Optional[str] = None,
           export: bool = True) -> JobPlan:
    """A validated render (+ optional export) job plan for the
    project's frame range.  Feed it to a backend or RenderQueue;
    the core does not fake pixels."""
    if not isinstance(project, Project):
        raise ValidationError("render needs a Project")
    if frames is None:
        frame_tuple = project.render_spec.frame_range_for_duration(
            project.duration).frames
    elif isinstance(frames, str):
        frame_tuple = FrameRange.parse(frames)
    elif isinstance(frames, FrameRange):
        frame_tuple = frames.frames
    else:
        frame_tuple = tuple(frames)
        if not frame_tuple or any(
                isinstance(f, bool) or not isinstance(f, int) or f < 1
                for f in frame_tuple):
            raise ValidationError(
                "frames must be a non-empty tuple of ints >= 1")
    return _plan(project, "render", frame_tuple, project.render_spec,
                 export=export, scene_name=scene_name)
