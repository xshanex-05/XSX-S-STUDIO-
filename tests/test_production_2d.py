"""Production 2D cel editor + timeline/audio UI backend.

Real bitmap strokes/layers/onion/import/export/persistence and
multi-track timeline clip + WAV waveform/mixdown behaviour, all
through StudioController (the same paths app.py buttons call).
"""
import json
import math
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "platform/desktop"))
from xsx_desktop.controller import (StudioController, ViewTransform,  # noqa: E402
                                   normalize_stroke)
from xsx.errors import ValidationError  # noqa: E402

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def controller(td):
    return StudioController(Path(td) / "recent.json")


def write_wav(path, seconds=1.0, rate=8000, freq=440.0, amp=0.5):
    frames = b"".join(
        struct.pack("<h", int(amp * 32767 * math.sin(
            2 * math.pi * freq * i / rate)))
        for i in range(int(seconds * rate)))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames)
    return path


@unittest.skipUnless(Image, "Pillow required")
class CelBitmapTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.c = controller(self.td.name)
        self.c.new_project("Draw", template="blank_2d")
        self.c.create_cel_sequence("walk", blank_count=3, width=64,
                                   height=48, x=0, y=0, pose_fps=12)

    def tearDown(self):
        self.td.cleanup()

    def pixel(self, index=0, xy=(30, 10), **kwargs):
        return self.c.composite_cel("walk", index,
                                    **kwargs).getpixel(xy)

    def test_brush_pencil_eraser_size_opacity_colour(self):
        c = self.c
        c.set_brush(tool="pencil", size=5, opacity=1.0,
                    colour="#ff0000")
        self.assertEqual(c.brush_settings()["tool"], "pencil")
        stroke = c.apply_stroke("walk", 0, [(10, 10), (50, 10)])
        self.assertEqual(stroke["rgba"], [255, 0, 0, 255])
        self.assertEqual(self.pixel(), (255, 0, 0, 255))
        self.assertEqual(self.pixel(xy=(30, 30))[3], 0)  # transparent
        # Thin pencil misses a pixel the fat brush hits.
        c.apply_stroke("walk", 0, [(10, 30), (50, 30)], tool="pencil",
                       size=1, colour="#00ff00")
        self.assertEqual(self.pixel(xy=(30, 34))[3], 0)
        c.apply_stroke("walk", 0, [(30, 34)], tool="brush", size=11,
                       opacity=0.5, colour="#0000ff")
        r, g, b, a = self.pixel(xy=(30, 34))
        self.assertGreater(b, 200)
        self.assertTrue(90 < a < 170)  # authored opacity, soft edge
        # Eraser removes alpha; partial eraser halves it.
        c.apply_stroke("walk", 0, [(30, 10)], tool="eraser", size=9,
                       opacity=0.5)
        self.assertTrue(90 < self.pixel()[3] < 170)
        c.apply_stroke("walk", 0, [(30, 10)], tool="eraser", size=9)
        self.assertEqual(self.pixel()[3], 0)
        with self.assertRaises(ValidationError):
            normalize_stroke("spray", [(0, 0)])
        with self.assertRaises(ValidationError):
            c.apply_stroke("walk", 0, [], tool="brush")
        with self.assertRaises(ValidationError):
            c.set_brush(size=0)

    def test_layers_visibility_opacity_lock_reorder_background(self):
        c = self.c
        c.apply_stroke("walk", 0, [(30, 24)], tool="pencil", size=9,
                       colour="#ff0000")
        top = c.add_cel_layer("walk", 0, name="Ink")
        c.apply_stroke("walk", 0, [(30, 24)], tool="pencil", size=9,
                       colour="#0000ff", layer_id=top["id"])
        self.assertEqual(self.pixel(xy=(30, 24)), (0, 0, 255, 255))
        c.set_cel_layer("walk", 0, top["id"], visible=False)
        self.assertEqual(self.pixel(xy=(30, 24)), (255, 0, 0, 255))
        c.set_cel_layer("walk", 0, top["id"], visible=True,
                        opacity=0.5)
        blended = self.pixel(xy=(30, 24))
        self.assertGreater(blended[0], 100)
        self.assertGreater(blended[2], 100)
        # Reorder: blue under red.
        c.set_cel_layer("walk", 0, top["id"], opacity=1.0)
        c.move_cel_layer("walk", 0, top["id"], -1)
        self.assertEqual(self.pixel(xy=(30, 24)), (255, 0, 0, 255))
        c.move_cel_layer("walk", 0, top["id"], 1)
        self.assertEqual(self.pixel(xy=(30, 24)), (0, 0, 255, 255))
        # Locked/hidden layers refuse drawing; duplicate + delete.
        c.set_cel_layer("walk", 0, top["id"], locked=True)
        with self.assertRaises(ValidationError):
            c.apply_stroke("walk", 0, [(1, 1)], layer_id=top["id"])
        copy_id = c.duplicate_cel_layer("walk", 0, top["id"])
        self.assertEqual(len(c.cel_layers("walk", 0)["layers"]), 3)
        c.delete_cel_layer("walk", 0, copy_id)
        # Background: transparent by default, colour when set.
        self.assertTrue(c.cel_layers("walk", 0)["transparent"])
        c.set_cel_background("walk", 0, "#ffffff")
        self.assertEqual(self.pixel(xy=(2, 2)), (255, 255, 255, 255))
        c.set_cel_background("walk", 0, None)
        self.assertEqual(self.pixel(xy=(2, 2))[3], 0)

    def test_frames_onion_and_undo_redo_drawing(self):
        c = self.c
        c.apply_stroke("walk", 0, [(20, 24)], tool="pencil", size=9,
                       colour="#ff0000")
        c.apply_stroke("walk", 2, [(44, 24)], tool="pencil", size=9,
                       colour="#00ff00")
        onion = c.composite_cel("walk", 1, onion=True, opacity=0.4)
        prev = onion.getpixel((20, 24))   # warm ghost
        nxt = onion.getpixel((44, 24))    # cool ghost
        self.assertGreater(prev[0], prev[1])
        self.assertTrue(60 < prev[3] < 150)
        self.assertGreater(nxt[1], nxt[0])
        plain = c.composite_cel("walk", 1)
        self.assertEqual(plain.getpixel((20, 24))[3], 0)
        # Frame ops: add / duplicate-with-own-bitmap / reorder /
        # hold / exposure / delete.
        c.add_frame("walk", index=3)
        self.assertEqual(len(c.cel_sequences()[0]["asset_ids"]), 4)
        c.duplicate_frame("walk", 0)
        frames = c.cel_sequences()[0]["asset_ids"]
        self.assertNotEqual(frames[0], frames[1])
        c.apply_stroke("walk", 1, [(20, 24)], tool="eraser", size=15)
        self.assertEqual(self.pixel(0, (20, 24))[3], 255)  # original
        c.reorder_frame("walk", 0, 2)
        c.set_frame_hold("walk", 2)
        self.assertEqual(c.project.canvas.cels[0].hold, 2)
        c.set_frame_exposure("walk", 0, 3)
        c.delete_frame("walk", 0)
        # Undo walks drawing + timeline edits back, redo reapplies.
        before = c.project.to_dict()
        c.apply_stroke("walk", 0, [(5, 5)], tool="pencil", size=5,
                       colour="#123456")
        c.undo()
        self.assertEqual(c.project.to_dict(), before)
        c.redo()
        self.assertNotEqual(c.project.to_dict(), before)

    def test_zoom_pan_fit_math(self):
        view = ViewTransform(1920, 1080, 960, 540).fit()
        self.assertAlmostEqual(view.scale, 0.5)
        self.assertEqual(view.canvas_to_screen(1920, 1080), (960, 540))
        view.zoom_at(2.0, 480, 270)
        self.assertAlmostEqual(view.scale, 1.0)
        # Canvas point under the cursor stays under the cursor.
        self.assertEqual(view.screen_to_canvas(480, 270), (960, 540))
        view.pan_by(10, -5)
        x, y = view.canvas_to_screen(*view.screen_to_canvas(123, 45))
        self.assertAlmostEqual(x, 123)
        self.assertAlmostEqual(y, 45)
        c = self.c
        c.fit_view(800, 600)
        self.assertEqual(c.view_transform()["view_width"], 800)
        c.zoom_view(2)
        c.pan_view(5, 5)
        self.assertGreater(c.view_transform()["scale"], 0)

    def test_import_image_and_sequence_unsaved(self):
        c = self.c
        sources = []
        for i, colour in enumerate([(255, 0, 0), (0, 255, 0),
                                    (0, 0, 255)], start=1):
            path = Path(self.td.name) / f"frame_{i}.png"
            Image.new("RGBA", (16, 12), colour + (255,)).save(path)
            sources.append(path)
        seq = c.import_image_sequence(Path(self.td.name),
                                      sequence_id="run")
        # Only the 3 PNGs (recent.json etc. ignored), natural order.
        self.assertEqual(len(seq.asset_ids), 3)
        self.assertEqual(c.composite_cel("run", 1).getpixel((8, 6)),
                         (0, 255, 0, 255))
        c.import_image(sources[0], sequence_id="run", index=0)
        self.assertEqual(len(c._cel_sequence("run").asset_ids), 4)
        single = c.import_image(sources[2])
        self.assertEqual(len(single.asset_ids), 1)
        bad = Path(self.td.name) / "bad.png"
        bad.write_bytes(b"not a png")
        with self.assertRaises(ValidationError):
            c.import_image(bad)

    def test_export_png_sequence_and_video(self):
        c = self.c
        for i in range(3):
            c.apply_stroke("walk", i, [(10 + i * 10, 24)],
                           tool="pencil", size=7, colour="#ff0000")
        out = Path(self.td.name) / "frames"
        files = c.export_cel_png_sequence("walk", out)
        self.assertEqual(len(files), 3)
        with Image.open(files[1]) as img:
            self.assertEqual(img.size, (64, 48))
            self.assertEqual(img.getpixel((20, 24)), (255, 0, 0, 255))
        c.set_cel_hold("walk", 2)
        held = c.export_cel_png_sequence(
            "walk", Path(self.td.name) / "held2", expand_hold=True)
        self.assertEqual(len(held), 6)
        if shutil.which("ffmpeg"):
            video = c.export_cel_video(
                "walk", Path(self.td.name) / "walk.mp4")
            self.assertTrue(Path(video["path"]).stat().st_size > 0)
            self.assertEqual(video["frames"], 3)

    def test_persistence_save_reopen_bitmap_layers_file(self):
        c = self.c
        c.apply_stroke("walk", 0, [(30, 24)], tool="pencil", size=9,
                       colour="#ff0000")
        layer = c.add_cel_layer("walk", 0, name="Ink")
        c.apply_stroke("walk", 0, [(30, 24)], tool="pencil", size=5,
                       colour="#0000ff", layer_id=layer["id"])
        project_dir = Path(self.td.name) / "proj"
        c.save(project_dir)
        asset = c.project.asset(
            c.project.canvas.cels[0].asset_ids[0])
        flat = project_dir / asset.path
        self.assertTrue(flat.is_file())
        with Image.open(flat) as img:
            self.assertEqual(img.getpixel((30, 24)), (0, 0, 255, 255))
        manifest = json.loads(
            (project_dir / "project.xsx.json").read_text())
        saved = manifest["project"]["assets"]
        editor = next(a for a in saved
                      if a["id"] == asset.id)["metadata"]["cel_editor"]
        self.assertEqual(len(editor["layers"]), 2)
        reopened = controller(self.td.name)
        reopened.open_project(project_dir)
        self.assertEqual(
            reopened.composite_cel("walk", 0).getpixel((30, 24)),
            (0, 0, 255, 255))
        self.assertEqual(
            [layer["name"] for layer in
             reopened.cel_layers("walk", 0)["layers"]],
            ["Layer 1", "Ink"])
        # Undo after reopen still rolls the drawing back.
        self.assertTrue(reopened.can_undo)


class TimelineAudioTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.c = controller(self.td.name)
        self.c.new_project("Timeline", template="blank_2d")
        self.wav = write_wav(Path(self.td.name) / "voice.wav",
                             seconds=1.0)

    def tearDown(self):
        self.td.cleanup()

    def test_multi_track_types_flags_snap_scrub_keyframes(self):
        c = self.c
        text = c.add_timeline_track("text", name="title")
        clip = c.add_timeline_clip(text["id"], label="Title",
                                   start=0.5, duration=1.0)
        image = c.add_timeline_track("image", name="bg")
        effect = c.add_timeline_track("effect", name="glow")
        audio = c.add_timeline_track("audio", name="music")
        types = {t["type"] for t in c.editor_tracks()}
        self.assertTrue({"motion", "text", "image", "effect",
                         "audio"} <= types)
        self.assertEqual(effect["type"], "effect")
        self.assertEqual(image["type"], "image")
        self.assertEqual(audio["type"], "audio")
        # Flags: hide/mute/lock; locked refuses clip edits.
        c.set_track_flags(text["id"], visible=False, muted=True)
        row = next(t for t in c.editor_tracks()
                   if t["id"] == text["id"])
        self.assertFalse(row["visible"])
        self.assertTrue(row["muted"])
        c.set_track_flags(text["id"], locked=True)
        with self.assertRaises(ValidationError):
            c.move_clip(text["id"], clip["id"], 1.0)
        c.set_track_flags(text["id"], locked=False, visible=True,
                          muted=False)
        # Motion mute disables sampling layer.
        c.set_track_flags("motion:base", muted=True)
        self.assertFalse(c.project.timeline.layers[0].enabled)
        c.set_track_flags("motion:base", muted=False)
        self.assertTrue(c.project.timeline.layers[0].enabled)
        # Snapping to frame grid + clip edges; scrub/step.
        c.set_snapping(enabled=True)
        self.assertAlmostEqual(c.snap_time(0.51), 0.5, places=6)
        c.scrub_to(1.0)
        self.assertEqual(c.playhead, 1.0)
        c.step_frame(1)
        self.assertAlmostEqual(c.playhead, 1.0 + 1 / c.project.fps)
        c.scrub_frame(0)
        self.assertEqual(c.playhead, 0.0)
        # Keyframe interpolation through the real sampler.
        c.add_keyframe("main", "shape_1.y", 0.0, 100.0, "linear")
        c.add_keyframe("main", "shape_1.y", 2.0, 300.0, "linear")
        self.assertAlmostEqual(
            c.keyframe_value_at("main", "shape_1.y", 1.0), 200.0)
        c.set_keyframe_interp("main", "shape_1.y", 0.0, "stepped")
        self.assertAlmostEqual(
            c.keyframe_value_at("main", "shape_1.y", 1.0), 100.0)
        rows = c.timeline_rows()
        self.assertIn("editor_tracks", rows)
        self.assertTrue(rows["layers"])  # legacy keys preserved

    def test_clip_move_trim_split_duplicate_delete(self):
        c = self.c
        track = c.add_timeline_track("video", name="plate")
        clip = c.add_timeline_clip(track["id"], label="Plate",
                                   start=0.0, duration=2.0,
                                   source_in=0.25)
        c.move_clip(track["id"], clip["id"], 1.0, snap=False)
        c.trim_clip(track["id"], clip["id"], duration=1.5,
                    source_in=0.5)
        left, right = c.split_clip(track["id"], clip["id"], 1.75)
        self.assertEqual(left["duration"], 0.75)
        self.assertEqual(right["source_in"], 1.25)
        copy = c.duplicate_clip(track["id"], right["id"])
        self.assertEqual(copy["start"], right["end"])
        c.delete_clip(track["id"], copy["id"])
        row = next(t for t in c.editor_tracks()
                   if t["id"] == track["id"])
        self.assertEqual(len(row["clips"]), 2)
        # Motion placement clips dispatch to placements.
        motion_clip = c.add_timeline_clip(
            "motion:base", label="main", start=2.0, duration=1.0)
        c.move_clip("motion:base", motion_clip.id, 2.5, snap=False)
        c.trim_clip("motion:base", motion_clip.id, duration=0.5,
                    source_in=0.25)
        left, right = c.split_clip("motion:base", motion_clip.id, 2.75)
        self.assertEqual(right.offset, 0.5)
        c.duplicate_clip("motion:base", right.id)
        c.delete_clip("motion:base", right.id)
        # Undo covers timeline edits.
        c.undo()
        ids = {clip["id"] for t in c.editor_tracks()
                if t["id"] == "motion:base" for clip in t["clips"]}
        self.assertIn(right.id, ids)
        # Cel track clip move/trim drives viewport placement.
        c.create_cel_sequence("walk", blank_count=2, width=32,
                              height=32)
        c.move_clip("cel:walk", "walk", 1.0, snap=False)
        c.trim_clip("cel:walk", "walk", duration=0.1)
        c.set_time(0.5)
        self.assertFalse([i for i in c.viewport_items()
                          if i["kind"] == "cel"])
        c.set_time(1.05)
        self.assertTrue([i for i in c.viewport_items()
                         if i["kind"] == "cel"])
        c.set_track_flags("cel:walk", visible=False)
        self.assertFalse([i for i in c.viewport_items()
                          if i["kind"] == "cel"])

    def test_audio_import_waveform_trim_gain_pan_fades_mixdown(self):
        c = self.c
        clip = c.import_audio(self.wav, kind="dialogue", start=0.25,
                              gain_db=-3.0, pan=-0.5)
        tracks = c.audio_tracks()
        self.assertEqual(len(tracks), 1)
        track_id = tracks[0]["id"]
        self.assertAlmostEqual(clip.duration, 1.0, places=3)
        wave_data = c.waveform(track_id=track_id, clip_id=clip.id,
                               buckets=50)
        self.assertEqual(len(wave_data["peaks"]), 50)
        self.assertGreater(max(p[1] for p in wave_data["peaks"]), 0.3)
        # Trim + source-in: waveform window shrinks to the clip.
        c.set_audio_clip(track_id, clip.id, source_in=0.5,
                         duration=0.25, gain_db=-6.0, pan=1.0,
                         fade_in=0.05, fade_out=0.05)
        trimmed = c.waveform(track_id=track_id, clip_id=clip.id,
                             buckets=10)
        self.assertAlmostEqual(trimmed["duration"], 0.25, places=3)
        row = c.audio_tracks()[0]["clips"][0]
        self.assertEqual((row["source_in"], row["gain_db"],
                          row["pan"]), (0.5, -6.0, 1.0))
        # Split / duplicate / move through generic clip ops.
        left, right = c.split_clip(f"audio:{track_id}", clip.id, 0.375)
        self.assertAlmostEqual(right.source_in, 0.625)
        copy = c.duplicate_clip(f"audio:{track_id}", right.id)
        c.move_clip(f"audio:{track_id}", copy.id, 1.0, snap=False)
        # Mixdown: pan hard right -> left channel near silent,
        # clip start offset honoured in total duration.
        c.delete_audio_clip(track_id, left.id)
        c.delete_audio_clip(track_id, right.id)
        out = Path(self.td.name) / "mix.wav"
        result = c.mixdown_audio(out)
        self.assertEqual(result["clips"], 1)
        self.assertAlmostEqual(result["duration"], 1.125, places=3)
        rate, channels = __import__(
            "xsx.audio_analysis", fromlist=["x"]).read_wav_samples(out)
        self.assertEqual(rate, 8000)
        left_peak = max(abs(s) for s in channels[0])
        right_peak = max(abs(s) for s in channels[1])
        self.assertGreater(right_peak, 0.05)
        self.assertLess(left_peak, right_peak * 0.2)
        # Muted track mixes nothing; persistence keeps clip pan.
        c.set_track_flags(f"audio:{track_id}", muted=True)
        with self.assertRaises(ValidationError):
            c.mixdown_audio(Path(self.td.name) / "none.wav")
        c.set_track_flags(f"audio:{track_id}", muted=False)
        project_dir = Path(self.td.name) / "proj"
        c.save(project_dir)
        reopened = controller(self.td.name)
        reopened.open_project(project_dir)
        self.assertEqual(
            reopened.audio_tracks()[0]["clips"][0]["pan"], 1.0)
        asset = reopened.project.asset(
            reopened.audio_tracks()[0]["clips"][0]["asset_id"])
        self.assertTrue((project_dir / asset.path).is_file())
        self.assertEqual(
            len(reopened.waveform(asset_id=asset.id,
                                  buckets=5)["peaks"]), 5)


if __name__ == "__main__":
    unittest.main()
