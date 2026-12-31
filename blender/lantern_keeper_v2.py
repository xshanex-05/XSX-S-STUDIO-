"""THE LANTERN KEEPER v2 - one visible leap: value depth + lantern practical.

v1 weakness at phone size (vs Little Light): canopy was one flat teal mass
(foreground/mid/back trees same value), sky/moon/hut swallowed, ground a
flat dark field, lit lantern clipped to a white box, fox cropped in hero.

The leap (art direction only, same scene/performance/camera beats):
- Forest recedes in three value layers: back pines become indigo
  silhouettes against a brighter blue-hour sky, mid pines deep teal,
  foreground pines near-black framing. Canopies shrink so sky, moon,
  stars and the hut window read again.
- Lantern stops clipping: glass emission capped deep-amber, the practical
  light does the work instead (2.3x energy) so warm light pools on the
  girl's face, dress, path stones and ground; a fresnel-faded halo sells
  the glow without a hard sphere edge.
- Hero framing pulls back slightly so girl + fox + raised lantern all
  stay in frame.
Import-safe. Run:
  blender -b --python blender/lantern_keeper_v2.py -- --profile stop \
      --out DIR [--res 360x640] [--samples 2] [--still 1.5,9.2,11.4]
      [--start 8.0] [--limit N]
"""
import argparse, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import leap_seedkeeper as L
import lantern_keeper as K
from animation.curves import smootherstep, clamp01

DUR, FPS = K.DUR, K.FPS

def _set_mat(obj_name, material):
    o = bpy.data.objects.get(obj_name)
    if o and hasattr(o.data, "materials") and o.data.materials:
        o.data.materials[0] = material
    return o

def _halo_material():
    m = bpy.data.materials.new("lantern_halo"); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (1.0, 0.48, 0.12, 1)
    emit.inputs["Strength"].default_value = 0.45
    layer = nt.nodes.new("ShaderNodeLayerWeight")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (1, 1, 1, 1)
    ramp.color_ramp.elements[1].position = 0.95
    ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    nt.links.new(layer.outputs["Facing"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(transp.outputs[0], mix.inputs[1])
    nt.links.new(emit.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = 'DITHERED'
    return m

def build_world_v2():
    S = K.build_world()
    # --- sky: brighter blue-hour so silhouettes separate
    bg = bpy.context.scene.world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.05, 0.13, 0.32, 1)
    bg.inputs[1].default_value = 0.85
    # --- three value layers of forest
    back = L.mat("pine_back_indigo", (0.012, 0.052, 0.062), 0.98, "felt")
    mid = L.mat("pine_mid_teal", (0.014, 0.082, 0.078), 0.98, "felt")
    fore = L.mat("pine_fore_black", (0.007, 0.030, 0.034), 0.98, "felt")
    layers = [(range(100, 105), back, 0.78, 0.55),    # shrink + push back
              (range(120, 124), mid, 0.88, 0.25),
              (range(140, 142), fore, 1.02, 0.0)]
    for ids, material, tier_scale, push_y in layers:
        for i in ids:
            g = bpy.data.objects.get(f"SPine{i}")
            if g and push_y:
                g.location.y += push_y
            if g and i >= 140:  # foreground framing moves outward
                g.location.x += 0.38 if g.location.x > 0 else -0.38
            for k in range(4):
                tier = _set_mat(f"STier{i}_{k}", material)
                if tier:
                    tier.scale = (tier_scale, tier_scale, 0.92)
    # --- moon + stars read again
    moon = bpy.data.objects.get("Moon")
    if moon:
        moon.location = (0.95, 3.8, 3.95); moon.scale = (1.35, 1.35, 1.35)
    for i in range(40):
        star = bpy.data.objects.get(f"Star{i}")
        if star:
            star.scale = (1.9, 1.9, 1.9)
    # --- hut steps out from behind the mid pine, window warmer
    hut = bpy.data.objects.get("Hut")
    if hut:
        hut.location = (-1.18, 1.78, 0)
    win = bpy.data.materials.get("hut_window")
    if win:
        bsdf = win.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Emission Strength"].default_value = 1.35
    _set_mat("HutWalls", L.mat("hut_walls_night", (0.16, 0.10, 0.06), 0.95, "wood"))
    mist = bpy.data.materials.get("mist")
    if mist:
        mist.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.04
    # --- ground darker/cooler, path stones catch the lantern pool
    _set_mat("Ground", L.mat("moss_night", (0.035, 0.15, 0.095), 1.0, "moss"))
    stone = L.mat("path_stone_night", (0.30, 0.34, 0.41), 0.32, "smooth")
    for i in range(9):
        s = _set_mat(f"PathStone{i}", stone)
        if s:
            s.scale = (0.82, 0.82, 1.0)
    for i in range(4):
        _set_mat(f"Rock{i}", stone)
    # --- lantern: deep amber glass + fresnel halo (light does the work)
    bsdf = S["glass"].node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.42, 0.08, 1)
    bsdf.inputs["Base Color"].default_value = (1.0, 0.55, 0.16, 1)
    # NOTE: in-scene halo sphere tested twice (hard ring, then opaque
    # balloon) and rejected; glow is a controlled bloom in
    # lantern_keeper_v2_post.py instead. Object kept, hidden.
    halo = L.ellipsoid("LanternHalo", (0.62, -0.28, 0.335),
                       (0.36, 0.36, 0.42), _halo_material(), S["lant"],
                       seg=24, rings=16)
    halo.visible_shadow = False
    halo.hide_render = True
    S["halo"] = halo
    puddle = bpy.data.materials.get("puddle")
    if puddle:
        puddle.node_tree.nodes["Principled BSDF"].inputs[
            "Base Color"].default_value = (0.03, 0.06, 0.10, 1)
    # --- light balance: less flat blue wash, stronger moon rim, face fill
    bpy.data.objects["KeyBlue"].data.energy = 165
    bpy.data.objects["RimMoon"].data.energy = 300
    L.light_obj("FaceFill", (0.25, -2.3, 1.45), (0.72, 0.84, 1.0), 5.0,
                0.5, kind='POINT')
    return S

def pose_v2(S, t, profile):
    K.pose(S, t, profile)
    tt = math.floor(t * 12) / 12.0 if profile == "stop" else t
    glow = K.seg(tt, 8.2, 9.8)
    flick = 0.92 + 0.08 * math.sin(tt * 23) * math.sin(tt * 7.3)
    # cap glass emission (amber, not white); practical light carries it
    bsdf = S["glass"].node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Strength"].default_value = 0.05 + glow * 1.15 * flick
    S["lant_light"].data.energy = glow * 62 * flick
    s = 0.20 + glow * 0.68
    S["halo"].scale = (s, s, s)
    # hero pull-back: girl + fox + raised lantern all in frame
    f = smootherstep(clamp01((tt - 9.0) / 1.5))
    if f > 0:
        cam, tgt = S["cam"], S["tgt"]
        cam.location = (cam.location.x - 0.10 * f,
                        cam.location.y - 0.58 * f,
                        cam.location.z + 0.14 * f)
        tgt.location = (tgt.location.x - 0.12 * f,
                        tgt.location.y, tgt.location.z - 0.10 * f)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="stop")
    ap.add_argument("--out", required=True)
    ap.add_argument("--res", default="360x640")
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--still", default=None, help="comma list of times")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    S = build_world_v2(); sc = L.scene
    rx, ry = (int(v) for v in a.res.split("x"))
    sc.render.engine = 'CYCLES'; sc.cycles.samples = a.samples
    sc.cycles.use_denoising = True; sc.render.use_persistent_data = True
    sc.cycles.max_bounces = 2; sc.cycles.diffuse_bounces = 1
    sc.cycles.glossy_bounces = 1
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    sc.render.fps = FPS; sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'Medium High Contrast'
    sc.view_settings.exposure = 0.10
    os.makedirs(a.out, exist_ok=True)
    if a.still is not None:
        for ts in a.still.split(","):
            t = float(ts)
            pose_v2(S, t, a.profile)
            sc.render.filepath = os.path.join(
                a.out, f"hero_{a.profile}_t{t:05.2f}.png")
            bpy.ops.render.render(write_still=True)
            print("STILL_DONE", t, flush=True)
        return
    step = 2 if a.profile == "stop" else 1
    n = int((DUR - a.start) * FPS) // step
    if a.limit:
        n = min(n, a.limit)
    for i in range(n):
        pose_v2(S, a.start + i * step / FPS, a.profile)
        sc.render.filepath = os.path.join(a.out, f"f{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        if i % 12 == 0:
            print(f"FRAME {i}/{n}", flush=True)
    print("RENDER_DONE", n)

if __name__ == "__main__":
    main()
