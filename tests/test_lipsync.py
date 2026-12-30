"""Lip-sync tests -- SYNTHETIC UNIT TESTS ONLY.

Every WAV here is generated sine/silence in the test itself.  These
prove the plumbing (WAV loading, envelope, shape map, closures,
JSON, CLI).  They are NOT real-voice validation: no owner voice,
no Burmese speech, no acting judgement.  That check still needs a
real take reviewed at phone size.
"""
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from audio import lipsync

RATE = 16000


def synth_wav(path, segments, channels=1, width=2):
    """segments: [(seconds, freq_hz_or_0_for_silence, amplitude)]"""
    samples = []
    for dur, freq, amp in segments:
        for i in range(int(dur * RATE)):
            v = amp * math.sin(2 * math.pi * freq * i / RATE) if freq else 0.0
            samples.append(v)
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(RATE)
        if width == 2:
            frames = b"".join(
                struct.pack("<" + "h" * channels,
                            *([int(max(-1, min(1, v)) * 32767)] * channels))
                for v in samples)
        else:  # 8-bit unsigned
            frames = bytes(int((max(-1, min(1, v)) + 1) * 127.5)
                           for v in samples for _ in range(channels))
        w.writeframes(frames)
    return path


def shapes_in(timeline, t0, t1):
    return [f["shape"] for f in timeline["frames"] if t0 <= f["t"] < t1]


class SyntheticLipsyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "synthetic.wav")

    def analyze(self, segments, **kw):
        synth_wav(self.path, segments, **{k: kw.pop(k) for k in
                                          ("channels", "width") if k in kw})
        return lipsync.analyze(lipsync.load_wav(self.path), **kw)

    def test_silence_is_rest_and_frames_are_40ms(self):
        tl = self.analyze([(0.4, 0, 0.0)])
        self.assertEqual(len(tl["frames"]), 10)          # 0.4s / 40ms
        self.assertTrue(all(s == "REST" for s in shapes_in(tl, 0, 0.4)))
        self.assertEqual(tl["shape_frame_counts"]["REST"], 10)
        self.assertIn("not phoneme recognition", tl["limitations"])

    def test_tone_bands_map_to_shapes(self):
        # Low quiet -> U, low loud -> O, mid loud -> A,
        # high-mid loud -> E, high quieter -> I.  Synthetic proxies
        # for vowel colour, not recorded vowels.
        tl = self.analyze([(0.4, 300, 0.06), (0.4, 300, 0.6),
                           (0.4, 1200, 0.7), (0.4, 2500, 0.5),
                           (0.4, 4000, 0.2)])
        for t0, want in [(0.0, "U"), (0.4, "O"), (0.8, "A"),
                         (1.2, "E"), (1.6, "I")]:
            got = shapes_in(tl, t0 + 0.12, t0 + 0.36)    # interior only
            self.assertTrue(got and all(s == want for s in got),
                            f"t={t0}: want {want}, got {got}")
        a = lipsync.shape_at(tl, 1.0)
        self.assertGreater(a["jaw_open"], 0.5)
        self.assertGreater(a["centroid_hz"], 650)

    def test_short_gap_is_mbp_closure_long_gap_is_rest(self):
        tl = self.analyze([(0.4, 1200, 0.7), (0.08, 0, 0.0),
                           (0.4, 1200, 0.7), (0.6, 0, 0.0),
                           (0.4, 1200, 0.7)])
        self.assertIn("MBP", shapes_in(tl, 0.4, 0.48))
        self.assertTrue(all(s == "REST" for s in shapes_in(tl, 1.0, 1.4)))
        self.assertEqual(lipsync.shape_at(tl, 0.44)["jaw_open"], 0.0)

    def test_stereo_and_8bit_loading(self):
        for kw in (dict(channels=2), dict(width=1)):
            tl = self.analyze([(0.4, 1200, 0.7)], **kw)
            self.assertIn("A", shapes_in(tl, 0.08, 0.4), kw)

    def test_text_hints_burmese_and_english(self):
        hints = lipsync.text_to_hints("မာ moon")
        self.assertEqual([h["shape"] for h in hints],
                         ["MBP", "A", "MBP", "U", "E"])
        # Audio gates timing: hint shapes only on voiced frames,
        # silence stays REST even though hints remain.
        tl = self.analyze([(0.4, 1200, 0.7), (0.4, 0, 0.0)], text="oo")
        self.assertTrue(all(s == "U" for s in shapes_in(tl, 0.08, 0.4)))
        self.assertTrue(all(s == "REST" for s in shapes_in(tl, 0.48, 0.8)))
        self.assertEqual(tl["frames"][2]["source"], "text_hint+audio_gate")

    def test_segments_merge_and_json_roundtrip(self):
        tl = self.analyze([(0.4, 0, 0.0), (0.4, 1200, 0.7)])
        self.assertEqual([s["shape"] for s in tl["segments"]],
                         ["REST", "A"])
        self.assertEqual(json.loads(json.dumps(tl))["format"],
                         "xsx-lipsync/1")

    def test_cli_writes_json(self):
        synth_wav(self.path, [(0.4, 1200, 0.7)])
        out = os.path.join(self.tmp.name, "timeline.json")
        repo = os.path.join(os.path.dirname(__file__), "..")
        r = subprocess.run([sys.executable, "-m", "audio.lipsync",
                            self.path, "-o", out],
                           cwd=repo, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["shape_frame_counts"]["A"], 10)


if __name__ == "__main__":
    unittest.main()
