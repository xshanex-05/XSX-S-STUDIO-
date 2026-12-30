"""Phase 7: procedural 3D head -- reusable engine core (XSX Studio v7).

ENGINE LAYER (character-agnostic): nothing in this module knows
about any story, episode or named character.  A character is a
`CharacterParams` + `WardrobeParams` (see presets/ for examples);
the same mesh builder, expression rig and viseme rig serve every
future character.  The detective is only one preset.

Geometry (v7.1 topology decision): the ring/loops head surface is
sufficient for broad form (skull, cheek, jaw) and broad morphs, but
NOT for eyelid folds, lip roll or nostril rims -- those need local
topology.  So: horizontal profile rings are swept with a front-
concentrated angular warp (denser columns across the face, sparser
at the back) and feature-clustered rows (92 base rows + 58 rows
clustered at brow/eye/nose-tip/nose-base/lip/chin bands = 150
sampled rows; v7 was 92 + 46 uniform feature rows = 138), sculpted
by an analytic feature-displacement field (brow ridge, deep eye
sockets with orbital rims, cheekbones, nose bridge/tip/wings/
nostrils, nasolabial folds, chin pad).  Eyes, eyelids (spherical
patches that travel over the eyeball), lips (tube geometry with
its own loops), ears, hair cap, fedora, scarf and coat bust are
separate local procedural meshes in head space, so one
yaw/pitch/roll transform moves all.  Local patches deform with
their own falloffs instead of stretching ring rows.

Rig: `FaceState` carries expression + viseme weights; morphs are
region-weighted vertex displacements (brow, cheek, mouth corners,
lips, jaw rotation about the jaw pivot) plus lid/blink and gaze.
Expressions: determined/angry/grief/smile/tired (+neutral).
Visemes: A E I O U MBP closed (+rest), composable with expressions.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from rendering.mesh_renderer import Mesh, rotation_matrix

# ---------------------------------------------------------------- params


@dataclass
class CharacterParams:
    """Every proportion/colour a new character needs.  Defaults are
    a neutral adult; presets override.  Units: head height ~2.1
    (crown y=1.08 .. chin y=-0.96), eye line y=0, front is +z."""
    name: str = "neutral"
    head_width: float = 1.0        # overall x scale
    head_length: float = 1.0       # overall y scale (long face > 1)
    cranium: float = 1.0           # skull width/depth above brow
    forehead_slope: float = 0.0    # + slopes forehead back
    brow_ridge: float = 1.0
    cheek_width: float = 1.0
    jaw_width: float = 1.0
    chin_width: float = 1.0
    chin_projection: float = 1.0
    eye_spacing: float = 0.32      # |x| of eyeball centres
    eye_size: float = 0.115        # eyeball radius
    eye_y: float = 0.0
    nose_length: float = 1.0       # scales nose vertical extent
    nose_width: float = 1.0
    nose_projection: float = 1.0
    mouth_width: float = 0.27      # half-width to corners
    mouth_y: float = -0.635
    lip_fullness: float = 1.0
    ear_size: float = 1.0
    neck_width: float = 1.0
    neck_length: float = 1.0
    hairline: float = 0.66         # front hairline y
    hair_volume: float = 1.0
    brow_thickness: float = 1.0
    skin: tuple = (201, 141, 99)
    lip_color: tuple = (150, 78, 64)
    hair_color: tuple = (34, 25, 21)
    brow_color: tuple = (28, 20, 16)
    iris_color: tuple = (96, 58, 30)
    stubble: float = 0.35          # 0 clean .. 1 heavy jaw tint


@dataclass
class WardrobeParams:
    """Wardrobe is data, not story: any character can wear any kit."""
    hat: bool = True
    hat_color: tuple = (43, 55, 76)
    hat_band: tuple = (140, 28, 42)
    hat_tilt_pitch: float = -5.0   # degrees, brim down in front
    hat_tilt_roll: float = 4.0
    hat_height: float = 0.0        # y offset of the whole hat
    scarf: bool = True
    scarf_color: tuple = (196, 36, 48)
    coat: bool = True
    coat_color: tuple = (38, 56, 80)
    shirt_color: tuple = (196, 188, 172)


@dataclass
class FaceState:
    """Rig controls.  All weights 0..1 unless noted; expressions and
    visemes compose (a smile can speak an 'A')."""
    brow_raise: float = 0.0
    brow_inner_raise: float = 0.0   # grief / worry
    brow_lower: float = 0.0         # anger / determination
    lid_open: float = 1.0           # 1 open .. 0 shut (blink drives)
    cheek_raise: float = 0.0
    smile: float = 0.0
    frown: float = 0.0
    jaw_drop: float = 0.0
    mouth_open: float = 0.0         # cavity + teeth reveal
    lip_round: float = 0.0          # O / U protrusion + narrowing
    lip_wide: float = 0.0           # E / I stretch
    lip_press: float = 0.0          # M / B / P closure
    nose_wrinkle: float = 0.0
    gaze_x: float = 0.0             # -1..1
    gaze_y: float = 0.0             # -1 down .. 1 up

    def blended(self, other: "FaceState", t: float) -> "FaceState":
        return FaceState(**{
            k: getattr(self, k) + (getattr(other, k) - getattr(self, k)) * t
            for k in self.__dataclass_fields__})


EXPRESSIONS = {
    "neutral": FaceState(),
    "determined": FaceState(brow_lower=0.45, lid_open=0.88,
                            lip_press=0.25, cheek_raise=0.15),
    "angry": FaceState(brow_lower=1.0, lid_open=0.72, nose_wrinkle=0.7,
                       lip_press=0.55, frown=0.35),
    "grief": FaceState(brow_inner_raise=1.0, lid_open=0.8, frown=0.8,
                       jaw_drop=0.12, mouth_open=0.10),
    "smile": FaceState(smile=1.0, cheek_raise=0.85, lid_open=0.82,
                       brow_raise=0.25),
    "tired": FaceState(lid_open=0.45, brow_raise=0.3, frown=0.25,
                       jaw_drop=0.08),
    "surprised": FaceState(brow_raise=1.0, lid_open=1.0, jaw_drop=0.45,
                           mouth_open=0.5),
}

# Viseme targets: jaw/lip shapes for dialogue lip-sync.  A dialogue
# track is a timed list of (time, viseme) blended through these.
VISEMES = {
    "rest": FaceState(),
    "closed": FaceState(lip_press=0.7),
    "MBP": FaceState(lip_press=1.0),
    "A": FaceState(jaw_drop=0.85, mouth_open=0.9, lip_wide=0.25),
    "E": FaceState(jaw_drop=0.35, mouth_open=0.4, lip_wide=0.9,
                   cheek_raise=0.3),
    "I": FaceState(jaw_drop=0.22, mouth_open=0.25, lip_wide=1.0,
                   cheek_raise=0.4),
    "O": FaceState(jaw_drop=0.62, mouth_open=0.85, lip_round=0.95),
    "U": FaceState(jaw_drop=0.22, mouth_open=0.42, lip_round=1.25),
    "FV": FaceState(jaw_drop=0.18, mouth_open=0.2, lip_press=0.45,
                    frown=0.2),
}


def compose(expression="neutral", viseme="rest", expr_w=1.0, vis_w=1.0,
            blink=0.0, gaze=(0.0, 0.0)):
    """Expression base + viseme mouth override, blink and gaze.
    Mouth/jaw fields take the viseme when vis_w > 0 so speech reads
    over the held expression."""
    e = EXPRESSIONS[expression]
    v = VISEMES[viseme]
    mouth_fields = ("jaw_drop", "mouth_open", "lip_round", "lip_wide",
                    "lip_press")
    out = {}
    for k in FaceState.__dataclass_fields__:
        ev = getattr(e, k) * expr_w if k != "lid_open" else \
            1.0 - (1.0 - e.lid_open) * expr_w
        if k in mouth_fields:
            out[k] = ev + (getattr(v, k) - ev) * vis_w
        elif k in ("cheek_raise", "frown", "nose_wrinkle"):
            out[k] = max(ev, getattr(v, k) * vis_w)
        else:
            out[k] = ev
    out["lid_open"] = out["lid_open"] * (1.0 - blink)
    out["gaze_x"], out["gaze_y"] = gaze
    return FaceState(**out)

# ---------------------------------------------------------------- helpers


def _gauss(x, sigma):
    return np.exp(-0.5 * (x / sigma) ** 2)


def _gauss2(x, y, sx, sy):
    return np.exp(-0.5 * ((x / sx) ** 2 + (y / sy) ** 2))


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _interp_profile(y, ctrl):
    """ctrl: list of (y, w, front, back, zc) descending y.  Returns
    interpolated arrays for y (array)."""
    ys = np.array([c[0] for c in ctrl])
    out = []
    for k in range(1, 5):
        vals = np.array([c[k] for c in ctrl])
        out.append(np.interp(y, ys[::-1], vals[::-1]))
    return out  # w, front, back, zc


# Base head profile rings: y, half-width, front depth, back depth, zc.
# v7.3: no abrupt width/depth steps (the -0.24 -> -0.38 cheek drop
# and the -0.86 -> -1.05 chin drop printed as horizontal shelves);
# chin stays wider, neck is thicker and its front/back depth grows
# toward the trapezius so profile reads jaw -> short neck -> slope,
# not chin -> long column.
# v7: chin ring raised -0.96 -> -0.905 (lower third was the long
# third: wing->chin 0.577 vs hairline->brow 0.436 in v6).
# v8: chin -> -0.85 with hairline 0.60->0.66 and nose_length
# 0.78->0.68: thirds 0.416/0.547/0.542 -> 0.476/0.523/0.511
# (spread 0.131 -> 0.047, total hairline->chin unchanged 1.51).
CHIN_Y = -0.85
# v14 major redesign: premium stylised proportions.  The v13
# silhouette was a narrow egg (cheek 1.38 wide, jaw 1.04, chin
# 0.87) that no surface detail could save at phone size.  The
# whole lower face is now carried wide and squared: cheek and
# jaw widths nearly match, the chin is a broad mental plane,
# and the cranium is fuller so hair sits as a mass, not a cap
# on an oval.  Front depths flatten slightly mid-face so the
# cheek/jaw planes (feature field) read as planes, not bulges.
_PROFILE = [
    (1.10, 0.04, 0.04, 0.04, -0.06),
    (1.04, 0.41, 0.38, 0.45, -0.06),
    (0.94, 0.61, 0.57, 0.67, -0.07),
    (0.80, 0.705, 0.665, 0.755, -0.07),
    (0.64, 0.74, 0.705, 0.79, -0.06),
    (0.46, 0.74, 0.72, 0.79, -0.05),
    (0.30, 0.725, 0.735, 0.78, -0.04),
    (0.18, 0.71, 0.74, 0.76, -0.03),
    (0.05, 0.695, 0.71, 0.74, -0.02),
    # v15: mid/low cheek pulled in (puffy-cheek fix) -- the v14
    # widths carried the cheek apple down to the mouth line as
    # one oval.  Cranium, jaw angle (-0.70) and chin unchanged,
    # so identity/squared jaw stay; the taper cheek->jaw is now
    # a plane change, not a balloon.
    (-0.10, 0.685, 0.685, 0.73, -0.01),
    (-0.24, 0.68, 0.665, 0.71, 0.00),
    (-0.38, 0.635, 0.635, 0.68, 0.00),
    (-0.50, 0.60, 0.615, 0.645, 0.00),
    (-0.62, 0.575, 0.61, 0.605, 0.01),
    (-0.70, 0.57, 0.615, 0.565, 0.01),
    (-0.78, 0.545, 0.605, 0.515, 0.01),
    (CHIN_Y, 0.495, 0.565, 0.455, 0.00),
    (-1.00, 0.435, 0.48, 0.405, -0.02),
    (-1.10, 0.355, 0.36, 0.36, -0.04),
    (-1.30, 0.365, 0.37, 0.39, -0.05),
    (-1.48, 0.395, 0.40, 0.43, -0.05),
    (-1.62, 0.425, 0.43, 0.46, -0.05),
]


_PROFILE_CACHE: dict = {}


def _profile_at(y, p: CharacterParams):
    # v6 speed: hair/lip/brow call this scalar ~1100x per frame;
    # cache size-1 lookups by (params, rounded y).  Callers only
    # read w[0]/front[0]/..., never mutate the returned arrays.
    _key = None
    _ya = np.asarray(y, float)
    if _ya.size == 1:
        _key = (p.head_width, p.cranium, p.cheek_width, p.jaw_width,
                p.chin_width, p.chin_projection, p.neck_width,
                p.forehead_slope, round(float(_ya.ravel()[0]), 4))
        _hit = _PROFILE_CACHE.get(_key)
        if _hit is not None:
            return _hit
    w, front, back, zc = _interp_profile(_ya, _PROFILE)
    # regional proportion scaling (character parameterisation)
    cran = _smoothstep((y - 0.18) / 0.35)
    w = w * (1 + (p.cranium - 1) * cran)
    front = front * (1 + (p.cranium - 1) * 0.7 * cran)
    back = back * (1 + (p.cranium - 1) * cran)
    cheek = _gauss(y + 0.24, 0.22)
    w = w * (1 + (p.cheek_width - 1) * cheek)
    jaw = _gauss(y + 0.75, 0.24)
    w = w * (1 + (p.jaw_width - 1) * jaw)
    chin = _gauss(y - CHIN_Y, 0.13)   # v8: follows CHIN_Y
    w = w * (1 + (p.chin_width - 1) * chin)
    front = front + (p.chin_projection - 1) * 0.10 * chin
    neck = _smoothstep((-1.02 - y) / 0.18)
    w = w * (1 + (p.neck_width - 1) * neck)
    # forehead slope: front of skull recedes as y rises
    front = front - p.forehead_slope * np.clip(y - 0.25, 0, None) * 0.35
    out = (w * p.head_width, front, back, zc)
    if _key is not None:
        if len(_PROFILE_CACHE) > 8192:
            _PROFILE_CACHE.clear()
        _PROFILE_CACHE[_key] = out
    return out


def _nose_amp(y, p: CharacterParams):
    """Nose projection profile along y (bridge -> tip -> base).
    v7.1: concave bridge (low at the radix, rising late), rounded
    tip plateau instead of a point, supratip dip, then a steep
    underside drop to the base so profile reads as a nose with an
    underside, not a wedge."""
    yy = -0.10 + (y + 0.10) / max(p.nose_length, 0.2)  # stretch about bridge
    # H2 revision (GPTWeb): the profile still read triangular --
    # dorsum rose almost linearly to one narrow peak, then dropped
    # steeply.  Now: concave radix, dorsum curvature concentrated
    # in the upper third then flattening, a WIDE tip plateau
    # (four samples within 0.008 of peak over dy=0.15, so the tip
    # is a rounded volume with a supratip break, not a point),
    # and a two-stage underside (infratip shelf, then columella
    # return) instead of one steep wedge face.  Peak projection
    # is slightly lower; identity/proportions unchanged.
    # v8: v7 dorsum rose near-linearly radix->tip (the wedge
    # side).  Mid-dorsum lowered so the bridge is concave up
    # top and only turns convex into the tip (supratip break),
    # tip plateau widened, underside made explicitly two-stage:
    # infratip shelf held to -0.44, then a steeper columella
    # return.  Peak projection unchanged.
    ctrl_y = [0.26, 0.17, 0.08, -0.01, -0.10, -0.18, -0.25, -0.31,
              -0.36, -0.41, -0.44, -0.48, -0.53, -0.58]
    # v9: supratip sample lowered (0.148 -> 0.144, a real break
    # before the tip) and the peak flattened (0.152/0.151/0.150
    # -> 0.150/0.150/0.149): the v8 centreline still peaked at
    # one sample, which read as a point in profile.  The twin
    # tip-defining domes in _feature_displacement now carry the
    # projection, as cartilage does.
    # v14: peak eased -- defined straight dorsum, not a beak/ball
    ctrl_a = [0.002, 0.008, 0.020, 0.042, 0.068, 0.096, 0.120, 0.136,
              0.141, 0.141, 0.140, 0.120, 0.066, 0.012]
    return np.interp(yy, ctrl_y[::-1], ctrl_a[::-1]) * p.nose_projection


def _feature_displacement(x, y, front_w, p: CharacterParams):
    """Sculpting field: returns (dx, dz) for front-hemisphere verts.
    This is where a ring surface becomes a face."""
    ax = np.abs(x)
    dz = np.zeros_like(x)
    dx = np.zeros_like(x)
    # forehead planes (v7.3): two frontal eminences, a flatter
    # centre panel and temple hollows, so the forehead is sculpted
    # form instead of one smooth plane
    dz += 0.020 * _gauss2(ax - 0.31, y - 0.52, 0.20, 0.17)
    dz -= 0.012 * _gauss2(x, y - 0.47, 0.17, 0.20)
    dz -= 0.026 * _gauss2(ax - 0.60, y - 0.36, 0.13, 0.19)
    dx -= np.sign(x) * 0.018 * _gauss2(ax - 0.62, y - 0.34, 0.11, 0.20)
    dz += 0.014 * _gauss2(ax - 0.42, y - 0.30, 0.22, 0.10)  # supraorbital shelf
    # brow ridge + glabella dip (v4: two supraorbital peaks over
    # each eye with a flatter centre, a real glabella hollow and
    # faint vertical frown grooves, so the ridge is bone form
    # with a plane break under it, not one smooth sausage)
    dz += p.brow_ridge * 0.058 * _gauss(y - 0.160, 0.080) * \
        (0.45 + 0.55 * _gauss(ax - p.eye_spacing * 0.90, 0.24))
    dz += p.brow_ridge * 0.024 * _gauss2(ax - p.eye_spacing * 0.90, y - 0.170,
                                         0.14, 0.055)   # supraorbital peak
    dz -= 0.020 * _gauss2(ax - p.eye_spacing * 0.90, y - 0.095, 0.17, 0.045) \
        # under-brow shelf break into the socket
    dz -= 0.022 * _gauss2(x, y - 0.13, 0.09, 0.09)
    dz -= 0.005 * _gauss2(ax - 0.045, y - 0.16, 0.020, 0.075)  # frown grooves
    dz += 0.012 * _gauss2(x, y - 0.20, 0.055, 0.060)   # glabella pad
    # eye sockets (v7.1: deeper/wider bowl + raised orbital rim so
    # the eyeball sits IN the head; medial wall + tear-trough)
    for s in (-1, 1):
        ex = x - s * p.eye_spacing * 0.90
        ey = y - p.eye_y
        # v14: socket sized for the larger eye, shallower bowl
        dz -= 0.088 * _gauss2(ex, ey, 0.215, 0.145)
        ring = np.hypot(ex / 0.265, ey / 0.185)
        dz += 0.036 * _gauss(ring - 1.0, 0.30) * _smoothstep((ey + 0.22) / 0.18)
        dz += 0.028 * _gauss2(ex, y + 0.180, 0.19, 0.055)  # infraorbital rim
        dz -= 0.016 * _gauss2(ax - 0.155, y + 0.14, 0.07, 0.09)  # tear trough
    # nose (v7.3): narrow dorsum with carved side planes, a tip
    # BALL (compact volume, not a ridge point), alar wings that
    # wrap and curl under, deep nostril wells, narrow columella
    # H2 revision: dorsum widens more toward the tip (broader,
    # rounder tip volume front-on and in profile, less point)
    # v9: lobule widened (0.080 -> 0.115) so the tip is a broad
    # volume the domes sit on, not a narrow ridge ending in a point
    # v11: that overshot into bulbous (lobule width 0.175 at
    # centre-0.02, flank nearly as proud as the domes).  Growth
    # eased 0.115 -> 0.096: the dorsum keeps its width, the
    # lobule narrows around the domes.
    # v14: dorsum/lobule ~30% narrower -- the v13 nose base was
    # nearly mouth-wide and read as a bulb at phone size
    sigma = (0.034 + 0.050 * _smoothstep((0.08 - y) / 0.42)) * p.nose_width
    dz += _nose_amp(y, p) * _gauss(x, sigma)
    # dorsal side planes: carve either side of the bridge so the
    # dorsum reads narrow front-on instead of a wide wedge
    # (v5 deeper + a second lower facet: the nose side plane must
    # break from the cheek at 390px, not melt into it)
    # v13: side planes carved a touch deeper/narrower -- front-on
    # the dorsum still melted into the cheek as one wide wedge
    dz -= 0.034 * _gauss2(ax - 0.096 * p.nose_width, y + 0.10,
                          0.038, 0.21)
    dz -= 0.020 * _gauss2(ax - 0.134 * p.nose_width, y + 0.27,
                          0.034, 0.13)
    tip_y = -0.10 - 0.245 * p.nose_length
    # tip ball: wider and taller (sy 0.13) at lower amplitude --
    # volume spread over the plateau, not a spike on top of it
    # v9: wider still (sx 0.140 -> 0.165) and flatter (0.014 ->
    # 0.010): measured v8 tip row peaked at centre (z 0.853 vs
    # 0.829 at |x|=0.05), a point; the ball now only supports
    # the two domes below.
    # v10: ball flatter still (0.010 -> 0.007) -- it was still
    # lifting the midline above the domes.
    # v11: ball narrower too (sx 0.180 -> 0.132, amp 0.007 ->
    # 0.005): a 0.36-wide support mound is most of the bulbous
    # read; the lobule should be the domes plus alar wings.
    dz += 0.005 * p.nose_projection * _gauss2(x, y - tip_y, 0.098, 0.118)
    # v4 tip defining points: two small domes either side of a
    # faint centre facet, so the tip catches two highlights like
    # real cartilage instead of one smooth ball
    # v9: domes are the projection now -- bigger (amp 0.011 ->
    # 0.024, sx 0.045 -> 0.065, sy 0.055 -> 0.065), set a touch
    # wider apart, with a deeper/wider centre facet between
    # them, so the most-forward points are the pair (the TDPs),
    # not the midline.
    # v10: measured v9 centre 0.8453 still beat the TDP row
    # 0.8303 by 0.0151, so the centreline was the highest point
    # and front-on read as one centre highlight.  Anatomy: the
    # two lower-lateral-cartilage domes ARE the most-forward
    # points, with a shallow facet between them.  Domes raised
    # (amp 0.030 -> 0.060) and narrowed (sx 0.065 -> 0.055,
    # sy 0.065 -> 0.058) so they carry the projection without
    # widening the lobule into a ball; centre facet deepened
    # and narrowed (0.022/0.040 -> 0.033/0.032) so it cuts the
    # midline only.  Left dome a touch prouder (real TDPs are
    # unequal).  Centre projection is kept, not lowered away.
    # v11: v10 margin was a coin flip (centre-TDP -0.0007, one
    # vertex row from centreline-highest again) and the domes
    # were wide enough to merge into the ball.  Domes taller
    # and tighter (amp 0.060 -> 0.074, sx 0.055 -> 0.047,
    # sy 0.058 -> 0.052), centre facet deeper/narrower
    # (0.033/0.032 -> 0.041/0.027), plus a shallow supra-alar
    # pinch either side of the lobule so its silhouette steps
    # in before the alar wing instead of swelling through it.
    _dome_asym = 1.0 + 0.06 * _smoothstep((-x - 0.01) / 0.05)
    dz += 0.062 * p.nose_projection * _dome_asym * _gauss2(
        ax - 0.046 * p.nose_width, y - tip_y - 0.012, 0.038, 0.052)
    dz -= 0.032 * _gauss2(x, y - tip_y - 0.020, 0.022, 0.048)
    dz -= 0.012 * _gauss2(ax - 0.100 * p.nose_width, y - tip_y,
                          0.028, 0.068)
    # v8: supratip/infratip breaks deepened -- with the concave
    # dorsum they are what stop the profile reading as a wedge
    dz -= 0.018 * _gauss2(x, y - tip_y - 0.105, 0.100, 0.050)  # supratip dip
    dz -= 0.014 * _gauss2(x, y - tip_y + 0.090, 0.090, 0.045)  # infratip break
    wing_y = tip_y - 0.072
    # v13: wing volume eased and tightened, alar groove deepened/
    # narrowed -- the v12 wing swelled through the groove into
    # the cheek, so front-on the nose base was one bulbous blob
    # with no step where wing ends and cheek begins
    dz += 0.048 * _gauss2(ax - 0.108 * p.nose_width, y - wing_y,
                          0.044, 0.054)           # alar wing volume
    dz += 0.024 * _gauss2(ax - 0.119 * p.nose_width, y - wing_y + 0.052,
                          0.035, 0.034)           # wing curl-under rim
    dz -= 0.044 * _gauss2(ax - 0.059 * p.nose_width, y - wing_y - 0.050,
                          0.036, 0.032)           # nostril wells (deep)
    dz += 0.036 * _gauss2(x, y - wing_y - 0.042, 0.026, 0.050)  # columella
    dz -= 0.042 * _gauss2(ax - 0.152 * p.nose_width, y - wing_y + 0.012,
                          0.028, 0.068)           # alar groove
    dz += 0.016 * _gauss2(ax - 0.066 * p.nose_width, y - wing_y - 0.088,
                          0.042, 0.026)
    # philtrum: two columns + centre groove above upper lip
    # (v4 stronger: it must read at closeup, it anchors the mouth)
    phil_y = p.mouth_y + 0.105
    dz += 0.017 * _gauss2(ax - 0.047, y - phil_y, 0.024, 0.058)
    dz -= 0.015 * _gauss2(x, y - phil_y, 0.022, 0.058)
    # cheekbone plane (v7.3: wider, higher, less bulge -- the v7.1
    # ball + deep hollow printed a horizontal shelf in profile)
    # v14: cheekbone is a high wide plane, hollow under it is a
    # real plane break, masseter/jaw below -- three stacked
    # planes readable at 390px instead of one puffy oval
    # v15: cheekbone is a high, lateral, FLAT plane (was a broad
    # round apple at 0.545/-0.195 pushing +z and +x -- the puff).
    # Malar front flattened, hollow deeper/wider and pulled in,
    # plus a diagonal buccal carve so cheek -> hollow -> jaw is
    # three planes with a diagonal break, readable at 390px.
    cheek = _gauss2(ax - 0.56, y + 0.16, 0.16, 0.095)
    dz += 0.034 * cheek
    dx += np.sign(x) * 0.034 * cheek
    dz += 0.006 * _gauss2(ax - 0.38, y + 0.27, 0.17, 0.11)   # malar plane
    dz -= 0.065 * _gauss2(ax - 0.50, y + 0.48, 0.16, 0.13)   # hollow
    dx -= np.sign(x) * 0.024 * _gauss2(ax - 0.52, y + 0.48, 0.15, 0.13)
    dz -= 0.020 * _gauss2(ax - 0.30, y + 0.46, 0.13, 0.10)   # medial hollow
    for s in (-1, 1):   # diagonal buccal plane break
        ax_, ay = s * 0.55, -0.34
        bx, by = s * 0.34, -0.60
        vx, vy = bx - ax_, by - ay
        t = np.clip(((x - ax_) * vx + (y - ay) * vy)
                    / (vx * vx + vy * vy), 0, 1)
        dist = np.hypot(x - (ax_ + t * vx), y - (ay + t * vy))
        dz -= 0.010 * _gauss(dist, 0.095) * np.sin(t * math.pi) ** 0.5
        dx -= np.sign(x) * 0.006 * _gauss(dist, 0.095) \
            * np.sin(t * math.pi) ** 0.5
    # v4 zygomatic arch: a ridge running cheekbone -> ear with a
    # hollow under it.  This is the plane break that stops the
    # cheek reading as one oval balloon in three-quarter.
    for s in (-1, 1):
        ax_, ay = s * 0.56, -0.20
        bx, by = s * 0.68, -0.10
        vx, vy = bx - ax_, by - ay
        t = np.clip(((x - ax_) * vx + (y - ay) * vy) / (vx * vx + vy * vy),
                    0, 1)
        dist = np.hypot(x - (ax_ + t * vx), y - (ay + t * vy))
        arch = _gauss(dist, 0.055) * np.sin(np.clip(t, 0, 1) * math.pi) ** 0.5
        dz += 0.020 * arch
        dx += np.sign(x) * 0.020 * arch
        dz -= 0.030 * _gauss(dist - 0.11, 0.050) * \
            _smoothstep((-0.16 - y) / 0.10)      # hollow under arch
    # masseter / jaw body volume (v5 stronger: it is the lower
    # plane the cheek hollow breaks against)
    # v15: masseter front bulge eased (it stacked on the cheek
    # apple); jaw-angle flare below keeps the squared corner
    dz += 0.026 * _gauss2(ax - 0.54, y + 0.66, 0.15, 0.16)
    dx += np.sign(x) * 0.042 * _gauss2(ax - 0.565, y + 0.70, 0.13, 0.17)
    # nasolabial folds: distance to segment wing -> mouth corner
    for s in (-1, 1):
        ax_, ay = s * 0.145, -0.36
        bx, by = s * (p.mouth_width * 0.92 + 0.03), p.mouth_y + 0.02
        vx, vy = bx - ax_, by - ay
        t = np.clip(((x - ax_) * vx + (y - ay) * vy) / (vx * vx + vy * vy),
                    0, 1)
        dist = np.hypot(x - (ax_ + t * vx), y - (ay + t * vy))
        dz -= 0.015 * _gauss(dist, 0.038) * np.sin(t * math.pi) ** 0.5
    # mouth bed + chin.  v7.3: bed is recessed further (lips are
    # thinner and sit IN the bed, not proud of a wall), groove is
    # the mouth line the lip tubes close over.
    mw = p.mouth_width * 0.92   # v14: narrower mouth (was moustache-wide)
    my = p.mouth_y
    dz += 0.014 * _gauss(y - (my + 0.052), 0.052) * _gauss(x, mw * 0.70)
    dz -= 0.042 * _gauss(y - my, 0.026) * _gauss(x, mw * 0.82)
    dz += 0.018 * _gauss(y - (my - 0.062), 0.058) * _gauss(x, mw * 0.60)
    dz -= 0.038 * _gauss(y - (my - 0.145), 0.038) * _gauss(x, 0.22)
    # v14 chin: broad squared mental plane balancing the nose
    dz += 0.072 * _gauss2(x, y + 0.79, 0.245, 0.095)
    dz += 0.030 * _gauss2(ax - 0.195, y + 0.815, 0.12, 0.09)
    # jawline ridge: distance to segment jaw-angle -> chin, pushed
    # out/down so the jaw underside is a plane break, not a cone
    for s in (-1, 1):
        ax_, ay = s * 0.565, -0.685
        bx, by = s * 0.20, -0.84
        vx, vy = bx - ax_, by - ay
        t = np.clip(((x - ax_) * vx + (y - ay) * vy) / (vx * vx + vy * vy),
                    0, 1)
        dist = np.hypot(x - (ax_ + t * vx), y - (ay + t * vy))
        ridge = _gauss(dist, 0.070) * (0.35 + 0.65 * np.sin(
            np.clip(t, 0, 1) * math.pi) ** 0.6)
        dz += 0.038 * ridge
        dx += np.sign(x) * 0.036 * ridge
    # neck front form: throat hollow under the jaw, faint
    # sternocleidomastoid ridges, small Adam's apple -- the neck
    # stops being a smooth column in profile/front
    dz -= 0.030 * _gauss2(x, y + 1.13, 0.20, 0.085)
    dz += 0.016 * _gauss2(ax - 0.17, y + 1.30, 0.075, 0.20)
    dz += 0.013 * _gauss2(x, y + 1.24, 0.055, 0.045)
    # jaw angle flare (gonial corner: the widest, squarest point
    # of the lower face, slightly everted)
    dx += np.sign(x) * 0.062 * _gauss2(ax - 0.575, y + 0.72, 0.11, 0.15)
    dz += 0.024 * _gauss2(ax - 0.575, y + 0.72, 0.12, 0.16)
    # v4 jaw underside plane: below the jawline ridge the surface
    # turns under (in + back), so front view gets a shadow plane
    # under the jaw instead of the oval tapering smoothly to chin
    under = _smoothstep((-0.755 - y) / 0.16) * _gauss(ax - 0.34, 0.24) \
        * _smoothstep((y + 1.04) / 0.14)
    dz -= 0.042 * under
    dx -= np.sign(x) * 0.028 * under
    # chin front flattening: a broad, near-flat mental plane
    # between the tubercles rather than a round point
    dz += 0.010 * _gauss2(x, y + 0.82, 0.13, 0.075)
    # v5 subtle asymmetry (real faces are not mirror images; the
    # perfect mirror was a big part of the mannequin read): left
    # cheekbone a touch higher/prouder, right jaw angle a touch
    # wider, nose tip biased a hair left, left brow shelf higher.
    # Amplitudes ~0.005-0.009: felt, not seen as a deformity.
    left = _smoothstep((-x - 0.05) / 0.25)
    right = _smoothstep((x - 0.05) / 0.25)
    dz += 0.004 * left * _gauss2(ax - 0.52, y + 0.16, 0.16, 0.10)
    dx -= 0.007 * left * _gauss2(ax - 0.50, y + 0.20, 0.16, 0.13)
    dx += 0.009 * right * _gauss2(ax - 0.53, y + 0.74, 0.12, 0.15)
    dz += 0.006 * left * _gauss2(ax - p.eye_spacing, y - 0.20,
                                 0.16, 0.07)
    dx -= 0.005 * _gauss2(x, y + 0.29, 0.10, 0.10)   # tip bias left
    dz -= 0.005 * right * _gauss2(ax - 0.40, y + 0.52, 0.17, 0.12)
    return dx * front_w, dz * front_w


def _skin_colors(verts, p: CharacterParams):
    """Procedural albedo: warm cheeks/nose, lip mask, mouth line,
    nostril wells, stubble tint on the jaw.  No textures."""
    x, y, z = verts[:, 0], verts[:, 1], verts[:, 2]
    # v14: clean premium skin -- desaturated toward its own
    # luminance and lifted; v13 orange + blotch read cheap
    # v16: v14/v15 over-corrected -- pale, waxy, pink-grey in
    # the push-in.  Warmer midtone: half the desaturation, red
    # kept / blue pulled down, base level dropped so the skin
    # material's ambient lift lands on a midtone, not near-white
    _skin = np.asarray(p.skin, float)
    _skin = (_skin * 0.94 + _skin.mean() * 0.06) * np.array([1.02, 0.995, 0.94])
    base = np.tile(_skin * 0.96, (len(verts), 1))
    front = np.clip(z / 0.75, 0, 1)
    # forehead / nose bridge catch light in albedo too (painterly)
    # v16: halved -- the albedo lift plus specular was the
    # waxy white forehead at phone size
    base *= (1 + 0.035 * _gauss(y - 0.55, 0.3) * front)[:, None]
    warm = np.array([1.06, 0.96, 0.91])   # v16: real cheek warmth
    # v15: cheek warmth up/out and smaller -- the big rosy blob
    # at (0.40,-0.34) painted puffy apples over the geometry
    cheek_w = _gauss2(np.abs(x) - 0.46, y + 0.26, 0.16, 0.12) * front
    # v10: nose warmth split onto the two tip domes (was one
    # centre blob, which painted a single centre highlight over
    # the facet between the TDPs)
    _tip_dy = y + 0.088 + 0.245 * p.nose_length
    nose_w = (0.45 * _gauss2(x, y + 0.28, 0.13, 0.16)
              + 0.85 * _gauss2(np.abs(x) - 0.058 * p.nose_width,
                               _tip_dy, 0.055, 0.070)) * front
    # v16: cheek/nose warmth stronger (0.34 -> 0.55) so colour
    # lives in the cheeks, not as an even pale wash; still a
    # soft gaussian, no rosy blob edge
    base *= (1 + (warm - 1) * np.clip(cheek_w + nose_w, 0, 1)[:, None] * 0.48)
    # lips: v7.1 lip colour lives on the lip tube meshes; the bed
    # keeps only a faint tint so no painted mouth shows beside them
    lip = np.asarray(p.lip_color, float)
    upper = _gauss(y - (p.mouth_y + 0.055), 0.031) * _gauss(x, p.mouth_width * 0.49)
    lower = _gauss(y - (p.mouth_y - 0.060), 0.037) * _gauss(x, p.mouth_width * 0.42)
    m = np.clip(np.maximum(upper, lower) * 0.35, 0, 1) * front
    base = base * (1 - m[:, None]) + lip[None, :] * m[:, None]
    line = _gauss(y - p.mouth_y, 0.027) * _gauss(x, p.mouth_width * 0.85) * front
    base *= (1 - 0.40 * np.clip(line, 0, 1))[:, None]  # mouth-line groove bed (v4 softer: lips meet)
    # v13: nostril paint narrower/softer (0.62 -> 0.46) -- at
    # close zoom the two wells merged into one dark horizontal
    # bar under the tip; geometry wells carry the depth now
    nostril = _gauss2(np.abs(x) - 0.059 * p.nose_width,
                      y + 0.10 + 0.245 * p.nose_length + 0.122,
                      0.032, 0.026) * front
    base *= (1 - 0.38 * np.clip(nostril, 0, 1))[:, None]
    # v4 alar groove + nasolabial shadow value (geometry alone was
    # too soft to read front-on at phone size)
    base *= (1 - 0.16 * _gauss2(np.abs(x) - 0.152 * p.nose_width,
                                y + 0.10 + 0.245 * p.nose_length + 0.060,
                                0.040, 0.075) * front)[:, None]
    base *= (1 - 0.10 * _gauss2(np.abs(x) - 0.30, y - p.mouth_y - 0.06,
                                0.055, 0.16) * front)[:, None]
    # SSS-ish warm translucency zones: nose tip/wings, cheek
    # apples, chin -- redder and slightly brighter, as if light
    # passes through thin skin (renderer has no SSS; albedo fakes it)
    # v10: tip SSS on the domes, weaker at the centre facet
    sss = np.clip(0.40 * _gauss2(x, y + 0.29, 0.12, 0.11)
                  + 0.90 * _gauss2(np.abs(x) - 0.058 * p.nose_width,
                                   _tip_dy, 0.055, 0.065)
                  + 0.15 * _gauss2(np.abs(x) - 0.44, y + 0.28, 0.14, 0.11)
                  + 0.5 * _gauss2(x, y + 0.815, 0.16, 0.09), 0, 1) * front
    base *= (1 + sss[:, None] * np.array([0.06, -0.01, -0.04]))
    # multi-scale skin variation: broad mottling + fine grain so
    # the face is not one flat albedo (deterministic, no texture)
    mottle = (np.sin(x * 9.1 + y * 5.3) * np.sin(y * 11.7 - x * 4.2)
              + 0.6 * np.sin(x * 23.0 - y * 17.0)
              + 0.35 * np.sin((x + y) * 47.0))
    base *= (1 + 0.011 * mottle * np.clip(z / 0.5, 0, 1))[:, None]
    base *= (1 + mottle[:, None] * np.array([0.005, 0.0, -0.004])
             * np.clip(z / 0.5, 0, 1)[:, None])
    # stubble: jaw/chin speckle.  v7.1: philtrum + lip band excluded
    # (v7 speckle above the mouth read as a moustache shadow)
    if p.stubble > 0:
        region = _smoothstep((-0.47 - y) / 0.18) * _smoothstep((y + 0.93) / 0.12)
        philtrum = _gauss2(x, y - (p.mouth_y + 0.10), 0.30, 0.11)
        region *= (1 - 0.92 * np.clip(philtrum, 0, 1))
        region *= np.clip(z / 0.6, 0, 1)
        h = np.sin(x * 127.1 + y * 311.7) * 43758.5453
        speck = (h - np.floor(h))
        base *= (1 - p.stubble * 0.15 * region *
                 _smoothstep((speck - 0.35) / 0.65))[:, None]
    # hat-brim shadow over upper forehead + socket AO
    base *= (1 - 0.08 * _smoothstep((y - 0.42) / 0.22) * front)[:, None]
    # nose side shadow + bridge highlight so the nose reads front-on
    # (v7.3: tighter/shorter -- the old field smeared a dark blob
    # down the philtrum to the mouth)
    # v13: side shadow / bridge highlight both eased -- painted
    # value was wider than the carved dorsum and read as smudge
    base *= (1 - 0.10 * _gauss2(np.abs(x) - 0.130, y + 0.20, 0.042, 0.15)
             * front)[:, None]
    base *= (1 + 0.06 * _gauss2(x, y + 0.18, 0.034, 0.18) * front)[:, None]
    # socket AO: deeper value in the bowl, esp. upper-inner, so the
    # eyeball sits in shadow geometry + value (v7.3)
    # v4: socket AO halved -- the old value printed panda rings
    # around the eyes front-on; geometry + lids carry the depth now
    sock = _gauss2(np.abs(x) - p.eye_spacing * 0.90, y - p.eye_y, 0.22, 0.15)
    base *= (1 - 0.07 * sock * front)[:, None]
    base *= (1 - 0.05 * _gauss2(np.abs(x) - p.eye_spacing * 0.90 + 0.06,
                                y - p.eye_y - 0.07, 0.15, 0.09)
             * front)[:, None]
    # tear-trough / under-eye value + inner-canthus warmth
    base *= (1 - 0.08 * _gauss2(np.abs(x) - p.eye_spacing,
                                y - p.eye_y + 0.17, 0.15, 0.045)
             * front)[:, None]
    # --- v5 skin shading zones (albedo carries what the renderer
    # cannot: T-zone vs U-zone, plane-break value, asymmetry) ---
    ax = np.abs(x)
    # T-zone: forehead + nose bridge slightly lighter/cooler
    # (oilier, catches light); U-zone cheeks/chin stay warmer
    tzone = np.clip(_gauss2(x, y - 0.48, 0.34, 0.24)
                    + _gauss2(x, y + 0.12, 0.085, 0.30), 0, 1) * front
    # v16: T-zone lift cut and de-blued -- it was cooling the
    # forehead toward grey-pink wax
    base *= (1 + tzone[:, None] * np.array([0.028, 0.032, 0.040]))
    # temples + outer cheek cool down toward the hairline/ear
    cool = _gauss2(ax - 0.58, y - 0.05, 0.16, 0.42) * front
    base *= (1 + cool[:, None] * np.array([-0.055, -0.045, -0.015]))
    # under-eye: faint mauve thin-skin tint (not a panda ring)
    ueye = _gauss2(ax - p.eye_spacing, y + 0.20, 0.15, 0.055) * front
    base *= (1 + ueye[:, None] * np.array([0.010, -0.055, -0.020]))
    # cheek hollow value: the plane under the zygomatic arch
    # darkens so the break reads front-on at 390px
    # v15: hollow value deeper, cheekbone highlight higher/
    # lateral -- value planes match the new geometry planes
    base *= (1 - 0.11 * _gauss2(ax - 0.48, y + 0.50, 0.18, 0.13)
             * front)[:, None]
    base *= (1 + 0.06 * _gauss2(ax - 0.52, y + 0.17, 0.15, 0.09)
             * front)[:, None]      # cheekbone top catches value
    # jaw underside shadow plane + jawline edge highlight above it
    base *= (1 - 0.32 * _smoothstep((-0.755 - y) / 0.14)
             * _gauss(ax - 0.34, 0.28) * _smoothstep((y + 1.04) / 0.12)
             * np.clip(z / 0.45, 0, 1))[:, None]
    base *= (1 + 0.045 * _gauss2(ax - 0.40, y + 0.72, 0.20, 0.055)
             * front)[:, None]
    # nose: stronger side-plane value + tip highlight pair, so
    # the nose has width structure front-on, not one bright blob
    base *= (1 - 0.10 * _gauss2(ax - 0.175 * p.nose_width, y + 0.25,
                                0.045, 0.14) * front)[:, None]
    base *= (1 + 0.06 * _gauss2(ax - 0.052 * p.nose_width, y + 0.29,
                                0.045, 0.055) * front)[:, None]
    # chin crease (mentolabial) + philtrum groove value
    base *= (1 - 0.12 * _gauss(y - (p.mouth_y - 0.145), 0.030)
             * _gauss(x, 0.19) * front)[:, None]
    base *= (1 - 0.08 * _gauss2(x, y - (p.mouth_y + 0.105),
                                0.024, 0.055) * front)[:, None]
    # faint forehead expression lines (value only, very soft)
    for ly in (0.40, 0.50):
        base *= (1 - 0.028 * _gauss(y - ly, 0.016)
                 * _gauss(x, 0.36) * front)[:, None]
    # asymmetry in value: left cheek a touch warmer/brighter,
    # right jaw a touch deeper -- matches the geometry bias
    left = _smoothstep((-x - 0.05) / 0.25) * front
    right = _smoothstep((x - 0.05) / 0.25) * front
    base *= (1 + left[:, None] * _gauss2(ax - 0.46, y + 0.26,
                                         0.16, 0.12)[:, None]
             * np.array([0.018, 0.005, -0.008]))
    base *= (1 - 0.035 * right * _gauss2(ax - 0.48, y + 0.72,
                                         0.17, 0.17))[:, None]
    # fine pore-scale variation on the nose/cheeks (T-zone pores)
    pore = np.sin(x * 210.0 + np.sin(y * 160.0) * 3.0) \
        * np.sin(y * 190.0 + np.sin(x * 140.0) * 3.0)
    base *= (1 + 0.016 * pore * tzone)[:, None]
    # neck falls into shadow value
    base *= (1 - 0.30 * _smoothstep((-0.95 - y) / 0.25))[:, None]
    return np.clip(base, 0, 255)


# Feature-row clusters (v7.1 local density): rows concentrated
# where deformation curvature is high -- brow/eye, nose tip/base,
# lips, chin -- instead of v7's uniform feature band.  Total
# sampled rows = 92 base + 58 clustered = 150 (v7: 92 + 46 = 138).
_FEATURE_ROW_CLUSTERS = (
    (0.30, 0.10, 8),     # brow ridge -> upper socket
    (0.10, -0.12, 10),   # eye line / socket bowl
    (-0.16, -0.36, 12),  # nose tip -> alar base (v8 raised)
    (-0.36, -0.46, 6),   # nose base -> philtrum
    (None, None, 14),    # lips (centred on mouth_y, filled below)
    (-0.72, -1.00, 8),   # chin / jaw underside (v8 raised)
)


def build_head_mesh(p: CharacterParams, rings=92, around=120):
    """Ring/loops head + neck surface, feature-sculpted.
    Sampled rows: `rings` (92) base + 58 feature-clustered = 150.
    Columns: `around` (120) with front-concentrated angular warp."""
    # 150 density-warped rows: spacing varies SMOOTHLY with a
    # feature-density function (brow/eye, nose, lips, chin), so
    # local density rises without the abrupt spacing steps that
    # printed horizontal shading bands in the clustered version.
    # (v7 was 92 base + 46 uniform feature rows = 138 sampled rows;
    # v7.1 allocates the equivalent of 92 base + 58 feature rows.)
    _fine = np.linspace(1.10, -1.60, 1400)
    _dens = (1.0 + 1.15 * _gauss(_fine - 0.05, 0.20)
             + 1.35 * _gauss(_fine + 0.30, 0.17)
             + 1.55 * _gauss(_fine - p.mouth_y, 0.14)
             + 0.75 * _gauss(_fine + 0.84, 0.13)
             + 0.55 * _gauss(_fine - 0.24, 0.14))
    _cum = np.concatenate([[0], np.cumsum(
        0.5 * (_dens[1:] + _dens[:-1]) * np.abs(np.diff(_fine)))])
    ys = np.interp(np.linspace(0, _cum[-1], rings + 58), _cum, _fine)
    w, front, back, zc = _profile_at(ys, p)
    # gaussian-smooth the sampled profile: piecewise-linear control
    # interpolation printed horizontal bands across the face
    # (v7.3: wider kernel -- sigma 2.6 rows left slope breaks at
    # every control ring visible in clay as forehead/cheek stripes)
    kern = np.exp(-0.5 * (np.arange(-11, 12) / 4.4) ** 2)
    kern /= kern.sum()
    def _sm(v):
        return np.convolve(np.pad(v, 11, mode="edge"), kern, mode="valid")
    w, front, back, zc = _sm(w), _sm(front), _sm(back), _sm(zc)
    # angular warp: da/dtheta = 1 - 0.38*cos(theta), so columns
    # pack ~1.6x denser across the face (eyes/nose/mouth columns)
    # and spread at the back of the skull -- local density where
    # deformation lives, same column count.
    theta = np.linspace(0, 2 * math.pi, around, endpoint=False)
    a = theta - 0.38 * np.sin(theta)
    sin_a, cos_a = np.sin(a), np.cos(a)
    s = 0.5 + 0.5 * cos_a
    depth = back[:, None] + (front - back)[:, None] * (s ** 1.5)[None, :]
    x = w[:, None] * sin_a[None, :]
    # front of face slightly flattened vs cranium ellipse
    face_band = _gauss(ys + 0.25, 0.75)
    x = x * (1 - 0.07 * np.clip(cos_a, 0, None)[None, :] ** 2 *
             face_band[:, None])
    z = zc[:, None] + depth * cos_a[None, :]
    yy = np.repeat(ys[:, None], around, axis=1)
    front_w = np.clip(cos_a, 0, None) ** 0.65
    dx, dz = _feature_displacement(x.ravel(), yy.ravel(),
                                   np.repeat(front_w[None, :], len(ys), 0).ravel(), p)
    # vertical low-pass on the sculpt field: clustered row spacing
    # otherwise prints horizontal shading bands across the cheeks
    _k = np.array([1.0, 4.0, 6.0, 4.0, 1.0]) / 16.0
    for _arr_name in ("dx", "dz"):
        _g = locals()[_arr_name].reshape(len(ys), around)
        for _ in range(2):
            _p = np.pad(_g, ((2, 2), (0, 0)), mode="edge")
            _s = sum(_k[i] * _p[i:i + len(ys)] for i in range(5))
            _g = 0.35 * _g + 0.65 * _s
        if _arr_name == "dx":
            dx = _g.ravel()
        else:
            dz = _g.ravel()
    verts = np.stack([x.ravel() + dx, yy.ravel() * p.head_length,
                      z.ravel() + dz], axis=1)
    # neck length stretch below the jaw
    below = verts[:, 1] < -1.05 * p.head_length
    verts[below, 1] = -1.05 * p.head_length + \
        (verts[below, 1] + 1.05 * p.head_length) * p.neck_length
    # two gentle Laplacian passes on the ring grid (feature band
    # protected) to kill ring banding without melting the sculpt
    grid = verts.reshape(len(ys), around, 3)
    for _ in range(2):
        avg = (np.roll(grid, 1, 1) + np.roll(grid, -1, 1) +
               np.vstack([grid[:1], grid[:-1]]) +
               np.vstack([grid[1:], grid[-1:]])) / 4.0
        protect = np.clip(grid[:, :, 2] / 0.8, 0, 1) * \
            _gauss(grid[:, :, 1] / p.head_length + 0.25, 0.62)
        lam = (0.20 - 0.11 * protect)[:, :, None]
        grid = grid + lam * (avg - grid)
    verts = grid.reshape(-1, 3)
    faces = []
    R = len(ys)
    for i in range(R - 1):
        for j in range(around):
            j2 = (j + 1) % around
            a0, b0 = i * around + j, i * around + j2
            a1, b1 = (i + 1) * around + j, (i + 1) * around + j2
            faces.append((a0, a1, b1))
            faces.append((a0, b1, b0))
    colors = _skin_colors(verts / np.array([1, p.head_length, 1]), p)
    # v16: specular wash cut (0.22/34 -> 0.13/46) -- broad soft
    # highlight over the whole forehead/cheek was the waxy read;
    # a smaller, tighter highlight reads as skin sheen instead
    return Mesh(verts, np.array(faces), colors, specular=0.13,
                shininess=46, name="head")


def apply_face_morphs(verts, p: CharacterParams, st: FaceState):
    """Expression/viseme vertex morphs on a copy of head verts."""
    v = verts.copy()
    x, y, z = v[:, 0], v[:, 1] / p.head_length, v[:, 2]
    ax = np.abs(x)
    front = np.clip(z / 0.65, 0, 1)
    # --- brows / forehead
    brow_m = _gauss(y - 0.20, 0.11) * front
    inner = _gauss(x, 0.24)
    v[:, 1] += (st.brow_raise * 0.055 * brow_m +
                st.brow_inner_raise * 0.075 * brow_m * inner -
                st.brow_lower * 0.060 * brow_m * (0.35 + 0.65 * inner)) \
        * p.head_length
    v[:, 0] -= np.sign(x) * st.brow_lower * 0.028 * brow_m * inner
    v[:, 2] += st.brow_lower * 0.020 * brow_m
    # --- nose wrinkle (anger): bridge sides bunch up
    wr = _gauss2(ax - 0.10, y + 0.02, 0.09, 0.10) * front
    v[:, 1] += st.nose_wrinkle * 0.030 * wr * p.head_length
    v[:, 2] += st.nose_wrinkle * 0.018 * wr
    # --- cheeks (smile / E / I)
    cheek = _gauss2(ax - 0.42, y + 0.34, 0.20, 0.17) * front
    v[:, 1] += st.cheek_raise * 0.045 * cheek * p.head_length
    v[:, 2] += st.cheek_raise * 0.022 * cheek
    # --- mouth corners
    corner = _gauss(ax - p.mouth_width * 0.92, 0.11) * \
        _gauss(y - p.mouth_y, 0.10) * front
    v[:, 1] += (st.smile * 0.072 - st.frown * 0.075) * corner * p.head_length
    v[:, 0] += np.sign(x) * (st.smile * 0.045 + st.lip_wide * 0.065 -
                              st.lip_round * 0.055) * corner
    v[:, 2] += st.smile * 0.020 * corner
    # --- mouth bed follows lip state (lip tubes carry the shape;
    # bed narrows/protrudes under them so O/U read in profile too)
    lip_m = _gauss(y - p.mouth_y, 0.12) * _gauss(x, p.mouth_width * 1.15) * front
    v[:, 2] += (st.lip_round * 0.018 - st.lip_press * 0.030
                - st.mouth_open * 0.055 * _gauss(x, p.mouth_width * 0.62)) * lip_m
    v[:, 0] *= (1 - st.lip_round * 0.30 * lip_m)
    v[:, 0] *= (1 + st.lip_wide * 0.10 * lip_m)
    upper = _gauss(y - (p.mouth_y + 0.06), 0.05) * front
    v[:, 1] += st.mouth_open * 0.045 * upper * _gauss(x, p.mouth_width) \
        * p.head_length
    # --- jaw drop: rotate lower face about the jaw pivot
    if st.jaw_drop > 0.001:
        wgt = _smoothstep((-0.55 - y) / 0.38) * np.clip((z + 0.25) / 0.8, 0, 1)
        ang = st.jaw_drop * 0.30 * wgt
        py, pz = -0.52 * p.head_length, 0.02
        dy = v[:, 1] - py
        dz_ = v[:, 2] - pz
        ca, sa = np.cos(ang), np.sin(ang)
        v[:, 1] = py + dy * ca - dz_ * sa
        v[:, 2] = pz + dy * sa + dz_ * ca
    return v

# ---------------------------------------------------------------- parts


def _sphere(center, radii, color, seg=28, rings=20, specular=0.3,
            name="sphere", color_fn=None):
    verts, colors = [], []
    for i in range(rings + 1):
        phi = math.pi * i / rings
        for j in range(seg):
            th = 2 * math.pi * j / seg
            d = np.array([math.sin(phi) * math.sin(th), math.cos(phi),
                          math.sin(phi) * math.cos(th)])
            pos = np.asarray(center) + d * np.asarray(radii)
            verts.append(pos)
            colors.append(color_fn(d, pos) if color_fn else color)
    faces = []
    for i in range(rings):
        for j in range(seg):
            j2 = (j + 1) % seg
            a0, b0 = i * seg + j, i * seg + j2
            a1, b1 = (i + 1) * seg + j, (i + 1) * seg + j2
            faces += [(a0, b0, b1), (a0, b1, a1)]
    return Mesh(np.array(verts), np.array(faces), np.array(colors, float),
                specular=specular, shininess=42, name=name)


def _disc(center, normal, radius, color, seg=26, name="disc",
          ry=None, specular=0.35):
    n = np.asarray(normal, float)
    n /= np.linalg.norm(n)
    up = np.array([0, 1, 0.0]) if abs(n[1]) < 0.9 else np.array([1, 0, 0.0])
    u = np.cross(up, n)
    u /= np.linalg.norm(u)
    w = np.cross(n, u)
    verts = [np.asarray(center, float)]
    for j in range(seg):
        t = 2 * math.pi * j / seg
        verts.append(np.asarray(center) + u * math.cos(t) * radius +
                     w * math.sin(t) * (ry if ry is not None else radius))
    faces = [(0, 1 + j, 1 + (j + 1) % seg) for j in range(seg)]
    return Mesh(np.array(verts), np.array(faces),
                np.tile(np.asarray(color, float), (len(verts), 1)),
                specular=specular, shininess=48, double_sided=True,
                name=name)


# v7 eye constants: one source for the three lid-edge sites
# (_lid_patch / _lash_mesh / _lid_edge_point) that previously
# duplicated the edge formula and could desync on blink.
_EYE_CZ = 0.438
# v16: iris/pupil up again for 390px readability (iris 0.39 ->
# 0.43 of eyeball radius, pupil 0.140 -> 0.165).  Not doll:
# the open upper lid edge (+0.28r) still clips the iris top
# and the lower edge (-0.34r) clips its bottom, so no full
# round iris ever shows; the dark limbal ring + lash line
# carry the contrast, not raw size alone.
_IRIS_R = 0.43
_PUPIL_R = 0.165
# v14: eyes 24% larger and set 10% closer -- v13 eyes were
# small slits lost in a wide forehead at 390px.  Lid-edge
# heights (_lid_edge_c) are unchanged, so blink is exact.
_EYE_R_SCALE = 1.24
_EYE_X_SCALE = 0.90


def _lid_edge_c(st, upper):
    """Free-edge height at eye centre, in eyeball radii.
    v7: open upper +0.28r / lower -0.34r (v6 +0.34/-0.38) so
    both lids clip the iris (top 0.37r, bottom -0.37r) instead
    of framing a full round doll iris; fissure height/width
    0.62/2.08 = 0.30.  Shut upper -0.48r still overlaps the
    shut lower edge -0.29r (blink invariant)."""
    if upper:
        edge_c = -0.48 + 0.76 * st.lid_open + st.brow_raise * 0.10
        edge_c -= 0.06 * (1 - st.lid_open) * st.cheek_raise
        return edge_c
    return -0.29 - 0.05 * st.lid_open + 0.22 * st.cheek_raise


def _lid_patch(p, st, side, upper):
    """Eyelid as a spherical patch ON the eyeball (local topology).

    Parameterised by (u across, v edge->fold): every vertex lies on
    a sphere of radius r*1.07 about the eyeball centre, so the lid
    follows the ball by construction.  Blink = the free edge's
    polar height travels down the sphere until it meets the lower
    lid; the patch always covers the iris when shut (no iris disc
    showing through, the v7 blink fault).  A dark lash rim strip
    rides the free edge; a fold crease band sits above it."""
    cx = side * p.eye_spacing * _EYE_X_SCALE * p.head_width
    cy = p.eye_y * p.head_length
    # H2 revision: whole eye seated deeper (cz 0.482 -> 0.455).
    # Ball front 0.567, lid front ~0.575: flush with the
    # infraorbital rim and below the brow, so a closed lid sits
    # IN the socket instead of bulging past the orbital rim as
    # a dome.  Lid shell and eyeball share this centre.
    cz = _EYE_CZ
    r = p.eye_size * _EYE_R_SCALE
    # Free-edge height in eyeball radii, centre of the eye.
    # H2 revision blink fix: previously shut upper edge (-0.52r)
    # sat ABOVE the lower edge (-0.72r), leaving an exposed strip
    # of eyeball/iris between the lids -- the visible iris-disc
    # outline in the blink clay.  Now shut upper edge (-0.48r)
    # travels BELOW the lower edge (-0.30r, lower lid rises on
    # blink as in anatomy), overlapping it by ~0.18r: no strip,
    # no iris.  Open: upper +0.30r / lower -0.42r almond as before.
    edge_c = _lid_edge_c(st, upper)
    span = 1.42 if upper else 0.85      # patch extent from edge
    nu, nv = 26, 14
    verts, colors, index = [], [], {}
    # v16: same warm transform as _skin_colors so lid and face
    # share one skin hue (raw p.skin read pinker than the face)
    skin = np.asarray(p.skin, float) * np.array([1.02, 0.995, 0.94])
    for iv in range(nv + 1):
        v = iv / nv
        for iu in range(nu + 1):
            u = -1.18 + 2.36 * iu / nu
            # lid edge arch: corners sit lower (upper) / higher
            # (lower) than centre -- almond opening, not a slot
            arch = (1 - min(u * u, 1.0)) ** 0.7
            if upper:
                # corners converge toward the lower lid (almond
                # points), outer corner a touch higher than inner
                edge = edge_c - 0.40 * (1 - arch) - 0.12 * abs(u) ** 3 \
                    + 0.05 * side * u
                ey = edge + v * span * (0.55 + 0.45 * arch)
            else:
                edge = edge_c + 0.32 * (1 - arch) + 0.04 * side * u
                ey = edge - v * span * (0.45 + 0.55 * arch)
            ex = u * 1.04
            # project (ex, ey) in radii onto the lid sphere; beyond
            # the sphere silhouette, wrap back toward the socket.
            # H2 revision: shell hugs the ball closer (rr 1.02-1.05,
            # was 1.035-1.10) and the patch SINKS into the head
            # toward its outer boundary (v -> 1) and corners
            # (|u| -> 1.18), so the patch edge intersects the
            # socket surface instead of ending as a visible dome
            # silhouette in clay.  Free edge (v=0) is unaffected.
            d2 = ex * ex + ey * ey
            rr = 1.02 + 0.03 * st.lid_open
            if d2 < rr * rr:
                ez = math.sqrt(rr * rr - d2)
            else:
                ez = -0.30 * (math.sqrt(d2) - rr) - 0.02
            # v13: patch sinks harder at boundary/corners -- at
            # close zoom the lid read as a separate beige shell
            # sitting on the face, its rim a visible ellipse
            sink = 0.60 * _smoothstep((v - 0.46) / 0.54) \
                + 0.56 * _smoothstep((abs(u) - 0.78) / 0.40)
            ez -= sink
            # geometry grooves (visible in clay, not just colour):
            # lash-line crease at the free edge, fold crease above
            ez -= 0.030 * math.exp(-((v - 0.075) / 0.060) ** 2)
            if upper:
                ez -= 0.020 * math.exp(-((v - 0.44) / 0.09) ** 2)
            # lid margin: upper free edge rolls slightly forward
            # (lash rim), lower edge tucks back (no dark slash)
            if v < 0.09:
                ez += (0.040 if upper else -0.035) * (1 - v / 0.09)
            px, py, pz = cx + ex * r, cy + ey * r, cz + ez * r
            index[(iu, iv)] = len(verts)
            verts.append((px, py, pz))
            # value: dark lash line ONLY on the upper edge; lower
            # edge is near skin value with a soft shadow below it;
            # fold crease above, canthus shadow at the corners
            # v13: lid base darkened toward socket skin value
            # (0.95 -> 0.88) and crease/lash-line contrast cut --
            # the pale patch + ink crease was the doll-shell read.
            # Free-edge geometry (_lid_edge_c) untouched: blink
            # invariant is exact, only value/sink change.
            # v16: lid base deeper/warmer still (0.88 -> 0.80)
            # to match the warmer v16 skin -- at 390px the pale
            # lid shells framed each eye as a light crescent and
            # stole the iris contrast.  Upper lash line darker
            # for the same reason; lower lid stays slash-free.
            shade = 0.80
            if upper and v < 0.07:
                shade = 0.64 + 2.3 * v           # upper lash line
            if not upper and v < 0.07:
                shade = 0.78 + 0.5 * v           # no lower slash
            if not upper and 0.10 < v < 0.30:
                shade *= 0.93                    # soft under-eye shadow
            if upper and 0.34 < v < 0.52:
                shade *= 0.96                    # lid fold crease (softened)
            shade *= 1 - 0.20 * max(abs(u) - 0.82, 0)   # canthus shadow
            shade *= 1 - 0.16 * v                # into socket
            col = skin * shade
            if v < 0.10:      # v4 lid margin: pinker, thinner skin
                col = col * (1 - 0.35 * (1 - v / 0.10)) + \
                    np.array([176, 104, 88.0]) * 0.35 * (1 - v / 0.10)
            colors.append(col)
    faces = []
    for iv in range(nv):
        for iu in range(nu):
            quad = [index[(iu, iv)], index[(iu + 1, iv)],
                    index[(iu + 1, iv + 1)], index[(iu, iv + 1)]]
            faces += [(quad[0], quad[2], quad[1]),
                      (quad[0], quad[3], quad[2])]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.06, shininess=30, double_sided=True,
                name="lid-upper" if upper else "lid-lower")


def _iris_mesh(p, centre, gaze, r):
    """v4 iris as a polar grid with per-vertex colour: dark limbal
    ring, radial striations, a lighter collarette ring around the
    pupil and a warm inner zone -- a flat disc read as a bead."""
    gaze = np.asarray(gaze, float)
    up = np.array([0, 1, 0.0])
    u = np.cross(up, gaze); u /= np.linalg.norm(u)
    w = np.cross(gaze, u)
    base = np.asarray(p.iris_color, float)
    # v16: mid-iris lifted/warmed so iris vs pupil vs limbal
    # ring separate at 390px (v15 iris was one dark brown disc
    # with the pupil lost inside it); limbal ring stays near-
    # black for the outer contrast edge
    rings = [(0.20, 0.62), (0.30, 1.30), (0.42, 1.18), (0.58, 1.04),
             (0.74, 0.90), (0.88, 0.70), (0.97, 0.38), (1.0, 0.26)]
    seg = 40
    verts, colors = [], []
    for fr, shade in rings:
        for j in range(seg):
            t = 2 * math.pi * j / seg
            # slight dome: centre proud, rim recessed into the ball
            dome = 0.010 * (1 - fr * fr)
            verts.append(centre + (u * math.cos(t) + w * math.sin(t))
                         * (r * _IRIS_R * fr) + gaze * dome)
            # v13: striae contrast halved -- full-strength radial
            # stripes at close zoom read as a printed bead
            striae = 0.94 + 0.10 * (0.5 + 0.5 * math.sin(t * 36 + fr * 9))
            striae *= 0.96 + 0.08 * math.sin(t * 7 + 1.3)
            col = base * shade * striae
            col = col * np.array([1.14, 1.0, 0.86]) if fr < 0.45 else col
            colors.append(np.clip(col, 0, 255))
    faces = []
    for i in range(len(rings) - 1):
        for j in range(seg):
            j2 = (j + 1) % seg
            a0, b0 = i * seg + j, i * seg + j2
            a1, b1 = (i + 1) * seg + j, (i + 1) * seg + j2
            faces += [(a0, b0, b1), (a0, b1, a1)]
    return Mesh(np.array(verts), np.array(faces), np.array(colors),
                specular=0.5, shininess=52, double_sided=True,
                name="iris")


def _lash_mesh(p, st, side, upper=True):
    """v4 lash line: a tapered dark ribbon riding the lid free
    edge (same edge curve as _lid_patch at v=0), thickest at the
    outer third with a small outer flick; lower lashes are a
    faint thin line only.  This is what makes the eye read at
    phone size -- before, the aperture had no edge at all."""
    cx = side * p.eye_spacing * _EYE_X_SCALE * p.head_width
    cy = p.eye_y * p.head_length
    cz = _EYE_CZ
    r = p.eye_size * _EYE_R_SCALE
    edge_c = _lid_edge_c(st, upper)
    n = 30
    verts, colors = [], []
    # v13: lash ribbon warmed/lightened -- near-black ink line
    # around a pale lid was half the doll read
    # v16: darker again now the lid shell is deeper -- at
    # 390px the lash line is the eye's top edge and v15's
    # washed out against the pale lid
    dark = np.array([28, 20, 16.0])
    for i in range(n + 1):
        u = -1.06 + 2.12 * i / n
        arch = (1 - min(u * u, 1.0)) ** 0.7
        if upper:
            edge = edge_c - 0.40 * (1 - arch) - 0.12 * abs(u) ** 3 \
                + 0.05 * side * u
        else:
            edge = edge_c + 0.32 * (1 - arch) + 0.04 * side * u
        ex, ey = u * 1.04, edge
        rr = 1.02 + 0.03 * st.lid_open
        d2 = ex * ex + ey * ey
        ez = math.sqrt(max(rr * rr - d2, 0.0)) if d2 < rr * rr \
            else -0.30 * (math.sqrt(d2) - rr) - 0.02
        ez -= 0.45 * _smoothstep((abs(u) - 0.82) / 0.36)
        # ribbon: inner row on the edge, outer row offset along
        # the lid (up for upper, down for lower) + slightly out
        outer_u = side * u          # +1 at the outer canthus
        if upper:
            # v16: ribbon ~35% thicker, outer-weighted as
            # before -- reads at phone size, still tapers out
            # at both canthi so it never becomes an ink bar
            thick = (0.040 + 0.062 * max(outer_u, 0) ** 1.5) \
                * (1 - 0.55 * abs(u) ** 3) * (0.35 + 0.65 * st.lid_open)
            flick = 0.05 * max(outer_u - 0.75, 0) ** 2 * 4
            dy = thick + flick
        else:
            thick = 0.028 * (1 - 0.5 * abs(u) ** 2)
            dy = -thick
        for k, (yy, zz) in enumerate(((ey, ez + 0.012),
                                      (ey + dy, ez + 0.004))):
            verts.append((cx + ex * r, cy + yy * r, cz + zz * r))
            fade = 1 - 0.45 * abs(u) ** 2
            colors.append(dark * (0.75 + 0.45 * fade)
                          if upper else dark * 1.55)
    faces = []
    for i in range(n):
        a0, b0, a1, b1 = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
        faces += [(a0, b0, b1), (a0, b1, a1)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.05, shininess=24, double_sided=True,
                name="lash-upper" if upper else "lash-lower")


def _eye_meshes(p: CharacterParams, st: FaceState, side):
    """Eyeball seated deep in the socket (v7.1): centre pulled back
    so only the front cap shows between the lids, limbal ring,
    smaller iris/pupil, spherical lid patches (see _lid_patch).
    v4: warm sclera with pink canthus corners, striated iris,
    lash ribbons on both lid edges."""
    cx = side * p.eye_spacing * _EYE_X_SCALE * p.head_width
    cy = p.eye_y * p.head_length
    cz = _EYE_CZ
    r = p.eye_size * _EYE_R_SCALE

    def sclera(d, pos):
        # warm white in front, pinker toward the canthi, faint
        # vein warmth at the corners; never paper-white
        # v5: fine vessel threads near the corners + a moist
        # brightening along the lower meniscus line
        corner = abs(d[0]) ** 3 * max(d[2], 0)
        # v13: sclera darkened/warmed and shadowed under the
        # upper lid -- uniformly bright front sclera (upper/lower
        # lum ratio 0.99) is a doll tell; real sclera sits in
        # the lid's shadow at the top
        # v16: front sclera a touch brighter/warmer so the
        # white triangle beside the iris separates from skin
        # at 390px; upper-lid shadow below keeps it non-doll
        col = np.array([234, 220, 200.0]) * (0.82 + 0.18 * max(d[2], 0))
        col *= 1 - 0.13 * _smoothstep((d[1] - 0.05) / 0.55) \
            * max(d[2], 0)
        col = col * (1 - 0.22 * corner) + \
            np.array([205, 140, 122.0]) * 0.22 * corner
        vein = max(math.sin(d[0] * 26 + d[1] * 34), 0) ** 6 * corner
        col = col * (1 - 0.16 * vein) + \
            np.array([196, 116, 104.0]) * 0.16 * vein
        meniscus = math.exp(-((d[1] + 0.34) / 0.10) ** 2) * max(d[2], 0)
        col *= 1 + 0.05 * meniscus
        return col

    meshes = [_sphere((cx, cy, cz), (r, r * 0.96, r),
                      (214, 200, 182), seg=32, rings=24,
                      specular=0.55, name="eyeball", color_fn=sclera)]
    gaze = np.array([st.gaze_x * 0.50, st.gaze_y * 0.34, 1.0])
    gaze /= np.linalg.norm(gaze)
    # H2 revision: iris recessed (centre 0.90r, radius 0.45r) so
    # the rim sits inside the lid shell at every lid position --
    # it can no longer print through a closed lid.
    iris_c = np.array([cx, cy, cz]) + gaze * (r * 0.90)
    meshes.append(_iris_mesh(p, iris_c, gaze, r))
    meshes.append(_disc(iris_c + gaze * 0.012, gaze, r * _PUPIL_R,
                        (14, 10, 8), name="pupil"))
    # v7: one small catchlight (twin bright discs = doll tell)
    # v13: smaller/softer and the second disc removed -- two
    # hard white dots on a dark iris read as painted beads
    hl = iris_c + np.array([r * 0.13, r * 0.17, r * 0.10])
    # v16: catchlight slightly larger -- one living glint is
    # what stops a bigger iris reading as a painted disc
    meshes.append(_disc(hl, gaze, r * 0.060, (244, 238, 224),
                        name="catchlight", specular=0.9))
    meshes.append(_lid_patch(p, st, side, upper=True))
    meshes.append(_lid_patch(p, st, side, upper=False))
    meshes.append(_lash_mesh(p, st, side, upper=True))
    meshes.append(_lash_mesh(p, st, side, upper=False))
    meshes.append(_lash_strands(p, st, side))
    meshes.append(_tear_line(p, st, side))
    # caruncle: the pink fleshy mound at the inner canthus --
    # its absence is a classic doll-eye tell
    # v13: caruncle smaller/duller -- a bright pink ball at the
    # inner canthus drew the eye at close zoom
    meshes.append(_sphere(
        (cx - side * 1.06 * r, cy - 0.06 * r, cz + 0.48 * r),
        (0.14 * r, (0.09 + 0.04 * st.lid_open) * r, 0.11 * r),
        (168, 102, 90), seg=16, rings=12, specular=0.45,
        name="caruncle"))
    return meshes


def _lid_edge_point(p, st, side, upper, u):
    """Point on a lid free edge (same curve as _lid_patch v=0),
    in head space.  Shared by lash strands and the tear line so
    they track blink exactly."""
    cx = side * p.eye_spacing * _EYE_X_SCALE * p.head_width
    cy = p.eye_y * p.head_length
    cz, r = _EYE_CZ, p.eye_size * _EYE_R_SCALE
    edge_c = _lid_edge_c(st, upper)
    arch = (1 - min(u * u, 1.0)) ** 0.7
    if upper:
        edge = edge_c - 0.40 * (1 - arch) - 0.12 * abs(u) ** 3 \
            + 0.05 * side * u
    else:
        edge = edge_c + 0.32 * (1 - arch) + 0.04 * side * u
    ex, ey = u * 1.04, edge
    rr = 1.02 + 0.03 * st.lid_open
    d2 = ex * ex + ey * ey
    ez = math.sqrt(max(rr * rr - d2, 0.0)) if d2 < rr * rr \
        else -0.30 * (math.sqrt(d2) - rr) - 0.02
    ez -= 0.45 * _smoothstep((abs(u) - 0.82) / 0.36)
    return np.array([cx + ex * r, cy + ey * r, cz + ez * r])


def _lash_strands(p, st, side):
    """v5 individual upper lashes: tapered spikes rooted on the
    lid edge, longest at the outer third, angled out and slightly
    down with an upward flick at the outer corner.  They shrink
    as the lid closes so a blink never shows a comb of spikes."""
    r = p.eye_size * _EYE_R_SCALE
    verts, colors, faces = [], [], []
    dark = np.array([22, 15, 12.0])
    count = 30
    for i in range(count):
        u = -1.02 + 2.04 * i / (count - 1)
        h = math.sin(i * 91.7 + side * 47.3) * 24634.63
        h -= math.floor(h)
        root = _lid_edge_point(p, st, side, True, u)
        outer = max(side * u, 0)
        # v13: strands shorter/less varied -- spikes combed
        # over the lid edge read as a sawtooth at close zoom
        length = r * (0.07 + 0.09 * outer ** 1.4) * (0.82 + 0.30 * h) \
            * (0.25 + 0.75 * st.lid_open) * (1 - 0.45 * abs(u) ** 3)
        # direction: outward along x, forward, tip curls up
        tip = root + np.array([side * 0.35 * length * (0.4 + outer),
                               (-0.18 + 0.55 * outer ** 2) * length,
                               0.85 * length])
        wdt = 0.0032
        k = len(verts)
        verts += [tuple(root + np.array([-wdt, 0, 0])),
                  tuple(root + np.array([wdt, 0, 0])),
                  tuple(tip)]
        col = dark * (0.8 + 0.5 * h)
        colors += [col, col, col * 1.25]
        faces.append((k, k + 1, k + 2))
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.08, double_sided=True, name="lash-strands")


def _tear_line(p, st, side):
    """v5 tear line: the glossy meniscus where tears sit on the
    lower lid margin -- a thin bright ribbon just inside the
    lower edge, high specular.  Dry eyes read as doll eyes; this
    one line is most of the moisture cue.  Fades as the lid
    closes (colour sinks to lid value, geometry stays put)."""
    r = p.eye_size * _EYE_R_SCALE
    n = 30
    verts, colors = [], []
    # v13: tear line dimmer/thinner/less glossy -- it printed
    # as a white slash under each eye at close zoom
    wet = np.array([212, 176, 156.0])
    dry = np.asarray(p.skin, float) * 0.92
    col = dry + (wet - dry) * (0.25 + 0.75 * st.lid_open)
    for i in range(n + 1):
        u = -1.0 + 2.0 * i / n
        pt = _lid_edge_point(p, st, side, False, u)
        fade = 1 - 0.55 * abs(u) ** 2.5
        for dy, dz, f in ((0.008 * r, 0.014 * r, 1.0),
                          (-0.028 * r, 0.008 * r, 0.55)):
            verts.append(tuple(pt + np.array([0, dy, dz])))
            colors.append(col * (0.72 + 0.38 * fade * f))
    faces = []
    for i in range(n):
        a0, b0, a1, b1 = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
        faces += [(a0, b0, b1), (a0, b1, a1)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.55, shininess=48, double_sided=True,
                name="tear-line")


def _brow_center(p: CharacterParams, st: FaceState, side, t):
    """Brow centreline (x, y, z, thickness) at t: 0 inner head ..
    1 tail tip.  Shared by the feathered ribbon and the strand
    strokes so both morph together (raise / inner-raise / lower).
    v5 shape: head sits lower and fuller, arch peaks late (about
    two-thirds), tail falls and tapers to a point; left brow a
    touch higher/fuller than the right (asymmetry)."""
    asym = 1.0 if side < 0 else 0.0
    # v14: brow lower, straighter, closer to the eye -- cohesive
    # with the lid, not a thin arch floating in the forehead
    x = side * (0.068 + t * 0.430) * p.head_width
    y = (0.152 + 0.005 * asym + 0.026 * math.sin(t * math.pi * 0.64)
         - 0.052 * t ** 2.6) * p.head_length
    inner_w = (1 - t) ** 1.5
    y += (st.brow_raise * 0.055 + st.brow_inner_raise * 0.080 * inner_w
          - st.brow_lower * 0.075 * (0.3 + 0.7 * inner_w)) * p.head_length
    x -= side * st.brow_lower * 0.030 * inner_w
    w, front, back, zc = _profile_at(np.array([y / p.head_length]), p)
    frac = min(abs(x) / max(w[0], 0.01), 0.98)
    z = zc[0] + front[0] * math.sqrt(max(1 - frac ** 2, 0)) ** 0.8 \
        + 0.040 * p.brow_ridge
    thick = (0.010 + 0.064 * math.sin(math.pi * (0.14 + 0.64 * t)) ** 0.85
             * (1 - 0.88 * max(t - 0.70, 0) / 0.30)) \
        * p.brow_thickness * (1.07 if side < 0 else 0.97)
    return x, y, z, thick


def _brow_mesh(p: CharacterParams, st: FaceState, side):
    """v5 brow: five-row FEATHERED ribbon.  v4's three rows of
    near-black read as a solid bar front-on.  Now the centre rows
    carry the dark hair mass (lightened, warm) and the top/bottom
    rows blend 60-75% into shadowed skin, thickness scallops
    segment to segment (broken edge, not a ruled line), and the
    strand strokes in _brow_strands sit on top.  The silhouette
    is hair density falling off, not a shape with an outline."""
    n = 30
    verts, colors = [], []
    skin = np.asarray(p.skin, float) * 0.86
    hair = np.asarray(p.brow_color, float) * np.array([1.28, 1.20, 1.12])
    rows = ((0.50, -0.009, 0.74), (0.26, 0.007, 0.30), (0.0, 0.020, 0.0),
            (-0.26, 0.011, 0.24), (-0.50, -0.004, 0.64))
    for i in range(n):
        t = i / (n - 1)
        x, y, z, thick = _brow_center(p, st, side, t)
        # scalloped density: deterministic per-segment variation
        # so the top/bottom edges break up like real hair
        # v13: scallop/stroke contrast cut -- the brow edge was
        # a regular sawtooth of spikes at close zoom
        scallop = 0.90 + 0.18 * (0.5 + 0.5 * math.sin(
            t * 61.0 + side * 2.7 + 1.3 * math.sin(t * 23.0)))
        thick *= scallop
        for row, (fy, dz, blend) in enumerate(rows):
            jitter = 0.006 * math.sin(t * 83.0 + row * 4.1 + side) \
                if row in (0, 4) else 0.0
            verts.append((x, y + fy * thick + jitter, z + dz))
            # slanting strand stripes: phase shifts with row so
            # strokes lean along the growth direction
            stroke = 0.84 + 0.32 * (0.5 + 0.5 * math.sin(
                t * 150.0 - row * 3.4 + side * 1.7))
            col = hair * stroke
            col = col * (1 - blend) + skin * blend
            colors.append(col)
    faces = []
    for i in range(n - 1):
        for row in range(4):
            a0, b0 = 5 * i + row, 5 * i + row + 1
            a1, b1 = 5 * (i + 1) + row, 5 * (i + 1) + row + 1
            faces += [(a0, b0, b1), (a0, b1, a1)] if side > 0 else \
                [(a0, b1, b0), (a0, a1, b1)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.10, double_sided=True, name="brow")


def _brow_strands(p: CharacterParams, st: FaceState, side):
    """v5 individual brow hair strokes: tapered quads laid along
    the growth direction (near-vertical at the inner head,
    sweeping flat toward the tail), varied length/value, a few
    strays above the top edge.  This is what stops the brow
    reading as a bar at closeup and at 390px."""
    verts, colors, faces = [], [], []
    base = np.asarray(p.brow_color, float)
    count = 30
    for i in range(count):
        # deterministic pseudo-random placement along the brow
        h1 = math.sin(i * 127.1 + side * 311.7) * 43758.5453
        h1 -= math.floor(h1)
        h2 = math.sin(i * 269.5 + side * 183.3) * 28001.8384
        h2 -= math.floor(h2)
        t = 0.02 + 0.95 * (i + 0.25 + 0.5 * h1) / count
        x, y, z, thick = _brow_center(p, st, side, t)
        # root inside the mass, tip along growth direction
        root_y = y - thick * (0.28 - 0.45 * h2)
        ang = math.radians(56 - 48 * t ** 0.8)      # from horizontal
        # v13: brow strands shorter/narrower, value variety cut
        length = thick * (0.40 + 0.20 * h1) * (1 - 0.30 * t)
        tip_x = x + side * math.cos(ang) * length
        tip_y = root_y + math.sin(ang) * length
        wdt = 0.0022 * (0.7 + 0.6 * h2)
        # perpendicular in the face plane for quad width
        px, py = -math.sin(ang) * side, math.cos(ang)
        zr, zt = z + 0.023, z + 0.019
        quad = [(x - px * wdt, root_y - py * wdt, zr),
                (x + px * wdt, root_y + py * wdt, zr),
                (tip_x + px * wdt * 0.25, tip_y + py * wdt * 0.25, zt),
                (tip_x - px * wdt * 0.25, tip_y - py * wdt * 0.25, zt)]
        k = len(verts)
        verts += quad
        shade = 1.00 + 0.70 * h2                     # value variety
        col = base * shade * np.array([1.55, 1.42, 1.30])
        colors += [col * 0.8, col * 0.8, col * 1.12, col * 1.12]
        faces += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.12, double_sided=True, name="brow-strands")


def _tube_curve(points, radius, color, name, seg=10, taper=True,
                radius_fn=None, flatten=1.0):
    """Tube along a 3D curve (ear helix / antihelix ridges).
    v9: radius_fn(t) -> multiplier, so a cartilage rim can be
    thick where it rolls (top/back helix) and thin where it
    fades (ascending helix, lobe) instead of a uniform wire --
    uniform tubes were half of the ear's ring/target read.
    v10: flatten scales the x (outward) component of the cross-
    section, so a ridge can be a wide, low fold of cartilage
    instead of a round wire standing proud of the shell -- the
    round wire cross-section was the other half of the ring."""
    pts = [np.asarray(q, float) for q in points]
    verts, colors = [], []
    col = np.asarray(color, float)
    for i, c in enumerate(pts):
        if i == 0:
            tang = pts[1] - pts[0]
        elif i == len(pts) - 1:
            tang = pts[-1] - pts[-2]
        else:
            tang = pts[i + 1] - pts[i - 1]
        tang /= max(np.linalg.norm(tang), 1e-9)
        ref = np.array([1, 0, 0.0]) if abs(tang[0]) < 0.9 \
            else np.array([0, 0, 1.0])
        u = np.cross(ref, tang); u /= np.linalg.norm(u)
        w = np.cross(tang, u)
        t = i / max(len(pts) - 1, 1)
        rad = radius * (0.55 + 0.45 * math.sin(math.pi * t)) if taper \
            else radius
        if radius_fn is not None:
            rad *= radius_fn(t)
        for j in range(seg):
            a = 2 * math.pi * j / seg
            off = (u * math.cos(a) + w * math.sin(a)) * rad
            off = off * np.array([flatten, 1.0, 1.0])
            verts.append(c + off)
            colors.append(col * (0.88 + 0.18 * max(math.cos(a), 0)))
    faces = []
    for i in range(len(pts) - 1):
        for j in range(seg):
            j2 = (j + 1) % seg
            a0, b0 = i * seg + j, i * seg + j2
            a1, b1 = (i + 1) * seg + j, (i + 1) * seg + j2
            faces += [(a0, b0, b1), (a0, b1, a1)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.16, shininess=30, name=name)


def _ear_meshes(p: CharacterParams, side):
    """v4 ear: shell + helix rim tube + antihelix ridge + tragus +
    lobe + shadowed concha.  Before it was a flattened ellipsoid
    with a crescent slit -- no rim, so profile read as a scar."""
    w, *_ = _profile_at(np.array([-0.05]), p)
    # v10: ear seated outward (0.985 -> 1.06 of profile width).
    # At 0.985 the cup floor sat inside the cheek surface, so
    # the shell interior was covered by the head and only the
    # proud cartilage tubes showed -- the floating ring.  A
    # real ear stands off the skull (postauricular sulcus);
    # the whole cup must clear the cheek.
    # v11: 1.06 overshot -- front-on the ears stuck out
    # (all-xmax 0.789, 0.120 proud of the profile width).
    # Seated back to 1.015 and the helix stand-off trimmed
    # below; the cup floor still clears the cheek because the
    # v10 cup deform drops it relative to the rim, and every
    # part moves together so helix-concha depth is kept.
    # v12: 1.015 over-tucked (0.086 proud -- front-on the rim
    # nearly vanished into the cheek silhouette, losing the
    # postauricular stand-off a real ear has).  Rebalanced
    # part-way back to 1.032 with a touch of helix depth
    # restored below: proud ~0.10, between v10 and v11.
    # v15: sunk further into the (now narrower) cheek and
    # smaller -- the ear was a light disc + concentric tubes
    # floating on the cheek plane (the ring read)
    # v16: seated out a touch (0.985 -> 0.987) with a thicker
    # shell below -- sunk shell left the helix crescent
    # floating over cheek in profile; proud stays <0.04
    cx = side * (w[0] * 0.987)
    # v10: ear seated a touch lower/longer -- top toward brow
    # level, lobe toward nose-base level (the v9 ear sat high
    # and short, which helped it read as a stuck-on ring)
    cy, cz = -0.045 * p.head_length, -0.11
    s = p.ear_size * 0.84   # v15: smaller, calmer ear
    skin = np.asarray(p.skin, float)
    # v16: ear skin warmer/deeper to match v16 face -- the
    # pale shell disc against the cheek was half the ring read
    skin = (skin * 0.94 + skin.mean() * 0.06) * 0.97
    ear_col = skin * np.array([0.96, 0.88, 0.81])
    # v9: shell shrunk inside the helix path so the rolled rim
    # is the silhouette -- at v8 size the ellipsoid edge drew a
    # second ring outside the helix
    # v11: shell thinner in x (0.066 -> 0.058) with the seating
    # above, so the cup wall hugs the skull instead of adding
    # its own stand-off to the helix.
    # v16: shell wider in plane (z 0.132 -> 0.146) so it fills
    # out to the helix path -- in profile the helix crescent
    # floated detached beside a too-small oval disc
    outer = _sphere((cx, cy, cz), (0.066 * s, 0.194 * s, 0.146 * s),
                    tuple(ear_col * 0.94), seg=26, rings=20,
                    specular=0.12, name="ear")
    # v8 cup deform: rim pushed outward, centre sunk inward --
    # a flat ellipsoid read as a relief decal in profile; a cup
    # gives the helix something to stand proud OF and the
    # concha a floor to sit in (real depth, not paint).
    # v10: cup deepened at the centre (sink 0.020 -> 0.028,
    # rim lift 0.034 -> 0.018).  Measured v9: shell xmax 0.742
    # matched the helix (0.746) and the interior floor sat at
    # ~0.705, ABOVE the concha (0.677), antihelix (0.706) and
    # crura (0.692) -- the inner anatomy was buried inside the
    # shell and only the proud tube rings showed, over a flat
    # cheek-coloured disc.  Now the floor drops below the
    # concha/antihelix so they sit IN the cup, and a local dent
    # at the concha + a scapha valley inside the rim give the
    # interior real relief instead of painted rings.
    _rel = outer.verts - np.array([cx, cy, cz])
    _rim = np.clip((_rel[:, 1] / (0.194 * s)) ** 2
                   + (_rel[:, 2] / (0.146 * s)) ** 2, 0, 1)
    # v15: cup relief shallower -- deep rim/sunk centre shaded
    # as a bullseye even before the tubes were added
    _cup = 0.010 * _rim ** 2 - 0.020 * (1 - _rim) ** 1.5
    _concha_dent = 0.016 * np.exp(
        -(((_rel[:, 1] + 0.028 * s) / (0.085 * s)) ** 2
          + ((_rel[:, 2] - 0.040 * s) / (0.065 * s)) ** 2))
    _scapha = 0.007 * np.exp(-((np.sqrt(_rim) - 0.80) / 0.15) ** 2) \
        * _smoothstep((_rel[:, 1] / s + 0.06) / 0.10)
    # v13: shell de-ovalised -- lower shell narrows toward the
    # lobe and the top flattens, so the silhouette is an ear
    # (wide upper cup, tapered lower third), not an ellipse
    _lower = _smoothstep((-_rel[:, 1] / s - 0.02) / 0.16)
    _topflat = _smoothstep((_rel[:, 1] / s - 0.10) / 0.09)
    outer.verts = np.column_stack([
        outer.verts[:, 0]
        + side * (_cup - _concha_dent - _scapha) * s,
        outer.verts[:, 1] - 0.012 * s * _topflat
        * (_rel[:, 1] / (0.194 * s)),
        cz + _rel[:, 2] * (1 - 0.12 * _lower)
        - 0.010 * s * _lower])
    # v10 shell value zones (was one flat colour, colstd 0.0):
    # rim catches light, cup floor/scapha fall into warm shadow,
    # lower shell pinks toward the lobe.  Soft gradients, no
    # painted ring line.
    # v15: shade gradient flattened (0.68->1.04 was a painted
    # ring: dark centre, bright rim)
    # v16: centre deeper, rim less bright -- cup shadow reads
    # as depth, bright rim was tracing the oval silhouette
    _shade = 0.78 + 0.15 * _rim ** 1.5 - 0.04 * (_scapha / 0.007)
    _pink = _smoothstep((-_rel[:, 1] / s - 0.08) / 0.10)
    outer.colors = np.clip(
        ear_col[None, :] * _shade[:, None]
        * (1 + _pink[:, None] * np.array([0.06, -0.03, -0.05])),
        0, 255)
    m = rotation_matrix(yaw_deg=side * -14, pitch_deg=6, roll_deg=side * 7)
    pivot = np.array([cx, cy, cz])

    def tilt(mesh):
        mesh = mesh.transformed(m, (0, 0, 0))
        mesh.verts += pivot - (pivot @ m.T)
        return mesh

    outer = tilt(outer)
    # v9: canal shadow shrunk, lightened and moved forward/down
    # behind the tragus -- the v8 big dark ellipse sat at the
    # ear's centre and completed the target rings
    # v10: canal shadow lighter/smaller again (0.52 -> 0.62) --
    # with the cup floor dropped it is visible now, and a near-
    # black ellipse would restart the bullseye
    # v11: canal/concha sunk 0.006-0.008 with the closer
    # seating -- the cup floor recesses instead of the rim
    # standing further out, keeping helix-concha depth.
    inner = _sphere((cx - side * 0.004 * s, cy - 0.030 * s,
                     cz + 0.038 * s),
                    (0.018 * s, 0.044 * s, 0.030 * s),
                    # v16: canal shadow deeper -- one real dark
                    # point breaks the concentric-ring read
                    tuple(ear_col * 0.70), seg=22, rings=16,
                    specular=0.10, name="inner-ear")
    meshes = [outer, tilt(inner)]
    # helix: rim arc from top-front, around the back, to the lobe.
    # Ear plane is y (up) / z (front); x steps outward at the rim.
    # v9 de-targeting: the path is no longer a true ellipse --
    # the ascending (front) helix flattens toward the head, the
    # back rim bulges with a faint Darwin tubercle, the lower
    # rim tucks in toward the lobe, and rim depth (x) peaks at
    # the back instead of mid-arc.  Tube radius varies with it:
    # thin at the root/lobe, thickest where the rim rolls over
    # the top/back.
    # v10: oval broken harder -- the ascending (front) helix
    # flattens into the head (depth fades to 35% at the root),
    # the lower rim tucks and fades into the lobe, top is
    # flatter, back straighter; tube wider in plane but
    # flattened outward (a rolled rim, not a wire hoop).
    helix = []
    for i in range(25):
        t = i / 24
        # v15: arc shortened at both ends so the helix never
        # closes into a full oval ring around the concha
        ang = math.radians(108 - 225 * t)     # top -> back -> lower
        # v13: oval broken harder -- top flattened, back bulge
        # kept, lower rim tucks in much more toward the lobe
        # (upper/lower z-width ratio was still near-elliptical)
        ry = 0.180 * (1 + 0.055 * math.sin(2 * math.pi * t + 0.6)
                      - 0.110 * t ** 3
                      - 0.035 * math.exp(-((t - 0.30) / 0.13) ** 2))
        # v16: helix path just inside the widened shell edge
        # so the rim sits ON the shell, never beside it
        rz = 0.126 * (1 - 0.20 * math.exp(-((t - 0.02) / 0.14) ** 2)
                      + 0.08 * math.exp(-((t - 0.44) / 0.10) ** 2)
                      - 0.26 * _smoothstep((t - 0.74) / 0.26))
        # v11: rim stand-off trimmed (0.046+0.026 -> 0.040+0.022)
        # with the closer seating; the rim still rolls proud of
        # the concha floor by the v10 depth.
        # v12: a little stand-off restored (0.042+0.023) with
        # the rebalanced seating above.
        depth = 0.030 + 0.014 * math.sin(math.pi * min(t * 1.12, 1)) ** 1.5
        depth *= (0.35 + 0.65 * _smoothstep(t / 0.18)) \
            * (1 - 0.45 * _smoothstep((t - 0.82) / 0.18))
        helix.append((cx + side * depth * s,
                      cy - 0.012 * t * s + math.sin(ang) * ry * s,
                      cz + 0.010 * (1 - t) * s
                      + math.cos(ang) * rz * s))
    # v15: thinner, flatter, shell-valued rim -- a fold, not a hoop
    # v16: thinner/flatter still -- profile showed a detached
    # crescent wire beside the shell
    meshes.append(tilt(_tube_curve(
        helix, 0.011 * s, ear_col * 0.97, "ear-helix",
        radius_fn=lambda t: 0.35 + 0.65 * math.sin(
            math.pi * min(0.12 + t * 0.95, 1)) ** 1.3,
        flatten=0.45)))
    # v8 helix shadow groove: dark tube just inside the rim --
    # the AO line a real rolled helix casts into the scapha
    # v9: scapha only -- the groove now runs the upper/back arc
    # (t 0.10..0.68) and stops, thinner and lighter; a full
    # concentric ink ring inside the helix was the target read.
    # v10: groove shorter (helix[3:14]), thinner, lighter
    # (0.56 -> 0.70) and flattened -- the scapha valley is now
    # real shell geometry, so the ink line only hints at it
    # v13: groove shorter/lighter again -- the dark arc inside
    # the rim still completed the concentric-ring read in clay
    groove = [(x - side * 0.011 * s,
               cy + (y - cy) * 0.90, cz + (z - cz) * 0.88)
              for (x, y, z) in helix[5:11]]
    meshes.append(tilt(_tube_curve(groove, 0.0018 * s,
                                   ear_col * 0.94, "ear-helix-groove",
                                   flatten=0.6)))
    # antihelix: inner Y ridge
    # v9: centre shifted back/down off the ear centre, radii
    # uneven, depth proud mid-ridge and sinking at both ends,
    # radius tapering toward the antitragus -- a fold, not the
    # second ring of the target
    # v11: antihelix was too subtle to read (xmax 0.750, a
    # 0.040 gap under the helix, colour 123 vs shell rim).
    # It is the main inner fold: longer arc (y-ext 0.206 ->
    # ~0.23), prouder (depth +0.011, radius 0.016 -> 0.019,
    # flatten 0.5 -> 0.62 so it stands as a fold, still below
    # the helix), and lighter (0.88 -> 0.97) so its crest
    # catches the same light as the rim.
    anti = []
    for i in range(17):
        t = i / 16
        # v15: antihelix stops mid-ear (was a full C mirroring
        # the helix -- the second concentric ring)
        ang = math.radians(92 - 150 * t)
        # v12: +0.002 outward so the antihelix-helix gap stays
        # ~0.020 as the rim stand-off is restored above
        # v13: antihelix radii/depth modulated along the arc --
        # a constant-radius C was the second target ring
        _amod = 1 + 0.10 * math.sin(2 * math.pi * t + 0.9) \
            - 0.16 * t ** 2
        anti.append((cx + side * (0.024 + 0.014 * math.sin(math.pi * t)
                                  - 0.006 * t ** 2) * s,
                     cy - 0.008 + math.sin(ang) * 0.113 * _amod * s,
                     cz - 0.020 + math.cos(ang) * 0.066
                     * (2 - _amod) * s))
    # v10: antihelix wider in plane, flattened outward -- a
    # fold standing over the dropped cup floor, not a wire arc
    meshes.append(tilt(_tube_curve(
        anti, 0.008 * s, ear_col * 0.98, "ear-antihelix",
        radius_fn=lambda t: 1.0 - 0.55 * t, flatten=0.42)))
    # tragus (front flap over the canal) + lobe (soft bottom)
    # v9: tragus taller/narrower (a flap, not a ball)
    # v10: tragus/lobe sunk and merged into the shell (v9 lobe
    # xmax 0.753 was the proudest point of the ear, a pendant
    # ball hanging off the ring)
    # v11: tragus was a symmetric oval disc (back/front y-ext
    # 0.104/0.104).  A real tragus is a triangular flap: thick
    # base at the front, tapering to a point that reaches back
    # over the canal.  Longer in z (0.026 -> 0.034, tip over
    # the canal at cz+0.04), then deformed: height and
    # thickness taper toward the back tip, the tip bends a
    # touch outward, and the front base sinks into the shell.
    _trag_c = np.array([cx + side * 0.028 * s, cy - 0.015,
                        cz + 0.076 * s])
    _trag = _sphere(tuple(_trag_c),
                    (0.020 * s, 0.056 * s, 0.034 * s),
                    tuple(ear_col * 0.98),
                    seg=18, rings=14, specular=0.16,
                    name="ear-tragus")
    _trel = _trag.verts - _trag_c
    _back = _smoothstep((-_trel[:, 2] / (0.034 * s) + 0.55) / 1.1)
    _trag.verts = _trag_c + np.column_stack([
        _trel[:, 0] * (1 - 0.45 * _back)
        + side * 0.010 * s * _back ** 2
        - side * 0.008 * s * (1 - _back) ** 2,
        _trel[:, 1] * (1 - 0.52 * _back) - 0.006 * s * _back,
        _trel[:, 2] - 0.006 * s * _back ** 2])
    # value falloff toward the tip so the point reads as thin
    # cartilage, not a cut edge
    _trag.colors = np.clip(
        _trag.colors * (1 - 0.16 * _back)[:, None], 0, 255)
    meshes.append(tilt(_trag))
    # v8 lobe: bigger, lower, thicker -- a fleshy pendant below
    # the antitragus, not a bump on the shell edge
    # v13: lobe longer/thinner and seated higher into the shell
    # -- a round pendant ball under the ring; real lobes merge
    # v16: higher/shorter/thicker -- profile still showed a
    # separate ball hanging below the shell oval
    meshes.append(tilt(_sphere(
        (cx + side * 0.016 * s, cy - 0.146 * s, cz + 0.010 * s),
        (0.028 * s, 0.060 * s, 0.042 * s), tuple(ear_col * 1.0),
        seg=16, rings=12, specular=0.12, name="ear-lobe")))
    # v5 ear anatomy: concha bowl (deep shadowed cup the canal
    # sits in), antihelix bifurcation (the Y fork at the top),
    # antitragus bump opposite the tragus, lobe crease shadow.
    # v9: concha bowl offset forward (toward the tragus/canal)
    # and down, smaller -- off-centre, so no bullseye
    # v10: concha lighter (0.42 -> 0.55) -- visible in the
    # dropped cup now, so it shades as a bowl, not a black disc
    # v12: concha +0.002 outward with the rim, so helix-concha
    # depth stays at the v11 value instead of growing
    meshes.append(tilt(_sphere(
        (cx - side * 0.008 * s, cy - 0.028 * s, cz + 0.040 * s),
        (0.018 * s, 0.040 * s, 0.031 * s), tuple(ear_col * 0.66),
        seg=18, rings=14, specular=0.08, name="ear-concha")))
    # v10 crus of helix: the ridge that crosses the concha and
    # divides cymba from the bowl -- it breaks the concha
    # ellipse into two unequal compartments, as in real anatomy
    crus_h = [(cx + side * (0.026 - 0.008 * (i / 6)) * s,
               cy + (0.012 - 0.030 * (i / 6)) * s,
               cz + (0.078 - 0.085 * (i / 6)) * s) for i in range(7)]
    meshes.append(tilt(_tube_curve(
        crus_h, 0.006 * s, ear_col * 0.93, "ear-crus-helix",
        radius_fn=lambda t: 1.0 - 0.45 * t, flatten=0.55)))
    # v9: crura unequal -- superior crus longer, reaching toward
    # the helix; inferior shorter; both taper and sink outward
    # v10: crura sunk, shortened, curved and flattened -- v9
    # they printed as two straight clock-hand spikes across the
    # empty shell (tips visible where the shell fell away)
    for sgn, nm, reach in ((1, "ear-crus-upper", 0.52),
                           (-1, "ear-crus-lower", 0.36)):
        crus = []
        for i in range(9):
            t = i / 8
            crus.append((cx + side * (0.018 - 0.008 * t) * s,
                         cy + (0.070 + 0.058 * reach * t
                               + 0.010 * math.sin(math.pi * t)) * s,
                         cz + (-0.018 + sgn * 0.056 * reach * t
                               + 0.008 * math.sin(math.pi * t)) * s))
        meshes.append(tilt(_tube_curve(
            crus, 0.007 * s, ear_col * 0.93, nm,
            radius_fn=lambda t: 1.0 - 0.55 * t, flatten=0.45)))
    # v13: antitragus smaller/sunk -- it showed as a loose
    # ball at the antihelix foot in profile
    meshes.append(tilt(_sphere(
        (cx + side * 0.022 * s, cy - 0.102 * s, cz - 0.045 * s),
        (0.017 * s, 0.025 * s, 0.022 * s), tuple(ear_col * 0.98),
        seg=14, rings=10, specular=0.16, name="ear-antitragus")))
    crease = [(cx + side * 0.038 * s, cy - 0.140 * s,
               cz + (0.045 - 0.07 * i / 6) * s) for i in range(7)]
    meshes.append(tilt(_tube_curve(crease, 0.0035 * s,
                                   ear_col * 0.82, "ear-lobe-crease",
                                   flatten=0.6)))
    # v10: _sphere winding faces inward, so the renderer culled
    # the shell's outer surface -- the cup interior never
    # rendered at all and only the proud tubes showed over the
    # cheek (the floating ring, in every version).  Ear parts
    # are thin cartilage; render both sides.
    for m in meshes:
        m.double_sided = True
    return meshes


def _hair_mesh(p: CharacterParams, around=128, rows=40):
    """Hair cap swept from crown to an angle-dependent hairline
    (front fringe, temple, sideburn, nape), offset off the skull."""
    verts, colors = [], []
    base = np.asarray(p.hair_color, float)
    for i in range(rows + 1):
        t = i / rows
        for j in range(around):
            a = 2 * math.pi * j / around
            ca, sa = math.cos(a), math.sin(a)
            # hairline by direction: front high, sides mid, back low
            # v14: hairline lower overall -- v13 forehead was the
            # largest plane on the face and pushed eyes down-page
            # v15: centre dip eased -- it made one smooth helmet
            # arc across the forehead; locks now break the edge
            # v16: shell edge raised a touch more (-0.075 ->
            # -0.066) so the fringe silhouette is the varied
            # lock tips with forehead showing in the gaps
            # between them, not the shell rim itself
            front_h = p.hairline - 0.066 - 0.018 * math.exp(-(sa / 0.28) ** 2) \
                * max(ca, 0)
            side_h = 0.10
            back_h = -0.14
            if ca >= 0:
                hl = side_h + (front_h - side_h) * ca ** 1.4
            else:
                hl = side_h + (back_h - side_h) * (-ca) ** 1.2
            # sideburn point in front of the ear, tapering
            hl -= 0.16 * math.exp(-((abs(sa) - 0.92) / 0.10) ** 2) * \
                math.exp(-((ca - 0.38) / 0.22) ** 2)
            # v4 temple recession: hairline corners pull back/up
            hl += 0.055 * math.exp(-((abs(sa) - 0.78) / 0.16) ** 2) * \
                max(ca, 0)
            # v4 nape point: centre back dips to a soft point
            hl -= 0.09 * math.exp(-(sa / 0.20) ** 2) * max(-ca, 0) ** 2
            # lock scallops along the fringe edge (not a straight
            # helmet rim): two frequencies, front-weighted.
            # v7: amplitudes up -- v6 rim still read as a bowl cut
            # v8: third incommensurate frequency + deeper notches
            # so the front edge is irregular strand tips, and the
            # scallops reach further around the temples
            # v10: scallop amplitudes cut ~40% -- at close zoom
            # the v9 edge was a regular sawtooth of triangular
            # teeth.  The shell edge is calmer now and the wider
            # overlapping lock tips (below) carry the fringe
            # silhouette, as groomed hair does.
            # v15: v14 halving went too far -- one unbroken rim.
            # Low-frequency irregularity only (2-3 broad notches
            # across the fringe, no sawtooth teeth): the edge
            # height now genuinely varies lock to lock.
            # v16: scallops deeper -- v15 edge still traced one
            # smooth diagonal sweep across the forehead
            hl += 0.030 * math.sin(sa * 5.3 + 1.0) * max(ca, 0) ** 2
            hl += 0.016 * math.sin(sa * 11 - 0.4) * max(ca, 0) ** 2
            hl -= 0.032 * max(math.sin(sa * 9 + 0.8), 0) ** 3 * max(ca, 0) ** 2
            # v15: arch up over the ear -- the straight side rim
            # at side_h was the helmet's lower edge in profile
            hl += 0.10 * math.exp(-((abs(sa) - 0.97) / 0.13) ** 2) \
                * math.exp(-((ca + 0.05) / 0.30) ** 2)
            # v6 side-swept fringe, v7 stronger: hairline runs
            # diagonally (higher on the parting side, lower
            # across), so the fringe is a sweep, not a bowl rim
            hl += 0.20 * sa * max(ca, 0) ** 2
            hl -= 0.070 * max(-sa, 0) ** 2 * max(ca, 0) ** 2
            y = 1.12 + (hl - 1.12) * (t ** 0.92)
            y += 0.030 * (1 - t) ** 2   # v7 crown dome, not flat disc
            w, front, back, zc = _profile_at(np.array([min(y, 1.10)]), p)
            s_ = 0.5 + 0.5 * ca
            depth = back[0] + (front[0] - back[0]) * s_ ** 1.5
            off = (0.048 + 0.040 * p.hair_volume) * \
                (0.55 + 0.45 * math.sin(min(t * 1.15, 1) * math.pi / 2))
            # v7: shell tapers thin at the edge (a cap has uniform
            # thickness and a hard rim; hair thins to the tips)
            # v8: thinner still at the front edge, where the
            # separate locks now carry the silhouette
            # v15: edge thins harder/earlier -- a thick uniform
            # rim is a helmet edge, thin tips are hair
            off *= 1 - (0.52 + 0.22 * max(ca, 0) ** 2) \
                * _smoothstep((t - 0.68) / 0.32)
            # H2 back volume: occipital bulge + nape taper so the
            # back is a rounded mass, not a flat cap panel
            back_w = max(-ca, 0) ** 1.5
            off += back_w * (0.055 * math.sin(min(t * 1.25, 1) * math.pi)
                             + 0.020 * t) * (0.6 + 0.4 * p.hair_volume)
            # v4 side parting: a groove line over the left temple
            # (sa ~ +0.42, upper rows) where hair falls away both
            # sides -- geometry dip + dark scalp line in colour
            part = math.exp(-((sa - 0.42) / 0.055) ** 2) * \
                math.exp(-((y - 0.86) / 0.30) ** 2) * max(ca, -0.2)
            off -= 0.016 * part
            # v9 crown masses: hair is 3-5 large directional
            # volumes with valleys between them, not one shell of
            # even thickness.  Low-frequency asymmetric lobes
            # (strongest over the crown/front, fading at the
            # hairline edge) break the cap silhouette; the v8
            # crown was a smooth dome with a scalp ring at the
            # apex (see apex closure below).
            _mass_env = math.sin(min(t * 1.35, 1) * math.pi) \
                * (0.45 + 0.55 * max(ca, 0))
            # v10: masses stronger (front-on the crown was still
            # one smooth dome silhouette) plus a front quiff lift
            # biased to the parting side -- groomed volume is
            # highest where hair leaves the parting and falls
            # across, not evenly over the skull
            off += (0.046 * math.sin(a * 3 + 0.8)
                    + 0.026 * math.sin(a * 5 - 1.9)
                    + 0.016 * math.sin(a * 2 - 0.5)) * _mass_env \
                * (0.6 + 0.4 * p.hair_volume)
            # v12: front quiff lift eased and broadened
            # (0.034/sigma 0.18 -> 0.024/0.23) -- with the v11
            # crest it stacked into a quiff-like peak front-on
            off += 0.024 * math.exp(-((y - 0.98) / 0.23) ** 2) \
                * max(ca, 0) ** 2 * (0.55 + 0.45 * sa) \
                * (0.6 + 0.4 * p.hair_volume)
            # v11 crown crest: front-on the silhouette was a
            # symmetric dome (right-left top mean -0.0002, peak
            # at x 0.000) -- radial masses cannot break that,
            # they only thicken the shell.  Groomed volume peaks
            # off-centre where hair leaves the parting (sa~+0.38)
            # and falls lower on the opposite side, so lift y
            # itself there and dip it across, gated to the crown
            # rows and front/top so the hairline is untouched.
            # env fades at the apex rows: there x converges to
            # the centre, so a sa-dependent lift would print as
            # a spike at x~0 instead of an off-centre crest
            # v12: crest read quiff-like (right-left +0.0179,
            # narrow peak).  Lower and much broader -- a swept
            # mass, not a peak: amplitude 0.055 -> 0.030, crest
            # sigma 0.42 -> 0.56, opposite dip softened, env
            # widened.  Asymmetry kept, height shared across
            # the crown instead of stacked at the parting.
            # v13: crest broader/lower still and env widened --
            # clay crown still peaked to a point at centre
            # (peak-sharp 0.048, plateau only 0.10 wide)
            _crest_env = math.exp(-((t - 0.18) / 0.28) ** 2) \
                * (0.55 + 0.45 * max(ca, 0)) \
                * _smoothstep(t / 0.08)
            _crest = math.exp(-((sa - 0.38) / 0.56) ** 2) \
                - 0.38 * math.exp(-((sa + 0.52) / 0.48) ** 2) - 0.20
            y += 0.028 * _crest * _crest_env \
                * (0.6 + 0.4 * p.hair_volume)
            off += 0.010 * _crest * _crest_env \
                * (0.6 + 0.4 * p.hair_volume)
            # v5 clump relief: hair falls in locks, not a shell --
            # two ridge frequencies swept back from the hairline
            # displace the surface so clumps catch light/shadow
            # as geometry (colour bands alone read as stripes)
            # v9: phase warp strengthened and groove depth
            # modulated by a low-frequency envelope, so groove
            # spacing/depth vary around the head (even grooves
            # read as a manufactured shell)
            # v10: clump frequency 17 -> 13 (broader clumps,
            # fewer manufactured stripes) with deeper relief
            sweep_g = a * 8 + y * 4.0 + 4.2 * math.sin(a * 3 + y * 2.0)
            clump = 0.5 + 0.5 * math.sin(sweep_g)
            _groove_env = 0.55 + 0.45 * math.sin(a * 4 + 1.1)
            # v7: broader locks with real grooves between them
            # v8: groove depth up front-weighted (the front read
            # as one shell; sides/back keep v7 relief)
            _front_w = 0.55 + 0.85 * max(ca, 0) ** 2
            # v15: clump relief deeper -- smooth shell + sheen
            # was the plastic helmet surface
            # v16: deeper again, grooves especially -- sculpted
            # masses need shadow valleys between them
            off += (0.034 * clump ** 2 - 0.024 * (1 - clump) ** 2
                    + 0.001 * math.sin(a * 57 - y * 9.0)) \
                * (0.35 + 0.65 * t) * (1 - 0.7 * part) * _front_w \
                * _groove_env
            # fringe tips separate near the hairline edge
            if t > 0.86:
                off += 0.016 * math.sin(a * 41 + 1.2) * (t - 0.86) / 0.14 \
                    * (0.4 + 0.6 * max(ca, 0))
            x = (w[0] + off) * sa
            z = zc[0] + (depth + off) * ca
            # v10 directional flow: front crown sheared toward
            # the fall side (-x, away from the parting) most at
            # mid-height -- radial offset alone keeps every
            # vertex on a shell of revolution, which is the cap
            # read; groomed hair travels sideways as it falls
            x -= 0.075 * math.sin(math.pi * t) * max(ca, 0) ** 1.5 \
                * (0.6 + 0.4 * p.hair_volume)
            # v9 apex closure: top rows converge to a dome point
            # instead of ending in an open ring the scalp poked
            # through (visible skin ring at the crown in v8).
            # The dome also LIFTS over the skull crown (peak
            # lift at t~0.10): converging alone made a spike
            # whose sides the broad head crown still pierced.
            # v11: symmetric dome lift eased 0.080 -> 0.058; the
            # off-centre crest above carries the crown height
            # now, so the top is a swept mass, not a dome cap.
            # v13: dome lift lower/wider, apex convergence
            # gentler with almost no centre bonus -- the old
            # 0.40 shrink + 0.020 bonus stacked into the clay
            # spike at x~0; top is now a broad plateau
            y += 0.052 * math.exp(-((t - 0.12) / 0.17) ** 2)
            if t < 0.10:
                _apex = 0.58 + 0.42 * (t / 0.10)
                x *= _apex
                z = zc[0] + (z - zc[0]) * _apex
                y += 0.004 * (1 - t / 0.10)
            # v13: soft crown cap -- groomed hair tops out as a
            # broad mass, not the dome's mathematical apex.
            # Compress only the top 0.04 of y; hairline and
            # shoulders are untouched, peak becomes a plateau.
            if y > 1.150:
                y = 1.150 + (y - 1.150) * 0.68
            verts.append((x, y * p.head_length, z))
            # strand clumps: fine bands swept back from the parting
            # v5: bands phase-locked to the clump relief above,
            # plus a broad anisotropic sheen band across the crown
            # and per-lock value variety (some locks warmer)
            # v10: colour sweep matches the broader geometry
            # clumps; band contrast down, per-clump value patches
            # up, fine stripe nearly gone -- value comes from
            # clump masses, not stripes
            sweep = a * 8 + y * 4.0 + 4.2 * math.sin(a * 3 + y * 2.0)
            band = 0.84 + 0.24 * (0.5 + 0.5 * math.sin(sweep)) ** 1.4
            band *= 0.92 + 0.16 * (0.5 + 0.5 * math.sin(a * 9 - y * 4))
            band *= 0.94 + 0.12 * (0.5 + 0.5
                                   * math.sin(a * 5 - y * 3 + 1.3))
            # v9: fine stripe frequency halved (it printed as
            # manufactured striping); broad lock value carries it
            band *= 0.98 + 0.04 * math.sin(a * 57 - y * 9.0)
            # v9: anisotropic sheen band broken by the clumps it
            # crosses and tilted with the sweep -- an unbroken
            # band reads as plastic, not hair
            # v10: sheen tilted more with the fall, narrower, and
            # gated harder by clump ridges (valleys stay dark)
            _cl = 0.5 + 0.5 * math.sin(sweep)
            sheen = math.exp(-((y - 0.94 - 0.10 * sa) / 0.13) ** 2) \
                * (0.4 + 0.6 * max(ca, 0)) * (0.25 + 0.75 * _cl ** 2)
            warm = 1.0 + 0.25 * max(ca, 0) * t
            col = base * band * np.array([warm, warm * 0.96, 0.94])
            # v15: sheen eased -- unbroken glossy band = plastic
            col = col * (1 - 0.13 * sheen) + \
                np.array([104, 78, 56.0]) * 0.13 * sheen
            col *= (1 - 0.72 * part)          # scalp shadow in parting
            # warm rim at the hairline edge (backlit thin hair)
            edge = _smoothstep((t - 0.90) / 0.10)
            col = col * (1 - 0.30 * edge) + \
                np.array([96, 62, 40.0]) * 0.30 * edge
            colors.append(col)
    faces = []
    for i in range(rows):
        for j in range(around):
            j2 = (j + 1) % around
            a0, b0 = i * around + j, i * around + j2
            a1, b1 = (i + 1) * around + j, (i + 1) * around + j2
            faces += [(a0, a1, b1), (a0, b1, b0)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                # v16: matte-er -- glossy shell = plastic helmet
                specular=0.06, shininess=10, name="hair")


def _hair_lock(p, pts, width, shade, z_off=0.0):
    """One tapered hair lock: a ribbon riding the skull
    surface, tip pointed.  v7: separate locks over the shell
    are what break the cap read -- the silhouette becomes
    overlapping tips at varied heights, not one smooth rim.
    v9: 3 -> 5 columns with an asymmetric ridge, so a lock has
    a lit face, a shadow face and a highlight line like a real
    clump instead of a flat slash.
    v12: 5 -> 7 columns and the authored 3-4 path points are
    Catmull-Rom resampled x3 (10 rows, temple 7).  The v11
    ribbon was 4 rows x 5 cols: at close zoom each segment
    was one flat facet with a hard bend at every row joint
    (bend ~19 deg/segment, segment ~0.124 long) -- the shard
    read.  Subdivision spreads the same authored curve, width
    taper, colour gradient and skull wrap over 3x the rows,
    so bends, facet size and per-row colour steps all shrink
    together; endpoints and tip arc are unchanged."""
    base = np.asarray(p.hair_color, float)
    verts, colors = [], []
    # Catmull-Rom through the authored points (endpoints
    # duplicated), 3 samples per segment
    _ext = [pts[0]] + list(pts) + [pts[-1]]
    _dense = []
    for _i in range(len(pts) - 1):
        _p0, _p1, _p2, _p3 = _ext[_i:_i + 4]
        for _k in range(3):
            _u = _k / 3
            _dense.append(tuple(
                0.5 * ((2 * _p1[d])
                       + (-_p0[d] + _p2[d]) * _u
                       + (2 * _p0[d] - 5 * _p1[d] + 4 * _p2[d]
                          - _p3[d]) * _u ** 2
                       + (-_p0[d] + 3 * _p1[d] - 3 * _p2[d]
                          + _p3[d]) * _u ** 3)
                for d in range(2)))
    _dense.append(pts[-1])
    pts = _dense
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        t = i / (n - 1)
        w, front, back, zc = _profile_at(
            np.array([min(y, 1.10)]), p)
        frac = min(abs(x) / max(float(w[0]), 0.05), 0.985)
        cos_a = math.sqrt(max(1 - frac ** 2, 0.0))
        depth = float(back[0]) + (float(front[0])
                                  - float(back[0])) \
            * (0.5 + 0.5 * cos_a) ** 1.5
        # v10: locks ride higher off the shell (0.052 -> 0.054)
        # -- v9 roots sank into the shell and printed as dark
        # incised slashes instead of clumps lying over it
        # v13: locks sunk into the shell (ride 0.054 -> 0.040,
        # mound edges buried below) -- a flat ribbon over the
        # shell either floats as a shard or fragments where it
        # dives through the relief, and its flat normals shade
        # against the curved shell whatever the albedo.  Sunk,
        # roots merge into the shell mass and only the clump
        # ridge + tip emerge, mostly at the hairline where
        # the shell thins: fringe silhouette without slashes
        # across the crown.
        # v15: locks lift toward the tip instead of sinking --
        # v13 burial made them invisible and left the shell rim
        # as the only fringe silhouette (the helmet edge)
        z = float(zc[0]) + depth * cos_a + 0.050 \
            + 0.004 * t ** 2 + z_off
        # ribbon across-direction: perpendicular to travel in xy
        # v12: central difference on the dense path, so the
        # ribbon frame rotates gradually instead of snapping
        # at each authored joint
        _a = pts[max(i - 1, 0)]
        _b = pts[min(i + 1, n - 1)]
        dx, dy = _b[0] - _a[0], _b[1] - _a[1]
        ln = max(math.hypot(dx, dy), 1e-9)
        px, py = -dy / ln, dx / ln
        # v8: tips taper to a point (0.82 -> 0.94) and the
        # centre ridge stands higher over darker edges, so each
        # lock reads as a strand bundle, not a flat ribbon
        # v9: taper eased (0.94 -> 0.88, less needle) and the
        # cross-section is 5 columns with the ridge offset
        # toward the key-light side
        # v10: taper eased again (0.88 -> 0.70, blunt clump tip
        # not a needle), cross-section flattened and its value
        # contrast cut (ridge/edge 1.34/0.74 -> 1.16/0.90): at
        # close zoom v9 locks were dark slashes with a bright
        # centre line -- a real clump is a soft mass with a
        # gentle highlight, edges feathering into neighbours
        # v11: still faceted shards at close zoom (cross-section
        # slope discontinuity 0.849, colour step 3.16, straight
        # cut tip, flat ribbon floating over a curved skull).
        # Width now swells and tapers on one smooth curve,
        # the cross-section is a shallow cosine-like arc with
        # gentler value steps, each column wraps part-way
        # around the skull profile at its own x (edges drop
        # toward the shell instead of hovering in one plane),
        # and edge columns pull back near the tip so the tip
        # is an arc with the centre longest, not a straight
        # shard edge.  (v12 subdivides this ribbon -- see
        # the docstring.)
        # v13: blunter tip (taper 0.68 -> 0.56) -- pointed
        # shard tips were the slash endpoints at close zoom
        # v15: tip taper back up (0.56 blunt slab -> strand tip)
        # v16: taper up again with narrower locks -- strand
        # tips with forehead gaps between, not slab ends
        hw = width * (1 - 0.70 * t ** 2) * (0.84 + 0.16
                                            * math.sin(math.pi
                                                       * min(t * 1.35, 1)))
        # travel direction, for the tip arc pull-back
        tx, ty = -py, px
        if ty > 0:      # travel runs downward (root -> tip)
            tx, ty = -tx, -ty
        # v12: 7 columns on one shallow arc (relief and shade
        # both sampled smoothly, ridge just off-centre toward
        # the key light) -- no single column pair carries the
        # whole slope or value step any more
        # v13: mound cross-section -- edge columns drop well
        # below the shell surface, ridge stands proud, shade
        # near-flat across (relief + dark edges printed each
        # ribbon as a folded shard with an ink outline)
        for k, (ox, oz, sh) in enumerate(((-1.00, -0.0230, 1.010),
                                          (-0.67, -0.0100, 1.025),
                                          (-0.33, 0.0015, 1.042),
                                          (0.03, 0.0070, 1.052),
                                          (0.36, 0.0015, 1.042),
                                          (0.68, -0.0100, 1.027),
                                          (1.00, -0.0230, 1.012))):
            vx = x + px * hw * ox
            vy = y + py * hw * ox
            # skull wrap: profile depth at this column's x,
            # applied at 28% and capped, so edges feather in
            # without the cross-section curvature itself
            # printing as facets between the columns
            _frac = min(abs(vx) / max(float(w[0]), 0.05), 0.985)
            _cos = math.sqrt(max(1 - _frac ** 2, 0.0))
            _dep = float(back[0]) + (float(front[0])
                                     - float(back[0])) \
                * (0.5 + 0.5 * _cos) ** 1.5
            _wrap = 0.28 * ((float(zc[0]) + _dep * _cos)
                            - (z - 0.050 - 0.004 * t ** 2 - z_off))
            _wrap = max(min(_wrap, 0.004), -0.011)
            _pull = 0.040 * ox ** 2 * t ** 4
            # cross-section relief scales with the local width,
            # so the narrowing tip keeps the same shallow arc
            # instead of steepening into a folded shard
            verts.append((vx - tx * _pull,
                          (vy - ty * _pull) * p.head_length,
                          z + oz * min(hw / max(width, 1e-6), 1.0)
                          + _wrap))
            # v9: locks lifted toward the shell's sheened value
            # -- at v8 shade they printed as black slashes
            # v10: lifted further and root-shadowed (dark where
            # the clump leaves the shell, lighter along its
            # length) so overlap reads as layering, not ink
            # v12: lifted into the shell's value range
            # (1.12 -> 1.20, root shadow 0.85 -> 0.92) -- even
            # subdivided, a ribbon far darker than the shell
            # under it reads as a cut-out shard by silhouette
            # v13: lock albedo now samples the SHELL's own
            # band/sheen field at the same (angle, y), so a
            # clump carries the local shell value -- bright in
            # the sheen band, dark in the valleys -- instead of
            # one flat value that contrasts with the shell
            # wherever they differ.  (Measured v12 lock albedo
            # already sat ABOVE shell front mean, ratio 1.07:
            # the slash was local value mismatch + silhouette,
            # not dark paint.)  Layer shade still separates
            # overlapping clumps by a few percent.
            _sa = max(min(vx / max(float(w[0]), 0.05), 1.0), -1.0)
            _a = math.atan2(_sa, cos_a)
            _sweep = _a * 8 + y * 4.0 \
                + 4.2 * math.sin(_a * 3 + y * 2.0)
            _band = 0.84 + 0.24 * (0.5 + 0.5
                                   * math.sin(_sweep)) ** 1.4
            _band *= 0.92 + 0.16 * (0.5 + 0.5
                                    * math.sin(_a * 9 - y * 4))
            _band *= 0.94 + 0.12 * (0.5 + 0.5
                                    * math.sin(_a * 5 - y * 3 + 1.3))
            _band *= 0.98 + 0.04 * math.sin(_a * 57 - y * 9.0)
            _cl = 0.5 + 0.5 * math.sin(_sweep)
            _sheen = math.exp(-((y - 0.94 - 0.10 * _sa) / 0.13) ** 2) \
                * (0.4 + 0.6 * cos_a) * (0.25 + 0.75 * _cl ** 2)
            _warm = 1.0 + 0.25 * cos_a * t
            col = base * _band * np.array(
                [_warm, _warm * 0.96, 0.94])
            col = col * (1 - 0.13 * _sheen) + \
                np.array([104, 78, 56.0]) * 0.13 * _sheen
            col = col * shade * sh * 1.06 * (0.96 + 0.04 * t)
            col = col * (1 - 0.14 * t) + \
                np.array([96, 64, 42.0]) * 0.14 * t  # warm tip
            colors.append(col)
    faces = []
    for i in range(n - 1):
        for k in range(6):
            a0, b0 = 7 * i + k, 7 * i + k + 1
            a1, b1 = 7 * (i + 1) + k, 7 * (i + 1) + k + 1
            faces += [(a0, b0, b1), (a0, b1, a1)]
    # v11: softer specular (0.16/36 -> 0.09/16) -- a tight
    # glint on a ribbon prints one bright facet per segment;
    # hair sheen is a broad band along the clump.
    # v12: eased again (0.09/16 -> 0.07/12) now that facets
    # are small -- sheen should travel along the clump, not
    # sparkle per quad.
    # v13: reversed -- matte locks (0.07/12) over a sheened
    # shell (0.28/22) printed as dark slashes wherever the
    # shell caught light and the lock did not.  Specular now
    # sits between, so clump and shell share one sheen band.
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                # v16: matched to the matte-er shell
                specular=0.06, shininess=12, double_sided=True,
                name="hair-lock")


def _hair_locks(p):
    """v7 lock set: diagonal fringe locks sweeping from the
    parting (x+) down across.  Tip heights vary lock to lock.
    v8: main locks narrower at varied widths/depths, plus a
    second shorter layer offset between them and two temple
    locks -- overlapping strand tips at three depths are what
    break the shell read from the front."""
    # v10: locks ~20% wider with more curved paths (roots
    # further toward the parting, mid-points bowed) so clumps
    # overlap and cover the shell front instead of striping it;
    # parallel straight ribbons were the slash read
    # v13: locks wider, shade range compressed toward the
    # shell, path bends/root offsets varied harder -- parallel
    # equal-dark ribbons at one diagonal angle were the slash
    # pattern at close zoom
    # v14: 18 broad sculpted masses, not 24 ribbons -- fragments
    # and slivers are gone because each mass overlaps its neighbour
    # v15: tip heights/depths vary much harder lock to lock --
    # near-equal tips at one diagonal were the helmet rim
    # v16: locks narrower with wider width/tip variance and
    # x jitter, so neighbouring masses differ and forehead
    # shows in real gaps between tips; sweep direction and
    # lock count unchanged (identity)
    locks = []
    for i in range(5):
        x_tip = -0.44 + i * 0.20 + 0.018 * math.sin(i * 3.3 + 0.6)
        sweep_t = (x_tip + 0.44) / 0.80
        # v15 iter: tips raised/widened -- tips hanging below
        # the shell edge with gaps read as brown shards
        y_tip = p.hairline - 0.145 + 0.20 * sweep_t \
            + 0.058 * math.sin(i * 2.4 + 0.7)
        bend = 0.026 * math.sin(i * 1.9 + 0.5)
        root_dx = 0.21 + 0.036 * math.sin(i * 2.6 + 1.1)
        pts = [(x_tip + root_dx, 0.96),
               (x_tip + 0.10 + bend, 0.81),
               (x_tip + 0.02 - bend, (0.81 + y_tip) / 2),
               (x_tip, y_tip)]
        locks.append(_hair_lock(
            p, pts, 0.096 + 0.030 * math.sin(i * 1.7 + 0.4),
            0.92 + 0.07 * math.sin(i * 1.9),
            z_off=0.013 * math.sin(i * 2.9)))
    # second layer: shorter, narrower, sitting proud of the
    # main locks, tips landing between theirs
    for i in range(4):
        x_tip = -0.34 + i * 0.20 + 0.015 * math.cos(i * 2.8)
        sweep_t = (x_tip + 0.44) / 0.80
        y_tip = p.hairline - 0.090 + 0.20 * sweep_t \
            + 0.052 * math.sin(i * 3.1 + 2.0)
        bend = 0.022 * math.cos(i * 2.3 + 0.8)
        pts = [(x_tip + 0.18 + 0.028 * math.cos(i * 2.9), 0.98),
               (x_tip + 0.08 + bend, 0.85),
               (x_tip + 0.015 - bend, (0.85 + y_tip) / 2),
               (x_tip, y_tip)]
        locks.append(_hair_lock(
            p, pts, 0.070 + 0.018 * math.cos(i * 2.2),
            0.98 + 0.06 * math.cos(i * 1.6),
            z_off=0.012 + 0.007 * math.sin(i * 2.7)))
    # v10 underlayer: wide, darker clumps behind the main
    # fringe, tips landing lower between them -- fills the
    # gaps the sawtooth shell edge used to show through
    for i in range(4):
        x_tip = -0.42 + i * 0.22 + 0.014 * math.sin(i * 3.0 + 1.2)
        sweep_t = (x_tip + 0.44) / 0.80
        y_tip = p.hairline - 0.160 + 0.18 * sweep_t \
            + 0.048 * math.sin(i * 2.8 + 1.9)
        pts = [(x_tip + 0.16, 0.92), (x_tip + 0.08, 0.79),
               (x_tip + 0.02, (0.79 + y_tip) / 2),
               (x_tip, y_tip)]
        locks.append(_hair_lock(
            p, pts, 0.088 + 0.016 * math.sin(i * 2.1),
            0.88 + 0.06 * math.cos(i * 1.8), z_off=-0.004))
    # v9 crown sweep locks: wide clumps starting high on the
    # crown and sweeping diagonally to the fringe -- the v8
    # locks all started at y~0.94, leaving the crown itself a
    # bare shell.  These carry the mass flow from the parting.
    for i in range(3):
        x_tip = -0.36 + i * 0.28 + 0.016 * math.cos(i * 2.6)
        sweep_t = (x_tip + 0.44) / 0.80
        y_tip = p.hairline - 0.075 + 0.17 * sweep_t \
            + 0.050 * math.sin(i * 2.7 + 1.3)
        bend = 0.028 * math.sin(i * 2.0 + 1.1)
        pts = [(x_tip + 0.24 + 0.030 * math.sin(i * 2.4), 1.02),
               (x_tip + 0.15 + bend, 0.93),
               (x_tip + 0.05 - bend, (0.94 + y_tip) / 2),
               (x_tip, y_tip)]
        locks.append(_hair_lock(
            p, pts, 0.102 + 0.020 * math.cos(i * 1.9),
            0.93 + 0.06 * math.sin(i * 2.3), z_off=0.002))
    # temple locks: break the shell edge where fringe meets
    # the side hair (the v7 bowl corner)
    for sgn in (-1, 1):
        x_tip = sgn * 0.57
        y_tip = p.hairline - 0.26 + 0.08 * sgn
        pts = [(x_tip - sgn * 0.10, 0.90),
               (x_tip - sgn * 0.05, 0.72),
               (x_tip, y_tip)]
        locks.append(_hair_lock(p, pts, 0.068, 0.90, z_off=0.004))
    # NOTE: side/sideburn locks were tried and removed -- a
    # front-facing ribbon on the temple reads as a black slash
    # in profile; the lowered side shell carries the sides.
    return locks


def _hat_meshes(p: CharacterParams, wd: WardrobeParams, around=96):
    """Fedora: drooped brim annulus, pinched crown, band.  Built in
    head space then tilted about a pivot above the brow."""
    meshes = []
    hat = np.asarray(wd.hat_color, float)
    # brim
    verts, colors = [], []
    rings = [(0.58, 0.815), (0.78, 0.800), (0.94, 0.765), (1.07, 0.715)]
    for ri, (r, y0) in enumerate(rings):
        for j in range(around):
            a = 2 * math.pi * j / around
            ca, sa = math.cos(a), math.sin(a)
            droop = 0.055 * (ri / (len(rings) - 1)) ** 2 * abs(ca)
            wave = 0.008 * math.sin(a * 5 + 0.6) * ri / (len(rings) - 1)
            verts.append((r * sa * 1.02, y0 - droop + wave,
                          r * ca * 0.94 - 0.03))
            colors.append(hat * (0.92 + 0.08 * ri / (len(rings) - 1)))
    faces = []
    for i in range(len(rings) - 1):
        for j in range(around):
            j2 = (j + 1) % around
            a0, b0 = i * around + j, i * around + j2
            a1, b1 = (i + 1) * around + j, (i + 1) * around + j2
            faces += [(a0, b0, b1), (a0, b1, a1)]
    meshes.append(Mesh(np.array(verts), np.array(faces), np.array(colors),
                       specular=0.14, shininess=26, double_sided=True,
                       name="hat-brim"))
    # crown with front pinch + centre dent
    verts, colors = [], []
    crown = [(0.615, 0.80), (0.600, 0.95), (0.565, 1.10),
             (0.520, 1.22), (0.410, 1.275), (0.230, 1.285), (0.03, 1.245)]
    for ri, (r, y0) in enumerate(crown):
        for j in range(around):
            a = 2 * math.pi * j / around
            ca, sa = math.cos(a), math.sin(a)
            pinch = 1 - 0.16 * math.exp(-((abs(sa) - 0.62) / 0.30) ** 2) * \
                max(ca, 0) * (ri / (len(crown) - 1))
            verts.append((r * pinch * sa * 1.02, y0,
                          r * pinch * ca * 0.94 - 0.03))
            colors.append(hat * (0.88 + 0.16 * ri / (len(crown) - 1)))
    faces = []
    for i in range(len(crown) - 1):
        for j in range(around):
            j2 = (j + 1) % around
            a0, b0 = i * around + j, i * around + j2
            a1, b1 = (i + 1) * around + j, (i + 1) * around + j2
            faces += [(a0, b0, b1), (a0, b1, a1)]
    meshes.append(Mesh(np.array(verts), np.array(faces), np.array(colors),
                       specular=0.16, shininess=26, name="hat-crown"))
    # band
    verts, colors = [], []
    for r, y0 in ((0.632, 0.805), (0.625, 0.945)):
        for j in range(around):
            a = 2 * math.pi * j / around
            verts.append((r * math.sin(a) * 1.02, y0,
                          r * math.cos(a) * 0.94 - 0.03))
            colors.append(np.asarray(wd.hat_band, float))
    faces = []
    for j in range(around):
        j2 = (j + 1) % around
        faces += [(j, j2, around + j2), (j, around + j2, around + j)]
    meshes.append(Mesh(np.array(verts), np.array(faces), np.array(colors),
                       specular=0.20, shininess=30, name="hat-band"))
    # tilt about pivot, then lift
    m = rotation_matrix(pitch_deg=wd.hat_tilt_pitch,
                        roll_deg=wd.hat_tilt_roll)
    pivot = np.array([0, 0.78, -0.03])
    out = []
    for mesh in meshes:
        v = (mesh.verts - pivot) @ m.T + pivot
        v[:, 1] = v[:, 1] * p.head_length + wd.hat_height
        v[:, 0] *= p.head_width
        out.append(Mesh(v, mesh.faces, mesh.colors, mesh.specular,
                        mesh.shininess, mesh.double_sided, mesh.name))
    return out


def _bust_meshes(p: CharacterParams, wd: WardrobeParams, around=96):
    """Shoulders/coat bust + scarf wrap and tail.  Generic wardrobe
    kit: colours/toggles come from WardrobeParams."""
    meshes = []
    if wd.coat:
        ctrl = [(-1.18, 0.46, 0.40, 0.38), (-1.42, 0.78, 0.52, 0.46),
                (-1.72, 1.08, 0.60, 0.52), (-2.10, 1.30, 0.66, 0.56),
                (-2.55, 1.42, 0.70, 0.58)]
        verts, colors = [], []
        coat = np.asarray(wd.coat_color, float)
        shirt = np.asarray(wd.shirt_color, float)
        for ri, (y0, w, front, back) in enumerate(ctrl):
            for j in range(around):
                a = 2 * math.pi * j / around
                ca, sa = math.cos(a), math.sin(a)
                s_ = 0.5 + 0.5 * ca
                depth = back + (front - back) * s_ ** 1.5
                verts.append((w * sa, y0, depth * ca - 0.05))
                # shirt V at front centre, lapels either side
                v_open = 0.12 - 0.03 * ri
                if ca > 0.55 and abs(sa) < v_open and ri < 4:
                    colors.append(shirt * 0.92)
                elif ca > 0.35 and abs(abs(sa) - (v_open + 0.13)) < 0.13 \
                        and ri < 4:
                    colors.append(coat * 0.72)       # lapel shadow
                else:
                    colors.append(coat * (0.94 + 0.06 * math.sin(a * 9)))
        faces = []
        for i in range(len(ctrl) - 1):
            for j in range(around):
                j2 = (j + 1) % around
                a0, b0 = i * around + j, i * around + j2
                a1, b1 = (i + 1) * around + j, (i + 1) * around + j2
                faces += [(a0, a1, b1), (a0, b1, b0)]
        meshes.append(Mesh(np.array(verts), np.array(faces),
                           np.array(colors), specular=0.10,
                           shininess=20, name="coat-bust"))
    if wd.scarf:
        # wrap: tube around the neck ellipse, fatter/lower in front
        verts, colors = [], []
        seg, tube = 72, 14
        scarf = np.asarray(wd.scarf_color, float)
        for j in range(seg):
            a = 2 * math.pi * j / seg
            ca, sa = math.cos(a), math.sin(a)
            cx, cz = 0.46 * sa, 0.42 * ca - 0.02
            cy = -1.24 - 0.10 * max(ca, 0) + 0.05 * sa
            tr = 0.120 + 0.030 * max(ca, 0)
            for k in range(tube):
                t = 2 * math.pi * k / tube
                # tube frame: radial out + up
                ox, oz = sa * math.cos(t), ca * math.cos(t)
                verts.append((cx + ox * tr, cy + math.sin(t) * tr * 0.78,
                              cz + oz * tr))
                fold = 0.84 + 0.20 * (0.5 + 0.5 * math.sin(a * 9 + t * 0.7))
                colors.append(scarf * fold)
        faces = []
        for j in range(seg):
            j2 = (j + 1) % seg
            for k in range(tube):
                k2 = (k + 1) % tube
                a0, b0 = j * tube + k, j2 * tube + k
                a1, b1 = j * tube + k2, j2 * tube + k2
                faces += [(a0, b0, b1), (a0, b1, a1)]
        meshes.append(Mesh(np.array(verts), np.array(faces),
                           np.array(colors), specular=0.16,
                           shininess=24, name="scarf-wrap"))
        # front tail: tapered strip with wave + fringe notches
        verts, colors = [], []
        rows = 18
        for i in range(rows + 1):
            t = i / rows
            y0 = -1.38 - t * 0.80
            cx = 0.30 + 0.08 * t + 0.03 * math.sin(t * 5)
            half = 0.155 - 0.028 * t
            z0 = 0.61 + 0.11 * t + 0.02 * math.sin(t * 7)
            for sx in (-1, -0.33, 0.33, 1):
                notch = 0.0
                verts.append((cx + sx * half, y0 + notch,
                              z0 + 0.018 * math.sin(sx * 3 + t * 9)))
                fold = 0.88 + 0.15 * (0.5 + 0.5 * math.sin(sx * 4.5 + t * 6))
                colors.append(scarf * fold)
        faces = []
        for i in range(rows):
            for k in range(3):
                a0, b0 = i * 4 + k, i * 4 + k + 1
                a1, b1 = (i + 1) * 4 + k, (i + 1) * 4 + k + 1
                faces += [(a0, a1, b1), (a0, b1, b0)]
        meshes.append(Mesh(np.array(verts), np.array(faces),
                           np.array(colors), specular=0.16,
                           shininess=24, double_sided=True,
                           name="scarf-tail"))
    return meshes


def _mouth_shape(p: CharacterParams, st: FaceState):
    """Shared mouth parameters for lip patches + cavity, so the
    aperture the lips form is exactly the aperture the cavity
    fills.  H2 revision: aperture is a real vertical opening
    (O ~0.15 tall), not the old capped 0.045 centreline gap that
    the thick lip tubes then closed over."""
    round_w = min(st.lip_round, 1.3)
    width_f = (1.0 - 0.44 * min(round_w, 1.0) - 0.12 * max(round_w - 1.0, 0.0) + 0.16 * st.lip_wide
               + 0.10 * st.smile - 0.06 * st.lip_press)
    aperture = (0.004 + 0.145 * st.mouth_open
                + 0.030 * st.jaw_drop - 0.010 * st.lip_press)
    aperture += 0.030 * min(round_w, 1.0)  # round aperture stays open
    aperture = max(aperture, 0.006)
    # v16: corner travel up a touch -- expression must read
    # from the corners at 390px, not only from the brow
    corner_lift = (st.smile * 0.086 - st.frown * 0.080) * p.head_length
    jaw_y = -0.045 * st.jaw_drop * p.head_length \
        * (1 - 0.55 * min(round_w, 1.0))
    return round_w, width_f, aperture, corner_lift, jaw_y


def _face_front_z(x, y, p: CharacterParams):
    """Approximate head-surface z on the front of the face at
    (x, y) -- profile ellipse + mouth-bed sculpt.  Lip patches
    ride this surface (+ a small vermilion roll) instead of
    floating as free tubes in front of it."""
    w, front, back, zc = _profile_at(np.array([y / p.head_length]), p)
    w = max(float(w[0]), 0.05)
    cos_a = math.sqrt(max(1.0 - (x / w) ** 2, 0.0))
    s = 0.5 + 0.5 * cos_a
    depth = float(back[0]) + (float(front[0]) - float(back[0])) * s ** 1.5
    z = float(zc[0]) + depth * cos_a
    # mouth-bed sculpt (mirrors _feature_displacement, approx.)
    my = p.mouth_y * p.head_length
    z += 0.014 * math.exp(-0.5 * ((y - my - 0.052) / 0.052) ** 2) \
        * math.exp(-0.5 * (x / (p.mouth_width * 0.70)) ** 2)
    z -= 0.030 * math.exp(-0.5 * ((y - my) / 0.030) ** 2) \
        * math.exp(-0.5 * (x / (p.mouth_width * 0.85)) ** 2)
    z += 0.016 * math.exp(-0.5 * ((y - my + 0.062) / 0.058) ** 2) \
        * math.exp(-0.5 * (x / (p.mouth_width * 0.60)) ** 2)
    return z


def _lip_meshes(p: CharacterParams, st: FaceState):
    """Lip geometry, H2 revision rebuild: embedded vermilion
    SURFACE patches, not swept tubes.

    Each lip is a grid (u across the mouth, v mouth-line ->
    outer border) riding _face_front_z plus a small roll profile
    that peaks mid-vermilion and returns to flush at both the
    mouth line and the skin border.  Thickness tapers to zero at
    the corners, where upper and lower patches meet at one corner
    point on the cheek -- no blunt tube caps, no stacked rolls.
    Separation reads from the darkened inner-edge groove rows +
    the real aperture between inner edges.  Round visemes morph
    the inner-edge separation profile from a flat slot to an
    ellipse and purse the whole patch forward, so O/U form a
    visible rounded aperture ring around the dark cavity."""
    mw = p.mouth_width * 0.92
    my = p.mouth_y * p.head_length
    round_w, width_f, aperture, corner_lift, jaw_y = _mouth_shape(p, st)
    round_n = min(round_w, 1.0)
    # v16: vermilion deeper/redder -- v15 mouth was a thin
    # pale line at phone size against the waxy skin
    lip_col = np.asarray(p.lip_color, float) * np.array([1.07, 0.82, 0.76])
    skin = np.asarray(p.skin, float) * np.array([1.02, 0.995, 0.94])
    meshes = []
    for upper in (True, False):
        n, m = 44, 10
        verts, colors = [], []
        # v16: lips ~13% taller with a prouder roll -- defined
        # vermilion band at 390px instead of a line; width and
        # corner convergence unchanged (identity kept)
        base_thick = (0.057 if upper else 0.071) * p.lip_fullness
        base_thick *= (1 - 0.38 * st.lip_press) \
            * (1 - 0.22 * st.lip_wide) * (1 + 0.30 * round_n)
        roll_amp = (0.021 if upper else 0.027) * p.lip_fullness
        roll_amp *= (1 - 0.45 * st.lip_press) * (1 + 0.55 * round_n)
        for i in range(n + 1):
            t = -1 + 2 * i / n
            at = abs(t)
            x = t * mw * width_f * p.head_width
            # inner-edge separation profile: flat slot -> ellipse
            p_pow = 6.0 - 4.0 * round_n
            q_pow = 0.25 + 0.30 * round_n
            sep = aperture * max(1 - at ** p_pow, 0.0) ** q_pow
            corner_y = my + corner_lift + (jaw_y * 0.35 if not upper
                                           else 0.0)
            if upper:
                bow = (0.014 * math.exp(-((at - 0.34) / 0.17) ** 2)
                       - 0.010 * math.exp(-(t / 0.13) ** 2)) \
                    * (1 - 0.7 * round_n)   # v4 sharper cupid's bow
                y_inner = my + sep * 0.38 + bow \
                    + corner_lift * at ** 2.2
                # cupid peaks: thickness peaks off-centre
                thick_shape = (0.62 + 0.38 * math.exp(
                    -((at - 0.36) / 0.30) ** 2)) \
                    * max(1 - at ** 3.0, 0.0) ** 0.42
            else:
                y_inner = my - sep * 0.62 + jaw_y \
                    + corner_lift * at ** 2.2 \
                    - 0.004 * math.exp(-(t / 0.30) ** 2)
                # lower lobe: fullest at centre, two soft lobes
                thick_shape = (0.88 + 0.12 * math.exp(
                    -((at - 0.30) / 0.26) ** 2)
                    - 0.10 * math.exp(-(t / 0.12) ** 2)) \
                    * max(1 - at ** 2.6, 0.0) ** 0.48
            # v4: inner edges overlap slightly at rest/smile so
            # the lips MEET (a dark bed gap read as detached lips);
            # overlap fades out as the mouth actually opens
            meet = 0.010 * max(1 - st.mouth_open * 2.2, 0) \
                * max(1 - at ** 2, 0)
            y_inner += -meet if upper else meet
            # corners converge to one point on the cheek
            conv = _smoothstep((at - 0.78) / 0.22)
            y_inner = y_inner * (1 - conv) + corner_y * conv
            thick = base_thick * thick_shape
            purse = 0.055 * round_w * max(1 - at * at, 0.0)
            for j in range(m + 1):
                v = j / m
                y = y_inner + (v * thick if upper else -v * thick)
                # roll profile: groove at mouth line, peak at
                # v~0.45, flush with skin at the outer border
                roll = roll_amp * math.sin(math.pi * v ** 0.85) \
                    * (0.25 + 0.75 * thick_shape)
                # v5 lip surface texture: fine vertical wrinkle
                # relief + two soft lower-lip lobes in geometry,
                # so the vermilion is not a smooth plastic band
                roll += 0.0016 * math.sin(t * 96.0 + v * 2.0) \
                    * math.sin(math.pi * v)
                if not upper:
                    roll += 0.0035 * math.exp(
                        -((abs(t) - 0.30) / 0.24) ** 2) \
                        * math.sin(math.pi * v)
                # v4: ride prouder of the bed -- expression morphs
                # push the head surface through the old +0.006
                # offset and swallowed the upper vermilion
                z = _face_front_z(x, y, p) + 0.015 + roll \
                    + purse * (1 - 0.45 * v)
                verts.append((x, y, z))
                # colour: dark groove at inner edge (separation),
                # vermilion body, skin blend at outer border and
                # corners (integrated, no hard tube silhouette)
                shade = 0.96
                if v < 0.16:
                    shade *= 0.34 + 3.9 * v      # v16: deeper mouth line
                elif v < 0.55:
                    shade *= 0.92 + 0.18 * (v - 0.16) / 0.39
                # v4 vermilion border: a darker crisp line where
                # lip meets skin (the white-roll edge), plus fine
                # vertical striations and a lower-lip light band
                shade *= 1 - 0.30 * math.exp(-((v - 0.86) / 0.07) ** 2)
                # v5: stronger two-scale striations (vertical lip
                # lines), moist centre highlight on the lower lip,
                # and a pale white-roll line just outside the
                # upper border where skin catches light
                shade *= 0.93 + 0.11 * math.sin(t * 84 + v * 4) \
                    + 0.05 * math.sin(t * 31 - v * 2)
                if not upper:
                    shade *= 1 + 0.22 * math.exp(-((v - 0.42) / 0.16) ** 2) \
                        * max(1 - at * at, 0)
                    shade *= 1 - 0.10 * math.exp(-((v - 0.78) / 0.10) ** 2)
                else:
                    shade *= 1 + 0.10 * math.exp(-((v - 0.55) / 0.18) ** 2) \
                        * math.exp(-((at - 0.34) / 0.30) ** 2)
                blend = _smoothstep((v - 0.70) / 0.30) * 0.82
                blend = max(blend, _smoothstep((at - 0.80) / 0.20)
                            * 0.85)
                col = lip_col * shade * (1 - blend) \
                    + skin * (0.92 + 0.08 * shade) * blend
                if upper:
                    # white roll: pale ridge line at the border
                    wr = math.exp(-((v - 0.94) / 0.05) ** 2) \
                        * max(1 - at ** 2, 0)
                    col = col * (1 - 0.35 * wr) + \
                        np.array([232, 196, 168.0]) * 0.35 * wr
                # mouth-corner dimple shadow (v16: deeper, so
                # corners anchor the expression at phone size)
                dimple = _smoothstep((at - 0.88) / 0.12) * (1 - v)
                col *= (1 - 0.48 * dimple)
                colors.append(col)
        faces = []
        for i in range(n):
            for j in range(m):
                a0 = i * (m + 1) + j
                b0 = (i + 1) * (m + 1) + j
                a1, b1 = a0 + 1, b0 + 1
                if upper:
                    faces += [(a0, b0, b1), (a0, b1, a1)]
                else:
                    faces += [(a0, b1, b0), (a0, a1, b1)]
        meshes.append(Mesh(np.array(verts), np.array(faces),
                           np.clip(np.array(colors), 0, 255),
                           # v16: less gloss -- v15 lips shone
                           # like plastic against matte skin
                           specular=0.30, shininess=48,
                           double_sided=True,
                           name="lip-upper" if upper else "lip-lower"))
    return meshes


def _mouth_interior(p: CharacterParams, st: FaceState):
    """Cavity + teeth + tongue behind the lip patches, sized from
    the same _mouth_shape aperture so O/U show a round dark
    opening inside the lip ring and A/E/I show teeth."""
    round_w, width_f, aperture, _cl, jaw_y = _mouth_shape(p, st)
    if aperture < 0.030:
        return []
    my = p.mouth_y * p.head_length
    cy = my - aperture * 0.12 + jaw_y * 0.6
    rx = p.mouth_width * 0.92 * width_f * 0.97 * p.head_width
    ry = aperture * 0.50
    # behind the inner lip edges, in front of the mouth bed
    cz = _face_front_z(0.0, my, p) + 0.012 + 0.030 * min(round_w, 1.0)
    meshes = [_disc((0, cy, cz), (0, 0.08, 1), rx, (38, 16, 15),
                    ry=ry, name="mouth-cavity", specular=0.04)]
    if aperture > 0.070 and round_w < 0.35:
        meshes.append(_disc((0, cy + ry * 0.55, cz + 0.010),
                            (0, 0.08, 1), rx * 0.74, (236, 228, 210),
                            ry=ry * 0.36, name="teeth", specular=0.4))
    if aperture > 0.105 and round_w < 0.35:  # no tongue disc in O/U ring
        meshes.append(_disc(
            (0, cy - ry * 0.52 + jaw_y * 0.5, cz + 0.008),
            (0, 0.08, 1), rx * 0.68, (166, 82, 76),
            ry=ry * 0.42, name="tongue", specular=0.3))
    return meshes

_HEAD_CACHE = {}
_STATIC_CACHE = {}


def build_character(p: CharacterParams, wd: WardrobeParams,
                    st: FaceState):
    """All meshes for one character in head space (before the
    yaw/pitch/roll transform).  Base head mesh is cached per params
    so animation frames only pay for morphs + parts."""
    key = (p.name, p.head_width, p.head_length, p.cheek_width,
           p.jaw_width, p.chin_width, p.chin_projection,
           p.neck_width, p.eye_spacing, p.eye_size,
           p.nose_length, p.nose_width, p.nose_projection,
           p.mouth_width, p.mouth_y, p.lip_fullness, p.brow_ridge,
           p.forehead_slope, p.cranium, p.skin, p.stubble)
    if key not in _HEAD_CACHE:
        _HEAD_CACHE[key] = build_head_mesh(p)
    base = _HEAD_CACHE[key]
    head = Mesh(apply_face_morphs(base.verts, p, st), base.faces,
                base.colors, base.specular, base.shininess, name="head")
    # static parts (hair/ears/hat/bust) cached per character+wardrobe
    # so animation frames only rebuild morphing parts
    skey = (key, wd.hat, wd.scarf, wd.coat, wd.hat_color,
            wd.scarf_color, wd.coat_color, p.hairline,
            p.hair_volume, p.hair_color, p.ear_size)
    if skey not in _STATIC_CACHE:
        static = [_hair_mesh(p)] + _hair_locks(p)
        for side in (-1, 1):
            static += _ear_meshes(p, side)
        if wd.hat:
            static += _hat_meshes(p, wd)
        static += _bust_meshes(p, wd)
        _STATIC_CACHE[skey] = static
    meshes = [head]
    for side in (-1, 1):
        meshes += _eye_meshes(p, st, side)
        meshes.append(_brow_mesh(p, st, side))
        meshes.append(_brow_strands(p, st, side))
    meshes += _lip_meshes(p, st)
    meshes += _mouth_interior(p, st)
    meshes += _STATIC_CACHE[skey]
    return meshes


def pose_character(p: CharacterParams, wd: WardrobeParams,
                   st: FaceState, yaw=0.0, pitch=0.0, roll=0.0):
    """build_character + true 3D head rotation about the neck pivot
    (y=-0.85: head turns, bust stays -- bust/scarf counter-rotate
    only 18% so shoulders follow the head a little, like a person)."""
    meshes = build_character(p, wd, st)
    m = rotation_matrix(yaw, pitch, roll)
    m_soft = rotation_matrix(yaw * 0.18, pitch * 0.25, roll * 0.30)
    m_mid = rotation_matrix(yaw * 0.55, pitch * 0.6, roll * 0.7)
    pivot = np.array([0, -0.85, 0.0])
    out = []
    for mesh in meshes:
        mat = m_soft if mesh.name in ("coat-bust", "scarf-tail") else \
            m_mid if mesh.name == "scarf-wrap" else m
        v = (mesh.verts - pivot) @ mat.T + pivot
        out.append(Mesh(v, mesh.faces, mesh.colors, mesh.specular,
                        mesh.shininess, mesh.double_sided, mesh.name))
    return out
