"""Renderer core: supersampled canvas, spline geometry, masked fills.

Drawing happens in a normalised character space (x: -1..1 across the head,
y: 0 crown .. 1.84 chin).  A Transform maps that space onto pixels, so the
same rig renders a face-sheet cell or a full 1080x1920 hero frame.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageFilter


class Transform:
    """Character space -> pixel space (with supersampling baked in)."""

    def __init__(self, cx, top, scale, ss=2):
        self.cx, self.top, self.scale, self.ss = cx, top, scale, ss

    def pt(self, p):
        return ((self.cx + p[0] * self.scale) * self.ss,
                (self.top + p[1] * self.scale) * self.ss)

    def pts(self, points):
        return [self.pt(p) for p in points]

    def w(self, width):
        """A line width given in character units -> pixels."""
        return max(1, int(round(width * self.scale * self.ss)))

    def r(self, radius):
        return radius * self.scale * self.ss


def bez(p0, p1, p2, p3, n=20):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def chain(*segs):
    out = []
    for s in segs:
        out += s[1:] if out else list(s)
    return out


def chaikin(points, iterations=2, sharp=()):
    """Corner-cutting smoothing for closed outlines.

    Indices in `sharp` (nose tip, brow ridge) keep their corner so the
    profile silhouette stays anatomical instead of melting into an oval.
    """
    pts = list(points)
    sharp = set(sharp)
    for _ in range(iterations):
        out = []
        n = len(pts)
        for i in range(n):
            p, q = pts[i], pts[(i + 1) % n]
            if i in sharp:
                out.append(p)
                out.append((p[0] * 0.82 + q[0] * 0.18, p[1] * 0.82 + q[1] * 0.18))
            else:
                out.append((p[0] * 0.75 + q[0] * 0.25, p[1] * 0.75 + q[1] * 0.25))
                out.append((p[0] * 0.25 + q[0] * 0.75, p[1] * 0.25 + q[1] * 0.75))
        # sharp indices move after subdivision; corners are already kept
        # close enough that later passes can smooth normally
        sharp = set()
        pts = out
    return pts


def catmull(points, samples=8, closed=False):
    pts = list(points)
    if closed:
        ext = [pts[-1]] + pts + [pts[0], pts[1]]
    else:
        ext = [pts[0]] + pts + [pts[-1], pts[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i:i + 4]
        for j in range(samples):
            t = j / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    out.append(pts[0] if closed else pts[-1])
    return out


class _OffsetDraw:
    """ImageDraw proxy for a cropped layer: callers keep drawing in
    full-canvas pixel coordinates, the proxy shifts them into the crop.
    This is what makes masked brush/soft passes cheap -- they used to
    allocate, blur and composite a full supersampled canvas every time
    (a 1080x1600 hero at ss=2 paid that ~60 times per frame)."""

    def __init__(self, draw, ox, oy):
        self._d, self._ox, self._oy = draw, ox, oy

    def _shift(self, xy):
        if isinstance(xy, (list, tuple)) and xy and isinstance(xy[0], (list, tuple)):
            return [(x - self._ox, y - self._oy) for x, y in xy]
        if isinstance(xy, (list, tuple)) and len(xy) == 4 and \
                all(isinstance(v, (int, float)) for v in xy):
            return [xy[0] - self._ox, xy[1] - self._oy,
                    xy[2] - self._ox, xy[3] - self._oy]
        return xy

    def polygon(self, xy, **kw):
        self._d.polygon(self._shift(xy), **kw)

    def line(self, xy, **kw):
        self._d.line(self._shift(xy), **kw)

    def ellipse(self, xy, **kw):
        self._d.ellipse(self._shift(xy), **kw)

    def rectangle(self, xy, **kw):
        self._d.rectangle(self._shift(xy), **kw)

    def point(self, xy, **kw):
        self._d.point(self._shift(xy), **kw)


class Canvas:
    """Supersampled RGBA canvas with masked, gradient and soft fills."""

    def __init__(self, width, height, ss=2, bg=(8, 13, 24, 255)):
        self.w, self.h, self.ss = width, height, ss
        self.img = Image.new("RGBA", (width * ss, height * ss), bg)

    @property
    def draw(self):
        return ImageDraw.Draw(self.img, "RGBA")

    def _overlay(self, bbox, paint):
        """Alpha-composite a translucent shape instead of replacing pixels.

        PIL ImageDraw on an RGBA image REPLACES alpha: a 30-alpha brush
        stroke over an opaque coat punched the coat's alpha down to 30,
        so the film compositor had to mute/darken the whole figure and
        red scarf tails rendered near-black.  Translucent shapes now go
        through a cropped overlay layer and truly composite (v6.1).
        Opaque shapes keep the direct fast path.
        """
        box = self._crop_box(bbox, pad=4)
        layer = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]),
                          (0, 0, 0, 0))
        paint(_OffsetDraw(ImageDraw.Draw(layer, "RGBA"), box[0], box[1]))
        self.img.alpha_composite(layer, dest=(box[0], box[1]))

    @staticmethod
    def _translucent(colour):
        return colour is not None and len(colour) > 3 and colour[3] < 255

    def polygon(self, tr, points, fill):
        pts = tr.pts(points)
        if self._translucent(fill):
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            self._overlay((min(xs), min(ys), max(xs), max(ys)),
                          lambda d: d.polygon(pts, fill=fill))
        else:
            self.draw.polygon(pts, fill=fill)

    def stroke(self, tr, points, fill, width, joint="curve"):
        if len(points) < 2:
            return
        pts = tr.pts(points)
        w = tr.w(width)
        if self._translucent(fill):
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            pad = w // 2 + 2
            self._overlay((min(xs) - pad, min(ys) - pad,
                           max(xs) + pad, max(ys) + pad),
                          lambda d: d.line(pts, fill=fill, width=w,
                                           joint=joint))
        else:
            self.draw.line(pts, fill=fill, width=w, joint=joint)

    def ellipse(self, tr, centre, rx, ry, fill=None, outline=None, width=0.01):
        cx, cy = tr.pt(centre)
        box = [cx - tr.r(rx), cy - tr.r(ry), cx + tr.r(rx), cy + tr.r(ry)]
        w = tr.w(width) if outline else 1
        if self._translucent(fill) or self._translucent(outline):
            self._overlay((box[0] - w, box[1] - w, box[2] + w, box[3] + w),
                          lambda d: d.ellipse(box, fill=fill,
                                              outline=outline, width=w))
        else:
            self.draw.ellipse(box, fill=fill, outline=outline, width=w)

    def mask_of(self, tr, points):
        mask = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(mask).polygon(tr.pts(points), fill=255)
        return mask

    def _crop_box(self, bbox, pad):
        W, H = self.img.size
        x0 = max(0, int(bbox[0]) - pad)
        y0 = max(0, int(bbox[1]) - pad)
        x1 = min(W, int(bbox[2]) + pad + 1)
        y1 = min(H, int(bbox[3]) + pad + 1)
        return (x0, y0, max(x1, x0 + 1), max(y1, y0 + 1))

    def masked_layer(self, mask, pad=None):
        """Return (layer, draw) cropped to the mask bbox (+pad for blur
        bleed); draw in full-canvas coords, composite with apply_masked.
        A None mask means the whole canvas."""
        if mask is None:
            layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
            layer._origin = (0, 0)
            return layer, ImageDraw.Draw(layer, "RGBA")
        bbox = mask.getbbox() or (0, 0, 1, 1)
        box = self._crop_box(bbox, 28 * self.ss if pad is None else pad)
        layer = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]),
                          (0, 0, 0, 0))
        layer._origin = (box[0], box[1])
        return layer, _OffsetDraw(ImageDraw.Draw(layer, "RGBA"),
                                  box[0], box[1])

    def apply_masked(self, layer, mask, blur=0.0):
        origin = getattr(layer, "_origin", (0, 0))
        if blur:
            layer = layer.filter(ImageFilter.GaussianBlur(blur * self.ss))
        if mask is not None:
            if origin == (0, 0) and layer.size == self.img.size:
                m = mask
            else:
                m = mask.crop((origin[0], origin[1],
                               origin[0] + layer.size[0],
                               origin[1] + layer.size[1]))
            alpha = Image.composite(layer.split()[3],
                                    Image.new("L", layer.size, 0), m)
            layer.putalpha(alpha)
        self.img.alpha_composite(layer, dest=origin)

    def soft_polygon(self, tr, points, fill, blur=6.0, mask=None):
        pts = tr.pts(points)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        pad = int(blur * self.ss * 3) + 4
        box = self._crop_box((min(xs), min(ys), max(xs), max(ys)), pad)
        layer = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]),
                          (0, 0, 0, 0))
        layer._origin = (box[0], box[1])
        d = _OffsetDraw(ImageDraw.Draw(layer, "RGBA"), box[0], box[1])
        d.polygon(pts, fill=fill)
        layer = layer.filter(ImageFilter.GaussianBlur(blur * self.ss))
        layer._origin = (box[0], box[1])
        self.apply_masked(layer, mask)

    def vertical_gradient(self, top, bottom):
        import numpy as np
        f = np.linspace(0, 1, self.img.size[1])[:, None]
        arr = (np.array(top)[None, :] * (1 - f) + np.array(bottom)[None, :] * f)
        grad = Image.fromarray(np.repeat(arr[:, None, :].astype("uint8"),
                                         self.img.size[0], axis=1)).convert("RGBA")
        self.img.alpha_composite(grad)

    def finish(self):
        return self.img.convert("RGB").resize((self.w, self.h), Image.LANCZOS)
