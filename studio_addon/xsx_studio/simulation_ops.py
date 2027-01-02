"""Simulation + audio operators: cloth, collision, rigid/soft body,
hair and emitter particles, VSE audio strips, and a bake manifest.

These apply Blender's real native systems (modifiers, particle
settings, rigid-body world, sequencer strips) with validated
settings -- XSX does not ship a custom solver, and nothing here
pretends otherwise.  Re-running an operator on the same object
updates the existing XSX-named modifier/system instead of stacking
duplicates, so settings stay editable from the redo panel.

The bake manifest operator hashes every simulation setup in the
scene (modifier/particle/rigid settings + frame range) into a JSON
file and diffs it against the previous manifest, which is the
invalidation signal: entries whose hash moved need a re-bake.  It
records and compares; baking itself stays Blender's point-cache /
rigid-body bake, driven by the artist or a backend script.
"""
import hashlib
import json
import math
import os

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty,
                       IntProperty, StringProperty)
from bpy.types import Operator, Panel


def _active_mesh(context):
    obj = context.view_layer.objects.active
    if obj is None or obj.type != 'MESH':
        return None
    return obj


def _modifier(obj, name, mod_type):
    """Existing XSX modifier of this type, or a new one."""
    for mod in obj.modifiers:
        if mod.name == name and mod.type == mod_type:
            return mod
    return obj.modifiers.new(name, mod_type)


class _MeshOperator(Operator):
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _active_mesh(context) is not None

    def _fail(self, message):
        self.report({'ERROR'}, message)
        return {'CANCELLED'}


class XSX_OT_add_cloth(_MeshOperator):
    bl_idname = "xsx.add_cloth"
    bl_label = "Add / Update Cloth"
    quality: IntProperty(name="Quality Steps", default=5, min=1, max=20)
    mass: FloatProperty(name="Mass (kg)", default=0.3, min=0.001)
    tension_stiffness: FloatProperty(name="Tension Stiffness",
                                     default=15.0, min=0.0)
    compression_stiffness: FloatProperty(name="Compression Stiffness",
                                         default=15.0, min=0.0)
    shear_stiffness: FloatProperty(name="Shear Stiffness",
                                   default=5.0, min=0.0)
    bending_stiffness: FloatProperty(name="Bending Stiffness",
                                     default=0.5, min=0.0)
    air_damping: FloatProperty(name="Air Damping", default=1.0, min=0.0)
    pin_group: StringProperty(name="Pin Vertex Group", default="")
    self_collision: BoolProperty(name="Self Collision", default=False)
    collision_quality: IntProperty(name="Collision Quality", default=2,
                                   min=1, max=20)

    def execute(self, context):
        obj = _active_mesh(context)
        if self.pin_group and self.pin_group not in obj.vertex_groups:
            return self._fail(
                "pin vertex group %r does not exist on %s"
                % (self.pin_group, obj.name))
        mod = _modifier(obj, "XSX Cloth", 'CLOTH')
        settings = mod.settings
        settings.quality = self.quality
        settings.mass = self.mass
        settings.tension_stiffness = self.tension_stiffness
        settings.compression_stiffness = self.compression_stiffness
        settings.shear_stiffness = self.shear_stiffness
        settings.bending_stiffness = self.bending_stiffness
        settings.air_damping = self.air_damping
        settings.vertex_group_mass = self.pin_group
        mod.collision_settings.use_self_collision = self.self_collision
        mod.collision_settings.collision_quality = self.collision_quality
        mod.point_cache.frame_start = context.scene.frame_start
        mod.point_cache.frame_end = context.scene.frame_end
        self.report({'INFO'}, "Cloth on %s (quality %d)"
                    % (obj.name, self.quality))
        return {'FINISHED'}


class XSX_OT_add_collision(_MeshOperator):
    bl_idname = "xsx.add_collision"
    bl_label = "Add / Update Collision"
    thickness_outer: FloatProperty(name="Outer Thickness", default=0.02,
                                   min=0.0)
    thickness_inner: FloatProperty(name="Inner Thickness", default=0.02,
                                   min=0.0)
    cloth_friction: FloatProperty(name="Cloth Friction", default=5.0,
                                  min=0.0)
    damping: FloatProperty(name="Damping", default=0.0, min=0.0, max=1.0)
    use_particle_kill: BoolProperty(name="Kill Particles", default=False)

    def execute(self, context):
        obj = _active_mesh(context)
        mod = _modifier(obj, "XSX Collision", 'COLLISION')
        mod.settings.thickness_outer = self.thickness_outer
        mod.settings.thickness_inner = self.thickness_inner
        mod.settings.cloth_friction = self.cloth_friction
        mod.settings.damping = self.damping
        mod.settings.use_particle_kill = self.use_particle_kill
        self.report({'INFO'}, "Collision on %s" % obj.name)
        return {'FINISHED'}


class XSX_OT_add_soft_body(_MeshOperator):
    bl_idname = "xsx.add_soft_body"
    bl_label = "Add / Update Soft Body"
    mass: FloatProperty(name="Mass", default=1.0, min=0.001)
    goal_stiffness: FloatProperty(name="Goal Stiffness", default=0.7,
                                  min=0.0, max=1.0)
    pull: FloatProperty(name="Pull", default=0.5, min=0.0, max=1.0)
    push: FloatProperty(name="Push", default=0.5, min=0.0, max=1.0)
    bend: FloatProperty(name="Bend", default=0.5, min=0.0, max=10.0)
    damping: FloatProperty(name="Damping", default=0.5, min=0.0)
    speed: FloatProperty(name="Speed", default=1.0, min=0.01)
    self_collision: BoolProperty(name="Self Collision", default=False)
    pin_group: StringProperty(name="Goal Vertex Group", default="")

    def execute(self, context):
        obj = _active_mesh(context)
        if self.pin_group and self.pin_group not in obj.vertex_groups:
            return self._fail(
                "goal vertex group %r does not exist on %s"
                % (self.pin_group, obj.name))
        mod = _modifier(obj, "XSX Soft Body", 'SOFT_BODY')
        settings = mod.settings
        settings.mass = self.mass
        settings.goal_default = self.goal_stiffness
        settings.use_goal = True
        settings.vertex_group_goal = self.pin_group
        settings.pull = self.pull
        settings.push = self.push
        settings.bend = self.bend
        settings.damping = self.damping
        settings.speed = self.speed
        settings.use_self_collision = self.self_collision
        mod.point_cache.frame_start = context.scene.frame_start
        mod.point_cache.frame_end = context.scene.frame_end
        self.report({'INFO'}, "Soft body on %s" % obj.name)
        return {'FINISHED'}


class XSX_OT_add_rigid_body(_MeshOperator):
    bl_idname = "xsx.add_rigid_body"
    bl_label = "Add / Update Rigid Body"
    body_type: EnumProperty(name="Type", items=[
        ('ACTIVE', "Active", ""), ('PASSIVE', "Passive", "")],
        default='ACTIVE')
    mass: FloatProperty(name="Mass (kg)", default=1.0, min=0.001)
    friction: FloatProperty(name="Friction", default=0.5, min=0.0)
    restitution: FloatProperty(name="Restitution", default=0.1,
                               min=0.0, max=1.0)
    collision_shape: EnumProperty(name="Shape", items=[
        ('BOX', "Box", ""), ('SPHERE', "Sphere", ""),
        ('CAPSULE', "Capsule", ""), ('CYLINDER', "Cylinder", ""),
        ('CONE', "Cone", ""), ('CONVEX_HULL', "Convex Hull", ""),
        ('MESH', "Mesh", "")], default='CONVEX_HULL')
    linear_damping: FloatProperty(name="Linear Damping", default=0.04,
                                  min=0.0, max=1.0)
    angular_damping: FloatProperty(name="Angular Damping", default=0.1,
                                   min=0.0, max=1.0)
    collision_margin: FloatProperty(name="Collision Margin",
                                    default=0.04, min=0.0, max=1.0)
    kinematic: BoolProperty(name="Animated (Kinematic)", default=False)
    start_deactivated: BoolProperty(name="Start Deactivated",
                                    default=False)

    def execute(self, context):
        obj = _active_mesh(context)
        scene = context.scene
        if scene.rigidbody_world is None:
            bpy.ops.rigidbody.world_add()
            world = scene.rigidbody_world
            world.point_cache.frame_start = scene.frame_start
            world.point_cache.frame_end = scene.frame_end
        if obj.rigid_body is None:
            for other in context.view_layer.objects:
                other.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj
            bpy.ops.rigidbody.object_add()
        body = obj.rigid_body
        body.type = self.body_type
        body.mass = self.mass
        body.friction = self.friction
        body.restitution = self.restitution
        body.collision_shape = self.collision_shape
        body.linear_damping = self.linear_damping
        body.angular_damping = self.angular_damping
        body.use_margin = True
        body.collision_margin = self.collision_margin
        body.kinematic = self.kinematic
        body.use_start_deactivated = self.start_deactivated
        self.report({'INFO'}, "Rigid body (%s) on %s"
                    % (self.body_type.lower(), obj.name))
        return {'FINISHED'}


def _particle_system(obj, name):
    """Existing XSX particle system, or a new one with its own
    settings datablock (never Blender's shared default)."""
    for mod in obj.modifiers:
        if mod.type == 'PARTICLE_SYSTEM' \
                and mod.particle_system.name == name:
            return mod.particle_system
    mod = obj.modifiers.new(name, 'PARTICLE_SYSTEM')
    system = mod.particle_system
    system.name = name
    system.settings.name = name + " Settings"
    return system


class XSX_OT_add_hair(_MeshOperator):
    bl_idname = "xsx.add_hair"
    bl_label = "Add / Update Hair Particles"
    count: IntProperty(name="Hair Count", default=1000, min=1,
                       max=1000000)
    length: FloatProperty(name="Length (m)", default=0.25, min=0.001)
    segments: IntProperty(name="Segments", default=5, min=1, max=64)
    children: IntProperty(name="Children per Hair", default=0, min=0)
    child_length: FloatProperty(name="Child Length", default=1.0,
                                min=0.0, max=1.0)
    clump: FloatProperty(name="Clump", default=0.0, min=-1.0, max=1.0)
    roughness: FloatProperty(name="Roughness", default=0.0, min=0.0)
    dynamics: BoolProperty(name="Hair Dynamics", default=False)
    seed: IntProperty(name="Seed", default=0)

    def execute(self, context):
        obj = _active_mesh(context)
        system = _particle_system(obj, "XSX Hair")
        settings = system.settings
        settings.type = 'HAIR'
        settings.count = self.count
        settings.hair_length = self.length
        settings.hair_step = self.segments
        settings.render_type = 'PATH'
        settings.use_hair_bspline = True
        settings.child_type = 'INTERPOLATED' if self.children else 'NONE'
        settings.rendered_child_count = self.children
        settings.child_length = self.child_length
        settings.clump_factor = self.clump
        settings.roughness_1 = self.roughness
        system.use_hair_dynamics = self.dynamics
        system.seed = self.seed
        system.point_cache.frame_start = context.scene.frame_start
        system.point_cache.frame_end = context.scene.frame_end
        self.report({'INFO'}, "Hair (%d strands) on %s"
                    % (self.count, obj.name))
        return {'FINISHED'}


class XSX_OT_add_particles(_MeshOperator):
    bl_idname = "xsx.add_particles"
    bl_label = "Add / Update Particle Emitter"
    count: IntProperty(name="Count", default=1000, min=1, max=1000000)
    lifetime: FloatProperty(name="Lifetime (frames)", default=50.0,
                            min=0.1)
    velocity: FloatProperty(name="Normal Velocity", default=1.0,
                            min=0.0)
    velocity_random: FloatProperty(name="Velocity Random", default=0.2,
                                   min=0.0, max=1.0)
    size: FloatProperty(name="Particle Size", default=0.05, min=0.001)
    gravity_factor: FloatProperty(name="Gravity Factor", default=1.0)
    damping: FloatProperty(name="Damping", default=0.0, min=0.0, max=1.0)
    drag: FloatProperty(name="Drag", default=0.0, min=0.0, max=1.0)
    brownian: FloatProperty(name="Brownian", default=0.0, min=0.0)
    frame_start: IntProperty(name="Emit Start Frame", default=1)
    frame_end: IntProperty(name="Emit End Frame", default=250)
    seed: IntProperty(name="Seed", default=0)

    def execute(self, context):
        if self.frame_end < self.frame_start:
            return self._fail("emit end frame before start frame")
        obj = _active_mesh(context)
        system = _particle_system(obj, "XSX Particles")
        settings = system.settings
        settings.type = 'EMITTER'
        settings.count = self.count
        settings.lifetime = self.lifetime
        settings.normal_factor = self.velocity
        settings.factor_random = self.velocity_random
        settings.particle_size = self.size
        settings.effector_weights.gravity = self.gravity_factor
        settings.damping = self.damping
        settings.drag_factor = self.drag
        settings.brownian_factor = self.brownian
        settings.frame_start = self.frame_start
        settings.frame_end = self.frame_end
        settings.render_type = 'HALO'
        system.seed = self.seed
        system.point_cache.frame_start = context.scene.frame_start
        system.point_cache.frame_end = context.scene.frame_end
        self.report({'INFO'}, "Particle emitter (%d) on %s"
                    % (self.count, obj.name))
        return {'FINISHED'}


class XSX_OT_add_wind(Operator):
    """Wind force field (affects cloth/hair/particles/soft body)."""
    bl_idname = "xsx.add_wind"
    bl_label = "Add / Update Wind"
    bl_options = {'REGISTER', 'UNDO'}
    strength: FloatProperty(name="Strength", default=5.0, min=0.0)
    noise: FloatProperty(name="Noise", default=0.0, min=0.0)
    flow: FloatProperty(name="Flow", default=0.0, min=0.0)
    seed: IntProperty(name="Seed", default=0)

    def execute(self, context):
        wind = bpy.data.objects.get("XSX_Wind")
        if wind is None or wind.field is None \
                or wind.field.type != 'WIND':
            bpy.ops.object.effector_add(type='WIND', location=(0, 0, 1))
            wind = context.view_layer.objects.active
            wind.name = "XSX_Wind"
        wind.field.strength = self.strength
        wind.field.noise = self.noise
        wind.field.flow = self.flow
        wind.field.seed = self.seed
        self.report({'INFO'}, "Wind strength %.2f (rotate XSX_Wind to "
                    "aim it)" % self.strength)
        return {'FINISHED'}


class XSX_OT_sim_bake(Operator):
    """Bake / invalidate / rebake point caches (scene-wide, as
    Blender's ptcache operators are).  Status is reported from the
    actual cache state, never assumed."""
    bl_idname = "xsx.sim_bake"
    bl_label = "Simulation Bake"
    bl_options = {'REGISTER'}
    action: EnumProperty(name="Action", items=[
        ('STATUS', "Status", ""), ('BAKE', "Bake", ""),
        ('INVALIDATE', "Invalidate (free bake)", ""),
        ('REBAKE', "Rebake", "")], default='STATUS')

    def execute(self, context):
        try:
            if self.action in ('INVALIDATE', 'REBAKE'):
                bpy.ops.ptcache.free_bake_all()
            if self.action in ('BAKE', 'REBAKE'):
                bpy.ops.ptcache.bake_all()
        except RuntimeError as exc:
            self.report({'ERROR'}, "Point-cache %s failed: %s"
                        % (self.action.lower(), exc))
            return {'CANCELLED'}
        caches = []
        for obj in context.scene.objects:
            for mod in getattr(obj, "modifiers", []):
                cache = getattr(mod, "point_cache", None)
                if cache is None and mod.type == 'PARTICLE_SYSTEM':
                    cache = mod.particle_system.point_cache
                if cache is not None:
                    caches.append(cache)
        world = context.scene.rigidbody_world
        if world is not None:
            caches.append(world.point_cache)
        baked = sum(1 for c in caches if c.is_baked)
        context.scene["xsx_sim_bake_status"] = (
            "%s: %d/%d caches baked"
            % (self.action.lower(), baked, len(caches)))
        self.report({'INFO'}, context.scene["xsx_sim_bake_status"])
        return {'FINISHED'}


class XSX_OT_add_audio_clip(Operator):
    """Place an audio file on the sequencer timeline as a sound
    strip, trimmed/gained/panned like a core AudioClipSpec."""
    bl_idname = "xsx.add_audio_clip"
    bl_label = "Add Audio Clip (Sequencer)"
    bl_options = {'REGISTER', 'UNDO'}
    filepath: StringProperty(name="Audio File", subtype='FILE_PATH')
    name: StringProperty(name="Clip Name", default="XSX Audio")
    channel: IntProperty(name="Channel", default=1, min=1, max=128)
    frame_start: IntProperty(name="Start Frame", default=1)
    source_in_seconds: FloatProperty(name="Source In (s)", default=0.0,
                                     min=0.0)
    duration_seconds: FloatProperty(
        name="Duration (s, 0 = full)", default=0.0, min=0.0)
    gain_db: FloatProperty(name="Gain (dB)", default=0.0,
                           min=-60.0, max=24.0)
    pan: FloatProperty(name="Pan", default=0.0, min=-1.0, max=1.0)
    muted: BoolProperty(name="Muted", default=False)

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        if not self.filepath or not os.path.isfile(path):
            self.report({'ERROR'}, "audio file not found: %r" % self.filepath)
            return {'CANCELLED'}
        scene = context.scene
        if scene.sequence_editor is None:
            scene.sequence_editor_create()
        strips = scene.sequence_editor.strips
        fps = scene.render.fps / scene.render.fps_base
        trim_frames = int(round(self.source_in_seconds * fps))
        # frame_offset_start shifts the final start, so create the
        # strip earlier by the trim to land on frame_start.
        strip = strips.new_sound(self.name, path, self.channel,
                                 self.frame_start - trim_frames)
        if trim_frames:
            strip.frame_offset_start = trim_frames
        if self.duration_seconds > 0:
            wanted = int(round(self.duration_seconds * fps))
            excess = strip.frame_final_duration - wanted
            if excess > 0:
                strip.frame_offset_end = excess
        strip.volume = math.pow(10.0, self.gain_db / 20.0)
        strip.pan = self.pan
        strip.mute = self.muted
        self.report({'INFO'}, "Audio clip %r at frame %d (channel %d)"
                    % (strip.name, strip.frame_final_start, self.channel))
        return {'FINISHED'}


# ---------------------------------------------------------- bake manifest
def _settings_snapshot(struct, attrs):
    out = {}
    for attr in attrs:
        value = getattr(struct, attr, None)
        if isinstance(value, (bool, int, float, str)):
            out[attr] = value
    return out


def scene_simulation_entries(scene):
    """Every simulation setup in the scene with a settings hash."""
    entries = []
    frame_range = [scene.frame_start, scene.frame_end]
    for obj in scene.objects:
        field = getattr(obj, "field", None)
        if field is not None and field.type == 'WIND':
            entries.append({
                "id": "wind:%s" % obj.name, "object": obj.name,
                "kind": "wind", "frame_range": frame_range,
                "settings": _settings_snapshot(field, (
                    "strength", "noise", "flow", "seed")),
                "location": [float(v) for v in obj.location],
                "rotation_euler": [float(v)
                                   for v in obj.rotation_euler]})
        if obj.rigid_body is not None:
            entries.append({
                "id": "rigid:%s" % obj.name, "object": obj.name,
                "kind": "rigid", "frame_range": frame_range,
                "settings": _settings_snapshot(obj.rigid_body, (
                    "type", "mass", "friction", "restitution",
                    "collision_shape", "linear_damping",
                    "angular_damping", "collision_margin", "kinematic",
                    "use_start_deactivated"))})
        for mod in obj.modifiers:
            if mod.type == 'CLOTH':
                entries.append({
                    "id": "cloth:%s" % obj.name, "object": obj.name,
                    "kind": "cloth", "frame_range": frame_range,
                    "settings": _settings_snapshot(mod.settings, (
                        "quality", "mass", "tension_stiffness",
                        "compression_stiffness", "shear_stiffness",
                        "bending_stiffness", "air_damping",
                        "vertex_group_mass")),
                    "self_collision":
                        mod.collision_settings.use_self_collision})
            elif mod.type == 'SOFT_BODY':
                entries.append({
                    "id": "soft:%s" % obj.name, "object": obj.name,
                    "kind": "soft", "frame_range": frame_range,
                    "settings": _settings_snapshot(mod.settings, (
                        "mass", "goal_default", "pull", "push", "bend",
                        "damping", "speed", "use_self_collision"))})
            elif mod.type == 'FLUID':
                entries.append({
                    "id": "fluid:%s" % obj.name, "object": obj.name,
                    "kind": "fluid", "frame_range": frame_range,
                    "fluid_type": getattr(mod, "fluid_type", None),
                    "settings": _settings_snapshot(
                        getattr(mod, "domain_settings", mod), (
                            "resolution_max", "viscosity_base",
                            "surface_tension"))})
            elif mod.type == 'PARTICLE_SYSTEM':
                system = mod.particle_system
                settings = system.settings
                entries.append({
                    "id": "particles:%s:%s" % (obj.name, system.name),
                    "object": obj.name,
                    "kind": "hair" if settings.type == 'HAIR'
                            else "particles",
                    "frame_range": frame_range, "seed": system.seed,
                    "settings": _settings_snapshot(settings, (
                        "type", "count", "lifetime", "hair_length",
                        "hair_step", "normal_factor", "particle_size",
                        "frame_start", "frame_end", "render_type",
                        "rendered_child_count"))})
    for entry in entries:
        payload = json.dumps(entry, sort_keys=True).encode("utf-8")
        entry["spec_hash"] = hashlib.sha256(payload).hexdigest()
    entries.sort(key=lambda e: e["id"])
    return entries


class XSX_OT_sim_bake_manifest(Operator):
    """Write the simulation bake manifest JSON and report which
    entries changed since the previous manifest (need re-bake)."""
    bl_idname = "xsx.sim_bake_manifest"
    bl_label = "Write Simulation Bake Manifest"
    bl_options = {'REGISTER'}
    filepath: StringProperty(name="Manifest Path", subtype='FILE_PATH',
                             default="")

    def execute(self, context):
        scene = context.scene
        path = self.filepath
        if not path:
            root = getattr(scene.xsx, "project_root", "") \
                if hasattr(scene, "xsx") else ""
            if root:
                path = os.path.join(bpy.path.abspath(root),
                                    "sim_bake_manifest.json")
            elif bpy.data.filepath:
                path = os.path.join(
                    os.path.dirname(bpy.data.filepath),
                    "sim_bake_manifest.json")
            else:
                self.report({'ERROR'},
                            "no manifest path: set filepath, a project "
                            "root, or save the .blend first")
                return {'CANCELLED'}
        path = bpy.path.abspath(path)
        previous = {}
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    previous = {e["id"]: e.get("spec_hash")
                                for e in json.load(handle).get(
                                    "entries", [])}
            except (OSError, ValueError):
                previous = {}
        entries = scene_simulation_entries(scene)
        current = {e["id"]: e["spec_hash"] for e in entries}
        diff = {
            "added": sorted(set(current) - set(previous)),
            "removed": sorted(set(previous) - set(current)),
            "changed": sorted(eid for eid in set(current) & set(previous)
                              if current[eid] != previous[eid]),
            "unchanged": sorted(
                eid for eid in set(current) & set(previous)
                if current[eid] == previous[eid]),
        }
        manifest = {"format": "xsx-blender-sim-bake-manifest",
                    "version": 1, "scene": scene.name,
                    "frame_start": scene.frame_start,
                    "frame_end": scene.frame_end,
                    "entries": entries, "diff_from_previous": diff}
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, sort_keys=True, indent=2)
        os.replace(tmp, path)
        scene["xsx_sim_bake_manifest"] = path
        scene["xsx_sim_bake_diff"] = json.dumps(diff)
        self.report({'INFO'},
                    "Bake manifest: %d entries, %d changed, %d added, "
                    "%d removed -> %s"
                    % (len(entries), len(diff["changed"]),
                       len(diff["added"]), len(diff["removed"]), path))
        return {'FINISHED'}


class XSX_PT_simulation(Panel):
    bl_idname = "XSX_PT_simulation"
    bl_label = "XSX Simulation / Audio"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "XSX Studio"

    def draw(self, context):
        layout = self.layout
        obj = context.view_layer.objects.active
        layout.label(text="Active: %s" % (obj.name if obj else "none"))
        col = layout.column(align=True)
        col.operator("xsx.add_cloth")
        col.operator("xsx.add_collision")
        col.operator("xsx.add_soft_body")
        col.operator("xsx.add_rigid_body")
        col.operator("xsx.add_hair")
        col.operator("xsx.add_particles")
        col.operator("xsx.add_wind")
        layout.separator()
        row = layout.row(align=True)
        for action, label in (('STATUS', "Cache Status"),
                              ('BAKE', "Bake"),
                              ('INVALIDATE', "Invalidate"),
                              ('REBAKE', "Rebake")):
            op = row.operator("xsx.sim_bake", text=label)
            op.action = action
        layout.operator("xsx.add_audio_clip")
        layout.operator("xsx.sim_bake_manifest")


CLASSES = (XSX_OT_add_cloth, XSX_OT_add_collision, XSX_OT_add_soft_body,
           XSX_OT_add_rigid_body, XSX_OT_add_hair, XSX_OT_add_particles,
           XSX_OT_add_wind, XSX_OT_sim_bake,
           XSX_OT_add_audio_clip, XSX_OT_sim_bake_manifest,
           XSX_PT_simulation)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
