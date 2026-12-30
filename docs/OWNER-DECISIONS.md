# XSX Studio — Owner decisions needed

Date: 2026-12-31 (Asia/Yangon). Owner / final approval: xshanex.
Ordered with the ~2-minute items first. Each item says what to decide,
the exact steps, and what it unblocks. Nothing here is approved,
published, merged, or deployed until the owner does it or says so.
Detail: `docs/EDITORIAL-PREP-2026-12-31.md`, `docs/CI.md`,
`docs/LIPSYNC-OWNER-TAKE.md`, `REPORT.md` §5/§7/§8.

## 1. Merge branch `completion/final-20261231` into `main` — DONE 2026-12-31

Owner said allow-all / do everything (2026-12-31), so Cold merged
the completion branch into `main` locally (fast-forward) and pushed
`main` via the GitHub API snapshot. `.github/workflows/ci.yml` is
committed locally but still cannot be pushed through the App
(403 workflows permission, item 2) — expected, not a missing file.
Verify on GitHub `main`: `REPORT.md` §9, this file, and
`docs/EDITORIAL-PREP-2026-12-31.md` present.

## 2. Enable GitHub Actions CI — paste workflow or grant permission, ~2 min

State: local CI passes (120 curated tests, `docs/FINAL-CI-STATUS.md`);
GitHub runs no CI because the App token lacks the **workflows**
permission and any push touching `.github/workflows/*` gets 403
(`docs/CI.md`). Pick one route:

Route A — web-UI paste (no permission changes), exact steps from
`docs/CI.md`:

1. Repo **Code** tab, branch `main` (after item 1).
2. **Add file → Create new file**, name it exactly
   `.github/workflows/ci.yml`. If GitHub says it already exists,
   stop and check the **Actions** tab instead of overwriting.
3. Paste the full fenced `yaml` block from `docs/CI.md` ("Exact
   `ci.yml` content", 2,173 bytes, verified byte-identical to the
   local workflow 2026-12-31) — nothing before or after, no fences.
4. **Commit changes** directly to `main`. If branch protection
   blocks it, create a branch + PR and merge it; the file must land
   on `main`.
5. **Actions** tab: a **CI** run should start with three jobs —
   `Python 3.11`, `Python 3.12`, `Node syntax check`. All green =
   GitHub CI live. No run: **Settings → Actions → General**, confirm
   Actions are allowed, re-check Actions. Do not paste twice.

Route B — grant permission: give the GitHub App / API token the
**workflows** permission (`workflow` scope), then the existing local
`.github/workflows/ci.yml` can be pushed normally. Note Route A does
not fix the App permission: later workflow edits still need the web
UI (pencil icon on the file) unless Route B is also done, and
`docs/CI.md`'s embedded copy must be updated in the same change.

Unblocks: CI on every push/PR; ends "local PASS is the only gate".

## 3. Part 1 audio + verdict — decision ~2 min, execution after

State: `part1-burmese-1080x1920-60fps.mp4`, 63.000 s, 1080×1920,
60 fps, 3780 frames, Burmese captions verified readable at phone390,
**no audio track**, not approved/published (REPORT.md §8). SHA-256
`c9bcc880d0227c8f2a8927a7eafbfe054635fb4940fa5b1b319ed3e46f0ab90b`
(local binary only).

Decide one audio route:

- **A. Owner voice narration** (his real voice, per standing shorts
  rule): record/send the take, Cold muxes, loudnorms to −14 LUFS /
  TP ≤ −1.5, re-verifies stream durations, owner ear-checks at
  phone size before any approval.
- **B. Music/score only**: owner picks/approves the track and rights
  to use it; same mux + measure + ear-check steps.
- **C. Silent by design**: owner explicitly accepts a silent 63 s
  post (platform music added at upload is then his call at post
  time). Silence must be a decision, not a leftover.

Also decide in the same sitting: approve/reject/revise the exact cut
and burned-in Burmese caption text; pick the cover/thumbnail frame;
confirm platform + post caption text. Until then Part 1 stays
NOT APPROVED and unposted.

## 4. Editorial approvals — batches 1–7, Leap 1–3

State: **no batch, Leap film, or Part 1 is editorially approved**
(`editorial_approval: none_recorded` in every verification record;
demo-only in every report). Full table, defects, and checklist:
`docs/EDITORIAL-PREP-2026-12-31.md`. Watching time is the cost here;
the decision itself is one line per item.

Exact steps:

1. Watch at phone size (real files, not posters): suggested order
   Leap 1, Leap 2, Leap 3, batch 7 ×4, batch 6 ×4, batch 3 ×8,
   batch 2 01–06, batch 4. Batch 1, batch 2 07–10, batch 5 need no
   viewing unless items 5–6 below change their status.
2. Ear-check sound on the phone speaker for anything he might
   approve — synth sound has never been ear-verified.
3. Reply per item: **approve / reject / revise + what to change**.
   Approval must name the exact variant/file (e.g. "b7-01 approve"),
   because hooks repeat across batches and only one version per
   hook should post per wave.
4. For approved items, also approve: cover frame/poster, burned-in
   hook + sub text, post caption text, platform. Then the publish
   checklist in the editorial prep gates the actual post; agents
   post nothing without his explicit go-ahead for that post.

Known loudness exceptions to accept or send back for fix in the same
verdict: batch 3 02-tick-b −14.99 LUFS, Leap 2 −12.78 LUFS,
Leap 3 −13.27 LUFS / TP −1.38 dBTP.

## 5. Batch 2 07–10 placeholders + batch 1 audio — disposition, ~2 min

Decide (options + trade-offs in editorial prep):

- Batch 2 07-tick-a, 08-tick-b, 09-kite-a, 10-rooftop-b are
  placeholder footage, must not publish as-is. Pick: **A** retire,
  use batch 3 equivalents / **B** re-render batch 2 template with
  batch 3 heroes / **C** new dedicated 4–6 s heroes per the recorded
  `swap_with` notes. Proposal was A if batch 3 passes, else B.
- Batch 1: 01 silent, 02 −15.11 LUFS / TP −0.94, 03 −12.31 LUFS,
  plus template-proof footage and subs inside the bottom UI zone.
  Pick: **A** retire (proposal) / **B** audio-only repair keeping
  picture defects / **C** full rebuild (= batch 2 again).

One reply with two letters unblocks the work; execution + re-verify
+ record regeneration is agent work after that, then item 4 verdict
still applies to any rebuilt file.

## 6. Lip-sync voice takes — record ~5–10 min

State: lip-sync is synthetic-tested only; **AUDIO NOT VERIFIED**,
`audio_verified: false` everywhere, `mouth_*` replacement variants
not sculpted yet (`docs/LIPSYNC-OWNER-TAKE.md`,
`docs/FINAL-LIPSYNC-VALIDATION.md`). No real voice = no claim it
works. Blocked on the owner only for the takes.

Record each line as its own file, normal speaking voice:

**Burmese** → `owner_take_my.wav`

> မနက်ဖြန် ပွဲမှာ အားလုံးအတူ ကစားဖို့ စောစောလာပြီး သေချာအသင့်ပြင်ထားပါ။

**English** → `owner_take_en.wav`

> Bro, open up — we move at moonrise, please don't be late.

Exact steps (full guide in `docs/LIPSYNC-OWNER-TAKE.md`):

1. Quiet room, fan off, door closed; airplane mode / Do Not Disturb.
2. Phone 15–20 cm from mouth, slightly to the side, held still.
   WAV (PCM) mono 44.1/48 kHz if the app offers it; m4a/mp3 as-is
   is fine too — say so and Cold converts (prep CLI rejects non-WAV
   on purpose).
3. Record, wait ~0.5 s, say the line once, wait ~0.5 s, stop.
   2–6 s per file, normal voice, peaks roughly −12 to −3 dB.
   2–3 takes per line, send the best each.
4. Send the files to Cold in chat, or drop them at
   `audio/owner_takes/owner_take_my.wav` and
   `audio/owner_takes/owner_take_en.wav` in the repo.
5. Cold then runs, from repo root:
   `python3 -m audio.lipsync_prep audio/owner_takes/owner_take_my.wav --text "မနက်ဖြန် ပွဲမှာ အားလုံးအတူ ကစားဖို့ စောစောလာပြီး သေချာအသင့်ပြင်ထားပါ။"`
   and the English equivalent, reports PASS/WARN/FAIL, sculpts the
   `mouth_*` variants the report names, renders, and brings it back
   for phone-size review. PASS means usable input only — the mouth
   still has to pass his eyes.

## 7. Binary assets route — 11,423 files / 9.82 GB local-only

State: rendered videos, images, `.blend` files, evidence ZIPs stay
on the local machine; the GitHub snapshot push accepts text only.
Inventory: `docs/BINARY-INVENTORY-LOCAL.md` (96 MP4s / 1,991.8 MB,
2,349 PNGs, 14 `.blend`, 27 ZIPs, etc.). Consequence today: GPTWeb
and any repo-only reviewer cannot watch frames or re-probe files;
visual verdicts need the owner to share files or a re-render.

Decide one route:

- **A. Keep local + inventory (current).** Zero cost/risk. Accept
  that GitHub is code+records only and backups are the owner's
  responsibility. Say where the backup copy lives, or accept
  single-machine risk explicitly.
- **B. Selective upload of key deliverables only** (approved masters
  + posters, e.g. Part 1, Leap films, approved shorts) via GitHub
  Releases or web upload with owner login. Small, reviewable;
  bulk frames/caches stay local. Steps: owner approves the exact
  file list → upload → record URLs + SHA-256 in the inventory doc.
- **C. Git LFS for the repo.** Real versioned binaries, but needs
  owner account/storage quota decision (9.82 GB is beyond free
  tiers), a real git push with owner login, and history planning
  before first LFS commit. Do not start without his explicit
  storage/cost call.
- **D. External storage (Drive/object storage) + links in repo.**
  Owner picks provider/account; agents upload only the approved
  list; links + hashes recorded in `docs/BINARY-INVENTORY-LOCAL.md`.
  Watch link expiry/permissions — a dead link is worse than an
  honest local-only note.

Also bundled here (REPORT.md §3I): 7 tracked binaries already in the
repo — removal is an owner decision; and branch protection on
`main` (recommended in README, not applied) is an owner GitHub
setting, ~2 min: **Settings → Branches → Add rule** for `main`,
require PR before merging (keep direct-commit exception in mind for
the CI paste in item 2 — do item 2 first or use the PR route there).

## Not owner-blocked (for the record)

Local CI gate, shorts freeze-tail fix, verification-record
regeneration, lip-sync prep CLI/adapter, Part 1 Burmese render:
done and documented (REPORT.md §7–§8, `docs/FINAL-*.md`). Remaining
agent work after the decisions above: mouth-variant sculpting after
item 6, any rebuilds from item 5, loudness fixes from item 4,
Leap re-renders/retopology if ordered. Production Ready / APPROVED /
PUBLISHED are still not claimed for anything.
