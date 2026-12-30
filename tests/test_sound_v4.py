"""Sound v4 regression tests: alley reverb, event-tied width,
rain roof/street layers, material footsteps, distant siren,
Doppler direction, and in-render -14 LUFS loudness.

Thresholds from FFT/loudness measurements of the v4 render vs
the v3 baseline (v3: -16.13 LUFS own-meter / -16.71 ffmpeg
loudnorm input_i, LRA 9.1 LU ebur128, TP -2.4 dBFS; v4:
-14.0 LUFS own-meter and ebur128, LRA 5.9, TP -1.8). Nothing
here is ear-verified; these guard measured properties only.

Run: python3 -m unittest tests.test_sound_v4 -v
"""
import inspect
import unittest

import numpy as np

from audio.sound_design import (PEAK_CAP, SR, TARGET_LUFS,
                                alley_impulse_response,
                                integrated_lufs, render_soundtrack,
                                write_wav)
from scene.props import PAPER_T, THUNDER_T, footfall_times


def _power(buf, t0, t1):
    seg = buf[int(t0 * SR):int(t1 * SR)].astype(np.float64)
    mono = seg.mean(axis=1)
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) ** 2
    freqs = np.fft.rfftfreq(len(mono), 1 / SR)
    return seg, spec, freqs


def _corr(buf, t0, t1):
    seg = buf[int(t0 * SR):int(t1 * SR)].astype(np.float64)
    return float(np.corrcoef(seg[:, 0], seg[:, 1])[0, 1])


class TestSoundV4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buf = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))

    # ---- API compatibility with props_sound_demo ----------------
    def test_api_unchanged(self):
        sig = inspect.signature(render_soundtrack)
        self.assertEqual(list(sig.parameters),
                         ["duration", "walk_spans", "seed"])
        self.assertEqual(sig.parameters["duration"].default, 14.0)
        self.assertTrue(callable(write_wav))

    def test_deterministic(self):
        again = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))
        self.assertTrue(np.array_equal(self.buf, again))

    # ---- loudness / dynamics ------------------------------------
    def test_integrated_loudness_minus14(self):
        # own BS.1770 meter; ebur128 agreed (-14.0) on the proof
        # wav, ffmpeg loudnorm input_i reads ~0.5 LU lower
        self.assertAlmostEqual(integrated_lufs(self.buf),
                               TARGET_LUFS, delta=0.35)

    def test_peak_and_true_peak_headroom(self):
        peak = float(np.abs(self.buf).max())
        self.assertLessEqual(peak, PEAK_CAP + 1e-6)
        self.assertGreater(peak, 0.60)      # not over-attenuated
        self.assertEqual(int((np.abs(self.buf) > 0.79).sum()), 0)
        # 4x FFT-oversampled true-peak estimate under -1 dBTP
        x = self.buf.astype(np.float64)
        spec = np.fft.rfft(x, axis=0)
        up = np.fft.irfft(spec, 4 * len(x), axis=0) * 4
        self.assertLess(float(np.abs(up).max()), 0.891)

    def test_dynamic_range_not_crushed(self):
        # short-term (400 ms) RMS spread: v3 p95-p10 = 12.6 dB,
        # v4 = 9.8 dB after the loudness lift; floor guards
        # against a future "just compress harder" regression
        x = self.buf.astype(np.float64)
        win, hop = int(0.4 * SR), int(0.1 * SR)
        st = [20 * np.log10(np.sqrt((x[i:i + win] ** 2).mean()))
              for i in range(0, len(x) - win, hop)]
        p10, p95 = np.percentile(st, [10, 95])
        self.assertGreater(p95 - p10, 7.0)
        # v8: deeper macro arc intentionally widened spread to
        # 14.5 dB (LRA 9.51, gates pass); ceiling guards extremes
        self.assertLess(p95 - p10, 15.5)

    def test_short_render_skips_loudness_lift(self):
        short = render_soundtrack(3.0, ((0.0, 3.0),), seed=5)
        rms = float(np.sqrt((short.astype(np.float64) ** 2).mean()))
        self.assertLess(rms, 0.09)   # rain bed, not crushed to -14

    # ---- alley IR ------------------------------------------------
    def test_ir_energy_and_cross_terms(self):
        irs = alley_impulse_response(11)
        self.assertEqual(irs.shape[0:2], (2, 2))
        for ch in (0, 1):
            direct = float((irs[ch, ch] ** 2).sum())
            cross = float((irs[1 - ch, ch] ** 2).sum())
            self.assertAlmostEqual(direct, 1.0, delta=0.02)
            self.assertLess(cross, 0.55 * direct)   # measured 0.31
            self.assertGreater(cross, 0.10 * direct)
        self.assertTrue(np.array_equal(irs,
                                       alley_impulse_response(11)))

    def test_ir_hf_decays_faster_than_lf(self):
        ir = alley_impulse_response(11)[0, 0]

        def band_db(x, lo, hi):
            spec = np.abs(np.fft.rfft(
                x * np.hanning(len(x)))) ** 2
            f = np.fft.rfftfreq(len(x), 1 / SR)
            return 10 * np.log10(spec[(f >= lo) & (f < hi)].sum())

        early = ir[:int(0.25 * SR)]
        late = ir[int(0.8 * SR):int(1.4 * SR)]
        lf_drop = band_db(early, 90, 420) - band_db(late, 90, 420)
        hf_drop = band_db(early, 5000, 11000) \
            - band_db(late, 5000, 11000)
        # measured: LF -7.9 dB late/early, HF -25.9 dB
        self.assertGreater(hf_drop, lf_drop + 8.0)

    def test_ir_early_wall_taps(self):
        ir = alley_impulse_response(11)[0, 0]
        share = float((ir[int(0.010 * SR):int(0.090 * SR)] ** 2).sum()
                      / (ir ** 2).sum())
        self.assertGreater(share, 0.15)      # measured 0.31

    # ---- event-tied width / mono compatibility -------------------
    def test_width_opens_for_thunder_narrows_for_paper(self):
        thunder_corr = _corr(self.buf, THUNDER_T + 0.13,
                             THUNDER_T + 1.13)
        paper_corr = _corr(self.buf, PAPER_T, PAPER_T + 0.85)
        # measured: thunder -0.06, paper 0.69
        self.assertGreater(paper_corr, thunder_corr + 0.35)
        # but never so wide it cancels in mono fold-down
        self.assertGreater(thunder_corr, -0.35)
        self.assertGreater(_corr(self.buf, 3.8, 4.8), -0.35)

    def test_thunder_tail_filled_by_reverb(self):
        def rms(t0, t1):
            seg = self.buf[int(t0 * SR):int(t1 * SR)]
            return float(np.sqrt((seg.astype(np.float64) ** 2)
                                 .mean()))
        # rolling + alley tail 1.5-3 s after the crack stays well
        # over the pre-thunder rain (v4 ratio ~2.1)
        self.assertGreater(rms(THUNDER_T + 1.5, THUNDER_T + 3.0),
                           rms(THUNDER_T - 1.2, THUNDER_T - 0.2)
                           * 1.5)

    # ---- rain layers ---------------------------------------------
    def test_roof_resonance_mode_present(self):
        _, spec, f = _power(self.buf, 7.3, 8.4)
        peak = spec[(f > 311) & (f < 323)].max()
        neigh = np.median(spec[(f > 227) & (f < 407)])
        self.assertGreater(peak / neigh, 5.0)   # measured 9.9

    def test_rain_street_body(self):
        _, spec, f = _power(self.buf, 7.3, 8.4)
        total = spec[(f >= 20) & (f < 16000)].sum()
        share = spec[(f >= 260) & (f < 1900)].sum() / total
        self.assertGreater(share, 0.30)         # street+wash body

    # ---- city / siren --------------------------------------------
    def test_distant_siren_present_but_subtle(self):
        _, spec, f = _power(self.buf, 12.6, 13.6)
        band = (f > 450) & (f < 950)
        prominence = spec[band].max() / np.median(spec[band])
        self.assertGreater(prominence, 18.0)    # v4 28.7, v3 10.7
        seg = self.buf[int(12.6 * SR):int(13.6 * SR)]
        rms_db = 20 * np.log10(float(np.sqrt(
            (seg.astype(np.float64) ** 2).mean())))
        self.assertLess(rms_db, -17.0)          # under the rain bed

    # ---- train Doppler -------------------------------------------
    def test_rail_tone_doppler_direction(self):
        def peak_freq(t0, t1):
            _, spec, f = _power(self.buf, t0, t1)
            band = (f > 850) & (f < 1050)
            return float(f[band][np.argmax(spec[band])])
        # measured approach 1002 Hz vs recede 973 Hz (940 Hz rail
        # sing +/- Doppler, pulled by clack partials)
        self.assertGreater(peak_freq(2.6, 3.4),
                           peak_freq(5.4, 6.2) + 10)

    # ---- footstep materials --------------------------------------
    def test_footstep_material_variation(self):
        cents = []
        for ft in footfall_times(0.0, 5.0):
            if ft < 0.05:
                continue
            _, spec, f = _power(self.buf, ft, ft + 0.25)
            band = (f > 60) & (f < 12000)
            cents.append(float((f[band] * spec[band]).sum()
                               / spec[band].sum()))
        # v4 centroid std 318 Hz across surfaces, v3 208 Hz
        self.assertGreater(float(np.std(cents)), 250.0)


if __name__ == "__main__":
    unittest.main()
