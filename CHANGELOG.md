# XSX Studio Changelog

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
