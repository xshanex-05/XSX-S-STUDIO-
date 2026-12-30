# XSX Studio Consolidated Handoff: H2 revision -> H3 -> H4 -> H5

24 Dec 2026. Continuous development per owner workflow change:
H2 visual corrections finished first (evidence:
H2_REVISION_EVIDENCE.md), then H3/H4/H5 without stopping.
No deploy/publish/commit/merge/public. No paid service, no
licensing, no destructive ops. Part 1 not integrated.

## H2 (face) - summary
Lip tubes -> embedded vermilion surface patches (corner taper,
cupid peaks, mouth-line groove); O = real rounded dark aperture
in pursed lip ring, U smaller/narrower/more protruded; blink
overlap fixed (no iris outline, smaller lid dome, geometry
grooves); nose profile tip plateau, no triangular point.
Same-camera before/after: output/final/h2rev-before-after.png,
h2rev-face-views.png, h2rev-eye-mouth-closeups.png.
Renderer unchanged for H2; identity/preset preserved.

## H3 Character anatomy, deformation, foot IK, prop grip
- `character/body3d.py`: `_arm_ik` two-bone IK (pole down/out/
  back, reach clamped, exact segment lengths unit-tested);
  `_envelope_grip_meshes`: envelope prop (flap V, seal, address
  lines) + two grip hands: palms behind, 8 fingers wrap side
  edges onto the front face (test asserts every finger has verts
  behind AND in front of the front face), thumbs diagonal across
  front corners, baked contact shadows under fingertips/thumbs.
  `BodyPose.hold_envelope>0` solves both wrists by IK to palm
  targets. Same code runs alt-girl preset.
- Anatomy: clavicle ridges, deltoid/elbow/knee masses reduced
  (less ball-like), ankle mass. Foot IK unchanged and now
  unit-tested: thigh/shin lengths exact, knee forward, stance
  foot linear ground-lock at ground_speed() (1.498 u/s).
- `animation/clips.py`: clip_hold_envelope drives hold_envelope.
- Proofs: output/final/h3-character-sheet.png (front/3-4/profile/
  back + 4 walk phases), h3-envelope-grip.png (front/3-4/profile/
  clay/full/alt-girl), h3-walk.mp4 (720x1280, 30fps, 4.0s, silent;
  street scrolls at ground_speed so stance feet plant).
  Run: `python3 -m animation.h3_proof`

## H4 Rendering quality
- New `rendering/grade.py`: neon bloom (bright-pixel screen
  blend, deterministic, no grain boiling), split-tone (teal
  shadows/amber highlights), contact-shadow ground ellipse.
  Rasterizer untouched.
- `scene/street3d.py`: `scroll` parameter (ground dashes move at
  scroll speed, buildings parallax-wrap), building walls lifted
  so windows sit on walls, windows dimmed, light pools darkened
  (wet, not snow).
- After pipeline: object-anchored stroke field (existing
  stroke_field.py) + depth fog (apply_fog) + contact shadow +
  bloom + split-tone. Same-camera before/after:
  output/final/h4-rendering-before-after.png (3 scenes x2),
  h4-hero.png (1080x1440). Inspected full-size + 390px phone
  resize: envelope grip and HOTEL/BAR neon readable at 390px,
  face small.
  Run: `python3 -m animation.h4_proof`

## H5 Burmese audio-driven visemes, animation, scene production
- `animation/dialogue_timing.py`: new Myanmar Unicode
  grapheme-cluster parser `burmese_unicode_to_phonemes`
  (onset class + vowel sign + asat coda; labials -> MBP,
  ော/ို -> OW/O, ူ -> UW/U, checked codas -> closure) with
  auto-detection in text_to_phonemes. It is a viseme parser,
  NOT a phonemizer/ASR; stated in code.
- Audio honesty: NO owner voice used, uploaded or cloned.
  Script timing (3 Part 1 opening lines) warped onto a
  SYNTHETIC amplitude wav (generated bursts, known spans
  0.45-2.75/3.15-4.55/4.95-6.35s) via existing align_to_wav.
  Detected spans 0.4535-2.726 / 3.1685-4.531 / 4.9685-6.331
  (within ~0.03s), method phrase-to-span warp, envelope-scaled
  jaw. Same code path accepts a real local narration wav later.
  Report: output/final/h5-alignment-report.json.
- Weighted coarticulation face blend (`face_from_timeline`),
  blink train, dialogue gesture body.
- Proofs (all silent, labelled): h5-viseme-timeline.png
  (envelope/spans/viseme segments/jaw curve),
  h5-dialogue-closeup.mp4 (720x900, 30fps, 6.83s),
  h5-scene-production.mp4 (720x1280, 30fps, 13.33s: walk with
  scrolling street -> envelope grip medium -> Burmese dialogue
  closeup). Frames extracted and inspected: walk/envelope/O-
  mouth dialogue all read.
  Run: `python3 -m animation.h5_proof` (~10 min this VM).

## Changed files (this run)
- character/head3d.py (H2 lips/O/blink/nose)
- character/body3d.py (H3 arm IK, envelope grip, anatomy)
- animation/clips.py (hold_envelope drive)
- animation/dialogue_timing.py (Burmese Unicode parser)
- animation/h2_revision_proof.py, h3_proof.py, h4_proof.py,
  h5_proof.py (new proof drivers)
- animation/stage_proof.py (double-envelope guard only)
- rendering/grade.py (new), scene/street3d.py (scroll + retune)
- tests/test_ik_grip.py, tests/test_dialogue_grade.py (new)
- DEVELOPMENT_LOG.md, H2_REVISION_EVIDENCE.md, this file
Unchanged: rendering/mesh_renderer.py + C rasterizer, presets,
checkpoints v5 (md5 3e5b2aeeacd0b06534fde787f2267ab8), v6.9, v7,
v7.1 PNGs (hero md5 d68a86cd247219284a0708021f6ab5f4, mouth
closeup md5 4ff68dd53dedafc8c10667f288dcb3b9; all 8 v7.1 PNGs
included in zip - previously omitted from evidence zip only).

## Tests (exact commands/results)
- `python3 -m unittest discover -s tests -v`
  Ran 15 tests in 13.951s - OK (exit 0). Includes original 5
  (H1 bob displacement == bob; C vs NumPy z-buffer agreement)
  + 4 IK/grip + 6 Burmese/grade.
- `python3 -m compileall -q core character rendering physics animation presets rig scene story tests main.py`
  exit 0, clean.
- ffprobe: h3-walk 720x1280 30fps 4.000s; h5-dialogue-closeup
  720x900 30fps 6.833s; h5-scene-production 720x1280 30fps
  13.333s; all h264 silent.

## Packages
- output/final/xsx-studio-h2-revision-evidence.zip (H2 evidence)
- output/final/xsx-studio-h2-h5-handoff.zip (consolidated:
  changed source, tests, proofs, videos, v7.1 checkpoint PNGs,
  evidence docs). Both testzip-verified clean (see final report).

## Git
Not a git repository (xsx_studio and parents). No branch/HEAD/
diff. Nothing committed/deployed/published/merged.

## Honest limitations / unfinished
- Body still mannequin-family: thin legs, cone coat skirt,
  deltoid/elbow masses visible, scarf tail reads tie-like from
  front, hands simple. Anatomy improved, not solved.
- Street: windows still flat rectangles on dark walls, JAZZ
  sign board reads as black bar when occluded, light pools
  still pale, no dynamic shadows (baked/contact only), fog is
  depth post pass not volumetric.
- Face: closed-lid dome reduced not eliminated; rest lips thin;
  mouth cavity/teeth are discs; nose tip knob in strict profile;
  hair cap/ear unchanged.
- Dialogue: Burmese parser is grapheme-class approximation;
  alignment proven on synthetic amplitude only, not real speech;
  no audio track in proofs (silent by design); dialogue framing
  face is small at phone size.
- Cloth is deterministic replay (stateless), phase cuts can pop.
- Stroke field anchors frozen per topology; occlusion pops at
  hard occluders remain.
- No Part 1 integration, no voice decision made here.

## Recommended next steps
1. GPTWeb/owner visual verdict on H2 face + H3 grip + H4 hero.
2. If approved: real local narration wav (owner-recorded file
   already in workspace, no upload/clone) through align_to_wav;
   dialogue framing tighter for phone.
3. Body sculpt pass (legs/coat/scarf silhouette) before any
   Part 1 rebuild; stateful cloth if cuts pop in motion.
4. Only then Part 1 rebuild decision with xshanex.
