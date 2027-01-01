# XSX Studio Platform — architecture report (2027-01-01)

Owner directive: stop demo films; build the actual general-purpose
Animation Coding Studio. No handmade/Laika/fantasy/cartoon style lock.
Art direction is per project. Branch `feature/xsx-studio-platform`,
based on `feature/cinematic-rebuild` local `25762a4` (remote snapshot
`d11517d`); remote `main` verified `9ecdba7` (Lantern Keeper v2,
rejected for visual quality; v3/Clockwork/Night Ferry preserved on
their branch, not erased). No merge, no publish, no approval claimed.

## Layers

```text
Project (.xsx.json manifest + .blend scene)
  -> Assets (import/register/organize/relink, sha256 in core)
  -> SceneGraph (hierarchy, transforms, collections)
  -> Character/Rig (humanoid/cartoon/quadruped/bird/mechanical/
     custom/facial-morph/import; IK/FK, pole, foot lock, hand/prop,
     fingers, morphs, deformer stack, skin weights)
  -> AnimationGraph/Timeline (keyframes, clips, NLA layers additive/
     replace/subtract/multiply, masks, retime, loop, reverse, events,
     procedural nodes/drivers, deterministic state transitions,
     stop-motion pose rates)
  -> Camera/Director (shots, marker-bound cameras, lens/dolly/orbit,
     continuity validation in core)
  -> Lighting/Materials (per-style presets, node materials)
  -> Render queue (preview/final, cache/resume, status)
  -> Export (ffmpeg MP4 + ffprobe verification)
```

- `xsx/` — typed pure-Python core API (`Project, Scene, Character,
  Motion, Rig, Timeline, Camera, preview, render`), canonical project
  format/lifecycle, backend protocol + registry, extension API,
  capability matrix (`xsx.capabilities`), 2D vector backend that
  really renders SVG/PNG frames. Docs: `docs/XSX-API.md`.
- `studio_addon/xsx_studio/` — Blender 5.2 add-on: real panels and
  operators for project/asset browser, hierarchy, viewport preview,
  timeline/keyframes, clip/layer NLA editor, rig controls,
  camera/shot editor, material/lighting, Python code editor/runner
  connected to the live scene, render queue. Workspace creation
  retargets areas (VIEW_3D/DOPESHEET/GRAPH/TEXT/PROPERTIES/OUTLINER/
  NLA) in GUI; headless records layout. Docs:
  `docs/XSX-STUDIO-WORKSPACE.md`.
- Existing subsystems: `animation.clip_engine/curves/stop_motion` and
  `production.director` integrated in core; `animation.ik/facial/
  hand_system`, `cinematography.camera_rig`,
  `rendering.material_families` adapted; proof/demo scripts legacy.
  Root-cause audit of the rejected Lantern line:
  `docs/VISUAL-QUALITY-ROOT-CAUSE-AUDIT.md`; visual training:
  `docs/VISUAL-DIRECTOR-TRAINING.md`.

## Launch

```sh
# GUI workspace (install add-on zip first, or run from repo):
~/workspace/.tools/blender/blender --python-expr \
  "import sys; sys.path.insert(0,'studio_addon'); \
   import xsx_studio; xsx_studio.register()"
python3 scripts/build_addon_zip.py        # legacy + extension ZIPs
# Headless tests + acceptance:
~/workspace/.tools/blender/blender -b --factory-startup \
  --python tests/blender/test_xsx_studio_platform.py
~/workspace/.tools/blender/blender -b --factory-startup \
  --python scripts/xsx_acceptance_workflow.py -- \
  --out ~/workspace/your_files/xsx-studio-platform
python3 -m unittest tests.test_xsx_platform_core
python3 scripts/ci_local.py
```

## Capability coverage (honest)

Implemented: project lifecycle create/open/save/save-as/reopen with
persistence verified in a fresh Blender subprocess; asset import
(OBJ/FBX/glTF/.blend) + organize + core relink; hierarchy; live
viewport preview renders from the actual scene; timeline play/pause
(GUI), scrub, FPS/duration, keyframe insert/edit/delete; NLA clip
layers additive/retime/reverse/loop; rig templates + IK/FK/pole/foot
lock/hand-prop/finger/facial; camera shots/lens/dolly/orbit;
material/lighting presets per style; code editor/runner changing the
live scene; render queue preview/final with resume; ffmpeg export +
ffprobe; 2D vector backend SVG/PNG export; extension registry.

Partial: physics/VFX/cloth/hair are typed, schema-validated specs
(per-kind parameter ranges; unknown keys rejected at authoring time)
+ Blender-native systems applied by add-on operators (cloth,
collision, soft body, rigid body, hair particles, emitter particles;
idempotent re-apply, headless-tested), not a custom solver.
Simulation bake state is tracked by a deterministic manifest
(`xsx.simulation` in core, `xsx.sim_bake_manifest` in Blender):
per-entry content hashes over spec/world/fps/frame-range/asset
checksums, invalidation diff, fresh/stale/partial/missing status;
it records and compares bakes, Blender still runs them. Audio is a
timeline model (tracks with gain/pan/mute/solo, clips with
start/source-in/duration/fades/loop, add/move/trim/split/duplicate
ops) muxed into exports through ffmpeg (atrim/afade/volume/pan/
adelay/amix) and placeable as sequencer sound strips; no waveform,
recording, effects chain or limiter. Deform evaluation is Blender's;
templates are neutral starting geometry with rigid per-part weights
unless auto-weights/painting; IK/FK blends influence without pose
snapping; foot lock is copy-rotation, not contact solving; render
queue is synchronous single-machine, resume is file-existence based;
workspace area retargeting and play/pause need a GUI window.

Not implemented: smoke/fire/water fluid-domain operator (validated
specs only), simulation bake execution/UI beyond the manifest,
asset catalog thumbnails, render farm, Grease Pencil Cycles render
headless (aborts without libEGL, verified exit 134; GP data creation
works, render-hidden in acceptance), realistic human sculpt/retopo
asset labour. No score, no approval, nothing published.

## Acceptance evidence

Three projects through the same Studio operators/API, no core changes:
A 2D/motion-graphics, B 3D character rig/animation, C mechanical/
vehicle. Evidence under `~/workspace/your_files/xsx-studio-platform/`
(per-project blend/manifest/renders/exports/reopen_report,
`sample.blend`, stage stills, contact sheet, scripted workflow
recording labelled as scripted evidence, `acceptance_summary.json`).
Exact test counts and HEAD are recorded in `REPORT.md` §16 after the
final runs.
