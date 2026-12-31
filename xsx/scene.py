"""Scene graph: typed nodes, hierarchy validation, world transforms."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import ValidationError, choice, finite, require_name, vec3

NODE_KINDS = ("group", "mesh", "character", "prop", "camera", "light",
              "empty", "audio", "curve", "volume")

Matrix4 = tuple[tuple[float, float, float, float], ...]
IDENTITY: Matrix4 = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0),
                     (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))


def _mat_mul(a: Matrix4, b: Matrix4) -> Matrix4:
    return tuple(
        tuple(sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4))
        for r in range(4))  # type: ignore[return-value]


@dataclass(frozen=True)
class Transform:
    """Local transform.  Rotation is XYZ Euler degrees; scale is
    per-axis and may not be zero (a zero scale collapses children
    irreversibly, so it is an authoring error here)."""

    location: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "location", vec3(self.location, "location"))
        object.__setattr__(self, "rotation_deg",
                           vec3(self.rotation_deg, "rotation_deg"))
        scale = vec3(self.scale, "scale")
        if any(component == 0.0 for component in scale):
            raise ValidationError("scale components must be non-zero")
        object.__setattr__(self, "scale", scale)

    def matrix(self) -> Matrix4:
        rx, ry, rz = (math.radians(v) for v in self.rotation_deg)
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        # R = Rz * Ry * Rx (XYZ intrinsic order, Blender default).
        rot: Matrix4 = (
            (cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx, 0.0),
            (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx, 0.0),
            (-sy, cy * sx, cy * cx, 0.0),
            (0.0, 0.0, 0.0, 1.0),
        )
        scaled = tuple(
            tuple(rot[r][c] * self.scale[c] if c < 3 else rot[r][c]
                  for c in range(4)) for r in range(4))
        return tuple(
            tuple(scaled[r][c] if c < 3 else self.location[r]
                  for c in range(4)) if r < 3 else scaled[r]
            for r in range(4))  # type: ignore[return-value]

    def to_dict(self) -> dict[str, Any]:
        return {"location": list(self.location),
                "rotation_deg": list(self.rotation_deg),
                "scale": list(self.scale)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transform":
        if not isinstance(data, dict):
            raise ValidationError("transform must be an object")
        unknown = set(data) - {"location", "rotation_deg", "scale"}
        if unknown:
            raise ValidationError(f"unknown transform field(s): {sorted(unknown)}")
        return cls(location=data.get("location", (0, 0, 0)),
                   rotation_deg=data.get("rotation_deg", (0, 0, 0)),
                   scale=data.get("scale", (1, 1, 1)))


@dataclass
class Node:
    """One scene-graph node.  References are ids resolved and
    cross-checked by :class:`~xsx.project.Project`."""

    id: str
    name: str = ""
    kind: str = "empty"
    parent_id: Optional[str] = None
    transform: Transform = field(default_factory=Transform)
    asset_id: Optional[str] = None
    character_id: Optional[str] = None
    material_id: Optional[str] = None
    camera_id: Optional[str] = None
    light_id: Optional[str] = None
    visible: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "node id")
        self.name = require_name(self.name or self.id, "node name")
        self.kind = choice(self.kind, "node kind", NODE_KINDS)
        if self.parent_id is not None:
            self.parent_id = require_name(self.parent_id, "parent_id")
            if self.parent_id == self.id:
                raise ValidationError(f"node {self.id!r} cannot parent itself")
        if not isinstance(self.transform, Transform):
            raise ValidationError("node transform must be a Transform")
        for field_name in ("asset_id", "character_id", "material_id",
                           "camera_id", "light_id"):
            value = getattr(self, field_name)
            if value is not None:
                setattr(self, field_name, require_name(value, field_name))
        if not isinstance(self.metadata, dict):
            raise ValidationError("node metadata must be a dict")

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind,
                "parent_id": self.parent_id,
                "transform": self.transform.to_dict(),
                "asset_id": self.asset_id,
                "character_id": self.character_id,
                "material_id": self.material_id,
                "camera_id": self.camera_id, "light_id": self.light_id,
                "visible": bool(self.visible), "metadata": self.metadata}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Node":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("node entry must be an object with an id")
        return cls(
            id=data["id"], name=data.get("name", ""), kind=data.get("kind", "empty"),
            parent_id=data.get("parent_id"),
            transform=Transform.from_dict(data.get("transform", {})),
            asset_id=data.get("asset_id"), character_id=data.get("character_id"),
            material_id=data.get("material_id"), camera_id=data.get("camera_id"),
            light_id=data.get("light_id"), visible=bool(data.get("visible", True)),
            metadata=dict(data.get("metadata", {})))


class SceneGraph:
    """Ordered node hierarchy with cycle-safe reparenting."""

    def __init__(self, nodes: Optional[list[Node]] = None) -> None:
        self._nodes: dict[str, Node] = {}
        for node in nodes or []:
            self.add(node)
        self.validate()

    def __len__(self) -> int:
        return len(self._nodes)

    def __contains__(self, node_id: str) -> bool:
        return node_id in self._nodes

    def __iter__(self):
        return iter(self._nodes.values())

    @property
    def nodes(self) -> list[Node]:
        return list(self._nodes.values())

    def get(self, node_id: str) -> Node:
        try:
            return self._nodes[node_id]
        except KeyError:
            raise ValidationError(f"unknown node {node_id!r}") from None

    def add(self, node: Node) -> Node:
        if not isinstance(node, Node):
            raise ValidationError("scene graph nodes must be Node objects")
        if node.id in self._nodes:
            raise ValidationError(f"duplicate node id {node.id!r}")
        if node.parent_id is not None and node.parent_id not in self._nodes:
            raise ValidationError(
                f"node {node.id!r} parent {node.parent_id!r} does not exist; "
                "add parents before children")
        self._nodes[node.id] = node
        return node

    def children(self, node_id: str) -> list[Node]:
        self.get(node_id)
        return [n for n in self._nodes.values() if n.parent_id == node_id]

    def roots(self) -> list[Node]:
        return [n for n in self._nodes.values() if n.parent_id is None]

    def ancestors(self, node_id: str) -> list[Node]:
        """Ancestors from immediate parent up to the root."""
        out: list[Node] = []
        seen = {node_id}
        current = self.get(node_id).parent_id
        while current is not None:
            if current in seen:
                raise ValidationError(f"scene graph cycle at node {current!r}")
            seen.add(current)
            node = self.get(current)
            out.append(node)
            current = node.parent_id
        return out

    def descendants(self, node_id: str) -> list[Node]:
        out: list[Node] = []
        queue = self.children(node_id)
        while queue:
            node = queue.pop(0)
            out.append(node)
            queue.extend(self.children(node.id))
        return out

    def set_parent(self, node_id: str, parent_id: Optional[str]) -> Node:
        node = self.get(node_id)
        if parent_id is not None:
            self.get(parent_id)
            if parent_id == node_id or parent_id in {
                    d.id for d in self.descendants(node_id)}:
                raise ValidationError(
                    f"parenting {node_id!r} under {parent_id!r} would "
                    "create a scene graph cycle")
        node.parent_id = parent_id
        self.validate()
        return node

    def remove(self, node_id: str, *, reparent_children: bool = True) -> Node:
        node = self.get(node_id)
        children = self.children(node_id)
        if children and not reparent_children:
            raise ValidationError(
                f"node {node_id!r} has children; pass "
                "reparent_children=True or remove them first")
        for child in children:
            child.parent_id = node.parent_id
        del self._nodes[node_id]
        self.validate()
        return node

    def validate(self) -> None:
        for node in self._nodes.values():
            if node.parent_id is not None and node.parent_id not in self._nodes:
                raise ValidationError(
                    f"node {node.id!r} parent {node.parent_id!r} is missing")
            self.ancestors(node.id)  # raises on cycle

    def world_matrix(self, node_id: str) -> Matrix4:
        chain = list(reversed(self.ancestors(node_id))) + [self.get(node_id)]
        matrix = IDENTITY
        for node in chain:
            matrix = _mat_mul(matrix, node.transform.matrix())
        return matrix

    def world_position(self, node_id: str) -> tuple[float, float, float]:
        matrix = self.world_matrix(node_id)
        return (matrix[0][3], matrix[1][3], matrix[2][3])

    def to_dict(self) -> dict[str, Any]:
        return {"nodes": [node.to_dict() for node in self._nodes.values()]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SceneGraph":
        if not isinstance(data, dict):
            raise ValidationError("scene graph must be an object")
        entries = data.get("nodes", [])
        if not isinstance(entries, list):
            raise ValidationError("scene graph nodes must be a list")
        nodes = [Node.from_dict(entry) for entry in entries]
        # Manifest order is authored order, but a hand-edited file may
        # list a child first; insert in dependency order instead of
        # failing, while still rejecting missing parents and cycles.
        graph = cls()
        pending = list(nodes)
        while pending:
            progressed = False
            for node in list(pending):
                if node.parent_id is None or node.parent_id in graph:
                    if node.id in graph:
                        raise ValidationError(f"duplicate node id {node.id!r}")
                    graph._nodes[node.id] = node
                    pending.remove(node)
                    progressed = True
            if not progressed:
                ids = sorted(n.id for n in pending)
                raise ValidationError(
                    f"scene graph has missing parents or a cycle among {ids}")
        # Restore authored order for deterministic re-serialization.
        graph._nodes = {node.id: graph._nodes[node.id] for node in nodes}
        graph.validate()
        return graph


@dataclass
class Scene:
    """A named scene: graph plus its default camera and duration."""

    name: str
    graph: SceneGraph = field(default_factory=SceneGraph)
    camera_id: Optional[str] = None
    duration: float = 4.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "scene name")
        if not isinstance(self.graph, SceneGraph):
            raise ValidationError("scene graph must be a SceneGraph")
        if self.camera_id is not None:
            self.camera_id = require_name(self.camera_id, "camera_id")
        self.duration = finite(self.duration, "scene duration")
        if self.duration <= 0:
            raise ValidationError("scene duration must be > 0")
        self.graph.validate()

    def add_node(self, node: Node) -> Node:
        return self.graph.add(node)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "graph": self.graph.to_dict(),
                "camera_id": self.camera_id, "duration": self.duration,
                "metadata": self.metadata}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Scene":
        if not isinstance(data, dict) or "name" not in data:
            raise ValidationError("scene entry must be an object with a name")
        return cls(name=data["name"],
                   graph=SceneGraph.from_dict(data.get("graph", {})),
                   camera_id=data.get("camera_id"),
                   duration=data.get("duration", 4.0),
                   metadata=dict(data.get("metadata", {})))
