"""Timeline/keyframe editing and NLA clip/layer editing.

Works with both legacy actions and Blender 4.4+/5.x slotted actions
(layer -> strip -> channelbag fcurves).
"""
import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator


def action_fcurves(action):
    if action is None:
        return []
    fcurves = getattr(action, "fcurves", None)
    if fcurves is not None:
        try:
            return list(fcurves)
        except Exception:
            pass
    result = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            bags = getattr(strip, "channelbags", None)
            if bags is not None:
                for bag in bags:
                    result.extend(list(bag.fcurves))
                continue
            channelbag = getattr(strip, "channelbag", None)
            if callable(channelbag):
                for slot in getattr(action, "slots", []):
                    bag = channelbag(slot)
                    if bag is not None:
                        result.extend(list(bag.fcurves))
            elif channelbag is not None:
                result.extend(list(channelbag.fcurves))
    return result


def all_fcurves(obj):
    """F-curves from the active action and every NLA strip action."""
    curves = []
    anim = obj.animation_data if obj else None
    if anim is None:
        return curves
    curves.extend(action_fcurves(anim.action))
    for track in anim.nla_tracks:
        for strip in track.strips:
            curves.extend(action_fcurves(strip.action))
    return curves


def keyframe_targets(context):
    """(object, data_path_prefix) pairs keyframe ops act on."""
    obj = context.view_layer.objects.active
    if obj is None:
        return []
    if obj.type == 'ARMATURE' and obj.pose:
        selected = [b for b in obj.pose.bones if b.select]
        bones = selected or [obj.pose.bones.get("root")] or list(obj.pose.bones[:1])
        return [(obj, 'pose.bones["%s"]' % b.name) for b in bones if b]
    return [(obj, "")]


class XSX_OT_insert_keyframe(Operator):
    bl_idname = "xsx.insert_keyframe"
    bl_label = "Insert Keyframe"
    bl_options = {'REGISTER', 'UNDO'}
    channel: EnumProperty(name="Channel", items=[
        ('LOC', "Location", ""), ('ROT', "Rotation", ""),
        ('SCALE', "Scale", ""), ('LOC_ROT', "Location + Rotation", ""),
        ('ALL', "Loc/Rot/Scale", "")], default='LOC_ROT')
    frame: IntProperty(name="Frame (0=current)", default=0)

    def execute(self, context):
        frame = self.frame or context.scene.frame_current
        paths = {'LOC': ("location",), 'ROT': ("rotation_euler",),
                 'SCALE': ("scale",),
                 'LOC_ROT': ("location", "rotation_euler"),
                 'ALL': ("location", "rotation_euler", "scale")}[self.channel]
        count = 0
        for obj, prefix in keyframe_targets(context):
            for path in paths:
                full = ("%s.%s" % (prefix, path)) if prefix else path
                try:
                    if obj.keyframe_insert(full, frame=frame):
                        count += 1
                except Exception:
                    pass
        if not count:
            self.report({'ERROR'}, "Nothing keyframed (select an object/bone)")
            return {'CANCELLED'}
        self.report({'INFO'}, "Inserted %d keyframe channel(s) at %d"
                    % (count, frame))
        return {'FINISHED'}


def _keys_at(obj, frame, tolerance=0.51):
    found = []
    for fcurve in all_fcurves(obj):
        for point in fcurve.keyframe_points:
            if abs(point.co.x - frame) <= tolerance:
                found.append((fcurve, point))
    return found


class XSX_OT_edit_keyframe(Operator):
    bl_idname = "xsx.edit_keyframe"
    bl_label = "Edit Keyframe at Current Frame"
    bl_options = {'REGISTER', 'UNDO'}
    # value=None sentinel is not possible in RNA; use flags.
    set_value: EnumProperty(name="Mode", items=[
        ('OFFSET', "Offset value by amount", ""),
        ('SET', "Set value", ""), ('MOVE', "Move in time only", "")],
        default='OFFSET')
    amount: FloatProperty(name="Amount", default=0.1)
    frame_offset: IntProperty(name="Move (frames)", default=0)
    interpolation: EnumProperty(name="Interpolation", items=[
        ('KEEP', "Keep", ""), ('CONSTANT', "Constant (stop-motion)", ""),
        ('LINEAR', "Linear", ""), ('BEZIER', "Bezier", "")], default='KEEP')

    def execute(self, context):
        obj = context.view_layer.objects.active
        if obj is None:
            return {'CANCELLED'}
        keys = _keys_at(obj, context.scene.frame_current)
        if not keys:
            self.report({'ERROR'}, "No keyframes at frame %d"
                        % context.scene.frame_current)
            return {'CANCELLED'}
        for fcurve, point in keys:
            if self.set_value == 'OFFSET':
                point.co.y += self.amount
            elif self.set_value == 'SET':
                point.co.y = self.amount
            if self.frame_offset:
                point.co.x += self.frame_offset
            if self.interpolation != 'KEEP':
                point.interpolation = self.interpolation
            fcurve.update()
        self.report({'INFO'}, "Edited %d keyframe(s)" % len(keys))
        return {'FINISHED'}


class XSX_OT_delete_keyframe(Operator):
    bl_idname = "xsx.delete_keyframe"
    bl_label = "Delete Keyframe at Current Frame"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.view_layer.objects.active
        if obj is None:
            return {'CANCELLED'}
        frame = context.scene.frame_current
        removed = 0
        for fcurve in all_fcurves(obj):
            for point in list(fcurve.keyframe_points):
                if abs(point.co.x - frame) <= 0.51:
                    fcurve.keyframe_points.remove(point, fast=True)
                    removed += 1
            fcurve.update()
        self.report({'INFO'}, "Deleted %d keyframe(s) at %d" % (removed, frame))
        return {'FINISHED'} if removed else {'CANCELLED'}


class XSX_OT_scrub(Operator):
    bl_idname = "xsx.scrub"
    bl_label = "Scrub Timeline"
    bl_options = {'REGISTER'}
    action: EnumProperty(name="Go", items=[
        ('PREV', "Previous Frame", ""), ('NEXT', "Next Frame", ""),
        ('START', "Start", ""), ('END', "End", ""),
        ('PREV_KEY', "Previous Key", ""), ('NEXT_KEY', "Next Key", "")],
        default='NEXT')
    step: IntProperty(name="Step", default=1, min=1)

    def execute(self, context):
        scene = context.scene
        frame = scene.frame_current
        if self.action == 'PREV':
            frame -= self.step
        elif self.action == 'NEXT':
            frame += self.step
        elif self.action == 'START':
            frame = scene.frame_start
        elif self.action == 'END':
            frame = scene.frame_end
        else:
            obj = context.view_layer.objects.active
            key_frames = sorted({round(p.co.x) for fc in all_fcurves(obj)
                                 for p in fc.keyframe_points}) if obj else []
            if self.action == 'PREV_KEY':
                earlier = [f for f in key_frames if f < frame]
                frame = earlier[-1] if earlier else frame
            else:
                later = [f for f in key_frames if f > frame]
                frame = later[0] if later else frame
        frame = max(scene.frame_start, min(scene.frame_end, frame))
        scene.frame_set(frame)
        return {'FINISHED'}


# ---------------------------------------------------------------- NLA clips

def ensure_animation_data(obj):
    if obj.animation_data is None:
        obj.animation_data_create()
    return obj.animation_data


class XSX_OT_push_clip_layer(Operator):
    bl_idname = "xsx.push_clip_layer"
    bl_label = "Push Action to NLA Clip Layer"
    bl_options = {'REGISTER', 'UNDO'}
    track_name: StringProperty(name="Track", default="XSX Layer")
    blend: EnumProperty(name="Blend", items=[
        ('REPLACE', "Replace", ""), ('ADD', "Additive", ""),
        ('SUBTRACT', "Subtract", ""), ('MULTIPLY', "Multiply", "")],
        default='ADD')
    frame_start: IntProperty(name="Strip Start (0=current)", default=0)

    def execute(self, context):
        obj = context.view_layer.objects.active
        anim = obj.animation_data if obj else None
        if anim is None or anim.action is None:
            self.report({'ERROR'}, "Active object has no action to push")
            return {'CANCELLED'}
        action = anim.action
        track = anim.nla_tracks.new()
        track.name = self.track_name
        start = self.frame_start or context.scene.frame_current
        strip = track.strips.new(action.name, start, action)
        strip.blend_type = self.blend
        strip.extrapolation = 'HOLD_FORWARD'
        # The strip now owns the animation; clear the active action so
        # the layer is what plays (standard NLA push-down behaviour).
        anim.action = None
        self.report({'INFO'}, "Clip layer %r (%s) at frame %d"
                    % (track.name, self.blend, start))
        return {'FINISHED'}


def active_strip(context):
    obj = context.view_layer.objects.active
    anim = obj.animation_data if obj else None
    if anim is None:
        return None, None
    for track in anim.nla_tracks:
        if track.is_solo or track.active:
            for strip in track.strips:
                if strip.active:
                    return track, strip
    for track in anim.nla_tracks:
        if track.strips:
            return track, track.strips[-1]
    return None, None


class XSX_OT_edit_clip(Operator):
    bl_idname = "xsx.edit_clip"
    bl_label = "Edit Clip (retime/reverse/loop/blend)"
    bl_options = {'REGISTER', 'UNDO'}
    use_scene_props: EnumProperty(name="Source", items=[
        ('SCENE', "Panel values", ""), ('OPERATOR', "Operator values", "")],
        default='SCENE')
    repeat: FloatProperty(name="Repeat / Loop", default=1.0, min=0.01)
    scale: FloatProperty(name="Retime Scale", default=1.0, min=0.01)
    influence: FloatProperty(name="Influence", default=1.0, min=0.0, max=1.0)
    reverse: EnumProperty(name="Reverse", items=[
        ('KEEP', "Keep", ""), ('ON', "Reverse", ""), ('OFF', "Forward", "")],
        default='KEEP')
    blend: EnumProperty(name="Blend", items=[
        ('KEEP', "Keep", ""), ('REPLACE', "Replace", ""),
        ('ADD', "Additive", ""), ('SUBTRACT', "Subtract", ""),
        ('MULTIPLY', "Multiply", "")], default='KEEP')

    def execute(self, context):
        track, strip = active_strip(context)
        if strip is None:
            self.report({'ERROR'}, "No NLA clip strip on active object")
            return {'CANCELLED'}
        if self.use_scene_props == 'SCENE':
            props = context.scene.xsx
            strip.repeat = props.clip_repeat
            strip.scale = props.clip_scale
            strip.influence = props.clip_influence
            strip.use_reverse = props.clip_reverse
            strip.blend_type = props.clip_blend
        else:
            strip.repeat = self.repeat
            strip.scale = self.scale
            strip.influence = self.influence
            if self.reverse != 'KEEP':
                strip.use_reverse = self.reverse == 'ON'
            if self.blend != 'KEEP':
                strip.blend_type = self.blend
        self.report({'INFO'}, "Clip %r repeat=%.2f scale=%.2f reverse=%s blend=%s"
                    % (strip.name, strip.repeat, strip.scale,
                       strip.use_reverse, strip.blend_type))
        return {'FINISHED'}


class XSX_OT_clip_track_toggle(Operator):
    bl_idname = "xsx.clip_track_toggle"
    bl_label = "Mute/Solo/Delete Clip Track"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[
        ('MUTE', "Toggle Mute", ""), ('SOLO', "Toggle Solo", ""),
        ('DELETE', "Delete Track", "")], default='MUTE')

    def execute(self, context):
        obj = context.view_layer.objects.active
        track, strip = active_strip(context)
        if track is None:
            self.report({'ERROR'}, "No NLA track")
            return {'CANCELLED'}
        if self.action == 'MUTE':
            track.mute = not track.mute
        elif self.action == 'SOLO':
            track.is_solo = not track.is_solo
        else:
            obj.animation_data.nla_tracks.remove(track)
        return {'FINISHED'}


CLASSES = (XSX_OT_insert_keyframe, XSX_OT_edit_keyframe,
           XSX_OT_delete_keyframe, XSX_OT_scrub, XSX_OT_push_clip_layer,
           XSX_OT_edit_clip, XSX_OT_clip_track_toggle)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
