"""XSX hero shots batch2: character_v2 in noir alley, 3 shots.
Run: blender -b output/xsx-noir-blender-proof.blend --python hero_shots.py -- <walk|envelope|turn|still-walk|still-envelope|still-turn>
Cycles simp 2spp OIDN 450x800 (bench_hero recommendation), PNG seq -> ffmpeg in shell.
"""
import bpy, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_v2 import build_detective_v2
from mathutils import Vector

if __name__ != "__main__":
    raise ImportError(
        "hero_shots.py is script-only: it mutates/builds/renders at top "
        "level. Run: blender -b <blend> --python hero_shots.py. "
        "Importing must never delete or mutate the scene.")

SHOT = sys.argv[sys.argv.index("--")+1] if "--" in sys.argv else "still-walk"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero")
os.makedirs(OUT, exist_ok=True)
scene = bpy.context.scene

# hide old detective + small geo (invisible at 390px, bench finding)
for o in list(bpy.data.objects):
    if o.name == "Detective" or (o.parent and o.parent.name == "Detective"):
        o.hide_render = True
    if o.name.startswith(("MullV","MullH","WinFrame","FErail","Grate")):
        o.hide_render = True

# darker eye white to kill staring doll eyes in closeup
def dark_mat(name, color, rough=0.3):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    return m
M = {"eyeWhite": dark_mat("V2EyeWhiteDark", (0.32,0.30,0.28), 0.25),
     
     "skin": bpy.data.materials.get("Skin"),
     "hair": bpy.data.materials.get("Hair"),
     
     "trouser": bpy.data.materials.get("Trouser"),
     "shoe": bpy.data.materials.get("Shoe"),
     "paper": bpy.data.materials.get("Envelope"),
     "seal": bpy.data.materials.get("Seal"),
     "shirt": bpy.data.materials.get("Shirt")}
M = {k:v for k,v in M.items() if v is not None}
parts = build_detective_v2(scene, M, lambda o: o)
root = parts["root"]

# clear inherited animation on camera/lights we drive
cam = scene.camera
if cam.animation_data: cam.animation_data_clear()
for name in ("JazzLight",):
    o = bpy.data.objects.get(name)
    if o and o.data.animation_data: o.data.animation_data_clear()

def look(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat('-Z','Y').to_euler()

def key(obj, f, loc=None, rot=None):
    if loc is not None:
        obj.location = loc; obj.keyframe_insert("location", frame=f)
    if rot is not None:
        obj.rotation_euler = rot; obj.keyframe_insert("rotation_euler", frame=f)

def ease(t): return t*t*(3-2*t)
FRAMES = 48
scene.frame_start, scene.frame_end = 1, FRAMES
scene.render.fps = 30
cam.data.lens = 40
cam.data.dof.use_dof = True
cam.data.dof.focus_object = root
cam.data.dof.aperture_fstop = 2.8

base = SHOT.replace("still-","")
if base == "walk":
    # low angle, walks toward camera-left, legs swing, envelope hand steady
    for f in range(1, FRAMES+1, 4):
        t = (f-1)/(FRAMES-1); ph = t*math.pi*4  # 2 full strides
        bob = abs(math.sin(ph))*0.03
        key(root, f, loc=(0.35-t*0.55, 1.55-t*1.15, bob),
            rot=(math.sin(ph)*0.015, math.sin(ph*0.5)*0.02, math.radians(10)+math.sin(ph)*0.02))
        key(parts["hip_L"], f, rot=(math.sin(ph)*0.42,0,0))
        key(parts["hip_R"], f, rot=(math.sin(ph+math.pi)*0.42,0,0))
        key(parts["knee_L"], f, rot=(max(0,-math.cos(ph))*0.55,0,0))
        key(parts["knee_R"], f, rot=(max(0,math.cos(ph))*0.55,0,0))
        key(parts["ankle_L"], f, rot=(-math.sin(ph)*0.18,0,0))
        key(parts["ankle_R"], f, rot=(math.sin(ph)*0.18,0,0))
        key(parts["shoulder_L"], f, rot=(math.sin(ph+math.pi)*0.30,0,0))
        key(parts["shoulder_R"], f, rot=(math.sin(ph)*0.07,0,0))  # envelope steady
        key(parts["chest"], f, rot=(0,0,math.sin(ph)*0.045))
        key(parts["head"], f, rot=(math.radians(4),0,-math.sin(ph)*0.03))
        if parts.get("scarf_tail"):
            key(parts["scarf_tail"], f, rot=(math.sin(ph+1.2)*0.16,0,math.cos(ph)*0.08))
    for f,loc,tgt in ((1,(1.35,-3.05,0.68),(0.05,1.1,1.25)),
                      (FRAMES,(1.05,-2.6,0.9),(-0.25,0.5,1.35))):
        cam.location=loc; look(cam,tgt)
        cam.keyframe_insert("location",frame=f); cam.keyframe_insert("rotation_euler",frame=f)
elif base == "envelope":
    # chest closeup: reads envelope, head lifts to camera (acting beat)
    root.location=(0.05,0.75,0); root.rotation_euler=(0,0,math.radians(16))
    for f in range(1, FRAMES+1, 4):
        t=(f-1)/(FRAMES-1); lift=ease(max(0,min(1,(t-0.42)/0.38)))
        key(parts["head"], f, rot=(math.radians(21)*(1-lift)-math.radians(2)*lift,
                                   0, math.radians(-5)*(1-lift)))
        key(parts["neck"], f, rot=(math.radians(7)*(1-lift),0,0))
        key(parts["elbow_R"], f, rot=(-0.28*lift-0.05*math.sin(t*math.pi),0,0))
        key(parts["shoulder_R"], f, rot=(-0.16*lift,0,0))
        key(parts["chest"], f, rot=(math.radians(3)*(1-lift),0,math.radians(2)*lift))
        key(root, f, loc=(0.05,0.75,0.012*math.sin(t*math.pi*2)),
            rot=(0,0,math.radians(16)))
    for f,loc,tgt in ((1,(0.95,-1.55,1.28),(0.02,0.62,1.22)),
                      (FRAMES,(0.78,-1.28,1.42),(0.0,0.6,1.38))):
        cam.location=loc; look(cam,tgt)
        cam.keyframe_insert("location",frame=f); cam.keyframe_insert("rotation_euler",frame=f)
    cam.data.lens=52
elif base == "turn":
    # silhouette under JAZZ, over-shoulder turn + neon flicker
    for f in range(1, FRAMES+1, 4):
        t=(f-1)/(FRAMES-1); turn=ease(max(0,min(1,(t-0.25)/0.55)))
        key(root, f, loc=(-0.15,1.05,0.01*math.sin(t*math.pi*3)),
            rot=(0,0,math.radians(168)-math.radians(52)*turn))
        key(parts["head"], f, rot=(math.radians(3),0,-math.radians(38)*turn))
        key(parts["shoulder_L"], f, rot=(0.12*turn,0,0))
        if parts.get("scarf_tail"):
            key(parts["scarf_tail"], f, rot=(math.sin(t*math.pi*5)*0.18,0,0.1*turn))
    jl=bpy.data.objects.get("JazzLight")
    if jl:
        for f,e in ((1,70),(20,70),(23,14),(26,78),(29,26),(32,70),(FRAMES,66)):
            jl.data.energy=e; jl.data.keyframe_insert("energy",frame=f)
    for f,loc,tgt in ((1,(1.15,-2.55,1.1),(-0.2,1.15,1.4)),
                      (FRAMES,(0.9,-2.15,1.25),(-0.2,1.1,1.45))):
        cam.location=loc; look(cam,tgt)
        cam.keyframe_insert("location",frame=f); cam.keyframe_insert("rotation_euler",frame=f)
else:
    raise SystemExit("unknown shot "+SHOT)

# render: Cycles simp 2spp OIDN (bench recommendation)
r=scene.render; r.engine='CYCLES'; cy=scene.cycles
cy.device='CPU'; cy.samples=2; cy.use_adaptive_sampling=True
cy.adaptive_threshold=0.06; cy.adaptive_min_samples=2
cy.use_denoising=True; cy.denoiser='OPENIMAGEDENOISE'
cy.max_bounces=2; cy.diffuse_bounces=1; cy.glossy_bounces=2
cy.transparent_max_bounces=1; cy.transmission_bounces=0; cy.volume_bounces=0
cy.use_fast_gi=True; cy.ao_bounces=1; cy.blur_glossy=2.0
cy.sample_clamp_indirect=1.5; cy.caustics_reflective=False; cy.caustics_refractive=False
r.resolution_x, r.resolution_y = 450, 800
r.resolution_percentage=100; r.use_persistent_data=True
r.image_settings.file_format='PNG'
scene.view_settings.view_transform='AgX'
try: scene.view_settings.look='Medium High Contrast'
except Exception: pass
scene.view_settings.exposure=-0.42

if SHOT.startswith("still-"):
    scene.frame_set(30)
    r.filepath=os.path.join(OUT, f"hero-{base}-still.png")
    bpy.ops.render.render(write_still=True)
    print("HERO STILL", r.filepath)
else:
    r.filepath=os.path.join(OUT, base, "f_")
    os.makedirs(os.path.join(OUT,base), exist_ok=True)
    bpy.ops.render.render(animation=True)
    print("HERO ANIM DONE", base)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT,f"hero-{base}.blend"))
