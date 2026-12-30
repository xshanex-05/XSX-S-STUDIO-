"""Engine v8 part B: reflection cost cut + wet gain.

v7 baselines (animation/reflection_v8_proof.py `before` on the
v7 checkpoint code, same camera/time/scroll): authored faces
11028, scene 41336 faces, hero pool 168 faces, wet sheen
252 verts / 442 faces, reflection on-vs-off street mean
|diff| 4.17 at full size and 4.17 at 390px phone width,
street luminance std 17.59 at phone width.
v8 measured: authored 8574, scene 38458, hero pool 120,
sheen 204/352, phone reflection diff 4.52, lum std 17.77.
Cost-only pixel diff (v8 geometry, v7 wet gain) is in
output/final/reflection-v8-metrics.json.

Run: python3 -m unittest tests.test_reflection_v8 -v
"""
import unittest

import numpy as np
from PIL import Image

from animation.reflection_v8_proof import render_frame
from rendering import grade
from scene.props import prop_meshes
from scene.street3d import (_AUTHORED_CACHE, _clear_authored_cache,
                            _ellipse_pool, _reflection_streaks,
                            _wet_sheen_mesh, street_meshes)


class TestAuthoredCostV8(unittest.TestCase):
    def test_face_budget_cut(self):
        street = street_meshes(time=3.5, scroll=4.0,
                               planar_reflection=True)
        props = prop_meshes(time=3.5, scroll=4.0,
                            planar_reflection=True)
        authored = sum(
            len(m.faces) for m in street + props
            if m.name.endswith(("-pool", "-sheen", "-streak"))
            or m.name in ("puddle", "wet-sheen"))
        # v7 11028; v8 tier cut must land well under it while
        # keeping the v7 breakup layer present (v6 was 5240)
        self.assertLess(authored, 9500)
        self.assertGreater(authored, 7000)
        scene_faces = sum(len(m.faces) for m in street + props)
        self.assertLess(scene_faces, 41336)   # v7 scene total

    def test_pool_and_sheen_tiers(self):
        pool = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                             (140, 210, 240), name="hero-pool",
                             alpha=0.36)
        self.assertEqual(len(pool.faces), 120)   # v7 168
        self.assertAlmostEqual(float(pool.alpha.min()), 0.0,
                               places=6)
        self.assertLessEqual(float(pool.alpha.max()), 0.36)
        sheen = _wet_sheen_mesh()
        self.assertEqual(len(sheen.verts), 204)  # v7 252
        self.assertEqual(len(sheen.faces), 352)  # v7 442
        self.assertLessEqual(float(sheen.alpha.max()), 0.19)


class TestTemplateCacheV8(unittest.TestCase):
    def setUp(self):
        _clear_authored_cache()

    def test_pool_cache_colour_alpha_scales(self):
        a = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                          (100, 150, 200), name="hero-pool",
                          alpha=0.30)
        b = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                          (200, 150, 100), name="hero-pool",
                          alpha=0.60)
        # same geometry from the template, alpha scales exactly
        np.testing.assert_array_equal(a.verts, b.verts)
        np.testing.assert_array_equal(a.faces, b.faces)
        np.testing.assert_allclose(b.alpha, 2.0 * a.alpha,
                                   atol=1e-12)
        # colour scales per channel (clip aside)
        self.assertGreater(float(b.colors[:, 0].mean()),
                           float(a.colors[:, 0].mean()))
        self.assertLess(float(b.colors[:, 2].mean()),
                        float(a.colors[:, 2].mean()))
        # mutating one mesh's alpha (planar dimming pattern)
        # must not leak into the next call
        a.alpha = a.alpha * 0.32
        c = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                          (100, 150, 200), name="hero-pool",
                          alpha=0.30)
        np.testing.assert_allclose(c.alpha, b.alpha / 2.0,
                                   atol=1e-12)

    def test_streak_cache_alpha_coef(self):
        def core(alpha):
            meshes = _reflection_streaks(
                -1.35, -5.15, np.array((120, 225, 255.0)),
                alpha=alpha, length=5.4, width=0.46, seed=12)
            return [m for m in meshes if m.name == "wet-streak"]
        lo, hi = core(0.32), core(0.64)
        self.assertEqual(len(lo), len(hi))
        self.assertGreater(len(lo), 20)
        for m_lo, m_hi in zip(lo, hi):
            np.testing.assert_array_equal(m_lo.verts, m_hi.verts)
            # peak = alpha*coef + const: doubling alpha raises
            # alpha but by less than 2x (the const floor)
            self.assertGreaterEqual(float(m_hi.alpha.max()),
                                    float(m_lo.alpha.max()))
        ratio = (np.concatenate([m.alpha for m in hi]).mean()
                 / np.concatenate([m.alpha for m in lo]).mean())
        self.assertGreater(ratio, 1.2)
        self.assertLess(ratio, 2.0)

    def test_cache_bounded_and_clearable(self):
        for i in range(800):
            _ellipse_pool((i * 0.37, 0.013, -i * 0.11), 0.8, 0.6,
                          (100, 150, 200), name="lamp-pool",
                          alpha=0.4)
        self.assertLessEqual(len(_AUTHORED_CACHE), 640)
        _clear_authored_cache()
        self.assertEqual(len(_AUTHORED_CACHE), 0)


class TestWetGainV8(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v9/v14 grade retune
    # (WET_ALPHA_CAP now 0.79, fresnel/highlight/smear
    # re-pinned in test_reflection_v9 and test_render_v14);
    # assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_constants_direction(self):
        # v7: strength .88 base .34 noise .46 hero .38 cap .80
        self.assertGreater(grade.WET_STRENGTH, 0.88)
        self.assertLess(grade.WET_BASE, 0.34)
        self.assertGreater(grade.WET_NOISE, 0.46)
        self.assertGreater(grade.WET_HERO, 0.38)
        self.assertGreater(grade.WET_ALPHA_CAP, 0.80)
        # still inside the v5 sanity bounds
        self.assertLess(grade.WET_STRENGTH, 0.95)
        self.assertLess(grade.WET_ALPHA_CAP, 0.92)

    # SUPERSEDED 2026-12-30: v14 render grade/scene
    # supersedes the v8/v9 phone-contrast baseline
    # (now 3.68 vs >4.35 here); test_render_v14 pins the
    # current separation mechanisms.
    @unittest.expectedFailure
    def test_phone_reflection_contrast_up(self):
        on = render_frame()
        off = render_frame(reflection=False)
        phone_on = on.resize((390, 693), Image.LANCZOS)
        phone_off = off.resize((390, 693), Image.LANCZOS)
        y0 = int(693 * 0.54)
        a = np.asarray(phone_on.crop((0, y0, 390, 693)), float)
        b = np.asarray(phone_off.crop((0, y0, 390, 693)), float)
        # v7 phone reflection diff 4.17, lum std 17.59
        self.assertGreater(float(np.abs(a - b).mean()), 4.35)
        lum = a @ np.array([0.299, 0.587, 0.114])
        self.assertGreater(float(lum.std()), 17.65)


if __name__ == "__main__":
    unittest.main()
