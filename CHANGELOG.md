# XSX Studio Changelog

Status labels follow `README.md` and `docs/STATUS.md`:
`IMPLEMENTED`, `TESTED`, `VISUALLY VERIFIED`, `AUDIO VERIFIED`,
`APPROVED`, `PUBLISHED`, `NOT TESTED`, `BLOCKED`. Nothing in this
changelog is `APPROVED` or `PUBLISHED` unless it says so with a date.
This project is not production ready.

Note on the historical entries below the backfill: they were written
as work happened, stop at v7.2, and are not in strict date order
(H1+H2 and Engine v4 sit after the v7 entries). They are kept as the
original record. The backfill summarises later work and points to the
full reports instead of rewriting history.

## Unreleased: V1 full-integration hardening (2027-01-02)
- Branch `feat/xsx-v1-full-integration-hardening` (uncommitted at
  time of writing; no merge/publish/deploy/approval). Canonical
  Project schema v2 (`FORMAT_VERSION=2`, v1 migration) with
  first-class node_graph/timeline_pro/bitmap/audio_workspace/
  comp_stack/asset_library/character_templates/sim_vfx; canonical
  BitmapEditor + onion fix; SVG escaping; honest
  `detect_capabilities`.
- Sync binary behaviour: large blobs externalize to
  content-addressed `assets/<sha256>.bin`
  (`xsx/project_assets.py`), client push/pull_with_external_assets,
  server rejects missing/corrupt refs with 422, >16 MiB manifest
  covered by test.
- Desktop: 9 wired V1 panels, dirty status, shortcuts. Local CI
  curated suite 52 -> 55 modules (3 integration suites: project
  17, sync-large 9, desktop 14 tests); stale --full counts
  replaced with dated, recount-from-run wording.
- Benchmark: `scripts/benchmark_integration.py` real E2E workflow
  PASS (save/reopen exact values, DirectorQC passed, MP4
  540x540/12fps/1.0s ffprobe-verified). Linux Xvfb GUI evidence
  inspected (crowded/truncated at 1280x800); not Windows evidence.
- Still NOT TESTED/BLOCKED: Windows launch, Android device run,
  Blender execution, GitHub Actions permission, owner/GPTWeb GUI
  verdict. Partial: physics/VFX/audio, compositing CPU,
  interchange fallbacks. Packages rebuilt: Windows 0.4.0
  zip 794,458 B sha256
  `0c19b9745677c7fd5923bab148eb2397465844db373674bf41a785971264fe91`;
  Android debug APK 5,978,599 B sha256
  `8cde3f5cac4910b67c670c58c9682cbee1195c4c2cf3c6af35ece5f300d6b8c4`.
  REPORT §24.

## Unreleased: XSX Studio Platform (2027-01-01)
- Cel + streaming batch (2027-01-02): desktop 2D frame-by-frame cel workflow (create/import/add/duplicate/delete/reorder, hold/exposure, onion skin in viewport+PNG, undo/redo, .xsx.json persistence; labelled cel frames, no bitmap decode/drawing tool yet); sync server streams request bodies with cap enforced during read (assets to temp file + atomic replace, incremental hash, 60s stall timeout, streamed downloads). 24 new tests, curated CI PASS 44 modules. Windows/Android hardware still NOT TESTED. REPORT §22.
- Hardening batch (2027-01-02): probe-found bugs fixed — stale desktop re-render, `../` render/export/save-as escapes, frame-time off-by-one (frame 1 = t0), Android cleartext `fe8…` hostname bypass, sync symlink write/list escapes, client redirect auth leak, malformed-manifest 500 poisoning, keep-alive desync, patch/render validation, long-name project ids, Android preview decode/fps guards. 31 new regression tests, curated CI PASS 42 modules. Windows/Android hardware still NOT TESTED. REPORT §21.
- Remaining-work batch (2027-01-02): desktop startup crash fix, real viewport geometry + frame render/export, Xvfb GUI evidence, box/angular/fluid/smoke solver, WAV mixdown, cross-platform E2E test; curated CI PASS 32 modules. REPORT §19.
- Core solver + audio analysis (2027-01-02): deterministic rigid/cloth/hair/particle simulation in `xsx/solver.py` with real bake execution (`execute_bake` -> fresh, hash-verified frames), WAV waveform/levels/silence/trim/limiter maths in `xsx/audio_analysis.py`; 24 new tests, curated CI PASS (31 modules), Windows package rebuilt + verify ALL PASS (launch NOT TESTED). Physics/vfx/audio remain Partial for named limits. REPORT §18.
- Overnight: Android debug APK built/verified (manual route), Windows installer bugs fixed + package verifier, audio timeline/ffmpeg mux, simulation schemas/bake manifest + Blender sim operators, full suite 1030 OK (67 expected failures). REPORT §17.
- General-purpose Animation Coding Studio: typed core `xsx/`, Blender workspace add-on, authenticated sync, Windows package, Android companion source. A/B/C acceptance, tests in REPORT §16. No merge/publish/approval.

## Unreleased: The Night Ferry multi-shot leap (2026-12-31 night)
- Reusable `production/director.py`: shot-list validation
  (coverage, 180-degree rule, eyeline, match-on-action, scale
  progression) with 30 tests incl. negative controls.
- New film "The Night Ferry" (12s, 3 shots, cuts 4.0/8.0):
  ferryman + passenger, pole grip lock, paper-star release,
  stop+smooth native 480x854 renders local-only, validation +
  Blender integration tests pass. No approval/publish/merge.
  See REPORT.md section 15.

## Unreleased: Clockwork Garden cinematic rebuild (2026-12-31, feature branch)
- New original showcase "The Clockwork Garden" (16s): brass robot
  gardener, dawn greenhouse terrace, seed-pod planting, pump-crank
  grip with hand locked to handle, water flow, blooming flower,
  butterfly, hero celebration. Not a Lantern Keeper revision.
- Performance as ClipEngine clips
  (`animation/clockwork_performance.py`) sampled through
  ShotSampler + `apply_shot_sample`/`SceneBindings`: two-bone IK
  both arms/legs, articulated fingers, facial replacement,
  cloth-bake scarf, hair-bake tassels, weather particles,
  lighting timeline, camera contract. Deterministic scrub-safe.
- `animation/validation.py` frame-sequence validators with
  negative controls; `scripts/validate_clockwork.py` validates
  all 384 sampled frames (foot slide, IK, contact, camera...).
- `scripts/encode_cinematic.py`: portable verified encode
  (contiguous frames, ffprobe check, evidence JSON, SHA256).
- Real Blender integration test
  `tests/blender/test_clockwork_garden.py` (19 checks).
- Visual quality study + honest self-critique:
  `docs/VISUAL-QUALITY-STUDY.md`. No visual approval claimed.
- Branch `feature/cinematic-rebuild`, not merged to main.
  See REPORT.md final section.

## Unreleased: Animation Engine V3 (2026-12-31, feature branch)
- Lantern Keeper v3: performance authored as ClipEngine clips
  (`animation/lantern_performance.py`) with world-locked gait
  foot plants, sampled through ShotSampler and applied to the
  real Blender scene via `apply_shot_sample` + `SceneBindings`
  (`blender/adapters/production.py`, missing bindings fail loudly).
- Articulated finger/thumb pivots replace static tube fingers;
  two-bone IK drives both legs and the reaching arm; cloth-bake
  scarf mesh, hair-bake side locks, facial replacement mouths,
  firefly particles, camera contract with lens/DOF.
- ShotSampler hold policy fixed: weather/particles/lighting now
  sample held pose time in stop-motion mode (regression tests).
- Real Blender headless integration test:
  `tests/blender/test_production_animation_pipeline.py`.
- Branch `feature/animation-engine-v3`, not merged to main.
  No visual approval claimed. See REPORT.md §13.

## Unreleased: tests/CI/docs consistency (2026-12-31)
- Full suite re-run: 62 modules, 588 tests, 0 failures, 67 expected
  failures, 0 skipped (per-module parallel at HEAD `1db4a78` plus
  re-run of concurrently expanded `test_shorts_hold`, 4 to 15).
  No test deleted, loosened, or skipped. Addendum in
  `docs/FULL-TEST-TRIAGE-2026-12-30.md`.
- Counts reconciled everywhere current: README, `docs/STATUS.md`,
  `docs/CI.md`, `scripts/ci_local.py`, `.github/workflows/ci.yml`
  (local only, embedded copy in `docs/CI.md` byte-identical,
  2,173 bytes), `MEMORY.md`. Stale "54 files", "552 / 66 + 1",
  and "no requirements / no CI" claims removed; dated audit
  records kept as history.
- `requirements.lock` added (Pillow==10.2.0, numpy==1.26.4);
  `ci.yml` installs the lock. `requirements.txt` ranges and
  `requirements-dev.txt` unchanged.
- `make test` now runs all 9 curated modules (was 7);
  `tests/test_ci_local.py` pins all 9. Curated gate: 120 tests.
- `docs/ASSET-MANIFEST.md` regenerated for the current tree.
- GitHub Actions still NOT TESTED / BLOCKED on owner enablement.

## Unreleased: shorts freeze fix, CI alternative, lip-sync prep (2026-12-30 late)
- Shorts batches 4/6/7 freeze fixed: hold segment was empty
  (`trim=3.9667:4.0` excluded last hero frame); last frame now by
  index, exact hold frame count, verification checks video-stream
  duration + frame count. Re-rendered locally: 9/9 files video
  stream 6.000s / 180 frames, -14.01..-14.02 LUFS. Regression
  `tests/test_shorts_hold.py`. No editorial approval claimed.
- CI alternative: `scripts/ci_local.py` + `Makefile` + opt-in
  pre-push hook mirror the `ci.yml` gates locally; `docs/CI.md`
  documents the workflows-permission 403 and owner web-UI steps
  with byte-identical embedded workflow. GitHub Actions still
  NOT TESTED until owner enables it.
- Lip-sync prep: `audio/lipsync_prep.py` owner-take intake CLI
  (validation, mono 16k working copy, JSON/CSV) +
  `docs/LIPSYNC-OWNER-TAKE.md` recording lines/commands +
  12 synthetic tests. Real-voice validation BLOCKED on owner take.
- Gate: `python3 scripts/ci_local.py` PASS, 91 tests OK.
  Detail: `REPORT.md` section 7.

## Unreleased: documentation audit, Phase A+I (2026-12-30)
- README rewritten for accuracy: status labels, duration table
  (Part 1 code 63s, v14 14s, Story B/C 36s each, shorts 6s variants,
  Leap 1 to 3 at 8s each), complete layout, clean-clone setup,
  verified run/test commands, versioning, and a branch protection
  recommendation (not applied).
- `docs/STATUS.md` added: component status, audit test run
  (38 tests, OK), repo facts, discrepancies, recommendations.
- `docs/ASSET-MANIFEST.md` added: SHA256 manifest of tracked text
  and source files, with the generating command.
- `.gitignore` expanded for outputs, frames, caches, large binaries,
  and secrets, with `docs/images/*.png` kept trackable and no source
  patterns ignored. Already-tracked binaries (5 PNGs, 2 `.so` files)
  stay tracked pending an owner decision.
- 71 versus 72 record count resolved: commit `cc06aad` added 72
  files including the binary inventory itself, so 71 missing text
  records plus the inventory. See `docs/STATUS.md`.
- Local-only binaries restated: 11,423 files, 9.82 GB, not in GitHub.
  Full list in `docs/BINARY-INVENTORY-LOCAL.md`.

## Backfill summary: 28 to 30 Dec 2026 (from status log and reports)
- Leap 3 "The Day Keeper" (2026-12-30): `blender/lighting_presets.py`
  (9 mood presets, `TESTED`), `blender/lighting_system.py`,
  `blender/grade_post.py`, 8s preset-timeline proof. `IMPLEMENTED`,
  author-inspected, not `APPROVED` or `PUBLISHED`, audio not
  `AUDIO VERIFIED`. Report: `docs/reports/LEAP3-day-keeper-report.md`.
- Repo completeness audit (2026-12-30): 71 missing text records plus
  the binary inventory added in commit `cc06aad`. Local binaries
  11,423 files, 9.82 GB, stay local.
- Leap 1 "The Seed Keeper" and Leap 2 "The First Light"
  (2026-12-30): handmade puppet worlds, 8s each, reusable
  `blender/handmade_system.py`. Reports in `docs/reports/LEAP*.md`.
- Shorts batches 1 to 7 (2026-12-29 to 30): 6s vertical variants,
  Blender character v2 to v6 face passes. Reports: `shorts/REPORT*.md`.
  No batch 5 script or report in repo.
- Blender pipeline proof (2026-12-28 to 29): noir street shot, Cycles
  CPU, character still the bottleneck. Reports:
  `blender/BLENDER_PIPELINE_REPORT.md`, `blender/HERO_BENCH_REPORT.md`.
- Multi-story production layer (2026-12-28): Story B "The Last Tick"
  and Story C "Wind Above the City", 36s each. Report:
  `docs/reports/xsx-multistory-report.md`.
- Code engine v14 to v16 (2026-12-28): visual quality, anatomy and
  natural motion, pocket insertion. v14 GPTWeb partial acceptance,
  which is not `APPROVED`. Reports: `docs/reports/xsx-v14-report.md`,
  `xsx-v15-report.md`, `xsx-v16-report.md`.
- Code engine v8 to v13: see `DEVELOPMENT_LOG.md`. No separate
  changelog entries were written at the time.

## v7.2 — Cycle 2 (2026-12-24)
- character/body3d.py rewritten: ~7-head proportions, deltoid/
  trapezius/pelvis masses, muscle-profile tapered limbs, 3-phalanx
  hands with grip_l/grip_r, IK legs to planted feet
  (foot_trajectory, ground_speed), verlet coat skirt + scarf
  ribbon cloth (deterministic replay), crossing scarf bands,
  coat buttons/pocket flaps. BodyPose gains grip_l/grip_r/time.
- rendering/stroke_field.py NEW: directional tapered dab shading
  from normal/light field, depth-masked, clay-comparable.
- scene/street3d.py rewritten: readable neon letter geometry
  (5x7 font, HOTEL/BAR/JAZZ), rain mesh, light pools, wet
  streaks, flicker/breathing, apply_fog depth post, mullions.
- animation/cycle2_proof.py NEW + core/cli.py `v72` command:
  body/hand/stroke/scene sheets, stroke hero, ground-lock walk
  video. Historical v5/v6.9/v7/v7.1 outputs untouched.

## v7.1 + Stages A-G (2026-12-24)
Head refinement (lid/lip patches, socket, nose, proportions),
head integration, mannequin full character, second preset,
clips, bar-sign 3D street, 12s demo. See DEVELOPMENT_LOG.md.

## v7 (2026-12-24)
True 3D head: procedural mesh, perspective, per-pixel z-buffer,
normals, yaw/pitch/roll, expressions/visemes, presets.
TECHNICAL PASS, VISUAL REVISION REQUIRED.

## v6.9 and earlier
2D landmark-morph engine phases 1-6 + v6.1-v6.9 polish;
v5 single-file stable reference. Preserved untouched.

## H1+H2 (2026-12-24)
- Fixed double bob translation in character/body3d.py (torso_pt
  contract: rest coordinates; bob applied once). Regression tests
  in tests/test_bob.py + tests/test_renderer_paths.py (5 OK).
- Face anatomy pass in character/head3d.py: embedded lips,
  closed O ring, eyelid/eyeball centre alignment, darker sclera,
  curved nose dorsum/rounder tip, ear/hair-back. Proofs h2-*.png.
- Evidence package: H1_H2_EVIDENCE.md,
  output/final/xsx-studio-h1-h2-evidence.zip.

## Engine v4 (2026-12-27)
- Face/hands anatomy, shadow map, planar wet reflection, coat de-flare,
  alley reverb sound. Demo v4, 157 tests OK. See DEVELOPMENT_LOG.md.

## 2027-01-02 completion batch
- Windows installer/package 0.3.0, editor templates/timeline/undo.
- Authenticated Blender IPC, render cache fingerprint/cancel/progress.
- Android HTTPS-default security, timeline/workflow, APK rebuilt.

## V1 Production Studio — 2027-01-02
Node graph, bitmap 2D editor, pro timeline, director QC, asset library, audio workspace, compositing, templates, character pipeline, sim/VFX abstraction, Signal Garden benchmark, desktop Nodes/Draw tabs.
## Production studio expansion (2027-01-02)
See REPORT §23. Desktop 0.4.0 package; Android debug APK rebuilt.
IMPLEMENTED/TESTED as listed there; Windows launch and Android
device run NOT TESTED. Not approved, not published.
