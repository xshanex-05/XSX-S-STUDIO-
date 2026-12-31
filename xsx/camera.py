"""Camera and director shot specifications.

Adapters: ``cinematography.camera_rig`` for camera state/lens math,
``production.director`` for shot-list continuity validation
(coverage, 180-degree rule, eyeline, match-on-action, scale
progression).  The core stores specs; it does not render.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import (ValidationError, choice, finite, positive,
                     require_name, vec3)

SHOT_SCALES = ("extreme_wide", "wide", "top_down", "full", "two_shot",
               "medium", "over_shoulder", "pov", "medium_close_up",
               "close_up", "insert", "extreme_close_up")


@dataclass
class Camera:
    name: str
    position: tuple[float, float, float] = (0.0, -6.0, 1.6)
    target: tuple[float, float, float] = (0.0, 0.0, 1.2)
    lens_mm: float = 50.0
    aperture: float = 2.8
    focus_distance: Optional[float] = None
    sensor_width_mm: float = 36.0
    sensor_height_mm: float = 24.0
    roll_deg: float = 0.0
    clip_start: float = 0.05
    clip_end: float = 200.0

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "camera name")
        self.position = vec3(self.position, "camera position")
        self.target = vec3(self.target, "camera target")
        if self.position == self.target:
            raise ValidationError("camera position and target must differ")
        self.lens_mm = positive(self.lens_mm, "lens_mm")
        self.aperture = positive(self.aperture, "aperture")
        if self.focus_distance is not None:
            self.focus_distance = positive(self.focus_distance,
                                           "focus_distance")
        self.sensor_width_mm = positive(self.sensor_width_mm, "sensor_width_mm")
        self.sensor_height_mm = positive(self.sensor_height_mm,
                                         "sensor_height_mm")
        self.roll_deg = finite(self.roll_deg, "roll_deg")
        self.clip_start = positive(self.clip_start, "clip_start")
        self.clip_end = positive(self.clip_end, "clip_end")
        if self.clip_end <= self.clip_start:
            raise ValidationError("clip_end must be after clip_start")

    @property
    def distance_to_target(self) -> float:
        return math.dist(self.position, self.target)

    @property
    def horizontal_fov_deg(self) -> float:
        return math.degrees(2.0 * math.atan(
            self.sensor_width_mm / (2.0 * self.lens_mm)))

    @property
    def vertical_fov_deg(self) -> float:
        return math.degrees(2.0 * math.atan(
            self.sensor_height_mm / (2.0 * self.lens_mm)))

    def to_camera_state(self):
        """``cinematography.camera_rig.CameraState`` for this spec."""
        from cinematography.camera_rig import CameraState

        kwargs: dict[str, Any] = {
            "focal_mm": self.lens_mm, "aperture": self.aperture,
            "sensor_width_mm": self.sensor_width_mm,
            "sensor_height_mm": self.sensor_height_mm}
        if self.focus_distance is not None:
            kwargs["focus_distance"] = self.focus_distance
        return CameraState.look_at(self.position, self.target, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "position": list(self.position),
                "target": list(self.target), "lens_mm": self.lens_mm,
                "aperture": self.aperture,
                "focus_distance": self.focus_distance,
                "sensor_width_mm": self.sensor_width_mm,
                "sensor_height_mm": self.sensor_height_mm,
                "roll_deg": self.roll_deg, "clip_start": self.clip_start,
                "clip_end": self.clip_end}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Camera":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("camera entry must be an object with a name")
        return cls(name=data["name"],
                   position=data.get("position", (0, -6, 1.6)),
                   target=data.get("target", (0, 0, 1.2)),
                   lens_mm=data.get("lens_mm", 50.0),
                   aperture=data.get("aperture", 2.8),
                   focus_distance=data.get("focus_distance"),
                   sensor_width_mm=data.get("sensor_width_mm", 36.0),
                   sensor_height_mm=data.get("sensor_height_mm", 24.0),
                   roll_deg=data.get("roll_deg", 0.0),
                   clip_start=data.get("clip_start", 0.05),
                   clip_end=data.get("clip_end", 200.0))


@dataclass
class ShotSpec:
    """One director shot.  Field semantics mirror
    ``production.director.Shot``; ``camera_id``/``scene_id`` link the
    shot into the project."""

    id: str
    start: float
    end: float
    subject: str
    purpose: str
    scale: str = "medium"
    camera_id: Optional[str] = None
    scene_id: Optional[str] = None
    cam_start: tuple[float, float, float] = (0.0, -6.0, 1.6)
    cam_end: Optional[tuple[float, float, float]] = None
    target: tuple[float, float, float] = (0.0, 0.0, 1.2)
    target_end: Optional[tuple[float, float, float]] = None
    lens_mm: float = 50.0
    lens_end_mm: Optional[float] = None
    eyeline_deg: float = 0.0
    screen_side: str = "center"
    action_phase: tuple[float, float] = (0.0, 0.0)
    crosses_axis: bool = False
    is_insert: bool = False
    easing: str = "smooth"

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "shot id")
        self.subject = require_name(self.subject, "shot subject")
        self.purpose = require_name(self.purpose, "shot purpose")
        self.scale = choice(self.scale, "shot scale", SHOT_SCALES)
        self.screen_side = choice(self.screen_side, "screen_side",
                                  ("left", "center", "right"))
        self.easing = choice(self.easing, "easing", ("smooth", "linear"))
        for field_name in ("camera_id", "scene_id"):
            value = getattr(self, field_name)
            if value is not None:
                setattr(self, field_name, require_name(value, field_name))
        # Full numeric/continuity-field validation lives in the
        # director adapter; run it now so bad shots fail at authoring.
        self.to_director_shot()

    @property
    def duration(self) -> float:
        return float(self.end) - float(self.start)

    def to_director_shot(self):
        from production.director import Shot

        try:
            return Shot(
                id=self.id, start=self.start, end=self.end,
                subject=self.subject, purpose=self.purpose, scale=self.scale,
                cam_start=self.cam_start, cam_end=self.cam_end,
                target=self.target, target_end=self.target_end,
                lens_mm=self.lens_mm, lens_end_mm=self.lens_end_mm,
                eyeline_deg=self.eyeline_deg, screen_side=self.screen_side,
                action_phase=self.action_phase,
                crosses_axis=bool(self.crosses_axis),
                is_insert=bool(self.is_insert), easing=self.easing)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def to_dict(self) -> dict[str, Any]:
        shot = self.to_director_shot()
        return {"id": shot.id, "start": shot.start, "end": shot.end,
                "subject": shot.subject, "purpose": shot.purpose,
                "scale": shot.scale, "camera_id": self.camera_id,
                "scene_id": self.scene_id,
                "cam_start": list(shot.cam_start),
                "cam_end": list(shot.cam_end), "target": list(shot.target),
                "target_end": list(shot.target_end),
                "lens_mm": shot.lens_mm, "lens_end_mm": shot.lens_end_mm,
                "eyeline_deg": shot.eyeline_deg,
                "screen_side": shot.screen_side,
                "action_phase": list(shot.action_phase),
                "crosses_axis": shot.crosses_axis,
                "is_insert": shot.is_insert, "easing": shot.easing}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShotSpec":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("shot entry must be an object with an id")
        return cls(
            id=data["id"], start=data["start"], end=data["end"],
            subject=data["subject"], purpose=data["purpose"],
            scale=data.get("scale", "medium"),
            camera_id=data.get("camera_id"), scene_id=data.get("scene_id"),
            cam_start=data.get("cam_start", (0, -6, 1.6)),
            cam_end=data.get("cam_end"), target=data.get("target", (0, 0, 1.2)),
            target_end=data.get("target_end"),
            lens_mm=data.get("lens_mm", 50.0),
            lens_end_mm=data.get("lens_end_mm"),
            eyeline_deg=data.get("eyeline_deg", 0.0),
            screen_side=data.get("screen_side", "center"),
            action_phase=tuple(data.get("action_phase", (0.0, 0.0))),
            crosses_axis=bool(data.get("crosses_axis", False)),
            is_insert=bool(data.get("is_insert", False)),
            easing=data.get("easing", "smooth"))


@dataclass
class Director:
    """An ordered shot list over a film duration, validated by
    ``production.director``.  Construction does not require clean
    continuity (so a broken list can be inspected); call
    ``require_valid`` before preview/render planning."""

    shots: list[ShotSpec] = field(default_factory=list)
    duration: float = 4.0
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.duration = positive(self.duration, "director duration")
        if not isinstance(self.options, dict):
            raise ValidationError("director options must be a dict")
        ids = [s.id for s in self.shots]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate shot ids")
        if self.shots:
            self._shot_list(strict=False)  # validates option names loudly

    def _shot_list(self, strict: bool):
        from production.director import ShotList

        options = dict(self.options)
        for key in ("axis_a", "axis_b"):
            if key in options:
                options[key] = tuple(options[key])
        try:
            return ShotList([s.to_director_shot() for s in self.shots],
                            self.duration, strict=strict, **options)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def validate(self) -> list[str]:
        """Continuity errors ([] = clean).  Empty shot list is an
        error here, not a silent pass."""
        if not self.shots:
            return ["director has no shots"]
        return list(self._shot_list(strict=False).validate())

    def require_valid(self) -> None:
        errors = self.validate()
        if errors:
            raise ValidationError(
                f"invalid shot list ({len(errors)} problem(s)): "
                + "; ".join(errors))

    def continuity_report(self) -> dict[str, Any]:
        if not self.shots:
            return {"ok": False, "duration": self.duration, "shot_count": 0,
                    "errors": ["director has no shots"], "warnings": []}
        return self._shot_list(strict=False).continuity_report()

    def sample(self, time: float) -> dict[str, Any]:
        """Active shot + interpolated camera at film time ``time``."""
        if not self.shots:
            raise ValidationError("cannot sample a director with no shots")
        try:
            sample = self._shot_list(strict=False).sample(
                finite(time, "time"))
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        result = sample.as_dict()
        result["camera_position"] = list(result["camera_position"])
        result["target"] = list(result["target"])
        spec = next(s for s in self.shots if s.id == sample.shot.id)
        result["camera_id"] = spec.camera_id
        result["scene_id"] = spec.scene_id
        return result

    def cut_list(self) -> list[dict[str, Any]]:
        if not self.shots:
            return []
        return self._shot_list(strict=False).cut_list()

    def to_dict(self) -> dict[str, Any]:
        return {"shots": [s.to_dict() for s in self.shots],
                "duration": self.duration, "options": self.options}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Director":
        if not isinstance(data, dict):
            raise ValidationError("director must be an object")
        return cls(shots=[ShotSpec.from_dict(s) for s in data.get("shots", [])],
                   duration=data.get("duration", 4.0),
                   options=dict(data.get("options", {})))
