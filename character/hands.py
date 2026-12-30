"""Phase 2: anatomical hand / finger rig.

Procedural geometry only.  The hand is built in a normalised local space:

    u : across the palm   (index side negative, pinky side positive)
    v : along the hand    (wrist 0, knuckle row ~1.0, middle tip ~1.95)

Palm length is 1.0 unit, palm width ~0.85, middle finger ~0.92 -- real
hand proportions, not the v5 capsule-finger proportions.  Four fingers
have three phalanges each (proximal/middle/distal ~45/32/23 of finger
length), the thumb has a metacarpal buried in the thenar mound plus two
free segments and opposes across the palm.

Curl is a real joint model: each joint angle accumulates, and a segment
projected on screen shortens by cos(cumulative curl) while widening as
it turns toward the viewer.  Past 90 degrees the segment points back
down the front of the palm / envelope, which is how a grip reads in 2D:
proximal up the back, middle foreshortened over the edge, distal down
the front face with the nail showing.

Views: 'back' (dorsal: metacarpal ridges, tendons, knuckles, nails) and
'palm' (thenar/hypothenar mounds, central hollow, crease lines, finger
pads, no nails).  Handedness mirrors the anatomy; the key light stays
screen-right to match the face rig.

v5 (fist/palm): folded fingers (fist, pointing) use a wrap
construction -- knuckle arc, proximal front face, shadowed
middle-phalanx band, tucked fingertips, thumb across with
contact shadow -- instead of the projected chain's hanging
capsules.  Palm outline de-ovalised, creases incised (dark
groove + lit lip), segment outlines side-only and knuckle
swells flattened/varied to kill caterpillar segmentation.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter

from core.color_pipeline import (COAT, COAT_DARK, KEY_LIGHT, RIM_LIGHT,
                                 SKIN, SKIN_DEEP, SKIN_HIGH, SKIN_LIGHT,
                                 SKIN_SHADOW, mix, rgba, scale, shade)
from core.renderer import catmull, chaikin

# --- anatomy constants -------------------------------------------------------
FINGER_NAMES = ("index", "middle", "ring", "pinky")
FINGER_BASE_U = (-0.315, -0.105, 0.105, 0.298)     # knuckle row, index->pinky
FINGER_BASE_V = (0.965, 1.02, 0.985, 0.865)        # knuckle arc heights
FINGER_LENGTH = (0.76, 0.90, 0.83, 0.60)
FINGER_WIDTH = (0.170, 0.178, 0.170, 0.142)
SEG_RATIO = (0.45, 0.32, 0.23)                     # proximal/middle/distal
SEG_TAPER = (1.0, 0.84, 0.66)                      # v16 taper (v4 0.86/0.70 still sausaged)
PALM_HALF_W = 0.425
WRIST_HALF_W = 0.265

NAIL = (232, 196, 178)
NAIL_SHADOW = (176, 128, 112)
CREASE = (96, 56, 40)
OUTLINE = (52, 30, 22)


@dataclass
class HandPose:
    """Joint-level pose controls.  Curl angles are degrees per joint."""
    curls: tuple = ((6, 10, 6), (8, 12, 8), (10, 14, 8), (14, 18, 10))
    spread: float = 0.5            # 0 fingers together .. 1 full fan
    thumb_angle: float = 46.0      # deg from finger axis, toward thumb side
    thumb_curls: tuple = (8, 10)   # MCP / IP flexion
    thumb_oppose: float = 0.0      # 0 beside palm .. 1 across palm front
    cup: float = 0.25              # palm cupping (narrows palm, lifts mounds)
    name: str = "custom"


POSES = {
    "open": HandPose(
        curls=((4, 7, 5), (5, 8, 5), (7, 10, 6), (10, 13, 8)),
        spread=1.0, thumb_angle=43, thumb_curls=(4, 6), cup=0.05,
        name="open"),
    "relaxed": HandPose(
        curls=((16, 26, 16), (19, 30, 18), (22, 33, 19), (27, 38, 22)),
        spread=0.42, thumb_angle=38, thumb_curls=(12, 14),
        thumb_oppose=0.15, cup=0.3, name="relaxed"),
    "grip_envelope": HandPose(
        curls=((28, 82, 48), (32, 88, 52), (36, 92, 54), (42, 98, 58)),
        spread=0.16, thumb_angle=34, thumb_curls=(30, 36),
        thumb_oppose=0.72, cup=0.55, name="grip_envelope"),
    "fist": HandPose(
        curls=((82, 104, 62), (86, 108, 64), (88, 110, 66), (90, 112, 68)),
        spread=0.0, thumb_angle=24, thumb_curls=(40, 44),
        thumb_oppose=1.0, cup=0.8, name="fist"),
    "pointing": HandPose(
        curls=((3, 5, 4), (84, 106, 62), (87, 109, 64), (89, 111, 66)),
        spread=0.08, thumb_angle=30, thumb_curls=(42, 46),
        thumb_oppose=0.95, cup=0.7, name="pointing"),
    "pocket": HandPose(
        curls=((7, 11, 7), (8, 12, 8), (9, 13, 8), (12, 16, 10)),
        spread=0.07, thumb_angle=16, thumb_curls=(16, 20),
        thumb_oppose=0.35, cup=0.35, name="pocket"),
}


# --- painter: affine local space -> supersampled pixels ----------------------
class _Painter:
    def __init__(self, canvas, origin, scale_px, rotation_deg):
        self.canvas = canvas
        self.ss = canvas.ss
        self.ox, self.oy = origin
        self.scale = scale_px
        a = math.radians(rotation_deg)
        self.ca, self.sa = math.cos(a), math.sin(a)

    def pt(self, u, v):
        # local (u across, v along fingers) -> screen, fingers up at rot 0
        x, y = u, -v
        rx = x * self.ca - y * self.sa
        ry = x * self.sa + y * self.ca
        return ((self.ox + rx * self.scale) * self.ss,
                (self.oy + ry * self.scale) * self.ss)

    def pts(self, points):
        return [self.pt(u, v) for u, v in points]

    def w(self, width):
        return max(1, int(round(width * self.scale * self.ss)))

    @property
    def draw(self):
        return self.canvas.draw

    def poly(self, points, fill):
        self.draw.polygon(self.pts(points), fill=fill)

    def line(self, points, fill, width, joint="curve"):
        if len(points) >= 2:
            self.draw.line(self.pts(points), fill=fill,
                           width=self.w(width), joint=joint)

    def ellipse(self, centre, ru, rv, fill=None, outline=None, width=0.008):
        # rotated ellipse as polygon
        pts = []
        for i in range(28):
            t = i / 28 * math.tau
            pts.append((centre[0] + math.cos(t) * ru,
                        centre[1] + math.sin(t) * rv))
        self.draw.polygon(self.pts(pts), fill=fill, outline=outline,
                          width=self.w(width) if outline else 1)

    def soft_poly(self, points, fill, blur=0.035, mask=None):
        layer = Image.new("RGBA", self.canvas.img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer, "RGBA").polygon(self.pts(points), fill=fill)
        layer = layer.filter(ImageFilter.GaussianBlur(
            max(1.0, blur * self.scale * self.ss)))
        if mask is not None:
            alpha = Image.composite(layer.split()[3],
                                    Image.new("L", self.canvas.img.size, 0),
                                    mask)
            layer.putalpha(alpha)
        self.canvas.img.alpha_composite(layer)

    def mask_of(self, points):
        mask = Image.new("L", self.canvas.img.size, 0)
        ImageDraw.Draw(mask).polygon(self.pts(points), fill=255)
        return mask


def _capsule(p, a, b, wa, wb):
    """Tapered capsule outline a->b with a mid-segment belly
    (v5): straight sides read as sticks; a slight bulge that
    pinches at both joints reads as a phalanx."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1e-6
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    pts = []
    for i in range(9):                      # round cap at b
        t = i / 8 * math.pi
        pts.append((b[0] + (nx * math.cos(t) + ux * math.sin(t)) * wb / 2,
                    b[1] + (ny * math.cos(t) + uy * math.sin(t)) * wb / 2))
    for k in (0.75, 0.5, 0.25):             # belly, b side -> a
        w = (wa + (wb - wa) * k) * (1 + 0.055 * math.sin(math.pi * k))
        pts.append((a[0] + dx * k - nx * w / 2,
                    a[1] + dy * k - ny * w / 2))
    for i in range(9):                      # round cap at a
        t = i / 8 * math.pi
        pts.append((a[0] + (-nx * math.cos(t) - ux * math.sin(t)) * wa / 2,
                    a[1] + (-ny * math.cos(t) - uy * math.sin(t)) * wa / 2))
    for k in (0.25, 0.5, 0.75):             # belly, a side -> b
        w = (wa + (wb - wa) * k) * (1 + 0.055 * math.sin(math.pi * k))
        pts.append((a[0] + dx * k + nx * w / 2,
                    a[1] + dy * k + ny * w / 2))
    return pts


def _segment(p, a, b, wa, wb, facing, depth=0.0):
    """One phalanx (v4): five-strip cylinder shading across the
    width -- shadow edge, mid shadow, body, key highlight, rim --
    plus a dorsal centre ridge, so a finger is a rounded volume
    with a top plane, not a flat capsule with two stripes."""
    # v16 skin match: stay on the face SKIN albedo (the old
    # 0.22 mix toward pale (206,166,136) pinked the hands)
    base = mix(shade(SKIN, facing), (205, 158, 122), 0.10)
    if depth:
        base = mix(base, SKIN_SHADOW, depth)
    p.poly(_capsule(p, a, b, wa, wb), rgba(base))
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1e-6
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    side = 1.0 if nx >= 0 else -1.0   # key light from screen right
    # v5 softer strips: v4's hard bands + full capsule outline
    # ringed every joint (caterpillar at close zoom)
    # v9: strip contrast down ~25% -- hard longitudinal bands
    # made fingers read as striped tubes at close zoom
    strips = ((-0.34, 0.40, mix(base, SKIN_SHADOW, 0.55), 80),
              (-0.16, 0.34, mix(base, SKIN_SHADOW, 0.26), 58),
              (0.10, 0.36, mix(base, SKIN_LIGHT, 0.24), 56),
              (0.28, 0.30, mix(base, SKIN_HIGH, 0.46), 72),
              (0.42, 0.16, mix(base, (255, 214, 170), 0.40), 48))
    for off, wf, col, alpha in strips:
        sa = (a[0] + side * nx * wa * off, a[1] + side * ny * wa * off)
        sb = (b[0] + side * nx * wb * off, b[1] + side * ny * wb * off)
        p.poly(_capsule(p, sa, sb, wa * wf, wb * wf), rgba(col, alpha))
    # warm SSS-ish blush near the fingertip end of the segment
    tip = (b[0] - ux * wb * 0.30, b[1] - uy * wb * 0.30)
    p.ellipse(tip, wb * 0.34, wb * 0.30,
              fill=rgba(mix(base, (208, 138, 112), 0.30), 40))
    # outline on the SIDES only: a closed ring around each
    # segment is what segmented the finger
    for sgn in (-1, 1):
        side_pts = []
        for k in (0.0, 0.25, 0.5, 0.75, 1.0):
            w = (wa + (wb - wa) * k) \
                * (1 + 0.055 * math.sin(math.pi * k))
            side_pts.append((a[0] + dx * k + sgn * nx * w / 2,
                             a[1] + dy * k + sgn * ny * w / 2))
        p.line(side_pts, rgba(OUTLINE, 58), 0.0058)


def _crease(p, centre, direction, half_w, alpha=150, bow=0.012):
    """Joint crease: short curved line across a finger."""
    dx, dy = direction
    nx, ny = -dy, dx
    pts = []
    for i in range(9):
        t = i / 8 * 2 - 1
        bow_off = bow * (1 - t * t)
        pts.append((centre[0] + nx * half_w * t + dx * bow_off,
                    centre[1] + ny * half_w * t + dy * bow_off))
    p.line(pts, rgba(CREASE, alpha), 0.008)


def _nail(p, tip, direction, width, facing):
    """Fingernail on the distal segment: plate, cuticle, free edge, gloss."""
    dx, dy = direction
    nx, ny = -dy, dx
    ln = width * 1.02          # v4: nail fills the distal segment
    base_c = (tip[0] - dx * ln * 0.94, tip[1] - dy * ln * 0.94)
    pts = []
    for i in range(21):
        t = i / 20 * math.tau
        # oval with near-parallel side walls, rounded free edge,
        # narrower cuticle -- not a white rectangle
        along = math.cos(t) * 0.5 + 0.5            # 0 cuticle .. 1 tip
        across = math.sin(t) * (0.27 + 0.09 * along) \
            * (1 - 0.18 * max(along - 0.82, 0) / 0.18)
        pts.append((base_c[0] + dx * ln * along + nx * width * across,
                    base_c[1] + dy * ln * along + ny * width * across))
    col = mix(NAIL, SKIN_LIGHT, 0.25 + 0.3 * max(0.0, facing))
    # nail bed pinker under the plate, plate lighter toward tip
    p.poly(pts, rgba(mix(col, (206, 138, 122), 0.35), 245))
    inner = []
    for i in range(21):
        t = i / 20 * math.tau
        along = 0.08 + 0.84 * (math.cos(t) * 0.5 + 0.5)
        across = math.sin(t) * (0.22 + 0.07 * along)
        inner.append((base_c[0] + dx * ln * along + nx * width * across,
                      base_c[1] + dy * ln * along + ny * width * across))
    p.poly(inner, rgba(col, 235))
    p.line(pts + [pts[0]], rgba(NAIL_SHADOW, 180), 0.006)
    # pale free-edge band at the tip
    fe = [(base_c[0] + dx * ln * 0.90 + nx * width * 0.30 * math.sin(t),
           base_c[1] + dy * ln * 0.90 + ny * width * 0.30 * math.sin(t))
          for t in [i / 8 * math.pi - math.pi / 2 for i in range(9)]]
    p.line(fe, rgba((248, 236, 224), 200), 0.011)
    # lunula + cuticle arc
    lun = (base_c[0] + dx * ln * 0.16, base_c[1] + dy * ln * 0.16)
    p.ellipse(lun, width * 0.18, ln * 0.14, fill=rgba((246, 226, 214), 120))
    cut = [(base_c[0] + dx * ln * 0.05 + nx * width * 0.34 * math.sin(t),
            base_c[1] + dy * ln * 0.05 + ny * width * 0.34 * math.sin(t)
            - abs(math.cos(t)) * 0.0) for t in
           [i / 8 * math.pi - math.pi / 2 for i in range(9)]]
    p.line(cut, rgba(CREASE, 130), 0.006)
    # gloss streak toward key light
    g0 = (base_c[0] + dx * ln * 0.25 + nx * width * 0.14,
          base_c[1] + dy * ln * 0.25 + ny * width * 0.14)
    g1 = (base_c[0] + dx * ln * 0.78 + nx * width * 0.17,
          base_c[1] + dy * ln * 0.78 + ny * width * 0.17)
    p.line([g0, g1], rgba((255, 244, 230), 105), 0.010)


def _finger_chain(i, pose, mirror):
    """Projected joint points for finger i. Returns [(u,v), ...] x4."""
    base_u = FINGER_BASE_U[i] * mirror
    base_v = FINGER_BASE_V[i]
    # fan: index/pinky splay outward when spread, all close when gripping
    fan = math.radians((i - 1.5) * 7.5 * pose.spread) * mirror
    pts = [(base_u, base_v)]
    cum = 0.0
    u, v = base_u, base_v
    for j in range(3):
        cum += math.radians(pose.curls[i][j])
        seg_len = FINGER_LENGTH[i] * SEG_RATIO[j]
        proj = seg_len * math.cos(cum)
        # as the finger curls toward viewer it also drifts to palm centre
        drift = -math.copysign(1, base_u) * 0.028 * math.sin(cum) * (j + 1) / 3
        du = math.sin(fan) * proj + drift * mirror * 0  # drift already signed
        dv = math.cos(fan) * proj
        u, v = u + du + drift, v + dv
        pts.append((u, v))
    return pts


def _draw_finger(p, i, pose, mirror, view, layer):
    pts = _finger_chain(i, pose, mirror)
    # depth order inside finger: distal first when folded back over palm
    order = [0, 1, 2]
    cum = 0.0
    cums = []
    for j in range(3):
        cum += pose.curls[i][j]
        cums.append(cum)
    if cums[1] > 95:
        order = [2, 1, 0]
    for j in order:
        if layer == "behind" and j > 0:
            continue
        if layer == "front" and j == 0:
            continue
        a, b = pts[j], pts[j + 1]
        wa = FINGER_WIDTH[i] * SEG_TAPER[j]
        wb = FINGER_WIDTH[i] * (SEG_TAPER[j + 1] if j < 2 else 0.54)
        # segment facing viewer widens; folded segments sit in shadow
        widen = 1.0 + 0.16 * math.sin(math.radians(cums[j]))
        depth = 0.30 if cums[j] > 120 else 0.12 if cums[j] > 95 else 0.0
        facing = 0.35 - i * 0.10 + (0.25 if view == "palm" else 0.0)
        _segment(p, a, b, wa * widen, wb * widen, facing, depth)
        # knuckle bump + creases at the joint behind this segment
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1e-6
        direction = (dx / ln, dy / ln)
        if j > 0 or cums[0] > 40:
            joint = pts[j]
            # v5 knuckle: flatter, fainter, varied per finger
            # (middle strongest, pinky least) -- v4's lit ellipse
            # + double crease beaded every joint
            kscale = (1.0, 1.10, 1.02, 0.82)[i]
            # v9: PIP/DIP as a flattened facet, not an oval --
            # wider, much flatter, lower alpha, highlight offset
            # toward the key light; side dimples ground it
            p.ellipse(joint, wa * 0.54 * kscale, wa * 0.24,
                      fill=rgba(mix(SKIN, SKIN_LIGHT, 0.30), 58))
            p.ellipse((joint[0] + direction[0] * wa * 0.08
                       + wa * 0.10,
                       joint[1] + direction[1] * wa * 0.08),
                      wa * 0.34 * kscale, wa * 0.14,
                      fill=rgba(mix(SKIN, SKIN_HIGH, 0.48), 52))
            for sgn in (-1, 1):
                p.ellipse((joint[0] + sgn * wa * 0.46,
                           joint[1] - wa * 0.10),
                          wa * 0.10, wa * 0.16,
                          fill=rgba(mix(SKIN, SKIN_SHADOW, 0.50), 30))
            _crease(p, (joint[0] - direction[0] * wa * 0.26,
                        joint[1] - direction[1] * wa * 0.26),
                    direction, wa * 0.38,
                    alpha=118 if view == "palm" else 78)
            if view == "palm":
                _crease(p, (joint[0] + direction[0] * wa * 0.30,
                            joint[1] + direction[1] * wa * 0.30),
                        direction, wa * 0.34, alpha=88)
        if view == "palm":
            # finger pad: soft lit oval mid-segment (palm side)
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            p.ellipse(mid, wa * 0.34, wa * 0.52,
                      fill=rgba(mix(SKIN, SKIN_LIGHT, 0.45), 80))
    # fingertip: nail (dorsal / folded-over front) or pad (palm)
    if layer in ("all", "front"):
        tip, prev = pts[3], pts[2]
        dx, dy = tip[0] - prev[0], tip[1] - prev[1]
        ln = math.hypot(dx, dy) or 1e-6
        direction = (dx / ln, dy / ln)
        width = FINGER_WIDTH[i] * 0.72
        # nail shows dorsally and on a grip's front face, but a fist's
        # fingertips tuck into the palm -- nails hidden there
        if (view == "back" or cums[2] > 95) and cums[2] < 215:
            _nail(p, tip, direction, width, 0.4 - i * 0.1)
        elif view == "palm" and cums[2] <= 95:
            pad = (tip[0] - direction[0] * 0.05, tip[1] - direction[1] * 0.05)
            p.ellipse(pad, width * 0.34, width * 0.42,
                      fill=rgba(mix(SKIN, SKIN_LIGHT, 0.4), 95))


def _thumb_chain(pose, mirror):
    """Thumb joints: CMC base in thenar mound, MCP, IP, tip."""
    side = -mirror                       # thumb sits on index side
    base = (side * (0.30 - 0.10 * pose.thumb_oppose),
            0.24 + 0.16 * pose.thumb_oppose)
    ang = math.radians(pose.thumb_angle) * side
    # opposition rotates thumb across the palm front
    ang -= math.radians(58 * pose.thumb_oppose) * side
    pts = [base]
    u, v = base
    cum = 0.0
    for j, seg_len in enumerate((0.34, 0.27, 0.21)):
        if j:
            cum += math.radians(pose.thumb_curls[j - 1])
        proj = seg_len * (math.cos(cum) if j else 1.0)
        a = ang - cum * 0.55 * side      # flexion sweeps toward fingers
        u += math.sin(a) * proj
        v += math.cos(a) * proj
        pts.append((u, v))
    return pts


def _draw_thumb(p, pose, mirror, view, layer):
    pts = _thumb_chain(pose, mirror)
    widths = (0.178, 0.158, 0.134)
    for j in range(3):
        if layer == "behind" and j > 0:
            continue
        if layer == "front" and j == 0:
            continue
        a, b = pts[j], pts[j + 1]
        wb = widths[j + 1] if j < 2 else 0.105
        _segment(p, a, b, widths[j], wb, 0.55, depth=0.05 if j == 0 else 0.0)
        if j:
            dx, dy = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(dx, dy) or 1e-6
            _crease(p, a, (dx / ln, dy / ln), widths[j] * 0.40, alpha=150)
    if layer in ("all", "front"):
        tip, prev = pts[3], pts[2]
        dx, dy = tip[0] - prev[0], tip[1] - prev[1]
        ln = math.hypot(dx, dy) or 1e-6
        if view == "back" or pose.thumb_oppose > 0.4:
            _nail(p, tip, (dx / ln, dy / ln), 0.128, 0.55)
        else:
            pad = (tip[0] - dx / ln * 0.05, tip[1] - dy / ln * 0.05)
            p.ellipse(pad, 0.055, 0.068,
                      fill=rgba(mix(SKIN, SKIN_LIGHT, 0.45), 130))


# --- fist wrap (v5) -----------------------------------------------------------
# The joint-projection chain cannot draw a fist: past 90 deg the
# middle phalanx projects as a long hanging capsule (v4's fist was
# four sticks + a diagonal thumb stick).  A real fist seen from
# the front is a wrap: knuckle arc on top, proximal phalanges as
# the front face, middle phalanges as a shadowed band under the
# fold crease, fingertips tucked at the band's lower edge, thumb
# laid across the middle phalanges.  Built directly in that
# anatomy; lengths/widths vary per finger (middle leads, pinky
# sits lower and smaller).
_FIST_PROX = (0.355, 0.395, 0.375, 0.295)
_FIST_MID = (0.195, 0.215, 0.205, 0.155)
_FIST_KNUCKLE = (1.0, 1.12, 1.04, 0.80)
# v7 knuckle plane: (half-width, half-height) as finger-width
# fractions -- flatter/wider than v6's round cap (0.44, 0.27)
# v8: elongated along the finger axis (taller, narrower) --
# the v7 wide flat ellipse read as a disc on the fist
_FIST_KNUCKLE_PLANE = (0.46, 0.205)


def _draw_folded_fingers(p, pose, mirror, view, folded):
    geom = {}
    for i in folded:
        bu = FINGER_BASE_U[i] * mirror
        kv = FINGER_BASE_V[i] + 0.015
        w = FINGER_WIDTH[i] * 1.15   # pressed together, overlap
        prox_b = (bu * 0.97, kv - _FIST_PROX[i])
        mid_b = (bu * 0.95, kv - _FIST_PROX[i] - _FIST_MID[i])
        geom[i] = (bu, kv, w, prox_b, mid_b)
    # middle-phalanx band first (shadowed, tucked under fold)
    for i in folded:
        bu, kv, w, prox_b, mid_b = geom[i]
        _segment(p, prox_b, mid_b, w * 0.94, w * 0.84,
                 0.30 - i * 0.08, depth=0.20)
        # fingertip peeking at the band's lower edge (pad, no
        # nail: tips tuck into the palm)
        p.ellipse((mid_b[0], mid_b[1] + 0.012), w * 0.30, w * 0.21,
                  fill=rgba(mix(SKIN, (206, 144, 118), 0.30), 60))
        p.line(catmull([(mid_b[0] - w * 0.36, mid_b[1] + 0.045),
                        (mid_b[0], mid_b[1] + 0.020),
                        (mid_b[0] + w * 0.36, mid_b[1] + 0.045)],
                       samples=6), rgba(CREASE, 105), 0.007)
    # proximal front face over the band
    for i in folded:
        bu, kv, w, prox_b, mid_b = geom[i]
        _segment(p, (bu, kv), prox_b, w, w * 0.95,
                 0.38 - i * 0.09, depth=0.0)
        if view == "palm":
            mid = (bu * 0.985, (kv + prox_b[1]) / 2)
            p.ellipse(mid, w * 0.34, _FIST_PROX[i] * 0.34,
                      fill=rgba(mix(SKIN, SKIN_LIGHT, 0.42), 78))
    # fold crease arcs + inter-finger grooves
    for i in folded:
        bu, kv, w, prox_b, mid_b = geom[i]
        p.line(catmull([(prox_b[0] - w * 0.46, prox_b[1] + 0.018),
                        (prox_b[0], prox_b[1] - 0.012),
                        (prox_b[0] + w * 0.46, prox_b[1] + 0.018)],
                       samples=7), rgba(CREASE, 138), 0.009)
        p.line(catmull([(prox_b[0] - w * 0.42, prox_b[1] - 0.030),
                        (prox_b[0], prox_b[1] - 0.052),
                        (prox_b[0] + w * 0.42, prox_b[1] - 0.030)],
                       samples=7),
               rgba(mix(SKIN, SKIN_HIGH, 0.5), 72), 0.008)
    for i in folded:
        if i + 1 in geom:
            gu = (geom[i][0] + geom[i + 1][0]) / 2
            top = min(geom[i][1], geom[i + 1][1]) - 0.03
            # groove ends at the fold crease; running it to the
            # band bottom streaked black below the thumb
            bot = max(geom[i][3][1], geom[i + 1][3][1]) - 0.07
            p.soft_poly([(gu - 0.008, top), (gu + 0.008, top),
                         (gu + 0.009, bot), (gu - 0.009, bot)],
                        rgba((52, 30, 22), 82), blur=0.012)
    # knuckle planes: varied mass + flat highlight facet,
    # middle largest (v7: plane, not round cap + round glint)
    for i in folded:
        bu, kv, w, prox_b, mid_b = geom[i]
        ks = _FIST_KNUCKLE[i]
        pw, ph = _FIST_KNUCKLE_PLANE
        p.ellipse((bu, kv + 0.006), w * pw * ks, w * ph * ks,
                  fill=rgba(mix(SKIN, SKIN_LIGHT, 0.30), 62))
        # v9: highlight facet flatter/softer (oval -> plane)
        p.ellipse((bu + 0.012, kv + 0.026), w * 0.32 * ks,
                  w * 0.085 * ks,
                  fill=rgba(mix(SKIN, SKIN_HIGH, 0.46), 58))
        # dimple shadows flanking the knuckle (faint: strong
        # ones read as brown dots at close zoom)
        for sgn in (-1, 1):
            p.ellipse((bu + sgn * w * 0.47, kv - 0.034),
                      w * 0.09, w * 0.14,
                      fill=rgba(mix(SKIN, SKIN_SHADOW, 0.50), 26))
    return geom


def _draw_thumb_across(p, pose, mirror, view, reach=1.0):
    """Thumb laid across the folded fingers (fist / pointing):
    thenar root, two segments crossing the middle-phalanx band
    diagonally, nail facing the viewer, contact shadow under
    the whole thumb so it presses instead of floating."""
    side = -mirror
    pts = [(side * 0.365, 0.345),
           (side * 0.205, 0.525),
           (side * (0.205 - 0.225 * reach), 0.605 + 0.03 * reach),
           (side * (0.205 - 0.405 * reach), 0.640 + 0.045 * reach)]
    widths = (0.196, 0.176, 0.150, 0.118)
    # contact shadow cast down-left onto the fingers
    for j in range(3):
        a = (pts[j][0] - 0.016, pts[j][1] - 0.034)
        b = (pts[j + 1][0] - 0.016, pts[j + 1][1] - 0.034)
        p.soft_poly(_capsule(p, a, b, widths[j] * 1.04,
                             widths[j + 1] * 1.04),
                    rgba((38, 22, 16), 118), blur=0.020)
    # thenar root merging thumb into palm
    p.ellipse((side * 0.335, 0.40), 0.105, 0.165,
              fill=rgba(mix(SKIN, SKIN_LIGHT, 0.26), 150))
    for j in range(3):
        _segment(p, pts[j], pts[j + 1], widths[j], widths[j + 1],
                 0.58, depth=0.0)
        if j:
            dx, dy = pts[j + 1][0] - pts[j][0], \
                pts[j + 1][1] - pts[j][1]
            ln = math.hypot(dx, dy) or 1e-6
            _crease(p, pts[j], (dx / ln, dy / ln),
                    widths[j] * 0.40, alpha=128)
    tip, prev = pts[3], pts[2]
    dx, dy = tip[0] - prev[0], tip[1] - prev[1]
    ln = math.hypot(dx, dy) or 1e-6
    _nail(p, tip, (dx / ln, dy / ln), 0.132, 0.58)


def _palm_outline(pose, mirror):
    """Palm silhouette: wrist -> thenar bulge -> knuckle arc -> hypothenar."""
    side = -mirror
    cup = pose.cup
    hw = PALM_HALF_W * (1 - 0.10 * cup)
    # v5: straighter sides, wider distal palm, narrower wrist
    # -- v4's outline was a plain oval
    # v9: de-egged -- wrist narrower, thenar bulge kept low
    # (it is a thumb muscle, not a mid-palm swell), sides run
    # near-straight through added collinear points so chaikin
    # cannot bow them into an egg, distal palm stays wide
    pts = [
        (-WRIST_HALF_W * 0.88 * mirror, -0.06),
        (side * (hw + 0.034), 0.12),          # thenar bulge (thumb side)
        (side * (hw + 0.020), 0.30),
        (side * (hw + 0.004), 0.52),
        (side * hw * 0.995, 0.72),
    ]
    # knuckle arc with webbing scallops between finger bases
    order = range(4)  # anatomical index->pinky, whichever screen side
    bases = [(FINGER_BASE_U[i] * mirror, FINGER_BASE_V[i] - 0.03)
             for i in order]
    pts.append((bases[0][0] + side * 0.10, bases[0][1] - 0.04))
    for k, (bu, bv) in enumerate(bases):
        pts.append((bu, bv + 0.05))
        if k < 3:
            nu, nv = bases[k + 1]
            pts.append(((bu + nu) / 2, min(bv, nv) - 0.01))   # web dip
    pts.append((bases[-1][0] - side * 0.10, bases[-1][1] - 0.06))
    pts += [
        (-side * hw * 0.985, 0.70),           # hypothenar edge:
        (-side * hw * 0.945, 0.50),           # straight ulnar side,
        (-side * hw * 0.845, 0.30),           # not an egg curve
        (-side * (WRIST_HALF_W * 0.90), 0.02),
        (WRIST_HALF_W * 0.88 * mirror, -0.06),
    ]
    return chaikin(pts, iterations=2)


def _draw_palm(p, pose, mirror, view):
    outline = _palm_outline(pose, mirror)
    mask = p.mask_of(outline)
    side = -mirror
    base = mix(shade(SKIN, 0.18 if view == "palm" else 0.05), (205, 158, 122), 0.10)
    p.poly(outline, rgba(base))
    # form planes: key-light side warm, shadow side cool (soft, clipped)
    p.soft_poly([(0.05, -0.1), (0.55, -0.1), (0.55, 1.1), (0.10, 1.1)],
                rgba(mix(base, SKIN_LIGHT, 0.55), 120), blur=0.09, mask=mask)
    p.soft_poly([(-0.55, -0.1), (-0.08, -0.1), (-0.02, 1.1), (-0.55, 1.1)],
                rgba(mix(base, SKIN_SHADOW, 0.6), 130), blur=0.09, mask=mask)
    if view == "palm":
        # thenar mound (thumb muscle) -- big lit teardrop
        thenar = catmull([(side * 0.36, 0.06), (side * 0.40, 0.34),
                          (side * 0.30, 0.62), (side * 0.13, 0.72),
                          (side * 0.02, 0.44), (side * 0.08, 0.14)],
                         samples=7, closed=True)
        p.soft_poly(thenar, rgba(mix(base, SKIN_HIGH, 0.42), 150),
                    blur=0.045, mask=mask)
        # hypothenar mound
        hypo = catmull([(-side * 0.38, 0.14), (-side * 0.39, 0.48),
                        (-side * 0.28, 0.74), (-side * 0.16, 0.52),
                        (-side * 0.20, 0.20)], samples=7, closed=True)
        p.soft_poly(hypo, rgba(mix(base, SKIN_LIGHT, 0.30), 130),
                    blur=0.045, mask=mask)
        # central hollow in shadow, deepens with cup
        hollow = catmull([(side * 0.05, 0.30), (0.0, 0.62),
                          (-side * 0.14, 0.78), (-side * 0.20, 0.48),
                          (-side * 0.10, 0.26)], samples=7, closed=True)
        p.soft_poly(hollow, rgba(mix(base, SKIN_DEEP, 0.45),
                                 int(70 + 90 * pose.cup)),
                    blur=0.05, mask=mask)
        # finger-base pads (v4: lit mound + crease under each)
        for i in range(4):
            bu = FINGER_BASE_U[i] * mirror
            bv = FINGER_BASE_V[i] - 0.12
            p.ellipse((bu, bv), 0.082, 0.068,
                      fill=rgba(mix(base, SKIN_HIGH, 0.38), 66))
            p.line(catmull([(bu - 0.07, bv - 0.055), (bu, bv - 0.085),
                            (bu + 0.07, bv - 0.055)], samples=6),
                   rgba(CREASE, 105), 0.007)
        # thenar/hypothenar mound edge shading: dark crease where
        # mound meets central hollow, lit crest on each mound
        p.line(catmull([(side * 0.30, 0.78), (side * 0.17, 0.56),
                        (side * 0.11, 0.32), (side * 0.17, 0.10)],
                       samples=8), rgba(CREASE, 55), 0.012)
        p.line(catmull([(side * 0.34, 0.62), (side * 0.28, 0.38),
                        (side * 0.30, 0.16)], samples=7),
               rgba(mix(base, SKIN_HIGH, 0.6), 110), 0.020)
        p.line(catmull([(-side * 0.32, 0.66), (-side * 0.30, 0.40),
                        (-side * 0.28, 0.20)], samples=7),
               rgba(mix(base, SKIN_HIGH, 0.45), 90), 0.016)
        # creases as incised geometry/shading (v5): dark groove
        # + lit lip offset below it, so the line has depth
        # instead of reading as ink drawn on an oval
        def incised(pts_c, alpha=165, width=0.0095):
            p.line([(u, v - 0.013) for u, v in pts_c],
                   rgba(mix(base, SKIN_HIGH, 0.62), 88), width)
            p.line(pts_c, rgba(CREASE, alpha), width)
        incised(catmull([(side * 0.30, 0.78), (side * 0.16, 0.58),
                         (side * 0.10, 0.34), (side * 0.16, 0.10)],
                        samples=8), alpha=175)
        incised(catmull([(side * 0.34, 0.52), (side * 0.05, 0.60),
                         (-side * 0.30, 0.66)], samples=8), alpha=150)
        incised(catmull([(-side * 0.36, 0.80), (-side * 0.08, 0.86),
                         (side * 0.22, 0.84)], samples=8), alpha=150)
        # short branch creases off the heart/head lines
        incised(catmull([(-side * 0.20, 0.835), (-side * 0.17, 0.76)],
                        samples=4), alpha=95, width=0.007)
        incised(catmull([(side * 0.02, 0.605), (-side * 0.02, 0.53)],
                        samples=4), alpha=85, width=0.007)
        # wrist creases
        for v in (0.02, 0.09):
            p.line(catmull([(-0.20, v), (0.0, v - 0.025), (0.20, v)],
                           samples=6), rgba(CREASE, 110), 0.007)
    else:
        # dorsal: metacarpal ridges + extensor tendons knuckle
        # -> wrist; faded out as cup rises (a fist's front face
        # is folded fingers over palm heel, not dorsal anatomy)
        dorsal_fade = max(0.0, 1.0 - pose.cup * 1.25)
        # v9: metacarpals as broad soft planes, not stripes.
        # v8 drew a hard light line + hard shadow line per ray
        # (alpha 118/128) -- four white cords down the hand.
        # Real dorsal form is the transverse arch: the middle
        # ray stands highest, index/pinky rays fall away, and
        # the valleys between rays are soft.  Each ray is now a
        # blurred plane polygon (width/alpha by ray), valleys a
        # blurred shadow, both clipped to the palm.
        _ray_alpha = (62, 84, 76, 48)      # arch: middle highest
        _ray_half = (0.058, 0.066, 0.062, 0.050)
        for i in range(4):
            bu = FINGER_BASE_U[i] * mirror
            bv = FINGER_BASE_V[i]
            ridge = catmull([(bu, bv - 0.02), (bu * 0.92, 0.62),
                             (bu * 0.62, 0.28), (bu * 0.45, 0.02)],
                            samples=8)
            hw_r = _ray_half[i]
            plane = [(u - hw_r, v) for u, v in ridge] + \
                    [(u + hw_r, v) for u, v in reversed(ridge)]
            p.soft_poly(plane,
                        rgba(mix(base, SKIN_HIGH, 0.42),
                             int(_ray_alpha[i] * dorsal_fade)),
                        blur=0.030, mask=mask)
            if i < 3:
                vu = (bu + FINGER_BASE_U[i + 1] * mirror) / 2
                valley = catmull([(vu, bv - 0.06), (vu * 0.92, 0.60),
                                  (vu * 0.62, 0.28), (vu * 0.48, 0.04)],
                                 samples=8)
                vplane = [(u - 0.030, v) for u, v in valley] + \
                         [(u + 0.030, v) for u, v in reversed(valley)]
                p.soft_poly(vplane,
                            rgba(mix(base, SKIN_SHADOW, 0.50),
                                 int(58 * dorsal_fade)),
                            blur=0.026, mask=mask)
            # knuckle dimple at finger base (v9: flatter, softer
            # -- the v8 lit ellipse read as a PIP oval/disc)
            p.ellipse((bu, bv - 0.015), 0.054, 0.030,
                      fill=rgba(mix(base, SKIN_DEEP, 0.35),
                                int(62 * dorsal_fade)))
            p.ellipse((bu + 0.018, bv + 0.03), 0.042, 0.022,
                      fill=rgba(mix(base, SKIN_HIGH, 0.55),
                                int(78 * dorsal_fade)))
            # metacarpal head mass + inter-knuckle valley
            p.ellipse((bu, bv - 0.075), 0.062, 0.036,
                      fill=rgba(mix(base, SKIN_LIGHT, 0.34),
                                int(56 * dorsal_fade)))
            if i < 3:
                vu = (bu + FINGER_BASE_U[i + 1] * mirror) / 2
                p.ellipse((vu, bv - 0.06), 0.028, 0.044,
                          fill=rgba(mix(base, SKIN_SHADOW, 0.5),
                                    int(66 * dorsal_fade)))
        # veins: faint blue-green branching, restrained
        vein_col = mix(base, (70, 96, 110), 0.45)
        for seed_pts in (
                [(0.16 * mirror, 0.06), (0.10 * mirror, 0.34),
                 (0.16 * mirror, 0.58), (0.08 * mirror, 0.80)],
                [(-0.05 * mirror, 0.04), (-0.12 * mirror, 0.30),
                 (-0.06 * mirror, 0.55), (-0.14 * mirror, 0.76)]):
            p.line(catmull(seed_pts, samples=8),
                   rgba(vein_col, int(70 * dorsal_fade)), 0.012)
        # thenar back plane in partial shadow
        thenar = catmull([(side * 0.38, 0.08), (side * 0.40, 0.40),
                          (side * 0.26, 0.66), (side * 0.06, 0.40),
                          (side * 0.12, 0.12)], samples=7, closed=True)
        p.soft_poly(thenar, rgba(mix(base, SKIN_SHADOW, 0.28), 105),
                    blur=0.05, mask=mask)
    # painterly brushwork along the hand's length, clipped to palm
    r = random.Random(17)
    layer = Image.new("RGBA", p.canvas.img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer, "RGBA")
    for _ in range(70):
        u = r.uniform(-0.40, 0.40)
        v = r.uniform(-0.02, 0.98)
        ln = r.uniform(0.10, 0.26)
        warm = u > -0.05
        col = mix(SKIN_LIGHT if warm else SKIN_SHADOW,
                  (255, 228, 200) if warm else (96, 104, 128),
                  r.uniform(0, 0.14))
        a = (u + r.uniform(-0.012, 0.012), v - ln / 2)
        b = (u + r.uniform(-0.012, 0.012), v + ln / 2)
        ld.line(p.pts([a, b]), fill=rgba(col, r.randint(12, 30)),
                width=p.w(r.uniform(0.016, 0.034)))
    alpha = Image.composite(layer.split()[3],
                            Image.new("L", p.canvas.img.size, 0), mask)
    layer.putalpha(alpha)
    p.canvas.img.alpha_composite(layer)
    # rim lights: amber on key edge, cyan on shadow edge (matches face rig)
    # outline sides/top only -- a line across the wrist reads as a break
    for a, b in zip(outline, outline[1:] + outline[:1]):
        if a[1] > 0.03 or b[1] > 0.03:
            p.line([a, b], rgba(OUTLINE, 80), 0.007)
    return outline


def _draw_forearm(p, pose, mirror, view, sleeve):
    """Wrist + forearm tapering away; optional shirt cuff + coat sleeve."""
    base = mix(shade(SKIN, 0.10), (205, 158, 122), 0.10)
    arm = chaikin([(-WRIST_HALF_W, 0.10), (-0.285, -0.30), (-0.315, -0.78),
                   (-0.30, -1.02), (0.30, -1.02), (0.315, -0.78),
                   (0.285, -0.30), (WRIST_HALF_W, 0.10)], iterations=2)
    mask = p.mask_of(arm)
    p.poly(arm, rgba(base))
    p.soft_poly([(0.04, 0.12), (0.40, 0.12), (0.40, -1.05), (0.10, -1.05)],
                rgba(mix(base, SKIN_LIGHT, 0.5), 115), blur=0.08, mask=mask)
    p.soft_poly([(-0.40, 0.12), (-0.06, 0.12), (-0.02, -1.05),
                 (-0.40, -1.05)],
                rgba(mix(base, SKIN_SHADOW, 0.6), 125), blur=0.08, mask=mask)
    # wrist bone bumps: radial (thumb side) + ulnar head
    side = -mirror
    p.ellipse((side * 0.24, -0.02), 0.055, 0.075,
              fill=rgba(mix(base, SKIN_HIGH, 0.4), 120))
    p.ellipse((-side * 0.25, -0.06), 0.048, 0.062,
              fill=rgba(mix(base, SKIN_LIGHT, 0.3), 110))
    # tendon lines wrist -> forearm (dorsal) / palm-side wrist crease
    if view == "back":
        for du in (-0.12, -0.04, 0.05, 0.13):
            p.line(catmull([(du, 0.06), (du * 1.15, -0.25),
                            (du * 1.3, -0.55)], samples=6),
                   rgba(mix(base, SKIN_SHADOW, 0.4), 80), 0.011)
    if sleeve:
        # shirt cuff band, then coat sleeve swallowing the forearm
        cuff = chaikin([(-0.315, -0.56), (0.315, -0.56), (0.33, -0.69),
                        (-0.33, -0.69)], iterations=1)
        p.poly(cuff, rgba((214, 208, 196)))
        p.line([(-0.315, -0.58), (0.315, -0.58)],
               rgba((150, 142, 128), 140), 0.009)
        p.line([(0.30, -0.57), (0.32, -0.68)], rgba(KEY_LIGHT, 110), 0.011)
        sleeve_pts = chaikin([(-0.335, -0.67), (0.335, -0.67), (0.39, -1.30),
                              (0.37, -1.75), (-0.37, -1.75), (-0.39, -1.30)],
                             iterations=2)
        smask = p.mask_of(sleeve_pts)
        p.poly(sleeve_pts, rgba(COAT))
        p.soft_poly([(0.05, -0.65), (0.48, -0.65), (0.48, -1.78),
                     (0.12, -1.78)],
                    rgba(mix(COAT, KEY_LIGHT, 0.20), 130), blur=0.09,
                    mask=smask)
        p.soft_poly([(-0.48, -0.65), (-0.08, -0.65), (-0.04, -1.78),
                     (-0.48, -1.78)],
                    rgba(COAT_DARK, 165), blur=0.09, mask=smask)
        # sleeve fold curves + cuff shadow line + rim
        for fu, alpha in ((-0.20, 80), (0.02, 60), (0.22, 75)):
            p.line(catmull([(fu, -0.74), (fu * 1.15, -1.15),
                            (fu * 1.25, -1.70)], samples=7),
                   rgba(COAT_DARK, alpha), 0.016)
        p.line([(-0.335, -0.69), (0.335, -0.69)], rgba((5, 8, 14), 190), 0.015)
        p.line([(0.345, -0.72), (0.40, -1.30), (0.38, -1.72)],
               rgba(KEY_LIGHT, 95), 0.010)
        p.line([(-0.345, -0.72), (-0.40, -1.30), (-0.38, -1.72)],
               rgba(RIM_LIGHT, 65), 0.009)


def _draw_webs(p, pose, mirror, view):
    """v4 interdigital webbing: skin membranes between finger
    bases, deepest between index/middle, shallower to pinky.
    Without them open fingers read as separate sticks stuck
    into a palm.  Fades out as fingers curl into a grip/fist."""
    curl = sum(sum(c) for c in pose.curls) / 12.0
    if curl > 55:
        return
    alpha = int(215 * max(0.0, 1 - curl / 55.0))
    chains = [_finger_chain(i, pose, mirror) for i in range(4)]
    base = mix(shade(SKIN, 0.05), (205, 158, 122), 0.10)
    for i in range(3):
        a = chains[i][0]
        b = chains[i + 1][0]
        # web point sits below the knuckle line, depth varies
        depth = (0.16, 0.13, 0.11)[i]
        mid = ((a[0] + b[0]) / 2, min(a[1], b[1]) - depth)
        # membrane: quad from up each finger side down to web point
        a_up = (a[0] + (chains[i][1][0] - a[0]) * 0.30,
                a[1] + (chains[i][1][1] - a[1]) * 0.30)
        b_up = (b[0] + (chains[i + 1][1][0] - b[0]) * 0.30,
                b[1] + (chains[i + 1][1][1] - b[1]) * 0.30)
        web = [a_up, mid, b_up,
               ((a[0] + b[0]) / 2, min(a[1], b[1]) - depth - 0.10)]
        p.poly(web, rgba(mix(base, SKIN_SHADOW, 0.24), alpha))
        p.line([a_up, mid, b_up], rgba(CREASE, int(alpha * 0.35)), 0.006)


def _contact_shadows(p, pose, mirror):
    """v4 grip contact: soft shadow cast by front-layer fingers
    and thumb onto whatever they press (envelope front), offset
    down-left from the key light, plus fingertip pressure blush.
    Before, grip fingers floated on the paper with no contact."""
    for i in range(4):
        pts = _finger_chain(i, pose, mirror)
        for j in (1, 2):
            a, b = pts[j], pts[j + 1]
            wa = FINGER_WIDTH[i] * SEG_TAPER[j] * 1.12
            wb = FINGER_WIDTH[i] * (SEG_TAPER[j + 1] if j < 2
                                    else 0.62) * 1.12
            off = (-0.020, -0.030)
            p.soft_poly(_capsule(p, (a[0] + off[0], a[1] + off[1]),
                                 (b[0] + off[0], b[1] + off[1]), wa, wb),
                        rgba((30, 20, 16), 120), blur=0.022)
        tip = pts[3]
        p.ellipse((tip[0] - 0.012, tip[1] - 0.020), 0.055, 0.042,
                  fill=rgba((60, 38, 28), 105))
    tpts = _thumb_chain(pose, mirror)
    for j in (1, 2):
        a, b = tpts[j], tpts[j + 1]
        p.soft_poly(_capsule(p, (a[0] - 0.02, a[1] - 0.03),
                             (b[0] - 0.02, b[1] - 0.03), 0.17, 0.14),
                    rgba((30, 20, 16), 110), blur=0.022)


def draw_hand(canvas, origin, scale_px, rotation=0.0, pose="relaxed",
              view="back", handedness="right", sleeve=True, layer="all",
              forearm=True):
    """Draw the hand.  origin = wrist centre in canvas pixels.

    layer: 'all', or 'behind'/'front' for prop interaction -- draw
    'behind', then the envelope, then 'front' so fingers hook over it.
    """
    if isinstance(pose, str):
        pose = POSES[pose]
    # right hand dorsal: thumb screen-left; palm view mirrors it
    mirror = 1 if handedness == "right" else -1
    if view == "palm":
        mirror = -mirror
    p = _Painter(canvas, origin, scale_px, rotation)
    folded = [i for i in range(4) if pose.curls[i][0] > 55]
    if folded and layer == "all":
        # v5 fist wrap: extended fingers (pointing index) use
        # the joint chain; folded fingers use the wrap bands;
        # thumb lays across them
        if forearm:
            _draw_forearm(p, pose, mirror, view, sleeve)
        for i in (3, 2, 1, 0):
            if i not in folded:
                _draw_finger(p, i, pose, mirror, view, "all")
        _draw_palm(p, pose, mirror, view)
        _draw_folded_fingers(p, pose, mirror, view, folded)
        reach = 1.0 if len(folded) == 4 else 0.62
        _draw_thumb_across(p, pose, mirror, view, reach=reach)
        return p
    if layer in ("all", "behind"):
        if forearm:
            _draw_forearm(p, pose, mirror, view, sleeve)
        # fingers first: palm knuckle arc then covers their bases so they
        # merge into the hand instead of floating above it.  Folded
        # fingers (fist/pointing) are redrawn over the palm below.
        for i in (3, 2, 1, 0):
            _draw_finger(p, i, pose, mirror, view,
                         "behind" if layer == "behind" else "all")
        if layer == "all":
            _draw_webs(p, pose, mirror, view)
        if pose.thumb_oppose < 0.4 and layer == "all" and view == "back":
            _draw_thumb(p, pose, mirror, view, "all")  # metacarpal in mound
        if pose.thumb_oppose < 0.4 and layer == "all" and view == "palm":
            _draw_thumb(p, pose, mirror, view, "behind")  # metacarpal only
        _draw_palm(p, pose, mirror, view)
        if pose.thumb_oppose < 0.4 and layer == "all" and view == "palm":
            _draw_thumb(p, pose, mirror, view, "front")  # free segments
        # folded finger fronts read over the palm (fist / pointing / grip)
        for i in (3, 2, 1, 0):
            if pose.curls[i][0] > 55 and layer == "all":
                _draw_finger(p, i, pose, mirror, view, "front")
        if pose.thumb_oppose >= 0.4 or layer == "behind":
            _draw_thumb(p, pose, mirror, view,
                        "behind" if layer == "behind" else "all")
    if layer == "front":
        _contact_shadows(p, pose, mirror)
        for i in (3, 2, 1, 0):
            _draw_finger(p, i, pose, mirror, view, "front")
        _draw_thumb(p, pose, mirror, view, "front")
    return p


# --- props (envelope interaction is Phase 5; the prop itself lives here) -----
def draw_envelope(canvas, centre, width_px, rotation=-6.0):
    """Cream envelope: body, flap folds, red seal, stamp, address lines."""
    scale_px = width_px / 1.7
    p = _Painter(canvas, centre, scale_px, rotation)
    # drop shadow
    shadow = [(-0.82, 0.52), (0.88, 0.52), (0.92, -0.50), (-0.78, -0.50)]
    p.soft_poly([(u + 0.05, v - 0.07) for u, v in shadow],
                rgba((2, 4, 8), 150), blur=0.05)
    body = [(-0.85, 0.575), (0.85, 0.575), (0.85, -0.575), (-0.85, -0.575)]
    paper = (232, 220, 196)
    p.poly(body, rgba(paper))
    mask = p.mask_of(body)
    # warm key gradient right, cool shadow left + bottom grime
    p.soft_poly([(0.1, 0.6), (0.88, 0.6), (0.88, -0.6), (0.25, -0.6)],
                rgba(mix(paper, KEY_LIGHT, 0.35), 130), blur=0.10, mask=mask)
    p.soft_poly([(-0.88, 0.6), (-0.25, 0.6), (-0.05, -0.6), (-0.88, -0.6)],
                rgba(mix(paper, (96, 104, 128), 0.38), 120), blur=0.10,
                mask=mask)
    p.soft_poly([(-0.88, -0.34), (0.88, -0.34), (0.88, -0.60),
                 (-0.88, -0.60)],
                rgba(mix(paper, (120, 96, 70), 0.4), 90), blur=0.06, mask=mask)
    # paper fibre: dry near-horizontal strokes, warm key side / cool
    # shadow side, so the envelope is a material, not a cream rectangle
    from rendering.materials import PAPER_MAT
    PAPER_MAT.brush(canvas, p, mask, (-0.85, -0.575, 0.85, 0.575),
                    angle=0.04, count=52, seed=19)
    # flap: top triangle folded down, side folds, fold shadow lines
    flap = [(-0.85, 0.575), (0.85, 0.575), (0.0, -0.02)]
    p.poly(flap, rgba(mix(paper, (255, 244, 220), 0.35), 200))
    p.line([(-0.85, 0.575), (0.0, -0.02), (0.85, 0.575)],
           rgba((140, 118, 92), 190), 0.009)
    p.line([(-0.85, -0.575), (-0.18, -0.02)], rgba((150, 128, 100), 130),
           0.007)
    p.line([(0.85, -0.575), (0.18, -0.02)], rgba((150, 128, 100), 130),
           0.007)
    # red wax seal at flap point
    p.ellipse((0.0, -0.03), 0.092, 0.092, fill=rgba((150, 26, 34)))
    p.ellipse((-0.015, 0.0), 0.068, 0.068, fill=rgba((188, 40, 48)))
    p.ellipse((-0.035, 0.03), 0.032, 0.026, fill=rgba((232, 110, 110), 200))
    p.ellipse((0.0, -0.03), 0.052, 0.052,
              outline=rgba((110, 16, 24), 190), width=0.010)
    p.ellipse((0.0, -0.03), 0.020, 0.026, fill=rgba((110, 16, 24), 170))
    # stamp top-right + postmark arcs
    stamp = [(0.58, 0.50), (0.78, 0.50), (0.78, 0.27), (0.58, 0.27)]
    p.poly(stamp, rgba((70, 96, 128)))
    p.poly([(0.605, 0.475), (0.755, 0.475), (0.755, 0.295), (0.605, 0.295)],
           rgba((150, 182, 205)))
    p.ellipse((0.68, 0.385), 0.045, 0.055, fill=rgba((52, 72, 98)))
    for k in range(3):
        p.line(catmull([(0.30, 0.46 - k * 0.07), (0.48, 0.50 - k * 0.07),
                        (0.66, 0.45 - k * 0.07)], samples=7),
               rgba((90, 90, 100), 110), 0.008)
    # handwritten address lines: short cursive-like humps, no fake text
    r = random.Random(5)
    for x0, x1, v in ((-0.52, 0.14, -0.30), (-0.52, 0.30, -0.42),
                      (-0.52, -0.06, -0.53)):
        x = x0
        while x < x1:
            wlen = r.uniform(0.07, 0.15)          # one "word"
            pts = []
            for k in range(13):
                t = k / 12
                pts.append((x + wlen * t,
                            v + math.sin(t * math.pi * r.choice((2, 3)))
                            * r.uniform(0.005, 0.012)
                            + (0.018 if k in (3, 9) and r.random() < 0.35
                               else 0.0)))
            p.line(pts, rgba((70, 62, 84), 88), 0.0065)
            x += wlen + r.uniform(0.035, 0.07)
    # edge light / outline
    p.line(body + [body[0]], rgba((96, 78, 58), 200), 0.008)
    p.line([(0.85, 0.575), (0.85, -0.575)], rgba(KEY_LIGHT, 170), 0.012)
    return p


def draw_pocket_front(canvas, centre, width_px, rotation=0.0):
    """Coat pocket front panel drawn OVER fingertips (pocket insertion)."""
    scale_px = width_px / 1.7
    p = _Painter(canvas, centre, scale_px, rotation)
    panel = chaikin([(-0.85, 0.30), (0.85, 0.30), (0.80, -0.75),
                     (0.55, -0.95), (-0.55, -0.95), (-0.80, -0.75)],
                    iterations=2)
    mask = p.mask_of(panel)
    p.poly(panel, rgba(mix(COAT, COAT_DARK, 0.35)))
    p.soft_poly([(0.1, 0.32), (0.88, 0.32), (0.88, -0.98), (0.3, -0.98)],
                rgba(mix(COAT, KEY_LIGHT, 0.16), 120), blur=0.09, mask=mask)
    p.soft_poly([(-0.88, 0.32), (-0.2, 0.32), (0.0, -0.98), (-0.88, -0.98)],
                rgba(COAT_DARK, 150), blur=0.09, mask=mask)
    # pocket opening: dark slit + welt band + stitching
    p.poly([(-0.85, 0.30), (0.85, 0.30), (0.85, 0.20), (-0.85, 0.20)],
           rgba((4, 7, 12)))
    welt = [(-0.85, 0.20), (0.85, 0.20), (0.84, 0.02), (-0.84, 0.02)]
    p.poly(welt, rgba(mix(COAT, (255, 255, 255), 0.07)))
    p.line([(-0.85, 0.20), (0.85, 0.20)], rgba(KEY_LIGHT, 150), 0.011)
    for v in (0.145, -0.035):
        x = -0.78
        while x < 0.76:
            p.line([(x, v), (x + 0.055, v)], rgba((168, 146, 112), 105),
                   0.008)
            x += 0.11
    # side seams + folds
    p.line(catmull([(-0.80, 0.18), (-0.76, -0.40), (-0.58, -0.90)],
                   samples=7), rgba(COAT_DARK, 170), 0.014)
    p.line(catmull([(0.80, 0.18), (0.76, -0.40), (0.58, -0.90)],
                   samples=7), rgba(COAT_DARK, 170), 0.014)
    for fu in (-0.35, 0.30):
        p.line(catmull([(fu, -0.05), (fu * 1.1, -0.50), (fu * 1.15, -0.92)],
                       samples=7), rgba(COAT_DARK, 105), 0.018)
    return p
