# XSX Studio — Editorial prep, shorts batches 1–7 + Leap 1–3 + Part 1

Date: 2026-12-31 (Asia/Yangon)
Branch: `completion/final-20261231` (uncommitted `.github/workflows/ci.yml`
change present at time of writing — not touched by this prep)

## Honest status first

**Nothing in this document is editorially approved, and nothing here is
publish-ready.** Every batch record says the same thing:
`editorial_approval: none_recorded`, `publish_ready: false`
(`docs/shorts-records/batch*/verification.json`, regenerated 2026-12-31
from the local MP4s). The Leap reports and `REPORT.md` say demo-only, no
visual approval claimed, owner/GPTWeb verdict decides. This prep does
not change that. It only organises what the records already say so the
owner can decide fast.

Sources used, and only these:

- `docs/shorts-records/batch1..7/verification.json` (measured specs,
  hooks, placeholder flags, loudnorm of the finished files)
- `docs/shorts-records/batch2/REPORT-batch2.md`
- `docs/SHORTS-AUDIT-2026-12-30.md` including the same-day fix addendum
- `docs/FINAL-VIDEO-VERIFICATION.md` (33 shorts, video-stream full
  length, SHA cross-check 33/33)
- `REPORT.md` §2, §3G, §5, §7, §8
- `docs/reports/LEAP1-seed-keeper-report.md`,
  `LEAP2-first-light-report.md`, `LEAP3-day-keeper-report.md`
- `docs/FINAL-RENDER-VALIDATION.md`, `docs/STATUS.md`

Limits: **the author of this prep did not watch the videos.** No visual
inspection is claimed here. Picture-quality statements are quoted from
the batch/Leap reports' own QC notes. Sound in every batch is
synthesized and **not ear-verified** (stated in every report); loudness
numbers are measured, whether it sounds good is unjudged. Binaries are
local-only, not in this repo, so a repo-only reviewer cannot re-probe
or re-watch anything (`docs/SHORTS-AUDIT-2026-12-30.md`, Limits).

Shared spec target for shorts (all verification records): 1080×1920,
30 fps, −14 LUFS, true peak ≤ −1.5 dBTP. Caption safe area assumed in
the records: left 64 / right rail 196 / top 214 / bottom UI 470 px.
Batch 2's report is explicit that these are assumed short-form UI
values, **not verified against a live TikTok/Reels overlay**.

## Per-batch table

| Batch | Outputs | Technical status (measured) | Placeholder / defects | Caption / hook notes (from records) | Editorial verdict | Exact owner decisions needed |
|---|---|---|---|---|---|---|
| 1 | 6 shorts, 6/6/6/7/7/7 s | 1080×1920, 30 fps, video = format duration. `all_pass: false`. 04/05/06 pass all checks; 01/02/03 fail audio checks (below) | All six are re-cut existing segments (Blender noir + v16/Story B/C) — template proof, not publishable cuts (audit). 01 loops a 2 s shot. **01 audio track is silent** (loudnorm −inf, recorded null). 02: −15.11 LUFS, TP −0.94 dBTP (fails loudness + true peak). 03: −12.31 LUFS (fails loudness). Loudnorm was single-pass at build time, never measured until regeneration | Hooks: DO NOT TRUST\|YOUR PAST, DO NOT\|OPEN IT, HE CAME\|BACK, IT TICKED\|AGAIN, CATCH\|THE WIND, ONE SKY\|ONE CHANCE. Sub-line sat at h−220, **inside the bottom UI zone**, and hooks over faces (batch 2 report, describing what batch 2 fixed) | **NOT APPROVED** | Retire as template proof, or pay for audio fix + re-caption (options below). If kept: approve each hook text, caption placement, cover/poster, and sound by ear |
| 2 | 10 shorts, 6.0 s each | `all_pass: true` ×10. −14.01..−14.14 LUFS, TP −2.23..−7.63 dBTP. 03-envelope-a video 179 frames / 5.967 s (minor) | **07–10 placeholder heroes** (reused Story B/C segments, `hero_placeholder: true`): 07-tick-a, 08-tick-b, 09-kite-a, 10-rooftop-b — must not be published as-is. 01–06 use real hero shots but looped inside 6 s (1.6 s heroes, loop may show, per audit/report); character stylised/toy | Hooks listed in detail below; caption top or lower-third per variant; batch 2 QC sheet: hooks readable at 390 px, inside safe area, faces clear after fixes (quoted, not re-inspected here). Captions are DejaVu Bold on a hard rectangle | **NOT APPROVED** (all 10; 07–10 also placeholder-blocked) | Decide 07–10 replacement route (options below). Approve/reject 01–06 at phone size incl. visible loop, hook text, caption style, sound by ear |
| 3 | 8 shorts, 6.0 s each | `all_pass: true` ×8, 180 frames all. −14.01..−14.99 LUFS (02-tick-b −14.99, passes but off target), TP −1.94..−7.05 dBTP | No placeholders — real heroes replace the batch 2 placeholders. But 2.5 s heroes still loop inside 6 s; face closeup exposes character_v2 limits; flat sky/sun disc; back-to-camera acting (audit, quoting report) | Hooks in detail below; caption top/lower per variant; subs THE LAST TICK / WIND ABOVE THE CITY / XSX STUDIO | **NOT APPROVED** | Approve/reject at phone size; decide if loop + face limits are acceptable for publish or if batch 6/7 supersede the kite/rooftop lines; approve hook text + sound by ear |
| 4 | 1 proof short, 6.0 s | `all_pass: true`, −14.02 LUFS, TP −5.43 dBTP. Freeze-tail defect found by audit is **fixed and re-rendered**: video stream 6.000 s, 180 frames (audit fix addendum) | Single proof of face v3 + front-3/4 kite; eyes/brows/nose weaknesses named in report (via audit). 4 s action + held end-frame push-in | Hook IT FLEW\|AT LAST, caption top, sub WIND ABOVE THE CITY. Lower-third captions overlap faces on punched variants and sub-line text is small (REPORT.md §7, batches 4/6/7) | **NOT APPROVED** | Decide if a single proof short is publishable at all, or if batch 6/7 (same hook) supersede it. If kept: full phone-size + ear verdict |
| 5 | **No shorts** | `status: no_shorts`, `all_pass: false`, 0 variants | `blender/hero_batch5.py` hero only; no `make_batch5.py`, no output folder. Nothing to verify, approve, or publish | None | **NOT APPROVED** (nothing exists to approve) | None, unless owner orders batch 5 shorts built. Do not count it as a shorts batch |
| 6 | 4 shorts, 6.0 s each | `all_pass: true` ×4, −14.01..−14.02 LUFS, TP −5.31..−5.67 dBTP. Freeze-tail fixed, re-rendered 180 frames / video 6.000 s (audit addendum) | character_v4 kite hero, skyline detail; 4 s action + held end-frame push-in per variant (record note). No `REPORT-batch6*.md` exists, so no author QC/weakness list to quote. Sound not ear-verified | Hooks: IT FLEW\|AT LAST (top), CATCH\|THE WIND (lower), ONE SKY\|ONE CHANCE (top), DO NOT\|LET GO (lower). Caption-over-face / small sub caveat from REPORT.md §7 applies | **NOT APPROVED** | Approve/reject at phone size vs batch 7 (same four hooks except 01/03 wording — see detail); approve caption placement + sound by ear |
| 7 | 4 shorts, 6.0 s each | `all_pass: true` ×4, −14.01..−14.02 LUFS, TP −5.31..−5.67 dBTP (same synth sound recipe as batch 6). Freeze-tail fixed, 180 frames (audit addendum) | character_v6 kite hero; 4 s action + held push-in. Ear/cloud/sun weaknesses named in report (via audit); held end frame static even where intended (pre-fix wording — hold is now animated per addendum contact sheet, defect check only, not approval) | Hooks: SHE\|LOOKED UP (top), CATCH\|THE WIND (lower), HOLD ON\|TO THE SKY (top), DO NOT\|LET GO (lower) | **NOT APPROVED** | Approve/reject at phone size; pick batch 6 vs 7 vs neither per hook; approve caption placement + sound by ear |
| Leap 1 "The Seed Keeper" | 1 film, 8.0 s, 720×1280, 24 fps (12 held poses) | H.264 + AAC 48 kHz, loudnorm −14 LUFS / TP −1.5 target (report). Rendered 360×640 upscaled, soft at full size, phone-intended | Demo proof only. Hands spread wider than a true cradle; fringe scalloped band; pine foliage felt blobs; foot planting approximate under coat; sound synthesized, not ear-verified | Silent story, no hook text recorded; poster + phone390 strip exist locally | **NOT APPROVED** | Phone-size verdict; decide publish as-is at 720×1280 or re-render higher; ear-check score; approve cover/poster and caption text for the post |
| Leap 2 "The First Light" | 1 film, 8.0 s, 720×1280, 24 fps | Measured −12.78 LUFS / TP −1.56 dBTP on delivered file (off the −14 target, louder). 360×640 upscaled, soft at full size | Cloth is segmented felt panels, can read stiff in close-up, no self-collision; replacement faces have no in-between phonemes (dialogue lip-sync not solved); roofs felt slabs, aurora a felt ribbon, snowman reads white-on-snow at phone size; sound not ear-verified | Silent story; hero poster 720×1280 high-sample exists locally | **NOT APPROVED** | Phone-size verdict; decide loudness re-normalise to −14 or accept −12.78; ear-check; approve cover + post caption |
| Leap 3 "The Day Keeper" | 1 film, 8.0 s, 720×1280, 24 fps | Measured −13.27 LUFS, TP −1.38 dBTP (REPORT.md §2; TP above the −1.5 shorts ceiling). 360×640 upscaled | Dawn sky pastel-soft; ridge pines read as felt triangles at phone size; waterfall is a ribbon; god rays near-invisible in stills; sound not ear-verified. FINAL-RENDER-VALIDATION adds for the Leap re-renders: beginnings subject lost/cropped, pines stacked discs, aurora blob, lantern blown, preset sky-tint distinction with subject studio-lit | Silent story, dawn→golden→dusk→night preset timeline; no hook text recorded | **NOT APPROVED** | Phone-size verdict incl. opening framing; decide loudness/peak fix; ear-check; approve cover + post caption |
| Part 1 (Ray Gunn) | 1 film, 63.000 s, 1080×1920, 60 fps, 3780 frames | Burmese captions real shaped glyphs, author-inspected phone390 proof sheet, no placeholder boxes (REPORT.md §8). File `part1-burmese-1080x1920-60fps.mp4`, 98,275,881 bytes, SHA-256 `c9bcc880d0227c8f2a8927a7eafbfe054635fb4940fa5b1b319ed3e46f0ab90b`, local binary only | **No audio track** — owner voice/music mux still an owner decision. Not integrated/published. Earlier placeholder-box caption blocker is resolved by the Burmese render; audio and approval are the blockers now | Burmese captions burned in; caption text approval still owner's. Cover/thumbnail frame not recorded as approved anywhere in these sources | **NOT APPROVED** | Decide audio route (own voice / music / silent), approve exact cut + caption text, pick cover frame, ear-check final mux |

## Variant-level hooks (from verification records)

Batch 2: 01-noir-a DO NOT TRUST|YOUR PAST (top), 02-noir-b
THE CITY|REMEMBERS (lower), 03-envelope-a DO NOT|OPEN IT (lower),
04-envelope-b IT WAS NEVER|FOR YOU (lower), 05-return-a HE CAME|BACK
(lower), 06-return-b NO ONE LEAVES|TWICE (top), 07-tick-a
IT TICKED|AGAIN (top, placeholder), 08-tick-b TIME IS|RUNNING OUT
(lower, placeholder), 09-kite-a CATCH|THE WIND (lower, placeholder),
10-rooftop-b ONE SKY|ONE CHANCE (top, placeholder). Sub on all:
XSX STUDIO except 07/08 THE LAST TICK, 09 WIND ABOVE THE CITY.

Batch 3: 01-tick-a IT TICKED|AGAIN (top), 02-tick-b TIME CAME|BACK
(lower), 03-kite-a CATCH|THE WIND (lower), 04-kite-b IT FLEW|AT LAST
(top), 05-rooftop-a ONE SKY|ONE CHANCE (top), 06-rooftop-b
RUN TOWARD|THE LIGHT (lower), 07-face-a HE REMEMBERS|EVERYTHING
(lower), 08-face-b DO NOT TRUST|YOUR PAST (top).

Duplicate-hook warning for scheduling: CATCH|THE WIND appears in
batches 1, 2 (placeholder), 3, 6, 7; ONE SKY|ONE CHANCE in 1, 2
(placeholder), 3, 6; IT FLEW|AT LAST in 3, 4, 6; DO NOT TRUST|YOUR
PAST in 1, 2, 3; DO NOT|LET GO in 6 and 7. Posting two same-hook
variants close together reads as a repost. Pick one version per hook
per posting wave — that pick is an owner decision, not made here.

Every shorts variant has a poster PNG named in its record
(e.g. `xsx-b7-01-kite-front-poster.png`); posters are local binaries,
not in this repo, and none is recorded as an approved cover.

## Publish checklist (per item, before any post)

Nothing posts until every box is checked for that exact file. This
checklist is a gate, not an approval.

- [ ] **Owner editorial verdict recorded** for this exact file/version
      (approve / reject / revise), judged at phone size. GPTWeb
      verdict too, if owner wants it. No verdict = no post.
- [ ] **Not placeholder footage**: batch 2 07–10 excluded unless
      replaced and re-verified; batch 1 excluded unless owner
      explicitly overrides its template-proof status; batch 5 has
      nothing to post.
- [ ] **Cover frame chosen and approved**: poster PNG from the record
      or a named frame from the video; check it reads at thumbnail
      size, face/subject not cropped, hook text (if burned in) not
      duplicated awkwardly by the cover.
- [ ] **Caption / hook text approved word-for-word**: burned-in hook +
      sub-line, plus the post caption text and hashtags (owner's
      voice, owner final say). Burmese text, if any, checked for
      broken glyphs/clipping at phone size.
- [ ] **Platform safe area checked on the real platform**: records
      assume left 64 / right rail 196 / top 214 / bottom UI 470 px and
      were not verified against a live overlay. Preview in the actual
      app (TikTok / Reels / Shorts — owner picks platform per post)
      and confirm hook, sub, and subject clear the UI. Batch 1 subs
      are known to sit inside the bottom UI zone.
- [ ] **Sound ear-checked on a phone speaker** by the owner: synth
      beds/stings have never been ear-verified; batch 2 report warns
      neon hum (50–400 Hz) may nearly vanish on a phone speaker and
      footsteps/tick are interval-timed, not synced to picture.
      Batch 1 01 is silent — never post it by accident.
- [ ] **Loudness/peak confirmed for the final file**: −14 LUFS,
      TP ≤ −1.5 dBTP target. Known exceptions needing a fix or an
      explicit accept: batch 1 01/02/03, batch 3 02 (−14.99),
      Leap 2 (−12.78), Leap 3 (−13.27, TP −1.38).
- [ ] **HD upload**: upload the local master MP4 itself (1080×1920
      shorts / Part 1; Leap films are 720×1280 upscaled from 360×640 —
      owner accepts that softness or orders a re-render first). Do not
      upload a chat-compressed copy. Enable the platform's HD /
      high-quality upload setting where offered, and re-check the
      posted result for recompression damage before announcing it.
- [ ] **File identity confirmed**: filename + SHA-256 match the
      verification record for the approved variant (records were
      regenerated from the local MP4s 2026-12-31, SHA cross-check
      33/33), so the approved cut is the posted cut.
- [ ] **Posting slot/caption/account confirmed by owner** — agents do
      not post on the owner's behalf without his explicit go-ahead
      for that post.

## Recommended posting order — PROPOSAL ONLY

This is a proposal for the owner to accept, change, or reject. It
approves nothing. Every item still needs its own verdict + checklist
above. Rationale: lead with story, not hook loops; newest character
version before older duplicates; never two same-hook variants in one
wave; placeholder/template material excluded.

Wave 1 (story first): Leap 1 → Leap 2 → Leap 3, spaced out, each with
its poster as cover. These are the only beginning/middle/end pieces.
Part 1 slots in only after its audio decision + verdict; as the
longest piece (63 s) it works better once the account has the Leap
films up, not as the cold open. Owner may disagree — his call.

Wave 2 (newest shorts): batch 7 (character_v6) four variants, order
01 SHE|LOOKED UP → 04 DO NOT|LET GO → 02 CATCH|THE WIND →
03 HOLD ON|TO THE SKY, interleaved with Wave 1 leftovers rather than
four kite hooks back-to-back.

Wave 3 (only if owner wants more volume): batch 3 tick/face lines
(01, 02, 07, 08 — hooks not duplicated in batch 7), then batch 2
01–06 noir/envelope/return lines if the visible loop passes his
phone-size verdict. Batch 6 only for hooks where he prefers the
character_v4 cut over batch 7; batch 4 only if he specifically wants
the proof short; batch 3 kite/rooftop (03–06) only if batch 6/7 are
rejected. Batch 1, batch 2 07–10, batch 5: do not post (see options
below for changing that).

Cadence, platform, and time of day are owner decisions; no record in
these sources sets them, so none is proposed as fact here.

## Batch 2 variants 07–10 — placeholder replacement options

Current state: 07-tick-a / 08-tick-b reuse Story B, 09-kite-a /
10-rooftop-b reuse Story C. Recorded `swap_with` notes: 07/08 "Hero:
clockmaker bench / clock face insert, 4-6s"; 09 "Hero: rooftop kite
catch, subjects centre frame, 4-6s"; 10 "Hero: rooftop wide at dusk,
kite in sky, 4-6s". Options, cheapest first:

- **A. Retire 07–10, use batch 3 equivalents.** Batch 3 already
  replaced these placeholders with real heroes: tick = b3-01/02,
  kite = b3-03/04, rooftop = b3-05/06. Zero new rendering. Cost:
  hook set changes (08 TIME IS|RUNNING OUT has no batch 3 twin;
  b3-02 is TIME CAME|BACK), and batch 3 heroes still loop (2.5 s in
  6 s) with character_v2 face limits. Needs batch 3 verdict.
- **B. Re-render batch 2 template with batch 3 hero files swapped
  in** (`blender/output/hero3/hero3-tick.mp4`, `hero3-kite.mp4`,
  `hero3-rooftop.mp4`), keeping batch 2's exact hooks, captions,
  punch-ins and sound, `placeholder=False`, then re-verify
  (video-stream duration, loudnorm, SHA) and update the record.
  Preserves the A/B hook pairs. Cost: one rebuild + QC pass; loop
  behaviour inherited from the hero length.
- **C. Shoot/render new dedicated 4–6 s heroes** per the `swap_with`
  notes (clockmaker bench/clock insert, rooftop kite catch centred,
  rooftop wide at dusk), ideally ≥6 s so nothing loops, then option
  B's swap. Highest quality, highest cost: new hero renders + QC,
  character version decision (v2-era look vs character_v6).
- **D. Publish as-is — not recommended, records forbid it.** Audit
  and verification notes both say must not be published as-is.
  Listed only so the owner can explicitly reject it.

Proposal (owner decides): A if batch 3 passes his verdict, else B.
C only if he wants these four hooks as flagship posts.

## Batch 1 audio defect — fix options

Defects (measured 2026-12-31 from finished files): 01-noir-past
silent audio track; 02-envelope −15.11 LUFS / TP −0.94 dBTP;
03-return −12.31 LUFS. 04/05/06 pass. Separate non-audio defects:
re-cut template-proof footage, 01 loops a 2 s shot, subs inside
bottom UI, hooks over faces.

- **A. Retire batch 1 (proposal).** It was a template proof; batch 2
  01–06 already redo the noir/envelope/return hooks with real heroes,
  measured two-pass loudnorm, and fixed caption placement. Zero fix
  cost. Batch 1 stays as history.
- **B. Audio-only repair, keep picture.** Two-pass loudnorm re-mux of
  02/03 to −14 LUFS / TP ≤ −1.5 (batch 2 recipe: filter TP target
  −2.0 for AAC overshoot margin, re-measure finished file, correction
  passes); synthesize a sound bed for 01 (batch 2 rain/neon/sting
  recipe exists) or copy a measured bed, then re-verify all six and
  regenerate the record. Cheap, but caption-in-UI-zone, hook-over-face
  and loop defects remain — publishable only if owner accepts those
  after phone-size viewing.
- **C. Full rebuild through the batch 2 template** (real heroes,
  safe-area captions, measured loudnorm). This is effectively batch 2
  again; only worth it for a hook batch 2 does not cover — batch 1
  has none (all six hooks exist in batch 2/3).
- **D. Post 01 silent with platform music — not recommended without
  explicit owner call.** Silence is a defect in the record, not a
  creative choice anyone approved; loop + caption defects remain.

Proposal (owner decides): A. B only if he has a specific reason to
keep the batch 1 cuts themselves.

## What this prep does not do

No approval claimed for any batch, Leap film, or Part 1. No posting,
no upload, no re-render, no record edits. Next step is owner verdicts
— see `docs/OWNER-DECISIONS.md`.
