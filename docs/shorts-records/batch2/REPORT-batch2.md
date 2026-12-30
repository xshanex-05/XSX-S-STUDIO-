# XSX Shorts Batch 2 — variants / sound / QC

Template: `shorts/make_batch2.py`. 10 variant shorts, 6.0 s each,
1080x1920 30 fps H.264/AAC 48 kHz stereo, in `shorts/output/batch2/`.
No deploy / publish / commit / Part 1 integration.

## What the template supports
- **Hook variants per hero**: 6 hero keys, 2 hooks each for noir / envelope /
  return / last_tick / kite+rooftop (10 variants). New hook = one dict.
- **Punch-in/crop**: static punch 1.0–1.40x with focal point + slow pan, or
  animated zoompan punch-in (01: 1.0→1.22, 10: 1.0→1.18).
- **Speed ramps**: piecewise segments `[(fraction_of_source, speed)]`,
  e.g. fast→slow, slow→fast, slow ending. Source duration auto-computed
  so output lands on target duration.
- **Procedural sound design** (numpy synthesis, no samples, wavs kept in
  `audio/`): rain (shaped noise + droplet patter), neon hum (50–400 Hz
  harmonics + flicker/dropouts), footsteps (heel thump + scuff, alternating
  pan), tick/tock (alternating resonant clicks), wind (gusting shaped
  noise), sting (minor chord + sub drop + whoosh swell). Layers/gains/
  params per variant.
- **Measured loudnorm**: two-pass loudnorm to −14 LUFS (filter TP target
  −2.0 dBTP for AAC overshoot margin), then the finished file is measured
  again; up to 2 correction passes if it misses. Spec check TP ≤ −1.5.
- **Caption safe area**: left 64 / right rail 196 / top 214 / bottom UI 470
  px; hook auto-fit font, top or lower-third placement, sub above bottom UI.
  Batch 1 put the sub at h−220 (inside bottom UI) and hooks over faces;
  both fixed here.
- **QC**: phone-390 sheet (390x693 thumbs + labels), safe-area overlay
  sheet (red = UI zones, green = hook box), per-variant posters,
  `verification.json` (ffprobe streams, loudnorm pre/final, SHA256, checks).
- CLI: `python3 make_batch2.py [--only SUBSTR] [--qc-only] [--list]`.
  Partial rebuilds merge into the existing verification.json.

## Hero sources — ALL PLACEHOLDERS, SWAP BEFORE PUBLISH
Every hero is an existing segment reused as a placeholder
(`placeholder=True` in `HERO_SOURCES`, script warns on every run and
records it in verification.json): noir = Blender noir shot (2 s, looped),
envelope/return = v16 demo, last_tick = Story B, kite/rooftop_wide =
Story C. Swap: render a clean 4–6 s 1080x1920 30 fps hero shot, point
`path` at it, set `placeholder=False`, adjust `start`. Each hero entry
carries a `swap_with` note describing the shot needed.

## Measured results (verification.json, all_pass = true)
| id | hook | move | sound | I LUFS | TP dBTP | size |
|---|---|---|---|---|---|---|
| 01-noir-a | DO NOT TRUST / YOUR PAST | zoom 1.0→1.22 | rain+neon+sting | −14.12 | −7.63 | 5.13 MB |
| 02-noir-b | THE CITY / REMEMBERS | punch 1.35x | rain+footsteps+neon | −14.13 | −6.87 | 4.74 MB |
| 03-envelope-a | DO NOT / OPEN IT | punch 1.22x | rain+neon+sting | −14.14 | −6.73 | 6.34 MB |
| 04-envelope-b | IT WAS NEVER / FOR YOU | punch 1.32x | rain+sting | −14.13 | −7.50 | 6.08 MB |
| 05-return-a | HE CAME / BACK | punch 1.0x | footsteps+rain+neon | −14.12 | −6.54 | 8.25 MB |
| 06-return-b | NO ONE LEAVES / TWICE | punch 1.30x | rain+footsteps+neon+sting | −14.10 | −5.97 | 6.08 MB |
| 07-tick-a | IT TICKED / AGAIN | punch 1.15x | wind+tick+sting | −14.03 | −2.23 | 3.91 MB |
| 08-tick-b | TIME IS / RUNNING OUT | punch 1.40x | wind+tick+sting | −14.02 | −2.27 | 3.75 MB |
| 09-kite-a | CATCH / THE WIND | punch 1.18x | wind+sting | −14.02 | −5.67 | 3.78 MB |
| 10-rooftop-b | ONE SKY / ONE CHANCE | zoom 1.0→1.18 | wind+sting | −14.01 | −5.66 | 3.70 MB |

All: 1080x1920, 30/1 fps, 6.00 s, AAC 48 kHz stereo, SHA256 re-verified
against verification.json independently of the build.

## QC inspection (phone-390 + safe-area sheets, inspected)
- All hooks readable at 390 px, no overflow; every hook box inside the
  safe area, subs above the bottom-UI line and clear of the right rail.
- Faces clear of hooks in all 10 after fixes (first pass: 04 hook sliced
  the face at punch 1.45/top caption → rebuilt lower-caption 1.32x;
  02 JAZZ sign cropped → focal/pan adjusted; 09 sub touched right rail →
  sub fit width tightened; QC label overflow → labels shortened).
- Envelope (03/04/06) and kite (09/10) subjects stay clear of captions.

## Honest weaknesses
- Placeholder footage: reused segments, stylised/toy character, noir
  variants loop a 2 s Blender shot (repeat may show). Hook A/B value is
  limited until real hero shots are swapped in.
- Sound is synthesized and measured, **not ear-verified** (no listening
  check possible here). Footsteps/tick are timed by interval, not synced
  to actual footfalls or the clock in frame. Neon hum sits at 50–400 Hz
  and may nearly vanish on a phone speaker. Rain/wind beds are soft-clipped
  for loudness density; sting is a generic minor chord, not a composed cue.
- True peak is conservative (−5.7 to −7.6 dBTP except tick variants at
  −2.2): loudness is on target, but peaks leave headroom a final mix
  could spend on impact.
- Speed ramps are piecewise-constant (hard speed change at the segment
  boundary, no eased ramp). Zoompan punch-ins can micro-jitter; motion
  was QC'd from posters/sheets, not watched frame-by-frame.
- Captions are DejaVu Bold on a hard rectangle; safe-area margins are
  assumed short-form UI values, not verified against a live TikTok/Reels
  overlay.
