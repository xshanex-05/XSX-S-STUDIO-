"""2D scene description: vector elements, rigged hierarchies and
frame-by-frame cel sequences.

Elements are resolution-independent vector shapes with a pivot and
optional parent (2D rigging: a forearm element parented to an upper
arm rotates around its pivot).  Timeline channels drive element
properties through ``bindings`` (property -> channel name), so the
same Motion/Timeline system animates 2D and 3D projects.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from .errors import (ValidationError, choice, color, finite,
                     non_negative, positive, require_name, unit_interval)

ELEMENT_KINDS = ("rect", "circle", "ellipse", "line", "polygon",
                 "path", "text", "image")
BINDABLE = ("x", "y", "rotation_deg", "scale_x", "scale_y", "opacity",
            "width", "height")


def _hex(value: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(c * 255):02x}" for c in value)


@dataclass
class Element2D:
    id: str
    kind: str = "rect"
    x: float = 0.0
    y: float = 0.0
    width: float = 100.0
    height: float = 100.0
    rotation_deg: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    pivot: tuple[float, float] = (0.5, 0.5)  # fraction of width/height
    parent_id: Optional[str] = None
    fill: Optional[tuple[float, float, float]] = (0.2, 0.4, 0.9)
    stroke: Optional[tuple[float, float, float]] = None
    stroke_width: float = 0.0
    opacity: float = 1.0
    corner_radius: float = 0.0
    points: tuple[tuple[float, float], ...] = ()
    path_data: str = ""
    text: str = ""
    font_size: float = 32.0
    asset_id: Optional[str] = None
    bindings: dict[str, str] = field(default_factory=dict)
    visible: bool = True
    z: int = 0

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "element id")
        self.kind = choice(self.kind, "element kind", ELEMENT_KINDS)
        for name in ("x", "y", "rotation_deg", "scale_x", "scale_y"):
            setattr(self, name, finite(getattr(self, name), name))
        self.width = non_negative(self.width, "width")
        self.height = non_negative(self.height, "height")
        # Zero width/height is a valid animated state (reveal bars,
        # scale-in elements); negative is rejected above.
        pivot = tuple(self.pivot)
        if len(pivot) != 2:
            raise ValidationError("pivot must be (x_fraction, y_fraction)")
        self.pivot = (finite(pivot[0], "pivot x"), finite(pivot[1], "pivot y"))
        if self.parent_id is not None:
            self.parent_id = require_name(self.parent_id, "parent_id")
            if self.parent_id == self.id:
                raise ValidationError("element cannot parent itself")
        if self.fill is not None:
            self.fill = color(self.fill, "fill")
        if self.stroke is not None:
            self.stroke = color(self.stroke, "stroke")
        self.stroke_width = non_negative(self.stroke_width, "stroke_width")
        self.opacity = unit_interval(self.opacity, "opacity")
        self.corner_radius = non_negative(self.corner_radius, "corner_radius")
        points = []
        for point in self.points:
            pair = tuple(point)
            if len(pair) != 2:
                raise ValidationError("points must be (x, y) pairs")
            points.append((finite(pair[0], "point x"),
                           finite(pair[1], "point y")))
        self.points = tuple(points)
        if self.kind in ("line", "polygon") and len(self.points) < 2:
            raise ValidationError(f"{self.kind} element needs >= 2 points")
        if self.kind == "path" and not self.path_data.strip():
            raise ValidationError("path element needs path_data")
        if self.kind == "text" and not self.text:
            raise ValidationError("text element needs text")
        if self.kind == "image" and not self.asset_id:
            raise ValidationError("image element needs an asset_id")
        self.font_size = positive(self.font_size, "font_size")
        if self.asset_id is not None:
            self.asset_id = require_name(self.asset_id, "asset_id")
        cleaned = {}
        for prop, channel in self.bindings.items():
            if prop not in BINDABLE:
                raise ValidationError(
                    f"cannot bind property {prop!r}; bindable: {BINDABLE}")
            cleaned[prop] = require_name(channel, "binding channel")
        self.bindings = cleaned
        if isinstance(self.z, bool) or not isinstance(self.z, int):
            raise ValidationError("z must be an int")

    def resolved(self, pose: Mapping[str, Any]) -> "Element2D":
        """A copy with bound properties taken from a sampled pose.
        A binding whose channel is absent from the pose is an
        error: silently keeping the static value would hide a
        broken rig."""
        values: dict[str, Any] = {}
        for prop, channel in self.bindings.items():
            if channel not in pose:
                raise ValidationError(
                    f"element {self.id!r} binds {prop} to channel "
                    f"{channel!r}, which the sampled pose does not contain")
            value = pose[channel]
            if isinstance(value, tuple):
                raise ValidationError(
                    f"channel {channel!r} is a tuple; 2D bindings need scalars")
            values[prop] = finite(value, channel)
        data = self.to_dict()
        data.update(values)
        return Element2D.from_dict(data)

    def fill_hex(self) -> str:
        return _hex(self.fill) if self.fill else "none"

    def stroke_hex(self) -> str:
        return _hex(self.stroke) if self.stroke else "none"

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "x": self.x, "y": self.y,
                "width": self.width, "height": self.height,
                "rotation_deg": self.rotation_deg, "scale_x": self.scale_x,
                "scale_y": self.scale_y, "pivot": list(self.pivot),
                "parent_id": self.parent_id,
                "fill": list(self.fill) if self.fill else None,
                "stroke": list(self.stroke) if self.stroke else None,
                "stroke_width": self.stroke_width, "opacity": self.opacity,
                "corner_radius": self.corner_radius,
                "points": [list(p) for p in self.points],
                "path_data": self.path_data, "text": self.text,
                "font_size": self.font_size, "asset_id": self.asset_id,
                "bindings": dict(self.bindings),
                "visible": bool(self.visible), "z": self.z}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Element2D":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("element entry must be an object with an id")
        return cls(
            id=data["id"], kind=data.get("kind", "rect"),
            x=data.get("x", 0.0), y=data.get("y", 0.0),
            width=data.get("width", 100.0), height=data.get("height", 100.0),
            rotation_deg=data.get("rotation_deg", 0.0),
            scale_x=data.get("scale_x", 1.0), scale_y=data.get("scale_y", 1.0),
            pivot=tuple(data.get("pivot", (0.5, 0.5))),
            parent_id=data.get("parent_id"), fill=data.get("fill"),
            stroke=data.get("stroke"),
            stroke_width=data.get("stroke_width", 0.0),
            opacity=data.get("opacity", 1.0),
            corner_radius=data.get("corner_radius", 0.0),
            points=tuple(tuple(p) for p in data.get("points", ())),
            path_data=data.get("path_data", ""), text=data.get("text", ""),
            font_size=data.get("font_size", 32.0),
            asset_id=data.get("asset_id"),
            bindings=dict(data.get("bindings", {})),
            visible=bool(data.get("visible", True)), z=data.get("z", 0))


@dataclass
class CelSequence:
    """Frame-by-frame animation: an ordered list of image asset ids
    shown at a pose rate with holds (on twos = hold 2)."""

    id: str
    asset_ids: tuple[str, ...]
    pose_fps: float = 12.0
    hold: int = 1
    loop: bool = True
    x: float = 0.0
    y: float = 0.0
    width: float = 100.0
    height: float = 100.0

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "cel sequence id")
        self.asset_ids = tuple(require_name(a, "asset id")
                               for a in self.asset_ids)
        if not self.asset_ids:
            raise ValidationError("cel sequence needs at least one frame asset")
        self.pose_fps = positive(self.pose_fps, "pose_fps")
        if isinstance(self.hold, bool) or not isinstance(self.hold, int) \
                or self.hold < 1:
            raise ValidationError("hold must be an int >= 1")
        for name in ("x", "y"):
            setattr(self, name, finite(getattr(self, name), name))
        self.width = positive(self.width, "width")
        self.height = positive(self.height, "height")

    @property
    def duration(self) -> float:
        return len(self.asset_ids) * self.hold / self.pose_fps

    def asset_at(self, time: float) -> str:
        time = finite(time, "time")
        if time < 0:
            raise ValidationError("time must be >= 0")
        index = int(time * self.pose_fps) // self.hold
        if self.loop:
            index %= len(self.asset_ids)
        else:
            index = min(index, len(self.asset_ids) - 1)
        return self.asset_ids[index]

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "asset_ids": list(self.asset_ids),
                "pose_fps": self.pose_fps, "hold": self.hold,
                "loop": bool(self.loop), "x": self.x, "y": self.y,
                "width": self.width, "height": self.height}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CelSequence":
        return cls(id=data["id"], asset_ids=tuple(data["asset_ids"]),
                   pose_fps=data.get("pose_fps", 12.0),
                   hold=data.get("hold", 1), loop=bool(data.get("loop", True)),
                   x=data.get("x", 0.0), y=data.get("y", 0.0),
                   width=data.get("width", 100.0),
                   height=data.get("height", 100.0))


@dataclass
class Canvas2D:
    width: int = 1080
    height: int = 1080
    background: Optional[tuple[float, float, float]] = (1.0, 1.0, 1.0)
    elements: list[Element2D] = field(default_factory=list)
    cels: list[CelSequence] = field(default_factory=list)

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"canvas {name} must be a positive int")
        if self.background is not None:
            self.background = color(self.background, "background")
        ids = [e.id for e in self.elements]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate 2D element ids")
        known = set(ids)
        parent_of = {e.id: e.parent_id for e in self.elements}
        for element in self.elements:
            if element.parent_id is not None \
                    and element.parent_id not in known:
                raise ValidationError(
                    f"element {element.id!r} parent "
                    f"{element.parent_id!r} is missing")
            seen, current = set(), element.id
            while current is not None:
                if current in seen:
                    raise ValidationError(f"2D element cycle at {current!r}")
                seen.add(current)
                current = parent_of[current]
        cel_ids = [c.id for c in self.cels]
        if len(set(cel_ids)) != len(cel_ids):
            raise ValidationError("duplicate cel sequence ids")

    def element(self, element_id: str) -> Element2D:
        for element in self.elements:
            if element.id == element_id:
                return element
        raise ValidationError(f"unknown 2D element {element_id!r}")

    def ordered_elements(self) -> list[Element2D]:
        """Paint order: parents before children, then z, then
        authored order (stable)."""
        depth: dict[str, int] = {}

        def depth_of(element: Element2D) -> int:
            if element.id not in depth:
                depth[element.id] = 0 if element.parent_id is None else \
                    depth_of(self.element(element.parent_id)) + 1
            return depth[element.id]

        return [e for _, e in sorted(
            enumerate(self.elements),
            key=lambda pair: (depth_of(pair[1]), pair[1].z, pair[0]))]

    def to_dict(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height,
                "background": list(self.background) if self.background else None,
                "elements": [e.to_dict() for e in self.elements],
                "cels": [c.to_dict() for c in self.cels]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Canvas2D":
        if not isinstance(data, dict):
            raise ValidationError("canvas must be an object")
        return cls(width=data.get("width", 1080),
                   height=data.get("height", 1080),
                   background=data.get("background"),
                   elements=[Element2D.from_dict(e)
                             for e in data.get("elements", [])],
                   cels=[CelSequence.from_dict(c)
                         for c in data.get("cels", [])])
