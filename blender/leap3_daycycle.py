"""XSX LEAP 3 -- The Day Keeper (lighting + background heavy proof).

Owner order: heavy big lighting / visual / background, all of it,
reusable. This scene is the proof that lighting_system.py carries a
whole film: ONE cliff-top miniature set, ONE cast (Seed Keeper girl +
fox), and the entire visual transformation comes from the preset
timeline -- dawn -> golden -> dusk -> moon night in 8 seconds:

- SkyRig procedural sky: gradient, horizon glow, sun disc sinking,
  moon rising, stars + aurora fading in.
- LightRig 5-point rig travelling with the sun; lantern practicals
  taking over as night falls.
- BackgroundLayers: 3 silhouette ridge forests with atmospheric
  perspective re-tinting per phase, felt clouds, god rays at dawn /
  dusk, foreground framing pines.
- Atmosphere depth haze; ParticleFields: sun dust by day, fireflies
  by night; compositor bloom + vignette grade.
- New set pieces through the same handmade language: cliff diorama
  over a sea of clouds, floating islands with lanterns + waterfall,
  lantern tree, reflective pond.

Stop-motion on twos, 8s, silent story: she walks to the cliff edge
at dawn, watches the day turn, raises her lantern at dusk, and the
night answers with fireflies. Fox sits beside her throughout.

Run: blender -b --python leap3_daycycle.py -- <quick|anim|hero>
"""
import bpy, math, os, sys, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector
import leap_seedkeeper as L
import handmade_system as H
import lighting_system as LS
import lighting_presets as LP

# Import safety: no scene delete / material creation / file writes on
# import. L.reset_scene() runs from build_all() only.
MODE = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "quick"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "leap3")
FPS, DUR = 12, 8.0
NFRAMES = int(FPS * DUR)
scene = L.scene
empty, ellipsoid, ico, box, cyl, tube = (L.empty, L.ellipsoid, L.ico,
                                         L.box, L.cyl, L.tube)
curve_tube, torus, mat, key = L.curve_tube, L.torus, L.mat, L.key
seg, lerp, lerp3 = L.seg, L.lerp, L.lerp3

TIMELINE = [(0.0, "dawn"), (2.4, "golden"), (4.8, "dusk"),
            (6.6, "moon_night"), (8.0, "moon_night")]

# ------------------------------------------------------------ set pieces
def floating_island(x, y, z, s, idx, world):
    g = empty(f"Island{idx}", (x, y, z))
    cyl(f"IslandRock{idx}", (x, y, z - 0.34 * s), 0.52 * s, 0.72 * s,
        L.STONE, g, r2=0.06 * s, verts=14, jitter=0.03)
    ico(f"IslandMoss{idx}", (x, y, z + 0.02 * s), (0.56 * s, 0.46 * s,
        0.16 * s), L.MOSS, g, subdiv=3, jitter=0.08)
    L.pine(x - 0.18 * s, y + 0.08 * s, 0.95 * s, 40 + idx)
    # pine() builds at ground z=0; lift onto the island, then reparent
    # so it bobs together with the island
    pine_g = bpy.data.objects[f"Pine{40 + idx}"]
    pine_g.location.z = z + 0.05 * s
    bpy.context.view_layer.update()
    m = pine_g.matrix_world.copy()
    pine_g.parent = g
    pine_g.matrix_parent_inverse = g.matrix_world.inverted()
    pine_g.matrix_world = m
    # island lantern (practical emissive, scaled by preset)
    lant_mat = LS.emissive_mat(f"IslandLant{idx}", (1.0, 0.70, 0.34), 2.2)
    ellipsoid(f"IslandGlobe{idx}", (x + 0.34 * s, y - 0.18 * s,
              z + 0.22 * s), (0.07, 0.07, 0.085), lant_mat, g)
    world.rig.add_practical_mat(lant_mat, 2.2)
    return g

def build_set(world):
    S = {}
    # wooden slice + cliff mound
    cyl("BaseSlice", (0, 0.45, -0.62), 3.30, 0.40, L.WOOD, verts=48)
    torus("BaseRim", (0, 0.45, -0.44), 3.28, 0.07, L.BARK_D,
          scale=(1, 0.82, 0.7))
    ico("CliffMound", (0, 0.45, -0.55), (3.20, 2.55, 0.72), L.MOSS,
        subdiv=4, jitter=0.05)
    # rock cliff face toward camera-right (the drop she stands over)
    for i, (x, y, z, sx, sz) in enumerate([
            (1.9, -0.9, -0.28, 0.85, 0.55), (2.55, -0.35, -0.36, 0.7, 0.5),
            (1.35, -1.35, -0.34, 0.65, 0.45), (2.9, 0.35, -0.42, 0.6, 0.42)]):
        ico(f"CliffRock{i}", (x, y, z), (sx, sx * 0.8, sz), L.STONE,
            subdiv=3, jitter=0.16)
    # stone path to the edge
    for i, (x, y) in enumerate([(-1.9, -1.15), (-1.35, -0.85),
                                (-0.8, -0.6), (-0.25, -0.42),
                                (0.32, -0.3), (0.85, -0.22)]):
        ico(f"PathStone{i}", (x, y, 0.03), (0.23, 0.18, 0.055), L.STONE,
            subdiv=3, jitter=0.14, rot=(0, 0, random.uniform(0, 3)))
    # lantern tree (left, arching over the path)
    curve_tube("TreeTrunk", [(-2.15, 0.75, -0.05), (-2.05, 0.68, 0.85),
                             (-1.82, 0.60, 1.65), (-1.35, 0.52, 2.25),
                             (-0.55, 0.45, 2.62)], 0.13, L.BARK, taper=0.55)
    curve_tube("TreeBranchB", [(-1.82, 0.60, 1.65), (-2.35, 0.55, 2.15),
                               (-2.75, 0.50, 2.45)], 0.07, L.BARK, taper=0.6)
    for i, (x, y, z, r) in enumerate([(-1.95, 0.62, 2.45, 0.50),
                                      (-1.15, 0.50, 2.80, 0.44),
                                      (-2.70, 0.52, 2.62, 0.40),
                                      (-0.45, 0.44, 2.78, 0.34)]):
        ico(f"Canopy{i}", (x, y, z), (r * 1.25, r * 0.8, r * 0.72),
            L.PINE[(i + 2) % len(L.PINE)], subdiv=3, jitter=0.16)
    S["tree_lanterns"] = []
    lant_mat = LS.emissive_mat("TreeLantern", (1.0, 0.70, 0.34), 2.4)
    world.rig.add_practical_mat(lant_mat, 2.4)
    for i, (x, y, z) in enumerate([(-1.55, 0.42, 2.05), (-0.85, 0.36, 2.28),
                                   (-2.30, 0.40, 2.02), (-1.15, 0.30, 1.72)]):
        g = empty(f"TreeLant{i}", (x, y, z + 0.34))
        tube(f"TreeLantString{i}", [(x, y, z + 0.34), (x, y, z + 0.11)],
             0.008, L.BARK_D, g, sides=6)
        ellipsoid(f"TreeGlobe{i}", (x, y, z), (0.095, 0.095, 0.115),
                  lant_mat, g)
        cyl(f"TreeLantCap{i}", (x, y, z + 0.13), 0.06, 0.04, L.BARK_D, g,
            r2=0.032, verts=12)
        pl = L.light_obj(f"TreeLantLight{i}", (x, y - 0.22, z),
                         (1.0, 0.64, 0.30), 2.6, size=0.13, kind='POINT')
        world.rig.add_practical(pl, 2.6)
        S["tree_lanterns"].append(g)
    # reflective pond (right foreground) -- glossy disc catches sky/disc
    pond_mat = bpy.data.materials.new("Pond"); pond_mat.use_nodes = True
    bsdf = pond_mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.04, 0.14, 0.24, 1)
    bsdf.inputs["Roughness"].default_value = 0.12
    if "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = 0.45
    cyl("Pond", (1.70, -1.30, 0.015), 0.58, 0.03, pond_mat, verts=36)
    torus("PondRim", (1.70, -1.30, 0.025), 0.58, 0.028, L.BARK_D,
          scale=(1, 1, 0.55))
    for i in range(9):   # lily pads + flowers
        a = random.uniform(0, 6.28); r = random.uniform(0.1, 0.55)
        x, y = 1.70 + math.cos(a) * r * 0.8, -1.30 + math.sin(a) * r * 0.65
        cyl(f"Lily{i}", (x, y, 0.045), random.uniform(0.05, 0.09), 0.012,
            L.PINE[3], verts=12)
        if i % 3 == 0:
            ellipsoid(f"LilyFlower{i}", (x, y, 0.075), (0.03, 0.03, 0.025),
                      L.FLOWER[i % 4], seg=12, rings=8)
    # sea of clouds below / behind the cliff (shares cloud material so
    # the whole sea re-tints with the day)
    S["cloud_sea"] = []
    cloud_mat = world.background.cloud_mat
    for i in range(30):
        x = random.uniform(-5.4, 5.4); y = random.uniform(2.6, 5.0)
        z = random.uniform(-0.85, -0.25) - abs(x) * 0.03
        r = random.uniform(0.34, 0.68)
        o = ico(f"CloudSea{i}", (x, y, z), (r * 1.5, r * 0.75, r * 0.52),
                cloud_mat, subdiv=2, jitter=0.10)
        S["cloud_sea"].append((o, x, random.uniform(0, 6.28)))
    # floating islands + waterfall ribbon
    S["islands"] = [floating_island(-3.15, 3.3, 1.05, 1.0, 0, world),
                    floating_island(3.35, 3.7, 1.45, 1.15, 1, world),
                    floating_island(1.75, 4.8, 2.35, 0.75, 2, world)]
    fall_mat = LS.emissive_mat("Waterfall", (0.62, 0.85, 0.95), 0.55,
                               alpha=0.42)
    box("Waterfall", (3.35, 3.48, 0.45), (0.26, 0.05, 1.7), fall_mat,
        bevel=0.02)
    # girl's hand lantern (raised at dusk)
    S["lantern"] = empty("GirlLantern", (0.6, -0.5, 0.7))
    hand_mat = LS.emissive_mat("HandLantern", (1.0, 0.72, 0.36), 2.8)
    world.rig.add_practical_mat(hand_mat, 2.8)
    ellipsoid("HandGlobe", (0.6, -0.5, 0.7), (0.085, 0.085, 0.105),
              hand_mat, S["lantern"])
    cyl("HandLantCap", (0.6, -0.5, 0.83), 0.055, 0.04, L.BARK_D,
        S["lantern"], r2=0.03, verts=12)
    torus("HandLantRing", (0.6, -0.5, 0.90), 0.045, 0.009, L.BARK_D,
          S["lantern"])
    S["lantern_light"] = L.light_obj("HandLantLight", (0.6, -0.72, 0.75),
                                     (1.0, 0.66, 0.30), 3.2, size=0.14,
                                     kind='POINT')
    world.rig.add_practical(S["lantern_light"], 3.2)
    # ferns / mushrooms / flowers / grass tufts (handmade set dressing)
    for i, (x, y, s) in enumerate([(-1.7, -0.7, 1.0), (0.6, 0.75, 0.9),
                                   (-0.5, 1.05, 1.1), (2.3, 0.5, 0.95),
                                   (-2.5, 0.1, 1.2)]):
        L.fern(x, y, s, 20 + i)
    for i, (x, y, s) in enumerate([(-1.25, -1.25, 1.0), (0.95, 0.95, 0.8),
                                   (-2.35, -0.45, 0.75)]):
        L.mushroom(x, y, s, 20 + i)
    for i in range(46):
        a = random.uniform(0, 6.28); r = random.uniform(0.8, 2.8)
        x, y = math.cos(a) * r, 0.45 + math.sin(a) * r * 0.7
        if abs(x) < 0.6 and y < 0.3:
            continue
        tube(f"FlowerStem{i}", [(x, y, 0.02), (x, y, 0.12)], 0.008,
             L.PINE[1], sides=5)
        ellipsoid(f"Flower{i}", (x, y, 0.15), (0.035, 0.035, 0.028),
                  L.FLOWER[i % 4], seg=12, rings=8)
    # birds: two tiny felt birds crossing at golden hour
    S["birds"] = []
    bird_mat = mat("bird", (0.16, 0.14, 0.20), 0.95, "felt")
    for i in range(3):
        g = empty(f"Bird{i}", (-4.5, 4.2 + i * 0.3, 3.1 + i * 0.22))
        ellipsoid(f"BirdBody{i}", (-4.5, 4.2 + i * 0.3, 3.1 + i * 0.22),
                  (0.09, 0.05, 0.045), bird_mat, g)
        for s, nm in ((-1, "L"), (1, "R")):
            w = empty(f"BirdWing{i}{nm}",
                      (-4.5, 4.2 + i * 0.3, 3.12 + i * 0.22), g)
            box(f"BirdWingMesh{i}{nm}",
                (-4.5 + s * 0.16, 4.2 + i * 0.3, 3.14 + i * 0.22),
                (0.30, 0.09, 0.015), bird_mat, w, bevel=0.006)
            S["birds"].append((g, w, s, i))
    return S

# ------------------------------------------------------------ animation
def animate(G, F, S, world, cam, cam_target):
    scene.frame_start = 1; scene.frame_end = NFRAMES
    scene.render.fps = FPS
    girl_start, girl_stop = (-1.12, -0.95, 0.04), (0.55, -0.28, 0.04)
    fox_start, fox_stop = (-1.65, -0.55, 0.04), (-0.28, 0.05, 0.04)
    for fr in range(1, NFRAMES + 1):
        t = (fr - 1) / FPS
        rng = random.Random(7000 + fr)
        jit = lambda a: rng.uniform(-a, a)
        # ---- the world itself: preset timeline drives everything
        world.apply(t, fr, flicker=0.05)
        # ---- girl: walk to edge (dawn) -> watch (golden) -> raise
        # lantern (dusk) -> joy bounce (night)
        walk_f = seg(t, 0.1, 2.3)
        pos = lerp3(girl_start, girl_stop, walk_f)
        walking = 1.0 - seg(t, 2.1, 2.5)
        phase = walk_f * 20.0
        bob = abs(math.sin(phase)) * 0.035 * walking
        joy = seg(t, 7.0, 7.5)
        bounce = abs(math.sin((t - 7.0) * 9.0)) * 0.07 * joy
        yaw = math.radians(lerp(64, 16, seg(t, 1.9, 2.7)))
        yaw = lerp(yaw, math.radians(6), seg(t, 6.9, 7.6))
        key(G["root"], fr,
            loc=(pos[0], pos[1], pos[2] + bob + bounce + jit(0.002)),
            rot=(jit(0.004), jit(0.004), yaw + jit(0.005)))
        breathe = math.sin(t * 2.1) * 0.012
        key(G["hips"], fr, loc=(0, 0, 0.62 + breathe),
            rot=(jit(0.005), math.sin(phase) * 0.05 * walking,
                 math.sin(phase) * 0.045 * walking))
        for side, ph in (("L", 0.0), ("R", math.pi)):
            swing = math.sin(phase + ph) * 0.62 * walking
            key(G[f"hip{side}"], fr, rot=(-swing, 0, 0))
            key(G[f"knee{side}"], fr,
                rot=(max(0.0, -math.cos(phase + ph)) * 0.75 * walking, 0, 0))
        raise_f = seg(t, 4.35, 5.15)          # lantern up at dusk
        for side, ph in (("L", math.pi), ("R", 0.0)):
            swing = math.sin(phase + ph) * 0.5 * walking
            sh_x = swing * 0.8
            sh_z = math.radians(-7 if side == "L" else 7)
            el_x = -0.25 - 0.2 * walking
            if side == "R":
                sh_x = lerp(sh_x, -2.55, raise_f)   # arm high, lantern up
                el_x = lerp(el_x, -0.35, raise_f)
                sh_z = lerp(sh_z, math.radians(16), raise_f)
            else:
                sh_x = lerp(sh_x, -0.55, raise_f)   # left arm opens out
                sh_z = lerp(sh_z, math.radians(-38), raise_f)
            key(G[f"sh{side}"], fr, rot=(sh_x + jit(0.006), 0, sh_z))
            key(G[f"el{side}"], fr, rot=(el_x, 0, 0))
            key(G[f"wr{side}"], fr, rot=(-0.25 * raise_f, 0, 0))
        wonder = seg(t, 2.5, 3.2) * (1 - seg(t, 6.8, 7.5))
        head_pitch = -0.26 * wonder - 0.16 * raise_f \
            + math.sin(phase * 0.5) * 0.03 * walking
        key(G["head"], fr, rot=(head_pitch + jit(0.007), jit(0.005),
                                0.10 * wonder + jit(0.007)))
        for side in ("L", "R"):
            ex = -0.080 if side == "L" else 0.080
            key(G[f"eye{side}"], fr,
                loc=(ex, -0.160, 0.225 + 0.016 * wonder))
            blink = 1.0 if fr % 37 in (0, 1) else 0.0
            key(G[f"lid{side}"], fr,
                loc=(0, -0.002, 0.043 - 0.038 * blink),
                scale=(1, 1, 1 + 1.15 * blink))
        smile = 1.0 + 0.3 * wonder + 0.5 * joy
        key(G["mouth"], fr, scale=(smile, 1 + 0.5 * joy, 1))
        key(G["scarf"], fr, loc=(0, 0, 0.37),
            rot=(math.sin(t * 2.4 - 0.7) * 0.07, 0,
                 math.sin(t * 2.0) * 0.06))
        # lantern follows the raised hand (approx. world position)
        lx = pos[0] + 0.28 + 0.14 * raise_f
        lz = 0.60 + bob + bounce + 0.68 * raise_f \
            + math.sin(t * 2.2) * 0.02 * raise_f
        key(S["lantern"], fr, loc=(lx, pos[1] - 0.34, lz),
            rot=(math.sin(t * 2.2) * 0.10 * raise_f, 0,
                 math.cos(t * 1.9) * 0.08 * raise_f))
        key(S["lantern_light"], fr, loc=(lx, pos[1] - 0.56, lz + 0.05))
        # ---- fox: trot in, sit, watch the sky, tail wag at night
        fox_f = seg(t, 0.25, 2.6)
        fpos = lerp3(fox_start, fox_stop, fox_f)
        fox_walk = 1.0 - seg(t, 2.45, 2.85)
        fphase = fox_f * 28.0
        sit = seg(t, 2.8, 3.4)
        fyaw = math.radians(lerp(62, 20, seg(t, 2.4, 3.2)))
        key(F["root"], fr,
            loc=(fpos[0], fpos[1],
                 fpos[2] + abs(math.sin(fphase)) * 0.03 * fox_walk
                 - 0.05 * sit),
            rot=(jit(0.005), jit(0.005), fyaw + jit(0.006)))
        key(F["body"], fr, loc=(0, 0, 0.34),
            rot=(-0.48 * sit + math.sin(fphase) * 0.04 * fox_walk, 0,
                 math.sin(fphase) * 0.03 * fox_walk))
        for nm, ph in (("FL", 0), ("BR", 0), ("FR", math.pi),
                       ("BL", math.pi)):
            trot = math.sin(fphase + ph) * 0.7 * fox_walk
            fold = (0.9 if nm[0] == "B" else -0.15) * sit
            key(F[f"leg{nm}"], fr, rot=(-trot + fold, 0, 0))
        key(F["head"], fr,
            rot=(-0.24 * wonder - 0.10 * raise_f + jit(0.008), 0,
                 0.14 * math.sin(t * 1.3) * (1 - fox_walk) + jit(0.008)))
        twitch = 1.0 if fr in (40, 41, 82) else 0.0
        key(F["earL"], fr, rot=(0, 0, 0.35 * twitch))
        key(F["earR"], fr, rot=(0, 0, -0.1 * twitch))
        wag = 0.15 + 0.55 * seg(t, 6.4, 7.2)
        key(F["tail"], fr, rot=(0, 0, math.sin(t * 7.0) * wag))
        # ---- set life: lantern sway, islands bob, cloud sea drift,
        # birds cross during golden hour
        for i, g in enumerate(S["tree_lanterns"]):
            key(g, fr, rot=(math.sin(t * 1.7 + i * 2.1) * 0.07, 0,
                            math.cos(t * 1.4 + i * 1.7) * 0.06))
        for i, g in enumerate(S["islands"]):
            base = [(-3.15, 3.3, 1.05), (3.35, 3.7, 1.45),
                    (1.75, 4.8, 2.35)][i]
            key(g, fr, loc=(base[0] + math.sin(t * 0.35 + i * 2.2) * 0.10,
                            base[1],
                            base[2] + math.sin(t * 0.5 + i * 1.7) * 0.09))
        for o, x0, ph in S["cloud_sea"]:
            key(o, fr, loc=(x0 + math.sin(t * 0.14 + ph) * 0.30,
                            o.location.y, o.location.z))
        bird_f = seg(t, 1.6, 4.6)
        for g, w, s, i in S["birds"]:
            bx = lerp(-4.5, 4.8, bird_f) - i * 0.55
            bz = 3.1 + i * 0.22 + math.sin(t * 2.0 + i) * 0.08
            key(g, fr, loc=(bx, 4.2 + i * 0.3, bz))
            flap = math.sin(t * 10.0 + i * 1.3) * 0.55
            key(w, fr, rot=(0, s * flap, 0))
        # ---- camera: wide dawn -> slow push + arc -> night medium
        LS.camera_path(cam, cam_target, t, fr, [
            (0.0, (0.55, -8.3, 2.85), (-0.35, 0.45, 1.10)),
            (2.6, (0.15, -6.4, 2.35), (0.05, 0.25, 1.05)),
            (5.2, (0.75, -5.1, 2.0), (0.38, 0.05, 1.05)),
            (8.0, (1.05, -4.35, 1.78), (0.48, -0.10, 1.02)),
        ])
    H.set_constant()

def build_all():
    global scene
    random.seed(20261230)
    L.reset_scene()          # destructive reset only here, never on import
    scene = L.scene
    H.scene = L.scene
    LS.scene = L.scene
    world = LS.LightingWorld(TIMELINE, seed=5)
    world.add_particles(LS.ParticleField(
        "SunDust", count=20, color=(1.0, 0.80, 0.45),
        mode_strength="godray", base_strength=1.1, seed=21, rise=0.10))
    world.add_particles(LS.ParticleField(
        "Fireflies", count=30, color=(1.0, 0.72, 0.22),
        mode_strength="practical", base_strength=2.2, seed=33))
    G = L.build_girl(); F = L.build_fox(); S = build_set(world)
    cam, cam_target = LS.make_camera(lens=44, fstop=3.2,
                                     focus_obj=G["head"])
    # grade applied post-render via grade_post.py (headless compositor
    # aborts on this VM -- see lighting_system.grade docstring)
    animate(G, F, S, world, cam, cam_target)
    return G, F, S, world, cam

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    G, F, S, world, cam = build_all()
    bpy.ops.wm.save_as_mainfile(
        filepath=os.path.join(OUT, "xsx-leap3-daykeeper.blend"))
    if MODE == "quick":
        LS.setup_cinematic(405, 720, 8)
        for fr, nm in ((6, "leap3-dawn"), (36, "leap3-golden"),
                       (62, "leap3-dusk"), (90, "leap3-night")):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(OUT, nm + ".png")
            bpy.ops.render.render(write_still=True)
            print("RENDERED", nm, flush=True)
    elif MODE == "anim":
        LS.setup_cinematic(360, 640, 3)
        fdir = os.path.join(OUT, "frames"); os.makedirs(fdir, exist_ok=True)
        scene.render.filepath = os.path.join(fdir, "f_")
        bpy.ops.render.render(animation=True)
        print("ANIM DONE", flush=True)
    elif MODE == "hero":
        LS.setup_cinematic(720, 1280, 24)
        scene.cycles.adaptive_threshold = 0.06
        scene.frame_set(90)
        scene.render.filepath = os.path.join(OUT, "leap3-hero-raw.png")
        bpy.ops.render.render(write_still=True)
        print("HERO DONE", flush=True)
    print("OBJECTS", len(bpy.data.objects))
