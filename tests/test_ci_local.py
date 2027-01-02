"""Tests for scripts/ci_local.py gate listing (fast: runs no gates).

The local runner mirrors .github/workflows/ci.yml; these tests pin the
gate list so a curated module cannot silently drop out of local CI.
"""

import importlib.util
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


# Modules that must stay in the curated gate: platform/V1/production
# coverage plus the full-integration hardening suites.  Dropping one
# silently would let that subsystem regress unnoticed.
REQUIRED_CURATED_MODULES = [
    "tests.test_xsx_platform_core",
    "tests.test_xsx_sync",
    "tests.test_desktop_packaging",
    "tests.test_v1_nodes_timeline_qc",
    "tests.test_v1_bitmap_assets",
    "tests.test_v1_audio_comp_templates",
    "tests.test_v1_character_sim_benchmark",
    "tests.test_production_2d",
    "tests.test_production_3d_sim_assets",
    "tests.test_production_render_install",
    "tests.test_production_android",
    "tests.test_integration_project",
    "tests.test_integration_sync_large",
    "tests.test_integration_desktop",
]

# Floor, not an exact count: adding curated modules must not break
# this test, but a mass deletion should.  55 as of 2027-01-02.
CURATED_COUNT_FLOOR = 55


def load_curated_tests():
    spec = importlib.util.spec_from_file_location(
        "ci_local_under_test", CI_LOCAL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.CURATED_TESTS)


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

    def test_curated_list_resolves_no_duplicates(self):
        curated = load_curated_tests()
        self.assertEqual(len(curated), len(set(curated)),
                         "duplicate curated modules: %s" % curated)
        for module in curated:
            self.assertTrue(module.startswith("tests.test_"),
                            module)
            path = REPO_ROOT / (module.replace(".", "/") + ".py")
            self.assertTrue(path.is_file(),
                            "curated module has no file: %s (%s)"
                            % (module, path))

    def test_curated_list_contains_required_modules(self):
        curated = load_curated_tests()
        for module in REQUIRED_CURATED_MODULES:
            self.assertIn(module, curated)
        for module in CI_YML_MODULES:
            self.assertIn(module, curated)

    def test_curated_count_floor(self):
        self.assertGreaterEqual(len(load_curated_tests()),
                                CURATED_COUNT_FLOOR)

    def test_quick_and_full_are_mutually_exclusive(self):
        proc = subprocess.run(
            [sys.executable, str(CI_LOCAL), "--quick", "--full", "--list"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
