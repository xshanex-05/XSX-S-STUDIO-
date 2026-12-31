"""Core operators: project lifecycle, asset browser, hierarchy,
viewport controls and timeline transport.

Project = a .blend plus a JSON manifest beside it (style/type, asset
registry, shots, render jobs). Save/reopen therefore persists the
whole studio state, which the acceptance workflow verifies.
"""
import json
import os

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator

from .workspace import create_workspace


def project_manifest(scene):
    props = scene.xsx
    return {
        "project_name": props.project_name,
        "project_type": props.project_type,
        "art_direction": props.art_direction,
        "animation_method": props.animation_method,
        "project_root": props.project_root,
        "workspace_name": props.workspace_name,
        "fps": scene.render.fps / scene.render.fps_base,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "character_name": props.character_name,
        "rig_name": props.rig_name,
        "assets": [{"name": a.name, "kind": a.kind, "path": a.path,
                    "object_name": a.object_name, "category": a.category}
                   for a in props.assets],
        "shots": [{"name": s.name, "camera_name": s.camera_name,
                   "frame_start": s.frame_start, "frame_end": s.frame_end,
                   "lens": s.lens} for s in props.shots],
        "render_jobs": [{"name": j.name, "kind": j.kind,
                         "frame_start": j.frame_start,
                         "frame_end": j.frame_end,
                         "resolution": [j.resolution_x, j.resolution_y],
                         "samples": j.samples, "output_dir": j.output_dir,
                         "status": j.status} for j in props.jobs],
        "objects": [o.name for o in scene.objects],
        "code_text_name": props.code_text_name,
        "export_path": props.export_path,
        "export_status": props.export_status,
    }


def write_manifest(scene, blend_path):
    manifest_path = os.path.splitext(blend_path)[0] + ".xsx.json"
    os.makedirs(os.path.dirname(os.path.abspath(manifest_path)),
                exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(project_manifest(scene), handle, indent=2)
    return manifest_path


def clear_scene(context):
    """Empty the current scene without a factory reset, so add-on
    registration and headless sessions survive project creation."""
    scene = context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)
    props = scene.xsx
    props.assets.clear()
    props.shots.clear()
    props.jobs.clear()
    props.rig_name = props.character_name = ""
    props.code_output = ""
    props.code_status = "not run"
    props.export_status = "not exported"
    scene.camera = None
    # Purge now-orphaned data blocks.
    for collection in (bpy.data.meshes, bpy.data.curves, bpy.data.armatures,
                       bpy.data.cameras, bpy.data.lights,
                       bpy.data.materials, bpy.data.actions,
                       bpy.data.texts):
        for block in list(collection):
            if block.users == 0:
                collection.remove(block)


class XSX_OT_create_project(Operator):
    bl_idname = "xsx.create_project"
    bl_label = "Create Project"
    bl_options = {'REGISTER'}
    name: StringProperty(name="Project Name", default="XSX Project")
    root: StringProperty(name="Project Root", subtype='DIR_PATH')
    project_type: EnumProperty(name="Type", items=[
        ('CHARACTER', "Character Animation", ""),
        ('PRODUCT', "Product / Vehicle", ""), ('CREATURE', "Creature", ""),
        ('MECHANICAL', "Mechanical", ""),
        ('MOTION_GRAPHICS', "Motion Graphics / 2D", ""),
        ('ARCHVIZ', "Scene / ArchViz", ""), ('CUSTOM', "Custom", "")],
        default='CHARACTER')
    art_direction: StringProperty(name="Art Direction",
                                  default="per-project")
    fps: IntProperty(name="FPS", default=24, min=1, max=120)
    frame_end: IntProperty(name="Duration (frames)", default=24, min=1)
    empty_scene: EnumProperty(name="Scene", items=[
        ('EMPTY', "Empty Scene", ""), ('KEEP', "Keep Current Scene", "")],
        default='EMPTY')

    def execute(self, context):
        if self.empty_scene == 'EMPTY':
            clear_scene(context)
        scene = bpy.context.scene
        props = scene.xsx
        props.project_name = self.name
        props.project_type = self.project_type
        props.art_direction = self.art_direction
        if self.root:
            root = bpy.path.abspath(self.root)
            props.project_root = root
            for sub in ("assets", "scenes", "renders", "scripts", "exports"):
                os.makedirs(os.path.join(root, sub), exist_ok=True)
        scene.render.fps = self.fps
        scene.render.fps_base = 1.0
        scene.frame_start = 1
        scene.frame_end = self.frame_end
        scene.frame_set(1)
        create_workspace(bpy.context, props.workspace_name)
        self.report({'INFO'}, "Project %r (%s) created" % (self.name,
                                                           self.project_type))
        return {'FINISHED'}


class XSX_OT_save_project(Operator):
    bl_idname = "xsx.save_project"
    bl_label = "Save Project"
    bl_options = {'REGISTER'}
    filepath: StringProperty(name="Blend Path (blank=current/root)",
                             subtype='FILE_PATH')

    def execute(self, context):
        path = self.filepath or bpy.data.filepath
        if not path and context.scene.xsx.project_root:
            path = os.path.join(bpy.path.abspath(context.scene.xsx.project_root),
                                "scenes", "project.blend")
        if not path:
            self.report({'ERROR'}, "Set a filepath or project root first")
            return {'CANCELLED'}
        path = bpy.path.abspath(path)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=path)
        manifest = write_manifest(bpy.context.scene, path)
        self.report({'INFO'}, "Saved %s + %s" % (path, manifest))
        return {'FINISHED'}


class XSX_OT_open_project(Operator):
    bl_idname = "xsx.open_project"
    bl_label = "Open Project"
    bl_options = {'REGISTER'}
    filepath: StringProperty(name="Blend Path", subtype='FILE_PATH')

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        if not os.path.exists(path):
            self.report({'ERROR'}, "Project file not found: %s" % path)
            return {'CANCELLED'}
        bpy.ops.wm.open_mainfile(filepath=path)
        scene = bpy.context.scene
        manifest_path = os.path.splitext(path)[0] + ".xsx.json"
        note = ""
        if os.path.exists(manifest_path):
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
            note = " manifest project=%r type=%s assets=%d" % (
                manifest.get("project_name"), manifest.get("project_type"),
                len(manifest.get("assets", [])))
        self.report({'INFO'}, "Opened %s%s" % (path, note))
        return {'FINISHED'}


# ------------------------------------------------------------------- assets

class XSX_OT_register_asset(Operator):
    bl_idname = "xsx.register_asset"
    bl_label = "Register Active as Asset"
    bl_options = {'REGISTER', 'UNDO'}
    category: StringProperty(name="Category/Collection", default="Assets")

    def execute(self, context):
        obj = context.view_layer.objects.active
        if obj is None:
            self.report({'ERROR'}, "No active object")
            return {'CANCELLED'}
        item = context.scene.xsx.assets.add()
        item.name = obj.name
        item.kind = 'OBJECT'
        item.object_name = obj.name
        item.category = self.category
        context.scene.xsx.asset_index = len(context.scene.xsx.assets) - 1
        return {'FINISHED'}


class XSX_OT_asset_select(Operator):
    bl_idname = "xsx.asset_select"
    bl_label = "Select Asset Object"
    bl_options = {'REGISTER', 'UNDO'}
    index: IntProperty(name="Asset Index", default=-1)

    def execute(self, context):
        assets = context.scene.xsx.assets
        index = context.scene.xsx.asset_index if self.index < 0 else self.index
        if not (0 <= index < len(assets)):
            return {'CANCELLED'}
        obj = bpy.data.objects.get(assets[index].object_name)
        if obj is None:
            self.report({'ERROR'}, "Asset object %r not in scene"
                        % assets[index].object_name)
            return {'CANCELLED'}
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj
        context.scene.xsx.asset_index = index
        return {'FINISHED'}


class XSX_OT_asset_organize(Operator):
    bl_idname = "xsx.asset_organize"
    bl_label = "Organize Asset into Collection"
    bl_options = {'REGISTER', 'UNDO'}
    category: StringProperty(name="Category/Collection", default="Assets")
    index: IntProperty(name="Asset Index", default=-1)

    def execute(self, context):
        assets = context.scene.xsx.assets
        index = context.scene.xsx.asset_index if self.index < 0 else self.index
        if not (0 <= index < len(assets)):
            return {'CANCELLED'}
        item = assets[index]
        item.category = self.category
        obj = bpy.data.objects.get(item.object_name)
        if obj is not None:
            collection = bpy.data.collections.get(self.category)
            if collection is None:
                collection = bpy.data.collections.new(self.category)
                context.scene.collection.children.link(collection)
            for parent in list(obj.users_collection):
                parent.objects.unlink(obj)
            collection.objects.link(obj)
        return {'FINISHED'}


class XSX_OT_asset_remove(Operator):
    bl_idname = "xsx.asset_remove"
    bl_label = "Remove Asset Entry"
    bl_options = {'REGISTER', 'UNDO'}
    index: IntProperty(name="Asset Index", default=-1)

    def execute(self, context):
        assets = context.scene.xsx.assets
        index = context.scene.xsx.asset_index if self.index < 0 else self.index
        if not (0 <= index < len(assets)):
            return {'CANCELLED'}
        assets.remove(index)
        context.scene.xsx.asset_index = max(
            0, min(context.scene.xsx.asset_index, len(assets) - 1))
        return {'FINISHED'}


# ---------------------------------------------------------------- hierarchy

class XSX_OT_select_object(Operator):
    bl_idname = "xsx.select_object"
    bl_label = "Select Object"
    bl_options = {'REGISTER', 'UNDO'}
    object_name: StringProperty(name="Object")

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        if obj is None:
            return {'CANCELLED'}
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {'FINISHED'}


class XSX_OT_parent_selected(Operator):
    bl_idname = "xsx.parent_selected"
    bl_label = "Parent Selected to Active"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        active = context.view_layer.objects.active
        if active is None:
            return {'CANCELLED'}
        for obj in context.selected_objects:
            if obj != active:
                obj.parent = active
                obj.matrix_parent_inverse = active.matrix_world.inverted()
        return {'FINISHED'}


class XSX_OT_unparent(Operator):
    bl_idname = "xsx.unparent"
    bl_label = "Unparent Selected (keep transform)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        for obj in context.selected_objects:
            matrix = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = matrix
        return {'FINISHED'}


class XSX_OT_toggle_hide(Operator):
    bl_idname = "xsx.toggle_hide"
    bl_label = "Toggle Hide"
    bl_options = {'REGISTER', 'UNDO'}
    object_name: StringProperty(name="Object (blank=active)")

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name) \
            or context.view_layer.objects.active
        if obj is None:
            return {'CANCELLED'}
        obj.hide_viewport = not obj.hide_viewport
        obj.hide_render = obj.hide_viewport
        return {'FINISHED'}


class XSX_OT_rename_object(Operator):
    bl_idname = "xsx.rename_object"
    bl_label = "Rename Active Object"
    bl_options = {'REGISTER', 'UNDO'}
    new_name: StringProperty(name="New Name")

    def execute(self, context):
        obj = context.view_layer.objects.active
        if obj is None or not self.new_name:
            return {'CANCELLED'}
        obj.name = self.new_name
        return {'FINISHED'}


class XSX_OT_duplicate_object(Operator):
    bl_idname = "xsx.duplicate_object"
    bl_label = "Duplicate Active Object"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.view_layer.objects.active is None:
            return {'CANCELLED'}
        bpy.ops.object.duplicate(linked=False)
        return {'FINISHED'}


class XSX_OT_delete_object(Operator):
    bl_idname = "xsx.delete_object"
    bl_label = "Delete Selected Objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if not context.selected_objects:
            return {'CANCELLED'}
        bpy.ops.object.delete(use_global=False)
        return {'FINISHED'}


# ----------------------------------------------------------------- viewport

def _view3d_areas(context):
    screen = getattr(context, "screen", None)
    if screen is None:
        return []
    return [a for a in screen.areas if a.type == 'VIEW_3D']


class XSX_OT_viewport_shading(Operator):
    bl_idname = "xsx.viewport_shading"
    bl_label = "Viewport Shading"
    bl_options = {'REGISTER'}
    mode: EnumProperty(name="Mode", items=[
        ('WIREFRAME', "Wireframe", ""), ('SOLID', "Solid", ""),
        ('MATERIAL', "Material Preview", ""), ('RENDERED', "Rendered", "")],
        default='MATERIAL')

    def execute(self, context):
        areas = _view3d_areas(context)
        for area in areas:
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.shading.type = self.mode
        self.report({'INFO'}, "Viewport shading %s on %d area(s); "
                    "preview renders come from the live scene"
                    % (self.mode, len(areas)))
        return {'FINISHED'}


class XSX_OT_viewport_overlays(Operator):
    bl_idname = "xsx.viewport_overlays"
    bl_label = "Toggle Viewport Overlays"
    bl_options = {'REGISTER'}

    def execute(self, context):
        for area in _view3d_areas(context):
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.overlay.show_overlays = not space.overlay.show_overlays
        return {'FINISHED'}


class XSX_OT_viewport_camera_view(Operator):
    bl_idname = "xsx.viewport_camera_view"
    bl_label = "Toggle Camera View"
    bl_options = {'REGISTER'}

    def execute(self, context):
        for area in _view3d_areas(context):
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region is None:
                continue
            try:
                with context.temp_override(area=area, region=region):
                    bpy.ops.view3d.view_camera()
                return {'FINISHED'}
            except Exception as exc:
                self.report({'ERROR'}, "Camera view unavailable: %s" % exc)
                return {'CANCELLED'}
        self.report({'ERROR'}, "No 3D viewport area (headless?)")
        return {'CANCELLED'}


class XSX_OT_viewport_frame(Operator):
    bl_idname = "xsx.viewport_frame"
    bl_label = "Frame Selected / All"
    bl_options = {'REGISTER'}
    mode: EnumProperty(name="Mode", items=[
        ('SELECTED', "Selected", ""), ('ALL', "All", "")], default='SELECTED')

    def execute(self, context):
        for area in _view3d_areas(context):
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region is None:
                continue
            try:
                with context.temp_override(area=area, region=region):
                    if self.mode == 'SELECTED':
                        bpy.ops.view3d.view_selected()
                    else:
                        bpy.ops.view3d.view_all()
                return {'FINISHED'}
            except Exception as exc:
                self.report({'ERROR'}, "Frame view unavailable: %s" % exc)
                return {'CANCELLED'}
        self.report({'ERROR'}, "No 3D viewport area (headless?)")
        return {'CANCELLED'}


# ----------------------------------------------------------------- timeline

class XSX_OT_play_pause(Operator):
    bl_idname = "xsx.play_pause"
    bl_label = "Play / Pause"
    bl_options = {'REGISTER'}

    def execute(self, context):
        screen = getattr(context, "screen", None)
        playing = bool(screen and getattr(screen, "is_animation_playing", False))
        try:
            if playing:
                bpy.ops.screen.animation_cancel(restore_frame=False)
            else:
                bpy.ops.screen.animation_play()
        except Exception as exc:
            # Headless: no playback clock. Scrubbing still evaluates the
            # live scene frame by frame (xsx.scrub / frame_set).
            self.report({'WARNING'}, "Playback unavailable here (%s); "
                        "use scrub" % exc)
            return {'CANCELLED'}
        return {'FINISHED'}


class XSX_OT_set_timeline(Operator):
    bl_idname = "xsx.set_timeline"
    bl_label = "Set FPS / Duration"
    bl_options = {'REGISTER', 'UNDO'}
    fps: IntProperty(name="FPS", default=24, min=1, max=120)
    frame_start: IntProperty(name="Start Frame", default=1, min=1)
    frame_end: IntProperty(name="End Frame", default=24, min=1)

    def execute(self, context):
        scene = context.scene
        scene.render.fps = self.fps
        scene.render.fps_base = 1.0
        scene.frame_start = self.frame_start
        scene.frame_end = max(self.frame_start, self.frame_end)
        return {'FINISHED'}


CLASSES = (XSX_OT_create_project, XSX_OT_save_project, XSX_OT_open_project,
           XSX_OT_register_asset, XSX_OT_asset_select, XSX_OT_asset_organize,
           XSX_OT_asset_remove, XSX_OT_select_object, XSX_OT_parent_selected,
           XSX_OT_unparent, XSX_OT_toggle_hide, XSX_OT_rename_object,
           XSX_OT_duplicate_object, XSX_OT_delete_object,
           XSX_OT_viewport_shading, XSX_OT_viewport_overlays,
           XSX_OT_viewport_camera_view, XSX_OT_viewport_frame,
           XSX_OT_play_pause, XSX_OT_set_timeline)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
