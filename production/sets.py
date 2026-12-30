"""XSX Studio sets + hero props (multi-story milestone).

Two dressed sets and the props that travel between stories:

  workshop_meshes(t)   warm clockmaker interior (Story B)
  rooftop_meshes(t)    golden-hour rooftop     (Story C)
  pocket_watch(...)    hero prop, lid + stepping second hand
  kite_meshes(...)     hero prop, fluttering fabric + bow tail
  string_mesh(a, b)    sagging kite string (single Mesh)
  spool(center, yaw)   wooden string spool
  contact_shadow(...)  soft ground blob (list with one Mesh)

World conventions (shared with kit/cast): character height
~6.1 units, ground y=0, camera looks -z, +z toward camera,
x right.  Everything is a deterministic function of t (seconds)
so any frame can be re-rendered exactly; hash-scatter is used
instead of RNG state.  Built only from production.kit
primitives plus raw Mesh for the kite fabric grid.
"""
from __future__ import annotations

import math

import numpy as np

from production.kit import (box, cyl, disc, ellipsoid, grid_plane,
                            lerp, quad, tube, wall_plane)
from rendering.grade import contact_shadow_mesh
from rendering.mesh_renderer import Mesh, rotation_matrix

# ------------------------------------------------------------ palette

PLASTER = (212, 184, 150)
PLASTER_DARK = (180, 148, 116)
WOOD_DARK = (96, 62, 38)
WOOD_MID = (132, 90, 54)
WOOD_LIGHT = (168, 122, 76)
BRASS = (196, 148, 62)
GOLD = (214, 168, 74)
CREAM = (244, 234, 210)
INK = (42, 34, 30)
CRIMSON = (178, 38, 48)
TEAL = (38, 110, 108)


def _hash(i, salt=0):
    """Deterministic 0..1 scatter (no RNG state, frame-exact)."""
    v = math.sin(i * 127.1 + salt * 311.7) * 43758.5453
    return v - math.floor(v)


def _xform(meshes, yaw=0.0, pitch=0.0, roll=0.0, offset=(0, 0, 0),
           scale=1.0):
    """Rotate (yaw/pitch/roll degrees) + scale + translate."""
    m = rotation_matrix(yaw, pitch, roll)
    off = np.asarray(offset, float)
    return [Mesh((mesh.verts * scale) @ m.T + off, mesh.faces,
                 mesh.colors, mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name, alpha=mesh.alpha)
            for mesh in meshes]


def _rot_about(meshes, pivot, yaw=0.0, pitch=0.0, roll=0.0):
    m = rotation_matrix(yaw, pitch, roll)
    p = np.asarray(pivot, float)
    return [Mesh((mesh.verts - p) @ m.T + p, mesh.faces,
                 mesh.colors, mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name, alpha=mesh.alpha)
            for mesh in meshes]


def contact_shadow(x, z, rx, rz):
    """Soft-edged ground blob under a character/prop.
    Returns a one-element list so callers can always extend()."""
    return [contact_shadow_mesh(x, z, rx=rx, rz=rz,
                                color=(24, 16, 12), alpha=0.62)]


# ------------------------------------------------------------ small props


def _gear(center, r, color=BRASS, teeth=9, thick=0.045, yaw=0.0):
    """Flat gear lying on a surface: disc + teeth boxes + hub."""
    cx, cy, cz = center
    # pitch=-90: disc normal +y (pitch=+90 faces down, unlit)
    out = [disc(center, r, color, "gear", pitch=-90, seg=24,
                spec=0.35, shin=40),
           disc((cx, cy + thick * 0.6, cz), r * 0.34, WOOD_DARK,
                "gear-hub", pitch=-90, seg=16)]
    for i in range(teeth):
        a = 2 * math.pi * i / teeth + yaw
        tx, tz = cx + (r + 0.028) * math.sin(a), \
            cz + (r + 0.028) * math.cos(a)
        out.append(box((tx, cy, tz), (0.075, thick, 0.09), color,
                       "gear-tooth", yaw=math.degrees(a),
                       spec=0.35, shin=40))
    return out


def _book_stack(center, n=3, base_yaw=0.0):
    cols = [(122, 44, 48), (44, 74, 96), (58, 96, 66),
            (150, 104, 44)]
    out, y = [], center[1]
    for i in range(n):
        w = 0.62 - 0.07 * i
        out.append(box((center[0], y + 0.055, center[2]),
                       (w, 0.11, 0.44), cols[i % len(cols)],
                       "book", yaw=base_yaw + (i - 1) * 9))
        out.append(box((center[0], y + 0.055, center[2] + 0.012),
                       (w - 0.05, 0.085, 0.43), CREAM, "book-pages",
                       yaw=base_yaw + (i - 1) * 9))
        y += 0.115
    return out


def _jar(center, r, h, color):
    cx, cy, cz = center
    return [tube([(cx, cy, cz), (cx, cy + h * 0.8, cz),
                  (cx, cy + h, cz)], r, color, "jar", seg=12,
                 radii=[r * 0.92, r, r * 0.72], spec=0.25, shin=30),
            cyl((cx, cy + h, cz), (cx, cy + h + 0.05, cz),
                r * 0.78, WOOD_DARK, "jar-lid", seg=12)]


def _teacup(center):
    cx, cy, cz = center
    out = [disc((cx, cy + 0.012, cz), 0.17, CREAM, "saucer",
                pitch=-90, seg=20),
           tube([(cx, cy + 0.02, cz), (cx, cy + 0.16, cz)], 0.115,
                (238, 240, 244), "teacup", seg=16,
                radii=[0.075, 0.12], spec=0.3, shin=36),
           disc((cx, cy + 0.155, cz), 0.105, (122, 76, 40),
                "tea", pitch=-90, seg=16)]
    handle = [(cx + 0.11, cy + 0.13, cz), (cx + 0.19, cy + 0.10, cz),
              (cx + 0.19, cy + 0.05, cz), (cx + 0.10, cy + 0.04, cz)]
    out.append(tube(handle, 0.02, (238, 240, 244), "cup-handle",
                    seg=6))
    return out


def _clock(center, r, t, phase=0.0, case=WOOD_DARK, face=CREAM):
    """Round wall clock facing +z.  Second hand sweeps slowly
    (one revolution / 30 s so motion reads in a short shot);
    hour/minute sit at a characterful time offset by phase."""
    cx, cy, cz = center
    out = [disc((cx, cy, cz - 0.05), r * 1.04, case, "clock-case",
                seg=28),
           disc((cx, cy, cz), r, face, "clock-face", seg=28,
                spec=0.15),
           disc((cx, cy, cz + 0.02), r * 1.02, case, "clock-rim",
                seg=28, inner=r * 0.9)]
    for i in range(12):
        a = 2 * math.pi * i / 12
        big = i % 3 == 0
        out.append(box((cx + r * 0.78 * math.sin(a),
                        cy + r * 0.78 * math.cos(a), cz + 0.03),
                       (0.045 if big else 0.025,
                        r * (0.17 if big else 0.1), 0.02),
                       INK, "clock-mark", roll=-math.degrees(a)))
    hands = [(phase + 5.4, r * 0.52, 0.055, INK),          # hour
             (phase * 1.7 + 1.05, r * 0.78, 0.04, INK),   # minute
             (t * 2 * math.pi / 30.0 + phase, r * 0.85, 0.018,
              CRIMSON)]                                    # second
    for ang, ln, wd, col in hands:
        out.append(box((cx + ln * 0.42 * math.sin(ang),
                        cy + ln * 0.42 * math.cos(ang), cz + 0.045),
                       (wd, ln, 0.018), col, "clock-hand",
                       roll=-math.degrees(ang)))
    out.append(ellipsoid((cx, cy, cz + 0.05), (0.045, 0.045, 0.03),
                         BRASS, "clock-pin", seg=10, rings=6))
    return out


def _pendulum_clock(center, t):
    """Tall case clock: round face over a glazed pendulum box."""
    cx, cy, cz = center          # cy = face centre height
    out = _clock(center, 0.52, t, phase=2.2, case=(74, 48, 30))
    out.append(box((cx, cy - 1.05, cz - 0.06), (0.78, 1.5, 0.16),
                   (74, 48, 30), "pendulum-case"))
    out.append(box((cx, cy - 1.05, cz + 0.03), (0.56, 1.28, 0.03),
                   (52, 36, 26), "pendulum-well"))
    swing = 0.21 * math.sin(t * 2.3)   # bob stays inside the case
    pivot = np.array([cx, cy - 0.42, cz + 0.06])
    bob = pivot + np.array([math.sin(swing) * 0.98,
                            -math.cos(swing) * 0.98, 0])
    out.append(cyl(tuple(pivot), tuple(bob), 0.022, BRASS,
                   "pendulum-rod", seg=6, spec=0.4, shin=44))
    out.append(disc(tuple(bob), 0.17, GOLD, "pendulum-bob", seg=20,
                    spec=0.45, shin=48))
    out.append(quad([(cx - 0.28, cy - 0.41, cz + 0.09),
                     (cx + 0.28, cy - 0.41, cz + 0.09),
                     (cx + 0.28, cy - 1.69, cz + 0.09),
                     (cx - 0.28, cy - 1.69, cz + 0.09)],
                    (255, 246, 220), "pendulum-glass", alpha=0.13))
    return out


# ------------------------------------------------------------ workshop


def workshop_meshes(t):
    """Warm clockmaker workshop.  Bench top y=2.55 spanning
    x -1.9..1.9, z -0.9..0.1; back wall z=-3.2; window right
    pouring a light shaft down-left; three wall clocks plus a
    pendulum clock; dust drifting in the shaft.  Animated by t:
    pendulum, second hands, lamp sway, dust."""
    out = []

    # --- room shell -------------------------------------------------
    def plaster(x, y):
        v = 7 * math.sin(x * 1.6) + 4 * math.sin(x * 4.3 + y)
        base = PLASTER if y > 1.55 else PLASTER_DARK
        warm = 6 * max(0.0, 1 - abs(x - 3.9) / 3.5)  # window side
        return (base[0] + v + warm, base[1] + v * 0.8 + warm * 0.6,
                base[2] + v * 0.6)

    out.append(wall_plane(-6.2, 6.2, 0, 7.6, -3.2, plaster,
                          "workshop-wall", nx=28, ny=14))
    out.append(box((0, 1.55, -3.14), (12.4, 0.09, 0.07), WOOD_MID,
                   "wainscot-trim"))
    # side hint walls, angled away so the room has depth
    out.append(quad([(-6.2, 0, -3.2), (-6.2, 7.6, -3.2),
                     (-7.3, 7.6, 2.6), (-7.3, 0, 2.6)],
                    (172, 138, 104), "side-wall-l"))
    out.append(quad([(6.2, 0, -3.2), (7.3, 0, 2.6),
                     (7.3, 7.6, 2.6), (6.2, 7.6, -3.2)],
                    (204, 170, 132), "side-wall-r"))
    # ceiling beams
    for bz in (-2.4, -0.4, 1.6):
        out.append(box((0, 7.25, bz), (12.4, 0.34, 0.3), WOOD_DARK,
                       "beam"))

    def planks(x, z):
        p = math.floor((x + 6.2) / 0.78)
        frac = ((x + 6.2) / 0.78) % 1.0
        tone = 0.86 + 0.24 * _hash(p, 7)
        grain = 6 * math.sin(z * 6.0 + p * 2.7)
        seam = 0.52 if frac < 0.18 else 1.0
        return ((130 + grain) * tone * seam,
                (90 + grain * 0.7) * tone * seam,
                (56 + grain * 0.4) * tone * seam)

    out.append(grid_plane(-6.2, 6.2, -3.2, 8.0, 0.0, planks,
                          "workshop-floor", nx=80, nz=34, spec=0.08))

    # rug in front of the bench (layered flat quads + medallion)
    def flat(x0, x1, z0, z1, y, color, name):
        return quad([(x0, y, z1), (x1, y, z1), (x1, y, z0),
                     (x0, y, z0)], color, name)
    out.append(flat(-2.5, 2.5, 0.35, 2.5, 0.015, (128, 46, 44),
                    "rug"))
    out.append(flat(-2.28, 2.28, 0.55, 2.3, 0.022, (168, 96, 58),
                    "rug-inner"))
    out.append(flat(-1.9, 1.9, 0.85, 2.0, 0.028, (116, 52, 52),
                    "rug-field"))
    out.append(disc((0, 0.034, 1.42), 0.42, (196, 150, 84),
                    "rug-medallion", pitch=-90, seg=20))

    # --- window (right of back wall) + shaft + dust -----------------
    wx0, wx1, wy0, wy1, wz = 3.25, 4.85, 3.35, 6.05, -3.16
    out.append(quad([(wx0, wy0, wz), (wx1, wy0, wz),
                     (wx1, wy1, wz), (wx0, wy1, wz)],
                    (255, 226, 164), "window-panes", spec=0.2))
    out.append(quad([(wx0 + 0.1, wy1 - 0.9, wz + 0.01),
                     (wx1 - 0.15, wy1 - 0.9, wz + 0.01),
                     (wx1 - 0.15, wy1 - 0.08, wz + 0.01),
                     (wx0 + 0.1, wy1 - 0.08, wz + 0.01)],
                    (255, 242, 198), "window-sky", spec=0.2))
    frame = WOOD_DARK
    for fx in (wx0, (wx0 + wx1) / 2, wx1):
        out.append(box((fx, (wy0 + wy1) / 2, wz + 0.04),
                       (0.09, wy1 - wy0 + 0.12, 0.09), frame,
                       "window-frame"))
    for fy in (wy0, wy0 + (wy1 - wy0) / 3, wy0 + 2 * (wy1 - wy0) / 3,
               wy1):
        out.append(box(((wx0 + wx1) / 2, fy, wz + 0.04),
                       (wx1 - wx0 + 0.12, 0.09, 0.09), frame,
                       "window-muntin"))
    out.append(box(((wx0 + wx1) / 2, wy0 - 0.08, wz + 0.14),
                   (wx1 - wx0 + 0.34, 0.09, 0.34), WOOD_MID,
                   "windowsill"))
    # potted herb on the sill
    out += _jar((4.55, wy0 - 0.03, wz + 0.16), 0.13, 0.2,
                (164, 84, 54))
    for i in range(4):
        out.append(ellipsoid((4.55 + 0.09 * math.sin(i * 1.9),
                              wy0 + 0.34 + 0.05 * _hash(i, 3),
                              wz + 0.16 + 0.07 * math.cos(i * 1.9)),
                             (0.13, 0.15, 0.13), (74, 128, 62),
                             "herb", seg=10, rings=7))
    # translucent shaft slanting down-left + warm floor pool
    out.append(quad([(wx0 + 0.08, wy1 - 0.1, wz + 0.06),
                     (wx1 - 0.08, wy1 - 0.1, wz + 0.06),
                     (2.35, 0.03, 1.15), (0.55, 0.03, 1.15)],
                    (255, 224, 160), "light-shaft", alpha=0.10))
    out.append(quad([(wx0 + 0.08, wy0 + 0.15, wz + 0.06),
                     (wx1 - 0.08, wy0 + 0.15, wz + 0.06),
                     (3.1, 0.03, 0.5), (1.3, 0.03, 0.5)],
                    (255, 224, 160), "light-shaft-low", alpha=0.07))
    out.append(flat(0.5, 3.2, 0.35, 1.7, 0.04, (255, 216, 150),
                    "light-pool"))
    out[-1] = _xform([out[-1]])[0]
    out[-1].alpha[:] = 0.22
    out[-1]._translucent = True
    # dust motes drifting inside the shaft volume
    for i in range(40):
        u, v, w = _hash(i, 11), _hash(i, 12), _hash(i, 13)
        top_x = lerp(wx0 + 0.15, wx1 - 0.15, u)
        bot_x = lerp(0.7, 2.3, u)
        x = lerp(bot_x, top_x, v) + 0.07 * math.sin(t * 0.35 + i)
        y = lerp(0.25, wy1 - 0.3, v) + 0.05 * math.sin(t * 0.22
                                                        + i * 1.7)
        z = lerp(1.0, wz + 0.25, v) + (w - 0.5) * 0.5
        r = 0.010 + 0.013 * _hash(i, 14)
        out.append(ellipsoid((x, y, z), (r, r, r),
                             (255, 244, 214), "dust", seg=6, rings=4,
                             alpha=0.34))

    # --- wall clocks --------------------------------------------------
    out += _clock((-3.55, 5.55, -3.08), 0.72, t, phase=0.6)
    out += _clock((-1.55, 6.15, -3.08), 0.46, t, phase=3.4,
                  case=(52, 66, 74), face=(238, 228, 204))
    out += _clock((1.35, 5.85, -3.08), 0.58, t, phase=5.1,
                  case=(110, 52, 44))
    out += _pendulum_clock((-4.9, 5.55, -3.06), t)
    # small framed gear picture, clear of the lamp
    out.append(box((2.38, 6.25, -3.12), (0.85, 0.65, 0.06),
                   WOOD_DARK, "picture-frame"))
    out.append(quad([(2.01, 5.98, -3.08), (2.75, 5.98, -3.08),
                     (2.75, 6.52, -3.08), (2.01, 6.52, -3.08)],
                    (214, 184, 132), "picture"))
    out += _gear((2.38, 6.25, -3.06), 0.17, teeth=8)
    out[-10:] = _rot_about(out[-10:], (2.38, 6.25, -3.06), pitch=90)

    # --- shelves left + right with jars / boxes / books --------------
    def shelf(cx, y, wdt, seed):
        items = [box((cx, y, -2.92), (wdt, 0.07, 0.5), WOOD_MID,
                     "shelf"),
                 box((cx - wdt / 2 + 0.12, y - 0.16, -3.02),
                     (0.07, 0.26, 0.3), WOOD_DARK, "bracket"),
                 box((cx + wdt / 2 - 0.12, y - 0.16, -3.02),
                     (0.07, 0.26, 0.3), WOOD_DARK, "bracket")]
        x = cx - wdt / 2 + 0.28
        i = 0
        while x < cx + wdt / 2 - 0.25:
            k = _hash(seed + i, 21)
            if k < 0.45:
                r = 0.11 + 0.05 * _hash(seed + i, 22)
                items += _jar((x, y + 0.035, -2.92), r,
                              0.3 + 0.22 * _hash(seed + i, 23),
                              [(150, 170, 160), (196, 150, 96),
                               (140, 110, 140)][i % 3])
                x += r * 2 + 0.14
            elif k < 0.75:
                items.append(box((x, y + 0.19, -2.92),
                                 (0.34, 0.32, 0.36),
                                 [(122, 84, 52), (84, 104, 88),
                                  (150, 70, 58)][i % 3], "shelf-box",
                                 yaw=(_hash(seed + i, 24) - 0.5) * 14))
                x += 0.46
            else:
                items += _book_stack((x, y + 0.035, -2.92), n=2,
                                     base_yaw=90)
                x += 0.52
            i += 1
        return items

    out += shelf(-3.35, 3.55, 2.5, 100)
    out += shelf(-3.35, 2.45, 2.5, 140)
    out += shelf(4.05, 2.35, 2.1, 180)
    # pegboard of hanging tools, left of bench
    out.append(box((-2.55, 4.35, -3.13), (0.95, 1.5, 0.05),
                   (150, 112, 74), "pegboard"))
    for i, (px, ln) in enumerate([(-2.82, 0.62), (-2.55, 0.8),
                                  (-2.28, 0.55)]):
        out.append(cyl((px, 4.95, -3.04), (px, 4.95 - ln, -3.04),
                       0.035, WOOD_LIGHT, "tool-handle", seg=8))
        out.append(box((px, 4.9 - ln, -3.04), (0.13, 0.2, 0.04),
                       (96, 104, 114), "tool-head", spec=0.4,
                       shin=44))

    # --- workbench ----------------------------------------------------
    top_y = 2.55
    out.append(box((0, top_y - 0.09, -0.4), (3.8, 0.18, 1.0),
                   WOOD_LIGHT, "bench-top",
                   top_color=(188, 142, 92)))
    out.append(box((0, top_y - 0.34, -0.4), (3.55, 0.32, 0.88),
                   WOOD_MID, "bench-apron"))
    for sx in (-1, 1):
        for sz in (-1, 1):
            out.append(box((sx * 1.72, 1.08, -0.4 + sz * 0.38),
                           (0.17, 2.16, 0.17), WOOD_DARK, "bench-leg"))
    out.append(box((0, 0.62, -0.4), (3.5, 0.09, 0.8), WOOD_MID,
                   "bench-shelf"))
    for i, dx in enumerate((-1.18, 0.0, 1.18)):
        out.append(box((dx, 2.13, 0.075), (1.02, 0.34, 0.05),
                       (146, 102, 62), "drawer"))
        out.append(box((dx, 2.13, 0.105), (0.86, 0.22, 0.02),
                       (128, 88, 52), "drawer-panel"))
        out.append(ellipsoid((dx, 2.13, 0.15), (0.055, 0.055, 0.045),
                             BRASS, "drawer-knob", seg=10, rings=7,
                             spec=0.4, shin=44))
    # clutter on the lower shelf
    out += _book_stack((-1.25, 0.67, -0.4), n=3, base_yaw=6)
    out.append(box((0.35, 0.92, -0.42), (0.85, 0.5, 0.6),
                   (110, 78, 48), "crate"))
    out += _jar((1.35, 0.67, -0.4), 0.17, 0.48, (150, 170, 160))
    # bench vice, left end
    out.append(box((-1.62, top_y + 0.1, -0.62), (0.34, 0.2, 0.3),
                   (70, 84, 96), "vice", spec=0.35, shin=40))
    out.append(box((-1.62, top_y + 0.3, -0.62), (0.1, 0.24, 0.3),
                   (88, 102, 114), "vice-jaw", spec=0.35, shin=40))
    out.append(cyl((-1.62, top_y + 0.12, -0.28),
                   (-1.62, top_y + 0.12, -0.05), 0.03,
                   (168, 172, 178), "vice-handle", seg=8))

    # --- bench props --------------------------------------------------
    # open notebook / sketch sheet centre-left of the bench
    out.append(quad([(-0.72, top_y + 0.012, 0.02),
                     (0.08, top_y + 0.012, 0.02),
                     (0.08, top_y + 0.012, -0.52),
                     (-0.72, top_y + 0.012, -0.52)],
                    (246, 238, 218), "bench-paper"))
    out.append(cyl((-0.55, top_y + 0.035, -0.08),
                   (-0.12, top_y + 0.035, -0.34), 0.022,
                   (232, 178, 74), "pencil", seg=6))
    out += _gear((-0.95, top_y + 0.03, -0.1), 0.23, teeth=10,
                 yaw=0.4)
    out += _gear((-0.42, top_y + 0.03, -0.62), 0.15, teeth=8,
                 color=(172, 128, 66), yaw=1.1)
    out += _gear((1.02, top_y + 0.03, -0.68), 0.11, teeth=8,
                 color=(150, 154, 160), yaw=2.0)
    # screwdriver lying diagonally
    out.append(cyl((-0.15, top_y + 0.055, -0.12),
                   (0.28, top_y + 0.055, -0.3), 0.055, CRIMSON,
                   "screwdriver-handle", seg=10, spec=0.25))
    out.append(cyl((0.28, top_y + 0.04, -0.3),
                   (0.62, top_y + 0.04, -0.44), 0.018,
                   (190, 194, 200), "screwdriver-shaft", seg=6,
                   spec=0.5, shin=52))
    # magnifier: brass ring + glass + handle, lying flat
    mx, mz = -1.18, -0.52
    out.append(disc((mx, top_y + 0.035, mz), 0.21, BRASS,
                    "magnifier-ring", pitch=-90, seg=24, inner=0.175,
                    spec=0.4, shin=44))
    out.append(disc((mx, top_y + 0.032, mz), 0.175,
                    (220, 238, 246), "magnifier-glass", pitch=-90,
                    seg=24, alpha=0.22))
    out.append(cyl((mx + 0.16, top_y + 0.04, mz + 0.15),
                   (mx + 0.42, top_y + 0.04, mz + 0.36), 0.035,
                   WOOD_DARK, "magnifier-handle", seg=8))
    # oil can, back right of bench
    ox, oz = 1.55, -0.68
    out.append(tube([(ox, top_y, oz), (ox, top_y + 0.3, oz),
                     (ox, top_y + 0.44, oz)], 0.14, (120, 128, 136),
                    "oil-can", seg=14, radii=[0.15, 0.14, 0.05],
                    spec=0.4, shin=44))
    out.append(tube([(ox, top_y + 0.44, oz),
                     (ox - 0.16, top_y + 0.62, oz + 0.05)], 0.02,
                    BRASS, "oil-spout", seg=6))
    out += _book_stack((1.42, top_y, -0.18), n=3, base_yaw=-8)
    out += _teacup((-1.5, top_y, -0.08))
    out += _jar((0.78, top_y, -0.72), 0.11, 0.3, (196, 150, 96))
    # scattered screws / springs: tiny bright bits
    for i in range(10):
        sx = -0.6 + 1.5 * _hash(i, 31)
        sz = -0.75 + 0.6 * _hash(i, 32)
        out.append(ellipsoid((sx, top_y + 0.02, sz),
                             (0.028, 0.018, 0.028), (200, 204, 210),
                             "screw", seg=6, rings=4, spec=0.5,
                             shin=52))
    # hero pocket watch resting open on the bench
    out += pocket_watch((0.45, top_y + 0.07, -0.22), yaw=-24,
                        pitch=-72, lid_open=0.55, tick_phase=t,
                        scale=1.3)

    # stools either side, front
    for sx, sz in ((-2.75, 0.95), (2.85, 0.75)):
        out.append(cyl((sx, 1.32, sz), (sx, 1.46, sz), 0.42,
                       WOOD_MID, "stool-seat", seg=18))
        for i in range(3):
            a = 2 * math.pi * i / 3 + 0.5
            out.append(cyl((sx + 0.3 * math.sin(a), 1.34,
                            sz + 0.3 * math.cos(a)),
                           (sx + 0.38 * math.sin(a), 0.0,
                            sz + 0.38 * math.cos(a)), 0.045,
                           WOOD_DARK, "stool-leg", seg=7))

    # --- hanging lamp above bench (tiny sway) -------------------------
    lamp = [cyl((0, 7.1, -0.4), (0, 5.78, -0.4), 0.022, INK,
                "lamp-cord", seg=6),
            tube([(0, 5.82, -0.4), (0, 5.56, -0.4), (0, 5.34, -0.4)],
                 0.3, (52, 96, 88), "lamp-shade", seg=20,
                 radii=[0.13, 0.34, 0.54], spec=0.3, shin=36),
            ellipsoid((0, 5.38, -0.4), (0.105, 0.125, 0.105),
                      (255, 214, 140), "lamp-bulb", seg=14, rings=10,
                      spec=0.2),
            disc((0, 5.36, -0.4), 0.42, (255, 206, 128),
                 "lamp-glow", pitch=-90, seg=20, alpha=0.16)]
    sway = 1.1 * math.sin(t * 0.85)
    out += _rot_about(lamp, (0, 7.1, -0.4), roll=sway)

    return out


# ------------------------------------------------------------ rooftop


def _plant(center, s=1.0, pot=(164, 84, 54)):
    cx, cy, cz = center
    out = [tube([(cx, cy, cz), (cx, cy + 0.5 * s, cz)], 0.34 * s,
                pot, "plant-pot", seg=14,
                radii=[0.26 * s, 0.36 * s]),
           cyl((cx, cy + 0.48 * s, cz), (cx, cy + 0.58 * s, cz),
               0.38 * s, pot, "plant-rim", seg=14)]
    greens = [(66, 122, 60), (84, 142, 68), (52, 104, 56)]
    for i in range(5):
        a = i * 2.4
        out.append(ellipsoid(
            (cx + 0.3 * s * math.sin(a),
             cy + (0.85 + 0.22 * _hash(i, 41)) * s,
             cz + 0.3 * s * math.cos(a)),
            (0.34 * s, 0.3 * s, 0.34 * s), greens[i % 3],
            "plant-leaf", seg=10, rings=7))
    out.append(ellipsoid((cx, cy + 1.22 * s, cz),
                         (0.36 * s, 0.34 * s, 0.36 * s), greens[1],
                         "plant-top", seg=10, rings=7))
    return out


def rooftop_meshes(t):
    """Golden-hour rooftop: parapet, water tank, AC/vents, bulb
    string, plants, crates, skyline silhouettes with lit windows
    at z=-14..-20, birds crossing.  No kite (separate prop)."""
    out = []

    def tiles(x, z):
        fx = abs(((x + 7) / 1.4) % 1.0 - 0.5)
        fz = abs(((z + 4.5) / 1.4) % 1.0 - 0.5)
        line = 0.78 if max(fx, fz) > 0.46 else 1.0
        tone = 0.94 + 0.1 * _hash(math.floor(x / 1.4) * 7
                                  + math.floor(z / 1.4), 51)
        return (172 * line * tone, 138 * line * tone,
                112 * line * tone)

    out.append(grid_plane(-7, 7, -4.5, 8.6, 0.0, tiles,
                          "rooftop-floor", nx=56, nz=48, spec=0.06))
    # parapets: back full width, sides partial toward camera
    out.append(box((0, 0.55, -4.5), (14.4, 1.1, 0.36),
                   (158, 116, 92), "parapet"))
    out.append(box((0, 1.16, -4.5), (14.6, 0.13, 0.54),
                   (182, 140, 108), "parapet-cap"))
    for sx in (-1, 1):
        out.append(box((sx * 6.4, 0.55, -2.2), (0.36, 1.1, 4.6),
                       (150, 110, 88), "parapet-side"))
        out.append(box((sx * 6.4, 1.16, -2.2), (0.54, 0.13, 4.8),
                       (174, 134, 104), "parapet-side-cap"))

    # --- skyline silhouettes + sparse lit windows --------------------
    x = -15.0
    bi = 0
    while x < 15.0:
        wdt = 1.7 + 1.8 * _hash(bi, 61)
        hgt = 3.2 + 6.2 * _hash(bi, 62) ** 1.4
        dep = 1.6 + 1.2 * _hash(bi, 63)
        z = -14.5 - 4.5 * _hash(bi, 64)
        shade = 0.8 + 0.45 * _hash(bi, 65)
        col = (58 * shade, 52 * shade, 84 * shade)
        out.append(box((x + wdt / 2, hgt / 2 - 1.6, z),
                       (wdt, hgt, dep), col, "skyline"))
        if _hash(bi, 66) > 0.55:      # rooftop nub / antenna
            out.append(box((x + wdt / 2, hgt - 1.35, z),
                           (0.34, 0.55, 0.34), col, "skyline-nub"))
        cols = max(2, int(wdt / 0.42))
        rows = max(3, int(hgt / 0.62))
        for r_i in range(rows):
            for c_i in range(cols):
                if _hash(bi * 131 + r_i * 17 + c_i, 67) > 0.17:
                    continue
                wx = x + (c_i + 0.5) * wdt / cols
                wy = 0.1 + (r_i + 0.5) * (hgt - 1.9) / rows
                if wy < 0.15:
                    continue
                lit = (255, 196 + 40 * _hash(c_i + r_i, 68), 110)
                out.append(quad(
                    [(wx - 0.075, wy - 0.11, z + dep / 2 + 0.02),
                     (wx + 0.075, wy - 0.11, z + dep / 2 + 0.02),
                     (wx + 0.075, wy + 0.11, z + dep / 2 + 0.02),
                     (wx - 0.075, wy + 0.11, z + dep / 2 + 0.02)],
                    lit, "skyline-window", spec=0.15))
        x += wdt + 0.35 + 0.7 * _hash(bi, 69)
        bi += 1

    # --- water tank, back-left ---------------------------------------
    tx, tz = -4.3, -3.15
    for sx in (-1, 1):
        for sz in (-1, 1):
            out.append(cyl((tx + sx * 0.78, 0, tz + sz * 0.78),
                           (tx + sx * 0.62, 1.7, tz + sz * 0.62),
                           0.07, WOOD_DARK, "tank-leg", seg=7))
    out.append(tube([(tx, 1.62, tz), (tx, 3.55, tz)], 1.02,
                    (140, 96, 66), "tank-body", seg=18))
    out.append(tube([(tx, 3.55, tz), (tx, 4.42, tz)], 0.6,
                    (104, 68, 46), "tank-roof", seg=18,
                    radii=[1.1, 0.12]))
    for by in (1.95, 2.6, 3.25):
        out.append(tube([(tx, by, tz), (tx, by + 0.1, tz)], 1.045,
                        (66, 42, 28), "tank-band", seg=18))
    for i in range(5):                 # ladder rungs
        out.append(box((tx + 1.06, 0.45 + i * 0.62, tz),
                       (0.05, 0.05, 0.44), (96, 100, 106),
                       "tank-rung", spec=0.35))

    # --- AC unit, vents, pipes ----------------------------------------
    ax, az = 4.15, -3.35
    out.append(box((ax, 0.72, az), (1.7, 1.44, 0.95),
                   (168, 172, 174), "ac-unit", spec=0.25, shin=30))
    out.append(disc((ax - 0.32, 0.78, az + 0.49), 0.46,
                    (52, 58, 64), "ac-fan", seg=22))
    out.append(disc((ax - 0.32, 0.78, az + 0.51), 0.46,
                    (128, 134, 138), "ac-grille", seg=22, inner=0.4,
                    spec=0.35))
    out.append(disc((ax - 0.32, 0.78, az + 0.51), 0.27,
                    (128, 134, 138), "ac-grille", seg=18, inner=0.22,
                    spec=0.35))
    for i in range(3):
        out.append(box((ax - 0.32, 0.78, az + 0.5), (0.13, 0.8, 0.02),
                       (96, 104, 110), "ac-blade",
                       roll=i * 60 + 18 * math.sin(t * 0.4)))
    for i in range(4):
        out.append(box((ax + 0.55, 0.42 + i * 0.24, az + 0.49),
                       (0.5, 0.09, 0.03), (110, 116, 120), "ac-vent"))
    out.append(box((-1.9, 0.5, -3.7), (1.15, 1.0, 0.8),
                   (148, 128, 108), "vent-box"))
    out.append(tube([(-1.9, 1.0, -3.7), (-1.9, 1.75, -3.7),
                     (-1.55, 1.95, -3.7)], 0.21, (156, 160, 164),
                    "vent-pipe", seg=12, spec=0.35, shin=40))
    out.append(tube([(2.2, 0, -4.1), (2.2, 1.5, -4.1),
                     (2.2, 1.85, -3.8)], 0.13, (120, 126, 132),
                    "pipe", seg=10, spec=0.35))
    out.append(tube([(-5.9, 0.16, -1.2), (-5.9, 0.16, -4.2),
                     (-4.9, 0.16, -4.2)], 0.11, (132, 138, 144),
                    "pipe-run", seg=10, spec=0.35))

    # --- bulb string between two poles --------------------------------
    p0 = np.array([-3.5, 4.65, -1.9])
    p1 = np.array([3.7, 4.85, -2.1])
    for p in (p0, p1):
        out.append(cyl((p[0], 0, p[2]), tuple(p), 0.055, WOOD_DARK,
                       "bulb-pole", seg=8))
        out.append(ellipsoid((p[0], 0.09, p[2]), (0.3, 0.1, 0.3),
                             (140, 124, 104), "pole-base", seg=10,
                             rings=6))
    wire = []
    for i in range(25):
        k = i / 24
        pt = p0 * (1 - k) + p1 * k
        pt[1] -= 0.78 * math.sin(math.pi * k)
        pt[1] += 0.03 * math.sin(t * 1.3 + k * 6) * math.sin(
            math.pi * k)
        wire.append(tuple(pt))
    out.append(tube(wire, 0.016, INK, "bulb-wire", seg=5))
    for i in range(11):
        k = (i + 0.5) / 11
        pt = p0 * (1 - k) + p1 * k
        pt[1] -= 0.78 * math.sin(math.pi * k)
        pt[1] += 0.03 * math.sin(t * 1.3 + k * 6) * math.sin(
            math.pi * k)
        out.append(cyl(tuple(pt), (pt[0], pt[1] - 0.12, pt[2]),
                       0.032, INK, "bulb-socket", seg=6))
        flicker = 0.94 + 0.06 * math.sin(t * 7 + i * 2.3)
        out.append(ellipsoid((pt[0], pt[1] - 0.26, pt[2]),
                             (0.11, 0.13, 0.11),
                             (255 * flicker, 216 * flicker,
                              140 * flicker),
                             "bulb", seg=10, rings=7, spec=0.2))
        out.append(disc((pt[0], pt[1] - 0.24, pt[2] + 0.02), 0.21,
                        (255, 196, 116), "bulb-glow", seg=14,
                        alpha=0.14))

    # --- plants, crates, barrel, pigeons -------------------------------
    out += _plant((-5.7, 0, -0.4), 1.15)
    out += _plant((5.75, 0, -0.7), 1.0, pot=(72, 104, 110))
    out += _plant((-2.9, 0, -4.0), 0.8)
    out += _plant((5.9, 0, 1.5), 0.85)
    for i, (cx, cy, cz, yw) in enumerate(
            [(2.72, 0.42, -0.85, 8), (2.78, 1.26, -0.9, -6),
             (3.62, 0.42, -0.45, 20)]):
        out.append(box((cx, cy, cz), (0.84, 0.84, 0.84),
                       (150, 112, 70) if i % 2 == 0 else
                       (132, 96, 60), "crate", yaw=yw))
        out.append(box((cx, cy, cz), (0.88, 0.14, 0.88), WOOD_DARK,
                       "crate-band", yaw=yw))
    out.append(tube([(-5.55, 0, 1.35), (-5.55, 1.05, 1.35)], 0.42,
                    (74, 112, 118), "barrel", seg=16,
                    radii=[0.4, 0.44], spec=0.3))
    for by in (0.28, 0.72):
        out.append(tube([(-5.55, by, 1.35), (-5.55, by + 0.08, 1.35)],
                        0.445, (52, 78, 84), "barrel-band", seg=16))
    for i, px in enumerate((-1.4, 1.9)):
        py = 1.23
        out.append(ellipsoid((px, py + 0.13, -4.45),
                             (0.15, 0.13, 0.2), (128, 132, 146),
                             "pigeon", seg=10, rings=7))
        bob = 0.02 * math.sin(t * 3.1 + i * 2.0)
        out.append(ellipsoid((px + 0.05, py + 0.3 + bob, -4.3),
                             (0.09, 0.09, 0.09), (104, 112, 134),
                             "pigeon-head", seg=9, rings=6))
        out.append(box((px - 0.02, py + 0.16, -4.68),
                       (0.13, 0.03, 0.22), (96, 100, 116),
                       "pigeon-tail", pitch=-18))

    # --- birds crossing the sky ----------------------------------------
    for i in range(5):
        speed = 0.55 + 0.22 * _hash(i, 71)
        bx = ((i * 5.3 + t * speed * 2.2) % 30.0) - 15.0
        by = 7.6 + 2.0 * _hash(i, 72) + 0.25 * math.sin(t * 0.8 + i)
        bz = -11.0 - 4.0 * _hash(i, 73)
        flap = 0.55 * math.sin(t * 9.0 + i * 1.9)
        s = 0.34 + 0.14 * _hash(i, 74)
        for side in (-1, 1):
            tip_y = by + flap * s
            out.append(quad(
                [(bx, by, bz), (bx + side * s, tip_y, bz - 0.06),
                 (bx + side * s * 1.05, tip_y - 0.07, bz - 0.2),
                 (bx, by - 0.05, bz - 0.16)],
                (44, 40, 58), "bird"))
        out.append(ellipsoid((bx, by - 0.02, bz - 0.06),
                             (0.07, 0.06, 0.16), (44, 40, 58),
                             "bird-body", seg=8, rings=5))
    return out


# ------------------------------------------------------------ pocket watch


def pocket_watch(center, yaw=0, pitch=0, roll=0, lid_open=0.0,
                 tick_phase=0.0, scale=1.0):
    """Gold pocket watch, built facing +z (radius 0.16) then
    placed at center.  lid_open 0..1 swings the front lid about
    its left-edge hinge.  tick_phase is seconds: the second hand
    steps once per second, minute/hour advance from a 10:10
    hero pose.  Chain drapes from the bow in local space, so it
    follows the watch orientation."""
    out = []
    # case + face
    out.append(tube([(0, 0, -0.038), (0, 0, 0.038)], 0.16, GOLD,
                    "watch-case", seg=30, spec=0.55, shin=56))
    out.append(disc((0, 0, -0.04), 0.15, (188, 144, 60),
                    "watch-back", seg=30, spec=0.5, shin=52))
    out.append(disc((0, 0, 0.04), 0.136, (248, 240, 218),
                    "watch-face", seg=30, spec=0.12))
    out.append(disc((0, 0, 0.046), 0.16, GOLD, "watch-rim", seg=30,
                    inner=0.136, spec=0.55, shin=56))
    for i in range(12):
        a = 2 * math.pi * i / 12
        big = i % 3 == 0
        out.append(box((0.112 * math.sin(a), 0.112 * math.cos(a),
                        0.05),
                       (0.012 if big else 0.007,
                        0.03 if big else 0.018, 0.006),
                       INK, "watch-mark", roll=-math.degrees(a)))
    sec = (math.floor(tick_phase) % 60) / 60 * 2 * math.pi
    minute = (10 + tick_phase / 60.0) / 60 * 2 * math.pi
    hour = ((10 + 10 / 60 + tick_phase / 3600.0) % 12) / 12 \
        * 2 * math.pi
    for ang, ln, wd, col in ((hour, 0.072, 0.016, INK),
                             (minute, 0.108, 0.011, INK),
                             (sec, 0.118, 0.005, CRIMSON)):
        out.append(box((ln * 0.4 * math.sin(ang),
                        ln * 0.4 * math.cos(ang), 0.056),
                       (wd, ln, 0.006), col, "watch-hand",
                       roll=-math.degrees(ang)))
    out.append(ellipsoid((0, 0, 0.058), (0.014, 0.014, 0.01),
                         GOLD, "watch-pin", seg=9, rings=6,
                         spec=0.55, shin=56))
    # glass + highlight
    out.append(disc((0, 0, 0.066), 0.132, (226, 242, 248),
                    "watch-glass", seg=28, alpha=0.18))
    out.append(ellipsoid((-0.055, 0.07, 0.07), (0.045, 0.02, 0.006),
                         (255, 255, 250), "watch-highlight", seg=10,
                         rings=6, alpha=0.35))
    # crown + bow ring
    out.append(cyl((0, 0.15, 0), (0, 0.2, 0), 0.028, GOLD,
                   "watch-stem", seg=10, spec=0.55, shin=56))
    out.append(tube([(0, 0.215, -0.03), (0, 0.215, 0.03)], 0.045,
                    GOLD, "watch-crown", seg=14, spec=0.55, shin=56))
    out.append(disc((0, 0.315, 0), 0.058, GOLD, "watch-bow", seg=20,
                    inner=0.036, spec=0.55, shin=56))
    # front lid, hinged at the left edge (x=-0.16)
    lid = [disc((0, 0, 0.082), 0.157, (222, 178, 84), "watch-lid",
                seg=30, spec=0.55, shin=56),
           disc((0, 0, 0.088), 0.115, (198, 154, 64),
                "watch-lid-ring", seg=26, inner=0.1, spec=0.55,
                shin=56),
           disc((0, 0, 0.088), 0.045, (232, 190, 96),
                "watch-lid-medallion", seg=18, spec=0.6, shin=60),
           # inner face, seen once the lid swings open
           disc((0, 0, 0.076), 0.13, (240, 216, 160),
                "watch-lid-inner", seg=26, spec=0.45, shin=50),
           disc((0, 0, 0.074), 0.09, (206, 162, 70),
                "watch-lid-inner-ring", seg=22, inner=0.076,
                spec=0.55, shin=56)]
    lid = _rot_about(lid, (-0.16, 0, 0.082),
                     yaw=-115.0 * max(0.0, min(1.0, lid_open)))
    out += lid
    # chain draping from the bow, down and to the right
    pts = []
    for i in range(17):
        k = i / 16
        pts.append((0.34 * k * k * (3 - 2 * k),   # S-drape
                    0.36 - 0.54 * k + 0.18 * math.sin(math.pi * k)
                    * (1 - k),
                    0.03 * math.sin(k * 5.0)))
    out.append(tube(pts, 0.008, (206, 162, 70), "watch-chain",
                    seg=6, spec=0.5, shin=52))
    for i in range(1, 16, 2):
        out.append(disc(pts[i], 0.02, GOLD, "watch-link", seg=10,
                        inner=0.011, yaw=70 if i % 4 == 1 else 0,
                        spec=0.55, shin=56))
    return _xform(out, yaw=yaw, pitch=pitch, roll=roll,
                  offset=center, scale=scale)


# ------------------------------------------------------------ kite + string


def kite_meshes(pos, yaw, pitch, roll, t, scale=1.0):
    """Diamond kite (1.1 wide, 1.5 tall local) with fluttering
    two-tone fabric, spars, bridle and a bow tail trailing
    down-back.  Placed at pos with yaw/pitch/roll degrees."""
    nx, ny = 6, 8
    verts, colors, faces = [], [], []
    for j in range(ny + 1):
        v = -1 + 2 * j / ny               # -1 bottom .. 1 top
        y = v * 0.75
        # widest at y=0.15, points at both ends
        if y >= 0.15:
            hw = 0.55 * (0.75 - y) / 0.6
        else:
            hw = 0.55 * (y + 0.75) / 0.9
        hw = max(hw, 0.012)
        for i in range(nx + 1):
            u = -1 + 2 * i / nx
            flutter = 0.055 * math.sin(t * 6.2 + u * 3.1 + v * 4.3) \
                * abs(u) ** 1.5
            bow = -0.09 * u * u + 0.05 * (1 - u * u) * (1 - v * v)
            verts.append((u * hw, y, bow + flutter))
            if abs(u) < 0.2:
                colors.append((232, 178, 74))        # gold spine
            elif u < 0:
                colors.append((198, 32, 44))         # crimson half
            else:
                colors.append((248, 238, 216))       # cream half
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c, d = a + 1, a + nx + 1, a + nx + 2
            faces += [(a, b, d), (a, d, c)]
    fabric = Mesh(np.array(verts, float), np.array(faces, int),
                  np.array(colors, float), specular=0.12,
                  shininess=20, double_sided=True, name="kite-fabric")
    out = [fabric,
           cyl((0, 0.71, -0.025), (0, -0.71, -0.025), 0.018,
               WOOD_LIGHT, "kite-spar-v", seg=7),
           cyl((-0.51, 0.15, -0.025), (0.51, 0.15, -0.025), 0.018,
               WOOD_LIGHT, "kite-spar-h", seg=7),
           tube([(0, 0.62, 0.0), (0, 0.18, 0.3), (0, -0.5, 0.0)],
                0.008, CREAM, "kite-bridle", seg=5)]
    # tail: string curve + alternating fluttering bows
    tail = []
    for i in range(13):
        k = i / 12
        tail.append((0.3 * math.sin(t * 2.4 + i * 0.75) * k,
                     -0.75 - i * 0.21,
                     -0.07 * i - 0.12 * math.sin(t * 1.8 + i * 0.6)
                     * k))
    out.append(tube(tail, 0.011, CREAM, "kite-tail", seg=5))
    bow_cols = [CRIMSON, (232, 178, 74), (246, 236, 214), TEAL]
    for bi in range(6):
        i = 2 + bi * 2
        cx, cy, cz = tail[min(i, 12)]
        flutter_roll = 24 * math.sin(t * 5.0 + bi * 1.4)
        for side in (-1, 1):
            out.append(box((cx + side * 0.1, cy, cz),
                           (0.19, 0.09, 0.012),
                           bow_cols[bi % len(bow_cols)], "kite-bow",
                           yaw=side * 18,
                           roll=side * (26 + flutter_roll)))
    return _xform(out, yaw=yaw, pitch=pitch, roll=roll, offset=pos,
                  scale=scale)


def string_mesh(a, b, sag=0.3, t=0):
    """Single Mesh: catenary-ish kite string from a to b with
    sag (world units at midpoint) and a slight wind sway."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    pts = []
    for i in range(21):
        k = i / 20
        pt = a * (1 - k) + b * k
        bell = math.sin(math.pi * k)
        pt[1] -= sag * bell
        pt[0] += 0.035 * math.sin(t * 1.7 + k * 5.2) * bell
        pt[2] += 0.025 * math.cos(t * 1.3 + k * 4.1) * bell
        pts.append(tuple(pt))
    return tube(pts, 0.008, (248, 240, 220), "kite-string", seg=5,
                spec=0.05)


def spool(center, yaw):
    """Wooden string spool standing at center (centre of the
    spool), wound cream string, loose end trailing out.
    yaw rotates the loose end around the spool."""
    out = [tube([(0, -0.13, 0), (0, 0.13, 0)], 0.105,
                (246, 238, 216), "spool-string", seg=16,
                radii=[0.1, 0.1])]
    # winding ribs
    for i in range(5):
        y = -0.1 + i * 0.05
        out.append(tube([(0, y, 0), (0, y + 0.018, 0)], 0.112,
                        (232, 220, 192), "spool-rib", seg=16))
    for sy in (-1, 1):
        out.append(disc((0, sy * 0.15, 0), 0.165, WOOD_LIGHT,
                        "spool-flange", pitch=-90, seg=20))
        out.append(cyl((0, sy * 0.12, 0), (0, sy * 0.16, 0), 0.07,
                       WOOD_MID, "spool-hub", seg=12))
    out.append(disc((0, 0.165, 0), 0.035, INK, "spool-hole",
                    pitch=-90, seg=12))
    loose = [(0.1, 0.05, 0.02), (0.3, -0.02, 0.12),
             (0.52, -0.13, 0.2), (0.78, -0.15, 0.16)]
    out.append(tube(loose, 0.009, (248, 240, 220), "spool-loose",
                    seg=5))
    return _xform(out, yaw=yaw, offset=center)
