#!/usr/bin/env python3
"""
XSX Studio shorts batch 2 — variant/sound/QC template.

What this adds over make_batch.py (batch 1):
  * Multiple hook variants per hero source (edit HOOKS via VARIANTS, no re-render).
  * Punch-in / crop variants: static punch (1.0-1.45x) with focal point + slow pan,
    or an animated zoompan punch-in.
  * Speed ramps: piecewise-constant speed segments over the source clip.
  * Procedural sound design per short, synthesized in numpy (no samples):
    rain, neon hum, footsteps, tick, wind, sting. Layers + gains per variant.
  * Two-pass measured loudnorm to -14 LUFS, true peak <= -1.5 dBTP,
    then a verification measurement of the finished file (with one
    correction pass if it misses).
  * Hook captions inside a defined safe area (top UI / right rail / bottom UI
    avoided), auto-fit font size, top or lower-third placement per variant.
  * Phone-390 QC sheet (+ safe-area overlay sheet), posters, and a
    ffprobe + loudness verification.json.

=====================================================================
HERO SOURCES — PLACEHOLDERS, SWAP THESE
=====================================================================
Every source below is an EXISTING segment reused as a placeholder
(placeholder=True). To use a real hero shot: render a clean 3-8 s
1080x1920 30 fps shot (Blender or code engine), point "path" at it,
set placeholder=False, adjust "start". Variants referencing that hero
key then rebuild with no other changes. The script prints and records
every placeholder still in use so a placeholder batch can never be
mistaken for final hero footage.
=====================================================================

Usage:  python3 make_batch2.py [--only SUBSTRING] [--list]
Output: shorts/output/batch2/  (mp4, posters, audio/*.wav, QC sheets,
        verification.json)
No deploy / publish / commit is performed by this script.
"""
import argparse, hashlib, json, math, os, re, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.expanduser("~/workspace/your_files/xsx-studio-part1/xsx_studio")
OUT = os.path.join(ROOT, "shorts/output/batch2")
AUDIO_OUT = os.path.join(OUT, "audio")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
W, H, FPS = 1080, 1920, 30
SR = 48000
TARGET_I, TARGET_TP = -14.0, -1.5
FILTER_TP = -2.0  # loudnorm filter target; margin for AAC true-peak overshoot

# ---------------------------------------------------------------- hero sources
HERO_SOURCES = {
    "noir": dict(
        path="blender/output/hero/hero-turn.mp4", start=0.0, loop=True,
        placeholder=False,
        swap_with="Blender hero: detective in neon alley, 4-6s, 1080x1920 30fps, no text"),
    "envelope": dict(
        path="blender/output/hero/hero-envelope.mp4", start=0.55, loop=True,
        placeholder=False,
        swap_with="Hero close-up: envelope in hands, face clear of top third, 4-6s"),
    "return": dict(
        path="blender/output/hero/hero-walk.mp4", start=0.0, loop=True,
        placeholder=False,
        swap_with="Hero walk-in: detective enters frame toward camera, 4-6s"),
    "last_tick": dict(
        path="output/final/production/xsx-story-b-last-tick.mp4", start=26.0, loop=False,
        placeholder=True,
        swap_with="Hero: clockmaker bench / clock face insert, 4-6s"),
    "kite": dict(
        path="output/final/production/xsx-story-c-wind-above-city.mp4", start=19.0, loop=False,
        placeholder=True,
        swap_with="Hero: rooftop kite catch, subjects centre frame, 4-6s"),
    "rooftop_wide": dict(
        path="output/final/production/xsx-story-c-wind-above-city.mp4", start=29.0, loop=False,
        placeholder=True,
        swap_with="Hero: rooftop wide at dusk, kite in sky, 4-6s"),
}

# ---------------------------------------------------------------- variants
# punch: 1.0 = full frame. focal=(fx,fy) 0..1 point kept centred in the crop.
# pan=(dx,dy): focal drift over the clip (in focal units), punched variants only.
# zoom=(z0,z1): animated punch-in instead of static punch.
# ramp: [(fraction_of_source, speed), ...] fractions must sum to 1.
# caption: "top" (below top UI) or "lower" (lower third, above bottom UI).
# sound: [(layer, gain_db)] or [(layer, gain_db, {params})]
VARIANTS = [
    dict(id="01-noir-a", hero="noir", hook="DO NOT TRUST|YOUR PAST", sub="XSX STUDIO",
         caption="top", zoom=(1.0, 1.22), focal=(0.40, 0.46), target_dur=6.0,
         ramp=[(0.6, 0.70), (0.4, 1.15)],
         sound=[("rain", -13), ("neon", -27), ("sting", -9, {"at": "end-1.1"})]),
    dict(id="02-noir-b", hero="noir", hook="THE CITY|REMEMBERS", sub="XSX STUDIO",
         caption="lower", punch=1.35, focal=(0.40, 0.46), pan=(-0.03, 0.0), target_dur=6.0,
         ramp=[(0.5, 1.30), (0.5, 0.65)],
         sound=[("rain", -14), ("footsteps", -11, {"interval": 0.62}), ("neon", -25)]),
    dict(id="03-envelope-a", hero="envelope", hook="DO NOT|OPEN IT", sub="XSX STUDIO",
         caption="lower", punch=1.22, focal=(0.50, 0.42), pan=(0.0, 0.03), target_dur=6.0,
         ramp=[(0.7, 0.80), (0.3, 1.25)],
         sound=[("rain", -15), ("neon", -28), ("sting", -8, {"at": 0.15})]),
    dict(id="04-envelope-b", hero="envelope", hook="IT WAS NEVER|FOR YOU", sub="XSX STUDIO",
         caption="lower", punch=1.32, focal=(0.50, 0.45), target_dur=6.0,
         ramp=[(1.0, 0.85)],
         sound=[("rain", -13), ("sting", -9, {"at": "end-1.1"})]),
    dict(id="05-return-a", hero="return", hook="HE CAME|BACK", sub="XSX STUDIO",
         caption="lower", punch=1.0, focal=(0.5, 0.5), target_dur=6.0,
         ramp=[(1.0, 1.0)],
         sound=[("footsteps", -10, {"interval": 0.55}), ("rain", -15), ("neon", -27)]),
    dict(id="06-return-b", hero="return", hook="NO ONE LEAVES|TWICE", sub="XSX STUDIO",
         caption="top", punch=1.30, focal=(0.66, 0.42), pan=(-0.05, 0.0), target_dur=6.0,
         ramp=[(0.4, 1.40), (0.6, 0.70)],
         sound=[("rain", -17), ("footsteps", -11, {"interval": 0.5}), ("neon", -24),
                ("sting", -9, {"at": "end-1.1"})]),
    dict(id="07-tick-a", hero="last_tick", hook="IT TICKED|AGAIN", sub="THE LAST TICK",
         caption="top", punch=1.15, focal=(0.45, 0.46), target_dur=6.0,
         ramp=[(0.8, 1.0), (0.2, 0.50)],
         sound=[("wind", -27), ("tick", -9, {"interval": 0.5}), ("sting", -7, {"at": "end-1.1"})]),
    dict(id="08-tick-b", hero="last_tick", hook="TIME IS|RUNNING OUT", sub="THE LAST TICK",
         caption="lower", punch=1.40, focal=(0.36, 0.44), pan=(0.04, 0.0), target_dur=6.0,
         ramp=[(0.5, 1.50), (0.5, 0.60)],
         sound=[("wind", -27), ("tick", -8, {"interval": 0.34}), ("sting", -7, {"at": "end-1.0"})]),
    dict(id="09-kite-a", hero="kite", hook="CATCH|THE WIND", sub="WIND ABOVE THE CITY",
         caption="lower", punch=1.18, focal=(0.54, 0.48), target_dur=6.0,
         ramp=[(0.6, 0.75), (0.4, 1.30)],
         sound=[("wind", -12), ("sting", -11, {"at": "end-1.2"})]),
    dict(id="10-rooftop-b", hero="rooftop_wide", hook="ONE SKY|ONE CHANCE", sub="XSX STUDIO",
         caption="top", zoom=(1.0, 1.18), focal=(0.50, 0.46), target_dur=6.0,
         ramp=[(1.0, 0.80)],
         sound=[("wind", -13), ("sting", -10, {"at": "end-1.2"})]),
]

# ---------------------------------------------------------------- safe area
# 1080x1920 short-form UI: top bar/search, right action rail, bottom
# caption/username block. Hook + sub must stay inside this box.
SAFE = dict(left=64, right_rail=196, top=214, bottom_ui=470)
SAFE_W = W - SAFE["left"] - SAFE["right_rail"]          # 820 px max text width
SAFE_CX = SAFE["left"] + SAFE_W // 2                    # caption centre x
SUB_Y = H - SAFE["bottom_ui"] - 64                      # sub baseline zone top

# ================================================================ sound design
def _stereo(mono_l, mono_r=None):
    return np.column_stack([mono_l, mono_l if mono_r is None else mono_r])

def _noise_bed(dur, seed, shape):
    """Stereo decorrelated noise shaped in the frequency domain."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    gain = shape(freqs)
    chans = []
    for _ in range(2):
        spec = np.fft.rfft(rng.standard_normal(n)) * gain
        x = np.fft.irfft(spec, n)
        chans.append(x / (np.sqrt(np.mean(x ** 2)) + 1e-12))  # unit RMS
    return _stereo(chans[0], chans[1])

def snd_rain(dur, seed=11):
    bed = _noise_bed(dur, seed, lambda f: (f / (f + 350.0)) / (1 + (f / 2600.0) ** 1.6)) * 0.30
    rng = np.random.default_rng(seed + 1)               # droplet patter
    n = len(bed)
    for _ in range(int(dur * 260)):
        i = rng.integers(0, n - 400); ln = rng.integers(90, 380)
        t = np.arange(ln) / SR
        burst = np.exp(-t * rng.uniform(180, 420)) * np.sin(2 * np.pi * rng.uniform(1800, 5200) * t)
        pan = rng.uniform(-0.8, 0.8)
        bed[i:i + ln, 0] += burst * 0.05 * math.sqrt((1 - pan) / 2) * 1.4
        bed[i:i + ln, 1] += burst * 0.05 * math.sqrt((1 + pan) / 2) * 1.4
    return bed

def snd_wind(dur, seed=21):
    bed = _noise_bed(dur, seed, lambda f: np.where(f > 20, (f / 420.0) * np.exp(1 - f / 420.0), 0.0))
    t = np.arange(len(bed)) / SR
    gust = 0.62 + 0.24 * np.sin(2 * np.pi * 0.13 * t + 1.0) + 0.18 * np.sin(2 * np.pi * 0.047 * t)
    gust_r = 0.62 + 0.24 * np.sin(2 * np.pi * 0.11 * t + 2.6) + 0.18 * np.sin(2 * np.pi * 0.053 * t + 1.0)
    return bed * np.column_stack([gust, gust_r]) * 0.34

def snd_neon(dur, seed=31):
    t = np.arange(int(dur * SR)) / SR
    rng = np.random.default_rng(seed)
    flicker = 1.0 + 0.07 * np.sin(2 * np.pi * 7.3 * t) + 0.05 * np.sin(2 * np.pi * 23.0 * t + 1.0)
    for _ in range(3):                                   # brief dropouts
        c = rng.uniform(0.15, 0.9) * dur; wdt = rng.uniform(0.02, 0.07)
        flicker *= 1 - 0.55 * np.exp(-((t - c) ** 2) / (2 * wdt ** 2))
    hum = sum(a * np.sin(2 * np.pi * f * t + p)
              for f, a, p in [(50, 0.55, 0), (100, 1.0, 0.4), (200, 0.45, 1.1),
                              (300, 0.22, 2.0), (400, 0.10, 0.7)])
    return _stereo(hum * flicker * 0.16, hum * np.roll(flicker, 240) * 0.16)

def snd_footsteps(dur, seed=41, interval=0.55, start=0.35):
    rng = np.random.default_rng(seed)
    out = np.zeros((int(dur * SR), 2))
    t_step, side = start, -1
    while t_step < dur - 0.25:
        i = int(t_step * SR); ln = int(0.22 * SR); t = np.arange(ln) / SR
        freq = 48 + 42 * np.exp(-t * 26)                 # heel thump pitch drop
        thump = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 17)
        scuff = rng.standard_normal(ln) * np.exp(-t * 34)
        scuff = np.convolve(scuff, np.ones(24) / 24, mode="same") * 2.2
        step = thump * 0.85 + scuff * 0.35
        pan = 0.38 * side; side *= -1
        out[i:i + ln, 0] += step * math.sqrt((1 - pan) / 2) * 1.35
        out[i:i + ln, 1] += step * math.sqrt((1 + pan) / 2) * 1.35
        t_step += interval * rng.uniform(0.94, 1.06)
    return out

def snd_tick(dur, seed=51, interval=0.5, start=0.25):
    rng = np.random.default_rng(seed)
    out = np.zeros((int(dur * SR), 2))
    k, t_step = 0, start
    while t_step < dur - 0.1:
        i = int(t_step * SR); ln = int(0.07 * SR); t = np.arange(ln) / SR
        f0 = 2150 if k % 2 == 0 else 1680                # tick / tock
        click = (np.sin(2 * np.pi * f0 * t) * np.exp(-t * 95)
                 + 0.6 * rng.standard_normal(ln) * np.exp(-t * 260))
        pan = -0.18 if k % 2 == 0 else 0.18
        out[i:i + ln, 0] += click * 0.55 * math.sqrt((1 - pan) / 2) * 1.35
        out[i:i + ln, 1] += click * 0.55 * math.sqrt((1 + pan) / 2) * 1.35
        k += 1; t_step += interval
    return out

def snd_sting(dur, seed=61, at=0.15):
    """Minor-chord sting with sub drop; optional whoosh swell into it."""
    out = np.zeros((int(dur * SR), 2))
    if at > 0.55:                                        # whoosh swell
        wl = int(0.5 * SR); i0 = int(at * SR) - wl
        whoosh = _noise_bed(0.5, seed + 2,
                            lambda f: np.where(f > 60, (f / 900.0) * np.exp(1 - f / 900.0), 0.0))
        env = np.linspace(0, 1, wl) ** 2
        out[i0:i0 + wl] += whoosh * env[:, None] * 0.16
    i = int(at * SR); ln = min(int(1.9 * SR), len(out) - i); t = np.arange(ln) / SR
    env = (1 - np.exp(-t * 90)) * np.exp(-t * 2.1)
    chord = sum(a * np.sin(2 * np.pi * f * t + p)
                for f, a, p in [(55.0, 0.85, 0), (110.0, 0.75, 0.3), (164.81, 0.5, 1.0),
                                (261.63, 0.42, 2.0), (329.63, 0.3, 0.6), (110.35, 0.4, 1.7)])
    out[i:i + ln] += _stereo(chord * env * 0.42, chord * env * 0.40)
    return out

SOUND_LAYERS = {"rain": snd_rain, "wind": snd_wind, "neon": snd_neon,
                "footsteps": snd_footsteps, "tick": snd_tick, "sting": snd_sting}

def synth_mix(variant, dur):
    """Mix configured layers, soft-clip for crest control, peak-normalise.
    Peak target leaves headroom so two-pass loudnorm can stay linear."""
    mix = np.zeros((int(dur * SR), 2))
    for spec in variant["sound"]:
        name, gain_db = spec[0], spec[1]
        params = dict(spec[2]) if len(spec) > 2 else {}
        if isinstance(params.get("at"), str):            # "end-1.1"
            params["at"] = max(0.05, dur - float(params["at"].split("-")[1]))
        layer = SOUND_LAYERS[name](dur, **params)
        mix += layer[:len(mix)] * (10 ** (gain_db / 20))
    n = len(mix); t = np.arange(n) / SR
    mix *= np.minimum(1, t / 0.04)[:, None]              # fade in
    mix *= np.minimum(1, np.maximum(0, (dur - t) / 0.30))[:, None]  # fade out
    rms = np.sqrt(np.mean(mix ** 2)) or 1.0
    if rms < 0.12:                                       # stage sparse mixes up
        mix *= 0.12 / rms
    mix = np.tanh(mix * 2.6) / np.tanh(2.6)             # soft clip, denser beds
    peak = np.max(np.abs(mix)) or 1.0
    mix *= (10 ** (-7.5 / 20)) / peak                    # -7.5 dBFS peak
    return mix

def write_wav(path, mix):
    pcm = (np.clip(mix, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

# ================================================================ loudnorm
def loudnorm_measure(path):
    r = subprocess.run(["ffmpeg", "-i", path, "-vn", "-af",
                        f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        raise RuntimeError(f"loudnorm measure failed for {path}: {r.stderr[-600:]}")
    raw = json.loads(m[-1])
    return {k: (float(v) if k != "normalization_type" else v) for k, v in raw.items()}

def loudnorm_filter(meas):
    return (f"loudnorm=I={TARGET_I}:TP={FILTER_TP}:LRA=11"
            f":measured_I={meas['input_i']}:measured_TP={meas['input_tp']}"
            f":measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}"
            f":offset={meas['target_offset']}:linear=true")

# ================================================================ captions
def fit_font(lines, max_w, start=92, min_size=54):
    size = start
    while size > min_size:
        font = ImageFont.truetype(FONT, size)
        if all(font.getbbox(l)[2] <= max_w for l in lines):
            break
        size -= 4
    return size

def esc(s):
    return s.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:").replace("%", "\\%")

def caption_filters(v):
    lines = v["hook"].split("|")
    size = fit_font(lines, SAFE_W - 56)
    font = ImageFont.truetype(FONT, size)
    line_h = int(size * 1.22)
    text_w = max(font.getbbox(l)[2] for l in lines)
    box_w, box_h = text_w + 56, line_h * len(lines) + 36
    box_x = SAFE_CX - box_w // 2
    if v["caption"] == "top":
        box_y = SAFE["top"]
    else:                                                # lower third
        box_y = SUB_Y - 56 - box_h
    assert box_y >= SAFE["top"] and box_y + box_h <= H - SAFE["bottom_ui"], v["id"]
    assert box_x >= SAFE["left"] and box_x + box_w <= W - SAFE["right_rail"], v["id"]
    vf = [f"drawbox=x={box_x}:y={box_y}:w={box_w}:h={box_h}:color=black@0.44:t=fill"]
    for i, line in enumerate(lines):
        y = box_y + 18 + i * line_h
        vf.append(f"drawtext=fontfile={FONT}:text='{esc(line)}':fontsize={size}"
                  f":fontcolor=white:borderw=3:bordercolor=black@0.65"
                  f":x={SAFE_CX}-text_w/2:y={y}")
    sub = "   ".join(" ".join(w) for w in v["sub"].split())  # letterspaced sub
    sub_size = fit_font([sub], SAFE_W - 130, start=40, min_size=26)
    vf.append(f"drawtext=fontfile={FONT}:text='{esc(sub)}':fontsize={sub_size}"
              f":fontcolor=white@0.94:borderw=2:bordercolor=black@0.65"
              f":x={SAFE_CX}-text_w/2:y={SUB_Y}")
    return vf, dict(hook_fontsize=size, hook_box=[box_x, box_y, box_w, box_h],
                    sub_y=SUB_Y, safe=SAFE)

# ================================================================ video chain
def video_filter(v, src_dur, out_dur):
    ramp = v["ramp"]
    assert abs(sum(f for f, _ in ramp) - 1.0) < 1e-6, v["id"]
    parts, labels = [], []
    if len(ramp) == 1 and ramp[0][1] == 1.0:
        chain_in = "[0:v]"
        parts.append(f"[0:v]null[v0]")
    else:
        parts.append(f"[0:v]split={len(ramp)}" + "".join(f"[s{i}]" for i in range(len(ramp))))
        pos = 0.0
        for i, (frac, speed) in enumerate(ramp):
            seg = frac * src_dur
            parts.append(f"[s{i}]trim=start={pos:.4f}:end={pos + seg:.4f},"
                         f"setpts=(PTS-STARTPTS)/{speed},fps={FPS}[v{i}]")
            pos += seg
        parts.append("".join(f"[v{i}]" for i in range(len(ramp)))
                     + f"concat=n={len(ramp)}:v=1:a=0[v0]")
    fx, fy = v["focal"]
    if "zoom" in v:                                      # animated punch-in
        z0, z1 = v["zoom"]
        frames = int(out_dur * FPS)
        parts.append(
            f"[v0]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"scale={2 * W}:{2 * H},"
            f"zoompan=z='{z0}+({z1}-{z0})*on/{frames}'"
            f":x='iw*{fx}-(iw/zoom/2)':y='ih*{fy}-(ih/zoom/2)'"
            f":d=1:s={W}x{H}:fps={FPS}[v1]")
    elif v.get("punch", 1.0) > 1.0:                     # static punch + pan
        p = v["punch"]; dx, dy = v.get("pan", (0.0, 0.0))
        sw, sh = int(W * p / 2) * 2, int(H * p / 2) * 2
        x0 = min(max(fx * sw - W / 2, 0), sw - W)
        y0 = min(max(fy * sh - H / 2, 0), sh - H)
        x1 = min(max((fx + dx) * sw - W / 2, 0), sw - W)
        y1 = min(max((fy + dy) * sh - H / 2, 0), sh - H)
        parts.append(
            f"[v0]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"scale={sw}:{sh},"
            f"crop={W}:{H}:x='{x0:.1f}+({x1 - x0:.1f})*min(t/{out_dur:.3f},1)'"
            f":y='{y0:.1f}+({y1 - y0:.1f})*min(t/{out_dur:.3f},1)'[v1]")
    else:
        parts.append(f"[v0]scale={W}:{H}:force_original_aspect_ratio=increase,"
                     f"crop={W}:{H}[v1]")
    cap, cap_info = caption_filters(v)
    bright = 0.09 if v["hero"] in ("noir","envelope","return") else 0.0
    parts.append(f"[v1]eq=brightness={bright}:contrast=1.05:saturation=1.12,vignette=PI/5,"
                 + ",".join(cap)
                 + f",fade=t=out:st={out_dur - 0.30:.3f}:d=0.30,format=yuv420p[vout]")
    return ";".join(parts), cap_info

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(" ".join(cmd[:6]) + " ...\n" + r.stderr[-1200:])
    return r

def ffprobe(path):
    r = run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
             "-of", "json", path])
    return json.loads(r.stdout)

def video_stream_ok(probe, dur, fps=30):
    """(ok, video_duration, nb_frames) from the VIDEO stream alone.
    Format duration is satisfied by the audio track, so it must never
    be the only duration check (freeze defect, audit 2026-12-30 #5)."""
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    vdur = float(vs.get("duration") or 0)
    frames = int(vs.get("nb_frames") or 0)
    ok = abs(vdur - dur) < 0.15 and frames >= int(round(dur * fps)) - 1
    return ok, vdur, frames

def build(v):
    hero = HERO_SOURCES[v["hero"]]
    src = os.path.join(ROOT, hero["path"])
    if not os.path.exists(src):
        raise FileNotFoundError(f"{v['id']}: hero source missing: {src} "
                                f"(placeholder swap target: {hero['swap_with']})")
    out_dur = v["target_dur"]
    src_dur = out_dur / sum(frac / speed for frac, speed in v["ramp"])
    wav = os.path.join(AUDIO_OUT, f"xsx-b2-{v['id']}-sound.wav")
    write_wav(wav, synth_mix(v, out_dur))
    meas = loudnorm_measure(wav)
    vf, cap_info = video_filter(v, src_dur, out_dur)
    out = os.path.join(OUT, f"xsx-b2-{v['id']}.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if hero["loop"]:
        cmd += ["-stream_loop", "-1"]
    cmd += ["-ss", str(hero["start"]), "-t", f"{src_dur:.4f}", "-i", src,
            "-i", wav, "-filter_complex", vf,
            "-map", "[vout]", "-map", "1:a",
            "-af", loudnorm_filter(meas),
            "-t", f"{out_dur:.3f}", "-r", str(FPS),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
            "-movflags", "+faststart", out]
    run(cmd)
    # verify finished file; one correction pass (audio re-encode) if it misses
    final = loudnorm_measure(out)
    corrected = False
    for _attempt in range(2):
        if abs(final["input_i"] - TARGET_I) <= 0.7 and final["input_tp"] <= TARGET_TP:
            break
        tmp = out + ".fix.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", out, "-map", "0:v", "-map", "0:a",
             "-c:v", "copy", "-af", loudnorm_filter(final),
             "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
             "-movflags", "+faststart", tmp])
        os.replace(tmp, out)
        final = loudnorm_measure(out)
        corrected = True
    poster = os.path.join(OUT, f"xsx-b2-{v['id']}-poster.png")
    run(["ffmpeg", "-y", "-v", "error", "-ss", "1.2", "-i", out,
         "-frames:v", "1", poster])
    probe = ffprobe(out)
    video_ok, video_dur, video_frames = video_stream_ok(probe, out_dur)
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    aus = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    checks = dict(
        resolution=(vs["width"], vs["height"]) == (W, H),
        fps=abs(eval(vs["avg_frame_rate"]) - FPS) < 0.1,
        duration=abs(float(probe["format"]["duration"]) - out_dur) < 0.15,
        video_duration=abs(video_dur - out_dur) < 0.15,
        video_frames=video_frames >= int(round(out_dur * FPS)) - 1,
        audio=aus["codec_name"] == "aac" and int(aus["sample_rate"]) == SR
              and aus["channels"] == 2,
        loudness=abs(final["input_i"] - TARGET_I) <= 1.0,
        true_peak=final["input_tp"] <= TARGET_TP,
    )
    rec = dict(id=v["id"], file=os.path.basename(out), hero=v["hero"],
               hero_placeholder=hero["placeholder"], hero_path=hero["path"],
               swap_with=hero["swap_with"] if hero["placeholder"] else None,
               hook=v["hook"], caption=v["caption"], caption_info=cap_info,
               punch=v.get("punch"), zoom=v.get("zoom"), focal=v["focal"],
               pan=v.get("pan"), ramp=v["ramp"],
               src_dur=round(src_dur, 3), out_dur=out_dur,
               duration=float(probe["format"]["duration"]),
               video_duration=video_dur, video_frames=video_frames,
               sound=[list(s) for s in v["sound"]],
               sound_wav=os.path.relpath(wav, OUT),
               loudnorm_pre={k: meas[k] for k in ("input_i", "input_tp", "input_lra")},
               loudnorm_final={k: final[k] for k in ("input_i", "input_tp", "input_lra")},
               loudnorm_corrected=corrected,
               size_bytes=os.path.getsize(out), sha256=sha,
               poster=os.path.basename(poster), checks=checks,
               pass_all=all(checks.values()), ffprobe=probe)
    print(f"{v['id']:16s} {rec['size_bytes']/1e6:5.2f}MB  "
          f"I={final['input_i']:.2f} LUFS  TP={final['input_tp']:.2f} dBTP  "
          f"{'PASS' if rec['pass_all'] else 'FAIL ' + str([k for k, ok in checks.items() if not ok])}")
    return rec

# ================================================================ QC sheet
def qc_sheet(records, path, safe_overlay=False):
    cols, tw = 5, 390
    th = round(tw * H / W)                               # 693
    label_h = 58
    rows = math.ceil(len(records) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * (th + label_h)), (18, 18, 20))
    draw = ImageDraw.Draw(sheet)
    f_id = ImageFont.truetype(FONT, 18)
    f_sub = ImageFont.truetype(FONT, 14)
    def clip(text, font, max_w=tw - 16):
        while text and font.getbbox(text)[2] > max_w:
            text = text[:-1]
        return text
    for i, rec in enumerate(records):
        x, y = (i % cols) * tw, (i // cols) * (th + label_h)
        im = Image.open(os.path.join(OUT, rec["poster"])).resize((tw, th))
        sheet.paste(im, (x, y))
        if safe_overlay:
            d = ImageDraw.Draw(sheet)
            s = tw / W
            d.rectangle([x, y, x + tw, y + SAFE["top"] * s], outline=(255, 70, 70), width=2)
            d.rectangle([x + (W - SAFE["right_rail"]) * s, y, x + tw, y + th],
                        outline=(255, 70, 70), width=2)
            d.rectangle([x, y + (H - SAFE["bottom_ui"]) * s, x + tw, y + th],
                        outline=(255, 70, 70), width=2)
            bx, by, bw, bh = rec["caption_info"]["hook_box"]
            d.rectangle([x + bx * s, y + by * s, x + (bx + bw) * s, y + (by + bh) * s],
                        outline=(80, 255, 140), width=2)
        move = (f"zoom {rec['zoom'][0]}->{rec['zoom'][1]}" if rec["zoom"]
                else f"punch {rec['punch'] or 1.0}x")
        snd = "+".join(s[0] for s in rec["sound"])
        draw.text((x + 8, y + th + 7),
                  clip(f"{rec['id']}  {snd}", f_id),
                  font=f_id, fill=(255, 255, 255))
        draw.text((x + 8, y + th + 33),
                  clip(f"{move} cap:{rec['caption']} "
                       f"I={rec['loudnorm_final']['input_i']:.1f} "
                       f"TP={rec['loudnorm_final']['input_tp']:.1f}", f_sub),
                  font=f_sub, fill=(170, 180, 190))
    sheet.save(path)
    print("QC sheet:", path, sheet.size)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="substring filter on variant id")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--qc-only", action="store_true",
                    help="regenerate QC sheets from verification.json, no render")
    args = ap.parse_args()
    variants = [v for v in VARIANTS if args.only in v["id"]]
    if args.list:
        for v in variants:
            print(v["id"], v["hero"], v["hook"])
        return
    os.makedirs(AUDIO_OUT, exist_ok=True)
    placeholders = sorted({v["hero"] for v in variants
                           if HERO_SOURCES[v["hero"]]["placeholder"]})
    if placeholders:
        print("WARNING placeholder hero sources in use (swap before publish):",
              ", ".join(placeholders))
    ver_path = os.path.join(OUT, "verification.json")
    if args.qc_only:
        records = json.load(open(ver_path))["variants"]
    else:
        records = [build(v) for v in variants]
        if args.only and os.path.exists(ver_path):   # merge partial rebuild
            old = {r["id"]: r for r in json.load(open(ver_path))["variants"]}
            old.update({r["id"]: r for r in records})
            records = [old[k] for k in sorted(old)]
    qc_sheet(records, os.path.join(OUT, "xsx-shorts-batch2-phone390.png"))
    qc_sheet(records, os.path.join(OUT, "xsx-shorts-batch2-phone390-safearea.png"),
             safe_overlay=True)
    # From the final (possibly merged) records, not the selected
    # variants: a partial --only rebuild must not clear placeholders
    # still present in merged records (audit 2026-12-30 finding 3).
    placeholders = sorted({r["hero"] for r in records
                           if r.get("hero_placeholder")})
    doc = dict(batch=2, target=dict(lufs=TARGET_I, true_peak_max=TARGET_TP,
                                     resolution=[W, H], fps=FPS),
               safe_area=SAFE, placeholder_heroes=placeholders,
               variants=records,
               all_pass=all(r["pass_all"] for r in records))
    with open(os.path.join(OUT, "verification.json"), "w") as fh:
        json.dump(doc, fh, indent=2)
    print(f"{len(records)} variants, all_pass={doc['all_pass']}, "
          f"verification.json written")
    if not doc["all_pass"]:
        sys.exit(1)

if __name__ == "__main__":
    main()
