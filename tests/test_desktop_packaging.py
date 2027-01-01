"""Desktop packaging: installer copy/repair/uninstall simulation,
dependency detection, zip build, PowerShell scripts, PyInstaller."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "platform/desktop"))
from xsx_desktop import installer  # noqa: E402
import build_package as pkg  # noqa: E402
import build_exe  # noqa: E402


class PackageContentsTests(unittest.TestCase):
    def test_package_files_cover_all_trees(self):
        files = installer.package_files(root)
        for tree in ("xsx", "studio_addon", "animation",
                     "platform/sync", "platform/desktop"):
            self.assertTrue(
                any(rel.startswith(tree + "/") for rel in files),
                f"no files from {tree}")
        for required in ("xsx/__init__.py",
                         "studio_addon/xsx_studio/__init__.py",
                         "animation/clip_engine.py",
                         "platform/sync/xsx_sync/server.py",
                         "platform/desktop/xsx_desktop/app.py",
                         "platform/desktop/install.ps1",
                         "platform/desktop/uninstall.ps1",
                         "platform/desktop/repair.ps1",
                         "requirements.txt"):
            self.assertIn(required, files)
        self.assertFalse(any("__pycache__" in rel or rel.endswith(".pyc")
                             for rel in files))

    def test_incomplete_source_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "xsx").mkdir()
            with self.assertRaises(installer.InstallError) as ctx:
                installer.package_files(td)
            self.assertIn("studio_addon", str(ctx.exception))

    def test_zip_build_deterministic_with_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            first = pkg.build_package(root, Path(td) / "a.zip")
            second = pkg.build_package(root, Path(td) / "b.zip")
            self.assertEqual(first["sha256"], second["sha256"])
            self.assertTrue(Path(first["sidecar"]).is_file())
            with zipfile.ZipFile(first["path"]) as archive:
                names = archive.namelist()
                manifest = json.loads(
                    archive.read("PACKAGE-MANIFEST.json"))
            self.assertIn("platform/desktop/install.ps1", names)
            self.assertIn("animation/clip_engine.py", names)
            self.assertEqual(set(manifest["files"]),
                             set(names) - {"PACKAGE-MANIFEST.json"})


class CleanInstallSimulationTests(unittest.TestCase):
    """Install into a temp dir WITH SPACES, prove the installed copy
    runs standalone, then repair + uninstall preserving user data."""

    def test_install_repair_uninstall_preserves_data(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "Clean Install Test"
            dest = base / "Program Files Like" / "XSX Studio"
            data = base / "User Data"
            result = installer.install(root, dest, data,
                                       python_executable=sys.executable)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["verification"]["ok"])
            for rel in ("xsx/__init__.py", "animation/clip_engine.py",
                        "studio_addon/xsx_studio/operators.py",
                        "platform/sync/xsx_sync/server.py",
                        "platform/desktop/xsx_desktop/app.py",
                        "requirements.txt"):
                self.assertTrue((dest / rel).is_file(), rel)
            launcher = (dest / "XSX-Studio.cmd").read_text()
            # Quoted assignments: paths with spaces stay intact.
            self.assertIn(f'set "XSX_STUDIO_HOME={dest}"', launcher)
            self.assertIn(f'set "XSX_STUDIO_DATA={data}"', launcher)
            self.assertIn("platform\\desktop", launcher)
            self.assertTrue((data / "projects").is_dir())

            # The installed copy alone can build + save a project.
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join(
                [str(dest), str(dest / "platform/desktop"),
                 str(dest / "platform/sync")])
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            code = (
                "from xsx_desktop.controller import StudioController\n"
                "c = StudioController()\n"
                "c.new_project('Installed', template='blank_2d')\n"
                "c.add_shape('circle')\n"
                f"c.save(r'{data / 'projects' / 'from install'}')\n"
                "print('installed-ok', len(c.templates()))\n")
            proc = subprocess.run([sys.executable, "-c", code], env=env,
                                  capture_output=True, text=True,
                                  cwd=str(base), timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("installed-ok 9", proc.stdout)

            # User data + an unknown file in the install dir.
            keep = data / "projects" / "keep-me.txt"
            keep.write_text("mine")
            unknown = dest / "my-notes.txt"
            unknown.write_text("do not delete")

            # Damage the install, then repair.
            (dest / "xsx/__init__.py").write_text("corrupted")
            (dest / "platform/desktop/xsx_desktop/templates.py").unlink()
            stale = dest / "xsx/old_module.py"
            stale.write_text("stale")
            manifest = json.loads(
                (dest / installer.MANIFEST_NAME).read_text())
            manifest["files"]["xsx/old_module.py"] = "0" * 64
            (dest / installer.MANIFEST_NAME).write_text(
                json.dumps(manifest))
            repaired = installer.install(
                root, dest, data, python_executable=sys.executable,
                repair=True)
            self.assertTrue(repaired["ok"], repaired)
            self.assertIn("xsx/old_module.py", repaired["removed_stale"])
            self.assertFalse(stale.exists())
            self.assertEqual(keep.read_text(), "mine")
            self.assertEqual(unknown.read_text(), "do not delete")
            self.assertTrue(installer.verify_install(
                dest, sys.executable)["ok"])

            # Uninstall: program gone, data + unknown file preserved.
            removed = installer.uninstall(dest, data)
            self.assertTrue(removed["data_preserved"])
            self.assertEqual(removed["preserved_files"], ["my-notes.txt"])
            self.assertFalse((dest / "xsx/__init__.py").exists())
            self.assertEqual(keep.read_text(), "mine")

            # Reinstall, then explicit purge removes data too.
            installer.install(root, dest, data,
                              python_executable=sys.executable)
            purged = installer.uninstall(dest, data, purge_data=True)
            self.assertTrue(purged["data_purged"])
            self.assertFalse(data.exists())

    def test_install_from_extracted_zip(self):
        with tempfile.TemporaryDirectory() as td:
            built = pkg.build_package(root, Path(td) / "pkg.zip")
            extracted = Path(td) / "Extracted Package"
            with zipfile.ZipFile(built["path"]) as archive:
                archive.extractall(extracted)
            dest = Path(td) / "Installed App"
            data = Path(td) / "App Data"
            result = installer.install(
                extracted, dest, data,
                python_executable=sys.executable)
            self.assertTrue(result["ok"], result)
            self.assertTrue((dest / "platform/desktop/install.ps1")
                            .is_file())

    def test_path_guards(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(installer.InstallError):
                installer.install(root, root / "inside", Path(td) / "d",
                                  python_executable=sys.executable)
            dest = Path(td) / "prog"
            with self.assertRaises(installer.InstallError):
                installer.install(root, dest, dest / "data",
                                  python_executable=sys.executable)
            with self.assertRaises(installer.InstallError):
                installer.uninstall(Path(td) / "unknown", Path(td) / "d")

    def test_non_admin_default_paths(self):
        env = {"LOCALAPPDATA": r"C:\Users\First Last\AppData\Local"}
        install_dir = installer.default_install_dir(env, "win32")
        data_dir = installer.default_data_dir(env, "win32")
        self.assertIn("Programs", install_dir.parts)
        self.assertNotIn("Program Files", str(install_dir))
        self.assertFalse(str(data_dir).startswith(str(install_dir)))
        self.assertFalse(str(install_dir).startswith(str(data_dir)))


class DetectionTests(unittest.TestCase):
    def test_probe_current_python(self):
        info = installer.probe_python(sys.executable)
        self.assertTrue(info["found"])
        self.assertTrue(info["ok"], info)
        self.assertTrue(info["tkinter"], info)
        self.assertIsNotNone(info["pillow"], info)

    def test_detect_python_and_report(self):
        found = installer.detect_python([sys.executable])
        self.assertTrue(found["selected"]["ok"])
        report = installer.dependency_report(sys.executable)
        self.assertTrue(report["ok"], report["problems"])
        self.assertIn("blender", report)

    def test_blender_detection_env_and_missing(self):
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "blender"
            fake.write_text("#!/bin/sh\necho 'Blender 5.2.0'\n")
            fake.chmod(0o755)
            found = installer.detect_blender(
                env={"XSX_BLENDER": str(fake)},
                which=lambda _n: None, glob_roots=[])
            self.assertTrue(found["available"])
            self.assertIn("5.2", found["version"])
            missing = installer.detect_blender(
                env={}, which=lambda _n: None, glob_roots=[])
            self.assertFalse(missing["available"])
            self.assertIn("XSX_BLENDER", missing["hint"])

    def test_installer_cli_check(self):
        script = root / "platform/desktop/xsx_desktop/installer.py"
        proc = subprocess.run(
            [sys.executable, str(script), "check",
             "--python", sys.executable],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["ok"])


class ScriptAndSpecTests(unittest.TestCase):
    def read(self, name):
        return (root / "platform/desktop" / name).read_text()

    def test_install_ps1_copies_everything_non_admin(self):
        script = self.read("install.ps1")
        for tree in ("xsx", "studio_addon", "animation",
                     "platform\\sync", "platform\\desktop"):
            self.assertIn(tree, script)
        self.assertIn("LOCALAPPDATA\\Programs\\XSXStudio", script)
        self.assertIn("Pillow>=10.1,<11", script)
        self.assertIn("XSX_BLENDER", script)
        self.assertIn("installer.py", script)
        # The old bug: copying only the desktop folder.
        self.assertNotIn('Copy-Item -Recurse -Force "$PSScriptRoot\\*"',
                         script)

    def test_uninstall_ps1_preserves_data_by_default(self):
        script = self.read("uninstall.ps1")
        self.assertIn("PurgeData", script)
        self.assertIn(".xsx-install-manifest.json", script)
        self.assertNotIn(
            'Remove-Item -Recurse -Force "$env:LOCALAPPDATA\\XSXStudio"',
            script)
        self.assertIn("install.ps1", self.read("repair.ps1"))

    def test_pyinstaller_spec_and_honest_readiness(self):
        spec = self.read("xsx-studio.spec")
        for tree in ("xsx", "studio_addon", "animation"):
            self.assertIn(tree, spec)
        self.assertIn('"bpy"', spec)
        self.assertIn("xsx_studio_main.py", spec)
        state = build_exe.readiness()
        self.assertIn("can_build_here", state)
        if state["platform"] != "Windows":
            self.assertFalse(state["produces_windows_exe"])
            self.assertTrue(any("cross-compile" in p
                                for p in state["problems"]))


if __name__ == "__main__":
    unittest.main()
