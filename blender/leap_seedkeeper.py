"""XSX LEAP -- major redesign proof, NOT another polish pass.

Wildwood / Laika-inspired handmade direction, built from scratch:
- NEW character: clay-and-felt puppet girl (big head, yarn hair, stitched
  felt coat, knitted scarf, satchel) + felt fox companion. The detective
  asset (v2-v6) is not used at all.
- NEW scene: miniature forest diorama on a wooden slice base -- displaced
  moss mound, layered felt pines, ferns, mushrooms, stone path, hanging
  lanterns, moon, fireflies. No city, no rooftop, no kite.
- NEW animation language: stop-motion on twos (12 unique poses/sec,
  held), handmade jitter, acting beats (walk in -> notice seed -> kneel
  -> pick -> wonder -> sprout -> look to camera).
- Procedural handmade materials: clay fingerprint bump, felt sheen +
  fibre noise, bark, moss. Visible stitches and yarn strands.

Run: blender -b --python leap_seedkeeper.py -- <still|anim|sheet>

Import safety: importing this module must NOT touch the scene (no
delete, no material creation, no file writes). The destructive reset
lives in reset_scene(), called only from build_all() / __main__.
Shared materials are created lazily by init_materials() (via
reset_scene), so L.SKIN etc. are None until a build entry runs.
"""
import bpy, math, os, sys, random
from mathutils import Vector

MODE = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "still"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "leap")
FPS = 12            # unique stop-motion poses per second (held x2 -> 24)
DUR = 8.0
NFRAMES = int(FPS * DUR)   # 96

scene = bpy.context.scene   # read-only capture; refreshed in reset_scene()

# ------------------------------------------------------------ materials
def _noise_bump(nt, bsdf, scale, strength, detail=4.0):
    tex = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    noise.inputs["Roughness"].default_value = 0.85
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(tex.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return noise

def _color_variation(nt, bsdf, base, vary, scale):
    tex = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 5.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    lo = tuple(max(0.0, c * (1 - vary)) for c in base)
    hi = tuple(min(1.0, c * (1 + vary)) for c in base)
    ramp.color_ramp.elements[0].color = (*lo, 1)
    ramp.color_ramp.elements[1].color = (*hi, 1)
    nt.links.new(tex.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

def mat(name, color, rough=0.85, kind="felt", emit=None, emit_s=0.0,
        alpha=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    if kind == "felt":
        _color_variation(nt, b, color, 0.16, 14.0)
        _noise_bump(nt, b, 90.0, 0.25)          # fibre
        if "Sheen Weight" in b.inputs:
            b.inputs["Sheen Weight"].default_value = 0.7
            b.inputs["Sheen Roughness"].default_value = 0.55
            if "Sheen Color" in b.inputs:
                b.inputs["Sheen Color"].default_value = (
                    min(1, color[0] * 1.5 + 0.12),
                    min(1, color[1] * 1.5 + 0.12),
                    min(1, color[2] * 1.5 + 0.12), 1)
    elif kind == "clay":
        _color_variation(nt, b, color, 0.07, 6.0)
        _noise_bump(nt, b, 55.0, 0.18)          # fingerprint-ish
        if "Subsurface Weight" in b.inputs:
            b.inputs["Subsurface Weight"].default_value = 0.12
            b.inputs["Subsurface Radius"].default_value = (0.35, 0.18, 0.10)
    elif kind == "bark":
        _color_variation(nt, b, color, 0.35, 5.0)
        _noise_bump(nt, b, 22.0, 0.8)
    elif kind == "moss":
        _color_variation(nt, b, color, 0.4, 9.0)
        _noise_bump(nt, b, 60.0, 0.6)
    elif kind == "wood":
        _color_variation(nt, b, color, 0.22, 3.5)
        _noise_bump(nt, b, 30.0, 0.35)
    elif kind == "smooth":
        pass
    if emit and "Emission Color" in b.inputs:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_s
    if alpha is not None:
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = 'DITHERED' if hasattr(
            m, "surface_render_method") else m.surface_render_method
    return m

# Shared materials: None until init_materials() runs from a build entry
# (import must not create datablocks). Names kept module-level so every
# builder and downstream module (L.SCARF, L.PINE, ...) reads them live.
SKIN = SKIN_D = BLUSH = HAIR = HAIR_L = COAT = COAT_D = DRESS = None
SCARF = SCARF_D = BOOT = SATCH = STITCH = EYE_W = IRIS = PUPIL = None
MOUTH = FOX = FOX_C = FOX_D = BARK = BARK_D = PINE = MOSS = None
MOSS_D = STONE = WOOD = WOOD_D = MUSH_R = MUSH_C = SEED = None
SPROUT = LANT = MOON = FIREFLY = FLOWER = None


def init_materials():
    """Create shared handmade materials once (idempotent)."""
    global SKIN, SKIN_D, BLUSH, HAIR, HAIR_L, COAT, COAT_D, DRESS
    global SCARF, SCARF_D, BOOT, SATCH, STITCH, EYE_W, IRIS, PUPIL
    global MOUTH, FOX, FOX_C, FOX_D, BARK, BARK_D, PINE, MOSS
    global MOSS_D, STONE, WOOD, WOOD_D, MUSH_R, MUSH_C, SEED
    global SPROUT, LANT, MOON, FIREFLY, FLOWER
    if SKIN is not None:
        return
    SKIN   = mat("clay_skin",   (0.96, 0.72, 0.55), 0.55, "clay")
    SKIN_D = mat("clay_skin_d", (0.88, 0.60, 0.44), 0.6, "clay")
    BLUSH  = mat("clay_blush",  (0.95, 0.48, 0.42), 0.7, "clay")
    HAIR   = mat("yarn_hair",   (0.28, 0.14, 0.08), 0.95, "felt")
    HAIR_L = mat("yarn_hair_l", (0.45, 0.24, 0.12), 0.95, "felt")
    COAT   = mat("felt_teal",   (0.05, 0.38, 0.36), 0.95, "felt")
    COAT_D = mat("felt_teal_d", (0.03, 0.26, 0.26), 0.95, "felt")
    DRESS  = mat("felt_cream",  (0.93, 0.82, 0.62), 0.95, "felt")
    SCARF  = mat("knit_mustard",(0.92, 0.58, 0.10), 0.98, "felt")
    SCARF_D= mat("knit_must_d", (0.72, 0.42, 0.07), 0.98, "felt")
    BOOT   = mat("leather",     (0.30, 0.16, 0.09), 0.6, "clay")
    SATCH  = mat("felt_rust",   (0.62, 0.26, 0.13), 0.95, "felt")
    STITCH = mat("stitch",      (0.98, 0.90, 0.70), 0.9, "smooth")
    EYE_W  = mat("eye_white",   (0.99, 0.97, 0.92), 0.25, "smooth")
    IRIS   = mat("iris",        (0.10, 0.22, 0.16), 0.2, "smooth")
    PUPIL  = mat("pupil",       (0.02, 0.02, 0.02), 0.2, "smooth")
    MOUTH  = mat("mouth",       (0.45, 0.16, 0.14), 0.6, "clay")
    FOX    = mat("felt_fox",    (0.85, 0.38, 0.10), 0.98, "felt")
    FOX_C  = mat("felt_fox_c",  (0.96, 0.88, 0.74), 0.98, "felt")
    FOX_D  = mat("felt_fox_d",  (0.35, 0.16, 0.08), 0.98, "felt")
    BARK   = mat("bark",        (0.32, 0.20, 0.12), 0.95, "bark")
    BARK_D = mat("bark_d",      (0.20, 0.12, 0.08), 0.95, "bark")
    PINE   = [mat(f"felt_pine{i}", c, 0.98, "felt") for i, c in enumerate(
        [(0.05, 0.30, 0.18), (0.08, 0.40, 0.20), (0.04, 0.24, 0.16),
         (0.12, 0.45, 0.22), (0.06, 0.34, 0.26)])]
    MOSS   = mat("moss",        (0.16, 0.42, 0.16), 1.0, "moss")
    MOSS_D = mat("moss_d",      (0.08, 0.28, 0.12), 1.0, "moss")
    STONE  = mat("stone",       (0.42, 0.43, 0.42), 0.9, "bark")
    WOOD   = mat("wood_slice",  (0.40, 0.26, 0.15), 0.85, "wood")
    WOOD_D = mat("wood_dark",   (0.36, 0.24, 0.14), 0.85, "wood")
    MUSH_R = mat("mush_red",    (0.78, 0.16, 0.10), 0.7, "clay")
    MUSH_C = mat("mush_cream",  (0.95, 0.88, 0.72), 0.8, "clay")
    SEED   = mat("seed_glow",   (0.95, 0.55, 0.12), 0.4, "smooth",
                 emit=(1.0, 0.52, 0.10), emit_s=2.2)
    SPROUT = mat("sprout",      (0.25, 0.75, 0.30), 0.8, "felt",
                 emit=(0.2, 0.8, 0.3), emit_s=0.35)
    LANT   = mat("lantern",     (1.0, 0.72, 0.35), 0.6, "smooth",
                 emit=(1.0, 0.60, 0.22), emit_s=2.4)
    MOON   = mat("moon",        (0.98, 0.94, 0.82), 0.9, "smooth",
                 emit=(0.95, 0.90, 0.75), emit_s=0.9)
    FIREFLY= mat("firefly",     (1.0, 0.85, 0.40), 0.5, "smooth",
                 emit=(1.0, 0.78, 0.30), emit_s=2.6)
    FLOWER = [mat(f"flower{i}", c, 0.9, "felt") for i, c in enumerate(
        [(0.95, 0.55, 0.65), (0.98, 0.80, 0.30), (0.75, 0.60, 0.95),
         (0.98, 0.95, 0.90)])]


def reset_scene(seed=None):
    """Explicit destructive reset: delete every object, then make sure
    shared materials exist. ONLY called from build entries, never on
    import. seed=None keeps the caller's RNG stream (leap2/leap3 seed
    themselves); leap_seedkeeper's own build passes its seed."""
    global scene
    if seed is not None:
        random.seed(seed)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    scene = bpy.context.scene
    init_materials()

# ------------------------------------------------------------ helpers
def empty(name, loc=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None)
    scene.collection.objects.link(o)
    o.location = loc
    if parent:
        bpy.context.view_layer.update()
        local = parent.matrix_world.inverted() @ Vector(loc)
        o.parent = parent
        o.matrix_parent_inverse.identity()
        o.location = local
    return o

def _finish(o, material, parent, smooth=True, jitter=0.0):
    if material and hasattr(o.data, "materials"):
        o.data.materials.append(material)
    if smooth and hasattr(o.data, "polygons"):
        for p in o.data.polygons:
            p.use_smooth = True
    if jitter and hasattr(o.data, "vertices"):
        for v in o.data.vertices:
            v.co.x += random.uniform(-jitter, jitter)
            v.co.y += random.uniform(-jitter, jitter)
            v.co.z += random.uniform(-jitter, jitter)
    if parent:
        bpy.context.view_layer.update()
        world = o.matrix_world.copy()
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
        o.matrix_world = world
    return o

def ellipsoid(name, loc, radii, material, parent=None, rot=(0, 0, 0),
              seg=28, rings=20, jitter=0.0):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc,
                                         segments=seg, ring_count=rings)
    o = bpy.context.object; o.name = name
    o.scale = radii; o.rotation_euler = rot
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return _finish(o, material, parent, jitter=jitter)

def ico(name, loc, radii, material, parent=None, subdiv=3, jitter=0.05,
        rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_ico_sphere_add(radius=1, location=loc,
                                          subdivisions=subdiv)
    o = bpy.context.object; o.name = name
    o.scale = radii; o.rotation_euler = rot
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    # handmade lumpiness: radial noise
    for v in o.data.vertices:
        n = v.co.normalized()
        d = 1.0 + jitter * math.sin(v.co.x * 7.1 + v.co.y * 5.3) \
                  * math.cos(v.co.z * 6.2)
        v.co = n * v.co.length * d if v.co.length > 0 else v.co
    return _finish(o, material, parent)

def box(name, loc, dims, material, parent=None, rot=(0, 0, 0), bevel=0.012):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.dimensions = dims
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL')
        mod.width = bevel; mod.segments = 2
    return _finish(o, material, parent, smooth=False)

def cyl(name, loc, radius, depth, material, parent=None, rot=(0, 0, 0),
        verts=20, r2=None, jitter=0.0):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth,
                                            location=loc, rotation=rot,
                                            vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=radius, radius2=r2,
                                        depth=depth, location=loc,
                                        rotation=rot, vertices=verts)
    o = bpy.context.object; o.name = name
    return _finish(o, material, parent, jitter=jitter)

def tube(name, points, radii, material, parent=None, sides=10):
    pts = [Vector(p) for p in points]
    if isinstance(radii, (int, float)):
        radii = [radii] * len(pts)
    verts, faces = [], []
    for j, p in enumerate(pts):
        if j == 0: tang = (pts[1] - pts[0]).normalized()
        elif j == len(pts) - 1: tang = (pts[-1] - pts[-2]).normalized()
        else: tang = (pts[j + 1] - pts[j - 1]).normalized()
        ref = Vector((0, 0, 1)) if abs(tang.z) < 0.9 else Vector((1, 0, 0))
        n1 = tang.cross(ref).normalized(); n2 = tang.cross(n1).normalized()
        for i in range(sides):
            a = 2 * math.pi * i / sides
            verts.append(tuple(p + radii[j] * (math.cos(a) * n1 +
                                               math.sin(a) * n2)))
    for j in range(len(pts) - 1):
        for i in range(sides):
            a = j * sides + i; b = j * sides + (i + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    c0 = len(verts); verts.append(tuple(pts[0]))
    c1 = len(verts); verts.append(tuple(pts[-1]))
    last = (len(pts) - 1) * sides
    for i in range(sides):
        faces.append((c0, (i + 1) % sides, i))
        faces.append((c1, last + i, last + (i + 1) % sides))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.update()
    o = bpy.data.objects.new(name, me); scene.collection.objects.link(o)
    return _finish(o, material, parent)

def curve_tube(name, points, radius, material, parent=None, taper=0.0):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'
    cu.bevel_depth = radius; cu.bevel_resolution = 3
    cu.resolution_u = 6
    sp = cu.splines.new('BEZIER'); sp.bezier_points.add(len(points) - 1)
    for bp, p in zip(sp.bezier_points, points):
        bp.co = p; bp.handle_left_type = bp.handle_right_type = 'AUTO'
        bp.radius = 1.0
    if taper:
        sp.bezier_points[-1].radius = taper
    o = bpy.data.objects.new(name, cu); scene.collection.objects.link(o)
    return _finish(o, material, parent, smooth=False)

def torus(name, loc, major, minor, material, parent=None, rot=(0, 0, 0),
          scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor,
                                     major_segments=28, minor_segments=12,
                                     location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = scale
    return _finish(o, material, parent)

def stitches(name, points, parent, size=0.011, material=None):
    """Visible handmade stitch dashes along a polyline."""
    if material is None:
        material = STITCH   # resolved at call time (lazy materials)
    pts = [Vector(p) for p in points]
    for j in range(len(pts) - 1):
        seg = pts[j + 1] - pts[j]; L = seg.length
        n = max(1, int(L / (size * 2.4)))
        for i in range(n):
            p = pts[j] + seg * ((i + 0.5) / n)
            d = seg.normalized()
            tube(f"{name}_{j}_{i}",
                 [tuple(p - d * size * 0.5), tuple(p + d * size * 0.5)],
                 size * 0.28, material, parent, sides=6)

def light_obj(name, loc, color, energy, size=1.5, target=(0, 0, 0.8),
              kind='AREA'):
    ld = bpy.data.lights.new(name, kind)
    ld.color = color; ld.energy = energy
    if kind == 'AREA': ld.size = size
    if kind == 'POINT': ld.shadow_soft_size = size
    o = bpy.data.objects.new(name, ld); scene.collection.objects.link(o)
    o.location = loc
    if kind == 'AREA':
        o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat(
            '-Z', 'Y').to_euler()
    return o

# ------------------------------------------------------------ character
def build_girl():
    root = empty("GirlRoot")
    hips = empty("GirlHips", (0, 0, 0.62), root)
    J = {"root": root, "hips": hips}
    # dress-coat: flared felt cone + torso + apron + collar + buttons
    dress = cyl("CoatDress", (0, 0, 0.60), 0.315, 0.58, COAT, hips,
                verts=36, r2=0.165, jitter=0.002)
    # hem waviness (hand-cut felt)
    for v in dress.data.vertices:
        if v.co.z < -0.24:
            v.co.z += 0.012 * math.sin(math.atan2(v.co.y, v.co.x) * 7)
    ellipsoid("Torso", (0, 0, 0.88), (0.185, 0.145, 0.20), COAT, hips)
    ellipsoid("Apron", (0, -0.19, 0.60), (0.100, 0.042, 0.175), DRESS, hips)
    torus("Collar", (0, 0, 1.005), 0.115, 0.038, COAT_D, hips,
          scale=(1, 0.88, 0.7))
    for i, z in enumerate((0.94, 0.85, 0.76)):
        ellipsoid(f"Button{i}", (0, -0.205 + (0.94 - z) * 0.35, z),
                  (0.020, 0.012, 0.020), SCARF, hips)
    stitches("CoatStitchL", [(-0.145, -0.175, 0.92), (-0.20, -0.225, 0.62),
                             (-0.24, -0.215, 0.36)], hips)
    stitches("CoatStitchR", [(0.145, -0.175, 0.92), (0.20, -0.225, 0.62),
                             (0.24, -0.215, 0.36)], hips)
    stitches("ApronStitch", [(-0.11, -0.255, 0.86), (-0.125, -0.265, 0.50),
                             (0.0, -0.275, 0.44), (0.125, -0.265, 0.50),
                             (0.11, -0.255, 0.86)], hips, size=0.009)
    # scarf: knitted torus + ribbed tail with fringe
    scarf = empty("Scarf", (0, 0, 0.99), hips); J["scarf"] = scarf
    torus("ScarfWrap", (0, 0, 0.99), 0.135, 0.052, SCARF, scarf,
          scale=(1, 0.9, 0.75))
    for i in range(3):
        torus(f"ScarfRib{i}", (0, 0, 0.965 + i * 0.028), 0.138, 0.014,
              SCARF_D, scarf, scale=(1, 0.9, 0.75))
    box("ScarfTail", (0.13, -0.14, 0.82), (0.11, 0.035, 0.30), SCARF,
        scarf, rot=(math.radians(6), 0, math.radians(-5)), bevel=0.02)
    for i in range(5):
        tube(f"ScarfFringe{i}", [(0.085 + i * 0.022, -0.155, 0.675),
                                 (0.082 + i * 0.023, -0.16, 0.615)],
             0.006, SCARF_D, scarf, sides=6)
    # satchel + strap
    tube("SatchelStrap", [(-0.24, -0.10, 0.68), (-0.10, -0.17, 0.84),
                          (0.10, -0.16, 0.99)], 0.020, SATCH, hips)
    box("Satchel", (-0.285, -0.03, 0.58), (0.17, 0.09, 0.20), SATCH, hips,
        rot=(0, 0, math.radians(4)), bevel=0.03)
    box("SatchelFlap", (-0.285, -0.075, 0.645), (0.175, 0.03, 0.11), COAT_D,
        hips, bevel=0.02)
    stitches("SatchelStitch", [(-0.36, -0.095, 0.60), (-0.285, -0.10, 0.595),
                               (-0.21, -0.095, 0.60)], hips, size=0.008)
    ellipsoid("SatchelSeed", (-0.285, -0.10, 0.63), (0.022, 0.010, 0.028),
              SCARF, hips)
    # arms
    for s, side in ((-1, "L"), (1, "R")):
        sh = empty(f"Shoulder{side}", (s * 0.195, 0, 0.94), hips)
        el = empty(f"Elbow{side}", (s * 0.265, -0.01, 0.705), sh)
        wr = empty(f"Wrist{side}", (s * 0.285, -0.035, 0.505), el)
        J[f"sh{side}"], J[f"el{side}"], J[f"wr{side}"] = sh, el, wr
        ellipsoid(f"ShoulderPad{side}", (s * 0.20, 0, 0.945),
                  (0.085, 0.080, 0.090), COAT, sh)
        tube(f"UpperArm{side}", [(s * 0.20, 0, 0.94), (s * 0.245, -0.005, 0.82),
                                 (s * 0.265, -0.01, 0.705)],
             [0.068, 0.060, 0.052], COAT, sh)
        tube(f"Forearm{side}", [(s * 0.265, -0.01, 0.705),
                                (s * 0.28, -0.025, 0.60),
                                (s * 0.285, -0.035, 0.505)],
             [0.050, 0.044, 0.038], COAT_D, el)
        torus(f"Cuff{side}", (s * 0.285, -0.035, 0.52), 0.045, 0.018,
              DRESS, el, scale=(1, 1, 0.8))
        # hand: palm + curled fingers + thumb (clay); palms sit closer
        # to the body centreline so the two hands can meet in a cradle
        ellipsoid(f"Palm{side}", (s * 0.272, -0.045, 0.455),
                  (0.045, 0.028, 0.060), SKIN, wr)
        for fi in range(4):
            fx = s * 0.272 + (fi - 1.5) * 0.021
            tube(f"Finger{side}{fi}",
                 [(fx, -0.055, 0.405), (fx, -0.075, 0.365),
                  (fx, -0.060, 0.340)], [0.0115, 0.0105, 0.009],
                 SKIN, wr, sides=8)
        tube(f"Thumb{side}", [(s * 0.255, -0.06, 0.46),
                              (s * 0.245, -0.085, 0.42),
                              (s * 0.258, -0.095, 0.39)],
             [0.013, 0.012, 0.010], SKIN, wr, sides=8)
    # legs + boots
    for s, side in ((-1, "L"), (1, "R")):
        hip = empty(f"Hip{side}", (s * 0.095, 0, 0.60), hips)
        knee = empty(f"Knee{side}", (s * 0.10, -0.01, 0.34), hip)
        J[f"hip{side}"], J[f"knee{side}"] = hip, knee
        tube(f"Thigh{side}", [(s * 0.095, 0, 0.60), (s * 0.10, -0.01, 0.34)],
             [0.065, 0.052], DRESS, hip)
        tube(f"Shin{side}", [(s * 0.10, -0.01, 0.34), (s * 0.105, 0, 0.13)],
             [0.048, 0.040], SCARF_D, knee)
        torus(f"BootTop{side}", (s * 0.105, 0, 0.155), 0.052, 0.020,
              BOOT, knee, scale=(1, 1, 0.8))
        box(f"Boot{side}", (s * 0.105, -0.045, 0.055), (0.095, 0.19, 0.11),
            BOOT, knee, bevel=0.035)
        ellipsoid(f"BootToe{side}", (s * 0.105, -0.135, 0.045),
                  (0.048, 0.045, 0.042), BOOT, knee)
    # head
    head = empty("Head", (0, 0, 0.99), hips); J["head"] = head
    cyl("Neck", (0, 0, 1.00), 0.055, 0.12, SKIN, head)
    skull = ellipsoid("Skull", (0, 0, 1.185), (0.205, 0.185, 0.225),
                      SKIN, head, seg=40, rings=28)
    for v in skull.data.vertices:      # jaw taper + cheek fullness
        t = v.co.z / 0.225             # -1 chin .. 1 crown (local)
        if t < 0:
            v.co.x *= 1.0 + 0.30 * t * t * (1 if t < -0.35 else 0.4)
            v.co.y *= 1.0 + 0.16 * t * t
        if -0.45 < t < 0.05:           # cheeks
            v.co.x *= 1.045
    skull.data.update()
    for s, side in ((-1, "L"), (1, "R")):
        ellipsoid(f"Ear{side}", (s * 0.20, 0.01, 1.17),
                  (0.030, 0.045, 0.060), SKIN_D, head)
        ellipsoid(f"Blush{side}", (s * 0.128, -0.150, 1.105),
                  (0.045, 0.018, 0.032), BLUSH, head,
                  rot=(0, s * math.radians(28), 0))
        # eye: white, iris, pupil, highlight, lid, lashes
        eye = empty(f"Eye{side}", (s * 0.080, -0.160, 1.215), head)
        J[f"eye{side}"] = eye
        ellipsoid(f"EyeWhite{side}", (s * 0.080, -0.160, 1.215),
                  (0.044, 0.030, 0.056), EYE_W, eye)
        ellipsoid(f"Iris{side}", (s * 0.080, -0.186, 1.212),
                  (0.025, 0.013, 0.032), IRIS, eye)
        ellipsoid(f"Pupil{side}", (s * 0.080, -0.196, 1.212),
                  (0.013, 0.008, 0.017), PUPIL, eye)
        ellipsoid(f"Glint{side}", (s * 0.070, -0.203, 1.232),
                  (0.007, 0.004, 0.009), EYE_W, eye)
        lid = ellipsoid(f"Lid{side}", (s * 0.080, -0.162, 1.258),
                        (0.047, 0.032, 0.030), SKIN, eye)
        J[f"lid{side}"] = lid
        for li in range(3):            # lash flicks
            lx = s * (0.055 + li * 0.026)
            tube(f"Lash{side}{li}", [(lx, -0.188, 1.258),
                                     (lx + s * 0.008, -0.198, 1.272)],
                 0.0045, PUPIL, eye, sides=6)
        tube(f"Brow{side}", [(s * 0.038, -0.180, 1.300),
                             (s * 0.080, -0.190, 1.318),
                             (s * 0.122, -0.172, 1.302)],
             [0.009, 0.011, 0.007], HAIR, head, sides=8)
    ellipsoid("Nose", (0, -0.192, 1.145), (0.027, 0.032, 0.038), SKIN_D, head)
    mouth = empty("Mouth", (0, -0.175, 1.062), head); J["mouth"] = mouth
    tube("MouthLine", [(-0.045, -0.168, 1.070), (-0.020, -0.185, 1.052),
                       (0.0, -0.188, 1.050), (0.020, -0.185, 1.052),
                       (0.045, -0.168, 1.070)],
         [0.006, 0.008, 0.0085, 0.008, 0.006], MOUTH, mouth, sides=8)
    ellipsoid("LowerLip", (0, -0.180, 1.040), (0.026, 0.012, 0.010),
               BLUSH, mouth)
    # yarn hair: cap, fringe blobs, side strands, bun
    ellipsoid("HairCap", (0, 0.055, 1.265), (0.228, 0.208, 0.205), HAIR, head,
              seg=36, rings=24)
    # Sculpted fringe locks, not a scallop band: each lock is a tapered
    # curved tube rooted in the hair cap, sweeping down-forward with its
    # own length/sway, plus a shorter second row behind for depth.
    for i in range(7):
        a = (i - 3) / 3.0
        lock_len = 0.115 + 0.045 * abs(a) + (0.018 if i % 2 else 0.0)
        sway = (0.016 if i % 2 else -0.010) + a * 0.020
        x0 = a * 0.150
        z0 = 1.420 - 0.030 * abs(a)
        tube(f"FringeLock{i}",
             [(x0, -0.118 - 0.030 * (1 - a * a), z0),
              (x0 + sway * 0.4, -0.178 - 0.014 * (1 - a * a),
               z0 - lock_len * 0.55),
              (x0 + sway, -0.172 - 0.010 * (1 - a * a), z0 - lock_len)],
             [0.040, 0.034, 0.013], HAIR if i % 2 else HAIR_L, head,
             sides=10)
    for i in range(6):                 # shorter under-row, offset gaps
        a = (i - 2.5) / 2.5
        x0 = a * 0.128
        tube(f"FringeUnder{i}",
             [(x0, -0.105 - 0.026 * (1 - a * a), 1.438 - 0.024 * abs(a)),
              (x0 - a * 0.012, -0.162, 1.372 - 0.020 * abs(a)),
              (x0 - a * 0.020, -0.158, 1.332 - 0.016 * abs(a))],
             [0.032, 0.027, 0.011], HAIR_L if i % 2 else HAIR, head,
             sides=10)
    for s, side in ((-1, "L"), (1, "R")):
        for k in range(4):             # yarn strands down the sides
            x0 = s * (0.185 + k * 0.016)
            curve_tube(f"HairStrand{side}{k}",
                       [(x0, -0.06 + k * 0.045, 1.34),
                        (x0 + s * 0.035, -0.05 + k * 0.05, 1.16),
                        (x0 + s * 0.020, -0.03 + k * 0.05, 0.99),
                        (x0 + s * 0.040, -0.02 + k * 0.05, 0.86)],
                       0.021 - k * 0.002, HAIR if k % 2 else HAIR_L,
                       head, taper=0.45)
    ellipsoid("Bun", (0, 0.155, 1.435), (0.115, 0.105, 0.105), HAIR, head)
    for i in range(5):                 # bun yarn wraps
        a = i / 5 * math.pi
        torus(f"BunWrap{i}", (0, 0.155, 1.435), 0.108, 0.016,
              HAIR_L if i % 2 else HAIR, head,
              rot=(a, math.radians(90), 0), scale=(1, 1, 0.95))
    torus("HairTie", (0, 0.135, 1.375), 0.075, 0.020, SCARF, head,
          rot=(math.radians(55), 0, 0))
    curve_tube("LooseStrand", [(0.10, -0.14, 1.36), (0.16, -0.17, 1.24),
                               (0.145, -0.16, 1.13)], 0.011, HAIR_L, head,
               taper=0.4)
    # tiny sprout hairpin (foreshadow)
    ellipsoid("HairpinLeaf", (-0.165, -0.10, 1.36), (0.035, 0.012, 0.020),
              SPROUT, head, rot=(0, 0, math.radians(35)))
    return J

def build_fox():
    root = empty("FoxRoot"); J = {"root": root}
    body = empty("FoxBody", (0, 0, 0.34), root); J["body"] = body
    ellipsoid("FoxTorso", (0, 0.02, 0.36), (0.155, 0.255, 0.150), FOX, body)
    ellipsoid("FoxChest", (0, -0.17, 0.32), (0.115, 0.10, 0.125), FOX_C, body)
    torus("FoxCollar", (0, -0.20, 0.44), 0.105, 0.028, SCARF, body,
          rot=(math.radians(72), 0, 0))
    head = empty("FoxHead", (0, -0.27, 0.50), body); J["head"] = head
    ellipsoid("FoxSkull", (0, -0.29, 0.52), (0.150, 0.140, 0.135), FOX, head)
    ellipsoid("FoxCheekL", (-0.105, -0.36, 0.46), (0.065, 0.07, 0.07), FOX_C, head)
    ellipsoid("FoxCheekR", (0.105, -0.36, 0.46), (0.065, 0.07, 0.07), FOX_C, head)
    cyl("FoxSnout", (0, -0.435, 0.475), 0.075, 0.16, FOX_C, head,
        rot=(math.radians(90), 0, 0), r2=0.038, verts=20)
    ellipsoid("FoxNose", (0, -0.515, 0.495), (0.030, 0.022, 0.024), PUPIL, head)
    for s, side in ((-1, "L"), (1, "R")):
        ellipsoid(f"FoxEye{side}", (s * 0.068, -0.405, 0.555),
                  (0.026, 0.016, 0.032), PUPIL, head)
        ellipsoid(f"FoxGlint{side}", (s * 0.060, -0.418, 0.572),
                  (0.008, 0.005, 0.010), EYE_W, head)
        ear = empty(f"FoxEar{side}", (s * 0.095, -0.24, 0.63), head)
        J[f"ear{side}"] = ear
        cyl(f"FoxEarMesh{side}", (s * 0.10, -0.24, 0.72), 0.075, 0.20,
            FOX, ear, rot=(0, s * math.radians(-12), 0), r2=0.012, verts=16)
        cyl(f"FoxEarIn{side}", (s * 0.10, -0.285, 0.70), 0.042, 0.14,
            FOX_C, ear, rot=(0, s * math.radians(-12), 0), r2=0.008, verts=12)
    for sx, sy, nm in ((-1, -1, "FL"), (1, -1, "FR"), (-1, 1, "BL"), (1, 1, "BR")):
        leg = empty(f"FoxLeg{nm}", (sx * 0.095, sy * 0.16, 0.26), body)
        J[f"leg{nm}"] = leg
        tube(f"FoxLegMesh{nm}", [(sx * 0.095, sy * 0.16, 0.26),
                                 (sx * 0.10, sy * 0.165, 0.08)],
             [0.045, 0.036], FOX, leg)
        ellipsoid(f"FoxPaw{nm}", (sx * 0.10, sy * 0.165 - 0.035, 0.045),
                  (0.042, 0.060, 0.038), FOX_D, leg)
    tail = empty("FoxTail", (0, 0.27, 0.42), body); J["tail"] = tail
    ellipsoid("Tail1", (0, 0.36, 0.46), (0.095, 0.13, 0.095), FOX, tail,
              rot=(math.radians(-35), 0, 0))
    ellipsoid("Tail2", (0, 0.47, 0.58), (0.105, 0.14, 0.105), FOX, tail,
              rot=(math.radians(-50), 0, 0))
    ellipsoid("TailTip", (0, 0.545, 0.71), (0.085, 0.11, 0.085), FOX_C, tail,
              rot=(math.radians(-55), 0, 0))
    return J

# ------------------------------------------------------------ scene
def pine(x, y, h, seed_i, lantern=False):
    g = empty(f"Pine{seed_i}", (x, y, 0))
    cyl(f"Trunk{seed_i}", (x, y, h * 0.22), 0.09 * h / 3, h * 0.45, BARK, g,
        r2=0.05 * h / 3, verts=14, jitter=0.01)
    # Layered branch tiers, not felt blobs: each level is a flattened
    # inner cone (silhouette mass) + a ring of drooping tapered branch
    # tubes ending in small needle clusters, so the edge reads as
    # separate handmade branches with gaps between tiers.
    levels = 5
    for i in range(levels):
        f = i / (levels - 1)
        z = h * (0.36 + 0.54 * f)
        r = (0.85 - 0.52 * f) * h / 3.0
        tier_mat = PINE[(seed_i + i) % len(PINE)]
        cyl(f"PineTier{seed_i}_{i}", (x, y, z), r * 0.72, r * 0.62,
            tier_mat, g, r2=r * 0.16, verts=18, jitter=0.012)
        branches = 7 if i < levels - 1 else 5
        for k in range(branches):
            aa = (k / branches) * math.pi * 2 + i * 0.45 \
                + random.uniform(-0.12, 0.12)
            dx, dy = math.cos(aa), math.sin(aa) * 0.82
            droop = r * random.uniform(0.20, 0.34)
            tip = (x + dx * r, y + dy * r, z - droop + r * 0.10)
            mid = (x + dx * r * 0.55, y + dy * r * 0.55, z + r * 0.06)
            tube(f"PineBranch{seed_i}_{i}_{k}",
                 [(x + dx * r * 0.12, y + dy * r * 0.12, z + r * 0.16),
                  mid, tip],
                 [r * 0.13, r * 0.10, r * 0.035],
                 PINE[(seed_i + i + k) % len(PINE)], g, sides=7)
            ico(f"PineNeedles{seed_i}_{i}_{k}",
                (tip[0], tip[1], tip[2] + r * 0.05),
                (r * 0.30, r * 0.24, r * 0.15),
                PINE[(seed_i + i + k + 1) % len(PINE)], g,
                subdiv=2, jitter=0.24)
        # felt moss dusting on top of lower tiers only
        if i < 3:
            ico(f"PineDust{seed_i}_{i}", (x + r * 0.30, y - r * 0.34, z + r * 0.30),
                (r * 0.36, r * 0.26, r * 0.13), PINE[(seed_i + i + 2) % len(PINE)],
                g, subdiv=2, jitter=0.2)
    if lantern:
        lx, ly, lz = x + 0.55, y - 0.35, h * 0.52
        tube(f"LantString{seed_i}", [(x + 0.2, y - 0.1, h * 0.62),
                                     (lx, ly, lz + 0.16)], 0.008, BARK_D, g,
             sides=6)
        ellipsoid(f"LantGlobe{seed_i}", (lx, ly, lz), (0.085, 0.085, 0.10),
                  LANT, g)
        cyl(f"LantCap{seed_i}", (lx, ly, lz + 0.115), 0.055, 0.035, BARK_D, g,
            r2=0.03, verts=12)
        light_obj(f"LantLight{seed_i}", (lx, ly - 0.15, lz),
                  (1.0, 0.62, 0.28), 2.2, size=0.12, kind='POINT')
    return g

def fern(x, y, s, idx):
    g = empty(f"Fern{idx}", (x, y, 0.02))
    for i in range(7):
        a = i / 7 * math.pi * 2 + idx
        dx, dy = math.cos(a) * 0.30 * s, math.sin(a) * 0.24 * s
        curve_tube(f"FernFrond{idx}_{i}",
                   [(x, y, 0.03), (x + dx * 0.55, y + dy * 0.55, 0.20 * s),
                    (x + dx, y + dy, 0.13 * s)],
                   0.030 * s, PINE[idx % len(PINE)], g, taper=0.25)
    return g

def mushroom(x, y, s, idx):
    g = empty(f"Mush{idx}", (x, y, 0.02))
    cyl(f"MushStem{idx}", (x, y, 0.09 * s), 0.045 * s, 0.18 * s, MUSH_C, g,
        r2=0.032 * s, verts=14)
    cap = ellipsoid(f"MushCap{idx}", (x, y, 0.20 * s),
                    (0.13 * s, 0.13 * s, 0.085 * s), MUSH_R, g)
    for i in range(5):
        a = random.uniform(0, 6.28); r = random.uniform(0.02, 0.09) * s
        ellipsoid(f"MushDot{idx}_{i}",
                  (x + math.cos(a) * r, y + math.sin(a) * r,
                   0.20 * s + 0.075 * s * math.cos(r / (0.13 * s) * 1.2)),
                  (0.018 * s, 0.018 * s, 0.010 * s), MUSH_C, g)
    return g

def build_scene():
    S = {}
    # world: deep teal night
    world = bpy.data.worlds.new("Night"); scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.015, 0.05, 0.055, 1)
    bg.inputs["Strength"].default_value = 0.55
    # diorama wooden slice base
    cyl("BaseSlice", (0, 0.35, -0.30), 3.45, 0.42, WOOD, verts=48)
    torus("BaseRim", (0, 0.35, -0.10), 3.42, 0.075, BARK_D, scale=(1, 0.82, 0.7))
    for i, r in enumerate((2.9, 2.3, 1.6)):   # growth rings on slice edge
        torus(f"Ring{i}", (0, 0.35, -0.095), r, 0.016, WOOD_D,
              scale=(1, 0.82, 0.5))
    # moss mound
    mound = ico("MossMound", (0, 0.35, -0.52), (3.35, 2.70, 0.60), MOSS,
                subdiv=4, jitter=0.05)
    ico("MossBumpL", (-1.7, 0.9, -0.18), (1.15, 0.9, 0.34), MOSS_D,
        subdiv=3, jitter=0.1)
    ico("MossBumpR", (1.85, 1.0, -0.16), (1.25, 0.95, 0.36), MOSS_D,
        subdiv=3, jitter=0.1)
    # stone path (foreground centre -> seed)
    path_pts = [(-0.15, -2.05), (0.05, -1.55), (-0.08, -1.08), (0.14, -0.62),
                (0.38, -0.30), (0.55, -0.02)]
    for i, (x, y) in enumerate(path_pts):
        ico(f"PathStone{i}", (x, y, 0.015), (0.24 - i * 0.014, 0.19, 0.06),
            STONE, subdiv=3, jitter=0.14, rot=(0, 0, random.uniform(0, 3)))
    # backdrop gradient plane + moon + silhouette pines
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 7.5, 3.2),
                                     rotation=(1.5708, 0, 0))
    bp = bpy.context.object; bp.name = "Backdrop"
    bm = bpy.data.materials.new("BackdropMat"); bm.use_nodes = True
    nt = bm.node_tree; bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 1.0
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.18
    ramp.color_ramp.elements[0].color = (0.05, 0.24, 0.23, 1)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = (0.006, 0.035, 0.09, 1)
    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.85
    bp.data.materials.append(bm)
    cyl("Moon", (2.95, 6.9, 4.55), 0.62, 0.05, MOON,
        rot=(math.radians(90), 0, 0), verts=40)
    cyl("MoonHalo", (2.95, 7.0, 4.55), 0.85, 0.03,
        mat("halo", (0.9, 0.85, 0.65), 1, "smooth",
            emit=(0.9, 0.82, 0.6), emit_s=0.25),
        rot=(math.radians(90), 0, 0), verts=40)
    sil = mat("silhouette", (0.02, 0.10, 0.10), 1, "smooth")
    for i, (x, h) in enumerate([(-3.4, 3.6), (-2.5, 4.4), (2.6, 4.2),
                                (3.5, 3.4), (1.7, 3.0), (-1.2, 2.8)]):
        cyl(f"SilTrunk{i}", (x, 5.2, h * 0.2), 0.07, h * 0.4, sil, verts=8)
        cyl(f"SilPine{i}", (x, 5.2, h * 0.62), h * 0.24, h * 0.85, sil,
            r2=0.03, verts=10)
    # hero pines (layered miniature set)
    pine(-2.35, 1.55, 3.9, 0, lantern=True)
    pine(2.45, 1.70, 4.2, 1, lantern=True)
    pine(-1.45, 2.45, 3.1, 2)
    pine(1.55, 2.60, 3.4, 3)
    pine(-3.05, 0.55, 2.9, 4)
    pine(3.10, 0.45, 3.0, 5)
    pine(0.15, 3.15, 3.7, 6)
    pine(-2.75, -0.85, 2.2, 7)          # foreground framing
    pine(2.85, -0.95, 2.35, 8, lantern=True)
    # arching branch + hanging lanterns over the path
    curve_tube("ArchBranch", [(-2.3, 1.3, 2.55), (-1.1, 0.9, 3.05),
                              (0.2, 0.75, 3.18), (1.4, 0.95, 2.95),
                              (2.4, 1.45, 2.45)], 0.075, BARK, taper=0.6)
    S["lanterns"] = []
    for i, (x, y, z) in enumerate([(-1.05, 0.82, 2.55), (0.25, 0.68, 2.62),
                                   (1.35, 0.88, 2.48)]):
        g = empty(f"HangLant{i}", (x, y, z + 0.42))
        tube(f"HangString{i}", [(x, y, z + 0.42), (x, y, z + 0.13)],
             0.008, BARK_D, g, sides=6)
        ellipsoid(f"HangGlobe{i}", (x, y, z), (0.105, 0.105, 0.125), LANT, g)
        cyl(f"HangCap{i}", (x, y, z + 0.14), 0.065, 0.04, BARK_D, g,
            r2=0.035, verts=12)
        torus(f"HangBand{i}", (x, y, z), 0.105, 0.012, BARK_D, g,
              scale=(1, 1, 0.6))
        light_obj(f"HangLight{i}", (x, y - 0.2, z), (1.0, 0.62, 0.28),
                  3.0, size=0.14, kind='POINT')
        S["lanterns"].append(g)
    # ferns, mushrooms, flowers, grass
    for i, (x, y, s) in enumerate([(-1.9, -0.5, 1.1), (2.0, -0.35, 1.2),
                                   (-1.25, 0.75, 0.9), (1.35, 0.85, 1.0),
                                   (-2.5, 0.9, 1.3), (2.6, 1.0, 1.25),
                                   (-0.85, -1.35, 0.8), (1.15, -1.25, 0.85)]):
        fern(x, y, s, i)
    for i, (x, y, s) in enumerate([(-1.55, -0.95, 1.15), (-1.30, -0.78, 0.7),
                                   (1.75, -0.85, 1.0), (2.15, 0.25, 0.8),
                                   (-2.2, 0.15, 0.9), (1.05, 1.15, 0.65)]):
        mushroom(x, y, s, i)
    for i in range(70):                # felt flowers
        a = random.uniform(0, 6.28); r = random.uniform(0.7, 2.9)
        x, y = math.cos(a) * r, 0.35 + math.sin(a) * r * 0.72
        if abs(x) < 0.55 and y < 0.2:  # keep path clear
            continue
        tube(f"FlowerStem{i}", [(x, y, 0.0), (x, y, 0.10)], 0.008,
             PINE[1], sides=5)
        ellipsoid(f"Flower{i}", (x, y, 0.13), (0.035, 0.035, 0.028),
                  FLOWER[i % 4], seg=12, rings=8)
    # merged grass blades (one mesh, handmade felt tufts)
    verts, faces = [], []
    for i in range(900):
        a = random.uniform(0, 6.28); r = math.sqrt(random.uniform(0, 1)) * 3.05
        x, y = math.cos(a) * r, 0.35 + math.sin(a) * r * 0.75
        if abs(x - 0.1) < 0.42 and y < 0.25:
            continue
        h = random.uniform(0.045, 0.11); w = 0.013
        lean = random.uniform(-0.05, 0.05)
        base = len(verts)
        verts += [(x - w, y, 0.0), (x + w, y, 0.0), (x + lean, y, h)]
        faces.append((base, base + 1, base + 2))
    me = bpy.data.meshes.new("Grass"); me.from_pydata(verts, [], faces)
    me.update()
    grass = bpy.data.objects.new("Grass", me)
    scene.collection.objects.link(grass); grass.data.materials.append(PINE[3])
    # glowing seed + sprout (animated)
    seed = empty("Seed", (0.62, -0.18, 0.10)); S["seed"] = seed
    ellipsoid("SeedBody", (0.62, -0.18, 0.10), (0.055, 0.048, 0.075), SEED, seed)
    ellipsoid("SeedCap", (0.62, -0.18, 0.165), (0.045, 0.040, 0.030), SATCH, seed)
    S["seed_light"] = light_obj("SeedLight", (0.62, -0.38, 0.22),
                                (1.0, 0.66, 0.25), 1.6, size=0.10, kind='POINT')
    sprout = empty("Sprout", (0.62, -0.18, 0.16), seed); S["sprout"] = sprout
    curve_tube("SproutStem", [(0.62, -0.18, 0.16), (0.615, -0.18, 0.30),
                              (0.63, -0.18, 0.42)], 0.016, SPROUT, sprout,
               taper=0.6)
    ellipsoid("LeafL", (0.545, -0.18, 0.45), (0.085, 0.022, 0.040), SPROUT,
              sprout, rot=(0, 0, math.radians(38)))
    ellipsoid("LeafR", (0.715, -0.18, 0.46), (0.085, 0.022, 0.040), SPROUT,
              sprout, rot=(0, 0, math.radians(-38)))
    ellipsoid("SproutBud", (0.63, -0.18, 0.50), (0.035, 0.032, 0.045), SEED,
              sprout)
    sprout.scale = (0.001, 0.001, 0.001)
    # fireflies
    S["fireflies"] = []
    for i in range(34):
        x = random.uniform(-2.6, 2.6); y = random.uniform(-1.2, 2.2)
        z = random.uniform(0.25, 2.1)
        f = ellipsoid(f"Firefly{i}", (x, y, z), (0.014, 0.014, 0.014),
                      FIREFLY, seg=10, rings=8)
        S["fireflies"].append((f, (x, y, z), random.uniform(0, 6.28)))
    # lights: warm key, moon rim, soft fill
    light_obj("KeyWarm", (-3.2, -4.2, 3.6), (1.0, 0.78, 0.55), 260,
              size=3.0, target=(0, 0, 0.9))
    light_obj("MoonRim", (-2.4, 4.5, 4.2), (0.55, 0.75, 1.0), 320,
              size=2.5, target=(0, 0, 1.0))
    light_obj("FillCool", (3.4, -3.6, 1.8), (0.45, 0.65, 0.80), 70,
              size=3.0, target=(0, 0, 0.8))
    return S

# ------------------------------------------------------------ animation
def clamp01(x): return max(0.0, min(1.0, x))
def smooth(x):
    x = clamp01(x); return x * x * (3 - 2 * x)
def seg(t, a, b): return smooth((t - a) / (b - a))
def lerp(a, b, f): return a + (b - a) * f
def lerp3(a, b, f): return tuple(lerp(a[i], b[i], f) for i in range(3))

def key(obj, frame, loc=None, rot=None, scale=None):
    if loc is not None:
        obj.location = loc; obj.keyframe_insert("location", frame=frame)
    if rot is not None:
        obj.rotation_euler = rot; obj.keyframe_insert("rotation_euler", frame=frame)
    if scale is not None:
        obj.scale = scale; obj.keyframe_insert("scale", frame=frame)

def animate(G, F, S, cam, cam_target):
    scene.frame_start = 1; scene.frame_end = NFRAMES
    scene.render.fps = FPS
    girl_start, girl_stop = (-1.95, 0.62, 0.02), (0.20, -0.02, 0.02)
    fox_start, fox_stop = (-2.55, 1.02, 0.02), (-0.52, 0.28, 0.02)
    seed_ground = (0.62, -0.18, 0.10)
    for fr in range(1, NFRAMES + 1):
        t = (fr - 1) / FPS
        rng = random.Random(9000 + fr)   # handmade stop-motion jitter
        jit = lambda a: rng.uniform(-a, a)
        # ---- girl root path + yaw
        walk_f = seg(t, 0.15, 2.65)
        pos = lerp3(girl_start, girl_stop, walk_f)
        pos = (pos[0], pos[1] - 0.18 * math.sin(walk_f * math.pi), pos[2])
        walking = 1.0 - seg(t, 2.45, 2.85)
        phase = walk_f * 22.0            # stride phase from distance
        bob = abs(math.sin(phase)) * 0.035 * walking
        crouch = seg(t, 3.25, 3.95) * (1 - seg(t, 4.55, 5.25))
        yaw = math.radians(lerp(71, 30, seg(t, 2.3, 3.1)))
        yaw = lerp(yaw, math.radians(10), seg(t, 6.9, 7.6))
        key(G["root"], fr,
            loc=(pos[0], pos[1], pos[2] + bob - 0.13 * crouch + jit(0.002)),
            rot=(jit(0.004), jit(0.004), yaw + jit(0.005)))
        # hips sway / bend toward seed
        bend = 0.42 * crouch + 0.10 * seg(t, 2.8, 3.3) * (1 - seg(t, 4.6, 5.3))
        key(G["hips"], fr, loc=(0, 0, 0.62),
            rot=(bend + jit(0.005),
                 math.sin(phase) * 0.05 * walking,
                 math.sin(phase) * 0.045 * walking))
        # legs: walk swing, then crouch fold
        for side, ph in (("L", 0.0), ("R", math.pi)):
            swing = math.sin(phase + ph) * 0.62 * walking
            hip_r = -swing - 0.85 * crouch
            knee_r = max(0.0, -math.cos(phase + ph)) * 0.75 * walking \
                + 1.15 * crouch
            key(G[f"hip{side}"], fr, rot=(hip_r, 0, 0))
            key(G[f"knee{side}"], fr, rot=(knee_r, 0, 0))
        # arms: counter-swing -> reach (R) -> cradle seed (both)
        reach = seg(t, 3.35, 4.15) * (1 - seg(t, 4.5, 5.2))
        cradle = seg(t, 4.65, 5.35)
        for side, ph in (("L", math.pi), ("R", 0.0)):
            swing = math.sin(phase + ph) * 0.5 * walking
            sh_x = swing * 0.8
            sh_z = math.radians(-7 if side == "L" else 7)
            el_x = -0.25 - 0.2 * walking
            if side == "R":
                sh_x = lerp(sh_x, -1.85, reach)   # reach down-forward
                el_x = lerp(el_x, -0.15, reach)
            # Cradle (measured in Blender, frame 74): palms ~0.18 apart
            # cupping the seed, vs ~0.56 apart with the old sh_y twist.
            # Inward shoulder adduction (sh_z) does the narrowing.
            sh_x = lerp(sh_x, -0.65, cradle)      # hands up cradling
            el_x = lerp(el_x, -0.60, cradle)
            sh_y = 0.0
            sgn = -1 if side == "L" else 1
            sh_z = lerp(sh_z, -sgn * 0.50, cradle)
            key(G[f"sh{side}"], fr, rot=(sh_x + jit(0.006), sh_y, sh_z))
            key(G[f"el{side}"], fr, rot=(el_x, 0, 0))
            key(G[f"wr{side}"], fr, rot=(-0.3 * cradle, 0, 0))
        # head acting: eyes first, then head; down at seed, up in wonder
        look_down = seg(t, 2.75, 3.25) * (1 - seg(t, 4.7, 5.4))
        wonder = seg(t, 5.5, 6.3) * (1 - seg(t, 6.9, 7.6))
        head_pitch = 0.38 * look_down - 0.30 * wonder \
            + math.sin(phase * 0.5) * 0.03 * walking
        head_yaw = -0.18 * look_down + 0.10 * wonder
        key(G["head"], fr, rot=(head_pitch + jit(0.007), jit(0.005),
                                head_yaw + jit(0.007)))
        for side in ("L", "R"):
            ex = ( -0.080 if side == "L" else 0.080)
            key(G[f"eye{side}"], fr,
                loc=(ex + 0.012 * look_down, -0.160,
                     0.225 - 0.020 * look_down + 0.016 * wonder))
            blink = 1.0 if (fr % 37 in (0, 1) or fr in (66, 67)) else 0.0
            lid = G[f"lid{side}"]
            key(lid, fr, loc=(0, -0.002, 0.043 - 0.038 * blink),
                scale=(1, 1, 1 + 1.15 * blink))
        smile = 1.0 + 0.45 * seg(t, 6.8, 7.5) + 0.25 * wonder
        key(G["mouth"], fr, scale=(smile, 1 + 0.7 * wonder, 1))
        key(G["scarf"], fr, loc=(0, 0, 0.37),
            rot=(math.sin(t * 2.6 - 0.7) * 0.06 * (0.4 + walking),
                 0, math.sin(t * 2.2) * 0.05 * (0.4 + walking)))
        # ---- fox: trot in, sit, watch, ear twitch, tail wag
        fox_f = seg(t, 0.35, 2.95)
        fpos = lerp3(fox_start, fox_stop, fox_f)
        fox_walk = 1.0 - seg(t, 2.8, 3.2)
        fphase = fox_f * 30.0
        sit = seg(t, 3.15, 3.75)
        fyaw = math.radians(lerp(68, 24, seg(t, 2.7, 3.5)))
        key(F["root"], fr,
            loc=(fpos[0], fpos[1],
                 fpos[2] + abs(math.sin(fphase)) * 0.03 * fox_walk
                 - 0.05 * sit),
            rot=(jit(0.005), jit(0.005), fyaw + jit(0.006)))
        key(F["body"], fr, loc=(0, 0, 0.34),
            rot=(-0.48 * sit + math.sin(fphase) * 0.04 * fox_walk, 0,
                 math.sin(fphase) * 0.03 * fox_walk))
        for nm, ph in (("FL", 0), ("BR", 0), ("FR", math.pi), ("BL", math.pi)):
            trot = math.sin(fphase + ph) * 0.7 * fox_walk
            fold = (0.9 if nm[0] == "B" else -0.15) * sit
            key(F[f"leg{nm}"], fr, rot=(-trot + fold, 0, 0))
        fox_look = seg(t, 3.0, 3.6)
        key(F["head"], fr,
            rot=(0.22 * fox_look * (1 - wonder) - 0.28 * wonder + jit(0.008),
                 0, 0.16 * math.sin(t * 1.4) * (1 - fox_walk) + jit(0.008)))
        twitch = 1.0 if fr in (44, 45, 78) else 0.0
        key(F["earL"], fr, rot=(0, 0, 0.35 * twitch))
        key(F["earR"], fr, rot=(0, 0, -0.1 * twitch))
        wag = 0.18 + 0.5 * seg(t, 5.6, 6.4)
        key(F["tail"], fr, rot=(0, 0, math.sin(t * 7.0) * wag))
        # ---- seed: ground -> hand -> cradle; sprout grows
        pick = seg(t, 4.15, 4.75); lift = seg(t, 4.75, 5.45)
        spos = lerp3(seed_ground, (0.52, -0.30, 0.42), pick)
        # Seed rests between the cradled palms: target tracks the girl's
        # facing (yaw 30deg -> 10deg) instead of a fixed off-centre point
        # the hands never actually reach.
        cradle_pos = (pos[0] + math.sin(yaw) * 0.42,
                      pos[1] - math.cos(yaw) * 0.42, 0.72)
        spos = lerp3(spos, cradle_pos, lift)
        pulse = 1.0 + 0.10 * math.sin(t * 6.0)
        key(S["seed"], fr, loc=spos,
            rot=(0.15 * pick, 0, 0.3 * lift),
            scale=(pulse, pulse, pulse))
        grow = seg(t, 5.65, 6.85)
        gs = max(0.001, grow * (1.12 if 6.6 < t < 7.0 else 1.0))
        key(S["sprout"], fr, scale=(gs, gs, gs * 0.55),
            rot=(0, 0, math.sin(t * 3.0) * 0.06 * grow))
        sl = S["seed_light"]
        key(sl, fr, loc=(spos[0], spos[1] - 0.22, spos[2] + 0.14))
        sl.data.energy = 1.4 + 2.6 * lift + 3.2 * grow \
            + 0.5 * math.sin(t * 6.0)
        sl.data.keyframe_insert("energy", frame=fr)
        # lanterns sway, fireflies drift + rise at sprout
        for i, g in enumerate(S["lanterns"]):
            key(g, fr, rot=(math.sin(t * 1.7 + i * 2.1) * 0.07, 0,
                            math.cos(t * 1.4 + i * 1.7) * 0.06))
        for fobj, base, ph in S["fireflies"]:
            rise = grow * 0.55
            key(fobj, fr, loc=(
                base[0] + math.sin(t * 0.9 + ph) * 0.22
                + (0.40 - base[0]) * grow * 0.35,
                base[1] + math.cos(t * 0.7 + ph) * 0.16,
                base[2] + math.sin(t * 1.3 + ph * 2) * 0.12 + rise))
        # camera: wide miniature -> medium close, gentle arc
        cf = seg(t, 0.0, 7.4)
        cpos = lerp3((0.35, -7.9, 2.65), (0.72, -4.35, 1.72), cf)
        cpos = (cpos[0] + math.sin(cf * math.pi) * 0.35, cpos[1], cpos[2])
        key(cam, fr, loc=cpos)
        key(cam_target, fr, loc=lerp3((-0.25, 0.35, 1.02),
                                      (0.28, -0.12, 0.92), cf))
    # stop-motion: constant interpolation everywhere (held poses)
    for obj in bpy.data.objects:
        ad = obj.animation_data
        if ad and ad.action:
            for fc in _all_fcurves(ad.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'CONSTANT'
    for ld in bpy.data.lights:
        ad = ld.animation_data
        if ad and ad.action:
            for fc in _all_fcurves(ad.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'CONSTANT'

def _all_fcurves(action):
    fcs = []
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        return list(action.fcurves)
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for cb in getattr(strip, "channelbags", []):
                fcs.extend(cb.fcurves)
    return fcs

# ------------------------------------------------------------ render
def setup_render(res_x, res_y, samples):
    scene.render.engine = 'CYCLES'
    cy = scene.cycles
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.16
    cy.use_denoising = True
    cy.denoiser = 'OPENIMAGEDENOISE'
    cy.max_bounces = 5; cy.diffuse_bounces = 3; cy.glossy_bounces = 3
    cy.transmission_bounces = 0; cy.volume_bounces = 0
    cy.transparent_max_bounces = 2
    cy.use_light_tree = True
    cy.device = 'CPU'
    scene.render.resolution_x = res_x; scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True

def build_all():
    reset_scene(seed=20261230)
    G = build_girl(); F = build_fox(); S = build_scene()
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
    animate(G, F, S, cam, cam_target)
    return G, F, S, cam

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    G, F, S, cam = build_all()
    bpy.ops.wm.save_as_mainfile(
        filepath=os.path.join(OUT, "xsx-leap-seedkeeper.blend"))
    if MODE == "still":
        setup_render(540, 960, 24)
        for fr, nm in ((30, "leap-still-walk"), (62, "leap-still-cradle"),
                       (84, "leap-still-sprout"), (95, "leap-still-final")):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(OUT, nm + ".png")
            bpy.ops.render.render(write_still=True)
            print("RENDERED", nm, flush=True)
    elif MODE == "anim":
        setup_render(360, 640, 3)
        fdir = os.path.join(OUT, "frames"); os.makedirs(fdir, exist_ok=True)
        scene.render.filepath = os.path.join(fdir, "f_")
        bpy.ops.render.render(animation=True)
        print("ANIM DONE", flush=True)
    elif MODE == "quick":
        setup_render(405, 720, 8)
        for fr, nm in ((30, "leap-quick-walk"), (95, "leap-quick-final")):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(OUT, nm + ".png")
            bpy.ops.render.render(write_still=True)
            print("RENDERED", nm, flush=True)
    elif MODE == "hero":
        setup_render(720, 1280, 32)
        scene.frame_set(88)
        scene.render.filepath = os.path.join(OUT, "leap-hero.png")
        bpy.ops.render.render(write_still=True)
        print("HERO DONE", flush=True)
    print("OBJECTS", len(bpy.data.objects))
