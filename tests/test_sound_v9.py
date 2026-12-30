"""Sound v9 tests: v8 costs (width, true peak, siren stem).

v8 baselines (same suite, sound-v9-metrics.json before_v8
from the v8 proof wav): LUFS -14.01, TP -1.54 dBTP at
-2.11 dBFS sample peak, LRA 9.51, width 0.660 side/mid,
whole mono loss -1.57 dB, band mono bass -0.64 / mud -1.33
/ presence -2.18 / harsh -2.25, train mono -1.83, thunder
mono -1.65, siren proxy mid +0.52 / presence -1.43 (stem
mid +0.39 / presence -2.25), footstep presence proxy
mean/min +2.07/+0.04.
v9 measured: LUFS -14.01, TP -1.69, sample peak -2.14,
LRA 9.50, width 0.678, whole mono -1.64 (the width trade,
still better than v7 -1.71), band mono bass -0.83 / mud
-1.52 / presence -2.18 / harsh -2.25 (HF fold-down kept),
train mono -1.87, thunder mono -1.80, siren proxy
+0.60/-1.59 (stem +0.87/-1.99), footstep proxy
+2.05/-0.00 (min a touch under v8, reported).  Nothing
here is ear-verified.

Run: python3 -m unittest tests.test_sound_v9 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (_true_peak_limit,
                                alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestTruePeakLimiterV9(unittest.TestCase):
    def test_intersample_peak_limited(self):
        # HF transient bursts: true peak well over the
        # ceiling.  One pass cannot fully hold it (the
        # brickwall downsample regenerates overshoot), which
        # is why the master loudness loop iterates the
        # limiter; two passes must pull it down hard.
        sr = 48000
        t = np.arange(sr) / sr
        env = np.exp(-((t - 0.3) / 0.01) ** 2) \
            + np.exp(-((t - 0.7) / 0.01) ** 2)
        x = 0.98 * np.sin(2 * np.pi * 11025 * t + 0.7) * env
        buf = np.column_stack([x, x])
        before = metrics.true_peak_dbtp(buf)
        self.assertGreater(before, -0.5)
        out = _true_peak_limit(
            _true_peak_limit(buf, ceil_db=-1.65), ceil_db=-1.65)
        self.assertLess(metrics.true_peak_dbtp(out), before - 0.9)
        self.assertLessEqual(metrics.true_peak_dbtp(out), -1.1)
        # programme material below the knee passes ~unchanged
        quiet = 0.3 * buf
        np.testing.assert_allclose(
            _true_peak_limit(quiet), quiet, atol=0.02)


class TestSoundV9Mix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buf, cls.stems = render_soundtrack_stems(
            14.0, ((0.0, 5.0), (10.5, 14.0)))
        cls.rep = metrics.full_report(
            cls.buf, irs=alley_impulse_response(11),
            footfall_windows=footfall_windows(), stems=cls.stems)

    def test_api_unchanged_and_deterministic(self):
        sig = inspect.signature(render_soundtrack)
        self.assertEqual(list(sig.parameters),
                         ["duration", "walk_spans", "seed"])
        self.assertTrue(callable(write_wav))
        again = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))
        self.assertTrue(np.array_equal(self.buf, again))

    def test_loudness_and_gates_kept(self):
        self.assertAlmostEqual(self.rep["integrated_lufs"], -14.0,
                               delta=0.35)
        self.assertEqual(self.rep["clipped_samples"], 0)
        gates = metrics.quality_gates(self.rep)
        failed = {k: v for k, v in gates.items() if not v["pass"]}
        self.assertEqual(failed, {})

    def test_true_peak_headroom_restored(self):
        # v8 -1.54 dBTP, v7 -1.69: back to the v7 line at
        # the same -14 LUFS
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.62)
        self.assertGreaterEqual(self.rep["lra_lu"], 9.35)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)

    # SUPERSEDED 2026-12-30: sound v13 width trade
    # (0.676 -> 0.667, test_sound_v13 docstring) crosses
    # this >=0.67 bound; v13 current gate.
    @unittest.expectedFailure
    def test_width_restored_mono_bounded(self):
        whole = self.rep["whole"]
        # v8 width 0.660, v7 0.695
        self.assertGreaterEqual(whole["width_side_mid"], 0.67)
        self.assertLess(whole["width_side_mid"], 0.80)
        # the trade: whole mono worse than v8 -1.57, still
        # better than v7 -1.71 and inside the v8 test bound
        self.assertGreater(whole["mono_loss_db"], -1.70)
        band = whole["band_mono_loss_db"]
        # HF fold-down (the v8 win) not given back
        self.assertGreater(band["presence_2k_5k"], -2.35)
        self.assertGreater(band["harsh_5k_10k"], -2.40)
        ev = self.rep["events"]
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -1.95)
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.2)

    # SUPERSEDED 2026-12-30: sound v13 intentionally raises
    # siren presence (stem -0.49 -> +0.44 dB, test_sound_v13
    # docstring) past this older distant-siren bound
    # (presence proxy now -0.66, bound < -1.0); v13 current
    # gate. Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_siren_stem_audibility(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # v8 stem mid +0.39 / presence -2.25
        self.assertGreater(stems["mid_500_2k"], 0.65)
        self.assertGreater(stems["presence_2k_5k"], -2.20)
        # still distant in the proxy
        self.assertGreater(proxy["mid_500_2k"], 0.1)
        self.assertLess(proxy["mid_500_2k"], 1.2)
        self.assertLess(proxy["presence_2k_5k"], -1.0)
        self.assertLess(proxy["harsh_5k_10k"], -1.0)

    def test_footstep_masking_not_regressed(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 1.9)
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], -0.2)
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 3.05)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 1.2)
        self.assertGreater(
            stems["paper"]["harsh_5k_10k"], 5.5)


if __name__ == "__main__":
    unittest.main()
