"""THE NIGHT FERRY - multi-shot two-character cinematic showcase.

New original scene: a tall ferryman poles a lantern boat across a
moonlit river while a small passenger holds a glowing paper star,
releases it after the second cut, and both watch it float up.

Production path: ClipEngine performance
(animation.ferry_performance) + reusable multi-shot director
(production.director ShotList, validated before render: contiguous
coverage, 180-degree rule, eyelines, match-on-action, scale
progression) -> deterministic apply_frame(t) -> Cycles.
Three shots, hard cuts at 4.0s and 8.0s, stop-on-twos or smooth
from the same data. Every frame is a pure function of time.

Run from repo root:
  blender -b --factory-startup --python blender/night_ferry.py -- \
      --out DIR [--res 480x854] [--samples 6] \
      [--profile stop|smooth] [--still 1,5,9,11.5] [--step 2] \
      [--start-frame N] [--limit N] [--blend-out FILE]
Import-safe: building/rendering only under main().
"""
import argparse
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

DUR, FPS = 12.0, 24
R = math.radians

try:
    import bpy
    from mathutils import Matrix, Quaternion, Vector
except ImportError:
    bpy = None


# ------------------------------------------------------------ materials
def mat(name, color, rough=0.6, metal=0.0, emission=None,
        emission_strength=0.0, noise_bump=0.0, noise_scale=8.0,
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
        m.cycles.emission_sampling = 'NONE'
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
    return m


def sky_mat():
    m = bpy.data.materials.new("NightSky")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.05, 0.16, 0.30, 1)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.015, 0.03, 0.14, 1)
    mid = ramp.color_ramp.elements.new(0.35)
    mid.color = (0.025, 0.08, 0.24, 1)
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    return m


M = {}


def build_materials():
    M["sky"] = sky_mat()
    M["water"] = mat("Water", (0.015, 0.07, 0.14), 0.10, 0.05,
                     noise_bump=0.35, noise_scale=3.0)
    M["glitter"] = mat("MoonGlitter", (0.75, 0.85, 1.0), 0.3,
                       emission=(0.65, 0.78, 1.0),
                       emission_strength=1.6)
    M["shore"] = mat("Shore", (0.02, 0.10, 0.13), 0.95)
    M["shore_far"] = mat("ShoreFar", (0.05, 0.16, 0.24), 0.95)
    M["pine"] = mat("Pine", (0.02, 0.13, 0.11), 0.9,
                    noise_bump=0.5, noise_scale=10)
    M["window"] = mat("Window", (1.0, 0.72, 0.32), 0.4,
                      emission=(1.0, 0.62, 0.22),
                      emission_strength=2.6)
    M["moon"] = mat("Moon", (0.95, 0.97, 1.0), 0.5,
                    emission=(0.9, 0.94, 1.0), emission_strength=2.2)
    M["halo"] = mat("MoonHalo", (0.7, 0.82, 1.0), 1.0,
                    emission=(0.55, 0.7, 1.0),
                    emission_strength=0.35, alpha=0.07)
    M["star_dot"] = mat("SkyStar", (1, 1, 1), 0.5,
                        emission=(1, 1, 1), emission_strength=2.0)
    M["mist"] = mat("Mist", (0.65, 0.78, 0.95), 1.0,
                    emission=(0.35, 0.5, 0.75),
                    emission_strength=0.22, alpha=0.06)
    M["hull"] = mat("HullWood", (0.30, 0.16, 0.09), 0.75,
                    noise_bump=0.55, noise_scale=6)
    M["hull_trim"] = mat("HullTrim", (0.62, 0.30, 0.14), 0.65,
                         noise_bump=0.4, noise_scale=8)
    M["deck"] = mat("Deck", (0.45, 0.30, 0.18), 0.85,
                    noise_bump=0.5, noise_scale=9)
    M["rope"] = mat("Rope", (0.62, 0.50, 0.34), 0.95,
                    noise_bump=0.7, noise_scale=24)
    M["crate"] = mat("Crate", (0.50, 0.35, 0.20), 0.85,
                     noise_bump=0.5, noise_scale=7)
    M["pole"] = mat("Pole", (0.38, 0.25, 0.14), 0.8,
                    noise_bump=0.4, noise_scale=12)
    M["coat"] = mat("FerrymanCoat", (0.10, 0.24, 0.30), 0.9,
                    noise_bump=0.6, noise_scale=18)
    M["coat2"] = mat("PassengerCoat", (0.72, 0.22, 0.16), 0.9,
                     noise_bump=0.6, noise_scale=20)
    M["skin"] = mat("Skin", (0.92, 0.66, 0.50), 0.65,
                    noise_bump=0.25, noise_scale=26)
    M["skin2"] = mat("SkinChild", (0.96, 0.74, 0.58), 0.65,
                     noise_bump=0.25, noise_scale=26)
    M["hair"] = mat("HairGrey", (0.72, 0.74, 0.78), 0.95,
                    noise_bump=0.7, noise_scale=30)
    M["hair2"] = mat("HairDark", (0.10, 0.06, 0.05), 0.9,
                     noise_bump=0.6, noise_scale=28)
    M["hat"] = mat("Hat", (0.78, 0.58, 0.28), 0.9,
                   noise_bump=0.6, noise_scale=22)
    M["scarf"] = mat("ScarfGold", (0.95, 0.62, 0.14), 0.9,
                     noise_bump=0.6, noise_scale=24)
    M["scarf2"] = mat("ScarfTeal", (0.10, 0.55, 0.55), 0.9,
                      noise_bump=0.6, noise_scale=24)
    M["dark"] = mat("Dark", (0.04, 0.04, 0.06), 0.5)
    M["boot"] = mat("Boot", (0.12, 0.08, 0.06), 0.7)
    M["lantern_core"] = mat("LanternCore", (1.0, 0.78, 0.42), 0.4,
                            emission=(1.0, 0.66, 0.26),
                            emission_strength=4.5)
    M["lantern_frame"] = mat("LanternFrame", (0.16, 0.10, 0.07),
                             0.55, 0.4)
    M["paper_star"] = mat("PaperStar", (1.0, 0.84, 0.45), 0.55,
                          emission=(1.0, 0.72, 0.28),
                          emission_strength=1.55)
    M["ripple"] = mat("Ripple", (0.65, 0.82, 1.0), 0.4,
                      emission=(0.45, 0.65, 0.95),
                      emission_strength=0.8, alpha=0.5)
    M["firefly"] = mat("Firefly", (1.0, 0.9, 0.5), 0.4,
                       emission=(1.0, 0.85, 0.4),
                       emission_strength=3.0)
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
             rot=(0, 0, 0), vertices=20):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices, radius=radius, depth=depth,
        location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    return _finish(o, material, parent)


def cone(name, loc, r1, r2, depth, material, parent=None,
         rot=(0, 0, 0), vertices=18):
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=r1, radius2=r2, depth=depth,
        location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    return _finish(o, material, parent)


def torus(name, loc, major, minor, material, parent=None,
          rot=(0, 0, 0), scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=36, minor_segments=10, major_radius=major,
        minor_radius=minor, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    o.scale = scale
    return _finish(o, material, parent)


def plane(name, loc, scale, material, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_plane_add(location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    o.rotation_euler = rot
    return _finish(o, material, parent, smooth=False)


def set_between(obj, a, b, radius):
    """Stretch a unit cylinder (depth 1, radius 1) between points."""
    a, b = Vector(a), Vector(b)
    d = b - a
    length = max(d.length, 1e-5)
    obj.location = (a + b) / 2
    obj.scale = (radius, radius, length)
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(
        d.normalized())


def unit_cylinder(name, material):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=16, radius=1.0, depth=1.0, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    return _finish(o, material, None)


def star_prism(name, radius, depth, material):
    pts = []
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5
        r = radius if i % 2 == 0 else radius * 0.48
        pts.append((r * math.cos(ang), r * math.sin(ang)))
    verts = [(x, -depth / 2, z) for x, z in pts] + \
            [(x, depth / 2, z) for x, z in pts]
    faces = [tuple(range(9, -1, -1)), tuple(range(10, 20))]
    for i in range(10):
        j = (i + 1) % 10
        faces.append((i, j, j + 10, i + 10))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    o = bpy.data.objects.new(name, mesh)
    return _finish(o, material, None, smooth=False)


# ------------------------------------------------------------ director
def build_shot_list(P):
    """Validated coverage from the performance camera endpoints."""
    from production.director import Shot, ShotList

    def cam(t):
        c = P.camera_at(min(t, DUR - 0.001))
        return c["pos"], c["target"], c["lens"]

    specs = [
        ("wide_crossing", 0.0, 4.0, "wide", "left", 30.0,
         (0.0, 0.42),
         "establish river, moon, boat crossing left to right"),
        ("close_two_shot", 4.0, 8.0, "two_shot", "left", 25.0,
         (0.42, 0.78),
         "two-shot acting: pole strokes, passenger raises star"),
        ("reverse_hero", 8.0, 12.0, "medium", "center", 8.0,
         (0.78, 1.0),
         "reverse hero: star release and float-up, both look up"),
    ]
    shots = []
    for sid, t0, t1, scale, side, eye, phase, purpose in specs:
        p0, g0, l0 = cam(t0)
        p1, g1, l1 = cam(t1)
        shots.append(Shot(
            sid, t0, t1, subject="ferry", purpose=purpose,
            scale=scale, lens_mm=l0, lens_end_mm=l1,
            cam_start=p0, cam_end=p1, target=g0, target_end=g1,
            screen_side=side, eyeline_deg=eye,
            action_phase=phase))
    return ShotList(shots, duration=DUR)


# ------------------------------------------------------------ build
def build_environment(S, P):
    plane("Sky", (0, 9.5, 3.2), (17, 7.5, 1), M["sky"],
          rot=(R(90), 0, 0))
    sphere("Moon", P.MOON_POS, (0.55, 0.18, 0.55), M["moon"])
    rng = random.Random(31)
    for i in range(90):
        s = rng.uniform(0.012, 0.038)
        sphere(f"SkyStar{i}", (rng.uniform(-8, 8), 9.2,
                               rng.uniform(1.6, 7.6)),
               (s, s * 0.4, s), M["star_dot"], seg=8)
    # far shore: hills, pines, hut windows (two value layers)
    for i, (x, y, sx, sz, mkey) in enumerate([
            (-5.5, 7.0, 3.4, 1.5, "shore_far"),
            (-1.5, 7.4, 4.2, 1.9, "shore_far"),
            (3.0, 7.2, 3.8, 1.6, "shore_far"),
            (6.5, 7.0, 3.0, 1.3, "shore_far"),
            (-4.2, 5.2, 2.6, 0.95, "shore"),
            (0.4, 5.6, 3.2, 1.1, "shore"),
            (4.6, 5.3, 2.8, 0.9, "shore")]):
        sphere(f"Hill{i}", (x, y, 0), (sx, 1.0, sz), M[mkey], seg=20)
    for i in range(26):
        x = rng.uniform(-7.5, 7.5)
        y = rng.uniform(4.4, 6.2)
        h = rng.uniform(0.55, 1.15)
        cone(f"Pine{i}", (x, y, h / 2 + 0.25), 0.22, 0.02, h,
             M["pine"], vertices=10)
        cylinder(f"PineTrunk{i}", (x, y, 0.18), 0.035, 0.4,
                 M["hull"], vertices=8)
    for i, (x, y, z) in enumerate([(-3.4, 4.9, 0.55),
                                   (2.2, 5.1, 0.62),
                                   (5.4, 4.8, 0.5),
                                   (-6.0, 5.3, 0.7)]):
        box(f"Hut{i}", (x, y, z - 0.18), (0.34, 0.22, 0.24),
            M["shore"], bevel=0.02)
        cone(f"HutRoof{i}", (x, y, z + 0.18), 0.48, 0.05, 0.3,
             M["pine"], vertices=4, rot=(0, 0, R(45)))
        plane(f"HutWindow{i}", (x, y - 0.23, z - 0.16),
              (0.09, 0.11, 1), M["window"], rot=(R(90), 0, 0))
    # water + moon glitter lane + ripples
    plane("Water", (0, 1.5, 0), (16, 8, 1), M["water"])
    S["glitter"] = []
    for i in range(34):
        u = i / 33.0
        x = P.MOON_POS[0] + 0.55 * u + rng.uniform(-0.35, 0.35) \
            * (0.3 + u)
        y = 4.6 - 6.4 * u
        w = 0.05 + 0.30 * u * rng.uniform(0.5, 1.0)
        g = plane(f"Glitter{i}", (x, y, 0.012), (w, 0.035, 1),
                  M["glitter"])
        S["glitter"].append((g, w, rng.uniform(0, 6.28)))
    S["ripples"] = []
    for i in range(4):
        r = torus(f"Ripple{i}", (0, 0, 0.015), 1.0, 0.016,
                  M["ripple"], scale=(1, 0.45, 0.25))
        S["ripples"].append(r)
    S["mist"] = []
    for i, (x, y, z, sx) in enumerate([(-3, 3.4, 0.55, 3.2),
                                       (2.5, 2.6, 0.4, 2.6),
                                       (-0.5, 4.4, 0.8, 4.0),
                                       (4.5, 3.8, 0.6, 2.8)]):
        m = sphere(f"Mist{i}", (x, y, z), (sx, 0.35, 0.30),
                   M["mist"], seg=16)
        S["mist"].append((m, x))
    S["fireflies"] = []
    for i in range(18):
        f = sphere(f"Firefly{i}", (0, 0, 1), (0.022,) * 3,
                   M["firefly"], seg=8)
        S["fireflies"].append((f, rng.uniform(-4, 4),
                                rng.uniform(0.8, 3.2),
                                rng.uniform(0.3, 1.5),
                                rng.uniform(0, 6.28)))


def build_boat(S, P):
    boat = empty("Boat", (0, 0, 0))
    S["boat"] = boat
    sphere("Hull", (0, 0, 0.16), (1.38, 0.50, 0.34), M["hull"],
           parent=boat, seg=28)
    torus("Gunwale", (0, 0, 0.42), 1.0, 0.045, M["hull_trim"],
          parent=boat, scale=(1.30, 0.46, 0.7))
    box("Deck", (0, 0, 0.34), (1.12, 0.36, 0.045), M["deck"],
        parent=boat, bevel=0.03)
    for i, x in enumerate((-0.85, -0.3, 0.25, 0.8)):
        box(f"DeckPlank{i}", (x, 0, 0.395), (0.02, 0.36, 0.012),
            M["hull"], parent=boat)
    cone("BowPost", (1.28, 0, 0.62), 0.07, 0.03, 0.55,
         M["hull_trim"], parent=boat, rot=(0, R(-14), 0))
    cone("SternPost", (-1.28, 0, 0.58), 0.07, 0.03, 0.48,
         M["hull_trim"], parent=boat, rot=(0, R(14), 0))
    # lantern post at bow + swinging lantern
    cylinder("LanternPost", (1.02, 0, 1.02), 0.035, 1.15,
             M["pole"], parent=boat)
    cylinder("LanternArm", (1.02, 0, 1.58), 0.025, 0.4, M["pole"],
             parent=boat, rot=(R(90), 0, 0))
    pivot = empty("LanternPivot", P.LANTERN_PIVOT_LOCAL,
                  parent=boat)
    S["lantern_pivot"] = pivot
    cylinder("LanternChain", (0, 0, -0.14), 0.012, 0.28,
             M["lantern_frame"], parent=pivot, vertices=8)
    box("LanternCore", (0, 0, -0.40), (0.085, 0.085, 0.11),
        M["lantern_core"], parent=pivot, bevel=0.02)
    for sx in (-1, 1):
        for sy in (-1, 1):
            box(f"LanternEdge{sx}{sy}",
                (sx * 0.095, sy * 0.095, -0.40),
                (0.014, 0.014, 0.13), M["lantern_frame"],
                parent=pivot)
    cone("LanternCap", (0, 0, -0.24), 0.16, 0.03, 0.10,
         M["lantern_frame"], parent=pivot, vertices=4,
         rot=(0, 0, R(45)))
    box("LanternBase", (0, 0, -0.53), (0.11, 0.11, 0.02),
        M["lantern_frame"], parent=pivot)
    # cargo: crates, rope coil, bench, folded blanket
    box("Crate1", (-1.02, 0.18, 0.52), (0.17, 0.15, 0.14),
        M["crate"], parent=boat, bevel=0.02, rot=(0, 0, R(8)))
    box("Crate2", (-0.98, 0.16, 0.78), (0.13, 0.12, 0.11),
        M["crate"], parent=boat, bevel=0.02, rot=(0, 0, R(-6)))
    torus("RopeCoil", (0.78, 0.22, 0.42), 0.13, 0.035, M["rope"],
          parent=boat, scale=(1, 1, 0.55))
    torus("RopeCoil2", (0.78, 0.22, 0.48), 0.10, 0.03, M["rope"],
          parent=boat, scale=(1, 1, 0.55))
    box("Bench", (0.42, 0.08, 0.52), (0.30, 0.20, 0.04),
        M["deck"], parent=boat, bevel=0.015)
    box("Blanket", (0.10, -0.24, 0.44), (0.24, 0.13, 0.05),
        M["scarf2"], parent=boat, bevel=0.03, rot=(0, 0, R(10)))
    sphere("Buoy", (-1.15, -0.30, 0.30), (0.11,) * 3,
           M["coat2"], parent=boat)
    torus("BuoyBand", (-1.15, -0.30, 0.30), 0.11, 0.025,
          M["deck"], parent=boat, rot=(R(90), 0, 0))


def build_ferryman(S, P):
    g = empty("Ferryman", P.FERRYMAN_LOCAL, parent=S["boat"])
    S["ferryman"] = g
    cone("FCoat", (0, 0, 0.62), 0.34, 0.20, 1.24, M["coat"],
         parent=g, vertices=22)
    sphere("FChest", (0.02, 0, 1.22), (0.24, 0.20, 0.26),
           M["coat"], parent=g)
    torus("FBelt", (0, 0, 0.92), 0.245, 0.035, M["rope"],
          parent=g, scale=(1, 0.88, 0.7))
    torus("FScarf", (0.02, 0, 1.44), 0.145, 0.055, M["scarf"],
          parent=g, scale=(1, 0.9, 0.8))
    box("FScarfTail", (0.16, -0.10, 1.22), (0.055, 0.02, 0.20),
        M["scarf"], parent=g, bevel=0.02, rot=(0, R(10), 0))
    for sy in (-1, 1):
        box(f"FBoot{sy}", (0.10, sy * 0.13, 0.05),
            (0.15, 0.065, 0.055), M["boot"], parent=g, bevel=0.02)
    head = empty("FHead", (0.03, 0, 1.62), parent=g)
    S["f_head"] = head
    sphere("FHeadMesh", (0, 0, 0.02), (0.155, 0.145, 0.175),
           M["skin"], parent=head)
    cone("FBeard", (0.10, 0, -0.14), 0.11, 0.02, 0.34, M["hair"],
         parent=head, rot=(0, R(168), 0), vertices=16)
    sphere("FNose", (0.15, 0, 0.0), (0.045, 0.04, 0.05),
           M["skin"], parent=head)
    for sy in (-1, 1):
        sphere(f"FEar{sy}", (0, sy * 0.145, 0.02),
               (0.035, 0.02, 0.05), M["skin"], parent=head)
        eye = sphere(f"FEye{sy}", (0.125, sy * 0.062, 0.055),
                     (0.026, 0.022, 0.030), M["dark"], parent=head)
        S.setdefault("f_eyes", []).append(eye)
        box(f"FBrow{sy}", (0.13, sy * 0.062, 0.115),
            (0.02, 0.045, 0.014), M["hair"], parent=head,
            rot=(0, R(-12), 0))
    cylinder("FHatBrim", (0, 0, 0.17), 0.27, 0.025, M["hat"],
             parent=head, vertices=24)
    cone("FHatTop", (0, 0, 0.27), 0.16, 0.10, 0.20, M["hat"],
         parent=head, vertices=20)
    torus("FHatBand", (0, 0, 0.19), 0.155, 0.022, M["coat2"],
          parent=head, scale=(1, 1, 0.8))


def build_passenger(S, P):
    g = empty("Passenger", (P.PASSENGER_LOCAL[0],
                            P.PASSENGER_LOCAL[1], 0.56),
              parent=S["boat"])
    S["passenger"] = g
    cone("PCoat", (0, 0, 0.20), 0.24, 0.15, 0.52, M["coat2"],
         parent=g, vertices=20)
    sphere("PChest", (0.01, 0, 0.42), (0.17, 0.15, 0.18),
           M["coat2"], parent=g)
    torus("PScarf", (0.01, 0, 0.56), 0.11, 0.045, M["scarf2"],
          parent=g, scale=(1, 0.9, 0.8))
    for sy in (-1, 1):
        cylinder(f"PLeg{sy}", (0.20, sy * 0.09, -0.10), 0.05,
                 0.34, M["coat"], parent=g,
                 rot=(0, R(58), 0), vertices=12)
        box(f"PBoot{sy}", (0.33, sy * 0.09, -0.24),
            (0.09, 0.045, 0.04), M["boot"], parent=g, bevel=0.015)
    head = empty("PHead", (0.02, 0, 0.72), parent=g)
    S["p_head"] = head
    sphere("PHeadMesh", (0, 0, 0.02), (0.145, 0.135, 0.155),
           M["skin2"], parent=head)
    sphere("PHair", (-0.055, 0, 0.095), (0.135, 0.13, 0.125),
           M["hair2"], parent=head)
    sphere("PHairBun", (-0.13, 0, 0.16), (0.07,) * 3, M["hair2"],
           parent=head)
    for sy in (-1, 1):
        sphere(f"PCheek{sy}", (0.115, sy * 0.075, -0.03),
               (0.035, 0.04, 0.035), M["coat2"], parent=head)
        eye = sphere(f"PEye{sy}", (0.108, sy * 0.058, 0.045),
                     (0.020, 0.018, 0.026), M["dark"], parent=head)
        S.setdefault("p_eyes", []).append(eye)
    sphere("PNose", (0.14, 0, 0.0), (0.035, 0.032, 0.04),
           M["skin2"], parent=head)


def build_lights_camera(S, P):
    world = bpy.data.worlds.new("NightWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.02, 0.05, 0.12, 1)
    bg.inputs[1].default_value = 0.55
    bpy.context.scene.world = world

    def light(name, typ, loc, energy, color, parent=None):
        data = bpy.data.lights.new(name, typ)
        data.energy = energy
        data.color = color
        o = bpy.data.objects.new(name, data)
        o.location = loc
        return link(o, parent)

    moon = light("MoonLight", 'SUN', P.MOON_POS, 1.5,
                 (0.62, 0.74, 1.0))
    moon.rotation_euler = (R(52), R(-18), R(-32))
    light("RimLight", 'POINT', (0, 3.2, 2.4), 26.0,
          (0.35, 0.65, 1.0))
    S["lantern_light"] = light(
        "LanternLight", 'POINT', (0, 0, -0.40), 14.0,
        (1.0, 0.66, 0.30), parent=S["lantern_pivot"])
    S["star_light"] = light("StarLight", 'POINT', (0, 0, 1.2),
                            6.0, (1.0, 0.76, 0.38))
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.clip_end = 60.0
    cam = bpy.data.objects.new("Cam", cam_data)
    link(cam)
    bpy.context.scene.camera = cam
    S["cam"] = cam


def build_scene(profile="stop"):
    from animation import ferry_performance as P
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_materials()
    S = {"profile": profile, "P": P}
    S["shot_list"] = build_shot_list(P)
    S["director_report"] = S["shot_list"].continuity_report()
    build_environment(S, P)
    build_boat(S, P)
    build_ferryman(S, P)
    build_passenger(S, P)
    # world-space limbs / pole / star (set every frame)
    S["f_arm_near"] = unit_cylinder("FArmNear", M["coat"])
    S["f_arm_far"] = unit_cylinder("FArmFar", M["coat"])
    S["f_hand_near"] = sphere("FHandNear", (0, 0, 0),
                              (0.055,) * 3, M["skin"])
    S["f_hand_far"] = sphere("FHandFar", (0, 0, 0),
                             (0.055,) * 3, M["skin"])
    S["p_arm_l"] = unit_cylinder("PArmL", M["coat2"])
    S["p_arm_r"] = unit_cylinder("PArmR", M["coat2"])
    S["p_hand_l"] = sphere("PHandL", (0, 0, 0), (0.042,) * 3,
                           M["skin2"])
    S["p_hand_r"] = sphere("PHandR", (0, 0, 0), (0.042,) * 3,
                           M["skin2"])
    S["pole"] = unit_cylinder("Pole", M["pole"])
    S["star"] = star_prism("PaperStar", P.STAR_RADIUS * 1.55,
                           0.045, M["paper_star"])
    build_lights_camera(S, P)
    S["build_seconds"] = time.time() - t0
    return S


# ------------------------------------------------------------ apply
def _head_aim(head, head_world, target, max_yaw=0.7,
              max_pitch=0.55):
    d = Vector(target) - Vector(head_world)
    yaw = math.atan2(d.y, d.x) if d.length > 1e-6 else 0.0
    # characters face +x (bow); yaw about z, pitch about y
    yaw = max(-max_yaw, min(max_yaw, yaw))
    horiz = max(math.hypot(d.x, d.y), 1e-6)
    pitch = math.atan2(d.z, horiz)
    pitch = max(-max_pitch, min(max_pitch, pitch))
    head.rotation_euler = (0, -pitch, yaw)


def apply_frame(S, t):
    P = S["P"]
    pose_t = P.pose_time(t, 2) if S["profile"] == "stop" else t
    ch = P.channels(pose_t)
    face = P.facial_state(pose_t)
    boat = P.boat_pos(pose_t)
    S["boat"].location = boat
    S["boat"].rotation_euler = (R(P.boat_rock(pose_t)),
                                R(P.boat_pitch(pose_t)), 0)
    # ferryman lean with the stroke; passenger sway + reach
    S["ferryman"].rotation_euler = (
        0, R(-P.ferryman_lean_deg(pose_t) * 0.55), 0)
    sway = math.sin(pose_t * 1.7) * 2.2
    S["passenger"].rotation_euler = (
        R(sway), R(-6 * ch["star_raise"]), 0)
    S["lantern_pivot"].rotation_euler = (
        R(P.lantern_swing(pose_t) * 0.6),
        R(P.lantern_swing(pose_t)), 0)
    bpy.context.view_layer.update()
    # pole + ferryman hands locked to it (near grip + far lower grip)
    pole = P.pole_state(pose_t)
    set_between(S["pole"], pole["tip_world"], pole["top_world"],
                0.030)
    grip = Vector(pole["grip_world"])
    S["f_hand_near"].location = grip
    far_grip = grip + Vector(pole["dir"]) * -0.42
    S["f_hand_far"].location = far_grip
    fw = P.ferryman_world(pose_t)
    lean = R(-P.ferryman_lean_deg(pose_t) * 0.55)
    for key, shoulder_local, hand in (
            ("f_arm_near", P.SHOULDER_LOCAL, grip),
            ("f_arm_far", P.FAR_SHOULDER_LOCAL, far_grip)):
        local = (P.FERRYMAN_LOCAL[0] + shoulder_local[0],
                 P.FERRYMAN_LOCAL[1] + shoulder_local[1],
                 P.FERRYMAN_LOCAL[2] + shoulder_local[2] - 0.35)
        # lean rotates shoulder about ferryman feet (approx, small)
        lx = local[0] - P.FERRYMAN_LOCAL[0]
        lz = local[2] - P.FERRYMAN_LOCAL[2]
        local = (P.FERRYMAN_LOCAL[0] + lx * math.cos(lean)
                 + lz * math.sin(-lean) * -1,
                 local[1],
                 P.FERRYMAN_LOCAL[2] + lz * math.cos(lean))
        shoulder = P.boat_local_to_world(local, pose_t)
        elbow = (Vector(shoulder) + Vector(hand)) / 2 + \
            Vector((0, -0.06 if "near" in key else 0.10, -0.16))
        # two-segment look via one bent placement: shoulder->elbow
        # is the visible upper arm; forearm drawn by second pass
        set_between(S[key], shoulder, elbow, 0.062)
        S.setdefault("forearms", {})
        fk = key + "_fore"
        if fk not in S["forearms"]:
            S["forearms"][fk] = unit_cylinder(
                fk, M["coat"])
        set_between(S["forearms"][fk], elbow, hand, 0.052)
    # passenger hands to star (boat-local -> world)
    hands = P.passenger_hands(pose_t)
    pw = P.passenger_world(pose_t)
    for side, arm_key, hand_key, sy in (
            ("L", "p_arm_l", "p_hand_l", -1),
            ("R", "p_arm_r", "p_hand_r", 1)):
        hand = P.boat_local_to_world(hands[side], pose_t)
        S[hand_key].location = hand
        shoulder = P.boat_local_to_world(
            (P.PASSENGER_LOCAL[0] + 0.03,
             P.PASSENGER_LOCAL[1] + sy * 0.15, 1.02), pose_t)
        elbow = (Vector(shoulder) + Vector(hand)) / 2 + \
            Vector((-0.04, sy * 0.05, -0.10))
        set_between(S[arm_key], shoulder, elbow, 0.048)
        S.setdefault("forearms", {})
        fk = arm_key + "_fore"
        if fk not in S["forearms"]:
            S["forearms"][fk] = unit_cylinder(fk, M["coat2"])
        set_between(S["forearms"][fk], elbow, hand, 0.040)
    # star: world path, spin after release, glow light follows
    star = P.star_pos(pose_t)
    S["star"].location = star
    spin = 0.0
    if pose_t > P.STAR_RELEASE_T:
        spin = (pose_t - P.STAR_RELEASE_T) * 0.55
    S["star"].rotation_euler = (0, R(14) * math.sin(pose_t * 1.3),
                                spin)
    glow = P.star_glow(pose_t)
    S["star_light"].location = star
    S["star_light"].data.energy = 3.0 + glow * 9.0
    s = 0.9 + glow * 0.35
    S["star"].scale = (s, s, s)
    S["lantern_light"].data.energy = \
        11.0 + ch["lantern_glow"] * 7.0 \
        + math.sin(pose_t * 9.0) * 0.8
    # heads gaze + blink (eye squash)
    f_head_w = P.boat_local_to_world(
        (P.FERRYMAN_LOCAL[0] + 0.03, P.FERRYMAN_LOCAL[1],
         P.FERRYMAN_LOCAL[2] + 1.62), pose_t)
    p_head_w = P.boat_local_to_world(
        (P.PASSENGER_LOCAL[0] + 0.02, P.PASSENGER_LOCAL[1],
         1.28), pose_t)
    _head_aim(S["f_head"], f_head_w, face["ferryman_gaze"])
    _head_aim(S["p_head"], p_head_w, face["passenger_gaze"])
    for eye in S["f_eyes"]:
        eye.scale = (0.026, 0.022,
                     0.030 * (1 - 0.85 * face["ferryman_blink"]))
    for eye in S["p_eyes"]:
        eye.scale = (0.020, 0.018,
                     0.026 * (1 - 0.85 * face["passenger_blink"]))
    # water life: ripples, glitter shimmer, mist, fireflies
    phase = P.ripple_phase(pose_t)
    for i, r in enumerate(S["ripples"]):
        u = (phase + i / len(S["ripples"])) % 1.0
        sc = 0.55 + u * 1.5
        r.location = (boat[0] - 0.4 + u * 0.3, boat[1] - 0.15,
                      0.015)
        r.scale = (sc, sc * 0.45, 0.25)
    shimmer = P.moon_shimmer(pose_t)
    for g, w, seed in S["glitter"]:
        f = 0.55 + 0.45 * math.sin(pose_t * 2.6 + seed) * shimmer
        g.scale = (w * max(f, 0.15), 0.035, 1)
    for m, x0 in S["mist"]:
        m.location.x = x0 + math.sin(pose_t * 0.22 + x0) * 0.45
    for f, x0, y0, z0, seed in S["fireflies"]:
        f.location = (x0 + math.sin(pose_t * 0.7 + seed) * 0.35,
                      y0 + math.cos(pose_t * 0.5 + seed) * 0.2,
                      z0 + math.sin(pose_t * 1.1 + seed * 2) * 0.12)
        pulse = 0.6 + 0.4 * math.sin(pose_t * 3.0 + seed * 3)
        f.scale = (0.022 * pulse,) * 3
    # camera from performance (director-validated coverage)
    cam = P.camera_at(pose_t)
    S["cam"].location = cam["pos"]
    direction = Vector(cam["target"]) - Vector(cam["pos"])
    S["cam"].rotation_mode = 'QUATERNION'
    S["cam"].rotation_quaternion = direction.to_track_quat(
        '-Z', 'Y')
    S["cam"].data.lens = cam["lens"]
    bpy.context.view_layer.update()
    return {"shot": cam["name"], "pose_t": pose_t,
            "star": tuple(star), "grip": tuple(grip)}


# ------------------------------------------------------------ render
def configure_render(res, samples):
    sc = bpy.context.scene
    rx, ry = (int(v) for v in res.split("x"))
    if rx <= 0 or ry <= 0:
        raise ValueError("resolution must be positive: %r" % res)
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.10
    sc.cycles.use_fast_gi = True
    sc.cycles.ao_bounces_render = 1
    sc.cycles.use_light_tree = True
    sc.cycles.use_denoising = True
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
    sc.view_settings.exposure = 0.12
    return sc


def main(argv=None):
    if bpy is None:
        raise RuntimeError("night_ferry must run inside Blender")
    argv = sys.argv[sys.argv.index("--") + 1:] \
        if argv is None and "--" in sys.argv else (argv or [])
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--res", default="480x854")
    ap.add_argument("--samples", type=int, default=6)
    ap.add_argument("--profile", default="stop",
                    choices=("stop", "smooth"))
    ap.add_argument("--still", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--start-frame", type=int, default=0)
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--blend-out", default=None)
    a = ap.parse_args(argv)
    if a.samples < 1 or a.start_frame < 0 or a.step < 1:
        ap.error("samples/step must be >= 1, start-frame >= 0")
    t0 = time.time()
    S = build_scene(a.profile)
    sc = configure_render(a.res, a.samples)
    os.makedirs(a.out, exist_ok=True)
    print("BUILD_SECONDS %.2f" % S["build_seconds"], flush=True)
    print("OBJECTS %d" % len(bpy.data.objects), flush=True)
    print("DIRECTOR_REPORT", json.dumps(
        {k: S["director_report"][k]
         for k in ("ok", "problems") if k in S["director_report"]}),
        flush=True)
    if a.blend_out:
        apply_frame(S, 10.5)
        bpy.ops.wm.save_as_mainfile(filepath=a.blend_out)
        print("BLEND_SAVED", a.blend_out, flush=True)
    if a.still is not None:
        for ts in a.still.split(","):
            t = float(ts)
            if not 0.0 <= t <= DUR:
                raise ValueError("still time out of range: %r" % t)
            rep = apply_frame(S, t)
            sc.render.filepath = os.path.join(
                a.out, f"ferry_{a.profile}_t{t:05.2f}.png")
            bpy.ops.render.render(write_still=True)
            print("STILL_DONE", t, rep["shot"], flush=True)
        print("STILLS_SECONDS %.1f" % (time.time() - t0),
              flush=True)
        return 0
    n = int(DUR * FPS)
    if a.limit:
        n = min(n, a.start_frame + a.limit)
    for i in range(a.start_frame, n, a.step):
        apply_frame(S, i / FPS)
        sc.render.filepath = os.path.join(a.out, f"f{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        if i % 24 == 0:
            print(f"FRAME {i}/{n} {time.time()-t0:.0f}s",
                  flush=True)
    print("RENDER_DONE %.1fs" % (time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    main()
