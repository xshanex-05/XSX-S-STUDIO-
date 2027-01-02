#!/usr/bin/env python3
"""Local CI runner for XSX Studio (stdlib only).

Mirrors the gates in .github/workflows/ci.yml, which exists locally but
cannot be pushed through the GitHub App (403: no workflows permission),
so GitHub currently runs no CI. See docs/CI.md for background and for the
owner steps to enable real GitHub Actions.

Gates (default mode, same as ci.yml):
  1. python -m compileall -q .
  2. Curated unittest suite (CURATED_TESTS below; the embedded
     ci.yml still lists only the original nine modules).
  3. node --check part1/code/script.js (SKIP with a clear message if
     node is not installed; a skip does not fail the run).

Modes:
  --quick   Skip compileall (faster pre-push check).
  --full    Replace the curated suite with full test discovery.
            WARNING: slow (>10 min). Recount modules/tests from
            the actual run; do not trust a count written here.
            Last full discovery (2027-01-02, production-expansion
            run): PASS, 0 failures, 67 expected failures,
            1 skipped. See docs/FULL-TEST-TRIAGE-2026-12-30.md.
  --list    Print the gates for the selected mode and exit 0
            without running anything.

Exit code: 0 if every non-skipped gate passes, 1 otherwise.
Runs from the repo root regardless of the caller's cwd.
"""

import argparse
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent

# Curated suite: original nine from .github/workflows/ci.yml plus
# animation-engine and Lantern Keeper modules.  Recount tests from
# an actual run; do not trust a number written here.
CURATED_TESTS = [
    "tests.test_production_engine",
    "tests.test_lighting_presets",
    "tests.test_blender_import_safety",
    "tests.test_part1_scroll",
    "tests.test_lipsync",
    "tests.test_lipsync_prep",
    "tests.test_shorts_hold",
    "tests.test_ci_local",
    "tests.test_asset_scripts_portable",
    "tests.test_animation_curves",
    "tests.test_clip_engine",
    "tests.test_stop_motion",
    "tests.test_character_motion",
    "tests.test_ik_hand_facial",
    "tests.test_cloth_hair",
    "tests.test_environment_vfx",
    "tests.test_lighting_profiles2",
    "tests.test_camera_materials",
    "tests.test_animation_validation",
    "tests.test_adapter_integration",
    "tests.test_lantern_keeper_v2",
    "tests.test_lantern_v3_pipeline",
    "tests.test_encode_cinematic",
    "tests.test_clockwork_performance",
    "tests.test_animation_validation_rebuild",
    "tests.test_director",
    "tests.test_ferry_performance",
    "tests.test_xsx_platform_core",
    "tests.test_xsx_sync",
    "tests.test_xsx_simulation_audio",
    "tests.test_xsx_solver_audio",
    "tests.test_xsx_remaining",
    "tests.test_desktop_packaging",
    "tests.test_desktop_editor",
    "tests.test_blender_ipc",
    "tests.test_blender_ipc_addon",
    "tests.test_android_security",
    "tests.test_android_workflow",
    "tests.test_android_build",
    "tests.test_render_cache_completion",
    "tests.test_xsx_hardening_desktop",
    "tests.test_xsx_hardening_sync",
    "tests.test_desktop_cel",
    "tests.test_sync_streaming",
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

NODE_SCRIPT = "part1/code/script.js"

FULL_WARNING = (
    "WARNING: --full runs the entire discovered suite. It is slow "
    "(>10 min). Recount modules/tests from the actual run; do not "
    "trust a count written here. Last full discovery (2027-01-02, "
    "production-expansion run): PASS, 0 failures, 67 expected "
    "failures (superseded cycle assertions, still run), 1 skipped. "
    "See docs/FULL-TEST-TRIAGE-2026-12-30.md. The curated default "
    "mode is the green gate."
)


@dataclass
class Gate:
    name: str
    argv: Optional[List[str]]  # None means the gate is skipped
    skip_reason: str = ""

    def command_str(self) -> str:
        if self.argv is None:
            return "SKIP (%s)" % self.skip_reason
        return " ".join(self.argv)


def build_gates(quick: bool = False, full: bool = False) -> List[Gate]:
    """Return the ordered gate list for a mode. Pure: runs nothing."""
    python = sys.executable or "python3"
    gates: List[Gate] = []

    if not quick:
        gates.append(Gate(
            "compileall (syntax-check all Python sources)",
            [python, "-m", "compileall", "-q", "."],
        ))

    if full:
        gates.append(Gate(
            "unittest discover (FULL suite, slow; recount from "
            "the run; see triage doc)",
            [python, "-m", "unittest", "discover", "-s", "tests"],
        ))
    else:
        gates.append(Gate(
            "unittest curated suite (%d modules)" % len(CURATED_TESTS),
            [python, "-m", "unittest"] + CURATED_TESTS,
        ))

    node = shutil.which("node")
    if node is None:
        gates.append(Gate(
            "node --check %s" % NODE_SCRIPT,
            None,
            skip_reason="node not found on PATH; install Node 20+ to "
                        "enable this gate (ci.yml uses Node 20)",
        ))
    else:
        gates.append(Gate(
            "node --check %s" % NODE_SCRIPT,
            [node, "--check", NODE_SCRIPT],
        ))

    return gates


def print_gates(gates: List[Gate]) -> None:
    for i, gate in enumerate(gates, 1):
        print("%d. %s" % (i, gate.name))
        print("   $ %s" % gate.command_str())


def run_gates(gates: List[Gate]) -> int:
    results = []  # (gate, status, seconds)
    for gate in gates:
        print("=" * 70)
        print("GATE: %s" % gate.name)
        print("$ %s" % gate.command_str())
        print("-" * 70)
        if gate.argv is None:
            print("SKIPPED: %s" % gate.skip_reason)
            results.append((gate, "SKIP", 0.0))
            continue
        start = time.monotonic()
        proc = subprocess.run(gate.argv, cwd=str(REPO_ROOT))
        elapsed = time.monotonic() - start
        status = "PASS" if proc.returncode == 0 else "FAIL"
        print("-" * 70)
        print("%s: %s (%.1fs, exit %d)"
              % (status, gate.name, elapsed, proc.returncode))
        results.append((gate, status, elapsed))

    total = sum(seconds for _, _, seconds in results)
    failed = [g for g, s, _ in results if s == "FAIL"]
    print("=" * 70)
    print("CI SUMMARY")
    for gate, status, seconds in results:
        print("  %-4s  %-55s %6.1fs" % (status, gate.name, seconds))
    print("  total %.1fs" % total)
    if failed:
        print("RESULT: FAIL (%d gate(s) failed)" % len(failed))
        return 1
    print("RESULT: PASS")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the XSX Studio CI gates locally "
                    "(mirror of .github/workflows/ci.yml).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--quick", action="store_true",
                      help="skip compileall (faster pre-push check)")
    mode.add_argument("--full", action="store_true",
                      help="full test discovery instead of the curated "
                           "suite (slow; see "
                           "docs/FULL-TEST-TRIAGE-2026-12-30.md)")
    parser.add_argument("--list", action="store_true",
                        help="list the gates for the selected mode and "
                             "exit without running them")
    args = parser.parse_args(argv)

    if args.full:
        print(FULL_WARNING)
        print()

    gates = build_gates(quick=args.quick, full=args.full)
    if args.list:
        print_gates(gates)
        return 0
    return run_gates(gates)


if __name__ == "__main__":
    sys.exit(main())
