# Animation Engineering Playbook

Central reference. Read MEMORY.md first, then this. Technique entries:
what / why / math / data / code / Blender adapter / render effect / cost /
test / when-not.

## Curves (`animation/curves.py`)
Stepped, linear, smooth/smootherstep, Hermite (tangent control), cubic
Bezier (CSS-style x-inversion), quad/cubic/quart/sine/expo/circ/back/
elastic/bounce eases, damped spring (analytic, stiffness/damping/mass),
value-noise fBm envelope, vector lerp, quaternion slerp (no euler flip).
Sample at arbitrary t; endpoints exact; loop continuity by construction
for periodic use. Cost O(1). Tests: tests/test_animation_curves.py.
Do not use elastic/spring for stop-motion held poses; use stepped.

## Clip engine (`animation/clip_engine.py`)
Tracks of pose channels, markers/events, blend in/out, speed, reverse,
loop, time remap; layered/additive/upper-lower/face/secondary blending.
Walk while holding + head turn + expression = layers, not rewrites.
Tests: tests/test_clip_engine.py.

## Stop motion (`animation/stop_motion.py`)
12/15/18 pose profiles, on-twos/ones frame schedule with exact hold
allocation (no dropped poses), deterministic imperfection engine seeded
(project, shot, pose) with correlated boil, quality profiles
classic/refined/hybrid. Tests: tests/test_stop_motion.py.
Showcase: blender/showcase_little_light.py (stop vs smooth same scene).

## Character (`animation/character_motion.py`, `ik.py`, `hand_system.py`, `facial.py`)
COM/weight/support-foot, foot lock + heel-toe roll, hip/shoulder counter,
head stabilization, delayed arms; two-bone IK with pole, foot/hand targets,
FK/IK blend, joint limits; finger curl/spread/grip/contact/release with
prop distance/penetration check; expression library, gaze saccades, blink,
brows, jaw, viseme blend, replacement + smooth modes.
Tests: tests/test_character_motion.py, tests/test_ik_hand_facial.py.

## Cloth/hair (`physics/cloth_profiles.py`, `physics/hair_system.py`)
Verlet, fixed timestep + substeps, distance/bend/shear, damping, wind,
pinning/anchors, body + approx self-collision, material profiles
(scarf/coat/dress/cape/ribbon/flag/felt), deterministic bake with
random-access frame_at (frame 50 after 120 unchanged). Hair strand groups,
clumps, held (stop-motion) vs smooth mode. Felt != realistic fabric.
Tests: tests/test_cloth_hair.py.

## Environment/VFX (`environment/`, `vfx/particles.py`)
Depth layers parallax/haze/DOF/occlusion; seeded procedural forest/islands/
village with art-direction params; 12 weather profiles + blend + lightning;
particle emitters with rate/lifetime/turbulence/curves/cache, 19 presets,
layered waterfall (sheet/streaks/foam/mist/spray, not a ribbon).
Tests: tests/test_environment_vfx.py.

## Lighting/camera/materials
`blender/lighting_profiles2.py`: 14 mood profiles + animated timeline
(dawn->night, lantern cascade, flicker, lightning, aurora), pure data,
lazy bpy apply. `cinematography/camera_rig.py`: dolly/truck/pan/tilt/
crane/orbit/tracking/push/pull/focus/DOF/lens/handheld, quaternion
rotation, shot types. `rendering/material_families.py`: felt/clay/yarn/
wood/moss/stone/water/glass/metal/skin/fabric/fur/snow/wet.
Tests: tests/test_lighting_profiles2.py, tests/test_camera_materials.py.

## Runnable example
`python3 examples/animation_engine_demo.py`

## Rules
Deterministic seeds always. Import never resets a Blender scene.
Proof scripts are history; production uses these modules. Automated PASS
!= visual PASS. Judge at phone size.
