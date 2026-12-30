"""Hands v12 invariants (character/body3d.py): dorsal bridge
loft merges the fist palm shelf and MCP lobes into one
surface (distal coverage up, height drop and pair notch
down, shallow head/valley relief), bridge sunk inside the
palm when open and emerging monotonically as the fist
closes, thumb carries metacarpal belly/pinch volume instead
of a uniform stick, thenar long axis follows the thumb.
Envelope grip byte-identical.  Baselines are the v11
before-capture in output/final/hands-v12-metrics.json."""
import hashlib
import unittest
from collections import Counter

import numpy as np

from animation.hands_v12_proof import _bridge, _notch, _palm, \
    _thumb
from character.body3d import _envelope_grip_meshes, _hand

SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y
# v11 before-capture (hands-v12-metrics.json "before")
V11 = {
    "fist_coverage": 0.731707,
    "fist_height_drop": 0.011565,
    "fist_pair_notch": 0.004175,
    "open_coverage": 0.853659,
    "thumb_prox_width": 0.05487,
    "thumb_belly_mcp": 1.149819,
    "thumb_belly_ip": 1.191942,
    "thumb_across_deep": 1.031953,
    "thenar_deg": 39.328754,
    "verts_open": 7019,
    "verts_fist": 7345,
}
ENVELOPE_SHA256 = ("6cba7ae96165e527283b3ce6f7eca1b3de6d4f59cc"
                   "618d584f50806f6f0f8e17")


def _verts(meshes):
    return sum(len(m.verts) for m in meshes)


class TestDorsalBridgeV12(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_fist_shelf_and_lobes_merged(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=1.0)
            bridge = [m for m in meshes
                      if m.name == "dorsal-bridge"]
            self.assertEqual(len(bridge), 1)
            self.assertTrue(np.isfinite(bridge[0].verts).all())
            self.assertTrue(np.isfinite(bridge[0].colors).all())
            if side == 1:
                notch = _notch(meshes)
                # v11 coverage 0.732: notches between toes.
                # v12 bridge skin fills the distal band
                self.assertGreater(notch["distal_coverage"],
                                   0.92)
                self.assertGreater(notch["distal_coverage"],
                                   V11["fist_coverage"] + 0.15)
                # dorsal height no longer shelves then drops
                # to the lobes (v11 drop 0.0116)
                self.assertLess(
                    notch["height_drop_palm_to_distal"],
                    0.65 * V11["fist_height_drop"])
                # valleys step back only shallowly (v11
                # pair notch 0.00418)
                self.assertLess(notch["pair_notch_mean"],
                                0.5 * V11["fist_pair_notch"])
                self.assertGreater(notch["pair_notch_mean"],
                                   -0.002)
                info = _bridge(meshes)
                # shallow head/valley relief: ridges read,
                # lobes do not separate
                self.assertGreater(info["distal_relief_mean"],
                                   0.0008)
                self.assertLess(info["distal_relief_mean"],
                                0.006)
                # bridge reaches past the palm edge (0.219)
                # to the knuckle arc, middle-led
                self.assertGreater(info["bbox_max"][2], 0.235)
                self.assertLess(info["bbox_max"][2], 0.25)

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_bridge_sunk_open_emerges_with_fist(self):
        zmax = {}
        for grip in (0.05, 0.55, 0.8, 0.9, 1.0):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN,
                           grip=grip)
            bridge = [m for m in meshes
                      if m.name == "dorsal-bridge"][0]
            zmax[grip] = float(bridge.verts[:, 2].max())
            # grip-invariant vertex count (no pop-in mesh)
            self.assertEqual(len(bridge.verts), 245)
        # open/mid: contracted inside the palm loft
        # (palm distal edge z 0.219, dorsal y ~0.029)
        self.assertLess(zmax[0.05], 0.19)
        self.assertEqual(zmax[0.05], zmax[0.55])
        # emergence is monotonic as the fist closes
        self.assertLess(zmax[0.55], zmax[0.8])
        self.assertLess(zmax[0.8], zmax[0.9])
        self.assertLess(zmax[0.9], zmax[1.0])
        # open dorsal surface unchanged by the sunk bridge:
        # coverage/notch match the v11 open capture
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.05)
        notch = _notch(meshes)
        self.assertAlmostEqual(notch["distal_coverage"],
                               V11["open_coverage"], places=5)

    def test_bridge_winding_outward(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=1.0)
            b = [m for m in meshes
                 if m.name == "dorsal-bridge"][0]
            tris = b.verts[np.asarray(b.faces)]
            normals = np.cross(tris[:, 1] - tris[:, 0],
                               tris[:, 2] - tris[:, 0])
            # top grid faces (first (ns-1)*(nu-1)*2) point
            # dorsal (+y in hand space) for both hands
            top = normals[:2 * 9 * 18]
            self.assertGreater(float(np.mean(top[:, 1] > 0)),
                               0.95)


class TestThumbPalmV12(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign (above).
    @unittest.expectedFailure
    def test_thumb_volume_not_stick(self):
        for side in (-1, 1):
            meshes = _hand(np.zeros(3), FWD, side, SKIN,
                           grip=0.05)
            thumb = _thumb(meshes)
            # proximal belly wider than v11's stick
            self.assertGreater(thumb["ring_widths"][1],
                               1.08 * V11["thumb_prox_width"])
            # belly pinches at MCP and IP joints
            self.assertGreater(thumb["belly_over_mcp_joint"],
                               V11["thumb_belly_mcp"] + 0.03)
            self.assertGreater(thumb["belly_over_ip_joint"],
                               V11["thumb_belly_ip"] + 0.03)
            # across-full cross-section, not round tube
            self.assertGreater(thumb["across_over_deep_prox"],
                               1.06)
            # tip still tapers (not a sausage)
            self.assertLess(thumb["tip_over_prox_width"], 0.50)
            self.assertGreater(thumb["tip_over_prox_width"],
                               0.35)

    def test_thenar_follows_thumb(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.05)
        palm = _palm(meshes)
        # v11 thenar axis 39.3 deg off the thumb metacarpal
        self.assertLess(palm["thenar"]["long_axis_vs_thumb_deg"],
                        0.65 * V11["thenar_deg"])
        # mounds fuller than v11 (volume proxies
        # thenar 0.000271 / hypothenar 0.000167)
        self.assertGreater(palm["thenar"]["volume_proxy"],
                           0.00035)
        self.assertGreater(palm["hypothenar"]["volume_proxy"],
                           0.00019)
        self.assertGreater(palm["wrist_palm_z_overlap"], 0.12)


class TestCostEnvelopeV12(unittest.TestCase):
    def test_vertex_cost_bridge_only_lod_kept(self):
        # +245 closeup bridge verts over v11, nothing else
        for grip, v11_verts in ((0.05, V11["verts_open"]),
                                (1.0, V11["verts_fist"])):
            meshes = _hand(np.zeros(3), FWD, 1, SKIN,
                           grip=grip)
            self.assertEqual(_verts(meshes), v11_verts + 245)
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
