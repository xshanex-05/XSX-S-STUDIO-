"""Lighting: one amber key, one cyan rim, blue ambient.

Planes declare a facing value; this module turns it into colour and draws
the rim-light edges that separate the character from the night city.
"""
from __future__ import annotations

from core.color_pipeline import KEY_LIGHT, RIM_LIGHT, mix, rgba, shade
from core.renderer import catmull


class LightRig:
    def __init__(self, key_from=1.0, rim_from=-1.0):
        self.key_from = key_from      # +1 = key light from screen right
        self.rim_from = rim_from

    def plane(self, albedo, facing, alpha=255):
        return rgba(shade(albedo, facing * self.key_from), alpha)

    def rim(self, canvas, tr, points, side="rim", width=0.016, alpha=210):
        col = RIM_LIGHT if side == "rim" else KEY_LIGHT
        smooth = catmull(points, samples=6)
        # soft under-glow then a crisp core line
        canvas.stroke(tr, smooth, rgba(col, alpha // 4), width * 1.8)
        canvas.stroke(tr, smooth, rgba(mix(col, (255, 255, 255), 0.25), alpha), width)

    def cast_shadow(self, canvas, tr, points, alpha=110, blur=7.0, mask=None):
        """Soft occlusion shape (brim shadow, under-jaw, eye socket)."""
        from core.color_pipeline import SKIN_DEEP
        canvas.soft_polygon(tr, points, rgba(SKIN_DEEP, alpha), blur=blur, mask=mask)

    def selective_highlight(self, canvas, tr, centre, rx, ry,
                            material=None, alpha=90, blur=7.0, mask=None):
        """A specular accent whose strength follows the material:
        brass and silk catch a hard warm glint, wool barely lifts.
        Selective means FEW of these -- forehead, cheek crest, scarf
        fold, seal, buckle -- never a gloss over everything."""
        spec = material.specular if material is not None else 0.4
        col = material.spec_colour if material is not None else KEY_LIGHT
        a = int(alpha * (0.25 + 0.75 * spec))
        pts = []
        import math
        for i in range(22):
            t = 2 * math.pi * i / 22
            pts.append((centre[0] + math.cos(t) * rx,
                        centre[1] + math.sin(t) * ry))
        canvas.soft_polygon(tr, pts, rgba(col, a),
                            blur=blur * (1.15 - 0.5 * spec), mask=mask)

    def edge_light_path(self, canvas, tr, points, side="rim",
                        width=0.010, alpha=150, falloff=0.55):
        """Lost-and-found rim: alpha varies along the path (strong where
        the form turns toward the light, dissolving where it turns
        away) instead of one uniform glowing cable along the edge."""
        col = RIM_LIGHT if side == "rim" else KEY_LIGHT
        smooth = catmull(points, samples=6)
        n = max(len(smooth) - 1, 1)
        for i in range(n):
            f = i / n
            # brightest mid-path, lost at both ends
            k = (1 - falloff) + falloff * (1 - abs(f - 0.5) * 2) ** 1.5
            canvas.stroke(tr, smooth[i:i + 2],
                          rgba(col, int(alpha * k)), width)
