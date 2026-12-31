"""Tests for scripts/encode_cinematic.py.

Pure validation helpers run anywhere (no ffmpeg needed); the end-to-end
encode test is skipped when ffmpeg/ffprobe are absent. Frames for the
integration test are hand-written PPMs, so no PIL/Blender is needed.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from fractions import Fraction
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "encode_cinematic.py"

_spec = importlib.util.spec_from_file_location("encode_cinematic", SCRIPT)
enc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = enc  # dataclasses resolve via sys.modules
_spec.loader.exec_module(enc)


def names(start, count, prefix="f_", width=4, ext=".png"):
    return [f"{prefix}{i:0{width}d}{ext}" for i in range(start, start + count)]


class TestParseHelpers(unittest.TestCase):
    def test_parse_frame_name(self):
        self.assertEqual(enc.parse_frame_name("f_0025.png"),
                         ("f_", 25, 4, ".png"))
        self.assertEqual(enc.parse_frame_name("frame0001.jpg"),
                         ("frame", 1, 4, ".jpg"))
        self.assertIsNone(enc.parse_frame_name("poster.png"))
        self.assertIsNone(enc.parse_frame_name("notes.txt"))
        self.assertIsNone(enc.parse_frame_name("f_0001.mp4"))

    def test_parse_fps(self):
        self.assertEqual(enc.parse_fps("24"), Fraction(24))
        self.assertEqual(enc.parse_fps("30000/1001"), Fraction(30000, 1001))
        for bad in ("0", "-24", "abc", "1/0", "10000"):
            with self.assertRaises(enc.ValidationError, msg=bad):
                enc.parse_fps(bad)


class TestValidateSequence(unittest.TestCase):
    def test_one_based(self):
        seq = enc.validate_frame_sequence(names(1, 96), 96)
        self.assertEqual((seq.start, seq.end, seq.pattern_name),
                         (1, 96, "f_%04d.png"))

    def test_zero_based_and_partial_render_start(self):
        self.assertEqual(enc.validate_frame_sequence(names(0, 12), 12).start, 0)
        # Partial render frames 25-96 (render_final.sh) must be accepted
        # with start=25 so -start_number can be passed to ffmpeg.
        seq = enc.validate_frame_sequence(names(25, 72), 72)
        self.assertEqual((seq.start, seq.end), (25, 96))

    def test_gap_plus_stale_extra_same_count_fails(self):
        # The old blender/*_post.py bug: count is still 96, but f_0050 is
        # missing and stale f_0097 makes up the number.
        bad = [n for n in names(1, 96) if n != "f_0050.png"] + ["f_0097.png"]
        with self.assertRaises(enc.ValidationError) as cm:
            enc.validate_frame_sequence(bad, 96)
        self.assertIn("50", str(cm.exception))

    def test_stale_extras_beyond_expected_fail(self):
        with self.assertRaises(enc.ValidationError) as cm:
            enc.validate_frame_sequence(names(1, 100), 96)
        self.assertIn("stale", str(cm.exception))

    def test_missing_tail_fails(self):
        with self.assertRaises(enc.ValidationError):
            enc.validate_frame_sequence(names(1, 90), 96)

    def test_mixed_naming_fails(self):
        bad = names(1, 10) + ["frame0011.png"]
        with self.assertRaises(enc.ValidationError):
            enc.validate_frame_sequence(bad, 11)
        bad = names(1, 10) + ["f_0011.jpg"]
        with self.assertRaises(enc.ValidationError):
            enc.validate_frame_sequence(bad, 11)

    def test_unnumbered_image_fails_non_image_ignored(self):
        with self.assertRaises(enc.ValidationError):
            enc.validate_frame_sequence(names(1, 4) + ["poster.png"], 4)
        seq = enc.validate_frame_sequence(names(1, 4) + ["notes.txt"], 4)
        self.assertEqual(seq.count, 4)

    def test_empty_and_bad_expected_fail(self):
        with self.assertRaises(enc.ValidationError):
            enc.validate_frame_sequence([], 4)
        with self.assertRaises(enc.ValidationError):
            enc.validate_frame_sequence(names(1, 4), 0)


class TestCmdAndProbe(unittest.TestCase):
    def test_build_cmd_start_number_and_sync(self):
        seq = enc.validate_frame_sequence(names(25, 72), 72)
        cmd = enc.build_ffmpeg_cmd("ffmpeg", Path("/frames"), seq,
                                   Fraction(24), 72, Path("/a.wav"),
                                   Path("/out.mp4"))
        self.assertIn("-start_number", cmd)
        self.assertEqual(cmd[cmd.index("-start_number") + 1], "25")
        self.assertNotIn("-shortest", cmd)
        self.assertEqual(cmd[cmd.index("-t") + 1], "3.000000")
        self.assertEqual(cmd[cmd.index("-frames:v") + 1], "72")
        joined = " ".join(cmd)
        self.assertIn("libx264", joined)
        self.assertIn("yuv420p", joined)
        self.assertIn("+faststart", joined)
        self.assertIn("apad", joined)

    def test_build_cmd_no_audio(self):
        seq = enc.validate_frame_sequence(names(0, 12), 12)
        cmd = enc.build_ffmpeg_cmd("ffmpeg", Path("/f"), seq, Fraction(12),
                                   12, None, Path("/o.mp4"))
        self.assertIn("-an", cmd)

    def test_summarise_and_check_probe(self):
        probe = {"streams": [
                     {"codec_type": "video", "codec_name": "h264",
                      "pix_fmt": "yuv420p", "width": 720, "height": 1280,
                      "avg_frame_rate": "24/1", "nb_read_frames": "288",
                      "duration": "12.000000"},
                     {"codec_type": "audio", "codec_name": "aac"}],
                 "format": {"duration": "12.021000", "size": "12345"}}
        info = enc.summarise_probe(probe)
        self.assertEqual(info["resolution"], "720x1280")
        self.assertEqual(info["frames"], 288)
        self.assertEqual(enc.check_probe(info, 288, Fraction(24), True), [])
        # Truncated encode (gap stopped ffmpeg early) must be caught.
        info["frames"] = 100
        info["duration_s"] = 4.17
        errors = enc.check_probe(info, 288, Fraction(24), True)
        self.assertTrue(any("frame count" in e for e in errors))
        self.assertTrue(any("duration" in e for e in errors))


class TestCliValidation(unittest.TestCase):
    """CLI input errors must fail clearly even without ffmpeg installed."""

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              capture_output=True, text=True, timeout=60)

    def test_missing_frames_dir(self):
        with tempfile.TemporaryDirectory() as td:
            proc = self.run_cli("--frames-dir", str(Path(td) / "nope"),
                                "--out", str(Path(td) / "o.mp4"),
                                "--fps", "24", "--expected-frames", "4")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("frames-dir", proc.stderr)

    def test_gap_fails_before_encode(self):
        with tempfile.TemporaryDirectory() as td:
            frames = Path(td) / "frames"
            frames.mkdir()
            for n in ("f_0001.ppm", "f_0003.ppm"):
                (frames / n).write_bytes(b"P6\n2 2\n255\n" + b"\x00" * 12)
            proc = self.run_cli("--frames-dir", str(frames),
                                "--out", str(Path(td) / "o.mp4"),
                                "--fps", "24", "--expected-frames", "3")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("gaps", proc.stderr)
            self.assertFalse((Path(td) / "o.mp4").exists())

    def test_no_personal_paths_in_script(self):
        text = SCRIPT.read_text()
        for fragment in ("~/workspace", "/home/", "your_files"):
            self.assertNotIn(fragment, text)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe not installed")
class TestEncodeEndToEnd(unittest.TestCase):
    def write_ppm(self, path, w=63, h=63, shade=120):
        # Odd dimensions on purpose: encoder must pad to even for yuv420p.
        path.write_bytes(f"P6\n{w} {h}\n255\n".encode()
                         + bytes([shade, 40, 40]) * (w * h))

    def test_encode_with_short_audio_padded_to_duration(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            frames = td / "frames"
            frames.mkdir()
            for i in range(25, 25 + 24):  # partial-render style start
                self.write_ppm(frames / f"f_{i:04d}.ppm", shade=60 + i)
            audio = td / "score.wav"  # 0.25s audio for a 1.0s video
            with wave.open(str(audio), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(48000)
                wf.writeframes(b"\x00\x00" * 12000)
            out = td / "movie.mp4"
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--frames-dir", str(frames),
                 "--out", str(out), "--fps", "24", "--expected-frames", "24",
                 "--audio", str(audio)],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertTrue(out.is_file())
            evidence = json.loads(
                (td / "movie.mp4.evidence.json").read_text())
            self.assertTrue(evidence["ok"], evidence)
            self.assertEqual(evidence["frames"], 24)
            self.assertEqual(evidence["frame_start"], 25)
            self.assertEqual(evidence["resolution"], "64x64")
            self.assertEqual(evidence["codec"], "h264")
            self.assertEqual(evidence["pix_fmt"], "yuv420p")
            self.assertAlmostEqual(evidence["duration_s"], 1.0, delta=0.1)
            self.assertEqual(evidence["sha256"], enc.sha256_of(out))
            self.assertEqual(evidence["audio_codec"], "aac")


if __name__ == "__main__":
    unittest.main()
