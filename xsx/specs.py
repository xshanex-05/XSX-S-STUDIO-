"""Per-project production specs: idea, art direction, environment,
behaviour, audio, VFX and physics.

XSX Studio is a general-purpose animation studio.  There is no
house style lock: each project declares its own dimension, type(s)
and art direction, and the subsystems read those declarations.
Specs here are data contracts; which of them a backend can execute
today is stated honestly in ``xsx.capabilities``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import (ValidationError, choice, color, finite,
                     non_negative, positive, require_name, unit_interval)

DIMENSIONS = ("2d", "3d", "hybrid")

# Project types the studio is designed to serve.  Listing a type
# here means the data model can describe it; execution coverage per
# type is in xsx.capabilities.PROJECT_TYPE_COVERAGE.
PROJECT_TYPES = (
    "2d_frame_by_frame", "2d_vector", "2d_rigged",
    "3d_stylized", "3d_anime", "3d_realistic", "3d_cartoon",
    "creature", "human", "fantasy", "sci_fi", "mechanical",
    "vehicle", "product", "motion_graphics", "physics", "vfx",
    "multi_character", "scene", "stop_motion", "mixed_media",
)

STYLE_TAGS = (
    "realistic", "stylized", "anime", "cartoon", "handmade",
    "miniature", "flat_vector", "cel", "painterly", "clay",
    "low_poly", "photoreal", "graphic", "abstract", "custom",
)


@dataclass
class ArtDirection:
    """The project's own look.  ``style`` is free-form on purpose;
    ``tags`` are the searchable summary."""

    style: str = "custom"
    tags: tuple[str, ...] = ()
    palette: tuple[tuple[float, float, float], ...] = ()
    mood: str = ""
    references: tuple[str, ...] = ()   # asset ids or plain notes
    notes: str = ""

    def __post_init__(self) -> None:
        self.style = require_name(self.style, "art direction style")
        self.tags = tuple(choice(t, "style tag", STYLE_TAGS)
                          for t in self.tags)
        self.palette = tuple(color(c, "palette color") for c in self.palette)
        self.references = tuple(require_name(r, "reference")
                                for r in self.references)

    def to_dict(self) -> dict[str, Any]:
        return {"style": self.style, "tags": list(self.tags),
                "palette": [list(c) for c in self.palette],
                "mood": self.mood, "references": list(self.references),
                "notes": self.notes}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArtDirection":
        if not isinstance(data, dict):
            raise ValidationError("art direction must be an object")
        return cls(style=data.get("style", "custom"),
                   tags=tuple(data.get("tags", ())),
                   palette=tuple(tuple(c) for c in data.get("palette", ())),
                   mood=data.get("mood", ""),
                   references=tuple(data.get("references", ())),
                   notes=data.get("notes", ""))


@dataclass
class EnvironmentSpec:
    name: str = "environment"
    kind: str = "interior"   # interior/exterior/studio/abstract/void...
    description: str = ""
    asset_ids: tuple[str, ...] = ()
    time_of_day: str = ""
    weather: str = ""
    gravity: tuple[float, float, float] = (0.0, 0.0, -9.81)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "environment name")
        self.kind = require_name(self.kind, "environment kind")
        self.asset_ids = tuple(require_name(a, "asset id")
                               for a in self.asset_ids)
        from .errors import vec3

        self.gravity = vec3(self.gravity, "gravity")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind,
                "description": self.description,
                "asset_ids": list(self.asset_ids),
                "time_of_day": self.time_of_day, "weather": self.weather,
                "gravity": list(self.gravity)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EnvironmentSpec":
        if not isinstance(data, dict):
            raise ValidationError("environment must be an object")
        return cls(name=data.get("name", "environment"),
                   kind=data.get("kind", "interior"),
                   description=data.get("description", ""),
                   asset_ids=tuple(data.get("asset_ids", ())),
                   time_of_day=data.get("time_of_day", ""),
                   weather=data.get("weather", ""),
                   gravity=data.get("gravity", (0, 0, -9.81)))


@dataclass
class AudioTrackSpec:
    id: str
    kind: str = "music"  # music/dialogue/effects/ambience
    asset_id: Optional[str] = None
    start: float = 0.0
    gain_db: float = 0.0
    loop: bool = False
    notes: str = ""

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "audio track id")
        self.kind = choice(self.kind, "audio kind",
                           ("music", "dialogue", "effects", "ambience"))
        if self.asset_id is not None:
            self.asset_id = require_name(self.asset_id, "asset_id")
        self.start = non_negative(self.start, "audio start")
        self.gain_db = finite(self.gain_db, "gain_db")

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "asset_id": self.asset_id,
                "start": self.start, "gain_db": self.gain_db,
                "loop": bool(self.loop), "notes": self.notes}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AudioTrackSpec":
        return cls(id=data["id"], kind=data.get("kind", "music"),
                   asset_id=data.get("asset_id"),
                   start=data.get("start", 0.0),
                   gain_db=data.get("gain_db", 0.0),
                   loop=bool(data.get("loop", False)),
                   notes=data.get("notes", ""))


@dataclass
class AudioSpec:
    tracks: list[AudioTrackSpec] = field(default_factory=list)
    sample_rate: int = 48000
    master_gain_db: float = 0.0

    def __post_init__(self) -> None:
        ids = [t.id for t in self.tracks]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate audio track ids")
        if isinstance(self.sample_rate, bool) \
                or not isinstance(self.sample_rate, int) \
                or self.sample_rate <= 0:
            raise ValidationError("sample_rate must be a positive int")
        self.master_gain_db = finite(self.master_gain_db, "master_gain_db")

    def to_dict(self) -> dict[str, Any]:
        return {"tracks": [t.to_dict() for t in self.tracks],
                "sample_rate": self.sample_rate,
                "master_gain_db": self.master_gain_db}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AudioSpec":
        if not isinstance(data, dict):
            raise ValidationError("audio spec must be an object")
        return cls(tracks=[AudioTrackSpec.from_dict(t)
                           for t in data.get("tracks", [])],
                   sample_rate=data.get("sample_rate", 48000),
                   master_gain_db=data.get("master_gain_db", 0.0))


VFX_KINDS = ("particles", "smoke", "fire", "water", "cloth", "hair",
             "destruction", "glow", "weather", "magic", "custom")


@dataclass
class VFXSpec:
    """A visual-effect declaration.  Simulation itself is a backend
    responsibility (see capability matrix: planned/partial)."""

    id: str
    kind: str = "particles"
    emitter_node_id: Optional[str] = None
    start: float = 0.0
    end: Optional[float] = None
    intensity: float = 1.0
    seed: int = 0
    parameters: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "vfx id")
        self.kind = choice(self.kind, "vfx kind", VFX_KINDS)
        if self.emitter_node_id is not None:
            self.emitter_node_id = require_name(self.emitter_node_id,
                                                "emitter_node_id")
        self.start = non_negative(self.start, "vfx start")
        if self.end is not None:
            self.end = finite(self.end, "vfx end")
            if self.end <= self.start:
                raise ValidationError("vfx end must be after start")
        self.intensity = non_negative(self.intensity, "intensity")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValidationError("vfx seed must be an int")
        if not isinstance(self.parameters, dict):
            raise ValidationError("vfx parameters must be a dict")

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind,
                "emitter_node_id": self.emitter_node_id,
                "start": self.start, "end": self.end,
                "intensity": self.intensity, "seed": self.seed,
                "parameters": self.parameters}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VFXSpec":
        return cls(id=data["id"], kind=data.get("kind", "particles"),
                   emitter_node_id=data.get("emitter_node_id"),
                   start=data.get("start", 0.0), end=data.get("end"),
                   intensity=data.get("intensity", 1.0),
                   seed=data.get("seed", 0),
                   parameters=dict(data.get("parameters", {})))


@dataclass
class PhysicsBodySpec:
    node_id: str
    kind: str = "rigid"  # rigid/soft/cloth/fluid/static
    mass_kg: float = 1.0
    friction: float = 0.5
    restitution: float = 0.1
    collision_shape: str = "box"  # box/sphere/capsule/mesh/convex

    def __post_init__(self) -> None:
        self.node_id = require_name(self.node_id, "physics node_id")
        self.kind = choice(self.kind, "physics kind",
                           ("rigid", "soft", "cloth", "fluid", "static"))
        self.mass_kg = non_negative(self.mass_kg, "mass_kg")
        if self.kind != "static" and self.mass_kg == 0:
            raise ValidationError("dynamic physics body needs mass > 0")
        self.friction = non_negative(self.friction, "friction")
        self.restitution = unit_interval(self.restitution, "restitution")
        self.collision_shape = choice(
            self.collision_shape, "collision_shape",
            ("box", "sphere", "capsule", "mesh", "convex"))

    def to_dict(self) -> dict[str, Any]:
        return {"node_id": self.node_id, "kind": self.kind,
                "mass_kg": self.mass_kg, "friction": self.friction,
                "restitution": self.restitution,
                "collision_shape": self.collision_shape}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhysicsBodySpec":
        return cls(node_id=data["node_id"], kind=data.get("kind", "rigid"),
                   mass_kg=data.get("mass_kg", 1.0),
                   friction=data.get("friction", 0.5),
                   restitution=data.get("restitution", 0.1),
                   collision_shape=data.get("collision_shape", "box"))


@dataclass
class PhysicsSpec:
    """Physics declaration.  The core validates and carries it; a
    solver runs in a backend (Blender rigid/soft/cloth/fluid) — the
    core does not pretend to simulate."""

    bodies: list[PhysicsBodySpec] = field(default_factory=list)
    gravity: tuple[float, float, float] = (0.0, 0.0, -9.81)
    substeps: int = 10
    bake_start_frame: int = 1
    bake_end_frame: Optional[int] = None

    def __post_init__(self) -> None:
        from .errors import vec3

        self.gravity = vec3(self.gravity, "gravity")
        node_ids = [b.node_id for b in self.bodies]
        if len(set(node_ids)) != len(node_ids):
            raise ValidationError("duplicate physics bodies for a node")
        if isinstance(self.substeps, bool) \
                or not isinstance(self.substeps, int) or self.substeps < 1:
            raise ValidationError("substeps must be an int >= 1")
        if isinstance(self.bake_start_frame, bool) \
                or not isinstance(self.bake_start_frame, int):
            raise ValidationError("bake_start_frame must be an int")
        if self.bake_end_frame is not None and \
                self.bake_end_frame < self.bake_start_frame:
            raise ValidationError("bake_end_frame before bake_start_frame")

    def to_dict(self) -> dict[str, Any]:
        return {"bodies": [b.to_dict() for b in self.bodies],
                "gravity": list(self.gravity), "substeps": self.substeps,
                "bake_start_frame": self.bake_start_frame,
                "bake_end_frame": self.bake_end_frame}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhysicsSpec":
        if not isinstance(data, dict):
            raise ValidationError("physics spec must be an object")
        return cls(bodies=[PhysicsBodySpec.from_dict(b)
                           for b in data.get("bodies", [])],
                   gravity=data.get("gravity", (0, 0, -9.81)),
                   substeps=data.get("substeps", 10),
                   bake_start_frame=data.get("bake_start_frame", 1),
                   bake_end_frame=data.get("bake_end_frame"))


@dataclass
class BehaviourSpec:
    """How a cast member behaves: which animation graph drives it
    and the parameter defaults the graph starts from."""

    character_id: str
    graph_entry: Optional[str] = None
    parameters: dict[str, Any] = field(default_factory=dict)
    notes: str = ""

    def __post_init__(self) -> None:
        self.character_id = require_name(self.character_id, "character_id")
        if self.graph_entry is not None:
            self.graph_entry = require_name(self.graph_entry, "graph_entry")
        if not isinstance(self.parameters, dict):
            raise ValidationError("behaviour parameters must be a dict")

    def to_dict(self) -> dict[str, Any]:
        return {"character_id": self.character_id,
                "graph_entry": self.graph_entry,
                "parameters": self.parameters, "notes": self.notes}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BehaviourSpec":
        return cls(character_id=data["character_id"],
                   graph_entry=data.get("graph_entry"),
                   parameters=dict(data.get("parameters", {})),
                   notes=data.get("notes", ""))
