"""Phase 7 software mesh renderer (XSX Studio v7, true 3D head).

A small honest 3D pipeline in pure Python + numpy + PIL:

  model verts -> morph (done by caller) -> yaw/pitch/roll rotation
  -> perspective projection -> backface culling -> per-pixel
  DEPTH-BUFFERED rasterisation (true z-buffer, GPTWeb condition:
  painter sort was not enough) with perspective-correct Gouraud
  interpolation of per-vertex shaded colour -> optional wireframe
  overlay -> caller downscale / finish.

Alpha: meshes with any vertex alpha < 1 render in a second,
translucent pass (far-to-near sort, depth-tested against the
opaque buffer, no depth write, src-over blend).  Scene v3 moved
that pass into the C core (rasterize_translucent) mirroring the
NumPy fallback operation for operation in float32, compiled
-ffp-contract=off, so both paths still agree byte for byte
(verified exact on the full street scene); the NumPy version
remains the fallback when no compiler is available.  alpha=1
(default) is the legacy opaque path, byte for byte.

The rasteriser core is rendering/_zbuffer.c, compiled on demand
(cc -O3 -shared -fPIC) and called through ctypes; a pure-numpy
fallback implements the identical depth test when no compiler is
available, so the engine never depends on the accelerator for
correctness, only for speed.

Shading modes (same geometry, three proofs):
  "painterly"  amber key / cyan rim / blue ambient, wrap light,
               Blinn specular, filmic shoulder (XSX colour direction)
  "clay"       uniform grey albedo, neutral key only -- geometry
               proof, nothing hidden behind texture or post
  "normals"    view-space normal -> RGB -- surface-orientation proof

No external assets, no AI textures: albedo is per-vertex procedural
colour authored by the mesh builders.

Render v4 (opt-in, default path byte-identical): the depth buffer
this renderer already returns is enough to reconstruct the world
position of every pixel (reconstruct_world), which is what the
real shadow map (rendering/shadows.py: light-space depth buffer +
PCF, applied per pixel) and the planar wet-ground reflection
(rendering/grade.py: mirrored-scene render composited onto
ground-plane pixels) consume.  Neither pass runs unless a caller
asks for it, so existing renders do not change.
"""
from __future__ import annotations

import ctypes
import math
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from core.color_pipeline import AMBIENT, KEY_LIGHT, RIM_LIGHT

# Light rig matched to the v6 painterly scene: amber key from the
# viewer's upper right, cyan rim from back-left, blue night ambient.
KEY_DIR = np.array([0.55, 0.62, 0.72], float)
KEY_DIR /= np.linalg.norm(KEY_DIR)
RIM_DIR = np.array([-0.78, 0.30, -0.55], float)
RIM_DIR /= np.linalg.norm(RIM_DIR)
VIEW_DIR = np.array([0.0, 0.0, 1.0])
CLAY_ALBEDO = np.array([206.0, 201.0, 195.0])


class Mesh:
    """Vertices (N,3) float, faces (M,3) int, per-vertex albedo
    (N,3) 0..255, plus material scalars.  `double_sided` disables
    backface culling (brim, scarf tail, lids).

    `alpha` is opacity: a scalar (default 1.0 = opaque, unchanged
    legacy behaviour) or a per-vertex (N,) array for soft edges
    (steam puffs, glow discs, pool rims).  Any vertex alpha < 1
    puts the whole mesh in the translucent pass."""

    def __init__(self, verts, faces, colors, specular=0.18,
                 shininess=28.0, double_sided=False, name="",
                 alpha=1.0):
        self.verts = np.asarray(verts, float)
        self.faces = np.asarray(faces, int)
        self.colors = np.asarray(colors, float)
        self.specular = specular
        self.shininess = shininess
        self.double_sided = double_sided
        self.name = name
        if np.isscalar(alpha):
            av = min(max(float(alpha), 0.0), 1.0)
            self.alpha = np.full(len(self.verts), av)
            self._translucent = av < 0.999
        else:
            a = np.asarray(alpha, float)
            if a.shape != (len(self.verts),):
                raise ValueError(
                    f"alpha must be scalar or ({len(self.verts)},), "
                    f"got {a.shape}")
            self.alpha = a.clip(0.0, 1.0)
            self._translucent = bool((self.alpha < 0.999).any())

    @property
    def translucent(self):
        return self._translucent

    def transformed(self, matrix, offset=(0.0, 0.0, 0.0)):
        return Mesh(self.verts @ matrix.T + np.asarray(offset, float),
                    self.faces, self.colors, self.specular,
                    self.shininess, self.double_sided, self.name,
                    alpha=self.alpha)


def rotation_matrix(yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0):
    """Yaw about Y (positive turns face to viewer's left, i.e. his
    right cheek comes forward), pitch about X (positive looks down),
    roll about Z (positive tilts head to viewer's right).
    Applied roll -> pitch -> yaw in head space."""
    y, p, r = (math.radians(a) for a in (yaw_deg, pitch_deg, roll_deg))
    cy, sy = math.cos(y), math.sin(y)
    cp, sp = math.cos(p), math.sin(p)
    cr, sr = math.cos(r), math.sin(r)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    return ry @ rx @ rz


def _cross(a, b):
    """Row-wise cross product without np.cross dispatch overhead
    (called per mesh per frame; scene has hundreds of meshes)."""
    return np.stack([a[:, 1] * b[:, 2] - a[:, 2] * b[:, 1],
                     a[:, 2] * b[:, 0] - a[:, 0] * b[:, 2],
                     a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]], axis=1)


def vertex_normals(verts, faces):
    """Area-weighted smooth vertex normals.

    Render v5: bincount accumulation instead of np.add.at
    (same sums, ~2x faster on the small meshes that dominate
    the scene's mesh count; verified equal to 1e-15)."""
    tris = verts[faces]
    fn = _cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    rep = np.repeat(fn, 3, axis=0)
    idx = faces.ravel()
    vn = np.stack([np.bincount(idx, weights=rep[:, k],
                                minlength=len(verts))
                   for k in range(3)], axis=1)
    ln = np.sqrt((vn * vn).sum(axis=1, keepdims=True))
    ln[ln == 0] = 1.0
    return vn / ln


def ellipsoid_proxy(mesh, seg=16, rings=10):
    """Low-poly ellipsoid fitted to a mesh's bounding box, with
    the mesh's mean colour/material/name.

    Render v5 LOD for the shadow-caster and reflection passes:
    the head alone is ~36k triangles and the hair ~10k, but a
    shadow silhouette and a rippled wet reflection only ever
    show their outline.  The proxy keeps that outline (bbox
    extents) at ~250 triangles.  Never used for the main
    render -- geometry proofs stay exact."""
    lo = mesh.verts.min(axis=0)
    hi = mesh.verts.max(axis=0)
    centre = (lo + hi) / 2.0
    radii = np.maximum((hi - lo) / 2.0, 1e-4)
    verts = []
    for r in range(rings + 1):
        phi = math.pi * r / rings          # pole to pole
        y = math.cos(phi)
        ring_r = math.sin(phi)
        for s in range(seg):
            theta = 2 * math.pi * s / seg
            verts.append(centre + radii * np.array(
                [ring_r * math.cos(theta), y,
                 ring_r * math.sin(theta)]))
    faces = []
    for r in range(rings):
        for s in range(seg):
            a = r * seg + s
            b = r * seg + (s + 1) % seg
            c = (r + 1) * seg + s
            d = (r + 1) * seg + (s + 1) % seg
            faces += [(a, c, b), (b, c, d)]
    colours = np.tile(mesh.colors.mean(axis=0), (len(verts), 1))
    return Mesh(np.array(verts), np.array(faces), colours,
                specular=mesh.specular, shininess=mesh.shininess,
                double_sided=True, name=mesh.name,
                alpha=float(mesh.alpha.max()))


# Precomputed shading constants (were rebuilt per mesh per frame).
_HALF_DIR = KEY_DIR + VIEW_DIR
_HALF_DIR = _HALF_DIR / np.linalg.norm(_HALF_DIR)
_KEY_COL = np.asarray(KEY_LIGHT, float) / 255.0
_RIM_COL = np.asarray(RIM_LIGHT, float) / 255.0
# v14 cinematic rig.  The v13 poster was washed flat: the old
# ambient term alone returned 38-47% of albedo on every surface
# regardless of orientation, the 0.45 wrap softened the key into
# a fill, and the rim (0.55 * fresnel^2.2) never survived the
# phone downscale -- coat, trousers and buildings all sat in
# the same blue-grey value band (v5/v8/v13 poster luminance
# percentiles are near-identical).  Now: ambient is a dim
# hemisphere term, the key is stronger and tighter, a cool
# fill sculpts only the shadow side, and both silhouettes get
# an edge light (cyan rim back-left, warm kiss key-side) so
# the figure separates from the street at 390px.
_FILL_DIR = np.array([-0.62, 0.10, 0.78], float)
_FILL_DIR /= np.linalg.norm(_FILL_DIR)
_FILL_COL = np.array([0.42, 0.62, 0.92])
_AMB_TERM = 0.135 + 0.40 * (np.asarray(AMBIENT, float) / 255.0)
_KEY_GAIN = 0.94
_FILL_GAIN = 0.25
_RIM_GAIN = 0.72
_EDGE_WARM = 0.24

# Per-material response, keyed by mesh-name class (geometry and
# albedo stay authored by the builders; only the light response
# differs).  wrap = diffuse wrap width (skin scatters widest,
# hair/cloth tightest), amb/key/rim/spec are gains on the rig,
# sheen = fresnel velvet/hair edge glow tinted by albedo.
_MATERIALS = {
    "generic": dict(wrap=0.30, amb=1.02, key=1.00, rim=1.00,
                    spec=1.00, sheen=0.00, fill=1.00),
    "skin":    dict(wrap=0.62, amb=1.30, key=0.96, rim=0.80,
                    spec=0.90, sheen=0.00, fill=1.15),
    "hair":    dict(wrap=0.16, amb=0.55, key=0.85, rim=1.90,
                    spec=2.30, sheen=0.55, fill=0.70),
    "cloth":   dict(wrap=0.34, amb=0.98, key=1.04, rim=1.30,
                    spec=1.00, sheen=0.40, fill=0.95),
    "paper":   dict(wrap=0.30, amb=0.95, key=0.74, rim=0.45,
                    spec=0.60, sheen=0.00, fill=0.80),
    "leather": dict(wrap=0.26, amb=0.75, key=1.00, rim=1.15,
                    spec=1.90, sheen=0.18, fill=0.85),
    "eye":     dict(wrap=0.45, amb=1.20, key=0.95, rim=0.55,
                    spec=1.50, sheen=0.00, fill=1.10),
}
_SKIN_PREFIXES = ("head", "neck", "grip-", "lid-", "lip-",
                  "inner-ear", "hand-", "palm-", "dorsal-",
                  "thenar", "hypothenar", "wrist", "finger",
                  "thumb", "knuckle", "webbing", "ankle",
                  "forearm", "ear-")
_CLOTH_PREFIXES = ("torso", "lapel", "scarf", "hat-", "thigh",
                   "trouser", "upper-arm", "shoulder-cap",
                   "sleeve-", "pelvis-", "pocket-flap",
                   "shirt-panel", "half-belt", "trapezius")


def material_for(name):
    """Light-response class for a mesh name (v14).  Unknown
    names (street, props, signs) stay generic."""
    n = (name or "").lower()
    if n.startswith("hair"):
        return "hair"
    if n.startswith(("eyeball", "iris", "pupil", "lash-",
                     "tear-line")):
        return "eye"
    if n.startswith(("envelope-prop", "pocket-square")):
        return "paper"
    if n.startswith("shoe"):
        return "leather"
    if n.startswith(_SKIN_PREFIXES):
        return "skin"
    if n.startswith(_CLOTH_PREFIXES):
        return "cloth"
    return "generic"


class LightRig:
    """Configurable lighting for a story/scene (production
    engine).  Defaults reproduce the v14-v16 Jazz rig exactly;
    a story overrides colours/directions/gains instead of the
    renderer hardcoding one scene's night.  Colours are 0..1
    RGB multipliers, directions need not be normalised."""

    def __init__(self, key_dir=(0.55, 0.62, 0.72),
                 key_col=None, key_gain=_KEY_GAIN,
                 rim_dir=(-0.78, 0.30, -0.55), rim_col=None,
                 rim_gain=_RIM_GAIN, edge_warm=_EDGE_WARM,
                 fill_dir=(-0.62, 0.10, 0.78),
                 fill_col=(0.42, 0.62, 0.92),
                 fill_gain=_FILL_GAIN, amb=None, exposure=1.20):
        def _unit(v):
            v = np.asarray(v, float)
            return v / max(np.linalg.norm(v), 1e-9)
        self.key_dir = _unit(key_dir)
        self.key_col = _KEY_COL.copy() if key_col is None \
            else np.asarray(key_col, float)
        self.key_gain = key_gain
        self.rim_dir = _unit(rim_dir)
        self.rim_col = _RIM_COL.copy() if rim_col is None \
            else np.asarray(rim_col, float)
        self.rim_gain = rim_gain
        self.edge_warm = edge_warm
        self.fill_dir = _unit(fill_dir)
        self.fill_col = np.asarray(fill_col, float)
        self.fill_gain = fill_gain
        self.amb = _AMB_TERM.copy() if amb is None \
            else np.asarray(amb, float)
        self.exposure = exposure
        half = self.key_dir + VIEW_DIR
        self.half_dir = half / np.linalg.norm(half)


def _shade_vertices(normals, albedo, specular, shininess,
                    mode="painterly", material="generic", rig=None):
    """Vectorised per-vertex shading (Gouraud).  `normals` and
    `albedo` are (N,3); returns (N,3) colour 0..255.
    rig=None is the legacy Jazz rig, byte-identical."""
    n = normals
    if rig is None:
        key_dir, key_col, key_gain = KEY_DIR, _KEY_COL, _KEY_GAIN
        rim_dir, rim_col, rim_gain = RIM_DIR, _RIM_COL, _RIM_GAIN
        edge_warm = _EDGE_WARM
        fill_dir, fill_col, fill_gain = _FILL_DIR, _FILL_COL, \
            _FILL_GAIN
        amb_term, half_dir, exposure = _AMB_TERM, _HALF_DIR, 1.20
    else:
        key_dir, key_col, key_gain = rig.key_dir, rig.key_col, \
            rig.key_gain
        rim_dir, rim_col, rim_gain = rig.rim_dir, rig.rim_col, \
            rig.rim_gain
        edge_warm = rig.edge_warm
        fill_dir, fill_col, fill_gain = rig.fill_dir, \
            rig.fill_col, rig.fill_gain
        amb_term, half_dir, exposure = rig.amb, rig.half_dir, \
            rig.exposure
    if mode == "normals":
        return np.clip((n * 0.5 + 0.5) * 255.0, 0, 255)
    ndkey = n @ key_dir
    key = np.clip(ndkey, 0.0, 1.0)
    if mode == "clay":
        # clay proof unchanged: same wrap as before v14
        wrap = np.clip((ndkey + 0.45) / 1.45, 0.0, 1.0) ** 1.6
        alb = np.broadcast_to(CLAY_ALBEDO, albedo.shape) / 255.0
        col = alb * (0.22 + 0.95 * wrap[:, None])
        col = col / (1.0 + 0.18 * col)
        return np.clip(col * 255.0, 0, 255)
    mat = _MATERIALS.get(material, _MATERIALS["generic"])
    w = mat["wrap"]
    wrap = np.clip((ndkey + w) / (1.0 + w), 0.0, 1.0) ** 1.35
    alb = albedo / 255.0
    # hemisphere ambient: sky-facing surfaces pick up the blue
    # night, undersides fall off -- form without a texture
    hemi = np.clip(0.85 + 0.32 * n[:, 1], 0.52, 1.18)
    col = alb * (amb_term[None, :] * mat["amb"]) \
        * hemi[:, None]
    col = col + alb * wrap[:, None] \
        * (key_col[None, :] * (key_gain * mat["key"]))
    # cool fill, gated to where the key is weak so it sculpts
    # the shadow side instead of flattening the lit side
    fill = np.clip(n @ fill_dir, 0.0, 1.0) ** 1.5 \
        * (1.0 - wrap) * (fill_gain * mat["fill"])
    col = col + alb * fill[:, None] * fill_col[None, :]
    if material == "skin":
        # terminator warmth: blood-scatter band where the key
        # rolls off, the cheap subsurface read at phone size
        band = 4.0 * wrap * (1.0 - wrap)
        col = col + alb * band[:, None] \
            * np.array([0.15, 0.03, 0.012])[None, :]
    fresnel = (1.0 - np.abs(n[:, 2])) ** 1.7  # VIEW_DIR is +z
    rim_facing = np.clip(n @ rim_dir, 0.0, 1.0) ** 1.3
    rim = rim_facing * fresnel * (rim_gain * mat["rim"])
    # rim tinted partly by albedo so red scarf / dark hair keep
    # their hue in the edge light instead of turning pure cyan
    col = col + rim[:, None] \
        * (rim_col[None, :] * 0.72 + alb * 0.38)
    # warm edge kiss on the key-side silhouette
    edge = np.clip(n[:, 0], 0.0, 1.0) * fresnel * edge_warm \
        * mat["rim"]
    col = col + edge[:, None] \
        * (key_col[None, :] * 0.55 + alb * 0.45)
    if mat["sheen"]:
        # velvet cloth / hair sheen: grazing-angle glow in the
        # material's own hue, lifts coat+scarf off the buildings
        sheen = fresnel ** 1.6 * mat["sheen"] * 0.42
        alb_norm = alb / np.maximum(
            alb.max(axis=1, keepdims=True), 1e-4)
        col = col + sheen[:, None] \
            * (alb_norm * 0.62 + rim_col[None, :] * 0.38) \
            * np.maximum(alb.max(axis=1, keepdims=True), 0.14)
    spec = np.clip(n @ half_dir, 0.0, 1.0) ** shininess \
        * specular * mat["spec"] * (0.25 + 0.75 * key)
    col = col + spec[:, None] * key_col[None, :]
    # exposure + filmic shoulder: highlights roll off (paper
    # envelope stops blowing to a white blob), shadows stay deep
    col = col * exposure
    col = col / (1.0 + 0.24 * col)
    return np.clip(col * 255.0, 0, 255)


# ---------------------------------------------------------- z-buffer

_C_LIB = None
_C_TRANS = None
_C_TRIED = False


def _load_c_rasterizer():
    """Compile rendering/_zbuffer.c once (cached next to the source,
    temp dir fallback) and return the ctypes function, or None."""
    global _C_LIB, _C_TRANS, _C_TRIED
    if _C_TRIED:
        return _C_LIB
    _C_TRIED = True
    if os.environ.get("XSX_NO_C"):
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(here, "_zbuffer.c")
    if not os.path.exists(src):
        return None
    candidates = [os.path.join(here, ".cache"),
                  os.path.join(tempfile.gettempdir(), "xsx_studio_cache")]
    for cache in candidates:
        try:
            os.makedirs(cache, exist_ok=True)
            so = os.path.join(cache, "_zbuffer.so")
            if (not os.path.exists(so)
                    or os.path.getmtime(so) < os.path.getmtime(src)):
                subprocess.run(
                    ["cc", "-O3", "-shared", "-fPIC",
                     "-ffp-contract=off", "-o", so, src,
                     "-lm"], check=True, capture_output=True, timeout=120)
            lib = ctypes.CDLL(so)
            lib.rasterize.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_int, ctypes.c_int]
            lib.rasterize.restype = None
            _C_LIB = lib.rasterize
            try:
                lib.rasterize_translucent.argtypes = [
                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                    ctypes.c_void_p, ctypes.c_void_p,
                    ctypes.c_int, ctypes.c_int]
                lib.rasterize_translucent.restype = None
                _C_TRANS = lib.rasterize_translucent
            except AttributeError:
                _C_TRANS = None  # older cached .so: NumPy pass
            return _C_LIB
        except Exception:
            continue
    return None


def _rasterize_numpy(xy, w, col, img, depth):
    """Identical depth test in pure numpy (fallback / reference).
    xy (N,3,2) float, w (N,3) inverse depth, col (N,3,3) 0..255,
    img (H,W,3) uint8 and depth (H,W) float32 modified in place.

    v6: float32 + C edge()/inv_area arithmetic mirrored exactly.
    The float64 version disagreed with C on silhouette pixels
    whose centre sits within float32 rounding of an edge
    (1 px, max diff 156, after the v6 eye/hair move)."""
    xy = xy.astype(np.float32)
    w = w.astype(np.float32)
    col = col.astype(np.float32)
    H, W = depth.shape
    centres_x = _pixel_centres(W)
    centres_y = _pixel_centres(H)
    for t in range(len(xy)):
        (x0, y0), (x1, y1), (x2, y2) = xy[t]
        area = (x2 - x0) * (y1 - y0) - (y2 - y0) * (x1 - x0)
        if abs(area) < 1e-9:
            continue
        inv_area = np.float32(1.0) / area
        minx = max(int(math.floor(min(x0, x1, x2))), 0)
        maxx = min(int(math.ceil(max(x0, x1, x2))), W - 1)
        miny = max(int(math.floor(min(y0, y1, y2))), 0)
        maxy = min(int(math.ceil(max(y0, y1, y2))), H - 1)
        if minx > maxx or miny > maxy:
            continue
        px = centres_x[minx:maxx + 1][None, :]
        py = centres_y[miny:maxy + 1][:, None]
        b0 = ((px - x1) * (y2 - y1)
              - (py - y1) * (x2 - x1)) * inv_area
        b1 = ((px - x2) * (y0 - y2)
              - (py - y2) * (x0 - x2)) * inv_area
        b2 = np.float32(1.0) - b0 - b1
        inside = (b0 >= 0) & (b1 >= 0) & (b2 >= 0)
        if not inside.any():
            continue
        iw = b0 * w[t, 0] + b1 * w[t, 1] + b2 * w[t, 2]
        sub_d = depth[miny:maxy + 1, minx:maxx + 1]
        win = inside & (iw > sub_d)
        if not win.any():
            continue
        sub_d[win] = iw[win]
        cw = (b0[..., None] * w[t, 0] * col[t, 0]
              + b1[..., None] * w[t, 1] * col[t, 1]
              + b2[..., None] * w[t, 2] * col[t, 2])
        rgb = cw * (np.float32(1.0) / iw)[..., None]
        sub_i = img[miny:maxy + 1, minx:maxx + 1]
        sub_i[win] = np.clip(rgb[win] + 0.5, 0, 255).astype(np.uint8)
    return img, depth


_CENTRE_CACHE = {}


def _pixel_centres(n):
    """Cached [0.5, 1.5, ...] float32 centres; slices are views,
    so the NumPy translucent pass stops allocating arange+0.5
    for every triangle."""
    if n not in _CENTRE_CACHE:
        _CENTRE_CACHE[n] = np.arange(n, dtype=np.float32) + 0.5
    return _CENTRE_CACHE[n]


def _rasterize_translucent_numpy(xy, w, col, alpha, img, depth):
    """Translucent pass, NumPy reference/fallback.  The C core
    mirrors this operation for operation; keep the two in sync.

    Triangles are sorted far-to-near (mean inverse depth ascending;
    smaller w = farther), depth-TESTED against the opaque buffer
    (iw > depth wins) but never write depth, so stacked steam /
    glow / pools accumulate.  Colour and alpha are interpolated
    perspective-correctly, then src-over blended:
        out = src * a + dst * (1 - a)."""
    if len(xy) == 0:
        return img
    xy = xy.astype(np.float32)
    w = w.astype(np.float32)
    col = col.astype(np.float32)
    alpha = alpha.astype(np.float32)
    order = np.argsort(w.mean(axis=1), kind="stable")
    H, W = depth.shape
    centres_x = _pixel_centres(W)
    centres_y = _pixel_centres(H)
    amax = alpha.max(axis=1)
    for t in order:
        if amax[t] <= 0.001:
            continue
        (x0, y0), (x1, y1), (x2, y2) = xy[t]
        if abs((x2 - x0) * (y1 - y0) - (y2 - y0) * (x1 - x0)) < 1e-9:
            continue
        minx = max(int(math.floor(min(x0, x1, x2))), 0)
        maxx = min(int(math.ceil(max(x0, x1, x2))), W - 1)
        miny = max(int(math.floor(min(y0, y1, y2))), 0)
        maxy = min(int(math.ceil(max(y0, y1, y2))), H - 1)
        if minx > maxx or miny > maxy:
            continue
        px = centres_x[minx:maxx + 1][None, :]
        py = centres_y[miny:maxy + 1][:, None]
        b0 = ((px - x1) * (y2 - y1) - (py - y1) * (x2 - x1)) / \
            ((x0 - x1) * (y2 - y1) - (y0 - y1) * (x2 - x1))
        b1 = ((px - x2) * (y0 - y2) - (py - y2) * (x0 - x2)) / \
            ((x1 - x2) * (y0 - y2) - (y1 - y2) * (x0 - x2))
        b2 = 1.0 - b0 - b1
        inside = (b0 >= 0) & (b1 >= 0) & (b2 >= 0)
        if not inside.any():
            continue
        # colour/alpha math only on inside pixels (1-D), not bbox;
        # `idx` tracks flat bbox indices through each filter so the
        # blend writes back to exactly the winning pixels
        idx = np.flatnonzero(inside)
        b0v, b1v, b2v = b0[inside], b1[inside], b2[inside]
        iw = b0v * w[t, 0] + b1v * w[t, 1] + b2v * w[t, 2]
        sub_d = depth[miny:maxy + 1, minx:maxx + 1]
        keep = iw > sub_d[inside]     # test only; no depth write
        if not keep.any():
            continue
        idx, iw = idx[keep], iw[keep]
        b0v, b1v, b2v = b0v[keep], b1v[keep], b2v[keep]
        inv = 1.0 / np.maximum(iw, 1e-12)
        a = (b0v * w[t, 0] * alpha[t, 0]
             + b1v * w[t, 1] * alpha[t, 1]
             + b2v * w[t, 2] * alpha[t, 2]) * inv
        keep = a > 0.001
        if not keep.any():
            continue
        idx, inv, a = idx[keep], inv[keep], a[keep]
        b0v, b1v, b2v = b0v[keep], b1v[keep], b2v[keep]
        src = (b0v[:, None] * w[t, 0] * col[t, 0]
               + b1v[:, None] * w[t, 1] * col[t, 1]
               + b2v[:, None] * w[t, 2] * col[t, 2]) * inv[:, None]
        bw = maxx - minx + 1
        rows, cols = miny + idx // bw, minx + idx % bw
        av = a[:, None]
        blended = src * av \
            + img[rows, cols].astype(np.float32) * (1 - av)
        img[rows, cols] = np.clip(blended + 0.5, 0, 255) \
            .astype(np.uint8)
    return img


def _rasterize_translucent(xy, w, col, alpha, img, depth):
    """Dispatch: C core when available (exact float32 mirror of
    the NumPy pass, ~20x faster on the street scene), else the
    NumPy reference.  Consulting _load_c_rasterizer() here means
    disabling the C opaque path (XSX_NO_C, tests) also disables
    the C translucent path, keeping path comparisons honest."""
    if len(xy) == 0:
        return img
    if (_load_c_rasterizer() is not None and _C_TRANS is not None
            and img.flags["C_CONTIGUOUS"]
            and depth.flags["C_CONTIGUOUS"]):
        xy32 = np.ascontiguousarray(xy, np.float32)
        w32 = np.ascontiguousarray(w, np.float32)
        col32 = np.ascontiguousarray(col, np.float32)
        a32 = np.ascontiguousarray(alpha, np.float32)
        order = np.ascontiguousarray(
            np.argsort(w32.mean(axis=1), kind="stable")
            .astype(np.int32))
        H, W = depth.shape
        _C_TRANS(xy32.ctypes.data, w32.ctypes.data,
                 col32.ctypes.data, a32.ctypes.data,
                 order.ctypes.data, len(xy32), img.ctypes.data,
                 depth.ctypes.data, W, H)
        return img
    return _rasterize_translucent_numpy(xy, w, col, alpha, img,
                                        depth)


def _rasterize(xy, w, col, img, depth):
    fn = _load_c_rasterizer()
    if fn is None:
        return _rasterize_numpy(xy, w, col, img, depth)
    xy32 = np.ascontiguousarray(xy, np.float32)
    w32 = np.ascontiguousarray(w, np.float32)
    col32 = np.ascontiguousarray(col, np.float32)
    H, W = depth.shape
    fn(xy32.ctypes.data, w32.ctypes.data, col32.ctypes.data,
       len(xy32), img.ctypes.data, depth.ctypes.data, W, H)
    return img, depth


def render_meshes(meshes, size, focal=None, center=(0.0, 0.0),
                  cam_dist=7.2, background=None, mode="painterly",
                  wireframe=False, wire_stride=2,
                  wire_color=(120, 220, 255, 90), return_depth=False,
                  light_rig=None):
    """Render meshes (already in world/head space) to an RGB image
    with a true per-pixel depth buffer.

    size (w,h); focal in px; center = world (x,y) at frame centre.
    Perspective: screen = c + f * (x-cx) / (cam_dist - z), and the
    depth buffer stores w = 1/(cam_dist - z) (larger = nearer).
    mode: "painterly" | "clay" | "normals" (see module docstring).
    wireframe overlays front-facing triangle edges (topology proof).
    return_depth returns (image, depth_w) instead of just image."""
    w_px, h_px = size
    if focal is None:
        focal = h_px * 2.05
    bg = background.copy() if background is not None else \
        Image.new("RGB", size, (10, 14, 24))
    img = np.array(bg.convert("RGB"), np.uint8)  # writable copy
    depth = np.zeros((h_px, w_px), np.float32)

    all_xy, all_w, all_col, wire_edges = [], [], [], []
    tr_xy, tr_w, tr_col, tr_alpha = [], [], [], []
    for mesh in meshes:
        v, f = mesh.verts, mesh.faces
        if len(f) == 0:
            continue
        vn = vertex_normals(v, f)
        if mesh.double_sided:
            flip = vn[:, 2] < 0
            vn = vn.copy()
            vn[flip] *= -1.0
        vcol = _shade_vertices(vn, mesh.colors, mesh.specular,
                               mesh.shininess, mode=mode,
                               material=material_for(mesh.name),
                               rig=light_rig)
        tris = v[f]
        gn = _cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        gl = np.sqrt((gn * gn).sum(axis=1))
        gl[gl == 0] = 1.0
        facing = gn[:, 2] / gl  # VIEW_DIR is +z
        keep = np.ones(len(f), bool) if mesh.double_sided \
            else facing > -0.02
        if not keep.any():
            continue
        f = f[keep]
        tris = tris[keep]
        denom = cam_dist - tris[:, :, 2]
        sx = w_px / 2.0 + focal * (tris[:, :, 0] - center[0]) / denom
        sy = h_px / 2.0 - focal * (tris[:, :, 1] - center[1]) / denom
        if mesh.translucent:
            tr_xy.append(np.stack([sx, sy], axis=2))
            tr_w.append(1.0 / denom)
            tr_col.append(vcol[f])
            tr_alpha.append(mesh.alpha[f])
        else:
            all_xy.append(np.stack([sx, sy], axis=2))
            all_w.append(1.0 / denom)
            all_col.append(vcol[f])
        if wireframe:
            xy = np.stack([sx, sy], axis=2)[::wire_stride]
            dmean = tris[::wire_stride, :, 2].mean(axis=1)
            for tri, dm in zip(xy.tolist(), dmean.tolist()):
                for a, b in ((0, 1), (1, 2), (2, 0)):
                    wire_edges.append((dm, tri[a], tri[b]))

    if all_xy:
        xy = np.concatenate(all_xy)
        wgt = np.concatenate(all_w)
        col = np.concatenate(all_col)
        # cheap frustum reject; depth test handles all occlusion,
        # so triangle order no longer matters (that is the point)
        m = 80
        vis = ~((xy[:, :, 0].max(axis=1) < -m)
                | (xy[:, :, 0].min(axis=1) > w_px + m)
                | (xy[:, :, 1].max(axis=1) < -m)
                | (xy[:, :, 1].min(axis=1) > h_px + m))
        _rasterize(xy[vis], wgt[vis], col[vis], img, depth)

    if tr_xy:
        xy = np.concatenate(tr_xy)
        wgt = np.concatenate(tr_w)
        col = np.concatenate(tr_col)
        alp = np.concatenate(tr_alpha)
        m = 80
        vis = ~((xy[:, :, 0].max(axis=1) < -m)
                | (xy[:, :, 0].min(axis=1) > w_px + m)
                | (xy[:, :, 1].max(axis=1) < -m)
                | (xy[:, :, 1].min(axis=1) > h_px + m))
        _rasterize_translucent(xy[vis], wgt[vis], col[vis],
                               alp[vis], img, depth)

    out = Image.fromarray(img)
    if wireframe and wire_edges:
        overlay = Image.new("RGBA", size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        for _, a, b in sorted(wire_edges, key=lambda e: e[0]):
            d.line([a[0], a[1], b[0], b[1]], fill=wire_color, width=1)
        out = Image.alpha_composite(out.convert("RGBA"),
                                    overlay).convert("RGB")
    if return_depth:
        return out, depth
    return out


def reconstruct_world(depth_w, focal, center=(0.0, 0.0),
                      cam_dist=7.2):
    """World position of every pixel from the depth buffer.

    render_meshes projects screen = c + f*(p-c)/(cam_dist-z) and
    stores w = 1/(cam_dist-z); inverting both gives the exact
    world point the winning fragment came from (pixel centres).
    Returns (world (H,W,3) float32, valid (H,W) bool); background
    pixels (w == 0) are invalid and their world values are 0.
    This is the shared input for the v4 shadow-map and planar
    reflection passes -- no extra geometry pass needed."""
    w = np.asarray(depth_w, np.float32)
    h_px, w_px = w.shape
    valid = w > 0
    dist = np.where(valid, 1.0 / np.maximum(w, 1e-9), 0.0)
    xs = (np.arange(w_px, dtype=np.float32) + 0.5 - w_px / 2.0) \
        / float(focal)
    ys = (np.arange(h_px, dtype=np.float32) + 0.5 - h_px / 2.0) \
        / float(focal)
    world = np.empty((h_px, w_px, 3), np.float32)
    world[..., 0] = center[0] + xs[None, :] * dist
    world[..., 1] = center[1] - ys[:, None] * dist
    world[..., 2] = cam_dist - dist
    world[~valid] = 0.0
    return world, valid


_FINISH_CACHE = {}


def painterly_finish(img, grain=5.0, vignette=0.34, seed=7):
    """Subtle print finish over the mesh render: static grain and
    vignette, matching the v6 pipeline without hiding the geometry.
    Grain/vignette fields are cached per size so video frames stay
    cheap and the grain does not boil between frames."""
    w, h = img.size
    key = (w, h, grain, vignette, seed)
    if key not in _FINISH_CACHE:
        rng = np.random.default_rng(seed)
        noise = rng.normal(0.0, grain, (h, w, 1)).astype(np.float32)
        yy, xx = np.mgrid[0:h, 0:w]
        d = np.sqrt(((xx - w / 2) / (w * 0.72)) ** 2 +
                    ((yy - h / 2) / (h * 0.72)) ** 2)
        mult = (1.0 - vignette *
                np.clip(d - 0.55, 0, 1) ** 2)[:, :, None].astype(np.float32)
        _FINISH_CACHE[key] = (noise, mult)
    noise, mult = _FINISH_CACHE[key]
    a = (np.asarray(img).astype(np.float32) + noise) * mult
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
