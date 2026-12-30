"""Engine v9 part B: rim regularity, sheen cost, phone contrast.

v8 baselines (animation/reflection_v9_proof.py `before` on
the v8 checkpoint code, same camera/time/scroll): hero pool
rim-ring CV 0.110 with 51.6% of rim power in one harmonic
(k=3; sample-pool mean share 0.508, worst 0.710 -- the v8
mixed-ring metric hid this), authored faces 8574, scene
38458 faces, phone390 reflection on/off street mean |diff|
4.516, p95 16, street lum std 17.77 / mean 50.56, C/NumPy
composite mean |diff| 0.132 (NumPy truncation bias).
v9 measured: hero rim CV 0.102, max harmonic share 0.227
(sample mean 0.332, worst 0.472), authored 7644, scene
37528, phone diff 4.829, p95 17, lum std 18.00 / mean
50.60, C/NumPy mean |diff| ~0.000003.  Cost-only (v9
geometry, v8 wet gain) phone diff 4.542: the geometry cut
alone does not lose contrast.  Frame times in the proof
JSON were load-contaminated; face counts are the cost
claim.  Visual approval is owner/GPTWeb, not claimed.

Run: python3 -m unittest tests.test_reflection_v9 -v
"""
import unittest

import numpy as np
from PIL import Image

from animation.reflection_v9_proof import (parity_metrics,
                                           render_frame)
from rendering import grade
from scene.props import prop_meshes
from scene.street3d import (_ellipse_pool, street_meshes)


def _rim_stats(pool, cx, cz, rx, rz):
    v = pool.verts
    rim = v[:, 1] >= v[:, 1].max() - 1e-12
    rn = np.sqrt(((v[rim, 0] - cx) / rx) ** 2
                 + ((v[rim, 2] - cz) / rz) ** 2)
    ang = np.arctan2((v[rim, 2] - cz) / rz,
                     (v[rim, 0] - cx) / rx)
    series = rn[np.argsort(ang)]
    power = np.abs(np.fft.rfft(series - series.mean())) ** 2
    power[0] = 0
    return (float(series.std() / series.mean()),
            float(power.max() / (power.sum() + 1e-20)))


_SAMPLE_POOLS = (
    ("hero-pool", 0.9, 0.55, 1.05, 1.45),
    ("hero-pool", -0.85, 0.55, 1.15, 1.55),
    ("lamp-pool", -1.35, -4.1, 0.9, 0.9),
    ("sign-pool", -1.35, -4.35, 1.35, 1.5),
    ("puddle", 1.2, 2.0, 0.7, 0.5),
    ("shop-pool", 3.2, -2.0, 1.0, 1.2),
)


class TestRimRegularityV9(unittest.TestCase):
    def test_hero_rim_no_dominant_harmonic(self):
        pool = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                             (140, 210, 240), name="hero-pool",
                             alpha=0.36)
        cv, share = _rim_stats(pool, 0.9, 0.55, 1.05, 1.45)
        # v8: CV 0.110, share 0.516 -- irregularity kept,
        # single-harmonic ownership gone
        self.assertGreater(cv, 0.07)
        self.assertLess(cv, 0.14)
        self.assertLess(share, 0.35)
        self.assertAlmostEqual(float(pool.alpha.min()), 0.0,
                               places=6)
        self.assertLessEqual(float(pool.alpha.max()), 0.36)

    def test_sample_pools_rim_spread(self):
        stats = [_rim_stats(
            _ellipse_pool((cx, 0.013, cz), rx, rz,
                          (140, 210, 240), name=name,
                          alpha=0.36), cx, cz, rx, rz)
            for name, cx, cz, rx, rz in _SAMPLE_POOLS]
        # v8: mean share 0.508, worst 0.710, mean CV 0.095
        self.assertLess(float(np.mean([s[1] for s in stats])),
                        0.40)
        self.assertLess(float(np.max([s[1] for s in stats])),
                        0.55)
        self.assertGreater(float(np.mean([s[0] for s in stats])),
                           0.08)


class TestAuthoredCostV9(unittest.TestCase):
    def test_face_budget_cut_again(self):
        street = street_meshes(time=3.5, scroll=4.0,
                               planar_reflection=True)
        props = prop_meshes(time=3.5, scroll=4.0,
                            planar_reflection=True)
        authored = sum(
            len(m.faces) for m in street + props
            if m.name.endswith(("-pool", "-sheen", "-streak"))
            or m.name in ("puddle", "wet-sheen"))
        # v8 8574; sheen-underlay tier cut, breakup intact
        self.assertLess(authored, 8200)
        self.assertGreater(authored, 7000)
        scene_faces = sum(len(m.faces) for m in street + props)
        self.assertLess(scene_faces, 38458)   # v8 scene total

    def test_sheen_underlay_tier(self):
        sheen = _ellipse_pool((0.0, 0.012, 0.0), 0.87, 2.81,
                              (120, 225, 255),
                              name="wet-streak-sheen",
                              alpha=0.26)
        self.assertEqual(len(sheen.faces), 60)   # v8: 120
        self.assertAlmostEqual(float(sheen.alpha.min()), 0.0,
                               places=6)


class TestPhoneContrastV9(unittest.TestCase):
    def test_constants_direction(self):
        self.assertLess(grade.WET_FRESNEL_EXP, 2.4)   # v8
        self.assertGreater(grade.WET_FRESNEL_EXP, 2.0)
        self.assertGreater(grade.WET_HIGHLIGHT, 0.0)
        self.assertLess(grade.WET_HIGHLIGHT, 1.0)
        # sharper smear core than v8 (.45 first tap)
        self.assertGreater(grade.WET_SMEAR_WEIGHTS[0], 0.45)
        self.assertAlmostEqual(
            sum(grade.WET_SMEAR_WEIGHTS), 1.0, places=6)
        # v5/v8 sanity bounds still hold
        self.assertLess(grade.WET_STRENGTH, 0.95)
        self.assertLess(grade.WET_ALPHA_CAP, 0.92)

    # SUPERSEDED 2026-12-30: v14 render grade/scene
    # supersedes the v9 phone-contrast baseline (now 3.68
    # vs >4.65 here); test_render_v14 pins the current
    # separation mechanisms. Assertion kept verbatim, still
    # runs; see docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_phone_reflection_contrast_up_no_lift(self):
        on = render_frame()
        off = render_frame(reflection=False)
        phone_on = on.resize((390, 693), Image.LANCZOS)
        phone_off = off.resize((390, 693), Image.LANCZOS)
        y0 = int(693 * 0.54)
        a = np.asarray(phone_on.crop((0, y0, 390, 693)), float)
        b = np.asarray(phone_off.crop((0, y0, 390, 693)), float)
        # v8 phone diff 4.516, lum std 17.77, mean 50.56
        self.assertGreater(float(np.abs(a - b).mean()), 4.65)
        lum = a @ np.array([0.299, 0.587, 0.114])
        self.assertGreater(float(lum.std()), 17.9)
        # contrast, not a uniform lift of the street
        self.assertLess(float(lum.mean()), 51.0)

    def test_c_numpy_parity(self):
        # v8 mean |diff| 0.132 (truncation bias)
        p = parity_metrics()
        self.assertLess(p["c_numpy_mean_abs"], 0.02)
        self.assertLessEqual(p["c_numpy_max_abs"], 1.0)


if __name__ == "__main__":
    unittest.main()
