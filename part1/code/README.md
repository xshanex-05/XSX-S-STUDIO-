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

Use `script.js` with a page containing
`<canvas id="scene" width="1080" height="1920"></canvas>` and link
`style.css`. It loops the 63 second timeline. For frame rendering, set
`window.__XSX_RENDER__ = true` before loading and call `drawFrame(t)`.

Burmese captions are solid white. Never use a chrome gradient on Burmese
text, it clips descenders.
