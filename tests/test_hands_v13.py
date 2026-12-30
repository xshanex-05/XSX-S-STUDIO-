"""Hands v13 invariants (character/body3d.py): fist lobes
domed through the dorsal bridge (head relief and crest
height up, finger protrusion past the bridge edge down,
coverage kept), stylised thumb (open arc, paddle distal,
blunt tip, smoother taper), palm dorsal form (eminence
relief and metacarpal valley depth up).  Envelope grip
byte-identical, no vertex cost change.  Baselines are the
v12 before-capture in output/final/hands-v13-metrics.json.
"""
import hashlib
import unittest
from collections import Counter

import numpy as np

from animation.hands_v13_proof import _domes, _dorsal, \
    _thumb_style
from character.body3d import _envelope_grip_meshes, _hand

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y
# v12 before-capture (hands-v13-metrics.json "before")
V12 = {
    "fist_relief": 0.001614,
    "fist_crest_rise": -0.003156,
    "fist_protrusion_max": 0.007594,
    "fist_coverage": 0.97561,
    "thumb_prox_width": 0.062223,
    "thumb_paddle": 0.548431,
    "thumb_tip_over_prox": 0.427769,
    "thumb_mcp_bend": 7.061637,
    "thumb_ip_bend": 5.074844,
    "thumb_chord_dev": 0.008758,
    "thumb_taper_step_min": 0.795219,
    "thenar_relief_open": 0.001224,
    "hypothenar_relief_open": -0.004973,
    "hypothenar_relief_fist": -0.008058,
    "adjacent_valley_mid_open": 0.000179,
    "adjacent_valley_distal_open": 0.000881,
    "verts_open": 7264,
    "verts_fist": 7590,
}
ENVELOPE_SHA256 = ("6cba7ae96165e527283b3ce6f7eca1b3de6d4f59cc"
                   "618d584f50806f6f0f8e17")


def _verts(meshes):
    return sum(len(m.verts) for m in meshes)


class TestDomedLobesV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above);
    # v15 explicitly fixes the domed fist.
    @unittest.expectedFailure
    def test_lobes_domed_through_bridge(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=1.0)
            bridge = [m for m in meshes
                      if m.name == "dorsal-bridge"]
            self.assertEqual(len(bridge), 1)
            self.assertTrue(np.isfinite(bridge[0].verts).all())
            if side == 1:
                domes = _domes(meshes)
                # v12 relief 0.0016: flat ramp, lobes stood
                # on it.  v13 domes in the skin, still short
                # of the v12 separation bound (0.006)
                self.assertGreater(domes["relief_mean"],
                                   1.6 * V12["fist_relief"])
                self.assertLess(domes["relief_mean"], 0.006)
                # crest holds proximal height (v12 crest bin
                # 0.0032 below the proximal slope)
                self.assertGreater(
                    domes["crest_rise_over_proximal"], -0.001)
                # finger tubes no longer poke past the bridge
                # edge as toes (v12 max protrusion 0.0076)
                self.assertLess(
                    domes["finger_z_protrusion_max"],
                    0.25 * V12["fist_protrusion_max"])
                # bridge skin above the MCP heads it covers
                self.assertGreater(domes["skin_over_mcp_min"],
                                   0.008)
                # middle dome leads the arc
                self.assertEqual(
                    int(np.argmax(domes["head_y"])), 1)

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_bridge_open_unchanged_emerges(self):
        zmax = {}
        for grip in (0.05, 0.55, 0.8, 0.9, 1.0):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN,
                           grip=grip)
            bridge = [m for m in meshes
                      if m.name == "dorsal-bridge"][0]
            zmax[grip] = float(bridge.verts[:, 2].max())
            self.assertEqual(len(bridge.verts), 245)
        # dome terms scale with emergence: open/mid bridge
        # stays sunk at the v12 position
        self.assertLess(zmax[0.05], 0.19)
        self.assertEqual(zmax[0.05], zmax[0.55])
        self.assertLess(zmax[0.55], zmax[0.8])
        self.assertLess(zmax[0.8], zmax[0.9])
        self.assertLess(zmax[0.9], zmax[1.0])
        self.assertLess(zmax[1.0], 0.25)


class TestStylisedThumbV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_thumb_arc_paddle_blunt_tip(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=0.05)
            thumb = _thumb_style(meshes)
            if side == 1:
                # v12 straight stick: bends 7+5 deg, chord
                # deviation 0.0088.  v13 gentle drawn arc
                self.assertGreater(thumb["mcp_bend_deg"],
                                   V12["thumb_mcp_bend"] + 3.0)
                self.assertGreater(thumb["ip_bend_deg"],
                                   V12["thumb_ip_bend"] + 2.0)
                self.assertGreater(
                    thumb["chord_deviation_max"],
                    1.3 * V12["thumb_chord_dev"])
                # paddle: fuller proximal and distal, blunt
                # tip, still tapering (tip < half of prox)
                self.assertGreater(
                    thumb["prox_width"],
                    1.06 * V12["thumb_prox_width"])
                self.assertGreater(thumb["paddle_distal_over_prox"],
                                   V12["thumb_paddle"] + 0.02)
                self.assertGreater(thumb["tip_over_prox_width"],
                                   V12["thumb_tip_over_prox"] + 0.03)
                self.assertLess(thumb["tip_over_prox_width"],
                                0.50)
                # smoother taper, no abrupt stick steps
                self.assertGreater(thumb["taper_step_min"],
                                   V12["thumb_taper_step_min"])
                # across-full paddle cross-section
                self.assertGreater(min(thumb["across_over_deep"]),
                                   1.10)


class TestPalmDorsalV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_eminence_and_valley_form(self):
        for grip in (0.05, 1.0):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN,
                           grip=grip)
            d = _dorsal(meshes)
            # thenar relief up from v12 0.0012
            self.assertGreater(d["thenar_relief"],
                               2.0 * V12["thenar_relief_open"])
            # hypothenar relief was negative in v12
            # (-0.0050 open / -0.0081 fist): much shallower
            base = V12["hypothenar_relief_open"] if grip < 0.5 \
                else V12["hypothenar_relief_fist"]
            self.assertGreater(d["hypothenar_relief"],
                               base + 0.0025)
            # radial eminence still fuller than ulnar, arch
            # still falls to both borders
            self.assertGreater(d["eminence_asymmetry"], 0.004)
            self.assertGreater(d["transverse_arch"], 0.008)
            if grip < 0.5:
                # metacarpal valleys read mid-palm and
                # distally (v12 0.00018 / 0.00088)
                self.assertGreater(
                    d["adjacent_valley_depth_mid"],
                    2.0 * V12["adjacent_valley_mid_open"])
                self.assertGreater(
                    d["adjacent_valley_depth_distal"],
                    1.25 * V12["adjacent_valley_distal_open"])
                # wrist narrower than the distal palm
                self.assertLess(d["width_by_z"][0],
                                0.65 * d["width_by_z"][3])


class TestCostEnvelopeV13(unittest.TestCase):
    def test_vertex_cost_unchanged_lod_kept(self):
        for grip, v12_verts in ((0.05, V12["verts_open"]),
                                (1.0, V12["verts_fist"])):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN,
                           grip=grip)
            self.assertEqual(_verts(meshes), v12_verts)
            n = Counter(m.name for m in meshes)
            self.assertEqual(n["dorsal-bridge"], 1)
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
        bridge_tiers = [
            len([m for m in _hand(np.zeros(3), FWD, 1, SKIN,
                                  grip=1.0, detail=d)
                 if m.name == "dorsal-bridge"][0].verts)
            for d in (1.0, 0.6, 0.4)]
        self.assertEqual(bridge_tiers, [245, 163, 97])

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
