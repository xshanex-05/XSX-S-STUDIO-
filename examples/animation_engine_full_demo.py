"""Runnable example: every pure-python animation system composed
through the Blender adapters, with no Blender installed.

Run from repo root:
    python3 examples/animation_engine_full_demo.py

A detective reaches for a lantern in a storm at dawn, on twos:
curves + clip engine (reach + prop-grab event) + character motion
(walk base) + hand/foot IK + finger grip seated on the prop +
facial replacement parts + stop-motion imperfection + cloth scarf
bake + hair bake + weather-driven rain particles + depth layers +
procedural set props + lighting timeline + camera push-in.  Every
system lands in blender.adapters contracts on one shared clock via
ShotSampler, which is exactly what a Blender scene builder would
consume frame by frame (see blender/adapters/apply.py).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.clip_engine import (
    Clip, ClipEngine, ClipInstance, Marker, Track)
from animation.curves import ScalarCurve
from animation.stop_motion import ImperfectionEngine
from blender.adapters import (
    ShotSampler, SpaceMapping, curve_to_fcurve_points,
    layer_contracts, props_to_contracts, sample_curve,
    solve_foot_target)
from cinematography.camera_rig import CameraMove, CameraState
from environment import default_stack, forest
from environment.weather import WeatherSystem
from physics.cloth_profiles import ClothSim
from physics.hair_system import detective_hair

# Detective is ~7.25 head-units to the ground; scale to ~1.8 m.
MAPPING = SpaceMapping(scale=0.25, ground_y=7.25)


def build_shot():
    clip = Clip("reach_for_lantern", tracks=[
        Track("hand_r.location_2d",
              [(0.0, (0.2, 2.8), "smooth"),
               (0.5, (0.9, 2.2), "smooth"),
               (1.0, (0.9, 2.2))]),
        Track("grip_amount",
              [(0.0, 0.0, "linear"), (0.5, 0.8, "linear"),
               (1.0, 0.8)]),
    ], events=[Marker(0.5, "prop_grab",
                      {"prop": "lantern",
                       "prop_center": (0.0, 0.9, 0.4),
                       "prop_radius": 0.125, "side": "R"})],
        duration=1.0)
    engine = ClipEngine()
    engine.add(ClipInstance(clip))

    scarf = ClothSim.chain([(0.12 * i, 0.0) for i in range(9)],
                           profile="scarf", wind=(0.6, 0.0))
    weather = WeatherSystem("storm", seed=5)
    return ShotSampler(
        pose_source=engine,
        motion_phase=lambda t: (t / 1.9) % 1.0,
        hand_ik=dict(shoulder=(0.2, 1.6), target=(0.9, 2.2),
                     upper_arm=1.12, forearm=1.04, side="R",
                     name="hand_r_ik"),
        grip=lambda t: 0.2,
        facial=dict(expression="determined",
                    viseme_keys=[(0.0, "rest"), (0.4, "A"),
                                 (0.8, "rest")],
                    mode="replacement", blink=False),
        cloth_bake=scarf.bake(1.0, fps=24.0), cloth_name="scarf",
        cloth_pinned=(0,),
        hair_bake=detective_hair(mode="held",
                                 wind=(0.4, 0.0)).bake(1.0, fps=24.0),
        weather=weather, weather_particles=(1.0, 3),
        lighting=[(0.0, "dawn"), (2.6, "golden"), (5.2, "dusk")],
        camera=(CameraState.look_at((0.0, -6.0, 1.6),
                                    (0.0, 0.0, 1.2), focal_mm=44.0),
                [CameraMove("push_in", 0.3, duration=2.0)]),
        mapping=MAPPING, stop_motion=12,
        imperfection=ImperfectionEngine(project="little-light",
                                        shot="lantern-reach"))


def main():
    print("== curves ==")
    for name in ("linear", "smootherstep", "ease_out_back", "spring"):
        print(name, [round(sample_curve(name, t), 3)
                     for t in (0, .25, .5, .75, 1)])
    curve = ScalarCurve([(0.0, 0.0, "linear"), (0.5, 1.0, "stepped"),
                         (1.0, 0.0)])
    print("fcurve points", curve_to_fcurve_points(curve, fps=24.0))

    print("\n== environment dressing ==")
    for layer in layer_contracts(default_stack(), camera_x=1.0):
        print("layer %-10s band=%-10s y=%+.2f parallax=%.2f "
              "haze=%.2f" % (layer.name, layer.band, layer.location_y,
                             layer.parallax_factor, layer.haze_factor))
    props = props_to_contracts(forest(seed=7, trees=6))
    print("props", len(props), "first:", props[0].kind,
          props[0].variant, [round(c, 2) for c in
                             props[0].transform.location])

    print("\n== foot IK (planted near foot) ==")
    from animation.ik import FootTarget
    foot = solve_foot_target((0.0, 3.38),
                             FootTarget((0.5, 6.94), pitch_deg=5.0),
                             1.82, 1.84, mapping=MAPPING)
    print("reached", foot.reached, "end",
          [round(c, 3) for c in foot.end],
          "flexion %.1f deg" % foot.flexion_deg)

    print("\n== composed shot, on twos (12 poses into 24 fps) ==")
    shot = build_shot()
    for frame in (0, 11, 12, 13, 24):
        sample = shot.sample_frame(frame)
        hand = sample.pose.transform_dict()["hand_r"]
        print(
            "frame %2d pose %2d%s t=%.3f hand=%s events=%s "
            "grip=%s holding=%s face=%s cloth_tip=%s hair=%d strands "
            "rain=%d weather=%s key=%.0fW cam_y=%.2f exposure=%.3f"
            % (sample.frame, sample.timing.pose_index,
               "*" if sample.timing.is_first_of_hold else " ",
               sample.time,
               [round(c, 3) for c in hand.location],
               [e.name for e in sample.events],
               sample.hand.state, sample.hand.holding,
               sample.facial.replacement_key,
               [round(c, 3) for c in sample.cloth.points[-1]],
               sample.hair.strand_count, len(sample.particles),
               sample.weather.profile,
               sample.lighting.light_dict()["light_key"].energy,
               sample.camera.location[1], sample.exposure))

    grab = shot.sample_frame(12)
    print("\nprop grip: verdict=%s wrap=%.0f deg contacts=%d "
          "penetration=%.3f" % (grab.hand.prop_verdict,
                                grab.hand.prop_wrap_deg,
                                grab.hand.prop_contact_count,
                                grab.hand.prop_penetration))
    print("finger rotations (rad):",
          {k: [round(v, 2) for v in euler]
           for k, euler in sorted(
               grab.hand.joint_rotations_rad().items())[:3]})
    print("shape keys:",
          {k: round(v, 2) for k, v in
           grab.facial.shape_key_dict().items() if v > 0})
    print("IK end == clip hand:",
          [round(c, 3) for c in grab.ik[0].end], "reached",
          grab.ik[0].reached)

    samples = shot.sample_range(1.0)
    fired = [e.name for s in samples for e in s.events]
    print("\nevents over 1s (fire once):", fired)
    print("frame 12 contract JSON bytes:",
          len(json.dumps(grab.to_dict())))
    again = build_shot().sample_frame(12)
    print("deterministic replay identical:",
          again.to_dict() == grab.to_dict())


if __name__ == "__main__":
    main()
