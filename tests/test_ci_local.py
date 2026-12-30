"""Tests for scripts/ci_local.py gate listing (fast: runs no gates).

The local runner mirrors .github/workflows/ci.yml; these tests pin the
gate list so a curated module cannot silently drop out of local CI.
"""

import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CI_LOCAL = REPO_ROOT / "scripts" / "ci_local.py"

# All nine curated modules, in .github/workflows/ci.yml order.
CI_YML_MODULES = [
    "tests.test_production_engine",
    "tests.test_lighting_presets",
    "tests.test_blender_import_safety",
    "tests.test_part1_scroll",
    "tests.test_lipsync",
    "tests.test_lipsync_prep",
    "tests.test_shorts_hold",
    "tests.test_ci_local",
    "tests.test_asset_scripts_portable",
]


def run_list(*extra):
    proc = subprocess.run(
        [sys.executable, str(CI_LOCAL), "--list", *extra],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)
    return proc


class TestCiLocalList(unittest.TestCase):
    def test_default_gates_match_ci_yml(self):
        proc = run_list()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("compileall", proc.stdout)
        for module in CI_YML_MODULES:
            self.assertIn(module, proc.stdout)
        self.assertIn("node", proc.stdout)
        self.assertIn("part1/code/script.js", proc.stdout)

    def test_quick_skips_compileall(self):
        proc = run_list("--quick")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("compileall", proc.stdout)
        for module in CI_YML_MODULES:
            self.assertIn(module, proc.stdout)

    def test_full_uses_discover_and_warns(self):
        proc = run_list("--full")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("discover", proc.stdout)
        self.assertIn("WARNING", proc.stdout)
        self.assertNotIn("tests.test_production_engine", proc.stdout)

    def test_quick_and_full_are_mutually_exclusive(self):
        proc = subprocess.run(
            [sys.executable, str(CI_LOCAL), "--quick", "--full", "--list"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
