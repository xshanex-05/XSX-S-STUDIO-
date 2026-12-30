# XSX Studio Multi-Story Production Engine — Report

Owner: xshanex. Architecture/review: GPTWeb. Implementation: MuseCold.
Status: development/evidence milestone. No deploy, publish, commit,
merge or Part 1 integration. Jazz v13-v16 checkpoints and demo preserved.
No visual approval claimed; owner/GPTWeb verdict decides.

## What was built

The engine was already parametric at character level (CharacterParams /
WardrobeParams / FaceState, detective = preset #1) with a true z-buffer
renderer, but lighting, grade, camera, timeline, props, environments and
audio were hardcoded inside one Jazz demo script. This milestone adds a
reusable production layer and proves it with two different stories.

### Reused unchanged (existing engine)
- character/head3d.py — parametric head, expressions, visemes, gaze, blink
- character/body3d.py — body, FK arms, walk gait, hands, wardrobe
  (two small no-coat fixes: slim neckline rings + neck behind chin plane;
  coat/detective path byte-unchanged in behaviour)
- rendering/mesh_renderer.py — depth-buffer rasteriser, materials
  (one additive change: LightRig parameter; rig=None is the legacy
  Jazz rig, verified identical by test)
- rendering/grade.py split_tone / neon_bloom / contact shadows
- animation/head_motion.py blink/breath

### New reusable systems (production/)
- kit.py (430 lines) — mesh primitives (box/quad/ellipsoid/tube/disc/
  grid/wall planes), keyframe Tracks (smootherstep, no joint popping),
  Shot camera (orbit yaw/pitch + pan/zoom/dolly over continuous action),
  face/pose track evaluation, hand anchoring (props parent to the palm
  centroid every frame, so contact is by construction), prop paths with
  arc blends (pick-up / place / hand-to-hand transfer), gradient
  backdrops, warm/golden grades, fades.
- cast.py — four new characters as data only: Mina (young visitor),
  Old Tam (grey-haired clockmaker, stoop, apron), Nila (kite flyer),
  Arun (cap, kite helper). Different proportions, skin, hair, wardrobe,
  scale; zero new character code.
- sets.py (~915 lines) — workshop interior (bench, wall clocks with
  moving hands, pendulum, window light shaft + dust, shelves, lamp),
  rooftop (parapet, water tank, bulb string, skyline, birds), pocket
  watch (opening lid, stepping second hand, chain), kite (fluttering
  fabric grid, tail bows), string with sag, spool.
- score.py (~481 lines) — synthesized stereo scores per story: workshop
  clock ticks, bell, footsteps, winding ratchet, the returning tick,
  warm pad; rooftop wind gusts, flutter, running steps, string twang,
  hopeful pad/plucks. Deterministic, peak -3 dBFS pre-loudnorm.
- stories.py — story configuration + frame state for both stories.
  A story is cast + shots + pose/face/position tracks + prop paths.
- render.py — generic renderer: any StoryConfig -> 1080x1920 30fps
  H.264 + AAC, loudnorm to -14 LUFS / TP <= -1.5 verified on the
  delivered file, ffprobe + audio metrics JSON.
- evidence.py / package.py — contact/storyboard sheets, 390px phone
  sheets, frame strips, character/environment sheets, checkpoint, zip.
- tests/test_production_engine.py — 35 tests (tracks, shots, camera,
  face/pose, hand anchor sign, cast distinctness, primitives,
  LightRig default = legacy render byte-identical, grades).

### How shared is it, honestly
Both stories run the identical pipeline: actor() assembly, Track/Shot
evaluation, hand-anchored prop paths, LightRig shading, grade, mux.
Story-specific code is only tracks/shots/beat logic in stories.py
(~240 lines each) plus set/prop builders and score events. No demo
script was copied; the Jazz demo is not imported. Adding a third story
needs: cast entries (data), a set function, prop builders if new, a
score function, and a StoryConfig with tracks. It does not need
renderer, character or pipeline changes.

## The two stories

### Story B — The Last Tick (36s, 7 shots)
Warm clockmaker workshop, morning. Mina enters (bell), places a broken
pocket watch on the bench; Old Tam picks it up, opens the lid, examines
it, repairs and winds it at the bench; the tick returns; he hands it
back across the bench; Mina holds it up, listening, smiling. Camera:
wide, entrance two-shot, bench placement, examination close-up, hands/
repair, handover, reaction pull-back.

### Story C — Wind Above the City (36s, 6 shots)
Rooftop at golden hour. Nila prepares the kite, Arun holds the spool;
first launch struggles and dips; they run together across the roof;
the kite catches the wind and climbs; Arun hands the spool to Nila;
wide golden ending with kite high, birds, bulb string, skyline.

## Verification
- Production tests: 35 OK. Renderer path regression: OK.
- Story B MP4: 36.000s, 1080x1920, 30fps H.264, AAC 48kHz stereo,
  56,722,923 bytes, delivered -13.99 LUFS / TP -3.70 dBTP.
- Story C MP4: 36.000s, 1080x1920, 30fps H.264, AAC 48kHz stereo,
  47,970,964 bytes, delivered -14.00 LUFS / TP -3.37 dBTP.
  (ffmpeg loudnorm analysis on delivered files; *-ffprobe.json and
  *-audio-metrics.json beside the videos.)
- Visual QC at full size and 390px from storyboard/phone sheets and
  strips (handover, examine, kite-catch, run).
- Prop continuity: watch/spool positions are continuous prop_path
  blends between hand anchors and bench points; no alpha fades, no
  one-frame appearance. String endpoints are the spool and kite
  positions every frame.

## Honest weaknesses
- Faces/hair remain stylised; female hair reads short (hair system has
  volume, not length). Expressions read at phone size but are simple.
- Arms are FK tracks, not IK: hands meet props because props parent to
  palms, but elbow/shoulder posing is authored, occasionally stiff.
- Walk/run foot planting is approximate (authored phase/position),
  not the compensated gait of the Jazz demo; some skate is possible.
- Camera orbit rotates the world; lighting is view-space, so the key
  does not track the orbit like a real sun/lamp would.
- No dialogue/lip-sync in these stories (viseme rig exists, unused).
- Sound is synthesized and measured, not ear-verified.
- Render cost ~2.8 CPU-seconds/frame at 1080x1920 (character assembly
  dominates); two-character stories are slow to iterate.

## What still blocks faster future stories
1. No IK reach solver in the production layer (FK + prop parenting
   works, but authoring reaches is trial-and-error).
2. No hair length/styles, no glasses/accessories attached to head.
3. No dialogue track format in StoryConfig yet (visemes exist).
4. Character assembly cost; a mesh cache/LOD by shot size would help.
5. Sets are code-built per location (no asset library/editor).

## Files
Videos, posters, sheets, strips, metrics: output/final/production/
Checkpoint: checkpoints/xsx-studio-multistory-source.tar.gz
Evidence zip: output/final/production/xsx-multistory-evidence.zip
