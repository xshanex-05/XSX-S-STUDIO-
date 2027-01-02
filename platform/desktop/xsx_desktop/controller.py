"""Headless-testable XSX Studio desktop controller.

All UI actions go through this class; Tkinter (app.py) is only a view.
Every project mutation is undoable: a snapshot of the project dict is
pushed before the change, validation failure rolls the change back,
and the undo/redo stacks persist in a sidecar history file next to
the project so undo still works after save + reopen.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from xsx import (Asset, Canvas2D, CelSequence, Element2D, Key, Motion,
                 Placement, Project, TimelineLayer)
from xsx.audio_analysis import (analyze_wav, mix_wavs,
                                peaks_from_samples, read_wav_samples)
from xsx.errors import ValidationError
from xsx.look import LightSpec, MaterialSpec
from xsx.specs import AudioClipSpec, AudioTrackSpec

try:
    from . import installer as _installer
    from .integration import BackgroundJob, IntegrationMixin
    from .templates import build_template, template_catalog
except ImportError:  # run as a loose module, not a package
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import installer as _installer  # type: ignore
    from integration import BackgroundJob, IntegrationMixin  # type: ignore
    from templates import build_template, template_catalog  # type: ignore

INTERPOLATIONS = ("stepped", "linear", "smooth", "ease_in", "ease_out",
                  "ease_in_out", "ease_in_back", "ease_out_back",
                  "ease_in_out_back", "bounce", "spring")
SHAPE_KINDS = ("rect", "circle", "ellipse", "polygon", "line", "text")
HISTORY_NAME = ".xsx-editor-history.json"
_HISTORY_CAP = 50
# Production 2D / timeline editor (this module only; the core model
# is untouched).  Bitmap cel layers live in Asset.metadata
# ["cel_editor"] (base64 PNG per layer + recorded strokes) so they
# persist in the .xsx.json, ride the undo snapshots, and flatten to
# the asset's real PNG file whenever the project is saved to disk.
# Editor-only timeline state (extra track types, flags, clip pan,
# cel placement) lives in Project.metadata["editor_timeline"];
# motion placements and audio tracks/clips stay in the core models
# so sampling and mixdown keep working.
BRUSH_TOOLS = ("brush", "pencil", "eraser")
TRACK_TYPES = ("motion", "cel", "audio", "image", "video", "text",
               "effect")
AUDIO_TRACK_KINDS = ("music", "dialogue", "effects", "ambience")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


def parse_color(value):
    """'#rrggbb' / (r,g,b) 0..1 / None -> tuple or None.

    Tuple channels are clamped to 0..1 (0..255 once scaled), the
    same clamp color_hex applies, so out-of-range input round-trips
    instead of failing core colour validation downstream."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) != 6:
            raise ValidationError(f"colour {value!r} must be #rrggbb")
        try:
            return tuple(int(text[i:i + 2], 16) / 255.0
                         for i in (0, 2, 4))
        except ValueError:
            raise ValidationError(f"colour {value!r} must be #rrggbb")
    try:
        channels = tuple(float(c) for c in value)
    except (TypeError, ValueError):
        raise ValidationError(
            f"colour {value!r} must be #rrggbb or an (r, g, b) tuple")
    if len(channels) != 3 or any(c != c or c in (float("inf"),
                                                 float("-inf"))
                                 for c in channels):
        raise ValidationError(
            f"colour {value!r} must be #rrggbb or an (r, g, b) tuple")
    return tuple(max(0.0, min(1.0, c)) for c in channels)


def color_hex(value):
    if not value:
        return ""
    return "#" + "".join(
        f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in value)


def _finite(value, name):
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a number, got {value!r}")
    if not math.isfinite(out):
        raise ValidationError(f"{name} must be finite, got {value!r}")
    return out


def parse_rgba(value, opacity=1.0):
    """Colour + opacity -> (r, g, b, a) bytes.  Accepts #rrggbb,
    #rrggbbaa, (r,g,b) / (r,g,b,a) in 0..1."""
    opacity = _finite(opacity, "opacity")
    if not 0.0 <= opacity <= 1.0:
        raise ValidationError("opacity must be in 0..1")
    alpha = 1.0
    if isinstance(value, str) and len(value.strip().lstrip("#")) == 8:
        text = value.strip().lstrip("#")
        rgb = parse_color("#" + text[:6])
        try:
            alpha = int(text[6:], 16) / 255.0
        except ValueError:
            raise ValidationError(f"colour {value!r} must be #rrggbbaa")
    elif value is not None and not isinstance(value, str) \
            and len(tuple(value)) == 4:
        channels = tuple(float(c) for c in value)
        rgb = parse_color(channels[:3])
        alpha = max(0.0, min(1.0, channels[3]))
    else:
        rgb = parse_color(value)
    if rgb is None:
        raise ValidationError("a colour is required")
    return tuple(round(c * 255) for c in rgb) + \
        (round(alpha * opacity * 255),)


def normalize_stroke(tool="brush", points=(), size=8.0, opacity=1.0,
                     colour="#000000", color=None):
    """Validated stroke dict (the recorded stroke model)."""
    if color is not None:
        colour = color
    tool = str(tool).lower()
    if tool not in BRUSH_TOOLS:
        raise ValidationError(f"tool must be one of {BRUSH_TOOLS}")
    size = _finite(size, "brush size")
    if not 0.5 <= size <= 512:
        raise ValidationError("brush size must be in 0.5..512 px")
    opacity = _finite(opacity, "opacity")
    if not 0.0 < opacity <= 1.0:
        raise ValidationError("stroke opacity must be in (0, 1]")
    pts = []
    for point in points or ():
        try:
            x, y = point
        except (TypeError, ValueError):
            raise ValidationError(
                f"stroke points must be (x, y) pairs, got {point!r}")
        pts.append([_finite(x, "point x"), _finite(y, "point y")])
    if not pts:
        raise ValidationError("a stroke needs at least one point")
    rgba = parse_rgba(colour, opacity) if tool != "eraser" \
        else (0, 0, 0, round(opacity * 255))
    return {"tool": tool, "points": pts, "size": size,
            "opacity": opacity,
            "colour": color_hex(tuple(c / 255 for c in rgba[:3])),
            "rgba": list(rgba)}


def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError as exc:
        raise RuntimeError(
            f"Pillow is required for bitmap cels: install "
            f"\"{_installer.PILLOW_SPEC}\" into this Python") from exc
    return Image, ImageDraw, ImageFilter


def apply_stroke_to_image(image, stroke):
    """Draw one normalized stroke onto an RGBA PIL image in place.

    Brush = soft-edged (blurred alpha), pencil = hard-edged,
    eraser = destination-out scaled by opacity.  Dabs are
    interpolated along the polyline so fast strokes have no gaps.
    """
    Image, ImageDraw, ImageFilter = _pil()
    stroke = normalize_stroke(stroke.get("tool", "brush"),
                              stroke["points"], stroke["size"],
                              stroke["opacity"], stroke["colour"])
    rgba = tuple(stroke["rgba"])
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    radius = stroke["size"] / 2.0
    pts = [tuple(p) for p in stroke["points"]]
    dabs = [pts[0]]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        steps = max(1, int(math.hypot(x2 - x1, y2 - y1)
                           / max(1.0, radius * 0.5)))
        dabs += [(x1 + (x2 - x1) * i / steps,
                  y1 + (y2 - y1) * i / steps)
                 for i in range(1, steps + 1)]
    for x, y in dabs:
        draw.ellipse([x - radius, y - radius, x + radius, y + radius],
                     fill=rgba)
    if len(pts) > 1:
        draw.line(pts, fill=rgba, width=max(1, round(stroke["size"])),
                  joint="curve")
    if stroke["tool"] == "brush" and radius > 1.5:
        overlay = overlay.filter(
            ImageFilter.GaussianBlur(radius * 0.35))
        # Blur also fades the middle; restore authored opacity cap.
        alpha = overlay.split()[3].point(
            lambda a: min(rgba[3], int(a * 1.6)))
        overlay.putalpha(alpha)
    if stroke["tool"] == "eraser":
        mask = overlay.split()[3]
        keep = mask.point(lambda a: 255 - a)
        image.putalpha(_multiply_alpha(image.split()[3], keep))
    else:
        image.alpha_composite(overlay)
    return image


def _multiply_alpha(a, b):
    Image, _draw, _filter = _pil()
    return Image.frombytes(
        "L", a.size,
        bytes(x * y // 255 for x, y in zip(a.tobytes(), b.tobytes())))


def _scale_alpha(image, factor):
    if factor >= 1.0:
        return image
    out = image.copy()
    out.putalpha(out.split()[3].point(
        lambda a: int(a * max(0.0, factor))))
    return out


def _tint_image(image, rgb):
    Image, _draw, _filter = _pil()
    solid = Image.new("RGBA", image.size, tuple(rgb) + (255,))
    solid.putalpha(image.split()[3])
    return solid


def _png_b64(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _image_from_b64(text, size=None):
    Image, _draw, _filter = _pil()
    if not text:
        return Image.new("RGBA", size or (1, 1), (0, 0, 0, 0))
    img = Image.open(io.BytesIO(base64.b64decode(text))).convert("RGBA")
    img.load()
    if size and img.size != tuple(size):
        canvas = Image.new("RGBA", tuple(size), (0, 0, 0, 0))
        canvas.alpha_composite(img)
        return canvas
    return img


def cel_editor_data(asset):
    """Bitmap-layer data dict for an asset, or None."""
    data = (asset.metadata or {}).get("cel_editor")
    return data if isinstance(data, dict) and data.get("layers") else None


def composite_editor_data(data, background="keep"):
    """Flatten cel_editor_data -> RGBA PIL image.  ``background``:
    'keep' (authored, None = transparent), None (force transparent)
    or a colour."""
    Image, _draw, _filter = _pil()
    size = (int(data["width"]), int(data["height"]))
    bg = data.get("background") if background == "keep" else background
    fill = parse_rgba(bg) if bg else (0, 0, 0, 0)
    out = Image.new("RGBA", size, fill)
    for layer in data["layers"]:
        if not layer.get("visible", True):
            continue
        img = _image_from_b64(layer.get("image"), size)
        out.alpha_composite(
            _scale_alpha(img, float(layer.get("opacity", 1.0))))
    return out


@dataclass
class ViewTransform:
    """Zoom/pan/fit math for the 2D viewport (canvas px <-> screen
    px).  ``fit`` letterboxes, ``zoom_at`` keeps the canvas point
    under the cursor fixed, ``pan_by`` shifts the offset."""
    canvas_width: float = 1920.0
    canvas_height: float = 1080.0
    view_width: float = 960.0
    view_height: float = 540.0
    scale: float = 0.5
    offset_x: float = 0.0
    offset_y: float = 0.0

    def __post_init__(self):
        for name in ("canvas_width", "canvas_height", "view_width",
                     "view_height", "scale"):
            value = _finite(getattr(self, name), name)
            if value <= 0:
                raise ValidationError(f"{name} must be > 0")
            setattr(self, name, value)
        self.offset_x = _finite(self.offset_x, "offset_x")
        self.offset_y = _finite(self.offset_y, "offset_y")

    def fit(self, view_width=None, view_height=None, margin=0.0):
        if view_width is not None:
            self.view_width = _finite(view_width, "view_width")
        if view_height is not None:
            self.view_height = _finite(view_height, "view_height")
        if self.view_width <= 0 or self.view_height <= 0:
            raise ValidationError("view size must be > 0")
        self.scale = min((self.view_width - 2 * margin)
                         / self.canvas_width,
                         (self.view_height - 2 * margin)
                         / self.canvas_height)
        if self.scale <= 0:
            raise ValidationError("view too small for margin")
        self.offset_x = (self.view_width
                         - self.canvas_width * self.scale) / 2
        self.offset_y = (self.view_height
                         - self.canvas_height * self.scale) / 2
        return self

    def canvas_to_screen(self, x, y):
        return (self.offset_x + _finite(x, "x") * self.scale,
                self.offset_y + _finite(y, "y") * self.scale)

    def screen_to_canvas(self, x, y):
        return ((_finite(x, "x") - self.offset_x) / self.scale,
                (_finite(y, "y") - self.offset_y) / self.scale)

    def zoom_at(self, factor, screen_x=None, screen_y=None):
        factor = _finite(factor, "zoom factor")
        if factor <= 0:
            raise ValidationError("zoom factor must be > 0")
        cx = self.view_width / 2 if screen_x is None else screen_x
        cy = self.view_height / 2 if screen_y is None else screen_y
        canvas_x, canvas_y = self.screen_to_canvas(cx, cy)
        self.scale = max(0.01, min(64.0, self.scale * factor))
        self.offset_x = cx - canvas_x * self.scale
        self.offset_y = cy - canvas_y * self.scale
        return self

    def set_zoom(self, scale, screen_x=None, screen_y=None):
        scale = _finite(scale, "zoom")
        if scale <= 0:
            raise ValidationError("zoom must be > 0")
        return self.zoom_at(scale / self.scale, screen_x, screen_y)

    def pan_by(self, dx, dy):
        self.offset_x += _finite(dx, "pan dx")
        self.offset_y += _finite(dy, "pan dy")
        return self

    @property
    def rect(self):
        """(x, y, w, h) of the canvas on screen."""
        return (self.offset_x, self.offset_y,
                self.canvas_width * self.scale,
                self.canvas_height * self.scale)

    def to_dict(self):
        return {"canvas_width": self.canvas_width,
                "canvas_height": self.canvas_height,
                "view_width": self.view_width,
                "view_height": self.view_height, "scale": self.scale,
                "zoom": self.scale, "offset_x": self.offset_x,
                "offset_y": self.offset_y, "rect": list(self.rect)}


def natural_sort_key(path):
    return [int(p) if p.isdigit() else p.lower()
            for p in re.split(r"(\d+)", Path(path).name)]


class BlenderBridge:
    """Detect/launch Blender, the optional 3D backend."""

    def __init__(self, executable=None):
        self._explicit = executable
        self._detected = None
        self.process = None

    @property
    def executable(self):
        if self._explicit:
            return self._explicit
        if self._detected is None:
            self._detected = _installer.detect_blender()
        return self._detected.get("path")

    def status(self):
        path = self.executable
        version = (self._detected or {}).get("version") \
            if not self._explicit else None
        return {"available": bool(path and Path(path).exists()),
                "path": path, "version": version,
                "running": bool(self.process
                                and self.process.poll() is None)}

    def launch(self, blend=None):
        if not self.status()["available"]:
            raise RuntimeError(
                "Blender not found. Install Blender 5.2 or set "
                "XSX_BLENDER to the blender executable.")
        cmd = [self.executable] + ([str(blend)] if blend else [])
        self.process = subprocess.Popen(cmd)
        return self.status()

    def run_script(self, script, blend=None, timeout=120):
        if not self.status()["available"]:
            raise RuntimeError("Blender not found")
        cmd = [self.executable, "-b"] + \
            ([str(blend)] if blend else []) + ["--python", str(script)]
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=timeout)
        return {"returncode": result.returncode,
                "stdout": result.stdout[-8000:],
                "stderr": result.stderr[-4000:]}


def cel_index_at(sequence, time):
    """Index ``CelSequence.asset_at(time)`` resolves to (same math,
    index instead of asset id; playback/onion need the position)."""
    if time < 0:
        raise ValidationError("time must be >= 0")
    index = int(time * sequence.pose_fps) // sequence.hold
    if sequence.loop:
        return index % len(sequence.asset_ids)
    return min(index, len(sequence.asset_ids) - 1)


def onion_entries(sequence, index, previous=1, next=1, opacity=0.35):
    """Onion-skin neighbours of cel ``index``: previous/next entries
    with decaying opacity.  Looping sequences wrap; non-looping
    sequences simply omit neighbours past either end."""
    for name, count in (("previous", previous), ("next", next)):
        if isinstance(count, bool) or not isinstance(count, int) \
                or count < 0:
            raise ValidationError(f"onion {name} count must be an int >= 0")
    if not 0 < float(opacity) <= 1:
        raise ValidationError("onion opacity must be in (0, 1]")
    total = len(sequence.asset_ids)

    def entries(direction, count, role):
        found = []
        for distance in range(1, count + 1):
            neighbour = index + direction * distance
            if sequence.loop:
                neighbour %= total
                if neighbour == index:
                    continue  # 1-cel loop: neighbour is itself
            elif not 0 <= neighbour < total:
                break
            found.append({"index": neighbour,
                          "asset_id": sequence.asset_ids[neighbour],
                          "role": role, "distance": distance,
                          "opacity": float(opacity) * 0.6 ** (distance - 1)})
        return found

    return {"previous": entries(-1, previous, "previous"),
            "next": entries(1, next, "next")}


def viewport_items(project, time, onion_skin=False):
    """Real draw primitives from project data at ``time``.

    2D: canvas elements resolved through their animation bindings,
    then each cel sequence's current frame (``asset_at``) on top;
    with ``onion_skin`` the previous/next cels are emitted first as
    translucent ``cel_onion`` ghosts.  Cel items carry the asset id
    (image bytes are not decoded here; views draw a labelled frame).
    3D: scene-graph node locations projected (x,z) plus rig bone
    segments (head->tail, x,z).  Coordinates are normalised 0..1
    (y down) so Tk canvas and PIL frame render share one source.
    """
    items = []
    if project is None:
        return items
    sample = project.sample(time)
    pose = sample.get("pose", {}) or {}
    if getattr(project, "canvas", None):
        cv = project.canvas
        for el in cv.ordered_elements():
            r = el.resolved(pose)
            if not r.visible or r.opacity <= 0:
                continue
            items.append({
                "kind": r.kind, "id": r.id, "x": r.x / cv.width,
                "y": r.y / cv.height,
                "w": max(r.width, 1) * r.scale_x / cv.width,
                "h": max(r.height, 1) * r.scale_y / cv.height,
                "fill": list(r.fill) if r.fill else [0.5, 0.5, 0.5],
                "stroke": list(r.stroke) if r.stroke else None,
                "stroke_width": r.stroke_width,
                "opacity": r.opacity, "rotation": r.rotation_deg,
                "text": r.text, "font": r.font_size / cv.height,
                "points": [[(r.x + px) / cv.width,
                            (r.y + py) / cv.height]
                           for px, py in r.points]})
        editor = (project.metadata or {}).get("editor_timeline") or {}
        flags = editor.get("flags") or {}
        placements = editor.get("cel_placements") or {}
        for seq in cv.cels:
            if not (flags.get(f"cel:{seq.id}") or {}).get("visible", True):
                continue
            place = placements.get(seq.id) or {}
            local = time - float(place.get("start", 0.0)) \
                + float(place.get("source_in", 0.0))
            if local < 0 or (place.get("duration") is not None
                             and time - float(place.get("start", 0.0))
                             >= float(place["duration"])):
                continue
            index = cel_index_at(seq, local)
            ghosts = onion_entries(seq, index) if onion_skin else \
                {"previous": [], "next": []}
            # Ghosts under the current cel; previous tinted warm,
            # next cool, the standard onion-skin convention.
            layers = [(g, "cel_onion",
                       [0.9, 0.35, 0.3] if g["role"] == "previous"
                       else [0.3, 0.8, 0.45])
                      for g in ghosts["previous"] + ghosts["next"]]
            layers.append(({"index": index,
                            "asset_id": seq.asset_at(local),
                            "role": "current", "opacity": 1.0},
                           "cel", [0.45, 0.55, 0.9]))
            for entry, kind, fill in layers:
                items.append({
                    "kind": kind, "id": seq.id,
                    "asset_id": entry["asset_id"],
                    "cel_index": entry["index"], "role": entry["role"],
                    "x": seq.x / cv.width, "y": seq.y / cv.height,
                    "w": seq.width / cv.width,
                    "h": seq.height / cv.height,
                    "fill": fill, "stroke": fill, "stroke_width": 2,
                    "opacity": entry["opacity"], "rotation": 0,
                    "text": entry["asset_id"],
                    "font": 28.0 / cv.height, "points": []})
        return items
    def proj(p):  # 3D front projection, world x -2..2, z 0..2.2
        return [(p[0] + 2) / 4.0, 1.0 - (p[2] / 2.2)]

    for scene in project.scenes:
        for node in scene.graph:
            x, y = proj(node.transform.location)
            items.append({"kind": "node", "id": node.id, "x": x - 0.02,
                          "y": y - 0.02, "w": 0.04, "h": 0.04,
                          "fill": [0.2, 0.45, 0.8], "opacity": 1.0,
                          "rotation": 0, "text": node.id, "font": 0.025,
                          "points": []})
    for ch in project.characters:
        for bone in ch.rig.bones:
            items.append({"kind": "bone", "id": bone.name,
                          "points": [proj(bone.head), proj(bone.tail)],
                          "fill": [0.62, 0.85, 1.0], "opacity": 1.0,
                          "text": "", "x": 0, "y": 0, "w": 0, "h": 0,
                          "rotation": 0, "font": 0})
    shot = sample.get("shot") or {}
    if shot:
        items.append({"kind": "label", "id": "shot", "x": 0.03, "y": 0.93,
                      "w": 0, "h": 0, "fill": [0.62, 0.85, 1.0],
                      "opacity": 1.0, "rotation": 0,
                      "text": f"shot {shot.get('shot_id')} cam "
                              f"{shot.get('camera_id')} lens "
                              f"{shot.get('lens_mm')}mm",
                      "font": 0.03, "points": []})
    return items


def render_frame_png(project, time, path, size=(540, 540)):
    """Draw viewport_items to a real PNG frame (PIL)."""
    try:
        w, h = size
    except (TypeError, ValueError):
        raise ValueError(
            f"render size must be a (width, height) pair, got {size!r}")
    if isinstance(w, bool) or isinstance(h, bool) \
            or not isinstance(w, int) or not isinstance(h, int) \
            or w <= 0 or h <= 0:
        raise ValueError(
            f"render size must be positive ints (width, height), "
            f"got {size!r}")
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise RuntimeError(
            f"Pillow is required for PNG render: install "
            f"\"{_installer.PILLOW_SPEC}\" into this Python") from exc
    img = Image.new("RGBA", (w, h), (13, 16, 25, 255))
    if project is not None and getattr(project, "canvas", None) \
            and project.canvas.background:
        img = Image.new("RGBA", (w, h),
                        parse_rgba(project.canvas.background))
    draw = ImageDraw.Draw(img, "RGBA")
    assets = {a.id: a for a in project.assets} if project else {}
    for it in viewport_items(project, time):
        fill = tuple(int(max(0, min(1, c)) * 255)
                     for c in it["fill"]) + \
            (int(255 * max(0, min(1, it["opacity"]))),)
        # Real bitmap cels composite their layers; placeholder
        # cels keep the labelled-frame drawing below.
        if it["kind"] in ("cel", "cel_onion") \
                and cel_editor_data(assets.get(it.get("asset_id"))
                                    or Asset(id="_none", path="x")):
            data = cel_editor_data(assets[it["asset_id"]])
            frame = composite_editor_data(data)
            if it["kind"] == "cel_onion":
                frame = _tint_image(
                    frame, (230, 90, 75) if it["role"] == "previous"
                    else (75, 205, 115))
            frame = _scale_alpha(frame, it["opacity"]).resize(
                (max(1, round(it["w"] * w)), max(1, round(it["h"] * h))))
            img.alpha_composite(frame, (round(it["x"] * w),
                                        round(it["y"] * h)))
            draw = ImageDraw.Draw(img, "RGBA")
            continue
        if it["kind"] == "bone":
            (x1, y1), (x2, y2) = it["points"]
            draw.line([x1 * w, y1 * h, x2 * w, y2 * h], fill=fill, width=3)
        elif it["kind"] == "polygon" and it["points"]:
            draw.polygon([(x * w, y * h) for x, y in it["points"]],
                         fill=fill)
        elif it["kind"] in ("circle", "ellipse"):
            draw.ellipse([it["x"] * w, it["y"] * h,
                          (it["x"] + it["w"]) * w,
                          (it["y"] + it["h"]) * h], fill=fill)
        elif it["kind"] in ("rect", "node", "cel", "cel_onion"):
            draw.rectangle([it["x"] * w, it["y"] * h,
                            (it["x"] + it["w"]) * w,
                            (it["y"] + it["h"]) * h], fill=fill)
        if it.get("text"):
            draw.text((it["x"] * w, it["y"] * h), it["text"], fill=fill)
    img.save(path)
    return str(path)


class RenderJob:
    def __init__(self, project, outdir):
        self.project = project
        self.outdir = Path(outdir)
        self.state = "queued"
        self.progress = 0
        self.error = None
        self.files = []
        self._cancel = False
        self.thread = None

    def cancel(self):
        self._cancel = True
        self.state = "cancelling"

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def _run(self):
        try:
            self.state = "running"
            self.outdir.mkdir(parents=True, exist_ok=True)
            frames = max(1, int(round(self.project.duration
                                      * self.project.fps)))
            for i in range(frames):
                if self._cancel:
                    self.state = "cancelled"
                    return
                sample = self.project.sample(i / self.project.fps)
                path = self.outdir / f"frame_{i + 1:04d}.json"
                # Always rewrite: a re-render after an edit must
                # never export the previous run's (stale/garbage)
                # frames just because files already exist.
                path.write_text(json.dumps(sample, default=str,
                                           indent=2))
                png = self.outdir / f"frame_{i + 1:04d}.png"
                render_frame_png(self.project, i / self.project.fps,
                                 png)
                self.files.append(str(png))
                self.progress = int((i + 1) * 100 / frames)
            ffmpeg = shutil.which("ffmpeg")
            if ffmpeg:
                out = self.outdir / "export.mp4"
                result = subprocess.run(
                    [ffmpeg, "-y", "-framerate", str(self.project.fps),
                     "-i", str(self.outdir / "frame_%04d.png"),
                     # Cap at this run's frame count so leftover
                     # higher-numbered frames from a longer earlier
                     # render cannot leak into the export.
                     "-frames:v", str(frames),
                     "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)],
                    capture_output=True, text=True)
                if result.returncode:
                    raise RuntimeError(result.stderr[-1000:])
                self.files.append(str(out))
            self.state = "done"
        except Exception as exc:
            self.state = "failed"
            self.error = str(exc)


class StudioController(IntegrationMixin):
    def __init__(self, recent_file=None):
        self.project = None
        self.path = None
        self._saved_state = None
        self.background_jobs = []
        self.last_qc = None
        self.last_node_outputs = {}
        self.time = 0.0
        self.playing = False
        self.selected = None
        if recent_file:
            self.recent_file = Path(recent_file)
        elif os.environ.get("XSX_STUDIO_DATA"):
            self.recent_file = Path(os.environ["XSX_STUDIO_DATA"]) / \
                "recent.json"
        else:
            self.recent_file = Path.home() / ".xsx-studio-recent.json"
        self.blender = BlenderBridge()
        self.jobs = []
        self._undo = []
        self._redo = []
        self._transaction = None
        # Production editor state (view-only; authored data is in
        # the project, so undo/save need none of this).
        self.brush = {"tool": "brush", "size": 12.0, "opacity": 1.0,
                      "colour": "#111111"}
        self.view = ViewTransform().fit()
        self.onion_enabled = False
        self.onion_previous = 1
        self.onion_next = 1
        self.onion_opacity = 0.35
        self.snap_enabled = True
        self.snap_increment = None  # None = one output frame
        self.selected_track = None
        self.selected_clip = None   # (track_id, clip_id)
        self.active_layer_id = None

    # ---------------------------------------------------------- project
    def recent(self):
        try:
            return json.loads(self.recent_file.read_text())
        except Exception:
            return []

    def _remember(self, path):
        items = [str(path)] + [x for x in self.recent()
                               if x != str(path)]
        self.recent_file.parent.mkdir(parents=True, exist_ok=True)
        self.recent_file.write_text(json.dumps(items[:12]))

    @staticmethod
    def templates():
        return template_catalog()

    def new_project(self, name="Untitled Animation", dimension="3d",
                    template=None):
        if template:
            self.project = build_template(template, name)
        elif dimension == "2d":
            self.project = build_template("blank_2d", name)
        elif dimension == "hybrid":
            self.project = build_template("hybrid_mixed_media", name)
        else:
            self.project = build_template("blank_3d", name)
        self.path = None
        self.time = 0.0
        self.selected = None
        self.selected_track = self.selected_clip = None
        self.active_layer_id = None
        self._undo, self._redo = [], []
        self._saved_state = None  # new project: unsaved
        self._reset_view()
        return self.project

    def open_project(self, path):
        self.project = Project.open(path)
        self.path = Path(path)
        self.time = 0.0
        self.selected = None
        self.selected_track = self.selected_clip = None
        self.active_layer_id = None
        self._undo, self._redo = [], []
        self._load_history()
        self._remember(path)
        self._mark_saved()
        self._reset_view()
        return self.project

    def _reset_view(self):
        canvas = self.project.canvas if self.project else None
        self.view = ViewTransform(
            canvas.width if canvas else 1920,
            canvas.height if canvas else 1080,
            self.view.view_width, self.view.view_height).fit()

    def _project_root(self, target=None):
        target = Path(target) if target else self.path
        if not target:
            return None
        return target.parent if target.suffix == ".json" else target

    def _sync_embedded_assets(self, target=None):
        """Flatten bitmap cels / embedded audio to real files under
        the project root and refresh their sha256.  No-op unsaved
        (the base64 in metadata is the storage then)."""
        root = self._project_root(target)
        if not root or not self.project:
            return []
        written = []
        for asset in self.project.assets:
            data = cel_editor_data(asset)
            embedded = (asset.metadata or {}).get("embedded_b64")
            if data:
                buf = io.BytesIO()
                composite_editor_data(data).save(buf, "PNG")
                raw = buf.getvalue()
            elif embedded:
                raw = base64.b64decode(embedded)
            else:
                continue
            dest = root / asset.path
            if root.resolve() not in dest.resolve().parents \
                    and dest.resolve() != root.resolve():
                continue  # never write outside the project root
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.is_file() or dest.read_bytes() != raw:
                dest.write_bytes(raw)
            asset.sha256 = hashlib.sha256(raw).hexdigest()
            if data:
                asset.metadata["cel_blank"] = False
            written.append(str(dest))
        return written

    def save(self, path=None):
        if not self.project:
            raise RuntimeError("No project")
        target = path or self.path
        if not target:
            raise RuntimeError("Choose save location")
        # Files first so the manifest records the real checksums.
        self._sync_embedded_assets(target)
        result = self.project.save(target)
        self.path = Path(target)
        self._remember(target)
        self._persist_history()
        self._mark_saved()
        return result

    def save_as(self, path):
        return self.save(path)

    # ------------------------------------------------------------ undo
    def _snapshot(self, label=""):
        return {"label": label, "project": self.project.to_dict(),
                "selected": list(self.selected) if self.selected else None,
                "time": self.time}

    def _restore(self, snapshot):
        self.project = Project.from_dict(snapshot["project"])
        if self.path:
            # from_dict has no path; undo must not forget where the
            # project lives (asset import needs the saved root).
            self.project._path = Path(self.path)
        self.selected = tuple(snapshot["selected"]) \
            if snapshot.get("selected") else None
        self.time = float(snapshot.get("time") or 0.0)
        # Undo/redo/rollback of drawing must also roll the
        # flattened PNG files on disk back to the snapshot.
        try:
            self._sync_embedded_assets()
        except Exception:
            pass

    def _mutate(self, label, fn):
        if not self.project:
            raise RuntimeError("No project")
        before = self._snapshot(label)
        try:
            result = fn()
            self.project.validate()
        except Exception:
            self._restore(before)
            raise
        if self._transaction is None:
            self._undo.append(before)
            self._undo = self._undo[-_HISTORY_CAP:]
            self._redo = []
            self._persist_history()
        return result

    def begin_transaction(self, label):
        """Group a drag into one undo step."""
        if self._transaction is None and self.project:
            self._transaction = self._snapshot(label)

    def end_transaction(self):
        if self._transaction is None:
            return False
        before, self._transaction = self._transaction, None
        if before["project"] != self.project.to_dict():
            self._undo.append(before)
            self._undo = self._undo[-_HISTORY_CAP:]
            self._redo = []
            self._persist_history()
            return True
        return False

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        if not self._undo:
            return None
        current = self._snapshot(self._undo[-1]["label"])
        snapshot = self._undo.pop()
        self._redo.append(current)
        self._restore(snapshot)
        self._persist_history()
        return snapshot["label"]

    def redo(self):
        if not self._redo:
            return None
        current = self._snapshot(self._redo[-1]["label"])
        snapshot = self._redo.pop()
        self._undo.append(current)
        self._restore(snapshot)
        self._persist_history()
        return snapshot["label"]

    def _history_path(self):
        if not self.path:
            return None
        path = Path(self.path)
        if path.suffix == ".json":
            return path.with_name(path.name + ".xsx-history.json")
        return path / HISTORY_NAME

    def _persist_history(self):
        path = self._history_path()
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({
                "format": "xsx-editor-history", "version": 1,
                "undo": self._undo[-_HISTORY_CAP:],
                "redo": self._redo[-_HISTORY_CAP:]}, default=str))
        except OSError:
            pass  # history is a convenience, never block editing

    def _load_history(self):
        path = self._history_path()
        if not path or not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("format") != "xsx-editor-history":
                return
            for key in ("undo", "redo"):
                stack = [s for s in data.get(key, [])
                         if isinstance(s, dict) and "project" in s]
                setattr(self, "_" + key, stack[-_HISTORY_CAP:])
        except Exception:
            self._undo, self._redo = [], []

    # ------------------------------------------------------- hierarchy
    def hierarchy(self):
        project, rows = self.project, []
        if not project:
            return rows
        rows.append(("project", project.name))
        for scene in project.scenes:
            rows.append(("scene", scene.name))
            for node in scene.graph:
                rows.append(("node", node.id))
        rows += [("character", c.name) for c in project.characters]
        rows += [("camera", c.name) for c in project.cameras]
        rows += [("material", m.name) for m in project.materials]
        rows += [("light", light.name)
                 for light in project.lighting.lights]
        rows += [("motion", m.name) for m in project.motions]
        rows += [("asset", a.id) for a in project.assets]
        if project.canvas:
            rows += [("element2d", e.id)
                     for e in project.canvas.ordered_elements()]
            rows += [("cel", seq.id) for seq in project.canvas.cels]
        return rows

    def _find(self, kind, name):
        project = self.project
        if not project:
            return None
        if kind == "project":
            return project
        if kind == "character":
            return project.character(name)
        if kind == "camera":
            return project.camera(name)
        if kind == "asset":
            return project.asset(name)
        if kind == "scene":
            return project.scene(name)
        if kind == "material":
            return next(m for m in project.materials if m.name == name)
        if kind == "light":
            return next(light for light in project.lighting.lights
                        if light.name == name)
        if kind == "motion":
            return project.motions_by_name[name]
        if kind == "element2d":
            return project.canvas.element(name)
        if kind == "cel":
            return self._cel_sequence(name)
        if kind == "node":
            for scene in project.scenes:
                for node in scene.graph:
                    if node.id == name:
                        return node
            raise ValidationError(f"unknown node {name!r}")
        raise ValidationError(f"unknown selection kind {kind!r}")

    def select(self, kind, name):
        self._find(kind, name)  # raises on a stale selection
        self.selected = (kind, name)
        return self.properties()

    def properties(self):
        if not self.project or not self.selected:
            return {}
        kind, name = self.selected
        obj = self._find(kind, name)
        return {"kind": kind, "name": name,
                "data": obj.to_dict() if hasattr(obj, "to_dict")
                else str(obj),
                "fields": self.property_fields(kind, name)}

    # ------------------------------------------- contextual properties
    @staticmethod
    def _field(key, label, value, type_="float", editable=True,
               choices=None):
        field = {"key": key, "label": label, "value": value,
                 "type": type_, "editable": editable}
        if choices:
            field["choices"] = list(choices)
        return field

    def property_fields(self, kind=None, name=None):
        """Editable fields for the selection, by kind.  The GUI
        renders exactly these; set_property applies them."""
        if kind is None:
            if not self.selected:
                return []
            kind, name = self.selected
        obj = self._find(kind, name)
        f = self._field
        if kind == "project":
            return [f("name", "Name", obj.name, "text"),
                    f("idea", "Idea", obj.idea, "text"),
                    f("fps", "FPS", obj.fps),
                    f("duration", "Duration (s)", obj.duration),
                    f("dimension", "Dimension", obj.dimension, "text",
                      editable=False)]
        if kind == "element2d":
            fields = [
                f("kind", "Kind", obj.kind, "text", editable=False),
                f("x", "X", obj.x), f("y", "Y", obj.y),
                f("width", "Width", obj.width),
                f("height", "Height", obj.height),
                f("rotation_deg", "Rotation", obj.rotation_deg),
                f("scale_x", "Scale X", obj.scale_x),
                f("scale_y", "Scale Y", obj.scale_y),
                f("opacity", "Opacity", obj.opacity),
                f("fill", "Fill", color_hex(obj.fill), "color"),
                f("stroke", "Stroke", color_hex(obj.stroke), "color"),
                f("stroke_width", "Stroke width", obj.stroke_width),
                f("corner_radius", "Corner radius", obj.corner_radius),
                f("z", "Layer (z)", obj.z, "int"),
                f("visible", "Visible", obj.visible, "bool")]
            if obj.kind == "text":
                fields += [f("text", "Text", obj.text, "text"),
                           f("font_size", "Font size", obj.font_size)]
            return fields
        if kind == "cel":
            return [f("frames", "Cels", len(obj.asset_ids), "int",
                      editable=False),
                    f("pose_fps", "Pose FPS", obj.pose_fps),
                    f("hold", "Hold (exposure)", obj.hold, "int"),
                    f("loop", "Loop", obj.loop, "bool"),
                    f("x", "X", obj.x), f("y", "Y", obj.y),
                    f("width", "Width", obj.width),
                    f("height", "Height", obj.height)]
        if kind == "camera":
            return [f("position", "Position", list(obj.position), "vec3"),
                    f("target", "Target", list(obj.target), "vec3"),
                    f("lens_mm", "Lens (mm)", obj.lens_mm),
                    f("aperture", "Aperture", obj.aperture),
                    f("roll_deg", "Roll", obj.roll_deg)]
        if kind == "character":
            return [f("height_m", "Height (m)", obj.height_m),
                    f("rig", "Rig", obj.rig.name, "text", editable=False),
                    f("bones", "Bones", len(obj.rig.bones), "int",
                      editable=False)]
        if kind == "material":
            return [f("family", "Family", obj.family, "text"),
                    f("wetness", "Wetness", obj.wetness),
                    f("roughness", "Roughness",
                      obj.overrides.get("roughness", 0.5)),
                    f("metallic", "Metallic",
                      obj.overrides.get("metallic", 0.0))]
        if kind == "light":
            return [f("kind", "Kind", obj.kind, "text", editable=False),
                    f("position", "Position", list(obj.position), "vec3"),
                    f("color", "Colour", color_hex(obj.color), "color"),
                    f("intensity", "Intensity", obj.intensity),
                    f("angle_deg", "Angle", obj.angle_deg),
                    f("radius", "Radius", obj.radius)]
        if kind == "motion":
            return [f("duration", "Duration (s)", obj.duration,
                      editable=False),
                    f("channels", "Channels", len(obj.tracks), "int",
                      editable=False)]
        data = obj.to_dict() if hasattr(obj, "to_dict") else {}
        return [f(key, key, value, "text", editable=False)
                for key, value in list(data.items())[:8]
                if not isinstance(value, (dict, list))]

    @staticmethod
    def _coerce(field, value):
        type_ = field["type"]
        if type_ == "float":
            return float(value)
        if type_ == "int":
            return int(float(value)) if isinstance(value, str) \
                else int(value)
        if type_ == "bool":
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "on")
            return bool(value)
        if type_ == "color":
            return parse_color(value) if str(value).strip() else None
        if type_ == "vec3":
            if isinstance(value, str):
                value = [float(p) for p in
                         value.replace(",", " ").split()]
            if len(value) != 3:
                raise ValidationError("expected three numbers x, y, z")
            return tuple(float(v) for v in value)
        return str(value)

    def set_property(self, kind, name, key, value):
        fields = {fld["key"]: fld
                  for fld in self.property_fields(kind, name)}
        if key not in fields:
            raise ValidationError(
                f"{kind} {name!r} has no property {key!r}")
        field = fields[key]
        if not field["editable"]:
            raise ValidationError(f"property {key!r} is read-only")
        coerced = self._coerce(field, value)

        def apply():
            obj = self._find(kind, name)
            if kind == "element2d":
                self._replace_element(name, **{key: coerced})
            elif kind == "cel":
                self._replace_cel_sequence(name, **{key: coerced})
            elif kind == "material":
                data = obj.to_dict()
                if key in ("roughness", "metallic"):
                    data["overrides"][key] = coerced
                else:
                    data[key] = coerced
                index = self.project.materials.index(obj)
                self.project.materials[index] = \
                    MaterialSpec.from_dict(data)
            elif kind == "light":
                data = obj.to_dict()
                data[key] = list(coerced) if isinstance(coerced, tuple) \
                    else coerced
                index = self.project.lighting.lights.index(obj)
                self.project.lighting.lights[index] = \
                    LightSpec.from_dict(data)
            elif kind == "camera":
                from xsx import Camera
                data = obj.to_dict()
                data[key] = list(coerced) if isinstance(coerced, tuple) \
                    else coerced
                index = self.project.cameras.index(obj)
                self.project.cameras[index] = Camera.from_dict(data)
            else:
                if kind == "project" and key in ("fps", "duration") \
                        and coerced <= 0:
                    raise ValidationError(f"{key} must be > 0")
                setattr(obj, key, coerced)
            return coerced

        return self._mutate(f"Set {name}.{key}", apply)

    # ------------------------------------------------------------ 2D
    def _canvas(self, create=False):
        if not self.project:
            raise RuntimeError("No project")
        if self.project.canvas is None:
            if not create or self.project.dimension == "3d":
                raise ValidationError(
                    "project has no 2D canvas (dimension "
                    f"{self.project.dimension}); start from a 2D or "
                    "hybrid template to edit shapes")
            self.project.canvas = Canvas2D()
        return self.project.canvas

    def _unique_element_id(self, base):
        ids = {e.id for e in self._canvas().elements}
        candidate, n = base, 1
        while candidate in ids:
            n += 1
            candidate = f"{base}_{n}"
        return candidate

    def add_shape(self, kind="rect", x=None, y=None, width=240.0,
                  height=180.0, fill="#3366e6", text=None,
                  element_id=None):
        if kind not in SHAPE_KINDS:
            raise ValidationError(
                f"shape kind must be one of {SHAPE_KINDS}")

        def apply():
            canvas = self._canvas(create=True)
            eid = element_id or self._unique_element_id(
                "text" if kind == "text" else kind)
            if any(e.id == eid for e in canvas.elements):
                raise ValidationError(f"element id {eid!r} exists")
            cx = canvas.width / 2 if x is None else x
            cy = canvas.height / 2 if y is None else y
            points = ()
            if kind == "polygon":
                points = tuple(
                    (width / 2 + (width / 2) * px,
                     height / 2 + (height / 2) * py)
                    for px, py in ((0, -1), (0.95, -0.31), (0.59, 0.81),
                                   (-0.59, 0.81), (-0.95, -0.31)))
            elif kind == "line":
                points = ((0.0, height), (width, 0.0))
            element = Element2D(
                id=eid, kind=kind, x=cx - width / 2, y=cy - height / 2,
                width=width, height=height, points=points,
                fill=parse_color(fill),
                text=text or ("Text" if kind == "text" else ""),
                font_size=64.0 if kind == "text" else 32.0,
                z=max([e.z for e in canvas.elements], default=-1) + 1)
            canvas.elements.append(element)
            self.project.canvas = Canvas2D.from_dict(canvas.to_dict())
            self.selected = ("element2d", eid)
            return self.project.canvas.element(eid)

        return self._mutate(f"Add {kind}", apply)

    def add_text(self, text="Text", **kwargs):
        return self.add_shape("text", text=text, width=480.0,
                              height=90.0, **kwargs)

    def _replace_element(self, element_id, **changes):
        canvas = self._canvas()
        element = canvas.element(element_id)
        data = element.to_dict()
        for key, value in changes.items():
            data[key] = list(value) if isinstance(value, tuple) else value
        index = canvas.elements.index(element)
        canvas.elements[index] = Element2D.from_dict(data)
        return canvas.elements[index]

    def set_element_transform(self, element_id, **transform):
        allowed = {"x", "y", "width", "height", "rotation_deg",
                   "scale_x", "scale_y", "opacity"}
        bad = set(transform) - allowed
        if bad:
            raise ValidationError(f"not transform fields: {sorted(bad)}")
        return self._mutate(
            f"Transform {element_id}",
            lambda: self._replace_element(
                element_id,
                **{k: float(v) for k, v in transform.items()}))

    def move_element(self, element_id, x, y):
        return self.set_element_transform(element_id, x=x, y=y)

    def set_element_color(self, element_id, fill=None, stroke=None):
        changes = {}
        if fill is not None:
            changes["fill"] = parse_color(fill)
        if stroke is not None:
            changes["stroke"] = parse_color(stroke)
        if not changes:
            raise ValidationError("pass fill and/or stroke")
        return self._mutate(
            f"Colour {element_id}",
            lambda: self._replace_element(element_id, **changes))

    def set_element_text(self, element_id, text, font_size=None):
        changes = {"text": text}
        if font_size is not None:
            changes["font_size"] = float(font_size)
        return self._mutate(
            f"Text {element_id}",
            lambda: self._replace_element(element_id, **changes))

    def set_canvas_background(self, color):
        def apply():
            canvas = self._canvas(create=True)
            canvas.background = parse_color(color)
            self.project.canvas = Canvas2D.from_dict(canvas.to_dict())
            return self.project.canvas.background
        return self._mutate("Canvas background", apply)

    def delete_element(self, element_id):
        def apply():
            canvas = self._canvas()
            element = canvas.element(element_id)
            for child in canvas.elements:
                if child.parent_id == element_id:
                    child.parent_id = element.parent_id
            canvas.elements.remove(element)
            self.project.canvas = Canvas2D.from_dict(canvas.to_dict())
            if self.selected == ("element2d", element_id):
                self.selected = None
            return element_id
        return self._mutate(f"Delete {element_id}", apply)

    def duplicate_element(self, element_id):
        def apply():
            canvas = self._canvas()
            source = canvas.element(element_id)
            data = source.to_dict()
            data["id"] = self._unique_element_id(element_id + "_copy")
            data["x"] += 40
            data["y"] += 40
            data["bindings"] = {}  # a copy must not fight the original
            data["z"] = max([e.z for e in canvas.elements],
                            default=-1) + 1
            canvas.elements.append(Element2D.from_dict(data))
            self.project.canvas = Canvas2D.from_dict(canvas.to_dict())
            self.selected = ("element2d", data["id"])
            return self.project.canvas.element(data["id"])
        return self._mutate(f"Duplicate {element_id}", apply)

    def move_element_layer(self, element_id, direction):
        """direction: +1 toward viewer, -1 away, 'front', 'back'."""
        def apply():
            canvas = self._canvas()
            ordered = canvas.ordered_elements()
            index = next(i for i, e in enumerate(ordered)
                         if e.id == element_id)
            if direction == "front":
                target = len(ordered) - 1
            elif direction == "back":
                target = 0
            else:
                target = max(0, min(len(ordered) - 1,
                                    index + int(direction)))
            ordered.insert(target, ordered.pop(index))
            for z, element in enumerate(ordered):
                element.z = z
            return self._canvas().element(element_id).z
        return self._mutate(f"Layer {element_id}", apply)

    def element_at(self, nx, ny):
        """Topmost element id at normalised canvas coords, or None."""
        if not self.project or not self.project.canvas:
            return None
        canvas = self.project.canvas
        px, py = nx * canvas.width, ny * canvas.height
        pose = self.project.sample(self.time).get("pose", {}) or {}
        for element in reversed(canvas.ordered_elements()):
            r = element.resolved(pose)
            if not r.visible:
                continue
            if r.x <= px <= r.x + max(r.width * r.scale_x, 8) and \
                    r.y <= py <= r.y + max(r.height * r.scale_y, 8):
                return r.id
        return None

    # ------------------------------------------------- 2D cel workflow
    # CelSequence (xsx.two_d) is the persisted model: ordered asset
    # ids + uniform hold at a pose rate.  A blank cel is a registered
    # placeholder image asset (metadata cel_blank) to import/draw
    # into, the same slot convention as the frame-by-frame template;
    # project validation requires every cel asset to be registered.
    # Per-cel exposure has no field in the model, so it is encoded
    # the x-sheet way: a run of consecutive repeats of one asset.
    def _cel_sequence(self, sequence_id):
        for seq in self._canvas().cels:
            if seq.id == sequence_id:
                return seq
        raise ValidationError(f"unknown cel sequence {sequence_id!r}")

    def _unique_cel_id(self, base="cels"):
        ids = {s.id for s in self._canvas(create=True).cels}
        candidate, n = base, 1
        while candidate in ids:
            n += 1
            candidate = f"{base}_{n}"
        return candidate

    def _unique_asset_id(self, base):
        ids = {a.id for a in self.project.assets}
        candidate, n = base, 1
        while candidate in ids:
            n += 1
            candidate = f"{base}_{n}"
        return candidate

    def _blank_cel_asset(self, sequence_id):
        asset_id = self._unique_asset_id(f"{sequence_id}_cel")
        asset = Asset(id=asset_id, kind="image",
                      path=f"assets/{asset_id}.png",
                      metadata={"cel_blank": True})
        self.project.assets.append(asset)
        return asset_id

    def _replace_cel_sequence(self, sequence_id, **changes):
        canvas = self._canvas()
        seq = self._cel_sequence(sequence_id)
        data = seq.to_dict()
        data.update(changes)
        index = canvas.cels.index(seq)
        canvas.cels[index] = CelSequence.from_dict(data)
        return canvas.cels[index]

    @staticmethod
    def _cel_position(seq, index, allow_end=False):
        limit = len(seq.asset_ids) if allow_end \
            else len(seq.asset_ids) - 1
        if isinstance(index, bool) or not isinstance(index, int) \
                or not 0 <= index <= limit:
            raise ValidationError(
                f"cel index must be an int in 0..{limit}, got {index!r}")
        return index

    def cel_sequences(self):
        """X-sheet summary of every cel sequence (read-only)."""
        if not self.project or not self.project.canvas:
            return []
        assets = {a.id: a for a in self.project.assets}
        rows = []
        for seq in self.project.canvas.cels:
            runs = []
            for index, asset_id in enumerate(seq.asset_ids):
                if runs and runs[-1]["asset_id"] == asset_id:
                    runs[-1]["frames"] += 1
                else:
                    runs.append({"asset_id": asset_id, "start": index,
                                 "frames": 1})
            rows.append({
                "id": seq.id, "asset_ids": list(seq.asset_ids),
                "pose_fps": seq.pose_fps, "hold": seq.hold,
                "loop": seq.loop, "x": seq.x, "y": seq.y,
                "width": seq.width, "height": seq.height,
                "duration": seq.duration, "exposures": runs,
                "blank": [bool((assets.get(a).metadata or {})
                               .get("cel_blank"))
                          if a in assets else False
                          for a in seq.asset_ids]})
        return rows

    def create_cel_sequence(self, sequence_id=None, asset_ids=None,
                            blank_count=0, pose_fps=12.0, hold=1,
                            loop=True, x=None, y=None, width=None,
                            height=None):
        """New sequence from existing/imported asset frames
        (``asset_ids``) or ``blank_count`` blank cels (default 1)."""
        if asset_ids and blank_count:
            raise ValidationError(
                "pass asset_ids or blank_count, not both")
        if isinstance(blank_count, bool) \
                or not isinstance(blank_count, int) or blank_count < 0:
            raise ValidationError("blank_count must be an int >= 0")

        def apply():
            canvas = self._canvas(create=True)
            seq_id = sequence_id or self._unique_cel_id()
            if any(s.id == seq_id for s in canvas.cels):
                raise ValidationError(
                    f"cel sequence id {seq_id!r} exists")
            if asset_ids:
                frames = [self.project.asset(a).id for a in asset_ids]
            else:
                frames = [self._blank_cel_asset(seq_id)
                          for _ in range(blank_count or 1)]
            size = min(canvas.width, canvas.height) * 0.75
            seq = CelSequence(
                id=seq_id, asset_ids=tuple(frames),
                pose_fps=float(pose_fps), hold=hold, loop=bool(loop),
                x=(canvas.width - size) / 2 if x is None else float(x),
                y=(canvas.height - size) / 2 if y is None else float(y),
                width=size if width is None else float(width),
                height=size if height is None else float(height))
            canvas.cels.append(seq)
            self.selected = ("cel", seq_id)
            return seq

        return self._mutate("Create cel sequence", apply)

    def _import_frame_asset(self, source):
        stem = "".join(ch if ch.isalnum() or ch in "_-" else "_"
                       for ch in Path(source).stem) or "frame"
        asset = self.project.import_asset(
            source, self._unique_asset_id(stem), "image")
        return asset.id

    def import_cel_frames(self, sources, sequence_id=None, **timing):
        """Import image files as frames of a new cel sequence, in
        the given order, as one undoable step.  Needs a saved
        project (asset import copies into the project folder)."""
        sources = list(sources)
        if not sources:
            raise ValidationError("no frame files to import")
        if not self.path:
            raise RuntimeError("Save project before importing assets")
        for source in sources:
            if not Path(source).is_file():
                raise ValidationError(f"frame {source} is not a file")

        def apply():
            frames = [self._import_frame_asset(s) for s in sources]
            canvas = self._canvas(create=True)
            seq_id = sequence_id or self._unique_cel_id()
            if any(s.id == seq_id for s in canvas.cels):
                raise ValidationError(
                    f"cel sequence id {seq_id!r} exists")
            size = min(canvas.width, canvas.height) * 0.75
            seq = CelSequence(
                id=seq_id, asset_ids=tuple(frames),
                pose_fps=float(timing.get("pose_fps", 12.0)),
                hold=timing.get("hold", 1),
                loop=bool(timing.get("loop", True)),
                x=(canvas.width - size) / 2,
                y=(canvas.height - size) / 2,
                width=size, height=size)
            canvas.cels.append(seq)
            self.selected = ("cel", seq_id)
            return seq

        return self._mutate("Import cel frames", apply)

    def add_cel(self, sequence_id, asset_id=None, index=None,
                blank=False, source=None):
        """Insert a cel: an existing asset, a blank cel, or a frame
        file to import (``source``).  Default position is the end."""
        if sum(bool(v) for v in (asset_id, blank, source)) != 1:
            raise ValidationError(
                "pass exactly one of asset_id, blank=True, source")
        if source and not self.path:
            raise RuntimeError("Save project before importing assets")

        def apply():
            seq = self._cel_sequence(sequence_id)
            at = len(seq.asset_ids) if index is None else \
                self._cel_position(seq, index, allow_end=True)
            if blank:
                frame = self._blank_cel_asset(sequence_id)
            elif source:
                frame = self._import_frame_asset(source)
            else:
                frame = self.project.asset(asset_id).id
            frames = list(seq.asset_ids)
            frames.insert(at, frame)
            self.selected = ("cel", sequence_id)
            return self._replace_cel_sequence(
                sequence_id, asset_ids=frames)

        return self._mutate(f"Add cel to {sequence_id}", apply)

    def duplicate_cel(self, sequence_id, index):
        def apply():
            seq = self._cel_sequence(sequence_id)
            at = self._cel_position(seq, index)
            frames = list(seq.asset_ids)
            frames.insert(at + 1, frames[at])
            return self._replace_cel_sequence(
                sequence_id, asset_ids=frames)
        return self._mutate(f"Duplicate cel {index}", apply)

    def delete_cel(self, sequence_id, index):
        def apply():
            seq = self._cel_sequence(sequence_id)
            at = self._cel_position(seq, index)
            if len(seq.asset_ids) == 1:
                raise ValidationError(
                    "a cel sequence needs at least one cel; delete "
                    "the sequence instead")
            frames = list(seq.asset_ids)
            removed = frames.pop(at)
            self._replace_cel_sequence(sequence_id, asset_ids=frames)
            return removed
        return self._mutate(f"Delete cel {index}", apply)

    def delete_cel_sequence(self, sequence_id):
        """Remove the sequence; its assets stay in the project."""
        def apply():
            canvas = self._canvas()
            canvas.cels.remove(self._cel_sequence(sequence_id))
            if self.selected == ("cel", sequence_id):
                self.selected = None
            return sequence_id
        return self._mutate(f"Delete cels {sequence_id}", apply)

    def move_cel(self, sequence_id, from_index, to_index):
        seq = self._cel_sequence(sequence_id)
        source = self._cel_position(seq, from_index)
        target = self._cel_position(seq, to_index)
        if source == target:
            return seq

        def apply():
            frames = list(self._cel_sequence(sequence_id).asset_ids)
            frames.insert(target, frames.pop(source))
            return self._replace_cel_sequence(
                sequence_id, asset_ids=frames)
        return self._mutate(
            f"Move cel {source} to {target}", apply)

    def replace_cel_asset(self, sequence_id, index, asset_id):
        """Point one cel at another (e.g. imported) asset, e.g. to
        fill a blank slot.  The old asset stays registered."""
        def apply():
            seq = self._cel_sequence(sequence_id)
            at = self._cel_position(seq, index)
            frames = list(seq.asset_ids)
            frames[at] = self.project.asset(asset_id).id
            return self._replace_cel_sequence(
                sequence_id, asset_ids=frames)
        return self._mutate(f"Replace cel {index}", apply)

    def set_cel_timing(self, sequence_id, hold=None, pose_fps=None,
                       loop=None):
        changes = {}
        if hold is not None:
            changes["hold"] = hold
        if pose_fps is not None:
            changes["pose_fps"] = float(pose_fps)
        if loop is not None:
            changes["loop"] = bool(loop)
        if not changes:
            raise ValidationError("pass hold, pose_fps and/or loop")
        return self._mutate(
            f"Cel timing {sequence_id}",
            lambda: self._replace_cel_sequence(sequence_id, **changes))

    def set_cel_hold(self, sequence_id, hold):
        """Uniform exposure: on twos = hold 2 (every cel shown for
        ``hold`` pose frames)."""
        return self.set_cel_timing(sequence_id, hold=hold)

    @staticmethod
    def _exposure_run(seq, index):
        start = index
        while start > 0 and seq.asset_ids[start - 1] == \
                seq.asset_ids[index]:
            start -= 1
        end = index
        while end + 1 < len(seq.asset_ids) and \
                seq.asset_ids[end + 1] == seq.asset_ids[index]:
            end += 1
        return start, end

    def cel_exposure(self, sequence_id, index):
        seq = self._cel_sequence(sequence_id)
        at = self._cel_position(seq, index)
        start, end = self._exposure_run(seq, at)
        return {"asset_id": seq.asset_ids[at], "start": start,
                "frames": end - start + 1}

    def set_cel_exposure(self, sequence_id, index, frames):
        """Hold this cel for ``frames`` pose frames by resizing its
        repeat run (the model's per-cel exposure encoding)."""
        if isinstance(frames, bool) or not isinstance(frames, int) \
                or frames < 1:
            raise ValidationError("exposure frames must be an int >= 1")

        def apply():
            seq = self._cel_sequence(sequence_id)
            at = self._cel_position(seq, index)
            start, end = self._exposure_run(seq, at)
            asset_ids = list(seq.asset_ids)
            asset_ids[start:end + 1] = [seq.asset_ids[at]] * frames
            self._replace_cel_sequence(sequence_id,
                                       asset_ids=asset_ids)
            return {"asset_id": seq.asset_ids[at], "start": start,
                    "frames": frames}
        return self._mutate(f"Cel exposure {index}", apply)

    def cel_at(self, sequence_id, time=None):
        """Playback position: the cel shown at ``time`` (default the
        controller playhead), via CelSequence.asset_at."""
        seq = self._cel_sequence(sequence_id)
        at = self.time if time is None else float(time)
        return {"sequence_id": sequence_id, "time": at,
                "index": cel_index_at(seq, at),
                "asset_id": seq.asset_at(at)}

    def onion_skin(self, sequence_id, index=None, time=None,
                   previous=1, next=1, opacity=0.35):
        """Viewport onion data for one cel (default: playhead cel):
        current plus previous/next asset + opacity entries."""
        seq = self._cel_sequence(sequence_id)
        if index is None:
            index = cel_index_at(
                seq, self.time if time is None else float(time))
        at = self._cel_position(seq, index)
        skin = onion_entries(seq, at, previous, next, opacity)
        return {"sequence_id": sequence_id,
                "current": {"index": at,
                            "asset_id": seq.asset_ids[at],
                            "role": "current", "opacity": 1.0},
                "previous": skin["previous"], "next": skin["next"]}

    # ------------------------------------------------------- keyframes
    def _motion(self, motion_name, create=False):
        motions = self.project.motions_by_name
        if motion_name in motions:
            return motions[motion_name]
        if not create:
            raise ValidationError(f"unknown motion {motion_name!r}")
        motion = Motion(name=motion_name, duration=self.project.duration,
                        tracks={})
        self.project.motions.append(motion)
        layers = self.project.timeline.layers
        if not layers:
            layers.append(TimelineLayer(name="base"))
        layers[0].placements.append(Placement(
            id=f"{motion_name}_a", motion=motion_name, start=0.0))
        return motion

    def channels(self):
        """[(motion, channel, [Key...]), ...] for timeline/graph."""
        if not self.project:
            return []
        return [(motion.name, channel, list(keys))
                for motion in self.project.motions
                for channel, keys in sorted(motion.tracks.items())]

    def add_keyframe(self, motion_name, channel, time, value,
                     interp="smooth"):
        def apply():
            motion = self._motion(motion_name, create=True)
            return motion.set_key(channel, float(time), float(value),
                                  interp)
        return self._mutate(f"Key {channel}@{time}", apply)

    def delete_keyframe(self, motion_name, channel, time):
        return self._mutate(
            f"Delete key {channel}@{time}",
            lambda: self._motion(motion_name).delete_key(
                channel, float(time)))

    def move_keyframe(self, motion_name, channel, old_time, new_time,
                      value=None):
        def apply():
            motion = self._motion(motion_name)
            key = motion.move_key(channel, float(old_time),
                                  float(new_time))
            if value is not None:
                key = motion.set_key(channel, float(new_time),
                                     float(value), key.interp)
            return key
        return self._mutate(f"Move key {channel}", apply)

    def set_keyframe_value(self, motion_name, channel, time, value):
        def apply():
            motion = self._motion(motion_name)
            old = next(k for k in motion.tracks[channel]
                       if k.time == float(time))
            return motion.set_key(channel, float(time), float(value),
                                  old.interp)
        return self._mutate(f"Key value {channel}", apply)

    def set_keyframe_interp(self, motion_name, channel, time, interp):
        if interp not in INTERPOLATIONS:
            raise ValidationError(
                f"interp must be one of {INTERPOLATIONS}")

        def apply():
            motion = self._motion(motion_name)
            old = next(k for k in motion.tracks[channel]
                       if k.time == float(time))
            return motion.set_key(channel, float(time), old.value, interp)
        return self._mutate(f"Key interp {channel}", apply)

    def edit_keyframe(self, motion_name, channel, index, time=None,
                      value=None):
        """Index-based edit (original API, kept for compatibility)."""
        def apply():
            motion = self._motion(motion_name)
            keys = list(motion.tracks[channel])
            old = keys[index]
            new_time = old.time if time is None else float(time)
            new_value = old.value if value is None else float(value)
            if new_time != old.time:
                motion.move_key(channel, old.time, new_time)
            return motion.set_key(channel, new_time, new_value,
                                  old.interp)
        return self._mutate(f"Edit key {channel}", apply)

    def channel_curve(self, motion_name, channel, samples=65):
        """Graph-editor polyline: interpolated values across the
        motion, sampled through the real clip engine."""
        motion = self._motion(motion_name)
        if channel not in motion.tracks:
            raise ValidationError(f"no track {channel!r}")
        points = []
        for i in range(samples):
            t = motion.duration * i / max(samples - 1, 1)
            value = motion.sample(t).get(channel)
            if isinstance(value, tuple):
                raise ValidationError(
                    f"channel {channel!r} is a tuple channel; "
                    "graph editor shows scalar channels")
            points.append((t, float(value)))
        keys = [(k.time, float(k.value), k.interp)
                for k in motion.tracks[channel]
                if not isinstance(k.value, tuple)]
        return {"motion": motion_name, "channel": channel,
                "duration": motion.duration, "points": points,
                "keys": keys}

    def timeline_rows(self):
        """Graphical-timeline model: layers, placements, key rows."""
        if not self.project:
            return {"duration": 0.0, "layers": [], "tracks": []}
        motions = self.project.motions_by_name
        layers = []
        for layer in self.project.timeline.layers:
            placements = []
            for placement in layer.placements:
                motion = motions.get(placement.motion)
                length = (motion.duration / abs(placement.speed)
                          * (placement.repeats or 1)) if motion else 0
                placements.append({
                    "id": placement.id, "motion": placement.motion,
                    "start": placement.start,
                    "end": placement.end or placement.start + length,
                    "loop": placement.loop, "speed": placement.speed})
            layers.append({"name": layer.name,
                           "enabled": layer.enabled,
                           "placements": placements})
        tracks = [{"motion": motion, "channel": channel,
                   "keys": [(k.time, k.value, k.interp) for k in keys]}
                  for motion, channel, keys in self.channels()]
        return {"duration": self.project.duration,
                "fps": self.project.fps, "layers": layers,
                "tracks": tracks,
                "editor_tracks": self.editor_tracks(),
                "playhead": self.time,
                "snap": {"enabled": self.snap_enabled,
                         "increment": self.snap_increment}}

    # ------------------------------------------- production 2D editor
    def set_brush(self, tool=None, size=None, opacity=None,
                  colour=None, color=None):
        candidate = dict(self.brush)
        if tool is not None:
            candidate["tool"] = tool
        if size is not None:
            candidate["size"] = size
        if opacity is not None:
            candidate["opacity"] = opacity
        if colour is not None or color is not None:
            candidate["colour"] = colour if colour is not None else color
        stroke = normalize_stroke(candidate["tool"], [(0, 0)],
                                  candidate["size"],
                                  candidate["opacity"],
                                  candidate["colour"])
        self.brush = {"tool": stroke["tool"], "size": stroke["size"],
                      "opacity": stroke["opacity"],
                      "colour": stroke["colour"]}
        return dict(self.brush)

    def brush_settings(self):
        return dict(self.brush)

    # zoom / pan / fit (math in ViewTransform, state here)
    def fit_view(self, view_width=None, view_height=None, margin=0.0):
        canvas = self.project.canvas if self.project else None
        if canvas:
            self.view.canvas_width = float(canvas.width)
            self.view.canvas_height = float(canvas.height)
        self.view.fit(view_width, view_height, margin)
        return self.view.to_dict()

    def zoom_view(self, factor, screen_x=None, screen_y=None):
        self.view.zoom_at(factor, screen_x, screen_y)
        return self.view.to_dict()

    def set_zoom(self, scale, screen_x=None, screen_y=None):
        self.view.set_zoom(scale, screen_x, screen_y)
        return self.view.to_dict()

    def pan_view(self, dx, dy):
        self.view.pan_by(dx, dy)
        return self.view.to_dict()

    def view_transform(self):
        return self.view.to_dict()

    def screen_to_canvas(self, x, y):
        return self.view.screen_to_canvas(x, y)

    def canvas_to_screen(self, x, y):
        return self.view.canvas_to_screen(x, y)

    # ---- bitmap cel internals
    def _cel_asset(self, sequence_id, index):
        seq = self._cel_sequence(sequence_id)
        at = self._cel_position(seq, index)
        return seq, at, self.project.asset(seq.asset_ids[at])

    @staticmethod
    def _new_layer(name, size, image=None):
        Image, _d, _f = _pil()
        img = image if image is not None else Image.new(
            "RGBA", tuple(size), (0, 0, 0, 0))
        return {"id": re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
                or "layer", "name": name, "visible": True,
                "opacity": 1.0, "locked": False, "strokes": [],
                "image": _png_b64(img)}

    def _ensure_cel_editor(self, seq, asset):
        """Initialise (in place) bitmap layers for a cel asset:
        existing file pixels become layer 1, blanks start
        transparent at the sequence's display size."""
        data = cel_editor_data(asset)
        if data:
            return data
        width = max(1, round(seq.width))
        height = max(1, round(seq.height))
        image = None
        root = self._project_root()
        if root and (root / asset.path).is_file() \
                and not (asset.metadata or {}).get("cel_blank"):
            try:
                Image, _d, _f = _pil()
                image = Image.open(root / asset.path).convert("RGBA")
                image.load()
                width, height = image.size
            except Exception:
                image = None  # placeholder bytes: start transparent
        data = {"version": 1, "width": width, "height": height,
                "background": None,
                "layers": [self._new_layer("Layer 1",
                                           (width, height), image)]}
        asset.metadata["cel_editor"] = data
        return data

    def _cel_data_readonly(self, seq, asset):
        data = cel_editor_data(asset)
        if data:
            return data
        width = max(1, round(seq.width))
        height = max(1, round(seq.height))
        return {"version": 1, "width": width, "height": height,
                "background": None,
                "layers": [{"id": "Layer_1", "name": "Layer 1",
                            "visible": True, "opacity": 1.0,
                            "locked": False, "strokes": [],
                            "image": None}]}

    def cel_layers(self, sequence_id, index):
        seq, _at, asset = self._cel_asset(sequence_id, index)
        data = self._cel_data_readonly(seq, asset)
        return {"sequence_id": sequence_id, "index": index,
                "asset_id": asset.id, "width": data["width"],
                "height": data["height"],
                "background": data.get("background"),
                "transparent": data.get("background") is None,
                "layers": [{k: layer.get(k) for k in
                            ("id", "name", "visible", "opacity",
                             "locked")}
                           | {"strokes": len(layer.get("strokes", []))}
                           for layer in data["layers"]]}

    @staticmethod
    def _layer(data, layer_id=None):
        if layer_id is None:
            return data["layers"][-1]
        for layer in data["layers"]:
            if layer["id"] == layer_id or layer["name"] == layer_id:
                return layer
        raise ValidationError(f"unknown cel layer {layer_id!r}")

    def _unique_layer_id(self, data, base):
        ids = {layer["id"] for layer in data["layers"]}
        candidate, n = base, 1
        while candidate in ids:
            n += 1
            candidate = f"{base}_{n}"
        return candidate

    def add_cel_layer(self, sequence_id, index, name=None):
        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            name_ = name or f"Layer {len(data['layers']) + 1}"
            layer = self._new_layer(
                name_, (data["width"], data["height"]))
            layer["id"] = self._unique_layer_id(data, layer["id"])
            data["layers"].append(layer)
            self.active_layer_id = layer["id"]
            self._sync_embedded_assets()
            return {k: layer[k] for k in
                    ("id", "name", "visible", "opacity", "locked")}
        return self._mutate("Add cel layer", apply)

    def delete_cel_layer(self, sequence_id, index, layer_id):
        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            if len(data["layers"]) == 1:
                raise ValidationError(
                    "a cel needs at least one layer; clear it instead")
            layer = self._layer(data, layer_id)
            data["layers"].remove(layer)
            self._sync_embedded_assets()
            return layer["id"]
        return self._mutate("Delete cel layer", apply)

    def duplicate_cel_layer(self, sequence_id, index, layer_id):
        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            source = self._layer(data, layer_id)
            copy = json.loads(json.dumps(source))
            copy["name"] = source["name"] + " copy"
            copy["id"] = self._unique_layer_id(
                data, re.sub(r"[^A-Za-z0-9_-]+", "_", copy["name"]))
            data["layers"].insert(data["layers"].index(source) + 1,
                                  copy)
            self.active_layer_id = copy["id"]
            self._sync_embedded_assets()
            return copy["id"]
        return self._mutate("Duplicate cel layer", apply)

    def set_cel_layer(self, sequence_id, index, layer_id, name=None,
                      visible=None, opacity=None, locked=None):
        if all(v is None for v in (name, visible, opacity, locked)):
            raise ValidationError(
                "pass name, visible, opacity and/or locked")
        if opacity is not None and not 0.0 <= _finite(opacity,
                                                      "opacity") <= 1:
            raise ValidationError("layer opacity must be in 0..1")

        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            layer = self._layer(data, layer_id)
            if name is not None:
                layer["name"] = str(name)
            if visible is not None:
                layer["visible"] = bool(visible)
            if opacity is not None:
                layer["opacity"] = float(opacity)
            if locked is not None:
                layer["locked"] = bool(locked)
            self._sync_embedded_assets()
            return {k: layer[k] for k in
                    ("id", "name", "visible", "opacity", "locked")}
        return self._mutate("Cel layer settings", apply)

    def move_cel_layer(self, sequence_id, index, layer_id, direction):
        """direction: +1 toward viewer, -1 away, or target index."""
        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            layer = self._layer(data, layer_id)
            at = data["layers"].index(layer)
            if isinstance(direction, int) and abs(direction) == 1:
                target = at + direction
            else:
                target = int(direction)
            target = max(0, min(len(data["layers"]) - 1, target))
            data["layers"].insert(target, data["layers"].pop(at))
            self._sync_embedded_assets()
            return target
        return self._mutate("Move cel layer", apply)

    def clear_cel_layer(self, sequence_id, index, layer_id=None):
        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            layer = self._layer(data, layer_id)
            if layer.get("locked"):
                raise ValidationError(f"layer {layer['id']!r} is locked")
            Image, _d, _f = _pil()
            layer["image"] = _png_b64(Image.new(
                "RGBA", (data["width"], data["height"]), (0, 0, 0, 0)))
            layer["strokes"] = []
            self._sync_embedded_assets()
            return layer["id"]
        return self._mutate("Clear cel layer", apply)

    def set_cel_background(self, sequence_id, index, colour=None,
                           color=None):
        """colour None = transparent background."""
        value = colour if colour is not None else color
        background = color_hex(parse_color(value)) if value else None

        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            data["background"] = background
            self._sync_embedded_assets()
            return background
        return self._mutate("Cel background", apply)

    def apply_stroke(self, sequence_id, index, points, tool=None,
                     size=None, opacity=None, colour=None, color=None,
                     layer_id=None):
        """One undoable brush/pencil/eraser stroke on a real bitmap
        layer.  Points are bitmap pixels; omitted settings come
        from set_brush()."""
        stroke = normalize_stroke(
            tool or self.brush["tool"], points,
            self.brush["size"] if size is None else size,
            self.brush["opacity"] if opacity is None else opacity,
            colour or color or self.brush["colour"])

        def apply():
            seq, _at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            wanted = layer_id or self.active_layer_id
            if wanted and not any(
                    layer["id"] == wanted or layer["name"] == wanted
                    for layer in data["layers"]):
                wanted = None  # active layer was another cel's
            layer = self._layer(data, wanted)
            if layer.get("locked"):
                raise ValidationError(f"layer {layer['id']!r} is locked")
            if not layer.get("visible", True):
                raise ValidationError(
                    f"layer {layer['id']!r} is hidden; show it to draw")
            image = _image_from_b64(
                layer.get("image"), (data["width"], data["height"]))
            apply_stroke_to_image(image, stroke)
            layer["image"] = _png_b64(image)
            layer.setdefault("strokes", []).append(stroke)
            asset.metadata["cel_blank"] = False
            self.active_layer_id = layer["id"]
            self._sync_embedded_assets()
            return dict(stroke, layer_id=layer["id"],
                        asset_id=asset.id)
        return self._mutate(f"{stroke['tool'].title()} stroke", apply)

    draw_stroke = apply_stroke

    def composite_cel(self, sequence_id, index, onion=False,
                      previous=None, next=None, opacity=None,
                      tint=True, background="keep"):
        """Flattened RGBA PIL image; with onion, prev/next cels
        ghost underneath (tinted warm/cool) at decaying opacity."""
        seq, at, asset = self._cel_asset(sequence_id, index)
        data = self._cel_data_readonly(seq, asset)
        if not onion:
            return composite_editor_data(data, background)
        Image, _d, _f = _pil()
        skin = self.onion_skin(
            sequence_id, index=at,
            previous=self.onion_previous if previous is None else previous,
            next=self.onion_next if next is None else next,
            opacity=self.onion_opacity if opacity is None else opacity)
        bg = data.get("background") if background == "keep" \
            else background
        out = Image.new("RGBA", (data["width"], data["height"]),
                        parse_rgba(bg) if bg else (0, 0, 0, 0))
        for entry in skin["previous"] + skin["next"]:
            ghost_asset = self.project.asset(entry["asset_id"])
            ghost = composite_editor_data(
                self._cel_data_readonly(seq, ghost_asset), None)
            if ghost.size != out.size:
                ghost = ghost.resize(out.size)
            if tint:
                ghost = _tint_image(
                    ghost, (230, 90, 75) if entry["role"] == "previous"
                    else (75, 205, 115))
            out.alpha_composite(_scale_alpha(ghost, entry["opacity"]))
        current = composite_editor_data(data, None)
        out.alpha_composite(current)
        return out

    def render_cel_png(self, sequence_id, index, path, **kwargs):
        image = self.composite_cel(sequence_id, index, **kwargs)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return str(path)

    def set_onion(self, enabled=None, previous=None, next=None,
                  opacity=None):
        if enabled is not None:
            self.onion_enabled = bool(enabled)
        for name, value in (("previous", previous), ("next", next)):
            if value is not None:
                if isinstance(value, bool) \
                        or not isinstance(value, int) or value < 0:
                    raise ValidationError(
                        f"onion {name} must be an int >= 0")
                setattr(self, f"onion_{name}", value)
        if opacity is not None:
            if not 0 < _finite(opacity, "onion opacity") <= 1:
                raise ValidationError("onion opacity must be in (0, 1]")
            self.onion_opacity = float(opacity)
        return {"enabled": self.onion_enabled,
                "previous": self.onion_previous,
                "next": self.onion_next, "opacity": self.onion_opacity}

    # frame aliases (production wording over the cel model)
    def add_frame(self, sequence_id, index=None, **kwargs):
        kwargs.setdefault("blank", True)
        return self.add_cel(sequence_id, index=index, **kwargs)

    def delete_frame(self, sequence_id, index):
        return self.delete_cel(sequence_id, index)

    def reorder_frame(self, sequence_id, from_index, to_index):
        return self.move_cel(sequence_id, from_index, to_index)

    def set_frame_hold(self, sequence_id, hold):
        return self.set_cel_hold(sequence_id, hold)

    def set_frame_exposure(self, sequence_id, index, frames):
        return self.set_cel_exposure(sequence_id, index, frames)

    def duplicate_frame(self, sequence_id, index, copy_bitmap=True):
        """Duplicate a frame; with copy_bitmap the copy gets its own
        asset + layers (editing it never edits the original).
        duplicate_cel() keeps the legacy shared-asset behaviour."""
        if not copy_bitmap:
            return self.duplicate_cel(sequence_id, index)

        def apply():
            seq, at, asset = self._cel_asset(sequence_id, index)
            data = self._ensure_cel_editor(seq, asset)
            new_id = self._unique_asset_id(f"{sequence_id}_cel")
            metadata = json.loads(json.dumps(asset.metadata))
            metadata["cel_editor"] = json.loads(json.dumps(data))
            metadata["cel_blank"] = False
            self.project.assets.append(Asset(
                id=new_id, kind="image", path=f"assets/{new_id}.png",
                metadata=metadata))
            frames = list(seq.asset_ids)
            frames.insert(at + 1, new_id)
            self._replace_cel_sequence(sequence_id, asset_ids=frames)
            self._sync_embedded_assets()
            return self._cel_sequence(sequence_id)
        return self._mutate(f"Duplicate frame {index}", apply)

    # ---- image / image-sequence import (works unsaved: embedded)
    def _asset_from_image(self, source, stem=None):
        Image, _d, _f = _pil()
        source = Path(source)
        if not source.is_file():
            raise ValidationError(f"image {source} is not a file")
        try:
            image = Image.open(source).convert("RGBA")
            image.load()
        except Exception as exc:
            raise ValidationError(
                f"cannot decode image {source}: {exc}") from exc
        base = re.sub(r"[^A-Za-z0-9_-]+", "_",
                      stem or source.stem).strip("_") or "frame"
        asset_id = self._unique_asset_id(base)
        data = {"version": 1, "width": image.width,
                "height": image.height, "background": None,
                "layers": [self._new_layer("Layer 1", image.size,
                                           image)]}
        asset = Asset(id=asset_id, kind="image",
                      path=f"assets/{asset_id}.png",
                      metadata={"cel_blank": False,
                                "cel_editor": data,
                                "source_name": source.name})
        self.project.assets.append(asset)
        return asset

    def import_image(self, source, sequence_id=None, index=None,
                     replace=False):
        """Import one image as a new cel (or replace a cel's
        bitmap).  Creates a sequence when none is named."""
        def apply():
            canvas = self._canvas(create=True)
            asset = self._asset_from_image(source)
            if sequence_id is None:
                seq_id = self._unique_cel_id("imported")
                data = cel_editor_data(asset)
                canvas.cels.append(CelSequence(
                    id=seq_id, asset_ids=(asset.id,),
                    x=(canvas.width - data["width"]) / 2,
                    y=(canvas.height - data["height"]) / 2,
                    width=float(data["width"]),
                    height=float(data["height"])))
                self.selected = ("cel", seq_id)
                self._sync_embedded_assets()
                return self._cel_sequence(seq_id)
            seq = self._cel_sequence(sequence_id)
            frames = list(seq.asset_ids)
            if replace:
                at = self._cel_position(
                    seq, len(frames) - 1 if index is None else index)
                frames[at] = asset.id
            else:
                at = len(frames) if index is None else \
                    self._cel_position(seq, index, allow_end=True)
                frames.insert(at, asset.id)
            self._replace_cel_sequence(sequence_id, asset_ids=frames)
            self._sync_embedded_assets()
            return self._cel_sequence(sequence_id)
        return self._mutate(f"Import image {Path(source).name}", apply)

    def import_image_sequence(self, sources, sequence_id=None,
                              pose_fps=12.0, hold=1, loop=True):
        """Import an image sequence: a directory (natural-sorted)
        or an ordered list of image files, as one undoable step."""
        if isinstance(sources, (str, Path)) \
                and Path(sources).is_dir():
            files = sorted(
                (p for p in Path(sources).iterdir()
                 if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES),
                key=natural_sort_key)
        else:
            files = [Path(s) for s in sources]
        if not files:
            raise ValidationError("no image files to import")

        def apply():
            canvas = self._canvas(create=True)
            assets = [self._asset_from_image(f) for f in files]
            seq_id = sequence_id or self._unique_cel_id("sequence")
            if any(s.id == seq_id for s in canvas.cels):
                raise ValidationError(
                    f"cel sequence id {seq_id!r} exists")
            data = cel_editor_data(assets[0])
            canvas.cels.append(CelSequence(
                id=seq_id, asset_ids=tuple(a.id for a in assets),
                pose_fps=float(pose_fps), hold=hold, loop=bool(loop),
                x=(canvas.width - data["width"]) / 2,
                y=(canvas.height - data["height"]) / 2,
                width=float(data["width"]),
                height=float(data["height"])))
            self.selected = ("cel", seq_id)
            self._sync_embedded_assets()
            return self._cel_sequence(seq_id)
        return self._mutate("Import image sequence", apply)

    # ---- export via the existing PNG/ffmpeg pipeline
    def export_cel_png_sequence(self, sequence_id, outdir,
                                prefix="frame", start=1,
                                expand_hold=False, background="keep"):
        seq = self._cel_sequence(sequence_id)
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        repeats = seq.hold if expand_hold else 1
        files, number = [], int(start)
        for index in range(len(seq.asset_ids)):
            image = self.composite_cel(sequence_id, index,
                                       background=background)
            for _ in range(repeats):
                path = outdir / f"{prefix}_{number:04d}.png"
                image.save(path)
                files.append(str(path))
                number += 1
        return files

    def export_cel_video(self, sequence_id, out_path, fps=None,
                         include_audio=False, background="#ffffff"):
        seq = self._cel_sequence(sequence_id)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError(
                "ffmpeg not found; export the PNG sequence instead")
        rate = float(fps) if fps else seq.pose_fps / seq.hold
        if rate <= 0:
            raise ValidationError("export fps must be > 0")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as td:
            frames = self.export_cel_png_sequence(
                sequence_id, td, background=background)
            cmd = [ffmpeg, "-y", "-framerate", str(rate),
                   "-i", str(Path(td) / "frame_%04d.png"),
                   "-frames:v", str(len(frames))]
            audio = None
            if include_audio and self.audio_tracks():
                audio = Path(td) / "mix.wav"
                self.mixdown_audio(audio)
                cmd += ["-i", str(audio)]
            cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
            if audio:
                cmd += ["-c:a", "aac", "-shortest"]
            cmd.append(str(out_path))
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stderr[-1000:])
        return {"path": str(out_path), "fps": rate,
                "frames": len(seq.asset_ids),
                "duration": len(seq.asset_ids) / rate}

    def export_video(self, out_path, outdir=None):
        """Synchronous project render+encode (RenderJob pipeline)."""
        if not self.project:
            raise RuntimeError("No project")
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                "ffmpeg not found; render the PNG sequence instead")
        job = RenderJob(self.project, outdir or tempfile.mkdtemp(
            prefix="xsx-render-"))
        job._run()
        if job.state != "done":
            raise RuntimeError(job.error or f"render {job.state}")
        encoded = Path(job.outdir) / "export.mp4"
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(encoded, out_path)
        return {"path": str(out_path), "files": job.files,
                "outdir": str(job.outdir)}

    # --------------------------------------------- timeline + audio UI
    def _editor_meta(self, create=False):
        if not self.project:
            raise RuntimeError("No project")
        meta = self.project.metadata.get("editor_timeline")
        if not isinstance(meta, dict):
            if not create:
                return {"tracks": [], "flags": {},
                        "audio_clip_pan": {}, "cel_placements": {}}
            meta = {"version": 1, "tracks": [], "flags": {},
                    "audio_clip_pan": {}, "cel_placements": {}}
            self.project.metadata["editor_timeline"] = meta
        for key, default in (("tracks", []), ("flags", {}),
                             ("audio_clip_pan", {}),
                             ("cel_placements", {})):
            meta.setdefault(key, default)
        return meta

    def _track_flags(self, track_id):
        flags = (self._editor_meta()["flags"].get(track_id) or {})
        return {"visible": bool(flags.get("visible", True)),
                "muted": bool(flags.get("muted", False)),
                "locked": bool(flags.get("locked", False))}

    def _check_unlocked(self, track_id):
        if self._track_flags(track_id)["locked"]:
            raise ValidationError(f"track {track_id!r} is locked")

    def editor_tracks(self):
        """Unified multi-track model: motion layers, cel sequences,
        audio tracks and editor tracks (image/video/text/effect),
        each with visible/muted/locked and its clips."""
        if not self.project:
            return []
        meta = self._editor_meta()
        motions = self.project.motions_by_name
        tracks = []
        for layer in self.project.timeline.layers:
            track_id = f"motion:{layer.name}"
            flags = self._track_flags(track_id)
            clips = []
            for p in layer.placements:
                motion = motions.get(p.motion)
                length = (motion.duration / abs(p.speed)
                          * (p.repeats or 1)) if motion else 0.0
                clips.append({
                    "id": p.id, "label": p.motion, "start": p.start,
                    "end": p.end if p.end is not None
                    else p.start + length,
                    "duration": (p.end - p.start) if p.end is not None
                    else length, "source_in": p.offset,
                    "speed": p.speed, "loop": p.loop})
            tracks.append({"id": track_id, "type": "motion",
                           "name": layer.name, "clips": clips,
                           **flags, "visible": layer.enabled
                           and flags["visible"]})
        if self.project.canvas:
            for seq in self.project.canvas.cels:
                track_id = f"cel:{seq.id}"
                place = meta["cel_placements"].get(seq.id) or {}
                start = float(place.get("start", 0.0))
                duration = place.get("duration")
                duration = seq.duration if duration is None \
                    else float(duration)
                tracks.append({
                    "id": track_id, "type": "cel", "name": seq.id,
                    **self._track_flags(track_id),
                    "clips": [{"id": seq.id, "label": seq.id,
                               "start": start, "end": start + duration,
                               "duration": duration,
                               "source_in": float(
                                   place.get("source_in", 0.0)),
                               "frames": len(seq.asset_ids),
                               "hold": seq.hold,
                               "pose_fps": seq.pose_fps}]})
        for track in self.project.audio.tracks:
            track_id = f"audio:{track.id}"
            flags = self._track_flags(track_id)
            tracks.append({
                "id": track_id, "type": "audio", "name": track.id,
                "kind": track.kind, "gain_db": track.gain_db,
                "pan": track.pan, "solo": track.solo,
                "visible": flags["visible"], "locked": flags["locked"],
                "muted": bool(track.muted or flags["muted"]),
                "clips": [self._audio_clip_dict(track, clip)
                          for clip in track.effective_clips()]})
        for track in meta["tracks"]:
            tracks.append({
                "id": track["id"], "type": track["type"],
                "name": track["name"],
                "visible": bool(track.get("visible", True)),
                "muted": bool(track.get("muted", False)),
                "locked": bool(track.get("locked", False)),
                "clips": [dict(clip, end=clip["start"]
                               + clip["duration"])
                          for clip in track.get("clips", [])]})
        return tracks

    def _editor_track(self, track_id):
        for track in self.editor_tracks():
            if track["id"] == track_id:
                return track
        raise ValidationError(f"unknown timeline track {track_id!r}")

    def add_timeline_track(self, track_type, name=None):
        track_type = str(track_type).lower()
        if track_type not in TRACK_TYPES:
            raise ValidationError(
                f"track type must be one of {TRACK_TYPES}")
        if track_type == "audio":
            track = self.add_audio_track(name=name)
            return self._editor_track(f"audio:{track.id}")
        if track_type == "cel":
            seq = self.create_cel_sequence(
                sequence_id=name, blank_count=1)
            return self._editor_track(f"cel:{seq.id}")

        def apply():
            meta = self._editor_meta(create=True)
            if track_type == "motion":
                base = name or "motion"
                existing = {layer.name
                            for layer in self.project.timeline.layers}
                candidate, n = base, 1
                while candidate in existing:
                    n += 1
                    candidate = f"{base}_{n}"
                self.project.timeline.layers.append(
                    TimelineLayer(name=candidate))
                return candidate
            base = name or track_type
            existing = {t["id"] for t in meta["tracks"]}
            candidate, n = f"{track_type}:{base}", 1
            while candidate in existing:
                n += 1
                candidate = f"{track_type}:{base}_{n}"
            meta["tracks"].append({
                "id": candidate, "type": track_type,
                "name": candidate.split(":", 1)[1], "visible": True,
                "muted": False, "locked": False, "clips": []})
            return candidate
        created = self._mutate(f"Add {track_type} track", apply)
        track_id = f"motion:{created}" if track_type == "motion" \
            else created
        self.selected_track = track_id
        return self._editor_track(track_id)

    def delete_timeline_track(self, track_id):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        if track["type"] == "audio":
            return self.delete_audio_track(track["name"])
        if track["type"] == "cel":
            return self.delete_cel_sequence(track["name"])

        def apply():
            if track["type"] == "motion":
                layers = self.project.timeline.layers
                layers[:] = [layer for layer in layers
                             if layer.name != track["name"]]
            else:
                meta = self._editor_meta(create=True)
                meta["tracks"][:] = [t for t in meta["tracks"]
                                     if t["id"] != track_id]
            self._editor_meta(create=True)["flags"].pop(track_id, None)
            if self.selected_track == track_id:
                self.selected_track = None
            return track_id
        return self._mutate(f"Delete track {track_id}", apply)

    def set_track_flags(self, track_id, visible=None, muted=None,
                        locked=None):
        """Visibility / mute / lock for any track type.  Motion
        mute+hide disable the layer (sampling honours it); audio
        mute is the core track mute (mixdown honours it)."""
        track = self._editor_track(track_id)
        if all(v is None for v in (visible, muted, locked)):
            raise ValidationError("pass visible, muted and/or locked")

        def apply():
            meta = self._editor_meta(create=True)
            flags = dict(self._track_flags(track_id))
            if visible is not None:
                flags["visible"] = bool(visible)
            if muted is not None:
                flags["muted"] = bool(muted)
            if locked is not None:
                flags["locked"] = bool(locked)
            meta["flags"][track_id] = flags
            if track["type"] == "motion":
                layer = next(layer for layer
                             in self.project.timeline.layers
                             if layer.name == track["name"])
                layer.enabled = flags["visible"] and not flags["muted"]
            elif track["type"] == "audio":
                self.project.audio.track(track["name"]).muted = \
                    flags["muted"]
            else:
                for entry in meta["tracks"]:
                    if entry["id"] == track_id:
                        entry.update(flags)
            return self._editor_track(track_id)
        return self._mutate(f"Track flags {track_id}", apply)

    # scrubbing / snapping / keyframe sampling
    @property
    def playhead(self):
        return self.time

    def scrub_to(self, time, snap=False):
        t = _finite(time, "time")
        if snap:
            t = self.snap_time(t)
        return self.set_time(t)

    def scrub_frame(self, frame):
        if isinstance(frame, bool) or not isinstance(frame, int) \
                or frame < 0:
            raise ValidationError("frame must be an int >= 0")
        fps = self.project.fps if self.project else 24.0
        return self.set_time(frame / fps)

    def step_frame(self, frames=1):
        fps = self.project.fps if self.project else 24.0
        return self.set_time(self.time + frames / fps)

    def snap_time(self, time, increment=None, threshold=None,
                  candidates=None):
        """Snap to the frame grid (or ``increment``) and to nearby
        clip edges / key times / playhead within ``threshold``."""
        t = max(0.0, _finite(time, "time"))
        grid = increment or self.snap_increment or (
            1.0 / self.project.fps if self.project else 1.0 / 24)
        grid = _finite(grid, "snap increment")
        if grid <= 0:
            raise ValidationError("snap increment must be > 0")
        limit = grid / 2 if threshold is None else _finite(
            threshold, "snap threshold")
        points = list(candidates or ())
        if candidates is None and self.project:
            points.append(self.time)
            for track in self.editor_tracks():
                for clip in track["clips"]:
                    points += [clip["start"], clip["end"]]
            points += [key.time for _m, _c, keys in self.channels()
                       for key in keys]
        near = [p for p in points if abs(p - t) <= limit]
        if near:
            return float(min(near, key=lambda p: abs(p - t)))
        return round(t / grid) * grid

    def set_snapping(self, enabled=None, increment=None):
        if enabled is not None:
            self.snap_enabled = bool(enabled)
        if increment is not None:
            if _finite(increment, "snap increment") <= 0:
                raise ValidationError("snap increment must be > 0")
            self.snap_increment = float(increment)
        return {"enabled": self.snap_enabled,
                "increment": self.snap_increment}

    def keyframe_value_at(self, motion_name, channel, time=None):
        motion = self._motion(motion_name)
        if channel not in motion.tracks:
            raise ValidationError(f"no track {channel!r}")
        t = self.time if time is None else _finite(time, "time")
        value = motion.sample(max(0.0, min(t, motion.duration))) \
            .get(channel)
        if isinstance(value, tuple):
            raise ValidationError(
                f"channel {channel!r} is a tuple channel")
        return float(value)

    # ---- generic clip operations (dispatch by track type)
    def _meta_track_entry(self, track_id):
        for entry in self._editor_meta(create=True)["tracks"]:
            if entry["id"] == track_id:
                return entry
        raise ValidationError(f"unknown timeline track {track_id!r}")

    def _unique_clip_id(self, base):
        existing = {clip["id"] for track in self.editor_tracks()
                    for clip in track["clips"]}
        candidate, n = base, 1
        while candidate in existing:
            n += 1
            candidate = f"{base}_{n}"
        return candidate

    def add_timeline_clip(self, track_id, label=None, start=0.0,
                          duration=1.0, asset_id=None, source_in=0.0,
                          **kwargs):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        start = max(0.0, _finite(start, "clip start"))
        if track["type"] == "audio":
            return self.add_audio_clip(
                track["name"], asset_id=asset_id, start=start,
                duration=duration, source_in=source_in, **kwargs)
        if track["type"] == "motion":
            return self._add_placement(track["name"], label, start,
                                       duration, source_in)
        if track["type"] == "cel":
            raise ValidationError(
                "cel tracks hold one sequence clip; add frames with "
                "add_frame or duplicate the track clip")
        if _finite(duration, "clip duration") <= 0:
            raise ValidationError("clip duration must be > 0")
        if asset_id is not None:
            self.project.asset(asset_id)

        def apply():
            entry = self._meta_track_entry(track_id)
            clip = {"id": self._unique_clip_id(
                        re.sub(r"[^A-Za-z0-9_-]+", "_",
                               label or track["type"]).strip("_")
                        or "clip"),
                    "label": label or track["name"], "start": start,
                    "duration": float(duration),
                    "source_in": max(0.0, _finite(source_in,
                                                  "source_in")),
                    "asset_id": asset_id}
            entry["clips"].append(clip)
            entry["clips"].sort(key=lambda c: (c["start"], c["id"]))
            self.selected_clip = (track_id, clip["id"])
            return dict(clip, end=start + float(duration))
        return self._mutate(f"Add clip to {track_id}", apply)

    def _add_placement(self, layer_name, motion_name, start,
                       duration, source_in):
        if not motion_name:
            raise ValidationError(
                "motion clip needs label=<motion name>")
        self._motion(motion_name)

        def apply():
            layer = next(layer for layer
                         in self.project.timeline.layers
                         if layer.name == layer_name)
            placement = Placement(
                id=self._unique_clip_id(f"{motion_name}_clip"),
                motion=motion_name, start=start,
                offset=float(source_in),
                end=start + float(duration) if duration else None)
            layer.placements.append(placement)
            self.selected_clip = (f"motion:{layer_name}",
                                  placement.id)
            return placement
        return self._mutate("Add motion clip", apply)

    def _placement(self, layer_name, clip_id):
        layer = next((layer for layer
                      in self.project.timeline.layers
                      if layer.name == layer_name), None)
        if layer is None:
            raise ValidationError(f"unknown motion layer {layer_name!r}")
        for placement in layer.placements:
            if placement.id == clip_id:
                return layer, placement
        raise ValidationError(f"unknown clip {clip_id!r}")

    @staticmethod
    def _replace_placement(layer, placement, **changes):
        data = placement.to_dict()
        data.update(changes)
        new = Placement.from_dict(data)
        layer.placements[layer.placements.index(placement)] = new
        return new

    def move_clip(self, track_id, clip_id, start, snap=None):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        start = max(0.0, _finite(start, "clip start"))
        if self.snap_enabled if snap is None else snap:
            start = self.snap_time(start)
        if track["type"] == "audio":
            return self.move_audio_clip(track["name"], clip_id, start)
        if track["type"] == "cel":
            return self._set_cel_placement(track["name"], start=start)

        def apply():
            if track["type"] == "motion":
                layer, placement = self._placement(track["name"],
                                                   clip_id)
                length = None
                if placement.end is not None:
                    length = placement.end - placement.start
                return self._replace_placement(
                    layer, placement, start=start,
                    end=start + length if length else None)
            entry = self._meta_track_entry(track_id)
            clip = self._meta_clip(entry, clip_id)
            clip["start"] = start
            entry["clips"].sort(key=lambda c: (c["start"], c["id"]))
            return dict(clip, end=start + clip["duration"])
        return self._mutate(f"Move clip {clip_id}", apply)

    @staticmethod
    def _meta_clip(entry, clip_id):
        for clip in entry["clips"]:
            if clip["id"] == clip_id:
                return clip
        raise ValidationError(f"unknown clip {clip_id!r}")

    def trim_clip(self, track_id, clip_id, start=None, duration=None,
                  source_in=None, end=None):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        if all(v is None for v in (start, duration, source_in, end)):
            raise ValidationError(
                "trim needs start, duration, source_in and/or end")
        if track["type"] == "audio":
            clip = self.project.audio.track(track["name"]).clip(clip_id)
            if end is not None:
                duration = _finite(end, "clip end") - (
                    clip.start if start is None else start)
            return self.trim_audio_clip(
                track["name"], clip_id, start=start,
                duration=duration, source_in=source_in)
        if track["type"] == "cel":
            changes = {}
            if start is not None:
                changes["start"] = start
            if source_in is not None:
                changes["source_in"] = source_in
            if duration is not None:
                changes["duration"] = duration
            if end is not None:
                place = self._editor_meta()["cel_placements"].get(
                    track["name"]) or {}
                changes["duration"] = _finite(end, "clip end") - float(
                    changes.get("start", place.get("start", 0.0)))
            return self._set_cel_placement(track["name"], **changes)

        def apply():
            if track["type"] == "motion":
                layer, placement = self._placement(track["name"],
                                                   clip_id)
                changes = {}
                new_start = placement.start if start is None \
                    else max(0.0, _finite(start, "clip start"))
                changes["start"] = new_start
                if source_in is not None:
                    changes["offset"] = _finite(source_in, "source_in")
                if end is not None:
                    changes["end"] = _finite(end, "clip end")
                elif duration is not None:
                    if _finite(duration, "duration") <= 0:
                        raise ValidationError("duration must be > 0")
                    changes["end"] = new_start + float(duration)
                elif placement.end is not None:
                    changes["end"] = placement.end + (
                        new_start - placement.start)
                return self._replace_placement(layer, placement,
                                               **changes)
            entry = self._meta_track_entry(track_id)
            clip = self._meta_clip(entry, clip_id)
            if start is not None:
                clip["start"] = max(0.0, _finite(start, "clip start"))
            if source_in is not None:
                clip["source_in"] = max(
                    0.0, _finite(source_in, "source_in"))
            if end is not None:
                clip["duration"] = _finite(end, "clip end") \
                    - clip["start"]
            elif duration is not None:
                clip["duration"] = _finite(duration, "duration")
            if clip["duration"] <= 0:
                raise ValidationError("clip duration must be > 0")
            entry["clips"].sort(key=lambda c: (c["start"], c["id"]))
            return dict(clip, end=clip["start"] + clip["duration"])
        return self._mutate(f"Trim clip {clip_id}", apply)

    def _set_cel_placement(self, sequence_id, start=None,
                           source_in=None, duration=None):
        self._cel_sequence(sequence_id)

        def apply():
            meta = self._editor_meta(create=True)
            place = dict(meta["cel_placements"].get(sequence_id) or
                         {"start": 0.0, "source_in": 0.0,
                          "duration": None})
            if start is not None:
                place["start"] = max(0.0, _finite(start, "clip start"))
            if source_in is not None:
                place["source_in"] = max(
                    0.0, _finite(source_in, "source_in"))
            if duration is not None:
                if _finite(duration, "duration") <= 0:
                    raise ValidationError("duration must be > 0")
                place["duration"] = float(duration)
            meta["cel_placements"][sequence_id] = place
            return dict(place)
        return self._mutate(f"Cel clip {sequence_id}", apply)

    def split_clip(self, track_id, clip_id, at):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        at = _finite(at, "split time")
        if track["type"] == "audio":
            return self.split_audio_clip(track["name"], clip_id, at)
        if track["type"] == "cel":
            raise ValidationError(
                "split a cel sequence by duplicating frames into a "
                "new sequence; the sequence clip itself is one clip")

        def apply():
            if track["type"] == "motion":
                layer, placement = self._placement(track["name"],
                                                   clip_id)
                motion = self._motion(placement.motion)
                end = placement.end if placement.end is not None else \
                    placement.start + motion.duration / abs(
                        placement.speed)
                if not placement.start < at < end:
                    raise ValidationError(
                        f"split time {at} outside clip {clip_id!r}")
                right = Placement(
                    id=self._unique_clip_id(f"{clip_id}_b"),
                    motion=placement.motion, start=at,
                    speed=placement.speed, reverse=placement.reverse,
                    loop=placement.loop,
                    offset=placement.offset + (at - placement.start),
                    end=end, weight=placement.weight,
                    mode=placement.mode, mask=placement.mask)
                left = self._replace_placement(layer, placement,
                                               end=at)
                layer.placements.append(right)
                return left, right
            entry = self._meta_track_entry(track_id)
            clip = self._meta_clip(entry, clip_id)
            offset = at - clip["start"]
            if not 0 < offset < clip["duration"]:
                raise ValidationError(
                    f"split time {at} outside clip {clip_id!r}")
            right = dict(clip, id=self._unique_clip_id(
                f"{clip_id}_b"), start=at,
                duration=clip["duration"] - offset,
                source_in=clip.get("source_in", 0.0) + offset)
            clip["duration"] = offset
            entry["clips"].append(right)
            entry["clips"].sort(key=lambda c: (c["start"], c["id"]))
            return (dict(clip, end=at),
                    dict(right, end=at + right["duration"]))
        return self._mutate(f"Split clip {clip_id}", apply)

    def duplicate_clip(self, track_id, clip_id, start=None):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        clip = next((c for c in track["clips"] if c["id"] == clip_id),
                    None)
        if clip is None:
            raise ValidationError(f"unknown clip {clip_id!r}")
        start = clip["end"] if start is None else max(
            0.0, _finite(start, "clip start"))
        if track["type"] == "audio":
            return self.duplicate_audio_clip(track["name"], clip_id,
                                             start)
        if track["type"] == "cel":
            raise ValidationError(
                "duplicate a cel sequence with duplicate_frame / a "
                "new sequence instead")

        def apply():
            if track["type"] == "motion":
                layer, placement = self._placement(track["name"],
                                                   clip_id)
                data = placement.to_dict()
                length = (placement.end - placement.start) \
                    if placement.end is not None else None
                data.update(id=self._unique_clip_id(f"{clip_id}_copy"),
                            start=start,
                            end=start + length if length else None)
                copy = Placement.from_dict(data)
                layer.placements.append(copy)
                return copy
            entry = self._meta_track_entry(track_id)
            source = self._meta_clip(entry, clip_id)
            copy = dict(source,
                        id=self._unique_clip_id(f"{clip_id}_copy"),
                        start=start)
            entry["clips"].append(copy)
            entry["clips"].sort(key=lambda c: (c["start"], c["id"]))
            return dict(copy, end=start + copy["duration"])
        return self._mutate(f"Duplicate clip {clip_id}", apply)

    def delete_clip(self, track_id, clip_id):
        track = self._editor_track(track_id)
        self._check_unlocked(track_id)
        if track["type"] == "audio":
            return self.delete_audio_clip(track["name"], clip_id)
        if track["type"] == "cel":
            return self.delete_cel_sequence(track["name"])

        def apply():
            if track["type"] == "motion":
                layer, placement = self._placement(track["name"],
                                                   clip_id)
                layer.placements.remove(placement)
            else:
                entry = self._meta_track_entry(track_id)
                entry["clips"].remove(self._meta_clip(entry, clip_id))
            if self.selected_clip == (track_id, clip_id):
                self.selected_clip = None
            return clip_id
        return self._mutate(f"Delete clip {clip_id}", apply)

    def select_clip(self, track_id, clip_id):
        track = self._editor_track(track_id)
        if clip_id not in {c["id"] for c in track["clips"]}:
            raise ValidationError(f"unknown clip {clip_id!r}")
        self.selected_track = track_id
        self.selected_clip = (track_id, clip_id)
        return next(c for c in track["clips"] if c["id"] == clip_id)

    # ---- audio tracks / clips / waveform / mixdown
    def _audio_clip_dict(self, track, clip):
        clip_pan = self._editor_meta()["audio_clip_pan"].get(clip.id)
        clip_pan = 0.0 if clip_pan is None else float(clip_pan)
        return {"id": clip.id, "label": clip.asset_id or clip.id,
                "asset_id": clip.asset_id, "start": clip.start,
                "end": clip.end, "duration": clip.duration,
                "source_in": clip.source_in, "gain_db": clip.gain_db,
                # Effective pan = clip pan + track pan (mixdown).
                "pan": max(-1.0, min(1.0, clip_pan + track.pan)),
                "clip_pan": clip_pan, "track_pan": track.pan,
                "fade_in": clip.fade_in, "fade_out": clip.fade_out,
                "muted": clip.muted, "loop": clip.loop}

    def audio_tracks(self):
        if not self.project:
            return []
        return [{"id": t.id, "kind": t.kind, "gain_db": t.gain_db,
                 "pan": t.pan, "muted": t.muted, "solo": t.solo,
                 "clips": [self._audio_clip_dict(t, c)
                           for c in t.effective_clips()]}
                for t in self.project.audio.tracks]

    def add_audio_track(self, name=None, kind="music", gain_db=0.0,
                        pan=0.0, muted=False, solo=False):
        if kind not in AUDIO_TRACK_KINDS:
            raise ValidationError(
                f"audio kind must be one of {AUDIO_TRACK_KINDS}")

        def apply():
            existing = {t.id for t in self.project.audio.tracks}
            base = re.sub(r"[^A-Za-z0-9_-]+", "_",
                          name or kind).strip("_") or kind
            candidate, n = base, 1
            while candidate in existing:
                n += 1
                candidate = f"{base}_{n}"
            track = AudioTrackSpec(
                id=candidate, kind=kind, gain_db=float(gain_db),
                pan=float(pan), muted=bool(muted), solo=bool(solo))
            self.project.audio.add_track(track)
            self.selected_track = f"audio:{candidate}"
            return track
        return self._mutate("Add audio track", apply)

    def delete_audio_track(self, track_id):
        self._check_unlocked(f"audio:{track_id}")
        return self._mutate(
            f"Delete audio track {track_id}",
            lambda: self.project.audio.remove_track(track_id))

    def set_audio_track(self, track_id, kind=None, gain_db=None,
                        pan=None, muted=None, solo=None):
        if all(v is None for v in (kind, gain_db, pan, muted, solo)):
            raise ValidationError("pass a track setting to change")
        if kind is not None and kind not in AUDIO_TRACK_KINDS:
            raise ValidationError(
                f"audio kind must be one of {AUDIO_TRACK_KINDS}")

        def apply():
            track = self.project.audio.track(track_id)
            data = track.to_dict()
            for key, value in (("kind", kind), ("gain_db", gain_db),
                               ("pan", pan), ("muted", muted),
                               ("solo", solo)):
                if value is not None:
                    data[key] = value
            new = AudioTrackSpec.from_dict(data)
            index = self.project.audio.tracks.index(track)
            self.project.audio.tracks[index] = new
            if muted is not None:
                meta = self._editor_meta(create=True)
                flags = dict(self._track_flags(f"audio:{track_id}"))
                flags["muted"] = bool(muted)
                meta["flags"][f"audio:{track_id}"] = flags
            return new
        return self._mutate(f"Audio track {track_id}", apply)

    def _asset_file(self, asset):
        """Real file for an asset: project file, else materialised
        embedded bytes in a temp file (caller keeps it alive)."""
        root = self._project_root()
        if root and (root / asset.path).is_file():
            return root / asset.path, None
        embedded = (asset.metadata or {}).get("embedded_b64")
        if embedded:
            handle = tempfile.NamedTemporaryFile(
                suffix=Path(asset.path).suffix or ".bin", delete=False)
            handle.write(base64.b64decode(embedded))
            handle.close()
            return Path(handle.name), handle.name
        raise ValidationError(
            f"asset {asset.id!r} file {asset.path} is missing; "
            "save/relink the project first")

    def import_audio(self, source, track_id=None, kind="music",
                     start=0.0, gain_db=0.0, pan=0.0, fade_in=0.0,
                     fade_out=0.0):
        """Import a WAV (waveform/duration read for real) onto a
        track as a clip.  Works unsaved (embedded); on save the
        file lands in the project like bitmap cels."""
        source = Path(source)
        if not source.is_file():
            raise ValidationError(f"audio {source} is not a file")
        duration = None
        if source.suffix.lower() == ".wav":
            duration = analyze_wav(source, buckets=8).duration

        def apply():
            if track_id is None:
                existing = {t.id for t in self.project.audio.tracks}
                base = kind
                candidate, n = base, 1
                while candidate in existing:
                    n += 1
                    candidate = f"{base}_{n}"
                self.project.audio.add_track(AudioTrackSpec(
                    id=candidate, kind=kind))
                track = candidate
            else:
                track = self.project.audio.track(track_id).id
            stem = re.sub(r"[^A-Za-z0-9_-]+", "_",
                          source.stem).strip("_") or "audio"
            asset_id = self._unique_asset_id(stem)
            suffix = source.suffix.lower() or ".wav"
            asset = Asset(
                id=asset_id, kind="audio",
                path=f"assets/{asset_id}{suffix}",
                metadata={"source_name": source.name,
                          "duration": duration,
                          "embedded_b64": base64.b64encode(
                              source.read_bytes()).decode("ascii")})
            self.project.assets.append(asset)
            clip = self._add_audio_clip_inner(
                track, asset_id, start, duration, 0.0, gain_db, pan,
                fade_in, fade_out)
            self._sync_embedded_assets()
            return clip
        return self._mutate(f"Import audio {source.name}", apply)

    def _add_audio_clip_inner(self, track_id, asset_id, start,
                              duration, source_in, gain_db, pan,
                              fade_in, fade_out, muted=False,
                              loop=False, clip_id=None):
        clip = AudioClipSpec(
            id=clip_id or self._unique_clip_id(
                f"{asset_id or track_id}_clip"),
            asset_id=asset_id, start=float(start),
            source_in=float(source_in), duration=duration,
            gain_db=float(gain_db), fade_in=float(fade_in),
            fade_out=float(fade_out), muted=bool(muted),
            loop=bool(loop))
        self.project.audio.add_clip(track_id, clip)
        if pan is not None:
            if not -1.0 <= _finite(pan, "pan") <= 1.0:
                raise ValidationError("pan must be in -1..1")
            self._editor_meta(create=True)["audio_clip_pan"][clip.id] \
                = float(pan)
        self.selected_clip = (f"audio:{track_id}", clip.id)
        return clip

    def add_audio_clip(self, track_id, asset_id=None, start=0.0,
                       duration=None, source_in=0.0, gain_db=0.0,
                       pan=None, fade_in=0.0, fade_out=0.0,
                       muted=False, loop=False, clip_id=None):
        self._check_unlocked(f"audio:{track_id}")
        if asset_id is not None:
            self.project.asset(asset_id)
        return self._mutate(
            "Add audio clip",
            lambda: self._add_audio_clip_inner(
                track_id, asset_id, start, duration, source_in,
                gain_db, pan, fade_in, fade_out, muted, loop, clip_id))

    def set_audio_clip(self, track_id, clip_id, start=None,
                       duration=None, source_in=None, gain_db=None,
                       pan=None, fade_in=None, fade_out=None,
                       muted=None, loop=None):
        """Trim/source-in/gain/pan/fades/mute in one undoable edit.
        Pan is per-clip editor state; mixdown combines it with the
        track pan."""
        self._check_unlocked(f"audio:{track_id}")
        if pan is not None and not -1.0 <= _finite(pan, "pan") <= 1.0:
            raise ValidationError("pan must be in -1..1")
        changes = {k: v for k, v in (
            ("start", start), ("duration", duration),
            ("source_in", source_in), ("gain_db", gain_db),
            ("fade_in", fade_in), ("fade_out", fade_out),
            ("muted", muted), ("loop", loop)) if v is not None}
        if not changes and pan is None:
            raise ValidationError("pass a clip setting to change")

        def apply():
            track = self.project.audio.track(track_id)
            clip = track.clip(clip_id)
            if changes:
                clip = self.project.audio._replace_clip(
                    track, clip, **changes)
            if pan is not None:
                self._editor_meta(create=True)["audio_clip_pan"][
                    clip_id] = float(pan)
            return self._audio_clip_dict(track, clip)
        return self._mutate(f"Audio clip {clip_id}", apply)

    def move_audio_clip(self, track_id, clip_id, start):
        self._check_unlocked(f"audio:{track_id}")
        return self._mutate(
            f"Move audio clip {clip_id}",
            lambda: self.project.audio.move_clip(
                track_id, clip_id, max(0.0, _finite(start, "start"))))

    def trim_audio_clip(self, track_id, clip_id, start=None,
                        duration=None, source_in=None):
        self._check_unlocked(f"audio:{track_id}")
        return self._mutate(
            f"Trim audio clip {clip_id}",
            lambda: self.project.audio.trim_clip(
                track_id, clip_id, start=start, duration=duration,
                source_in=source_in))

    def split_audio_clip(self, track_id, clip_id, at):
        self._check_unlocked(f"audio:{track_id}")

        def apply():
            pan = self._editor_meta()["audio_clip_pan"].get(clip_id)
            left, right = self.project.audio.split_clip(
                track_id, clip_id, _finite(at, "split time"),
                new_clip_id=self._unique_clip_id(f"{clip_id}_b"))
            if pan is not None:
                self._editor_meta(create=True)["audio_clip_pan"][
                    right.id] = pan
            return left, right
        return self._mutate(f"Split audio clip {clip_id}", apply)

    def duplicate_audio_clip(self, track_id, clip_id, start):
        self._check_unlocked(f"audio:{track_id}")

        def apply():
            pan = self._editor_meta()["audio_clip_pan"].get(clip_id)
            copy = self.project.audio.duplicate_clip(
                track_id, clip_id,
                self._unique_clip_id(f"{clip_id}_copy"),
                max(0.0, _finite(start, "start")))
            if pan is not None:
                self._editor_meta(create=True)["audio_clip_pan"][
                    copy.id] = pan
            return copy
        return self._mutate(f"Duplicate audio clip {clip_id}", apply)

    def delete_audio_clip(self, track_id, clip_id):
        self._check_unlocked(f"audio:{track_id}")

        def apply():
            removed = self.project.audio.remove_clip(track_id, clip_id)
            self._editor_meta(create=True)["audio_clip_pan"].pop(
                clip_id, None)
            return removed
        return self._mutate(f"Delete audio clip {clip_id}", apply)

    def waveform(self, asset_id=None, track_id=None, clip_id=None,
                 buckets=200):
        """Waveform peaks from xsx.audio_analysis.  With a clip,
        peaks cover exactly its source_in..source_in+duration
        window (what the timeline draws inside the clip)."""
        clip = None
        if track_id is not None and clip_id is not None:
            clip = self.project.audio.track(track_id).clip(clip_id)
            asset_id = clip.asset_id
        if not asset_id:
            raise ValidationError(
                "waveform needs asset_id or track_id+clip_id")
        asset = self.project.asset(asset_id)
        path, temp = self._asset_file(asset)
        try:
            if clip is None:
                data = analyze_wav(path, buckets=buckets).to_dict()
                data["asset_id"] = asset_id
                return data
            rate, channels = read_wav_samples(path)
            mono = [sum(ch[i] for ch in channels) / len(channels)
                    for i in range(min(len(c) for c in channels))]
            first = int(clip.source_in * rate)
            window = mono[first:]
            if clip.duration is not None:
                window = window[:int(clip.duration * rate)]
            peaks = peaks_from_samples(window, buckets)
            return {"asset_id": asset_id, "clip_id": clip.id,
                    "sample_rate": rate, "channels": len(channels),
                    "duration": len(window) / rate,
                    "source_in": clip.source_in,
                    "peaks": [list(p) for p in peaks]}
        finally:
            if temp:
                os.unlink(temp)

    def mixdown_audio(self, out_path, ceiling_dbfs=-1.0):
        """Real stereo WAV mixdown of audible clips: start,
        source_in, duration, clip+track+master gain, combined
        clip/track pan and fades all reach xsx.audio_analysis
        mix_wavs.  Hidden (visible=False) tracks are excluded."""
        if not self.project:
            raise RuntimeError("No project")
        clips, temps = [], []
        try:
            for track in self.project.audio.audible_tracks():
                if not self._track_flags(
                        f"audio:{track.id}")["visible"]:
                    continue
                for clip in track.effective_clips():
                    if clip.muted or not clip.asset_id:
                        continue
                    path, temp = self._asset_file(
                        self.project.asset(clip.asset_id))
                    if temp:
                        temps.append(temp)
                    pan = self._audio_clip_dict(track, clip)["pan"]
                    clips.append({
                        "path": str(path), "start": clip.start,
                        "source_in": clip.source_in,
                        "duration": clip.duration,
                        "gain_db": clip.gain_db + track.gain_db
                        + self.project.audio.master_gain_db,
                        "pan": max(-1.0, min(1.0, pan)),
                        "fade_in": clip.fade_in,
                        "fade_out": clip.fade_out})
            if not clips:
                raise ValidationError(
                    "no audible audio clips to mix down")
            result = mix_wavs(clips, out_path,
                              ceiling_dbfs=ceiling_dbfs)
            result["clips"] = len(clips)
            return result
        finally:
            for temp in temps:
                try:
                    os.unlink(temp)
                except OSError:
                    pass

    # ------------------------------------------------------------ misc
    def import_asset(self, source, asset_id=None, kind="other"):
        if not self.path:
            raise RuntimeError("Save project before importing assets")
        return self._mutate(
            f"Import {Path(source).name}",
            lambda: self.project.import_asset(
                source, asset_id or Path(source).stem, kind))

    def set_time(self, t):
        duration = self.project.duration if self.project else 0
        self.time = max(0.0, min(float(t), duration))
        return self.preview_state()

    def preview_state(self):
        if not self.project:
            return {}
        return self._augment_preview(self.project.sample(self.time))

    def viewport_items(self, onion_skin=False):
        return self._apply_timeline_pro_to_items(
            viewport_items(self.project, self.time,
                           onion_skin=onion_skin))

    def run_code(self, code):
        """Execute user animation code with project/xsx in scope.
        Undoable; a failing script rolls back partial mutations."""
        if not self.project:
            return {"ok": False, "error": "No project"}
        before = self._snapshot("Run code")
        namespace = {"project": self.project, "controller": self}
        import xsx
        namespace["xsx"] = xsx
        try:
            exec(compile(code, "<xsx-code-editor>", "exec"), namespace)
            self.project.validate()
        except Exception:
            self._restore(before)
            return {"ok": False, "error": traceback.format_exc()}
        if before["project"] != self.project.to_dict():
            self._undo.append(before)
            self._redo = []
            self._persist_history()
        return {"ok": True, "preview": self.preview_state()}

    def set_material(self, name, **kwargs):
        def apply():
            material = self._find("material", name)
            data = material.to_dict()
            for key, value in kwargs.items():
                if key in ("roughness", "metallic", "base_color"):
                    data["overrides"][key] = value
                else:
                    data[key] = value
            index = self.project.materials.index(material)
            self.project.materials[index] = MaterialSpec.from_dict(data)
            return self.project.materials[index]
        return self._mutate(f"Material {name}", apply)

    def set_lighting(self, **kwargs):
        def apply():
            for key, value in kwargs.items():
                setattr(self.project.lighting, key, value)
            return self.project.lighting
        return self._mutate("Lighting", apply)

    def start_render(self, outdir=None):
        job = RenderJob(
            self.project,
            outdir or (Path(self.path).parent / "render" if self.path
                       else Path.cwd() / "xsx-render"))
        self.jobs.append(job)
        return job.start()

    def dependency_report(self):
        report = _installer.dependency_report(sys.executable)
        selected = report["python"]["selected"] or {}
        return {"python": selected.get("version"),
                "python_detail": selected,
                "pillow": selected.get("pillow"),
                "tkinter": selected.get("tkinter"),
                "blender": self.blender.status(),
                "ffmpeg": shutil.which("ffmpeg"),
                "ffprobe": shutil.which("ffprobe"),
                "warnings": report["warnings"],
                "problems": report["problems"]}
