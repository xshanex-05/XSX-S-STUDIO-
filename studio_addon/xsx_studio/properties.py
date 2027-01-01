"""Scene/object properties for XSX Studio.

Everything the panels edit lives here so a saved .blend carries the
project, asset registry, shots and render queue with it.
"""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty,
                       FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import PropertyGroup


def _rig(context):
    scene = context.scene
    name = getattr(scene.xsx, "rig_name", "") if hasattr(scene, "xsx") else ""
    obj = bpy.data.objects.get(name) if name else None
    if obj is None or obj.type != 'ARMATURE':
        obj = next((o for o in scene.objects if o.type == 'ARMATURE'), None)
    return obj


def _set_ik_influence(context, bone_name, value):
    rig = _rig(context)
    if not rig or bone_name not in rig.pose.bones:
        return
    for con in rig.pose.bones[bone_name].constraints:
        if con.type == 'IK':
            con.influence = value


def _update_ik_arm_l(self, context):
    _set_ik_influence(context, "forearm.L", self.ik_arm_l)


def _update_ik_arm_r(self, context):
    _set_ik_influence(context, "forearm.R", self.ik_arm_r)


def _update_ik_leg_l(self, context):
    _set_ik_influence(context, "shin.L", self.ik_leg_l)


def _update_ik_leg_r(self, context):
    _set_ik_influence(context, "shin.R", self.ik_leg_r)


def _curl(context, side, value):
    rig = _rig(context)
    if not rig:
        return
    for finger in ("thumb", "index", "middle", "ring", "pinky"):
        for seg in (1, 2, 3):
            bone = rig.pose.bones.get("%s.%d.%s" % (finger, seg, side))
            if bone:
                bone.rotation_mode = 'XYZ'
                bone.rotation_euler.x = value * (0.9 if seg == 1 else 1.1)


def _update_curl_l(self, context):
    _curl(context, "L", self.finger_curl_l)


def _update_curl_r(self, context):
    _curl(context, "R", self.finger_curl_r)


class XSXAssetItem(PropertyGroup):
    name: StringProperty(name="Name")
    kind: EnumProperty(name="Kind", items=[
        ('OBJECT', "Object", ""), ('FILE', "File", ""),
        ('MATERIAL', "Material", ""), ('ACTION', "Action", "")],
        default='OBJECT')
    path: StringProperty(name="Path", subtype='FILE_PATH')
    object_name: StringProperty(name="Object")
    category: StringProperty(name="Category/Collection", default="Assets")


class XSXShotItem(PropertyGroup):
    name: StringProperty(name="Name")
    camera_name: StringProperty(name="Camera")
    frame_start: IntProperty(name="Start", default=1, min=1)
    frame_end: IntProperty(name="End", default=24, min=1)
    lens: FloatProperty(name="Lens (mm)", default=50.0, min=8.0, max=300.0)


class XSXRenderJob(PropertyGroup):
    name: StringProperty(name="Name")
    kind: EnumProperty(name="Kind", items=[
        ('PREVIEW', "Preview", ""), ('FINAL', "Final", "")],
        default='PREVIEW')
    frame_start: IntProperty(name="Start", default=1, min=1)
    frame_end: IntProperty(name="End", default=12, min=1)
    resolution_x: IntProperty(name="Width", default=270, min=16, max=7680)
    resolution_y: IntProperty(name="Height", default=480, min=16, max=7680)
    samples: IntProperty(name="Cycles Samples", default=4, min=1, max=4096)
    output_dir: StringProperty(name="Output Dir", subtype='DIR_PATH')
    status: StringProperty(name="Status", default="queued")
    rendered: IntProperty(name="Rendered", default=0)
    skipped: IntProperty(name="Skipped (resume)", default=0)


class XSXSceneProps(PropertyGroup):
    project_name: StringProperty(name="Project", default="XSX Project")
    # General-purpose studio: style/type are per-project choices, never
    # a built-in lock. Templates and presets span all of these.
    project_type: EnumProperty(name="Project Type", items=[
        ('CHARACTER', "Character Animation", ""),
        ('PRODUCT', "Product / Vehicle", ""),
        ('CREATURE', "Creature", ""),
        ('MECHANICAL', "Mechanical", ""),
        ('MOTION_GRAPHICS', "Motion Graphics / 2D", ""),
        ('ARCHVIZ', "Scene / ArchViz", ""),
        ('CUSTOM', "Custom", "")], default='CHARACTER')
    art_direction: StringProperty(
        name="Art Direction",
        default="per-project (realistic / anime / toon / flat / ...)")
    animation_method: EnumProperty(name="Animation Method", items=[
        ('KEYFRAME', "Keyframe / NLA", ""), ('PROCEDURAL', "Procedural", ""),
        ('GREASE_PENCIL', "Grease Pencil 2D", ""),
        ('SIMULATION', "Simulation", ""), ('MIXED', "Mixed", "")],
        default='KEYFRAME')
    project_root: StringProperty(name="Project Root", subtype='DIR_PATH')
    workspace_name: StringProperty(name="Workspace", default="XSX Studio")
    workspace_layout: StringProperty(name="Workspace Layout", default="")
    rig_name: StringProperty(name="Rig")
    character_name: StringProperty(name="Character")
    assets: CollectionProperty(type=XSXAssetItem)
    asset_index: IntProperty(default=0)
    shots: CollectionProperty(type=XSXShotItem)
    shot_index: IntProperty(default=0)
    jobs: CollectionProperty(type=XSXRenderJob)
    job_index: IntProperty(default=0)
    # timeline / clip editing
    key_value: FloatProperty(name="Key Value", default=0.0)
    key_frame_offset: IntProperty(name="Move Key (frames)", default=0)
    clip_repeat: FloatProperty(name="Clip Repeat/Loop", default=1.0, min=0.01)
    clip_scale: FloatProperty(name="Clip Retime (scale)", default=1.0, min=0.01)
    clip_influence: FloatProperty(name="Clip Influence", default=1.0, min=0.0, max=1.0)
    clip_reverse: BoolProperty(name="Clip Reverse", default=False)
    clip_blend: EnumProperty(name="Clip Blend", items=[
        ('REPLACE', "Replace", ""), ('ADD', "Additive", ""),
        ('SUBTRACT', "Subtract", ""), ('MULTIPLY', "Multiply", "")],
        default='ADD')
    # rig controls (update callbacks drive constraints / finger bones)
    ik_arm_l: FloatProperty(name="IK Arm L", default=1.0, min=0.0, max=1.0,
                            update=_update_ik_arm_l)
    ik_arm_r: FloatProperty(name="IK Arm R", default=1.0, min=0.0, max=1.0,
                            update=_update_ik_arm_r)
    ik_leg_l: FloatProperty(name="IK Leg L", default=1.0, min=0.0, max=1.0,
                            update=_update_ik_leg_l)
    ik_leg_r: FloatProperty(name="IK Leg R", default=1.0, min=0.0, max=1.0,
                            update=_update_ik_leg_r)
    finger_curl_l: FloatProperty(name="Finger Curl L", default=0.0,
                                 min=-0.5, max=1.6, update=_update_curl_l)
    finger_curl_r: FloatProperty(name="Finger Curl R", default=0.0,
                                 min=-0.5, max=1.6, update=_update_curl_r)
    foot_lock_l: BoolProperty(name="Foot Lock L", default=True)
    foot_lock_r: BoolProperty(name="Foot Lock R", default=True)
    # code runner
    code_text_name: StringProperty(name="Code Text", default="XSX_UserScript.py")
    code_output: StringProperty(name="Code Output", default="")
    code_status: StringProperty(name="Code Status", default="not run")
    # render / export
    export_path: StringProperty(name="Export MP4", subtype='FILE_PATH')
    export_status: StringProperty(name="Export Status", default="not exported")
    last_render_summary: StringProperty(name="Last Render", default="")


class XSXObjectProps(PropertyGroup):
    role: EnumProperty(name="XSX Role", items=[
        ('NONE', "None", ""), ('CHARACTER', "Character", ""),
        ('RIG', "Rig", ""), ('PROP', "Prop", ""), ('SET', "Set", ""),
        ('CAMERA', "Camera", ""), ('LIGHT', "Light", "")], default='NONE')
    asset_id: StringProperty(name="Asset ID")


class XSXWindowProps(PropertyGroup):
    """Desktop-link display state.  Lives on the WindowManager, which
    Blender does not save into .blend files -- the IPC session token
    must never be persisted, so it is not a property at all (it stays
    in server memory + the owner-only session file)."""
    ipc_running: BoolProperty(name="Desktop Link Running", default=False)
    ipc_host: StringProperty(name="Host", default="")
    ipc_port: IntProperty(name="Port", default=0)
    ipc_session_path: StringProperty(name="Session File", subtype='FILE_PATH')
    ipc_status: StringProperty(name="Status", default="stopped")
    ipc_last_command: StringProperty(name="Last Command", default="")
    ipc_last_error: StringProperty(name="Last Error", default="")
    desktop_sync_hash: StringProperty(name="Sync Hash", default="")
    recovery_status: StringProperty(name="Recovery", default="not checked")


CLASSES = (XSXAssetItem, XSXShotItem, XSXRenderJob, XSXSceneProps,
           XSXObjectProps, XSXWindowProps)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.xsx = PointerProperty(type=XSXSceneProps)
    bpy.types.Object.xsx = PointerProperty(type=XSXObjectProps)
    bpy.types.WindowManager.xsx = PointerProperty(type=XSXWindowProps)


def unregister():
    del bpy.types.WindowManager.xsx
    del bpy.types.Scene.xsx
    del bpy.types.Object.xsx
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
