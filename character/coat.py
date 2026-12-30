"""Coat + full upper-body integration (Phase 3).

The coat skirt is a verlet cloth grid pinned at the belt line: wind,
gravity and walk sway move the hem, the fold curves ARE the grid
columns, and column shading follows grid curvature, so folds travel
with the cloth instead of being painted stripes.  The torso above the
belt is tailored geometry -- shoulders, chest, waist suppression,
lapels, storm flap, belt, buttons, pocket flaps -- lit by the same
amber key / cyan rim rig as the face and hands.

draw_character() integrates head (torso=False) + coat + scarf + hands
holding the envelope, in painter's order.
"""
from __future__ import annotations

import math

from character.face_rig import PRESETS, FaceRig
from character.hands import draw_envelope, draw_hand
from character.head import draw_head
from character.scarf import Scarf, draw_tail, draw_wrap
from core.color_pipeline import (COAT, COAT_DARK, KEY_LIGHT, RIM_LIGHT,
                                 SCARF_DARK, clamp, mix, rgba, scale)
from core.renderer import bez, catmull, chain, chaikin
from physics.cloth_solver import ClothSolver
from physics.collision import coat_colliders, scarf_colliders
from physics.verlet import make_grid
from physics.wind import WindField
from rendering.lighting import LightRig
from rendering.materials import COAT_MAT

LIGHT = LightRig()
LINING = (96, 30, 38)            # deep red coat lining
SHIRT = (214, 206, 192)
TIE = (110, 24, 36)
TROUSER = (30, 36, 52)
SHOE = (24, 18, 16)

# skirt grid rows: (y, half-width) from belt line to hem
SKIRT_ROWS = [(3.58, 0.68), (3.96, 0.76), (4.34, 0.84),
              (4.72, 0.90), (5.08, 0.95)]
SKIRT_COLS = 9


class Coat:
    """Simulated coat skirt + the body sway state it was simulated in."""

    def __init__(self, wind, walk_phase=None, duration=2.6):
        rows = []
        for y, half in SKIRT_ROWS:
            rows.append([(-half + 2 * half * c / (SKIRT_COLS - 1), y)
                         for c in range(SKIRT_COLS)])
        # shear must stay weak: stiff diagonals turn the grid into a
        # rigid truss pinned at the belt and wind cannot move the hem
        self.grid, cons = make_grid(rows, pinned_rows=(0,), mass=1.25,
                                    radius=0.03, drag=0.975, shear=0.02)
        self.anchors = list(rows[0])
        # hem corners and centre-front flap catch the most wind
        exposure = []
        for r in range(len(SKIRT_ROWS)):
            for c in range(SKIRT_COLS):
                edge = abs(c - (SKIRT_COLS - 1) / 2) / ((SKIRT_COLS - 1) / 2)
                exposure.append(0.25 + 0.75 * (r / (len(SKIRT_ROWS) - 1))
                                * (0.45 + 0.55 * edge))
        self.solver = ClothSolver(self.grid_flat(), cons, wind=wind,
                                  exposure=exposure, iterations=7)
        self.walk_phase = walk_phase
        self.sway_x = self.bob_y = 0.0
        self._simulate(wind, duration)

    def grid_flat(self):
        return [p for row in self.grid for p in row]

    def _body_at(self, t, duration):
        """Walk sway: hips roll side to side, body bobs twice per cycle.

        The simulation runs INTO the target phase so cloth lag is real:
        at t=duration the body is exactly at walk_phase.
        """
        if self.walk_phase is None:
            return 0.0, 0.0, 0.0
        phase = self.walk_phase - 1.8 * (1.0 - t / duration)
        return (0.055 * math.sin(phase),
                0.035 * abs(math.cos(phase)) - 0.018,
                phase)

    def _simulate(self, wind, duration):
        scarf_holder = {}

        def sway_fn(t):
            sway_x, bob_y, _ = self._body_at(t, duration)
            return sway_x, bob_y

        def colliders_fn(t):
            sway_x, bob_y, phase = self._body_at(t, duration)
            return scarf_colliders(sway_x, bob_y, phase)

        # scarf simulates alongside, sharing sway + colliders
        self.scarf = Scarf(wind, sway_fn=sway_fn,
                           colliders_fn=colliders_fn, duration=duration)
        steps = int(duration * 60)
        for i in range(steps):
            t = i / 60.0
            sway_x, bob_y, phase = self._body_at(t, duration)
            for point, (ax, ay) in zip(self.grid[0], self.anchors):
                # belt line rolls with the hips: one side lifts
                roll = 0.030 * math.sin(phase) * (ax / 0.68)
                point.set_pin(ax + sway_x, ay + bob_y + roll)
            # thigh collision only while walking: in front view the
            # skirt hangs IN FRONT of the legs, so static thigh capsules
            # act as rails that lock the grid columns and kill wind sway.
            # A swinging leg genuinely pushes the hem, so walk keeps it.
            cols = (coat_colliders(sway_x, bob_y, phase)
                    if self.walk_phase is not None else ())
            self.solver.step(1.0 / 60.0, cols)
        self.sway_x, self.bob_y, _ = self._body_at(duration, duration)

    @property
    def skirt(self):
        return [[p.pos for p in row] for row in self.grid]


# ---------------------------------------------------------------------------
# Body under the coat: trousers, shoes
# ---------------------------------------------------------------------------
def _legs(canvas, tr, coat):
    phase = coat.walk_phase or 0.0
    swing = math.sin(phase) if coat.walk_phase is not None else 0.0
    sway, bob = coat.sway_x, coat.bob_y
    for side, sign in ((-1, 1), (1, -1)):
        hip = (side * 0.30 + sway, 4.55 + bob)
        knee = (side * 0.32 + sway + sign * 0.20 * swing, 5.35 + bob)
        ankle = (side * 0.34 + sway + sign * 0.38 * swing,
                 6.02 + bob - (0.10 if sign * swing > 0.4 else 0.0))
        leg = [hip, knee, ankle]
        # tapered trouser tube
        left, right = [], []
        widths = (0.235, 0.185, 0.135)
        for i, p in enumerate(leg):
            q = leg[min(i + 1, 2)]
            o = leg[max(i - 1, 0)]
            tx, ty = q[0] - o[0], q[1] - o[1]
            n = math.hypot(tx, ty) or 1e-9
            nx, ny = -ty / n, tx / n
            left.append((p[0] + nx * widths[i], p[1] + ny * widths[i]))
            right.append((p[0] - nx * widths[i], p[1] - ny * widths[i]))
        outline = catmull(left, samples=6) + catmull(right[::-1], samples=6)
        canvas.polygon(tr, outline,
                       LIGHT.plane(TROUSER, 0.25 if side > 0 else -0.35))
        # crease line down the front of the trouser
        canvas.stroke(tr, catmull(leg, samples=6),
                      rgba(scale(TROUSER, 1.7), 110), 0.012)
        # shoe: toe pointing screen-right-ish, heel block, sole highlight
        ax, ay = ankle
        shoe = [(ax - 0.13, ay), (ax + 0.10, ay - 0.02),
                (ax + 0.34, ay + 0.10), (ax + 0.38, ay + 0.17),
                (ax + 0.10, ay + 0.19), (ax - 0.02, ay + 0.15),
                (ax - 0.13, ay + 0.18)]
        canvas.polygon(tr, chaikin(shoe, iterations=2), rgba(SHOE))
        canvas.stroke(tr, [(ax - 0.12, ay + 0.185), (ax + 0.37, ay + 0.175)],
                      rgba(mix(SHOE, KEY_LIGHT, 0.35), 160), 0.014)


# ---------------------------------------------------------------------------
# Sleeves
# ---------------------------------------------------------------------------
def _sleeve(canvas, tr, points, widths, side):
    left, right = [], []
    for i, p in enumerate(points):
        q = points[min(i + 1, len(points) - 1)]
        o = points[max(i - 1, 0)]
        tx, ty = q[0] - o[0], q[1] - o[1]
        n = math.hypot(tx, ty) or 1e-9
        nx, ny = -ty / n, tx / n
        left.append((p[0] + nx * widths[i], p[1] + ny * widths[i]))
        right.append((p[0] - nx * widths[i], p[1] - ny * widths[i]))
    outline = catmull(left, samples=7) + catmull(right[::-1], samples=7)
    mask = canvas.mask_of(tr, outline)
    # rounded shoulder cap so the sleeve top is not a flat cut
    canvas.ellipse(tr, points[0], widths[0], widths[0] * 0.92,
                   fill=LIGHT.plane(COAT, 0.30 if side > 0 else -0.30))
    canvas.polygon(tr, outline,
                   LIGHT.plane(COAT, 0.30 if side > 0 else -0.30))
    # form shadow on the underside, key/rim on the outer edge
    inner = right if side > 0 else left
    outer = left if side > 0 else right
    canvas.soft_polygon(tr, catmull(inner, samples=7)
                        + catmull(points[::-1], samples=7),
                        rgba(COAT_DARK, 130), blur=8, mask=mask)
    xs = [p[0] for p in outline]
    ys = [p[1] for p in outline]
    COAT_MAT.brush(canvas, tr, mask,
                   (min(xs), min(ys), max(xs), max(ys)),
                   angle=1.25, count=42, seed=31 + side)
    # elbow crease folds: short curves across the joint
    elbow = points[1]
    for k, off in enumerate((-0.10, 0.0, 0.10)):
        canvas.stroke(tr, chain(bez(
            (elbow[0] - side * 0.16, elbow[1] + off - 0.06),
            (elbow[0] - side * 0.02, elbow[1] + off + 0.05),
            (elbow[0] + side * 0.10, elbow[1] + off + 0.04),
            (elbow[0] + side * 0.17, elbow[1] + off - 0.04))),
            rgba(COAT_DARK, 130 - k * 25), 0.014)
    # cuff band + strap
    wrist, before = points[-1], points[-2]
    tx, ty = wrist[0] - before[0], wrist[1] - before[1]
    n = math.hypot(tx, ty) or 1e-9
    tx, ty = tx / n, ty / n
    nx, ny = -ty, tx
    w = widths[-1] + 0.015
    cuff = [(wrist[0] - tx * 0.16 + nx * w, wrist[1] - ty * 0.16 + ny * w),
            (wrist[0] + tx * 0.03 + nx * w, wrist[1] + ty * 0.03 + ny * w),
            (wrist[0] + tx * 0.03 - nx * w, wrist[1] + ty * 0.03 - ny * w),
            (wrist[0] - tx * 0.16 - nx * w, wrist[1] - ty * 0.16 - ny * w)]
    canvas.polygon(tr, cuff, LIGHT.plane(scale(COAT, 0.82),
                                         0.35 if side > 0 else -0.2))
    canvas.stroke(tr, [cuff[0], cuff[3]], rgba(COAT_DARK, 170), 0.014)
    # outer rim light
    rim_col = KEY_LIGHT if side > 0 else RIM_LIGHT
    canvas.stroke(tr, catmull(outer, samples=7),
                  rgba(mix(COAT, rim_col, 0.45), 62), 0.009)
    return wrist


# ---------------------------------------------------------------------------
# Coat body
# ---------------------------------------------------------------------------
def _smooth_hem(hem):
    """Visual hem row with y smoothed: a thigh-pushed centre point
    otherwise dips below its neighbours and catmull loops under it."""
    out = []
    for i, p in enumerate(hem):
        ys = [hem[max(0, i - 1)][1], p[1], hem[min(len(hem) - 1, i + 1)][1]]
        out.append((p[0], sum(ys) / 3))
    return out


def _coat_outline(coat):
    """Silhouette: tailored torso flowing into the simulated skirt."""
    sway, bob = coat.sway_x, coat.bob_y
    skirt = coat.skirt
    left_side = [row[0] for row in skirt]          # belt -> hem, left edge
    hem = _smooth_hem(skirt[-1])
    right_side = [row[-1] for row in reversed(skirt)]
    torso_left = chain(
        bez((-0.34 + sway, 2.14 + bob), (-0.72 + sway, 2.16 + bob),
            (-0.92 + sway, 2.34 + bob), (-0.90 + sway, 2.66 + bob)),
        bez((-0.90 + sway, 2.66 + bob), (-0.86 + sway, 3.05 + bob),
            (-0.74 + sway, 3.34 + bob), left_side[0]))
    torso_right = chain(
        bez(right_side[-1], (0.74 + sway, 3.34 + bob),
            (0.86 + sway, 3.05 + bob), (0.90 + sway, 2.66 + bob)),
        bez((0.90 + sway, 2.66 + bob), (0.92 + sway, 2.34 + bob),
            (0.72 + sway, 2.16 + bob), (0.36 + sway, 2.14 + bob)))
    neckline = chain(bez((0.36 + sway, 2.14 + bob),
                         (0.16 + sway, 2.30 + bob),
                         (-0.14 + sway, 2.30 + bob),
                         (-0.34 + sway, 2.14 + bob)))
    outline = (torso_left + catmull(left_side, samples=6)[1:]
               + catmull(hem, samples=5)[1:]
               + catmull(right_side, samples=6)[1:]
               + torso_right[1:] + neckline[1:])
    return outline


def _draw_coat_body(canvas, tr, coat):
    sway, bob = coat.sway_x, coat.bob_y
    skirt = coat.skirt
    outline = _coat_outline(coat)
    mask = canvas.mask_of(tr, outline)
    canvas.polygon(tr, outline, LIGHT.plane(COAT, 0.02))
    # big form planes: shadow side left, key side right, chest swell,
    # waist suppression shadow, skirt falloff toward the hem
    canvas.soft_polygon(tr, [(-1.0 + sway, 2.1 + bob), (-0.18 + sway, 2.2 + bob),
                             (-0.30 + sway, 3.6 + bob), (-0.55 + sway, 5.2 + bob),
                             (-1.05 + sway, 5.2 + bob)],
                        rgba(COAT_DARK, 150), blur=16, mask=mask)
    canvas.soft_polygon(tr, [(0.30 + sway, 2.2 + bob), (0.95 + sway, 2.3 + bob),
                             (0.92 + sway, 3.6 + bob), (0.75 + sway, 5.2 + bob),
                             (0.25 + sway, 5.2 + bob)],
                        rgba(mix(COAT, KEY_LIGHT, 0.20), 105), blur=16,
                        mask=mask)
    canvas.soft_polygon(tr, [(-0.85 + sway, 4.55 + bob), (0.85 + sway, 4.55 + bob),
                             (0.98 + sway, 5.25 + bob), (-0.98 + sway, 5.25 + bob)],
                        rgba(COAT_DARK, 95), blur=14, mask=mask)
    # skirt fold shading: each cloth column pair shaded by how much the
    # column bends sideways -- folds are simulation, not decoration
    for c in range(SKIRT_COLS - 1):
        col_a = [row[c] for row in skirt]
        col_b = [row[c + 1] for row in skirt]
        bend = (col_a[-1][0] - col_a[0][0]) + (col_b[-1][0] - col_b[0][0])
        # columns leaning toward key light brighten, away darken;
        # alternating base value keeps still-air folds readable
        alt = 0.10 if c % 2 == 0 else -0.10
        facing = clamp(alt + bend * 0.55, -0.8, 0.8)
        if abs(facing) < 0.04:
            continue
        strip = catmull(col_a, samples=6) + catmull(col_b[::-1], samples=6)
        col = (mix(COAT, KEY_LIGHT, 0.20) if facing > 0 else COAT_DARK)
        canvas.soft_polygon(tr, strip, rgba(col, int(120 * abs(facing))),
                            blur=7, mask=mask)
    # fold crease lines along the most-bent columns
    for c in range(1, SKIRT_COLS - 1):
        column = [row[c] for row in skirt]
        lean = abs(column[-1][0] - column[0][0])
        alpha = int(clamp(28 + lean * 170, 28, 95))
        canvas.stroke(tr, catmull(column, samples=7),
                      rgba(COAT_DARK, alpha), 0.015)
        pass  # highlight line removed: read as wire on dark wool
    # painterly wool: vertical strokes following the coat's fall
    # zone-directed wool: chest strokes lean with the torso, skirt
    # strokes run vertical with the cloth fall (one angle = streaks)
    COAT_MAT.brush(canvas, tr, mask,
                   (-1.0 + sway, 2.15 + bob, 1.0 + sway, 3.60 + bob),
                   angle=1.22, count=64, seed=41)
    COAT_MAT.brush(canvas, tr, mask,
                   (-1.0 + sway, 3.55 + bob, 1.0 + sway, 5.15 + bob),
                   angle=1.48, count=96, seed=43)
    # front opening below the belt + lining glimpse: the opening edge
    # follows the simulated centre column, lining shows inside it
    centre = [row[SKIRT_COLS // 2] for row in skirt]
    opening_top = (centre[0][0], centre[0][1] + 0.10)
    for sign in (1,):
        lining = [(centre[2][0], centre[2][1])]
        for p in centre[2:]:
            lining.append((p[0] + sign * 0.06, p[1]))
        lining.append((centre[-1][0] + 0.01, centre[-1][1] - 0.03))
        canvas.polygon(tr, catmull(lining, samples=6),
                       rgba(scale(LINING, 0.62)))
        edge = [(p[0] + sign * 0.06, p[1]) for p in centre[2:]]
        canvas.stroke(tr, catmull(edge, samples=7),
                      rgba(mix(COAT, KEY_LIGHT if sign > 0 else RIM_LIGHT,
                               0.35), 120), 0.012)
    canvas.stroke(tr, catmull(centre[:-1]
                              + [(centre[-1][0], centre[-1][1] - 0.04)],
                              samples=7),
                  rgba((4, 6, 11), 170), 0.015)
    # hem edge light along the simulated hem row
    canvas.stroke(tr, catmull(_smooth_hem(skirt[-1]), samples=5),
                  rgba(mix(COAT, KEY_LIGHT, 0.30), 85), 0.011)
    return mask


def _draw_tailoring(canvas, tr, coat):
    sway, bob = coat.sway_x, coat.bob_y

    def S(x, y):
        return (x + sway, y + bob)

    # shirt V + tie (under the lapels)
    shirt = [S(-0.21, 2.16), S(0.23, 2.16), S(0.03, 3.12)]
    canvas.polygon(tr, shirt, rgba(SHIRT))
    canvas.soft_polygon(tr, [S(-0.21, 2.16), S(-0.02, 2.16), S(0.03, 3.12)],
                        rgba(mix(SHIRT, COAT_DARK, 0.45), 130), blur=6)
    tie = [S(-0.055, 2.20), S(0.075, 2.20), S(0.055, 2.42),
           S(0.085, 2.95), S(0.015, 3.10), S(-0.045, 2.95), S(-0.035, 2.42)]
    canvas.polygon(tr, tie, rgba(TIE))
    canvas.polygon(tr, [S(-0.065, 2.16), S(0.085, 2.16), S(0.06, 2.34),
                        S(-0.04, 2.34)], rgba(scale(TIE, 1.18)))
    canvas.stroke(tr, [S(0.02, 2.40), S(0.03, 2.95)],
                  rgba(mix(TIE, KEY_LIGHT, 0.35), 120), 0.012)
    # lapels: folded-back fronts with a lit roll edge
    for side in (-1, 1):
        lapel = [S(side * 0.20, 2.14), S(side * 0.52, 2.30),
                 S(side * 0.46, 2.52), S(side * 0.30, 2.86),
                 S(side * 0.05, 3.14), S(side * 0.10, 2.62),
                 S(side * 0.16, 2.34)]
        canvas.polygon(tr, chaikin(lapel, iterations=2),
                       LIGHT.plane(scale(COAT, 1.12),
                                   0.42 if side > 0 else -0.18))
        roll = chain(bez(S(side * 0.20, 2.16), S(side * 0.17, 2.45),
                         S(side * 0.11, 2.80), S(side * 0.05, 3.12)))
        canvas.stroke(tr, roll,
                      rgba(mix(COAT, KEY_LIGHT if side > 0 else RIM_LIGHT,
                               0.38), 82), 0.011)
        notch = [S(side * 0.52, 2.30), S(side * 0.34, 2.42),
                 S(side * 0.46, 2.52)]
        canvas.polygon(tr, notch, rgba(COAT_DARK, 160))
    # collar band behind the jaw, points down to the lapels
    collar = chain(
        bez(S(-0.42, 2.28), S(-0.40, 2.02), S(-0.12, 1.94), S(0.05, 1.96)),
        bez(S(0.05, 1.96), S(0.30, 1.94), S(0.46, 2.04), S(0.46, 2.30)),
        bez(S(0.46, 2.30), S(0.22, 2.18), S(-0.20, 2.18), S(-0.42, 2.28)))
    canvas.polygon(tr, collar, LIGHT.plane(scale(COAT, 0.78), 0.15))
    # storm flap over the key-side chest + epaulettes
    flap = [S(0.10, 2.52), S(0.72, 2.62), S(0.78, 3.02), S(0.16, 3.18)]
    canvas.polygon(tr, chaikin(flap, iterations=2),
                   LIGHT.plane(scale(COAT, 1.06), 0.34))
    canvas.stroke(tr, [S(0.16, 3.18), S(0.78, 3.02)],
                  rgba(COAT_DARK, 150), 0.014)
    for side in (-1, 1):
        ep = [S(side * 0.50, 2.26), S(side * 0.82, 2.38),
              S(side * 0.83, 2.48), S(side * 0.52, 2.38)]
        canvas.polygon(tr, ep, LIGHT.plane(scale(COAT, 1.10),
                                           0.4 if side > 0 else -0.15))
        canvas.ellipse(tr, S(side * 0.60, 2.33), 0.035, 0.035,
                       fill=rgba(mix(COAT, KEY_LIGHT, 0.55)))
    # double-breasted buttons (two columns, key-side column lit)
    for bx in (-0.27, 0.27):
        for by in (2.92, 3.24):
            canvas.ellipse(tr, S(bx, by + 0.012), 0.045, 0.045,
                           fill=rgba((5, 8, 14), 170))
            canvas.ellipse(tr, S(bx, by), 0.042, 0.042,
                           fill=rgba(mix(COAT_DARK, KEY_LIGHT,
                                         0.45 if bx > 0 else 0.18)))
            canvas.ellipse(tr, S(bx - 0.014, by - 0.014), 0.013, 0.013,
                           fill=rgba((255, 230, 190), 200))
    # belt: band following the waist roll, buckle, loops, hanging end
    roll = 0.030 * math.sin(coat.walk_phase or 0.0)
    belt_top = chain(bez(S(-0.70, 3.46 - roll), S(-0.30, 3.40),
                         S(0.32, 3.40), S(0.70, 3.46 + roll)))
    belt_bot = chain(bez(S(0.70, 3.68 + roll), S(0.32, 3.62),
                         S(-0.30, 3.62), S(-0.70, 3.68 - roll)))
    canvas.polygon(tr, belt_top + belt_bot,
                   LIGHT.plane(scale(COAT, 0.80), 0.10))
    canvas.stroke(tr, belt_top, rgba(mix(COAT, KEY_LIGHT, 0.40), 130),
                  0.013)
    canvas.stroke(tr, belt_bot, rgba(COAT_DARK, 180), 0.015)
    for lx in (-0.52, -0.18, 0.20, 0.54):
        canvas.polygon(tr, [S(lx - 0.035, 3.42), S(lx + 0.035, 3.42),
                            S(lx + 0.035, 3.66), S(lx - 0.035, 3.66)],
                       rgba(scale(COAT, 0.66)))
    buckle = [S(-0.085, 3.44), S(0.105, 3.44), S(0.105, 3.62), S(-0.085, 3.62)]
    canvas.polygon(tr, buckle, rgba(mix((120, 96, 60), KEY_LIGHT, 0.35)))
    canvas.polygon(tr, [S(-0.045, 3.475), S(0.065, 3.475), S(0.065, 3.585),
                        S(-0.045, 3.585)], rgba(scale(COAT, 0.55)))
    canvas.stroke(tr, [S(0.01, 3.475), S(0.01, 3.585)],
                  rgba(mix((120, 96, 60), KEY_LIGHT, 0.5), 220), 0.016)
    # belt end hanging past the buckle, following skirt sway
    hem_cx = coat.skirt[-1][SKIRT_COLS // 2][0]
    hang = [S(0.13, 3.60), S(0.24, 3.60),
            (0.26 + sway + (hem_cx - sway) * 0.25, 4.08 + bob),
            (0.15 + sway + (hem_cx - sway) * 0.25, 4.14 + bob)]
    canvas.polygon(tr, chaikin(hang, iterations=2),
                   LIGHT.plane(scale(COAT, 0.74), 0.22))
    # pocket flaps at the hips, angled welt + stitching
    for side in (-1, 1):
        px, py = side * 0.52, 4.06
        flap = [S(px - side * 0.24, py - 0.05), S(px + side * 0.24, py + 0.03),
                S(px + side * 0.22, py + 0.24), S(px - side * 0.22, py + 0.16)]
        canvas.polygon(tr, chaikin(flap, iterations=2),
                       LIGHT.plane(scale(COAT, 1.05),
                                   0.36 if side > 0 else -0.12))
        canvas.stroke(tr, [flap[0], flap[1]],
                      rgba(mix(COAT, KEY_LIGHT if side > 0 else RIM_LIGHT,
                               0.40), 140), 0.013)
        canvas.stroke(tr, [flap[3], flap[2]], rgba(COAT_DARK, 160), 0.013)
        # stitch dashes under the flap
        for k in range(6):
            f = k / 5
            x = px - side * 0.20 + side * 0.40 * f
            y = py + 0.20 + 0.07 * f * (1 if side > 0 else 1)
            canvas.stroke(tr, [S(x, y), S(x + side * 0.045, y + 0.008)],
                          rgba((168, 146, 112), 95), 0.009)


# ---------------------------------------------------------------------------
# Full character integration
# ---------------------------------------------------------------------------
def simulate_character(wind=None, walk_phase=None, duration=2.6):
    """Run coat + scarf cloth together; returns the Coat state object."""
    return Coat(wind or WindField.calm(), walk_phase=walk_phase,
                duration=duration)


def draw_character(canvas, tr, coat, yaw=0.55, expression="determined",
                   envelope=True):
    sway, bob = coat.sway_x, coat.bob_y
    phase = coat.walk_phase or 0.0
    arm_swing = math.sin(phase) if coat.walk_phase is not None else 0.0

    _legs(canvas, tr, coat)
    # back scarf tail behind the coat, darker (in the body's shadow)
    draw_tail(canvas, tr, coat.scarf.back, width_top=0.30, width_tip=0.22,
              dark=0.38, seed=29)
    # head with neck only; coat + scarf wrap own the torso dressing.
    # Head is shifted by body sway via a translated transform.
    from core.renderer import Transform
    head_tr = Transform(cx=tr.cx + sway * tr.scale,
                        top=tr.top + bob * tr.scale,
                        scale=tr.scale, ss=tr.ss)
    draw_head(canvas, head_tr,
              FaceRig(yaw=yaw, expression=PRESETS[expression]),
              hat=True, torso=False)
    _draw_coat_body(canvas, tr, coat)
    # skirt-edge rim only, under the arms/envelope: a rim line along the
    # torso edge crosses the sleeves and reads as a glowing cable
    skirt = coat.skirt
    LIGHT.rim(canvas, tr, [row[0] for row in skirt[2:]], side="rim",
              width=0.007, alpha=42)
    LIGHT.rim(canvas, tr, [row[-1] for row in skirt[2:]], side="key",
              width=0.007, alpha=36)

    def px(p):
        return (tr.cx + p[0] * tr.scale, tr.top + p[1] * tr.scale)

    # left hand into the hip pocket: drawn before tailoring so the
    # pocket flap covers the fingertips; coat sleeve (below) is the
    # forearm, so the hand rig's own forearm is suppressed
    pocket_mouth = (-0.58 + sway + 0.10 * arm_swing, 4.02 + bob)
    draw_hand(canvas, px((pocket_mouth[0], pocket_mouth[1] - 0.30)),
              0.28 * tr.scale, rotation=174, pose="pocket", view="back",
              handedness="left", sleeve=False, forearm=False)
    _draw_tailoring(canvas, tr, coat)

    # arms: left sleeve reaches the pocket wrist; right elbow drops low
    # and the forearm rises to the grip, so fingers-up over the envelope
    # connects anatomically instead of floating
    left_arm = [(-0.72 + sway, 2.28 + bob),
                (-0.97 + sway + 0.08 * arm_swing, 3.20 + bob),
                (pocket_mouth[0] - 0.06, pocket_mouth[1] - 0.16)]
    right_arm = [(0.72 + sway, 2.28 + bob),
                 (1.08 + sway - 0.08 * arm_swing, 3.84 + bob),
                 (0.90 + sway - 0.12 * arm_swing, 3.96 + bob)]
    _sleeve(canvas, tr, left_arm, (0.160, 0.155, 0.135), side=-1)
    right_wrist = _sleeve(canvas, tr, right_arm, (0.160, 0.155, 0.135),
                          side=1)

    # scarf wrap + front tail over the chest (tail may cross the coat
    # when wind blows; collision already kept it out of the torso)
    draw_wrap(canvas, tr, sway_x=sway, bob_y=bob)
    draw_tail(canvas, tr, coat.scarf.front, seed=17)

    if envelope:
        # envelope sits ABOVE the wrist: fingers hook over its top edge
        # (hand-hero geometry: centre ~0.55 palm-lengths above wrist)
        env_centre = (right_wrist[0] + 0.22, right_wrist[1] - 0.16)
        hand_origin = px(right_wrist)
        draw_hand(canvas, hand_origin, 0.40 * tr.scale, rotation=-8,
                  pose="grip_envelope", view="back", sleeve=False,
                  forearm=False, layer="behind")
        draw_envelope(canvas, px(env_centre), 0.88 * tr.scale,
                      rotation=-8)
        draw_hand(canvas, hand_origin, 0.40 * tr.scale, rotation=-8,
                  pose="grip_envelope", view="back", sleeve=False,
                  forearm=False, layer="front")
