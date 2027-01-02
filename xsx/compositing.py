"""Compositing and render-delivery checks for XSX Studio.

A small, honest compositor over float RGBA frame buffers:

- layers with blend modes, opacity, offset, visibility, masks
  (rect / ellipse / polygon / alpha / luminance, feathered,
  invertible) and per-layer colour correction;
- a grade pass: colour correction (exposure, contrast,
  saturation, gamma, temperature/tint, lift/gain), blur, bloom
  and vignette, in that documented order;
- render profiles (preview / draft / standard / final) applied
  to a project ``RenderSpec``;
- hardware detection that reports only what it actually probed
  (CPU count, memory where the OS exposes it, GPU presence via
  nvidia-smi / DRI nodes) and says "unknown" rather than
  guessing;
- frame-sequence validation: missing, black, duplicate (exact
  file and pixel-identical), unreadable and wrong-size frames;
- an ffprobe verification helper that checks a delivered file
  against expected width/height/fps/duration/frame count/codecs
  and reports every check, pass or fail.

Honest limits: buffers are float RGBA in display-referred space
(blend maths clamp to 0..1; values above 1 survive only until a
blend or a save), blur is a box blur, bloom is a threshold +
blur + add, and GPU *detection* does not prove any particular
renderer can use the GPU -- the report says so.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence, Union

from .errors import (RenderError, ValidationError, choice, color, finite,
                     non_negative, positive, require_name, unit_interval)
from .render import FrameRange, RenderSpec, ffprobe_command, parse_ffprobe

BLEND_MODES = ("normal", "multiply", "screen", "overlay", "soft_light",
               "hard_light", "add", "subtract", "difference", "darken",
               "lighten", "color_dodge", "color_burn")
MASK_KINDS = ("rect", "ellipse", "polygon", "alpha", "luminance", "solid")


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _rgba(value: Any, field_name: str) -> tuple[float, float, float, float]:
    if isinstance(value, (str, bytes)) or not hasattr(value, "__iter__"):
        raise ValidationError(f"{field_name} must be an RGB or RGBA tuple")
    items = tuple(value)
    if len(items) == 3:
        rgb = color(items, field_name)
        return (rgb[0], rgb[1], rgb[2], 1.0)
    if len(items) == 4:
        rgb = color(items[:3], field_name)
        return (rgb[0], rgb[1], rgb[2],
                unit_interval(items[3], f"{field_name} alpha"))
    raise ValidationError(f"{field_name} must be an RGB or RGBA tuple")


# ------------------------------------------------------------ frame buffer
@dataclass
class FrameBuffer:
    """Float RGBA pixels, row-major.  RGB may exceed 1.0 (headroom
    for bloom); alpha is 0..1."""

    width: int
    height: int
    pixels: list[tuple[float, float, float, float]]

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"frame {name} must be a positive int")
        if len(self.pixels) != self.width * self.height:
            raise ValidationError(
                f"frame has {len(self.pixels)} pixels for "
                f"{self.width}x{self.height}")
        checked = []
        for pixel in self.pixels:
            if len(pixel) != 4:
                raise ValidationError("pixels must be RGBA tuples")
            r, g, b, a = (finite(pixel[0], "pixel r"),
                          finite(pixel[1], "pixel g"),
                          finite(pixel[2], "pixel b"),
                          unit_interval(pixel[3], "pixel alpha"))
            checked.append((r, g, b, a))
        self.pixels = checked

    @classmethod
    def solid(cls, width: int, height: int,
              colour: Sequence[float] = (0.0, 0.0, 0.0, 1.0)) \
            -> "FrameBuffer":
        rgba = _rgba(colour, "solid colour")
        # width/height validated by the constructor via pixel count;
        # check first so a bad size fails before allocating.
        for name, value in (("width", width), ("height", height)):
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"frame {name} must be a positive int")
        return cls(width, height, [rgba] * (width * height))

    @classmethod
    def from_rows(cls, rows: Sequence[Sequence[Sequence[float]]]) \
            -> "FrameBuffer":
        if not rows or not rows[0]:
            raise ValidationError("frame rows must be non-empty")
        width = len(rows[0])
        pixels = []
        for row in rows:
            if len(row) != width:
                raise ValidationError("frame rows have uneven widths")
            pixels.extend(_rgba(p, "pixel") for p in row)
        return cls(width, len(rows), pixels)

    def to_rows(self) -> list[list[tuple[float, float, float, float]]]:
        return [self.pixels[y * self.width:(y + 1) * self.width]
                for y in range(self.height)]

    def copy(self) -> "FrameBuffer":
        return FrameBuffer(self.width, self.height, list(self.pixels))

    def get(self, x: int, y: int) -> tuple[float, float, float, float]:
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValidationError(f"pixel ({x}, {y}) outside frame")
        return self.pixels[y * self.width + x]

    def set(self, x: int, y: int, pixel: Sequence[float]) -> None:
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValidationError(f"pixel ({x}, {y}) outside frame")
        r, g, b, a = pixel
        self.pixels[y * self.width + x] = (
            finite(r, "pixel r"), finite(g, "pixel g"),
            finite(b, "pixel b"), unit_interval(a, "pixel alpha"))

    def map_pixels(self, fn: Callable[[tuple], tuple]) -> "FrameBuffer":
        return FrameBuffer(self.width, self.height,
                           [fn(p) for p in self.pixels])

    def resize_nearest(self, width: int, height: int) -> "FrameBuffer":
        out = FrameBuffer.solid(width, height, (0.0, 0.0, 0.0, 0.0))
        for y in range(height):
            source_y = min(self.height - 1, y * self.height // height)
            for x in range(width):
                source_x = min(self.width - 1, x * self.width // width)
                out.pixels[y * width + x] = \
                    self.pixels[source_y * self.width + source_x]
        return out

    def luminance_stats(self) -> dict[str, float]:
        values = [0.2126 * r + 0.7152 * g + 0.0722 * b
                  for r, g, b, _a in self.pixels]
        return {"mean": sum(values) / len(values), "min": min(values),
                "max": max(values)}

    def is_black(self, threshold: float = 0.01) -> bool:
        """True when every pixel's brightest channel is at or below
        ``threshold`` (alpha ignored: transparent black is black)."""
        threshold = non_negative(threshold, "black threshold")
        return all(max(r, g, b) <= threshold
                   for r, g, b, _a in self.pixels)

    def pixel_hash(self) -> str:
        """sha256 of the clamped 8-bit RGBA pixels: two frames with
        the same hash are pixel-identical whatever their encoding."""
        raw = bytes(int(round(_clamp01(c) * 255))
                    for pixel in self.pixels for c in pixel)
        return hashlib.sha256(raw).hexdigest()

    # Pillow interchange (lazy: the buffer maths need no Pillow).
    @classmethod
    def from_pil(cls, image: Any) -> "FrameBuffer":
        rgba = image.convert("RGBA")
        width, height = rgba.size
        return cls(width, height,
                   [(r / 255.0, g / 255.0, b / 255.0, a / 255.0)
                    for r, g, b, a in rgba.getdata()])

    def to_pil(self) -> Any:
        from PIL import Image
        image = Image.new("RGBA", (self.width, self.height))
        image.putdata([tuple(int(round(_clamp01(c) * 255)) for c in pixel)
                       for pixel in self.pixels])
        return image

    @classmethod
    def load(cls, path: Union[str, Path]) -> "FrameBuffer":
        from PIL import Image
        try:
            with Image.open(path) as image:
                return cls.from_pil(image)
        except Exception as exc:
            raise ValidationError(f"cannot read image {path}: {exc}") \
                from exc

    def save(self, path: Union[str, Path]) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        self.to_pil().save(out)
        return out


# ------------------------------------------------------------------- masks
def _box_blur_values(values: list[float], width: int, height: int,
                     radius: int) -> list[float]:
    if radius <= 0:
        return list(values)
    # Horizontal pass with prefix sums, edge-clamped.
    tmp = [0.0] * (width * height)
    for y in range(height):
        row = values[y * width:(y + 1) * width]
        prefix = [0.0]
        for value in row:
            prefix.append(prefix[-1] + value)
        for x in range(width):
            lo, hi = max(0, x - radius), min(width - 1, x + radius)
            # Clamped edges replicate the edge pixel.
            total = (prefix[hi + 1] - prefix[lo]
                     + row[0] * max(0, radius - x)
                     + row[-1] * max(0, x + radius - (width - 1)))
            tmp[y * width + x] = total / (2 * radius + 1)
    out = [0.0] * (width * height)
    for x in range(width):
        column = [tmp[y * width + x] for y in range(height)]
        prefix = [0.0]
        for value in column:
            prefix.append(prefix[-1] + value)
        for y in range(height):
            lo, hi = max(0, y - radius), min(height - 1, y + radius)
            total = (prefix[hi + 1] - prefix[lo]
                     + column[0] * max(0, radius - y)
                     + column[-1] * max(0, y + radius - (height - 1)))
            out[y * width + x] = total / (2 * radius + 1)
    return out


@dataclass
class Mask:
    """A grayscale mask buffer (values 0..1) with invert/opacity."""

    width: int
    height: int
    values: list[float]
    invert: bool = False
    opacity: float = 1.0

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"mask {name} must be a positive int")
        if len(self.values) != self.width * self.height:
            raise ValidationError("mask values do not match its size")
        self.values = [unit_interval(v, "mask value") for v in self.values]
        self.opacity = unit_interval(self.opacity, "mask opacity")

    def value_at(self, x: int, y: int) -> float:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return 0.0
        value = self.values[y * self.width + x]
        if self.invert:
            value = 1.0 - value
        return value * self.opacity

    def feathered(self, radius: int) -> "Mask":
        if isinstance(radius, bool) or not isinstance(radius, int) \
                or radius < 0:
            raise ValidationError("feather radius must be an int >= 0")
        return Mask(self.width, self.height,
                    _box_blur_values(self.values, self.width,
                                     self.height, radius),
                    invert=self.invert, opacity=self.opacity)

    def apply(self, frame: FrameBuffer) -> FrameBuffer:
        """Multiply a same-size frame's alpha by this mask."""
        if (frame.width, frame.height) != (self.width, self.height):
            raise ValidationError(
                f"mask {self.width}x{self.height} does not match frame "
                f"{frame.width}x{frame.height}")
        return FrameBuffer(frame.width, frame.height, [
            (r, g, b, a * self.value_at(x, y))
            for y in range(frame.height) for x in range(frame.width)
            for r, g, b, a in (frame.pixels[y * frame.width + x],)])


@dataclass
class MaskSpec:
    """Serializable mask recipe; ``build`` rasterizes it at a size
    (alpha/luminance masks read the layer frame)."""

    kind: str = "rect"
    x: float = 0.0
    y: float = 0.0
    width: float = 1.0        # fraction of frame width (rect/ellipse)
    height: float = 1.0       # fraction of frame height
    points: tuple[tuple[float, float], ...] = ()  # polygon, fractions
    feather: int = 0
    invert: bool = False
    opacity: float = 1.0
    threshold: float = 0.0    # luminance mask floor

    def __post_init__(self) -> None:
        self.kind = choice(self.kind, "mask kind", MASK_KINDS)
        for name in ("x", "y"):
            setattr(self, name, finite(getattr(self, name), f"mask {name}"))
        self.width = positive(self.width, "mask width")
        self.height = positive(self.height, "mask height")
        points = []
        for point in self.points:
            pair = tuple(point)
            if len(pair) != 2:
                raise ValidationError("mask points must be (x, y) pairs")
            points.append((finite(pair[0], "mask point x"),
                           finite(pair[1], "mask point y")))
        self.points = tuple(points)
        if self.kind == "polygon" and len(self.points) < 3:
            raise ValidationError("polygon mask needs >= 3 points")
        if isinstance(self.feather, bool) \
                or not isinstance(self.feather, int) or self.feather < 0:
            raise ValidationError("mask feather must be an int >= 0")
        self.opacity = unit_interval(self.opacity, "mask opacity")
        self.threshold = unit_interval(self.threshold, "mask threshold")

    def build(self, width: int, height: int,
              frame: Optional[FrameBuffer] = None) -> Mask:
        values = [0.0] * (width * height)
        if self.kind == "solid":
            values = [1.0] * (width * height)
        elif self.kind in ("alpha", "luminance"):
            if frame is None or (frame.width, frame.height) != (width, height):
                raise ValidationError(
                    f"{self.kind} mask needs the layer frame at "
                    f"{width}x{height}")
            for i, (r, g, b, a) in enumerate(frame.pixels):
                if self.kind == "alpha":
                    values[i] = a
                else:
                    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
                    span = max(1e-9, 1.0 - self.threshold)
                    values[i] = _clamp01((lum - self.threshold) / span)
        elif self.kind == "rect":
            x0, x1 = self.x * width, (self.x + self.width) * width
            y0, y1 = self.y * height, (self.y + self.height) * height
            for yy in range(height):
                for xx in range(width):
                    if x0 <= xx + 0.5 < x1 and y0 <= yy + 0.5 < y1:
                        values[yy * width + xx] = 1.0
        elif self.kind == "ellipse":
            cx, cy = (self.x + self.width / 2) * width, \
                (self.y + self.height / 2) * height
            rx, ry = max(0.5, self.width * width / 2), \
                max(0.5, self.height * height / 2)
            for yy in range(height):
                for xx in range(width):
                    if ((xx + 0.5 - cx) / rx) ** 2 \
                            + ((yy + 0.5 - cy) / ry) ** 2 <= 1.0:
                        values[yy * width + xx] = 1.0
        else:  # polygon, even-odd ray cast on pixel centres
            pts = [(px * width, py * height) for px, py in self.points]
            for yy in range(height):
                for xx in range(width):
                    px, py = xx + 0.5, yy + 0.5
                    inside = False
                    j = len(pts) - 1
                    for i in range(len(pts)):
                        xi, yi = pts[i]
                        xj, yj = pts[j]
                        if (yi > py) != (yj > py) and px < \
                                (xj - xi) * (py - yi) / (yj - yi) + xi:
                            inside = not inside
                        j = i
                    if inside:
                        values[yy * width + xx] = 1.0
        mask = Mask(width, height, values, invert=self.invert,
                    opacity=self.opacity)
        return mask.feathered(self.feather) if self.feather else mask

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "x": self.x, "y": self.y,
                "width": self.width, "height": self.height,
                "points": [list(p) for p in self.points],
                "feather": self.feather, "invert": bool(self.invert),
                "opacity": self.opacity, "threshold": self.threshold}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MaskSpec":
        if not isinstance(data, dict):
            raise ValidationError("mask spec must be an object")
        return cls(kind=data.get("kind", "rect"), x=data.get("x", 0.0),
                   y=data.get("y", 0.0), width=data.get("width", 1.0),
                   height=data.get("height", 1.0),
                   points=tuple(tuple(p) for p in data.get("points", ())),
                   feather=data.get("feather", 0),
                   invert=bool(data.get("invert", False)),
                   opacity=data.get("opacity", 1.0),
                   threshold=data.get("threshold", 0.0))


# ------------------------------------------------------- colour and grade
@dataclass
class ColorCorrection:
    """Per-pixel colour correction.  Order: exposure, temperature/
    tint, lift/gain, contrast, brightness, saturation, gamma."""

    exposure_ev: float = 0.0
    brightness: float = 0.0
    contrast: float = 1.0
    saturation: float = 1.0
    gamma: float = 1.0
    temperature: float = 0.0   # -1 cool .. 1 warm
    tint: float = 0.0          # -1 green .. 1 magenta
    lift: tuple[float, float, float] = (0.0, 0.0, 0.0)
    gain: tuple[float, float, float] = (1.0, 1.0, 1.0)

    def __post_init__(self) -> None:
        self.exposure_ev = finite(self.exposure_ev, "exposure_ev")
        if not -8.0 <= self.exposure_ev <= 8.0:
            raise ValidationError("exposure_ev must be in -8..8")
        self.brightness = finite(self.brightness, "brightness")
        if not -1.0 <= self.brightness <= 1.0:
            raise ValidationError("brightness must be in -1..1")
        for name in ("contrast", "saturation"):
            value = finite(getattr(self, name), name)
            if not 0.0 <= value <= 4.0:
                raise ValidationError(f"{name} must be in 0..4")
            setattr(self, name, value)
        self.gamma = finite(self.gamma, "gamma")
        if not 0.1 <= self.gamma <= 4.0:
            raise ValidationError("gamma must be in 0.1..4")
        for name in ("temperature", "tint"):
            value = finite(getattr(self, name), name)
            if not -1.0 <= value <= 1.0:
                raise ValidationError(f"{name} must be in -1..1")
            setattr(self, name, value)
        for name in ("lift", "gain"):
            values = tuple(getattr(self, name))
            if len(values) != 3:
                raise ValidationError(f"{name} must be an RGB triple")
            setattr(self, name,
                    tuple(finite(v, f"{name} channel") for v in values))

    def apply_pixel(self, pixel: tuple) -> tuple:
        r, g, b, a = pixel
        exposure = 2.0 ** self.exposure_ev
        r *= exposure * (1.0 + 0.2 * self.temperature) \
            * (1.0 + 0.1 * self.tint)
        g *= exposure * (1.0 - 0.15 * self.tint)
        b *= exposure * (1.0 - 0.2 * self.temperature) \
            * (1.0 + 0.1 * self.tint)
        r = r * self.gain[0] + self.lift[0]
        g = g * self.gain[1] + self.lift[1]
        b = b * self.gain[2] + self.lift[2]
        r = (r - 0.5) * self.contrast + 0.5 + self.brightness
        g = (g - 0.5) * self.contrast + 0.5 + self.brightness
        b = (b - 0.5) * self.contrast + 0.5 + self.brightness
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        r = lum + (r - lum) * self.saturation
        g = lum + (g - lum) * self.saturation
        b = lum + (b - lum) * self.saturation
        if self.gamma != 1.0:
            power = 1.0 / self.gamma
            r = math.copysign(abs(r) ** power, r)
            g = math.copysign(abs(g) ** power, g)
            b = math.copysign(abs(b) ** power, b)
        return (r, g, b, a)

    def apply(self, frame: FrameBuffer) -> FrameBuffer:
        return frame.map_pixels(self.apply_pixel)

    def to_dict(self) -> dict[str, Any]:
        return {"exposure_ev": self.exposure_ev,
                "brightness": self.brightness, "contrast": self.contrast,
                "saturation": self.saturation, "gamma": self.gamma,
                "temperature": self.temperature, "tint": self.tint,
                "lift": list(self.lift), "gain": list(self.gain)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ColorCorrection":
        if not isinstance(data, dict):
            raise ValidationError("colour correction must be an object")
        return cls(
            exposure_ev=data.get("exposure_ev", 0.0),
            brightness=data.get("brightness", 0.0),
            contrast=data.get("contrast", 1.0),
            saturation=data.get("saturation", 1.0),
            gamma=data.get("gamma", 1.0),
            temperature=data.get("temperature", 0.0),
            tint=data.get("tint", 0.0),
            lift=tuple(data.get("lift", (0.0, 0.0, 0.0))),
            gain=tuple(data.get("gain", (1.0, 1.0, 1.0))))


def blur_frame(frame: FrameBuffer, radius: int) -> FrameBuffer:
    """Separable box blur (edge-clamped), alpha included."""
    if isinstance(radius, bool) or not isinstance(radius, int) \
            or radius < 0:
        raise ValidationError("blur radius must be an int >= 0")
    if radius == 0:
        return frame.copy()
    channels = [_box_blur_values([p[c] for p in frame.pixels],
                                 frame.width, frame.height, radius)
                for c in range(4)]
    return FrameBuffer(frame.width, frame.height, [
        (channels[0][i], channels[1][i], channels[2][i],
         _clamp01(channels[3][i]))
        for i in range(frame.width * frame.height)])


def bloom_frame(frame: FrameBuffer, threshold: float = 0.8,
                intensity: float = 0.5, radius: int = 4) -> FrameBuffer:
    """Threshold bright pass (soft knee), blur, additive composite.
    Alpha is unchanged."""
    threshold = unit_interval(threshold, "bloom threshold")
    intensity = non_negative(intensity, "bloom intensity")
    if intensity == 0:
        return frame.copy()
    span = max(1e-9, 1.0 - threshold)
    bright = []
    for r, g, b, _a in frame.pixels:
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        weight = _clamp01((lum - threshold) / span)
        bright.append((r * weight, g * weight, b * weight, 1.0))
    glow = blur_frame(FrameBuffer(frame.width, frame.height, bright),
                      radius)
    return FrameBuffer(frame.width, frame.height, [
        (r + glow.pixels[i][0] * intensity,
         g + glow.pixels[i][1] * intensity,
         b + glow.pixels[i][2] * intensity, a)
        for i, (r, g, b, a) in enumerate(frame.pixels)])


def vignette_frame(frame: FrameBuffer, strength: float = 0.35,
                   inner: float = 0.55, outer: float = 1.15,
                   center: tuple[float, float] = (0.5, 0.5)) -> FrameBuffer:
    """Darken toward the corners.  ``inner``/``outer`` are radii in
    units of half the frame diagonal's shorter reference: distance
    is normalized so the frame edge midpoint is ~1."""
    strength = unit_interval(strength, "vignette strength")
    inner = non_negative(inner, "vignette inner")
    outer = positive(outer, "vignette outer")
    if outer <= inner:
        raise ValidationError("vignette outer must exceed inner")
    cx, cy = finite(center[0], "vignette center x"), \
        finite(center[1], "vignette center y")
    pixels = []
    for y in range(frame.height):
        for x in range(frame.width):
            dx = (x + 0.5) / frame.width - cx
            dy = (y + 0.5) / frame.height - cy
            distance = math.sqrt(dx * dx + dy * dy) * 2.0
            t = _clamp01((distance - inner) / (outer - inner))
            smooth = t * t * (3.0 - 2.0 * t)
            factor = 1.0 - strength * smooth
            r, g, b, a = frame.pixels[y * frame.width + x]
            pixels.append((r * factor, g * factor, b * factor, a))
    return FrameBuffer(frame.width, frame.height, pixels)


@dataclass
class Grade:
    """A look: correction, optional blur, bloom, vignette -- applied
    in that order."""

    name: str = "grade"
    correction: ColorCorrection = field(default_factory=ColorCorrection)
    blur_radius: int = 0
    bloom_threshold: float = 0.8
    bloom_intensity: float = 0.0
    bloom_radius: int = 4
    vignette_strength: float = 0.0
    vignette_inner: float = 0.55
    vignette_outer: float = 1.15

    def __post_init__(self) -> None:
        self.name = require_name(self.name, "grade name")
        for name in ("blur_radius", "bloom_radius"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value < 0:
                raise ValidationError(f"{name} must be an int >= 0")
        self.bloom_threshold = unit_interval(self.bloom_threshold,
                                             "bloom threshold")
        self.bloom_intensity = non_negative(self.bloom_intensity,
                                            "bloom intensity")
        self.vignette_strength = unit_interval(self.vignette_strength,
                                               "vignette strength")
        self.vignette_inner = non_negative(self.vignette_inner,
                                           "vignette inner")
        self.vignette_outer = positive(self.vignette_outer,
                                       "vignette outer")
        if self.vignette_outer <= self.vignette_inner:
            raise ValidationError("vignette outer must exceed inner")

    def apply(self, frame: FrameBuffer) -> FrameBuffer:
        out = self.correction.apply(frame)
        if self.blur_radius:
            out = blur_frame(out, self.blur_radius)
        if self.bloom_intensity:
            out = bloom_frame(out, self.bloom_threshold,
                              self.bloom_intensity, self.bloom_radius)
        if self.vignette_strength:
            out = vignette_frame(out, self.vignette_strength,
                                 self.vignette_inner, self.vignette_outer)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "correction": self.correction.to_dict(),
                "blur_radius": self.blur_radius,
                "bloom_threshold": self.bloom_threshold,
                "bloom_intensity": self.bloom_intensity,
                "bloom_radius": self.bloom_radius,
                "vignette_strength": self.vignette_strength,
                "vignette_inner": self.vignette_inner,
                "vignette_outer": self.vignette_outer}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Grade":
        if not isinstance(data, dict):
            raise ValidationError("grade must be an object")
        return cls(name=data.get("name", "grade"),
                   correction=ColorCorrection.from_dict(
                       data.get("correction", {})),
                   blur_radius=data.get("blur_radius", 0),
                   bloom_threshold=data.get("bloom_threshold", 0.8),
                   bloom_intensity=data.get("bloom_intensity", 0.0),
                   bloom_radius=data.get("bloom_radius", 4),
                   vignette_strength=data.get("vignette_strength", 0.0),
                   vignette_inner=data.get("vignette_inner", 0.55),
                   vignette_outer=data.get("vignette_outer", 1.15))


# ------------------------------------------------------------------ layers
def _blend_channel(dst: float, src: float, mode: str) -> float:
    dst, src = _clamp01(dst), _clamp01(src)
    if mode == "normal":
        return src
    if mode == "multiply":
        return dst * src
    if mode == "screen":
        return 1.0 - (1.0 - dst) * (1.0 - src)
    if mode == "overlay":
        return (2.0 * dst * src if dst <= 0.5
                else 1.0 - 2.0 * (1.0 - dst) * (1.0 - src))
    if mode == "soft_light":
        return ((1.0 - 2.0 * src) * dst * dst + 2.0 * src * dst)
    if mode == "hard_light":
        return (2.0 * dst * src if src <= 0.5
                else 1.0 - 2.0 * (1.0 - dst) * (1.0 - src))
    if mode == "add":
        return min(1.0, dst + src)
    if mode == "subtract":
        return max(0.0, dst - src)
    if mode == "difference":
        return abs(dst - src)
    if mode == "darken":
        return min(dst, src)
    if mode == "lighten":
        return max(dst, src)
    if mode == "color_dodge":
        return 1.0 if src >= 1.0 else min(1.0, dst / (1.0 - src))
    if mode == "color_burn":
        return 0.0 if src <= 0.0 else max(0.0, 1.0 - (1.0 - dst) / src)
    raise ValidationError(f"unknown blend mode {mode!r}")


def blend_pixel(dst: tuple, src: tuple, mode: str = "normal",
                opacity: float = 1.0) -> tuple:
    """Blend one src pixel over dst.  The blend formula runs on
    clamped RGB, then alpha-composites with the effective alpha
    (src alpha x opacity, mask already folded into src alpha)."""
    mode = choice(mode, "blend mode", BLEND_MODES)
    opacity = unit_interval(opacity, "layer opacity")
    alpha = _clamp01(src[3]) * opacity
    if alpha <= 0.0:
        return dst
    out_alpha = alpha + dst[3] * (1.0 - alpha)
    if out_alpha <= 0.0:
        return (0.0, 0.0, 0.0, 0.0)
    rgb = []
    for channel in range(3):
        blended = _blend_channel(dst[channel], src[channel], mode)
        rgb.append((blended * alpha
                    + dst[channel] * dst[3] * (1.0 - alpha)) / out_alpha)
    return (rgb[0], rgb[1], rgb[2], out_alpha)


@dataclass
class CompLayer:
    """One compositing layer: pixels (or a solid colour), blend
    mode, opacity, offset, mask and correction.

    ``source`` names where the pixels came from (asset id or path)
    for serialization; pixel data itself is never embedded in the
    dict form -- a resolver reloads it (see CompStack.from_dict).
    Solid-colour layers serialize fully.  A layer with only a
    ``source`` is a declared pass (a recipe): it can be authored,
    serialized and reordered, but rendering it before its pixels
    are resolved is an error, never a silent blank."""

    id: str
    image: Optional[FrameBuffer] = None
    color: Optional[tuple[float, float, float, float]] = None
    source: str = ""
    blend_mode: str = "normal"
    opacity: float = 1.0
    visible: bool = True
    offset: tuple[int, int] = (0, 0)
    mask: Optional[Mask] = None
    mask_spec: Optional[MaskSpec] = None
    correction: Optional[ColorCorrection] = None

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "layer id")
        if self.image is None and self.color is None \
                and not str(self.source).strip():
            raise ValidationError(
                f"layer {self.id!r} needs an image, a solid colour "
                "or a source pass")
        if self.color is not None:
            self.color = _rgba(self.color, "layer colour")
        if self.image is not None and not str(self.source).strip():
            # Pixels are not embedded in the dict form; the layer
            # id becomes the pass name a resolver reloads by.
            self.source = self.id
        self.blend_mode = choice(self.blend_mode, "blend mode", BLEND_MODES)
        self.opacity = unit_interval(self.opacity, "layer opacity")
        offset = tuple(self.offset)
        if len(offset) != 2 or any(
                isinstance(v, bool) or not isinstance(v, int)
                for v in offset):
            raise ValidationError("layer offset must be an (x, y) int pair")
        self.offset = (offset[0], offset[1])

    def frame_for(self, width: int, height: int) -> FrameBuffer:
        if self.image is not None:
            frame = self.image
        elif self.color is not None:
            frame = FrameBuffer.solid(width, height, self.color)
        else:
            raise ValidationError(
                f"comp layer {self.id!r} is a declared pass "
                f"({self.source!r}) with no pixels resolved; load "
                "its frame before rendering")
        if self.correction is not None:
            frame = self.correction.apply(frame)
        mask = self.mask
        if mask is None and self.mask_spec is not None:
            mask = self.mask_spec.build(frame.width, frame.height, frame)
        if mask is not None:
            frame = mask.apply(frame)
        return frame

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "source": self.source,
                "color": list(self.color) if self.color else None,
                "blend_mode": self.blend_mode, "opacity": self.opacity,
                "visible": bool(self.visible),
                "offset": list(self.offset),
                "mask_spec": self.mask_spec.to_dict()
                if self.mask_spec else None,
                "correction": self.correction.to_dict()
                if self.correction else None}

    @classmethod
    def from_dict(cls, data: dict[str, Any],
                  image: Optional[FrameBuffer] = None) -> "CompLayer":
        if not isinstance(data, dict) or "id" not in data:
            raise ValidationError("comp layer must be an object with an id")
        return cls(
            id=data["id"], image=image,
            color=tuple(data["color"]) if data.get("color") else None,
            source=data.get("source", ""),
            blend_mode=data.get("blend_mode", "normal"),
            opacity=data.get("opacity", 1.0),
            visible=bool(data.get("visible", True)),
            offset=tuple(data.get("offset", (0, 0))),
            mask_spec=(MaskSpec.from_dict(data["mask_spec"])
                       if data.get("mask_spec") else None),
            correction=(ColorCorrection.from_dict(data["correction"])
                        if data.get("correction") else None))


@dataclass
class CompStack:
    """An ordered layer stack over a background, with a final
    grade.  Layers render bottom-first in list order."""

    width: int
    height: int
    background: Optional[tuple[float, float, float, float]] = \
        (0.0, 0.0, 0.0, 1.0)
    layers: list[CompLayer] = field(default_factory=list)
    grade: Optional[Grade] = None

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"comp {name} must be a positive int")
        if self.background is not None:
            self.background = _rgba(self.background, "comp background")
        ids = [layer.id for layer in self.layers]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate comp layer ids")

    def layer(self, layer_id: str) -> CompLayer:
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        raise ValidationError(f"unknown comp layer {layer_id!r}")

    def add_layer(self, layer: CompLayer,
                  index: Optional[int] = None) -> CompLayer:
        if any(existing.id == layer.id for existing in self.layers):
            raise ValidationError(f"comp layer {layer.id!r} already exists")
        if index is None:
            self.layers.append(layer)
        else:
            self.layers.insert(index, layer)
        return layer

    def remove_layer(self, layer_id: str) -> CompLayer:
        layer = self.layer(layer_id)
        self.layers.remove(layer)
        return layer

    def move_layer(self, layer_id: str, index: int) -> CompLayer:
        layer = self.remove_layer(layer_id)
        index = max(0, min(index, len(self.layers)))
        self.layers.insert(index, layer)
        return layer

    def render(self) -> FrameBuffer:
        background = self.background or (0.0, 0.0, 0.0, 0.0)
        out = FrameBuffer.solid(self.width, self.height, background)
        for layer in self.layers:
            if not layer.visible or layer.opacity <= 0.0:
                continue
            frame = layer.frame_for(self.width, self.height)
            ox, oy = layer.offset
            for y in range(frame.height):
                target_y = y + oy
                if not 0 <= target_y < self.height:
                    continue
                for x in range(frame.width):
                    target_x = x + ox
                    if not 0 <= target_x < self.width:
                        continue
                    index = target_y * self.width + target_x
                    out.pixels[index] = blend_pixel(
                        out.pixels[index],
                        frame.pixels[y * frame.width + x],
                        layer.blend_mode, layer.opacity)
        if self.grade is not None:
            out = self.grade.apply(out)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height,
                "background": list(self.background)
                if self.background else None,
                "layers": [layer.to_dict() for layer in self.layers],
                "grade": self.grade.to_dict() if self.grade else None}

    @classmethod
    def from_dict(cls, data: dict[str, Any],
                  resolver: Optional[Callable[[str, dict],
                                              FrameBuffer]] = None) \
            -> "CompStack":
        """Rebuild a stack.  ``resolver(source, layer_dict) ->
        FrameBuffer`` loads pixels for source layers; without one
        they stay declared passes and rendering them errors loudly
        (see CompLayer), never a silent blank layer."""
        if not isinstance(data, dict):
            raise ValidationError("comp stack must be an object")
        layers = []
        for entry in data.get("layers", []):
            image = None
            if resolver is not None and not entry.get("color"):
                image = resolver(entry.get("source", ""), entry)
            layers.append(CompLayer.from_dict(entry, image=image))
        return cls(width=data.get("width", 1920),
                   height=data.get("height", 1080),
                   background=(tuple(data["background"])
                               if data.get("background") else None),
                   layers=layers,
                   grade=(Grade.from_dict(data["grade"])
                          if data.get("grade") else None))


# --------------------------------------------------------- render profiles
@dataclass(frozen=True)
class RenderProfile:
    """A named quality tier.  ``samples`` is the tier's target
    sample count; preview/draft also drop motion blur so scrubbing
    stays responsive.  Resolution scales (even dimensions)."""

    name: str
    scale: float
    samples: int
    denoise: bool
    motion_blur: bool
    crf: int
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "scale": self.scale,
                "samples": self.samples, "denoise": self.denoise,
                "motion_blur": self.motion_blur, "crf": self.crf,
                "description": self.description}


RENDER_PROFILES: dict[str, RenderProfile] = {
    "preview": RenderProfile(
        "preview", 0.25, 4, False, False, 28,
        "quarter resolution, minimal samples: layout/timing checks"),
    "draft": RenderProfile(
        "draft", 0.5, 16, False, False, 23,
        "half resolution: animation review"),
    "standard": RenderProfile(
        "standard", 1.0, 64, True, True, 18,
        "full resolution with denoise: client review"),
    "final": RenderProfile(
        "final", 1.0, 256, True, True, 14,
        "full resolution, high samples: delivery master"),
}


def get_render_profile(name: str) -> RenderProfile:
    try:
        return RENDER_PROFILES[name]
    except KeyError:
        raise ValidationError(
            f"unknown render profile {name!r}; known: "
            f"{sorted(RENDER_PROFILES)}") from None


def _even(value: float) -> int:
    return max(2, int(round(value / 2.0)) * 2)


def apply_render_profile(spec: Union[RenderSpec, Mapping[str, Any]],
                         profile: Union[str, RenderProfile]) -> RenderSpec:
    """A new RenderSpec at the profile's tier (the authored spec is
    not mutated).  Engine, fps, frame range, format and device are
    preserved; width/height scale to even dimensions, samples and
    denoise take the profile's values, and motion blur is dropped
    for preview/draft only."""
    tier = profile if isinstance(profile, RenderProfile) \
        else get_render_profile(profile)
    base = spec if isinstance(spec, RenderSpec) \
        else RenderSpec.from_dict(dict(spec))
    data = base.to_dict()
    data.update(
        width=_even(base.width * tier.scale),
        height=_even(base.height * tier.scale),
        samples=tier.samples, denoise=tier.denoise,
        motion_blur=base.motion_blur if tier.motion_blur else 0.0)
    return RenderSpec.from_dict(data)


# --------------------------------------------------------------- hardware
@dataclass
class HardwareReport:
    """What was actually probed on this machine.  ``gpu_status``
    is "detected", "not_detected" or "unknown"; detection never
    claims a renderer can use the device."""

    system: str
    machine: str
    python_version: str
    cpu_logical: Optional[int]
    memory_total_bytes: Optional[int]
    memory_available_bytes: Optional[int]
    gpu_status: str
    gpu_devices: list[str]
    detection_methods: list[str]
    tools: dict[str, Optional[str]]
    recommended_device: str
    recommended_profile: str
    limitations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {"system": self.system, "machine": self.machine,
                "python_version": self.python_version,
                "cpu_logical": self.cpu_logical,
                "memory_total_bytes": self.memory_total_bytes,
                "memory_available_bytes": self.memory_available_bytes,
                "gpu_status": self.gpu_status,
                "gpu_devices": list(self.gpu_devices),
                "detection_methods": list(self.detection_methods),
                "tools": dict(self.tools),
                "recommended_device": self.recommended_device,
                "recommended_profile": self.recommended_profile,
                "limitations": list(self.limitations)}


def _parse_meminfo(text: str) -> tuple[Optional[int], Optional[int]]:
    total = available = None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "MemTotal:":
            total = int(parts[1]) * 1024
        elif len(parts) >= 2 and parts[0] == "MemAvailable:":
            available = int(parts[1]) * 1024
    return total, available


def detect_hardware(
        which: Callable[[str], Optional[str]] = shutil.which,
        runner: Optional[Callable[[list[str]], Any]] = None,
        meminfo_text: Optional[str] = None,
        dri_entries: Optional[Sequence[str]] = None) -> HardwareReport:
    """Probe CPU/memory/GPU/tools without guessing.

    GPU evidence, in order: ``nvidia-smi`` answering a device
    query, then Linux DRI render nodes.  No evidence means
    "not_detected" (not "no GPU exists" -- integrated GPUs and
    other vendors may simply not answer these probes), and a
    probe that errors means "unknown".  The injectable probes
    exist so tests can state exactly what the machine answered."""
    methods: list[str] = []
    limitations = [
        "GPU detection proves a device answered a probe, not that "
        "Blender or any renderer can use it; verify in the backend",
        "recommended_profile is a conservative starting tier from "
        "CPU/memory only, not a benchmark",
    ]
    cpu_logical = os.cpu_count()
    methods.append("os.cpu_count")
    memory_total = memory_available = None
    if meminfo_text is None and platform.system() == "Linux":
        try:
            meminfo_text = Path("/proc/meminfo").read_text("utf-8")
        except OSError:
            meminfo_text = None
    if meminfo_text:
        memory_total, memory_available = _parse_meminfo(meminfo_text)
        methods.append("/proc/meminfo")
    else:
        limitations.append(
            "system memory not probed on this platform; reported "
            "as unknown, not estimated")

    gpu_devices: list[str] = []
    gpu_status = "not_detected"
    nvidia_smi = which("nvidia-smi")
    if nvidia_smi:
        methods.append("nvidia-smi query")
        argv = [nvidia_smi, "--query-gpu=name,memory.total",
                "--format=csv,noheader"]
        try:
            if runner is not None:
                result = runner(argv)
                returncode = getattr(result, "returncode", 0)
                stdout = getattr(result, "stdout", "") or ""
            else:
                completed = subprocess.run(argv, capture_output=True,
                                           text=True, timeout=5)
                returncode, stdout = completed.returncode, completed.stdout
        except Exception as exc:  # probe failure is data, not a crash
            gpu_status = "unknown"
            limitations.append(f"nvidia-smi probe failed: {exc}")
        else:
            if returncode == 0 and stdout.strip():
                gpu_devices = [line.strip() for line in
                               stdout.splitlines() if line.strip()]
                gpu_status = "detected"
            elif returncode != 0:
                gpu_status = "unknown"
                limitations.append(
                    f"nvidia-smi exited {returncode}; GPU state unknown")
    if gpu_status == "not_detected":
        entries = dri_entries
        if entries is None and platform.system() == "Linux":
            dri = Path("/dev/dri")
            entries = sorted(p.name for p in dri.iterdir()) \
                if dri.is_dir() else []
        if entries:
            methods.append("/dev/dri render nodes")
            render_nodes = [e for e in entries if e.startswith("renderD")]
            if render_nodes:
                gpu_devices = [f"DRI render node {name}"
                               for name in render_nodes]
                gpu_status = "detected"
                limitations.append(
                    "DRI render node presence does not identify the "
                    "GPU model or its compute capability")
    tools = {name: which(name)
             for name in ("ffmpeg", "ffprobe", "blender")}
    methods.append("PATH lookup for ffmpeg/ffprobe/blender")
    recommended_device = "gpu" if gpu_status == "detected" else "cpu"
    gib = 1024 ** 3
    if (cpu_logical or 0) >= 8 and (memory_available or 0) >= 8 * gib:
        recommended_profile = "standard"
    elif (cpu_logical or 0) >= 4:
        recommended_profile = "draft"
    else:
        recommended_profile = "preview"
    return HardwareReport(
        system=platform.system(), machine=platform.machine(),
        python_version=platform.python_version(),
        cpu_logical=cpu_logical, memory_total_bytes=memory_total,
        memory_available_bytes=memory_available, gpu_status=gpu_status,
        gpu_devices=gpu_devices, detection_methods=methods, tools=tools,
        recommended_device=recommended_device,
        recommended_profile=recommended_profile, limitations=limitations)


# --------------------------------------------------------- frame validation
@dataclass
class FrameValidationReport:
    expected_frames: list[int]
    present_frames: list[int]
    missing_frames: list[int]
    black_frames: list[int]
    duplicate_groups: list[list[int]]
    pixel_duplicate_groups: list[list[int]]
    unreadable: list[dict[str, Any]]
    wrong_size: list[dict[str, Any]]
    empty_files: list[int]
    sizes: dict[str, list[int]]

    @property
    def ok(self) -> bool:
        return not (self.missing_frames or self.black_frames
                    or self.duplicate_groups or self.unreadable
                    or self.wrong_size or self.empty_files)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "expected_frames": self.expected_frames,
                "present_frames": self.present_frames,
                "missing_frames": self.missing_frames,
                "black_frames": self.black_frames,
                "duplicate_groups": self.duplicate_groups,
                "pixel_duplicate_groups": self.pixel_duplicate_groups,
                "unreadable": self.unreadable,
                "wrong_size": self.wrong_size,
                "empty_files": self.empty_files, "sizes": self.sizes}


def _duplicate_groups(hashes: Mapping[int, str]) -> list[list[int]]:
    by_hash: dict[str, list[int]] = {}
    for frame, digest in hashes.items():
        by_hash.setdefault(digest, []).append(frame)
    return sorted(sorted(frames) for frames in by_hash.values()
                  if len(frames) > 1)


def validate_frame_buffers(
        frames: Union[Mapping[int, FrameBuffer], Sequence[FrameBuffer]],
        expected_frames: Optional[Sequence[int]] = None,
        expected_size: Optional[tuple[int, int]] = None,
        black_threshold: float = 0.01) -> FrameValidationReport:
    """Validate in-memory frames (mapping frame number -> buffer,
    or a sequence numbered from 1)."""
    if isinstance(frames, Mapping):
        numbered = dict(frames)
    else:
        numbered = {i + 1: frame for i, frame in enumerate(frames)}
    expected = sorted(expected_frames) if expected_frames is not None \
        else sorted(numbered)
    black, wrong, sizes = [], [], {}
    pixel_hashes: dict[int, str] = {}
    for frame_number in sorted(numbered):
        frame = numbered[frame_number]
        sizes[str(frame_number)] = [frame.width, frame.height]
        if expected_size and (frame.width, frame.height) != expected_size:
            wrong.append({"frame": frame_number,
                          "size": [frame.width, frame.height],
                          "expected": list(expected_size)})
        if frame.is_black(black_threshold):
            black.append(frame_number)
        pixel_hashes[frame_number] = frame.pixel_hash()
    groups = _duplicate_groups(pixel_hashes)
    return FrameValidationReport(
        expected_frames=expected, present_frames=sorted(numbered),
        missing_frames=[f for f in expected if f not in numbered],
        black_frames=black, duplicate_groups=groups,
        pixel_duplicate_groups=groups, unreadable=[], wrong_size=wrong,
        empty_files=[], sizes=sizes)


def validate_frame_sequence(
        directory: Optional[Union[str, Path]] = None,
        pattern: str = "frame_%04d.png",
        expected_frames: Union[None, FrameRange, Sequence[int]] = None,
        paths: Optional[Mapping[int, Union[str, Path]]] = None,
        expected_size: Optional[tuple[int, int]] = None,
        black_threshold: float = 0.01) -> FrameValidationReport:
    """Validate rendered frame files on disk.

    Give either ``paths`` (frame number -> file) or a ``directory``
    + printf ``pattern`` + ``expected_frames``.  Missing files,
    empty files, unreadable images, black frames, wrong sizes and
    duplicates (byte-identical files, and separately
    pixel-identical frames) are all reported by frame number."""
    if isinstance(expected_frames, FrameRange):
        expected = list(expected_frames.frames)
    elif expected_frames is not None:
        expected = sorted(int(f) for f in expected_frames)
    elif paths is not None:
        expected = sorted(paths)
    else:
        raise ValidationError(
            "frame validation needs expected_frames or paths")
    if paths is None:
        if directory is None:
            raise ValidationError(
                "frame validation needs a directory or explicit paths")
        base = Path(directory)
        try:
            paths = {frame: base / (pattern % frame) for frame in expected}
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                f"bad frame pattern {pattern!r}: {exc}") from exc
    present, missing, black, empty = [], [], [], []
    unreadable, wrong, sizes = [], [], {}
    file_hashes: dict[int, str] = {}
    pixel_hashes: dict[int, str] = {}
    for frame_number in expected:
        path = Path(paths[frame_number]) if frame_number in paths else None
        if path is None or not path.is_file():
            missing.append(frame_number)
            continue
        present.append(frame_number)
        data = path.read_bytes()
        if not data:
            empty.append(frame_number)
            continue
        file_hashes[frame_number] = hashlib.sha256(data).hexdigest()
        try:
            frame = FrameBuffer.load(path)
        except ValidationError as exc:
            unreadable.append({"frame": frame_number, "path": str(path),
                               "error": str(exc)})
            continue
        sizes[str(frame_number)] = [frame.width, frame.height]
        if expected_size and (frame.width, frame.height) != expected_size:
            wrong.append({"frame": frame_number,
                          "size": [frame.width, frame.height],
                          "expected": list(expected_size)})
        if frame.is_black(black_threshold):
            black.append(frame_number)
        pixel_hashes[frame_number] = frame.pixel_hash()
    return FrameValidationReport(
        expected_frames=expected, present_frames=present,
        missing_frames=missing, black_frames=black,
        duplicate_groups=_duplicate_groups(file_hashes),
        pixel_duplicate_groups=_duplicate_groups(pixel_hashes),
        unreadable=unreadable, wrong_size=wrong, empty_files=empty,
        sizes=sizes)


# ------------------------------------------------------------- ffprobe check
@dataclass
class MediaExpectations:
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    duration: Optional[float] = None
    frame_count: Optional[int] = None
    video_codec: Optional[str] = None
    audio_codec: Optional[str] = None
    require_audio: bool = False
    fps_tolerance: float = 0.01
    duration_tolerance: float = 0.1


@dataclass
class MediaVerification:
    path: Optional[str]
    ok: bool
    checks: list[dict[str, Any]]
    probe: Optional[dict[str, Any]]
    errors: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "ok": self.ok, "checks": self.checks,
                "probe": self.probe, "errors": self.errors}


def _check(checks: list[dict[str, Any]], name: str, expected: Any,
           actual: Any, ok: bool) -> None:
    checks.append({"name": name, "expected": expected,
                   "actual": actual, "ok": bool(ok)})


def verify_probe_data(data: Union[str, Mapping[str, Any]],
                      expectations: Optional[MediaExpectations] = None,
                      path: Optional[str] = None) -> MediaVerification:
    """Check parsed ffprobe JSON against expectations.  Pure: no
    subprocess, so recorded probe output can be re-verified."""
    expectations = expectations or MediaExpectations()
    try:
        probe = parse_ffprobe(data if isinstance(data, str) else dict(data))
    except RenderError as exc:
        return MediaVerification(path=path, ok=False, checks=[],
                                 probe=None, errors=[str(exc)])
    checks: list[dict[str, Any]] = []
    if expectations.width is not None:
        _check(checks, "width", expectations.width, probe.width,
               probe.width == expectations.width)
    if expectations.height is not None:
        _check(checks, "height", expectations.height, probe.height,
               probe.height == expectations.height)
    if expectations.fps is not None:
        _check(checks, "fps", expectations.fps, probe.fps,
               probe.fps is not None
               and abs(probe.fps - expectations.fps)
               <= expectations.fps_tolerance)
    if expectations.duration is not None:
        _check(checks, "duration", expectations.duration, probe.duration,
               probe.duration is not None
               and abs(probe.duration - expectations.duration)
               <= expectations.duration_tolerance)
    if expectations.frame_count is not None:
        _check(checks, "frame_count", expectations.frame_count,
               probe.frame_count,
               probe.frame_count == expectations.frame_count)
    if expectations.video_codec is not None:
        _check(checks, "video_codec", expectations.video_codec,
               probe.video_codec,
               probe.video_codec == expectations.video_codec)
    if expectations.audio_codec is not None:
        _check(checks, "audio_codec", expectations.audio_codec,
               probe.audio_codec,
               probe.audio_codec == expectations.audio_codec)
    if expectations.require_audio:
        _check(checks, "audio_present", True, probe.audio_codec is not None,
               probe.audio_codec is not None)
    probe_dict = {"path": probe.path, "duration": probe.duration,
                  "width": probe.width, "height": probe.height,
                  "fps": probe.fps, "video_codec": probe.video_codec,
                  "audio_codec": probe.audio_codec,
                  "frame_count": probe.frame_count,
                  "streams": len(probe.streams)}
    return MediaVerification(
        path=path or probe.path,
        ok=all(check["ok"] for check in checks), checks=checks,
        probe=probe_dict, errors=[])


def verify_media(path: Union[str, Path],
                 expectations: Optional[MediaExpectations] = None,
                 ffprobe: str = "ffprobe",
                 runner: Optional[Callable[[list[str]], Any]] = None) \
        -> MediaVerification:
    """Run ffprobe on a delivered file and verify it.  A missing
    file, missing ffprobe or unparseable output is a failed
    verification with the reason named, never an exception the
    caller has to guess at."""
    target = Path(path)
    if not target.is_file():
        return MediaVerification(path=str(target), ok=False, checks=[],
                                 probe=None,
                                 errors=[f"file does not exist: {target}"])
    if target.stat().st_size == 0:
        return MediaVerification(path=str(target), ok=False, checks=[],
                                 probe=None, errors=["file is empty"])
    argv = ffprobe_command(str(target), ffprobe=ffprobe)
    try:
        if runner is not None:
            result = runner(argv)
            returncode = getattr(result, "returncode", 0)
            stdout = getattr(result, "stdout", "") or ""
            stderr = getattr(result, "stderr", "") or ""
        else:
            completed = subprocess.run(argv, capture_output=True,
                                       text=True, timeout=30)
            returncode = completed.returncode
            stdout, stderr = completed.stdout, completed.stderr
    except FileNotFoundError:
        return MediaVerification(
            path=str(target), ok=False, checks=[], probe=None,
            errors=[f"ffprobe executable not found: {ffprobe!r}"])
    except Exception as exc:
        return MediaVerification(path=str(target), ok=False, checks=[],
                                 probe=None,
                                 errors=[f"ffprobe failed to run: {exc}"])
    if returncode != 0:
        detail = stderr.strip().splitlines()[-1] if stderr.strip() else ""
        return MediaVerification(
            path=str(target), ok=False, checks=[], probe=None,
            errors=[f"ffprobe exited {returncode}: {detail}".strip()])
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return MediaVerification(path=str(target), ok=False, checks=[],
                                 probe=None,
                                 errors=[f"ffprobe output is not JSON: {exc}"])
    return verify_probe_data(data, expectations, path=str(target))


__all__ = [
    "BLEND_MODES", "MASK_KINDS", "FrameBuffer", "Mask", "MaskSpec",
    "ColorCorrection", "Grade", "blur_frame", "bloom_frame",
    "vignette_frame", "blend_pixel", "CompLayer", "CompStack",
    "RenderProfile", "RENDER_PROFILES", "get_render_profile",
    "apply_render_profile", "HardwareReport", "detect_hardware",
    "FrameValidationReport", "validate_frame_buffers",
    "validate_frame_sequence", "MediaExpectations", "MediaVerification",
    "verify_probe_data", "verify_media",
]
