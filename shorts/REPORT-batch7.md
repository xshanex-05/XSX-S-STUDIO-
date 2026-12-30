# XSX Studio batch7 — character_v6 kite + alar + ear (continuing work, not finished)

Date: 2026-12-30. No deploy/publish/commit/Part 1 integration. No visual approval claimed.

## What changed
- `blender/character_v6.py` (new, v5/v4/v3 untouched): wrapper on v5.
  - Alar groove/sidewall: second displacement field on the nose-merged head
    mesh — groove arc lateral/above each alar wing, slight wing lift, faint
    sidewall + nasolabial channels. One continuous skin surface.
  - Ear pass: v3 ear ellipsoid + torus rim removed; rebuilt shell, helix tube
    (open, tapers into lobe), recessed darker concha, antihelix ridge, tragus,
    lobe; ear skin darker/warmer than face (pale-disc fix).
  - Pass 2 after stills: ear moved proud of hair side mass (pass 1 buried),
    tragus tucked back (read as floating ball), groove deepened.
- `blender/face_v6_proof.py`: v5 vs v6 front / three-quarter / profile,
  identical camera/lighting (540x960, Cycles 16spp).
- `blender/hero_batch7.py`: batch6 kite shot with character_v6 for both
  characters; 120 frames, 4.0s, 405x720 Cycles simp 2spp OIDN, hero mp4
  720x1280 30fps verified (ffprobe duration 4.000s).
- `shorts/make_batch7.py`: 4 variants, 6s, 1080x1920, 30fps. Full-frame
  variants keep top caption (lower-third covered faces at poster time —
  checked and reverted); punched variants lower-third.
  All measured PASS: -14.01 to -14.02 LUFS, TP -5.31 to -5.67 dBTP.
  Sound synthesized, not ear-verified.

## Evidence
- blender/output/hero7/hero7-face-sheet-phone390.png (v5/v6 front/3-4/profile)
- blender/output/hero7/hero7-ear-nose-crops.png
- blender/output/hero7/hero7-kite.mp4, hero7-kite-strip-phone390.png
- shorts/output/batch7/xsx-b7-01..04 mp4 + posters + verification.json
- shorts/output/batch7/xsx-shorts-batch7-phone390.png (+ safearea)

## Honest weaknesses
- Ear still mostly behind hair side mass in profile; helix/lobe read, concha
  detail does not at phone size. Tragus still a small separate bump close-up.
- Alar/sidewall lines read in 3/4 but a bit straight/crease-like; nose still
  soft, not sculpted. Eyes still slightly staring front-on.
- Clouds cotton-puff, sun centre pale, windows bloom blobs (unchanged).
- 4s hero in 6s shorts: slow + held end frame, no loop, but hold is static.
- Sound synthesized, not ear-verified.

## Next weakest
Hair side mass vs ear relationship (tuck hair behind ear), mouth/lip pass,
cloud volume, longer hero takes. Keep working, do not stop.
