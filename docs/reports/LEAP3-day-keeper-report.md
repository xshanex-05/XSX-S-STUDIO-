# Leap 3 — The Day Keeper: heavy lighting + visual background system

Owner order (30 Dec 2026 night): "အခု Heavy ကြီးတွေ ထပ်ရေးတော့
Lighting visual background အကုန်" — write the heavy stuff now,
lighting, visual, background, all of it. Standing rules from earlier
that night still apply: big things only, best only, no tiny-increment
reports, techniques must stay reusable forever, lots of tokens on the
work itself. Demo-only: no deploy/publish/commit-to-production/Part 1.
No visual approval claimed; owner/GPTWeb verdict decides.

## What was built (the system, not just the scene)

### `blender/lighting_presets.py` — mood library (pure data)
9 complete lighting states: dawn, golden, midday, dusk, moon_night,
snow_night, storm, interior_warm, neon_noir. Each preset carries the
whole look: 4-stop sky gradient, sun/moon disc colour+direction,
key/rim/fill/bounce rig colours+energies+positions, fog colour+
density, exposure, practical-light multiplier, star strength,
god-ray strength, cloud colour, horizon glow. Any two presets
interpolate (`lerp_preset`, `preset_at` timeline) — a day cycle is
just a timeline of preset names. No bpy import; covered by
`tests/test_lighting_presets.py` (schema, endpoints, continuity).

### `blender/lighting_system.py` — the rig
- **SkyRig**: procedural world sky shader — 4-stop gradient on view
  direction, horizon glow band, sun/moon disc + halo from dot-product
  powers. Every value keyframable from presets.
- **LightRig**: 5-point miniature-set rig (key / rim / fill /
  ground-bounce area lights that travel with the sun) + practical
  registry (lantern/window point lights and emissive materials scaled
  by the preset, so practicals take over at night automatically),
  flicker, lightning flash helper, exposure keyframing.
- **Atmosphere**: depth-haze volume cube behind the subject, colour
  and density preset-driven.
- **BackgroundLayers**: layered miniature backdrop with atmospheric
  perspective — far/mid/near silhouette ridge forests (merged pine
  meshes) whose colours re-tint per preset, star field, moving
  sun/moon disc + halo, drifting felt cloud clusters, aurora ribbons
  that fade in with night, god-ray cones angled from the sun,
  foreground framing pines for DOF depth.
- **ParticleField**: generic floating motes (sun dust, fireflies,
  petals, embers) with drift + twinkle, intensity driven by a chosen
  preset value.
- **LightingWorld**: one-call umbrella — declare a preset timeline,
  call `apply(t, frame)` per held pose, everything interpolates and
  keyframes itself.
- **Camera**: tracked camera + keyframed dolly/pan path with
  stop-motion handheld jitter. `setup_cinematic` render settings.

### `blender/grade_post.py` — cinematic grade (post)
Bloom (bright-pass gaussian, screen blend), saturation, warm/cool
split-tone, vignette, seeded film grain. Pure PIL+numpy.

**Why not Blender's compositor:** verified by probe renders this
session — assigning ANY `compositing_node_group` (even a passthrough)
aborts headless renders on this VM (exit 134; libEGL missing, GPU
compositor path). Glare/HueSat/mask/mix and RenderLayers variants all
abort identically. `lighting_system.grade()` still builds the node
group for GUI machines, with the warning in its docstring; production
grade is `grade_post.py`, same look, works everywhere.

## The proof scene — `blender/leap3_daycycle.py`
One cliff-top miniature set, the Seed Keeper girl + fox, and the
entire visual transformation comes from the preset timeline
dawn → golden → dusk → moon_night over 8 seconds, stop-motion on
twos. New set pieces in the handmade language: cliff diorama over a
sea of clouds, three floating islands (pine + lantern, bobbing),
waterfall ribbon, arching lantern tree, reflective pond with lily
pads, birds crossing at golden hour. Story: she walks to the cliff
edge at dawn, watches the day turn, raises her lantern at dusk, the
night answers with fireflies and aurora; fox sits beside her.
Score synthesized (`leap3_audio.py`): dawn birds, day wind +
footsteps, dusk lantern chime, night crickets + music box.

## Iteration notes (honest)
- First stills were washed out: sky stops too pale, ridge emission
  too strong, god-ray cones reading as solid triangles, fog too
  dense, cloud sea as white pillows, floating islands reading as
  UFOs (their pines were built at ground z=0 and hidden), pond rim
  as a grey pot, girl cropped at frame edge at dawn, lantern
  floating away from the raised hand.
- Fixed in the system where the system was wrong (preset sky/fog
  values, ridge haze factors + emission, god-ray alpha, cloud
  emission) and in the scene where the scene was wrong (island pine
  lift, start positions, lantern hand alignment, pond, cloud sea
  depth). Dawn zenith deepened so dawn ≠ golden.
- Remaining weaknesses: sky is still soft/pastel at dawn (AgX +
  miniature felt look — deliberate, but owner may want harder
  contrast); ridge pines read as felt triangles at phone size;
  waterfall is a translucent ribbon, not falling water; god rays are
  subtle to the point of near-invisible in stills; sound synthesized,
  not ear-verified; render is 360x640 upscaled, soft at full size,
  phone-intended. Exact Laika/Wildwood level still not claimed.

## Reuse contract
Next world = new set + cast posing + a preset timeline. Lighting,
sky, background layers, atmosphere, particles, grade and camera are
imported, not rewritten. New moods = new dicts in
`lighting_presets.py`. This replaces the hand-placed 3-light +
flat-world-colour setup every previous world copied.
