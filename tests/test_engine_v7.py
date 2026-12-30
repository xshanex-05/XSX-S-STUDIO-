"""Engine v7 part A: shorter nose/chin, less-doll eyes,
lock-broken hair, flatter fist dorsal + knuckle planes."""
import unittest

import numpy as np

from character.body3d import _hand, _knuckle, _palm_loft
from character.hands import _FIST_KNUCKLE_PLANE
from character.head3d import (CHIN_Y, _EYE_CZ, _IRIS_R, _PUPIL_R,
                              _hair_locks, _hair_mesh,
                              _lid_edge_c, build_character,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE


class FaceV7(unittest.TestCase):
    def test_nose_chin_shorter(self):
        p = DETECTIVE
        tip_y = -0.10 - 0.245 * p.nose_length
        wing_y = tip_y - 0.072
        # v6: tip -0.311, wing -0.383, mouth -0.56, chin -0.96
        self.assertGreater(tip_y, -0.30)
        self.assertGreaterEqual(p.mouth_y, -0.54)
        self.assertGreaterEqual(CHIN_Y, -0.92)
        # thirds closer: wing->chin was 0.577 vs hairline->brow
        # 0.436 (gap 0.141); v7 lower 0.542 vs upper 0.416
        lower = wing_y - CHIN_Y
        upper = p.hairline - 0.184
        self.assertLess(lower, 0.55)
        self.assertLess(abs(lower - upper), 0.13)
        # mouth->chin was 0.40
        self.assertLess(p.mouth_y - CHIN_Y, 0.39)

    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_eyes_less_doll(self):
        # iris smaller, pupil/iris ratio down (v6 0.427)
        self.assertLessEqual(_IRIS_R, 0.38)
        self.assertLess(_PUPIL_R / _IRIS_R, 0.40)
        self.assertLess(_EYE_CZ, 0.455)      # seated deeper
        st = compose("neutral")
        up = _lid_edge_c(st, True)
        lo = _lid_edge_c(st, False)
        # both lids clip the iris: no full round iris framed
        self.assertLess(up, _IRIS_R)
        self.assertGreater(lo, -_IRIS_R)
        self.assertGreater(up - lo, 0.58)    # still open
        self.assertLess(up - lo, 0.68)
        # blink overlap invariant kept
        shut = compose("neutral", blink=1.0)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))

    def test_hair_less_cap(self):
        p = DETECTIVE
        hair = _hair_mesh(p)
        v = hair.verts
        # side hair reaches just above the ear (v6 side_h 0.30)
        side = v[(np.abs(v[:, 0]) > 0.60)
                 & (np.abs(v[:, 2]) < 0.30)]
        self.assertLess(side[:, 1].min(), 0.22)
        # separate locks exist and fringe tips vary in height
        locks = _hair_locks(p)
        self.assertGreaterEqual(len(locks), 7)
        tips = [lk.verts[-2, 1] for lk in locks[:7]]
        self.assertGreater(max(tips) - min(tips), 0.08)
        # locks wired into the character build
        meshes = build_character(p, DETECTIVE_WARDROBE,
                                 compose("neutral"))
        names = [m.name for m in meshes]
        self.assertGreaterEqual(names.count("hair-lock"), 7)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)


class HandsV7(unittest.TestCase):
    def _dorsal_ratio(self, grip):
        skin = np.array(DETECTIVE.skin, float)
        mesh = _palm_loft(np.zeros(3), np.array([0, 0, 1.0]),
                          np.array([1, 0, 0.0]),
                          np.array([0, 1, 0.0]), 1, skin, grip)
        v = mesh.verts
        mid = v[np.abs(v[:, 2]) < 0.03]
        centre = mid[np.abs(mid[:, 0]) < 0.02][:, 1].max()
        edge = mid[(np.abs(mid[:, 0]) >= 0.06)
                   & (np.abs(mid[:, 0]) < 0.08)][:, 1].max()
        return edge / centre, centre

    # SUPERSEDED 2026-12-30: hands v14/v15 redesign
    # (test_hands_v14/v15 docstrings), v15/v16 current gate.
    @unittest.expectedFailure
    def test_fist_dorsal_flatter(self):
        # v6 ellipse: edge/centre 0.0258/0.0360 = 0.72
        ratio, centre = self._dorsal_ratio(1.0)
        self.assertGreater(ratio, 0.80)
        # fist flatter than open hand
        open_ratio, _ = self._dorsal_ratio(0.05)
        self.assertGreater(ratio, open_ratio)

    def test_knuckle_plane(self):
        skin = np.array(DETECTIVE.skin, float)
        r = 0.02
        k = _knuckle(np.zeros(3), np.array([0, 0, 1.0]),
                     np.array([0, 1, 0.0]), r, skin)
        # max dorsal extent: v6 0.62r, v7 plane ~0.36r
        self.assertLess(k.verts[:, 1].max(), 0.42 * r)
        # a real facet: many verts near the max plane
        near = (k.verts[:, 1] > 0.85 * k.verts[:, 1].max())
        self.assertGreater(near.mean(), 0.08)
        # wider than tall, still finite
        ext = k.verts.max(axis=0) - k.verts.min(axis=0)
        self.assertGreater(ext[0], ext[1] * 1.6)
        self.assertTrue(np.isfinite(k.verts).all())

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
        self.assertLess(ph / pw, 0.45)   # v6 cap was 0.61


if __name__ == "__main__":
    unittest.main()
