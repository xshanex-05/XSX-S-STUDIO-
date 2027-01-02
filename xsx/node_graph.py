"""Typed, deterministic node graph for XSX Studio (additive v1 module).

A small dataflow engine that sits beside the existing scene/motion
graphs: nodes have typed sockets, connections are validated at connect
time (existence, direction, type compatibility, single-input rule,
cycle freedom), evaluation is topological with a stable order, results
are cached by content hash, and editing a node invalidates exactly its
downstream cone.  Built-in node families (animation, scene, effects,
production) evaluate to real values, so a graph can drive a pose, a
shot description, an effect stack, or an export plan without any
backend.  Pure Python, no Blender, no network, no wall-clock input to
values (profiling timings are reported but never feed evaluation).

Serialization is versioned (``GRAPH_SCHEMA_VERSION``); ``from_dict``
migrates v1 graphs (``kind``/``props``/``links``) forward and refuses
future versions loudly instead of guessing.
"""
from __future__ import annotations

import copy
import hashlib
import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

from .errors import ValidationError, canonical_json, finite, jsonable, require_name

GRAPH_SCHEMA_VERSION = 2

# Socket types.  Compatibility: exact match, int -> float promotion,
# and "any" on either side.  Everything else is a loud connect error.
SOCKET_TYPES = ("float", "int", "bool", "string", "vec2", "vec3",
                "color", "pose", "scene", "effect", "settings", "any")

FAMILIES = ("animation", "scene", "effects", "production", "utility")

# Legacy (v1) type ids and parameter names, applied during migration.
TYPE_ALIASES = {
    "anim.ease": "animation.ease",
    "anim.blend": "animation.blend_pose",
    "anim.curve": "animation.keyframe_curve",
    "fx.grade": "effects.color_grade",
    "prod.render": "production.render_settings",
}
PARAM_RENAMES = {
    "animation.ease": {"amount": "strength"},
    "effects.color_grade": {"gain": "exposure"},
    "production.render_settings": {"res_x": "width", "res_y": "height"},
}


class NodeGraphError(ValidationError):
    """Graph structure or evaluation failure; message names the node."""


def types_compatible(source: str, target: str) -> bool:
    if source == target or source == "any" or target == "any":
        return True
    return source == "int" and target == "float"


def _check_value(value: Any, socket_type: str, field_name: str) -> Any:
    """Validate (and normalize) a value against a socket type."""
    if socket_type == "any":
        return value
    if socket_type == "float":
        return finite(value, field_name)
    if socket_type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise NodeGraphError(f"{field_name} must be an int, got {value!r}")
        return value
    if socket_type == "bool":
        if not isinstance(value, bool):
            raise NodeGraphError(f"{field_name} must be a bool, got {value!r}")
        return value
    if socket_type == "string":
        if not isinstance(value, str):
            raise NodeGraphError(f"{field_name} must be a string, got {value!r}")
        return value
    if socket_type in ("vec2", "vec3", "color"):
        n = 2 if socket_type == "vec2" else 3
        if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
            raise NodeGraphError(f"{field_name} must be a {n}-tuple of numbers")
        items = tuple(value)
        if len(items) != n:
            raise NodeGraphError(
                f"{field_name} must have {n} components, got {len(items)}")
        out = tuple(finite(v, f"{field_name}[{i}]") for i, v in enumerate(items))
        if socket_type == "color" and any(not 0.0 <= c <= 1.0 for c in out):
            raise NodeGraphError(f"{field_name} color components must be in 0..1")
        return out
    if socket_type == "pose":
        if not isinstance(value, Mapping):
            raise NodeGraphError(f"{field_name} must be a pose mapping channel->float")
        return {str(k): finite(v, f"{field_name}[{k!r}]")
                for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if socket_type in ("scene", "effect", "settings"):
        if not isinstance(value, Mapping):
            raise NodeGraphError(f"{field_name} must be a {socket_type} mapping")
        return copy.deepcopy(dict(value))
    raise NodeGraphError(f"unknown socket type {socket_type!r}")


@dataclass(frozen=True)
class SocketDef:
    name: str
    type: str
    default: Any = None
    required: bool = False
    multi: bool = False  # input may take several connections (list value)

    def __post_init__(self) -> None:
        require_name(self.name, "socket name")
        if self.type not in SOCKET_TYPES:
            raise NodeGraphError(
                f"socket {self.name!r} type must be one of {SOCKET_TYPES}, "
                f"got {self.type!r}")
        if self.default is not None:
            _check_value(self.default, self.type, f"socket {self.name!r} default")


@dataclass(frozen=True)
class EvalContext:
    """Deterministic evaluation inputs (never the wall clock)."""
    frame: int = 0
    time: float = 0.0
    fps: float = 24.0
    seed: int = 0

    def __post_init__(self) -> None:
        if isinstance(self.frame, bool) or not isinstance(self.frame, int):
            raise NodeGraphError("context frame must be an int")
        finite(self.time, "context time")
        if finite(self.fps, "context fps") <= 0:
            raise NodeGraphError("context fps must be > 0")


# evaluate(inputs, params, context) -> {output_socket: value}
EvaluateFn = Callable[[dict, dict, EvalContext], Mapping[str, Any]]


@dataclass(frozen=True)
class NodeTypeDef:
    type_id: str
    family: str
    inputs: tuple[SocketDef, ...]
    outputs: tuple[SocketDef, ...]
    evaluate: EvaluateFn
    params: Mapping[str, Any] = field(default_factory=dict)
    version: int = 1
    uses_context: bool = False  # cache key must include the context
    description: str = ""

    def __post_init__(self) -> None:
        require_name(self.type_id, "node type_id")
        if self.family not in FAMILIES:
            raise NodeGraphError(
                f"node {self.type_id!r} family must be one of {FAMILIES}")
        for label, sockets in (("input", self.inputs), ("output", self.outputs)):
            names = [s.name for s in sockets]
            if len(names) != len(set(names)):
                raise NodeGraphError(
                    f"node {self.type_id!r} has duplicate {label} socket names")

    def input_socket(self, name: str) -> Optional[SocketDef]:
        return next((s for s in self.inputs if s.name == name), None)

    def output_socket(self, name: str) -> Optional[SocketDef]:
        return next((s for s in self.outputs if s.name == name), None)


class NodeRegistry:
    """Registry of node types; built-ins plus user-registered types."""

    def __init__(self, with_builtins: bool = True) -> None:
        self._types: dict[str, NodeTypeDef] = {}
        if with_builtins:
            for definition in builtin_node_types():
                self.register(definition)

    def register(self, definition: NodeTypeDef, replace: bool = False) -> NodeTypeDef:
        if definition.type_id in self._types and not replace:
            raise NodeGraphError(
                f"node type {definition.type_id!r} is already registered")
        self._types[definition.type_id] = definition
        return definition

    def get(self, type_id: str) -> NodeTypeDef:
        type_id = TYPE_ALIASES.get(type_id, type_id)
        try:
            return self._types[type_id]
        except KeyError:
            raise NodeGraphError(f"unknown node type {type_id!r}") from None

    def has(self, type_id: str) -> bool:
        return TYPE_ALIASES.get(type_id, type_id) in self._types

    def type_ids(self, family: Optional[str] = None) -> tuple[str, ...]:
        return tuple(sorted(
            t for t, d in self._types.items()
            if family is None or d.family == family))

    def families(self) -> tuple[str, ...]:
        return tuple(sorted({d.family for d in self._types.values()}))


@dataclass
class NodeInstance:
    node_id: str
    type_id: str
    params: dict[str, Any] = field(default_factory=dict)
    position: tuple[float, float] = (0.0, 0.0)
    group_id: Optional[str] = None
    muted: bool = False  # bypass: first same-typed input passes through

    def __post_init__(self) -> None:
        require_name(self.node_id, "node_id")
        require_name(self.type_id, "type_id")
        self.type_id = TYPE_ALIASES.get(self.type_id, self.type_id)
        if not isinstance(self.params, dict):
            raise NodeGraphError(f"node {self.node_id!r} params must be a dict")
        pos = tuple(self.position)
        if len(pos) != 2:
            raise NodeGraphError(f"node {self.node_id!r} position must be (x, y)")
        self.position = (finite(pos[0], "position x"), finite(pos[1], "position y"))


@dataclass(frozen=True)
class Connection:
    from_node: str
    from_socket: str
    to_node: str
    to_socket: str

    def to_dict(self) -> dict[str, str]:
        return {"from_node": self.from_node, "from_socket": self.from_socket,
                "to_node": self.to_node, "to_socket": self.to_socket}


@dataclass
class NodeGroup:
    group_id: str
    name: str
    node_ids: list[str] = field(default_factory=list)
    collapsed: bool = False

    def __post_init__(self) -> None:
        require_name(self.group_id, "group_id")
        require_name(self.name, "group name")


@dataclass(frozen=True)
class GraphIssue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    node_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {"severity": self.severity, "code": self.code,
                "message": self.message, "node_id": self.node_id}


@dataclass(frozen=True)
class NodeProfile:
    node_id: str
    type_id: str
    milliseconds: float
    cached: bool

    def to_dict(self) -> dict[str, Any]:
        return {"node_id": self.node_id, "type_id": self.type_id,
                "milliseconds": self.milliseconds, "cached": self.cached}


@dataclass
class EvalResult:
    outputs: dict[str, dict[str, Any]]  # node_id -> {socket: value}
    order: tuple[str, ...]
    profile: tuple[NodeProfile, ...]
    cache_hits: int
    cache_misses: int

    def output(self, node_id: str, socket: str) -> Any:
        try:
            return self.outputs[node_id][socket]
        except KeyError:
            raise NodeGraphError(
                f"no evaluated output {node_id!r}.{socket!r}") from None

    @property
    def total_milliseconds(self) -> float:
        return sum(p.milliseconds for p in self.profile)

    def slowest(self, count: int = 5) -> tuple[NodeProfile, ...]:
        return tuple(sorted(self.profile, key=lambda p: -p.milliseconds)[:count])

    def profile_dict(self) -> dict[str, Any]:
        return {"total_milliseconds": self.total_milliseconds,
                "cache_hits": self.cache_hits, "cache_misses": self.cache_misses,
                "nodes": [p.to_dict() for p in self.profile]}


def _content_key(payload: Any) -> str:
    return hashlib.sha256(
        canonical_json(jsonable(payload)).encode("utf-8")).hexdigest()


class NodeGraph:
    """A typed dataflow graph with caching and downstream invalidation."""

    def __init__(self, name: str = "graph",
                 registry: Optional[NodeRegistry] = None) -> None:
        self.name = require_name(name, "graph name")
        self.registry = registry or NodeRegistry()
        self.nodes: dict[str, NodeInstance] = {}
        self.connections: list[Connection] = []
        self.groups: dict[str, NodeGroup] = {}
        self._cache: dict[str, tuple[str, dict[str, Any]]] = {}
        self._eval_counts: dict[str, int] = {}
        self._auto_id = 0

    # -- construction -------------------------------------------------
    def add_node(self, type_id: str, node_id: Optional[str] = None,
                 params: Optional[Mapping[str, Any]] = None,
                 position: Sequence[float] = (0.0, 0.0),
                 group_id: Optional[str] = None) -> NodeInstance:
        definition = self.registry.get(type_id)
        if node_id is None:
            while True:
                self._auto_id += 1
                node_id = f"{definition.type_id.split('.')[-1]}_{self._auto_id}"
                if node_id not in self.nodes:
                    break
        if node_id in self.nodes:
            raise NodeGraphError(f"node id {node_id!r} already exists")
        merged = copy.deepcopy(dict(definition.params))
        for key, value in (params or {}).items():
            if key not in definition.params:
                raise NodeGraphError(
                    f"node {node_id!r} ({definition.type_id}) has no param "
                    f"{key!r}; known: {sorted(definition.params)}")
            merged[key] = copy.deepcopy(value)
        node = NodeInstance(node_id=node_id, type_id=definition.type_id,
                            params=merged,
                            position=(position[0], position[1]))
        self.nodes[node_id] = node
        if group_id is not None:
            self.add_to_group(group_id, node_id)
        return node

    def remove_node(self, node_id: str) -> NodeInstance:
        node = self._node(node_id)
        downstream = self.downstream(node_id)
        self.connections = [c for c in self.connections
                            if c.from_node != node_id and c.to_node != node_id]
        if node.group_id and node.group_id in self.groups:
            self.groups[node.group_id].node_ids.remove(node_id)
        del self.nodes[node_id]
        self._invalidate(downstream | {node_id})
        return node

    def _node(self, node_id: str) -> NodeInstance:
        try:
            return self.nodes[node_id]
        except KeyError:
            raise NodeGraphError(f"unknown node {node_id!r}") from None

    def connect(self, from_node: str, from_socket: str,
                to_node: str, to_socket: str) -> Connection:
        src, dst = self._node(from_node), self._node(to_node)
        if from_node == to_node:
            raise NodeGraphError(f"node {from_node!r} cannot connect to itself")
        out_sock = self.registry.get(src.type_id).output_socket(from_socket)
        if out_sock is None:
            raise NodeGraphError(
                f"node {from_node!r} ({src.type_id}) has no output "
                f"socket {from_socket!r}")
        in_sock = self.registry.get(dst.type_id).input_socket(to_socket)
        if in_sock is None:
            raise NodeGraphError(
                f"node {to_node!r} ({dst.type_id}) has no input "
                f"socket {to_socket!r}")
        if not types_compatible(out_sock.type, in_sock.type):
            raise NodeGraphError(
                f"type mismatch: {from_node}.{from_socket} is {out_sock.type} "
                f"but {to_node}.{to_socket} expects {in_sock.type}")
        conn = Connection(from_node, from_socket, to_node, to_socket)
        if conn in self.connections:
            raise NodeGraphError(f"connection {conn} already exists")
        if not in_sock.multi and any(
                c.to_node == to_node and c.to_socket == to_socket
                for c in self.connections):
            raise NodeGraphError(
                f"input {to_node}.{to_socket} is already connected "
                "(socket is not multi)")
        cycle = self._path_between(to_node, from_node)
        if cycle is not None:
            raise NodeGraphError(
                "connection would create a cycle: "
                + " -> ".join([from_node, *cycle]))
        self.connections.append(conn)
        self._invalidate({to_node} | self.downstream(to_node))
        return conn

    def disconnect(self, from_node: str, from_socket: str,
                   to_node: str, to_socket: str) -> Connection:
        conn = Connection(from_node, from_socket, to_node, to_socket)
        if conn not in self.connections:
            raise NodeGraphError(f"no such connection {conn}")
        self.connections.remove(conn)
        self._invalidate({to_node} | self.downstream(to_node))
        return conn

    def set_param(self, node_id: str, key: str, value: Any) -> None:
        node = self._node(node_id)
        definition = self.registry.get(node.type_id)
        if key not in definition.params:
            raise NodeGraphError(
                f"node {node_id!r} ({node.type_id}) has no param {key!r}")
        if node.params.get(key) == value:
            return  # no-op edit keeps the cache warm
        node.params[key] = copy.deepcopy(value)
        self._invalidate({node_id} | self.downstream(node_id))

    def set_muted(self, node_id: str, muted: bool) -> None:
        node = self._node(node_id)
        if node.muted != muted:
            node.muted = muted
            self._invalidate({node_id} | self.downstream(node_id))

    # -- topology -----------------------------------------------------
    def downstream(self, node_id: str) -> set[str]:
        seen: set[str] = set()
        stack = [node_id]
        while stack:
            current = stack.pop()
            for c in self.connections:
                if c.from_node == current and c.to_node not in seen:
                    seen.add(c.to_node)
                    stack.append(c.to_node)
        seen.discard(node_id)
        return seen

    def upstream(self, node_id: str) -> set[str]:
        seen: set[str] = set()
        stack = [node_id]
        while stack:
            current = stack.pop()
            for c in self.connections:
                if c.to_node == current and c.from_node not in seen:
                    seen.add(c.from_node)
                    stack.append(c.from_node)
        seen.discard(node_id)
        return seen

    def _path_between(self, start: str, goal: str) -> Optional[list[str]]:
        """Deterministic DFS path start -> ... -> goal, or None."""
        visited: set[str] = set()

        def visit(node: str, path: list[str]) -> Optional[list[str]]:
            if node == goal:
                return path
            visited.add(node)
            for c in sorted((c for c in self.connections
                             if c.from_node == node),
                            key=lambda c: (c.to_node, c.to_socket)):
                if c.to_node not in visited:
                    found = visit(c.to_node, [*path, c.to_node])
                    if found is not None:
                        return found
            return None

        return visit(start, [start])

    def find_cycle(self) -> Optional[list[str]]:
        """Return one cycle as a node path (first == last), or None.

        connect() prevents cycles, but a hand-edited file loaded with
        validation deferred can contain one; validate() reports it.
        """
        color: dict[str, int] = {}  # 0 unvisited implicit, 1 stack, 2 done
        stack: list[str] = []

        def visit(node: str) -> Optional[list[str]]:
            color[node] = 1
            stack.append(node)
            for c in sorted((c for c in self.connections
                             if c.from_node == node), key=lambda c: c.to_node):
                nxt = c.to_node
                if nxt not in self.nodes:
                    continue
                if color.get(nxt) == 1:
                    return [*stack[stack.index(nxt):], nxt]
                if color.get(nxt, 0) == 0:
                    found = visit(nxt)
                    if found is not None:
                        return found
            stack.pop()
            color[node] = 2
            return None

        for node_id in sorted(self.nodes):
            if color.get(node_id, 0) == 0:
                found = visit(node_id)
                if found is not None:
                    return found
        return None

    def topological_order(self, targets: Optional[Iterable[str]] = None) -> tuple[str, ...]:
        """Kahn's algorithm with sorted ready set: stable across runs."""
        if targets is None:
            wanted = set(self.nodes)
        else:
            wanted = set()
            for target in targets:
                self._node(target)
                wanted.add(target)
                wanted |= self.upstream(target)
        indegree = {n: 0 for n in wanted}
        for c in self.connections:
            if c.from_node in wanted and c.to_node in wanted:
                indegree[c.to_node] += 1
        ready = sorted(n for n, d in indegree.items() if d == 0)
        order: list[str] = []
        while ready:
            node = ready.pop(0)
            order.append(node)
            for c in sorted((c for c in self.connections
                             if c.from_node == node and c.to_node in wanted),
                            key=lambda c: c.to_node):
                indegree[c.to_node] -= 1
                if indegree[c.to_node] == 0:
                    ready.append(c.to_node)
                    ready.sort()
        if len(order) != len(wanted):
            cycle = self.find_cycle()
            raise NodeGraphError(
                "graph contains a cycle: "
                + (" -> ".join(cycle) if cycle else "unresolved nodes"))
        return tuple(order)

    # -- validation ---------------------------------------------------
    def validate(self) -> list[GraphIssue]:
        issues: list[GraphIssue] = []
        for node in self.nodes.values():
            if not self.registry.has(node.type_id):
                issues.append(GraphIssue(
                    "error", "unknown_type",
                    f"node {node.node_id!r} has unknown type {node.type_id!r}",
                    node.node_id))
                continue
            definition = self.registry.get(node.type_id)
            for key in node.params:
                if key not in definition.params:
                    issues.append(GraphIssue(
                        "error", "unknown_param",
                        f"node {node.node_id!r} has unknown param {key!r}",
                        node.node_id))
            connected = {c.to_socket for c in self.connections
                         if c.to_node == node.node_id}
            for sock in definition.inputs:
                if sock.required and sock.name not in connected \
                        and sock.default is None:
                    issues.append(GraphIssue(
                        "error", "missing_input",
                        f"node {node.node_id!r} required input "
                        f"{sock.name!r} is not connected", node.node_id))
                elif sock.name not in connected and sock.default is None \
                        and not sock.required:
                    issues.append(GraphIssue(
                        "warning", "unconnected_input",
                        f"node {node.node_id!r} input {sock.name!r} is "
                        "unconnected and has no default (evaluates as None)",
                        node.node_id))
        seen_inputs: set[tuple[str, str]] = set()
        for c in self.connections:
            if c.from_node not in self.nodes or c.to_node not in self.nodes:
                issues.append(GraphIssue(
                    "error", "dangling_connection",
                    f"connection {c} references a missing node"))
                continue
            src_def = self.registry.get(self.nodes[c.from_node].type_id) \
                if self.registry.has(self.nodes[c.from_node].type_id) else None
            dst_def = self.registry.get(self.nodes[c.to_node].type_id) \
                if self.registry.has(self.nodes[c.to_node].type_id) else None
            if src_def is None or dst_def is None:
                continue
            out_sock = src_def.output_socket(c.from_socket)
            in_sock = dst_def.input_socket(c.to_socket)
            if out_sock is None or in_sock is None:
                issues.append(GraphIssue(
                    "error", "unknown_socket",
                    f"connection {c} references a missing socket", c.to_node))
                continue
            if not types_compatible(out_sock.type, in_sock.type):
                issues.append(GraphIssue(
                    "error", "type_mismatch",
                    f"{c.from_node}.{c.from_socket} ({out_sock.type}) -> "
                    f"{c.to_node}.{c.to_socket} ({in_sock.type})", c.to_node))
            if not in_sock.multi:
                key = (c.to_node, c.to_socket)
                if key in seen_inputs:
                    issues.append(GraphIssue(
                        "error", "duplicate_input",
                        f"input {c.to_node}.{c.to_socket} has several "
                        "connections but is not multi", c.to_node))
                seen_inputs.add(key)
        cycle = self.find_cycle()
        if cycle is not None:
            issues.append(GraphIssue(
                "error", "cycle", "cycle: " + " -> ".join(cycle), cycle[0]))
        for group in self.groups.values():
            for node_id in group.node_ids:
                if node_id not in self.nodes:
                    issues.append(GraphIssue(
                        "error", "group_missing_node",
                        f"group {group.group_id!r} lists missing node "
                        f"{node_id!r}"))
                elif self.nodes[node_id].group_id != group.group_id:
                    issues.append(GraphIssue(
                        "error", "group_mismatch",
                        f"node {node_id!r} group_id disagrees with group "
                        f"{group.group_id!r}", node_id))
        return issues

    def is_valid(self) -> bool:
        return not any(i.severity == "error" for i in self.validate())

    # -- groups -------------------------------------------------------
    def create_group(self, group_id: str, name: str,
                     node_ids: Iterable[str] = ()) -> NodeGroup:
        if group_id in self.groups:
            raise NodeGraphError(f"group id {group_id!r} already exists")
        group = NodeGroup(group_id=group_id, name=name)
        self.groups[group_id] = group
        for node_id in node_ids:
            self.add_to_group(group_id, node_id)
        return group

    def add_to_group(self, group_id: str, node_id: str) -> None:
        if group_id not in self.groups:
            raise NodeGraphError(f"unknown group {group_id!r}")
        node = self._node(node_id)
        if node.group_id is not None and node.group_id != group_id:
            raise NodeGraphError(
                f"node {node_id!r} already belongs to group "
                f"{node.group_id!r}; remove it first")
        if node_id not in self.groups[group_id].node_ids:
            self.groups[group_id].node_ids.append(node_id)
            self.groups[group_id].node_ids.sort()
        node.group_id = group_id

    def remove_from_group(self, node_id: str) -> None:
        node = self._node(node_id)
        if node.group_id and node.group_id in self.groups:
            self.groups[node.group_id].node_ids.remove(node_id)
        node.group_id = None

    def dissolve_group(self, group_id: str) -> NodeGroup:
        if group_id not in self.groups:
            raise NodeGraphError(f"unknown group {group_id!r}")
        group = self.groups.pop(group_id)
        for node_id in group.node_ids:
            if node_id in self.nodes:
                self.nodes[node_id].group_id = None
        return group

    def group_bounds(self, group_id: str) -> Optional[tuple[float, float, float, float]]:
        if group_id not in self.groups:
            raise NodeGraphError(f"unknown group {group_id!r}")
        points = [self.nodes[n].position
                  for n in self.groups[group_id].node_ids if n in self.nodes]
        if not points:
            return None
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return (min(xs), min(ys), max(xs), max(ys))

    # -- evaluation ---------------------------------------------------
    def _invalidate(self, node_ids: Iterable[str]) -> None:
        for node_id in node_ids:
            self._cache.pop(node_id, None)

    def clear_cache(self) -> None:
        self._cache.clear()

    def eval_count(self, node_id: str) -> int:
        return self._eval_counts.get(node_id, 0)

    def evaluate(self, targets: Optional[Iterable[str]] = None,
                 context: Optional[EvalContext] = None,
                 use_cache: bool = True) -> EvalResult:
        context = context or EvalContext()
        errors = [i for i in self.validate() if i.severity == "error"]
        if errors:
            raise NodeGraphError(
                "graph is invalid: " + "; ".join(i.message for i in errors))
        order = self.topological_order(targets)
        outputs: dict[str, dict[str, Any]] = {}
        profile: list[NodeProfile] = []
        hits = misses = 0
        for node_id in order:
            node = self.nodes[node_id]
            definition = self.registry.get(node.type_id)
            inputs: dict[str, Any] = {}
            for sock in definition.inputs:
                incoming = [c for c in self.connections
                            if c.to_node == node_id and c.to_socket == sock.name]
                incoming.sort(key=lambda c: (c.from_node, c.from_socket))
                if sock.multi:
                    inputs[sock.name] = [
                        outputs[c.from_node][c.from_socket] for c in incoming]
                elif incoming:
                    c = incoming[0]
                    value = outputs[c.from_node][c.from_socket]
                    if sock.type == "float" and isinstance(value, int) \
                            and not isinstance(value, bool):
                        value = float(value)
                    inputs[sock.name] = _check_value(
                        value, sock.type, f"{node_id}.{sock.name}")
                elif sock.default is not None:
                    inputs[sock.name] = copy.deepcopy(sock.default)
                else:
                    inputs[sock.name] = None
            key_payload: dict[str, Any] = {
                "type": node.type_id, "version": definition.version,
                "params": node.params, "inputs": inputs, "muted": node.muted}
            if definition.uses_context:
                key_payload["context"] = {
                    "frame": context.frame, "time": context.time,
                    "fps": context.fps, "seed": context.seed}
            key = _content_key(key_payload)
            cached = self._cache.get(node_id)
            if use_cache and cached is not None and cached[0] == key:
                outputs[node_id] = copy.deepcopy(cached[1])
                hits += 1
                profile.append(NodeProfile(node_id, node.type_id, 0.0, True))
                continue
            start = time.perf_counter()
            if node.muted:
                result = self._bypass(node, definition, inputs)
            else:
                raw = definition.evaluate(
                    copy.deepcopy(inputs), copy.deepcopy(node.params), context)
                result = {}
                for sock in definition.outputs:
                    if sock.name not in raw:
                        raise NodeGraphError(
                            f"node {node_id!r} ({node.type_id}) did not "
                            f"produce output {sock.name!r}")
                    result[sock.name] = _check_value(
                        raw[sock.name], sock.type, f"{node_id}.{sock.name}")
            elapsed = (time.perf_counter() - start) * 1000.0
            self._eval_counts[node_id] = self._eval_counts.get(node_id, 0) + 1
            misses += 1
            outputs[node_id] = result
            if use_cache:
                self._cache[node_id] = (key, copy.deepcopy(result))
            profile.append(NodeProfile(node_id, node.type_id, elapsed, False))
        return EvalResult(outputs=outputs, order=order,
                          profile=tuple(profile),
                          cache_hits=hits, cache_misses=misses)

    @staticmethod
    def _bypass(node: NodeInstance, definition: NodeTypeDef,
                inputs: Mapping[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for out_sock in definition.outputs:
            match = next((s for s in definition.inputs
                          if types_compatible(s.type, out_sock.type)
                          and inputs.get(s.name) is not None), None)
            if match is not None:
                value = inputs[match.name]
                if match.multi:
                    value = value[0] if value else out_sock.default
                result[out_sock.name] = _check_value(
                    value, out_sock.type, f"{node.node_id}.{out_sock.name}")
            elif out_sock.default is not None:
                result[out_sock.name] = copy.deepcopy(out_sock.default)
            else:
                raise NodeGraphError(
                    f"muted node {node.node_id!r} cannot bypass output "
                    f"{out_sock.name!r}: no compatible connected input")
        return result

    # -- serialization ------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": GRAPH_SCHEMA_VERSION,
            "name": self.name,
            "nodes": [
                {"node_id": n.node_id, "type_id": n.type_id,
                 "params": jsonable(copy.deepcopy(n.params)),
                 "position": list(n.position), "group_id": n.group_id,
                 "muted": n.muted}
                for n in sorted(self.nodes.values(), key=lambda n: n.node_id)],
            "connections": [c.to_dict() for c in sorted(
                self.connections,
                key=lambda c: (c.from_node, c.from_socket,
                               c.to_node, c.to_socket))],
            "groups": [
                {"group_id": g.group_id, "name": g.name,
                 "node_ids": sorted(g.node_ids), "collapsed": g.collapsed}
                for g in sorted(self.groups.values(), key=lambda g: g.group_id)],
        }

    def content_hash(self) -> str:
        return _content_key(self.to_dict())

    @classmethod
    def from_dict(cls, data: Mapping[str, Any],
                  registry: Optional[NodeRegistry] = None,
                  validate: bool = True) -> "NodeGraph":
        migrated = migrate_graph_dict(data)
        graph = cls(name=str(migrated.get("name", "graph")), registry=registry)
        for entry in migrated.get("groups", []):
            graph.groups[entry["group_id"]] = NodeGroup(
                group_id=entry["group_id"], name=entry["name"],
                node_ids=list(entry.get("node_ids", [])),
                collapsed=bool(entry.get("collapsed", False)))
        for entry in migrated.get("nodes", []):
            node = NodeInstance(
                node_id=entry["node_id"], type_id=entry["type_id"],
                params=copy.deepcopy(dict(entry.get("params", {}))),
                position=tuple(entry.get("position", (0.0, 0.0))),
                group_id=entry.get("group_id"),
                muted=bool(entry.get("muted", False)))
            if node.node_id in graph.nodes:
                raise NodeGraphError(f"duplicate node id {node.node_id!r} in file")
            # Fill defaults for params the file omits (forward compat).
            if graph.registry.has(node.type_id):
                defaults = graph.registry.get(node.type_id).params
                for key, value in defaults.items():
                    node.params.setdefault(key, copy.deepcopy(value))
            graph.nodes[node.node_id] = node
        for entry in migrated.get("connections", []):
            graph.connections.append(Connection(
                entry["from_node"], entry["from_socket"],
                entry["to_node"], entry["to_socket"]))
        if validate:
            errors = [i for i in graph.validate() if i.severity == "error"]
            if errors:
                raise NodeGraphError(
                    "loaded graph is invalid: "
                    + "; ".join(i.message for i in errors))
        return graph


def migrate_graph_dict(data: Mapping[str, Any]) -> dict[str, Any]:
    """Migrate any supported schema version to the current one.

    v1: {"version": 1, "nodes": [{"id", "kind", "props", "pos"}],
         "links": [[from, from_socket, to, to_socket], ...]}
    v2: current format.  Future versions raise instead of guessing.
    """
    if not isinstance(data, Mapping):
        raise NodeGraphError("graph data must be a mapping")
    version = data.get("schema_version", data.get("version"))
    if version == GRAPH_SCHEMA_VERSION:
        return copy.deepcopy(dict(data))
    if version == 1:
        nodes = []
        for entry in data.get("nodes", []):
            type_id = TYPE_ALIASES.get(entry["kind"], entry["kind"])
            renames = PARAM_RENAMES.get(type_id, {})
            params = {renames.get(k, k): v
                      for k, v in dict(entry.get("props", {})).items()}
            nodes.append({
                "node_id": entry["id"], "type_id": type_id, "params": params,
                "position": list(entry.get("pos", (0.0, 0.0))),
                "group_id": entry.get("group"), "muted": False})
        connections = [
            {"from_node": link[0], "from_socket": link[1],
             "to_node": link[2], "to_socket": link[3]}
            for link in data.get("links", [])]
        groups = [{"group_id": g["id"], "name": g.get("name", g["id"]),
                   "node_ids": list(g.get("nodes", [])), "collapsed": False}
                  for g in data.get("groups", [])]
        return {"schema_version": GRAPH_SCHEMA_VERSION,
                "name": data.get("name", "graph"), "nodes": nodes,
                "connections": connections, "groups": groups}
    raise NodeGraphError(
        f"unsupported graph schema version {version!r}; "
        f"this build reads 1..{GRAPH_SCHEMA_VERSION}")


# ----------------------------------------------------------------------
# Built-in node families.  Every evaluate() computes real values from
# its inputs/params/context; nothing here is a placeholder.
# ----------------------------------------------------------------------

def _ease(mode: str, t: float) -> float:
    t = min(1.0, max(0.0, t))
    if mode == "linear":
        return t
    if mode == "ease_in":
        return t * t
    if mode == "ease_out":
        return 1.0 - (1.0 - t) ** 2
    if mode == "ease_in_out":
        return 2 * t * t if t < 0.5 else 1.0 - ((-2 * t + 2) ** 2) / 2
    if mode == "smoothstep":
        return t * t * (3 - 2 * t)
    if mode == "stepped":
        return 0.0 if t < 1.0 else 1.0
    raise NodeGraphError(f"unknown ease mode {mode!r}")


EASE_MODES = ("linear", "ease_in", "ease_out", "ease_in_out",
              "smoothstep", "stepped")


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def builtin_node_types() -> tuple[NodeTypeDef, ...]:
    S = SocketDef
    types: list[NodeTypeDef] = []

    # -- animation ----------------------------------------------------
    types.append(NodeTypeDef(
        "animation.constant", "animation", (),
        (S("value", "float"),),
        lambda i, p, c: {"value": finite(p["value"], "value")},
        params={"value": 0.0}, description="Constant float."))
    types.append(NodeTypeDef(
        "animation.constant_int", "animation", (),
        (S("value", "int"),),
        lambda i, p, c: {"value": int(p["value"])},
        params={"value": 0}, description="Constant int (promotes to float)."))
    types.append(NodeTypeDef(
        "animation.time", "animation", (),
        (S("time", "float"), S("frame", "int"), S("phase", "float")),
        lambda i, p, c: {
            "time": c.time * float(p["speed"]) + float(p["offset"]),
            "frame": c.frame,
            "phase": (c.time * float(p["speed"]) + float(p["offset"]))
                     % 1.0 if p["loop"] else
                     min(1.0, max(0.0, c.time * float(p["speed"])
                                  + float(p["offset"])))},
        params={"speed": 1.0, "offset": 0.0, "loop": False},
        uses_context=True, description="Context time/frame, scaled."))
    types.append(NodeTypeDef(
        "animation.ease", "animation",
        (S("t", "float", default=0.0),),
        (S("value", "float"),),
        lambda i, p, c: {"value": _lerp(
            0.0, 1.0, _ease(str(p["mode"]), i["t"])) * float(p["strength"])},
        params={"mode": "smoothstep", "strength": 1.0},
        description="Ease a 0..1 input."))
    types.append(NodeTypeDef(
        "animation.math", "animation",
        (S("a", "float", default=0.0), S("b", "float", default=0.0)),
        (S("value", "float"),),
        lambda i, p, c: {"value": _math_op(str(p["op"]), i["a"], i["b"])},
        params={"op": "add"}, description="add/sub/mul/div/min/max."))
    types.append(NodeTypeDef(
        "animation.clamp", "animation",
        (S("value", "float", default=0.0),),
        (S("value", "float"),),
        lambda i, p, c: {"value": min(float(p["maximum"]),
                                       max(float(p["minimum"]), i["value"]))},
        params={"minimum": 0.0, "maximum": 1.0}))
    types.append(NodeTypeDef(
        "animation.keyframe_curve", "animation",
        (S("time", "float", default=0.0),),
        (S("value", "float"),),
        lambda i, p, c: {"value": _curve_value(p["keys"], i["time"],
                                               str(p["mode"]))},
        params={"keys": [[0.0, 0.0], [1.0, 1.0]], "mode": "linear"},
        description="Piecewise curve over [time, value] keys."))
    types.append(NodeTypeDef(
        "animation.pose_constant", "animation", (),
        (S("pose", "pose"),),
        lambda i, p, c: {"pose": dict(p["channels"])},
        params={"channels": {}}, description="Constant channel pose."))
    types.append(NodeTypeDef(
        "animation.blend_pose", "animation",
        (S("a", "pose", required=True), S("b", "pose", required=True),
         S("weight", "float", default=0.5)),
        (S("pose", "pose"),),
        lambda i, p, c: {"pose": _blend_pose(i["a"], i["b"], i["weight"])},
        description="Per-channel pose blend; missing channels use 0."))
    types.append(NodeTypeDef(
        "animation.oscillate", "animation",
        (S("time", "float", default=0.0),),
        (S("value", "float"),),
        lambda i, p, c: {"value": float(p["offset"]) + float(p["amplitude"])
                          * math.sin(2 * math.pi * float(p["frequency"])
                                     * i["time"] + float(p["phase"]))},
        params={"frequency": 1.0, "amplitude": 1.0, "offset": 0.0,
                "phase": 0.0}, description="Deterministic sine driver."))

    # -- scene --------------------------------------------------------
    types.append(NodeTypeDef(
        "scene.transform", "scene",
        (S("position", "vec3", default=(0.0, 0.0, 0.0)),
         S("rotation", "vec3", default=(0.0, 0.0, 0.0)),
         S("scale", "vec3", default=(1.0, 1.0, 1.0))),
        (S("scene", "scene"),),
        lambda i, p, c: {"scene": _transform_scene(
            str(p["name"]), i["position"], i["rotation"], i["scale"])},
        params={"name": "object"},
        description="Named transform with a real 4x4 matrix (XYZ Euler)."))
    types.append(NodeTypeDef(
        "scene.merge", "scene",
        (S("items", "scene", multi=True),),
        (S("scene", "scene"),),
        lambda i, p, c: {"scene": {"kind": "group", "name": str(p["name"]),
                                   "children": list(i["items"])}},
        params={"name": "group"}, description="Merge scene items."))
    types.append(NodeTypeDef(
        "scene.light", "scene",
        (S("color", "color", default=(1.0, 1.0, 1.0)),
         S("intensity", "float", default=1.0),
         S("position", "vec3", default=(0.0, 3.0, 0.0))),
        (S("scene", "scene"),),
        lambda i, p, c: {"scene": {
            "kind": "light", "name": str(p["name"]),
            "light_type": str(p["light_type"]), "color": list(i["color"]),
            "intensity": max(0.0, i["intensity"]),
            "position": list(i["position"]),
            "effective_color": [min(1.0, ch * max(0.0, i["intensity"]))
                                for ch in i["color"]]}},
        params={"name": "light", "light_type": "point"}))
    types.append(NodeTypeDef(
        "scene.camera", "scene",
        (S("position", "vec3", default=(0.0, 1.6, 5.0)),
         S("target", "vec3", default=(0.0, 1.0, 0.0))),
        (S("scene", "scene"),),
        lambda i, p, c: {"scene": _camera_scene(
            str(p["name"]), i["position"], i["target"], float(p["fov_deg"]))},
        params={"name": "camera", "fov_deg": 50.0},
        description="Camera with normalized forward/right/up basis."))
    types.append(NodeTypeDef(
        "scene.color_constant", "scene", (),
        (S("color", "color"),),
        lambda i, p, c: {"color": tuple(p["color"])},
        params={"color": [1.0, 1.0, 1.0]}))
    types.append(NodeTypeDef(
        "scene.vec3_constant", "scene", (),
        (S("value", "vec3"),),
        lambda i, p, c: {"value": tuple(p["value"])},
        params={"value": [0.0, 0.0, 0.0]}))

    # -- effects ------------------------------------------------------
    types.append(NodeTypeDef(
        "effects.color_grade", "effects",
        (S("color", "color", required=True),),
        (S("color", "color"), S("effect", "effect")),
        lambda i, p, c: _color_grade(i["color"], float(p["exposure"]),
                                     float(p["saturation"]),
                                     float(p["contrast"])),
        params={"exposure": 1.0, "saturation": 1.0, "contrast": 1.0},
        description="Exposure/saturation/contrast grade, clamped 0..1."))
    types.append(NodeTypeDef(
        "effects.mix_color", "effects",
        (S("a", "color", required=True), S("b", "color", required=True),
         S("weight", "float", default=0.5)),
        (S("color", "color"),),
        lambda i, p, c: {"color": tuple(
            _lerp(i["a"][k], i["b"][k], min(1.0, max(0.0, i["weight"])))
            for k in range(3))}))
    types.append(NodeTypeDef(
        "effects.glow", "effects",
        (S("color", "color", default=(1.0, 1.0, 1.0)),
         S("strength", "float", default=1.0)),
        (S("effect", "effect"),),
        lambda i, p, c: {"effect": {
            "kind": "glow", "color": list(i["color"]),
            "strength": max(0.0, i["strength"]),
            "radius_px": max(0.0, float(p["radius_px"])),
            "threshold": min(1.0, max(0.0, float(p["threshold"])))}},
        params={"radius_px": 12.0, "threshold": 0.8}))
    types.append(NodeTypeDef(
        "effects.particle_burst", "effects",
        (S("origin", "vec3", default=(0.0, 0.0, 0.0)),
         S("time", "float", default=0.0)),
        (S("effect", "effect"),),
        lambda i, p, c: {"effect": _particle_burst(
            i["origin"], i["time"], int(p["count"]), int(p["seed"]) + c.seed,
            float(p["speed"]), float(p["gravity"]), float(p["lifetime"]))},
        params={"count": 24, "seed": 0, "speed": 2.0, "gravity": -9.8,
                "lifetime": 1.0},
        uses_context=True,
        description="Seeded ballistic particles; same seed, same burst."))
    types.append(NodeTypeDef(
        "effects.stack", "effects",
        (S("items", "effect", multi=True),),
        (S("effect", "effect"),),
        lambda i, p, c: {"effect": {"kind": "stack",
                                    "effects": list(i["items"]),
                                    "count": len(i["items"])}}))

    # -- production ---------------------------------------------------
    types.append(NodeTypeDef(
        "production.render_settings", "production",
        (S("samples", "int", default=64),),
        (S("settings", "settings"),),
        lambda i, p, c: {"settings": _render_settings(
            int(p["width"]), int(p["height"]), float(p["fps"]),
            int(i["samples"]))},
        params={"width": 1920, "height": 1080, "fps": 24.0},
        description="Resolution/fps/samples with derived aspect + pixels."))
    types.append(NodeTypeDef(
        "production.export_plan", "production",
        (S("settings", "settings", required=True),
         S("duration", "float", default=1.0)),
        (S("plan", "settings"), S("frames", "int")),
        lambda i, p, c: _export_plan(i["settings"], i["duration"],
                                     str(p["format"]), str(p["path"])),
        params={"format": "mp4", "path": "output.mp4"},
        description="Frame count + estimated size from settings/duration."))
    types.append(NodeTypeDef(
        "production.qc_gate", "production",
        (S("value", "float", required=True),),
        (S("passed", "bool"), S("margin", "float")),
        lambda i, p, c: {
            "passed": (i["value"] >= float(p["threshold"]))
                      if p["mode"] == "at_least"
                      else (i["value"] <= float(p["threshold"])),
            "margin": (i["value"] - float(p["threshold"]))
                      if p["mode"] == "at_least"
                      else (float(p["threshold"]) - i["value"])},
        params={"threshold": 0.0, "mode": "at_least"}))
    types.append(NodeTypeDef(
        "production.shot", "production",
        (S("scene", "scene", required=True), S("camera", "scene", required=True)),
        (S("shot", "settings"),),
        lambda i, p, c: {"shot": {
            "name": str(p["name"]), "scene": i["scene"],
            "camera": i["camera"],
            "duration_seconds": max(0.0, float(p["duration_seconds"]))}},
        params={"name": "shot", "duration_seconds": 2.0}))
    return tuple(types)


def _math_op(op: str, a: float, b: float) -> float:
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "mul":
        return a * b
    if op == "div":
        if b == 0:
            raise NodeGraphError("animation.math division by zero")
        return a / b
    if op == "min":
        return min(a, b)
    if op == "max":
        return max(a, b)
    if op == "pow":
        return float(a ** b)
    raise NodeGraphError(f"unknown math op {op!r}")


def _curve_value(keys: Any, t: float, mode: str) -> float:
    if not isinstance(keys, (list, tuple)) or not keys:
        raise NodeGraphError("keyframe_curve keys must be a non-empty list")
    points = sorted((finite(k[0], "key time"), finite(k[1], "key value"))
                    for k in keys)
    if t <= points[0][0]:
        return points[0][1]
    if t >= points[-1][0]:
        return points[-1][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t0 <= t <= t1:
            if t1 == t0:
                return v1
            local = _ease(mode, (t - t0) / (t1 - t0))
            return _lerp(v0, v1, local)
    return points[-1][1]  # pragma: no cover - unreachable


def _blend_pose(a: Mapping[str, float], b: Mapping[str, float],
                weight: float) -> dict[str, float]:
    w = min(1.0, max(0.0, weight))
    return {channel: _lerp(float(a.get(channel, 0.0)),
                           float(b.get(channel, 0.0)), w)
            for channel in sorted(set(a) | set(b))}


def _transform_scene(name: str, position, rotation, scale) -> dict[str, Any]:
    rx, ry, rz = (math.radians(v) for v in rotation)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    # R = Rz * Ry * Rx (applied to column vectors), then scale columns.
    rot = [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]
    matrix = [[rot[r][c] * scale[c] for c in range(3)] + [position[r]]
              for r in range(3)]
    matrix.append([0.0, 0.0, 0.0, 1.0])
    return {"kind": "transform", "name": name,
            "position": list(position), "rotation_deg": list(rotation),
            "scale": list(scale), "matrix": matrix}


def _camera_scene(name: str, position, target, fov_deg: float) -> dict[str, Any]:
    if not 1.0 <= fov_deg <= 179.0:
        raise NodeGraphError(f"camera fov_deg must be in 1..179, got {fov_deg}")
    forward = [target[k] - position[k] for k in range(3)]
    length = math.sqrt(sum(v * v for v in forward))
    if length == 0:
        raise NodeGraphError("camera position and target must differ")
    forward = [v / length for v in forward]
    up_hint = (0.0, 1.0, 0.0)
    right = [forward[1] * up_hint[2] - forward[2] * up_hint[1],
             forward[2] * up_hint[0] - forward[0] * up_hint[2],
             forward[0] * up_hint[1] - forward[1] * up_hint[0]]
    r_len = math.sqrt(sum(v * v for v in right))
    if r_len == 0:  # looking straight up/down: pick X as right
        right, r_len = [1.0, 0.0, 0.0], 1.0
    right = [v / r_len for v in right]
    up = [right[1] * forward[2] - right[2] * forward[1],
          right[2] * forward[0] - right[0] * forward[2],
          right[0] * forward[1] - right[1] * forward[0]]
    return {"kind": "camera", "name": name, "position": list(position),
            "target": list(target), "fov_deg": fov_deg,
            "forward": forward, "right": right, "up": up,
            "distance": length}


def _color_grade(color, exposure: float, saturation: float,
                 contrast: float) -> dict[str, Any]:
    graded = [min(1.0, max(0.0, ch * exposure)) for ch in color]
    luma = 0.2126 * graded[0] + 0.7152 * graded[1] + 0.0722 * graded[2]
    graded = [min(1.0, max(0.0, luma + (ch - luma) * saturation))
              for ch in graded]
    graded = [min(1.0, max(0.0, 0.5 + (ch - 0.5) * contrast))
              for ch in graded]
    return {"color": tuple(graded),
            "effect": {"kind": "color_grade", "exposure": exposure,
                       "saturation": saturation, "contrast": contrast,
                       "input": list(color), "output": graded}}


def _particle_burst(origin, t: float, count: int, seed: int, speed: float,
                    gravity: float, lifetime: float) -> dict[str, Any]:
    if count < 0 or count > 100000:
        raise NodeGraphError(f"particle count must be in 0..100000, got {count}")
    if lifetime <= 0:
        raise NodeGraphError("particle lifetime must be > 0")
    rng = random.Random(seed)
    particles = []
    age = min(max(t, 0.0), lifetime)
    for index in range(count):
        theta = rng.uniform(0.0, 2 * math.pi)
        z = rng.uniform(-1.0, 1.0)
        ring = math.sqrt(max(0.0, 1.0 - z * z))
        v = speed * rng.uniform(0.4, 1.0)
        velocity = (v * ring * math.cos(theta), v * z, v * ring * math.sin(theta))
        pos = [origin[k] + velocity[k] * age for k in range(3)]
        pos[1] += 0.5 * gravity * age * age
        particles.append({"index": index, "position": pos,
                          "velocity": list(velocity),
                          "alpha": max(0.0, 1.0 - age / lifetime)})
    return {"kind": "particle_burst", "count": count, "seed": seed,
            "age": age, "particles": particles}


def _render_settings(width: int, height: int, fps: float,
                     samples: int) -> dict[str, Any]:
    if width <= 0 or height <= 0:
        raise NodeGraphError("render width/height must be > 0")
    if fps <= 0:
        raise NodeGraphError("render fps must be > 0")
    if samples <= 0:
        raise NodeGraphError("render samples must be > 0")
    return {"width": width, "height": height, "fps": fps,
            "samples": samples, "aspect": width / height,
            "megapixels": width * height / 1_000_000.0,
            "total_samples_per_frame": width * height * samples}


def _export_plan(settings: Mapping[str, Any], duration: float,
                 fmt: str, path: str) -> dict[str, Any]:
    if fmt not in ("mp4", "mov", "webm", "png_sequence", "gif"):
        raise NodeGraphError(f"unsupported export format {fmt!r}")
    if duration < 0:
        raise NodeGraphError("export duration must be >= 0")
    fps = float(settings.get("fps", 24.0))
    frames = int(round(duration * fps))
    # Rough planning estimate only, labelled as such: ~0.12 bits/px/frame
    # for compressed video, ~3 bytes/px for a PNG sequence.
    pixels = int(settings.get("width", 0)) * int(settings.get("height", 0))
    if fmt == "png_sequence":
        estimated = pixels * 3 * frames
    else:
        estimated = int(pixels * frames * 0.12 / 8)
    return {"plan": {"format": fmt, "path": path, "duration_seconds": duration,
                     "fps": fps, "frames": frames,
                     "estimated_bytes": estimated,
                     "estimate_basis": "planning estimate, not a measurement",
                     "settings": dict(settings)},
            "frames": frames}


__all__ = [
    "GRAPH_SCHEMA_VERSION", "SOCKET_TYPES", "FAMILIES", "EASE_MODES",
    "NodeGraphError", "SocketDef", "EvalContext", "NodeTypeDef",
    "NodeRegistry", "NodeInstance", "Connection", "NodeGroup",
    "GraphIssue", "NodeProfile", "EvalResult", "NodeGraph",
    "migrate_graph_dict", "builtin_node_types", "types_compatible",
]
