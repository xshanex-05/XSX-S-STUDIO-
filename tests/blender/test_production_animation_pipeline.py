"""Real Blender integration test for the v3 production pipeline.

Run: blender -b --python tests/blender/test_production_animation_pipeline.py
Builds the real Lantern Keeper v3 scene, applies ShotSampler
samples through apply_shot_sample, and asserts actual Blender
objects move: IK joints, finger pivots, prop, cloth mesh vertices,
hair curve points, facial replacement visibility, camera, light.
Also: stop-motion holds, smooth continuity, deterministic
out-of-order sampling, missing-binding failure.  Prints
BLENDER_INTEGRATION_PASS and exits 0, or raises (nonzero exit).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "blender"))

import bpy  # noqa: E402
import lantern_keeper_v3 as V3  # noqa: E402
from blender.adapters.production import BindingError  # noqa: E402


def loc(obj):
    bpy.context.view_layer.update()
    return tuple(obj.matrix_world.translation)


def dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def main():
    S = V3.build_scene("smooth")
    G = S["girl"]
    checks = []

    def check(name, cond):
        checks.append((name, bool(cond)))
        print(("PASS " if cond else "FAIL ") + name, flush=True)
        assert cond, name

    # character + IK move between walk and hero
    V3.apply_frame(S, 2.0, "smooth")
    root_walk, wrist_walk = loc(G["root"]), loc(G["wrR"])
    knee_walk = loc(G["kneeR"])
    cloth_walk = [tuple(v.co) for v in S["scarf"].data.vertices]
    V3.apply_frame(S, 11.4, "smooth")
    check("root moves", dist(root_walk, loc(G["root"])) > 0.5)
    check("wrist IK moves to hero", loc(G["wrR"])[2] > 1.3)
    check("wrist changed", dist(wrist_walk, loc(G["wrR"])) > 0.5)
    check("knee IK moves", dist(knee_walk, loc(G["kneeR"])) > 0.1)

    # finger joints articulate between open and grip
    V3.apply_frame(S, 5.0, "smooth")
    open_rot = tuple(S["bones"]["finger_index_base.R"]
                     .rotation_euler)
    V3.apply_frame(S, 7.4, "smooth")
    grip_rot = tuple(S["bones"]["finger_index_base.R"]
                     .rotation_euler)
    check("finger joint articulates",
          abs(grip_rot[0] - open_rot[0]) > 0.2)

    # prop: at rest before grab, attached (raised) after, no jump
    V3.apply_frame(S, 6.9, "smooth")
    before = loc(S["lant"])
    V3.apply_frame(S, 7.0, "smooth")
    check("prop no jump at grab", dist(before, loc(S["lant"])) < 0.05)
    V3.apply_frame(S, 11.4, "smooth")
    check("prop raised with hand", loc(S["lant"])[2] > 0.85)

    # cloth mesh + hair curve actually deform
    cloth_hero = [tuple(v.co) for v in S["scarf"].data.vertices]
    check("cloth vertices move",
          max(dist(a, b) for a, b in zip(cloth_walk, cloth_hero))
          > 0.3)
    hair = S["bindings"].hair_curves["sideR_0"]
    pts_a = [tuple(p.co) for p in hair.splines[0].points]
    V3.apply_frame(S, 3.0, "smooth")
    pts_b = [tuple(p.co) for p in hair.splines[0].points]
    check("hair points move",
          max(dist(a[:3], b[:3]) for a, b in zip(pts_a, pts_b))
          > 0.001)

    # facial replacement swaps + camera/lighting change
    V3.apply_frame(S, 5.0, "smooth")
    check("mouth rest visible",
          not bpy.data.objects["Mouth"].hide_render)
    cam_a, energy_a = loc(S["cam"]), S["lant_light"].data.energy
    V3.apply_frame(S, 9.2, "smooth")
    check("mouth wonder visible",
          not bpy.data.objects["V3MouthWonder"].hide_render)
    check("camera moves", dist(cam_a, loc(S["cam"])) > 0.3)
    check("lantern light ignites",
          S["lant_light"].data.energy > energy_a + 10)

    # deterministic out-of-order: frame 100, 10, 100 identical
    V3.apply_frame(S, 100 / 24, "smooth")
    first = (loc(G["wrR"]), loc(S["lant"]), loc(S["cam"]))
    V3.apply_frame(S, 10 / 24, "smooth")
    V3.apply_frame(S, 100 / 24, "smooth")
    second = (loc(G["wrR"]), loc(S["lant"]), loc(S["cam"]))
    check("out-of-order deterministic",
          all(dist(a, b) < 1e-6 for a, b in zip(first, second)))

    # stop-motion holds: two output frames, one pose
    S2 = V3.build_scene("stop")
    V3.apply_frame(S2, 50 / 24, "stop")
    held_a = loc(S2["girl"]["wrR"])
    V3.apply_frame(S2, 51 / 24, "stop")
    check("stop pose held on twos",
          dist(held_a, loc(S2["girl"]["wrR"])) < 1e-6)
    V3.apply_frame(S2, 52 / 24, "stop")
    check("stop pose advances",
          dist(held_a, loc(S2["girl"]["wrR"])) > 0.001)

    # missing binding fails loudly
    S2["bindings"].finger_bones = {}
    try:
        V3.apply_frame(S2, 7.4, "stop")
        check("missing binding raises", False)
    except (BindingError, KeyError):
        check("missing binding raises", True)

    print("BLENDER_INTEGRATION_PASS %d checks" % len(checks),
          flush=True)


if __name__ == "__main__":
    main()
