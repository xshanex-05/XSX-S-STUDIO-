"""Part 1 Burmese render pipeline (render_burmese.py + render.mjs flags).

The software scene renderer cannot draw Burmese glyphs (placeholder
boxes). render_burmese.py composites genuine shaped Burmese (PIL +
libraqm, Noto Sans Myanmar) over placeholder-suppressed raw frames.
These tests pin: timeline parsing from script.js, caption/letter
overlay timing and ink, --publishable refusing the placeholder
backend, --raw-stdout frame size, an end-to-end chunked mini render,
and video-stream duration validation independent of the container.

Run:  python3 -m unittest tests.test_part1_burmese_render -v
Skipped, not failed, when node/ffmpeg/Pillow-raqm/a Myanmar font are
absent (CI images without them must not go red for a local master tool).
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = os.path.join(ROOT, "part1", "code")
RENDER_MJS = os.path.join(CODE, "render.mjs")
RENDER_PY = os.path.join(CODE, "render_burmese.py")


def load_module():
    spec = importlib.util.spec_from_file_location("render_burmese", RENDER_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rb = load_module()


def have_pipeline():
    if not (shutil.which("node") and shutil.which("ffmpeg")
            and shutil.which("ffprobe")):
        return False
    try:
        font = rb.find_font(None)
        rb.load_pil(font)
    except (SystemExit, Exception):
        return False
    return True


class TestTimeline(unittest.TestCase):
    def test_caps_beats_duration_from_script_js(self):
        caps, beats, duration = rb.load_timeline()
        self.assertEqual(len(caps), 7)
        self.assertEqual(beats, [5, 13.5, 23.2, 27, 32.3, 42.2, 51.8])
        self.assertEqual(duration, 63)
        for lines in caps:
            for line in lines:
                self.assertTrue(any("\u1000" <= ch <= "\u109f" for ch in line),
                                f"caption line has no Burmese: {line!r}")

    def test_caption_state_timing(self):
        _, beats, _ = rb.load_timeline()
        self.assertEqual(rb.caption_state(2, beats), (None, 0.0))   # opening
        self.assertEqual(rb.caption_state(60, beats), (None, 0.0))  # end card
        beat, alpha = rb.caption_state(8, beats)                    # mid beat 0
        self.assertEqual(beat, 0)
        self.assertAlmostEqual(alpha, 1.0)
        beat, alpha = rb.caption_state(28.5, beats)
        self.assertEqual(beat, 3)
        self.assertAlmostEqual(alpha, 1.0)
        _, alpha = rb.caption_state(5.1, beats)                     # fading in
        self.assertTrue(0 < alpha < 1)

    def test_letter_state_only_beat3(self):
        _, beats, _ = rb.load_timeline()
        self.assertIsNone(rb.letter_state(26, beats))
        self.assertIsNone(rb.letter_state(33, beats))
        self.assertAlmostEqual(rb.letter_state(27, beats), 900)
        self.assertAlmostEqual(rb.letter_state(30, beats), 855)


@unittest.skipUnless(have_pipeline(), "node/ffmpeg/Pillow-raqm/Myanmar font absent")
class TestOverlayAndPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.caps, cls.beats, _ = rb.load_timeline()
        cls.font = rb.find_font(None)

    def test_overlay_draws_caption_ink_and_leaves_opening_alone(self):
        overlay = rb.BurmeseOverlay(self.caps, self.beats, 540, 960, self.font)
        blank = bytes(540 * 960 * 4)
        self.assertEqual(overlay.apply(blank, 2), blank)  # text-free opening
        out = overlay.apply(blank, 8)
        self.assertNotEqual(out, blank)
        # White caption ink inside the caption box band (y 226..~470 at
        # full res, halved here): many near-white pixels, not boxes.
        white = 0
        for y in range(110, 240):
            row = out[y * 540 * 4:(y + 1) * 540 * 4]
            white += sum(1 for i in range(0, len(row), 4)
                         if row[i] > 240 and row[i + 1] > 240 and row[i + 2] > 240)
        self.assertGreater(white, 500)

    def test_publishable_refuses_placeholder_backend(self):
        r = subprocess.run(
            ["node", RENDER_MJS, "--software", "--publishable",
             "--duration", "0.1", "--fps", "10",
             "--width", "270", "--height", "480",
             "--out", os.path.join(tempfile.gettempdir(), "nope.mp4")],
            capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--publishable refused", r.stderr)
        self.assertIn("render_burmese.py", r.stderr)

    def test_raw_stdout_frame_bytes(self):
        r = subprocess.run(
            ["node", RENDER_MJS, "--raw-stdout", "--suppress-placeholder",
             "--software", "--start", "6", "--duration", "0.2", "--fps", "10",
             "--width", "270", "--height", "480"],
            capture_output=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        self.assertEqual(len(r.stdout), 2 * 270 * 480 * 4)

    def test_end_to_end_chunked_mini_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "mini.mp4")
            r = subprocess.run(
                [sys.executable, RENDER_PY, "--start", "6", "--duration", "0.4",
                 "--fps", "10", "--width", "270", "--height", "480",
                 "--chunks", "2", "--preset", "ultrafast", "--out", out],
                capture_output=True, text=True, timeout=600)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            summary = json.loads(r.stdout[r.stdout.rindex("\n{") + 1:])
            self.assertTrue(summary["validated"])
            self.assertEqual(summary["frames"], 4)
            self.assertAlmostEqual(summary["probe"]["streamDurationSec"], 0.4,
                                   delta=0.21)
            self.assertEqual(int(summary["probe"]["nbFrames"]), 4)
            # Stream-duration check is independent: demanding the wrong
            # frame count must fail on the stream, not just the container.
            ok, problems, _ = rb.validate(out, 270, 480, 10, 40, False)
            self.assertFalse(ok)
            self.assertTrue(any("video stream duration" in p for p in problems),
                            problems)


if __name__ == "__main__":
    unittest.main()
