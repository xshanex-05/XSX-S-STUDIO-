# Lip-sync owner take — recording guide

**Honest status first:** lip-sync has only synthetic-tone tests so far
(23 in `tests/test_lipsync.py`, 14 intake/export tests in
`tests/test_lipsync_prep.py`). No real voice has been run through it,
and no `mouth_*` replacement-face variants are sculpted yet.
**AUDIO NOT VERIFIED** — every timeline/export carries
`audio_verified: false`. Nobody can claim the lip-sync works until
your take below is recorded, run through the prep CLI, rendered on
the character, and reviewed at phone size. This doc exists so that
moment is drop-in, not a research project.

What is ready: intake validation/normalisation, the shape timeline
(REST/CLOSED/MBP/A/E/I/O/U/FV, coarticulation weights, timing
offset), Burmese-cluster + English + ARPAbet hint mapping, and a
Blender adapter (`audio/lipsync_blender.py`) that turns a timeline
into a `handmade_system.ReplacementFaces` schedule + per-frame CSV.
What is blocked on you: the two voice takes below. What is blocked
on sculpting: the `mouth_a` … `mouth_fv` variants the schedule
names (the report lists exactly which ones a take needs).

## The two lines

Record each line as its own file, normal speaking voice, like you are
talking to the Shanesters before a match. The lines are picked to hit
every mouth shape: open (A), round (O/U), spread (E/I), closed (MBP).

**Burmese** → `owner_take_my.wav`

> မနက်ဖြန် ပွဲမှာ အားလုံးအတူ ကစားဖို့ စောစောလာပြီး သေချာအသင့်ပြင်ထားပါ။

**English** → `owner_take_en.wav`

> Bro, open up — we move at moonrise, please don't be late.

## Recording tips (phone is fine)

- Quiet room: fan off, door closed, no TV/music behind you.
- Airplane mode / Do Not Disturb on, so a notification does not ruin
  the take.
- Phone 15–20 cm from your mouth, slightly to the side (not directly
  in front, that pops the "ပ / p" sounds), held still or resting on
  something soft — no hand rubbing on the case.
- Format: WAV (PCM) if your recorder app offers it, mono, 44.1 or
  48 kHz. If the app only saves m4a/mp3, send that file as-is and say
  so — the prep CLI rejects non-WAV on purpose, and Cold will convert
  it first rather than you fighting recorder settings.
- Press record, wait about half a second, say the line once, wait
  half a second, stop. Aim 2–6 seconds per file.
- Normal voice. Do not shout (clipping) and do not whisper (too
  quiet). If the recorder shows a level meter, peaks around
  −12 to −3 dB are the sweet spot.
- Do 2–3 takes per line and send the best one each. A flubbed word is
  fine to send too if it is the best-sounding take — say which.

## Where to drop the files

Put them in the repo at:

```
audio/owner_takes/owner_take_my.wav
audio/owner_takes/owner_take_en.wav
```

(create the `owner_takes` folder), or just send the files to Cold in
chat and Cold will place them there. Originals are never modified by
the tooling.

## Run the intake

From the repo root:

```bash
python3 -m audio.lipsync_prep audio/owner_takes/owner_take_my.wav \
    --text "မနက်ဖြန် ပွဲမှာ အားလုံးအတူ ကစားဖို့ စောစောလာပြီး သေချာအသင့်ပြင်ထားပါ။"
python3 -m audio.lipsync_prep audio/owner_takes/owner_take_en.wav \
    --text "Bro, open up — we move at moonrise, please don't be late."
```

The `--text` is the exact line you read; it hints the mouth-shape
order while the audio decides timing. Leave it off and the shapes
come from the audio alone — running both ways is a useful comparison.
(A hand-written ARPAbet list works too: `--phonemes "HH AH L OW"`,
instead of `--text`, never both.)

Timing knobs, all optional, defaults in brackets:
`--offset-ms` [0] shifts the mouth later (+) or earlier (−) against
picture — the first thing to try if closures land late/early;
`--fps` [12] is the Blender frame grid for the schedule/CSV;
`--coarticulation-ms` [60] smoothing half-window (0 = hard shapes);
`--closure-max-ms` [120] longest gap still read as an MBP closure;
`--silence-closure-ms` [80] CLOSED beat when a pause starts;
`--min-hold-ms` [80] shortest vowel segment kept.

## What you get

Beside each take, five new files:

| File | What it is |
|---|---|
| `owner_take_my_16k_mono.wav` | Working copy: mono, 16 kHz, peak-normalized to −3 dBFS. Analysis only — final short audio still uses your original. |
| `owner_take_my_lipsync.json` | Mouth-shape timeline (40 ms frames + segments + coarticulation weights + config), intake result embedded under `prep`, `audio_verified: false`. |
| `owner_take_my_timing.csv` | Segment timing table: start/end/duration/shape/frames/mean jaw — eyeball it against the take. |
| `owner_take_my_blender.json` | ReplacementFaces schedule (`mouth_*` variants, snapped to the `--fps` grid; REST = neutral original mouth) + per-frame rows + `required_variants`. |
| `owner_take_my_blender.csv` | One row per Blender frame: frame/t/shape/variant/jaw/round/width + a weight column per shape, for shape-key drivers or spreadsheet checks. |

And a printed intake report ending in a verdict:

- **PASS** — usable take, proceed to visual review.
- **WARN** — usable, but read the warning (quiet, long silence at the
  ends, slight clipping…). Re-recording is cheap; consider it.
- **FAIL** — re-record: too quiet, clipped, mostly silence, or too
  short. The report says which and what to change. Outputs are still
  written so the failure can be inspected.
- Missing/corrupt/non-WAV input prints one clear `FAIL: …` line and
  exits with code 2 — no traceback, no partial outputs.
  (Exit codes: 0 PASS/WARN, 1 FAIL, 2 input error.)

Example shape of the report (numbers will differ per take):

```
XSX lip-sync intake
  file:      audio/owner_takes/owner_take_my.wav
  format:    48000 Hz, 1 ch, 16-bit, 3.42s
  level:     peak -6.1 dBFS, RMS -21.4 dBFS, clipping 0.000%
  silence:   18% (leading 0.48s, trailing 0.52s, voiced 2.81s)
  checks:
    [PASS] duration: 3.42s
    ...
  blender:   audio/owner_takes/owner_take_my_blender.json + ..._blender.csv
  variants:  mouth_a, mouth_closed, mouth_e, mouth_mbp, ...
VERDICT: PASS -- usable take
```

## After PASS

PASS means the *input* is usable. It does not mean the mouth looks
right. Next steps, in order:

1. Sculpt/register the variants named in the report's `variants:`
   line (one mouth per shape, each hiding the neutral `mouth`
   group). Until then the schedule names mouths that do not exist,
   and ReplacementFaces would show the neutral mouth for those
   beats — the adapter reports them as `missing_variants` instead
   of hiding that.
2. In Blender, attach the timeline (repo root + `blender/` on
   `sys.path`):

   ```python
   import json, sys
   sys.path.insert(0, "/path/to/xsx-studio")
   sys.path.insert(0, "/path/to/xsx-studio/blender")
   import handmade_system as H
   from audio.lipsync_blender import apply_to_replacement_faces

   faces = H.ReplacementFaces({"mouth": [mouth_obj]})
   faces.add_variant("mouth_a", [mouth_a_obj], hides=["mouth"])
   # ... one add_variant per required variant ...
   timeline = json.load(open("audio/owner_takes/owner_take_my_lipsync.json"))
   report = apply_to_replacement_faces(faces, timeline, fps=12)
   assert not report["missing_variants"], report["missing_variants"]
   # per frame, as in leap2_firstlight: faces.apply(t, frame)
   ```

   Or adapt an existing timeline without re-running prep:
   `python3 -m audio.lipsync_blender owner_take_my_lipsync.json
   --fps 12 --out-json x_blender.json --out-csv x_blender.csv`
   (`--offset-ms` there shifts the schedule only).
3. Render and judge at phone size against your voice — closures on
   မ/ပ/b/p, round lips on the ော/ူ/oo sounds, FV on f/v, mouth shut
   (CLOSED) then relaxed (REST) in pauses, no jaw flapping. If
   everything is uniformly early/late, re-run prep with
   `--offset-ms` (±40 ms steps) before touching anything else.

Only after that review can anyone say the lip-sync works, and the
heuristic limits in `audio/lipsync.py` (not phoneme recognition,
text hints spread evenly over voiced frames) stay on the record
either way.
