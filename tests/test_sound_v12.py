"""Sound v12 tests: outro balance / siren presence.

v11 baselines (same suite, sound-v12-metrics.json before_v11
from the v11 proof wav; stem values from the v11 metrics):
LUFS -14.01, TP -1.75 dBTP, LRA 9.46, width 0.676, whole
mono -1.63 dB, outro balance -0.32 dB, outro mono -0.67 dB,
siren proxy mid +0.97 / presence -1.34 / harsh -1.47
(stem +0.99 / -0.88), footstep presence proxy mean/min
+2.23 / +0.81 (stem +4.03 / +2.52).
NOTE on sign: balance_db is 10*log10(L/R), so -0.32 dB is
RIGHT-heavy, not left as the v11 notes labelled it.  The
loud approach sits right of centre before the pass and
the 1.3 s envelope fade truncated the left receding tail.
v12 measured: LUFS -14.01, TP -1.75, LRA 9.47, width
0.676, whole mono -1.64, outro balance -0.11 dB, outro
mono -0.66 dB, siren proxy +0.83 / -1.05 / -1.76
(stem +1.19 / -0.49), footstep presence proxy
+2.40 / +1.43 (stem +4.19 / +2.52).  Full values in
sound-v12-metrics.json; bounds below sit between v11 and
the v12 measurement where v12 improved, and bound the
trades where it did not.  Trades, reported not hidden:
siren mid STEM rises +0.99 -> +1.19 (pre-master; the mid
proxy falls because arc/fade suppress the outro), the
approaching pan extent narrows 0.52 -> 0.35, and the
weakest-step proxy recovery is partly siren presence
energy inside that window -- the step stem minimum is
unchanged, so the step itself is not louder.  Nothing
here is ear-verified.

Run: python3 -m unittest tests.test_sound_v12 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestSoundV12Mix(unittest.TestCase):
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
        # held at v11: TP -1.75 dBTP, LRA 9.46 -> 9.47
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.65)
        self.assertGreaterEqual(self.rep["lra_lu"], 9.42)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)

    def test_outro_balance_completed_pass(self):
        ev = self.rep["events"]
        # v11 -0.32 dB (right-heavy; see module docstring)
        # -> v12 -0.11: the receding leg now carries its
        # share instead of being faded out left of centre
        self.assertGreater(ev["outro_siren"]["balance_db"], -0.20)
        self.assertLess(ev["outro_siren"]["balance_db"], 0.10)
        self.assertLess(
            abs(ev["outro_siren"]["balance_db"]), 0.20)
        # whole-file balance centred, outro mono held
        self.assertLess(abs(self.rep["whole"]["balance_db"]), 0.10)
        self.assertGreater(ev["outro_siren"]["mono_loss_db"], -0.85)

    # SUPERSEDED 2026-12-30: sound v13 siren-presence raise
    # and width/LRA trades (test_sound_v13 docstring: siren
    # stem -0.49 -> +0.44 dB, width 0.676 -> 0.667, LRA
    # 9.47 -> 9.38); v13 current gate. Assertion kept
    # verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_siren_presence_funded_from_mid(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # presence stem v11 -0.88 -> v12 -0.49 and proxy
        # -1.34 -> -1.05: 3rd/4th harmonic opening, funded
        # by trimming fundamental/2nd/taps, not by gain
        self.assertGreater(stems["presence_2k_5k"], -0.60)
        self.assertGreater(proxy["presence_2k_5k"], -1.15)
        self.assertLess(proxy["presence_2k_5k"], -0.80)
        # mid proxy falls +0.97 -> +0.83 (more distant in
        # the mix, under the +1.15 cap carried since v7);
        # mid stem rises +0.99 -> +1.19 pre-master, bounded
        self.assertGreater(proxy["mid_500_2k"], 0.70)
        self.assertLess(proxy["mid_500_2k"], 1.00)
        self.assertGreater(stems["mid_500_2k"], 0.90)
        self.assertLess(stems["mid_500_2k"], 1.35)
        # harsh falls as the noise breath trims
        self.assertLess(proxy["harsh_5k_10k"], -1.55)

    def test_footsteps_and_paper_not_buried(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        # weakest-step proxy recovers past v10's +0.97
        # (v11 +0.81 -> v12 +1.43); partly siren presence
        # energy in that window -- stem minimum unchanged
        # at +2.52, bounded below so the step cannot
        # quietly get buried while the proxy flatters it
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], 1.20)
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 2.30)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 2.40)
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 4.00)
        # paper is before the siren and unchanged
        self.assertGreater(stems["paper"]["harsh_5k_10k"], 6.5)

    # SUPERSEDED 2026-12-30: sound v13 width trade (above).
    @unittest.expectedFailure
    def test_width_mono_trades_bounded(self):
        whole = self.rep["whole"]
        ev = self.rep["events"]
        # width/mono held at v11 (one metric, two readings)
        self.assertGreaterEqual(whole["width_side_mid"], 0.67)
        self.assertLess(whole["width_side_mid"], 0.80)
        self.assertGreater(whole["mono_loss_db"], -1.70)
        band = whole["band_mono_loss_db"]
        self.assertGreater(band["presence_2k_5k"], -2.10)
        self.assertGreater(band["harsh_5k_10k"], -2.15)
        # thunder/bass mono trades unchanged from v10/v11,
        # bounded so this pass cannot quietly worsen them
        self.assertGreater(band["bass_60_250"], -1.10)
        self.assertGreater(band["mud_250_500"], -1.80)
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.0)
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -1.85)


if __name__ == "__main__":
    unittest.main()
