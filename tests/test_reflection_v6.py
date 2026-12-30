"""Render v6 reflection: value-noise fBm ripple + wetness.

v5 used two sine waves for ripple displacement (autocorrelation
0.92 at lag ~1.4 world units -- the regular squiggle on every
reflection streak) and a sine product for wetness (checkerboard
patches).  v6 samples hash value-noise fBm in world space in
both the NumPy fallback and the C post core.  These tests pin
the properties that make it an improvement -- aperiodic, no
tiling period, world-anchored, smoothly time-animated, wetness
patchy but static and gating ripple amplitude -- plus the
C-vs-NumPy agreement contract, so a future edit cannot quietly
reintroduce a period or desync the two implementations.
"""
import unittest

import numpy as np
from PIL import Image

from rendering.grade import (apply_planar_reflection, mirror_meshes,
                             ripple_wetness_fields)
from rendering.mesh_renderer import render_meshes
from rendering.post_core import load_post_core
from scene.street3d import _ground_quad, neon_text_mesh

SIZE = (320, 420)
FOCAL = 420 * 1.4
CENTER = (0.0, 1.6)
CAM = 12.5


def _samples(n=200000, seed=0):
    rng = np.random.default_rng(seed)
    wx = rng.uniform(-6, 6, n).astype(np.float32)
    wz = rng.uniform(-6, 4, n).astype(np.float32)
    return wx, wz


def _max_autocorr(field, span, lag_lo, lag_hi):
    f = field - field.mean()
    ac = np.correlate(f, f, "full")[len(f) - 1:]
    ac /= ac[0]
    step = span / (len(f) - 1)
    return float(ac[int(lag_lo / step):int(lag_hi / step)].max())


class TestRippleFieldV6(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wx, cls.wz = _samples()
        cls.dx, cls.dy, cls.wet = ripple_wetness_fields(
            cls.wx, cls.wz, time=1.3)

    def test_aperiodic_no_tiling_period(self):
        # Beyond the correlation length the field must not come
        # back: v5's sine ripple autocorrelates 0.92 at lag
        # 1-4 units; fBm stays under 0.2 on both axes.
        line = np.linspace(-12, 12, 8001).astype(np.float32)
        fixed = np.full(8001, 0.7, np.float32)
        dx_z, _, wet_z = ripple_wetness_fields(fixed, line, 1.3)
        dx_x, _, wet_x = ripple_wetness_fields(
            line, np.full(8001, -0.4, np.float32), 1.3)
        self.assertLess(_max_autocorr(dx_z, 24, 1.0, 4.0), 0.35)
        self.assertLess(_max_autocorr(dx_x, 24, 1.0, 4.0), 0.35)
        # wetness patches are broader, so start further out
        self.assertLess(_max_autocorr(wet_z, 24, 1.5, 4.0), 0.35)
        self.assertLess(_max_autocorr(wet_x, 24, 1.5, 4.0), 0.35)
        # and no 2D shift reproduces the field (no tile size)
        for sx, sz in ((1.37, 0.0), (0.0, 1.37), (2.0, 1.0),
                       (-3.0, 2.0), (4.0, -2.0)):
            shifted, _, _ = ripple_wetness_fields(
                self.wx + sx, self.wz + sz, 1.3)
            corr = np.corrcoef(self.dx, shifted)[0, 1]
            self.assertLess(abs(float(corr)), 0.35,
                            f"shift {(sx, sz)} corr {corr:.3f}")

    def test_spectrum_not_concentrated(self):
        # A sine field puts most power in a few FFT bins; fBm
        # spreads it.  Guards against a single-frequency relapse
        # that autocorrelation at sampled lags might miss.
        gx, gz = np.meshgrid(np.linspace(-6, 6, 256),
                             np.linspace(-5, 5, 256))
        dx, _, wet = ripple_wetness_fields(
            gx.astype(np.float32), gz.astype(np.float32), 1.3)
        for field, cap in ((dx, 0.08), (wet, 0.15)):
            power = np.abs(np.fft.rfft2(field - field.mean())) ** 2
            power[0, 0] = 0
            self.assertLess(float(power.max() / power.sum()), cap)

    def test_displacement_distribution_matches_v5_scale(self):
        # v5 sine factor: sd 0.83, p99 |dx| 1.58 (distortion
        # units).  v6 must be neither calmer nor wilder overall,
        # just aperiodic; dy is now independent, not 0.33*dx.
        self.assertGreater(float(self.dx.std()), 0.55)
        self.assertLess(float(self.dx.std()), 0.95)
        self.assertLess(float(np.percentile(np.abs(self.dx), 99)),
                        2.2)
        self.assertGreater(float(self.dy.std()), 0.15)
        self.assertLess(float(self.dy.std()), 0.45)
        corr = np.corrcoef(self.dx, self.dy)[0, 1]
        self.assertLess(abs(float(corr)), 0.25)

    def test_time_animated_smoothly(self):
        # Shimmer, not boil and not frozen: near-identical one
        # frame later, half-decorrelated after 1s, gone by 2s.
        corrs = {}
        for dt in (1.0 / 30.0, 1.0, 2.0):
            later, _, _ = ripple_wetness_fields(
                self.wx, self.wz, 1.3 + dt)
            corrs[dt] = float(np.corrcoef(self.dx, later)[0, 1])
        self.assertGreater(corrs[1.0 / 30.0], 0.98)
        self.assertLess(corrs[1.0], 0.75)
        self.assertGreater(corrs[1.0], 0.25)
        self.assertLess(corrs[2.0], 0.35)

    def test_wetness_patchy_static_and_gates_ripple(self):
        wet = self.wet
        self.assertGreaterEqual(float(wet.min()), 0.0)
        self.assertLessEqual(float(wet.max()), 1.0)
        # real dry patches and real saturated puddles, not a
        # uniform damp sheen (v5 sine noise sd was 0.25)
        self.assertGreater(float((wet == 0).mean()), 0.02)
        self.assertGreater(float((wet == 1).mean()), 0.01)
        self.assertGreater(float(wet.std()), 0.26)
        self.assertGreater(float(wet.mean()), 0.32)
        self.assertLess(float(wet.mean()), 0.62)
        # anchored: identical at any time (puddles do not swim)
        _, _, wet_later = ripple_wetness_fields(
            self.wx, self.wz, 9.7)
        np.testing.assert_array_equal(wet, wet_later)
        # patch scale is metres, not pixels: still correlated
        # 0.25 units away
        _, _, wet_shift = ripple_wetness_fields(
            self.wx, self.wz + 0.25, 1.3)
        self.assertGreater(
            float(np.corrcoef(wet, wet_shift)[0, 1]), 0.6)
        # puddles ripple harder than damp asphalt
        wet_amp = np.abs(self.dx[wet > 0.9]).mean()
        dry_amp = np.abs(self.dx[wet < 0.1]).mean()
        self.assertGreater(float(wet_amp / dry_amp), 1.15)

    def test_continuous_and_bounded_everywhere(self):
        # No lattice creases: a 1mm step moves the field by a
        # hair, including across cell boundaries and negative
        # coordinates (hash takes int32 lattice coords).
        for step_x, step_z in ((1e-3, 0.0), (0.0, 1e-3)):
            dx2, dy2, wet2 = ripple_wetness_fields(
                self.wx + step_x, self.wz + step_z, 1.3)
            self.assertLess(float(np.abs(dx2 - self.dx).max()),
                            0.04)
            self.assertLess(float(np.abs(dy2 - self.dy).max()),
                            0.04)
            self.assertLess(float(np.abs(wet2 - self.wet).max()),
                            0.04)
        rng = np.random.default_rng(5)
        dx, dy, wet = ripple_wetness_fields(
            rng.uniform(-100, 100, 50000).astype(np.float32),
            rng.uniform(-100, 100, 50000).astype(np.float32),
            time=3600.0)
        self.assertTrue(np.isfinite(dx).all())
        self.assertTrue(np.isfinite(dy).all())
        # theoretical bound: scale * max gain * |fbm| <= 1
        self.assertLessEqual(float(np.abs(dx).max()), 2.8 * 1.15)
        self.assertLessEqual(float(np.abs(dy).max()), 1.15)
        self.assertGreaterEqual(float(wet.min()), 0.0)
        self.assertLessEqual(float(wet.max()), 1.0)


class TestReflectionCompositeV6(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ground = _ground_quad(-6, 6, -6, 8, 0.0, (95, 105, 125),
                              "ground")
        neon = neon_text_mesh("BAR", (-1.4, 1.5, -1.6),
                              (255, 70, 105), cell=0.09,
                              name="neon-BAR")
        cls.img, cls.depth = render_meshes(
            [ground, neon], SIZE, focal=FOCAL, center=CENTER,
            cam_dist=CAM, return_depth=True)
        cls.rimg, cls.rdepth = render_meshes(
            mirror_meshes([neon]), (160, 210), focal=FOCAL / 2,
            center=CENTER, cam_dist=CAM,
            background=Image.new("RGB", (160, 210), (0, 0, 0)),
            return_depth=True)

    def _composite(self, **kw):
        return apply_planar_reflection(
            self.img, self.depth, self.rimg, self.rdepth, FOCAL,
            center=CENTER, cam_dist=CAM, **kw)

    def test_c_vs_numpy_agreement(self):
        if load_post_core() is None:
            self.skipTest("no C compiler for post core")
        for time in (0.0, 1.3, 7.9):
            a = self._composite(time=time)
            b = self._composite(time=time, _force_numpy=True)
            d = np.abs(np.asarray(a).astype(int)
                       - np.asarray(b).astype(int))
            # same contract as v5 (mean < 1, max <= 6); the
            # integer hash should land far inside it
            self.assertLess(float(d.mean()), 0.5)
            self.assertLessEqual(int(d.max()), 4)
            changed = np.abs(np.asarray(a).astype(int)
                             - np.asarray(self.img).astype(int)) \
                .sum(axis=2)
            self.assertGreater(int((changed > 25).sum()), 40)

    def test_ripple_distorts_and_animates_composite(self):
        still = np.asarray(self._composite(
            time=1.3, distortion=0.0, _force_numpy=True)).astype(int)
        rippled = np.asarray(self._composite(
            time=1.3, _force_numpy=True)).astype(int)
        later = np.asarray(self._composite(
            time=3.3, _force_numpy=True)).astype(int)
        self.assertGreater(
            int((np.abs(rippled - still).sum(axis=2) > 10).sum()),
            40)
        self.assertGreater(
            int((np.abs(later - rippled).sum(axis=2) > 10).sum()),
            40)

    def test_ground_only_and_strength_zero(self):
        out = np.asarray(self._composite(
            time=1.3, _force_numpy=True)).astype(int)
        base = np.asarray(self.img).astype(int)
        # top rows are sky/wall, never ground: untouched exactly
        np.testing.assert_array_equal(out[:80], base[:80])
        identity = self._composite(time=1.3, strength=0.0)
        np.testing.assert_array_equal(np.asarray(identity), base)


if __name__ == "__main__":
    unittest.main()
