# Final test results — recount at HEAD `d640bb0` (2026-12-31)

Honest status: automated PASS is not visual PASS. Nothing here is
APPROVED or PUBLISHED, and Production Ready is NOT claimed. GitHub
Actions CI is NOT operational (workflow file local-only, GitHub App
403 on `.github/workflows/*`; see `docs/CI.md`). All results below
are local.

## Recount (discovery, not a run)

Counted 2026-12-31 with `unittest.TestLoader().discover("tests")`
at HEAD `d640bb0`:

- Full suite: **72 test modules / 791 tests** discovered.
- **67** of those carry `@unittest.expectedFailure` (superseded
  historical cycle assertions, kept verbatim and still run; an
  unexpected success fails loudly). Detail:
  `docs/FULL-TEST-TRIAGE-2026-12-30.md`.
- The previous one-line version of this file ("62 modules, 588
  tests") was the pre-engine baseline. The animation-engine batch
  added exactly 10 modules / 203 tests: 62 + 10 = 72 modules,
  588 + 203 = 791 tests. The arithmetic closes; no module was
  dropped to make the numbers fit.

## What was actually run

- Last completed **full** run: the pre-engine baseline,
  62 modules / 588 tests, 0 failures, 67 expected failures,
  0 skipped. A fresh full run of all 72 modules / 791 tests has
  NOT been done since the engine landed (`--full` is slow,
  >10 min serial). Do not quote "791 tests, 0 failures" — that
  run does not exist yet.
- **Curated gate** (`scripts/ci_local.py`, `CURATED_TESTS`):
  19 modules / 323 tests. Re-run 2026-12-31
  (`python3 scripts/ci_local.py --quick`, compileall skipped):
  curated suite PASS (15.2s), `node --check part1/code/script.js`
  PASS, RESULT: PASS. This covers all 10 new engine modules.
- The embedded `ci.yml` and `make test` still list only the older
  9 modules / 120 tests. They are subsets, not the gate. See the
  divergence note in `docs/CI.md`.

## Curated gate composition (19 modules / 323 tests)

Original nine (120 tests): test_production_engine 35,
test_lighting_presets 3, test_blender_import_safety 12,
test_part1_scroll 7, test_lipsync 23, test_lipsync_prep 14,
test_shorts_hold 15, test_ci_local 4, test_asset_scripts_portable 7.

Animation-engine ten (203 tests): test_animation_curves 26,
test_clip_engine 19, test_stop_motion 16, test_character_motion 28,
test_ik_hand_facial 36, test_cloth_hair 19, test_environment_vfx 17,
test_lighting_profiles2 16, test_camera_materials 19,
test_animation_validation 7.

Per-module counts are `countTestCases()` from the loader, so they
match what unittest will execute, including inherited test methods.

## Remaining test debt, plainly

- Fresh full-suite run at 72 / 791: NOT TESTED yet.
- GitHub matrix (Python 3.11 + 3.12, Node 20, locked deps):
  NOT TESTED; CI not operational.
- Visual / audio verdicts: outside this file entirely; owner and
  GPTWeb judge at phone size. Synthetic lip-sync tests passing is
  not real-voice validation.

## V3 addendum (2026-12-31, feature/animation-engine-v3)
- Curated gate now 22 modules / 367 tests, PASS (ci_local --quick).
- New: tests/test_lantern_v3_pipeline.py (11) in curated gate;
  adapter-integration (30) and lantern-keeper-v2 (3) also added.
- Real Blender headless integration: 17 checks PASS
  (tests/blender/test_production_animation_pipeline.py).
- Full discovery: 75 test modules on disk; no fresh full run.
- GitHub Actions: still zero runs, NOT operational.
