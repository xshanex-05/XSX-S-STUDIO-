# XSX Props + Background + Sound Demo v2

Owner verdict on v1: "Still bad a lot code to do." This cycle
attacked the weakest points first, same 14s timeline, procedural
code only, no AI images/textures, no samples/copyrighted music,
no deploy/post. Checkpoints preserved.

Run: `python3 -m animation.props_sound_demo`
Outputs: `xsx-props-sound-demo-v2.mp4`, `xsx-props-sound-demo-v2.png`,
contact sheet `output/preview/props-sound-v2-contact390.png`.

## What changed
1. Body sculpt (`character/body3d.py`): thicker tapered
   thigh/shin with trouser crease/fold grooves, coat skirt
   de-coned (30x7 grid, fitted waist, true front opening, fold
   ridges, asymmetric hem, edge trims), waist pinch/chest,
   deltoid/trapezius silhouette, knee ball removed, elbow
   capsule, bigger grounded shoes, wider offset scarf tail.
   Sheet: `body-sculpt-v2-sheet.png` (clay+colour).
2. Renderer alpha (`rendering/mesh_renderer.py`): Mesh alpha
   scalar/per-vertex; opaque z-buffer pass unchanged, translucent
   pass depth-tested, no depth write, far-to-near, identical on
   C and NumPy paths. Steam is now soft alpha puffs, light pools
   fade alpha to zero at rim (no more black-rock pools),
   reflection streaks elongated toward camera, glow discs,
   thinner alpha rain, fog sheets. Tests: `tests/test_alpha_props.py`.
3. Prop detail (`scene/props.py`, `scene/street3d.py`): train
   doors/frames/mullions/bogies/wheels/pantographs/roof units,
   track sleepers + girder truss, lantern frame/flame, crate
   planks/brace, barrel hoops, JAZZ enlarged and hung clear of
   pillars/head, neon border glow. Sheet: `props-alpha-v2-sheet.png`.
4. Sound (`audio/sound_design.py`): 3-layer rain with intensity
   drift, train Doppler/filter sweep/bogie clacks/rattle/brake
   squeal, thunder crack+rolling echo tails+sub, heel/splash/
   coat-swish footsteps, micro-crinkle paper, neon harmonics +
   flicker crackle, city traffic/horn, resonant drips.
5. Composition (`animation/props_sound_demo.py`): camera closer
   and offset, character fills frame, HOTEL/JAZZ readable,
   train visible in envelope beat, contact390 generated.

## Honest remaining bad points
- Character still doll/mannequin-family: joint seams in clay,
  shiny tight trousers, scarf tail still straight/tie-like from
  front, torso front flat, face/hat unchanged this cycle.
- Buildings/ground still flat-shaded planes; no dynamic shadows
  or true reflections; fog is alpha sheets + depth post pass.
- Steam subtle at phone size. Translucent pass is NumPy, so
  frames cost seconds; a C translucent rasterizer is next if
  render time matters.
- Sound is richer synthesis, still not recorded foley; thunder
  mostly sub-bass, phone speakers lose much of it; brake squeal
  and horn are measurement-set, not ear-verified.
- Visual approval not claimed. Owner verdict decides.
