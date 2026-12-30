"""Lighting profiles 2 tests (pure python, no bpy)."""
import ast
import copy
import math
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "blender"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lighting_presets as LP
import lighting_profiles2 as L2

EXPECTED = {
    "soft_morning", "blue_hour", "moonlight", "candle",
    "lantern_village", "foggy_forest", "heavy_rain", "storm",
    "neon_night", "magical", "silhouette", "dreamlike",
    "cold_winter", "aurora_night",
}


class ProfileLibraryTest(unittest.TestCase):
    def test_fourteen_profiles_all_valid(self):
        self.assertEqual(set(L2.PROFILE_NAMES), EXPECTED)
        self.assertEqual(len(L2.PROFILES), 14)
        for name, profile in L2.PROFILES.items():
            self.assertEqual(L2.profile_errors(profile), [], name)
            self.assertEqual(set(profile.keys()), L2.PROFILE_KEYS, name)
            # base schema intact: the old interpolator still consumes it
            mid = LP.lerp_preset(profile, LP.PRESETS["dawn"], 0.5)
            self.assertEqual(len(mid["sky"]), 4, name)

    def test_no_duplication_of_existing_presets(self):
        # Only "storm" overlaps, and it is the original preset extended,
        # not re-authored data.
        overlap = set(L2.PROFILE_NAMES) & set(LP.PRESET_NAMES)
        self.assertEqual(overlap, {"storm"})
        for key in L2.BASE_KEYS:
            self.assertEqual(L2.PROFILES["storm"][key],
                             LP.PRESETS["storm"][key], key)
        merged = L2.merged_profiles()
        self.assertIn("storm", merged)
        self.assertIn("storm_v2", merged)
        self.assertEqual(len(merged),
                         len(LP.PRESETS) + len(L2.PROFILES))

    def test_looks_are_actually_distinct(self):
        # Mood intent checks: candle is warm/dim, silhouette is
        # backlit, fog is dense, neon blooms, winter is bright/cool.
        p = L2.PROFILES
        self.assertLess(p["candle"]["color_temp_k"], 2500)
        self.assertLess(p["candle"]["key"]["energy"],
                        p["soft_morning"]["key"]["energy"])
        self.assertGreater(p["silhouette"]["rim"]["energy"],
                           8 * p["silhouette"]["key"]["energy"])
        self.assertGreater(p["foggy_forest"]["fog_density"],
                           p["soft_morning"]["fog_density"] * 3)
        self.assertGreater(p["neon_night"]["bloom"],
                           p["cold_winter"]["bloom"])
        self.assertEqual(p["heavy_rain"]["rain"], 1.0)
        self.assertEqual(p["aurora_night"]["aurora"], 1.0)
        self.assertGreater(p["lantern_village"]["practical"],
                           p["moonlight"]["practical"])
        skies = {tuple(p[name]["sky"][0]) for name in p}
        self.assertEqual(len(skies), len(p))

    def test_get_profile_copies_and_resolves_both_libraries(self):
        dawn = L2.get_profile("dawn")  # from lighting_presets
        self.assertEqual(set(dawn.keys()), L2.PROFILE_KEYS)
        dawn["key"]["energy"] = -1
        self.assertGreater(LP.PRESETS["dawn"]["key"]["energy"], 0)
        with self.assertRaises(KeyError):
            L2.get_profile("no_such_mood")


class InterpolationTest(unittest.TestCase):
    def test_endpoints_and_midpoint(self):
        a, b = L2.PROFILES["candle"], L2.PROFILES["aurora_night"]
        self.assertEqual(L2.lerp_profile(a, b, 0), a)
        self.assertEqual(L2.lerp_profile(a, b, 1), b)
        self.assertEqual(L2.lerp_profile(a, b, -3), a)   # clamped
        self.assertEqual(L2.lerp_profile(a, b, 7), b)
        mid = L2.lerp_profile(a, b, 0.5)
        self.assertAlmostEqual(mid["bloom"],
                               (a["bloom"] + b["bloom"]) / 2)
        self.assertAlmostEqual(mid["aurora"], 0.5)
        n = math.sqrt(sum(c * c for c in mid["sun_dir"]))
        self.assertAlmostEqual(n, 1.0, places=6)
        self.assertEqual(L2.profile_errors(mid), [])

    def test_string_fields_step_at_midpoint(self):
        a, b = L2.PROFILES["foggy_forest"], L2.PROFILES["cold_winter"]
        self.assertEqual(
            L2.lerp_profile(a, b, 0.49)["particle_kind"], "dust")
        self.assertEqual(
            L2.lerp_profile(a, b, 0.51)["particle_kind"], "snow")

    def test_dawn_to_night_timeline(self):
        timeline = L2.dawn_to_night_timeline(60.0)
        self.assertEqual(timeline[0], (0.0, "dawn"))
        self.assertEqual(timeline[-1], (60.0, "moonlight"))
        # ends hold, stars rise overall, practicals peak in the village
        self.assertEqual(L2.profile_at(timeline, -5)["sky"],
                         L2.get_profile("dawn")["sky"])
        self.assertGreater(L2.profile_at(timeline, 60)["stars"],
                           L2.profile_at(timeline, 0)["stars"])
        village_t = dict((name, t) for t, name in timeline)
        self.assertGreater(
            L2.profile_at(timeline,
                          village_t["lantern_village"])["practical"],
            L2.profile_at(timeline, 20)["practical"])
        # continuity across every stop
        for t, _name in timeline[1:-1]:
            before = L2.profile_at(timeline, t - 0.01)
            after = L2.profile_at(timeline, t + 0.01)
            self.assertAlmostEqual(before["key"]["energy"],
                                   after["key"]["energy"], delta=3.0)
        with self.assertRaises(ValueError):
            L2.dawn_to_night_timeline(0)
        with self.assertRaises(ValueError):
            L2.profile_at([], 0)

    def test_named_timelines_resolve(self):
        for name, timeline in L2.TIMELINES.items():
            for _t, profile_name in timeline:
                L2.get_profile(profile_name)  # must not raise
            state = L2.profile_at(timeline, timeline[-1][0] / 2)
            self.assertEqual(L2.profile_errors(state), [], name)


class AnimatedEffectsTest(unittest.TestCase):
    def test_fire_flicker_bounded_and_deterministic(self):
        values = [L2.fire_flicker(t / 24.0, seed=3) for t in range(480)]
        self.assertTrue(all(0.62 <= v <= 1.25 for v in values))
        self.assertGreater(max(values) - min(values), 0.15)
        self.assertEqual(values, [L2.fire_flicker(t / 24.0, seed=3)
                                  for t in range(480)])
        self.assertNotEqual(values[10],
                            L2.fire_flicker(10 / 24.0, seed=4))

    def test_lantern_cascade_staggers_ignition(self):
        dark = L2.lantern_cascade(-1.0, count=8)
        self.assertEqual(dark, [0.0] * 8)
        early = L2.lantern_cascade(0.9, count=8, stagger=0.35, ramp=0.8)
        self.assertGreater(early[0], 0.8)       # first lantern lit
        self.assertEqual(early[-1], 0.0)        # last still dark
        lit = L2.lantern_cascade(30.0, count=8)
        self.assertTrue(all(0.8 < v < 1.15 for v in lit))
        self.assertEqual(L2.lantern_cascade(1.0, count=0), [])
        with self.assertRaises(ValueError):
            L2.lantern_cascade(1.0, ramp=0)

    def test_lightning_pulses_and_schedule(self):
        self.assertEqual(
            L2.lightning_intensity(0.5, strike_times=[10.0]), 0.0)
        peak = L2.lightning_intensity(10.0, strike_times=[10.0])
        self.assertGreater(peak, 0.95)
        # second pulse re-brightens after the first decay
        dip = L2.lightning_intensity(10.06, strike_times=[10.0])
        second = L2.lightning_intensity(10.10, strike_times=[10.0])
        self.assertGreater(second, dip)
        self.assertEqual(
            L2.lightning_intensity(11.0, strike_times=[10.0]), 0.0)
        schedule = L2.lightning_schedule(60.0, seed=5)
        self.assertEqual(schedule, L2.lightning_schedule(60.0, seed=5))
        self.assertTrue(all(0.0 <= t < 60.0 for t in schedule))
        gaps = [b - a for a, b in zip(schedule, schedule[1:])]
        self.assertTrue(all(g >= 0.8 for g in gaps))

    def test_aurora_bands_animate(self):
        a = L2.aurora_state(0.0, intensity=1.0)
        b = L2.aurora_state(7.0, intensity=1.0)
        self.assertEqual(len(a["bands"]), 3)
        self.assertTrue(0.0 < a["intensity"] <= 1.0)
        self.assertNotEqual(a["bands"][0]["phase"],
                            b["bands"][0]["phase"])
        self.assertEqual(L2.aurora_state(3.0, intensity=0.0)["intensity"],
                         0.0)

    def test_animated_state_folds_effects_without_mutating(self):
        before = copy.deepcopy(L2.PROFILES)
        storm_tl = [(0.0, "heavy_rain"), (10.0, "heavy_rain")]
        # find a seeded strike and sample on it
        strike = L2.lightning_schedule(30.0, seed=2)[0]
        state = L2.animated_state(strike, timeline=storm_tl, seed=2)
        self.assertGreater(state["effects"]["lightning"], 0.9)
        base = L2.get_profile("heavy_rain")
        self.assertGreater(state["profile"]["exposure"],
                           base["exposure"])
        self.assertGreater(state["profile"]["key"]["energy"],
                           base["key"]["energy"])
        # lanterns start dark, so practical is scaled down at t<0
        night = L2.animated_state(
            -2.0, timeline=[(0.0, "lantern_village")], seed=1,
            effects=("lantern",))
        self.assertLess(night["profile"]["practical"],
                        L2.PROFILES["lantern_village"]["practical"])
        self.assertEqual(L2.PROFILES, before)


class ApplyProfileTest(unittest.TestCase):
    def test_no_bpy_at_top_level(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "blender", "lighting_profiles2.py")
        with open(path) as fh:
            tree = ast.parse(fh.read())
        top_imports = [node for node in tree.body
                       if isinstance(node, (ast.Import, ast.ImportFrom))]
        imported = set()
        for node in top_imports:
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0]
                                for a in node.names)
            elif node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("bpy", imported)
        self.assertNotIn("mathutils", imported)

    def _fake_bpy(self):
        objects = {}

        class FakeData:
            pass

        bpy = types.SimpleNamespace()
        bpy.data = types.SimpleNamespace()

        def lights_new(name, type):  # noqa: A002 - bpy signature
            return types.SimpleNamespace(name=name, type=type,
                                         energy=0.0, color=None)

        def objects_new(name, data):
            obj = types.SimpleNamespace(name=name, data=data,
                                        location=None)
            objects[name] = obj
            return obj

        bpy.data.lights = types.SimpleNamespace(new=lights_new)
        bpy.data.objects = types.SimpleNamespace(
            get=lambda name: objects.get(name), new=objects_new)
        linked = []
        scene = types.SimpleNamespace(
            view_settings=types.SimpleNamespace(exposure=0.0),
            world=types.SimpleNamespace(color=None, node_tree=None),
            collection=types.SimpleNamespace(
                objects=types.SimpleNamespace(link=linked.append)))
        bpy.context = types.SimpleNamespace(scene=scene)
        return bpy, scene, objects, linked

    def test_apply_creates_then_updates_own_lights_only(self):
        bpy, scene, objects, linked = self._fake_bpy()
        applied = L2.apply_profile(L2.get_profile("candle"),
                                   bpy_module=bpy)
        self.assertEqual(sorted(objects),
                         ["XSX2_bounce", "XSX2_fill", "XSX2_key",
                          "XSX2_rim"])
        self.assertEqual(len(linked), 4)
        self.assertEqual(objects["XSX2_key"].data.energy,
                         L2.PROFILES["candle"]["key"]["energy"])
        self.assertEqual(scene.view_settings.exposure,
                         L2.PROFILES["candle"]["exposure"])
        self.assertEqual(applied["world"]["color"],
                         L2.PROFILES["candle"]["sky"][1])
        # second apply updates in place, creates nothing new
        L2.apply_profile(L2.get_profile("moonlight"), bpy_module=bpy)
        self.assertEqual(len(objects), 4)
        self.assertEqual(len(linked), 4)
        self.assertEqual(objects["XSX2_key"].data.energy,
                         L2.PROFILES["moonlight"]["key"]["energy"])

    def test_apply_rejects_invalid_profile(self):
        bad = L2.get_profile("candle")
        bad["stars"] = 5.0
        with self.assertRaises(ValueError):
            L2.apply_profile(bad, bpy_module=types.SimpleNamespace())


if __name__ == "__main__":
    unittest.main()
