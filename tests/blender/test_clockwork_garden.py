"""Real Blender integration test for The Clockwork Garden.

Run: blender -b --factory-startup --python \
    tests/blender/test_clockwork_garden.py
Builds the production scene, applies sampled frames through
ShotSampler + apply_shot_sample, and verifies actual Blender
objects move: IK limbs, articulated fingers, pod prop, crank,
cloth mesh, hair curves, facial parts, camera, lights, flower.
Also: missing binding fails loudly, deterministic out-of-order
sampling, stop-motion holds, no giant-object scale accidents,
representative frame renders.
"""
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "blender"))

import bpy  # noqa: E402
import clockwork_garden as cg  # noqa: E402
from animation import clockwork_performance as P  # noqa: E402
from blender.adapters.production import BindingError  # noqa: E402

CHECKS = []


def check(name, cond):
    CHECKS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name, flush=True)
    if not cond:
        raise AssertionError(name)


def loc(obj):
    return tuple(obj.matrix_world.translation)


def main():
    S = cg.build_scene("smooth")
    check("scene built with robot+set", len(bpy.data.objects) > 300)
    cg.apply_frame(S, 2.0)
    bpy.context.view_layer.update()
    root_a = loc(S["root"])
    wrist_a = loc(S["limbs"]["arm_r"][2])
    cam_a = loc(S["cam"])
    check("no giant scale accidents",
          all(max(o.dimensions) < 3.0 for o in bpy.data.objects
              if o.type == 'MESH' and o.name not in (
                  "Sky", "Terrace", "Arch0", "Arch1", "Rail")
              and not o.name.startswith(("Skyline", "TileLine"))))
    cg.apply_frame(S, 10.0)
    bpy.context.view_layer.update()
    check("root moved", math.dist(root_a, loc(S["root"])) > 0.3)
    check("IK wrist moved", math.dist(
        wrist_a, loc(S["limbs"]["arm_r"][2])) > 0.2)
    # L wrist locked to crank handle at t=10
    hand_l = loc(S["limbs"]["arm_l"][2])
    check("hand on crank handle",
          math.dist(hand_l, P.crank_handle(10.0)) < 0.03)
    check("crank rotated", abs(S["crank"].rotation_euler.y) > 1.0)
    # fingers articulated by grip contract
    finger = S["bones"]["finger_index_base.L"]
    check("finger joint rotated", abs(finger.rotation_euler.x) > 0.1)
    # pod planted at rest after release
    check("pod planted", math.dist(loc(S["pod"]), P.POD_REST) < 0.02)
    # cloth mesh vertices moved from build pose
    cloth_z = [v.co.z for v in S["scarf_mesh"].vertices]
    check("cloth bake applied", max(cloth_z) - min(cloth_z) > 0.2)
    # hair curve points applied
    pts = S["hair_curves"]["sideL_0"].splines[0].points
    check("hair bake applied", pts[-1].co.z < -0.2)
    # camera + lights from contracts
    check("camera moved", math.dist(cam_a, loc(S["cam"])) > 0.3)
    check("key light energy set",
          S["lights"]["light_key"].data.energy > 50)
    # facial replacement: neutral mouth visible at t=10
    check("facial part visibility",
          not S["mouths"]["mouth_rest"].hide_render
          and S["mouths"]["mouth_wonder"].hide_render)
    cg.apply_frame(S, 15.5)
    bpy.context.view_layer.update()
    check("wonder mouth at bloom",
          not S["mouths"]["mouth_wonder"].hide_render)
    check("flower bloomed", S["flower_head"].scale.x > 0.8)
    # deterministic out-of-order sampling
    cg.apply_frame(S, 10.0)
    bpy.context.view_layer.update()
    first = (loc(S["root"]), loc(S["limbs"]["arm_l"][2]),
             loc(S["cam"]))
    cg.apply_frame(S, 3.0)
    cg.apply_frame(S, 10.0)
    bpy.context.view_layer.update()
    second = (loc(S["root"]), loc(S["limbs"]["arm_l"][2]),
              loc(S["cam"]))
    check("deterministic scrub", all(
        math.dist(a, b) < 1e-5 for a, b in zip(first, second)))
    # missing binding fails loudly
    saved = S["bindings"].camera_object
    S["bindings"].camera_object = None
    try:
        cg.apply_frame(S, 10.0)
        check("missing binding raises", False)
    except BindingError:
        check("missing binding raises", True)
    S["bindings"].camera_object = saved
    # stop-motion holds: same pose for both frames of a pair
    S2 = cg.build_scene("stop")
    cg.apply_frame(S2, 10.0)
    bpy.context.view_layer.update()
    a = loc(S2["limbs"]["arm_l"][2])
    cg.apply_frame(S2, 10.0 + 1 / 24)
    bpy.context.view_layer.update()
    b = loc(S2["limbs"]["arm_l"][2])
    check("stop-motion hold identical", math.dist(a, b) < 1e-5)
    # representative render
    sc = cg.configure_render(S2, "270x480", 4, True)
    cg.apply_frame(S2, 15.5)
    with tempfile.TemporaryDirectory() as td:
        sc.render.filepath = os.path.join(td, "probe.png")
        bpy.ops.render.render(write_still=True)
        check("representative frame renders",
              os.path.getsize(sc.render.filepath) > 10000)
    print("CLOCKWORK_BLENDER_TEST PASS %d checks" % len(CHECKS),
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
