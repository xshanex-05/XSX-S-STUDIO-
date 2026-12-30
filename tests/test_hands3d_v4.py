"""Hands v4 (body3d demo hands): palm mounds, knuckle masses,
3-phalanx taper, nails, webbing, thumb opposition, envelope
grip contact shadows / fingertip pressure / no floating."""
import unittest
from collections import Counter

import numpy as np

from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, _tapered_digit, build_body)
from presets.detective import PRESETS

SKIN = np.array([201, 141, 99.0])
WRIST = np.zeros(3)
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y


def _names(meshes):
    return Counter(m.name for m in meshes)


class TestFreeHand(unittest.TestCase):
    def test_anatomy_counts_both_sides(self):
        for side in (-1, 1):
            for grip in (0.0, 0.35, 1.0):
                meshes = _hand(WRIST, FWD, side, SKIN, grip=grip)
                n = _names(meshes)
                self.assertEqual(n["finger"], 4)
                self.assertEqual(n["thumb"], 1)
                self.assertEqual(n["knuckle"], 12)   # MCP/PIP/DIP
                self.assertEqual(n["thumb-knuckle"], 2)
                self.assertEqual(n["knuckle-crease"], 8)
                self.assertEqual(n["nail"], 4)
                self.assertEqual(n["thumb-nail"], 1)
                self.assertEqual(n["webbing"], 4)    # 3 + thumb
                self.assertEqual(n["fingertip-pad"], 5)
                self.assertEqual(n["thenar"], 1)
                self.assertEqual(n["hypothenar"], 1)
                self.assertEqual(n["dorsal-metacarpal"], 1)
                # v7: ridges baked into loft, no slot meshes
                self.assertEqual(n["metacarpal-ridge"], 0)
                for m in meshes:
                    self.assertTrue(np.isfinite(m.verts).all(),
                                    m.name)

    def test_index_nearest_thumb(self):
        # v3 had the finger order reversed against the thumb
        for side in (-1, 1):
            meshes = _hand(WRIST, FWD, side, SKIN, grip=0.05)
            fingers = [m for m in meshes if m.name == "finger"]
            thumb = [m for m in meshes if m.name == "thumb"][0]
            tx = thumb.verts[:, 0].mean()
            self.assertEqual(np.sign(tx), side)
            index_x = fingers[0].verts[:, 0].mean()
            pinky_x = fingers[3].verts[:, 0].mean()
            self.assertLess(abs(index_x - tx), abs(pinky_x - tx))
            # middle finger is the longest reach
            reach = [m.verts[:, 2].max() for m in fingers]
            self.assertEqual(int(np.argmax(reach)), 1)
            self.assertLess(reach[3], reach[0])

    def test_digit_taper_and_rounded_tip(self):
        pts = [np.array([0, 0, z]) for z in (0.0, 0.09, 0.16, 0.21)]
        m = _tapered_digit(pts, [0.021, 0.019, 0.016, 0.013],
                           SKIN, "finger")
        seg = 11
        ring_r = []
        for i in range(9):               # 7 profile + 2 tip rings
            ring = m.verts[i * seg:(i + 1) * seg]
            ring_r.append(np.linalg.norm(
                ring[:, :2] - ring[:, :2].mean(0), axis=1).max())
        self.assertGreater(ring_r[0], ring_r[6])   # base > tip
        self.assertGreater(ring_r[6], ring_r[8])   # rounded tip
        self.assertLess(ring_r[8], ring_r[0] * 0.4)

    def test_nails_paler_and_glossier_than_skin(self):
        meshes = _hand(WRIST, FWD, 1, SKIN, grip=0.1)
        nails = [m for m in meshes if "nail" in m.name]
        finger = [m for m in meshes if m.name == "finger"][0]
        for nail in nails:
            self.assertGreater(nail.colors.mean(),
                               SKIN.mean())
            self.assertGreater(nail.specular, finger.specular)

    def test_grip_curls_and_thumb_opposes(self):
        open_h = _hand(WRIST, FWD, 1, SKIN, grip=0.0)
        fist = _hand(WRIST, FWD, 1, SKIN, grip=1.0)
        reach = lambda ms: max(m.verts[:, 2].max() for m in ms
                               if m.name == "finger")
        self.assertLess(reach(fist), reach(open_h) - 0.08)
        thumb_x = lambda ms: [m for m in ms
                              if m.name == "thumb"][0] \
            .verts[:, 0].mean()
        # opposition: thumb mass moves in toward the palm centre
        self.assertLess(thumb_x(fist), thumb_x(open_h) - 0.03)


class TestEnvelopeGrip(unittest.TestCase):
    def _grip(self, tightness=0.85):
        return _envelope_grip_meshes(np.zeros(3), SKIN,
                                     tightness=tightness)

    def test_grip_anatomy_counts(self):
        n = _names(self._grip())
        self.assertEqual(n["grip-finger"], 8)
        self.assertEqual(n["grip-thumb"], 2)
        self.assertEqual(n["grip-palm"], 2)
        self.assertEqual(n["grip-thenar"], 2)
        self.assertEqual(n["grip-hypothenar"], 2)
        self.assertEqual(n["grip-wrist"], 2)
        self.assertEqual(n["grip-nail"], 10)        # 8 + 2 thumbs
        self.assertEqual(n["grip-fingertip-pad"], 10)
        self.assertEqual(n["grip-webbing"], 6)
        self.assertEqual(n["grip-knuckle"], 28)     # 8x3 + 2x2
        self.assertEqual(n["grip-contact-shadow"], 20)

    def test_no_floating_pads_touch_paper(self):
        meshes = self._grip()
        env = [m for m in meshes if m.name == "envelope-prop"][0]
        front_z = env.verts[:, 2].max()
        for pad in [m for m in meshes
                    if m.name == "grip-fingertip-pad"]:
            # pad bridges fingertip to paper: reaches the front
            # face and stays inside the envelope outline
            self.assertLessEqual(pad.verts[:, 2].min(),
                                 front_z + 0.002)
            self.assertGreater(pad.verts[:, 2].max(), front_z)
            self.assertLess(abs(pad.verts[:, 0]).max(), 0.33)
            self.assertLess(abs(pad.verts[:, 1]).max(), 0.22)
        for nail in [m for m in meshes if m.name == "grip-nail"]:
            self.assertGreater(nail.verts[:, 2].min(), front_z)

    def test_contact_shadow_darkens_with_pressure(self):
        def shadow_mean(tightness):
            ms = self._grip(tightness)
            sh = [m for m in ms
                  if m.name == "grip-contact-shadow"]
            return np.mean([m.colors.mean() for m in sh]), sh
        loose, _ = shadow_mean(0.05)
        tight, shadows = shadow_mean(0.95)
        self.assertLess(tight, loose - 5.0)
        env_front = 0.035 / 2
        for sh in shadows:      # shadows lie ON the front face
            self.assertGreater(sh.verts[:, 2].min(),
                               env_front - 0.002)
            self.assertLess(sh.verts[:, 2].max(),
                            env_front + 0.010)
            self.assertLess(sh.colors.mean(), 232)   # darker paper

    def test_tighter_grip_reaches_further(self):
        def min_tip_x(tightness):
            ms = self._grip(tightness)
            right = [m for m in ms if m.name == "grip-finger"
                     and m.verts[:, 0].mean() > 0]
            return min(m.verts[:, 0].min() for m in right)
        self.assertLess(min_tip_x(0.95), min_tip_x(0.05) - 0.02)


class TestBodyIntegration(unittest.TestCase):
    def test_build_body_hands_and_grip(self):
        p, wd = PRESETS["detective"]
        free = build_body(p, wd, BodyPose(grip_l=0.2, grip_r=0.8))
        n = _names(free)
        self.assertEqual(n["finger"], 8)
        self.assertEqual(n["nail"], 8)
        self.assertEqual(n["webbing"], 8)
        held = build_body(p, wd, BodyPose(hold_envelope=0.85))
        n = _names(held)
        self.assertEqual(n["grip-finger"], 8)
        self.assertEqual(n["grip-nail"], 10)
        self.assertEqual(n["finger"], 0)   # grip hands replace


if __name__ == "__main__":
    unittest.main()
