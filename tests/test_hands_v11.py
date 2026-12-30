"""Hands v11 invariants (character/body3d.py): open fingers
no longer thin sticks (across axis was squeezed to 0.84 of
dorsal depth), fist MCP heads merge into one knuckle arc
instead of separated toe lobes, side-profile grooves soften
(finger-groove slots + palm valley colour), PIP/DIP facets
de-plate further into sunk domed ridges.  Vertex cost and
LOD tiers unchanged from v10 (v12 adds the 245-vert dorsal
bridge loft; see test_hands_v12); envelope byte-identical.
Baselines are the v10 before-capture in
output/final/hands-v11-metrics.json."""
import hashlib
import unittest
from collections import Counter

import numpy as np

from animation.hands_v11_proof import _finger_open, _plate_frac
from character.body3d import _envelope_grip_meshes, _hand

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y
# v10 before-capture (hands-v11-metrics.json "before")
V10 = {
    "open_prox_w_over_l": 0.168641,
    "open_distal_w_over_l": 0.116639,
    "open_gap": 0.015129,
    "fist_mcp_overlap": 0.898925,
    "fist_mcp_distal_protrusion": 0.027917,
    "fist_pip_plate": 0.278571,
    "groove_darkness": 0.217,
    "verts_open": 7019,
    "verts_fist": 7345,
}
ENVELOPE_SHA256 = ("6cba7ae96165e527283b3ce6f7eca1b3de6d4f59cc"
                   "618d584f50806f6f0f8e17")


def _verts(meshes):
    return sum(len(m.verts) for m in meshes)


def _mcp_overlap(meshes):
    knuckles = [m for m in meshes if m.name == "knuckle"]
    mcp = [knuckles[3 * i] for i in range(4)]
    centres = [m.verts.mean(0) for m in mcp]
    spans = [m.verts.max(0) - m.verts.min(0) for m in mcp]
    overlaps = []
    for i in range(3):
        spacing = abs(centres[i][0] - centres[i + 1][0])
        mean_w = 0.5 * (spans[i][0] + spans[i + 1][0])
        overlaps.append(mean_w / spacing)
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    protrusion = max(m.verts[:, 2].max() for m in mcp) \
        - palm.verts[:, 2].max()
    return float(np.mean(overlaps)), overlaps, protrusion


class TestOpenFingersV11(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_fingers_thicker_across_full(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=0.05)
            profs = [_finger_open(f) for f in meshes
                     if f.name == "finger"]
            self.assertEqual(len(profs), 4)
            prox = np.mean([p["prox_width_over_length"]
                            for p in profs])
            distal = np.mean([p["distal_width_over_length"]
                              for p in profs])
            # v10 0.169 / 0.117: sticks.  v11 ~0.218 / 0.154
            self.assertGreater(prox, 1.22 * V10[
                "open_prox_w_over_l"])
            self.assertGreater(distal, 1.22 * V10[
                "open_distal_w_over_l"])
            for p in profs:
                # across wider than deep (v10 0.86, inverted)
                self.assertGreater(
                    p["across_over_dorsal_prox"], 1.0)
                # fuller round tip, not a needle (v10 0.606)
                self.assertGreater(
                    p["tip_width_over_distal"], 0.64)
                # crease still reads, gentler than v10 0.938
                self.assertGreater(
                    p["pip_constriction_width"], 0.945)
                self.assertLess(
                    p["pip_constriction_width"], 0.97)

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_open_gap_narrower_not_merged(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.05)
        profs = [_finger_open(f) for f in meshes
                 if f.name == "finger"]
        gaps = []
        for i in range(3):
            spacing = abs(profs[i]["centre_x_ring1"]
                          - profs[i + 1]["centre_x_ring1"])
            mean_w = 0.5 * (profs[i]["ring_widths_across"][1]
                            + profs[i + 1][
                                "ring_widths_across"][1])
            gaps.append(spacing - mean_w)
        # fingers fuller so the air gap shrinks (v10 0.0151)
        # but open fingers must not interpenetrate
        self.assertLess(np.mean(gaps), 0.6 * V10["open_gap"])
        self.assertGreater(min(gaps), 0.0)


class TestFistLobesV11(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_mcp_arc_merged_less_toe(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=1.0)
            overlap, per_pair, protrusion = _mcp_overlap(meshes)
            # v10 overlap 0.899 (separated lobes, pinky pair
            # 0.765); v11 heads meet/overlap into one arc
            self.assertGreater(overlap, 1.05)
            self.assertGreater(min(per_pair), 0.90)
            # head tips no longer poke past the palm edge
            # as toes (v10 protrusion 0.0279)
            self.assertLess(
                protrusion,
                0.65 * V10["fist_mcp_distal_protrusion"])

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_pip_dip_ridge_not_plate(self):
        for grip in (0.05, 1.0):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=grip)
            knuckles = [m for m in meshes
                        if m.name == "knuckle"]
            fingers = [m for m in meshes if m.name == "finger"]
            for label, idx in (("pip", range(1, 12, 3)),
                               ("dip", range(2, 12, 3))):
                plate = np.mean([_plate_frac(knuckles[i])
                                 for i in idx])
                # v10 PIP 0.279 / DIP 0.279 open, 0.264 fist
                self.assertLess(plate, 0.25, (grip, label))
            if grip == 1.0:
                for fi in range(4):
                    pip = knuckles[3 * fi + 1]
                    # still flush with the folded digit tube
                    self.assertLessEqual(
                        pip.verts[:, 2].max(),
                        fingers[fi].verts[:, 2].max() + 0.002)
                    self.assertLess(pip.verts[:, 1].max(),
                                    -0.035)


class TestGroovesV11(unittest.TestCase):
    def test_finger_groove_slots_softened(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        grooves = [m for m in meshes
                   if m.name == "finger-groove"]
        self.assertEqual(len(grooves), 3)
        skin_lum = float(SKIN @ np.array([0.299, 0.587, 0.114]))
        darkness = np.mean([
            1.0 - (m.colors @ np.array(
                [0.299, 0.587, 0.114])).mean() / skin_lum
            for m in grooves])
        # v10 darkness 0.217, span y 0.020 / z 0.043: a dark
        # slot in side profile.  v11 smaller and lighter
        self.assertLess(darkness, 0.85 * V10["groove_darkness"])
        span = np.mean([m.verts.max(0) - m.verts.min(0)
                        for m in grooves], axis=0)
        self.assertLess(span[1], 0.016)
        self.assertLess(span[2], 0.034)


class TestCostEnvelopeV11(unittest.TestCase):
    def test_vertex_cost_unchanged_lod_kept(self):
        for grip, v10_verts in ((0.05, V10["verts_open"]),
                                (1.0, V10["verts_fist"])):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=grip)
            # v12 dorsal bridge loft: +245 closeup verts
            self.assertEqual(_verts(meshes), v10_verts + 245)
            n = Counter(m.name for m in meshes)
            self.assertEqual(n["finger"], 4)
            self.assertEqual(n["knuckle"], 12)
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                m.name)
                self.assertTrue(np.isfinite(m.colors).all(),
                                m.name)
        tiers = {d: _verts(_hand(np.zeros(3), FWD, 1, SKIN,
                                 grip=1.0, detail=d))
                 for d in (1.0, 0.6, 0.4)}
        self.assertLess(tiers[0.6], 0.82 * tiers[1.0])
        self.assertLess(tiers[0.4], 0.65 * tiers[1.0])

    # SUPERSEDED 2026-12-30: hands v14 intentionally leaves
    # the legacy skeletal envelope path (test_hands_v14
    # docstring), so the pre-v14 hash cannot hold; v15/v16
    # are the current gate. Assertion kept verbatim, still
    # runs; see docs/FULL-TEST-TRIAGE-2026-12-30.md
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
