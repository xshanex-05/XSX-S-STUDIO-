"""Material + lighting presets, per project art direction.

Presets span realistic PBR, anime toon, flat motion-graphics, product
studio, sci-fi emissive, clay/felt miniature and glass/metal basics.
They are starting points a project restyles; the studio itself has no
fixed look.
"""
import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator
from mathutils import Vector

from .camera_ops import look_at

# preset -> principled settings (+ optional node extras)
PRESETS = {
    'REALISTIC_PBR': dict(base=(0.45, 0.36, 0.30, 1), roughness=0.55,
                          metallic=0.0, specular=0.5),
    'SKIN': dict(base=(0.80, 0.58, 0.47, 1), roughness=0.62, metallic=0.0,
                 subsurface=0.35),
    'ANIME_TOON': dict(base=(0.25, 0.55, 0.95, 1), roughness=0.9,
                       metallic=0.0, toon=True),
    'FLAT_MOTION': dict(base=(0.95, 0.45, 0.15, 1), roughness=1.0,
                        metallic=0.0, emission_strength=0.35),
    'PRODUCT_GLOSS': dict(base=(0.08, 0.08, 0.10, 1), roughness=0.12,
                          metallic=0.1, clearcoat=1.0),
    'SCIFI_EMISSIVE': dict(base=(0.05, 0.07, 0.10, 1), roughness=0.35,
                           metallic=0.6, emission=(0.1, 0.8, 1.0, 1),
                           emission_strength=2.5),
    'CLAY': dict(base=(0.72, 0.55, 0.42, 1), roughness=0.95, metallic=0.0,
                 bump_noise=0.25),
    'FELT': dict(base=(0.55, 0.30, 0.35, 1), roughness=1.0, metallic=0.0,
                 sheen=1.0, bump_noise=0.5),
    'METAL': dict(base=(0.75, 0.77, 0.80, 1), roughness=0.28, metallic=1.0),
    'GLASS': dict(base=(0.9, 0.97, 1.0, 1), roughness=0.05, metallic=0.0,
                  transmission=1.0),
    'WOOD': dict(base=(0.45, 0.30, 0.18, 1), roughness=0.8, metallic=0.0,
                 bump_noise=0.15),
    'FOLIAGE': dict(base=(0.16, 0.42, 0.18, 1), roughness=0.9, metallic=0.0,
                    subsurface=0.2),
}

PRESET_ITEMS = [(key, key.replace("_", " ").title(), "") for key in PRESETS]


def _set_input(node, names, value):
    for name in names:
        socket = node.inputs.get(name)
        if socket is not None:
            socket.default_value = value
            return True
    return False


def make_material(name, preset, base_color=None):
    cfg = PRESETS[preset]
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    output.location = (320, 0)
    if cfg.get('toon'):
        # Cel bands that also work in Cycles (ShaderToRGB is Eevee-only):
        # dot(normal, fixed key direction) -> constant ColorRamp -> emission.
        geometry = nodes.new('ShaderNodeNewGeometry')
        geometry.location = (-640, 0)
        dot = nodes.new('ShaderNodeVectorMath')
        dot.location = (-460, 0)
        dot.operation = 'DOT_PRODUCT'
        dot.inputs[1].default_value = (0.45, -0.55, 0.70)
        remap = nodes.new('ShaderNodeMapRange')
        remap.location = (-300, 0)
        remap.inputs['From Min'].default_value = -1.0
        remap.inputs['From Max'].default_value = 1.0
        remap.inputs['To Min'].default_value = 0.0
        remap.inputs['To Max'].default_value = 1.0
        ramp = nodes.new('ShaderNodeValToRGB')
        ramp.location = (-120, 0)
        ramp.color_ramp.interpolation = 'CONSTANT'
        base = base_color or cfg['base']
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = tuple(c * 0.45 for c in base[:3]) + (1,)
        ramp.color_ramp.elements[1].position = 0.45
        ramp.color_ramp.elements[1].color = base
        extra = ramp.color_ramp.elements.new(0.8)
        extra.color = tuple(min(1.0, c * 1.35) for c in base[:3]) + (1,)
        emission = nodes.new('ShaderNodeEmission')
        emission.location = (140, 0)
        links.new(geometry.outputs['Normal'], dot.inputs[0])
        links.new(dot.outputs['Value'], remap.inputs['Value'])
        links.new(remap.outputs['Result'], ramp.inputs['Fac'])
        links.new(ramp.outputs['Color'], emission.inputs['Color'])
        links.new(emission.outputs['Emission'], output.inputs['Surface'])
        return mat
    principled = nodes.new('ShaderNodeBsdfPrincipled')
    principled.location = (0, 0)
    _set_input(principled, ('Base Color',), base_color or cfg['base'])
    _set_input(principled, ('Roughness',), cfg.get('roughness', 0.5))
    _set_input(principled, ('Metallic',), cfg.get('metallic', 0.0))
    _set_input(principled, ('Specular IOR Level', 'Specular'),
               cfg.get('specular', 0.5))
    _set_input(principled, ('Subsurface Weight', 'Subsurface'),
               cfg.get('subsurface', 0.0))
    _set_input(principled, ('Coat Weight', 'Clearcoat'),
               cfg.get('clearcoat', 0.0))
    _set_input(principled, ('Sheen Weight', 'Sheen'), cfg.get('sheen', 0.0))
    _set_input(principled, ('Transmission Weight', 'Transmission'),
               cfg.get('transmission', 0.0))
    emission = cfg.get('emission', cfg['base'])
    _set_input(principled, ('Emission Color', 'Emission'), emission)
    _set_input(principled, ('Emission Strength',),
               cfg.get('emission_strength', 0.0))
    if cfg.get('bump_noise'):
        noise = nodes.new('ShaderNodeTexNoise')
        noise.location = (-520, -220)
        noise.inputs['Scale'].default_value = 18.0
        noise.inputs['Detail'].default_value = 4.0
        bump = nodes.new('ShaderNodeBump')
        bump.location = (-300, -220)
        bump.inputs['Strength'].default_value = cfg['bump_noise']
        bump.inputs['Distance'].default_value = 0.02
        links.new(noise.outputs['Fac'], bump.inputs['Height'])
        links.new(bump.outputs['Normal'], principled.inputs['Normal'])
    links.new(principled.outputs['BSDF'], output.inputs['Surface'])
    return mat


def assign_material(obj, material):
    if obj is None or obj.type not in ('MESH', 'CURVE', 'SURFACE'):
        return False
    if obj.data.materials:
        obj.data.materials[0] = material
    else:
        obj.data.materials.append(material)
    return True


class XSX_OT_material_preset(Operator):
    bl_idname = "xsx.material_preset"
    bl_label = "Apply Material Preset"
    bl_options = {'REGISTER', 'UNDO'}
    preset: EnumProperty(name="Preset", items=PRESET_ITEMS,
                         default='REALISTIC_PBR')
    name: StringProperty(name="Material Name", default="")
    target: EnumProperty(name="Apply To", items=[
        ('ACTIVE', "Active Object", ""), ('SELECTED', "Selected", ""),
        ('CHARACTER', "Character", "")], default='ACTIVE')

    def execute(self, context):
        mat = make_material(self.name or ("XSX_" + self.preset), self.preset)
        if self.target == 'SELECTED':
            targets = list(context.selected_objects)
        elif self.target == 'CHARACTER':
            char = bpy.data.objects.get(context.scene.xsx.character_name)
            targets = [char] if char else []
        else:
            targets = [context.view_layer.objects.active]
        applied = sum(1 for obj in targets if assign_material(obj, mat))
        self.report({'INFO'}, "Material %s applied to %d object(s)"
                    % (mat.name, applied))
        return {'FINISHED'} if applied else {'CANCELLED'}


def create_light(context, name, kind, location, energy, color=(1, 1, 1),
                 target=(0, 0, 1.0), size=2.0):
    data = bpy.data.lights.new(name + "Data", kind)
    data.energy = energy
    data.color = color
    if kind == 'AREA':
        data.shape = 'RECTANGLE'
        data.size = size
        data.size_y = size * 0.6
    if kind == 'SPOT':
        data.spot_size = 0.9
        data.spot_blend = 0.4
    obj = bpy.data.objects.new(name, data)
    context.scene.collection.objects.link(obj)
    obj.location = location
    look_at(obj, target)
    obj.xsx.role = 'LIGHT'
    return obj


LIGHT_PRESETS = {
    # name -> [(suffix, kind, location, energy, colour, size)], world
    'THREE_POINT': ([("Key", 'AREA', (3.2, -3.4, 3.4), 900, (1, 0.96, 0.9), 3.0),
                     ("Fill", 'AREA', (-3.4, -2.6, 1.8), 320, (0.9, 0.95, 1), 3.0),
                     ("Rim", 'AREA', (-1.2, 3.2, 3.0), 700, (1, 1, 1), 2.0)],
                    (0.05, 0.06, 0.08, 1), 0.35),
    'PRODUCT_STUDIO': ([("SoftboxL", 'AREA', (-2.6, -2.2, 2.6), 1100, (1, 1, 1), 4.0),
                        ("SoftboxR", 'AREA', (2.6, -2.2, 2.6), 1100, (1, 1, 1), 4.0),
                        ("Top", 'AREA', (0, 0.4, 4.2), 800, (1, 1, 1), 3.0)],
                       (0.9, 0.92, 0.95, 1), 0.55),
    'DAYLIGHT': ([("Sun", 'SUN', (4, -3, 6), 4.5, (1, 0.97, 0.9), 1.0),
                  ("SkyFill", 'AREA', (-3, -2, 4), 260, (0.75, 0.85, 1), 5.0)],
                 (0.45, 0.62, 0.85, 1), 0.8),
    'NIGHT_NEON': ([("NeonA", 'AREA', (2.8, -1.5, 2.2), 650, (0.15, 0.8, 1), 2.4),
                    ("NeonB", 'AREA', (-2.8, 0.5, 1.6), 520, (1, 0.25, 0.65), 2.4),
                    ("Practical", 'POINT', (0.8, -1.2, 1.4), 60, (1, 0.75, 0.45), 1.0)],
                   (0.015, 0.02, 0.05, 1), 0.25),
    'FLAT_MOTION': ([("FlatKey", 'AREA', (0, -4, 3), 700, (1, 1, 1), 6.0)],
                    (0.96, 0.95, 0.92, 1), 0.9),
    'DRAMATIC': ([("Spot", 'SPOT', (2.4, -2.8, 4.4), 1600, (1, 0.9, 0.78), 1.0),
                  ("Edge", 'AREA', (-2.6, 2.8, 2.4), 500, (0.7, 0.85, 1), 1.6)],
                 (0.01, 0.01, 0.02, 1), 0.12),
}


class XSX_OT_lighting_preset(Operator):
    bl_idname = "xsx.lighting_preset"
    bl_label = "Lighting Preset"
    bl_options = {'REGISTER', 'UNDO'}
    preset: EnumProperty(name="Preset", items=[
        (key, key.replace("_", " ").title(), "") for key in LIGHT_PRESETS],
        default='THREE_POINT')
    replace: EnumProperty(name="Existing XSX Lights", items=[
        ('REPLACE', "Replace", ""), ('KEEP', "Keep", "")], default='REPLACE')

    def execute(self, context):
        scene = context.scene
        if self.replace == 'REPLACE':
            for obj in list(scene.objects):
                if obj.type == 'LIGHT' and obj.name.startswith("XSX_Light_"):
                    bpy.data.objects.remove(obj, do_unlink=True)
        lights, world_color, world_strength = LIGHT_PRESETS[self.preset]
        for suffix, kind, location, energy, color, size in lights:
            create_light(context, "XSX_Light_" + suffix, kind, location,
                         energy, color, size=size)
        world = scene.world or bpy.data.worlds.new("XSX_World")
        scene.world = world
        world.use_nodes = True
        background = world.node_tree.nodes.get("Background")
        if background is not None:
            background.inputs[0].default_value = world_color
            background.inputs[1].default_value = world_strength
        self.report({'INFO'}, "Lighting %s: %d light(s)"
                    % (self.preset, len(lights)))
        return {'FINISHED'}


class XSX_OT_add_light(Operator):
    bl_idname = "xsx.add_light"
    bl_label = "Add Light"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Kind", items=[
        ('AREA', "Area", ""), ('POINT', "Point", ""), ('SUN', "Sun", ""),
        ('SPOT', "Spot", "")], default='AREA')
    energy: FloatProperty(name="Energy", default=600.0, min=0.0)

    def execute(self, context):
        count = sum(1 for o in context.scene.objects if o.type == 'LIGHT')
        create_light(context, "XSX_Light_%02d" % (count + 1), self.kind,
                     (2.5, -3.0, 3.0), self.energy)
        return {'FINISHED'}


CLASSES = (XSX_OT_material_preset, XSX_OT_lighting_preset, XSX_OT_add_light)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
