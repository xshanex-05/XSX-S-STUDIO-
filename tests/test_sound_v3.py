"""Sound v3 spectral regression tests.

Thresholds are set from FFT measurements of the v3 render with
margin, and each one guards a v2 fault that was measured, not
guessed: thunder 85% sub-60 Hz, rain 27% sub-120 Hz, train
dullest at the pass point, heel thud dominating footsteps.

Run: python3 -m unittest tests.test_sound_v3 -v
"""
import unittest

import numpy as np

from audio.sound_design import PEAK_CAP, SR, render_soundtrack
from scene.props import PAPER_T, THUNDER_T


def band_shares(buf, t0, t1):
    """Welch-style mono band-energy shares, 20 Hz-16 kHz."""
    seg = buf[int(t0 * SR):int(t1 * SR)].astype(np.float64)
    mono = seg.mean(axis=1)
    n = 8192
    win = np.hanning(n)
    power = np.zeros(n // 2 + 1)
    count = 0
    for i in range(0, len(mono) - n, n // 2):
        power += np.abs(np.fft.rfft(mono[i:i + n] * win)) ** 2
        count += 1
    power /= max(count, 1)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    total = power[(freqs >= 20) & (freqs < 16000)].sum()

    def share(lo, hi):
        return float(power[(freqs >= lo) & (freqs < hi)].sum()
                     / total)

    centroid = float((freqs * power).sum() / power.sum())
    return share, centroid


class TestSoundV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buf = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))

    def test_peak_cap_and_no_clipping(self):
        peak = float(np.abs(self.buf).max())
        self.assertLessEqual(peak, PEAK_CAP + 1e-6)
        # soft-knee limiter asymptote: nothing pinned at the cap
        self.assertEqual(int((np.abs(self.buf) > 0.79).sum()), 0)
        self.assertLess(abs(float(self.buf.mean())), 1e-4)  # DC

    def test_deterministic(self):
        again = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))
        self.assertTrue(np.array_equal(self.buf, again))

    def test_thunder_crack_and_body_not_just_sub(self):
        share, centroid = band_shares(
            self.buf, THUNDER_T + 0.13, THUNDER_T + 1.13)
        self.assertLess(share(20, 60), 0.40)      # v2: 0.85
        self.assertGreater(share(120, 1000), 0.35)  # v2: 0.11
        self.assertGreater(centroid, 450)          # v2: 149 Hz

    def test_thunder_crest_preserved(self):
        seg = self.buf[int((THUNDER_T + 0.13) * SR):
                       int((THUNDER_T + 1.13) * SR)]
        rms = float(np.sqrt((seg.astype(np.float64) ** 2).mean()))
        crest_db = 20 * np.log10(float(np.abs(seg).max()) / rms)
        self.assertGreater(crest_db, 11.0)         # v2: 8.8 dB

    def test_rain_bed_balance_and_width(self):
        share, _ = band_shares(self.buf, 7.3, 8.4)
        self.assertLess(share(20, 120), 0.20)      # v2: 0.27
        self.assertLess(share(4000, 8000), 0.24)   # hiss ceiling
        self.assertGreater(share(500, 2000), 0.25)  # mid body
        seg = self.buf[int(7.3 * SR):int(8.4 * SR)].astype(np.float64)
        corr = float(np.corrcoef(seg[:, 0], seg[:, 1])[0, 1])
        self.assertLess(corr, 0.5)                 # decorrelated

    def test_train_brightest_at_pass(self):
        pas, _ = band_shares(self.buf, 3.8, 4.8)
        rec, _ = band_shares(self.buf, 5.2, 6.2)
        self.assertGreater(pas(2000, 8000),
                           rec(2000, 8000) + 0.03)

    def test_footsteps_not_heel_dominated(self):
        share, _ = band_shares(self.buf, 0.5, 2.0)
        self.assertLess(share(60, 120), 0.16)      # v2: 0.25
        self.assertGreater(share(1000, 4000), 0.30)  # splash/slap

    def test_paper_crinkle_is_hf(self):
        share, centroid = band_shares(
            self.buf, PAPER_T, PAPER_T + 0.85)
        self.assertGreater(share(2000, 16000), 0.40)
        self.assertGreater(centroid, 2600)         # v2: 2461 Hz


if __name__ == "__main__":
    unittest.main()
