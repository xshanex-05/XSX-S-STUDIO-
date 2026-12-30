# XSX Studio progress — face asset pass (v3) + front 3/4 kite hero (batch4)
Continuing under the Dec 28 order ("don't keep saying finished, keep
working"). Not a finish claim, no visual approval claimed — owner/GPTWeb
verdict decides. No deploy/publish/commit/merge/Part 1 integration.
Checkpoints v5, v8, v13–v16 and batch1–3 outputs untouched;
character_v2.py untouched (md5 53ff965e74b23825152330c9d4552fb4).

## What changed
- `blender/character_v3.py` (new file, same joint rig + parts dict as v2,
  drop-in for hero scripts): face rebuilt weakest-first.
  - Cheek/jaw/chin ellipsoid "balls" removed entirely; structure moved
    into the head-mesh deformation: planar cheek blend, zygomatic ridge,
    deeper under-cheek hollow, straighter jaw taper, masseter mass at the
    back jaw corners only, wide flat chin with under-chin tuck.
  - Eyes: smaller almond ball set deeper, iris larger relative to visible
    white, pupil added, upper lid cap covering the top of the ball,
    socket shadow is dark skin (v2 used lip pink, which ringed the eye),
    eyeWhite dimmed. Pass 1 added a lash-line torus + 34° lid droop and
    read as sad eyeliner eyes — removed/flattened in pass 2.
  - Nose narrower bridge, smaller tip/wings, set closer to the face.
  - Mouth wider/flatter; brows on the ridge, inner end lower.
  - Sideburns shortened/tucked (pass 1 hung like black ear tags);
    fringe swept back/up (read as a black cap when hatless); ears smaller.
- `blender/face_v3_proof.py`: v2 vs v3, identical camera/lighting/
  materials, front + three-quarter, 540x960.
  Sheet: `blender/output/hero4/hero4-face-sheet.png` (+ `-phone390`).
  At phone size v3 is visibly cleaner: no balls, no ear tags, smaller
  nose, clean jaw plane. Eyes still round/staring with a visible
  lower-lid crescent; brows still slab-like; nose tip still a small ball.
- `blender/hero_batch4.py`: front three-quarter kite acting (faces to
  camera, heads up at the kite — batch3 was mostly back-facing),
  120 frames / 4.0s take (batch3 heroes were 2.5s and looped in 6s).
  Sky: graded dusk backdrop (amber horizon → rose → violet → indigo)
  replacing flat brown; dusk cloud bands with slow drift; darker coats.
  Beats: tense watch → kite catches wind and climbs, main steps in arm
  up → partner hop + hands up, settle. String re-aimed hand→kite.
- `shorts/make_batch4.py`: ONE 6s proof short, 1080x1920 30fps:
  4s action + 2s held end frame slow push-in (no loop), hook
  "IT FLEW / AT LAST", wind + sting synth, two-pass measured loudnorm.
  Output `shorts/output/batch4/xsx-b4-01-kite-front.mp4` (+ poster,
  verification.json). Measured loudnorm final: -14.02 LUFS,
  TP -5.43 dBTP (pass, no correction pass needed).
  Sound synthesized, not ear-verified.

## Render settings / time
- Hero: 405x720 Cycles CPU, 2spp adaptive (thr 0.06) + OIDN, same recipe
  as batch3 — but ~15s/frame vs batch3's ~6s/frame (emissive sky
  backdrop + cloud geometry). 120 frames ≈ 30 min. Encoded 720x1280.
- Face proof stills: 540x960, 16spp (v2+v3 pass 1) / 8spp (v3 pass 2),
  ~95s / ~50s per still.

## Honest remaining weaknesses (next weakest first)
- Eyes still doll-adjacent: round aperture, white below iris, lower-lid
  crescent; brows are dark slabs; no eyelid crease. Next face step.
- Nose tip still reads as a small ball front-on; nostril wings bumpy.
- Skin pale/washed under warm key; hair still cap-like hatless.
- Clouds are flat dusk bands (better than brown pancakes, still simple);
  amber horizon mostly hidden behind parapet/buildings.
- Partner's raised arm reads flute-like mid-shot; coats still dress-like
  at the skirt; hands stiff in close view.
- 405x720 upscale softness unchanged; CPU ceiling worse with backdrop
  (~15s/frame) — a 6s all-action hero would be ~45 min.
- Sound synthesized, not ear-verified.

## Next
Eye aperture pass (almond lid shape, crease, iris placement) before any
new face closeup; then tick bench/visitor framing fix from batch3 list;
consider baking sky gradient to a texture to recover render speed.
