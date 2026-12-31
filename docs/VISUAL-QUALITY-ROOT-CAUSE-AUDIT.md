# Visual Quality Root-Cause Audit — XSX Studio (Part A)

Date: 2027-01-01 (Asia/Yangon). Scope: audit only. No production code,
scene, or rendered output was changed for this document. No score and
no approval are claimed here; visual verdict belongs to xshanex /
GPTWeb at phone size.

## 0. Which snapshot this audit actually covers

The directive snapshot `9ecdba7` is outdated. It is GitHub `main`
(Lantern Keeper v2), not the current work.

Verified 2027-01-01:

- Local checkout `~/workspace/repos/xsx-studio`, branch
  `feature/cinematic-rebuild`, local HEAD `25762a4`
  ("Night Ferry: multi-shot director system + three-shot film,
  stop+smooth"), clean working tree before this audit, no git remote
  configured locally.
- Remote, via the GitHub connector read tool `list_commits`
  (owner `xshanex-05`, repo `XSX-S-STUDIO-`):
  - `feature/cinematic-rebuild` HEAD is
    `d11517d575dc4177548183a0a6f3a12c9fa1ee2e`, message
    "Night Ferry: multi-shot director system + three-shot film
    (local 25762a4)". The remote is a snapshot push, so the SHA
    differs from local while the message records the local commit it
    carries.
  - `main` HEAD is `9ecdba716aea25d084759ee62ef7ff467ac75a7c`,
    "Lantern Keeper v2: value-depth + lantern practical leap, full
    two-mode render, docs". Main has not moved since v2 and does not
    contain v3, Clockwork Garden, or Night Ferry.

Consequence: anyone reviewing from `main` / `9ecdba7` is reviewing
the rejected Lantern Keeper v1/v2 line only. The later work exists
on `feature/cinematic-rebuild` and must not be erased or treated as
if it never happened:

- `9ce3a9d` Animation Engine V3: clip-driven Lantern Keeper v3
  (`blender/lantern_keeper_v3.py`, `animation/lantern_performance.py`,
  `blender/adapters/production.py`).
- `bf4607b` / `57594a4` / `f4bbab3` Clockwork Garden
  (`blender/clockwork_garden.py`, `animation/clockwork_performance.py`).
- `25762a4` Night Ferry (`blender/night_ferry.py`,
  `animation/ferry_performance.py`, `production/director.py`,
  `docs/DIRECTOR-SYSTEM.md`).

Lantern Keeper v1 and v2 are rejected as the visual direction.
REPORT.md §14 states this plainly: "Owner rejected the Lantern
Keeper line." v3 is a different performance pipeline on the same v2
world; it is evidence about the engine, not a rescue of the v1/v2
look, and this audit does not recommend reviving that look.

## 1. Files audited

- `blender/lantern_keeper.py` (240 lines, v1),
  `blender/lantern_keeper_v2.py` (205 lines),
  `blender/lantern_keeper_v2_post.py` (88 lines),
  `blender/lantern_keeper_post.py` (hardcoded path, see §4).
- `blender/leap_seedkeeper.py` (1,086 lines) — the shared builder
  library v1/v2 actually stand on: `mat()`, `ellipsoid()`, `ico()`,
  `box()`, `cyl()`, `tube()`, `curve_tube()`, `torus()`,
  `light_obj()`, `build_girl()`, `build_fox()`, `pine()`, `fern()`,
  `mushroom()`.
- `blender/lantern_keeper_v3.py` (462 lines),
  `blender/clockwork_garden.py` (1,154 lines),
  `blender/night_ferry.py` (860 lines) — for "what changed since".
- `animation/` — `clip_engine.py`, `character_motion.py`,
  `facial.py`, `hand_system.py`, `stop_motion.py`, `curves.py`,
  `ik.py`, `validation.py`, plus the historical `*_proof.py` files.
- `blender/handmade_system.py`, `blender/lighting_system.py`,
  `blender/lighting_presets.py`, `blender/lighting_profiles2.py`.
- `rendering/` — `material_families.py`, `lighting.py`, `grade.py`,
  and the older 2D painterly modules.
- Playbooks: `docs/ANIMATION-ENGINEERING-PLAYBOOK.md`,
  `docs/LIGHTING-VFX-PLAYBOOK.md`, `docs/STOP-MOTION-TECHNIQUES.md`,
  `docs/ANIMATION-QUALITY-STANDARDS.md`,
  `docs/CHARACTER-MOTION-TECHNIQUES.md`,
  `docs/VISUAL-QUALITY-STUDY.md`, `docs/DIRECTOR-SYSTEM.md`.
- `MEMORY.md`, `REPORT.md` (§§11–15 for Lantern/Clockwork/Ferry).
- `tests/test_lantern_keeper_v2.py` and the test inventory in
  REPORT.md.

## 2. Root cause 1 — the scene is assembled from primitives, and the
##    primitives are the silhouette

This is the largest visual cause. v1 does not sculpt a world; it
places scaled primitives and hopes material noise hides them.

- Every builder in `leap_seedkeeper.py` is a Blender primitive:
  `ellipsoid()` = `primitive_uv_sphere_add` scaled,
  `ico()` = `primitive_ico_sphere_add` scaled with a sine lump,
  `box()` = `primitive_cube_add` with a bevel modifier,
  `cyl()` = `primitive_cylinder_add` / `primitive_cone_add`,
  `torus()` = `primitive_torus_add`. Only `tube()` and
  `curve_tube()` build a swept profile, and they sweep a circle.
- The girl is therefore: cone dress (`cyl` with `r2`), ellipsoid
  torso/apron/skull/ears/blush/eyes, torus collar/scarf/cuffs,
  tube arms/legs/fingers/brows, box satchel/boots/scarf tail.
  The fox is ellipsoids + cone ears/snout + tube legs. Detail
  (stitches, fringe, lashes, hair locks) is added *on top of*
  primitive masses instead of the masses themselves being designed.
  At phone size the added detail disappears first and the primitive
  read is what remains: cone dress, ball head, blob apron.
  REPORT.md §12/§13 already record "apron white blob" unchanged
  across v1, v2, and v3 — because none of those versions changed
  the underlying apron ellipsoid.
- The forest in v1 is worse than the library it imports.
  `leap_seedkeeper.pine()` builds five branch tiers with drooping
  tapered branch tubes and needle clusters. v1 ignores it and
  defines its own `simple_pine()`: a cylinder trunk plus four
  flattened icospheres. Four stacked ellipsoids per tree, eleven
  trees, is why the canopy reads as felt blobs/clouds (REPORT.md
  §12). v2 only re-colours and rescales those same tiers by name
  (`STier{i}_{k}`); it cannot fix a silhouette it never rebuilds.
- Same pattern everywhere: ground = one flattened icosphere,
  path = nine flattened icospheres ("disc-like", REPORT.md §12),
  puddles = flat cylinders, hut = box + 4-vertex cone roof,
  mist = three alpha boxes, moon/stars/fireflies = ellipsoids,
  lantern = cylinders + torus handle. Nothing has a designed
  profile (lathe curve, sculpted displacement, cut silhouette),
  so every edge is either a perfect ellipse or a bevelled box edge.
- Material noise is asked to do geometry's job. `mat()` adds
  object-space noise colour variation and bump (felt fibre at
  scale 90, clay at 55, bark at 22) plus sheen/subsurface. At
  360x640 with denoising (see §5) that micro-bump is below one
  pixel and is smoothed away; what survives is flat albedo on a
  primitive. "Handmade" was implemented as a shader setting, not
  as form, edge treatment, or surface breakup at a scale the
  camera can see.

Fix direction (not done here): designed profiles first (lathe /
sweep with non-circular section / sculpted or displaced forms with
asymmetry), silhouette approved in unlit clay at phone size before
materials, and surface detail sized to the render resolution.
Clockwork Garden already moves this way (`lathe()` for torso, pots,
pump; bevels everywhere) — see §8.

## 3. Root cause 2 — v1/v2 performance is one hand-written `pose()`
##    function, not the engine

- `lantern_keeper.pose(S, t, profile)` is a single function that
  directly sets root/hips/hip/knee/shoulder/elbow/head/eye/lid/
  mouth/scarf transforms, lantern position, light energy, emission
  strength, fox, fireflies, mist, and camera, all from inline
  `seg()`/`lerp()` formulas and sine waves. Walk bob is
  `abs(sin(t*5.2))`, arm swing is `-sin(ph)*20°`, kneel is fixed
  hip/knee angles, reach is a shoulder angle lerp, the lantern
  follows a hand position computed from the root (`x+0.42`), not
  from the actual wrist. There is no IK, no foot planting, no
  contact solve, no weight transfer, no anticipation/overshoot
  structure beyond smootherstep easing.
- The reusable engine existed at the same time (`animation/
  clip_engine.py`, `character_motion.py`, `facial.py`,
  `hand_system.py`, `stop_motion.py`, `ik.py`) but v1/v2 do not
  call it. v1 imports only `smootherstep`/`clamp01` from
  `animation.curves`. REPORT.md §13 confirms: "v1/v2 performance
  was manual `pose()` formulas; the engine modules were not
  driving the scene." So the showcase that was judged visually was
  the weakest animation path in the repo, while the stronger path
  was only proven in unit tests and demos.
- v2 makes this structural: `pose_v2()` calls `K.pose(...)` first,
  then patches emission, light energy, halo scale, and camera
  offset on top. Every v2 improvement is a post-hoc override of a
  v1 decision. That is why v2 could fix value layers and lantern
  clipping but not acting, contact, canopy form, or the apron:
  the architecture only allows tinting and nudging.
- Stop-motion is quantisation plus jitter, not held-pose acting:
  `pose()` floors time to 12 poses/s and adds ±0.004 root jitter.
  Poses are still sampled from continuous sine formulas, so holds
  freeze mid-swing shapes that were never authored as key poses.
  The engine's `stop_motion.py` (pose schedule, Bresenham holds,
  seeded imperfection) and `facial.py` replacement mode were not
  used here.
- Camera is five keyframed positions lerped with smootherstep in
  the same function. No shot list, no coverage/continuity check,
  no framing validation — which is how v1 shipped with the fox
  cropped in the hero frame and v2 had to pull the camera back by
  a hardcoded offset after `t=9.0`.

## 4. Root cause 3 — hardcoded local paths and post scripts that
##    cannot be re-run by anyone else

- `blender/lantern_keeper_v2_post.py` lines 13–15:
  `ROOT = os.path.expanduser("~/workspace/your_files/xsx-studio-part1/lantern-keeper")`
  and `V2 = os.path.join(ROOT, "v2")`. Same pattern in
  `blender/lantern_keeper_post.py` line 7. Input frames, bloom
  output, encode output, contact sheets, and the reused v1
  `score.m4a` all resolve under that one personal directory.
  There is no CLI argument, environment override, or repo-relative
  default. On any other machine (or after moving the folder) the
  post step fails or, worse, blooms/encodes stale frames.
- Related fragility in the same script: `encode()` uses ffmpeg
  `-shortest` against the reused score, and `contact()` assumes
  specific frame files exist (`frames-stop/f0136.png` for the v1
  hero). REPORT.md §14 records that an audit of the old post
  scripts found "hardcoded paths, stale-frame and -shortest risks
  in leap/lantern posts, not fixed: out of scope files" and that
  `scripts/encode_cinematic.py` was written to replace that pattern
  for Clockwork. The lantern post scripts still carry the risk.
- The scene scripts themselves are portable (`--out DIR` required),
  so the break is specifically at the finishing step — exactly
  where reproducibility matters for evidence.

## 5. Root cause 4 — render settings erase the detail the scene
##    claims to have

- v2 defaults: `--res 360x640 --samples 2`, Cycles, denoising on,
  `max_bounces=2`, diffuse/glossy bounces 1, view transform
  `Standard` with `Medium High Contrast`, exposure 0.10
  (`lantern_keeper_v2.py` `main()`). v1 defaults to 540x960/2spp
  but REPORT.md §11 records the delivered v1 as native 360x640
  Cycles 1spp+OIDN. Both are encoded 720x1280 — a labelled 2x
  Lanczos upscale (`lantern_keeper_v2_post.py` `encode()`:
  `scale=720:1280:flags=lanczos`), not native resolution.
- At 360px wide, the girl's face is a few dozen pixels; stitches
  (0.011 units), lashes, fringe, felt fibre bump, and needle
  detail are sub-pixel. 2spp + OIDN then smooths what little
  contrast remains, because the denoiser cannot distinguish
  intentional micro-texture from noise at that sample count.
  The pipeline first builds detail too small to see, then
  denoises it away, then upscales the result. Softness at full
  size is recorded in REPORT.md §§11–13 and MEMORY.md; it is a
  settings outcome, not a surprise.
- `Standard` view transform (v1/v2/v3) clips saturated practicals
  harder than AgX; v1's lantern "clipped to a white box" and v2
  had to cap emission and move the work into light energy + post
  bloom. Clockwork/Night Ferry switched to AgX. The look problem
  and the tone-mapping choice were coupled, but only the emission
  number was tuned.
- Lighting is hand-placed per scene (v1: KeyBlue 260, RimMoon 340,
  HutLight 14, LanternLight animated to 26; v2 patches energies to
  165/300/62 and adds FaceFill). The reusable systems —
  `lighting_presets.py` (9 presets), `lighting_profiles2.py`,
  `lighting_system.py` (SkyRig/LightRig/Atmosphere/
  BackgroundLayers), `handmade_system.py` (replacement faces,
  cloth chains, cascade) — are not used by Lantern Keeper at all.
  So each scene re-invents balance by trial, and value-depth
  failures (one flat teal canopy mass in v1) are discovered after
  a full render instead of being prevented by a preset + value
  check. `rendering/material_families.py` likewise describes
  physical surface params that the Blender `mat()` only partially
  mirrors; there are two material vocabularies and the scene uses
  the weaker one.

## 6. Root cause 5 — tests prove code behaviour, not the picture

- `tests/test_lantern_keeper_v2.py` is 3 tests: AST import-safety
  (no top-level scene calls, `__main__` guard present) and one
  bloom behaviour test (warm bright glows, dark stays dark, core
  stays bright). Nothing renders a frame, checks framing, checks
  that the fox is in frame, checks value separation, checks
  contact (hand on handle, feet on ground), or compares a still
  against an approved reference. A scene can pass every test and
  still look wrong — and did.
- The wider suite has the same shape. REPORT.md baseline: full
  discovery 72 modules / 791 tests with 67 expected failures;
  curated gate 19 modules / 323 tests at V3 time, later 27 modules
  for Night Ferry. Those tests are valuable for the engine
  (curves, clips, IK, validation, director rules) but the visual
  gate is author inspection of contact sheets. `docs/
  ANIMATION-QUALITY-STANDARDS.md` already separates automated
  checks from "Visual checks (human, phone size first)" — the
  failure was treating the first list as evidence for the second.
- Playbooks describe techniques (`ANIMATION-ENGINEERING-PLAYBOOK`,
  `LIGHTING-VFX-PLAYBOOK`, `STOP-MOTION-TECHNIQUES`,
  `CHARACTER-MOTION-TECHNIQUES`) but v1/v2 were built beside them,
  not from them. Documentation existed; enforcement (a scene must
  drive performance through clips, lighting through presets, and
  pass a phone-size still gate before a full render) did not.
  `docs/VISUAL-QUALITY-STUDY.md` (Clockwork) is the first doc that
  ties reference study → design decisions → self-critique fixes;
  Lantern Keeper never had that loop before rendering 288 frames.

## 7. Root cause 6 — REPORT/MEMORY drift hides which version is real

- REPORT.md header still says: branch `feature/animation-engine-v3`
  from GitHub `main` `9ecdba7` / local `e8fe9ea`, "header refreshed
  for Animation Engine V3 (see §13; final branch HEAD recorded
  there)". The actual local branch is `feature/cinematic-rebuild`
  at `25762a4`, and §§14–15 (Clockwork, Night Ferry) were appended
  below a header that describes an older branch. A reader who
  trusts the header reviews the wrong snapshot — which is how a
  directive can be written against `9ecdba7` after three more
  scenes exist.
- MEMORY.md "Current state" leads with Clockwork Garden and does
  not mention Night Ferry there (it is in the decision log at the
  bottom), and still carries older test counts (62 modules / 588
  tests) above the newer counts in REPORT.md. Both files are
  append-mostly; neither has a single dated "current HEAD /
  current branch / superseded" line that is updated every batch,
  despite MEMORY.md's own rule that a batch is not done until
  MEMORY.md and REPORT.md match what was done.
- Status honesty itself is good — "No approval claimed",
  "VISUAL VALIDATION PENDING", labelled upscales, not-ear-verified
  scores are recorded consistently. The drift is about *which*
  work is current, not about claiming approval. That distinction
  matters: the fix is header discipline, not more caveats.

## 8. What changed since v1/v2 (and what did not)

Changed:

- Performance path: v3 authors acting as ClipEngine clips
  (`animation/lantern_performance.py`) sampled by ShotSampler and
  applied via `apply_shot_sample`/`SceneBindings`, with two-bone
  IK, articulated fingers, cloth-bake scarf, hair locks, and
  replacement mouths. Clockwork and Night Ferry keep that path
  (`clockwork_performance.py`, `ferry_performance.py`) and add
  frame-sequence validation (`animation/validation.py`,
  `scripts/validate_clockwork.py`, `scripts/validate_ferry.py`).
- Construction: Clockwork adds `lathe()` profiles and bevelled
  forms; Night Ferry builds two characters and a layered shore
  set (307 objects) instead of reusing the girl/fox.
- Camera/coverage: `production/director.py` validates shot lists
  (contiguous coverage, 180° rule, eyeline, match-on-action,
  scale progression) before rendering; Night Ferry is three shots
  with hard cuts instead of one lerped camera move.
- Render: Clockwork/Night Ferry render native 480x854 (not
  upscaled), AgX, adaptive samples (Clockwork 3–8, Ferry 4) +
  OIDN, verified encode via `scripts/encode_cinematic.py`.
  Still CPU-limited and soft at full size, but no longer a 2x
  upscale of 360x640/2spp.
- Process: `docs/VISUAL-QUALITY-STUDY.md` reference study and
  self-critique before/after stills; first-still fixes recorded
  for Night Ferry (cropping, mist rectangles, halo disc, blown
  emission, hair over face) instead of only post-render notes.

Not changed / still open:

- Lantern v3 keeps the v2 world, so canopy blobs and apron blob
  remain (REPORT.md §13). The engine leap did not include an
  asset leap for that scene.
- Characters are still assembled from primitives/tubes in every
  scene, Clockwork robot included; lathe profiles help, but there
  is no sculpted/retopologised hero asset, no displacement-level
  surface breakup, and faces remain simple (Ferry passenger eye
  "panda-like" in close two-shot, REPORT.md §15).
- Native resolution is still below delivery size; synthesized
  scores are still not ear-verified; GitHub Actions CI is still
  not operational (403 workflows permission); binaries remain
  local-only.
- The old lantern post scripts still have hardcoded paths (§4);
  only the newer encode path avoids them.

## 9. Summary for the reset

The visual failure was not one bad render. It was: primitive
silhouettes + sub-pixel material detail + a hand-written pose
function bypassing the engine + hand-placed lights bypassing the
lighting system + 360x640/2spp/denoise/upscale erasing what detail
existed + tests that cannot see the picture + docs whose headers
point at an old snapshot. v2 tuned colour and light energy inside
that structure, so it improved value separation without changing
form, acting, or finish. The later scenes fix the performance,
coverage, encode, and tone-mapping layers; the remaining gap is
asset construction and a pre-render visual gate. Part B
(`docs/VISUAL-DIRECTOR-TRAINING.md`) turns professional references
into rules for closing that gap in this pipeline.
