"""Engine v10 FACE: TDP domes carry nose projection, hair
crown masses / soft lock clumps, ear de-ringing (cup shell
actually rendered, flattened cartilage folds).
v9 measured values in comments (captured on the untouched v9
tree before head3d.py was edited; see v10_face_proof metrics).
"""
import unittest

import numpy as np

from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              _lid_edge_c, build_character,
                              build_head_mesh, compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE


class NoseV10(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_tdp_domes_are_highest_not_centreline(self):
        p = DETECTIVE
        v = build_head_mesh(p).verts
        tip_y = -0.10 - 0.245 * p.nose_length
        sel = v[np.abs(v[:, 1] - tip_y) < 0.015]

        def z_at(x0):
            m = sel[np.abs(sel[:, 0] - x0) < 0.02]
            return float(m[:, 2].max())

        centre, tdp, flank = z_at(0.0), z_at(0.05), z_at(0.10)
        # v9: centre 0.8453, TDP 0.8303, flank 0.8077
        #     (centre-TDP +0.0151: centreline highest)
        # v10: centre 0.8475, TDP 0.8482, flank 0.8291
        #     (centre-TDP -0.0007: domes carry projection,
        #      centre projection kept, lobule broader)
        self.assertGreater(centre, 0.84)
        self.assertLess(centre - tdp, 0.002)
        self.assertGreaterEqual(tdp, centre - 0.002)
        self.assertGreater(flank, 0.82)
        self.assertLess(centre - flank, 0.030)
        # most-forward tip-band vertex sits off the midline,
        # on a dome (v9: x -0.0049, z 0.8463; v10 x -0.0483,
        # z 0.8500)
        band = v[(np.abs(v[:, 1] - tip_y) < 0.06)
                 & (np.abs(v[:, 0]) < 0.16)]
        top = band[int(np.argmax(band[:, 2]))]
        self.assertGreater(abs(float(top[0])), 0.03)
        self.assertGreater(float(top[2]), 0.848)


class HairV10(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_crown_colour_striping_down(self):
        hm = _hair_mesh(DETECTIVE)
        hv, hc = hm.verts, hm.colors
        lum = hc.mean(axis=1)
        row = lum[16 * 128:17 * 128]
        # v9 row-16 lum std 8.26, hf 3.64; v10 6.33 / 2.68
        # (broader clumps, sheen gated by ridges, fine stripe
        # nearly gone)
        self.assertLess(float(row.std()), 7.0)
        self.assertLess(float(np.abs(np.diff(row)).mean()), 3.1)
        # apex still closed, crown height kept (v9 ymax 1.1994)
        apex = hv[:128]
        self.assertLess(float(np.hypot(
            apex[:, 0], apex[:, 2] + 0.06).max()), 0.03)
        self.assertGreater(float(hv[:, 1].max()), 1.19)
        # front hairline irregularity kept (v9 std 0.0718,
        # v10 0.0669 -- calmer sawtooth, still irregular)
        edge = hv[-128:]
        front = edge[edge[:, 2] > 0.45]
        self.assertGreater(float(front[:, 1].std()), 0.064)

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_locks_are_clumps_not_slashes(self):
        locks = _hair_locks(DETECTIVE)
        # v9: 19 locks; v10: 24 (wide underlayer added)
        self.assertGreaterEqual(len(locks), 23)
        self.assertEqual(len(locks[0].verts), 20)
        ratios, contrasts, maxw, bends = [], [], [], []
        for lk in locks:
            vv = lk.verts.reshape(-1, 5, 3)
            widths = [float(np.hypot(*(vv[r, -1, :2]
                                       - vv[r, 0, :2])))
                      for r in range(len(vv))]
            ratios.append(widths[-1] / max(widths))
            maxw.append(max(widths))
            cc = lk.colors.reshape(-1, 5, 3).mean(axis=2)
            contrasts.append(float((cc[:, 2] / cc[:, 0]).mean()))
            c = vv[:, 2, :2]
            d = np.diff(c, axis=0)
            d = d / np.linalg.norm(d, axis=1, keepdims=True)
            bends.append(float(np.degrees(np.arccos(np.clip(
                (d[:-1] * d[1:]).sum(axis=1), -1, 1))).mean()))
        # v9: mean max width 0.0677, tip/max 0.098 (needle),
        # ridge/edge 1.583 (bright line, dark edges), bend 13.2
        # v10: 0.0848 / 0.264 (blunt clump tip) / 1.229 / 19.6
        self.assertGreater(float(np.mean(maxw)), 0.078)
        self.assertGreater(float(np.mean(ratios)), 0.20)
        self.assertLess(float(np.mean(contrasts)), 1.35)
        self.assertGreater(float(np.mean(bends)), 16.0)
        meshes = build_character(DETECTIVE, DETECTIVE_WARDROBE,
                                 compose("neutral"))
        names = [m.name for m in meshes]
        self.assertGreaterEqual(names.count("hair-lock"), 23)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)


class EarV10(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_ear_cup_renders_and_de_ringed(self):
        ears = _ear_meshes(DETECTIVE, 1)
        by = {m.name: m for m in ears}
        # v10 root fix: _sphere winding faces inward, so the
        # shell outer surface was culled and only proud tubes
        # showed (floating ring).  Ear parts double-sided now.
        for m in ears:
            self.assertTrue(m.double_sided, m.name)
        # shell value zones (v9 flat colour colstd 0.00,
        # v10 18.04: rim light / cup shadow / lobe pink)
        shell = by["ear"]
        self.assertGreater(
            float(shell.colors.mean(axis=1).std()), 10.0)
        # ear seated outward + longer (v9 shell y-ext 0.344,
        # v10 0.356; top toward brow, lobe toward nose base)
        self.assertGreater(float(shell.verts[:, 1].max()
                                 - shell.verts[:, 1].min()), 0.35)
        groove = by["ear-helix-groove"]
        # groove shorter/lighter (v9 z-ext 0.104 colmean 78.3,
        # v10 0.087 / 97.9): hint, not an ink ring
        self.assertLess(float(groove.verts[:, 2].max()
                              - groove.verts[:, 2].min()), 0.095)
        self.assertGreater(float(groove.colors.mean()), 90)
        # concha/canal lighter (v9 62.6 / 77.5, v10 82.0 / 92.4)
        self.assertGreater(float(by["ear-concha"].colors.mean()),
                           76)
        self.assertGreater(float(by["inner-ear"].colors.mean()),
                           86)
        # crus of helix present, dividing the concha
        self.assertIn("ear-crus-helix", by)
        # crura sunk/shortened (v9 upper y-ext 0.055,
        # v10 smaller; upper still longer than lower)
        up = by["ear-crus-upper"].verts
        lo = by["ear-crus-lower"].verts
        self.assertLess(float(up[:, 1].max() - up[:, 1].min()),
                        0.055)
        self.assertGreater(float(up[:, 1].max() - up[:, 1].min()),
                           float(lo[:, 1].max() - lo[:, 1].min()))
        # depth invariant kept: helix proud of concha floor
        # (v9 0.0695, v10 0.0679)
        depth = (by["ear-helix"].verts[:, 0].max()
                 - by["ear-concha"].verts[:, 0].max())
        self.assertGreater(depth, 0.065)
        allv = np.vstack([m.verts for m in ears])
        self.assertGreater(allv[:, 0].max()
                           - allv[:, 0].min(), 0.165)
        for m in ears:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)


class InvariantsV10(unittest.TestCase):
    def test_blink_and_mouth_invariants_kept(self):
        st = compose("neutral")
        shut = compose("neutral", blink=1.0)
        self.assertGreater(_lid_edge_c(st, True)
                           - _lid_edge_c(st, False), 0.58)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))
        for vis in ("rest", "MBP", "A", "O", "U"):
            meshes = build_character(
                DETECTIVE, DETECTIVE_WARDROBE,
                compose("neutral", vis))
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                (vis, m.name))


if __name__ == "__main__":
    unittest.main()
