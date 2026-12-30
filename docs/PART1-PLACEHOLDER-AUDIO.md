# Part 1 Placeholder Audio — NOT FINAL, NO VOICE, NOT PUBLISHABLE

> **PLACEHOLDER ONLY.** This audio is a synthesized ambient score. It
> contains **no voice and no text-to-speech**, it is **not the owner's
> voice**, and the muxed video **must not be published** as Part 1. Its
> only job is to let the 63-second Part 1 cut be reviewed with sound
> (pacing, mood, blackout dip, chase pulse) before the owner records the
> real Burmese voiceover. The muxed file carries this in its name
> (`PLACEHOLDER-AUDIO`) and in its MP4 title/comment metadata.

Created 2026-12-31. Script and this doc live in the repo; the WAV/MP4
binaries are local-only under `~/workspace/your_files/xsx-studio-part1/`
and are not committed.

## What it is

`part1/code/make_placeholder_audio.py` — deterministic, Python standard
library only (`wave`, `math`, `random`, `array`, `argparse`; no numpy).
Same seed + duration + sample rate always produces a byte-identical WAV
(verified: two 3 s renders, identical SHA-256).

Layers, all synthesized:

- **Rain** — seeded white noise through a one-pole lowpass plus a little
  hiss, independent per channel for stereo width.
- **Drone pad** — four sine voices gliding (smoothstep, ~2.5 s) through
  Dm → Dm(add9) → Bbmaj7 → Fmaj7 → A7sus → Dm (dark) → Gm (chase) → Dm,
  with a slow breathing LFO and slight per-voice stereo placement.
- **Plucks** — sparse piano-like notes (D minor pentatonic, composite
  harmonics, exponential decay), seeded placement per section, denser at
  the letter drop, sparsest after the blackout.
- **Distant siren** — quiet 620–980 Hz sine sweep (~6.5 s period),
  swelling in from the memories section, strongest under the robot-eyes
  and chase sections, gone by the end card.
- **Heartbeat pulse** — double thump (52 Hz + 48 Hz, ~97 bpm) in the
  chase section only (42.2–51.8 s), ramped in and out.
- **Blackout dip** — overall level drops to ~7% at 32.4 s, holds low to
  33.3 s, recovers by 37.5 s as the robot eyes open.
- Fade in ~1.8 s, fade out over the last ~3.2 s. Peak-normalized to
  −1.5 dBFS.

Intensity (rain/pad/siren/master) is keyframed on the story-beat
boundaries 5, 13.5, 23.2, 27, 32.3, 42.2, 51.8, 59.5 and 63 s and
linearly interpolated between them.

## Usage

```sh
# Full 63 s placeholder WAV (defaults: 63.0 s, 48 kHz, seed 20261231)
python3 part1/code/make_placeholder_audio.py \
  --out ~/workspace/your_files/xsx-studio-part1/part1-placeholder-audio.wav

# Short test render (beat boundaries scale proportionally)
python3 part1/code/make_placeholder_audio.py --out /tmp/test.wav --duration 3

# Mux onto the silent cut (video copied bit-exact, AAC 48 kHz stereo)
ffmpeg -i part1-burmese-1080x1920-60fps.mp4 -i part1-placeholder-audio.wav \
  -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 192k -ar 48000 -ac 2 \
  -movflags +faststart part1-burmese-PLACEHOLDER-AUDIO.mp4
```

Options: `--out` (required), `--duration` (default 63.0), `--sample-rate`
(default 48000), `--seed` (default 20261231).

## Replacing it with the real voice

1. Owner records the Burmese voiceover against the 63 s cut (his own
   voice only; no TTS, no clone).
2. Mix: voice on top, this bed (or a real score) ducked underneath, or
   replace the bed entirely. Keep the blackout dip and chase pulse
   moments if the bed is kept — they are timed to the beats above.
3. Export a 63.0 s 48 kHz stereo WAV, re-mux with the command above,
   **without** `PLACEHOLDER` in the filename and without the placeholder
   title/comment metadata.
4. Verify before publish: ffprobe both streams (63.0 s), loudnorm
   integrated loudness against the platform target, and a phone-speaker
   listen for voice clarity over the bed.
5. Delete or archive the placeholder MP4 so it can never be uploaded by
   mistake.

## Measured metrics (2026-12-31, this machine)

Placeholder WAV (`part1-placeholder-audio.wav`):

- PCM s16le, 48000 Hz, stereo, 63.000 s, 12,096,044 bytes
- Peak −1.50 dBFS, RMS −20.42 dBFS (script-reported)
- loudnorm: integrated −18.31 LUFS, true peak −1.50 dBTP, LRA 9.00 LU

Muxed MP4 (`part1-burmese-PLACEHOLDER-AUDIO.mp4`):

- Video: h264 1080×1920 60 fps, 63.000 s, stream-copied — streamhash
  SHA-256 `773dc6c22a5f5003fb6885062364b40b10da409d07a723e7ab77f3c382dfd6b4`
  identical to the silent source, so the picture is bit-exact.
- Audio: AAC 48000 Hz stereo 192 kb/s, 63.000 s
- Container: 63.000 s, 99,842,796 bytes, faststart verified
  (`moov` atom at offset 32, before `mdat`)
- loudnorm: integrated −18.49 LUFS, true peak −1.63 dBTP, LRA 8.90 LU
- volumedetect: mean −20.5 dB, max −1.7 dB

Section mean levels (WAV, volumedetect) — shape follows the beats:

| Section | Window | Mean level |
| --- | --- | --- |
| Opening | 0–5 s | −25.4 dB |
| Last human | 5–13.5 s | −22.1 dB |
| Memories erased | 13.5–23.2 s | −22.8 dB |
| Letter drop | 23.2–27 s | −21.2 dB |
| Warning / tracker | 27–32.3 s | −20.1 dB |
| Blackout dip | 32.3–33.5 s | −32.9 dB |
| Robot eyes | 35–42.2 s | −18.2 dB |
| Chase (heartbeat) | 42.2–51.8 s | −16.4 dB |
| Final question | 51.8–59.8 s | −23.0 dB |
| End card (fade out) | 59.5–63 s | −30.0 dB |

Short-render test: `--duration 3` → WAV header verified
(2 ch, 16-bit, 48000 Hz, 144,000 frames = 3.000 s), peak −1.50 dBFS,
and byte-identical across two runs (determinism check).

## SHA-256

- `part1-placeholder-audio.wav`:
  `57fa62eef45846b34a7d200f62dcba8922d7f6a1e391468c70be4bdd8ae9b845`
- `part1-burmese-PLACEHOLDER-AUDIO.mp4`:
  `d2e1daa7880095ccd67ceb2547f1bdda4dc68ee1c2fbec86a6c1518368ab9313`
- Silent source `part1-burmese-1080x1920-60fps.mp4` (unchanged):
  `c9bcc880d0227c8f2a8927a7eafbfe054635fb4940fa5b1b319ed3e46f0ab90b`
