# XSX Studio — GPTWeb Handoff (Stages A-G, 2026-12-24)

One package: xsx-studio-gptweb-handoff.zip (source + docs + proof
PNGs). MP4s delivered separately (listed below, not in zip).
Visual approval is NOT claimed; reviewer verdict requested.

## What this is
Reusable procedural Python animation engine (no AI images/textures).
Detective is a preset, not hard-coded story logic. Layers:
- core/ cli dispatch (main.py is legacy v6, do not grow it)
- character/head3d.py — parameterised 3D head, FaceState,
  expressions, visemes, lid/lip patch topology
- character/body3d.py — full body, BodyPose contract, head seating
- presets/detective.py — detective + alt-girl data-only presets
- animation/clips.py — reusable clips (idle/walk/wave/point/
  hold-envelope/dialogue) emitting BodyPose+FaceState
- animation/head3d_motion.py, head3d_proof.py — v7 proof/timeline
- animation/stage_proof.py — Stage A-G proofs + demo renderer
- rendering/mesh_renderer.py — perspective, backface culling,
  smooth normals, clay/normals/painterly, wireframe, true
  per-pixel z-buffer (C rasterizer _zbuffer.c + numpy fallback)
- scene/noir.py (2D backdrop kit), scene/street3d.py (3D street)
- story/episode.py — Episode + SceneConfig data (DEMO config)
- physics/, rig/ — v6 verlet cloth + face rig contract

## Version history
v5 stable 2D reference (detective_v5.py, untouched) -> v6 phases
1-6 + v6.1-v6.9 polish (2D landmark morph; diminishing returns) ->
v7 true 3D head (TECHNICAL PASS, VISUAL REVISION REQUIRED) ->
v7.1 Stage A refinement + Stages B-G in this run. Historical
v6.9/v7 outputs preserved, md5-verified untouched after this run.

## Stage results (honest)
A head refinement DONE as checkpoint: spherical lid patches (blink
clean, no iris), seated eyeball, deeper socket; nose bridge/tip/
alar/nostril/columella; lip tube geometry, O/U round ring vs E/I
wide, MBP pressed, moustache shadow removed; topology = 150
density-warped rows (v7 was 92+46=138 sampled rows — docs fixed)
x 120 front-warped columns + local lid/lip patches; wider/shorter
proportions. Weak: profile nose still slightly triangular, lips
sausage-like in extreme close-up, clay eyes pale ovals, ear disc,
hair cap, torus scarf in bust.
B head integration DONE: neck pivot seating, one torso/scarf owner.
Weak: neck skin patch under chin front view.
C full character PARTIAL: coat/FK limbs/fingered hands/walk phases,
front/3-4/profile/back. Weak: mannequin, ~5.5-head proportions,
square shoulders, no foot IK, cloth is lag/sway approximation.
D second character DONE (proof): alt-girl, same code/clips.
E clips DONE (library): 6 clips, prop anchor. Weak: FK only,
envelope not finger-gripped, no audio lip-sync.
F scene PARTIAL: 3D street, multi-character, SceneConfig, camera
focals. Weak: sign boards are colour bars not letters, no rain/
fog/dynamic light in 3D.
G demo DONE as demo: 12s silent original animation + poster.
Not a story film, labels burned in, Part 1 untouched.

## Proofs in zip (output/final/)
head3d-wireframe-v7-1.png, head3d-clay-v7-1.png,
head3d-eye-closeup-v7-1.png, head3d-nose-closeup-v7-1.png,
head3d-mouth-closeup-v7-1.png, head3d-expressions-v7-1.png
(v7 crop vs v7.1), head3d-visemes-v7-1.png (v7 vs v7.1),
detective-head3d-hero-v7-1.png, character-sheet-stage-c.png,
second-character-stage-d.png, clips-sheet-stage-e.png,
scene-sheet-stage-f.png, demo-poster-stage-g.png

## Videos (separate MP4s, ffprobe-verified, H.264 silent)
- head3d-turntable-v7-1.mp4 1080x1920 30fps 240f 8.000s
- head3d-speaking-v7-1.mp4 1080x1350 30fps 195f 6.500s
- xsx-studio-demo-stage-g.mp4 1080x1920 30fps 360f 12.000s

## Technical / performance
Head mesh 18,000 verts / 35,760 tris; head assembly 59,912 tris;
full character 59,692 tris / 56 meshes. Head build 0.55s uncached,
full character 0.05s cached. Stage A-G full render ~4 min wall.
compileall clean. Inspected full-size + 390px contact sheet +
extracted video frames.

## Reproduce (from xsx_studio/)
python3 main.py v71     # all Stage A-G sheets + 3 videos
python3 main.py demo    # demo poster + film only
python3 main.py v7proof # historical v7 proofs (overwrites v7
                        # outputs with current geometry; avoid
                        # unless re-baselining is intended)

## Engineering questions for GPTWeb
1. Lid/lip patch topology vs full retopology (edge loops around
   eye/mouth in one manifold): is patch approach acceptable for
   production close-ups, or is manifold retopo required?
2. Body: FK + procedural volumes vs skeleton/skinning with
   authored weights — which scales better in pure Python here?
3. Renderer: keep software z-buffer + vertex colour, or move to
   per-pixel shading (normal interpolation) for painterly field?
4. Foot IK / ground lock minimal design for walk clips?
5. Audio-driven viseme timing format for Burmese narration?
6. Scene text: geometry lettering vs 2D backdrop compositing
   for neon signs in 3D shots?

## Roadmap
Reviewer verdict on v7.1 -> body anatomy pass -> painterly
stroke-field over mesh -> ear/hair/scarf sculpt -> audio dialogue
+ shot-list config -> Part 1 rebuild decision with owner.

## Cycle 2 update (v7.2, same package refreshed)
Body anatomy pass, stroke-field shading, readable-neon street.
See DEVELOPMENT_LOG.md Cycle 2 + CHANGELOG.md for detail.
New proofs in zip: character-sheet-v7-2.png, hand-sheet-v7-2.png,
stroke-field-sheet-v7-2.png, detective-stroke-hero-v7-2.png,
scene-sheet-v7-2.png. New video separate MP4:
detective-walk-v7-2.mp4 1080x1920 30fps 145f 4.833s (ground-lock
profile walk, camera at ground_speed 1.50 u/s).
Reproduce: python3 main.py v72 (~1m50s). Questions 2/3/4/6 above
partially answered in code (IK feet, geometry lettering,
stroke-field over vertex colour); remaining: object-space stroke
anchoring vs per-pixel shading, envelope finger grip, head
sculpt (lips/eyes/nose/hair), audio viseme timing. Visual
approval still NOT claimed; Part 1 integration still held.
