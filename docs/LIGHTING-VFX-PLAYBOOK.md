# Lighting / VFX Playbook

Key/fill/rim/bounce/practical; profiles must differ in
direction, colour, exposure, atmosphere — not just brightness.
Animated timelines: dawn → golden → dusk → night, lantern
cascade, flicker, lightning, aurora. God rays need atmosphere +
direction, not triangle meshes. Waterfall = layered sheet/
streaks/foam/mist/spray. Check clipping and felt/skin colour at
phone size.

Code: `blender/lighting_profiles2.py` (676),
`blender/lighting_presets.py` (9 Leap-era presets),
`blender/lighting_system.py` (SkyRig/LightRig/atmosphere),
`blender/grade_post.py`, `environment/` (layers/procedural/
weather), `vfx/particles.py` (635),
`cinematography/camera_rig.py` (764),
`rendering/material_families.py` (417).
Central reference: `ANIMATION-ENGINEERING-PLAYBOOK.md`.

Status: IMPLEMENTED + TESTED (16 + 17 + 19 unit tests in the
curated gate). Leap 3 / Little Light renders author-inspected;
no editorial approval. Nothing APPROVED or PUBLISHED;
Production Ready NOT claimed.

## 1. Mood profiles as data

- Objective: a named mood is a complete, reusable lighting
  decision — sky gradient, sun/moon, key/rim/fill/bounce rig,
  fog, exposure, practicals, stars, god-ray inputs.
- Math: profile = nested data; `lerp_profile(a, b, f)`
  interpolates every component (directions normalised after
  lerp, colours/exposure linear); `profile_at(timeline, t)`
  samples keyframed profiles with easing.
- Contract: `merged_profiles()` exposes 23 profiles — 14 new
  moods (incl. blue_hour, candle, foggy_forest, lantern_village,
  silhouette, soft_morning, storm_v2) merged over the 9 Leap-era
  presets (dawn, golden, midday, dusk, moon_night, snow_night,
  storm, interior_warm, neon_noir, plus moonlight/neon_night
  variants). `validate_profile`/`profile_errors` reject
  incomplete data before a scene builds on it. Importing the
  module never imports bpy.
- Code: `get_profile`, `merged_profiles`, `lerp_profile`,
  `profile_at`, `dawn_to_night_timeline`.
- Adapter: `apply_profile(profile, scene, bpy_module,
  prefix="XSX2")` is the single lazy step that builds/updates
  Blender lights, world, and fog. Re-applying updates in place
  by prefix instead of duplicating rigs.
- Scene use: Leap 3 dawn → golden → dusk → night from a preset
  timeline alone; Little Light dawn → golden arc keyed the
  same way.
- Cost: O(1) sample; apply is scene-build cost per keyframe
  set. Tests: `tests/test_lighting_profiles2.py` (16),
  `tests/test_lighting_presets.py` (3).
- Failure modes: profiles differing only in brightness (the
  exact anti-pattern this system exists to prevent); exposure
  clipping felt/skin colour; dawn sky pastel-soft with no
  directional key (known Leap 3 weakness, still open).
- When: every shot starts from a named profile + timeline.
  When not: never hand-tune lights per frame — fix the profile
  so every future shot inherits the fix.

## 2. Animated lighting events

- Objective: light that performs — cascades, flicker,
  lightning, aurora — as seeded functions of time.
- Math: `lantern_cascade(t, count, start, stagger, ramp)`
  staggers per-lantern ignition; `fire_flicker(t, seed)` is
  bounded noise, not white noise; `lightning_schedule` +
  `lightning_intensity` give seeded strikes with decay;
  `aurora_state(t, intensity, seed)` drifts bands slowly.
  `animated_state(t, timeline, seed, lantern_count)` composes
  profile + events into one sample.
- Contract: deterministic per seed; intensities bounded
  [0, 1]-style ranges so exposure math downstream stays sane;
  events compose additively over the base profile.
- Code: functions above in `blender/lighting_profiles2.py`;
  weather-side lightning also exists in `environment/weather.py`
  — use one source per shot, not both.
- Adapter: sampled per keyframe/pose frame into practical
  light energy/colour and world strength.
- Scene use: lantern tree cascade (Leap 3), village windows at
  dusk, storm shots, aurora over snow village.
- Cost: O(lanterns) per sample. Tests: cascade ordering,
  flicker bounds/determinism, lightning decay.
- Failure modes: flicker at frame rate reads as compression
  artifact; cascade so fast it reads as a single switch;
  lightning without atmosphere change reads as a flash bulb.
- When: dusk/night/interior shots. When not: bright midday
  exteriors — practicals there are invisible budget.

## 3. Atmosphere, depth layers, god rays

- Objective: miniature depth — ridge layers, haze, foreground
  framing — that survives phone-size viewing.
- Math: `environment/layers.py` DepthLayer/LayerStack with
  per-layer parallax, haze factor, DOF blur, occlusion;
  `default_stack(focus_depth)` builds the standard stack.
  Atmospheric perspective lightens and cools distant layers
  toward the sky colour.
- Contract: layer order and haze factors are data; focus depth
  is explicit so DOF and haze agree about what is sharp.
- Code: `LayerStack`, `default_stack`; Leap-era
  `BackgroundLayers` in `blender/lighting_system.py` (3 ridge-
  forest layers, stars, aurora, felt clouds, foreground frame).
- Adapter: layer data → Blender collections/instances + fog;
  god rays come from atmosphere density + sun direction
  (volumetric or post), never triangle-fan meshes.
- Scene use: Leap 3 cliff diorama, sea of clouds, floating
  islands; ridge pines still read as felt triangles at phone
  size — known weakness, layered branch pines are the repair-E
  direction.
- Cost: geometry per layer; haze is shader/post cost.
  Tests: `tests/test_environment_vfx.py` (17, shared).
- Failure modes: uniform haze flattening the depth it should
  sell; god rays near-invisible in stills (Leap 3) — judge in
  motion and at phone size before adding more.
- When: exterior dioramas. When not: interiors — practicals
  and bounce carry depth there instead.

## 4. Procedural environment and weather

- Objective: seeded worlds (forest/islands/village) with art
  direction, and weather as blendable data.
- Math: `environment/procedural.py` — `ArtDirection` params
  (palette, jitter, density, scale) + seeded RNG →
  `generate_scene` / `forest` / `sky_islands` / `village`
  prop lists. `environment/weather.py` — 12 profiles (dust,
  embers, fireflies, fog, leaves, lightning, magic, pollen,
  rain, snow, storm, wind), `blend(a, b, f)` between profiles,
  `WeatherSystem` sampling.
- Contract: seed + art direction fully determine output;
  weather blend is continuous (no pop at profile switch).
- Adapter: props → Blender instances; weather params drive
  particle emitters (§5), fog, and light colour together.
- Scene use: snow village (Leap 2), island chain (Leap 3),
  fireflies at dusk, storm build over a shot.
- Cost: O(props) generation. Tests: seed determinism, blend
  endpoints, profile completeness.
- Failure modes: scatter without art direction = noise;
  weather changing particles but not light/fog reads as two
  different shots glued together.
- When: world-building. When not: locked close-ups.

## 5. Particles and the layered waterfall

- Objective: atmosphere you can feel — dust, fireflies, mist,
  spray — baked for random-access rendering.
- Math: `EmitterConfig` (rate, lifetime, turbulence, size/
  colour curves over life); `ParticleSystem` integrates and
  bakes to `ParticleBake`; 19 presets across atmospheric/fire/
  motion/smoke/water categories (`preset_names`, `get_preset`,
  `make_system`).
- Contract: seeded; bake samples any frame in any order with
  identical results; preset overrides are explicit kwargs.
- Code: `vfx/particles.py`; `waterfall_layers(width, height,
  flow, origin)` returns sheet/streaks/foam/mist/spray as a
  `LayeredEmitter` — the anti-ribbon rule from Leap 3, where
  the waterfall read as a flat ribbon.
- Adapter: baked particle states → instanced sprites/meshes in
  Blender per frame; mist/spray layers use soft alpha, sheet
  uses scrolling streak texture direction.
- Scene use: pond mist, sun dust, fireflies, waterfall,
  chimney smoke, magic motes.
- Cost: bake O(frames × alive); sample O(alive).
  Tests: preset registry, bake determinism, waterfall layer
  completeness.
- Failure modes: counts tuned in a still crawl or strobe in
  motion; uniform particle size reads as snow in every scene;
  waterfall layers moving at one speed collapse back to a
  ribbon.
- When: atmosphere beats. When not: clean product-style shots
  where particles only add noise.

## 6. Camera and materials (lighting's partners)

- Objective: lens and surface decisions that agree with the
  lighting profile instead of fighting it.
- Math: `cinematography/camera_rig.py` — quaternion rotation
  (slerp, continuity-fixed, no euler flip), dolly/truck/
  pedestal/pan/tilt/roll/crane/orbit/track/push/pull/zoom,
  `LensConfig` focal↔FOV, focus distance, rack focus, DOF from
  circle of confusion; `sample_trajectory` composes eased
  moves. `rendering/material_families.py` — felt/clay/yarn/
  wood/moss/stone/water/glass/metal/skin/fabric/fur/snow/wet
  families → `principled_bsdf_params`, `wet_variant`,
  `blend_families`, `evaluate_light_response`.
- Contract: camera state is data (`CameraState`); moves are
  pure functions state → state; family params validated by
  `family_errors` before material creation.
- Adapter: trajectory → Blender camera keyframes; families →
  Principled materials; DOF focus distance matches the depth
  stack's focus depth (§3).
- Scene use: slow push-in on the hero (hybrid stop-motion),
  orbit reveals, rack focus lantern → face; felt/clay surfaces
  under every mood profile.
- Cost: O(1) per sample. Tests:
  `tests/test_camera_materials.py` (19).
- Failure modes: quaternion discontinuity pop between
  keyframes; DOF so shallow the acting leaves focus; wet
  variant on felt reading as plastic.
- When: every shot names lens + move + families. When not:
  locked-off diorama shots — a still camera is a valid choice,
  made on purpose.

## 7. Grade and verification

- Objective: final colour as a repeatable post step, and
  numbers before opinions.
- Math: `blender/grade_post.py` bloom/saturation/vignette/
  grain in post (Blender compositor crashes headless on this
  VM, probe-verified exit 134 — do not retry it blindly).
- Contract: grade settings recorded with the render; loudness/
  stream checks via ffprobe (video-stream duration and frame
  count, not container duration alone).
- Adapter: frames → grade → ffmpeg mux.
- Scene use: Leap 3 measured −13.27 LUFS, TP −1.38 dBTP;
  synthesized score, NOT ear-verified — AUDIO VERIFIED is not
  claimed for any of these renders.
- Cost: post is cheap next to Cycles CPU render.
  Tests: brightness-pop validation (`animation/validation.py`).
- Failure modes: grade hiding an exposure problem that should
  be fixed in the profile; clipping highlights to fake
  "cinematic" contrast at phone size.
- When: every render candidate. When not: never grade before
  the lighting profile itself is right.
