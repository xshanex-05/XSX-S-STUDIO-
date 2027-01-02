# XSX Studio V1 — Architecture Map (2027-01-02)

Branch: `feat/xsx-v1-full-integration-hardening` (2027-01-02,
supersedes the `feat/xsx-v1-production-studio` header below;
that branch was from platform `b54e36f`, remote snapshot
`bd9da27`). Main untouched. No merge/publish/deploy. Work was
uncommitted at time of writing.

Token note: agent cannot select/guarantee Additional vs Weekly;
scope followed Additional-only instruction, no video work touched.

## Branch audit
- main `e8fe9ea`: ancestor of platform (0 ahead).
- feature/cinematic-rebuild `25762a4`: ancestor (0 ahead).
- feature/animation-engine-v3 `31c6718`: 1 commit not in platform
  (Lantern v3); preserved on its branch, not blindly merged.
- feature/xsx-studio-platform `b54e36f`: base. Cel + sync
  streaming tests present (`test_desktop_cel`,
  `test_sync_streaming`) and in curated CI.

## Works (tested)
Core project/scene/rig/timeline, 2D vector + cel, solver/audio,
sync streaming, desktop editor, Blender IPC/add-on, Android
companion source. V1 adds: node graph, bitmap editor, timeline_pro,
director QC, asset library, audio workspace, compositing,
templates, character pipeline, sim/VFX abstraction, benchmark.

## Partial
Physics/VFX/audio (preview-grade fluid/smoke, WAV-only),
asset interchange (USD/Alembic/OTIO/OCIO/EXR fallback only),
character (FBX via Blender, no full-body IK), compositing CPU.

## Placeholder / not present
No fake 3D viewport: Blender is real 3D backend. No GPU claim
without host. No CV/ONNX (unavailable). PySide6 unavailable:
Qt evaluated, Tkinter retained (scripts/qt_evaluate.py).

## Hardware blocked / NOT TESTED
Windows install/launch, Android device/emulator run, owner/GPTWeb
GUI verdict, GitHub Actions workflow permission. Linux Xvfb GUI
evidence and APK signature are not hardware tests.

## Full-integration hardening (2027-01-02, supersedes counts above)

### Integrated (tested in named scopes)
- Canonical Project schema v2: `xsx/project.py`
  `FORMAT_VERSION=2` / `SCHEMA_VERSION=2`, v1 + unversioned
  migration (legacy `metadata["audio_workspace"]` /
  `metadata["compositing"]` stashes migrate, not dropped).
  First-class, always-present fields: `node_graph`
  (NodeGraph), `timeline_pro` (TimelinePro), `bitmap`
  (BitmapEditor, canonical; onion fix; pixels base64 PNG in
  manifest), `audio_workspace` (AudioWorkspace), `comp_stack`
  (CompStack), `asset_library` (list[AssetRecord],
  `{"records": [...]}`), `character_templates`
  (list[CharacterTemplate]), `sim_vfx` (SimVfxConfig).
  Unknown top-level keys, unsupported versions and invalid
  subsystem data raise named errors. Saving always writes v2.
  Formats: project directory with `project.xsx.json` or a
  single `*.xsx.json` manifest, content-hash verified on open.
- SVG escaping; honest `detect_capabilities` (no capability
  claimed without a real backend check).
- Sync binary behaviour: `xsx/project_assets.py`
  externalize/rehydrate large base64 blobs to
  content-addressed `assets/<sha256>.bin` refs
  (`{asset_ref, sha256, size, kind, encoding}`), deduped,
  atomic writes, hash/size verified on rehydrate; sync client
  push/pull_with_external_assets uploads blobs before the
  manifest; server rejects a push/create whose refs are
  missing/corrupt with 422 and stores nothing. JSON body cap
  remains 16 MiB; a >16 MiB manifest case is covered by
  `tests.test_integration_sync_large`.
- Desktop: 9 wired V1 panels (Nodes, Draw, Timeline Pro,
  Audio, Comp, Assets, QC, Character, Sim) bound to the
  canonical project via `platform/desktop/xsx_desktop/
  integration.py`, dirty status, keyboard shortcuts.
- Tests: `test_integration_project` 17,
  `test_integration_sync_large` 9, `test_integration_desktop`
  14. Curated local CI (`scripts/ci_local.py`) 55 modules.
  Last full discovery 2027-01-02: PASS, 0 failures, 67
  expected failures, 1 skipped; recount from the run.
  Commands: `python3 scripts/ci_local.py`,
  `python3 scripts/ci_local.py --full`,
  `python3 -m unittest tests.test_integration_project
  tests.test_integration_sync_large
  tests.test_integration_desktop`,
  `python3 scripts/benchmark_integration.py`.
- Benchmark E2E (`scripts/benchmark_integration.py`): real
  StudioController workflow, save/reopen exact values,
  DirectorQC passed, MP4 export 540x540, 12 fps, 1.0 s,
  ffprobe-verified. Evidence under
  `~/workspace/your_files/xsx-studio-v1-integration/`
  (benchmark/evidence.json, gui/ screenshots, local only).
- GUI evidence: Linux Xvfb screenshots of main workspace +
  Draw/Nodes/Timeline Pro, visually inspected 2027-01-02;
  panels render real content, UI crowded/truncated at
  1280x800. Not Windows evidence.

### Partial
Physics/VFX/audio (preview-grade fluid/smoke, WAV-only, no
playback engine/recording claim), compositing CPU, asset
interchange fallbacks (USD/Alembic/OTIO/OCIO/EXR), character
(FBX via Blender, no full-body IK), bitmap pixels embedded
base64 in the manifest (externalized only for sync).

### Not verified / blocked
Windows install/launch, Android device/emulator run,
Blender-side IPC execution in Blender, GitHub Actions
(workflow permission, owner step), owner/GPTWeb GUI verdict.
Packages rebuilt 2027-01-02: Windows 0.4.0 zip 794,458 B
sha256 `0c19b9745677c7fd5923bab148eb2397465844db373674bf41a785971264fe91`
(136 files, manifest verify ok); Android debug APK
5,978,599 B sha256
`8cde3f5cac4910b67c670c58c9682cbee1195c4c2cf3c6af35ece5f300d6b8c4`
(`com.xshanex.xsxstudio` 0.1.0, apksigner v2+v3 verified).
Detail REPORT.md §24; a verified zip/APK signature is not a
launch/device test.
