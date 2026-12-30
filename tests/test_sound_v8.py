"""Sound v8 tests: weakest v7 measurements, no regressions.

v7 baselines (same suite, sound-v7-metrics.json): LRA 9.22 LU
(v6 9.54), whole mono loss -1.71 dB, band mono presence
-2.45 / harsh -2.53 dB, train mono -2.04, thunder balance
+0.77 dB, paper balance +0.35 / width 0.24, siren proxy
mid +0.41 / presence -2.16 (stem mid +0.71 / presence
-3.45), footstep presence proxy mean/min +1.56/-1.32
(stem +3.05/+0.46), LUFS -14.01, TP -1.69.
v8 measured: LRA 9.51, whole mono -1.57, band mono
-2.18/-2.25, train mono -1.83, thunder balance +0.23,
paper balance -0.18 / width 0.23 (width cost of the side
curve, reported not hidden), siren proxy mid +0.52 /
presence -1.43 (stem mid +0.39 / presence -2.25; proxy is
inflated by the deeper arc valley under the rain-ref
window, stem is the arc-independent number), footstep
proxy +2.07/+0.04 (stem +3.35/+2.02), LUFS -14.01,
TP -1.55.  Nothing here is ear-verified.

Run: python3 -m unittest tests.test_sound_v8 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestSoundV8Mix(unittest.TestCase):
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
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.0)
        self.assertEqual(self.rep["clipped_samples"], 0)
        gates = metrics.quality_gates(self.rep)
        failed = {k: v for k, v in gates.items() if not v["pass"]}
        self.assertEqual(failed, {})

    def test_lra_restored(self):
        # v7 9.22, v6 9.54: back to the v6 line, under the
        # v5-era ceiling the suite has always kept
        self.assertGreaterEqual(self.rep["lra_lu"], 9.35)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)

    def test_mono_fold_down_improved(self):
        whole = self.rep["whole"]
        self.assertGreater(whole["mono_loss_db"], -1.65)  # v7 -1.71
        band = whole["band_mono_loss_db"]
        self.assertGreater(band["presence_2k_5k"], -2.35)
        self.assertGreater(band["harsh_5k_10k"], -2.40)
        ev = self.rep["events"]
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -1.95)
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.2)
        # width cost is bounded, not collapsed
        self.assertGreater(whole["width_side_mid"], 0.55)
        self.assertLess(whole["width_side_mid"], 0.80)

    def test_balance_centred(self):
        ev = self.rep["events"]
        self.assertLess(abs(ev["thunder"]["balance_db"]), 0.45)
        self.assertLess(abs(ev["paper"]["balance_db"]), 0.30)
        self.assertLess(abs(self.rep["whole"]["balance_db"]), 0.20)

    # SUPERSEDED 2026-12-30: sound v13 intentionally raises
    # siren presence (stem -0.49 -> +0.44 dB, test_sound_v13
    # docstring) past this older distant-siren bound
    # (presence proxy now -0.66, bound < -1.0); v13 current
    # gate. Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_siren_presence_without_shouting(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # presence recovered from v7 -2.16 proxy / -3.45 stem
        self.assertGreater(proxy["presence_2k_5k"], -1.60)
        self.assertGreater(stems["presence_2k_5k"], -2.60)
        # still distant: mid proxy under the v7 ceiling,
        # presence/harsh still under the bed
        self.assertGreater(proxy["mid_500_2k"], 0.1)
        self.assertLess(proxy["mid_500_2k"], 1.2)
        self.assertLess(proxy["presence_2k_5k"], -1.0)
        self.assertLess(proxy["harsh_5k_10k"], -1.0)
        self.assertGreater(stems["mid_500_2k"], 0.3)

    def test_footstep_masking_not_regressed(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 1.56)
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], -0.2)
        # stem ratio (arc-independent) improved with it
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 3.05)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 1.2)
        self.assertGreater(
            stems["paper"]["harsh_5k_10k"], 5.5)


if __name__ == "__main__":
    unittest.main()
