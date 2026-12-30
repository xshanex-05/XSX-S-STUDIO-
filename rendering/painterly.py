"""Painterly pipeline: directional brushwork clipped inside a form.

The v5 failure mode was round speckles inside flat shapes, which read as
skin disease.  Real painted planes use long, tapered strokes that follow
the form's direction and shift warm in light / cool in shadow.  Every
stroke here is an elongated tapered shape, never a dot.
"""
from __future__ import annotations

import math
import random

from core.color_pipeline import mix, rgba


def _tapered_stroke(draw, tr, cx, cy, length, width, angle, fill):
    """One brush dab: pointed ends, full middle, slight curve."""
    ca, sa = math.cos(angle), math.sin(angle)
    nx, ny = -sa, ca
    pts_top, pts_bot = [], []
    steps = 7
    for i in range(steps + 1):
        f = i / steps
        bend = math.sin(f * math.pi) * length * 0.06
        px = cx + ca * length * (f - 0.5) + nx * bend
        py = cy + sa * length * (f - 0.5) + ny * bend
        half = width * 0.5 * (0.12 + 0.88 * math.sin(f * math.pi) ** 0.8)
        pts_top.append((px + nx * half, py + ny * half))
        pts_bot.append((px - nx * half, py - ny * half))
    draw.polygon(tr.pts(pts_top + pts_bot[::-1]), fill=fill)


def brush_form(canvas, tr, mask, bbox, light_col, shadow_col,
               angle=0.6, count=90, seed=7, alpha=(14, 34),
               length=(0.16, 0.42), width=(0.018, 0.05), light_bias=0.45,
               angle_jitter=0.11):
    """Lay directional strokes inside `mask`.

    bbox is (x0, y0, x1, y1) in character space.  Strokes on the key-light
    side of the form run warm, shadow-side strokes run cool, so the
    texture itself models the turning of the form.
    """
    # R3 controlled strokes: tight angle jitter so a zone reads as one
    # deliberate pass following the form, and restrained colour mixing --
    # heavy blue-grey mixing in shadow strokes was the muddy streaking
    r = random.Random(seed)
    layer, d = canvas.masked_layer(mask)
    x0, y0, x1, y1 = bbox
    for _ in range(count):
        cx = r.uniform(x0, x1)
        cy = r.uniform(y0, y1)
        side = (cx - x0) / max(0.001, (x1 - x0))     # 0 shadow .. 1 key
        warm = r.random() < (light_bias * 0.4 + side * 0.55)
        base = light_col if warm else shadow_col
        col = mix(base, (255, 228, 200) if warm else (96, 104, 128),
                  r.uniform(0, 0.16))
        _tapered_stroke(
            d, tr, cx, cy,
            length=r.uniform(*length),
            width=r.uniform(*width),
            angle=angle + r.uniform(-angle_jitter, angle_jitter),
            fill=rgba(col, r.randint(*alpha)))
    canvas.apply_masked(layer, mask)


def hatch(canvas, tr, mask, bbox, col, angle=1.1, count=60, seed=11,
          alpha=(20, 46), length=(0.05, 0.13)):
    """Short parallel marks for stubble / hair direction, clipped to mask."""
    r = random.Random(seed)
    layer, d = canvas.masked_layer(mask)
    x0, y0, x1, y1 = bbox
    for _ in range(count):
        cx, cy = r.uniform(x0, x1), r.uniform(y0, y1)
        ln = r.uniform(*length)
        a = angle + r.uniform(-0.2, 0.2)
        p0 = (cx - math.cos(a) * ln / 2, cy - math.sin(a) * ln / 2)
        p1 = (cx + math.cos(a) * ln / 2, cy + math.sin(a) * ln / 2)
        d.line(tr.pts([p0, p1]), fill=rgba(col, r.randint(*alpha)),
               width=max(1, tr.w(0.006)))
    canvas.apply_masked(layer, mask)


def brush_zones(canvas, tr, mask, zones):
    """Paint several form zones in one call.

    Each zone is (material, bbox, angle, count, seed): the forehead
    sweeps across, the cheek falls diagonally, the coat skirt runs
    vertical -- one angle for a whole form is the streaky failure, so
    direction is a per-zone decision driven by the surface form.
    """
    for material, bbox, angle, count, seed in zones:
        material.brush(canvas, tr, mask, bbox, angle=angle,
                       count=count, seed=seed)


def broken_edge_strokes(canvas, tr, points, colour, seed=7, count=26,
                        alpha=(30, 80), length=(0.05, 0.13),
                        width=(0.006, 0.013)):
    """Lost-and-found edge: short dry strokes scattered ALONG a
    silhouette path with gaps, so part of the edge dissolves into the
    background (lost) and part stays crisp (found).  A uniformly
    outlined silhouette is the vector-flat tell; painters break it.
    `points` is a character-space polyline; stroke direction follows
    the local tangent."""
    if len(points) < 2:
        return
    r = random.Random(seed)
    # cumulative lengths for even sampling along the path
    segs, total = [], 0.0
    for a, b in zip(points, points[1:]):
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        segs.append((a, b, ln))
        total += ln
    if total <= 0:
        return
    # crop the scratch layer to the path bbox (full-canvas layers were
    # the old render-cost trap)
    from PIL import Image, ImageDraw
    from core.renderer import _OffsetDraw
    px = [tr.pt(p) for p in points]
    box = canvas._crop_box((min(p[0] for p in px), min(p[1] for p in px),
                            max(p[0] for p in px), max(p[1] for p in px)),
                           pad=int(0.10 * tr.scale * tr.ss) + 8)
    layer = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]),
                      (0, 0, 0, 0))
    layer._origin = (box[0], box[1])
    d = _OffsetDraw(ImageDraw.Draw(layer, "RGBA"), box[0], box[1])
    for _ in range(count):
        if r.random() < 0.38:      # the gap: this stretch stays lost
            continue
        target = r.uniform(0, total)
        acc = 0.0
        for a, b, ln in segs:
            if acc + ln >= target or (a, b, ln) is segs[-1]:
                f = (target - acc) / max(ln, 1e-6)
                cx = a[0] + (b[0] - a[0]) * f
                cy = a[1] + (b[1] - a[1]) * f
                tangent = math.atan2(b[1] - a[1], b[0] - a[0])
                break
            acc += ln
        # nudge slightly outward/inward so strokes straddle the edge
        nx, ny = -math.sin(tangent), math.cos(tangent)
        off = r.uniform(-0.012, 0.012)
        _tapered_stroke(d, tr, cx + nx * off, cy + ny * off,
                        length=r.uniform(*length),
                        width=r.uniform(*width),
                        angle=tangent + r.uniform(-0.14, 0.14),
                        fill=rgba(colour, r.randint(*alpha)))
    canvas.apply_masked(layer, None)
