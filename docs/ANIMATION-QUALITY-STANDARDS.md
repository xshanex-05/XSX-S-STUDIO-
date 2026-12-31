# Animation Quality Standards

The gates a shot must pass before anyone is asked to judge it,
and the honest line between automated checks and visual
verdicts. Technique detail: `ANIMATION-ENGINEERING-PLAYBOOK.md`.

Status rule, first and always: automated PASS != visual PASS.
No APPROVED or PUBLISHED without xshanex's explicit verdict;
Production Ready is NOT claimed anywhere in this repo. GitHub
Actions CI is NOT operational — local gates only (`docs/CI.md`).

## 1. Automated motion checks — `animation/validation.py`

- Objective: mechanical defects caught by code, with the
  offending frame indices named, before a human watches.
- Math/contract: each check takes a sampled series and a
  threshold, returns violating indices (empty = clean):
  - `frame_jumps(positions, max_step)` — per-frame displacement
    beyond max_step (teleports, pops).
  - `foot_slide(foot_positions, planted, max_slide=0.01)` —
    planted foot moving in world space (ice-skating).
  - `ground_penetration(ys, ground=0.0, tol=0.001)` — below
    ground plane.
  - `loop_continuity(first, last, tol=1e-6)` — loop seam.
  - `held_frame_consistency(frames, hold=2)` — held stop-motion
    frames must be identical across the hold.
  - `brightness_pops(values, max_delta=0.25)` — exposure jumps
    between frames (flicker, cascade errors).
  - `validate_motion(positions, max_step=0.5)` — combined entry.
- Code/adapter: run on pose/position series pre-render and on
  brightness series post-render; scene scripts print the index
  lists, not just PASS/FAIL.
- Scene use: every render candidate, no exceptions for "the
  stills looked fine" — motion defects hide between stills.
- Cost: O(frames). Tests:
  `tests/test_animation_validation.py` (7), including negative
  controls that must fail.
- Failure modes: thresholds copied from another shot's scale;
  checking container duration instead of video-stream duration
  (the shorts freeze defect: 6.0s container, 4.0s video — now
  guarded by `tests/test_shorts_hold.py`).
- When: always. When not: never as a substitute for watching
  the shot (§3).

## 2. Structural checks (pose, contact, cloth, counts)

- Objective: the shot is built correctly before it is judged
  beautifully.
- Checks:
  - Joint limits: IK solutions within `JointLimits`
    (`animation/ik.py`); no pole-flip pops between poses.
  - Hand/prop contact: `check_prop_fit` distance/penetration
    within tolerance (default 0.03) on every grip frame.
  - COM/support: margin sign correct through gait
    (`animation/character_motion.py`).
  - Cloth/hair: stretch bounded, bake deterministic
    (`frame_at` order-independent), no self-collision popping.
  - Pose count: schedule exact — poses × hold = output frames,
    no dropped beat (`allocate_holds` total).
  - Seed determinism: re-running generation/bake with the same
    seed reproduces identical data; a changed result means an
    unseeded random crept in.
  - Import safety: importing engine/scene library modules does
    not change scene objects or materials
    (`tests/test_blender_import_safety.py`, real-Blender check
    prints IMPORT_SAFETY_PASS).
- Cost: unit-test time (curated gate 19 modules / 323 tests,
  ~15s). Failure mode: structural PASS quoted as quality PASS
  in a report — label discipline (§5) exists to stop exactly
  that.
- When: every batch. When not: background silhouettes skip
  hand-contact checks; hero elements never do.

## 3. Visual checks (human, phone size first)

- Objective: judge what the audience actually sees.
- Method: full stills + phone-390px contact sheet; begin/
  middle/end frames; watch motion, not only stills (stop vs
  smooth, boil, cascade, waterfall layers are motion
  judgements); check acting readability (expression, gaze,
  silhouette), composition, exposure clipping, felt/skin
  colour under the chosen profile, caption overlap on punched
  variants.
- Known weaknesses are written down per render (e.g. Leap 3:
  pastel dawn, felt-triangle pines, ribbon waterfall, soft
  upscaled render; Little Light: 270×480 2spp upscale soft
  full-size, pine foliage felt masses, no audio). A render
  report without a weakness list is not trusted.
- Cost: author inspection time; owner/GPTWeb verdict is the
  gate that counts. Tests: none — this layer is judgement.
- Failure modes: judging at full size on a monitor what ships
  to a phone; judging a stop-motion A/B from stills; crediting
  a lighting change to a motion change when both moved.
- When: every candidate shown to the owner. When not: never
  skip because automated checks passed.

## 4. File/stream verification

- Objective: the delivered file is what the report claims.
- Checks: ffprobe video-stream duration (within 0.15s of spec)
  and counted frames (e.g. shorts: 6.000s stream, 180 frames;
  Part 1: 63.000s, 3780 frames, 1080×1920, 60fps); resolution/
  fps/codec; black-frame scan; loudness (LUFS/TP) when audio
  exists; repeat render byte-identical where determinism is
  claimed.
- Honesty: synthesized sound measured is not ear-verified;
  AUDIO VERIFIED requires a human ear and, for lip-sync, the
  owner's real voice take. Placeholder audio is labelled NOT
  final everywhere it appears.
- Cost: seconds per file. Failure mode: trusting container
  metadata (see §1 freeze defect).
- When: every exported file. When not: never optional for
  anything leaving the machine.

## 5. Labels and reporting

- Use exactly: IMPLEMENTED / TESTED / VISUALLY VERIFIED /
  AUDIO VERIFIED / APPROVED / PUBLISHED / NOT TESTED / BLOCKED
  (see `README.md`). VISUALLY VERIFIED means author-inspected
  for the stated defect/purpose — it is not approval.
- Every report states: what was run (exact command), what the
  numbers were, what is NOT done, and the single biggest known
  weakness. Test counts cite their source (curated gate vs
  full discovery vs last full run — see
  `docs/FINAL-TEST-RESULTS.md`; do not quote a run that does
  not exist).
- When: every handoff. When not: never upgrade a label because
  a deadline is near.
