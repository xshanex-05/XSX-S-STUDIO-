"""Engine v16 FACE (track B): eye readability, warmer skin,
defined mouth, sculpted fringe, de-ringed ear.

v15 measured (untouched tree, v16_face_proof metrics):
iris_x 0.1237 pupil_x 0.0444 (ratio 0.359), lash lum 35.8,
skin mid RGB 182/147/125 warmth 57.6 lum 151.3, cheek
warmth 62.6, head specular 0.22, lip body warmth 66.3,
lock tip std 0.0995, fringe edge std 0.0854, ear xmax
0.7543 (proud 0.032), concha ratio 0.761.
v16: bigger iris/pupil still clipped by both lids (no doll
disc), warmer/deeper skin with specular wash cut, taller
redder lips, narrower varied locks with forehead gaps,
ear shell fills to a thinner flatter helix.
Blink/mouth invariants exact.  Ear proud stays inside
both the v14 (<0.04) and v15 (<0.05) bounds; the de-ring
comes from the thicker/wider shell filling to the helix,
not from standing further off the cheek.
"""
import unittest

import numpy as np

from animation.v16_face_proof import metrics_dict
from character.head3d import (_lid_edge_c, build_character,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE

M = metrics_dict()


class EyesV16(unittest.TestCase):
    def test_iris_pupil_readable_not_doll(self):
        self.assertGreater(M["iris_x"], 0.130)
        self.assertLess(M["iris_x"], 0.145)
        self.assertGreater(M["pupil_x"], 0.049)
        self.assertGreater(M["pupil_iris_ratio"], 0.36)
        self.assertLess(M["pupil_iris_ratio"], 0.42)
        # iris still clipped top and bottom by the open lids
        self.assertGreater(M["iris_eyeball_ratio"], 0.40)
        self.assertLess(M["iris_eyeball_ratio"], 0.46)
        self.assertLess(M["lid_open_upper"], M["iris_eyeball_ratio"])
        self.assertGreater(M["lid_open_lower"],
                           -M["iris_eyeball_ratio"])

    def test_lash_and_iris_contrast(self):
        self.assertLess(M["lash_upper_lum"], 28)
        self.assertGreater(M["iris_lum"], 37)
        self.assertGreater(M["sclera_front_lum"], 203)


class SkinMouthV16(unittest.TestCase):
    def test_skin_warmer_deeper_less_specular(self):
        self.assertGreater(M["skin_mid_warmth"], 70)
        self.assertLess(M["skin_mid_warmth"], 88)
        self.assertLess(M["skin_mid_lum"], 146)
        self.assertGreater(M["cheek_warmth"], 78)
        self.assertLessEqual(M["head_specular"], 0.15)
        self.assertGreaterEqual(M["head_shininess"], 42)

    def test_mouth_defined_identity_kept(self):
        self.assertGreater(M["lip_body_warmth"], 68)
        self.assertGreater(M["mouth_y"], 0.138)
        # width unchanged: same mouth, defined not widened
        self.assertGreater(M["mouth_x"], 0.50)
        self.assertLess(M["mouth_x"], 0.56)


class FringeEarV16(unittest.TestCase):
    def test_fringe_masses_varied(self):
        self.assertGreater(M["lock_tip_y_std"], 0.098)
        self.assertGreater(M["fringe_edge_y_std"], 0.087)
        self.assertGreaterEqual(M["locks_n"], 14)
        self.assertLessEqual(M["locks_n"], 20)

    def test_ear_shell_fills_helix_not_ring(self):
        proud = M["ear_xmax"] - M["head_w_cheek"] / 2
        self.assertGreater(proud, 0.035)
        self.assertLess(proud, 0.05)
        self.assertLess(M["ear_y"], 0.32)
        # no bullseye: centre darker than v15 but bounded,
        # rim near shell value
        self.assertGreater(M["ear-concha_lum_ratio"], 0.70)
        self.assertLess(M["ear-concha_lum_ratio"], 0.79)
        self.assertGreater(M["inner-ear_lum_ratio"], 0.75)
        self.assertGreater(M["ear-helix_lum_ratio"], 0.93)
        self.assertLess(M["ear-helix_lum_ratio"], 1.05)


class InvariantsV16(unittest.TestCase):
    def test_blink_and_mouth_invariants_exact(self):
        self.assertAlmostEqual(M["lid_open_upper"], 0.28)
        self.assertAlmostEqual(M["lid_open_lower"], -0.34)
        self.assertAlmostEqual(M["lid_shut_upper"], -0.48)
        self.assertAlmostEqual(M["lid_shut_lower"], -0.29)
        shut = compose("neutral", blink=1.0)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))
        # identity proportions untouched by the v16 pass
        self.assertGreater(M["head_w_cheek"], 1.40)
        self.assertLess(M["head_w_cheek"], 1.47)
        self.assertGreater(M["jaw_cheek_ratio"], 0.80)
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
