"""Hands/body v16 invariants (character/body3d.py +
character/hands.py): hand/face skin match, sausage grip
fingers, visible coat pocket + API, shoulder/arm merge,
leg cloth deformation, coat hem side points.  v15
invariants still hold (tests/test_hands_v15.py)."""
import unittest
from collections import Counter

import numpy as np

from animation.hands_v14_proof import (_ring_widths,
                                       envelope_metrics)
from character.body3d import (COAT_POCKET_OPENING, BodyPose,
                              _envelope_grip_meshes,
                              _envelope_state, _hand,
                              _hand_skin, build_body,
                              coat_pocket_opening,
                              face_skin_albedo)
from character.hands import SEG_TAPER
from presets.detective import PRESETS
from rendering.mesh_renderer import _shade_vertices, material_for

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])


class TestSkinMatchV16(unittest.TestCase):
    def test_hand_albedo_is_exactly_face_formula(self):
        # head3d._skin_colors base, replicated: 0.87 toward
        # mean, gains [0.98, 1.0, 1.04], x1.01
        expected = np.clip(
            (SKIN * 0.87 + SKIN.mean() * 0.13)
            * np.array([0.98, 1.0, 1.04]) * 1.01, 0, 255)
        np.testing.assert_allclose(face_skin_albedo(SKIN),
                                   expected, atol=1e-9)
        np.testing.assert_allclose(_hand_skin(SKIN), expected,
                                   atol=1e-9)

    def test_identical_lighting_response(self):
        # same albedo + skin material + near-face specular:
        # shaded colour at identical normals matches the
        # face base to a few counts (v15 hand was R-B 71 vs
        # face 94 at normal (0,0,1): pale pink-grey)
        face = face_skin_albedo(SKIN)
        for n in ((0, 0, 1), (0.35, 0.25, 0.9),
                  (-0.4, 0.1, 0.91), (0.8, 0, 0.6)):
            n = np.asarray(n, float)
            n = n / np.linalg.norm(n)
            f = _shade_vertices(n[None, :], face[None, :],
                                0.22, 34, material="skin")[0]
            h = _shade_vertices(n[None, :],
                                _hand_skin(SKIN)[None, :],
                                0.20, 32, material="skin")[0]
            self.assertLess(np.abs(f - h).max(), 6.0, n)

    def test_all_hand_meshes_use_skin_material(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        meshes += _hand(np.zeros(3), FWD, 1, SKIN, grip=0.35)
        for m in meshes:
            if m.name.startswith(("grip-finger", "grip-thumb",
                                  "grip-palm", "finger",
                                  "thumb", "hand-palm",
                                  "knuckle", "webbing",
                                  "dorsal-bridge", "thenar",
                                  "hypothenar", "wrist")):
                self.assertEqual(material_for(m.name), "skin",
                                 m.name)

    def test_digit_specular_matches_face(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        for m in meshes:
            if m.name in ("grip-finger", "grip-thumb"):
                self.assertAlmostEqual(m.specular, 0.20)
                self.assertEqual(m.shininess, 32)


class TestSausageV16(unittest.TestCase):
    def test_grip_joint_waist_and_taper(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        right = [m for m in meshes if m.name == "grip-finger"
                 and m.verts[:, 0].mean() > 0]
        right.sort(key=lambda f: -f.verts[:, 1].mean())
        self.assertEqual(len(right), 4)
        for f in right[:3]:
            w = _ring_widths(f, 14, axis=1)
            # joint waist: pinch rings (2, 4, 6) narrower
            # than neighbouring bellies (1, 3, 5, 7) -- a
            # straight sausage measures ~1.0
            self.assertLess(w[2], 0.97 * w[1])
            self.assertLess(w[4], 0.97 * max(w[3], w[5]))
            # fingertip cap clearly narrower than base belly
            self.assertLess(w[9] / w[1], 0.60)
        # fingers still touch (no paper gaps return)
        m = envelope_metrics()
        self.assertLess(m["finger_gap_mean"], 0.020)
        self.assertGreater(min(m["finger_front_diameters"][:3]),
                           0.045)
        # varied reach: fingertip x differs per finger
        tips = [f.verts[:, 0].min() for f in right]
        self.assertGreater(max(tips) - min(tips), 0.02)

    def test_contact_preserved(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        n = Counter(m.name for m in meshes)
        self.assertEqual(n["grip-contact-shadow"], 20)
        self.assertEqual(n["grip-fingertip-pad"], 10)
        env = [m for m in meshes
               if m.name == "envelope-prop"][0]
        front_z = env.verts[:, 2].max()
        for pad in (m for m in meshes
                    if m.name == "grip-fingertip-pad"):
            # pad bridges fingertip and paper front face
            self.assertLess(pad.verts[:, 2].min(), front_z + 0.01)
            self.assertGreater(pad.verts[:, 2].max(), front_z)

    def test_2d_hand_taper(self):
        self.assertLess(SEG_TAPER[2], 0.70)
        self.assertLess(SEG_TAPER[1], SEG_TAPER[0])


class TestPocketV16(unittest.TestCase):
    def test_pocket_api_contract(self):
        for side in (1, -1):
            pk = coat_pocket_opening(side)
            self.assertEqual(pk["side"], side)
            self.assertAlmostEqual(pk["center"][0],
                                   side * 0.395)
            self.assertAlmostEqual(pk["center"][1], 3.505)
            self.assertAlmostEqual(pk["size"][0], 0.250)
            self.assertAlmostEqual(pk["yaw_deg"], side * -30.0)
        self.assertEqual(COAT_POCKET_OPENING["center"],
                         (0.395, 3.505, 0.285))

    def test_pocket_geometry_built_and_visible(self):
        p, wd = PRESETS["detective"]
        meshes = build_body(p, wd, BodyPose())
        n = Counter(m.name for m in meshes)
        self.assertEqual(n["coat-pocket-opening"], 2)
        self.assertEqual(n["coat-pocket-welt"], 2)
        self.assertEqual(n["pocket-flap"], 2)
        for m in meshes:
            if m.name == "coat-pocket-opening":
                # sits above its flap, proud of the coat
                # front, dark slot colour
                self.assertGreater(m.verts[:, 1].mean(), 3.46)
                self.assertGreater(m.verts[:, 2].max(), 0.28)
                self.assertLess(m.colors.mean(), 40)
            self.assertTrue(np.isfinite(m.verts).all(), m.name)

    def test_envelope_away_targets_right_pocket(self):
        pose = BodyPose(hold_envelope=0.85, envelope_away=1.0,
                        envelope_carry=1.0)
        centre, hand_k, prop_a, grip_a = _envelope_state(pose)
        pk = coat_pocket_opening(1)["center"]
        # ends inboard of and inside the opening slot
        self.assertLess(centre[0], pk[0])
        self.assertGreater(centre[0], pk[0] - 0.12)
        self.assertAlmostEqual(centre[1], pk[1], delta=0.03)
        self.assertLess(centre[2], pk[2])


class TestBodyV16(unittest.TestCase):
    def test_shoulder_merge_bounds(self):
        p, wd = PRESETS["detective"]
        from character.body3d import assemble_character
        from character.head3d import compose
        for pose, raised in ((BodyPose(), False),
                             (BodyPose(hold_envelope=0.85),
                              False),
                             (BodyPose(arm_r_raise=55,
                                       elbow_r=95), True)):
            meshes = assemble_character(p, wd,
                                        compose("neutral"),
                                        pose)
            sleeve = np.vstack([m.verts for m in meshes
                                if m.name == "upper-arm"])
            if not raised:   # raised arm legitimately higher
                self.assertLess(sleeve[:, 1].max(), 5.16)
            top = np.vstack([m.verts for m in meshes
                             if m.name in ("upper-arm",
                                           "deltoid",
                                           "shoulder-cap",
                                           "trapezius")])
            band = top[top[:, 1] > 4.85]
            self.assertLess(np.abs(band[:, 0]).max(), 0.79)

    def test_leg_deformation_and_grounding(self):
        p, wd = PRESETS["detective"]
        # walk phases: finite, grounded, knee mass present
        for phase in (0.0, 0.8, 1.6, 2.4, 3.2, 4.4, 5.6):
            meshes = build_body(
                p, wd, BodyPose(walk_phase=phase, walk_amp=1.0))
            n = Counter(m.name for m in meshes)
            self.assertEqual(n["trouser-knee"], 2)
            self.assertEqual(n["thigh"], 2)
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                m.name)
            shoe_y = min(m.verts[:, 1].min() for m in meshes
                         if m.name.startswith("shoe"))
            self.assertGreaterEqual(shoe_y, -0.001)
        # bent-knee (swing) leg differs from straight leg:
        # calf/knee ring radii deform with bend
        stand = build_body(p, wd, BodyPose())
        walk = build_body(p, wd, BodyPose(walk_phase=2.4,
                                          walk_amp=1.0))
        def thigh_span(ms):
            return max(float(m.verts[:, 2].max()
                             - m.verts[:, 2].min())
                       for m in ms if m.name == "thigh")
        self.assertNotAlmostEqual(thigh_span(stand),
                                  thigh_span(walk), places=3)

    def test_hem_side_points_smoothed(self):
        p, wd = PRESETS["detective"]
        for pose in (BodyPose(),
                     BodyPose(walk_phase=0.8, walk_amp=1.0),
                     BodyPose(walk_phase=2.4, walk_amp=1.0)):
            meshes = build_body(p, wd, pose)
            skirt = [m for m in meshes
                     if m.name == "coat-skirt-cloth"][0]
            hem = skirt.verts[-34:]          # last grid row
            ys = hem[:, 1]
            # no hem vertex dips far below both neighbours
            # (the side-point spike)
            for j in range(1, 33):
                dip = min(ys[j - 1], ys[j + 1]) - ys[j]
                self.assertLess(dip, 0.045, (pose, j, dip))
            # coat silhouette/proportions preserved: hem
            # stays long (y ~2.1-2.3), waist fitted
            self.assertGreater(ys.min(), 1.95)
            self.assertLess(ys.max(), 2.70)


if __name__ == "__main__":
    unittest.main()
