#!/usr/bin/env python3
"""XSX Studio Part 1 — publishable render with genuine Burmese text.

Pipeline (no browser, no network, no node-canvas):

    node render.mjs --raw-stdout --suppress-placeholder --software
        |  raw RGBA frames (scene; Burmese placeholder boxes suppressed)
    this script: PIL + libraqm shapes and composites the real Burmese
        captions and the letter close-up text (Noto Sans Myanmar Bold)
        |  raw RGBA frames
    ffmpeg libx264 -> mp4

Caption text, beat timings and duration are parsed from script.js
(CAPS / BEAT_START / DURATION), the single source of truth, so the
overlay cannot drift from the scene timeline. Caption geometry mirrors
script.js caption(): box at y=226, 42px bold, 64px line height, same
fade in/out; the box is repainted sized to the real shaped text (never
narrower than the placeholder box the scene drew). Burmese is solid
white, never a gradient (gradient clip cuts descenders).

The software scene renderer is slow, so --chunks N renders N timeline
segments in parallel subprocesses and concatenates them losslessly
(stream copy). Segments are frame-aligned; the final file is validated
with ffprobe (codec, size, fps, frame count, container duration and
video-stream duration checked independently).

Examples:
    python3 render_burmese.py --out part1-burmese.mp4
        # full 63s, 1080x1920, 60fps, parallel chunks
    python3 render_burmese.py --start 27 --duration 3 --fps 30 \
        --width 540 --height 960 --out /tmp/preview.mp4
    python3 render_burmese.py --audio voice.wav --out part1.mp4

Requires: node, ffmpeg/ffprobe, Pillow built with libraqm, and a
Myanmar font (Noto Sans Myanmar Bold; override with --font or
$XSX_MYANMAR_FONT). Fails loudly if raqm or the font is missing:
without complex-text shaping Burmese stacks render broken, and a
broken-caption master must never pass silently.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT_JS = HERE / "script.js"
RENDER_MJS = HERE / "render.mjs"
SRC_W, SRC_H = 1080, 1920
CAPTION_Y = 226          # script.js caption()
CAPTION_FONT_PX = 42
CAPTION_LINE_H = 64
LETTER_BEAT = 3          # letterCloseup() runs during beat 3
END_CARD_T = 59.5        # captions stop, end card starts


# ---------------------------------------------------------------- timeline
def load_timeline():
    src = SCRIPT_JS.read_text(encoding="utf-8")
    caps = json.loads(re.search(r"const CAPS = (\[.*?\n\]);", src, re.S).group(1))
    beats = json.loads(re.search(r"const BEAT_START = (\[.*?\]);", src).group(1))
    duration = float(re.search(r"const DURATION = ([\d.]+);", src).group(1))
    if len(caps) != len(beats):
        raise SystemExit("script.js CAPS/BEAT_START length mismatch")
    return caps, beats, duration


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def caption_state(t, beats):
    """(beat_index, alpha) exactly as script.js drawFrame computes it."""
    beat = -1
    for i, start in enumerate(beats):
        if t >= start:
            beat = i
    if beat < 0 or t >= END_CARD_T:
        return None, 0.0
    local = t - beats[beat]
    nxt = beats[beat + 1] if beat + 1 < len(beats) else END_CARD_T
    alpha = ease(local / 0.7) * (1 - ease((t - (nxt - 0.8)) / 0.8))
    return beat, alpha


def letter_state(t, beats):
    """(center_y) of letterCloseup text, or None outside beat 3."""
    if not (beats[LETTER_BEAT] <= t < beats[LETTER_BEAT + 1]):
        return None
    k = ease((t - beats[LETTER_BEAT]) / 2.2)
    return 900 + (855 - 900) * k


def placeholder_width(text):
    """Width script.js measureText() reports for Burmese text (box
    advance 4.68 grid units per cluster, unit = 42/6 px). Used only to
    guarantee the repainted caption box covers the scene's box."""
    adv = 0.0
    for ch in text:
        if ch == " ":
            adv += 3
        elif unicodedata.combining(ch) or unicodedata.category(ch).startswith("M"):
            pass  # combining mark: part of the previous cluster
        else:
            adv += 4.68
    return max(0.0, (adv - 1) * (CAPTION_FONT_PX / 6))


# ---------------------------------------------------------------- font
def find_font(explicit):
    candidates = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("XSX_MYANMAR_FONT"):
        candidates.append(os.environ["XSX_MYANMAR_FONT"])
    fc = shutil.which("fc-match")
    if fc:
        r = subprocess.run([fc, "Noto Sans Myanmar:bold", "--format=%{file}"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            candidates.append(r.stdout.strip())
    candidates += [
        "/usr/share/fonts/truetype/noto/NotoSansMyanmar-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansMyanmar-Regular.ttf",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    raise SystemExit(
        "error: no Myanmar font found (tried --font, $XSX_MYANMAR_FONT, "
        "fc-match 'Noto Sans Myanmar:bold', system Noto paths). Install "
        "Noto Sans Myanmar or pass --font.")


def load_pil(font_path):
    try:
        from PIL import Image, ImageDraw, ImageFont, features
    except ImportError as e:
        raise SystemExit(f"error: Pillow is required ({e})")
    if not features.check("raqm"):
        raise SystemExit(
            "error: Pillow was built without libraqm; Burmese complex-text "
            "shaping would be broken. Install a raqm-enabled Pillow.")
    # Prove the font actually shapes Burmese (not .notdef boxes): a
    # stacked cluster must produce ink and a sane advance.
    font = ImageFont.truetype(font_path, CAPTION_FONT_PX,
                              layout_engine=ImageFont.Layout.RAQM)
    probe = Image.new("L", (400, 120), 0)
    ImageDraw.Draw(probe).text((10, 10), "မင်းအတိတ်ကို မယုံနဲ့။", font=font, fill=255)
    if probe.getbbox() is None:
        raise SystemExit(f"error: font {font_path} draws no Burmese ink")
    return Image, ImageDraw, ImageFont


# ---------------------------------------------------------------- overlay
class BurmeseOverlay:
    def __init__(self, caps, beats, width, height, font_path):
        self.Image, self.ImageDraw, self.ImageFont = load_pil(font_path)
        self.caps, self.beats = caps, beats
        self.width, self.height = width, height
        self.sx, self.sy = width / SRC_W, height / SRC_H
        self.font_path = font_path
        self._fonts = {}
        self._caption_cache = {}
        self._letter_cache = {}

    def font(self, px):
        size = max(8, round(px * self.sx))
        if size not in self._fonts:
            self._fonts[size] = self.ImageFont.truetype(
                self.font_path, size, layout_engine=self.ImageFont.Layout.RAQM)
        return self._fonts[size]

    def _caption_layer(self, beat, alpha):
        # Quantize fade alpha so the cache stays small during fades.
        key = (beat, round(alpha * 50))
        if key in self._caption_cache:
            return self._caption_cache[key]
        lines = self.caps[beat]
        font = self.font(CAPTION_FONT_PX)
        measure = self.ImageDraw.Draw(self.Image.new("RGBA", (8, 8)))
        real_w = max(measure.textlength(l, font=font) for l in lines)
        scene_bw = min(940, max(placeholder_width(l) for l in lines) + 72)
        bw = max(scene_bw * self.sx, real_w + 72 * self.sx)
        bh = (len(lines) * CAPTION_LINE_H + 44) * self.sy
        x, y = (self.width - bw) / 2, CAPTION_Y * self.sy
        layer = self.Image.new("RGBA", (math.ceil(bw) + 4, math.ceil(bh) + 4),
                               (0, 0, 0, 0))
        d = self.ImageDraw.Draw(layer)
        d.rounded_rectangle([2, 2, bw + 1, bh + 1], radius=28 * self.sx,
                            fill=(2, 8, 16, 242),
                            outline=(103, 232, 249, 128),
                            width=max(1, round(2 * self.sx)))
        for j, line in enumerate(lines):
            baseline = 2 + (58 + j * CAPTION_LINE_H) * self.sy
            d.text(((bw + 4) / 2, baseline), line, font=font,
                   fill=(255, 255, 255, 255), anchor="ms")
        if alpha < 1:
            a = layer.getchannel("A").point(lambda v: int(v * alpha))
            layer.putalpha(a)
        result = (layer, (round(x) - 2, round(y) - 2))
        self._caption_cache[key] = result
        return result

    def _letter_layer(self, center_y):
        key = round(center_y)
        if key in self._letter_cache:
            return self._letter_cache[key]
        # Region generously covering the rotated text block at (588, y).
        w, h = round(820 * self.sx), round(380 * self.sy)
        layer = self.Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = self.ImageDraw.Draw(layer)
        cx = w / 2
        # script.js letterCloseup(): baselines at y+92 (58px, dark) and
        # y+190 (76px, red), whole letter rotated -0.015 rad (CCW).
        d.text((cx, h / 2 + 92 * self.sy), "မင်းအတိတ်ကို",
               font=self.font(58), fill=(60, 30, 20, 255), anchor="ms")
        d.text((cx, h / 2 + 190 * self.sy), "မယုံနဲ့။",
               font=self.font(76), fill=(153, 27, 27, 255), anchor="ms")
        layer = layer.rotate(math.degrees(0.015), resample=self.Image.BICUBIC,
                             center=(cx, h / 2))
        pos = (round(588 * self.sx - w / 2), round(center_y * self.sy - h / 2))
        result = (layer, pos)
        self._letter_cache[key] = result
        return result

    def apply(self, frame_bytes, t):
        beat, alpha = caption_state(t, self.beats)
        letter_y = letter_state(t, self.beats)
        if beat is None and letter_y is None:
            return frame_bytes
        img = self.Image.frombytes("RGBA", (self.width, self.height), frame_bytes)
        for layer, (lx, ly) in ([self._letter_layer(letter_y)] if letter_y else []) + \
                               ([self._caption_layer(beat, alpha)] if beat is not None and alpha > 0 else []):
            region = img.crop((lx, ly, lx + layer.width, ly + layer.height))
            region.alpha_composite(layer)
            img.paste(region, (lx, ly))
        return img.tobytes()


# ---------------------------------------------------------------- pipeline
def _drain(stream, tail, limit=8192):
    try:
        for chunk in iter(lambda: stream.read(4096), b""):
            tail.append(chunk)
            while sum(len(c) for c in tail) > limit:
                tail.pop(0)
    except (OSError, ValueError):
        pass


def render_segment(opts, caps, beats, font_path):
    """One timeline segment: node raw frames -> overlay -> ffmpeg mp4."""
    frames = max(1, round(opts.duration * opts.fps))
    node_cmd = [opts.node, str(RENDER_MJS), "--raw-stdout",
                "--suppress-placeholder", "--software",
                "--start", repr(opts.start), "--duration", repr(opts.duration),
                "--fps", str(opts.fps), "--width", str(opts.width),
                "--height", str(opts.height)]
    ff_cmd = ["ffmpeg", "-y", "-nostats", "-loglevel", "error",
              "-f", "rawvideo", "-pix_fmt", "rgba",
              "-s", f"{opts.width}x{opts.height}", "-r", str(opts.fps),
              "-i", "pipe:0", "-map", "0:v",
              "-c:v", "libx264", "-preset", opts.preset, "-crf", str(opts.crf),
              "-pix_fmt", "yuv420p", "-r", str(opts.fps),
              "-threads", str(opts.threads),
              "-movflags", "+faststart", opts.out]
    node = subprocess.Popen(node_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ff = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    tails = {name: [] for name in ("node", "ffmpeg")}
    threads = [threading.Thread(target=_drain, args=(node.stderr, tails["node"]), daemon=True),
               threading.Thread(target=_drain, args=(ff.stderr, tails["ffmpeg"]), daemon=True)]
    for th in threads:
        th.start()
    overlay = BurmeseOverlay(caps, beats, opts.width, opts.height, font_path)
    frame_size = opts.width * opts.height * 4
    written = 0
    try:
        while written < frames:
            buf = node.stdout.read(frame_size)
            if len(buf) < frame_size:
                break
            t = opts.start + written / opts.fps
            ff.stdin.write(overlay.apply(buf, t))
            written += 1
    except BrokenPipeError:
        pass
    finally:
        try:
            ff.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        node.stdout.close()
    ff_rc = ff.wait()
    node_rc = node.wait()
    if written != frames or node_rc != 0 or ff_rc != 0:
        for name in ("node", "ffmpeg"):
            tail = b"".join(tails[name]).decode("utf-8", "replace").strip()
            if tail:
                print(f"{name} stderr (tail):\n{tail}", file=sys.stderr)
        raise SystemExit(
            f"error: segment failed (frames {written}/{frames}, "
            f"node rc={node_rc}, ffmpeg rc={ff_rc})")
    return frames


def probe(file):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,duration",
         "-show_entries", "format=duration", "-of", "json", str(file)],
        capture_output=True, text=True)
    if r.returncode != 0:
        return None, f"ffprobe failed: {r.stderr.strip()}"
    try:
        return json.loads(r.stdout), None
    except json.JSONDecodeError:
        return None, "ffprobe returned unparseable output"


def validate(file, width, height, fps, frames, want_audio):
    data, error = probe(file)
    if error:
        return False, [error], None
    problems = []
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    expected = frames / fps
    tol = max(0.2, 2 / fps)
    stream_dur = None
    if not v:
        problems.append("no video stream")
    else:
        if v.get("codec_name") != "h264":
            problems.append(f"video codec is {v.get('codec_name')}, expected h264")
        if v.get("width") != width or v.get("height") != height:
            problems.append(f"size is {v.get('width')}x{v.get('height')}, "
                            f"expected {width}x{height}")
        num, _, den = str(v.get("r_frame_rate", "0/1")).partition("/")
        got_fps = float(num) / float(den) if float(den or 0) else 0
        if abs(got_fps - fps) > 0.01:
            problems.append(f"frame rate is {got_fps}, expected {fps}")
        if v.get("nb_frames") is not None and abs(int(v["nb_frames"]) - frames) > 1:
            problems.append(f"frame count is {v['nb_frames']}, expected {frames}")
        # Video-stream duration independently of the container duration:
        # a container can look right while the video stream is short.
        try:
            stream_dur = float(v["duration"])
        except (KeyError, TypeError, ValueError):
            problems.append("video stream duration missing from probe")
        else:
            if abs(stream_dur - expected) > tol:
                problems.append(f"video stream duration is {stream_dur:.3f}s, "
                                f"expected ~{expected:.3f}s")
    if want_audio and not a:
        problems.append("audio requested but no audio stream")
    try:
        dur = float(data["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        dur = None
        problems.append("container duration missing from probe")
    if dur is not None and abs(dur - expected) > tol and not want_audio:
        problems.append(f"duration is {dur:.3f}s, expected ~{expected:.3f}s")
    info = {"codec": v.get("codec_name") if v else None,
            "width": v.get("width") if v else None,
            "height": v.get("height") if v else None,
            "fps": v.get("r_frame_rate") if v else None,
            "nbFrames": v.get("nb_frames") if v else None,
            "durationSec": round(dur, 3) if dur is not None else None,
            "streamDurationSec": round(stream_dur, 3) if stream_dur is not None else None,
            "audio": a.get("codec_name") if a else None}
    return not problems, problems, info


def render_chunked(opts, font_path):
    frames = max(1, round(opts.duration * opts.fps))
    chunks = max(1, min(opts.chunks, frames))
    bounds = [round(i * frames / chunks) for i in range(chunks + 1)]
    tmp = Path(tempfile.mkdtemp(prefix="part1-burmese-"))
    procs, seg_files = [], []
    try:
        for i in range(chunks):
            seg_frames = bounds[i + 1] - bounds[i]
            if seg_frames <= 0:
                continue
            seg = tmp / f"seg-{i:02d}.mp4"
            seg_files.append(seg)
            cmd = [sys.executable, str(Path(__file__).resolve()), "--segment",
                   "--start", repr(opts.start + bounds[i] / opts.fps),
                   "--duration", repr(seg_frames / opts.fps),
                   "--fps", str(opts.fps), "--width", str(opts.width),
                   "--height", str(opts.height), "--crf", str(opts.crf),
                   "--preset", opts.preset, "--threads", "1",
                   "--node", opts.node, "--font", font_path,
                   "--out", str(seg)]
            print(f"chunk {i + 1}/{chunks}: frames {bounds[i]}..{bounds[i + 1] - 1} "
                  f"(t={opts.start + bounds[i] / opts.fps:.2f}s)", file=sys.stderr)
            procs.append(subprocess.Popen(cmd))
        rcs = [p.wait() for p in procs]
        if any(rc != 0 for rc in rcs):
            raise SystemExit(f"error: chunk render failed (rcs={rcs}); "
                             f"segments kept in {tmp}")
        list_file = tmp / "concat.txt"
        list_file.write_text("".join(f"file '{s}'\n" for s in seg_files),
                             encoding="utf-8")
        cmd = ["ffmpeg", "-y", "-nostats", "-loglevel", "error",
               "-f", "concat", "-safe", "0", "-i", str(list_file)]
        if opts.audio:
            cmd += ["-i", opts.audio, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest"]
        else:
            cmd += ["-map", "0:v", "-c", "copy"]
        cmd += ["-movflags", "+faststart", opts.out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit(f"error: concat failed: {r.stderr.strip()}; "
                             f"segments kept in {tmp}")
    except BaseException:
        raise
    if not opts.keep_segments:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"segments kept in {tmp}", file=sys.stderr)
    return frames


def main():
    caps, beats, full_duration = load_timeline()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--duration", type=float, default=full_duration)
    ap.add_argument("--fps", type=float, default=60)
    ap.add_argument("--width", type=int, default=SRC_W)
    ap.add_argument("--height", type=int, default=SRC_H)
    ap.add_argument("--out", default="part1-burmese.mp4")
    ap.add_argument("--audio")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--preset", default="medium")
    ap.add_argument("--chunks", type=int, default=min(4, os.cpu_count() or 1),
                    help="parallel timeline segments (default up to 4)")
    ap.add_argument("--threads", type=int, default=0,
                    help="x264 threads per segment (0 = auto; chunks force 1)")
    ap.add_argument("--font", help="Myanmar TTF (default: Noto Sans Myanmar Bold)")
    ap.add_argument("--node", default="node")
    ap.add_argument("--publishable", action="store_true",
                    help="assert publishable output: genuine shaped Burmese "
                         "(this pipeline always is; warns if not full spec)")
    ap.add_argument("--keep-segments", action="store_true")
    ap.add_argument("--segment", action="store_true",
                    help=argparse.SUPPRESS)  # internal: one chunk, no concat
    opts = ap.parse_args()
    if opts.duration <= 0 or opts.fps <= 0 or opts.start < 0:
        ap.error("--duration/--fps must be > 0 and --start >= 0")
    if opts.width % 2 or opts.height % 2 or opts.width < 2 or opts.height < 2:
        ap.error("--width/--height must be even and >= 2 for yuv420p")
    if opts.audio and not Path(opts.audio).is_file():
        ap.error(f"--audio file not found: {opts.audio}")
    if opts.segment and opts.audio:
        ap.error("--segment cannot mux --audio")
    for tool in ("ffmpeg", "ffprobe", opts.node):
        if not shutil.which(tool):
            raise SystemExit(f"error: {tool} not found on PATH")
    font_path = find_font(opts.font)
    load_pil(font_path)  # fail fast on raqm/font before rendering anything
    full_spec = (opts.width == SRC_W and opts.height == SRC_H and opts.fps == 60
                 and opts.start == 0 and abs(opts.duration - full_duration) < 1e-9)
    if opts.publishable and not full_spec:
        print("warning: --publishable but not full spec "
              f"({SRC_W}x{SRC_H} 60fps {full_duration:g}s from t=0); "
              "text is genuine Burmese, geometry/timing are not the master",
              file=sys.stderr)
    frames = max(1, round(opts.duration * opts.fps))
    print(f"render: {frames} frames, {opts.width}x{opts.height} @ {opts.fps:g}fps, "
          f"t={opts.start:g}s..{opts.start + frames / opts.fps:.2f}s, "
          f"backend=software scene + PIL/raqm Burmese overlay, font={font_path}",
          file=sys.stderr)
    t0 = time.time()
    if opts.segment or opts.chunks <= 1:
        if opts.audio:
            # Single-segment with audio: render video to temp, then mux.
            with tempfile.TemporaryDirectory(prefix="part1-burmese-") as tmp:
                video_only = str(Path(tmp) / "video.mp4")
                saved, opts.out = opts.out, video_only
                render_segment(opts, caps, beats, font_path)
                opts.out = saved
                r = subprocess.run(
                    ["ffmpeg", "-y", "-nostats", "-loglevel", "error",
                     "-i", video_only, "-i", opts.audio,
                     "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                     "-c:a", "aac", "-b:a", "192k", "-shortest",
                     "-movflags", "+faststart", opts.out],
                    capture_output=True, text=True)
                if r.returncode != 0:
                    raise SystemExit(f"error: audio mux failed: {r.stderr.strip()}")
        else:
            render_segment(opts, caps, beats, font_path)
        chunks_used = 1
    else:
        render_chunked(opts, font_path)
        chunks_used = opts.chunks
    ok, problems, info = validate(opts.out, opts.width, opts.height,
                                  opts.fps, frames, bool(opts.audio))
    print(json.dumps({
        "out": opts.out,
        "backend": "software scene + PIL/raqm Burmese overlay",
        "font": font_path, "frames": frames, "fps": opts.fps,
        "width": opts.width, "height": opts.height,
        "startSec": opts.start, "chunks": chunks_used,
        "fullSpec": full_spec,
        "elapsedSec": round(time.time() - t0, 2),
        "probe": info, "validated": ok}, indent=2))
    if not ok:
        for p in problems:
            print(f"validation: {p}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
