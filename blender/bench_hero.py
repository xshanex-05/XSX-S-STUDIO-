"""NEW bench script (2026-12-29): fastest acceptable hero-shot render path.
Does not edit build_noir_shot.py or the .blend. Loads the saved proof blend,
applies one named config in-memory, renders frame 72 (same frame as previews)
to output/hero-bench-<config>.png, prints BENCH_RESULT timing lines.

Run: blender -b output/xsx-noir-blender-proof.blend --python bench_hero.py -- <config>
Eevee configs need a GL context: xvfb-run -a blender ... (llvmpipe/swrast).
Configs ending in -x2 render the same frame twice in one process
(2nd = shader-cache / persistent-data warm time).
"""
import bpy, os, sys, time

if __name__ != "__main__":
    raise ImportError(
        "bench_hero.py is script-only: it mutates render settings and "
        "renders at top level. Run: blender -b <blend> --python "
        "bench_hero.py. Importing must never mutate the scene.")

CFG = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "cycles-base-450"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
scene = bpy.context.scene
scene.frame_set(72)
r = scene.render
r.image_settings.file_format = 'PNG'
r.resolution_percentage = 100
r.use_persistent_data = True
r.film_transparent = False
# no compositor / sequencer surprises
scene.use_nodes = False

def set_res(w, h):
    r.resolution_x, r.resolution_y = w, h

def cycles(samples, thr, denoise=True):
    r.engine = 'CYCLES'
    cy = scene.cycles
    cy.device = 'CPU'
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = thr
    cy.adaptive_min_samples = 4
    cy.use_denoising = denoise
    if denoise:
        cy.denoiser = 'OPENIMAGEDENOISE'
    return cy

def simplify_cycles(cy):
    """Bounce/light-path cuts that keep the neon-on-wet-ground look."""
    cy.max_bounces = 2
    cy.diffuse_bounces = 1
    cy.glossy_bounces = 2          # keep neon/lamp reflection in puddles
    cy.transparent_max_bounces = 1
    cy.transmission_bounces = 0
    cy.volume_bounces = 0
    cy.use_fast_gi = True
    cy.ao_bounces = 1
    cy.blur_glossy = 2.0
    cy.sample_clamp_indirect = 1.5
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.use_light_tree = True

def hide_small_geo():
    """Mullions/frames/rails/grate: hundreds of tiny objects, invisible at 390px."""
    n = 0
    for o in bpy.data.objects:
        if o.name.startswith(("MullV", "MullH", "WinFrame", "FErail", "Grate")):
            o.hide_render = True
            n += 1
    return n

def hide_rain():
    n = 0
    for o in bpy.data.objects:
        if o.name in ("RainEmitter", "RainStreak"):
            o.hide_render = True
            n += 1
    return n

def flat_procedural_mats():
    """Replace brick/noise node trees with flat Principled (Eevee compile test).
    Keeps base colour/roughness/emission read from the original BSDF where set."""
    flat = {
        "BrickL": ((0.045, 0.038, 0.052), 0.8),
        "BrickR": ((0.058, 0.043, 0.04), 0.8),
        "BrickFar": ((0.035, 0.04, 0.058), 0.8),
        "WetAsphalt": ((0.012, 0.014, 0.02), 0.18),  # low rough = puddle sheen
    }
    for name, (col, rough) in flat.items():
        m = bpy.data.materials.get(name)
        if not m:
            continue
        m.node_tree.nodes.clear()
        out = m.node_tree.nodes.new("ShaderNodeOutputMaterial")
        bsdf = m.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (*col, 1)
        bsdf.inputs["Roughness"].default_value = rough
        m.node_tree.links.new(bsdf.outputs[0], out.inputs["Surface"])

def eevee(samples=16, shadows=True):
    r.engine = 'BLENDER_EEVEE'  # 5.2 enum (was BLENDER_EEVEE_NEXT in 4.2-4.x)
    ev = scene.eevee
    ev.taa_render_samples = samples
    ev.use_raytracing = False
    ev.use_shadows = shadows
    ev.shadow_ray_count = 1
    ev.shadow_step_count = 4
    ev.shadow_resolution_scale = 0.5
    ev.use_fast_gi = False
    ev.volumetric_samples = 16
    scene.camera.data.dof.use_dof = False

def workbench():
    r.engine = 'BLENDER_WORKBENCH'
    sh = scene.display.shading
    sh.light = 'STUDIO'
    sh.color_type = 'MATERIAL'
    sh.show_cavity = True
    sh.show_shadows = True
    sh.shadow_intensity = 0.6
    sh.use_scene_lights_render = False
    sh.use_scene_world_render = False
    sh.background_type = 'VIEWPORT'
    sh.background_color = (0.008, 0.014, 0.03)
    scene.display.render_aa = 'FXAA'

# ---------------- configs ----------------
repeats = 2 if CFG.endswith("-x2") else 1
anim5 = CFG.endswith("-anim5")
base = CFG[:-3] if repeats == 2 else (CFG[:-6] if anim5 else CFG)
notes = ""

if base == "cycles-base-450":          # replicate shipped anim settings
    set_res(450, 800); cy = cycles(8, 0.06)
    notes = "8spp thr.06 bounces4/2/3 DOF on (shipped anim)"
elif base == "cycles-4spp-450":
    set_res(450, 800); cy = cycles(4, 0.08)
    notes = "4spp thr.08, rest shipped"
elif base == "cycles-simp-450":
    set_res(450, 800); cy = cycles(4, 0.08); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = "4spp thr.08 bounces2/1/2 transp1 DOF off"
elif base == "cycles-simp-norain-450":
    set_res(450, 800); cy = cycles(4, 0.08); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = f"simp + rain off + small-geo hidden({hide_small_geo()})"; hide_rain()
elif base == "cycles-simp-smallgeo-450":
    set_res(450, 800); cy = cycles(4, 0.08); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = f"simp + rain ON + small-geo hidden({hide_small_geo()})"
elif base == "cycles-simp-360":
    set_res(360, 640); cy = cycles(4, 0.08); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = f"360x640 simp rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-simp8-360":
    set_res(360, 640); cy = cycles(8, 0.06); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = f"360x640 8spp simp rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-simp-540":
    set_res(540, 960); cy = cycles(4, 0.08); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = f"540x960 simp rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-simp-nodenoise-450":
    set_res(450, 800); cy = cycles(4, 0.08, denoise=False); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    notes = f"simp NO denoise rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-thr20-360":
    set_res(360, 640); cy = cycles(16, 0.20); simplify_cycles(cy)
    cy.adaptive_min_samples = 2
    scene.camera.data.dof.use_dof = False
    notes = f"360x640 cap16 thr0.20 min2 simp rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-thr20-450":
    set_res(450, 800); cy = cycles(16, 0.20); simplify_cycles(cy)
    cy.adaptive_min_samples = 2
    scene.camera.data.dof.use_dof = False
    notes = f"450x800 cap16 thr0.20 min2 simp rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-ultra-360":
    set_res(360, 640); cy = cycles(16, 0.20); simplify_cycles(cy)
    cy.adaptive_min_samples = 2
    cy.diffuse_bounces = 0; cy.glossy_bounces = 2; cy.max_bounces = 2
    scene.camera.data.dof.use_dof = False
    notes = f"360x640 thr0.20 diffuse0 glossy2 rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-2spp-450":
    set_res(450, 800); cy = cycles(2, 0.08); simplify_cycles(cy)
    cy.adaptive_min_samples = 1
    scene.camera.data.dof.use_dof = False
    notes = f"450x800 2spp simp OIDN rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-2spp-360":
    set_res(360, 640); cy = cycles(2, 0.08); simplify_cycles(cy)
    cy.adaptive_min_samples = 1
    scene.camera.data.dof.use_dof = False
    notes = f"360x640 2spp simp OIDN rain ON small-geo hidden({hide_small_geo()})"
elif base == "cycles-simp-norainwin-450":
    # rain off + lit-window mullions already hidden; also kill point-light shadows
    set_res(450, 800); cy = cycles(4, 0.08); simplify_cycles(cy)
    scene.camera.data.dof.use_dof = False
    n = hide_small_geo(); hide_rain()
    for o in bpy.data.objects:
        if o.type == 'LIGHT' and o.data.type in ('POINT', 'AREA'):
            o.data.use_shadow = False
    notes = f"450x800 4spp simp rain OFF point/area shadows OFF small-geo hidden({n})"
elif base == "cycles-2spp-dof-450":
    set_res(450, 800); cy = cycles(2, 0.08); simplify_cycles(cy)
    cy.adaptive_min_samples = 1
    notes = f"450x800 2spp simp OIDN DOF ON rain ON small-geo hidden({hide_small_geo()})"
elif base == "eevee-asis-taa4-450":
    set_res(450, 800); eevee(4, shadows=True)
    notes = "Eevee as-is materials 450x800 taa4 shadows ON noRT"
elif base == "workbench-450":
    set_res(450, 800); workbench()
    notes = "Workbench STUDIO/MATERIAL cavity+shadows"
elif base == "eevee-225":
    set_res(225, 400); eevee(16)
    notes = "EeveeNext as-is materials 225x400 taa16 noRT DOFoff"
elif base == "eevee-450":
    set_res(450, 800); eevee(16)
    notes = "EeveeNext as-is materials 450x800 taa16 noRT DOFoff"
elif base == "eevee-flat-225":
    set_res(225, 400); flat_procedural_mats(); eevee(16)
    notes = "EeveeNext flat brick/ground 225x400 taa16 noRT"
elif base == "eevee-flat-450":
    set_res(450, 800); flat_procedural_mats(); eevee(16)
    notes = "EeveeNext flat brick/ground 450x800 taa16 noRT"
elif base == "eevee-flat-540":
    set_res(540, 960); flat_procedural_mats(); eevee(32)
    notes = "EeveeNext flat brick/ground 540x960 taa32 noRT"
elif base == "eevee-flat-noshadow-450":
    set_res(450, 800); flat_procedural_mats(); eevee(16, shadows=False)
    notes = "EeveeNext flat 450x800 taa16 shadows OFF"
elif base == "eevee-flat-taa4-450":
    set_res(450, 800); flat_procedural_mats(); eevee(4, shadows=False)
    notes = "EeveeNext flat 450x800 taa4 shadows OFF"
elif base == "eevee-flat-taa1-450":
    set_res(450, 800); flat_procedural_mats(); eevee(1, shadows=False)
    notes = "EeveeNext flat 450x800 taa1 shadows OFF"
elif base == "eevee-flat-taa4-shadow-450":
    set_res(450, 800); flat_procedural_mats(); eevee(4, shadows=True)
    notes = "EeveeNext flat 450x800 taa4 shadows ON"
else:
    print("BENCH_RESULT unknown config", CFG); sys.exit(2)

if anim5:
    # true per-frame cost: 5 consecutive frames, one process, persistent data
    scene.frame_start, scene.frame_end = 70, 74
    r.filepath = os.path.join(OUT, f"hero-bench-{base}-anim", "f_")
    os.makedirs(os.path.dirname(r.filepath), exist_ok=True)
    t0 = time.perf_counter()
    bpy.ops.render.render(animation=True)
    dt = time.perf_counter() - t0
    print(f"BENCH_RESULT config={CFG} frames=5 seconds={dt:.2f} per_frame={dt/5:.2f} "
          f"res={r.resolution_x}x{r.resolution_y} notes={notes}", flush=True)
    sys.exit(0)

for i in range(repeats):
    suffix = "" if repeats == 1 else f"-pass{i+1}"
    r.filepath = os.path.join(OUT, f"hero-bench-{base}{suffix}.png")
    t0 = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    dt = time.perf_counter() - t0
    print(f"BENCH_RESULT config={CFG} pass={i+1} seconds={dt:.2f} "
          f"res={r.resolution_x}x{r.resolution_y} file={os.path.basename(r.filepath)} "
          f"notes={notes}", flush=True)
