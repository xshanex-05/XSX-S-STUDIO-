# Stop-Motion Techniques

The house movement language: 12 unique poses/s held on twos at
24fps delivery, handmade boil, replacement faces, felt cloth.
Code: `animation/stop_motion.py` (524 lines). Showcase:
`blender/showcase_little_light.py` (same Leap scene, stop vs
smooth). Central reference: `ANIMATION-ENGINEERING-PLAYBOOK.md`.

Status: IMPLEMENTED + TESTED (16 unit tests). Showcase renders
author-inspected at phone size; no editorial approval. Nothing
APPROVED or PUBLISHED; Production Ready NOT claimed.

## 1. Pose schedule (on twos / on ones)

- Objective: every acting pose lands on an exact output frame;
  no pose dropped, duplicated, or smeared by interpolation.
- Math: pose index at time t is `floor(t × pose_fps)`;
  `frame_schedule(duration, profile, output_fps=24)` expands
  poses to output frames; `allocate_holds(pose_count,
  total_frames)` distributes frames as evenly as possible with
  the remainder assigned deterministically, so holds differ by
  at most one frame and the total is exact.
- Contract: profiles 12/15/18 poses/s (`profile_for_fps`,
  `hold_profile`); schedule length always equals
  round(duration × output_fps); pose order preserved.
- Code: `StopMotionProfile`, `pose_index_at_time`,
  `quantize_time`, `FrameMapping`, `pose_frame_ranges`,
  `StopMotionSampler`.
- Adapter: Blender keyframes with CONSTANT interpolation at
  pose frames. BEZIER belongs to the separate smooth profile;
  never blend the two in one action.
- Scene use: Little Light stop render — 96 poses at 12fps →
  192 frames on twos, 8.000s 720×1280 verified.
- Cost: O(output frames) to build, O(1) to sample.
- Tests: `tests/test_stop_motion.py` — schedule exactness, hold
  allocation totals, profile mapping.
- Failure modes: allocating holds by rounding each pose
  independently drifts the total and drops the final beat;
  sampling pose time with smooth easing reintroduces smear.
- When: all handmade character action. When not: camera moves,
  water, light flicker, and particles stay smooth even inside a
  stop-motion shot — held camera + held puppet reads as a frozen
  video, not as stop motion. Hybrid quality profile (§3) encodes
  exactly this split.

## 2. Imperfection boil

- Objective: the handmade wobble — puppet and set never sit
  perfectly still between poses — without video-noise jitter.
- Math: per-pose offsets in position/rotation/scale/exposure/
  timing, seeded by (project, shot, pose); spatial correlation
  (correlation length 2.5–3.5 poses by profile) so neighbouring
  poses and body groups wobble together; group scales weight
  face < upper < secondary (hands/cloth boil most, face least).
- Contract: deterministic — same seed triple, same boil,
  forever, on any machine; amplitude bounded by the quality
  profile; zero seed change = zero surprise between renders.
- Code: `Imperfection`, `ImperfectionEngine`,
  `apply_imperfection(pose, imperfection)`.
- Adapter: applied to pose dicts before keyframing; exposure
  component feeds the lighting timeline, not a post flicker.
- Scene use: Leap 1–3 puppet/set boil; felt pines and banners
  get the secondary group scale.
- Cost: O(poses × groups).
- Tests: determinism (same seed → identical), amplitude bounds,
  group ordering (face quieter than secondary).
- Failure modes: uncorrelated per-frame random = compression
  noise look; boil on the face at full amplitude destroys
  expression readability at phone size; re-seeding per render
  makes A/B comparisons meaningless.
- When: every held-pose shot. When not: smooth-profile renders
  (boil there reads as a tracking error), and dialogue close-ups
  at classic amplitude — drop to refined/hybrid face scale.

## 3. Quality profiles: classic / refined / hybrid

- Objective: separate pose rate, imperfection amplitude, and
  camera behaviour so "more handmade" is a named choice.
- Math (amplitudes: position / rotation° / scale / exposure /
  timing / correlation):
  classic 0.012 / 0.9 / 0.008 / 0.035 / 0.006 / 2.5;
  refined 0.004 / 0.3 / 0.003 / 0.012 / 0.002 / 3.5;
  hybrid 0.006 / 0.45 / 0.004 / 0.018 / 0.003 / 3.0, with
  secondary group scale 1.8 and face 0.35 (quiet face, lively
  cloth/hands, smooth camera).
- Contract: `quality_profile(name)` returns the full parameter
  set; unknown names are rejected, not defaulted silently.
- Code: `QualityProfile`, `quality_profile`.
- Adapter: profile chosen per shot in the scene script; the
  schedule (§1) and boil (§2) both read from it.
- Scene use: classic for Leap-style dioramas, refined for
  dialogue, hybrid when the camera must glide.
- Cost: O(1). Tests: profile values pinned, group-scale
  ordering asserted.
- Failure modes: mixing classic boil with a smooth dolly at
  full amplitude — the set swims against the camera.
- When: pick per shot, record the choice in the shot notes.
  When not: do not invent a fourth profile inline in a scene;
  add it here and in code together, with tests.

## 4. Replacement faces and held secondary motion

- Objective: expression changes that snap like swapped puppet
  heads, and cloth/hair that holds with the pose.
- Math: facial channels quantize to the pose schedule
  (`sample_track` replacement mode in `animation/facial.py`);
  cloth/hair bakes sample at pose times, not output frames, in
  held mode (`physics/cloth_profiles.py`, `hair_system.py`).
- Contract: face, body, and secondary motion share one pose
  clock; a held frame is bit-identical across its hold
  (`held_frame_consistency` in `animation/validation.py`).
- Adapter: replacement face meshes/materials swapped at pose
  frames; felt cloth chains keyed CONSTANT like the body.
- Scene use: Leap 2 replacement faces, spring cloth chains;
  Seed Keeper hair locks.
- Cost: same bake, fewer samples. Tests: held-frame consistency,
  facial replacement sampling (`test_ik_hand_facial.py`).
- Failure modes: smooth facial blend inside a held shot reads
  as morphing, not puppetry; cloth continuing to simulate
  through a hold breaks the illusion instantly.
- When: handmade dialogue and hero garments. When not: viseme
  lip-sync at 12 poses/s can miss fast closures (MBP) — check
  closures land on poses, or raise that shot to 15/18.

## 5. Stop vs smooth as a deliberate A/B

- Objective: prove movement language is a profile switch, not a
  scene rebuild.
- Math/contract: identical scene, cast, lighting arc; only
  interpolation (CONSTANT on twos vs BEZIER 24fps) and boil
  differ. Both renders 192 frames / 8.000s / 720×1280 verified.
- Code: `blender/showcase_little_light.py` (`set_interpolation`,
  `key_lighting_arc`, `main(mode)`); binaries local-only under
  `output/showcase/`.
- Scene use: owner/GPTWeb comparison at phone size before the
  next story locks its profile.
- Cost: two renders; CPU Cycles, low samples upscaled — soft
  full-size, stated honestly, phone-intended.
- Failure modes: judging the A/B from stills (the difference is
  motion); changing lighting between modes and crediting the
  wrong variable.
- When: locking a new story's movement language. When not:
  never smooth the handmade feel away by default — smooth is a
  separate, named choice.
