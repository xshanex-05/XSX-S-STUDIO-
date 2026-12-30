"""Full-character body v2 (Stage C2 anatomy pass).

Engine layer, character-agnostic: proportions/wardrobe colours come
from the same preset params as the head.  Detective and alt-girl run
identical code.

What changed vs the Stage B/C mannequin (v7.1 checkpoint):
  * Proportions ~7 heads: HEAD_SCALE 0.42 (head height ~0.87),
    crown ~6.06, hip 3.05, shoulder 4.95.  Was ~5.5-5.9 heads.
  * Shoulder/hip masses: deltoid + trapezius slope, pelvis/glute
    masses, ribcage->waist->pelvis torso rings with pec/ab planes.
  * Tapered limbs with muscle-belly radius profiles (deltoid/bicep/
    forearm belly, quad/calf belly) and elbow/knee joint masses,
    not constant tubes.
  * Hands: flattened palm + thenar/hypothenar mounds, 4 fingers x
    3 phalanges with knuckle masses and joint curl, 2-segment thumb.
    BodyPose.grip_l/grip_r drive curl (None = auto from arm raise).
  * Hands v4: dorsal metacarpal plate + tendon ridges over palmar
    thenar/hypothenar/heel mounds, index on the thumb side (v3
    reversed), tapered 3-phalanx digits with rounded tips, knuckle
    masses + creases, nails, fingertip pads, interdigital and
    thumb-index webbing, 3-segment opposing thumb; envelope grip
    fingers/thumb get the same anatomy plus flattened pressure
    pads and layered contact shadows that darken with tightness.
  * Hands v5 (fist/palm): shaped palm loft (profile, palmar dish,
    mound swell, baked + geometry creases) replaces the oval egg;
    fist wraps (deep PIP/DIP curl, tips tuck to palm, proximal
    grooves, fingertip contact shadows, thumb across the folded
    fingers with contact shadow); knuckle ridges flattened and
    varied per finger, nail beds + cuticles, sunk pads, gentler
    digit profile -- caterpillar segmentation reduced.  Envelope
    grip contact unchanged, nail beds added there too.
  * Hands v9 (3D fist): knuckles re-axed to anatomy -- MCP
    facet on the metacarpal axis (v8 aimed it along the folded
    proximal phalanx, parallel to dorsal, so its frame
    degenerated into a flat oval disc), PIP/DIP facets on the
    proximal/middle phalanx heads sunk flush with the digit
    tube; palm loft de-egged (straighter sides, broad flat
    distal edge, planar dorsal slope to the knuckle arc,
    asymmetric ulnar cup, transverse arch) and metacarpal
    planes made broad, faint and converging instead of
    full-length stripes.  Joint positions, curl, thumb cross,
    envelope grip (legacy knuckle/digit path), IK and walk
    unchanged.
  * Hands v10 (dorsal anatomy + cost): palm loft dorsal gets
    thenar/hypothenar eminence shoulders and a shallow central
    hollow (v9 dorsal was a centre-domed slab: eminence relief
    and metacarpal valley depth both measured negative),
    sharper metacarpal ridges/valleys deepening toward the
    knuckle arc; free digits get a real segment taper with
    PIP/DIP crease constriction and a flattened dorsal plane
    per phalanx (v9 constriction ~1.00: folded lobes read as
    toes), PIP/DIP facets de-plated (softer cap, sunk), nails
    thinner/wider/seated.  Cost: buried/ancillary meshes
    (knuckle facets, creases, pads, mounds, sunk dorsal plate)
    retessellated to their on-screen size -- Gouraud shading
    carries the form -- and _hand(detail=) LOD tiers scale
    palm/digit/knuckle tessellation by shot size
    (BodyPose.hand_detail, default 0.6 for full-body shots,
    1.0 for hand closeups).  Envelope grip keeps the exact
    legacy digit/knuckle/nail path, byte-identical.
  * Hands v11 (weakest first): open fingers were thin sticks
    because the digit tube's ellipse squeezed the ACROSS axis
    to 0.84 of dorsal depth (across/deep measured 0.86, the
    inverse of a real finger) on top of a needle distal taper;
    free digits now run across-full (ellipse 1.05), slightly
    larger base radii, a fuller tip and a gentler crease pinch
    (profile="v11": less segment lobing in the fist, dorsal
    plane flatter).  MCP heads widen/lengthen and sink so the
    fist knuckle row merges into one arc instead of four
    separated toe lobes (overlap was 0.90 of spacing), webbing
    fills the valleys in a fist, the dark finger-groove slots
    and palm metacarpal valley modulation soften (side-profile
    grooves), and PIP/DIP/thumb facets become sunk domed
    ridges instead of cap-clamped plates (plate_frac 0.279).
    Same meshes/tessellation: no vertex cost change.  Envelope
    grip legacy path untouched, byte-identical.
  * Hands v12 (dorsal bridge + thumb/palm): v11's fist still
    read as domed lobes because the palm loft ends in a distal
    shelf (z 0.219, dorsal y ~0.014) and the MCP heads poke
    past it as separate toes (distal dorsal coverage 0.73,
    height drop palm->lobes 0.0116).  A dorsal bridge loft --
    a closed grid patch from the metacarpals over the MCP arc,
    transverse arch, shallow head ridges/valleys, distal edge
    following the knuckle arc, ulnar drop -- now stretches
    out and rises as the fist closes (sunk inside the palm
    when open, so open/mid grips are unchanged in silhouette),
    merging shelf and lobes into one sloping dorsal surface;
    the proximal finger tubes still emerge through it, so it
    is skin over the knuckles, not a slab over the fingers.
    Thumb gets its own profile (v12: metacarpal/proximal
    belly, MCP/IP pinch, fuller palmar pad, across-full
    ellipse, slightly larger radii -- the v11 thumb was a
    near-uniform stick) and the thenar mound is re-axed along
    the thumb metacarpal (was 39 deg off it, a palm-side egg),
    hypothenar/heel/wrist masses fuller so palm->wrist and
    palm->thumb read as one mass.  Envelope grip legacy path
    untouched, byte-identical.
  * Hands v13 (domed lobes / stylised thumb / palm dorsal):
    v12's bridge was a flat ramp (distal head relief 0.0016,
    crest bin 0.0032 BELOW the proximal slope) with the
    finger tubes still poking 0.0076 past its edge as toes.
    The bridge now domes through each MCP head as it emerges
    (head amps up, valleys narrower/deeper, relief envelope
    shifting distally, a crest lift over the arc and a distal
    roll, edge extended) and the MCP heads sink further in a
    fist, so the lobes read as domes in one skin surface.
    The thumb gets a stylised profile (v13: fuller paddle
    radii, across-full ellipse, blunt tip) and a gentle open
    arc instead of v12's straight stick (joint bends 7+5
    deg).  Palm dorsal: hypothenar relief was still negative
    (-0.0050 open) and metacarpal valleys measured near-flat
    mid-palm; eminence shoulders/hollow and plane/valley
    modulation strengthen, colour stripes soften to match,
    width profile narrows at the wrist and fills distally.
    Same meshes/tessellation: no vertex cost change.
    Envelope grip legacy path untouched, byte-identical.
  * Hands/body v14 (silhouette first): the v13 poster still
    read skeletal on the envelope (finger centres 0.079 apart
    on 0.043-wide digits: paper showed between every finger)
    and tall/thin in the body (1.12-wide torso on a 6.09
    figure, coat a straight column, hem high so the legs
    dominated).  Free fingers/thumb shorten and thicken with
    a fuller distal taper (profile="v14": gentle pinch, blunt
    tip, faint crease shade), the palm loft widens/thickens
    and shortens, the wrist fills, and the artificial dorsal
    tendon system (metacarpal plane/valley modulation, bridge
    head ridges, groove slots, crease lenses) is cut to a
    faint anatomical hint instead of printed stripes.  The
    envelope grip finally leaves the legacy path: fingers
    0.064 apart on ~0.055-wide digits so they touch, thicker
    thumb/palm/wrist, soft knuckles, v10 nails, softer
    contact shadows -- same prop, wrist targets and API.
    Body: chest/shoulder/pelvis rings broaden ~8%, shoulder
    joints move out, deltoid/sleeve/cuff masses grow, lapels
    widen with a stronger roll, placket/buttons/pockets scale
    to the chest, the coat skirt drops to a long tailored hem
    with a wider front opening and softer pleats, stance
    widens, trouser/shoe masses ground the figure (sole
    bottom y=0).  HIP_Y/SHOULDER_Y/IK/walk contracts and all
    mesh names are unchanged.
  * Hands/body v15 (four named faults): fist domes flatten
    (bridge head/crest relief halved again, MCP/PIP/DIP
    facets sink as the fist closes, finger bases drop --
    one sloping dorsal plane, knuckles as hints); envelope
    digits stop reading as sausages (profile="v15" joint
    pinch + dorsal plane + tapered tip, stronger per-finger
    taper/fan/reach variation, sunk knuckles, smaller
    nails, slimmer tapered thumb); pointy shoulders round
    off (sleeve tube starts inside the torso with a
    swelling profile instead of a full-radius ring at the
    shoulder point, cap/trapezius rolls ease and thicken,
    torso rings gain a shoulder-slope step); orange hands
    cool down (_hand_skin desaturates body skin past the
    face formula and lifts blue, cancelling the warm key +
    skin-material terminator band that grip meshes get and
    the face does not).  Contracts/names unchanged.
  * Hands/body v16 (skin match + sausage + pocket): hand
    albedo is now EXACTLY the face formula (head3d
    _skin_colors base: 0.87 toward mean, [0.98,1,1.04],
    x1.01) via face_skin_albedo() -- v15 over-cooled hands
    past the face, so they rendered pale pink-grey against
    warm tan skin at identical normals; the pink accent
    pushes (pads, nail beds) are cut and digit specular
    matches the head mesh (0.20/32 vs 0.22/34).  Digits get
    profile="v16" (joint waist 0.92, dorsal plane,
    crease shade, tapered tip) and the envelope grip radii
    taper harder with more per-finger reach/drop variation,
    contact shadows/pads unchanged.  Coat pocket: visible
    dark opening slot + welt above each hip flap, exported
    as COAT_POCKET_OPENING / coat_pocket_opening(side) in
    rest coordinates; the envelope put-away target aligns
    to the right opening.  Shoulders: trapezius/cap/
    deltoid/sleeve swell merge rounder; legs: knee-bend
    cloth deformation (knee pinch, calf flex, break shade)
    + sunk patella mass; coat hem fold settles harder and
    the hem row smooths (side points).  Contracts/names
    unchanged; new meshes: coat-pocket-opening,
    coat-pocket-welt, trouser-knee.
  * Feet + ground lock: walk feet follow a stance/swing trajectory
    (stance foot travels backward linearly at ground speed, heel
    strike -> flat -> toe-off pitch; swing foot arcs with clearance)
    and legs are solved with two-bone IK to the planted ankle, so
    stance feet do not float, sink or skate.  STRIDE_TRAVEL /
    STANCE_FRAC / WALK_OMEGA define the ground speed a following
    camera / scrolling ground must match: ground_speed().
  * Coat skirt + scarf tail are verlet cloth in 3D (grid / ribbon
    chain, gravity, walk headwind, stride forcing, leg collision).
    Default is deterministic replay ending at the pose phase, so
    stills agree and no state leaks between calls.  Passing a
    ClothState to assemble_character()/build_body() instead steps
    the persisted particles once per call (momentum carried across
    frames and phase cuts, no replay pop); reset() re-seeds it.
  * Envelope grip (cycle 3): BodyPose.hold_envelope > 0 builds the
    envelope prop anchored to both wrists (sized from wrist span)
    with palms behind it, fingers curled over the top edge onto
    the front face, thumbs wrapped round the side edges pressing
    the front, and contact-shadow darkening baked into the front
    face vertex colours under every fingertip/thumb.
  * Torso (cycle 3): stronger waist taper, sloping shoulder line,
    coat front opening V with raised lapel planes, elongated
    deltoids merged along the upper arm, flatter knees, crossing
    scarf wrap bands and a wider fold-shaded scarf tail with a
    diagonal fringed end, shorter neck seating.

  * Body sculpt v2: thicker tapered trouser legs with crease
    ridge/fold grooves, de-coned coat skirt (fitted waist, hip
    flare, true front opening, fold ridges, asymmetric hem,
    edge/hem trims), oval torso cross-section with waist pinch,
    elongated deltoids + flat shoulder caps + flat trapezius
    slope, elongated elbow/knee masses (no joint balls), bigger
    grounded shoes (sole bottom exactly y=0, welt, laces),
    wide folded diagonal scarf tail + thicker wrap, trouser
    seat mass bridging torso to thighs (alt-girl hip fix).
    IK targets, envelope grip and the H1 bob contract unchanged.
  * Body sculpt v3 (weakest first): trousers looser/straighter
    and matte (near-zero specular, crease shadow valleys, cloth
    break rings at knee/ankle), trouser leg and coat sleeve are
    each ONE continuous profiled tube through knee/elbow (no
    seam ring, no joint ball, no blend-capsule oval), torso
    chest shelf +
    abdomen volume with sternum/under-pec shading, curved lapel
    patches + coat collar + front piping + chest pocket, coat
    skirt narrowed off the dress silhouette with deeper folds,
    scarf wrap in three folded bands and an S-curved tapered
    5-column tail (fold waves, diagonal fringed tip, short
    second end), hat brim widened/drooped and crown raised in
    assemble_character, deltoid merged into the sleeve (no cap
    disc), straighter coat sleeves with banded cuffs.

Coordinates: ground y=0, character faces +z.  Head meshes from
pose_character() live in head space (neck pivot y=-0.85);
assemble_character() scales/seats them.  Head-local bust/scarf are
dropped -- the body owns torso and scarf, exactly one of each.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from character.head3d import CharacterParams, FaceState, WardrobeParams, \
    pose_character
from rendering.mesh_renderer import Mesh, rotation_matrix

HEAD_SCALE = 0.42
NECK_Y = 5.16          # world y of the head neck pivot (cycle 3:
                       # seated 0.08 lower, chin into scarf/collar)
HIP_Y = 3.05
SHOULDER_Y = 4.95
ANKLE_Y = 0.17
THIGH = 1.52
SHIN = 1.46
STRIDE_TRAVEL = 1.05   # stance-foot travel front->back, world units
STANCE_FRAC = 0.58
WALK_OMEGA = 5.2       # walk_phase radians/sec at speed 1 (clips.py)


def ground_speed():
    """World units/sec the ground must move under a walking
    character at walk_amp=1 for stance feet to stay planted."""
    cycle = 2 * math.pi / WALK_OMEGA
    return STRIDE_TRAVEL / (STANCE_FRAC * cycle)


@dataclass
class BodyPose:
    walk_phase: float = 0.0
    walk_amp: float = 0.0       # 0 stand .. 1 full stride
    bob: float = 0.0
    lean: float = 0.0           # torso pitch degrees
    twist: float = 0.0          # torso yaw degrees
    arm_l_raise: float = 0.0    # degrees forward raise, left
    arm_r_raise: float = 0.0
    arm_l_out: float = 6.0
    arm_r_out: float = 6.0
    elbow_l: float = 12.0
    elbow_r: float = 12.0
    head_yaw: float = 0.0
    head_pitch: float = 0.0
    head_roll: float = 0.0
    crouch: float = 0.0
    grip_l: float | None = None  # 0 open .. 1 fist; None = auto
    grip_r: float | None = None
    time: float = 0.0            # cloth wind clock (seconds)
    hold_envelope: float = 0.0   # >0: envelope prop + true two-hand
                                 # grip anchored to the wrists; the
                                 # value is grip tightness 0..1
    envelope_carry: float = 0.0  # 0 chest read .. 1 low two-hand carry
    envelope_away: float = 0.0   # 0 held .. 1 put away into the coat
    hand_detail: float = 0.6     # v10 hand LOD by shot size:
                                 # 1.0 hand closeup, 0.6 full body
                                 # (hand ~130px at 1080 wide),
                                 # 0.4 distant/crowd


def _sstep(a, b, x):
    k = min(max((x - a) / (b - a), 0.0), 1.0)
    return k * k * (3 - 2 * k)


# Coat hip pocket (v16): the visible opening slot + welt sit
# just above the pocket flap on each hip (flap centre
# (+-0.395, 3.42) in build_body).  Rest coordinates (no bob /
# lean / twist / sway -- build_body applies torso_pt); the
# envelope put-away targets the RIGHT (+x) opening.
# Motion/integrator API: coat_pocket_opening(side) returns
# dict(center, size, yaw_deg, pitch_deg, flap_center) with
# center/size as tuples in rest space; the slot's dark face
# is at center z + size[2]/2, opening plane yawed to wrap
# the hip.  Envelope centre should end ~0.06 inside (z
# smaller) and ~0.06 toward midline from the slot centre so
# the prop slides in diagonally, not square-on.
COAT_POCKET_OPENING = {
    "center": (0.395, 3.505, 0.285),
    "size": (0.250, 0.045, 0.030),
    "yaw_deg": -30.0,
    "pitch_deg": 6.0,
    "flap_center": (0.395, 3.42, 0.296),
}


def coat_pocket_opening(side=1):
    """Pocket opening geometry in rest coordinates for
    side=+1 (his right, envelope side) or -1.  See
    COAT_POCKET_OPENING for the contract."""
    s = 1 if side >= 0 else -1
    d = dict(COAT_POCKET_OPENING)
    cx, cy, cz = d["center"]
    fx, fy, fz = d["flap_center"]
    d["center"] = (s * cx, cy, cz)
    d["flap_center"] = (s * fx, fy, fz)
    d["yaw_deg"] = s * d["yaw_deg"]
    d["side"] = s
    return d


def _envelope_state(pose):
    """(centre_rest, hand_k, prop_alpha, grip_alpha), all
    continuous in hold_envelope / envelope_carry /
    envelope_away.  Centre: chest read -> low carry -> coat
    pocket (down, right, back inside the coat front)."""
    chest = np.array([0.0, 4.18, 0.55])
    carry = np.array([0.0, 3.74, 0.52])
    # v16: aligned to the visible right pocket opening
    # (0.395, 3.505, 0.285): centre ends inboard/inside it
    pocket = np.array([0.33, 3.50, 0.22])
    c = min(max(pose.envelope_carry, 0.0), 1.0)
    a = min(max(pose.envelope_away, 0.0), 1.0)
    center = chest * (1 - c) + carry * c
    # a is already eased by the caller; easing again here
    # steepened the middle of the put-away (centre step
    # 0.114/frame) -- single ease keeps it under 0.09
    center = center * (1 - a) + pocket * a
    p = min(max(pose.hold_envelope / 0.88, 0.0), 1.0)
    # release curve a^2: hands stay parented early, ease
    # off late, max step 0.144/frame (stacked smoothsteps
    # steepened to 0.26/frame -- a visible hand jump)
    hand_k = _sstep(0.05, 0.75, p) * (1 - a * a)
    prop_a = _sstep(0.0, 0.35, p) * (1 - a ** 3)
    # grip hands stay opaque while they carry the prop into
    # the pocket; crossfade to normal hands only in the last
    # frames (away 0.78-0.97), wrists already near the limb
    # pose -- an early crossfade showed ghost double hands
    grip_a = _sstep(0.05, 0.75, p) * (1 - a ** 4)
    return center, hand_k, prop_a, grip_a


def _set_alpha(meshes, alpha):
    if alpha >= 0.995:
        return meshes
    for m in meshes:
        m.alpha[:] = alpha
        m._translucent = True
    return meshes


# ---------------------------------------------------------------- meshes

def _tube(points, radii, color, seg=14, name="tube", taper_end=True,
          ellipse=1.0, crease=0.0, folds=0.0, specular=0.12,
          shininess=22, ring_shade=None):
    """Tube along a polyline, per-point radius (muscle profiles).
    ellipse < 1 flattens the cross-section front-to-back.
    crease > 0 raises a trouser-crease ridge on the front (+z for
    a vertical limb, a=pi/2 in tube frame) flanked by shadow
    valleys (a highlight alone read as a shiny stripe in v2);
    folds > 0 carves soft vertical cloth grooves round the tube.
    ring_shade: optional per-point colour multiplier (cloth
    break / pooling bands).  specular/shininess are per-mesh
    material: cloth passes near-zero values (matte wool)."""
    pts = [np.asarray(p, float) for p in points]
    verts, colors = [], []
    col = np.asarray(color, float)
    for i, c in enumerate(pts):
        if i == 0:
            tang = pts[1] - pts[0]
        elif i == len(pts) - 1:
            tang = pts[-1] - pts[-2]
        else:
            tang = pts[i + 1] - pts[i - 1]
        tang = tang / max(np.linalg.norm(tang), 1e-9)
        up = np.array([0, 0, 1.0]) if abs(tang[2]) < 0.9 \
            else np.array([1, 0, 0.0])
        u = np.cross(up, tang); u /= np.linalg.norm(u)
        w = np.cross(tang, u)
        r = radii[i] if hasattr(radii, "__len__") else radii
        for j in range(seg):
            a = 2 * math.pi * j / seg
            da = math.atan2(math.sin(a - math.pi / 2),
                            math.cos(a - math.pi / 2))
            ridge = math.exp(-(da / 0.30) ** 2) if crease else 0.0
            valley = math.exp(-((abs(da) - 0.46) / 0.22) ** 2) \
                if crease else 0.0
            groove = (0.5 + 0.5 * math.cos(a * 6 + 0.7)) ** 1.5 \
                if folds else 0.0
            rr = r * (1.0 + crease * (0.045 * ridge - 0.030 * valley)
                      - folds * 0.045 * groove)
            verts.append(c + (u * math.cos(a)
                              + w * math.sin(a) * ellipse) * rr)
            shade = (0.90 + 0.10 * math.cos(a)) \
                * (1.0 + crease * (0.09 * ridge - 0.20 * valley)
                   - folds * 0.22 * groove)
            if folds:
                # woven-cloth micro variation (deterministic
                # checker along/across the tube, ±3%)
                shade *= 1.0 + 0.03 * (1 if (i + j) % 2 else -1)
            if ring_shade is not None:
                shade *= ring_shade[i]
            colors.append(col * shade)
    # Winding: outward normals.  The pre-v3 order was inside-out
    # for every tube (audit: 7% of verts outward) -- the renderer
    # culled the true front faces and shaded the inside of the
    # far wall, which flattened all limb modelling and drew a
    # hard shading band at the knee bend.
    faces = []
    for i in range(len(pts) - 1):
        for j in range(seg):
            j2 = (j + 1) % seg
            a0, b0 = i * seg + j, i * seg + j2
            a1, b1 = (i + 1) * seg + j, (i + 1) * seg + j2
            faces += [(a0, b1, a1), (a0, b0, b1)]
    if taper_end:
        for end_i, flip in ((0, False), (len(pts) - 1, True)):
            ci = len(verts)
            verts.append(pts[end_i])
            colors.append(col * 0.9)
            base = end_i * seg
            for j in range(seg):
                j2 = (j + 1) % seg
                faces.append((ci, base + j2, base + j) if flip
                             else (ci, base + j, base + j2))
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=specular, shininess=shininess, name=name)


def _ellipsoid(center, radii, color, name="mass", rot=None,
               seg=16, rings=10, specular=0.12, shininess=22):
    """UV ellipsoid -- deltoids, pelvis, palm, muscle bellies."""
    c = np.asarray(center, float)
    r = np.asarray(radii, float)
    verts, colors = [], []
    col = np.asarray(color, float)
    for i in range(rings + 1):
        phi = math.pi * i / rings
        for j in range(seg):
            th = 2 * math.pi * j / seg
            d = np.array([math.sin(phi) * math.sin(th),
                          math.cos(phi),
                          math.sin(phi) * math.cos(th)])
            v = d * r
            if rot is not None:
                v = v @ rot.T
            verts.append(c + v)
            colors.append(col * (0.90 + 0.10 * d[2]))
    faces = []
    for i in range(rings):
        for j in range(seg):
            j2 = (j + 1) % seg
            a0, b0 = i * seg + j, i * seg + j2
            a1, b1 = (i + 1) * seg + j, (i + 1) * seg + j2
            faces += [(a0, a1, b1), (a0, b1, b0)]
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=specular, shininess=shininess, name=name)


def _box(center, size, color, name="box", rot=None,
         specular=0.10, shininess=20):
    c = np.asarray(center, float)
    hx, hy, hz = np.asarray(size, float) / 2
    corners = np.array([[sx * hx, sy * hy, sz * hz]
                        for sx in (-1, 1) for sy in (-1, 1)
                        for sz in (-1, 1)])
    if rot is not None:
        corners = corners @ rot.T
    verts = corners + c
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5),
             (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6),
             (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    cols = np.tile(np.asarray(color, float), (8, 1))
    cols *= np.linspace(0.82, 1.05, 8)[:, None]
    return Mesh(verts, np.array(faces), np.clip(cols, 0, 255),
                specular=specular, shininess=shininess, name=name)


def _grid_mesh(pts, colors, name, double_sided=True,
               specular=0.08, shininess=16):
    """Mesh from a (rows, cols, 3) point grid (cloth)."""
    rows, cols_n = pts.shape[:2]
    verts = pts.reshape(-1, 3)
    faces = []
    for i in range(rows - 1):
        for j in range(cols_n - 1):
            a0 = i * cols_n + j
            faces += [(a0, a0 + cols_n, a0 + cols_n + 1),
                      (a0, a0 + cols_n + 1, a0 + 1)]
    return Mesh(verts, np.array(faces),
                np.clip(np.asarray(colors, float).reshape(-1, 3),
                        0, 255),
                specular=specular, shininess=shininess,
                double_sided=double_sided, name=name)


def _blend_capsule(center, direction, half_len, radius, color,
                   name, specular=0.04, shininess=10):
    """Elongated ellipsoid oriented along `direction` -- the joint
    blend that bridges two overlapping limb tubes so a bent knee /
    elbow reads as one cloth mass, not two capped tubes meeting
    at a seam ring (v2's worst clay tell) nor a joint ball."""
    d = np.asarray(direction, float)
    d = d / max(np.linalg.norm(d), 1e-9)
    ref = np.array([0, 0, 1.0]) if abs(d[2]) < 0.9 \
        else np.array([1, 0, 0.0])
    u = np.cross(ref, d); u /= np.linalg.norm(u)
    w = np.cross(u, d)   # right-handed basis (det +1): the
    # cross(d, u) order mirrored the ellipsoid inside-out
    # ellipsoid local axes: x->u, y->d (long), z->w; _ellipsoid
    # applies v @ rot.T, so the basis vectors are rot's columns
    rot = np.stack([u, d, w], axis=1)
    return _ellipsoid(center, (radius, half_len, radius * 0.94),
                      color, name=name, rot=rot, seg=16, rings=10,
                      specular=specular, shininess=shininess)


# ---------------------------------------------------------------- hands

def _oriented(center, direction, dorsal, radii, color, name,
              seg=12, rings=8, specular=0.12, shininess=22):
    """Ellipsoid with radii (across, dorsal, along) in the frame
    of a digit segment -- knuckle masses, nails, fingertip pads,
    webbing.  Basis columns [across, dorsal, direction] are
    right-handed (det +1) so faces stay outward."""
    d = np.asarray(direction, float)
    d = d / max(np.linalg.norm(d), 1e-9)
    dor = np.asarray(dorsal, float)
    dor = dor - d * (dor @ d)
    if np.linalg.norm(dor) < 1e-6:
        dor = np.array([0, 0, 1.0]) - d * d[2]
    dor = dor / max(np.linalg.norm(dor), 1e-9)
    across = np.cross(dor, d)
    rot = np.stack([across, dor, d], axis=1)
    return _ellipsoid(center, radii, color, name=name, rot=rot,
                      seg=seg, rings=rings, specular=specular,
                      shininess=shininess)


def _nail_frame(joint, tip, dorsal):
    joint, tip = np.asarray(joint, float), np.asarray(tip, float)
    seg = tip - joint
    seg_len = max(np.linalg.norm(seg), 1e-9)
    d = seg / seg_len
    dor = np.asarray(dorsal, float)
    dor = dor - d * (dor @ d)
    dor = dor / max(np.linalg.norm(dor), 1e-9)
    return joint, seg, seg_len, d, dor


def _detail_tier(detail):
    """v10 LOD tier index from a detail scalar: 0 closeup,
    1 body shot, 2 distant (tuples below are hi/mid/lo).
    Tessellation follows on-screen size; anatomy (positions,
    radii, colours) is tier-invariant."""
    return 0 if detail >= 0.85 else 1 if detail >= 0.55 else 2


def _nail(joint, tip, dorsal, radius, skin, name="nail",
          detail=1.0, v10=False):
    """Keratin plate (v5): wider, longer, seated in a nail bed
    with a cuticle fold (see _nail_bed) instead of the small
    pale sticker v4 floated on the fingertip.
    v10 (free hand only): thinner, wider, seated closer and
    shifted distally -- the v9 plate was 0.0052 thick on a
    0.0126-radius distal phalanx, a sticker edge-on.  Default
    is the exact legacy plate: envelope grip unchanged."""
    joint, seg, seg_len, d, dor = _nail_frame(joint, tip, dorsal)
    # v16: gentler pink push -- the old [1.26,1.06,1.02]+20
    # plate + pink bed read as pink dots on pale fingers
    col = np.clip(np.asarray(skin, float)
                  * np.array([1.17, 1.05, 1.03]) + 14.0, 0, 255)
    if not v10:
        centre = joint + seg * 0.48 + dor * radius * 0.84
        return _oriented(centre, d, dor,
                         (radius * 0.88, 0.0052, seg_len * 0.34),
                         col, name, seg=12, rings=7,
                         specular=0.42, shininess=46)
    seg_n, rings_n = ((10, 6), (9, 5), (8, 5))[
        _detail_tier(detail)]
    centre = joint + seg * 0.52 + dor * radius * 0.80
    return _oriented(centre, d, dor,
                     (radius * 0.94, 0.0034, seg_len * 0.36),
                     col, name, seg=seg_n, rings=rings_n,
                     specular=0.42, shininess=46)


def _nail_bed(joint, tip, dorsal, radius, skin, name="keratin-bed",
              detail=1.0, v10=False):
    """Pinker bed under the plate + skin cuticle crescent at its
    base: the plate emerges from the finger, not pasted on.
    v10 free-hand bed/cuticle follow the thinner plate and
    retessellate by detail tier; default is legacy-exact."""
    joint, seg, seg_len, d, dor = _nail_frame(joint, tip, dorsal)
    bed_col = np.clip(np.asarray(skin, float)
                      * np.array([1.05, 0.90, 0.88]) + 4.0, 0, 255)
    if not v10:
        bed = _oriented(joint + seg * 0.46 + dor * radius * 0.76,
                        d, dor,
                        (radius * 0.96, 0.0046, seg_len * 0.38),
                        bed_col, name, seg=12, rings=7,
                        specular=0.22, shininess=30)
        cut = _oriented(joint + seg * 0.13 + dor * radius * 0.80,
                        d, dor,
                        (radius * 0.92, 0.0058, seg_len * 0.10),
                        np.asarray(skin, float) * 0.96, "cuticle",
                        seg=12, rings=5)
        return [bed, cut]
    tier = _detail_tier(detail)
    bed_seg, bed_rings = ((10, 6), (9, 5), (8, 5))[tier]
    cut_seg, cut_rings = ((10, 4), (9, 4), (8, 3))[tier]
    bed = _oriented(joint + seg * 0.50 + dor * radius * 0.72,
                    d, dor, (radius * 0.99, 0.0032, seg_len * 0.39),
                    bed_col, name, seg=bed_seg, rings=bed_rings,
                    specular=0.22, shininess=30)
    cut = _oriented(joint + seg * 0.15 + dor * radius * 0.76,
                    d, dor, (radius * 0.95, 0.0042, seg_len * 0.09),
                    np.asarray(skin, float) * 0.96, "cuticle",
                    seg=cut_seg, rings=cut_rings)
    return [bed, cut]


def _tapered_digit(pts, radii, skin, name, seg=11, dorsals=None,
                   ellipse=0.92, gentle=False, profile="legacy"):
    """One finger/thumb as a single tube with a phalanx profile:
    mid-segment belly, slight pinch at each joint, and a rounded
    fingertip (two shrinking rings past the tip point) instead of
    the flat cone cap that read as a cut stick in v3.
    v9: free-hand digits pass seg=16 (the 11-gon tube faceted
    the fist lobes) and per-segment dorsals, so vertex colour
    shades across the true dorsal/palmar axis instead of the
    tube frame's arbitrary side axis (a bright/dark stripe down
    each folded finger).  Envelope grip keeps the legacy
    seg=11 / no-dorsals path byte-identical.
    v10 profile (free hand): v9's gentle pinch measured
    PIP/DIP constriction 0.997/1.010 -- no crease at all, so
    folded phalanges read as uniform toe lobes.  Now the
    joint rings constrict to ~0.94 of the neighbouring
    bellies (a crease, not v4's caterpillar bead: the belly
    stays near-flat), each phalanx gets a flattened dorsal
    plane with a fuller palmar pad, and joint rings shade a
    touch darker.  Same 9 profile rings: no vertex cost.
    v11 profile (free hand): pinch eases (0.94 -> 0.955 PIP)
    and the belly flattens to 1.0 so folded phalanges stop
    lobing into toes, the dorsal plane flattens harder, the
    crease shade lightens, and the tip rings stay fuller
    (0.78/0.44 of tip radius, shorter reach) so an open
    fingertip is round, not a needle point.
    v12 profile (thumb only): a thumb is not a finger -- the
    metacarpal/proximal belly is the thickest part of the
    digit, MCP/IP pinch harder, and the palmar pad stays
    full while the dorsal side barely flattens.  Fingers keep
    v11, envelope grip keeps legacy, both byte-identical.
    v13 profile (thumb only, stylised): belly fuller still
    and the tip blunt (0.84/0.54 rings, shorter reach) so
    the distal phalanx reads as a paddle, dorsal plane
    flattens a touch more, crease shade lightens -- a clean
    stylised thumb, not a tapered stick.  Pinch keeps the
    v12 joint read.
    v14 profile (all digits, envelope included): the v13
    pinch + crease shade + dorsal flattening stacked into
    segmented sticks at phone size.  Pinch eases to
    0.97/0.96, belly stays near-flat, the tip cap is blunt
    (0.86/0.58), dorsal flattening halves and crease shade
    drops to a hint -- one continuous fleshy digit whose
    joints read from the curl, not from printed rings.
    v15 profile: v14 overshot -- envelope fingers read as
    uniform sausages (near-constant radius, blunt cap, no
    joint read).  Pinch returns partway (0.945/0.93, a
    waist at each joint, not a bead), the dorsal plane
    flattens again, crease shade doubles from the hint,
    and the tip cap tapers (0.80/0.48) so the distal
    phalanx narrows like a fingertip, not a cut end.
    v16 profile: v15 still sausaged at close zoom -- the
    pinch was shallower than the belly swell, so the tube
    silhouette stayed near-straight.  Joint waist deepens
    past the belly (0.92 pinch, 1.02 belly: a real
    hourglass per phalanx), dorsal plane flattens harder,
    crease shade deepens, tip cap 0.82/0.52, and specular
    matches the head mesh (0.20/32 vs face 0.22/34) so
    hands and face answer the key identically."""
    pts = [np.asarray(p, float) for p in pts]
    exp_pts, exp_r = [], []
    for i in range(len(pts) - 1):
        exp_pts.append(pts[i])
        if profile in ("v10", "v11", "v12", "v13", "v14",
                       "v15", "v16"):
            # crease constriction at PIP/DIP, base ring full
            pinch = ((1.0, 0.94, 0.92) if profile == "v10"
                     else (1.0, 0.93, 0.91)
                     if profile in ("v12", "v13")
                     else (1.0, 0.97, 0.96) if profile == "v14"
                     else (1.0, 0.945, 0.93) if profile == "v15"
                     else (1.0, 0.92, 0.92) if profile == "v16"
                     else (1.0, 0.955, 0.945))[min(i, 2)]
            belly = 1.005 if profile == "v10" \
                else 1.03 if profile == "v13" \
                else 1.015 if profile == "v14" \
                else 1.01 if profile == "v15" \
                else 1.02 if profile in ("v12", "v16") else 1.0
            exp_r.append(radii[i] * pinch)
            exp_pts.append((pts[i] + pts[i + 1]) / 2)
            exp_r.append((radii[i] + radii[i + 1]) / 2 * belly)
            continue
        # v5: gentler joint pinch + belly -- v4's 0.96/1.02
        # alternation beaded the finger into caterpillar rings;
        # v9 free hand gentler still (belly lobed the fist
        # front wall into toes)
        pinch, belly = (0.995, 1.004) if gentle else (0.985, 1.012)
        exp_r.append(radii[i] * (pinch if 0 < i else 1.0))
        exp_pts.append((pts[i] + pts[i + 1]) / 2)
        exp_r.append((radii[i] + radii[i + 1]) / 2 * belly)
    exp_pts.append(pts[-1])
    exp_r.append(radii[-1])
    tip_dir = pts[-1] - pts[-2]
    tip_dir = tip_dir / max(np.linalg.norm(tip_dir), 1e-9)
    if profile == "v16":
        # tapered round tip: narrows like a fingertip,
        # reach short so it never points
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.44)
        exp_r.append(radii[-1] * 0.82)
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.76)
        exp_r.append(radii[-1] * 0.52)
    elif profile == "v15":
        # v15 integration: blunt round tip (0.84/0.56, short
        # reach) -- the 0.80/0.48 long cap read pointy
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.42)
        exp_r.append(radii[-1] * 0.84)
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.74)
        exp_r.append(radii[-1] * 0.56)
    elif profile == "v14":
        # blunt fleshy tip: fullest rings, shortest reach
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.44)
        exp_r.append(radii[-1] * 0.86)
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.78)
        exp_r.append(radii[-1] * 0.58)
    elif profile == "v13":
        # blunt paddle tip: fuller rings, shorter reach --
        # v12's 0.78/0.44 cap still pointed like a stick end
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.46)
        exp_r.append(radii[-1] * 0.84)
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.82)
        exp_r.append(radii[-1] * 0.54)
    elif profile in ("v11", "v12"):
        # fuller, shorter tip cap: round fingertip
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.50)
        exp_r.append(radii[-1] * 0.78)
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.88)
        exp_r.append(radii[-1] * 0.44)
    else:
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.55)
        exp_r.append(radii[-1] * 0.72)
        exp_pts.append(pts[-1] + tip_dir * radii[-1] * 0.95)
        exp_r.append(radii[-1] * 0.36)
    # v16 specular = head mesh response (0.22/34 face);
    # older profiles keep their exact legacy values
    spec, shin = (0.20, 32) if profile == "v16" else (0.14, 24)
    mesh = _tube(exp_pts, exp_r, skin, seg=seg, name=name,
                 ellipse=ellipse, specular=spec, shininess=shin)
    if dorsals is not None:
        # recolour by true dorsal component, gentler than the
        # tube frame shade (renderer lighting does the form)
        skin_a = np.asarray(skin, float)
        cols = np.tile(skin_a * 0.97, (len(mesh.verts), 1))
        for ring_i, (c_pt, r_pt) in enumerate(
                zip(exp_pts, exp_r)):
            dor = np.asarray(
                dorsals[min(ring_i // 2, len(dorsals) - 1)],
                float)
            dor = dor / max(np.linalg.norm(dor), 1e-9)
            sl = slice(ring_i * seg, (ring_i + 1) * seg)
            rel = mesh.verts[sl] - c_pt
            comp = np.clip(rel @ dor / max(r_pt, 1e-9), -1, 1)
            if profile in ("v10", "v11", "v12", "v13", "v14",
                           "v15", "v16"):
                # phalanx form: dorsal side flattens into a
                # plane (a tube reads as a toe), palmar side
                # keeps its pad fullness at the belly rings;
                # v11 flattens harder (folded lobes were
                # still round toes in clay); v12 thumb keeps
                # a rounder dorsum and a fuller pad; v13
                # stylised thumb flattens the dorsal paddle
                # plane a touch more, pad stays full; v14
                # halves the flattening -- at phone size the
                # hard dorsal plane read as a stick facet
                d_flat, p_full = (0.07, 0.03) \
                    if profile == "v10" \
                    else (0.06, 0.05) if profile == "v12" \
                    else (0.09, 0.045) if profile == "v13" \
                    else (0.05, 0.035) if profile == "v14" \
                    else (0.085, 0.03) if profile == "v15" \
                    else (0.10, 0.035) if profile == "v16" \
                    else (0.10, 0.02)
                flat = np.where(comp > 0,
                                1.0 - d_flat * comp ** 2,
                                1.0 + p_full * comp ** 2)
                mesh.verts[sl] = c_pt + rel \
                    + np.outer((flat - 1.0) * (rel @ dor), dor)
                rel = mesh.verts[sl] - c_pt
                comp = np.clip(rel @ dor / max(r_pt, 1e-9),
                               -1, 1)
            shade = 0.978 + 0.028 * comp
            if profile in ("v10", "v11", "v12", "v13", "v14",
                           "v15", "v16") \
                    and ring_i in (2, 4):
                # skin crease shadow at PIP/DIP joint rings
                # (v11 lighter: the dark ring + pinch read
                # as a groove slicing the folded finger;
                # v13 thumb lighter still, stylised clean;
                # v14 a hint only, no printed ring)
                depth = 0.045 if profile == "v10" \
                    else 0.014 if profile == "v14" \
                    else 0.030 if profile == "v15" \
                    else 0.042 if profile == "v16" \
                    else 0.026 if profile == "v13" else 0.032
                shade = shade * (1.0 - depth
                                 * np.clip(comp, 0, 1))
            cols[sl] = skin_a * shade[:, None]
        mesh.colors = np.clip(cols, 0, 255)
    return mesh


def _knuckle(point, direction, dorsal, radius, skin,
             name="knuckle", scale=1.0, across_k=0.90,
             dorsal_k=0.44, along_k=1.66, centre_k=0.02,
             cap_k=0.33, cap_carry=0.34, soft=False,
             crease_k=0.0, taper_k=0.0, detail=1.0):
    """Knuckle plane (v7): a real knuckle is a flat-ish facet
    where the proximal phalanx turns, not an ellipsoid cap.
    v5/v6 ellipsoid (dorsal radius 0.52r, centre +0.10r) still
    read as balls in fist dorsal.  Now wider/shorter, sunk,
    and the dorsal cap is soft-clamped to a plane at 0.34r
    (max dorsal extent 0.62r -> ~0.36r) so light breaks across
    a facet.  `scale` carries per-finger variation.
    v8: the v7 facet read as a flat DISC (30% of verts within
    85% of max dorsal height, hard rim).  Elongated along the
    finger axis (along 1.28r -> 1.66r, across 1.04r -> 0.90r),
    cap clamp softened (0.16 -> 0.34 carry-over) so edges
    blend into the phalanx, and vertex colour shades the
    facet (bright centre ridge, darker rim/ends).
    v9: the shape parameters are explicit so each joint gets
    its anatomical facet (MCP wide/long on the metacarpal
    axis, PIP/DIP flush with the digit tube), `soft` gentles
    the vertex-colour facet (v8 lum range ~32 read as a
    separate oval plate) and adds a faint transverse skin
    crease.  Defaults are the exact v8 shape: the envelope
    grip path is unchanged.
    v10 cost: soft facets were seg=20/rings=13 (280 verts
    each, 3920/hand = 35% of the hand) for a mostly buried
    cap; Gouraud normals carry the facet at seg=14/rings=9
    closeup, less at body/distant tiers.  Legacy (envelope)
    tessellation is untouched whatever `detail` says."""
    dor = np.asarray(dorsal, float)
    dor = dor / max(np.linalg.norm(dor), 1e-9)
    r = radius * scale
    centre = np.asarray(point, float) + dor * r * centre_k
    if soft:
        seg_n, rings_n = ((14, 9), (12, 8), (10, 7))[
            _detail_tier(detail)]
    else:
        seg_n, rings_n = 16, 11
    mesh = _oriented(centre, direction, dor,
                     (r * across_k, r * dorsal_k, r * along_k),
                     skin * 1.01, name,
                     seg=seg_n, rings=rings_n)
    # soft-clamp the dorsal cap into a plane (v8 gentler:
    # the rim rolls over instead of ending in a disc edge)
    rel = mesh.verts - centre
    dc = rel @ dor
    cap = r * cap_k
    over = dc > cap
    if over.any():
        dc_new = dc.copy()
        dc_new[over] = cap + cap_carry * (dc[over] - cap)
        mesh.verts = centre + rel + np.outer(dc_new - dc, dor)
        rel = mesh.verts - centre
        dc = rel @ dor
    dvec = np.asarray(direction, float)
    dvec = dvec / max(np.linalg.norm(dvec), 1e-9)
    if taper_k:
        # v9 wedge: proximal tail narrows and sinks into the
        # shaft/palm, distal head keeps its width -- an
        # ellipsoid proud of the surface always reads as a
        # ball/oval, a tapered ramp reads as a knuckle
        across_ax = np.cross(dor, dvec)
        a_c = rel @ across_ax
        l_c = rel @ dvec
        along_n = np.clip(l_c / (r * along_k), -1, 1)
        w_prox = 1.0 - taper_k * np.clip(-along_n, 0, 1) ** 1.5
        w_dist = 1.0 - 0.35 * taper_k \
            * np.clip(along_n - 0.3, 0, 1) ** 2
        w = w_prox * w_dist
        dc = dc * w - (1.0 - w_prox) * r * 0.25
        mesh.verts = centre + np.outer(a_c * w, across_ax) \
            + np.outer(dc, dor) + np.outer(l_c, dvec)
        rel = mesh.verts - centre
        dc = rel @ dor
    # facet shading: highlight along the centre ridge of the
    # facet, falloff toward rim and both ends of the elongation
    along_s = (rel @ dvec) / (r * along_k)
    along = np.abs(along_s)
    across = np.abs(rel @ np.cross(dor, dvec)) / (r * across_k)
    height = np.clip(dc / (r * 0.40), -1, 1)
    if soft:
        # v9: near-skin values, light does the modelling; a
        # faint transverse crease distal of the facet centre
        shade = 0.978 + 0.028 * np.clip(height, 0, 1) \
            - 0.014 * along ** 2 - 0.010 * across ** 2 \
            - crease_k * np.exp(-((along_s - 0.38) / 0.17) ** 2) \
            * np.clip(height, 0, 1)
    else:
        shade = 0.90 + 0.13 * np.clip(height, 0, 1) \
            - 0.07 * along ** 2 - 0.05 * across ** 2
    mesh.colors = np.clip(np.asarray(skin, float) * 1.01
                          * shade[:, None], 0, 255)
    return mesh


def _dorsal_bridge(palm_c, fwd, side_v, up_v, side, skin,
                   fist, detail=1.0):
    """Dorsal bridge loft (v12): the skin surface from the
    metacarpals over the MCP arc of a closing fist.

    v11's fist dorsal was two pieces that never met: the palm
    loft ends in a distal shelf and the MCP heads poke past
    it as four separated domed lobes (toes).  This is one
    closed grid patch in hand-local space (uu across, +1
    thumb side; s along, 0 metacarpal -> 1 wrap over the
    knuckle arc): longitudinal profile slopes from just under
    the palm dorsal surface down over the arc, transverse
    arch with shallow head ridges and valleys between them
    (relief ~0.004, not lobe separation), distal edge
    following the MCP arc (middle leads, pinky steps back),
    borders rolling down, ulnar side dropping as the fist
    cups.  The proximal finger tubes still emerge through
    the patch, so the fingers read through the skin instead
    of under a slab.

    `fist` drives emergence: at fist=0 the patch is sunk and
    contracted inside the palm loft (open/mid grips keep
    their v11 silhouette), and it stretches distally and
    rises as the fingers fold -- dorsal skin stretching over
    the knuckles.  Always emitted, so vertex count is
    grip-invariant; tessellation scales by detail tier.

    v13 domes: v12's patch was a flat ramp -- head relief
    measured 0.0016 and the crest bin sat 0.0032 below the
    proximal slope, so the lobes still read as finger tubes
    standing on a shelf.  As it emerges the patch now domes
    through each MCP head: head amps grow (middle leads),
    valleys narrow and deepen, the relief envelope shifts
    distally over the arc, a crest lift holds the dome tops
    at proximal height, then the distal edge rolls down and
    extends over the proximal phalanges.  All dome terms
    scale with emergence, so the open patch is byte-identical
    to v12 and only the closing fist changes.
    """
    nu, ns = ((19, 10), (15, 8), (11, 6))[_detail_tier(detail)]
    # longitudinal profile relative to palm_c: (along, dorsal)
    prof_s = (0.0, 0.18, 0.36, 0.52, 0.66, 0.78, 0.88, 0.95, 1.0)
    prof_dz = (-0.070, -0.035, 0.0, 0.035, 0.065, 0.090,
               0.110, 0.125, 0.135)
    # proximal profile sits well under the palm dorsal
    # surface: emergence happens only distally, where the
    # palm loft drops toward its edge -- a profile near the
    # palm surface printed a jagged intersection line across
    # the mid-metacarpals in clay
    # v15: distal profile stays HIGH and flat -- lowering it
    # let the folded finger tubes poke through as domes;
    # flat skin over the arc is what reads as a fist back
    prof_y = (0.020, 0.021, 0.020, 0.019, 0.0175, 0.016,
              0.0145, 0.011, 0.004)
    head_uu = (0.75, 0.25, -0.25, -0.75)   # index..pinky
    # v14: head/dome amps halved -- v13's relief ~0.004 plus
    # the palm modulation printed four tendon ridges down the
    # fist back at phone size.  Relief now ~0.002: the arc
    # still domes, the stripes are gone
    # v15: halved again -- even ~0.002 relief plus the crest
    # lift read as four domed lobes, not one fist back.
    # Relief ~0.001: knuckles hint through flat skin
    head_amp = (0.0007, 0.0009, 0.0008, 0.0005)
    dome_amp = (0.0006, 0.0007, 0.0006, 0.0004)
    skin = np.asarray(skin, float)
    # emergence eases in early: dorsal skin starts stretching
    # over the knuckles well before the fist is fully closed
    emerge = fist ** 0.6
    stretch = 0.55 + 0.45 * emerge
    sink = -0.016 * (1.0 - emerge)
    verts, colors = [], []
    for i in range(ns):
        s = i / (ns - 1)
        dz = float(np.interp(s, prof_s, prof_dz))
        y0 = float(np.interp(s, prof_s, prof_y))
        # narrower than the palm loft at every s: at palm
        # width the patch borders stood out as straight fins
        half_w = float(np.interp(s, (0.0, 0.5, 0.8, 1.0),
                                 (0.084, 0.088, 0.089, 0.085)))
        # ridge/valley relief peaks over the MCP heads and
        # eases at both ends of the patch; v13 the envelope
        # shifts distally and narrows as the fist closes, so
        # the dome crest sits over the arc instead of
        # spreading up the metacarpals as a ramp
        env = math.exp(-((s - (0.78 + 0.06 * emerge))
                         / (0.34 - 0.07 * emerge)) ** 2)
        for j in range(nu):
            uu = -1.0 + 2.0 * j / (nu - 1)
            # distal edge follows the knuckle arc: head-led
            # gaussians, so valleys step back instead of
            # leading the edge between fingers
            arc = sum(
                amp * math.exp(-((uu - c) / 0.28) ** 2)
                for c, amp in zip(head_uu,
                                  (0.0, 0.006, 0.002, -0.014))) \
                - 0.006 * min(max((abs(uu) - 0.78) / 0.22,
                                  0.0), 1.0) ** 2
            # v13: domes lead the distal edge as they emerge
            # (valleys step back between them, pinky included
            # so its dome is not eaten by the ulnar drop)
            arc += emerge * sum(
                amp * math.exp(-((uu - c) / 0.24) ** 2)
                for c, amp in zip(head_uu,
                                  (0.002, 0.003, 0.002, 0.001)))
            # v13: domes widen as they rise (broader head
            # gaussians merge into one arc), valleys narrow
            head_g = sum(
                (amp + emerge * damp)
                * math.exp(-((uu - c)
                             / (0.17 + 0.03 * emerge)) ** 2)
                for c, amp, damp in zip(head_uu, head_amp,
                                        dome_amp))
            valley_g = sum(
                math.exp(-((uu - c)
                           / (0.13 - 0.02 * emerge)) ** 2)
                for c in (0.5, 0.0, -0.5))
            # border roll starts outside the outer finger
            # centres so it cannot eat the head relief
            edge = min(max((abs(uu) - 0.78) / 0.22, 0.0), 1.0)
            # v13 crest lift over the MCP arc (head-led, so
            # valleys crest lower) + distal roll past it:
            # the longitudinal profile domes instead of
            # ramping monotonically down from the metacarpals
            head_norm = min(head_g / 0.0016, 1.0)
            crest = emerge * 0.0006 \
                * math.exp(-((s - 0.88) / 0.17) ** 2) \
                * (0.45 + 0.55 * head_norm)
            roll_t = min(max((s - 0.90) / 0.10, 0.0), 1.0)
            roll = emerge * 0.0020 * roll_t * roll_t \
                * (3 - 2 * roll_t)
            y = y0 + env * (head_g
                            - (0.0008 + 0.0004 * emerge)
                            * valley_g) \
                + crest - roll \
                + 0.0025 * (1.0 - uu * uu) * s \
                - (0.022 + 0.002 * emerge) * edge ** 2 \
                * (0.4 + 0.6 * s) \
                - fist * 0.004 * max(-uu, 0.0) ** 2 * s \
                + sink
            # v13 distal edge extends over the proximal
            # phalanges as it emerges (finger tubes poked
            # 0.0076 past the v12 edge as separate toes)
            along = (dz + arc * s ** 3) * stretch \
                + emerge * 0.010 * s ** 4
            verts.append(palm_c + side_v * (side * uu * half_w)
                         + up_v * y + fwd * along)
            # colour follows form: head ridges catch light,
            # valleys and the MCP crease band sit in shadow
            tone = 0.995 + 1.0 * env * head_g \
                - (0.012 + 0.004 * emerge) * env * valley_g \
                - 0.004 * math.exp(-((s - 0.88) / 0.07) ** 2) \
                - 0.014 * edge ** 2
            colors.append(np.clip(skin * tone, 0, 255))
    # closed solid: boundary skirt down to a tucked bottom
    # ring + centre fan, so no open shell edge can show
    loop = ([j for j in range(nu)]
            + [i * nu + nu - 1 for i in range(1, ns)]
            + [(ns - 1) * nu + j for j in range(nu - 2, -1, -1)]
            + [i * nu for i in range(ns - 2, 0, -1)])
    bottom0 = len(verts)
    for idx in loop:
        # tucked under and pulled in toward the palm axis:
        # a straight-down skirt peeked past the silhouette as
        # a thin sliver in the fist front view
        verts.append(palm_c + (verts[idx] - palm_c) * 0.90
                     - up_v * 0.012 - fwd * 0.004)
        colors.append(np.clip(skin * 0.94, 0, 255))
    centre_i = len(verts)
    verts.append(palm_c + up_v * (0.002 + sink)
                 + fwd * (0.030 * stretch))
    colors.append(np.clip(skin * 0.94, 0, 255))
    faces = []

    def tri(a, b, c):
        # across axis flips with handedness; keep normals out
        faces.append((a, c, b) if side > 0 else (a, b, c))

    for i in range(ns - 1):
        for j in range(nu - 1):
            a = i * nu + j
            b, c, d = a + 1, a + nu, a + nu + 1
            tri(a, b, d)
            tri(a, d, c)
    for k in range(len(loop)):
        k2 = (k + 1) % len(loop)
        a, b = loop[k], loop[k2]
        a2, b2 = bottom0 + k, bottom0 + k2
        # skirt: outward is away from patch centre; the loop
        # runs clockwise seen from dorsal (side=+1 frame)
        if side > 0:
            faces += [(a, b, b2), (a, b2, a2)]
            faces.append((centre_i, b2, a2))
        else:
            faces += [(a, b2, b), (a, a2, b2)]
            faces.append((centre_i, a2, b2))
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.09, shininess=18,
                name="dorsal-bridge")


def _palm_loft(palm_c, fwd, side_v, up_v, side, skin, grip,
               detail=1.0):
    """Shaped palm (v5) replacing the v4 oval egg: a loft of
    elliptical rings wrist->knuckle arc with a width/thickness
    profile (narrow wrist, wide distal palm), thumb-side centre
    shift at the thenar, palmar dishing (central hollow), cup
    curl + narrowing as grip rises, and vertex-colour creases
    (life/head/heart lines, finger-base creases) + mound warmth
    baked on the palmar surface.  Param space: u across
    (-1 pinky .. +1 thumb, anatomical), t along (0 wrist ..
    1 knuckles).
    v9 de-egg: v8 width peaked mid-palm (0.097) and tapered
    to 0.074 at the knuckles while thickness fell 0.032 ->
    0.017 under a -0.030 distal cup, so the dorsal read as a
    domed oval ending well short of the finger lobes.  Now
    the sides run straighter to a broad distal edge (0.084),
    thickness is redistributed distally (planar dorsal slope
    into the knuckle arc), cup is shallower and mostly ulnar
    (4th/5th CMC flexion; index/middle metacarpals are the
    stable unit), and the metacarpal modulation is broad,
    faint and converging toward the carpus instead of four
    full-length stripes.
    v10 dorsal anatomy: v9 measured eminence relief and
    metacarpal valley depth both NEGATIVE -- a centre-domed
    slab with the borders falling away.  Now thenar and
    hypothenar eminence shoulders wrap onto the dorsal
    borders proximally, a shallow central hollow sits
    between them, and the metacarpal ridges/valleys sharpen
    and deepen toward the knuckle arc (knuckle valleys),
    redistributed so max dorsal height barely moves.
    Tessellation by detail tier: closeup keeps seg=44/17
    rings (planes resolve), body/distant tiers coarsen.
    v13 dorsal: hypothenar relief still measured negative
    (-0.0050 open / -0.0081 fist) and mid-palm valleys
    near-flat, so eminence/hollow relief and plane/valley
    modulation strengthen (colour stripes soften to match);
    width narrows at the wrist and fills at the distal
    third, thickness redistributes proximal->distal, so the
    back reads as shaped anatomy instead of a slab."""
    prof_t = (0.0, 0.14, 0.30, 0.46, 0.62, 0.76, 0.88, 1.0)
    # v14: wider/thicker/shorter palm -- v13's 0.182-wide,
    # 0.276-long loft on thin fingers read as a paddle handle
    prof_w = (0.056, 0.070, 0.087, 0.095, 0.098, 0.097, 0.095,
              0.091)
    prof_h = (0.023, 0.029, 0.032, 0.031, 0.0285, 0.026,
              0.0235, 0.021)
    seg, n_rings = ((44, 17), (36, 14), (28, 12))[
        _detail_tier(detail)]
    rings_t = tuple(i / (n_rings - 1) for i in range(n_rings))
    half_w = tuple(float(np.interp(t, prof_t, prof_w))
                   for t in rings_t)
    half_t = tuple(float(np.interp(t, prof_t, prof_h))
                   for t in rings_t)
    verts, colors = [], []
    skin = np.asarray(skin, float)
    def _smooth(x):
        x = min(max(x, 0.0), 1.0)
        return x * x * (3 - 2 * x)

    # metacarpal modulation envelope: fades in past the
    # carpus, eases off under the knuckle row
    for ri, t in enumerate(rings_t):
        hw = half_w[ri] * (1.0 - 0.045 * grip * t)
        ht = half_t[ri] * (1.0 + 0.08 * grip)
        # centre: thenar shift proximal, shallow cup distal
        shift = side * 0.014 * (1.0 - t) ** 1.5
        cup = -0.013 * grip * t ** 2
        # loft runs further into the wrist than v8: longer
        # palm, less egg (distal edge unchanged)
        centre = palm_c + fwd * (-0.138 + 0.248 * t) \
            + side_v * shift + up_v * cup
        meta_env = _smooth((t - 0.16) / 0.55) \
            * (1.0 - 0.35 * _smooth((t - 0.86) / 0.14))
        for j in range(seg):
            a = 2 * math.pi * j / seg
            ca, sa = math.cos(a), math.sin(a)   # ca across, sa dorsal
            u = ca
            uu = u * side            # anatomical: + thumb
            # radial border fuller proximally (thenar), ulnar
            # border straighter: asymmetric silhouette, no egg
            asym = 1.0 + abs(uu) * (1.0 - t) \
                * (0.018 if uu > 0 else -0.012)
            # distal edge follows the MCP arc (middle leads,
            # pinky steps back) and the proximal edge is
            # oblique (thenar side reaches further into the
            # wrist): no straight shelf at either end
            arc_off = float(np.interp(
                uu, (-1.0, -0.82, -0.27, 0.27, 0.82, 1.0),
                (-0.026, -0.021, -0.003, 0.003, -0.007,
                 -0.012))) * _smooth((t - 0.72) / 0.28)
            wrist_off = -(0.004 + 0.008 * max(uu, 0.0)) \
                * (1.0 - _smooth(t / 0.20))
            # ulnar cup: 4th/5th metacarpals flex toward the
            # palm in a fist, radial side stays planar
            ulnar_w = min(max((-uu - 0.05) / 0.85, 0.0), 1.0) \
                ** 1.5
            cup_u = -grip * t ** 2 * (0.003 + 0.013 * ulnar_w)
            # palmar dish: centre of palmar face sinks in
            dish = 0.0
            if sa < 0:
                dish = -sa * (1.0 - u * u) * 0.010 \
                    * (0.5 + grip)
            # thenar/hypothenar swell on palmar edges
            swell = 0.0
            if sa < 0:
                # anatomical uu (v8 used raw u: thenar and
                # hypothenar swell swapped on the left hand)
                thenar = math.exp(-((uu - 0.72) / 0.34) ** 2) \
                    * math.exp(-((t - 0.38) / 0.34) ** 2)
                hypo = math.exp(-((uu + 0.74) / 0.30) ** 2) \
                    * math.exp(-((t - 0.42) / 0.36) ** 2)
                swell = (0.012 * thenar + 0.009 * hypo) * (-sa)
            if sa < 0:
                thick = ht * sa - dish - swell + cup_u
                across = hw * ca * asym
            else:
                # superellipse dorsal, gentler than v8: the
                # transverse arch (highest over 2nd/3rd
                # metacarpals, falling to both borders, ulnar
                # side dropping further in a fist) shapes the
                # back instead of a flat plateau slab
                exp_d = 0.74 - 0.16 * grip
                arch = 1.0 - 0.11 * max(abs(uu) - 0.25, 0.0) ** 2
                # cup is a palmar transverse arch: part of it
                # reaches the back so the dorsal slopes down
                # into the MCP heads (a dorsal plane held at
                # mid-palm height occludes the knuckle arc as
                # a shelf; v8's full cup collapsed it away)
                thick = ht * sa ** exp_d * arch \
                    - grip * t * 0.006 * ulnar_w * sa + cup_u \
                    - (cup + cup_u) * 0.35 * sa
                across = hw * math.copysign(abs(ca) ** 0.84, ca) \
                    * asym
                # v10 eminence shoulders + central hollow:
                # thenar (radial, stronger, more proximal)
                # and hypothenar masses wrap onto the dorsal
                # borders; between them the proximal dorsal
                # dips.  Additive relief redistributed from
                # the v9 centre dome, easing as the fist
                # closes and the eminences rotate palmar
                thenar_g = math.exp(-((uu - 0.70) / 0.30) ** 2) \
                    * math.exp(-((t - 0.30) / 0.26) ** 2)
                hypo_g = math.exp(-((uu + 0.74) / 0.27) ** 2) \
                    * math.exp(-((t - 0.38) / 0.28) ** 2)
                hollow_g = math.exp(-(uu / 0.36) ** 2) \
                    * math.exp(-((t - 0.42) / 0.38) ** 2)
                # v13: hypothenar shoulder was the weak side
                # (relief -0.0050 open) -- both eminences up,
                # hollow deeper, grip fade gentler so the
                # fist back keeps its shoulders
                relief = (0.0048 * thenar_g + 0.0050 * hypo_g
                          - 0.0028 * hollow_g) \
                    * (1.0 - 0.12 * grip)
                thick += relief * sa ** 0.7
                # eminence fullness reaches the silhouette:
                # radial border fuller proximally than ulnar
                across *= 1.0 + (0.035 * thenar_g
                                 + 0.022 * hypo_g) * abs(uu)
                # metacarpal planes baked into the loft, v9
                # broad/faint/converging: centres fan from the
                # carpus (0.80x proximal) to the knuckle arc,
                # 2nd/3rd strongest, 5th weakest; extensor
                # valleys are shallow skin, not slots.
                # v10: narrower ridges, deeper valleys, both
                # strengthening distally into the knuckle
                # valleys (v9 valley depth measured negative:
                # the arch dome swamped the modulation)
                fan = 0.80 + 0.20 * t
                plane_w = sum(
                    wgt * math.exp(-((uu - c * fan) / 0.17) ** 2)
                    for c, wgt in ((0.78, 0.85), (0.26, 1.0),
                                   (-0.26, 0.9), (-0.78, 0.65)))
                valley_w = sum(
                    wgt * math.exp(-((uu - c * fan) / 0.115) ** 2)
                    for c, wgt in ((0.52, 0.8), (0.0, 1.0),
                                   (-0.52, 0.8)))
                mod = meta_env * (0.62 + 0.38 * grip) \
                    * (0.75 + 0.45 * t)
                # v11: valley/plane modulation softened a
                # little -- v10's depth + colour printed as
                # strong longitudinal grooves in side profile.
                # Geometry stays near v10 (valley depth is a
                # v10 invariant); the colour term below and
                # the finger-groove slots carry most of the
                # softening.  v13: geometry modulation up
                # (mid-palm adjacent valley depth measured
                # 0.00018, near-flat) while the colour term
                # below softens further, so form carries the
                # planes and colour stops striping them
                # v14: modulation cut to a third -- v13's
                # plane/valley system printed tendon stripes
                thick *= 1 + mod * (0.038 * plane_w
                                    - 0.055 * valley_w)
            verts.append(centre + side_v * across
                         + up_v * thick
                         + fwd * (arc_off + wrist_off))
            # ---- vertex colour: form + creases (palmar) ----
            tone = 0.97 + 0.03 * max(sa, 0.0)
            if sa > 0.25:
                # dorsal metacarpal value, matching the broad
                # converging geometry above.  v8's split
                # (+0.075/-0.110, narrow gaussians, full
                # length) printed four stripes down the egg;
                # v9 keeps a faint plane/valley read only
                fan = 0.80 + 0.20 * t
                plane_w = sum(
                    wgt * math.exp(-((uu - c * fan) / 0.17) ** 2)
                    for c, wgt in ((0.78, 0.85), (0.26, 1.0),
                                   (-0.26, 0.9), (-0.78, 0.65)))
                valley_w = sum(
                    wgt * math.exp(-((uu - c * fan) / 0.115) ** 2)
                    for c, wgt in ((0.52, 0.8), (0.0, 1.0),
                                   (-0.52, 0.8)))
                tone *= 1 + meta_env * sa \
                    * (0.50 + 0.50 * grip) \
                    * (0.008 * plane_w - 0.012 * valley_w)
                # v10 eminence warmth on the dorsal shoulders,
                # faint shadow in the central hollow: colour
                # follows the geometry relief above
                thenar_g = math.exp(-((uu - 0.70) / 0.30) ** 2) \
                    * math.exp(-((t - 0.30) / 0.26) ** 2)
                hypo_g = math.exp(-((uu + 0.74) / 0.27) ** 2) \
                    * math.exp(-((t - 0.38) / 0.28) ** 2)
                hollow_g = math.exp(-(uu / 0.36) ** 2) \
                    * math.exp(-((t - 0.42) / 0.38) ** 2)
                tone *= 1 + sa * (0.014 * thenar_g
                                  + 0.011 * hypo_g
                                  - 0.013 * hollow_g)
                # transverse shadow under the knuckle row +
                # faint dorsal wrist crease: breaks the blank
                # slab without drawing ovals
                tone *= 1 - 0.012 * sa * math.exp(
                    -((t - 0.93) / 0.035) ** 2) \
                    - 0.035 * sa * math.exp(
                        -((t - 0.07) / 0.030) ** 2)
            col = skin * tone
            if sa < -0.25:
                uu = u * side            # anatomical: + thumb
                # mound warmth, hollow shadow
                warm = math.exp(-((uu - 0.7) / 0.4) ** 2) \
                    + 0.7 * math.exp(-((uu + 0.72) / 0.36) ** 2)
                col = col * (0.96 + 0.07 * warm)
                hollow = math.exp(-((uu + 0.05) / 0.42) ** 2) \
                    * math.exp(-((t - 0.55) / 0.34) ** 2)
                col = col * (1.0 - 0.13 * hollow * (0.6 + grip))
                # crease curves in (uu, t): life arcs round the
                # thenar, head crosses mid-palm, heart under the
                # finger bases; darken near the curve
                creases = (
                    (0.62 - 0.85 * (t - 0.52) ** 2
                     - 0.28 * max(0.52 - t, 0.0), 0.026, 0.22),
                    (0.55 - 1.55 * (t - 0.60), 0.023, 0.18),
                    (-0.75 + 1.35 * (t - 0.80), 0.023, 0.18),
                )
                for curve_u, width, depth in creases:
                    d = abs(uu - curve_u)
                    if d < width * 3:
                        col = col * (1.0 - depth
                                     * math.exp(-(d / width) ** 2))
                # finger-base crease band + wrist creases
                for band_t, depth in ((0.90, 0.12), (0.06, 0.13),
                                      (0.13, 0.09)):
                    d = abs(t - band_t)
                    if d < 0.05:
                        col = col * (1.0 - depth
                                     * math.exp(-(d / 0.018) ** 2)
                                     * (1.0 - abs(uu) * 0.35))
            colors.append(np.clip(col, 0, 255))
    faces = []
    for i in range(len(rings_t) - 1):
        for j in range(seg):
            j2 = (j + 1) % seg
            a0, b0 = i * seg + j, i * seg + j2
            a1, b1 = (i + 1) * seg + j, (i + 1) * seg + j2
            faces += [(a0, b1, a1), (a0, b0, b1)]
    for end_i, flip in ((0, False), (len(rings_t) - 1, True)):
        ci = len(verts)
        t = rings_t[end_i]
        # v9 caps: proximal centre sits back into the wrist,
        # distal centre drops palmar so the dorsal edge slopes
        # into the knuckle arc instead of ending in a disc
        cap_off = -0.012 if end_i == 0 else 0.004
        cap_drop = 0.0 if end_i == 0 else -(0.004 + 0.004 * grip)
        verts.append(palm_c + fwd * (-0.138 + 0.248 * t + cap_off)
                     + side_v * (side * 0.014 * (1.0 - t) ** 1.5)
                     + up_v * (-0.013 * grip * t ** 2 + cap_drop))
        colors.append(skin * 0.98)
        base = end_i * seg
        for j in range(seg):
            j2 = (j + 1) % seg
            faces.append((ci, base + j2, base + j) if flip
                         else (ci, base + j, base + j2))
    return Mesh(np.array(verts), np.array(faces),
                np.clip(np.array(colors), 0, 255),
                specular=0.09, shininess=18, name="hand-palm")


def face_skin_albedo(skin):
    """The face's base albedo, replicated exactly from
    head3d._skin_colors (read-only reference): desaturate
    0.87 toward the mean, channel gains [0.98, 1.0, 1.04],
    x1.01.  v16 hand/face match: hands, neck and forearms
    use THIS, so at identical normals and the shared skin
    material response they shade identically to the face
    base (the face's local cheek/nose warmth is painted
    variation on top, not a different skin)."""
    s = np.asarray(skin, float)
    return np.clip((s * 0.87 + s.mean() * 0.13)
                   * np.array([0.98, 1.0, 1.04]) * 1.01,
                   0, 255)


def _hand_skin(skin):
    """Hand/body skin albedo = face albedo (v16).

    v15 over-corrected: desaturating to 0.68 toward mean
    with blue x1.10 put hands BELOW the face in red and
    above it in blue, so under identical lighting they
    rendered pale pink-grey against the face's warm tan
    (measured at normal (0,0,1): face R-B 94, hand 71).
    The pink read was the mismatch itself, plus pink accent
    pushes on pads/nail beds (cut in v16).  Identical
    albedo + identical skin material = identical response."""
    return face_skin_albedo(skin)


def _hand(wrist, forward, side, skin, grip=0.35, detail=1.0):
    """Hand v5: shaped palm loft (width/thickness profile,
    palmar dish, thenar/hypothenar swell, baked crease lines)
    under a flattened dorsal metacarpal plate; 4 fingers x 3
    tapered phalanges (index nearest the thumb) with flat
    varied knuckle ridges, subtle joint creases, nail beds +
    cuticles, sunk fingertip pads, finger-base pads, webbing.
    Fist (grip->1): fingers wrap the palm (MCP ~82, PIP ~112,
    DIP ~66 deg, tips tuck to the palm), proximal grooves and
    fingertip contact shadows appear, and the thumb crosses
    OVER the folded index/middle fingers with its own contact
    shadow -- v4 hid the thumb inside an oval palm under a
    row of knuckle balls.
    v10: `detail` is the LOD scalar (1.0 closeup, 0.6 body
    shot, 0.4 distant): palm/digit/knuckle tessellation and
    every ancillary mesh scale by tier, anatomy does not.
    Even at detail=1.0 the buried/ancillary meshes are
    retessellated to on-screen size (knuckle facets, creases,
    pads, mounds, sunk dorsal plate were 176-280 verts each
    for caps a few pixels across).
    v12: dorsal bridge loft over the fist MCP arc (sunk in
    the palm when open), thumb v12 profile, thenar re-axed
    along the thumb metacarpal.  See module docstring.
    v13: bridge domes through the MCP heads (heads sink
    further in a fist so the bridge skin carries the lobes),
    stylised thumb (v13 profile, paddle radii, gentle open
    arc), palm dorsal eminence/valley form."""
    grip = float(np.clip(grip, 0.0, 1.0))
    skin = _hand_skin(skin)   # v15: no orange hands
    detail = float(np.clip(detail, 0.2, 1.0))
    tier = _detail_tier(detail)

    def _sr(hi, mid, lo):
        """(seg, rings) for an ancillary mesh by LOD tier."""
        return (hi, mid, lo)[tier]
    fwd = np.asarray(forward, float)
    fwd /= np.linalg.norm(fwd)
    side_v = np.cross(np.array([0, 1, 0.0]), fwd)
    if np.linalg.norm(side_v) < 0.1:
        side_v = np.array([1, 0, 0.0])
    side_v /= np.linalg.norm(side_v)
    up_v = np.cross(fwd, side_v)      # dorsal direction
    rot = np.stack([side_v, up_v, fwd], axis=1)
    meshes = []
    # v14: fist terms (bridge emergence, knuckle sink, thumb
    # cross) start at grip 0.40 -- at 0.55 the mid-grip dorsal
    # scalloped into separate knuckle teeth before the bridge
    # skin arrived
    fist = float(np.clip((grip - 0.40) / 0.60, 0.0, 1.0))
    fist = fist * fist * (3 - 2 * fist)     # smoothstep
    # wrist: elongated bridge forearm->palm (v4's near-ball
    # read as a separate egg under the palm); v9 narrower and
    # longer so it runs into the loft's straight sides;
    # v12 slightly fuller/longer so the palm proximal edge
    # does not shelf over a pinched wrist in dorsal view
    seg_n, rings_n = _sr((12, 8), (10, 7), (8, 6))
    meshes.append(_ellipsoid(wrist - fwd * 0.006,
                             (0.054, 0.028, 0.078), skin * 0.98,
                             name="wrist", rot=rot,
                             seg=seg_n, rings=rings_n))
    palm_c = wrist + fwd * 0.10
    meshes.append(_palm_loft(palm_c, fwd, side_v, up_v, side,
                             skin, grip, detail=detail))
    # dorsal metacarpal plate: sunk fully under the loft
    # surface (v9 loft owns the dorsal form; any lens proud
    # of it prints its own arc edge on the fist back); v10
    # it is invisible by design, so it tessellates like it
    seg_n, rings_n = _sr((10, 6), (8, 5), (8, 4))
    meshes.append(_ellipsoid(
        palm_c + up_v * 0.006 + fwd * 0.026,
        (0.080, 0.0024, 0.092), skin * 1.002,
        name="dorsal-metacarpal", rot=rot,
        seg=seg_n, rings=rings_n))
    # v7: metacarpal planes/valleys are baked into the palm
    # loft geometry+colour (see _palm_loft); the separate
    # ridge/valley ellipsoid meshes printed slot stripes on
    # the dorsal in every version that had them.
    # palmar mounds: elongated, flattened, merged into the loft
    # (thenar grows as the fist closes around it).  v12: the
    # thenar long axis follows the thumb metacarpal (diagonal
    # toward the thumb side) instead of running parallel to
    # the fingers -- the axis-aligned ellipsoid measured
    # 39 deg off the thumb and read as a separate palm egg;
    # hypothenar fuller and angled along the ulnar border
    seg_n, rings_n = _sr((12, 8), (10, 7), (8, 6))
    meshes.append(_oriented(
        palm_c + side_v * side * 0.040
        - up_v * (0.015 - 0.002 * fist) - fwd * 0.002,
        fwd + side_v * side * 0.42 - up_v * 0.08, up_v,
        (0.036, 0.019 + 0.0025 * fist, 0.088), skin * 0.98,
        "thenar", seg=seg_n, rings=rings_n))
    meshes.append(_oriented(
        palm_c - side_v * side * 0.044 - up_v * 0.012
        - fwd * 0.008,
        fwd - side_v * side * 0.10, up_v,
        (0.029, 0.016, 0.078), skin * 0.96, "hypothenar",
        seg=seg_n, rings=rings_n))
    # palm crease geometry: dark incised segments lying on the
    # palmar surface (life / head / heart lines) -- vertex
    # colour alone washed out at phone size
    def _palm_pt(uu, t):
        hw = float(np.interp(t, (0.0, 0.3, 0.62, 1.0),
                             (0.052, 0.086, 0.098, 0.091)))
        ht = float(np.interp(t, (0.0, 0.3, 0.62, 1.0),
                             (0.023, 0.032, 0.0285, 0.021)))
        # sit proud of the dished palmar surface (dish+swell
        # push it ~0.01 past ht at the centre)
        return palm_c + fwd * (-0.138 + 0.248 * t) \
            + side_v * (side * uu * hw * 0.94) \
            - up_v * (ht + 0.0095)
    crease_curves = (
        [(0.58 - 0.80 * (t - 0.52) ** 2
          - 0.30 * max(0.52 - t, 0.0), t)
         for t in np.linspace(0.10, 0.84, 9)],          # life
        [(uu, 0.60 - 0.07 * uu)
         for uu in np.linspace(0.52, -0.62, 8)],        # head
        [(uu, 0.81 + 0.025 * math.sin(uu * 3.0))
         for uu in np.linspace(-0.66, 0.34, 8)],        # heart
    )
    seg_n, rings_n = _sr((6, 4), (6, 3), (5, 3))
    for curve in crease_curves:
        pts_c = [_palm_pt(uu, t) for uu, t in curve]
        for a_pt, b_pt in zip(pts_c, pts_c[1:]):
            seg_v = b_pt - a_pt
            # overlapping segments: ellipsoid ends taper, so
            # half-length segments dashed like stitches;
            # v10 a 6-gon carries a 0.004-wide incised line
            meshes.append(_oriented(
                (a_pt + b_pt) / 2, seg_v, -up_v,
                (0.0026, 0.0018,
                 max(np.linalg.norm(seg_v) * 0.74, 0.005)),
                skin * 0.90, "palm-crease",
                seg=seg_n, rings=rings_n))
    # palm heel / carpal mound at the wrist, palmar side
    # (v12 fuller, bridging palm loft into the wrist mass)
    seg_n, rings_n = _sr((12, 8), (10, 7), (8, 6))
    meshes.append(_ellipsoid(
        palm_c - up_v * 0.013 - fwd * 0.076,
        (0.056, 0.018, 0.042), skin * 0.96, name="palm-heel",
        rot=rot, seg=seg_n, rings=rings_n))
    # index..pinky: lengths, base radii, MCP arc (middle leads,
    # pinky sits back); index is on the THUMB side (v3 reversed)
    # v14: ~7% shorter, ~16% thicker (below) -- length was
    # the skeletal read, not just radius
    finger_len = ((0.079, 0.056, 0.046), (0.089, 0.063, 0.050),
                  (0.083, 0.058, 0.047), (0.064, 0.044, 0.038))
    # v9: +8% over v6 slim digits so folded fingers press
    # together into one front wall instead of separated toes;
    # v10 proximal stays full (+2%) while the segment radii
    # below taper harder, so lobes narrow toward the tip
    # instead of ending in uniform toe rounds.
    # v11: +4-5% again -- open fingers still read as thin
    # sticks, mostly because the tube ellipse squeezed the
    # across axis (see ellipse below); radii alone were
    # near-anatomical, apparent width was not
    base_r = (0.0260, 0.0272, 0.0260, 0.0220)
    digit_seg = (16, 13, 11)[tier]
    mcp_arc = (0.104, 0.114, 0.108, 0.090)
    # v5 fist wrap: PIP/DIP fold far enough that fingertips
    # tuck onto the palm instead of hovering in a claw;
    # v14 a touch gentler so thicker digits deform, not clip
    # v15: MCP curl deepens so proximal phalanges turn down
    # sooner -- at 1.36 rad their backs crested as domes
    curls = (0.04 + grip * 1.48, 0.06 + grip * 1.84,
             0.04 + grip * 1.28)
    # v11: pinky head scale up (0.84 left its lobe separated
    # from the arc, overlap 0.76 vs 0.96-0.97 for the rest)
    knuckle_scale = (1.00, 1.06, 1.02, 0.94)   # middle leads
    bases, finger_pts = [], []
    for fi in range(4):
        off = side * (1.5 - fi) * 0.0515
        # v15: finger bases drop as the fist closes so the
        # folded proximal phalanges sit IN the dorsal plane
        # instead of cresting above it as domes
        p = palm_c + side_v * off + fwd * mcp_arc[fi] \
            + up_v * (0.006 - 0.007 * fist)
        bases.append(p)
        # gentle fan when open, fingers gather as grip rises
        spread = side_v * np.sign(off) * abs(1.5 - fi) \
            * 0.036 * (1.0 - grip * 0.75)
        direction = fwd + spread
        direction = direction / np.linalg.norm(direction)
        dorsal = up_v.copy()
        pts, dirs, dors = [p], [], []
        for seg_i, seg_len in enumerate(finger_len[fi]):
            # proper rotation toward the palm (-up_v) about the
            # axis perpendicular to dorsal and direction
            axis = np.cross(dorsal, direction)
            axis = axis / max(np.linalg.norm(axis), 1e-9)
            c = curls[seg_i]
            for vec_name in ("direction", "dorsal"):
                v = direction if vec_name == "direction" else dorsal
                v = v * math.cos(c) + np.cross(axis, v) \
                    * math.sin(c) + axis * (axis @ v) \
                    * (1 - math.cos(c))
                if vec_name == "direction":
                    direction = v / np.linalg.norm(v)
                else:
                    dorsal = v / np.linalg.norm(v)
            dirs.append(direction.copy())
            dors.append(dorsal.copy())
            p = p + direction * seg_len
            pts.append(p)
        r = base_r[fi]
        # v10 segment taper: proximal full, middle/distal
        # step down harder (was 0.90/0.78/0.60); v11 tip
        # radius up a touch (0.55 -> 0.58, needle tip)
        # v16: taper steps down harder per phalanx
        radii = [r, r * 0.905, r * 0.81, r * 0.67]
        finger_pts.append(pts)
        # v11 ellipse: _tube's ellipse scales the ACROSS axis,
        # so 0.84 made every finger narrower across than deep
        # (measured 0.86) -- the thin-stick read.  A real
        # finger is wider across than thick: 1.05, with the
        # v11 dorsal flattening keeping the top a plane
        meshes.append(_tapered_digit(pts, radii, skin, "finger",
                                     seg=digit_seg, dorsals=dors,
                                     ellipse=1.08, gentle=True,
                                     profile="v16"))
        # Knuckle facets on their anatomical axes (v9).  The
        # MCP prominence is the metacarpal head: its facet
        # runs along the metacarpal (fwd/up) whatever the
        # proximal phalanx does.  v8 aimed it along dirs[0],
        # which in a fist points palmar -- parallel to dorsal,
        # so the frame degenerated and the facet printed as a
        # flat horizontal oval disc on the palm edge.  Wide
        # across so neighbouring heads meet in one arc with
        # shallow valleys; ring/pinky step palmar/proximal as
        # the ulnar side cups.  PIP/DIP prominences are the
        # proximal/middle phalanx heads: axis = that segment,
        # sized flush with its tube (v8 used the NEXT segment
        # and shrank them, so they floated as ovals).
        mcp_step = ((0.008, 0.000), (0.007, 0.001),
                    (0.008, -0.001), (0.006, -0.002))[fi]
        meshes.append(_knuckle(
            pts[0] - fwd * (mcp_step[0]
                            + fist * (0.012, 0.012,
                                      0.014, 0.016)[fi])
            + up_v * (mcp_step[1]
                      - fist * (0.002, 0.002,
                                0.004, 0.007)[fi]),
            fwd, up_v, r * 0.98, skin,
            # v15: heads shrink a touch in a fist (was +2%:
            # bigger heads = bigger domes)
            scale=knuckle_scale[fi] * (1 - 0.03 * fist),
            # v11: heads wider/longer and sunk deeper, taper
            # eased -- v10's narrower heads (overlap 0.90 of
            # centre spacing) stood as four separated toe
            # lobes in clay; now neighbouring heads meet and
            # the row reads as one knuckle arc.  Cap carry
            # up so the top domes instead of clamping flat
            across_k=0.96 + 0.04 * fist,
            # v13: heads sink further as the fist closes so
            # the domed bridge skin, not the knuckle mesh,
            # is the visible lobe surface; v14 flatter still;
            # v15 flattest -- the dome is the fault, not a
            # feature, so the facet nearly vanishes in a fist
            dorsal_k=0.40 - 0.10 * fist,
            # along shortens a little as the fist closes:
            # the long axis points distally, so at full
            # length the head tip pokes past the palm edge
            # as a toe (the proximal setback above carries
            # most of that fix; span z/x stays elongated)
            along_k=1.32 - 0.12 * fist,
            centre_k=-0.36 - 0.18 * fist, cap_k=0.30,
            cap_carry=0.48, soft=True, crease_k=0.012,
            taper_k=0.42 - 0.14 * fist, detail=detail))
        # v10 PIP/DIP de-plated, v11 further: the cap clamp
        # still printed a flat plate (plate_frac 0.279).
        # Cap now starts near the dome top with 0.85
        # carry-over (barely clamped), centre sunk to the
        # joint, across narrower and along longer -- a domed
        # ridge rolling into the phalanx, not a facet disc
        # v15: PIP/DIP facets sink/flatten as the fist closes
        # -- at full grip they were the front-wall domes
        meshes.append(_knuckle(
            pts[1] - dirs[0] * 0.004, dirs[0], dors[0],
            radii[1], skin, scale=knuckle_scale[fi] ** 0.5,
            across_k=0.74, dorsal_k=0.40 - 0.08 * fist,
            along_k=1.32,
            centre_k=0.02 - 0.14 * fist, cap_k=0.40,
            cap_carry=0.92,
            soft=True, crease_k=0.012, taper_k=0.60,
            detail=detail))
        meshes.append(_knuckle(
            pts[2] - dirs[1] * 0.003, dirs[1], dors[1],
            radii[2], skin,
            across_k=0.66, dorsal_k=0.42 - 0.08 * fist,
            along_k=1.28,
            centre_k=0.0 - 0.12 * fist, cap_k=0.40,
            cap_carry=0.97,
            soft=True, crease_k=0.012, taper_k=0.55,
            detail=detail))
        # joint creases: narrow, sunk, darker -- a line, not a
        # ring disc slicing the finger (v4 caterpillar tell).
        # v9 axis = proximal segment (dirs[ji] in a fist is
        # parallel to dors[ji-1]: the same degenerate frame
        # that ovalled the knuckles), sunk deeper as the fist
        # closes so no crease plate floats on the fold
        seg_n, rings_n = _sr((8, 4), (7, 4), (6, 3))
        for ji in (1, 2):
            dor = dors[ji - 1]
            sink = 0.66 - fist * (0.18 if ji == 1 else 0.10)
            # v11: narrower/thinner/lighter -- the crease
            # lens was part of the PIP plate + side groove
            meshes.append(_oriented(
                pts[ji] + dor * radii[ji] * sink,
                dirs[ji - 1], dor,
                (radii[ji] * 0.62, 0.0011, radii[ji] * 0.08),
                skin * 0.975, "knuckle-crease",
                seg=seg_n, rings=rings_n))
            # palmar joint crease opposite it
            meshes.append(_oriented(
                pts[ji] - dor * radii[ji] * 0.68,
                dirs[ji - 1], dor,
                (radii[ji] * 0.62, 0.0011, radii[ji] * 0.08),
                skin * 0.98, "finger-crease",
                seg=seg_n, rings=rings_n))
        meshes += _nail_bed(pts[2], pts[3], dors[2], radii[3],
                            skin, detail=detail, v10=True)
        meshes.append(_nail(pts[2], pts[3], dors[2], radii[3],
                            skin, detail=detail, v10=True))
        # fingertip pad sunk into the distal phalanx (v4's pad
        # bulged past the tube silhouette as an egg)
        seg_n, rings_n = _sr((9, 6), (8, 5), (7, 4))
        meshes.append(_oriented(
            pts[2] + (pts[3] - pts[2]) * 0.55
            - dors[2] * radii[3] * 0.66,
            dirs[2], dors[2],
            (radii[3] * 0.78, radii[3] * 0.44,
             finger_len[fi][2] * 0.32),
            np.clip(skin * np.array([1.01, 0.98, 0.97]), 0, 255),
            "fingertip-pad", seg=seg_n, rings=rings_n))
        # finger-base pad on the palm under each MCP: flat
        # and sunk, a mound not a ball
        seg_n, rings_n = _sr((9, 5), (8, 4), (7, 4))
        meshes.append(_oriented(
            pts[0] - fwd * 0.028 - up_v * 0.016, fwd, up_v,
            (0.027, 0.007, 0.034), skin * 0.99,
            "finger-base-pad", seg=seg_n, rings=rings_n))
        if fist > 0.05:
            # fingertip pressure shadow where the tip tucks
            # onto the palm, growing with fist tightness
            seg_n, rings_n = _sr((8, 4), (7, 4), (6, 3))
            meshes.append(_oriented(
                pts[3] + up_v * 0.010, fwd, up_v,
                (0.020 * fist + 0.006, 0.004, 0.026),
                skin * (0.90 - 0.08 * fist),
                "fingertip-contact", seg=seg_n, rings=rings_n))
    # interdigital webbing: flattened bridges between finger
    # bases, slightly shadowed, sunk below the dorsal plate;
    # in a fist they become the dark grooves between the
    # wrapped proximal phalanges
    for fi in range(3):
        # v9 webbing fills the valleys between knuckle heads
        # flush with the dorsal plane (v8 bulged past the
        # distal palm edge and scalloped the arc)
        # v11: webbing wider/longer and rising with the fist
        # to fill the valleys between MCP heads (toe-lobe
        # separation), lighter so it is skin, not shadow
        mid = (bases[fi] + bases[fi + 1]) / 2 + fwd * 0.012 \
            + up_v * (-0.001 + 0.005 * fist)
        seg_n, rings_n = _sr((9, 5), (8, 4), (7, 4))
        meshes.append(_oriented(
            mid, fwd, up_v,
            (0.038, 0.013 + 0.002 * fist, 0.052), skin * 0.985,
            "webbing", seg=seg_n, rings=rings_n))
        if fist > 0.05:
            # v11 groove slot shrunk + lightened: v10's
            # (0.005, 0.010, 0.024) at 0.87 skin printed a
            # strong dark slot in side profile; a groove is
            # a shallow shadow line, not a separate mesh
            # standing proud between the fingers
            gmid = (finger_pts[fi][1] + finger_pts[fi + 1][1]) / 2
            seg_n, rings_n = _sr((7, 5), (6, 4), (6, 3))
            meshes.append(_oriented(
                gmid, fwd, up_v,
                (0.0022, 0.0035 + 0.0015 * fist, 0.015),
                skin * (0.985 - 0.01 * fist), "finger-groove",
                seg=seg_n, rings=rings_n))
    # v12 dorsal bridge loft: metacarpals -> MCP arc skin,
    # sunk in the palm when open, stretching/rising with the
    # fist so shelf and knuckle lobes become one surface
    meshes.append(_dorsal_bridge(palm_c, fwd, side_v, up_v,
                                 side, skin, fist,
                                 detail=detail))
    # thumb: 3 segments from inside the thenar mound; opposition
    # rotates it across the palm toward the pinky as grip rises
    def _lerp_dir(a, b, t):
        v = a * (1 - t) + b * t
        return v / max(np.linalg.norm(v), 1e-9)
    t0 = palm_c + side_v * side * 0.050 - up_v * 0.016 \
        - fwd * 0.018
    d1 = _lerp_dir(side_v * side * 0.62 + fwd * 0.72 + up_v * 0.10,
                   side_v * side * 0.05 + fwd * 0.62 - up_v * 0.62,
                   grip ** 0.9)
    t1 = t0 + d1 * 0.086
    d2 = _lerp_dir(d1, -side_v * side * 0.35 + fwd * 0.45
                   - up_v * 0.45, 0.12 + 0.58 * grip)
    t2 = t1 + d2 * 0.070
    d3 = _lerp_dir(d2, -side_v * side * 0.55 + fwd * 0.25
                   - up_v * 0.45, 0.08 + 0.50 * grip)
    t3 = t2 + d3 * 0.058
    # v13 stylised arc: v12's open thumb ran near-straight
    # (joint bends 7+5 deg, a stick off the thenar).  Bend
    # the joints gently toward the palm/fingers, growing
    # distally, so the thumb curves like a drawn thumb;
    # scaled out as the fist cross takes over (fist thumb
    # positions below are unchanged)
    arc = 1.0 - fist
    t1 = t1 - side_v * side * 0.005 * arc - up_v * 0.003 * arc
    t2 = t2 - side_v * side * 0.011 * arc - up_v * 0.011 * arc
    t3 = t3 - side_v * side * 0.018 * arc - up_v * 0.020 * arc \
        - fwd * 0.006 * arc
    d2, d3 = t2 - t1, t3 - t2
    if fist > 0.0:
        # fist: thumb crosses OVER the folded index/middle
        # phalanges (front face up ~-0.10), tip reaching the
        # ring finger -- not buried in the palm as in v4
        ft1 = palm_c + side_v * side * 0.058 - up_v * 0.072 \
            + fwd * 0.042
        ft2 = palm_c + side_v * side * 0.006 - up_v * 0.108 \
            + fwd * 0.084
        ft3 = palm_c - side_v * side * 0.046 - up_v * 0.100 \
            + fwd * 0.068
        t1 = t1 * (1 - fist) + ft1 * fist
        t2 = t2 * (1 - fist) + ft2 * fist
        t3 = t3 * (1 - fist) + ft3 * fist
        d2, d3 = t2 - t1, t3 - t2
    # thumb-base mound so the tube never starts as a flat cut
    # (v12 longer/fuller, merging thenar into the metacarpal;
    # v13 wider to meet the paddle metacarpal)
    seg_n, rings_n = _sr((10, 7), (9, 6), (8, 5))
    meshes.append(_oriented(t0 + (t1 - t0) * 0.30, t1 - t0,
                            up_v, (0.040, 0.032, 0.062),
                            skin * 0.98, "thumb-base",
                            seg=seg_n, rings=rings_n))
    # v10 thumb taper steps down harder distally, like
    # fingers; v11 radii up slightly with the fingers so the
    # open thumb is not the thinnest stick on the hand;
    # v12 radii + v12 profile (belly/pinch/pad) + across-full
    # ellipse: the thumb carries metacarpal volume instead
    # of running as a uniform round stick.  v13 stylised
    # paddle radii: distal steps down gentler (paddle, not
    # needle) with the v13 profile's blunt tip
    thumb_r = [r0 + (r1 - r0) * fist for r0, r1 in
               zip((0.036, 0.031, 0.0265, 0.0215),
                   (0.038, 0.033, 0.0285, 0.023))]
    thumb_dorsal = up_v * (1 - 0.45 * grip) \
        + side_v * side * (0.50 + 0.25 * grip)
    if fist > 0.0:
        # across the fingers the thumbnail faces palmar-out
        fist_dorsal = -up_v * 0.88 + side_v * side * 0.34 \
            + fwd * 0.18
        thumb_dorsal = thumb_dorsal * (1 - fist) \
            + fist_dorsal * fist
    meshes.append(_tapered_digit(
        [t0, t1, t2, t3], thumb_r, skin, "thumb", seg=digit_seg,
        dorsals=[thumb_dorsal] * 3, ellipse=1.12, gentle=True,
        profile="v16"))
    # v9 thumb knuckles on the proximal segment axis, flush
    # soft facets like the fingers (v8 used the next segment);
    # v11 de-plated like PIP/DIP (sunk domed ridge);
    # v12 sized to the fuller thumb tube; v13 wider/flatter
    # paddle ridges sized to the v13 tube, sunk a touch so
    # they read as joints in the paddle, not beads on it
    meshes.append(_knuckle(
        t1, t1 - t0, thumb_dorsal, 0.030, skin,
        name="thumb-knuckle", across_k=0.82, dorsal_k=0.38,
        along_k=1.30, centre_k=0.02, cap_k=0.38,
        cap_carry=0.80, soft=True, crease_k=0.012,
        taper_k=0.58, detail=detail))
    meshes.append(_knuckle(
        t2, t2 - t1, thumb_dorsal, 0.0255, skin,
        name="thumb-knuckle", across_k=0.80, dorsal_k=0.36,
        along_k=1.20, centre_k=0.02, cap_k=0.36,
        cap_carry=0.80, soft=True, crease_k=0.012,
        taper_k=0.52, detail=detail))
    if fist > 0.05:
        seg_n, rings_n = _sr((8, 4), (7, 4), (6, 3))
        meshes.append(_oriented(
            (t2 + t3) / 2 + up_v * 0.020, d3, -up_v,
            (0.016 + 0.010 * fist, 0.005, 0.045),
            skin * (0.88 - 0.08 * fist),
            "thumb-contact-shadow", seg=seg_n, rings=rings_n))
    # v13 nail/pad sized to the paddle distal phalanx
    meshes += _nail_bed(t2, t3, thumb_dorsal, 0.021, skin,
                        detail=detail, v10=True)
    meshes.append(_nail(t2, t3, thumb_dorsal, 0.021, skin,
                        name="thumb-nail", detail=detail,
                        v10=True))
    seg_n, rings_n = _sr((9, 6), (8, 5), (7, 4))
    meshes.append(_oriented(
        t2 + (t3 - t2) * 0.55
        - thumb_dorsal / np.linalg.norm(thumb_dorsal) * 0.010,
        d3, thumb_dorsal, (0.019, 0.012, 0.024),
        np.clip(skin * np.array([1.01, 0.98, 0.97]), 0, 255),
        "fingertip-pad", seg=seg_n, rings=rings_n))
    # thumb-index web: the big triangular bridge, shadowed
    seg_n, rings_n = _sr((9, 5), (8, 4), (7, 4))
    meshes.append(_oriented(
        (bases[0] + t1) / 2 - up_v * 0.002, fwd, up_v,
        (0.048, 0.014, 0.054), skin * 0.96, "webbing",
        seg=seg_n, rings=rings_n))
    return meshes


# ---------------------------------------------------------------- limbs

def _limb_points(origin, raise_deg, out_deg, elbow_deg, side,
                 upper_len, fore_len, swing_deg=0.0, bend_sign=1.0):
    """Two-bone FK (arms).  raise = forward swing, out = abduction,
    elbow = forearm bend."""
    raise_r = math.radians(raise_deg + swing_deg)
    out_r = math.radians(out_deg)
    d1 = np.array([side * math.sin(out_r) * math.cos(raise_r),
                   -math.cos(out_r) * math.cos(raise_r),
                   math.sin(raise_r)])
    elbow = origin + d1 * upper_len
    total = raise_r + bend_sign * math.radians(elbow_deg)
    d2 = np.array([side * math.sin(out_r) * math.cos(total) * 0.55,
                   -math.cos(out_r) * math.cos(total),
                   math.sin(total)])
    d2 = d2 / np.linalg.norm(d2)
    wrist = elbow + d2 * fore_len
    return elbow, wrist, d2


def _profile_points(a, b, profile):
    """Sample points along a->b at profile fractions; profile is a
    list of (t, radius).  Returns (points, radii) for _tube."""
    pts = [a + (b - a) * t for t, _ in profile]
    return pts, [r for _, r in profile]


def foot_trajectory(phase, side, amp):
    """Ankle target + shoe pitch for one foot in a walk cycle.

    Stance (u < STANCE_FRAC): ankle travels front->back LINEARLY
    (ground lock), height constant, pitch heel-strike -> flat ->
    toe-off.  Swing: ankle arcs forward with clearance, toe
    dorsiflexes before strike.  side -1 = left (phase offset pi).
    Returns (z, ankle_y, pitch_deg) in character space; pitch
    positive = toe down."""
    if amp <= 0.001:
        return 0.02, ANKLE_Y, 0.0
    u = ((phase + (math.pi if side < 0 else 0.0))
         / (2 * math.pi)) % 1.0
    travel = STRIDE_TRAVEL * amp
    if u < STANCE_FRAC:
        s = u / STANCE_FRAC
        z = travel * (0.5 - s)
        if s < 0.18:        # heel strike -> flat
            pitch = -16.0 * (1 - s / 0.18)
        elif s > 0.72:      # heel rise -> toe-off
            pitch = 34.0 * ((s - 0.72) / 0.28) ** 1.4
        else:
            pitch = 0.0
        return z, ANKLE_Y, pitch
    s = (u - STANCE_FRAC) / (1 - STANCE_FRAC)
    z = travel * (-0.5 + s)
    lift = 0.34 * amp * math.sin(math.pi * min(s * 1.12, 1.0)) ** 0.9
    pitch = 26.0 * (1 - s) - 14.0 * max(0.0, s - 0.72) / 0.28
    return z, ANKLE_Y + lift, pitch


def _leg_ik(hip, ankle):
    """Two-bone IK: knee pushed forward (+z).  Returns knee point.
    Reach is clamped so the leg never hyperextends or folds flat."""
    d = ankle - hip
    dist = min(np.linalg.norm(d), (THIGH + SHIN) * 0.995)
    dist = max(dist, abs(THIGH - SHIN) * 1.05)
    dn = d / np.linalg.norm(d)
    a = (THIGH ** 2 - SHIN ** 2 + dist ** 2) / (2 * dist)
    h = math.sqrt(max(THIGH ** 2 - a ** 2, 0.0))
    fwd = np.array([0, 0, 1.0])
    perp = fwd - dn * (fwd @ dn)
    perp /= max(np.linalg.norm(perp), 1e-9)
    return hip + dn * a + perp * h


def _arm_ik(shoulder, wrist, side, upper=0.82, fore=0.76):
    """Two-bone arm IK: elbow solved from shoulder->wrist target
    with a pole direction down/out/back, so the elbow hangs
    naturally below the shoulder-wrist line (prop grip, reach).
    Reach clamped inside full extension (no hyperextension)."""
    d = np.asarray(wrist, float) - np.asarray(shoulder, float)
    dist = float(np.clip(np.linalg.norm(d), abs(upper - fore) * 1.05,
                         (upper + fore) * 0.985))
    dn = d / max(np.linalg.norm(d), 1e-9)
    a = (upper ** 2 - fore ** 2 + dist ** 2) / (2 * dist)
    h = math.sqrt(max(upper ** 2 - a ** 2, 0.0))
    pole = np.array([side * 0.22, -1.0, -0.35])
    perp = pole - dn * (pole @ dn)
    perp /= max(np.linalg.norm(perp), 1e-9)
    return np.asarray(shoulder, float) + dn * a + perp * h


def _envelope_grip_meshes(center, skin, tightness=0.8):
    """Envelope prop + two true grip hands (H3, hands v4).

    Envelope is a thin box with flap V + seal.  Each hand: palm
    BEHIND the envelope with thenar/hypothenar mounds and a wrist
    bridge to the IK wrist target, four 3-phalanx fingers
    wrapping around the side edge (behind -> edge -> front face)
    with knuckle masses, webbing at the edge, nails on the front
    segment and fingertip pads flattened onto the paper, thumb
    diagonal across the front lower corner.  Layered contact
    shadows (soft outer + darker pressure core, darkening with
    tightness) sit under every front segment and fingertip so
    contact reads at phone size and nothing floats.  Wrists are
    solved by _arm_ik in build_body to the palm positions here:
    wrist target = centre + (side*0.36, -0.16, -0.08)."""
    c = np.asarray(center, float)
    W, H, T = 0.66, 0.44, 0.035
    front_z = c[2] + T / 2
    paper = np.array([232, 220, 196.0])
    meshes = [_box(c, (W, H, T), paper, name="envelope-prop")]
    # flap V: two thin raised strips top corners -> centre
    for side in (-1, 1):
        mid = c + np.array([side * W * 0.25, H * 0.28, T / 2 + 0.004])
        meshes.append(_box(mid, (W * 0.56, 0.018, 0.008),
                           paper * 0.88, name="envelope-flap",
                           rot=rotation_matrix(
                               roll_deg=side * 33)))
    meshes.append(_ellipsoid(c + np.array([0, H * 0.06, T / 2 + 0.006]),
                             (0.045, 0.045, 0.010),
                             np.array([168, 44, 52.0]),
                             name="envelope-seal", seg=14, rings=8))
    # address lines (dark thin strips, lower front)
    for i, dy in enumerate((-0.10, -0.16)):
        meshes.append(_box(c + np.array([-0.05 + i * 0.03, dy,
                                         T / 2 + 0.003]),
                           (0.30 - i * 0.07, 0.014, 0.006),
                           paper * 0.55, name="envelope-address"))
    press = float(np.clip(tightness, 0, 1))
    skin = _hand_skin(skin)   # v15: grip skin material runs warm
    grip = 0.55 + 0.45 * press
    pad_col = np.clip(skin * np.array([1.02, 0.98, 0.96]), 0, 255)
    for side in (-1, 1):
        palm_c = c + np.array([side * 0.30, -0.12, -0.055])
        meshes.append(_ellipsoid(palm_c, (0.095, 0.125, 0.042),
                                 skin, name="grip-palm"))
        # thenar mass at the front lower corner: the thumb
        # emerges from it instead of floating off the edge
        meshes.append(_ellipsoid(
            c + np.array([side * 0.315, -0.172, -0.020]),
            (0.058, 0.082, 0.050), skin * 0.97, name="grip-thenar"))
        # hypothenar mass along the outer palm edge
        meshes.append(_ellipsoid(
            c + np.array([side * 0.318, 0.015, -0.048]),
            (0.046, 0.098, 0.038), skin * 0.95,
            name="grip-hypothenar"))
        # wrist bridge palm -> IK wrist target (cuff meets hand,
        # no floating palm behind the envelope)
        wrist_t = c + np.array([side * 0.36, -0.16, -0.08])
        meshes.append(_tube(
            [palm_c + np.array([side * 0.01, -0.03, -0.01]),
             (palm_c + wrist_t) / 2, wrist_t],
            [0.058, 0.056, 0.060], skin * 0.98, seg=12,
            name="grip-wrist", ellipse=0.98))
        # four fingers wrap the side edge onto the front face:
        # base behind -> MCP at edge -> PIP rounding the edge ->
        # DIP on the front -> tip pressed flatter to the paper
        finger_y = []
        for fi in range(4):
            # v14: centres 0.064 apart on ~0.055-wide digits
            # so fingers touch like a real grip (v13: 0.079
            # apart on 0.043-wide digits, paper between each)
            # v15: spacing/reach/tip-drop vary per finger --
            # four identical parallel tubes read as sausages
            # however thick they are; a real grip fans, the
            # middle leads, the pinky falls short and lower
            # v16: spacing/reach/drop vary more -- index
            # highest and shortest-reaching of the long
            # three, middle leads, pinky low and short
            fy = c[1] + (0.139, 0.0785, 0.014, -0.0445)[fi]
            finger_y.append(fy)
            reach = (0.080, 0.110, 0.096, 0.062)[fi] * grip
            r = (0.0310, 0.0320, 0.0310, 0.0260)[fi]
            tip_z = front_z + 0.024 - 0.009 * press
            drop = (0.024, 0.033, 0.038, 0.044)[fi]
            pts = [
                np.array([c[0] + side * 0.272, fy, c[2] - 0.050]),
                np.array([c[0] + side * (W / 2 + 0.014),
                          fy - 0.002, c[2] - 0.026]),
                np.array([c[0] + side * (W / 2 + 0.017),
                          fy - drop * 0.25, front_z + 0.015]),
                np.array([c[0] + side * (W / 2 - reach * 0.55),
                          fy - drop * 0.62, front_z + 0.023]),
                np.array([c[0] + side * (W / 2 - reach),
                          fy - drop, tip_z]),
            ]
            # v16 taper: base full, each phalanx steps down
            # harder, fingertip clearly narrower than the
            # knuckle (contact pad/shadow below unchanged)
            radii = [r, r * 0.96, r * 0.89, r * 0.85, r * 0.62]
            # contact shadows FIRST (under the finger): soft
            # elongated shade under the front segment + darker
            # pressure core under the fingertip, offset down so
            # a crescent shows below the finger at phone size
            mid_front = (pts[3] + pts[4]) / 2
            meshes.append(_ellipsoid(
                np.array([mid_front[0], mid_front[1] - 0.017,
                          front_z + 0.003]),
                (reach * 0.36, 0.026, 0.004),
                paper * (0.92 - 0.08 * press),
                name="grip-contact-shadow", seg=12, rings=6))
            meshes.append(_ellipsoid(
                np.array([pts[4][0] - side * 0.004,
                          pts[4][1] - 0.016, front_z + 0.0045]),
                (0.040, 0.030, 0.004),
                paper * (0.86 - 0.10 * press),
                name="grip-contact-shadow", seg=12, rings=6))
            edge_dor = np.array([side * 0.75, 0, 0.65])
            meshes.append(_tapered_digit(
                pts, radii, skin, "grip-finger", seg=14,
                dorsals=[np.array([side * 0.9, 0, -0.2]),
                         edge_dor, np.array([0, 0, 1.0]),
                         np.array([0, 0, 1.0])],
                ellipse=1.02, gentle=True, profile="v16"))
            # knuckle masses: MCP/PIP dorsal faces the edge,
            # DIP dorsal faces the camera (+z); v14 soft
            # sunk facets, not legacy plates
            for k_pt, k_dir, k_dor, k_r in (
                    (pts[1], pts[2] - pts[1], edge_dor, radii[1]),
                    (pts[2], pts[3] - pts[2], edge_dor, radii[2]),
                    (pts[3], pts[4] - pts[3],
                     np.array([0, 0, 1.0]), radii[3])):
                meshes.append(_knuckle(
                    k_pt, k_dir, k_dor, k_r, skin,
                    name="grip-knuckle", across_k=0.88,
                    # v15 sunk/flatter: proud knuckle beads on
                    # a uniform tube = sausage links
                    dorsal_k=0.34, along_k=1.35, centre_k=-0.20,
                    cap_k=0.34, cap_carry=0.75, soft=True,
                    crease_k=0.03, taper_k=0.45))
            # nail + bed on the front (distal) segment, dorsal +z
            meshes += _nail_bed(pts[3], pts[4],
                                np.array([0, 0, 1.0]),
                                radii[4] * 0.86,
                                skin, name="grip-keratin-bed",
                                v10=True)
            meshes.append(_nail(pts[3], pts[4],
                                np.array([0, 0, 1.0]),
                                radii[4] * 0.86,
                                skin, name="grip-nail", v10=True))
            # fingertip pad flattened between tip and paper:
            # bridges the last gap, widens with pressure
            meshes.append(_ellipsoid(
                np.array([pts[4][0], pts[4][1] - 0.003,
                          front_z + 0.008]),
                (0.023 + 0.004 * press, 0.018 + 0.003 * press,
                 0.011), pad_col, name="grip-fingertip-pad",
                seg=12, rings=7))
        # webbing filling the gaps between fingers at the edge
        for fi in range(3):
            meshes.append(_ellipsoid(
                np.array([c[0] + side * (W / 2 + 0.006),
                          (finger_y[fi] + finger_y[fi + 1]) / 2
                          - 0.010, c[2] + 0.002]),
                (0.020, 0.034, 0.040), skin * 0.96,
                name="grip-webbing", seg=10, rings=7))
        # thumb: 3 segments diagonal across the front lower
        # corner, tip pressed to the paper like the fingers
        t_pts = [
            np.array([c[0] + side * 0.330, c[1] - 0.198,
                      front_z - 0.004]),
            np.array([c[0] + side * 0.272, c[1] - 0.150,
                      front_z + 0.030]),
            np.array([c[0] + side * 0.205, c[1] - 0.108,
                      front_z + 0.035]),
            np.array([c[0] + side * 0.172, c[1] - 0.086,
                      front_z + 0.028 - 0.009 * press]),
        ]
        t_mid = (t_pts[2] + t_pts[3]) / 2
        meshes.append(_ellipsoid(
            np.array([t_mid[0], t_mid[1] - 0.019,
                      front_z + 0.003]),
            (0.056, 0.028, 0.004), paper * (0.92 - 0.08 * press),
            name="grip-contact-shadow", seg=12, rings=6))
        meshes.append(_ellipsoid(
            np.array([t_pts[3][0] - side * 0.004,
                      t_pts[3][1] - 0.018, front_z + 0.0045]),
            (0.046, 0.034, 0.004), paper * (0.86 - 0.10 * press),
            name="grip-contact-shadow", seg=12, rings=6))
        thumb_dor = np.array([side * 0.38, 0.10, 1.0])
        # v16: thumb tapers harder still (v15 0.036->0.021
        # still read as the biggest sausage on the envelope)
        meshes.append(_tapered_digit(
            t_pts, [0.036, 0.032, 0.026, 0.020], skin,
            "grip-thumb", seg=14, dorsals=[thumb_dor] * 3,
            ellipse=1.06, gentle=True, profile="v16"))
        for k_pt, k_dir, k_r in (
                (t_pts[1], t_pts[2] - t_pts[1], 0.032),
                (t_pts[2], t_pts[3] - t_pts[2], 0.026)):
            meshes.append(_knuckle(
                k_pt, k_dir, thumb_dor, k_r, skin,
                name="grip-knuckle", across_k=0.86,
                dorsal_k=0.32, along_k=1.30, centre_k=-0.20,
                cap_k=0.34, cap_carry=0.75, soft=True,
                crease_k=0.03, taper_k=0.50))
        meshes += _nail_bed(t_pts[2], t_pts[3], thumb_dor, 0.020,
                            skin, name="grip-keratin-bed",
                            v10=True)
        meshes.append(_nail(t_pts[2], t_pts[3], thumb_dor, 0.020,
                            skin, name="grip-nail", v10=True))
        meshes.append(_ellipsoid(
            np.array([t_pts[3][0], t_pts[3][1] - 0.004,
                      front_z + 0.009]),
            (0.026 + 0.004 * press, 0.020 + 0.003 * press, 0.012),
            pad_col, name="grip-fingertip-pad", seg=12, rings=7))
    return meshes


def _shoe(ankle, pitch_deg, color, ground=False):
    """Shoe with sole/heel/toe volume, pitched about the ankle so
    heel-strike and toe-off read; sole sits at y=0 when flat.
    v14: a grounded (stance) shoe lifts by its pitch dip so the
    toe/heel never sinks below y=0 (was -0.068 at toe-off)."""
    pitch = math.radians(pitch_deg)
    rot = rotation_matrix(pitch_deg=pitch_deg)
    meshes = []
    # local: origin at ankle, toe +z, sole bottom exactly at
    # y=-ANKLE_Y so a flat shoe grounds at y=0 (sculpt v2: bigger,
    # longer toe, thick welt/sole, heel block -- weight reads)
    parts = [
        ((0, -0.098, 0.060), (0.128, 0.074, 0.255), 1.0),   # upper
        ((0, -0.130, 0.245), (0.122, 0.040, 0.140), 0.94),  # toe box
        ((0, -0.145, 0.075), (0.134, 0.025, 0.325), 0.50),  # sole
        ((0, -0.122, 0.080), (0.130, 0.016, 0.310), 1.45),  # welt
        ((0, -0.128, -0.150), (0.120, 0.036, 0.080), 0.65),  # heel
        ((0, -0.040, -0.055), (0.108, 0.095, 0.110), 0.96),  # collar
        ((0, -0.080, 0.120), (0.100, 0.048, 0.128), 1.06),   # vamp
    ]
    for centre, radii, tone in parts:
        c = ankle + np.asarray(centre) @ rot.T
        meshes.append(_ellipsoid(c, radii, np.asarray(color) * tone,
                                 name="shoe", rot=rot, seg=16,
                                 rings=9, specular=0.24,
                                 shininess=30))
    # lace bars across the vamp, sloping down toward the toe
    for i in range(3):
        c_local = np.array([0, -0.038 - i * 0.020,
                            0.055 + i * 0.055])
        meshes.append(_box(ankle + c_local @ rot.T,
                           (0.125, 0.014, 0.026),
                           np.asarray(color) * 1.7, name="shoe-lace",
                           rot=rot @ rotation_matrix(pitch_deg=22)))
    if ground:
        dip = min(float(m.verts[:, 1].min()) for m in meshes)
        if dip < 0.0:
            for m in meshes:
                m.verts = m.verts + np.array([0.0, -dip, 0.0])
    return meshes


# ---------------------------------------------------------------- cloth

def _verlet_replay(pinned, rest_pts, constraints, steps, dt,
                   force_fn, collide_fn=None, damping=0.985):
    """Deterministic verlet replay: start at rest, integrate
    `steps` ending at the pose instant.  pinned: {index: fn(t01)
    -> point} anchor tracks (t01 0..1 across the replay, so anchors
    move with the walk and cloth lags them).  constraints:
    (i, j, rest_len, stiffness).  force_fn(t01, pts) -> accel."""
    pts = rest_pts.copy()
    prev = rest_pts.copy()
    for step in range(steps):
        t01 = (step + 1) / steps
        for idx, fn in pinned.items():
            pts[idx] = fn(t01)
            prev[idx] = fn(max(t01 - 1 / steps, 0.0))
        accel = force_fn(t01, pts)
        new = pts + (pts - prev) * damping + accel * dt * dt
        prev, pts = pts, new
        for idx, fn in pinned.items():
            pts[idx] = fn(t01)
        # v6 speed: constraint solve in pure-Python floats.
        # Same Gauss-Seidel order/math as the NumPy version, but
        # ~126k tiny np.linalg.norm calls per frame cost 2.6s of
        # the 5s frame; float lists cost ~10x less.  Force and
        # collision stay NumPy at the step boundary.
        pl = pts.tolist()
        pinned_set = set(pinned)
        for _ in range(3):
            for i, j, rest, stiff in constraints:
                pi, pj = pl[i], pl[j]
                dx = pj[0] - pi[0]
                dy = pj[1] - pi[1]
                dz = pj[2] - pi[2]
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist < 1e-9:
                    dist = 1e-9
                diff = (dist - rest) / dist * 0.5 * stiff
                if i not in pinned_set:
                    pi[0] += dx * diff
                    pi[1] += dy * diff
                    pi[2] += dz * diff
                if j not in pinned_set:
                    pj[0] -= dx * diff
                    pj[1] -= dy * diff
                    pj[2] -= dz * diff
            if collide_fn is not None:
                pl = collide_fn(np.array(pl), pinned).tolist()
        pts = np.array(pl)
    return pts


def _coat_skirt(pose, torso_pt, coat, bob=None):  # bob via torso_pt (H1)
    """Verlet coat skirt (render v4, de-flared): pinned at a
    fitted waist, hip spring to clear the thigh, then a straight
    column fall with a slight hem taper -- the hem is NOT wider
    than the hip row (v3 solved to x-half 0.72 standing, 0.77
    walking: a dress cone, mostly collision ratchet from an
    oversized 0.35-radius infinite leg cylinder).  True front
    opening widening to the hem, five pleat folds (deeper at the
    back, flat front panels) baked into the rest shape and the
    shading, weighted hem (extra gravity + rest-shape spring on
    the lower rows so wind/stride cannot balloon it), asymmetric
    hem.  Collision is two tapered capsules per leg (hip->knee->
    ankle at the trouser tube's true radii), so cloth drapes
    over the forward knee instead of clipping or being shoved
    sideways.  Returns [grid, edge trims, hem trim, vent]."""
    cols, rows = 34, 11
    waist_y = 3.62
    phase = pose.walk_phase
    amp = pose.walk_amp

    def angle(j, t):
        gap = 0.04 + 0.26 * t ** 1.7       # front opening wedge
        return gap + (2 * math.pi - 2 * gap) * j / (cols - 1)

    def hem_y(a):
        ca, sa = math.cos(a), math.sin(a)
        # front lifted clear of the stride, back dropped, his
        # left a touch longer -- a cut coat hem, not a level
        # dress hem; v14 long tailored hem (was 2.38: legs
        # dominated the silhouette below a short column coat)
        return (2.18 + 0.13 * max(ca, 0.0) ** 2
                - 0.09 * max(-ca, 0.0) + 0.014 * sa)

    def fold_wave(a, t):
        """Radial pleat displacement (fraction of r): five main
        pleats + a finer break, deeper at the back/sides, near
        flat on the front panels, growing down the fall then
        settling at the weighted hem.  Accepts scalars or arrays
        (rest shape and fold shading share it, so they agree)."""
        back = 0.45 + 0.55 * np.maximum(-np.cos(a), 0.0) \
            + 0.25 * np.abs(np.sin(a))
        # v16: fold settles harder into the weighted hem
        # (0.30 -> 0.45) so a fold crest at the side cannot
        # spike the hem edge into a point
        amp_f = (0.008 + 0.034 * t ** 1.35) \
            * (1.0 - 0.45 * np.clip((t - 0.82) / 0.18, 0, 1) ** 2)
        return amp_f * back * (
            0.70 * np.sin(a * 5 + 0.7 + 0.35 * t)
            + 0.30 * np.sin(a * 9 + 2.1 - 0.50 * t))

    def ring_pt(j, t, t01):
        a = angle(j, t)
        ph = phase - (1 - t01) * 0.9 * amp
        sway = math.sin(ph) * 0.035 * amp * t
        # v4 column: fitted waist -> hip spring (clears thigh
        # outer x~0.54 at hip height) -> straight fall, slight
        # taper into the hem.  No continuous cone.
        r = 0.490 + 0.100 * math.sin(min(t * 1.5, 1.0)
                                     * math.pi / 2) \
            - 0.035 * max(t - 0.55, 0.0) / 0.45
        r *= 1.0 + float(fold_wave(a, t))
        y = waist_y + (hem_y(a) - waist_y) * t
        depth_k = 0.80 - 0.07 * math.cos(a)   # back hangs deeper
        return torso_pt([r * 1.02 * math.sin(a) + sway, y,
                         r * depth_k * math.cos(a)])

    rest = np.array([[ring_pt(j, i / (rows - 1), 1.0)
                      for j in range(cols)] for i in range(rows)])
    angles = np.array([[angle(j, i / (rows - 1))
                        for j in range(cols)] for i in range(rows)])
    flat = rest.reshape(-1, 3)
    pinned = {j: (lambda t01, j=j: ring_pt(j, 0.0, t01))
              for j in range(cols)}
    cons = []
    for i in range(rows):
        t_row_i = i / (rows - 1)
        for j in range(cols):
            if j < cols - 1:
                # horizontal: soft enough to gather into pleats,
                # stiffening into the weighted hem band
                cons.append((i * cols + j, i * cols + j + 1,
                             np.linalg.norm(rest[i, j]
                                            - rest[i, j + 1]),
                             0.72 + 0.24 * t_row_i ** 2))
            if i < rows - 1:
                cons.append((i * cols + j, (i + 1) * cols + j,
                             np.linalg.norm(rest[i, j]
                                            - rest[i + 1, j]),
                             0.97))
                if j < cols - 1:
                    # weak shear: drape, not a rigid truss
                    cons.append((i * cols + j,
                                 (i + 1) * cols + j + 1,
                                 np.linalg.norm(rest[i, j]
                                                - rest[i + 1, j + 1]),
                                 0.18))

    t_pts = np.repeat(np.linspace(0, 1, rows), cols)

    def force(t01, pts):
        ph = phase - (1 - t01) * 0.9 * amp
        wind = -2.0 * amp - 0.35     # headwind: cloth trails -z
        gust = math.sin(pose.time * 2.1 + ph * 0.5) * 0.5
        acc = np.tile(np.array([gust * 0.25, -7.5, wind]),
                      (len(pts), 1))
        # weighted hem: lower rows carry extra gravity and a
        # spring back to the rest column, so stride/wind lift
        # the hem as a band instead of ballooning the skirt
        acc[:, 1] -= 3.4 * t_pts ** 3
        # front panels get a weaker spring: the swing knee must
        # be able to push them aside through the opening instead
        # of the spring dragging them back over the thigh
        front = np.clip(np.cos(angles.ravel()), 0, 1)
        spring = 16.0 * np.clip(t_pts - 0.45, 0, None) ** 2 \
            * (1.0 - 0.70 * front)
        acc += (flat - pts) * spring[:, None]
        # stride pumping: hem kicked by alternating legs
        acc[:, 2] += np.sin(ph) * 0.45 * amp * \
            np.sign(np.sin(np.arange(len(pts)) % cols
                           / cols * 2 * math.pi))
        return acc

    def collide(pts, pinned):
        # Tapered leg capsules at the trouser tube's true radii
        # (thigh profile 0.32->0.22 hip->knee, shin 0.21->0.18),
        # solved from the same IK the legs use.  Push is along
        # the true 3D closest-point direction, so the front
        # panel drapes over the forward knee; the rest column
        # already clears the capsule at the sides, so there is
        # no collision ratchet inflating the circumference.
        bob_y = bob if bob is not None else 0.0
        for side in (-1, 1):
            z, ankle_y, _p = foot_trajectory(phase, side, amp)
            hip = np.array([side * 0.255, HIP_Y + bob_y, 0.0])
            ankle = np.array([side * 0.27, ankle_y, z])
            knee = _leg_ik(hip, ankle)
            for a_pt, b_pt, r0, r1 in (
                    (hip, knee, 0.345, 0.240),
                    (knee, ankle, 0.230, 0.200)):
                ab = b_pt - a_pt
                tt = np.clip(((pts - a_pt) @ ab)
                             / max(ab @ ab, 1e-9), 0.0, 1.0)
                closest = a_pt + tt[:, None] * ab
                d = pts - closest
                dist = np.linalg.norm(d, axis=1)
                rad = r0 + (r1 - r0) * tt + 0.015
                inside = dist < rad
                for idx in np.nonzero(inside)[0]:
                    if idx in pinned:
                        continue
                    # push horizontally only: a full 3D push lets
                    # the swing thigh ratchet the front edge up
                    # the capsule to waist height; cloth should
                    # slide around the leg, hem weight owns y
                    # front-opening edge columns do not collide:
                    # the swing leg emerges through the opening
                    # and the panel edge rests against the thigh
                    # side; colliding them drags the whole panel
                    # up over the knee (hem at waist height)
                    j = idx % cols
                    if j <= 1 or j >= cols - 2:
                        continue
                    dxz = d[idx][[0, 2]]
                    nxz = np.linalg.norm(dxz)
                    if nxz < 1e-6:
                        dxz = np.array([float(side), 0.0])
                        nxz = 1.0
                    dy = pts[idx, 1] - closest[idx, 1]
                    rad_xz = math.sqrt(max(rad[idx] ** 2 - dy ** 2,
                                           0.0004))
                    pts[idx, [0, 2]] = closest[idx][[0, 2]] \
                        + dxz / nxz * rad_xz
        return pts

    solved = _verlet_replay(pinned, flat, cons, steps=42,
                            dt=1 / 60, force_fn=force,
                            collide_fn=collide)
    grid = solved.reshape(rows, cols, 3)
    # v16 hem side points: a thigh-pushed or fold-crested
    # hem vertex dips below its neighbours and the hem trim
    # tube draws a point.  Smooth the last two rows' y
    # toward their neighbours (visual only, cloth state
    # untouched -- same fix as coat.py _smooth_hem).
    for row_i, k in ((rows - 1, 0.38), (rows - 2, 0.16)):
        ys = grid[row_i, :, 1].copy()
        avg = (np.roll(ys, 1) + ys + np.roll(ys, -1)) / 3.0
        avg[0], avg[-1] = ys[0], ys[-1]   # front opening edge
        grid[row_i, :, 1] = ys * (1 - k) + avg * k
    # fold shading from the SAME pleat wave as the rest shape:
    # ridge crests catch light, valleys fall dark, hem band
    # darkens like weighted cloth; front panels stay flatter
    t_row = np.linspace(0, 1, rows)[:, None]
    wave = fold_wave(angles, t_row)
    fold = np.clip(1.0 + 2.4 * wave, 0.78, 1.16)
    shade = (0.90 + 0.08 * t_row) * (1 - 0.18 * t_row ** 3)
    colors = np.asarray(coat)[None, None, :] \
        * (shade * fold)[:, :, None]
    meshes = [_grid_mesh(grid, colors, name="coat-skirt-cloth",
                         specular=0.03, shininess=9)]
    # front-opening edge trims + hem trim define the silhouette
    for j in (0, cols - 1):
        meshes.append(_tube([grid[i, j] for i in range(rows)],
                            0.020, np.asarray(coat) * 0.62, seg=8,
                            name="coat-skirt-edge",
                            specular=0.03, shininess=9))
    meshes.append(_tube([grid[-1, j] for j in range(cols)],
                        0.015, np.asarray(coat) * 0.70, seg=7,
                        name="coat-skirt-hem",
                        specular=0.03, shininess=9))
    # back vent: a dark slit line up the centre back from the hem
    mid = cols // 2
    meshes.append(_tube([grid[i, mid] + np.array([0, 0, -0.012])
                         for i in range(rows - 4, rows)],
                        0.014, np.asarray(coat) * 0.45, seg=6,
                        name="coat-back-vent",
                        specular=0.02, shininess=8))
    return meshes


def _scarf_tail(pose, torso_pt, scarf, bob=None):  # bob via torso_pt (H1)
    """Verlet ribbon chain pinned at the wrap, streaming in walk
    headwind with gravity droop.  Sculpt v3: the rest shape is a
    true S-curve (bulges out over the chest, crosses diagonally,
    tip swings back), built as a 5-column ribbon with fold waves
    across its width, a tapered diagonal tip and varied fringe,
    plus a short second end tucked at the knot.  v2's near-
    straight 3-column strip read as a tie."""
    n = 11
    anchor = torso_pt([0.24, 4.83, 0.34])
    rest = np.array([anchor + np.array(
        [-0.030 * i + 0.085 * math.sin(i * 0.55),
         -0.135 * i,
         0.018 * i + 0.055 * math.sin(i * 0.70)])
        for i in range(n)])
    phase, amp = pose.walk_phase, pose.walk_amp

    def pin(t01):
        ph = phase - (1 - t01) * 0.9 * amp
        return torso_pt([0.24 + math.sin(ph) * 0.02 * amp,
                         4.83, 0.34])

    cons = [(i, i + 1, np.linalg.norm(rest[i] - rest[i + 1]), 0.98)
            for i in range(n - 1)]
    # bend resistance stiff enough to keep the S-curve under
    # gravity instead of ironing it straight (v3)
    cons += [(i, i + 2, np.linalg.norm(rest[i] - rest[i + 2]), 0.55)
             for i in range(n - 2)]
    cons += [(i, i + 3, np.linalg.norm(rest[i] - rest[i + 3]), 0.20)
             for i in range(n - 3)]

    def force(t01, pts):
        ph = phase - (1 - t01) * 0.9 * amp
        flutter = np.sin(ph * 2 + np.arange(n) * 0.9) * 1.9 * amp
        acc = np.tile(np.array([0.0, -5.4, -3.4 * amp - 0.4]),
                      (n, 1))
        # wool shape memory: spring toward the S-curve rest shape
        # (loop-1 render proved gravity+bend constraints alone
        # iron the drape straight); stronger toward the tip,
        # weaker in walk so flutter still moves it
        k = (30.0 - 14.0 * amp) * np.linspace(0.15, 1.0, n)
        acc += (rest - pts) * k[:, None]
        acc[:, 0] += (flutter + 0.9 * amp) * np.linspace(0, 1, n)
        acc[:, 1] += np.cos(ph * 2 + np.arange(n)) * 0.8 * amp \
            * np.linspace(0, 1, n)
        return acc

    def collide(pts, pinned):
        # keep the ribbon on the curved chest surface (v3: a
        # flat z plane ironed the drape into a rectangle)
        front_z = 0.30 + 0.14 * np.exp(
            -((pts[:, 1] - 4.35) / 0.58) ** 2)
        front = (pts[:, 2] < front_z) & (pts[:, 1] < 4.85) \
            & (pts[:, 1] > 3.35) & (np.abs(pts[:, 0]) < 0.48)
        pts[front, 2] = front_z[front]
        return pts

    solved = _verlet_replay({0: pin}, rest, cons, steps=42,
                            dt=1 / 60, force_fn=force,
                            collide_fn=collide, damping=0.975)
    # 5-column ribbon: fold waves across the width, edges curl
    # back, width tapers to the tip, twist grows down the drape,
    # and the last rows are cut on a diagonal
    us = (-1.0, -0.5, 0.0, 0.5, 1.0)
    cols_pts = [[] for _ in us]
    for i, p in enumerate(solved):
        t = i / (n - 1)
        w = 0.152 * (1 - 0.36 * t)
        twist = 0.20 + 0.38 * t \
            + math.sin(i * 0.55 + phase * 0.4) * 0.30 * amp
        diag = 0.075 * max(0.0, (t - 0.8) / 0.2)   # diagonal cut
        for ci, u in enumerate(us):
            zoff = 0.036 * (1 - u * u) - 0.022 * u * u \
                + 0.013 * math.sin(i * 0.9 + u * 2.4)
            cols_pts[ci].append(p + np.array([
                u * w * math.cos(twist),
                u * w * math.sin(twist) - diag * (u + 1) / 2,
                zoff]))
    grid = np.stack([np.array(c) for c in cols_pts], axis=1)
    # woven bands: stripe pair near the tip + faint length stripes
    band = np.ones(n)
    band[-4] = 0.70
    band[-3] = 1.10
    band[::3] *= 0.94
    colors = np.asarray(scarf)[None, None, :] * \
        (np.linspace(1.02, 0.84, n) * band)[:, None, None] * \
        np.array([0.70, 0.96, 1.09, 0.94, 0.76])[None, :, None]
    meshes = [_grid_mesh(grid, colors, name="scarf-tail-cloth",
                         specular=0.025, shininess=8)]
    # fringe: varied-length curved strands off the diagonal tip,
    # splaying and fluttering with the walk phase
    tip_row = grid[-1]
    for k in range(9):
        f = k / 8
        base = tip_row[0] * (1 - f) + tip_row[-1] * f
        length = 0.115 + 0.065 * abs(math.sin(k * 2.3 + 0.7))
        sway = math.sin(phase * 2 + k * 1.1) * 0.035 * amp
        mid = base + np.array([(f - 0.5) * 0.05 + sway * 0.5,
                               -length * 0.55, 0.012])
        end = base + np.array([(f - 0.5) * 0.10 + sway,
                               -length, -0.04 * amp])
        meshes.append(_tube([base, mid, end],
                            [0.011, 0.009, 0.006],
                            np.asarray(scarf) * (0.82 + 0.05 * (k % 3)),
                            seg=6, name="scarf-fringe",
                            specular=0.025, shininess=8))
    # short second end tucked beside the knot, curving out over
    # the chest -- a wrapped scarf has two ends, not one tie strip
    short_pts = []
    for i in range(6):
        t = i / 5
        c = torso_pt([0.30 + 0.13 * math.sin(t * 1.9),
                      4.81 - 0.52 * t,
                      0.31 + 0.07 * math.sin(t * math.pi)])
        w = 0.088 * (1 - 0.25 * t)
        short_pts.append([c + np.array([-w, 0.02, -0.018]),
                          c + np.array([0, 0, 0.026]),
                          c + np.array([w, -0.02, -0.018])])
    short_grid = np.array(short_pts)
    short_colors = np.asarray(scarf)[None, None, :] * \
        np.linspace(0.92, 0.78, 6)[:, None, None] * \
        np.array([0.74, 1.02, 0.80])[None, :, None]
    meshes.append(_grid_mesh(short_grid, short_colors,
                             name="scarf-tail-short",
                             specular=0.025, shininess=8))
    return meshes


# ---------------------------------------------------------------- body

def build_body(p: CharacterParams, wd: WardrobeParams,
               pose: BodyPose):
    """Torso/arms/legs/wardrobe meshes (no head)."""
    meshes = []
    coat = np.asarray(wd.coat_color, float)
    shirt = np.asarray(wd.shirt_color, float)
    skin = np.asarray(p.skin, float)
    # v3: trousers lifted toward a grey-blue wool tone -- at
    # coat*0.74 the leg was so dark only the specular streak
    # showed, which is exactly the shiny-tights read
    trouser = coat * 0.82 + np.array([20.0, 21.0, 22.0])
    amp = pose.walk_amp
    # pelvis bob: two dips per cycle, lowest at double support;
    # lateral sway toward the stance leg
    bob = pose.bob - pose.crouch * 0.34
    if amp > 0.001:
        bob += (0.035 - 0.045 * abs(math.cos(pose.walk_phase))) * amp
    sway_x = math.sin(pose.walk_phase) * 0.055 * amp
    lean_m = rotation_matrix(yaw_deg=pose.twist, pitch_deg=pose.lean)
    hip_c = np.array([sway_x, HIP_Y + bob, 0.0])

    def torso_pt(v):
        # CONTRACT (H1): v is in REST coordinates (no bob added by
        # callers).  Bob is applied exactly once, inside hip_c.
        # Passing y+bob here double-applies it (the H1 bug: torso
        # displaced 2*bob while hips/head displaced 1*bob).
        return hip_c + (np.asarray(v, float)
                        - np.array([0, HIP_Y, 0])) @ lean_m.T

    width_k = 0.86 + 0.14 * p.head_width
    # --- torso rings: pelvis -> waist -> ribcage -> chest ->
    # trapezius slope -> neck.  (y, half-width, front, back)
    # sculpt v2: stronger waist pinch, wider chest, shoulder line
    # held then sloping through trapezius to the neck (was a
    # near-rectangle apron silhouette)
    # v3: denser rings with a real front profile -- chest shelf
    # proudest, solar-plexus dip, abdomen volume, waist tuck --
    # so the profile is a body curve, not a flat apron front
    # v14: every ring ~8% broader with chest depth -- v13's
    # 1.12-wide torso on a 6.09 figure was the tall/thin read;
    # waist keeps its pinch relative to the new chest
    rings = [
        (2.78, 0.490, 0.310, 0.350),  # pelvis / glute line
        (HIP_Y, 0.500, 0.320, 0.340),
        (3.30, 0.430, 0.310, 0.270),  # abdomen low
        (3.52, 0.420, 0.325, 0.260),  # abdomen volume
        (3.78, 0.465, 0.315, 0.272),  # waist / lower ribcage dip
        (4.02, 0.525, 0.355, 0.290),  # ribcage swell
        (4.28, 0.575, 0.395, 0.305),  # chest shelf (proudest)
        (4.58, 0.605, 0.380, 0.305),  # upper chest / pec line
        (4.82, 0.595, 0.272, 0.295),  # clavicle shelf recedes
        (SHOULDER_Y, 0.575, 0.240, 0.280),  # toward the neck:
        # v15 shoulder-slope step: 0.575 -> 0.400 in one ring
        # printed a hard shelf corner at the shoulder point
        (5.05, 0.500, 0.215, 0.255),
        (5.14, 0.400, 0.190, 0.235),  # chin sits at y4.85/z0.18,
        (5.26, 0.21, 0.162, 0.185),   # torso top stays behind it
    ]
    if not wd.coat:
        # production cast (no coat/scarf): the coat-branch top
        # rings protrude in front of the chin/mouth plane and
        # print as a shirt block over the lower face; slim the
        # neckline so the jaw stays clear (detective unchanged)
        rings[-3] = (5.05, 0.48, 0.155, 0.24)
        rings[-2] = (5.14, 0.38, 0.115, 0.22)
        rings[-1] = (5.26, 0.21, 0.085, 0.17)
    around = 48
    verts, colors = [], []
    base_col = coat if wd.coat else shirt
    for ri, (y0, w, front, back) in enumerate(rings):
        w *= width_k
        for j in range(around):
            a = 2 * math.pi * j / around
            ca, sa = math.cos(a), math.sin(a)
            s_ = 0.5 + 0.5 * ca
            depth = back + (front - back) * s_ ** 1.5
            # pec masses: two front bulges with a sternum groove
            # between them; abdomen centre swell below (v3 --
            # v2's 0.035 pec on a flat front was invisible)
            pec = 0.0
            if ca > 0.25:
                chest_k = math.exp(-((y0 - 4.42) / 0.30) ** 2)
                pec += 0.046 * chest_k * ca * (
                    math.exp(-((abs(sa) - 0.44) / 0.30) ** 2)
                    - 0.55 * math.exp(-(sa / 0.16) ** 2))
                abd_k = math.exp(-((y0 - 3.52) / 0.26) ** 2)
                pec += 0.028 * abd_k * ca * math.exp(
                    -(sa / 0.55) ** 2)
            if ca < -0.25:
                # lat / shoulder-blade volume on the back
                pec -= 0.030 * math.exp(-((y0 - 4.45) / 0.38) ** 2) \
                    * (-ca) * math.exp(
                        -((abs(sa) - 0.45) / 0.34) ** 2)
            # signed-power cross-section: diagonals pulled in so
            # the torso reads oval, not a square tube
            sx = math.copysign(abs(sa) ** 1.12, sa)
            sz = math.copysign(abs(ca) ** 1.08, ca)
            v = torso_pt([w * sx, y0, depth * sz + pec])
            verts.append(v)
            if not wd.coat and y0 < 3.34:
                colors.append(trouser * 0.96)   # trousers, not tunic
            elif ca > 0.55 and abs(sa) < 0.20 and y0 >= 4.02:
                colors.append(shirt * 0.92)            # shirt V
            elif ca > 0.82 and abs(sa) < 0.07 and y0 >= 3.30:
                colors.append(shirt * 0.78)            # opening line
            elif ca > 0.35 and 0.20 <= abs(sa) < 0.52 and y0 >= 4.02:
                colors.append(base_col * 0.66)         # lapel plane
            elif y0 <= HIP_Y and ca < -0.3:
                colors.append(base_col * 0.88)         # glute shade
            elif abs(sa) > 0.92:
                colors.append(base_col * 0.80)         # side seam
            else:
                # vertical cloth folds, stronger below the chest,
                # plus form shading: under-pec shadow shelf,
                # sternum groove, abdomen centre light (v3)
                fold = 0.90 + 0.10 * math.sin(a * 7 + 0.6) \
                    * (1.0 if y0 <= 4.02 else 0.45)
                if ca > 0.3:
                    fold *= 1.0 - 0.20 * math.exp(
                        -((y0 - 4.14) / 0.11) ** 2) * ca \
                        * math.exp(-((abs(sa) - 0.44) / 0.34) ** 2)
                    fold *= 1.0 - 0.16 * math.exp(
                        -((y0 - 4.45) / 0.34) ** 2) * ca \
                        * math.exp(-(sa / 0.15) ** 2)
                    fold *= 1.0 + 0.07 * math.exp(
                        -((y0 - 3.55) / 0.28) ** 2) * ca
                colors.append(base_col * fold)
    faces = []
    for i in range(len(rings) - 1):
        for j in range(around):
            j2 = (j + 1) % around
            a0, b0 = i * around + j, i * around + j2
            a1, b1 = (i + 1) * around + j, (i + 1) * around + j2
            # outward winding (pre-v3 torso was inside-out: 0%
            # outward verts, chest shaded from the back wall)
            faces += [(a0, b1, a1), (a0, b0, b1)]
    meshes.append(Mesh(np.array(verts), np.array(faces),
                       np.clip(np.array(colors), 0, 255),
                       specular=0.035, shininess=9, name="torso"))
    # trouser seat: one wide flattened mass bridging torso hem to
    # thigh tops (sculpt v2; two side balls read as hip blobs on
    # alt-girl, and the coat front opening needs trousers behind)
    # flatter/smaller than v2: loop 1 showed the seat as a pouch
    # bulging through the coat front opening
    meshes.append(_ellipsoid(
        torso_pt([0, 3.16, -0.09]),
        (0.445 * width_k, 0.170, 0.225), trouser, name="pelvis-seat",
        specular=0.02, shininess=7))
    for side in (-1, 1):
        meshes.append(_ellipsoid(
            torso_pt([side * 0.30, 3.14, -0.06]),
            (0.140, 0.170, 0.175), trouser, name="pelvis-mass",
            specular=0.02, shininess=7))
    if wd.coat:
        # belt at the waist dip (3.68), sized proud of the v3
        # abdomen volume -- at 3.52 it sank into the belly
        belt_pts = [torso_pt([0.455 * width_k * math.sin(a),
                              3.68, 0.335 * math.cos(a)])
                    for a in (2 * math.pi * j / 28 for j in range(29))]
        meshes.append(_tube(belt_pts, 0.044, coat * 0.52, seg=8,
                            name="belt", taper_end=False,
                            specular=0.05, shininess=12))
        meshes.append(_box(torso_pt([0, 3.68, 0.385]),
                           (0.145, 0.10, 0.03), (168, 138, 84),
                           name="belt-buckle"))
        # front surface depth by height (matches the v3 rings +
        # pec/abdomen swell) so every coat detail sits ON the
        # chest instead of floating off / sinking into it
        _fz = [(3.10, 0.325), (3.52, 0.362), (3.78, 0.322),
               (4.02, 0.362), (4.28, 0.432), (4.58, 0.415),
               (4.82, 0.298), (4.98, 0.260)]

        def front_z(y, x=0.0):
            base = float(np.interp(y, [p[0] for p in _fz],
                                   [p[1] for p in _fz]))
            return base - 0.17 * (x / 0.62) ** 2

        # shirt panel: curved patch riding the chest, tapering
        # into the coat V (v2 was a flat slab)
        srows = []
        for i in range(7):
            t = i / 6
            y = 4.94 - 0.66 * t
            hw = 0.095 * (1 - 0.55 * t)
            srows.append([torso_pt([u * hw, y,
                                    front_z(y, u * hw) + 0.010])
                          for u in (-1, -0.5, 0, 0.5, 1)])
        scols = np.asarray(shirt)[None, None, :] * 0.88 * \
            np.array([0.78, 0.94, 1.03, 0.94, 0.78])[None, :, None]
        meshes.append(_grid_mesh(np.array(srows),
                                 np.broadcast_to(scols, (7, 5, 3)),
                                 name="shirt-panel",
                                 specular=0.04, shininess=10))
        # lapels: curved folded patches -- inner edge rolls proud
        # of the chest, outer edge falls back to the coat front,
        # notch at the top; not flat rectangles (v3)
        for side in (-1, 1):
            lrows = []
            for i in range(8):
                t = i / 7
                y = 4.96 - 0.92 * t
                x_in = side * (0.070 + 0.045 * t)
                x_out = side * (0.315 + 0.05 * math.sin(t * 2.4)
                                - 0.085 * t)
                row = []
                for u in (0.0, 0.35, 0.7, 1.0):
                    x = x_in + (x_out - x_in) * u
                    roll = 0.075 * math.sin(u * math.pi) \
                        + 0.030 * (1 - u)
                    row.append(torso_pt(
                        [x, y + 0.05 * u * (1 - t),
                         front_z(y, x) + 0.012 + roll]))
                lrows.append(row)
            lcols = np.asarray(coat)[None, None, :] * \
                np.array([0.62, 0.86, 0.78, 0.66])[None, :, None] * \
                np.linspace(1.05, 0.88, 8)[:, None, None]
            meshes.append(_grid_mesh(np.array(lrows), lcols,
                                     name="lapel",
                                     specular=0.035, shininess=9))
            # front-edge piping from lapel point down to the belt
            pipe = [torso_pt([side * (0.125 + 0.04 * t),
                              4.06 - 0.58 * t,
                              front_z(4.06 - 0.58 * t,
                                      side * 0.15) + 0.020])
                    for t in (0, 0.33, 0.66, 1.0)]
            meshes.append(_tube(pipe, 0.018, coat * 0.55, seg=7,
                                name="coat-front-piping",
                                specular=0.03, shininess=9))
            # vertical fold lines on the coat front below the belt
            for fx in (0.26, 0.39):
                fold_pts = [torso_pt(
                    [side * fx, y, front_z(y, side * fx) + 0.006])
                    for y in (3.48, 3.28, 3.08)]
                meshes.append(_tube(fold_pts, 0.011, coat * 0.58,
                                    seg=6, name="coat-fold-line",
                                    specular=0.02, shininess=8))
        # coat collar: rolled band round the neck, higher at back,
        # meeting the lapels at the front
        collar_pts = []
        for j in range(25):
            a = 2 * math.pi * j / 24
            collar_pts.append(torso_pt([
                0.305 * math.sin(a),
                5.04 + 0.075 * max(-math.cos(a), 0)
                - 0.045 * max(math.cos(a), 0),
                0.270 * math.cos(a) + 0.015]))
        meshes.append(_tube(collar_pts, 0.056, coat * 0.72, seg=10,
                            name="coat-collar", taper_end=False,
                            ellipse=0.78, folds=0.4,
                            specular=0.035, shininess=9))
        meshes.append(_box(torso_pt([0.060, 3.98,
                                     front_z(3.98, 0.060) + 0.008]),
                           (0.095, 0.92, 0.028), coat * 0.82,
                           name="coat-placket",
                           rot=rotation_matrix(pitch_deg=-4),
                           specular=0.035, shininess=9))
        for by in (4.36, 4.08, 3.80):
            meshes.append(_ellipsoid(
                torso_pt([0.155, by, front_z(by, 0.155) + 0.024]),
                (0.040, 0.040, 0.022), np.array([150, 124, 78.0]),
                name="coat-button", seg=10, rings=7,
                specular=0.35, shininess=30))
            meshes.append(_box(
                torso_pt([-0.155, by, front_z(by, -0.155) + 0.016]),
                (0.065, 0.016, 0.012), coat * 0.45,
                name="coat-buttonhole",
                rot=rotation_matrix(yaw_deg=14)))
        # chest welt pocket + pocket square (his left, +x)
        meshes.append(_box(
            torso_pt([0.375, 4.52, front_z(4.52, 0.375) + 0.016]),
            (0.19, 0.034, 0.028), coat * 0.66, name="chest-pocket",
            rot=rotation_matrix(yaw_deg=-30, roll_deg=-7),
            specular=0.035, shininess=9))
        meshes.append(_box(
            torso_pt([0.375, 4.575, front_z(4.56, 0.375) + 0.020]),
            (0.12, 0.048, 0.016), np.array([226, 220, 205.0]),
            name="pocket-square",
            rot=rotation_matrix(yaw_deg=-30, roll_deg=9),
            specular=0.05, shininess=12))
        for side in (-1, 1):
            # v16 visible pocket: dark opening slot + welt
            # lip above the flap, so the put-away has a
            # readable target (geometry/API:
            # coat_pocket_opening(side), rest coordinates;
            # z re-seated on front_z so it rides the coat)
            pk = coat_pocket_opening(side)
            pk_c = pk["center"]
            meshes.append(_box(
                torso_pt([pk_c[0], pk_c[1],
                          front_z(pk_c[1], pk_c[0]) + 0.004]),
                pk["size"], coat * 0.16,
                name="coat-pocket-opening",
                rot=rotation_matrix(yaw_deg=pk["yaw_deg"],
                                    pitch_deg=pk["pitch_deg"]),
                specular=0.02, shininess=7))
            meshes.append(_box(
                torso_pt([pk_c[0], pk_c[1] - 0.034,
                          front_z(pk_c[1] - 0.034, pk_c[0])
                          + 0.010]),
                (pk["size"][0], 0.024, 0.036), coat * 0.92,
                name="coat-pocket-welt",
                rot=rotation_matrix(yaw_deg=pk["yaw_deg"],
                                    pitch_deg=pk["pitch_deg"]),
                specular=0.035, shininess=9))
            meshes.append(_box(
                torso_pt([side * 0.395, 3.42,
                          front_z(3.42, side * 0.395) + 0.012]),
                (0.23, 0.082, 0.032), coat * 0.78,
                name="pocket-flap",
                rot=rotation_matrix(yaw_deg=side * -30,
                                    pitch_deg=6),
                specular=0.035, shininess=9))
            meshes.append(_ellipsoid(
                torso_pt([side * 0.395, 3.415,
                          front_z(3.42, side * 0.395) + 0.036]),
                (0.030, 0.030, 0.018), np.array([150, 124, 78.0]),
                name="pocket-button", seg=10, rings=7,
                specular=0.35, shininess=30))
        # back details: centre seam, half-belt strap with
        # buttons, shoulder-blade fold lines (back was a blank
        # slab in loop 1)
        meshes.append(_tube(
            [torso_pt([0, y, -z]) for y, z in
             ((4.95, 0.275), (4.55, 0.310), (4.10, 0.300),
              (3.70, 0.275))],
            0.013, coat * 0.55, seg=6, name="coat-back-seam",
            specular=0.02, shininess=8))
        meshes.append(_box(torso_pt([0, 3.68, -0.310]),
                           (0.58, 0.090, 0.038), coat * 0.66,
                           name="coat-half-belt",
                           specular=0.035, shininess=9))
        for side in (-1, 1):
            meshes.append(_ellipsoid(
                torso_pt([side * 0.20, 3.68, -0.320]),
                (0.030, 0.030, 0.018), np.array([150, 124, 78.0]),
                name="half-belt-button", seg=10, rings=7,
                specular=0.35, shininess=30))
            meshes.append(_tube(
                [torso_pt([side * 0.30, 4.78, -0.235]),
                 torso_pt([side * 0.34, 4.35, -0.240]),
                 torso_pt([side * 0.30, 3.95, -0.225])],
                0.011, coat * 0.60, seg=6, name="coat-back-fold",
                specular=0.02, shininess=8))
        meshes += _coat_skirt(pose, torso_pt, coat, bob)
    else:
        # shirt details for the no-coat preset: collar band,
        # button placket down the front (torso front profile
        # approximated like front_z above)
        collar_pts = []
        for j in range(25):
            a = 2 * math.pi * j / 24
            collar_pts.append(torso_pt([
                0.235 * math.sin(a),
                4.99 + 0.05 * max(-math.cos(a), 0)
                - 0.23 * max(math.cos(a), 0),
                0.198 * math.cos(a) + 0.015]))
        meshes.append(_tube(collar_pts, 0.033, shirt * 0.82, seg=10,
                            name="shirt-collar", taper_end=False,
                            ellipse=0.78, folds=0.4,
                            specular=0.05, shininess=10))
        for by, bz in ((4.72, 0.368), (4.42, 0.422), (4.12, 0.375),
                       (3.84, 0.330), (3.56, 0.365)):
            meshes.append(_ellipsoid(
                torso_pt([0, by, bz]),
                (0.024, 0.024, 0.014), shirt * 0.55,
                name="shirt-button", seg=10, rings=7,
                specular=0.25, shininess=24))
        # trouser waistband ring over the seat mass
        pts = [torso_pt([0.412 * width_k * math.sin(a), 3.34,
                         0.288 * math.cos(a)])
               for a in (2 * math.pi * j / 28 for j in range(29))]
        meshes.append(_tube(pts, 0.038, trouser * 0.8, seg=8,
                            name="waistband", taper_end=False,
                            specular=0.02, shininess=7))

    # neck: tapered, shadowed under the jaw, trapezius wedges
    # either side so the head join is anatomy, not a patch
    if wd.coat:
        neck_pts = [torso_pt([0, 4.98, 0.01]),
                    torso_pt([0, 5.22, 0.02]),
                    torso_pt([0, 5.40, 0.03])]
        neck_r = [0.175, 0.150, 0.136]
    else:
        # no scarf to hide it: keep the neck behind the chin/
        # mouth plane (the coat neck printed as a skin slab
        # over the lower face on production characters)
        neck_pts = [torso_pt([0, 4.95, -0.02]),
                    torso_pt([0, 5.16, -0.02]),
                    torso_pt([0, 5.30, -0.01])]
        neck_r = [0.160, 0.140, 0.124]
    meshes.append(_tube(
        neck_pts, neck_r, _hand_skin(skin) * 0.88,
        seg=16, name="neck"))
    for side in (-1, 1):
        # wide flat slope neck->shoulder, not a ball (sculpt v2)
        # v15: thicker, gentler roll, seated lower -- the
        # thin -22deg slab tipped up into a shoulder spike
        # v16: longer/thicker, roll eased to -10, seated a
        # touch lower so the slope runs INTO the deltoid
        # instead of ending in a shelf above it
        meshes.append(_ellipsoid(
            torso_pt([side * 0.28, 5.01, -0.06]),
            (0.315, 0.084, 0.210), base_col * 0.97,
            name="trapezius",
            rot=rotation_matrix(roll_deg=side * -10),
            specular=0.035, shininess=9))

    # --- arms: deltoid mass + muscle-profile upper/forearm
    # v3 integration: arm swing peaks at opposite foot contact
    # (cosine, lagged), not at passing (old sine, quarter cycle early)
    swing = -math.cos(pose.walk_phase - 0.35) * 24 * amp
    for side, raise_, out_, elbow_, grip in (
            (-1, pose.arm_l_raise, pose.arm_l_out, pose.elbow_l,
             pose.grip_l),
            (1, pose.arm_r_raise, pose.arm_r_out, pose.elbow_r,
             pose.grip_r)):
        shoulder = torso_pt([side * 0.555 * width_k,
                             SHOULDER_Y, 0.0])
        arm_swing = (-swing if side < 0 else swing) \
            if raise_ < 20 else 0.0
        # v15 envelope parenting: the prop is parented to both
        # hands and every term is continuous -- wrist/elbow ease
        # between the FK limb and the envelope grip, the prop
        # centre eases chest -> low carry -> coat pocket, and
        # grip/normal hands crossfade.  No boolean switch, so
        # no pop when the envelope arrives or is put away.
        env_center, hand_k, prop_a, grip_a = _envelope_state(pose)
        elbow, wrist, fore_dir = _limb_points(
            shoulder, raise_, out_, elbow_, side, 0.82, 0.76,
            swing_deg=arm_swing)
        if hand_k > 0.001:
            env_wrist = torso_pt(env_center
                                 + np.array([side * 0.36,
                                             -0.16, -0.08]))
            wrist = wrist * (1 - hand_k) + env_wrist * hand_k
            ik_elbow = _arm_ik(shoulder, wrist, side)
            elbow = elbow * (1 - hand_k) + ik_elbow * hand_k
            fore_dir = wrist - elbow
            fore_dir = fore_dir / max(
                np.linalg.norm(fore_dir), 1e-9)
        sleeve = coat if wd.coat else shirt * 0.94
        sleeve_spec = 0.035 if wd.coat else 0.06
        upper_dir = elbow - shoulder
        upper_dir = upper_dir / max(np.linalg.norm(upper_dir), 1e-9)
        # v3: deltoid is an oriented capsule ALONG the upper arm,
        # sunk into the torso at the top so shoulder -> sleeve is
        # one mass; v2's ball + flat cap disc read as doll joints
        # v16: deltoid seated higher/fuller so its top
        # rounds into the trapezius slope (was a gap groove
        # between slope shelf and sleeve column)
        meshes.append(_blend_capsule(
            shoulder + upper_dir * 0.20
            + np.array([side * 0.002, -0.010, 0]),
            upper_dir, 0.32, 0.160, sleeve, name="deltoid",
            specular=sleeve_spec, shininess=9))
        # shoulder slope mass merging trapezius into the deltoid
        # (loop 1: at full size it read as a square shoulder pad)
        # v15: thicker, shorter, gentler roll, seated lower --
        # the thin -25deg cap was the pointy shoulder tip
        # v16: rounder dome (taller, wider), roll -9, seated
        # lower/outboard so cap+deltoid+sleeve read as one
        # rolling shoulder, not a pad on a column
        meshes.append(_ellipsoid(
            shoulder + np.array([-side * 0.045, -0.045, -0.01]),
            (0.165, 0.090, 0.175), sleeve * 1.02,
            name="shoulder-cap",
            rot=rotation_matrix(roll_deg=side * -9),
            specular=sleeve_spec, shininess=9))
        # clavicle ridge sternum -> shoulder (H3 anatomy)
        meshes.append(_tube(
            [torso_pt([side * 0.07, 4.98, 0.215]),
             torso_pt([side * 0.28, 5.02, 0.165]),
             shoulder + np.array([-side * 0.05, 0.03, 0.10])],
            [0.028, 0.026, 0.033], base_col * 1.02, seg=8,
            name="clavicle", specular=0.035, shininess=9))
        # v3 loop 3: coat sleeve is ONE continuous tube from
        # inside the torso through the elbow to the wrist --
        # capped tube ends and blend capsules both drew seam
        # ovals in clay (loops 1-2); a single profiled tube has
        # no joint seam at all.  No-coat preset keeps shirt
        # sleeve + skin forearm as overlapping tubes (the hem
        # band covers that boundary, as a real sleeve would).
        if wd.coat:
            # v15 rounded shoulder: the tube used to start at
            # full radius (0.224) exactly at the shoulder
            # point, so its first ring corner was the spike
            # (x 0.827, y 5.12 in the envelope pose).  Now it
            # starts small inside the torso and swells to the
            # deltoid, so the silhouette rolls over
            # v16: swell starts smaller/deeper in the torso
            # and peaks later, so the silhouette rolls over
            # the shoulder instead of stepping out to a ring
            up_pts, up_r = _profile_points(shoulder, elbow, [
                (-0.18, 0.150), (-0.06, 0.182), (0.08, 0.202),
                (0.28, 0.210), (0.58, 0.188), (0.88, 0.152)])
            fo_pts, fo_r = _profile_points(elbow, wrist, [
                (0.0, 0.148), (0.28, 0.160), (0.60, 0.139),
                (0.88, 0.118), (1.0, 0.112)])
            meshes.append(_tube(
                up_pts + fo_pts, up_r + fo_r, sleeve,
                name="upper-arm", seg=18, ellipse=0.92, folds=0.55,
                specular=sleeve_spec, shininess=9,
                ring_shade=[1.0, 1.0, 1.0, 1.0, 1.0, 0.96,
                            0.94, 1.0, 1.0, 0.97, 0.94]))
        else:
            pts, radii = _profile_points(shoulder, elbow, [
                (-0.15, 0.156), (-0.04, 0.182), (0.10, 0.198),
                (0.30, 0.204), (0.62, 0.176), (0.88, 0.150),
                (1.12, 0.120)])
            meshes.append(_tube(
                pts, radii, sleeve, name="upper-arm", seg=18,
                ellipse=0.92, folds=0.55, specular=sleeve_spec,
                shininess=9))
            pts, radii = _profile_points(elbow, wrist, [
                (-0.17, 0.108), (0.0, 0.142), (0.28, 0.160),
                (0.60, 0.120), (0.88, 0.090), (1.0, 0.082)])
            meshes.append(_tube(
                pts, radii, _hand_skin(skin) * 0.97,
                name="forearm", seg=18,
                ellipse=0.90, folds=0.0, specular=0.12,
                shininess=22))
        if not wd.coat:
            # short-sleeve hem band above the elbow
            meshes.append(_tube(
                [elbow - upper_dir * 0.17, elbow - upper_dir * 0.03],
                [0.156, 0.162], sleeve * 0.86, seg=16,
                name="sleeve-hem", ellipse=0.92, folds=0.15,
                specular=0.05, shininess=10))
        if wd.coat:
            # banded cuff: a short wider tube along the forearm
            # plus a cuff button, not a torus bead at the wrist
            meshes.append(_tube(
                [wrist - fore_dir * 0.155, wrist - fore_dir * 0.02],
                [0.124, 0.130], sleeve * 0.80, seg=16,
                name="sleeve-cuff", ellipse=0.92, folds=0.4,
                specular=sleeve_spec, shininess=9))
            meshes.append(_ellipsoid(
                wrist - fore_dir * 0.085
                + np.array([side * 0.115, 0.02, 0.03]),
                (0.026, 0.026, 0.019), np.array([150, 124, 78.0]),
                name="cuff-button", seg=10, rings=7,
                specular=0.35, shininess=30))
        if grip_a < 0.995:
            # normal hand crossfades in as the grip hand
            # crossfades out (same wrist, no joint jump)
            if grip is None:
                grip = 0.72 if raise_ > 40 else 0.28
            meshes += _set_alpha(
                _hand(wrist, fore_dir, side, skin, grip=grip,
                      detail=pose.hand_detail), 1 - grip_a)

    env_center, hand_k, prop_a, grip_a = _envelope_state(pose)
    if prop_a > 0.01 or grip_a > 0.01:
        for m in _envelope_grip_meshes(
                torso_pt(env_center), skin,
                tightness=pose.hold_envelope):
            a = prop_a if m.name.startswith("envelope-") \
                else grip_a
            if a > 0.01:
                meshes += _set_alpha([m], a)

    # --- legs: IK to planted feet
    for side in (-1, 1):
        # hips counter-swing against the shoulders/arm swing
        hip_z = side * 0.080 * math.cos(pose.walk_phase - 0.35) * amp
        hip = np.array([sway_x + side * 0.255, HIP_Y + bob, hip_z])
        z, ankle_y, pitch = foot_trajectory(pose.walk_phase, side,
                                            amp)
        if pose.crouch > 0:
            z += 0.18 * pose.crouch
            ankle_y = ANKLE_Y
        ankle = np.array([side * 0.27, ankle_y, z])
        knee = _leg_ik(hip, ankle)
        # sculpt v3 trousers: LOOSER and straighter than v2 --
        # the shin barely tapers and flares into the cuff, so
        # cloth hangs instead of gripping like tights; matte
        # wool material (near-zero specular), crease with shadow
        # valleys, deep fold grooves, dark break bands where the
        # cloth pools above knee and ankle.  ONE continuous tube
        # hip -> knee -> ankle (loop 3): capped ends (v2) and
        # blend capsules (loops 1-2) both drew seam ovals round
        # the knee in clay; a single profiled tube cannot.
        # Hip/ankle IK targets unchanged.  Name stays "thigh"
        # (bob contract test + stroke-field cloth class).
        th_pts, th_r = _profile_points(hip, knee, [
            (-0.06, 0.310), (0.0, 0.325), (0.28, 0.342),
            (0.55, 0.305), (0.80, 0.258), (0.94, 0.228)])
        sh_pts, sh_r = _profile_points(knee, ankle, [
            (0.0, 0.224), (0.18, 0.238), (0.42, 0.218),
            (0.66, 0.200), (0.85, 0.186), (0.96, 0.192),
            (1.05, 0.200)])
        # v16 cloth deformation with knee bend: the static
        # profile read as stiff tubes in walk -- a bent knee
        # pinches cloth at the joint, the calf flexes fuller,
        # and the break shade behind the knee deepens.
        # Straight stance leg (bend ~0) is unchanged, so
        # ground lock / silhouette contracts hold.
        _v1 = (hip - knee) / max(np.linalg.norm(hip - knee),
                                 1e-9)
        _v2 = (ankle - knee) / max(np.linalg.norm(ankle - knee),
                                   1e-9)
        bend = math.acos(float(np.clip(_v1 @ _v2, -1, 1)))
        bk = float(np.clip((bend - 0.12) / 0.75, 0.0, 1.0))
        th_r[-1] *= 1.0 - 0.05 * bk
        sh_r[0] *= 1.0 - 0.06 * bk
        sh_r[1] *= 1.0 + 0.045 * bk     # calf flex belly
        sh_r[2] *= 1.0 + 0.02 * bk
        meshes.append(_tube(
            th_pts + sh_pts, th_r + sh_r, trouser, name="thigh",
            seg=22, ellipse=0.90, crease=1.0, folds=0.8,
            specular=0.018, shininess=6,
            ring_shade=[1.0, 1.0, 1.0, 0.99, 0.97,
                        0.95 - 0.05 * bk, 0.95 - 0.06 * bk,
                        0.99, 1.0, 0.98, 0.95, 0.92, 0.96]))
        # patella mass under the trouser front: fills the
        # knee so the joint reads as anatomy in profile.
        # Sunk deep (first cut at z+0.085/r0.125 printed
        # knee-pad balls front-on): front extent stays
        # inside the tube, only the profile fills
        meshes.append(_ellipsoid(
            knee + np.array([0, -0.02, 0.045]),
            (0.130, 0.155, 0.095), trouser * 0.96,
            name="trouser-knee", seg=14, rings=9,
            specular=0.018, shininess=6))
        # front pocket seam slanting from waist to hip
        meshes.append(_tube(
            [hip + np.array([side * 0.16, 0.24, 0.24]),
             hip + np.array([side * 0.27, 0.02, 0.20]),
             hip + np.array([side * 0.30, -0.18, 0.13])],
            0.013, trouser * 0.62, seg=6, name="trouser-pocket-seam",
            specular=0.018, shininess=6))
        # turn-up cuff band + outer side seam: tailored details
        # that break the plain tube silhouette
        shin_dir = ankle - knee
        shin_dir = shin_dir / np.linalg.norm(shin_dir)
        meshes.append(_tube(
            [ankle - shin_dir * 0.20, ankle - shin_dir * 0.045],
            [0.198, 0.204], trouser * 0.88, seg=20,
            name="trouser-cuff", ellipse=0.90, crease=1.0,
            folds=0.8, specular=0.018, shininess=6))
        seam_pts = []
        for t in (0.05, 0.35, 0.65, 0.95):
            c = hip + (knee - hip) * t if t < 0.5 else \
                knee + (ankle - knee) * (t - 0.5) * 2
            r = 0.34 - 0.14 * t
            seam_pts.append(c + np.array([side * r, 0, -0.02]))
        meshes.append(_tube(seam_pts, 0.010, trouser * 0.66, seg=6,
                            name="trouser-side-seam",
                            specular=0.018, shininess=6))
        # trouser cuff break over the shoe, not an ankle ball
        meshes.append(_ellipsoid(ankle + np.array([0, 0.055, -0.01]),
                                 (0.126, 0.070, 0.126),
                                 trouser * 0.90, name="ankle",
                                 seg=14, rings=8,
                                 specular=0.018, shininess=6))
        meshes += _shoe(ankle, pitch, np.array([36, 29, 26.0]),
                        ground=ankle_y <= ANKLE_Y + 1e-9)

    if wd.scarf:
        scarf = np.asarray(wd.scarf_color, float)
        # v3 wrap: THREE folded bands with radius modulation
        # along the loop (bunched cloth, not smooth torus rings),
        # each tilted differently so they cross; matte wool
        for band, (cy, tilt, tone, rx, rz, base_r) in enumerate((
                (4.90, 0.070, 1.02, 0.325, 0.288, 0.094),
                (4.99, -0.055, 0.88, 0.312, 0.276, 0.086),
                (5.07, 0.035, 0.76, 0.290, 0.256, 0.072))):
            pts, radii, shades = [], [], []
            for j in range(33):
                a = 2 * math.pi * j / 32
                bunch = 1.0 + 0.16 * math.sin(a * 5 + band * 1.7) \
                    + 0.08 * math.sin(a * 9 + band)
                pts.append(torso_pt([
                    rx * math.sin(a),
                    cy + tilt * math.sin(a)
                    - 0.045 * max(math.cos(a), 0)
                    + 0.018 * math.sin(a * 3 + band * 2.0),
                    rz * math.cos(a) + 0.02]))
                radii.append(base_r * bunch)
                shades.append(0.82 + 0.18 * (0.5 + 0.5
                                             * math.sin(a * 5
                                                        + band * 1.7)))
            meshes.append(_tube(pts, radii, scarf * tone, seg=12,
                                name="scarf-wrap", taper_end=False,
                                ellipse=0.78, folds=0.6,
                                specular=0.025, shininess=8,
                                ring_shade=shades))
        # knot: bigger twisted mass + two fold ridges over it
        meshes.append(_ellipsoid(
            torso_pt([0.245, 4.86, 0.32]),
            (0.150, 0.108, 0.098), scarf * 0.96, name="scarf-knot",
            rot=rotation_matrix(yaw_deg=24, roll_deg=-20),
            specular=0.025, shininess=8))
        for k, dy in enumerate((-0.035, 0.030)):
            meshes.append(_tube(
                [torso_pt([0.13, 4.86 + dy, 0.375]),
                 torso_pt([0.23, 4.88 + dy, 0.395]),
                 torso_pt([0.33, 4.85 + dy, 0.345])],
                0.020, scarf * (0.72 + 0.14 * k), seg=7,
                name="scarf-knot-fold",
                specular=0.025, shininess=8))
        meshes += _scarf_tail(pose, torso_pt, scarf, bob)
    return meshes


def _reshape_hat(head_meshes, pose):
    """Sculpt v3 hat proportion, applied in head space (inverse
    head rotation, reshape, re-rotate) so head3d stays untouched:
    brim widened with a real droop/snap, crown raised and
    slightly tapered, band taller, felt matte.  v2's hat was a
    small flat cap sitting on the hair."""
    hat = [m for m in head_meshes
           if m.name in ("hat-brim", "hat-crown", "hat-band")]
    if not hat:
        return {}
    pivot = np.array([0, -0.85, 0.0])
    rot = rotation_matrix(pose.head_yaw, pose.head_pitch,
                          pose.head_roll)
    local = {id(m): (m.verts - pivot) @ rot + pivot for m in hat}
    brim = next((local[id(m)] for m in hat if m.name == "hat-brim"),
                None)
    base_y = float(np.median(brim[:, 1])) if brim is not None else 0.72
    out = {}
    for m in hat:
        v = local[id(m)].copy()
        if m.name == "hat-brim":
            r = np.sqrt(v[:, 0] ** 2 + (v[:, 2] + 0.01) ** 2)
            v[:, 0] *= 1.14
            v[:, 2] = (v[:, 2] + 0.01) * 1.10 - 0.01
            # droop grows toward the edge; front snaps down more
            v[:, 1] -= 0.16 * np.maximum(r - 0.55, 0) ** 2
            v[:, 1] -= 0.055 * np.maximum(v[:, 2] - 0.15, 0)
            v[:, 1] += 0.030 * np.maximum(-v[:, 2] - 0.30, 0)
        elif m.name == "hat-crown":
            v[:, 1] = base_y + (v[:, 1] - base_y) * 1.26
            v[:, 0] *= 0.97
            v[:, 2] = (v[:, 2] + 0.01) * 0.98 - 0.01
        else:  # hat-band: taller, follows the crown taper
            v[:, 1] = base_y + (v[:, 1] - base_y) * 1.34
            v[:, 0] *= 0.99
        out[id(m)] = (v - pivot) @ rot.T + pivot
    return out


def assemble_character(p: CharacterParams, wd: WardrobeParams,
                       st: FaceState, pose: BodyPose):
    """Head (true 3D, expressions/visemes) seated on the body.
    Head-local bust/scarf dropped; body owns torso/scarf."""
    bob = pose.bob - pose.crouch * 0.34
    if pose.walk_amp > 0.001:
        bob += (0.035 - 0.045 * abs(math.cos(pose.walk_phase))) \
            * pose.walk_amp
    head_meshes = pose_character(p, wd, st, pose.head_yaw,
                                 pose.head_pitch, pose.head_roll)
    hat_verts = _reshape_hat(head_meshes, pose)
    out = []
    pivot = np.array([0, -0.85, 0.0])
    for m in head_meshes:
        if m.name in ("coat-bust", "scarf-wrap", "scarf-tail"):
            continue
        src = hat_verts.get(id(m), m.verts)
        v = (src - pivot) * HEAD_SCALE \
            + np.array([0, NECK_Y + bob, 0.02])
        spec = 0.06 if id(m) in hat_verts else m.specular
        out.append(Mesh(v, m.faces, m.colors, spec,
                        m.shininess, m.double_sided, m.name,
                        alpha=m.alpha))
    out += build_body(p, wd, pose)
    return out


def transform_meshes(meshes, yaw=0.0, offset=(0, 0, 0), scale=1.0):
    """Place a character in a scene: yaw about ground origin,
    translate, uniform scale (multi-character scenes)."""
    m = rotation_matrix(yaw_deg=yaw)
    off = np.asarray(offset, float)
    return [Mesh((mesh.verts * scale) @ m.T + off, mesh.faces,
                 mesh.colors, mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name,
                 alpha=mesh.alpha) for mesh in meshes]
