"""V3 production pipeline: performance data, gait locks, hold
policy, apply_shot_sample bindings (pure python)."""
import math
import unittest

from animation import lantern_performance as P
from blender.adapters import ShotSampler
from blender.adapters.contracts import (
    HandGripContract, Transform)
from blender.adapters.ik_hand import grip_contract
from blender.adapters.production import (
    BindingError, SceneBindings, apply_shot_sample)
from environment.weather import WeatherSystem


class Fake:
    def __init__(self):
        self.location = None
        self.rotation_euler = None
        self.rotation_quaternion = None
        self.scale = None
        self.parent = None
        self.hide_viewport = self.hide_render = False
        self.data = None


class PerformanceTests(unittest.TestCase):
    def test_grab_event_and_no_prop_jump(self):
        events = P.ENGINE.events_between(0, P.DURATION)
        self.assertEqual([e[2].name for e in events], ["prop_grab"])
        before = P.lantern_state(P.GRAB_T - 0.001)[0]
        at = P.lantern_state(P.GRAB_T)[0]
        self.assertLess(math.dist(before, at), 0.01)
        self.assertEqual(P.hand_target(P.GRAB_T), P.HANDLE_REST)

    def test_stance_foot_locked(self):
        # R stance 0.8-1.2: world target must not slide
        pts = [P.foot_target("R", t)[0]
               for t in (0.85, 1.0, 1.15)]
        for p in pts[1:]:
            self.assertAlmostEqual(p[0], pts[0][0], places=9)
            self.assertAlmostEqual(p[1], pts[0][1], places=9)

    def test_swing_foot_lifts_and_lands_ahead(self):
        mid = P.foot_target("R", 1.4)
        self.assertFalse(mid[2])
        self.assertGreater(mid[0][2], 0.12)
        land = P.foot_target("R", 1.65)
        self.assertTrue(land[2])
        self.assertLess(land[1], 0)  # heel-strike pitch

    def test_deterministic_out_of_order(self):
        a = [P.channels(t) for t in (100 / 24, 10 / 24, 100 / 24)]
        self.assertEqual(a[0], a[2])
        self.assertEqual(P.foot_target("L", 2.3),
                         P.foot_target("L", 2.3))

    def test_kneel_support_and_com_drop(self):
        self.assertLess(P.com_state(6.4)["z"], P.com_state(4.2)["z"])
        left = P.foot_target("L", 6.4)
        self.assertTrue(left[2])
        self.assertAlmostEqual(left[0][2], 0.07, places=6)

    def test_blink_nonperiodic(self):
        gaps = [b - a for a, b in zip(P.BLINKS, P.BLINKS[1:])]
        self.assertGreater(len(set(round(g, 3) for g in gaps)), 1)


class HoldPolicyTests(unittest.TestCase):
    def _sampler(self, stop):
        return ShotSampler(
            pose_source=P.ENGINE,
            weather=WeatherSystem("fireflies", seed=5),
            weather_particles=(2.0, 3),
            lighting=[(0.0, "dusk"), (1.5, "golden")],
            stop_motion=12 if stop else None)

    def test_stop_holds_weather_particles_lighting(self):
        s = self._sampler(True)
        a, b = s.sample(1.0), s.sample(1.0 + 1 / 24)
        self.assertEqual(a.particles, b.particles)
        self.assertEqual(a.lighting.time, b.lighting.time)
        self.assertEqual(a.weather.time, b.weather.time)
        self.assertEqual(a.weather.ambient_dim,
                         b.weather.ambient_dim)

    def test_smooth_continuous(self):
        s = self._sampler(False)
        a, b = s.sample(1.0), s.sample(1.0 + 1 / 24)
        self.assertNotEqual(a.lighting.time, b.lighting.time)


class ApplyShotSampleTests(unittest.TestCase):
    def _sample_and_bindings(self):
        sampler = ShotSampler(
            pose_source=P.ENGINE,
            grip=lambda t: 0.7, stop_motion=None)
        sample = sampler.sample(7.2)
        bones = {name: Fake()
                 for name in grip_contract(0.7).joint_rotations_rad()}
        bindings = SceneBindings(
            finger_bones=bones, prop_object=Fake(),
            required=("hand", "prop"))
        return sample, bindings, bones

    def test_apply_flows_to_objects(self):
        sample, bindings, bones = self._sample_and_bindings()
        prop = Transform("Lantern", (0.62, -0.28, 0.2))
        report = apply_shot_sample(sample, bindings,
                                   prop_transform=prop)
        self.assertEqual(len(report["hand"]), len(bones))
        self.assertTrue(all(b.rotation_euler is not None
                            for b in bones.values()))
        self.assertEqual(bindings.prop_object.location,
                         (0.62, -0.28, 0.2))

    def test_missing_binding_fails_loudly(self):
        sample, bindings, _ = self._sample_and_bindings()
        bindings.finger_bones = {}
        with self.assertRaises(BindingError):
            apply_shot_sample(sample, bindings)

    def test_missing_finger_joint_fails(self):
        sample, bindings, bones = self._sample_and_bindings()
        bones.pop(next(iter(bones)))
        with self.assertRaises(KeyError):
            apply_shot_sample(sample, bindings)


if __name__ == "__main__":
    unittest.main()
