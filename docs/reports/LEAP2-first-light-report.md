# XSX LEAP 2 — The First Light (second handmade world)

Owner: do not stop, do big things again, heavy major production, best
only, no tiny reports. Leap 1 was one handmade forest. This is the
second world through the same puppet system — proof of a production
style, not one scene.
No deploy / publish / commit / Part 1 integration. Demo proof only.
No visual approval claimed — owner/GPTWeb verdict decides.

## The big systems (reusable, in `handmade_system.py`)

| System | What it does | Reuse |
|---|---|---|
| ReplacementFaces | Sculpted mouth/brow/eye variants swapped per beat (neutral → surprised → determined → wonder → joy) via hide_render keyframes; originals hidden only where replaced. Joy replaces the whole eye assembly. | Any puppet, any story: add variants + schedule |
| ClothChain | Segmented felt cloth (scarf tail, 2 coat tails, fox scarf) with damped-spring follow-through: wind gusts + body drive in, lagged joint angles out. | Scarves, capes, coat tails, banners, hair ribbons |
| Cascade | One schedule drives timed emissive/light ramps with lamp-catch flicker: ~45 village windows/bulbs/string lights + aurora + pond reflection + 2 warm lights. | Any "world wakes up" beat |
| Snowfall / Bunting / SmokePuffs | Looping stop-motion snow, fluttering cloth flags on catenary strings, chimney smoke. | Any outdoor handmade world |
| set_constant | Held stop-motion poses for objects, lights AND material nodes. | Every handmade render |

## The world (all new, 1,112 objects, fully procedural)

Snow-village miniature diorama on a wooden slice: 5 felt cottages
(timber frames, snow roofs, chimneys + smoke, icicles, wreaths,
cascade windows), frozen pond with cracks + lantern reflection,
market stall with glowing jars, snowman companion (arm waves; body reads white-on-snow at phone size), snow
pines with cascade bulbs, bunting, string lights, aurora ribbons,
moon, stars, falling snow, footprint path.
Same Seed Keeper girl + fox cast in winter dress (earmuffs, fur
collar/hem, mittens, snow-dusted hair) — cast reuse across worlds.

Story (8s silent): dark village → she walks in carrying the glowing
seed-lantern → surprised at the unlit lantern post → determined lift
and hang → village lights cascade window by window under the aurora
→ wonder → joy to camera, fox hops, snowman arm waves.
Synthesized winter score: wind gusts, snow-crunch steps, music-box,
lantern chime cascade, warm final chord (not ear-verified).

## Deliverables

- `xsx-leap2-firstlight.mp4` — 8.0s, 720x1280, 24fps (12 held poses),
  H.264 + AAC 48kHz, measured -12.78 LUFS / TP -1.56 dBTP on delivered file
- `leap2-hero-poster.png` — 720x1280 high-sample hero still + title
- `leap2-faces-phone390.png` — five replacement expressions
- `leap2-strip-phone390.png` (8 beats), `leap2-vs-leap1-phone390.png`
- `xsx-leap2-firstlight.blend`, `leap2_firstlight.py`,
  `handmade_system.py`, `leap2_audio.py`, `leap2_post.py`

## Honest weaknesses

- Cloth is segmented felt panels with a spring solver, not a cloth
  simulation — right for stop-motion, but panels can read stiff in
  close-up and there is no self-collision.
- Replacement faces swap whole sculpted variants; there are no
  in-between phonemes, so dialogue lip-sync is not solved yet.
- Cottage roofs are felt slabs; gables are simple. Aurora is a felt
  ribbon, not volumetric. Smoke/snow are stylized puffs/flakes.
- Rendered 360x640 Cycles 3spp adaptive + OIDN, upscaled — soft at
  full size, intended for phone. Hero poster is the high-sample proof.
- Sound synthesized, not ear-verified. Exact Laika/Wildwood level is
  not claimed: that is puppet fabrication + years of asset labour.

## Next big steps (not tweaks)

1. Third world through the same systems (workshop / sea harbour) with
   a second puppet family member to prove cast scaling.
2. Replacement-face phoneme set + owner voice for a talking short.
3. Cloth upgrade: cape/flag large panels + wind interaction with props.
4. Many-shorts batch from Leap 1+2 worlds using the hook template.
