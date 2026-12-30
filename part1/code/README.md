# XSX Studio Part 1 v2

Cinematic neo-noir detective story animation, drawn entirely with canvas code
for TikTok @xsxstudioxsx. Experiment. Study. Execute.

The same `script.js` powers the live preview and the rendered video:
`drawFrame(t)` is deterministic, so every video frame is rendered from this
exact code at 1080x1920, 60fps.

## Timeline (63 seconds, no intro text)

- 0-5s: text-free opening inside the story world. Retro city at night,
  detective walking, rain, neon, elevated train, searchlights.
- 5s: the last human; rain every night, no footprints.
- 13.5s: robots erase human memories one by one; sometimes he forgets his name.
- 23.2s: a drone drops a letter.
- 27s: the letter says do not trust your past. A tracker blinks on the seal.
- 32.3s: opening it blacks out the city; robot police eyes open one by one.
- 42.2s: they call his name and chase him; letter to his chest, he runs into the rain.
- 51.8s: final question. Is the sender saving him, or luring him into a trap?
- 59.5s: minimal XSX STUDIO end card. No story text promises.

Visual system: five parallax Art Deco city layers, gradients and glow,
flickering HOTEL/BAR/JAZZ/NOIR neon, elevated train, flying cars,
searchlights, two-layer rain with puddle ripples, lightning, wet-street
neon reflections, foreground pillars with swinging lanterns, and a
human-like red-scarfed detective with weighted walk/run and cloth movement.

## Run

Open `index.html` (it centers the 1080x1920 canvas responsively via
`style.css` `.stage`). It loops the 63 second timeline
(`DURATION = 63` in `script.js` is the single source). For browser
frame capture, set `window.__XSX_RENDER__ = true` before loading
`script.js` and call `drawFrame(t)`.

## Offline render

`render.mjs` renders deterministically without a browser and pipes
rawvideo to ffmpeg (libx264). `script.js` is require()-able in Node
(browser globals are guarded) and exports `drawFrame`, `DURATION`,
and `scrollAt`.

```sh
node render.mjs --out part1.mp4                 # full 63s, 1080x1920, 60fps
node render.mjs --audio voice.wav --out part1.mp4
node render.mjs --start 41.5 --duration 2 --fps 12 \
  --width 540 --height 960 --out /tmp/preview.mp4
```

Options: `--duration --fps --width --height --out --audio --start
--crf --preset --software`. Progress goes to stderr; the output is
validated with ffprobe (codec, size, fps, frame count, duration)
before success is reported.

Backend: the `canvas` npm package if installed, otherwise a built-in
pure-JS software rasterizer. Honest limitation of the software
backend: it has no font rasterizer, so Latin text uses a built-in
stroke font and Burmese captions are drawn as outlined placeholder
boxes at the right position and size, not readable glyphs. For a
publishable master with real Burmese captions, install `canvas`
(with a Myanmar font such as Noto Sans Myanmar on the system) or
capture frames from `index.html` in a browser. A full-length
full-size software render is slow; use lower fps/size for previews.

Parallax scroll is `scrollAt(t)`: 24px/s, 74px/s during the chase
(42.2-51.8s), integrated analytically so it never jumps at a beat
boundary. Covered by `tests/test_part1_scroll.py`.

Burmese captions are solid white. Never use a chrome gradient on Burmese
text, it clips descenders.
