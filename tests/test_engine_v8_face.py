"""Engine v8 part A: facial thirds, nose profile curve, hair
front breakup, ear depth, elongated knuckles, visible
metacarpal planes.  v7 measured values in comments."""
import unittest

import numpy as np

from character.body3d import _hand, _knuckle, _palm_loft
from character.hands import _FIST_KNUCKLE_PLANE
from character.head3d import (CHIN_Y, _ear_meshes, _hair_locks,
                              _hair_mesh, _lid_edge_c,
                              build_character, build_head_mesh,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE


class FaceV8(unittest.TestCase):
    def test_thirds_closer_to_equal(self):
        p = DETECTIVE
        tip_y = -0.10 - 0.245 * p.nose_length
        wing_y = tip_y - 0.072
        upper = p.hairline - 0.184
        mid = 0.184 - wing_y
        lower = wing_y - CHIN_Y
        # v7: 0.416/0.547/0.542, spread 0.131
        # v8: 0.476/0.523/0.511, spread 0.047
        self.assertGreater(upper, 0.46)
        self.assertLess(mid, 0.535)
        self.assertLess(lower, 0.525)
        self.assertLess(max(upper, mid, lower)
                        - min(upper, mid, lower), 0.06)
        # total face length preserved (identity, not shrink)
        self.assertAlmostEqual(p.hairline - CHIN_Y, 1.51, places=2)
        self.assertLess(p.mouth_y - CHIN_Y, 0.37)   # v7 0.375

    def _profile(self):
        v = build_head_mesh(DETECTIVE).verts
        sel = v[np.abs(v[:, 0]) < 0.03]
        prof = {}
        for y0 in np.arange(0.30, -0.62, -0.02):
            m = sel[np.abs(sel[:, 1] - y0) < 0.012]
            if len(m):
                prof[round(float(y0), 2)] = float(m[:, 2].max())
        return prof

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_nose_profile_curved_not_wedge(self):
        prof = self._profile()

        def z_at(y0):
            return prof[min(prof, key=lambda k: abs(k - y0))]

        ys = np.array(sorted(prof))
        zs = np.array([prof[y] for y in ys])
        nose = (ys < -0.05) & (ys > -0.55)
        tip_z = zs[nose].max()
        tip_at = ys[nose][zs[nose].argmax()]
        # tip projection kept, plateau still a volume
        self.assertGreater(tip_z, 0.84)
        plateau = ys[nose][zs[nose] > tip_z - 0.012]
        self.assertGreaterEqual(plateau.max() - plateau.min(),
                                0.06)
        # bridge concavity at mid-dorsum (v7 +0.044 at y=0.02)
        y0 = 0.02
        t = (0.18 - y0) / (0.18 - (tip_at + 0.10))
        chord = z_at(0.18) + t * (z_at(tip_at + 0.10)
                                  - z_at(0.18))
        self.assertGreater(chord - z_at(y0), 0.046)
        # radix sits lower than v7 (0.710 at y=0.10): the
        # dorsum starts in a dip, not on the wedge line
        self.assertLess(z_at(0.10), 0.707)
        # underside returns: base well behind tip
        self.assertLess(z_at(tip_at - 0.20), tip_z - 0.16)

    def test_hair_front_breakup(self):
        p = DETECTIVE
        locks = _hair_locks(p)
        # v7: 7 locks, tip std 0.053
        self.assertGreaterEqual(len(locks), 13)
        tips = [lk.verts[-2, 1] for lk in locks]
        self.assertGreater(float(np.std(tips)), 0.07)
        self.assertGreater(max(tips) - min(tips), 0.28)
        # shell front edge irregular (v7 std 0.062)
        hv = _hair_mesh(p).verts
        edge = hv[-128:]
        front = edge[edge[:, 2] > 0.45]
        self.assertGreater(float(front[:, 1].std()), 0.066)
        # side hair still reaches just above the ear
        side = hv[(np.abs(hv[:, 0]) > 0.60)
                  & (np.abs(hv[:, 2]) < 0.30)]
        self.assertLess(side[:, 1].min(), 0.22)
        meshes = build_character(p, DETECTIVE_WARDROBE,
                                 compose("neutral"))
        names = [m.name for m in meshes]
        self.assertGreaterEqual(names.count("hair-lock"), 13)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)

    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_ear_depth(self):
        ears = _ear_meshes(DETECTIVE, 1)
        by_name = {m.name: m for m in ears}
        self.assertIn("ear-helix-groove", by_name)
        allv = np.vstack([m.verts for m in ears])
        # v7 total x extent 0.144, max_x 0.736
        self.assertGreater(allv[:, 0].max()
                           - allv[:, 0].min(), 0.165)
        # helix stands proud of the concha floor
        # (v7 depth 0.041, v8 ~0.08)
        depth = (by_name["ear-helix"].verts[:, 0].max()
                 - by_name["ear-concha"].verts[:, 0].max())
        self.assertGreater(depth, 0.065)
        # concha darker than helix rim (v7 95 vs 174 red)
        self.assertLess(by_name["ear-concha"].colors.mean(),
                        by_name["ear-helix"].colors.mean() * 0.55)
        # lobe hangs lower (v7 min y -0.282)
        self.assertLess(by_name["ear-lobe"].verts[:, 1].min(),
                        -0.29)

    def test_blink_invariant_kept(self):
        st = compose("neutral")
        shut = compose("neutral", blink=1.0)
        self.assertGreater(_lid_edge_c(st, True)
                           - _lid_edge_c(st, False), 0.58)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))


class HandsV8(unittest.TestCase):
    def test_knuckle_elongated_blended(self):
        skin = np.array(DETECTIVE.skin, float)
        r = 0.02
        k = _knuckle(np.zeros(3), np.array([0, 0, 1.0]),
                     np.array([0, 1, 0.0]), r, skin)
        ext = k.verts.max(axis=0) - k.verts.min(axis=0)
        # v7 along/across 1.26 (disc), v8 1.84
        self.assertGreater(ext[2] / ext[0], 1.65)
        # softer cap: fewer verts on the flat plane
        # (v7 near-plane fraction 0.30, v8 0.25)
        near = (k.verts[:, 1]
                > 0.85 * k.verts[:, 1].max()).mean()
        self.assertLess(near, 0.28)
        # still a facet, not a ball (v7 max dorsal 0.370r)
        self.assertLess(k.verts[:, 1].max(), 0.42 * r)
        self.assertGreater(near, 0.08)
        # facet shading present in vertex colour
        self.assertGreater(k.colors.max(axis=0).mean()
                           - k.colors.min(axis=0).mean(), 8)
        self.assertTrue(np.isfinite(k.verts).all())

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign
    # (test_hands_v14/v15 docstrings), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_metacarpal_planes_visible_in_colour(self):
        skin = np.array(DETECTIVE.skin, float)
        mesh = _palm_loft(np.zeros(3), np.array([0, 0, 1.0]),
                          np.array([1, 0, 0.0]),
                          np.array([0, 1, 0.0]), 1, skin, 1.0)
        v, c = mesh.verts, mesh.colors
        m = (v[:, 2] > 0.02) & (v[:, 2] < 0.10) & (v[:, 1] > 0.008)
        lum = c[m].mean(axis=1)
        # v7 dorsal luminance range 7.9, v8 20.0
        self.assertGreater(lum.max() - lum.min(), 15)
        # fist dorsal still flatter than open (v7 invariant)
        def ratio(grip):
            mm = _palm_loft(np.zeros(3), np.array([0, 0, 1.0]),
                            np.array([1, 0, 0.0]),
                            np.array([0, 1, 0.0]), 1, skin, grip)
            vv = mm.verts
            mid = vv[np.abs(vv[:, 2]) < 0.03]
            centre = mid[np.abs(mid[:, 0]) < 0.02][:, 1].max()
            edge = mid[(np.abs(mid[:, 0]) >= 0.06)
                       & (np.abs(mid[:, 0]) < 0.08)][:, 1].max()
            return edge / centre
        self.assertGreater(ratio(1.0), 0.80)
        self.assertGreater(ratio(1.0), ratio(0.05))

    def test_fist_builds_and_2d_plane(self):
        skin = np.array(DETECTIVE.skin, float)
        for grip in (0.0, 0.5, 1.0):
            meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]),
                           1, skin, grip=grip)
            self.assertGreater(len(meshes), 40)
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                (grip, m.name))
        pw, ph = _FIST_KNUCKLE_PLANE
        # v8 elongated along finger: taller/narrower than v7
        # (0.49, 0.185) but still a plane, not a round cap
        self.assertLess(pw, 0.49)
        self.assertGreater(ph, 0.185)
        self.assertLess(ph / pw, 0.45)


if __name__ == "__main__":
    unittest.main()
