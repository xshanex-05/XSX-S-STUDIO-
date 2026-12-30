"""XSX Studio detective character v5 -- batch6 face pass overlay.

Copy of the v4 wrapper approach (v4 file untouched): build_detective_v5()
calls build_detective_v3() (checkpoint untouched), removes only the v3
eye / brow / nose objects and rebuilds them, parented to the same head
joint. Brows are the v4 loft unchanged. Everything else is exactly v3.

Face changes vs v4 (batch6):
  * Nose MERGED INTO THE HEAD MESH: no bridge/tip/wing/nostril objects
    at all. The head mesh is simple-subdivided x2 (surface unchanged),
    then front vertices are displaced by a smooth analytic field --
    centreline dorsum profile (recessed root -> tip -> columella ->
    base), super-gaussian sidewall falloff (flat dorsum, steep sides
    at the bridge; rounder at the tip), small alar wing bumps, and
    nostril pits pushed INTO the mesh under the tip. One continuous
    skin surface, so no clustered balls and no intersection seams.
    v4's bridge sat flush with the face plane (front y ~ -0.099 vs
    plane -0.101) so only the tip blob read; the v5 dorsum line runs
    from the brow ridge (y -0.105 at z 1.72) out to the tip
    (y ~ -0.117 at z 1.664), ~16 mm of relief over the cheek plane.
  * Eyes: v4's iris front (y -0.0944) sat IN FRONT of both lids, so
    the full iris circle + white ring showed = beady/staring. v5 lids
    are moved forward of the iris plane so they actually clip it:
    upper lid covers the top ~30% of the iris, lower lid touches the
    bottom, white shows at the sides only. Iris is larger (16.4 mm
    vs ~27 mm visible aperture width), aperture is a wide almond
    (~9.5 mm tall), gaze shifted 1.5 mm off-camera and 1.2 mm down
    so he looks past the viewer instead of staring into the lens.
    A thin dark lash loft follows the upper aperture edge and a
    shadow loft marks the lid crease, so the aperture edge reads.
"""
import bpy
import math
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
    cross-sections in the YZ plane -- brow / lash / crease lines."""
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
    m = material.copy()
    m.name = name
    bsdf = m.node_tree.nodes["Principled BSDF"]
    c = bsdf.inputs["Base Color"].default_value
    bsdf.inputs["Base Color"].default_value = (
        c[0] * factor, c[1] * factor, c[2] * factor, 1)
    return m


# ---------------------------------------------------------------- nose
# Centreline stations: (z, protrusion beyond head surface, half-width
# of the sidewall falloff, falloff exponent). Protrusion is calibrated
# against the probed v3 head surface (centre plane y ~ -0.101, brow
# ridge -0.105 at z 1.72): root stays recessed, tip reaches ~-0.117.
_NOSE_STATIONS = [
    (1.748, 0.0000, 0.011, 4.0),
    (1.734, 0.0012, 0.010, 4.0),   # glabella, just proud of brow ridge
    (1.720, 0.0022, 0.0095, 4.0),  # bridge root (recessed)
    (1.708, 0.0056, 0.010, 4.0),
    (1.696, 0.0086, 0.011, 3.6),
    (1.684, 0.0116, 0.0125, 3.2),
    (1.674, 0.0144, 0.0145, 2.8),
    (1.664, 0.0178, 0.0175, 2.4),  # tip (pass1 faint; pass2 +1 mm more)
    (1.656, 0.0138, 0.0185, 2.4),  # under-tip / alar level
    (1.648, 0.0068, 0.0165, 2.6),  # columella + base
    (1.640, 0.0022, 0.014, 3.0),
    (1.632, 0.0000, 0.012, 3.0),
]


def _nose_profile(z):
    """Smooth (cosine) interpolation of the centreline stations."""
    st = _NOSE_STATIONS
    if z >= st[0][0] or z <= st[-1][0]:
        return 0.0, 0.012, 3.0
    for (z0, p0, w0, e0), (z1, p1, w1, e1) in zip(st, st[1:]):
        if z1 <= z <= z0:
            t = (z - z1) / (z0 - z1)
            t = 0.5 - 0.5 * math.cos(math.pi * t)
            return (p1 + (p0 - p1) * t, w1 + (w0 - w1) * t,
                    e1 + (e0 - e1) * t)
    return 0.0, 0.012, 3.0


def _nose_displacement(x, z):
    """Forward (-y) displacement of the head surface at (x, z)."""
    p, w, e = _nose_profile(z)
    d = p * math.exp(-(abs(x) / w) ** e) if p > 0 else 0.0
    # alar wings: small bumps low and wide of the tip; the falloff
    # above/below them leaves the alar groove without a separate mass
    for s in (-1, 1):
        d += 0.0048 * math.exp(-((x - s * 0.0148) / 0.0062) ** 2
                               - ((z - 1.6545) / 0.0075) ** 2)
        # nostril pit: pushed INTO the mesh under the tip, subtle
        d -= 0.0032 * math.exp(-((x - s * 0.0076) / 0.0036) ** 2
                               - ((z - 1.6495) / 0.0032) ** 2)
    return d


def _merge_nose_into_head():
    head = bpy.data.objects["V3_Head"]
    # simple subdivision keeps the v3 surface exact, just denser
    # (64x48 -> ~4x verts each way) so the displacement is smooth
    bpy.ops.object.select_all(action='DESELECT')
    head.select_set(True)
    bpy.context.view_layer.objects.active = head
    mod = head.modifiers.new("V5_NoseDensity", 'SUBSURF')
    mod.subdivision_type = 'SIMPLE'
    mod.levels = 2
    bpy.ops.object.modifier_apply(modifier=mod.name)

    mw = head.matrix_world.copy()
    inv = mw.inverted()
    for v in head.data.vertices:
        w = mw @ v.co
        if w.y < -0.045 and 1.625 < w.z < 1.755 and abs(w.x) < 0.045:
            d = _nose_displacement(w.x, w.z)
            if d:
                w.y -= d
                v.co = inv @ w
    head.data.update()
    _smooth(head)
    return head


# ---------------------------------------------------------------- face
def _build_face_v5(parts, mats):
    head_j = parts["head"]
    skin, hair_m = mats["skin"], mats["hair"]
    socket_m = _darken(skin, "V5_SocketShadow", 0.68)
    crease_m = _darken(skin, "V5_LidCrease", 0.55)

    _merge_nose_into_head()

    parts["eyes"], parts["brows"] = {}, {}
    for s, side in ((-1, "L"), (1, "R")):
        ex, ez = s * 0.037, 1.703
        gx, gz = -0.0015, -0.0012        # gaze: off-camera, slightly down
        _ellipsoid(f"V5_Socket{side}", (ex, -0.074, ez + 0.001),
                   (0.0175, 0.005, 0.010), socket_m, head_j)
        ball = _ellipsoid(f"V5_Eye{side}", (ex, -0.080, ez),
                          (0.0155, 0.011, 0.0105), mats["eyeWhite"], head_j)
        _ellipsoid(f"V5_Iris{side}", (ex + gx, -0.0885, ez + gz),
                   (0.0082, 0.0038, 0.0082), mats["iris"], head_j)
        _ellipsoid(f"V5_Pupil{side}", (ex + gx, -0.0915, ez + gz),
                   (0.0036, 0.0018, 0.0036), mats["pupil"], head_j)
        # Lids are THIN SHELLS flush with the face, tilted so only the
        # aperture edge crosses in front of the iris (pass1 thick
        # ellipsoids read as flesh blobs + sleepy slit). Upper shell
        # top recedes (rot x negative), lower shell bottom recedes.
        _ellipsoid(f"V5_UpperLid{side}", (ex, -0.0865, ez + 0.0095),
                   (0.017, 0.004, 0.0065), skin, head_j,
                   rot=(math.radians(-18), 0, s * math.radians(6)))
        _ellipsoid(f"V5_LowerLid{side}", (ex, -0.086, ez - 0.0115),
                   (0.015, 0.004, 0.0035), skin, head_j,
                   rot=(math.radians(16), 0, s * math.radians(5)))
        # corner pieces pinch the aperture ends into almond points,
        # flattened and tucked flush (pass1 read as side balls)
        _ellipsoid(f"V5_CanthusIn{side}", (ex - s * 0.0145, -0.0825, ez - 0.0012),
                   (0.005, 0.005, 0.004), skin, head_j)
        _ellipsoid(f"V5_CanthusOut{side}", (ex + s * 0.015, -0.0815, ez + 0.0012),
                   (0.005, 0.005, 0.004), skin, head_j)
        # lash line along the upper aperture edge (stations in
        # increasing x for both eyes so loft normals stay outward)
        lash, crease = [], []
        for i in range(9):
            t = -1.0 + i * 0.25
            arch = 1.0 - t * t
            lash.append((ex + t * 0.0138, -0.0918 + 0.0042 * t * t,
                         ez + 0.0028 + 0.0020 * arch + s * t * 0.0012,
                         0.0013, 0.0010))
            crease.append((ex + t * 0.0135, -0.0890 + 0.0045 * t * t,
                           ez + 0.0118 + 0.0020 * arch + s * t * 0.0012,
                           0.0009, 0.0007))
        _loft(f"V5_Lash{side}", lash, hair_m, head_j, sides=8)
        _loft(f"V5_Crease{side}", crease, crease_m, head_j, sides=8)
        # brow: v4 loft unchanged
        stations = [
            (s * 0.010, -0.0915, 1.7285, 0.0032, 0.0026),
            (s * 0.022, -0.0945, 1.7325, 0.0042, 0.0034),
            (s * 0.036, -0.0955, 1.7355, 0.0044, 0.0035),
            (s * 0.048, -0.0930, 1.7350, 0.0038, 0.0030),
            (s * 0.058, -0.0875, 1.7320, 0.0030, 0.0023),
            (s * 0.067, -0.0805, 1.7285, 0.0018, 0.0014),
        ]
        if s < 0:
            stations = stations[::-1]
        brow = _loft(f"V5_Brow{side}", stations, hair_m, head_j)
        parts["eyes"][side], parts["brows"][side] = ball, [brow]


def build_detective_v5(scene, M, part):
    """v3 character with the v5 face overlay. Same return dict as v3."""
    global _part_cb
    _part_cb = part
    parts = build_detective_v3(scene, M, part)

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
    _build_face_v5(parts, mats)
    parts["all_objects"].extend(o for o in bpy.data.objects if o not in before)
    bpy.context.view_layer.update()
    return parts
