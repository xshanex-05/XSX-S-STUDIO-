# Character Motion Techniques

Weight first: COM over support foot, foot lock (no slide), heel
strike → roll → toe-off, hip/shoulder counter-rotation, head
stabilisation, arms delayed, wrist/finger follow-through.
Two-bone IK + pole for reach/grip; hand contact checked by
distance/penetration. Eyes move before head, head before body.
Anticipation, overshoot, settle on every action.

Code: `animation/character_motion.py` (454), `animation/ik.py`
(413), `animation/hand_system.py` (490), `animation/facial.py`
(491). Central reference: `ANIMATION-ENGINEERING-PLAYBOOK.md`.

Status: IMPLEMENTED + TESTED (28 + 36 unit tests). Visual
quality verdict is owner/GPTWeb at phone size; nothing APPROVED
or PUBLISHED, Production Ready NOT claimed. Lip-sync is
synthetic-tested only — real-voice validation BLOCKED on an
owner take (`docs/LIPSYNC-OWNER-TAKE.md`).

## 1. Weight, COM, support

- Objective: the puppet reads as standing on the ground, not
  floating over it — the first thing phone-size viewers feel.
- Math: `centre_of_mass(pose)` from segment weights;
  `support_polygon(feet)` and signed margin of the COM
  projection inside it; `weight_distribution(phase)` /
  `support_mode(phase)` give single/double support through the
  gait cycle; hip sway shifts COM over the support foot before
  the free foot lifts.
- Contract: `character_motion_at(phase, amplitude)` returns a
  complete `MotionState` (feet, hips, shoulders, head, arms);
  amplitude scales the whole performance, envelope eases it in
  and out of a shot.
- Code: `MotionState`, `FootState`, `weight_distribution`,
  `support_polygon`, `centre_of_mass`, `motion_track`.
- Adapter: pose channels into Blender object/bone transforms
  via the clip engine (base layer).
- Scene use: every walk/stand/turn; Seed Keeper cradle stance.
- Cost: O(1) per phase sample. Tests:
  `tests/test_character_motion.py` (28) — COM margin sign,
  support-mode transitions, envelope endpoints.
- Failure modes: COM outside support during single support
  reads as falling; symmetrical bob with no weight shift reads
  as marching in place.
- When: always, before any detail pass. When not: seated/
  kneeling shots need their own support polygon — do not reuse
  the standing one and hope.

## 2. Foot lock and heel-toe roll

- Objective: planted feet stay planted; no ice-skating.
- Math: `FootLock` pins the contact foot in world space while
  the body passes over it; `heel_toe_roll(u)` pitches heel
  strike → flat → toe-off across stance phase u.
- Contract: planted foot world velocity ≈ 0 (checked by
  `foot_slide` in `animation/validation.py`, default tolerance
  0.01); roll angle bounded, no ground penetration
  (`ground_penetration` check).
- Code: `FootLock`, `heel_toe_roll`, `FootTarget`,
  `solve_foot_ik`.
- Adapter: foot targets drive leg IK (§3); lock releases only
  at toe-off phase.
- Scene use: walks toward camera (slide is most visible there),
  turns in place.
- Cost: O(1). Tests: slide/penetration validators, roll curve
  endpoints.
- Failure modes: blending two walks mid-stance breaks both
  locks — crossfade at a contact frame; amplitude changes
  without stride-length changes reintroduce slide.
- When: any locomotion. When not: deliberate sliding gags —
  then it is a named choice, not an accident.

## 3. Two-bone IK, FK/IK blend, joint limits

- Objective: hands and feet reach targets (lantern handle,
  ground, prop) with believable elbows/knees.
- Math: law of cosines for the mid-joint angle from root,
  target, and segment lengths; pole vector picks the bend
  plane; `JointLimits` clamp flexion; unreachable targets
  clamp to max reach along the root→target direction.
- Contract: `two_bone_ik(root, target, len_a, len_b, pole,
  bend)` returns `IKResult` with clamped flag — never NaN,
  never a flipped pole without the target crossing the pole
  plane; `blend_fk_ik` interpolates FK and IK poses with
  limits re-applied after blending.
- Code: `two_bone_ik`, `fk_chain`, `blend_fk_ik`,
  `apply_joint_limits`, `solve_hand_ik`, `solve_foot_ik`,
  `HandTarget`, `LimbSolution`.
- Adapter: solved joint positions → bone rotations in Blender;
  pole objects parented to hips/shoulders so the bend plane
  follows the body.
- Scene use: lantern grip while walking (upper-body additive
  layer), cradle hands 0.56 → 0.14 apart with seed resting
  between palms (repair E proof).
- Cost: O(1) per limb. Tests: `tests/test_ik_hand_facial.py`
  (36, shared with hands/face) — reach clamp, limit clamp,
  blend endpoints.
- Failure modes: pole flip pop; elbow hyperextension past
  limits; IK target parented to the wrong space (world vs
  body) causing lag or double transform.
- When: contact with props/ground. When not: free-swinging
  arms are FK — IK there makes them look puppeted by strings.

## 4. Hands: curl, spread, grip, prop fit

- Objective: fingers that wrap a prop instead of hovering near
  it; contact verified numerically before rendering.
- Math: `finger_curl(grip, finger_index)` with per-finger
  phase and relax floor; `spread_angles(spread, grip)`;
  fingertip/pad positions from joint chains;
  `check_prop_fit(pose, prop_center, prop_radius)` returns
  `PropFit` with min distance and penetration depth;
  `fit_grip_to_prop` solves grip/spread for a given prop.
- Contract: grip 0 = relaxed, 1 = full wrap; penetration
  beyond tolerance (default 0.03) is a failed fit, reported,
  not hidden; release is a timed blend, not a snap.
- Code: `grip_pose`, `relaxed_pose`, `open_pose`,
  `pointing_pose`, `blend_hand_poses`, `HandSystem`.
- Adapter: finger joint rotations in Blender; prop-fit check
  runs pre-render on the sampled pose series.
- Scene use: lantern handle, seed cradle, staff/tool grips.
- Cost: O(fingers × joints). Tests: curl monotonic in grip,
  fit detects deliberate penetration (negative control).
- Failure modes: uniform curl on all fingers reads as a claw;
  thumb ignored; grip solved for one prop radius reused on
  another.
- When: hero hands in frame. When not: distant/background
  hands — relaxed pose, spend budget elsewhere.

## 5. Face: expression, gaze, blink, visemes

- Objective: acting at phone size — brows, jaw, gaze direction
  carry emotion before any dialogue.
- Math: expression = named channel weights
  (`expression_channels`), blended by weight
  (`weighted_expressions`); gaze = seeded fixations with
  saccades (`gaze_at(t, target, seed)`), eyes lead head leads
  body; blink as a timed channel override (`apply_blink`);
  visemes (`viseme_channels`, `apply_viseme`) override jaw/
  mouth channels only, coarticulated by blend window
  (default 0.09s; expression keys 0.35s, track keys 0.18s).
- Contract: `facial_state_at(t, ...)` is deterministic for a
  given seed; replacement mode quantizes to pose schedule,
  smooth mode blends — same channel contract both ways;
  `brow_state`/`jaw_open` derive readable summaries for checks.
- Code: `FacialState`, `GazeState`, `expression_at`,
  `viseme_at`, `sample_track`, `FacialController`.
- Adapter: channels → replacement face swap or shape keys;
  lip-sync pipeline (`audio/lipsync.py`,
  `audio/lipsync_blender.py`) emits viseme keys in this format.
  `mouth_*` variants are not yet sculpted — stated, not hidden.
- Scene use: dialogue close-ups, reaction beats, determined/
  wonder expression arcs.
- Cost: O(channels). Tests: blend weights sum behaviour,
  saccade determinism, viseme isolation from brow channels.
- Failure modes: dead-centre locked gaze (doll), blink rate
  metronomic, viseme closures (MBP) landing between stop-motion
  poses, expression and viseme fighting over the jaw.
- When: every close/medium shot. When not: back-of-head and
  silhouette shots — gaze/expression budget is wasted there;
  silhouette and timing carry those.

## 6. Timing of acting

- Objective: anticipation → action → overshoot → settle, so
  motion reads as intention, not interpolation.
- Math: clip markers mark beats; curve choice per beat
  (back/elastic only in smooth mode, stepped holds in stop
  motion); arm/head delay = phase offset behind hip drive.
- Contract: beats land on pose frames in stop-motion shots
  (schedule first, easing second).
- Adapter: markers exported with the clip for scene scripts
  and sound cues.
- Cost: authoring time, not compute. Tests: marker ordering,
  delay sign (arms lag, never lead, the hips).
- Failure modes: everything moving at once at constant speed —
  the classic procedural tell.
- When: every hero action. When not: ambient background loops,
  where constant motion is the point.
