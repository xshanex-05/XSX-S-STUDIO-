# XSX Studio Blender Pipeline Proof — 29 Dec 2026

Reference: Tommy Creatives reel (facebook.com/reel/1714230963773695),
caption says a prompt alone does not get his recent videos; the reel shows
the Blender steps behind them. Connector returned caption/metadata only,
not frames, so the level is judged from the caption + known Blender
workflow standard, not frame-by-frame. No visual approval claimed;
owner/GPTWeb verdict decides.

## The honest gap

Current XSX code engine (v16 + multi-story) is a custom Python z-buffer
renderer. It proved stories, acting beats, prop continuity. Its ceiling:
flat procedural shading, no true global illumination, no PBR material
response, no depth of field, no volumetrics, characters read stylised/toy
at close range, environments are simple boxes with painted detail.

A Blender workflow at Tommy's level is a different stack:
model/sculpt -> UV + PBR textures -> rig + weight paint -> animation
(Graph Editor, NLA) -> lighting (HDRI + practicals) -> Cycles/Eevee ->
compositor (bloom, mist, grade) -> edit. The quality comes from real
light transport, material response, DOF, and hours of asset work per
shot, not from a prompt and not from renderer code alone.

Gap by area:
- Lighting/rendering: Blender Cycles closes this immediately (GI, glossy
  wet reflections, soft shadows, DOF, AgX). Proven in this shot.
- Environment: Blender closes most of it with procedural materials +
  modeled detail; hero sets still need hand modeling/texture time.
- Character: Blender does NOT close this by itself. A code-built
  primitive character in Blender is still a primitive character. Real
  level needs sculpted/retopologized mesh, proper topology, rig,
  weight paint, facial shape keys, hair system. That is the biggest
  remaining gap and it is asset labor, not tooling.
- Animation: Blender rig + IK + constraints would beat FK code limbs,
  but only once a real rig exists.
- Speed: code engine renders ~2.8 CPU-s/frame at 1080x1920. Cycles CPU
  on this VM (4 shared cores, no GPU) is ~24 s/frame at 450x800/8spp adaptive (50 s at 16spp)
  adaptive, 12.2 min for one 1080x1920 still (96spp adaptive). Eevee headless did not
  finish shader compile in 2.5 min (llvmpipe) and was killed. A GPU
  machine or render farm is required for episode-length Blender work;
  this VM can do proof shots and short clips only.

## What was built (engine preserved, nothing overwritten)

New folder only: xsx_studio/blender/
- build_noir_shot.py — fully procedural scene builder (713 objects):
  rainy noir alley, brick buildings with procedural brick/noise PBR,
  200+ lit/dark windows with mullions, fire escapes, pipes, AC units,
  crates/barrels/dumpster, catenary wires, JAZZ cyan + ROOMS amber +
  BAR red neon text signs with matching point lights, street lamps with
  spotlights, wet asphalt (noise-driven puddle roughness + bump),
  detective character (lathe coat, fedora, red scarf, envelope),
  particle rain streaks, camera push-in with DOF, neon flicker,
  walk bob/sway, scarf/coat follow-through. Cycles, AgX.
- postprocess.py — bloom (bright-pass, 3 scales), split-tone,
  vignette, grain. Documented compositing step, not hidden.
- output/xsx-noir-blender-proof.blend — saved scene, reopenable.
- Blender 5.2.6 LTS installed at ~/workspace/.tools/blender
  (official tarball via Berkeley mirror, SHA256 verified against
  release checksum file; download.blender.org returned 403 direct).

## Proof shot

Same XSX noir world as v14-v16 (JAZZ alley, detective, red scarf,
envelope) rebuilt in Blender so the comparison is honest: same subject,
different stack. Still 1080x1920 Cycles + graded version; animation
60 frames (2.0 s @30fps) 450x800 rendered at 8spp adaptive + OIDN denoise, graded, encoded 720x1280.

## Weaknesses (honest)

- Character is still primitive-built: toy proportions, simple face,
  no fingers articulation in motion, coat is a lathe shell.
- Windows are emissive cards, no interior parallax.
- Rain streaks are instanced cylinders, readable but simple.
- No volumetrics (CPU cost); atmosphere is light + wet reflection +
  bloom instead.
- Animation is whole-body bob/sway, not a rigged walk cycle;
  legs do not step. This proves camera/light/material, not acting.

## Recommended path to Tommy level

1. Keep code engine for story/acting previs and fast iteration.
2. Blender for hero shots: environment + lighting + camera (proven).
3. Character step-change needs a real asset: sculpt or licensed base
   mesh + retopo + Rigify rig + shape keys. Owner decision (time /
   licensing / paid assets) before starting.
4. GPU access decision before committing to episode-length Cycles.
5. No deploy/publish/commit/Part 1 integration done.
