"""Full-body renderer (Phase 5): profile / three-quarter walk figure.

Draws the detective at true full-body proportion (~7.3 heads, see
character/skeleton.py) from a posed skeleton: far limbs in shadow,
verlet scarf tail streaming behind, coat torso tailored around the
pose with a simulated skirt grid for the hem, near arm carrying the
envelope with a profile grip (fingers wrapped over the letter's edge,
segmented with nails), and the Phase 1 head rig pasted from a cached
sprite at head-unit scale -- same long tapered face, no bobblehead.

Painterly treatment is frame-stable: brush anchors live in body space
and move with the figure, so strokes do not flicker between frames.
No masked full-canvas blur passes in the per-frame path; form comes
from plane shading, rim/key edges and the Phase 4 scene finish.
"""
from __future__ import annotations

import math
import random
from dataclasses import replace

from PIL import Image, ImageDraw

from animation.envelope_action import ENVELOPE_H, ENVELOPE_W, POCKET
from character.face_rig import PRESETS, FaceRig
from character.head import draw_head
from character.skeleton import (FOREARM, HEAD_RIG_SCALE, UPPER_ARM, clamp,
                                lerp, two_bone_ik)
from core.color_pipeline import (COAT, COAT_DARK, KEY_LIGHT, RIM_LIGHT,
                                 SCARF, SCARF_DARK, SKIN, SKIN_DEEP,
                                 SKIN_HIGH, SKIN_LIGHT, SKIN_SHADOW, mix,
                                 rgba, scale)
from core.renderer import Canvas, Transform, catmull, chaikin
from physics.cloth_solver import ClothSolver
from physics.verlet import make_chain, make_grid
from physics.wind import WindField
from rendering.painterly import broken_edge_strokes

TROUSER = (30, 36, 52)
SHOE = (26, 19, 16)
LINING = (96, 30, 38)
SHIRT = (214, 206, 192)
TIE = (110, 24, 36)
PAPER = (242, 230, 204)


# ---------------------------------------------------------------------------
# Cloth state carried across frames: scarf tail + coat skirt grid
# ---------------------------------------------------------------------------
class WalkCloth:
    """Verlet scarf tail + coat skirt, stepped with the walk.

    Anchors follow the pose (neck, belt line); free points lag,
    overshoot and settle -- follow-through, not keyframed sway.
    Walking into still air gives a relative headwind, so the scarf
    streams backward and the hem drags behind the stride.
    """

    def __init__(self):
        tail = [(-0.12 - 0.115 * i, 1.62 + 0.085 * i - 0.012 * i * i)
                for i in range(12)]
        self.scarf_pts, cons = make_chain(
            tail, pinned=(0,), mass=0.5, radius=0.05, drag=0.984,
            bend=0.96, bend_stiffness=0.30)
        expo = [0.3 + 0.7 * (i / 11) ** 1.4 for i in range(12)]
        self.scarf_solver = ClothSolver(
            self.scarf_pts, cons, wind=WindField.calm(), gravity=3.1,
            exposure=expo, extra_force=(-2.05, 0.0), iterations=6)
        rows = []
        for r in range(4):
            y = 3.30 + 0.58 * r
            half_back = 0.54 + 0.055 * r
            half_front = 0.50 + 0.05 * r
            rows.append([(lerp(-half_back, half_front, c / 4), y)
                         for c in range(5)])
        self.grid, gcons = make_grid(rows, pinned_rows=(0,), mass=1.3,
                                     radius=0.03, drag=0.978, shear=0.03)
        self.anchors = list(rows[0])
        gexpo = [0.2 + 0.8 * (r / 3) for r in range(4) for _ in range(5)]
        self.coat_solver = ClothSolver(
            [p for row in self.grid for p in row], gcons,
            wind=WindField.calm(), gravity=5.0, exposure=gexpo,
            extra_force=(-0.55, 0.0), iterations=6)
        self.time = 0.0

    @property
    def scarf(self):
        return [p.pos for p in self.scarf_pts]

    @property
    def skirt(self):
        return [[p.pos for p in row] for row in self.grid]

    def step(self, dt, pose, speed=1.0):
        """Advance cloth dt seconds against the current pose.
        speed scales the walking headwind (0 when standing)."""
        sub = 2
        h = dt / sub
        self.scarf_solver.extra_force = (-2.05 * speed, 0.0)
        self.coat_solver.extra_force = (-0.55 * speed, 0.0)
        for _ in range(sub):
            anchor = (pose.neck[0] - 0.14, pose.neck[1] + 0.16)
            self.scarf_pts[0].set_pin(*anchor)
            for point, (ax, ay) in zip(self.grid[0], self.anchors):
                point.set_pin(ax + pose.hip[0] + pose.torso_lean * 0.4,
                              ay + pose.bob + pose.hip_roll * ax * 0.5)
            self.scarf_solver.step(h)
            self.coat_solver.step(h)
            self._collide(pose)
            self.time += h

    def _collide(self, pose):
        # scarf tail stays behind/outside the torso mass
        for p in self.scarf_pts[2:]:
            if p.y < 3.75:
                # torso ellipse centred (0, 2.65) rx .50 ry 1.15
                ex = (p.x - pose.hip[0]) / 0.50
                ey = (p.y - 2.65 - pose.bob) / 1.15
                d2 = ex * ex + ey * ey
                if d2 < 1.0:
                    p.x = pose.hip[0] - 0.50 * math.sqrt(max(1 - ey * ey, 0.0)) - 0.03
        # coat skirt pushed by the swinging thighs (gentle: a hard
        # push flings the hem out sideways like a flag)
        for leg, radius in ((pose.leg_near, 0.155), (pose.leg_far, 0.125)):
            a, b = leg.root, leg.mid
            abx, aby = b[0] - a[0], b[1] - a[1]
            denom = abx * abx + aby * aby or 1e-9
            for row in self.grid[1:]:
                for p in row:
                    t = clamp(((p.x - a[0]) * abx + (p.y - a[1]) * aby)
                              / denom, 0.0, 1.0)
                    cx, cy = a[0] + abx * t, a[1] + aby * t
                    dx, dy = p.x - cx, p.y - cy
                    d = math.hypot(dx, dy)
                    if 1e-6 < d < radius:
                        p.x = cx + dx / d * radius
                        p.y = cy + dy / d * radius
        # hem stays a hem: clamp cloth travel around its anchor column
        for r, row in enumerate(self.grid):
            for c, p in enumerate(row):
                ax = self.anchors[c][0] + pose.hip[0]
                p.x = clamp(p.x, ax - 0.30 - 0.05 * r, ax + 0.30 + 0.05 * r)
                p.y = clamp(p.y, 3.30 + 0.58 * r - 0.16,
                            3.30 + 0.58 * r + 0.20)

    def warm_up(self, pose_fn, seconds=1.4):
        """Simulate into a pose so sheets show settled cloth lag."""
        steps = int(seconds * 60)
        for i in range(steps):
            f = i / steps
            self.step(1 / 60, pose_fn(f), speed=1.0)


# ---------------------------------------------------------------------------
# Head sprite cache (Phase 1 rig at head-unit scale)
# ---------------------------------------------------------------------------
_SPRITE_CACHE = {}
_ROT_CACHE = {}
_SPRITE_W, _SPRITE_H = 560, 680
_SPRITE_SCALE = 250.0          # px per face-rig unit in the sprite
_SPRITE_CX, _SPRITE_TOP = 280.0, 150.0


def _finish_alpha(canvas):
    import numpy as np
    a = np.asarray(canvas.img).astype(np.float32)
    alpha = a[..., 3:4] / 255.0
    prem = np.concatenate([a[..., :3] * alpha, a[..., 3:4]], axis=2)
    small = Image.fromarray(np.clip(prem, 0, 255).astype("uint8"), "RGBA")
    small = small.resize((canvas.w, canvas.h), Image.LANCZOS)
    b = np.asarray(small).astype(np.float32)
    al = np.maximum(b[..., 3:4] / 255.0, 1e-4)
    rgb = np.where(b[..., 3:4] > 2, b[..., :3] / al, 0)
    out = np.concatenate([np.clip(rgb, 0, 255), b[..., 3:4]], axis=2)
    return Image.fromarray(out.astype("uint8"), "RGBA")


def head_sprite(yaw, blink=0.0, gaze_down=0.0, expression="determined"):
    key = (round(yaw / 0.05), round(blink * 2), round(gaze_down * 2),
           expression)
    if key in _SPRITE_CACHE:
        return _SPRITE_CACHE[key]
    canvas = Canvas(_SPRITE_W, _SPRITE_H, ss=2, bg=(0, 0, 0, 0))
    tr = Transform(cx=_SPRITE_CX, top=_SPRITE_TOP, scale=_SPRITE_SCALE, ss=2)
    base = PRESETS.get(expression, PRESETS["determined"])
    expr = replace(base,
                   lid_open=base.lid_open * (1 - 0.92 * clamp(blink, 0, 1)),
                   gaze_y=base.gaze_y + 0.45 * gaze_down,
                   gaze_x=base.gaze_x - 0.20 * gaze_down)
    draw_head(canvas, tr, FaceRig(yaw=yaw, expression=expr),
              hat=True, torso=False)
    sprite = _finish_alpha(canvas)
    _SPRITE_CACHE[key] = sprite
    return sprite


def _paste_head(canvas, tr, pose, head):
    sprite = head_sprite(head.yaw, head.blink, head.gaze_down,
                         getattr(head, "expression", "determined"))
    # face-rig unit -> device px: body scale * HEAD_RIG_SCALE * ss.
    # Phase 6: 1.16 (was 1.07); v6.1: 1.21 -- crown anchor fixed, so
    # the chin drops toward the scarf and the visible neck shortens;
    # with the bigger hair mass/ear the head reads as mass, not egg.
    unit_px = tr.scale * HEAD_RIG_SCALE * tr.ss * 1.21
    factor = unit_px / _SPRITE_SCALE
    w = max(8, int(_SPRITE_W * factor))
    h = max(8, int(_SPRITE_H * factor))
    img = sprite.resize((w, h), Image.LANCZOS)
    # crown anchor inside the sprite (rig crown y=-0.02, x=cx)
    anchor = (_SPRITE_CX * factor, (_SPRITE_TOP - 0.02 * _SPRITE_SCALE) * factor)
    if abs(head.pitch_deg) > 0.4:
        # quantised pitch + cache: rotating the padded sprite every
        # frame was a measurable film-render cost
        pitch_q = round(head.pitch_deg / 2.0) * 2.0
        key = (round(head.yaw / 0.05), round(head.blink * 2),
               round(head.gaze_down * 2),
               getattr(head, "expression", "determined"),
               pitch_q, w, h)
        cached = _ROT_CACHE.get(key)
        pad = int(0.18 * max(w, h))
        if cached is None:
            padded = Image.new("RGBA", (w + 2 * pad, h + 2 * pad),
                               (0, 0, 0, 0))
            padded.alpha_composite(img, (pad, pad))
            centre = (anchor[0] + pad, anchor[1] + pad + 0.30 * h)
            img = padded.rotate(-pitch_q, resample=Image.BICUBIC,
                                center=centre)
            if len(_ROT_CACHE) > 90:
                _ROT_CACHE.clear()
            _ROT_CACHE[key] = img
        else:
            img = cached
        anchor = (anchor[0] + pad, anchor[1] + pad)
    crown = (pose.head_c[0] + head.sway, pose.head_c[1] + head.bob)
    px, py = tr.pt(crown)
    canvas.img.alpha_composite(
        img, (int(px - anchor[0]), int(py - anchor[1])))


# ---------------------------------------------------------------------------
# Limb / garment pieces
# ---------------------------------------------------------------------------
def _capsule(canvas, tr, points, widths, fill, smooth=True):
    left, right = [], []
    for i, p in enumerate(points):
        q = points[min(i + 1, len(points) - 1)]
        o = points[max(i - 1, 0)]
        tx, ty = q[0] - o[0], q[1] - o[1]
        n = math.hypot(tx, ty) or 1e-9
        nx, ny = -ty / n, tx / n
        left.append((p[0] + nx * widths[i], p[1] + ny * widths[i]))
        right.append((p[0] - nx * widths[i], p[1] - ny * widths[i]))
    if smooth:
        outline = catmull(left, samples=6) + catmull(right[::-1], samples=6)
    else:
        # straight limb segments with a joint disc: catmull through a
        # knee bows the whole leg like a parenthesis
        outline = left + right[::-1]
    canvas.polygon(tr, outline, fill)
    if not smooth and len(points) > 2:
        for p, w in zip(points[1:-1], widths[1:-1]):
            canvas.ellipse(tr, p, w, w, fill=fill)
    return left, right


def _leg(canvas, tr, leg, far=False):
    base = scale(TROUSER, 0.55) if far else TROUSER
    lit = mix(base, KEY_LIGHT, 0.10 if far else 0.20)
    _capsule(canvas, tr, [leg.root, leg.mid, leg.end],
             (0.275, 0.215, 0.145), rgba(base), smooth=False)
    # thigh mass plane (painterly volume, not a stick): warm front,
    # cool back, both following the limb axis
    canvas.stroke(tr, catmull([(leg.root[0] + 0.13, leg.root[1] + 0.10),
                               (leg.mid[0] + 0.10, leg.mid[1] - 0.25)],
                              samples=5),
                  rgba(mix(base, KEY_LIGHT, 0.30), 70 if not far else 30),
                  0.075)
    canvas.stroke(tr, catmull([(leg.root[0] - 0.14, leg.root[1] + 0.12),
                               (leg.mid[0] - 0.11, leg.mid[1] - 0.20)],
                              samples=5),
                  rgba(scale(base, 0.5), 90), 0.065)
    # front crease + knee highlight, back shadow edge
    canvas.stroke(tr, catmull([(leg.root[0] + 0.10, leg.root[1] + 0.15),
                               (leg.mid[0] + 0.09, leg.mid[1]),
                               (leg.end[0] + 0.055, leg.end[1] - 0.10)],
                              samples=6),
                  rgba(lit, 105 if not far else 55), 0.016)
    canvas.stroke(tr, catmull([(leg.root[0] - 0.16, leg.root[1] + 0.2),
                               (leg.mid[0] - 0.12, leg.mid[1]),
                               (leg.end[0] - 0.08, leg.end[1] - 0.08)],
                              samples=6),
                  rgba(scale(base, 0.45), 150), 0.030)
    # trouser cuff band above the shoe
    ax, ay = leg.end
    canvas.stroke(tr, [(ax - 0.115, ay - 0.13), (ax + 0.115, ay - 0.15)],
                  rgba(scale(base, 0.7)), 0.075)
    # shoe: heel block, toe box, sole -- rotated by the foot roll angle
    a = math.radians(leg.foot_angle)
    ca, sa = math.cos(a), math.sin(a)

    def rot(dx, dy):
        return (ax + dx * ca - dy * sa, ay + dx * sa + dy * ca)
    # Phase 6 shoe: longer, lower toe box with a defined waist and
    # heel breast -- Phase 5 read as a rounded blob on a stick ankle
    shoe = [rot(-0.17, -0.02), rot(-0.10, -0.12), rot(0.06, -0.13),
            rot(0.24, -0.05), rot(0.40, 0.07), rot(0.45, 0.16),
            rot(0.40, 0.225), rot(0.10, 0.235), rot(0.02, 0.16),
            rot(-0.06, 0.235), rot(-0.17, 0.235)]
    canvas.polygon(tr, chaikin(shoe, iterations=2),
                   rgba(scale(SHOE, 0.6) if far else SHOE))
    # sole + heel block, separated by a dark waist line
    canvas.stroke(tr, [rot(-0.165, 0.238), rot(0.43, 0.228)],
                  rgba(mix(SHOE, KEY_LIGHT, 0.42), 190 if not far else 85),
                  0.022)
    canvas.stroke(tr, [rot(-0.16, 0.13), rot(0.03, 0.13)],
                  rgba((8, 5, 4), 200), 0.016)
    canvas.stroke(tr, catmull([rot(0.02, -0.11), rot(0.22, -0.03),
                               rot(0.38, 0.09)], samples=5),
                  rgba(mix(SHOE, KEY_LIGHT, 0.55), 145 if not far else 55),
                  0.016)
    # toe-cap seam + lace ticks
    canvas.stroke(tr, catmull([rot(0.24, -0.05), rot(0.27, 0.06),
                               rot(0.26, 0.17)], samples=4),
                  rgba((10, 7, 5), 150), 0.010)
    for lx in (0.02, 0.09, 0.16):
        canvas.stroke(tr, [rot(lx, -0.115), rot(lx + 0.035, -0.055)],
                      rgba(mix(SHOE, KEY_LIGHT, 0.6), 110 if not far else 40),
                      0.009)
    canvas.stroke(tr, [rot(-0.15, -0.02), rot(-0.15, 0.22)],
                  rgba(mix(SHOE, RIM_LIGHT, 0.45), 58 if not far else 26), 0.011)


def _arm(canvas, tr, arm, far=False):
    """v6.1 sleeve construction: shoulder cap, upper-arm plane, elbow
    wedge, forearm plane -- and value separation from the torso.

    The v6 near sleeve was a grey column merged into the grey torso
    front.  Now the sleeve sits DARKER than the lit torso front, with
    a lit top plane, a dark underside, an AO gap stroke where it
    crosses the torso, and an amber rim on its front edge: three
    values across the sleeve width, so it reads as a round arm in
    front of the coat, not part of the coat slab.
    """
    # v6.4 sleeve base closer to coat value (was pale grey column
    # against the torso); separation comes from planes/folds/rim
    base = scale(COAT, 0.70) if far else scale(mix(COAT, (40, 62, 96), 0.35), 0.74)  # v6.7b  # v6.7 cooler/darker than torso
    lit = mix(base, KEY_LIGHT, 0.34)
    dark = scale(base, 0.52)
    # v6.6 sleeve silhouette: 4-point tapered chain with a forearm
    # bulge then a narrow wrist -- equal-width root->mid->end was the
    # column tell.  Upper arm slims to the elbow, forearm swells
    # slightly below it (cloth over muscle), then tapers hard.
    fore = (lerp(arm.mid[0], arm.end[0], 0.34),
            lerp(arm.mid[1], arm.end[1], 0.34))
    # AO gap: soft dark halo under the sleeve where it crosses torso
    if not far:
        # v6.7 dark triangular GAP between sleeve back edge and torso
        # (armpit -> elbow): background-value wedge so the arm is a
        # separate limb in front of the coat, not merged column
        canvas.polygon(tr, chaikin(
            [(arm.root[0] - 0.10, arm.root[1] + 0.22),
             (arm.mid[0] - 0.115, arm.mid[1] - 0.05),
             (arm.mid[0] - 0.02, arm.mid[1] + 0.16),
             (arm.root[0] + 0.06, arm.root[1] + 0.55)], iterations=1),
            rgba((4, 7, 13), 150))
        _capsule(canvas, tr, [arm.root, arm.mid, fore, arm.end],
                 (0.164, 0.134, 0.122, 0.100), rgba((3, 5, 10), 96))
    _capsule(canvas, tr, [arm.root, arm.mid, fore, arm.end],
             (0.142, 0.100, 0.104, 0.068), rgba(base), smooth=False)  # v6.8 taper+bulge+wrist
    if not far:
        # v6.8 cloth sag + shadow break across the upper arm: a
        # hanging fold wedge below the elbow and a broad diagonal
        # shadow band (chest/scarf occlusion) so the carry sleeve is
        # folded cloth with a bend, not one vertical column
        canvas.polygon(tr, chaikin(
            [(arm.mid[0] - 0.105, arm.mid[1] - 0.02),
             (arm.mid[0] + 0.02, arm.mid[1] + 0.10),
             (arm.mid[0] - 0.045, arm.mid[1] + 0.30),
             (arm.mid[0] - 0.125, arm.mid[1] + 0.18)], iterations=1),
            rgba(dark, 118))
        sx0 = lerp(arm.root[0], arm.mid[0], 0.42)
        sy0 = lerp(arm.root[1], arm.mid[1], 0.42)
        canvas.polygon(tr, chaikin(
            [(sx0 - 0.145, sy0 - 0.05), (sx0 + 0.135, sy0 + 0.10),
             (sx0 + 0.115, sy0 + 0.30), (sx0 - 0.125, sy0 + 0.16)],
            iterations=1), rgba(dark, 72))
        # v6.8b transverse bunching across upper arm + elbow point
        # highlight: horizontal cloth breaks kill the column read
        for bf, balpha in ((0.30, 92), (0.58, 74), (0.86, 104)):
            bx = lerp(arm.root[0], arm.mid[0], bf)
            by = lerp(arm.root[1], arm.mid[1], bf)
            bhw = lerp(0.138, 0.104, bf)
            canvas.stroke(tr, catmull([(bx - bhw, by - 0.02),
                                       (bx - bhw * 0.15, by + 0.035),
                                       (bx + bhw * 0.88, by - 0.01)],
                                      samples=5),
                          rgba(dark, balpha), 0.013)
            canvas.stroke(tr, catmull([(bx - bhw * 0.8, by + 0.045),
                                       (bx, by + 0.075),
                                       (bx + bhw * 0.7, by + 0.04)],
                                      samples=5),
                          rgba(lit, 44), 0.008)
        canvas.ellipse(tr, (arm.mid[0] + 0.055, arm.mid[1] + 0.02),
                       0.055, 0.075, fill=rgba(lit, 58))  # elbow point
    # cloth bunching: transverse crease bands at elbow + forearm,
    # uneven spacing/depth, so the sleeve folds instead of tubing
    for f, alpha, wid in ((0.10, 88, 0.012), (0.24, 58, 0.009),
                          (0.52, 42, 0.008), (0.78, 52, 0.009)):
        cx_ = lerp(arm.mid[0], arm.end[0], f)
        cy_ = lerp(arm.mid[1], arm.end[1], f)
        hw_ = lerp(0.102, 0.080, f)  # v6.7
        canvas.stroke(tr, catmull([(cx_ - hw_, cy_ - 0.018),
                                   (cx_ - hw_ * 0.2, cy_ + 0.022),
                                   (cx_ + hw_ * 0.85, cy_ - 0.006)],
                                  samples=5),
                      rgba(dark, alpha if not far else alpha // 2), wid)
        canvas.stroke(tr, catmull([(cx_ - hw_ * 0.8, cy_ + 0.030),
                                   (cx_, cy_ + 0.052),
                                   (cx_ + hw_ * 0.7, cy_ + 0.026)],
                                  samples=5),
                      rgba(lit, 52 if not far else 28), 0.008)
    # shoulder cap: round deltoid mass with lit top + seam curve
    canvas.ellipse(tr, (arm.root[0] + 0.01, arm.root[1] + 0.05),
                   0.124, 0.118, fill=rgba(base))  # v6.7 smaller cap
    canvas.ellipse(tr, (arm.root[0] + 0.045, arm.root[1] - 0.035),
                   0.092, 0.064, fill=rgba(lit, 70 if not far else 40))
    canvas.stroke(tr, catmull([(arm.root[0] - 0.16, arm.root[1] + 0.16),
                               (arm.root[0] + 0.02, arm.root[1] + 0.22),
                               (arm.root[0] + 0.17, arm.root[1] + 0.13)],
                              samples=6),
                  rgba(dark, 150), 0.014)
    # upper-arm lit plane (front/top) + underside shadow plane
    canvas.stroke(tr, catmull([(arm.root[0] + 0.085, arm.root[1] + 0.10),
                               ((arm.root[0] + arm.mid[0]) / 2 + 0.075,
                                (arm.root[1] + arm.mid[1]) / 2),
                               (arm.mid[0] + 0.055, arm.mid[1] - 0.10)],
                              samples=6),
                  rgba(lit, 30 if not far else 22), 0.028)  # v6.8 broken lit plane
    canvas.stroke(tr, catmull([(arm.root[0] - 0.115, arm.root[1] + 0.14),
                               (arm.mid[0] - 0.105, arm.mid[1] - 0.06)],
                              samples=5),
                  rgba(dark, 140), 0.058)  # v6.7
    # forearm plane: lighter on top as it reaches forward to the light
    canvas.stroke(tr, catmull([(arm.mid[0] + 0.05, arm.mid[1] + 0.03),
                               ((arm.mid[0] + arm.end[0]) / 2 + 0.035,
                                (arm.mid[1] + arm.end[1]) / 2 - 0.02),
                               (arm.end[0] + 0.01, arm.end[1] - 0.03)],
                              samples=6),
                  rgba(lit, 52 if not far else 36), 0.030)  # v6.8
    canvas.stroke(tr, catmull([(arm.mid[0] - 0.07, arm.mid[1] + 0.10),
                               (arm.end[0] - 0.05, arm.end[1] + 0.05)],
                              samples=5),
                  rgba(dark, 132), 0.048)  # v6.7
    # v6.4 longitudinal cloth folds: two dark crease curves running
    # the sleeve length with a lit ridge between, so the sleeve is
    # folded cloth over a round arm, not a smooth tube.  Offsets are
    # perpendicular-ish in profile (x) and follow root->mid->end.
    for xoff, alpha, wid, col in ((-0.045, 96, 0.013, dark),
                                  (0.028, 70, 0.010, dark),
                                  (-0.008, 54, 0.009, lit)):
        canvas.stroke(tr, catmull(
            [(arm.root[0] + xoff, arm.root[1] + 0.16),
             (arm.mid[0] + xoff * 0.85, arm.mid[1] - 0.02),
             ((arm.mid[0] + arm.end[0]) / 2 + xoff * 0.7,
              (arm.mid[1] + arm.end[1]) / 2),
             (arm.end[0] + xoff * 0.55, arm.end[1] - 0.06)], samples=7),
            rgba(col, alpha if not far else alpha // 2), wid)
    # elbow wedge shadow + creases (the joint must read as a joint)
    ex, ey = arm.mid
    canvas.ellipse(tr, (ex - 0.02, ey + 0.045), 0.105, 0.075,
                   fill=rgba(dark, 105))
    for off in (-0.055, 0.035):
        canvas.stroke(tr, [(ex - 0.105, ey + off), (ex + 0.01, ey + off + 0.055),
                           (ex + 0.115, ey + off + 0.005)],
                      rgba(dark, 165), 0.014)
    canvas.stroke(tr, [(ex + 0.10, ey - 0.09), (ex + 0.13, ey + 0.02)],
                  rgba(mix(base, KEY_LIGHT, 0.55), 150 if not far else 80),
                  0.014)
    # front amber rim / back cyan rim (edge separation from torso/bg)
    canvas.stroke(tr, catmull([(arm.root[0] + 0.136, arm.root[1] + 0.08),
                               (arm.mid[0] + 0.108, arm.mid[1] + 0.01),
                               (arm.end[0] + 0.068, arm.end[1] - 0.03)],
                              samples=6),
                  rgba(mix(base, KEY_LIGHT, 0.62), 112 if not far else 70),
                  0.014)  # v6.7
    canvas.stroke(tr, catmull([(arm.root[0] - 0.144, arm.root[1] + 0.10),
                               (arm.mid[0] - 0.120, arm.mid[1]),
                               (arm.end[0] - 0.078, arm.end[1] - 0.04)],
                              samples=6),
                  rgba(mix(COAT, RIM_LIGHT, 0.45), 88 if far else 52), 0.012)  # v6.7
    # v6.5 hard separation line where sleeve crosses torso (back edge)
    if not far:
        canvas.stroke(tr, catmull([(arm.root[0] - 0.138, arm.root[1] + 0.14),
                                   (arm.mid[0] - 0.114, arm.mid[1] + 0.02),
                                   (arm.end[0] - 0.076, arm.end[1] - 0.02)],
                                  samples=6),
                      rgba((3, 5, 10), 190), 0.017)  # v6.7
    # cuff band at the wrist, darker than sleeve with lit top edge
    wx, wy = arm.end
    px_, py_ = arm.mid
    tx, ty = wx - px_, wy - py_
    n = math.hypot(tx, ty) or 1e-9
    tx, ty = tx / n, ty / n
    nx, ny = -ty, tx
    cuff = [(wx - tx * 0.16 + nx * 0.108, wy - ty * 0.16 + ny * 0.108),
            (wx + tx * 0.02 + nx * 0.100, wy + ty * 0.02 + ny * 0.100),
            (wx + tx * 0.02 - nx * 0.100, wy + ty * 0.02 - ny * 0.100),
            (wx - tx * 0.16 - nx * 0.108, wy - ty * 0.16 - ny * 0.108)]
    canvas.polygon(tr, cuff, rgba(scale(base, 0.66)))
    canvas.stroke(tr, [cuff[0], cuff[1]],
                  rgba(mix(base, KEY_LIGHT, 0.5), 150), 0.013)
    canvas.stroke(tr, [cuff[3], cuff[2]], rgba(dark, 185), 0.014)
    # shirt cuff sliver between coat cuff and hand
    shirt = [(wx + tx * 0.02 + nx * 0.080, wy + ty * 0.02 + ny * 0.080),
             (wx + tx * 0.085 + nx * 0.074, wy + ty * 0.085 + ny * 0.074),
             (wx + tx * 0.085 - nx * 0.074, wy + ty * 0.085 - ny * 0.074),
             (wx + tx * 0.02 - nx * 0.080, wy + ty * 0.02 - ny * 0.080)]
    canvas.polygon(tr, shirt, rgba(scale(SHIRT, 0.82)))


def _ribbon(canvas, tr, centreline, w_top, w_tip, base, dark, seed=5):
    pts = catmull(centreline, samples=5)
    left, right = [], []
    for i, p in enumerate(pts):
        q = pts[min(i + 1, len(pts) - 1)]
        o = pts[max(i - 1, 0)]
        tx, ty = q[0] - o[0], q[1] - o[1]
        n = math.hypot(tx, ty) or 1e-9
        half = lerp(w_top, w_tip, i / max(len(pts) - 1, 1)) / 2
        left.append((p[0] - ty / n * half, p[1] + tx / n * half))
        right.append((p[0] + ty / n * half, p[1] - tx / n * half))
    outline = left + right[::-1]
    canvas.polygon(tr, outline, rgba(base))
    # v6.1 twist: shadow half along one long edge, lit ridge beside the
    # centreline -- a flat red strip reads as ribbon/card, a twisted
    # cloth tail turns from light to shadow across its width
    canvas.polygon(tr, left + pts[::-1], rgba(dark, 88))
    ridge = [(p[0] + (r[0] - p[0]) * 0.45, p[1] + (r[1] - p[1]) * 0.45)
             for p, r in zip(pts, right)]
    canvas.stroke(tr, ridge, rgba(mix(base, KEY_LIGHT, 0.38), 105), 0.016)
    # per-segment facing shade + fold creases along the centreline
    step = max(1, len(pts) // 9)
    for i in range(0, len(pts) - step, step):
        f = i / max(len(pts) - 1, 1)
        quad = [left[i], left[i + step], right[i + step], right[i]]
        col = mix(base, KEY_LIGHT, 0.16) if i // step % 2 == 0 else dark
        canvas.polygon(tr, quad, rgba(col, 20))
        canvas.stroke(tr, [pts[i], pts[i + step]],
                      rgba(dark, 28), 0.011)
    canvas.stroke(tr, left, rgba(mix(base, RIM_LIGHT, 0.35), 80), 0.011)
    # fringe at the tip
    tip, before = pts[-1], pts[-4]
    tx, ty = tip[0] - before[0], tip[1] - before[1]
    n = math.hypot(tx, ty) or 1e-9
    tx, ty = tx / n, ty / n
    nx, ny = -ty, tx
    for k in range(-2, 3):
        sx = tip[0] + nx * k * w_tip * 0.16
        sy = tip[1] + ny * k * w_tip * 0.16
        canvas.stroke(tr, [(sx, sy), (sx + tx * 0.13, sy + ty * 0.13)],
                      rgba(dark), 0.016)


# fixed brush anchors in body space (frame-stable painterly strokes)
def _brush_anchors():
    r = random.Random(97)
    out = []
    for _ in range(118):
        y = r.uniform(1.70, 5.00)
        half = 0.50 if y < 3.3 else 0.50 + (y - 3.3) * 0.09
        x = r.uniform(-half, half) * 0.92
        # v6.2: shorter, wider dabs following the fold fall (mostly
        # vertical with slight diagonal), not long scratchy lines
        out.append((x, y, r.uniform(0.07, 0.16),
                    r.uniform(1.32, 1.62), r.random()))
    return out


_BRUSH = _brush_anchors()


def _coat(canvas, tr, pose, cloth):
    bob = pose.bob
    lean = pose.torso_lean
    hipx = pose.hip[0]

    def S(x, y):
        # torso points lean with the body and ride the bob
        return (x + hipx + lean * (3.38 - y) * 0.55, y + bob)

    skirt = cloth.skirt
    left_col = [row[0] for row in skirt]
    right_col = [row[-1] for row in skirt]
    hem = skirt[-1]
    # Phase 6 silhouette: sloped shoulder into a chest that swells,
    # waist suppression, then hip flare into the skirt -- the Phase 5
    # outline was a near-rectangle slab with a belt bar across it.
    outline = ([S(-0.20, 1.50), S(-0.46, 1.64), S(-0.57, 1.88),
                S(-0.56, 2.24), S(-0.49, 2.66), S(-0.47, 2.92)]
               + left_col + hem[1:]
               + list(reversed(right_col))[1:]
               + [S(0.45, 2.92), S(0.47, 2.62), S(0.53, 2.20),
                  S(0.52, 1.90), S(0.40, 1.68), S(0.22, 1.54),
                  S(0.02, 1.46)])
    outline = chaikin(outline, iterations=2)
    canvas.polygon(tr, outline, rgba(COAT))
    # chest/shoulder mass plane + belly falloff: big soft value shapes
    # (painterly mass) instead of flat fill with speckle strokes
    canvas.polygon(tr, chaikin([S(-0.34, 1.66), S(0.28, 1.64), S(0.50, 2.02),
                                S(0.42, 2.52), S(0.02, 2.72), S(-0.36, 2.44),
                                S(-0.44, 2.00)], iterations=2),
                   rgba(mix(COAT, KEY_LIGHT, 0.10), 6))  # v6.8 front panel down
    canvas.polygon(tr, chaikin([S(-0.44, 2.30), S(-0.10, 2.52), S(-0.14, 3.24),
                                S(-0.46, 3.10)], iterations=2),
                   rgba(COAT_DARK, 72))
    # form planes: shadow back third, key-lit front edge, hem falloff
    canvas.polygon(tr, chaikin([S(-0.53, 1.70), S(-0.12, 1.62),
                                S(-0.18, 3.30), (left_col[-1][0] + 0.24,
                                                 left_col[-1][1]),
                                left_col[-1], left_col[0], S(-0.48, 2.86)],
                               iterations=1),
                   rgba(COAT_DARK, 118))
    # v6.5 front plane is a diagonal wedge fading to the waist, not a
    # full-height light strip (stacked planes printed as a pale panel)
    canvas.polygon(tr, chaikin([S(0.26, 1.66), S(0.52, 2.18), S(0.44, 2.62),
                                S(0.16, 2.78), S(0.14, 2.10)], iterations=1),
                   rgba(mix(COAT, KEY_LIGHT, 0.09), 0))  # v6.8 front wedge removed
    canvas.polygon(tr, [left_col[-2], right_col[-2], right_col[-1],
                        left_col[-1]], rgba(COAT_DARK, 70))
    # skirt fold columns from the cloth grid (folds are simulation)
    for c in range(1, 5):
        column = [row[c] for row in skirt]
        lean_c = abs(column[-1][0] - column[0][0])
        canvas.stroke(tr, catmull(column, samples=6),
                      rgba(COAT_DARK, int(clamp(55 + lean_c * 260, 55, 140))),
                      0.017)
        canvas.stroke(tr, catmull([(p[0] + 0.045, p[1]) for p in column],
                                  samples=6),
                      rgba(mix(COAT, KEY_LIGHT, 0.30), 46), 0.010)
    # frame-stable wool brushwork: v6.2 tapered DABS (lens polygons,
    # wide middle pinching to points) instead of uniform-width stroke
    # lines, which read as scratches/rain on the coat at full size.
    # Anchors are fixed in body space, so dabs never flicker.
    for x, y, ln, ang, rnd in _BRUSH:
        p = S(x, y) if y < 3.35 else (x + hipx + (y - 3.35) * -0.04, y + bob)
        dx, dy = math.cos(ang), math.sin(ang)
        nx_, ny_ = -dy, dx
        wid = 0.020 + rnd * 0.016
        dab = [(p[0] - dx * ln / 2, p[1] - dy * ln / 2),
               (p[0] - dx * ln * 0.12 + nx_ * wid,
                p[1] - dy * ln * 0.12 + ny_ * wid),
               (p[0] + dx * ln / 2, p[1] + dy * ln / 2),
               (p[0] + dx * ln * 0.12 - nx_ * wid,
                p[1] + dy * ln * 0.12 - ny_ * wid)]
        # material: warm dabs on the key-lit front, cool on the shadow
        # back, a few darker wool dabs for value breakup
        if rnd > 0.82:
            col = COAT_DARK
        elif x > 0.08:
            col = mix(COAT, KEY_LIGHT, 0.34)
        else:
            col = mix(COAT, RIM_LIGHT, 0.20)
        # v6.8 warm front dabs down (lighter front panel fix)
        canvas.polygon(tr, chaikin(dab, iterations=1),
                       rgba(col, int((5 if x > 0.08 else 18) + rnd * 16)))
    # shirt + tie sliver, lapel, collar -- v6.4: this stack was the
    # pale grey vertical slab on the chest.  Shirt in shadow value,
    # lapel DARKER than coat body with only its roll edge lit, and a
    # diagonal fold shadow breaking the panel so no straight vertical
    # rectangle survives.
    canvas.polygon(tr, [S(0.145, 1.58), S(0.26, 1.66), S(0.225, 2.18),
                        S(0.155, 2.22)], rgba(scale(SHIRT, 0.27)))
    canvas.polygon(tr, [S(0.19, 1.62), S(0.235, 1.66), S(0.22, 2.12),
                        S(0.19, 2.16)], rgba(scale(TIE, 0.72)))
    canvas.polygon(tr, chaikin([S(0.06, 1.54), S(0.36, 1.72), S(0.40, 2.00),
                                S(0.25, 2.42), S(0.10, 2.30), S(0.12, 1.86)],
                               iterations=1),
                   rgba(scale(COAT, 0.66)))  # v6.6 lapel darker than front panel
    # lapel underside shadow + diagonal chest fold + waist creases
    canvas.polygon(tr, chaikin([S(0.12, 1.90), S(0.25, 2.42),
                                S(0.34, 2.30), S(0.22, 1.84)],
                               iterations=1),
                   rgba(COAT_DARK, 84))
    canvas.stroke(tr, catmull([S(0.40, 2.06), S(0.24, 2.34),
                               S(0.10, 2.62)], samples=6),
                  rgba(COAT_DARK, 96), 0.020)
    canvas.stroke(tr, catmull([S(-0.42, 2.58), S(-0.18, 2.72),
                               S(0.06, 2.80)], samples=6),
                  rgba(COAT_DARK, 82), 0.016)
    canvas.stroke(tr, catmull([S(-0.38, 2.78), S(-0.14, 2.86),
                               S(0.10, 2.90)], samples=6),
                  rgba(mix(COAT, KEY_LIGHT, 0.30), 52), 0.011)
    canvas.stroke(tr, catmull([S(0.12, 1.86), S(0.14, 2.12), S(0.26, 2.42)],
                              samples=5),
                  rgba(mix(COAT, KEY_LIGHT, 0.40), 26), 0.009)  # v6.9 lapel edge quieter
    canvas.polygon(tr, chaikin([S(-0.30, 1.66), S(-0.16, 1.40), S(0.10, 1.38),
                                S(0.24, 1.56), S(0.02, 1.62), S(-0.18, 1.60)],
                               iterations=1),
                   rgba(scale(COAT, 0.72)))
    # storm flap + buttons down the front
    canvas.polygon(tr, chaikin([S(0.02, 2.06), S(0.42, 2.14), S(0.44, 2.48),
                                S(0.06, 2.56)], iterations=1),
                   rgba(scale(COAT, 0.80), 58))  # v6.8 storm flap darker
    canvas.stroke(tr, [S(0.06, 2.56), S(0.44, 2.48)],
                  rgba(COAT_DARK, 150), 0.014)
    # v6.5 diagonal fold shadow crossing the front panel so no straight
    # vertical light strip survives from chest to belt
    canvas.polygon(tr, chaikin([S(0.08, 2.50), S(0.46, 2.42), S(0.47, 2.66),
                                S(0.20, 2.88), S(0.06, 2.80)], iterations=1),
                   rgba(COAT_DARK, 66))
    canvas.stroke(tr, catmull([S(0.44, 2.20), S(0.30, 2.52), S(0.22, 2.86)],
                              samples=6), rgba(COAT_DARK, 88), 0.015)
    # broad diagonal value break across chest/front (kills strip read)
    canvas.polygon(tr, chaikin([S(-0.02, 1.98), S(0.48, 2.22), S(0.46, 2.58),
                                S(0.10, 2.90), S(-0.04, 2.62)], iterations=1),
                   rgba(COAT_DARK, 62))  # v6.6 stronger diagonal value break
    # v6.6 front-panel falloff: the panel between lapel and belt was
    # still the lightest vertical strip on the torso.  A broad soft
    # shadow mass (arm/envelope side occlusion) takes its value below
    # the chest mass; only the front edge rim stays lit.
    canvas.polygon(tr, chaikin([S(0.14, 2.02), S(0.48, 2.16),
                                S(0.46, 2.88), S(0.18, 2.90),
                                S(0.10, 2.45)], iterations=2),
                   rgba(COAT_DARK, 132))  # v6.8 front strip down
    # v6.7 front-edge rim BROKEN into segments with gaps + two
    # diagonal shadow bands crossing the strip, so no continuous
    # light vertical line survives chest-to-belt
    for ry0, ry1 in ((2.20, 2.38), (2.52, 2.66)):
        canvas.stroke(tr, catmull([S(0.475, ry0), S(0.468, (ry0 + ry1) / 2),
                                   S(0.46, ry1)], samples=5),
                      rgba(mix(COAT, KEY_LIGHT, 0.40), 22), 0.008)  # v6.8 rim quieter
    for by in (2.30, 2.62):
        canvas.polygon(tr, chaikin([S(0.10, by), S(0.48, by - 0.10),
                                    S(0.48, by + 0.02), S(0.14, by + 0.14)],
                                   iterations=1), rgba(COAT_DARK, 88))  # v6.7b
    # v6.8b occlusion strip between button line and front edge: this
    # was the surviving lighter vertical panel at full size
    canvas.polygon(tr, chaikin([S(0.335, 1.98), S(0.50, 2.14),
                                S(0.47, 2.90), S(0.345, 2.90),
                                S(0.325, 2.42)], iterations=1),
                   rgba(COAT_DARK, 96))
    canvas.stroke(tr, catmull([S(0.345, 2.05), S(0.355, 2.48),
                               S(0.35, 2.88)], samples=6),
                  rgba(COAT_DARK, 110), 0.014)  # fold shadow by buttons
    # v6.9 ONE broad soft shadow mass over the whole front third
    # (chest to belt, feathered edge at x~0.10): v6.5-v6.8 stacked
    # narrow strips/bands, each leaving a lighter plane between
    # them.  A single large value shape takes the front plane below
    # chest value everywhere at once; buttons/belt draw over it.
    canvas.soft_polygon(tr, chaikin(
        [S(0.10, 1.92), S(0.50, 2.06), S(0.48, 2.92),
         S(0.16, 2.92), S(0.06, 2.42)], iterations=2),
        rgba(COAT_DARK, 72), blur=10)
    for by in (2.34, 2.64):
        canvas.ellipse(tr, S(0.30, by), 0.038, 0.038,
                       fill=rgba(mix(COAT_DARK, KEY_LIGHT, 0.5)))
        canvas.ellipse(tr, S(0.288, by - 0.012), 0.011, 0.011,
                       fill=rgba((255, 230, 190), 210))
    # belt: curved band INSIDE the silhouette (Phase 5 belt protruded
    # past both coat edges as a horizontal bar), tapered at the back,
    # with a hanging end and a smaller buckle at the front
    belt_top = [S(-0.455, 2.90), S(-0.20, 2.865), S(0.12, 2.865),
                S(0.445, 2.905)]
    belt_bot = [S(0.45, 3.075), S(0.12, 3.045), S(-0.20, 3.045),
                S(-0.45, 3.08)]
    canvas.polygon(tr, chaikin(belt_top + belt_bot, iterations=1),
                   rgba(scale(COAT, 0.74)))
    canvas.stroke(tr, catmull(belt_top, samples=6),
                  rgba(mix(COAT, KEY_LIGHT, 0.42), 130), 0.013)
    canvas.stroke(tr, catmull(belt_bot[::-1], samples=6),
                  rgba(COAT_DARK, 185), 0.015)
    # belt loops + hanging strap end behind the buckle
    for lx in (-0.34, -0.02, 0.30):
        canvas.stroke(tr, [S(lx, 2.855), S(lx, 3.09)],
                      rgba(scale(COAT, 0.60)), 0.030)
    canvas.polygon(tr, chaikin([S(0.13, 3.05), S(0.21, 3.05), S(0.20, 3.34),
                                S(0.15, 3.40), S(0.12, 3.32)], iterations=1),
                   rgba(scale(COAT, 0.68)))
    buckle = [S(0.255, 2.90), S(0.395, 2.905), S(0.395, 3.055),
              S(0.255, 3.05)]
    canvas.polygon(tr, buckle, rgba(mix((120, 96, 60), KEY_LIGHT, 0.38)))
    canvas.polygon(tr, [S(0.285, 2.93), S(0.365, 2.933), S(0.365, 3.025),
                        S(0.285, 3.022)], rgba(scale(COAT, 0.55)))
    canvas.stroke(tr, [S(0.285, 2.978), S(0.36, 2.978)],
                  rgba(mix((120, 96, 60), KEY_LIGHT, 0.5)), 0.012)
    # front opening below the belt + lining glimpse, following the grid
    centre = [row[3] for row in skirt]
    canvas.stroke(tr, catmull(centre, samples=6), rgba((4, 6, 11), 150),
                  0.014)
    lining = [(p[0] + 0.028, p[1]) for p in centre[2:]]
    canvas.polygon(tr, catmull(centre[2:] + lining[::-1], samples=5),
                   rgba(scale(LINING, 0.55), 110))
    # hem edge light + back cyan rim / front amber rim
    canvas.stroke(tr, catmull(hem, samples=5),
                  rgba(mix(COAT, KEY_LIGHT, 0.32), 95), 0.013)
    canvas.stroke(tr, catmull([S(-0.50, 1.78), S(-0.53, 2.30), S(-0.48, 2.92)]
                              + left_col, samples=6),
                  rgba(mix(COAT, RIM_LIGHT, 0.40), 54), 0.011)
    canvas.stroke(tr, catmull([S(0.47, 1.86), S(0.52, 2.24), S(0.46, 2.90)]
                              + right_col, samples=6),
                  rgba(mix(COAT, KEY_LIGHT, 0.55), 80), 0.012)
    # v6.1 painterly: large diagonal fold wedges in the skirt (value
    # shapes, not lines) + lost-and-found broken edges along the back
    # silhouette and hem, so the coat edge dissolves in places instead
    # of reading as a uniformly outlined vector shape
    for c0, c1, alpha, col in ((1, 2, 42, COAT_DARK),
                               (2, 3, 13, mix(COAT, KEY_LIGHT, 0.30)),  # v6.9 front skirt wedge down
                               (3, 4, 44, COAT_DARK)):
        wedge = [skirt[0][c0], skirt[0][c1], skirt[-1][c1], skirt[-1][c0]]
        canvas.polygon(tr, wedge, rgba(col, alpha))
    broken_edge_strokes(
        canvas, tr,
        catmull([S(-0.50, 1.78), S(-0.53, 2.30), S(-0.48, 2.92)]
                + left_col, samples=6),
        mix(COAT, RIM_LIGHT, 0.55), seed=17, count=30,
        alpha=(36, 96), length=(0.06, 0.16), width=(0.008, 0.016))
    broken_edge_strokes(
        canvas, tr, catmull(hem, samples=5),
        mix(COAT, KEY_LIGHT, 0.45), seed=23, count=22,
        alpha=(30, 82), length=(0.05, 0.13), width=(0.007, 0.014))
    broken_edge_strokes(
        canvas, tr,
        catmull([S(0.47, 1.86), S(0.52, 2.24), S(0.46, 2.90)]
                + right_col, samples=6),
        mix(COAT, KEY_LIGHT, 0.60), seed=29, count=26,
        alpha=(34, 92), length=(0.06, 0.15), width=(0.008, 0.015))
    return S


def _pocket_and_flap(canvas, tr, pose, flap_lift, S):
    """Near-hip pocket: mouth, front panel, hinged flap.
    Returns the mouth line (for envelope clipping)."""
    mx, my = POCKET[0] + pose.hip[0], POCKET[1] + pose.bob
    mouth_a = (mx - 0.26, my - 0.09)
    mouth_b = (mx + 0.22, my + 0.04)
    # dark mouth slit
    canvas.polygon(tr, [mouth_a, mouth_b, (mouth_b[0], mouth_b[1] + 0.055),
                        (mouth_a[0], mouth_a[1] + 0.055)],
                   rgba((3, 5, 10)))
    # front panel below the mouth (letter disappears behind this)
    panel = [mouth_a, mouth_b, (mouth_b[0] - 0.03, my + 0.66),
             (mouth_a[0] + 0.05, my + 0.60)]
    canvas.polygon(tr, chaikin(panel, iterations=1), rgba(COAT))
    canvas.stroke(tr, chaikin(panel, iterations=1) + [panel[0]],
                  rgba(COAT_DARK, 110), 0.011)
    canvas.stroke(tr, [(mouth_a[0] + 0.04, my + 0.60),
                       (mouth_b[0] - 0.05, my + 0.66)],
                  rgba(COAT_DARK, 140), 0.014)
    for k in range(6):      # stitch dashes
        f = k / 5
        x = lerp(mouth_a[0] + 0.05, mouth_b[0] - 0.06, f)
        y = lerp(my + 0.54, my + 0.60, f)
        canvas.stroke(tr, [(x, y), (x + 0.045, y + 0.006)],
                      rgba((168, 146, 112), 100), 0.010)
    # flap hinged at its top edge; lift swings the free edge up/out
    lift = flap_lift
    hinge_a = (mx - 0.28, my - 0.32)
    hinge_b = (mx + 0.24, my - 0.19)
    free_b = (mouth_b[0] + 0.03 + 0.07 * lift,
              mouth_b[1] - 0.02 - 0.26 * lift)
    free_a = (mouth_a[0] - 0.02 + 0.05 * lift,
              mouth_a[1] - 0.02 - 0.22 * lift)
    flap = [hinge_a, hinge_b, free_b, free_a]
    canvas.polygon(tr, chaikin(flap, iterations=1),
                   rgba(mix(COAT, KEY_LIGHT, 0.08 if lift <= 0 else 0.16)))
    canvas.stroke(tr, [free_a, free_b],
                  rgba(mix(COAT, KEY_LIGHT, 0.48), 165), 0.015)
    canvas.stroke(tr, [hinge_a, hinge_b], rgba(COAT_DARK, 130), 0.013)
    if lift > 0.05:         # shadow the lifted flap throws on the coat
        canvas.polygon(tr, [free_a, free_b,
                            (free_b[0], free_b[1] + 0.10),
                            (free_a[0], free_a[1] + 0.10)],
                       rgba((3, 5, 10), int(90 * clamp(lift, 0, 1))))
    return mouth_a, mouth_b


# ---------------------------------------------------------------------------
# Envelope + profile grip hand
# ---------------------------------------------------------------------------
def _env_corners(centre, angle_deg):
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    hw, hh = ENVELOPE_W / 2, ENVELOPE_H / 2
    corners = []
    for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
        corners.append((centre[0] + dx * ca - dy * sa,
                        centre[1] + dx * sa + dy * ca))
    return corners, (ca, sa)


def draw_envelope_body(canvas, tr, centre, angle, flap_lift=0.0):
    corners, (ca, sa) = _env_corners(centre, angle)
    tl, trc, br, bl = corners
    # drop shadow
    canvas.polygon(tr, [(x + 0.045, y + 0.06) for x, y in corners],
                   rgba((2, 4, 8), 105))
    canvas.polygon(tr, corners, rgba(PAPER))
    # warm key half / cool shadow half
    mid_t = ((tl[0] + trc[0]) / 2, (tl[1] + trc[1]) / 2)
    mid_b = ((bl[0] + br[0]) / 2, (bl[1] + br[1]) / 2)
    canvas.polygon(tr, [mid_t, trc, br, mid_b],
                   rgba(mix(PAPER, KEY_LIGHT, 0.34), 120))
    canvas.polygon(tr, [tl, mid_t, mid_b, bl],
                   rgba(mix(PAPER, (96, 104, 128), 0.34), 105))
    # flap triangle; its point lifts during the finger adjust
    flap_pt = (centre[0] - sa * -0.02 - flap_lift * 0.10 * sa,
               centre[1] - 0.02 - flap_lift * 0.16)
    canvas.polygon(tr, [tl, trc, flap_pt],
                   rgba(mix(PAPER, (255, 244, 220), 0.4), 205))
    canvas.stroke(tr, [tl, flap_pt, trc], rgba((140, 118, 92), 200), 0.011)
    canvas.stroke(tr, [bl, (centre[0] - 0.10 * ca, centre[1] - 0.02)],
                   rgba((150, 128, 100), 130), 0.009)
    canvas.stroke(tr, [br, (centre[0] + 0.10 * ca, centre[1] - 0.02)],
                   rgba((150, 128, 100), 130), 0.009)
    # wax seal at the flap point
    canvas.ellipse(tr, flap_pt, 0.062, 0.062, fill=rgba((150, 26, 34)))
    canvas.ellipse(tr, (flap_pt[0] - 0.012, flap_pt[1] - 0.014),
                   0.040, 0.040, fill=rgba((196, 46, 54)))
    canvas.ellipse(tr, (flap_pt[0] - 0.024, flap_pt[1] - 0.028),
                   0.016, 0.013, fill=rgba((238, 130, 130), 210))
    # stamp + address lines in envelope-local space
    def local(dx, dy):
        return (centre[0] + dx * ca - dy * sa, centre[1] + dx * sa + dy * ca)
    stamp = [local(0.30, -0.26), local(0.44, -0.26),
             local(0.44, -0.10), local(0.30, -0.10)]
    canvas.polygon(tr, stamp, rgba((70, 96, 128)))
    canvas.polygon(tr, [local(0.325, -0.235), local(0.415, -0.235),
                        local(0.415, -0.125), local(0.325, -0.125)],
                   rgba((150, 182, 205)))
    r = random.Random(5)
    for dy, x1 in ((0.10, 0.05), (0.19, 0.16), (0.28, -0.04)):
        x = -0.38
        while x < x1:
            wlen = r.uniform(0.06, 0.13)
            pts = [local(x + wlen * k / 6,
                         dy + math.sin(k / 6 * math.pi * 2) * 0.008)
                   for k in range(7)]
            canvas.stroke(tr, pts, rgba((70, 62, 84), 95), 0.008)
            x += wlen + 0.045
    canvas.stroke(tr, corners + [corners[0]], rgba((96, 78, 58), 215), 0.010)
    canvas.stroke(tr, [trc, br], rgba(KEY_LIGHT, 175), 0.013)
    return corners


def draw_profile_grip(canvas, tr, centre, angle, wrist, curl=0.85,
                      adjust=(0, 0, 0, 0), pat=0.0, layer="front"):
    """Near hand in profile: palm behind the letter (layer='behind',
    drawn before the envelope), four segmented fingers wrapped over
    its top edge with nails on the front face, thumb pressing the
    front (layer='front').  pat>0 flattens to an open palm."""
    corners, (ca, sa) = _env_corners(centre, angle)
    tl, trc, br = corners[0], corners[1], corners[2]
    # grip edge: the letter's top long edge while carried; once it
    # turns upright for the pocket the fingers regrip the top short
    # edge and push down -- gripping the long side edge reads wrong
    if angle > -55:
        edge_a, edge_b, f0, fstep = tl, trc, 0.29, 0.118
    else:
        edge_a, edge_b, f0, fstep = trc, br, 0.20, 0.145
    ex, ey = edge_b[0] - edge_a[0], edge_b[1] - edge_a[1]
    en = math.hypot(ex, ey) or 1e-9
    edge_dir = (ex / en, ey / en)
    normal = (-edge_dir[1], edge_dir[0])   # toward envelope centre
    if layer == "behind":
        # palm mass behind the letter, connecting wrist to the grip edge
        palm_c = (wrist[0] + 0.08, wrist[1] - 0.01)
        _capsule(canvas, tr, [wrist, palm_c,
                              (lerp(edge_a[0], edge_b[0], 0.42),
                               lerp(edge_a[1], edge_b[1], 0.42) + 0.04)],
                 (0.095, 0.112, 0.098), rgba(scale(SKIN, 0.90)))
        # thenar mound + proximal thumb live BEHIND the letter; only
        # the distal thumb presses the front face (v6.1 spoon fix)
        canvas.ellipse(tr, (wrist[0] + 0.04, wrist[1] + 0.16),
                       0.090, 0.110, fill=rgba(scale(SKIN, 0.93)))
        _capsule(canvas, tr, [(wrist[0] + 0.055, wrist[1] + 0.145),
                              (lerp(edge_a[0], edge_b[0], 0.34)
                               + normal[0] * 0.05,
                               lerp(edge_a[1], edge_b[1], 0.34)
                               + normal[1] * 0.05)],
                 (0.062, 0.056), rgba(scale(SKIN, 0.95)))
        return
    if pat > 0.25:
        # v6.1 pat palm: tapered palm mass (wrist narrow, knuckle row
        # wide), four fingers of real relative length with knuckle
        # bumps, taper and separation grooves -- not a paddle with
        # four equal sausages.  Fingers press flat, tips curl slightly.
        squash = 1.0 - 0.14 * pat
        base = (wrist[0] - 0.22, wrist[1] - 0.05)
        # v6.5: dorsal hand in night light, not pale SKIN albedo --
        # the flat pale fill was the paddle tell.  Contact shadow
        # first so the palm presses the pocket instead of floating.
        dorsal = scale(SKIN, 0.73)
        canvas.polygon(tr, chaikin(
            [(base[0] + 0.02, base[1] - 0.055),
             (base[0] + 0.30, base[1] - 0.075),
             (base[0] + 0.62, base[1] + 0.02),
             (base[0] + 0.58, base[1] + 0.20),
             (base[0] + 0.18, base[1] + 0.24),
             (base[0] + 0.01, base[1] + 0.14)], iterations=2),
            rgba((3, 5, 10), 96))
        # v6.8 angular palm: narrow wrist, straight knuckle edge,
        # hypothenar bulge low, thenar heel -- chaikin-2 on 6 points
        # was an oval cushion with fingers attached
        palm = [(base[0] - 0.035, base[1] - 0.048),
                (base[0] + 0.055, base[1] - 0.088),
                (base[0] + 0.165, base[1] - 0.098),
                (base[0] + 0.205, base[1] - 0.052),
                (base[0] + 0.198, base[1] + 0.045),
                (base[0] + 0.175, base[1] + 0.118),
                (base[0] + 0.095, base[1] + 0.162),
                (base[0] + 0.005, base[1] + 0.138),
                (base[0] - 0.038, base[1] + 0.062)]
        canvas.polygon(tr, chaikin(palm, iterations=1), rgba(dorsal))
        # knuckle-row shadow shelf where fingers leave the palm
        canvas.polygon(tr, chaikin(
            [(base[0] + 0.145, base[1] - 0.095),
             (base[0] + 0.208, base[1] - 0.055),
             (base[0] + 0.200, base[1] + 0.115),
             (base[0] + 0.150, base[1] + 0.125)], iterations=1),
            rgba(SKIN_SHADOW, 66))
        # dorsal planes: shadow heel/wrist side, lit metacarpal ridge
        canvas.polygon(tr, chaikin(
            [(base[0] - 0.02, base[1] - 0.06),
             (base[0] + 0.10, base[1] - 0.09),
             (base[0] + 0.13, base[1] + 0.10),
             (base[0] + 0.02, base[1] + 0.16),
             (base[0] - 0.03, base[1] + 0.08)], iterations=1),
            rgba(SKIN_SHADOW, 92))
        for ry in (-0.055, 0.005, 0.065):
            canvas.stroke(tr, catmull(
                [(base[0] + 0.08, base[1] + ry),
                 (base[0] + 0.17, base[1] + ry + 0.018),
                 (base[0] + 0.225, base[1] + ry + 0.030)], samples=5),
                rgba(mix(dorsal, SKIN_HIGH, 0.30), 66), 0.011)
        # v6.9 palm-heel PLANES: the heel was one smooth oval mass
        # (thenar ellipse over flat fill).  Now three distinct planes
        # meeting at a crease valley: lit thenar wedge (thumb side),
        # shadow hypothenar wedge (pinky side), and a darker wrist
        # band with a notch where the cuff ends -- the heel reads as
        # structure pressing the pocket, not a cushion.
        canvas.polygon(tr, chaikin(
            [(base[0] - 0.030, base[1] + 0.045),
             (base[0] + 0.075, base[1] + 0.055),
             (base[0] + 0.150, base[1] + 0.115),
             (base[0] + 0.095, base[1] + 0.168),
             (base[0] + 0.005, base[1] + 0.142)], iterations=1),
            rgba(mix(dorsal, SKIN_HIGH, 0.22), 118))   # thenar plane
        canvas.polygon(tr, chaikin(
            [(base[0] - 0.032, base[1] - 0.055),
             (base[0] + 0.085, base[1] - 0.082),
             (base[0] + 0.135, base[1] - 0.010),
             (base[0] + 0.075, base[1] + 0.052),
             (base[0] - 0.030, base[1] + 0.040)], iterations=1),
            rgba(SKIN_SHADOW, 104))                    # hypothenar plane
        # crease valley between the two heel planes (deep, bowed)
        canvas.stroke(tr, catmull([(base[0] - 0.018, base[1] + 0.042),
                                   (base[0] + 0.070, base[1] + 0.058),
                                   (base[0] + 0.148, base[1] + 0.112)],
                                  samples=5),
                      rgba(SKIN_DEEP, 150), 0.011)
        canvas.stroke(tr, catmull([(base[0] - 0.010, base[1] + 0.030),
                                   (base[0] + 0.072, base[1] + 0.046),
                                   (base[0] + 0.142, base[1] + 0.100)],
                                  samples=5),
                      rgba(mix(dorsal, SKIN_HIGH, 0.40), 72), 0.007)
        # wrist band + cuff notch shadow across the heel root
        canvas.polygon(tr, chaikin(
            [(base[0] - 0.042, base[1] - 0.060),
             (base[0] + 0.018, base[1] - 0.078),
             (base[0] + 0.026, base[1] + 0.150),
             (base[0] - 0.040, base[1] + 0.128)], iterations=1),
            rgba(SKIN_SHADOW, 96))
        canvas.stroke(tr, [(base[0] + 0.020, base[1] - 0.072),
                           (base[0] + 0.028, base[1] + 0.146)],
                      rgba(SKIN_DEEP, 140), 0.009)
        canvas.stroke(tr, catmull([(base[0] + 0.01, base[1] - 0.02),
                                   (base[0] + 0.12, base[1] + 0.05),
                                   (base[0] + 0.20, base[1] + 0.10)], samples=5),
                      rgba(SKIN_SHADOW, 110), 0.010)   # palm crease
        lengths = (0.330, 0.405, 0.372, 0.275)  # v6.8 real ratios
        root_x = (0.188, 0.202, 0.196, 0.176)   # staggered knuckle arc
        fan_y = (0.038, 0.062, 0.092, 0.118)    # uneven fan, not parallel
        for i in range(4):
            root = (base[0] + root_x[i], base[1] - 0.080 + i * 0.059)
            tip = (root[0] + lengths[i],
                   root[1] + fan_y[i] * squash)
            knuckle = (root[0] + lengths[i] * 0.36,
                       root[1] + fan_y[i] * 0.30 * squash - 0.006)
            mid = (root[0] + lengths[i] * 0.70,
                   root[1] + fan_y[i] * 0.68 * squash)
            pre = (root[0] + lengths[i] * 0.88,
                   root[1] + fan_y[i] * 0.90 * squash + 0.004)
            tone = scale(dorsal, (1.0, 1.03, 1.01, 0.94)[i])
            # fingertip contact shadow on the pocket cloth
            canvas.ellipse(tr, (tip[0] + 0.012, tip[1] + 0.020),
                           0.034, 0.020, fill=rgba((3, 5, 10), 88))
            # v6.8 segmented taper: proximal thick, joint pinch,
            # middle, distal pinch, rounded tip -- not one capsule
            _capsule(canvas, tr, [root, knuckle, mid, pre, tip],
                     (0.039, 0.037, 0.029, 0.024, 0.016), rgba(tone))
            canvas.ellipse(tr, knuckle, 0.034, 0.030, fill=rgba(tone))
            canvas.ellipse(tr, mid, 0.027, 0.024, fill=rgba(scale(tone, 0.99)))
            canvas.stroke(tr, [(root[0]+0.02, root[1]+0.030),(knuckle[0],knuckle[1]+0.028),(tip[0]-0.02,tip[1]+0.014)], rgba(SKIN_SHADOW,96), 0.016)
            canvas.stroke(tr, [(root[0]+0.02, root[1]-0.026),(knuckle[0],knuckle[1]-0.024),(mid[0],mid[1]-0.016)], rgba(mix(tone,SKIN_HIGH,0.38),78), 0.010)
            # v6.9 knuckle highlight ellipse REMOVED: at film scale
            # the four pale spots printed as dots on the fingers
            # (visible in the v6.8 pat crop); the lit ridge stroke
            # above carries the form without spot highlights
            # v6.8 two short bowed creases (MCP + PIP), centre only
            for jp, jw in ((knuckle, 0.026), (mid, 0.021)):
                canvas.stroke(tr, catmull(
                    [(jp[0] - 0.004, jp[1] - jw),
                     (jp[0] + 0.009, jp[1]),
                     (jp[0] - 0.002, jp[1] + jw)], samples=4),
                    rgba(SKIN_DEEP, 104), 0.006)
            # elongated nail plate along the distal segment + cuticle
            canvas.ellipse(tr, (tip[0] - 0.030, tip[1] - 0.006),
                           0.021, 0.011, fill=rgba((176, 130, 104), 172))
            canvas.stroke(tr, catmull(
                [(tip[0] - 0.050, tip[1] - 0.014),
                 (tip[0] - 0.054, tip[1] - 0.002),
                 (tip[0] - 0.048, tip[1] + 0.009)], samples=4),
                rgba(SKIN_DEEP, 118), 0.005)
            if i < 3:
                canvas.stroke(tr, [(root[0] + 0.06, root[1] + 0.040),
                                   (tip[0] - 0.05, tip[1] + 0.028)],
                              rgba(SKIN_DEEP, 130), 0.009)
        # v6.6 thumb: the old capsule hung below the palm as a
        # separated block.  A thenar wedge now grows out of the palm
        # heel into the thumb root, the thumb itself is a curved
        # 4-point chain (metacarpal -> proximal -> distal) tucked
        # against the palm's lower edge, and a webbing shadow groove
        # between thumb and index side sells the join.
        canvas.polygon(tr, chaikin(
            [(base[0] - 0.01, base[1] + 0.055),
             (base[0] + 0.11, base[1] + 0.085),
             (base[0] + 0.20, base[1] + 0.155),
             (base[0] + 0.13, base[1] + 0.205),
             (base[0] + 0.015, base[1] + 0.175)], iterations=2),
            rgba(scale(dorsal, 0.97)))
        # v6.7 thumb ANGLED down-right (~40 deg off the finger axis),
        # shorter and thicker than any finger, tip ending well short
        # of the fingertips -- parallel + equal length was the
        # fifth-digit read.  Webbing V shadow below separates it.
        canvas.polygon(tr, chaikin(
            [(base[0] + 0.10, base[1] + 0.13),
             (base[0] + 0.22, base[1] + 0.16),
             (base[0] + 0.20, base[1] + 0.235),
             (base[0] + 0.09, base[1] + 0.20)], iterations=1),
            rgba(SKIN_DEEP, 132))  # webbing V shadow
        _capsule(canvas, tr, [(base[0] + 0.045, base[1] + 0.105),
                              (base[0] + 0.135, base[1] + 0.175),
                              (base[0] + 0.205, base[1] + 0.238),
                              (base[0] + 0.262, base[1] + 0.288)],
                 (0.056, 0.050, 0.042, 0.031), rgba(scale(dorsal, 0.99)))
        # cylinder shading: shadow underside, lit dorsal ridge
        canvas.stroke(tr, catmull([(base[0] + 0.075, base[1] + 0.155),
                                   (base[0] + 0.165, base[1] + 0.225),
                                   (base[0] + 0.245, base[1] + 0.295)],
                                  samples=5),
                      rgba(SKIN_SHADOW, 96), 0.015)
        canvas.stroke(tr, catmull([(base[0] + 0.065, base[1] + 0.095),
                                   (base[0] + 0.150, base[1] + 0.165),
                                   (base[0] + 0.235, base[1] + 0.262)],
                                  samples=5),
                      rgba(mix(dorsal, SKIN_HIGH, 0.42), 80), 0.010)  # v6.7
        # webbing groove between thumb root and palm/index side
        canvas.stroke(tr, catmull([(base[0] + 0.115, base[1] + 0.085),
                                   (base[0] + 0.175, base[1] + 0.125),
                                   (base[0] + 0.235, base[1] + 0.150)],
                                  samples=5),
                      rgba(SKIN_DEEP, 128), 0.009)
        # interphalangeal crease, short and bowed
        canvas.stroke(tr, [(base[0] + 0.185, base[1] + 0.225),
                           (base[0] + 0.208, base[1] + 0.242),
                           (base[0] + 0.228, base[1] + 0.232)],
                      rgba(SKIN_DEEP, 92), 0.006)  # v6.7 crease across angled thumb
        canvas.ellipse(tr, (base[0] + 0.248, base[1] + 0.272),
                       0.015, 0.018, fill=rgba((176, 130, 104), 165))  # v6.7 nail at angled tip
        return
    # fingers wrap the grip edge: base behind, knuckle over, tip + nail
    # down the front face.  v6.3: the fingers floated as four separate
    # capsules because nothing connected their knuckles.  A webbing
    # knuckle BRIDGE now runs along the grip edge behind the finger
    # roots (shadow skin, mostly hidden by the fingers themselves), so
    # the row reads as one hand coming over the edge.  Fingers are
    # narrower with a longer taper, tones no longer alternate stripe-
    # wise, nails sit at the fingertip (not mid-finger white dots).
    # webbing shadow between finger roots at the edge (a dorsal bridge
    # band was tried and read as a floating plank -- removed; the palm
    # mass behind the letter already connects wrist to grip edge)
    for i in range(3):
        wf = f0 + (i + 0.5) * fstep
        wx = lerp(edge_a[0], edge_b[0], wf) - normal[0] * 0.028
        wy = lerp(edge_a[1], edge_b[1], wf) - normal[1] * 0.028
        canvas.ellipse(tr, (wx, wy), 0.034, 0.040,
                       fill=rgba(scale(SKIN, 0.70)))
    lengths = (0.118, 0.168, 0.156, 0.098)
    knuckle_h = (0.030, 0.042, 0.037, 0.024)
    fan = (-0.030, -0.010, 0.012, 0.032)
    for i in range(4):
        f = f0 + i * fstep
        lift = adjust[i] * 0.07
        ex = lerp(edge_a[0], edge_b[0], f)
        ey = lerp(edge_a[1], edge_b[1], f)
        reach = lengths[i] * (0.55 + 0.45 * curl)
        base = (ex - normal[0] * 0.030 - edge_dir[0] * 0.012,
                ey - normal[1] * 0.030 - edge_dir[1] * 0.012 - lift)
        knuckle = (ex - normal[0] * 0.014 + edge_dir[0] * fan[i] * 0.4,
                   ey - normal[1] * 0.014 + edge_dir[1] * fan[i] * 0.4
                   - knuckle_h[i] - lift * 1.6)
        mid = (ex + normal[0] * reach * 0.55 + edge_dir[0] * fan[i],
               ey + normal[1] * reach * 0.55 + edge_dir[1] * fan[i] - lift)
        # hooked tip: distal phalanx curls back toward the palm
        tip = (ex + normal[0] * (reach - 0.018)
               + edge_dir[0] * fan[i] * 1.6,
               ey + normal[1] * (reach - 0.018)
               + edge_dir[1] * fan[i] * 1.6 - lift * 0.4)
        # one skin family, slight per-finger value drift only (the old
        # alternating tones striped like bandages)
        tone = scale(SKIN, (0.97, 1.0, 0.99, 0.95)[i])
        # v6.2: fingertip pad contact shadow on the paper first, so the
        # finger presses the envelope instead of floating over it
        canvas.ellipse(tr, (tip[0] + normal[0] * 0.016,
                            tip[1] + normal[1] * 0.016),
                       0.030, 0.023, fill=rgba((92, 70, 52), 80))
        _capsule(canvas, tr, [base, knuckle], (0.040, 0.042),
                 rgba(scale(tone, 0.86)))
        # harder taper + a distinct distal segment: knuckle -> mid ->
        # pre-tip -> hooked tip, widths stepping down like phalanges
        pre_tip = (lerp(mid[0], tip[0], 0.62), lerp(mid[1], tip[1], 0.62))
        # v6.4 smooth taper, no bead ellipses at joints (they made
        # segmented caterpillar fingers); joint read comes from the
        # bend + one short crease + dorsal highlight
        _capsule(canvas, tr, [knuckle, mid, pre_tip, tip],
                 (0.040, 0.035, 0.029, 0.020), rgba(tone))
        canvas.ellipse(tr, knuckle, 0.039, 0.036, fill=rgba(tone))
        # shadow-side plane: a soft wide stroke down one side so the
        # finger is a cylinder in light, not a flat capsule
        canvas.stroke(tr, [(knuckle[0] + edge_dir[0] * 0.024,
                            knuckle[1] + edge_dir[1] * 0.024),
                           (mid[0] + edge_dir[0] * 0.019,
                            mid[1] + edge_dir[1] * 0.019),
                           (tip[0] + edge_dir[0] * 0.010,
                            tip[1] + edge_dir[1] * 0.010)],
                      rgba(SKIN_SHADOW, 74), 0.020)
        canvas.ellipse(tr, (knuckle[0] - edge_dir[0] * 0.014,
                            knuckle[1] - 0.020),
                       0.026, 0.016, fill=rgba(SKIN_HIGH, 42))
        # separation groove + shadow side, highlight ridge on lit side
        canvas.stroke(tr, [(knuckle[0] + edge_dir[0] * 0.040,
                            knuckle[1] + edge_dir[1] * 0.040),
                           (tip[0] + edge_dir[0] * 0.023,
                            tip[1] + edge_dir[1] * 0.023)],
                      rgba(SKIN_DEEP, 92), 0.008)
        canvas.stroke(tr, [(knuckle[0] - edge_dir[0] * 0.030,
                            knuckle[1] - edge_dir[1] * 0.030),
                           (mid[0] - edge_dir[0] * 0.024,
                            mid[1] - edge_dir[1] * 0.024)],
                      rgba(SKIN_HIGH, 80), 0.010)
        # v6.4 joint creases: ONE short crease per joint, centre 55%
        # of the width only, low alpha, bowed toward the fingertip.
        # Full-width double lines at three joints printed as rings /
        # segment cuts around a sausage.
        for jp, jw in ((knuckle, 0.021), (mid, 0.018)):
            c0 = (jp[0] + normal[0] * 0.012, jp[1] + normal[1] * 0.012)
            canvas.stroke(tr, catmull(
                [(c0[0] - edge_dir[0] * jw, c0[1] - edge_dir[1] * jw),
                 (c0[0] + normal[0] * 0.007, c0[1] + normal[1] * 0.007),
                 (c0[0] + edge_dir[0] * jw, c0[1] + edge_dir[1] * jw)],
                samples=4), rgba(SKIN_DEEP, 72), 0.005)
            # dorsal knuckle highlight just behind the crease
            canvas.ellipse(tr, (jp[0] - normal[0] * 0.016
                                - edge_dir[0] * 0.008,
                                jp[1] - normal[1] * 0.016
                                - edge_dir[1] * 0.008),
                           0.020, 0.013, fill=rgba(SKIN_HIGH, 46))
        # nail v6.3: AT the fingertip, elongated along the finger,
        # skin-toned plate (not a white dot mid-finger), cuticle arc
        # behind it, no specular dot
        nail_c = (tip[0] - normal[0] * 0.020, tip[1] - normal[1] * 0.020)
        nail_pts = []
        for k in range(13):
            t = k / 12 * math.tau
            lx, ly = math.cos(t) * 0.0095, math.sin(t) * 0.016
            nail_pts.append((nail_c[0] + edge_dir[0] * lx + normal[0] * ly,
                             nail_c[1] + edge_dir[1] * lx + normal[1] * ly))
        canvas.polygon(tr, nail_pts, rgba((202, 158, 132), 196))
        canvas.stroke(tr, catmull(
            [(nail_c[0] - edge_dir[0] * 0.010 - normal[0] * 0.013,
              nail_c[1] - edge_dir[1] * 0.010 - normal[1] * 0.013),
             (nail_c[0] - normal[0] * 0.018, nail_c[1] - normal[1] * 0.018),
             (nail_c[0] + edge_dir[0] * 0.010 - normal[0] * 0.013,
              nail_c[1] + edge_dir[1] * 0.010 - normal[1] * 0.013)],
            samples=4), rgba(SKIN_DEEP, 120), 0.005)
    # thumb pressing the front face: short, thick, thenar mound at its
    # base connecting to the wrist (v6 thumb was a long thin sausage
    # floating on the envelope)
    # v6.3 thumb: shorter reach onto the paper, angled diagonally
    # (tip pulled toward the index side), harder taper, nail at the
    # tip end.  The old thumb was a long vertical sausage reaching
    # halfway down the envelope, detached from the finger row.
    # thumb built in ENVELOPE local frame (v6.3): root behind the grip
    # edge near the index finger, tip pressing DOWN the front face.
    # The old wrist-relative construction inverted at some angles and
    # printed as a flat rectangle stump with the nail at the wrong end.
    # v6.4 root buried further behind the grip edge and under the
    # index finger, drawn in shadow with no root cap ellipse -- the
    # old exposed cap was the lump left of the index finger
    thumb_root = (lerp(edge_a[0], edge_b[0], 0.270) - normal[0] * 0.018,
                  lerp(edge_a[1], edge_b[1], 0.270) - normal[1] * 0.018)
    thumb_tip = (lerp(edge_a[0], edge_b[0], 0.315) + normal[0] * 0.115,
                 lerp(edge_a[1], edge_b[1], 0.315) + normal[1] * 0.115)
    thumb_base = thumb_root
    # thumb pad contact shadow on the paper
    canvas.ellipse(tr, (thumb_tip[0] + normal[0] * 0.014,
                        thumb_tip[1] + normal[1] * 0.014),
                   0.034, 0.025, fill=rgba((92, 70, 52), 78))
    thumb_mid = (lerp(thumb_root[0], thumb_tip[0], 0.52)
                 - edge_dir[0] * 0.018,
                 lerp(thumb_root[1], thumb_tip[1], 0.52)
                 - edge_dir[1] * 0.018)
    _capsule(canvas, tr, [thumb_root, thumb_mid],
             (0.030, 0.040), rgba(scale(SKIN, 0.86)))  # crossing the edge
    canvas.ellipse(tr, thumb_root, 0.030, 0.028,
                   fill=rgba(scale(SKIN, 0.86)))  # round, tucked at edge
    _capsule(canvas, tr, [thumb_mid, thumb_tip],
             (0.041, 0.029), rgba(scale(SKIN, 0.98)))
    canvas.ellipse(tr, thumb_mid, 0.040, 0.037,
                   fill=rgba(scale(SKIN, 0.98)))
    # shadow side + joint crease across the thumb's bend
    canvas.stroke(tr, [(thumb_mid[0] + 0.026, thumb_mid[1] - 0.01),
                       (thumb_tip[0] + 0.018, thumb_tip[1] - 0.008)],
                  rgba(SKIN_SHADOW, 72), 0.018)
    canvas.stroke(tr, [(thumb_mid[0] - 0.020, thumb_mid[1] + 0.010),
                       (thumb_mid[0] + 0.018, thumb_mid[1] - 0.016)],
                  rgba(SKIN_DEEP, 64), 0.006)           # thumb joint crease
    # nail at the tip, elongated along the thumb direction
    tdx, tdy = thumb_tip[0] - thumb_mid[0], thumb_tip[1] - thumb_mid[1]
    tn = math.hypot(tdx, tdy) or 1e-9
    tdx, tdy = tdx / tn, tdy / tn
    nail_c = (thumb_tip[0] - tdx * 0.020, thumb_tip[1] - tdy * 0.020)
    nail_pts = []
    for k in range(13):
        t = k / 12 * math.tau
        lx, ly = math.cos(t) * 0.011, math.sin(t) * 0.017
        nail_pts.append((nail_c[0] - tdy * lx + tdx * ly,
                         nail_c[1] + tdx * lx + tdy * ly))
    canvas.polygon(tr, nail_pts, rgba((202, 158, 132), 196))
    canvas.stroke(tr, [thumb_mid,
                       (thumb_tip[0] - tdx * 0.045,
                        thumb_tip[1] - tdy * 0.045)],
                  rgba(SKIN_HIGH, 70), 0.011)


def draw_open_hand(canvas, tr, wrist, curl=0.25):
    """Relaxed open hand, dorsal side to camera (v6.5 rebuild).

    The v6.4 hand was a pale paddle: flat SKIN-albedo palm polygon
    wider than the wrist, four equal pale capsules, white nail dots.
    Now: night dorsal value (darker than face key plane), palm
    narrower than the knuckle row with a shadow heel and lit
    metacarpal ridges, fingers slimmer with stronger taper, wider
    root spacing, cylinder shadow/ridge per finger, deep separation
    grooves, small skin-toned nails, thumb opposed with thenar mass.
    """
    dorsal = scale(SKIN, 0.71)  # v6.5 QC: still pale at pocket closeup scale
    palm_c = (wrist[0] + 0.035, wrist[1] + 0.105)
    # wrist-to-palm shadow wedge so hand grows out of the cuff
    canvas.polygon(tr, chaikin(
        [(wrist[0] - 0.062, wrist[1] - 0.03),
         (wrist[0] + 0.085, wrist[1] - 0.015),
         (palm_c[0] + 0.075, palm_c[1] + 0.09),
         (palm_c[0] - 0.085, palm_c[1] + 0.07)], iterations=1),
        rgba(scale(dorsal, 0.88)))
    palm = [(wrist[0] - 0.048, wrist[1] - 0.005),
            (wrist[0] + 0.098, wrist[1] + 0.01),
            (palm_c[0] + 0.082, palm_c[1] + 0.095),
            (palm_c[0] + 0.048, palm_c[1] + 0.168),
            (palm_c[0] - 0.062, palm_c[1] + 0.158),
            (palm_c[0] - 0.088, palm_c[1] + 0.045)]
    canvas.polygon(tr, chaikin(palm, iterations=2), rgba(dorsal))
    # shadow heel (thumb side) + lit dorsal ridge toward knuckles
    canvas.polygon(tr, chaikin(
        [(palm_c[0] - 0.085, palm_c[1] - 0.02),
         (palm_c[0] - 0.02, palm_c[1] + 0.01),
         (palm_c[0] - 0.03, palm_c[1] + 0.15),
         (palm_c[0] - 0.075, palm_c[1] + 0.12)], iterations=1),
        rgba(SKIN_SHADOW, 88))
    for rx in (-0.038, 0.012, 0.055):
        canvas.stroke(tr, catmull(
            [(palm_c[0] + rx, palm_c[1] + 0.015),
             (palm_c[0] + rx + 0.008, palm_c[1] + 0.085),
             (palm_c[0] + rx + 0.012, palm_c[1] + 0.148)], samples=5),
            rgba(mix(dorsal, SKIN_HIGH, 0.30), 62), 0.010)
    # knuckle-row shadow where fingers leave the palm
    canvas.stroke(tr, catmull(
        [(palm_c[0] - 0.062, palm_c[1] + 0.145),
         (palm_c[0], palm_c[1] + 0.162),
         (palm_c[0] + 0.058, palm_c[1] + 0.148)], samples=5),
        rgba(SKIN_DEEP, 92), 0.012)
    lengths = (0.238, 0.282, 0.260, 0.190)
    curls = (0.55, 0.75, 0.95, 1.25)      # pinky curls most (cascade)
    for i in range(4):
        root = (palm_c[0] - 0.062 + i * 0.052,
                palm_c[1] + 0.150 - abs(i - 1.5) * 0.014)
        bend = (0.025 + curl * 0.085) * curls[i]
        knuckle = (root[0] + bend * 0.30, root[1] + lengths[i] * 0.40)
        mid = (root[0] + bend * 0.68, root[1] + lengths[i] * 0.72)
        tip = (root[0] + bend, root[1] + lengths[i] * (1 - curl * 0.10))
        tone = scale(dorsal, (1.0, 1.04, 1.01, 0.93)[i])
        _capsule(canvas, tr, [root, knuckle, mid, tip],
                 (0.039, 0.037, 0.029, 0.019), rgba(tone))
        # cylinder form: shadow side away from key, lit ridge facing it
        canvas.stroke(tr, [(root[0] - 0.024, root[1] + 0.03),
                           (knuckle[0] - 0.022, knuckle[1]),
                           (tip[0] - 0.012, tip[1] - 0.02)],
                      rgba(SKIN_SHADOW, 92), 0.014)
        canvas.stroke(tr, [(root[0] + 0.020, root[1] + 0.03),
                           (knuckle[0] + 0.018, knuckle[1]),
                           (mid[0] + 0.013, mid[1])],
                      rgba(mix(tone, SKIN_HIGH, 0.40), 76), 0.009)
        canvas.ellipse(tr, (knuckle[0] + 0.008, knuckle[1] - 0.014),
                       0.020, 0.013, fill=rgba(SKIN_HIGH, 44))
        if i < 3:
            canvas.stroke(tr, [(root[0] + 0.030, root[1] + 0.030),
                               (tip[0] + 0.020, tip[1] - 0.030)],
                          rgba(SKIN_DEEP, 158), 0.009)
        canvas.stroke(tr, [(mid[0] - 0.024, mid[1]), (mid[0] + 0.024, mid[1])],
                      rgba(SKIN_DEEP, 82), 0.006)
        canvas.ellipse(tr, (tip[0] - 0.006, tip[1] - 0.024), 0.010, 0.015,
                       fill=rgba((176, 130, 104), 165))
    # v6.6 thumb opposed on the shadow side: thenar WEDGE grown from
    # inside the palm (the old ellipse + 3-point capsule read as a
    # separated block beside the palm), curved 4-point chain with
    # metacarpal buried in the wedge, webbing shadow in the V between
    # thumb and index root, joint crease, nail aligned to the distal.
    canvas.polygon(tr, chaikin(
        [(palm_c[0] - 0.005, palm_c[1] - 0.01),
         (palm_c[0] - 0.075, palm_c[1] + 0.03),
         (palm_c[0] - 0.118, palm_c[1] + 0.115),
         (palm_c[0] - 0.085, palm_c[1] + 0.165),
         (palm_c[0] - 0.028, palm_c[1] + 0.135),
         (palm_c[0] - 0.012, palm_c[1] + 0.06)], iterations=2),
        rgba(scale(dorsal, 0.96)))
    # webbing shadow filling the thumb/index V (drawn before thumb so
    # the thumb overlaps its outer edge)
    canvas.polygon(tr, chaikin(
        [(palm_c[0] - 0.062, palm_c[1] + 0.135),
         (palm_c[0] - 0.105, palm_c[1] + 0.175),
         (palm_c[0] - 0.072, palm_c[1] + 0.205),
         (palm_c[0] - 0.048, palm_c[1] + 0.165)], iterations=1),
        rgba(SKIN_DEEP, 118))
    _capsule(canvas, tr, [(palm_c[0] - 0.058, palm_c[1] + 0.045),
                          (palm_c[0] - 0.108, palm_c[1] + 0.118),
                          (palm_c[0] - 0.130, palm_c[1] + 0.190),
                          (palm_c[0] - 0.116, palm_c[1] + 0.264)],
             (0.050, 0.044, 0.036, 0.026), rgba(scale(dorsal, 0.98)))
    # cylinder form: shadow outer edge, lit ridge toward the key
    canvas.stroke(tr, catmull([(palm_c[0] - 0.105, palm_c[1] + 0.07),
                               (palm_c[0] - 0.148, palm_c[1] + 0.155),
                               (palm_c[0] - 0.132, palm_c[1] + 0.245)],
                              samples=6),
                  rgba(SKIN_SHADOW, 92), 0.014)
    canvas.stroke(tr, catmull([(palm_c[0] - 0.062, palm_c[1] + 0.075),
                               (palm_c[0] - 0.102, palm_c[1] + 0.150),
                               (palm_c[0] - 0.104, palm_c[1] + 0.235)],
                              samples=6),
                  rgba(mix(dorsal, SKIN_HIGH, 0.42), 78), 0.009)
    # MCP + IP creases, short centre marks only
    for cx_, cy_ in ((-0.122, 0.168), (-0.124, 0.222)):
        canvas.stroke(tr, [(palm_c[0] + cx_ - 0.020, palm_c[1] + cy_),
                           (palm_c[0] + cx_, palm_c[1] + cy_ + 0.008),
                           (palm_c[0] + cx_ + 0.020, palm_c[1] + cy_ + 0.002)],
                      rgba(SKIN_DEEP, 88), 0.006)
    canvas.ellipse(tr, (palm_c[0] - 0.114, palm_c[1] + 0.246),
                   0.012, 0.017, fill=rgba((176, 130, 104), 165))


def _scarf_wrap(canvas, tr, pose):
    """v6.1 wrap construction, not a red donut.

    Two bands CROSS diagonally: the back band rides high on the left
    and dives under on the right; the front band crosses over it the
    other way and ends in an offset knot low on the chest side, from
    which the front tail hangs with a twist.  Uneven top edge, a dark
    underside where the chin shadows it, fold creases following the
    crossing direction, highlight only on the crossing fold.
    """
    nx, ny = pose.neck[0] + 0.03, pose.neck[1] + 0.015
    # v6.3 neck-join bridge: the head sprite's neck column showed as a
    # horizontal tan sliver between the wrap's bottom edge and the coat
    # top.  A coat collar wedge now sits UNDER the wrap bands (drawn
    # first here, bands overlap its top) and fills that gap with coat
    # value + lapel V, so the join reads scarf -> collar -> coat.
    collar = [(nx - 0.37, ny + 0.10), (nx + 0.37, ny + 0.10),
              (nx + 0.40, ny + 0.38), (nx + 0.10, ny + 0.32),
              (nx - 0.02, ny + 0.43), (nx - 0.16, ny + 0.32),
              (nx - 0.40, ny + 0.38)]
    canvas.polygon(tr, chaikin(collar, iterations=1),
                   rgba(scale(COAT, 0.62)))
    # lapel edges + shadow where the wrap presses the collar
    canvas.stroke(tr, catmull([(nx - 0.34, ny + 0.16),
                               (nx - 0.14, ny + 0.30),
                               (nx - 0.02, ny + 0.44)], samples=5),
                  rgba(scale(COAT, 0.38), 190), 0.014)
    canvas.stroke(tr, catmull([(nx + 0.36, ny + 0.16),
                               (nx + 0.14, ny + 0.28),
                               (nx + 0.02, ny + 0.42)], samples=5),
                  rgba(mix(COAT, KEY_LIGHT, 0.30), 120), 0.011)
    canvas.ellipse(tr, (nx, ny + 0.20), 0.36, 0.055,
                   fill=rgba(scale(COAT, 0.30), 120))
    # chin shadow pool on top of the wrap
    canvas.ellipse(tr, (nx + 0.02, ny - 0.045), 0.27, 0.075,
                   fill=rgba(SCARF_DARK, 196))
    # back band: high left, diving right (mostly shadow value)
    back = [(nx - 0.335, ny - 0.055), (nx - 0.14, ny - 0.115),
            (nx + 0.10, ny - 0.085), (nx + 0.315, ny + 0.015),
            (nx + 0.27, ny + 0.115), (nx + 0.02, ny + 0.055),
            (nx - 0.24, ny + 0.075), (nx - 0.345, ny + 0.045)]
    canvas.polygon(tr, chaikin(back, iterations=2),
                   rgba(scale(SCARF_DARK, 1.12)))
    # front crossing band: low left, rising right, lit value; its top
    # edge is deliberately uneven (cloth, not a torus)
    # v6.3: bottom edge dropped unevenly (+0.19..+0.27) so the band
    # overlaps the collar bridge with no straight horizontal seam
    # v6.5 top edge slopes diagonally (low left -> high right where it
    # crosses to the knot) instead of a level torus rim
    front = [(nx - 0.315, ny + 0.115), (nx - 0.16, ny + 0.085),
             (nx + 0.02, ny + 0.070), (nx + 0.20, ny + 0.028),
             (nx + 0.325, ny + 0.055), (nx + 0.30, ny + 0.21),
             (nx + 0.12, ny + 0.265), (nx - 0.08, ny + 0.235),
             (nx - 0.24, ny + 0.26), (nx - 0.305, ny + 0.205)]
    canvas.polygon(tr, chaikin(front, iterations=2),
                   rgba(scale(mix(mix(SCARF, SCARF_DARK, 0.26), (96, 74, 84), 0.16), 0.94)))  # v6.6
    # v6.2 top-band cloth breakup: the smooth chaikin band read as a
    # donut/torus in closeup.  Breakup comes from VALUE, not silhouette
    # bumps (ellipse lobes and crossing twist bands were inspected at
    # hero scale and read as red ruffles / X pattern -- removed):
    # soft vertical fold shadows of uneven width/depth inside the
    # band, a lit ridge beside each fold, side pinch wedges, and the
    # already-uneven top edge points of the front band polygon.
    for fx, fw, alpha in ((-0.20, 0.062, 46), (-0.045, 0.078, 58),
                          (0.115, 0.058, 44), (0.235, 0.068, 52)):
        fold = [(nx + fx - fw, ny + 0.045), (nx + fx + fw * 0.4, ny + 0.055),
                (nx + fx + fw * 0.7 + 0.055, ny + 0.20),
                (nx + fx - fw * 0.5 + 0.055, ny + 0.21)]  # v6.5 diagonal
        canvas.polygon(tr, chaikin(fold, iterations=1),
                       rgba(SCARF_DARK, alpha))
        canvas.stroke(tr, catmull([(nx + fx + fw * 0.55, ny + 0.055),
                                   (nx + fx + fw * 0.85 + 0.028, ny + 0.13),
                                   (nx + fx + fw * 0.8 + 0.055, ny + 0.20)], samples=5),
                      rgba(mix(SCARF, KEY_LIGHT, 0.34), 54), 0.010)
    # one soft diagonal twist shadow where the front band crosses under
    # the knot side
    canvas.stroke(tr, catmull([(nx + 0.10, ny + 0.05), (nx + 0.17, ny + 0.13),
                               (nx + 0.22, ny + 0.21)], samples=5),
                  rgba(SCARF_DARK, 66), 0.013)
    # fold wedges pinching at the sides where the wrap turns away
    for sx, sgn in ((-0.295, -1), (0.30, 1)):
        wedge = [(nx + sx, ny + 0.06), (nx + sx - sgn * 0.075, ny + 0.13),
                 (nx + sx, ny + 0.20)]
        canvas.polygon(tr, wedge, rgba(SCARF_DARK, 110))
        canvas.stroke(tr, [(nx + sx, ny + 0.06),
                           (nx + sx - sgn * 0.075, ny + 0.13)],
                      rgba(mix(SCARF, KEY_LIGHT, 0.35), 80), 0.009)
    # shadow the front band throws on the back band / coat below
    canvas.stroke(tr, catmull([(nx - 0.29, ny + 0.185),
                               (nx - 0.02, ny + 0.225),
                               (nx + 0.27, ny + 0.20)], samples=6),
                  rgba(SCARF_DARK, 175), 0.020)
    # crossing fold highlight (only here -- selective, not a ring)
    # v6.2: broken highlight segments, not one smooth ring line
    # v6.5 highlights run diagonally with the crossing fold, short and
    # broken -- horizontal segments completed the donut ring
    for hx0, hy0, hx1, hy1 in ((-0.22, 0.115, -0.08, 0.085),
                               (0.04, 0.082, 0.19, 0.045)):
        canvas.stroke(tr, catmull([(nx + hx0, ny + hy0),
                                   (nx + (hx0 + hx1) / 2, ny + (hy0 + hy1) / 2 + 0.012),
                                   (nx + hx1, ny + hy1)], samples=5),
                      rgba(mix(SCARF, KEY_LIGHT, 0.40), 92), 0.012)
    canvas.stroke(tr, catmull([(nx - 0.28, ny - 0.040),
                               (nx - 0.10, ny - 0.078),
                               (nx + 0.08, ny - 0.062)], samples=5),
                  rgba(mix(SCARF, KEY_LIGHT, 0.26), 80), 0.011)
    # fold creases following the diagonal crossing, varied lengths
    for fx, fy, ln in ((-0.24, 0.06, 0.13), (-0.10, 0.09, 0.11),
                       (0.05, 0.07, 0.14), (0.18, 0.05, 0.10)):
        canvas.stroke(tr, catmull([(nx + fx, ny + fy),
                                   (nx + fx + 0.045, ny + fy + ln * 0.55),
                                   (nx + fx + 0.03, ny + fy + ln)],
                                  samples=5),
                      rgba(SCARF_DARK, 52), 0.010)
    # v6.2: dry-brush strokes across the band removed -- at hero scale
    # they printed as a jagged red fringe along the band's lower edge;
    # fold value shapes above carry the cloth breakup now
    # knot: offset right and low, a twisted lump with a lit ridge and
    # a dark pinch where the tail exits
    kx, ky = nx + 0.215, ny + 0.185
    # v6.2 knot as two twisted lobes crossing, not one smooth ellipse
    canvas.ellipse(tr, (kx - 0.032, ky - 0.016), 0.074, 0.052,
                   fill=rgba(scale(SCARF, 0.88)))
    canvas.ellipse(tr, (kx + 0.034, ky + 0.020), 0.070, 0.055,
                   fill=rgba(mix(SCARF, KEY_LIGHT, 0.12)))
    canvas.stroke(tr, catmull([(kx - 0.09, ky + 0.045), (kx - 0.01, ky - 0.005),
                               (kx + 0.085, ky - 0.045)], samples=5),
                  rgba(SCARF_DARK, 160), 0.012)
    canvas.stroke(tr, catmull([(kx - 0.085, ky - 0.045),
                               (kx - 0.01, ky + 0.01),
                               (kx + 0.075, ky + 0.055)], samples=5),
                  rgba(mix(SCARF, KEY_LIGHT, 0.42), 118), 0.013)
    canvas.stroke(tr, catmull([(kx - 0.07, ky + 0.06),
                               (kx + 0.01, ky + 0.015),
                               (kx + 0.08, ky - 0.04)], samples=5),
                  rgba(SCARF_DARK, 122), 0.011)
    canvas.ellipse(tr, (kx - 0.015, ky + 0.065), 0.055, 0.030,
                   fill=rgba(SCARF_DARK, 150))
    # front tail from the knot, narrower, with a longitudinal twist
    # stripe (lit half / shadow half) via _ribbon shading
    tail = [(kx - 0.01, ky + 0.05), (kx + 0.035, ky + 0.32),
            (kx - 0.005, ky + 0.58 + pose.bob * 0.4)]
    _ribbon(canvas, tr, tail, 0.155, 0.125,
            scale(mix(SCARF, SCARF_DARK, 0.24), 0.94), SCARF_DARK, seed=9)  # v6.6


def draw_shadow(canvas, tr, pose):
    """Contact shadow: dark pool under planted feet, lighter under swing."""
    for leg in (pose.leg_far, pose.leg_near):
        cx = (leg.heel[0] + leg.toe[0]) / 2
        alpha = int(150 * leg.contact + 45)
        rx = 0.42 if leg.contact else 0.30
        canvas.ellipse(tr, (cx, 7.27), rx, 0.055,
                       fill=rgba((2, 4, 9), alpha))
    canvas.ellipse(tr, (pose.hip[0], 7.28), 0.85, 0.07,
                   fill=rgba((2, 4, 9), 70))


def draw_body(canvas, tr, pose, cloth, head, env=None, show_envelope=True):
    """Draw the full figure.  env = EnvelopeState or None (carry)."""
    # far side first, in shadow
    _leg(canvas, tr, pose.leg_far, far=True)
    _arm(canvas, tr, pose.arm_far, far=True)
    # far hand: relaxed fist-ish blob with finger separations
    fw = pose.arm_far.end
    # v6.5 far hand: tapered dorsal mass in shadow, not an oval blob
    canvas.polygon(tr, chaikin(
        [(fw[0] - 0.055, fw[1] - 0.01), (fw[0] + 0.075, fw[1] + 0.005),
         (fw[0] + 0.082, fw[1] + 0.13), (fw[0] + 0.045, fw[1] + 0.225),
         (fw[0] - 0.015, fw[1] + 0.235), (fw[0] - 0.062, fw[1] + 0.12)],
        iterations=2), rgba(scale(SKIN, 0.56)))
    canvas.stroke(tr, [(fw[0] + 0.058, fw[1] + 0.03),
                       (fw[0] + 0.062, fw[1] + 0.16)],
                  rgba(mix(SKIN, RIM_LIGHT, 0.30), 70), 0.010)
    for k in range(3):
        canvas.stroke(tr, [(fw[0] - 0.032 + k * 0.042, fw[1] + 0.075),
                           (fw[0] - 0.026 + k * 0.042, fw[1] + 0.205)],
                      rgba(SKIN_DEEP, 140), 0.009)
    # streaming scarf tail behind the coat
    _ribbon(canvas, tr, cloth.scarf, 0.27, 0.18,
            scale(mix(SCARF, SCARF_DARK, 0.24), 0.86), SCARF_DARK, seed=7)  # v6.6
    # near leg (thigh under the skirt, shin/shoe below the hem)
    _leg(canvas, tr, pose.leg_near, far=False)
    # coat + tailoring
    S = _coat(canvas, tr, pose, cloth)
    # pocket panel/flap base (envelope clips behind the panel)
    flap_lift = env.pocket_flap if env else 0.0
    mouth_a, mouth_b = _pocket_and_flap(canvas, tr, pose, flap_lift, S)

    # near arm: wrist from the envelope action or the walk carry
    if env is not None:
        wrist = (env.wrist[0] + pose.hip[0], env.wrist[1] + pose.bob)
        shoulder = pose.joints["shoulder_near"]
        # v6.9 elbow thrown back behind the torso (matches walk
        # carry pose) so pocket/pat forearm diagonals forward from a
        # visible elbow point instead of merging with the coat column;
        # it eases slightly forward as the hand drops to the pocket
        elbow = (shoulder[0] - 0.22 + 0.08 * clamp(
                     (wrist[1] - 3.0) / 0.7, 0.0, 1.0),
                 shoulder[1] + 1.08)
        from character.skeleton import Limb
        arm_near = Limb(root=shoulder, mid=elbow, end=wrist)
        centre = (env.centre[0] + pose.hip[0], env.centre[1] + pose.bob)
        angle, curl, adjust, pat = env.angle, env.curl, env.adjust, env.pat
        flap = env.flap_lift
    else:
        arm_near = pose.arm_near
        wrist = arm_near.end
        centre = (wrist[0] + 0.21, wrist[1] - 0.03)
        angle = -10.0 + 3.0 * math.sin(pose.phase * math.tau)
        curl, adjust, pat, flap = 0.85, (0, 0, 0, 0), 0.0, 0.0
    _arm(canvas, tr, arm_near, far=False)

    if show_envelope and (env is None or env.visible > 0.08):
        draw_profile_grip(canvas, tr, centre, angle, wrist,
                          curl=curl, adjust=adjust, pat=pat, layer="behind")
        if env is not None and env.visible < 0.98:
            # clip the letter behind the pocket panel: only the part
            # above the mouth line shows
            layer = Canvas(canvas.w, canvas.h, ss=canvas.ss, bg=(0, 0, 0, 0))
            draw_envelope_body(layer, tr, centre, angle, flap)
            mask = Image.new("L", canvas.img.size, 0)
            md = ImageDraw.Draw(mask)
            top = -2.0
            md.polygon(tr.pts([(mouth_a[0] - 1.2, top), (mouth_b[0] + 1.2, top),
                               (mouth_b[0] + 1.2, mouth_b[1] + 0.02),
                               (mouth_a[0] - 1.2, mouth_a[1] + 0.02)]),
                       fill=255)
            alpha = Image.composite(layer.img.split()[3],
                                    Image.new("L", canvas.img.size, 0), mask)
            layer.img.putalpha(alpha)
            canvas.img.alpha_composite(layer.img)
            # flap redrawn over the letter's top corner
            _pocket_and_flap(canvas, tr, pose, flap_lift, S)
        else:
            draw_envelope_body(canvas, tr, centre, angle, flap)
        draw_profile_grip(canvas, tr, centre, angle, wrist,
                          curl=curl, adjust=adjust, pat=pat)
    elif env is not None:
        # letter inside: withdraw open, then flat palm for the pat
        if pat > 0.25:
            draw_profile_grip(canvas, tr, centre, angle, wrist,
                              curl=curl, adjust=adjust, pat=pat)
        else:
            draw_open_hand(canvas, tr, wrist, curl=curl)
    else:
        # Phase 6: envelope pocketed, arm swinging free -- the near
        # hand must still exist (Phase 5 drew nothing here)
        draw_open_hand(canvas, tr, wrist, curl=0.42)

    # head, then scarf wrap over the neck join
    _paste_head(canvas, tr, pose, head)
    _scarf_wrap(canvas, tr, pose)
