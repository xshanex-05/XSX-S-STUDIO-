# Full test suite triage — 2026-12-30

Base: HEAD `5333488`. Scope of this pass: test-suite triage only.
`REPORT.md`, `part1/code/`, and `render*` files were not edited
(another agent is working there), which is why one failure remains
below. Nothing was committed or pushed.

## Result

| | Modules | Tests run | Failures | Errors | Expected failures |
|---|---|---|---|---|---|
| Before | 61 | 552 | 67 | 0 | 0 |
| After | 61 | 552 | 0 | 0 | 67 |

Curated gate (9 modules, 91 tests at HEAD) unchanged by this pass
and re-run after the edits: PASS (109 tests at run time — the
concurrent lip-sync work had added tests to curated modules;
compileall and the node check also PASS, 13.7s total). See
"Curated list" below.

Method: per-module runs (`python -m unittest tests.<module> -v`),
3 workers, 240s per-module timeout, logs captured to `/tmp`
(`xsx-triage-before/`, `xsx-triage-after1/`, `xsx-triage-sound/`,
`xsx-triage-after2/`). A concurrent Part 1 render was saturating
the VM for most of the baseline (load average up to ~15), so all
wall times here are load-contaminated and only good for ranking,
not as benchmarks. Four modules timed out under that load
(`test_sound_v8`, `test_sound_v9`, `test_v15_demo_motion`,
`test_v16_demo_motion` at 240–300s) and were re-run to completion:
v15 demo 8/8 OK, v16 demo 16/16 OK, sound v8/v9 completed with
1 and 2 failures respectively (counted in the 67).
`tests/test_part1_burmese_render.py` appeared in the tree during
the run (other agent, not at HEAD) and is excluded from all counts.

## Categories

No real bugs, no errors, no missing assets, no import failures.
All 67 failures were assertion failures in historical cycle
("proof") tests that assert version-specific micro-metrics against
shared code that later cycles intentionally redesigned:

| Track | Failures | Superseding change (evidence) |
|---|---|---|
| Face v5–v13 (`test_face_v5`, `test_engine_v6`–`v13`) | 28 | v14 face redesign. `test_engine_v14_face.py` docstring already said older face tests "assert superseded micro-metrics … and are expected to fail against v14 by design". v14/v15/v16 face tests pass and are the current gate. |
| Hands v9–v14 (+ 3 hand tests in engine v6/v7/v8) | 23 | Hands v14/v15 redesign: thicker digits, tendon ridges cut, envelope grip intentionally NOT byte-identical to pre-v14 (`test_hands_v14.py` docstring — the 4 envelope-hash failures), v15 fixes the v14 sausage envelope fingers (`test_hands_v15.py`). v15/v16 pass. |
| Sound v7–v12 | 12 | Sound v13 intentionally raises siren presence (stem −0.49 → +0.44 dB) past the older distant-siren bounds, with documented width (0.676 → 0.667) and LRA (9.47 → 9.38) trades (`test_sound_v13.py` docstring). v13 passes; v3–v6 also still pass. |
| Reflection v8/v9 | 3 | v9/v14 grade retune (`WET_ALPHA_CAP` now 0.79; phone reflection contrast now 3.68 vs the v8/v9 >4.35/>4.65 baselines). `test_render_v14` pins the current separation mechanisms and passes. |
| Render v4 | 1 | Remaining, see below. |

## Fix applied

The 66 superseded assertions were **not** loosened, deleted, or
skipped. Each failing test got `@unittest.expectedFailure` plus a
dated comment naming the superseding cycle and pointing here.
Assertions are byte-for-byte unchanged (the diff to those 23 test
files is insertions only). The tests still run on every full run:
if a future change makes one pass again, unittest reports an
unexpected success as a failure, so the legacy gate cannot
silently rot. This matches the intent already recorded in the
v14 face docstring ("expected to fail … by design").

Rewriting the old bounds to current values was rejected: it would
falsify the historical record (e.g. the v13 lock-count bound
≥23, now 18 by v14 design) and duplicate the current-cycle tests.

## Remaining failure (1) — resolved same night

`tests.test_render_v4` `test_column_not_cone`:
`0.6594560921095582 not less than 0.63`. Confirmed superseded
baseline (v14 broader coat silhouette; `test_render_v5` and
`test_render_v14` pass as current gates) and marked
`@unittest.expectedFailure` with assertion unchanged, same as the
other 66. Full suite after: 552 tests, 0 failures, 67 expected
failures. `--full` is now green-with-expected-failures (still slow).

## Slow modules

Serial discovery is >10 min mainly because of repeated full
renders/synthesis, not test count:

- `test_sound_v3`–`v13` (9 modules): each renders the 14s
  soundtrack stems, builds a full metrics report, and re-renders
  for the determinism check — ~100–180s each under load. This is
  the single biggest block (~15+ min serial). A shared cached
  render would fix it but changes determinism semantics; not done
  here.
- `test_v15_demo_motion` / `test_v16_demo_motion`: per-frame
  character assembly over 421 frames (8/8 in 295s under load;
  16/16 in 167s after load dropped).
- `test_props_sound` 82s, `test_bob` 61s, `test_hands_v14`–`v16`
  41–53s, `test_face_hands_v4` 36s (all under load).

Practical full run: parallelise per module with a timeout, as
above; 3 workers finished the edited-module verification
(17 modules, 117 tests, 54 expected failures) in ~4 min wall
under load.

## Per-module table (before → after)

Seconds are the load-contaminated baseline run (completed re-runs
for the four timeouts). "xfail" = expected failures after.

| Module | Tests | Fail before | After | Sec |
|---|---|---|---|---|
| test_alpha_props | 11 | 0 | pass | 5.9 |
| test_animation_v3 | 32 | 0 | pass | 2.4 |
| test_asset_scripts_portable | 7 | 0 | pass | 15.3 |
| test_blender_import_safety | 12 | 0 | pass | 2.4 |
| test_bob | 4 | 0 | pass | 61.1 |
| test_body_v3 | 9 | 0 | pass | 22.9 |
| test_ci_local | 4 | 0 | pass | 1.2 |
| test_dialogue_grade | 6 | 0 | pass | 1.0 |
| test_engine_v10_face | 5 | 4 | 4 xfail | 7.5 |
| test_engine_v11_face | 5 | 4 | 4 xfail | 8.1 |
| test_engine_v12_face | 4 | 3 | 3 xfail | 7.0 |
| test_engine_v13_face | 6 | 6 | 6 xfail | 6.5 |
| test_engine_v14_face | 5 | 0 | pass | 15.6 |
| test_engine_v15_face | 4 | 0 | pass | 15.7 |
| test_engine_v16_face | 7 | 0 | pass | 17.4 |
| test_engine_v6 | 7 | 2 | 2 xfail | 1.8 |
| test_engine_v7 | 6 | 2 | 2 xfail | 5.8 |
| test_engine_v8_face | 8 | 3 | 3 xfail | 7.9 |
| test_engine_v9_face | 7 | 3 | 3 xfail | 25.1 |
| test_face_hands_v4 | 12 | 0 | pass | 36.3 |
| test_face_v5 | 11 | 4 | 4 xfail | 10.3 |
| test_hands3d_v4 | 10 | 0 | pass | 12.0 |
| test_hands_v10 | 8 | 3 | 3 xfail | 9.8 |
| test_hands_v11 | 7 | 5 | 5 xfail | 4.9 |
| test_hands_v12 | 7 | 4 | 4 xfail | 7.3 |
| test_hands_v13 | 6 | 5 | 5 xfail | 5.7 |
| test_hands_v14 | 7 | 1 | 1 xfail | 46.4 |
| test_hands_v15 | 7 | 0 | pass | 52.8 |
| test_hands_v16 | 13 | 0 | pass | 41.5 |
| test_hands_v5 | 8 | 0 | pass | 18.5 |
| test_hands_v9 | 9 | 2 | 2 xfail | 12.3 |
| test_ik_grip | 4 | 0 | pass | 3.0 |
| test_lighting_presets | 3 | 0 | pass | 0.2 |
| test_lipsync | 7 | 0 | pass | 1.4 |
| test_lipsync_prep | 12 | 0 | pass | 8.0 |
| test_part1_scroll | 7 | 0 | pass | 0.4 |
| test_production_engine | 35 | 0 | pass | 3.8 |
| test_props_sound | 13 | 0 | pass | 82.1 |
| test_reflection_v6 | 9 | 0 | pass | 7.7 |
| test_reflection_v7 | 10 | 0 | pass | 1.1 |
| test_reflection_v8 | 7 | 2 | 2 xfail | 9.8 |
| test_reflection_v9 | 7 | 1 | 1 xfail | 11.0 |
| test_render_v14 | 12 | 0 | pass | 1.8 |
| test_render_v4 | 13 | 1 | 1 xfail | 7.9 |
| test_render_v5 | 14 | 0 | pass | 2.9 |
| test_renderer_paths | 1 | 0 | pass | 15.7 |
| test_scene_v3 | 18 | 0 | pass | 4.1 |
| test_shorts_hold | 4 | 0 | pass | 4.0 |
| test_sound_v10 | 7 | 2 | 2 xfail | 131.8 |
| test_sound_v11 | 6 | 3 | 3 xfail | 133.1 |
| test_sound_v12 | 7 | 3 | 3 xfail | 135.6 |
| test_sound_v13 | 7 | 0 | pass | 144.6 |
| test_sound_v3 | 8 | 0 | pass | 136.4 |
| test_sound_v4 | 16 | 0 | pass | 140.2 |
| test_sound_v5 | 16 | 0 | pass | 120.9 |
| test_sound_v6 | 12 | 0 | pass | 119.8 |
| test_sound_v7 | 5 | 1 | 1 xfail | 114.3 |
| test_sound_v8 | 7 | 1 | 1 xfail | 99.6 |
| test_sound_v9 | 7 | 2 | 2 xfail | 98.5 |
| test_v15_demo_motion | 8 | 0 | pass | 294.9 |
| test_v16_demo_motion | 16 | 0 | pass | 166.6 |

## Curated list

Not expanded. No new production module became green in this pass;
the newly-marked modules carry expected failures and must not
enter the gate, and the other green modules are either slow
(sound, demo motion, bob, props_sound, hands v14–v16) or legacy
cycle proofs. Fast green candidates if the owner wants a wider
gate later, with baseline times: `test_animation_v3` (32 tests,
2.4s), `test_scene_v3` (18, 4.1s), `test_alpha_props` (11, 5.9s),
`test_render_v14` (12, 1.8s), `test_dialogue_grade` (6, 1.0s),
`test_ik_grip` (4, 3.0s). Adding them means updating
`scripts/ci_local.py`, `.github/workflows/ci.yml`, and the embedded
copy in `docs/CI.md` together. What did change: the `--full`
warning text in `scripts/ci_local.py` and `docs/CI.md` now states
the post-triage numbers instead of "~65 pre-existing failures".

## Files changed in this pass

23 test files (expected-failure marking only, insertions only):
`test_engine_v6`, `test_engine_v7`, `test_engine_v8_face`,
`test_engine_v9_face`, `test_engine_v10_face`,
`test_engine_v11_face`, `test_engine_v12_face`,
`test_engine_v13_face`, `test_face_v5`, `test_hands_v9`,
`test_hands_v10`, `test_hands_v11`, `test_hands_v12`,
`test_hands_v13`, `test_hands_v14`, `test_reflection_v8`,
`test_reflection_v9`, `test_sound_v7`, `test_sound_v8`,
`test_sound_v9`, `test_sound_v10`, `test_sound_v11`,
`test_sound_v12` (all under `tests/`).
Plus `scripts/ci_local.py` and `docs/CI.md` (`--full` warning
text) and this document. No source code was changed: no failure
was a source bug.

## Addendum — 2026-12-31 consistency re-run

The table above is the dated 2026-12-30 triage record (61 modules
/ 552 tests) and is not rewritten. Current tree, re-run
2026-12-31 on Python 3.12.3 / Pillow 10.2.0 / numpy 1.26.4:

| | Modules | Tests run | Failures | Errors | Expected failures | Skipped |
|---|---|---|---|---|---|---|
| 2026-12-31 | 62 | 588 | 0 | 0 | 67 | 0 |

Delta from 552, all additions, no test deleted or loosened:
`test_part1_burmese_render` +7 (the 62nd module, excluded above
because it landed during the triage run), `test_lipsync`
7 to 23 (+16), `test_lipsync_prep` 12 to 14 (+2),
`test_shorts_hold` 4 to 15 (+11, concurrent shorts-records work).
552 + 7 + 16 + 2 + 11 = 588. The 67 expected failures are the
same 67 `@unittest.expectedFailure` assertions from the triage;
none turned into an unexpected success.

Method: per-module `python -m unittest tests.<module> -v`,
3 workers, at HEAD `1db4a78` — 62 modules / 577 tests, all exit 0,
997.8s wall. `test_shorts_hold` was expanded by concurrent work
during that run, so its new 15-test version was re-run separately
afterwards (15 OK), accounting for the full 588. Serial
equivalent: `python3 scripts/ci_local.py --full` (still slow;
sound and demo-motion modules dominate).

Curated gate, same day: 9 modules / 120 tests, OK via
`python3 scripts/ci_local.py` (91 at the earlier gate, +16
lipsync, +2 lipsync_prep, +11 shorts_hold). `make test` now runs
the same 9 modules instead of a 7-module subset, and
`tests/test_ci_local.py` pins all 9. README, `docs/STATUS.md`,
`docs/CI.md`, `scripts/ci_local.py`, and `.github/workflows/ci.yml`
now all state 62 / 588 / 67 / 0 and curated 9 / 120; the stale
"66 expected + 1 remaining failure" and "54 files" texts are gone.
