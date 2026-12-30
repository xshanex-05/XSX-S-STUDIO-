#!/usr/bin/env node
// XSX Studio Part 1 — deterministic offline renderer.
//
// Renders script.js drawFrame(t) frame by frame and pipes rawvideo to
// ffmpeg (libx264). No browser, no network, no randomness: the same
// arguments produce the same frames on the same machine.
//
//   node render.mjs [--duration 63] [--fps 60] [--width 1080]
//                   [--height 1920] [--out part1-render.mp4]
//                   [--audio voice.wav] [--start 0]
//                   [--crf 18] [--preset medium] [--software]
//
// Backend: if the `canvas` npm package is installed it is used (real
// Canvas2D, real fonts). Otherwise a built-in pure-JS software
// rasterizer draws the exact Canvas2D subset script.js uses.
//
// KNOWN LIMITATION (software backend): there is no font rasterizer in
// pure JS, so text is approximated. Latin text uses a built-in stroke
// font (readable, neon-tube style). Burmese captions CANNOT be drawn
// as glyphs: each Burmese cluster becomes an outlined placeholder box
// at the correct position/size, so layout and timing are right but the
// words are not readable. For a publishable master with real Burmese
// captions use render_burmese.py (this renderer with
// --raw-stdout --suppress-placeholder, genuine Burmese composited by
// PIL+raqm), install `canvas` (node-canvas, needs a Myanmar font such
// as Noto Sans Myanmar on the system), or capture frames from
// index.html in a browser. --publishable refuses the placeholder
// backend. Shadows/glow are also approximated, and edges are not
// antialiased in the software backend.
//
// A full 63s/60fps/1080x1920 software render is slow (thousands of
// frames). Use --fps 30 and/or a smaller --width/--height for previews.
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import part1 from "./script.js";

const { drawFrame, DURATION, W: SRC_W, H: SRC_H } = part1;

// ---------------- arguments ----------------
function parseArgs(argv) {
  const opts = { duration: DURATION, fps: 60, width: SRC_W, height: SRC_H,
    out: "part1-render.mp4", audio: null, start: 0, crf: 18,
    preset: "medium", software: false, rawStdout: false,
    suppressPlaceholder: false, publishable: false };
  const num = (name, v) => {
    const n = Number(v);
    if (!Number.isFinite(n)) throw new Error(`--${name} needs a number, got "${v}"`);
    return n;
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) throw new Error(`${a} needs a value`);
      return argv[++i];
    };
    switch (a) {
      case "--duration": opts.duration = num("duration", next()); break;
      case "--fps": opts.fps = num("fps", next()); break;
      case "--width": opts.width = num("width", next()); break;
      case "--height": opts.height = num("height", next()); break;
      case "--start": opts.start = num("start", next()); break;
      case "--crf": opts.crf = num("crf", next()); break;
      case "--out": opts.out = next(); break;
      case "--audio": opts.audio = next(); break;
      case "--preset": opts.preset = next(); break;
      case "--software": opts.software = true; break;
      case "--raw-stdout": opts.rawStdout = true; break;
      case "--suppress-placeholder": opts.suppressPlaceholder = true; break;
      case "--publishable": opts.publishable = true; break;
      case "--help": case "-h": opts.help = true; break;
      default: throw new Error(`unknown argument: ${a} (try --help)`);
    }
  }
  if (opts.help) return opts;
  if (!(opts.duration > 0)) throw new Error("--duration must be > 0");
  if (!(opts.fps > 0)) throw new Error("--fps must be > 0");
  if (!(opts.start >= 0)) throw new Error("--start must be >= 0");
  opts.width = Math.round(opts.width); opts.height = Math.round(opts.height);
  if (opts.width < 2 || opts.height < 2)
    throw new Error("--width/--height must be at least 2");
  if (opts.width % 2 || opts.height % 2)
    throw new Error("--width/--height must be even for yuv420p " +
      `(got ${opts.width}x${opts.height})`);
  if (opts.audio && !fs.existsSync(opts.audio))
    throw new Error(`--audio file not found: ${opts.audio}`);
  if (opts.rawStdout && opts.audio)
    throw new Error("--raw-stdout cannot mux --audio (frames only)");
  return opts;
}
const USAGE = `Usage: node render.mjs [options]
  --duration <sec>   seconds to render (default ${DURATION}, the full timeline)
  --fps <n>          frames per second (default 60)
  --width <px>       output width, even (default ${SRC_W})
  --height <px>      output height, even (default ${SRC_H})
  --out <file>       output mp4 (default part1-render.mp4)
  --audio <file>     optional audio track, muxed as AAC, cut to shortest
  --start <sec>      timeline offset to start from (default 0)
  --crf <n>          x264 quality, lower is better (default 18)
  --preset <name>    x264 preset (default medium)
  --software         force the pure-JS rasterizer even if canvas exists
  --raw-stdout       write raw RGBA frames to stdout (no ffmpeg/mp4);
                     progress and summary go to stderr
  --suppress-placeholder
                     software backend: skip Burmese placeholder boxes
                     (measureText unchanged) for an external text
                     compositor such as render_burmese.py
  --publishable      fail unless the backend draws real glyphs
                     (node-canvas); the software placeholder backend
                     is refused. render_burmese.py is the publishable
                     software path.
Non-9:16 sizes stretch the 1080x1920 scene to fit.`;

// ---------------- colors & gradients ----------------
const colorCache = new Map();
function parseColor(s) {
  if (typeof s !== "string") return { r: 0, g: 0, b: 0, a: 1 };
  let c = colorCache.get(s);
  if (c) return c;
  c = { r: 0, g: 0, b: 0, a: 1 };
  const hex = s.match(/^#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i);
  const fn = s.match(/^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,/]\s*([\d.]+%?))?\s*\)$/i);
  if (hex) {
    let h = hex[1];
    if (h.length === 3) h = [...h].map(ch => ch + ch).join("");
    c.r = parseInt(h.slice(0, 2), 16); c.g = parseInt(h.slice(2, 4), 16);
    c.b = parseInt(h.slice(4, 6), 16);
    if (h.length === 8) c.a = parseInt(h.slice(6, 8), 16) / 255;
  } else if (fn) {
    c.r = +fn[1]; c.g = +fn[2]; c.b = +fn[3];
    if (fn[4] !== undefined)
      c.a = fn[4].endsWith("%") ? parseFloat(fn[4]) / 100 : +fn[4];
  } else if (s === "transparent") c.a = 0;
  // unknown color names fall back to opaque black; script.js uses none
  c.a = Math.max(0, Math.min(1, c.a));
  colorCache.set(s, c);
  return c;
}
class Gradient {
  constructor(kind, coords) { this.kind = kind; this.coords = coords; this.stops = []; }
  addColorStop(offset, color) {
    this.stops.push({ offset: Math.max(0, Math.min(1, offset)),
                      color: parseColor(color) });
  }
  // Premultiplied RGBA lookup table (canvas interpolates premultiplied,
  // which matters for fades to rgba(0,0,0,0) glow). alphaMul = globalAlpha.
  lut(alphaMul) {
    const N = 256, pr = new Uint8ClampedArray(N), pg = new Uint8ClampedArray(N),
          pb = new Uint8ClampedArray(N), pa = new Uint8ClampedArray(N);
    const stops = [...this.stops].sort((x, y) => x.offset - y.offset);
    if (!stops.length) stops.push({ offset: 0, color: parseColor("#000") });
    for (let i = 0; i < N; i++) {
      const t = i / (N - 1);
      let s0 = stops[0], s1 = stops[stops.length - 1];
      for (let j = 0; j < stops.length - 1; j++)
        if (t >= stops[j].offset && t <= stops[j + 1].offset) {
          s0 = stops[j]; s1 = stops[j + 1]; break;
        }
      const span = s1.offset - s0.offset;
      const k = span > 0 ? Math.max(0, Math.min(1, (t - s0.offset) / span)) : 0;
      const a0 = s0.color.a, a1 = s1.color.a;
      const a = (a0 + (a1 - a0) * k) * alphaMul;
      pr[i] = (s0.color.r * a0 + (s1.color.r * a1 - s0.color.r * a0) * k) * alphaMul;
      pg[i] = (s0.color.g * a0 + (s1.color.g * a1 - s0.color.g * a0) * k) * alphaMul;
      pb[i] = (s0.color.b * a0 + (s1.color.b * a1 - s0.color.b * a0) * k) * alphaMul;
      pa[i] = a * 255;
    }
    // Signature identifies this exact LUT (stops + alpha) so paintSpan
    // can cache per-row runs for static gradients across frames.
    const sig = stops.map(s => `${s.offset}:${s.color.r},${s.color.g},` +
      `${s.color.b},${s.color.a}`).join(";") + `@${alphaMul}`;
    return { pr, pg, pb, pa, n: N, sig };
  }
}

// ---------------- built-in stroke font (Latin only) ----------------
// Glyphs on a 4-wide, 6-tall grid (cap top y=0, baseline y=6, descenders
// to y=8). Encoding: strokes separated by |, points "x,y" space-separated.
// This is a readable approximation for neon signs / end card, not a real
// font. Anything outside this table (all Burmese included) is drawn as an
// outlined placeholder box per grapheme cluster — see header limitation.
const GLYPH_SRC = {
  A: "0,6 2,0 4,6|0.8,4 3.2,4", B: "0,0 0,6|0,0 2.6,0 3.6,1 3.6,2 2.6,3 0,3|2.6,3 3.8,4 3.8,5 2.6,6 0,6",
  C: "4,1.2 2.8,0 1.2,0 0,1.4 0,4.6 1.2,6 2.8,6 4,4.8",
  D: "0,0 0,6|0,0 2.2,0 4,1.8 4,4.2 2.2,6 0,6",
  E: "4,0 0,0 0,6 4,6|0,3 3,3", F: "4,0 0,0 0,6|0,3 3,3",
  G: "4,1.2 2.8,0 1.2,0 0,1.4 0,4.6 1.2,6 3,6 4,5 4,3.4 2.6,3.4",
  H: "0,0 0,6|4,0 4,6|0,3 4,3", I: "2,0 2,6|0.8,0 3.2,0|0.8,6 3.2,6",
  J: "4,0 4,4.8 3,6 1,6 0,4.8", K: "0,0 0,6|4,0 0.4,3.2|1.2,2.6 4,6",
  L: "0,0 0,6 4,6", M: "0,6 0,0 2,3 4,0 4,6", N: "0,6 0,0 4,6 4,0",
  O: "1.2,0 2.8,0 4,1.4 4,4.6 2.8,6 1.2,6 0,4.6 0,1.4 1.2,0",
  P: "0,6 0,0 2.8,0 4,1.2 4,2.6 2.8,3.6 0,3.6",
  Q: "1.2,0 2.8,0 4,1.4 4,4.6 2.8,6 1.2,6 0,4.6 0,1.4 1.2,0|2.6,4.2 4.2,6.2",
  R: "0,6 0,0 2.8,0 4,1.2 4,2.6 2.8,3.6 0,3.6|2.2,3.6 4,6",
  S: "4,1 2.8,0 1.2,0 0,1.2 0,2.4 1.2,3.2 2.8,3.6 4,4.4 4,5.4 2.8,6 1.2,6 0,5",
  T: "0,0 4,0|2,0 2,6", U: "0,0 0,4.6 1.2,6 2.8,6 4,4.6 4,0",
  V: "0,0 2,6 4,0", W: "0,0 1,6 2,2.6 3,6 4,0",
  X: "0,0 4,6|4,0 0,6", Y: "0,0 2,2.8 4,0|2,2.8 2,6",
  Z: "0,0 4,0 0,6 4,6",
  "0": "1,0 3,0 4,1.4 4,4.6 3,6 1,6 0,4.6 0,1.4 1,0",
  "1": "1,1.2 2.4,0 2.4,6|1,6 3.6,6",
  "2": "0,1.2 1.2,0 2.8,0 4,1.2 4,2.6 0,6 4,6",
  "3": "0,1 1.4,0 2.8,0 3.8,1.2 2.8,2.8 1.4,3|2.8,2.8 3.9,4 3.9,5.2 2.8,6 1.2,6 0,5",
  "4": "2.8,6 2.8,0 0,4.4 4.2,4.4",
  "5": "4,0 0.4,0 0.2,2.8 2.6,2.6 4,3.6 4,5 2.8,6 1,6 0,4.8",
  "6": "3.8,1 2.4,0 1,1 0,3 0,4.8 1.2,6 2.8,6 4,4.8 4,3.8 2.8,2.8 0.4,3.4",
  "7": "0,0 4,0 1.8,6",
  "8": "1.2,0 2.8,0 3.6,1 3.6,2 2.8,3 1.2,3 0.4,2 0.4,1 1.2,0|1.2,3 2.8,3 4,4.2 4,5.2 2.8,6 1.2,6 0,5.2 0,4.2 1.2,3",
  "9": "0.2,5 1.6,6 3,5 4,3 4,1.2 2.8,0 1.2,0 0,1.2 0,2.2 1.2,3.2 3.6,2.6",
  a: "3.6,2.6 2.4,2 0.8,2.6 0.2,4 0.8,5.6 2.2,6 3.6,5.4|3.6,2 3.6,6",
  b: "0.4,0 0.4,6|0.4,3 1.8,2 3.2,2.6 3.8,4 3.2,5.6 1.8,6 0.4,5.6",
  c: "3.8,2.8 2.6,2 1.2,2.4 0.2,3.6 0.2,4.8 1.2,6 2.6,6 3.8,5.4",
  d: "3.6,0 3.6,6|3.6,3 2.2,2 0.8,2.6 0.2,4 0.8,5.6 2.2,6 3.6,5.6",
  e: "0.2,4 3.8,4 3.6,3 2.4,2 1,2.4 0.2,3.8 0.2,5 1.2,6 2.8,6 3.8,5.2",
  f: "3.6,0.6 2.6,0 1.6,0.8 1.6,6|0.4,2.6 3,2.6",
  g: "3.6,2.6 2.4,2 0.8,2.6 0.2,4 0.8,5.6 2.2,6 3.6,5.4|3.6,2 3.6,6.8 2.8,8 1,8 0.2,7.2",
  h: "0.4,0 0.4,6|0.4,3.2 1.8,2 3.2,2.4 3.6,3.6 3.6,6",
  i: "2,2 2,6|2,0.3 2,0.45", j: "3,2 3,6.8 2.2,8 0.8,8 0.2,7.2|3,0.3 3,0.45",
  k: "0.4,0 0.4,6|3.6,2 0.8,4.2|1.6,3.6 3.8,6", l: "2,0 2,6",
  m: "0.2,6 0.2,2|0.2,3.2 1.2,2 2,2.6 2,6|2,3.2 3,2 3.9,2.6 3.9,6",
  n: "0.4,6 0.4,2|0.4,3.2 1.8,2 3.2,2.4 3.6,3.6 3.6,6",
  o: "1.2,2 2.8,2 3.8,3 3.8,5 2.8,6 1.2,6 0.2,5 0.2,3 1.2,2",
  p: "0.4,8 0.4,2|0.4,3 1.8,2 3.2,2.6 3.8,4 3.2,5.6 1.8,6 0.4,5.6",
  q: "3.6,8 3.6,2|3.6,3 2.2,2 0.8,2.6 0.2,4 0.8,5.6 2.2,6 3.6,5.6",
  r: "0.4,6 0.4,2|0.4,3.2 1.8,2 3.4,2.2",
  s: "3.6,2.8 2.4,2 1,2.4 0.4,3.4 1.2,4.2 2.8,4.6 3.6,5.2 2.6,6 1,6 0.2,5.4",
  t: "2,0.8 2,5.2 2.8,6 3.8,5.8|0.6,2.6 3.4,2.6",
  u: "0.4,2 0.4,5 1.4,6 2.8,5.6 3.6,4.6|3.6,2 3.6,6",
  v: "0.2,2 2,6 3.8,2", w: "0,2 0.9,6 2,3.2 3.1,6 4,2",
  x: "0.4,2 3.6,6|3.6,2 0.4,6", y: "0.2,2 2,4.6 3.8,2|2,4.6 1.2,8 0.2,8",
  z: "0.4,2 3.6,2 0.4,6 3.6,6",
  ".": "2,5.85 2,6", ",": "2.2,5.8 1.6,7.2", ";": "2,2.5 2,2.65|2.2,5.8 1.6,7.2",
  ":": "2,2.5 2,2.65|2,5.85 2,6", "!": "2,0 2,4.2|2,5.85 2,6",
  "?": "0.4,1.2 1.4,0 2.8,0 3.8,1.2 3.8,2.4 2,3.6 2,4.6|2,5.85 2,6",
  "'": "2.4,0 1.8,1.6", '"': "1.4,0 1,1.6|3,0 2.6,1.6",
  "-": "0.6,3.4 3.4,3.4", "(": "3,0 1.4,1.6 1.4,4.4 3,6",
  ")": "1,0 2.6,1.6 2.6,4.4 1,6",
  "@": "3.4,4.6 3.4,3 2.4,2.4 1.4,3 1.4,4.4 2.4,5 3.4,4.4|3.4,5.4 2,6.2 0.6,5.4 0,3.4 0.8,1.2 2.4,0.4 3.8,1.2 4.2,3 4,5",
  "/": "3.6,0 0.4,6",
  "&": "3.6,6 0.6,2.6 1,1 2.4,0.4 3.2,1.2 2.6,2.6 0.4,4.6 0.6,5.8 2,6 4,4.2",
  "+": "2,1.4 2,4.6|0.6,3 3.4,3", "=": "0.6,2.4 3.4,2.4|0.6,4 3.4,4",
  "<": "3.4,1.6 0.6,3.4 3.4,5.2", ">": "0.6,1.6 3.4,3.4 0.6,5.2",
  "%": "3.8,0 0.2,6|0.6,0.4 1.6,0.4 1.9,1.2 1.6,2 0.6,2 0.3,1.2 0.6,0.4|2.4,4 3.4,4 3.7,4.8 3.4,5.6 2.4,5.6 2.1,4.8 2.4,4",
  "#": "1.4,0 1,6|3,0 2.6,6|0.2,2.2 4,2.2|0.2,4.2 4,4.2",
  "*": "2,1 2,5|0.6,1.8 3.4,4.2|3.4,1.8 0.6,4.2",
  "_": "0.2,6.6 3.8,6.6", "|": "2,0 2,6",
  "[": "3,0 1.4,0 1.4,6 3,6", "]": "1,0 2.6,0 2.6,6 1,6",
  "{": "3,0 1.8,0.6 1.8,2.4 0.8,3 1.8,3.6 1.8,5.4 3,6",
  "}": "1,0 2.2,0.6 2.2,2.4 3.2,3 2.2,3.6 2.2,5.4 1,6",
  "$": "4,1 2.8,0 1.2,0 0,1.2 0,2.4 1.2,3.2 2.8,3.6 4,4.4 4,5.4 2.8,6 1.2,6 0,5|2,-0.4 2,6.4",
  "~": "0.2,3.6 1.2,2.6 2.4,3.8 3.8,2.8", "^": "0.8,2.6 2,1.2 3.2,2.6",
  "\\": "0.4,0 3.6,6", "`": "1.6,0 2.2,1.6",
};
const GLYPHS = new Map(Object.entries(GLYPH_SRC).map(([ch, src]) =>
  [ch, src.split("|").map(stroke =>
    stroke.split(" ").map(p => p.split(",").map(Number)))]));
const COMBINING = /\p{M}/u;
// Split text into drawable units: Latin glyph chars, spaces, and
// placeholder clusters (a base char plus its combining marks, e.g. one
// Burmese syllable). Advance widths are in glyph-grid units.
function textUnits(text) {
  const units = [];
  for (const ch of String(text)) {
    if (ch === " ") units.push({ kind: "space", adv: 3 });
    else if (GLYPHS.has(ch)) {
      const narrow = "ilIj.,:;!'|".includes(ch);
      units.push({ kind: "glyph", ch, adv: narrow ? 3 : 5,
                   shift: narrow ? -1 : 0 });
    }
    else if ((COMBINING.test(ch) || ch === "‌" || ch === "‍") &&
             units.length && units[units.length - 1].kind === "box") {
      // combining mark: part of the previous cluster, no extra advance
    } else units.push({ kind: "box", adv: 4.68 }); // ~0.78em, Burmese-wide
  }
  return units;
}
function parseFont(font) {
  const size = /([\d.]+)px/.exec(font || "");
  const weight = /^\s*(bold|[6-9]00)\b/.exec(font || "");
  return { size: size ? +size[1] : 10, bold: !!weight };
}

// ---------------- pure-JS software rasterizer ----------------
// Implements the Canvas2D subset script.js uses. Path points are flattened
// to device space when added (canvas semantics). Fill is nonzero-winding
// scanline at pixel centers, no antialiasing. Deterministic: no Date, no
// Math.random anywhere in drawing.
const IS_LE = new Uint8Array(new Uint32Array([0x01020304]).buffer)[0] === 4;
function matMul(m, n) { // m after n
  return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1],
          m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
          m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
}
class SoftwareContext {
  constructor(width, height, opts = {}) {
    this.suppressPlaceholder = !!opts.suppressPlaceholder;
    // Exact gradient run cache: key -> Map(row -> [[x0, x1, lutIndex]]).
    // Static full-screen gradients (vignette, moon) repeat every frame;
    // runs reproduce the identical per-pixel LUT indices, so output is
    // pixel-identical to the uncached path (verified against baselines).
    this.gradientRuns = new Map();
    // Only gradients whose key also appeared last frame get cached;
    // moving/alpha-varying gradients keep the per-pixel path and never
    // allocate run arrays. The render loop calls beginFrame().
    this.gradientPrevKeys = new Set();
    this.gradientCurKeys = new Set();
    this.canvas = { width, height };
    this.width = width; this.height = height;
    this.fb = new Uint8ClampedArray(width * height * 4);
    this.fb32 = new Uint32Array(this.fb.buffer);
    this.state = { matrix: [1, 0, 0, 1, 0, 0], fillStyle: "#000000",
      strokeStyle: "#000000", lineWidth: 1, lineCap: "butt",
      lineJoin: "miter", globalAlpha: 1, font: "10px sans-serif",
      textAlign: "start", shadowColor: "rgba(0,0,0,0)", shadowBlur: 0 };
    this.stack = []; this.path = []; this.currentSub = null; this.current = null;
  }
  // style accessors delegate to state so save/restore works like canvas
  get fillStyle() { return this.state.fillStyle; }
  set fillStyle(v) { this.state.fillStyle = v; }
  get strokeStyle() { return this.state.strokeStyle; }
  set strokeStyle(v) { this.state.strokeStyle = v; }
  get lineWidth() { return this.state.lineWidth; }
  set lineWidth(v) { this.state.lineWidth = v; }
  get lineCap() { return this.state.lineCap; }
  set lineCap(v) { this.state.lineCap = v; }
  get lineJoin() { return this.state.lineJoin; }
  set lineJoin(v) { this.state.lineJoin = v; }
  get globalAlpha() { return this.state.globalAlpha; }
  set globalAlpha(v) { this.state.globalAlpha = Math.max(0, Math.min(1, v)); }
  get font() { return this.state.font; }
  set font(v) { this.state.font = v; }
  get textAlign() { return this.state.textAlign; }
  set textAlign(v) { this.state.textAlign = v; }
  get shadowColor() { return this.state.shadowColor; }
  set shadowColor(v) { this.state.shadowColor = v; }
  get shadowBlur() { return this.state.shadowBlur; }
  set shadowBlur(v) { this.state.shadowBlur = v; }

  beginFrame() {
    this.gradientPrevKeys = this.gradientCurKeys;
    this.gradientCurKeys = new Set();
    for (const key of this.gradientRuns.keys())
      if (!this.gradientPrevKeys.has(key)) this.gradientRuns.delete(key);
  }
  save() { this.stack.push({ ...this.state, matrix: [...this.state.matrix] }); }
  restore() { if (this.stack.length) this.state = this.stack.pop(); }
  translate(x, y) { this.state.matrix = matMul(this.state.matrix, [1, 0, 0, 1, x, y]); }
  scale(x, y) { this.state.matrix = matMul(this.state.matrix, [x, 0, 0, y, 0, 0]); }
  rotate(a) { const c = Math.cos(a), s = Math.sin(a);
    this.state.matrix = matMul(this.state.matrix, [c, s, -s, c, 0, 0]); }
  get scaleFactor() { const m = this.state.matrix; return Math.hypot(m[0], m[1]) || 1; }
  pt(x, y) { const m = this.state.matrix;
    return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }

  createLinearGradient(x0, y0, x1, y1) {
    return new Gradient("linear", { x0, y0, x1, y1 }); }
  createRadialGradient(x0, y0, r0, x1, y1, r1) {
    return new Gradient("radial", { x0, y0, r0, x1, y1, r1 }); }

  // ---- path construction (device-space points) ----
  beginPath() { this.path = []; this.currentSub = null; this.current = null; }
  moveTo(x, y) { const p = this.pt(x, y);
    this.currentSub = { pts: [p], closed: false };
    this.path.push(this.currentSub); this.current = p; }
  lineTo(x, y) { const p = this.pt(x, y);
    if (!this.currentSub) {
      this.currentSub = { pts: this.current ? [this.current, p] : [p], closed: false };
      this.path.push(this.currentSub);
    } else this.currentSub.pts.push(p);
    this.current = p; }
  closePath() { if (this.currentSub && this.currentSub.pts.length) {
    this.currentSub.closed = true; this.current = this.currentSub.pts[0];
    this.currentSub = null; } }
  quadraticCurveTo(cpx, cpy, x, y) {
    if (!this.current) this.moveTo(cpx, cpy);
    const m = this.state.matrix;
    const inv = (p) => { // current device point back to user space
      const det = m[0] * m[3] - m[1] * m[2] || 1;
      const dx = p[0] - m[4], dy = p[1] - m[5];
      return [(m[3] * dx - m[2] * dy) / det, (-m[1] * dx + m[0] * dy) / det]; };
    const [x0, y0] = inv(this.current);
    for (let i = 1; i <= 16; i++) { const t = i / 16, u = 1 - t;
      this.lineTo(u * u * x0 + 2 * u * t * cpx + t * t * x,
                  u * u * y0 + 2 * u * t * cpy + t * t * y); } }
  _arcPoints(cx, cy, rx, ry, rot, start, end, ccw) {
    let sweep = end - start;
    if (ccw) { while (sweep > 0) sweep -= Math.PI * 2;
      if (sweep < -Math.PI * 2) sweep = -Math.PI * 2; }
    else { while (sweep < 0) sweep += Math.PI * 2;
      if (sweep > Math.PI * 2) sweep = Math.PI * 2; }
    const arcLen = Math.abs(sweep) * Math.max(rx, ry) * this.scaleFactor;
    const seg = Math.max(8, Math.min(160, Math.ceil(arcLen / 7)));
    const cosR = Math.cos(rot), sinR = Math.sin(rot), pts = [];
    for (let i = 0; i <= seg; i++) { const a = start + sweep * i / seg;
      const ex = Math.cos(a) * rx, ey = Math.sin(a) * ry;
      pts.push(this.pt(cx + ex * cosR - ey * sinR, cy + ex * sinR + ey * cosR)); }
    return { pts, full: Math.abs(Math.abs(sweep) - Math.PI * 2) < 1e-9 };
  }
  _addArc(cx, cy, rx, ry, rot, start, end, ccw) {
    const { pts, full } = this._arcPoints(cx, cy, rx, ry, rot, start, end, ccw);
    if (this.currentSub && this.currentSub.pts.length) {
      const last = this.currentSub.pts[this.currentSub.pts.length - 1];
      if (Math.hypot(last[0] - pts[0][0], last[1] - pts[0][1]) > 1e-6)
        this.currentSub.pts.push(pts[0]);
      this.currentSub.pts.push(...pts.slice(1));
    } else {
      this.currentSub = { pts, closed: false }; this.path.push(this.currentSub);
    }
    if (full) this.currentSub.closed = true;
    this.current = pts[pts.length - 1];
  }
  arc(x, y, r, start, end, ccw = false) { this._addArc(x, y, r, r, 0, start, end, ccw); }
  ellipse(x, y, rx, ry, rot, start, end, ccw = false) {
    this._addArc(x, y, rx, ry, rot, start, end, ccw); }
  rect(x, y, w, h) {
    const pts = [this.pt(x, y), this.pt(x + w, y), this.pt(x + w, y + h), this.pt(x, y + h)];
    this.currentSub = { pts, closed: true }; this.path.push(this.currentSub);
    this.current = pts[0]; }
  roundRect(x, y, w, h, r = 0) {
    if (w < 0) { x += w; w = -w; } if (h < 0) { y += h; h = -h; }
    let rad = Array.isArray(r) ? r[0] : r;
    rad = Math.max(0, Math.min(rad, w / 2, h / 2));
    const user = [[x + rad, y], [x + w - rad, y]];
    const corner = (cx, cy, a0) => { for (let i = 1; i <= 5; i++) {
      const a = a0 + (Math.PI / 2) * i / 5;
      user.push([cx + Math.cos(a) * rad, cy + Math.sin(a) * rad]); } };
    corner(x + w - rad, y + rad, -Math.PI / 2);
    user.push([x + w, y + h - rad]); corner(x + w - rad, y + h - rad, 0);
    user.push([x + rad, y + h]); corner(x + rad, y + h - rad, Math.PI / 2);
    user.push([x, y + rad]); corner(x + rad, y + rad, Math.PI);
    const pts = user.map(([px, py]) => this.pt(px, py));
    this.currentSub = { pts, closed: true }; this.path.push(this.currentSub);
    this.current = pts[0];
  }

  // ---- painting ----
  makePainter(style, alphaMul) {
    if (style instanceof Gradient) {
      const lut = style.lut(alphaMul), c = style.coords;
      if (style.kind === "linear") {
        const [x0, y0] = this.pt(c.x0, c.y0), [x1, y1] = this.pt(c.x1, c.y1);
        const dx = x1 - x0, dy = y1 - y0, len2 = dx * dx + dy * dy;
        if (len2 === 0) return { kind: "solid", pr: 0, pg: 0, pb: 0, a: 0 };
        return { kind: "linear", lut, x0, y0, dx, dy, invLen2: 1 / len2,
                 cacheKey: `L${x0},${y0},${dx},${dy}|${lut.sig}` };
      }
      const [cx0, cy0] = this.pt(c.x0, c.y0), [cx1, cy1] = this.pt(c.x1, c.y1);
      const sf = this.scaleFactor;
      return { kind: "radial", lut, cx0, cy0, r0: c.r0 * sf,
               cx1, cy1, r1: c.r1 * sf,
               cacheKey: `R${cx0},${cy0},${c.r0 * sf},${cx1},${cy1},` +
                 `${c.r1 * sf}|${lut.sig}` };
    }
    const col = parseColor(style), a = col.a * alphaMul;
    return { kind: "solid", pr: col.r * a, pg: col.g * a, pb: col.b * a, a };
  }
  // Premultiplied src-over blend, inlined in paintSpan loops below
  // (this is the hot path: millions of pixels per frame). Fast path is
  // an opaque destination, which is nearly every pixel once sky fills.
  paintSpan(painter, y, x0, x1) {
    if (y < 0 || y >= this.height) return;
    x0 = Math.max(0, x0); x1 = Math.min(this.width - 1, x1);
    if (x1 < x0) return;
    const row = y * this.width;
    if (painter.kind === "clear") { this.fb32.fill(0, row + x0, row + x1 + 1); return; }
    if (painter.kind === "solid") {
      if (painter.a <= 0) return;
      if (painter.a >= 0.9995 && IS_LE) {
        const packed = (255 << 24) | (Math.round(painter.pb) << 16) |
          (Math.round(painter.pg) << 8) | Math.round(painter.pr);
        this.fb32.fill(packed >>> 0, row + x0, row + x1 + 1); return;
      }
      const fb = this.fb, inv = 1 - painter.a;
      for (let x = x0; x <= x1; x++) {
        const idx = (row + x) * 4, da = fb[idx + 3];
        if (da === 255) {
          fb[idx] = painter.pr + fb[idx] * inv;
          fb[idx + 1] = painter.pg + fb[idx + 1] * inv;
          fb[idx + 2] = painter.pb + fb[idx + 2] * inv;
        } else this.blendSlow(idx, painter.pr, painter.pg, painter.pb, painter.a);
      }
      return;
    }
    const { lut } = painter, fb = this.fb;
    // Exact fast paths: identical LUT indices to the per-pixel loops
    // below, painted as solid runs. Vertical gradients are constant
    // across a row; horizontal gradients repeat down every row of one
    // fill; wide static gradients (vignette, moon) repeat every frame
    // and are cached by geometry+stops+alpha in this.gradientRuns.
    const paintRuns = (runs) => {
      for (const [rx0, rx1, li] of runs) {
        const pa = lut.pa[li];
        if (!pa) continue;
        if (pa === 255 && IS_LE) {
          const packed = (255 << 24) | (lut.pb[li] << 16) |
            (lut.pg[li] << 8) | lut.pr[li];
          this.fb32.fill(packed >>> 0, row + rx0, row + rx1 + 1);
          continue;
        }
        const inv = 1 - pa / 255, pr = lut.pr[li], pg = lut.pg[li],
              pb = lut.pb[li];
        for (let x = rx0; x <= rx1; x++) {
          const idx = (row + x) * 4;
          if (fb[idx + 3] === 255) {
            fb[idx] = pr + fb[idx] * inv;
            fb[idx + 1] = pg + fb[idx + 1] * inv;
            fb[idx + 2] = pb + fb[idx + 2] * inv;
          } else this.blendSlow(idx, pr, pg, pb, pa / 255);
        }
      }
    };
    const liOf = (t) => t <= 0 ? 0 : t >= 1 ? lut.n - 1 : (t * (lut.n - 1)) | 0;
    if (painter.kind === "linear" && painter.dx === 0) {
      const t = (y + 0.5 - painter.y0) * painter.dy * painter.invLen2;
      paintRuns([[x0, x1, liOf(t)]]);
      return;
    }
    const computeRuns = () => {
      const runs = [];
      let runStart = x0, prevLi = -1;
      const push = (x, li) => {
        if (li !== prevLi) {
          if (prevLi >= 0) runs.push([runStart, x - 1, prevLi]);
          runStart = x; prevLi = li;
        }
      };
      if (painter.kind === "linear") {
        const step = painter.dx * painter.invLen2;
        let t = ((x0 + 0.5 - painter.x0) * painter.dx +
                 (y + 0.5 - painter.y0) * painter.dy) * painter.invLen2;
        for (let x = x0; x <= x1; x++, t += step) push(x, liOf(t));
      } else {
        const { cx0, cy0, r0, cx1, cy1, r1 } = painter;
        const dcx = cx1 - cx0, dcy = cy1 - cy0, dr = r1 - r0;
        const concentric = Math.abs(dcx) < 0.01 && Math.abs(dcy) < 0.01;
        for (let x = x0; x <= x1; x++) {
          const px = x + 0.5, py = y + 0.5;
          let t;
          if (concentric) {
            const dist = Math.hypot(px - cx1, py - cy1);
            t = dr === 0 ? (dist <= r1 ? 0 : 1) : (dist - r0) / dr;
          } else {
            const ex = px - cx0, ey = py - cy0;
            const A = dcx * dcx + dcy * dcy - dr * dr;
            const B = -2 * (ex * dcx + ey * dcy + r0 * dr);
            const C = ex * ex + ey * ey - r0 * r0;
            const disc = B * B - 4 * A * C;
            if (disc < 0 || A === 0) t = 1;
            else { const sq = Math.sqrt(disc);
              t = Math.max((-B + sq) / (2 * A), (-B - sq) / (2 * A)); }
          }
          push(x, liOf(t));
        }
      }
      if (prevLi >= 0) runs.push([runStart, x1, prevLi]);
      return runs;
    };
    if (painter.kind === "linear" && painter.dy === 0) {
      if (!painter._colRuns) painter._colRuns = new Map();
      const key = `${x0},${x1}`;
      let runs = painter._colRuns.get(key);
      if (!runs) { runs = computeRuns(); painter._colRuns.set(key, runs); }
      paintRuns(runs);
      return;
    }
    if (x1 - x0 >= 255 && painter.cacheKey) {
      this.gradientCurKeys.add(painter.cacheKey);
      if (!this.gradientPrevKeys.has(painter.cacheKey)) {
        // first frame with this geometry: per-pixel path below
      } else {
      let byRow = this.gradientRuns.get(painter.cacheKey);
      if (!byRow) {
        if (this.gradientRuns.size >= 96) this.gradientRuns.clear();
        byRow = new Map();
        this.gradientRuns.set(painter.cacheKey, byRow);
      }
      const key = `${y}:${x0}:${x1}`;
      let runs = byRow.get(key);
      if (!runs) { runs = computeRuns(); byRow.set(key, runs); }
      paintRuns(runs);
      return;
      }
    }
    if (painter.kind === "linear") {
      const step = painter.dx * painter.invLen2;
      let t = ((x0 + 0.5 - painter.x0) * painter.dx +
               (y + 0.5 - painter.y0) * painter.dy) * painter.invLen2;
      for (let x = x0; x <= x1; x++, t += step) {
        const li = t <= 0 ? 0 : t >= 1 ? lut.n - 1 : (t * (lut.n - 1)) | 0;
        const pa = lut.pa[li];
        if (pa === 0) continue;
        const idx = (row + x) * 4;
        if (fb[idx + 3] === 255) { const inv = 1 - pa / 255;
          fb[idx] = lut.pr[li] + fb[idx] * inv;
          fb[idx + 1] = lut.pg[li] + fb[idx + 1] * inv;
          fb[idx + 2] = lut.pb[li] + fb[idx + 2] * inv;
        } else this.blendSlow(idx, lut.pr[li], lut.pg[li], lut.pb[li], pa / 255);
      }
      return;
    }
    // radial
    const { cx0, cy0, r0, cx1, cy1, r1 } = painter;
    const dcx = cx1 - cx0, dcy = cy1 - cy0, dr = r1 - r0;
    const concentric = Math.abs(dcx) < 0.01 && Math.abs(dcy) < 0.01;
    for (let x = x0; x <= x1; x++) {
      const px = x + 0.5, py = y + 0.5;
      let t;
      if (concentric) {
        const dist = Math.hypot(px - cx1, py - cy1);
        t = dr === 0 ? (dist <= r1 ? 0 : 1) : (dist - r0) / dr;
      } else {
        // solve |P - (C0 + t*dC)| = r0 + t*dr for t
        const ex = px - cx0, ey = py - cy0;
        const A = dcx * dcx + dcy * dcy - dr * dr;
        const B = -2 * (ex * dcx + ey * dcy + r0 * dr);
        const C = ex * ex + ey * ey - r0 * r0;
        const disc = B * B - 4 * A * C;
        if (disc < 0 || A === 0) t = 1;
        else { const sq = Math.sqrt(disc);
          const t1 = (-B + sq) / (2 * A), t2 = (-B - sq) / (2 * A);
          t = Math.max(t1, t2); }
      }
      const li = t <= 0 ? 0 : t >= 1 ? lut.n - 1 : (t * (lut.n - 1)) | 0;
      const pa = lut.pa[li];
      if (pa === 0) continue;
      const idx = (row + x) * 4;
      if (fb[idx + 3] === 255) { const inv = 1 - pa / 255;
        fb[idx] = lut.pr[li] + fb[idx] * inv;
        fb[idx + 1] = lut.pg[li] + fb[idx + 1] * inv;
        fb[idx + 2] = lut.pb[li] + fb[idx + 2] * inv;
      } else this.blendSlow(idx, lut.pr[li], lut.pg[li], lut.pb[li], pa / 255);
    }
  }
  blendSlow(idx, pr, pg, pb, pa) { // translucent destination (rare)
    if (pa <= 0) return;
    const fb = this.fb, dA = fb[idx + 3] / 255, outA = pa + dA * (1 - pa);
    if (outA <= 0) { fb[idx + 3] = 0; return; }
    const k = dA * (1 - pa);
    fb[idx] = (pr + fb[idx] * k) / outA;
    fb[idx + 1] = (pg + fb[idx + 1] * k) / outA;
    fb[idx + 2] = (pb + fb[idx + 2] * k) / outA;
    fb[idx + 3] = outA * 255;
  }
  fillPolygons(polys, painter) {
    // nonzero-winding scanline fill with an active edge table
    const edges = [];
    let minY = Infinity, maxY = -Infinity;
    for (const pts of polys) {
      if (pts.length < 2) continue;
      for (let i = 0; i < pts.length; i++) {
        const [x1, y1] = pts[i], [x2, y2] = pts[(i + 1) % pts.length];
        if (y1 === y2) continue;
        const ymin = Math.min(y1, y2), ymax = Math.max(y1, y2);
        if (ymax <= 0 || ymin >= this.height) continue;
        edges.push({ x1, y1, dxdy: (x2 - x1) / (y2 - y1),
                     dir: y2 > y1 ? 1 : -1, ymin, ymax });
        if (ymin < minY) minY = ymin; if (ymax > maxY) maxY = ymax;
      }
    }
    if (!edges.length) return;
    const yStart = Math.max(0, Math.ceil(minY - 0.5));
    const yEnd = Math.min(this.height - 1, Math.ceil(maxY - 0.5) - 1);
    const buckets = new Map();
    for (const e of edges) {
      const y = Math.max(yStart, Math.ceil(e.ymin - 0.5));
      if (!buckets.has(y)) buckets.set(y, []);
      buckets.get(y).push(e);
    }
    let active = [];
    for (let y = yStart; y <= yEnd; y++) {
      const yc = y + 0.5;
      if (buckets.has(y)) active.push(...buckets.get(y));
      active = active.filter(e => yc < e.ymax);
      if (!active.length) continue;
      const hits = active.map(e => [e.x1 + (yc - e.y1) * e.dxdy, e.dir])
                         .sort((a, b) => a[0] - b[0]);
      let wind = 0;
      for (let i = 0; i < hits.length - 1; i++) {
        wind += hits[i][1];
        if (wind !== 0) {
          const px0 = Math.ceil(hits[i][0] - 0.5);
          const px1 = Math.ceil(hits[i + 1][0] - 0.5) - 1;
          if (px1 >= px0) this.paintSpan(painter, y, px0, px1);
        }
      }
    }
  }

  // Stroke outline polygons for one subpath (device space). Closed
  // subpaths become an outer+inner ring pair with opposite winding so
  // the nonzero fill leaves the middle empty.
  strokeOutline(sub, width, cap) {
    const half = width / 2;
    let pts = [];
    for (const p of sub.pts)
      if (!pts.length || Math.hypot(p[0] - pts[pts.length - 1][0],
                                    p[1] - pts[pts.length - 1][1]) > 1e-6)
        pts.push(p);
    if (sub.closed && pts.length > 1 &&
        Math.hypot(pts[0][0] - pts[pts.length - 1][0],
                   pts[0][1] - pts[pts.length - 1][1]) <= 1e-6)
      pts.pop();
    if (!pts.length) return [];
    if (pts.length === 1) {
      if (cap === "butt") return [];
      const disc = [];
      for (let i = 0; i < 12; i++) { const a = i / 12 * Math.PI * 2;
        disc.push([pts[0][0] + Math.cos(a) * half, pts[0][1] + Math.sin(a) * half]); }
      return [disc];
    }
    if (!sub.closed && cap === "square") {
      const ext = (p, q) => { const d = Math.hypot(p[0] - q[0], p[1] - q[1]) || 1;
        return [p[0] + (p[0] - q[0]) / d * half, p[1] + (p[1] - q[1]) / d * half]; };
      pts = [ext(pts[0], pts[1]), ...pts, ext(pts[pts.length - 1], pts[pts.length - 2])];
    }
    const n = pts.length, segCount = sub.closed ? n : n - 1;
    const normals = [], dirs = [];
    for (let i = 0; i < segCount; i++) {
      const p = pts[i], q = pts[(i + 1) % n];
      const dx = q[0] - p[0], dy = q[1] - p[1], len = Math.hypot(dx, dy) || 1;
      dirs.push([dx / len, dy / len]); normals.push([-dy / len, dx / len]);
    }
    // offset chain on one side (+1 = left of travel, -1 = right)
    const chain = (side) => {
      const out = [];
      const count = sub.closed ? n : n;
      for (let i = 0; i < count; i++) {
        const p = pts[i];
        if (!sub.closed && (i === 0 || i === n - 1)) {
          const nrm = normals[i === 0 ? 0 : segCount - 1];
          out.push([p[0] + side * nrm[0] * half, p[1] + side * nrm[1] * half]);
          continue;
        }
        const iPrev = sub.closed ? (i - 1 + segCount) % segCount : i - 1;
        const n1 = normals[iPrev], n2 = normals[i % segCount];
        const d1 = dirs[iPrev], d2 = dirs[i % segCount];
        const cross = d1[0] * d2[1] - d1[1] * d2[0];
        const outer = (side > 0) === (cross < 0);
        if (outer && Math.abs(cross) > 1e-9) {
          // round join: arc fan around the vertex
          let a1 = Math.atan2(side * n1[1], side * n1[0]);
          let a2 = Math.atan2(side * n2[1], side * n2[0]);
          let sweep = a2 - a1;
          while (sweep > Math.PI) sweep -= Math.PI * 2;
          while (sweep < -Math.PI) sweep += Math.PI * 2;
          const seg = Math.max(2, Math.ceil(Math.abs(sweep) / 0.35));
          for (let k = 0; k <= seg; k++) { const a = a1 + sweep * k / seg;
            out.push([p[0] + Math.cos(a) * half, p[1] + Math.sin(a) * half]); }
        } else {
          let ax = n1[0] + n2[0], ay = n1[1] + n2[1];
          const alen = Math.hypot(ax, ay);
          if (alen < 1e-9) { ax = n1[0]; ay = n1[1]; }
          else { ax /= alen; ay /= alen; }
          const cosHalf = Math.max(0.35, ax * n1[0] + ay * n1[1]);
          const miter = Math.min(half / cosHalf, half * 3);
          out.push([p[0] + side * ax * miter, p[1] + side * ay * miter]);
        }
      }
      return out;
    };
    const left = chain(1), right = chain(-1);
    if (sub.closed) {
      const area = (poly) => { let s = 0;
        for (let i = 0; i < poly.length; i++) { const p = poly[i], q = poly[(i + 1) % poly.length];
          s += p[0] * q[1] - q[0] * p[1]; } return s / 2; };
      // opposite winding so the ring interior cancels to zero
      if (Math.sign(area(left)) === Math.sign(area(right)))
        (Math.abs(area(left)) < Math.abs(area(right)) ? left : right).reverse();
      return [left, right];
    }
    const capFan = (center, fromPt, outward) => {
      if (cap !== "round") return [];
      const a1 = Math.atan2(fromPt[1] - center[1], fromPt[0] - center[0]);
      let sweep = Math.PI;
      const mid = a1 + sweep / 2;
      if (Math.cos(mid) * outward[0] + Math.sin(mid) * outward[1] < 0) sweep = -Math.PI;
      const fan = [];
      for (let k = 1; k < 8; k++) { const a = a1 + sweep * k / 8;
        fan.push([center[0] + Math.cos(a) * half, center[1] + Math.sin(a) * half]); }
      return fan;
    };
    const dFirst = dirs[0], dLast = dirs[segCount - 1];
    return [[...left,
      ...capFan(pts[n - 1], left[left.length - 1], dLast),
      ...right.reverse(),
      ...capFan(pts[0], right[right.length - 1], [-dFirst[0], -dFirst[1]])]];
  }
  shadowPainter(alphaScale) {
    const col = parseColor(this.state.shadowColor);
    if (this.state.shadowBlur <= 0 || col.a <= 0) return null;
    const a = col.a * this.state.globalAlpha * alphaScale;
    return { kind: "solid", pr: col.r * a, pg: col.g * a, pb: col.b * a, a };
  }
  fill() {
    const polys = this.path.filter(s => s.pts.length >= 2).map(s => s.pts);
    const shadow = this.shadowPainter(0.28);
    if (shadow) { // approximated glow: offset copies, no real blur
      const r = this.state.shadowBlur * this.scaleFactor * 0.45;
      for (let i = 0; i < 8; i++) { const a = i / 8 * Math.PI * 2;
        const dx = Math.cos(a) * r, dy = Math.sin(a) * r;
        this.fillPolygons(polys.map(poly => poly.map(([x, y]) => [x + dx, y + dy])), shadow); }
    }
    this.fillPolygons(polys, this.makePainter(this.state.fillStyle, this.state.globalAlpha));
  }
  stroke() {
    const width = Math.max(0.5, this.state.lineWidth * this.scaleFactor);
    const shadow = this.shadowPainter(0.35);
    if (shadow) {
      const w = width + this.state.shadowBlur * this.scaleFactor * 0.8;
      this.fillPolygons(this.path.flatMap(s => this.strokeOutline(s, w, this.state.lineCap)), shadow);
    }
    this.fillPolygons(
      this.path.flatMap(s => this.strokeOutline(s, width, this.state.lineCap)),
      this.makePainter(this.state.strokeStyle, this.state.globalAlpha));
  }
  fillRect(x, y, w, h) {
    const painter = this.makePainter(this.state.fillStyle, this.state.globalAlpha);
    const m = this.state.matrix;
    if (m[1] === 0 && m[2] === 0) { // axis-aligned fast path
      const [ax, ay] = this.pt(x, y), [bx, by] = this.pt(x + w, y + h);
      const px0 = Math.ceil(Math.min(ax, bx) - 0.5), px1 = Math.ceil(Math.max(ax, bx) - 0.5) - 1;
      const py0 = Math.ceil(Math.min(ay, by) - 0.5), py1 = Math.ceil(Math.max(ay, by) - 0.5) - 1;
      for (let py = Math.max(0, py0); py <= Math.min(this.height - 1, py1); py++)
        this.paintSpan(painter, py, px0, px1);
    } else {
      this.fillPolygons([[this.pt(x, y), this.pt(x + w, y),
                          this.pt(x + w, y + h), this.pt(x, y + h)]], painter);
    }
  }
  clearRect(x, y, w, h) {
    const [ax, ay] = this.pt(x, y), [bx, by] = this.pt(x + w, y + h);
    const px0 = Math.ceil(Math.min(ax, bx) - 0.5), px1 = Math.ceil(Math.max(ax, bx) - 0.5) - 1;
    const py0 = Math.ceil(Math.min(ay, by) - 0.5), py1 = Math.ceil(Math.max(ay, by) - 0.5) - 1;
    for (let py = Math.max(0, py0); py <= Math.min(this.height - 1, py1); py++)
      this.paintSpan({ kind: "clear" }, py, px0, px1);
  }
  strokeRect(x, y, w, h) {
    const saved = this.path;
    this.path = [{ pts: [this.pt(x, y), this.pt(x + w, y),
                         this.pt(x + w, y + h), this.pt(x, y + h)], closed: true }];
    this.stroke(); this.path = saved;
  }
  // ---- text (stroke font + placeholder boxes, see header) ----
  measureText(text) {
    const { size } = parseFont(this.state.font), unit = size / 6;
    const units = textUnits(text);
    if (!units.length) return { width: 0 };
    const adv = units.reduce((s, u) => s + u.adv, 0);
    return { width: Math.max(0, (adv - 1) * unit) };
  }
  _textSubpaths(text, x, y) {
    const { size } = parseFont(this.state.font), unit = size / 6;
    const units = textUnits(text);
    const width = units.length
      ? Math.max(0, (units.reduce((s, u) => s + u.adv, 0) - 1) * unit) : 0;
    let cursor = this.state.textAlign === "center" ? x - width / 2
      : (this.state.textAlign === "right" || this.state.textAlign === "end")
        ? x - width : x;
    const subs = [];
    for (const u of units) {
      if (u.kind === "glyph") {
        for (const stroke of GLYPHS.get(u.ch))
          subs.push({ pts: stroke.map(([gx, gy]) =>
            this.pt(cursor + (gx + (u.shift || 0)) * unit,
                    y + (gy - 6) * unit)), closed: false });
      } else if (u.kind === "box" && !this.suppressPlaceholder) {
        const bw = u.adv * unit * 0.88, bx = cursor + u.adv * unit * 0.06;
        const by = y - size * 0.68, bh = size * 0.85, r = size * 0.1;
        const user = [[bx + r, by], [bx + bw - r, by], [bx + bw, by + r],
          [bx + bw, by + bh - r], [bx + bw - r, by + bh], [bx + r, by + bh],
          [bx, by + bh - r], [bx, by + r]];
        subs.push({ pts: user.map(([px, py]) => this.pt(px, py)), closed: true });
      }
      cursor += u.adv * unit;
    }
    return subs;
  }
  _drawText(text, x, y, style) {
    const { size, bold } = parseFont(this.state.font), unit = size / 6;
    const subs = this._textSubpaths(text, x, y);
    if (!subs.length) return;
    const width = Math.max(1, unit * (bold ? 0.78 : 0.55) * this.scaleFactor);
    const shadow = this.shadowPainter(0.4);
    if (shadow) {
      const w = width + this.state.shadowBlur * this.scaleFactor * 0.8;
      this.fillPolygons(subs.flatMap(s => this.strokeOutline(s, w, "round")), shadow);
    }
    this.fillPolygons(subs.flatMap(s => this.strokeOutline(s, width, "round")),
      this.makePainter(style, this.state.globalAlpha));
  }
  fillText(text, x, y) { this._drawText(text, x, y, this.state.fillStyle); }
  strokeText(text, x, y) { this._drawText(text, x, y, this.state.strokeStyle); }
}

// ---------------- renderer main ----------------
async function makeBackend(opts) {
  if (!opts.software) {
    try {
      const mod = await import("canvas");
      const createCanvas = mod.createCanvas || mod.default?.createCanvas;
      if (createCanvas) {
        const canvas = createCanvas(opts.width, opts.height);
        const ctx = canvas.getContext("2d");
        return { name: "node-canvas", ctx,
          frame: () => Buffer.from(
            ctx.getImageData(0, 0, opts.width, opts.height).data) };
      }
    } catch { /* canvas package absent: fall through to software */ }
  }
  const ctx = new SoftwareContext(opts.width, opts.height,
    { suppressPlaceholder: opts.suppressPlaceholder });
  return { name: opts.suppressPlaceholder
             ? "software (pure JS, placeholder text suppressed)"
             : "software (pure JS)", ctx,
           frame: () => Buffer.from(ctx.fb) }; // copy: pipe may hold it
}
function probe(file) {
  const r = spawnSync("ffprobe", ["-v", "error", "-show_entries",
    "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,duration",
    "-show_entries", "format=duration", "-of", "json", file],
    { encoding: "utf8" });
  if (r.error) return { error: `ffprobe unavailable: ${r.error.message}` };
  if (r.status !== 0) return { error: `ffprobe failed: ${(r.stderr || "").trim()}` };
  try { return { data: JSON.parse(r.stdout) }; }
  catch { return { error: "ffprobe returned unparseable output" }; }
}
function validate(file, opts, frames) {
  const { data, error } = probe(file);
  if (error) return { ok: false, fatal: false, problems: [error], info: null };
  const problems = [];
  const v = (data.streams || []).find(s => s.codec_type === "video");
  const a = (data.streams || []).find(s => s.codec_type === "audio");
  if (!v) problems.push("no video stream");
  else {
    if (v.codec_name !== "h264") problems.push(`video codec is ${v.codec_name}, expected h264`);
    if (v.width !== opts.width || v.height !== opts.height)
      problems.push(`size is ${v.width}x${v.height}, expected ${opts.width}x${opts.height}`);
    const [num, den] = String(v.r_frame_rate || "0/1").split("/").map(Number);
    const fps = den ? num / den : 0;
    if (Math.abs(fps - opts.fps) > 0.01)
      problems.push(`frame rate is ${fps}, expected ${opts.fps}`);
    if (v.nb_frames !== undefined && Math.abs(Number(v.nb_frames) - frames) > 1)
      problems.push(`frame count is ${v.nb_frames}, expected ${frames}`);
  }
  if (opts.audio && !a) problems.push("audio requested but no audio stream");
  const dur = Number(data.format?.duration);
  const expected = frames / opts.fps;
  const tol = Math.max(0.2, 2 / opts.fps);
  if (Number.isFinite(dur) && Math.abs(dur - expected) > tol)
    problems.push(`duration is ${dur.toFixed(3)}s, expected ~${expected.toFixed(3)}s`);
  // Video-stream duration checked independently of the container: a
  // container duration can look right (e.g. padded by audio) while the
  // video stream itself is short.
  const streamDur = Number(v?.duration);
  if (v && !Number.isFinite(streamDur))
    problems.push("video stream duration missing from probe");
  else if (v && Math.abs(streamDur - expected) > tol)
    problems.push(`video stream duration is ${streamDur.toFixed(3)}s, ` +
      `expected ~${expected.toFixed(3)}s`);
  return { ok: problems.length === 0, fatal: problems.length > 0, problems,
           info: { codec: v?.codec_name, width: v?.width, height: v?.height,
                   fps: v?.r_frame_rate, nbFrames: v?.nb_frames,
                   durationSec: Number.isFinite(dur) ? +dur.toFixed(3) : null,
                   streamDurationSec: Number.isFinite(streamDur)
                     ? +streamDur.toFixed(3) : null,
                   audio: a ? a.codec_name : null } };
}
async function main() {
  let opts;
  try { opts = parseArgs(process.argv.slice(2)); }
  catch (e) { console.error(`error: ${e.message}\n\n${USAGE}`); process.exit(2); }
  if (opts.help) { console.log(USAGE); return; }
  const ff = opts.rawStdout ? {} :
    spawnSync("ffmpeg", ["-version"], { encoding: "utf8" });
  if (ff.error) {
    console.error("error: ffmpeg not found on PATH; install ffmpeg to render.");
    process.exit(1);
  }
  const frames = Math.max(1, Math.round(opts.duration * opts.fps));
  const backend = await makeBackend(opts);
  console.error(`render: ${frames} frames, ${opts.width}x${opts.height} @ ${opts.fps}fps, ` +
    `t=${opts.start}s..${(opts.start + frames / opts.fps).toFixed(2)}s, backend=${backend.name}`);
  if (backend.name.startsWith("software"))
    console.error("note: software backend draws Burmese captions as placeholder " +
      "boxes (no font rasterizer). See header of render.mjs.");
  if (opts.publishable && backend.name.startsWith("software")) {
    console.error("error: --publishable refused: the software backend cannot " +
      "draw Burmese glyphs (placeholder boxes" +
      (opts.suppressPlaceholder ? ", here suppressed with no compositor" : "") +
      "). Use render_burmese.py for a publishable master, or install " +
      "the `canvas` package for real Canvas2D text.");
    process.exit(1);
  }
  if (opts.rawStdout) {
    const t0 = Date.now();
    for (let i = 0; i < frames; i++) {
      backend.ctx.beginFrame?.();
      backend.ctx.save();
      backend.ctx.scale(opts.width / SRC_W, opts.height / SRC_H);
      drawFrame(opts.start + i / opts.fps, backend.ctx);
      backend.ctx.restore();
      if (!process.stdout.write(backend.frame()))
        await new Promise(res => process.stdout.once("drain", res));
    }
    console.error(JSON.stringify({ rawStdout: true, backend: backend.name,
      frames, fps: opts.fps, width: opts.width, height: opts.height,
      startSec: opts.start,
      elapsedSec: +((Date.now() - t0) / 1000).toFixed(2) }));
    return;
  }
  const args = ["-y", "-nostats", "-loglevel", "error",
    "-f", "rawvideo", "-pix_fmt", "rgba",
    "-s", `${opts.width}x${opts.height}`, "-r", String(opts.fps), "-i", "pipe:0"];
  if (opts.audio) args.push("-i", opts.audio);
  args.push("-map", "0:v");
  if (opts.audio) args.push("-map", "1:a");
  args.push("-c:v", "libx264", "-preset", opts.preset, "-crf", String(opts.crf),
    "-pix_fmt", "yuv420p", "-r", String(opts.fps), "-threads", "1");
  if (opts.audio) args.push("-c:a", "aac", "-b:a", "192k", "-shortest");
  args.push("-movflags", "+faststart", opts.out);
  const proc = spawn("ffmpeg", args, { stdio: ["pipe", "ignore", "pipe"] });
  let stderrTail = "";
  proc.stderr.on("data", d => { stderrTail = (stderrTail + d).slice(-8192); });
  const exited = new Promise(res => {
    proc.on("error", e => res({ code: -1, error: e }));
    proc.on("close", code => res({ code }));
  });
  const t0 = Date.now();
  const reportEvery = Math.max(1, Math.floor(frames / 50));
  try {
    for (let i = 0; i < frames; i++) {
      const t = opts.start + i / opts.fps;
      backend.ctx.beginFrame?.();
      backend.ctx.save();
      backend.ctx.scale(opts.width / SRC_W, opts.height / SRC_H);
      drawFrame(t, backend.ctx);
      backend.ctx.restore();
      if (!proc.stdin.write(backend.frame()))
        await new Promise(res => proc.stdin.once("drain", res));
      if (i % reportEvery === 0 || i === frames - 1) {
        const elapsed = (Date.now() - t0) / 1000;
        const eta = i > 0 ? elapsed / (i + 1) * (frames - i - 1) : 0;
        process.stderr.write(`\rframe ${i + 1}/${frames} ` +
          `(${Math.round((i + 1) / frames * 100)}%) elapsed ${elapsed.toFixed(1)}s eta ${eta.toFixed(1)}s   `);
      }
    }
  } catch (e) {
    proc.stdin.destroy(); proc.kill("SIGKILL");
    console.error(`\nerror while rendering frames: ${e.stack || e.message}`);
    process.exit(1);
  }
  proc.stdin.end();
  const { code, error } = await exited;
  process.stderr.write("\n");
  if (error || code !== 0) {
    console.error(`error: ffmpeg exited with code ${code}` +
      (error ? ` (${error.message})` : "") +
      (stderrTail.trim() ? `\n${stderrTail.trim()}` : ""));
    process.exit(1);
  }
  const check = validate(opts.out, opts, frames);
  const summary = { out: opts.out, backend: backend.name, frames,
    fps: opts.fps, width: opts.width, height: opts.height,
    startSec: opts.start, probe: check.info, validated: check.ok };
  console.log(JSON.stringify(summary, null, 2));
  if (!check.ok) {
    for (const p of check.problems) console.error(`validation: ${p}`);
    if (check.fatal) process.exit(1);
    console.error("warning: output written but could not be validated (see above)");
  }
}
main().catch(e => { console.error(`error: ${e.stack || e.message}`); process.exit(1); });
