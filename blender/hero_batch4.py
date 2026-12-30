"""XSX batch4 hero: front three-quarter kite acting, gradient dusk sky.
120 frames / 4.0s, 405x720 Cycles simp 2spp OIDN (same render recipe as
batch3, longer take so it does not loop inside a 6s short).
Character: character_v3 (face asset pass). Continuing work, not finished.
Run: blender -b --python hero_batch4.py -- <kite4|still-kite4>
"""
import bpy, math, os, sys, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_v3 import build_detective_v3
from mathutils import Vector

if __name__ != "__main__":
    raise ImportError(
        "hero_batch4.py is script-only: it builds/renders/saves at top "
        "level. Run: blender -b --python hero_batch4.py. Importing "
        "must never delete or mutate the scene.")

SHOT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "still-kite4"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero4")
os.makedirs(OUT, exist_ok=True)
FRAMES = 120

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


def box(name, loc, dims, material, rot=(0, 0, 0), bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL'); mod.width = bevel; mod.segments = 2
    if material: o.data.materials.append(material)
    return o


def cyl(name, loc, radius, depth, material, rot=(0, 0, 0), verts=24):
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, location=loc,
                                        rotation=rot, vertices=verts)
    o = bpy.context.object; o.name = name
    if material: o.data.materials.append(material)
    return o


def sphere(name, loc, radii, material):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc, segments=20, ring_count=14)
    o = bpy.context.object; o.name = name; o.scale = radii
    if material: o.data.materials.append(material)
    for p in o.data.polygons: p.use_smooth = True
    return o


def light(name, loc, color, energy, size=1.5, target=(0, 0, 1.0)):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.color, ld.energy, ld.size = color, energy, size
    o = bpy.data.objects.new(name, ld); scene.collection.objects.link(o); o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return o


def sky_gradient():
    """Graded dusk sky. World stays dim warm for ambient light; the
    visible gradient is a backdrop plane behind the skyline (world
    Normal-Z mapping rendered flat amber in the first still pass).
    Amber horizon -> rose -> dusky violet -> indigo top."""
    w = bpy.data.worlds.new("DuskSky"); scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    # indigo to match backdrop top, so the plane edge never shows
    bg.inputs["Color"].default_value = (0.030, 0.040, 0.095, 1)
    bg.inputs["Strength"].default_value = 0.85
    m = bpy.data.materials.new("SkyGrad"); m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    out = nt.nodes["Material Output"]
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -0.35
    mr.inputs["From Max"].default_value = 0.28
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    stops = [(0.00, (0.55, 0.20, 0.045, 1)),   # amber horizon
             (0.34, (0.30, 0.095, 0.085, 1)),  # rose
             (0.66, (0.095, 0.055, 0.13, 1)),  # dusky violet
             (1.00, (0.016, 0.026, 0.070, 1))]  # indigo top
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = stops[0]
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = stops[-1]
    for pos, col in stops[1:-1]:
        e = ramp.color_ramp.elements.new(pos); e.color = col
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 13.5, 5.5),
                                     rotation=(math.radians(90), 0, 0))
    sky = bpy.context.object; sky.name = "SkyBackdrop"
    sky.scale = (19, 13, 1)
    sky.data.materials.append(m)


def key(obj, f, loc=None, rot=None, scale=None):
    if loc is not None: obj.location = loc; obj.keyframe_insert("location", frame=f)
    if rot is not None: obj.rotation_euler = rot; obj.keyframe_insert("rotation_euler", frame=f)
    if scale is not None: obj.scale = scale; obj.keyframe_insert("scale", frame=f)


def ease(t): return t * t * (3 - 2 * t)
def clamp01(x): return max(0.0, min(1.0, x))


def character(coat, scarf, skin=(0.36, 0.19, 0.12)):
    M = {"coat": mat("C_coat", coat, 0.55), "scarf": mat("C_scarf", scarf, 0.85),
         "hat": mat("C_hat", (0.012, 0.015, 0.028), 0.6),
         "tie": mat("C_tie", (0.10, 0.012, 0.016), 0.6),
         "shirt": mat("C_shirt", (0.34, 0.31, 0.26), 0.8),
         "hair": mat("C_hair", (0.014, 0.011, 0.009), 0.45),
         "skin": mat("C_skin", skin, 0.55, sss=0.3)}
    parts = build_detective_v3(scene, M, lambda o: o)
    for o in parts["all_objects"]:
        if "Envelope" in o.name or "EnvSeal" in o.name or "Hat" in o.name:
            o.hide_render = True
    return parts


# ------------------------------------------------------------------ set
sky_gradient()
conc = mat("Conc", (0.15, 0.12, 0.105), 0.92)
conc2 = mat("Conc2", (0.19, 0.15, 0.125), 0.9)
box("Roof", (0, 1.5, -0.05), (10, 9, 0.1), conc)
box("Parapet", (0, 3.4, 0.42), (10, 0.28, 0.85), conc2)
box("ParapetCap", (0, 3.4, 0.88), (10, 0.4, 0.07), conc)
box("ParapetL", (-3.2, 0.8, 0.42), (0.28, 5.5, 0.85), conc2)
box("ParapetR", (3.2, 0.8, 0.42), (0.28, 5.5, 0.85), conc2)

city = mat("City", (0.055, 0.045, 0.075), 0.95)
win = mat("CityWin", (0.4, 0.26, 0.10), 0.9, emit=(1.0, 0.66, 0.30), emit_s=1.6)
rng = random.Random(7)
for i in range(16):
    x = -6.5 + i * 0.85 + rng.uniform(-0.15, 0.15); h = rng.uniform(1.2, 3.6)
    box(f"Bld{i}", (x, 6.2 + rng.uniform(0, 1.6), h / 2 - 0.4),
        (rng.uniform(0.55, 0.8), 0.7, h), city)
    for k in range(4):
        if rng.random() < 0.75:
            box(f"BWin{i}_{k}", (x + rng.uniform(-0.2, 0.2), 5.82,
                                 rng.uniform(0.2, h - 0.6)), (0.07, 0.04, 0.10), win)
cyl("Tank", (2.35, 2.6, 1.05), 0.55, 1.15, mat("Tank", (0.12, 0.085, 0.065), 0.8), verts=18)
box("Vent", (-2.3, 2.2, 0.35), (0.7, 0.7, 0.7), conc2)
bulb = mat("Bulb", (0.5, 0.32, 0.12), 0.6, emit=(1, 0.62, 0.25), emit_s=3.0)
for i in range(9):
    x = -2.6 + i * 0.65; z = 2.38 - 0.16 * math.sin(i / 8 * math.pi)
    sphere(f"Bulb{i}", (x, 2.95, z), (0.028, 0.028, 0.036), bulb)
# sun low on the horizon, smaller than batch3 so it reads as sun-in-haze
sphere("Sun", (-3.4, 8.5, 1.55), (0.34, 0.12, 0.34),
       mat("SunM", (0.6, 0.3, 0.1), 1, emit=(1, 0.52, 0.20), emit_s=3.2))
# dusk clouds: soft rose, lit from below by the horizon (first pass
# read as dark pancakes -- lighter, thicker, higher, smaller)
cloud_m = mat("Cloud", (0.09, 0.045, 0.085), 1.0, emit=(0.15, 0.055, 0.09), emit_s=0.4)
cloud_m2 = mat("CloudWarm", (0.13, 0.055, 0.075), 1.0, emit=(0.22, 0.08, 0.07), emit_s=0.4)
clouds = []
for i, (x, y, z, sx) in enumerate([(-2.9, 10.5, 4.3, 1.7), (1.8, 11.5, 5.1, 2.1),
                                   (4.0, 10.0, 3.9, 1.3), (-0.7, 12.0, 5.9, 2.5),
                                   (-4.6, 11.0, 5.3, 1.5)]):
    c = sphere(f"Cloud{i}", (x, y, z), (sx, 0.35, 0.34), cloud_m if i % 2 else cloud_m2)
    sphere(f"Cloud{i}b", (x + sx * 0.42, y, z + 0.20), (sx * 0.55, 0.3, 0.28),
           cloud_m if i % 2 else cloud_m2)
    sphere(f"Cloud{i}c", (x - sx * 0.45, y, z + 0.10), (sx * 0.45, 0.3, 0.24),
           cloud_m if i % 2 else cloud_m2)
    clouds.append(c)

# ------------------------------------------------------------- characters
# front three-quarter: faces toward camera, heads up at the kite
p = character((0.15, 0.045, 0.022), (0.38, 0.22, 0.04))  # rust, darker than b3
root = p["root"]
p2 = character((0.014, 0.065, 0.095), (0.04, 0.24, 0.22))  # teal
r2 = p2["root"]; r2.scale = (0.93, 0.93, 0.93)

kite = bpy.data.objects.new("Kite", None); scene.collection.objects.link(kite)
km1 = mat("KiteRed", (0.42, 0.05, 0.05), 0.65)
km2 = mat("KiteGold", (0.48, 0.30, 0.06), 0.65)
def tri(name, pts, material):
    me = bpy.data.meshes.new(name); me.from_pydata(pts, [], [(0, 1, 2)]); me.update()
    o = bpy.data.objects.new(name, me); scene.collection.objects.link(o)
    o.data.materials.append(material); o.parent = kite; return o
tri("KiteL", [(0, 0, 0.55), (-0.52, 0, 0.02), (0, 0, -0.62)], km1)
tri("KiteR", [(0, 0, 0.55), (0, 0, -0.62), (0.52, 0, 0.02)], km2)
box("KiteSparV", (0, -0.012, 0), (0.018, 0.018, 1.2),
    mat("Spar", (0.05, 0.035, 0.02), 0.7)).parent = kite
box("KiteSparH", (0, -0.012, 0.02), (1.06, 0.018, 0.018),
    mat("Spar2", (0.05, 0.035, 0.02), 0.7)).parent = kite
tail_bows = []
for i in range(6):
    b = box(f"Tail{i}", (0, 0, -0.70 - i * 0.15), (0.16, 0.015, 0.09),
            km1 if i % 2 else km2, rot=(0, 0, 0.5 if i % 2 else -0.5))
    b.parent = kite; tail_bows.append(b)
string = cyl("String", (0, 0, 1), 0.0045, 1.0,
             mat("StringM", (0.5, 0.48, 0.44), 0.8), verts=6)
spool = cyl("Spool", (0.238, -0.24, 0.99), 0.045, 0.09,
            mat("SpoolM", (0.25, 0.14, 0.06), 0.7), rot=(0, math.radians(90), 0), verts=14)
spool.parent = p["wrist_R"]
spool.matrix_parent_inverse = p["wrist_R"].matrix_world.inverted()

light("SunLight", (-4.5, 3.5, 3.4), (1.0, 0.60, 0.32), 850, 3.0, target=(0, 0.8, 1.0))
light("FaceKey", (-1.6, -2.6, 2.3), (1.0, 0.74, 0.52), 340, 1.6, target=(0, 0.6, 1.45))
light("Fill", (2.6, -3.4, 2.0), (0.50, 0.60, 0.95), 220, 2.5, target=(0, 0.8, 1.0))
light("Rim", (1.5, 4.2, 3.0), (1.0, 0.52, 0.26), 600, 2.0, target=(0, 0.8, 1.2))

cd = bpy.data.cameras.new("Cam"); cd.lens = 40
cd.dof.use_dof = True; cd.dof.aperture_fstop = 3.2; cd.dof.focus_object = root
cam = bpy.data.objects.new("Cam", cd); scene.collection.objects.link(cam)
scene.camera = cam

# ------------------------------------------------------------- animation
# beats: 0-1s tense, kite low behind-left, both watch it (faces to cam)
#        1-2.6s kite catches wind, climbs right; main steps in, arm up
#        2.6-4s kite high, partner small hop + hands up, settle, breath
for f in range(1, FRAMES + 1, 3):
    t = (f - 1) / (FRAMES - 1)
    climb = ease(clamp01((t - 0.22) / 0.55))
    kx = -0.85 + 1.55 * climb + 0.16 * math.sin(t * math.pi * 6) * (1 - climb * 0.45)
    ky = 2.7 + 0.55 * climb
    kz = 2.45 + 0.22 * math.sin(t * math.pi * 8) * (1 - climb) + 1.55 * climb
    key(kite, f, loc=(kx, ky, kz),
        rot=(math.radians(-14) + 0.15 * math.sin(t * math.pi * 6),
             0.20 * math.sin(t * math.pi * 4 + 1),
             0.28 * math.sin(t * math.pi * 5)))
    for i, b in enumerate(tail_bows):
        key(b, f, rot=(0.25 * math.sin(t * math.pi * 7 + i), 0,
                       (0.5 if i % 2 else -0.5) + 0.35 * math.sin(t * math.pi * 6 + i * 0.9)))
    # main: front 3/4, one step toward camera as kite climbs
    step = ease(clamp01((t - 0.30) / 0.35))
    hop2 = math.sin(clamp01((t - 0.62) / 0.16) * math.pi)  # partner hop
    key(root, f, loc=(-0.44 + 0.10 * step, 0.62 - 0.34 * step,
                      0.012 * math.sin(t * math.pi * 5) + 0.02 * math.sin(step * math.pi)),
        rot=(0, 0, math.radians(26) - math.radians(10) * climb))
    key(p["head"], f, rot=(-math.radians(13) - math.radians(13) * climb
                           + math.radians(2) * math.sin(t * math.pi * 4),
                           0, math.radians(-16) + math.radians(30) * climb))
    key(p["neck"], f, rot=(-math.radians(5) * climb, 0, math.radians(8) * climb))
    key(p["chest"], f, rot=(-math.radians(3) * climb + 0.010 * math.sin(t * math.pi * 5),
                            0, math.radians(-4) * climb))
    key(p["shoulder_R"], f, rot=(-0.75 - 0.75 * climb + 0.07 * math.sin(t * math.pi * 6),
                                 0, -0.30 * climb))
    key(p["elbow_R"], f, rot=(-0.35 + 0.22 * math.sin(t * math.pi * 6 + 0.6), 0, 0))
    key(p["shoulder_L"], f, rot=(0.18 * math.sin(t * math.pi * 5), 0, 0.38 * climb))
    key(p["hip_L"], f, rot=(math.sin(step * math.pi) * 0.42, 0, 0))
    key(p["hip_R"], f, rot=(-math.sin(step * math.pi) * 0.30, 0, 0))
    key(p["knee_L"], f, rot=(math.sin(step * math.pi) * 0.5, 0, 0))
    if p.get("scarf_tail"):
        key(p["scarf_tail"], f, rot=(0.16 * math.sin(t * math.pi * 6 + 1), 0,
                                     0.10 * math.sin(t * math.pi * 4)))
    # partner: front 3/4 other side, shields eyes then hands up + hop
    key(r2, f, loc=(0.50 - 0.06 * climb, 0.88 - 0.22 * climb, 0.055 * hop2),
        rot=(0, 0, math.radians(-20) + math.radians(9) * climb))
    key(p2["head"], f, rot=(-math.radians(11) - math.radians(15) * climb,
                            0, math.radians(13) - math.radians(24) * climb))
    key(p2["shoulder_L"], f, rot=(-0.35 - 0.65 * climb, 0, 0.40 * climb))
    key(p2["elbow_L"], f, rot=(-0.55 + 0.30 * climb, 0, 0))
    key(p2["shoulder_R"], f, rot=(-0.25 - 1.05 * hop2 - 0.35 * climb, 0, -0.3 * hop2))
    key(p2["hip_L"], f, rot=(0.35 * hop2, 0, 0))
    key(p2["hip_R"], f, rot=(0.28 * hop2, 0, 0))
    key(p2["knee_L"], f, rot=(0.45 * hop2, 0, 0))
    key(p2["knee_R"], f, rot=(0.40 * hop2, 0, 0))
    if p2.get("scarf_tail"):
        key(p2["scarf_tail"], f, rot=(0.15 * math.sin(t * math.pi * 6 + 2.2), 0,
                                      0.09 * math.sin(t * math.pi * 4 + 1)))
    # string: main raised hand -> kite (approx hand world pos)
    hand = Vector((-0.44 + 0.10 * step + 0.24, 0.62 - 0.34 * step - 0.34,
                   1.52 + 0.34 * climb))
    kp = Vector((kx, ky, kz)); d = kp - hand
    string.location = (hand + kp) / 2
    string.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    string.scale = (1, 1, d.length)
    string.keyframe_insert("location", frame=f)
    string.keyframe_insert("rotation_euler", frame=f)
    string.keyframe_insert("scale", frame=f)

# cloud drift (separate pass so base positions are the authored ones)
cloud_base = [(-2.9, 10.5, 4.3), (1.8, 11.5, 5.1), (4.0, 10.0, 3.9),
              (-0.7, 12.0, 5.9), (-4.6, 11.0, 5.3)]
for i, c in enumerate(clouds):
    bx, by, bz = cloud_base[i]
    key(c, 1, loc=(bx, by, bz))
    key(c, FRAMES, loc=(bx + 0.55 + 0.12 * i, by, bz))

for f, loc, tgt in [(1, (0.30, -3.05, 1.12), (-0.05, 0.85, 1.72)),
                    (60, (0.05, -2.90, 1.28), (0.0, 0.95, 1.95)),
                    (FRAMES, (-0.22, -2.72, 1.42), (0.05, 1.05, 2.12))]:
    cam.location = loc
    cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)

# ------------------------------------------------------------- render
scene.frame_start, scene.frame_end = 1, FRAMES
scene.render.fps = 30
r = scene.render; r.engine = 'CYCLES'; cy = scene.cycles
cy.device = 'CPU'; cy.samples = 2; cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.06; cy.adaptive_min_samples = 2
cy.use_denoising = True; cy.denoiser = 'OPENIMAGEDENOISE'
cy.max_bounces = 2; cy.diffuse_bounces = 1; cy.glossy_bounces = 2
cy.transparent_max_bounces = 1; cy.transmission_bounces = 0; cy.volume_bounces = 0
cy.use_fast_gi = True; cy.ao_bounces = 1; cy.blur_glossy = 2.0
cy.sample_clamp_indirect = 1.5
cy.caustics_reflective = False; cy.caustics_refractive = False
r.resolution_x, r.resolution_y = 405, 720
r.resolution_percentage = 100; r.use_persistent_data = True
r.image_settings.file_format = 'PNG'
scene.view_settings.view_transform = 'AgX'
try:
    scene.view_settings.look = 'Medium High Contrast'
except Exception:
    pass
scene.view_settings.exposure = -0.25

if SHOT.startswith("still-"):
    for fr, tag in ((30, "a"), (90, "b"), (FRAMES, "c")):
        scene.frame_set(fr)
        r.filepath = os.path.join(OUT, f"hero4-kite-still-{tag}.png")
        bpy.ops.render.render(write_still=True)
        print("HERO4 STILL", r.filepath, flush=True)
else:
    d = os.path.join(OUT, "kite4"); os.makedirs(d, exist_ok=True)
    r.filepath = os.path.join(d, "f_")
    bpy.ops.render.render(animation=True)
    print("HERO4 ANIM DONE")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "hero4-kite.blend"))
