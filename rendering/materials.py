"""Materials: how each surface takes brush, light and glaze.

Phase 1-3 hard-coded brush colours per call site, so skin, coat wool,
scarf silk, envelope paper and brass buttons all textured the same way
and read as one flat vector material.  A Material bundles the albedo
family with its brush behaviour (stroke length/width/alpha, direction
discipline) and its specular character, so the painterly pass can ask
the surface how it wants to be painted:

  skin   short soft strokes, warm/cool split, satin specular
  coat   long vertical wool strokes, low alpha, matte, cool shadow
  scarf  flowing diagonal silk strokes, stronger highlight band
  paper  near-horizontal dry strokes, very low alpha, warm fibre
  metal  tiny hard strokes, high-contrast warm specular, dark core
  hat    felt: medium strokes following the crown, muted

All procedural; a material is numbers, not a texture image.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.color_pipeline import (COAT, COAT_DARK, HAT, HAT_DARK, KEY_LIGHT,
                                 SCARF,
                                 SCARF_DARK, SKIN, SKIN_HIGH, SKIN_LIGHT,
                                 SKIN_SHADOW, mix, scale)
from rendering.painterly import brush_form


@dataclass(frozen=True)
class Material:
    name: str
    albedo: tuple
    light: tuple          # brush colour on the key side
    shadow: tuple         # brush colour in shadow
    glaze_warm: tuple     # translucent warm glaze (key side)
    glaze_cool: tuple     # translucent cool glaze (ambient side)
    brush_length: tuple = (0.10, 0.22)
    brush_width: tuple = (0.014, 0.030)
    brush_alpha: tuple = (5, 12)
    angle_jitter: float = 0.11   # direction discipline of the zone
    specular: float = 0.3        # 0 matte wool .. 1 polished metal
    spec_colour: tuple = (255, 226, 190)

    def brush(self, canvas, tr, mask, bbox, angle, count, seed,
              light_bias=0.45):
        """Lay this material's directional brush inside a form zone."""
        brush_form(canvas, tr, mask, bbox, self.light, self.shadow,
                   angle=angle, count=count, seed=seed,
                   alpha=self.brush_alpha, length=self.brush_length,
                   width=self.brush_width, light_bias=light_bias,
                   angle_jitter=self.angle_jitter)


SKIN_MAT = Material(
    "skin", SKIN, SKIN_LIGHT, SKIN_SHADOW,
    glaze_warm=mix(SKIN, (216, 118, 82), 0.35),
    glaze_cool=mix(SKIN_SHADOW, (92, 102, 128), 0.35),
    brush_length=(0.08, 0.20), brush_width=(0.012, 0.028),
    brush_alpha=(4, 10), specular=0.45, spec_colour=SKIN_HIGH)

COAT_MAT = Material(
    "coat wool", COAT, mix(COAT, KEY_LIGHT, 0.24), COAT_DARK,
    glaze_warm=mix(COAT, (120, 96, 70), 0.30),
    glaze_cool=mix(COAT_DARK, (70, 110, 160), 0.35),
    brush_length=(0.16, 0.38), brush_width=(0.016, 0.038),
    brush_alpha=(9, 22), angle_jitter=0.07, specular=0.08)

SCARF_MAT = Material(
    "scarf silk", SCARF, mix(SCARF, KEY_LIGHT, 0.35), SCARF_DARK,
    glaze_warm=mix(SCARF, (255, 140, 110), 0.30),
    glaze_cool=mix(SCARF_DARK, (90, 60, 110), 0.30),
    brush_length=(0.14, 0.30), brush_width=(0.014, 0.034),
    brush_alpha=(9, 24), angle_jitter=0.09, specular=0.55,
    spec_colour=(255, 196, 180))

PAPER = (232, 220, 196)
PAPER_MAT = Material(
    "envelope paper", PAPER, (250, 242, 222), mix(PAPER, (96, 104, 128), 0.38),
    glaze_warm=mix(PAPER, (255, 196, 128), 0.35),
    glaze_cool=mix(PAPER, (110, 120, 150), 0.30),
    brush_length=(0.10, 0.24), brush_width=(0.010, 0.022),
    brush_alpha=(6, 14), angle_jitter=0.05, specular=0.12)

BRASS = (176, 138, 84)
METAL_MAT = Material(
    "brass", BRASS, (246, 214, 150), (84, 60, 34),
    glaze_warm=mix(BRASS, (255, 196, 128), 0.40),
    glaze_cool=mix(BRASS, (80, 100, 130), 0.35),
    brush_length=(0.03, 0.08), brush_width=(0.008, 0.016),
    brush_alpha=(10, 22), angle_jitter=0.16, specular=0.95,
    spec_colour=(255, 240, 205))

HAT_MAT = Material(
    "hat felt", HAT, scale(HAT, 1.5), HAT_DARK,
    glaze_warm=mix(HAT, (130, 105, 80), 0.28),
    glaze_cool=mix(HAT_DARK, (70, 120, 170), 0.35),
    brush_length=(0.12, 0.26), brush_width=(0.014, 0.030),
    brush_alpha=(7, 16), angle_jitter=0.08, specular=0.15)

MATERIALS = [SKIN_MAT, COAT_MAT, SCARF_MAT, PAPER_MAT, METAL_MAT, HAT_MAT]
