"""Scarf: verlet wrap + two tails, drawn as shaded ribbon strips.

The Phase 1 portrait scarf was a static bowl around the neck.  Here the
wrap is two asymmetric overlapping bands with a knot, and both tails are
real cloth: centreline chains with bend resistance, gravity droop, wind
gusts and collision against neck/chest/arms, so the tail streams, wraps
the torso or hangs in an S depending on the simulated weather -- never a
straight ribbon pasted on.
"""
from __future__ import annotations

import math

from core.color_pipeline import (KEY_LIGHT, RIM_LIGHT, SCARF, SCARF_DARK,
                                 clamp, mix, rgba, scale)
from core.renderer import bez, catmull, chain
from physics.cloth_solver import ClothSolver
from physics.verlet import make_chain
from rendering.materials import SCARF_MAT

FRONT_ANCHOR = (0.30, 2.20)     # knot on the key-light side of the chest
BACK_ANCHOR = (-0.36, 2.10)     # tucked end behind the far shoulder
TAIL_SEGMENTS = 13
TAIL_LENGTH = 1.38
BACK_LENGTH = 1.05


class Scarf:
    """Simulated scarf state: front tail chain + shorter back tail."""

    def __init__(self, wind, sway_fn=None, colliders_fn=None,
                 duration=2.6):
        # initial drape: front tail hangs down the chest with a soft S,
        # back tail hangs behind the far shoulder
        front_xy = []
        for i in range(TAIL_SEGMENTS + 1):
            f = i / TAIL_SEGMENTS
            front_xy.append((FRONT_ANCHOR[0] + 0.16 * math.sin(f * 2.4)
                             + 0.10 * f,
                             FRONT_ANCHOR[1] + TAIL_LENGTH * f))
        back_xy = []
        for i in range(10):
            f = i / 9
            back_xy.append((BACK_ANCHOR[0] - 0.22 * f
                            + 0.06 * math.sin(f * 3.0),
                            BACK_ANCHOR[1] + BACK_LENGTH * f))
        self.front_pts, front_cons = make_chain(
            front_xy, pinned=(0,), mass=0.55, radius=0.05, drag=0.982,
            bend=0.96, bend_stiffness=0.28)
        self.back_pts, back_cons = make_chain(
            back_xy, pinned=(0,), mass=0.55, radius=0.05, drag=0.982,
            bend=0.96, bend_stiffness=0.28)
        # tip points catch more wind than cloth pressed to the chest
        front_expo = [0.25 + 0.75 * (i / TAIL_SEGMENTS) ** 1.5
                      for i in range(TAIL_SEGMENTS + 1)]
        back_expo = [0.4 + 0.6 * i / 9 for i in range(10)]
        self._solvers = [
            ClothSolver(self.front_pts, front_cons, wind=wind,
                        gravity=3.4, exposure=front_expo,
                        extra_force=(-0.38, 0.0)),
            ClothSolver(self.back_pts, back_cons, wind=wind,
                        gravity=3.4, exposure=back_expo,
                        extra_force=(-0.22, 0.0)),
        ]
        self._simulate(sway_fn, colliders_fn, duration)

    def _simulate(self, sway_fn, colliders_fn, duration):
        steps = int(duration * 60)
        for i in range(steps):
            t = i / 60.0
            sway_x, bob_y = sway_fn(t) if sway_fn else (0.0, 0.0)
            self.front_pts[0].set_pin(FRONT_ANCHOR[0] + sway_x,
                                      FRONT_ANCHOR[1] + bob_y)
            self.back_pts[0].set_pin(BACK_ANCHOR[0] + sway_x,
                                     BACK_ANCHOR[1] + bob_y)
            cols = colliders_fn(t) if colliders_fn else ()
            for solver in self._solvers:
                solver.step(1.0 / 60.0, cols)

    @property
    def front(self):
        return [p.pos for p in self.front_pts]

    @property
    def back(self):
        return [p.pos for p in self.back_pts]


def _ribbon_edges(centreline, width_top, width_tip):
    """Offset a centreline into left/right ribbon edges with taper."""
    smooth = catmull(centreline, samples=5)
    left, right, centres = [], [], []
    n = len(smooth)
    for i, p in enumerate(smooth):
        q = smooth[min(i + 1, n - 1)]
        o = smooth[max(i - 1, 0)]
        tx, ty = q[0] - o[0], q[1] - o[1]
        norm = math.hypot(tx, ty) or 1e-9
        nx, ny = -ty / norm, tx / norm
        f = i / max(1, n - 1)
        half = (width_top + (width_tip - width_top) * f) / 2
        left.append((p[0] + nx * half, p[1] + ny * half))
        right.append((p[0] - nx * half, p[1] - ny * half))
        centres.append(p)
    return centres, left, right


def draw_tail(canvas, tr, centreline, width_top=0.34, width_tip=0.25,
              dark=0.0, seed=17):
    """One scarf tail: per-segment shading, fold creases, fringe."""
    centres, left, right = _ribbon_edges(centreline, width_top, width_tip)
    outline = left + right[::-1]
    mask = canvas.mask_of(tr, outline)
    # drop shadow on whatever is behind the tail
    shadow = [(x + 0.045, y + 0.06) for x, y in outline]
    canvas.soft_polygon(tr, shadow, rgba((3, 5, 10), 120), blur=7)
    # segment quads shaded by how the cloth surface faces the key light:
    # a segment running horizontally catches light on its top edge, a
    # vertical hanging segment is lit from the right
    step = 3
    for i in range(0, len(centres) - step, step):
        j = min(i + step, len(centres) - 1)
        tx = centres[j][0] - centres[i][0]
        ty = centres[j][1] - centres[i][1]
        norm = math.hypot(tx, ty) or 1e-9
        nx = -ty / norm                     # surface normal (screen)
        facing = clamp(0.25 + 0.75 * nx, -1.0, 1.0)
        base = scale(SCARF, 1.0 - dark)
        if facing >= 0:
            col = mix(base, mix(SCARF, KEY_LIGHT, 0.30), facing * 0.8)
        else:
            col = mix(base, SCARF_DARK, -facing * 0.85)
        quad = [left[i], left[j], right[j], right[i]]
        canvas.polygon(tr, quad, rgba(col))
    # painterly wool texture along the tail direction
    xs = [p[0] for p in outline]
    ys = [p[1] for p in outline]
    tail_angle = math.atan2(centres[-1][1] - centres[0][1],
                            centres[-1][0] - centres[0][0])
    SCARF_MAT.brush(canvas, tr, mask,
                    (min(xs), min(ys), max(xs), max(ys)),
                    angle=tail_angle, count=46, seed=seed)
    # longitudinal fold creases: one shadow valley, one lit ridge,
    # following the simulated centreline so folds move with the cloth
    for frac, col, alpha, w in ((-0.34, SCARF_DARK, 72, 0.013),
                                (0.30, mix(SCARF, (255, 170, 150), 0.55),
                                 70, 0.011),
                                (0.02, SCARF_DARK, 45, 0.009)):
        line = []
        for c, l, r in zip(centres, left, right):
            edge = l if frac < 0 else r
            f = abs(frac)
            line.append((c[0] + (edge[0] - c[0]) * f * 2 * 0.5,
                         c[1] + (edge[1] - c[1]) * f * 2 * 0.5))
        canvas.stroke(tr, line[::2], rgba(col, alpha), w)
    # edge definition: warm key edge, cool rim edge
    canvas.stroke(tr, right[::2], rgba(mix(SCARF, KEY_LIGHT, 0.45), 72),
                  0.011)
    canvas.stroke(tr, left[::2], rgba(mix(SCARF_DARK, RIM_LIGHT, 0.35), 56),
                  0.010)
    # fringe: strands continue the end tangent, spreading slightly
    end, prev = centres[-1], centres[-6]
    tx, ty = end[0] - prev[0], end[1] - prev[1]
    norm = math.hypot(tx, ty) or 1e-9
    tx, ty = tx / norm, ty / norm
    nx, ny = -ty, tx
    half = width_tip / 2
    for k in range(8):
        f = k / 7 - 0.5
        base = (end[0] + nx * half * 2 * f, end[1] + ny * half * 2 * f)
        spread = f * 0.55
        length = 0.13 + 0.035 * math.sin(k * 2.7)
        tip = (base[0] + (tx + nx * spread) * length,
               base[1] + (ty + ny * spread) * length)
        mid = ((base[0] + tip[0]) / 2 + nx * spread * 0.03,
               (base[1] + tip[1]) / 2 + ny * spread * 0.03)
        col = mix(SCARF, SCARF_DARK, 0.25 + 0.4 * abs(f))
        canvas.stroke(tr, [base, mid, tip], rgba(col, 235), 0.014)


def draw_wrap(canvas, tr, sway_x=0.0, bob_y=0.0):
    """Two asymmetric overlapping bands + knot (not the Phase 1 bowl).

    The upper band sits high under the jaw, the lower band crosses over
    it diagonally and disappears into the knot on the key-light side;
    the far end tucks down behind the collar.
    """
    def S(p):
        return (p[0] + sway_x, p[1] + bob_y)

    # cast shadow of the wrap onto the coat chest
    canvas.soft_polygon(tr, [S(p) for p in
                             [(-0.50, 2.18), (0.52, 2.14), (0.46, 2.52),
                              (-0.42, 2.56)]],
                        rgba((3, 5, 10), 105), blur=9)
    # bands as flattened ellipse rings: rounded ends, no pointed cusps
    def band(cx, cy, rx, ry, col):
        pts = [(cx + sway_x + rx * math.cos(i / 28 * math.tau),
                cy + bob_y + ry * math.sin(i / 28 * math.tau))
               for i in range(28)]
        canvas.polygon(tr, pts, rgba(col))
        return pts

    lower = band(-0.02, 2.27, 0.48, 0.140, scale(SCARF, 0.60))
    upper = band(0.0, 2.02, 0.44, 0.132, scale(SCARF, 0.92))
    mask = canvas.mask_of(tr, upper + lower)
    SCARF_MAT.brush(canvas, tr, mask,
                    (-0.55 + sway_x, 1.88 + bob_y,
                     0.55 + sway_x, 2.42 + bob_y),
                    angle=0.10, count=24, seed=23)
    # one soft separation shadow where the upper band overlaps the lower,
    # and a lit top rim under the jaw -- no crease grid (reads as tartan)
    canvas.stroke(tr, chain(bez(S((-0.42, 2.15)), S((-0.12, 2.24)),
                                S((0.22, 2.23)), S((0.44, 2.12)))),
                  rgba(SCARF_DARK, 95), 0.014)
    canvas.stroke(tr, chain(bez(S((-0.36, 1.96)), S((-0.10, 2.03)),
                                S((0.20, 2.03)), S((0.38, 1.98)))),
                  rgba(mix(SCARF, (255, 175, 150), 0.55), 130), 0.012)
    # knot: bunched cloth lump the front tail exits from
    knot = [S(p) for p in [(0.16, 2.06), (0.38, 2.02), (0.50, 2.16),
                           (0.46, 2.36), (0.28, 2.42), (0.15, 2.30)]]
    from core.renderer import chaikin
    canvas.polygon(tr, chaikin(knot, iterations=2),
                   rgba(scale(SCARF, 0.95)))
    canvas.stroke(tr, chain(bez(S((0.20, 2.10)), S((0.34, 2.16)),
                                S((0.40, 2.26)), S((0.34, 2.38)))),
                  rgba(SCARF_DARK, 150), 0.014)
    canvas.stroke(tr, chain(bez(S((0.24, 2.06)), S((0.38, 2.10)),
                                S((0.46, 2.20)), S((0.44, 2.30)))),
                  rgba(mix(SCARF, KEY_LIGHT, 0.40), 140), 0.011)
    # tucked far end dropping behind the collar
    tuck = [S(p) for p in [(-0.50, 2.10), (-0.40, 2.06), (-0.39, 2.30),
                           (-0.48, 2.36)]]
    canvas.polygon(tr, tuck, rgba(scale(SCARF, 0.55)))
