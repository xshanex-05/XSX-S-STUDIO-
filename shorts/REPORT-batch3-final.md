# XSX Shorts Batch 3 — tick/kite/rooftop heroes, longer takes, face closeup
Continuing, not a finish claim. No deploy/publish/commit/Part 1 integration. Owner/GPTWeb verdict decides.

## New hero shots (blender/hero_batch3.py)
Fresh procedural sets, character_v2 reused and recolored per story (no noir .blend dependency).
75 frames / 2.5s each (batch2 heroes were 48f/1.6s), 405x720 Cycles simp 2spp OIDN,
encoded 720x1280 30fps. Render ~6s/frame CPU, sequential (memory tight).
- hero3-tick.mp4 — warm workshop, pocket-watch foreground, second hand ticks in steps,
  gears turn, clockmaker head lifts, camera push-in
- hero3-kite.mp4 — rooftop golden hour, kite struggles low then climbs, two characters
  step back together, string re-aimed hand->kite every keyframe, tail bows flutter
- hero3-rooftop.mp4 — wide, characters run then settle looking up, kite high,
  camera pulls back and up, skyline + string lights
- hero3-face.mp4 — face closeup acting: profile -> anticipation dip -> turn to camera,
  breath, scarf sway, neon rim, camera push-in
Strip: blender/output/hero3/hero3-strip.png (frames 1/25/50/75)
Phone390: blender/output/hero3/hero3-phone390.png

## Batch 3 variants (shorts/make_batch3.py)
8 shorts, 6s, 1080x1920 30fps, all heroes real (placeholder=False, batch2 07-10 placeholders replaced).
Measured loudnorm PASS all 8: -14.0 to -15.0 LUFS, TP -1.9 to -7.1 dBTP (verification.json).
01 IT TICKED AGAIN / 02 TIME CAME BACK / 03 CATCH THE WIND / 04 IT FLEW AT LAST /
05 ONE SKY ONE CHANCE / 06 RUN TOWARD THE LIGHT / 07 HE REMEMBERS EVERYTHING /
08 DO NOT TRUST YOUR PAST
QC phone390 + safearea sheets inspected: hooks readable, no overflow.

## Honest weaknesses (next weakest first)
- Face closeup exposes character_v2 limits: cheek/chin balls, doll eyes, flat neon backdrop
- Sky is flat brown, sun disc reads as white circle; no gradient/clouds
- Characters mostly back-to-camera in kite/rooftop; hair buns odd, coats dress-like
- Tick bench legs hidden (floating bench read), visitor character out of frame,
  clockmaker coat tan/washed, wall gear edge-on
- 2.5s hero still loops inside 6s variants (less obvious than 1.6s, still there)
- Sound synthesized, not ear-verified; 02-tick-b loudness -15.0 LUFS (pass, off target)
- CPU render ceiling unchanged (~6s/frame at 405x720, no GPU)

## Next
Face asset pass (cheek/chin/eyes) before more face closeups; sky gradient + clouds;
front 3/4 kite acting; longer 4s hero takes for tick/face; bench/visitor framing fix.
