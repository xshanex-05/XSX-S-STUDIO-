"""The Little Light -- advanced integrated showcase, two output modes.

Same story / cast / environment (Leap 1 Seed Keeper scene, reused via
leap_seedkeeper.build_all), two movement languages:

  stop    Classic stop motion: 12 unique poses/s, CONSTANT interpolation,
          delivered 24fps on twos (each pose held 2 output frames).
  smooth  Smooth cinematic: same keyframes, BEZIER interpolation, sampled
          at 24fps so motion is continuous between poses.

The profile switch is the proof: one scene, animation profile changes the
movement language. Lighting dawn->golden is keyed on the seed light +
world strength across the beat (seed glow lifts the environment).

Run:
  blender -b --python showcase_little_light.py -- stop
  blender -b --python showcase_little_light.py -- smooth
  blender -b --python showcase_little_light.py -- stills

Import safety: importing this module must NOT touch the scene. All work
happens in main() under __main__.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "showcase")
sys.path.insert(0, HERE)

MODES = ("stop", "smooth", "stills")


def set_interpolation(mode):
    """CONSTANT for stop motion, BEZIER for smooth. Returns key count."""
    import bpy
    import leap_seedkeeper as L
    interp = "CONSTANT" if mode == "stop" else "BEZIER"
    n = 0
    for block in list(bpy.data.objects) + list(bpy.data.lights):
        ad = block.animation_data
        if ad and ad.action:
            for fc in L._all_fcurves(ad.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = interp
                    if interp == "BEZIER":
                        kp.handle_left_type = "AUTO_CLAMPED"
                        kp.handle_right_type = "AUTO_CLAMPED"
                    n += 1
    return n


def key_lighting_arc():
    """Dawn -> warm golden: world strength + exposure lift as seed glows."""
    import bpy
    scene = bpy.context.scene
    world = scene.world
    if world and world.use_nodes:
        bg = world.node_tree.nodes.get("Background")
        if bg:
            for frame, strength in ((1, 0.55), (48, 0.7), (80, 1.0), (96, 1.05)):
                bg.inputs[1].default_value = strength
                bg.inputs[1].keyframe_insert("default_value", frame=frame)
    for frame, exposure in ((1, -0.15), (64, 0.0), (96, 0.12)):
        scene.view_settings.exposure = exposure
        scene.view_settings.keyframe_insert("exposure", frame=frame)


def main(mode):
    import bpy
    import leap_seedkeeper as L
    os.makedirs(OUT, exist_ok=True)
    G, F, S, cam = L.build_all()
    key_lighting_arc()
    scene = bpy.context.scene
    if mode == "stills":
        set_interpolation("stop")
        L.setup_render(405, 720, 12)
        for fr, nm in ((6, "show-01-dawn-wide"), (34, "show-02-notice"),
                       (52, "show-03-kneel-pick"), (74, "show-04-cradle"),
                       (88, "show-05-glow"), (96, "show-06-hero")):
            scene.frame_set(fr)
            scene.render.filepath = os.path.join(OUT, nm + ".png")
            bpy.ops.render.render(write_still=True)
            print("RENDERED", nm, flush=True)
        return
    n = set_interpolation(mode)
    print("MODE", mode, "KEYS", n, flush=True)
    # stop: render 96 poses at 12fps, ffmpeg doubles to 24 on twos.
    # smooth: render 192 frames at 24fps (frame_step via frame range x2:
    # keys are at 12fps spacing, so scale time by rendering subframes).
    L.setup_render(270, 480, 2)
    fdir = os.path.join(OUT, "frames-" + mode)
    os.makedirs(fdir, exist_ok=True)
    scene.render.filepath = os.path.join(fdir, "f_")
    if mode == "stop":
        scene.frame_start, scene.frame_end = 1, 96
        scene.render.frame_map_old, scene.render.frame_map_new = 1, 1
        bpy.ops.render.render(animation=True)
    else:
        # remap: 96 keyed frames -> 192 output frames, bezier in between
        scene.frame_start, scene.frame_end = 1, 192
        scene.render.frame_map_old, scene.render.frame_map_new = 100, 200
        bpy.ops.render.render(animation=True)
        scene.render.frame_map_old, scene.render.frame_map_new = 1, 1
    print("SHOWCASE DONE", mode, flush=True)


if __name__ == "__main__":
    mode = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "stills"
    if mode not in MODES:
        raise SystemExit(f"mode must be one of {MODES}, got {mode!r}")
    main(mode)
