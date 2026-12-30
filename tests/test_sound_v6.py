"""Sound v6 tests: new metric correctness (synthetic signals
with known properties) + v6 mix gates vs measured v5.

v5 baselines (sound-v5-proof.wav, same suite): LUFS -14.01,
LRA 9.07, TP -1.69, whole correlation 0.044 / width 0.957 /
mono loss -2.82 dB, thunder mono loss -3.50 dB, train -2.94,
rain envelope CV 0.107, rain sub share 0.054, rain air share
0.005, rain harsh share 0.378, rain centroid 2032 Hz, rain
spectral slope -3.54 dB/oct, siren masking proxy mid -1.10 dB
(stem -3.81), footstep presence stem mean +0.77 / min -1.78,
paper HF stem +6.26, RT60 broadband 2.10 s / HF 1.27 s.
Nothing here is ear-verified; the footstep masking PROXY
presence mean/min regressed in v6 (rain-reference variance
rose with grain contrast) while the duck-aware stem ratio
improved -- the stem is gated, the proxy is reported.

Run: python3 -m unittest tests.test_sound_v6 -v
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


class TestMetricV6Synthetic(unittest.TestCase):
    def test_spectral_slope_white_vs_pink(self):
        rng = np.random.default_rng(5)
        white = _stereo(rng.normal(0, 0.3, 4 * SR))
        self.assertAlmostEqual(
            metrics.spectral_slope_db_per_oct(white), 0.0,
            delta=0.6)
        # pink: PSD ~ 1/f via 1/sqrt(f) amplitude shaping
        x = rng.normal(0, 1, 4 * SR)
        spec = np.fft.rfft(x)
        f = np.fft.rfftfreq(len(x), 1 / SR)
        spec[1:] /= np.sqrt(f[1:])
        pink = _stereo(np.fft.irfft(spec, len(x)))
        self.assertAlmostEqual(
            metrics.spectral_slope_db_per_oct(pink), -3.01,
            delta=0.6)

    def test_spectral_flatness_tone_vs_noise(self):
        rng = np.random.default_rng(6)
        t = np.arange(2 * SR) / SR
        tone = _stereo(0.5 * np.sin(2 * np.pi * 1000 * t))
        noise = _stereo(rng.normal(0, 0.3, 2 * SR))
        self.assertLess(metrics.spectral_flatness(tone), 0.05)
        self.assertGreater(metrics.spectral_flatness(noise), 0.3)

    def test_envelope_texture_steady_vs_gated(self):
        rng = np.random.default_rng(7)
        steady = _stereo(rng.normal(0, 0.3, 4 * SR))
        gate = (np.sin(2 * np.pi * 9 * np.arange(4 * SR) / SR)
                > 0).astype(float)
        gated = _stereo(rng.normal(0, 0.3, 4 * SR)
                        * (0.15 + 0.85 * gate))
        self.assertLess(
            metrics.transient(steady)["envelope_cv"], 0.12)
        self.assertGreater(
            metrics.transient(gated)["envelope_cv"], 0.4)
        self.assertGreater(
            metrics.transient(gated)["modulation_share_4_25hz"],
            metrics.transient(steady)["modulation_share_4_25hz"])

    def test_band_mono_loss_locates_cancellation(self):
        rng = np.random.default_rng(8)
        t = np.arange(2 * SR) / SR
        bass = 0.4 * np.sin(2 * np.pi * 100 * t)
        mid = 0.2 * rng.normal(0, 1, 2 * SR)
        # bass antiphase (cancels in mono), mid identical
        seg = np.column_stack([bass + mid, -bass + mid])
        loss = metrics.band_mono_loss_db(seg)
        self.assertLess(loss["bass_60_250"], -15.0)
        self.assertGreater(loss["presence_2k_5k"], -1.0)


class TestSoundV6Mix(unittest.TestCase):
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

    def test_loudness_target_kept(self):
        # demo mux loudnorm target is -14 LUFS / -1 dBTP; the
        # in-render normalisation must keep landing there
        self.assertAlmostEqual(self.rep["integrated_lufs"], -14.0,
                               delta=0.35)
        self.assertLessEqual(self.rep["true_peak_dbtp"], -1.0)
        self.assertGreaterEqual(self.rep["lra_lu"], 8.5)  # v5 9.07
        self.assertLessEqual(self.rep["lra_lu"], 11.0)
        self.assertEqual(self.rep["clipped_samples"], 0)

    def test_all_quality_gates_pass(self):
        gates = metrics.quality_gates(self.rep)
        failed = {k: v for k, v in gates.items() if not v["pass"]}
        self.assertEqual(failed, {})

    def test_mono_compatibility_improved(self):
        ev = self.rep["events"]
        # v5: thunder -3.50, train -2.94, whole -2.82 dB
        self.assertGreater(ev["thunder"]["mono_loss_db"], -2.2)
        self.assertGreater(ev["train_pass"]["mono_loss_db"], -2.5)
        self.assertGreater(self.rep["whole"]["mono_loss_db"], -2.0)
        # width narrowed from 0.957 but the street is not mono
        self.assertLess(self.rep["whole"]["width_side_mid"], 0.80)
        self.assertGreater(self.rep["whole"]["width_side_mid"], 0.45)
        self.assertGreater(self.rep["whole"]["correlation"], 0.20)
        # paper still reads close/narrow vs thunder wide
        self.assertGreater(ev["paper"]["correlation"],
                           ev["thunder"]["correlation"] + 0.35)

    def test_rain_texture_and_spectral_shape(self):
        rain = self.rep["events"]["rain_ref"]
        self.assertGreater(rain["envelope_cv"], 0.12)     # v5 .107
        self.assertLess(rain["sub_share"], 0.040)         # v5 .054
        self.assertGreater(
            rain["band_shares"]["air_10k_16k"], 0.007)    # v5 .005
        self.assertLess(rain["harsh_share"], 0.40)        # v5 .378
        self.assertLess(rain["centroid_hz"], 2200)        # v5 2032
        self.assertGreater(rain["spectral_slope_db_oct"], -4.2)
        self.assertLess(rain["spectral_slope_db_oct"], -3.2)

    def test_event_clarity_improved(self):
        proxy = self.rep["masking_proxy_db"]
        stems = self.rep["masking_stems_db"]
        # siren no longer buried: v5 proxy -1.10, stem -3.81 dB
        self.assertGreater(proxy["outro_siren"]["mid_500_2k"], -0.5)
        self.assertGreater(stems["outro_siren"]["mid_500_2k"], -1.0)
        # footsteps vs ducked bed: v5 stem mean +0.77, min -1.78
        self.assertGreater(
            stems["footsteps_mean"]["presence_2k_5k"], 1.0)
        self.assertGreater(
            stems["footsteps_min"]["presence_2k_5k"], -1.6)
        # paper crinkle: v5 stem +6.26, proxy +4.02 dB
        self.assertGreater(stems["paper"]["harsh_5k_10k"], 5.5)
        self.assertGreater(proxy["paper"]["harsh_5k_10k"], 3.8)

    def test_reverb_shorter_alley(self):
        rev = self.rep["reverb"]
        self.assertLess(rev["rt60_broadband_s"], 2.0)     # v5 2.10
        self.assertLess(rev["rt60_by_band_s"]["5000_11000"], 1.2)
        self.assertLess(rev["rt60_by_band_s"]["5000_11000"],
                        rev["rt60_by_band_s"]["90_420"])

    def test_thunder_sub_still_support_only(self):
        self.assertLessEqual(self.rep["thunder_sub_share"], 0.25)
        self.assertLess(self.rep["thunder_crack_sub_share"], 0.25)
        self.assertLess(self.rep["events"]["thunder"]["mud_share"],
                        0.23)


if __name__ == "__main__":
    unittest.main()
