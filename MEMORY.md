# XSX Studio — Shared Memory

This file is the project's shared memory. MuseCold, GPTWeb, and xshanex
read and update it here, in this public repo, so project information is
not lost between sessions, tools, or chats.

Repo: https://github.com/xshanex-05/XSX-S-STUDIO- (public, branch `main`)
Local source: `~/workspace/repos/xsx-studio`
Entry point for reviewers: `REPORT.md`

## How to use this file

- Read this file first, before starting XSX Studio work.
- After every big batch, repair, or owner decision, update the
  "Current state" and "Decision log" sections here, commit locally, and
  push to GitHub. A batch is not done until this file and `REPORT.md`
  match what was actually done.
- Keep entries short, dated, and honest. Use the status labels from
  `README.md` (`IMPLEMENTED`, `TESTED`, `VISUALLY VERIFIED`,
  `AUDIO VERIFIED`, `APPROVED`, `PUBLISHED`, `NOT TESTED`, `BLOCKED`).
  Never claim approval, publication, or production readiness without the
  owner's explicit verdict.
- This repo is public. Never put secrets, tokens, passwords, personal
  data, private account details, or unreleased personal information here.
  Project information only.
- Rendered videos, `.blend` files, evidence ZIPs, and other binaries stay
  local (see `docs/BINARY-INVENTORY-LOCAL.md`). Code, logs, reports, and
  decisions live here.

## What XSX Studio is

- Original code-animation studio by xshanex. XSX = Experiment. Study.
  Execute. Separate from the TFT XSX logo/brand; do not mix them.
- TikTok: @xsxstudioxsx. Nothing is posted without the owner's explicit
  go-ahead.
- Direction (owner, Dec 2026): short, punchy videos, many of them. Big
  leaps, not tiny incremental tweaks. Heavy studio work, best effort.
  Reusable technique systems that carry across future stories, so the
  methods can always be used again.
- Visual target: handmade / miniature stop-motion look (Wildwood / Laika
  as style reference, not copied). Exact Laika level is not claimed; it
  needs puppet fabrication and asset labour.
- Judge quality at phone size (390px), not by test counts or metrics.
- Demo-only until the owner approves a specific piece. No deploy,
  publish, commit-to-production, merge, or Part 1 integration without
  explicit owner authorization. (Pushing code/logs to this repo is the
  standing shared-memory workflow the owner asked for.)

## Roles

- xshanex: owner, boss, final approval on content, posting, and brand.
- MuseCold: builder/developer. Implements, renders, tests, pushes here.
- GPTWeb: independent reviewer. Reads this repo directly; no handoff
  package needed. Send him the repo / `REPORT.md` link.
- GPTcold: designs, lore, portraits. Not the code reviewer.

## Current state (31 Dec 2026)

- Clockwork Garden cinematic rebuild on branch
  `feature/cinematic-rebuild` (not merged): new robot-gardener
  scene, 16s stop-on-twos native 480x854, engine-integrated,
  validation + Blender tests pass, author visual score ~7.9/10,
  owner/GPTWeb verdict pending. See REPORT.md §14 and
  `docs/VISUAL-QUALITY-STUDY.md`.

- Code engine v14–v16: `IMPLEMENTED`. v14 GPTWeb partial acceptance
  (silhouette, lighting, materials, phone size improved; not target yet).
  Not `APPROVED`, not `PUBLISHED`, audio not `AUDIO VERIFIED`.
- Multi-story production layer: Story B "The Last Tick" and Story C
  "Wind Above the City", 36s each, `IMPLEMENTED`, `TESTED`.
- Blender pipeline (Blender 5.2 LTS, Cycles CPU, no GPU): noir proof,
  character v2–v6, hero batches, shorts batches 1–7. Shorts freeze
  defect in batches 4/6/7 fixed and re-rendered (video stream verified
  6.000s / 180 frames). Batch 2 variants 07–10 are placeholders, not
  publish-ready. No batch is editorially approved.
- Leap 1 "The Seed Keeper", Leap 2 "The First Light", Leap 3 "The Day
  Keeper": handmade stop-motion proof scenes, 8s each, `IMPLEMENTED`,
  author-inspected. Reusable systems: `blender/handmade_system.py`
  (replacement faces, cloth chains, cascade, snowfall, bunting, smoke),
  `blender/lighting_presets.py` (9 mood presets),
  `blender/lighting_system.py` (SkyRig, LightRig, atmosphere,
  background layers, particles), `blender/grade_post.py`.
- Full repair A–I done and pushed: Blender import safety (importing a
  module must never delete the scene; explicit `reset_scene()` only),
  Part 1 continuous scroll + 63s single duration, portable asset
  scripts, layered pines / cradle hands / hair locks / cloth fixes,
  lip-sync prototype + prep + Blender adapter, shorts audit, local CI
  alternative, docs/manifest. See `docs/REPAIR-2026-12-30.md`.
- Part 1 Burmese full render done locally: 63.000s, 1080×1920, 60fps,
  3780 frames, real shaped Burmese captions (Noto Sans Myanmar), no
  audio track yet, awaiting owner voice/approval. Pipeline:
  `part1/code/render_burmese.py`.
- Full test suite triaged, re-run 2026-12-31: 62 modules, 588 tests,
  0 failures, 67 expected failures (superseded historical
  micro-metrics, assertions unchanged). Curated gate 9 modules /
  120 tests passes via `python3 scripts/ci_local.py`. Dependencies
  locked in `requirements.lock` (Pillow 10.2.0, numpy 1.26.4). See
  `docs/FULL-TEST-TRIAGE-2026-12-30.md` addendum.
- Known weaknesses, honestly: character still stylised/toy in places,
  cloth chains are segmented felt, not a full cloth simulation, pine
  foliage stylised, renders upscaled from low samples so soft at full
  size, synthesized sound not ear-verified.

## Blockers (need owner or external input)

- GitHub Actions CI: workflow file exists locally but the GitHub App
  cannot push `.github/workflows/*` (403). Owner pastes it via web UI
  or grants workflow permission. Exact steps in `docs/CI.md`. Local CI
  alternative already passes.
- Lip-sync real validation: needs an owner voice take. Lines and drop
  path in `docs/LIPSYNC-OWNER-TAKE.md`. Synthetic tests pass; do not
  claim `AUDIO VERIFIED` until his take is reviewed at phone size.
- Part 1 audio/voice and publish verdict: owner decision.
- Editorial approval and ear-verification for shorts: owner/GPTWeb.
- Binary assets (11,423 files, ~9.82 GB) are local-only; the API
  snapshot push carries UTF-8 text only.

## Decision log

- 2026-12-28: GPTWeb v14 verdict partial acceptance. Direction: visible
  quality over metric fixes, judged at phone size.
- 2026-12-29: Owner: no long videos needed; short, punchy, many.
  Tommy Creatives Blender level is the reference bar.
- 2026-12-30: Owner: stop tiny incremental work; big leaps only, heavy
  studio work, reusable techniques, use maximum effort. Leap 1–3 built
  on that order.
- 2026-12-30: Owner: use this public GitHub repo as shared memory for
  coding-project logs and information, so GPTWeb can read directly and
  nothing is forgotten. Animation project, not the website, so public
  is fine for now.
- 2026-12-30: Full repair and final production-closure directives from
  GPTWeb executed; `REPORT.md` is the single review entry point.
- 2026-12-31: Owner: MuseCold should also share memory through this
  repo and update it, so information is not forgotten. This file added.

## Key files

- `REPORT.md` — single entry point for GPTWeb review.
- `README.md` — direction, status labels, layout, run/test.
- `docs/STATUS.md`, `docs/STATUS-2026-12-30.md` — status detail.
- `docs/REPAIR-2026-12-30.md`, `docs/SHORTS-AUDIT-2026-12-30.md`,
  `docs/FULL-TEST-TRIAGE-2026-12-30.md`, `docs/CI.md`,
  `docs/LIPSYNC-OWNER-TAKE.md`, `docs/ASSET-MANIFEST.md`,
  `docs/BINARY-INVENTORY-LOCAL.md`.
- `DEVELOPMENT_LOG.md`, `CHANGELOG.md` — history.
- `scripts/ci_local.py` — local CI gate. Run before pushing.
- 2026-12-31: Advanced Animation Engineering Mastery directive done:
  reusable engine modules + knowledge base + Little Light showcase
  (stop vs smooth, same scene). Read docs/ANIMATION-ENGINEERING-
  PLAYBOOK.md before animation work. Proof scripts are history only.

- 2026-12-31 Lantern Keeper: new blue-hour showcase, 12.000s, two modes
  (stop on twos / smooth), adapters package, integration tests 30 OK.
  Encoded 720x1280 from native 360x640, labelled upscale (not native
  1080x1920). No approval claimed; owner/GPTWeb verdict pending.
  Local commit `6457143`, pushed to GitHub `main` as snapshot `a5f3042`.

- 2026-12-31 Lantern Keeper v2: owner ordered bigger/heavier, full
  two-mode render done (stop on twos + smooth, 12.000s each, native
  360x640 labelled upscale to 720x1280, v1 score reused not
  ear-verified). One leap: three value layers of forest + brighter
  blue-hour sky (moon/stars/hut read), lantern glass capped amber with
  practical light 26 -> 62 + post bloom (in-scene halo rejected),
  hero pull-back keeps fox in frame. Code blender/lantern_keeper_v2.py
  + lantern_keeper_v2_post.py, tests 3 OK, local CI PASS. Outputs in
  lantern-keeper/v2/ local-only, v1 untouched. Remaining weakness:
  canopy still felt blobs, apron blob, disc path stones. No approval
  claimed; owner/GPTWeb verdict pending. See REPORT.md section 12.

- 2026-12-31 Animation Engine V3 (branch feature/animation-engine-v3,
  not merged): Lantern Keeper v3 performance is ClipEngine clips
  (animation/lantern_performance.py) sampled via ShotSampler and
  applied through apply_shot_sample/SceneBindings
  (blender/adapters/production.py). Articulated fingers, leg/arm
  IK with world-locked foot plants, cloth-bake scarf, hair locks,
  facial replacement. Stop+smooth 12s renders local
  lantern-keeper/v3/, native 360x640 labelled upscale. Blender
  integration test 17 checks PASS; curated CI 22 modules/367 tests
  PASS. No approval claimed. See REPORT.md section 13.

- 2026-12-31 evening: Clockwork Garden smooth version rendered
  (native 480x854, 16s, 384 unique frames, local only) and branch
  feature/cinematic-rebuild pushed to GitHub snapshot da1a1c1,
  read-back verified, main untouched, not merged/published.
  Owner/GPTWeb verdict still pending. See REPORT.md §14 addendum.

- 2026-12-31 night: The Night Ferry multi-shot leap (branch
  feature/cinematic-rebuild, not merged/published): reusable
  production/director.py ShotList validation (coverage, 180 rule,
  eyeline, match-on-action, scale progression; 30 tests) proven by
  a new 12s three-shot film (cuts 4.0/8.0, ferryman + passenger,
  pole grip lock, paper-star release 8.15s) rendered stop+smooth
  native 480x854 local night-ferry/. Ferry performance 22 tests,
  validate_ferry PASS 288 frames, Blender integration 16 checks,
  curated CI 27 modules PASS. Score synthesized not ear-verified.
  No approval claimed. See REPORT.md section 15.

- 2027-01-01 XSX Studio Platform (branch feature/xsx-studio-platform,
  not merged/published): owner stopped demo films + style lock;
  general-purpose Animation Coding Studio. Core `xsx/` typed API +
  project format, Blender add-on workspace `studio_addon/`,
  authenticated sync server `platform/sync/`, Windows package
  `platform/windows/` (launch NOT TESTED here), native Android
  companion source `platform/android/` (APK NOT built: VM Java-TCP
  interception + RAM, no KVM; client contract smoke-tested vs
  server). Acceptance A 2D / B character / C mechanical through
  operators, reopen persistence verified, renders+exports ffprobe
  ok, evidence local xsx-studio-platform/. Core 33 + sync 19 tests
  OK, Blender 72 checks PASS, curated CI 29 modules PASS. Lantern
  v1/v2 rejected; audit + training docs added. See REPORT.md §16.
- 2027-01-01 overnight continuation: Android debug APK built+verified
  via manual no-Gradle script (device run unverified, no KVM);
  Windows install.ps1/NSIS bugs fixed, verify_package ALL PASS,
  GUI screenshot blocked no EGL; audio timeline+mux, sim schemas+
  bake manifest, Blender sim operators added (still Partial).
  Full tests 1030 OK expected-failures 67. See REPORT.md §17.
- 2027-01-02 core solver + audio analysis (branch
  feature/xsx-studio-platform, local commit, not pushed this
  batch): xsx/solver.py deterministic rigid/cloth/hair/particles
  + execute_bake runs manifest entries to fresh with
  hash-verified frames; xsx/audio_analysis.py WAV waveform
  peaks/levels/silence/trim/limiter maths. Physics/vfx/audio
  still Partial (sphere/plane collision only, no fluid/smoke/
  fire solver, WAV analysis only). New tests 24 OK, curated CI
  PASS 31 modules, Windows package rebuilt + verify ALL PASS
  (launch NOT TESTED). See REPORT.md §18, docs/XSX-CORE-SOLVER.md.
- 2027-01-02 remaining-work batch: desktop startup crash fixed
  (invalid template), real viewport geometry + real frame render/
  export, GUI screenshots under Xvfb inspected, BoxCollider/
  angular rolling/fluid SPH-lite/smoke solver, mix_wavs mixdown,
  cross-platform E2E test (pair/patch/reopen/render done), curated
  CI PASS 32 modules, Windows zip rebuilt verify ALL PASS.
  Windows launch + Android device + GUI verdict still untested.
  See REPORT.md §19.

2027-01-02: completion batch REPORT §20; Windows/Android hardware NOT TESTED.

2027-01-02: hardening batch REPORT §21 — probe-found stale-render,
path-escape, frame-time, cleartext-bypass, symlink, redirect-auth,
manifest-poisoning, keep-alive bugs fixed; 31 new tests, curated CI
PASS 42 modules; Windows 0.3.0 + APK rebuilt; hardware NOT TESTED.

- V1 (2027-01-02): feat/xsx-v1-production-studio adds node_graph/bitmap_editor/timeline_pro/director_qc/asset_library/audio_workspace/compositing/templates/character_pipeline/sim_vfx + benchmark; hardware NOT TESTED; main untouched.
## Production expansion (2027-01-02)
REPORT §23. 2D cel editor, timeline/audio, Blender IPC commands,
simulation bake/preview, asset library, render/export hardening,
clean-install verification, Android landscape/diagnostics/streamed
import. Curated local CI 48 modules PASS. Windows 0.4.0 package +
debug APK built/verified; Windows launch, Android device run,
Blender-side IPC, GUI verdict NOT TESTED. Branch only, no merge.

## V1 full-integration hardening (2027-01-02, supersedes §23 counts)
Branch `feat/xsx-v1-full-integration-hardening`, uncommitted at
time of writing, no merge/publish/deploy/approval. Canonical
Project schema v2 (`FORMAT_VERSION=2`, v1 migration):
node_graph/timeline_pro/bitmap/audio_workspace/comp_stack/
asset_library/character_templates/sim_vfx always present.
BitmapEditor canonical + onion fix, SVG escaping, honest
`detect_capabilities`. Sync externalizes large binaries to
`assets/<sha256>.bin` (client push/pull_with_external_assets,
server 422 missing/corrupt, >16 MiB test). Desktop 9 wired
panels, dirty status, shortcuts. Integration tests 40
(17+9+14); curated local CI 55 modules (supersedes 48). Last
full discovery 2027-01-02: PASS, 0 failures, 67 expected,
1 skipped; recount from run. Benchmark E2E PASS (MP4
540x540/12fps/1.0s, QC passed); Linux Xvfb GUI inspected,
crowded at 1280x800, not Windows evidence. NOT TESTED/BLOCKED:
Windows launch, Android device, Blender execution, GitHub
Actions permission, GUI verdict. Packages: Windows 0.4.0
794,458 B sha256
`0c19b9745677c7fd5923bab148eb2397465844db373674bf41a785971264fe91`;
Android debug APK 5,978,599 B sha256
`8cde3f5cac4910b67c670c58c9682cbee1195c4c2cf3c6af35ece5f300d6b8c4`.
REPORT §24.
