# XSX Studio Engine — Progress Report for GPT Review

Date: 24 December 2026 (Asia/Yangon)
From: Cold (Muse), for xshanex
Purpose: Critical engineering + visual review. Please be specific, not generic encouragement.

## Important context / mandate

This is NOT for one story only. xshanex's instruction: build a reusable
code-animation engine so Cold stays expert for future stories, characters
and episodes. Engine / character preset / scene-story layers must stay
separated. The detective is only the first preset and test case.
"Experiment. Study. Execute."

Constraints kept throughout:
- Python procedural drawing only. No AI-generated images or textures.
- Every character component constructed through code.
- `detective_v5.py` preserved untouched as stable reference (md5 unchanged).
- Part 1 final video untouched. No 3D intro generated (user cancelled auto-generation).
- Arcane / Spider-Verse are artistic references, not styles to copy.
- Each phase: inspect previous, build module, render visual test,
  inspect full-size + 390px phone width, fix weakest first.
  No phase marked complete on code alone.

## What was completed

### Pre-v6 rig iterations (rejected by xshanex, kept as history)
- Rig v1-v5 single-file detective tests: walk, envelope grip, pocket closeup.
- Verdicts: "very bad", "need a lot to do", "only show when good".
- Lesson: flat vector puppet rigs fail even with correct poses.

### XSX Studio v6 modular engine — Phases 1-6
Package: `xsx_studio/` (core / character / physics / rendering / animation)
Run: `cd xsx_studio && python3 main.py <command>` (see README)

Phase 1 Face reconstruction + 3 GPT-directed revision rounds (R1 geometry,
R2 eyes/anatomy, R3 painterly):
- Morph-target landmarks front / three-quarter / profile, smoothstep yaw.
- FACS-style expression controls, 8 presets, blink, gaze.
- Sculpted planes: forehead, brow shelf, socket, cheekbone, hollow, jaw.
- Long tapered face kept; jaw/cheekbones slightly strengthened, not square.
- Outputs: face-sheet-v6-r3.png, detective-face-hero-v6-r3.png

Phase 2 Anatomical hand/finger rig (`character/hands.py`):
- Palm mounds/hollow/creases, dorsal tendons/veins, wrist/forearm/cuff/sleeve.
- 4 fingers x 3 phalanges, knuckles, nails, opposed thumb, joint curl model
  with foreshortening. Poses: open, relaxed, grip envelope, fist, pointing,
  pocket insertion. Layer split around props.
- Outputs: hand-sheet-v6.png, detective-hand-hero-v6.png

Phase 3 Coat/scarf physics (`character/coat.py`, `scarf.py`,
`physics/verlet.py`, `cloth_solver.py`, `wind.py`, `collision.py`):
- Coat skirt 9x5 verlet grid pinned at belt; folds follow grid columns.
- Scarf tails verlet chains, wind gusts/turbulence, gravity, fringe,
  body collision. Tailoring: lapels, collar, belt, pockets, lining.
- Outputs: coat-scarf-sheet-v6.png, detective-coat-hero-v6.png

Phase 4 Painterly pipeline (`rendering/materials.py`, `painterly.py`,
`shadows.py`, `halftone.py`, `compositing.py`, `lighting.py`,
`core/layer_manager.py`, `camera.py`, `timeline.py`, `color_pipeline.py`):
- Material system skin/coat wool/scarf silk/paper/brass/hat felt.
- Zone-directed brush, lost-and-found edges, AO/contact shadows,
  halftone only in shadows, fog/bloom/wet reflection/foreground rain,
  split-tone grade. Render cost: coat hero 39.8s -> 7.3s, pixel-identical.
- Outputs: painterly-sheet-v6.png, detective-painterly-hero-v6.png

Phase 5 Walk cycle + envelope interaction (`character/body.py`,
`skeleton.py`, `animation/walk_cycle.py`, `head_motion.py`,
`hand_actions.py`, `envelope_action.py`):
- Proportion fixed to ~7.3 heads. Contact/down/passing/up gait,
  stance foot speed drives street scroll (no foot sliding), heel-to-toe roll,
  hip/shoulder counter-rotation, cloth simulated across frames.
- Envelope: grip, lift, regrip, slide into pocket, flap settle, withdraw, pat.
- Outputs: walk-sheet-v6.png, envelope-sheet-v6.png, detective-walk-v6.mp4
  (11.6s, 1080x1920, 30fps)

Phase 6 Full integration:
- Layered noir city: parallax, HOTEL/BAR/JAZZ neon, moving train,
  flying cars, searchlights, rain, wet reflections, camera push-in.
- 24s silent test film, no text intro/outro: walk holding envelope,
  stop + grief expression, pocket closeup, look up determined,
  walk away, hero hold.
- Outputs: detective-v6-hero.png, xsx-studio-v6-test-film.mp4
  (24.000s, 1080x1920, 30fps, 720 frames, H.264)

### Improvement rounds v6.1 - v6.9 (weakest-first, each re-rendered + inspected)
- v6.1 Renderer alpha root-cause fix (translucent shapes were punching
  alpha; red scarf tail had turned near-black), face/hair, scarf wrap
  crossing bands, sleeve separation, grip fingers, painterly edges.
- v6.2 Face profile planes/ear/side hair, scarf fold breakup,
  coat brush tapered dabs (scratch lines gone), grip hand. Full film.
- v6.3 Forehead/nose profile chain, cheek diagonal edge removed,
  hair chevron removed, neck join closed, thumb rebuilt.
- v6.4 Hair irregular locks/strands, ear seated in shadow, mouth taper
  + expression corners, finger crease rings removed, coat chest slab broken.
- v6.5 Open/pat hand night dorsal value + construction, coat front strip
  diagonal break, scarf crossing bands, ear target pattern reduced, nape.
- v6.6 Thumb thenar wedge + curved chain, coat panel occlusion,
  sleeve tapered chain, portrait scarf softness, ear helix, hair value.
- v6.7 Scarf wrap raised under chin (long neck gone), hair locks,
  sleeve slimmer/darker/gap wedge, pat thumb angled (not fifth digit).
- v6.8 Scarf wrap-over flap, hair lock masses, sleeve bunching,
  pat angular palm/segmented fingers, coat front panel darkened.
- v6.9 Pose/geometry round: carry elbow thrown back + wrist forward
  (arm bend reads in silhouette), portrait scarf bowtie silhouette deleted
  for one diagonal wrap, hair value bands, pat heel planes, coat shadow mass.
- Latest: detective-v6-9-hero.png, face-closeup-v6-9.png,
  xsx-studio-v6-9-test-film.mp4 (24s), xsx-studio-v6-9.zip (code+README+hero+face)

## Honest current state / weaknesses

- Still graphic/vector noir. Not painterly hand-drawn, not Arcane-level.
- Head is 2D landmark morph: yaw only, pitch is sprite rotation,
  no roll, no lip-sync visemes. Profile-only body rig; no front walk.
- Scarf wrap is shaped geometry, not simulated wrap cloth; can still
  hint cushion/bow at closeup. Hair can read dark mass / helmet-leaning.
- Fingers are simple tapered forms in closeup; pat palm stylised.
- Coat front still lighter than back third; near sleeve column-leaning
  in some carry frames; city/train motifs repeat.
- Diminishing returns clearly reached in v6.2-v6.9: eight rounds polishing
  the same technique (2D morph + capsule limbs + polygon planes).
  v6.9 wins came from pose/geometry, not surface detail.

## What we are doing now (in progress)

xshanex chose the next step-change: **True 3D head** (over front walk and
painterly stroke-field renderer).

Phase 7 in progress:
- Procedural 3D head mesh in code (skull/face topology: forehead, brow,
  sockets, cheekbones, nose, lips/mouth, jaw/chin, ears, neck).
- Software renderer: perspective projection, backface culling, z-buffer/
  painter, flat+Gouraud shading, amber key / cyan rim / blue ambient.
- True yaw/pitch/roll rotation, expression morphs, blink, eyeballs/eyelids.
- Lip-sync visemes A/E/I/O/U/MBP/closed with jaw/lip morphs.
- Fedora + hair attached to head transform.
- Character-parameterised (proportions, jaw/cheek/nose/lips/eyes,
  skin/hair colours); detective is one preset, core has no story lock-in.
- Proof first, not full-film integration: head sheet (angles, pitch/roll,
  expressions, visemes), hero portrait, turntable + speaking video.
- Then honest comparison vs v6.9 2D face: what 3D gains, what looks worse.

After that, candidate phases: front/three-quarter walk, painterly
stroke-field renderer, character builder + wardrobe presets, scene kit,
episode script/timeline format with dialogue + lip-sync.

## Questions for GPT

1. Review attached v6.9 hero, face closeup and test film. What are the
   3 biggest remaining visual weaknesses, in priority order?
2. Is True 3D head the right next phase, or would front walk /
   stroke-field renderer give a bigger step change for a reusable engine?
3. For the 3D head: what mesh topology, morph/viseme set, shading model
   and acceptance criteria would you require before integrating it
   into the full character/film?
4. How should the engine be structured so new characters/stories are
   presets + scripts, not rewrites? What is missing from the current
   core/character/physics/rendering/animation split?
5. What should the Phase 7 proof render contain so you can pass/fail it
   on visual inspection alone?

Please be specific and critical. Generic encouragement does not help.
We want a convincing, coherent, reusable character animation engine,
not more detail or texture for its own sake.
