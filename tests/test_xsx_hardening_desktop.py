"""Regression tests: stale desktop render, ../ containment,
frame-1-is-t=0 convention, and validation hardening.

Run: python3 -m unittest tests.test_xsx_hardening_desktop
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "platform/desktop"))

from xsx import Asset, Project, ValidationError, preview, render  # noqa: E402
from xsx.errors import RenderError, content_hash  # noqa: E402
from xsx.render import (ExportSpec, FrameRange, JobPlan,  # noqa: E402
                        RenderQueue, RenderSpec)
from xsx_desktop.controller import (RenderJob, color_hex,  # noqa: E402
                                   parse_color, render_frame_png)


class StaleRenderTests(unittest.TestCase):
    def test_garbage_frames_overwritten_and_rerun_reflects_edit(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "render"
            out.mkdir()
            for name in ("frame_0001.json", "frame_0001.png",
                         "frame_0002.json", "frame_0002.png"):
                (out / name).write_bytes(b"GARBAGE-STALE")
            project = Project.create("T", fps=10.0, duration=0.2)
            job = RenderJob(project, out)
            job._run()
            self.assertEqual(job.state, "done", job.error)
            self.assertTrue(
                (out / "frame_0001.png").read_bytes()
                .startswith(b"\x89PNG"))
            frame1 = json.loads((out / "frame_0001.json").read_text())
            frame2 = json.loads((out / "frame_0002.json").read_text())
            self.assertEqual(frame1["time"], 0.0)   # frame_0001 = t=0
            self.assertAlmostEqual(frame2["time"], 0.1)
            # Edit then re-render into the same dir: no stale frames.
            project.fps = 20.0
            job2 = RenderJob(project, out)
            job2._run()
            self.assertEqual(job2.state, "done", job2.error)
            frame2 = json.loads((out / "frame_0002.json").read_text())
            self.assertAlmostEqual(frame2["time"], 0.05)


class ContainmentTests(unittest.TestCase):
    def test_render_and_export_paths_reject_escape(self):
        for bad in ("../evil", "a/../../evil", "..\\evil", "a\\..\\evil",
                    "/abs/evil", "C:\\evil", "C:/evil"):
            with self.assertRaises(ValidationError, msg=bad):
                RenderSpec(output_dir=bad)
            with self.assertRaises(ValidationError, msg=bad):
                ExportSpec(output_path=bad + ".mp4")
        for bad in ("../frame_%04d.png", "..\\frame_%04d.png",
                    "sub/../../frame_%04d.png"):
            with self.assertRaises(ValidationError, msg=bad):
                RenderSpec(frame_pattern=bad)
        # Ordinary nested relative paths still work.
        spec = RenderSpec(output_dir="render/final",
                          frame_pattern="frame_%04d.png")
        self.assertEqual(spec.frame_path(3), "render/final/frame_0003.png")
        ExportSpec(output_path="export/final.mp4")

    def test_render_queue_output_path_cannot_escape_root(self):
        with tempfile.TemporaryDirectory() as td:
            plan = JobPlan(kind="render", project_name="P",
                           project_hash="h", frames=(1,),
                           render_spec={"fps": 24},
                           output_paths={1: "../evil.png"})
            queue = RenderQueue([plan], root=td)
            with self.assertRaises(RenderError):
                queue.execute(lambda p, f, o: b"x")
            self.assertFalse((Path(td).parent / "evil.png").exists())

    def test_save_as_copies_contained_but_not_external_assets(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            project = Project.create("T")
            project.save(base / "a" / "proj")
            inside_src = base / "inside.txt"
            inside_src.write_text("inside")
            asset = project.import_asset(inside_src, "inside")
            # External asset, as relink_assets deliberately produces.
            outside = base / "a" / "outside.txt"
            outside.write_text("outside")
            project.assets.append(
                Asset(id="ext", path="../outside.txt"))
            project.save()
            project.save_as(base / "b" / "proj2")
            # Contained asset copied into the new root...
            self.assertTrue(
                (base / "b" / "proj2" / asset.path).exists())
            # ...external asset NOT copied outside the new root.
            self.assertFalse((base / "b" / "outside.txt").exists())
            self.assertEqual(outside.read_text(), "outside")

    def test_relink_still_produces_external_path(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            project = Project.create("T")
            project.assets.append(Asset(id="m", path="assets/m.glb"))
            project.save(base / "proj")
            elsewhere = base / "elsewhere"
            elsewhere.mkdir()
            (elsewhere / "m.glb").write_bytes(b"x")
            report = project.relink_assets([elsewhere])
            self.assertTrue(
                report["relinked"]["m"].startswith(".."),
                report)
            self.assertEqual(project.missing_assets(), [])

    def test_import_asset_subdir_backslash_escape_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            project = Project.create("T")
            project.save(base / "proj")
            src = base / "x.txt"
            src.write_text("x")
            with self.assertRaises(ValidationError):
                project.import_asset(src, "x", subdir="..\\evil")
            self.assertFalse((base / "evil").exists())


class FrameTimeTests(unittest.TestCase):
    def test_sample_frame_one_is_time_zero(self):
        project = Project.create("T", fps=24.0, duration=4.0)
        self.assertEqual(project.sample_frame(1)["time"], 0.0)
        self.assertAlmostEqual(project.sample_frame(2)["time"], 1 / 24)
        self.assertAlmostEqual(project.sample_frame(25)["time"], 1.0)
        with self.assertRaises(ValidationError):
            project.sample_frame(0)
        with self.assertRaises(ValidationError):
            project.sample_frame(-3)

    def test_job_plan_cache_key_time_is_frame_minus_one(self):
        spec = {"fps": 10, "width": 10, "height": 10}
        plan = JobPlan(kind="render", project_name="P",
                       project_hash="h", frames=(1, 2),
                       render_spec=spec,
                       output_paths={1: "f1.png", 2: "f2.png"})
        expected = content_hash({
            "project_hash": "h", "revision": 0, "frame": 2,
            "time": 0.1,  # (2 - 1) / 10, not 2 / 10
            "render": spec, "backend": "blender",
            "backend_version": "1", "assets": {},
            "scene_state": "", "scene": None})
        self.assertEqual(plan.cache_key(2), expected)


class ValidationTests(unittest.TestCase):
    def test_bad_frame_patterns_are_validation_errors(self):
        for bad in ("%%", "%%04d.png", "frame_%04d_%04d.png",
                    "frame_%s.png", "frame.png"):
            with self.assertRaises(ValidationError, msg=bad):
                RenderSpec(frame_pattern=bad)
        # Pattern mutated after construction: still ValidationError,
        # never a raw TypeError from % formatting.
        spec = RenderSpec()
        spec.frame_pattern = "%%04d.png"
        with self.assertRaises(ValidationError):
            spec.frame_path(1)

    def test_negative_and_zero_frames_rejected(self):
        for make in (lambda: FrameRange(-1, 5),
                     lambda: FrameRange(0, 5),
                     lambda: FrameRange.parse("0-3"),
                     lambda: FrameRange.parse("-3-5"),
                     lambda: RenderSpec(frame_start=0),
                     lambda: RenderSpec(frame_start=-2),
                     lambda: RenderSpec(frame_start=1, frame_end=0),
                     lambda: RenderSpec(frame_start=1, frame_end=-1),
                     lambda: RenderSpec().frame_path(0),
                     lambda: RenderSpec().frame_path(-1)):
            with self.assertRaises(ValidationError):
                make()
        project = Project.create("T")
        with self.assertRaises(ValidationError):
            preview(project, frame=0)
        with self.assertRaises(ValidationError):
            render(project, frames=(1, -2))

    def test_render_frame_png_bad_size_is_clear_value_error(self):
        project = Project.create("T")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "f.png"
            for bad in ((0, 10), (10, 0), (-1, 10), (10, -5),
                        (10,), "big", None):
                with self.assertRaises(ValueError, msg=repr(bad)) as ctx:
                    render_frame_png(project, 0.0, path, size=bad)
                self.assertIn("render size", str(ctx.exception))

    def test_parse_color_clamps_like_color_hex(self):
        self.assertEqual(parse_color((2.0, -1.0, 0.5)), (1.0, 0.0, 0.5))
        self.assertEqual(color_hex(parse_color((2.0, -1.0, 0.5))),
                         "#ff0080")
        self.assertEqual(parse_color("#3366e6"),
                         (0x33 / 255, 0x66 / 255, 0xe6 / 255))
        self.assertIsNone(parse_color(None))
        with self.assertRaises(ValidationError):
            parse_color((1.0, 0.0))


if __name__ == "__main__":
    unittest.main()
