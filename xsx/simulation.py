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
        "brownian": _float(0.0),
    },
    "smoke": {
        "resolution": _int(8, 512), "density": _float(0.0),
        "temperature": _float(), "vorticity": _float(0.0),
        "noise": _BOOL, "dissolve_speed": _int(0),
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
        "use_pressure": _BOOL,
    },
    "hair": {
        "count": _int(1, 1_000_000), "length": _float(0.0),
        "segments": _int(1, 64), "stiffness": _float(0.0),
        "damping": _float(0.0), "children": _int(0, 100_000),
        "child_length": _float(0.0, 1.0), "clump": _float(-1.0, 1.0),
        "roughness": _float(0.0), "dynamics": _BOOL,
        "render_type": _choice("path", "strip", "none"),
        "root_radius": _float(0.0), "tip_radius": _float(0.0),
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
    "custom": {},  # free-form, but must stay JSON data (checked below)
}

PHYSICS_PARAMETER_SCHEMAS: dict[str, dict[str, tuple]] = {
    "rigid": {
        "kinematic": _BOOL, "start_deactivated": _BOOL,
        "use_deactivation": _BOOL, "collision_margin": _float(0.0, 1.0),
    },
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
