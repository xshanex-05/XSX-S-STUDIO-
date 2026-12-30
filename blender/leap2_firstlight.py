"""XSX LEAP 2 -- The First Light (second handmade world, major production).

Owner: stop small things, do big things, do not stop. Leap 1 proved one
handmade forest. This proves a production STYLE:

- NEW WORLD: snow-village miniature diorama -- 5 felt cottages with
  chimneys/smoke/icicles/wreaths, frozen pond, market stall, snowman,
  snow pines, bunting, aurora, falling snow. No forest, no city.
- SAME PUPPET SYSTEM: Seed Keeper girl + fox return in winter dress,
  proving the cast is reusable across worlds.
- REPLACEMENT FACES: sculpted mouth/brow/eye variants swapped per beat
  (neutral -> surprised -> determined -> wonder -> joy), Laika style,
  via handmade_system.ReplacementFaces.
- CLOTH: spring-driven felt cloth chains (scarf tail, two coat tails,
  fox scarf) + fluttering bunting, via handmade_system.ClothChain.
- CASCADE: village windows + string bulbs light one by one when she
  hangs the seed-lantern, via handmade_system.Cascade.
- Stop-motion on twos, handmade jitter, synthesized winter score.
- Hero poster render at 720x1280 high samples.

Story (8s, silent): a dark snow village. The Seed Keeper walks in
carrying the glowing seed in a lantern, sees the unlit village lantern
post, lifts and hangs it -- and the whole village lights up window by
window under the aurora. Fox + snowman react. Joy.

Run: blender -b --python leap2_firstlight.py -- <quick|anim|hero|faces>
No deploy / publish / commit / Part 1. Demo proof only.
"""
import bpy, math, os, sys, random
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leap_seedkeeper as L
import handmade_system as H

# Import safety: no scene delete / material creation / file writes on
# import. reset_scene() + init_materials() run from build_all().
MODE = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "quick"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "leap2")
FPS, DUR = L.FPS, L.DUR
NFRAMES = L.NFRAMES
scene = L.scene
empty, ellipsoid, ico, box, cyl, tube = (L.empty, L.ellipsoid, L.ico,
                                         L.box, L.cyl, L.tube)
curve_tube, torus, mat, stitches = (L.curve_tube, L.torus, L.mat,
                                    L.stitches)
clamp01, smooth, seg, lerp, lerp3, key = (L.clamp01, L.smooth, L.seg,
                                          L.lerp, L.lerp3, L.key)

# ------------------------------------------------------------ winter mats
# None until init_materials() (called from build_all after L.reset_scene).
SNOW = SNOW_B = ICE = ICE_L = CREAM_F = WALLS = ROOFS = None
TIMBER = TIMBER_D = WIN_DARK = SMOKE = CARROT = None
AURORA1 = AURORA2 = FLAG_M = None
cascade = H.Cascade(ramp=0.38)   # pure-python schedule, no datablocks
_win_i = [0]


def init_materials():
    """Create winter materials once; reset cascade slots per build."""
    global SNOW, SNOW_B, ICE, ICE_L, CREAM_F, WALLS, ROOFS
    global TIMBER, TIMBER_D, WIN_DARK, SMOKE, CARROT
    global AURORA1, AURORA2, FLAG_M, cascade
    cascade = H.Cascade(ramp=0.38)
    _win_i[0] = 0
    if SNOW is not None:
        return
    SNOW    = mat("snow",        (0.94, 0.96, 1.00), 0.92, "felt")
    SNOW_B  = mat("snow_blue",   (0.72, 0.82, 0.98), 0.95, "felt")
    ICE     = mat("ice",         (0.55, 0.78, 0.92), 0.22, "smooth",
                  emit=(0.30, 0.55, 0.80), emit_s=0.10)
    ICE_L   = mat("ice_line",    (0.92, 0.97, 1.00), 0.5, "smooth")
    CREAM_F = mat("fur_cream",   (0.97, 0.92, 0.82), 0.98, "felt")
    WALLS   = [mat(f"wall{i}", c, 0.95, "felt") for i, c in enumerate(
        [(0.92, 0.80, 0.62), (0.88, 0.62, 0.55), (0.62, 0.74, 0.66),
         (0.78, 0.70, 0.88), (0.90, 0.74, 0.52)])]
    ROOFS   = [mat(f"roof{i}", c, 0.95, "felt") for i, c in enumerate(
        [(0.62, 0.20, 0.14), (0.10, 0.36, 0.38), (0.45, 0.24, 0.42),
         (0.70, 0.42, 0.14), (0.30, 0.22, 0.45)])]
    TIMBER  = mat("timber",      (0.36, 0.23, 0.14), 0.9, "wood")
    TIMBER_D= mat("timber_d",    (0.24, 0.15, 0.09), 0.9, "wood")
    WIN_DARK= mat("win_dark",    (0.05, 0.09, 0.16), 0.35, "smooth",
                  emit=(0.10, 0.20, 0.40), emit_s=0.04)
    SMOKE   = mat("smoke",       (0.90, 0.92, 0.97), 1.0, "felt", alpha=0.55)
    CARROT  = mat("carrot",      (0.92, 0.45, 0.10), 0.7, "clay")
    AURORA1 = mat("aurora_g",    (0.20, 0.95, 0.55), 1.0, "smooth",
                  emit=(0.15, 0.95, 0.50), emit_s=0.32, alpha=0.20)
    AURORA2 = mat("aurora_p",    (0.55, 0.35, 0.95), 1.0, "smooth",
                  emit=(0.50, 0.30, 0.95), emit_s=0.24, alpha=0.16)
    FLAG_M  = [L.SCARF, L.SATCH, L.COAT,
               mat("flag_rose", (0.90, 0.45, 0.55), 0.95, "felt"), CREAM_F]

def lit_window_mat(hi=2.8):
    """Each window gets its own emissive material + cascade slot.
    Times are assigned in build order, spread across the cascade."""
    _win_i[0] += 1
    m = mat(f"win_lit{_win_i[0]}", (0.30, 0.20, 0.10), 0.5, "smooth",
            emit=(1.0, 0.62, 0.24), emit_s=0.02)
    cascade.register_socket(m, 4.85 + _win_i[0] * 0.085, lo=0.02, hi=hi)
    return m

def bulb_mat(hi=3.2):
    _win_i[0] += 1
    m = mat(f"bulb{_win_i[0]}", (0.35, 0.24, 0.12), 0.5, "smooth",
            emit=(1.0, 0.66, 0.26), emit_s=0.02)
    cascade.register_socket(m, 4.80 + _win_i[0] * 0.045, lo=0.02, hi=hi)
    return m

# ------------------------------------------------------------ winter dress
def winter_dress(G, F):
    """Transform the Seed Keeper cast for winter + cloth chains."""
    head, hips = G["head"], G["hips"]
    # hide the rigid scarf tail/fringe -- replaced by cloth chain
    for o in bpy.data.objects:
        if o.name.startswith("ScarfTail") or o.name.startswith("ScarfFringe"):
            o.hide_render = True; o.hide_viewport = True
    # earmuffs + band
    for s, side in ((-1, "L"), (1, "R")):
        ellipsoid(f"Earmuff{side}", (s * 0.215, 0.01, 1.18),
                  (0.045, 0.085, 0.095), L.SCARF, head)
        ellipsoid(f"EarmuffFur{side}", (s * 0.20, 0.01, 1.18),
                  (0.035, 0.070, 0.080), CREAM_F, head)
    curve_tube("EarmuffBand", [(-0.21, 0.01, 1.24), (-0.12, 0.02, 1.44),
                               (0.0, 0.02, 1.48), (0.12, 0.02, 1.44),
                               (0.21, 0.01, 1.24)], 0.020, L.SCARF_D, head)
    # fur collar + coat hem fur + snow dusting on hair
    torus("FurCollar", (0, 0, 1.00), 0.150, 0.052, CREAM_F, hips,
          scale=(1, 0.9, 0.72))
    torus("CoatHemFur", (0, 0, 0.345), 0.305, 0.042, CREAM_F, hips,
          scale=(1, 0.92, 0.65))
    for i, (x, y, z, r) in enumerate([(0.05, 0.10, 1.50, 0.09),
                                      (-0.13, -0.05, 1.42, 0.07),
                                      (0.16, 0.02, 1.40, 0.06),
                                      (0.0, 0.16, 1.53, 0.08)]):
        ico(f"HairSnow{i}", (x, y, z), (r, r * 0.8, r * 0.45), SNOW,
            head, subdiv=2, jitter=0.25)
    # mittens over palms
    for s, side in ((-1, "L"), (1, "R")):
        ellipsoid(f"Mitten{side}", (s * 0.29, -0.05, 0.44),
                  (0.058, 0.042, 0.075), L.SATCH, G[f"wr{side}"])
        torus(f"MittenCuff{side}", (s * 0.29, -0.04, 0.505), 0.048, 0.018,
              CREAM_F, G[f"wr{side}"], scale=(1, 1, 0.8))
    # fox: snow on back + ear snow
    ico("FoxSnowBack", (0, 0.06, 0.52), (0.13, 0.20, 0.055), SNOW,
        F["body"], subdiv=2, jitter=0.25)
    # ---- cloth chains (the technique)
    cloth = {}
    cloth["scarf"] = H.ClothChain(
        "ScarfCloth", G["scarf"], (0.135, -0.145, 0.95), count=6,
        seg_len=0.062, width=0.115, material=L.SCARF, thick=0.034,
        droop=(0.012, -0.010), phase=0.0)
    cloth["coatL"] = H.ClothChain(
        "CoatTailL", hips, (-0.115, 0.205, 0.66), count=5,
        seg_len=0.072, width=0.175, material=L.COAT_D, thick=0.036,
        droop=(-0.014, 0.030), phase=1.7)
    cloth["coatR"] = H.ClothChain(
        "CoatTailR", hips, (0.115, 0.205, 0.66), count=5,
        seg_len=0.072, width=0.175, material=L.COAT_D, thick=0.036,
        droop=(0.014, 0.030), phase=3.4)
    cloth["fox"] = H.ClothChain(
        "FoxScarf", F["body"], (0.10, -0.24, 0.46), count=4,
        seg_len=0.055, width=0.075, material=L.SCARF, thick=0.028,
        droop=(0.02, -0.01), phase=5.1)
    return cloth

# ------------------------------------------------------- replacement faces
def build_faces(G):
    head = G["head"]
    by_name = {o.name: o for o in bpy.data.objects}
    originals = {
        "mouth": [by_name[n] for n in ("MouthLine", "LowerLip")
                  if n in by_name],
        "brows": [by_name[n] for n in ("BrowL", "BrowR") if n in by_name],
        "eyes": [o for o in bpy.data.objects
                 if o.name.startswith(("EyeWhite", "Iris", "Pupil",
                                       "Glint", "Lash"))],
        "lids": [by_name[n] for n in ("LidL", "LidR") if n in by_name],
    }
    faces = H.ReplacementFaces(originals)

    def brows(name, pts_l, r=0.010):
        objs = []
        for s, side in ((-1, "L"), (1, "R")):
            pts = [(s * abs(x), y, z) for (x, y, z) in pts_l]
            objs.append(tube(f"{name}Brow{side}", pts,
                             [r * 0.8, r, r * 0.65], L.HAIR, head, sides=8))
        return objs

    # SURPRISED: O mouth, brows shot up
    objs = [ellipsoid("SurpMouth", (0, -0.188, 1.052), (0.030, 0.014, 0.042),
                      L.MOUTH, head),
            ellipsoid("SurpTongue", (0, -0.192, 1.032), (0.018, 0.010, 0.018),
                      L.BLUSH, head)]
    objs += brows("Surp", [(0.040, -0.182, 1.345), (0.082, -0.192, 1.360),
                           (0.122, -0.176, 1.348)], 0.010)
    faces.add_variant("surprised", objs, hides=["mouth", "brows"])

    # DETERMINED: flat pressed mouth, brows angled down-in (effort)
    objs = [tube("DetMouth", [(-0.042, -0.178, 1.058), (0.0, -0.188, 1.052),
                              (0.042, -0.178, 1.058)],
                 [0.007, 0.009, 0.007], L.MOUTH, head, sides=8)]
    objs += brows("Det", [(0.036, -0.188, 1.288), (0.080, -0.192, 1.308),
                          (0.124, -0.174, 1.322)], 0.011)
    faces.add_variant("determined", objs, hides=["mouth", "brows"])

    # WONDER: small open smile, soft raised brows
    objs = [ellipsoid("WonMouth", (0, -0.184, 1.050), (0.038, 0.015, 0.034),
                      L.MOUTH, head),
            ellipsoid("WonTongue", (0, -0.190, 1.034), (0.024, 0.010, 0.016),
                      L.BLUSH, head),
            tube("WonSmile", [(-0.052, -0.172, 1.068), (-0.030, -0.188, 1.058),
                              (0.030, -0.188, 1.058), (0.052, -0.172, 1.068)],
                 [0.006, 0.007, 0.007, 0.006], L.MOUTH, head, sides=8)]
    objs += brows("Won", [(0.040, -0.184, 1.330), (0.082, -0.194, 1.342),
                          (0.122, -0.178, 1.330)], 0.010)
    faces.add_variant("wonder", objs, hides=["mouth", "brows"])

    # JOY: closed happy eye arcs + big open smile + raised brows.
    # The whole eye assembly is replaced -- true replacement animation.
    objs = [ellipsoid("JoyMouth", (0, -0.182, 1.048), (0.052, 0.016, 0.040),
                      L.MOUTH, head),
            ellipsoid("JoyTongue", (0, -0.190, 1.030), (0.032, 0.011, 0.020),
                      L.BLUSH, head),
            tube("JoySmile", [(-0.064, -0.168, 1.072), (-0.036, -0.190, 1.056),
                              (0.036, -0.190, 1.056), (0.064, -0.168, 1.072)],
                 [0.007, 0.008, 0.008, 0.007], L.MOUTH, head, sides=8)]
    for s, side in ((-1, "L"), (1, "R")):
        objs.append(tube(f"JoyEye{side}",
                         [(s * 0.040, -0.186, 1.212), (s * 0.080, -0.198, 1.240),
                          (s * 0.120, -0.186, 1.212)],
                         [0.008, 0.010, 0.008], L.PUPIL, head, sides=8))
    objs += brows("Joy", [(0.040, -0.184, 1.336), (0.082, -0.194, 1.350),
                          (0.122, -0.178, 1.336)], 0.010)
    faces.add_variant("joy", objs, hides=["mouth", "brows", "eyes", "lids"])

    faces.set_schedule([
        (2.85, 3.65, "surprised"),     # sees the dark village lantern
        (3.65, 4.95, "determined"),    # lifts + hangs the lantern
        (4.95, 6.75, "wonder"),        # village lights cascade
        (6.75, 8.01, "joy"),           # first light -- joy, to camera
    ])
    return faces

# ------------------------------------------------------------ snow village
def snow_pine(x, y, h, idx, parent=None):
    g = empty(f"SnowPine{idx}", (x, y, 0), parent)
    cyl(f"SPTrunk{idx}", (x, y, h * 0.16), 0.055 * h / 2.4, h * 0.34,
        L.BARK, g, r2=0.035 * h / 2.4, verts=12, jitter=0.008)
    # Branch tiers like leap_seedkeeper.pine: inner cone + drooping
    # branch ring + needle clusters, snow resting on top of each tier.
    # 4 tiers / 5 branches: village has 13 snow pines, object count
    # matters (each branch/needle/snow piece is its own object).
    for i in range(4):
        f = i / 3
        z = h * (0.32 + 0.56 * f)
        r = (0.72 - 0.44 * f) * h / 2.4
        cyl(f"SPTier{idx}_{i}", (x, y, z), r * 0.70, r * 0.60,
            L.PINE[(idx + i) % len(L.PINE)], g, r2=r * 0.15, verts=16,
            jitter=0.010)
        branches = 5 if i < 3 else 4
        for k in range(branches):
            aa = (k / branches) * math.pi * 2 + i * 0.5 \
                + random.uniform(-0.12, 0.12)
            dx, dy = math.cos(aa), math.sin(aa) * 0.82
            tip = (x + dx * r, y + dy * r,
                   z - r * random.uniform(0.16, 0.30) + r * 0.08)
            tube(f"SPBranch{idx}_{i}_{k}",
                 [(x + dx * r * 0.12, y + dy * r * 0.12, z + r * 0.14),
                  (x + dx * r * 0.55, y + dy * r * 0.55, z + r * 0.04),
                  tip],
                 [r * 0.12, r * 0.09, r * 0.032],
                 L.PINE[(idx + i + k) % len(L.PINE)], g, sides=7)
            ico(f"SPNeedles{idx}_{i}_{k}", (tip[0], tip[1], tip[2] + r * 0.04),
                (r * 0.28, r * 0.22, r * 0.14),
                L.PINE[(idx + i + k + 1) % len(L.PINE)], g,
                subdiv=2, jitter=0.24)
            if k % 2 == 0:   # snow on alternate branch tips only
                ico(f"SPSnowTip{idx}_{i}_{k}",
                    (tip[0] * 0.35 + x * 0.65, tip[1] * 0.35 + y * 0.65,
                     tip[2] + r * 0.16),
                    (r * 0.30, r * 0.22, r * 0.09), SNOW, g,
                    subdiv=2, jitter=0.22)
        ico(f"SPSnow{idx}_{i}", (x + r * 0.10, y - r * 0.08, z + r * 0.30),
            (r * 0.55, r * 0.44, r * 0.15), SNOW, g, subdiv=2, jitter=0.22)
    ellipsoid(f"SPTop{idx}", (x, y, h * 0.94), (0.05, 0.05, 0.09), SNOW, g)
    return g

def cottage(x, y, s, idx, yaw=0.0):
    """Felt cottage: timber frame, snow roof, chimney+smoke, icicles,
    wreath, door lantern, windows that join the lighting cascade."""
    g = empty(f"Cottage{idx}", (x, y, 0))
    g.rotation_euler = (0, 0, yaw)
    bpy.context.view_layer.update()
    # local frame helper: build in world coords around (x,y), yaw applied
    # to the group only for smoke/flag parenting simplicity -- geometry
    # itself is placed unrotated (cottages face camera, slight offsets).
    wall, roof = WALLS[idx % len(WALLS)], ROOFS[idx % len(ROOFS)]
    W, D, Hh = 1.05 * s, 0.85 * s, 0.92 * s
    box(f"CotBase{idx}", (x, y, Hh / 2), (W, D, Hh), wall, g, bevel=0.03 * s)
    # timber frame strips (front)
    for k, fx in enumerate((-0.48, -0.16, 0.16, 0.48)):
        box(f"CotBeamV{idx}_{k}", (x + fx * W, y - D / 2 - 0.012, Hh / 2),
            (0.055 * s, 0.03, Hh * 0.96), TIMBER, g, bevel=0.008)
    for k, fz in enumerate((0.06, 0.52, 0.94)):
        box(f"CotBeamH{idx}_{k}", (x, y - D / 2 - 0.012, fz * Hh),
            (W * 1.0, 0.03, 0.055 * s), TIMBER, g, bevel=0.008)
    # roof: two sloped slabs + snow caps + ridge
    for sgn in (-1, 1):
        box(f"CotRoof{idx}_{sgn}", (x, y + sgn * D * 0.24, Hh + 0.30 * s),
            (W * 1.22, D * 0.72, 0.07 * s), roof, g,
            rot=(sgn * math.radians(38), 0, 0), bevel=0.02 * s)
        box(f"CotRoofSnow{idx}_{sgn}", (x, y + sgn * D * 0.235,
                                        Hh + 0.345 * s),
            (W * 1.24, D * 0.70, 0.055 * s), SNOW, g,
            rot=(sgn * math.radians(38), 0, 0), bevel=0.025 * s)
    cyl(f"CotRidge{idx}", (x, y, Hh + 0.545 * s), 0.055 * s, W * 1.18,
        SNOW, g, rot=(0, math.radians(90), 0), verts=12)
    # gable triangle (front) -- flattened cone reads as felt gable
    cyl(f"CotGable{idx}", (x, y - D * 0.30, Hh + 0.22 * s), W * 0.46,
        D * 0.30, wall, g, rot=(math.radians(90), 0, 0), r2=W * 0.05,
        verts=3)
    # chimney + smoke
    cx = x + W * 0.30
    box(f"CotChim{idx}", (cx, y + 0.08 * s, Hh + 0.62 * s),
        (0.17 * s, 0.17 * s, 0.42 * s), TIMBER_D, g, bevel=0.015)
    box(f"CotChimSnow{idx}", (cx, y + 0.08 * s, Hh + 0.845 * s),
        (0.21 * s, 0.21 * s, 0.06 * s), SNOW, g, bevel=0.02)
    smoke = H.SmokePuffs(f"CotSmoke{idx}", (cx, y + 0.08 * s, Hh + 0.92 * s),
                         SMOKE, n=4, rise=0.75 * s, period=2.8 + idx * 0.3)
    # icicles under front eave
    for k in range(7):
        ix = x + (k - 3) * W * 0.155
        cyl(f"CotIcicle{idx}_{k}", (ix, y - D * 0.58, Hh + 0.02 * s),
            0.020 * s, (0.13 + 0.07 * ((k * 37) % 3) / 2) * s, ICE, g,
            rot=(math.pi, 0, 0), r2=0.002, verts=8)
    # door + wreath + step
    dx = x - W * 0.24
    box(f"CotDoor{idx}", (dx, y - D / 2 - 0.02, 0.34 * s),
        (0.30 * s, 0.05, 0.68 * s), TIMBER_D, g, bevel=0.02)
    ellipsoid(f"CotDoorArch{idx}", (dx, y - D / 2 - 0.02, 0.68 * s),
              (0.15 * s, 0.028, 0.10 * s), TIMBER_D, g)
    torus(f"CotWreath{idx}", (dx, y - D / 2 - 0.055, 0.50 * s), 0.085 * s,
          0.028 * s, L.PINE[1], g, rot=(math.radians(90), 0, 0))
    for k in range(6):
        a = k / 6 * math.pi * 2
        ellipsoid(f"CotBerry{idx}_{k}",
                  (dx + math.cos(a) * 0.085 * s, y - D / 2 - 0.085,
                   0.50 * s + math.sin(a) * 0.085 * s),
                  (0.016 * s,) * 3, L.MUSH_R, g, seg=10, rings=8)
    box(f"CotStep{idx}", (dx, y - D / 2 - 0.16 * s, 0.045 * s),
        (0.42 * s, 0.30 * s, 0.09 * s), SNOW_B, g, bevel=0.03)
    # windows: two square + one round gable window, all cascade-lit
    for k, (wx, wz) in enumerate([(W * 0.26, 0.52), (-W * 0.02, 0.52)]):
        if k == 1 and idx % 2:
            continue
        box(f"CotWinFrame{idx}_{k}", (x + wx, y - D / 2 - 0.015, wz * s),
            (0.30 * s, 0.04, 0.36 * s), TIMBER, g, bevel=0.012)
        box(f"CotWin{idx}_{k}", (x + wx, y - D / 2 - 0.038, wz * s),
            (0.24 * s, 0.02, 0.30 * s), lit_window_mat(), g, bevel=0.006)
        box(f"CotWinBarV{idx}_{k}", (x + wx, y - D / 2 - 0.052, wz * s),
            (0.028 * s, 0.015, 0.30 * s), TIMBER_D, g, bevel=0.004)
        box(f"CotWinBarH{idx}_{k}", (x + wx, y - D / 2 - 0.052, wz * s),
            (0.24 * s, 0.015, 0.028 * s), TIMBER_D, g, bevel=0.004)
        box(f"CotWinSnow{idx}_{k}", (x + wx, y - D / 2 - 0.05, wz * s + 0.20 * s),
            (0.34 * s, 0.09, 0.05 * s), SNOW, g, bevel=0.02)
    torus(f"CotRoundFrame{idx}", (x, y - D * 0.47, Hh + 0.24 * s),
          0.115 * s, 0.028 * s, TIMBER, g, rot=(math.radians(90), 0, 0))
    cyl(f"CotRoundWin{idx}", (x, y - D * 0.475, Hh + 0.24 * s), 0.105 * s,
        0.025, lit_window_mat(hi=2.2), g, rot=(math.radians(90), 0, 0),
        verts=24)
    # door lantern (cascade bulb)
    lx = dx + 0.26 * s
    tube(f"CotLantArm{idx}", [(lx, y - D / 2, 0.78 * s),
                              (lx, y - D / 2 - 0.16 * s, 0.78 * s)],
         0.014 * s, TIMBER_D, g, sides=6)
    ellipsoid(f"CotLant{idx}", (lx, y - D / 2 - 0.16 * s, 0.66 * s),
              (0.055 * s, 0.055 * s, 0.070 * s), bulb_mat(), g)
    cyl(f"CotLantCap{idx}", (lx, y - D / 2 - 0.16 * s, 0.745 * s),
        0.045 * s, 0.03 * s, TIMBER_D, g, r2=0.02 * s, verts=10)
    # snow drift against walls
    ico(f"CotDrift{idx}", (x + W * 0.3, y - D / 2 - 0.10, 0.02),
        (W * 0.42, 0.22 * s, 0.13 * s), SNOW, g, subdiv=2, jitter=0.2)
    return smoke

def aurora_ribbon(name, y, zbase, amp, material, phase):
    """Wavy translucent ribbon mesh across the sky."""
    verts, faces = [], []
    N = 28
    for i in range(N + 1):
        x = -7.5 + 15.0 * i / N
        z = zbase + amp * math.sin(i / N * math.pi * 2.2 + phase) \
            + 0.35 * math.sin(i / N * math.pi * 5.0 + phase * 2)
        verts.append((x, y, z))
        verts.append((x, y + 0.25, z - 0.72 - 0.2 * math.sin(i / N * 9 + phase)))
    for i in range(N):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.update()
    o = bpy.data.objects.new(name, me); scene.collection.objects.link(o)
    o.data.materials.append(material)
    return o

def build_village():
    S = {"smokes": [], "buntings": []}
    world = bpy.data.worlds.new("WinterNight"); scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.012, 0.030, 0.075, 1)
    bg.inputs["Strength"].default_value = 0.65
    # diorama base + snow mound
    cyl("BaseSlice", (0, 0.45, -0.34), 3.65, 0.44, L.WOOD, verts=48)
    torus("BaseRim", (0, 0.45, -0.13), 3.62, 0.080, L.BARK_D,
          scale=(1, 0.84, 0.7))
    ico("SnowMound", (0, 0.45, -0.58), (3.55, 2.90, 0.62), SNOW,
        subdiv=4, jitter=0.04)
    for i, (x, y, r) in enumerate([(-2.4, -0.7, 0.85), (2.55, -0.55, 0.95),
                                   (-1.5, 1.9, 1.0), (1.7, 2.0, 1.1),
                                   (0.2, -1.9, 0.9)]):
        ico(f"Drift{i}", (x, y, -0.10), (r, r * 0.75, r * 0.30), SNOW,
            subdiv=3, jitter=0.12)
    # frozen pond (front right) + cracks + lantern reflection streak
    pond = cyl("Pond", (1.55, -1.55, 0.012), 0.95, 0.025, ICE, verts=40)
    pond.scale = (1.25, 0.78, 1.0)
    bpy.context.view_layer.update()
    for i in range(7):
        a = i * 0.9 + 0.4
        tube(f"IceCrack{i}",
             [(1.55 + math.cos(a) * 0.12, -1.55 + math.sin(a) * 0.08, 0.028),
              (1.55 + math.cos(a + 0.35) * 0.55, -1.55 + math.sin(a) * 0.34, 0.028),
              (1.55 + math.cos(a - 0.2) * 0.95, -1.55 + math.sin(a) * 0.55, 0.028)],
             0.006, ICE_L, sides=5)
    refl_mat = mat("pond_refl", (1.0, 0.72, 0.38), 0.6, "smooth",
                   emit=(1.0, 0.60, 0.22), emit_s=0.02, alpha=0.55)
    cascade.register_socket(refl_mat, 5.15, lo=0.02, hi=1.15)
    for i in range(4):
        box(f"PondRefl{i}", (0.95 + i * 0.16, -1.30 - i * 0.17, 0.030),
            (0.20 - i * 0.03, 0.045, 0.006), refl_mat, bevel=0.01)
    # backdrop gradient + aurora + moon + stars
    bpy.ops.mesh.primitive_plane_add(size=34, location=(0, 8.2, 3.6),
                                     rotation=(1.5708, 0, 0))
    bp = bpy.context.object; bp.name = "Backdrop"
    bm = bpy.data.materials.new("BackdropMat2"); bm.use_nodes = True
    nt = bm.node_tree; bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 1.0
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.16
    ramp.color_ramp.elements[0].color = (0.10, 0.20, 0.34, 1)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.008, 0.020, 0.075, 1)
    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.9
    bp.data.materials.append(bm)
    S["aurora"] = [aurora_ribbon("AuroraG", 7.6, 5.6, 0.55, AURORA1, 0.6),
                   aurora_ribbon("AuroraP", 7.9, 6.5, 0.45, AURORA2, 2.4)]
    cascade.register_socket(AURORA1, 5.6, lo=0.32, hi=0.85)
    cascade.register_socket(AURORA2, 5.9, lo=0.24, hi=0.62)
    cyl("Moon", (-3.3, 7.8, 5.1), 0.55, 0.05, L.MOON,
        rot=(math.radians(90), 0, 0), verts=40)
    star_m = mat("star", (1, 0.98, 0.92), 1, "smooth",
                 emit=(1, 0.97, 0.88), emit_s=1.6)
    rng = random.Random(99)
    for i in range(70):
        ellipsoid(f"Star{i}", (rng.uniform(-7, 7), 7.9, rng.uniform(2.6, 7.2)),
                  (0.022, 0.01, 0.022), star_m, seg=8, rings=6)
    # silhouette snow hills + far pines
    sil = mat("hill_sil", (0.16, 0.26, 0.42), 1, "smooth")
    for i, (x, z, r) in enumerate([(-4.6, 0.4, 2.6), (4.8, 0.5, 2.9),
                                   (0.4, 0.2, 3.4)]):
        ico(f"Hill{i}", (x, 5.6, z), (r, 1.1, r * 0.55), sil,
            subdiv=3, jitter=0.06)
    for i, (x, h) in enumerate([(-3.9, 3.4), (-3.0, 4.2), (3.2, 4.0),
                                (4.1, 3.2), (2.2, 2.8), (-1.9, 2.6)]):
        snow_pine(x, 4.3, h, 40 + i)
    # ---- cottages arc
    S["smokes"].append(cottage(-2.55, 1.95, 1.18, 0))
    S["smokes"].append(cottage(-1.28, 2.55, 1.38, 1))
    S["smokes"].append(cottage(0.18, 2.85, 1.52, 2))
    S["smokes"].append(cottage(1.72, 2.55, 1.34, 3))
    S["smokes"].append(cottage(2.85, 1.85, 1.12, 4))
    # market stall (left foreground)
    stall = empty("Stall", (-2.35, -0.55, 0))
    for k, (px, py) in enumerate([(-2.85, -0.95), (-1.85, -0.95),
                                  (-2.85, -0.20), (-1.85, -0.20)]):
        cyl(f"StallPost{k}", (px, py, 0.55), 0.035, 1.10, TIMBER, stall,
            verts=10)
    for k in range(6):                 # striped awning + snow
        box(f"StallAwn{k}", (-2.78 + k * 0.175, -0.58, 1.22),
            (0.175, 0.95, 0.035), L.SATCH if k % 2 else CREAM_F, stall,
            rot=(math.radians(-16), 0, 0), bevel=0.01)
    box("StallAwnSnow", (-2.35, -0.52, 1.30), (1.10, 0.85, 0.045), SNOW,
        stall, rot=(math.radians(-16), 0, 0), bevel=0.02)
    box("StallCounter", (-2.35, -0.72, 0.42), (1.05, 0.55, 0.08), TIMBER,
        stall, bevel=0.02)
    for k in range(5):                 # glowing jars on counter
        ellipsoid(f"StallJar{k}", (-2.72 + k * 0.19, -0.78, 0.56),
                  (0.055, 0.055, 0.075), bulb_mat(hi=1.8), stall)
        cyl(f"StallJarLid{k}", (-2.72 + k * 0.19, -0.78, 0.65), 0.04, 0.025,
            TIMBER_D, stall, verts=10)
    for k, (px, py) in enumerate([(-2.95, -1.25), (-1.78, -1.22)]):
        box(f"StallCrate{k}", (px, py, 0.16), (0.34, 0.34, 0.32), TIMBER,
            stall, rot=(0, 0, k * 0.4), bevel=0.02)
        ico(f"StallCrateSnow{k}", (px, py, 0.35), (0.17, 0.17, 0.06), SNOW,
            stall, subdiv=2, jitter=0.2)
    # snow pines framing + village trees with cascade bulbs
    snow_pine(-3.25, 0.55, 3.1, 10)
    snow_pine(3.35, 0.45, 3.3, 11)
    snow_pine(-3.05, -1.15, 2.2, 12)
    snow_pine(3.15, -1.30, 2.4, 13)
    snow_pine(-1.95, 3.15, 2.7, 14)
    snow_pine(2.55, 3.20, 2.9, 15)
    for ti, (tx, ty, th) in enumerate([(-3.25, 0.55, 3.1), (3.35, 0.45, 3.3)]):
        for k in range(9):
            a = k * 2.4 + ti; rr = 0.42 - k * 0.028
            ellipsoid(f"TreeBulb{ti}_{k}",
                      (tx + math.cos(a) * rr, ty + math.sin(a) * rr * 0.8 - 0.18,
                       0.85 + k * 0.20), (0.032,) * 3, bulb_mat(), seg=10,
                      rings=8)
    # bunting between cottages + stall
    S["buntings"].append(H.Bunting("BuntA", (-2.5, 1.35, 1.95),
                                   (-0.35, 1.75, 2.25), 0.34, FLAG_M, n=9))
    S["buntings"].append(H.Bunting("BuntB", (0.75, 1.80, 2.30),
                                   (2.8, 1.30, 1.90), 0.34, FLAG_M, n=9))
    S["buntings"].append(H.Bunting("BuntC", (-2.9, -0.95, 1.18),
                                   (-1.8, -0.95, 1.18), 0.16, FLAG_M, n=7,
                                   flag=0.10))
    # string bulbs across the square
    for si, (a, b) in enumerate([((-2.55, 1.30, 2.05), (0.18, 1.85, 2.45)),
                                 ((0.18, 1.85, 2.45), (2.85, 1.25, 2.0))]):
        pts = []
        for i in range(15):
            f = i / 14
            p = Vector(a).lerp(Vector(b), f)
            p.z -= 0.38 * 4 * f * (1 - f)
            pts.append(tuple(p))
        curve_tube(f"StringWire{si}", pts, 0.007, TIMBER_D)
        for i in range(11):
            f = (i + 0.5) / 11
            p = Vector(a).lerp(Vector(b), f)
            p.z -= 0.38 * 4 * f * (1 - f)
            ellipsoid(f"StringBulb{si}_{i}", (p.x, p.y, p.z - 0.055),
                      (0.030, 0.030, 0.040), bulb_mat(), seg=10, rings=8)
    # snowman companion (right foreground) with waving stick arm
    sm = empty("Snowman", (2.15, -0.95, 0)); S["snowman"] = sm
    ico("SMBase", (2.15, -0.95, 0.30), (0.34, 0.32, 0.32), SNOW, sm,
        subdiv=3, jitter=0.06)
    ico("SMMid", (2.15, -0.95, 0.78), (0.245, 0.23, 0.24), SNOW, sm,
        subdiv=3, jitter=0.06)
    ico("SMHead", (2.15, -0.95, 1.16), (0.175, 0.165, 0.175), SNOW, sm,
        subdiv=3, jitter=0.05)
    cyl("SMCarrot", (2.15, -1.16, 1.15), 0.032, 0.20, CARROT, sm,
        rot=(math.radians(96), 0, 0), r2=0.004, verts=10)
    for s in (-1, 1):
        ellipsoid(f"SMEye{s}", (2.15 + s * 0.062, -1.105, 1.225),
                  (0.020, 0.012, 0.024), L.PUPIL, sm)
        ellipsoid(f"SMBlush{s}", (2.15 + s * 0.105, -1.09, 1.13),
                  (0.035, 0.014, 0.026), L.BLUSH, sm)
    for k in range(4):
        ellipsoid(f"SMButton{k}", (2.15, -1.17 + k * 0.012, 0.92 - k * 0.15),
                  (0.026, 0.016, 0.026), L.PUPIL, sm)
    torus("SMScarf", (2.15, -0.95, 1.005), 0.165, 0.045, L.SATCH, sm,
          scale=(1, 0.92, 0.75))
    cyl("SMHatTop", (2.15, -0.95, 1.42), 0.125, 0.22, TIMBER_D, sm, verts=20)
    cyl("SMHatBrim", (2.15, -0.95, 1.325), 0.20, 0.03, TIMBER_D, sm, verts=24)
    ico("SMHatSnow", (2.15, -0.95, 1.545), (0.13, 0.13, 0.045), SNOW, sm,
        subdiv=2, jitter=0.2)
    arm_l = empty("SMArmL", (1.92, -0.95, 0.88), sm); S["sm_arm_l"] = arm_l
    tube("SMArmLMesh", [(1.92, -0.95, 0.88), (1.66, -1.02, 1.02),
                        (1.58, -1.05, 1.16)], [0.020, 0.014, 0.008],
         L.BARK, arm_l, sides=7)
    tube("SMArmR", [(2.38, -0.95, 0.88), (2.62, -1.0, 0.72),
                    (2.72, -1.02, 0.60)], [0.020, 0.014, 0.008],
         L.BARK, sm, sides=7)
    # village lantern post (the unlit heart of the square)
    post = empty("LanternPost", (0.78, 0.30, 0)); S["post"] = post
    cyl("PostPole", (0.78, 0.30, 0.78), 0.055, 1.56, TIMBER_D, post, verts=14)
    ico("PostBaseSnow", (0.78, 0.30, 0.06), (0.30, 0.28, 0.14), SNOW, post,
        subdiv=2, jitter=0.15)
    curve_tube("PostArm", [(0.78, 0.30, 1.56), (0.72, 0.16, 1.72),
                           (0.58, 0.10, 1.74)], 0.035, TIMBER_D, post,
               taper=0.7)
    torus("PostWreath", (0.78, 0.20, 1.18), 0.13, 0.040, L.PINE[1], post,
          rot=(math.radians(90), 0, 0))
    for k in range(7):
        a = k / 7 * math.pi * 2
        ellipsoid(f"PostBerry{k}", (0.78 + math.cos(a) * 0.13, 0.145,
                                    1.18 + math.sin(a) * 0.13),
                  (0.020,) * 3, L.MUSH_R, post, seg=10, rings=8)
    # empty lantern frame waiting on the hook
    frame = empty("LanternFrame", (0.58, 0.10, 1.42), post)
    S["frame"] = frame
    for k, dz in enumerate((-0.16, 0.0, 0.16)):
        torus(f"FrameRing{k}", (0.58, 0.10, 1.42 + dz), 0.155, 0.014,
              TIMBER_D, frame, scale=(1, 1, 0.55))
    for k in range(6):
        a = k / 6 * math.pi * 2
        tube(f"FrameBar{k}", [(0.58 + math.cos(a) * 0.155,
                               0.10 + math.sin(a) * 0.155, 1.26),
                              (0.58 + math.cos(a) * 0.155,
                               0.10 + math.sin(a) * 0.155, 1.58)],
             0.011, TIMBER_D, frame, sides=6)
    cyl("FrameCapSnow", (0.58, 0.10, 1.63), 0.13, 0.06, SNOW, frame,
        r2=0.05, verts=16)
    # the seed-lantern she carries (animated prop)
    lant = empty("SeedLantern", (0, 0, 0.6)); S["lantern"] = lant
    ellipsoid("LantCore", (0, 0, 0.6), (0.105, 0.105, 0.135), L.LANT, lant)
    ellipsoid("LantSeed", (0, -0.02, 0.58), (0.050, 0.045, 0.068), L.SEED, lant)
    for k, dz in enumerate((-0.13, 0.13)):
        torus(f"LantRing{k}", (0, 0, 0.6 + dz), 0.115, 0.013, TIMBER_D,
              lant, scale=(1, 1, 0.55))
    cyl("LantCap", (0, 0, 0.79), 0.085, 0.07, TIMBER_D, lant, r2=0.035,
        verts=14)
    torus("LantHandle", (0, 0, 0.875), 0.055, 0.011, TIMBER_D, lant,
          rot=(0, math.radians(90), 0))
    S["lantern_light"] = L.light_obj("LanternLight", (0, -0.3, 0.7),
                                     (1.0, 0.66, 0.28), 2.4, size=0.14,
                                     kind='POINT')
    # path of footprints in snow (foreground -> post)
    for i in range(9):
        f = i / 8
        x = lerp(-2.15, 0.05, f); y = lerp(-0.55, -0.38, f)
        ico(f"Footprint{i}", (x, y + (0.09 if i % 2 else -0.09), 0.008),
            (0.085, 0.055, 0.018), SNOW_B, subdiv=2, jitter=0.1)
    # snowfall + lights
    flake_m = mat("snowflake", (0.97, 0.98, 1.0), 0.9, "smooth",
                  emit=(0.85, 0.90, 1.0), emit_s=0.35)
    S["snow"] = H.Snowfall(count=72, material=flake_m,
                           bounds=(-3.4, 3.4, -1.5, 2.6, 0.1, 3.6))
    L.light_obj("MoonKey", (-3.6, -4.4, 4.2), (0.62, 0.76, 1.0), 240,
                size=3.2, target=(0, 0.4, 0.9))
    L.light_obj("WarmFill", (3.6, -3.8, 2.0), (1.0, 0.72, 0.45), 55,
                size=3.0, target=(0, 0.2, 0.8))
    vl = L.light_obj("VillageWarm", (0, 1.1, 1.9), (1.0, 0.66, 0.30), 0.0,
                     size=0.5, kind='POINT')
    cascade.register_light(vl, 5.0, lo=0.0, hi=14.0)
    vl2 = L.light_obj("SquareWarm", (0.6, -0.9, 1.6), (1.0, 0.70, 0.36),
                      0.0, size=0.4, kind='POINT')
    cascade.register_light(vl2, 5.4, lo=0.0, hi=7.0)
    # move snowman to pond edge AFTER children are parented, so the
    # whole puppet shifts into frame
    S["snowman"].location = (1.82, -1.40, 0)
    return S

# ------------------------------------------------------------ animation
def wind_at(t):
    """Winter wind: base + gusts that drive cloth/bunting/snow/smoke."""
    gust = 0.55 * math.exp(-((t - 2.9) / 0.55) ** 2) \
        + 0.85 * math.exp(-((t - 5.85) / 0.70) ** 2) \
        + 0.35 * math.exp(-((t - 0.9) / 0.5) ** 2)
    return 0.28 + gust

def animate(G, F, S, faces, cloth, cam, cam_target):
    scene.frame_start = 1; scene.frame_end = NFRAMES
    scene.render.fps = FPS
    girl_start, girl_stop = (-2.02, -0.62, 0.02), (-0.02, -0.42, 0.02)
    fox_start, fox_stop = (-2.68, -0.10, 0.02), (-0.78, -0.05, 0.02)
    hook = (0.58, 0.10, 1.42)          # lantern frame centre
    prev_pos = None
    for fr in range(1, NFRAMES + 1):
        t = (fr - 1) / FPS
        rng = random.Random(31000 + fr)
        jit = lambda a: rng.uniform(-a, a)
        wind = wind_at(t)
        # ---- girl walk in carrying lantern, stop, lift, hang, joy
        walk_f = seg(t, 0.15, 2.75)
        pos = lerp3(girl_start, girl_stop, walk_f)
        pos = (pos[0], pos[1] - 0.14 * math.sin(walk_f * math.pi), pos[2])
        walking = 1.0 - seg(t, 2.55, 2.95)
        phase = walk_f * 24.0
        bob = abs(math.sin(phase)) * 0.035 * walking
        lift = seg(t, 3.70, 4.55) * (1 - seg(t, 5.05, 5.65))   # arms up
        joy_bounce = seg(t, 6.85, 7.15) * (1 - seg(t, 7.55, 7.95))
        bounce = abs(math.sin((t - 6.85) * 9.0)) * 0.045 * joy_bounce
        yaw = math.radians(lerp(74, 38, seg(t, 2.4, 3.2)))
        yaw = lerp(yaw, math.radians(12), seg(t, 6.8, 7.5))
        key(G["root"], fr,
            loc=(pos[0], pos[1], pos[2] + bob + bounce + jit(0.002)),
            rot=(jit(0.004), jit(0.004), yaw + jit(0.005)))
        bend = 0.10 * seg(t, 2.9, 3.4) * (1 - seg(t, 3.7, 4.3)) \
            - 0.16 * lift - 0.08 * joy_bounce
        key(G["hips"], fr, loc=(0, 0, 0.62),
            rot=(bend + jit(0.005), math.sin(phase) * 0.05 * walking,
                 math.sin(phase) * 0.045 * walking))
        for side, ph in (("L", 0.0), ("R", math.pi)):
            swing = math.sin(phase + ph) * 0.62 * walking
            key(G[f"hip{side}"], fr, rot=(-swing, 0, 0))
            key(G[f"knee{side}"], fr,
                rot=(max(0.0, -math.cos(phase + ph)) * 0.75 * walking, 0, 0))
        # arms: R carries lantern forward -> lifts high -> releases;
        # L counter-swings -> steadies -> claps up in joy
        carry = 1.0 - seg(t, 4.95, 5.55)
        sh_r = lerp(-1.05, -2.35, lift)
        sh_r = lerp(sh_r, -0.35, 1 - carry)
        sh_r = lerp(sh_r, -2.55, joy_bounce)          # both arms up, joy
        el_r = lerp(-0.35, -0.10, lift)
        swing_l = math.sin(phase + math.pi) * 0.42 * walking
        sh_l = lerp(swing_l, -1.55, lift * 0.75)
        sh_l = lerp(sh_l, -2.55, joy_bounce)
        key(G["shR"], fr, rot=(sh_r + jit(0.006), 0.30 * lift, math.radians(7)))
        key(G["elR"], fr, rot=(el_r, 0, 0))
        key(G["wrR"], fr, rot=(-0.25 * carry, 0, 0))
        key(G["shL"], fr, rot=(sh_l + jit(0.006), -0.30 * lift,
                               math.radians(-7)))
        key(G["elL"], fr, rot=(-0.30 - 0.25 * lift, 0, 0))
        key(G["wrL"], fr, rot=(0, 0, 0))
        # head: down at snow path -> up at dark post -> up in wonder -> camera
        look_up = seg(t, 2.95, 3.5)
        wonder = seg(t, 5.0, 5.8) * (1 - seg(t, 6.8, 7.5))
        head_pitch = 0.16 * walking - 0.34 * look_up - 0.22 * wonder \
            + 0.06 * joy_bounce
        head_yaw = -0.22 * look_up * (1 - seg(t, 6.8, 7.5))
        key(G["head"], fr, rot=(head_pitch + jit(0.007), jit(0.005),
                                head_yaw + jit(0.007)))
        for side in ("L", "R"):
            ex = -0.080 if side == "L" else 0.080
            key(G[f"eye{side}"], fr,
                loc=(ex + 0.014 * look_up, -0.160,
                     0.225 + 0.018 * look_up + 0.010 * wonder))
            blink = 1.0 if fr % 41 in (0, 1) else 0.0
            key(G[f"lid{side}"], fr, loc=(0, -0.002, 0.043 - 0.038 * blink),
                scale=(1, 1, 1 + 1.15 * blink))
        key(G["mouth"], fr, scale=(1, 1, 1))
        key(G["scarf"], fr, loc=(0, 0, 0.37),
            rot=(math.sin(t * 2.6 - 0.7) * 0.05 * (0.4 + walking), 0,
                 math.sin(t * 2.2) * 0.045 * (0.4 + walking)))
        # ---- replacement faces (the technique)
        faces.apply(t, fr)
        # ---- cloth follow-through (spring solver, wind + body drive)
        vel_x = 0.0
        if prev_pos is not None:
            vel_x = (pos[0] - prev_pos[0]) * FPS
        prev_pos = pos
        drive = clamp01(abs(vel_x) * 0.55) * walking
        cloth["scarf"].update(t, fr, wind=wind, drive_x=drive * 0.9,
                              drive_z=math.sin(phase) * 0.25 * walking)
        cloth["coatL"].update(t, fr, wind=wind * 0.85, drive_x=drive * 1.1,
                              drive_z=math.sin(phase) * 0.35 * walking)
        cloth["coatR"].update(t, fr, wind=wind * 0.85, drive_x=drive * 1.1,
                              drive_z=-math.sin(phase) * 0.35 * walking)
        # ---- seed-lantern prop: hand -> hook, then sways in frame
        hang = seg(t, 3.85, 4.85)
        # hand-carried position in world (girl local offset, yaw-rotated)
        off = Vector((0.34, -0.42, 0.66 + 0.55 * lift))
        rot_m = Vector((math.cos(yaw), math.sin(yaw), 0))
        hand_pos = (pos[0] + off.x * math.cos(yaw) - off.y * math.sin(yaw),
                    pos[1] + off.x * math.sin(yaw) + off.y * math.cos(yaw),
                    pos[2] + off.z + bob)
        sway = seg(t, 4.85, 5.4)
        hook_pos = (hook[0] + math.sin(t * 2.4) * 0.018 * sway * (0.5 + wind),
                    hook[1], hook[2] + math.cos(t * 2.1) * 0.008 * sway)
        lpos = lerp3(hand_pos, hook_pos, hang)
        key(S["lantern"], fr, loc=(lpos[0], lpos[1], lpos[2]),
            rot=(math.sin(t * 2.4 - 0.6) * 0.10 * sway * (0.5 + wind), 0,
                 math.cos(t * 2.0) * 0.08 * sway))
        key(S["lantern_light"], fr,
            loc=(lpos[0], lpos[1] - 0.28, lpos[2] + 0.10))
        S["lantern_light"].data.energy = 2.2 + 3.4 * hang \
            + 0.4 * math.sin(t * 6.0)
        S["lantern_light"].data.keyframe_insert("energy", frame=fr)
        # ---- fox trot, sit, watch, celebrate
        fox_f = seg(t, 0.35, 3.0)
        fpos = lerp3(fox_start, fox_stop, fox_f)
        fox_walk = 1.0 - seg(t, 2.85, 3.25)
        fphase = fox_f * 32.0
        sit = seg(t, 3.2, 3.8)
        fox_hop = abs(math.sin((t - 6.9) * 8.0)) * 0.05 * joy_bounce
        fyaw = math.radians(lerp(70, 30, seg(t, 2.8, 3.6)))
        key(F["root"], fr,
            loc=(fpos[0], fpos[1],
                 fpos[2] + abs(math.sin(fphase)) * 0.03 * fox_walk
                 - 0.05 * sit + fox_hop),
            rot=(jit(0.005), jit(0.005), fyaw + jit(0.006)))
        key(F["body"], fr, loc=(0, 0, 0.34),
            rot=(-0.48 * sit + math.sin(fphase) * 0.04 * fox_walk, 0,
                 math.sin(fphase) * 0.03 * fox_walk))
        for nm, ph in (("FL", 0), ("BR", 0), ("FR", math.pi), ("BL", math.pi)):
            trot = math.sin(fphase + ph) * 0.7 * fox_walk
            fold = (0.9 if nm[0] == "B" else -0.15) * sit
            key(F[f"leg{nm}"], fr, rot=(-trot + fold, 0, 0))
        fox_look = seg(t, 3.1, 3.7)
        key(F["head"], fr,
            rot=(-0.30 * fox_look + jit(0.008), 0,
                 0.14 * math.sin(t * 1.5) * (1 - fox_walk) + jit(0.008)))
        twitch = 1.0 if fr in (46, 47, 82) else 0.0
        key(F["earL"], fr, rot=(0, 0, 0.35 * twitch))
        key(F["earR"], fr, rot=(0, 0, -0.1 * twitch))
        wag = 0.18 + 0.55 * seg(t, 5.2, 6.2)
        key(F["tail"], fr, rot=(0, 0, math.sin(t * 7.5) * wag))
        cloth["fox"].update(t, fr, wind=wind * 0.8,
                            drive_x=fox_walk * 0.7)
        # ---- village systems
        cascade.apply(t, fr)
        S["snow"].apply(t, fr, wind=wind)
        for b in S["buntings"]:
            b.apply(t, fr, wind=wind)
        for smk in S["smokes"]:
            smk.apply(t, fr, wind=wind)
        for i, aur in enumerate(S["aurora"]):
            key(aur, fr, loc=(math.sin(t * 0.35 + i * 1.8) * 0.35, 0,
                              math.sin(t * 0.5 + i) * 0.10))
        # snowman waves once the village lights
        wave = seg(t, 5.6, 6.2)
        key(S["sm_arm_l"], fr,
            rot=(0, 0, wave * (0.55 + 0.35 * math.sin(t * 6.5))))
        key(S["snowman"], fr, rot=(0, 0, math.sin(t * 2.0) * 0.02 * wave))
        # camera: wide dark village -> medium on girl + lantern post
        cf = seg(t, 0.0, 7.4)
        cpos = lerp3((0.15, -8.9, 3.05), (0.55, -4.55, 1.80), cf)
        cpos = (cpos[0] + math.sin(cf * math.pi) * 0.30, cpos[1], cpos[2])
        key(cam, fr, loc=cpos)
        key(cam_target, fr, loc=lerp3((-0.35, 0.55, 1.15),
                                      (0.30, 0.05, 1.00), cf))
    H.set_constant()

def build_all():
    global scene
    random.seed(20261231)
    L.reset_scene()          # destructive reset only here, never on import
    scene = L.scene
    H.scene = L.scene
    init_materials()
    G = L.build_girl(); F = L.build_fox()
    cloth = winter_dress(G, F)
    faces = build_faces(G)
    S = build_village()
    cam_data = bpy.data.cameras.new("Cam"); cam_data.lens = 44
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 2.8
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam); scene.camera = cam
    cam_target = empty("CamTarget", (0, 0, 1.0))
    con = cam.constraints.new('TRACK_TO')
    con.target = cam_target; con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'
    cam_data.dof.focus_object = G["head"]
    animate(G, F, S, faces, cloth, cam, cam_target)
    return G, F, S, cam, cam_target

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    G, F, S, cam, cam_target = build_all()
    bpy.ops.wm.save_as_mainfile(
        filepath=os.path.join(OUT, "xsx-leap2-firstlight.blend"))
    print("OBJECTS", len(bpy.data.objects), flush=True)
    if MODE == "quick":
        L.setup_render(405, 720, 8)
        for fr, nm in ((24, "leap2-quick-walk"), (44, "leap2-quick-surprise"),
                       (62, "leap2-quick-lift"), (80, "leap2-quick-cascade"),
                       (94, "leap2-quick-joy")):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(OUT, nm + ".png")
            bpy.ops.render.render(write_still=True)
            print("RENDERED", nm, flush=True)
    elif MODE == "anim":
        L.setup_render(360, 640, 3)
        fdir = os.path.join(OUT, "frames"); os.makedirs(fdir, exist_ok=True)
        scene.render.filepath = os.path.join(fdir, "f_")
        bpy.ops.render.render(animation=True)
        print("ANIM DONE", flush=True)
    elif MODE == "hero":
        # hero poster: high-sample still, poster framing on girl+lantern
        L.setup_render(720, 1280, 24)
        scene.cycles.adaptive_threshold = 0.05
        scene.frame_set(90)
        cam.location = (0.85, -3.55, 1.62)
        cam_target.location = (0.18, 0.02, 1.02)
        bpy.context.view_layer.update()
        scene.render.filepath = os.path.join(OUT, "leap2-hero-raw.png")
        bpy.ops.render.render(write_still=True)
        print("HERO DONE", flush=True)
    elif MODE == "faces":
        # replacement-face sheet: same pose/camera, five expressions
        L.setup_render(420, 520, 14)
        scene.cycles.adaptive_threshold = 0.08
        cam.data.lens = 58
        cam.data.dof.use_dof = False
        for fr, nm in ((18, "face-neutral"), (40, "face-surprised"),
                       (54, "face-determined"), (72, "face-wonder"),
                       (92, "face-joy")):
            scene.frame_set(fr)
            # clear keyframes that would override the sheet pose/camera
            for o in (G["root"], G["hips"], G["head"], cam, cam_target):
                if o.animation_data:
                    o.animation_data_clear()
            G["root"].location = (0.0, 0.0, 0.02)
            G["root"].rotation_euler = (0, 0, math.radians(14))
            G["hips"].rotation_euler = (0, 0, 0)
            G["head"].rotation_euler = (0, 0, 0)
            cam.location = (0.28, -1.42, 1.30)
            cam_target.location = (0.02, -0.05, 1.20)
            bpy.context.view_layer.update()
            scene.render.filepath = os.path.join(OUT, nm + ".png")
            bpy.ops.render.render(write_still=True)
            print("RENDERED", nm, flush=True)
    print("MODE DONE", MODE)
