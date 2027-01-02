# XSX Studio V1 — Architecture Map (2027-01-02)

Branch: `feat/xsx-v1-production-studio` from platform `b54e36f`
(remote snapshot `bd9da27`). Main untouched. No merge/publish/deploy.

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
