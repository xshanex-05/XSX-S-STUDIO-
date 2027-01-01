"""Headless-testable XSX Studio desktop controller.

All UI actions go through this class; Tkinter (app.py) is only a view.
Every project mutation is undoable: a snapshot of the project dict is
pushed before the change, validation failure rolls the change back,
and the undo/redo stacks persist in a sidecar history file next to
the project so undo still works after save + reopen.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from xsx import (Canvas2D, Element2D, Key, Motion, Placement, Project,
                 TimelineLayer)
from xsx.errors import ValidationError
from xsx.look import LightSpec, MaterialSpec

try:
    from . import installer as _installer
    from .templates import build_template, template_catalog
except ImportError:  # run as a loose module, not a package
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import installer as _installer  # type: ignore
    from templates import build_template, template_catalog  # type: ignore

INTERPOLATIONS = ("stepped", "linear", "smooth", "ease_in", "ease_out",
                  "ease_in_out", "ease_in_back", "ease_out_back",
                  "ease_in_out_back", "bounce", "spring")
SHAPE_KINDS = ("rect", "circle", "ellipse", "polygon", "line", "text")
HISTORY_NAME = ".xsx-editor-history.json"
_HISTORY_CAP = 50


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


def viewport_items(project, time):
    """Real draw primitives from project data at ``time``.

    2D: canvas elements resolved through their animation bindings.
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
    img = Image.new("RGB", (w, h), (13, 16, 25))
    draw = ImageDraw.Draw(img, "RGBA")
    for it in viewport_items(project, time):
        fill = tuple(int(max(0, min(1, c)) * 255)
                     for c in it["fill"]) + \
            (int(255 * max(0, min(1, it["opacity"]))),)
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
        elif it["kind"] in ("rect", "node"):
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


class StudioController:
    def __init__(self, recent_file=None):
        self.project = None
        self.path = None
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
        self._undo, self._redo = [], []
        return self.project

    def open_project(self, path):
        self.project = Project.open(path)
        self.path = Path(path)
        self.time = 0.0
        self.selected = None
        self._undo, self._redo = [], []
        self._load_history()
        self._remember(path)
        return self.project

    def save(self, path=None):
        if not self.project:
            raise RuntimeError("No project")
        target = path or self.path
        if not target:
            raise RuntimeError("Choose save location")
        result = self.project.save(target)
        self.path = Path(target)
        self._remember(target)
        self._persist_history()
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
        self.selected = tuple(snapshot["selected"]) \
            if snapshot.get("selected") else None
        self.time = float(snapshot.get("time") or 0.0)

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
                "tracks": tracks}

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
        return self.project.sample(self.time)

    def viewport_items(self):
        return viewport_items(self.project, self.time)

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
