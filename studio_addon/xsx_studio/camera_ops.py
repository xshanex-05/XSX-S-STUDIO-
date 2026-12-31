"""Camera / shot editor: shots, timeline-marker camera binding,
lens and dolly keyframes, orbit rigs for product/vehicle work."""
import math

import bpy
from bpy.props import FloatProperty, IntProperty, StringProperty
from bpy.types import Operator
from mathutils import Vector


def look_at(obj, target):
    direction = Vector(target) - obj.location
    if direction.length > 1e-6:
        obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def create_camera(context, name, location, target=(0, 0, 1.0), lens=50.0):
    data = bpy.data.cameras.new(name + "Data")
    data.lens = lens
    data.clip_start = 0.05
    data.clip_end = 200.0
    cam = bpy.data.objects.new(name, data)
    context.scene.collection.objects.link(cam)
    cam.location = location
    look_at(cam, target)
    cam.xsx.role = 'CAMERA'
    return cam


def bind_shot_marker(scene, shot):
    """(Re)bind the timeline marker for a shot to its camera."""
    marker_name = "XSX_" + shot.name
    marker = scene.timeline_markers.get(marker_name)
    if marker is None:
        marker = scene.timeline_markers.new(marker_name, frame=shot.frame_start)
    marker.frame = shot.frame_start
    cam = bpy.data.objects.get(shot.camera_name)
    if cam is not None:
        marker.camera = cam
    return marker


class XSX_OT_create_shot(Operator):
    bl_idname = "xsx.create_shot"
    bl_label = "Create Shot"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Shot Name", default="Shot_01")
    frame_start: IntProperty(name="Start", default=1, min=1)
    frame_end: IntProperty(name="End", default=24, min=1)
    lens: FloatProperty(name="Lens (mm)", default=50.0, min=8.0, max=300.0)
    distance: FloatProperty(name="Distance", default=4.2, min=0.2)
    height: FloatProperty(name="Height", default=1.6)
    angle_deg: FloatProperty(name="Angle (deg)", default=0.0)
    target_z: FloatProperty(name="Target Height", default=1.0)

    def execute(self, context):
        scene = context.scene
        angle = math.radians(self.angle_deg)
        location = (self.distance * math.sin(angle),
                    -self.distance * math.cos(angle), self.height)
        cam = create_camera(context, "XSX_Cam_" + self.name, location,
                            target=(0, 0, self.target_z), lens=self.lens)
        shot = scene.xsx.shots.add()
        shot.name = self.name
        shot.camera_name = cam.name
        shot.frame_start = self.frame_start
        shot.frame_end = self.frame_end
        shot.lens = self.lens
        scene.xsx.shot_index = len(scene.xsx.shots) - 1
        bind_shot_marker(scene, shot)
        scene.camera = cam
        self.report({'INFO'}, "Shot %s camera %s frames %d-%d"
                    % (shot.name, cam.name, shot.frame_start, shot.frame_end))
        return {'FINISHED'}


class XSX_OT_activate_shot(Operator):
    bl_idname = "xsx.activate_shot"
    bl_label = "Activate Shot"
    bl_options = {'REGISTER', 'UNDO'}
    index: IntProperty(name="Shot Index", default=-1)

    def execute(self, context):
        scene = context.scene
        index = self.index if self.index >= 0 else scene.xsx.shot_index
        if not (0 <= index < len(scene.xsx.shots)):
            self.report({'ERROR'}, "No shot at index %d" % index)
            return {'CANCELLED'}
        shot = scene.xsx.shots[index]
        cam = bpy.data.objects.get(shot.camera_name)
        if cam is None:
            self.report({'ERROR'}, "Shot camera %r missing" % shot.camera_name)
            return {'CANCELLED'}
        scene.xsx.shot_index = index
        scene.camera = cam
        bind_shot_marker(scene, shot)
        scene.frame_set(shot.frame_start)
        self.report({'INFO'}, "Shot %s active (camera %s, frame %d)"
                    % (shot.name, cam.name, shot.frame_start))
        return {'FINISHED'}


class XSX_OT_delete_shot(Operator):
    bl_idname = "xsx.delete_shot"
    bl_label = "Delete Shot"
    bl_options = {'REGISTER', 'UNDO'}
    index: IntProperty(name="Shot Index", default=-1)

    def execute(self, context):
        scene = context.scene
        index = self.index if self.index >= 0 else scene.xsx.shot_index
        if not (0 <= index < len(scene.xsx.shots)):
            return {'CANCELLED'}
        shot = scene.xsx.shots[index]
        marker = scene.timeline_markers.get("XSX_" + shot.name)
        if marker is not None:
            scene.timeline_markers.remove(marker)
        scene.xsx.shots.remove(index)
        scene.xsx.shot_index = max(0, min(scene.xsx.shot_index,
                                          len(scene.xsx.shots) - 1))
        return {'FINISHED'}


def _active_camera(context):
    cam = context.scene.camera
    active = context.view_layer.objects.active
    if active is not None and active.type == 'CAMERA':
        cam = active
    return cam


class XSX_OT_lens_keyframe(Operator):
    bl_idname = "xsx.lens_keyframe"
    bl_label = "Lens Keyframe"
    bl_options = {'REGISTER', 'UNDO'}
    lens: FloatProperty(name="Lens (mm)", default=50.0, min=8.0, max=300.0)
    frame: IntProperty(name="Frame (0=current)", default=0)

    def execute(self, context):
        cam = _active_camera(context)
        if cam is None:
            self.report({'ERROR'}, "No camera")
            return {'CANCELLED'}
        cam.data.lens = self.lens
        cam.data.keyframe_insert("lens",
                                 frame=self.frame or context.scene.frame_current)
        return {'FINISHED'}


class XSX_OT_dolly_keyframe(Operator):
    bl_idname = "xsx.dolly_keyframe"
    bl_label = "Dolly Keyframe"
    bl_options = {'REGISTER', 'UNDO'}
    distance: FloatProperty(name="Move (m, + = push in)", default=0.6)
    frame: IntProperty(name="Frame (0=current)", default=0)

    def execute(self, context):
        cam = _active_camera(context)
        if cam is None:
            self.report({'ERROR'}, "No camera")
            return {'CANCELLED'}
        forward = cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
        cam.location = cam.location + forward * self.distance
        cam.keyframe_insert("location",
                            frame=self.frame or context.scene.frame_current)
        return {'FINISHED'}


class XSX_OT_camera_orbit(Operator):
    bl_idname = "xsx.camera_orbit"
    bl_label = "Camera Orbit (product/vehicle)"
    bl_options = {'REGISTER', 'UNDO'}
    frame_start: IntProperty(name="Start", default=1, min=1)
    frame_end: IntProperty(name="End", default=24, min=2)
    radius: FloatProperty(name="Radius", default=5.0, min=0.3)
    height: FloatProperty(name="Height", default=1.8)
    target_z: FloatProperty(name="Target Height", default=0.8)
    turns: FloatProperty(name="Turns", default=0.5, min=0.01, max=4.0)
    keys: IntProperty(name="Keyframe Count", default=9, min=2, max=97)

    def execute(self, context):
        cam = _active_camera(context)
        if cam is None:
            cam = create_camera(context, "XSX_Cam_Orbit",
                                (0, -self.radius, self.height),
                                target=(0, 0, self.target_z))
            context.scene.camera = cam
        for i in range(self.keys):
            t = i / (self.keys - 1)
            frame = round(self.frame_start
                          + t * (self.frame_end - self.frame_start))
            angle = 2.0 * math.pi * self.turns * t
            cam.location = (self.radius * math.sin(angle),
                            -self.radius * math.cos(angle), self.height)
            look_at(cam, (0, 0, self.target_z))
            cam.keyframe_insert("location", frame=frame)
            cam.keyframe_insert("rotation_euler", frame=frame)
        context.scene.frame_set(self.frame_start)
        self.report({'INFO'}, "Orbit keyframed on %s (%d keys)"
                    % (cam.name, self.keys))
        return {'FINISHED'}


CLASSES = (XSX_OT_create_shot, XSX_OT_activate_shot, XSX_OT_delete_shot,
           XSX_OT_lens_keyframe, XSX_OT_dolly_keyframe, XSX_OT_camera_orbit)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
