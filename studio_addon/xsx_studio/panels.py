"""XSX Studio panels: N-panel in the 3D viewport plus companion
panels in Dope Sheet/Timeline, Graph, NLA and Text editors.

Every control is wired to a real operator or scene property; there are
no decorative buttons.
"""
import bpy
from bpy.types import Panel, UIList

CATEGORY = "XSX Studio"


class XSX_UL_assets(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data,
                  active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.name or "(unnamed)",
                  icon='OBJECT_DATA' if item.kind == 'OBJECT' else 'FILE')
        row.label(text=item.category)


class XSX_UL_shots(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data,
                  active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.name, icon='CAMERA_DATA')
        row.label(text="%d-%d" % (item.frame_start, item.frame_end))


class XSX_UL_jobs(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data,
                  active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.name, icon='RENDER_ANIMATION')
        row.label(text=item.status)


class _Base(Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY
    bl_options = {'DEFAULT_CLOSED'}


class XSX_PT_project(_Base):
    bl_label = "Project"
    bl_idname = "XSX_PT_project"
    bl_options = set()

    def draw(self, context):
        layout, props = self.layout, context.scene.xsx
        layout.prop(props, "project_name")
        layout.prop(props, "project_type")
        layout.prop(props, "art_direction")
        layout.prop(props, "animation_method")
        layout.prop(props, "project_root")
        row = layout.row(align=True)
        row.operator("xsx.create_project", text="New")
        row.operator("xsx.open_project", text="Open")
        row.operator("xsx.save_project", text="Save / Save As")
        layout.operator("xsx.create_workspace")
        layout.label(text="Workspace: %s" % props.workspace_name)


class XSX_PT_assets(_Base):
    bl_label = "Asset Browser"
    bl_idname = "XSX_PT_assets"

    def draw(self, context):
        layout, props = self.layout, context.scene.xsx
        layout.template_list("XSX_UL_assets", "", props, "assets",
                             props, "asset_index", rows=4)
        row = layout.row(align=True)
        row.operator("xsx.import_asset", text="Import")
        row.operator("xsx.register_asset", text="Register Active")
        row = layout.row(align=True)
        row.operator("xsx.asset_select", text="Select")
        row.operator("xsx.asset_organize", text="Organize")
        row.operator("xsx.asset_remove", text="Remove")
        layout.menu("XSX_MT_templates", text="Add Template", icon='ADD')


class XSX_MT_templates(bpy.types.Menu):
    bl_label = "XSX Templates"
    bl_idname = "XSX_MT_templates"

    def draw(self, context):
        layout = self.layout
        for kind, label in (('HUMANOID', "Humanoid Character"),
                            ('QUADRUPED', "Quadruped Creature"),
                            ('BIRD', "Bird Creature"),
                            ('VEHICLE', "Vehicle"), ('PRODUCT', "Product"),
                            ('MECHANICAL', "Mechanical Arm"),
                            ('SCENE_PROPS', "Scene Props / Set"),
                            ('GREASE_PENCIL', "2D Grease Pencil Scene")):
            layout.operator("xsx.template", text=label).kind = kind
        layout.separator()
        layout.operator("xsx.lathe_profile")
        layout.operator("xsx.curve_to_mesh")


class XSX_PT_hierarchy(_Base):
    bl_label = "Hierarchy"
    bl_idname = "XSX_PT_hierarchy"

    def draw(self, context):
        layout = self.layout
        active = context.view_layer.objects.active
        for obj in context.scene.objects:
            row = layout.row(align=True)
            depth = 0
            parent = obj.parent
            while parent is not None and depth < 6:
                depth += 1
                parent = parent.parent
            row.label(text="  " * depth)
            op = row.operator("xsx.select_object", text=obj.name,
                              icon='OBJECT_DATA' if obj != active else 'RADIOBUT_ON')
            op.object_name = obj.name
            hide = row.operator("xsx.toggle_hide", text="",
                                icon='HIDE_ON' if obj.hide_viewport else 'HIDE_OFF')
            hide.object_name = obj.name
        row = layout.row(align=True)
        row.operator("xsx.parent_selected", text="Parent")
        row.operator("xsx.unparent", text="Unparent")
        row = layout.row(align=True)
        row.operator("xsx.duplicate_object", text="Duplicate")
        row.operator("xsx.delete_object", text="Delete")


class XSX_PT_viewport(_Base):
    bl_label = "Viewport Preview"
    bl_idname = "XSX_PT_viewport"

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        for mode, label in (('WIREFRAME', "Wire"), ('SOLID', "Solid"),
                            ('MATERIAL', "Material"), ('RENDERED', "Rendered")):
            row.operator("xsx.viewport_shading", text=label).mode = mode
        row = layout.row(align=True)
        row.operator("xsx.viewport_camera_view", text="Camera View")
        row.operator("xsx.viewport_overlays", text="Overlays")
        row = layout.row(align=True)
        row.operator("xsx.viewport_frame", text="Frame Selected").mode = 'SELECTED'
        row.operator("xsx.viewport_frame", text="Frame All").mode = 'ALL'
        layout.operator("xsx.preview_render", text="Preview Render (live scene)")
        scene = context.scene
        layout.prop(scene.render, "resolution_x", text="Preview Width")
        layout.prop(scene.render, "resolution_y", text="Preview Height")
        layout.prop(scene.render, "resolution_percentage", text="Scale %")


class XSX_PT_timeline(_Base):
    bl_label = "Timeline / Keyframes"
    bl_idname = "XSX_PT_timeline"

    def draw(self, context):
        layout, scene = self.layout, context.scene
        row = layout.row(align=True)
        row.operator("xsx.scrub", text="", icon='REW').action = 'START'
        row.operator("xsx.scrub", text="", icon='PREV_KEYFRAME').action = 'PREV_KEY'
        row.operator("xsx.play_pause", text="", icon='PLAY')
        row.operator("xsx.scrub", text="", icon='NEXT_KEYFRAME').action = 'NEXT_KEY'
        row.operator("xsx.scrub", text="", icon='FF').action = 'END'
        layout.prop(scene, "frame_current", text="Frame")
        row = layout.row(align=True)
        row.prop(scene, "frame_start", text="Start")
        row.prop(scene, "frame_end", text="End")
        row.prop(scene.render, "fps", text="FPS")
        layout.operator("xsx.set_timeline")
        row = layout.row(align=True)
        row.operator("xsx.insert_keyframe", text="Insert Key")
        row.operator("xsx.edit_keyframe", text="Edit Key")
        row.operator("xsx.delete_keyframe", text="Delete Key")


class XSX_PT_clips(_Base):
    bl_label = "Clip / Layer Editor (NLA)"
    bl_idname = "XSX_PT_clips"

    def draw(self, context):
        layout, props = self.layout, context.scene.xsx
        layout.operator("xsx.push_clip_layer")
        layout.prop(props, "clip_blend")
        layout.prop(props, "clip_repeat")
        layout.prop(props, "clip_scale")
        layout.prop(props, "clip_influence")
        layout.prop(props, "clip_reverse")
        layout.operator("xsx.edit_clip", text="Apply to Active Clip")
        row = layout.row(align=True)
        row.operator("xsx.clip_track_toggle", text="Mute").action = 'MUTE'
        row.operator("xsx.clip_track_toggle", text="Solo").action = 'SOLO'
        row.operator("xsx.clip_track_toggle", text="Delete").action = 'DELETE'


class XSX_PT_rig(_Base):
    bl_label = "Rig Controls"
    bl_idname = "XSX_PT_rig"

    def draw(self, context):
        layout, props = self.layout, context.scene.xsx
        layout.prop(props, "rig_name")
        layout.prop(props, "character_name")
        row = layout.row(align=True)
        for kind, label in (('HUMANOID', "Humanoid"), ('QUADRUPED', "Quadruped"),
                            ('BIRD', "Bird"), ('MECHANICAL', "Mechanical"),
                            ('CUSTOM', "Custom")):
            row.operator("xsx.create_rig", text=label).kind = kind
        row = layout.row(align=True)
        row.operator("xsx.bind_mesh_to_rig", text="Bind Mesh")
        row.operator("xsx.auto_weights", text="Auto Weights")
        layout.label(text="IK/FK (0=FK, 1=IK)")
        layout.prop(props, "ik_arm_l")
        layout.prop(props, "ik_arm_r")
        layout.prop(props, "ik_leg_l")
        layout.prop(props, "ik_leg_r")
        for limb, label in (('ARM_L', "Arm L"), ('ARM_R', "Arm R"),
                            ('LEG_L', "Leg L"), ('LEG_R', "Leg R")):
            row = layout.row(align=True)
            row.label(text=label)
            fk = row.operator("xsx.ik_fk_switch", text="FK")
            fk.limb, fk.ik_amount = limb, 0.0
            ik = row.operator("xsx.ik_fk_switch", text="IK")
            ik.limb, ik.ik_amount = limb, 1.0
        row = layout.row(align=True)
        row.prop(props, "foot_lock_l")
        row.prop(props, "foot_lock_r")
        row = layout.row(align=True)
        lock_l = row.operator("xsx.foot_lock", text="Lock Foot L")
        lock_l.side, lock_l.enabled = 'L', 1.0
        lock_r = row.operator("xsx.foot_lock", text="Lock Foot R")
        lock_r.side, lock_r.enabled = 'R', 1.0
        layout.prop(props, "finger_curl_l")
        layout.prop(props, "finger_curl_r")
        row = layout.row(align=True)
        row.operator("xsx.attach_prop_to_hand", text="Attach Prop to Hand")
        row.operator("xsx.detach_prop", text="Detach")
        # Facial morphs of the character, when present.
        char = bpy.data.objects.get(props.character_name)
        keys = char.data.shape_keys if char and char.type == 'MESH' else None
        if keys:
            layout.label(text="Facial Morphs")
            for block in keys.key_blocks[1:]:
                layout.prop(block, "value", text=block.name, slider=True)
        layout.operator("xsx.add_shape_key")


class XSX_PT_camera(_Base):
    bl_label = "Camera / Shots"
    bl_idname = "XSX_PT_camera"

    def draw(self, context):
        layout, props = self.layout, context.scene.xsx
        layout.template_list("XSX_UL_shots", "", props, "shots",
                             props, "shot_index", rows=3)
        row = layout.row(align=True)
        row.operator("xsx.create_shot", text="New Shot")
        row.operator("xsx.activate_shot", text="Activate")
        row.operator("xsx.delete_shot", text="Delete")
        cam = context.scene.camera
        if cam is not None:
            layout.label(text="Active camera: %s" % cam.name)
            layout.prop(cam.data, "lens")
            layout.prop(cam, "location")
        row = layout.row(align=True)
        row.operator("xsx.lens_keyframe", text="Lens Key")
        row.operator("xsx.dolly_keyframe", text="Dolly Key")
        layout.operator("xsx.camera_orbit")


class XSX_PT_material_lighting(_Base):
    bl_label = "Material / Lighting"
    bl_idname = "XSX_PT_material_lighting"

    def draw(self, context):
        layout = self.layout
        layout.menu("XSX_MT_materials", text="Material Preset", icon='MATERIAL')
        layout.menu("XSX_MT_lighting", text="Lighting Preset", icon='LIGHT')
        layout.operator("xsx.add_light")
        row = layout.row(align=True)
        row.operator("xsx.add_modifier", text="Subdiv").kind = 'SUBSURF'
        row.operator("xsx.add_modifier", text="Bevel").kind = 'BEVEL'
        row.operator("xsx.add_modifier", text="Solidify").kind = 'SOLIDIFY'
        row = layout.row(align=True)
        row.operator("xsx.add_modifier", text="Displace").kind = 'DISPLACE'
        row.operator("xsx.apply_modifier", text="Apply Last")
        obj = context.view_layer.objects.active
        if obj is not None and obj.type == 'MESH' and obj.data.materials:
            mat = obj.data.materials[0]
            if mat is not None:
                layout.label(text="Active material: %s" % mat.name)
                layout.prop(mat, "diffuse_color", text="Viewport Colour")


class XSX_MT_materials(bpy.types.Menu):
    bl_label = "XSX Material Presets"
    bl_idname = "XSX_MT_materials"

    def draw(self, context):
        from .materials_lighting import PRESETS
        for preset in PRESETS:
            self.layout.operator(
                "xsx.material_preset",
                text=preset.replace("_", " ").title()).preset = preset


class XSX_MT_lighting(bpy.types.Menu):
    bl_label = "XSX Lighting Presets"
    bl_idname = "XSX_MT_lighting"

    def draw(self, context):
        from .materials_lighting import LIGHT_PRESETS
        for preset in LIGHT_PRESETS:
            self.layout.operator(
                "xsx.lighting_preset",
                text=preset.replace("_", " ").title()).preset = preset


class XSX_PT_code(_Base):
    bl_label = "Python Code"
    bl_idname = "XSX_PT_code"

    def draw(self, context):
        layout, props = self.layout, context.scene.xsx
        layout.prop(props, "code_text_name")
        row = layout.row(align=True)
        row.operator("xsx.create_code_text", text="Create/Open in Editor")
        row.operator("xsx.run_code", text="Run (updates preview)")
        layout.label(text="Status: %s" % props.code_status)
        for line in props.code_output.strip().splitlines()[-6:]:
            layout.label(text=line[:72])


class XSX_PT_render(_Base):
    bl_label = "Render Queue"
    bl_idname = "XSX_PT_render"

    def draw(self, context):
        layout, props, scene = self.layout, context.scene.xsx, context.scene
        layout.template_list("XSX_UL_jobs", "", props, "jobs",
                             props, "job_index", rows=3)
        row = layout.row(align=True)
        row.operator("xsx.add_render_job", text="Add Job")
        row.operator("xsx.remove_render_job", text="Remove")
        if 0 <= props.job_index < len(props.jobs):
            job = props.jobs[props.job_index]
            layout.prop(job, "name")
            layout.prop(job, "kind")
            row = layout.row(align=True)
            row.prop(job, "frame_start")
            row.prop(job, "frame_end")
            row = layout.row(align=True)
            row.prop(job, "resolution_x")
            row.prop(job, "resolution_y")
            layout.prop(job, "samples")
            layout.prop(job, "output_dir")
            layout.label(text="Status: %s" % job.status)
        row = layout.row(align=True)
        row.operator("xsx.run_render_job", text="Run Job (resume)")
        row.operator("xsx.run_render_queue", text="Run Queue")
        layout.operator("xsx.render_cancel",
                        text="Cancel Desktop/IPC Render")
        layout.prop(props, "export_path")
        layout.operator("xsx.export_mp4", text="Export MP4 + Verify")
        layout.label(text="Export: %s" % props.export_status)
        layout.label(text="Last render: %s" % props.last_render_summary)


class XSX_PT_mesh(_Base):
    bl_label = "Mesh Authoring"
    bl_idname = "XSX_PT_mesh"

    def draw(self, context):
        layout = self.layout
        layout.menu("XSX_MT_templates", text="Add Template", icon='ADD')
        row = layout.row(align=True)
        row.operator("xsx.template_character", text="Template Character")
        row.operator("xsx.import_asset", text="Import")
        row = layout.row(align=True)
        row.operator("xsx.lathe_profile", text="Lathe Profile")
        row.operator("xsx.curve_to_mesh", text="Curve to Mesh")
        layout.label(text="Modifiers")
        row = layout.row(align=True)
        row.operator("xsx.add_modifier", text="Subdiv").kind = 'SUBSURF'
        row.operator("xsx.add_modifier", text="Bevel").kind = 'BEVEL'
        row.operator("xsx.add_modifier", text="Solidify").kind = 'SOLIDIFY'
        row = layout.row(align=True)
        row.operator("xsx.add_modifier", text="Displace").kind = 'DISPLACE'
        row.operator("xsx.apply_modifier", text="Apply Last")
        obj = context.view_layer.objects.active
        if obj is not None and obj.type == 'MESH':
            layout.label(text="%s: %d verts, %d groups, %d modifiers" % (
                obj.name, len(obj.data.vertices),
                len(obj.vertex_groups), len(obj.modifiers)))
            layout.operator("xsx.add_shape_key")


class XSX_PT_desktop(_Base):
    bl_label = "Desktop Link (IPC)"
    bl_idname = "XSX_PT_desktop"

    def draw(self, context):
        layout = self.layout
        props = context.window_manager.xsx
        layout.label(text=props.ipc_status,
                     icon='LINKED' if props.ipc_running else 'UNLINKED')
        row = layout.row(align=True)
        if props.ipc_running:
            row.operator("xsx.ipc_stop", text="Stop")
            row.operator("xsx.ipc_rotate_token", text="Rotate Token")
        else:
            row.operator("xsx.ipc_start", text="Start Desktop Link")
        row.operator("xsx.ipc_refresh_status", text="Refresh")
        if props.ipc_running:
            layout.label(text="Loopback only, token auth required")
            layout.prop(props, "ipc_session_path", text="Session File")
        if props.ipc_last_command:
            layout.label(text="Last command: %s" % props.ipc_last_command)
        if props.ipc_last_error:
            layout.label(text="Last error: %s" % props.ipc_last_error[:64])
        layout.separator()
        layout.operator("xsx.desktop_sync_snapshot",
                        text="Snapshot Sync State")
        if props.desktop_sync_hash:
            layout.label(text="Sync hash: %s…" % props.desktop_sync_hash[:16])
        row = layout.row(align=True)
        row.operator("xsx.render_cancel", text="Cancel Render")
        row.operator("xsx.recovery_check", text="Check Recovery")
        layout.label(text="Recovery: %s" % props.recovery_status[:64])
        layout.operator("xsx.recovery_restore",
                        text="Restore Latest Recovery File")


class XSX_PT_properties(_Base):
    bl_label = "Object Properties"
    bl_idname = "XSX_PT_properties"

    def draw(self, context):
        layout = self.layout
        obj = context.view_layer.objects.active
        if obj is None:
            layout.label(text="No active object")
            return
        layout.label(text="%s (%s)" % (obj.name, obj.type))
        layout.prop(obj.xsx, "role")
        layout.prop(obj, "location")
        layout.prop(obj, "rotation_euler")
        layout.prop(obj, "scale")
        if obj.type == 'MESH':
            layout.label(text="Verts %d  Groups %d  Modifiers %d" % (
                len(obj.data.vertices), len(obj.vertex_groups),
                len(obj.modifiers)))
        if obj.type == 'ARMATURE':
            layout.label(text="Bones %d" % len(obj.data.bones))
            layout.prop(obj.data, "pose_position")
        if obj.animation_data and obj.animation_data.action:
            layout.label(text="Action: %s" % obj.animation_data.action.name)


# Companion panels in the other workspace areas.
class XSX_PT_timeline_editor(Panel):
    bl_label = "XSX Timeline"
    bl_idname = "XSX_PT_timeline_editor"
    bl_space_type = 'DOPESHEET_EDITOR'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        XSX_PT_timeline.draw(self, context)


class XSX_PT_graph_editor(Panel):
    bl_label = "XSX Keyframes"
    bl_idname = "XSX_PT_graph_editor"
    bl_space_type = 'GRAPH_EDITOR'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.operator("xsx.insert_keyframe", text="Insert Key")
        row.operator("xsx.edit_keyframe", text="Edit Key")
        row.operator("xsx.delete_keyframe", text="Delete Key")
        layout.operator("xsx.play_pause", text="Play / Pause")


class XSX_PT_nla_editor(Panel):
    bl_label = "XSX Clip Layers"
    bl_idname = "XSX_PT_nla_editor"
    bl_space_type = 'NLA_EDITOR'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        XSX_PT_clips.draw(self, context)


class XSX_PT_text_editor(Panel):
    bl_label = "XSX Code Runner"
    bl_idname = "XSX_PT_text_editor"
    bl_space_type = 'TEXT_EDITOR'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        XSX_PT_code.draw(self, context)


CLASSES = (XSX_UL_assets, XSX_UL_shots, XSX_UL_jobs, XSX_MT_templates,
           XSX_MT_materials, XSX_MT_lighting, XSX_PT_project, XSX_PT_assets,
           XSX_PT_hierarchy, XSX_PT_viewport, XSX_PT_timeline, XSX_PT_clips,
           XSX_PT_rig, XSX_PT_camera, XSX_PT_material_lighting,
           XSX_PT_code, XSX_PT_render, XSX_PT_mesh, XSX_PT_desktop,
           XSX_PT_properties,
           XSX_PT_timeline_editor, XSX_PT_graph_editor, XSX_PT_nla_editor,
           XSX_PT_text_editor)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
