"""Hands/body v15 invariants (character/body3d.py): the four
named v14 faults -- domed fist, sausage envelope fingers,
pointy shoulders, orange hands.  Baselines are v14
(hands-v14-metrics.json).  API, mesh names, prop size and
wrist targets preserved; v14 invariants still hold."""
import unittest
from collections import Counter

import numpy as np

from animation.hands_v15_proof import (V14, envelope_taper,
                                       shoulder_metrics,
                                       skin_metrics)
from animation.hands_v14_proof import (body_metrics,
                                       deformation_metrics,
                                       envelope_metrics,
                                       hand_metrics)
from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, _hand_skin, build_body)
from presets.detective import PRESETS

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])


class TestFistFlatV15(unittest.TestCase):
    def test_domes_flattened_not_erased(self):
        fist = hand_metrics(1.0)
        self.assertTrue(fist["finite"])
        # relief/crest well under v14's domed read, still a
        # hint of knuckle (not a featureless slab)
        self.assertLess(fist["domes"]["relief_mean"],
                        0.75 * V14["fist_relief_mean"])
        self.assertGreater(fist["domes"]["relief_mean"], 0.0006)
        # finger tubes no longer protrude past the bridge
        # skin (v14 middle finger +0.0035: the visible dome)
        self.assertLess(fist["domes"]["finger_z_protrusion_max"],
                        0.0)
        self.assertGreater(fist["domes"]["skin_over_mcp_min"],
                           0.008)
        # open hand keeps its v14 width (flattening is a
        # fist-only deformation, not smaller fingers)
        open_m = hand_metrics(0.05)
        self.assertGreater(min(open_m["finger_prox_widths"][:3]),
                           0.052)
        self.assertGreater(min(open_m["finger_tip_widths"][:3]),
                           0.030)

    def test_both_hands_grips_finite_names_kept(self):
        for side in (-1, 1):
            for grip in (0.0, 0.35, 0.7, 1.0):
                meshes = _hand(np.zeros(3), FWD, side, SKIN,
                               grip=grip)
                n = Counter(m.name for m in meshes)
                self.assertEqual(n["finger"], 4)
                self.assertEqual(n["thumb"], 1)
                self.assertEqual(n["hand-palm"], 1)
                self.assertEqual(n["dorsal-bridge"], 1)
                for m in meshes:
                    self.assertTrue(np.isfinite(m.verts).all(),
                                    m.name)


class TestEnvelopeTaperV15(unittest.TestCase):
    def test_digits_taper_and_fan(self):
        m = envelope_metrics()
        t = envelope_taper()
        self.assertTrue(m["finite"])
        # fingertips clearly narrower than bases (no sausage)
        self.assertLess(max(t["finger_tip_over_base"][:3]), 0.72)
        self.assertLess(t["thumb_tip_over_base"], 0.72)
        # spacing varies per finger (fan, not parallel tubes)
        self.assertGreater(max(m["finger_spacing"])
                           - min(m["finger_spacing"]), 0.002)
        # fingers still touch: no paper gaps return
        self.assertLess(m["finger_gap_mean"], 0.020)
        self.assertGreater(min(m["finger_front_diameters"][:3]),
                           0.045)
        self.assertGreater(m["thumb_prox_width"], 0.055)
        n = m["counts"]
        self.assertEqual(n["grip-finger"], 8)
        self.assertEqual(n["grip-thumb"], 2)
        self.assertEqual(n["grip-palm"], 2)
        self.assertEqual(n["envelope-prop"], 1)

    def test_grip_wrap_and_api_preserved(self):
        for tightness in (0.0, 0.5, 1.0):
            meshes = _envelope_grip_meshes(
                np.zeros(3), SKIN, tightness=tightness)
            env = [m for m in meshes
                   if m.name == "envelope-prop"][0]
            front_z = env.verts[:, 2].max()
            span = env.verts.max(0) - env.verts.min(0)
            self.assertAlmostEqual(span[0], 0.66, places=6)
            self.assertAlmostEqual(span[1], 0.44, places=6)
            for f in [m for m in meshes
                      if m.name == "grip-finger"]:
                self.assertLess(f.verts[:, 2].min(), front_z)
                self.assertGreater(f.verts[:, 2].max(), front_z)
        p, wd = PRESETS["detective"]
        held = build_body(p, wd, BodyPose(hold_envelope=0.85))
        names = [m.name for m in held]
        self.assertIn("envelope-prop", names)
        self.assertEqual(names.count("grip-finger"), 8)


class TestShouldersSkinV15(unittest.TestCase):
    def test_shoulder_point_rounded_width_kept(self):
        s = shoulder_metrics()
        for label, d in s.items():
            self.assertTrue(d["finite"], label)
            # no sleeve spike above the shoulder line in
            # stand/envelope (raised arm legitimately higher)
            if label != "raise":
                self.assertLess(d["sleeve_max_y"], 5.16, label)
            self.assertLess(d["top_band_max_abs_x"], 0.79, label)
        # body keeps its v14 breadth and grounding
        m = body_metrics()
        self.assertGreater(m["shoulder_outer_width"],
                           V14["shoulder_outer_width"] - 0.04)
        self.assertGreater(m["width_over_height"], 0.26)
        self.assertGreaterEqual(m["shoe_min_y"], -0.001)
        self.assertLessEqual(m["shoe_min_y"], 0.002)

    def test_hand_skin_cooler_than_raw_and_face(self):
        s = skin_metrics()
        # orange read gone: R-B and saturation below both the
        # raw preset skin and the face albedo, value kept
        self.assertLess(s["hand_v15"]["r_minus_b"],
                        s["face"]["r_minus_b"] - 5)
        self.assertLess(s["hand_v15"]["saturation"],
                        s["raw"]["saturation"] - 0.05)
        hand = _hand_skin(SKIN)
        self.assertGreater(hand.mean(), 0.92 * SKIN.mean())
        self.assertLess(hand.mean(), 1.05 * SKIN.mean())

    def test_deformation_smooth_and_grounded(self):
        d = deformation_metrics()
        self.assertLess(d["grip_sweep_max_step"], 0.09)
        for w in d["walk"]:
            self.assertTrue(w["finite"])
            self.assertGreaterEqual(w["shoe_min_y"], -0.001)
        for label, pose in d["poses"].items():
            self.assertTrue(pose["finite"], label)
            self.assertGreaterEqual(pose["min_y"], -0.001, label)


if __name__ == "__main__":
    unittest.main()
