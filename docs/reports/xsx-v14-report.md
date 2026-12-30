# XSX Studio Visual Quality Upgrade v14

One morning package. No deploy, publish, commit, merge, or Part 1 integration. No visual approval claimed; owner/GPTWeb verdict decides.

## Deliverables
- Demo: xsx-props-sound-demo-v14.mp4 (14s, 1080x1920, 30fps, AAC stereo, loudnorm measured -14.67 LUFS, TP -1.76)
- Before/after: xsx-v14-before-after.png (v5/v8/v13/v14, phone 390 columns)
- Character sheet: xsx-v14-character-sheet.png (full, face, hands, deformation)
- Evidence package: xsx-v14-evidence.zip

## What visibly changed
Face/head: narrow egg silhouette to squared stylised proportions; cheek/jaw/chin broader, eyes +24% and readable at phone size, brows lower/thicker/cohesive, nose narrower with defined planes, mouth narrower, hair 18 broad sculpted masses with no slivers, ears smaller/tucked, skin desaturated.
Hands/body: fingers shorter/thicker/touching, palm wider/thicker, thumb fuller, tendon/groove system cut, envelope fingers touch with no paper gaps; shoulders/chest broader, coat tailored longer with lapels/pockets/buttons, stance grounded, shoe sole grounded every walk phase.
Materials/rendering/scene: material-aware cinematic rig (skin/hair/cloth/paper/leather/eye), dim ambient, tighter key, shadow-side fill, cyan rim + warm edge, skin terminator warmth, hair/cloth sheen, paper highlight control; S-curve grade with real blacks, deeper fog depth separation, contact/projected shadow, closer camera, slower push-in, breathing hold, anticipation dip, micro drift.

## Visual acceptance
Judged full character, face closeups, hand closeups, v5/v8/v13/v14 side-by-side, phone 390, deformation/animation sheets, demo frames. Difference is immediately visible at phone size: darker cinematic depth, broader character, wider face/eyes, red scarf/skin accents, envelope fingers touching, feet grounded.

## Engineering
Changed: character/head3d.py, character/body3d.py, rendering/mesh_renderer.py, rendering/grade.py, scene/street3d.py, animation/props_sound_demo_v14.py, animation/v14_face_proof.py, animation/hands_v14_proof.py, animation/v14_package.py, tests/test_engine_v14_face.py, tests/test_hands_v14.py, tests/test_render_v14.py.
Tests: 41 relevant tests OK (v14 face/hands/render + body/IK/bob), compileall clean. Older v8-v13 micro-metric assertions superseded by design.
Checkpoint: checkpoints/xsx-studio-v14-source.tar.gz. V13 checkpoint preserved.

## Honest weaknesses
Face still stylised, not near-real; cheeks puffy front-on, fringe helmet-like, ear rings close zoom, blink lids shell-like. Fist knuckles domed, envelope fingers sausage-like closeup, shoulder caps pointy, coat hem side points. Hands read orange against paler face in demo, hat band brass tone, JAZZ sign behind head. Sound synthesized, not ear-verified.

## Next
Owner/GPTWeb verdict: is phone difference enough, biggest weakness, next focus anatomy/material/animation/scene, ready for Part 1 or keep demo-only.
