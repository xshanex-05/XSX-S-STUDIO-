"""Mesh authoring: template character, lathe/profile, curve->mesh,
modifier stack operators and OBJ/FBX/glTF import."""
import math
import os

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator
from mathutils import Vector


def lathe_mesh(name, profile, segments=20, scale_xy=(1.0, 1.0)):
    """Revolve a [(radius, z), ...] profile around Z. Returns mesh data.

    End rings with radius>0 get triangle-fan caps, so limbs/torso are
    closed solids suitable for subdivision.
    """
    verts, faces = [], []
    rings = []
    for radius, z in profile:
        ring = []
        for i in range(segments):
            a = 2.0 * math.pi * i / segments
            ring.append(len(verts))
            verts.append((radius * scale_xy[0] * math.cos(a),
                          radius * scale_xy[1] * math.sin(a), z))
        rings.append(ring)
    for r in range(len(rings) - 1):
        for i in range(segments):
            j = (i + 1) % segments
            faces.append((rings[r][i], rings[r][j],
                          rings[r + 1][j], rings[r + 1][i]))
    for ring, (radius, z), flip in ((rings[0], profile[0], True),
                                    (rings[-1], profile[-1], False)):
        if radius > 1e-6:
            centre = len(verts)
            verts.append((0.0, 0.0, z))
            for i in range(segments):
                j = (i + 1) % segments
                faces.append((centre, ring[j], ring[i]) if flip
                             else (centre, ring[i], ring[j]))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    return mesh


def _place(obj, start, end):
    """Orient a +Z lathe object from start to end (world)."""
    start, end = Vector(start), Vector(end)
    direction = end - start
    obj.location = start
    if direction.length > 1e-6:
        obj.rotation_mode = 'QUATERNION'
        obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(
            direction.normalized())


# Humanoid proportions (metres, ~1.72 m tall), shared with rigging.py.
JOINTS = {
    "hips": (0, 0, 0.95), "spine": (0, 0, 1.10), "chest": (0, 0, 1.28),
    "neck": (0, 0, 1.46), "head": (0, 0, 1.56), "head_top": (0, 0, 1.80),
    "shoulder.L": (0.20, 0, 1.42), "elbow.L": (0.48, 0, 1.18),
    "wrist.L": (0.68, 0, 0.96), "hand_end.L": (0.76, 0, 0.84),
    "shoulder.R": (-0.20, 0, 1.42), "elbow.R": (-0.48, 0, 1.18),
    "wrist.R": (-0.68, 0, 0.96), "hand_end.R": (-0.76, 0, 0.84),
    "hip.L": (0.11, 0, 0.95), "knee.L": (0.13, 0.01, 0.52),
    "ankle.L": (0.13, 0, 0.10), "toe.L": (0.13, -0.16, 0.04),
    "hip.R": (-0.11, 0, 0.95), "knee.R": (-0.13, 0.01, 0.52),
    "ankle.R": (-0.13, 0, 0.10), "toe.R": (-0.13, -0.16, 0.04),
}

# (group, start joint, end joint, profile [(radius, t along limb)], ellipse)
_PARTS = [
    ("hips", "hips", "spine", [(0.145, 0.0), (0.155, 0.5), (0.135, 1.0)], (1.0, 0.78)),
    ("spine", "spine", "chest", [(0.135, 0.0), (0.125, 0.5), (0.145, 1.0)], (1.0, 0.76)),
    ("chest", "chest", "neck", [(0.150, 0.0), (0.160, 0.55), (0.085, 1.0)], (1.05, 0.74)),
    ("neck", "neck", "head", [(0.055, 0.0), (0.050, 1.0)], (1.0, 1.0)),
    ("head", "head", "head_top",
     [(0.075, 0.0), (0.115, 0.35), (0.120, 0.62), (0.085, 0.88), (0.012, 1.0)],
     (0.92, 1.0)),
]
for _side in ("L", "R"):
    _PARTS += [
        ("upper_arm." + _side, "shoulder." + _side, "elbow." + _side,
         [(0.062, 0.0), (0.055, 0.5), (0.045, 1.0)], (1.0, 1.0)),
        ("forearm." + _side, "elbow." + _side, "wrist." + _side,
         [(0.046, 0.0), (0.040, 0.5), (0.032, 1.0)], (1.0, 1.0)),
        ("hand." + _side, "wrist." + _side, "hand_end." + _side,
         [(0.036, 0.0), (0.034, 0.6), (0.018, 1.0)], (1.15, 0.55)),
        ("thigh." + _side, "hip." + _side, "knee." + _side,
         [(0.088, 0.0), (0.075, 0.5), (0.058, 1.0)], (1.0, 1.0)),
        ("shin." + _side, "knee." + _side, "ankle." + _side,
         [(0.056, 0.0), (0.048, 0.45), (0.034, 1.0)], (1.0, 1.0)),
        ("foot." + _side, "ankle." + _side, "toe." + _side,
         [(0.042, 0.0), (0.040, 0.6), (0.026, 1.0)], (1.0, 0.8)),
    ]


def build_template_character(context, name="XSX_Character"):
    """Joined lathe-part character with vertex groups + facial shape keys."""
    scene = context.scene
    part_objects = []
    for group, start_key, end_key, profile, ellipse in _PARTS:
        start, end = Vector(JOINTS[start_key]), Vector(JOINTS[end_key])
        length = (end - start).length
        mesh = lathe_mesh(name + "_" + group,
                          [(r, t * length) for r, t in profile],
                          segments=20, scale_xy=ellipse)
        obj = bpy.data.objects.new(name + "_" + group, mesh)
        scene.collection.objects.link(obj)
        _place(obj, start, end)
        vg = obj.vertex_groups.new(name=group)
        vg.add(list(range(len(mesh.vertices))), 1.0, 'REPLACE')
        part_objects.append(obj)
    # Join into one character object (groups survive the join).
    bpy.ops.object.select_all(action='DESELECT')
    for obj in part_objects:
        obj.select_set(True)
    context.view_layer.objects.active = part_objects[0]
    bpy.ops.object.join()
    char = context.view_layer.objects.active
    char.name = name
    char.data.name = name + "Mesh"
    # Bake part transforms so shape keys / skinning use world-aligned data.
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    _add_facial_shape_keys(char)
    # Authoring modifier stack: bevel (kept) + subdivision preview.
    bevel = char.modifiers.new("XSX_Bevel", 'BEVEL')
    bevel.width = 0.004
    bevel.segments = 2
    subdiv = char.modifiers.new("XSX_Subdiv", 'SUBSURF')
    subdiv.levels = 1
    subdiv.render_levels = 2
    char.xsx.role = 'CHARACTER'
    scene.xsx.character_name = char.name
    return char


def _add_facial_shape_keys(char):
    """Blink / Smile / BrowRaise / JawOpen from head-group vertices."""
    head_group = char.vertex_groups.get("head")
    if head_group is None:
        return
    head_idx = head_group.index
    head_verts = [v for v in char.data.vertices
                  if any(g.group == head_idx and g.weight > 0.5
                         for g in v.groups)]
    if not head_verts:
        return
    char.shape_key_add(name="Basis")
    centre = Vector(JOINTS["head"]) + Vector((0, 0, 0.10))
    # Front of the face is -Y in this template.
    def add(name, fn):
        key = char.shape_key_add(name=name)
        for vert in head_verts:
            key.data[vert.index].co = fn(Vector(vert.co))
        return key

    def blink(co):
        if co.y < centre.y - 0.07 and centre.z + 0.02 < co.z < centre.z + 0.09:
            co.z -= 0.018
            co.y += 0.010
        return co

    def smile(co):
        if co.y < centre.y - 0.06 and centre.z - 0.09 < co.z < centre.z - 0.03:
            co.z += 0.016 * min(1.0, abs(co.x) / 0.06)
            co.x *= 1.08
        return co

    def brow(co):
        if co.y < centre.y - 0.06 and co.z > centre.z + 0.08:
            co.z += 0.014
        return co

    def jaw(co):
        if co.z < centre.z - 0.05:
            co.z -= 0.030 * min(1.0, (centre.z - 0.05 - co.z) / 0.08)
        return co

    add("Blink", blink)
    add("Smile", smile)
    add("BrowRaise", brow)
    add("JawOpen", jaw)


class XSX_OT_template_character(Operator):
    bl_idname = "xsx.template_character"
    bl_label = "Template Character Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Name", default="XSX_Character")

    def execute(self, context):
        char = build_template_character(context, self.name)
        self.report({'INFO'}, "Character %s: %d verts, %d groups, shape keys %s"
                    % (char.name, len(char.data.vertices),
                       len(char.vertex_groups),
                       ",".join(k.name for k in char.data.shape_keys.key_blocks)
                       if char.data.shape_keys else "none"))
        return {'FINISHED'}


class XSX_OT_lathe_profile(Operator):
    bl_idname = "xsx.lathe_profile"
    bl_label = "Lathe / Profile Mesh"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Name", default="XSX_Lathe")
    segments: IntProperty(name="Segments", default=32, min=3, max=256)
    # "radius,z;radius,z;..." profile, revolved around Z.
    profile: StringProperty(
        name="Profile r,z;...",
        default="0.02,0;0.22,0.05;0.26,0.35;0.16,0.62;0.05,0.8;0.02,0.85")

    def execute(self, context):
        try:
            points = [(float(p.split(",")[0]), float(p.split(",")[1]))
                      for p in self.profile.split(";") if p.strip()]
        except (ValueError, IndexError):
            self.report({'ERROR'}, "Profile must be r,z;r,z;...")
            return {'CANCELLED'}
        mesh = lathe_mesh(self.name, points, segments=self.segments)
        obj = bpy.data.objects.new(self.name, mesh)
        context.scene.collection.objects.link(obj)
        context.view_layer.objects.active = obj
        return {'FINISHED'}


class XSX_OT_curve_to_mesh(Operator):
    bl_idname = "xsx.curve_to_mesh"
    bl_label = "Curve to Mesh (bevelled)"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Name", default="XSX_CurveTube")
    bevel_depth: FloatProperty(name="Bevel Depth", default=0.03, min=0.0)

    def execute(self, context):
        active = context.view_layer.objects.active
        if active is not None and active.type == 'CURVE':
            curve_obj = active
        else:
            data = bpy.data.curves.new(self.name, 'CURVE')
            data.dimensions = '3D'
            spline = data.splines.new('BEZIER')
            spline.bezier_points.add(3)
            coords = [(-0.6, 0, 0.1), (-0.2, 0.25, 0.7),
                      (0.25, -0.2, 1.1), (0.65, 0, 1.5)]
            for point, co in zip(spline.bezier_points, coords):
                point.co = co
                point.handle_left_type = point.handle_right_type = 'AUTO'
            curve_obj = bpy.data.objects.new(self.name, data)
            context.scene.collection.objects.link(curve_obj)
        curve_obj.data.bevel_depth = self.bevel_depth
        curve_obj.data.bevel_resolution = 4
        curve_obj.data.resolution_u = 24
        # Convert through the evaluated depsgraph (works headless).
        depsgraph = context.evaluated_depsgraph_get()
        evaluated = curve_obj.evaluated_get(depsgraph)
        mesh = bpy.data.meshes.new_from_object(evaluated)
        mesh_obj = bpy.data.objects.new(curve_obj.name + "_Mesh", mesh)
        context.scene.collection.objects.link(mesh_obj)
        mesh_obj.matrix_world = curve_obj.matrix_world
        context.view_layer.objects.active = mesh_obj
        self.report({'INFO'}, "Curve mesh %s: %d verts"
                    % (mesh_obj.name, len(mesh.vertices)))
        return {'FINISHED'}


class XSX_OT_add_modifier(Operator):
    bl_idname = "xsx.add_modifier"
    bl_label = "Add Authoring Modifier"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Kind", items=[
        ('SUBSURF', "Subdivision", ""), ('BEVEL', "Bevel", ""),
        ('SOLIDIFY', "Solidify", ""), ('DISPLACE', "Displace", ""),
        ('MIRROR', "Mirror", ""), ('DECIMATE', "Decimate", "")],
        default='SUBSURF')
    amount: FloatProperty(name="Amount", default=0.02)

    def execute(self, context):
        obj = context.view_layer.objects.active
        if obj is None or obj.type != 'MESH':
            self.report({'ERROR'}, "Select a mesh object first")
            return {'CANCELLED'}
        mod = obj.modifiers.new("XSX_" + self.kind.title(), self.kind)
        if self.kind == 'SUBSURF':
            mod.levels = max(1, int(self.amount)) if self.amount >= 1 else 1
            mod.render_levels = mod.levels + 1
        elif self.kind == 'BEVEL':
            mod.width = abs(self.amount)
            mod.segments = 3
        elif self.kind == 'SOLIDIFY':
            mod.thickness = self.amount
        elif self.kind == 'DISPLACE':
            tex = bpy.data.textures.new("XSX_DisplaceTex", 'CLOUDS')
            tex.noise_scale = 0.35
            mod.texture = tex
            mod.strength = self.amount
            mod.mid_level = 0.5
        elif self.kind == 'DECIMATE':
            mod.ratio = min(1.0, max(0.01, abs(self.amount)))
        return {'FINISHED'}


class XSX_OT_apply_modifier(Operator):
    bl_idname = "xsx.apply_modifier"
    bl_label = "Apply Last Modifier"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.view_layer.objects.active
        if obj is None or not obj.modifiers:
            self.report({'ERROR'}, "Active object has no modifiers")
            return {'CANCELLED'}
        bpy.ops.object.modifier_apply(modifier=obj.modifiers[-1].name)
        return {'FINISHED'}


def import_asset_file(context, filepath):
    """Import OBJ/FBX/glTF (or append objects from a .blend)."""
    ext = os.path.splitext(filepath)[1].lower()
    before = set(bpy.data.objects)
    if ext == '.obj':
        bpy.ops.wm.obj_import(filepath=filepath)
    elif ext == '.fbx':
        bpy.ops.import_scene.fbx(filepath=filepath)
    elif ext in ('.gltf', '.glb'):
        bpy.ops.import_scene.gltf(filepath=filepath)
    elif ext == '.blend':
        with bpy.data.libraries.load(filepath) as (data_from, data_to):
            data_to.objects = list(data_from.objects)
        for obj in data_to.objects:
            if obj is not None and obj.name not in context.scene.collection.objects:
                context.scene.collection.objects.link(obj)
    else:
        raise ValueError("Unsupported asset type: %s" % ext)
    return [o for o in bpy.data.objects if o not in before]


class XSX_OT_import_asset(Operator):
    bl_idname = "xsx.import_asset"
    bl_label = "Import Asset (OBJ/FBX/glTF/.blend)"
    bl_options = {'REGISTER', 'UNDO'}
    filepath: StringProperty(name="File", subtype='FILE_PATH')
    filter_glob: StringProperty(
        default="*.obj;*.fbx;*.gltf;*.glb;*.blend", options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.filepath or not os.path.exists(self.filepath):
            self.report({'ERROR'}, "File not found: %s" % self.filepath)
            return {'CANCELLED'}
        try:
            imported = import_asset_file(context, self.filepath)
        except Exception as exc:
            self.report({'ERROR'}, "Import failed: %s" % exc)
            return {'CANCELLED'}
        item = context.scene.xsx.assets.add()
        item.name = os.path.basename(self.filepath)
        item.kind = 'FILE'
        item.path = self.filepath
        item.object_name = imported[0].name if imported else ""
        self.report({'INFO'}, "Imported %d object(s)" % len(imported))
        return {'FINISHED'}


CLASSES = (XSX_OT_template_character, XSX_OT_lathe_profile,
           XSX_OT_curve_to_mesh, XSX_OT_add_modifier,
           XSX_OT_apply_modifier, XSX_OT_import_asset)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


# ----------------------------------------------------------------------
# Style-independent templates: vehicle / product / mechanical /
# creature / scene props / 2D grease-pencil. Plain geometry with named
# parts and vertex groups; materials and art direction are the
# project's choice (see materials_lighting presets).
# ----------------------------------------------------------------------

def _box(context, name, location, dimensions, bevel=0.02):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = context.view_layer.objects.active
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        mod = obj.modifiers.new("XSX_Bevel", 'BEVEL')
        mod.width = bevel
        mod.segments = 3
    return obj


def _cylinder(context, name, location, radius, depth, rotation=(0, 0, 0),
              vertices=32):
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth,
                                        location=location, rotation=rotation,
                                        vertices=vertices)
    obj = context.view_layer.objects.active
    obj.name = name
    return obj


def _group_all(obj, group_name):
    vg = obj.vertex_groups.new(name=group_name)
    vg.add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
    return obj


def build_vehicle(context, name="XSX_Vehicle"):
    """Low-poly-neutral vehicle: body, cabin, 4 named wheels (spin-ready)."""
    parts = []
    body = _box(context, name + "_Body", (0, 0, 0.55), (1.8, 4.2, 0.62), 0.10)
    cabin = _box(context, name + "_Cabin", (0, 0.15, 1.05), (1.6, 2.0, 0.55), 0.12)
    parts += [_group_all(body, "body"), _group_all(cabin, "cabin")]
    for label, x, y in (("FL", 0.85, -1.45), ("FR", -0.85, -1.45),
                        ("RL", 0.85, 1.45), ("RR", -0.85, 1.45)):
        wheel = _cylinder(context, name + "_Wheel_" + label,
                          (x, y, 0.36), 0.36, 0.28,
                          rotation=(0, math.radians(90), 0))
        hub = _cylinder(context, name + "_Hub_" + label,
                        (x * 1.02, y, 0.36), 0.16, 0.30,
                        rotation=(0, math.radians(90), 0), vertices=16)
        parts += [_group_all(wheel, "wheel_" + label.lower()),
                  _group_all(hub, "wheel_" + label.lower())]
    root = bpy.data.objects.new(name, None)
    context.scene.collection.objects.link(root)
    root.empty_display_type = 'ARROWS'
    for part in parts:
        part.parent = root
        part.matrix_parent_inverse = root.matrix_world.inverted()
        part.xsx.role = 'PROP'
    return root, parts


def build_product(context, name="XSX_Product"):
    """Product hero template: lathe bottle/canister on a display plinth."""
    profile = [(0.02, 0.0), (0.34, 0.0), (0.38, 0.08), (0.38, 0.85),
               (0.30, 1.05), (0.16, 1.18), (0.16, 1.34), (0.20, 1.38),
               (0.20, 1.52), (0.02, 1.52)]
    mesh = lathe_mesh(name + "Mesh", profile, segments=48)
    product = bpy.data.objects.new(name, mesh)
    context.scene.collection.objects.link(product)
    product.location = (0, 0, 0.12)
    _group_all(product, "product")
    subdiv = product.modifiers.new("XSX_Subdiv", 'SUBSURF')
    subdiv.levels = 1
    subdiv.render_levels = 2
    plinth = _cylinder(context, name + "_Plinth", (0, 0, 0.06), 0.75, 0.12,
                       vertices=48)
    return product, [product, plinth]


def build_mechanical(context, name="XSX_Mechanical"):
    """Mechanical arm parts matching the MECHANICAL skeleton bone names."""
    specs = [
        ("base", (0, 0, 0.20), (0.55, 0.55, 0.30)),
        ("lift", (0, 0, 0.60), (0.30, 0.30, 0.55)),
        ("boom", (0.28, 0, 1.00), (0.72, 0.20, 0.20)),
        ("forearm", (0.78, 0, 1.05), (0.58, 0.16, 0.16)),
        ("wrist", (1.09, 0, 0.88), (0.24, 0.20, 0.20)),
        ("gripper.L", (1.26, 0.08, 0.74), (0.20, 0.05, 0.16)),
        ("gripper.R", (1.26, -0.08, 0.74), (0.20, 0.05, 0.16)),
        ("piston", (0.25, 0, 0.74), (0.10, 0.10, 0.62)),
    ]
    parts = []
    for group, location, dimensions in specs:
        part = _box(context, name + "_" + group.replace(".", "_"),
                    location, dimensions, bevel=0.015)
        parts.append(_group_all(part, group))
    # Join so one mesh skins to the mechanical rig by group name.
    bpy.ops.object.select_all(action='DESELECT')
    for part in parts:
        part.select_set(True)
    context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    joined = context.view_layer.objects.active
    joined.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    joined.xsx.role = 'PROP'
    context.scene.xsx.character_name = joined.name
    return joined


def build_creature(context, name="XSX_Creature", kind='QUADRUPED'):
    """Quadruped or bird body from lathe parts, grouped to rig bones."""
    if kind == 'BIRD':
        parts_spec = [
            ("hips", (0, 0.16, 0.58), (0, -0.10, 0.66), 0.17),
            ("chest", (0, -0.08, 0.64), (0, -0.26, 0.74), 0.15),
            ("neck", (0, -0.24, 0.72), (0, -0.38, 0.88), 0.08),
            ("head", (0, -0.36, 0.88), (0, -0.54, 0.92), 0.10),
            ("beak", (0, -0.52, 0.90), (0, -0.74, 0.86), 0.035),
            ("tail.1", (0, 0.12, 0.58), (0, 0.40, 0.66), 0.09),
            ("tail.2", (0, 0.38, 0.66), (0, 0.64, 0.72), 0.05),
        ]
        for side, sx in (("L", 1.0), ("R", -1.0)):
            parts_spec += [
                ("wing_upper." + side, (0.10 * sx, -0.10, 0.70),
                 (0.46 * sx, 0.02, 0.72), 0.055),
                ("wing_forearm." + side, (0.45 * sx, 0.02, 0.72),
                 (0.79 * sx, 0.14, 0.70), 0.040),
                ("wing_hand." + side, (0.78 * sx, 0.14, 0.70),
                 (1.09 * sx, 0.30, 0.66), 0.026),
                ("thigh." + side, (0.09 * sx, 0.02, 0.55),
                 (0.10 * sx, 0.0, 0.32), 0.05),
                ("shin." + side, (0.10 * sx, 0.0, 0.32),
                 (0.10 * sx, -0.02, 0.08), 0.03),
                ("foot." + side, (0.10 * sx, -0.02, 0.08),
                 (0.10 * sx, -0.18, 0.03), 0.028),
            ]
    else:  # QUADRUPED
        parts_spec = [
            ("hips", (0, 0.48, 0.80), (0, 0.12, 0.84), 0.21),
            ("spine", (0, 0.16, 0.83), (0, -0.20, 0.87), 0.20),
            ("chest", (0, -0.18, 0.87), (0, -0.48, 0.94), 0.21),
            ("neck", (0, -0.44, 0.92), (0, -0.68, 1.08), 0.13),
            ("head", (0, -0.66, 1.08), (0, -0.97, 1.10), 0.13),
            ("tail.1", (0, 0.44, 0.84), (0, 0.68, 0.97), 0.05),
            ("tail.2", (0, 0.67, 0.96), (0, 0.89, 1.13), 0.035),
        ]
        for side, sx in (("L", 1.0), ("R", -1.0)):
            for label, y in (("front", -0.38), ("back", 0.38)):
                parts_spec += [
                    ("%s_upper.%s" % (label, side), (0.16 * sx, y, 0.82),
                     (0.17 * sx, y, 0.45), 0.075),
                    ("%s_lower.%s" % (label, side), (0.17 * sx, y, 0.47),
                     (0.17 * sx, y, 0.10), 0.05),
                    ("%s_foot.%s" % (label, side), (0.17 * sx, y, 0.10),
                     (0.17 * sx, y - 0.15, 0.04), 0.045),
                ]
    part_objects = []
    for group, start, end, radius in parts_spec:
        start_v, end_v = Vector(start), Vector(end)
        length = (end_v - start_v).length
        profile = [(radius * 0.82, 0.0), (radius, length * 0.5),
                   (radius * 0.82, length)]
        mesh = lathe_mesh(name + "_" + group, profile, segments=16,
                          scale_xy=(1.0, 0.9))
        obj = bpy.data.objects.new(name + "_" + group.replace(".", "_"), mesh)
        context.scene.collection.objects.link(obj)
        _place(obj, start_v, end_v)
        part_objects.append(_group_all(obj, group))
    bpy.ops.object.select_all(action='DESELECT')
    for obj in part_objects:
        obj.select_set(True)
    context.view_layer.objects.active = part_objects[0]
    bpy.ops.object.join()
    creature = context.view_layer.objects.active
    creature.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    subdiv = creature.modifiers.new("XSX_Subdiv", 'SUBSURF')
    subdiv.levels = 1
    subdiv.render_levels = 2
    creature.xsx.role = 'CHARACTER'
    context.scene.xsx.character_name = creature.name
    return creature


def build_scene_props(context, name="XSX_Set"):
    """Neutral studio set: floor, backdrop wall, pedestal, blocks."""
    floor = _box(context, name + "_Floor", (0, 0, -0.05), (14, 14, 0.1), 0.0)
    wall = _box(context, name + "_Backdrop", (0, 3.2, 2.0), (14, 0.2, 4.2), 0.0)
    pedestal = _cylinder(context, name + "_Pedestal", (1.6, 0.8, 0.35),
                         0.45, 0.7, vertices=32)
    block = _box(context, name + "_Block", (-1.7, 0.6, 0.4), (0.8, 0.8, 0.8), 0.03)
    for obj in (floor, wall, pedestal, block):
        obj.xsx.role = 'SET'
    return [floor, wall, pedestal, block]


def build_grease_pencil_scene(context, name="XSX_2D_Scene"):
    """2D vector scene: grease-pencil strokes on an XY plane (facing -Y).

    Uses the Grease Pencil v3 data API when available and falls back to
    reporting honestly if the running Blender exposes neither API.
    """
    try:
        data = bpy.data.grease_pencils.new(name + "Data")
    except Exception:
        data = None
    if data is None:
        raise RuntimeError("Grease Pencil data API unavailable in this Blender")
    obj = bpy.data.objects.new(name, data)
    context.scene.collection.objects.link(obj)
    layer = data.layers.new(name="Art", set_active=True) \
        if hasattr(data.layers, "new") else None
    if layer is None:
        raise RuntimeError("Grease Pencil layer API unavailable")
    frame = layer.frames.new(1) if hasattr(layer.frames, "new") else None
    drawing = getattr(frame, "drawing", None)
    if drawing is None or not hasattr(drawing, "add_strokes"):
        raise RuntimeError("Grease Pencil drawing API unavailable")
    # Sun disc + hill line + character blob, as closed/open strokes.
    strokes = []
    sun = [(0.9 + 0.28 * math.cos(a), 0, 1.75 + 0.28 * math.sin(a))
           for a in [i * math.pi / 10 for i in range(21)]]
    hill = [(-1.6 + 0.2 * i, 0, 0.45 + 0.18 * math.sin(i * 0.9))
            for i in range(17)]
    blob = [(0.32 * math.cos(a), 0, 0.95 + 0.42 * math.sin(a))
            for a in [i * math.pi / 12 for i in range(25)]]
    for points in (sun, hill, blob):
        strokes.append(points)
    drawing.add_strokes([len(p) for p in strokes])
    # Fill positions through the attribute API (GP v3).
    positions = [p for points in strokes for p in points]
    try:
        attr = drawing.attributes["position"]
        for i, co in enumerate(positions):
            attr.data[i].vector = co
    except Exception:
        # Older API: stroke points.
        for stroke, points in zip(drawing.strokes, strokes):
            for point, co in zip(stroke.points, points):
                point.co = co
    material = bpy.data.materials.new(name + "_Ink")
    try:
        bpy.data.materials.create_gpencil_data(material)
        material.grease_pencil.color = (0.05, 0.05, 0.08, 1.0)
        material.grease_pencil.show_stroke = True
        material.grease_pencil.show_fill = False
    except Exception:
        pass
    if material.name not in [m.name for m in data.materials if m]:
        data.materials.append(material)
    obj.xsx.role = 'SET'
    return obj


class XSX_OT_template(Operator):
    bl_idname = "xsx.template"
    bl_label = "Add Template"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Template", items=[
        ('HUMANOID', "Humanoid Character", ""),
        ('QUADRUPED', "Quadruped Creature", ""),
        ('BIRD', "Bird Creature", ""),
        ('VEHICLE', "Vehicle", ""),
        ('PRODUCT', "Product", ""),
        ('MECHANICAL', "Mechanical Arm", ""),
        ('SCENE_PROPS', "Scene Props / Set", ""),
        ('GREASE_PENCIL', "2D Grease Pencil Scene", "")],
        default='HUMANOID')
    name: StringProperty(name="Name", default="")

    def execute(self, context):
        names = {'HUMANOID': "XSX_Character", 'QUADRUPED': "XSX_Quadruped",
                 'BIRD': "XSX_Bird", 'VEHICLE': "XSX_Vehicle",
                 'PRODUCT': "XSX_Product", 'MECHANICAL': "XSX_Mechanical",
                 'SCENE_PROPS': "XSX_Set", 'GREASE_PENCIL': "XSX_2D_Scene"}
        name = self.name or names[self.kind]
        try:
            if self.kind == 'HUMANOID':
                build_template_character(context, name)
            elif self.kind in ('QUADRUPED', 'BIRD'):
                build_creature(context, name, self.kind)
            elif self.kind == 'VEHICLE':
                build_vehicle(context, name)
            elif self.kind == 'PRODUCT':
                build_product(context, name)
            elif self.kind == 'MECHANICAL':
                build_mechanical(context, name)
            elif self.kind == 'SCENE_PROPS':
                build_scene_props(context, name)
            elif self.kind == 'GREASE_PENCIL':
                build_grease_pencil_scene(context, name)
        except Exception as exc:
            self.report({'ERROR'}, "Template %s failed: %s" % (self.kind, exc))
            return {'CANCELLED'}
        self.report({'INFO'}, "Template %s (%s) created" % (name, self.kind))
        return {'FINISHED'}


CLASSES = CLASSES + (XSX_OT_template,)
