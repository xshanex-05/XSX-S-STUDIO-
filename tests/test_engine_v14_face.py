"""Engine v14 FACE: premium stylised redesign.

v13 measured (untouched tree, v14_face_proof metrics):
cheek 1.382 jaw 1.041 chin 0.868 (jaw/cheek 0.753),
eyeball 0.256 iris 0.095, mouth 0.588x0.146,
nose wing span 0.719, 24 locks, ear xmax 0.766.
v14 must be a silhouette/proportion jump, not metric noise:
squared jaw, larger eyes, narrower nose/mouth, fewer broader
hair masses, tucked ear.  Blink/mouth invariants exact.
Older face tests (v8-v13) assert superseded micro-metrics
(lock count >=23, crown/ear/nose bounds) and are expected to
fail against v14 by design.
"""
import unittest

import numpy as np

from animation.v14_face_proof import metrics_dict
from character.head3d import (_lid_edge_c, build_character,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE

M = metrics_dict()


class ProportionsV14(unittest.TestCase):
    def test_squared_jaw_wider_face(self):
        # v15 de-puff supersedes the v14 >1.45 bound (1.444)
        self.assertGreater(M["head_w_cheek"], 1.40)
        self.assertGreater(M["jaw_cheek_ratio"], 0.79)
        self.assertGreater(M["chin_cheek_ratio"], 0.65)
        self.assertGreater(M["width_height_ratio"], 0.74)

    def test_eyes_larger_brows_fuller(self):
        self.assertGreater(M["eyeball_x"], 0.30)
        self.assertGreater(M["iris_x"], 0.115)
        self.assertGreater(M["lid_upper_x"], 0.36)
        self.assertGreater(M["brow_y"], 0.08)

    def test_nose_and_mouth_narrower(self):
        self.assertLess(M["nose_wing_x"], 0.62)
        self.assertLess(M["mouth_x"], 0.56)
        self.assertGreater(M["mouth_x"], 0.50)

    def test_hair_masses_fewer_broader_ear_tucked(self):
        self.assertGreaterEqual(M["locks_n"], 14)
        self.assertLessEqual(M["locks_n"], 20)
        self.assertGreater(M["locks_x"], 1.15)
        # ear proud of cheek half-width (~0.748) by <0.04
        self.assertLess(M["ear_xmax"] - M["head_w_cheek"] / 2, 0.04)
        self.assertLess(M["ear_y"], 0.32)


class InvariantsV14(unittest.TestCase):
    def test_blink_and_mouth_invariants_exact(self):
        self.assertAlmostEqual(M["lid_open_upper"], 0.28)
        self.assertAlmostEqual(M["lid_open_lower"], -0.34)
        self.assertAlmostEqual(M["lid_shut_upper"], -0.48)
        self.assertAlmostEqual(M["lid_shut_lower"], -0.29)
        st = compose("neutral")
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
