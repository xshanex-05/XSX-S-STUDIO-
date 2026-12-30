"""Props + sound design regression tests.

Run: python3 -m unittest tests.test_props_sound -v
"""
import math
import unittest

import numpy as np

from audio.sound_design import SR, render_soundtrack
from scene.props import (PAPER_T, THUNDER_T, TRAIN_END, TRAIN_START,
                         footfall_times, lightning_intensity,
                         prop_meshes, train_x)


class TestProps(unittest.TestCase):
    def test_train_crosses_frame(self):
        self.assertLess(train_x(TRAIN_START - 0.1), -10)
        self.assertAlmostEqual(train_x((TRAIN_START + TRAIN_END) / 2),
                               0.0, places=6)
        self.assertGreater(train_x(TRAIN_END + 0.1), 10)

    def test_lightning_only_at_thunder(self):
        self.assertEqual(lightning_intensity(THUNDER_T - 0.5), 0.0)
        self.assertGreater(lightning_intensity(THUNDER_T + 0.02), 0.7)
        self.assertLess(lightning_intensity(THUNDER_T + 2.0), 0.05)

    def test_footfalls_match_walk_phase(self):
        times = footfall_times(0.0, 5.0)
        self.assertGreater(len(times), 6)
        for t in times:
            frac = (5.2 * t / math.pi) % 1.0
            self.assertLess(min(frac, 1.0 - frac), 1e-6)

    def test_prop_meshes_animated_and_named(self):
        a = prop_meshes(time=3.5, scroll=4.0)
        b = prop_meshes(time=4.5, scroll=5.5)
        names = {m.name for m in a}
        for expected in ("train-car", "flying-car", "lantern-glass",
                         "steam", "puddle-ripple", "crate"):
            self.assertIn(expected, names)
        # train moved between the two times
        def train_cx(meshes):
            cars = [m for m in meshes if m.name == "train-car"]
            return float(np.mean([m.verts[:, 0].mean()
                                  for m in cars]))
        self.assertGreater(train_cx(b), train_cx(a) + 3.0)


class TestSoundDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buf = render_soundtrack(14.0, ((0.0, 5.0), (10.5, 14.0)))

    def test_shape_and_levels(self):
        self.assertEqual(self.buf.shape, (14 * SR, 2))
        self.assertLess(float(np.abs(self.buf).max()), 1.0)
        rms = float(np.sqrt((self.buf ** 2).mean()))
        self.assertGreater(rms, 0.03)   # rain bed present
        self.assertLess(rms, 0.25)

    def _rms(self, t0, t1):
        seg = self.buf[int(t0 * SR):int(t1 * SR)]
        return float(np.sqrt((seg ** 2).mean()))

    def test_train_pass_louder_than_quiet(self):
        self.assertGreater(self._rms(3.8, 4.8),
                           self._rms(0.2, 1.2) * 1.4)

    def test_thunder_after_flash(self):
        self.assertGreater(self._rms(THUNDER_T + 0.2, THUNDER_T + 1.2),
                           self._rms(THUNDER_T - 1.2, THUNDER_T - 0.2)
                           * 1.5)

    def test_paper_rustle_present(self):
        # high-frequency energy jumps at the grip moment
        def hf(t0, t1):
            seg = self.buf[int(t0 * SR):int(t1 * SR), 0]
            return float(np.sqrt((np.diff(seg) ** 2).mean()))
        self.assertGreater(hf(PAPER_T, PAPER_T + 0.25),
                           hf(PAPER_T - 0.6, PAPER_T - 0.35))

    def test_peak_headroom_for_loudnorm(self):
        # peak capped well under 0 dBFS so loudnorm to -14 LUFS
        # gains up instead of crushing the thunder/train peaks
        self.assertLess(float(np.abs(self.buf).max()), 0.85)

    def test_train_pans_left_to_right(self):
        def ch_rms(t0, t1, ch):
            seg = self.buf[int(t0 * SR):int(t1 * SR), ch]
            return float(np.sqrt((seg ** 2).mean()))
        self.assertGreater(ch_rms(2.4, 3.4, 0), ch_rms(2.4, 3.4, 1))
        self.assertGreater(ch_rms(5.2, 6.2, 1), ch_rms(5.2, 6.2, 0))

    def test_rain_stereo_width(self):
        seg = self.buf[int(7.4 * SR):int(8.4 * SR)].astype(np.float64)
        corr = float(np.corrcoef(seg[:, 0], seg[:, 1])[0, 1])
        self.assertLess(corr, 0.75)   # decorrelated, not mono hiss

    def test_thunder_echo_tail(self):
        # rolling tail still audible seconds after the crack
        self.assertGreater(self._rms(THUNDER_T + 2.2, THUNDER_T + 3.2),
                           self._rms(THUNDER_T - 1.2, THUNDER_T - 0.2)
                           * 1.15)

    def test_deterministic_and_short_duration(self):
        a = render_soundtrack(3.0, ((0.0, 3.0),), seed=5)
        b = render_soundtrack(3.0, ((0.0, 3.0),), seed=5)
        self.assertEqual(a.shape, (3 * SR, 2))
        self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()
