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
from .simulation import (validate_physics_parameters,
                         validate_vfx_parameters)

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


def _gain_db(value: Any, field_name: str) -> float:
    out = finite(value, field_name)
    if not -60.0 <= out <= 24.0:
        raise ValidationError(
            f"{field_name} must be in -60..24 dB, got {out}")
    return out


@dataclass
class AudioClipSpec:
    """One placed piece of audio on a track's timeline.

    ``start`` is where it plays (seconds), ``source_in`` how far into
    the source file playback begins, ``duration`` how long it plays
    (None = to the end of the source / export).  Fades are seconds
    and must fit inside a known duration."""

    id: str
    asset_id: Optional[str] = None
    start: float = 0.0
    source_in: float = 0.0
    duration: Optional[float] = None
    gain_db: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    muted: bool = False
    loop: bool = False

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "audio clip id")
        if self.asset_id is not None:
            self.asset_id = require_name(self.asset_id, "asset_id")
        self.start = non_negative(self.start, "clip start")
        self.source_in = non_negative(self.source_in, "clip source_in")
        if self.duration is not None:
            self.duration = positive(self.duration, "clip duration")
        self.gain_db = _gain_db(self.gain_db, "clip gain_db")
        self.fade_in = non_negative(self.fade_in, "clip fade_in")
        self.fade_out = non_negative(self.fade_out, "clip fade_out")
        if self.duration is not None \
                and self.fade_in + self.fade_out > self.duration:
            raise ValidationError(
                f"clip {self.id!r} fades ({self.fade_in}+{self.fade_out}) "
                f"exceed its duration {self.duration}")

    @property
    def end(self) -> Optional[float]:
        return None if self.duration is None else self.start + self.duration

    def active_at(self, time: float) -> bool:
        if self.muted or time < self.start:
            return False
        return self.end is None or time < self.end

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "asset_id": self.asset_id,
                "start": self.start, "source_in": self.source_in,
                "duration": self.duration, "gain_db": self.gain_db,
                "fade_in": self.fade_in, "fade_out": self.fade_out,
                "muted": bool(self.muted), "loop": bool(self.loop)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AudioClipSpec":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("audio clip must be an object with an id")
        return cls(id=data["id"], asset_id=data.get("asset_id"),
                   start=data.get("start", 0.0),
                   source_in=data.get("source_in", 0.0),
                   duration=data.get("duration"),
                   gain_db=data.get("gain_db", 0.0),
                   fade_in=data.get("fade_in", 0.0),
                   fade_out=data.get("fade_out", 0.0),
                   muted=bool(data.get("muted", False)),
                   loop=bool(data.get("loop", False)))


@dataclass
class AudioTrackSpec:
    """An audio track: kind, gain/pan/mute/solo, and timeline clips.

    The legacy flat fields (asset_id/start/gain_db/loop) still work:
    with no explicit clips they describe one implicit clip, so old
    projects keep playing; adding a clip materializes that implicit
    clip first so nothing is silently dropped."""

    id: str
    kind: str = "music"  # music/dialogue/effects/ambience
    asset_id: Optional[str] = None
    start: float = 0.0
    gain_db: float = 0.0
    loop: bool = False
    notes: str = ""
    muted: bool = False
    solo: bool = False
    pan: float = 0.0  # -1 left .. 1 right
    clips: list[AudioClipSpec] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "audio track id")
        self.kind = choice(self.kind, "audio kind",
                           ("music", "dialogue", "effects", "ambience"))
        if self.asset_id is not None:
            self.asset_id = require_name(self.asset_id, "asset_id")
        self.start = non_negative(self.start, "audio start")
        self.gain_db = _gain_db(self.gain_db, "gain_db")
        self.pan = finite(self.pan, "pan")
        if not -1.0 <= self.pan <= 1.0:
            raise ValidationError(f"pan must be in -1..1, got {self.pan}")
        clip_ids = [c.id for c in self.clips]
        if len(set(clip_ids)) != len(clip_ids):
            raise ValidationError(
                f"duplicate clip ids on track {self.id!r}")

    def effective_clips(self) -> list[AudioClipSpec]:
        if self.clips:
            return list(self.clips)
        if self.asset_id is None:
            return []
        return [AudioClipSpec(id=f"{self.id}_main",
                              asset_id=self.asset_id, start=self.start,
                              loop=self.loop)]

    def _materialize(self) -> None:
        if not self.clips and self.asset_id is not None:
            self.clips = self.effective_clips()

    def clip(self, clip_id: str) -> AudioClipSpec:
        for clip in self.effective_clips():
            if clip.id == clip_id:
                return clip
        raise ValidationError(
            f"unknown clip {clip_id!r} on track {self.id!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "asset_id": self.asset_id,
                "start": self.start, "gain_db": self.gain_db,
                "loop": bool(self.loop), "notes": self.notes,
                "muted": bool(self.muted), "solo": bool(self.solo),
                "pan": self.pan,
                "clips": [c.to_dict() for c in self.clips]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AudioTrackSpec":
        return cls(id=data["id"], kind=data.get("kind", "music"),
                   asset_id=data.get("asset_id"),
                   start=data.get("start", 0.0),
                   gain_db=data.get("gain_db", 0.0),
                   loop=bool(data.get("loop", False)),
                   notes=data.get("notes", ""),
                   muted=bool(data.get("muted", False)),
                   solo=bool(data.get("solo", False)),
                   pan=data.get("pan", 0.0),
                   clips=[AudioClipSpec.from_dict(c)
                          for c in data.get("clips", [])])


@dataclass
class AudioSpec:
    """The project's audio timeline: tracks of clips plus master
    settings.  Clip operations (add/move/trim/split/duplicate/
    remove) validate and keep clip ids unique across all tracks."""

    tracks: list[AudioTrackSpec] = field(default_factory=list)
    sample_rate: int = 48000
    master_gain_db: float = 0.0

    def __post_init__(self) -> None:
        ids = [t.id for t in self.tracks]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate audio track ids")
        clip_ids = [c.id for t in self.tracks for c in t.clips]
        if len(set(clip_ids)) != len(clip_ids):
            raise ValidationError("duplicate audio clip ids")
        if isinstance(self.sample_rate, bool) \
                or not isinstance(self.sample_rate, int) \
                or self.sample_rate <= 0:
            raise ValidationError("sample_rate must be a positive int")
        self.master_gain_db = _gain_db(self.master_gain_db,
                                       "master_gain_db")

    # ------------------------------------------------------------ lookup
    def track(self, track_id: str) -> AudioTrackSpec:
        for track in self.tracks:
            if track.id == track_id:
                return track
        raise ValidationError(f"unknown audio track {track_id!r}")

    def audible_tracks(self) -> list[AudioTrackSpec]:
        """Solo wins: if any track is soloed, only soloed (and not
        muted) tracks are audible; otherwise all unmuted tracks."""
        if any(t.solo for t in self.tracks):
            return [t for t in self.tracks if t.solo and not t.muted]
        return [t for t in self.tracks if not t.muted]

    def clips_at(self, time: float) \
            -> list[tuple[AudioTrackSpec, AudioClipSpec]]:
        time = non_negative(time, "time")
        return [(track, clip) for track in self.audible_tracks()
                for clip in track.effective_clips()
                if clip.active_at(time)]

    def end_time(self) -> Optional[float]:
        """Latest audible clip end, or None if an audible clip is
        open-ended (plays to source/export end)."""
        ends = []
        for track in self.audible_tracks():
            for clip in track.effective_clips():
                if clip.muted:
                    continue
                if clip.end is None:
                    return None
                ends.append(clip.end)
        return max(ends) if ends else 0.0

    # -------------------------------------------------------- operations
    def add_track(self, track: AudioTrackSpec) -> AudioTrackSpec:
        if any(t.id == track.id for t in self.tracks):
            raise ValidationError(f"audio track {track.id!r} already exists")
        self.tracks.append(track)
        self.__post_init__()
        return track

    def remove_track(self, track_id: str) -> AudioTrackSpec:
        track = self.track(track_id)
        self.tracks.remove(track)
        return track

    def add_clip(self, track_id: str, clip: AudioClipSpec) -> AudioClipSpec:
        track = self.track(track_id)
        if any(c.id == clip.id for t in self.tracks
               for c in t.effective_clips()):
            raise ValidationError(f"audio clip {clip.id!r} already exists")
        track._materialize()
        track.clips.append(clip)
        track.clips.sort(key=lambda c: (c.start, c.id))
        return clip

    def remove_clip(self, track_id: str, clip_id: str) -> AudioClipSpec:
        track = self.track(track_id)
        track._materialize()
        clip = track.clip(clip_id)
        track.clips.remove(clip)
        return clip

    def _replace_clip(self, track: AudioTrackSpec,
                      clip: AudioClipSpec, **changes: Any) \
            -> AudioClipSpec:
        track._materialize()
        data = clip.to_dict()
        data.update(changes)
        new = AudioClipSpec.from_dict(data)  # re-validates everything
        track.clips[track.clips.index(clip)] = new
        track.clips.sort(key=lambda c: (c.start, c.id))
        return new

    def move_clip(self, track_id: str, clip_id: str,
                  start: float) -> AudioClipSpec:
        track = self.track(track_id)
        return self._replace_clip(track, track.clip(clip_id),
                                  start=start)

    def trim_clip(self, track_id: str, clip_id: str, *,
                  start: Optional[float] = None,
                  source_in: Optional[float] = None,
                  duration: Optional[float] = None) -> AudioClipSpec:
        track = self.track(track_id)
        changes = {k: v for k, v in (("start", start),
                                     ("source_in", source_in),
                                     ("duration", duration))
                   if v is not None}
        if not changes:
            raise ValidationError("trim_clip needs start/source_in/duration")
        return self._replace_clip(track, track.clip(clip_id), **changes)

    def split_clip(self, track_id: str, clip_id: str, at: float,
                   new_clip_id: Optional[str] = None) \
            -> tuple[AudioClipSpec, AudioClipSpec]:
        """Split a clip at timeline time ``at`` (must be strictly
        inside a clip with known duration).  The left half keeps the
        fade-in, the right half keeps the fade-out and starts that
        far into the source."""
        track = self.track(track_id)
        clip = track.clip(clip_id)
        at = finite(at, "split time")
        if clip.duration is None:
            raise ValidationError(
                f"clip {clip_id!r} has no duration to split within")
        offset = at - clip.start
        if not 0 < offset < clip.duration:
            raise ValidationError(
                f"split time {at} is outside clip {clip_id!r} "
                f"({clip.start}..{clip.end})")
        right_id = new_clip_id or f"{clip_id}_b"
        if any(c.id == right_id for t in self.tracks
               for c in t.effective_clips()):
            raise ValidationError(f"audio clip {right_id!r} already exists")
        left = self._replace_clip(
            track, clip, duration=offset,
            fade_out=min(clip.fade_out, 0.0))
        right = AudioClipSpec(
            id=right_id, asset_id=clip.asset_id, start=at,
            source_in=clip.source_in + offset,
            duration=clip.duration - offset, gain_db=clip.gain_db,
            fade_in=0.0, fade_out=clip.fade_out, muted=clip.muted,
            loop=False)
        track.clips.append(right)
        track.clips.sort(key=lambda c: (c.start, c.id))
        return left, right

    def duplicate_clip(self, track_id: str, clip_id: str,
                       new_clip_id: str, start: float) -> AudioClipSpec:
        track = self.track(track_id)
        clip = track.clip(clip_id)
        data = clip.to_dict()
        data.update(id=new_clip_id, start=start)
        return self.add_clip(track_id, AudioClipSpec.from_dict(data))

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
             "wind", "destruction", "glow", "weather", "magic", "custom")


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
        # Typed per-kind schema: unknown keys / out-of-range values
        # fail here, not inside a backend (xsx.simulation).
        self.parameters = validate_vfx_parameters(self.kind,
                                                  self.parameters)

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
    linear_damping: float = 0.04
    angular_damping: float = 0.1
    use_gravity: bool = True
    # Kind-specific solver parameters, schema-validated
    # (xsx.simulation.PHYSICS_PARAMETER_SCHEMAS): cloth stiffness/pin
    # group, soft-body goal/pull/push, fluid resolution/role, ...
    parameters: dict[str, Any] = field(default_factory=dict)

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
        self.linear_damping = unit_interval(self.linear_damping,
                                            "linear_damping")
        self.angular_damping = unit_interval(self.angular_damping,
                                             "angular_damping")
        self.parameters = validate_physics_parameters(self.kind,
                                                      self.parameters)

    def to_dict(self) -> dict[str, Any]:
        return {"node_id": self.node_id, "kind": self.kind,
                "mass_kg": self.mass_kg, "friction": self.friction,
                "restitution": self.restitution,
                "collision_shape": self.collision_shape,
                "linear_damping": self.linear_damping,
                "angular_damping": self.angular_damping,
                "use_gravity": bool(self.use_gravity),
                "parameters": self.parameters}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhysicsBodySpec":
        return cls(node_id=data["node_id"], kind=data.get("kind", "rigid"),
                   mass_kg=data.get("mass_kg", 1.0),
                   friction=data.get("friction", 0.5),
                   restitution=data.get("restitution", 0.1),
                   collision_shape=data.get("collision_shape", "box"),
                   linear_damping=data.get("linear_damping", 0.04),
                   angular_damping=data.get("angular_damping", 0.1),
                   use_gravity=bool(data.get("use_gravity", True)),
                   parameters=dict(data.get("parameters", {})))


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
    time_scale: float = 1.0
    cache_dir: str = "cache/sim"  # project-relative bake cache root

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
        self.time_scale = positive(self.time_scale, "time_scale")
        self.cache_dir = require_name(self.cache_dir, "cache_dir") \
            .replace("\\", "/")
        if self.cache_dir.startswith("/") \
                or ".." in self.cache_dir.split("/"):
            raise ValidationError(
                "cache_dir must be a project-relative path")

    def to_dict(self) -> dict[str, Any]:
        return {"bodies": [b.to_dict() for b in self.bodies],
                "gravity": list(self.gravity), "substeps": self.substeps,
                "bake_start_frame": self.bake_start_frame,
                "bake_end_frame": self.bake_end_frame,
                "time_scale": self.time_scale,
                "cache_dir": self.cache_dir}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhysicsSpec":
        if not isinstance(data, dict):
            raise ValidationError("physics spec must be an object")
        return cls(bodies=[PhysicsBodySpec.from_dict(b)
                           for b in data.get("bodies", [])],
                   gravity=data.get("gravity", (0, 0, -9.81)),
                   substeps=data.get("substeps", 10),
                   bake_start_frame=data.get("bake_start_frame", 1),
                   bake_end_frame=data.get("bake_end_frame"),
                   time_scale=data.get("time_scale", 1.0),
                   cache_dir=data.get("cache_dir", "cache/sim"))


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
