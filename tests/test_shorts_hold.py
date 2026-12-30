"""Regression test: shorts held-end-frame freeze (audit 2026-12-30 #5).

Batches 4/6/7 selected the last hero frame with trim=3.9667:4.0.
The last frame's PTS is 119/30 = 3.96667, so the trim excluded it,
the hold segment was empty, and the video stream ended at the
action (4.0-5.0 s) inside a 6.0 s container. Verification read
format duration (satisfied by audio), so pass_all never caught it.

These tests run without the rendered binaries: they read the trim
clause and the video_stream_ok helper straight from the batch
scripts, and exercise the hold pattern on a tiny lavfi fixture.
"""
from __future__ import annotations

import ast
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = ["make_batch4.py", "make_batch6.py", "make_batch7.py"]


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
        for name in SCRIPTS:
            with self.subTest(script=name):
                ok, vdur, frames = load_helper(name)(probe(4.0, 120), 6.0)
                self.assertFalse(ok)
                self.assertEqual((vdur, frames), (4.0, 120))

    def test_full_video_stream_passes(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                ok, _, _ = load_helper(name)(probe(6.0, 180), 6.0)
                self.assertTrue(ok)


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


if __name__ == "__main__":
    unittest.main()
