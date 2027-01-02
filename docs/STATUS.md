# XSX Studio status

Current summary, updated 2027-01-02 (V1 full-integration
hardening, branch `feat/xsx-v1-full-integration-hardening`,
REPORT §24; uncommitted at time of writing). Prior summaries:
1 Jan 2027 (XSX Studio Platform, REPORT §16) and 31 Dec 2026.
Rows dated earlier are history where the 2027-01-02 integration
row supersedes them. This file is the place to update when a
status label changes. Dated history stays in
`DEVELOPMENT_LOG.md` and `docs/STATUS-2026-12-30.md`.

**Not production ready. Demo-only until owner approval of an exact
version. Nothing below is `APPROVED` or `PUBLISHED` unless stated.**

## Labels

`IMPLEMENTED` code exists. `TESTED` named tests ran and passed, with
command and count. `VISUALLY VERIFIED` rendered frames were inspected,
ideally at 390px phone size; not approval. `AUDIO VERIFIED` a named
person listened to final audio; LUFS alone does not count.
`APPROVED` owner explicitly approved that exact version.
`PUBLISHED` posted publicly on a named platform with a date.
`NOT TESTED` not checked in the stated scope. `BLOCKED` waiting on a
named decision, asset, or fix.

## Component status

| Component | Labels | Evidence and limits |
| --- | --- | --- |
| XSX Studio V1 full integration (2027-01-02) | `IMPLEMENTED`, `TESTED` in named scopes | Branch `feat/xsx-v1-full-integration-hardening`. Canonical Project schema v2 (`FORMAT_VERSION=2`, v1/unversioned migration; unknown keys/unsupported versions/invalid subsystem data raise named errors): `node_graph`, `timeline_pro`, `bitmap` (canonical BitmapEditor, onion fix), `audio_workspace`, `comp_stack`, `asset_library`, `character_templates`, `sim_vfx`, always present. SVG escaping + honest `detect_capabilities`. Sync: `xsx/project_assets.py` externalize/rehydrate to `assets/<sha256>.bin`, client push/pull_with_external_assets, server 422 missing/corrupt refs, >16 MiB manifest test. Desktop: 9 wired panels, dirty status, shortcuts. Tests: integration project 17 + sync-large 9 + desktop 14; curated local CI 55 modules. Benchmark E2E PASS, MP4 540x540 12fps 1.0s ffprobe, QC passed. Partial: physics/VFX/audio preview-grade/WAV-only, compositing CPU, interchange fallbacks. `NOT TESTED`/`BLOCKED`: Windows launch, Android device run, Blender execution, GitHub Actions permission, owner/GPTWeb GUI verdict. Linux Xvfb GUI inspected, crowded at 1280x800, not Windows evidence. Packages rebuilt: Windows 0.4.0 zip 794,458 B sha256 `0c19b9745677c7fd5923bab148eb2397465844db373674bf41a785971264fe91` verify ok; Android debug APK 5,978,599 B sha256 `8cde3f5cac4910b67c670c58c9682cbee1195c4c2cf3c6af35ece5f300d6b8c4` apksigner v2+v3 verified. No merge/publish/deploy/approval. REPORT §24. |
| XSX Studio Platform (core `xsx/`, Blender add-on, sync, Windows pkg, Android source) | `IMPLEMENTED`, `TESTED` in named scopes | REPORT §16. Core 33 + sync 19 tests OK, Blender 72 checks PASS, curated CI 29 modules PASS, A/B/C acceptance reopen-verified. Windows launch + Android APK `NOT TESTED`/`BLOCKED` (VM limits, docs/XSX-ANDROID.md). Not `APPROVED`/`PUBLISHED`. |
| Code engine v6 to v13 | `IMPLEMENTED` | Source in repo. Historical reports in `DEVELOPMENT_LOG.md`. No current approval claim. |
| Code engine v14 | `IMPLEMENTED`, `VISUALLY VERIFIED` (GPTWeb, partial acceptance) | `docs/reports/xsx-v14-report.md`, 14s demo. Partial acceptance is not `APPROVED`. Audio measured at -14.67 LUFS, not `AUDIO VERIFIED`. |
| Code engine v15, v16 | `IMPLEMENTED`, author-inspected | `docs/reports/xsx-v15-report.md`, `xsx-v16-report.md`. Known caveat: internal body3d put-away still has the old crossfade; the rendered v16 demo overrides it. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Multi-story production, Story B and C | `IMPLEMENTED`, `TESTED` in part | 36.000s each per ffprobe records in `docs/output-records/final/production/`. Production tests passed in the audit run below. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Blender noir proof, character v2 to v6 | `IMPLEMENTED`, author-inspected | `blender/BLENDER_PIPELINE_REPORT.md`, `blender/HERO_BENCH_REPORT.md`. Character remains the bottleneck. |
| Shorts batches 1 to 7 | `IMPLEMENTED`, author-inspected | `shorts/REPORT*.md`, verification records in `docs/shorts-records/`. 6s variants; hero takes 1.6s to 4s depending on batch. No batch 5 script or report in repo. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Leap 1 Seed Keeper, Leap 2 First Light | `IMPLEMENTED`, author-inspected | 8s each. `docs/reports/LEAP1-seed-keeper-report.md`, `LEAP2-first-light-report.md`. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Leap 3 Day Keeper lighting system | `IMPLEMENTED`, `TESTED` in part, author-inspected | 8s proof. `blender/lighting_presets.py`, `lighting_system.py`, `grade_post.py`. Preset tests passed in the audit run below. Blender compositor path is `BLOCKED` on the audit VM (headless abort, exit 134); production grade uses `grade_post.py`. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Part 1 web animation | `IMPLEMENTED` | `part1/code/script.js`, 63s code timeline. Not integrated with engine or Blender work. Rendered final-cut duration is not recorded in this repo. Not `APPROVED` or `PUBLISHED` per this repo. |
| Full test suite | `TESTED` 2027-01-02 (supersedes 31 Dec 2026 row) | Last full discovery (2027-01-02 production-expansion run): PASS, 0 failures, 67 expected failures, 1 skipped. Recount modules/tests from the actual run; the 62 files / 588 tests / curated 9 modules figures were 31 Dec 2026. Curated CI gate: 55 modules via `scripts/ci_local.py` (2027-01-02, incl. 3 integration suites). |
| Local CI | `IMPLEMENTED`, `TESTED` | `scripts/ci_local.py` mirrors `.github/workflows/ci.yml` (compileall, curated suite, `node --check`). Dependencies: `requirements.txt` ranges + `requirements.lock` exact (Pillow 10.2.0, numpy 1.26.4). |
| GitHub Actions CI | `BLOCKED` / `NOT TESTED` | Workflow file exists locally but cannot be pushed through the GitHub App (403, no workflows permission). Owner web-UI steps in `docs/CI.md`. No GitHub CI run has happened. |
| Clean-clone render | `NOT TESTED` | Dependencies and local CI now exist, but local binaries are absent from a clone and setup-plus-render is not proven end to end from a fresh clone. Setup is documented in `README.md`. |
| Exact Laika / Wildwood level | `BLOCKED` | Needs puppet fabrication and sculpt/retopo/rig/hair asset labour, plus a GPU or render-farm decision for longer Cycles renders. |

## Audit test run (30 Dec 2026)

```sh
python3 -m unittest tests.test_production_engine tests.test_lighting_presets
# Ran 38 tests in 1.720s, OK
# Python 3.12.3, Pillow 10.2.0, numpy 1.26.4 on the audit machine
```

That is 35 production tests plus 3 lighting-preset tests. It does not
cover the other 52 test files, any Blender script, any render, or any
audio listening check. Superseded as the current gate by the run
below; kept as the dated audit record.

## Test run (31 Dec 2026)

```sh
python3 scripts/ci_local.py
# compileall PASS; curated 9 modules, 120 tests, OK;
# node --check part1/code/script.js PASS
# Python 3.12.3, Pillow 10.2.0, numpy 1.26.4, Node 24 (local)
```

Full suite, same day: 62 modules / 588 tests, 0 failures,
67 expected failures, 0 skipped. Run per-module in parallel
(3 workers) at HEAD `1db4a78` (577 tests, 997.8s wall), then the
concurrently expanded `tests.test_shorts_hold` (4 to 15 tests)
re-run green, accounting for all 588. Serial equivalent:
`python3 scripts/ci_local.py --full`. Detail:
`docs/FULL-TEST-TRIAGE-2026-12-30.md` addendum. This does not
cover any Blender-internal run, any render approval, or any
audio listening check; nothing becomes `APPROVED` by passing.

## Repo audit facts (30 Dec 2026)

- 3 commits on `main` at audit start: `358d124`, `cc06aad`, `7e21617`.
  No git remote configured in this checkout, so GitHub visibility,
  branch protection, and published state could not be verified from
  the repo alone.
- 326 tracked files at audit start, including 7 tracked binaries:
  5 PNGs in `docs/images/` and 2 compiled helpers in
  `rendering/.cache/*.so`.
- Local-only binaries: 11,423 files, 9.82 GB, inventoried in
  `docs/BINARY-INVENTORY-LOCAL.md`. They are not in GitHub. Breakdown:
  96 MP4, 8,880 JPG, 2,349 PNG, 41 WAV, 27 ZIP, 14 blend, 12 gz,
  2 webp, 2 so. Note the 2 `.so` files in that inventory are also
  tracked in git under `rendering/.cache/`, so "local-only" is not
  exact for those two.
- No `requirements.txt`, `pyproject.toml`, lockfile, CI workflow, or
  licence file in the repo at audit start. (Since added:
  `requirements.txt`, `requirements-dev.txt`, `requirements.lock`,
  local `.github/workflows/ci.yml`, `scripts/ci_local.py`. Still no
  `pyproject.toml` or licence file; GitHub Actions not enabled.)
- SHA256 hashes for tracked text and source files:
  `docs/ASSET-MANIFEST.md`, including the generating command. The
  manifest excludes itself and the 7 tracked binaries.

## Discrepancies found and how they were handled

1. **71 versus 72 records.** Resolved. Commit `cc06aad` added 72
   files and modified 2. One added file is the binary inventory
   itself. Excluding it, 71 missing text records were added, matching
   `docs/STATUS-2026-12-30.md`. Counting the inventory gives 72.
2. **README said proof posters were kept local.** Wrong. The 5 PNGs in
   `docs/images/` are tracked in git. README and this file now say so.
3. **README implied no binaries in git.** Wrong. The 5 PNGs and
   2 `rendering/.cache/*.so` files are tracked. Now stated explicitly.
4. **README called the repo public.** Unverifiable from this checkout
   (no remote). Wording removed; owner to confirm visibility and set
   branch protection. See README recommendation.
5. **README run instructions were unsafe as a first step.**
   `python3 main.py` with no argument runs the "all" render set, and
   `compileall .` was presented without scope. README now leads with
   the verified 38-test command and labels the rest `NOT TESTED`.
6. **Durations were easy to conflate.** README now has a duration
   table: Part 1 code 63s, v14 demo 14s, Story B and C 36s each,
   shorts variants 6s with shorter hero takes, Leap 1 to 3 at 8s each.
7. **CHANGELOG was partial and out of order.** It stopped at v7.2,
   with H1+H2 and Engine v4 appended after earlier entries, and had
   no v8 to v16, multi-story, Blender, shorts, or Leap entries. A
   summary backfill was added at the top with pointers to reports.
   Historical entries were kept, not rewritten.
8. **Layout table was incomplete.** It omitted `docs/STATUS.md`,
   `docs/ASSET-MANIFEST.md`, `docs/BINARY-INVENTORY-LOCAL.md`,
   `docs/README-v6-engine.md`, Blender reports, and the missing
   batch 5. README layout now covers them.
9. **`.gitignore` left frame and cache paths open.** JPG, WebP, GIF,
   EXR, TIFF, FLAC, OGG, AAC, `.blend2`, generic `output/` folders at
   any depth, `__pycache__` contents, `.cache/`, virtualenvs, and
   editor files were not covered. Fixed, with explicit exceptions so
   `docs/images/*.png` proof posters and all source files stay
   trackable. Already-tracked binaries stay tracked until the owner
   decides to remove them; `.gitignore` alone does not untrack files.
10. **Audio claims risked over-reading.** LUFS and dBTP numbers exist
    for several pieces, but the reports also say sound is synthesized
    and not ear-verified. Nothing is labelled `AUDIO VERIFIED`.

## Recommendations (owner decision, not applied)

- Confirm repo visibility, then apply the branch protection settings
  listed in `README.md`.
- Enable GitHub Actions by pasting the local workflow via the web
  UI (exact steps and byte-identical copy in `docs/CI.md`), then
  require its checks on `main`. Dependencies are pinned
  (`requirements.lock`) and local CI is the gate until then.
- Add a licence file or an explicit "all rights reserved" note.
- Decide whether `rendering/.cache/*.so` should stay tracked or be
  rebuilt from `rendering/*.c` and removed from git. Same question,
  lower stakes, for `docs/images/*.png`.
- Tag only owner-approved milestones. No tag, no approval claim.
- Regenerate `docs/ASSET-MANIFEST.md` after any tracked source change,
  using the command recorded in that file.

## Current completion status (2027-01-02)
IMPLEMENTED/TESTED locally: desktop editor/packaging simulation, Blender IPC, Android security/workflow code, render cache. NOT TESTED: Windows install/launch, Android device run, owner GUI verdict. PARTIAL: physics/VFX/audio, real 3D via Blender window sync. See REPORT §20.
