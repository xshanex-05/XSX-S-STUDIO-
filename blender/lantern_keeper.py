"""THE LANTERN KEEPER - integrated showcase (12s, two profiles).

New scene + new performance, driven by the reusable engine:
animation.curves (easing), clip-style beat scheduling, stop-motion
quantization (12 poses/s on twos) vs smooth continuous, handmade
puppet (leap_seedkeeper builders), practical lantern light.
Import-safe: nothing destructive at import; build only via main().
Run: blender -b --python blender/lantern_keeper.py -- --profile stop|smooth --out DIR [--res 540x960] [--samples 2] [--still T]
"""
import argparse, math, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from mathutils import Vector
import leap_seedkeeper as L
from animation.curves import smootherstep, clamp01

DUR, FPS = 12.0, 24
R = math.radians

def seg(t, a, b): return smootherstep(clamp01((t - a) / (b - a)))
def lerp(a, b, f): return a + (b - a) * f
def lerp3(a, b, f): return tuple(lerp(a[i], b[i], f) for i in range(3))

def simple_pine(x,y,h,seed_i):
    g=L.empty(f"SPine{seed_i}",(x,y,0))
    L.cyl(f"STrunk{seed_i}",(x,y,h*0.2),0.07*h/3,h*0.42,L.BARK,g,r2=0.04*h/3,verts=10)
    for k in range(4):
        f=k/4; w=(1-f*0.62)*h*0.30
        L.ico(f"STier{seed_i}_{k}",(x+(0.05 if k%2 else -0.05),y,h*(0.38+f*0.52)),(w,w*0.82,h*0.13),L.PINE[(seed_i+k)%len(L.PINE)],g,subdiv=2,jitter=0.06)

def build_world():
    L.reset_scene(seed=71)
    sc = L.scene
    # blue-hour world
    w = bpy.data.worlds.new("BlueHour"); sc.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.05, 0.10, 0.22, 1); bg.inputs[1].default_value = 0.55
    wet = L.mat("wet_stone", (0.16, 0.19, 0.24), 0.18, "smooth")
    puddle = L.mat("puddle", (0.10, 0.16, 0.28), 0.05, "smooth")
    glass = L.mat("lantern_glass", (1.0, 0.72, 0.35), 0.3, "smooth",
                  emit=(1.0, 0.55, 0.18), emit_s=0.05)
    metal = L.mat("lantern_metal", (0.18, 0.16, 0.15), 0.45, "smooth")
    mist_m = L.mat("mist", (0.65, 0.75, 0.90), 1.0, "smooth", alpha=0.05)
    # ground mound + winding path
    L.ico("Ground", (0, 0.6, -0.55), (3.4, 3.0, 0.62), L.MOSS_D, subdiv=3, jitter=0.02)
    for i in range(9):
        x = -1.5 + i * 0.34; y = -1.15 + 0.55 * math.sin(i * 0.7) + i * 0.10
        L.ico(f"PathStone{i}", (x, y, 0.015), (0.24, 0.17, 0.035), wet, subdiv=2, jitter=0.03)
    for i, (x, y, s) in enumerate([(-0.7, -0.5, 0.42), (0.75, -0.85, 0.55), (0.25, 0.75, 0.38)]):
        L.cyl(f"Puddle{i}", (x, y, 0.012), s, 0.012, puddle, verts=28)
    # layered forest: back silhouettes, mid pines, foreground framing
    for i, (x, y, h) in enumerate([(-2.6, 2.6, 4.6), (-1.2, 3.0, 5.4), (0.4, 3.2, 5.0),
                                   (1.9, 2.8, 4.8), (3.0, 2.4, 4.2)]):
        simple_pine(x, y, h, 100 + i)
    for i, (x, y, h) in enumerate([(-2.2, 1.1, 3.4), (2.35, 1.2, 3.6), (-1.7, 1.9, 3.0), (1.8, 2.0, 3.1)]):
        simple_pine(x, y, h, 120 + i)
    simple_pine(-2.45, -1.3, 3.2, 140); simple_pine(2.55, -1.4, 3.4, 141)
    for i in range(8):
        random.seed(200 + i)
        L.fern(random.uniform(-2.2, 2.2), random.uniform(-1.4, 1.6), random.uniform(0.7, 1.3), 200 + i)
    for i in range(7):
        random.seed(300 + i)
        L.mushroom(random.uniform(-1.9, 1.9), random.uniform(-1.2, 1.2), random.uniform(0.6, 1.1), 300 + i)
    for i, (x, y, s) in enumerate([(-1.35, -0.95, 0.34), (1.45, -0.7, 0.42), (1.15, 0.55, 0.3), (-1.5, 0.4, 0.28)]):
        L.ico(f"Rock{i}", (x, y, s * 0.35), (s, s * 0.8, s * 0.62), wet, subdiv=2, jitter=0.08)
    # lantern workshop hut, left background, warm window
    hut = L.empty("Hut", (-1.55, 1.55, 0))
    L.box("HutWalls", (-1.55, 1.55, 0.42), (0.95, 0.8, 0.84), L.WOOD_D, hut, bevel=0.03)
    L.cyl("HutRoof", (-1.55, 1.55, 1.02), 0.72, 0.42, L.BARK_D, hut, verts=4, r2=0.06)
    win = L.mat("hut_window", (1.0, 0.75, 0.4), 0.4, "smooth", emit=(1.0, 0.62, 0.25), emit_s=1.6)
    L.box("HutWindow", (-1.38, 1.13, 0.50), (0.30, 0.04, 0.34), win, hut, bevel=0.01)
    L.box("HutDoor", (-1.78, 1.13, 0.34), (0.30, 0.04, 0.66), L.BARK, hut, bevel=0.01)
    # mist layers
    mists = []
    for i, (y, z) in enumerate([(1.9, 0.55), (1.2, 0.35), (0.4, 0.22)]):
        m = L.box(f"Mist{i}", (0, y, z), (4.6, 0.06, 0.5), mist_m, bevel=0.2)
        mists.append(m)
    # moon + stars
    L.ellipsoid("Moon", (1.55, 3.4, 3.1), (0.34, 0.10, 0.34), L.MOON)
    for i in range(40):
        random.seed(400 + i)
        L.ellipsoid(f"Star{i}", (random.uniform(-3, 3), 3.5, random.uniform(1.8, 3.8)),
                    (0.016, 0.008, 0.016), L.MOON)
    # fireflies (animated)
    flies = []
    for i in range(16):
        random.seed(500 + i)
        f = L.ellipsoid(f"Fly{i}", (random.uniform(-2, 2), random.uniform(-1, 1.6),
                                    random.uniform(0.25, 1.5)), (0.011,) * 3, L.FIREFLY)
        flies.append((f, f.location.copy(), random.uniform(0, 6.28)))
    # damaged lantern on a stone, focal point right of path
    lant = L.empty("Lantern", (0.62, -0.28, 0.16))
    L.ico("LanternStone", (0.62, -0.28, 0.05), (0.30, 0.26, 0.11), wet, subdiv=2, jitter=0.05)
    L.cyl("LantBase", (0.62, -0.28, 0.20), 0.105, 0.045, metal, lant, verts=18)
    L.cyl("LantGlass", (0.62, -0.28, 0.335), 0.082, 0.23, glass, lant, verts=18)
    L.cyl("LantTop", (0.62, -0.28, 0.475), 0.11, 0.05, metal, lant, verts=18, r2=0.055)
    for i in range(4):
        a = i * math.pi / 2 + 0.4
        L.tube(f"LantBar{i}", [(0.62 + 0.095 * math.cos(a), -0.28 + 0.095 * math.sin(a), 0.21),
                               (0.62 + 0.095 * math.cos(a), -0.28 + 0.095 * math.sin(a), 0.46)],
               0.011, metal, lant, sides=6)
    L.torus("LantHandle", (0.62, -0.28, 0.545), 0.062, 0.011, metal, lant, rot=(R(90),0,0))
    flame = L.ellipsoid("Flame", (0.62, -0.28, 0.33), (0.030, 0.030, 0.055), glass, lant)
    # lights: blue key, rim, hut practical, lantern practical (animated)
    L.light_obj("KeyBlue", (-2.5, -2.0, 3.2), (0.45, 0.60, 1.0), 260, 2.5, (0, 0, 0.7))
    L.light_obj("RimMoon", (2.2, 2.5, 3.0), (0.65, 0.78, 1.0), 340, 2.0, (0, 0, 0.9))
    L.light_obj("HutLight", (-1.38, 0.95, 0.55), (1.0, 0.62, 0.28), 14, 0.5, (-1.2, 0, 0.3))
    lant_light = L.light_obj("LanternLight", (0.62, -0.28, 0.36), (1.0, 0.60, 0.25), 0.0, 0.35, (0, -1, 0.4))
    girl, fox = L.build_girl(), L.build_fox()
    # camera + target
    cam_data = bpy.data.cameras.new("Cam"); cam_data.lens = 42
    cam_data.dof.use_dof = True; cam_data.dof.aperture_fstop = 2.8
    cam = bpy.data.objects.new("Cam", cam_data); sc.collection.objects.link(cam); sc.camera = cam
    tgt = L.empty("CamTarget", (0, 0, 0.8))
    con = cam.constraints.new('TRACK_TO'); con.target = tgt
    con.track_axis = 'TRACK_NEGATIVE_Z'; con.up_axis = 'UP_Y'
    cam_data.dof.focus_object = tgt
    return dict(girl=girl, fox=fox, lant=lant, lant_light=lant_light, glass=glass,
                flame=flame, flies=flies, mists=mists, cam=cam, tgt=tgt)

def pose(S, t, profile):
    """Authored performance at time t. Stop profile quantizes to 12 poses/s
    with deterministic handmade jitter; smooth is continuous."""
    if profile == "stop":
        step = math.floor(t * 12) / 12.0
        rnd = random.Random(int(step * 12) * 7919)
        jit = (rnd.uniform(-0.004, 0.004), rnd.uniform(-0.003, 0.003))
        t = step
    else:
        jit = (0.0, 0.0)
    G, F = S["girl"], S["fox"]
    # beats: walk 0.8-4.2, notice 4.2-5.2, kneel/reach 5.2-7.2, lift 7.2-8.6,
    # glow 8.2-10, raise/hero 10-12
    walk = seg(t, 0.8, 4.2); kneel = seg(t, 5.2, 6.4) * (1 - seg(t, 7.4, 8.6))
    reach = seg(t, 5.8, 7.0); lift = seg(t, 7.2, 8.6); raise_ = seg(t, 10.0, 11.2)
    glow = seg(t, 8.2, 9.8)
    x = lerp(-1.45, 0.05, walk); y = lerp(-0.75, -0.30, walk)
    moving = 1.0 if 0.8 < t < 4.2 else 0.0
    ph = t * 5.2
    bob = abs(math.sin(ph)) * 0.035 * moving + math.sin(t * 1.7) * 0.006
    G["root"].location = (x + jit[0], y, bob - kneel * 0.30)
    G["root"].rotation_euler = (kneel * R(14), 0, R(lerp(38, 18, walk)) + jit[1] * 8)
    G["hips"].rotation_euler = (0, math.sin(ph) * R(4) * moving, math.sin(ph) * R(5) * moving)
    for side, sgn in (("L", 1), ("R", -1)):
        swing = math.sin(ph) * sgn * moving
        G[f"hip{side}"].rotation_euler = (swing * R(26) - kneel * R(52 if side == "R" else 18), 0, 0)
        G[f"knee{side}"].rotation_euler = (max(0.0, -swing) * R(30) * moving + kneel * R(78 if side == "R" else 30), 0, 0)
        arm = -swing * R(20) * moving
        if side == "R":  # reaching arm: shoulder/elbow to lantern, then raise
            arm = lerp(arm, R(-72), reach) ; arm = lerp(arm, R(-138), raise_)
            G[f"el{side}"].rotation_euler = (lerp(R(-14), R(-8), reach) - raise_ * R(6), 0, 0)
        else:
            G[f"el{side}"].rotation_euler = (R(-16) - abs(swing) * R(12) * moving, 0, 0)
        G[f"sh{side}"].rotation_euler = (arm, 0, R(6 if side == "L" else -6))
    # gaze first, head follows, body last
    gaze = seg(t, 4.2, 4.7); head_f = seg(t, 4.5, 5.2)
    G["head"].rotation_euler = (lerp(0, R(20), head_f) - raise_ * R(16),
                                lerp(0, R(-14), head_f), math.sin(t * 0.9) * R(2))
    for side in ("L", "R"):
        G[f"eye{side}"].location.x = ( -0.080 if side == "L" else 0.080) + gaze * 0.012
        blink = 1.0 if (t % 3.1) < 0.09 else 0.0
        G[f"lid{side}"].scale = (1, 1, 1 + blink * 1.6)
    wonder = seg(t, 8.6, 9.6)
    G["mouth"].scale = (1 + wonder * 0.35, 1, 1 + wonder * 0.8)
    G["scarf"].rotation_euler = (math.sin(t * 2.3) * R(4) + moving * R(5), 0, math.sin(t * 1.9 + 1) * R(5))
    # lantern: rests, gripped at 7.0, follows hand up, raised hero
    lx = lerp(0.62, x + 0.42, lift); ly = lerp(-0.28, y - 0.30, lift)
    lz = lerp(0.16, 0.72, lift); lz = lerp(lz, 1.28, raise_)
    lx = lerp(lx, x + 0.30, raise_)
    S["lant"].location = (lx, ly, lz - 0.16)
    S["lant"].rotation_euler = (math.sin(t * 2.0) * R(3) * lift, 0, math.sin(t * 1.6) * R(4) * lift)
    flick = 0.92 + 0.08 * math.sin(t * 23) * math.sin(t * 7.3)
    S["lant_light"].location = (lx, ly, lz + 0.20)
    S["lant_light"].data.energy = glow * 26 * flick
    bsdf = S["glass"].node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Strength"].default_value = 0.05 + glow * 3.4 * flick
    S["flame"].scale = tuple(0.4 + glow * 0.9 for _ in range(3))
    # fox trots in, sits, looks up at glow
    fx = lerp(-1.9, -0.55, seg(t, 1.2, 4.6)); fy = lerp(-1.05, -0.62, seg(t, 1.2, 4.6))
    trot = 1.0 if 1.2 < t < 4.6 else 0.0
    F["root"].location = (fx, fy, abs(math.sin(t * 7)) * 0.03 * trot)
    F["root"].rotation_euler = (0, 0, R(30))
    F["head"].rotation_euler = (-glow * R(18) + math.sin(t * 1.3) * R(3), 0, 0)
    F["tail"].rotation_euler = (0, 0, math.sin(t * (3 + glow * 5)) * R(14))
    for nm, sgn in (("FL", 1), ("BR", 1), ("FR", -1), ("BL", -1)):
        F[f"leg{nm}"].rotation_euler = (math.sin(t * 7) * sgn * R(22) * trot, 0, 0)
    for i, (f, base, p) in enumerate(S["flies"]):
        f.location = (base.x + math.sin(t * 0.7 + p) * 0.16,
                      base.y + math.cos(t * 0.55 + p) * 0.12,
                      base.z + math.sin(t * 1.1 + p * 2) * 0.07)
        s = 0.5 + glow * 0.6 + 0.3 * math.sin(t * 3 + p)
        f.scale = (s, s, s)
    for i, m in enumerate(S["mists"]):
        m.location.x = math.sin(t * 0.16 + i * 2.1) * 0.35
    # camera shots: wide -> track -> push close -> hero settle
    shots = [(0.0, (0.0, -5.6, 1.9), (0, 0.3, 0.85)),
             (4.2, (-0.4, -4.3, 1.55), (-0.1, -0.2, 0.8)),
             (7.2, (0.75, -3.1, 1.25), (0.35, -0.35, 0.62)),
             (9.6, (0.55, -2.55, 1.35), (0.30, -0.35, 0.95)),
             (12.0, (0.15, -3.4, 1.65), (0.18, -0.3, 1.0))]
    for (t0, c0, g0), (t1, c1, g1) in zip(shots, shots[1:]):
        if t0 <= t <= t1:
            f = smootherstep(clamp01((t - t0) / (t1 - t0)))
            S["cam"].location = lerp3(c0, c1, f); S["tgt"].location = lerp3(g0, g1, f)
            break
    else:
        S["cam"].location, S["tgt"].location = shots[-1][1], shots[-1][2]

def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(); ap.add_argument("--profile", default="smooth")
    ap.add_argument("--out", required=True); ap.add_argument("--res", default="540x960")
    ap.add_argument("--samples", type=int, default=2); ap.add_argument("--still", type=float); ap.add_argument("--limit", type=int); ap.add_argument("--denoise", type=int, default=1)
    a = ap.parse_args(argv)
    S = build_world(); sc = L.scene
    rx, ry = (int(v) for v in a.res.split("x"))
    sc.render.engine = 'CYCLES'; sc.cycles.samples = a.samples
    sc.cycles.use_denoising = bool(a.denoise); sc.render.use_persistent_data = True; sc.cycles.max_bounces = 2
    sc.cycles.diffuse_bounces = 1; sc.cycles.glossy_bounces = 1
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    sc.render.fps = FPS; sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'Medium High Contrast'; sc.view_settings.exposure = 0.35
    os.makedirs(a.out, exist_ok=True)
    if a.still is not None:
        pose(S, a.still, a.profile)
        sc.render.filepath = os.path.join(a.out, f"still_{a.profile}_{a.still}.png")
        bpy.ops.render.render(write_still=True); print("STILL_DONE"); return
    step = 2 if a.profile == "stop" else 1  # stop: 12 unique poses/s, duplicated on encode (on twos)
    n = int(DUR * FPS) // step
    if a.limit: n = min(n, a.limit)
    for i in range(n):
        pose(S, i * step / FPS, a.profile)
        sc.render.filepath = os.path.join(a.out, f"f{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        if i % 24 == 0: print(f"FRAME {i}/{n}", flush=True)
    print("RENDER_DONE", n)

if __name__ == "__main__":
    main()
