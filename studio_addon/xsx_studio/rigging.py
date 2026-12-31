"""Rigging: style-independent skeletons.

Humanoid (IK/FK, pole targets, foot lock, fingers, facial shape keys),
quadruped, bird, mechanical (hinge/piston style bone chains) and a
custom skeleton builder from a text bone spec. No art-direction lock:
the same operators rig a realistic, cartoon, anime or product subject;
only the mesh/materials a project chooses differ.
"""
import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator
from mathutils import Vector

from .mesh_authoring import JOINTS

# Bone spec: (name, head, tail, parent, deform, connect)
def _humanoid_bones():
    j = JOINTS
    bones = [
        ("root", (0, 0, 0), (0, 0, 0.25), None, False, False),
        ("hips", j["hips"], j["spine"], "root", True, False),
        ("spine", j["spine"], j["chest"], "hips", True, True),
        ("chest", j["chest"], j["neck"], "spine", True, True),
        ("neck", j["neck"], j["head"], "chest", True, True),
        ("head", j["head"], j["head_top"], "neck", True, True),
    ]
    for side, sx in (("L", 1.0), ("R", -1.0)):
        bones += [
            ("clavicle." + side, (0.05 * sx, 0, 1.44), j["shoulder." + side],
             "chest", True, False),
            ("upper_arm." + side, j["shoulder." + side], j["elbow." + side],
             "clavicle." + side, True, True),
            ("forearm." + side, j["elbow." + side], j["wrist." + side],
             "upper_arm." + side, True, True),
            ("hand." + side, j["wrist." + side], j["hand_end." + side],
             "forearm." + side, True, True),
            ("thigh." + side, j["hip." + side], j["knee." + side],
             "hips", True, False),
            ("shin." + side, j["knee." + side], j["ankle." + side],
             "thigh." + side, True, True),
            ("foot." + side, j["ankle." + side], j["toe." + side],
             "shin." + side, True, True),
            # IK controls (non-deform)
            ("IK_hand." + side, j["wrist." + side],
             (j["wrist." + side][0], j["wrist." + side][1] - 0.18,
              j["wrist." + side][2]), "root", False, False),
            ("pole_arm." + side, (0.55 * sx, 0.45, 1.10),
             (0.55 * sx, 0.45, 1.28), "root", False, False),
            ("IK_foot." + side, j["ankle." + side],
             (j["ankle." + side][0], j["ankle." + side][1] - 0.18,
              j["ankle." + side][2]), "root", False, False),
            ("pole_leg." + side, (0.13 * sx, -0.55, 0.55),
             (0.13 * sx, -0.55, 0.73), "root", False, False),
        ]
        # Fingers: 5 fingers x 3 segments, fanning from the hand end.
        wrist, end = Vector(j["wrist." + side]), Vector(j["hand_end." + side])
        direction = (end - wrist).normalized()
        for fi, finger in enumerate(("thumb", "index", "middle", "ring", "pinky")):
            spread = Vector((sx * (fi - 2) * 0.016, -0.01 * abs(fi - 2), 0))
            base = end + spread - direction * 0.03
            parent = "hand." + side
            for seg in (1, 2, 3):
                head = base + direction * (0.035 * (seg - 1))
                tail = base + direction * (0.035 * seg)
                bones.append(("%s.%d.%s" % (finger, seg, side),
                              tuple(head), tuple(tail), parent, True, seg > 1))
                parent = "%s.%d.%s" % (finger, seg, side)
    return bones


def _quadruped_bones():
    bones = [
        ("root", (0, 0, 0), (0, 0, 0.2), None, False, False),
        ("hips", (0, 0.42, 0.78), (0, 0.15, 0.82), "root", True, False),
        ("spine", (0, 0.15, 0.82), (0, -0.22, 0.86), "hips", True, True),
        ("chest", (0, -0.22, 0.86), (0, -0.45, 0.92), "spine", True, True),
        ("neck", (0, -0.45, 0.92), (0, -0.68, 1.08), "chest", True, True),
        ("head", (0, -0.68, 1.08), (0, -0.95, 1.10), "neck", True, True),
        ("tail.1", (0, 0.42, 0.82), (0, 0.68, 0.95), "hips", True, False),
        ("tail.2", (0, 0.68, 0.95), (0, 0.88, 1.12), "tail.1", True, True),
    ]
    for side, sx in (("L", 1.0), ("R", -1.0)):
        for label, y, parent in (("front", -0.38, "chest"), ("back", 0.38, "hips")):
            hip = (0.16 * sx, y, 0.80)
            knee = (0.17 * sx, y + (0.03 if label == "back" else -0.02), 0.45)
            ankle = (0.17 * sx, y, 0.10)
            toe = (0.17 * sx, y - 0.14, 0.04)
            bones += [
                ("%s_upper.%s" % (label, side), hip, knee, parent, True, False),
                ("%s_lower.%s" % (label, side), knee, ankle,
                 "%s_upper.%s" % (label, side), True, True),
                ("%s_foot.%s" % (label, side), ankle, toe,
                 "%s_lower.%s" % (label, side), True, True),
                ("IK_%s_foot.%s" % (label, side), ankle,
                 (ankle[0], ankle[1] - 0.16, ankle[2]), "root", False, False),
                ("pole_%s.%s" % (label, side), (0.17 * sx, y - 0.5, 0.45),
                 (0.17 * sx, y - 0.5, 0.62), "root", False, False),
            ]
    return bones


def _bird_bones():
    bones = [
        ("root", (0, 0, 0), (0, 0, 0.2), None, False, False),
        ("hips", (0, 0.10, 0.55), (0, -0.05, 0.62), "root", True, False),
        ("chest", (0, -0.05, 0.62), (0, -0.22, 0.72), "hips", True, True),
        ("neck", (0, -0.22, 0.72), (0, -0.36, 0.88), "chest", True, True),
        ("head", (0, -0.36, 0.88), (0, -0.52, 0.92), "neck", True, True),
        ("beak", (0, -0.52, 0.90), (0, -0.72, 0.86), "head", True, True),
        ("tail.1", (0, 0.10, 0.58), (0, 0.38, 0.66), "hips", True, False),
        ("tail.2", (0, 0.38, 0.66), (0, 0.62, 0.72), "tail.1", True, True),
    ]
    for side, sx in (("L", 1.0), ("R", -1.0)):
        shoulder = (0.12 * sx, -0.10, 0.70)
        elbow = (0.45 * sx, 0.02, 0.72)
        wrist = (0.78 * sx, 0.14, 0.70)
        tip = (1.08 * sx, 0.30, 0.66)
        bones += [
            ("wing_upper." + side, shoulder, elbow, "chest", True, False),
            ("wing_forearm." + side, elbow, wrist, "wing_upper." + side, True, True),
            ("wing_hand." + side, wrist, tip, "wing_forearm." + side, True, True),
            ("thigh." + side, (0.09 * sx, 0.02, 0.55), (0.10 * sx, 0.0, 0.32),
             "hips", True, False),
            ("shin." + side, (0.10 * sx, 0.0, 0.32), (0.10 * sx, -0.02, 0.08),
             "thigh." + side, True, True),
            ("foot." + side, (0.10 * sx, -0.02, 0.08), (0.10 * sx, -0.18, 0.03),
             "shin." + side, True, True),
        ]
    return bones


def _mechanical_bones():
    """Hinge/piston chain: base turntable, lift, boom, wrist, gripper."""
    return [
        ("root", (0, 0, 0), (0, 0, 0.2), None, False, False),
        ("base", (0, 0, 0.05), (0, 0, 0.35), "root", True, False),
        ("lift", (0, 0, 0.35), (0, 0, 0.85), "base", True, True),
        ("boom", (0, 0, 0.85), (0.55, 0, 1.15), "lift", True, True),
        ("forearm", (0.55, 0, 1.15), (1.0, 0, 0.95), "boom", True, True),
        ("wrist", (1.0, 0, 0.95), (1.18, 0, 0.80), "forearm", True, True),
        ("gripper.L", (1.18, 0.06, 0.80), (1.34, 0.10, 0.68), "wrist", True, False),
        ("gripper.R", (1.18, -0.06, 0.80), (1.34, -0.10, 0.68), "wrist", True, False),
        ("piston", (0.12, 0, 0.45), (0.38, 0, 1.02), "lift", True, False),
        ("IK_wrist", (1.0, 0, 0.95), (1.0, -0.2, 0.95), "root", False, False),
        ("pole_arm", (0.55, 0.55, 1.15), (0.55, 0.55, 1.33), "root", False, False),
    ]


SKELETONS = {"HUMANOID": _humanoid_bones, "QUADRUPED": _quadruped_bones,
             "BIRD": _bird_bones, "MECHANICAL": _mechanical_bones}


def parse_custom_bones(spec):
    """'name,parent,hx,hy,hz,tx,ty,tz;...' custom skeleton spec."""
    bones = []
    for chunk in spec.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = [p.strip() for p in chunk.split(",")]
        if len(parts) != 8:
            raise ValueError("bone spec needs name,parent,hx,hy,hz,tx,ty,tz: %r" % chunk)
        name, parent = parts[0], parts[1] or None
        head = tuple(float(v) for v in parts[2:5])
        tail = tuple(float(v) for v in parts[5:8])
        bones.append((name, head, tail, parent, True, False))
    if not bones:
        raise ValueError("empty custom skeleton spec")
    return bones


def build_armature(context, name, bones):
    data = bpy.data.armatures.new(name + "Data")
    rig = bpy.data.objects.new(name, data)
    context.scene.collection.objects.link(rig)
    bpy.ops.object.select_all(action='DESELECT')
    rig.select_set(True)
    context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    edit_bones = {}
    for bone_name, head, tail, parent, deform, connect in bones:
        bone = data.edit_bones.new(bone_name)
        bone.head, bone.tail = head, tail
        bone.use_deform = deform
        edit_bones[bone_name] = bone
    for bone_name, head, tail, parent, deform, connect in bones:
        if parent and parent in edit_bones:
            edit_bones[bone_name].parent = edit_bones[parent]
            edit_bones[bone_name].use_connect = bool(connect)
    bpy.ops.object.mode_set(mode='POSE')
    for pose_bone in rig.pose.bones:
        pose_bone.rotation_mode = 'XYZ'
    bpy.ops.object.mode_set(mode='OBJECT')
    rig.show_in_front = True
    rig.xsx.role = 'RIG'
    context.scene.xsx.rig_name = rig.name
    return rig


def add_ik(rig, bone_name, target_bone, pole_bone, chain_count=2):
    pose_bone = rig.pose.bones.get(bone_name)
    if pose_bone is None:
        return None
    for con in list(pose_bone.constraints):
        if con.type == 'IK':
            pose_bone.constraints.remove(con)
    con = pose_bone.constraints.new('IK')
    con.name = "XSX_IK"
    con.target = rig
    con.subtarget = target_bone
    if pole_bone in rig.pose.bones:
        con.pole_target = rig
        con.pole_subtarget = pole_bone
        con.pole_angle = 0.0
    con.chain_count = chain_count
    con.use_stretch = False
    return con


def setup_humanoid_ik(rig):
    for side in ("L", "R"):
        add_ik(rig, "forearm." + side, "IK_hand." + side, "pole_arm." + side)
        add_ik(rig, "shin." + side, "IK_foot." + side, "pole_leg." + side)
        # Foot lock: foot copies the IK foot control's rotation.
        foot = rig.pose.bones.get("foot." + side)
        if foot is not None:
            con = foot.constraints.new('COPY_ROTATION')
            con.name = "XSX_FootLock"
            con.target = rig
            con.subtarget = "IK_foot." + side
            con.owner_space = con.target_space = 'POSE'


def setup_quadruped_ik(rig):
    for side in ("L", "R"):
        for label in ("front", "back"):
            add_ik(rig, "%s_lower.%s" % (label, side),
                   "IK_%s_foot.%s" % (label, side),
                   "pole_%s.%s" % (label, side))


class XSX_OT_create_rig(Operator):
    bl_idname = "xsx.create_rig"
    bl_label = "Create Skeleton / Rig"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Skeleton", items=[
        ('HUMANOID', "Humanoid", ""), ('QUADRUPED', "Quadruped", ""),
        ('BIRD', "Bird", ""), ('MECHANICAL', "Mechanical", ""),
        ('CUSTOM', "Custom Spec", "")], default='HUMANOID')
    name: StringProperty(name="Name", default="XSX_Rig")
    custom_spec: StringProperty(
        name="Custom Bones",
        default="root,,0,0,0,0,0,0.3;arm,root,0,0,0.3,0.6,0,0.6")

    def execute(self, context):
        try:
            bones = (parse_custom_bones(self.custom_spec)
                     if self.kind == 'CUSTOM' else SKELETONS[self.kind]())
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        rig = build_armature(context, self.name, bones)
        if self.kind == 'HUMANOID':
            setup_humanoid_ik(rig)
        elif self.kind == 'QUADRUPED':
            setup_quadruped_ik(rig)
        elif self.kind == 'MECHANICAL':
            add_ik(rig, "forearm", "IK_wrist", "pole_arm")
        self.report({'INFO'}, "Rig %s (%s): %d bones"
                    % (rig.name, self.kind, len(rig.data.bones)))
        return {'FINISHED'}


class XSX_OT_bind_mesh(Operator):
    bl_idname = "xsx.bind_mesh_to_rig"
    bl_label = "Bind Mesh to Rig (skinning)"
    bl_options = {'REGISTER', 'UNDO'}
    mesh_name: StringProperty(name="Mesh (blank=character)")
    rig_name: StringProperty(name="Rig (blank=scene rig)")

    def execute(self, context):
        scene = context.scene
        mesh = bpy.data.objects.get(self.mesh_name or scene.xsx.character_name)
        rig = bpy.data.objects.get(self.rig_name or scene.xsx.rig_name)
        if mesh is None or rig is None or mesh.type != 'MESH' \
                or rig.type != 'ARMATURE':
            self.report({'ERROR'}, "Need a mesh and an armature")
            return {'CANCELLED'}
        # Ensure a vertex group per deform bone; existing groups (from
        # the template builders) keep their weights.
        for bone in rig.data.bones:
            if bone.use_deform and bone.name not in mesh.vertex_groups:
                mesh.vertex_groups.new(name=bone.name)
        for mod in list(mesh.modifiers):
            if mod.type == 'ARMATURE':
                mesh.modifiers.remove(mod)
        mod = mesh.modifiers.new("XSX_Armature", 'ARMATURE')
        mod.object = rig
        mod.use_vertex_groups = True
        # Armature modifier must run before subdiv for clean deformation.
        try:
            mesh.modifiers.move(len(mesh.modifiers) - 1, 0)
        except Exception:
            pass
        mesh.parent = rig
        mesh.matrix_parent_inverse = rig.matrix_world.inverted()
        self.report({'INFO'}, "Bound %s to %s (%d groups)"
                    % (mesh.name, rig.name, len(mesh.vertex_groups)))
        return {'FINISHED'}


class XSX_OT_auto_weights(Operator):
    bl_idname = "xsx.auto_weights"
    bl_label = "Automatic Weights (bone heat)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        mesh = bpy.data.objects.get(scene.xsx.character_name)
        rig = bpy.data.objects.get(scene.xsx.rig_name)
        if mesh is None or rig is None:
            self.report({'ERROR'}, "Need character + rig in scene props")
            return {'CANCELLED'}
        bpy.ops.object.select_all(action='DESELECT')
        mesh.select_set(True)
        rig.select_set(True)
        context.view_layer.objects.active = rig
        try:
            bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        except Exception as exc:
            self.report({'ERROR'}, "Auto weights failed: %s" % exc)
            return {'CANCELLED'}
        return {'FINISHED'}


class XSX_OT_ik_fk_switch(Operator):
    bl_idname = "xsx.ik_fk_switch"
    bl_label = "IK/FK Switch"
    bl_options = {'REGISTER', 'UNDO'}
    limb: EnumProperty(name="Limb", items=[
        ('ARM_L', "Arm L", ""), ('ARM_R', "Arm R", ""),
        ('LEG_L', "Leg L", ""), ('LEG_R', "Leg R", "")], default='ARM_L')
    ik_amount: FloatProperty(name="IK Amount (0=FK,1=IK)", default=1.0,
                             min=0.0, max=1.0)

    def execute(self, context):
        props = context.scene.xsx
        setattr(props, {"ARM_L": "ik_arm_l", "ARM_R": "ik_arm_r",
                        "LEG_L": "ik_leg_l", "LEG_R": "ik_leg_r"}[self.limb],
                self.ik_amount)  # update callback drives the constraint
        return {'FINISHED'}


class XSX_OT_foot_lock(Operator):
    bl_idname = "xsx.foot_lock"
    bl_label = "Foot Lock On/Off"
    bl_options = {'REGISTER', 'UNDO'}
    side: EnumProperty(name="Side", items=[('L', "Left", ""), ('R', "Right", "")],
                       default='L')
    enabled: FloatProperty(name="Lock Amount", default=1.0, min=0.0, max=1.0)

    def execute(self, context):
        rig = bpy.data.objects.get(context.scene.xsx.rig_name)
        foot = rig.pose.bones.get("foot." + self.side) if rig else None
        if foot is None:
            self.report({'ERROR'}, "No foot bone for side %s" % self.side)
            return {'CANCELLED'}
        for con in foot.constraints:
            if con.name == "XSX_FootLock":
                con.influence = self.enabled
        setattr(context.scene.xsx, "foot_lock_" + self.side.lower(),
                self.enabled > 0.5)
        return {'FINISHED'}


class XSX_OT_attach_prop(Operator):
    bl_idname = "xsx.attach_prop_to_hand"
    bl_label = "Attach Prop to Hand (Child Of)"
    bl_options = {'REGISTER', 'UNDO'}
    prop_name: StringProperty(name="Prop (blank=active)")
    side: EnumProperty(name="Hand", items=[('L', "Left", ""), ('R', "Right", "")],
                       default='R')
    bone_name: StringProperty(name="Bone (blank=hand.<side>)")

    def execute(self, context):
        rig = bpy.data.objects.get(context.scene.xsx.rig_name)
        prop = bpy.data.objects.get(self.prop_name) \
            or context.view_layer.objects.active
        bone_name = self.bone_name or ("hand." + self.side)
        if rig is None or prop is None or prop == rig \
                or bone_name not in rig.pose.bones:
            self.report({'ERROR'}, "Need rig, prop object and hand bone")
            return {'CANCELLED'}
        for con in list(prop.constraints):
            if con.name == "XSX_HandProp":
                prop.constraints.remove(con)
        con = prop.constraints.new('CHILD_OF')
        con.name = "XSX_HandProp"
        con.target = rig
        con.subtarget = bone_name
        # Keep the prop exactly where it is at attach time.
        target_matrix = rig.matrix_world @ rig.pose.bones[bone_name].matrix
        con.inverse_matrix = (target_matrix.inverted()
                              @ prop.matrix_world
                              @ prop.matrix_basis.inverted())
        prop.xsx.role = 'PROP'
        self.report({'INFO'}, "Attached %s to %s" % (prop.name, bone_name))
        return {'FINISHED'}


class XSX_OT_detach_prop(Operator):
    bl_idname = "xsx.detach_prop"
    bl_label = "Detach Prop"
    bl_options = {'REGISTER', 'UNDO'}
    prop_name: StringProperty(name="Prop (blank=active)")

    def execute(self, context):
        prop = bpy.data.objects.get(self.prop_name) \
            or context.view_layer.objects.active
        if prop is None:
            return {'CANCELLED'}
        for con in list(prop.constraints):
            if con.name == "XSX_HandProp":
                prop.constraints.remove(con)
        return {'FINISHED'}


class XSX_OT_facial_morph(Operator):
    bl_idname = "xsx.facial_morph"
    bl_label = "Facial Morph / Shape Key"
    bl_options = {'REGISTER', 'UNDO'}
    key_name: StringProperty(name="Shape Key", default="Smile")
    value: FloatProperty(name="Value", default=1.0, min=-1.0, max=2.0)
    mesh_name: StringProperty(name="Mesh (blank=character)")

    def execute(self, context):
        mesh = bpy.data.objects.get(
            self.mesh_name or context.scene.xsx.character_name)
        keys = mesh.data.shape_keys if mesh and mesh.type == 'MESH' else None
        if keys is None or self.key_name not in keys.key_blocks:
            self.report({'ERROR'}, "Shape key %r not found" % self.key_name)
            return {'CANCELLED'}
        keys.key_blocks[self.key_name].value = self.value
        return {'FINISHED'}


class XSX_OT_add_shape_key(Operator):
    bl_idname = "xsx.add_shape_key"
    bl_label = "Add Shape Key (facial morph)"
    bl_options = {'REGISTER', 'UNDO'}
    key_name: StringProperty(name="Name", default="Morph")

    def execute(self, context):
        mesh = context.view_layer.objects.active
        if mesh is None or mesh.type != 'MESH':
            self.report({'ERROR'}, "Select a mesh")
            return {'CANCELLED'}
        if mesh.data.shape_keys is None:
            mesh.shape_key_add(name="Basis")
        mesh.shape_key_add(name=self.key_name)
        return {'FINISHED'}


CLASSES = (XSX_OT_create_rig, XSX_OT_bind_mesh, XSX_OT_auto_weights,
           XSX_OT_ik_fk_switch, XSX_OT_foot_lock, XSX_OT_attach_prop,
           XSX_OT_detach_prop, XSX_OT_facial_morph, XSX_OT_add_shape_key)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
