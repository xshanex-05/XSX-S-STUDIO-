"""Portability tests for the part1 asset compose scripts.

The scripts must run from a fresh checkout on any machine: no hard-coded
personal paths, a uniform --input/--output/--logo/--font CLI, clear errors
for missing inputs, font fallback, and auto-created output directories.

Scripts are exercised as subprocesses (the way a user runs them) writing
only into temporary directories.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = REPO_ROOT / "part1" / "assets"
SCRIPTS = {
    "v1": ASSETS_DIR / "compose_profile_background.py",
    "v2": ASSETS_DIR / "compose_profile_background_v2.py",
    "v3": ASSETS_DIR / "compose_profile_v3.py",
}

# Fragments that would betray a personal / machine-specific path.
PERSONAL_PATH_FRAGMENTS = ("~/workspace", "/home/", "your_files", "C:\\Users")


def run_script(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        timeout=300,
    )


def make_base_image(path: Path, size=(640, 640), colour=(18, 28, 48)) -> Path:
    Image.new("RGB", size, colour).save(path)
    return path


def make_logo_image(path: Path) -> Path:
    """White mark on a near-black background, like the real logo JPG."""
    im = Image.new("RGB", (400, 200), (22, 22, 22))
    d = ImageDraw.Draw(im)
    d.rectangle([60, 50, 340, 150], fill=(255, 255, 255))
    im.save(path)
    return path


class TestAssetScriptsPortable(unittest.TestCase):
    def test_scripts_exist_and_have_no_personal_paths(self):
        for name, script in SCRIPTS.items():
            with self.subTest(script=name):
                self.assertTrue(script.is_file(), f"missing script: {script}")
                source = script.read_text(encoding="utf-8")
                for fragment in PERSONAL_PATH_FRAGMENTS:
                    self.assertNotIn(
                        fragment, source,
                        f"{script.name} still contains personal path {fragment!r}",
                    )

    def test_help_lists_portable_cli(self):
        for name, script in SCRIPTS.items():
            with self.subTest(script=name):
                result = run_script(script, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                for flag in ("--input", "--output", "--logo", "--font"):
                    self.assertIn(flag, result.stdout)

    def test_missing_input_is_a_clear_error_not_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "does-not-exist.png")
            for name, script in SCRIPTS.items():
                with self.subTest(script=name):
                    result = run_script(script, "--input", missing)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("not found", result.stderr)
                    self.assertIn("--input", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_missing_logo_and_font_are_clear_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "does-not-exist.bin")
            for name, script in SCRIPTS.items():
                with self.subTest(script=name, flag="--logo"):
                    result = run_script(script, "--logo", missing)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("not found", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                with self.subTest(script=name, flag="--font"):
                    # v1 also needs its base images, but the font check must
                    # not turn into a traceback either way.
                    result = run_script(script, "--font", missing)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("not found", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_v1_composes_from_explicit_inputs_into_new_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            profile_base = make_base_image(tmp / "profile-base.png")
            background_base = make_base_image(
                tmp / "background-base.png", size=(540, 960), colour=(10, 20, 36)
            )
            logo = make_logo_image(tmp / "logo.png")
            output = tmp / "nested" / "out" / "profile.png"
            background_output = tmp / "nested" / "out" / "background.png"

            result = run_script(
                SCRIPTS["v1"],
                "--input", str(profile_base),
                "--background-input", str(background_base),
                "--logo", str(logo),
                "--output", str(output),
                "--background-output", str(background_output),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with Image.open(output) as im:
                self.assertEqual(im.size, (1080, 1080))
            with Image.open(background_output) as im:
                self.assertEqual(im.size, (1080, 1920))
            # QC previews land next to the output by default.
            self.assertTrue((output.parent / "qc" / "xsx-profile-390.png").is_file())

    def test_v2_composes_without_any_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            output = tmp / "deep" / "profile-v2.png"
            background_output = tmp / "deep" / "background-v2.png"
            result = run_script(
                SCRIPTS["v2"],
                "--output", str(output),
                "--background-output", str(background_output),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with Image.open(output) as im:
                self.assertEqual(im.size, (1080, 1080))
            with Image.open(background_output) as im:
                self.assertEqual(im.size, (1080, 1920))

    def test_v3_composes_with_optional_input_and_logo(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            base = make_base_image(tmp / "base.png")
            logo = make_logo_image(tmp / "logo.png")
            output = tmp / "deep" / "profile-v3.png"
            result = run_script(
                SCRIPTS["v3"],
                "--input", str(base),
                "--logo", str(logo),
                "--output", str(output),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with Image.open(output) as im:
                self.assertEqual(im.size, (1080, 1080))


if __name__ == "__main__":
    unittest.main()
