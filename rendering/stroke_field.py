"""Painterly stroke-field shading over the 3D mesh (Stage C2+).

OBJECT-SPACE ANCHORED dabs (cycle 3): each dab is a deterministic
anchor sampled on a mesh face (barycentric point seeded by mesh
name + occurrence + face index).  The anchor set for a mesh is
built once and cached keyed by (seed, name, occurrence, vertex
count, face count), so the SAME anchor rides the SAME surface
point across frames, poses and turntable yaw -- dabs move with
the form instead of swimming in a fixed screen-space grid.

Per frame an anchor is:
  * projected through the exact mesh_renderer camera
    (screen = c + f * (x-cx) / (cam_dist - z), y flipped;
    depth buffer stores w = 1 / (cam_dist - z), larger = nearer),
  * backface-culled with the renderer's own threshold and
    depth-tested against the rendered depth buffer (rejected
    when a nearer surface covers its pixel),
  * oriented along a surface tangent (contour tangent =
    perpendicular to the interpolated normal's screen
    projection; gravity flow = world-down projected onto the
    tangent plane for hair / coat skirt / torso),
  * sized in WORLD units, so pixel length/width scale with
    focal / (cam_dist - z) and shrink with distance, with an
    extra foreshortening factor from the projected tangent,
  * faded out as its normal turns edge-on, so anchors crossing
    the silhouette dissolve instead of popping,
  * coloured from the painterly base render at its own pixel,
    split warm in highlights / cool in shadows.

Face blotch control is by mesh-name material class: head/skin
gets small, fine, low-alpha dabs with a muted split-tone;
eyes / lips / brows / teeth / neon / rain get none; coat and
other large forms get broad + main layers.  Dabs are still
clipped to the depth mask (no bleed past silhouettes) and a
toned-down warm-rim / cool-occlusion edge pass follows depth
discontinuities.

Honest scope: post shading over unchanged geometry; it does not
fix anatomy.  Known limits: the anchor set is frozen from the
first frame a mesh topology is seen (face areas from that frame
set the density, so a morph that grows a face does not gain
dabs); duplicate mesh names are told apart by list occurrence,
so reordering same-name meshes between frames would swap their
anchor sets; occlusion pops at hard occluders (hat brim over
forehead) are real visibility changes and are not faded.
"""
from __future__ import annotations

import hashlib
import math

import numpy as np
from PIL import Image, ImageDraw

from rendering.mesh_renderer import render_meshes, vertex_normals

# ---------------------------------------------------------- classes
# layer spec: (spacing, length, width, alpha) in WORLD units,
# broad layer first.  split = warm/cool split-tone strength.
_SKIP_EXACT = {
    "eyeball", "iris", "pupil", "limbal-ring", "catchlight",
    "brow", "mouth-cavity", "teeth", "tongue", "inner-ear",
    "rain", "window", "light-pool", "sign-pool", "lamp-head",
    "coat-button", "belt-buckle", "scarf-fringe",
}
_SKIP_PREFIX = ("lip-", "lid-", "neon-")
_SKIN_HEAD = {"head", "ear"}
_SKIN = {"neck", "hand-palm", "thenar", "hypothenar", "knuckle",
         "finger", "thumb", "thumb-knuckle"}
_HAIR = {"hair"}
_HAT = {"hat-brim", "hat-crown", "hat-band"}
_CLOTH_GRAVITY = {"torso", "coat-skirt-cloth", "coat-bust",
                  "scarf-tail", "scarf-tail-cloth"}
_CLOTH = {"scarf-wrap", "scarf-knot", "deltoid", "trapezius",
          "upper-arm", "forearm", "elbow", "thigh", "shin",
          "knee", "pelvis-mass", "belt", "pocket-flap"}
_ENV = {"building", "back-wall", "ground", "sign-board",
        "cornice", "awning", "lamp-pole", "mullion", "plane"}
_GRAVITY_FLOW = _CLOTH_GRAVITY | _HAIR | {"hat-crown", "building",
                                          "back-wall"}


def _class_for(name):
    """(layers, split_strength) or None to skip the mesh."""
    n = (name or "").lower()
    if n in _SKIP_EXACT or n.startswith(_SKIP_PREFIX):
        return None
    if n in _SKIN_HEAD:      # fine, quiet: no face blotch
        return ((0.052, 0.080, 0.028, 30),), 0.35
    if n in _SKIN:
        return ((0.058, 0.090, 0.032, 38),), 0.45
    if n in _HAIR:           # strand flow, broad under fine
        return ((0.16, 0.30, 0.090, 34),
                (0.070, 0.170, 0.045, 72)), 0.8
    if n in _HAT:
        return ((0.20, 0.38, 0.130, 30),
                (0.085, 0.200, 0.065, 62)), 0.8
    if n in _CLOTH_GRAVITY or n in _CLOTH:   # large forms
        return ((0.24, 0.52, 0.200, 30),
                (0.125, 0.330, 0.125, 62)), 1.0
    if n in _ENV:
        return ((0.34, 0.80, 0.320, 36),), 0.7
    return ((0.09, 0.20, 0.070, 56),), 0.8   # default medium


# ---------------------------------------------------------- anchors

_ANCHOR_CACHE = {}
_ANCHOR_CACHE_MAX = 512
_MAX_ANCHORS_PER_MESH = 9000
_MAX_ANCHORS_PER_FACE = 256


def _stable_rng(seed, name, occ, nverts, nfaces):
    h = hashlib.blake2b(
        f"{seed}|{name}|{occ}|{nverts}|{nfaces}".encode(),
        digest_size=16).digest()
    return np.random.default_rng(
        np.random.SeedSequence(list(h)))


def _build_anchors(mesh, occ, seed, layers):
    """Deterministic anchor spec for one mesh topology.

    Density is area-proportional per layer: a face of area A gets
    floor(A / spacing^2) anchors plus one more with probability
    equal to the fractional part (seeded by name+occ+face order
    through the rng stream).  Barycentric points use the sqrt
    trick for uniform coverage.  Per-anchor angle/length/width/
    tone jitter is frozen here so a dab keeps its character as
    it rides the surface."""
    v, f = mesh.verts, mesh.faces
    tris = v[f]
    area = 0.5 * np.linalg.norm(
        np.cross(tris[:, 1] - tris[:, 0],
                 tris[:, 2] - tris[:, 0]), axis=1)
    rng = _stable_rng(seed, mesh.name, occ, len(v), len(f))
    face_idx, layer_id = [], []
    for li, (spacing, _ln, _wd, _al) in enumerate(layers):
        expect = area / (spacing * spacing)
        whole = np.minimum(np.floor(expect).astype(int),
                           _MAX_ANCHORS_PER_FACE)
        extra = (rng.random(len(f)) < (expect - np.floor(expect))
                 ).astype(int)
        count = np.minimum(whole + extra, _MAX_ANCHORS_PER_FACE)
        if count.sum() == 0:
            continue
        face_idx.append(np.repeat(np.arange(len(f)), count))
        layer_id.append(np.full(int(count.sum()), li, np.int32))
    if not face_idx:
        return None
    face_idx = np.concatenate(face_idx).astype(np.int32)
    layer_id = np.concatenate(layer_id)
    if len(face_idx) > _MAX_ANCHORS_PER_MESH:
        keep = np.linspace(0, len(face_idx) - 1,
                           _MAX_ANCHORS_PER_MESH).astype(int)
        face_idx, layer_id = face_idx[keep], layer_id[keep]
    n = len(face_idx)
    r1, r2 = rng.random(n), rng.random(n)
    sr1 = np.sqrt(r1)
    bary = np.stack([1 - sr1, sr1 * (1 - r2), sr1 * r2],
                    axis=1).astype(np.float32)
    return {
        "face": face_idx,
        "layer": layer_id,
        "bary": bary,
        "angle_jit": rng.normal(0, 0.13, n).astype(np.float32),
        "len_k": rng.uniform(0.78, 1.28, n).astype(np.float32),
        "wid_k": rng.uniform(0.85, 1.15, n).astype(np.float32),
        "tone_k": rng.uniform(0.96, 1.04, n).astype(np.float32),
    }


def _anchors_for(mesh, occ, seed, layers):
    key = (seed, mesh.name, occ, len(mesh.verts), len(mesh.faces))
    spec = _ANCHOR_CACHE.get(key)
    if spec is None:
        if len(_ANCHOR_CACHE) >= _ANCHOR_CACHE_MAX:
            _ANCHOR_CACHE.clear()
        spec = _build_anchors(mesh, occ, seed, layers)
        _ANCHOR_CACHE[key] = spec if spec is not None else False
    return spec or None


def clear_anchor_cache():
    """Drop frozen anchor sets (next frame re-seeds density from
    its own geometry).  Normal animation never needs this."""
    _ANCHOR_CACHE.clear()


# ---------------------------------------------------------- project

def _projected_anchors(meshes, size, focal, center, cam_dist,
                       seed, depth=None):
    """Project every anchor through the mesh_renderer camera.

    Returns a list of per-mesh dicts with screen position, depth
    w, tangent angle, pixel length/width, alpha, split strength
    and a stable anchor id, already backface-culled, rim-faded
    and (when `depth` is given) depth-tested.  Shared by the
    finish pass and the proof's stability metric so both measure
    exactly what is drawn."""
    w_px, h_px = size
    if focal is None:
        focal = h_px * 2.05
    seen = {}
    out = []
    for mesh in meshes:
        if len(mesh.faces) == 0 or len(mesh.verts) == 0:
            continue
        occ_key = (mesh.name, len(mesh.verts), len(mesh.faces))
        occ = seen.get(occ_key, 0)
        seen[occ_key] = occ + 1
        cls = _class_for(mesh.name)
        if cls is None:
            continue
        layers, split = cls
        spec = _anchors_for(mesh, occ, seed, layers)
        if spec is None:
            continue
        v, f = mesh.verts, mesh.faces
        tris = v[f[spec["face"]]]                    # (N,3,3)
        bary = spec["bary"].astype(float)            # (N,3)
        pos = np.einsum("nk,nkd->nd", bary, tris)
        vn = vertex_normals(v, f)
        nrm = np.einsum("nk,nkd->nd", bary, vn[f[spec["face"]]])
        nl = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = nrm / np.maximum(nl, 1e-9)
        gn = np.cross(tris[:, 1] - tris[:, 0],
                      tris[:, 2] - tris[:, 0])
        gl = np.linalg.norm(gn, axis=1, keepdims=True)
        face_nz = (gn / np.maximum(gl, 1e-9))[:, 2]

        denom = cam_dist - pos[:, 2]
        ok = denom > 0.25
        if not mesh.double_sided:
            ok &= face_nz > -0.02        # renderer's own cull
        if not ok.any():
            continue
        sx = w_px / 2.0 + focal * (pos[:, 0] - center[0]) / denom
        sy = h_px / 2.0 - focal * (pos[:, 1] - center[1]) / denom
        w_depth = 1.0 / denom
        ok &= (sx > -40) & (sx < w_px + 40) & \
              (sy > -40) & (sy < h_px + 40)
        if depth is not None:
            ix = np.clip(np.round(sx).astype(int), 0, w_px - 1)
            iy = np.clip(np.round(sy).astype(int), 0, h_px - 1)
            buf = depth[iy, ix]
            # occluded when the buffer holds a clearly nearer
            # surface; 0.8% of w is ~0.1 world unit at hero range,
            # well above pixel-centre slope error on own surface
            ok &= (buf > 0) & (w_depth >= buf * 0.992)
        if not ok.any():
            continue

        # --- tangent direction in 3D, then project its screen
        # derivative so length foreshortens with the surface
        if (mesh.name or "").lower() in _GRAVITY_FLOW:
            down = np.array([0.0, -1.0, 0.0])
            tang = down - nrm * (nrm @ down)[:, None]
            weak = np.linalg.norm(tang, axis=1) < 0.25
        else:
            # contour: perpendicular to normal, in tangent plane
            tang = np.stack([-nrm[:, 1], nrm[:, 0],
                             np.zeros(len(nrm))], axis=1)
            weak = np.linalg.norm(tang, axis=1) < 0.18
        if weak.any():
            # normal faces camera (or down is in the normal):
            # fall back to the face's longest edge direction
            e01 = tris[:, 1] - tris[:, 0]
            e12 = tris[:, 2] - tris[:, 1]
            e20 = tris[:, 0] - tris[:, 2]
            edges = np.stack([e01, e12, e20], axis=1)
            longest = np.argmax(
                np.linalg.norm(edges, axis=2), axis=1)
            tang[weak] = edges[np.arange(len(nrm)), longest][weak]
        tl = np.linalg.norm(tang, axis=1, keepdims=True)
        tang = tang / np.maximum(tl, 1e-9)
        # d(screen)/d(world) along tang, per unit world length
        rel_x = (pos[:, 0] - center[0]) / denom
        rel_y = (pos[:, 1] - center[1]) / denom
        dsx = focal / denom * (tang[:, 0] + rel_x * tang[:, 2])
        dsy = -focal / denom * (tang[:, 1] + rel_y * tang[:, 2])
        stretch = np.hypot(dsx, dsy) / (focal / denom)  # 0..~1
        angle = np.arctan2(dsy, dsx) + spec["angle_jit"]

        layer_arr = np.asarray(layers, float)   # (L,4)
        spec_len = layer_arr[spec["layer"], 1]
        spec_wid = layer_arr[spec["layer"], 2]
        spec_alp = layer_arr[spec["layer"], 3]
        px_per_unit = focal / denom
        length = spec_len * spec["len_k"] * px_per_unit * \
            np.clip(stretch, 0.35, 1.0)
        facing = np.abs(nrm[:, 2]) if mesh.double_sided \
            else nrm[:, 2]
        width = spec_wid * spec["wid_k"] * px_per_unit * \
            np.sqrt(np.clip(facing, 0.20, 1.0))
        # rim fade: dissolve before the cull boundary, no pop
        rim = np.clip((facing + 0.02) / 0.34, 0.0, 1.0) ** 0.7
        alpha = spec_alp * rim
        ok &= (length >= 2.5) & (alpha >= 3.0)
        if not ok.any():
            continue
        idx = np.nonzero(ok)[0]
        out.append({
            "name": mesh.name, "occ": occ, "split": split,
            "id": [f"{mesh.name}#{occ}:{int(spec['face'][i])}"
                   f".{int(spec['layer'][i])}.{i}" for i in idx],
            "x": sx[idx], "y": sy[idx], "w": w_depth[idx],
            "angle": angle[idx], "length": length[idx],
            "width": np.maximum(width[idx], 1.1),
            "alpha": alpha[idx], "layer": spec["layer"][idx],
            "tone_k": spec["tone_k"][idx],
        })
    return out


def anchored_dab_positions(meshes, size, focal=None,
                           center=(0.0, 0.0), cam_dist=11.5,
                           seed=11):
    """Visible anchored dabs for a pose: list of
    (anchor_id, x, y, length_px).  Anchor ids are stable across
    poses, so callers can track the same surface point through a
    turntable (the cycle-3 proof's stability metric).  Depth is
    rendered and tested exactly as in the finish pass."""
    _img, depth = render_meshes(
        meshes, size, focal=focal, center=center,
        cam_dist=cam_dist, mode="clay", return_depth=True)
    groups = _projected_anchors(meshes, size, focal, center,
                                 cam_dist, seed, depth=depth)
    return [(aid, float(x), float(y), float(ln))
            for g in groups
            for aid, x, y, ln in zip(g["id"], g["x"], g["y"],
                                     g["length"])]


# ---------------------------------------------------------- finish

def _tapered_dab(draw, cx, cy, angle, length, width, color):
    """Lens-shaped brush dab: pointed ends, fat middle."""
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    pts = []
    for t in np.linspace(-1, 1, 9):
        w = width * 0.5 * math.sqrt(max(1 - t * t, 0.0)) ** 0.7
        pts.append((cx + ux * t * length / 2 + vx * w,
                    cy + uy * t * length / 2 + vy * w))
    for t in np.linspace(1, -1, 9):
        w = width * 0.5 * math.sqrt(max(1 - t * t, 0.0)) ** 0.7
        pts.append((cx + ux * t * length / 2 - vx * w,
                    cy + uy * t * length / 2 - vy * w))
    draw.polygon(pts, fill=color)


def stroke_field_finish(meshes, size, focal=None, center=(0.0, 0.0),
                        cam_dist=11.5, background=None, seed=11,
                        dab_scale=1.0, edge_pass=True):
    """Render meshes with object-space anchored painterly dabs
    over the painterly base.  Same camera contract as
    render_meshes.  `dab_scale` is now an artistic multiplier on
    world-sized dabs (1.0 = resolution-independent: focal already
    carries render size, so callers no longer need size/900)."""
    base, depth = render_meshes(
        meshes, size, focal=focal, center=center,
        cam_dist=cam_dist, background=background,
        mode="painterly", return_depth=True)
    w_px, h_px = size
    base_a = np.asarray(base).astype(np.float32)
    mask = depth > 0
    lum = base_a @ np.array([0.299, 0.587, 0.114], np.float32)

    groups = _projected_anchors(meshes, size, focal, center,
                                 cam_dist, seed, depth=depth)
    # one draw list, broad layer first, far before near within a
    # layer so nearer dabs paint over farther ones
    dabs = []
    for g in groups:
        for i in range(len(g["x"])):
            dabs.append((int(g["layer"][i]), float(g["w"][i]),
                         float(g["x"][i]), float(g["y"][i]),
                         float(g["angle"][i]),
                         float(g["length"][i]) * dab_scale,
                         float(g["width"][i]) * dab_scale,
                         float(g["alpha"][i]), g["split"],
                         float(g["tone_k"][i])))
    dabs.sort(key=lambda d: (d[0], d[1]))

    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    warm = np.array([1.10, 1.0, 0.86])
    cool = np.array([0.82, 0.92, 1.14])
    for _layer, _w, x, y, angle, ln, wd, alpha, split, tone in dabs:
        ix = min(max(int(round(x)), 0), w_px - 1)
        iy = min(max(int(round(y)), 0), h_px - 1)
        col = base_a[iy, ix].astype(float).copy()
        l = lum[iy, ix] / 255.0
        split_col = cool + (warm - cool) * min(max(l * 1.5, 0), 1)
        col *= 1.0 + (split_col - 1.0) * split
        col *= 1.0 + (tone - 1.0) * (0.4 + 0.6 * split)
        _tapered_dab(draw, x, y, angle, ln, wd,
                     tuple(np.clip(col, 0, 255).astype(int))
                     + (int(min(max(alpha, 0), 255)),))

    if edge_pass:
        # warm rim / cool occlusion along depth discontinuities.
        # Screen-space by nature, so kept sparse and faint; the
        # anchored dabs carry the form, this only kisses edges.
        rng = np.random.default_rng(seed)
        d = depth
        disc = np.zeros_like(mask)
        disc[:, 1:] |= mask[:, 1:] & \
            (np.abs(d[:, 1:] - d[:, :-1]) > 0.012 * d[:, 1:])
        disc[1:, :] |= mask[1:, :] & \
            (np.abs(d[1:, :] - d[:-1, :]) > 0.012 * d[1:, :])
        gy, gx = np.gradient(np.where(mask, d, 0.0))
        ys, xs = np.nonzero(disc)
        if len(xs):
            pick = rng.choice(len(xs), size=min(len(xs), 400),
                              replace=False)
            for idx in pick:
                x, y = int(xs[idx]), int(ys[idx])
                angle = math.atan2(gy[y, x], gx[y, x]) \
                    + math.pi / 2
                if lum[y, x] > 88:      # lit edge: amber rim
                    col = (255, 196, 128, 30)
                else:                   # shadow edge: occlusion
                    col = (18, 26, 44, 36)
                _tapered_dab(draw, x, y, angle,
                             rng.uniform(9, 17) * dab_scale,
                             4.0 * dab_scale, col)

    # clip dabs to the depth mask: no ghost strokes past the
    # silhouette (edge rim dabs land just inside the form)
    ov = np.asarray(overlay).copy()
    ov[..., 3] = (ov[..., 3].astype(np.float32)
                  * mask.astype(np.float32)).astype(np.uint8)
    out = Image.alpha_composite(base.convert("RGBA"),
                                Image.fromarray(ov, "RGBA"))
    return out.convert("RGB")
