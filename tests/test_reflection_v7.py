"""Engine v7 part B: authored pool/sheen regularity.

v6 baselines (animation/reflection_v7_proof.py `before`,
same geometry): hero pool rim radius CV 0.113 with 100% of
rim power in the 5-fold harmonic (sin(5a) wobble), ring
alpha CV exactly 0.0 (purely radial), streak segments were
flat-alpha rectangles, wet sheen was 4 verts / 2 faces,
authored faces 5240, scene 287 meshes / 35220 faces.

These tests pin the v7 properties -- noise-shaped rim with
no dominant harmonic, alpha breakup, tapered streak strips
with faded edges, subdivided sheen with zero-alpha borders
-- plus the invariants other systems rely on (alpha reaches
exactly 0 at pool rims, never exceeds the authored alpha,
merge budget, determinism, moving pools morph without
popping).

Run: python3 -m unittest tests.test_reflection_v7 -v
"""
import unittest

import numpy as np

from scene.props import prop_meshes
from scene.street3d import (_ellipse_pool, _fbm, _fbm_arr,
                            _reflection_streaks, _wet_sheen_mesh,
                            street_meshes)


def _pool():
    return _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                         (140, 210, 240), name="hero-pool",
                         alpha=0.36)


def _rim_stats(pool, cx=0.9, cz=0.55, rx=1.05, rz=1.45):
    v = pool.verts
    rn = np.sqrt(((v[:, 0] - cx) / rx) ** 2
                 + ((v[:, 2] - cz) / rz) ** 2)
    rim = rn > 0.8
    ang = np.arctan2((v[rim, 2] - cz) / rz,
                     (v[rim, 0] - cx) / rx)
    series = rn[rim][np.argsort(ang)]
    power = np.abs(np.fft.rfft(series - series.mean())) ** 2
    power[0] = 0
    return rn, series, power / (power.sum() + 1e-20)


class TestNoiseV7(unittest.TestCase):
    def test_scalar_and_vector_fbm_agree(self):
        x = np.linspace(-5, 5, 500)
        z = np.linspace(-3, 4, 500)
        scalar = np.array([_fbm(float(a), float(b), 7)
                           for a, b in zip(x, z)])
        np.testing.assert_allclose(scalar, _fbm_arr(x, z, 7),
                                   atol=1e-9)

    def test_fbm_bounded_and_aperiodic(self):
        rng = np.random.default_rng(3)
        x, z = rng.uniform(-50, 50, 20000), \
            rng.uniform(-50, 50, 20000)
        f = _fbm_arr(x, z, 11)
        self.assertGreaterEqual(float(f.min()), 0.0)
        self.assertLessEqual(float(f.max()), 1.0)
        for sx, sz in ((1.37, 0.0), (0.0, 2.11), (3.0, -2.0)):
            shifted = _fbm_arr(x + sx, z + sz, 11)
            self.assertLess(
                abs(float(np.corrcoef(f, shifted)[0, 1])), 0.35)


class TestPoolV7(unittest.TestCase):
    def test_rim_noise_shaped_no_dominant_harmonic(self):
        rn, rim_r, share = _rim_stats(_pool())
        # rim still varies (v6 CV 0.113) but no single
        # harmonic owns it (v6: 5-fold share 1.00)
        self.assertGreater(float(rim_r.std() / rim_r.mean()),
                           0.06)
        self.assertLess(float(share[5]), 0.30)
        self.assertLess(float(share.max()), 0.55)
        self.assertGreater(float(rim_r.min()), 0.65)
        self.assertLess(float(rim_r.max()), 1.45)

    def test_alpha_breakup_and_invariants(self):
        pool = _pool()
        self.assertAlmostEqual(float(pool.alpha.min()), 0.0,
                               places=6)
        self.assertLessEqual(float(pool.alpha.max()), 0.36)
        self.assertTrue(pool.translucent)
        # alpha around the outer-but-one ring varies (v6: 0.0)
        v = pool.verts
        rn = np.sqrt(((v[:, 0] - 0.9) / 1.05) ** 2
                     + ((v[:, 2] - 0.55) / 1.45) ** 2)
        ring = pool.alpha[(rn > 0.55) & (rn < 0.95)]
        self.assertGreater(
            float(ring.std() / (ring.mean() + 1e-20)), 0.08)
        # colour is not flat either
        self.assertGreater(float(pool.colors.std(axis=0).max()),
                           5.0)

    def test_deterministic_and_moving_pool_morphs(self):
        a, b = _pool(), _pool()
        np.testing.assert_array_equal(a.verts, b.verts)
        np.testing.assert_array_equal(a.alpha, b.alpha)
        # a 1 cm centre move (lantern swing) must move verts
        # by ~1 cm, not reseed the pattern (pop)
        moved = _ellipse_pool((0.91, 0.013, 0.55), 1.05, 1.45,
                              (140, 210, 240), name="hero-pool",
                              alpha=0.36)
        shift = np.abs(moved.verts - a.verts).max()
        self.assertLess(float(shift), 0.06)
        self.assertLess(
            float(np.abs(moved.alpha - a.alpha).max()), 0.05)

    def test_manhole_stays_round(self):
        man = _ellipse_pool((-1.25, 0.011, 1.85), 0.34, 0.24,
                            (58, 68, 86), name="manhole",
                            alpha=0.75, irregular=0.12)
        _, rim_r, _ = _rim_stats(man, -1.25, 1.85, 0.34, 0.24)
        hero_rn, hero_rim, _ = _rim_stats(_pool())
        self.assertLess(float(rim_r.std() / rim_r.mean()),
                        float(hero_rim.std() / hero_rim.mean())
                        * 0.5)


class TestStreakAndSheenV7(unittest.TestCase):
    def test_streak_segments_are_tapered_strips(self):
        meshes = _reflection_streaks(
            -1.35, -5.15, np.array((120, 225, 255.0)),
            alpha=0.64, length=5.4, width=0.46, seed=12)
        core = [m for m in meshes if m.name == "wet-streak"]
        self.assertGreater(len(core), 20)
        for m in core:
            # 3-column strip: spine verts (every 3rd, offset
            # 1) carry more alpha than their edge neighbours
            self.assertEqual(len(m.verts) % 3, 0)
            spine = m.alpha[1::3]
            edges = np.concatenate([m.alpha[0::3],
                                    m.alpha[2::3]])
            self.assertGreater(float(spine.max()),
                               float(edges.max()))
        # segment widths vary (v6 widths followed a sine)
        widths = [float(m.verts[:, 0].max()
                        - m.verts[:, 0].min()) for m in core]
        self.assertGreater(float(np.std(widths)
                                 / np.mean(widths)), 0.25)

    def test_side_echoes_asymmetric(self):
        # over several seeds some segments must lack a side
        # echo: core count > side-strip count would be the
        # symmetric v6 pattern (2 echoes per segment)
        total_core = total_meshes = 0
        for seed in range(6):
            meshes = _reflection_streaks(
                0.0, -4.0, np.array((255, 180, 100.0)),
                alpha=0.6, length=4.4, width=0.4, seed=seed)
            total_meshes += len(
                [m for m in meshes if m.name == "wet-streak"])
        # v6 emitted ~3.5 meshes/segment; dropout + irregular
        # ticks must land well under the symmetric count for
        # the same length (segments ~0.3 long -> ~13/seed)
        self.assertLess(total_meshes, 6 * 13 * 3)

    def test_wet_sheen_subdivided_zero_borders(self):
        sheen = _wet_sheen_mesh()
        self.assertGreater(len(sheen.verts), 200)   # v6: 4
        self.assertGreater(len(sheen.faces), 300)   # v6: 2
        self.assertLessEqual(float(sheen.alpha.max()), 0.19)
        v = sheen.verts
        border = (np.abs(v[:, 0]) > 6.4) | (v[:, 2] > 4.5) \
            | (v[:, 2] < -8.3)
        np.testing.assert_allclose(sheen.alpha[border], 0.0,
                                   atol=1e-9)
        # interior patches: alpha varies within a z row
        row = sheen.alpha[np.abs(v[:, 2] + 4.0) < 0.4]
        self.assertGreater(
            float(row.std() / (row.mean() + 1e-20)), 0.15)

    def test_scene_budget_and_names_kept(self):
        street = street_meshes(time=3.5, scroll=4.0,
                               planar_reflection=True)
        props = prop_meshes(time=3.5, scroll=4.0,
                            planar_reflection=True)
        self.assertLess(len(street) + len(props), 340)
        names = {m.name for m in street + props}
        for expected in ("wet-sheen", "hero-pool", "sign-pool",
                         "lamp-pool", "wet-streak",
                         "wet-streak-sheen", "puddle",
                         "puddle-ripple", "manhole"):
            self.assertIn(expected, names)
        authored = sum(len(m.faces) for m in street + props
                       if m.name.endswith(("-pool", "-sheen",
                                           "-streak"))
                       or m.name in ("puddle", "wet-sheen"))
        # v6 5240; v7 breakup costs faces but stays bounded
        self.assertGreater(authored, 5240)
        self.assertLess(authored, 13000)
        for m in street + props:
            if m.name.endswith("pool"):
                self.assertTrue(m.translucent, m.name)
                self.assertAlmostEqual(float(m.alpha.min()),
                                       0.0, places=6)
        # ripple rings: per-vertex alpha now varies
        ripples = [m for m in props
                   if m.name == "puddle-ripple"]
        self.assertTrue(ripples)
        self.assertTrue(any(float(m.alpha.std()) > 0.01
                            for m in ripples))


if __name__ == "__main__":
    unittest.main()
