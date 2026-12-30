"""Hands/body v14 invariants (character/body3d.py): thicker
natural digits, tendon-ridge system cut, envelope fingers
touching, broader tailored body, grounded shoes, smooth
deformation.  Baselines are v13 (hands-v13-metrics.json
"after" + measured v13 poster geometry).  The envelope grip
is intentionally NOT byte-identical to v13: leaving the
legacy skeletal path is the point of v14.  API, mesh names,
prop size and wrist targets are preserved."""
import unittest
from collections import Counter

import numpy as np

from animation.hands_v14_proof import (V13, body_metrics,
                                       deformation_metrics,
                                       envelope_metrics,
                                       hand_metrics)
from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, build_body)
from presets.detective import PRESETS

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])


class TestFreeHandV14(unittest.TestCase):
    def test_thicker_shorter_digits_wider_palm(self):
        m = hand_metrics(0.05)
        self.assertTrue(m["finite"])
        # palm wider and shorter than v13's paddle handle
        self.assertGreater(m["palm_span"][0],
                           1.05 * V13["palm_span"][0])
        self.assertLess(m["palm_span"][2], V13["palm_span"][2])
        # proximal finger width > 0.052 (v13 ~0.047 across)
        self.assertGreater(min(m["finger_prox_widths"][:3]), 0.052)
        self.assertGreater(m["prox_width_over_length_mean"], 0.25)
        # fuller distal taper, blunt tip (not a needle)
        self.assertGreater(m["distal_over_prox_mean"], 0.72)
        self.assertGreater(min(m["finger_tip_widths"][:3]), 0.030)
        # fingers touch/overlap slightly instead of splaying
        self.assertLess(m["interfinger_gap_mean"], 0.004)
        # thumb carries real width
        self.assertGreater(m["thumb_prox_width"], 0.058)

    def test_tendon_ridges_cut(self):
        open_m = hand_metrics(0.05)
        fist = hand_metrics(1.0)
        # metacarpal valley depth collapsed vs v13 stripes
        self.assertLess(
            abs(open_m["dorsal"]["adjacent_valley_depth_mid"]),
            0.5 * V13["valley_mid_open"])
        self.assertLess(
            abs(open_m["dorsal"]["adjacent_valley_depth_distal"]),
            0.5 * V13["valley_distal_open"])
        # fist bridge relief gentler than v13, still domed
        self.assertLess(fist["domes"]["relief_mean"],
                        V13["fist_relief"])
        self.assertGreater(fist["domes"]["relief_mean"], 0.0008)
        self.assertGreater(fist["domes"]["skin_over_mcp_min"],
                           0.008)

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


class TestEnvelopeV14(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v15 fixes the v14 sausage
    # envelope fingers (test_hands_v15 docstring), moving
    # max finger spacing 0.0676 past this v14 bound (<0.067);
    # v15/v16 current gate. Assertion kept verbatim, still
    # runs; see docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_fingers_touch_thicker_thumb(self):
        m = envelope_metrics()
        self.assertTrue(m["finite"])
        # spacing down from 0.079, diameter up from 0.043:
        # the paper-between-fingers skeletal read is gone
        self.assertLess(max(m["finger_spacing"]),
                        V13["envelope_finger_spacing"] - 0.012)
        self.assertGreater(min(m["finger_front_diameters"][:3]),
                           V13["envelope_finger_diameter"] + 0.002)
        self.assertLess(m["finger_gap_mean"], 0.020)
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
            # prop size unchanged (0.66 x 0.44)
            span = env.verts.max(0) - env.verts.min(0)
            self.assertAlmostEqual(span[0], 0.66, places=6)
            self.assertAlmostEqual(span[1], 0.44, places=6)
            for f in [m for m in meshes
                      if m.name == "grip-finger"]:
                self.assertLess(f.verts[:, 2].min(), front_z)
                self.assertGreater(f.verts[:, 2].max(), front_z)
            for th in [m for m in meshes
                       if m.name == "grip-thumb"]:
                self.assertGreater(th.verts[:, 2].max(), front_z)
        p, wd = PRESETS["detective"]
        held = build_body(p, wd, BodyPose(hold_envelope=0.85))
        names = [m.name for m in held]
        self.assertIn("envelope-prop", names)
        self.assertEqual(names.count("grip-finger"), 8)


class TestBodyV14(unittest.TestCase):
    def test_broader_tailored_grounded(self):
        m = body_metrics()
        self.assertTrue(m["finite"])
        # chest broader than v13 torso, waist pinch kept
        self.assertGreater(m["torso_chest_width"],
                           1.05 * V13["torso_width"])
        self.assertLess(m["torso_waist_width"],
                        0.85 * m["torso_chest_width"])
        self.assertGreater(m["shoulder_outer_width"],
                           V13["body_width"] + 0.08)
        self.assertGreater(m["width_over_height"], 0.26)
        # long tailored coat hem, wider lapels, real buttons
        self.assertLess(m["coat_hem_y"], V13["coat_hem_y"] - 0.12)
        self.assertGreater(m["lapel_span_x"], 0.60)
        self.assertEqual(m["coat_buttons"], 3)
        self.assertGreater(m["coat_button_width"], 0.065)
        # grounded: sole bottom at y=0, never below
        self.assertGreaterEqual(m["shoe_min_y"], -0.001)
        self.assertLessEqual(m["shoe_min_y"], 0.002)

    def test_deformation_smooth_and_grounded(self):
        d = deformation_metrics()
        # grip sweep: no span jump between 0.1 grip steps
        self.assertLess(d["grip_sweep_max_step"], 0.09)
        # a stance shoe is grounded at every walk phase and
        # no shoe ever sinks below the floor
        for w in d["walk"]:
            self.assertTrue(w["finite"])
            self.assertGreaterEqual(w["shoe_min_y"], -0.001)
        self.assertLessEqual(d["walk_shoe_min_y_range"][0], 0.002)
        for label, pose in d["poses"].items():
            self.assertTrue(pose["finite"], label)
            self.assertGreaterEqual(pose["min_y"], -0.001, label)


if __name__ == "__main__":
    unittest.main()
