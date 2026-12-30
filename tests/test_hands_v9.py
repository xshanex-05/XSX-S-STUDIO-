"""Hands v9 3D invariants (Part C, character/body3d.py only):
knuckles on anatomical axes (no degenerate-frame ovals),
palm de-egged, metacarpal stripes broad/faint, grip / thumb
cross / envelope / IK-walk integration preserved."""
import unittest
from collections import Counter

import numpy as np

from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, build_body)
from presets.detective import PRESETS

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y


def _names(meshes):
    return Counter(m.name for m in meshes)


def _lum(colors):
    return np.asarray(colors, float) @ np.array(
        [0.299, 0.587, 0.114])


def _stripe_diff(palm):
    v = palm.verts
    sel = (v[:, 1] > 0.014) & (v[:, 2] > 0.0) & (v[:, 2] < 0.16)
    lum = _lum(palm.colors)

    def mean(centers):
        vals = []
        for c in centers:
            s = sel & (np.abs(v[:, 0] - c) < 0.008)
            if s.sum():
                vals.append(lum[s].mean())
        return float(np.mean(vals))

    return mean((0.07, 0.023, -0.023, -0.07)) \
        - mean((0.047, 0.0, -0.047)), lum[sel].std()


class TestHandV9Counts(unittest.TestCase):
    def test_counts_both_sides_all_grips(self):
        for side in (-1, 1):
            for grip in (0.0, 0.35, 0.55, 1.0):
                meshes = _hand(np.zeros(3), FWD, side, SKIN,
                               grip=grip)
                n = _names(meshes)
                self.assertEqual(n["finger"], 4)
                self.assertEqual(n["thumb"], 1)
                self.assertEqual(n["knuckle"], 12)
                self.assertEqual(n["thumb-knuckle"], 2)
                self.assertEqual(n["knuckle-crease"], 8)
                self.assertEqual(n["finger-crease"], 8)
                self.assertEqual(n["nail"], 4)
                self.assertEqual(n["webbing"], 4)
                self.assertEqual(n["hand-palm"], 1)
                self.assertEqual(n["dorsal-metacarpal"], 1)
                for m in meshes:
                    self.assertTrue(np.isfinite(m.verts).all(),
                                    m.name)
                    self.assertTrue(np.isfinite(m.colors).all(),
                                    m.name)

    def test_digit_and_palm_resolution(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        for finger in [m for m in meshes if m.name == "finger"]:
            # 9 profile rings x 16 seg + 2 caps (v8: 11 seg)
            self.assertEqual(len(finger.verts), 146)
        palm = [m for m in meshes if m.name == "hand-palm"][0]
        self.assertEqual(len(palm.verts), 750)   # 17 rings x 44


class TestKnuckleAxesV9(unittest.TestCase):
    def test_mcp_elongated_on_metacarpal_axis_not_oval(self):
        # v8 fist MCP span z/x was 0.55 (flat horizontal oval:
        # direction parallel to dorsal, degenerate frame)
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN, grip=1.0)
            knuckles = [m for m in meshes if m.name == "knuckle"]
            mcp = knuckles[0::3]
            for m in mcp:
                span = m.verts.max(0) - m.verts.min(0)
                self.assertGreater(span[2] / span[0], 1.15)
                # flush with the dorsal palm, not a proud ball
                self.assertLess(m.verts[:, 1].max(), 0.014)
                # soft facet colour, not a separate oval plate
                kl = _lum(m.colors)
                self.assertLess(kl.std(), 2.6)
                self.assertLess(kl.max() - kl.min(), 9.0)
            ymax = [m.verts[:, 1].max() for m in mcp]
            # middle leads, then index, ring, pinky steps down
            self.assertGreater(ymax[1], ymax[0])
            self.assertGreater(ymax[0], ymax[2])
            self.assertGreater(ymax[2], ymax[3])
            span_x = [m.verts[:, 0].max() - m.verts[:, 0].min()
                      for m in mcp]
            self.assertGreater(span_x[1], span_x[0])
            self.assertGreater(span_x[0], span_x[3])

    def test_pip_dip_flush_with_digit_tube(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        knuckles = [m for m in meshes if m.name == "knuckle"]
        fingers = [m for m in meshes if m.name == "finger"]
        for fi in range(4):
            pip, dip = knuckles[3 * fi + 1], knuckles[3 * fi + 2]
            finger = fingers[fi]
            # PIP facet does not poke past the front wall
            self.assertLessEqual(pip.verts[:, 2].max(),
                                 finger.verts[:, 2].max() + 0.002)
            self.assertLess(
                pip.verts[:, 0].max() - pip.verts[:, 0].min(),
                finger.verts[:, 0].max()
                - finger.verts[:, 0].min())
            self.assertLess(dip.verts[:, 2].max(),
                            finger.verts[:, 2].max())
            # PIP/DIP stay palmar of the dorsal plane in a fist
            self.assertLess(pip.verts[:, 1].max(), -0.035)
            for m in (pip, dip):
                kl = _lum(m.colors)
                self.assertLess(kl.std(), 2.6)


class TestPalmV9(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_palm_longer_straighter_distal_arc(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN, grip=1.0)
            palm = [m for m in meshes
                    if m.name == "hand-palm"][0]
            v = palm.verts
            ratio = (v[:, 2].max() - v[:, 2].min()) \
                / (v[:, 0].max() - v[:, 0].min())
            # v8 ratio ~1.25 (egg); v9 longer/narrower
            self.assertGreater(ratio, 1.38)

            def width(z0, z1):
                sel = v[(v[:, 2] >= z0) & (v[:, 2] < z1)]
                return sel[:, 0].max() - sel[:, 0].min()

            # distal palm stays broad into the knuckle arc
            self.assertGreater(width(0.16, 0.20)
                               / width(0.08, 0.12), 0.90)
            # distal edge follows the MCP arc: middle side
            # reaches further than the pinky side
            mid = v[np.abs(v[:, 0] - side * 0.023) < 0.03]
            pinky = v[np.abs(v[:, 0] + side * 0.07) < 0.02]
            self.assertGreater(mid[:, 2].max(),
                               pinky[:, 2].max() + 0.010)

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign
    # (test_hands_v14/v15 docstrings: thicker digits, tendon
    # ridges cut, envelope intentionally not byte-identical);
    # v15/v16 current gate. Assertion kept verbatim, still
    # runs; see docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_metacarpal_stripes_faint_but_present(self):
        for side in (-1, 1):
            for grip in (0.05, 1.0):
                meshes = _hand(np.zeros(3), FWD, side, SKIN,
                               grip=grip)
                palm = [m for m in meshes
                        if m.name == "hand-palm"][0]
                diff, std = _stripe_diff(palm)
                # v8 fist diff ~5.3 lum, dorsal std ~4.5
                self.assertLess(diff, 3.6)
                self.assertLess(std, 3.2)
            fist = _hand(np.zeros(3), FWD, side, SKIN, grip=1.0)
            palm = [m for m in fist if m.name == "hand-palm"][0]
            diff, _std = _stripe_diff(palm)
            self.assertGreater(diff, 0.8)   # planes still read


class TestInvariantsV9(unittest.TestCase):
    def test_grip_wrap_thumb_cross_monotonic(self):
        reaches = []
        for grip in (0.0, 0.35, 0.55, 0.8, 1.0):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=grip)
            reaches.append(max(
                m.verts[:, 2].max() for m in meshes
                if m.name == "finger"))
        self.assertEqual(reaches, sorted(reaches, reverse=True))
        fist = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        n = _names(fist)
        self.assertEqual(n["finger-groove"], 3)
        self.assertEqual(n["fingertip-contact"], 4)
        self.assertEqual(n["thumb-contact-shadow"], 1)
        thumb = [m for m in fist if m.name == "thumb"][0]
        self.assertLess(thumb.verts[:, 0].min(), -0.02)
        self.assertLess(thumb.verts[:, 1].min(), -0.10)

    def test_envelope_grip_unchanged_counts_contact(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        n = _names(meshes)
        self.assertEqual(n["grip-finger"], 8)
        self.assertEqual(n["grip-thumb"], 2)
        self.assertEqual(n["grip-knuckle"], 28)
        self.assertEqual(n["grip-contact-shadow"], 20)
        self.assertEqual(n["grip-nail"], 10)
        env = [m for m in meshes if m.name == "envelope-prop"][0]
        front_z = env.verts[:, 2].max()
        for pad in [m for m in meshes
                    if m.name == "grip-fingertip-pad"]:
            self.assertLessEqual(pad.verts[:, 2].min(),
                                 front_z + 0.002)
            self.assertGreater(pad.verts[:, 2].max(), front_z)

    def test_body_walk_and_envelope_integration(self):
        p, wd = PRESETS["detective"]
        walk = build_body(p, wd, BodyPose(walk_phase=1.3,
                                          walk_amp=1.0))
        n = _names(walk)
        self.assertEqual(n["finger"], 8)
        self.assertEqual(n["knuckle"], 24)
        for m in walk:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)
        held = build_body(p, wd, BodyPose(hold_envelope=0.85))
        n = _names(held)
        self.assertEqual(n["grip-finger"], 8)
        self.assertEqual(n["finger"], 0)


if __name__ == "__main__":
    unittest.main()
