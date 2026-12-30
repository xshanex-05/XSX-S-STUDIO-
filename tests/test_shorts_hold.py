"""Regression test: shorts held-end-frame freeze (audit 2026-12-30 #5).

Batches 4/6/7 selected the last hero frame with trim=3.9667:4.0.
The last frame's PTS is 119/30 = 3.96667, so the trim excluded it,
the hold segment was empty, and the video stream ended at the
action (4.0-5.0 s) inside a 6.0 s container. Verification read
format duration (satisfied by audio), so pass_all never caught it.

These tests run without the rendered binaries: they read the trim
clause and the video_stream_ok helper straight from the batch
scripts, and exercise the hold pattern on a tiny lavfi fixture.

Also covered: the regenerated verification records under
docs/shorts-records/ (audit findings 3/4/6 — batch2 placeholder
summary, batch3 identifiers, batch1/batch5/batch6 missing records)
and the shorts/regenerate_verification.py helpers that produce them.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = ["make_batch4.py", "make_batch6.py", "make_batch7.py"]
# Every batch script that writes a verification record must check the
# video stream, not just format duration (batch2/3 added 2026-12-31).
VIDEO_CHECK_SCRIPTS = ["make_batch2.py", "make_batch3.py"] + SCRIPTS
RECORDS = REPO / "docs" / "shorts-records"

sys.path.insert(0, str(REPO / "shorts"))
import regenerate_verification as regen  # noqa: E402


def source(name: str) -> str:
    return (REPO / "shorts" / name).read_text()


def load_helper(name: str):
    """Exec only video_stream_ok from a batch script (no heavy imports)."""
    tree = ast.parse(source(name))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "video_stream_ok":
            ns: dict = {}
            exec(compile(ast.Module([node], []), name, "exec"), ns)
            return ns["video_stream_ok"]
    raise AssertionError(f"{name}: video_stream_ok not found")


def probe(video_dur: float, frames: int, format_dur: float = 6.0) -> dict:
    return {
        "format": {"duration": str(format_dur)},
        "streams": [
            {"codec_type": "video", "duration": str(video_dur),
             "nb_frames": str(frames)},
            {"codec_type": "audio", "duration": str(format_dur)},
        ],
    }


class TestHoldTrimClause(unittest.TestCase):
    def test_last_frame_selected_by_index_not_rounded_time(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                src = source(name)
                self.assertIn("trim=start_frame=119:end_frame=120", src)
                # the defective clause may only appear in comments
                for line in src.splitlines():
                    if "trim=3.9667" in line:
                        self.assertTrue(line.strip().startswith("#"), line)


class TestVideoStreamVerification(unittest.TestCase):
    def test_short_video_stream_fails_despite_full_format_duration(self):
        for name in VIDEO_CHECK_SCRIPTS:
            with self.subTest(script=name):
                ok, vdur, frames = load_helper(name)(probe(4.0, 120), 6.0)
                self.assertFalse(ok)
                self.assertEqual((vdur, frames), (4.0, 120))

    def test_full_video_stream_passes(self):
        for name in VIDEO_CHECK_SCRIPTS:
            with self.subTest(script=name):
                ok, _, _ = load_helper(name)(probe(6.0, 180), 6.0)
                self.assertTrue(ok)

    def test_regenerator_helper_matches(self):
        ok, vdur, frames = regen.video_stream_ok(probe(4.0, 120), 6.0)
        self.assertFalse(ok)
        self.assertEqual((vdur, frames), (4.0, 120))
        self.assertTrue(regen.video_stream_ok(probe(7.0, 210), 7.0)[0])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe not available")
class TestHoldPatternFixture(unittest.TestCase):
    """4 s action + 2 s held push-in on a tiny clip must give 180 frames,
    using the exact trim clause taken from make_batch6.py."""

    def test_hold_emits_real_frames(self):
        m = re.search(r"\[b\](trim=[^,\"]+)", source("make_batch6.py"))
        self.assertIsNotNone(m)
        trim = m.group(1)
        with tempfile.TemporaryDirectory() as td:
            src = str(Path(td) / "src.mp4")
            out = str(Path(td) / "out.mp4")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 "testsrc2=size=180x320:rate=30:duration=4",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", src],
                check=True)
            vf = ("[0:v]split[a][b];"
                  "[a]trim=0:4,setpts=PTS-STARTPTS,fps=30[main];"
                  f"[b]{trim},setpts=PTS-STARTPTS,"
                  "loop=loop=59:size=1,fps=30,"
                  "zoompan=z='1+0.055*on/60'"
                  ":x='iw/2-(iw/zoom/2)':y='ih*0.42-(ih/zoom/2)'"
                  ":d=1:s=180x320:fps=30,trim=end_frame=60[hold];"
                  "[main][hold]concat=n=2:v=1:a=0[v]")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", src,
                 "-filter_complex", vf, "-map", "[v]", "-r", "30",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", out],
                check=True)
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-count_frames",
                 "-select_streams", "v:0",
                 "-show_entries", "stream=nb_read_frames,duration",
                 "-of", "csv=p=0", out],
                check=True, capture_output=True, text=True)
            duration, frames = r.stdout.strip().split(",")
            self.assertEqual(int(frames), 180)
            self.assertAlmostEqual(float(duration), 6.0, delta=0.15)


class TestRegeneratorHelpers(unittest.TestCase):
    def test_fix_identifiers_corrects_batch3_template_names(self):
        rec = {"file": "xsx-b2-01-tick-a.mp4",
               "poster": "xsx-b2-01-tick-a-poster.png",
               "sound_wav": "audio/xsx-b2-01-tick-a-sound.wav",
               "hero_path": "blender/output/hero3/hero3-tick.mp4"}
        fixed = regen.fix_identifiers(rec, 3)
        self.assertEqual(fixed["file"], "xsx-b3-01-tick-a.mp4")
        self.assertEqual(fixed["poster"], "xsx-b3-01-tick-a-poster.png")
        self.assertEqual(fixed["sound_wav"],
                         "audio/xsx-b3-01-tick-a-sound.wav")
        self.assertEqual(fixed["hero_path"], rec["hero_path"])

    def test_placeholder_summary_derives_from_final_records(self):
        variants = [
            {"id": "01-a", "hero": "noir", "hero_placeholder": False},
            {"id": "07-tick-a", "hero": "last_tick",
             "hero_placeholder": True},
            {"id": "09-kite-a", "hero": "kite", "hero_placeholder": True},
        ]
        heroes, ids = regen.placeholder_summary(variants)
        self.assertEqual(heroes, ["kite", "last_tick"])
        self.assertEqual(ids, ["07-tick-a", "09-kite-a"])

    def test_script_config_parses_dict_call_configs(self):
        cfg = regen.script_config(1)
        self.assertEqual(cfg["04-last-tick"]["dur"], 7)
        self.assertEqual(cfg["01-noir-past"]["dur"], 6)
        cfg4 = regen.script_config(4)
        self.assertEqual(cfg4["01-kite-front"]["hook"], "IT FLEW|AT LAST")


def load_record(batch: int) -> dict:
    path = RECORDS / f"batch{batch}" / "verification.json"
    # parse_constant rejects Infinity/NaN: records must be strict JSON
    return json.loads(path.read_text(),
                      parse_constant=lambda c: (_ for _ in ()).throw(
                          ValueError(f"non-strict JSON constant {c}")))


class TestVerificationRecords(unittest.TestCase):
    """Regenerated records must agree with themselves and the audit."""

    def test_all_batches_have_records_and_none_publish_ready(self):
        for batch in range(1, 8):
            with self.subTest(batch=batch):
                doc = load_record(batch)
                self.assertEqual(doc["batch"], batch)
                self.assertFalse(doc["publish_ready"])
                self.assertEqual(doc["editorial_approval"],
                                 "none_recorded")

    def test_batch2_placeholder_summary_matches_variants(self):
        doc = load_record(2)
        self.assertEqual(doc["placeholder_heroes"],
                         ["kite", "last_tick", "rooftop_wide"])
        self.assertEqual(doc["placeholder_variants"],
                         ["07-tick-a", "08-tick-b", "09-kite-a",
                          "10-rooftop-b"])
        for v in doc["variants"]:
            self.assertEqual(v["hero_placeholder"],
                             v["id"] in doc["placeholder_variants"])

    def test_batch3_identifiers_are_b3(self):
        text = (RECORDS / "batch3" / "verification.json").read_text()
        self.assertNotIn("xsx-b2-", text)
        doc = load_record(3)
        self.assertEqual(doc["batch"], 3)
        for v in doc["variants"]:
            self.assertTrue(v["file"].startswith("xsx-b3-"), v["file"])
            self.assertTrue(v["poster"].startswith("xsx-b3-"))
            self.assertIn("xsx-b3-", v["sound_wav"])

    def test_batch1_record_measured_including_silent_variant(self):
        doc = load_record(1)
        self.assertEqual(len(doc["variants"]), 6)
        self.assertFalse(doc["all_pass"])
        by_id = {v["id"]: v for v in doc["variants"]}
        silent = by_id["01-noir-past"]
        self.assertIsNone(silent["loudnorm_final"]["input_i"])
        self.assertFalse(silent["checks"]["audio_present"])
        self.assertFalse(silent["pass_all"])
        for vid in ("04-last-tick", "05-kite", "06-wide"):
            self.assertEqual(by_id[vid]["out_dur"], 7.0)
            self.assertEqual(by_id[vid]["video_duration"], 7.0)
            self.assertEqual(by_id[vid]["video_frames"], 210)

    def test_batch5_is_explicitly_no_shorts(self):
        doc = load_record(5)
        self.assertEqual(doc["status"], "no_shorts")
        self.assertEqual(doc["variants"], [])
        self.assertFalse(doc["all_pass"])  # empty must never pass
        self.assertTrue((REPO / "shorts" / "REPORT-batch5-missing.md")
                        .exists())

    def test_batch6_report_exists(self):
        self.assertTrue((REPO / "shorts" / "REPORT-batch6.md").exists())

    def test_every_variant_checks_video_stream_consistently(self):
        for batch in range(1, 8):
            doc = load_record(batch)
            for v in doc["variants"]:
                with self.subTest(batch=batch, variant=v["id"]):
                    checks = v["checks"]
                    self.assertIn("video_duration", checks)
                    self.assertIn("video_frames", checks)
                    self.assertEqual(
                        checks["video_duration"],
                        abs(v["video_duration"] - v["out_dur"]) < 0.15)
                    self.assertEqual(
                        checks["video_frames"],
                        v["video_frames"]
                        >= int(round(v["out_dur"] * 30)) - 1)
                    self.assertEqual(v["pass_all"],
                                     all(checks.values()))
                    self.assertRegex(v["sha256"], r"^[0-9a-f]{64}$")
                    self.assertNotIn("/", v["file"])
                    probe = v["ffprobe"]
                    self.assertEqual(probe["format"]["filename"],
                                     v["file"])
                    vs = next(s for s in probe["streams"]
                              if s["codec_type"] == "video")
                    self.assertEqual(int(vs["nb_frames"]),
                                     v["video_frames"])
                    self.assertAlmostEqual(float(vs["duration"]),
                                           v["video_duration"],
                                           places=6)
            if doc["variants"]:
                self.assertEqual(
                    doc["all_pass"],
                    all(v["pass_all"] for v in doc["variants"]))


if __name__ == "__main__":
    unittest.main()
