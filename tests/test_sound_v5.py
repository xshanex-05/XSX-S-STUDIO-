"""Sound v5 tests: ear-proof metric suite correctness (synthetic
signals with known properties) + v5 mix gates vs measured v4.

v4 baselines (proof wav, same suite): LUFS -14.0, LRA 5.75 own
meter (5.9 ffmpeg ebur128), TP -1.71, RT60 broadband 3.44 s,
rain harsh share 0.432, thunder mud 0.258, thunder crack sub
share 0.328, paper HF masking proxy +3.0 dB, footstep presence
masking mean +3.4 dB (train-overlap steps included there; the
v5 test windows exclude the train, so thresholds are set from
the v5 measurement with margin, not by direct subtraction).
Nothing here is ear-verified.

Run: python3 -m unittest tests.test_sound_v5 -v
"""
import inspect
import unittest

import numpy as np

from audio import metrics
from audio.make_proof_v5 import footfall_windows
from audio.sound_design import (SR, alley_impulse_response,
                                render_soundtrack,
                                render_soundtrack_stems, write_wav)


def _stereo(mono):
    return np.column_stack([mono, mono])


class TestMetricSuiteSynthetic(unittest.TestCase):
    def test_band_shares_pure_tone(self):
        t = np.arange(SR) / SR
        seg = _stereo(0.5 * np.sin(2 * np.pi * 1000 * t))
        shares = metrics.band_shares(seg)
        self.assertGreater(shares["mid_500_2k"], 0.95)
        self.assertLess(shares["sub_20_60"], 0.01)
        self.assertAlmostEqual(sum(shares.values()), 1.0, delta=0.02)

    def test_stereo_mono_and_antiphase(self):
        rng = np.random.default_rng(1)
        x = rng.normal(0, 0.3, SR)
        mono = metrics.stereo(_stereo(x))
        self.assertAlmostEqual(mono["correlation"], 1.0, places=6)
        self.assertAlmostEqual(mono["width_side_mid"], 0.0, places=6)
        anti = metrics.stereo(np.column_stack([x, -x]))
        self.assertAlmostEqual(anti["correlation"], -1.0, places=6)
        self.assertLess(anti["mono_loss_db"], -40.0)

    def test_crest_sine_vs_impulse(self):
        t = np.arange(SR) / SR
        sine = metrics.transient(_stereo(np.sin(2 * np.pi * 440 * t)))
        self.assertAlmostEqual(sine["crest_db"], 3.01, delta=0.1)
        imp = np.zeros(SR); imp[::4800] = 1.0
        self.assertGreater(metrics.transient(_stereo(imp))["crest_db"],
                           25.0)

    def test_rt60_exponential_decay(self):
        # noise * exp(-t/tau): energy decays exp(-2t/tau), so
        # RT60 = tau * ln(1000) ~ 6.91*tau; tau=0.2 -> 1.38 s
        rng = np.random.default_rng(2)
        t = np.arange(2 * SR) / SR
        ir = rng.normal(0, 1, len(t)) * np.exp(-t / 0.2)
        self.assertAlmostEqual(metrics.rt60_estimate(ir), 1.38,
                               delta=0.25)

    def test_lra_constant_vs_two_level(self):
        rng = np.random.default_rng(3)
        flat = _stereo(rng.normal(0, 0.2, 14 * SR))
        self.assertLess(metrics.loudness_range(flat)["lra_lu"], 1.0)
        two = flat.copy()
        two[:7 * SR] *= 0.1                    # -20 dB first half
        self.assertGreater(metrics.loudness_range(two)["lra_lu"], 8.0)

    def test_true_peak_and_loudness_sine(self):
        t = np.arange(4 * SR) / SR
        buf = _stereo(0.5 * np.sin(2 * np.pi * 1000 * t))
        self.assertAlmostEqual(metrics.true_peak_dbtp(buf), -6.02,
                               delta=0.15)
        rep = metrics.full_report(buf, events={"a": (0.0, 4.0)})
        self.assertEqual(rep["clipped_samples"], 0)
        self.assertGreater(rep["integrated_lufs"], -12.0)
        self.assertLess(rep["integrated_lufs"], -3.0)

    def test_masking_proxy_known_ratio(self):
        rng = np.random.default_rng(4)
        bed = rng.normal(0, 0.05, 8 * SR)
        buf = _stereo(bed)
        t = np.arange(SR) / SR
        buf[6 * SR:7 * SR] += _stereo(
            0.3 * np.sin(2 * np.pi * 6000 * t))   # loud HF event
        m = metrics.masking_proxy(buf, (6.0, 7.0), (1.0, 2.0))
        self.assertGreater(m["harsh_5k_10k"], 10.0)
        quiet = metrics.masking_proxy(buf, (3.0, 4.0), (1.0, 2.0))
        self.assertAlmostEqual(quiet["harsh_5k_10k"], 0.0, delta=2.0)


class TestSoundV5Mix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buf, cls.stems = render_soundtrack_stems(
            14.0, ((0.0, 5.0), (10.5, 14.0)))
        cls.rep = metrics.full_report(
            cls.buf, irs=alley_impulse_response(11),
            footfall_windows=footfall_windows(), stems=cls.stems)

    def test_api_unchanged(self):
        sig = inspect.signature(render_soundtrack)
        self.assertEqual(list(sig.parameters),
                         ["duration", "walk_spans", "seed"])
        self.assertTrue(callable(write_wav))

    def test_deterministic(self):
        again = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))
        self.assertTrue(np.array_equal(self.buf, again))

    def test_loudness_kept_dynamics_restored(self):
        self.assertAlmostEqual(self.rep["integrated_lufs"], -14.0,
                               delta=0.35)
        # v4 LRA 5.75 own-meter; gate is >= 7.0, expect ~8-9.5
        self.assertGreaterEqual(self.rep["lra_lu"], 7.5)
        self.assertLessEqual(self.rep["lra_lu"], 11.0)
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.0)
        self.assertEqual(self.rep["clipped_samples"], 0)

    def test_all_quality_gates_pass(self):
        gates = metrics.quality_gates(self.rep)
        failed = {k: v for k, v in gates.items() if not v["pass"]}
        self.assertEqual(failed, {})

    def test_reverb_is_alley_not_hall(self):
        rev = self.rep["reverb"]
        self.assertLess(rev["rt60_broadband_s"], 2.6)   # v4 3.44
        bands = rev["rt60_by_band_s"]
        self.assertLess(bands["5000_11000"], bands["90_420"])

    def test_harshness_and_mud_down(self):
        ev = self.rep["events"]
        self.assertLess(ev["rain_ref"]["harsh_share"], 0.40)  # v4 .432
        self.assertLess(ev["rain_ref"]["centroid_hz"], 2200)  # v4 2331
        self.assertLess(ev["thunder"]["mud_share"], 0.23)     # v4 .258

    def test_thunder_sub_is_support_only(self):
        self.assertLessEqual(self.rep["thunder_sub_share"], 0.25)
        # first 0.5 s of the strike: v4 0.328
        self.assertLess(self.rep["thunder_crack_sub_share"], 0.27)

    def test_masking_proxy_improved(self):
        m = self.rep["masking_proxy_db"]
        self.assertGreater(m["paper"]["harsh_5k_10k"], 3.4)  # v4 3.0
        excess = self.rep["masking_excess_db"]
        # event-only excess: v4 paper HF ~0.0 dB
        self.assertGreater(excess["paper"]["harsh_5k_10k"], 1.5)
        # stem ratios see the rain duck the proxy cannot
        stems = self.rep["masking_stems_db"]
        self.assertGreater(stems["paper"]["harsh_5k_10k"], 0.0)
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], -3.0)

    def test_mono_compatibility(self):
        for name, ev in self.rep["events"].items():
            self.assertGreater(ev["correlation"], -0.35, name)
        # width still opens for thunder vs paper
        self.assertGreater(
            self.rep["events"]["paper"]["correlation"],
            self.rep["events"]["thunder"]["correlation"] + 0.35)


if __name__ == "__main__":
    unittest.main()
