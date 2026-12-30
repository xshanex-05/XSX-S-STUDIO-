# XSX Studio v16 Final Package (demo only)

Natural Motion & Character Readability. No deploy, publish,
commit, merge, or Part 1 integration. No visual approval
claimed; owner/GPTWeb verdict decides.

## Deliverables
- Demo: xsx-props-sound-demo-v16.mp4 (14.0s, 1080x1920, 30fps,
  H.264, AAC 48kHz stereo, 43,370,391 bytes, ffprobe verified)
- Poster: xsx-props-sound-demo-v16.png, xsx-v16-cinematic-390.png
- Comparison: xsx-v16-before-after-phone.png (v15/v16, 390 cols)
- Strips: xsx-v16-strip-envelope-pocket.png (7.70-9.10s),
  xsx-v16-strip-walk-start-stop.png (start/stop/restart)
- Character sheet: xsx-v16-character-sheet.png
- Audio metrics: xsx-v16-audio-metrics.json
- Evidence: xsx-v16-evidence.zip (flat; source checkpoint
  xsx-studio-v16-source.tar.gz as one top-level file)
- Checkpoint: checkpoints/xsx-studio-v16-source.tar.gz
  (v13/v14/v15 checkpoints preserved)

## Audio
ffmpeg loudnorm analysis on delivered file: -14.26 LUFS,
true peak -1.87 dBTP, LRA 9.50. Target -14 / TP <= -1.5 met.
Sound synthesized, not ear-verified.

## P0 Natural animation
- Envelope put-away authored 7.70-9.20s: both hands carry it
  down-left rolling to pocket angle, leading corner contacts
  left pocket mouth ~8.20s, flap lifts, right hand pushes it
  along the pocket axis while geometry is clipped at the mouth
  plane, so occlusion shrinks the visible envelope to zero.
  No alpha fade, no one-frame vanish, no slide to hip.
- Hands: no alpha crossfade ghost. Exactly one opaque hand set
  per side; release is a single-mesh pose blend (left at corner
  contact, right after pushing/slipping off top edge), then
  left palm pats the pocket twice. Visible pocket opening/welt
  geometry added on coat (coat_pocket_opening API in body3d).
- Walk: compensated gait, stride amp = sqrt(speed), phase rate
  compensated so primary planted stance foot travels backward
  at exactly scroll speed at start/full/stop/restart. Start,
  stop, restart pass through passing pose. Hips sway over
  stance foot, shoulders counter-rotate, bob dips at plant.
  v15 skate up to 1.24 u/s from stride ramp removed by design
  and tested.

## P1 Face & hair
- Eyes: iris/pupil larger, lash thicker/darker, limbal ring,
  lid shells deepened; iris/pupil/lash separate at 390px.
- Skin: desaturation halved, warmer midtone, specular cut;
  pale waxy forehead gone. Mouth lips taller/redder, deeper
  groove/corners, expression travel up.
- Fringe: lock tips define edge, deeper scallops, narrower
  varied locks, forehead gaps; less helmet. Ear shell fills
  to helix, helix/antihelix flatter, less ring-like profile.
  Identity proportions unchanged.

## P2 Hands / P3 Body
- Hand skin aligned to face material/albedo, digit profile
  tapered with joint variation, grip fingers less sausage,
  envelope contact preserved.
- Shoulder/arm merge improved, leg deformation and coat hem
  smoothing, coat silhouette/proportions preserved.

## Tests
55 tests OK together: v16 motion + v16 face + v16 hands +
v15 motion + v15 face + v15 hands (181s). Face track also
16/16 with v14. No stale bounds broken.

## Honest weaknesses
Face still stylised, not near-real; crown still one mass from
front, right temple lock pointed slab, ear still oval disc
with rim in profile, skin may read slightly tan/orange in
closeup, mouth still small at 390px. Hands read paler than
the warmer v16 face in some frames (face warmed after hands
were matched to v15 face; recheck at next pass). Envelope
insertion reads at phone size but pocket mouth is small and
partly behind scarf/coat edge; insertion is authored mesh
post-process, not cloth simulation. Walk legs still stiff
in strip, coat hem points remain. Sound not ear-verified.

## Next
Owner/GPTWeb verdict: pocket read clear enough, walk skate
gone at phone size, face/hands skin match, biggest weakness,
keep demo-only or Part 1 ready.
