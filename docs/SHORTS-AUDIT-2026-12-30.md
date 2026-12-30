# XSX Shorts audit — 2026-12-30 (Phase G)

Scope: `shorts/make_batch*.py`, `shorts/REPORT*.md`,
`docs/shorts-records/*/verification.json`, `docs/STATUS-2026-12-30.md`,
plus ffprobe re-inspection of the local binaries (see Limits).

Three separate judgements per batch, never merged:
**TECHNICAL PASS** (specs measured), **EDITORIAL APPROVAL**
(owner/GPTWeb said yes), **PLACEHOLDER / NOT PUBLISH-READY**
(reused/looped/held footage, known weaknesses, unapproved).

## Limits (read first)

- Binary videos are **local-only, not in this repo** (README: rendered
  MP4s stay in local storage). This audit could re-probe them only
  because they exist on this machine under
  `~/workspace/your_files/xsx-studio-part1/xsx_studio/shorts/output/`
  (33 MP4s: batch1 x6 at top level, batch2 x10, batch3 x8, batch4 x1,
  batch6 x4, batch7 x4). A repo-only reviewer cannot repeat the
  ffprobe checks or visually re-inspect anything.
- ffprobe verifies container/stream specs, not picture quality.
  No frames were visually re-judged in this audit; visual claims
  below are quoted from the batch reports' own QC notes.
- Sound in every batch is synthesized and **not ear-verified**
  (stated in every report). Loudness numbers are measured; whether
  it sounds good is unjudged.

## Headline findings

1. **No batch has editorial approval.** Every report says the same:
   demo-only, no visual approval claimed, owner/GPTWeb verdict
   decides (`shorts/REPORT*.md`, `docs/STATUS-2026-12-30.md`).
   Therefore **nothing here is publish-ready**, including the
   technically clean batches.
2. **Batch 2 variants 07–10 are placeholders** (reused Story B/C
   segments, `hero_placeholder: true` in the verification record):
   07-tick-a, 08-tick-b, 09-kite-a, 10-rooftop-b. Batch 3 replaced
   them with real heroes, but the batch2 files themselves remain
   placeholder footage and must not be published as-is.
3. **Record bug, batch2:** top-level `"placeholder_heroes": []`
   contradicts the four `hero_placeholder: true` variants in the
   same file. Anything reading only the top level would wrongly
   clear batch2 for publish. The per-variant flags are the truth.
4. **Record bug, batch3:** `docs/shorts-records/batch3/verification.json`
   says `"batch": 2` and names files `xsx-b2-*.mp4` (copied template);
   the local files are `xsx-b3-*.mp4`. Specs in the record match the
   local batch3 files (e.g. 01-tick-a size 2,466,136 bytes both
   places), so it is a labelling bug, not wrong measurements.
5. **Video-stream duration defect, batches 4/6/7 (new, from
   re-probe):** format/audio duration is 6.000 s, but the *video*
   stream ends early — batch4 120 frames/4.0 s; batch6/7 120–150
   frames/4.0–5.0 s. The intended held-end-frame push-in
   (`zoompan … :d=1` in `make_batch6.py`/`make_batch7.py`, same
   pattern in `make_batch4.py`) produced ~1 hold frame instead of
   30–60, so players freeze the last frame for the remaining
   1–2 s. The verification `duration` check reads
   `probe["format"]["duration"]`, which the audio track satisfies,
   so `pass_all: true` never caught it. "6 s, 30 fps" in the
   reports is true of the container, not of the picture track.
   Fix before any publish: emit real hold frames (e.g. `tpad` /
   `loop` + `fps` after zoompan) and check video-stream duration
   and frame count in verification.
6. **Missing records:** batch1 has no `verification.json` (loudnorm
   was single-pass, unmeasured); batch5 has no shorts at all
   (`blender/hero_batch5.py` hero only, no `make_batch5.py`, no
   output folder); batch6 has a verification record but no
   `REPORT-batch6*.md` in `shorts/`.

## Per batch

### Batch 1 — 6 shorts (`make_batch.py`, `REPORT.md`)
- TECHNICAL: local re-probe 1080x1920, 30 fps, H.264/AAC 48 kHz
  stereo; durations 6/6/6/7/7/7 s (180/210 frames, video = format).
  No verification record; loudness targeted -14 LUFS single-pass,
  never measured. Phone390 QC sheet inspected per report.
- EDITORIAL: no approval recorded.
- PLACEHOLDER / NOT PUBLISH-READY: all six are re-cut existing
  segments (Blender noir + v16/Story B/C); 01 loops a 2 s shot.
  Template proof, not publishable cuts.

### Batch 2 — 10 shorts (`make_batch2.py`, `REPORT-batch2-final.md`)
- TECHNICAL PASS (record + re-probe agree): 1080x1920, 30 fps,
  6.0 s, 180 frames (03-envelope-a 179 frames/5.967 s video,
  minor), measured -14.01..-14.14 LUFS, TP -2.23..-7.63 dBTP,
  `pass_all: true` x10.
- EDITORIAL: no approval recorded.
- PLACEHOLDER / NOT PUBLISH-READY: **07–10 placeholder heroes**
  (finding 2/3). 01–06 use real 1.6 s hero shots looped inside
  6 s (loop visible, per report); character stylised/toy.

### Batch 3 — 8 shorts (`make_batch3.py`, `REPORT-batch3-final.md`)
- TECHNICAL PASS: 1080x1920, 30 fps, 6.0 s, 180 frames all;
  measured -14.01..-14.99 LUFS (02-tick-b -14.99, pass but off
  target), TP -1.94..-7.05 dBTP, `pass_all: true` x8,
  `hero_placeholder: false` x8. Record labelling bug (finding 4).
- EDITORIAL: no approval recorded.
- NOT PUBLISH-READY: 2.5 s heroes still loop inside 6 s; face
  closeup exposes character_v2 limits; flat sky/sun disc;
  back-to-camera acting (all per report).

### Batch 4 — 1 proof short (`make_batch4.py`, `REPORT-batch4-progress.md`)
- TECHNICAL: record -14.02 LUFS, TP -5.43 dBTP, pass. Re-probe:
  1080x1920/30 fps but video stream 120 frames/4.0 s vs 6.0 s
  container (finding 5) — the "2 s held push-in" is a freeze.
- EDITORIAL: explicitly no visual approval claimed.
- NOT PUBLISH-READY: single proof of face v3 + front-3/4 kite;
  eyes/brows/nose weaknesses named in report.

### Batch 5 — no shorts
- `blender/hero_batch5.py` (sky/clouds hero) exists; there is no
  `make_batch5.py`, no batch5 output, no verification record.
  Nothing to approve or publish; do not count it as a shorts batch.

### Batch 6 — 4 shorts (`make_batch6.py`, no report file)
- TECHNICAL: record `pass_all: true` x4, -14.01..-14.02 LUFS,
  TP -5.31..-5.67 dBTP. Re-probe contradicts full spec: video
  streams 4.0/4.7/5.0/4.43 s (120/141/150/133 frames), freeze
  tail (finding 5).
- EDITORIAL: no approval recorded; no batch report to quote.
- NOT PUBLISH-READY: freeze tail + unapproved + sound not
  ear-verified.

### Batch 7 — 4 shorts (`make_batch7.py`, `REPORT-batch7.md`)
- TECHNICAL: record `pass_all: true` x4, -14.01..-14.02 LUFS,
  TP -5.31..-5.67 dBTP (identical loudness values to batch6 —
  same synth sound recipe; file sizes/hashes differ, so this
  reads as shared recipe, not copied records). Re-probe: same
  video-stream shortfall as batch6 (120/141/150/133 frames).
- EDITORIAL: report states no visual approval claimed.
- NOT PUBLISH-READY: freeze tail; ear/cloud/sun weaknesses named
  in report; held end frame static even where intended.

## What "ready" would require (in order)

1. Fix the hold-frame encode (finding 5) + add video-stream
   duration/frame-count checks to verification; re-render 4/6/7.
2. Fix record labelling (batch2 top-level placeholders, batch3
   batch/file names) so records cannot clear placeholder footage.
3. Ear-verify sound once, on a phone speaker.
4. Owner/GPTWeb visual verdict per batch at phone size — until
   then every batch stays demo-only, however clean its specs.

Audit commands: `ffprobe -show_entries stream=codec_type,width,
height,avg_frame_rate,nb_frames,duration -show_entries
format=duration` over all 33 local MP4s; JSON summaries of
`docs/shorts-records/*/verification.json`; grep for
placeholder/approval across `shorts/` and `docs/`.

## Fix addendum — 2026-12-30 (same day, after the audit above)

Finding 5 root cause, corrected: the hold segment was not "~1
frame", it was **empty**. All three scripts selected the last hero
frame with `trim=3.9667:4.0`, but that frame's PTS is
119/30 = 3.96667, so the rounded start excluded it; `loop` /
`zoompan d=60` then had no input frame to repeat, and concat
emitted only the action. Verified on a tiny lavfi fixture: old
clause 120 frames/4.0 s, fixed clause 180 frames/6.0 s.

Changes (no commit/push/deploy; binaries re-rendered locally only):

- `shorts/make_batch4.py`, `make_batch6.py`, `make_batch7.py`:
  last frame selected by index
  (`trim=start_frame=119:end_frame=120`); batch6/7 hold capped to
  the exact frame count (`trim=end_frame=<hold_frames>` after
  zoompan, since loop+fps yields hold+1). Hooks, audio and
  loudnorm behaviour unchanged.
- Verification in all three now checks the **video stream**
  (`video_stream_ok`: stream duration within 0.15 s of 6.0 and
  `nb_frames >= 179`), records `video_duration`/`video_frames`,
  and fails `pass_all` (batch4 also exits 1) if short. Format
  duration alone can no longer pass a frozen tail.
- `tests/test_shorts_hold.py` (new): trim-clause check,
  `video_stream_ok` against a short-video/full-format probe, and
  a tiny ffmpeg fixture using the exact `[b]` trim clause from
  `make_batch6.py`. 4 tests, OK; runs without the big binaries.
- Labelling (findings 3/4), generating scripts only:
  `make_batch2.py`/`make_batch3.py` now derive top-level
  `placeholder_heroes` from the final merged records, so a
  partial `--only` rebuild cannot clear placeholders still in
  the record; `make_batch3.py` now writes `batch: 3` and
  `xsx-b3-*` file/poster/wav names (was `batch: 2`, `xsx-b2-*`).
  The historical records in `docs/shorts-records/` were **not**
  hand-edited in this fix; they still carry the old labels until
  regenerated or corrected in a separate, documented change.

Re-render + re-probe (local binaries, hero frames present:
hero4/hero6/hero7, 120 frames each). Every output: 1080x1920,
30/1 fps, format 6.000 s, **video stream 6.000 s, 180 frames**
(`nb_frames` and `-count_frames` agree), AAC 48 kHz:

| file | video | frames | loudness | true peak |
|---|---|---|---|---|
| xsx-b4-01-kite-front | 6.000 s | 180 | -14.02 LUFS | -5.43 dBTP |
| xsx-b6-01-kite-front | 6.000 s | 180 | -14.02 LUFS | -5.43 dBTP |
| xsx-b6-02-catch-wind | 6.000 s | 180 | -14.01 LUFS | -5.65 dBTP |
| xsx-b6-03-one-sky | 6.000 s | 180 | -14.01 LUFS | -5.67 dBTP |
| xsx-b6-04-dont-let-go | 6.000 s | 180 | -14.01 LUFS | -5.31 dBTP |
| xsx-b7-01-kite-front | 6.000 s | 180 | -14.02 LUFS | -5.43 dBTP |
| xsx-b7-02-catch-wind | 6.000 s | 180 | -14.01 LUFS | -5.65 dBTP |
| xsx-b7-03-one-sky | 6.000 s | 180 | -14.01 LUFS | -5.67 dBTP |
| xsx-b7-04-dont-let-go | 6.000 s | 180 | -14.01 LUFS | -5.31 dBTP |

All three scripts report `pass_all`/`all_pass` true under the new
video-stream checks. A phone-width contact sheet (t=3.4 s and
t=5.5 s, all 9) was visually inspected: real picture in the hold
at 5.5 s on every file, captions intact, framing slightly
pushed in versus 3.4 s; hold frames at 4.1/5.0/5.9 s differ
(push-in is animated, not a repeated still). This is a defect
check only, **not visual approval**.

Still true after this fix: no batch has editorial approval;
batch2 07-10 remain placeholder footage and are not
publish-ready; sound is synthesized and not ear-verified.
Nothing here clears any batch for publish.
