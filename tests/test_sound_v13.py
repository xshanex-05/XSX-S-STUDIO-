"""Sound v13 tests: siren presence / outro balance / mono.

v12 baselines (same suite, sound-v13-metrics.json before_v12
from the v12 proof wav; stem values from the v12 metrics):
LUFS -14.01, TP -1.75 dBTP, LRA 9.47, width 0.676, whole
mono -1.64 dB, thunder mono -1.88, train mono -1.76,
presence/harsh band mono -2.02/-2.08, outro balance
-0.11 dB, outro mono -0.66 dB, siren proxy mid +0.83 /
presence -1.05 / harsh -1.75 (stem +1.19 / -0.49),
footstep presence proxy mean/min +2.40 / +1.43
(stem +4.19 / +2.52).
NOTE on sign: balance_db is 10*log10(L/R), so -0.11 dB is
RIGHT-heavy.  Outro window metrics include walk-off
footsteps and horn tail, not the siren alone.
v13 measured: LUFS -14.01, TP -1.76, LRA 9.38, width
0.667, whole mono -1.60, thunder mono -1.85, train mono
-1.69, presence/harsh band mono -1.93/-1.98, outro
balance -0.03 dB, outro mono -0.67 dB, siren proxy
+0.73 / -0.66 / -1.90 (stem +1.34 / +0.44), footstep
presence proxy +2.59 / +1.81 (stem +4.56 / +2.61).
Full values in sound-v13-metrics.json; bounds below sit
between v12 and the v13 measurement where v13 improved,
and bound the trades where it did not.  Trades, reported
not hidden: width and LRA both fall a little, the siren
mid STEM rises pre-master while its mid proxy falls, the
presence proxy is still below the rain reference, and
grate material contrast narrows further toward asphalt.
The weakest-step proxy minimum moves from the 12.08 s
grate step (+1.43 in v12, +1.96 in v13) to the 10.87 s
thunder-tail step (+1.81); the stem minimum is the
1.81 s intro asphalt step and itself rises this pass.
Nothing here is ear-verified.

Run: python3 -m unittest tests.test_sound_v13 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


class TestSoundV13Mix(unittest.TestCase):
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

    def test_true_peak_and_dynamics(self):
        # TP held at v12 (-1.75 -> -1.76 dBTP); LRA trades
        # 9.47 -> 9.38 LU for the louder outro, bounded so
        # dynamics cannot quietly flatten further
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.65)
        self.assertGreaterEqual(self.rep["lra_lu"], 9.30)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)

    def test_outro_balance_completed_pass(self):
        ev = self.rep["events"]
        # v12 -0.11 dB (right-heavy; see module docstring)
        # -> v13 -0.03: closest approach, fade tail and
        # asymmetric pan extents complete the crossing
        self.assertGreater(ev["outro_siren"]["balance_db"], -0.08)
        self.assertLess(ev["outro_siren"]["balance_db"], 0.08)
        # whole-file balance centred, outro mono held
        self.assertLess(abs(self.rep["whole"]["balance_db"]), 0.10)
        self.assertGreater(ev["outro_siren"]["mono_loss_db"], -0.85)

    def test_siren_presence_funded_from_mid(self):
        proxy = self.rep["masking_proxy_db"]["outro_siren"]
        stems = self.rep["masking_stems_db"]["outro_siren"]
        # presence stem v12 -0.49 -> v13 +0.44 and proxy
        # -1.05 -> -0.66: 3rd/4th opening plus a new
        # prox-riding 5th harmonic, funded by trimming
        # fundamental/2nd/noise, not by broadband gain.
        # Proxy still below the rain reference: nearer,
        # not near, and bounded above so it cannot jump
        # into a story beat unnoticed
        self.assertGreater(stems["presence_2k_5k"], 0.20)
        self.assertGreater(proxy["presence_2k_5k"], -0.85)
        self.assertLess(proxy["presence_2k_5k"], -0.40)
        # mid proxy falls +0.83 -> +0.73 (more distant in
        # the mix, under the +1.15 cap carried since v7);
        # mid stem rises +1.19 -> +1.34 pre-master, bounded
        self.assertGreater(proxy["mid_500_2k"], 0.60)
        self.assertLess(proxy["mid_500_2k"], 0.90)
        self.assertGreater(stems["mid_500_2k"], 1.10)
        self.assertLess(stems["mid_500_2k"], 1.50)
        # harsh falls as the noise breath trims
        self.assertLess(proxy["harsh_5k_10k"], -1.80)

    def test_footsteps_and_paper_not_buried(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        # weakest-step proxy v12 +1.43 -> v13 +1.81 and,
        # unlike v12, the stem minimum itself rises
        # +2.52 -> +2.61 (presence slap up for all
        # materials, grate floors up): bounded below so
        # the step cannot quietly get buried while the
        # proxy flatters it
        self.assertGreater(
            proxy["footsteps_min"]["presence_2k_5k"], 1.60)
        self.assertGreater(
            proxy["footsteps_mean"]["presence_2k_5k"], 2.45)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], 2.55)
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 4.35)
        # paper is before the siren; stem unchanged
        self.assertGreater(stems["paper"]["harsh_5k_10k"], 6.5)

    def test_width_mono_trades_bounded(self):
        whole = self.rep["whole"]
        ev = self.rep["events"]
        # mono improves v12 -1.64 -> v13 -1.60 dB whole,
        # thunder -1.88 -> -1.85, train -1.76 -> -1.69,
        # presence/harsh band mono -2.02/-2.08 ->
        # -1.93/-1.98; width trades 0.676 -> 0.667,
        # bounded below (gate is 0.62) so the street
        # cannot quietly narrow to buy mono
        self.assertGreaterEqual(whole["width_side_mid"], 0.65)
        self.assertLess(whole["width_side_mid"], 0.80)
        self.assertGreater(whole["mono_loss_db"], -1.63)
        band = whole["band_mono_loss_db"]
        self.assertGreater(band["presence_2k_5k"], -2.00)
        self.assertGreater(band["harsh_5k_10k"], -2.05)
        self.assertGreater(band["bass_60_250"], -1.05)
        self.assertGreater(band["mud_250_500"], -1.70)
        self.assertGreater(ev["thunder"]["mono_loss_db"], -1.90)
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -1.75)
        self.assertGreater(ev["intro_steps"]["mono_loss_db"], -1.10)


if __name__ == "__main__":
    unittest.main()
