# XSX Studio H1+H2 Evidence (GPTWeb independent review scope)

Date: 2026-12-24. Scope: H1 body correctness + H2 face anatomy ONLY.
All other cycle-3 work (stroke anchoring, envelope grip, stateful
cloth, dialogue timing, scene) was stopped/parked on scope change;
partial files from that work already in the tree are listed below
and were not expanded. No Part 1 integration, no deploy/commit.
Checkpoints v5 / v6.9 / v7 / v7.1 / v7.2 md5-verified unchanged
after the run (detective_v5.py, v6.9 hero, v7 hero, v7.1 hero,
v7.2 character sheet, v7.2 walk MP4 all OK).

## H1 — Double bob: root cause and fix

`build_body()` in `character/body3d.py`:
- `hip_c = [sway_x, HIP_Y + bob, 0]` and
  `torso_pt(v) = hip_c + (v - [0, HIP_Y, 0]) @ lean.T`.
  So `torso_pt` already applies bob once via `hip_c`; its input
  contract is REST coordinates.
- But ~20 callers passed `y + bob` into `torso_pt` (torso rings,
  pelvis, belt, buckle, buttons, pocket flaps, waistband, neck,
  trapezius, shoulder, scarf wrap/knot, coat-skirt ring points,
  scarf-tail anchor/pin) — those parts displaced **2×bob**, while
  hips (`HIP_Y + bob` direct) and head (`NECK_Y + bob` in
  `assemble_character`) displaced 1×bob. Torso stretched away
  from hips/head by exactly bob.
- Measured before fix (vertex-mean y): torso 4.13111 / 4.23111 /
  4.33111 at bob 0 / 0.05 / 0.10 = 2× displacement.

Fix: removed `+ bob` from every `torso_pt` input (contract now
documented at `torso_pt`); bob is applied exactly once in three
places only: `hip_c`, leg hip joint, head seat. Coat/scarf helper
`bob` params kept for signature compatibility, now unused (bob
arrives via `torso_pt`). Rest pose (bob=0) is byte-identical in
vertex means to before; walk/crouch bob amplitude is now the
intended single application.

### Numeric proof (tolerance 1e-6, vertex-mean y displacement)

| bob | torso | belt | neck | scarf-wrap | deltoid | head |
|-----|-------|------|------|------------|---------|------|
| 0.00 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| 0.05 | 0.050000 | 0.050000 | 0.050000 | 0.050000 | 0.050000 | 0.050000 |
| 0.10 | 0.100000 | 0.100000 | 0.100000 | 0.100000 | 0.100000 | 0.100000 |

Thigh mean moves by a fraction of bob (hip rises, ankle planted,
IK) — asserted 0 < d < bob, correct behaviour, not in strict table.
Walk-amp bob term and crouch (-0.34×crouch) also tested once-only.

### Tests (no pre-existing tests existed; tests/ created)

Command: `python3 -m unittest discover -s tests -v`
Result: **5 tests, OK** (11.2s)
- test_bob: displacement=bob (0.05/0.10/-0.04), thigh partial,
  walk bob torso=head, crouch once.
- test_renderer_paths: C z-buffer rasterizer vs NumPy fallback
  agree, max pixel diff ≤ 1/255 (renderer itself unchanged).
Also: `python3 -m compileall` clean on all packages; Stage A–G
smoke: both presets assemble (detective 109 meshes/70,990 tris,
alt-girl 92/67,534), all 6 clips evaluate, street scene builds
(325 meshes). No regressions found.

## H2 — Face anatomy (`character/head3d.py`)

Note on provenance: a cycle-3 head-sculpt pass had already landed
in this file when the scope change arrived (comments marked v7.3:
socket bowl, nose field, lip tubes, hair). H2 built on it and
fixed what still read wrong in its own proof renders:

- **Lips integrated, no floating sausage**: lip tube centreline
  z 0.688 → 0.652 (embedded in the mouth bed), corners recede
  harder (0.150→0.205 t²), back half of the tube cross-section
  flattened ×0.32 so only the vermilion roll emerges, upper lip
  thinner than lower (ry 0.033 vs 0.038), centrelines closer,
  rest protrusion 0.042 → 0.020, vermilion border blends to skin
  at outer edge + corners. Mouth interior moved behind the roll.
- **Viseme O ring**: opening capped so lip centrelines overlap
  (one puckered ring, no gap), jaw drop damped when rounded,
  cavity narrowed inside the ring, no teeth in O/U.
- **Eyelid/socket transition**: lid shell centre was z=0.478 vs
  eyeball centre 0.495 — the shell intersected the ball (the
  lower-lid slash). Both now 0.482 (ball seated deeper), lid
  shell radius 1.035–1.10×r by lid_open (clears ball open,
  flatter shut, no blink dome), lower lid covers more ball,
  sclera darkened (214,200,184)→(198,184,168), iris 0.42→0.46r.
- **Nose profile**: amplitude curve reshaped — earlier gradual
  rise (curved dorsum, not straight wedge), tip plateau lowered
  0.186→0.171 and broadened, tip ball wider/flatter, underside
  return gentler. Profile now bridge-curve → rounded tip →
  underside; still stylised, tip still the pointiest feature.
- Ear thinner with recessed darker concha; hair occipital volume
  added at back/nape. Identity/style preserved (same preset,
  same proportions, fedora/scarf/coat unchanged).

### Proof renders (new files, checkpoints untouched)
- `output/final/h2-face-views.png` — front / three-quarter / side,
  colour + clay
- `output/final/h2-eye-mouth-closeups.png` — eye front/3-4/blink,
  mouth front/profile/viseme-O
- `output/final/h2-before-after.png` — v7.1 checkpoint hero +
  mouth sheet (read-only) vs H2
- Inspected full-size and at 390px wide. Regenerate:
  `python3 -m animation.h1_h2_proof`

## Changed files (H1/H2 scope)
- `character/body3d.py` — H1 bob fix + contract comment
- `character/head3d.py` — H2 lips/eyes/nose/ear/hair (on top of
  the parked cycle-3 sculpt already present)
- `tests/test_bob.py`, `tests/test_renderer_paths.py` — new
- `animation/h1_h2_proof.py` — new proof renderer
- `H1_H2_EVIDENCE.md` — this file
- Parked cycle-3 partials already in tree, NOT expanded or
  reviewed here: `rendering/stroke_field.py` (object-space work),
  `animation/dialogue_timing.py`, `animation/cycle3_*_proof.py`,
  envelope/cloth/torso edits inside `body3d.py`. They compile;
  their quality is unjudged and out of H1/H2 scope.

## Git status
`xsx_studio` is **not in a git repository** (no repo in any parent
up to the filesystem boundary; checked `git rev-parse` in
xsx_studio and ~/workspace). No branch/HEAD/diff exists to report.
Nothing was initialised, committed, merged or deployed.

## Remaining issues / limitations (honest)
- Face is still stylised graphic-noir 3D, not painterly/Arcane.
  Clay front eyes read as pale domes (clay mode has no iris);
  colour eyes are almond but lid fold is a shell, not sculpted
  fold geometry. Blink lids still bulge slightly.
- Lips integrated at rest/front/profile; O is a puckered ring
  but small and stylised; upper lip can nearly vanish front-on
  under determined lip-press.
- Nose tip still pointy in strict profile; ear still simple
  (helix/concha suggestion only); hair back still cap-like with
  banding; neck still long in profile; scarf wrap torus-like
  (out of H2 scope, parked).
- Bob fix changes walk visuals: torso/head bob amplitude is now
  half of what v7.2 walk video showed (that was the bug). Feet
  were and remain planted; no re-render of walk video in scope.
- No MP4 in this package: bob proof is numeric (above + tests);
  face proof is stills. Motion re-check belongs with reviewer
  verdict on H2 stills first.

## Independent verification (second pass, 24 Dec 2026)

Re-run by a separate verifier, not the implementing worker.
Scope H1+H2 only; no renderer change, no unrelated refactor,
no deploy/commit/merge/public exposure. Git re-confirmed:
`git status` in xsx_studio = "fatal: not a git repository"
(no branch/HEAD/diff exists; nothing initialised).

### Test commands and actual results
- `python3 -m unittest discover -s tests -v`
  → Ran 5 tests in 11.376s, **OK**, exit 0.
  (test_bob: displacement/thigh/walk/crouch; test_renderer_paths:
  C vs NumPy agree.)
- C path genuinely exercised, not both-NumPy:
  `mesh_renderer._load_c_rasterizer()` returned a loaded ctypes
  function pointer before the fallback monkeypatch in the test.
- `python3 -m compileall -q core character rendering physics
  animation presets rig scene story tests main.py` → OK.
- These are ALL existing tests (tests/ was created in H1;
  no other test files exist in the tree).
- Independent bob table (vertex-mean y displacement vs bob=0,
  recomputed outside the test assertions):

  | bob | torso | belt | neck | scarf-wrap | deltoid | head |
  |-----|-------|------|------|------------|---------|------|
  | +0.00 | +0.000000 | +0.000000 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
  | +0.05 | +0.050000 | +0.050000 | +0.050000 | +0.050000 | +0.050000 | +0.050000 |
  | +0.10 | +0.100000 | +0.100000 | +0.100000 | +0.100000 | +0.100000 | +0.100000 |
  | -0.04 | -0.040000 | -0.040000 | -0.040000 | -0.040000 | -0.040000 | -0.040000 |

  Displacement = bob exactly (not 2×bob) for every part.
  Code trace agrees: bob applied at `hip_c` (body3d.py:580),
  leg hip joint (:728), head seat (:792); `torso_pt` contract
  comment at :583-586; no `+ bob` remains in torso_pt inputs
  (grep of `bob` in body3d.py shows only those sites + the two
  now-unused helper params at :415/:496).
- Checkpoints spot-verified unchanged: detective_v5.py md5
  3e5b2aeeacd0b06534fde787f2267ab8, v6.9 hero md5
  698da6b45aaaa939aecd84be246f8eb4 (match prior records).
- Mesh-row doc fix verified in README.md:1095/1258 and
  head3d.py:14-16/452/471: v7 = 92 + 46 = 138 sampled rows.

### H2 renders inspected full-size + 390px (honest assessment)
Files: h2-before-after.png, h2-face-views.png (front/3-4/side
colour + clay), h2-eye-mouth-closeups.png; 390px previews in
output/preview/h2-*-390.png.
- Improved vs v7.1 before: mouth protrudes less in 3/4,
  lips smaller and seated in the face, moustache shadow reduced,
  eyes almond with visible socket shadow, identity/style/preset
  preserved. At 390px the face, hat, scarf and mouth line read.
- Still weak (do not over-claim): mouth close-up still reads as
  two stacked rolls with blunt corners; upper/lower separation
  weak front-on; viseme O is two stacked blobs with no visible
  ring opening. Blink clay still shows bulging lid domes with
  iris-disc outline, not clean closed lids. Clay eyes are pale
  protruding domes. Nose profile still pointy/triangular with
  protruding tip. Face still long/narrow, jaw/chin weak, neck
  long, ear simple, scarf wrap torus-like. Stylised graphic-noir
  3D, not painterly/Arcane, not production-approved by this
  verification — visual verdict remains GPTWeb/owner.
- Before/after sheet caveat: before hero has scene background,
  after is plain backdrop, and before mouth sheet is small in
  frame; comparison is indicative, not pixel-matched camera.

### Changed files (by timestamp, H1/H2 window)
- character/body3d.py (H1 bob fix + contract comments)
- character/head3d.py (H2 lips/eyes/nose/ear/hair, on parked
  cycle-3 sculpt already present)
- tests/test_bob.py, tests/test_renderer_paths.py (new)
- animation/h1_h2_proof.py (new proof renderer)
- H1_H2_EVIDENCE.md, DEVELOPMENT_LOG.md, CHANGELOG.md (docs)
- output/final/h2-before-after.png, h2-face-views.png,
  h2-eye-mouth-closeups.png (+390 previews)
- Parked cycle-3 partials predate the H1/H2 scope change and
  were not expanded: rendering/stroke_field.py,
  animation/dialogue_timing.py, animation/cycle3_*_proof.py.
- Evidence zip rebuilt after this verification to include this
  updated doc + proofs + tests + full source; testzip clean
  (see final report for entry count/size).
