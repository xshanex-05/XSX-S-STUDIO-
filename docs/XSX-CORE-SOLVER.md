# XSX core solver + audio analysis

Status: `IMPLEMENTED`, `TESTED` (24 tests,
`tests/test_xsx_solver_audio.py`). Not `APPROVED`/`PUBLISHED`.
Capability matrix entries physics/vfx/audio stay **Partial** for
the named reasons below.

## Why

The overnight batch gave physics/VFX typed schemas, a bake
manifest that *recorded* bakes, and Blender operators. The core
itself simulated nothing, so the Android companion, CI, and any
machine without Blender could not preview or bake a simulation,
and the audio timeline had no waveform/level data for an editor.
This batch closes the executable part of those gaps in pure
Python (stdlib only, deterministic).

## `xsx/solver.py`

- `RigidWorld` / `RigidBody`: dynamic spheres, gravity, linear
  damping, substeps, sphere/sphere impulse collision (mass,
  restitution), plane/sphere colliders with restitution +
  friction, kinematic bodies, sleep so resting bodies settle
  instead of jittering.
- `ClothGrid`: Verlet grid, structural + shear constraints,
  pinned vertices with animated pins (`set_pin`), wind,
  plane/sphere collision, `max_stretch()` quality metric.
- `HairStrand` / `HairSystem`: Verlet chains, animated root /
  head anchor with groom offsets preserved, stiffness, damping,
  collider push-out.
- `ParticleEmitter`: seeded RNG (same seed = bit-identical
  snapshot), fractional rate accumulation, lifetime/velocity
  randomness, drag, wind, gravity factor, plane bounce, hard
  `max_particles` cap.
- Bake execution: `run_bake` samples any stepper/snapshot pair
  into a versioned `xsx-sim-bake` document with a content hash;
  `write_bake_file`/`load_bake_file` verify the hash (tampering
  fails loudly); `execute_bake(manifest, entry_id, root, ...)`
  runs a manifest entry for real, writes `frames.json` into the
  entry cache dir and records the marker, so `bake_status`
  reports `fresh` because a simulation ran.

## `xsx/audio_analysis.py`

- `analyze_wav`: PCM WAV 8/16/24/32-bit, any channel count;
  per-bucket min/max peaks (mono mixdown + per channel), peak
  and RMS in dBFS, duration.
- `silence_ranges` / `trim_suggestion`: voice-take trim help at
  bucket granularity.
- `limiter_gain_db` / `normalize_gain_db`: export gain maths
  (limiter never turns up; normalize is capped and ignores
  silence).

## Honest limits

- Core collision is spheres + planes only: no angular dynamics,
  no mesh/convex collision, no self-collision.
- No fluid/smoke/fire solver in core; those specs still need the
  Blender backend (and there is still no fluid-domain operator).
- Cloth/hair are constraint chains, not finite-element cloth or
  a strand solver; quality is preview/bake grade.
- Audio analysis is WAV/PCM only and analysis-only: no
  recording, no effects chain, limiter is gain maths, not a
  sample-accurate export limiter. Nothing is ear-verified.
- Windows package rebuilt with the new modules and
  `verify_package.py` ALL PASS; Windows install/launch remains
  NOT TESTED (no Windows machine), Android device run remains
  unverified (no KVM), GUI verdict remains owner/GPTWeb.
