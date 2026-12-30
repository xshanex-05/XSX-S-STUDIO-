"""Shadows: ambient occlusion, contact shadow, cast shadow, grounding,
and (render v4) a real shadow map.

Flat vector art floats because nothing occludes anything else.  This
module owns the darkening where forms meet: AO in creases, contact
shadow under the chin/scarf/envelope, cast shadow shapes thrown by the
key light, and the broken wet-street grounding under the shoes (never
a solid ellipse -- wet asphalt breaks a reflection into streaks).
All shapes are soft polygons through the cropped renderer path, so
each one costs its own bbox, not the full canvas.

Render v4 shadow mapping (opt-in; nothing here runs unless called):
build_shadow_map() rasterises caster meshes into a light-space
orthographic depth buffer (the renderer's own C/NumPy rasteriser,
so both paths agree), and apply_shadow_map() reconstructs each
pixel's world position from the camera depth buffer, projects it
into light space and PCF-samples the map -- a true per-pixel cast
shadow with the character's actual silhouette (hat, coat hem,
stride), replacing the grade.py projected blob.  Receivers are
whatever the camera saw: ground, pools, streaks, walls, the
character itself (self-shadowing).  Directional light only, one
cascade; outside the map's frustum the shadow fades out instead
of cutting.

Render v5 tuning (the v4 poster threw a hard dark mass metres
left of the shoes): steeper light (shorter throw), strength
0.55 -> 0.45, slope-scaled bias + normal offset instead of one
constant bias (ground stays planted, grazing coat/wall surfaces
stop acne without peter-panning the feet), PCSS-lite disk that
widens with occluder gap, and gap-attenuated strength so the
far-thrown head/coat shadow is lighter than the contact core.
Dense casters (head/hair) rasterise as ellipsoid LOD proxies.
apply runs in the C post core (rendering/_post.c) with an
identical-math NumPy fallback.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import numpy as np
from PIL import Image

from core.color_pipeline import SKIN_DEEP, rgba
from rendering.mesh_renderer import (_rasterize, ellipsoid_proxy,
                                     reconstruct_world)
from rendering.post_core import load_post_core


def _ellipse_pts(centre, rx, ry, n=22, rot=0.0):
    ca, sa = math.cos(rot), math.sin(rot)
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = math.cos(a) * rx, math.sin(a) * ry
        out.append((centre[0] + x * ca - y * sa,
                    centre[1] + x * sa + y * ca))
    return out


def ao_blob(canvas, tr, centre, rx, ry, alpha=60, blur=8.0, mask=None,
            colour=SKIN_DEEP, rot=0.0):
    """One ambient-occlusion pool where two forms meet."""
    canvas.soft_polygon(tr, _ellipse_pts(centre, rx, ry, rot=rot),
                        rgba(colour, alpha), blur=blur, mask=mask)


def contact_shadow(canvas, tr, points, alpha=110, blur=6.0, mask=None,
                   colour=(4, 6, 12)):
    """Tight dark shape hugging a contact edge (scarf on coat, hand on
    envelope, chin on neck).  Tighter blur than AO: contact is sharp."""
    canvas.soft_polygon(tr, points, rgba(colour, alpha), blur=blur,
                        mask=mask)


def cast_shadow(canvas, tr, points, throw=(-0.14, 0.10), alpha=70,
                blur=12.0, mask=None, colour=(4, 6, 14)):
    """A shape's shadow thrown away from the amber key (screen right),
    so it falls left and slightly down, softer than the contact core."""
    thrown = [(x + throw[0], y + throw[1]) for x, y in points]
    canvas.soft_polygon(tr, thrown, rgba(colour, alpha), blur=blur,
                        mask=mask)


def ground_contact(canvas, tr, centre, half_width, alpha=120, seed=7,
                   streak_colours=((255, 180, 110), (110, 200, 240),
                                   (210, 70, 80))):
    """Wet-street grounding: a dark contact pool under the shoes plus
    broken horizontal reflection streaks in the scene's light colours.
    Streaks shorten and fade with depth, like real wet asphalt."""
    r = random.Random(seed)
    cx, cy = centre
    # contact pool: darkest right under the shoes
    ao_blob(canvas, tr, (cx, cy), half_width, 0.055, alpha=alpha,
            blur=9.0, colour=(2, 4, 9))
    ao_blob(canvas, tr, (cx, cy + 0.02), half_width * 0.62, 0.035,
            alpha=int(alpha * 0.8), blur=6.0, colour=(1, 2, 6))
    # broken reflection streaks below the contact line
    for i in range(46):
        depth = r.random() ** 1.6                # denser near the shoes
        y = cy + 0.05 + depth * 0.42
        spread = half_width * (0.55 + depth * 0.9)
        x = cx + r.gauss(0, spread * 0.55)
        ln = r.uniform(0.05, 0.20) * (1.0 - depth * 0.45)
        col = r.choice(streak_colours)
        a = int(r.uniform(18, 64) * (1.0 - depth * 0.65))
        canvas.stroke(tr, [(x - ln / 2, y), (x + ln / 2, y)],
                      rgba(col, a), 0.008 + depth * 0.010)


# ------------------------------------------------- v4/v5 shadow map

# Default shadow light: steep amber key from upper right-front
# (matches the renderer's KEY_DIR side, steepened like a street
# lamp so the cast shadow lands beside the feet, not 5 units
# behind the character).  Direction TO the light.
# v5 steepened it further ((0.55,1.20,0.32) -> below): horizontal
# throw per unit height drops 0.53 -> 0.37, so the head's shadow
# lands ~0.8 units closer and the mass left of the shoes in the
# v4 poster shrinks by about a third.
SHADOW_LIGHT_DIR = (0.42, 1.35, 0.26)

# v5 defaults, named so proof/tests can pin them.
SHADOW_STRENGTH = 0.45        # was 0.55
SHADOW_BIAS_BASE = 0.018      # was a constant 0.045 for all
SHADOW_BIAS_SLOPE = 1.6       # x texel x tan(angle to light)
SHADOW_NORMAL_OFFSET = 1.2    # texels along receiver normal
SHADOW_PCF_BASE = 2.2         # disk radius at contact, texels
SHADOW_PCF_GAP = 0.9          # extra texels per unit occluder gap
SHADOW_GAP_FLOOR = 0.50       # far-thrown shadow keeps 50%
SHADOW_GAP_SCALE = 1.6        # gap where attenuation e-folds
# Caster LOD: meshes above this triangle count cast as their
# bbox ellipsoid (head ~36k tris, hair ~10k -> ~250 each).
SHADOW_PROXY_TRIS = 1200

# Meshes that must never cast: ground/receiver dressing and every
# translucent glow/streak/pool (translucent meshes are skipped
# anyway; these names cover the opaque ones).
_NON_CASTER_PREFIX = ("ground", "wet-", "rain", "fog", "steam",
                      "contact-shadow", "projected-shadow",
                      "prop-shadow", "crosswalk", "manhole",
                      "asphalt", "sidewalk", "curb", "light-cone")
_NON_CASTER_SUFFIX = ("-streak", "-sheen", "-pool", "-glow",
                      "-shadow", "-ripple")


def _is_caster(mesh):
    if mesh.translucent or len(mesh.faces) == 0:
        return False
    name = mesh.name or ""
    return not (name.startswith(_NON_CASTER_PREFIX)
                or name.endswith(_NON_CASTER_SUFFIX))


@dataclass
class ShadowMap:
    """Light-space orthographic depth buffer.

    depth (res,res) float32 stores sd+radius where sd is the
    caster's coordinate along light_dir (larger = nearer the
    light); 0 = no caster.  (u, v, light_dir) is an orthonormal
    basis around `center`; the map covers [-radius, radius] in
    both u and v.

    v5 bias model: bias = bias_base + bias_slope * texel *
    tan(angle between receiver normal and light), plus the
    receiver point offset along its normal by normal_offset
    texels before projection.  `bias` keeps the v4 field name
    and now means the base term."""
    depth: np.ndarray
    light_dir: np.ndarray
    u_axis: np.ndarray
    v_axis: np.ndarray
    center: np.ndarray
    radius: float
    bias: float = SHADOW_BIAS_BASE
    bias_slope: float = SHADOW_BIAS_SLOPE
    normal_offset: float = SHADOW_NORMAL_OFFSET
    casters: int = 0
    triangles: int = 0
    proxy_casters: int = 0

    @property
    def resolution(self):
        return self.depth.shape[0]

    @property
    def texel(self):
        """World units per shadow-map texel."""
        return 2.0 * self.radius / self.resolution

    def bias_for(self, normals):
        """Slope-scaled bias for receiver normals (N,3)."""
        n = np.asarray(normals, np.float32).reshape(-1, 3)
        ndotl = np.clip(n @ self.light_dir.astype(np.float32),
                        0.0, 1.0)
        tan_t = np.sqrt(np.maximum(1.0 - ndotl ** 2, 0.0)) \
            / np.maximum(ndotl, 0.15)
        return (self.bias + self.bias_slope * self.texel
                * np.minimum(tan_t, 2.0)).astype(np.float32)

    def _light_coords(self, points):
        rel = np.asarray(points, np.float32) - self.center
        return (rel @ self.u_axis.astype(np.float32),
                rel @ self.v_axis.astype(np.float32),
                rel @ self.light_dir.astype(np.float32))

    # 16-tap Poisson disk, identical to rendering/_post.c.
    _POISSON = np.array([
        (0.00, 0.00), (0.50, 0.00), (-0.50, 0.00),
        (0.00, 0.50), (0.00, -0.50), (0.94, 0.34),
        (-0.94, -0.34), (-0.94, 0.34), (0.94, -0.34),
        (0.34, 0.94), (-0.34, -0.94), (-0.34, 0.94),
        (0.34, -0.94), (0.71, 0.71), (-0.71, -0.71),
        (-0.71, 0.71)], np.float32)

    def shadow_factor(self, points, pcf_radius=None, normals=None,
                      pcf_base=SHADOW_PCF_BASE,
                      pcf_gap=SHADOW_PCF_GAP, return_gap=False):
        """Shadow coverage 0 (lit) .. 1 (fully shadowed) for
        world points (N,3).  Pure coverage: strength shaping
        (gap attenuation) lives in apply_shadow_map.

        pcf_radius (v4 compat): fixed (2r+1)^2 grid when given.
        Default v5: 16-tap Poisson disk whose radius in texels
        is pcf_base + pcf_gap * occluder gap (PCSS-lite), so
        contact edges stay tight and far-thrown edges soften.
        normals (N,3) drive the slope-scaled bias + normal
        offset; default up (exact for ground receivers).
        Points outside the frustum fade to lit over the outer
        8% so the map border never draws a line.
        return_gap also returns the mean occluder gap of the
        shadowed taps (0 where lit)."""
        pts = np.asarray(points, np.float32).reshape(-1, 3)
        if normals is None:
            normals = np.tile(np.array([0, 1, 0], np.float32),
                              (len(pts), 1))
        normals = np.asarray(normals, np.float32).reshape(-1, 3)
        offset = pts + normals * (self.normal_offset
                                  * self.texel)
        su, sv, sd = self._light_coords(offset)
        su0, sv0, _ = self._light_coords(pts)
        res = self.resolution
        px = (su / self.radius * 0.5 + 0.5) * (res - 1)
        py = (0.5 - sv / self.radius * 0.5) * (res - 1)
        recv = sd + self.radius - self.bias_for(normals)
        flat = self.depth.ravel()
        ix0 = np.rint(px).astype(np.int32)
        iy0 = np.rint(py).astype(np.int32)

        def sample(dx, dy):
            return flat[np.clip(iy0 + dy, 0, res - 1) * res
                        + np.clip(ix0 + dx, 0, res - 1)]

        if pcf_radius is not None:
            total = np.zeros(len(pts), np.float32)
            gap_sum = np.zeros(len(pts), np.float32)
            taps = 0
            for dy in range(-pcf_radius, pcf_radius + 1):
                for dx in range(-pcf_radius, pcf_radius + 1):
                    caster = sample(dx, dy)
                    hit = (caster > recv) & (caster > 0)
                    total += hit
                    gap_sum += np.where(hit, caster - recv, 0)
                    taps += 1
            factor = total / max(taps, 1)
            mean_gap = gap_sum / np.maximum(total, 1)
        else:
            gap_est = np.zeros(len(pts), np.float32)
            for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1),
                           (0, -1)):
                caster = sample(dx, dy)
                gap_est = np.maximum(
                    gap_est,
                    np.where(caster > 0, caster - recv, 0))
            # quantised to 0.5 texel, identical to the C core's
            # offset table
            disk = np.minimum(
                np.rint((pcf_base
                         + np.minimum(gap_est, 4.5) * pcf_gap)
                        * 2.0) / 2.0,
                6.0)
            total = np.zeros(len(pts), np.float32)
            gap_sum = np.zeros(len(pts), np.float32)
            for ox, oy in self._POISSON:
                dx = np.rint(ox * disk).astype(np.int32)
                dy = np.rint(oy * disk).astype(np.int32)
                caster = flat[np.clip(iy0 + dy, 0, res - 1) * res
                              + np.clip(ix0 + dx, 0, res - 1)]
                hit = (caster > recv) & (caster > 0)
                total += hit
                gap_sum += np.where(hit, caster - recv, 0)
            factor = total / len(self._POISSON)
            mean_gap = gap_sum / np.maximum(total, 1)
        edge = np.maximum(np.abs(su0), np.abs(sv0)) / self.radius
        fade = np.clip((1.0 - edge) / 0.08, 0.0, 1.0)
        factor = (factor * fade).astype(np.float32)
        if return_gap:
            return factor, mean_gap.astype(np.float32)
        return factor


def build_shadow_map(casters, light_dir=SHADOW_LIGHT_DIR,
                     center=(-0.55, 2.6, -0.45), radius=4.2,
                     resolution=640, bias=SHADOW_BIAS_BASE,
                     bias_slope=SHADOW_BIAS_SLOPE,
                     normal_offset=SHADOW_NORMAL_OFFSET,
                     proxy_tris=SHADOW_PROXY_TRIS):
    """Rasterise caster meshes into a light-space depth buffer.

    casters: meshes in world space (character + props; street
    dressing is filtered out by name/alpha, so passing the whole
    scene is safe but wasteful -- pass character+props).
    Orthographic along light_dir; every triangle casts regardless
    of facing (a coat hem shadows from both sides).  Reuses the
    renderer's rasteriser: C core when present, NumPy fallback
    otherwise, identical depth semantics (larger wins).

    v5: 768px/radius 4.8 -> 640px/radius 4.2 (same texel size,
    ~31% less fill), and casters denser than proxy_tris cast as
    bbox-ellipsoid proxies (head/hair silhouette only)."""
    w_axis = np.asarray(light_dir, float)
    w_axis /= max(np.linalg.norm(w_axis), 1e-9)
    ref = np.array([0.0, 1.0, 0.0])
    if abs(w_axis @ ref) > 0.95:
        ref = np.array([0.0, 0.0, 1.0])
    u_axis = np.cross(ref, w_axis)
    u_axis /= max(np.linalg.norm(u_axis), 1e-9)
    v_axis = np.cross(w_axis, u_axis)
    ctr = np.asarray(center, float)

    basis = np.stack([u_axis, v_axis, w_axis])   # rows u, v, w
    xy_list, w_list, n_cast, n_tri, n_proxy = [], [], 0, 0, 0
    for mesh in casters:
        if not _is_caster(mesh):
            continue
        # frustum cull: a far caster (train, back buildings)
        # projected orthographically would otherwise clip across
        # the whole map and shadow everything
        lo = mesh.verts.min(axis=0) - ctr
        hi = mesh.verts.max(axis=0) - ctr
        gap = np.maximum(np.maximum(lo, -hi), 0.0)
        if np.linalg.norm(gap) > radius * 1.35:
            continue
        if proxy_tris and len(mesh.faces) > proxy_tris:
            mesh = ellipsoid_proxy(mesh)
            n_proxy += 1
        tris = mesh.verts[mesh.faces] - ctr          # (M,3,3)
        light = tris @ basis.T                       # (M,3,3)
        su, sv, sd = light[:, :, 0], light[:, :, 1], light[:, :, 2]
        px = (su / radius * 0.5 + 0.5) * (resolution - 1)
        py = (0.5 - sv / radius * 0.5) * (resolution - 1)
        xy_list.append(np.stack([px, py], axis=2))
        w_list.append(sd + radius + 1.0)   # >0 so empty stays 0
        n_cast += 1
        n_tri += len(mesh.faces)
    depth = np.zeros((resolution, resolution), np.float32)
    if xy_list:
        xy = np.concatenate(xy_list).astype(np.float32)
        wgt = np.concatenate(w_list).astype(np.float32)
        col = np.zeros((len(xy), 3, 3), np.float32)
        dummy = np.empty((resolution, resolution, 3), np.uint8)
        _rasterize(xy, wgt, col, dummy, depth)
        depth[depth > 0] -= 1.0            # back to sd+radius
    return ShadowMap(depth=depth, light_dir=w_axis, u_axis=u_axis,
                     v_axis=v_axis, center=ctr, radius=float(radius),
                     bias=float(bias), bias_slope=float(bias_slope),
                     normal_offset=float(normal_offset),
                     casters=n_cast, triangles=n_tri,
                     proxy_casters=n_proxy)


def _receiver_normals(world, valid, depth_w):
    """Per-pixel receiver normals from right/down neighbours of
    the reconstructed world grid (v5; the C core computes the
    same estimate inline).  Depth-jump neighbours -- silhouette
    edges -- fall back to up: exact for ground, harmless rim
    for the character."""
    h, w = valid.shape
    dist = np.where(valid, 1.0 / np.maximum(depth_w, 1e-9), 0)
    normals = np.zeros((h, w, 3), np.float32)
    normals[..., 1] = 1.0
    if h < 2 or w < 2:
        return normals
    t1 = world[:, 1:] - world[:, :-1]
    t2 = world[1:] - world[:-1]
    core = (slice(0, h - 1), slice(0, w - 1))
    ratio_r = np.where(dist[core] > 0,
                       dist[:, 1:][:-1] / np.maximum(dist[core],
                                                     1e-9), 0)
    ratio_d = np.where(dist[core] > 0,
                       dist[1:][:, :-1] / np.maximum(dist[core],
                                                     1e-9), 0)
    # ground-plane receivers keep the exact up normal (C core
    # fast path, identical rule)
    ok = (valid[core] & valid[:, 1:][:-1] & valid[1:][:, :-1]
          & (np.abs(world[core][..., 1]) >= 0.07)
          & (ratio_r > 0.85) & (ratio_r < 1.18)
          & (ratio_d > 0.85) & (ratio_d < 1.18))
    a, b = t1[:-1], t2[:, :-1]
    n = np.stack([a[..., 1] * b[..., 2] - a[..., 2] * b[..., 1],
                  a[..., 2] * b[..., 0] - a[..., 0] * b[..., 2],
                  a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]],
                 axis=2)
    ln = np.sqrt((n * n).sum(axis=2, keepdims=True))
    ok &= (ln[..., 0] > 1e-12)
    n = n / np.maximum(ln, 1e-12)
    flip = n[..., 2] < 0
    n[flip] *= -1.0
    normals[core][ok] = n[ok]
    return normals


def apply_shadow_map(img, depth_w, shadow_map, focal,
                     center=(0.0, 0.0), cam_dist=12.5,
                     strength=SHADOW_STRENGTH, pcf_radius=None,
                     pcf_base=SHADOW_PCF_BASE,
                     pcf_gap=SHADOW_PCF_GAP,
                     gap_floor=SHADOW_GAP_FLOOR,
                     gap_scale=SHADOW_GAP_SCALE,
                     _force_numpy=False):
    """Darken a rendered frame by its shadow map, per pixel.

    img/depth_w are the render_meshes output pair (return_depth=
    True) and focal/center/cam_dist the same values that render
    used.  Contact-shadowed pixels keep (1-strength) of their
    colour, blue darkened least (night ambient fill), so pools/
    streaks under the shadow dim instead of the shadow painting
    over them; far-thrown shadow is attenuated toward gap_floor
    of full strength (v5).  Background pixels are untouched.

    Runs in the C post core when available; the NumPy fallback
    is the identical math (slope bias, normal offset, Poisson
    PCF, gap attenuation) for compiler-less environments."""
    if strength <= 0:
        return img.copy()
    depth = np.ascontiguousarray(depth_w, np.float32)
    lib = None if _force_numpy else load_post_core()
    if lib is not None and pcf_radius is None:
        a = np.array(img.convert("RGB"), np.uint8)  # writable
        h_px, w_px = depth.shape
        params = np.array([
            focal, center[0], center[1], cam_dist,
            shadow_map.radius, shadow_map.bias,
            shadow_map.bias_slope, shadow_map.normal_offset,
            strength, pcf_base, pcf_gap, gap_floor, gap_scale],
            np.float32)
        smap = np.ascontiguousarray(shadow_map.depth, np.float32)
        # named locals: ctypes.data of a temporary array would
        # dangle (the temp is freed before the call)
        ctr = shadow_map.center.astype(np.float32)
        u_ax = shadow_map.u_axis.astype(np.float32)
        v_ax = shadow_map.v_axis.astype(np.float32)
        w_ax = shadow_map.light_dir.astype(np.float32)
        lib.xsx_apply_shadow(
            a.ctypes.data, depth.ctypes.data, w_px, h_px,
            smap.ctypes.data, shadow_map.resolution,
            ctr.ctypes.data, u_ax.ctypes.data, v_ax.ctypes.data,
            w_ax.ctypes.data, params.ctypes.data)
        return Image.fromarray(a)

    a = np.asarray(img).astype(np.float32)
    world, valid = reconstruct_world(depth, focal, center,
                                     cam_dist)
    if not valid.any():
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    rel = world - shadow_map.center.astype(np.float32)
    su = rel @ shadow_map.u_axis.astype(np.float32)
    sv = rel @ shadow_map.v_axis.astype(np.float32)
    inside = valid & (np.abs(su) < shadow_map.radius) \
        & (np.abs(sv) < shadow_map.radius)
    factor = np.zeros(valid.shape, np.float32)
    if inside.any():
        normals = _receiver_normals(world, valid, depth)
        cover, mean_gap = shadow_map.shadow_factor(
            world[inside], pcf_radius=pcf_radius,
            normals=normals[inside], pcf_base=pcf_base,
            pcf_gap=pcf_gap, return_gap=True)
        att = gap_floor + (1.0 - gap_floor) \
            * np.exp(-mean_gap / gap_scale)
        factor[inside] = cover * att
    tint = np.array([1.0, 0.96, 0.86], np.float32)
    mult = 1.0 - strength * factor[..., None] * tint[None, None, :]
    out = a * mult
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
