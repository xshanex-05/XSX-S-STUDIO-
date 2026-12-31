# Animation Engineering Playbook

Central reference. Read `MEMORY.md` first, then this. Companion
playbooks: `ANIMATION-SYSTEM-ARCHITECTURE.md` (layering/contracts),
`STOP-MOTION-TECHNIQUES.md`, `CHARACTER-MOTION-TECHNIQUES.md`,
`LIGHTING-VFX-PLAYBOOK.md`, `ANIMATION-QUALITY-STANDARDS.md`
(gates), `ANIMATION-EXPERIMENT-LOG.md` (dated evidence).

Status honesty: everything below is IMPLEMENTED + TESTED (unit
level) unless marked otherwise. Automated PASS is not visual PASS.
Nothing here is APPROVED or PUBLISHED; Production Ready is NOT
claimed. Judge every technique at phone size (390px) in a real
scene before trusting it.

Each technique entry follows the same contract:
objective / math / contract (inputs, outputs, invariants) / code /
adapter (how it reaches Blender or the renderer) / scene use /
cost / tests / failure modes / when to use and when not.

Global rules: deterministic seeds always; importing a module never
resets a Blender scene (explicit `reset_scene()` only, see
`docs/REPAIR-2026-12-30.md`); proof scripts (`*_proof.py`) are
history/regression only, production imports the engine modules;
simulation is baked so any frame can be sampled in any order.

## 1. Curves — `animation/curves.py` (869 lines)

- Objective: one timing vocabulary for every animated value, so
  easing is chosen by intent, not re-derived per scene.
- Math: stepped, linear, smoothstep `3t²−2t³`, smootherstep
  `6t⁵−15t⁴+10t³`, Hermite with explicit tangents, cubic Bezier
  with CSS-style x-inversion (solve x(u)=t, then read y(u)),
  quad/cubic/quart/sine/expo/circ/back/elastic/bounce ease family,
  analytic damped spring (stiffness/damping/mass, closed form, no
  integration drift), value-noise fBm envelope, vector lerp,
  quaternion slerp (shortest arc, no euler flip).
- Contract: sample at arbitrary t; endpoints exact (f(0)=0,
  f(1)=1 where the family allows); non-finite input is rejected,
  not silently propagated; periodic use loops by construction.
- Code: `clamp`, `lerp`, `remap`, `stepped`, `hermite`,
  `cubic_bezier`, `ease_*`, spring and noise helpers, slerp.
- Adapter: pure Python, no bpy. Scene code samples curves and
  writes keyframes or per-frame values; Blender interpolation is
  set to CONSTANT for held poses, BEZIER only in smooth mode.
- Scene use: lantern cascade timing, camera push-in, cloth wind
  envelope, facial blend weights, lighting timeline easing.
- Cost: O(1) per sample, no allocation-heavy paths.
- Tests: `tests/test_animation_curves.py` (26).
- Failure modes: elastic/back overshoot reads as cartoon bounce
  on a handmade puppet; spring with low damping never settles
  inside a short shot; Bezier x-inversion needs monotonic x
  control points or the solve is ambiguous.
- When: default for all timing. When not: never elastic/spring
  for stop-motion held poses — use `stepped` so the pose truly
  holds; never ease a value that must land on an exact frame
  (use the stop-motion schedule instead, §3).

## 2. Clip engine — `animation/clip_engine.py` (868 lines)

- Objective: compose motion from layered clips instead of
  rewriting a walk cycle for every prop, glance, or expression.
- Math: pose = dict of channels; blending is weighted lerp for
  scalars/vectors and slerp for quaternion channels; additive
  layers add (pose − reference); masks select channel groups
  (upper/lower/face/secondary).
- Contract: `Track`/`Marker`/`Clip`/`TimeRemap` are data;
  `ClipInstance` carries speed, reverse, loop, blend in/out;
  `blend_layers` applies layers in order over a base pose;
  invalid channel values are rejected by `validate_pose`.
- Code: `ClipEngine`, `Layer`, `crossfade_poses`, `blend_poses`,
  `additive_pose`, `channel_group`, `resolve_mask`.
- Adapter: engine output is a pose dict per sample time; the
  Blender side maps channels to object/bone transforms. No bpy
  import in the engine itself.
- Scene use: walk (base) + hold lantern (upper additive) + head
  turn (masked override) + expression (face layer) in one shot.
- Cost: O(channels × layers) per sample; trivial next to render.
- Tests: `tests/test_clip_engine.py` (19).
- Failure modes: additive layer without a sane reference pose
  doubles offsets; mask typos silently drop channels (validate
  masks against the pose); crossfading two foot-locked walks
  breaks foot lock — blend at a contact frame instead.
- When: any shot with simultaneous actions. When not: a single
  held stop-motion pose sequence does not need layers; key poses
  directly through the stop-motion sampler.

## 3. Stop motion — `animation/stop_motion.py` (524 lines)

Full treatment: `STOP-MOTION-TECHNIQUES.md`. Summary:

- Objective: the house movement language — 12 unique poses/s held
  on twos at 24fps delivery — as an exact schedule, not a vibe.
- Math: pose index = floor(t × pose_fps); `allocate_holds`
  distributes total output frames over poses with no dropped or
  duplicated pose; imperfection boil is seeded
  (project, shot, pose) with spatial correlation so neighbouring
  poses wobble together instead of jittering independently.
- Contract: profiles 12/15/18 poses/s; quality profiles
  classic/refined/hybrid separate imperfection amplitude from
  pose rate; same seed → identical schedule and boil, forever.
- Code: `StopMotionProfile`, `frame_schedule`, `pose_frame_ranges`,
  `ImperfectionEngine`, `apply_imperfection`, `StopMotionSampler`.
- Adapter: Blender keyframes with CONSTANT interpolation;
  showcase `blender/showcase_little_light.py` renders the same
  scene stop (CONSTANT, on twos) vs smooth (BEZIER, 24fps).
- Scene use: Leap 1–3 handmade worlds, Little Light showcase.
- Cost: schedule O(frames); imperfection O(poses).
- Tests: `tests/test_stop_motion.py` (16).
- Failure modes: smoothing the boil away kills the handmade
  feel; uncorrelated boil reads as video noise; wrong hold
  allocation drops the acting beat pose.
- When: default for handmade stories. When not: fluid camera
  moves and water/light animation stay smooth even inside a
  stop-motion shot (hybrid profile exists for exactly this).

## 4. Character motion, IK, hands, face

Full treatment: `CHARACTER-MOTION-TECHNIQUES.md`. Modules:
`animation/character_motion.py` (454), `animation/ik.py` (413),
`animation/hand_system.py` (490), `animation/facial.py` (491).

- Objective: weight before detail — a puppet that stands, walks,
  grips, and looks with intent at phone size.
- Math: centre of mass over the support polygon; foot lock with
  heel-strike → roll → toe-off; hip/shoulder counter-rotation;
  head stabilisation against body bob; two-bone IK by law of
  cosines with pole direction and joint limits; finger curl as a
  function of grip with per-finger phase; gaze saccades as seeded
  fixations, eyes before head before body.
- Contract: `character_motion_at(phase)` returns a full
  `MotionState`; `two_bone_ik` clamps unreachable targets instead
  of NaN-ing; `check_prop_fit` reports distance/penetration
  before a grip is trusted; facial channels blend by weight,
  visemes override jaw/mouth only.
- Adapter: pose dicts into Blender objects/bones; replacement
  faces and smooth facial modes share the same channel contract.
- Scene use: Seed Keeper cradle hands, lantern grip, dialogue
  close-ups (lip-sync adapter feeds viseme keys).
- Cost: O(1) per limb/face sample.
- Tests: `tests/test_character_motion.py` (28),
  `tests/test_ik_hand_facial.py` (36).
- Failure modes: foot slide, COM outside support (reads as
  falling), pole flips, fingers intersecting the prop, gaze
  locked dead-centre (reads as doll, not alive).
- When: every character shot. When not: background crowd
  silhouettes do not need IK hands; spend the budget on the hero.

## 5. Cloth and hair — `physics/cloth_profiles.py`, `physics/hair_system.py`

- Objective: felt/cloth secondary motion that survives
  stop-motion holds and random-access rendering.
- Math: Verlet integration, fixed timestep + substeps,
  distance/bend/shear constraints, damping floor, wind force,
  pinning/anchors, body collision + approximate self-collision;
  hair as strand groups with clumping, held vs smooth sampling.
- Contract: material profiles scarf/coat/dress/cape/ribbon/flag/
  felt; deterministic bake — `frame_at(50)` after sampling frame
  120 returns the identical result (no state leakage); felt is
  stiff and matte, never realistic fabric.
- Code: `ClothSim`, `ClothBake`, `get_profile`, `HairSystem`,
  `HairBake`, `detective_hair` preset.
- Adapter: baked vertex/strand positions written per frame;
  Blender cloth physics is not required at render time.
- Scene use: scarf/coat tails in wind, felt banners, hair locks
  replacing the old scallop band.
- Cost: bake is O(frames × particles × constraints); sampling a
  baked frame is O(1). Bake once, render many.
- Tests: `tests/test_cloth_hair.py` (19).
- Failure modes: stretch under fast motion (raise substeps),
  self-collision popping, wind phase fighting the pose boil.
- When: any hero garment/hair. When not: distant background
  cloth — use a curve-driven sway; full sim is wasted there.

## 6. Environment, weather, VFX

Full treatment: `LIGHTING-VFX-PLAYBOOK.md`. Modules:
`environment/layers.py`, `environment/procedural.py`,
`environment/weather.py`, `vfx/particles.py` (635).

- Objective: miniature-world depth and atmosphere from seeded
  data, art-directed per shot.
- Math: depth layers with parallax/haze/DOF/occlusion factors;
  seeded procedural forest/islands/village with art-direction
  parameters (palette jitter, density, scale); 12 weather
  profiles (dust, embers, fireflies, fog, leaves, lightning,
  magic, pollen, rain, snow, storm, wind) with profile blending;
  particle emitters with rate/lifetime/turbulence/curves, 19
  presets in 5 categories, layered waterfall
  (sheet/streaks/foam/mist/spray — never a single ribbon).
- Contract: same seed + same art direction → same scene;
  particle systems bake to a cache for random-access frames.
- Adapter: prop/particle data becomes Blender objects/instances;
  haze and DOF factors feed lighting/camera, not geometry hacks.
- Scene use: Leap ridge forests, floating islands, snow village,
  pond mist, fireflies at dusk.
- Cost: generation O(props); particles O(alive) per baked frame.
- Tests: `tests/test_environment_vfx.py` (17).
- Failure modes: procedural scatter without art direction reads
  as noise; uniform haze flattens the miniature depth it was
  meant to sell; particle counts that look fine in a still crawl
  in motion.
- When: world-building shots. When not: a locked close-up needs
  one hero background, not a generated forest.

## 7. Lighting, camera, materials

Full treatment: `LIGHTING-VFX-PLAYBOOK.md`. Modules:
`blender/lighting_profiles2.py` (676),
`cinematography/camera_rig.py` (764),
`rendering/material_families.py` (417).

- Objective: mood as data — direction, colour, exposure,
  atmosphere — animated over a timeline, applied lazily.
- Math: profiles lerp component-wise (sky, sun/moon, key/rim/
  fill/bounce, fog, exposure, practicals); `profile_at` samples
  a timeline; lantern cascade, fire flicker, lightning schedule,
  and aurora are seeded functions of t; camera moves are
  quaternion-based (no euler flip) with lens/focus/DOF model;
  material families map to Principled BSDF parameters with a
  wet variant and a light-response evaluator.
- Contract: `merged_profiles()` exposes 23 profiles (14 new
  moods merged over the 9 Leap-era presets in
  `blender/lighting_presets.py`); `validate_profile` rejects
  incomplete data; importing never touches bpy — `apply_profile`
  is the explicit, lazy step.
- Adapter: `apply_profile(profile, scene, bpy_module)` builds
  the rig in Blender; camera `CameraState`/`sample_trajectory`
  drive the scene camera; families become Blender materials.
- Scene use: dawn → golden → dusk → night arc (Leap 3, Little
  Light), lantern village cascade, neon-noir detective shots.
- Cost: profile sampling O(1); apply is scene-build cost, paid
  once per keyframe set, not per render sample.
- Tests: `tests/test_lighting_profiles2.py` (16),
  `tests/test_camera_materials.py` (19),
  `tests/test_lighting_presets.py` (3, legacy presets).
- Failure modes: profiles that differ only in brightness;
  exposure clipping skin/felt colour; god rays faked with
  triangle meshes instead of atmosphere + direction; camera
  quaternion discontinuity between keyframes.
- When: every shot gets a named profile + timeline. When not:
  do not hand-tune lights per frame — fix the profile, so the
  fix is reusable.

## 8. Validation — `animation/validation.py` (54 lines)

- Objective: catch mechanical defects before a human has to.
- Math/contract: `frame_jumps`, `foot_slide`,
  `ground_penetration`, `loop_continuity`,
  `held_frame_consistency`, `brightness_pops`, `validate_motion`
  — each returns offending indices, not just a boolean.
- Adapter: run on sampled pose/position series pre-render and
  on brightness series post-render.
- Cost: O(frames). Tests: `tests/test_animation_validation.py` (7).
- Failure mode: treating a clean validation report as a visual
  verdict. It is a floor, not a ceiling — see
  `ANIMATION-QUALITY-STANDARDS.md`.
- When: every render candidate. When not: never skip it because
  the stills looked fine; motion defects hide between stills.

## Runnable example

`python3 examples/animation_engine_demo.py` — exercises curves,
clip layers, stop-motion schedule, character/IK/hand/face,
cloth/hair bake, environment/weather/particles, lighting
timeline, camera move, and validation in one deterministic run.

## Rules recap

Deterministic seeds always. Import never resets a scene. Proof
scripts are history; production uses these modules. Automated
PASS != visual PASS. Judge at phone size. Owner verdict is the
only APPROVED; nothing here is PUBLISHED or Production Ready.

## V3 production pipeline (2026-12-31)

Objective: clips must drive a real Blender character, not print
contracts. Data flow: `animation/lantern_performance.py`
(ClipEngine layers + gait plants) -> `ShotSampler.sample(t)` ->
`blender/adapters/production.apply_shot_sample(sample, bindings)`
-> joint pivots / finger pivots / cloth mesh / hair curves /
facial parts / camera / prop. Missing required bindings raise
`BindingError`; never silently skip a hand or foot.

Key techniques: stance feet are world-locked plant points (swing
foot arcs plant-to-plant, heel-strike/toe-off pitch); two-bone IK
solved in body space, converted once through SpaceMapping;
joint empties are aimed along the solved chain so segment meshes
follow; prop attachment switches at the grab event where hand
target == handle point exactly (no jump); stop-motion holds
EVERY system at pose time, including weather/particles/lighting.

Tests: `tests/test_lantern_v3_pipeline.py` (pure) and
`tests/blender/test_production_animation_pipeline.py` (real
Blender headless; fake-object tests are not integration proof).
Failure mode: a module existing is not integration; the render
and the Blender test are the proof.
