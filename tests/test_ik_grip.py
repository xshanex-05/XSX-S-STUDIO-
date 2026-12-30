"""H3: arm/leg IK exactness, foot ground-lock, envelope grip."""
import math
import unittest

import numpy as np

from character.body3d import (SHIN, STANCE_FRAC, STRIDE_TRAVEL, THIGH,
                              BodyPose, _arm_ik, _envelope_grip_meshes,
                              _leg_ik, build_body, foot_trajectory,
                              ground_speed)
from presets.detective import PRESETS


class TestIK(unittest.TestCase):
    def test_arm_ik_lengths_and_elbow_below(self):
        sh = np.array([0.47, 4.95, 0.0])
        wr = np.array([0.36, 4.02, 0.47])
        el = _arm_ik(sh, wr, 1)
        self.assertAlmostEqual(np.linalg.norm(el - sh), 0.82, places=6)
        self.assertAlmostEqual(np.linalg.norm(wr - el), 0.76, places=6)
        self.assertLess(el[1], 4.6)          # elbow hangs down
        self.assertLess(el[2], wr[2])        # elbow behind wrist

    def test_leg_ik_lengths_knee_forward(self):
        hip = np.array([0.235, 3.05, 0.0])
        for z in (-0.5, 0.0, 0.5):
            ank = np.array([0.25, 0.17, z])
            kn = _leg_ik(hip, ank)
            self.assertAlmostEqual(np.linalg.norm(kn - hip), THIGH,
                                   places=6)
            self.assertAlmostEqual(np.linalg.norm(ank - kn), SHIN,
                                   places=6)
            self.assertGreater(kn[2], z - 0.1)  # knee forward

    def test_stance_foot_linear_ground_lock(self):
        # stance z decreases linearly; speed matches ground_speed
        zs = []
        for u in (0.05, 0.25, 0.45):
            ph = u * 2 * math.pi
            z, y, pitch = foot_trajectory(ph, 1, 1.0)
            zs.append(z)
            self.assertAlmostEqual(y, 0.17, places=9)  # planted
        d1, d2 = zs[0] - zs[1], zs[1] - zs[2]
        self.assertAlmostEqual(d1, d2, places=9)         # linear
        cycle = 2 * math.pi / 5.2
        expect = STRIDE_TRAVEL / (STANCE_FRAC * cycle)
        self.assertAlmostEqual(ground_speed(), expect, places=9)

    def test_envelope_grip_geometry(self):
        p, wd = PRESETS["detective"]
        meshes = build_body(p, wd, BodyPose(hold_envelope=0.85))
        names = [m.name for m in meshes]
        self.assertIn("envelope-prop", names)
        self.assertEqual(names.count("grip-finger"), 8)
        self.assertEqual(names.count("grip-thumb"), 2)
        self.assertEqual(names.count("grip-palm"), 2)
        env = [m for m in meshes if m.name == "envelope-prop"][0]
        front_z = env.verts[:, 2].max()
        fingers = [m for m in meshes if m.name == "grip-finger"]
        # every finger has verts behind AND in front of the
        # envelope front face: it truly wraps the edge
        for f in fingers:
            self.assertLess(f.verts[:, 2].min(), front_z)
            self.assertGreater(f.verts[:, 2].max(), front_z)
        thumbs = [m for m in meshes if m.name == "grip-thumb"]
        for th in thumbs:  # thumbs press the front face
            self.assertGreater(th.verts[:, 2].max(), front_z)


if __name__ == "__main__":
    unittest.main()
