"""Lip-sync prep tests -- SYNTHETIC UNIT TESTS ONLY.

Every WAV is generated sine/silence in the test itself (good,
quiet, clipped, silent, stereo, short, corrupt).  These prove
the intake plumbing: validation, verdicts, normalization,
JSON/CSV output, graceful errors.  They are NOT real-voice
validation: no owner voice, no Burmese speech, no acting
judgement.  That check still needs the owner take described in
docs/LIPSYNC-OWNER-TAKE.md, reviewed at phone size.
"""
import csv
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
from audio import lipsync, lipsync_prep

REPO = os.path.join(os.path.dirname(__file__), "..")


def synth_wav(path, segments, rate=16000, channels=1):
    """segments: [(seconds, freq_hz_or_0_for_silence, amplitude)].

    Amplitude > 1 is clamped to full scale, i.e. real clipping.
    """
    samples = []
    for dur, freq, amp in segments:
        for i in range(int(dur * rate)):
            v = amp * math.sin(2 * math.pi * freq * i / rate) if freq else 0.0
            samples.append(v)
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(
            struct.pack("<" + "h" * channels,
                        *([int(max(-1, min(1, v)) * 32767)] * channels))
            for v in samples))
    return path


# ~3s: short lead/tail silence, varied bursts with a brief gap.
GOOD = [(0.3, 0, 0.0), (0.8, 300, 0.5), (0.1, 0, 0.0),
        (0.8, 1200, 0.55), (0.8, 2500, 0.45), (0.3, 0, 0.0)]


class SyntheticPrepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "take.wav")
        self.out = os.path.join(self.tmp.name, "out")

    def prep(self, segments=GOOD, **kw):
        synth_wav(self.path, segments,
                  **{k: kw.pop(k) for k in ("rate", "channels")
                     if k in kw})
        return lipsync_prep.run_prep(self.path, out_dir=self.out, **kw)

    # ------------------------------------------------------ validation
    def test_good_take_passes_with_stats(self):
        result = self.prep()
        intake = result["intake"]
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(intake["sample_rate"], 16000)
        self.assertEqual(intake["channels"], 1)
        self.assertAlmostEqual(intake["duration_s"], 3.1, places=2)
        self.assertLess(intake["clipping_pct"], 0.05)
        self.assertLess(intake["silence_pct"], 55)
        self.assertAlmostEqual(intake["leading_silence_s"], 0.3,
                               delta=0.05)
        self.assertAlmostEqual(intake["trailing_silence_s"], 0.3,
                               delta=0.05)
        self.assertTrue(all(c["status"] == "PASS"
                            for c in intake["checks"]))

    def test_quiet_take_fails_too_quiet(self):
        result = self.prep([(0.2, 0, 0.0), (2.0, 800, 0.01),
                            (0.2, 0, 0.0)])
        self.assertEqual(result["verdict"], "FAIL")
        level = [c for c in result["intake"]["checks"]
                 if c["name"] == "level"][0]
        self.assertEqual(level["status"], "FAIL")
        self.assertIn("too quiet", level["detail"])

    def test_clipped_take_fails(self):
        result = self.prep([(0.2, 0, 0.0), (2.0, 800, 1.6),
                            (0.2, 0, 0.0)])
        self.assertEqual(result["verdict"], "FAIL")
        self.assertGreater(result["intake"]["clipping_pct"], 1.0)
        clip = [c for c in result["intake"]["checks"]
                if c["name"] == "clipping"][0]
        self.assertEqual(clip["status"], "FAIL")

    def test_silence_fails(self):
        result = self.prep([(2.0, 0, 0.0)])
        self.assertEqual(result["verdict"], "FAIL")
        self.assertEqual(result["intake"]["silence_pct"], 100.0)
        self.assertEqual(result["intake"]["voiced_s"], 0.0)
        # Outputs still written for diagnosis; shapes are all REST.
        self.assertTrue(os.path.exists(result["outputs"]["json"]))
        counts = result["timeline"]["shape_frame_counts"]
        self.assertEqual(counts["REST"], len(result["timeline"]["frames"]))

    def test_short_take_fails(self):
        result = self.prep([(0.4, 1200, 0.6)])
        self.assertEqual(result["verdict"], "FAIL")
        dur = [c for c in result["intake"]["checks"]
               if c["name"] == "duration"][0]
        self.assertIn("too short", dur["detail"])

    def test_long_leading_silence_warns(self):
        result = self.prep([(2.0, 0, 0.0), (1.6, 1200, 0.55),
                            (0.2, 0, 0.0)])
        self.assertEqual(result["verdict"], "WARN")
        lead = [c for c in result["intake"]["checks"]
                if c["name"] == "leading_silence"][0]
        self.assertEqual(lead["status"], "WARN")

    def test_stereo_48k_downmixed_and_normalized(self):
        result = self.prep(GOOD, rate=48000, channels=2)
        self.assertEqual(result["intake"]["channels"], 2)
        self.assertEqual(result["intake"]["sample_rate"], 48000)
        self.assertEqual(result["verdict"], "PASS")
        norm = lipsync.load_wav(result["outputs"]["working_copy"])
        self.assertEqual(norm.channels, 1)
        self.assertEqual(norm.sample_rate, 16000)
        self.assertAlmostEqual(norm.duration, 3.1, delta=0.05)
        # Peak-normalized to about -3 dBFS (0.708).
        peak = max(abs(v) for v in norm.samples)
        self.assertAlmostEqual(peak, 0.708, delta=0.03)

    def test_wave_fallback_normalization(self):
        result = self.prep(GOOD, rate=44100, use_ffmpeg=False)
        self.assertIn("wave-fallback", result["normalized"]["method"])
        norm = lipsync.load_wav(result["outputs"]["working_copy"])
        self.assertEqual((norm.channels, norm.sample_rate), (1, 16000))
        self.assertAlmostEqual(norm.duration, 3.1, delta=0.05)
        peak = max(abs(v) for v in norm.samples)
        self.assertAlmostEqual(peak, 0.708, delta=0.03)

    # --------------------------------------------------------- outputs
    def test_json_and_csv_outputs(self):
        result = self.prep(text="မာ moon")
        with open(result["outputs"]["json"], encoding="utf-8") as fh:
            timeline = json.load(fh)
        self.assertEqual(timeline["format"], "xsx-lipsync/1")
        self.assertEqual(timeline["prep"]["verdict"], "PASS")
        self.assertIn("intake", timeline["prep"])
        self.assertTrue(timeline["frames"])
        self.assertTrue(timeline["hints"])       # text hint carried
        with open(result["outputs"]["csv"], newline="",
                  encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertTrue(rows)
        self.assertEqual(set(r["shape"] for r in rows)
                         - set(lipsync.SHAPES), set())
        total = sum(float(r["duration_s"]) for r in rows)
        self.assertAlmostEqual(total, 3.1, delta=0.05)
        self.assertAlmostEqual(float(rows[0]["start_s"]), 0.0, places=3)
        for prev, nxt in zip(rows, rows[1:]):
            self.assertAlmostEqual(float(prev["end_s"]),
                                   float(nxt["start_s"]), places=3)

    def test_report_text(self):
        report = lipsync_prep.format_report(self.prep())
        self.assertIn("VERDICT: PASS", report)
        self.assertIn("[PASS] clipping", report)
        self.assertIn("NOT proven", report)
        self.assertIn("variants:", report)

    def test_blender_exports_written(self):
        result = self.prep(text="မာ moon", fps=12)
        for key in ("blender_json", "blender_csv"):
            self.assertTrue(os.path.exists(result["outputs"][key]),
                            key)
        with open(result["outputs"]["blender_json"],
                  encoding="utf-8") as fh:
            blender = json.load(fh)
        self.assertEqual(blender["format"], "xsx-lipsync-blender/1")
        self.assertFalse(blender["audio_verified"])
        self.assertEqual(blender["fps"], 12)
        self.assertTrue(blender["schedule"])
        self.assertTrue(blender["required_variants"])
        # Schedule is sorted/non-overlapping (ReplacementFaces-ready).
        ends = [e["t_end"] for e in blender["schedule"]]
        starts = [e["t_start"] for e in blender["schedule"]]
        for prev_end, start in zip(ends, starts[1:]):
            self.assertLessEqual(prev_end, start + 1e-9)
        with open(result["outputs"]["blender_csv"], newline="",
                  encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(rows[0]["frame"], "1")
        self.assertIn("w_MBP", rows[0])
        self.assertAlmostEqual(float(rows[-1]["t_s"]), 3.1, delta=0.1)

    def test_offset_and_phonemes_pass_through(self):
        result = self.prep(phonemes="M AH N", offset_ms=100, fps=24)
        timeline = result["timeline"]
        self.assertEqual(timeline["config"]["offset_ms"], 100)
        self.assertEqual(timeline["config"]["hint_source"],
                         "phonemes")
        self.assertFalse(timeline["audio_verified"])
        self.assertEqual(result["blender"]["fps"], 24)
        # First schedule entry respects the +100ms mouth offset.
        if result["blender"]["schedule"]:
            self.assertGreaterEqual(
                result["blender"]["schedule"][0]["t_start"], 0.1)

    # ---------------------------------------------------------- errors
    def test_missing_corrupt_and_non_wav_fail_gracefully(self):
        cases = {}
        cases["missing"] = os.path.join(self.tmp.name, "nope.wav")
        text_path = os.path.join(self.tmp.name, "take.wav")
        with open(text_path, "wb") as fh:
            fh.write(b"this is not audio at all, just text bytes....")
        cases["non_wav"] = text_path
        empty_path = os.path.join(self.tmp.name, "empty.wav")
        open(empty_path, "wb").close()
        cases["empty"] = empty_path
        trunc_path = os.path.join(self.tmp.name, "trunc.wav")
        synth_wav(trunc_path, GOOD)
        with open(trunc_path, "r+b") as fh:
            fh.truncate(200)                     # header lies, data cut
        cases["truncated"] = trunc_path
        for name, path in cases.items():
            with self.assertRaises(lipsync_prep.PrepError, msg=name):
                lipsync_prep.validate_wav(path)
            r = subprocess.run(
                [sys.executable, "-m", "audio.lipsync_prep", path],
                cwd=REPO, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, (name, r.stdout, r.stderr))
            self.assertIn("FAIL:", r.stderr, name)
            self.assertNotIn("Traceback", r.stderr, name)

    def test_cli_exit_codes(self):
        synth_wav(self.path, GOOD)
        r = subprocess.run(
            [sys.executable, "-m", "audio.lipsync_prep", self.path,
             "--out-dir", self.out],
            cwd=REPO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("VERDICT: PASS", r.stdout)
        synth_wav(self.path, [(2.0, 0, 0.0)])
        r = subprocess.run(
            [sys.executable, "-m", "audio.lipsync_prep", self.path,
             "--out-dir", self.out],
            cwd=REPO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("VERDICT: FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()
