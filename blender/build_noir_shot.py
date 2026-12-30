"""XSX Studio Blender pipeline proof: rainy noir alley cinematic shot.
Run: blender -b --python build_noir_shot.py -- [still|anim|both]
Builds everything procedurally (no external assets), saves .blend,
renders Cycles still 1080x1920 and/or 4s animation 720x1280.
"""
import bpy, math, random, sys, os
from mathutils import Vector

if __name__ != "__main__":
    raise ImportError(
        "build_noir_shot.py is script-only: it builds/renders/saves at "
        "top level. Run: blender -b --python build_noir_shot.py. "
        "Importing must never delete or mutate the scene.")

random.seed(7)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
os.makedirs(OUT, exist_ok=True)
MODE = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "both"

# ---------- reset ----------
def reset_scene():
    """Destructive scene reset; called once from the script entry."""
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    bpy.ops.outliner.orphans_purge(do_recursive=True)


reset_scene()
scene = bpy.context.scene

# ---------- helpers ----------
def mat(name, color, rough=0.6, metal=0.0, emit=None, emit_str=0.0,
        sheen=0.0, sss=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    def setin(k, v):
        if k in bsdf.inputs:
            bsdf.inputs[k].default_value = v
    setin("Base Color", (*color, 1))
    setin("Roughness", rough)
    setin("Metallic", metal)
    setin("Alpha", alpha)
    if sheen:
        setin("Sheen Weight", sheen)
        setin("Sheen Color", (*color, 1))
        setin("Sheen Roughness", 0.5)
    if sss:
        setin("Subsurface Weight", sss)
        setin("Subsurface Radius", (0.6, 0.25, 0.15))
    if emit:
        setin("Emission Color", (*emit, 1))
        setin("Emission Strength", emit_str)
    if alpha < 0.2:
        nt = m.node_tree
        out = nt.nodes["Material Output"]
        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = alpha * 6
        nt.links.new(transp.outputs[0], mix.inputs[1])
        nt.links.new(bsdf.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    elif alpha < 1:
        try:
            m.surface_render_method = 'DITHERED'
        except Exception:
            pass
    return m

def brick_mat(name, c1, c2, mortar):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.6, 1.6, 1.6)
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.inputs["Color1"].default_value = (*c1, 1)
    brick.inputs["Color2"].default_value = (*c2, 1)
    brick.inputs["Mortar"].default_value = (*mortar, 1)
    brick.inputs["Scale"].default_value = 3.0
    brick.inputs["Mortar Size"].default_value = 0.012
    brick.inputs["Brick Width"].default_value = 0.42
    brick.inputs["Row Height"].default_value = 0.14
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.0
    noise.inputs["Detail"].default_value = 4.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.45, 0.45, 0.45, 1)
    ramp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m

def wet_ground_mat():
    m = bpy.data.materials.new("WetAsphalt"); m.use_nodes = True
    nt = m.node_tree; bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (0.35, 0.35, 0.35)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.75
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = (0.03, 0.03, 0.03, 1)   # puddle mirror
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = (0.38, 0.38, 0.38, 1)   # damp asphalt
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.5
    bump.inputs["Distance"].default_value = 0.015
    bsdf.inputs["Base Color"].default_value = (0.012, 0.014, 0.02, 1)
    nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m

def box(name, loc, scale, material=None, bevel=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL')
        mod.width = bevel; mod.segments = 2
    if material:
        o.data.materials.append(material)
    return o

def cyl(name, loc, radius, depth, material=None, rot=(0, 0, 0), verts=24):
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth,
                                        location=loc, rotation=rot,
                                        vertices=verts)
    o = bpy.context.object; o.name = name
    if material:
        o.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return o

def sphere(name, loc, scale, material=None):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc,
                                         segments=32, ring_count=24)
    o = bpy.context.object; o.name = name; o.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    if material:
        o.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return o

def cone(name, loc, r1, r2, depth, material=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cone_add(radius1=r1, radius2=r2, depth=depth,
                                    location=loc, rotation=rot, vertices=32)
    o = bpy.context.object; o.name = name
    if material:
        o.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return o

def limb(name, p1, p2, r1, material):
    """Tapered cylinder between two points."""
    p1, p2 = Vector(p1), Vector(p2)
    mid = (p1 + p2) / 2
    d = p2 - p1
    o = cone(name, mid, r1, r1 * 0.72, d.length, material)
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    return o

def light(name, typ, loc, color, energy, rot=(0, 0, 0), size=1.0):
    ld = bpy.data.lights.new(name, typ)
    ld.color = color; ld.energy = energy
    if typ == 'AREA':
        ld.size = size
    if typ == 'SPOT':
        ld.spot_size = math.radians(55); ld.spot_blend = 0.6
        ld.shadow_soft_size = 0.25
    o = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(o)
    o.location = loc; o.rotation_euler = rot
    return o

# ---------- materials ----------
M = {
    "brickL": brick_mat("BrickL", (0.055, 0.045, 0.06), (0.035, 0.03, 0.045), (0.02, 0.02, 0.025)),
    "brickR": brick_mat("BrickR", (0.07, 0.05, 0.045), (0.045, 0.035, 0.035), (0.025, 0.022, 0.02)),
    "brickFar": brick_mat("BrickFar", (0.04, 0.045, 0.065), (0.03, 0.035, 0.05), (0.018, 0.02, 0.028)),
    "ground": wet_ground_mat(),
    "metal": mat("DarkMetal", (0.03, 0.035, 0.045), rough=0.42, metal=0.85),
    "rust": mat("Rust", (0.09, 0.045, 0.03), rough=0.8, metal=0.3),
    "coat": mat("Coat", (0.005, 0.009, 0.022), rough=0.5, sheen=0.6),
    "trouser": mat("Trouser", (0.02, 0.022, 0.03), rough=0.75, sheen=0.3),
    "skin": mat("Skin", (0.34, 0.19, 0.125), rough=0.55, sss=0.35),
    "hair": mat("Hair", (0.015, 0.012, 0.01), rough=0.45, sheen=0.5),
    "hat": mat("Hat", (0.03, 0.035, 0.05), rough=0.6, sheen=0.4),
    "scarf": mat("Scarf", (0.45, 0.02, 0.025), rough=0.85, sheen=0.9),
    "shirt": mat("Shirt", (0.16, 0.14, 0.11), rough=0.8),
    "shoe": mat("Shoe", (0.02, 0.015, 0.012), rough=0.3),
    "paper": mat("Envelope", (0.45, 0.39, 0.29), rough=0.85),
    "seal": mat("Seal", (0.35, 0.02, 0.02), rough=0.35),
    "winWarm": mat("WinWarm", (0.1, 0.06, 0.02), rough=0.4, emit=(1.0, 0.48, 0.16), emit_str=1.1),
    "winCool": mat("WinCool", (0.02, 0.05, 0.08), rough=0.4, emit=(0.4, 0.65, 1.0), emit_str=0.9),
    "winDark": mat("WinDark", (0.008, 0.012, 0.02), rough=0.12, metal=0.4),
    "neonCyan": mat("NeonCyan", (0, 0, 0), emit=(0.1, 0.85, 1.0), emit_str=14),
    "neonAmber": mat("NeonAmber", (0, 0, 0), emit=(1.0, 0.5, 0.12), emit_str=10),
    "neonRed": mat("NeonRed", (0, 0, 0), emit=(1.0, 0.08, 0.1), emit_str=9),
    "lampBulb": mat("LampBulb", (0.2, 0.12, 0.04), emit=(1.0, 0.62, 0.28), emit_str=18),
    "rain": mat("Rain", (0.5, 0.65, 0.85), rough=0.1, emit=(0.4, 0.55, 0.85), emit_str=0.7, alpha=0.45),
    "coneGlow": mat("ConeGlow", (0.4, 0.25, 0.1), emit=(1.0, 0.6, 0.28), emit_str=0.22, alpha=0.028),
    "crate": mat("Crate", (0.09, 0.06, 0.035), rough=0.85),
    "barrel": mat("Barrel", (0.03, 0.06, 0.07), rough=0.5, metal=0.6),
}

# ---------- world ----------
world = bpy.data.worlds.new("Night") if not scene.world else scene.world
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.008, 0.014, 0.03, 1)
bg.inputs["Strength"].default_value = 0.22

# ---------- ground / alley ----------
ground = box("Ground", (0, 4, -0.05), (7, 16, 0.05), M["ground"])
# drain grate + puddle discs (extra mirror)
for i in range(5):
    box(f"Grate{i}", (-1.5 + i * 0.16, -1.2, 0.012), (0.05, 0.5, 0.012), M["metal"])

def building(side, y, w, h, material, seed):
    rng = random.Random(seed)
    x = side * (2.6 + w / 2)
    b = box(f"Bldg{side}_{y}", (x, y, h / 2), (w / 2, 3.2, h / 2), material)
    # cornice
    box(f"Cornice{side}_{y}", (side * 2.55, y, h - 0.15), (0.18, 3.25, 0.14), M["metal"])
    # windows on alley face
    face_x = side * 2.58
    cols = [y - 2.2, y - 0.75, y + 0.75, y + 2.2]
    for ci, wy in enumerate(cols):
        for floor in range(int(h // 1.7)):
            wz = 1.5 + floor * 1.7
            if wz > h - 0.8:
                continue
            r = rng.random()
            wm = M["winWarm"] if r < 0.34 else (M["winCool"] if r < 0.46 else M["winDark"])
            box(f"Win{side}_{y}_{ci}_{floor}", (face_x, wy, wz),
                (0.03, 0.30, 0.46), wm)
            box(f"WinFrame{side}_{y}_{ci}_{floor}", (face_x - side * 0.01, wy, wz - 0.68),
                (0.05, 0.5, 0.05), M["metal"])
            # mullion cross on lit windows
            if wm is not M["winDark"]:
                box(f"MullV{side}_{y}_{ci}_{floor}", (face_x - side * 0.035, wy, wz),
                    (0.012, 0.025, 0.46), M["metal"])
                box(f"MullH{side}_{y}_{ci}_{floor}", (face_x - side * 0.035, wy, wz),
                    (0.012, 0.30, 0.025), M["metal"])
    return b

building(-1, -2.5, 3.4, 13, M["brickL"], 11)
building(-1, 3.8, 3.0, 16, M["brickR"], 12)
building(-1, 10.0, 3.6, 12, M["brickL"], 13)
building(1, -2.8, 3.2, 15, M["brickR"], 21)
building(1, 3.6, 3.4, 12.5, M["brickL"], 22)
building(1, 9.8, 3.0, 17, M["brickFar"], 23)
# far end wall closing the alley, with lit doorway
box("FarWall", (0, 15.5, 6), (5.5, 0.6, 6), M["brickFar"])
for i, wx in enumerate((-2.4, -0.8, 0.8, 2.4)):
    for f in range(4):
        wm = M["winWarm"] if (i + f) % 3 == 0 else M["winDark"]
        box(f"FarWin{i}_{f}", (wx, 14.85, 2.2 + f * 1.9), (0.34, 0.04, 0.5), wm)
box("DoorGlow", (0.9, 14.8, 1.15), (0.55, 0.05, 1.15),
    mat("DoorGlow", (0.1, 0.05, 0.01), emit=(1.0, 0.55, 0.22), emit_str=1.8))
light("DoorLight", 'POINT', (0.9, 13.9, 1.6), (1.0, 0.55, 0.25), 35)

# fire escape on right building
for lvl, fz in enumerate((3.4, 6.2, 9.0)):
    box(f"FEfloor{lvl}", (2.15, 3.6, fz), (0.45, 2.4, 0.04), M["metal"])
    for i in range(9):
        cyl(f"FErail{lvl}_{i}", (1.74, 1.4 + i * 0.55, fz + 0.45), 0.016, 0.9, M["metal"], verts=8)
    cyl(f"FEtop{lvl}", (1.74, 3.6, fz + 0.9), 0.02, 4.6, M["metal"],
        rot=(math.radians(90), 0, 0), verts=8)
# pipes + AC boxes left
for i, py in enumerate((-1.5, 5.5)):
    cyl(f"Pipe{i}", (-2.45, py, 4.5), 0.09, 9, M["rust"])
    cyl(f"PipeElbow{i}", (-2.45, py, 0.25), 0.09, 0.7, M["rust"],
        rot=(math.radians(90), 0, 0))
for i, (ay, az) in enumerate(((-3.6, 3.2), (1.8, 5.1), (6.4, 2.8))):
    box(f"AC{i}", (-2.35, ay, az), (0.28, 0.55, 0.42), M["metal"], bevel=0.02)

# props: crates, barrels, dumpster
box("Dumpster", (-1.95, 7.6, 0.62), (0.62, 1.15, 0.62), M["barrel"], bevel=0.03)
box("DumpsterLid", (-1.95, 7.6, 1.28), (0.66, 1.18, 0.05), M["metal"], bevel=0.02)
for i, (cx, cy, cz, rz) in enumerate(((2.0, -0.6, 0.3, 0.2), (2.05, -0.55, 0.88, -0.15),
                                      (1.95, 6.8, 0.3, 0.5))):
    box(f"Crate{i}", (cx, cy, cz), (0.3, 0.3, 0.3), M["crate"], bevel=0.015,
        rot=(0, 0, rz))
for i, (bx, by) in enumerate(((2.15, 1.6), (1.75, 2.25), (-2.1, -3.4))):
    cyl(f"Barrel{i}", (bx, by, 0.45), 0.3, 0.9, M["barrel"])
    cyl(f"BarrelRim{i}", (bx, by, 0.72), 0.315, 0.05, M["rust"])

# overhead wires (catenary-ish curves)
def wire(name, p1, p2, sag):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'
    cu.bevel_depth = 0.012; cu.bevel_resolution = 2
    sp = cu.splines.new('BEZIER'); sp.bezier_points.add(2)
    mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2, (p1[2] + p2[2]) / 2 - sag)
    for bp, co in zip(sp.bezier_points, (p1, mid, p2)):
        bp.co = co; bp.handle_left_type = bp.handle_right_type = 'AUTO'
    o = bpy.data.objects.new(name, cu); scene.collection.objects.link(o)
    o.data.materials.append(M["metal"])
    return o

wire("Wire1", (-2.6, -1, 7.5), (2.6, 2.5, 8.2), 0.7)
wire("Wire2", (-2.6, 4.5, 9.0), (2.6, 7.5, 8.4), 0.9)
wire("Wire3", (-2.6, 8.5, 6.8), (2.6, 11, 7.6), 0.6)

# ---------- neon signs ----------
def neon_text(name, text, loc, size, material, rot):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = text; cu.size = size; cu.extrude = 0.03
    cu.bevel_depth = 0.008; cu.align_x = 'CENTER'; cu.align_y = 'CENTER'
    o = bpy.data.objects.new(name, cu); scene.collection.objects.link(o)
    o.location = loc; o.rotation_euler = rot
    o.data.materials.append(material)
    return o

# JAZZ blade sign projecting from left wall, facing camera (-Y)
box("JazzBack", (-1.82, 2.2, 3.75), (0.56, 0.06, 0.48), M["metal"], bevel=0.02)
jazz = neon_text("JAZZ", "JAZZ", (-1.82, 2.12, 3.75), 0.54, M["neonCyan"],
                 (math.radians(90), 0, 0))
cyl("JazzArm", (-2.45, 2.2, 4.35), 0.025, 0.9, M["metal"],
    rot=(0, math.radians(90), 0), verts=10)
jazz_light = light("JazzLight", 'POINT', (-1.7, 1.6, 3.7), (0.15, 0.8, 1.0), 70)
# ROOMS vertical amber on right
box("RoomsBack", (2.5, 6.2, 5.6), (0.07, 0.42, 1.7), M["metal"], bevel=0.02)
for i, ch in enumerate("ROOMS"):
    neon_text(f"ROOMS_{ch}", ch, (2.42, 6.2, 6.95 - i * 0.68), 0.52,
              M["neonAmber"], (math.radians(90), 0, math.radians(-90)))
light("RoomsLight", 'POINT', (2.0, 6.2, 5.6), (1.0, 0.5, 0.15), 55)
# small red BAR sign far left
box("BarBack", (-2.5, 9.6, 3.1), (0.06, 0.75, 0.34), M["metal"], bevel=0.02)
neon_text("BAR", "BAR", (-2.42, 9.6, 3.1), 0.44, M["neonRed"],
          (math.radians(90), 0, math.radians(90)))
light("BarLight", 'POINT', (-2.0, 9.6, 3.1), (1.0, 0.1, 0.12), 40)

# ---------- street lamps ----------
lamp_lights = []
for i, (lx, ly) in enumerate(((-2.15, -0.8), (2.15, 5.2))):
    cyl(f"LampPole{i}", (lx, ly, 2.1), 0.045, 4.2, M["metal"])
    arm_dir = 1 if lx < 0 else -1
    cyl(f"LampArm{i}", (lx + arm_dir * 0.35, ly, 4.22), 0.03, 0.75, M["metal"],
        rot=(0, math.radians(90), 0), verts=12)
    sphere(f"LampBulb{i}", (lx + arm_dir * 0.68, ly, 4.12), (0.11, 0.11, 0.13),
           M["lampBulb"])
    cone(f"LampShade{i}", (lx + arm_dir * 0.68, ly, 4.28), 0.24, 0.07, 0.18,
         M["metal"])
    sp = light(f"LampSpot{i}", 'SPOT', (lx + arm_dir * 0.68, ly, 4.1),
               (1.0, 0.62, 0.3), 380)
    lamp_lights.append(sp)

# moon / rim + fill
light("Moon", 'SUN', (0, 0, 12), (0.45, 0.6, 0.95), 0.35,
      rot=(math.radians(38), 0, math.radians(-25)))
light("RimBack", 'AREA', (0.4, 7.5, 3.4), (0.45, 0.8, 1.0), 560,
      rot=(math.radians(100), 0, math.radians(180)), size=3.0)
light("FaceKey", 'AREA', (-2.2, -2.6, 2.6), (1.0, 0.72, 0.45), 130,
      rot=(math.radians(75), 0, math.radians(-38)), size=1.6)

# ---------- character (stylized detective, hero silhouette) ----------
char = bpy.data.objects.new("Detective", None)
scene.collection.objects.link(char)
parts = []
def part(o):
    o.parent = char; parts.append(o); return o

# coat: lathe profile
def lathe(name, profile, material, segments=40, scale_xy=(1, 1)):
    verts, faces = [], []
    for (r, z) in profile:
        for i in range(segments):
            a = 2 * math.pi * i / segments
            verts.append((r * math.cos(a) * scale_xy[0],
                          r * math.sin(a) * scale_xy[1], z))
    for j in range(len(profile) - 1):
        for i in range(segments):
            a = j * segments + i
            b = j * segments + (i + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces); me.update()
    o = bpy.data.objects.new(name, me); scene.collection.objects.link(o)
    o.data.materials.append(material)
    for p in me.polygons:
        p.use_smooth = True
    return o

coat = part(lathe("Coat", [(0.001, 0.42), (0.30, 0.44), (0.315, 0.62),
                           (0.26, 0.95), (0.225, 1.18), (0.245, 1.38),
                           (0.27, 1.52), (0.20, 1.62), (0.10, 1.66),
                           (0.001, 1.67)], M["coat"], scale_xy=(1.12, 0.82)))
# shirt V + collar
part(box("Shirt", (0, -0.185, 1.47), (0.048, 0.03, 0.15), M["shirt"],
         rot=(math.radians(8), 0, 0)))
for s in (-1, 1):
    part(box(f"Lapel{s}", (s * 0.115, -0.175, 1.5), (0.055, 0.025, 0.17),
             M["coat"], rot=(math.radians(10), 0, s * math.radians(18))))
    part(box(f"Pocket{s}", (s * 0.21, -0.16, 1.02), (0.075, 0.02, 0.035),
             M["coat"]))
for i in range(3):
    part(sphere(f"Button{i}", (0.075, -0.205, 1.32 - i * 0.17),
                (0.016, 0.01, 0.016), M["seal"]))
# belt
part(cyl("Belt", (0, 0, 1.16), 0.245, 0.055, M["shoe"]))
bpy.context.object.scale = (1.12, 0.82, 1)

# head, hair, hat
part(sphere("Head", (0, 0, 1.82), (0.115, 0.125, 0.145), M["skin"]))
part(sphere("Jaw", (0, -0.02, 1.72), (0.095, 0.105, 0.09), M["skin"]))
part(sphere("Nose", (0, -0.125, 1.80), (0.022, 0.035, 0.04), M["skin"]))
for s in (-1, 1):
    part(sphere(f"Ear{s}", (s * 0.115, 0, 1.82), (0.018, 0.03, 0.045), M["skin"]))
    part(sphere(f"Eye{s}", (s * 0.045, -0.112, 1.855), (0.016, 0.01, 0.012),
                mat(f"EyeM{s}", (0.01, 0.008, 0.006), rough=0.15)))
    part(box(f"Brow{s}", (s * 0.047, -0.115, 1.895), (0.032, 0.008, 0.009),
             M["hair"], rot=(0, 0, s * math.radians(-7))))
part(box("Mouth", (0, -0.112, 1.735), (0.032, 0.008, 0.007),
         mat("Lips", (0.25, 0.09, 0.07), rough=0.5)))
hair = part(sphere("Hair", (0, 0.028, 1.885), (0.122, 0.13, 0.13), M["hair"]))
# fedora
brim = part(cyl("HatBrim", (0, -0.01, 1.945), 0.21, 0.016, M["hat"]))
brim.scale = (1, 1.08, 1); brim.rotation_euler = (math.radians(4), 0, math.radians(-3))
crown = part(cyl("HatCrown", (0, 0.005, 2.03), 0.125, 0.16, M["hat"]))
crown.scale = (1, 1.1, 1); crown.rotation_euler = (math.radians(4), 0, math.radians(-3))
band = part(cyl("HatBand", (0, 0.002, 1.975), 0.13, 0.045, M["scarf"]))
band.scale = (1, 1.1, 1); band.rotation_euler = (math.radians(4), 0, math.radians(-3))

# scarf: torus wrap + hanging tail (animated)
bpy.ops.mesh.primitive_torus_add(major_radius=0.115, minor_radius=0.045,
                                 major_segments=28, minor_segments=12,
                                 location=(0, 0, 1.645),
                                 rotation=(math.radians(90), 0, 0))
scarf_wrap = bpy.context.object; scarf_wrap.name = "ScarfWrap"
scarf_wrap.scale = (1.05, 1, 0.9)
scarf_wrap.data.materials.append(M["scarf"]); part(scarf_wrap)
scarf_tail = part(box("ScarfTail", (0.17, -0.15, 1.26), (0.06, 0.02, 0.36),
                      M["scarf"], bevel=0.012,
                      rot=(math.radians(-6), 0, math.radians(4))))
for i in range(5):
    part(box(f"ScarfFringe{i}", (0.135 + i * 0.018, -0.175, 0.88),
             (0.006, 0.008, 0.045), M["scarf"]))

# arms: upper + forearm + hands; right hand holds envelope at side-front
arm_objs = {}
for s, side in ((-1, "L"), (1, "R")):
    sh = (s * 0.27, 0, 1.52)
    el = (s * 0.335, -0.03, 1.18)
    wr = (s * 0.30, -0.17, 0.92) if side == "R" else (s * 0.32, -0.10, 0.90)
    arm_objs[side] = (
        part(limb(f"UpperArm{side}", sh, el, 0.075, M["coat"])),
        part(limb(f"Forearm{side}", el, wr, 0.058, M["coat"])),
        part(sphere(f"Hand{side}", (wr[0], wr[1] - 0.03, wr[2] - 0.07),
                    (0.042, 0.028, 0.075), M["skin"])),
    )
    # fingers curled (small capsules row)
    for fi in range(4):
        fx = wr[0] + (fi - 1.5) * 0.02
        part(limb(f"Finger{side}{fi}", (fx, wr[1] - 0.045, wr[2] - 0.10),
                  (fx, wr[1] - 0.075, wr[2] - 0.16), 0.011, M["skin"]))
# envelope in right hand
env = part(box("Envelope", (0.30, -0.235, 0.80), (0.10, 0.008, 0.07),
               M["paper"], bevel=0.004,
               rot=(math.radians(-12), 0, math.radians(-6))))
part(cyl("EnvSeal", (0.30, -0.248, 0.80), 0.02, 0.008, M["seal"],
         rot=(math.radians(78), 0, 0), verts=20))

# legs + shoes (mid-stride)
leg_objs = {}
for s, side, fwd in ((-1, "L", 0.16), (1, "R", -0.14)):
    hip = (s * 0.11, 0, 1.02)
    knee = (s * 0.125, -fwd * 0.55, 0.55)
    ankle = (s * 0.13, -fwd, 0.09)
    leg_objs[side] = (
        part(limb(f"Thigh{side}", hip, knee, 0.088, M["trouser"])),
        part(limb(f"Shin{side}", knee, ankle, 0.062, M["trouser"])),
        part(box(f"Shoe{side}", (ankle[0], ankle[1] - 0.07, 0.035),
                 (0.055, 0.13, 0.035), M["shoe"], bevel=0.02)),
    )
char.location = (0.15, 0.6, 0)
char.rotation_euler = (0, 0, math.radians(14))

# ---------- rain (particle streaks) ----------
bpy.ops.mesh.primitive_plane_add(size=9, location=(0, 3.5, 8.5))
emitter = bpy.context.object; emitter.name = "RainEmitter"
emitter.show_instancer_for_render = False
emitter.show_instancer_for_viewport = False
bpy.ops.mesh.primitive_cylinder_add(radius=0.0025, depth=0.24,
                                    location=(0, 0, -5), vertices=6)
streak = bpy.context.object; streak.name = "RainStreak"
streak.data.materials.append(M["rain"])
streak.hide_render = False  # underground at z=-5, instances need it renderable
ps = emitter.modifiers.new("Rain", 'PARTICLE_SYSTEM').particle_system
st = ps.settings
st.count = 1900
st.frame_start = -60; st.frame_end = 140
st.lifetime = 26
st.emit_from = 'FACE'
st.physics_type = 'NEWTON'
st.normal_factor = 0.0
st.factor_random = 0.15
st.object_align_factor = (0.22, 0, -1)
st.effector_weights.gravity = 2.2
st.render_type = 'OBJECT'
st.instance_object = streak
st.particle_size = 1.0
st.size_random = 0.5
st.use_rotations = True
st.rotation_mode = 'VEL'

# ---------- camera ----------
cam_data = bpy.data.cameras.new("Cam")
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.lens = 36
cam_data.dof.use_dof = True
cam_data.dof.focus_object = char
cam_data.dof.aperture_fstop = 2.4

def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()

# ---------- animation (120f @30fps) ----------
scene.frame_start = 1; scene.frame_end = 120
scene.render.fps = 30

def key(obj, frame, loc=None, rot=None):
    if loc is not None:
        obj.location = loc; obj.keyframe_insert("location", frame=frame)
    if rot is not None:
        obj.rotation_euler = rot; obj.keyframe_insert("rotation_euler", frame=frame)

# camera slow push-in + rise, always looking at chest/head
for f, loc, tgt in ((1, (1.7, -5.4, 0.95), (-0.15, 0.9, 1.75)),
                    (60, (1.4, -4.6, 1.12), (-0.12, 0.85, 1.78)),
                    (120, (1.1, -3.9, 1.3), (-0.1, 0.8, 1.8))):
    cam.location = loc; look_at(cam, tgt)
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)

# character walk toward camera-left, bob + sway; legs swing via rotation on parts is
# complex with parented limbs, so whole-body bob/sway + scarf/coat follow-through
for f in range(1, 121, 10):
    t = (f - 1) / 119
    bob = abs(math.sin(t * math.pi * 6)) * 0.035
    key(char, f, loc=(0.15 - t * 0.25, 0.6 - t * 0.55, bob),
        rot=(math.sin(t * math.pi * 6) * 0.02, math.sin(t * math.pi * 3) * 0.015,
             math.radians(14) + math.sin(t * math.pi * 6) * 0.025))
for f in range(1, 121, 8):
    t = (f - 1) / 119
    scarf_tail.rotation_euler = (math.radians(-6) + math.sin(t * math.pi * 5 + 1) * 0.14,
                                 0, math.radians(4) + math.cos(t * math.pi * 4) * 0.10)
    scarf_tail.keyframe_insert("rotation_euler", frame=f)
    coat.rotation_euler = (math.sin(t * math.pi * 6 + 0.6) * 0.018, 0,
                           math.cos(t * math.pi * 6) * 0.012)
    coat.keyframe_insert("rotation_euler", frame=f)
# neon flicker (one sputter) + lamp breathing
for f, e in ((1, 70), (38, 70), (41, 18), (44, 75), (47, 30), (50, 70), (120, 68)):
    jazz_light.data.energy = e
    jazz_light.data.keyframe_insert("energy", frame=f)
for f, e in ((1, 380), (60, 350), (120, 390)):
    lamp_lights[0].data.energy = e
    lamp_lights[0].data.keyframe_insert("energy", frame=f)

# ease all fcurves
for ob in bpy.data.objects:
    ad = ob.animation_data
    if ad and ad.action:
        try:
            for fc in ad.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = 'BEZIER'
        except Exception:
            pass

# ---------- render settings ----------
scene.render.engine = 'CYCLES'
cy = scene.cycles
cy.device = 'CPU'
cy.use_denoising = True
try:
    cy.denoiser = 'OPENIMAGEDENOISE'
except Exception:
    pass
cy.max_bounces = 4
cy.diffuse_bounces = 2; cy.glossy_bounces = 3
cy.transparent_max_bounces = 2
cy.use_fast_gi = True
cy.ao_bounces = 1
cy.blur_glossy = 1.2
cy.sample_clamp_indirect = 3.0
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.035
cy.adaptive_min_samples = 8
cy.caustics_reflective = False; cy.caustics_refractive = False
scene.view_settings.view_transform = 'AgX'
try:
    scene.view_settings.look = 'Medium High Contrast'
except Exception:
    pass
scene.view_settings.exposure = -0.25
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.film_transparent = False
scene.render.use_persistent_data = True
# mist for depth (compositor-free: world volume is too slow on CPU; skip)

for o in bpy.data.objects:
    if o.name.startswith("LampCone") or o.name in ("RainStreak",):
        for attr in ("visible_shadow", "visible_diffuse", "visible_glossy",
                     "visible_transmission", "visible_volume_scatter"):
            if hasattr(o, attr):
                setattr(o, attr, False)

blend_path = os.path.join(OUT, "xsx-noir-blender-proof.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("SAVED", blend_path, "objects:", len(bpy.data.objects))

if MODE in ("still", "both"):
    scene.frame_set(72)
    scene.render.resolution_x = 1080; scene.render.resolution_y = 1920
    cy.samples = 96
    scene.render.filepath = os.path.join(OUT, "xsx-blender-noir-still.png")
    bpy.ops.render.render(write_still=True)
    print("STILL DONE")
if MODE in ("anim", "both"):
    scene.render.resolution_x = 450; scene.render.resolution_y = 800
    cy.samples = 16
    cy.adaptive_threshold = 0.06
    scene.render.image_settings.file_format = 'FFMPEG'
    scene.render.ffmpeg.format = 'MPEG4'
    scene.render.ffmpeg.codec = 'H264'
    scene.render.ffmpeg.constant_rate_factor = 'HIGH'
    scene.render.ffmpeg.ffmpeg_preset = 'GOOD'
    scene.render.ffmpeg.gopsize = 30
    scene.render.filepath = os.path.join(OUT, "xsx-blender-noir-shot.mp4")
    bpy.ops.render.render(animation=True)
    print("ANIM DONE")
