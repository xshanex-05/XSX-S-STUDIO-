"""Engine v12 FACE (track B): subdivided smooth lock ribbons,
reduced/broadened crown crest, ear tuck rebalanced.
v11 measured values in comments (captured on the untouched
v11 tree before head3d.py was edited; see v12_face_proof
metrics).  Note: the v11 crown test's right-left > 0.012 /
peak-x bounds and its 20-vert lock bound are superseded by
this cycle by design.
"""
import unittest

import numpy as np

from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              _lid_edge_c, _profile_at,
                              build_character, compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE


class LocksV12(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_locks_subdivided_less_shard(self):
        locks = _hair_locks(DETECTIVE)
        self.assertGreaterEqual(len(locks), 23)
        # v11: 4 rows x 5 cols = 20 verts / 24 faces per lock
        # v12: 10 rows x 7 cols = 70 / 108 (temple 7 x 7)
        self.assertEqual(len(locks[0].verts), 70)
        self.assertEqual(len(locks[0].faces), 108)
        ratios, contrasts, maxw, bends = [], [], [], []
        discs, colsteps, tip_arcs, seglens, longsteps = \
            [], [], [], [], []
        for lk in locks:
            vv = lk.verts.reshape(-1, 7, 3)
            widths = [float(np.hypot(*(vv[r, -1, :2]
                                       - vv[r, 0, :2])))
                      for r in range(len(vv))]
            ratios.append(widths[-1] / max(widths))
            maxw.append(max(widths))
            cc = lk.colors.reshape(-1, 7, 3).mean(axis=2)
            contrasts.append(float((cc[:, 3] / cc[:, 0]).mean()))
            c = vv[:, 3, :2]
            d = np.diff(c, axis=0)
            seglens.append(float(
                np.linalg.norm(d, axis=1).mean()))
            dn = d / np.linalg.norm(d, axis=1, keepdims=True)
            bends.append(float(np.degrees(np.arccos(np.clip(
                (dn[:-1] * dn[1:]).sum(axis=1), -1, 1))).mean()))
            longsteps.append(float(np.abs(np.diff(cc[:, 3])).max()))
            for r in range(len(vv)):
                slopes = np.diff(vv[r, :, 2]) / np.maximum(
                    np.abs(np.diff(vv[r, :, 0])), 1e-6)
                discs.append(float(np.abs(np.diff(slopes)).mean()))
                colsteps.append(
                    float(np.abs(np.diff(cc[r])).max()))
            tip_arcs.append(float(
                0.5 * (vv[-1, 0, 1] + vv[-1, -1, 1])
                - vv[-1, 3, 1]))
        # v11: max width 0.0852, tip/max 0.294, ridge/edge
        # 1.099, bend 19.4 deg/seg, seg-len 0.1237,
        # slope-disc 0.383, colstep 1.58, long-colstep 4.08,
        # tip-arc 0.0357, spec 0.09/16
        # v12: 0.0871 / 0.287 / 1.049 / 6.6 / 0.0413 / 0.285 /
        # 0.63 / 1.09 / 0.0364 / 0.07/12 -- same authored
        # clumps, bends and value steps spread over the
        # subdivided ribbon instead of snapping per facet
        self.assertGreater(float(np.mean(maxw)), 0.078)
        self.assertGreater(float(np.mean(ratios)), 0.20)
        self.assertLess(float(np.mean(contrasts)), 1.08)
        self.assertLess(float(np.mean(bends)), 10.0)
        self.assertLess(float(np.mean(seglens)), 0.06)
        self.assertLess(float(np.mean(discs)), 0.33)
        self.assertLess(float(np.mean(colsteps)), 0.9)
        self.assertLess(float(np.mean(longsteps)), 1.6)
        self.assertGreater(float(np.mean(tip_arcs)), 0.025)
        self.assertLess(locks[0].specular, 0.08)
        self.assertLess(locks[0].shininess, 14)
        meshes = build_character(DETECTIVE, DETECTIVE_WARDROBE,
                                 compose("neutral"))
        names = [m.name for m in meshes]
        self.assertGreaterEqual(names.count("hair-lock"), 23)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)


class CrownV12(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_crown_crest_broader_lower_quiff_reduced(self):
        hm = _hair_mesh(DETECTIVE)
        hv, hc = hm.verts, hm.colors
        bins = np.linspace(-0.75, 0.75, 31)
        tops = []
        for i in range(30):
            m = (hv[:, 0] >= bins[i]) & (hv[:, 0] < bins[i + 1])
            tops.append(hv[m, 1].max() if m.any() else np.nan)
        tops = np.array(tops)
        centres = (bins[:-1] + bins[1:]) / 2
        left = np.nanmean(tops[(centres >= -0.45)
                               & (centres < -0.15)])
        right = np.nanmean(tops[(centres >= 0.15)
                                & (centres < 0.45)])
        # v10 symmetric dome: right-left -0.0002
        # v11 crest: +0.0179 (R 1.1122 L 1.0943), quiff-like
        # v12: +0.0118 (R 1.1123 L 1.1005) -- asymmetry kept,
        # fall side raised so the top is a broad swept mass
        self.assertGreater(float(right - left), 0.008)
        self.assertLess(float(right - left), 0.014)
        # crown height kept (v11 ymax 1.1937; v12 1.1913),
        # apex still closed, silhouette smoother
        # (2nd-diff v11 0.0158 -> v12 0.0148)
        self.assertGreater(float(hv[:, 1].max()), 1.188)
        apex = hv[:128]
        self.assertLess(float(np.hypot(
            apex[:, 0], apex[:, 2] + 0.06).max()), 0.03)
        self.assertLess(
            float(np.nanmean(np.abs(np.diff(tops, 2)))), 0.0155)
        # colour striping / hairline irregularity unchanged
        # (v11 row16 std 6.31 hf 2.69 edge std 0.0669;
        #  v12 6.34 / 2.69 / 0.0669)
        lum = hc.mean(axis=1)
        row = lum[16 * 128:17 * 128]
        self.assertLess(float(row.std()), 7.0)
        self.assertLess(float(np.abs(np.diff(row)).mean()), 3.1)
        edge = hv[-128:]
        front = edge[edge[:, 2] > 0.45]
        self.assertGreater(float(front[:, 1].std()), 0.064)


class EarV12(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_ear_tuck_rebalanced_between_v10_and_v11(self):
        ears = _ear_meshes(DETECTIVE, 1)
        by = {m.name: m for m in ears}
        for m in ears:
            self.assertTrue(m.double_sided, m.name)
            self.assertTrue(np.isfinite(m.verts).all(), m.name)
        allv = np.vstack([m.verts for m in ears])
        w, *_ = _profile_at(np.array([-0.05]), DETECTIVE)
        proud = float(allv[:, 0].max() - w[0])
        # v10 0.1202 proud (stuck out), v11 0.0859 (over-
        # tucked), v12 0.0976 -- between, nearer the middle
        self.assertGreater(proud, 0.092)
        self.assertLess(proud, 0.105)
        self.assertGreater(float(allv[:, 0].max()
                                 - allv[:, 0].min()), 0.165)
        # shell length/value zones kept (v11 y-ext 0.356,
        # colstd 18.04; v12 same)
        shell = by["ear"]
        self.assertGreater(float(shell.verts[:, 1].max()
                                 - shell.verts[:, 1].min()), 0.35)
        self.assertGreater(
            float(shell.colors.mean(axis=1).std()), 10.0)
        # inner anatomy relationships preserved through the
        # reseat: antihelix gap v11 0.0200 -> v12 0.0201,
        # helix-concha depth 0.0694 -> 0.0695
        anti = by["ear-antihelix"]
        self.assertGreater(float(anti.verts[:, 1].max()
                                 - anti.verts[:, 1].min()), 0.22)
        gap = (by["ear-helix"].verts[:, 0].max()
               - anti.verts[:, 0].max())
        self.assertGreater(gap, 0.008)
        self.assertLess(gap, 0.030)
        self.assertGreater(float(anti.colors.mean()), 130)
        depth = (by["ear-helix"].verts[:, 0].max()
                 - by["ear-concha"].verts[:, 0].max())
        self.assertGreater(depth, 0.065)
        self.assertLess(depth, 0.075)
        # tragus point kept (v11 back/front 0.0498/0.0931)
        trag = by["ear-tragus"].verts
        z0, z1 = trag[:, 2].min(), trag[:, 2].max()
        back = trag[trag[:, 2] < z0 + (z1 - z0) / 3]
        fwd = trag[trag[:, 2] > z1 - (z1 - z0) / 3]
        self.assertLess(
            float(back[:, 1].max() - back[:, 1].min()),
            0.7 * float(fwd[:, 1].max() - fwd[:, 1].min()))
        self.assertGreater(float(z1 - z0), 0.058)
        self.assertIn("ear-crus-helix", by)


class InvariantsV12(unittest.TestCase):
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
