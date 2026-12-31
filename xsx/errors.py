"""XSX Studio platform core errors and shared validation helpers.

Pure Python.  This package never imports Blender's Python API; the
Blender layer consumes the validated specs and job plans produced
here.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Iterable, Sequence


class XsxError(ValueError):
    """Base error for every loud XSX validation failure."""


class ValidationError(XsxError):
    """Authored data is invalid; the message names the field."""


class ProjectFormatError(XsxError):
    """A project manifest is unreadable, unsupported, or corrupt."""


class RenderError(XsxError):
    """A render/export plan or queue operation cannot proceed."""


def require_name(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    return value.strip()


def finite(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number, got {value!r}")
    out = float(value)
    if not math.isfinite(out):
        raise ValidationError(f"{field} must be finite, got {value!r}")
    return out


def positive(value: Any, field: str) -> float:
    out = finite(value, field)
    if out <= 0:
        raise ValidationError(f"{field} must be > 0, got {out}")
    return out


def non_negative(value: Any, field: str) -> float:
    out = finite(value, field)
    if out < 0:
        raise ValidationError(f"{field} must be >= 0, got {out}")
    return out


def unit_interval(value: Any, field: str) -> float:
    out = finite(value, field)
    if not 0.0 <= out <= 1.0:
        raise ValidationError(f"{field} must be in 0..1, got {out}")
    return out


def vec(value: Any, field: str, length: int) -> tuple[float, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ValidationError(f"{field} must be a {length}-tuple of numbers")
    items = tuple(value)
    if len(items) != length:
        raise ValidationError(
            f"{field} must have {length} components, got {len(items)}")
    return tuple(finite(v, f"{field}[{i}]") for i, v in enumerate(items))


def vec3(value: Any, field: str) -> tuple[float, float, float]:
    out = vec(value, field, 3)
    return (out[0], out[1], out[2])


def color(value: Any, field: str) -> tuple[float, float, float]:
    out = vec3(value, field)
    for i, component in enumerate(out):
        if not 0.0 <= component <= 1.0:
            raise ValidationError(f"{field}[{i}] must be in 0..1")
    return out


def choice(value: Any, field: str, allowed: Sequence[str]) -> str:
    if value not in allowed:
        raise ValidationError(
            f"{field} must be one of {tuple(allowed)}, got {value!r}")
    return str(value)


def canonical_json(data: Any) -> str:
    """Deterministic JSON: sorted keys, tight separators, no NaN."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def content_hash(data: Any) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def jsonable(value: Any) -> Any:
    """Convert tuples/sets/dataclass-like dicts to plain JSON data."""
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(jsonable(v) for v in value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValidationError("non-finite float cannot be serialized")
        return value
    return value
