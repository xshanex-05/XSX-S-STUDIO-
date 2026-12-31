# Animation System Architecture

How the reusable engine fits together, and the contracts each
layer owes the next. Technique detail lives in
`ANIMATION-ENGINEERING-PLAYBOOK.md`; this file is the map.

Status: IMPLEMENTED + TESTED at unit level (curated gate
19 modules / 323 tests, see `docs/FINAL-TEST-RESULTS.md`).
Automated PASS != visual PASS. Nothing APPROVED or PUBLISHED;
Production Ready NOT claimed. GitHub Actions CI is NOT
operational; the local runner is the gate (`docs/CI.md`).

## Layer stack

```
curves (timing vocabulary)
  -> clip_engine (tracks, layers, masks, markers)
    -> character_motion / ik / hand_system / facial (pose sources)
      -> stop_motion (pose schedule + imperfection boil)
        -> cloth/hair physics (baked secondary motion)
          -> environment layers/procedural/weather + vfx particles
            -> lighting_profiles2 (mood data + animated timeline)
              -> camera_rig (quaternion moves, lens, focus)
                -> material_families (surface data)
                  -> Blender scene (leap_*, showcase_*, part1)
                    -> grade_post -> ffmpeg mux/verify
validation (animation/validation.py) taps every sampled series
```

Data flows down as plain Python values (floats, tuples, dicts,
dataclasses). Only the Blender scene layer imports bpy, and only
inside explicit apply/build functions — importing any engine
module is side-effect free and never resets a scene. That rule
was earned the hard way (`docs/REPAIR-2026-12-30.md` §B: library
imports used to delete the scene and create ~45 materials).

## Per-layer contract

### Curves (`animation/curves.py`)
- Objective: shared timing language.
- Math: closed-form eases, Hermite, Bezier x-inversion, analytic
  spring, fBm noise, slerp.
- Contract: pure functions of t; endpoints exact; non-finite
  input rejected. No state, no seed needed except noise.
- Adapter: sampled by every layer above; writes values, never
  keyframes directly.
- Cost O(1)/sample. Tests: test_animation_curves (26).
- Failure: overshoot families on held poses. When not: exact
  frame landings belong to the stop-motion schedule.

### Clip engine (`animation/clip_engine.py`)
- Objective: layered pose composition.
- Math: weighted lerp/slerp, additive = pose − reference,
  channel-group masks.
- Contract: pose = dict of channels; layers apply in order;
  `validate_pose` rejects bad values before blending.
- Adapter: outputs one pose dict per sample time for the scene
  layer to map onto objects/bones.
- Cost O(channels × layers). Tests: test_clip_engine (19).
- Failure: additive without reference; mask typos dropping
  channels. When not: single held-pose sequences skip layers.

### Character / IK / hand / facial
(`animation/character_motion.py`, `ik.py`, `hand_system.py`,
`facial.py`)
- Objective: weight, reach, grip, gaze, expression as pose
  sources feeding the clip engine.
- Math: COM/support polygon, foot lock + heel-toe roll,
  law-of-cosines two-bone IK with pole + joint limits, grip-
  driven finger curl, seeded gaze saccades, viseme channel blend.
- Contract: unreachable IK targets clamp, never NaN; prop fit
  reports penetration before a grip is trusted; visemes touch
  jaw/mouth channels only.
- Adapter: pose dicts; replacement-face and smooth modes share
  the facial channel contract; lip-sync JSON feeds viseme keys.
- Cost O(1)/sample. Tests: test_character_motion (28),
  test_ik_hand_facial (36).
- Failure: foot slide, pole flip, doll gaze. When not:
  background silhouettes skip hand IK.

### Stop motion (`animation/stop_motion.py`)
- Objective: exact held-pose schedule + deterministic boil.
- Math: pose index = floor(t × pose_fps); exact hold allocation;
  imperfection seeded (project, shot, pose), spatially correlated.
- Contract: 12/15/18 pose profiles; classic/refined/hybrid
  quality profiles; same seed → identical output forever.
- Adapter: CONSTANT keyframes in Blender; smooth mode is a
  separate profile (BEZIER), never a post-smoothing pass.
- Cost O(frames). Tests: test_stop_motion (16).
- Failure: uncorrelated boil = noise; dropped beat pose.
  When not: camera/water/light stay smooth inside the shot.

### Cloth / hair (`physics/cloth_profiles.py`, `hair_system.py`)
- Objective: baked secondary motion, random-access frames.
- Math: Verlet, fixed timestep + substeps, distance/bend/shear,
  damping, wind, pins, body + approx self-collision.
- Contract: deterministic bake; `frame_at(n)` is independent of
  sampling order; material profiles scarf/coat/dress/cape/
  ribbon/flag/felt.
- Adapter: baked positions written per frame; no Blender cloth
  sim needed at render time.
- Cost: bake O(frames × particles × constraints), sample O(1).
  Tests: test_cloth_hair (19).
- Failure: stretch, self-collision pop. When not: distant
  background cloth uses curve sway instead.

### Environment / weather / VFX
(`environment/layers.py`, `procedural.py`, `weather.py`,
`vfx/particles.py`)
- Objective: miniature depth + atmosphere from seeded data.
- Math: parallax/haze/DOF/occlusion per depth layer; seeded
  procedural props with art-direction params; 12 weather
  profiles with blending; emitters with rate/lifetime/
  turbulence/curves, 19 presets, layered waterfall.
- Contract: seed + art direction fully determine the scene;
  particles bake to cache for random-access render.
- Adapter: prop/particle data → Blender instances; haze/DOF
  factors feed lighting/camera layers.
- Cost O(props) generate, O(alive) per baked frame.
  Tests: test_environment_vfx (17).
- Failure: undirected scatter reads as noise; flat haze kills
  depth. When not: locked close-ups need one hero background.

### Lighting / camera / materials
(`blender/lighting_profiles2.py`, `cinematography/camera_rig.py`,
`rendering/material_families.py`)
- Objective: mood, lens, and surface as reusable data.
- Math: component-wise profile lerp over a timeline; seeded
  flicker/cascade/lightning/aurora functions of t; quaternion
  camera moves with lens/focus/DOF; families → Principled BSDF
  params + wet variant + light-response evaluation.
- Contract: 23 merged profiles (14 new + 9 Leap-era);
  `validate_profile` rejects incomplete data; bpy touched only
  in `apply_profile`.
- Adapter: `apply_profile(profile, scene, bpy_module)`;
  `CameraState` trajectory drives the scene camera.
- Cost O(1) sample; apply paid once per keyframe set.
  Tests: test_lighting_profiles2 (16), test_camera_materials (19).
- Failure: brightness-only profiles; clipped felt colour;
  fake god-ray geometry. When not: never hand-tune per frame —
  fix the profile.

### Scene / grade / encode (Blender + ffmpeg)
- Objective: assemble layers into frames, then a verified file.
- Contract: scene scripts (`leap_*`, `showcase_little_light.py`,
  Part 1) consume engine data; `blender/grade_post.py` grades in
  post (headless compositor crashes on this VM, probe-verified);
  ffmpeg mux + ffprobe checks stream duration/frames, not just
  container duration (the shorts freeze defect hid there).
- Cost: render dominates everything; CPU Cycles, no GPU.
- Failure: upscaled low-sample renders read soft full-size —
  phone-intended, stated per render. When not: proof scripts
  (`*_proof.py`) are history/regression only; new production
  work imports engine modules, never copies a proof.

### Validation (`animation/validation.py`)
- Objective: mechanical defect floor under every render.
- Contract: frame jumps, foot slide, ground penetration, loop
  continuity, held-frame consistency, brightness pops — each
  returns offending indices.
- Cost O(frames). Tests: test_animation_validation (7).
- Failure: mistaking a clean report for a visual verdict.
  When not: never optional for a render candidate.

## Cross-cutting invariants

1. Determinism: every stochastic element takes an explicit seed;
   same seed + same inputs → byte-identical schedules/bakes.
2. Import safety: no module deletes scene data, creates
   materials, or renders at import. Explicit build/apply only.
3. Random access: bakes and schedules sample any frame in any
   order with identical results (parallel/chunked rendering
   depends on this; Part 1 Burmese render already relies on it).
4. Honest labels: IMPLEMENTED / TESTED / VISUALLY VERIFIED /
   AUDIO VERIFIED / APPROVED / PUBLISHED / NOT TESTED / BLOCKED
   per `README.md`. A layer being TESTED says nothing about the
   shot being good; owner/GPTWeb judge at phone size.
5. Binaries local-only: renders, .blend files, evidence ZIPs
   stay out of GitHub (`docs/BINARY-INVENTORY-LOCAL.md`); code,
   docs, and records are the shared memory.
