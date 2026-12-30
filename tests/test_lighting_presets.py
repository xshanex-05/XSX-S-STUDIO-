"""Lighting preset library tests (pure python, no bpy)."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "blender"))
import lighting_presets as LP


class PresetSchemaTest(unittest.TestCase):
    def test_all_presets_complete(self):
        required = {"sky", "sky_strength", "sun_color", "sun_strength",
                    "sun_dir", "key", "rim", "fill", "bounce",
                    "fog_color", "fog_density", "exposure", "practical",
                    "stars", "godray", "cloud", "horizon_glow"}
        self.assertGreaterEqual(len(LP.PRESETS), 8)
        for name, p in LP.PRESETS.items():
            self.assertEqual(set(p.keys()), required, name)
            self.assertEqual(len(p["sky"]), 4, name)
            for light in ("key", "rim", "fill", "bounce"):
                self.assertEqual(set(p[light].keys()),
                                 {"color", "energy", "pos"}, name)
                self.assertGreater(p[light]["energy"], 0, name)
            n = math.sqrt(sum(c * c for c in p["sun_dir"]))
            self.assertAlmostEqual(n, 1.0, places=5, msg=name)
            for v in (p["stars"], p["godray"]):
                self.assertTrue(0.0 <= v <= 1.0, name)
            self.assertGreater(p["fog_density"], 0, name)

    def test_lerp_endpoints_and_midpoint(self):
        a, b = LP.PRESETS["dawn"], LP.PRESETS["moon_night"]
        self.assertEqual(LP.lerp_preset(a, b, 0)["sky"][0], a["sky"][0])
        self.assertEqual(LP.lerp_preset(a, b, 1)["sky"][0], b["sky"][0])
        mid = LP.lerp_preset(a, b, 0.5)
        self.assertAlmostEqual(mid["stars"], (a["stars"] + b["stars"]) / 2)
        n = math.sqrt(sum(c * c for c in mid["sun_dir"]))
        self.assertAlmostEqual(n, 1.0, places=5)
        # practicals rise at night, god rays fall
        self.assertGreater(b["practical"], a["practical"])
        self.assertLess(b["godray"], a["godray"])

    def test_timeline_holds_and_interpolates(self):
        tl = [(0.0, "dawn"), (2.6, "golden"), (5.2, "dusk"),
              (8.0, "moon_night")]
        self.assertEqual(LP.preset_at(tl, -1)["sky"][0],
                         LP.PRESETS["dawn"]["sky"][0])
        self.assertEqual(LP.preset_at(tl, 99)["sky"][0],
                         LP.PRESETS["moon_night"]["sky"][0])
        # sun sinks dawn -> dusk, stars rise dusk -> night
        self.assertLess(LP.preset_at(tl, 5.2)["sun_dir"][2],
                        LP.preset_at(tl, 2.6)["sun_dir"][2])
        self.assertGreater(LP.preset_at(tl, 8.0)["stars"],
                           LP.preset_at(tl, 5.2)["stars"])
        # continuity: no jumps across segment boundaries
        for t in (2.6, 5.2):
            before = LP.preset_at(tl, t - 0.001)["key"]["energy"]
            after = LP.preset_at(tl, t + 0.001)["key"]["energy"]
            self.assertAlmostEqual(before, after, delta=2.0)


if __name__ == "__main__":
    unittest.main()
