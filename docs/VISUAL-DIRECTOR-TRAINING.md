# Visual Director Training — XSX Studio (Part B)

Date: 2027-01-01 (Asia/Yangon). Purpose: turn professional
stop-motion references into production rules for this repo's
Blender/Cycles pipeline. Principles only — no copying of characters,
sets, costumes, or shots from any reference. No score and no
approval are claimed here. Companion: 
`docs/VISUAL-QUALITY-ROOT-CAUSE-AUDIT.md` (Part A) for why the
Lantern Keeper v1/v2 look failed.

How to use this file: before building a scene, pick the reference
whose problem matches yours, read its breakdown, then run the
checklists in §8–§10. A scene does not go to full render until the
pre-render gate (§9) passes on stills at phone size (390px wide).

## 1. LAIKA — Wildwood (the owner's named direction)

References:
- Dragonframe, "Wildwood by LAIKA Studios":
  https://www.dragonframe.com/blog/wildwood-by-laika-studios/
- ACM SIGGRAPH Blog, "Where Stop-Motion Craft Meets Code: LAIKA's
  'Wildwood'":
  https://blog.siggraph.org/2026/11/where-stop-motion-craft-meets-code-laikas-wildwood.html/
- Animation Magazine, "'Wildwood': The Making of LAIKA's Magical
  Stop-Motion World":
  https://www.animationmagazine.net/2026/10/wildwood-the-making-of-laikas-magical-stop-motion-world/

What the sources establish: a two-hour-plus stop-motion feature
shot across 130+ sets over four-plus years; 142,000+ individual
replacement faces (a full face per frame a character appears in);
new puppet materials/mechanisms (flexible silicone, animatable
muscles, "jetpack" fine-positioning rigs, inflatable "breathers"
for chest movement); a shape language for trees/leaves/rocks/ivy
designed once and repeated through a library; practical puppets,
costumes, and set elements scanned into digital assets; facial
performance integrated between stop-motion animators (live-action
reference first) and CG facial animators.

Breakdown for this pipeline:

- Character: life is engineered, not decorated. Breathing, muscle
  flex, and micro-positioning are mechanisms with controls. Our
  equivalent: every hero character needs named controls for
  breath (chest scale/offset), weight shift, and gaze — as clip
  channels, not sine waves added in a pose function.
- Environment: one shape language, repeated. Trees, rocks, and
  ivy share a designed vocabulary, then vary. Our equivalent:
  design 3–5 profile families (pine tier, rock, fern, hut timber)
  as lathe/sweep/sculpted forms and instance them with variation;
  never one-off primitives per tree.
- Material: fabrication establishes the look, digital reproduces
  it. Feather/textile/resin properties are captured, not guessed
  in a shader. Our equivalent: material families
  (`rendering/material_families.py`) must be look-devved on a test
  sphere + hero prop at final resolution before the scene build,
  and the scene must use those exact parameters.
- Lighting/composition: miniature sets are built to be lit and
  shot from planned angles across many sets. Our equivalent:
  shot list first (`production/director.py`), set built for those
  angles, foreground/mid/background layers placed for the lens —
  not a diorama orbited afterwards.
- Acting: live-action reference → approved performance → facial
  pass. Our equivalent: block acting as clips with beats
  (anticipation/action/reaction/settle), approve on a playblast
  or stills, then add facial replacement; never tune acting by
  re-rendering full frames.

Rule W1: If a form will repeat (trees, stones, houses), it comes
from a designed library with at least three silhouette variants.
Rule W2: Stillness must still act — breath, gaze, and weight
channels are mandatory in every hero clip, including holds.

## 2. LAIKA — Kubo and the Two Strings (replacement faces, hard edges)

Reference:
- fxguide, "Kubo and the Two Strings: Rapid Prototyping evolves":
  https://www.fxguide.com/quicktakes/kubo-and-the-two-strings-rapid-prototyping-evolves/

What the source establishes: replacement faces split into upper
(brow) and lower (mouth) parts that recombine; Kubo alone had
11,007 mouth and 4,429 brow expressions (48M combinations);
hard-edged character design (Monkey's hair, Beetle's angular face)
forced a printer/process change rather than softening the design.

Breakdown:

- Character: expression range comes from a *system* (independent
  brow + mouth + eyelid/eyeball mechanisms), not from scaling a
  mouth tube. Our equivalent: `handmade_system.ReplacementFaces`
  and `animation/facial.py` replacement mode must carry brow,
  mouth, and lid as separate swappable sets with a named library
  (neutral, notice, wonder, effort, settle minimum) authored
  before the scene, not one mouth scaled by `wonder`.
- Environment/material: design intent outranks tool convenience —
  when the process could not reproduce hard edges, the process
  changed. Our equivalent: if Cycles/denoise at the chosen
  resolution cannot hold an edge or texture, change resolution/
  samples/construction; do not soften the design to fit 2spp.
- Acting: facial performance is pre-authored geometry swapped per
  frame. Our equivalent: facial keys are discrete states on held
  poses in stop mode; smooth mode may crossfade, stop mode must
  snap (already the `facial.py` contract — enforce it in scenes).

Rule K1: No hero face ships with fewer than five authored
expression states plus blink and gaze. Scaling one feature is not
an expression system.

## 3. LAIKA — Coraline (miniature set craft, substituted materials)

Reference:
- LAIKA Hidden Worlds, "Coraline":
  https://www.laikahiddenworlds.com/coraline

What the source establishes: 28 Coraline puppets (main puppet
9.5 inches), 207,336 possible face combinations; the Magic Garden
used 1,300+ sq ft of fake fur as grass, silicone thimbles as
lilies, superglue/baking soda as snow, ping-pong balls as flower
centres, popcorn as cherry blossom, 40 handmade orchard trees;
130+ sets, 18-month shoot after two years of pre-production;
3D printing pioneered for replacement faces.

Breakdown:

- Environment: miniature worlds read through *material
  substitution at the right scale* — fur reads as grass because
  fibre length matches the puppet scale. Our equivalent: every
  surface needs a scale check. Felt fibre, moss clumps, bark
  ridges, and stitch size must be sized relative to the character
  (state the character's height in scene units and derive detail
  size from it), then verified visible at 390px. Detail smaller
  than ~2px at delivery size is deleted, not kept for credit.
- Character/costume: multiples, backups, wear. Our equivalent:
  costume is a designed layer with seams, closures, and wear
  variation, built as forms (not a cone + apron ellipsoid).
- Production: two years of pre-production before shooting. Our
  equivalent at our scale: design stills and a clay render are
  approved before animation; animation is approved before the
  full render. Skipping pre-production is what produced 288
  finished frames of a rejected look.

Rule C1: State character height and detail scale in the scene
header; any detail that cannot be seen at 390px is removed or
enlarged. Rule C2: Clay/unlit still approval precedes materials;
material still approval precedes animation.

## 4. LAIKA — Missing Link (scale, costume engineering, sets)

Reference:
- Animation World Network, "Set Visit: Go Behind the Scenes of
  LAIKA's 'Missing Link'":
  https://www.awn.com/animationworld/set-visit-go-behind-scenes-laikas-missing-link

What the source establishes: 1,486 shots, 110+ sets / 65 locations;
puppets built ~20% smaller than previous films so sets and the
largest character stayed animator-friendly; all costume fabrics
created in-house, nothing off the shelf, with wire mesh in fabric
for controlled creasing; full-colour resin replacement faces on
every puppet (106,000+ faces); miniature + full-scale set
combination for distance.

Breakdown:

- Character/costume: cloth behaviour is engineered (wire mesh =
  poseable folds). Our equivalent: scarf/coat tails use
  `handmade_system.ClothChain` or cloth-bake with authored fold
  shapes at key poses; a torus scarf + box tail cannot fold, so
  it reads as a prop, not clothing.
- Environment/composition: scale is chosen for the shot, and
  distance is faked with layered scales. Our equivalent: choose
  character-to-set scale per shot list; background layers are
  simpler, lower-contrast silhouettes (value + saturation falloff),
  foreground framing is near-black and out of focus — the v2 value
  layers were the right instinct, but they must be built into the
  set, not patched by renaming materials after the build.
- Lighting: many sets, each dressed for its lighting. Our
  equivalent: lighting preset per shot (`lighting_presets.py` /
  `lighting_profiles2.py`) with practicals registered, not
  hand-placed area lights tuned after a full render.

Rule M1: Costume/cloth must have a fold/crease control or a baked
fold shape at every key pose. Rule M2: Depth is three value
layers minimum, checked in a greyscale still before colour.

## 5. Aardman — Wallace & Gromit (animatic first, readable performance)

Reference:
- Aardman (official), "Behind the Craft - Wallace & Gromit: Shot
  On iPhone":
  https://www.aardman.com/latest-news/2025/june/behind-the-craft-wallace-gromit-shot-on-iphone/

What the source establishes: every film starts as storyboard/
animatic, which is the blueprint; framing template overlaid on
drawings for an unusual canvas; silent action had to be totally
readable at any size; trees hand-glued foliage trimmed like
bonsai; practical lights programmed and sequenced frame by frame.

Breakdown:

- Composition: framing is solved in drawings with the delivery
  canvas overlaid. Our equivalent: storyboard/animatic frames at
  9:16 with TikTok safe areas, approved before set building.
  Camera moves are planned in the animatic, not discovered by
  lerping between five positions in code.
- Acting: silent readability — story and performance must read
  without dialogue, at any size. Our equivalent: mute test. If
  the beat (notice, reach, lift, wonder) does not read muted at
  390px, the acting/staging is wrong, regardless of render
  quality. Exaggerate pose silhouettes; hold key poses longer.
- Environment/material: foliage is sculpted (glued, trimmed),
  practicals are real lights sequenced per frame. Our equivalent:
  canopy is sculpted clusters with trimmed silhouettes and gaps,
  and every emissive object that matters has a matching practical
  light whose intensity is animated as data (the v2 lantern
  lesson: light does the work, emission only sells the source).

Rule A1: No set build before an approved 9:16 animatic with safe
areas. Rule A2: Mute + 390px readability test gates animation.

## 6. Guillermo del Toro's Pinocchio (material = character)

Reference:
- Animation World Network, "'Guillermo del Toro's Pinocchio': The
  First Puppet of His Kind":
  http://www.awn.com/animationworld/guillermo-del-toros-pinocchio-first-puppet-his-kind

What the source establishes: Pinocchio's body/skeleton entirely
3D-printed (resin + steel) so he reads as a solid wooden object,
while human characters use mechanical (geared) faces and silicone
skin; replacement faces split at the eyeline; fabrication teams
for armature, casting, costume, hair, paint.

Breakdown:

- Character/material: what a character is *made of* is the design.
  Wood, silicone, felt, brass must differ in form, edge, specular,
  and movement — not just albedo. Our equivalent: material family
  assignment is a design decision recorded per character/prop
  (clay skin vs felt coat vs yarn hair vs brass robot), with
  distinct roughness/sheen/subsurface/edge treatment from
  `rendering/material_families.py`, verified in a material still
  under the shot's lighting.
- Acting: mechanical faces give continuous micro-expression;
  replacement faces give discrete states. Choose per character
  and stay consistent. Our equivalent: do not mix smooth mouth
  scaling with stop-motion holds; pick replacement (stop) or
  continuous (smooth) per profile, as `facial.py` already defines.
- Environment: sets/props built to the same fabrication standard
  as puppets. Our equivalent: hero props (lantern, pump, boat)
  get lathe/profile construction and wear; background props may
  simplify, hero props may not be cylinders with a torus handle.

Rule P1: Every hero character/prop has a named material family
with edge and specular behaviour distinct from its neighbours.
Rule P2: Hero props are profile-built (lathe/sweep/sculpt), never
raw primitives.

## 7. Isle of Dogs (handmade imperfection, practical elements)

Reference:
- Animation World Network, "Made by Hand: The Puppets of 'Isle of
  Dogs'": https://www.awn.com/animationworld/made-hand-puppets-isle-dogs

What the source establishes: 1,105 animatable puppets + 2,000
background characters by 70+ fabricators; puppets in five scales;
hero pack ~16 weeks each; dozens of sculpts iterated with the
director picking elements; ball-and-socket facial armatures for
dogs, replacement faces for humans; fur as a deliberate,
controlled problem.

Breakdown:

- Character: design is iterated in sculpt form, picking the best
  elements across attempts. Our equivalent: character approval is
  a clay turntable + expression sheet still, iterated before
  rigging/animation. One build pass straight to a film is how a
  cone-dress silhouette survives three versions.
- Material/acting: fur/hair is controlled imperfection — alive
  but directed. Our equivalent: hair locks and scarf follow-
  through use seeded imperfection (`animation/stop_motion.py`)
  with authored key shapes; random jitter on the root is not a
  substitute for directed secondary motion.
- Composition: multiple puppet/set scales for different shots.
  Our equivalent: build hero assets for the closest shot they
  appear in; do not reuse a wide-shot asset in a close two-shot
  (the Ferry passenger eye problem).

Rule I1: Hero character passes clay turntable + expression sheet
before animation. Rule I2: Asset detail level is set by its
closest shot.

## 8. Cross-reference production rules for this pipeline

Character:
1. Silhouette first: unlit clay still at 390px must identify the
   character and pose without colour or texture.
2. Designed profiles: lathe/sweep/sculpted forms with asymmetry;
   primitives only as hidden cores or background filler.
3. Expression system: brow + mouth + lid + gaze, five states
   minimum, discrete in stop mode.
4. Breath, weight, gaze channels in every clip, including holds.
5. Costume as engineered cloth with fold control, seams, closures.

Environment:
6. Shape-language library for repeated forms, three variants
   minimum, instanced with variation.
7. Three value layers (foreground framing / mid subject /
   background silhouette) verified in greyscale.
8. Detail scale derived from character height; sub-2px detail at
   delivery size is enlarged or deleted.
9. Set built for the shot list angles; animatic with 9:16 safe
   areas approved before building.

Material:
10. Named material family per hero surface; distinct edge,
    specular, sheen/subsurface behaviour; look-dev still under
    shot lighting before scene build.
11. Handmade read comes from form + edge + surface breakup at
    visible scale, not micro-bump alone. Breakup wavelength must
    survive the chosen resolution and denoiser.

Lighting:
12. Preset-driven rig (`lighting_presets.py` /
    `lighting_profiles2.py` + `lighting_system.py`) with
    practicals registered; no per-scene hand-placed balance.
13. Practicals: emissive source capped below clipping, matching
    light does the illumination, bloom in post only lifts
    already-bright warm pixels (v2 post pattern, kept).
14. AgX view transform for new scenes; check face exposure at the
    brightest practical beat, not only in the wide shot.

Composition/camera:
15. Shot list validated by `production/director.py` before
    rendering (coverage, axis, eyeline, scale progression).
16. One focal subject per shot; hero framing keeps all story
    characters in frame with headroom for raised props.
17. Camera moves serve beats; cuts on held-pose boundaries in
    stop mode.

Acting/animation:
18. Performance authored as clips through ClipEngine →
    ShotSampler → `apply_shot_sample`; no scene-local pose
    formulas bypassing the engine.
19. Contact is solved, not approximated: IK + world-locked foot
    plants, hand target = prop grip, release with no pop
    (v3/Clockwork/Ferry validators are the enforcement).
20. Anticipation → action → reaction → settle per beat; key poses
    held, in-betweens serve the keys; mute/390px readability gate.

Render/finish:
21. Native resolution is the delivery claim; any upscale is
    labelled. Samples/denoise chosen so intentional texture
    survives — test on a hero still, not by habit (2spp default
    is retired for hero scenes).
22. Post/encode scripts take CLI paths; no hardcoded personal
    directories; verified encode (`scripts/encode_cinematic.py`
    pattern) with ffprobe evidence.
23. Tests must include at least one rendered-still check per
    scene (framing, value layers, contact) in addition to code
    tests. Code PASS is never reported as visual PASS.

## 9. Pre-render gate (all must pass on stills, phone size)

- [ ] Animatic 9:16 with safe areas approved.
- [ ] Clay/unlit stills: silhouette + pose read at 390px.
- [ ] Greyscale stills: three value layers separate; subject is
      the highest-contrast area.
- [ ] Material still: hero families distinct under shot lighting;
      practical source not clipped to white.
- [ ] Expression sheet: five states + blink + gaze read at 390px.
- [ ] Contact stills: feet planted, hand on grip, prop release
      frame checked.
- [ ] Framing stills: all story characters + raised prop in
      frame at hero beat; no cropped companion.
- [ ] Mute test: beats read without audio.
- [ ] Render test: one hero frame at final res/samples; texture
      survives denoise; upscale (if any) labelled.

## 10. Per-scene checklist (copy into the scene report)

- [ ] Reference chosen and principle named (not copied design).
- [ ] Shape-language library used for repeated forms.
- [ ] Character clay turntable + expression sheet approved.
- [ ] Lighting preset + practical registry recorded.
- [ ] Shot list validated; cuts on held poses (stop mode).
- [ ] Performance via clips/engine only; validators PASS.
- [ ] Pre-render gate (§9) evidence attached (contact sheets).
- [ ] Native res/samples/transform recorded; upscale labelled.
- [ ] Post/encode paths are CLI arguments; ffprobe evidence saved.
- [ ] REPORT.md header + MEMORY.md current-state updated to the
      actual branch/HEAD in the same batch.
- [ ] Status stated honestly: IMPLEMENTED / TESTED / VISUALLY
      VERIFIED only as earned; no approval claimed without the
      owner's verdict.
