"""Hands v10 invariants (character/body3d.py): dorsal eminence
shoulders + central hollow + knuckle valleys (v9 measured
negative relief/valley depth), finger segment taper with
PIP/DIP crease constriction (v9 ~1.00, toe lobes), PIP/DIP
de-plated, thinner seated nails, vertex/face cost cut at
closeup detail plus LOD tiers by shot size, envelope grip
byte-identical to v9."""
import hashlib
import unittest
from collections import Counter

import numpy as np

from animation.hands_v10_proof import _palm_dorsal
from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, build_body)
from presets.detective import PRESETS

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y
# v9 hand cost (hands-v9-3d-metrics.json after)
V9_VERTS = {1.0: 11152, 0.05: 10684}
V9_FACES = {1.0: 20096, 0.05: 19308}
ENVELOPE_SHA256 = ("6cba7ae96165e527283b3ce6f7eca1b3de6d4f59cc"
                   "618d584f50806f6f0f8e17")


def _names(meshes):
    return Counter(m.name for m in meshes)


def _verts(meshes):
    return sum(len(m.verts) for m in meshes)


def _faces(meshes):
    return sum(len(m.faces) for m in meshes)


def _ring_radii(finger):
    seg = (len(finger.verts) - 2) // 9
    radii = []
    for i in range(9):
        ring = finger.verts[i * seg:(i + 1) * seg]
        radii.append(float(np.linalg.norm(
            ring - ring.mean(0), axis=1).max()))
    return radii


class TestCostV10(unittest.TestCase):
    def test_closeup_cost_cut_counts_kept(self):
        for side in (-1, 1):
            for grip in (0.05, 1.0):
                meshes = _hand(np.zeros(3), FWD, side, SKIN,
                               grip=grip)
                # >=30% fewer verts/faces than v9 at the
                # same closeup detail, same mesh anatomy
                self.assertLess(_verts(meshes),
                                0.70 * V9_VERTS[grip])
                self.assertLess(_faces(meshes),
                                0.70 * V9_FACES[grip])
                n = _names(meshes)
                self.assertEqual(n["finger"], 4)
                self.assertEqual(n["knuckle"], 12)
                self.assertEqual(n["thumb-knuckle"], 2)
                self.assertEqual(n["nail"], 4)
                self.assertEqual(n["hand-palm"], 1)
                self.assertEqual(n["palm-crease"], 22)
                for m in meshes:
                    self.assertTrue(np.isfinite(m.verts).all(),
                                    m.name)
                    self.assertTrue(np.isfinite(m.colors).all(),
                                    m.name)

    def test_lod_tiers_scale_cost_keep_anatomy(self):
        tiers = {}
        for detail in (1.0, 0.6, 0.4):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0,
                           detail=detail)
            tiers[detail] = meshes
            self.assertEqual(_names(meshes)["finger"], 4)
            self.assertEqual(_names(meshes)["knuckle"], 12)
        self.assertLess(_verts(tiers[0.6]),
                        0.82 * _verts(tiers[1.0]))
        self.assertLess(_verts(tiers[0.4]),
                        0.65 * _verts(tiers[1.0]))
        # silhouette preserved across tiers (no LOD shrink)
        base = np.vstack([m.verts for m in tiers[1.0]])
        for detail in (0.6, 0.4):
            vv = np.vstack([m.verts for m in tiers[detail]])
            delta = np.abs(np.concatenate([vv.min(0), vv.max(0)])
                           - np.concatenate([base.min(0),
                                             base.max(0)]))
            self.assertLess(delta.max(), 0.008)

    def test_body_uses_lod_closeup_opt_in(self):
        p, wd = PRESETS["detective"]
        body = build_body(p, wd, BodyPose())
        hi = build_body(p, wd, BodyPose(hand_detail=1.0))
        # v9 body stand was 31424 verts; default body-shot
        # LOD cuts it by >25%, closeup opt-in still cuts >15%
        self.assertLess(_verts(body), 0.75 * 31424)
        self.assertLess(_verts(hi), 0.85 * 31424)
        self.assertLess(_verts(body), _verts(hi))
        self.assertEqual(_names(body)["finger"], 8)


class TestDorsalAnatomyV10(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign
    # (test_hands_v14/v15 docstrings: thicker digits, tendon
    # ridges cut, envelope intentionally not byte-identical);
    # v15/v16 current gate. Assertion kept verbatim, still
    # runs; see docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_eminence_shoulders_and_valleys(self):
        for grip in (0.05, 1.0):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=grip)
            palm = [m for m in meshes
                    if m.name == "hand-palm"][0]
            d = _palm_dorsal(palm)
            # v9: thenar relief -0.0039/-0.0035, hypothenar
            # -0.0100/-0.0132, knuckle valley -0.0015/-0.0004
            self.assertGreater(d["thenar_relief"], 0.0)
            self.assertGreater(d["hypothenar_relief"], -0.009)
            self.assertGreater(d["thenar_shoulder"], 0.008)
            self.assertGreater(d["hypothenar_shoulder"], 0.005)
            # radial eminence fuller than ulnar
            self.assertGreater(d["eminence_asymmetry"], 0.004)
            # local groove depth between metacarpal ridges:
            # shallow mid-palm when open, deepening distally
            # and in a fist (extensor valleys under tension)
            self.assertGreater(
                d["adjacent_valley_depth_mid"], 0.0)
            self.assertGreater(
                d["adjacent_valley_depth_distal"], 0.0008)
            if grip == 1.0:
                self.assertGreater(
                    d["adjacent_valley_depth_mid"], 0.0008)
            # transverse arch still falls to both borders
            self.assertGreater(d["transverse_arch"], 0.008)
        fist = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        palm = [m for m in fist if m.name == "hand-palm"][0]
        # fist knuckle valleys now positive on the arch-mixed
        # mean too (v9 -0.0004)
        self.assertGreater(
            _palm_dorsal(palm)["knuckle_valley_depth"], 0.0)


class TestFingerLobesV10(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_segment_taper_and_crease_constriction(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.05)
        for finger in [m for m in meshes if m.name == "finger"]:
            r = _ring_radii(finger)
            # v9 taper 0.884 / 0.821, constriction 0.997/1.010
            self.assertLess(r[3] / r[1], 0.885)
            self.assertLess(r[5] / r[3], 0.825)
            self.assertLess(r[2] / (0.5 * (r[1] + r[3])), 0.96)
            self.assertLess(r[4] / (0.5 * (r[3] + r[5])), 0.96)
            # constriction is a crease, not a caterpillar bead
            self.assertGreater(r[2] / (0.5 * (r[1] + r[3])),
                               0.88)
            self.assertLess(r[8], r[6] * 0.45)   # rounded tip

    def test_pip_dip_deplated_and_flush(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        knuckles = [m for m in meshes if m.name == "knuckle"]
        fingers = [m for m in meshes if m.name == "finger"]
        for fi in range(4):
            pip, dip = knuckles[3 * fi + 1], knuckles[3 * fi + 2]
            # retessellated facet: 140 verts, was 280
            self.assertEqual(len(pip.verts), 140)
            self.assertEqual(len(dip.verts), 140)
            # still flush with the digit tube in a fist
            self.assertLessEqual(
                pip.verts[:, 2].max(),
                fingers[fi].verts[:, 2].max() + 0.002)
            self.assertLess(pip.verts[:, 1].max(), -0.035)
            self.assertLess(dip.verts[:, 2].max(),
                            fingers[fi].verts[:, 2].max())

    def test_nails_thinner_longer_seated(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.05)
        nails = [m for m in meshes if m.name == "nail"]
        self.assertEqual(len(nails), 4)
        spans = [nail.verts.max(0) - nail.verts.min(0)
                 for nail in nails]
        # v9 index span ~0.0216 wide x 0.0294 long,
        # thickness span 0.0159; v10 longer and thinner
        # (pinky distal segment is shorter, hence the mean)
        self.assertGreater(np.mean([s[2] for s in spans]),
                           0.029)
        self.assertGreater(spans[0][2], 0.030)
        for nail, span in zip(nails, spans):
            self.assertLess(span[1], 0.0165)
            self.assertEqual(len(nail.verts), 70)   # was 96


class TestEnvelopeIdenticalV10(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14 intentionally leaves
    # the legacy skeletal envelope path (test_hands_v14
    # docstring), so the pre-v14 hash cannot hold.
    @unittest.expectedFailure
    def test_envelope_grip_byte_identical(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        h = hashlib.sha256()
        for m in meshes:
            h.update(m.name.encode())
            h.update(np.round(m.verts, 6).tobytes())
            h.update(np.round(m.colors, 4).tobytes())
            h.update(np.asarray(m.faces, int).tobytes())
        self.assertEqual(h.hexdigest(), ENVELOPE_SHA256)
        self.assertEqual(_verts(meshes), 13614)


if __name__ == "__main__":
    unittest.main()
