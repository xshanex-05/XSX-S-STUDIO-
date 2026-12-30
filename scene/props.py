"""Reusable animated props + layered background motion (XSX Studio).

Everything is procedural mesh geometry through the depth-buffer
renderer -- no textures, no AI images.  Props are pure functions of
`time` (and street `scroll` for parallax), so any episode can place
them and the audio layer can sync to the same event constants.

Systems:
  * elevated train on a track with pillars (passes left->right)
  * flying cars on two background lanes with light trails
  * swinging foreground lantern (pendulum) + moving light pool
  * steam vents, puddle ripples, crates/barrel foreground dressing
  * foreground parallax pillars
  * lightning flash envelope shared with audio thunder sync
"""
from __future__ import annotations

import math

import numpy as np

from character.body3d import _box
from rendering.mesh_renderer import Mesh, rotation_matrix
from scene.street3d import (_box_flat, _ellipse_pool, _fbm,
                            _glow_disc, _light_cone, _merge_by_name,
                            _plane, _reflection_streaks)

# ---- shared event timeline (visual + audio sync contract) ----
TRAIN_START, TRAIN_END = 2.2, 6.4     # train crosses the frame
THUNDER_T = 8.6                       # lightning flash moment
PAPER_T = 6.3                         # envelope grip / paper rustle
WALK_OMEGA = 5.2                      # matches animation.clips walk


def train_x(t):
    """Train centre x at time t (constant speed crossing)."""
    if t <= TRAIN_START:
        return -13.0
    if t >= TRAIN_END:
        return 13.0
    k = (t - TRAIN_START) / (TRAIN_END - TRAIN_START)
    return -13.0 + 26.0 * k


def lightning_intensity(t):
    """Triple-pulse lightning envelope, 0..1 (flash at THUNDER_T)."""
    v = 0.0
    for dt, amp, decay in ((0.0, 1.0, 14.0), (0.18, 0.75, 11.0),
                           (0.45, 0.45, 7.0)):
        x = t - THUNDER_T - dt
        if x >= 0:
            v += amp * math.exp(-x * decay)
    return min(v, 1.0)


def footfall_times(t0, t1):
    """Walk footfall times: phase = WALK_OMEGA*t crosses k*pi."""
    k0 = math.ceil(WALK_OMEGA * t0 / math.pi)
    out, k = [], k0
    while True:
        t = k * math.pi / WALK_OMEGA
        if t > t1:
            return out
        out.append(t)
        k += 1


def _quad(verts, color, name):
    cols = np.tile(np.asarray(color, float), (4, 1))
    return Mesh(np.array(verts, float), np.array([(0, 1, 2), (0, 2, 3)]),
                np.clip(cols, 0, 255), specular=0.0, shininess=4,
                double_sided=True, name=name)


def _disc(center, r, color, name, seg=16):
    """Opaque flat disc facing camera (wheel, hub)."""
    c = np.asarray(center, float)
    verts = [c] + [c + np.array([math.cos(2 * math.pi * j / seg) * r,
                                 math.sin(2 * math.pi * j / seg) * r,
                                 0.0]) for j in range(seg)]
    faces = [(0, 1 + (j + 1) % seg, 1 + j) for j in range(seg)]
    cols = np.tile(np.asarray(color, float), (seg + 1, 1))
    return Mesh(np.array(verts), np.array(faces), cols,
                specular=0.25, shininess=30, double_sided=True,
                name=name)


def _cylinder(center, r, h, color, name, seg=16, r_top=None):
    """Open/closed vertical prism (barrel body, hoops)."""
    c = np.asarray(center, float)
    rt = r if r_top is None else r_top
    verts, colors = [], []
    col = np.asarray(color, float)
    for yy, rr in ((-h / 2, r), (h / 2, rt)):
        for j in range(seg):
            a = 2 * math.pi * j / seg
            verts.append(c + np.array([math.cos(a) * rr, yy,
                                       math.sin(a) * rr]))
            colors.append(col * (0.72 + 0.28 * max(math.sin(a), 0)))
    verts.append(c + np.array([0, h / 2, 0.0]))
    colors.append(col * 0.9)
    faces = []
    for j in range(seg):
        j2 = (j + 1) % seg
        faces += [(j, seg + j, seg + j2), (j, seg + j2, j2),
                  (2 * seg, seg + j2, seg + j)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.18, shininess=24, double_sided=True,
                name=name)


def _diag(cx, cy, z, length, deg, thick, color, name):
    """Thin box rotated in the screen plane (truss, pantograph)."""
    return _box((cx, cy, z), (length, thick, thick), color,
                name=name, rot=rotation_matrix(roll_deg=deg))


def _train_meshes(t, scroll):
    meshes = []
    z, y = -6.9, 8.35
    # --- track: beam, twin rails, sleepers, girder truss, pillars
    meshes.append(_box((0, y - 0.55, z), (26, 0.22, 0.9),
                       (30, 38, 54), name="track-beam"))
    for rz in (-0.30, 0.30):
        meshes.append(_box((0, y - 0.38, z + rz), (26, 0.07, 0.09),
                           (96, 110, 132), name="track-rail"))
    off = scroll * 0.30 % 0.55
    for i in range(48):  # sleepers marching with parallax
        sx = -13.0 + i * 0.55 - off
        meshes.append(_box((sx, y - 0.45, z), (0.20, 0.06, 1.06),
                           (34, 38, 48), name="track-sleeper"))
    # girder truss under the beam: lower chord + diagonals
    meshes.append(_box((0, y - 1.28, z + 0.30), (26, 0.10, 0.10),
                       (24, 30, 44), name="track-girder"))
    for i in range(30):
        gx = -12.7 + i * 0.88 - (scroll * 0.30 % 0.88)
        meshes.append(_diag(gx, y - 0.94, z + 0.30, 0.98,
                            42 if i % 2 == 0 else -42, 0.055,
                            (28, 36, 52), "track-girder"))
        meshes.append(_box((gx, y - 0.94, z + 0.30),
                           (0.055, 0.68, 0.055), (28, 36, 52),
                           name="track-girder"))
    for i in range(6):
        x = -10.5 + i * 3.5 - (scroll * 0.30 % 3.5)
        meshes.append(_box((x, (y - 0.6) / 2, z), (0.34, y - 0.6, 0.5),
                           (22, 28, 42), name="track-pillar"))
        meshes.append(_box((x, y - 0.72, z), (0.72, 0.16, 0.72),
                           (30, 38, 54), name="track-pillar-cap"))
        meshes.append(_box((x, 0.14, z), (0.66, 0.28, 0.66),
                           (18, 23, 34), name="track-pillar-base"))
    cx = train_x(t)
    if cx < -12 or cx > 12:
        return meshes
    for car in range(4):
        x = cx - car * 2.55
        body = np.array([58, 74, 98.0]) if car % 2 == 0 \
            else np.array([48, 64, 88.0])
        meshes.append(_box((x, y + 0.25, z), (2.35, 1.05, 0.85),
                           body, name="train-car"))
        meshes.append(_box((x, y + 0.86, z), (2.42, 0.16, 0.92),
                           body * 0.72, name="train-roof"))
        meshes.append(_plane((x, y + 0.72, z + 0.44), 2.36, 0.05,
                             body * 1.35, name="train-roofline"))
        # roof AC units + vent slats
        for ux in (-0.55, 0.5):
            meshes.append(_box((x + ux, y + 1.00, z),
                               (0.78, 0.13, 0.52), body * 0.88,
                               name="train-roof-unit"))
            for v in range(3):
                meshes.append(_plane(
                    (x + ux - 0.22 + v * 0.22, y + 1.00, z + 0.27),
                    0.10, 0.07, body * 0.55, name="train-vent"))
        meshes.append(_box((x, y - 0.36, z), (2.2, 0.18, 0.7),
                           (18, 22, 32), name="train-skirt"))
        # bogies + wheels sitting on the near rail
        for bx in (-0.78, 0.78):
            meshes.append(_box((x + bx, y - 0.42, z + 0.10),
                               (0.72, 0.20, 0.62), (14, 17, 24),
                               name="train-bogie"))
            for wx in (-0.22, 0.22):
                # proud of the beam front face so wheels read
                meshes.append(_disc((x + bx + wx, y - 0.50, z + 0.48),
                                    0.145, (16, 19, 27),
                                    "train-wheel"))
                meshes.append(_disc((x + bx + wx, y - 0.50, z + 0.50),
                                    0.055, (88, 100, 120),
                                    "train-hub"))
        # windows with frames; one dark per car
        for wi in range(4):
            wx = x - 0.645 + wi * 0.43
            lit = not (wi == (car + 1) % 4)
            col = (255, 205, 130) if lit else (30, 40, 58)
            meshes.append(_plane((wx, y + 0.40, z + 0.435),
                                 0.40, 0.51, (16, 20, 30),
                                 name="train-window-frame"))
            meshes.append(_plane((wx, y + 0.40, z + 0.45),
                                 0.33, 0.43, col,
                                 name="train-window"))
            meshes.append(_plane((wx, y + 0.40, z + 0.455),
                                 0.03, 0.43, (16, 20, 30),
                                 name="train-window-mullion"))
            if lit:  # soft spill from lit windows
                meshes.append(_glow_disc(
                    (wx, y + 0.40, z + 0.50), 0.34, 0.38,
                    (255, 205, 130), alpha=0.13,
                    name="train-window-glow"))
                # passenger silhouette in some lit windows:
                # head disc + shoulders, dark against the glass
                if (wi + car) % 2 == 0:
                    meshes.append(_disc(
                        (wx + 0.03, y + 0.47, z + 0.462), 0.075,
                        (52, 40, 34), "train-passenger", seg=12))
                    meshes.append(_plane(
                        (wx + 0.03, y + 0.27, z + 0.462),
                        0.21, 0.20, (52, 40, 34),
                        name="train-passenger"))
                # curtain strip across the top of the glass
                meshes.append(_plane(
                    (wx, y + 0.56, z + 0.458), 0.33, 0.10,
                    (150, 96, 66), name="train-curtain"))
        # sliding doors near each car end: frame, panels, seam, window
        for dx in (-1.02, 1.02):
            meshes.append(_plane((x + dx, y + 0.16, z + 0.435),
                                 0.34, 0.92, (14, 18, 27),
                                 name="train-door-frame"))
            meshes.append(_plane((x + dx, y + 0.16, z + 0.445),
                                 0.29, 0.87, body * 0.82,
                                 name="train-door"))
            meshes.append(_plane((x + dx, y + 0.42, z + 0.455),
                                 0.20, 0.30, (255, 214, 145),
                                 name="train-door-window"))
            meshes.append(_plane((x + dx, y + 0.16, z + 0.455),
                                 0.025, 0.87, (12, 15, 22),
                                 name="train-door-seam"))
        meshes.append(_plane((x, y - 0.08, z + 0.44), 2.3, 0.10,
                             (205, 72, 72), name="train-stripe"))
        if car < 3:  # gangway bellows between cars
            meshes.append(_box((x - 1.27, y + 0.22, z),
                               (0.20, 0.92, 0.72), (12, 15, 22),
                               name="train-gangway"))
        if car in (1, 3):  # pantograph: base, arms, contact strip
            px = x + 0.1
            meshes.append(_box((px, y + 0.99, z), (0.72, 0.06, 0.4),
                               (20, 24, 34), name="train-pantograph"))
            for sgn in (-1, 1):
                meshes.append(_diag(px + sgn * 0.17, y + 1.22, z,
                                    0.62, sgn * 48, 0.04,
                                    (36, 42, 56),
                                    "train-pantograph"))
                meshes.append(_diag(px + sgn * 0.17, y + 1.48, z,
                                    0.62, -sgn * 48, 0.04,
                                    (36, 42, 56),
                                    "train-pantograph"))
            meshes.append(_box((px, y + 1.72, z), (0.86, 0.045, 0.16),
                               (52, 60, 76), name="train-pantograph"))
    # headlight + layered glow + pool on the track; red tail light
    hx = cx + 1.25
    meshes.append(_box((hx, y + 0.1, z + 0.2), (0.16, 0.3, 0.5),
                       (255, 240, 200), name="train-headlight"))
    meshes.append(_glow_disc((hx + 0.15, y + 0.1, z + 0.55),
                             0.95, 0.75, (255, 232, 180),
                             alpha=0.34, name="train-glow"))
    meshes.append(_glow_disc((hx + 0.15, y + 0.1, z + 0.57),
                             0.42, 0.34, (255, 244, 210),
                             alpha=0.42, name="train-glow"))
    meshes.append(_ellipse_pool((hx + 1.5, y - 0.40, z + 0.3),
                                1.8, 0.55, (255, 224, 165),
                                name="train-light-pool", alpha=0.52))
    # warm window-light reflection streaking on the street below
    meshes += _reflection_streaks(
        cx - 2.5, z + 0.9, np.array((255, 205, 130.0)),
        alpha=0.30, length=3.6, width=0.55, seed=17,
        name="train-streak")
    tx = cx - 3 * 2.55 - 1.22
    meshes.append(_box((tx, y + 0.15, z + 0.2), (0.12, 0.18, 0.4),
                       (255, 70, 70), name="train-taillight"))
    meshes.append(_glow_disc((tx - 0.1, y + 0.15, z + 0.5),
                             0.5, 0.45, (255, 80, 80), alpha=0.30,
                             name="train-glow"))
    return meshes


def _flying_cars(t):
    meshes = []
    lanes = [(9.3, -7.6, 3.4, (140, 220, 255), 0.0),
             (8.55, -5.6, -4.6, (255, 170, 110), 7.0),
             (10.1, -8.4, 2.6, (255, 120, 140), 13.0)]
    for y, z, speed, col, off in lanes:
        x = ((off + t * speed + 13) % 26) - 13
        direction = 1 if speed > 0 else -1
        meshes.append(_box((x, y, z), (0.95, 0.22, 0.4),
                           (38, 48, 66), name="flying-car"))
        meshes.append(_box((x - direction * 0.08, y + 0.17, z),
                           (0.5, 0.16, 0.34), (52, 66, 88),
                           name="flying-car-cabin"))
        meshes.append(_box((x + direction * 0.52, y, z),
                           (0.1, 0.12, 0.3), col, name="car-light"))
        meshes.append(_glow_disc((x + direction * 0.58, y, z + 0.1),
                                 0.42, 0.30, col, alpha=0.34,
                                 name="car-glow"))
        # alpha-fading light trail behind (bright colour, low a)
        for k in range(5):
            tx = x - direction * (0.75 + k * 0.55)
            meshes.append(_plane((tx, y, z), 0.52, 0.055, col,
                                 name="car-trail",
                                 alpha=0.42 * (1 - k / 5) ** 1.4))
    return meshes


def _lantern(t):
    """Swinging foreground lantern, pendulum from a bracket."""
    pivot = np.array([-2.9, 5.35, 2.2])
    length = 1.25
    ang = 0.30 * math.sin(t * 1.85) + 0.06 * math.sin(t * 4.1)
    bob = pivot + np.array([math.sin(ang) * length,
                            -math.cos(ang) * length, 0.0])
    meshes = [_box((-3.55, 5.4, 2.2), (1.4, 0.09, 0.09),
                   (24, 30, 42), name="lantern-bracket"),
              _box((-4.2, 2.7, 2.2), (0.16, 5.4, 0.16),
                   (20, 26, 38), name="lantern-post")]
    # chain as thin quad pivot->bob
    side = np.array([0.018, 0, 0])
    meshes.append(_quad([pivot - side, pivot + side, bob + side,
                         bob - side], (60, 66, 80), "lantern-chain"))
    sway = 0.92 + 0.08 * math.sin(t * 7.3)
    meshes.append(_box(tuple(bob + [0, 0.34, 0]), (0.46, 0.09, 0.46),
                       (30, 27, 25), name="lantern-cap"))
    meshes.append(_box(tuple(bob + [0, 0.43, 0]), (0.16, 0.10, 0.16),
                       (30, 27, 25), name="lantern-ring"))
    meshes.append(_box(tuple(bob), (0.34, 0.56, 0.34),
                       np.array([255, 196, 110.0]) * sway,
                       name="lantern-glass"))
    # bright flame core inside the glass
    meshes.append(_box(tuple(bob + [0, -0.04, 0.10]),
                       (0.13, 0.30, 0.13),
                       np.array([255, 236, 190.0]) * sway,
                       name="lantern-flame"))
    # frame bars: 4 corner posts + top/bottom rails, proud of glass
    for sx in (-1, 1):
        for sz in (-1, 1):
            meshes.append(_box(
                tuple(bob + [sx * 0.185, 0, sz * 0.185]),
                (0.045, 0.62, 0.045), (22, 20, 19),
                name="lantern-bar"))
    for ry in (-0.29, 0.0, 0.29):
        meshes.append(_box(tuple(bob + [0, ry, 0.185]),
                           (0.42, 0.04, 0.04), (22, 20, 19),
                           name="lantern-bar"))
        meshes.append(_box(tuple(bob + [0, ry, -0.185]),
                           (0.42, 0.04, 0.04), (22, 20, 19),
                           name="lantern-bar"))
    meshes.append(_box(tuple(bob + [0, -0.34, 0]), (0.44, 0.08, 0.44),
                       (30, 27, 25), name="lantern-base"))
    # layered glow discs + alpha pool + streak toward camera
    meshes.append(_glow_disc(tuple(bob + [0, 0, 0.30]), 1.05, 1.05,
                             np.array([255, 196, 110.0]) * sway,
                             alpha=0.26, name="lantern-glow"))
    meshes.append(_glow_disc(tuple(bob + [0, 0, 0.32]), 0.5, 0.5,
                             np.array([255, 220, 160.0]) * sway,
                             alpha=0.36, name="lantern-glow"))
    meshes.append(_light_cone(
        (bob[0], bob[1] - 0.25, bob[2]), 0.05, 1.15,
        np.array([255, 196, 110.0]) * sway, alpha=0.06,
        name="lantern-cone"))
    meshes.append(_ellipse_pool((bob[0], 0.016, bob[2] + 0.2),
                                1.2, 1.55,
                                np.array([255, 196, 110.0]) * sway,
                                name="lantern-pool", alpha=0.54))
    meshes += _reflection_streaks(
        bob[0], bob[2] + 0.7, np.array([255, 196, 110.0]) * sway,
        alpha=0.52, length=2.6, width=0.34, seed=7,
        name="lantern-streak")
    return meshes


def _steam(t):
    """Soft layered puffs: each puff is 2 stacked alpha discs
    (wide faint halo + brighter core) with per-vertex
    alpha falling to 0 at the rim -- no solid quads.  Puffs grow,
    drift and thin as they rise."""
    meshes = []
    for gx, gz, phase in ((-1.7, -1.9, 0.0), (2.15, -3.7, 2.1)):
        meshes.append(_box((gx, 0.03, gz), (0.8, 0.06, 0.8),
                           (26, 32, 44), name="steam-grate"))
        for s in range(4):  # grate slats
            meshes.append(_box((gx - 0.27 + s * 0.18, 0.07, gz),
                               (0.07, 0.03, 0.7), (52, 62, 80),
                               name="steam-grate-slat"))
        # warm under-glow where steam catches street light
        meshes.append(_ellipse_pool(
            (gx, 0.015, gz + 0.25), 0.62, 0.8,
            np.array([255, 205, 150.0]), name="steam-glow-pool",
            alpha=0.30))
        for i in range(9):
            k = ((t * 0.42 + i / 9.0 + phase) % 1.0)
            y = 0.20 + k * 3.4
            drift = math.sin(t * 1.1 + i * 1.7 + phase) * 0.42 * k
            cx = gx + drift - k * 0.62
            r = 0.29 + k * 0.98
            fade = (1 - k) ** 1.05
            # warm-lit low, cool high
            col = np.array([230, 219, 204.0]) * (1 - k) \
                + np.array([158, 176, 204.0]) * k
            for layer, (rs, a) in enumerate(
                    ((1.50, 0.31), (0.82, 0.43))):
                meshes.append(_glow_disc(
                    (cx + 0.06 * math.sin(i * 2.3 + layer),
                     y + 0.05 * layer, gz + 0.03 * layer),
                    r * rs, r * rs * 0.84, col,
                    alpha=a * fade + 0.015, name="steam", seg=12))
    return meshes


def _ripples(t):
    meshes = []
    spots = [(-1.5, 0.9, (120, 200, 235)), (1.7, -0.6, (255, 190, 120)),
             (-0.4, -2.2, (140, 210, 240)), (2.4, 1.6, (255, 150, 150)),
             (-2.6, -1.4, (150, 200, 235))]
    seg = 18
    for si, (cx, cz, col) in enumerate(spots):
        # sky-reflecting puddle the ripples live in, tinted by
        # the nearest sign/lamp colour
        meshes.append(_ellipse_pool(
            (cx, 0.012, cz), 0.62, 0.40,
            np.asarray(col, float) * 0.55
            + np.array([52, 72, 98.0]),
            name="puddle", alpha=0.34))
        for ring in range(3):
            k = (t * 0.85 + si * 0.37 + ring / 3.0) % 1.0
            r = 0.06 + k * 0.42
            tone = np.asarray(col, float)
            verts, faces, colors, alphas = [], [], [], []
            # v7: ring radius + alpha ride fBm on the unit
            # circle (closed loop, no seam) with amplitude
            # growing as the ring expands -- v6 rings were
            # perfect ellipses at uniform alpha, the most
            # regular shape on the street after the pools.
            base_a = 0.68 * (1 - k) ** 1.3 + 0.04
            for j in range(seg + 1):
                a = 2 * math.pi * j / seg
                ca, sa = math.cos(a), math.sin(a)
                n_r = _fbm(ca * 1.6 + si * 2.9, sa * 1.6 - ring,
                           seed=77 + si)
                n_a = _fbm(ca * 2.4 - si, sa * 2.4 + ring * 1.3,
                           seed=91 + si)
                wob = 1 + (n_r - 0.5) * 0.55 * k
                arc_a = base_a * min(max(0.25 + 1.15 * n_a,
                                         0.15), 1.25)
                for rr, a_frac in ((r, 0.55), (r + 0.022, 1.0)):
                    verts.append([cx + ca * rr * wob, 0.018,
                                  cz + sa * rr * 0.62 * wob])
                    colors.append(tone)
                    alphas.append(min(arc_a * a_frac, 0.72))
            for j in range(seg):
                b = j * 2
                faces += [(b, b + 1, b + 3), (b, b + 3, b + 2)]
            meshes.append(Mesh(np.array(verts), np.array(faces),
                               np.clip(np.array(colors), 0, 255),
                               specular=0.3, shininess=40,
                               double_sided=True, name="puddle-ripple",
                               alpha=np.array(alphas)))
    return meshes


def _foreground(t, scroll):
    meshes = []
    # parallax pillars sweeping past the lens edges while walking
    for side in (-1, 1):
        for i in range(2):
            z = 3.4 - ((i * 6.0 + scroll * 1.35) % 12.0)
            meshes.append(_box_flat((side * 6.15, 4.4, z),
                                    (0.7, 8.8, 0.7), (46, 54, 68),
                                    name="fg-pillar"))
            meshes.append(_box((side * 5.78, 4.4, z + 0.2),
                               (0.05, 8.8, 0.05), (58, 74, 100),
                               name="fg-pillar-edge"))
            meshes.append(_box_flat((side * 6.15, 0.30, z),
                                    (0.92, 0.6, 0.92), (19, 24, 36),
                                    name="fg-pillar-base"))
            # torn poster on the front face of the pillar
            meshes.append(_plane((side * 6.15, 2.6, z + 0.36),
                                 0.46, 0.68, (118, 112, 100),
                                 name="fg-poster"))
            for bi, (by, bcol) in enumerate(
                    ((2.84, (150, 54, 62)), (2.60, (40, 80, 104)),
                     (2.38, (62, 62, 70)))):
                meshes.append(_plane((side * 6.15, by, z + 0.375),
                                     0.42,
                                     0.13 if bi == 0 else 0.07,
                                     bcol, name="fg-poster-bar"))
    # crates + barrel, right foreground dressing
    for (cx, cy, cz, s, tone) in (
            (2.75, 0.42, 0.7, 0.85, np.array([72, 58, 42.0])),
            (2.9, 1.22, 0.62, 0.66, np.array([82, 67, 49.0]))):
        meshes.append(_box((cx, cy, cz), (s, s, s), tone,
                           name="crate"))
        fz = cz + s / 2 + 0.012
        for pi in range(4):  # horizontal planks on the front face
            py = cy - s / 2 + s * (pi + 0.5) / 4
            meshes.append(_plane((cx, py, fz), s * 0.96, s * 0.20,
                                 tone * (0.92 + 0.10 * (pi % 2)),
                                 name="crate-plank"))
            meshes.append(_plane((cx, py - s * 0.125, fz + 0.004),
                                 s * 0.96, 0.018, tone * 0.45,
                                 name="crate-plank-gap"))
        for bx in (-0.42, 0.42):  # vertical battens
            meshes.append(_box((cx + bx * s, cy, fz + 0.01),
                               (0.09 * s + 0.03, s * 0.98, 0.03),
                               tone * 0.78, name="crate-batten"))
        meshes.append(_diag(cx, cy, fz + 0.02, s * 1.18, 38,
                            0.09, tone * 0.85, "crate-brace"))
        # top planks
        for pi in range(3):
            meshes.append(_box(
                (cx, cy + s / 2 + 0.012,
                 cz - s / 3 + pi * s / 3),
                (s * 0.96, 0.025, s * 0.28), tone * 1.08,
                name="crate-plank"))
    # contact shadows grounding the foreground dressing
    meshes.append(_ellipse_pool((2.82, 0.014, 0.68), 0.72, 0.55,
                                (5, 7, 12), name="prop-shadow",
                                alpha=0.55))
    meshes.append(_ellipse_pool((2.0, 0.014, 1.25), 0.48, 0.38,
                                (5, 7, 12), name="prop-shadow",
                                alpha=0.58))
    meshes += _reflection_streaks(
        2.0, 1.55, np.array((150, 190, 220.0)), alpha=0.30,
        length=1.6, width=0.24, seed=23, name="barrel-streak")
    # barrel: real cylinder, bulged profile, steel hoops, lid
    meshes.append(_cylinder((2.0, 0.5, 1.25), 0.335, 1.0,
                            (52, 70, 80), "barrel", seg=18,
                            r_top=0.31))
    for hy in (0.14, 0.5, 0.86):
        meshes.append(_cylinder((2.0, hy, 1.25), 0.355, 0.07,
                                (96, 108, 122), "barrel-hoop",
                                seg=18))
    meshes.append(_cylinder((2.0, 1.01, 1.25), 0.30, 0.04,
                            (70, 88, 100), "barrel-lid", seg=18))
    meshes.append(_box((2.0, 1.06, 1.25), (0.16, 0.05, 0.16),
                       (40, 50, 60), name="barrel-bung"))
    return meshes


_PROP_MERGE = {
    "track-sleeper", "track-girder", "track-pillar",
    "track-pillar-cap", "track-pillar-base", "train-vent",
    "train-window-frame", "train-window", "train-window-mullion",
    "train-passenger", "train-curtain", "train-door-frame",
    "train-door", "train-door-window", "train-door-seam",
    "train-wheel", "train-hub", "train-bogie", "train-roof-unit",
    "train-gangway", "train-pantograph", "train-window-glow",
    "train-streak", "train-streak-sheen", "car-trail",
    "lantern-bar", "steam-grate", "steam-grate-slat",
    "crate-plank", "crate-plank-gap", "crate-batten",
    "crate-brace", "barrel-hoop", "fg-pillar-edge",
    "fg-poster", "fg-poster-bar", "barrel-streak",
    "barrel-streak-sheen", "lantern-streak", "lantern-streak-sheen",
}


def prop_meshes(time=0.0, scroll=0.0, planar_reflection=False):
    """All animated props/background layers at `time`.  Detail
    parts are merged by name/material (scene v3) -- steam puffs,
    train cars, crates and pools stay individual where tests or
    animation address them separately.  planar_reflection=True
    (render v4) dims the authored streaks/pools to breakup, same
    contract as street_meshes(planar_reflection=True)."""
    meshes = (_train_meshes(time, scroll) + _flying_cars(time)
              + _lantern(time) + _steam(time) + _ripples(time)
              + _foreground(time, scroll))
    if planar_reflection:
        for m in meshes:
            if m.name.endswith(("-streak", "-sheen")):
                m.alpha = m.alpha * 0.32
            elif m.name.endswith("-pool"):
                m.alpha = m.alpha * 0.55
    return _merge_by_name(meshes, _PROP_MERGE)


# Render v5 reflection coverage: name -> colour gain in the
# mirrored render (same scheme as street3d: emissive full,
# diffuse scaled).  Foreground pillars/posters stay out -- at
# their camera distance the mirror image would be a huge dark
# mass in the bottom corners.  Steam, ripples, pools/streaks
# and track sleepers (occluded by the girder in reflection)
# stay out too.
_PROP_REFLECTION_GAIN = {
    "lantern-glass": 1.0, "lantern-flame": 1.0,
    "lantern-glow": 1.0, "train-headlight": 1.0,
    "train-taillight": 1.0, "train-glow": 1.0,
    "train-window": 0.9, "train-window-glow": 0.9,
    "train-stripe": 0.85, "train-door-window": 0.8,
    "car-light": 1.0, "car-glow": 1.0,
    "train-car": 0.55, "train-roof": 0.5,
    "train-roofline": 0.6, "train-skirt": 0.45,
    "train-door": 0.55, "train-door-frame": 0.5,
    "train-door-seam": 0.45, "train-window-frame": 0.5,
    "train-window-mullion": 0.5, "train-passenger": 0.5,
    "train-curtain": 0.6, "train-bogie": 0.4,
    "train-wheel": 0.4, "train-hub": 0.45,
    "train-gangway": 0.45, "train-vent": 0.45,
    "train-roof-unit": 0.45, "train-pantograph": 0.4,
    "track-girder": 0.45, "track-pillar": 0.45,
    "track-pillar-cap": 0.5, "track-pillar-base": 0.4,
    "track-beam": 0.45, "track-rail": 0.55,
    "lantern-post": 0.5, "lantern-bracket": 0.5,
    "lantern-cap": 0.5, "lantern-ring": 0.5,
    "lantern-base": 0.45, "lantern-bar": 0.5,
    "lantern-chain": 0.45,
    "crate": 0.6, "crate-plank": 0.6, "crate-plank-gap": 0.45,
    "crate-batten": 0.55, "crate-brace": 0.55,
    "barrel": 0.6, "barrel-hoop": 0.65, "barrel-lid": 0.6,
    "barrel-bung": 0.5,
    "flying-car": 0.55, "flying-car-cabin": 0.6,
    "steam-grate": 0.45, "steam-grate-slat": 0.5,
}


def prop_reflection_meshes(props):
    """Prop meshes worth mirroring in the planar reflection.

    v4 mirrored only lantern/train lights; v5 adds the train
    body/windows/stripe/doors, track girder and pillars,
    lantern hardware, crates, barrel, flying cars and steam
    grates at diffuse gain, so foreground props meet their
    reflection and the train reads in the wet street."""
    keep = []
    for m in props:
        gain = _PROP_REFLECTION_GAIN.get(m.name)
        if gain is None:
            continue
        if gain >= 0.999:
            keep.append(m)
        else:
            keep.append(Mesh(
                m.verts, m.faces, m.colors * gain,
                specular=m.specular, shininess=m.shininess,
                double_sided=m.double_sided, name=m.name,
                alpha=m.alpha))
    return keep
