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
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

from .camera import Camera, Director
from .deform import DeformerSpec
from .errors import (ProjectFormatError, ValidationError, canonical_json,
                     choice, content_hash, finite, jsonable, require_name)
from .look import LightingRig, MaterialSpec
from .motion import AnimationGraph, Motion, Timeline
from .render import (ExportSpec, FrameRange, JobPlan, RenderSpec,
                     ffmpeg_command, ffmpeg_mux_command)
from .simulation import bake_status, build_bake_manifest
from .rig import Character
from .scene import Scene
from .specs import (DIMENSIONS, PROJECT_TYPES, ArtDirection, AudioSpec,
                    BehaviourSpec, EnvironmentSpec, PhysicsSpec, VFXSpec)
from .two_d import Canvas2D

FORMAT = "xsx-project"
FORMAT_VERSION = 1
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
        self.validate()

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
        listing every problem found."""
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
        if self.dimension in ("2d", "hybrid") and self.canvas is None:
            errors.append(
                f"dimension {self.dimension!r} project needs a 2D canvas")
        if errors:
            raise ValidationError(
                f"project {self.name!r} is invalid "
                f"({len(errors)} problem(s)): " + "; ".join(errors))

    # ------------------------------------------------------- serialization
    def to_dict(self) -> dict[str, Any]:
        return jsonable({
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
            "backend": self.backend, "metadata": self.metadata})

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        if not isinstance(data, dict) or "name" not in data:
            raise ProjectFormatError("project data must be an object with a name")
        return cls(
            name=data["name"], idea=data.get("idea", ""),
            dimension=data.get("dimension", "3d"),
            project_types=tuple(data.get("project_types", ())),
            fps=data.get("fps", 24.0), duration=data.get("duration", 4.0),
            art_direction=ArtDirection.from_dict(data.get("art_direction", {})),
            environment=EnvironmentSpec.from_dict(data.get("environment", {})),
            assets=[Asset.from_dict(a) for a in data.get("assets", [])],
            scenes=[Scene.from_dict(s) for s in data.get("scenes", [])],
            characters=[Character.from_dict(c)
                        for c in data.get("characters", [])],
            motions=[Motion.from_dict(m) for m in data.get("motions", [])],
            timeline=Timeline.from_dict(data.get("timeline", {})),
            graph=AnimationGraph.from_dict(data.get("graph", {})),
            behaviours=[BehaviourSpec.from_dict(b)
                        for b in data.get("behaviours", [])],
            cameras=[Camera.from_dict(c) for c in data.get("cameras", [])],
            director=Director.from_dict(data.get("director", {})),
            materials=[MaterialSpec.from_dict(m)
                       for m in data.get("materials", [])],
            lighting=LightingRig.from_dict(data.get("lighting", {})),
            audio=AudioSpec.from_dict(data.get("audio", {})),
            vfx=[VFXSpec.from_dict(v) for v in data.get("vfx", [])],
            physics=PhysicsSpec.from_dict(data.get("physics", {})),
            deformers=[DeformerSpec.from_dict(d)
                       for d in data.get("deformers", [])],
            canvas=(Canvas2D.from_dict(data["canvas"])
                    if data.get("canvas") else None),
            render_spec=RenderSpec.from_dict(data.get("render_spec", {})),
            export_spec=ExportSpec.from_dict(data.get("export_spec", {})),
            backend=data.get("backend", "blender"),
            metadata=dict(data.get("metadata", {})))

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
        """Open a project directory or .xsx.json manifest."""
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
        if not isinstance(manifest, dict) \
                or manifest.get("format") != FORMAT:
            raise ProjectFormatError(
                f"{manifest_path} is not an {FORMAT} manifest")
        version = manifest.get("version")
        if version != FORMAT_VERSION:
            raise ProjectFormatError(
                f"unsupported project format version {version!r}; "
                f"this studio reads version {FORMAT_VERSION}")
        data = manifest.get("project")
        if not isinstance(data, dict):
            raise ProjectFormatError("manifest has no project object")
        recorded = manifest.get("content_hash")
        actual = content_hash(data)
        if recorded != actual:
            raise ProjectFormatError(
                "project manifest content hash mismatch "
                f"(recorded {recorded!r}, actual {actual!r}); the file "
                "was edited or corrupted outside the studio")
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
