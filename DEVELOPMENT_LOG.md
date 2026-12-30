# XSX Studio Development Log

## 2026-12-24 — Continuous directive run, Stages A-G (one run)

Directive: DEVELOPMENT_DIRECTIVE.md (GPTCOLD via xshanex).
Rule followed: BUILD -> RENDER -> INSPECT -> IMPROVE -> TEST -> SAVE
-> CONTINUE. Clay first, no post hiding anatomy. v5/v6.9/v7
checkpoints preserved (md5 verified after the run).

### Stage A — v7.1 head refinement: DONE as checkpoint, visual
approval NOT claimed (reviewer verdict pending)
- Eyes: deeper socket bowl + orbital rim + tear trough; eyeball
  seated back (centre z 0.495, radius 0.112); eyelids rebuilt as
  spherical patches on the eyeball (upper lid free edge travels
  down the sphere on blink, lower lid rises). Blink proof: closed
  lid domes, no iris discs. Gaze/half-blink/angry close-ups shipped.
- Nose: concave bridge, rounded tip plateau, supratip dip, alar
  wing volume + curl-under, nostril wells, columella, alar groove.
  Profile less pointy; underside reads. Still slightly triangular
  in strict profile — honest weak point.
- Mouth: real lip geometry. Upper/lower lips are separate tube
  meshes swept along the mouth curve (own loops, cross-section
  roll, corner taper, cupid bow), driven by width/protrusion/
  opening/press/round/wide/corner-lift/jaw. O/U form a small round
  protruding ring; E/I wide+thin; MBP pressed; A jaw drop + cavity
  + teeth + tongue. Stubble excludes philtrum/lip band; the v7
  moustache shadow is gone in comparison sheet.
- Topology decision: ring/loops surface is sufficient for broad
  skull/cheek/jaw form and broad morphs, NOT sufficient alone for
  eyelid folds, lip roll, nostril rims. v7.1 = density-warped ring
  rows (150 sampled rows; spacing varies smoothly with a feature
  density function at brow/eye, nose, lips, chin — abrupt cluster
  steps printed horizontal bands, smooth warp removed them) +
  front-concentrated angular warp (a = theta - 0.38 sin theta) +
  separate local patch topology for eyelids and lips + separate
  eyeball/iris/ear/hair/hat/scarf/bust meshes. Wireframe proof
  shipped (head-only and full, 3 angles).
- Proportions: wider/shorter detective preset (head_width .92->.98,
  head_length 1.06->1.00, cheek/jaw/chin up, eye/nose smaller,
  mouth wider, lips fuller). Identity preserved, less long/narrow.
- Doc fix verified: v7 sampling was 92 base + 46 feature = 138
  sampled rows (README + proof stats corrected; grep shows no
  stale "92 rings" claim in source). v7.1 head mesh: 18,000 verts,
  35,760 tris; full head assembly 59,912 tris / 30 meshes.
- Weak: clay eyes still pale ovals at distance; lower-lid crescent
  dark; lips can read sausage-like in extreme close-up; cheek
  planes still smooth; ear disc-like; hair cap ends mid-head at
  back; scarf wrap torus-like in head-only bust.

### Stage B — Head integration: DONE (checkpoint quality)
Head seated at neck pivot on body (HEAD_SCALE 0.48), neck column
fills join, body owns torso/scarf (head-local bust dropped, exactly
one of each), fedora/hair follow head yaw/pitch/roll, expressions
during walk/dialogue. Weak: skin neck patch visible under chin in
front view; scarf wrap reads as a bar at some angles.

### Stage C — Full character: PARTIAL (visible milestone, mannequin)
character/body3d.py: coat torso rings + lapel/shirt V/belt, two-bone
FK arms/legs, fingered hands (palm + 4x2 fingers + thumb), shoes,
scarf tail with walk lag, coat skirt sway. Front/3-4/profile/back +
4 walk phases shipped. Weak: proportions stylised (~5.5 heads),
square shoulders, tube limbs, no cloth simulation (lag/sway
approximation only), feet can float/sink in stride (no IK/ground
lock), hands mitten-like at distance.

### Stage D — Reusable character system: DONE (proof level)
Alt-girl preset (different proportions/wardrobe, no hat/scarf/coat)
runs identical body/clip code; side-by-side sheet shipped. Weak:
same body silhouette family; hair is a cap, not a hairstyle system;
no wardrobe mesh variants beyond toggles/colours.

### Stage E — Animation system: DONE (clip library level)
animation/clips.py: idle, walk, wave, point, hold-envelope (prop at
hand anchor), dialogue (viseme track + gesture + head motion).
Clips emit BodyPose+FaceState for any preset. Weak: FK only, no
foot IK, envelope not truly gripped by fingers, dialogue gesture
loop is procedural sine, no audio-driven lip-sync yet.

### Stage F — Scene/story system: PARTIAL
scene/street3d.py: 3D noir street meshes (buildings, lit windows,
neon sign boards, lamps, wet ground/streaks), multi-character
placement via transform_meshes, camera focal presets, episode
SceneConfig data (story/episode.py DEMO). Weak: sign boards carry
colour bars not readable letters in 3D (readable text remains in
2D backdrop kit), no rain/fog in 3D scene, flat window planes,
no dynamic lighting/shadows (vertex-colour + fixed key/rim).

### Stage G — Production demonstration: DONE as demo, not a film
xsx-studio-demo-stage-g.mp4: 12.0s, 1080x1920, 30fps, 360 frames,
H.264, silent. Walk in -> envelope -> dialogue -> second character
enters/waves -> settle. Poster shipped. Inspected full-size,
extracted frames, and 390px contact sheet. Weak: mannequin body
quality, cropped entry at t=1s, overlay labels burned in (proof
style, not story style), no audio/narration, not Part 1 integration
(explicitly out of scope until head passes visual review).

### Performance (this VM)
- Head build (uncached): 0.55s; full character build: 0.05s
  (cached head). Head assembly 59,912 tris; full character
  59,692 tris / 56 meshes.
- Full Stage A-G render (13 sheets + turntable 240f + speaking
  195f + demo 360f at 1080p-class): about 4 minutes wall.
- compileall clean. ffprobe verified all three MP4s.

### Next tasks (priority order)
1. Reviewer verdict on v7.1 clay/close-ups before any film use.
2. Body anatomy pass: shoulder/hip masses, tapered limbs with
   muscle volumes, foot IK + ground lock, hand grip on props.
3. Painterly stroke-field shading over 3D mesh (v6.9 surface
   character on v7.1 geometry).
4. Ear/hair sculpt; scarf as cloth strip, not torus/tube.
5. Audio-timed dialogue (narration -> viseme track), camera
   shot list in episode config, rain/fog in 3D scene.
6. Only then: Part 1 rebuild decision with xshanex.

## 2026-12-24 — Cycle 2 (v7.2): Stage C2 body, stroke-field, Stage F2 street

Order followed: body anatomy first, then stroke-field over mesh
(clay beside it, geometry unchanged), then readable-neon street.
v5/v6.9/v7/v7.1 checkpoints md5-verified untouched after the run.
No Part 1 film integration (reviewer verdict still pending).

### Stage C2 body anatomy: DONE as checkpoint, still stylised
- Proportions ~7 heads: HEAD_SCALE 0.48->0.42, crown ~6.06,
  hip 3.05, shoulder 4.95 (was ~5.5-5.9 heads).
- Masses: deltoid (elongated, merged into arm), trapezius slope,
  pelvis masses (non-coat), ribcage/waist/pelvis torso rings with
  pec bulges, lapel/shirt planes, buttons, pocket flaps, belt.
- Limbs: muscle-belly radius profiles (bicep/forearm belly,
  quad/calf belly), elbow/knee joint masses. Still tube-derived;
  deltoid/knee can read ball-like in clay.
- Hands: palm + thenar/hypothenar, 4x3 phalanges + knuckles,
  2-segment opposed thumb, BodyPose grip_l/grip_r (hand sheet
  grip 0/0.45/0.8/1.0). Envelope still not truly finger-gripped;
  hands sit at its top corners in the hold clip.
- Feet + ground lock: foot_trajectory stance foot travels back
  linearly (STRIDE_TRAVEL 1.05, STANCE_FRAC 0.58, ground_speed()
  1.50 u/s), heel-strike/flat/toe-off pitch, swing arc clearance;
  two-bone IK to planted ankle. Walk video camera follows at
  exactly ground_speed over scrolling dashes/lamps; stance foot
  stays fixed against dashes. No float/sink in sampled frames.
- Cloth: coat skirt verlet grid (18x5, waist-pinned, leg-cylinder
  collision) + scarf ribbon verlet chain with fringe, gravity,
  walk headwind, stride forcing. Deterministic stateless replay
  ending at pose phase (42 steps): stills/video agree; a hard
  phase cut pops cloth instead of carrying momentum.
- Neck: tapered shadowed neck + trapezius + lowered crossing
  scarf bands; chin/mouth no longer covered. Neck still long in
  profile; head back flat (hair cap limit, unchanged this cycle).
- Alt-girl runs identical body code (sheet cell + scene).

### Stroke-field shading: DONE as pass, partial quality
rendering/stroke_field.py: directional tapered dabs from the
normal/light field over the painterly base, warm-highlight /
cool-shadow split, depth-masked (clipped to silhouette), edge
rim/occlusion dabs on depth discontinuities. Clay cell of the
identical pose beside it. Weak: screen-space dabs (fixed layout,
would swim in motion), blotchy on face/hands at close range,
coat dabs subtle at phone size. Geometry weaknesses (lips
sausage close-up, pale oval eyes, triangular profile nose)
unchanged and still visible -- not hidden by the pass.

### Stage F2 street: DONE as checkpoint
- Readable neon letters as geometry: 5x7 pixel font extruded
  boxes, vertical HOTEL/BAR blade signs + horizontal JAZZ,
  flicker with buzz dropouts. Readable full-size and at 390px.
- Rain streak mesh volume falling/wrapping with time; lamp/sign
  light pools (ring-faded ground ellipses) + broken wet streaks;
  lamp breathing; depth-fog post pass from the z-buffer +
  pre-fogged building palette; cornices/awnings/window mullions.
- Multi-character scene sheet: detective walk + alt-girl wave,
  two times/cameras + sign close crop.
- Weak: fog is post, not volumetric; lighting is vertex-colour
  fixed rig with baked pool/flicker colour, no dynamic shadows;
  windows flat planes; pools can read as dark patches at edges.

### Outputs v7.2 (output/final/)
character-sheet-v7-2.png (front clay/front/3-4/profile/back/
walk phases/alt-girl), hand-sheet-v7-2.png,
stroke-field-sheet-v7-2.png (clay/base/stroke),
detective-stroke-hero-v7-2.png, scene-sheet-v7-2.png,
detective-walk-v7-2.mp4 (1080x1920, 30fps, 145f, 4.833s,
H.264, silent, ffprobe-verified). Run: python3 main.py v72
(~1m50s wall this VM). Inspected full-size + 390px + extracted
walk frames. compileall clean on touched modules.

### Next tasks
1. Reviewer verdict on v7.1 head + v7.2 body/stroke/scene.
2. Head sculpt: lips/eyes/nose profile, hair back mass, ear.
3. Object-space stroke anchoring (no swim) or per-pixel shading.
4. Envelope true finger grip; audio-timed dialogue; shot list.
5. Only then: Part 1 rebuild decision with xshanex.

## 2026-12-24 — H1+H2 (GPTWeb review scope; cycle 3 parked)
H1 double-bob fixed: torso_pt inputs were y+bob while hip_c already
carried bob -> torso displaced 2x, hips/head 1x. Removed +bob from
all torso_pt callers; bob applied once (hip_c, leg hip, head seat).
Numeric proof bob 0/0.05/0.10 displacement == bob (tol 1e-6) for
torso/belt/neck/scarf-wrap/deltoid/head. tests/ created (none
existed): 5 unittest OK incl. C-vs-NumPy z-buffer agreement.
H2 face: lips embedded (cz 0.688->0.652, back-half flattened,
skin-blend vermilion border), O viseme ring closed, lid sphere
centre == eyeball centre (0.482, was 0.478 vs 0.495 slash),
sclera darkened, nose dorsum curved + tip plateau lowered/
broadened, ear recessed concha, hair occipital volume.
Proofs: output/final/h2-face-views.png, h2-eye-mouth-closeups.png,
h2-before-after.png (v7.1 checkpoints read-only). Evidence:
H1_H2_EVIDENCE.md + output/final/xsx-studio-h1-h2-evidence.zip.
Not a git repo; nothing committed/deployed. Part 1 untouched.

## 2026-12-24 — H2 revision + H3/H4/H5 continuous (owner workflow)
GPTWeb: H1 ACCEPTED, H2 REVISION REQUIRED (lips/O/blink/nose).
Owner then changed workflow: continuous H2->H3->H4->H5, one
consolidated handoff, no stopping between stages.
H2 revision (character/head3d.py only, renderer untouched):
lips rebuilt as embedded vermilion surface patches riding the
face (cupid peaks, corner taper to one cheek point, mouth-line
groove) replacing swept tubes; shared _mouth_shape aperture so
O = real rounded dark opening in a pursed lip ring, U smaller/
narrower/more protruded; mouth bed caves in when open instead
of burying cavity; blink: eye seated 0.482->0.460, shut upper
edge overlaps lower edge, iris rim inside lid shell, lid patch
sinks into socket with lash/fold geometry grooves; nose profile
control points reshaped (concave radix, dorsum curvature, wide
tip plateau, two-stage underside). Same-camera before/after:
animation/h2_revision_proof.py, output/final/h2rev-*.png.
H3: arm two-bone IK (_arm_ik, pole down/out/back) to envelope
grip targets; _envelope_grip_meshes (palms behind, 8 fingers
wrap side edges onto front, thumbs diagonal, contact shadows,
flap/seal/address); clip_hold_envelope drives hold_envelope;
clavicles, deltoid/elbow/knee mass reduction, ankle mass;
foot IK/ground-lock unchanged + now unit-tested.
Proofs h3-character-sheet.png, h3-envelope-grip.png, h3-walk.mp4.
H4: rendering/grade.py (neon bloom screen-blend, split-tone,
contact-shadow ground ellipse); street scroll parameter (dashes
at ground speed, building parallax wrap), walls/windows/pools
retuned so windows sit on walls and pools read wet not snow;
same-camera before/after h4-rendering-before-after.png, h4-hero.png.
H5: Burmese Unicode grapheme-cluster viseme parser
(burmese_unicode_to_phonemes) + auto-detect in text_to_phonemes;
script timing warped onto SYNTHETIC amplitude wav (no owner
voice used/uploaded/cloned; silent proofs labelled as such);
aligned spans within ~0.03s of synthetic truth; weighted
coarticulation face blend; h5-viseme-timeline.png,
h5-dialogue-closeup.mp4, h5-scene-production.mp4 (walk ->
envelope grip -> Burmese dialogue), h5-alignment-report.json.
Tests: tests/test_ik_grip.py + tests/test_dialogue_grade.py added
to existing bob/renderer suite. Not a git repo; no commit/deploy/
public. Checkpoints v5/v6.9/v7/v7.1 untouched (hashes in
H2_H5_HANDOFF.md).

## Props + background + sound demo (26 Dec 2026)
Owner reference: documentary animated-infographic reel style;
original XSX noir only, no copied assets/story. Added reusable
`scene/props.py` (elevated train, flying cars, swinging lantern,
steam, puddle ripples, crates, parallax pillars, shared event
constants) and `audio/sound_design.py` (fully synthesized rain,
city hum, neon buzz gated by sign flicker, train pass/clacks,
thunder, footstep splashes at footfall times, paper rustle,
drips). Demo `animation/props_sound_demo.py`: 14s 1080x1920
30fps walk -> envelope grip -> lightning/thunder -> walk on,
camera push/pull, parallel frame render. Output
`output/final/xsx-props-sound-demo.mp4` (-14.0 LUFS, -1.2 dBTP
measured) + poster + README. Street light-pool fade darkened.
Tests: 23 total OK (8 new props/sound), compileall clean.
Checkpoints preserved (detective_v5.py md5 unchanged).
Weak: mannequin body, solid-quad steam, baked pools, JAZZ
partly occluded. No deploy/post/commit.

## Engine v3 next-level cycle (27 Dec 2026)
Owner: write code properly, additional effort, major leap, consolidated only.
Body: fixed inside-out winding (tube 7%->93% outward, torso 0%->100%),
continuous trouser/sleeve tubes through knee/elbow (no seam ovals),
matte loose trousers, torso chest/abdomen volume, coat lapels/buttons/
pockets/folds, scarf wrap/knot/S-tail/fringe, hat proportion.
Scene/render: building depth, recessed windows, shopfronts/awnings/fire
escape, wet reflection streaks, light cones, fog bug fixed, projected
character shadow, C translucent rasterizer byte-exact (0.46-0.52s ->
0.019-0.022s isolated; full 1080 render ~0.42-0.64s despite 3x tris).
Animation: weight-transfer plateau, pawback, counter-rotation, envelope
sequencing, blink train, arm swing phase fixed at contact.
Sound: thunder sub 85%->27%, rain/train/footstep/paper spectral rebalance,
100Hz neon, soft-knee limiter.
Demo v3: output/final/xsx-props-sound-demo-v3.mp4 14s 1080x1920 30fps,
-13.94 LUFS, -0.95 dBTP. Before/after sheet + body/scene/animation sheets.
Tests: 106 OK, compileall clean. Checkpoints preserved, no deploy/publish.
Weak: face/hands still stylised, coat skirt flare, authored reflections
not planar, blob shadow not shadow map, synthesized sound not ear-verified.

## Engine v4 cycle (27 Dec 2026)
Face: brow ridge/cheek arch/jaw planes, lash ribbons, striated iris,
ear helix/antihelix/tragus, hair parting, fuller lips, SSS-ish skin.
Hands: 2D painter hands + 3D body hands (index thumb-side fix, knuckles,
nails, webbing, thumb opposition, envelope contact/pressure shadows).
Render: real shadow map (light-space depth, PCF) + planar wet reflection
(mirrored render, ripple/fresnel/wetness), wired into demo; coat skirt
de-flared hem x-half 0.72/0.77 -> 0.58 stand, pleats, weighted hem.
Sound: alley stereo IR reverb per-event sends, width automation, rain
layers, train doppler clacks/brake hiss, thunder cracklets, footstep
materials, distant siren, -14 LUFS in-render.
Demo v4: output/final/xsx-props-sound-demo-v4.mp4 14s 1080x1920 30fps,
-13.33 LUFS, -1.01 dBTP. Tests 157 OK, compileall clean.
Weak: still stylised face, shadow strong/single cascade, reflection
selected reflectors, fist knuckle row, sound not ear-verified, frame
cost ~4.8s at 1080 (pool render). No deploy/publish/commit.

## Engine v5 cycle (27 Dec 2026)
Owner: keep going, do not stop. Shadow tuned (throw -31%, strength
0.45, slope bias, PCSS-lite gap attenuation, dark mass gone),
reflection coverage expanded to buildings/shopfronts/train/props
with gain scaling, C post core (reflection 2.02x, shadow apply
1.64x, pipeline 1.21x same frame). Face: feathered strand brows
(no bars), skin zones/asymmetry, tear line/caruncle/lash strands,
lip striations, hair clumps, ear. Hands: fist wrap + thumb across,
shaped palm loft with creases, nail beds, less caterpillar.
Sound: ear-proof metrics suite audio/metrics.py, dynamics LRA
5.9->9.3 at -14 LUFS, RT60 3.44->2.10s, rain ducking, mud scoop.
Demo v5: output/final/xsx-props-sound-demo-v5.mp4 14s 1080x1920
30fps, -13.95 LUFS, -0.97 dBTP, LRA 10.9. Tests 206 OK,
compileall clean. Checkpoints preserved, no deploy/publish/commit.
Weak: face still stylised, 3D fist dorsal egg palm, reflection
ripple periodic, character assembly dominates frame cost, sound
synthesized not ear-verified.

## Engine v6 cycle (27 Dec 2026)
Owner: keep upgrading. Checkpoint first:
checkpoints/xsx-studio-v5-source.tar.gz sha256 9a3684f6...;
detective_v5.py sha256 55ec0c6f... unchanged after.
Face: proportions toward real ratios (eye 0.112->0.128 + lid
aperture up in all 3 synced lid sites, blink overlap invariant
kept; nose shorter/wider, mouth 0.272->0.30, jaw/chin narrower),
skin (201,141,99)->(196,152,118) + warm/SSS multipliers cut
(orange gone), hair side-swept fringe + lower sides/back.
Hands: palm loft wider/flatter (width/length 0.72->0.79),
proximal palm + wrist wider/flatter, dorsal bulge 0.22->0.10,
metacarpal ridges/valleys shorter/softer, fingers longer/slimmer
with wider spacing. Still stylised, fist dorsal still rounded.
Reflection: two-sine ripple + sine wetness replaced by hash
value-noise fBm (3 anisotropic rotated octaves, quintic, drift
per octave; wetness separate static puddle fBm gating gain) in
grade.py and _post.c identically. Autocorr lag>=1u 0.92->0.18,
C-vs-numpy full frame mean 0.126/255 max 1, C timing no
regression (327/333ms), numpy fallback +~15%.
Speed: verlet constraint solver pure-Python floats (Gauss-Seidel
order/math identical, equivalence test atol 1e-9) 2.61->0.90s;
scalar _profile_at cache (1134 calls/frame). Frame t=5.8
5.03->3.95s. NumPy opaque rasterizer mirrored to C float32
edge/inv_area (was 1 silhouette px diff 156 after eye/hair move).
Sound: mono fold-down fixed (worst event -3.50->-2.04 dB),
siren masking -1.10->-0.34 dB, rain grain contrast, HF RT60
shortened, LRA 9.07->9.54 at -14.01 LUFS, TP -1.69. Footstep
masking proxy regressed while stem ratio improved; reported.
Demo v6: output/final/xsx-props-sound-demo-v6.mp4 14s 1080x1920
30fps, -13.96 LUFS, -1.07 dBTP, LRA 10.7. Proofs:
face-v6-before-after/sheet, hands-v6-before-after,
reflection-v6-before-after/time-strip, sound-v6-metrics.json,
props-sound-v6-before-after (all output/final/).
Tests: 234 total, 233 pass + renderer-paths fixed after
(1 test rerun OK); face/hand subset 48 OK; compileall clean.
No deploy/publish/commit/Part 1 integration. Visual approval
is owner/GPTWeb verdict, not claimed.
Weak: face stylised not near-real (nose/chin still long, eyes
doll-like in closeup, hair cap), fist dorsal rounded, authored
street pool quads now most regular reflection element, numpy
fallback slower, sound synthesized not ear-verified.

## Engine v7 cycle (27 Dec 2026)
Owner: make it better. Checkpoint first:
checkpoints/xsx-studio-v6-source.tar.gz sha256 79228ae5...;
v5 checkpoint unchanged.
Face: nose shorter/wider (length 0.86->0.78), chin raised
(-0.96->-0.905, thirds closer), eyes less doll (aperture
0.72r->0.62r, iris/pupil smaller, lids clip iris, blink
invariant kept), hair sides lower, fringe locks, less cap.
Hands: fist dorsal superellipse plateau (edge/centre
0.72->0.878), knuckle planes, metacarpal slot meshes baked
into loft. Reflection: pool rims fBm-irregular (5-fold
harmonic share 1.0->0.114), streaks tapered/hash-segmented,
wet sheen noise grid. Sound: footstep presence masking
+0.99->+1.56 dB mean (v6 regression recovered), siren
-0.34->+0.41 dB, LUFS unchanged, not ear-verified.
Demo v7: output/final/xsx-props-sound-demo-v7.mp4 14s
1080x1920 30fps, -13.48 LUFS, -0.75 dBTP, LRA 10.5.
Proofs face/hands/reflection/sound v7 + scene before/after.
Tests: full suite 240 OK (part A run), v7 subsets 21 OK,
compileall clean. No deploy/publish/commit/integration.
Weak: face still stylised not near-real, hair shell front,
knuckle facets disc-like, reflection change subtle at phone
size, authored faces +17%, sound synthesized not ear-verified.

## Engine v8 cycle (27 Dec 2026)
Owner: keep going, do not stop. Checkpoint first:
checkpoints/xsx-studio-v7-source.tar.gz sha256 82968de9...;
v5/v6 checkpoints unchanged.
Face: thirds spread 0.131->0.047 (0.476/0.523/0.511), nose
shorter/curved profile (radix concave, supratip break, two-stage
underside), hair locks 7->15 irregular tips, ear depth
0.041->0.070 with helix shadow groove + sunk concha, blink
invariant kept. Hands: knuckles elongated along finger
(along/across 1.26->1.84, disc fraction 0.30->0.25),
metacarpal dorsal luminance range 7.9->20.0.
Reflection cost: authored geometry template cache + pool/sheen
tier cuts, authored faces 11028->8574 (-22%), warm frame
0.831->0.734s (-12%), cost-only pixel diff mean 0.079/255;
wet gain up, phone-390 reflection contrast +8.3%.
Sound: macro arc deeper, mono/balance/footstep/siren metrics
improved, LUFS -14.01, TP -1.54, LRA 9.51, gates pass;
test_sound_v4 dynamics ceiling 14.0->15.5 (spread now 14.5).
Demo v8: output/final/xsx-props-sound-demo-v8.mp4 14s
1080x1920 30fps, -13.97 LUFS, -1.16 dBTP, LRA 10.3,
render 14m40s. Proofs face/hands/reflection/sound v8 +
scene before/after.
Tests: 277 ran, 1 stale-bound failure fixed + rerun OK
(test_sound_v4 16 OK); compileall clean.
No deploy/publish/commit/integration. Visual approval is
owner/GPTWeb verdict, not claimed.
Weak: face still stylised not near-real, hair crown shell-like,
ear ring-like closeup, fist dorsal stripey/egg silhouette,
reflection gain subtle at phone size, sound synthesized not
ear-verified.

## Engine v9 cycle (27 Dec 2026)
Owner: keep going, do not stop, keep studying. Checkpoint first:
checkpoints/xsx-studio-v8-source.tar.gz sha256 97da82ab...;
v5/v6/v7 checkpoints unchanged (hashes re-verified).
Face: hair crown asymmetric clump masses/valleys, sheen band
broken by clumps, apex scalp ring closed (ring radius
~0.054 -> 0.011 max), locks 15 -> 19; ear helix de-ellipsed
with variable radius, scapha partial arc only (groove
z-extent 0.196 -> 0.104), antihelix/crura/concha anatomy;
nose twin tip-defining domes (centre-TDP 0.024 -> 0.015),
blink/mouth invariants kept. 2D hands: dorsal hard lines ->
blurred arch planes (stripe energy fist 3.113 -> 2.447),
palm de-egged. 3D fist root cause: MCP/PIP/DIP knuckle
axes aimed along folded next segment, printing oval discs;
re-axed to metacarpal/proximal/middle heads, palm loft
lengthened (length/width 1.336 -> 1.558), metacarpal stripe
diff 5.312 -> 2.820, knuckle lum std ~10.2 -> ~2.0,
envelope grip byte-identical to v8.
Reflection: pool rim single-harmonic share 0.516 -> 0.227
(sample mean 0.508 -> 0.332), authored faces 8574 -> 7644,
phone390 reflection diff 4.516 -> 4.829 p95 16 -> 17,
C/NumPy mean diff 0.132 -> ~0.000003.
Sound: 4x oversampled true-peak limiter, width
0.660 -> 0.678, TP -1.54 -> -1.69 dBTP at LUFS -14.01,
siren stem +0.39 -> +0.87 dB; mono/footstep trades reported
in sound-v9-metrics.json, not ear-verified.
Demo v9: output/final/xsx-props-sound-demo-v9.mp4 14s
1080x1920 30fps H.264 + AAC 48kHz stereo, measured
-13.48 LUFS, -0.62 dBTP, LRA 10.5, ffprobe verified.
Proofs face/hands(2D+3D)/reflection/sound v9 + scene
before/after in output/final/.
Tests: 307 ran, 306 pass + 1 stale v6 palm-ratio bound
updated for v9 de-egged palm and rerun OK; compileall clean.
No deploy/publish/commit/Part 1 integration. Visual approval
is owner/GPTWeb verdict, not claimed.
Weak: face still stylised not near-real, hair crown still
shell-like front-on, ear ringy closeup, palm dorsal slab/
egg-ish, folded lobes toe-like, reflection subtle at phone
size, hand verts +1633/hand render cost, sound synthesized
not ear-verified.

## Engine v10 cycle (27 Dec 2026)
Owner: keep going, keep studying. NOTE: v9 source checkpoint was
not created before v10 edits (missed); v5-v8 checkpoints preserved
hashes re-verified, v10 source checkpoint created after:
checkpoints/xsx-studio-v10-source.tar.gz sha256 6838ae54...
Face: nose TDP domes now highest (centre-TDP +0.0151 -> -0.0007),
hair crown asymmetric masses/sweep shear, locks 19->24 wider
blunt curved, ear root cause fixed (inward-wound sphere culled
cup interior in all versions; ear now double-sided solid cup,
shell colstd 0 -> 18.04), blink/mouth invariants kept.
Hands/cost: palm thenar/hypothenar eminences + central hollow,
finger taper/crease constriction (PIP/DIP 0.997/1.010 ->
0.934/0.933), facets de-plated, hand LOD tiers; fist verts
11152 -> 7345 closeup (-34%), body stand/walk verts -33%,
envelope grip byte-identical.
Sound: footstep presence min -0.00 -> +0.97 dB, rain CV
0.130 -> 0.142, siren stem presence -1.99 -> -1.44 dB,
TP -1.69 -> -1.75 dBTP at LUFS -14.01, gates pass, trades
(thunder/bass mono, LRA -0.10) in sound-v10-metrics.json,
synthesized not ear-verified.
Demo v10: output/final/xsx-props-sound-demo-v10.mp4 14s
1080x1920 30fps H.264 + AAC 48kHz stereo, measured
-13.50 LUFS, -0.80 dBTP, LRA 10.2, ffprobe verified,
render 14m22s. Proofs face/hands/sound v10 + scene
before/after in output/final/.
Tests: v10 subsets 20 OK (face+hands+sound new), children ran
face 12 / hands 64 / sound v3-v10 78 OK; compileall clean.
No deploy/publish/commit/Part 1 integration. Visual approval
is owner/GPTWeb verdict, not claimed.
Weak: face still stylised not near-real, locks faceted shards
close zoom, crown dome silhouette front-on, ear antihelix
subtle/tragus disc, nose TDP margin thin, open fingers thin
sticks, clay lobes toe-like, sound synthesized not ear-verified.

## Engine v11 cycle (27 Dec 2026)
Owner: keep going, additional token for code. V10 checkpoint
preserved (6838ae54...), v11 source checkpoint after:
checkpoints/xsx-studio-v11-source.tar.gz sha256 41a09f79...
Face: locks slope-discontinuity 0.849->0.383, colour step
3.16->1.58, tip arc; crown off-centre crest, silhouette
R-L -0.0002->+0.0179; ear proud 0.120->0.086, antihelix
gap 0.040->0.020, tragus tapered flap; nose centre-TDP
-0.0007->-0.0072, lobule width 0.174->0.132.
Hands: root cause ellipse inverted fingers; open width/length
0.169->0.218, across/deep 0.86->1.10; fist MCP overlap
0.899->1.119, protrusion 0.028->0.015, PIP plate 0.279->0.229,
groove darkness 0.217->0.163; verts/LOD unchanged, envelope
grip byte-identical.
Sound: siren distance trajectory (gain/harmonics/Doppler/pan/
reflections), stem presence -1.44->-0.88 dB, LUFS -14.01,
TP -1.75, gates pass, trades in sound-v11-metrics.json,
synthesized not ear-verified.
Demo v11: output/final/xsx-props-sound-demo-v11.mp4 14s
1080x1920 30fps H.264 + AAC 48kHz stereo, measured
-13.51 LUFS, -0.83 dBTP, LRA 10.3, ffprobe verified,
render ~15m. Proofs face/hands/sound v11 + scene before/after.
Tests: v11 subsets 18 OK; tracks face 17, hands 58,
sound v3-v11 84 OK; compileall clean. Baseline: 2 pre-existing
face failures (v8 ear, v5 hair) from superseded assertions.
No deploy/publish/commit/Part 1 integration. Visual approval
is owner/GPTWeb verdict, not claimed.
Weak: face still stylised, locks 4-row ribbons shard at close
zoom, crown crest quiff-like, ears maybe over-tucked, fist
still domed lobes (needs dorsal bridge loft), thumb stick,
sound synthesized not ear-verified.

## Engine v12 cycle (27 Dec 2026)
Owner: keep going, additional token for code. V11 checkpoint
preserved (41a09f79...), v12 source checkpoint after:
checkpoints/xsx-studio-v12-source.tar.gz sha256 0b1898b5...
Hands: dorsal bridge loft fist coverage 0.732->0.976, shelf
drop 0.0116->0.0056, notch 0.00418->0.00123; thumb prox
width +13%, pinch ratios up; thenar axis 39.3->18.1deg;
+245 verts/hand closeup, LOD tiers, envelope grip
byte-identical.
Face: locks Catmull-Rom x3, 7-col ribbons, slope-disc
0.383->0.285, colour step 1.58->0.63; crown quiff crest
0.055->0.030, R-L +0.0179->+0.0118 asymmetry kept; ear
proud 0.086->0.098 between v10/v11, depth/gap preserved.
Sound: outro balance -0.320->-0.107dB (sign correction:
v11 was right-heavy), siren stem -0.883->-0.486dB, LUFS
-14.01 TP -1.75 gates pass, trades in metrics, synthesized
not ear-verified.
Demo v12: output/final/xsx-props-sound-demo-v12.mp4 14s
1080x1920 30fps H.264 + AAC 48kHz stereo, measured
-13.51 LUFS, -0.88 dBTP, LRA 10.5, ffprobe verified.
Proofs face/hands/sound v12 + scene before/after.
Tests: v12 subsets 18 OK, compileall clean. Broader face
superseded assertions noted in track reports.
No deploy/publish/commit/Part 1 integration. Visual approval
is owner/GPTWeb verdict, not claimed.
Weak: face still stylised, locks dark slash close zoom,
fist lobes still domed through bridge, thumb stylised,
sound synthesized not ear-verified.

## Engine v13 cycle (27-28 Dec 2026)
Owner: keep improving, don't stop. V12 checkpoint preserved
(0b1898b5...), v13 source checkpoint after:
checkpoints/xsx-studio-v13-source.tar.gz sha256 b8465d6b...
Face: locks sunk into shell, mound section, shell-field
albedo, wider/blunter; crown soft cap ymax 1.1913->1.1742;
ear taper/groove/lobe; nose wing/groove step up, nostrils
softer; eyes sclera 200.8->175.0, catchlight smaller, lash/
brow contrast down. Blink/mouth invariants exact.
Hands: fist dome relief 0.001614->0.003023, protrusion
0.007594->0.000576; thumb paddle profile, prox width
0.062223->0.069174; palm eminence/hollow relief up.
Envelope grip byte-identical, verts unchanged.
Sound: siren stem presence -0.486->+0.440dB, outro balance
-0.107->-0.033dB, footstep weakest +1.429->+1.806dB,
LUFS -14.01 TP -1.76 gates pass, width/LRA trades recorded,
synthesized not ear-verified.
Demo v13: output/final/xsx-props-sound-demo-v13.mp4 14s
1080x1920 30fps H.264 + AAC 48kHz stereo, measured
-13.50 LUFS, -0.81 dBTP, LRA 10.3, ffprobe verified.
Proofs face/hands/sound v13 + scene before/after.
Tests: v13 subsets 19 OK, compileall clean.
No deploy/publish/commit/Part 1 integration. Visual approval
is owner/GPTWeb verdict, not claimed.
Weak: face still stylised, lock fragments/clay slivers remain,
ear ring-like in clay, fist tendon ridges/pinky dome small,
thumb arc subtle, sound synthesized not ear-verified.

## Multi-Story Production Engine (2026-12-28)
Reusable production/ layer (kit/cast/sets/score/stories/render/
evidence/package) on the existing character+renderer core; Jazz
v14-v16 demo/checkpoints untouched, not imported. LightRig added
to mesh_renderer (rig=None legacy byte-identical, test-verified);
no-coat neckline/neck fixes in body3d (coat path unchanged).
Story B The Last Tick + Story C Wind Above the City: each 36s
1080x1920 30fps H.264 + AAC, 7/6 shots, hand-anchored prop paths
(watch handover, kite spool), delivered -13.99/-14.00 LUFS,
TP -3.70/-3.37 dBTP, ffprobe verified. Production tests 35 OK.
Outputs output/final/production/, checkpoint
checkpoints/xsx-studio-multistory-source.tar.gz, report
output/final/production/xsx-multistory-report.md.
Weak: stylised faces/short female hair, FK arms, approximate
foot planting, view-space lighting under camera orbit, sound
synthesized not ear-verified. No deploy/publish/commit/merge/
Part 1 integration. Visual approval owner/GPTWeb verdict.
