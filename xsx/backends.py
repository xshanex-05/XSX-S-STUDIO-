"""Backend interface and the two built-in backends.

A backend turns a validated project into preview/render job plans
and, where it can, executes frames.  Blender is the main 3D backend
but not the only one: the pure-Python 2D/vector backend actually
samples and renders SVG/PNG frames with no external application.

The Blender backend in core deliberately does *not* import
Blender's Python API and does not fake renders: it validates 3D
projects and produces plans for the Blender execution layer (the
studio add-on builder's scope), whose frame provider the render
queue then executes.
"""
from __future__ import annotations

import html
import math
from pathlib import Path
from typing import Any, Optional, Protocol, Union, runtime_checkable

from .errors import RenderError, ValidationError
from .project import Project, preview, render
from .render import JobPlan, RenderQueue
from .two_d import Element2D


@runtime_checkable
class Backend(Protocol):
    """Stable backend interface.  Implementations register through
    ``xsx.extensions.register_backend``."""

    name: str
    dimensions: tuple[str, ...]

    def validate_project(self, project: Project) -> list[str]:
        """Problems that stop this backend (empty = ready)."""
        ...

    def plan_preview(self, project: Project, frame: int = 1) -> JobPlan:
        ...

    def plan_render(self, project: Project,
                    frames: Any = None) -> JobPlan:
        ...

    def frame_provider(self, project: Project):
        """A RenderQueue frame provider, or None when this backend
        cannot execute frames in-process."""
        ...


class BlenderBackend:
    """Main 3D backend (planning side).  Execution happens in the
    Blender layer through a frame provider; see module docstring."""

    name = "blender"
    dimensions = ("3d", "hybrid")

    def validate_project(self, project: Project) -> list[str]:
        problems: list[str] = []
        try:
            project.validate()
        except ValidationError as exc:
            problems.append(str(exc))
        if project.dimension == "2d":
            problems.append(
                "Blender backend serves 3d/hybrid projects; this "
                "project is 2d (use the vector2d backend)")
        if not project.scenes:
            problems.append("Blender backend needs at least one scene")
        if project.director.shots:
            problems.extend(project.director.validate())
        return problems

    def _require(self, project: Project) -> None:
        problems = self.validate_project(project)
        if problems:
            raise ValidationError(
                "project is not ready for the Blender backend: "
                + "; ".join(problems))

    def plan_preview(self, project: Project, frame: int = 1) -> JobPlan:
        self._require(project)
        return preview(project, frame=frame)

    def plan_render(self, project: Project, frames: Any = None) -> JobPlan:
        self._require(project)
        return render(project, frames=frames)

    def frame_provider(self, project: Project) -> None:
        return None  # executed by the Blender layer, not core


def _transform_attr(element: Element2D,
                    by_id: dict[str, Element2D]) -> str:
    """SVG transform for an element including its parent chain.
    Each element rotates/scales around its pivot."""
    parts: list[str] = []
    chain = []
    current: Optional[Element2D] = element
    while current is not None:
        chain.append(current)
        current = by_id.get(current.parent_id) if current.parent_id else None
    # Element x/y are in parent space; shapes draw in local space
    # (origin at the element's own x/y).  Each chain level therefore
    # translates by x/y and rotates/scales around the local pivot.
    for item in reversed(chain):
        pivot_x = item.pivot[0] * item.width
        pivot_y = item.pivot[1] * item.height
        parts.append(
            f"translate({item.x + pivot_x:g} {item.y + pivot_y:g}) "
            f"rotate({item.rotation_deg:g}) "
            f"scale({item.scale_x:g} {item.scale_y:g}) "
            f"translate({-pivot_x:g} {-pivot_y:g})")
    return " ".join(parts)


def _element_svg(element: Element2D, by_id: dict[str, Element2D]) -> str:
    common = (f'opacity="{element.opacity:g}" '
              f'transform="{_transform_attr(element, by_id)}"')
    paint = (f'fill="{element.fill_hex()}" stroke="{element.stroke_hex()}" '
             f'stroke-width="{element.stroke_width:g}"')
    w, h = element.width, element.height
    if element.kind == "rect":
        return (f'<rect x="0" y="0" width="{w:g}" height="{h:g}" '
                f'rx="{element.corner_radius:g}" {paint} {common}/>')
    if element.kind == "circle":
        return (f'<circle cx="{w / 2:g}" cy="{h / 2:g}" '
                f'r="{min(w, h) / 2:g}" {paint} {common}/>')
    if element.kind == "ellipse":
        return (f'<ellipse cx="{w / 2:g}" cy="{h / 2:g}" '
                f'rx="{w / 2:g}" ry="{h / 2:g}" {paint} {common}/>')
    if element.kind in ("line", "polygon"):
        points = " ".join(f"{px:g},{py:g}"
                          for px, py in element.points)
        tag = "polyline" if element.kind == "line" else "polygon"
        fill = "none" if element.kind == "line" else element.fill_hex()
        return (f'<{tag} points="{points}" fill="{fill}" '
                f'stroke="{element.stroke_hex()}" '
                f'stroke-width="{element.stroke_width:g}" {common}/>')
    if element.kind == "path":
        return (f'<path d="{html.escape(element.path_data, quote=True)}" '
                f'{paint} {common}/>')
    if element.kind == "text":
        return (f'<text x="0" y="{element.font_size:g}" '
                f'font-size="{element.font_size:g}" '
                f'fill="{element.fill_hex()}" {common}>'
                f'{html.escape(element.text)}</text>')
    if element.kind == "image":
        return (f'<image href="{html.escape(element.asset_id or "", quote=True)}" '
                f'x="0" y="0" width="{w:g}" height="{h:g}" {common}/>')
    raise RenderError(f"cannot render element kind {element.kind!r}")


class Vector2DBackend:
    """Pure-Python 2D/vector backend: samples the timeline, resolves
    element bindings, renders real SVG frames and PNG frames
    (PNG via Pillow when available)."""

    name = "vector2d"
    dimensions = ("2d", "hybrid")

    def validate_project(self, project: Project) -> list[str]:
        problems: list[str] = []
        try:
            project.validate()
        except ValidationError as exc:
            problems.append(str(exc))
        if project.canvas is None:
            problems.append("vector2d backend needs a 2D canvas")
        return problems

    def _require(self, project: Project) -> None:
        problems = self.validate_project(project)
        if problems:
            raise ValidationError(
                "project is not ready for the vector2d backend: "
                + "; ".join(problems))

    def plan_preview(self, project: Project, frame: int = 1) -> JobPlan:
        self._require(project)
        return preview(project, frame=frame)

    def plan_render(self, project: Project, frames: Any = None) -> JobPlan:
        self._require(project)
        return render(project, frames=frames)

    def resolved_elements(self, project: Project,
                          time: float) -> list[Element2D]:
        self._require(project)
        pose = project.timeline.sample(time, project.motions_by_name)
        assert project.canvas is not None
        return [element.resolved(pose)
                for element in project.canvas.ordered_elements()
                if element.visible]

    def render_svg(self, project: Project, time: float) -> str:
        self._require(project)
        canvas = project.canvas
        assert canvas is not None
        elements = self.resolved_elements(project, time)
        by_id = {element.id: element for element in elements}
        # Parents may be invisible; keep them for transform chains.
        pose = project.timeline.sample(time, project.motions_by_name)
        for element in canvas.elements:
            if element.id not in by_id:
                by_id[element.id] = element.resolved(pose)
        background = ""
        if canvas.background is not None:
            from .two_d import _hex

            background = (f'<rect width="{canvas.width}" '
                          f'height="{canvas.height}" '
                          f'fill="{_hex(canvas.background)}"/>')
        body = "\n".join(_element_svg(element, by_id)
                         for element in elements)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'width="{canvas.width}" height="{canvas.height}" '
                f'viewBox="0 0 {canvas.width} {canvas.height}">\n'
                f'{background}\n{body}\n</svg>\n')

    def render_png(self, project: Project, time: float,
                   width: Optional[int] = None,
                   height: Optional[int] = None) -> bytes:
        """Rasterize one frame with Pillow.  Shapes, lines, polygons
        and text are drawn; path/image elements raise loudly rather
        than silently vanishing (use SVG for those)."""
        self._require(project)
        try:
            from PIL import Image, ImageDraw
        except ImportError as exc:
            raise RenderError(
                "PNG rendering needs Pillow; SVG rendering does not"
            ) from exc
        canvas = project.canvas
        assert canvas is not None
        out_w = width or canvas.width
        out_h = height or canvas.height
        scale_x, scale_y = out_w / canvas.width, out_h / canvas.height
        background = tuple(round(c * 255) for c in canvas.background) \
            if canvas.background else (0, 0, 0)
        image = Image.new("RGB", (out_w, out_h), background)
        draw = ImageDraw.Draw(image, "RGBA")
        elements = self.resolved_elements(project, time)
        by_id = {element.id: element for element in elements}

        def world(element: Element2D) -> tuple[float, float, float]:
            """Approximate world x/y/rotation through the parent
            chain (translation + rotation composition)."""
            chain = []
            current: Optional[Element2D] = element
            while current is not None:
                chain.append(current)
                current = by_id.get(current.parent_id) \
                    if current.parent_id else None
            x = y = rotation = 0.0
            for item in reversed(chain):
                radians = math.radians(rotation)
                x += item.x * math.cos(radians) - item.y * math.sin(radians)
                y += item.x * math.sin(radians) + item.y * math.cos(radians)
                rotation += item.rotation_deg
            return x, y, rotation

        for element in elements:
            if element.kind in ("path", "image"):
                raise RenderError(
                    f"PNG backend cannot rasterize {element.kind} "
                    f"element {element.id!r}; render SVG instead")
            wx, wy, _rotation = world(element)
            x0, y0 = wx * scale_x, wy * scale_y
            x1 = (wx + element.width * element.scale_x) * scale_x
            y1 = (wy + element.height * element.scale_y) * scale_y
            fill = tuple(round(c * 255) for c in element.fill) \
                if element.fill else None
            if fill is not None:
                fill = fill + (round(element.opacity * 255),)
            outline = tuple(round(c * 255) for c in element.stroke) \
                if element.stroke else None
            stroke_width = max(1, round(element.stroke_width * scale_x)) \
                if element.stroke_width else 1
            if element.kind == "rect":
                draw.rounded_rectangle(
                    [x0, y0, x1, y1],
                    radius=element.corner_radius * scale_x,
                    fill=fill, outline=outline, width=stroke_width)
            elif element.kind in ("circle", "ellipse"):
                draw.ellipse([x0, y0, x1, y1], fill=fill,
                             outline=outline, width=stroke_width)
            elif element.kind in ("line", "polygon"):
                points = [((wx + px) * scale_x, (wy + py) * scale_y)
                          for px, py in element.points]
                if element.kind == "line":
                    draw.line(points, fill=outline or fill,
                              width=stroke_width)
                else:
                    draw.polygon(points, fill=fill, outline=outline)
            elif element.kind == "text":
                draw.text((x0, y0), element.text, fill=fill)
        from io import BytesIO

        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def frame_provider(self, project: Project):
        """RenderQueue provider rendering SVG or PNG by the plan's
        image format."""
        self._require(project)

        def provide(plan: JobPlan, frame: int, output: Path) -> bytes:
            time = min((frame - project.render_spec.frame_start)
                       / project.fps, project.duration)
            image_format = plan.render_spec.get("image_format", "png")
            if image_format == "svg":
                return self.render_svg(project, time).encode("utf-8")
            if image_format == "png":
                return self.render_png(
                    project, time,
                    width=plan.render_spec.get("width"),
                    height=plan.render_spec.get("height"))
            raise RenderError(
                f"vector2d backend renders svg/png, not {image_format!r}")

        return provide

    def export_frames(self, project: Project, root: Union[str, Path],
                      frames: Any = None) -> dict[str, Any]:
        """Plan + execute a frame export through the render queue
        (cache/resume included)."""
        plan = self.plan_render(project, frames=frames)
        queue = RenderQueue([plan], root=root,
                            state_path=Path(root) / ".xsx-queue-state.json")
        return queue.execute(self.frame_provider(project))


def register_builtin_backends() -> None:
    from .extensions import list_backends, register_backend

    existing = set(list_backends())
    for backend in (BlenderBackend(), Vector2DBackend()):
        if backend.name not in existing:
            register_backend(backend)
