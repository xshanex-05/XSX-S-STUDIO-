"""Production render/export dependability + install reproducibility.

Covers: preview/final presets, resolution/fps/frame-range validation,
queue visibility + real overall progress, cancel/recovery, cache
stale prevention, frame ordering, MP4 + PNG sequence + audio mux,
ffprobe validation, failure messages, clean install without the
repo, dependency detection (Python/Tkinter/Pillow/Blender/ffmpeg),
project preservation on repair/uninstall, reproducible package +
sha256, and Android Gradle/manual-APK build sanity (no secrets).

Windows/PowerShell execution is NOT covered here (no Windows in
this environment); the .ps1 scripts are checked structurally.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "platform/desktop"))
from xsx.errors import RenderError, ValidationError  # noqa: E402
from xsx.render import (  # noqa: E402
    ExportSpec, FrameRange, JobPlan, RENDER_PRESETS, RenderCancelled,
    RenderQueue, RenderSpec, apply_render_preset, execute_export,
    ffmpeg_command, parse_ffprobe, validate_frame_sequence,
    validate_probe)
from xsx_desktop import installer  # noqa: E402
import build_exe  # noqa: E402
import build_package as pkg  # noqa: E402

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def make_plan(frames=(1, 2, 3), **kw):
    data = dict(kind="render", project_name="P", project_hash="h",
                frames=frames,
                render_spec={"fps": 24, "width": 64, "height": 64},
                output_paths={f: f"render/frame_{f:04d}.png"
                              for f in frames})
    data.update(kw)
    return JobPlan(**data)


def write_png(path, size=(64, 64), color=(10, 20, 30)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


class PresetAndValidationTests(unittest.TestCase):
    def test_preview_and_final_presets(self):
        self.assertEqual(set(RENDER_PRESETS), {"preview", "final"})
        spec = RenderSpec(width=1081, height=1921, fps=24, samples=64)
        export = ExportSpec()
        preview_spec, preview_export = apply_render_preset(
            spec, export, "preview")
        # Half resolution, rounded down to even; samples capped;
        # fps/paths untouched; originals not mutated.
        self.assertEqual((preview_spec.width, preview_spec.height),
                         (540, 960))
        self.assertEqual(preview_spec.samples, 16)
        self.assertEqual(preview_spec.fps, 24)
        self.assertEqual(preview_export.crf, 23)
        self.assertEqual(preview_export.preset, "veryfast")
        self.assertEqual((spec.width, spec.samples), (1081, 64))
        final_spec, final_export = apply_render_preset(
            spec, export, "final")
        self.assertEqual((final_spec.width, final_spec.samples),
                         (1081, 64))
        self.assertEqual(final_export.crf, 18)
        with self.assertRaises(ValidationError):
            apply_render_preset(spec, export, "ultra")

    def test_resolution_fps_and_range_validation(self):
        for kw in (dict(width=0), dict(width=20000), dict(fps=0),
                   dict(fps=1000), dict(frame_start=0),
                   dict(image_format="jpeg"),  # pattern still .png
                   dict(denoise="yes")):
            with self.assertRaises(ValidationError, msg=str(kw)):
                RenderSpec(**kw)
        with self.assertRaises(ValidationError):
            FrameRange.parse("1-999999999")
        self.assertEqual(FrameRange.parse("3,1-2"), (3, 1, 2))

    def test_export_combination_validation(self):
        for kw in (dict(container="webm"),  # libx264 in webm
                   dict(container="gif"),
                   dict(codec="prores_ks"),  # prores in mp4 + pix_fmt
                   dict(output_path="export/final.mov"),
                   dict(preset="ludicrous"),
                   dict(audio_codec="flac"),
                   dict(audio_bitrate="loud"),
                   dict(audio_path="../outside.wav"),
                   dict(audio_path="C:\\evil.wav")):
            with self.assertRaises(ValidationError, msg=str(kw)):
                ExportSpec(**kw)
        ok = ExportSpec(container="mov", codec="prores_ks",
                        pix_fmt="yuv422p10le",
                        output_path="export/final.mov")
        self.assertEqual(ok.codec, "prores_ks")

    def test_ffmpeg_command_audio_never_truncates_video(self):
        command = ffmpeg_command(
            RenderSpec(width=64, height=64, fps=24),
            ExportSpec(audio_path="audio/mix.wav"), FrameRange(1, 48))
        self.assertNotIn("-shortest", command)
        self.assertIn("apad", command)
        self.assertIn("+faststart", command)
        self.assertEqual(command[command.index("-t") + 1], "2")
        with self.assertRaises(ValidationError) as ctx:
            ffmpeg_command(RenderSpec(width=63, height=64),
                           ExportSpec(), FrameRange(1, 2))
        self.assertIn("even", str(ctx.exception))


class QueueDependabilityTests(unittest.TestCase):
    def test_status_visibility_and_overall_progress(self):
        with tempfile.TemporaryDirectory() as td:
            plan_a, plan_b = make_plan((3, 1, 2)), make_plan(
                (1,), project_hash="other",
                output_paths={1: "render/other_0001.png"})
            queue = RenderQueue([plan_a, plan_b],
                                state_path=Path(td) / "s.json", root=td)
            status = queue.status()
            self.assertEqual(status["frames_total"], 4)
            self.assertEqual(status["frames_pending"], 4)
            self.assertEqual(status["jobs"][0]["pending"], [1, 2, 3])
            calls, events = [], []
            report = queue.execute(
                lambda p, f, o: calls.append(f) or b"x",
                on_progress=events.append)
            self.assertTrue(report["ok"])
            # Ascending frame order per job regardless of authored.
            self.assertEqual(calls, [1, 2, 3, 1])
            self.assertEqual(events[-1]["overall_fraction"], 1.0)
            self.assertEqual(events[-1]["overall_total"], 4)
            self.assertIsNotNone(events[-1]["eta_seconds"])
            status = RenderQueue(
                [plan_a, plan_b], state_path=Path(td) / "s.json",
                root=td).status()
            self.assertEqual(status["fraction_cached"], 1.0)

    def test_cancel_stops_later_jobs_and_resumes(self):
        with tempfile.TemporaryDirectory() as td:
            plans = [make_plan((1, 2)),
                     make_plan((1,), project_hash="b",
                               output_paths={1: "render/b.png"})]
            seen = []
            report = RenderQueue(
                plans, state_path=Path(td) / "s.json", root=td).execute(
                    lambda p, f, o: b"x",
                    should_cancel=lambda: bool(seen),
                    on_progress=seen.append)
            self.assertTrue(report["cancelled"])
            self.assertEqual(report["completed"], 1)
            self.assertEqual(report["remaining"], 2)
            resumed = RenderQueue(
                plans, state_path=Path(td) / "s.json", root=td).execute(
                    lambda p, f, o: b"y")
            self.assertTrue(resumed["ok"])
            self.assertEqual(resumed["skipped"], 1)

    def test_stale_and_partial_frames_never_survive_failure(self):
        with tempfile.TemporaryDirectory() as td:
            stale = Path(td) / "render/frame_0001.png"
            stale.parent.mkdir(parents=True)
            stale.write_bytes(b"stale-from-old-project")

            def broken(plan, frame, output):
                output.write_bytes(b"partial")
                raise RuntimeError("backend exploded")

            report = RenderQueue([make_plan((1,))], root=td).execute(
                broken)
            self.assertEqual(report["failed"], 1)
            self.assertFalse(stale.exists())  # no stale/partial left
            self.assertIn("hint", list(
                report["jobs"].values())[0]["failed"][0])
            # Wrong return type with a pre-existing file is a failure,
            # not a silent pass on the stale file.
            stale.write_bytes(b"stale")
            report = RenderQueue([make_plan((1,))], root=td).execute(
                lambda p, f, o: 42)
            self.assertEqual(report["failed"], 1)
            self.assertFalse(stale.exists())

    def test_corrupt_state_recovers_and_tampered_frame_rerenders(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "s.json"
            state.write_text("{not json")
            queue = RenderQueue([make_plan((1,))], state_path=state,
                                root=td)
            self.assertIsNotNone(queue.state_recovered)
            self.assertTrue(list(Path(td).glob("s.json.corrupt*")))
            queue.execute(lambda p, f, o: b"good")
            frame = Path(td) / "render/frame_0001.png"
            frame.write_bytes(b"tampered!")
            calls = []
            report = RenderQueue(
                [make_plan((1,))], state_path=state, root=td).execute(
                    lambda p, f, o: calls.append(f) or b"good")
            self.assertEqual(calls, [1])  # hash mismatch re-renders
            self.assertEqual(report["completed"], 1)


class SequenceAndProbeTests(unittest.TestCase):
    def test_png_sequence_validation(self):
        with tempfile.TemporaryDirectory() as td:
            spec = RenderSpec(width=64, height=64, fps=24)
            for frame in (1, 2, 4):
                write_png(Path(td) / spec.frame_path(frame))
            write_png(Path(td) / spec.frame_path(3), size=(32, 32))
            write_png(Path(td) / spec.frame_path(99))  # stale extra
            result = validate_frame_sequence(td, spec, FrameRange(1, 5))
            self.assertFalse(result["ok"])
            self.assertEqual(result["missing"], [5])
            self.assertEqual(result["wrong_size"][0]["frame"], 3)
            self.assertEqual(result["extra"], ["frame_0099.png"])
            self.assertEqual(result["ordered_paths"][0],
                             "render/frame_0001.png")

    def test_probe_parsing_and_validation(self):
        probe = parse_ffprobe(json.dumps({"streams": [
            {"codec_type": "video", "codec_name": "mjpeg",
             "width": 10, "height": 10, "avg_frame_rate": "0/0",
             "disposition": {"attached_pic": 1}},
            {"codec_type": "video", "codec_name": "h264",
             "width": "64", "height": 64, "avg_frame_rate": "24/1",
             "nb_frames": "48"},
            {"codec_type": "audio", "codec_name": "aac"}],
            "format": {"duration": "2.0", "filename": "x.mp4"}}))
        self.assertEqual((probe.width, probe.video_codec), (64, "h264"))
        spec = RenderSpec(width=64, height=64, fps=24)
        self.assertEqual(validate_probe(
            probe, spec, ExportSpec(), FrameRange(1, 48),
            expect_audio=True), [])
        problems = validate_probe(
            probe, spec, ExportSpec(), FrameRange(1, 24),
            expect_audio=False)
        self.assertTrue(any("frame count" in p for p in problems))
        self.assertTrue(any("unexpected audio" in p for p in problems))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe not installed")
class RealExportTests(unittest.TestCase):
    def _sequence(self, td, frames=24):
        spec = RenderSpec(width=64, height=64, fps=24)
        for frame in range(1, frames + 1):
            write_png(Path(td) / spec.frame_path(frame),
                      color=(frame * 8 % 255, 40, 90))
        return spec

    def test_mp4_export_with_audio_mux_and_progress(self):
        with tempfile.TemporaryDirectory() as td:
            spec = self._sequence(td)
            audio = Path(td) / "audio/mix.wav"
            audio.parent.mkdir()
            with wave.open(str(audio), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(48000)
                wav.writeframes(b"\x00\x10" * 24000)  # 0.5s < 1s video
            events = []
            result = execute_export(
                spec, ExportSpec(audio_path="audio/mix.wav"),
                FrameRange(1, 24), root=td, on_progress=events.append)
            self.assertTrue(result["ok"])
            self.assertEqual(result["probe"]["video_codec"], "h264")
            self.assertEqual(result["probe"]["audio_codec"], "aac")
            # Short audio padded, video not truncated to 0.5s.
            self.assertAlmostEqual(result["probe"]["duration"], 1.0,
                                   delta=0.15)
            self.assertTrue(events)
            self.assertFalse(list(Path(td).rglob("*.partial.*")))

    def test_missing_frame_fails_before_touching_old_export(self):
        with tempfile.TemporaryDirectory() as td:
            spec = self._sequence(td, frames=23)
            old = Path(td) / "export/final.mp4"
            old.parent.mkdir()
            old.write_bytes(b"previous-export")
            with self.assertRaises(RenderError) as ctx:
                execute_export(spec, ExportSpec(), FrameRange(1, 24),
                               root=td)
            self.assertIn("missing=[24]", str(ctx.exception))
            self.assertEqual(old.read_bytes(), b"previous-export")

    def test_cancel_before_encode_and_missing_ffmpeg_message(self):
        with tempfile.TemporaryDirectory() as td:
            spec = self._sequence(td)
            with self.assertRaises(RenderCancelled):
                execute_export(spec, ExportSpec(), FrameRange(1, 24),
                               root=td, should_cancel=lambda: True)
            self.assertFalse((Path(td) / "export/final.mp4").exists())
            with self.assertRaises(RenderError) as ctx:
                execute_export(spec, ExportSpec(), FrameRange(1, 24),
                               root=td, ffmpeg="ffmpeg-does-not-exist",
                               command=["ffmpeg-does-not-exist", "-y",
                                        "export/final.mp4"])
            self.assertIn("ffmpeg not found", str(ctx.exception))


class InstallDependabilityTests(unittest.TestCase):
    def test_clean_install_without_repo(self):
        """Extracted zip -> install in temp -> run with only the
        installed tree importable; the repo must not leak in."""
        with tempfile.TemporaryDirectory() as td:
            built = pkg.build_package(root, Path(td) / "pkg.zip")
            self.assertTrue(pkg.verify_package(built["path"])["ok"])
            extracted = Path(td) / "extracted"
            with zipfile.ZipFile(built["path"]) as archive:
                archive.extractall(extracted)
            dest, data = Path(td) / "app", Path(td) / "data"
            result = installer.install(
                extracted, dest, data,
                python_executable=sys.executable)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["package_manifest"]["ok"])
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join(
                [str(dest), str(dest / "platform/desktop"),
                 str(dest / "platform/sync")])
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            code = (
                "import sys, xsx\n"
                f"assert xsx.__file__.startswith({str(dest)!r}), "
                "xsx.__file__\n"
                f"assert {str(root)!r} not in sys.path, sys.path\n"
                "from xsx_desktop.controller import StudioController\n"
                "c = StudioController()\n"
                "c.new_project('Clean', template='blank_2d')\n"
                f"c.save({str(data / 'projects' / 'clean')!r})\n"
                "print('clean-install-ok')\n")
            proc = subprocess.run(
                [sys.executable, "-c", code], env=env,
                capture_output=True, text=True, cwd=td, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("clean-install-ok", proc.stdout)
            # Projects survive repair and uninstall.
            keep = data / "projects" / "keep.txt"
            keep.write_text("mine")
            self.assertTrue(installer.install(
                extracted, dest, data,
                python_executable=sys.executable, repair=True)["ok"])
            self.assertEqual(keep.read_text(), "mine")
            removed = installer.uninstall(dest, data)
            self.assertTrue(removed["data_preserved"])
            self.assertEqual(keep.read_text(), "mine")

    def test_tampered_package_and_purge_guard(self):
        with tempfile.TemporaryDirectory() as td:
            built = pkg.build_package(root, Path(td) / "pkg.zip")
            extracted = Path(td) / "extracted"
            with zipfile.ZipFile(built["path"]) as archive:
                archive.extractall(extracted)
            (extracted / "xsx/render.py").write_text("tampered")
            with self.assertRaises(installer.InstallError) as ctx:
                installer.install(extracted, Path(td) / "app",
                                  Path(td) / "data",
                                  python_executable=sys.executable)
            self.assertIn("PACKAGE-MANIFEST", str(ctx.exception))
            # verify_package catches a tampered archive/sidecar.
            self.assertTrue(pkg.verify_package(built["path"])["ok"])
            Path(built["sidecar"]).write_text("0" * 64 + "  pkg.zip\n")
            self.assertFalse(pkg.verify_package(built["path"])["ok"])
            # Purge guard fires before anything is deleted.
            dest, data = Path(td) / "app2", Path(td) / "data2"
            installer.install(root, dest, data,
                              python_executable=sys.executable)
            with self.assertRaises(installer.InstallError):
                installer.uninstall(dest, Path(td), purge_data=True)
            self.assertTrue((dest / "xsx/__init__.py").is_file())

    def test_secret_and_symlink_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "src"
            for tree in installer.PACKAGE_TREES:
                (source / tree).mkdir(parents=True)
                (source / tree / "mod.py").write_text("x = 1\n")
            (source / "requirements.txt").write_text("")
            (source / "xsx/.env").write_text("TOKEN=nope")
            (source / "xsx/release.keystore").write_bytes(b"nope")
            outside = Path(td) / "outside.txt"
            outside.write_text("secret")
            try:
                (source / "xsx/linked.py").symlink_to(outside)
            except OSError:
                pass
            files = installer.package_files(source)
            self.assertNotIn("xsx/.env", files)
            self.assertNotIn("xsx/release.keystore", files)
            self.assertNotIn("xsx/linked.py", files)
            with self.assertRaises(SystemExit):
                pkg.build_package(source, Path(td) / "out.zip")

    def test_reproducible_package_and_sha256(self):
        with tempfile.TemporaryDirectory() as td:
            first = pkg.build_package(root, Path(td) / "a.zip")
            second = pkg.build_package(root, Path(td) / "b.zip")
            self.assertEqual(first["sha256"], second["sha256"])
            digest = hashlib.sha256(
                Path(first["path"]).read_bytes()).hexdigest()
            self.assertEqual(digest, first["sha256"])
            self.assertIn(digest, Path(first["sidecar"]).read_text())
            with zipfile.ZipFile(first["path"]) as archive:
                for info in archive.infolist():
                    self.assertEqual(info.create_system, 3)
                    self.assertEqual(info.date_time, (2024, 1, 1, 0, 0, 0))

    def test_dependency_detection(self):
        report = installer.dependency_report(sys.executable)
        self.assertTrue(report["ok"], report["problems"])
        selected = report["python"]["selected"]
        self.assertTrue(selected["tkinter"])
        self.assertTrue(selected["pillow_ok"], selected)
        self.assertIn("blender", report)
        self.assertIn("ffmpeg_tools", report)
        if HAS_FFMPEG:
            self.assertTrue(report["ffmpeg_tools"]["available"])
            self.assertIn("ffmpeg version",
                          report["ffmpeg_tools"]["versions"]["ffmpeg"])
        with tempfile.TemporaryDirectory() as td:
            for name in ("ffmpeg", "ffprobe"):
                fake = Path(td) / name
                fake.write_text(f"#!/bin/sh\necho '{name} version 7.0'\n")
                fake.chmod(0o755)
            found = installer.detect_ffmpeg(
                env={"XSX_FFMPEG": str(Path(td) / "ffmpeg")},
                which=lambda _n: None)
            self.assertTrue(found["available"])
            missing = installer.detect_ffmpeg(
                env={}, which=lambda _n: None)
            self.assertFalse(missing["available"])
            self.assertIn("XSX_FFMPEG", missing["hint"])

    def test_build_exe_readiness_honesty(self):
        state = build_exe.readiness()
        self.assertTrue(state["python_ok"])
        self.assertTrue(state["pillow_ok"], state)
        self.assertTrue(state["spec_entrypoint"])
        if state["platform"] != "Windows":
            self.assertFalse(state["produces_windows_exe"])


class AndroidBuildSanityTests(unittest.TestCase):
    android = root / "platform/android"

    def test_gradle_config_sane_for_normal_machine(self):
        props = (self.android / "gradle.properties").read_text()
        heap = re.search(r"-Xmx(\d+)m", props)
        self.assertGreaterEqual(int(heap.group(1)), 2048)
        self.assertNotIn("org.gradle.daemon=false", props)
        self.assertNotIn("org.gradle.parallel=false", props)
        wrapper = (self.android / "gradle/wrapper"
                   / "gradle-wrapper.properties").read_text()
        self.assertIn("https\\://services.gradle.org", wrapper)
        sha = re.search(r"distributionSha256Sum=([0-9a-f]{64})",
                        wrapper)
        self.assertIsNotNone(sha)

    def test_no_secrets_in_android_build_files(self):
        for rel in ("build.gradle.kts", "settings.gradle.kts",
                    "app/build.gradle.kts", "gradle.properties"):
            text = (self.android / rel).read_text()
            self.assertIsNone(
                re.search(r'(storePassword|keyPassword)\s*=\s*"', text),
                rel)
            self.assertNotIn("local.properties", text)
        app = (self.android / "app/build.gradle.kts").read_text()
        self.assertIn('System.getenv("XSX_ANDROID_KEYSTORE")', app)
        self.assertFalse((self.android / "local.properties")
                         .exists() and
                         "sdk.dir" in subprocess.run(
                             ["git", "-C", str(root), "ls-files",
                              "platform/android/local.properties"],
                             capture_output=True, text=True).stdout)

    def test_manual_apk_script_helpers_and_dry_run(self):
        script = self.android / "scripts/build-apk-manual.py"
        spec = importlib.util.spec_from_file_location(
            "build_apk_manual", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        info = module.deterministic_zip_info("classes.dex")
        self.assertEqual(info.date_time, (2024, 1, 1, 0, 0, 0))
        self.assertEqual(
            module.secret_entries(
                ["classes.dex", "assets/.env", "lib/x.so",
                 "META-INF/release.keystore"]),
            ["assets/.env", "META-INF/release.keystore"])
        proc = subprocess.run(
            [sys.executable, str(script), "--dry-run"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("androidx.core:core-ktx", proc.stdout)
        # Concurrent manual builds must fail fast, not corrupt the
        # shared work directory.
        with tempfile.TemporaryDirectory() as td:
            module.CACHE = Path(td)
            lock = module.acquire_build_lock()
            with self.assertRaises(SystemExit):
                module.acquire_build_lock()
            module.release_build_lock(lock)
            module.release_build_lock(module.acquire_build_lock())


if __name__ == "__main__":
    unittest.main()
