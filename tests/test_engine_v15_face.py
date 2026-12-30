"""Engine v15 FACE: puffy cheeks / helmet fringe / ear rings.

v14 measured: cheek 1.496 low-cheek 1.415 (ratio 0.946),
cheek apple z 0.642, fringe edge y std 0.067, concha lum
ratio 0.60 / inner-ear 0.68 (dark bullseye centre).
v15: slimmer tapered cheek with jaw/chin identity kept,
more irregular fringe edge, ear value contrast flattened.
Blink/mouth invariants exact.  v14 cheek-width bound
(>1.45) is superseded by design.
"""
import unittest

import numpy as np

from animation.v15_face_proof import metrics_dict
from character.head3d import (_lid_edge_c, build_character,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE

M = metrics_dict()


class CheeksV15(unittest.TestCase):
    def test_cheek_depuffed_jaw_identity_kept(self):
        self.assertLess(M["head_w_cheek"], 1.47)
        self.assertGreater(M["head_w_cheek"], 1.40)
        self.assertLess(M["lowcheek_cheek_ratio"], 0.94)
        self.assertLess(M["cheek_apple_z"], 0.61)
        # squared jaw / chin identity preserved
        self.assertGreater(M["jaw_cheek_ratio"], 0.80)
        self.assertGreater(M["chin_cheek_ratio"], 0.67)
        self.assertGreater(M["head_w_chin"], 0.98)


class FringeEarV15(unittest.TestCase):
    def test_fringe_edge_broken(self):
        self.assertGreater(M["fringe_edge_y_std"], 0.075)
        self.assertGreater(M["lock_tip_y_std"], 0.09)
        self.assertGreaterEqual(M["locks_n"], 14)
        self.assertLessEqual(M["locks_n"], 20)

    def test_ear_derringed_but_present(self):
        # no dark bullseye centre, tubes near shell value
        self.assertGreater(M["ear-concha_lum_ratio"], 0.70)
        self.assertGreater(M["inner-ear_lum_ratio"], 0.75)
        self.assertGreater(M["ear-helix_lum_ratio"], 0.93)
        self.assertLess(M["ear-helix_lum_ratio"], 1.05)
        # ear still stands off the cheek, not buried/sticking
        self.assertGreater(M["ear_xmax"] - M["head_w_cheek"] / 2,
                           0.01)
        self.assertLess(M["ear_xmax"] - M["head_w_cheek"] / 2, 0.05)
        self.assertLess(M["ear_y"], 0.32)


class InvariantsV15(unittest.TestCase):
    def test_blink_and_mouth_invariants_exact(self):
        self.assertAlmostEqual(M["lid_open_upper"], 0.28)
        self.assertAlmostEqual(M["lid_open_lower"], -0.34)
        self.assertAlmostEqual(M["lid_shut_upper"], -0.48)
        self.assertAlmostEqual(M["lid_shut_lower"], -0.29)
        shut = compose("neutral", blink=1.0)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))
        for expr in ("neutral", "determined", "angry", "smile"):
            for vis in ("rest", "MBP", "A", "O", "U"):
                meshes = build_character(
                    DETECTIVE, DETECTIVE_WARDROBE,
                    compose(expr, vis))
                for m in meshes:
                    self.assertTrue(np.isfinite(m.verts).all(),
                                    (expr, vis, m.name))


if __name__ == "__main__":
    unittest.main()
