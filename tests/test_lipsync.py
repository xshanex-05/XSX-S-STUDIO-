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
from audio import lipsync, lipsync_blender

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


class PhonemeMappingTest(unittest.TestCase):
    """Mapping tables only -- still no real-voice claim."""

    def test_arpabet_mapping_and_diphthongs(self):
        hints = lipsync.phonemes_to_hints("HH AH0 L OW1 M F Q SIL")
        self.assertEqual([h["shape"] for h in hints],
                         ["A", "A", "E", "O", "U", "MBP", "FV",
                          "CLOSED", "REST"])
        with self.assertRaises(ValueError):
            lipsync.phonemes_to_hints("HH XX9")

    def test_burmese_clusters(self):
        cases = {
            "မာ": ["MBP", "A"],          # labial closure + vowel
            "က": ["A"],                  # inherent vowel
            "ကာ": ["A"],                 # one vowel, not two
            "ကို": ["O"],                # ို sign
            "ကော": ["O"],                # ော sign
            "မနက်": ["MBP", "A", "A", "CLOSED"],   # asat coda
            "သင့်": ["A", "CLOSED"],     # tone before asat
            "ပွာ": ["MBP", "U", "A"],    # wa medial glide
            "ဝ": ["U"],
            "လုံး": ["U"],               # anusvara + tone consumed
        }
        for text, want in cases.items():
            got = [h["shape"] for h in lipsync.text_to_hints(text)]
            self.assertEqual(got, want, text)

    def test_english_fv_and_digraphs(self):
        got = [h["shape"] for h in lipsync.text_to_hints("fish move")]
        self.assertEqual(got[0], "FV")
        self.assertIn("FV", got)          # v in move
        self.assertIn("U", got)           # sh


class TimingConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "synthetic.wav")

    def analyze(self, segments, **kw):
        synth_wav(self.path, segments)
        return lipsync.analyze(lipsync.load_wav(self.path), **kw)

    def test_silence_closure_then_rest_and_disable(self):
        tl = self.analyze([(0.4, 1200, 0.7), (0.6, 0, 0.0)])
        self.assertEqual([(s["shape"], s["start"], s["end"])
                          for s in tl["segments"]],
                         [("A", 0.0, 0.4), ("CLOSED", 0.4, 0.48),
                          ("REST", 0.48, 1.0)])
        closed = lipsync.shape_at(tl, 0.44)
        self.assertEqual(closed["jaw_open"], 0.0)
        self.assertEqual(closed["weights"], {"CLOSED": 1.0})
        tl = self.analyze([(0.4, 1200, 0.7), (0.6, 0, 0.0)],
                          silence_closure_ms=0)
        self.assertEqual([s["shape"] for s in tl["segments"]],
                         ["A", "REST"])
        # Leading silence never gets a closure beat.
        tl = self.analyze([(0.4, 0, 0.0), (0.4, 1200, 0.7)])
        self.assertEqual(tl["segments"][0]["shape"], "REST")

    def test_closure_max_ms_config(self):
        segs = [(0.4, 1200, 0.7), (0.16, 0, 0.0), (0.4, 1200, 0.7)]
        tl = self.analyze(segs)           # 160ms > 120ms default
        self.assertNotIn("MBP", [s["shape"] for s in tl["segments"]])
        tl = self.analyze(segs, closure_max_ms=200)
        self.assertIn("MBP", [s["shape"] for s in tl["segments"]])

    def test_offset_shifts_frames_and_segments(self):
        tl = self.analyze([(0.4, 1200, 0.7)], offset_ms=120)
        self.assertEqual(tl["frames"][0]["t"], 0.12)
        self.assertEqual(tl["segments"][0]["start"], 0.12)
        self.assertEqual(tl["config"]["offset_ms"], 120)
        self.assertIsNone(lipsync.shape_at(tl, 0.0))
        self.assertEqual(lipsync.shape_at(tl, 0.12)["shape"], "A")
        self.assertFalse(tl["audio_verified"])

    def test_coarticulation_weights_and_hard_closures(self):
        tl = self.analyze([(0.4, 1200, 0.7), (0.4, 300, 0.6)])
        boundary = lipsync.shape_at(tl, 0.4)       # first O frame
        self.assertEqual(boundary["shape"], "O")
        self.assertIn("A", boundary["weights"])    # blends back
        self.assertAlmostEqual(sum(boundary["weights"].values()),
                               1.0, delta=0.01)
        self.assertGreater(boundary["lip_round"], 0.1)
        self.assertLess(boundary["lip_round"], 0.85)
        hard = self.analyze([(0.4, 1200, 0.7), (0.4, 300, 0.6)],
                            coarticulation_ms=0)
        first_o = lipsync.shape_at(hard, 0.4)
        self.assertEqual(first_o["weights"], {"O": 1.0})
        self.assertEqual(first_o["lip_round"], 0.85)
        # Closures never receive blend: jaw stays exactly 0.
        tl = self.analyze([(0.4, 1200, 0.7), (0.08, 0, 0.0),
                           (0.4, 1200, 0.7)])
        mbp = [f for f in tl["frames"] if f["shape"] == "MBP"]
        self.assertTrue(mbp)
        self.assertTrue(all(f["jaw_open"] == 0.0
                            and f["weights"] == {"MBP": 1.0}
                            for f in mbp))

    def test_min_hold_absorbs_short_vowel_not_closure(self):
        segs = [(0.4, 1200, 0.7), (0.04, 300, 0.06), (0.4, 1200, 0.7)]
        tl = self.analyze(segs)
        self.assertEqual([s["shape"] for s in tl["segments"]], ["A"])
        tl = self.analyze(segs, min_hold_ms=0)
        self.assertEqual([s["shape"] for s in tl["segments"]],
                         ["A", "U", "A"])

    def test_phoneme_hints_gate_and_config_validation(self):
        tl = self.analyze([(0.8, 1200, 0.7), (0.4, 0, 0.0)],
                          phonemes="M AH P")
        shapes = [s["shape"] for s in tl["segments"]]
        self.assertEqual(shapes[:3], ["MBP", "A", "MBP"])
        self.assertEqual(tl["config"]["hint_source"], "phonemes")
        with self.assertRaises(ValueError):
            self.analyze([(0.4, 1200, 0.7)], text="hi",
                         phonemes="HH AY")
        with self.assertRaises(ValueError):
            self.analyze([(0.4, 1200, 0.7)], offset_ms=float("inf"))
        with self.assertRaises(ValueError):
            self.analyze([(0.4, 1200, 0.7)], coarticulation_ms=-1)


def fake_timeline(segments):
    return dict(format="xsx-lipsync/1", source="synthetic",
                audio_verified=False,
                segments=[dict(shape=s, start=a, end=b, frames=1)
                          for s, a, b in segments],
                frames=[])


class FakeReplacementFaces:
    """Duck-typed stand-in for handmade_system.ReplacementFaces.

    Mirrors its interface (variants dict, set_schedule, active);
    the real class needs bpy and cannot import in plain Python.
    """

    def __init__(self, variant_names=()):
        self.variants = {name: ([], ["mouth"])
                         for name in variant_names}
        self.schedule = []

    def set_schedule(self, schedule):
        self.schedule = list(schedule)

    def active(self, t):
        for a, b, name in self.schedule:
            if a <= t < b:
                return name
        return None


class BlenderAdapterTest(unittest.TestCase):
    def test_schedule_rest_is_neutral_and_merges(self):
        tl = fake_timeline([("REST", 0.0, 0.3), ("A", 0.3, 0.6),
                            ("MBP", 0.6, 0.68), ("A", 0.68, 1.0),
                            ("REST", 1.0, 1.4)])
        schedule = lipsync_blender.timeline_to_schedule(tl, fps=None)
        self.assertEqual(schedule, [(0.3, 0.6, "mouth_a"),
                                    (0.6, 0.68, "mouth_mbp"),
                                    (0.68, 1.0, "mouth_a")])
        self.assertEqual(lipsync_blender.validate_schedule(schedule),
                         [])
        self.assertEqual(lipsync_blender.required_variants(tl,
                                                           fps=None),
                         ["mouth_a", "mouth_mbp"])

    def test_frame_quantisation_protects_closures(self):
        # At 12fps a 30ms MBP is sub-frame: it must still get one
        # frame, trimming the following vowel, never overlapping.
        tl = fake_timeline([("A", 0.0, 0.5), ("MBP", 0.5, 0.53),
                            ("O", 0.53, 1.0)])
        schedule = lipsync_blender.timeline_to_schedule(tl, fps=12)
        self.assertEqual([name for _, _, name in schedule],
                         ["mouth_a", "mouth_mbp", "mouth_o"])
        mbp = schedule[1]
        self.assertAlmostEqual(mbp[1] - mbp[0], 1 / 12, places=3)
        self.assertEqual(lipsync_blender.validate_schedule(schedule),
                         [])
        # Sub-frame vowel at 12fps is dropped, not extended.
        tl = fake_timeline([("A", 0.0, 0.5), ("I", 0.5, 0.53),
                            ("A", 0.53, 1.0)])
        names = [n for _, _, n in
                 lipsync_blender.timeline_to_schedule(tl, fps=12)]
        self.assertNotIn("mouth_i", names)

    def test_offset_and_negative_clip(self):
        tl = fake_timeline([("A", 0.0, 0.4), ("O", 0.4, 0.8)])
        schedule = lipsync_blender.timeline_to_schedule(
            tl, fps=None, offset_s=-0.2)
        self.assertEqual(schedule[0], (0.0, 0.2, "mouth_a"))
        schedule = lipsync_blender.timeline_to_schedule(
            tl, fps=None, offset_s=0.1)
        self.assertEqual(schedule[0][0], 0.1)

    def test_apply_to_faces_reports_missing_variants(self):
        tl = fake_timeline([("REST", 0.0, 0.2), ("A", 0.2, 0.6),
                            ("FV", 0.6, 0.8)])
        faces = FakeReplacementFaces(["mouth_a"])
        report = lipsync_blender.apply_to_replacement_faces(
            faces, tl, fps=None)
        self.assertEqual(faces.schedule, report["schedule"])
        self.assertEqual(report["missing_variants"], ["mouth_fv"])
        self.assertEqual(faces.active(0.1), None)      # REST neutral
        self.assertEqual(faces.active(0.3), "mouth_a")
        with self.assertRaises(ValueError):
            lipsync_blender.apply_to_replacement_faces(
                FakeReplacementFaces(["mouth_a"]), tl, fps=None,
                strict=True)
        with self.assertRaises(TypeError):
            lipsync_blender.apply_to_replacement_faces(object(), tl)

    def test_custom_variant_map_and_validation(self):
        tl = fake_timeline([("REST", 0.0, 0.3), ("A", 0.3, 0.6)])
        schedule = lipsync_blender.timeline_to_schedule(
            tl, variant_map={"REST": "mouth_rest", "A": "joy"},
            fps=None)
        self.assertEqual(schedule, [(0.0, 0.3, "mouth_rest"),
                                    (0.3, 0.6, "joy")])
        with self.assertRaises(ValueError):
            lipsync_blender.timeline_to_schedule(
                tl, variant_map={"NOPE": "x"})
        issues = lipsync_blender.validate_schedule(
            [(0.5, 0.4, "mouth_a"), (0.3, 0.9, "mouth_o")],
            available_variants={"mouth_a"})
        self.assertTrue(any("end" in i for i in issues))
        self.assertTrue(any("not sculpted" in i for i in issues))

    def test_frame_table_and_exports(self):
        tl = fake_timeline([("REST", 0.0, 0.25), ("A", 0.25, 0.75),
                            ("MBP", 0.75, 0.83), ("REST", 0.83, 1.0)])
        rows = lipsync_blender.frame_table(tl, fps=12)
        self.assertEqual(rows[0]["frame"], 1)
        self.assertEqual(rows[0]["shape"], "REST")
        self.assertIsNone(rows[0]["variant"])
        by_t = {round(r["t"], 3): r for r in rows}
        self.assertEqual(by_t[0.25]["variant"], "mouth_a")
        export = lipsync_blender.blender_export(tl, fps=12)
        self.assertEqual(export["format"], "xsx-lipsync-blender/1")
        self.assertFalse(export["audio_verified"])
        self.assertIn("mouth_mbp", export["required_variants"])
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "blender.json")
            cpath = os.path.join(tmp, "blender.csv")
            lipsync_blender.write_blender_json(tl, jpath, fps=12)
            lipsync_blender.write_blender_csv(tl, cpath, fps=12)
            with open(jpath, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["format"],
                                 "xsx-lipsync-blender/1")
            with open(cpath, newline="", encoding="utf-8") as fh:
                csv_rows = list(__import__("csv").DictReader(fh))
            self.assertEqual(csv_rows[0]["frame"], "1")
            self.assertIn("w_MBP", csv_rows[0])
            # CLI round-trip on a timeline JSON.
            tpath = os.path.join(tmp, "take_lipsync.json")
            with open(tpath, "w", encoding="utf-8") as fh:
                json.dump(tl, fh)
            repo = os.path.join(os.path.dirname(__file__), "..")
            r = subprocess.run(
                [sys.executable, "-m", "audio.lipsync_blender", tpath,
                 "--out-json", jpath, "--out-csv", cpath],
                cwd=repo, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("audio_verified: false", r.stdout)
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w", encoding="utf-8") as fh:
                json.dump({"format": "nope"}, fh)
            r = subprocess.run(
                [sys.executable, "-m", "audio.lipsync_blender", bad],
                cwd=repo, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("FAIL:", r.stderr)

    def test_adapter_imports_no_bpy(self):
        # Import safety: the adapter must stay usable in plain
        # Python and inside Blender without touching the scene.
        import audio.lipsync_blender as mod
        with open(mod.__file__, encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("import bpy", src)
        self.assertNotIn("handmade_system import", src)


if __name__ == "__main__":
    unittest.main()
