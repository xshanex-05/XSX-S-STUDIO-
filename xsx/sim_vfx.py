"""Simulation / VFX backend abstraction.

One request type, two execution routes, and an honest capability
matrix that says which route can actually do what:

* ``custom`` -- the pure-Python solver in :mod:`xsx.solver`
  (rigid spheres, Verlet cloth/hair, seeded particles, buoyant
  smoke, SPH-lite fluid).  This backend *executes* here and now,
  deterministically, and writes hash-verified bake documents.
* ``blender`` -- the XSX Blender add-on operators that exist in
  this repo (``studio_addon/xsx_studio/simulation_ops.py``:
  ``xsx.add_cloth``, ``xsx.add_collision``, ``xsx.add_soft_body``,
  ``xsx.add_rigid_body``, ``xsx.add_hair``, ``xsx.add_particles``,
  ``xsx.sim_bake_manifest``).  This backend produces an operator
  *plan* (operator idname + validated properties).  Executing a
  plan requires Blender's ``bpy``; outside Blender it raises
  instead of pretending a bake happened.

Kinds with no custom solver and no XSX operator (fire, destruction,
glow, weather-as-weather, magic-as-magic) are reported ``Not`` /
spec-only: their parameters still validate through
:mod:`xsx.simulation`, but nothing here simulates them.  Weather
and magic *can* run on the custom particle emitter when the caller
explicitly asks for that mapping, and the result is labelled as
particles, not as weather/magic.

Bakes carry metadata: a content hash over everything that affects
the result (request, backend, quality, fps, frame range, world,
asset hashes), the quality profile (``preview`` scales counts /
resolution / substeps down; ``final`` is full), and frame range.
Changing any input changes the hash, which is the invalidation
signal; :func:`diff_bake_metadata` reports added / removed /
changed / unchanged entries between two metadata sets, and a
preview bake never satisfies a final request (different hash).
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from .errors import (ValidationError, choice, content_hash, finite,
                     jsonable, non_negative, positive, require_name,
                     vec3)
from .simulation import (validate_physics_parameters,
                         validate_vfx_parameters)

BACKENDS = ("custom", "blender")
QUALITIES = ("preview", "final")
SIM_KINDS = ("rigid", "static", "soft", "cloth", "hair", "particles",
             "smoke", "fire", "water", "fluid", "destruction",
             "glow", "weather", "magic", "custom")

IMPLEMENTED = "Implemented"
PARTIAL = "Partial"
NOT = "Not"

# Quality profiles: multiplicative scales applied to counts /
# resolution / substeps, plus the solver iteration count.  Preview
# is for look-dev and scrubbing; final is the deliverable bake.
QUALITY_PROFILES: dict[str, dict[str, float]] = {
    "preview": {"count_scale": 0.25, "resolution_scale": 0.5,
                "substep_scale": 0.5, "iterations": 2},
    "final": {"count_scale": 1.0, "resolution_scale": 1.0,
              "substep_scale": 1.0, "iterations": 4},
}


@dataclass(frozen=True)
class SimCapability:
    """What one backend can honestly do with one kind."""

    kind: str
    backend: str
    status: str  # Implemented / Partial / Not
    execution: str  # custom-solver / blender-operator / spec-only
    solver: Optional[str] = None       # xsx.solver class, custom only
    operator: Optional[str] = None     # bpy operator idname, blender
    preview: bool = False
    final: bool = False
    limitation: str = ""

    @property
    def runnable(self) -> bool:
        return self.status != NOT

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "backend": self.backend,
                "status": self.status, "execution": self.execution,
                "solver": self.solver, "operator": self.operator,
                "preview": self.preview, "final": self.final,
                "limitation": self.limitation}


def _cap(kind: str, backend: str, status: str, execution: str,
         solver: Optional[str] = None, operator: Optional[str] = None,
         limitation: str = "") -> SimCapability:
    runnable = status != NOT
    return SimCapability(kind=kind, backend=backend, status=status,
                         execution=execution, solver=solver,
                         operator=operator, preview=runnable,
                         final=runnable, limitation=limitation)


# The matrix is the contract.  Blender operators listed here are
# exactly the ones defined in studio_addon/xsx_studio/
# simulation_ops.py; kinds without an operator are Not on that
# backend even though Blender itself could do more with other
# tooling -- XSX does not ship that mapping today.
CAPABILITY_MATRIX: dict[tuple[str, str], SimCapability] = {}


def _register(cap: SimCapability) -> None:
    CAPABILITY_MATRIX[(cap.kind, cap.backend)] = cap


for _kind, _solver, _status, _limit in (
        ("rigid", "RigidWorld", PARTIAL,
         "sphere bodies vs plane/sphere/AABB colliders; axis-angle "
         "spin, no inertia tensor or mesh collision"),
        ("static", "PlaneCollider", IMPLEMENTED,
         "static collider snapshot; nothing moves by design"),
        ("soft", "ClothGrid", PARTIAL,
         "soft body approximated by a Verlet cloth grid proxy; "
         "no volume preservation"),
        ("cloth", "ClothGrid", PARTIAL,
         "Verlet grid, structural+shear constraints, pinned "
         "indices; no self-collision"),
        ("hair", "HairSystem", PARTIAL,
         "Verlet strands from a moving anchor; strand count is "
         "capped for preview"),
        ("particles", "ParticleEmitter", IMPLEMENTED,
         "seeded deterministic emitter with drag/wind/plane bounce "
         "and a hard particle cap"),
        ("smoke", "SmokeParticles", PARTIAL,
         "buoyant particles with sin-field turbulence; preview "
         "grade, not a volumetric solver"),
        ("water", "FluidParticles", PARTIAL,
         "SPH-lite particles; preview grade, no surface mesh"),
        ("fluid", "FluidParticles", PARTIAL,
         "SPH-lite particles; preview grade, no surface mesh"),
        ("weather", "ParticleEmitter", PARTIAL,
         "runs as generic particles only when explicitly mapped; "
         "no precipitation model"),
        ("magic", "ParticleEmitter", PARTIAL,
         "runs as generic particles only when explicitly mapped; "
         "no trail/glow rendering in the solver"),
):
    _register(_cap(_kind, "custom", _status, "custom-solver",
                   solver=_solver, limitation=_limit))
for _kind in ("fire", "destruction", "glow", "custom"):
    _register(_cap(_kind, "custom", NOT, "spec-only",
                   limitation="parameters validate, but the custom "
                              "solver does not simulate this kind"))
for _kind, _operator, _status, _limit in (
        ("rigid", "xsx.add_rigid_body", PARTIAL,
         "operator applies Blender rigid-body settings; baking is "
         "Blender's point cache, driven in Blender"),
        ("static", "xsx.add_collision", PARTIAL,
         "collision modifier settings only"),
        ("soft", "xsx.add_soft_body", PARTIAL,
         "soft-body modifier settings; bake in Blender"),
        ("cloth", "xsx.add_cloth", PARTIAL,
         "cloth modifier settings; bake in Blender"),
        ("hair", "xsx.add_hair", PARTIAL,
         "hair particle system settings; dynamics/bake in Blender"),
        ("particles", "xsx.add_particles", PARTIAL,
         "emitter particle system settings; bake in Blender"),
):
    _register(_cap(_kind, "blender", _status, "blender-operator",
                   operator=_operator, limitation=_limit))
for _kind in ("smoke", "fire", "water", "fluid", "destruction",
              "glow", "weather", "magic", "custom"):
    _register(_cap(_kind, "blender", NOT, "spec-only",
                   limitation="no XSX Blender operator maps this "
                              "kind today; spec validates only"))


def capability(kind: str, backend: str) -> SimCapability:
    kind = choice(kind, "sim kind", SIM_KINDS)
    backend = choice(backend, "backend", BACKENDS)
    return CAPABILITY_MATRIX[(kind, backend)]


def capability_matrix() -> list[dict[str, Any]]:
    """The full honest matrix as plain data (kind x backend)."""
    return [CAPABILITY_MATRIX[key].to_dict()
            for key in sorted(CAPABILITY_MATRIX)]


def recommend_backend(kind: str) -> Optional[str]:
    """The backend that can run ``kind`` today, preferring the
    custom solver (it executes without Blender).  ``None`` when
    neither backend can -- the honest answer for fire etc."""
    for backend in BACKENDS:
        if capability(kind, backend).runnable:
            return backend
    return None


# ------------------------------------------------------------ request
@dataclass
class SimRequest:
    """One simulation/VFX job, backend-agnostic.

    ``parameters`` are the typed spec parameters (validated against
    the :mod:`xsx.simulation` schemas for the kind).  ``execution``
    carries solver placement hints the spec schemas do not own
    (origin, direction, grid size, body radius...); both are part
    of the bake hash, so changing either invalidates the bake.
    """

    id: str
    kind: str = "particles"
    parameters: dict[str, Any] = field(default_factory=dict)
    execution: dict[str, Any] = field(default_factory=dict)
    seed: int = 0
    node_id: Optional[str] = None
    start: float = 0.0
    end: Optional[float] = None
    intensity: float = 1.0

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "sim request id")
        self.kind = choice(self.kind, "sim kind", SIM_KINDS)
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValidationError("sim seed must be an int")
        if self.node_id is not None:
            self.node_id = require_name(self.node_id, "node_id")
        self.start = non_negative(self.start, "sim start")
        if self.end is not None:
            self.end = finite(self.end, "sim end")
            if self.end <= self.start:
                raise ValidationError("sim end must be after start")
        self.intensity = non_negative(self.intensity, "intensity")
        if not isinstance(self.execution, dict):
            raise ValidationError("sim execution hints must be a dict")
        jsonable(self.execution)  # must stay hashable JSON data
        self.parameters = self._validated_parameters()

    def _validated_parameters(self) -> dict[str, Any]:
        params = dict(self.parameters or {})
        if self.kind in ("rigid", "static", "soft", "fluid"):
            return validate_physics_parameters(self.kind, params)
        if self.kind == "cloth":
            # Cloth exists in both schemas with the same fields.
            return validate_vfx_parameters("cloth", params)
        if self.kind in ("particles", "smoke", "fire", "water",
                         "hair", "destruction", "glow", "weather",
                         "magic", "custom"):
            return validate_vfx_parameters(self.kind, params)
        return params

    @classmethod
    def from_vfx_spec(cls, spec: Any) -> "SimRequest":
        """Adapt an ``xsx.specs.VFXSpec`` (duck-typed)."""
        return cls(id=spec.id, kind=spec.kind,
                   parameters=dict(spec.parameters), seed=spec.seed,
                   node_id=spec.emitter_node_id, start=spec.start,
                   end=spec.end, intensity=spec.intensity)

    @classmethod
    def from_physics_body(cls, body: Any) -> "SimRequest":
        """Adapt an ``xsx.specs.PhysicsBodySpec`` (duck-typed)."""
        execution = {"mass_kg": body.mass_kg,
                     "friction": body.friction,
                     "restitution": body.restitution,
                     "collision_shape": body.collision_shape,
                     "linear_damping": body.linear_damping,
                     "angular_damping": body.angular_damping,
                     "use_gravity": bool(body.use_gravity)}
        return cls(id=f"physics:{body.node_id}", kind=body.kind,
                   parameters=dict(body.parameters),
                   execution=execution, node_id=body.node_id)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind,
                "parameters": self.parameters,
                "execution": jsonable(self.execution),
                "seed": self.seed, "node_id": self.node_id,
                "start": self.start, "end": self.end,
                "intensity": self.intensity}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimRequest":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError(
                "sim request entry must be an object with an id")
        return cls(id=data["id"], kind=data.get("kind", "particles"),
                   parameters=dict(data.get("parameters", {})),
                   execution=dict(data.get("execution", {})),
                   seed=data.get("seed", 0),
                   node_id=data.get("node_id"),
                   start=data.get("start", 0.0), end=data.get("end"),
                   intensity=data.get("intensity", 1.0))


# ------------------------------------------------------- bake metadata
@dataclass(frozen=True)
class BakeMetadata:
    """Deterministic identity of one bake: if the hash matches, the
    bake on disk is the bake this request/quality would produce."""

    request_id: str
    kind: str
    backend: str
    quality: str
    fps: float
    frame_start: int
    frame_end: int
    spec_hash: str
    status: str  # planned / unsupported
    solver: Optional[str] = None
    operator: Optional[str] = None
    limitation: str = ""

    @property
    def frame_count(self) -> int:
        return self.frame_end - self.frame_start + 1

    @property
    def cache_key(self) -> str:
        return f"{self.request_id}-{self.quality}-{self.spec_hash[:12]}"

    def to_dict(self) -> dict[str, Any]:
        return {"request_id": self.request_id, "kind": self.kind,
                "backend": self.backend, "quality": self.quality,
                "fps": self.fps, "frame_start": self.frame_start,
                "frame_end": self.frame_end,
                "frame_count": self.frame_count,
                "spec_hash": self.spec_hash, "status": self.status,
                "solver": self.solver, "operator": self.operator,
                "limitation": self.limitation,
                "cache_key": self.cache_key}


def bake_metadata(request: SimRequest, *, backend: str = "custom",
                  quality: str = "final", fps: float = 24.0,
                  frame_start: int = 1,
                  frame_end: Optional[int] = None,
                  duration: Optional[float] = None,
                  world: Optional[Mapping[str, Any]] = None,
                  asset_hashes: Optional[Mapping[str, Any]] = None
                  ) -> BakeMetadata:
    """Hash one request into bake metadata for a backend/quality.

    The hash covers the full request, backend, quality profile,
    fps, frame range, world settings and referenced asset hashes:
    any change invalidates.  Unsupported kind/backend pairs still
    get metadata (status ``unsupported``) so plans can report them
    instead of dropping them silently.
    """
    if not isinstance(request, SimRequest):
        raise ValidationError("bake_metadata needs a SimRequest")
    backend = choice(backend, "backend", BACKENDS)
    quality = choice(quality, "quality", QUALITIES)
    fps = positive(fps, "fps")
    if isinstance(frame_start, bool) or not isinstance(frame_start, int):
        raise ValidationError("frame_start must be an int")
    if frame_end is None:
        span = duration if duration is not None else (
            (request.end - request.start) if request.end else 1.0)
        frame_end = frame_start + max(1, int(round(
            positive(span, "duration") * fps))) - 1
    if isinstance(frame_end, bool) or not isinstance(frame_end, int) \
            or frame_end < frame_start:
        raise ValidationError("frame_end must be an int >= frame_start")
    cap = capability(request.kind, backend)
    payload = {"request": request.to_dict(), "backend": backend,
               "quality": quality,
               "quality_profile": QUALITY_PROFILES[quality],
               "fps": fps, "frame_start": frame_start,
               "frame_end": frame_end,
               "world": jsonable(dict(world or {})),
               "assets": jsonable(dict(asset_hashes or {}))}
    return BakeMetadata(
        request_id=request.id, kind=request.kind, backend=backend,
        quality=quality, fps=fps, frame_start=frame_start,
        frame_end=frame_end, spec_hash=content_hash(payload),
        status="planned" if cap.runnable else "unsupported",
        solver=cap.solver, operator=cap.operator,
        limitation=cap.limitation)


def plan_bakes(requests: Sequence[SimRequest], *,
               backend: str = "custom", quality: str = "final",
               fps: float = 24.0, frame_start: int = 1,
               duration: Optional[float] = None,
               world: Optional[Mapping[str, Any]] = None,
               asset_hashes: Optional[Mapping[str, Any]] = None
               ) -> list[BakeMetadata]:
    """Metadata for a whole set of requests (ids must be unique)."""
    ids = [r.id for r in requests]
    if len(set(ids)) != len(ids):
        raise ValidationError("duplicate sim request ids in bake plan")
    return [bake_metadata(r, backend=backend, quality=quality, fps=fps,
                          frame_start=frame_start, duration=duration,
                          world=world, asset_hashes=asset_hashes)
            for r in requests]


def _metadata_index(
        items: Union[Sequence[Any], Mapping[str, Any], None]
) -> dict[str, dict[str, Any]]:
    if items is None:
        return {}
    if isinstance(items, Mapping):
        entries = items.get("entries", items)
        if isinstance(entries, Mapping):
            return {str(k): dict(v) for k, v in entries.items()}
        items = entries  # type: ignore[assignment]
    out: dict[str, dict[str, Any]] = {}
    for item in items:  # type: ignore[union-attr]
        data = item.to_dict() if isinstance(item, BakeMetadata) \
            else dict(item)
        out[str(data.get("request_id", data.get("id")))] = data
    return out


def diff_bake_metadata(old: Any, new: Any) -> dict[str, list[str]]:
    """Invalidation diff between two metadata sets.

    ``changed`` entries have a different spec hash (any input --
    parameters, quality, fps, frames, world, assets -- moved) and
    must be re-baked; ``unchanged`` entries may reuse their bake.
    """
    old_index = _metadata_index(old)
    new_index = _metadata_index(new)
    return {
        "added": sorted(set(new_index) - set(old_index)),
        "removed": sorted(set(old_index) - set(new_index)),
        "changed": sorted(
            key for key in set(old_index) & set(new_index)
            if old_index[key].get("spec_hash")
            != new_index[key].get("spec_hash")),
        "unchanged": sorted(
            key for key in set(old_index) & set(new_index)
            if old_index[key].get("spec_hash")
            == new_index[key].get("spec_hash")),
    }


def write_bake_metadata(metadata: Sequence[BakeMetadata],
                        path: Union[str, Path]) -> Path:
    """Write a metadata set as JSON with a set-level hash."""
    entries = [m.to_dict() for m in metadata]
    document = {"format": "xsx-sim-vfx-bake-metadata", "version": 1,
                "entries": entries}
    document["metadata_hash"] = content_hash(document)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, target)
    return target


def load_bake_metadata(path: Union[str, Path]) -> list[dict[str, Any]]:
    try:
        document = json.loads(Path(path).read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(
            f"cannot read bake metadata {path}: {exc}") from exc
    if not isinstance(document, dict) \
            or document.get("format") != "xsx-sim-vfx-bake-metadata":
        raise ValidationError(f"{path} is not bake metadata")
    recorded = document.get("metadata_hash")
    actual = content_hash({k: v for k, v in document.items()
                           if k != "metadata_hash"})
    if recorded != actual:
        raise ValidationError(
            "bake metadata hash mismatch; the file was edited or "
            "corrupted outside the studio")
    return list(document.get("entries", []))


# ------------------------------------------------------ custom solver
@dataclass
class BakeResult:
    """An executed custom-solver bake (or an honest refusal)."""

    metadata: BakeMetadata
    document: Optional[dict[str, Any]] = None
    frames_path: Optional[str] = None

    @property
    def executed(self) -> bool:
        return self.document is not None

    def to_dict(self) -> dict[str, Any]:
        return {"metadata": self.metadata.to_dict(),
                "executed": self.executed,
                "frames_path": self.frames_path,
                "bake_hash": (self.document or {}).get("bake_hash"),
                "frame_count": len((self.document or {})
                                   .get("frames", []))}


def _scaled_int(value: float, scale: float, minimum: int = 1) -> int:
    return max(minimum, int(round(value * scale)))


def _execution_vec(execution: Mapping[str, Any], key: str,
                   default: tuple[float, float, float]
                   ) -> tuple[float, float, float]:
    return vec3(execution.get(key, default), f"execution {key}")


def _build_custom_solver(request: SimRequest, quality: str,
                         world: Mapping[str, Any]):
    """(stepper, snapshot, label) for the custom solver, or raise
    ValidationError naming why this kind cannot run here."""
    from . import solver as core

    profile = QUALITY_PROFILES[quality]
    params = request.parameters
    execution = request.execution
    gravity = vec3(world.get("gravity", (0.0, 0.0, -9.81)), "gravity")
    substeps = _scaled_int(float(world.get("substeps", 4)),
                           profile["substep_scale"])
    origin = _execution_vec(execution, "origin", (0.0, 0.0, 1.0))
    ground = core.PlaneCollider(
        normal=(0.0, 0.0, 1.0),
        offset=float(execution.get("ground_z", 0.0)),
        restitution=float(execution.get("ground_restitution", 0.2)),
        friction=float(execution.get("ground_friction", 0.5)))
    kind = request.kind

    if kind == "rigid":
        body = core.RigidBody(
            id=request.node_id or request.id, position=origin,
            velocity=_execution_vec(execution, "velocity", (0, 0, 0)),
            radius=float(execution.get("radius", 0.25)),
            mass_kg=float(execution.get("mass_kg", 1.0)),
            restitution=float(execution.get("restitution", 0.35)),
            friction=float(execution.get("friction", 0.5)),
            linear_damping=float(execution.get("linear_damping", 0.04)),
            use_gravity=bool(execution.get("use_gravity", True)),
            kinematic=bool(params.get("kinematic", False)))
        world_obj = core.RigidWorld([body], colliders=[ground],
                                    gravity=gravity, substeps=substeps)
        return world_obj.step, world_obj.snapshot, "RigidWorld"
    if kind == "static":
        snapshot = lambda: {"time": 0.0, "static": True,  # noqa: E731
                            "collider": {"normal": list(ground.normal),
                                         "offset": ground.offset}}
        return (lambda dt: None), snapshot, "PlaneCollider"
    if kind in ("cloth", "soft"):
        cols = _scaled_int(float(execution.get("cols", 8)),
                           profile["resolution_scale"], minimum=2)
        rows = _scaled_int(float(execution.get("rows", 6)),
                           profile["resolution_scale"], minimum=2)
        cloth = core.ClothGrid(
            cols=cols, rows=rows,
            spacing=float(execution.get("spacing", 0.12)),
            origin=origin, gravity=gravity,
            wind=_execution_vec(execution, "wind", (0, 0, 0)),
            damping=min(1.0, float(params.get("air_damping", 0.02))
                        if kind == "cloth" else 0.05),
            iterations=int(profile["iterations"])
            + int(params.get("quality", 0)) // 5,
            colliders=[ground])
        return cloth.step, cloth.snapshot, "ClothGrid"
    if kind == "hair":
        count = _scaled_int(float(params.get("count", 24)),
                            profile["count_scale"])
        count = min(count, 256)  # preview/final both stay tractable
        strands = []
        for index in range(count):
            angle = 2.0 * math.pi * index / max(1, count)
            root = (origin[0] + 0.08 * math.cos(angle),
                    origin[1] + 0.08 * math.sin(angle), origin[2])
            strands.append(core.HairStrand(
                root=root,
                segments=int(params.get("segments", 6)),
                length=float(params.get("length", 0.4)),
                gravity=gravity,
                wind=_execution_vec(execution, "wind", (0, 0, 0)),
                damping=min(1.0, float(params.get("damping", 0.1))),
                stiffness=min(1.0, float(params.get("stiffness", 1.0))),
                iterations=int(profile["iterations"]),
                colliders=[ground]))
        system = core.HairSystem(strands)
        return system.step, system.snapshot, "HairSystem"
    if kind in ("particles", "weather", "magic"):
        count = float(params.get("count", 240))
        rate = float(execution.get(
            "rate", count / max(0.1, float(params.get("lifetime", 2.0)))))
        emitter = core.ParticleEmitter(
            origin=origin,
            direction=_execution_vec(
                execution, "direction",
                (0.0, 0.0, 1.0) if kind != "weather" else (0.2, 0, -1)),
            spread_degrees=float(execution.get("spread_degrees", 24.0)),
            speed=float(params.get("velocity", 1.6)) * request.intensity,
            speed_random=float(params.get("velocity_random", 0.3)),
            rate=rate * profile["count_scale"],
            lifetime=float(params.get("lifetime", 2.0)),
            lifetime_random=float(params.get("lifetime_random", 0.3)),
            size=float(params.get("size", 0.04)),
            gravity_factor=float(params.get("gravity_factor", 1.0)),
            gravity=gravity,
            drag=float(params.get("drag", 0.1)),
            wind=_execution_vec(
                execution, "wind",
                tuple(params.get("wind", (0, 0, 0)))),
            seed=request.seed,
            max_particles=_scaled_int(count, profile["count_scale"],
                                      minimum=16),
            colliders=[ground])
        return emitter.step, emitter.snapshot, "ParticleEmitter"
    if kind == "smoke":
        smoke = core.SmokeParticles(
            origin=origin,
            rate=float(execution.get("rate", 36.0))
            * profile["count_scale"],
            lifetime=float(execution.get("lifetime", 2.5)),
            buoyancy=float(execution.get("buoyancy", 1.4)),
            turbulence=float(params.get("vorticity", 0.35)),
            wind=_execution_vec(execution, "wind", (0, 0, 0)),
            seed=request.seed,
            max_particles=_scaled_int(
                float(params.get("resolution", 64)) * 8,
                profile["count_scale"], minimum=32))
        return smoke.step, smoke.snapshot, "SmokeParticles"
    if kind in ("water", "fluid"):
        resolution = _scaled_int(float(params.get("resolution", 32)),
                                 profile["resolution_scale"],
                                 minimum=8)
        side = max(2, int(round(math.sqrt(min(resolution, 144)))))
        spacing = float(execution.get("spacing", 0.14))
        positions = [(origin[0] + (i % side) * spacing,
                      origin[1] + (i // side % side) * spacing,
                      origin[2] + (i // (side * side)) * spacing)
                     for i in range(side * side)]
        fluid = core.FluidParticles(
            positions=positions,
            viscosity=float(params.get("viscosity", 0.6)),
            gravity=gravity, colliders=[ground],
            radius=float(execution.get("radius", 0.06)))
        return fluid.step, fluid.snapshot, "FluidParticles"
    raise ValidationError(
        f"custom solver does not simulate kind {kind!r} "
        f"({capability(kind, 'custom').limitation}); "
        "no bake was produced")


class CustomSolverBackend:
    """Executes requests with ``xsx.solver``; deterministic."""

    name = "custom"

    def capability(self, kind: str) -> SimCapability:
        return capability(kind, self.name)

    def plan(self, request: SimRequest, **kwargs: Any) -> BakeMetadata:
        return bake_metadata(request, backend=self.name, **kwargs)

    def run(self, request: SimRequest, *, quality: str = "final",
            fps: float = 24.0, frame_start: int = 1,
            frame_end: Optional[int] = None,
            duration: Optional[float] = None,
            world: Optional[Mapping[str, Any]] = None,
            asset_hashes: Optional[Mapping[str, Any]] = None,
            out_dir: Optional[Union[str, Path]] = None) -> BakeResult:
        """Bake one request.  Unsupported kinds raise; a result is
        only returned when frames were actually simulated."""
        from .solver import run_bake, write_bake_file

        metadata = bake_metadata(
            request, backend=self.name, quality=quality, fps=fps,
            frame_start=frame_start, frame_end=frame_end,
            duration=duration, world=world, asset_hashes=asset_hashes)
        if metadata.status == "unsupported":
            raise ValidationError(
                f"custom backend cannot bake {request.kind!r}: "
                f"{metadata.limitation}")
        stepper, snapshot, _label = _build_custom_solver(
            request, quality, dict(world or {}))
        document = run_bake(
            request.id, request.kind, stepper, snapshot, fps=fps,
            frames=metadata.frame_count, start_frame=frame_start)
        document["metadata"] = metadata.to_dict()
        # Re-hash including metadata so the document on disk is
        # self-verifying against exactly this request/quality.
        from .errors import content_hash as _hash

        document["bake_hash"] = _hash(
            {k: v for k, v in document.items() if k != "bake_hash"})
        frames_path = None
        if out_dir is not None:
            target = Path(out_dir) / metadata.cache_key / "frames.json"
            write_bake_file(document, target)
            frames_path = str(target)
        return BakeResult(metadata=metadata, document=document,
                          frames_path=frames_path)


# ----------------------------------------------------- Blender backend
# Operator property mapping: spec parameter -> operator property.
# Only properties the add-on operators actually declare are listed;
# unmapped parameters are reported, never silently dropped.
BLENDER_OPERATOR_PROPERTIES: dict[str, dict[str, str]] = {
    "xsx.add_cloth": {
        "quality": "quality", "mass": "mass",
        "tension_stiffness": "tension_stiffness",
        "compression_stiffness": "compression_stiffness",
        "shear_stiffness": "shear_stiffness",
        "bending_stiffness": "bending_stiffness",
        "air_damping": "air_damping", "pin_group": "pin_group",
        "self_collision": "self_collision",
        "collision_quality": "collision_quality"},
    "xsx.add_collision": {},
    "xsx.add_soft_body": {
        "goal_stiffness": "goal_stiffness", "pull": "pull",
        "push": "push", "bend": "bend", "damping": "damping",
        "speed": "speed", "self_collision": "self_collision",
        "pin_group": "pin_group"},
    "xsx.add_rigid_body": {
        "kinematic": "kinematic",
        "start_deactivated": "start_deactivated",
        "collision_margin": "collision_margin"},
    "xsx.add_hair": {
        "count": "count", "length": "length",
        "segments": "segments", "children": "children",
        "child_length": "child_length", "clump": "clump",
        "roughness": "roughness", "dynamics": "dynamics"},
    "xsx.add_particles": {
        "count": "count", "lifetime": "lifetime",
        "velocity": "velocity",
        "velocity_random": "velocity_random", "size": "size",
        "gravity_factor": "gravity_factor", "damping": "damping",
        "drag": "drag", "brownian": "brownian"},
}


@dataclass
class BlenderOperatorPlan:
    """A validated call plan for one XSX Blender operator."""

    request_id: str
    kind: str
    operator: Optional[str]
    properties: dict[str, Any] = field(default_factory=dict)
    unmapped_parameters: list[str] = field(default_factory=list)
    status: str = "planned"  # planned / unsupported
    limitation: str = ""
    metadata: Optional[BakeMetadata] = None

    def to_dict(self) -> dict[str, Any]:
        return {"request_id": self.request_id, "kind": self.kind,
                "operator": self.operator,
                "properties": jsonable(self.properties),
                "unmapped_parameters": list(self.unmapped_parameters),
                "status": self.status,
                "limitation": self.limitation,
                "metadata": (self.metadata.to_dict()
                             if self.metadata else None)}


class BlenderOperatorBackend:
    """Plans XSX Blender operator calls; executes only inside
    Blender (where ``bpy`` exists).  Outside Blender, ``run``
    raises with the plan attached to the message -- it never
    reports a bake that did not happen."""

    name = "blender"

    def capability(self, kind: str) -> SimCapability:
        return capability(kind, self.name)

    def plan(self, request: SimRequest, *, quality: str = "final",
             fps: float = 24.0, frame_start: int = 1,
             frame_end: Optional[int] = None,
             duration: Optional[float] = None,
             world: Optional[Mapping[str, Any]] = None,
             asset_hashes: Optional[Mapping[str, Any]] = None
             ) -> BlenderOperatorPlan:
        metadata = bake_metadata(
            request, backend=self.name, quality=quality, fps=fps,
            frame_start=frame_start, frame_end=frame_end,
            duration=duration, world=world, asset_hashes=asset_hashes)
        cap = capability(request.kind, self.name)
        if not cap.runnable or cap.operator is None:
            return BlenderOperatorPlan(
                request_id=request.id, kind=request.kind, operator=None,
                unmapped_parameters=sorted(request.parameters),
                status="unsupported", limitation=cap.limitation,
                metadata=metadata)
        mapping = BLENDER_OPERATOR_PROPERTIES.get(cap.operator, {})
        properties: dict[str, Any] = {}
        unmapped: list[str] = []
        profile = QUALITY_PROFILES[quality]
        for key, value in sorted(request.parameters.items()):
            if key in mapping:
                properties[mapping[key]] = value
            else:
                unmapped.append(key)
        # Execution hints the operators also declare.
        for key in ("mass_kg", "friction", "restitution",
                    "linear_damping", "angular_damping"):
            if key in request.execution and cap.operator == \
                    "xsx.add_rigid_body":
                prop = "mass" if key == "mass_kg" else key
                properties[prop] = request.execution[key]
        if cap.operator == "xsx.add_rigid_body":
            shape = str(request.execution.get(
                "collision_shape", "convex")).upper()
            shape = {"CONVEX": "CONVEX_HULL"}.get(shape, shape)
            if shape in ("BOX", "SPHERE", "CAPSULE", "CYLINDER",
                         "CONE", "CONVEX_HULL", "MESH"):
                properties["collision_shape"] = shape
            properties.setdefault(
                "body_type",
                "PASSIVE" if request.kind == "static" else "ACTIVE")
        if cap.operator in ("xsx.add_hair", "xsx.add_particles"):
            properties["seed"] = request.seed
            if "count" in properties:
                properties["count"] = _scaled_int(
                    float(properties["count"]),
                    profile["count_scale"])
        if cap.operator == "xsx.add_particles":
            properties["frame_start"] = frame_start
            properties["frame_end"] = metadata.frame_end
            if "lifetime" in properties:
                # Operator lifetime is in frames; spec is seconds.
                properties["lifetime"] = float(
                    properties["lifetime"]) * fps
        return BlenderOperatorPlan(
            request_id=request.id, kind=request.kind,
            operator=cap.operator, properties=properties,
            unmapped_parameters=sorted(unmapped), status="planned",
            limitation=cap.limitation, metadata=metadata)

    def run(self, request: SimRequest, **kwargs: Any) -> dict[str, Any]:
        """Execute the plan via ``bpy``.  Only works inside Blender
        with the XSX add-on registered and a mesh object active
        (the operators' own poll); anywhere else this raises."""
        plan = self.plan(request, **kwargs)
        if plan.status == "unsupported":
            raise ValidationError(
                f"blender backend cannot bake {request.kind!r}: "
                f"{plan.limitation}")
        try:
            import bpy  # type: ignore
        except ImportError:
            raise ValidationError(
                "Blender operator plan is ready "
                f"({plan.operator} {plan.properties}) but bpy is "
                "not available in this process; run it inside "
                "Blender with the XSX add-on registered. "
                "No bake was produced.") from None
        namespace, _, operator_name = str(plan.operator).partition(".")
        operator = getattr(getattr(bpy.ops, namespace), operator_name)
        result = operator(**plan.properties)
        return {"plan": plan.to_dict(), "operator_result": sorted(result)}


def get_backend(name: str):
    """Backend instance by name (``custom`` / ``blender``)."""
    name = choice(name, "backend", BACKENDS)
    return CustomSolverBackend() if name == "custom" \
        else BlenderOperatorBackend()


__all__ = [
    "BACKENDS", "QUALITIES", "SIM_KINDS", "QUALITY_PROFILES",
    "IMPLEMENTED", "PARTIAL", "NOT", "SimCapability",
    "CAPABILITY_MATRIX", "capability", "capability_matrix",
    "recommend_backend", "SimRequest", "BakeMetadata",
    "bake_metadata", "plan_bakes", "diff_bake_metadata",
    "write_bake_metadata", "load_bake_metadata", "BakeResult",
    "CustomSolverBackend", "BLENDER_OPERATOR_PROPERTIES",
    "BlenderOperatorPlan", "BlenderOperatorBackend", "get_backend",
]
