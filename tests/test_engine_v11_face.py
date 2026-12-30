"""Engine v11 FACE: soft wrapped hair locks, asymmetric crown
crest, seated ear (proud antihelix, pointed tragus), narrower
nose lobule with a clear TDP margin.
v10 measured values in comments (captured on the untouched v10
tree before head3d.py was edited; see v11_face_proof metrics).
"""
import unittest

import numpy as np

from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              _lid_edge_c, _profile_at,
                              build_character, build_head_mesh,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE


class NoseV11(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_tdp_margin_and_narrower_lobule(self):
        p = DETECTIVE
        v = build_head_mesh(p).verts
        tip_y = -0.10 - 0.245 * p.nose_length
        sel = v[np.abs(v[:, 1] - tip_y) < 0.015]

        def z_at(x0):
            m = sel[np.abs(sel[:, 0] - x0) < 0.02]
            return float(m[:, 2].max())

        centre, tdp, flank = z_at(0.0), z_at(0.05), z_at(0.10)
        # v10: centre 0.8475, TDP 0.8482, flank 0.8291
        #     (centre-TDP -0.0007: margin a coin flip)
        # v11: centre 0.8466, TDP 0.8538, flank 0.8281
        #     (centre-TDP -0.0072: domes clearly carry it,
        #      centre projection kept, flank not swollen)
        self.assertGreater(centre, 0.84)
        self.assertLess(centre - tdp, -0.004)
        self.assertGreater(flank, 0.82)
        self.assertLess(centre - flank, 0.030)
        # lobule near-peak width (z within 0.02 of the TDP):
        # v10 0.1744 (bulbous plateau), v11 0.1317
        lob = v[np.abs(v[:, 1] - tip_y) < 0.04]
        lob = lob[lob[:, 2] > tdp - 0.02]
        self.assertLess(float(lob[:, 0].max() - lob[:, 0].min()),
                        0.145)
        # most-forward tip-band vertex still on a dome
        # (v10 x -0.0483 z 0.8500; v11 x -0.0483 z 0.8558)
        band = v[(np.abs(v[:, 1] - tip_y) < 0.06)
                 & (np.abs(v[:, 0]) < 0.16)]
        top = band[int(np.argmax(band[:, 2]))]
        self.assertGreater(abs(float(top[0])), 0.03)
        self.assertGreater(float(top[2]), 0.852)


class HairV11(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_crown_crest_breaks_dome_symmetry(self):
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
        # v10: R 1.1287 L 1.1289 (right-left -0.0002, peak
        # x 0.0000: symmetric dome front-on)
        # v11: R 1.1122 L 1.0943 (right-left +0.0179, peak
        # x +0.0195: crest over the parting side)
        self.assertGreater(float(right - left), 0.012)
        peak = hv[int(np.argmax(hv[:, 1]))]
        self.assertGreater(float(peak[0]), 0.008)
        # crown height kept, apex still closed
        # (v10 ymax 1.1994; v11 1.1937)
        self.assertGreater(float(hv[:, 1].max()), 1.19)
        apex = hv[:128]
        self.assertLess(float(np.hypot(
            apex[:, 0], apex[:, 2] + 0.06).max()), 0.03)
        # colour striping / hairline irregularity unchanged
        # (v10 row16 std 6.33 hf 2.68 edge std 0.0669;
        #  v11 6.31 / 2.69 / 0.0669)
        lum = hc.mean(axis=1)
        row = lum[16 * 128:17 * 128]
        self.assertLess(float(row.std()), 7.0)
        self.assertLess(float(np.abs(np.diff(row)).mean()), 3.1)
        edge = hv[-128:]
        front = edge[edge[:, 2] > 0.45]
        self.assertGreater(float(front[:, 1].std()), 0.064)

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_locks_soft_not_shards(self):
        locks = _hair_locks(DETECTIVE)
        self.assertGreaterEqual(len(locks), 23)
        self.assertEqual(len(locks[0].verts), 20)
        ratios, contrasts, maxw, bends = [], [], [], []
        discs, colsteps, tip_arcs = [], [], []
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
            for r in range(len(vv)):
                slopes = np.diff(vv[r, :, 2]) / np.maximum(
                    np.abs(np.diff(vv[r, :, 0])), 1e-6)
                discs.append(float(np.abs(np.diff(slopes)).mean()))
                colsteps.append(
                    float(np.abs(np.diff(cc[r])).max()))
            tip_arcs.append(float(
                0.5 * (vv[-1, 0, 1] + vv[-1, -1, 1])
                - vv[-1, 2, 1]))
        # v10: max width 0.0848, tip/max 0.264, ridge/edge
        # 1.229, bend 19.6, slope-disc 0.849, colstep 3.16,
        # tip-arc 0.0003 (straight cut tip), spec 0.16/36
        # v11: 0.0852 / 0.294 / 1.099 / 19.4 / 0.383 / 1.58 /
        # 0.0357 (arced tip) / spec 0.09/16
        self.assertGreater(float(np.mean(maxw)), 0.078)
        self.assertGreater(float(np.mean(ratios)), 0.20)
        self.assertLess(float(np.mean(contrasts)), 1.18)
        self.assertGreater(float(np.mean(bends)), 16.0)
        self.assertLess(float(np.mean(discs)), 0.55)
        self.assertLess(float(np.mean(colsteps)), 2.2)
        self.assertGreater(float(np.mean(tip_arcs)), 0.025)
        self.assertLess(locks[0].specular, 0.12)
        self.assertLess(locks[0].shininess, 24)
        meshes = build_character(DETECTIVE, DETECTIVE_WARDROBE,
                                 compose("neutral"))
        names = [m.name for m in meshes]
        self.assertGreaterEqual(names.count("hair-lock"), 23)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)


class EarV11(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_ear_seated_antihelix_proud_tragus_pointed(self):
        ears = _ear_meshes(DETECTIVE, 1)
        by = {m.name: m for m in ears}
        for m in ears:
            self.assertTrue(m.double_sided, m.name)
            self.assertTrue(np.isfinite(m.verts).all(), m.name)
        allv = np.vstack([m.verts for m in ears])
        w, *_ = _profile_at(np.array([-0.05]), DETECTIVE)
        # seated closer: v10 all-xmax 0.7894, 0.1202 proud of
        # profile width; v11 0.7551 / 0.0859
        self.assertLess(float(allv[:, 0].max() - w[0]), 0.10)
        self.assertGreater(float(allv[:, 0].max()
                                 - allv[:, 0].min()), 0.165)
        # shell length/value zones kept (v10 y-ext 0.356,
        # colstd 18.04; v11 same)
        shell = by["ear"]
        self.assertGreater(float(shell.verts[:, 1].max()
                                 - shell.verts[:, 1].min()), 0.35)
        self.assertGreater(
            float(shell.colors.mean(axis=1).std()), 10.0)
        # antihelix reads now: v10 y-ext 0.206, xmax 0.7497
        # (0.0397 under helix), colmean 123.1
        # v11 y-ext 0.230, xmax 0.7335 (0.0200 under helix
        # 0.7535), colmean 135.6 -- proud fold, still below rim
        anti = by["ear-antihelix"]
        self.assertGreater(float(anti.verts[:, 1].max()
                                 - anti.verts[:, 1].min()), 0.22)
        gap = (by["ear-helix"].verts[:, 0].max()
               - anti.verts[:, 0].max())
        self.assertGreater(gap, 0.008)
        self.assertLess(gap, 0.030)
        self.assertGreater(float(anti.colors.mean()), 130)
        # tragus pointed, not an oval disc: back-third /
        # front-third height v10 0.0974/0.0974, v11
        # 0.0498/0.0931; z-ext 0.048 -> 0.064 (tip over canal)
        trag = by["ear-tragus"].verts
        z0, z1 = trag[:, 2].min(), trag[:, 2].max()
        back = trag[trag[:, 2] < z0 + (z1 - z0) / 3]
        fwd = trag[trag[:, 2] > z1 - (z1 - z0) / 3]
        self.assertLess(
            float(back[:, 1].max() - back[:, 1].min()),
            0.7 * float(fwd[:, 1].max() - fwd[:, 1].min()))
        self.assertGreater(float(z1 - z0), 0.058)
        # depth invariant kept by recessing the cup floor
        # (v10 helix-concha 0.0679; v11 0.0694)
        depth = (by["ear-helix"].verts[:, 0].max()
                 - by["ear-concha"].verts[:, 0].max())
        self.assertGreater(depth, 0.065)
        # de-ringed values kept (v10 groove colmean 97.9,
        # concha 82.0, inner-ear 92.4; v11 same)
        self.assertGreater(
            float(by["ear-helix-groove"].colors.mean()), 90)
        self.assertGreater(float(by["ear-concha"].colors.mean()),
                           76)
        self.assertGreater(float(by["inner-ear"].colors.mean()),
                           86)
        self.assertIn("ear-crus-helix", by)


class InvariantsV11(unittest.TestCase):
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
