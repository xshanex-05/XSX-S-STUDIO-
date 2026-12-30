"""Reusable 3D scene kit (Stage F2, scene v3): noir street as
real meshes so characters occlude correctly through the depth
buffer.

Scene v3 depth pass: flat-shaded building masses (per-face
normals/value steps, stepped cornices, parapets, pilasters,
floor bands, plinths), recessed window units on front AND inner
side facades (frames, reveals, sills, lintels, mullions,
curtains/blinds, varied lit/dark/TV glass), a back wall split
into five slabs at varied depths with shopfronts, awnings, a
fire escape, pipes and a water tower, raised sidewalks with
curbs/seams, crosswalk, manhole, puddles with tinted streaks,
hero ground glow, lamp light-cones, sign wall-wash/halos, and a
fixed depth-fog post pass (v2 fog only touched the background).
Detail parts are merged by name/material before return, so the
richer scene renders in fewer meshes than v2.  Render v4:
reflections can be true planar (grade.apply_wet_reflection over
reflection_source_meshes() + character; pass
planar_reflection=True here so the authored streaks/pools dim to
breakup instead of doubling the real reflection) and shadows a
real shadow map (shadows.build_shadow_map/apply_shadow_map).
Both are opt-in; defaults keep the v3 authored look byte-stable.

F2 upgrades over the bar-sign street:
  * READABLE neon letters as geometry: a 5x7 pixel font extruded
    as emissive boxes (merged into one mesh per sign), vertical
    blade signs (HOTEL / BAR) and a horizontal back-wall sign.
    No textures -- letterforms are boxes.
  * Rain as geometry: slanted streak quads in a volume around the
    camera, falling/wrapping with `time`, brighter near lamps.
  * Light pools: emissive ground ellipses under lamps/signs plus
    broken wet-reflection streaks, intensity flickers with `time`
    (neon buzz dropout, lamp breathing) -- dynamic light colour
    baked into vertex colours per frame.
  * Fog: depth-based post blend (apply_fog) using the renderer's
    depth buffer, plus pre-fogged building palette by distance.
    Honest scope: fog is a depth post pass, not volumetrics;
    vertex-colour lighting is fixed-rig, pools/flicker are the
    dynamic part.

Parameterised by seed, signs (text, colour, x), time.  Episode
configs pick values; engine stays story-agnostic.

Engine v7 (part B): the authored breakup layer was the most
regular thing left in the reflection -- pool rims wobbled as
sin(5a) (one harmonic, 100% of rim power), pool alpha was
purely radial, streak segments were axis-aligned rectangles
with flat alpha, and the wet sheen was a single gradient quad.
Pools now take hash value-noise fBm rim radius + alpha/colour
breakup (sampled on the rim circle / in pool-local space with
a continuous centre phase, so moving pools morph without
popping), streak segments are tapered 3-column strips with a
bright spine and faded edges, and the wet sheen is a
subdivided noise-gated grid with faded borders.  Alpha still
reaches exactly 0 at every pool rim; names/merge behaviour
are unchanged.

Engine v8 (part B): authored reflection cost.  v7 breakup
raised authored faces 5240 -> 11028 and scene build was the
frame's second-largest cost, almost all of it recomputing
identical fBm pool/streak geometry every frame (only flicker
colour/alpha actually change).  Pool, streak and wet-sheen
geometry now come from bounded template caches keyed by the
geometry-defining parameters, with colour/alpha applied as
per-vertex scales on each call -- a warm frame reuses the
templates, moving pools (lantern/train) simply miss and are
evicted FIFO.  Pool tessellation tiers drop one ring
(3x18/4x20/4x24/5x28 -> 2x16/3x18/3x24/4x24; rim segment
counts and rim wobble are unchanged, only interior alpha
interpolation coarsens) and the sheen grid goes 14x18 ->
12x17.  Returned meshes share template verts/faces (callers
must not mutate them in place; planar dimming reassigns
alpha, which is always a fresh array).

Engine v9 (part B): pool-rim regularity + sheen-underlay
cost.  The v8 rim metric mixed rings, hiding that one
harmonic owned 52% of hero-pool rim power (mean 50% over
sample pools, worst 71%): the rim fBm was sampled too
slowly around the circle (1.35/3.1), so it read as a
low-order wobble.  Rim/bite sampling frequencies rise to
2.3/4.7 with amplitudes rebalanced to keep rim CV, so no
harmonic dominates.  Streak sheen underlays (diffuse,
low-alpha, planar-dimmed) drop to a 2x20 tier; authored
faces fall again with the breakup layer intact.
"""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image

from character.body3d import _box
from rendering.mesh_renderer import Mesh, rotation_matrix

# 5x7 pixel font, rows top->bottom, '#' = lit cell.
_FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["###..", "#..#.", "#...#", "#...#", "#...#", "#..#.", "###.."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "X": ["#...#", ".#.#.", "..#..", "..#..", "..#..", ".#.#.", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    " ": ["....."] * 7,
}


def _plane(center, w, h, color, name="plane", yaw=0.0, alpha=1.0):
    c = np.asarray(center, float)
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    u = np.array([cy, 0, -sy]) * w / 2
    v = np.array([0, h / 2, 0.0])
    verts = np.array([c - u - v, c + u - v, c + u + v, c - u + v])
    faces = np.array([(0, 1, 2), (0, 2, 3)])
    return Mesh(verts, faces, _cols4(color), specular=0.05,
                shininess=10, double_sided=True, name=name,
                alpha=alpha)


def _cols4(color):
    """(4,3) constant vertex colours without np.tile/clip
    dispatch (called thousands of times per scene build)."""
    cols = np.empty((4, 3))
    cols[:] = np.asarray(color, float).clip(0, 255)
    return cols


def _hash01(ix, iz, seed=0):
    """Deterministic integer hash -> [0, 1).  Scalar twin of
    the grade.py ripple hash idea; geometry vertex counts are
    small, so plain Python ints are fine and exact."""
    h = (ix * 374761393 + iz * 668265263
         + seed * 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / 16777216.0


def _value_noise(x, z, seed=0):
    """Quintic-interpolated value noise in [0, 1], C1 smooth
    across lattice cells (no creases at cell borders)."""
    ix, iz = math.floor(x), math.floor(z)
    fx, fz = x - ix, z - iz
    ux = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    uz = fz * fz * fz * (fz * (fz * 6 - 15) + 10)
    a = _hash01(ix, iz, seed)
    b = _hash01(ix + 1, iz, seed)
    c = _hash01(ix, iz + 1, seed)
    d = _hash01(ix + 1, iz + 1, seed)
    return (a + (b - a) * ux + (c - a) * uz
            + (a - b - c + d) * ux * uz)


def _fbm(x, z, seed=0):
    """3-octave fBm in ~[0, 1]: irrational frequency ratios and
    rotated upper octaves, so no period or axis alignment
    survives (the v6 ripple-field recipe, scalar form)."""
    v = 0.55 * _value_noise(x, z, seed)
    v += 0.30 * _value_noise(0.83 * x - 1.94 * z + 13.7,
                             1.94 * x + 0.83 * z - 7.3, seed + 101)
    v += 0.15 * _value_noise(3.71 * x + 2.63 * z - 4.1,
                             -2.63 * x + 3.71 * z + 9.6, seed + 202)
    return min(max(v, 0.0), 1.0)


def _hash01_arr(ix, iz, seed=0):
    """NumPy twin of _hash01 (uint32 wrap = the scalar mask)."""
    h = (ix.astype(np.uint32) * np.uint32(374761393)
         + iz.astype(np.uint32) * np.uint32(668265263)
         + np.uint32((seed * 1442695041) & 0xFFFFFFFF))
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    return ((h ^ (h >> np.uint32(16)))
            & np.uint32(0xFFFFFF)).astype(float) / 16777216.0


def _value_noise_arr(x, z, seed=0):
    ix, iz = np.floor(x).astype(np.int64), \
        np.floor(z).astype(np.int64)
    fx, fz = x - ix, z - iz
    ux = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    uz = fz * fz * fz * (fz * (fz * 6 - 15) + 10)
    a = _hash01_arr(ix, iz, seed)
    b = _hash01_arr(ix + 1, iz, seed)
    c = _hash01_arr(ix, iz + 1, seed)
    d = _hash01_arr(ix + 1, iz + 1, seed)
    return (a + (b - a) * ux + (c - a) * uz
            + (a - b - c + d) * ux * uz)


def _fbm_arr(x, z, seed=0):
    """Vectorised _fbm for pool/sheen vertex grids: scalar
    fBm per vertex cost ~0.4 s of scene build per frame."""
    v = 0.55 * _value_noise_arr(x, z, seed)
    v += 0.30 * _value_noise_arr(0.83 * x - 1.94 * z + 13.7,
                                 1.94 * x + 0.83 * z - 7.3,
                                 seed + 101)
    v += 0.15 * _value_noise_arr(3.71 * x + 2.63 * z - 4.1,
                                 -2.63 * x + 3.71 * z + 9.6,
                                 seed + 202)
    return np.clip(v, 0.0, 1.0)


def _ground_quad(x0, x1, z0, z1, y, color, name, spec=0.35,
                 alpha=1.0):
    verts = np.array([[x0, y, z1], [x1, y, z1], [x1, y, z0],
                      [x0, y, z0]], float)
    return Mesh(verts, np.array([(0, 1, 2), (0, 2, 3)]),
                _cols4(color), specular=spec, shininess=40,
                double_sided=True, name=name, alpha=alpha)


def _glow_disc(center, rx, ry, color, alpha=0.35, name="glow",
               rings=2, seg=16, rim_alpha=0.0):
    """Vertical soft disc (billboard in the XY plane): colour stays
    bright, per-vertex alpha falls centre -> rim, so it reads as
    glow / steam, never a solid quad or a dark coin."""
    c = np.asarray(center, float)
    verts, colors, alphas = [c], [np.asarray(color, float)], [alpha]
    for ri in range(1, rings + 1):
        t = ri / rings
        a = rim_alpha + (alpha - rim_alpha) * (1 - t) ** 1.15
        for j in range(seg):
            th = 2 * math.pi * j / seg
            wob = 1 + 0.10 * math.sin(th * 3 + ri * 1.7)
            verts.append(c + np.array([math.cos(th) * rx * t * wob,
                                       math.sin(th) * ry * t * wob,
                                       0.0]))
            colors.append(np.asarray(color, float))
            alphas.append(a)
    faces = [(0, 1 + (j + 1) % seg, 1 + j) for j in range(seg)]
    for ri in range(rings - 1):
        b0, b1 = 1 + ri * seg, 1 + (ri + 1) * seg
        for j in range(seg):
            j2 = (j + 1) % seg
            faces += [(b0 + j, b1 + j2, b1 + j),
                      (b0 + j, b0 + j2, b1 + j2)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.0, shininess=4, double_sided=True,
                name=name, alpha=np.array(alphas))


# v8 authored-geometry template cache: pool/streak/sheen
# verts+faces+per-vertex scales, keyed by geometry parameters
# only (colour/alpha are applied per call).  Bounded FIFO so
# continuously moving pools (lantern swing, train) cannot grow
# it without limit; they miss, rebuild, and evict oldest first.
_AUTHORED_CACHE = {}
_AUTHORED_CACHE_MAX = 640


def _clear_authored_cache():
    _AUTHORED_CACHE.clear()


def _authored_cache_put(key, value):
    if len(_AUTHORED_CACHE) >= _AUTHORED_CACHE_MAX:
        _AUTHORED_CACHE.pop(next(iter(_AUTHORED_CACHE)))
    _AUTHORED_CACHE[key] = value
    return value


def _strip_template(sections, y, name, axis="z"):
    """One broken-reflection segment as a tapered 3-column
    strip template (v7 shape; v8 caches it).

    `sections` is a list of (cx, cz, half_w, alpha_coef,
    alpha_const, colour_scale) along the segment: the section
    peak alpha is clip(alpha*coef + const, 0, 0.92) for the
    caller's streak alpha (the +const term is the v7 floor
    that keeps far segments from vanishing).  Each section
    emits edge/spine/edge vertices: spine alpha is the peak,
    edges fall to 16% of it.  axis="x" runs the strip across
    x (ripple ticks) with the cross-falloff in z instead.
    Returns (verts, faces, colour_scale, coef, const, frac,
    name) with per-vertex arrays."""
    verts, scales, coefs, consts, fracs = [], [], [], [], []
    for cx, cz, hw, coef, const, scale in sections:
        for off, a_frac in ((-hw, 0.16), (0.0, 1.0), (hw, 0.16)):
            if axis == "z":
                verts.append((cx + off, y, cz))
            else:
                verts.append((cx, y, cz + off))
            scales.append(scale)
            coefs.append(coef)
            consts.append(const)
            fracs.append(a_frac)
    faces = []
    for s in range(len(sections) - 1):
        b0, b1 = s * 3, (s + 1) * 3
        for c in range(2):
            if axis == "z":   # winding: normal +y
                faces += [(b0 + c, b1 + c, b1 + c + 1),
                          (b0 + c, b1 + c + 1, b0 + c + 1)]
            else:
                faces += [(b0 + c, b1 + c + 1, b1 + c),
                          (b0 + c, b0 + c + 1, b1 + c + 1)]
    return (np.array(verts), np.array(faces), np.array(scales),
            np.array(coefs), np.array(consts), np.array(fracs),
            name)


def _strip_from_template(tpl, color, alpha):
    # ~465 strips/frame at 6-9 verts each: NumPy dispatch is
    # the cost, so keep this to the fewest in-place ops.
    verts, faces, scales, coefs, consts, fracs, name = tpl
    colors = scales[:, None] * np.asarray(color, float)
    np.clip(colors, 0, 255, out=colors)
    peak = alpha * coefs + consts
    np.clip(peak, 0.0, 0.92, out=peak)
    peak *= fracs
    return Mesh(verts, faces, colors,
                specular=0.45, shininess=48, double_sided=True,
                name=name, alpha=peak)


def _reflection_streaks(x, z0, color, alpha=0.42, length=4.6,
                        width=0.30, seed=0, name="wet-streak"):
    """Broken wet-reflection streaks elongated TOWARD the camera
    (+z) from a light at (x, z0): bright broken segments that
    narrow and fade as they approach, over the dark street.
    Alpha-blended bright colour -- never a dark solid quad.

    v7: segment length/gap/width/jitter come from a hash of
    (k, seed), not the v6 modulo-3 cycle, the centre wanders
    on fBm along z, side echoes are asymmetric (either side
    can drop out), ripple ticks land irregularly and diagonal,
    and every segment is a tapered strip.  Peak alphas
    are scaled up ~1.9x so the strip's integrated alpha
    matches the v6 flat quad it replaces.

    v8: strip templates are cached by (x, z0, length, width,
    seed, name); colour/alpha (the flicker terms) are applied
    per call as scales, so a static sign's streaks rebuild in
    microseconds instead of re-hashing every segment."""
    col = np.asarray(color, float)
    # soft wide underlay first: the diffuse wet sheen the broken
    # core segments sit in (without it streaks read as dashes)
    underlay = _ellipse_pool(
        (x, 0.012, z0 + length * 0.42), width * 1.9, length * 0.52,
        col, name=name + "-sheen", alpha=alpha * 0.40)
    key = ("streaks", x, z0, length, width, seed, name)
    templates = _AUTHORED_CACHE.get(key)
    if templates is not None:
        return [underlay] + [_strip_from_template(tpl, col, alpha)
                             for tpl in templates]
    templates = []
    z, k = z0, 0
    while z < z0 + length:
        h = [_hash01(k, seed, salt) for salt in range(6)]
        seg_len = 0.17 + 0.26 * h[0]
        gap = 0.04 + 0.17 * h[1]
        z1 = min(z + seg_len, z0 + length)
        t = (z - z0) / length
        w = width * (1.0 - 0.45 * t) * (0.58 + 0.72 * h[2])
        # per-segment colour jitter: water breaks the reflection
        jitter = 0.72 + 0.44 * h[3]
        # peak alpha = alpha*coef + const (v8 template form of
        # the v7 peak = 1.9 * (alpha * (1-t)**1.25 + 0.03))
        coef = 1.9 * (1 - t) ** 1.25
        const = 1.9 * 0.03

        def centre_at(zz):
            return x + (_fbm(zz * 0.85, seed * 2.3 + 4.0,
                             seed=seed) - 0.5) * 0.24

        sections = []
        asym = 0.78 + 0.5 * _hash01(k, seed, 13)
        for f, w_frac, p_frac in ((0.0, 0.60, 0.52),
                                  (0.52, 1.0, 1.0),
                                  (1.0, 0.72, 0.66)):
            zz = z + (z1 - z) * f
            sections.append((centre_at(zz), zz,
                             w * 0.5 * w_frac * asym,
                             coef * p_frac, const * p_frac,
                             jitter))
        cx0 = sections[0][0]

        def centre_interp(f):
            # side/tick centres ride the core's wander without
            # extra fBm samples (build cost)
            if f <= 0.52:
                a, b, u = sections[0][0], sections[1][0], f / 0.52
            else:
                a, b, u = sections[1][0], sections[2][0], \
                    (f - 0.52) / 0.48
            return a + (b - a) * u
        templates.append(_strip_template(
            sections, 0.020 + k * 0.0008, name))
        # split side reflections: asymmetric offset echoes;
        # a weak hash drops that side entirely (breakup, not
        # a symmetric pair of dashes flanking every segment)
        for sgn in (-1, 1):
            hs = _hash01(k, seed + (0 if sgn < 0 else 500), 9)
            if hs < 0.24:
                continue
            sx = cx0 + sgn * width * (0.50 + 0.38 * hs)
            s_coef = 1.7 * (0.14 + 0.42 * hs) * (1 - t) ** 1.25
            s_const = 1.7 * 0.015
            s_sections = []
            for f, w_frac, p_frac in ((0.22, 0.7, 0.65),
                                      (0.78, 0.85, 0.8)):
                zz = z + (z1 - z) * f
                s_sections.append((
                    sx + (centre_interp(f) - cx0), zz,
                    w * 0.22 * w_frac, s_coef * p_frac,
                    s_const * p_frac, jitter * 0.9))
            templates.append(_strip_template(
                s_sections, 0.019 + k * 0.0008, name))
        # ripple tick crossing the streak: irregular cadence,
        # slight diagonal, tapered ends (v6: every 2nd segment,
        # axis-aligned rectangle)
        if h[4] < 0.55:
            tw = w * (1.25 + 0.8 * h[5])
            diag = (h[5] - 0.5) * 0.14
            zc = z + seg_len * (0.3 + 0.4 * h[4])
            cx = centre_interp(0.3 + 0.4 * h[4])
            t_coef = 1.6 * 0.45 * (1 - t)
            t_const = 1.6 * 0.02
            templates.append(_strip_template(
                [(cx - tw / 2, zc + diag, 0.030,
                  t_coef * 0.35, t_const * 0.35, jitter),
                 (cx, zc, 0.038, t_coef, t_const, jitter),
                 (cx + tw / 2, zc - diag, 0.030,
                  t_coef * 0.35, t_const * 0.35, jitter)],
                0.021 + k * 0.0008, name, axis="x"))
        z += seg_len + gap
        k += 1
    _authored_cache_put(key, templates)
    return [underlay] + [_strip_from_template(tpl, col, alpha)
                         for tpl in templates]


def _ellipse_pool(center, rx, rz, color, name="light-pool",
                  rings=None, seg=None, alpha=0.55,
                  irregular=1.0):
    """Ground light pool: bright colour, per-vertex ALPHA fading
    centre -> 0 at the rim.  The old version faded colour toward
    dark blue-grey, which shaded near-black and read as rocks on
    the street; alpha fade can only brighten the wet asphalt.

    v7: rim radius is fBm sampled on the rim circle (closed
    loop, so no seam; v6 sin(5a) put 100% of rim power in one
    harmonic), alpha and colour carry pool-local fBm breakup
    so the interior has holes/lobes instead of a radial
    gradient, and tessellation is tiered by pool area.
    The noise phase drifts continuously
    with the centre, so a moving pool (lantern/train) morphs
    instead of popping between seeds.  Alpha still reaches
    exactly 0 at the rim and never exceeds the authored
    `alpha`.  `irregular` ~0 keeps manufactured discs (the
    manhole) round.

    v8: tiers drop one ring (2x16 small, 3x18/3x24 mid,
    4x24 largest; v7 was 3x18/4x20/4x24/5x28) -- rim
    segment count and rim wobble are unchanged, only the
    interior alpha interpolation coarsens -- and the
    geometry is template-cached by (centre, radii, name,
    irregular, tier) with colour/alpha as per-vertex scales,
    so flickering pools rebuild without re-sampling fBm.

    v9: rim/bite noise is sampled faster around the circle
    (2.3/4.7, was 1.35/3.1) with amplitudes rebalanced, so
    rim power spreads across harmonics instead of one
    low-order wobble owning ~half of it; streak sheen
    underlays take a 2x20 tier (diffuse low-alpha wash,
    interior interpolation is not where their cost should
    go)."""
    cx, cy, cz = center
    if rings is None or seg is None:
        area = rx * rz
        if name.endswith("-sheen") and max(rx, rz) >= 0.55:
            tier = (2, 20)      # v9 sheen underlay tier
        elif max(rx, rz) < 0.55:
            tier = (2, 16)
        elif area < 0.8:
            tier = (3, 18)
        elif area < 2.0:
            tier = (3, 24)
        else:
            tier = (4, 24)
        rings = tier[0] if rings is None else rings
        seg = tier[1] if seg is None else seg
    col = np.array([min(max(float(c), 0.0), 255.0)
                    for c in color])
    key = ("pool", cx, cy, cz, rx, rz, name, irregular,
           rings, seg)
    tpl = _AUTHORED_CACHE.get(key)
    if tpl is not None:
        verts, faces, scales, alpha_norm = tpl
        return Mesh(verts, faces,
                    np.clip(col[None, :] * scales[:, None],
                            0, 255),
                    specular=0.45, shininess=48,
                    double_sided=True, name=name,
                    alpha=alpha * alpha_norm)
    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(name)) % 997
    px, pz = cx * 0.37 + rx * 1.13, cz * 0.41 - rz * 0.71
    centre_norm = 0.88 + 0.12 * _fbm(px, pz, seed)
    ang = 2 * math.pi * np.arange(seg) / seg
    ca = np.tile(np.cos(ang), rings)
    sa = np.tile(np.sin(ang), rings)
    ri = np.repeat(np.arange(1, rings + 1), seg)
    t = ri / rings
    lx, lz = ca * t, sa * t
    # one vectorised fBm call for all four fields (rim, rim
    # bite, alpha breakup, colour), separated by non-integer
    # noise-space offsets: four small calls per pool cost
    # ~0.15 s of scene build in NumPy dispatch alone
    # v9 rim/bite frequencies 2.3/4.7 (v8 1.35/3.1): sampled
    # that slowly, the rim fBm is a low-order harmonic wobble
    # (52% of hero rim power in one harmonic); faster
    # sampling spreads the power while the amplitudes below
    # keep the rim radius CV at the v8 level
    noise = _fbm_arr(
        np.concatenate([ca * 2.3 + px,
                        ca * 4.7 + px * 1.7 + 37.3,
                        lx * 2.3 + px * 2.0 - 51.7,
                        lx * 3.7 - px + 23.9]),
        np.concatenate([sa * 2.3 + pz,
                        sa * 4.7 + pz * 1.7 - 19.1,
                        lz * 2.3 + pz * 2.0 + 43.3,
                        lz * 3.7 + pz - 29.7]), seed)
    rim_n, bite, a_n, c_n = np.split(noise, 4)
    wob = (1 + irregular * (rim_n - 0.5) * 0.72 * t ** 1.6) \
        * (1 + irregular * (bite - 0.5) * 0.46 * t ** 3)
    breakup = np.clip(0.05 + 1.70 * a_n, 0.12, 1.45)
    breakup = 1.0 + (breakup - 1.0) * (0.35 + 0.65 * t)
    # alpha_norm: alpha_v / alpha (centre norm <= 1, ring
    # norms <= 0.98, rim exactly 0 at t=1)
    alpha_norm = np.concatenate(
        [[centre_norm],
         np.minimum((1 - t) ** 1.2 * breakup, 0.98)])
    verts = np.vstack([np.array([[cx, cy, cz]]),
                       np.column_stack([
                           cx + ca * rx * t * wob,
                           cy + 0.0012 * ri,
                           cz + sa * rz * t * wob])])
    scales = np.concatenate([[1.0], 0.72 + 0.55 * c_n])
    faces = []
    for j in range(seg):   # winding: normal +y (lit from above)
        faces.append((0, 1 + j, 1 + (j + 1) % seg))
    for ri in range(rings - 1):
        b0 = 1 + ri * seg
        b1 = b0 + seg
        for j in range(seg):
            j2 = (j + 1) % seg
            faces += [(b0 + j, b1 + j, b1 + j2),
                      (b0 + j, b1 + j2, b0 + j2)]
    faces = np.array(faces)
    _authored_cache_put(key, (verts, faces, scales, alpha_norm))
    return Mesh(verts, faces,
                np.clip(col[None, :] * scales[:, None], 0, 255),
                specular=0.45, shininess=48, double_sided=True,
                name=name, alpha=alpha * alpha_norm)


def _wet_sheen_mesh():
    """Street-wide wet sheen (v7): a subdivided grid gated by
    world-anchored fBm, brighter toward the back of the street
    where sky/sign light rakes across the asphalt.  v6 was one
    gradient quad (4 verts, straight borders at |x|=6.5 and a
    perfectly linear alpha ramp); now alpha breaks into wet
    patches with dry gaps and fades to 0 at every border, so
    no straight edge survives.  Peak alpha stays under the
    v6 back-edge 0.17 (cap 0.19 before the planar dimming).

    v8: grid 14x18 -> 12x17 (442 -> 352 faces; the fBm patch
    scale is ~2 world units, far coarser than either grid)
    and the fully static mesh is template-cached."""
    tpl = _AUTHORED_CACHE.get("wet-sheen")
    if tpl is not None:
        verts, faces, colors, alphas = tpl
        return Mesh(verts, faces, colors.copy(), specular=0.5,
                    shininess=48, double_sided=True,
                    name="wet-sheen", alpha=alphas.copy())
    xs = np.linspace(-6.5, 6.5, 12)
    zs = np.linspace(4.6, -8.4, 17)
    gx, gz = np.meshgrid(xs, zs)
    x, z = gx.ravel(), gz.ravel()

    def _fade(width, v):
        k = np.clip(v / width, 0.0, 1.0)
        return k * k * (3 - 2 * k)

    # v6 ramp: 0.015 at the camera edge -> 0.17 at the back
    base = 0.015 + 0.155 * (4.6 - z) / 13.0
    noise = _fbm_arr(
        np.concatenate([x * 0.55 + 3.0, x * 0.9 - 2.0 + 31.7]),
        np.concatenate([z * 0.55, z * 0.9 - 17.3]), seed=99)
    patch_n, c_n = np.split(noise, 2)
    patch = 0.28 + 1.08 * patch_n
    alphas = np.minimum(base * patch, 0.19) \
        * _fade(1.7, 6.5 - np.abs(x)) \
        * np.minimum(_fade(1.2, 4.6 - z), _fade(1.6, z + 8.4))
    verts = np.column_stack([x, np.full(len(x), 0.004), z])
    colors = np.clip(np.array([72, 98, 134.0])[None, :]
                     * (0.82 + 0.34 * c_n)[:, None], 0, 255)
    faces = []
    nx = len(xs)
    for r in range(len(zs) - 1):
        for c in range(nx - 1):
            b = r * nx + c
            # rows run +z -> -z; winding for +y normal
            faces += [(b, b + nx, b + nx + 1),
                      (b, b + nx + 1, b + 1)]
    faces = np.array(faces)
    _authored_cache_put("wet-sheen",
                        (verts, faces, colors, alphas))
    return Mesh(verts, faces, colors.copy(), specular=0.5,
                shininess=48, double_sided=True, name="wet-sheen",
                alpha=alphas.copy())


def _merge_meshes(meshes, name=None):
    """Merge same-material meshes into one (vertex colours/alphas
    carry per-part variation).  Rendering is unchanged -- opaque
    depth test and translucent far-to-near tri sort are both
    order-independent at triangle level -- but per-mesh Python
    overhead (normals/shading/projection) drops sharply.  Scene
    v3 emits hundreds of window/frame/mullion parts; merging by
    name is what keeps the richer detail affordable."""
    meshes = [m for m in meshes if len(m.faces)]
    if len(meshes) == 1:
        return meshes[0]
    verts, colors, alphas, faces = [], [], [], []
    base = 0
    for m in meshes:
        verts.append(m.verts)
        colors.append(m.colors)
        alphas.append(m.alpha)
        faces.append(m.faces + base)
        base += len(m.verts)
    first = meshes[0]
    return Mesh(np.concatenate(verts), np.concatenate(faces),
                np.concatenate(colors), specular=first.specular,
                shininess=first.shininess,
                double_sided=first.double_sided,
                name=name or first.name,
                alpha=np.concatenate(alphas))


def _merge_by_name(meshes, names):
    """Merge every mesh whose name is in `names` with its
    same-name/same-material siblings, preserving first-occurrence
    order; all other meshes pass through untouched."""
    groups, order, out = {}, [], []
    for m in meshes:
        if m.name in names:
            key = (m.name, m.specular, m.shininess, m.double_sided)
            if key not in groups:
                groups[key] = []
                order.append((key, len(out)))
                out.append(None)
            groups[key].append(m)
        else:
            out.append(m)
    for key, idx in order:
        out[idx] = _merge_meshes(groups[key], name=key[0])
    return out


# Per-face value multipliers for _box_flat: front / back / right /
# left / top / bottom.  Baked into vertex colour AND the renderer
# shades by the true face normal, so corners read as architecture
# instead of the smooth-normal rounded slab _box produces.
_BOX_SHADES = (1.0, 0.42, 0.70, 0.56, 1.16, 0.34)


def _box_flat(center, size, color, name="box-flat", shades=None,
              specular=0.10, shininess=18):
    """Axis-aligned box with per-face vertices (flat normals) and
    per-face value steps: side walls, cornices and parapets get
    real depth separation from the front facade."""
    cx, cy, cz = center
    hx, hy, hz = (s / 2 for s in size)
    col = np.asarray(color, float)
    shades = shades or _BOX_SHADES
    # corner offsets per face, CCW seen from outside
    faces_def = [
        [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)],
        [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz),
         (hx, hy, -hz)],
        [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)],
        [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz),
         (-hx, hy, -hz)],
        [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)],
        [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz),
         (-hx, -hy, hz)],
    ]
    verts, colors, faces = [], [], []
    cr, cg, cb = float(col[0]), float(col[1]), float(col[2])
    for fi, corners in enumerate(faces_def):
        base = len(verts)
        s = shades[fi]
        face_col = (cr * s, cg * s, cb * s)
        for dx, dy, dz in corners:
            verts.append((cx + dx, cy + dy, cz + dz))
            colors.append(face_col)
        faces += [(base, base + 1, base + 2),
                  (base, base + 2, base + 3)]
    return Mesh(np.array(verts), np.array(faces),
                np.array(colors).clip(0, 255),
                specular=specular, shininess=shininess, name=name)


def _quad3d(verts, color, name, alpha=1.0, specular=0.05):
    """One double-sided quad from 4 explicit corners (awnings,
    curtains, sloped/valance planes the axis helpers cannot do)."""
    return Mesh(np.array(verts, float),
                np.array([(0, 1, 2), (0, 2, 3)]),
                _cols4(color), specular=specular,
                shininess=12, double_sided=True, name=name,
                alpha=alpha)


def _face_quad(centre, u, n, dx, dy, dz, w, h, color, name,
               alpha=1.0):
    """Quad on a facade: centre + u*dx + up*dy + n*dz, spanning
    w along u and h vertically.  u/n are unit axis vectors, so
    the same window unit works on front (+z) and side (±x)
    facades."""
    # tuple math: this runs ~15k times per scene build
    cx = centre[0] + u[0] * dx + n[0] * dz
    cy = centre[1] + dy
    cz = centre[2] + u[2] * dx + n[2] * dz
    ux, uz = u[0] * w / 2, u[2] * w / 2
    hy = h / 2
    return _quad3d([(cx - ux, cy - hy, cz - uz),
                    (cx + ux, cy - hy, cz + uz),
                    (cx + ux, cy + hy, cz + uz),
                    (cx - ux, cy + hy, cz - uz)],
                   color, name, alpha=alpha)


class _PartBag:
    """Raw part accumulator: window units emit ~11 parts each,
    ~3000 Mesh objects per build before merging.  The bag
    collects verts/faces/colours/alphas per (name, material)
    directly and builds one Mesh per group, skipping the
    intermediate objects entirely (build 0.29s -> ~0.08s)."""

    def __init__(self):
        self.groups = {}

    def _group(self, name, specular, shininess, double_sided):
        key = (name, specular, shininess, double_sided)
        if key not in self.groups:
            self.groups[key] = ([], [], [], [])
        return self.groups[key]

    def quad(self, verts, color, name, alpha=1.0, specular=0.05,
             shininess=12):
        vs, fs, cs, als = self._group(name, specular, shininess,
                                      True)
        base = len(vs)
        vs.extend(verts)
        fs += [(base, base + 1, base + 2),
               (base, base + 2, base + 3)]
        r, g, b = color
        col = (min(max(float(r), 0.0), 255.0),
               min(max(float(g), 0.0), 255.0),
               min(max(float(b), 0.0), 255.0))
        cs += [col] * 4
        als += [alpha] * 4

    def face_quad(self, centre, u, n, dx, dy, dz, w, h, color,
                  name, alpha=1.0):
        cx = centre[0] + u[0] * dx + n[0] * dz
        cy = centre[1] + dy
        cz = centre[2] + u[2] * dx + n[2] * dz
        ux, uz, hy = u[0] * w / 2, u[2] * w / 2, h / 2
        self.quad([(cx - ux, cy - hy, cz - uz),
                   (cx + ux, cy - hy, cz + uz),
                   (cx + ux, cy + hy, cz + uz),
                   (cx - ux, cy + hy, cz - uz)],
                  color, name, alpha=alpha)

    def box_flat(self, center, size, color, name):
        vs, fs, cs, als = self._group(name, 0.10, 18, False)
        cx, cy, cz = center
        hx, hy, hz = (s / 2 for s in size)
        col = np.asarray(color, float)
        cr, cg, cb = float(col[0]), float(col[1]), float(col[2])
        faces_def = [
            [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz),
             (-hx, hy, hz)],
            [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz),
             (hx, hy, -hz)],
            [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz),
             (hx, hy, hz)],
            [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz),
             (-hx, hy, -hz)],
            [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz),
             (-hx, hy, -hz)],
            [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz),
             (-hx, -hy, hz)],
        ]
        for fi, corners in enumerate(faces_def):
            base = len(vs)
            s = _BOX_SHADES[fi]
            face_col = (min(cr * s, 255.0), min(cg * s, 255.0),
                        min(cb * s, 255.0))
            for dx, dy, dz in corners:
                vs.append((cx + dx, cy + dy, cz + dz))
                cs.append(face_col)
                als.append(1.0)
            fs += [(base, base + 1, base + 2),
                   (base, base + 2, base + 3)]

    def build(self):
        out = []
        for (name, spec, shine, double), (vs, fs, cs, als) \
                in self.groups.items():
            out.append(Mesh(np.array(vs), np.array(fs),
                            np.array(cs), specular=spec,
                            shininess=shine, double_sided=double,
                            name=name, alpha=np.array(als)))
        return out


def _window_unit(bag, centre, u, n, w, h, glass, frame, rng,
                 lit=True, curtain=None):
    """Recessed window: proud frame, glass set back behind it,
    inner reveal shadow (top + one side), sill and lintel
    ledges, mullion cross, optional curtains or half-blind, a
    brighter core on lit glass / diagonal sky streak on dark
    glass.  Parts go into the caller's _PartBag."""
    frame = np.asarray(frame, float)
    glass = np.asarray(glass, float)
    # frame as four proud strips (a solid frame quad would cover
    # the glass set back behind it -- loop 1 bug, all windows
    # rendered black)
    fw = 0.055
    bag.face_quad(centre, u, n, 0, h / 2 + fw / 2, 0.034,
                  w + 2 * fw, fw, frame, "window-frame")
    bag.face_quad(centre, u, n, 0, -h / 2 - fw / 2, 0.034,
                  w + 2 * fw, fw, frame, "window-frame")
    bag.face_quad(centre, u, n, -w / 2 - fw / 2, 0, 0.034,
                  fw, h, frame, "window-frame")
    bag.face_quad(centre, u, n, w / 2 + fw / 2, 0, 0.034,
                  fw, h, frame, "window-frame")
    bag.face_quad(centre, u, n, 0, 0, 0.006, w, h, glass, "window")
    # reveal shadow inside the frame: top strip + left strip
    bag.face_quad(centre, u, n, 0, h / 2 - 0.035, 0.012,
                  w, 0.07, glass * 0.45, "window-reveal")
    bag.face_quad(centre, u, n, -w / 2 + 0.03, 0, 0.012,
                  0.06, h, glass * 0.55, "window-reveal")
    if lit:
        # hot core, offset so windows do not read as flat cards
        ox = rng.uniform(-0.05, 0.05)
        bag.face_quad(centre, u, n, ox, -0.02, 0.010,
                      w * 0.62, h * 0.66,
                      (glass * 1.22).clip(0, 255), "window-core")
        r = rng.random()
        if curtain is not None and r < 0.55:
            # curtains: slanted inner edges, cover outer thirds
            bx = centre[0] + n[0] * 0.016
            bz = centre[2] + n[2] * 0.016
            for sgn in (-1, 1):
                ox_, oz_ = bx + u[0] * sgn * w / 2, \
                    bz + u[2] * sgn * w / 2
                itx, itz = bx + u[0] * sgn * w * 0.16, \
                    bz + u[2] * sgn * w * 0.16
                ibx, ibz = bx + u[0] * sgn * w * 0.30, \
                    bz + u[2] * sgn * w * 0.30
                bag.quad(
                    [(ox_, centre[1] - h / 2, oz_),
                     (ibx, centre[1] - h / 2, ibz),
                     (itx, centre[1] + h / 2, itz),
                     (ox_, centre[1] + h / 2, oz_)],
                    curtain, "window-curtain")
        elif r < 0.80:
            # half-blind with slat lines
            bag.face_quad(centre, u, n, 0, h * 0.30,
                          0.016, w * 0.96, h * 0.38,
                          (glass * 0.62
                           + np.array([30, 32, 38.0])).clip(0, 255),
                          "window-curtain")
            for si in range(3):
                bag.face_quad(
                    centre, u, n, 0, h * (0.16 + si * 0.13),
                    0.018, w * 0.96, 0.016, frame * 1.15,
                    "mullion")
    else:
        # dark glass: faint diagonal sky reflection
        bx = centre[0] + n[0] * 0.011
        bz = centre[2] + n[2] * 0.011
        pts = []
        for k, dy in ((-0.42, -h / 2), (-0.05, -h / 2),
                      (0.42, h / 2), (0.05, h / 2)):
            pts.append((bx + u[0] * w * k, centre[1] + dy,
                        bz + u[2] * w * k))
        bag.quad(
            pts,
            (glass * 1.5 + np.array([26, 38, 54.0])).clip(0, 255),
            "window-core")
    # mullion cross, proud of the glass, behind frame front
    bag.face_quad(centre, u, n, 0, 0, 0.020, 0.032, h,
                  frame * 1.12, "mullion")
    bag.face_quad(centre, u, n, 0, h * 0.14, 0.020, w,
                  0.032, frame * 1.12, "mullion")
    # sill + lintel ledges (real boxes: top face catches light)
    for dy, nm, tone in ((-h / 2 - 0.055, "window-sill", 1.28),
                         (h / 2 + 0.075, "window-lintel", 1.10)):
        ledge_c = (centre[0] + n[0] * 0.045, centre[1] + dy,
                   centre[2] + n[2] * 0.045)
        size = (abs(u[0]) * (w + 0.20) + abs(n[0]) * 0.13,
                0.055,
                abs(u[2]) * (w + 0.20) + abs(n[2]) * 0.13)
        bag.box_flat(ledge_c, size, frame * tone, nm)
    # rain grime streak washing down the wall under the sill
    bag.face_quad(centre, u, n, 0, -h / 2 - 0.30, 0.008,
                  w * 0.72, 0.42, frame * 0.55,
                  "window-grime", alpha=0.20)


def _light_cone(apex, base_y, radius, color, alpha=0.15,
                name="lamp-cone", seg=14):
    """Translucent cone of lamplight: alpha strongest at the
    head, zero at the ground rim, so the pool below has a cause.
    Open cone, double-sided, depth-tested like all translucency."""
    a = np.asarray(apex, float)
    verts = [a]
    colors = [np.asarray(color, float)]
    alphas = [alpha]
    # mid ring so alpha falls off in two steps, not one long
    # hard-edged triangle fan (loop 1 cones read as solid grey)
    for ring_r, ring_y, ring_a in (
            (radius * 0.52, (a[1] + base_y) / 2, alpha * 0.42),
            (radius, base_y, 0.0)):
        for j in range(seg):
            th = 2 * math.pi * j / seg
            verts.append([a[0] + math.cos(th) * ring_r, ring_y,
                          a[2] + math.sin(th) * ring_r * 0.82])
            colors.append(np.asarray(color, float))
            alphas.append(ring_a)
    faces = [(0, 1 + (j + 1) % seg, 1 + j) for j in range(seg)]
    for j in range(seg):
        j2 = (j + 1) % seg
        faces += [(1 + j, 1 + seg + j2, 1 + seg + j),
                  (1 + j, 1 + j2, 1 + seg + j2)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255), specular=0.0,
                shininess=4, double_sided=True, name=name,
                alpha=np.array(alphas))


def neon_text_mesh(text, center, color, cell=0.075, depth=0.05,
                   vertical=False, name="neon-letters"):
    """Readable neon lettering as merged emissive box geometry.
    Horizontal: letters left->right.  Vertical blade sign: letters
    stacked top->bottom, each letter upright.  Returns one Mesh
    (front faces + sides via full boxes, depth-buffer occluded)."""
    text = text.upper()
    letter_w = 6 * cell          # 5 cells + 1 tracking
    letter_h = 7 * cell
    if vertical:
        total_h = len(text) * (letter_h + 2.2 * cell)
        origins = [(center[0],
                    center[1] + total_h / 2 - letter_h / 2
                    - i * (letter_h + 2.2 * cell))
                   for i in range(len(text))]
    else:
        total_w = len(text) * letter_w - cell
        origins = [(center[0] - total_w / 2 + letter_w / 2
                    + i * letter_w, center[1])
                   for i in range(len(text))]
    verts, faces, colors = [], [], []
    col = np.asarray(color, float)
    for ch, (ox, oy) in zip(text, origins):
        glyph = _FONT.get(ch, _FONT[" "])
        for row_i, row in enumerate(glyph):
            for col_i, px in enumerate(row):
                if px != "#":
                    continue
                cx = ox + (col_i - 2) * cell
                cy = oy + (3 - row_i) * cell
                hx, hy, hz = cell * 0.42, cell * 0.42, depth / 2
                base = len(verts)
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        for sz in (-1, 1):
                            verts.append([cx + sx * hx,
                                          cy + sy * hy,
                                          center[2] + sz * hz])
                            # front face hottest, sides dimmer
                            colors.append(col * (1.0 if sz > 0
                                                 else 0.55))
                faces += [(base + a, base + b, base + c) for a, b, c in
                          [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5),
                           (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6),
                           (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.0, shininess=8, name=name)


def _rain_mesh(time, seed=9, count=380):
    """Rain streak quads in a volume around the street, falling
    and wrapping with time, slanted by wind.  Brightness varies by
    depth so near streaks read against dark buildings."""
    rng = np.random.default_rng(seed)
    base = rng.uniform([-6.5, 0, -7.5], [6.5, 8.5, 3.5],
                       size=(count, 3))
    speed = rng.uniform(5.5, 8.5, count)
    y = (base[:, 1] - time * speed) % 8.5
    length = rng.uniform(0.34, 0.62, count)
    slant = np.array([-0.16, -1.0, 0.02])
    slant /= np.linalg.norm(slant)
    verts, faces, colors, alphas = [], [], [], []
    for i in range(count):
        p = np.array([base[i, 0], y[i], base[i, 2]])
        near = np.clip((p[2] + 7.5) / 11.0, 0, 1)
        tone = 150 + 105 * near
        col = np.array([tone * 0.82, tone * 0.92, tone * 1.08])
        w = 0.0035 + 0.0055 * near  # thinner; alpha does the softening
        side = np.array([w, 0, 0.0])
        base_i = len(verts)
        verts += [p - side, p + side,
                  p + slant * length[i] + side,
                  p + slant * length[i] - side]
        colors += [col, col, col, col]
        a_head = 0.30 + 0.42 * near
        alphas += [0.02, 0.02, a_head, a_head]  # tail -> head
        faces += [(base_i, base_i + 1, base_i + 2),
                  (base_i, base_i + 2, base_i + 3)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.0, shininess=4, double_sided=True,
                name="rain", alpha=np.array(alphas))


def _flicker(time, seed_phase=0.0):
    """Neon buzz: mostly on, brief dropouts.  Deterministic."""
    t = time * 7.0 + seed_phase
    v = 0.92 + 0.08 * math.sin(t * 13.7)
    if math.sin(t * 1.93) > 0.985:
        v *= 0.35
    return v


def _border_glow(cx, cy, z, w, h, color, name="sign-border-glow"):
    """Neon tube border around a sign board: four thin emissive
    bars just proud of the board face."""
    col = np.asarray(color, float)
    t = 0.045
    return [
        _box((cx, cy + h / 2, z), (w, t, 0.05), col, name=name),
        _box((cx, cy - h / 2, z), (w, t, 0.05), col, name=name),
        _box((cx - w / 2, cy, z), (t, h, 0.05), col, name=name),
        _box((cx + w / 2, cy, z), (t, h, 0.05), col, name=name),
    ]


def _fog_sheet(z, y_top, alpha, name="fog-sheet"):
    """Low translucent fog band: alpha densest at the street,
    zero at the top edge and past the frame sides, so it layers
    depth between buildings without a hard rectangle edge."""
    cols_x = np.linspace(-9, 9, 7)
    rows = [(0.0, alpha), (y_top * 0.45, alpha * 0.55),
            (y_top, 0.0)]
    verts, colors, alphas = [], [], []
    for y, a in rows:
        for x in cols_x:
            edge = max(0.0, 1 - (abs(x) / 9.0) ** 3)
            verts.append([x, y, z])
            colors.append([68, 86, 114.0])
            alphas.append(a * edge)
    faces = []
    nx = len(cols_x)
    for r in range(len(rows) - 1):
        for i in range(nx - 1):
            a0 = r * nx + i
            faces += [(a0, a0 + 1, a0 + nx + 1),
                      (a0, a0 + nx + 1, a0 + nx)]
    return Mesh(np.array(verts), np.array(faces),
                np.array(colors), specular=0.0, shininess=4,
                double_sided=True, name=name,
                alpha=np.array(alphas))


_CURTAINS = [(122, 54, 60), (46, 86, 90), (98, 76, 54),
             (72, 62, 98), (58, 72, 60)]


def _glass(rng, lit_prob, fog_k, fog_col, time):
    """(glass colour, lit, curtain colour) with varied states:
    warm bright/dim, cool, flickering TV blue, dark sky glass."""
    lit = rng.random() < lit_prob
    if lit:
        r = rng.random()
        if r < 0.55:
            col = np.array(rng.choice(
                [(255, 196, 110), (255, 214, 150),
                 (242, 172, 96)]), float)
        elif r < 0.72:
            col = np.array((196, 144, 88), float)  # dim warm
        elif r < 0.90:
            col = np.array(rng.choice(
                [(150, 210, 235), (172, 226, 246)]), float)
        else:  # TV flicker
            k = 0.72 + 0.28 * math.sin(time * 23.0
                                       + rng.random() * 6.28)
            col = np.array((118, 178, 255), float) * k
        col = col * 0.94
        # lit glass punches through fog more than the wall does
        col = col * (1 - fog_k * 0.45) + fog_col * fog_k * 0.45
    else:
        col = np.array((35, 43, 55), float) + rng.randint(0, 7)
        col = col * (1 - fog_k) + fog_col * fog_k
    curtain = np.asarray(rng.choice(_CURTAINS), float)
    curtain = curtain * (1 - fog_k) + fog_col * fog_k
    return col, lit, curtain


def _awning(centre, u, n, width, wall_y, out, drop, color,
            valance_color):
    """Sloped awning + front valance + support poles, on any
    facade (u along wall, n outward)."""
    c = np.asarray(centre, float)
    uu, nn = np.asarray(u, float), np.asarray(n, float)
    top = c + np.array([0, wall_y, 0.0]) + nn * 0.05
    edge = c + np.array([0, wall_y - drop, 0.0]) + nn * out
    meshes = [_quad3d([top - uu * width / 2, top + uu * width / 2,
                       edge + uu * width / 2,
                       edge - uu * width / 2],
                      color, "awning"),
              _quad3d([edge - uu * width / 2,
                       edge + uu * width / 2,
                       edge + uu * width / 2
                       + np.array([0, -0.24, 0.0]),
                       edge - uu * width / 2
                       + np.array([0, -0.24, 0.0])],
                      valance_color, "awning-valance")]
    # awning stripes along the slope
    for i in range(5):
        off = -width / 2 + width * (i + 0.5) / 5
        meshes.append(_quad3d(
            [top + uu * (off - width / 22) + nn * 0.012,
             top + uu * (off + width / 22) + nn * 0.012,
             edge + uu * (off + width / 22) + nn * 0.012,
             edge + uu * (off - width / 22) + nn * 0.012],
            np.asarray(valance_color, float) * 0.85,
            "awning-stripe"))
    for sgn in (-1, 1):
        pole = edge + uu * (sgn * (width / 2 - 0.06))
        meshes.append(_box_flat(
            (pole[0], (wall_y - drop) / 2, pole[2]),
            (0.045, wall_y - drop, 0.045), (26, 32, 44),
            name="awning-pole"))
    return meshes


def _shopfront(centre, u, n, width, glass_col, accent, fog_col):
    """Ground-floor shop: recessed lit glass with mullions and a
    door, glowing sign band, wall wash, sloped awning."""
    meshes = []
    frame = np.array([18, 23, 34.0])
    meshes.append(_face_quad(centre, u, n, 0, 1.08, 0.04,
                             width + 0.16, 1.96, frame,
                             "shopfront-frame"))
    meshes.append(_face_quad(centre, u, n, -width * 0.14, 1.08,
                             0.07, width * 0.66, 1.78, glass_col,
                             "shopfront-glass"))
    meshes.append(_face_quad(centre, u, n, width * 0.34, 0.98,
                             0.07, width * 0.24, 1.58,
                             np.asarray(glass_col, float) * 0.38,
                             "shopfront-door"))
    meshes.append(_face_quad(centre, u, n, width * 0.34, 1.42,
                             0.09, width * 0.16, 0.55,
                             np.asarray(glass_col, float) * 0.85,
                             "shopfront-glass"))
    for off in (-width * 0.31, -width * 0.14, width * 0.03):
        meshes.append(_face_quad(centre, u, n, off, 1.08, 0.09,
                                 0.045, 1.78, frame * 1.2,
                                 "mullion"))
    # interior silhouettes: counter + hanging lamps read as depth
    meshes.append(_face_quad(centre, u, n, -width * 0.14, 0.52,
                             0.085, width * 0.60, 0.62,
                             np.asarray(glass_col, float) * 0.34,
                             "shopfront-counter"))
    for off in (-width * 0.34, -width * 0.14, width * 0.06):
        meshes.append(_face_quad(centre, u, n, off, 1.72, 0.09,
                                 0.11, 0.11,
                                 np.clip(np.asarray(glass_col, float)
                                         * 1.25, 0, 255),
                                 "shopfront-lamp"))
    # sign band + wash
    meshes.append(_face_quad(centre, u, n, 0, 2.32, 0.06,
                             width + 0.10, 0.34, frame,
                             "shopfront-sign"))
    meshes.append(_face_quad(centre, u, n, 0, 2.32, 0.09,
                             width - 0.06, 0.20, accent,
                             "shopfront-sign-glow"))
    meshes.append(_face_quad(centre, u, n, 0, 1.55, 0.16,
                             width + 0.9, 3.1, accent,
                             "sign-wash", alpha=0.10))
    meshes += _awning(centre, u, n, width + 0.25, 2.02, 0.82,
                      0.34, np.asarray(accent, float) * 0.42
                      + fog_col * 0.4, accent)
    return meshes


def street_meshes(seed=5, signs=(("HOTEL", (255, 176, 92), -3.4),
                                 ("BAR", (255, 92, 110), 3.6)),
                  time=0.0, rain=True, scroll=0.0,
                  planar_reflection=False):
    rng = random.Random(seed)
    meshes = []
    meshes.append(_ground_quad(-13, 13, -8.5, 5.0, 0.0,
                               (11, 16, 26), "ground"))
    # wet sheen: subdivided noise-gated grid (v7; was one
    # gradient quad), brighter toward the back of the street
    meshes.append(_wet_sheen_mesh())
    # centre dashes (ground-lock reference in walk proofs)
    for i in range(9):
        # dashes move -z at scroll speed (ground lock reference)
        z = 3.6 - ((i * 1.5 + scroll) % 13.5)
        meshes.append(_ground_quad(-0.07, 0.07, z - 0.42, z + 0.42,
                                   0.008, (64, 72, 88),
                                   "ground-dash", spec=0.2))
    # raised sidewalks + curbs + pavement seams (scroll-locked)
    for side in (-1, 1):
        meshes.append(_box_flat((side * 3.9, 0.045, -2.0),
                                (2.4, 0.09, 13.5), (23, 30, 43),
                                name="sidewalk"))
        meshes.append(_box_flat((side * 2.72, 0.07, -2.0),
                                (0.08, 0.14, 13.5), (46, 56, 74),
                                name="curb"))
        for i in range(9):
            z = 3.8 - ((i * 1.6 + scroll * 0.92) % 14.4)
            meshes.append(_ground_quad(
                side * 2.78, side * 5.0, z - 0.025, z + 0.025,
                0.093, (17, 23, 35), "sidewalk-seam", spec=0.15))
        meshes.append(_ground_quad(
            side * 3.86, side * 3.90, -8.5, 4.6, 0.093,
            (20, 27, 40), "sidewalk-seam", spec=0.15))
    # worn crosswalk in the foreground
    for i, cx in enumerate(np.arange(-2.2, 2.3, 0.8)):
        meshes.append(_ground_quad(
            cx - 0.22, cx + 0.22, 2.95, 3.75, 0.010,
            (140, 150, 168), "crosswalk", spec=0.25,
            alpha=0.045 + 0.03 * ((i * 37) % 3) / 2))
    # manhole + drain grate
    meshes.append(_ellipse_pool((-1.25, 0.011, 1.85), 0.34, 0.24,
                                (58, 68, 86), name="manhole",
                                alpha=0.75, irregular=0.12))
    meshes.append(_ellipse_pool((-1.25, 0.013, 1.85), 0.27, 0.19,
                                (15, 19, 27), name="manhole",
                                alpha=0.92, irregular=0.12))
    # puddles: sky-reflection base + tinted sign streak inside
    for px, pz, prx, prz, tint in (
            (-1.6, 0.6, 0.85, 0.42, (255, 180, 100)),
            (1.5, -1.4, 1.0, 0.50, (140, 205, 240)),
            (-0.5, -3.4, 1.2, 0.55, (120, 225, 255)),
            (2.1, 1.9, 0.7, 0.36, (255, 120, 140)),
            (-2.3, -2.0, 0.75, 0.40, (255, 205, 140))):
        meshes.append(_ellipse_pool(
            (px, 0.012, pz), prx, prz, (98, 134, 174),
            name="puddle", alpha=0.37))
        meshes += _reflection_streaks(
            px, pz - prz * 0.7, np.asarray(tint, float),
            alpha=0.42, length=prz * 2.4, width=0.20,
            seed=int(px * 10) + 20, name="puddle-streak")
    # hero ground glow around the character mark: warm key side,
    # cool rim side, so the contact shadow has light to sit in
    meshes.append(_ellipse_pool((-0.85, 0.013, 0.55), 1.15, 1.55,
                                (255, 196, 128), name="hero-pool",
                                alpha=0.44))
    meshes.append(_ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                                (140, 210, 240), name="hero-pool",
                                alpha=0.36))
    # asphalt repair patches: darker matte ellipses breaking the
    # uniform ground plane (material variation, not decoration)
    for px, pz, prx, prz in ((-1.9, -0.9, 0.9, 0.55),
                             (1.7, 0.9, 0.8, 0.5),
                             (-0.4, -5.6, 1.3, 0.7),
                             (2.3, -3.1, 0.85, 0.5),
                             (-2.4, 2.4, 0.95, 0.55)):
        meshes.append(_ellipse_pool(
            (px, 0.009, pz), prx, prz, (7, 10, 16),
            name="asphalt-patch", alpha=0.42))
    # buildings both sides + back slabs, pre-fogged by distance.
    # Flat-shaded masses with stepped cornices/parapets, pilasters
    # and floor bands; recessed window units on the front facade
    # AND the inner side wall facing the street, so the canyon
    # walls have depth instead of reading as flat slabs.
    fog_col = np.array([26, 36, 54.0])
    bag = _PartBag()  # window-unit parts, built once at the end
    palettes = [(56, 68, 88), (64, 66, 84), (52, 70, 82),
                (60, 62, 80)]
    for side in (-1, 1):
        for i in range(4):
            x = side * (4.5 + i * 0.42)
            z = -1.0 - ((i * 2.2 + scroll * 0.92) % 8.8)  # parallax wrap
            hgt = 7.0 + rng.random() * 3.5
            tone = np.array(palettes[(i + (side > 0)) % 4], float) \
                + rng.randint(0, 8)
            fog_k = min(i * 0.16, 0.5)
            tone = tone * (1 - fog_k) + fog_col * fog_k
            bw, bd = 2.7, 2.7
            meshes.append(_box_flat((x, hgt / 2, z), (bw, hgt, bd),
                                    tone, name="building"))
            meshes.append(_box_flat((x, 0.35, z),
                                    (bw + 0.14, 0.7, bd + 0.14),
                                    tone * 0.60,
                                    name="building-plinth"))
            # stepped cornice + parapet cap
            meshes.append(_box_flat((x, hgt - 0.10, z),
                                    (bw + 0.26, 0.20, bd + 0.26),
                                    tone * 1.22, name="cornice"))
            meshes.append(_box_flat((x, hgt + 0.08, z),
                                    (bw + 0.12, 0.16, bd + 0.12),
                                    tone * 1.36, name="cornice"))
            meshes.append(_box_flat((x, hgt + 0.30, z),
                                    (bw - 0.18, 0.28, bd - 0.18),
                                    tone * 0.88, name="parapet"))
            # floor bands + pilasters, front and inner faces
            for fy in np.arange(2.45, hgt - 0.5, 1.62):
                meshes.append(_box_flat(
                    (x, fy, z + bd / 2 + 0.03), (bw + 0.06, 0.09, 0.07),
                    tone * 1.16, name="floor-band"))
                meshes.append(_box_flat(
                    (x - side * (bw / 2 + 0.03), fy, z),
                    (0.07, 0.09, bd + 0.06), tone * 1.08,
                    name="floor-band"))
            for off in (-1.08, -0.36, 0.36, 1.08):
                meshes.append(_box_flat(
                    (x + off, hgt / 2, z + bd / 2 + 0.035),
                    (0.17, hgt, 0.08), tone * 1.12, name="pilaster"))
                meshes.append(_box_flat(
                    (x - side * (bw / 2 + 0.035), hgt / 2, z + off),
                    (0.08, hgt, 0.17), tone * 1.04, name="pilaster"))
            frame = tone * 0.52
            # front facade windows (every bay gets a unit; lit
            # state varies so dark glass still reads as a window)
            for wy in np.arange(1.75, hgt - 0.75, 1.62):
                for wx in (-0.72, 0.0, 0.72):
                    glass, lit, curtain = _glass(
                        rng, 0.42, fog_k, fog_col, time)
                    _window_unit(
                        bag, (x + wx, wy, z + bd / 2), (1, 0, 0),
                        (0, 0, 1), 0.46, 0.80, glass, frame, rng,
                        lit=lit, curtain=curtain)
            # inner side-wall windows facing the street
            inner_x = x - side * bw / 2
            for wy in np.arange(1.75, hgt - 0.75, 1.62):
                if wy < 2.6 and i == 0:
                    continue  # shopfront takes the ground floor
                for wz in (-0.72, 0.0, 0.72):
                    glass, lit, curtain = _glass(
                        rng, 0.50, fog_k, fog_col, time)
                    _window_unit(
                        bag, (inner_x, wy, z + wz), (0, 0, 1),
                        (-side, 0, 0), 0.46, 0.80, glass, frame,
                        rng, lit=lit, curtain=curtain)
            if i == 0:  # nearest building: lit shopfront + streak
                accent = np.array((255, 176, 92), float) \
                    if side < 0 else np.array((120, 225, 255), float)
                meshes += _shopfront(
                    (inner_x, 0, z + 0.15), (0, 0, 1), (-side, 0, 0),
                    2.0, np.array((255, 192, 118), float) * 0.82,
                    accent, fog_col)
                meshes += _reflection_streaks(
                    inner_x - side * 0.75, z + 0.1, accent,
                    alpha=0.40, length=3.4, width=0.30,
                    seed=30 + (side > 0), name="shop-streak")
    # back wall: five slabs at varied depths/heights (was one
    # flat 18x10 box), shopfronts, fire escape, water tower
    slabs = [(-7.3, 3.8, 10.6, -8.75, (38, 48, 66)),
             (-3.65, 3.6, 9.4, -8.95, (44, 54, 72)),
             (0.0, 3.8, 11.0, -9.15, (41, 51, 69)),
             (3.65, 3.6, 9.9, -8.85, (42, 52, 70)),
             (7.3, 3.8, 10.3, -9.05, (36, 46, 64))]
    for si, (sx, sw, sh, sz, stone) in enumerate(slabs):
        tone = np.array(stone, float)
        fog_k = 0.42
        tone = tone * (1 - fog_k) + fog_col * fog_k
        front = sz + 0.65
        meshes.append(_box_flat(
            (sx, sh / 2, sz), (sw, sh, 1.3), tone,
            name="back-wall" if si == 2 else "back-building"))
        meshes.append(_box_flat((sx, sh - 0.10, sz),
                                (sw + 0.24, 0.20, 1.54),
                                tone * 1.24, name="cornice"))
        meshes.append(_box_flat((sx, sh + 0.14, sz),
                                (sw - 0.15, 0.30, 1.1),
                                tone * 0.90, name="parapet"))
        for fy in np.arange(2.6, sh - 0.5, 1.62):
            meshes.append(_box_flat((sx, fy, front + 0.03),
                                    (sw + 0.05, 0.09, 0.07),
                                    tone * 1.15, name="floor-band"))
        for off in (-sw / 2 + 0.18, sw / 2 - 0.18):
            meshes.append(_box_flat((sx + off, sh / 2, front + 0.03),
                                    (0.20, sh, 0.08), tone * 1.10,
                                    name="pilaster"))
        # drainpipe with elbow at the base
        meshes.append(_box_flat((sx + sw / 2 - 0.42, sh / 2,
                                 front + 0.07), (0.09, sh, 0.09),
                                tone * 0.58, name="pipe"))
        frame = tone * 0.50
        lit_p = 0.30 if si == 2 else 0.40
        for wy in np.arange(3.35, sh - 0.75, 1.62):
            for wx in (-1.12, 0.0, 1.12):
                glass, lit, curtain = _glass(
                    rng, lit_p, fog_k + 0.12, fog_col, time)
                _window_unit(
                    bag, (sx + wx, wy, front), (1, 0, 0), (0, 0, 1),
                    0.52, 0.86, glass, frame, rng, lit=lit,
                    curtain=curtain)
        if abs(sx) > 3.0:  # side slabs: shopfront + wet streak
            accent = np.array([(255, 150, 110), (255, 196, 110),
                               (140, 220, 200), (255, 120, 140)]
                              [si % 4], float)
            meshes += _shopfront(
                (sx, 0, front), (1, 0, 0), (0, 0, 1), 2.25,
                np.array((255, 196, 124), float) * 0.62, accent,
                fog_col)
            meshes.append(_ellipse_pool(
                (sx, 0.014, front + 1.15), 1.25, 1.35, accent,
                name="shop-pool", alpha=0.26))
            meshes += _reflection_streaks(
                sx, front + 0.75, accent, alpha=0.60, length=4.4,
                width=0.38, seed=40 + si, name="shop-streak")
    # ghost sign painted on the centre slab (dim, behind JAZZ)
    meshes.append(neon_text_mesh("ROOMS", (0.15, 9.05, -8.46),
                                 (88, 106, 130), cell=0.088,
                                 name="ghost-sign"))
    # fire escape on the right-centre slab
    for li, fy in enumerate((3.35, 4.97, 6.59)):
        meshes.append(_box_flat((3.65, fy, -8.02), (2.05, 0.06, 0.52),
                                (20, 26, 38), name="fire-escape"))
        meshes.append(_box_flat((3.65, fy + 0.46, -7.78),
                                (2.05, 0.045, 0.045), (34, 42, 58),
                                name="fire-escape"))
        for px in np.arange(2.72, 4.65, 0.32):
            meshes.append(_box_flat((px, fy + 0.23, -7.78),
                                    (0.035, 0.46, 0.035),
                                    (30, 38, 52), name="fire-escape"))
        if li < 2:  # diagonal stair to the next platform
            meshes.append(_box(
                (3.65, fy + 0.82, -7.95), (2.15, 0.055, 0.055),
                (30, 38, 52), name="fire-escape",
                rot=rotation_matrix(roll_deg=37 if li % 2 == 0
                                    else -37)))
    # rooftop dressing: water tower, AC boxes, antenna + beacon
    for lx in (-6.05, -5.15):
        for lz in (-9.35, -8.65):
            meshes.append(_box_flat((lx, 10.85, lz),
                                    (0.09, 1.1, 0.09), (22, 28, 40),
                                    name="water-tower"))
    meshes.append(_box_flat((-5.6, 11.85, -9.0), (1.2, 1.05, 1.2),
                            (34, 42, 56), name="water-tower"))
    apex = np.array([-5.6, 12.85, -9.0])
    for dx, dz in ((-0.72, 0.72), (0.72, 0.72), (0.72, -0.72),
                   (-0.72, -0.72)):
        corner = np.array([-5.6 + dx, 12.38, -9.0 + dz])
        nxt = np.array([-5.6 + dz, 12.38, -9.0 - dx])
        meshes.append(_quad3d([corner, nxt, apex, apex],
                              (26, 33, 46), "water-tower"))
    for ax, ay, az in ((-3.9, 9.75, -8.9), (4.3, 10.25, -8.8),
                       (7.0, 10.65, -9.0)):
        meshes.append(_box_flat((ax, ay, az), (0.85, 0.5, 0.7),
                                (40, 48, 62), name="roof-ac"))
    meshes.append(_box_flat((1.35, 11.85, -9.1), (0.05, 1.7, 0.05),
                            (30, 38, 52), name="antenna"))
    beacon = 0.5 + 0.5 * math.sin(time * 2.4)
    meshes.append(_glow_disc((1.35, 12.72, -9.05), 0.20, 0.20,
                             (255, 80, 80), alpha=0.12 + 0.30 * beacon,
                             name="beacon-glow"))
    # JAZZ sign hung under the train girder, in FRONT of the track
    # pillars (z -5.9 vs pillar z -6.9): on the back wall a pillar
    # periodically crossed the J while scrolling.
    # v15 composition: the v14 board (centre x -1.35, 3.55 wide,
    # cell 0.115) ran behind the head in every demo beat -- at the
    # closest push-in (focal_k 1.90) it projected x -22..684 with
    # the final Z at x up to 604, while the hat brim starts at
    # x 481 and the face at x 529, and its top border sat tangent
    # to the brim.  Panning the demo camera cannot separate them
    # (it translates both; only the small parallax term helps) and
    # pushing the character further right would crowd the frame
    # edge, so the sign itself now fits the left negative space:
    # centre x -1.83, board 2.14 x 0.76 at y 6.54, cell 0.073.
    # Projected at push-in: board x 23..449, y 258..413 (clear of
    # hat x 481, face x 529, shoulder band y 420+), letters
    # x 75..409; at the widest beat board x 175..476, letters
    # x 212..447, still clear of the face (x 506).  The word stays
    # readable at phone size (~120 px wide at push-in, ~85 px
    # wide) as a background accent instead of competing with the
    # head.  Top edge y 6.92 stays just below the girder chord
    # (y ~7.07) with short hanger rods up to it.  Glow, shaft,
    # pool and streak shrink/shift with the board so the halo no
    # longer washes across the face silhouette.
    jazz_x, jazz_y = -1.92, 6.46  # v15 integration: dimmer, clear of head
    jazz_col = np.array((86, 162, 184.0)) * _flicker(time, 2.0)
    meshes.append(_box((jazz_x, jazz_y, -5.9), (2.14, 0.76, 0.12),
                       (12, 16, 26), name="sign-board-jazz"))
    for hx in (jazz_x - 0.75, jazz_x + 0.75):
        meshes.append(_box((hx, 7.0, -5.9), (0.05, 0.22, 0.05),
                           (30, 38, 52), name="sign-hanger"))
    meshes += _border_glow(jazz_x, jazz_y, -5.81, 2.02, 0.64,
                           jazz_col * 0.60)
    meshes.append(_glow_disc((jazz_x, jazz_y, -5.75), 1.25, 0.55,
                             jazz_col, alpha=0.10,
                             name="sign-glow"))
    meshes.append(neon_text_mesh(
        "JAZZ", (jazz_x, jazz_y, -5.79), jazz_col,
        cell=0.073, name="neon-JAZZ"))
    # volumetric-ish shaft under the JAZZ sign
    meshes.append(_light_cone((jazz_x, 6.12, -5.8), 0.05, 1.15,
                              jazz_col, alpha=0.035,
                              name="sign-shaft", seg=16))
    # JAZZ reflection on the wet street below the sign
    meshes.append(_ellipse_pool((jazz_x, 0.014, -4.35), 1.05, 1.5,
                                jazz_col, name="sign-pool",
                                alpha=0.34))
    meshes += _reflection_streaks(
        jazz_x, -5.15, jazz_col, alpha=0.45, length=5.4,
        width=0.38, seed=12)
    # vertical blade signs with readable stacked letters + pools
    for si, (text, col, x) in enumerate(signs):
        z = -3.2 - si * 0.7
        flick = _flicker(time, si * 3.1)
        letter_h = 7 * 0.082
        board_h = len(text) * (letter_h + 2.2 * 0.082) + 0.35
        meshes.append(_box((x, 4.55, z), (0.78, board_h, 0.14),
                           (15, 19, 29), name="sign-board"))
        meshes.append(_box((x, 4.55 + board_h / 2 + 0.05, z),
                           (0.86, 0.09, 0.20), (40, 48, 64),
                           name="sign-cap"))
        # mounting brackets back to the building + colour wash
        # thrown on the wall behind the board
        for by in (4.55 - board_h / 3, 4.55 + board_h / 3):
            meshes.append(_box_flat(
                (x + (0.62 if x < 0 else -0.62) * -1, by, z - 0.05),
                (1.25, 0.05, 0.05), (28, 34, 46),
                name="sign-bracket"))
        meshes.append(_plane(
            (x, 4.55, z - 0.12), 1.85, board_h + 0.85,
            np.asarray(col, float) * flick, name="sign-wash",
            alpha=0.13))
        meshes += _border_glow(x, 4.55, z + 0.09, 0.68,
                               board_h - 0.12,
                               np.asarray(col, float) * flick)
        meshes.append(_glow_disc((x, 4.55, z + 0.13), 1.25,
                                 board_h * 0.78,
                                 np.asarray(col, float) * flick,
                                 alpha=0.08, name="sign-glow"))
        meshes.append(_glow_disc((x, 4.55, z + 0.16), 0.85,
                                 board_h * 0.62,
                                 np.asarray(col, float) * flick,
                                 alpha=0.15, name="sign-glow"))
        meshes.append(neon_text_mesh(
            text, (x, 4.55, z + 0.10),
            np.asarray(col, float) * flick, cell=0.082,
            vertical=True, name=f"neon-{text}"))
        # bright alpha pool + long broken reflection toward camera
        meshes.append(_ellipse_pool(
            (x * 0.82, 0.015, z + 1.3), 1.05, 1.7,
            np.asarray(col, float) * flick, name="sign-pool",
            alpha=0.68 * flick))
        meshes += _reflection_streaks(
            x * 0.88, z + 0.9, np.asarray(col, float) * flick,
            alpha=0.80 * flick, length=5.2, width=0.44, seed=si + 1)
    # street lamps: pole, arm, glowing head, light pool.
    # Lamp intensity breathes with time (dynamic light colour).
    for lx, lz, lcol, phase in (
            (-3.05, -1.7, np.array((255, 214, 150.0)), 0.0),
            (3.0, -4.9, np.array((170, 220, 240.0)), 1.7),
            (-3.1, -6.4, np.array((255, 196, 128.0)), 3.4)):
        breathe = 0.90 + 0.10 * math.sin(time * 1.9 + phase)
        meshes.append(_box_flat((lx, 0.22, lz), (0.30, 0.44, 0.30),
                                (24, 30, 42), name="lamp-base"))
        meshes.append(_box((lx, 2.65, lz), (0.09, 5.3, 0.09),
                           (30, 36, 48), name="lamp-pole"))
        meshes.append(_box((lx + (0.32 if lx < 0 else -0.32), 5.28,
                            lz), (0.72, 0.07, 0.07), (30, 36, 48),
                           name="lamp-arm"))
        hx = lx + (0.62 if lx < 0 else -0.62)
        meshes.append(_box((hx, 5.18, lz), (0.34, 0.24, 0.34),
                           lcol * breathe, name="lamp-head"))
        meshes.append(_box((hx, 5.36, lz), (0.44, 0.07, 0.44),
                           (28, 34, 46), name="lamp-cap"))
        meshes.append(_glow_disc((hx, 5.18, lz + 0.22), 0.85, 0.85,
                                 lcol * breathe, alpha=0.30,
                                 name="lamp-glow"))
        meshes.append(_glow_disc((hx, 5.18, lz + 0.24), 0.38, 0.38,
                                 lcol * breathe, alpha=0.38,
                                 name="lamp-glow"))
        meshes.append(_light_cone((hx, 5.02, lz), 0.05, 1.30,
                                  lcol * breathe, alpha=0.065))
        meshes.append(_ellipse_pool((hx, 0.014, lz + 0.25),
                                    1.45, 2.0, lcol * breathe,
                                    name="lamp-pool", alpha=0.70))
        meshes += _reflection_streaks(
            hx, lz + 0.8, lcol * breathe, alpha=0.74,
            length=4.4, width=0.38, seed=int(phase * 10) + 3)
    # layered low fog between street and back wall (three depths;
    # the depth-fog post pass carries the rest)
    meshes.append(_fog_sheet(-7.7, 3.4, 0.16))
    meshes.append(_fog_sheet(-5.4, 2.3, 0.09))
    meshes.append(_fog_sheet(-3.1, 1.5, 0.05))
    if rain:
        meshes.append(_rain_mesh(time, seed=seed + 4))
    meshes += bag.build()
    if planar_reflection:
        # v4: the mirrored-scene pass now carries the reflection;
        # authored streaks/pools drop to breakup/sheen so the two
        # do not double up into a brighter-than-source street
        for m in meshes:
            if m.name.endswith(("-streak", "-sheen")):
                m.alpha = m.alpha * 0.32
            elif m.name in ("sign-pool", "lamp-pool"):
                m.alpha = m.alpha * 0.55
    return _merge_by_name(meshes, _STREET_MERGE)


# Render v5 reflection coverage: name -> colour gain in the
# mirrored render.  Emissive sources reflect at full gain;
# diffuse masses (buildings, shopfront frames, lamp poles) are
# gain-scaled down so the wet street reads as a dim mirror of
# the canyon, not a second flipped city competing with the
# neon.  Ground dressing, rain, fog sheets, pools/streaks (the
# authored breakup layer) and sub-pixel window trim
# (frame/sill/lintel/mullion/reveal/grime, ~11k tris that are
# invisible at reflection resolution) stay out.
_STREET_REFLECTION_GAIN = {
    # emissive / lit glass: full gain
    "lamp-head": 1.0, "lamp-glow": 1.0, "sign-border-glow": 1.0,
    "sign-glow": 1.0, "beacon-glow": 1.0,
    "shopfront-glass": 0.95, "shopfront-lamp": 1.0,
    "shopfront-sign-glow": 1.0, "window-core": 0.9,
    # mid: signs, awnings, window glass, ghost sign
    "shopfront-sign": 0.75, "window": 0.75,
    "window-curtain": 0.6, "ghost-sign": 0.7,
    "awning": 0.65, "awning-valance": 0.65,
    "awning-stripe": 0.8, "awning-pole": 0.5,
    "sign-board": 0.55, "sign-board-jazz": 0.55,
    # diffuse masses
    "building": 0.5, "back-building": 0.5, "back-wall": 0.5,
    "building-plinth": 0.45, "cornice": 0.55, "parapet": 0.5,
    "pilaster": 0.5, "floor-band": 0.5, "pipe": 0.45,
    "fire-escape": 0.45, "water-tower": 0.45, "roof-ac": 0.45,
    "antenna": 0.4, "shopfront-frame": 0.55,
    "shopfront-door": 0.55, "shopfront-counter": 0.55,
    "lamp-pole": 0.5, "lamp-arm": 0.5, "lamp-cap": 0.5,
    "lamp-base": 0.45, "sign-bracket": 0.45, "sign-cap": 0.5,
    "sign-hanger": 0.45,
}


def _gain_scaled(mesh, gain):
    if gain >= 0.999:
        return mesh
    return Mesh(mesh.verts, mesh.faces, mesh.colors * gain,
                specular=mesh.specular, shininess=mesh.shininess,
                double_sided=mesh.double_sided, name=mesh.name,
                alpha=mesh.alpha)


def reflection_source_meshes(street, extra=()):
    """Meshes worth mirroring for the planar wet-ground pass,
    plus caller-supplied `extra` (the character, unscaled).

    v4 mirrored only neon/lamp glow; v5 adds buildings, back
    slabs, shopfronts, lit windows, awnings, sign boards, lamp
    hardware and rooftop masses at diffuse gain (see
    _STREET_REFLECTION_GAIN), so building bases and shopfront
    light actually meet their reflection at the kerb."""
    keep = []
    for m in street:
        if m.name.startswith("neon-"):
            keep.append(m)
        elif m.name in _STREET_REFLECTION_GAIN:
            keep.append(_gain_scaled(
                m, _STREET_REFLECTION_GAIN[m.name]))
    return keep + list(extra)


# Detail parts merged into one mesh per name/material on return.
_STREET_MERGE = {
    "building", "back-building", "building-plinth", "cornice",
    "parapet", "floor-band", "pilaster", "pipe", "fire-escape",
    "water-tower", "roof-ac", "window", "window-frame",
    "window-reveal", "window-core", "window-curtain",
    "window-sill", "window-lintel", "window-grime", "mullion",
    "shopfront-frame",
    "shopfront-glass", "shopfront-door", "shopfront-counter",
    "shopfront-lamp", "shopfront-sign", "shopfront-sign-glow",
    "awning", "awning-valance", "awning-stripe", "awning-pole",
    "ground-dash", "sidewalk-seam", "crosswalk", "curb",
    "sign-border-glow", "sign-bracket", "lamp-pole", "lamp-arm",
    "lamp-head", "lamp-cap", "lamp-base", "wet-streak",
    "wet-streak-sheen", "shop-streak", "shop-streak-sheen",
    "puddle-streak", "puddle-streak-sheen",
}


def apply_fog(img, depth_w, cam_dist=12.5, fog_color=(15, 25, 43),
              density=0.060, near=None):
    """Depth fog post pass: blend toward fog colour by true
    camera distance recovered from the depth buffer
    (distance = 1/w, since w = 1/(cam_dist - z)).

    Scene v3 fix: v2 computed dist = cam_dist - 1/w (= z) and
    then dist - cam_dist + 4, which is negative for the whole
    street, so only the background (w=0) was ever fogged.

    v14 depth separation: the old fog colour (32,44,64) was
    BRIGHTER than the midground buildings, so fog lifted the
    street behind the hero into his coat's value band and the
    figure blended in.  Fog is now a deep blue (15,25,43) at
    higher density starting just behind the hero mark: the
    character stays clear (<2%), midground signs/buildings
    sink ~20% darker and bluer, train ~35%, background ~60%
    -- aerial perspective that pushes the street back instead
    of washing it forward.  Slight vertical gradient kept
    (street-level haze catches a little sign light)."""
    a = np.asarray(img).astype(np.float32)
    w = np.asarray(depth_w, np.float32)
    if near is None:
        near = cam_dist - 0.2
    dist = np.where(w > 0, 1.0 / np.maximum(w, 1e-6),
                    cam_dist + 14.0)
    fog_k = 1.0 - np.exp(-density * np.maximum(dist - near, 0.0))
    fog_k = np.clip(fog_k, 0, 0.88)[..., None]
    h = a.shape[0]
    rows = np.linspace(0.78, 1.12, h, dtype=np.float32)[:, None, None]
    fog = np.asarray(fog_color, np.float32)[None, None, :] * rows
    out = a * (1 - fog_k) + fog * fog_k
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
