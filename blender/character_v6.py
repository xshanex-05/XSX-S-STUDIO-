"""XSX Studio detective character v6 -- batch7 alar + ear pass overlay.

Wrapper on v5 (v5/v4/v3 files untouched): build_detective_v6() calls
build_detective_v5(), then
  * ALAR GROOVE / SIDEWALL: a second smooth displacement field on the
    already nose-merged head mesh. v5's alar wing bump faded into the
    cheek with no groove, so the wing read soft/under-modeled in 3/4.
    v6 cuts a curved groove arc lateral+above each wing (pushed INTO
    the mesh), lifts the wing slightly more, and adds a faint
    nasolabial shadow channel running down-out from the groove, so
    sidewall shading separates nose from cheek. Still one continuous
    skin surface, no new nose objects.
  * EAR PASS: removes the v3 ear ellipsoid + torus rim (pale disc /
    ring read). Rebuilds each ear as: a flattened shell tucked closer
    to the head, a helix tube following the outer ear outline (not a
    closed torus ring -- it tapers into the lobe), a recessed darker
    concha bowl, an antihelix ridge arc, a tragus bump at the front,
    and a soft lobe. Ear skin is slightly darker/warmer than face
    skin so it stops reading as a pale disc under rim light.
Continuing work, not finished.
"""
import bpy
import math
from mathutils import Vector

from character_v5 import build_detective_v5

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


def _tube(name, points, radii, material, parent, sides=10):
    """Tube along arbitrary 3D points with per-station radius.
    Frames from path tangent + world Z reference (paths here are
    near-vertical arcs in the YZ plane, so this stays stable)."""
    pts = [Vector(p) for p in points]
    verts, faces = [], []
    for j, p in enumerate(pts):
        if j == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif j == len(pts) - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[j + 1] - pts[j - 1]).normalized()
        ref = Vector((1, 0, 0)) if abs(tang.x) < 0.9 else Vector((0, 0, 1))
        n1 = tang.cross(ref).normalized()
        n2 = tang.cross(n1).normalized()
        for i in range(sides):
            a = 2 * math.pi * i / sides
            v = p + radii[j] * (math.cos(a) * n1 + math.sin(a) * n2)
            verts.append(tuple(v))
    for j in range(len(pts) - 1):
        for i in range(sides):
            a = j * sides + i
            b = j * sides + (i + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    c0 = len(verts); verts.append(tuple(pts[0]))
    c1 = len(verts); verts.append(tuple(pts[-1]))
    last = (len(pts) - 1) * sides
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


def _tint(material, name, rgb_scale):
    m = material.copy()
    m.name = name
    bsdf = m.node_tree.nodes["Principled BSDF"]
    c = bsdf.inputs["Base Color"].default_value
    bsdf.inputs["Base Color"].default_value = (
        c[0] * rgb_scale[0], c[1] * rgb_scale[1], c[2] * rgb_scale[2], 1)
    return m


# ---------------------------------------------------------------- alar
def _alar_displacement(x, z):
    """Forward (-y) displacement added on top of the v5 nose field.
    Negative = pushed into the mesh (groove)."""
    d = 0.0
    for s in (-1, 1):
        # wing lift: a touch more than v5 so the groove has a lip
        d += 0.0016 * math.exp(-((x - s * 0.0155) / 0.0058) ** 2
                               - ((z - 1.6535) / 0.0070) ** 2)
        # alar groove: curved arc lateral + above the wing. Sampled as
        # a chain of small pits along the arc so it reads as a channel,
        # not a round dent.
        for t in range(9):
            f = t / 8.0                      # 0 bottom -> 1 top
            gx = s * (0.0215 + 0.0035 * math.sin(f * math.pi * 0.85))
            gz = 1.6465 + 0.0210 * f
            depth = 0.0032 * math.sin(math.pi * (0.15 + 0.7 * f))
            d -= depth * math.exp(-((x - gx) / 0.0034) ** 2
                                  - ((z - gz) / 0.0042) ** 2)
        # sidewall channel: faint shadow line where nose sidewall
        # meets cheek, running up from the groove toward the eye
        for t in range(7):
            f = t / 6.0
            gx = s * (0.0245 - 0.0040 * f)
            gz = 1.6660 + 0.0240 * f
            d -= 0.0011 * (1 - f * 0.6) * math.exp(
                -((x - gx) / 0.0042) ** 2 - ((z - gz) / 0.0050) ** 2)
        # nasolabial channel: from groove bottom down-out toward mouth
        for t in range(7):
            f = t / 6.0
            gx = s * (0.0215 + 0.0090 * f)
            gz = 1.6465 - 0.0200 * f
            d -= 0.0013 * math.sin(math.pi * (0.1 + 0.8 * f)) * math.exp(
                -((x - gx) / 0.0040) ** 2 - ((z - gz) / 0.0046) ** 2)
    return d


def _apply_alar():
    head = bpy.data.objects["V3_Head"]
    mw = head.matrix_world.copy()
    inv = mw.inverted()
    for v in head.data.vertices:
        w = mw @ v.co
        if w.y < -0.045 and 1.615 < w.z < 1.705 and abs(w.x) < 0.045:
            d = _alar_displacement(w.x, w.z)
            if d:
                w.y -= d
                v.co = inv @ w
    head.data.update()
    _smooth(head)


# ---------------------------------------------------------------- ears
def _build_ear(s, side, skin, head_j):
    # darker/warmer than face: kills the pale-disc read under rim light
    ear_m = _tint(skin, f"V6_EarSkin{side}", (0.86, 0.74, 0.70))
    concha_m = _tint(skin, f"V6_Concha{side}", (0.52, 0.40, 0.38))
    cx, cy, cz = s * 0.0885, 0.000, 1.694   # proud of hair side mass (pass1 buried)
    tilt = s * math.radians(-7)
    # shell: flattened, top leaning slightly out, front edge forward
    _ellipsoid(f"V6_Ear{side}", (cx, cy, cz), (0.0090, 0.021, 0.030),
               ear_m, head_j, rot=(math.radians(-4), s * math.radians(10), tilt))
    # concha bowl: recessed darker hollow on the outer face
    _ellipsoid(f"V6_Concha{side}", (cx + s * 0.0055, cy - 0.002, cz + 0.001),
               (0.0045, 0.0115, 0.0165), concha_m, head_j,
               rot=(math.radians(-4), s * math.radians(10), tilt))
    # helix: tube following the outer outline, open at the front-top
    # where it dives toward the head, tapering into the lobe at bottom
    helix_pts, helix_r = [], []
    for i in range(15):
        f = i / 14.0
        a = math.radians(38) + f * math.radians(258)   # front-top -> back -> lobe
        y = cy - 0.0195 * math.cos(a) * 0.92
        z = cz + 0.0285 * math.sin(a)
        # outer face x bulges most at mid-height, tucks at both ends
        x = cx + s * (0.0060 + 0.0042 * math.sin(math.pi * min(1.0, f * 1.15)))
        helix_pts.append((x, y, z))
        helix_r.append(0.0026 + 0.0016 * math.sin(math.pi * f))
    _tube(f"V6_Helix{side}", helix_pts, helix_r, ear_m, head_j, sides=10)
    # antihelix ridge: shorter inner arc echoing the helix
    anti_pts, anti_r = [], []
    for i in range(11):
        f = i / 10.0
        a = math.radians(55) + f * math.radians(190)
        anti_pts.append((cx + s * 0.0062,
                         cy - 0.0115 * math.cos(a),
                         cz + 0.001 + 0.0185 * math.sin(a)))
        anti_r.append(0.0016 + 0.0011 * math.sin(math.pi * f))
    _tube(f"V6_Antihelix{side}", anti_pts, anti_r, ear_m, head_j, sides=8)
    # tragus: small bump guarding the front of the concha
    _ellipsoid(f"V6_Tragus{side}", (cx + s * 0.0035, cy - 0.0135, cz - 0.002),
               (0.0035, 0.005, 0.0075), ear_m, head_j,
               rot=(0, s * math.radians(14), 0))
    # lobe: soft teardrop below the shell, no helix ring through it
    _ellipsoid(f"V6_Lobe{side}", (cx + s * 0.0015, cy - 0.001, cz - 0.031),
               (0.0068, 0.0105, 0.0115), ear_m, head_j,
               rot=(math.radians(6), 0, tilt))


def build_detective_v6(scene, M, part):
    """v5 character + alar groove/sidewall + rebuilt ears."""
    global _part_cb
    _part_cb = part
    parts = build_detective_v5(scene, M, part)
    skin = bpy.data.objects["V3_Head"].data.materials[0]

    doomed = [o for o in list(parts["all_objects"])
              if o.name.startswith(("V3_Ear", "V3_EarRim"))]
    for o in doomed:
        parts["all_objects"].remove(o)
        bpy.data.objects.remove(o, do_unlink=True)

    before = set(bpy.data.objects)
    _apply_alar()
    for s, side in ((-1, "L"), (1, "R")):
        _build_ear(s, side, skin, parts["head"])
    parts["all_objects"].extend(o for o in bpy.data.objects if o not in before)
    bpy.context.view_layer.update()
    return parts
