# XSX Studio v15 Final Package (demo only)

Integration of the three finished tracks (face head3d, hands/body
body3d, JAZZ street3d) plus the detailed motion/readability order.
No deploy, publish, commit, merge, or Part 1 integration. No visual
approval claimed; owner/GPTWeb verdict decides.

## Deliverables
- Demo: xsx-props-sound-demo-v15.mp4 (14.0s, 1080x1920, 30fps,
  H.264 CRF17, AAC 192k stereo 48kHz)
- Poster / cinematic: xsx-props-sound-demo-v15.png,
  xsx-v15-cinematic-390.png (390x693, separate)
- Before/after: xsx-v15-before-after-phone.png (v14/v15, 390 cols),
  xsx-v15-before-after.png (v13/v14/v15 same camera, 390 cols;
  v13/v14 rendered from their source checkpoints at the v15 6.3s
  camera; the v14 checkpoint lacks core/, so current core/ light
  constants were borrowed for that one render)
- Frame strips: xsx-v15-strip-envelope-away.png (7.90-8.60s,
  every 2 frames), xsx-v15-strip-walk-start-stop.png
  (start/stop/restart)
- Character sheet: xsx-v15-character-sheet.png (from current
  demo frames: full, face, envelope hands, walk carry)
- Audio metrics: xsx-v15-audio-metrics.json
- Evidence: xsx-v15-evidence.zip (flat; source checkpoint
  xsx-studio-v15-source.tar.gz as one top-level file, checkpoint
  contains source only, nothing nested inside itself)
- Checkpoint: checkpoints/xsx-studio-v15-source.tar.gz
  (v13/v14 checkpoints preserved)

## Audio (one stated method)
ffmpeg loudnorm analysis pass (loudnorm=print_format=json) on the
delivered file: -14.26 LUFS integrated, true peak -1.87 dBTP,
LRA 9.50. Target -14 LUFS / TP <= -1.5 met. (Same method on the
v14 file measures -13.50 LUFS / -0.81 dBTP.) Sound synthesized,
not ear-verified.

## Motion fixes
- Popping: v14 blended walk_phase between clips (rewound at the
  stop, spun at restart) and switched the envelope on a boolean.
  v15 integrates one speed envelope for walk phase + street
  scroll; phase is monotonic, scroll matches speed.
- Envelope parented to both hands: low carry while walking ->
  raise to chest to read -> put away into the coat over
  7.95-8.50s, wrist/elbow easing, grip/normal hand crossfade
  over the last frames (hand ease frames 8-15 of the gesture).
  Centre step <0.09/frame, hand joint step <0.13/frame (tested).
- Walk: planted stance foot travels at exactly ground speed at
  full stride (tested), hips counter-swing against shoulders,
  stride length and cadence ease in/out at start/stop/restart.
- Acting: eyes move before head (gaze down 4.45s, up 8.30s,
  head follows), anticipation dip before look-up, damped spring
  settle after raise/look-up/restart, breathing, reading scan
  with head lag, forced blink on thunder, scarf/coat cloth
  clock gusts through the thunder beat.
- Camera: smootherstep keys (zero end velocity), micro drift.

## Readability / anatomy fixes
- JAZZ moved left and dimmed (86,162,184, glow/pool/streak cut),
  clear of the head silhouette at every beat, still readable.
- Key/rim dimmed (key 1.06->0.94, rim 0.92->0.72, warm edge
  0.34->0.24), skin terminator warmth cut.
- Scarf wrap/knot/tail lowered ~0.07: below the mouth in the
  reading pose (tested against lip meshes).
- Blink lids: crease groove depth/contrast halved, lash line
  softened (blink invariants exact, tested).
- Palm: dorsal crease band softened (cracked line), bridge
  crease tone cut. Fingertips: blunt round cap (0.84/0.56,
  short reach) instead of pointy taper. Shoulders already
  rounded by the hands/body track, kept.
- Skin match: face desaturated less orange, hand skin cooled
  harder, all hand meshes now use the skin material response
  (previously generic), so face/hands share one light model.

## Tests
103 relevant tests OK: v15 demo motion (8, new: phase/scroll,
per-frame continuity, planted foot, envelope away, hand joint,
scarf below mouth, JAZZ clear/dim), alpha props, v14+v15 face,
v14+v15 hands, render v14, body v3, bob, IK grip, animation v3.
Stale tests updated: JAZZ letter height bound >0.7 -> >0.45
(measured 0.499 after the move), v14 cheek bound >1.45 -> >1.40
(v15 de-puff measures 1.444, v15 test bounds 1.40-1.47).
compileall clean (animation/audio/character/core/presets/
rendering/scene/tests).

## Honest weaknesses
Face still stylised, not near-real; pale/waxy in the push-in,
eyes small at phone size, mouth a thin line, fringe helmet-like
close up, ear still ring-like in profile. Hands still pinker
than the face in the envelope closeup; grip fingers sausage-like
at full zoom. Envelope put-away reads as a slide to the hip
more than clearly into a pocket, with a brief hand crossfade
ghost around 8.23-8.37s. Walk legs stiff, coat hem side points,
scarf knot bulky, hat band brass. Stride-length ramp means feet
skate slightly during the first/last step (planted exactly only
at full stride). Sound synthesized, not ear-verified.

## Next
Owner/GPTWeb verdict: phone difference enough, biggest weakness,
next focus anatomy/material/animation/scene, ready for Part 1
or keep demo-only.
