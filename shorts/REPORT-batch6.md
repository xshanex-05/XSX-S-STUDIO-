# XSX Studio batch6 — skyline detail + character_v4 kite (continuing work, not finished)

Report written 2026-12-31, retrospectively: batch6 shipped without a
report file (audit 2026-12-30 finding 6). Facts below are from
`blender/hero_batch6.py`, `shorts/make_batch6.py`, and the verification
record regenerated from the local MP4s on 2026-12-31
(`docs/shorts-records/batch6/verification.json`). No deploy, publish,
commit, or Part 1 integration. No visual approval claimed —
owner/GPTWeb verdict decides.

## What it is

- `blender/hero_batch6.py`: batch5 sky/clouds recipe, skyline rebuilt
  as 3 depth layers (far/mid/near) with lit-window grids, rooftop
  silhouettes (parapets, antennas with red beacons, water towers,
  bulkheads), string lights on catenary wires, warmer sun disc/halo.
  Both characters use character_v4 (v3 body + v4 face overlay),
  front three-quarter kite acting. 120 frames / 4.0 s hero take.
- `shorts/make_batch6.py`: 4 variants, 6 s, 1080x1920, 30 fps. Each
  slows the 4 s action slightly and/or holds the end frame with a
  slow push-in (no hero loop):
  01-kite-front "IT FLEW / AT LAST", 02-catch-wind "CATCH / THE
  WIND", 03-one-sky "ONE SKY / ONE CHANCE", 04-dont-let-go
  "DO NOT / LET GO". Procedural wind/sting/footstep sound, two-pass
  measured loudnorm. Sound synthesized, not ear-verified.

## Measured results (regenerated 2026-12-31 from local MP4s)

All four: 1080x1920, 30 fps, format 6.000 s, **video stream
6.000 s / 180 frames**, AAC 48 kHz stereo, `pass_all: true` under
checks that include video-stream duration and frame count.

| file | size | video | loudness | true peak |
|---|---|---|---|---|
| xsx-b6-01-kite-front.mp4 | 3,663,028 | 6.000 s / 180f | -14.02 LUFS | -5.43 dBTP |
| xsx-b6-02-catch-wind.mp4 | 3,672,420 | 6.000 s / 180f | -14.01 LUFS | -5.65 dBTP |
| xsx-b6-03-one-sky.mp4 | 3,876,599 | 6.000 s / 180f | -14.01 LUFS | -5.67 dBTP |
| xsx-b6-04-dont-let-go.mp4 | 3,714,404 | 6.000 s / 180f | -14.01 LUFS | -5.31 dBTP |

History: the first batch6 encodes had a frozen tail (video stream
4.0–5.0 s inside a 6.0 s container, audit finding 5); the hold-frame
fix and local re-render of 2026-12-30 produced the files measured
above. The repo verification record still described the pre-fix
encodes until the 2026-12-31 regeneration.

## Evidence

- `shorts/output/batch6/xsx-b6-01..04` mp4 + posters +
  verification.json (local only, binaries not in repo)
- `shorts/output/batch6/xsx-shorts-batch6-phone390.png` (+ safearea)
- `docs/shorts-records/batch6/verification.json` (regenerated record,
  SHA256 per variant)

## Honest weaknesses / status

- No editorial approval recorded; not publish-ready.
- 4 s hero inside 6 s shorts: slowed action plus a held end frame;
  the hold push-in is animated but the underlying frame is static.
- Sound synthesized and not ear-verified; loudness numbers are
  measured, whether it sounds good is unjudged.
- Superseded as the current character pass by batch7
  (character_v6 alar/ear); batch6 remains the character_v4 record.
