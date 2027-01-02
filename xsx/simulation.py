"""Simulation spec validation + deterministic bake-cache manifest.

The core still does not solve physics/VFX itself (Blender does);
what it now owns honestly:

* typed, range-checked parameter schemas per VFX kind and per
  physics body kind, so a typo'd or out-of-range parameter fails at
  authoring time instead of inside a backend, and
* a simulation bake manifest: every physics body / VFX effect gets
  a deterministic content hash over everything that affects its
  result (spec, world gravity/substeps, fps, frame range, referenced
  asset checksums), a stable cache directory derived from that hash,
  and fresh/stale/missing status against bake markers a backend
  records after actually baking.  Changing any input changes the
  hash, which is exactly the invalidation signal; unchanged inputs
  reproduce the identical manifest byte for byte.
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Optional, Union

from .errors import ValidationError, content_hash, finite

# ---------------------------------------------------------------- schemas
# field -> (kind, lo, hi) ; kind in int/float/bool/str/vec3/color/choice:..
# lo/hi are inclusive bounds for numeric kinds (None = unbounded).

def _int(lo=None, hi=None):
    return ("int", lo, hi)


def _float(lo=None, hi=None):
    return ("float", lo, hi)


_BOOL = ("bool", None, None)
_STR = ("str", None, None)
_VEC3 = ("vec3", None, None)
_COLOR = ("color", None, None)


def _choice(*values):
    return ("choice:" + ",".join(values), None, None)


VFX_PARAMETER_SCHEMAS: dict[str, dict[str, tuple]] = {
    "particles": {
        "count": _int(1, 1_000_000), "lifetime": _float(0.0),
        "lifetime_random": _float(0.0, 1.0), "velocity": _float(0.0),
        "velocity_random": _float(0.0, 1.0), "size": _float(0.0),
        "size_random": _float(0.0, 1.0), "gravity_factor": _float(),
        "drift": _VEC3, "emit_from": _choice("face", "vertex", "volume"),
        "render_type": _choice("halo", "line", "path", "object", "none"),
        "damping": _float(0.0, 1.0), "drag": _float(0.0, 1.0),
        "brownian": _float(0.0), "rate": _float(0.0),
        "origin": _VEC3, "direction": _VEC3, "wind": _VEC3,
        "spread_degrees": _float(0.0, 180.0), "seed": _int(),
    },
    "smoke": {
        "resolution": _int(8, 512), "density": _float(0.0),
        "temperature": _float(), "vorticity": _float(0.0),
        "noise": _BOOL, "dissolve_speed": _int(0), "rate": _float(0.0),
        "lifetime": _float(0.0), "buoyancy": _float(),
        "turbulence": _float(0.0), "wind": _VEC3, "origin": _VEC3,
        "seed": _int(),
    },
    "fire": {
        "resolution": _int(8, 512), "density": _float(0.0),
        "temperature": _float(), "vorticity": _float(0.0),
        "noise": _BOOL, "flame_smoke": _float(0.0),
        "ignition_temperature": _float(),
    },
    "water": {
        "resolution": _int(8, 512), "viscosity": _float(0.0),
        "surface_tension": _float(0.0), "wave_speed": _float(0.0),
        "particles_per_axis": _int(1, 32), "spacing": _float(0.0),
        "origin": _VEC3, "smoothing": _float(0.0),
        "stiffness": _float(0.0),
    },
    "cloth": {
        "quality": _int(1, 20), "mass": _float(0.0),
        "tension_stiffness": _float(0.0),
        "compression_stiffness": _float(0.0),
        "shear_stiffness": _float(0.0),
        "bending_stiffness": _float(0.0),
        "air_damping": _float(0.0), "pin_group": _STR,
        "pin_stiffness": _float(0.0), "self_collision": _BOOL,
        "collision_quality": _int(1, 20), "pressure": _float(),
        "use_pressure": _BOOL, "cols": _int(2, 256),
        "rows": _int(2, 256), "spacing": _float(0.0),
        "wind": _VEC3, "origin": _VEC3, "iterations": _int(1, 100),
    },
    "hair": {
        "count": _int(1, 1_000_000), "length": _float(0.0),
        "segments": _int(1, 64), "stiffness": _float(0.0),
        "damping": _float(0.0), "children": _int(0, 100_000),
        "child_length": _float(0.0, 1.0), "clump": _float(-1.0, 1.0),
        "roughness": _float(0.0), "dynamics": _BOOL,
        "render_type": _choice("path", "strip", "none"),
        "root_radius": _float(0.0), "tip_radius": _float(0.0),
        "root": _VEC3, "wind": _VEC3, "direction": _VEC3,
    },
    "destruction": {
        "pieces": _int(2, 100_000), "shard_mass": _float(0.0),
        "fracture_seed": _int(), "interior_material": _STR,
    },
    "glow": {
        "radius": _float(0.0), "threshold": _float(0.0, 1.0),
        "strength": _float(0.0), "color": _COLOR,
    },
    "weather": {
        "count": _int(1, 1_000_000), "velocity": _float(0.0),
        "wind": _VEC3,
        "precipitation": _choice("rain", "snow", "hail", "none"),
        "size": _float(0.0),
    },
    "magic": {
        "count": _int(1, 1_000_000), "color": _COLOR,
        "trail_length": _float(0.0), "velocity": _float(0.0),
        "size": _float(0.0),
    },
    "wind": {
        "strength": _float(0.0), "direction": _VEC3,
        "noise": _float(0.0), "flow": _float(0.0), "seed": _int(),
        "falloff": _float(0.0), "max_distance": _float(0.0),
        # preview emitter (wind itself is a force, previewed via
        # particles): where/how fast preview particles spawn
        "rate": _float(0.0), "origin": _VEC3,
    },
    "custom": {},  # free-form, but must stay JSON data (checked below)
}

PHYSICS_PARAMETER_SCHEMAS: dict[str, dict[str, tuple]] = {
    "rigid": {
        "kinematic": _BOOL, "start_deactivated": _BOOL,
        "use_deactivation": _BOOL, "collision_margin": _float(0.0, 1.0),
        "mass": _float(0.0), "friction": _float(0.0),
        "restitution": _float(0.0, 1.0),
        "linear_damping": _float(0.0, 1.0),
        "angular_damping": _float(0.0, 1.0),
        "collision_shape": _choice(
            "box", "sphere", "capsule", "cylinder", "cone",
            "convex_hull", "mesh"),
        "radius": _float(0.0), "position": _VEC3, "velocity": _VEC3,
        "wind": _VEC3,
    },
    "wind": VFX_PARAMETER_SCHEMAS["wind"],
    "static": {
        "collision_margin": _float(0.0, 1.0),
    },
    "soft": {
        "goal_stiffness": _float(0.0, 1.0), "mass": _float(0.0),
        "damping": _float(0.0), "pull": _float(0.0, 1.0),
        "push": _float(0.0, 1.0), "bend": _float(0.0, 10.0),
        "speed": _float(0.0), "self_collision": _BOOL,
        "pin_group": _STR,
    },
    "cloth": VFX_PARAMETER_SCHEMAS["cloth"],
    "fluid": {
        "resolution": _int(8, 512), "viscosity": _float(0.0),
        "surface_tension": _float(0.0),
        "role": _choice("domain", "flow", "effector"),
    },
}


# Fields where zero is physically meaningless (schema lo=0.0 alone
# would accept it and the solver would divide by it or emit nothing).
_STRICTLY_POSITIVE = frozenset({
    "mass", "shard_mass", "length", "size", "radius", "spacing",
    "smoothing", "lifetime",
})


def _validate_value(name: str, value: Any, rule: tuple) -> Any:
    kind, lo, hi = rule
    label = f"parameter {name!r}"
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValidationError(f"{label} must be a bool, got {value!r}")
        return value
    if kind == "str":
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(
                f"{label} must be a non-empty string, got {value!r}")
        return value.strip()
    if kind.startswith("choice:"):
        allowed = kind.split(":", 1)[1].split(",")
        if value not in allowed:
            raise ValidationError(
                f"{label} must be one of {tuple(allowed)}, got {value!r}")
        return value
    if kind in ("vec3", "color"):
        if isinstance(value, (str, bytes)) or not hasattr(value, "__iter__"):
            raise ValidationError(f"{label} must be a 3-component sequence")
        items = list(value)
        if len(items) != 3:
            raise ValidationError(
                f"{label} must have 3 components, got {len(items)}")
        out = [finite(v, f"{label}[{i}]") for i, v in enumerate(items)]
        if kind == "color" and any(not 0.0 <= c <= 1.0 for c in out):
            raise ValidationError(f"{label} components must be in 0..1")
        return out
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            if isinstance(value, float) and value.is_integer() \
                    and math.isfinite(value):
                value = int(value)
            else:
                raise ValidationError(
                    f"{label} must be an int, got {value!r}")
        out = value
    else:  # float
        out = finite(value, label)
        # strictly-positive fields are declared with lo == 0.0 where a
        # zero would be meaningless (mass/length/size/...); the schema
        # uses lo=0.0 for both ">= 0" and "> 0", so only enforce >=.
    if name in _STRICTLY_POSITIVE and out <= 0:
        raise ValidationError(f"{label} must be > 0, got {out}")
    if lo is not None and out < lo:
        raise ValidationError(f"{label} must be >= {lo}, got {out}")
    if hi is not None and out > hi:
        raise ValidationError(f"{label} must be <= {hi}, got {out}")
    return out


def _validate_parameters(owner: str, kind: str, parameters: Any,
                         schemas: dict) -> dict[str, Any]:
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict):
        raise ValidationError(f"{owner} parameters must be a dict")
    schema = schemas.get(kind)
    if schema is None:
        raise ValidationError(f"unknown {owner} kind {kind!r}")
    if kind == "custom":
        _require_json_data(parameters, f"{owner} parameters")
        return dict(parameters)
    unknown = sorted(set(parameters) - set(schema))
    if unknown:
        raise ValidationError(
            f"unknown {owner} parameter(s) {unknown} for kind {kind!r}; "
            f"allowed: {sorted(schema)}")
    return {name: _validate_value(name, parameters[name], schema[name])
            for name in sorted(parameters)}


def _require_json_data(value: Any, label: str) -> None:
    if value is None or isinstance(value, (bool, str)):
        return
    if isinstance(value, (int, float)):
        finite(value, label)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _require_json_data(item, label)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValidationError(f"{label} keys must be strings")
            _require_json_data(item, label)
        return
    raise ValidationError(
        f"{label} must be JSON data, got {type(value).__name__}")


def validate_vfx_parameters(kind: str,
                            parameters: Any) -> dict[str, Any]:
    """Validate + normalize VFX parameters for ``kind``.

    Unknown keys and out-of-range values raise ValidationError
    naming the parameter; vectors normalize to JSON lists so the
    serialized form round-trips exactly."""
    return _validate_parameters("vfx", kind, parameters,
                                VFX_PARAMETER_SCHEMAS)


def validate_physics_parameters(kind: str,
                                parameters: Any) -> dict[str, Any]:
    """Validate + normalize physics-body parameters for ``kind``."""
    return _validate_parameters("physics", kind, parameters,
                                PHYSICS_PARAMETER_SCHEMAS)


# ------------------------------------------------------------ bake manifest
BAKE_FORMAT = "xsx-sim-bake-manifest"
BAKE_FORMAT_VERSION = 1
BAKE_MARKER = "bake.json"
_SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]+")


def _safe_id(entry_id: str) -> str:
    return _SAFE_ID.sub("_", entry_id).strip("_") or "sim"


def build_bake_manifest(physics: dict[str, Any],
                        vfx: list[dict[str, Any]],
                        fps: float, duration: float,
                        asset_hashes: Optional[dict[str, Optional[str]]] = None,
                        cache_dir: str = "cache/sim") -> dict[str, Any]:
    """Deterministic bake manifest for a project's simulations.

    ``physics``/``vfx`` are the serialized spec dicts (as produced by
    PhysicsSpec.to_dict / VFXSpec.to_dict).  Each entry's hash covers
    the full spec plus fps, frame range and referenced asset
    checksums, so any input change invalidates exactly the affected
    entries.  Physics bodies also hash the world settings (gravity,
    substeps, time scale) because those change every body's result.
    """
    fps = finite(fps, "fps")
    duration = finite(duration, "duration")
    if fps <= 0 or duration <= 0:
        raise ValidationError("bake manifest fps/duration must be > 0")
    if not isinstance(physics, dict) or not isinstance(vfx, list):
        raise ValidationError("bake manifest needs physics dict + vfx list")
    asset_hashes = dict(asset_hashes or {})
    if os.path.isabs(cache_dir) or ".." in Path(cache_dir).parts:
        raise ValidationError("bake cache_dir must be project-relative")

    world = {k: physics.get(k) for k in
             ("gravity", "substeps", "time_scale")}
    bake_start = int(physics.get("bake_start_frame", 1))
    bake_end = physics.get("bake_end_frame")
    if bake_end is None:
        bake_end = bake_start + max(1, int(round(duration * fps))) - 1
    bake_end = int(bake_end)

    entries: list[dict[str, Any]] = []

    def add(entry_id: str, kind: str, source: str, spec: dict,
            frame_start: int, frame_end: int, extra: dict) -> None:
        payload = {"id": entry_id, "kind": kind, "source": source,
                   "spec": spec, "fps": fps,
                   "frame_start": frame_start, "frame_end": frame_end,
                   **extra}
        digest = content_hash(payload)
        entries.append({
            "id": entry_id, "kind": kind, "source": source,
            "spec_hash": digest,
            "frame_start": frame_start, "frame_end": frame_end,
            "cache_dir": f"{cache_dir}/{_safe_id(entry_id)}-{digest[:12]}",
        })

    for body in physics.get("bodies", []):
        add(f"physics:{body['node_id']}", body.get("kind", "rigid"),
            "physics", body, bake_start, bake_end, {"world": world})
    for effect in vfx:
        start_frame = int(round(float(effect.get("start", 0.0)) * fps)) \
            + bake_start
        end = effect.get("end")
        end_frame = (int(round(float(end) * fps)) + bake_start - 1
                     if end is not None else bake_end)
        end_frame = max(start_frame, end_frame)
        add(f"vfx:{effect['id']}", effect.get("kind", "particles"),
            "vfx", effect, start_frame, end_frame,
            {"world": world,
             "assets": {aid: asset_hashes.get(aid)
                        for aid in effect.get("asset_ids", [])}})
    entries.sort(key=lambda e: e["id"])
    manifest = {"format": BAKE_FORMAT, "version": BAKE_FORMAT_VERSION,
                "fps": fps, "duration": duration,
                "frame_start": bake_start, "frame_end": bake_end,
                "entries": entries}
    manifest["manifest_hash"] = content_hash(
        {k: v for k, v in manifest.items()})
    return manifest


def diff_bake_manifests(old: Optional[dict[str, Any]],
                        new: dict[str, Any]) -> dict[str, list[str]]:
    """Invalidation diff: which entries were added / removed /
    changed (spec hash moved) / unchanged between two manifests."""
    old_entries = {e["id"]: e for e in (old or {}).get("entries", [])}
    new_entries = {e["id"]: e for e in new.get("entries", [])}
    return {
        "added": sorted(set(new_entries) - set(old_entries)),
        "removed": sorted(set(old_entries) - set(new_entries)),
        "changed": sorted(
            eid for eid in set(old_entries) & set(new_entries)
            if old_entries[eid]["spec_hash"]
            != new_entries[eid]["spec_hash"]),
        "unchanged": sorted(
            eid for eid in set(old_entries) & set(new_entries)
            if old_entries[eid]["spec_hash"]
            == new_entries[eid]["spec_hash"]),
    }


def record_bake(manifest: dict[str, Any], entry_id: str,
                root: Union[str, Path],
                frames: Optional[list[int]] = None) -> Path:
    """Record that a backend finished baking ``entry_id``.

    Writes the ``bake.json`` marker (spec hash + baked frame list)
    into the entry's cache directory.  This records a bake; it does
    not simulate anything itself."""
    entry = _entry(manifest, entry_id)
    if frames is None:
        frames = list(range(entry["frame_start"], entry["frame_end"] + 1))
    frames = sorted({int(f) for f in frames})
    cache = Path(root) / entry["cache_dir"]
    cache.mkdir(parents=True, exist_ok=True)
    marker = cache / BAKE_MARKER
    payload = {"id": entry_id, "spec_hash": entry["spec_hash"],
               "frames": frames}
    tmp = marker.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, marker)
    return marker


def bake_status(manifest: dict[str, Any],
                root: Union[str, Path]) -> dict[str, str]:
    """entry id -> 'fresh' / 'stale' / 'partial' / 'missing'.

    fresh: marker hash matches and covers the whole frame range.
    stale: a marker exists under a *different* hash directory for
    the same entry (inputs changed since the bake).  partial: marker
    matches but frames are incomplete.  missing: no marker at all.
    """
    root = Path(root)
    status: dict[str, str] = {}
    for entry in manifest.get("entries", []):
        marker = root / entry["cache_dir"] / BAKE_MARKER
        if marker.exists():
            try:
                payload = json.loads(marker.read_text("utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
            if payload.get("spec_hash") != entry["spec_hash"]:
                status[entry["id"]] = "stale"
                continue
            baked = set(payload.get("frames", []))
            needed = set(range(entry["frame_start"],
                               entry["frame_end"] + 1))
            status[entry["id"]] = "fresh" if needed <= baked else "partial"
            continue
        # Look for a marker from an older hash of the same entry.
        parent = (root / entry["cache_dir"]).parent
        prefix = _safe_id(entry["id"]) + "-"
        stale = parent.exists() and any(
            (child / BAKE_MARKER).exists()
            for child in parent.iterdir()
            if child.is_dir() and child.name.startswith(prefix))
        status[entry["id"]] = "stale" if stale else "missing"
    return status


def write_bake_manifest(manifest: dict[str, Any],
                        path: Union[str, Path]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_bake_manifest(path: Union[str, Path]) -> dict[str, Any]:
    path = Path(path)
    try:
        manifest = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(
            f"cannot read bake manifest {path}: {exc}") from exc
    if not isinstance(manifest, dict) \
            or manifest.get("format") != BAKE_FORMAT \
            or manifest.get("version") != BAKE_FORMAT_VERSION:
        raise ValidationError(f"{path} is not a {BAKE_FORMAT} manifest")
    recorded = manifest.get("manifest_hash")
    actual = content_hash({k: v for k, v in manifest.items()
                           if k != "manifest_hash"})
    if recorded != actual:
        raise ValidationError(
            "bake manifest hash mismatch; the file was edited or "
            "corrupted outside the studio")
    return manifest


def _entry(manifest: dict[str, Any], entry_id: str) -> dict[str, Any]:
    for entry in manifest.get("entries", []):
        if entry["id"] == entry_id:
            return entry
    raise ValidationError(f"unknown bake entry {entry_id!r}")


# ------------------------------------------- usability: settings + preview
# One entry point for every simulation kind a UI exposes, an honest
# capability table, and a preview runner over the deterministic core
# solver (xsx.solver, imported lazily: it imports this module).

SIMULATION_KINDS = ("rigid", "cloth", "hair", "particles", "wind",
                    "soft", "smoke", "fire", "water", "destruction",
                    "weather", "magic", "glow")

_CAPABILITIES: dict[str, dict[str, Any]] = {
    "rigid": {"core_solver": True, "blender": True, "preview": True,
              "limitation": "core: sphere bodies vs plane/sphere/box "
                            "colliders, no mesh collision; Blender "
                            "for production shapes"},
    "cloth": {"core_solver": True, "blender": True, "preview": True,
              "limitation": "core: Verlet grid, no self-collision; "
                            "Blender cloth for final"},
    "hair": {"core_solver": True, "blender": True, "preview": True,
             "limitation": "core: Verlet strands from a root; "
                           "Blender hair dynamics for final"},
    "particles": {"core_solver": True, "blender": True,
                  "preview": True,
                  "limitation": "core: seeded emitter, plane bounce"},
    "wind": {"core_solver": True, "blender": True, "preview": True,
             "limitation": "a force, not a solver: preview shows "
                           "particles/cloth/hair under the wind"},
    "soft": {"core_solver": False, "blender": True, "preview": False,
             "limitation": "Blender soft body only; no core solver"},
    "smoke": {"core_solver": True, "blender": True, "preview": True,
              "limitation": "core: buoyant particle smoke, preview "
                            "grade only -- not a volumetric solver; "
                            "Blender fluid domain for real smoke"},
    "fire": {"core_solver": False, "blender": True, "preview": False,
             "limitation": "no core fire/combustion solver; Blender "
                           "fluid (smoke+fire) domain required. "
                           "run_preview(allow_proxy=True) shows a "
                           "labelled buoyant-smoke proxy, never fire"},
    "water": {"core_solver": True, "blender": True, "preview": True,
              "limitation": "core: SPH-lite particle fluid, preview "
                            "grade, no surface reconstruction; "
                            "Blender FLIP for production water"},
    "destruction": {"core_solver": False, "blender": True,
                    "preview": False,
                    "limitation": "Blender cell fracture + rigid "
                                  "bodies; no core fracturing"},
    "weather": {"core_solver": True, "blender": True, "preview": True,
                "limitation": "core particle emitter preset"},
    "magic": {"core_solver": True, "blender": True, "preview": True,
              "limitation": "core particle emitter preset"},
    "glow": {"core_solver": False, "blender": True, "preview": False,
             "limitation": "compositor effect, not a simulation"},
}


def simulation_capabilities() -> dict[str, dict[str, Any]]:
    """Honest per-kind capability: what the core solver really runs,
    what needs Blender, and the named limitation.  Deep-copied."""
    return json.loads(json.dumps(_CAPABILITIES))


def validate_simulation_settings(kind: str,
                                 settings: Any) -> dict[str, Any]:
    """Validate settings for any UI simulation kind.

    Dispatches to the physics schema for body kinds and the VFX
    schema otherwise; unknown kinds/keys and out-of-range values
    raise ValidationError naming the field."""
    if kind not in SIMULATION_KINDS:
        raise ValidationError(
            f"unknown simulation kind {kind!r}; "
            f"allowed: {list(SIMULATION_KINDS)}")
    if kind in PHYSICS_PARAMETER_SCHEMAS:
        return validate_physics_parameters(kind, settings)
    return validate_vfx_parameters(kind, settings)


def _wind_vector(settings: dict) -> tuple:
    if "wind" in settings:
        return tuple(settings["wind"])
    if "direction" in settings:
        strength = settings.get("strength", 1.0)
        return tuple(float(c) * strength
                     for c in settings["direction"])
    return (0.0, 0.0, 0.0)


def build_preview(kind: str, settings: Any = None,
                  allow_proxy: bool = False):
    """Construct the core-solver object for ``kind``.

    Returns (stepper, snapshot) callables.  Kinds with no core
    solver raise ValidationError with the honest limitation, unless
    ``allow_proxy`` (fire only) substitutes a labelled smoke proxy.
    """
    from . import solver  # lazy: solver imports this module

    params = validate_simulation_settings(kind, settings or {})
    plane = [solver.PlaneCollider(normal=(0, 0, 1), offset=0.0)]
    if kind == "rigid":
        body = solver.RigidBody(
            id="preview",
            position=tuple(params.get("position", (0, 0, 2.0))),
            velocity=tuple(params.get("velocity", (0, 0, 0))),
            radius=params.get("radius", 0.5),
            mass_kg=params.get("mass", 1.0),
            restitution=params.get("restitution", 0.1),
            friction=params.get("friction", 0.5),
            linear_damping=params.get("linear_damping", 0.04),
            kinematic=bool(params.get("kinematic", False)))
        world = solver.RigidWorld(
            [body], colliders=plane,
            wind=tuple(params.get("wind", (0, 0, 0))))
        return world.step, world.snapshot
    if kind == "cloth":
        cloth = solver.ClothGrid(
            cols=params.get("cols", 8), rows=params.get("rows", 8),
            spacing=params.get("spacing", 0.12),
            origin=tuple(params.get("origin", (0, 0, 1.6))),
            wind=_wind_vector(params),
            iterations=params.get("iterations", 3),
            colliders=plane)
        return cloth.step, cloth.snapshot
    if kind == "hair":
        strand = solver.HairStrand(
            root=tuple(params.get("root", (0, 0, 1.7))),
            segments=params.get("segments", 8),
            length=params.get("length", 0.4),
            direction=tuple(params.get("direction", (0, 0, -1))),
            wind=_wind_vector(params),
            damping=params.get("damping", 0.1))
        return strand.step, strand.snapshot
    if kind in ("particles", "weather", "magic", "wind"):
        emitter = solver.ParticleEmitter(
            origin=tuple(params.get("origin", (0, 0, 1.0))),
            direction=tuple(params.get("direction", (0, 0, 1))),
            spread_degrees=params.get("spread_degrees", 15.0),
            speed=params.get("velocity", 2.0),
            speed_random=params.get("velocity_random", 0.3),
            rate=params.get("rate", params.get("count", 60) / 2.0),
            lifetime=params.get("lifetime", 2.0),
            size=params.get("size", 0.05),
            gravity_factor=params.get("gravity_factor", 1.0),
            drag=params.get("drag", 0.1),
            wind=_wind_vector(params),
            seed=params.get("seed", 0), colliders=plane)
        return emitter.step, emitter.snapshot
    if kind == "smoke" or (kind == "fire" and allow_proxy):
        smoke = solver.SmokeParticles(
            origin=tuple(params.get("origin", (0, 0, 0.2))),
            rate=params.get("rate", 30.0),
            lifetime=params.get("lifetime", 3.0),
            buoyancy=params.get("buoyancy", 1.6),
            turbulence=params.get("turbulence", 0.35),
            wind=_wind_vector(params), seed=params.get("seed", 0))
        return smoke.step, smoke.snapshot
    if kind == "water":
        per_axis = params.get("particles_per_axis", 4)
        spacing = params.get("spacing", 0.18)
        origin = params.get("origin", (0, 0, 0.6))
        positions = [
            (origin[0] + i * spacing, origin[1] + j * spacing,
             origin[2] + k * spacing)
            for i in range(per_axis) for j in range(per_axis)
            for k in range(per_axis)]
        fluid = solver.FluidParticles(
            positions, smoothing=params.get("smoothing", 0.35),
            stiffness=params.get("stiffness", 40.0),
            viscosity=params.get("viscosity", 0.6), colliders=plane)
        return fluid.step, fluid.snapshot
    raise ValidationError(
        f"no core preview for {kind!r}: "
        f"{_CAPABILITIES[kind]['limitation']}")


def _snapshot_points(state: dict) -> list:
    points = []
    for key in ("positions",):
        points += [list(p) for p in state.get(key, [])]
    for body in state.get("bodies", []):
        points.append(list(body["position"]))
    for particle in state.get("particles", []):
        points.append(list(particle["position"]))
    for strand in state.get("strands", []):
        points += [list(p) for p in strand.get("positions", [])]
    if "positions" not in state and state.get("root") is not None:
        points += [list(p) for p in state.get("points", [])]
    return points


def run_preview(kind: str, settings: Any = None, frames: int = 48,
                fps: float = 24.0,
                allow_proxy: bool = False) -> dict[str, Any]:
    """Step the core solver and summarize, for UI preview integration.

    Returns per-frame point counts + bounds and the final snapshot;
    deterministic for identical settings.  ``proxy`` is True only
    for the explicitly requested fire smoke-proxy."""
    if isinstance(frames, bool) or not isinstance(frames, int) \
            or not 1 <= frames <= 10000:
        raise ValidationError("preview frames must be an int in 1..10000")
    fps = finite(fps, "preview fps")
    if fps <= 0:
        raise ValidationError("preview fps must be > 0")
    stepper, snapshot = build_preview(kind, settings,
                                      allow_proxy=allow_proxy)
    summaries = []
    state = snapshot()
    for frame in range(frames):
        if frame:
            stepper(1.0 / fps)
            state = snapshot()
        points = _snapshot_points(state)
        bounds = None
        if points:
            bounds = {
                "min": [min(p[i] for p in points) for i in range(3)],
                "max": [max(p[i] for p in points) for i in range(3)]}
        summaries.append({"frame": frame + 1,
                          "points": len(points), "bounds": bounds})
    return {"kind": kind, "frames": frames, "fps": fps,
            "proxy": bool(kind == "fire" and allow_proxy),
            "capability": simulation_capabilities()[kind],
            "summaries": summaries, "final_state": state}


# ------------------------------------------------- bake cache management

def cache_status(manifest: dict[str, Any],
                 root: Union[str, Path]) -> dict[str, Any]:
    """bake_status plus counts and the entries needing work."""
    status = bake_status(manifest, root)
    counts: dict[str, int] = {}
    for value in status.values():
        counts[value] = counts.get(value, 0) + 1
    return {"entries": status, "counts": counts,
            "needs_bake": sorted(eid for eid, value in status.items()
                                 if value != "fresh")}


def _safe_cache_dir(manifest: dict, entry_id: str,
                    root: Union[str, Path]) -> Path:
    entry = _entry(manifest, entry_id)
    root_path = Path(root).resolve()
    cache = (root_path / entry["cache_dir"]).resolve()
    if root_path not in cache.parents and cache != root_path:
        raise ValidationError(
            f"bake cache dir escapes root: {entry['cache_dir']}")
    return cache


def invalidate_bake(manifest: dict[str, Any], entry_id: str,
                    root: Union[str, Path]) -> dict[str, Any]:
    """Remove one entry's bake marker + frames (forces a rebake).

    Only files inside the entry's own cache directory are removed;
    a cache_dir escaping ``root`` is refused."""
    cache = _safe_cache_dir(manifest, entry_id, root)
    removed = []
    for name in (BAKE_MARKER, "frames.json"):
        target = cache / name
        if target.exists():
            target.unlink()
            removed.append(name)
    return {"entry": entry_id, "removed": removed,
            "status": bake_status(manifest, root).get(entry_id)}


def bake_entry(manifest: dict[str, Any], entry_id: str,
               root: Union[str, Path], settings: Any = None,
               allow_proxy: bool = False) -> dict[str, Any]:
    """Bake one manifest entry with the core solver, for real.

    Settings default to the entry spec's ``parameters``.  Entry
    kinds map physics bodies (rigid/cloth) and VFX kinds onto
    build_preview; kinds with no core solver raise with the honest
    limitation instead of recording a fake bake."""
    entry = _entry(manifest, entry_id)
    if settings is None:
        spec = entry.get("spec") or {}
        settings = spec.get("parameters") or {}
        # PhysicsBodySpec carries mass/friction/etc at top level.
        for key in ("mass_kg", "friction", "restitution",
                    "linear_damping", "angular_damping"):
            if key in spec and key not in settings:
                settings = dict(settings)
                settings["mass" if key == "mass_kg" else key] = spec[key]
    kind = entry["kind"]
    if kind == "fluid":
        kind = "water"
    stepper, snapshot = build_preview(kind, settings,
                                      allow_proxy=allow_proxy)
    from .solver import execute_bake  # lazy, see build_preview

    frames_path = execute_bake(manifest, entry_id, root,
                               stepper, snapshot)
    return {"entry": entry_id, "kind": kind,
            "frames_path": str(frames_path),
            "status": bake_status(manifest, root).get(entry_id)}


def rebake_entry(manifest: dict[str, Any], entry_id: str,
                 root: Union[str, Path], settings: Any = None,
                 allow_proxy: bool = False) -> dict[str, Any]:
    """Invalidate then bake again (the settings-changed workflow)."""
    invalidated = invalidate_bake(manifest, entry_id, root)
    result = bake_entry(manifest, entry_id, root, settings=settings,
                        allow_proxy=allow_proxy)
    result["invalidated"] = invalidated
    return result


def bake_plan(manifest: dict[str, Any], root: Union[str, Path],
              previous: Optional[dict[str, Any]] = None
              ) -> dict[str, Any]:
    """What a Bake button should do: status, invalidation diff vs
    the previous manifest, and which entries the core can bake vs
    which need Blender."""
    status = cache_status(manifest, root)
    capabilities = simulation_capabilities()
    core, blender = [], []
    for entry in manifest.get("entries", []):
        if entry["id"] not in status["needs_bake"]:
            continue
        kind = "water" if entry["kind"] == "fluid" else entry["kind"]
        if capabilities.get(kind, {}).get("core_solver"):
            core.append(entry["id"])
        else:
            blender.append(entry["id"])
    return {"status": status,
            "diff": diff_bake_manifests(previous, manifest)
            if previous is not None else None,
            "bake_in_core": sorted(core),
            "bake_in_blender": sorted(blender)}
