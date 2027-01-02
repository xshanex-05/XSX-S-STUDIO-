"""Real PIL raster (bitmap) editor core for XSX Studio.

CANONICAL CHOICE (schema v2 integration): this module's
:class:`BitmapEditor` is THE bitmap/cel engine for XSX Studio.
``xsx.project.Project.bitmap`` holds a ``BitmapEditor`` instance and
serializes it through :meth:`BitmapEditor.to_dict` /
:meth:`BitmapEditor.from_dict` (embedded PNG pixels, see below).
There is no second bitmap state: strokes painted through this API
are the same pixels :meth:`BitmapEditor.composite` displays and the
same pixels a saved project reopens with.  Front ends must render
``composite()`` / ``onion_skin()`` from the project's editor rather
than keeping a parallel stroke list.  (``xsx.two_d.Canvas2D`` is the
separate vector/element canvas; it is not a bitmap store.)

This is the headless editing engine behind a bitmap / cel-animation
workspace: it owns actual RGBA pixels (Pillow images), not just a data
model.  A desktop or Android front end drives it through this API and
displays :meth:`BitmapEditor.composite` / :meth:`BitmapEditor.onion_skin`.

Capabilities
------------
* Layers per cel: visibility, opacity, lock, blend mode, reorder.
* Brush (soft round), pencil (hard) and eraser strokes with size,
  opacity and colour that modify real pixels, clipped by an active
  rectangular selection.
* Selection move / scale / rotate and canvas crop.
* View zoom / pan / fit-to-viewport coordinate math.
* Import of PNG / JPEG / WebP stills and image sequences (as cels).
* Cels with exposure (hold) counts and onion skinning (previous /
  next cel count, opacity and tint colour).
* Undo / redo over every mutating operation.
* Canonical serialization: ``to_dict`` / ``from_dict`` embed each
  layer as base64 PNG (hash-verified) so a project manifest is
  self-contained; ``save_project`` / ``load_project`` remain as the
  JSON-manifest + PNG-asset-folder form.
* Export as a PNG sequence and, when ``ffmpeg`` is on PATH, MP4.

Only Pillow (and numpy, already a runtime dependency) are required.
MP4 export is honestly gated on ffmpeg being installed; see
:func:`ffmpeg_available`.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from PIL import Image, ImageDraw

try:  # numpy is a declared runtime dependency; blend math uses it.
    import numpy as _np
except Exception:  # pragma: no cover - exercised only without numpy
    _np = None

__all__ = [
    "BLEND_MODES", "TOOLS", "BitmapEditor", "BitmapDocument", "Cel",
    "Layer", "LockedLayerError", "OnionSkinSettings", "Selection",
    "ViewTransform", "ffmpeg_available",
]

BLEND_MODES = ("normal", "multiply", "screen", "overlay", "darken",
               "lighten", "add", "subtract", "difference")
TOOLS = ("brush", "pencil", "eraser")
IMPORT_FORMATS = {"PNG", "JPEG", "WEBP"}
_FORMAT_VERSION = 1


class LockedLayerError(PermissionError):
    """Raised when an edit targets a locked layer."""


def ffmpeg_available() -> bool:
    """True when an ``ffmpeg`` executable is on PATH."""
    return shutil.which("ffmpeg") is not None


def _clamp01(value: float, name: str = "opacity") -> float:
    value = float(value)
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1, got {value}")
    return value


def _rgba(color) -> tuple[int, int, int, int]:
    """Normalise a colour to an RGBA tuple of ints 0..255.

    Accepts ``(r, g, b)``, ``(r, g, b, a)`` or ``"#rrggbb"`` /
    ``"#rrggbbaa"``.
    """
    if isinstance(color, str):
        text = color.strip().lstrip("#")
        if len(text) == 6:
            text += "ff"
        if len(text) != 8:
            raise ValueError(f"bad hex colour: {color!r}")
        try:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4, 6))  # type: ignore[return-value]
        except ValueError:
            raise ValueError(f"bad hex colour: {color!r}") from None
    parts = tuple(int(round(c)) for c in color)
    if len(parts) == 3:
        parts = parts + (255,)
    if len(parts) != 4 or any(not 0 <= c <= 255 for c in parts):
        raise ValueError(f"colour must be RGB/RGBA 0..255, got {color!r}")
    return parts  # type: ignore[return-value]


@dataclass
class Layer:
    """One raster layer: real RGBA pixels plus display state."""

    name: str
    image: Image.Image
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    visible: bool = True
    opacity: float = 1.0
    locked: bool = False
    blend_mode: str = "normal"

    def __post_init__(self):
        if self.blend_mode not in BLEND_MODES:
            raise ValueError(f"blend_mode must be one of {BLEND_MODES}")
        self.opacity = _clamp01(self.opacity)
        if self.image.mode != "RGBA":
            self.image = self.image.convert("RGBA")


@dataclass
class Cel:
    """One drawing in the timeline, held for ``exposure`` frames."""

    name: str
    layers: list[Layer] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    exposure: int = 1

    def __post_init__(self):
        if int(self.exposure) < 1:
            raise ValueError("cel exposure must be >= 1 frame")
        self.exposure = int(self.exposure)


@dataclass(frozen=True)
class Selection:
    """Axis-aligned rectangular selection in canvas pixels."""

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0:
            raise ValueError("selection width/height must be positive")

    @property
    def box(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.x + self.width, self.y + self.height)

    def clipped(self, width: int, height: int) -> Optional["Selection"]:
        x0, y0 = max(0, self.x), max(0, self.y)
        x1 = min(width, self.x + self.width)
        y1 = min(height, self.y + self.height)
        if x1 <= x0 or y1 <= y0:
            return None
        return Selection(x0, y0, x1 - x0, y1 - y0)


@dataclass
class OnionSkinSettings:
    """Onion-skin configuration (prev/next counts, opacity, tint)."""

    enabled: bool = True
    prev_count: int = 1
    next_count: int = 1
    prev_opacity: float = 0.4
    next_opacity: float = 0.4
    prev_color: tuple = (255, 0, 0, 255)
    next_color: tuple = (0, 200, 0, 255)

    def __post_init__(self):
        if self.prev_count < 0 or self.next_count < 0:
            raise ValueError("onion counts must be >= 0")
        self.prev_opacity = _clamp01(self.prev_opacity, "prev_opacity")
        self.next_opacity = _clamp01(self.next_opacity, "next_opacity")
        self.prev_color = _rgba(self.prev_color)
        self.next_color = _rgba(self.next_color)


@dataclass
class ViewTransform:
    """Canvas <-> screen mapping: ``screen = canvas * zoom + pan``."""

    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    min_zoom: float = 0.05
    max_zoom: float = 32.0

    def __post_init__(self):
        self.zoom = min(self.max_zoom, max(self.min_zoom, float(self.zoom)))

    def canvas_to_screen(self, x: float, y: float) -> tuple[float, float]:
        return (x * self.zoom + self.pan_x, y * self.zoom + self.pan_y)

    def screen_to_canvas(self, x: float, y: float) -> tuple[float, float]:
        return ((x - self.pan_x) / self.zoom, (y - self.pan_y) / self.zoom)

    def set_zoom(self, zoom: float) -> float:
        self.zoom = min(self.max_zoom, max(self.min_zoom, float(zoom)))
        return self.zoom

    def zoom_at(self, screen_x: float, screen_y: float,
                factor: float) -> float:
        """Zoom keeping the canvas point under the cursor fixed."""
        if factor <= 0:
            raise ValueError("zoom factor must be positive")
        cx, cy = self.screen_to_canvas(screen_x, screen_y)
        self.set_zoom(self.zoom * factor)
        self.pan_x = screen_x - cx * self.zoom
        self.pan_y = screen_y - cy * self.zoom
        return self.zoom

    def pan_by(self, dx: float, dy: float) -> None:
        self.pan_x += float(dx)
        self.pan_y += float(dy)

    def fit(self, canvas_w: int, canvas_h: int, viewport_w: int,
            viewport_h: int, margin: float = 0.0) -> float:
        """Fit the whole canvas centred in the viewport; returns zoom."""
        if min(canvas_w, canvas_h, viewport_w, viewport_h) <= 0:
            raise ValueError("canvas and viewport sizes must be positive")
        avail_w = max(1.0, viewport_w - 2 * margin)
        avail_h = max(1.0, viewport_h - 2 * margin)
        self.set_zoom(min(avail_w / canvas_w, avail_h / canvas_h))
        self.pan_x = (viewport_w - canvas_w * self.zoom) / 2.0
        self.pan_y = (viewport_h - canvas_h * self.zoom) / 2.0
        return self.zoom


def _blend_rgb(base, top, mode: str):
    """Blend two float RGB arrays (0..1) per ``mode`` (numpy arrays)."""
    if mode == "normal":
        return top
    if mode == "multiply":
        return base * top
    if mode == "screen":
        return 1.0 - (1.0 - base) * (1.0 - top)
    if mode == "overlay":
        return _np.where(base <= 0.5, 2 * base * top,
                         1.0 - 2 * (1.0 - base) * (1.0 - top))
    if mode == "darken":
        return _np.minimum(base, top)
    if mode == "lighten":
        return _np.maximum(base, top)
    if mode == "add":
        return _np.minimum(1.0, base + top)
    if mode == "subtract":
        return _np.maximum(0.0, base + top - 1.0)
    if mode == "difference":
        return _np.abs(base - top)
    raise ValueError(f"unknown blend mode {mode!r}")


def _natural_key(path) -> list:
    return [int(p) if p.isdigit() else p.lower()
            for p in re.split(r"(\d+)", str(path))]


class BitmapEditor:
    """A cel-based raster document with real pixel editing.

    ``cels`` is the timeline; each cel holds an ordered layer stack
    (index 0 = bottom).  ``active_cel`` / ``active_layer`` select the
    edit target.  Every mutating method records an undo snapshot
    first, so :meth:`undo` / :meth:`redo` walk the whole history.
    """

    def __init__(self, width: int = 640, height: int = 360,
                 name: str = "Untitled", fps: float = 24.0,
                 background=(0, 0, 0, 0)):
        if int(width) <= 0 or int(height) <= 0:
            raise ValueError("canvas width/height must be positive")
        if float(fps) <= 0:
            raise ValueError("fps must be positive")
        self.width, self.height = int(width), int(height)
        self.name = str(name)
        self.fps = float(fps)
        self.background = _rgba(background)
        self.cels: list[Cel] = [Cel("Cel 1", [self._blank_layer("Layer 1")])]
        self.active_cel_index = 0
        self.active_layer_index = 0
        self.selection: Optional[Selection] = None
        self.view = ViewTransform()
        self.onion = OnionSkinSettings()
        self._undo: list[dict] = []
        self._redo: list[dict] = []
        self._undo_limit = 100

    # -- basics ------------------------------------------------------
    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    def _blank_layer(self, name: str) -> Layer:
        return Layer(name, Image.new("RGBA", self.size, (0, 0, 0, 0)))

    @property
    def active_cel(self) -> Cel:
        return self.cels[self.active_cel_index]

    @property
    def layers(self) -> list[Layer]:
        """Layers of the active cel, bottom first."""
        return self.active_cel.layers

    @property
    def active_layer(self) -> Layer:
        return self.active_cel.layers[self.active_layer_index]

    def set_active_cel(self, index: int) -> Cel:
        if not 0 <= index < len(self.cels):
            raise IndexError(f"cel index out of range: {index}")
        self.active_cel_index = int(index)
        self.active_layer_index = min(self.active_layer_index,
                                      len(self.active_cel.layers) - 1)
        return self.active_cel

    def set_active_layer(self, layer) -> Layer:
        idx = self._layer_index(self.active_cel, layer)
        self.active_layer_index = idx
        return self.active_layer

    def _cel(self, cel_index: Optional[int]) -> Cel:
        idx = self.active_cel_index if cel_index is None else int(cel_index)
        if not 0 <= idx < len(self.cels):
            raise IndexError(f"cel index out of range: {idx}")
        return self.cels[idx]

    @staticmethod
    def _layer_index(cel: Cel, layer) -> int:
        if isinstance(layer, int):
            if not 0 <= layer < len(cel.layers):
                raise IndexError(f"layer index out of range: {layer}")
            return layer
        if isinstance(layer, Layer):
            layer = layer.id
        for i, candidate in enumerate(cel.layers):
            if candidate.id == layer or candidate.name == layer:
                return i
        raise KeyError(f"no layer {layer!r} in cel {cel.name!r}")

    def get_layer(self, layer=None, cel_index: Optional[int] = None) -> Layer:
        cel = self._cel(cel_index)
        if layer is None:
            if cel is self.active_cel:
                return self.active_layer
            return cel.layers[-1]
        return cel.layers[self._layer_index(cel, layer)]

    # -- undo / redo ---------------------------------------------------
    def _snapshot(self) -> dict:
        return {
            "width": self.width, "height": self.height,
            "name": self.name, "fps": self.fps,
            "background": self.background,
            "active_cel_index": self.active_cel_index,
            "active_layer_index": self.active_layer_index,
            "selection": self.selection,
            "view": copy.copy(self.view),
            "onion": copy.copy(self.onion),
            "cels": [Cel(c.name,
                         [Layer(l.name, l.image.copy(), l.id, l.visible,
                                l.opacity, l.locked, l.blend_mode)
                          for l in c.layers],
                         c.id, c.exposure) for c in self.cels],
        }

    def _restore(self, snap: dict) -> None:
        self.width, self.height = snap["width"], snap["height"]
        self.name, self.fps = snap["name"], snap["fps"]
        self.background = snap["background"]
        self.cels = snap["cels"]
        self.active_cel_index = snap["active_cel_index"]
        self.active_layer_index = snap["active_layer_index"]
        self.selection = snap["selection"]
        self.view, self.onion = snap["view"], snap["onion"]

    def _push_undo(self) -> None:
        self._undo.append(self._snapshot())
        if len(self._undo) > self._undo_limit:
            del self._undo[0]
        self._redo.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        return True

    # -- layers --------------------------------------------------------
    def add_layer(self, name: Optional[str] = None,
                  index: Optional[int] = None,
                  image: Optional[Image.Image] = None,
                  cel_index: Optional[int] = None, **state) -> Layer:
        cel = self._cel(cel_index)
        self._push_undo()
        layer = self._blank_layer(name or f"Layer {len(cel.layers) + 1}")
        if image is not None:
            layer.image = self._fit_image(image)
        for key in ("visible", "opacity", "locked", "blend_mode"):
            if key in state:
                setattr(layer, key, state[key])
        layer.__post_init__()
        if index is None:
            cel.layers.append(layer)
            index = len(cel.layers) - 1
        else:
            index = max(0, min(len(cel.layers), int(index)))
            cel.layers.insert(index, layer)
        if cel is self.active_cel:
            self.active_layer_index = index
        return layer

    def remove_layer(self, layer=None,
                     cel_index: Optional[int] = None) -> Layer:
        cel = self._cel(cel_index)
        if len(cel.layers) <= 1:
            raise ValueError("a cel must keep at least one layer")
        idx = (self.active_layer_index if layer is None
               and cel is self.active_cel
               else self._layer_index(cel, layer if layer is not None else -1))
        self._push_undo()
        removed = cel.layers.pop(idx)
        if cel is self.active_cel:
            self.active_layer_index = min(self.active_layer_index,
                                          len(cel.layers) - 1)
        return removed

    def duplicate_layer(self, layer=None,
                        cel_index: Optional[int] = None) -> Layer:
        cel = self._cel(cel_index)
        src = self.get_layer(layer, cel_index)
        self._push_undo()
        clone = Layer(src.name + " copy", src.image.copy(),
                      visible=src.visible, opacity=src.opacity,
                      locked=False, blend_mode=src.blend_mode)
        cel.layers.insert(cel.layers.index(src) + 1, clone)
        if cel is self.active_cel:
            self.active_layer_index = cel.layers.index(clone)
        return clone

    def move_layer(self, layer, new_index: int,
                   cel_index: Optional[int] = None) -> Layer:
        """Reorder a layer within its cel (0 = bottom)."""
        cel = self._cel(cel_index)
        idx = self._layer_index(cel, layer)
        new_index = max(0, min(len(cel.layers) - 1, int(new_index)))
        if idx == new_index:
            return cel.layers[idx]
        self._push_undo()
        moved = cel.layers.pop(idx)
        cel.layers.insert(new_index, moved)
        if cel is self.active_cel:
            self.active_layer_index = new_index
        return moved

    reorder_layer = move_layer

    def set_layer_visible(self, layer, visible: bool,
                          cel_index: Optional[int] = None) -> Layer:
        target = self.get_layer(layer, cel_index)
        self._push_undo()
        target.visible = bool(visible)
        return target

    def set_layer_opacity(self, layer, opacity: float,
                          cel_index: Optional[int] = None) -> Layer:
        target = self.get_layer(layer, cel_index)
        opacity = _clamp01(opacity)
        self._push_undo()
        target.opacity = opacity
        return target

    def set_layer_locked(self, layer, locked: bool,
                         cel_index: Optional[int] = None) -> Layer:
        target = self.get_layer(layer, cel_index)
        self._push_undo()
        target.locked = bool(locked)
        return target

    def set_layer_blend(self, layer, blend_mode: str,
                        cel_index: Optional[int] = None) -> Layer:
        if blend_mode not in BLEND_MODES:
            raise ValueError(f"blend_mode must be one of {BLEND_MODES}")
        target = self.get_layer(layer, cel_index)
        self._push_undo()
        target.blend_mode = blend_mode
        return target

    def rename_layer(self, layer, name: str,
                     cel_index: Optional[int] = None) -> Layer:
        target = self.get_layer(layer, cel_index)
        self._push_undo()
        target.name = str(name)
        return target

    def _editable(self, layer, cel_index) -> Layer:
        target = self.get_layer(layer, cel_index)
        if target.locked:
            raise LockedLayerError(f"layer {target.name!r} is locked")
        return target

    def clear_layer(self, layer=None,
                    cel_index: Optional[int] = None) -> Layer:
        target = self._editable(layer, cel_index)
        self._push_undo()
        target.image = Image.new("RGBA", self.size, (0, 0, 0, 0))
        return target

    def fill_layer(self, color, layer=None,
                   cel_index: Optional[int] = None) -> Layer:
        target = self._editable(layer, cel_index)
        rgba = _rgba(color)
        self._push_undo()
        target.image = Image.new("RGBA", self.size, rgba)
        return target

    # -- cels / exposure -------------------------------------------------
    def add_cel(self, name: Optional[str] = None,
                index: Optional[int] = None, exposure: int = 1,
                copy_layers_from: Optional[int] = None) -> Cel:
        if int(exposure) < 1:
            raise ValueError("cel exposure must be >= 1 frame")
        self._push_undo()
        if copy_layers_from is not None:
            src = self._cel(copy_layers_from)
            layers = [Layer(l.name, l.image.copy(), visible=l.visible,
                            opacity=l.opacity, locked=l.locked,
                            blend_mode=l.blend_mode) for l in src.layers]
        else:
            layers = [self._blank_layer("Layer 1")]
        cel = Cel(name or f"Cel {len(self.cels) + 1}", layers,
                  exposure=int(exposure))
        if index is None:
            self.cels.append(cel)
            index = len(self.cels) - 1
        else:
            index = max(0, min(len(self.cels), int(index)))
            self.cels.insert(index, cel)
        self.active_cel_index = index
        self.active_layer_index = len(cel.layers) - 1
        return cel

    def duplicate_cel(self, cel_index: Optional[int] = None) -> Cel:
        idx = self.active_cel_index if cel_index is None else int(cel_index)
        src = self._cel(idx)
        clone = self.add_cel(src.name + " copy", index=idx + 1,
                             exposure=src.exposure, copy_layers_from=idx)
        return clone

    def remove_cel(self, cel_index: Optional[int] = None) -> Cel:
        if len(self.cels) <= 1:
            raise ValueError("a document must keep at least one cel")
        idx = self.active_cel_index if cel_index is None else int(cel_index)
        self._cel(idx)
        self._push_undo()
        removed = self.cels.pop(idx)
        self.active_cel_index = min(self.active_cel_index,
                                    len(self.cels) - 1)
        self.active_layer_index = min(
            self.active_layer_index, len(self.active_cel.layers) - 1)
        return removed

    def set_exposure(self, cel_index: int, exposure: int) -> Cel:
        if int(exposure) < 1:
            raise ValueError("cel exposure must be >= 1 frame")
        cel = self._cel(cel_index)
        self._push_undo()
        cel.exposure = int(exposure)
        return cel

    @property
    def total_frames(self) -> int:
        """Timeline length in frames, exposures included."""
        return sum(c.exposure for c in self.cels)

    def frame_to_cel_index(self, frame: int) -> int:
        if not 0 <= int(frame) < self.total_frames:
            raise IndexError(f"frame out of range: {frame}")
        cursor = 0
        for i, cel in enumerate(self.cels):
            if cursor <= frame < cursor + cel.exposure:
                return i
            cursor += cel.exposure
        raise IndexError(f"frame out of range: {frame}")  # pragma: no cover

    def expanded_cel_indices(self) -> list[int]:
        """Cel index for every timeline frame (exposure expanded)."""
        out: list[int] = []
        for i, cel in enumerate(self.cels):
            out.extend([i] * cel.exposure)
        return out

    # -- strokes ---------------------------------------------------------
    @staticmethod
    def _stamp_mask(size: float, tool: str):
        """Alpha stamp (numpy float array 0..1) for one dab.

        Brush: soft radial falloff, full strength at the centre.
        Pencil / eraser: hard disc.
        """
        diameter = max(1, int(math.ceil(size)))
        if diameter % 2 == 0:
            diameter += 1  # odd diameter: dab centred on its pixel
        if diameter == 1:
            return _np.ones((1, 1), dtype=_np.float64)
        axis = _np.arange(diameter, dtype=_np.float64)
        centre = (diameter - 1) / 2.0
        yy, xx = _np.meshgrid(axis, axis, indexing="ij")
        dist = _np.sqrt((xx - centre) ** 2 + (yy - centre) ** 2)
        radius = size / 2.0
        if tool == "brush":
            # Solid core, feathered rim; centre stays exactly 1.
            mask = _np.clip((radius - dist) / max(1.0, radius * 0.5) + 0.5,
                            0.0, 1.0)
            mask[dist <= max(0.0, radius * 0.5)] = 1.0
            return mask
        return (dist <= radius).astype(_np.float64)

    def stroke(self, points: Sequence[Sequence[float]], tool: str = "brush",
               size: float = 8.0, opacity: float = 1.0,
               color=(0, 0, 0, 255), layer=None,
               cel_index: Optional[int] = None) -> int:
        """Paint/erase a polyline stroke; returns pixels touched.

        ``points`` are canvas coordinates.  Dabs are interpolated
        along segments so fast strokes have no gaps.  An active
        selection clips the stroke.  Locked layers raise
        :class:`LockedLayerError` and change nothing.
        """
        if tool not in TOOLS:
            raise ValueError(f"tool must be one of {TOOLS}")
        if float(size) <= 0:
            raise ValueError("brush size must be positive")
        opacity = _clamp01(opacity)
        rgba = _rgba(color)
        pts = [(float(p[0]), float(p[1])) for p in points]
        if not pts:
            raise ValueError("stroke needs at least one point")
        target = self._editable(layer, cel_index)
        if opacity == 0.0 or (tool != "eraser" and rgba[3] == 0):
            return 0
        self._push_undo()

        # Interpolate dab centres.
        spacing = max(0.5, float(size) / 4.0)
        dabs: list[tuple[float, float]] = [pts[0]]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dist = math.hypot(x1 - x0, y1 - y0)
            steps = max(1, int(math.ceil(dist / spacing)))
            for s in range(1, steps + 1):
                dabs.append((x0 + (x1 - x0) * s / steps,
                             y0 + (y1 - y0) * s / steps))

        if _np is None:  # pragma: no cover - numpy is a dependency
            return self._stroke_pil(target, dabs, tool, size, opacity, rgba)

        arr = _np.asarray(target.image).astype(_np.float64)
        stamp = self._stamp_mask(float(size), tool)
        diameter = stamp.shape[0]
        half = diameter // 2
        clip = (self.selection.clipped(self.width, self.height)
                if self.selection else None)
        touched = _np.zeros((self.height, self.width), dtype=bool)
        strength = opacity * (rgba[3] / 255.0 if tool != "eraser" else 1.0)
        for cx, cy in dabs:
            x0, y0 = int(round(cx)) - half, int(round(cy)) - half
            x1, y1 = x0 + diameter, y0 + diameter
            sx0, sy0 = max(0, -x0), max(0, -y0)
            dx0, dy0 = max(0, x0), max(0, y0)
            dx1, dy1 = min(self.width, x1), min(self.height, y1)
            if clip is not None:
                dx0, dy0 = max(dx0, clip.x), max(dy0, clip.y)
                dx1 = min(dx1, clip.x + clip.width)
                dy1 = min(dy1, clip.y + clip.height)
            if dx1 <= dx0 or dy1 <= dy0:
                continue
            sx0 += dx0 - max(0, x0)
            sy0 += dy0 - max(0, y0)
            mask = stamp[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
            alpha = (mask * strength)[..., None]
            region = arr[dy0:dy1, dx0:dx1]
            if tool == "eraser":
                region[..., 3:4] *= (1.0 - alpha)
            else:
                src_a = alpha
                dst_a = region[..., 3:4] / 255.0
                out_a = src_a + dst_a * (1.0 - src_a)
                src_rgb = _np.array(rgba[:3], dtype=_np.float64)
                safe = _np.where(out_a > 0, out_a, 1.0)
                region[..., :3] = (
                    src_rgb * src_a
                    + region[..., :3] * dst_a * (1.0 - src_a)) / safe
                region[..., 3:4] = out_a * 255.0
            touched[dy0:dy1, dx0:dx1] |= mask > 0
        target.image = Image.fromarray(
            _np.clip(_np.rint(arr), 0, 255).astype(_np.uint8), "RGBA")
        return int(touched.sum())

    def _stroke_pil(self, target, dabs, tool, size, opacity, rgba):  # pragma: no cover
        overlay = Image.new("RGBA", self.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        r = size / 2.0
        fill = rgba[:3] + (int(255 * opacity * rgba[3] / 255),)
        for cx, cy in dabs:
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
        if tool == "eraser":
            alpha = target.image.getchannel("A")
            cut = overlay.getchannel("A")
            target.image.putalpha(Image.composite(
                Image.new("L", self.size, 0), alpha, cut))
        else:
            target.image.alpha_composite(overlay)
        return len(dabs)

    # Convenience wrappers with editor-tool names.
    def brush_stroke(self, points, size=8.0, opacity=1.0,
                     color=(0, 0, 0, 255), **kw) -> int:
        return self.stroke(points, "brush", size, opacity, color, **kw)

    def pencil_stroke(self, points, size=2.0, opacity=1.0,
                      color=(0, 0, 0, 255), **kw) -> int:
        return self.stroke(points, "pencil", size, opacity, color, **kw)

    def eraser_stroke(self, points, size=8.0, opacity=1.0, **kw) -> int:
        return self.stroke(points, "eraser", size, opacity, **kw)

    # -- compositing / onion skin -----------------------------------------
    def composite(self, cel_index: Optional[int] = None,
                  background=None) -> Image.Image:
        """Flatten one cel's visible layers (blend + opacity) to RGBA."""
        cel = self._cel(cel_index)
        bg = self.background if background is None else _rgba(background)
        if _np is None:  # pragma: no cover
            out = Image.new("RGBA", self.size, bg)
            for layer in cel.layers:
                if layer.visible and layer.opacity > 0:
                    img = layer.image.copy()
                    if layer.opacity < 1:
                        img.putalpha(img.getchannel("A").point(
                            lambda a: int(a * layer.opacity)))
                    out.alpha_composite(img)
            return out
        base = _np.zeros((self.height, self.width, 4), dtype=_np.float64)
        base[..., 0], base[..., 1] = bg[0] / 255, bg[1] / 255
        base[..., 2], base[..., 3] = bg[2] / 255, bg[3] / 255
        for layer in cel.layers:
            if not layer.visible or layer.opacity <= 0:
                continue
            top = _np.asarray(layer.image).astype(_np.float64) / 255.0
            src_a = top[..., 3:4] * layer.opacity
            dst_a = base[..., 3:4]
            blended = _blend_rgb(base[..., :3], top[..., :3],
                                 layer.blend_mode)
            # Where the base is transparent there is nothing to blend
            # with, so the layer colour shows as-is.
            blended = _np.where(dst_a > 0, blended, top[..., :3])
            out_a = src_a + dst_a * (1.0 - src_a)
            safe = _np.where(out_a > 0, out_a, 1.0)
            base[..., :3] = (blended * src_a
                             + base[..., :3] * dst_a * (1.0 - src_a)) / safe
            base[..., 3:4] = out_a
        return Image.fromarray(
            _np.clip(_np.rint(base * 255), 0, 255).astype(_np.uint8), "RGBA")

    def onion_frames(self, cel_index: Optional[int] = None) -> list[dict]:
        """Neighbour cel descriptors used by onion skinning."""
        idx = self.active_cel_index if cel_index is None else int(cel_index)
        self._cel(idx)
        frames = []
        for step in range(1, self.onion.prev_count + 1):
            if idx - step >= 0:
                frames.append({
                    "cel_index": idx - step, "direction": "prev",
                    "distance": step,
                    "opacity": self.onion.prev_opacity / step,
                    "color": self.onion.prev_color})
        for step in range(1, self.onion.next_count + 1):
            if idx + step < len(self.cels):
                frames.append({
                    "cel_index": idx + step, "direction": "next",
                    "distance": step,
                    "opacity": self.onion.next_opacity / step,
                    "color": self.onion.next_color})
        return frames

    def set_onion_skin(self, enabled: Optional[bool] = None,
                       prev_count: Optional[int] = None,
                       next_count: Optional[int] = None,
                       prev_opacity: Optional[float] = None,
                       next_opacity: Optional[float] = None,
                       prev_color=None, next_color=None) -> OnionSkinSettings:
        settings = OnionSkinSettings(
            enabled=self.onion.enabled if enabled is None else bool(enabled),
            prev_count=(self.onion.prev_count if prev_count is None
                        else int(prev_count)),
            next_count=(self.onion.next_count if next_count is None
                        else int(next_count)),
            prev_opacity=(self.onion.prev_opacity if prev_opacity is None
                          else prev_opacity),
            next_opacity=(self.onion.next_opacity if next_opacity is None
                          else next_opacity),
            prev_color=self.onion.prev_color if prev_color is None else prev_color,
            next_color=self.onion.next_color if next_color is None else next_color)
        self.onion = settings
        return settings

    def onion_skin(self, cel_index: Optional[int] = None,
                   background=None) -> Image.Image:
        """Current cel over tinted ghosts of neighbouring cels.

        Previous cels are tinted ``prev_color``, next cels
        ``next_color``; opacity falls off with distance.  When onion
        skin is disabled this is exactly :meth:`composite`.
        """
        idx = self.active_cel_index if cel_index is None else int(cel_index)
        if not self.onion.enabled:
            return self.composite(idx, background=background)
        # Current cel over a TRANSPARENT base: compositing it over
        # the (possibly opaque) background first would bury the
        # ghosts under that background and onion skin would show
        # nothing -- stored but not displayed.
        current = self.composite(idx, background=(0, 0, 0, 0))
        bg = self.background if background is None else _rgba(background)
        out = Image.new("RGBA", self.size, bg)
        # Farthest ghosts first so nearer ones read stronger.
        for frame in sorted(self.onion_frames(idx),
                            key=lambda f: -f["distance"]):
            ghost = self.composite(frame["cel_index"],
                                   background=(0, 0, 0, 0))
            tint = Image.new("RGBA", self.size, _rgba(frame["color"]))
            alpha = ghost.getchannel("A").point(
                lambda a, o=frame["opacity"]: int(a * o))
            tint.putalpha(alpha)
            out.alpha_composite(tint)
        out.alpha_composite(current)
        return out

    # -- selection / transform / crop --------------------------------------
    def set_selection(self, x: int, y: int, width: int,
                      height: int) -> Selection:
        sel = Selection(int(x), int(y), int(width), int(height))
        clipped = sel.clipped(self.width, self.height)
        if clipped is None:
            raise ValueError("selection lies entirely outside the canvas")
        self.selection = clipped
        return clipped

    def clear_selection(self) -> None:
        self.selection = None

    def _require_selection(self) -> Selection:
        if self.selection is None:
            raise ValueError("no active selection")
        return self.selection

    def transform_selection(self, dx: float = 0.0, dy: float = 0.0,
                            scale_x: float = 1.0, scale_y: float = 1.0,
                            rotate_degrees: float = 0.0, layer=None,
                            cel_index: Optional[int] = None) -> Selection:
        """Move / scale / rotate the selected pixels of a layer.

        The selected region is lifted, transformed (scale then
        rotate about its centre), the original area cleared, and the
        result pasted at the offset position.  The selection follows
        the transformed region's bounding box.
        """
        sel = self._require_selection()
        if scale_x <= 0 or scale_y <= 0:
            raise ValueError("selection scale must be positive")
        target = self._editable(layer, cel_index)
        self._push_undo()
        region = target.image.crop(sel.box)
        draw = ImageDraw.Draw(target.image)
        draw.rectangle([sel.x, sel.y, sel.x + sel.width - 1,
                        sel.y + sel.height - 1], fill=(0, 0, 0, 0))
        new_w = max(1, int(round(sel.width * scale_x)))
        new_h = max(1, int(round(sel.height * scale_y)))
        if (new_w, new_h) != region.size:
            region = region.resize((new_w, new_h), Image.LANCZOS)
        if rotate_degrees:
            region = region.rotate(float(rotate_degrees), expand=True,
                                   resample=Image.BICUBIC)
        # Keep the region centre anchored, then apply the move offset.
        cx = sel.x + sel.width / 2.0 + dx
        cy = sel.y + sel.height / 2.0 + dy
        paste_x = int(round(cx - region.width / 2.0))
        paste_y = int(round(cy - region.height / 2.0))
        target.image.alpha_composite(region, (paste_x, paste_y))
        moved = Selection(paste_x, paste_y, region.width, region.height)
        clipped = moved.clipped(self.width, self.height)
        self.selection = clipped
        return clipped if clipped is not None else moved

    def move_selection(self, dx: float, dy: float, **kw) -> Selection:
        return self.transform_selection(dx=dx, dy=dy, **kw)

    def scale_selection(self, scale_x: float,
                        scale_y: Optional[float] = None, **kw) -> Selection:
        return self.transform_selection(
            scale_x=scale_x,
            scale_y=scale_x if scale_y is None else scale_y, **kw)

    def rotate_selection(self, degrees: float, **kw) -> Selection:
        return self.transform_selection(rotate_degrees=degrees, **kw)

    def crop(self, x: int, y: int, width: int, height: int) -> None:
        """Crop every cel/layer to a rectangle (canvas resizes)."""
        sel = Selection(int(x), int(y), int(width), int(height))
        clipped = sel.clipped(self.width, self.height)
        if clipped is None:
            raise ValueError("crop rectangle lies outside the canvas")
        self._push_undo()
        for cel in self.cels:
            for layer in cel.layers:
                layer.image = layer.image.crop(clipped.box)
        self.width, self.height = clipped.width, clipped.height
        self.selection = None

    def crop_to_selection(self) -> None:
        sel = self._require_selection()
        self.crop(sel.x, sel.y, sel.width, sel.height)

    def resize_canvas(self, width: int, height: int,
                      anchor: str = "top-left") -> None:
        if int(width) <= 0 or int(height) <= 0:
            raise ValueError("canvas width/height must be positive")
        if anchor not in ("top-left", "center"):
            raise ValueError("anchor must be 'top-left' or 'center'")
        self._push_undo()
        for cel in self.cels:
            for layer in cel.layers:
                canvas = Image.new("RGBA", (int(width), int(height)),
                                   (0, 0, 0, 0))
                offset = (0, 0) if anchor == "top-left" else (
                    (int(width) - self.width) // 2,
                    (int(height) - self.height) // 2)
                canvas.alpha_composite(layer.image, offset)
                layer.image = canvas
        self.width, self.height = int(width), int(height)
        self.selection = None

    # -- view ---------------------------------------------------------------
    def fit_to_viewport(self, viewport_w: int, viewport_h: int,
                        margin: float = 0.0) -> float:
        return self.view.fit(self.width, self.height,
                             viewport_w, viewport_h, margin)

    def set_zoom(self, zoom: float) -> float:
        return self.view.set_zoom(zoom)

    def zoom_at(self, screen_x: float, screen_y: float,
                factor: float) -> float:
        return self.view.zoom_at(screen_x, screen_y, factor)

    def pan_by(self, dx: float, dy: float) -> None:
        self.view.pan_by(dx, dy)

    # -- import ---------------------------------------------------------------
    def _fit_image(self, image: Image.Image, mode: str = "pad") -> Image.Image:
        """Return ``image`` as RGBA exactly canvas-sized.

        ``pad`` centres without scaling (cropping overflow),
        ``stretch`` resizes to the canvas, ``fit`` scales to fit.
        """
        img = image.convert("RGBA")
        if img.size == self.size:
            return img
        if mode == "stretch":
            return img.resize(self.size, Image.LANCZOS)
        if mode == "fit":
            scale = min(self.width / img.width, self.height / img.height)
            img = img.resize((max(1, round(img.width * scale)),
                              max(1, round(img.height * scale))),
                             Image.LANCZOS)
        elif mode != "pad":
            raise ValueError("fit mode must be 'pad', 'fit' or 'stretch'")
        canvas = Image.new("RGBA", self.size, (0, 0, 0, 0))
        canvas.alpha_composite(img, ((self.width - img.width) // 2,
                                     (self.height - img.height) // 2))
        return canvas

    @staticmethod
    def _load_image_file(path) -> Image.Image:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"image not found: {path}")
        with Image.open(path) as img:
            if img.format not in IMPORT_FORMATS:
                raise ValueError(
                    f"unsupported image format {img.format!r} for {path}; "
                    f"expected PNG, JPEG or WebP")
            img.load()
            return img.convert("RGBA")

    def import_image(self, path, as_layer: bool = True,
                     name: Optional[str] = None, mode: str = "pad",
                     cel_index: Optional[int] = None) -> Layer:
        """Import a PNG/JPEG/WebP as a new layer (or into a new cel)."""
        img = self._load_image_file(path)
        label = name or Path(path).stem
        if as_layer:
            return self.add_layer(label, image=self._fit_image(img, mode),
                                  cel_index=cel_index)
        cel = self.add_cel(label)
        layer = cel.layers[0]
        layer.name = label
        layer.image = self._fit_image(img, mode)
        return layer

    def import_sequence(self, source, mode: str = "pad",
                        exposure: int = 1,
                        replace_empty_first: bool = True) -> list[Cel]:
        """Import an image sequence as cels, in natural sort order.

        ``source`` is a directory (all PNG/JPEG/WebP inside) or an
        iterable of file paths.  Each image becomes one cel.
        """
        if isinstance(source, (str, os.PathLike)) and Path(source).is_dir():
            paths = [p for p in Path(source).iterdir()
                     if p.is_file() and p.suffix.lower()
                     in (".png", ".jpg", ".jpeg", ".webp")]
        else:
            paths = [Path(p) for p in source]
        paths.sort(key=_natural_key)
        if not paths:
            raise ValueError("image sequence is empty")
        images = [self._load_image_file(p) for p in paths]  # validate all
        self._push_undo()
        # Drop the pristine starter cel so a fresh document imports clean.
        if (replace_empty_first and len(self.cels) == 1
                and all(l.image.getbbox() is None
                        for l in self.cels[0].layers)):
            self.cels.clear()
        created = []
        for path, img in zip(paths, images):
            layer = Layer(path.stem, self._fit_image(img, mode))
            cel = Cel(path.stem, [layer], exposure=int(exposure))
            self.cels.append(cel)
            created.append(cel)
        self.active_cel_index = len(self.cels) - len(created)
        self.active_layer_index = 0
        return created

    # -- persistence: JSON manifest + PNG assets ------------------------------
    def _project_paths(self, path) -> tuple[Path, Path]:
        """(manifest path, assets dir) for a file or directory target."""
        path = Path(path)
        if path.suffix.lower() == ".json":
            return path, path.parent / f"{path.stem}_assets"
        return path / "project.json", path / "assets"

    def save_project(self, path) -> Path:
        """Save as JSON manifest + one PNG per layer; returns manifest."""
        manifest_path, assets_dir = self._project_paths(path)
        assets_dir.mkdir(parents=True, exist_ok=True)
        cels_meta = []
        for ci, cel in enumerate(self.cels):
            layers_meta = []
            for li, layer in enumerate(cel.layers):
                filename = f"cel{ci:03d}_layer{li:03d}_{layer.id[:8]}.png"
                buffer = io.BytesIO()
                layer.image.save(buffer, "PNG")
                data = buffer.getvalue()
                (assets_dir / filename).write_bytes(data)
                layers_meta.append({
                    "id": layer.id, "name": layer.name,
                    "visible": layer.visible, "opacity": layer.opacity,
                    "locked": layer.locked, "blend_mode": layer.blend_mode,
                    "asset": filename,
                    "sha256": hashlib.sha256(data).hexdigest()})
            cels_meta.append({"id": cel.id, "name": cel.name,
                              "exposure": cel.exposure,
                              "layers": layers_meta})
        manifest = {
            "format": "xsx-bitmap-project",
            "format_version": _FORMAT_VERSION,
            "name": self.name, "width": self.width, "height": self.height,
            "fps": self.fps, "background": list(self.background),
            "active_cel_index": self.active_cel_index,
            "active_layer_index": self.active_layer_index,
            "selection": (None if self.selection is None else {
                "x": self.selection.x, "y": self.selection.y,
                "width": self.selection.width,
                "height": self.selection.height}),
            "view": {"zoom": self.view.zoom, "pan_x": self.view.pan_x,
                     "pan_y": self.view.pan_y},
            "onion": {
                "enabled": self.onion.enabled,
                "prev_count": self.onion.prev_count,
                "next_count": self.onion.next_count,
                "prev_opacity": self.onion.prev_opacity,
                "next_opacity": self.onion.next_opacity,
                "prev_color": list(self.onion.prev_color),
                "next_color": list(self.onion.next_color)},
            "assets_dir": assets_dir.name,
            "cels": cels_meta,
        }
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        return manifest_path

    save = save_project

    @classmethod
    def load_project(cls, path) -> "BitmapEditor":
        """Load a project saved by :meth:`save_project`.

        ``path`` may be the manifest JSON or the project directory.
        Missing or hash-mismatched layer assets raise, never silently
        substitute blank pixels.
        """
        path = Path(path)
        manifest_path = path if path.suffix.lower() == ".json" \
            else path / "project.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"project manifest not found: {path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("format") != "xsx-bitmap-project":
            raise ValueError(f"not an xsx bitmap project: {manifest_path}")
        assets_dir = manifest_path.parent / manifest.get(
            "assets_dir", f"{manifest_path.stem}_assets")
        editor = cls(manifest["width"], manifest["height"],
                     name=manifest.get("name", "Untitled"),
                     fps=manifest.get("fps", 24.0),
                     background=tuple(manifest.get("background",
                                                   (0, 0, 0, 0))))
        cels = []
        for cel_meta in manifest["cels"]:
            layers = []
            for layer_meta in cel_meta["layers"]:
                asset = assets_dir / layer_meta["asset"]
                if not asset.is_file():
                    raise FileNotFoundError(
                        f"missing layer asset: {asset}")
                data = asset.read_bytes()
                expected = layer_meta.get("sha256")
                if expected and hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError(
                        f"layer asset hash mismatch: {asset}")
                with Image.open(io.BytesIO(data)) as img:
                    image = img.convert("RGBA")
                if image.size != editor.size:
                    raise ValueError(
                        f"layer asset {asset} is {image.size}, "
                        f"canvas is {editor.size}")
                layers.append(Layer(
                    layer_meta["name"], image, layer_meta["id"],
                    layer_meta.get("visible", True),
                    layer_meta.get("opacity", 1.0),
                    layer_meta.get("locked", False),
                    layer_meta.get("blend_mode", "normal")))
            cels.append(Cel(cel_meta["name"], layers, cel_meta["id"],
                            cel_meta.get("exposure", 1)))
        if not cels:
            raise ValueError("project contains no cels")
        editor.cels = cels
        editor.active_cel_index = min(
            manifest.get("active_cel_index", 0), len(cels) - 1)
        editor.active_layer_index = min(
            manifest.get("active_layer_index", 0),
            len(editor.active_cel.layers) - 1)
        sel = manifest.get("selection")
        editor.selection = (None if not sel else Selection(
            sel["x"], sel["y"], sel["width"], sel["height"]))
        view = manifest.get("view") or {}
        editor.view = ViewTransform(view.get("zoom", 1.0),
                                    view.get("pan_x", 0.0),
                                    view.get("pan_y", 0.0))
        onion = manifest.get("onion") or {}
        if onion:
            editor.onion = OnionSkinSettings(
                onion.get("enabled", True), onion.get("prev_count", 1),
                onion.get("next_count", 1), onion.get("prev_opacity", 0.4),
                onion.get("next_opacity", 0.4),
                tuple(onion.get("prev_color", (255, 0, 0, 255))),
                tuple(onion.get("next_color", (0, 200, 0, 255))))
        editor._undo.clear()
        editor._redo.clear()
        return editor

    load = load_project

    # -- canonical dict serialization (Project schema v2) --------------------
    def validate_state(self) -> None:
        """Raise ValueError if directly-mutated state is incoherent
        (empty cels/layers, duplicate ids, wrong-sized layer pixels,
        active indices out of range).  Called by ``to_dict`` so a
        broken document is never serialized silently."""
        if not self.cels:
            raise ValueError("bitmap document has no cels")
        cel_ids = [c.id for c in self.cels]
        if len(set(cel_ids)) != len(cel_ids):
            raise ValueError("duplicate bitmap cel ids")
        for cel in self.cels:
            if not cel.layers:
                raise ValueError(f"bitmap cel {cel.name!r} has no layers")
            layer_ids = [layer.id for layer in cel.layers]
            if len(set(layer_ids)) != len(layer_ids):
                raise ValueError(
                    f"duplicate bitmap layer ids in cel {cel.name!r}")
            for layer in cel.layers:
                if layer.image.size != self.size:
                    raise ValueError(
                        f"bitmap layer {layer.name!r} is "
                        f"{layer.image.size}, canvas is {self.size}; "
                        "resize/crop through the editor API")
        if not 0 <= self.active_cel_index < len(self.cels):
            raise ValueError("bitmap active_cel_index out of range")
        if not 0 <= self.active_layer_index < len(self.active_cel.layers):
            raise ValueError("bitmap active_layer_index out of range")

    def to_dict(self) -> dict:
        """Self-contained dict form: every layer's real pixels as
        base64 PNG plus its sha256.  This is what
        ``Project.to_dict()[\"bitmap\"]`` stores, so strokes survive
        a project save/reopen exactly (no sidecar files needed)."""
        self.validate_state()
        cels = []
        for cel in self.cels:
            layers = []
            for layer in cel.layers:
                buffer = io.BytesIO()
                layer.image.convert("RGBA").save(buffer, "PNG")
                data = buffer.getvalue()
                layers.append({
                    "id": layer.id, "name": layer.name,
                    "visible": bool(layer.visible),
                    "opacity": layer.opacity, "locked": bool(layer.locked),
                    "blend_mode": layer.blend_mode,
                    "png_base64": base64.b64encode(data).decode("ascii"),
                    "sha256": hashlib.sha256(data).hexdigest()})
            cels.append({"id": cel.id, "name": cel.name,
                         "exposure": cel.exposure, "layers": layers})
        return {
            "format": "xsx-bitmap", "format_version": _FORMAT_VERSION,
            "name": self.name, "width": self.width, "height": self.height,
            "fps": self.fps, "background": list(self.background),
            "active_cel_index": self.active_cel_index,
            "active_layer_index": self.active_layer_index,
            "selection": (None if self.selection is None else {
                "x": self.selection.x, "y": self.selection.y,
                "width": self.selection.width,
                "height": self.selection.height}),
            "view": {"zoom": self.view.zoom, "pan_x": self.view.pan_x,
                     "pan_y": self.view.pan_y},
            "onion": {
                "enabled": self.onion.enabled,
                "prev_count": self.onion.prev_count,
                "next_count": self.onion.next_count,
                "prev_opacity": self.onion.prev_opacity,
                "next_opacity": self.onion.next_opacity,
                "prev_color": list(self.onion.prev_color),
                "next_color": list(self.onion.next_color)},
            "cels": cels,
        }

    @classmethod
    def from_dict(cls, data) -> "BitmapEditor":
        """Rebuild from :meth:`to_dict`.  Invalid data (bad base64,
        hash mismatch, wrong layer size, unknown version, missing
        cels/layers) raises ValueError naming the problem; nothing
        is silently replaced with blank pixels."""
        if not isinstance(data, dict):
            raise ValueError(
                f"bitmap data must be an object, got {type(data).__name__}")
        version = data.get("format_version", _FORMAT_VERSION)
        if version != _FORMAT_VERSION:
            raise ValueError(
                f"unsupported bitmap format_version {version!r}; "
                f"this build reads {_FORMAT_VERSION}")
        try:
            editor = cls(data["width"], data["height"],
                         name=data.get("name", "Untitled"),
                         fps=data.get("fps", 24.0),
                         background=tuple(data.get("background",
                                                   (0, 0, 0, 0))))
        except KeyError as exc:
            raise ValueError(f"bitmap data missing {exc}") from exc
        raw_cels = data.get("cels")
        if not isinstance(raw_cels, list) or not raw_cels:
            raise ValueError("bitmap data must contain a non-empty "
                             "'cels' list")
        cels = []
        for cel_meta in raw_cels:
            if not isinstance(cel_meta, dict) \
                    or not isinstance(cel_meta.get("layers"), list) \
                    or not cel_meta["layers"]:
                raise ValueError(
                    "each bitmap cel must be an object with a "
                    "non-empty 'layers' list")
            layers = []
            for layer_meta in cel_meta["layers"]:
                if not isinstance(layer_meta, dict) \
                        or "png_base64" not in layer_meta:
                    raise ValueError(
                        "each bitmap layer must carry 'png_base64' pixels")
                try:
                    raw = base64.b64decode(layer_meta["png_base64"],
                                           validate=True)
                except Exception as exc:
                    raise ValueError(
                        f"bitmap layer {layer_meta.get('name')!r} "
                        f"png_base64 is not valid base64: {exc}") from exc
                expected = layer_meta.get("sha256")
                if expected and hashlib.sha256(raw).hexdigest() != expected:
                    raise ValueError(
                        f"bitmap layer {layer_meta.get('name')!r} "
                        "pixel hash mismatch; data was edited or "
                        "corrupted")
                try:
                    with Image.open(io.BytesIO(raw)) as img:
                        img.load()
                        image = img.convert("RGBA")
                except Exception as exc:
                    raise ValueError(
                        f"bitmap layer {layer_meta.get('name')!r} "
                        f"pixels are not a readable PNG: {exc}") from exc
                if image.size != editor.size:
                    raise ValueError(
                        f"bitmap layer {layer_meta.get('name')!r} is "
                        f"{image.size}, canvas is {editor.size}")
                layers.append(Layer(
                    layer_meta.get("name", "Layer"), image,
                    layer_meta.get("id") or uuid.uuid4().hex[:12],
                    bool(layer_meta.get("visible", True)),
                    layer_meta.get("opacity", 1.0),
                    bool(layer_meta.get("locked", False)),
                    layer_meta.get("blend_mode", "normal")))
            cels.append(Cel(cel_meta.get("name", "Cel"), layers,
                            cel_meta.get("id") or uuid.uuid4().hex[:12],
                            cel_meta.get("exposure", 1)))
        editor.cels = cels
        active_cel = data.get("active_cel_index", 0)
        active_layer = data.get("active_layer_index", 0)
        if isinstance(active_cel, bool) or not isinstance(active_cel, int) \
                or not 0 <= active_cel < len(cels):
            raise ValueError(
                f"bitmap active_cel_index {active_cel!r} out of range")
        if isinstance(active_layer, bool) \
                or not isinstance(active_layer, int) \
                or not 0 <= active_layer < len(cels[active_cel].layers):
            raise ValueError(
                f"bitmap active_layer_index {active_layer!r} out of range")
        editor.active_cel_index = active_cel
        editor.active_layer_index = active_layer
        sel = data.get("selection")
        editor.selection = (None if not sel else Selection(
            sel["x"], sel["y"], sel["width"], sel["height"]))
        view = data.get("view") or {}
        editor.view = ViewTransform(view.get("zoom", 1.0),
                                    view.get("pan_x", 0.0),
                                    view.get("pan_y", 0.0))
        onion = data.get("onion") or {}
        if onion:
            editor.onion = OnionSkinSettings(
                bool(onion.get("enabled", True)),
                onion.get("prev_count", 1), onion.get("next_count", 1),
                onion.get("prev_opacity", 0.4),
                onion.get("next_opacity", 0.4),
                tuple(onion.get("prev_color", (255, 0, 0, 255))),
                tuple(onion.get("next_color", (0, 200, 0, 255))))
        editor._undo.clear()
        editor._redo.clear()
        editor.validate_state()
        return editor

    def content_hash(self) -> str:
        return hashlib.sha256(json.dumps(
            self.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()

    # -- export -----------------------------------------------------------------
    def export_png_sequence(self, directory, prefix: str = "frame_",
                            start: int = 0, expand_exposure: bool = True,
                            background=None) -> list[Path]:
        """Write composited frames as ``<prefix>0000.png`` … .

        With ``expand_exposure`` (default) a cel held for N frames is
        written N times, matching the timeline.
        """
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        indices = (self.expanded_cel_indices() if expand_exposure
                   else list(range(len(self.cels))))
        written = []
        for offset, cel_index in enumerate(indices):
            frame = self.composite(cel_index, background=background)
            out = directory / f"{prefix}{start + offset:04d}.png"
            frame.save(out, "PNG")
            written.append(out)
        return written

    def export_mp4(self, path, fps: Optional[float] = None,
                   background=(255, 255, 255, 255),
                   ffmpeg: Optional[str] = None) -> Path:
        """Encode the timeline to MP4 via ffmpeg (H.264, yuv420p).

        Raises :class:`RuntimeError` honestly when ffmpeg is not
        installed instead of writing a fake file.
        """
        exe = ffmpeg or shutil.which("ffmpeg")
        if exe and not Path(exe).is_file() and not shutil.which(exe):
            exe = None
        if not exe:
            raise RuntimeError(
                "ffmpeg is not available on PATH; MP4 export is "
                "unavailable (PNG sequence export still works)")
        rate = float(fps if fps is not None else self.fps)
        if rate <= 0:
            raise ValueError("fps must be positive")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="xsx-frames-") as tmp:
            self.export_png_sequence(tmp, background=background)
            # yuv420p needs even dimensions; pad, never distort.
            pad_w = self.width + (self.width % 2)
            pad_h = self.height + (self.height % 2)
            cmd = [exe, "-y", "-framerate", str(rate),
                   "-i", str(Path(tmp) / "frame_%04d.png"),
                   "-vf", f"pad={pad_w}:{pad_h}",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p",
                   "-r", str(rate), str(path)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(
                    f"ffmpeg failed ({result.returncode}): "
                    f"{result.stderr.strip()[-500:]}")
        return path


# The document is the editor; both names read naturally at call sites.
BitmapDocument = BitmapEditor
