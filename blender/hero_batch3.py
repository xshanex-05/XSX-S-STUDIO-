"""XSX batch3 heroes: tick / kite / rooftop / face. 90f (3.0s) 450x800 Cycles simp 2spp OIDN.
Run: blender -b --python hero_batch3.py -- <tick|kite|rooftop|face|still-tick|...>
Fresh procedural sets (no noir blend dependency); character_v2 reused, recolored per story.
"""
import bpy, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_v2 import build_detective_v2
from mathutils import Vector

if __name__ != "__main__":
    raise ImportError(
        "hero_batch3.py is script-only: it builds/renders/saves at top "
        "level. Run: blender -b --python hero_batch3.py. Importing "
        "must never delete or mutate the scene.")

SHOT = sys.argv[sys.argv.index("--")+1] if "--" in sys.argv else "still-tick"
BASE = SHOT.replace("still-", "")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero3")
os.makedirs(OUT, exist_ok=True)
FRAMES = 75

def reset_scene():
    """Destructive scene reset; called once from the script entry."""
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete()


reset_scene()
scene = bpy.context.scene

def mat(name, color, rough=0.7, metal=0.0, emit=None, emit_s=0.0, sss=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    if "Metallic" in b.inputs: b.inputs["Metallic"].default_value = metal
    if emit and "Emission Color" in b.inputs:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_s
    if sss and "Subsurface Weight" in b.inputs:
        b.inputs["Subsurface Weight"].default_value = sss
    return m

def box(name, loc, dims, material, rot=(0,0,0), bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL'); mod.width = bevel; mod.segments = 2
    if material: o.data.materials.append(material)
    return o

def cyl(name, loc, radius, depth, material, rot=(0,0,0), verts=24):
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, location=loc, rotation=rot, vertices=verts)
    o = bpy.context.object; o.name = name
    if material: o.data.materials.append(material)
    return o

def torus(name, loc, major, minor, material, rot=(0,0,0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor,
        major_segments=36, minor_segments=10, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name
    if material: o.data.materials.append(material)
    return o

def sphere(name, loc, radii, material):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc, segments=20, ring_count=14)
    o = bpy.context.object; o.name = name; o.scale = radii
    if material: o.data.materials.append(material)
    for p in o.data.polygons: p.use_smooth = True
    return o

def light(name, loc, color, energy, size=1.5, typ='AREA', target=(0,0,1.0)):
    ld = bpy.data.lights.new(name, typ); ld.color = color; ld.energy = energy
    if typ == 'AREA': ld.size = size
    o = bpy.data.objects.new(name, ld); scene.collection.objects.link(o); o.location = loc
    d = Vector(target) - Vector(loc)
    o.rotation_euler = d.to_track_quat('-Z','Y').to_euler()
    return o

def world(color, strength=0.6):
    w = bpy.data.worlds.new("W"); scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*color, 1); bg.inputs["Strength"].default_value = strength

def cam_new(lens=42):
    cd = bpy.data.cameras.new("Cam"); cd.lens = lens
    cd.dof.use_dof = True; cd.dof.aperture_fstop = 3.2
    o = bpy.data.objects.new("Cam", cd); scene.collection.objects.link(o)
    scene.camera = o; return o

def look(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat('-Z','Y').to_euler()

def key(obj, f, loc=None, rot=None, scale=None):
    if loc is not None: obj.location = loc; obj.keyframe_insert("location", frame=f)
    if rot is not None: obj.rotation_euler = rot; obj.keyframe_insert("rotation_euler", frame=f)
    if scale is not None: obj.scale = scale; obj.keyframe_insert("scale", frame=f)

def cam_keys(cam, keys):
    for f, loc, tgt in keys:
        cam.location = loc; look(cam, tgt)
        cam.keyframe_insert("location", frame=f); cam.keyframe_insert("rotation_euler", frame=f)

def ease(t): return t*t*(3-2*t)
def clamp01(x): return max(0.0, min(1.0, x))

def character(coat, scarf, skin=(0.36,0.19,0.12), hat=True, envelope=False):
    M = {"coat": mat("C_coat", coat, 0.55), "scarf": mat("C_scarf", scarf, 0.85),
         "hat": mat("C_hat", (0.012,0.015,0.028), 0.6), "tie": mat("C_tie", (0.10,0.012,0.016), 0.6),
         "shirt": mat("C_shirt", (0.34,0.31,0.26), 0.8), "hair": mat("C_hair", (0.014,0.011,0.009), 0.45),
         "skin": mat("C_skin", skin, 0.55, sss=0.3),
         "eyeWhite": mat("C_eye", (0.34,0.32,0.30), 0.25)}
    parts = build_detective_v2(scene, M, lambda o: o)
    for o in parts["all_objects"]:
        if not envelope and o.name.startswith("V2_Envelope") or o.name == "V2_EnvSeal":
            o.hide_render = True
        if not hat and ("Hat" in o.name or "Scarf" in o.name):
            o.hide_render = True
    return parts

# ---------------------------------------------------------------- tick
def build_tick():
    world((0.05,0.03,0.015), 0.5)
    wall = mat("Wall", (0.035,0.022,0.014), 0.9); wood = mat("Wood", (0.06,0.033,0.016), 0.75)
    wood2 = mat("Wood2", (0.09,0.05,0.022), 0.7); brass = mat("Brass", (0.45,0.30,0.10), 0.32, metal=0.85)
    cream = mat("Cream", (0.42,0.36,0.26), 0.6)
    box("Floor", (0,0.6,-0.03), (7,6,0.06), wood)
    box("BackWall", (0,1.9,1.6), (7,0.15,3.4), wall)
    box("SideWall", (-2.2,0.4,1.6), (0.15,4.5,3.4), wall)
    # window glow left
    glow = mat("WinGlow", (0.5,0.36,0.18), 0.9, emit=(1.0,0.72,0.42), emit_s=2.2)
    box("Window", (-1.55,1.78,1.85), (1.0,0.06,1.5), glow)
    for i in range(3): box(f"WinBar{i}", (-1.55,1.74,1.35+i*0.5), (1.02,0.05,0.05), wood)
    box("WinBarV", (-1.55,1.74,1.85), (0.05,0.05,1.5), wood)
    # wall clocks + gears
    gears = []
    for i,(x,z,r) in enumerate([(0.95,2.25,0.30),(1.55,1.85,0.21),(-0.55,2.45,0.24),(0.25,2.62,0.17)]):
        cyl(f"Clock{i}", (x,1.80,z), r, 0.05, cream, rot=(math.radians(90),0,0))
        torus(f"ClockRim{i}", (x,1.77,z), r, 0.018, brass, rot=(math.radians(90),0,0))
        box(f"ClockHand{i}", (x,1.76,z+r*0.22), (0.018,0.02,r*0.5), mat("Dark",(0.02,0.015,0.01),0.6),
            rot=(0,math.radians(30*i),0))
    for i,(x,z,r) in enumerate([(-1.15,1.05,0.17),(1.35,2.55,0.14),(-0.15,2.15,0.11)]):
        g = torus(f"Gear{i}", (x,1.78,z), r, r*0.28, brass, rot=(math.radians(90),0,0))
        for k in range(8):
            a = k*math.pi/4
            t = box(f"Gear{i}T{k}", (x+math.cos(a)*r*1.12,1.78,z+math.sin(a)*r*1.12),
                    (r*0.34,0.04,r*0.34), brass, rot=(0,-a,0))
            t.parent = g
            t.matrix_parent_inverse = g.matrix_world.inverted()
        gears.append(g)
    # bench + tools
    box("BenchTop", (0,0.55,0.92), (2.6,1.0,0.08), wood2, bevel=0.015)
    for sx in (-1.15,1.15):
        for sy in (0.18,0.92): box("BenchLeg", (sx,sy,0.45), (0.09,0.09,0.9), wood)
    for i,(x,y) in enumerate([(-0.85,0.35),(-0.65,0.72),(0.88,0.4),(1.02,0.75)]):
        cyl(f"Jar{i}", (x,y,1.03), 0.055, 0.14, brass if i%2 else cream)
    box("Book", (0.72,0.78,0.985), (0.34,0.24,0.05), mat("Book",(0.16,0.03,0.03),0.8), rot=(0,0,0.4))
    # pocket watch hero foreground on bench
    watch = bpy.data.objects.new("Watch", None); scene.collection.objects.link(watch)
    watch.location = (-0.34,0.30,1.14); watch.rotation_euler = (math.radians(-16),0,math.radians(-8))
    face = cyl("WatchFace", (0,0,0), 0.21, 0.035, cream, rot=(math.radians(90),0,0), verts=36)
    rim = torus("WatchRim", (0,-0.012,0), 0.21, 0.022, brass, rot=(math.radians(90),0,0))
    crown = cyl("WatchCrown", (0,0,0.255), 0.035, 0.05, brass, verts=16)
    loop = torus("WatchLoop", (0,0,0.32), 0.045, 0.011, brass, rot=(math.radians(90),0,0))
    for o in (face,rim,crown,loop):
        o.parent = watch
    # hour ticks
    tickm = mat("TickM",(0.03,0.02,0.015),0.6)
    for k in range(12):
        a = k*math.pi/6
        t = box(f"Tick{k}", (math.sin(a)*0.165,-0.022,math.cos(a)*0.165), (0.012,0.008,0.045 if k%3==0 else 0.028), tickm, rot=(0,a,0))
        t.parent = watch
    hour = box("HourHand", (0.035,-0.026,0.045), (0.02,0.008,0.11), tickm, rot=(0,math.radians(-38),0)); hour.parent = watch
    minute = box("MinHand", (-0.02,-0.028,0.065), (0.014,0.008,0.155), tickm, rot=(0,math.radians(16),0)); minute.parent = watch
    sec_pivot = bpy.data.objects.new("SecPivot", None); scene.collection.objects.link(sec_pivot)
    sec_pivot.parent = watch; sec_pivot.location = (0,-0.032,0)
    sec = box("SecHand", (0,0,0.075), (0.007,0.006,0.17), mat("SecRed",(0.42,0.03,0.03),0.5)); sec.parent = sec_pivot
    cyl("WatchPin", (0,-0.034,0), 0.016, 0.012, brass, rot=(math.radians(90),0,0)).parent = watch
    # clockmaker behind bench
    p = character((0.07,0.045,0.03), (0.10,0.06,0.02), hat=False)
    root = p["root"]; root.location = (0.30,1.02,0); root.rotation_euler = (0,0,math.radians(-14))
    root.scale = (0.97,0.97,0.97)
    # visitor shoulder silhouette left foreground (second character, back to cam)
    p2 = character((0.02,0.05,0.09), (0.30,0.16,0.03), hat=False)
    r2 = p2["root"]; r2.location = (-0.95,-0.55,0); r2.rotation_euler = (0,0,math.radians(158))
    r2.scale = (0.94,0.94,0.94)
    light("Lamp", (-0.7,-0.6,2.3), (1.0,0.72,0.45), 300, 1.4, target=(0,0.5,1.0))
    light("WindowLight", (-1.9,0.9,2.0), (1.0,0.8,0.55), 220, 1.6, target=(0.3,0.6,1.1))
    light("Rim", (1.8,1.6,2.4), (1.0,0.62,0.35), 260, 1.2, target=(0.5,1.0,1.4))
    sphere("LampShade", (-0.7,-0.6,2.42), (0.16,0.16,0.10), mat("Shade",(0.3,0.16,0.05),0.5,emit=(1,0.65,0.3),emit_s=1.4))
    cam = cam_new(46); cam.data.dof.focus_object = watch
    # animation: watch second hand ticks (step each 15f), gears turn, maker lifts head, visitor leans
    for f in range(1, FRAMES+1, 3):
        t = (f-1)/(FRAMES-1)
        step = math.floor((f-1)/15)
        # tick settle: quick move in first 4 frames of each second
        frac = ((f-1) % 15)/15.0
        ang = -(step + ease(clamp01(frac*3.2))) * math.radians(30)
        key(sec_pivot, f, rot=(0,ang,0))
        for i,g in enumerate(gears):
            key(g, f, rot=(math.radians(90), 0, (1 if i%2==0 else -1)*t*math.radians(140)))
        lift = ease(clamp01((t-0.35)/0.45))
        key(p["head"], f, rot=(math.radians(20)*(1-lift)-math.radians(3)*lift, 0, math.radians(6)*(1-lift)))
        key(p["neck"], f, rot=(math.radians(6)*(1-lift),0,0))
        key(p["shoulder_R"], f, rot=(-0.35-0.18*lift+0.03*math.sin(t*math.pi*4),0,0))
        key(p["elbow_R"], f, rot=(-0.25*lift,0,0))
        key(p["chest"], f, rot=(math.radians(4)*(1-lift),0,0))
        key(root, f, loc=(0.30,1.02,0.008*math.sin(t*math.pi*3)), rot=(0,0,math.radians(-14)))
        lean = ease(clamp01((t-0.15)/0.5))
        key(r2, f, loc=(-0.95+0.06*lean,-0.55+0.10*lean,0.006*math.sin(t*math.pi*2)),
            rot=(0,0,math.radians(158)-math.radians(7)*lean))
        key(p2["head"], f, rot=(math.radians(10)-math.radians(6)*lean,0,math.radians(-8)*lean))
        key(watch, f, loc=(-0.34,0.30,1.14+0.004*math.sin(t*math.pi*6)),
            rot=(math.radians(-16)+math.radians(2)*math.sin(t*math.pi*2),0,math.radians(-8)))
    cam_keys(cam, [(1,(0.85,-2.75,1.50),(0.02,0.55,1.18)),
                   (45,(0.62,-2.42,1.46),(-0.04,0.50,1.16)),
                   (FRAMES,(0.38,-2.08,1.44),(-0.12,0.45,1.15))])
    return cam

# ---------------------------------------------------------------- kite / rooftop shared
def build_rooftop(wide=False):
    world((0.16,0.075,0.045), 0.8)
    conc = mat("Conc", (0.16,0.13,0.11), 0.92); conc2 = mat("Conc2", (0.20,0.16,0.13), 0.9)
    box("Roof", (0,1.5,-0.05), (10,9,0.1), conc)
    box("Parapet", (0,3.4,0.42), (10,0.28,0.85), conc2)
    box("ParapetCap", (0,3.4,0.88), (10,0.4,0.07), conc)
    box("ParapetL", (-3.2,0.8,0.42), (0.28,5.5,0.85), conc2)
    # skyline silhouettes
    city = mat("City", (0.07,0.06,0.09), 0.95)
    win = mat("CityWin", (0.4,0.26,0.10), 0.9, emit=(1.0,0.66,0.30), emit_s=1.6)
    import random; rng = random.Random(7)
    for i in range(16):
        x = -6.5 + i*0.85 + rng.uniform(-0.15,0.15); h = rng.uniform(1.2,3.6)
        box(f"Bld{i}", (x,6.2+rng.uniform(0,1.6),h/2-0.4), (rng.uniform(0.55,0.8),0.7,h), city)
        for k in range(4):
            if rng.random() < 0.75:
                box(f"BWin{i}_{k}", (x+rng.uniform(-0.2,0.2),5.82,rng.uniform(0.2,h-0.6)), (0.07,0.04,0.10), win)
    # water tank + vents + string lights
    cyl("Tank", (2.35,2.6,1.05), 0.55, 1.15, mat("Tank",(0.13,0.09,0.07),0.8), verts=18)
    cyl("TankRoof", (2.35,2.6,1.72), 0.02, 0.35, mat("TankR",(0.09,0.06,0.05),0.85), verts=18)
    box("Vent", (-2.3,2.2,0.35), (0.7,0.7,0.7), conc2)
    bulb = mat("Bulb",(0.5,0.32,0.12),0.6,emit=(1,0.62,0.25),emit_s=3.0)
    for i in range(9):
        x = -2.6 + i*0.65; z = 2.05 - 0.16*math.sin(i/8*math.pi)
        sphere(f"Bulb{i}", (x,2.95,z), (0.035,0.035,0.045), bulb)
    # sun disc
    sphere("Sun", (-3.1,7.5,2.9), (0.38,0.14,0.38), mat("SunM",(0.6,0.3,0.1),1,emit=(1,0.55,0.22),emit_s=4))
    # characters
    p = character((0.30,0.10,0.04), (0.45,0.28,0.05), hat=False)   # warm rust coat
    root = p["root"]
    p2 = character((0.02,0.10,0.14), (0.05,0.30,0.28), hat=False)  # teal
    r2 = p2["root"]; r2.scale = (0.93,0.93,0.93)
    # kite: diamond mesh + spars + tail
    kite = bpy.data.objects.new("Kite", None); scene.collection.objects.link(kite)
    km1 = mat("KiteRed",(0.42,0.05,0.05),0.65); km2 = mat("KiteGold",(0.48,0.30,0.06),0.65)
    def tri(name, pts, material):
        me = bpy.data.meshes.new(name); me.from_pydata(pts, [], [(0,1,2)]); me.update()
        o = bpy.data.objects.new(name, me); scene.collection.objects.link(o)
        o.data.materials.append(material); o.parent = kite; return o
    tri("KiteL", [(0,0,0.55),(-0.52,0,0.02),(0,0,-0.62)], km1)
    tri("KiteR", [(0,0,0.55),(0,0,-0.62),(0.52,0,0.02)], km2)
    box("KiteSparV", (0,-0.012,0), (0.018,0.018,1.2), mat("Spar",(0.05,0.035,0.02),0.7)).parent = kite
    box("KiteSparH", (0,-0.012,0.02), (1.06,0.018,0.018), mat("Spar2",(0.05,0.035,0.02),0.7)).parent = kite
    tail_bows = []
    for i in range(6):
        b = box(f"Tail{i}", (0,0,-0.72-i*0.17), (0.13,0.015,0.07), km1 if i%2 else km2, rot=(0,0,0.5 if i%2 else -0.5))
        b.parent = kite; tail_bows.append(b)
    # string: thin cylinder re-aimed per keyframe
    string = cyl("String", (0,0,1), 0.0045, 1.0, mat("StringM",(0.5,0.48,0.44),0.8), verts=6)
    # spool in main character hand area (parented to wrist_R)
    spool = cyl("Spool", (0.238,-0.24,0.99), 0.045, 0.09, mat("SpoolM",(0.25,0.14,0.06),0.7),
                rot=(0,math.radians(90),0), verts=14)
    spool.parent = p["wrist_R"]
    spool.matrix_parent_inverse = p["wrist_R"].matrix_world.inverted()
    light("SunLight", (-4.5,3.5,4.2), (1.0,0.62,0.34), 900, 3.0, target=(0,0.8,1.0))
    light("Fill", (2.6,-3.4,2.2), (0.55,0.65,0.95), 260, 2.5, target=(0,0.8,1.0))
    light("Rim", (1.5,4.2,3.0), (1.0,0.55,0.28), 650, 2.0, target=(0,0.8,1.2))
    cam = cam_new(40 if not wide else 34)
    cam.data.dof.focus_object = root
    for f in range(1, FRAMES+1, 3):
        t = (f-1)/(FRAMES-1)
        if not wide:
            # kite struggles low then catches wind and climbs; characters step back together
            climb = ease(clamp01((t-0.30)/0.55))
            kx = -0.55 + 1.15*climb + 0.14*math.sin(t*math.pi*5)*(1-climb*0.5)
            ky = 2.15 + 0.85*climb
            kz = 1.55 + 0.35*math.sin(t*math.pi*7)*(1-climb) + 1.85*climb
            key(kite, f, loc=(kx,ky,kz),
                rot=(math.radians(-14)+0.16*math.sin(t*math.pi*6), 0.22*math.sin(t*math.pi*4+1), 0.30*math.sin(t*math.pi*5)))
            step = ease(clamp01((t-0.25)/0.6)); ph = t*math.pi*6
            key(root, f, loc=(-0.38+0.30*step, 0.95-0.55*step, abs(math.sin(ph))*0.025*step),
                rot=(0,0,math.radians(142)-math.radians(18)*step))
            key(r2, f, loc=(0.48+0.26*step, 1.12-0.48*step, abs(math.sin(ph+1.4))*0.022*step),
                rot=(0,0,math.radians(150)-math.radians(16)*step))
            key(p["shoulder_R"], f, rot=(-0.55-0.65*climb+0.08*math.sin(t*math.pi*6),0,-0.25*climb))
            key(p["elbow_R"], f, rot=(-0.30+0.18*math.sin(t*math.pi*6),0,0))
            key(p["shoulder_L"], f, rot=(0.25*math.sin(ph),0,0.35*climb))
            key(p["head"], f, rot=(-math.radians(6)-math.radians(20)*climb,0,math.radians(8)*math.sin(t*math.pi*3)))
            key(p["hip_L"], f, rot=(math.sin(ph)*0.34*step,0,0))
            key(p["hip_R"], f, rot=(math.sin(ph+math.pi)*0.34*step,0,0))
            key(p["knee_L"], f, rot=(max(0,-math.cos(ph))*0.45*step,0,0))
            key(p["knee_R"], f, rot=(max(0,math.cos(ph))*0.45*step,0,0))
            key(p2["shoulder_L"], f, rot=(-0.4-0.55*climb,0,0.3*climb))
            key(p2["head"], f, rot=(-math.radians(4)-math.radians(18)*climb,0,0))
            key(p2["hip_L"], f, rot=(math.sin(ph+1.4)*0.30*step,0,0))
            key(p2["hip_R"], f, rot=(math.sin(ph+1.4+math.pi)*0.30*step,0,0))
            hand = Vector((-0.38+0.30*step+0.30, 0.95-0.55*step-0.28, 1.25+0.35*climb))
        else:
            # wide: kite high, characters run a few steps then stop looking up, camera pulls back/up
            kx = 0.85 + 0.35*math.sin(t*math.pi*3); ky = 3.1; kz = 3.55 + 0.30*math.sin(t*math.pi*4+0.8)
            key(kite, f, loc=(kx,ky,kz),
                rot=(math.radians(-16)+0.10*math.sin(t*math.pi*5), 0.16*math.sin(t*math.pi*3), 0.20*math.sin(t*math.pi*4)))
            run = ease(clamp01(t/0.45)); settle = ease(clamp01((t-0.55)/0.35))
            ph = t*math.pi*9
            amp = run*(1-settle)
            key(root, f, loc=(-0.55+0.75*run, 1.55-0.95*run, abs(math.sin(ph))*0.045*amp),
                rot=(math.radians(7)*amp,0,math.radians(148)-math.radians(14)*settle))
            key(r2, f, loc=(0.42+0.62*run, 1.72-0.88*run, abs(math.sin(ph+1.2))*0.04*amp),
                rot=(math.radians(6)*amp,0,math.radians(155)-math.radians(12)*settle))
            key(p["hip_L"], f, rot=(math.sin(ph)*0.55*amp,0,0))
            key(p["hip_R"], f, rot=(math.sin(ph+math.pi)*0.55*amp,0,0))
            key(p["knee_L"], f, rot=(max(0,-math.cos(ph))*0.7*amp,0,0))
            key(p["knee_R"], f, rot=(max(0,math.cos(ph))*0.7*amp,0,0))
            key(p["shoulder_R"], f, rot=(-1.15+0.10*math.sin(ph),0,-0.2))
            key(p["shoulder_L"], f, rot=(math.sin(ph+math.pi)*0.5*amp-0.25*settle,0,0.3*settle))
            key(p["head"], f, rot=(-math.radians(24)*settle-math.radians(5),0,0))
            key(p2["hip_L"], f, rot=(math.sin(ph+1.2)*0.5*amp,0,0))
            key(p2["hip_R"], f, rot=(math.sin(ph+1.2+math.pi)*0.5*amp,0,0))
            key(p2["shoulder_L"], f, rot=(-0.85*settle+math.sin(ph)*0.4*amp,0,0.35*settle))
            key(p2["head"], f, rot=(-math.radians(22)*settle-math.radians(4),0,0))
            hand = Vector((-0.55+0.75*run+0.32, 1.55-0.95*run-0.25, 1.55))
        for i,b in enumerate(tail_bows):
            key(b, f, rot=(0.25*math.sin(t*math.pi*7+i), 0, (0.5 if i%2 else -0.5)+0.35*math.sin(t*math.pi*6+i*0.9)))
        # aim string hand -> kite
        kp = Vector(kite.location); d = kp - hand; length = d.length
        string.location = (hand + kp) / 2
        string.rotation_euler = d.to_track_quat('Z','Y').to_euler()
        string.scale = (1,1,length)
        string.keyframe_insert("location", frame=f)
        string.keyframe_insert("rotation_euler", frame=f)
        string.keyframe_insert("scale", frame=f)
    if not wide:
        cam_keys(cam, [(1,(1.15,-2.65,1.25),(0.0,1.15,1.55)),
                       (45,(0.95,-2.85,1.45),(0.15,1.25,1.95)),
                       (FRAMES,(0.75,-3.05,1.70),(0.30,1.35,2.35))])
    else:
        cam_keys(cam, [(1,(0.9,-3.1,1.35),(0.0,1.5,1.7)),
                       (45,(0.55,-3.9,1.85),(0.15,1.6,2.05)),
                       (FRAMES,(0.15,-4.8,2.45),(0.25,1.7,2.45))])
    return cam

# ---------------------------------------------------------------- face
def build_face():
    world((0.008,0.012,0.025), 0.55)
    wall = mat("NWall",(0.025,0.03,0.045),0.9)
    box("BackWall", (0,1.05,1.5), (6,0.15,3.4), wall)
    box("Floor", (0,0,-0.03), (6,5,0.06), mat("NFloor",(0.02,0.022,0.03),0.35))
    # neon sign bars behind, offset from head
    neon = mat("Neon",(0.3,0.05,0.12),0.6,emit=(1,0.16,0.42),emit_s=3.2)
    neon2 = mat("Neon2",(0.03,0.15,0.25),0.6,emit=(0.15,0.65,1),emit_s=2.6)
    for i in range(4):
        box(f"NeonBar{i}", (0.66,0.95,2.05-i*0.20), (0.85-i*0.13,0.04,0.055), neon if i%2==0 else neon2)
    for i in range(3):
        box(f"NeonBarL{i}", (-0.78,0.95,1.10+i*0.22), (0.6,0.04,0.05), neon2)
    # window light stripes left
    stripe = mat("Stripe",(0.3,0.22,0.12),0.9,emit=(1,0.72,0.4),emit_s=1.1)
    for i in range(5):
        box(f"Stripe{i}", (-0.92+i*0.02,0.96,0.72+i*0.32), (0.42,0.03,0.13), stripe, rot=(0,0,math.radians(-7)))
    p = character((0.003,0.006,0.018), (0.16,0.008,0.012), hat=True, envelope=True)
    root = p["root"]; root.location = (0,0.35,0); root.rotation_euler = (0,0,math.radians(14))
    light("Key", (-1.5,-1.9,2.25), (1.0,0.80,0.62), 300, 1.1, target=(0,0.3,1.62))
    light("RimPink", (1.7,1.0,2.1), (1.0,0.22,0.48), 520, 1.0, target=(0,0.35,1.6))
    light("Fill", (1.4,-2.0,1.3), (0.45,0.65,1.0), 150, 1.6, target=(0,0.3,1.55))
    cam = cam_new(58); cam.data.dof.focus_object = p["head"]; cam.data.dof.aperture_fstop = 2.8
    for f in range(1, FRAMES+1, 3):
        t = (f-1)/(FRAMES-1)
        # acting: eyes/head turn from profile-ish to camera, anticipation dip, settle, breath
        turn = ease(clamp01((t-0.18)/0.52))
        dip = math.sin(clamp01((t-0.10)/0.22)*math.pi)*0.5
        key(p["head"], f, rot=(math.radians(9)*(1-turn)-math.radians(2)*turn+math.radians(2.5)*dip,
                               0, math.radians(-34)*(1-turn)+math.radians(3)*turn))
        key(p["neck"], f, rot=(math.radians(4)*(1-turn),0,math.radians(-10)*(1-turn)))
        key(p["chest"], f, rot=(math.radians(2.5)*(1-turn)+0.012*math.sin(t*math.pi*4),0,math.radians(-6)*(1-turn)))
        key(root, f, loc=(0,0.35,0.010*math.sin(t*math.pi*4)),
            rot=(0,0,math.radians(14)-math.radians(9)*turn))
        key(p["shoulder_R"], f, rot=(-0.10*turn+0.02*math.sin(t*math.pi*4),0,0))
        if p.get("scarf_tail"):
            key(p["scarf_tail"], f, rot=(0.14*math.sin(t*math.pi*5+1),0,0.08*math.sin(t*math.pi*3)))
    cam_keys(cam, [(1,(0.52,-1.18,1.66),(0.0,0.32,1.60)),
                   (45,(0.38,-1.02,1.64),(0.0,0.32,1.60)),
                   (FRAMES,(0.24,-0.88,1.63),(0.0,0.32,1.60))])
    return cam

BUILDERS = {"tick": build_tick, "kite": lambda: build_rooftop(False),
            "rooftop": lambda: build_rooftop(True), "face": build_face}
if BASE not in BUILDERS: raise SystemExit("unknown shot " + SHOT)
cam = BUILDERS[BASE]()

scene.frame_start, scene.frame_end = 1, FRAMES
scene.render.fps = 30
r = scene.render; r.engine = 'CYCLES'; cy = scene.cycles
cy.device = 'CPU'; cy.samples = 2; cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.06; cy.adaptive_min_samples = 2
cy.use_denoising = True; cy.denoiser = 'OPENIMAGEDENOISE'
cy.max_bounces = 2; cy.diffuse_bounces = 1; cy.glossy_bounces = 2
cy.transparent_max_bounces = 1; cy.transmission_bounces = 0; cy.volume_bounces = 0
cy.use_fast_gi = True; cy.ao_bounces = 1; cy.blur_glossy = 2.0
cy.sample_clamp_indirect = 1.5; cy.caustics_reflective = False; cy.caustics_refractive = False
r.resolution_x, r.resolution_y = 405, 720
r.resolution_percentage = 100; r.use_persistent_data = True
r.image_settings.file_format = 'PNG'
scene.view_settings.view_transform = 'AgX'
try: scene.view_settings.look = 'Medium High Contrast'
except Exception: pass
scene.view_settings.exposure = -0.25 if BASE in ("kite","rooftop") else -0.5

if SHOT.startswith("still-"):
    scene.frame_set(62)
    r.filepath = os.path.join(OUT, f"hero3-{BASE}-still.png")
    bpy.ops.render.render(write_still=True)
    print("HERO3 STILL", r.filepath)
else:
    d = os.path.join(OUT, BASE); os.makedirs(d, exist_ok=True)
    r.filepath = os.path.join(d, "f_")
    bpy.ops.render.render(animation=True)
    print("HERO3 ANIM DONE", BASE)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, f"hero3-{BASE}.blend"))
