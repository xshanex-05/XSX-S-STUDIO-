# XSX Studio v6 — Character Animation & Painterly Rendering Engine

Procedural Python only. No AI images, no textures: geometry, shading,
lighting and brushwork are all computed in code. Arcane / Spider-Verse are
quality references, not sources to copy.

`detective_v5.py` (one level up) is preserved untouched. This package is
the v6 rebuild, phase by phase. Visual quality over complexity: a phase
ships only when its rendered test looks right, not when its code exists.

## Phase 1: face reconstruction + facial rig

Run:

```
cd xsx_studio
python3 main.py        # latest revision round (r3)
python3 main.py r3     # explicit suffix; r1/r2 files are preserved
                       # historical renders, not re-renderable from
                       # current code (suffix only labels the output)
```

Outputs (original v6 files are preserved; each revision round is suffixed
so rounds stay comparable):

- `output/final/face-sheet-v6.png` / `detective-face-hero-v6.png` — original
  Phase 1 render (GPT review: REVISION REQUIRED)
- `output/final/face-sheet-v6-r1.png` / `detective-face-hero-v6-r1.png` —
  Round 1: head geometry (23-point outline, forehead curve, cheekbones
  widest, jaw angle, curved profile chain, nose projection)
- `output/final/face-sheet-v6-r2.png` / `detective-face-hero-v6-r2.png` —
  Round 2: eyes/anatomy (eyeball volume, lid margin, far-eye compression,
  socket depth, ear tragus/cast shadow, nostril commas, mouth alignment)
- `output/final/face-sheet-v6-r3.png` / `detective-face-hero-v6-r3.png` —
  Round 3: painterly rendering (zone-directed short strokes, material
  glazes, ambient occlusion, selective rim/highlights, soft plane edges)

Each sheet is 12 cells: front / three-quarter / profile / yaw 0.80, plus
angry, grief, surprised, smile, shout, tired. Phase 1 is NOT approved yet
(GPT: revision required, r1-r3 done, verdict pending) — Phase 2 started
anyway on the owner's do-not-stop order.

## Phase 2: anatomical hand / finger rig

Run:

```
cd xsx_studio
python3 main.py hand   # hand sheet + hero only
python3 main.py        # face r3 + hand (all current outputs)
```

Outputs:

- `output/final/hand-sheet-v6.png` — 6 cells: open palm, relaxed back,
  grip envelope, fist, pointing, pocket insertion
- `output/final/detective-hand-hero-v6.png` — 1080x1350, hand gripping
  the sealed envelope over its top edge

`character/hands.py` — normalised hand space (palm length 1.0, width
~0.85, middle finger 0.90). Four fingers x three phalanges (45/32/23)
with knuckle bumps, joint creases and nails (plate, cuticle, lunula,
gloss); opposed thumb with metacarpal buried in the thenar mound.
Curl is a joint model: segments foreshorten by cos(cumulative curl) and
widen as they turn toward the viewer, so a grip hooks over an envelope
edge and a fist folds its fronts over the palm. Palm view has thenar /
hypothenar mounds, central hollow and crease lines; dorsal view has
metacarpal ridges, extensor tendons, knuckle dimples and faint veins.
Pose presets: open, relaxed, grip_envelope, fist, pointing, pocket —
all joint angles, spread, thumb opposition and palm cup are controls.
`draw_hand(..., layer="behind"/"front")` splits the hand around a prop.
Envelope and coat-pocket props are procedural too. Same amber key /
cyan rim lighting and skin palette as the face rig.

Requires Python 3 + Pillow + numpy.

## Phase 3: coat / scarf physics

Run:

```
cd xsx_studio
python3 main.py coat   # coat/scarf sheet + hero only
python3 main.py        # face r3 + hand + coat (all current outputs)
```

Outputs:

- `output/final/coat-scarf-sheet-v6.png` — 6 cells: still air, wind
  from left, wind from right, walk sway A/B, pocket/hand closeup.
  Every cell is a fresh 2.6 s cloth simulation, not a posed drawing.
- `output/final/detective-coat-hero-v6.png` — 1080x1600 upper-body
  hero: head + coat + scarf + envelope grip integrated (upper body
  because face-rig head proportions read bobblehead at full-body scale;
  the sheet cells show legs and walk sway).

Modules (all real, all used):

- `physics/verlet.py` — points with implicit velocity, distance and
  bend constraints, chain/grid builders. Bend rest length must stay
  near-straight (0.96): a shorter rest folds every joint and the scarf
  zigzags like a chevron ribbon.
- `physics/wind.py` — steady flow + travelling-wave gusts +
  turbulence, deterministic per seed.
- `physics/collision.py` — ellipse/capsule/floor colliders plus
  body-specific sets. Scarf tails collide with neck/shoulders/arms
  only (the chest is BEHIND a front-worn tail; a torso ellipse shoves
  it to the silhouette). Coat skirt collides with swinging thighs only
  while walking (static thigh capsules act as rails that lock the grid
  columns and kill wind sway).
- `physics/cloth_solver.py` — fixed-step gravity + wind (per-point
  exposure, mass-scaled) + constraint iterations + collision; anchors
  move via callback so walk sway/bob enter as real cloth lag.
- `character/scarf.py` — two asymmetric wrap bands + knot (not the
  Phase 1 bowl), front tail chain with drape bias, fringe and fold
  creases following the simulated centreline, shorter back tail.
  Per-segment shading from cloth surface facing.
- `character/coat.py` — skirt is a 9x5 verlet grid pinned at the belt
  (shear stiffness must stay weak, 0.02: stiff diagonals make a rigid
  truss and wind cannot move the hem). Fold curves are the grid
  columns; column shading follows grid bend. Tailored torso: waist
  suppression, lapels, collar, storm flap, epaulettes, double-breasted
  buttons, belt with buckle/loops/hanging end, pocket flaps with
  stitching, front opening with one-sided lining glimpse. Sleeves with
  elbow creases and cuffs; left hand into the pocket (flap covers
  fingertips), right hand gripping the envelope with the elbow dropped
  so the fingers-up grip connects. `draw_character()` integrates
  head (`torso=False`) + coat + scarf + hands in painter's order.
- `character/head.py` gained `torso=False` (neck only; coat/scarf own
  the torso dressing). Default preserves Phase 1 output exactly.
- `character/hands.py` gained `forearm=False` (coat sleeve is the
  forearm). Default preserves Phase 2 output exactly.

Honest limits (Phase 3): cloth is 2D centreline/grid, no self-collision
or cloth thickness; scarf wrap/knot are shaped geometry, only the tails
simulate; coat torso above the belt is tailored shapes, not cloth;
walk is sway/bob/leg-swing posing into a target phase, not a full gait
cycle (Phase 5); head/body proportion is still face-rig scale, so the
hero is upper-body. Render is slow (~40 s hero, ~90 s sheet) because
painterly brush layers are full-canvas masked passes.

## How the face works

- `character/face_rig.py` — morph-target landmarks authored in three poses
  (front yaw 0, three-quarter 0.55, profile 1.0) and interpolated with a
  smoothstep. Turning the head compresses the far eye, slides the ear
  back, and pushes the forehead/brow/nose/lips/chin chain out into the
  silhouette. `Expression` is a FACS-style control set (brow raise/anger/
  sad, lid open, gaze, smile/frown, mouth open, jaw drop, nose wrinkle,
  cheek raise) with presets: determined, angry, grief, surprised, smile,
  shout, tired, neutral.
- `character/head.py` — sculptural draw order: neck/shoulders, back hair,
  silhouette, form planes (shadow side, forehead, temple, cheekbone,
  cheek hollow, jaw, chin), painterly brushwork, stubble hatch, then nose,
  mouth, eyes, brows, ear, hair cap, fedora with brim shadow.
- `core/renderer.py` — supersampled canvas, character-space transform,
  bezier/Catmull-Rom/Chaikin geometry, masked soft fills.
- `core/color_pipeline.py` — palette and light-based plane shading
  (amber key from screen right, cyan rim, blue ambient; warm/cool split).
- `rendering/painterly.py` — long tapered brush strokes clipped inside a
  form, warm on the key side / cool in shadow. Never speckles. Phase 4
  adds per-zone direction (`brush_zones`) and lost-and-found broken edge
  strokes along a silhouette.
- `rendering/lighting.py` — light rig, plane colour resolution, cast
  shadows, material-scaled selective highlights, falloff edge-light
  paths (bright mid-form, dissolving at the ends).
- `main.py` — Phase 1 + Phase 2 sheet/hero renderer (night-city
  backdrop is procedural too).

Only modules that contain real, used code exist. Later phases add their
modules when they are built:

1. Face reconstruction / facial rig ← done, awaiting verdict
2. Anatomical hand / fingers
3. Coat / scarf physics (verlet cloth) ← done, awaiting verdict
4. Painterly pipeline (full scene) ← done, awaiting verdict
5. Walk cycle / envelope action ← done, awaiting verdict
6. Integration (full character + scene + video) ← done, awaiting verdict

## Honest limits (Phase 1)

- Stylised painted portrait, not photoreal and not Arcane-level: planes
  are soft-shaded polygons, brushwork is procedural strokes.
- Head turn is landmark morphing, not a true 3D head: no roll/pitch yet,
  yaw only, and the far cheek is implied rather than modelled.
- No lip-sync visemes yet; mouth open is a single control with teeth/tongue.
- Fedora brim is a perspective ellipse; no cloth deformation.
- Neck/shoulders/scarf wrap in the Phase 1 portrait are dressing only;
  real coat/scarf physics landed in Phase 3 (see above).

## Phase 4: painterly rendering pipeline

Run:

```
cd xsx_studio
python3 main.py painterly   # Phase 4 sheet + hero only (~18 s)
python3 main.py             # face r3 + hand + coat + painterly
```

Outputs:

- `output/final/painterly-sheet-v6.png` — before (Phase 3 flat
  backdrop) vs after (Phase 4 pipeline), same character/framing, plus a
  material proof strip (skin / coat wool / scarf silk / envelope paper /
  brass / hat felt, each with its own brush direction and specular).
- `output/final/detective-painterly-hero-v6.png` — 1080x1600 layered
  noir scene: far city + HOTEL/BAR neon (fogged, blurred) -> mid street
  + lamp -> character (sharp) -> foreground rain (out of focus, kept off
  the face). Atmosphere fog, broken wet-street reflection, highlight
  bloom, split-tone grade, shadow-only halftone + grain + vignette.
  Rain phase / lamp breath / neon flicker are sampled from
  `core/timeline.py` at t=1.18 s, so the still is one moment of an
  animated scene.

Modules (all real, all used):

- `rendering/materials.py` — Material = albedo family + brush behaviour
  (length/width/alpha/direction discipline) + specular character.
  Coat, scarf and envelope now paint through COAT_MAT / SCARF_MAT /
  PAPER_MAT; coat brush is zone-directed (chest lean vs skirt vertical).
- `rendering/shadows.py` — AO pools, contact shadow, cast shadow,
  broken wet-street ground contact. Scene uses chin/scarf AO and the
  envelope's cast shadow on the coat.
- `rendering/halftone.py` — rotated dot screen ONLY in shadow values
  (highlights stay clean paint), midtone-weighted grain, vignette.
- `rendering/compositing.py` — depth atmosphere, highlight bloom,
  broken-band wet reflection, foreground rain + bokeh, neon sign glow.
- `core/layer_manager.py` — depth-ordered layers with per-layer blur /
  opacity; character stays sharp while bg/fg lose edges on purpose.
- `core/camera.py` — framing (upper-body / full-figure / portrait)
  instead of inline scale math.
- `core/timeline.py` — keyframed tracks with easing; ambient scene
  animation now, walk/envelope poses in Phase 5.
- `core/color_pipeline.py` gained `grade_image()` — one split-tone
  grade for every frame (blue-lifted shadows, amber highlights, reds
  protected, blues eased).

Render cost: masked brush/soft passes used to allocate, blur and
composite a full supersampled canvas each (~60x per hero). The renderer
now crops every masked layer to its mask bbox (draw calls keep
full-canvas coordinates via an offset proxy). Coat hero: 39.8 s ->
7.3 s, pixel-identical output. Painterly scene renders in ~9.5 s.

Honest limits (Phase 4): the pipeline adds depth, material and print
texture, but the underlying character is still the Phase 1-3 stylised
geometry -- face/coat shapes remain vector-clean at full size, scarf
red is still fairly flat, and the sky's amber wash can read brown-grey
in the top corner. Halftone is deliberately subtle; at phone size it
is texture, not visible dots. No pitch/roll, lip-sync or walk cycle
yet (Phase 5).

## Phase 5: walk cycle + envelope interaction

Run:

```
cd xsx_studio
python3 main.py walk            # walk sheet + envelope sheet + video
python3 main.py walk-sheet      # 8-phase walk sheet only
python3 main.py envelope-sheet  # 6-stage envelope sheet only
python3 main.py                 # all prior outputs + both Phase 5 sheets
                                # (video only via `walk`, it is slow)
```

Outputs:

- `output/final/walk-sheet-v6.png` — 8 phases: contact / down /
  passing / up x2, profile-three-quarter walk holding the envelope.
- `output/final/envelope-sheet-v6.png` — 6 stages: grip/carry, lift,
  fingers adjust, slide into pocket, withdraw/flap settle, pat.
- `output/final/detective-walk-v6.mp4` — 11.6 s, 1080x1920, 30 fps,
  H.264 faststart, no audio: walk with scrolling street (scroll speed
  matched to stance-foot speed, so planted feet do not slide), slow
  to a stop, then the pocket performance with a waist push-in,
  foreground rain, Phase 4 grade/vignette/grain.

Modules (all real, all used):

- `character/skeleton.py` — body space in HEAD UNITS: crown 0.28,
  chin 1.28, sole 7.25, hat-to-sole ~7.3 heads. This fixes the
  Phase 3/4 bobblehead (face-rig scale reused for the whole figure,
  ~3.6 heads): the Phase 1 head rig now draws at 1/1.84 body scale,
  so its long tapered face is exactly one head unit. Two-bone IK
  with reach capped so limbs never hyperextend/pop.
- `animation/walk_cycle.py` — feet as trajectories, not sine swings:
  stance foot travels backward at constant speed (62% stance, real
  double support), swing foot arcs with toe clearance; heel-to-toe
  roll in the foot angle (toe-up strike, flat, heel-rise toe-off);
  contact/down/passing/up bob phasing, hip/shoulder counter-rotation,
  weight shift, far arm swinging opposite its leg, envelope arm in a
  guarded carry. Amplitude blends to standing for stop/start.
- `animation/head_motion.py` — head stabilisation against body bob,
  slow street-scan yaw (three-quarter <-> near profile), blink train,
  gaze drop to the pocket during the envelope action.
- `animation/hand_actions.py` — grip-curl performance, per-finger
  adjust shuffle (fingers re-seat one after another), two-press pat.
- `animation/envelope_action.py` — the pocket performance as keyframed
  tracks: lift, turn upright, slide (letter clipped behind the pocket
  panel, flap lifted by its corner), release/withdraw, flap settle
  with overshoot, pat twice.
- `character/body.py` — full-body renderer: far limbs in shadow,
  verlet scarf tail streaming in the walking headwind, tailored coat
  torso + simulated skirt grid hem (thigh collision, clamped travel),
  profile grip hand (palm behind the letter, segmented fingers with
  nails wrapped over its top edge, thumb on the front face), open
  withdraw hand, flat pat palm, head sprite cache (Phase 1 rig,
  yaw/blink/gaze variants, pitch rotation). Brush anchors live in
  body space so painterly strokes do not flicker between frames.

Honest limits (Phase 5): profile/three-quarter only -- no front walk
or turn-around; head pitch is sprite rotation, yaw is the Phase 1
morph (no true 3D head, no lip-sync); the profile grip hand is a
dedicated construction, less anatomical than the Phase 2 closeup rig;
coat skirt is a 5x4 grid with clamped travel, not full cloth; far arm
reads mostly as a shadow sleeve behind the coat; shoes/feet are
stylised. The figure is slimmer and more graphic than the Phase 4
upper-body hero -- proportion is fixed, painterly mass is Phase 6
integration work. Phase 6 (full scene/story integration) not started.

## Phase 6: full integration film

Run:

```
cd xsx_studio
python3 main.py film          # hero poster + 24 s test film (~5 min)
python3 main.py hero6         # hero poster only
python3 main.py film-preview  # 8 QC stills across the timeline
```

Outputs:

- `output/final/detective-v6-hero.png` — 1080x1920 hero poster
  (opening-walk moment, supersampled character, no text).
- `output/final/xsx-studio-v6-test-film.mp4` — 24.0 s, 1080x1920,
  30 fps, H.264 faststart, silent, no text intro/outro. Timeline:
  walk holding the envelope under BAR/HOTEL neon with train and
  searchlights (0-5.5 s), slow to a stop and look at the letter,
  grief expression (5.5-8 s), waist closeup envelope into pocket
  (8-14 s), pull back and look up determined (14-16 s), walk away
  smaller into the city with cloth streaming (16-21.5 s), stop and
  turn three-quarter for a determined hero hold (21.5-24 s).
- `output/preview/film-preview-*.png` — QC stills from the same frame
  function the film uses.

New/changed modules:

- `rendering/city.py` — three parallax plates (far towers + HOTEL /
  BAR / JAZZ neon + veiled moon; mid Deco buildings, fire escapes,
  shopfronts, lamps, elevated track; wet ground with broken
  reflections) cropped at 0.16 / 0.48 / 1.0 of street scroll, plus
  per-frame elevated train with lit windows and passengers, flying
  cars, sweeping searchlights, lamp breath, neon flicker (BAR buzzes
  out periodically). Sign x positions are placed against the far
  crop's travel so BAR opens frame-left, HOTEL frame-right and JAZZ
  enters for the walk-away.
- `animation/film.py` — timeline state machine integrating walk
  phase, street scroll (matched to stance-foot speed), cloth
  stepping, head yaw/expression/gaze/blink beats, camera push-in /
  waist closeup / pull-back / walk-away shrink / hero push, rain
  cycle cache, and a merged split-tone grade + vignette + grain pass.
- `character/body.py` Phase 6 fixes: head sprite 1.16x with raised
  scarf wrap over the neck join (less egg/long-neck), expression
  presets in the sprite cache, wider coat silhouette with chest mass
  planes and waist suppression, belt curved inside the silhouette
  with loops/hanging end (Phase 5 belt protruded as a bar), thicker
  legs/arms, longer lower shoes with sole/heel/toe-cap/laces, far arm
  lifted out of pure shadow with muted rim, profile grip fingers
  shorter/varied/fanned with staggered knuckles (less bar-like),
  envelope 0.86x0.56 (was placard-sized), open hand smaller with
  separation grooves, scarf wrap fold creases.
- `character/head.py` — back-hair mass pushed behind the face
  silhouette so the profile is not a bald egg under the fedora.
- Alpha lesson (important): PIL direct drawing REPLACES alpha
  instead of blending it, so translucent planes punch the character
  alpha down (~65 interior) and bright neon ghosts through the coat,
  and translucent shapes on opaque plates become full-bright discs
  after convert("RGB"). Film frames solidify character alpha (with
  low-alpha RGB muted so rims stay rim, not neon outline); city
  translucent work is drawn on overlays and alpha-composited.

Full module map:

```
main.py                  phase commands (face/hand/coat/painterly/
                         walk/film/hero6/film-preview)
core/renderer.py         supersampled canvas, splines, masked fills
core/camera.py           framing (portrait/upper-body/full-figure)
core/timeline.py         keyframed tracks for ambient scene motion
core/layer_manager.py    depth-ordered layers with blur/opacity
core/color_pipeline.py   palette, plane shading, split-tone grade
character/face_rig.py    morph landmarks + FACS expression presets
character/head.py        face planes/features/hair/fedora drawing
character/hands.py       anatomical hand rig + envelope/pocket props
character/body.py        full-body figure, cloth state, grip/pat hands
character/coat.py        tailored coat + skirt cloth (Phase 3 hero)
character/scarf.py       wrap/knot + simulated tails (Phase 3)
character/skeleton.py    head-unit proportions, IK, Pose/Limb
physics/verlet.py        points/constraints, chain+grid builders
physics/cloth_solver.py  gravity/wind/constraint/collision stepping
physics/collision.py     ellipse/capsule/floor + body colliders
physics/wind.py          steady flow + gusts + turbulence
rendering/painterly.py   directional brush zones, broken edges
rendering/lighting.py    light rig, cast shadow, selective highlights
rendering/materials.py   per-material brush/specular behaviour
rendering/shadows.py     AO pools, contact/cast shadow, wet contact
rendering/halftone.py    shadow-only dot screen, grain, vignette
rendering/compositing.py atmosphere, bloom, wet reflection, rain, neon
rendering/city.py        parallax noir city + train/cars/searchlights
animation/walk_cycle.py  foot trajectories, IK gait, counter-rotation
animation/head_motion.py head stabilisation, scan yaw, blink, gaze
animation/hand_actions.py grip curl, finger adjust, pat performance
animation/envelope_action.py pocket performance keyframe tracks
animation/film.py        Phase 6 timeline, camera, hero/film render
output/preview/          QC stills
output/final/            sheets, heroes, videos
```

Honest limits (Phase 6): still a graphic/vector noir style, not
painterly hand-drawn or Arcane-level; profile face remains long and
egg-leaning at full size despite hair mass and yaw cap; scarf wrap
can still read as a red band/donut in closeup; near sleeve is a
column against the torso; grip fingers are separated and varied but
still simple capsules in closeup; open hand is a stylised paddle with
grooves; coat skirt is a clamped 5x4 grid, scarf tail a centreline
ribbon; city buildings/shopfronts repeat motifs; train windows are
flat lit rectangles; no lip-sync, no front walk/turn-around, head
pitch is sprite rotation. Phases 1-6 are built and rendered; none is
claimed approved -- verdict decides the next improvement round.

## v6.1 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v61      # hero poster + 11.5 s excerpt film
python3 main.py hero61   # hero poster only
```

Outputs:

- `output/final/detective-v6-1-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-1-test-film.mp4` — 11.5 s excerpt
  (walk 0-3.5 s, stop/look 5.5-8 s, pocket closeup 9.5-13 s, hero
  hold 22-24 s of the Phase 6 timeline, hard cuts; full timeline
  still simulates for cloth/phase continuity)

What changed, in the order it was fixed and inspected:

0. Renderer alpha (root cause): `core/renderer.py` Canvas now
   alpha-COMPOSITES translucent polygons/strokes/ellipses through a
   cropped overlay instead of PIL-replacing alpha. Translucent brush
   strokes were punching coat/scarf alpha down and the film
   compositor's mute hack turned the red scarf tail near-black.
   Mute hack removed from `animation/film.py`. This alone restored
   the red streaming tail and removed coat streak artefacts.
1. Face profile/hair (`character/head.py`, `face_rig.py`,
   `body.py`): back-hair mass enlarged, carried to a nape point with
   tufts and a lit top plane + cyan back rim; ear scale up
   (0.58-1.02) with lighter fill so it reads as an ear, not a dot;
   jaw shadow line; head sprite 1.16x -> 1.21x so the chin drops to
   the scarf and the visible neck shortens. (A sideburn wedge was
   tried and removed: at this yaw it sat on the cheek as a black
   slash. Hair mass + ear carry the silhouette.)
2. Scarf wrap (`body.py _scarf_wrap`): rebuilt as two diagonally
   CROSSING bands (back band high-left diving right in shadow value,
   front band crossing over with an uneven top edge), chin shadow
   pool, crossing-fold highlight only, diagonal fold creases,
   dry-brush cloth strokes, offset low knot with lit ridge/dark
   pinch, narrower front tail with a longitudinal twist stripe
   (shadow half + lit ridge in `_ribbon`). Not a red donut.
3. Sleeve/torso separation (`body.py _arm`, coat planes): sleeve
   slimmer (0.168/0.138/0.100 half-widths), value-separated from the
   torso (lit top plane, dark underside, AO gap halo where it
   crosses the coat, amber front rim, cyan back rim), shoulder cap
   with seam, elbow wedge shadow + creases, darker cuff + shirt
   sliver. Coat chest/front plane alphas lowered (they composite
   correctly now and were stacking into a grey slab).
4. Closeup hands (`body.py draw_profile_grip/draw_open_hand`):
   grip fingers together (spacing 0.118), hard taper, knuckle
   bumps, hooked tips, varied lengths, separation grooves, small
   offset nails; thumb short/thick with thenar mound and proximal
   segment BEHIND the envelope, only the distal thumb on the front
   face (was a long spoon/sausage); pat palm is a tapered palm mass
   with real finger-length ratios, knuckle bumps and grooves (was a
   paddle); open hand tapered palm + cascade curl (pinky curls most).
5. Painterly edge/brush (`body.py _coat`, `head.py`): coat brush
   anchors 150 frame-stable strokes with angle discipline, skirt
   fold value wedges, lost-and-found `broken_edge_strokes` along
   back silhouette/hem/front edge, scarf dry-brush, face brush
   alpha raised. Less vector-clean, edges dissolve in places.

Honest limits (v6.1): still graphic/vector noir, not Arcane-level;
profile face remains long/stylised and the ear is simple at full
size; scarf wrap top band can still read smooth/donut-like in
closeup; grip fingers are better tapered/hooked but still simple
forms in closeup; sleeve reads as an arm now but shoulder/forearm
planes are stylised; coat brush can read scratchy on the back at
full size; no lip-sync, pitch is sprite rotation. `detective_v5.py`
and Part 1 untouched, procedural only, no 3D intro.

## v6.2 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v62     # face closeup + hero poster + FULL 24 s film
python3 main.py face62  # face closeup sheet only
```

Outputs:

- `output/final/face-closeup-v6-2.png` — profile / three-quarter x
  determined, angry, grief, tired, smile at inspectable scale
- `output/final/detective-v6-2-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-2-test-film.mp4` — full 24 s timeline
  (not the v6.1 excerpt), 1080x1920, 30 fps, H.264 faststart, silent

What changed, in the order it was fixed and inspected:

1. Face profile planes + ear + hair (`character/head.py`): yaw-scaled
   forehead / brow-shelf / socket / cheek / hollow / jaw planes so the
   profile is sculpted planes, not a flat slab; ear rebuilt narrower
   and taller with helix rim band + groove, deep concha, antihelix Y,
   tragus/antitragus/lobe, helix bulging BACK (old flip put it on the
   cheek side); new `_side_hair` panel over the back skull with
   temple -> sideburn point -> ear notch -> nape front edge and
   overlapping tapered clumps (was bald egg + straight bob curtain);
   brow thickened, mouth corners pulled in, nostrils smaller/softer,
   stubble softened, rim light kept below the brim (was a stray gold
   wire beside the crown), Adam's-apple chevron replaced by soft
   throat shadow, portrait scarf wrap gained uneven cloth lobes.
2. Scarf wrap top band (`body.py _scarf_wrap`): breakup by value --
   soft vertical fold shadows of uneven width/depth with lit ridges,
   one diagonal twist shadow, side pinch wedges, broken highlight
   segments instead of one smooth ring, knot as two twisted lobes.
   Ellipse lobes / crossing twist bands were inspected at hero scale,
   read as red ruffles / X pattern, and removed.
3. Coat brush (`body.py _coat/_brush_anchors`): uniform stroke lines
   replaced by frame-stable tapered lens DABS (118 anchors, shorter,
   wider, fold-fall angles; warm key dabs front, cool back, dark wool
   breakup). No more scratch/rain lines on the coat.
4. Grip hand closeup (`body.py draw_profile_grip`): harder phalanx
   taper with distinct distal segment, fingertip/thumb pad contact
   shadows on the paper, curved double joint creases, smaller nails
   with cuticle arcs, narrower/shorter thumb.

Honest limits (v6.2): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; forehead still fairly vertical under the
brim and the nose pointy in profile; three-quarter still shows a
faint diagonal cheek-plane edge and simple nostrils; hair clumps can
hint at chevron patterning at closeup; scarf wrap is shaped geometry
with cloth breakup, not simulated wrap cloth; grip fingers are
tapered/segmented but still simple forms; no lip-sync, pitch is
sprite rotation, yaw is landmark morph. `detective_v5.py` (md5
3e5b2aee...) and Part 1 untouched, procedural only, no 3D intro.

## v6.3 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v63      # face closeup + hero poster + FULL 24 s film
python3 main.py face63   # face closeup sheet only
```

Outputs:

- `output/final/face-closeup-v6-3.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-3-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-3-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-3.zip` — code + README + hero + face
  closeup (film not in zip; it is large and regenerable via `v63`)

What changed, in the order it was fixed and inspected:

1. Forehead/nose profile chain (`character/face_rig.py`, `head.py`):
   profile landmarks/outline rebuilt so the forehead slopes back
   under the brim to a brow ridge, socket dips, nose tip pulled back
   (0.665 -> 0.605) and chaikin no longer preserves a sharp corner at
   the tip near profile; tip highlight smaller and set back. Nose
   reads rounded, forehead no longer a vertical wall.
2. Three-quarter cheek plane (`head.py`): cheek/hollow/far-cheek
   value planes are ellipse masses with wider blur instead of
   polygons -- the straight eye->mouth polygon edge that printed as
   a diagonal crease across the cheek is gone (a faint nose cast
   shadow diagonal remains, which is light, not geometry).
3. Hair clumps (`head.py _side_hair`): 11 evenly spaced wedges
   (chevron/herringbone tell) replaced by 7 soft lens masses at
   irregular heights/lengths sweeping front->back-down plus curved
   groove strokes, all clipped to the hair panel mask (unclipped
   strokes spilled onto the cheek as scratches in the first pass).
4. Neck join (`body.py _scarf_wrap`): coat collar wedge with lapel
   edges drawn under the wrap bands fills the tan skin sliver that
   showed between wrap bottom and coat top; front band bottom edge
   dropped unevenly over it. Join reads scarf -> collar -> coat.
5. Grip hand closeup (`body.py draw_profile_grip`): fingers narrower
   with longer taper, one skin family (no alternating bandage
   stripes), shadow-side cylinder plane per finger, webbing shadow
   between roots (a dorsal bridge band was tried, read as a floating
   plank, removed), nails at the fingertip elongated along the
   finger in skin-toned plate (not mid-finger white dots), thumb
   rebuilt in envelope local frame -- root behind the grip edge,
   tip pressing down the front face with nail at the tip (the old
   wrist-relative thumb inverted at carry angle and printed as a
   flat rectangle stump).

Honest limits (v6.3): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; hair panel is now pattern-free but
smooth/flat at closeup (bob-like silhouette, little strand
structure); forehead slope is subtle because the brim covers most
of it; grip fingers are connected and tapered but still simple
forms with visible joint-crease rings in closeup; thumb root cap
is visible left of the index finger; ear/mouth remain simple;
no lip-sync, pitch is sprite rotation, yaw is landmark morph.
`detective_v5.py` (md5 3e5b2aee...) and Part 1 untouched,
procedural only, no 3D intro.

## v6.4 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v64      # face closeup + hero poster + FULL 24 s film
python3 main.py face64   # face closeup sheet only
python3 main.py hero64   # hero poster only
```

Outputs:

- `output/final/face-closeup-v6-4.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-4-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-4-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-4.zip` — code + README + hero + face
  closeup (film not in zip; large and regenerable via `v64`)

What changed, in the order it was fixed and inspected (closeup crops
+ hero full size + 390 px each step):

1. Hair strand structure (`character/head.py _side_hair`): panel
   lower edge rebuilt as irregular lock points at uneven depths
   (smooth bottom curve was the bob/helmet tell); grouped tapered
   strands following the growth sweep with anti-pattern rules --
   seeded jitter larger than mean spacing, random start/end/length/
   alpha, three value families never alternating regularly, group
   gaps, curved (quadratic drop + bow) and softened so they read as
   hair mass movement, not scratch/herringbone lines. First pass was
   too straight/scratchy at full contrast; shortened, curved and
   blurred. A few uneven flyaway locks break the hairline/nape.
2. Ear anatomy (`head.py _ear`): smaller, fill seated in shadow
   value (was a pale oval sticker lighter than the cheek), helix
   rim/groove/concha/antihelix contrast lowered so inner features
   stop printing as concentric ellipses, hair contact shadow over
   the ear top, warm translucent lobe.
3. Mouth anatomy (`head.py _mouth`): narrower with far-corner
   perspective compression, corners ride the expression (smile
   lifts, frown drops), philtrum ridges + centre shadow, upper lip
   vermilion tapering to nothing at the corners with centre-only
   border highlight, lower lip as two lobes with centre groove
   (far lobe smaller in three-quarter), mouth line darkest at
   centre dissolving toward corners with corner pockets. Was a
   level constant-height slit at every expression.
4. Finger joint construction (`character/body.py
   draw_profile_grip`): joint creases are now ONE short centre-55%
   crease per joint at low alpha with a dorsal knuckle highlight
   (full-width double lines at three joints printed as rings);
   bead ellipses at joints removed, taper smoothed; separation
   groove softened; nails darker/less white. Thumb root buried at
   the grip edge under the index finger in shadow with a round
   tucked cap -- the exposed root cap/lump left of the index and
   the brown root block above the envelope are gone; thumb reads
   as a diagonal thumb pressing the front face.
5. Coat/sleeve planes (`body.py _coat/_arm`): chest stack was a
   pale grey vertical slab -- shirt in deep shadow value, lapel
   darker than coat body with lit roll edge only, lapel underside
   shadow, diagonal chest fold and waist creases breaking the
   panel, storm-flap/chest/front plane alphas lowered. Sleeve base
   back near coat value (was pale grey column), shoulder cap
   smaller, two longitudinal cloth fold creases + lit ridge running
   root->wrist so the sleeve is folded cloth over a round arm.

Honest limits (v6.4): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; hair strands are visible structure now
but the panel silhouette is still a dark mass at phone size and
locks can read spiky at the nape in profile closeup; ear is seated
but inner anatomy is faint/simple at full size; mouth is tapered
and expressive but lips are still simple shapes, no lip-sync;
grip fingers are smooth tapered forms with subtle creases, still
simple capsules in closeup and nails still pale dots at hero
scale; coat front still shows a lighter vertical panel strip and
the near sleeve is still column-leaning against the torso; pitch
is sprite rotation, yaw is landmark morph. `detective_v5.py`
(md5 3e5b2aee...) and Part 1 untouched, procedural only, no 3D intro.


## v6.5 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v65      # face closeup + hero poster + FULL 24 s film
python3 main.py face65   # face closeup sheet only
python3 main.py hero65   # hero poster only
```

Outputs:

- `output/final/face-closeup-v6-5.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-5-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-5-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-5.zip` — code + README + hero + face
  closeup (film not in zip; large and regenerable via `v65`)

What changed, in the order it was fixed and inspected (closeup crops
+ hero full size + 390 px each step, two passes):

1. Open/pat hand construction (`character/body.py draw_open_hand`,
   pat branch of `draw_profile_grip`, far hand): the pale paddle was
   flat SKIN albedo at full value. Hands now use night dorsal value
   (0.79-0.80x skin), narrower palm than knuckle row, shadow heel,
   lit metacarpal ridges, knuckle-row shadow, slimmer fingers with
   stronger taper and wider root spacing, per-finger cylinder
   shadow/ridge, deep separation grooves, small skin-toned nails.
   Pat palm gained a contact shadow so it presses the pocket; far
   hand is a tapered shadow mass with grooves, not an oval blob.
2. Coat front strip + sleeve separation (`body.py _coat/_arm`):
   stacked light planes (front plane, chest plane, storm flap,
   shirt/tie, lapel roll) printed as a pale vertical panel. Front
   plane is now a diagonal wedge fading at the waist, shirt/tie
   narrower and darker, lapel darker with dimmer roll edge, storm
   flap dimmed, and a broad diagonal value break crosses the chest
   so no straight strip survives chest-to-belt. Sleeve base darker
   than torso front, AO halo stronger, hard separation stroke along
   the sleeve back edge where it crosses the torso.
3. Scarf wrap shape (`body.py _scarf_wrap`, `head.py
   _neck_and_shoulders`): body wrap top edge now slopes diagonally
   to the knot, fold shadows wider/softer and slanted with the
   crossing, highlights diagonal and broken (horizontal segments
   completed the donut ring), knot lobes smaller/softer. Portrait
   wrap rebuilt from the symmetric red bowl + five lobes into the
   same two crossing bands + offset knot + short tail as the body.
4. Ear inner anatomy (`head.py _ear`): narrower, seated darker
   (plane -0.44), concha smaller/softer, antihelix/groove/rim
   contrast lowered so inner features stop printing as concentric
   ellipses, plus a helix-root (crus) diagonal ridge splitting the
   concha.
5. Hair nape (`head.py _side_hair/_back_hair`): lock depths
   flattened, panel chaikin x2, nape flyaways removed, back-hair
   triangle tufts replaced by short wide rounded lock ends. The
   spiky nape silhouette is gone in profile closeup.

Honest limits (v6.5): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; open hand is shaded dorsal construction
now but fingers remain simple tapered forms in closeup and the pat
palm is still stylised; coat front strip is broken diagonally but a
lighter front panel still reads at full size and the near sleeve is
still column-leaning; scarf wrap bands are shaped geometry with
diagonal fold breakup, still smooth/red-cushion-like in portrait
closeup; ear inner anatomy is quieter but simple, helix root faint;
nape is rounded but hair panel remains a dark mass at phone size;
no lip-sync, pitch is sprite rotation, yaw is landmark morph.
`detective_v5.py` (md5 3e5b2aee...) and Part 1 untouched, procedural
only, no 3D intro.

## v6.6 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v66      # face closeup + hero poster + FULL 24 s film
python3 main.py face66   # face closeup sheet only
python3 main.py hero66   # hero poster only
```

Outputs:

- `output/final/face-closeup-v6-6.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-6-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-6-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-6.zip` — code + README + hero + face
  closeup (film not in zip; large and regenerable via `v66`)

What changed, in the order it was fixed and inspected (closeup crops
+ pocket-closeup film frames + hero full size + 390 px, three passes):

1. Thumb construction, open + pat hands (`character/body.py
   draw_open_hand`, pat branch of `draw_profile_grip`): the thumb
   was a separated capsule block beside/below the palm. Both hands
   now grow a thenar WEDGE out of the palm heel into the thumb root,
   the thumb is a curved 4-point chain (metacarpal buried in the
   wedge -> proximal -> distal) with cylinder shadow/ridge, a
   webbing shadow in the thumb/index V, short joint creases and the
   nail aligned to the distal segment. Pat thumb tucks against the
   palm's lower edge instead of hanging below it; pat knuckle
   highlights dimmed so they stop printing as pale dots.
2. Coat front panel value + sleeve column (`body.py _coat/_arm`):
   stacked light planes still printed as a pale vertical panel --
   chest/front/storm-flap plane alphas cut, lapel darkened below
   panel value, and a broad soft occlusion mass takes the
   lapel-to-belt panel below chest value with only the front-edge
   rim lit. Sleeve rebuilt as a 4-point tapered chain (slim upper
   arm -> elbow -> forearm bulge -> narrow wrist, was equal-width
   column), cuff/shirt narrowed to match, transverse cloth-bunching
   crease bands at elbow/forearm (kept quiet after the first pass
   read as stacked rings).
3. Scarf wrap cloth softness, portrait (`character/head.py
   _neck_and_shoulders`, body wrap/tails matched): thinner bands
   with a sagging top edge and scalloped hanging bottom edge,
   night-desaturated value (grey-blue mixed in), soft blurred
   diagonal fold masses instead of hard vertical fold lines crossed
   by a horizontal highlight (the plaid-cushion tell), short broken
   dry-brush strokes along the wrap, lower turn-away shadow mass,
   twisted knot band with pinch shadow instead of two ellipse
   balls, narrower tapered tail with twist shadow half.
4. Ear helix definition (`head.py _ear`): helix rim roll, groove,
   antihelix and crus contrast raised so the inner ear structure
   reads at closeup without returning to concentric-ellipse
   outlines; fill stays seated in shadow value.
5. Hair dark mass at phone size (`head.py _side_hair/_back_hair`):
   panel/back mass base warmed from near-black to brown, clump
   masses warmer and stronger, a broad warm lit mass over the
   top/back skull and three broken cool rim segments down the back
   silhouette (alpha cut twice after inspection -- a continuous or
   strong rim prints as grey arcs inside the hair). Hair now
   separates from the backdrop at 390 px by value, not strand count.

Honest limits (v6.6): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; portrait scarf is softer/darker but
still cushion-leaning in closeup (shaped bands, not simulated wrap
cloth, and the long neck above it does not help); hair reads as a
warm mass at phone size but is smooth/helmet-leaning at closeup
with faint rim arcs; ear helix reads now but inner anatomy is
still simple; open/pat thumbs connect and taper but fingers remain
simple forms and the pat thumb can read as a fifth digit; coat
front panel is below chest value but a lighter front strip still
shows at full size and the near sleeve is still column-leaning
against the torso; no lip-sync, pitch is sprite rotation, yaw is
landmark morph. `detective_v5.py` (md5 3e5b2aee...) and Part 1
untouched, procedural only, no 3D intro.

## v6.7 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v67      # face closeup + hero poster + FULL 24 s film
python3 main.py face67   # face closeup sheet only
python3 main.py hero67   # hero poster only
```

Outputs:

- `output/final/face-closeup-v6-7.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-7-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-7-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-7.zip` — code + README + hero + face
  closeup (film not in zip; large and regenerable via `v67`)

What changed, in the order it was fixed and inspected (face crops +
hero crop/full/390 px + pocket-closeup film frames, three passes):

1. Portrait scarf/neck join (`character/head.py
   _neck_and_shoulders`): wrap raised to sit under the chin (back
   band top ~1.72 vs chin 1.82, was ~1.91 with a long bare neck
   trapezoid below the jaw), shoulders/collar raised to meet it,
   neck tapered and seated in shadow value, bands thinner with a
   strong diagonal crossing (back high-left diving right, front
   low-left rising to the knot) instead of two level horizontal
   cushions; fold masses/dry-brush moved onto the raised band.
   Coat collar wedges beside the neck were tried and removed --
   they read as blue flaps.
2. Hair closeup structure (`head.py _side_hair/_back_hair`): faint
   rim arcs REMOVED entirely (3 back-silhouette segments + back-hair
   rim stroke; even at alpha 26-32 they printed as grey arcs inside
   the hair), panel chaikin 2 -> 1 so lock points survive, 10 larger
   lock masses plus 11 pointed overlapping lock polygons with
   stronger dark/mid/warm value contrast, short rounded lock tips
   protruding past the back/lower silhouette (long tips read as
   fins, shortened), groove strokes quieted, strand alphas raised.
3. Sleeve-torso separation (`character/body.py _arm`): sleeve
   slimmer again (0.156 -> 0.136 root half-width, tapered chain),
   base cooler/darker than torso, dark triangular gap wedge between
   sleeve back edge and torso (armpit -> elbow), AO halo and hard
   back-edge separation stroke stronger, broad grey lit planes cut
   to narrow ridges (the wide lit stripe was the column tell),
   shoulder cap smaller, rims/cuff follow the slimmer silhouette.
4. Pat-hand thumb (`body.py` pat branch of `draw_profile_grip`):
   thumb was parallel to the fingers at similar length -- a fifth
   digit. Now angled ~40 degrees down-right off the finger axis,
   shorter and thicker than any finger, tip ending well short of
   the fingertips, webbing V shadow between thumb and palm, crease
   and nail aligned to the angled distal. Palm smaller, fingers
   longer and slimmer with wider root spacing.
5. Coat front strip light (`body.py _coat`): front-panel falloff
   shadow deepened (alpha 52 -> 108), continuous front-edge rim
   broken into two segments with gaps at lower alpha, two diagonal
   shadow bands crossing the strip -- no continuous light vertical
   line survives chest-to-belt.

Honest limits (v6.7): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; portrait scarf join is short-necked and
diagonal now but the front band is still smooth shaped geometry,
cushion-leaning at closeup; hair locks read at the lower panel and
silhouette but the upper panel is still smooth/helmet-leaning with
faint diagonal strand scratches; near sleeve is slimmer, darker and
gap-separated but still column-leaning in the walk carry pose; pat
thumb is angled/short/thick now but fingers remain simple tapered
forms; coat front strip is broken and below chest value but a
lighter front panel still shows at full size; no lip-sync, pitch is
sprite rotation, yaw is landmark morph. `detective_v5.py`
(md5 3e5b2aee...) and Part 1 untouched, procedural only, no 3D intro.

## v6.8 improvement round (weakest-first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v68      # face closeup + hero poster + FULL 24 s film
python3 main.py face68   # face closeup sheet only
python3 main.py hero68   # hero poster only
```

Outputs:

- `output/final/face-closeup-v6-8.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-8-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-8-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-8.zip` — code + README + hero + face
  closeup (film not in zip; large and regenerable via `v68`)

What changed, in the order it was fixed and inspected (face/hero
crops + pocket-closeup film frame + 390 px + contact sheet, two
passes):

1. Portrait scarf front band (`character/head.py
   _neck_and_shoulders`): uneven cloth top/bottom edge points, a
   wrap-over FLAP polygon with cast shadow under its diagonal free
   edge and a lit roll, value falloff dark-left to warm-at-knot,
   hanging fold wedges from the bottom edge. First pass flap was
   too dark/bow-like; contrast and wedge alphas cut in pass two.
2. Hair upper panel (`head.py _side_hair`): 9 large overlapping
   lock masses following the skull curve over the upper panel with
   dark/mid/warm value steps; upper strand strokes shortened and
   alpha cut to ~0.42x (long diagonal strokes on the smooth panel
   were the scratch tell), lower strands keep structure.
3. Near sleeve column (`character/body.py _arm`): stronger taper
   chain (root 0.142 -> elbow 0.100 -> forearm bulge 0.104 ->
   wrist 0.068), cloth-sag fold wedge below the elbow, diagonal
   occlusion band across the upper arm, three transverse bunching
   creases with lit ridges, elbow-point highlight, lit planes
   narrowed/dimmed so no continuous light stripe runs the sleeve.
4. Pat palm/fingers (`body.py` pat branch): angular palm (narrow
   wrist, straight knuckle edge, hypothenar bulge, chaikin-1 not
   oval chaikin-2), knuckle-row shadow shelf, staggered knuckle
   arc roots, uneven finger fan, segmented taper with joint
   pinches and knuckle/mid bulges, two short bowed creases per
   finger, elongated nail + cuticle, fingertip contact shadows.
5. Coat lighter front panel (`body.py _coat`): chest plane alpha
   13->6, front wedge plane removed, storm flap darker, front
   falloff shadow 108->132, front-edge rim alpha 40->22, warm
   brush dabs on the front cut to ~1/3 alpha, plus an occlusion
   strip between button line and front edge with a fold shadow
   beside the buttons.

Honest limits (v6.8): still graphic/vector noir, not painterly
hand-drawn or Arcane-level; portrait scarf reads as wrapped cloth
now but the front band is still smooth shaped geometry and can
hint bow/cushion at closeup; hair upper locks read as clumps but
the panel is still a dark mass at phone size; near sleeve has
taper/bunching/elbow now but remains column-leaning in the walk
carry pose; pat palm is angular and fingers segmented but the
palm heel is still a smooth mass and fingers are simple forms;
coat front panel is below chest value with the strip occluded,
but a lighter front plane still shows at full size; no lip-sync,
pitch is sprite rotation, yaw is landmark morph.
`detective_v5.py` (md5 3e5b2aee...) and Part 1 untouched,
procedural only, no 3D intro.

## v6.9 improvement round (pose/geometry first, render-inspect each)

Run:

```
cd xsx_studio
python3 main.py v69      # face closeup + hero poster + FULL 24 s film
python3 main.py face69   # face closeup sheet only
python3 main.py hero69   # hero poster only
```

Outputs:

- `output/final/face-closeup-v6-9.png` — profile / three-quarter x
  determined, angry, grief, tired, smile
- `output/final/detective-v6-9-hero.png` — 1080x1920 hero poster
- `output/final/xsx-studio-v6-9-test-film.mp4` — full 24 s timeline,
  1080x1920, 30 fps, H.264 faststart, silent
- `output/final/xsx-studio-v6-9.zip` — code + README + hero + face
  closeup (film not in zip; large and regenerable via `v69`)

What changed (weakest pose-level items first; surface-detail loops
from v6.6-v6.8 deliberately NOT repeated):

1. Carry sleeve POSE (`animation/walk_cycle.py _arm`,
   `character/body.py` env elbow): elbow thrown back behind the
   torso silhouette (-0.24) and wrist raised/forward (+0.56/+1.24,
   above the belt line). Upper arm diagonals back-down, forearm
   diagonals forward to the grip, negative-space triangle opens
   between arm and coat. The bend now reads in silhouette at
   390 px; v6.6-v6.8 cloth detail on a tucked-elbow pose could
   never do that. Pocket/pat elbow matches (-0.22).
2. Portrait scarf GEOMETRY (`character/head.py
   _neck_and_shoulders`): symmetric two-lobe band + centre knot +
   centre tail deleted -- that silhouette is a bowtie regardless of
   shading. One diagonal wrap instead: tucked high left, diving
   right, long diagonal free-edge cast shadow, short tucked stub
   on the left only, loose end exiting right-of-centre hanging at
   an outward angle with twist valley and uneven fringe notches.
3. Hair phone-size separation (`head.py _side_hair`): five broad
   value bands (~0.16 tall, alternating deep/warm, softened after
   first pass read chevron at closeup) sweeping the panel, plus
   broken warm rim segments on the back silhouette. Value
   structure sized to survive 390 px downscale; no strand strokes.
4. Pat palm heel PLANES (`body.py` pat branch): smooth heel oval
   split into lit thenar wedge + shadow hypothenar wedge meeting
   at a deep bowed crease valley, wrist band with cuff-notch
   shadow. Knuckle highlight ellipses removed (four pale dots at
   film scale in the v6.8 pat crop).
5. Coat front plane VALUE (`body.py _coat`): one broad soft
   shadow mass over the whole front third (feathered, chest to
   belt) instead of another narrow strip; skirt lit wedge and
   lapel edge quieted. Buttons/belt draw over it.

Honest limits (v6.9): still graphic/vector noir, not painterly
hand-drawn or Arcane-level. The carry bend reads now, but the
forearm is still a smooth tapered form and the far arm remains
column-leaning when swinging. Portrait scarf is a diagonal wrap
with no bow read, but the band surface is still smooth shaped
geometry. Hair bands separate at phone size yet can hint chevron
at full-size closeup. Pat heel has planes now; fingers remain
simple segmented forms and the thumb is blocky at crop scale.
Coat front is below chest value as one mass, still lighter than
the back third by design (key side). No lip-sync, pitch is sprite
rotation, yaw is landmark morph.

Diminishing returns note: v6.2-v6.9 were eight rounds of
silhouette/value/detail polish on the same 2D landmark-morph +
capsule-limb + polygon-plane technique. Each round now fixes
smaller tells. A step change needs a genuinely new technique,
not round v6.10 of the same loop: (a) true 3D head (mesh +
procedural shading) for pitch/roll/lip-sync visemes, (b) front /
three-quarter walk cycle (current rig is profile-only), or
(c) a painterly stroke-field renderer (directional dabs sampled
from form/light, not polygon planes) for the Arcane-adjacent
surface. Recommend picking one before more polish rounds.
`detective_v5.py` and Part 1 untouched, procedural only, no 3D intro.

## Phase 7 / v7 — True 3D head + reusable engine architecture

Run: `python3 main.py v7` (full GPTWeb proof package below),
`python3 main.py head3d` (sheet + hero only), `v7proof` (proof
sheets + videos), `speaking` / `turntable` (one video each).
Phase 7 commands dispatch through `core/cli.py`; legacy `main.py`
(1,199 lines of v6 phase renders) does not grow further.
Not integrated into the full film — isolated proof, GPTWeb verdict
next.  `detective_v5.py` and v6.9 outputs untouched.

### GPTWeb Phase 7 conditions — compliance

Reviewer: GPTWeb (website/code reviewer; GPTcold is design/lore/
portraits).  Conditions and where each is met:

1. Genuine procedural 3D mesh, not 2.5D landmarks —
   `character/head3d.py`: ring/loops head mesh (16,560 verts /
   32,880 tris, 138 sampled rows = 92 base + 46 feature rows, x 120 around) sculpted by an analytic
   feature field; full character 52,428 tris in 26 meshes.
2. Real perspective projection, **depth buffering**, surface
   normals, three-axis rotation — `rendering/mesh_renderer.py`:
   perspective divide, backface culling, area-weighted smooth
   vertex normals, yaw/pitch/roll rotation matrices, and a true
   per-pixel z-buffer (`rendering/_zbuffer.c`, compiled on demand
   via cc + ctypes; identical pure-numpy fallback in the same
   module).  Depth stored as w = 1/(cam_dist - z), larger wins;
   colour Gouraud-interpolated perspective-correctly.  Verified:
   shuffled mesh order and reversed triangle order render
   pixel-identical (impossible under painter sort); C and numpy
   paths agree to max diff 1/255; clay back view (yaw 170,
   pitch 25) occludes correctly.
3. Actual geometry for nose / eye sockets / cheeks / jaw / mouth —
   feature-field displacement on the mesh plus eyeball/iris/lid,
   ear, hair, hat, scarf, bust meshes; see clay/wireframe sheets.
4. Expression morphs + lip-sync visemes — `FaceState`,
   `EXPRESSIONS` (7), `VISEMES` (rest/MBP/A/E/I/O/U/FV/closed),
   `compose()`; jaw rotation + mouth cavity/teeth/tongue.
5. XSX painterly colour kept, geometry not hidden — amber key /
   cyan rim / blue ambient in `painterly` mode, plus `clay`
   (uniform albedo, neutral key) and `normals` (normal->RGB)
   modes and a visualised depth buffer in the clay sheet.
6. Detective is a preset, engine not locked to him —
   `presets/detective.py` data only; ALT_GIRL preset proves reuse.
7. Phase 7 isolated until proof passes — no film integration.

Proof deliverables (`output/final/`):
`head3d-sheet-v7.png` (16 cells incl. alt preset),
`detective-head3d-hero-v7.png` (1080x1350),
`head3d-wireframe-v7.png` (head-only + full character,
front/three-quarter/profile, clay + wireframe),
`head3d-axes-v7.png` (independent yaw -90..90 / pitch -30..30 /
roll -30..30, other axes held at 0),
`head3d-expressions-v7.png` (7 expressions + blink),
`head3d-visemes-v7.png` (9 visemes + smile/A compose, closer
framing), `head3d-clay-v7.png` (clay front/3-4/profile, normals,
depth buffer, back-view occlusion),
`head3d-vs-v69-v7.png` (v6.9 2D vs v7 3D front/three-quarter/
profile at nominally matching angles; v6.9 closeup sheet has no
front cell, so front-left is the v6 r3 front/neutral cell, same
2D rig, labelled on the sheet),
`head3d-turntable-v7.mp4` (1080x1920, 30 fps, 8 s: labelled yaw
sweep, pitch, roll, settle; silent),
`head3d-speaking-v7.mp4` (1080x1350, 30 fps, 6.5 s: separate
speaking proof driven by `story/episode.py` dialogue data,
viseme label burned in; silent, shapes only, no audio claim).
Review ZIP: `xsx-studio-v7-gptweb.zip` (all source modules +
README + proof sheets/hero; the two MP4s are delivered
separately so motion can be inspected, and are regenerable).

### Architecture map (GPTWeb separation)

| Layer | Where | Owns |
|---|---|---|
| Engine Core | `core/` (renderer, camera, timeline, layer_manager, color_pipeline, cli) | 2D canvas/transforms, framing, keyframe time, grade, command dispatch |
| Character Presets | `presets/` | data only: proportions, colours, wardrobe per character |
| Rig System | `rig/face.py` (+ morph application in `character/head3d.py`) | FaceState, expressions, visemes, compose contract |
| Animation Clips | `animation/` (walk_cycle, head_motion, head3d_motion, hand/envelope actions, film, head3d_proof) | tracks, blink/dialogue timing, clip + proof renders |
| Physics | `physics/` (verlet, cloth_solver, wind, collision) | coat/scarf cloth simulation |
| Rendering | `rendering/` (mesh_renderer + _zbuffer.c, painterly, materials, lighting, shadows, halftone, compositing, city) | depth-buffered 3D, painterly 2D pipeline |
| Scene System | `scene/noir.py` (+ backdrop builder in animation/head3d_motion.py) | reusable environment kits, parameterised signs/weather |
| Story / Episode Scripts | `story/episode.py` | episode data: preset, dialogue viseme list, expression segments, signs |

Character geometry builders live in `character/` (head3d, head,
hands, body, coat, scarf, skeleton, face_rig) as engine systems;
they take preset parameters and contain no story assumptions.

### Engine layers (this is NOT a one-story build)

XSX Studio is a reusable code-animation engine for many stories,
characters and episodes.  Three layers, strictly separated:

1. **Engine** (`character/`, `rendering/`, `animation/`, `core/`,
   `physics/`): character-agnostic systems.  No story, episode or
   named-character assumptions live here.
   - `character/head3d.py` — parameterised 3D head: ring/loops mesh
     sculpted by an analytic feature field (brow, sockets,
     cheekbones, nose bridge/tip/wings/nostrils, lips, chin, jaw,
     ears, neck), eyeball/iris/lid geometry, hair cap, generic
     wardrobe kit (hat/scarf/coat bust), expression + viseme rig
     (`FaceState`, `EXPRESSIONS`, `VISEMES`, `compose()`).
   - `rendering/mesh_renderer.py` + `rendering/_zbuffer.c` —
     software 3D renderer: perspective projection, backface
     culling, true per-pixel depth buffer (C accelerator with
     identical numpy fallback), smooth vertex normals, Gouraud
     shading (amber key / cyan rim / blue ambient, wrap light,
     Blinn specular), clay/normals proof modes, wireframe overlay,
     grain/vignette finish.
   - `animation/head3d_motion.py` — generic timeline helpers:
     keyframe `track()`, blink train, dialogue viseme track
     (`viseme_at()` over a `(time, viseme)` list), proof renders.
   - Earlier v6 systems remain engine too: 2D face/hand rigs,
     coat/scarf verlet physics, painterly pipeline, walk cycle,
     envelope action, city/compositing.
2. **Character preset** (`presets/`): data only.  A character is a
   `CharacterParams` (proportions: head width/length, cranium,
   forehead slope, brow, cheek/jaw/chin, eye spacing/size, nose
   length/width/projection, mouth width/height, lip fullness, ear,
   neck, hairline/volume, colours, stubble) plus a
   `WardrobeParams` (hat/scarf/coat toggles, colours, hat tilt).
   `presets/detective.py` holds preset #1 (the detective, long
   tapered face from the v6 decision) and `ALT_GIRL`, a proof that
   the same code builds a different character with zero engine
   changes (see the ALT PRESET sheet cell).
3. **Scene / story** (`scene/`, `story/`): supplies what the
   engine must never hardcode — which presets appear, wardrobe per
   scene, backdrop signs/colours (`noir_backdrop(signs=...)`),
   camera framing, pose/expression keyframes, and the dialogue
   viseme track timed to narration.  `story/episode.py` holds the
   Episode dataclass + the speaking-proof data as the seed format.

**New character:** copy a preset, change proportions/colours/
wardrobe, render the sheet.  No engine edits.
**New story/episode:** write a scene script that imports presets,
places them in a backdrop, and drives `pose_character()` /
`compose()` with its own tracks and dialogue list.

### Future reusable layers (named, not built yet)

Character builder UI/presets library, wardrobe kit expansion
(coats, dresses, uniforms, props), city/scene kit expansion
(interiors, weather), camera/timeline system (shots, cuts,
easing), dialogue/lip-sync pipeline (script -> viseme track ->
audio sync), front/three-quarter walk, painterly stroke-field
shading over the mesh.  Each lands as engine + preset/scene
data, never story-locked code.

### v7 honest limits

Stylised graphic-noir 3D, not Arcane-level and not photoreal.
Gains vs the v6.9 2D face: true yaw/pitch/roll with consistent
geometry at every angle, blink/gaze, expression morphs and
lip-sync visemes (A/E/I/O/U/MBP/closed) with jaw rotation and
mouth cavity/teeth — the things the 2D landmark morph could not
do.  Worse than v6.9: surface is smoother/toy-like (Gouraud planes
+ procedural albedo vs hand-tuned painterly 2D); eyes read
button-like and blink still shows iris discs instead of clean
lids; expressions are subtle at phone size; O/U visemes barely
round/open compared with A/E/I; mouth shadow can read
moustache-like from the front; clay view shows horizontal ring
banding at the mouth, a disc-like ear, flat cheek planes and a
pointy profile nose; hair is a cap that ends mid-head at the
back, scarf wrap is a torus, neck is long, coat bust is a dome.
Depth buffering itself is verified (order-independent renders,
clay back-view occlusion, depth-buffer sheet cell); the remaining
gap is sculpt/shading quality, not pipeline correctness.  Next
quality step: eyelid-fold + socket sculpt, stronger O/U lip
morphs, forehead/cheek planes, then a painterly stroke-field
shading pass over the mesh.  Not claiming visual approval —
that verdict is GPTWeb's / the owner's.
`detective_v5.py`, v6.9 outputs and Part 1 untouched; procedural
Python only, no AI images/textures, no external 3D assets.

## v7.1 + Stages A-G (2026-12-24, continuous directive)

Stage A head refinement: spherical eyelid patches (blink clean, no
iris), seated eyeball/deeper socket, nose bridge/tip/alar/nostril/
columella, lip tube geometry (O/U round ring, E/I wide, MBP
pressed, no moustache shadow), wider/shorter detective proportions.
Topology: 150 density-warped sampled rows x 120 front-warped
columns + local lid/lip patch topology. Historical correction:
v7 sampling was 92 base + 46 feature = 138 sampled rows.
Stages B-G: head seated on parameterised body (character/body3d.py),
second preset proof, reusable clips (animation/clips.py), 3D street
scene (scene/street3d.py), 12s silent demo. Run: `python3 main.py
v71` (all proofs+videos) or `python3 main.py demo`. Full honest
stage report: DEVELOPMENT_LOG.md. Reviewer package:
GPTWEB_HANDOFF.md + xsx-studio-gptweb-handoff.zip. Visual approval
not claimed.

## v7.2 Cycle 2 (2026-12-24)
Stage C2 body anatomy (~7 heads, masses, muscle-profile limbs,
3-phalanx grip hands, IK planted feet with ground lock, verlet
coat skirt + scarf ribbon), painterly stroke-field shading over
the mesh (rendering/stroke_field.py, clay proof beside it), and
Stage F2 street (readable neon letter geometry HOTEL/BAR/JAZZ,
rain mesh, light pools, depth fog). Run: `python3 main.py v72`.
Outputs: character-sheet-v7-2, hand-sheet-v7-2,
stroke-field-sheet-v7-2, detective-stroke-hero-v7-2,
scene-sheet-v7-2, detective-walk-v7-2.mp4. Detail + honest
limits: DEVELOPMENT_LOG.md Cycle 2 section. No Part 1 film
integration until reviewer verdict; v5/v6.9/v7/v7.1 preserved.
