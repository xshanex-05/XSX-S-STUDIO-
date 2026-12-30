# XSX LEAP — The Seed Keeper (major redesign proof)

Owner said: not liking it, stop doing small things, do big things.
This is the answer: a new world, not another batch of tweaks.
No deploy / publish / commit / Part 1 integration. Demo proof only.
No visual approval claimed — owner/GPTWeb verdict decides.

## What changed (big, not small)

| | Before (batch1–7) | Leap |
|---|---|---|
| Character | detective v2–v6, ear/nose/brow micro-passes | NEW clay-and-felt puppet girl: big head, yarn hair + bun, stitched felt coat, knitted scarf, satchel, blush, lashes |
| Cast | one detective (+ kite pair reusing same body) | girl + felt fox companion with own acting (trot, sit, ear twitch, tail wag) |
| Scene | noir street / rooftop skyline, flat slabs | miniature forest diorama on a wooden slice: displaced moss mound, 9 layered felt pines with leaf clusters, ferns, mushrooms, stone path, hanging lanterns, moon, fireflies |
| Materials | flat colours + noise | procedural handmade: clay fingerprint bump + SSS, felt sheen + fibre noise, bark, moss, visible stitch dashes, yarn strands |
| Animation | smooth mesh movement, loops | stop-motion on twos (12 poses/s held to 24fps), handmade jitter, acting beats: walk in → notice → crouch/reach → pick → cradle → sprout → look to camera |
| Story | hook text over hero loop | 8s silent story with beginning/middle/end, synthesized forest score |

Reference direction: Wildwood / Laika handmade stop-motion (miniature
sets, tactile materials, warm practical light), borrowed as style —
not copied characters or story. Exact Laika level is not claimed:
that is puppet fabrication + years of asset labour.

## Deliverables

- `xsx-leap-seedkeeper.mp4` — 8.0s, 720x1280, 24fps (12 held poses),
  H.264 + AAC 48kHz, loudnorm -14 LUFS / TP -1.5 target
- `leap-poster.png`, `leap-strip-phone390.png` (8 beats),
  `leap-vs-batch7-phone390.png` (before/after)
- `xsx-leap-seedkeeper.blend` + `leap_seedkeeper.py` (823 objects,
  fully procedural, rebuilds from scratch)
- `leap_audio.py` + `leap-audio.wav` (synthesized, not ear-verified)

## Honest weaknesses

- Hands still spread wider than a true cradle; seed sits between
  palms rather than resting in them.
- Fringe reads as a scalloped band; yarn strands help but hair is
  not yet sculpted locks.
- Pine foliage is felt blobs — charming miniature read, not detailed
  branches/needles.
- Walk is puppet-trot with dress hiding legs; foot planting is
  approximate under the coat.
- Rendered 360x640 Cycles 3spp adaptive + OIDN, upscaled — soft at
  full size, intended for phone. ~7s/frame CPU; a 30s short at this
  quality is ~35 min render, feasible for many shorts.
- Sound synthesized, not ear-verified.

## Next big steps (not tweaks)

1. Second handmade world through the same puppet system (workshop /
   snow village) to prove it is a production style, not one scene.
2. Replacement-face / mouth shapes for real expression changes.
3. Cloth-feel coat tails + scarf physics follow-through.
4. Hero still at 720x1280 high samples for poster/thumbnail.
