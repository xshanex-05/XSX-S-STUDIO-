# XSX Props + Background + Sound Demo

14s vertical (1080x1920, 30fps) proof that the XSX Studio code
engine animates props, layered backgrounds and ambient sound
together. Original XSX noir; inspired only by the documentary
animated-infographic idea that props/background/sound carry a
scene. No copied assets or story, no AI images/textures, no
samples or copyrighted music. Everything is procedural code.

Run: `python3 -m animation.props_sound_demo`
Outputs: `xsx-props-sound-demo.mp4`, `xsx-props-sound-demo.png`

## Timeline
- 0-5s: detective walks the wet street (ground-locked scroll),
  elevated train passes overhead, flying cars cross, neon
  HOTEL/BAR/JAZZ flickers, lantern swings in the foreground.
- 5-8.4s: stops, holds the envelope (finger grip), camera
  pushes in, paper rustle at the grip, train finishes passing.
- 8.4-10.5s: lightning flash + thunder, looks up.
- 10.5-14s: walks on, camera pulls back, steam/ripples/drips.

## Reusable systems added
- `scene/props.py` — animated prop/background layers as pure
  functions of time/scroll: elevated train + track/pillars,
  flying cars with light trails, swinging lantern + moving
  light pool, steam vents, puddle ripples, crates/barrel,
  foreground parallax pillars. Shared event constants
  (TRAIN_START/END, THUNDER_T, PAPER_T, footfall_times,
  lightning_intensity) are the visual/audio sync contract.
- `audio/sound_design.py` — all-synthesized stereo soundtrack:
  rain bed, city hum, neon buzz gated by the sign flicker
  function itself, train whoosh pan + rail clacks + rumble,
  thunder after the flash, footstep splashes at real walk
  footfall times, envelope paper rustle, awning drips.
  Loudness-normalised on mux (ffmpeg loudnorm, -14 LUFS,
  -1 dBTP target).
- `animation/props_sound_demo.py` — shot choreography: clip
  blending (walk/envelope/idle), camera push/pull, lightning
  wash, fog/grade/finish, parallel frame rendering.
- `scene/street3d.py` — one-line fix: light-pool fade colour
  darkened so pools read as wet reflections, not snow.
- `tests/test_props_sound.py` — 8 regression tests: train
  crossing, lightning envelope, footfall phase, prop motion,
  soundtrack levels and event sync energy.

## Honest limitations
- Character is still the mannequin-family body (thin legs, cone
  coat, visible joint masses); this demo proves props/background/
  sound, not final character quality.
- Steam is solid pale quads (renderer has no alpha), kept dark
  and small so it reads as vapour, not blocks.
- Light pools/reflections are baked vertex colour, no dynamic
  shadows or true reflections; fog is a depth post pass.
- Sound is synthesized ambience, not recorded foley; rain/train/
  thunder read clearly, paper/drips are subtle by design.
- JAZZ sign is partly occluded by the character/track in some
  beats; HOTEL and BAR stay readable.
