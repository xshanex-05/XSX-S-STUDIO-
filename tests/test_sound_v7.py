"""Sound v7 tests: footstep masking proxy regression fix +
siren balance, against measured v5/v6 baselines.

Baselines (same suite): footstep presence masking PROXY
mean/min v5 +1.36/-1.22 dB, v6 +0.99/-1.94 (the regression:
rain grain contrast + deeper duck lowered the proxy
numerator while the duck-aware stem ratio improved, stem
mean/min v5 +0.77/-1.78, v6 +1.51/-1.25).  Siren mid proxy
v5 -1.10, v6 -0.34 dB (gate > -0.5, margin 0.16); siren
stem mid v6 -0.24.  v7 measured: proxy presence mean/min
+1.56/-1.32, stem +3.05/+0.46, siren proxy mid +0.41,
stem mid +0.71, LUFS -14.01, LRA 9.22, TP -1.69.
Nothing here is ear-verified; the outro window metrics
include the walk-off footsteps and horn tail, not the
siren alone, and are labelled as window metrics.

Run: python3 -m unittest tests.test_sound_v7 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestSoundV7Mix(unittest.TestCase):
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
        self.assertGreaterEqual(self.rep["lra_lu"], 8.5)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)
        self.assertEqual(self.rep["clipped_samples"], 0)
        gates = metrics.quality_gates(self.rep)
        failed = {k: v for k, v in gates.items() if not v["pass"]}
        self.assertEqual(failed, {})

    def test_footstep_masking_proxy_regression_fixed(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        # presence proxy back above the v5 line (+1.36),
        # not just above v6 (+0.99)
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 1.36)
        # weakest step recovered most of the v6 fall
        # (v5 -1.22, v6 -1.94)
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], -1.55)
        self.assertGreater(
            proxy["footsteps_mean"]["harsh_5k_10k"], 0.92)
        # and the duck-aware stem ratio improved with it,
        # so the fix is step energy, not proxy flattery:
        # every measured step now stands over the ducked bed
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 2.5)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 0.0)

    # SUPERSEDED 2026-12-30: sound v13 intentionally raises
    # siren presence (stem -0.49 -> +0.44 dB, test_sound_v13
    # docstring) past this older distant-siren bound; v13 is
    # the current gate. Assertion kept verbatim, still runs;
    # see docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_siren_balance(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # not buried (v6 -0.34, gate -0.5) and not a story
        # beat: outro window mid stays within ~1 dB of the
        # rain reference (window includes walk-off steps)
        self.assertGreater(proxy["mid_500_2k"], 0.1)
        self.assertLess(proxy["mid_500_2k"], 1.2)
        self.assertGreater(stems["mid_500_2k"], 0.3)
        # distant: presence/harsh still under the bed
        self.assertLess(proxy["presence_2k_5k"], -1.0)
        self.assertLess(proxy["harsh_5k_10k"], -1.0)

    def test_rain_and_mono_not_regressed(self):
        rain = self.rep["events"]["rain_ref"]
        self.assertGreater(rain["envelope_cv"], 0.12)
        self.assertLess(rain["sub_share"], 0.040)
        self.assertGreater(
            rain["band_shares"]["air_10k_16k"], 0.007)
        self.assertLess(rain["centroid_hz"], 2200)
        ev = self.rep["events"]
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.2)
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -2.5)
        self.assertGreater(self.rep["whole"]["mono_loss_db"],
                           -2.0)
        # paper still clear of the bed
        self.assertGreater(
            self.rep["masking_stems_db"]["paper"]
            ["harsh_5k_10k"], 5.5)


if __name__ == "__main__":
    unittest.main()
