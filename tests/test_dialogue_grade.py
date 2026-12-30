"""H4 grade + H5 Burmese viseme timing (synthetic audio only)."""
import unittest

import numpy as np
from PIL import Image

from animation.dialogue_timing import (align_to_wav, build_timeline,
                                       burmese_unicode_to_phonemes)
from animation.h5_proof import LINES, SYNTH_SPANS, face_from_timeline, \
    synth_wav
from rendering.grade import contact_shadow_mesh, final_grade, \
    neon_bloom, split_tone


class TestBurmeseVisemes(unittest.TestCase):
    def test_unicode_parser_labials_and_round_vowels(self):
        # မြို့ = m + ow (round), လူ = l + uw, ဘူး = b + uw
        ph = burmese_unicode_to_phonemes("မြို့လူဘူး")
        self.assertIn("M", ph)
        self.assertIn("OW", ph)
        self.assertIn("UW", ph)
        self.assertIn("B", ph)

    def test_script_timeline_viseme_variety(self):
        tl = build_timeline([{"text": l, "lang": "my"}
                             for l in LINES], fps=30)
        vis = {s.viseme for s in tl.segments}
        # readable speech needs closures + round + open shapes
        self.assertTrue({"MBP", "O", "U", "A"} <= vis)
        self.assertGreater(tl.duration, 3.0)

    def test_synthetic_alignment_lands_on_spans(self):
        tl = build_timeline([{"text": l, "lang": "my"}
                             for l in LINES], fps=30)
        synth_wav("/tmp/h5_test_synth.wav")
        aligned, report = align_to_wav(
            tl, wav_path="/tmp/h5_test_synth.wav")
        self.assertTrue(report["aligned"], report)
        self.assertEqual(len(report["spans"]), len(SYNTH_SPANS))
        for (a, b), (ea, eb) in zip(report["spans"], SYNTH_SPANS):
            self.assertAlmostEqual(a, ea, delta=0.15)
            self.assertAlmostEqual(b, eb, delta=0.15)
        # mouth actually moves during speech, rests in the gap
        jaw_speech = max(aligned.jaw_at(t / 30)
                         for t in range(30, 75))
        self.assertGreater(jaw_speech, 0.25)
        st = face_from_timeline(aligned, 1.2)
        self.assertGreater(st.mouth_open + st.lip_round, 0.05)


class TestGrade(unittest.TestCase):
    def test_bloom_only_brightens(self):
        img = Image.new("RGB", (120, 90), (20, 26, 40))
        px = img.load()
        for x in range(50, 70):
            for y in range(35, 55):
                px[x, y] = (255, 180, 90)
        out = np.asarray(neon_bloom(img)).astype(int)
        base = np.asarray(img).astype(int)
        self.assertTrue((out >= base - 1).all())
        self.assertGreater(out[45, 45].sum(), base[45, 45].sum())

    def test_split_tone_and_final_grade_shape(self):
        img = Image.new("RGB", (64, 48), (120, 110, 100))
        self.assertEqual(split_tone(img).size, (64, 48))
        self.assertEqual(final_grade(img).size, (64, 48))

    def test_contact_shadow_grounded(self):
        m = contact_shadow_mesh()
        self.assertTrue(np.allclose(m.verts[:, 1], 0.006))
        self.assertGreater(len(m.faces), 50)


if __name__ == "__main__":
    unittest.main()
