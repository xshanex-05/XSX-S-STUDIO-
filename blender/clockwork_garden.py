"""THE CLOCKWORK GARDEN - one-shot cinematic rebuild showcase.

New original scene (not Lantern Keeper): a brass robot gardener in
a dawn greenhouse terrace carries a seed pod, plants it, grips and
turns a pump crank (hand locked to handle, water flows), a flower
blooms, a butterfly lands, hero celebration.

Production path: ClipEngine clips (animation.clockwork_performance)
-> ShotSampler (pose/grip/facial/cloth/hair/weather particles/
lighting) + two-bone IK contracts for both arms and both legs +
camera contract -> blender.adapters.production.apply_shot_sample
with explicit SceneBindings (missing bindings fail loudly)
-> Cycles render.  Deterministic: every frame is a pure function
of its time; --start-frame resumes without stale-state dependence.

Run from repo root:
  blender -b --factory-startup --python blender/clockwork_garden.py -- \
      --out DIR [--res 720x1280] [--samples 32] [--profile smooth|stop] \
      [--still 2,7,10,13.5,15.5] [--limit N] [--start-frame N] \
      [--blend-out FILE] [--validate-json FILE]
Import-safe: building/rendering only under main().
"""
import argparse
import dataclasses
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

DUR, FPS = 16.0, 24
R = math.radians

try:
    import bpy
    from mathutils import Matrix, Quaternion, Vector
except ImportError:                      # pure-python import safety
    bpy = None


# ------------------------------------------------------------ materials
def mat(name, color, rough=0.55, metal=0.0, emission=None,
        emission_strength=0.0, noise_bump=0.0, noise_scale=6.0,
        alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Alpha"].default_value = alpha
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1)
        bsdf.inputs["Emission Strength"].default_value = \
            emission_strength
    if noise_bump:
        nt = m.node_tree
        tex = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 4.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = noise_bump
        bump.inputs["Distance"].default_value = 0.02
        nt.links.new(tex.outputs["Object"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    if alpha < 1.0:
        m.surface_render_method = 'DITHERED'
    if emission is not None:
        # emissive decor must not become dozens of sampled lights
        m.cycles.emission_sampling = 'NONE'
    return m


def gradient_sky_mat():
    m = bpy.data.materials.new("DawnSky")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.6
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (1.0, 0.38, 0.12, 1)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.05, 0.22, 0.48, 1)
    mid = ramp.color_ramp.elements.new(0.38)
    mid.color = (0.98, 0.66, 0.34, 1)
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    return m


M = {}


def build_materials():
    M["enamel"] = mat("Enamel", (0.92, 0.88, 0.80), 0.32, 0.05,
                      noise_bump=0.15, noise_scale=18)
    M["brass"] = mat("Brass", (0.72, 0.48, 0.20), 0.30, 0.9,
                     noise_bump=0.2, noise_scale=22)
    M["copper"] = mat("Copper", (0.62, 0.32, 0.18), 0.35, 0.85)
    M["iron"] = mat("Iron", (0.16, 0.19, 0.22), 0.45, 0.8)
    M["dark"] = mat("FaceDark", (0.05, 0.07, 0.10), 0.25, 0.2)
    M["eye"] = mat("EyeGlow", (0.90, 0.32, 0.04), 0.2, 0,
                   emission=(0.95, 0.42, 0.06), emission_strength=1.1)
    M["coral"] = mat("ScarfCoral", (0.78, 0.16, 0.12), 0.85, 0,
                     noise_bump=0.5, noise_scale=30)
    M["cream"] = mat("Cream", (0.95, 0.90, 0.78), 0.7)
    M["terra"] = mat("Terracotta", (0.62, 0.32, 0.20), 0.8, 0,
                     noise_bump=0.6, noise_scale=9)
    M["terra2"] = mat("Terracotta2", (0.52, 0.26, 0.17), 0.85, 0,
                      noise_bump=0.6, noise_scale=11)
    M["soil"] = mat("Soil", (0.16, 0.10, 0.06), 1.0, 0,
                    noise_bump=0.9, noise_scale=26)
    M["stone"] = mat("Stone", (0.42, 0.44, 0.46), 0.9, 0,
                     noise_bump=0.7, noise_scale=7)
    M["stone2"] = mat("StoneWarm", (0.46, 0.38, 0.30), 0.9, 0,
                      noise_bump=0.7, noise_scale=8)
    M["wood"] = mat("Wood", (0.42, 0.27, 0.16), 0.8, 0,
                    noise_bump=0.5, noise_scale=5)
    M["leaf"] = mat("Leaf", (0.14, 0.38, 0.18), 0.75, 0,
                    noise_bump=0.4, noise_scale=14)
    M["leaf2"] = mat("LeafLight", (0.25, 0.52, 0.22), 0.7)
    M["leaf3"] = mat("LeafDeep", (0.07, 0.26, 0.16), 0.8)
    M["petal"] = mat("Petal", (0.92, 0.22, 0.38), 0.5, 0,
                     emission=(0.6, 0.08, 0.18),
                     emission_strength=0.45)
    M["petal2"] = mat("PetalCream", (0.98, 0.62, 0.42), 0.5)
    M["gold"] = mat("FlowerGold", (0.95, 0.68, 0.20), 0.5, 0,
                    emission=(0.8, 0.45, 0.1), emission_strength=0.5)
    M["water"] = mat("Water", (0.45, 0.75, 0.95), 0.08, 0,
                     emission=(0.2, 0.45, 0.7),
                     emission_strength=0.35, alpha=0.75)
    M["silhouette"] = mat("Skyline", (0.10, 0.20, 0.30), 0.95)
    M["silhouette2"] = mat("SkylineFar", (0.20, 0.34, 0.46), 0.95)
    M["bulb"] = mat("Bulb", (1.0, 0.80, 0.45), 0.3, 0,
                    emission=(1.0, 0.70, 0.35), emission_strength=3.0)
    M["pod"] = mat("Pod", (0.55, 0.72, 0.30), 0.45, 0,
                   emission=(0.25, 0.5, 0.12), emission_strength=0.35,
                   noise_bump=0.3, noise_scale=16)
    M["wing"] = mat("Wing", (0.45, 0.65, 0.95), 0.4, 0,
                    emission=(0.2, 0.35, 0.8), emission_strength=0.4,
                    alpha=0.85)
    M["sky"] = gradient_sky_mat()
    return M


# ------------------------------------------------------------ geometry
def link(obj, parent=None):
    if obj.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
        obj.matrix_parent_inverse.identity()
    return obj


def empty(name, loc, parent=None):
    o = bpy.data.objects.new(name, None)
    o.empty_display_size = 0.05
    o.location = loc
    return link(o, parent)


def _finish(obj, material, parent, smooth=True):
    if material is not None:
        obj.data.materials.append(material)
    if smooth:
        for p in obj.data.polygons:
            p.use_smooth = True
    return link(obj, parent)


def sphere(name, loc, scale, material, parent=None, seg=24):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=seg, ring_count=max(8, seg // 2), location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    return _finish(o, material, parent)


def box(name, loc, scale, material, parent=None, rot=(0, 0, 0),
        bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    o.rotation_euler = rot
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL')
        mod.width = bevel
        mod.segments = 3
    return _finish(o, material, parent, smooth=False)


def cylinder(name, loc, radius, depth, material, parent=None,
             rot=(0, 0, 0), vertices=24):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices, radius=radius, depth=depth, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    return _finish(o, material, parent)


def cone(name, loc, r1, r2, depth, material, parent=None,
         rot=(0, 0, 0), vertices=16):
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=r1, radius2=r2, depth=depth,
        location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    return _finish(o, material, parent)


def torus(name, loc, major, minor, material, parent=None,
          rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=36, minor_segments=12, major_radius=major,
        minor_radius=minor, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    return _finish(o, material, parent)


def tube(name, points, radii, material, parent=None, sides=10):
    """Tapered tube through points (local coords of the object)."""
    verts, faces = [], []
    pts = [Vector(p) for p in points]
    for i, p in enumerate(pts):
        if i == 0:
            d = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            d = (pts[-1] - pts[-2]).normalized()
        else:
            d = (pts[i + 1] - pts[i - 1]).normalized()
        ref = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
        u = d.cross(ref).normalized()
        v = d.cross(u).normalized()
        r = radii[i] if isinstance(radii, (list, tuple)) else radii
        for j in range(sides):
            a = j / sides * 2 * math.pi
            verts.append(tuple(p + (u * math.cos(a)
                                    + v * math.sin(a)) * r))
    for i in range(len(pts) - 1):
        for j in range(sides):
            a = i * sides + j
            b = i * sides + (j + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    o = bpy.data.objects.new(name, mesh)
    return _finish(o, material, parent)


def lathe(name, profile, material, parent=None, loc=(0, 0, 0),
          segments=28):
    """Revolve (radius, z) profile around Z. Sculpted silhouette."""
    verts, faces = [], []
    for r, z in profile:
        for j in range(segments):
            a = j / segments * 2 * math.pi
            verts.append((math.cos(a) * r, math.sin(a) * r, z))
    for i in range(len(profile) - 1):
        for j in range(segments):
            a = i * segments + j
            b = i * segments + (j + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    o = bpy.data.objects.new(name, mesh)
    o.location = loc
    return _finish(o, material, parent)


# ------------------------------------------------------------ environment
def build_environment(S):
    rng = random.Random(11)
    # sky backdrop + distant skyline silhouettes (depth layers)
    sky = box("Sky", (0, 9.5, 3.2), (11, 0.1, 5.5), M["sky"])
    sky.data.materials.clear()
    sky.data.materials.append(M["sky"])
    for i in range(14):
        x = -6.5 + i * 1.0 + rng.uniform(-0.2, 0.2)
        h = rng.uniform(1.2, 3.4)
        box(f"SkylineFar{i}", (x, 6.8, h / 2 - 0.4),
            (rng.uniform(0.3, 0.55), 0.3, h / 2),
            M["silhouette2"], bevel=0.02)
    for i in range(10):
        x = -5.5 + i * 1.25 + rng.uniform(-0.25, 0.25)
        h = rng.uniform(0.9, 2.4)
        if abs(x) < 1.6:
            h *= 0.55                      # keep centre vista open
        box(f"Skyline{i}", (x, 5.2, h / 2 - 0.35),
            (rng.uniform(0.35, 0.6), 0.35, h / 2),
            M["silhouette"], bevel=0.02)
    sphere("SunDisc", (3.4, 8.6, 1.55), (0.85, 0.12, 0.85),
           M["bulb"], seg=24)
    # terrace floor: warm stone slab with tile inlay strips
    box("Terrace", (0, 0.9, -0.09), (4.6, 3.4, 0.09), M["stone2"],
        bevel=0.03)
    for i in range(7):
        box(f"TileLineX{i}", (-3.0 + i * 1.0, 0.9, 0.005),
            (0.018, 3.3, 0.006), M["stone"])
    for i in range(5):
        box(f"TileLineY{i}", (0, -1.6 + i * 1.25, 0.005),
            (4.5, 0.018, 0.006), M["stone"])
    # winding stepping stones (foreground depth)
    for i, (x, y) in enumerate([(-1.9, -1.5), (-1.35, -1.05),
                                (-0.95, -0.62), (-0.62, -0.30)]):
        cylinder(f"StepStone{i}", (x, y, 0.025), 0.30 - i * 0.02,
                 0.05, M["stone"], vertices=18)
    # greenhouse arch ribs + hanging bulbs
    for ai, ay in enumerate((1.9, 3.1)):
        pts = []
        for k in range(33):
            a = math.pi * k / 32
            pts.append((math.cos(a) * 3.4, ay, math.sin(a) * 3.1))
        tube(f"Arch{ai}", pts, 0.045, M["iron"], sides=8)
        for bi in range(5):
            a = math.pi * (0.18 + bi * 0.16)
            bx, bz = math.cos(a) * 3.4, math.sin(a) * 3.1
            tube(f"BulbWire{ai}_{bi}",
                 [(bx, ay, bz), (bx, ay, bz - 0.22)], 0.008,
                 M["iron"], sides=6)
            sphere(f"Bulb{ai}_{bi}", (bx, ay, bz - 0.30),
                   (0.055, 0.055, 0.075), M["bulb"], seg=14)
    # balustrade behind terrace
    for i in range(11):
        x = -3.2 + i * 0.64
        cylinder(f"Baluster{i}", (x, 2.55, 0.32), 0.045, 0.64,
                 M["stone"], vertices=10)
    box("Rail", (0, 2.55, 0.68), (3.4, 0.07, 0.05), M["wood"],
        bevel=0.02)
    # planter (hero prop set): lathe pot + soil + rim
    planter = empty("Planter", (0.48, 0.28, 0))
    lathe("PlanterPot",
          [(0.30, 0.0), (0.42, 0.06), (0.50, 0.34), (0.56, 0.48),
           (0.60, 0.54), (0.56, 0.58), (0.48, 0.56)],
          M["terra"], parent=planter)
    cylinder("Soil", (0, 0, 0.53), 0.48, 0.07, M["soil"],
             parent=planter, vertices=28)
    S["soil"] = bpy.data.objects["Soil"]
    for i in range(9):                     # soil pebbles / sproutlets
        a = rng.uniform(0, 6.28)
        r = rng.uniform(0.15, 0.4)
        sphere(f"Pebble{i}", (math.cos(a) * r, math.sin(a) * r, 0.57),
               (0.035, 0.03, 0.02), M["stone"], parent=planter, seg=10)
    # side pots with topiary / plants (layered set dressing)
    pot_spots = [(-1.75, 0.75, 0.85), (-1.25, 1.35, 0.65),
                 (1.55, 0.85, 0.95), (2.05, 0.1, 0.7),
                 (1.35, 1.65, 0.6), (-2.25, 0.05, 0.6),
                 (2.4, 1.3, 0.8), (-0.9, 2.0, 0.55)]
    for i, (x, y, s) in enumerate(pot_spots):
        pot = empty(f"Pot{i}", (x, y, 0))
        lathe(f"PotMesh{i}",
              [(0.20 * s, 0), (0.30 * s, 0.05), (0.36 * s, 0.34 * s),
               (0.40 * s, 0.42 * s), (0.36 * s, 0.46 * s)],
              M["terra"] if i % 2 else M["terra2"], parent=pot)
        cylinder(f"PotSoil{i}", (0, 0, 0.42 * s), 0.33 * s, 0.05,
                 M["soil"], parent=pot, vertices=20)
        # topiary: clustered flattened spheres, varied greens
        for j in range(5):
            a = j / 5 * 6.28 + i
            sphere(f"Topiary{i}_{j}",
                   (math.cos(a) * 0.16 * s, math.sin(a) * 0.16 * s,
                    0.62 * s + (0.16 if j == 0 else 0)),
                   (0.30 * s, 0.30 * s, 0.26 * s),
                   (M["leaf"], M["leaf2"], M["leaf3"])[j % 3],
                   parent=pot, seg=16)
        for j in range(4):                 # leaf spikes
            a = rng.uniform(0, 6.28)
            cone(f"LeafSpike{i}_{j}",
                 (math.cos(a) * 0.2 * s, math.sin(a) * 0.2 * s,
                  0.72 * s), 0.05 * s, 0.005, 0.42 * s,
                 M["leaf2"], parent=pot,
                 rot=(rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5),
                      0), vertices=8)
    # foreground framing leaves (soft depth, edges only)
    for i, (x, y, z) in enumerate([(-2.3, -1.9, 0.5),
                                   (-2.5, -1.7, 1.1),
                                   (2.4, -1.8, 0.7),
                                   (2.55, -1.6, 1.35)]):
        sphere(f"ForegroundLeaf{i}", (x, y, z), (0.55, 0.35, 0.45),
               M["leaf3"], seg=14)
    build_pump(S)
    build_flower(S)
    return S


def build_pump(S):
    """Brass pump with crank wheel + spout over the planter."""
    from animation import clockwork_performance as P
    pump = empty("Pump", (-0.86, 0.42, 0))
    lathe("PumpBase", [(0.30, 0), (0.34, 0.08), (0.24, 0.2),
                       (0.20, 0.55), (0.24, 0.72), (0.18, 0.86)],
          M["copper"], parent=pump)
    cylinder("PumpTank", (0, 0.16, 0.98), 0.21, 0.42, M["brass"],
             parent=pump, rot=(R(90), 0, 0), vertices=24)
    torus("PumpBand", (0, 0.16, 0.98), 0.215, 0.025, M["iron"],
          parent=pump, rot=(0, R(90), 0))
    # spout pipe arching to above planter
    tube("SpoutPipe",
         [(-0.86, 0.42, 1.05), (-0.72, 0.38, 1.34),
          (-0.30, 0.30, 1.42), (P.SPOUT[0], P.SPOUT[1], 1.34)],
         [0.045, 0.04, 0.035, 0.03], M["copper"], sides=12)
    cone("SpoutNozzle", (P.SPOUT[0], P.SPOUT[1], 1.30), 0.055,
         0.03, 0.10, M["brass"], rot=(R(180), 0, 0), vertices=16)
    # gauge
    cylinder("Gauge", (-0.86, 0.18, 0.98), 0.085, 0.04, M["brass"],
             rot=(R(90), 0, 0), vertices=20)
    cylinder("GaugeFace", (-0.86, 0.155, 0.98), 0.068, 0.045,
             M["cream"], rot=(R(90), 0, 0), vertices=20)
    S["gauge_needle"] = box("GaugeNeedle", (-0.86, 0.128, 0.98),
                            (0.008, 0.006, 0.05), M["coral"])
    # crank wheel: pivot at CRANK_CENTER, rotates about Y
    crank = empty("Crank", P.CRANK_CENTER)
    torus("CrankRim", (0, 0, 0), P.CRANK_RADIUS, 0.028, M["iron"],
          parent=crank, rot=(R(90), 0, 0))
    for i in range(3):
        a = i * 2.094
        tube(f"CrankSpoke{i}",
             [(0, 0, 0), (math.cos(a) * P.CRANK_RADIUS, 0,
                          math.sin(a) * P.CRANK_RADIUS)],
             0.016, M["brass"], parent=crank, sides=8)
    sphere("CrankHub", (0, 0, 0), (0.055, 0.055, 0.055), M["brass"],
           parent=crank, seg=16)
    # handle grip along -Y at rim angle 0 (matches crank_handle)
    cylinder("CrankHandle", (P.CRANK_RADIUS, -0.085, 0), 0.032,
             0.17, M["wood"], parent=crank, rot=(R(90), 0, 0),
             vertices=14)
    sphere("CrankKnob", (P.CRANK_RADIUS, -0.175, 0),
           (0.042, 0.042, 0.042), M["wood"], parent=crank, seg=14)
    # axle to pump body
    cylinder("CrankAxle", (P.CRANK_CENTER[0], 0.20,
                           P.CRANK_CENTER[2]), 0.035, 0.45,
             M["iron"], rot=(R(90), 0, 0), vertices=12)
    S["crank"] = crank
    # water droplet pool (instanced spheres, parabolic arc)
    drops = []
    for i in range(42):
        d = sphere(f"Drop{i}", (0, 0, -1), (0.016, 0.016, 0.026),
                   M["water"], seg=10)
        drops.append(d)
    S["drops"] = drops
    # splash ring on soil
    S["splash"] = torus("Splash", (P.SOIL_HIT[0], P.SOIL_HIT[1],
                                   0.575), 0.09, 0.012, M["water"],
                        rot=(0, 0, 0))
    return S


def build_flower(S):
    """Sprout + blooming flower at pod position; scale/rotate driven."""
    from animation import clockwork_performance as P
    base = (P.POD_REST[0], P.POD_REST[1], 0.56)
    stem = tube("Stem", [(0, 0, 0), (0.02, 0, 0.30),
                         (-0.02, 0, 0.58), (0, 0, 0.80)],
                [0.028, 0.024, 0.020, 0.016], M["leaf"], sides=10)
    stem.location = base
    stem.scale = (1, 1, 0.001)
    S["stem"] = stem
    leaves = []
    for i, sgn in enumerate((-1, 1)):
        leaf = sphere(f"FlowerLeaf{i}", (0, 0, 0),
                      (0.20, 0.07, 0.045), M["leaf2"], seg=16)
        leaf.location = (base[0] + sgn * 0.10, base[1], base[2] + 0.22)
        leaf.rotation_euler = (0, sgn * R(-28), sgn * R(18))
        leaf.scale = (0.001, 0.001, 0.001)
        leaves.append((leaf, sgn))
    S["flower_leaves"] = leaves
    head = empty("FlowerHead", (base[0], base[1], base[2] + 0.82))
    head.scale = (0.001, 0.001, 0.001)
    sphere("FlowerCenter", (0, -0.02, 0.03), (0.10, 0.075, 0.10),
           M["gold"], parent=head, seg=18)
    petals = []
    for i in range(9):
        a = i / 9 * 2 * math.pi
        piv = empty(f"PetalPiv{i}", (0, 0, 0), parent=head)
        piv.rotation_euler = (0, 0, a)
        petal = sphere(f"Petal{i}", (0.19, 0, 0.02),
                       (0.19, 0.095, 0.045),
                       M["petal"] if i % 2 else M["petal2"],
                       parent=piv, seg=18)
        petals.append(piv)
    S["flower_head"] = head
    S["petals"] = petals
    # seed pod prop (carried, planted)
    pod = empty("Pod", P.POD_REST)
    sphere("PodBody", (0, 0, 0), (0.085, 0.075, 0.11), M["pod"],
           parent=pod, seg=20)
    cone("PodTip", (0, 0, 0.13), 0.045, 0.008, 0.10, M["leaf2"],
         parent=pod, vertices=12)
    torus("PodBand", (0, 0, -0.02), 0.082, 0.014, M["brass"],
          parent=pod)
    S["pod"] = pod
    # butterfly
    bf = empty("Butterfly", (2.2, 1.2, 1.9))
    sphere("BfBody", (0, 0, 0), (0.025, 0.07, 0.025), M["iron"],
           parent=bf, seg=12)
    wings = []
    for sgn in (-1, 1):
        piv = empty(f"WingPiv{sgn}", (0, 0, 0.01), parent=bf)
        sphere(f"Wing{sgn}", (sgn * 0.11, 0, 0),
               (0.11, 0.075, 0.012), M["wing"], parent=piv, seg=14)
        wings.append((piv, sgn))
    S["butterfly"] = bf
    S["wings"] = wings
    return S


# ------------------------------------------------------------ robot
FINGERS = ("index", "middle", "ring", "pinky")


def _limb(name, root_loc, parent, len_a, len_b, r_a, r_b, mat_a,
          mat_b):
    root = empty(name + "Root", root_loc, parent)
    sphere(name + "JointA", (0, 0, 0), (r_a * 1.08,) * 3, M["brass"],
           parent=root, seg=16)
    tube(name + "SegA", [(0, 0, 0.02), (0, 0, -len_a)],
         [r_a, r_a * 0.82], mat_a, parent=root, sides=14)
    mid = empty(name + "Mid", (0, 0, -len_a), parent=root)
    sphere(name + "JointB", (0, 0, 0), (r_b * 1.12,) * 3, M["brass"],
           parent=mid, seg=16)
    tube(name + "SegB", [(0, 0, 0.02), (0, 0, -len_b)],
         [r_b, r_b * 0.8], mat_b, parent=mid, sides=14)
    end = empty(name + "End", (0, 0, -len_b), parent=mid)
    return root, mid, end


def _hand(side, wrist):
    sgn = 1 if side == "R" else -1
    sphere(f"Palm{side}", (0, -0.015, -0.055),
           (0.075, 0.045, 0.085), M["brass"], parent=wrist, seg=18)
    bones = {}
    for fi, fname in enumerate(FINGERS):
        fx = (fi - 1.5) * 0.036
        parent, pos = wrist, (fx, -0.03, -0.115)
        for seg_i, seg_name in enumerate(("base", "mid", "tip")):
            length = (0.050, 0.042, 0.036)[seg_i]
            piv = empty(f"Finger{side}{fi}{seg_name}", pos,
                        parent=parent)
            tube(f"FingerMesh{side}{fi}{seg_name}",
                 [(0, 0, 0), (0, 0, -length)],
                 [0.016 - seg_i * 0.002] * 2, M["iron"],
                 parent=piv, sides=10)
            sphere(f"FingerJoint{side}{fi}{seg_name}", (0, 0, 0),
                   (0.018,) * 3, M["brass"], parent=piv, seg=10)
            bones[f"finger_{fname}_{seg_name}.{side}"] = piv
            parent, pos = piv, (0, 0, -length)
    parent, pos = wrist, (-sgn * 0.065, -0.035, -0.045)
    for seg_i, seg_name in enumerate(("base", "tip")):
        length = (0.045, 0.040)[seg_i]
        piv = empty(f"Thumb{side}{seg_name}", pos, parent=parent)
        tube(f"ThumbMesh{side}{seg_name}", [(0, 0, 0),
                                            (0, 0, -length)],
             [0.017] * 2, M["iron"], parent=piv, sides=10)
        bones[f"thumb_{seg_name}.{side}"] = piv
        parent, pos = piv, (0, 0, -length)
    return bones


def build_robot(S):
    from animation import clockwork_performance as P
    root = empty("RobotRoot", (P.ROOT_START[0], P.ROOT_START[1], 0))
    hips = empty("Hips", (0, 0, P.HIP_Z), parent=root)
    # pear-shaped enamel torso (lathe silhouette)
    lathe("Torso",
          [(0.16, -0.30), (0.27, -0.22), (0.325, -0.05),
           (0.315, 0.14), (0.26, 0.30), (0.17, 0.42), (0.10, 0.47)],
          M["enamel"], parent=hips)
    torus("WaistBand", (0, 0, -0.24), 0.255, 0.035, M["brass"],
          parent=hips)
    torus("CollarBand", (0, 0, 0.40), 0.165, 0.030, M["brass"],
          parent=hips)
    # belly gauge + buttons
    cylinder("BellyGauge", (0, -0.30, 0.02), 0.085, 0.045,
             M["brass"], parent=hips, rot=(R(90), 0, 0), vertices=20)
    cylinder("BellyFace", (0, -0.325, 0.02), 0.068, 0.04,
             M["cream"], parent=hips, rot=(R(90), 0, 0), vertices=20)
    S["belly_needle"] = box("BellyNeedle", (0, -0.35, 0.02),
                            (0.008, 0.006, 0.05), M["coral"],
                            parent=hips)
    for i, dx in enumerate((-0.11, 0.11)):
        sphere(f"Button{i}", (dx, -0.285, 0.22), (0.032,) * 3,
               M["coral"] if i else M["leaf2"], parent=hips, seg=12)
    # backpack tank + pipe
    cylinder("Tank", (0, 0.30, 0.10), 0.16, 0.52, M["copper"],
             parent=hips, vertices=20)
    sphere("TankCap", (0, 0.30, 0.38), (0.16, 0.16, 0.10),
           M["brass"], parent=hips, seg=18)
    tube("TankPipe", [(0.12, 0.28, 0.34), (0.24, 0.18, 0.46),
                      (0.18, 0.02, 0.50)], 0.028, M["brass"],
         parent=hips, sides=10)
    # scarf ring (cloth tail added separately, bake-driven)
    torus("ScarfRing", (0, 0, 0.43), 0.19, 0.055, M["coral"],
          parent=hips)
    # head
    head = empty("Head", (0, 0, 0.56), parent=hips)
    sphere("HeadDome", (0, 0, 0.10), (0.265, 0.24, 0.25),
           M["enamel"], parent=head, seg=28)
    sphere("FacePlate", (0, -0.155, 0.08), (0.205, 0.10, 0.19),
           M["dark"], parent=head, seg=24)
    # big expressive eye: white, iris, pupil, highlight, lid
    eye = empty("Eye", (0, -0.235, 0.13), parent=head)
    sphere("EyeWhite", (0, 0, 0), (0.105, 0.045, 0.115),
           M["cream"], parent=eye, seg=24)
    iris = sphere("Iris", (0, -0.038, 0), (0.058, 0.025, 0.065),
                  M["eye"], parent=eye, seg=20)
    sphere("Pupil", (0, -0.068, 0), (0.030, 0.016, 0.038),
           M["dark"], parent=eye, seg=14)
    sphere("EyeSpark", (0.03, -0.075, 0.045), (0.016,) * 3,
           M["bulb"], parent=eye, seg=10)
    lid = sphere("Eyelid", (0, -0.02, 0.125), (0.105, 0.045, 0.032),
                 M["enamel"], parent=eye, seg=18)
    # cheeks, mouths (replacement parts), brow
    for sgn in (-1, 1):
        sphere(f"Cheek{sgn}", (sgn * 0.145, -0.20, -0.015),
               (0.045, 0.02, 0.03), M["coral"], parent=head, seg=12)
        cylinder(f"EarCap{sgn}", (sgn * 0.265, 0, 0.10), 0.075,
                 0.05, M["brass"], parent=head, rot=(0, R(90), 0),
                 vertices=18)
    mouth_rest = torus("MouthRest", (0, -0.245, -0.02), 0.042,
                       0.011, M["eye"], parent=head, rot=(R(90), 0, 0))
    mouth_wonder = torus("MouthWonder", (0, -0.25, -0.025), 0.030,
                         0.013, M["eye"], parent=head,
                         rot=(R(90), 0, 0))
    brow = box("Brow", (0, -0.225, 0.275), (0.11, 0.02, 0.018),
               M["brass"], parent=head, bevel=0.008)
    # antenna + bulb
    tube("Antenna", [(0, 0, 0.32), (0.03, 0, 0.52)], 0.014,
         M["iron"], parent=head, sides=8)
    ant_bulb = sphere("AntennaBulb", (0.035, 0, 0.56),
                      (0.045,) * 3, M["bulb"], parent=head, seg=14)
    # arms + legs (IK pivots)
    bones = {}
    limbs = {}
    for side, sgn in (("L", -1), ("R", 1)):
        sh, el, wr = _limb(f"Arm{side}",
                           (sgn * P.SHOULDER_DX, 0, 0.36), hips,
                           P.UPPER_ARM, P.FOREARM, 0.075, 0.06,
                           M["enamel"], M["brass"])
        sphere(f"ShoulderPad{side}", (0, 0, 0.03),
               (0.115, 0.115, 0.10), M["copper"], parent=sh, seg=18)
        bones.update(_hand(side, wr))
        limbs[f"arm_{side.lower()}"] = (sh, el, wr)
        hip, knee, ankle = _limb(f"Leg{side}",
                                 (sgn * P.HIP_DX, 0, P.HIP_Z), root,
                                 P.THIGH, P.SHIN, 0.095, 0.075,
                                 M["enamel"], M["iron"])
        # boot foot hanging from ankle
        box(f"Boot{side}", (0, -0.055, -0.055), (0.085, 0.14, 0.05),
            M["copper"], parent=ankle, bevel=0.03)
        box(f"BootToe{side}", (0, -0.17, -0.07), (0.08, 0.05, 0.035),
            M["brass"], parent=ankle, bevel=0.025)
        limbs[f"leg_{side.lower()}"] = (hip, knee, ankle)
    S.update(root=root, hips=hips, head=head, eye=eye, iris=iris,
             lid=lid, brow=brow, ant_bulb=ant_bulb, bones=bones,
             limbs=limbs,
             mouths={"mouth_rest": mouth_rest,
                     "mouth_wonder": mouth_wonder,
                     "brow_neutral": brow,
                     "eyes_open": bpy.data.objects["EyeWhite"],
                     "gaze_centre": iris})
    return S


def build_scarf_and_tassels(S):
    """Cloth-bake scarf tail mesh + hair-bake antenna tassels."""
    verts, faces = [], []
    for row in range(6):
        for col in range(3):
            verts.append((col * 0.09, 0.20, 1.10 - row * 0.085))
    for row in range(5):
        for col in range(2):
            a = row * 3 + col
            faces.append((a, a + 1, a + 4, a + 3))
    mesh = bpy.data.meshes.new("ScarfClothMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("ScarfCloth", mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(M["coral"])
    sol = obj.modifiers.new("thickness", 'SOLIDIFY')
    sol.thickness = 0.014
    S["scarf_mesh"] = mesh
    curves = {}
    for side, sx in (("L", -0.20), ("R", 0.20)):
        data = bpy.data.curves.new(f"Tassel{side}", 'CURVE')
        data.dimensions = '3D'
        data.bevel_depth = 0.022
        data.bevel_resolution = 3
        spline = data.splines.new('POLY')
        spline.points.add(4)
        o = bpy.data.objects.new(f"Tassel{side}", data)
        bpy.context.scene.collection.objects.link(o)
        data.materials.append(M["coral"])
        o.parent = S["head"]
        o.matrix_parent_inverse.identity()
        o.location = (sx, 0.03, 0.22)
        curves[f"side{side}_0"] = data
        sphere(f"TasselBead{side}", (sx, 0.03, 0.24), (0.04,) * 3,
               M["brass"], parent=S["head"], seg=12)
    S["hair_curves"] = curves
    return S


def build_lights_camera(S):
    def area(name, loc, energy, color, size=2.0):
        data = bpy.data.lights.new(name, 'AREA')
        data.energy = energy
        data.color = color
        data.shape = 'DISK'
        data.size = size
        o = bpy.data.objects.new(name, data)
        o.location = loc
        bpy.context.scene.collection.objects.link(o)
        return o
    lights = {
        "light_key": area("light_key", (-3.5, -2.5, 4.5), 900,
                          (1.0, 0.72, 0.48), 3.0),
        "light_rim": area("light_rim", (3.0, 3.5, 3.2), 700,
                          (0.55, 0.75, 1.0), 2.5),
        "light_fill": area("light_fill", (2.5, -3.5, 1.6), 260,
                           (0.75, 0.85, 1.0), 3.0),
        "light_bounce": area("light_bounce", (0, -1.0, 0.25), 120,
                             (1.0, 0.8, 0.6), 2.0),
    }
    for _k in ("light_fill", "light_bounce", "light_rim"):
        lights[_k].data.use_shadow = False
    sun_data = bpy.data.lights.new("Sun", 'SUN')
    sun_data.energy = 2.2
    sun_data.color = (1.0, 0.68, 0.42)
    sun_data.angle = R(4)
    sun = bpy.data.objects.new("Sun", sun_data)
    sun.rotation_euler = (R(52), R(-18), R(-128))
    bpy.context.scene.collection.objects.link(sun)
    glow_data = bpy.data.lights.new("FlowerGlow", 'POINT')
    glow_data.energy = 0.0
    glow_data.color = (1.0, 0.55, 0.45)
    glow_data.shadow_soft_size = 0.25
    glow = bpy.data.objects.new("FlowerGlow", glow_data)
    glow.location = (0.40, -0.15, 1.35)
    bpy.context.scene.collection.objects.link(glow)
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 44
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 4.0
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    target = empty("CamTarget", (0, 0, 1.0))
    cam_data.dof.focus_object = target
    # pollen/firefly particle pool
    pool = []
    for i in range(36):
        o = sphere(f"Pollen{i}", (0, 0, -1), (0.014,) * 3,
                   M["bulb"], seg=8)
        o.data.transform(Matrix.Scale(0.4, 4))
        pool.append(o)
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.16, 0.30, 0.45, 1)
    bg.inputs["Strength"].default_value = 0.55
    bpy.context.scene.world = world
    S.update(lights=lights, sun=sun, glow=glow, cam=cam,
             cam_target=target, pool=pool)
    return S


# ------------------------------------------------------------ engine wiring
def _imports():
    from animation import clockwork_performance as P
    from animation.ik import two_bone_ik
    from blender.adapters import ShotSampler, SpaceMapping
    from blender.adapters.camera import camera_state_to_contract
    from blender.adapters.contracts import (
        FacialReplacementContract, Transform)
    from blender.adapters.ik_hand import ik_result_to_contract
    from blender.adapters.production import (
        SceneBindings, apply_shot_sample)
    from cinematography.camera_rig import CameraState
    from environment.weather import WeatherSystem
    from physics.cloth_profiles import ClothSim
    from physics.hair_system import HairGroupSpec, HairSystem
    return locals()


def cloth_bake(imp):
    P = imp["P"]
    rows = [[(col * 0.09, -(1.10 - row * 0.085))
             for col in range(3)] for row in range(6)]
    sim = imp["ClothSim"].grid(rows, profile="scarf",
                               pinned_rows=(0,), wind=(0.4, 0.0))

    def anchor_fn(t):
        c = P.channels(t)
        z = 1.10 - c["crouch"] * 0.20
        return {col: (c["root_x"] - 0.09 + col * 0.09, -z)
                for col in range(3)}
    return sim.bake(DUR, fps=FPS, anchor_fn=anchor_fn)


def hair_bake(imp):
    groups = [imp["HairGroupSpec"](
        f"side{side}", roots=((0.0, 0.0),), length=0.40, segments=5,
        direction=(0.14 if side == "R" else -0.14, 1.0),
        spring=0.20 if side == "R" else 0.14,
        damping=0.96 if side == "R" else 0.98)
        for side in ("L", "R")]
    return imp["HairSystem"](groups, wind=(0.35, 0.0),
                             seed=9).bake(DUR, fps=FPS)


def build_scene(profile="smooth"):
    imp = _imports()
    P = imp["P"]
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_materials()
    S = {}
    build_environment(S)
    build_robot(S)
    build_scarf_and_tassels(S)
    build_lights_camera(S)

    def facial_contract(t):
        f = P.facial_state(t)
        return imp["FacialReplacementContract"](
            expression="wonder" if f["wonder"] > 0.45 else "neutral",
            mode="replacement",
            mouth_part=("mouth_wonder" if f["wonder"] > 0.45
                        else "mouth_rest"),
            blink=f["blink"], gaze=(f["gaze"], 0.0), time=t)

    sampler = imp["ShotSampler"](
        pose_source=P.ENGINE,
        grip=lambda t: P.channels(t)["grip"],
        facial=facial_contract,
        cloth_bake=cloth_bake(imp), cloth_name="scarf",
        cloth_pinned=(0, 1, 2),
        hair_bake=hair_bake(imp),
        weather=imp["WeatherSystem"]("fireflies", seed=5),
        weather_particles=(DUR, 3),
        lighting=[(0.0, "dawn"), (9.0, "dawn"), (14.0, "golden"),
                  (16.0, "golden")],
        mapping=imp["SpaceMapping"](origin=(0, 0.20, 0)),
        stop_motion=12 if profile == "stop" else None)
    bindings = imp["SceneBindings"](
        pose_objects={}, finger_bones=S["bones"],
        ik_joints=S["limbs"],
        facial_parts=S["mouths"],
        cloth_mesh=S["scarf_mesh"], hair_curves=S["hair_curves"],
        particle_pool=S["pool"], light_objects=S["lights"],
        camera_object=S["cam"], prop_object=S["pod"],
        required=("hand", "ik", "facial", "cloth", "hair",
                  "particles", "lighting", "camera", "prop"))
    S.update(imp=imp, sampler=sampler, bindings=bindings,
             profile=profile, build_seconds=time.time() - t0)
    return S


def _body(p):
    """Blender (x,y,z) -> IK body space (x, y_down=-z, z_lat=-y)."""
    return (p[0], -p[2], -p[1])


def _ik_contract(imp, name, root, target, len_a, len_b, pole,
                 pitch=0.0):
    result = imp["two_bone_ik"](_body(root), _body(target), len_a,
                                len_b, pole=_body(pole), limits=None)
    return imp["ik_result_to_contract"](result, name,
                                        pitch_deg=pitch)


def _aim(obj, point, cur_dir):
    """Pivot at world point, segment (-Z local) aimed along cur_dir."""
    q = Vector((0, 0, -1)).rotation_difference(
        Vector(cur_dir).normalized())
    obj.matrix_world = Matrix.Translation(point) @ q.to_matrix().to_4x4()


def _seg(a, b):
    return tuple(b[i] - a[i] for i in range(3))


def apply_frame(S, t):
    imp, P = S["imp"], S["imp"]["P"]
    profile = S["profile"]
    pose_t = math.floor(t * 12) / 12.0 if profile == "stop" else t
    c = P.channels(pose_t)
    com = P.com_state(pose_t)
    face = P.facial_state(pose_t)
    flower = P.flower_state(pose_t)
    # root / hips / head
    S["root"].location = (com["x"], c["root_y"], com["z"])
    S["root"].rotation_euler = (0, 0, R(c["yaw_deg"]) * 0.35)
    S["hips"].rotation_euler = (
        R(c["lean_deg"]), R(com["pelvis_roll_deg"]),
        R(com["pelvis_yaw_deg"] + com["shoulder_yaw_deg"] * 0.4))
    S["head"].rotation_euler = (
        R(face["head_pitch_deg"]), R(-face["head_yaw_deg"] * 0.35),
        R(face["head_yaw_deg"] * 0.45))
    S["iris"].location.x = face["gaze"] * 0.030
    S["eye"].scale = (face["eye_scale"],) * 3
    S["lid"].location.z = 0.125 - face["blink"] * 0.10
    S["lid"].scale = (0.105, 0.045, 0.032 * (1 + face["blink"] * 2.4))
    S["brow"].location.z = 0.275 + face["wonder"] * 0.03
    bulb_s = 1.0 + flower["celebrate"] * 0.7 \
        + math.sin(pose_t * 6) * 0.08
    S["ant_bulb"].scale = (0.045 * bulb_s,) * 3
    S["belly_needle"].rotation_euler = (
        0, 0, R(-50 + flower["flow"] * 100
                + flower["celebrate"] * 30))
    bpy.context.view_layer.update()
    # IK contracts: both legs to planted feet, both arms to hands
    contracts = []
    for side in ("L", "R"):
        hip = tuple(S["limbs"][f"leg_{side.lower()}"][0]
                    .matrix_world.translation)
        foot, pitch, _stance = P.foot_target(side, pose_t)
        pole = (foot[0], foot[1] - 0.7, foot[2] + 0.3)
        contracts.append(_ik_contract(
            imp, f"leg_{side.lower()}", hip, foot, P.THIGH, P.SHIN,
            pole, pitch=pitch))
        shoulder = tuple(S["limbs"][f"arm_{side.lower()}"][0]
                         .matrix_world.translation)
        hand = P.hand_target(side, pose_t)
        sgn = 1 if side == "R" else -1
        pole = (shoulder[0] + sgn * 0.45, shoulder[1] + 0.55,
                shoulder[2] - 0.6)
        contracts.append(_ik_contract(
            imp, f"arm_{side.lower()}", shoulder, hand,
            P.UPPER_ARM, P.FOREARM, pole))
    # camera contract from camera clip
    cam_pos = (c["cam_x"], c["cam_y"], c["cam_z"])
    tgt = (c["tgt_x"], c["tgt_y"], c["tgt_z"])
    state = imp["CameraState"].look_at(cam_pos, tgt,
                                       focal_mm=c["lens"])
    camera = imp["camera_state_to_contract"](state, name="Cam",
                                             time=pose_t)
    pod_pos = P.pod_state(pose_t)
    prop = imp["Transform"]("Pod", pod_pos, (1, 0, 0, 0), (1, 1, 1),
                            time=pose_t)
    sample = S["sampler"].sample(t, event_until=t + 1.0 / FPS)
    sample = dataclasses.replace(sample, ik=tuple(contracts),
                                 camera=camera)
    report = imp["apply_shot_sample"](sample, S["bindings"],
                                      prop_transform=prop)
    # aim limb pivots along solved chains (meshes follow joints)
    by_name = {ct.name: ct for ct in contracts}
    for key in ("leg_l", "leg_r", "arm_l", "arm_r"):
        root_o, mid_o, end_o = S["limbs"][key]
        ct = by_name[key]
        _aim(root_o, ct.root, _seg(ct.root, ct.mid))
        _aim(mid_o, ct.mid, _seg(ct.mid, ct.end))
        if key.startswith("leg"):
            # boot flat-ish with heel/toe pitch about X
            end_o.matrix_world = Matrix.Translation(ct.end) @ \
                Quaternion((1, 0, 0), R(ct.pitch_deg)) \
                .to_matrix().to_4x4()
        else:
            # wrist: fingers point forward-down, palm toward prop
            _aim(end_o, ct.end, (0.05, -0.55, -0.8))
    # crank wheel rotation locked to performance angle; the L hand
    # target is the handle point itself, so grip contact is exact.
    S["crank"].rotation_euler = (0, -P.crank_angle(pose_t), 0)
    S["gauge_needle"].rotation_euler = (
        0, 0, R(-55 + flower["flow"] * 110))
    # water droplets along spout->soil parabola
    flow = flower["flow"]
    for i, drop in enumerate(S["drops"]):
        u = (pose_t * 1.9 + i / len(S["drops"])) % 1.0
        x = P.lerp(P.SPOUT[0], P.SOIL_HIT[0], u)
        y = P.lerp(P.SPOUT[1], P.SOIL_HIT[1], u)
        z = P.lerp(P.SPOUT[2], P.SOIL_HIT[2], u) \
            + math.sin(u * math.pi) * 0.16
        drop.location = (x, y, z)
        s = flow * (0.7 + 0.5 * u)
        drop.scale = (0.030 * s, 0.030 * s, 0.052 * s)
        drop.hide_render = flow <= 0.02
    splash_s = 0.4 + flow * (0.9 + math.sin(pose_t * 14) * 0.15)
    S["splash"].scale = (splash_s,) * 3
    S["splash"].hide_render = flow <= 0.02
    # flower growth / bloom
    sprout, bloom = flower["sprout"], flower["bloom"]
    S["stem"].scale = (max(sprout, 0.001), max(sprout, 0.001),
                       max(sprout, 0.001))
    S["stem"].rotation_euler = (math.sin(pose_t * 1.4) * R(2.5)
                                * sprout, 0, 0)
    for leaf, sgn in S["flower_leaves"]:
        ls = max(sprout, 0.001)
        leaf.scale = (0.20 * ls, 0.07 * ls, 0.045 * ls)
    head_s = max(bloom, 0.001) * (1 + math.sin(pose_t * 2.2) * 0.02)
    S["flower_head"].scale = (head_s,) * 3
    S["flower_head"].location.z = 0.56 + 0.82 * max(sprout, 0.001)
    S["flower_head"].rotation_euler = (
        R(-18 + bloom * 10), 0, math.sin(pose_t * 1.1) * R(4))
    for i, piv in enumerate(S["petals"]):
        # base angle from index, never read back current rotation:
        # frame evaluation must be scrub-safe / order-independent
        piv.rotation_euler = (0, R(-68 + bloom * 44),
                              i / len(S["petals"]) * 2 * math.pi)
    S["glow"].data.energy = bloom * 14.0
    S["sun"].data.energy = 1.4 + flower["sun"] * 1.9
    # butterfly
    pos, flap = P.butterfly_state(pose_t)
    S["butterfly"].location = pos
    S["butterfly"].rotation_euler = (R(18), 0, R(-24))
    for piv, sgn in S["wings"]:
        piv.rotation_euler = (0, sgn * flap, 0)
    S["cam_target"].location = tgt
    bpy.context.view_layer.update()
    return report


# ------------------------------------------------------------ render CLI
def configure_render(S, res, samples, denoise=True, engine="cycles"):
    sc = bpy.context.scene
    rx, ry = (int(v) for v in res.split("x"))
    if rx <= 0 or ry <= 0:
        raise ValueError("resolution must be positive: %r" % res)
    if engine == "eevee":
        sc.render.engine = 'BLENDER_EEVEE'
        sc.eevee.taa_render_samples = max(samples * 4, 32)
        sc.eevee.use_shadows = True
        try:
            sc.eevee.use_raytracing = True
        except Exception:
            pass
    else:
        sc.render.engine = 'CYCLES'
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.10
    sc.cycles.use_fast_gi = True
    sc.cycles.ao_bounces_render = 1
    sc.cycles.use_light_tree = True
    sc.cycles.use_denoising = bool(denoise)
    sc.cycles.denoiser = 'OPENIMAGEDENOISE'
    sc.render.use_persistent_data = True
    sc.cycles.max_bounces = 3
    sc.cycles.diffuse_bounces = 1
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    sc.cycles.volume_bounces = 0
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.cycles.sample_clamp_indirect = 3.0
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    sc.render.resolution_percentage = 100
    sc.render.fps = FPS
    sc.render.image_settings.file_format = 'PNG'
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Medium High Contrast'
    sc.view_settings.exposure = 0.15
    return sc


def main(argv=None):
    if bpy is None:
        raise RuntimeError("clockwork_garden must run inside Blender")
    argv = sys.argv[sys.argv.index("--") + 1:] \
        if argv is None and "--" in sys.argv else (argv or [])
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--res", default="720x1280")
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--profile", default="smooth",
                    choices=("smooth", "stop"))
    ap.add_argument("--still", default=None,
                    help="comma-separated times in seconds")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--start-frame", type=int, default=0)
    ap.add_argument("--step", type=int, default=1,
                    help="render every Nth frame (2 = stop-motion poses)")
    ap.add_argument("--blend-out", default=None)
    ap.add_argument("--denoise", type=int, default=1)
    ap.add_argument("--engine", default="cycles",
                    choices=("cycles", "eevee"))
    ap.add_argument("--validate-json", default=None,
                    help="write sampled validation frames JSON")
    a = ap.parse_args(argv)
    if a.samples < 1:
        ap.error("--samples must be >= 1")
    if a.start_frame < 0:
        ap.error("--start-frame must be >= 0")
    t0 = time.time()
    S = build_scene(a.profile)
    sc = configure_render(S, a.res, a.samples, bool(a.denoise), a.engine)
    os.makedirs(a.out, exist_ok=True)
    print("BUILD_SECONDS %.2f" % S["build_seconds"], flush=True)
    print("OBJECTS %d" % len(bpy.data.objects), flush=True)
    if a.validate_json:
        P = S["imp"]["P"]
        frames = [P.validation_frame(i / FPS)
                  for i in range(int(DUR * FPS) + 1)]
        with open(a.validate_json, "w") as fh:
            json.dump(frames, fh, default=list)
        print("VALIDATE_JSON", a.validate_json, flush=True)
    if a.blend_out:
        apply_frame(S, 13.8)
        bpy.ops.wm.save_as_mainfile(filepath=a.blend_out)
        print("BLEND_SAVED", a.blend_out, flush=True)
    if a.still is not None:
        for ts in a.still.split(","):
            t = float(ts)
            if not 0.0 <= t <= DUR:
                raise ValueError("still time out of range: %r" % t)
            rep = apply_frame(S, t)
            sc.render.filepath = os.path.join(
                a.out, f"clockwork_{a.profile}_t{t:05.2f}.png")
            bpy.ops.render.render(write_still=True)
            print("STILL_DONE", t, sorted(rep), flush=True)
        print("STILLS_SECONDS %.1f" % (time.time() - t0), flush=True)
        return 0
    n = int(DUR * FPS)
    if a.limit:
        n = min(n, a.start_frame + a.limit)
    if a.start_frame >= n:
        raise ValueError("start-frame %d beyond frame count %d"
                         % (a.start_frame, n))
    for i in range(a.start_frame, n, a.step):
        apply_frame(S, i / FPS)
        sc.render.filepath = os.path.join(a.out, f"f{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        if i % 24 == 0:
            print(f"FRAME {i}/{n} {time.time()-t0:.0f}s",
                  flush=True)
    print("RENDER_DONE", n - a.start_frame,
          "%.1fs" % (time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    main()
