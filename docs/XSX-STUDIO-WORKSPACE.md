# XSX Studio Workspace (Blender Add-on)

A **general-purpose** animation studio inside Blender. There is no
built-in art-direction lock (no fixed handmade/cartoon/realistic
look): project type and art direction are per-project fields, and the
same operators serve character animation, product/vehicle, creature,
mechanical, motion-graphics/2D and scene projects.

Status labels follow `README.md`. As of this writing the add-on is
`IMPLEMENTED`; headless test + acceptance runs are required before
calling it `TESTED`, and nothing here is `APPROVED` or `PUBLISHED`.

## Launch

GUI (install once, then enable **XSX Studio** in Preferences):

```bash
python3 scripts/build_addon_zip.py
# dist/xsx_studio-0.1.0.zip            -> Preferences > Add-ons > Install
# dist/xsx_studio-0.1.0-extension.zip  -> Preferences > Get Extensions >
#                                         Install from Disk (Blender 4.2+)
~/workspace/.tools/blender/blender
# then: View3D sidebar (N) > XSX Studio > Project > New,
#       and "Create XSX Studio Workspace" for the studio layout
```

Headless, without installing (registers the package from the repo):

```bash
# test suite
~/workspace/.tools/blender/blender -b --factory-startup \
    --python tests/blender/test_xsx_studio_platform.py

# acceptance: 3 projects end-to-end + evidence
~/workspace/.tools/blender/blender -b --factory-startup \
    --python scripts/xsx_acceptance_workflow.py -- \
    --out ~/workspace/your_files/xsx-studio-platform
```

## Workspace layout

`xsx.create_workspace` creates/activates an **XSX Studio** workspace
whose areas are: 3D Viewport, Timeline (Dope Sheet in Timeline mode),
Graph Editor, Text Editor (Python), Properties, Outliner/Hierarchy,
NLA clip/layer editor. In a GUI session it duplicates a factory
workspace and retargets its areas. Headless, there is no window to
duplicate into, so it retargets the existing screen's areas when
possible and always records the intended layout in scene properties
(`scene.xsx.workspace_layout`) and the `XSX_WORKSPACE_LAYOUT.json`
text block. Companion XSX panels also live in the Dope Sheet, Graph,
NLA and Text editors.

## Panels (all controls wired to real operators/properties)

- **Project** — name, type, art direction, animation method, root;
  New / Open / Save-Save As; workspace creation. A project is a
  `.blend` plus a `<name>.xsx.json` manifest (style/type, assets,
  shots, render jobs) written beside it on save.
- **Asset Browser** — registry list; import OBJ/FBX/glTF/.blend,
  register active object, select, organize into a category
  collection, remove; template menu.
- **Hierarchy** — scene objects with parent depth, select, hide
  toggles, parent/unparent (keep transform), duplicate, delete.
- **Viewport Preview** — shading modes, camera view, overlays,
  frame selected/all, preview render of the **live scene** (never a
  pre-rendered stand-in), preview resolution.
- **Timeline / Keyframes** — play/pause, scrub to start/end/prev/next
  key, current frame, start/end, FPS, insert/edit/delete keyframes.
- **Clip / Layer Editor (NLA)** — push action to an NLA track
  (replace/additive/subtract/multiply), repeat/loop, retime scale,
  reverse, influence, mute/solo/delete track.
- **Rig Controls** — create skeleton (humanoid/quadruped/bird/
  mechanical/custom spec), bind mesh (vertex groups + Armature
  modifier), automatic weights, IK/FK sliders per limb, foot lock,
  finger curl, attach/detach hand prop (Child Of constraint),
  facial morph shape-key sliders.
- **Camera / Shots** — shot list; create/activate/delete shots
  (timeline markers bound to cameras), lens, lens/dolly keyframes,
  camera orbit keyframes for product/vehicle work.
- **Material / Lighting** — preset menus (below), add light,
  subdiv/bevel/solidify/displace modifiers, apply last modifier.
- **Python Code** — create/open the script text block in the Text
  Editor, run it with `bpy` + `xsx` in the namespace; output and
  tracebacks are captured to the panel and `XSX_CODE_OUTPUT`.
  Running a script edits the live scene/preview immediately.
- **Render Queue** — jobs stored in scene properties (preview/final,
  frame range, resolution, Cycles samples, output dir, status),
  run one (resume skips existing frames) or the whole queue,
  ffmpeg MP4 export verified with ffprobe.
- **Object Properties** — role, transform, mesh/rig stats, action.

## Templates and presets (style-independent)

Mesh templates (`xsx.template`): humanoid character (lathe parts,
vertex groups, Blink/Smile/BrowRaise/JawOpen shape keys), quadruped,
bird, vehicle (named wheels), product (lathe + plinth), mechanical
arm, scene props/set, 2D grease-pencil scene. Plus lathe/profile
mesh, bevelled curve-to-mesh, and OBJ/FBX/glTF/.blend import.

Skeletons (`xsx.create_rig`): humanoid (IK arms/legs with pole
targets, foot-lock copy-rotation, 5x3 finger bones), quadruped
(front/back leg IK), bird (wing chains), mechanical (hinge/piston
chain + IK wrist), custom from a `name,parent,hx,hy,hz,tx,ty,tz;...`
spec. Imported meshes/rigs work through the same bind/weight tools.

Material presets: realistic PBR, skin, anime toon (Cycles-compatible
cel ramp from normal·key direction), flat motion-graphics, product
gloss, sci-fi emissive, clay,
felt, metal, glass, wood, foliage. Lighting presets: three-point,
product studio, daylight, night neon, flat motion, dramatic.

## Acceptance workflow

`scripts/xsx_acceptance_workflow.py` builds three different projects
through the operators above (no hardcoded demo scene bypassing the
studio), each: create → assets → scene → edit animation → preview
render from the live scene → save → **reopen in a fresh Blender
subprocess and verify persistence** → preview (270x480, Cycles 4 spp)
+ final (270x480, 16 spp) render jobs with a resume check → ffmpeg
MP4 + ffprobe.

- **A — 2D / motion graphics:** flat shapes built by the code runner,
  flat/toon materials, keyframed sun/blob; grease-pencil template
  attempted and its real status recorded in the summary.
- **B — 3D character:** humanoid template + rig + IK hand wave +
  facial morph + hand prop, additive NLA clip layer, two
  marker-bound shots.
- **C — Mechanical / vehicle:** vehicle + product + mechanical arm
  rig, procedural driver on the vehicle root, wheel-spin keys, arm
  IK keys, camera-orbit keys, product-studio lighting.

Evidence in the output folder: per-project `scenes/project.blend` +
manifest, `renders/`, `exports/*.mp4`, `reopen_report.json`,
`reopened_still.png`; top-level `sample.blend` (project B),
`stages/*.png` live-scene stage renders with `captions.txt`,
`contact_sheet.png`, `workflow_recording.mp4` (scripted evidence
assembled from stage renders — **not** a GUI screen capture), and
`acceptance_summary.json`.

## Honest capability coverage / weaknesses

- The viewport is Blender's own viewport on the live scene; the
  add-on adds controls, it does not replace the renderer. Preview
  renders are Cycles stills of the current scene state.
- Workspace creation needs a GUI window to duplicate a workspace;
  headless runs record the layout and retarget existing areas (see
  above). Play/pause needs a GUI playback clock; headless scrubbing
  evaluates the scene frame by frame instead.
- Templates are neutral starting geometry with named parts/groups,
  not finished characters/products. Skinning weights are per-part
  rigid groups unless automatic weights are run; expect to paint
  weights for production deformation.
- IK/FK switching blends constraint influence; there is no FK/IK
  pose snapping. Foot lock is a copy-rotation constraint, not a
  full contact solver.
- Facial morphs are four procedural shape keys on the template head;
  imported characters bring their own morphs, which the same panel
  exposes.
- Grease-pencil creation uses the GP v3 data API and reports
  honestly if the running Blender does not expose it; 2D projects
  also work with flat mesh shapes (project A does both).
- The render queue is single-machine and synchronous (Blender UI
  blocks while rendering); resume is per-frame file existence.
- The pure-Python `xsx/` core is optional: the code runner exposes
  it as `xsx` when importable and a standalone namespace otherwise.
  Nothing in the add-on depends on unfinished core details.
- Not covered: audio editing/mixing, simulation baking UI, asset
  library (`.blend` asset catalog) integration, multi-user/review,
  farm rendering.
