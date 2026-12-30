"""XSX batch7 hero (part B): skyline detail + character_v6 kite shot.
120 frames / 4.0s, 405x720 Cycles simp 2spp OIDN (same render recipe
as batch5; hero mp4 upscaled to 720x1280 by the shorts script).
Changes vs batch5 (sky gradient/clouds/animation beats unchanged):
- Skyline rebuilt as 3 depth layers (far/mid/near, atmospheric
  perspective) with hand-varied widths/heights/gaps instead of one row
  of flat slabs. Lit-window grids (warm/pale/cool, dimmer with depth,
  plus faint unlit panes) as merged quad meshes per material.
- Rooftop silhouettes: parapet lips, setback tiers, antennas with red
  beacons, water towers (legs + tank + cone roof), bulkheads/AC boxes.
- String lights now hang from catenary wires (bevelled curves) on
  poles: main span across the parapet + a receding right-side span,
  each bulb on a drop stem with a socket.
- Sun warmer: deeper orange disc/halo/backdrop glow, warmer key light
  (batch5 sun read pale peach / moon-like).
- Both characters use character_v6 (v3 body + v4 face overlay);
  front three-quarter acting beats unchanged from batch4/5.
Pass 2 (stills inspected): pass-1 halo read as a big pale moon disc
and pale windows blew white under AgX, so sun/halo/glow pushed
deeper orange at lower strength, halo shrunk/softened, pale+warm
windows dimmed, unlit panes darkened, near water tower moved from
behind the lead's head to the right building where it silhouettes.
Continuing work, not finished.
Run: blender -b --python hero_batch7.py -- <kite7|still-kite7>
"""
import bpy, math, os, sys, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_v6 import build_detective_v6
from mathutils import Vector

if __name__ != "__main__":
    raise ImportError(
        "hero_batch7.py is script-only: it builds/renders/saves at top "
        "level. Run: blender -b --python hero_batch7.py. Importing "
        "must never delete or mutate the scene.")

SHOT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "still-kite7"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero7")
os.makedirs(OUT, exist_ok=True)
FRAMES = 120
SUN_POS = (-2.0, 9.2, 2.65)           # visible above skyline, left
GLOW_CENTRE = (-2.65, 14.0, 3.35)     # sun ray extended onto backdrop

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


def sphere(name, loc, radii, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc, rotation=rot,
                                         segments=24, ring_count=16)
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


# ------------------------------------------------------------------ sky
def _math(nt, op, a=None, b=None):
    n = nt.nodes.new("ShaderNodeMath"); n.operation = op
    if a is not None:
        if isinstance(a, (int, float)): n.inputs[0].default_value = a
        else: nt.links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, (int, float)): n.inputs[1].default_value = b
        else: nt.links.new(b, n.inputs[1])
    return n


def _vmath(nt, op, a=None, b=None, scale=None):
    n = nt.nodes.new("ShaderNodeVectorMath"); n.operation = op
    if a is not None: nt.links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, tuple): n.inputs[1].default_value = b
        else: nt.links.new(b, n.inputs[1])
    if scale is not None:
        if isinstance(scale, (int, float)): n.inputs["Scale"].default_value = scale
        else: nt.links.new(scale, n.inputs["Scale"])
    return n


def _maprange(nt, value, fmin, fmax, tmin, tmax):
    n = nt.nodes.new("ShaderNodeMapRange"); n.clamp = True
    n.inputs["From Min"].default_value = fmin
    n.inputs["From Max"].default_value = fmax
    n.inputs["To Min"].default_value = tmin
    n.inputs["To Max"].default_value = tmax
    nt.links.new(value, n.inputs["Value"])
    return n


def _ramp(nt, fac, stops):
    n = nt.nodes.new("ShaderNodeValToRGB")
    n.color_ramp.elements[0].position, n.color_ramp.elements[0].color = stops[0]
    n.color_ramp.elements[1].position, n.color_ramp.elements[1].color = stops[-1]
    for pos, col in stops[1:-1]:
        e = n.color_ramp.elements.new(pos); e.color = col
    nt.links.new(fac, n.inputs["Fac"])
    return n


def sky_gradient():
    """Dusk sky on a backdrop plane, shaded by WORLD position so the
    gradient, sun glow and stars sit at authored heights. Batch7:
    warmer amber horizon + stronger orange glow around the sun."""
    w = bpy.data.worlds.new("DuskSky"); scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.012, 0.020, 0.060, 1)  # match top
    bg.inputs["Strength"].default_value = 0.85
    m = bpy.data.materials.new("SkyGrad7"); m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    out = nt.nodes["Material Output"]
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
    # vertical gradient over the visible band (skyline ~z1.6 to top ~z7)
    fac = _maprange(nt, sep.outputs["Z"], 0.3, 7.4, 0.0, 1.0)
    ramp = _ramp(nt, fac.outputs["Result"], [
        (0.00, (0.88, 0.34, 0.06, 1)),    # amber horizon (warmer, b6)
        (0.20, (0.50, 0.16, 0.105, 1)),   # rose
        (0.42, (0.20, 0.09, 0.19, 1)),    # mauve violet
        (0.68, (0.055, 0.06, 0.16, 1)),   # indigo
        (1.00, (0.012, 0.020, 0.060, 1))])  # deep top
    # radial glow around the sun (wider + deeper orange, b6)
    diff = _vmath(nt, 'SUBTRACT', geo.outputs["Position"], GLOW_CENTRE)
    dist = _vmath(nt, 'LENGTH', diff.outputs["Vector"])
    glow_f = _maprange(nt, dist.outputs["Value"], 0.0, 5.8, 1.0, 0.0)
    glow_p = _math(nt, 'POWER', glow_f.outputs["Result"], 1.9)
    glow_col = _vmath(nt, 'SCALE', None, (0.85, 0.24, 0.04),
                      scale=glow_p.outputs["Value"])
    col = _vmath(nt, 'ADD', ramp.outputs["Color"], glow_col.outputs["Vector"])
    # subtle stars, upper sky only, away from the glow
    spos = _vmath(nt, 'SCALE', geo.outputs["Position"], None, scale=3.2)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    noise.inputs["Detail"].default_value = 2.0
    noise.inputs["Roughness"].default_value = 0.6
    nt.links.new(spos.outputs["Vector"], noise.inputs["Vector"])
    star_ramp = _ramp(nt, noise.outputs["Fac"], [
        (0.74, (0, 0, 0, 1)), (0.80, (1, 1, 1, 1)), (1.0, (1, 1, 1, 1))])
    upper = _maprange(nt, sep.outputs["Z"], 3.9, 6.4, 0.0, 0.5)
    star_a = _math(nt, 'MULTIPLY', upper.outputs["Result"],
                   _math(nt, 'SUBTRACT', 1.0,
                         _math(nt, 'MULTIPLY', glow_p.outputs["Value"], 0.85)
                         .outputs["Value"]).outputs["Value"])
    star_col = _vmath(nt, 'MULTIPLY', star_ramp.outputs["Color"],
                      (0.55, 0.65, 0.90))
    star_col = _vmath(nt, 'SCALE', star_col.outputs["Vector"], None,
                      scale=star_a.outputs["Value"])
    col = _vmath(nt, 'ADD', col.outputs["Vector"], star_col.outputs["Vector"])
    nt.links.new(col.outputs["Vector"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 14.0, 4.5),
                                     rotation=(math.radians(90), 0, 0))
    sky = bpy.context.object; sky.name = "SkyBackdrop"
    sky.scale = (28, 19, 1)
    sky.data.materials.append(m)
    sky.visible_shadow = False
    sky.visible_diffuse = False
    sky.visible_glossy = False


def soft_puff_mat(name, warm, cool, opacity, emit_s=0.9, noise_scale=0.85,
                  soft_power=1.9):
    """Layered-cloud material: emission tinted warm underneath / cool on
    top (by surface normal), alpha soft at the silhouette (1-fresnel)
    and broken up by noise so puffs have no hard ellipsoid edge."""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    out = nt.nodes["Material Output"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    nsep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], nsep.inputs["Vector"])
    mixf = _maprange(nt, nsep.outputs["Z"], -0.65, 0.65, 0.0, 1.0)
    ramp = _ramp(nt, mixf.outputs["Result"],
                 [(0.0, (*warm, 1)), (0.55, (*( (warm[i] + cool[i]) / 2
                                                for i in range(3)), 1)),
                  (1.0, (*cool, 1))])
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = emit_s
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    fres = nt.nodes.new("ShaderNodeFresnel")
    fres.inputs["IOR"].default_value = 1.28
    facing = _math(nt, 'SUBTRACT', 1.0, fres.outputs["Fac"])
    soft = _math(nt, 'POWER', facing.outputs["Value"], soft_power)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = noise_scale
    noise.inputs["Detail"].default_value = 3.5
    noise.inputs["Roughness"].default_value = 0.72
    nt.links.new(geo.outputs["Position"], noise.inputs["Vector"])
    dens = _maprange(nt, noise.outputs["Fac"], 0.30, 0.80, 0.30, 1.05)
    alpha = _math(nt, 'MULTIPLY', soft.outputs["Value"], dens.outputs["Result"])
    alpha = _math(nt, 'MULTIPLY', alpha.outputs["Value"], opacity)
    alpha = _math(nt, 'MINIMUM', alpha.outputs["Value"], 0.96)
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(alpha.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m


CLOUD_PALETTES = {
    # (warm underside, cool top) -- lower clusters warmer overall
    "low":  ((0.55, 0.19, 0.09),   (0.16, 0.075, 0.14)),
    "mid":  ((0.37, 0.125, 0.12),  (0.095, 0.065, 0.17)),
    "high": ((0.20, 0.095, 0.145), (0.05, 0.05, 0.13)),
}


def cloud_cluster(idx, centre, scale, palette, opacity, seed, n_puffs=9):
    rng = random.Random(seed)
    warm, cool = CLOUD_PALETTES[palette]
    material = soft_puff_mat(f"Cloud7_{idx}_{palette}", warm, cool, opacity,
                             noise_scale=rng.uniform(0.65, 1.05))
    root = bpy.data.objects.new(f"CloudCluster{idx}", None)
    scene.collection.objects.link(root); root.location = centre
    for i in range(n_puffs):
        # centre-weighted offsets, jittered heights: a lumpy mass, no row
        dx = rng.triangular(-1.25, 1.25, 0.0) * scale
        dz = (rng.uniform(-0.30, 0.34) + 0.20 * (1 - abs(dx) / (1.3 * scale))) * scale
        dy = rng.uniform(-0.45, 0.45) * scale
        sx = rng.uniform(0.40, 0.86) * scale
        sz = sx * rng.uniform(0.40, 0.58)
        puff = sphere(f"Cloud{idx}_{i}", (dx, dy, dz),
                      (sx, 0.38 * scale, sz), material,
                      rot=(rng.uniform(-0.12, 0.12), rng.uniform(-0.10, 0.10),
                           rng.uniform(-0.16, 0.16)))
        puff.parent = root
        puff.visible_shadow = False
        puff.visible_diffuse = False
        puff.visible_glossy = False
    return root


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
    parts = build_detective_v6(scene, M, lambda o: o)
    for o in parts["all_objects"]:
        if "Envelope" in o.name or "EnvSeal" in o.name or "Hat" in o.name:
            o.hide_render = True
    return parts


# ------------------------------------------------------------------ skyline
# Window quads are accumulated per material and built as one merged mesh
# each (hundreds of panes, ~5 objects). Facades face -Y (camera).
WIN_QUADS = {"warm": [], "pale": [], "cool": [], "dim": [], "unlit": []}
WIN_MATS = {}


def _win_mats():
    if WIN_MATS:
        return WIN_MATS
    WIN_MATS.update(
        warm=mat("WinWarm", (0.40, 0.24, 0.09), 0.9,
                 emit=(1.0, 0.55, 0.20), emit_s=1.9),
        pale=mat("WinPale", (0.42, 0.34, 0.20), 0.9,
                 emit=(1.0, 0.70, 0.36), emit_s=1.25),
        cool=mat("WinCool", (0.16, 0.24, 0.34), 0.9,
                 emit=(0.55, 0.74, 1.0), emit_s=1.15),
        dim=mat("WinDim", (0.34, 0.20, 0.09), 0.9,
                emit=(1.0, 0.62, 0.30), emit_s=0.95),
        unlit=mat("WinUnlit", (0.055, 0.052, 0.070), 0.85))
    return WIN_MATS


def add_window(kind, cx, y, cz, w, h):
    WIN_QUADS[kind].append((cx - w / 2, y, cz - h / 2, cx + w / 2, cz + h / 2))


def build_window_meshes():
    mats = _win_mats()
    for kind, quads in WIN_QUADS.items():
        if not quads:
            continue
        verts, faces = [], []
        for x0, y, z0, x1, z1 in quads:
            i = len(verts)
            verts += [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
            faces.append((i, i + 1, i + 2, i + 3))   # normal -Y
        me = bpy.data.meshes.new(f"Windows_{kind}")
        me.from_pydata(verts, [], faces); me.update()
        o = bpy.data.objects.new(f"Windows_{kind}", me)
        scene.collection.objects.link(o)
        o.data.materials.append(mats[kind])
        o.visible_shadow = False
    print("HERO7 WINDOWS", {k: len(v) for k, v in WIN_QUADS.items()}, flush=True)


def antenna(name, x, y, top, h, material, beacon_mat, rng):
    cyl(name, (x, y, top + h / 2), 0.012, h, material, verts=8)
    for j, f in enumerate((0.55, 0.78)):
        box(f"{name}Bar{j}", (x, y, top + h * f),
            (0.16 - 0.05 * j, 0.014, 0.014), material)
    if beacon_mat is not None:
        sphere(f"{name}Beacon", (x, y, top + h + 0.025),
               (0.022, 0.022, 0.022), beacon_mat)


def water_tower(name, x, y, top, material, roof_mat):
    leg_h, tank_r, tank_h = 0.20, 0.165, 0.27
    for sx in (-1, 1):
        for sy in (-1, 1):
            cyl(f"{name}Leg{sx}{sy}",
                (x + sx * tank_r * 0.72, y + sy * tank_r * 0.72, top + leg_h / 2),
                0.014, leg_h + 0.05, material,
                rot=(sy * math.radians(9), -sx * math.radians(9), 0), verts=8)
    cyl(f"{name}Tank", (x, y, top + leg_h + tank_h / 2), tank_r, tank_h,
        material, verts=18)
    bpy.ops.mesh.primitive_cone_add(radius1=tank_r * 1.12, radius2=0.02,
                                    depth=0.15, vertices=18,
                                    location=(x, y, top + leg_h + tank_h + 0.075))
    cone = bpy.context.object; cone.name = f"{name}Roof"
    cone.data.materials.append(roof_mat)


def build_skyline():
    rng = random.Random(16)
    beacon = mat("Beacon", (0.3, 0.02, 0.02), 0.6,
                 emit=(1.0, 0.08, 0.05), emit_s=2.6)
    # (y, depth, facade variants, lit prob, win w/h, row step, buildings)
    # building = (x, width, top z, rooftop kind)
    layers = [
        (9.6, 0.80, [(0.100, 0.082, 0.140), (0.088, 0.074, 0.126),
                     (0.112, 0.090, 0.148)], 0.30, (0.050, 0.075), 0.30, [
            (-4.60, 1.10, 2.60, "bulk"), (-3.55, 0.85, 3.30, "antenna"),
            (-2.75, 0.70, 2.15, "lip"),          # low: sun gap
            (-1.55, 0.90, 2.50, "setback"),
            (-0.55, 0.75, 3.10, "antenna"), (0.45, 1.00, 2.35, "bulk"),
            (1.55, 0.80, 3.35, "antenna"), (2.50, 0.95, 2.70, "setback"),
            (3.60, 0.85, 3.60, "antenna"), (4.65, 1.10, 2.90, "bulk")]),
        (7.7, 0.75, [(0.070, 0.056, 0.102), (0.061, 0.050, 0.092),
                     (0.078, 0.062, 0.110)], 0.34, (0.055, 0.085), 0.27, [
            (-4.20, 1.00, 2.00, "bulk"), (-3.15, 0.80, 2.75, "setback"),
            (-2.25, 0.75, 1.75, "lip"),          # low: sun gap
            (-1.20, 0.95, 2.45, "bulk"), (-0.15, 0.80, 1.90, "lip"),
            (0.85, 0.90, 2.90, "antenna"), (1.95, 0.75, 2.20, "tower"),
            (2.95, 1.05, 3.15, "setback"), (4.15, 0.90, 2.40, "antenna")]),
        (5.95, 0.70, [(0.046, 0.039, 0.068), (0.040, 0.035, 0.060),
                      (0.052, 0.043, 0.074)], 0.38, (0.060, 0.092), 0.25, [
            (-3.90, 1.15, 1.55, "bulk"), (-2.70, 0.95, 2.05, "antenna"),
            (-1.65, 0.85, 1.35, "lip"), (-0.65, 1.00, 1.85, "bulk"),
            (0.50, 0.90, 1.45, "lip"), (1.55, 0.95, 2.15, "tower"),
            (2.75, 1.15, 2.75, "antenna"),        # right framing slab, broken top
            (4.00, 1.00, 1.90, "bulk")]),
    ]
    for li, (y, depth, cols, lit_p, (ww, wh), step, blds) in enumerate(layers):
        facade = [mat(f"City{li}_{i}", c, 0.95) for i, c in enumerate(cols)]
        dark = mat(f"CityDark{li}", tuple(v * 0.72 for v in cols[0]), 0.95)
        front = y - depth / 2
        for bi, (x, w, top, roof) in enumerate(blds):
            m = facade[bi % len(facade)]
            box(f"Bld{li}_{bi}", (x, y, (top - 0.5) / 2), (w, depth, top + 0.5), m)
            # parapet lip on every roof: silhouette edge, not a flat cut
            box(f"Bld{li}_{bi}Lip", (x, y, top + 0.025),
                (w + 0.055, depth + 0.055, 0.05), dark)
            roof_top = top + 0.05
            if roof == "setback":
                tw, th = w * 0.60, rng.uniform(0.30, 0.48)
                tx = x + rng.uniform(-0.10, 0.10)
                box(f"Bld{li}_{bi}Tier", (tx, y + 0.05, roof_top + th / 2),
                    (tw, depth * 0.78, th), m)
                box(f"Bld{li}_{bi}TierLip", (tx, y + 0.05, roof_top + th + 0.02),
                    (tw + 0.045, depth * 0.78 + 0.045, 0.04), dark)
                if rng.random() < 0.7:
                    antenna(f"Ant{li}_{bi}", tx, y + 0.05, roof_top + th + 0.04,
                            rng.uniform(0.30, 0.48), dark,
                            beacon if li < 2 else None, rng)
                # a couple of lit panes on the tier front
                for k in range(3):
                    if rng.random() < 0.65:
                        add_window("dim" if li == 0 else "warm",
                                   tx + rng.uniform(-tw / 3, tw / 3),
                                   y + 0.05 - depth * 0.39 - 0.012,
                                   roof_top + th * rng.uniform(0.3, 0.7), ww, wh)
            elif roof == "antenna":
                antenna(f"Ant{li}_{bi}", x + rng.uniform(-w / 4, w / 4), y,
                        roof_top, rng.uniform(0.38, 0.66), dark,
                        beacon, rng)
                box(f"Bld{li}_{bi}AC", (x - w * 0.24, y, roof_top + 0.07),
                    (0.20, 0.24, 0.14), dark)
            elif roof == "tower":
                water_tower(f"WT{li}_{bi}", x, y, roof_top, dark, m)
            elif roof == "bulk":
                bw = rng.uniform(0.26, 0.40)
                box(f"Bld{li}_{bi}Bulk",
                    (x + rng.uniform(-w / 5, w / 5), y, roof_top + 0.11),
                    (bw, depth * 0.55, 0.22), dark)
                if rng.random() < 0.5:
                    cyl(f"Bld{li}_{bi}Vent",
                        (x - w * 0.28, y, roof_top + 0.09), 0.055, 0.18,
                        dark, verts=12)
            # lit-window grid on the facade
            ncols = max(2, int(w / 0.17))
            xs = [x - (w - 0.20) / 2 + i * (w - 0.20) / max(1, ncols - 1)
                  for i in range(ncols)]
            z = 1.02
            while z < top - 0.16:
                for wx in xs:
                    r = rng.random()
                    if r < lit_p:
                        kind = ("dim" if li == 0 and rng.random() < 0.8 else
                                "warm" if rng.random() < 0.62 else
                                "pale" if rng.random() < 0.72 else "cool")
                        add_window(kind, wx, front - 0.012, z, ww, wh)
                    elif r < lit_p + 0.30:
                        add_window("unlit", wx, front - 0.008, z, ww, wh)
                z += step
    build_window_meshes()


def string_span(name, p0, p1, sag, n_bulbs, bulb_mat, wire_mat, socket_mat,
                bulb_r=0.030):
    """Catenary (parabola approx) wire with bulbs on drop stems."""
    pts = []
    for i in range(25):
        t = i / 24
        p = Vector(p0).lerp(Vector(p1), t)
        p.z -= sag * 4 * t * (1 - t)
        pts.append(p)
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'; cu.bevel_depth = 0.0065; cu.bevel_resolution = 2
    spl = cu.splines.new('POLY'); spl.points.add(len(pts) - 1)
    for sp, p in zip(spl.points, pts):
        sp.co = (*p, 1.0)
    wire = bpy.data.objects.new(name, cu)
    scene.collection.objects.link(wire)
    wire.data.materials.append(wire_mat)
    for i in range(n_bulbs):
        t = (i + 0.5) / n_bulbs
        p = Vector(p0).lerp(Vector(p1), t)
        p.z -= sag * 4 * t * (1 - t)
        drop = 0.075
        cyl(f"{name}Stem{i}", (p.x, p.y, p.z - drop / 2), 0.0035, drop,
            wire_mat, verts=6)
        cyl(f"{name}Sock{i}", (p.x, p.y, p.z - drop - 0.014), 0.013, 0.028,
            socket_mat, verts=10)
        sphere(f"{name}Bulb{i}", (p.x, p.y, p.z - drop - 0.028 - bulb_r * 0.9),
               (bulb_r, bulb_r, bulb_r * 1.28), bulb_mat)


# ------------------------------------------------------------------ set
sky_gradient()
conc = mat("Conc", (0.15, 0.12, 0.105), 0.92)
conc2 = mat("Conc2", (0.19, 0.15, 0.125), 0.9)
box("Roof", (0, 1.5, -0.05), (10, 9, 0.1), conc)
box("Parapet", (0, 3.4, 0.42), (10, 0.28, 0.85), conc2)
box("ParapetCap", (0, 3.4, 0.88), (10, 0.4, 0.07), conc)
box("ParapetL", (-3.2, 0.8, 0.42), (0.28, 5.5, 0.85), conc2)
box("ParapetR", (3.2, 0.8, 0.42), (0.28, 5.5, 0.85), conc2)

build_skyline()
cyl("Tank", (2.35, 2.6, 1.05), 0.55, 1.15, mat("Tank", (0.12, 0.085, 0.065), 0.8), verts=18)
box("Vent", (-2.3, 2.2, 0.35), (0.7, 0.7, 0.7), conc2)
# string lights on catenary wires, anchored to poles (batch5: floating)
bulb = mat("Bulb", (0.5, 0.32, 0.12), 0.6, emit=(1, 0.62, 0.25), emit_s=3.0)
wire_m = mat("Wire", (0.015, 0.013, 0.012), 0.7)
socket_m = mat("Socket", (0.05, 0.04, 0.035), 0.6, metal=0.4)
pole_m = mat("Pole", (0.045, 0.038, 0.034), 0.65, metal=0.3)
for px in (-2.78, 2.78):
    cyl(f"Pole{px}", (px, 2.95, 1.28), 0.022, 2.56, pole_m, verts=10)
    sphere(f"PoleCap{px}", (px, 2.95, 2.58), (0.032, 0.032, 0.032), pole_m)
cyl("PoleR2", (3.12, 0.55, 1.16), 0.022, 2.32, pole_m, verts=10)
sphere("PoleCapR2", (3.12, 0.55, 2.34), (0.032, 0.032, 0.032), pole_m)
string_span("SpanMain", (-2.78, 2.95, 2.56), (2.78, 2.95, 2.56), 0.34, 11,
            bulb, wire_m, socket_m)
string_span("SpanRight", (2.78, 2.95, 2.56), (3.12, 0.55, 2.32), 0.20, 6,
            bulb, wire_m, socket_m, bulb_r=0.027)
# sun: deeper orange disc + larger warm halo (batch5 read pale/moon-like)
halo = sphere("SunHalo", (SUN_POS[0], SUN_POS[1] + 0.35, SUN_POS[2]),
              (0.95, 0.30, 0.95),
              soft_puff_mat("SunHaloM", (0.90, 0.23, 0.035), (0.90, 0.23, 0.035),
                            0.20, emit_s=0.85, noise_scale=0.35, soft_power=3.4))
halo.visible_shadow = halo.visible_diffuse = halo.visible_glossy = False
sun = sphere("Sun", SUN_POS, (0.27, 0.12, 0.27),
             mat("SunM", (0.62, 0.22, 0.04), 1, emit=(1, 0.26, 0.04), emit_s=2.3))
sun.visible_shadow = False
# layered cloud clusters: varied height/depth/opacity, partials at edges
cloud_specs = [
    # centre, scale, palette, opacity, seed, puffs
    ((-2.30, 10.6, 3.00), 0.95, "low",  0.78, 11, 11),  # near sun, warm
    (( 2.20, 11.2, 3.30), 0.85, "low",  0.68, 23, 10),
    (( 0.55, 12.3, 4.95), 1.15, "mid",  0.52, 37, 12),
    ((-2.70, 11.8, 5.55), 0.95, "mid",  0.50, 41, 11),
    (( 2.55, 12.2, 6.05), 1.05, "high", 0.44, 53, 11),
    ((-0.85, 12.7, 6.85), 1.30, "high", 0.38, 67, 12),
    (( 3.45, 10.4, 4.15), 0.70, "mid",  0.56, 71, 9),   # right edge partial
    ((-3.55, 10.9, 4.45), 0.75, "mid",  0.54, 83, 9),   # left edge partial
]
clouds = [cloud_cluster(i, c, s, pal, op, seed, n)
          for i, (c, s, pal, op, seed, n) in enumerate(cloud_specs)]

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

light("SunLight", (-4.5, 3.5, 3.4), (1.0, 0.52, 0.24), 900, 3.0, target=(0, 0.8, 1.0))
light("FaceKey", (-1.6, -2.6, 2.3), (1.0, 0.74, 0.52), 340, 1.6, target=(0, 0.6, 1.45))
light("Fill", (2.6, -3.4, 2.0), (0.50, 0.60, 0.95), 220, 2.5, target=(0, 0.8, 1.0))
light("Rim", (1.5, 4.2, 3.0), (1.0, 0.52, 0.26), 600, 2.0, target=(0, 0.8, 1.2))

cd = bpy.data.cameras.new("Cam"); cd.lens = 40
cd.dof.use_dof = True; cd.dof.aperture_fstop = 3.2; cd.dof.focus_object = root
cam = bpy.data.objects.new("Cam", cd); scene.collection.objects.link(cam)
scene.camera = cam

# ------------------------------------------------------------- animation
# beats unchanged from batch4/5: tense -> climb -> hop/settle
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
    hand = Vector((-0.44 + 0.10 * step + 0.24, 0.62 - 0.34 * step - 0.34,
                   1.52 + 0.34 * climb))
    kp = Vector((kx, ky, kz)); d = kp - hand
    string.location = (hand + kp) / 2
    string.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    string.scale = (1, 1, d.length)
    string.keyframe_insert("location", frame=f)
    string.keyframe_insert("rotation_euler", frame=f)
    string.keyframe_insert("scale", frame=f)

# cloud drift: whole clusters, varied speed, slight rise on the low ones
for i, c in enumerate(clouds):
    bx, by, bz = cloud_specs[i][0]
    key(c, 1, loc=(bx, by, bz))
    key(c, FRAMES, loc=(bx + 0.34 + 0.07 * (i % 4), by,
                        bz + (0.05 if i < 2 else 0.0)))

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
cy.transparent_max_bounces = 8; cy.transmission_bounces = 0; cy.volume_bounces = 0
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
        r.filepath = os.path.join(OUT, f"hero7-kite-still-{tag}.png")
        bpy.ops.render.render(write_still=True)
        print("HERO7 STILL", r.filepath, flush=True)
else:
    d = os.path.join(OUT, "kite7"); os.makedirs(d, exist_ok=True)
    r.filepath = os.path.join(d, "f_")
    bpy.ops.render.render(animation=True)
    print("HERO7 ANIM DONE")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "hero7-kite.blend"))
