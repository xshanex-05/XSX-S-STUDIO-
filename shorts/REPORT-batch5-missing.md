# XSX Studio batch5 — no shorts (missing batch, documented 2026-12-31)

Batch5 is a hero pass only. There are no batch5 shorts to verify,
approve, or publish, and none should be counted in shorts totals
(audit 2026-12-30 finding 6).

## What exists

- `blender/hero_batch5.py`: sky/clouds pass on the batch4 kite shot
  (world-position sky gradient, sun in frame with halo, clustered
  puff clouds; character_v3, animation essentially unchanged).
  120 frames / 4.0 s hero take.

## What does not exist

- No `shorts/make_batch5.py`.
- No `shorts/output/batch5/` folder and no batch5 MP4s in the local
  shorts output (checked 2026-12-31 during verification
  regeneration: batches present are 1, 2, 3, 4, 6, 7).
- No batch5 posters, QC sheets, or sound files.

The next shorts batch after batch4 is batch6
(`shorts/REPORT-batch6.md`), which reused the batch5 sky/clouds
recipe with a rebuilt skyline and character_v4.

## Record

`docs/shorts-records/batch5/verification.json` states this
explicitly: `status: "no_shorts"`, `variants: []`,
`all_pass: false`, `publish_ready: false`. The empty variant list
must never read as a pass. If batch5 shorts are ever made, they get
a real `make_batch5.py`, real output, and a regenerated record —
this file then gets replaced, not edited into a success story.
