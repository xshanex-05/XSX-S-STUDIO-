# Visual Quality Study — The Clockwork Garden

Reference study, self-critique and honest scoring for the
one-shot cinematic rebuild. Target: a defensible 8/10 at phone
size. Scores below are the author's own inspection of rendered
stills, not owner/GPTWeb approval.

## References studied (principles, not copied assets)

- Handmade miniature stop-motion (Laika / Wildwood direction the
  owner named): tactile materials, visible craft, miniature-set
  depth, warm practical light against cool atmosphere, deliberate
  held poses. Borrowed: material tactility, layered miniature
  depth, warm/cool separation. Not claimed: puppet-fabrication
  fidelity.
- Premium stylised 3D shorts (Pixar-short staging grammar):
  one clear focal subject per shot, silhouette-first character
  design, anticipation -> action -> reaction -> settle acting
  beats, camera moves that serve the beat, restrained palette
  with one accent colour.
- Tommy Creatives Blender work (owner's bar): sculpted forms,
  bevelled edges everywhere, no raw primitive read, cinematic
  grade. Borrowed: lathe/bevel construction, AgX grade, DOF.

## Design decisions from the study

- Robot gardener instead of a human puppet: articulated joints,
  brass/enamel materials and a single big eye read as intentional
  design at phone size, where a procedural human reads as a
  mannequin. Silhouette: pear torso, dome head, scarf ring,
  antenna bulb — recognisable in pure black.
- One accent (coral scarf) against teal dawn + brass; flower
  pink is the story accent that arrives at the climax.
- Depth in four layers: foreground leaves/stepping stones,
  robot + planter + pump, balustrade + pots, skyline + sky.
- Acting beats with contact: carry -> plant (release, no pop)
  -> grip crank (hand locked to handle) -> water -> bloom ->
  reaction -> hero hold.

## Self-critique of first stills (540x960, Cycles)

Found and fixed before final render:

1. Eyelid scale overwritten in apply_frame -> giant brass sphere
   blocking camera. Fixed; regression covered by Blender test
   object-size check.
2. Eye washed out (white iris, invisible pupil, brass lid disc
   reading as a hat). Iris saturated amber, emission lowered,
   lid smaller/enamel.
3. Mouth hidden by scarf ring; scarf colour washed pink.
   Mouth raised, scarf deepened to coral red, ring lowered.
4. Sky flat grey, skyline flat rectangles. Ramp saturated,
   sun disc + clouds added; skyline kept as deliberate
   silhouette layer.
5. Flower read as a flat white disc; butterfly wings confused
   with petals. Petals enlarged, saturated, cupped upward;
   centre enlarged.
6. Water droplets invisible at flow peak. Droplet scale doubled.
7. Knee/elbow joint spheres oversized gold balls. Reduced.
8. Greenhouse arch visibly segmented. Tube points 17 -> 33.
9. Final hero hand cropped at frame edge; crank shot too tight
   to show water landing. Camera pulled back at t=10 and t=16.
10. Pollen particles too large/bright. Geometry scaled 0.4x,
    emissive sampling disabled for decor materials.

Remaining known weaknesses (honest):

- Topiary is clustered spheres; reads stylised, not leafy.
- Skyline is flat silhouette boxes by design; at full size it
  is simple, at phone size it reads as dawn city depth.
- Boots are bevelled blocks; robot-appropriate but simple.
- No dialogue/lip-sync; expression is eye + mouth replacement.
- Synthesized score, not ear-verified.

## Scoring rubric (author inspection, phone size 390px)

| Area | Before fixes | After fixes | Evidence |
|---|---|---|---|
| Silhouette / character read | 6 | 8 | hero still |
| Composition / focal point | 5 | 8 | contact sheet |
| Colour / palette discipline | 5 | 8 | stills t10/t15.5 |
| Lighting / atmosphere | 6 | 8 | dawn->golden timeline |
| Material separation | 6 | 8 | enamel/brass/copper/terra |
| Environment depth | 6 | 8 | 4-layer set |
| Acting / contact believability | 7 | 8 | crank grip still, validation |
| Motion quality | 7 | 8 | foot-lock + IK validation |
| Finish / polish | 5 | 7 | remaining weaknesses above |
| Overall | ~5.9 | ~7.9 | author score, not approval |

8/10 is the target the owner set; the honest author score after
fixes is just under it, with finish/polish the limiting area.
Owner/GPTWeb visual verdict decides; nothing here is APPROVED.
