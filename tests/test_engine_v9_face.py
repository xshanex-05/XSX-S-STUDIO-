"""Engine v9 part A: hair crown masses + apex closure, ear
de-targeting, nose twin tip domes, 2D hand soft metacarpal
planes / flattened PIP facets / de-egged palm silhouette.
v8 measured values in comments (v8 checkpoint extract)."""
import unittest

import numpy as np

from character.hands import POSES, _palm_outline, draw_hand
from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              _lid_edge_c, build_character,
                              build_head_mesh, compose)
from core.renderer import Canvas
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE


class FaceV9(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_nose_tip_twin_domes_not_point(self):
        p = DETECTIVE
        v = build_head_mesh(p).verts
        tip_y = -0.10 - 0.245 * p.nose_length
        sel = v[np.abs(v[:, 1] - tip_y) < 0.015]

        def z_at(x0):
            m = sel[np.abs(sel[:, 0] - x0) < 0.02]
            return float(m[:, 2].max())

        centre, tdp, flank = z_at(0.0), z_at(0.05), z_at(0.10)
        # v8: centre 0.853, TDP 0.829, flank 0.791 (diff 0.024)
        # v9: centre 0.845, TDP 0.830, flank 0.808 (diff 0.015)
        self.assertGreater(centre, 0.84)      # projection kept
        self.assertLess(centre - tdp, 0.018)  # domes carry it now
        self.assertGreater(flank, 0.80)       # lobule wider
        self.assertLess(centre - flank, 0.045)

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_hair_crown_masses_and_apex(self):
        p = DETECTIVE
        hm = _hair_mesh(p)
        hv, hc = hm.verts, hm.colors
        # apex closed: v8 top ring radius ~0.054 mean (scalp
        # ring poked through), v9 max radius ~0.011
        apex = hv[:128]
        self.assertLess(float(np.hypot(
            apex[:, 0], apex[:, 2] + 0.06).max()), 0.03)
        self.assertGreater(float(apex[:, 1].max()), 1.16)
        # crown colour striping down (broken sheen + halved
        # fine band): v8 row-16 luminance std 9.93, v9 8.26
        row = hc[16 * 128:17 * 128].mean(axis=1)
        self.assertLess(float(row.std()), 9.0)
        # front hairline irregularity kept (v8 std 0.072)
        edge = hv[-128:]
        front = edge[edge[:, 2] > 0.45]
        self.assertGreater(float(front[:, 1].std()), 0.066)
        # locks: v8 15 locks x 12 verts (3-col), v9 19 x 20
        # (5-col cross-section + 4 crown sweep locks)
        locks = _hair_locks(p)
        self.assertGreaterEqual(len(locks), 18)
        self.assertEqual(len(locks[0].verts), 20)
        tips = [lk.verts[-2, 1] for lk in locks]
        self.assertGreater(float(np.std(tips)), 0.07)
        self.assertGreater(max(tips) - min(tips), 0.28)
        meshes = build_character(p, DETECTIVE_WARDROBE,
                                 compose("neutral"))
        names = [m.name for m in meshes]
        self.assertGreaterEqual(names.count("hair-lock"), 18)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)

    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_ear_de_targeted(self):
        ears = _ear_meshes(DETECTIVE, 1)
        by = {m.name: m for m in ears}
        groove = by["ear-helix-groove"]
        helix = by["ear-helix"]
        # groove is scapha-only now: v8 z-extent 0.196 (full
        # concentric ring), v9 ~0.104; and lighter (58.7 -> 78.3)
        self.assertLess(float(groove.verts[:, 2].max()
                              - groove.verts[:, 2].min()), 0.14)
        self.assertGreater(float(groove.colors.mean()), 70)
        # concha off-centre forward: v8 centroid z -0.054,
        # v9 -0.039; canal shadow shrunk (y-ext 0.165 -> 0.113)
        self.assertGreater(float(by["ear-concha"].verts[:, 2]
                                 .mean()), -0.045)
        inner = by["inner-ear"].verts
        self.assertLess(float(inner[:, 1].max()
                              - inner[:, 1].min()), 0.13)
        self.assertGreater(float(by["inner-ear"].colors.mean()),
                           70)
        # crura unequal (v8 same length): upper longer in y
        up = by["ear-crus-upper"].verts
        lo = by["ear-crus-lower"].verts
        self.assertGreater(float(up[:, 1].max() - up[:, 1].min()),
                           float(lo[:, 1].max() - lo[:, 1].min()))
        # v8 depth invariant kept: helix proud of concha floor
        depth = (helix.verts[:, 0].max()
                 - by["ear-concha"].verts[:, 0].max())
        self.assertGreater(depth, 0.065)
        allv = np.vstack([m.verts for m in ears])
        self.assertGreater(allv[:, 0].max()
                           - allv[:, 0].min(), 0.165)

    def test_blink_and_mouth_invariants_kept(self):
        st = compose("neutral")
        shut = compose("neutral", blink=1.0)
        self.assertGreater(_lid_edge_c(st, True)
                           - _lid_edge_c(st, False), 0.58)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))
        # mouth/viseme meshes still build finite
        for vis in ("rest", "MBP", "A", "O", "U"):
            meshes = build_character(
                DETECTIVE, DETECTIVE_WARDROBE,
                compose("neutral", vis))
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                (vis, m.name))


class HandsV9(unittest.TestCase):
    def _widths(self, pose):
        o = np.array(_palm_outline(POSES[pose], 1))
        out = []
        for vv in (0.05, 0.25, 0.45, 0.65, 0.85):
            m = o[np.abs(o[:, 1] - vv) < 0.08]
            out.append(float(m[:, 0].max() - m[:, 0].min()))
        return out

    def test_palm_silhouette_de_egged(self):
        # v8 open widths 0.736/0.832/0.849/0.846/0.800
        # (wrist/mid 0.867, distal/mid 0.942: an egg)
        # v9 open 0.697/0.809/0.837/0.837/0.799 (0.833 / 0.955)
        w = self._widths("open")
        self.assertLess(w[0] / w[2], 0.85)
        self.assertGreater(w[4] / w[2], 0.945)
        self.assertLess(abs(w[2] - w[3]), 0.01)  # straight sides
        wf = self._widths("fist")
        self.assertLess(wf[0] / wf[2], 0.87)     # v8 0.892

    def test_dorsal_metacarpal_stripes_softened(self):
        # pixel metric on the proof framing: high-frequency
        # energy of the palm column-luminance profile.
        # v8 open hf 1.469, v9 0.865; v8 relaxed 1.584, v9 1.081
        for pose, limit in (("open", 1.05), ("relaxed", 1.25)):
            c = Canvas(560, 640, ss=2, bg=(13, 18, 30, 255))
            draw_hand(c, (280, 470), 175, rotation=3, pose=pose,
                      view="back")
            img = np.asarray(c.finish().convert("RGB"),
                             float).mean(axis=2)
            col = img[300:470, 190:380].mean(axis=0)
            hf = float(np.abs(np.diff(col, 2)).mean())
            self.assertLess(hf, limit, (pose, hf))

    def test_all_poses_build(self):
        for pose in POSES:
            for view in ("back", "palm"):
                c = Canvas(330, 420, ss=1, bg=(13, 18, 30, 255))
                draw_hand(c, (165, 300), 112, rotation=3,
                          pose=pose, view=view)
                img = np.asarray(c.finish())
                self.assertTrue(np.isfinite(img).all(),
                                (pose, view))


if __name__ == "__main__":
    unittest.main()
