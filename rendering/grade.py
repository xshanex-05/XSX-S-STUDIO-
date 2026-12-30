"""H4 final grade: neon bloom, split-tone, contact shadow.
Render v4 adds the planar wet-ground reflection.

Post passes only -- geometry/anatomy must already read in clay
(H2 rule).  Deterministic: no per-frame random grain, bloom is a
pure function of the frame, so video does not boil.

Planar reflection (opt-in): reflectors (character + neon) are
mirrored across the ground plane y=0, winding flipped, and
re-rendered from the SAME camera -- by the planar-reflection
identity that image is exactly what a mirror floor would show.
apply_wet_reflection() composites it only onto pixels whose
reconstructed world y is the ground plane, with ripple distortion,
a vertical wet smear, Schlick fresnel (grazing angles reflect
more), a procedural wetness mask so dry asphalt stays matte, and
distance fade.  The authored streak/pool geometry stays as
breakup on top; it is no longer the only reflection.

Render v5: reflection coverage expands beyond character/neon to
buildings, shopfronts, lit windows, train body, lamps and props
(scene.street3d.reflection_source_meshes /
scene.props.prop_reflection_meshes, diffuse sources gain-scaled
so the street does not become a flipped city), so the wetness
mask gets patchier (dry asphalt drier, hero puddle wetter),
fresnel steepens and the alpha cap drops.  The composite runs
in the C post core sampling the mirrored render at native
resolution (v4 upscaled it full-frame first); dense reflectors
cast ellipsoid LOD proxies and sub-pixel detail is culled.
Bloom blurs at half resolution.

Render v6: the ripple/wetness fields are no longer two sine
waves / a sine product (visible period ~1.4 world units, wet
patches on a checkerboard grid).  Both are now hash-based
value-noise fBm sampled in world space (ripple_wetness_fields
below; the C core mirrors the tables and integer hash exactly):
3 anisotropic octaves with irrational frequency ratios, rotated
upper octaves and per-octave drift velocities, so the wobble
shimmers aperiodically with no tiling period, while the
wetness mask stays anchored to the street (puddles do not
swim) and gates the ripple amplitude (puddles ripple, damp
asphalt barely moves).

Render v8 (part B): phone-size readability + post cost.  The
v7 reflection change was subtle at 390px: strength up a touch
and the wetness mask contrast steepened (dry asphalt drier,
puddles/hero wetter) so the reflection reads as bright wet
patches against matte street instead of a uniform lift; the
fBm fields themselves are unchanged (no periodic pattern
reintroduced).  Bloom/split-tone run with fewer full-frame
temporaries, and the C composite skips the ripple fBm on
pixels whose wetness/fresnel/fade already cap alpha below
visibility.

Render v9 (part B): phone contrast without a uniform lift.
The v8 gain was still subtle at 390px (mean on/off street
diff 4.52/255).  Three selective changes: a highlight gain
on the reflected colour (bright neon/lamp reflections pop,
dark building reflections barely move -- a rough wet surface
keeps specular highlights brighter than the diffuse mirror
image), a sharper smear core (more weight on the undistorted
tap, less in the tail, so streak cores survive the phone
downscale), and fresnel exponent 2.4 -> 2.25 (steep-angle
hero/near ground reflects a little more; grazing far street
barely changes).  The NumPy fallback now rounds like the C
core instead of truncating (it darkened every composited
pixel by ~0.5 level, inflating its own contrast metric).
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageFilter

from rendering.mesh_renderer import (Mesh, ellipsoid_proxy,
                                     render_meshes)
from rendering.post_core import load_post_core

# Wet-reflection defaults, named for proof/tests.  Coverage
# expanded in v5, so the mask must do more of the work: dry
# asphalt drier, hero puddle wetter.  v8 steepens that
# contrast again for phone size (v7 values in comments):
# strength/cap up where the mask is wet, base down where dry.
WET_STRENGTH = 0.90        # v7 0.88, v5 0.88, v4 0.95
WET_BASE = 0.29            # v7 0.34, v4 0.50
WET_NOISE = 0.56           # v7 0.46, v4 0.42
WET_HERO = 0.44            # v7 0.38, v4 0.32
WET_ALPHA_CAP = 0.79       # v7 0.80, v4 0.92
WET_FRESNEL_BASE = 0.06    # was 0.08
WET_FRESNEL_EXP = 2.25     # v8 2.4, was 2.0 before that
WET_FADE_START = 11.0      # was 13.0
WET_FADE_RATE = 0.07       # was 0.055
WET_DISTORTION = 1.9       # was 2.4 (building edges squiggled)
# v9 highlight-selective reflection gain: reflected colour is
# scaled by 1 + WET_HIGHLIGHT * lum^2 (lum in [0,1]), so a
# 200-lum neon reflection gains ~43% before alpha while a
# 60-lum building reflection gains ~4%.  0 disables (v8).
WET_HIGHLIGHT = 0.65
# v9 vertical wet smear: sharper core than v8
# (offsets 0/3/7/13, weights .45/.27/.18/.10 at 1920 height)
# so streak cores survive the 390px phone downscale; the
# tail still stretches the reflection toward the camera.
WET_SMEAR_OFFSETS = (0.0, 2.5, 6.0, 11.0)
WET_SMEAR_WEIGHTS = (0.56, 0.25, 0.13, 0.06)
# Reflector LOD/cull in apply_wet_reflection.
REFLECT_PROXY_TRIS = 1200
REFLECT_MIN_PX = 7.0       # at reflection resolution


def neon_bloom(img, threshold=148.0, radius=11, strength=0.48):
    """Screen-blend a blurred copy of only the bright (neon/lamp)
    pixels back over the frame.  Dark coat/skin stays untouched.

    v5: the blur runs at half resolution (radius 14 at full res
    is already a soft glow; half-res + bilinear upscale is
    visually identical and ~4x cheaper on the blur, the pass's
    main cost)."""
    a = np.asarray(img).astype(np.float32)
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    # v8: in-place mask/bright (was 3 full-frame temporaries)
    lum -= threshold
    lum /= max(255.0 - threshold, 1.0)
    np.clip(lum, 0, 1, out=lum)
    bright = Image.fromarray(
        np.clip(a * lum[..., None], 0, 255).astype(np.uint8))
    w_px, h_px = bright.size
    if min(w_px, h_px) >= 256 and radius >= 4:
        small = bright.resize((w_px // 2, h_px // 2),
                              Image.BILINEAR)
        glow_img = small.filter(
            ImageFilter.GaussianBlur(radius / 2.0)).resize(
                (w_px, h_px), Image.BILINEAR)
    else:
        glow_img = bright.filter(ImageFilter.GaussianBlur(radius))
    glow = np.asarray(glow_img).astype(np.float32)
    glow *= strength / 255.0
    np.clip(glow, 0, 1, out=glow)
    # screen blend in place: out = a + (255-a)*glow
    glow *= 255.0 - a
    a += glow
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def split_tone(img, shadow=(0.87, 0.99, 1.15),
               highlight=(1.11, 1.0, 0.85), saturation=1.12,
               lift=1.2, contrast=0.40):
    """Noir split-tone: cool teal shadows, warm amber highlights,
    saturation, near-true blacks (wet-night print look).

    v14: the old grade had NO contrast curve and lifted blacks
    by 4 -- half the washed-flat poster was this pass undoing
    the renderer's modelling.  A smoothstep S-curve (mix
    `contrast`) deepens shadows and separates highlights while
    midtones stay put; saturation rises so the red scarf and
    cyan neon read at phone size instead of greying out."""
    # v5: in-place ops; v8: per-channel tint applied from the
    # (H,W) luminance ramp instead of materialising an (H,W,3)
    # tint array -- same math, one less full-frame temporary.
    a = np.asarray(img).astype(np.float32)
    a /= 255.0
    if contrast:
        s = a * a * (3.0 - 2.0 * a)      # smoothstep S-curve
        a += (s - a) * contrast
        np.clip(a, 0, 1, out=a)
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    a -= lum[..., None]
    a *= saturation
    a += lum[..., None]
    ramp = lum * 1.6
    np.clip(ramp, 0, 1, out=ramp)
    scale = (1.0 - lift / 255.0) * 255.0
    for c in range(3):
        tint_c = ramp * (highlight[c] - shadow[c]) + shadow[c]
        a[..., c] *= tint_c
    a *= scale
    a += lift
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def final_grade(img, bloom=True):
    if bloom:
        img = neon_bloom(img)
    return split_tone(img)


def _shadow_ellipse(cx, cz, rx, rz, alpha, y, color, name,
                    angle_deg=0.0, seg=28):
    """Soft dark ground ellipse: per-vertex ALPHA falls centre
    -> 0 at the rim (scene v3; v2 baked colour toward an assumed
    ground tone, which greyed over bright light pools instead of
    darkening them).  Optional rotation for projected shadows."""
    rings = [(0.34, 1.0), (0.55, 0.82), (0.78, 0.52), (1.0, 0.0)]
    dark = np.asarray(color, float)
    ca, sa = math.cos(math.radians(angle_deg)), \
        math.sin(math.radians(angle_deg))
    verts, colors, alphas = [(cx, y, cz)], [dark], [alpha]
    for scale, k in rings:
        for j in range(seg):
            a = 2 * math.pi * j / seg
            lx, lz = rx * scale * math.sin(a), \
                rz * scale * math.cos(a)
            verts.append((cx + lx * ca - lz * sa, y,
                          cz + lx * sa + lz * ca))
            colors.append(dark)
            alphas.append(alpha * k)
    faces = []
    for j in range(seg):  # centre fan to innermost ring
        faces.append((0, 1 + (j + 1) % seg, 1 + j))
    for r in range(len(rings) - 1):
        b0 = 1 + r * seg
        b1 = 1 + (r + 1) * seg
        for j in range(seg):
            j2 = (j + 1) % seg
            faces += [(b0 + j, b1 + j2, b1 + j),
                      (b0 + j, b0 + j2, b1 + j2)]
    return Mesh(np.array(verts, float), np.array(faces),
                np.clip(np.array(colors, float), 0, 255),
                specular=0.05, shininess=10, double_sided=True,
                name=name, alpha=np.array(alphas))


def contact_shadow_mesh(x=0.0, z=0.0, rx=0.74, rz=0.48,
                        color=(3, 5, 10), name="contact-shadow",
                        alpha=0.80):
    """Soft-edged dark ellipse on the ground under a character:
    alpha-blended rings, so feet plant instead of floating and
    the blob darkens whatever pool/streak is beneath it.  Pass
    the character's current (x, z) each frame and it follows."""
    return _shadow_ellipse(x, z, rx, rz, alpha, 0.006, color, name)


def projected_shadow_mesh(x=0.0, z=0.0, height=3.4,
                          color=(6, 8, 14), name="projected-shadow",
                          alpha=0.34, light_from=(0.55, 0.72)):
    """Dynamic-ish cast shadow: an elongated soft ellipse thrown
    away from the key light (upper-right-front by default, the
    renderer rig), offset and stretched by character height.
    Not a shadow map -- a projected blob that follows (x, z) --
    but it grounds the figure directionally where the contact
    blob alone reads as a stain."""
    lx, lz = light_from
    norm = math.hypot(lx, lz) or 1.0
    # shadow falls opposite the light's horizontal direction
    dx, dz = -lx / norm, -lz / norm
    throw = height * 0.42
    cx, cz = x + dx * throw * 0.55, z + dz * throw * 0.55
    angle = math.degrees(math.atan2(dx, dz))
    return _shadow_ellipse(cx, cz, 0.52, 0.55 + throw * 0.62,
                           alpha, 0.005, color, name,
                           angle_deg=angle)


def character_shadow_meshes(x=0.0, z=0.0, height=3.4,
                            strength=1.0):
    """[projected cast shadow, contact blob] for a character at
    (x, z) -- the pair scene callers should add each frame.
    `strength` scales both alphas (e.g. fade during a jump)."""
    # v14: tighter, darker core -- at phone size the old blob
    # read as a grey stain and the feet still floated over the
    # bright wet reflection
    return [projected_shadow_mesh(x, z, height=height,
                                  alpha=0.52 * strength),
            contact_shadow_mesh(x, z, alpha=0.82 * strength)]


# ------------------------------------------- v4 planar reflection

def mirror_meshes(meshes, ground_y=0.0):
    """Reflect meshes across the horizontal plane y=ground_y:
    y -> 2*ground_y - y and triangle winding reversed so front
    faces stay front (normals are recomputed by the renderer
    from the mirrored geometry).  Colours/alpha/material carry
    over unchanged."""
    out = []
    for m in meshes:
        verts = m.verts.copy()
        verts[:, 1] = 2.0 * ground_y - verts[:, 1]
        out.append(Mesh(verts, m.faces[:, ::-1], m.colors,
                        specular=m.specular, shininess=m.shininess,
                        double_sided=m.double_sided,
                        name=m.name + "-reflection",
                        alpha=m.alpha))
    return out


def _bilinear(img_arr, xs, ys):
    """Bilinear gather with edge clipping; xs/ys float arrays in
    pixel-centre coordinates.  Works for (H,W) and (H,W,3)."""
    h, w = img_arr.shape[:2]
    x0 = np.floor(xs).astype(np.int32)
    y0 = np.floor(ys).astype(np.int32)
    fx = (xs - x0).astype(np.float32)
    fy = (ys - y0).astype(np.float32)
    x0c, x1c = np.clip(x0, 0, w - 1), np.clip(x0 + 1, 0, w - 1)
    y0c, y1c = np.clip(y0, 0, h - 1), np.clip(y0 + 1, 0, h - 1)
    if img_arr.ndim == 3:
        fx, fy = fx[:, None], fy[:, None]
    top = img_arr[y0c, x0c] * (1 - fx) + img_arr[y0c, x1c] * fx
    bot = img_arr[y1c, x0c] * (1 - fx) + img_arr[y1c, x1c] * fx
    return top * (1 - fy) + bot * fy


# ------------------------------------- v6 ripple / wetness fields
#
# Hash value-noise fBm in world space, replacing the v5 sine
# ripple (sin(wz*9+..)+0.6*sin(wz*23-..), autocorrelation 0.87
# at lag 1.37 units) and sine-product wetness (checkerboard
# patches).  The C core (rendering/_post.c) carries the SAME
# octave tables, integer hash and operation order; keep them in
# sync -- test_reflection_v6 asserts field-level agreement via
# the composite, test_render_v5 the pixel agreement.
#
# Octave: (freq_x, freq_z, cos, sin, off_x, off_z, vel_x, vel_z,
# weight).  Frequencies are anisotropic (finer across depth than
# across the street, so reflection streaks wobble as they run
# toward the camera) with irrational ratios between octaves;
# upper octaves are rotated so no lattice axis survives; drift
# velocities differ per octave in direction and speed, so the
# field morphs instead of translating rigidly (frame-to-frame
# correlation 0.996 at 30fps, ~0.5 after 1s, gone by 2s).
_RIPPLE_OCTAVES = (
    (0.85, 2.10, 1.0, 0.0, 0.0, 0.0, 0.05, 0.22, 0.55),
    (1.83, 4.37, 0.825336, 0.564642, 13.7, 7.3, -0.09, 0.34,
     0.30),
    (3.91, 8.93, 0.362358, -0.932039, 41.3, 19.9, 0.16, -0.52,
     0.15),
)
# Wetness: same construction at puddle scale, zero drift -- the
# mask is anchored to the asphalt, only the ripple moves.
_WET_OCTAVES = (
    (0.42, 0.55, 1.0, 0.0, 3.1, 9.4, 0.0, 0.0, 0.55),
    (0.91, 1.13, 0.825336, 0.564642, 17.9, 5.2, 0.0, 0.0, 0.30),
    (1.97, 2.31, 0.362358, -0.932039, 29.3, 43.7, 0.0, 0.0,
     0.15),
)
_RIPPLE_DX_SEED = 11
_RIPPLE_DY_SEED = 733
_WET_SEED = 3911
# fBm sd is ~0.29 (weights sum to 1, quintic interpolation
# shrinks the uniform lattice values); scales chosen so the
# displacement distribution matches v5 (dx sd 0.83, p99 |dx|
# 1.58, in distortion units) once the wetness gain below is
# applied, instead of getting stronger or calmer overall.
_RIPPLE_DX_SCALE = 2.8
_RIPPLE_DY_SCALE = 1.0     # v5 dy was a fixed 0.33*dx
_WET_CENTER = 0.53         # shaped wet01: mean ~0.52, sd ~0.31
_WET_CONTRAST = 1.5        # (v5 sine noise: mean 0.50, sd 0.25)
_RIPPLE_GAIN_DRY = 0.70    # gain = dry + wet01 * span
_RIPPLE_GAIN_SPAN = 0.45


def _hash_value(ix, iz, seed_mix):
    """Integer lattice hash -> float32 in [-1, 1).  ix/iz are
    uint32 bit patterns of the signed lattice coords; uint32
    wrap arithmetic is identical in NumPy and C and the top
    24 bits convert exactly, so both paths get the same
    lattice values bit for bit."""
    h = (ix * np.uint32(374761393)
         + iz * np.uint32(668265263)
         + np.uint32(seed_mix))
    h = (h ^ (h >> 13)) * np.uint32(1274126177)
    h ^= h >> 16
    return (h >> 8).astype(np.float32) \
        * np.float32(2.0 / 16777216.0) - 1.0


def _value_noise(x, z, seed):
    """Quintic-interpolated value noise in [-1, 1): C2 across
    lattice cells, so no grid creases at any octave."""
    seed_mix = (seed * 2246822519) & 0xFFFFFFFF
    floor_x = np.floor(x)
    floor_z = np.floor(z)
    ix = floor_x.astype(np.int32).astype(np.uint32)
    iz = floor_z.astype(np.int32).astype(np.uint32)
    fx = x - floor_x
    fz = z - floor_z
    ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    uz = fz * fz * fz * (fz * (fz * 6.0 - 15.0) + 10.0)
    a = _hash_value(ix, iz, seed_mix)
    b = _hash_value(ix + 1, iz, seed_mix)
    c = _hash_value(ix, iz + 1, seed_mix)
    d = _hash_value(ix + 1, iz + 1, seed_mix)
    top = a + (b - a) * ux
    bot = c + (d - c) * ux
    return top + (bot - top) * uz


def _fbm(wx, wz, octaves, seed, time):
    total = np.zeros_like(wx)
    for i, (fx, fz, co, si, ox, oz, vx, vz, weight) \
            in enumerate(octaves):
        px = wx * fx + ox + time * (vx * fx)
        pz = wz * fz + oz + time * (vz * fz)
        total += weight * _value_noise(px * co - pz * si,
                                       px * si + pz * co,
                                       seed + 101 * i)
    return total


def ripple_wetness_fields(wx, wz, time=0.0):
    """(dx, dy, wet01) at world (wx, wz): ripple displacement
    in distortion units (caller multiplies by distortion *
    px_scale) and the shaped wetness mask in [0, 1].

    dx/dy are independent fields (v5 dy was 0.33*dx, so every
    wobble slid along one diagonal); both are scaled by a
    wetness gain so puddles ripple at full strength and damp
    asphalt barely moves.  wet01 itself is time-invariant."""
    wx = np.asarray(wx, np.float32)
    wz = np.asarray(wz, np.float32)
    wet01 = np.clip(_WET_CENTER + _WET_CONTRAST
                    * _fbm(wx, wz, _WET_OCTAVES, _WET_SEED, 0.0),
                    0.0, 1.0)
    gain = _RIPPLE_GAIN_DRY + _RIPPLE_GAIN_SPAN * wet01
    dx = _RIPPLE_DX_SCALE * gain \
        * _fbm(wx, wz, _RIPPLE_OCTAVES, _RIPPLE_DX_SEED, time)
    dy = _RIPPLE_DY_SCALE * gain \
        * _fbm(wx, wz, _RIPPLE_OCTAVES, _RIPPLE_DY_SEED, time)
    return dx, dy, wet01


def apply_planar_reflection(img, depth_w, refl_img, refl_depth,
                            focal, center=(0.0, 0.0),
                            cam_dist=12.5, time=0.0,
                            strength=WET_STRENGTH,
                            ground_y=0.0, ground_tol=0.055,
                            distortion=WET_DISTORTION,
                            wet_base=WET_BASE, wet_noise=WET_NOISE,
                            wet_hero=WET_HERO,
                            alpha_cap=WET_ALPHA_CAP,
                            fresnel_base=WET_FRESNEL_BASE,
                            fresnel_exp=WET_FRESNEL_EXP,
                            fade_start=WET_FADE_START,
                            fade_rate=WET_FADE_RATE,
                            highlight=WET_HIGHLIGHT,
                            _smear=None,
                            _force_numpy=False):
    """Composite a mirrored-scene render onto the wet ground.

    img/depth_w: main render pair; refl_img/refl_depth: the
    mirror_meshes() render from the identical camera (see
    apply_wet_reflection for the one-call version).  Only pixels
    whose reconstructed world position lies on the ground plane
    (pools/dashes/crosswalk at y~0.01 included, sidewalk tops at
    y=0.09 excluded) receive reflection.

    v5: C post core when available, sampling the mirrored
    render bilinearly at its native resolution; the NumPy
    fallback is the identical math.  v6: ripple/wetness are
    value-noise fBm fields (ripple_wetness_fields), not sines.
    v9: highlight gain + sharper smear core (see module
    docstring); `_smear=(offsets, weights)` overrides the
    smear taps (proof isolation renders)."""
    if strength <= 0:
        return img.copy()
    smear_offsets, smear_weights = _smear or (
        WET_SMEAR_OFFSETS, WET_SMEAR_WEIGHTS)
    depth = np.ascontiguousarray(depth_w, np.float32)
    lib = None if _force_numpy else load_post_core()
    if lib is not None:
        a = np.array(img.convert("RGB"), np.uint8)  # writable
        h_px, w_px = depth.shape
        rimg = np.ascontiguousarray(
            np.asarray(refl_img.convert("RGB")), np.uint8)
        rdepth = np.ascontiguousarray(refl_depth, np.float32)
        rh, rw = rdepth.shape
        params = np.array([
            focal, center[0], center[1], cam_dist, time, strength,
            ground_y, ground_tol, distortion, wet_base, wet_noise,
            wet_hero, alpha_cap, fresnel_base, fresnel_exp,
            fade_start, fade_rate, highlight,
            *smear_offsets, *smear_weights], np.float32)
        lib.xsx_planar_reflection(
            a.ctypes.data, depth.ctypes.data, w_px, h_px,
            rimg.ctypes.data, rdepth.ctypes.data, rw, rh,
            params.ctypes.data)
        return Image.fromarray(a)

    a = np.asarray(img).astype(np.float32)
    h_px, w_px = a.shape[:2]
    # ground mask from the y row only, then world x/z for ground
    # pixels alone (full-frame reconstruction was the composite's
    # main cost at 1080x1920)
    valid = depth > 0
    dist_full = np.where(valid, 1.0 / np.maximum(depth, 1e-9), 0.0)
    row_k = (np.arange(h_px, dtype=np.float32) + 0.5
             - h_px / 2.0) / float(focal)
    world_y = center[1] - row_k[:, None] * dist_full
    ground = valid & (np.abs(world_y - ground_y) < ground_tol)
    if not ground.any():
        return Image.fromarray(
            np.clip(np.floor(a + 0.5), 0, 255).astype(np.uint8))
    refl = np.asarray(refl_img).astype(np.float32)
    rh, rw = refl.shape[:2]
    refl_valid = (np.asarray(refl_depth) > 0).astype(np.float32)

    ys, xs = np.nonzero(ground)
    gdist = dist_full[ys, xs]
    # float32 world coords, matching the C core's arithmetic
    wx = (center[0] + (xs + 0.5 - w_px / 2.0) / float(focal)
          * gdist).astype(np.float32)
    wz = (cam_dist - gdist).astype(np.float32)
    # v6 ripple distortion: value-noise fBm in world space, so
    # the wobble is anchored to the street, not the screen, and
    # has no period to spot (see ripple_wetness_fields)
    px_scale = w_px / 1080.0
    dx_f, dy_f, wet01 = ripple_wetness_fields(wx, wz, time)
    dx = distortion * px_scale * dx_f
    dy = distortion * px_scale * dy_f
    # vertical wet smear: taps stretched toward the camera,
    # sampled in the reflection render's own pixel grid
    # (v9 sharper core: WET_SMEAR_* above)
    smear = np.array(smear_offsets, np.float32) \
        * (h_px / 1920.0)
    weights = np.array(smear_weights, np.float32)
    col_sum = np.zeros((len(xs), 3), np.float32)
    w_sum = np.zeros(len(xs), np.float32)
    sx = (xs + dx + 0.5) * rw / w_px - 0.5
    for off, wt in zip(smear, weights):
        sy = (ys + dy + off + 0.5) * rh / h_px - 0.5
        m = _bilinear(refl_valid, sx, sy) * wt
        col_sum += _bilinear(refl, sx, sy) * m[:, None]
        w_sum += m
    refl_col = col_sum / np.maximum(w_sum, 1e-6)[:, None]
    # wet reflection is dimmer and cooler than the source
    refl_col *= np.array([0.88, 0.94, 1.02], np.float32)
    if highlight:
        # v9 highlight-selective gain (see WET_HIGHLIGHT):
        # bright sources pop, dark reflections stay put
        lum = (refl_col @ np.array([0.299, 0.587, 0.114],
                                   np.float32)) / 255.0
        refl_col *= (1.0 + highlight * lum * lum)[:, None]

    # Schlick-style fresnel from the true view angle at each
    # ground px (exponent 2.25: at this camera height the
    # textbook cube makes the hero reflection vanish)
    vy = world_y[ys, xs] - center[1]
    cos_i = np.abs(vy) / np.maximum(
        np.sqrt((wx - center[0]) ** 2 + vy ** 2
                + (wz - cam_dist) ** 2), 1e-6)
    fresnel = fresnel_base + (1.0 - fresnel_base) \
        * (1.0 - cos_i) ** fresnel_exp
    # procedural wetness: fBm patches (wet01 above), wetter
    # around the hero mark
    hero = np.exp(-((wx / 1.9) ** 2 + ((wz - 0.4) / 2.6) ** 2))
    wet = np.clip(wet_base + wet_noise * wet01 + wet_hero * hero,
                  0.0, 1.0)
    fade = np.exp(-np.maximum(gdist - fade_start, 0.0) * fade_rate)
    alpha = np.clip(strength * fresnel * wet * fade * w_sum,
                    0.0, alpha_cap)
    a[ys, xs] = refl_col * alpha[:, None] \
        + a[ys, xs] * (1.0 - alpha[:, None])
    # v9: round like the C core (+0.5 then truncate); the old
    # plain truncation darkened every composited pixel ~0.5
    # level and broke C/NumPy parity
    return Image.fromarray(
        np.clip(np.floor(a + 0.5), 0, 255).astype(np.uint8))


def prepare_reflectors(reflectors, size, focal, center=(0.0, 0.0),
                       cam_dist=12.5, ground_y=0.0,
                       proxy_tris=REFLECT_PROXY_TRIS,
                       min_px=REFLECT_MIN_PX):
    """LOD/cull reflector meshes for the mirrored render (v5).

    The reflection is rippled, smeared and rendered at ~0.35
    scale, so: meshes denser than proxy_tris reflect as bbox
    ellipsoids (head/hair), meshes projecting smaller than
    min_px at reflection resolution are dropped unless bright
    (buttons/lashes/finger detail; lamp flames and headlights
    stay), and meshes whose mirrored bbox projects entirely
    off-frame are dropped.  Returns the kept meshes (unmirrored;
    mirror_meshes is applied by the caller)."""
    w_px, h_px = size
    kept = []
    for mesh in reflectors:
        if len(mesh.faces) == 0:
            continue
        lo = mesh.verts.min(axis=0)
        hi = mesh.verts.max(axis=0)
        # mirrored bbox corners projected to reflection pixels
        corners = np.array([[x, 2.0 * ground_y - y, z]
                            for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1])
                            for z in (lo[2], hi[2])], float)
        denom = cam_dist - corners[:, 2]
        if (denom <= 0.5).all():
            continue
        denom = np.maximum(denom, 0.5)
        sx = w_px / 2.0 + focal * (corners[:, 0] - center[0]) / denom
        sy = h_px / 2.0 - focal * (corners[:, 1] - center[1]) / denom
        margin = 24.0
        if (sx.max() < -margin or sx.min() > w_px + margin
                or sy.max() < -margin or sy.min() > h_px + margin):
            continue
        screen = max(sx.max() - sx.min(), sy.max() - sy.min())
        # bright = emissive source (flame/headlight); per-channel
        # max because box shading darkens the mean of lit faces
        bright = float(mesh.colors.max(axis=0).mean()) > 165.0
        if min_px and screen < min_px and not bright:
            continue
        if proxy_tris and len(mesh.faces) > proxy_tris:
            mesh = ellipsoid_proxy(mesh)
        kept.append(mesh)
    return kept


def apply_wet_reflection(img, depth_w, reflectors, focal,
                         center=(0.0, 0.0), cam_dist=12.5,
                         time=0.0, strength=WET_STRENGTH,
                         scale=0.5, ground_y=0.0,
                         distortion=WET_DISTORTION, **wet_kwargs):
    """One-call planar reflection: mirror `reflectors` (character
    + neon + buildings/shopfronts/train/props in world space),
    re-render from the same camera at `scale` resolution (the
    ripple/smear hides the upscale; scale=1.0 for a proof),
    composite onto the ground.  Call BEFORE apply_shadow_map/
    apply_fog/final_grade so the shadow darkens the reflection
    and fog/grade unify both.  Extra wet_kwargs pass through to
    apply_planar_reflection (wet_base, fresnel_exp, ...)."""
    w_px, h_px = img.size
    rw, rh = max(int(w_px * scale), 8), max(int(h_px * scale), 8)
    prepared = prepare_reflectors(
        reflectors, (rw, rh), focal * scale, center=center,
        cam_dist=cam_dist, ground_y=ground_y)
    refl_img, refl_depth = render_meshes(
        mirror_meshes(prepared, ground_y), (rw, rh),
        focal=focal * scale, center=center, cam_dist=cam_dist,
        background=Image.new("RGB", (rw, rh), (0, 0, 0)),
        return_depth=True)
    return apply_planar_reflection(
        img, depth_w, refl_img, refl_depth, focal, center=center,
        cam_dist=cam_dist, time=time, strength=strength,
        ground_y=ground_y, distortion=distortion, **wet_kwargs)
