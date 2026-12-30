"""Face v5 vs v6 proof (batch7) stills: identical camera/lighting/materials,
only the character builder changes. Continuing work, not a finish claim.
Run: blender -b --python face_v6_proof.py [-- v4|v5]
-> output/hero7/face-{v5,v6}-{front,threequarter,profile}.png (540x960)
"""
import bpy, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_v5 import build_detective_v5
from character_v6 import build_detective_v6
from mathutils import Vector

if __name__ != "__main__":
    raise ImportError(
        "face_v6_proof.py is script-only: it builds/renders at top "
        "level. Run: blender -b --python face_v6_proof.py. Importing "
        "must never delete or mutate the scene.")

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero7")
os.makedirs(OUT, exist_ok=True)
scene = bpy.context.scene


def mat(name, color, rough=0.7, emit=None, emit_s=0.0, sss=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    if emit and "Emission Color" in b.inputs:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_s
    if sss and "Subsurface Weight" in b.inputs:
        b.inputs["Subsurface Weight"].default_value = sss
    return m


def box(name, loc, dims, material):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    o = bpy.context.object; o.name = name; o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(material)
    return o


def light(name, loc, color, energy, size=1.2, target=(0, 0.3, 1.62)):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.color, ld.energy, ld.size = color, energy, size
    o = bpy.data.objects.new(name, ld); scene.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return o


def build_scene(builder):
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete()
    w = bpy.data.worlds.new("W"); scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.010, 0.014, 0.026, 1)
    bg.inputs["Strength"].default_value = 0.55
    box("BackWall", (0, 1.05, 1.5), (6, 0.15, 3.4), mat("NWall", (0.025, 0.03, 0.045), 0.9))
    box("Floor", (0, 0, -0.03), (6, 5, 0.06), mat("NFloor", (0.02, 0.022, 0.03), 0.35))
    neon = mat("Neon", (0.3, 0.05, 0.12), 0.6, emit=(1, 0.16, 0.42), emit_s=3.2)
    neon2 = mat("Neon2", (0.03, 0.15, 0.25), 0.6, emit=(0.15, 0.65, 1), emit_s=2.6)
    for i in range(4):
        box(f"NeonBar{i}", (0.66, 0.95, 2.05 - i * 0.20), (0.85 - i * 0.13, 0.04, 0.055),
            neon if i % 2 == 0 else neon2)
    M = {"coat": mat("C_coat", (0.003, 0.006, 0.018), 0.55),
         "scarf": mat("C_scarf", (0.16, 0.008, 0.012), 0.85),
         "hat": mat("C_hat", (0.012, 0.015, 0.028), 0.6),
         "tie": mat("C_tie", (0.10, 0.012, 0.016), 0.6),
         "shirt": mat("C_shirt", (0.34, 0.31, 0.26), 0.8),
         "hair": mat("C_hair", (0.014, 0.011, 0.009), 0.45),
         "skin": mat("C_skin", (0.36, 0.19, 0.12), 0.55, sss=0.3)}
    parts = builder(scene, M, lambda o: o)
    root = parts["root"]
    root.location = (0, 0.35, 0)
    light("Key", (-1.5, -1.9, 2.25), (1.0, 0.80, 0.62), 300, 1.1)
    light("RimPink", (1.7, 1.0, 2.1), (1.0, 0.22, 0.48), 520, 1.0)
    light("Fill", (1.4, -2.0, 1.3), (0.45, 0.65, 1.0), 150, 1.6)
    cd = bpy.data.cameras.new("Cam"); cd.lens = 58
    cd.dof.use_dof = True; cd.dof.aperture_fstop = 4.0
    cd.dof.focus_object = parts["head"]
    cam = bpy.data.objects.new("Cam", cd); scene.collection.objects.link(cam)
    scene.camera = cam
    cam.location = (0.26, -0.95, 1.64)
    cam.rotation_euler = (Vector((0, 0.32, 1.60)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    return parts


scene.render.engine = 'CYCLES'
cy = scene.cycles
cy.device = 'CPU'; cy.samples = 16; cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.03; cy.use_denoising = True
cy.denoiser = 'OPENIMAGEDENOISE'; cy.max_bounces = 3
scene.render.resolution_x, scene.render.resolution_y = 540, 960
scene.view_settings.view_transform = 'AgX'
try:
    scene.view_settings.look = 'Medium High Contrast'
except Exception:
    pass
scene.view_settings.exposure = -0.5

only = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else None
for tag, builder in (("v5", build_detective_v5), ("v6", build_detective_v6)):
    if only and tag != only:
        continue
    parts = build_scene(builder)
    for view, rz in (("front", 6), ("threequarter", 34), ("profile", 84)):
        parts["root"].rotation_euler = (0, 0, math.radians(rz))
        bpy.context.view_layer.update()
        scene.render.filepath = os.path.join(OUT, f"face-{tag}-{view}.png")
        bpy.ops.render.render(write_still=True)
        print("FACE PROOF", scene.render.filepath, flush=True)
print("FACE PROOF DONE")
