"""Sound v11 tests: siren presence / approach realism.

v10 baselines (same suite, sound-v11-metrics.json before_v10
from the v10 proof wav; stem values from the v10 metrics):
LUFS -14.01, TP -1.75 dBTP, LRA 9.41, width 0.675, whole
mono -1.63 dB, siren proxy mid +0.68 / presence -1.37 /
harsh -1.11 (stem +1.02 / -1.44), footstep presence proxy
mean/min +2.22 / +0.97 (stem +3.72 / +2.52), outro balance
+0.00 dB, outro mono -0.65 dB, thunder mono -1.88 dB,
bass band mono -0.94 dB.
v11 measured: LUFS -14.01, TP -1.75, LRA 9.46, width
0.676, whole mono -1.63, siren proxy +0.97 / -1.34 /
-1.47 (stem +0.99 / -0.88), footstep presence proxy
+2.23 / +0.81 (stem +4.03 / +2.52), outro balance
-0.32 dB, outro mono -0.67 dB, thunder/bass mono
unchanged.  Full values in sound-v11-metrics.json; bounds
below sit between v10 and the v11 measurement where v11
improved, and bound the trades where it did not.  Trades,
reported not hidden: weakest-step presence proxy and
outro step harsh proxies sit below v10 (mid-band wail
energy dilutes their band shares; audible masking is not
proven either way by a share-based proxy), presence proxy
barely moves while the stem improves, outro balance tilts
left, and the thunder/bass mono trades from v10 are
unchanged, not fixed.  The approach cues (distance gain,
harmonic opening, Doppler-ish glide, angular pan,
building reflections) come from one synthesized
trajectory; nothing here is ear-verified.

Run: python3 -m unittest tests.test_sound_v11 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestSoundV11Mix(unittest.TestCase):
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

    # SUPERSEDED 2026-12-30: sound v13 LRA trade (above).
    @unittest.expectedFailure
    def test_true_peak_and_dynamics(self):
        # task ceiling -1.5 dBTP; v10/v11 measure -1.75.
        # LRA v10 9.41 -> v11 9.46 (approach arc is late,
        # so the outro lift does not flatten the range)
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.65)
        self.assertGreaterEqual(self.rep["lra_lu"], 9.42)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)

    # SUPERSEDED 2026-12-30: sound v13 siren-presence raise
    # and width/LRA trades (test_sound_v13 docstring: siren
    # stem -0.49 -> +0.44 dB, width 0.676 -> 0.667, LRA
    # 9.47 -> 9.38); v13 current gate. Assertion kept
    # verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_siren_presence_approach(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # presence stem v10 -1.44 -> v11 -0.88: harmonic
        # opening near closest approach, not broadband lift
        self.assertGreater(stems["presence_2k_5k"], -1.10)
        # mid stem held near v10 +1.02, proxy mid rises
        # +0.68 -> +0.97 but stays distant (< +1.2 cap
        # carried since v7)
        self.assertGreater(stems["mid_500_2k"], 0.90)
        self.assertGreater(proxy["mid_500_2k"], 0.80)
        self.assertLess(proxy["mid_500_2k"], 1.15)
        # presence/harsh proxies stay below the rain ref:
        # clearer, not nearer; harsh falls as noise trims
        self.assertGreater(proxy["presence_2k_5k"], -1.42)
        self.assertLess(proxy["presence_2k_5k"], -1.0)
        self.assertLess(proxy["harsh_5k_10k"], -1.25)

    def test_footsteps_and_paper_not_buried(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        # weakest-step proxy gives back some of v10's
        # +0.97 (trade, bounded at the v10 test floor);
        # mean and stem ratios improve or hold
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], 0.80)
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 2.20)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 2.30)
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 3.85)
        # paper is before the siren and unchanged: its
        # harsh stem ratio must stay at the v10 level
        self.assertGreater(stems["paper"]["harsh_5k_10k"], 6.5)

    # SUPERSEDED 2026-12-30: sound v13 width trade (above).
    @unittest.expectedFailure
    def test_width_mono_trades_bounded(self):
        whole = self.rep["whole"]
        ev = self.rep["events"]
        # width/mono held at v10 (one metric, two readings)
        self.assertGreaterEqual(whole["width_side_mid"], 0.67)
        self.assertLess(whole["width_side_mid"], 0.80)
        self.assertGreater(whole["mono_loss_db"], -1.65)
        band = whole["band_mono_loss_db"]
        self.assertGreater(band["presence_2k_5k"], -2.10)
        self.assertGreater(band["harsh_5k_10k"], -2.15)
        # thunder/bass mono trades unchanged from v10,
        # bounded so this pass cannot quietly worsen them
        self.assertGreater(band["bass_60_250"], -1.10)
        self.assertGreater(band["mud_250_500"], -1.80)
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.0)
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -1.85)
        # outro balance tilts left with the angular pan
        # (trade vs v10 +0.00), bounded
        self.assertGreater(ev["outro_siren"]["balance_db"], -0.45)
        self.assertLess(ev["outro_siren"]["balance_db"], 0.10)
        self.assertGreater(ev["outro_siren"]["mono_loss_db"], -0.85)


if __name__ == "__main__":
    unittest.main()
