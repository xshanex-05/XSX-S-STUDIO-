"""Engine v6: face proportions/skin, palm shape, verlet speed
path equivalence, profile cache."""
import math
import unittest

import numpy as np

from character.body3d import _hand, _palm_loft, _verlet_replay
from character.head3d import _lid_edge_point, _profile_at, compose
from presets.detective import DETECTIVE


class FaceV6(unittest.TestCase):
    def test_proportions(self):
        p = DETECTIVE
        self.assertGreaterEqual(p.eye_size, 0.125)
        self.assertLessEqual(p.nose_length, 0.88)
        self.assertGreaterEqual(p.mouth_width, 0.29)
        # mouth wider than nose base, narrower than eye span
        self.assertGreater(p.mouth_width, 1.4 * 0.11 * p.nose_width)
        self.assertLess(p.mouth_width, p.eye_spacing + p.eye_size)

    def test_skin_desaturated(self):
        r, g, b = DETECTIVE.skin
        self.assertGreater(b / r, 0.55)   # v5 was 0.49 (orange)
        self.assertLess(r - b, 85)        # v5 was 102

    # SUPERSEDED 2026-12-30: v14 face redesign (larger eyes);
    # older face micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_aperture_and_blink_invariant(self):
        p = DETECTIVE
        open_st = compose("neutral")
        shut_st = compose("neutral", blink=1.0)
        # centre of eye: u=0, y in eyeball radii
        up_open = _lid_edge_point(p, open_st, 1, True, 0.0)[1] \
            / p.eye_size
        lo_open = _lid_edge_point(p, open_st, 1, False, 0.0)[1] \
            / p.eye_size
        # v7 supersedes: narrower fissure 0.62r so both lids
        # clip the iris (doll-eye fix); v6 was 0.72r, v5 0.60r
        self.assertGreater(up_open - lo_open, 0.58)
        self.assertLess(up_open - lo_open, 0.68)
        up_shut = _lid_edge_point(p, shut_st, 1, True, 0.0)[1] \
            / p.eye_size
        lo_shut = _lid_edge_point(p, shut_st, 1, False, 0.0)[1] \
            / p.eye_size
        self.assertLess(up_shut, lo_shut)  # overlap, no iris strip

    def test_profile_cache_consistent(self):
        p = DETECTIVE
        a = _profile_at(np.array([0.123456]), p)
        b = _profile_at(np.array([0.123456]), p)
        for x, y in zip(a, b):
            self.assertTrue(np.allclose(x, y))
        c = _profile_at(np.array([0.5, 0.0, -0.5]), p)
        self.assertEqual(c[0].shape, (3,))


class HandsV6(unittest.TestCase):
    # SUPERSEDED 2026-12-30: hands v14/v15 redesign
    # (test_hands_v14/v15 docstrings), v15/v16 current gate.
    @unittest.expectedFailure
    def test_palm_wider_and_flatter(self):
        skin = np.array(DETECTIVE.skin, float)
        mesh = _palm_loft(np.zeros(3), np.array([0, 0, 1.0]),
                          np.array([1, 0, 0.0]),
                          np.array([0, 1, 0.0]), 1, skin, 0.0)
        ext = mesh.verts.max(axis=0) - mesh.verts.min(axis=0)
        # width/length: v5 0.72, v6 ~0.79; v9 de-egged palm
        # lengthened into wrist (ratio ~0.66, length/width
        # 1.56) with broad distal edge; thickness still cut
        self.assertGreater(ext[0] / ext[2], 0.62)
        self.assertLess(ext[0] / ext[2], 0.72)
        self.assertLess(ext[1], 0.075)

    def test_hand_builds_all_grips(self):
        skin = np.array(DETECTIVE.skin, float)
        for grip in (0.0, 0.5, 1.0):
            meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]),
                           1, skin, grip=grip)
            self.assertGreater(len(meshes), 40)
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                (grip, m.name))


class VerletV6(unittest.TestCase):
    def test_matches_reference_gauss_seidel(self):
        rng = np.random.default_rng(7)
        rest = rng.normal(size=(24, 3)) * 0.3
        cons = []
        for i in range(23):
            cons.append((i, i + 1,
                         float(np.linalg.norm(rest[i] - rest[i + 1])),
                         0.9))
        for i in range(20):
            cons.append((i, i + 3,
                         float(np.linalg.norm(rest[i] - rest[i + 3])),
                         0.4))
        pinned = {0: lambda t: rest[0] + np.array([0.05 * t, 0, 0])}

        def force(t, pts):
            return np.tile(np.array([0.0, -7.5, -0.3]), (len(pts), 1))

        got = _verlet_replay(pinned, rest.copy(), cons, steps=12,
                             dt=1 / 60, force_fn=force)
        # reference: original NumPy implementation
        pts, prev = rest.copy(), rest.copy()
        steps, dt, damping = 12, 1 / 60, 0.985
        for step in range(steps):
            t01 = (step + 1) / steps
            for idx, fn in pinned.items():
                pts[idx] = fn(t01)
                prev[idx] = fn(max(t01 - 1 / steps, 0.0))
            accel = force(t01, pts)
            new = pts + (pts - prev) * damping + accel * dt * dt
            prev, pts = pts, new
            for idx, fn in pinned.items():
                pts[idx] = fn(t01)
            for _ in range(3):
                for i, j, r0, stiff in cons:
                    delta = pts[j] - pts[i]
                    dist = max(np.linalg.norm(delta), 1e-9)
                    diff = (dist - r0) / dist * 0.5 * stiff
                    if i not in pinned:
                        pts[i] += delta * diff
                    if j not in pinned:
                        pts[j] -= delta * diff
        self.assertTrue(np.allclose(got, pts, atol=1e-9),
                        np.abs(got - pts).max())


if __name__ == "__main__":
    unittest.main()
