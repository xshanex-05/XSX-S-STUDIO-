"""Sound v10 tests: weakest v9 measurements.

v9 baselines (same suite, sound-v10-metrics.json before_v9
from the v9 proof wav): LUFS -14.01, TP -1.69 dBTP, LRA
9.50, width 0.678, whole mono -1.64 dB, band mono bass
-0.83 / mud -1.52 / presence -2.18 / harsh -2.25, train
mono -1.87, thunder mono -1.80, rain envelope CV 0.130,
rain onset contrast 3.86 dB, siren proxy mid +0.60 /
presence -1.59 / harsh -1.31 (stem +0.87 / -1.99),
footstep presence proxy mean/min +2.05 / -0.00 (stem
+3.38 / +2.15).
v10 measured: LUFS -14.01, TP -1.75, LRA 9.41, width
0.675, whole mono -1.63, band mono bass -0.94 / mud
-1.60 / presence -2.03 / harsh -2.08, train mono -1.76,
thunder mono -1.88, rain CV 0.142, rain onset 4.07 dB,
siren proxy +0.68 / -1.37 / -1.11 (stem +1.02 / -1.44),
footstep presence proxy +2.22 / +0.97 (stem +3.72 /
+2.52).  Full values in sound-v10-metrics.json; bounds
below sit between v9 and the v10 measurement so a
regression toward v9 fails.  Trades, reported not hidden:
thunder mono and bass/mud band mono worsen (width moved
to the quiet street and low bands), rain/intro mono
worsen, LRA gives back a little, whole crest drops a
touch under the deeper true-peak ceiling, and grate/
concrete splash contrast narrows toward asphalt.
Nothing here is ear-verified; all synthesized.

Run: python3 -m unittest tests.test_sound_v10 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestSoundV10Mix(unittest.TestCase):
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

    def test_true_peak_headroom_and_dynamics(self):
        # v9 TP -1.69 dBTP, LRA 9.50
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.72)
        self.assertGreaterEqual(self.rep["lra_lu"], 9.35)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)

    def test_weakest_footstep_lifted(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        # v9 presence proxy mean/min +2.05 / -0.00,
        # stem mean/min +3.38 / +2.15
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], 0.8)
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 2.1)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 2.3)
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 3.5)
        self.assertGreater(
            stems["paper"]["harsh_5k_10k"], 5.5)

    def test_rain_texture_without_level_shift(self):
        rain = self.rep["events"]["rain_ref"]
        # v9 CV 0.130, onset 3.86 dB, RMS -26.82 dBFS,
        # slope -3.67 dB/oct, centroid 2104 Hz
        self.assertGreater(rain["envelope_cv"], 0.137)
        self.assertGreater(rain["onset_contrast_db"], 3.95)
        self.assertGreater(rain["rms_dbfs"], -27.1)
        self.assertLess(rain["rms_dbfs"], -26.5)
        self.assertGreater(rain["spectral_slope_db_oct"], -4.2)
        self.assertLess(rain["spectral_slope_db_oct"], -3.2)
        self.assertLess(rain["centroid_hz"], 2200)
        self.assertLess(rain["sub_share"], 0.040)

    # SUPERSEDED 2026-12-30: sound v13 intentionally raises
    # siren presence (stem -0.49 -> +0.44 dB, test_sound_v13
    # docstring) past this older distant-siren bound; v13 is
    # the current gate. Assertion kept verbatim, still runs;
    # see docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_siren_presence_without_getting_near(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # v9 stem mid +0.87 / presence -1.99,
        # proxy mid +0.60 / presence -1.59 / harsh -1.31
        self.assertGreater(stems["mid_500_2k"], 0.9)
        self.assertGreater(stems["presence_2k_5k"], -1.5)
        self.assertGreater(proxy["mid_500_2k"], 0.1)
        self.assertLess(proxy["mid_500_2k"], 1.2)
        self.assertLess(proxy["presence_2k_5k"], -1.0)
        self.assertLess(proxy["harsh_5k_10k"], -1.0)

    # SUPERSEDED 2026-12-30: sound v13 width/LRA trades
    # (test_sound_v13 docstring), v13 current gate.
    @unittest.expectedFailure
    def test_width_kept_mono_moved_not_lost(self):
        whole = self.rep["whole"]
        ev = self.rep["events"]
        # v9 width 0.678, whole mono -1.64 (one metric:
        # mono = -10log10(1+width^2)); v10 keeps both
        # inside the v8/v9 margins at once
        self.assertGreaterEqual(whole["width_side_mid"], 0.67)
        self.assertLess(whole["width_side_mid"], 0.80)
        self.assertGreater(whole["mono_loss_db"], -1.65)
        band = whole["band_mono_loss_db"]
        # HF fold-down improved from v9 -2.18 / -2.25;
        # bass/mud pay for it (reported trade)
        self.assertGreater(band["presence_2k_5k"], -2.10)
        self.assertGreater(band["harsh_5k_10k"], -2.15)
        self.assertGreater(band["bass_60_250"], -1.10)
        self.assertGreater(band["mud_250_500"], -1.80)
        # loud-event mono: train improved from -1.87,
        # thunder bounded (trade, was -1.80)
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -1.85)
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.2)


if __name__ == "__main__":
    unittest.main()
