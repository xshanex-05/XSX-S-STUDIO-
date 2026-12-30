"""XSX Studio detective character v3 -- reusable procedural builder.

Drop-in replacement for the flat toy detective in build_noir_shot.py
(lathe coat + sphere head, every part parented flat to one empty, so
nothing could bend). This builder keeps the same calling convention

    parts = build_detective_v3(scene, M, part)

but returns a real joint hierarchy of empties so shorts can pose /
keyframe it: root -> hips/chest/neck/head, shoulder->elbow->wrist->
finger joints, hip->knee->ankle. Rotating any joint empty rotates
everything below it around that joint.

Conventions (same as build_noir_shot.py):
  * character faces -Y, feet on z=0, built at the origin -- move /
    rotate parts["root"] afterwards, not before.
  * M is the material dict from build_noir_shot.py (coat, trouser,
    skin, hair, hat, scarf, shirt, shoe, seal, paper ...). Missing
    keys fall back to built-in materials, so M={} also works.
  * part(obj) is the caller's registration callback (in
    build_noir_shot.py it appends to `parts` and parents to the
    Detective empty). It is called for every object created; final
    parenting into the joint hierarchy is applied afterwards with
    world transforms preserved, so a part() that reparents is safe.
    part=None is allowed.

Adult proportions: ~1.80 m to crown (7.5 heads), hat top ~1.90 m.
Face is a dense sphere deformed by sculpt-like plane rules (jaw
taper, cheekbones, brow ridge, eye-socket hollow, chin) plus
separate cheek / jaw / nose / lid / brow / ear masses. Coat is a
fold-rippled lathe with lapels, collar, double-breasted buttons,
belt + buckle, pocket flaps and a back vent. Hands are palm +
thenar mound + 4 fingers x 3 segments + 2-segment thumb, each
segment on its own joint empty.

Standalone test (headless clay/hero still):
  blender -b --python character_v2.py
  -> output/character-v3-test.png
"""
import bpy
import math
import os
from mathutils import Vector

# ---------------------------------------------------------------- state
_P = None          # parts dict being built
_part_cb = None    # caller registration callback
_M = {}            # material dict (caller supplied + fallbacks)


def _ss(e0, e1, x):
    """Smoothstep, works with e0 > e1 (reversed edges)."""
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def _gauss(x, width):
    return math.exp(-(x * x) / (2.0 * width * width))


def _fallback_mat(name, color, rough=0.6, sheen=0.0, sss=0.0):
    m = bpy.data.materials.new("V3_" + name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]

    def setin(k, v):        # socket names drift between Blender versions
        if k in bsdf.inputs:
            bsdf.inputs[k].default_value = v

    setin("Base Color", (*color, 1))
    setin("Roughness", rough)
    if sheen:
        setin("Sheen Weight", sheen)
        setin("Sheen Color", (*color, 1))
        setin("Sheen Roughness", 0.5)
    if sss:
        setin("Subsurface Weight", sss)
        setin("Subsurface Radius", (0.6, 0.25, 0.15))
    return m


_FALLBACKS = {
    "coat":    ((0.003, 0.006, 0.018), dict(rough=0.5, sheen=0.6)),
    "trouser": ((0.018, 0.02, 0.03), dict(rough=0.75, sheen=0.3)),
    "skin":    ((0.36, 0.19, 0.12), dict(rough=0.55, sss=0.35)),
    "hair":    ((0.014, 0.011, 0.009), dict(rough=0.45, sheen=0.5)),
    "hat":     ((0.012, 0.015, 0.026), dict(rough=0.6, sheen=0.4)),
    "scarf":   ((0.16, 0.008, 0.012), dict(rough=0.85, sheen=0.9)),
    "shirt":   ((0.42, 0.38, 0.31), dict(rough=0.8)),
    "shoe":    ((0.03, 0.022, 0.018), dict(rough=0.3)),
    "seal":    ((0.4, 0.025, 0.025), dict(rough=0.35)),
    "paper":   ((0.45, 0.39, 0.29), dict(rough=0.85)),
    "tie":     ((0.13, 0.012, 0.018), dict(rough=0.6, sheen=0.5)),
    "eyeWhite": ((0.62, 0.59, 0.55), dict(rough=0.22)),
    "iris":    ((0.035, 0.020, 0.012), dict(rough=0.08)),
    "pupil":   ((0.004, 0.003, 0.003), dict(rough=0.15)),
    "skinShadow": ((0.16, 0.085, 0.055), dict(rough=0.7)),
    "lips":    ((0.32, 0.12, 0.09), dict(rough=0.5)),
    "buckle":  ((0.45, 0.34, 0.14), dict(rough=0.32)),
    "nail":    ((0.62, 0.45, 0.4), dict(rough=0.35)),
}


def _mat(key):
    if key not in _M or _M[key] is None:
        color, kw = _FALLBACKS[key]
        _M[key] = _fallback_mat(key, color, **kw)
    return _M[key]


# ------------------------------------------------------------- plumbing
def _register(obj, parent):
    """Call caller part() (may reparent), then parent into the joint
    hierarchy preserving the world transform the object was built at."""
    bpy.context.view_layer.update()   # matrix_world is stale until evaluated
    world = obj.matrix_world.copy()
    if _part_cb is not None:
        _part_cb(obj)
    if parent is not None:
        obj.parent = parent
        bpy.context.view_layer.update()
        obj.matrix_parent_inverse = parent.matrix_world.inverted()
        obj.matrix_world = world
    _P["all_objects"].append(obj)
    return obj


def _empty(name, loc, parent):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.empty_display_type = 'SPHERE'
    o.empty_display_size = 0.035
    o.location = loc
    bpy.context.view_layer.update()
    return _register(o, parent)


def _smooth(obj):
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _apply_scale(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    # explicit flags: defaults bake location/rotation into the mesh,
    # leaving the object origin at the world origin
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return obj


def _ellipsoid(name, loc, radii, material, parent, rot=(0, 0, 0),
               segments=32, rings=24):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc,
                                         segments=segments, ring_count=rings)
    o = bpy.context.object
    o.name = name
    o.scale = radii
    o.rotation_euler = rot
    _apply_scale(o)
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _rbox(name, loc, dims, material, parent, rot=(0, 0, 0), bevel=0.008):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.scale = (dims[0] / 2, dims[1] / 2, dims[2] / 2)
    _apply_scale(o)
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL')
        mod.width = bevel
        mod.segments = 3
        sub = o.modifiers.new("sub", 'SUBSURF')
        sub.levels = 1
        sub.render_levels = 1
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _segment(name, p1, p2, r1, r2, material, parent, verts=20):
    """Tapered tube between two world points (limb / finger segment)."""
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    bpy.ops.mesh.primitive_cone_add(radius1=r1, radius2=r2, depth=d.length,
                                    location=(p1 + p2) / 2, vertices=verts)
    o = bpy.context.object
    o.name = name
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _cyl(name, loc, radius, depth, material, parent, rot=(0, 0, 0),
         scale=(1, 1, 1), verts=28):
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth,
                                        location=loc, rotation=rot,
                                        vertices=verts)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _torus(name, loc, major, minor, material, parent, rot=(0, 0, 0),
           scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor,
                                     major_segments=36, minor_segments=12,
                                     location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _prism(name, points_xz, y, thickness, material, parent, rot=(0, 0, 0),
           loc=(0, 0, 0)):
    """Flat extruded polygon in the XZ plane (lapels, tie, shirt V).
    Vertices are stored relative to the polygon centroid so rot
    pivots in place instead of swinging around the world origin."""
    n = len(points_xz)
    cx = sum(p[0] for p in points_xz) / n
    cz = sum(p[1] for p in points_xz) / n
    verts = ([(x - cx, -thickness / 2, z - cz) for x, z in points_xz] +
             [(x - cx, thickness / 2, z - cz) for x, z in points_xz])
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.location = (cx + loc[0], y + loc[1], cz + loc[2])
    o.rotation_euler = rot
    if material:
        o.data.materials.append(material)
    return _register(o, parent)


def _lathe(name, profile, material, parent, scale_xy=(1, 1), segments=48,
           fold_amp=0.0, fold_count=9, fold_below=1.1):
    """Elliptical lathe; optional cloth-fold ripple growing below a height."""
    verts, faces = [], []
    for r, z in profile:
        for i in range(segments):
            a = 2 * math.pi * i / segments
            rr = r
            if fold_amp and z < fold_below:
                k = _ss(fold_below, fold_below - 0.55, z)
                # keep the front (-Y, a ~ -pi/2) calmer than sides/back
                front = 0.35 + 0.65 * abs(math.cos(a))
                rr *= 1.0 + fold_amp * k * front * math.sin(a * fold_count + 0.7)
            verts.append((rr * math.cos(a) * scale_xy[0],
                          rr * math.sin(a) * scale_xy[1], z))
    for j in range(len(profile) - 1):
        for i in range(segments):
            a = j * segments + i
            b = j * segments + (i + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


# ----------------------------------------------------------------- head
def _build_head(head_j):
    skin, hair_m = _mat("skin"), _mat("hair")
    cx, cy, cz = 0.0, 0.0, 1.685          # head centre; chin ~1.56, crown 1.81
    rx, ry, rz = 0.093, 0.104, 0.126

    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(cx, cy, cz),
                                         segments=64, ring_count=48)
    head = bpy.context.object
    head.name = "V3_Head"
    # sculpt-like plane deformation on the unit sphere, then scale
    for v in head.data.vertices:
        nx, ny, nz = v.co.x, v.co.y, v.co.z
        x, y, z = nx, ny, nz
        # jaw taper: narrower below the cheek line, chin stays centred.
        # v3: taper is planar (stronger, straighter run cheek->chin)
        # so the jaw reads as a plane edge, not a sphere with balls on it.
        x *= 1.0 - 0.34 * _ss(-0.02, -0.80, nz)
        # jaw angle: mass at the BACK corners only (masseter plane),
        # front of the jaw stays clean -- no cheek/jaw ball masses in v3.
        x *= 1.0 + 0.09 * _gauss(nz + 0.52, 0.16) * _ss(0.55, 0.95, abs(nx)) \
            * _ss(-0.55, 0.25, ny)
        # cheekbones: ridge pushed out AND forward along a diagonal
        cheek = _gauss(nz + 0.10, 0.17) * _ss(0.45, 0.95, abs(nx))
        x *= 1.0 + 0.045 * cheek
        # temple flattening
        x *= 1.0 - 0.055 * _ss(0.35, 0.9, nz) * _ss(0.55, 0.95, abs(nx))
        front = _ss(-0.25, -0.85, ny)     # 1 at the face plane
        # planar cheek: blend the front cheek toward a flat plane so
        # light breaks across it instead of wrapping a ball
        cheek_plane = _gauss(nz + 0.30, 0.30) * _gauss(abs(nx) - 0.52, 0.34) * front
        y = y * (1.0 - 0.45 * cheek_plane) + (-0.80) * (0.45 * cheek_plane)
        y -= 0.035 * cheek * front        # zygomatic ridge forward
        # hollow under the cheekbone, deeper than v2 for plane contrast
        y += 0.065 * _gauss(nz + 0.40, 0.15) * _gauss(abs(nx) - 0.50, 0.26) * front
        # forehead recedes going up; brow ridge pushes out (stronger:
        # the ridge, not the eyeball, should carry the eye area)
        y += 0.10 * _ss(0.35, 1.0, nz) * front
        y -= 0.075 * _gauss(nz - 0.30, 0.12) * front
        # eye-socket hollow either side of the nose bridge, deeper
        y += 0.10 * _gauss(nz - 0.13, 0.12) * _gauss(abs(nx) - 0.40, 0.19) * front
        # nose bridge root pinch between the eyes
        y += 0.03 * _gauss(nz - 0.16, 0.10) * _gauss(nx, 0.16) * front
        # philtrum + mouth indent, chin protrusion wide and flat
        y += 0.045 * _gauss(nz + 0.50, 0.07) * _gauss(nx, 0.22) * front
        y += 0.05 * _gauss(nz + 0.58, 0.08) * _gauss(nx, 0.34) * front
        y -= 0.085 * _gauss(nz + 0.86, 0.17) * _gauss(nx, 0.46) * front
        # under-chin tuck so the chin has an underside plane
        y += 0.06 * _ss(-0.92, -1.0, nz) * front
        # flatter occiput
        y *= 1.0 - 0.05 * _ss(0.5, 1.0, ny)
        v.co = (x * rx, y * ry, z * rz)
    head.data.materials.append(skin)
    _smooth(head)
    _P["head_mesh"] = _register(head, head_j)

    # v3: NO separate cheek/jaw/chin ellipsoids -- they read as balls
    # stuck on a sphere at phone size. All of that structure now lives
    # in the head-mesh deformation above.

    # nose: narrower bridge, smaller tip/wings, set closer to the face
    _segment("V3_NoseBridge", (0, -0.084, 1.722), (0, -0.100, 1.674),
             0.0085, 0.0125, skin, head_j, verts=16)
    _ellipsoid("V3_NoseTip", (0, -0.103, 1.663), (0.0135, 0.014, 0.012),
               skin, head_j)
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V3_Nostril{side}", (s * 0.0135, -0.095, 1.650),
                   (0.0095, 0.011, 0.008), skin, head_j)

    # eyes v3: smaller almond ball set deeper, iris larger relative to
    # the visible white, upper lid covering the top ~40% so the eye
    # reads as a lid aperture, not a doll ball. Socket shadow is dark
    # skin (v2 used lip pink, which ringed the eye).
    _P["eyes"], _P["brows"] = {}, {}
    for s, side in ((-1, "L"), (1, "R")):
        ex, ey, ez = s * 0.037, -0.086, 1.703
        _ellipsoid(f"V3_Socket{side}", (ex, ey + 0.010, ez + 0.002),
                   (0.017, 0.008, 0.011), _mat("skinShadow"), head_j)
        ball = _ellipsoid(f"V3_Eye{side}", (ex, ey, ez),
                          (0.0145, 0.011, 0.0100), _mat("eyeWhite"), head_j)
        _ellipsoid(f"V3_Iris{side}", (ex, ey - 0.0085, ez + 0.0012),
                   (0.0068, 0.0045, 0.0068), _mat("iris"), head_j)
        _ellipsoid(f"V3_Pupil{side}", (ex, ey - 0.0115, ez + 0.0012),
                   (0.0032, 0.0025, 0.0032), _mat("pupil"), head_j)
        # upper lid: skin cap over the ball top; pass-1 angle (34 deg)
        # drooped into sad cartoon eyes, 22 deg keeps the aperture open.
        # No lash-line torus: pass 1 read as eyeliner ring.
        _ellipsoid(f"V3_UpperLid{side}", (ex, ey + 0.001, ez + 0.0095),
                   (0.0175, 0.012, 0.0085), skin, head_j,
                   rot=(math.radians(22), 0, s * math.radians(-4)))
        _torus(f"V3_LowerLid{side}", (ex, ey - 0.002, ez - 0.0055),
               0.0135, 0.0020, skin, head_j,
               rot=(math.radians(90), 0, 0), scale=(1.18, 1, 0.72))
        # brow: on the ridge, inner end lower (determined, not slab)
        b1 = (s * 0.011, -0.093, 1.727)
        b2 = (s * 0.038, -0.096, 1.734)
        b3 = (s * 0.063, -0.083, 1.729)
        brow = [_segment(f"V3_Brow{side}a", b1, b2, 0.0064, 0.0074,
                         hair_m, head_j, verts=10),
                _segment(f"V3_Brow{side}b", b2, b3, 0.0074, 0.0038,
                         hair_m, head_j, verts=10)]
        _P["eyes"][side], _P["brows"][side] = ball, brow

    # mouth v3: wider, flatter, less protruding; line carries it
    _ellipsoid("V3_LipUpper", (0, -0.082, 1.623), (0.028, 0.008, 0.0058),
               _mat("lips"), head_j)
    _ellipsoid("V3_LipLower", (0, -0.080, 1.612), (0.023, 0.009, 0.0068),
               _mat("lips"), head_j)
    _rbox("V3_MouthLine", (0, -0.086, 1.6175), (0.054, 0.005, 0.0032),
          _mat("iris"), head_j, bevel=0.0015)

    # ears v3: smaller and flatter against the head
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V3_Ear{side}", (s * 0.087, 0.006, 1.692),
                   (0.010, 0.022, 0.031), skin, head_j,
                   rot=(0, 0, s * math.radians(-6)))
        _torus(f"V3_EarRim{side}", (s * 0.095, 0.006, 1.694),
               0.017, 0.0038, skin, head_j,
               rot=(0, math.radians(90), 0), scale=(1, 1, 1.35))

    # hair masses under the fedora: back, sides, sideburns, nape, fringe
    _ellipsoid("V3_HairBack", (0, 0.045, 1.720), (0.096, 0.072, 0.105),
               hair_m, head_j)
    _ellipsoid("V3_HairNape", (0, 0.082, 1.625), (0.072, 0.038, 0.055),
               hair_m, head_j)
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V3_HairSide{side}", (s * 0.080, 0.028, 1.730),
                   (0.024, 0.062, 0.078), hair_m, head_j)
        # sideburn short + tucked back: pass 1 hung like black ear tags
        _rbox(f"V3_Sideburn{side}", (s * 0.083, -0.018, 1.694),
              (0.012, 0.020, 0.040), hair_m, head_j, bevel=0.005)
        # fringe swept back/up: v2 masses read as a black cap hatless
        _ellipsoid(f"V3_Fringe{side}", (s * 0.044, -0.045, 1.798),
                   (0.042, 0.024, 0.020), hair_m, head_j,
                   rot=(math.radians(26), 0, s * math.radians(-10)))
    _ellipsoid("V3_FringeC", (0, -0.050, 1.806), (0.044, 0.024, 0.019),
               hair_m, head_j, rot=(math.radians(28), 0, 0))

    _build_hat(head_j)


def _build_hat(head_j):
    hat_m, scarf_m = _mat("hat"), _mat("scarf")
    tilt = (math.radians(5), 0, math.radians(-4))
    hat = _empty("V3_Hat", (0, -0.004, 1.778), head_j)
    _P["hat"] = hat
    # brim: drooping lathe ring (front dips lower via the hat tilt).
    # Lathes are built in world space around the hat empty's height;
    # parenting preserves world transform, tilt lives on the empty.
    hz = 1.778
    _lathe("V3_HatBrim", [(0.001, hz + 0.012), (0.10, hz + 0.010),
                          (0.155, hz + 0.004), (0.195, hz - 0.010),
                          (0.212, hz - 0.024)],
           hat_m, hat, scale_xy=(1.0, 1.10), segments=56)
    # crown with a soft top dent, pinched front
    crown = _lathe("V3_HatCrown", [(0.001, hz + 0.128), (0.070, hz + 0.126),
                                   (0.108, hz + 0.112), (0.122, hz + 0.070),
                                   (0.126, hz + 0.018), (0.128, hz - 0.004)],
                   hat_m, hat, scale_xy=(0.96, 1.10), segments=56)
    for v in crown.data.vertices:      # front pinch
        if v.co.y < -0.07 and v.co.z > hz + 0.05:
            v.co.x *= 0.82
    _lathe("V3_HatBand", [(0.130, hz + 0.040), (0.132, hz + 0.012),
                          (0.131, hz - 0.002)],
           scarf_m, hat, scale_xy=(0.97, 1.11), segments=56)
    _rbox("V3_HatBow", (-0.118, -0.045, hz + 0.020), (0.020, 0.045, 0.034),
          scarf_m, hat, rot=(0, 0, math.radians(12)), bevel=0.006)
    hat.rotation_euler = tilt   # after parenting: children follow the pivot


# ---------------------------------------------------------------- torso
def _build_torso(root, hips_j, chest_j, neck_j):
    coat_m, skin = _mat("coat"), _mat("skin")

    # neck + trapezius + adam's apple (neck joint drives head + neck)
    _segment("V3_Neck", (0, 0.004, 1.475), (0, -0.004, 1.615),
             0.052, 0.044, skin, neck_j, verts=24)
    _ellipsoid("V3_AdamsApple", (0, -0.047, 1.565), (0.016, 0.012, 0.018),
               skin, neck_j)
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V3_Trap{side}", (s * 0.105, 0.012, 1.478),
                   (0.105, 0.062, 0.045), coat_m, chest_j,
                   rot=(0, 0, s * math.radians(-16)))

    # tailored coat body: shoulders -> chest -> waist -> flared skirt
    coat = _lathe("V3_Coat", [(0.001, 0.60), (0.248, 0.615), (0.254, 0.70),
                              (0.230, 0.86), (0.200, 1.02), (0.190, 1.13),
                              (0.206, 1.28), (0.226, 1.40), (0.220, 1.475),
                              (0.168, 1.535), (0.102, 1.565), (0.001, 1.575)],
                  coat_m, hips_j, scale_xy=(1.04, 0.79), segments=56,
                  fold_amp=0.035, fold_count=9, fold_below=1.12)
    _P["coat"] = coat
    # shoulder pads / deltoid caps so arms grow out of the coat
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V3_ShoulderPad{side}", (s * 0.200, 0, 1.452),
                   (0.070, 0.072, 0.068), coat_m, chest_j)
    # coat front opening shadow line below the buttons (hugs the skirt)
    _segment("V3_CoatOpening", (0, -0.152, 1.03), (0, -0.198, 0.635),
             0.005, 0.006, _mat("iris"), hips_j, verts=10)
    # back vent
    _segment("V3_CoatVent", (0, 0.168, 0.95), (0, 0.198, 0.635),
             0.005, 0.006, _mat("iris"), hips_j, verts=10)

    # shirt V + tie + collar points
    _prism("V3_ShirtV", [(-0.050, 1.545), (0.050, 1.545), (0.015, 1.32),
                         (-0.015, 1.32)], -0.160, 0.026, _mat("shirt"), chest_j)
    _prism("V3_Tie", [(-0.015, 1.535), (0.015, 1.535), (0.010, 1.36),
                      (0.0, 1.325), (-0.010, 1.36)], -0.176, 0.014,
           _mat("tie"), chest_j)
    _rbox("V3_TieKnot", (0, -0.178, 1.538), (0.034, 0.026, 0.040),
          _mat("tie"), chest_j, rot=(math.radians(10), 0, 0), bevel=0.008)
    for s, side in ((-1, "L"), (1, "R")):
        _prism(f"V3_ShirtCollar{side}",
               [(s * 0.012, 1.558), (s * 0.068, 1.540), (s * 0.052, 1.492),
                (s * 0.020, 1.512)], -0.162, 0.014, _mat("shirt"), chest_j)

    # lapels: notched prisms folded back from the chest, + coat collar
    for s, side in ((-1, "L"), (1, "R")):
        _prism(f"V3_Lapel{side}",
               [(s * 0.030, 1.300), (s * 0.128, 1.395), (s * 0.150, 1.470),
                (s * 0.088, 1.512), (s * 0.104, 1.548), (s * 0.042, 1.552)],
               -0.172, 0.020, coat_m, chest_j,
               rot=(math.radians(6), s * math.radians(-14), 0))
    _torus("V3_CoatCollar", (0, 0.016, 1.528), 0.088, 0.026, coat_m, chest_j,
           rot=(math.radians(82), 0, 0), scale=(1.12, 1, 1.25))

    # double-breasted buttons (2 x 3), all above the belt
    _P["buttons"] = []
    for i, (bz, by) in enumerate(((1.345, -0.170), (1.240, -0.164),
                                  (1.145, -0.156))):
        for s in (-1, 1):
            _P["buttons"].append(
                _cyl(f"V3_Button{i}_{s}", (s * 0.072, by, bz), 0.015, 0.010,
                     _mat("buckle"), chest_j if bz > 1.15 else hips_j,
                     rot=(math.radians(90), 0, 0), verts=18))

    # belt + buckle + keepers (hugs the waist, not a handle)
    belt = _torus("V3_Belt", (0, 0, 1.085), 0.192, 0.017, _mat("shoe"),
                  hips_j, scale=(1.04, 0.79, 1.35))
    _P["belt"] = belt
    _rbox("V3_Buckle", (0, -0.164, 1.085), (0.064, 0.016, 0.046),
          _mat("buckle"), hips_j, bevel=0.006)
    _rbox("V3_BuckleHole", (0, -0.171, 1.085), (0.042, 0.009, 0.026),
          _mat("shoe"), hips_j, bevel=0.004)
    for s in (-1, 1):
        _rbox(f"V3_BeltKeeper{s}", (s * 0.145, -0.112, 1.085),
              (0.024, 0.018, 0.058), _mat("shoe"), hips_j,
              rot=(0, 0, s * math.radians(38)), bevel=0.005)

    # pocket flaps + chest welt pocket with pocket square
    for s, side in ((-1, "L"), (1, "R")):
        _rbox(f"V3_Pocket{side}", (s * 0.150, -0.130, 0.955),
              (0.110, 0.024, 0.042), coat_m, hips_j,
              rot=(math.radians(-6), s * math.radians(-24),
                   s * math.radians(4)), bevel=0.008)
    _rbox("V3_WeltPocket", (-0.135, -0.145, 1.408), (0.080, 0.016, 0.020),
          coat_m, chest_j, rot=(0, math.radians(26), math.radians(-8)),
          bevel=0.005)
    _prism("V3_PocketSquare", [(-0.168, 1.416), (-0.130, 1.416),
                               (-0.149, 1.448)], -0.152, 0.009,
           _mat("scarf"), chest_j, rot=(0, math.radians(20), 0))

    # scarf wrap over the collar + hanging tail with fringe
    _torus("V3_ScarfWrap", (0, 0.002, 1.508), 0.092, 0.029, _mat("scarf"),
           chest_j, rot=(math.radians(88), 0, 0), scale=(1.08, 1, 1.18))
    tail = _rbox("V3_ScarfTail", (0.152, -0.160, 1.262),
                 (0.070, 0.022, 0.42), _mat("scarf"), chest_j,
                 rot=(math.radians(-5), 0, math.radians(3)), bevel=0.010)
    _P["scarf_tail"] = tail
    for i in range(5):
        _rbox(f"V3_ScarfFringe{i}", (0.126 + i * 0.013, -0.178, 1.028),
              (0.006, 0.008, 0.048), _mat("scarf"), chest_j, bevel=0.002)


# ------------------------------------------------------------ arms/hands
def _finger(name, base, direction, lengths, radius, curl, parent):
    """3-segment finger; each segment hangs off its own joint empty.
    direction/curl are world-space unit-ish vectors; curl bends each
    successive segment toward the palm."""
    joints, meshes = [], []
    p = Vector(base)
    d = Vector(direction).normalized()
    c = Vector(curl).normalized()
    par = parent
    for i, ln in enumerate(lengths):
        j = _empty(f"{name}_J{i}", tuple(p), par)
        q = p + d * ln
        r = radius * (1.0 - 0.16 * i)
        meshes.append(_segment(f"{name}_S{i}", tuple(p), tuple(q),
                               r, r * 0.82, _mat("skin"), j, verts=14))
        _ellipsoid(f"{name}_Knuckle{i}", tuple(q), (r * 0.92,) * 3,
                   _mat("skin"), j, segments=16, rings=12)
        joints.append(j)
        par, p = j, q
        d = (d + c * (0.55 + 0.35 * i)).normalized()   # increasing curl
    # nail on the fingertip segment
    tip = p - d * lengths[-1] * 0.35
    _rbox(f"{name}_Nail", tuple(tip + Vector((0, 0, radius * 0.75))),
          (radius * 1.15, radius * 1.5, 0.003), _mat("nail"), joints[-1],
          bevel=0.0015)
    return {"joints": joints, "segments": meshes}


def _hand(side, wrist_j, wrist_pos, palm_dir, palm_normal, grip):
    """Palm + thenar mound + 4 fingers + thumb. palm_dir points from
    wrist to fingertips, palm_normal faces out of the palm."""
    skin = _mat("skin")
    w = Vector(wrist_pos)
    d = Vector(palm_dir).normalized()
    n = Vector(palm_normal).normalized()
    side_v = d.cross(n).normalized()          # across the knuckles
    if side == "L":
        side_v = -side_v
    palm_c = w + d * 0.052
    palm = _rbox(f"V3_Palm{side}", tuple(palm_c), (0.078, 0.028, 0.098),
                 skin, wrist_j, bevel=0.012)
    # orient palm box: local Z along fingers, Y along palm normal
    m = palm.matrix_world.copy()
    basis = (side_v, n, d)
    for col in range(3):
        for row in range(3):
            m[row][col] = basis[col][row]
    m.translation = palm_c
    palm.matrix_world = m
    thenar = _ellipsoid(f"V3_Thenar{side}",
                        tuple(palm_c - side_v * 0.026 + n * 0.010 - d * 0.018),
                        (0.024, 0.018, 0.042), skin, wrist_j)
    fingers = {}
    specs = [("Index", 0.027, (0.040, 0.028, 0.022)),
             ("Middle", 0.009, (0.045, 0.032, 0.024)),
             ("Ring", -0.009, (0.042, 0.030, 0.022)),
             ("Pinky", -0.026, (0.032, 0.022, 0.018))]
    for fname, off, lengths in specs:
        base = palm_c + d * 0.048 + side_v * off
        fingers[fname] = _finger(f"V3_Finger{side}{fname}", tuple(base),
                                 tuple(d), lengths, 0.0105,
                                 tuple(-n * grip + d * 0.15), wrist_j)
    # thumb: 2 longer segments off the thenar mound, angled across palm
    tbase = palm_c - side_v * 0.034 - d * 0.020 + n * 0.008
    tdir = (d * 0.75 - side_v * 0.45 + n * 0.25).normalized()
    thumb = _finger(f"V3_Thumb{side}", tuple(tbase), tuple(tdir),
                    (0.042, 0.034), 0.0115, tuple(-n * grip * 0.8), wrist_j)
    return {"palm": palm, "thenar": thenar, "fingers": fingers,
            "thumb": thumb}


def _build_arm(side, s, chest_j, shoulder_pos, elbow_pos, wrist_pos,
               palm_dir, palm_normal, grip):
    coat_m = _mat("coat")
    sh = _empty(f"V3_Shoulder{side}", shoulder_pos, chest_j)
    el = _empty(f"V3_Elbow{side}", elbow_pos, sh)
    wr = _empty(f"V3_Wrist{side}", wrist_pos, el)
    # upper arm sleeve (shoulder->elbow) + elbow ball
    _segment(f"V3_UpperArm{side}", shoulder_pos, elbow_pos,
             0.072, 0.055, coat_m, sh, verts=24)
    _ellipsoid(f"V3_ElbowBall{side}", elbow_pos, (0.054, 0.054, 0.054),
               coat_m, el)
    # forearm sleeve tapering to a cuff at the wrist
    _segment(f"V3_Forearm{side}", elbow_pos, wrist_pos,
             0.053, 0.041, coat_m, el, verts=24)
    cuff_dir = (Vector(wrist_pos) - Vector(elbow_pos)).normalized()
    cuff_c = Vector(wrist_pos) - cuff_dir * 0.028
    cuff = _cyl(f"V3_Cuff{side}", tuple(cuff_c), 0.047, 0.055, coat_m, wr,
                verts=24)
    cuff.rotation_mode = 'QUATERNION'
    cuff.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(cuff_dir)
    _torus(f"V3_CuffTrim{side}", tuple(Vector(wrist_pos) - cuff_dir * 0.004),
           0.045, 0.006, _mat("scarf"), wr,
           rot=tuple(Vector((0, 0, 1)).rotation_difference(cuff_dir).to_euler()))
    hand = _hand(side, wr, wrist_pos, palm_dir, palm_normal, grip)
    return {"shoulder": sh, "elbow": el, "wrist": wr, "hand": hand}


# ----------------------------------------------------------------- legs
def _build_leg(side, s, hips_j, hip_pos, knee_pos, ankle_pos):
    trouser, shoe_m = _mat("trouser"), _mat("shoe")
    hip = _empty(f"V3_Hip{side}", hip_pos, hips_j)
    knee = _empty(f"V3_Knee{side}", knee_pos, hip)
    ankle = _empty(f"V3_Ankle{side}", ankle_pos, knee)
    _segment(f"V3_Thigh{side}", hip_pos, knee_pos, 0.088, 0.062,
             trouser, hip, verts=24)
    _ellipsoid(f"V3_KneeBall{side}", knee_pos, (0.058, 0.058, 0.058),
               trouser, knee)
    _segment(f"V3_Shin{side}", knee_pos, ankle_pos, 0.057, 0.041,
             trouser, knee, verts=24)
    # trouser cuff break above the shoe
    _cyl(f"V3_TrouserCuff{side}",
         (ankle_pos[0], ankle_pos[1], ankle_pos[2] + 0.045),
         0.049, 0.055, trouser, ankle, verts=24)
    # shoe: sole + tapered upper + toe cap + heel (toe points -Y)
    ax, ay = ankle_pos[0], ankle_pos[1]
    sole = _rbox(f"V3_Sole{side}", (ax, ay - 0.055, 0.016),
                 (0.098, 0.285, 0.030), shoe_m, ankle, bevel=0.012)
    upper = _ellipsoid(f"V3_Shoe{side}", (ax, ay - 0.045, 0.052),
                       (0.048, 0.128, 0.045), shoe_m, ankle)
    _ellipsoid(f"V3_ToeCap{side}", (ax, ay - 0.148, 0.040),
               (0.044, 0.055, 0.034), shoe_m, ankle)
    _rbox(f"V3_Heel{side}", (ax, ay + 0.062, 0.028), (0.082, 0.070, 0.056),
          shoe_m, ankle, bevel=0.010)
    _rbox(f"V3_ShoeStrap{side}", (ax, ay - 0.030, 0.096),
          (0.092, 0.050, 0.016), shoe_m, ankle,
          rot=(math.radians(-14), 0, 0), bevel=0.006)
    return {"hip": hip, "knee": knee, "ankle": ankle,
            "shoe": upper, "sole": sole}


# -------------------------------------------------------------- builder
def build_detective_v3(scene, M, part):
    """Build the detective at the origin facing -Y. Returns dict of
    animatable joint empties + key meshes (see module docstring)."""
    global _P, _part_cb, _M
    _P = {"all_objects": []}
    _part_cb = part
    _M = dict(M) if M else {}

    root = _empty("V3_Root", (0, 0, 0), None)
    hips_j = _empty("V3_Hips", (0, 0, 0.98), root)
    chest_j = _empty("V3_Chest", (0, 0, 1.34), root)
    neck_j = _empty("V3_NeckJoint", (0, 0, 1.52), chest_j)
    head_j = _empty("V3_HeadJoint", (0, 0, 1.60), neck_j)
    _P.update(root=root, hips=hips_j, chest=chest_j, neck=neck_j,
              head=head_j)

    _build_torso(root, hips_j, chest_j, neck_j)
    _build_head(head_j)

    # arms: left hangs relaxed by the coat, right forearm raised in
    # front holding the envelope (hero pose from build_noir_shot.py)
    _P["arm_L"] = _build_arm(
        "L", -1, chest_j,
        (-0.215, 0.0, 1.448), (-0.295, 0.015, 1.165), (-0.265, -0.085, 0.905),
        palm_dir=(-0.10, -0.30, -1.0), palm_normal=(0.85, -0.45, 0.1),
        grip=0.45)
    _P["arm_R"] = _build_arm(
        "R", 1, chest_j,
        (0.215, 0.0, 1.448), (0.302, 0.010, 1.170), (0.238, -0.205, 0.985),
        palm_dir=(0.05, -0.55, -0.80), palm_normal=(-0.25, -0.90, 0.35),
        grip=1.0)
    # flat aliases for quick keyframing
    for side in ("L", "R"):
        for joint in ("shoulder", "elbow", "wrist"):
            _P[f"{joint}_{side}"] = _P[f"arm_{side}"][joint]
        _P[f"hand_{side}"] = _P[f"arm_{side}"]["hand"]

    # envelope gripped in the right hand
    env = _rbox("V3_Envelope", (0.235, -0.268, 0.910), (0.172, 0.011, 0.116),
                _mat("paper"), _P["wrist_R"],
                rot=(math.radians(-18), 0, math.radians(-7)), bevel=0.004)
    _cyl("V3_EnvSeal", (0.235, -0.281, 0.910), 0.019, 0.008, _mat("seal"),
         _P["wrist_R"], rot=(math.radians(72), 0, 0), verts=20)
    _P["envelope"] = env

    # legs: left planted, right stepping forward (-Y)
    _P["leg_L"] = _build_leg("L", -1, hips_j,
                             (-0.105, 0.0, 0.965), (-0.118, -0.028, 0.525),
                             (-0.128, 0.018, 0.105))
    _P["leg_R"] = _build_leg("R", 1, hips_j,
                             (0.105, 0.0, 0.965), (0.128, -0.105, 0.535),
                             (0.142, -0.168, 0.105))
    for side in ("L", "R"):
        for joint in ("hip", "knee", "ankle"):
            _P[f"{joint}_{side}"] = _P[f"leg_{side}"][joint]

    bpy.context.view_layer.update()
    return _P


# --------------------------------------------------------- standalone test
def _test_render():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    scene = bpy.context.scene

    registered = []

    def part(o):            # mimic build_noir_shot.py's part()
        registered.append(o)
        return o

    parts = build_detective_v3(scene, {}, part)
    parts["root"].rotation_euler = (0, 0, math.radians(10))
    print(f"V3 objects={len(parts['all_objects'])} registered={len(registered)}")
    zs = [o.matrix_world.translation.z for o in parts["all_objects"]]
    print(f"V3 joint/mesh origin z range {min(zs):.3f}..{max(zs):.3f}")

    # ground + backdrop
    def flat_mat(name, color, rough=0.9):
        return _fallback_mat(name, color, rough=rough)
    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, 0))
    ground = bpy.context.object
    ground.name = "TestGround"
    ground.data.materials.append(flat_mat("Ground", (0.045, 0.05, 0.065)))
    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 2.6, 3.0),
                                     rotation=(math.radians(90), 0, 0))
    back = bpy.context.object
    back.name = "TestBackdrop"
    back.data.materials.append(flat_mat("Backdrop", (0.03, 0.04, 0.06)))

    def light(name, loc, color, energy, size=1.5):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.color, ld.energy, ld.size = color, energy, size
        o = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(o)
        o.location = loc
        d = Vector((0, 0, 1.0)) - o.location
        o.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
        return o

    light("Key", (-2.4, -3.0, 3.2), (1.0, 0.78, 0.55), 650, 2.0)
    light("Rim", (2.6, 1.8, 2.8), (0.35, 0.75, 1.0), 900, 2.0)
    light("Fill", (2.2, -3.2, 1.2), (0.7, 0.8, 1.0), 170, 2.5)

    world = bpy.data.worlds.new("TestWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.012, 0.018, 0.032, 1)
    bg.inputs["Strength"].default_value = 0.5

    cam_data = bpy.data.cameras.new("TestCam")
    cam = bpy.data.objects.new("TestCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.location = (1.45, -3.55, 1.42)
    cam_data.lens = 52
    d = Vector((0, 0, 0.96)) - cam.location
    cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()

    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 800
    scene.view_settings.view_transform = 'AgX'
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "output", "character-v3-test.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print("V3 STILL", out)


if __name__ == "__main__":
    _test_render()
