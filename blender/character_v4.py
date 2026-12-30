"""XSX Studio detective character v4 -- face pass overlay on v3.

Wrapper, not a fork: build_detective_v4() calls build_detective_v3()
(checkpoint untouched), then removes only the v3 eye / brow / nose
objects and rebuilds them, parented to the same head joint. Everything
else (head planes, hat, coat, hands, rig) is exactly v3.

Face changes vs v3 (batch5):
  * Eyes: ball smaller and sunk 3 mm deeper, iris larger relative to
    the aperture and dropped slightly, upper lid lowered to cover the
    top of the iris, lower lid is a flat crescent (the v3 torus read
    as an eye-bag ring), skin corner pieces pinch the white into an
    almond so no full white ring shows around the iris.
  * Brows: flattened tapered loft following an arch (peak over the
    outer third, thin tail) instead of two round tube segments that
    read as slabs/sausages.
  * Nose: bridge is a flattened tilted mass blended with side masses,
    tip is wider than tall and pulled back, wings smaller and tucked,
    nostrils are shadow dimples under the tip, not balls.
"""
import bpy
import math
import os
from mathutils import Vector

from character_v3 import build_detective_v3

_REMOVE_PREFIXES = ("V3_Eye", "V3_Iris", "V3_Pupil", "V3_Socket",
                    "V3_UpperLid", "V3_LowerLid", "V3_Brow",
                    "V3_NoseBridge", "V3_NoseTip", "V3_Nostril")

_part_cb = None


def _register(obj, parent):
    bpy.context.view_layer.update()
    world = obj.matrix_world.copy()
    if _part_cb is not None:
        _part_cb(obj)
    if parent is not None:
        obj.parent = parent
        bpy.context.view_layer.update()
        obj.matrix_parent_inverse = parent.matrix_world.inverted()
        obj.matrix_world = world
    return obj


def _smooth(obj):
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _ellipsoid(name, loc, radii, material, parent, rot=(0, 0, 0),
               segments=32, rings=24):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=loc,
                                         segments=segments, ring_count=rings)
    o = bpy.context.object
    o.name = name
    o.scale = radii
    o.rotation_euler = rot
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _loft(name, stations, material, parent, sides=12):
    """Tube along stations [(x,y,z, ry, rz), ...] with elliptical
    cross-sections in the YZ plane -- a flattened, tapering brow."""
    verts, faces = [], []
    for x, y, z, ry, rz in stations:
        for i in range(sides):
            a = 2 * math.pi * i / sides
            verts.append((x, y + ry * math.cos(a), z + rz * math.sin(a)))
    for j in range(len(stations) - 1):
        for i in range(sides):
            a = j * sides + i
            b = j * sides + (i + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    # end caps as fans around the station centres
    c0 = len(verts); verts.append(stations[0][:3])
    c1 = len(verts); verts.append(stations[-1][:3])
    last = (len(stations) - 1) * sides
    for i in range(sides):
        faces.append((c0, (i + 1) % sides, i))
        faces.append((c1, last + i, last + (i + 1) % sides))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    if material:
        o.data.materials.append(material)
    _smooth(o)
    return _register(o, parent)


def _darken(material, name, factor):
    """Copy a material with its base colour scaled (socket/nostril shadow)."""
    m = material.copy()
    m.name = name
    bsdf = m.node_tree.nodes["Principled BSDF"]
    c = bsdf.inputs["Base Color"].default_value
    bsdf.inputs["Base Color"].default_value = (
        c[0] * factor, c[1] * factor, c[2] * factor, 1)
    return m


def _build_face_v4(parts, mats):
    head_j = parts["head"]
    skin, hair_m = mats["skin"], mats["hair"]
    socket_m = _darken(skin, "V4_SocketShadow", 0.62)
    nostril_m = _darken(skin, "V4_NostrilShadow", 0.45)

    # ---- nose: flattened bridge + side blends, wide flat tip, tucked wings
    # pass 1: bridge vanished into the face and the tip read as a flat
    # pancake disc with pig-nostril dots -- bridge/tip pushed forward,
    # tip narrower and deeper, nostril shadows smaller and tucked under.
    # pass 2: bridge read as a thin scratch line, tip+wings as three
    # small balls -- bridge widened, wings pulled in/down to merge
    # into one tip mass.
    _ellipsoid("V4_NoseBridge", (0, -0.089, 1.698), (0.0115, 0.0105, 0.030),
               skin, head_j, rot=(math.radians(-10), 0, 0))
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V4_NoseBlend{side}", (s * 0.012, -0.083, 1.690),
                   (0.009, 0.009, 0.024), skin, head_j,
                   rot=(math.radians(-10), 0, s * math.radians(10)))
    _ellipsoid("V4_NoseTip", (0, -0.097, 1.663), (0.0135, 0.0105, 0.010),
               skin, head_j, rot=(math.radians(10), 0, 0))
    _ellipsoid("V4_Columella", (0, -0.093, 1.653), (0.0045, 0.006, 0.006),
               skin, head_j)
    for s, side in ((-1, "L"), (1, "R")):
        _ellipsoid(f"V4_NoseWing{side}", (s * 0.0115, -0.093, 1.656),
                   (0.0085, 0.008, 0.0065), skin, head_j,
                   rot=(0, s * math.radians(-18), s * math.radians(14)))
        _ellipsoid(f"V4_Nostril{side}", (s * 0.0070, -0.090, 1.651),
                   (0.0032, 0.0028, 0.0018), nostril_m, head_j)

    # ---- eyes + brows
    parts["eyes"], parts["brows"] = {}, {}
    for s, side in ((-1, "L"), (1, "R")):
        ex, ey, ez = s * 0.037, -0.083, 1.703   # ball sunk vs v3 (-0.086)
        _ellipsoid(f"V4_Socket{side}", (ex, ey + 0.007, ez + 0.001),
                   (0.0185, 0.006, 0.0105), socket_m, head_j)
        ball = _ellipsoid(f"V4_Eye{side}", (ex, ey, ez),
                          (0.0140, 0.0095, 0.0090), mats["eyeWhite"], head_j)
        # iris larger vs aperture, centre dropped 1 mm: relaxed gaze,
        # lids clip it top and bottom instead of a white ring showing.
        # pass 1 aperture was too pinched (beady); lids eased 1 mm open.
        _ellipsoid(f"V4_Iris{side}", (ex, ey - 0.0072, ez - 0.0010),
                   (0.0074, 0.0042, 0.0074), mats["iris"], head_j)
        _ellipsoid(f"V4_Pupil{side}", (ex, ey - 0.0102, ez - 0.0010),
                   (0.0033, 0.0022, 0.0033), mats["pupil"], head_j)
        # upper lid lowered over the iris top; outer end lifted (almond slant)
        _ellipsoid(f"V4_UpperLid{side}", (ex, ey + 0.0005, ez + 0.0058),
                   (0.0168, 0.0105, 0.0072), skin, head_j,
                   rot=(math.radians(26), 0, s * math.radians(7)))
        # lower lid: flat crescent covering the bottom white, no torus ring
        _ellipsoid(f"V4_LowerLid{side}", (ex, ey + 0.001, ez - 0.0078),
                   (0.0145, 0.0085, 0.0042), skin, head_j,
                   rot=(math.radians(-18), 0, s * math.radians(5)))
        # corner pieces pinch the aperture ends into points
        _ellipsoid(f"V4_CanthusIn{side}", (ex - s * 0.0135, ey + 0.002, ez - 0.0012),
                   (0.0055, 0.007, 0.0048), skin, head_j)
        _ellipsoid(f"V4_CanthusOut{side}", (ex + s * 0.0138, ey + 0.003, ez + 0.0012),
                   (0.0055, 0.007, 0.0048), skin, head_j)
        # brow: flat tapered arch, peak over outer third, thin tail,
        # inner end lower; y wraps back around the brow ridge
        stations = [
            (s * 0.010, -0.0915, 1.7285, 0.0032, 0.0026),
            (s * 0.022, -0.0945, 1.7325, 0.0042, 0.0034),
            (s * 0.036, -0.0955, 1.7355, 0.0044, 0.0035),
            (s * 0.048, -0.0930, 1.7350, 0.0038, 0.0030),
            (s * 0.058, -0.0875, 1.7320, 0.0030, 0.0023),
            (s * 0.067, -0.0805, 1.7285, 0.0018, 0.0014),
        ]
        brow = _loft(f"V4_Brow{side}", stations, hair_m, head_j)
        parts["eyes"][side], parts["brows"][side] = ball, [brow]


def build_detective_v4(scene, M, part):
    """v3 character with the v4 face overlay. Same return dict as v3."""
    global _part_cb
    _part_cb = part
    parts = build_detective_v3(scene, M, part)

    # harvest the materials v3 actually used, then strip its face parts
    def mat_of(name):
        o = bpy.data.objects[name]
        return o.data.materials[0]
    mats = {"skin": mat_of("V3_Head"), "hair": mat_of("V3_BrowLa"),
            "eyeWhite": mat_of("V3_EyeL"), "iris": mat_of("V3_IrisL"),
            "pupil": mat_of("V3_PupilL")}
    doomed = [o for o in list(parts["all_objects"])
              if o.name.startswith(_REMOVE_PREFIXES)]
    for o in doomed:
        parts["all_objects"].remove(o)
        bpy.data.objects.remove(o, do_unlink=True)

    before = set(bpy.data.objects)
    _build_face_v4(parts, mats)
    parts["all_objects"].extend(o for o in bpy.data.objects if o not in before)
    bpy.context.view_layer.update()
    return parts
