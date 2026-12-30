"""Depth layers: parallax, haze, occlusion and depth of field.

A scene here is a stack of named layers at *distances* (scene units
from the camera plane; the character plane is the focus reference).
Everything a renderer needs to sell depth is derived from that one
number per layer, consistently:

* parallax -- nearer layers sweep faster against camera motion
  (foreground faster than the character, background slower);
* haze -- exponential aerial perspective toward a haze colour, so
  far layers lose contrast instead of just getting smaller;
* depth of field -- a blur factor that is zero at the focus plane
  and grows both toward the camera (foreground rain, leaves) and
  away from it (far city), the way ``core.layer_manager`` already
  blurs per layer, now computed instead of hand-tuned per scene;
* occlusion -- how much of a layer nearer layers cover, from their
  coverage and opacity, for culling / dimming decisions.

Layers are also classified into the working bands artists name:
``foreground`` / ``midground`` / ``background`` relative to focus.
Pure python, no image types: colours are ``(r, g, b)`` 0..255.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

BANDS = ("foreground", "midground", "background")


def _clamp01(v):
    return max(0.0, min(1.0, float(v)))


@dataclass(frozen=True)
class DepthLayer:
    """One named plane.  ``depth`` is distance from the camera."""

    name: str
    depth: float                 # > 0; smaller = nearer the camera
    opacity: float = 1.0
    coverage: float = 0.0        # fraction of frame it covers 0..1
    haze_scale: float = 1.0      # per-layer haze multiplier
    parallax_scale: float = 1.0  # art override on derived parallax

    def __post_init__(self):
        if self.depth <= 0:
            raise ValueError("depth must be positive")
        if not 0.0 <= self.opacity <= 1.0:
            raise ValueError("opacity must be in [0, 1]")
        if not 0.0 <= self.coverage <= 1.0:
            raise ValueError("coverage must be in [0, 1]")


class LayerStack:
    """An ordered set of depth layers around a focus plane.

    ``focus_depth`` is the character plane: parallax 1.0, no DOF
    blur, midground.  ``haze_density`` is per scene unit;
    ``haze_colour`` is what distance fades toward.  ``max_blur`` is
    the renderer's blur radius at ``dof_factor == 1``.
    """

    def __init__(self, layers=(), focus_depth=10.0, haze_density=0.035,
                 haze_colour=(148, 168, 196), max_blur=9.0,
                 aperture=1.0):
        if focus_depth <= 0:
            raise ValueError("focus_depth must be positive")
        if haze_density < 0 or max_blur < 0 or aperture < 0:
            raise ValueError("haze_density/max_blur/aperture >= 0")
        self.focus_depth = float(focus_depth)
        self.haze_density = float(haze_density)
        self.haze_colour = tuple(int(c) for c in haze_colour)
        self.max_blur = float(max_blur)
        self.aperture = float(aperture)
        self._layers = {}
        for layer in layers:
            self.add(layer)

    # -- stack management ---------------------------------------------
    def add(self, layer=None, **kw):
        if layer is None:
            layer = DepthLayer(**kw)
        if layer.name in self._layers:
            raise ValueError(f"duplicate layer {layer.name!r}")
        self._layers[layer.name] = layer
        return layer

    def get(self, name):
        if isinstance(name, DepthLayer):
            return name
        try:
            return self._layers[name]
        except KeyError:
            raise KeyError(f"no layer {name!r}") from None

    def __contains__(self, name):
        return name in self._layers

    def __len__(self):
        return len(self._layers)

    def draw_order(self):
        """Far to near: the order a renderer composites in."""
        return sorted(self._layers.values(),
                      key=lambda l: (-l.depth, l.name))

    def names(self):
        return [l.name for l in self.draw_order()]

    # -- derived depth treatment ---------------------------------------
    def band(self, layer):
        """foreground / midground / background relative to focus."""
        depth = self.get(layer).depth
        if depth < self.focus_depth * 0.8:
            return "foreground"
        if depth > self.focus_depth * 1.35:
            return "background"
        return "midground"

    def parallax_factor(self, layer):
        """Camera-motion multiplier: 1 at focus, >1 fg, <1 bg."""
        layer = self.get(layer)
        return (self.focus_depth / layer.depth) * layer.parallax_scale

    def parallax_offset(self, layer, camera_x=0.0, camera_y=0.0):
        """Screen offset for a camera move; layers drift against it."""
        f = self.parallax_factor(layer)
        return (-camera_x * f, -camera_y * f)

    def scale_factor(self, layer):
        """Apparent size relative to the focus plane."""
        return self.focus_depth / self.get(layer).depth

    def haze_factor(self, layer):
        """0 = clear, 1 = fully hazed (exponential in distance)."""
        layer = self.get(layer)
        return _clamp01(1.0 - math.exp(
            -self.haze_density * layer.depth * layer.haze_scale))

    def apply_haze(self, colour, layer, haze_colour=None):
        """Blend an ``(r, g, b)`` colour toward the haze colour."""
        f = self.haze_factor(layer)
        target = self.haze_colour if haze_colour is None else haze_colour
        return tuple(int(round(c + (h - c) * f))
                     for c, h in zip(colour, target))

    def dof_factor(self, layer):
        """0 at focus, growing toward camera and toward infinity.

        ``|depth - focus| / (depth + focus)`` is the standard cheap
        circle-of-confusion shape: symmetric in *ratio*, so a layer
        at half focus distance blurs like one at double.
        """
        depth = self.get(layer).depth
        raw = abs(depth - self.focus_depth) / (depth + self.focus_depth)
        return _clamp01(raw * 2.0 * self.aperture)

    def blur_radius(self, layer):
        return self.dof_factor(layer) * self.max_blur

    def is_sharp(self, layer, threshold=0.08):
        return self.dof_factor(layer) <= threshold

    # -- occlusion -------------------------------------------------------
    def occluders_of(self, layer):
        """Layers nearer than ``layer``, nearest first."""
        depth = self.get(layer).depth
        nearer = [l for l in self._layers.values() if l.depth < depth]
        return sorted(nearer, key=lambda l: (l.depth, l.name))

    def occlusion_factor(self, layer):
        """Fraction of ``layer`` hidden behind nearer layers, 0..1.

        Each nearer layer hides ``coverage * opacity`` of what is
        behind it; combined multiplicatively so two half-covering
        layers hide three quarters, never more than everything.
        """
        visible = 1.0
        for occ in self.occluders_of(layer):
            visible *= 1.0 - occ.coverage * occ.opacity
        return _clamp01(1.0 - visible)

    def visible_fraction(self, layer):
        return 1.0 - self.occlusion_factor(layer)

    def treatment(self, layer, camera_x=0.0, camera_y=0.0):
        """Every derived value for one layer, renderer-ready."""
        layer = self.get(layer)
        return {
            "name": layer.name,
            "depth": layer.depth,
            "band": self.band(layer),
            "opacity": layer.opacity,
            "parallax_factor": self.parallax_factor(layer),
            "parallax_offset": self.parallax_offset(
                layer, camera_x, camera_y),
            "scale_factor": self.scale_factor(layer),
            "haze_factor": self.haze_factor(layer),
            "dof_factor": self.dof_factor(layer),
            "blur_radius": self.blur_radius(layer),
            "occlusion_factor": self.occlusion_factor(layer),
        }


def default_stack(focus_depth=10.0, **kw):
    """The standard five-plane scene: sky to foreground rain."""
    return LayerStack(
        layers=[
            DepthLayer("sky", focus_depth * 6.0, coverage=1.0),
            DepthLayer("background", focus_depth * 2.6, coverage=0.55),
            DepthLayer("midground", focus_depth * 1.25, coverage=0.4),
            DepthLayer("character", focus_depth, coverage=0.22),
            DepthLayer("foreground", focus_depth * 0.45, coverage=0.3,
                       opacity=0.9),
        ],
        focus_depth=focus_depth, **kw)
