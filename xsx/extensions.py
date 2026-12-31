"""Extension API: registries for backends, rig templates, exporters.

Extensions register in-process through these functions.  The
registry validates shape (name, callability, backend protocol
surface) and rejects duplicates loudly instead of silently
shadowing a built-in.  Plugin packaging/discovery is not present
yet (see capability matrix).
"""
from __future__ import annotations

from typing import Any, Callable

from .errors import ValidationError, require_name

_BACKENDS: dict[str, Any] = {}
_RIG_TEMPLATES: dict[str, Callable[..., Any]] = {}
_EXPORTERS: dict[str, Callable[..., Any]] = {}


def _register(registry: dict, name: str, value: Any, kind: str,
              replace: bool) -> Any:
    name = require_name(name, f"{kind} name")
    if name in registry and not replace:
        raise ValidationError(
            f"{kind} {name!r} is already registered; pass replace=True "
            "to override it deliberately")
    registry[name] = value
    return value


def register_backend(backend: Any, *, replace: bool = False) -> Any:
    """Register a backend object implementing the backend protocol
    (name, dimensions, validate_project, plan_preview, plan_render)."""
    name = require_name(getattr(backend, "name", None), "backend name")
    for method in ("validate_project", "plan_preview", "plan_render"):
        if not callable(getattr(backend, method, None)):
            raise ValidationError(
                f"backend {name!r} does not implement {method}()")
    dimensions = getattr(backend, "dimensions", None)
    if not dimensions or not set(dimensions) <= {"2d", "3d", "hybrid"}:
        raise ValidationError(
            f"backend {name!r} dimensions must be a non-empty subset "
            "of {'2d', '3d', 'hybrid'}")
    return _register(_BACKENDS, name, backend, "backend", replace)


def get_backend(name: str) -> Any:
    try:
        return _BACKENDS[name]
    except KeyError:
        raise ValidationError(
            f"unknown backend {name!r}; registered: {sorted(_BACKENDS)}"
        ) from None


def list_backends() -> tuple[str, ...]:
    return tuple(sorted(_BACKENDS))


def register_rig_template(name: str, builder: Callable[..., Any], *,
                          replace: bool = False) -> Callable[..., Any]:
    if not callable(builder):
        raise ValidationError("rig template builder must be callable")
    return _register(_RIG_TEMPLATES, name, builder, "rig template", replace)


def get_rig_template(name: str) -> Callable[..., Any]:
    if name in _RIG_TEMPLATES:
        return _RIG_TEMPLATES[name]
    from .rig_templates import build_template

    def _builtin(rig_name: str | None = None, **kwargs: Any) -> Any:
        return build_template(name, rig_name, **kwargs)

    # Validate the name now so typos fail here, not at build time.
    from .rig_templates import TEMPLATE_NAMES

    if name not in TEMPLATE_NAMES or name in ("custom", "imported"):
        raise ValidationError(
            f"unknown rig template {name!r}; registered: "
            f"{sorted(_RIG_TEMPLATES)}; built-in: {list(TEMPLATE_NAMES)}")
    return _builtin


def list_rig_templates() -> tuple[str, ...]:
    from .rig_templates import TEMPLATE_NAMES

    return tuple(sorted(set(TEMPLATE_NAMES) | set(_RIG_TEMPLATES)))


def register_exporter(name: str, exporter: Callable[..., Any], *,
                      replace: bool = False) -> Callable[..., Any]:
    """An exporter is ``exporter(project, plan, root) -> report``."""
    if not callable(exporter):
        raise ValidationError("exporter must be callable")
    return _register(_EXPORTERS, name, exporter, "exporter", replace)


def get_exporter(name: str) -> Callable[..., Any]:
    try:
        return _EXPORTERS[name]
    except KeyError:
        raise ValidationError(
            f"unknown exporter {name!r}; registered: {sorted(_EXPORTERS)}"
        ) from None


def list_exporters() -> tuple[str, ...]:
    return tuple(sorted(_EXPORTERS))
