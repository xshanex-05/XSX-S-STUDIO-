"""Head construction: planes, features, hair, fedora.

Draw order is sculptural, back to front:
  neck/shoulders -> back hair -> face silhouette -> form planes ->
  painterly brushwork -> stubble -> nose / mouth / eyes / brows / ear ->
  sideburn -> brim shadow -> fedora -> rim light.

Every feature reads its position from the FaceRig landmarks, so one
drawing routine serves front, three-quarter and profile, and every
expression preset, without per-view special-case art.
"""
from __future__ import annotations

import math
import random

from character.face_rig import FaceRig
from core.color_pipeline import (COAT, COAT_DARK, HAIR, HAT, HAT_BAND, HAT_DARK,
                                 IRIS, LIP_LINE, LIP_LOWER, LIP_UPPER, SCARF,
                                 SCARF_DARK, SKIN, SKIN_DEEP, SKIN_HIGH,
                                 SKIN_LIGHT, SKIN_SHADOW, clamp, lerp, mix, rgba,
                                 scale)
from core.renderer import bez, catmull, chain, chaikin
from rendering.lighting import LightRig
from rendering.painterly import brush_form, hatch

LIGHT = LightRig()


def _offset(p, dx, dy):
    return (p[0] + dx, p[1] + dy)


def _ellipse_pts(centre, rx, ry, n=24):
    return [(centre[0] + rx * math.cos(i / n * math.tau),
             centre[1] + ry * math.sin(i / n * math.tau)) for i in range(n)]


# --------------------------------------------------------------------------
# Neck, shoulders, scarf
# --------------------------------------------------------------------------
def _neck_and_shoulders(canvas, tr, rig):
    m, yaw = rig.marks, rig.yaw
    # scarf tail is Phase 3 cloth work; the Phase 1 portrait keeps only
    # the neck wrap so nothing distracts from the face
    # neck: trapezius slope into shoulders, shadowed under the jaw
    na, nb = m["neck_a"], m["neck_b"]
    neck = [(na[0] + 0.045, na[1]), (nb[0] - 0.045, nb[1]),
            (nb[0] + 0.10, 2.02), (na[0] - 0.10, 2.02)]  # v6.7 tapered
    canvas.polygon(tr, neck, LIGHT.plane(SKIN, -0.78))  # v6.7 neck in shadow
    canvas.soft_polygon(tr, [(na[0] - 0.05, 1.58), (nb[0] + 0.05, 1.58),
                             (nb[0] + 0.02, 1.82), (na[0] - 0.02, 1.82)],
                        rgba(SKIN_DEEP, 150), blur=8)
    # sternocleidomastoid edge + Adam's apple hint in profile
    canvas.stroke(tr, chain(bez((m["ear_a"][0] + 0.06, 1.30),
                                (na[0] + 0.10, 1.66), (na[0] + 0.16, 1.92),
                                (na[0] + 0.20, 2.10))),
                  rgba(SKIN_SHADOW, 150), 0.018)
    if yaw > 0.6:
        ax = lerp(nb[0], 0.30, (yaw - 0.6) / 0.4)
        # v6.2: soft throat shadow, not a floating chevron mark
        canvas.soft_polygon(tr, _ellipse_pts((ax + 0.01, 1.88), 0.045, 0.075),
                            rgba(SKIN_SHADOW, 105), blur=5)
    # coat shoulders + collar
    coat = [(-1.05, 2.42), (-0.76, 1.99), (-0.37, 1.865), (0.37, 1.865),
            (0.82, 2.01), (1.05, 2.42)]  # v6.7 shoulders raised to scarf
    canvas.polygon(tr, coat, rgba(COAT_DARK))
    collar = [(-0.42, 1.885), (-0.12, 2.14), (0.16, 2.22), (0.46, 1.945),
              (0.31, 1.865), (-0.05, 2.00), (-0.30, 1.825)]
    canvas.polygon(tr, collar, LIGHT.plane(scale(COAT, 0.72), 0.18))
    # v6.6 portrait scarf cloth softness: v6.5 bands were thick,
    # saturated, chaikin-2 smooth with vertical fold ridges crossed
    # by a horizontal highlight -- a red cushion / plaid pillow.
    # Now: thinner bands with a sagging top edge (cloth hangs between
    # the neck sides, rises only at the knot), desaturated night
    # value, soft diagonal fold MASSES (blurred, no hard fold lines),
    # short broken dry-brush strokes along the wrap direction, and a
    # twisted knot band instead of two ellipse balls.
    scarf_base = scale(mix(mix(SCARF, SCARF_DARK, 0.38), (96, 74, 84), 0.32), 0.88)  # v6.6 night-desaturated
    scarf_lit = mix(scarf_base, (255, 150, 128), 0.30)
    # back band: high left, diving right, shadow value, thinner
    # v6.7 wrap rides UP under the chin (top ~1.80 vs chin 1.82) so
    # no long bare neck shows; bands thinner and crossing diagonally
    # (back high-left diving right, front low-left rising to knot)
    # instead of two level horizontal cushions stacked on the chest
    back = [(-0.455, 1.735), (-0.20, 1.715), (0.08, 1.765), (0.41, 1.885),
            (0.375, 1.965), (0.05, 1.895), (-0.29, 1.865), (-0.46, 1.815)]  # v6.7c up to jaw
    canvas.polygon(tr, chaikin(back, iterations=1),
                   rgba(scale(SCARF_DARK, 0.82)))  # v6.6 back band in shadow
    # front crossing band: top edge sags in the middle, rises to the
    # knot; bottom edge scalloped unevenly (hanging cloth, not torus)
    # v6.9 GEOMETRY fix, not another value pass: v6.6-v6.8 kept a
    # symmetric two-lobe band + centre knot + centre tail, which is
    # literally a bowtie silhouette no amount of fold shading fixes.
    # Now ONE diagonal wrap: high/tucked on the left, diving to the
    # right where the loose end exits and hangs offset right-of-
    # centre at an angle.  No knot, no centre tie, no mirror lobes.
    front = [(-0.445, 1.848), (-0.30, 1.828), (-0.14, 1.848),
             (0.02, 1.882), (0.18, 1.918), (0.33, 1.958),
             (0.445, 1.998), (0.425, 2.085), (0.30, 2.062),
             (0.16, 2.038), (0.02, 2.012), (-0.13, 1.992),
             (-0.27, 1.978), (-0.40, 1.962), (-0.452, 1.925)]
    canvas.polygon(tr, chaikin(front, iterations=1),
                   rgba(scale(scarf_base, 0.90)))
    # diagonal overpass: the wrap crosses OVER itself left-high to
    # right-low; its free edge is one long diagonal cast shadow, the
    # strongest anti-bow cue (a bow has two short symmetric edges)
    flap = [(-0.445, 1.848), (-0.20, 1.832), (0.06, 1.888),
            (0.30, 1.952), (0.445, 1.998), (0.425, 2.085),
            (0.24, 2.045), (0.02, 1.972), (-0.22, 1.922),
            (-0.42, 1.912)]
    canvas.polygon(tr, chaikin(flap, iterations=1),
                   rgba(scale(scarf_base, 0.97)))
    canvas.stroke(tr, chain(bez((-0.42, 1.912), (-0.22, 1.922),
                                (0.02, 1.972), (0.24, 2.045))),
                  rgba(SCARF_DARK, 150), 0.014)  # diagonal free-edge shadow
    canvas.stroke(tr, chain(bez((-0.42, 1.900), (-0.22, 1.910),
                                (0.02, 1.960), (0.24, 2.033))),
                  rgba(scarf_lit, 70), 0.008)    # lit roll above the edge
    # tucked stub peeking under the band on the LEFT only (asymmetry:
    # one side tucked, the other side hangs -- never both alike)
    stub = [(-0.44, 1.955), (-0.34, 1.975), (-0.365, 2.10),
            (-0.425, 2.13), (-0.465, 2.04)]
    canvas.polygon(tr, chaikin(stub, iterations=1),
                   rgba(scale(scarf_base, 0.72)))
    # broad value masses: shadow under chin-left, warm catch near knot
    canvas.soft_polygon(tr, _ellipse_pts((-0.24, 1.94), 0.24, 0.085),
                        rgba(SCARF_DARK, 92), blur=7)
    canvas.soft_polygon(tr, _ellipse_pts((0.27, 1.90), 0.17, 0.075),
                        rgba(scarf_lit, 62), blur=7)
    # hanging fold wedges rising from the uneven bottom edge
    for fx, fh, alpha in ((-0.33, 0.105, 52), (-0.13, 0.135, 64),
                          (0.08, 0.095, 46), (0.27, 0.12, 56)):
        wedge = [(fx - 0.045, 2.055), (fx + 0.012, 2.055 - fh),
                 (fx + 0.055, 2.045)]
        canvas.soft_polygon(tr, chaikin(wedge, iterations=1),
                            rgba(SCARF_DARK, alpha), blur=4)
    # soft diagonal fold masses: blurred wedges slanting with the
    # crossing, uneven width/depth -- value movement, no plaid grid
    for fx, fw, alpha in ((-0.27, 0.075, 44), (-0.07, 0.095, 54),
                          (0.13, 0.070, 40)):
        fold = [(fx - fw, 1.862), (fx + fw * 0.35, 1.852),
                (fx + fw * 0.75 + 0.075, 2.012),
                (fx - fw * 0.45 + 0.075, 2.022)]  # v6.7d folds on raised band
        canvas.soft_polygon(tr, chaikin(fold, iterations=1),
                            rgba(SCARF_DARK, alpha), blur=5)
        # lit ridge beside each fold: short, broken, diagonal
        canvas.stroke(tr, chain(bez((fx + fw * 0.55, 1.872),
                                    (fx + fw * 0.8 + 0.03, 1.932),
                                    (fx + fw * 0.75 + 0.055, 1.988),
                                    (fx + fw * 0.75 + 0.055, 1.988))),
                      rgba(scarf_lit, 32), 0.008)
    canvas.soft_polygon(tr, _ellipse_pts((0.0, 2.065), 0.40, 0.05),
                        rgba(SCARF_DARK, 96), blur=7)  # v6.6 lower turn-away
    # dry-brush cloth strokes along the wrap direction (short,
    # broken, varying value -- woven wool catching light unevenly)
    rs = random.Random(41)
    for _ in range(26):
        sx = rs.uniform(-0.36, 0.30)
        sy = rs.uniform(1.868, 2.0)  # v6.7d
        ln = rs.uniform(0.05, 0.13)
        rise = rs.uniform(-0.018, 0.004)
        col = scarf_lit if rs.random() < 0.55 else SCARF_DARK
        canvas.stroke(tr, [(sx, sy), (sx + ln * 0.55, sy + rise * 0.5),
                           (sx + ln, sy + rise)],
                      rgba(col, rs.randint(16, 38)), 0.006)
    # shadow under front band + chin shadow on top (soft, wide)
    canvas.soft_polygon(tr, _ellipse_pts((0.0, 2.078), 0.38, 0.042),
                        rgba(SCARF_DARK, 132), blur=6)
    canvas.soft_polygon(tr, _ellipse_pts((0.02, 1.838), 0.30, 0.048),
                        rgba(SCARF_DARK, 158), blur=6)
    # v6.9 loose end: exits under the diagonal overpass right-of-
    # centre, hangs at an outward angle, tapers, and ends in uneven
    # fringe notches.  Replaces the v6.8 centre knot + centre tail
    # (the bowtie read).  Cast shadow on the coat beneath it.
    canvas.soft_polygon(tr, [(0.20, 2.06), (0.40, 2.10), (0.46, 2.50),
                             (0.30, 2.52), (0.20, 2.30)],
                        rgba((3, 5, 10), 90), blur=6)
    tail = [(0.175, 2.015), (0.335, 2.045), (0.395, 2.30),
            (0.425, 2.475), (0.385, 2.445), (0.365, 2.50),
            (0.325, 2.452), (0.30, 2.495), (0.265, 2.43),
            (0.225, 2.26)]
    canvas.polygon(tr, chaikin(tail, iterations=1),
                   rgba(scale(scarf_base, 0.84)))
    # twist: shadow half along the inner edge, lit roll outer edge
    canvas.polygon(tr, chaikin([(0.175, 2.015), (0.255, 2.028),
                                (0.30, 2.30), (0.315, 2.47),
                                (0.265, 2.43), (0.225, 2.26)],
                               iterations=1),
                   rgba(SCARF_DARK, 78))
    canvas.stroke(tr, chain(bez((0.335, 2.06), (0.385, 2.28),
                                (0.41, 2.42), (0.42, 2.47))),
                  rgba(scarf_lit, 76), 0.009)
    canvas.stroke(tr, chain(bez((0.255, 2.04), (0.295, 2.24),
                                (0.31, 2.40), (0.315, 2.46))),
                  rgba(SCARF_DARK, 110), 0.008)  # centre fold valley
    # v6.7 collar wedges tried and removed: read as blue flaps


# --------------------------------------------------------------------------
# Ear
# --------------------------------------------------------------------------
def _ear(canvas, tr, centre, scale_f, flip=1):
    # v6.2: narrower, taller ear tilted back at the top (real ears lean
    # ~15 degrees off vertical and are ~2x taller than wide); the old
    # near-oval read as a flat sticker on the cheek at closeup scale
    # v6.4: slightly smaller and seated in shadow value -- the v6.3 ear
    # was a pale oval sticker because its fill was lighter than the
    # cheek plane around it and every inner feature was drawn at full
    # contrast (concentric-ellipse tell)
    w, h = 0.074 * scale_f, 0.178 * scale_f
    # cast shadow behind the ear onto the cheek/skull (R2): without it
    # the ear reads as a sticker; with it, it sits on the head
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, -w * 0.55 * flip, h * 0.10),
                                         w * 0.95, h * 0.95),
                        rgba(SKIN_DEEP, 96), blur=6)
    outer = chain(
        bez((centre[0] - w * 0.4 * flip, centre[1] - h),
            (centre[0] + w * 0.9 * flip, centre[1] - h * 1.02),
            (centre[0] + w * 1.05 * flip, centre[1] - h * 0.1),
            (centre[0] + w * 0.55 * flip, centre[1] + h * 0.62)),
        bez((centre[0] + w * 0.55 * flip, centre[1] + h * 0.62),
            (centre[0] + w * 0.30 * flip, centre[1] + h * 1.05),
            (centre[0] - w * 0.45 * flip, centre[1] + h * 0.98),
            (centre[0] - w * 0.62 * flip, centre[1] + h * 0.30)),
        bez((centre[0] - w * 0.62 * flip, centre[1] + h * 0.30),
            (centre[0] - w * 0.75 * flip, centre[1] - h * 0.35),
            (centre[0] - w * 0.62 * flip, centre[1] - h * 0.85),
            (centre[0] - w * 0.4 * flip, centre[1] - h)))
    canvas.polygon(tr, outer, LIGHT.plane(SKIN, -0.44))  # v6.5 seated darker
    # v6.2 helix as a raised RIM BAND (lit outer roll + shadow groove
    # inside it), not an outline stroke: the roll catches key light on
    # its back/top arc and turns into shadow toward the lobe
    rim = chain(bez((centre[0] - w * 0.42 * flip, centre[1] - h * 0.92),
                    (centre[0] + w * 0.78 * flip, centre[1] - h * 0.98),
                    (centre[0] + w * 1.0 * flip, centre[1] - h * 0.08),
                    (centre[0] + w * 0.52 * flip, centre[1] + h * 0.60)))
    canvas.stroke(tr, rim, rgba(mix(SKIN, SKIN_LIGHT, 0.30), 132),  # v6.6 helix roll reads
                  0.020 * scale_f + 0.005)
    groove = chain(bez((centre[0] - w * 0.18 * flip, centre[1] - h * 0.78),
                       (centre[0] + w * 0.58 * flip, centre[1] - h * 0.74),
                       (centre[0] + w * 0.72 * flip, centre[1] - h * 0.05),
                       (centre[0] + w * 0.34 * flip, centre[1] + h * 0.50)))
    canvas.stroke(tr, groove, rgba(SKIN_DEEP, 96), 0.011 * scale_f + 0.002)  # v6.6
    # concha: deep bowl shadow, darkest low-centre where the canal sits
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, w * 0.06 * flip, h * 0.06),
                                        w * 0.38, h * 0.44),
                        rgba(SKIN_DEEP, 54), blur=6)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, -w * 0.02 * flip, h * 0.14),
                                        w * 0.26, h * 0.26),
                        rgba(scale(SKIN_DEEP, 0.78), 68), blur=5)
    # antihelix Y: stem rising from antitragus, forking under the helix
    for pts in (
            [(centre[0] + w * 0.30 * flip, centre[1] + h * 0.52),
             (centre[0] + w * 0.10 * flip, centre[1] + h * 0.08),
             (centre[0] + w * 0.16 * flip, centre[1] - h * 0.34)],
            [(centre[0] + w * 0.16 * flip, centre[1] - h * 0.34),
             (centre[0] - w * 0.10 * flip, centre[1] - h * 0.62)],
            [(centre[0] + w * 0.16 * flip, centre[1] - h * 0.34),
             (centre[0] + w * 0.48 * flip, centre[1] - h * 0.58)]):
        canvas.stroke(tr, chain(bez(pts[0], pts[len(pts) // 2], pts[-1], pts[-1])),
                      rgba(mix(SKIN, SKIN_LIGHT, 0.20), 78),  # v6.6 antihelix
                      0.013 * scale_f + 0.002)
    # v6.5 helix root (crus): diagonal ridge splitting the concha,
    # the landmark that stops the inner ear reading as concentric rings
    canvas.stroke(tr, chain(bez((centre[0] - w * 0.52 * flip, centre[1] - h * 0.30),
                                (centre[0] - w * 0.18 * flip, centre[1] - h * 0.16),
                                (centre[0] + w * 0.16 * flip, centre[1] - h * 0.02),
                                (centre[0] + w * 0.30 * flip, centre[1] + h * 0.10))),
                  rgba(mix(SKIN, SKIN_LIGHT, 0.22), 108), 0.013 * scale_f + 0.002)  # v6.6 crus
    canvas.stroke(tr, chain(bez((centre[0] - w * 0.50 * flip, centre[1] - h * 0.20),
                                (centre[0] - w * 0.14 * flip, centre[1] - h * 0.05),
                                (centre[0] + w * 0.18 * flip, centre[1] + h * 0.08),
                                (centre[0] + w * 0.30 * flip, centre[1] + h * 0.16))),
                  rgba(SKIN_DEEP, 66), 0.009 * scale_f + 0.002)
    # antitragus bump opposite the tragus, above the lobe
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, w * 0.30 * flip, h * 0.52),
                                         w * 0.30, h * 0.18),
                        rgba(mix(SKIN, SKIN_LIGHT, 0.08), 96), blur=4)
    # tragus: small flap guarding the canal, lit edge toward the face
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, -w * 0.38 * flip, h * 0.08),
                                         w * 0.30, h * 0.26),
                        rgba(mix(SKIN, SKIN_LIGHT, 0.11), 102), blur=4)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, -w * 0.10 * flip, h * 0.10),
                                         w * 0.20, h * 0.20),
                        rgba(SKIN_DEEP, 108), blur=4)
    # lobe: soft lit pad below antitragus, shadow crease above it
    canvas.stroke(tr, chain(bez((centre[0] - w * 0.34 * flip, centre[1] + h * 0.60),
                                (centre[0], centre[1] + h * 0.66),
                                (centre[0] + w * 0.34 * flip, centre[1] + h * 0.62),
                                (centre[0] + w * 0.40 * flip, centre[1] + h * 0.70))),
                  rgba(SKIN_DEEP, 76), 0.008 * scale_f + 0.002)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, w * 0.05 * flip, h * 0.80),
                                         w * 0.30, h * 0.17),
                        rgba(SKIN_LIGHT, 42), blur=3)
    # v6.4: contact shadow where the side hair overlaps the ear top,
    # and a warm translucent lobe (ears glow slightly against light)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, -w * 0.10 * flip,
                                                 -h * 0.86),
                                         w * 0.85, h * 0.30),
                        rgba(scale(HAIR, 0.6), 96), blur=5)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(centre, w * 0.02 * flip,
                                                 h * 0.82),
                                         w * 0.34, h * 0.20),
                        rgba(mix(SKIN, (196, 104, 78), 0.45), 54), blur=4)


# --------------------------------------------------------------------------
# Eye + brow
# --------------------------------------------------------------------------
def _eye(canvas, tr, rig, centre, halfwidth, inner_dir, alpha=255):
    e = rig.expression
    if alpha < 8 or halfwidth < 0.015:
        return
    cx, cy = centre
    hw = halfwidth
    lid = clamp(e.lid_open, 0.0, 1.25)
    top_y = cy - 0.058 * max(lid, 0.12)
    bot_y = cy + 0.046 - 0.020 * e.lid_lower_raise - 0.010 * (1 - min(lid, 1))
    inner = (cx + inner_dir * hw, cy + 0.004)
    outer = (cx - inner_dir * hw, cy - 0.006)
    # socket depth (R2): deep shadow under the brow shelf, darkest at the
    # inner-upper corner, plus infraorbital hollow below the eye -- the
    # eyeball sits IN the skull, it is not pasted on the cheek plane
    socket = chain(
        bez(_offset(outer, 0, -0.040), (cx - inner_dir * hw * 0.3, cy - 0.125),
            (cx + inner_dir * hw * 0.5, cy - 0.112), _offset(inner, 0, -0.035)),
        bez(_offset(inner, 0, -0.035), (cx, cy - 0.040),
            (cx - inner_dir * hw * 0.6, cy - 0.045), _offset(outer, 0, -0.040)))
    canvas.soft_polygon(tr, socket, rgba(SKIN_DEEP, int(105 * alpha / 255)), blur=6)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(inner, -inner_dir * hw * 0.25, -0.062),
                                         hw * 0.55, 0.045),
                        rgba(SKIN_DEEP, int(88 * alpha / 255)), blur=6)
    canvas.soft_polygon(tr, _ellipse_pts((cx, cy + 0.085), hw * 0.85, 0.038),
                        rgba(SKIN_SHADOW, int(62 * alpha / 255)), blur=7)
    # almond sclera
    almond = chain(
        bez(outer, (cx - inner_dir * hw * 0.35, top_y - 0.012),
            (cx + inner_dir * hw * 0.45, top_y), inner),
        bez(inner, (cx + inner_dir * hw * 0.35, bot_y),
            (cx - inner_dir * hw * 0.45, bot_y - 0.004), outer))
    if lid > 0.14:
        canvas.polygon(tr, almond, rgba((228, 218, 203), alpha))
        # eyeball volume (R2): sclera in shadow under the upper lid and at
        # both canthi, lit band low-centre where the sphere turns to light
        canvas.soft_polygon(tr, _ellipse_pts((cx, top_y + 0.012), hw * 0.92, 0.034),
                            rgba((150, 118, 100), int(150 * alpha / 255)), blur=4)
        canvas.soft_polygon(tr, _ellipse_pts(outer, hw * 0.38, 0.042),
                            rgba((168, 132, 110), int(125 * alpha / 255)), blur=4)
        canvas.soft_polygon(tr, _ellipse_pts((cx - inner_dir * hw * 0.1, bot_y - 0.016),
                                             hw * 0.62, 0.026),
                            rgba((244, 238, 226), int(120 * alpha / 255)), blur=4)
        # iris compresses horizontally with the eye (far eye in rotation);
        # vertical radius stays anatomical, so it reads as a turned sphere
        gx = cx + e.gaze_x * hw * 0.30 * (1 if inner_dir > 0 else 0.8)
        gy = cy + e.gaze_y * 0.022 - 0.004
        ir_y = 0.050
        ir_x = ir_y * clamp(hw / 0.160, 0.30, 1.0) ** 0.72
        canvas.ellipse(tr, (gx, gy), ir_x, ir_y * 1.06,
                       fill=rgba(scale(IRIS, 0.42), alpha))          # limbal ring
        canvas.ellipse(tr, (gx, gy), ir_x * 0.86, ir_y * 0.92,
                       fill=rgba(IRIS, alpha))
        canvas.ellipse(tr, (gx, gy + ir_y * 0.22), ir_x * 0.58, ir_y * 0.52,
                       fill=rgba(mix(IRIS, (216, 152, 72), 0.55), alpha))
        # iris striations: short radial strokes, clipped by pupil on top
        for k in range(9):
            ang = -2.6 + k * 0.62
            canvas.stroke(tr, [(gx + math.cos(ang) * ir_x * 0.45,
                                gy + math.sin(ang) * ir_y * 0.45),
                               (gx + math.cos(ang) * ir_x * 0.82,
                                gy + math.sin(ang) * ir_y * 0.88)],
                          rgba(scale(IRIS, 0.62), int(120 * alpha / 255)), 0.005)
        canvas.ellipse(tr, (gx, gy), ir_x * 0.44, ir_y * 0.48,
                       fill=rgba((14, 10, 8), alpha))
        # cornea highlight: one key catchlight + faint cool bounce
        canvas.ellipse(tr, (gx + ir_x * 0.36, gy - ir_y * 0.40),
                       max(0.007, ir_x * 0.22), ir_y * 0.20,
                       fill=rgba((255, 250, 240), alpha))
        canvas.ellipse(tr, (gx - ir_x * 0.42, gy + ir_y * 0.44),
                       max(0.005, ir_x * 0.12), ir_y * 0.11,
                       fill=rgba((190, 225, 255), int(160 * alpha / 255)))
        # upper lid skin covering the top of the iris (lid_open control)
        lid_line_y = cy - 0.058 * lid + 0.018
        lid_shape = chain(
            bez(outer, (cx - inner_dir * hw * 0.35, top_y - 0.02),
                (cx + inner_dir * hw * 0.45, top_y - 0.008), inner),
            bez(inner, (cx + inner_dir * hw * 0.4, lid_line_y),
                (cx - inner_dir * hw * 0.4, lid_line_y - 0.006), outer))
        canvas.polygon(tr, lid_shape, LIGHT.plane(SKIN, -0.05, alpha))
        # tear duct
        canvas.ellipse(tr, _offset(inner, -inner_dir * 0.012, 0.008),
                       0.016, 0.012, fill=rgba((196, 130, 116), alpha))
    # lid margin (R2): the upper lid has thickness -- a lit skin edge
    # above the lash line, lashes thickest over the iris, tapering out;
    # lower lid is a thin lit margin over a shadow groove
    margin = chain(bez(outer, (cx - inner_dir * hw * 0.35, top_y - 0.016),
                       (cx + inner_dir * hw * 0.45, top_y - 0.005), inner))
    canvas.stroke(tr, margin, rgba(mix(SKIN, SKIN_LIGHT, 0.35),
                                   int(105 * alpha / 255)), 0.008)
    lash = chain(bez(outer, (cx - inner_dir * hw * 0.35, top_y - 0.010),
                     (cx + inner_dir * hw * 0.45, top_y + 0.002), inner))
    canvas.stroke(tr, lash, rgba((30, 20, 17), alpha), 0.017)
    canvas.stroke(tr, chain(bez((cx - inner_dir * hw * 0.55, top_y - 0.006),
                                (cx, top_y - 0.012),
                                (cx + inner_dir * hw * 0.5, top_y - 0.002), inner)),
                  rgba((30, 20, 17), alpha), 0.010)
    lower = chain(bez(inner, (cx + inner_dir * hw * 0.3, bot_y + 0.004),
                      (cx - inner_dir * hw * 0.45, bot_y), outer))
    canvas.stroke(tr, lower, rgba(mix(SKIN, SKIN_LIGHT, 0.30),
                                  int(165 * alpha / 255)), 0.008)
    groove = chain(bez(_offset(inner, -inner_dir * 0.01, 0.016),
                       (cx + inner_dir * hw * 0.3, bot_y + 0.020),
                       (cx - inner_dir * hw * 0.45, bot_y + 0.016),
                       _offset(outer, inner_dir * 0.01, 0.012)))
    canvas.stroke(tr, groove, rgba(SKIN_SHADOW, int(130 * alpha / 255)), 0.007)
    crease = chain(bez(_offset(outer, inner_dir * 0.02, -0.052),
                       (cx - inner_dir * hw * 0.3, cy - 0.098),
                       (cx + inner_dir * hw * 0.45, cy - 0.092),
                       _offset(inner, -inner_dir * 0.015, -0.05)))
    canvas.stroke(tr, crease, rgba(SKIN_SHADOW, int(150 * alpha / 255)), 0.009)
    # under-eye shadow, deepens with tiredness
    under = chain(bez(_offset(inner, -inner_dir * 0.03, 0.055),
                      (cx, cy + 0.085), (cx - inner_dir * hw * 0.7, cy + 0.075),
                      _offset(outer, inner_dir * 0.02, 0.045)))
    canvas.stroke(tr, under, rgba(SKIN_SHADOW,
                                  int((70 + 90 * (1 - min(lid, 1))) * alpha / 255)), 0.010)


def _brow(canvas, tr, rig, outer, inner, alpha=255):
    if alpha < 8:
        return
    e = rig.expression
    mid = ((outer[0] + inner[0]) / 2, (outer[1] + inner[1]) / 2 - 0.028
           + 0.02 * e.brow_anger)
    thick = 0.056  # v6.2: brow has mass, not a pencil line
    shape = chain(
        bez(outer, _offset(mid, 0, -thick * 0.55),
            _offset(inner, 0, -thick * 0.30), _offset(inner, 0, thick * 0.28)),
        bez(_offset(inner, 0, thick * 0.28), _offset(mid, 0, thick * 0.62),
            _offset(outer, 0, thick * 0.30), outer))
    canvas.polygon(tr, shape, rgba(mix(HAIR, (96, 70, 52), 0.35), alpha))
    # lit top edge only; individual strokes read as spikes at this scale
    canvas.stroke(tr, chain(bez(outer, _offset(mid, 0, -thick * 0.55),
                                _offset(inner, 0, -thick * 0.30),
                                _offset(inner, 0, -thick * 0.05))),
                  rgba(mix(HAIR, (150, 116, 86), 0.55), int(85 * alpha / 255)),
                  0.008)


# --------------------------------------------------------------------------
# Nose + mouth
# --------------------------------------------------------------------------
def _nose(canvas, tr, rig, face_mask):
    m, e, yaw = rig.marks, rig.expression, rig.yaw
    top, tip, base = m["nose_top"], m["nose_tip"], m["nose_base"]
    wa, wb = m["wing_a"], m["wing_b"]
    # Nose as a projecting wedge (R1): lit dorsum plane along the bridge,
    # darker side plane falling to the far wing, cast shadow on the cheek
    # beside it.  Without the cast shadow the nose floats on the face.
    dorsum_top = (lerp(top[0], tip[0], 0.16), lerp(top[1], tip[1], 0.16))
    side = [dorsum_top, tip, wb, base, (lerp(wa[0], base[0], 0.35), base[1])]
    canvas.soft_polygon(tr, side, LIGHT.plane(SKIN, -0.42, 40), blur=12,
                        mask=face_mask)
    if yaw > 0.18:  # cast shadow on far cheek, grows as head turns
        cast = [tip, wb, _offset(m["mouth_b"], 0.05, -0.10),
                _offset(tip, 0.10, 0.16)]
        canvas.soft_polygon(tr, cast, rgba(SKIN_SHADOW, int(20 * yaw)),
                            blur=15, mask=face_mask)
    # bridge highlight follows the dorsum slope, widest mid-bridge,
    # pinching at the tip -- geometry, not a pasted white strip
    b0 = (lerp(top[0], tip[0], 0.22), lerp(top[1], tip[1], 0.22))
    b1 = (lerp(top[0], tip[0], 0.72), lerp(top[1], tip[1], 0.72))
    bridge = [(b0[0] - 0.045, b0[1]), (b0[0] + 0.018, b0[1] + 0.012),
              (b1[0] + 0.010, b1[1]), (tip[0] - 0.018, tip[1] - 0.030),
              (b1[0] - 0.052, b1[1] + 0.01)]
    canvas.soft_polygon(tr, bridge, rgba(SKIN_LIGHT, 88), blur=7, mask=face_mask)
    # tip ball: lit top, defined underside turning into the base shadow
    # v6.3: smaller and set back from the silhouette so the highlight
    # does not sharpen the tip into a point
    canvas.soft_polygon(tr, _ellipse_pts(_offset(tip, -0.034, -0.022), 0.046, 0.038),
                        rgba(SKIN_LIGHT, 132), blur=6, mask=face_mask)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(tip, -0.004, 0.032), 0.056, 0.028),
                        rgba(SKIN_SHADOW, 118), blur=6, mask=face_mask)
    canvas.soft_polygon(tr, [wa, wb, _offset(base, 0.02, 0.045),
                             _offset(wa, -0.01, 0.04)],
                        rgba(SKIN_SHADOW, 150), blur=5, mask=face_mask)
    # alar wings (R2): each wing is a bulge -- lit top, soft groove where
    # it meets the cheek, shadow under its rim.  A lone curved line
    # reads as a cartoon bracket; the bulge makes it anatomy.
    for wing, sign, a in ((wa, -1, int(255 * (1 - yaw * 0.45))),
                          (wb, 1, 255)):
        canvas.soft_polygon(tr, _ellipse_pts(_offset(wing, -sign * 0.018, -0.020),
                                             0.052, 0.040),
                            rgba(SKIN_LIGHT, int(88 * a / 255)), blur=5,
                            mask=face_mask)
        groove = chain(bez(_offset(wing, -sign * 0.006, -0.070),
                           _offset(wing, sign * 0.040, -0.034),
                           _offset(wing, sign * 0.038, 0.016),
                           _offset(wing, sign * 0.006, 0.044)))
        canvas.stroke(tr, groove, rgba(SKIN_DEEP, int(62 * a / 255)), 0.007)
        canvas.soft_polygon(tr, _ellipse_pts(_offset(wing, sign * 0.010, 0.034),
                                             0.046, 0.020),
                            rgba(SKIN_SHADOW, int(110 * a / 255)), blur=4,
                            mask=face_mask)
    # nostrils: comma-shaped openings tucked under the tip, angled with
    # the wing, separated by the columella -- never two flat dots
    def nostril(centre, sign, a, squeeze=1.0):
        pts = []
        for i in range(13):
            t = i / 12 * math.tau
            rx = 0.030 * squeeze * (0.72 + 0.28 * math.cos(t - sign * 0.7))
            pts.append((centre[0] + math.cos(t) * rx,
                        centre[1] + math.sin(t) * 0.0135
                        + math.cos(t) * sign * 0.007))
        canvas.polygon(tr, pts, rgba(scale(SKIN_DEEP, 0.62), a))
        canvas.stroke(tr, chain(bez(_offset(centre, -sign * 0.026 * squeeze, -0.012),
                                    _offset(centre, 0, -0.020),
                                    _offset(centre, sign * 0.026 * squeeze, -0.012),
                                    _offset(centre, sign * 0.032 * squeeze, -0.002))),
                      rgba(SKIN_LIGHT, int(105 * a / 255)), 0.007)
    near_n = (lerp(base[0], wb[0], 0.46), base[1] - 0.012)
    far_n = (lerp(base[0], wa[0], 0.46), base[1] - 0.012)
    nostril(near_n, 1, 205, squeeze=1.0 - yaw * 0.18)
    if yaw < 0.85:
        nostril(far_n, -1, int(205 * (1 - yaw * 0.72)),
                squeeze=1.0 - yaw * 0.45)
    # columella: lit strip between the nostrils down to the philtrum
    canvas.soft_polygon(tr, [(base[0] - 0.020, base[1] - 0.030),
                             (base[0] + 0.020, base[1] - 0.030),
                             (base[0] + 0.014, base[1] + 0.045),
                             (base[0] - 0.014, base[1] + 0.045)],
                        rgba(SKIN_LIGHT, 66), blur=4, mask=face_mask)
    # nasolabial folds as soft shadow ribbons, never hard lines
    fold_a = int((30 + 95 * max(0.0, rig.expression.smile)
                  + 55 * e.nose_wrinkle))
    def fold_ribbon(curve, alpha):
        ribbon = curve + [(p[0] - 0.016, p[1] + 0.006) for p in curve[::-1]]
        canvas.soft_polygon(tr, ribbon, rgba(SKIN_SHADOW, alpha), blur=7,
                            mask=face_mask)
    fold_ribbon(chain(bez(_offset(wa, -0.015, 0.035),
                          _offset(m["mouth_a"], -0.045, -0.085),
                          _offset(m["mouth_a"], -0.038, -0.035),
                          _offset(m["mouth_a"], -0.028, -0.005))), fold_a)
    if yaw < 0.8:
        fold_ribbon(chain(bez(_offset(wb, 0.015, 0.035),
                              _offset(m["mouth_b"], 0.045, -0.085),
                              _offset(m["mouth_b"], 0.038, -0.035),
                              _offset(m["mouth_b"], 0.028, -0.005))),
                    int(fold_a * (1 - yaw)))
    # wrinkle lines across the bridge when snarling
    if e.nose_wrinkle > 0.15 and yaw < 0.75:
        for i in range(3):
            wy = top[1] + 0.10 + i * 0.045
            wx = lerp(top[0], tip[0], 0.25 + i * 0.12)
            canvas.stroke(tr, [(wx - 0.075, wy), (wx + 0.02, wy - 0.018),
                               (wx + 0.095, wy + 0.004)],
                          rgba(SKIN_DEEP, int(150 * e.nose_wrinkle)), 0.010)


def _mouth(canvas, tr, rig):
    m, e, yaw = rig.marks, rig.expression, rig.yaw
    a, b, c = m["mouth_a"], m["mouth_b"], m["mouth_c"]
    if yaw < 0.85:  # v6.4: narrower still, far corner compressed more
        # than near (perspective), corners ride the expression --
        # smile lifts them, frown drops them; a level straight mouth
        # at every expression was the flat-slit tell
        ka = 0.80 + 0.10 * yaw
        kb = 0.72 + 0.20 * yaw
        lift = -0.030 * e.smile
        a = (c[0] + (a[0] - c[0]) * ka, a[1] + lift * 0.8)
        b = (c[0] + (b[0] - c[0]) * kb, b[1] + lift)
    width = max(0.05, b[0] - a[0])
    open_h = e.mouth_open * 0.175
    upper_bottom = c[1] - open_h / 2
    lower_top = c[1] + open_h / 2
    peak_dx = width * 0.17 * (1 - yaw * 0.45)
    # mouth cavity (open expressions)
    if open_h > 0.012:
        cavity = chain(
            bez(a, (c[0] - width * 0.22, upper_bottom - 0.01),
                (c[0] + width * 0.22, upper_bottom - 0.01), b),
            bez(b, (c[0] + width * 0.20, lower_top + open_h * 0.42),
                (c[0] - width * 0.20, lower_top + open_h * 0.42), a))
        canvas.polygon(tr, cavity, rgba((62, 24, 26)))
        # upper teeth band
        teeth = chain(
            bez(_offset(a, width * 0.10, 0.012),
                (c[0] - width * 0.18, upper_bottom + 0.004),
                (c[0] + width * 0.18, upper_bottom + 0.004),
                _offset(b, -width * 0.10, 0.012)),
            bez(_offset(b, -width * 0.12, 0.012 + open_h * 0.34),
                (c[0], upper_bottom + open_h * 0.40),
                (c[0] - width * 0.2, upper_bottom + open_h * 0.34),
                _offset(a, width * 0.12, 0.012 + open_h * 0.34)))
        canvas.polygon(tr, teeth, rgba((238, 232, 218)))
        canvas.ellipse(tr, (c[0], lower_top + open_h * 0.30),
                       width * 0.24, open_h * 0.20, fill=rgba((150, 62, 66), 235))
    # philtrum: two faint ridges + centre shadow above the cupid's bow
    # (skin structure the mouth hangs from, not a shape pasted on)
    if yaw < 0.9:
        for sgn in (-1, 1):
            canvas.stroke(tr, [(c[0] + sgn * peak_dx * 0.85, c[1] - 0.135),
                               (c[0] + sgn * peak_dx, c[1] - 0.062)],
                          rgba(SKIN_SHADOW, 52), 0.009)
        canvas.soft_polygon(tr, _ellipse_pts((c[0], c[1] - 0.095),
                                             peak_dx * 0.55, 0.045),
                            rgba(SKIN_DEEP, 34), blur=5)
    # upper lip v6.4: TAPERS to nothing at the corners (real vermilion
    # thins out laterally); the old constant-height band ended in two
    # blunt points and read as a drawn-on moustache-slit.  Centre tubercle
    # dips slightly below the bow peaks.
    upper = chain(
        bez(a, (c[0] - peak_dx - width * 0.16, a[1] - 0.020),
            (c[0] - peak_dx, c[1] - 0.056), (c[0], c[1] - 0.042)),
        bez((c[0], c[1] - 0.042), (c[0] + peak_dx, c[1] - 0.056),
            (c[0] + peak_dx + width * 0.16, b[1] - 0.020), b),
        bez(b, (c[0] + width * 0.24, upper_bottom + 0.010),
            (c[0] - width * 0.24, upper_bottom + 0.010), a))
    canvas.polygon(tr, upper, rgba(mix(LIP_UPPER, SKIN, 0.16)))
    # vermilion border highlight: centre only, fading before corners
    canvas.stroke(tr, chain(bez((c[0] - peak_dx * 1.25, c[1] - 0.050),
                                (c[0] - peak_dx * 0.5, c[1] - 0.064),
                                (c[0] + peak_dx * 0.5, c[1] - 0.064),
                                (c[0] + peak_dx * 1.25, c[1] - 0.050))),
                  rgba(mix(LIP_UPPER, SKIN_LIGHT, 0.42), 128), 0.008)
    # lower lip v6.4: two lobes with a centre groove, depth tapering
    # to the corners, far lobe smaller in three-quarter
    lower_depth = 0.082 + open_h * 0.25
    lower = chain(
        bez(a, (c[0] - width * 0.24, lower_top + 0.008),
            (c[0] + width * 0.24, lower_top + 0.008), b),
        bez(b, (c[0] + width * 0.20, lower_top + lower_depth * 0.92),
            (c[0] + width * 0.045, lower_top + lower_depth * 0.80),
            (c[0], lower_top + lower_depth * 0.86)),
        bez((c[0], lower_top + lower_depth * 0.86),
            (c[0] - width * 0.045, lower_top + lower_depth * 0.80),
            (c[0] - width * 0.22, lower_top + lower_depth), a))
    canvas.polygon(tr, lower, rgba(mix(LIP_LOWER, SKIN, 0.10)))
    for sgn, lw in ((-1, 0.15), (1, 0.15 - 0.05 * yaw)):
        canvas.soft_polygon(tr, _ellipse_pts(
            (c[0] + sgn * width * 0.13, lower_top + lower_depth * 0.50),
            width * lw, 0.019),
            rgba(mix(LIP_LOWER, (255, 214, 190), 0.38), 62), blur=4)
    canvas.stroke(tr, [(c[0], lower_top + lower_depth * 0.34),
                       (c[0], lower_top + lower_depth * 0.72)],
                  rgba(mix(LIP_LOWER, LIP_LINE, 0.45), 66), 0.007)
    # mouth line v6.4: darkest at centre, dissolving toward corners,
    # slight downward bow when determined/grief (smile<0)
    if open_h <= 0.012:
        bow = 0.012 - 0.020 * e.smile
        for f0, f1, alpha, wid in ((0.0, 0.30, 120, 0.009),
                                   (0.28, 0.72, 225, 0.012),
                                   (0.70, 1.0, 110, 0.009)):
            p0 = (lerp(a[0], b[0], f0),
                  lerp(a[1], b[1], f0) + bow * math.sin(f0 * math.pi))
            p1 = (lerp(a[0], b[0], f1),
                  lerp(a[1], b[1], f1) + bow * math.sin(f1 * math.pi))
            pm = ((p0[0] + p1[0]) / 2,
                  (p0[1] + p1[1]) / 2 + bow * 0.35)
            canvas.stroke(tr, catmull([p0, pm, p1], samples=5),
                          rgba(LIP_LINE, alpha), wid)
        # corner pockets: tiny shadow wedge where lips meet cheek
        for corner, sign in ((a, -1), (b, 1)):
            canvas.soft_polygon(tr, _ellipse_pts(
                _offset(corner, sign * 0.012, 0.006), 0.020, 0.013),
                rgba(SKIN_DEEP, 74), blur=3)
    for corner, sign in ((a, -1), (b, 1)):
        canvas.stroke(tr, [corner, _offset(corner, sign * 0.018,
                                           -0.020 * e.smile + 0.010)],
                      rgba(LIP_LINE, 135), 0.009)
    canvas.stroke(tr, chain(bez((c[0] - width * 0.30, lower_top + lower_depth + 0.035),
                                (c[0], lower_top + lower_depth + 0.055),
                                (c[0] + width * 0.30, lower_top + lower_depth + 0.035),
                                (c[0] + width * 0.34, lower_top + lower_depth + 0.02))),
                  rgba(SKIN_SHADOW, 42), 0.008)


# --------------------------------------------------------------------------
# Hair + fedora
# --------------------------------------------------------------------------
def _back_hair(canvas, tr, rig):
    m, yaw = rig.marks, rig.yaw
    ta, ja, ear = m["temple_a"], m["jaw_a"], m["ear_a"]
    # v6.1: real hair MASS -- pushed further behind the skull, carried
    # down past the jaw angle to a nape point with an irregular lower
    # edge, so the profile silhouette is hat -> hair -> jaw, not hat ->
    # bald egg -> scarf.  The face fill covers the inner half; what
    # shows is the back silhouette and the nape tuft.
    back = ta[0] - 0.24 - 0.08 * yaw
    mass = chain(
        bez((ta[0] - 0.06, 0.34), (back, 0.62),
            (back - 0.02, 1.00), (ja[0] - 0.22, 1.28)),
        bez((ja[0] - 0.22, 1.28), (ja[0] - 0.14, 1.50),
            (ja[0] - 0.02, 1.58), (ja[0] + 0.04, 1.46)),
        bez((ja[0] + 0.04, 1.46), (ear[0] + 0.04, 1.24),
            (ear[0] + 0.07, 0.90), (ta[0] + 0.15, 0.40)),
        bez((ta[0] + 0.15, 0.40), (ta[0] + 0.05, 0.32),
            (ta[0] - 0.02, 0.31), (ta[0] - 0.06, 0.34)))
    canvas.polygon(tr, mass, rgba(mix(HAIR, (96, 68, 46), 0.38)))  # v6.6 warm mass
    # lit top plane of the hair mass + warm rim on the back edge
    canvas.soft_polygon(tr, chain(
        bez((ta[0] - 0.06, 0.34), (back + 0.03, 0.60),
            (back + 0.04, 0.92), (ja[0] - 0.18, 1.26)),
        bez((ja[0] - 0.18, 1.26), (ear[0] - 0.02, 1.05),
            (ear[0] + 0.02, 0.70), (ta[0] + 0.08, 0.38))),
        rgba(mix(HAIR, (150, 112, 80), 0.38), 68), blur=7)  # v6.7
    canvas.stroke(tr, chain(
        bez((ta[0] - 0.08, 0.40), (back + 0.01, 0.68),
            (back, 1.04), (ja[0] - 0.22, 1.40))),
        rgba(mix(HAIR, (170, 205, 235), 0.30), 26), 0.008)  # v6.7 no rim arc
    # v6.5 nape locks: short wide rounded ends, not triangle spikes
    for dx, ln in ((-0.20, 0.075), (-0.10, 0.095), (0.0, 0.070)):
        canvas.polygon(tr, chaikin(
            [(ja[0] + dx - 0.060, 1.40), (ja[0] + dx + 0.060, 1.40),
             (ja[0] + dx + 0.038, 1.42 + ln), (ja[0] + dx - 0.030, 1.42 + ln)],
            iterations=2), rgba(scale(HAIR, 0.78)))
    r = random.Random(9)
    for i in range(14):
        f = i / 13
        hx = lerp(back + 0.06, ear[0] + 0.10, f)
        canvas.stroke(tr, chain(bez((hx, 0.44), (hx - 0.03, 0.82),
                                    (hx, 1.12), (hx + 0.04, 1.38))),
                      rgba(mix(HAIR, (150, 116, 86), r.uniform(0.15, 0.45)),
                           55), 0.010)
    if yaw < 0.35:  # far-side hair sliver from the front
        tb, jb = m["temple_b"], m["jaw_b"]
        canvas.polygon(tr, [(tb[0] + 0.04, 0.42), (tb[0] + 0.06, 1.0),
                            (jb[0] + 0.03, 1.44), (jb[0] - 0.08, 1.30),
                            (tb[0] - 0.10, 0.50)], rgba(HAIR))


def _side_hair(canvas, tr, rig):
    """v6.2 side hair OVER the back skull (profile / three-quarter).

    The old back-hair mass sat behind the face fill, so at closeup the
    head read bald with a straight bob curtain behind it.  Real short
    hair covers the back third of the skull: a shaped panel whose
    front edge runs temple -> sideburn point in front of the ear ->
    notch behind the ear -> nape tufts, built from overlapping tapered
    clumps with value variation, never a flat curtain or strand lines.
    Drawn after face planes, before features/ear, so the ear sits in
    front of the hair and the sideburn tucks ahead of it.
    """
    if rig.yaw < 0.30:
        return
    m = rig.marks
    ear, jaw, temple = m["ear_a"], m["jaw_a"], m["temple_a"]
    back_x = min(p[0] for p in rig.outline) - 0.015
    # front edge sits closer to the ear in 3/4 (else it eats the near
    # eye's outer corner) and further forward in true profile
    off = lerp(0.055, 0.145, rig.yaw)
    # front hairline edge (top -> sideburn -> notch -> nape)
    front = chain(
        bez((temple[0] + 0.16 + off, 0.46), (ear[0] + off + 0.03, 0.58),
            (ear[0] + off, 0.80), (ear[0] + off, 1.04)),   # sideburn pt
        bez((ear[0] + off, 1.04), (ear[0] + 0.02, 1.10),
            (ear[0] - 0.06, 1.16), (jaw[0] - 0.02, 1.34)),
        bez((jaw[0] - 0.02, 1.34), (jaw[0] + 0.02, 1.46),
            (jaw[0] - 0.04, 1.50), (jaw[0] - 0.10, 1.545)))   # nape point
    # v6.4 lower edge: irregular lock points at UNEVEN depths -- the
    # old smooth bottom edge was the bob-silhouette tell (a helmet
    # curve).  Real cropped hair ends in locks of differing length,
    # longest at the nape, breaking up toward the back.
    panel = ([(back_x, 0.40), (temple[0] + 0.10, 0.42)] + front
             + [(jaw[0] - 0.155, 1.505), (jaw[0] - 0.23, 1.435),
                (jaw[0] - 0.325, 1.51), (back_x + 0.14, 1.435),
                (back_x + 0.055, 1.495), (back_x - 0.005, 1.415),
                (back_x - 0.025, 1.10), (back_x - 0.01, 0.82),
                (back_x - 0.02, 0.60)])
    panel = chaikin(panel, iterations=1)  # v6.7 lock points survive (helmet fix)
    canvas.polygon(tr, panel, rgba(mix(HAIR, (98, 70, 48), 0.40)))  # v6.6 reads at 390px
    # v6.3: all clump/groove detail clips to the panel -- unclipped
    # strokes spilled onto the cheek as dark scratches
    panel_mask = canvas.mask_of(tr, panel)
    # clumps v6.3: the 11 evenly-spaced wedges printed as a chevron /
    # herringbone pattern -- periodicity is the tell.  Now 7 soft lens
    # masses at IRREGULAR heights/lengths (seeded jitter larger than
    # the spacing), all sweeping the same way hair actually grows here
    # (front hairline -> back-down), low alpha so they read as value
    # movement inside one mass, plus a few curved groove strokes that
    # follow the sweep instead of wedge edges.
    r = random.Random(17)
    for i in range(10):  # v6.7 more, larger lock masses
        f = i / 9
        cy = 0.58 + f * 0.78 + r.uniform(-0.07, 0.07)
        cx = lerp(ear[0] + off - 0.10, back_x + 0.16, r.uniform(0.25, 0.75))
        ln = r.uniform(0.30, 0.52)
        wd = r.uniform(0.078, 0.128)  # v6.7
        # lens angled along the sweep: front end high, back end low
        ang = 0.62 + r.uniform(-0.14, 0.14)
        pts = []
        for k in range(13):
            t = k / 12 * math.tau
            lx, ly = math.cos(t) * ln / 2, math.sin(t) * wd
            pts.append((cx + lx * math.cos(ang) - ly * math.sin(ang),
                        cy + lx * math.sin(ang) + ly * math.cos(ang)))
        tone = mix(HAIR, (168, 128, 92), r.uniform(0.18, 0.42))  # v6.6
        if i % 3 == 2:
            tone = scale(HAIR, 0.90)
        canvas.soft_polygon(tr, pts, rgba(tone, 122), blur=4,  # v6.7
                            mask=panel_mask)
    # v6.7 pointed lock tips: overlapping tapered locks with uneven
    # ends inside the panel -- structure you can see at closeup, not
    # a smooth helmet with strand scratches.  Dark under-locks first,
    # then mid/warm locks offset so edges interleave irregularly.
    rl = random.Random(23)
    for i in range(11):
        ly = 0.56 + i * 0.082 + rl.uniform(-0.030, 0.030)
        lx0 = ear[0] + off - rl.uniform(0.02, 0.20)
        lx1 = back_x + rl.uniform(0.03, 0.30)
        lw = rl.uniform(0.062, 0.095)  # v6.7
        drop = rl.uniform(0.16, 0.34)
        lock = [(lx0, ly - lw), (lx0 - 0.05, ly + lw * 0.4),
                ((lx0 + lx1) / 2, ly + drop * 0.45 + lw),
                (lx1, ly + drop),  # pointed tip
                ((lx0 + lx1) / 2 + 0.03, ly + drop * 0.38 - lw * 0.55),
                (lx0 - 0.02, ly - lw * 1.15)]
        fam = rl.random()
        if fam < 0.42:
            ltone, la = scale(HAIR, rl.uniform(0.30, 0.48)), rl.randint(120, 160)  # v6.7
        elif fam < 0.80:
            ltone, la = mix(HAIR, (146, 108, 72), rl.uniform(0.38, 0.66)), rl.randint(100, 140)  # v6.7
        else:
            ltone, la = mix(HAIR, (222, 176, 124), rl.uniform(0.48, 0.70)), rl.randint(92, 128)  # v6.7
        canvas.soft_polygon(tr, chaikin(lock, iterations=1),
                            rgba(ltone, la), blur=2.5, mask=panel_mask)
    # v6.8 upper-panel lock masses: the top half was one smooth
    # helmet surface with diagonal strand scratches on it.  Large
    # overlapping locks following the skull curve (front hairline ->
    # crown -> back-down) break the upper panel into hair clumps
    # with real value steps before any strand detail goes on.
    ru = random.Random(37)
    for i in range(9):
        uy = 0.50 + i * 0.062 + ru.uniform(-0.018, 0.018)
        ux0 = ear[0] + off - ru.uniform(0.0, 0.10)
        ux1 = back_x + ru.uniform(0.02, 0.22)
        uw = ru.uniform(0.070, 0.105)
        udrop = ru.uniform(0.10, 0.22)
        lock = [(ux0, uy - uw * 0.7),
                ((ux0 + ux1) / 2, uy - uw),
                (ux1, uy + udrop * 0.55),          # pointed back tip
                ((ux0 + ux1) / 2 + 0.02, uy + udrop * 0.30 + uw * 0.55),
                (ux0 - 0.03, uy + uw * 0.55)]
        fam = ru.random()
        if fam < 0.45:
            utone, ua = scale(HAIR, ru.uniform(0.34, 0.52)), ru.randint(118, 152)
        elif fam < 0.82:
            utone, ua = mix(HAIR, (150, 112, 76), ru.uniform(0.40, 0.66)), ru.randint(104, 140)
        else:
            utone, ua = mix(HAIR, (226, 182, 128), ru.uniform(0.44, 0.62)), ru.randint(84, 112)
        canvas.soft_polygon(tr, chaikin(lock, iterations=1),
                            rgba(utone, ua), blur=2.2, mask=panel_mask)
    # v6.9 phone-size separation: lock masses alone still merge into
    # one dark mass at 390px (detail below ~6px vanishes).  Five
    # BROAD value bands (each ~0.16 tall, hard-ish edges, alternating
    # deep shadow / warm mid) sweep front-high to back-low across
    # the whole panel -- value structure big enough to survive
    # downscaling, unlike the strand strokes that failed as scratches.
    for bi, (by, btone, balpha) in enumerate((
            (0.56, scale(HAIR, 0.42), 104),
            (0.72, mix(HAIR, (196, 150, 102), 0.52), 92),
            (0.89, scale(HAIR, 0.46), 102),
            (1.06, mix(HAIR, (188, 142, 96), 0.46), 86),
            (1.23, scale(HAIR, 0.50), 98))):
        bx0 = ear[0] + off + 0.02
        band = [(bx0, by), (back_x + 0.30, by + 0.10),
                (back_x - 0.02, by + 0.20), (back_x - 0.02, by + 0.34),
                (back_x + 0.34, by + 0.26), (bx0 - 0.04, by + 0.15)]
        canvas.soft_polygon(tr, chaikin(band, iterations=1),
                            rgba(btone, balpha), blur=2.3,
                            mask=panel_mask)
    # warm rim segments along the back silhouette (broken, uneven
    # lengths) so the hair mass separates from the dark city at
    # phone size by its EDGE, not only internal value
    for ry0, ry1, ralpha in ((0.52, 0.78, 120), (0.88, 1.08, 86),
                             (1.18, 1.44, 104)):
        canvas.stroke(tr, chain(bez((back_x + 0.015, ry0),
                                    (back_x - 0.025, (ry0 + ry1) / 2),
                                    (back_x - 0.01, ry1),
                                    (back_x - 0.01, ry1))),
                      rgba(mix(HAIR, (232, 186, 130), 0.62), ralpha),
                      0.016)
    # v6.7 lock tips protruding past the back/lower silhouette so
    # the outline itself is locks, not one smooth helmet curve
    for ly, ln, lw2 in ((0.72, 0.045, 0.060), (0.94, 0.060, 0.070),
                        (1.16, 0.050, 0.065), (1.36, 0.065, 0.075),
                        (1.47, 0.050, 0.060)):  # v6.7c short rounded tips, not fins
        tip_lock = [(back_x + 0.10, ly - lw2), (back_x - ln, ly + 0.05),
                    (back_x + 0.06, ly + lw2 + 0.05),
                    (back_x + 0.16, ly + lw2 * 0.4)]
        canvas.polygon(tr, chaikin(tip_lock, iterations=2),
                       rgba(mix(HAIR, (98, 70, 48), 0.40)))  # v6.7c
        canvas.stroke(tr, [(back_x + 0.08, ly - lw2 * 0.4),
                           (back_x - ln + 0.02, ly + 0.045)],
                      rgba(mix(HAIR, (200, 156, 108), 0.45), 70), 0.009)
    # groove strokes: curved, following the sweep, irregular spacing,
    # clipped to the hair panel
    layer, d = canvas.masked_layer(panel_mask)
    for i in range(6):
        gy = 0.60 + i * 0.15 + r.uniform(-0.045, 0.045)
        gx0 = ear[0] + off - r.uniform(0.0, 0.06)
        curve = chain(bez((gx0, gy),
                          (gx0 - 0.14, gy + 0.10),
                          (back_x + 0.10, gy + 0.24),
                          (back_x + 0.03, gy + r.uniform(0.30, 0.42))))
        d.line(tr.pts(curve),                fill=rgba(scale(HAIR, 0.52), 42),
               width=tr.w(0.009), joint="curve")
    canvas.apply_masked(layer, panel_mask, blur=0.8)
    # v6.4 strand structure: grouped tapered strands following the
    # growth sweep (hairline -> back-down, curving with the skull),
    # drawn as two-segment strokes thinning toward the tip.  Anti-
    # pattern rules: seeded jitter LARGER than mean spacing, random
    # start/end/length/alpha per strand, three value families (dark
    # groove, mid, warm lit) never alternating regularly, and strand
    # groups separated by wider gaps.  Even spacing or uniform length
    # is what printed as herringbone/chevron in earlier rounds.
    layer, d = canvas.masked_layer(panel_mask)
    rs = random.Random(64)
    y = 0.52
    while y < 1.42:
        # group gap every few strands
        if rs.random() < 0.22:
            y += rs.uniform(0.035, 0.075)
        gy = y + rs.uniform(-0.020, 0.020)
        y += rs.uniform(0.011, 0.027)
        x0 = ear[0] + off - rs.uniform(-0.04, 0.16)
        # v6.8: upper strands shorter + much quieter (long diagonal
        # strokes on the smooth upper panel read as scratches);
        # lower strands keep structure where locks end
        upper = gy < 0.95
        x1 = back_x + rs.uniform(0.16, 0.42) if upper else back_x + rs.uniform(0.04, 0.34)
        drop = rs.uniform(0.10, 0.24) if upper else rs.uniform(0.20, 0.42)
        bow = rs.uniform(0.07, 0.15)
        fam = rs.random()
        a_scale = 0.42 if upper else 0.82
        if fam < 0.38:
            col = rgba(scale(HAIR, rs.uniform(0.36, 0.55)),
                       int(rs.randint(92, 138) * a_scale))
        elif fam < 0.76:
            col = rgba(mix(HAIR, (138, 102, 68), rs.uniform(0.25, 0.55)),
                       int(rs.randint(72, 116) * a_scale))
        else:
            col = rgba(mix(HAIR, (214, 168, 118), rs.uniform(0.42, 0.68)),
                       int(rs.randint(78, 122) * a_scale))
        pts = []
        for k in range(7):
            t = k / 6
            pts.append((lerp(x0, x1, t),
                        gy + drop * t * t + bow * math.sin(t * math.pi)))
        # taper: thick root half, thin tip half
        d.line(tr.pts(pts[:4]), fill=col,
               width=max(1, tr.w(rs.uniform(0.008, 0.014))), joint="curve")
        d.line(tr.pts(pts[3:]), fill=col,
               width=max(1, tr.w(rs.uniform(0.004, 0.008))), joint="curve")
    canvas.apply_masked(layer, panel_mask, blur=1.5)
    # v6.6 phone-size read: a broad warm lit mass over the top/back
    # skull (key light catching hair) + broken cool rim segments down
    # the back silhouette.  At 390px the v6.5 panel was one near-black
    # mass merging with the backdrop; value separation, not more
    # strands, is what reads at that size.  Rim is 3 short segments
    # with gaps (a continuous line printed as a blue wire in v6.2).
    canvas.soft_polygon(tr, _ellipse_pts(((back_x + ear[0]) / 2 - 0.04, 0.78),
                                         abs(ear[0] - back_x) * 0.52, 0.34),
                        rgba(mix(HAIR, (196, 150, 104), 0.42), 74),
                        blur=8, mask=panel_mask)
    canvas.soft_polygon(tr, _ellipse_pts((back_x + 0.13, 1.16), 0.16, 0.30),
                        rgba(mix(HAIR, (150, 112, 78), 0.34), 58),
                        blur=7, mask=panel_mask)
    # v6.7 rim arc segments REMOVED: even at alpha 32 they printed as
    # faint grey arcs floating inside the hair at closeup.  Back
    # separation now comes from lock value contrast + panel value.
    # stray flyaway locks breaking the front hairline + nape edge
    # (outside the mask on purpose, few and uneven)
    for fx, fy, ln, ang in ((ear[0] + off + 0.01, 0.66, 0.05, 0.5),):
        tip = (fx - math.sin(ang) * ln * 0.55, fy + math.cos(ang) * ln)
        mid = (fx - math.sin(ang) * ln * 0.18, fy + math.cos(ang) * ln * 0.55)
        canvas.stroke(tr, catmull([(fx, fy), mid, tip], samples=5),
                      rgba(scale(HAIR, 0.72), 120), 0.009)
    # lit sweep on the top clumps + cool rim down the back silhouette
    canvas.stroke(tr, chain(bez((back_x + 0.04, 0.52), (ear[0] - 0.02, 0.56),
                                (ear[0] + off - 0.02, 0.70),
                                (ear[0] + off, 0.92))),
                  rgba(mix(HAIR, (188, 142, 102), 0.45), 42), 0.010)  # v6.7
    # (no straight back-rim line: it printed as a blue wire in the hair;
    # back separation comes from the panel value against the backdrop)
    # shadow where hair meets skin along the front edge (contact AO)
    canvas.stroke(tr, front, rgba(scale(HAIR, 0.45), 130), 0.012)


def _fedora(canvas, tr, rig, face_mask):
    yaw = rig.yaw
    cx = lerp(0.0, -0.04, yaw)
    tilt = 0.04                       # brim dips toward the facing side
    def T(p):
        # compress the authored hat: lower crown, narrower brim, and the
        # brim edge lifted clear of the brows (v6 round 1 buried them)
        x = cx + (p[0] - cx) * 0.86
        return (x, 0.47 + (p[1] - 0.52) * 0.72 + (x - cx) * tilt)
    # brim shadow cast across the forehead (before hat, over skin)
    shadow = [T((cx - 0.72, 0.50)), T((cx + 0.78, 0.50)),
              T((cx + 0.62, 0.74)), T((cx - 0.58, 0.70))]
    canvas.soft_polygon(tr, shadow, rgba(SKIN_DEEP, 118), blur=9, mask=face_mask)
    # crown: tapered dome with pinch crease, shadow side / lit side
    crown = chain(
        bez(T((cx - 0.60, 0.52)), T((cx - 0.58, 0.02)),
            T((cx - 0.48, -0.26)), T((cx - 0.16, -0.30))),
        bez(T((cx - 0.16, -0.30)), T((cx + 0.22, -0.34)),
            T((cx + 0.52, -0.22)), T((cx + 0.60, 0.52))))
    canvas.polygon(tr, crown + [T((cx - 0.60, 0.52))], rgba(HAT))
    canvas.soft_polygon(tr, [T((cx - 0.60, 0.52)), T((cx - 0.56, -0.05)),
                             T((cx - 0.20, -0.28)), T((cx - 0.06, 0.52))],
                        rgba(HAT_DARK, 200), blur=7)
    canvas.stroke(tr, chain(bez(T((cx - 0.34, -0.27)), T((cx - 0.05, -0.16)),
                                T((cx + 0.26, -0.17)), T((cx + 0.44, -0.26)))),
                  rgba(HAT_DARK, 55), 0.015)
    canvas.stroke(tr, chain(bez(T((cx + 0.40, -0.18)), T((cx + 0.52, 0.08)),
                                T((cx + 0.55, 0.28)), T((cx + 0.56, 0.44)))),
                  rgba((255, 196, 128), 70), 0.010)
    # hat band
    band = [T((cx - 0.605, 0.33)), T((cx + 0.605, 0.33)),
            T((cx + 0.61, 0.52)), T((cx - 0.61, 0.52))]
    canvas.polygon(tr, band, rgba(scale(HAT_BAND, 0.78)))
    canvas.soft_polygon(tr, [T((cx - 0.61, 0.33)), T((cx - 0.10, 0.33)),
                             T((cx - 0.10, 0.52)), T((cx - 0.61, 0.52))],
                        rgba(scale(HAT_BAND, 0.45), 190), blur=6)
    canvas.stroke(tr, [T((cx + 0.30, 0.35)), T((cx + 0.42, 0.43)),
                       T((cx + 0.30, 0.51))], rgba(mix(HAT_BAND, (255, 170, 150), 0.5), 200),
                  0.014)
    # brim: perspective ellipse, lit top surface, dark front edge
    hw = lerp(0.94, 1.00, yaw)
    brim_top = chain(
        bez(T((cx - hw, 0.52)), T((cx - hw * 0.55, 0.40)),
            T((cx + hw * 0.55, 0.40)), T((cx + hw, 0.52))),
        bez(T((cx + hw, 0.52)), T((cx + hw * 0.55, 0.63)),
            T((cx - hw * 0.55, 0.63)), T((cx - hw, 0.52))))
    canvas.polygon(tr, brim_top, rgba(mix(HAT, (120, 150, 185), 0.28)))
    edge = chain(
        bez(T((cx - hw, 0.52)), T((cx - hw * 0.55, 0.63)),
            T((cx + hw * 0.55, 0.63)), T((cx + hw, 0.52))),
        bez(T((cx + hw, 0.52)), T((cx + hw * 0.55, 0.685)),
            T((cx - hw * 0.55, 0.685)), T((cx - hw, 0.52))))
    canvas.polygon(tr, edge, rgba(HAT_DARK))
    canvas.stroke(tr, chain(bez(T((cx - hw, 0.52)), T((cx - hw * 0.55, 0.40)),
                                T((cx + hw * 0.55, 0.40)), T((cx + hw, 0.52)))),
                  rgba((255, 205, 140), 115), 0.010)
    canvas.stroke(tr, chain(bez(T((cx - hw * 0.97, 0.545)), T((cx - hw * 0.5, 0.655)),
                                T((cx + hw * 0.5, 0.655)), T((cx + hw * 0.97, 0.545)))),
                  rgba((255, 190, 115), 82), 0.008)


# --------------------------------------------------------------------------
# Full head
# --------------------------------------------------------------------------
def _neck_only(canvas, tr, rig):
    """Neck without portrait shoulders/scarf wrap (Phase 3 coat owns those)."""
    m, yaw = rig.marks, rig.yaw
    na, nb = m["neck_a"], m["neck_b"]
    neck = [(na[0], na[1]), (nb[0], nb[1]), (nb[0] + 0.10, 2.30),
            (na[0] - 0.10, 2.30)]
    canvas.polygon(tr, neck, LIGHT.plane(SKIN, -0.55))
    canvas.soft_polygon(tr, [(na[0] - 0.05, 1.58), (nb[0] + 0.05, 1.58),
                             (nb[0] + 0.02, 1.90), (na[0] - 0.02, 1.90)],
                        rgba(SKIN_DEEP, 150), blur=8)
    canvas.stroke(tr, chain(bez((m["ear_a"][0] + 0.06, 1.30),
                                (na[0] + 0.10, 1.66), (na[0] + 0.16, 1.92),
                                (na[0] + 0.20, 2.16))),
                  rgba(SKIN_SHADOW, 150), 0.018)
    if yaw > 0.6:
        ax = lerp(nb[0], 0.30, (yaw - 0.6) / 0.4)
        # v6.2: soft throat shadow, not a floating chevron mark
        canvas.soft_polygon(tr, _ellipse_pts((ax + 0.01, 1.88), 0.045, 0.075),
                            rgba(SKIN_SHADOW, 105), blur=5)


def draw_head(canvas, tr, rig: FaceRig, hat=True, torso=True):
    m, e, yaw = rig.marks, rig.expression, rig.yaw
    if torso:
        _neck_and_shoulders(canvas, tr, rig)
    else:
        _neck_only(canvas, tr, rig)
    # sharp index 8 = cheekbone (front) / nose tip (profile).  v6.3:
    # keep the cheekbone corner in front/3-4, but let chaikin ROUND the
    # nose tip near profile -- a preserved corner there is the pointy
    # spike the profile chain suffered from
    outline = chaikin(rig.outline, iterations=2,
                      sharp=(8,) if yaw < 0.72 else ())
    face_mask = canvas.mask_of(tr, outline)
    if yaw < 0.30:  # ears peek from behind the skull from the front
        _ear(canvas, tr, _offset(m["ear_a"], -0.03, 0), rig.ear_scale, flip=-1)
        _ear(canvas, tr, _offset(m["ear_b"], 0.03, 0), rig.ear_scale, flip=1)
    _back_hair(canvas, tr, rig)
    # base form
    canvas.polygon(tr, outline, LIGHT.plane(SKIN, 0.05))
    # ---- form planes (soft, masked to the silhouette) --------------------
    def plane(points, facing, alpha, blur=13):
        # R3: plane edges were printing as diagonal bands across the
        # cheek; wider blur + lower alpha keeps the value structure
        # without visible polygon boundaries
        canvas.soft_polygon(tr, points,
                            LIGHT.plane(SKIN, facing, int(alpha * 0.80)),
                            blur=blur * 1.75, mask=face_mask)
    # shadow side / back of head
    plane([m["temple_a"], _offset(m["forehead_c"], -0.14, -0.1),
           (-0.10, 0.78), (-0.16, 1.02), (-0.21, 1.28),
           _offset(m["mouth_a"], -0.03, 0.0), m["chin_a"], m["jaw_a"],
           m["cheek_a"]],
          -0.66, 128, blur=18)
    # forehead dome (R1): central convex light, sides turning away into
    # temple shadow -- curvature read from value, not just silhouette
    plane(_ellipse_pts(_offset(m["forehead_c"], 0.05, 0.02), 0.34, 0.27),
          0.52, 118, blur=16)
    plane([m["temple_a"], _offset(m["temple_a"], 0.17, -0.16),
           _offset(m["brow_a_out"], 0.10, -0.02), _offset(m["eye_a"], -0.17, 0.02),
           _offset(m["cheek_a"], 0.06, -0.10)], -0.52, 104)
    if yaw < 0.85:
        plane([m["temple_b"], _offset(m["temple_b"], -0.15, -0.14),
               _offset(m["brow_b_out"], -0.08, -0.02),
               _offset(m["cheek_b"], -0.05, -0.08)],
              -0.30 * (1 - yaw * 0.6), 88)
    # brow ridge shelf: light above the sockets, shadow line under it
    plane([_offset(m["brow_a_out"], -0.03, -0.075),
           _offset(m["brow_b_out"], 0.02, -0.075),
           _offset(m["brow_b_out"], 0.0, 0.015),
           _offset(m["brow_a_out"], -0.02, 0.015)], 0.38, 84, blur=8)
    # temple hollow (near side)
    plane([m["temple_a"], _offset(m["eye_a"], -0.20, -0.16),
           _offset(m["eye_a"], -0.16, 0.10), _offset(m["cheek_a"], 0.05, -0.05)],
          -0.45, 102)
    # cheekbone crest (R1): a defined zygomatic ridge running from under
    # the eye out to the widest silhouette point, arch shadow beneath it,
    # then the hollow -- three values, so the bone reads as structure
    cheek_raise = e.cheek_raise * 0.035
    plane([_offset(m["eye_a"], -0.20, 0.075 - cheek_raise),
           _offset(m["eye_a"], 0.15, 0.085 - cheek_raise),
           _offset(m["wing_a"], -0.03, 0.0),
           _offset(m["cheek_a"], 0.10, 0.13),
           _offset(m["cheek_a"], 0.015, 0.02)], 0.60, 72, blur=16)
    plane([_offset(m["cheek_a"], 0.02, 0.10), _offset(m["cheek_a"], 0.16, 0.20),
           _offset(m["mouth_a"], 0.02, 0.02), _offset(m["mouth_a"], -0.06, 0.10)],
          -0.50, 60, blur=15)
    plane([_offset(m["cheek_a"], 0.10, 0.22), _offset(m["mouth_a"], -0.01, 0.04),
           _offset(m["mouth_a"], 0.07, 0.17), _offset(m["jaw_a"], 0.11, 0.03)],
          -0.34, 84)
    # far cheek plane (front / three-quarter only) -- v6.3 ellipse
    # masses for the same diagonal-edge reason as the near cheek
    if yaw < 0.8:
        plane(_ellipse_pts(_offset(m["cheek_b"], -0.10, 0.10), 0.20, 0.14),
              0.42 * (1 - yaw * 0.7), 66, blur=19)
        plane(_ellipse_pts(_offset(m["cheek_b"], -0.08, 0.30), 0.16, 0.11),
              -0.40, 72, blur=16)
    # jaw plane + chin light
    plane([m["jaw_a"], _offset(m["mouth_a"], 0, 0.14), m["chin_a"], m["chin"],
           m["chin_b"], _offset(m["mouth_b"], 0, 0.14), m["jaw_b"]],
          -0.30, 102)
    plane(_ellipse_pts(_offset(m["chin"], -0.02, -0.10), 0.16, 0.11),
          0.55, 112, blur=9)
    # ---- material variation (R3): forehead cooler/lighter, nose and
    # cheeks warmer, jaw cooler -- skin is not one flat material
    canvas.soft_polygon(tr, _ellipse_pts(_offset(m["forehead_c"], 0.03, 0.05),
                                         0.40, 0.30),
                        rgba(mix(SKIN_LIGHT, (214, 196, 188), 0.45), 52),
                        blur=18, mask=face_mask)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(m["nose_tip"], -0.10, 0.06),
                                         0.34, 0.24),
                        rgba(mix(SKIN, (196, 104, 78), 0.42), 46),
                        blur=16, mask=face_mask)
    canvas.soft_polygon(tr, [m["jaw_a"], m["chin_a"], m["chin"], m["chin_b"],
                             m["jaw_b"], _offset(m["mouth_b"], 0, 0.10),
                             _offset(m["mouth_a"], 0, 0.10)],
                        rgba(mix(SKIN_SHADOW, (92, 102, 128), 0.35), 58),
                        blur=14, mask=face_mask)
    # ---- painterly brushwork by form zone (R3): short strokes, each
    # zone angled along its surface -- forehead sweeps across, cheek
    # falls diagonally, jaw runs along the jawline.  One long diagonal
    # pass over the whole face was the streaky/muddy failure.
    xs = [p[0] for p in rig.outline]
    brush_form(canvas, tr, face_mask, (min(xs), 0.10, max(xs), 0.62),
               SKIN_LIGHT, SKIN_SHADOW, angle=0.10, count=34, seed=23,
               alpha=(9, 18), length=(0.10, 0.22), width=(0.014, 0.030))
    brush_form(canvas, tr, face_mask, (min(xs), 0.78, max(xs), 1.30),
               SKIN_LIGHT, SKIN_SHADOW, angle=0.36, count=34, seed=31,
               alpha=(7, 14), length=(0.08, 0.17), width=(0.012, 0.024))
    brush_form(canvas, tr, face_mask, (min(xs), 1.28, max(xs), 1.82),
               SKIN_LIGHT, SKIN_SHADOW, angle=0.30, count=30, seed=37,
               alpha=(8, 16), length=(0.08, 0.18), width=(0.012, 0.026))
    # ---- ambient occlusion (R3): contact shadow where forms meet --
    # inner canthus / nose bridge sides, under the lower lip, along the
    # jaw underside, temple-to-cheekbone junction
    for eye in (m["eye_a"], m["eye_b"]):
        canvas.soft_polygon(tr, _ellipse_pts(_offset(eye, 0.10 if eye is m["eye_a"] else -0.08, -0.01),
                                             0.075, 0.085),
                            rgba(SKIN_DEEP, 54), blur=8, mask=face_mask)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(m["mouth_c"], 0, 0.155),
                                         0.17, 0.045),
                        rgba(SKIN_DEEP, 62), blur=7, mask=face_mask)
    canvas.soft_polygon(tr, [m["jaw_a"], m["chin_a"], m["chin"], m["chin_b"],
                             m["jaw_b"], _offset(m["jaw_b"], -0.06, -0.10),
                             _offset(m["chin"], 0, -0.13),
                             _offset(m["jaw_a"], 0.06, -0.10)],
                        rgba(SKIN_DEEP, 66), blur=10, mask=face_mask)
    # stubble along jaw / chin / upper lip (short hatch, never speckles)
    jaw_mask = canvas.mask_of(tr, [_offset(m["cheek_a"], 0.04, 0.30),
                                   _offset(m["mouth_a"], -0.04, -0.10),
                                   _offset(m["mouth_b"], 0.04, -0.10),
                                   _offset(m["cheek_b"], -0.04, 0.30),
                                   m["jaw_b"], m["chin"], m["jaw_a"]])
    from PIL import Image, ImageChops
    jaw_mask = ImageChops.multiply(jaw_mask, face_mask)
    hatch(canvas, tr, jaw_mask, (min(xs), 1.30, max(xs), 1.84),
          scale(HAIR, 1.4), angle=1.25, count=52, seed=41,
          alpha=(5, 12), length=(0.014, 0.026))
    # ---- selective edge light (R3): warm rim only where the key light
    # grazes the turning silhouette (forehead->cheek->jaw on the facing
    # side), faint cool rim on the back edge; nowhere else, so edges
    # stay clean instead of outlined
    # v6.2: keep rim below the brim line -- the unfiltered outline rim
    # floated as a stray gold wire beside the fedora crown
    rim_pts = [p for p in catmull(rig.outline[3:13], samples=6) if p[1] > 0.54]
    layer, d = canvas.masked_layer(face_mask)
    d.line(tr.pts(rim_pts), fill=rgba((255, 196, 132), 118),
           width=tr.w(0.016), joint="curve")
    canvas.apply_masked(layer, face_mask, blur=2.2)
    back_pts = [p for p in catmull(rig.outline[18:23] + rig.outline[0:2],
                                   samples=6) if p[1] > 0.50]
    layer, d = canvas.masked_layer(face_mask)
    d.line(tr.pts(back_pts), fill=rgba((140, 200, 235), 62),
           width=tr.w(0.013), joint="curve")
    canvas.apply_masked(layer, face_mask, blur=2.2)
    # small specular accents: forehead dome + cheek crest only
    canvas.soft_polygon(tr, _ellipse_pts(_offset(m["forehead_c"], 0.13, -0.02),
                                         0.13, 0.075),
                        rgba(SKIN_HIGH, 92), blur=8, mask=face_mask)
    canvas.soft_polygon(tr, _ellipse_pts(_offset(m["cheek_a"], 0.20, -0.045),
                                         0.11, 0.045),
                        rgba(SKIN_HIGH, 80), blur=7, mask=face_mask)
    # ---- v6.2 profile planes at closeup scale ---------------------------
    # Forehead / brow shelf / socket / cheek / jaw as distinct soft
    # value planes that strengthen with yaw, so the profile is sculpted
    # planes turning in light, not one flat tan slab.  Kept inside the
    # face mask and clear of the hair panel drawn next.
    if yaw > 0.40:
        s = (yaw - 0.40) / 0.60
        # forehead plane: lit wedge sloping from brim to brow ridge
        plane([(m["forehead_c"][0] - 0.22, 0.44),
               (m["brow_a_in"][0] + 0.06, 0.52),
               (m["brow_a_in"][0] + 0.02, 0.66),
               (m["brow_a_out"][0] - 0.06, 0.70),
               (m["temple_a"][0] + 0.34, 0.52)],
              0.42, int(96 * s) + 30, blur=9)
        # brow shelf shadow band under the ridge, over the socket
        plane([_offset(m["brow_a_out"], -0.04, 0.015),
               _offset(m["brow_a_in"], 0.05, 0.01),
               _offset(m["eye_a"], 0.13, 0.055),
               _offset(m["eye_a"], -0.19, 0.06)],
              -0.62, int(110 * s) + 26, blur=7)
        # cheek plane: lit zygomatic mass bounded below by the hollow
        # shadow.  v6.3: ELLIPSE point sets, not polygons -- the old
        # polygon's straight eye->mouth edge printed as a diagonal
        # crease across the three-quarter cheek.  An ellipse boundary
        # has no straight run for the eye to catch, and wider blur at
        # mid-yaw keeps it a value shift, not a shape.
        cheek_c = _offset(m["cheek_a"], 0.30, 0.10)
        plane(_ellipse_pts(cheek_c, 0.30, 0.17),
              0.34, int(80 * s) + 18, blur=17)
        hollow_c = _offset(m["cheek_a"], 0.27, 0.33)
        plane(_ellipse_pts(hollow_c, 0.24, 0.13),
              -0.48, int(84 * s) + 18, blur=16)
        # jaw plane: darker underside turning away under the jawline
        plane([_offset(m["jaw_a"], 0.05, -0.06),
               _offset(m["mouth_a"], 0.0, 0.16),
               m["chin_a"], m["chin"],
               _offset(m["chin"], -0.10, 0.02),
               _offset(m["jaw_a"], 0.10, 0.10)],
              -0.40, int(92 * s) + 26, blur=9)
        # temple-to-cheekbone shadow notch in front of the ear
        plane(_ellipse_pts(_offset(m["ear_a"], 0.24, -0.10), 0.11, 0.20),
              -0.55, int(84 * s) + 20, blur=9)
    _side_hair(canvas, tr, rig)
    # ---- features ---------------------------------------------------------
    _nose(canvas, tr, rig, face_mask)
    _mouth(canvas, tr, rig)
    _eye(canvas, tr, rig, m["eye_b"], rig.eye_b_halfwidth, inner_dir=-1,
         alpha=int(255 * rig.far_eye_visibility))
    _eye(canvas, tr, rig, m["eye_a"], rig.eye_a_halfwidth, inner_dir=1)
    _brow(canvas, tr, rig, m["brow_b_out"], m["brow_b_in"],
          alpha=int(255 * rig.far_eye_visibility))
    _brow(canvas, tr, rig, m["brow_a_out"], m["brow_a_in"])
    # glabella creases (anger) / forehead lines (raised brows)
    if e.brow_anger > 0.55 and yaw < 0.75:
        gx = (m["brow_a_in"][0] + m["brow_b_in"][0]) / 2 if yaw < 0.8 else m["brow_a_in"][0] - 0.05
        for dx in (-0.035, 0.035):
            canvas.stroke(tr, [(gx + dx, m["brow_a_in"][1] - 0.055),
                               (gx + dx * 0.7, m["brow_a_in"][1] + 0.045)],
                          rgba(SKIN_DEEP, int(105 * e.brow_anger)), 0.008)
    if e.brow_raise > 0.35:
        for i in range(2):
            fy = 0.47 + i * 0.055
            canvas.stroke(tr, chain(bez((m["temple_a"][0] + 0.14, fy),
                                        (m["forehead_c"][0], fy - 0.03),
                                        (m["temple_b"][0] - 0.10, fy - 0.01),
                                        (m["temple_b"][0] - 0.04, fy + 0.02))),
                          rgba(SKIN_SHADOW, int(120 * e.brow_raise)), 0.009)
    if yaw >= 0.30:
        # v6.2: helix bulges BACK (-x, facing is +x), tragus toward the
        # face -- the old flip put the helix roll on the cheek side
        _ear(canvas, tr, m["ear_a"], rig.ear_scale, flip=-1)
        # jaw definition: shadow line under the jaw angle running to
        # the chin, plus a lit jaw plane edge above it (v6.1)
        canvas.stroke(tr, catmull([_offset(m["jaw_a"], 0.03, -0.02),
                                   _offset(m["chin_a"], 0.0, -0.015),
                                   _offset(m["chin"], -0.03, -0.03)],
                                  samples=6),
                      rgba(SKIN_DEEP, 78), 0.011)
    if hat:
        # hair cap under the fedora so no skin triangles peek beside crown
        minx = min(p[0] for p in rig.outline)
        cap = [(minx + 0.045, 0.54), (minx + 0.05, 0.22),
               (minx + 0.14, 0.04), (m["crown"][0] - 0.20, -0.03),
               (m["crown"][0] + 0.32, -0.03), (m["temple_b"][0] + 0.01, 0.10),
               (m["temple_b"][0] + 0.03, 0.30), (m["temple_b"][0] + 0.02, 0.54)]
        canvas.polygon(tr, cap, rgba(mix(HAIR, HAT_DARK, 0.45)))
        _fedora(canvas, tr, rig, face_mask)
    # no rim chords: straight segments float outside the curved
    # silhouette (jaw, nose) and read as gold wire, not light.  Edge
    # separation comes from the hat, hair mass and shadow planes.
    return face_mask
