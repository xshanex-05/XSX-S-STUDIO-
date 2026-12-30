"""Audio-driven lip-sync timeline (XSX Studio, Phase F).

Real signal analysis of a WAV file -- stdlib only (`wave`, `struct`,
`math`, `json`, `argparse`).  No numpy, no ASR, no external model.

Method, per 40 ms frame (configurable):
  * RMS envelope + peak + dBFS
  * zero-crossing rate (fricative / brightness proxy)
  * spectral proxy: Goertzel power at log-spaced bins
    (100 Hz .. 7 kHz), summarised as an energy-weighted centroid
    and low/mid/high band shares
  * adaptive voicing gate: noise floor = 10th-percentile frame RMS,
    gate = max(absolute floor, min(2.5x noise floor, 8% of the
    95th-percentile frame RMS)) -- the cap stops the gate eating
    quiet vowels when a take contains little true silence
  * mouth-shape heuristic from (openness, centroid, ZCR):
        silence / very low, long gap      -> REST
        silence / very low, short gap
          flanked by voiced frames        -> MBP  (M/B/P closure)
        low centroid, low openness        -> U    (rounded, small)
        low centroid, higher openness     -> O    (rounded, open)
        mid centroid, high openness       -> A    (open jaw)
        mid-high centroid                 -> E    (spread, mid)
        high centroid / high ZCR          -> I    (spread, narrow;
                                                   also fricative-ish)
  * isolated one-frame vowel flips flanked by the same shape are
    removed; MBP closures are never smoothed away.

Honest limits: this is an envelope/spectrum heuristic, NOT phoneme
recognition and NOT forced alignment.  It cannot tell /m/ from a
pause, or /u/ from a dark /o/, without help.  The optional text
hint (`--text`, English graphemes + Burmese script) supplies the
shape sequence and the audio only gates *when* the mouth is open
vs closed -- hints are spread evenly over voiced frames, which is
a rough timing guess, not alignment.  Judge it on a real owner
voice take at phone size before trusting it in a talking short;
synthetic-tone unit tests prove the plumbing, not the acting.

Shape names match the studio viseme set where possible
(REST/A/E/I/O/U/MBP; cf. animation/dialogue_timing.py, which uses
lowercase rest/MBP/A/E/I/O/U/FV for the code-engine head).

CLI:
    python3 -m audio.lipsync voice.wav -o timeline.json
    python3 audio/lipsync.py voice.wav --text "မင်္ဂလာပါ hello"
    python3 audio/lipsync.py voice.wav --frame-ms 40 --summary
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import wave
from dataclasses import dataclass

SHAPES = ("REST", "A", "E", "I", "O", "U", "MBP")

# Renderer-facing targets per shape (0..1).  jaw_open mirrors the
# dialogue_timing VISEME_JAW scale; round/width let a puppet or
# replacement-face picker distinguish O/U from E/I at equal jaw.
SHAPE_PARAMS = {
    "REST": dict(jaw_open=0.0, lip_round=0.0, lip_width=0.45),
    "MBP":  dict(jaw_open=0.0, lip_round=0.0, lip_width=0.40),
    "A":    dict(jaw_open=0.85, lip_round=0.10, lip_width=0.55),
    "E":    dict(jaw_open=0.35, lip_round=0.0, lip_width=0.80),
    "I":    dict(jaw_open=0.22, lip_round=0.0, lip_width=0.95),
    "O":    dict(jaw_open=0.62, lip_round=0.85, lip_width=0.35),
    "U":    dict(jaw_open=0.22, lip_round=1.0, lip_width=0.25),
}

# Log-spaced (~x1.25) so an off-bin tone still lands energy in
# neighbouring bins; frames are Hann-windowed before Goertzel or
# rectangular leakage makes the centroid meaningless.
GOERTZEL_BINS_HZ = tuple(int(round(100 * 1.25 ** i)) for i in range(20))


# ------------------------------------------------------------------ WAV
@dataclass
class WavData:
    samples: list          # mono float in [-1, 1]
    sample_rate: int
    channels: int
    sampwidth: int

    @property
    def duration(self) -> float:
        return len(self.samples) / self.sample_rate if self.sample_rate else 0.0


def load_wav(path: str) -> WavData:
    """Load PCM WAV (8/16/24/32-bit, any channel count -> mono mix)."""
    with wave.open(path, "rb") as w:
        channels, width = w.getnchannels(), w.getsampwidth()
        rate, n = w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:        # unsigned 8-bit
        vals = [(b - 128) / 128.0 for b in raw]
    elif width == 2:
        vals = [v / 32768.0 for v in struct.unpack("<%dh" % (len(raw) // 2), raw)]
    elif width == 3:
        vals = []
        for i in range(0, len(raw) - 2, 3):
            v = raw[i] | (raw[i + 1] << 8) | (raw[i + 2] << 16)
            if v & 0x800000:
                v -= 1 << 24
            vals.append(v / 8388608.0)
    elif width == 4:
        vals = [v / 2147483648.0
                for v in struct.unpack("<%di" % (len(raw) // 4), raw)]
    else:
        raise ValueError(f"unsupported WAV sample width: {width} bytes")
    if channels > 1:
        vals = [sum(vals[i:i + channels]) / channels
                for i in range(0, len(vals) - channels + 1, channels)]
    return WavData(vals, rate, channels, width)


# ------------------------------------------------------- phoneme hints
# English grapheme -> shape.  Digraphs checked first.  Rough by
# design: a hint for shape *order*, never a pronunciation claim.
EN_HINTS = {
    "oo": "U", "ou": "O", "ow": "O", "ee": "I", "ea": "I", "ie": "I",
    "ai": "E", "ay": "E", "oa": "O", "au": "O", "aw": "O", "oi": "O",
    "a": "A", "e": "E", "i": "I", "o": "O", "u": "U", "y": "I",
    "m": "MBP", "b": "MBP", "p": "MBP", "w": "U",
    "f": "I", "v": "I", "s": "I", "z": "I", "t": "E", "d": "E",
    "n": "E", "l": "E", "r": "E", "k": "A", "g": "A", "h": "A",
    "c": "A", "j": "U",
}
# Burmese script -> shape.  Labial consonants close the mouth;
# vowel signs carry the visible shape.  (မ/ပ/ဖ/ဗ/ဘ = m/p/ph/b/bh,
# ာ/ာ = -a, ေ = e-, ိ/ီ = -i/-ii, ု/ူ = -u/-uu, ော/ော = -aw,
# ဲ = -ai, ွ = -wa glide -> U, ဝ = wa -> U.)
MY_HINTS = {
    "မ": "MBP", "ပ": "MBP", "ဖ": "MBP", "ဗ": "MBP", "ဘ": "MBP",
    "ာ": "A", "ါ": "A", "ေ": "E", "ိ": "I", "ီ": "I",
    "ု": "U", "ူ": "U", "ော": "O", "ဲ": "E",
    "ွ": "U", "ဝ": "U", "အ": "A", "ဣ": "I", "ဤ": "I",
    "ဥ": "U", "ဦ": "U", "ဧ": "E", "ဩ": "O", "ဪ": "O",
}


def text_to_hints(text: str) -> list:
    """Ordered [{token, shape, lang}] hints from EN + Burmese text."""
    hints, i, low = [], 0, text.lower()
    while i < len(text):
        two = text[i:i + 2]
        if two in MY_HINTS:                       # Burmese digraph ော
            hints.append(dict(token=two, shape=MY_HINTS[two], lang="my"))
            i += 2
        elif text[i] in MY_HINTS:
            hints.append(dict(token=text[i], shape=MY_HINTS[text[i]], lang="my"))
            i += 1
        elif low[i:i + 2] in EN_HINTS:
            hints.append(dict(token=low[i:i + 2],
                              shape=EN_HINTS[low[i:i + 2]], lang="en"))
            i += 2
        elif low[i] in EN_HINTS:
            hints.append(dict(token=low[i], shape=EN_HINTS[low[i]], lang="en"))
            i += 1
        else:
            i += 1                                # spaces/punct/other
    return hints


# ------------------------------------------------------------ analysis
def _goertzel_power(samples, rate, freq):
    n = len(samples)
    if n == 0 or freq >= rate / 2:
        return 0.0
    w = 2 * math.pi * freq / rate
    coeff, cw = 2 * math.cos(w), math.cos(w)
    s0 = s1 = s2 = 0.0
    for x in samples:                             # Hann-ish: plain rect
        s0 = x + coeff * s1 - s2                  # is fine for a proxy
        s2, s1 = s1, s0
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return max(power, 0.0) / (n * n)


def _percentile(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    k = min(len(sorted_vals) - 1, max(0, int(q * len(sorted_vals))))
    return sorted_vals[k]


def _classify_voiced(openness, centroid, zcr):
    if zcr > 0.25 and centroid > 3000:
        return "I"                                # fricative-ish
    if centroid < 550:
        return "U" if openness < 0.55 else "O"
    if centroid < 950:
        return "O" if openness < 0.70 else "A"
    if centroid < 2000:
        return "A" if openness > 0.60 else "E"
    if centroid < 3200:
        return "E" if openness > 0.55 else "I"
    return "I"


def analyze(wav: WavData, frame_ms: float = 40.0, text: str | None = None,
            source: str = "") -> dict:
    """Return the JSON-serialisable lip-sync timeline dict."""
    rate = wav.sample_rate
    frame_len = max(1, int(round(rate * frame_ms / 1000.0)))
    bins = [f for f in GOERTZEL_BINS_HZ if f < rate / 2] or [100]
    raw_frames = []
    for start in range(0, len(wav.samples), frame_len):
        seg = wav.samples[start:start + frame_len]
        if not seg:
            break
        rms = math.sqrt(sum(x * x for x in seg) / len(seg))
        peak = max(abs(x) for x in seg)
        zcr = (sum(1 for a, b in zip(seg, seg[1:]) if (a < 0) != (b < 0))
               / max(1, len(seg) - 1))
        m = len(seg)
        # Pre-emphasis (spectral proxy only, envelope untouched):
        # without it the ~100-200 Hz fundamental swamps formant
        # energy and every voiced frame classifies as O/U.
        emph = [seg[0]] + [seg[i] - 0.97 * seg[i - 1] for i in range(1, m)]
        windowed = [x * (0.5 - 0.5 * math.cos(2 * math.pi * i / max(1, m - 1)))
                    for i, x in enumerate(emph)]
        powers = [_goertzel_power(windowed, rate, f) for f in bins]
        total = sum(powers)
        # Magnitude-weighted centroid: power weighting lets the
        # voice fundamental drag every vowel down into O/U.
        mags = [math.sqrt(p) for p in powers]
        centroid = (sum(f * m for f, m in zip(bins, mags)) / sum(mags)
                    if total > 0 else 0.0)
        band = lambda lo, hi: (sum(p for f, p in zip(bins, powers)
                                   if lo <= f < hi) / total if total else 0.0)
        raw_frames.append(dict(
            t=round(start / rate, 4), dur=round(len(seg) / rate, 4),
            rms=rms, peak=peak, zcr=zcr, centroid=centroid,
            low=band(0, 650), mid=band(650, 2500), high=band(2500, 1e9)))

    rms_sorted = sorted(f["rms"] for f in raw_frames)
    noise_floor = _percentile(rms_sorted, 0.10)
    peak_rms = _percentile(rms_sorted, 0.95)
    gate = max(0.006, min(noise_floor * 2.5, peak_rms * 0.08))

    for f in raw_frames:
        f["voiced"] = f["rms"] > gate
        db = 20 * math.log10(f["rms"]) if f["rms"] > 0 else -120.0
        f["dbfs"] = db
        f["openness"] = min(1.0, max(0.0, (db + 45.0) / 35.0))
        f["shape"] = (_classify_voiced(f["openness"], f["centroid"], f["zcr"])
                      if f["voiced"] else "REST")
        f["source"] = "audio"

    # Short low gaps flanked by voiced frames = M/B/P closure;
    # long gaps stay REST.  (<=3 frames = <=120 ms at 40 ms.)
    n = len(raw_frames)
    i = 0
    while i < n:
        if raw_frames[i]["voiced"]:
            i += 1
            continue
        j = i
        while j < n and not raw_frames[j]["voiced"]:
            j += 1
        if 0 < i and j < n and (j - i) <= 3:
            for k in range(i, j):
                raw_frames[k]["shape"] = "MBP"
        i = j

    # Optional text hints: shape order from text, timing gated by
    # audio.  Voiced frames are split evenly among hints; closures
    # and rests from the audio always win.
    hints = text_to_hints(text) if text else []
    if hints:
        voiced_idx = [k for k, f in enumerate(raw_frames) if f["voiced"]]
        for pos, k in enumerate(voiced_idx):
            h = hints[min(len(hints) - 1,
                          pos * len(hints) // max(1, len(voiced_idx)))]
            raw_frames[k]["shape"] = h["shape"]
            raw_frames[k]["source"] = "text_hint+audio_gate"
            raw_frames[k]["hint_token"] = h["token"]

    # De-flutter: isolated 1-frame vowel flip between identical
    # shapes.  Never touches REST/MBP closures.
    for k in range(1, n - 1):
        a, b, c = (raw_frames[k - 1]["shape"], raw_frames[k]["shape"],
                   raw_frames[k + 1]["shape"])
        if a == c and b not in (a, "REST", "MBP"):
            raw_frames[k]["shape"] = a

    frames = []
    for f in raw_frames:
        p = SHAPE_PARAMS[f["shape"]]
        # Jaw follows the envelope inside the shape's ceiling, so a
        # quiet "A" does not open as wide as a shouted one.
        jaw = p["jaw_open"] * (0.35 + 0.65 * f["openness"]) if f["voiced"] else 0.0
        frames.append(dict(
            t=f["t"], dur=f["dur"], shape=f["shape"], voiced=f["voiced"],
            jaw_open=round(jaw, 3), lip_round=p["lip_round"],
            lip_width=p["lip_width"], rms=round(f["rms"], 5),
            dbfs=round(f["dbfs"], 2), peak=round(f["peak"], 5),
            zcr=round(f["zcr"], 4), centroid_hz=round(f["centroid"], 1),
            band_low=round(f["low"], 3), band_mid=round(f["mid"], 3),
            band_high=round(f["high"], 3), openness=round(f["openness"], 3),
            source=f["source"],
            **({"hint_token": f["hint_token"]} if "hint_token" in f else {})))

    segments = []
    for fr in frames:
        if segments and segments[-1]["shape"] == fr["shape"]:
            segments[-1]["end"] = round(fr["t"] + fr["dur"], 4)
            segments[-1]["frames"] += 1
        else:
            segments.append(dict(shape=fr["shape"], start=fr["t"],
                                 end=round(fr["t"] + fr["dur"], 4), frames=1))
    counts = {s: sum(1 for fr in frames if fr["shape"] == s) for s in SHAPES}
    return dict(
        format="xsx-lipsync/1", source=source, sample_rate=rate,
        channels=wav.channels, duration_s=round(wav.duration, 4),
        frame_ms=frame_ms, gate_rms=round(gate, 5),
        noise_floor_rms=round(noise_floor, 5),
        method=("40ms RMS envelope + ZCR + Goertzel spectral-centroid "
                "proxy; heuristic shape map; silence/low -> REST, "
                "short flanked gap -> MBP closure"
                + ("; text hints gate shape order" if hints else "")),
        limitations=("Heuristic, not phoneme recognition or forced "
                     "alignment. Validate on a real owner voice take "
                     "at phone size; synthetic tests prove plumbing "
                     "only."),
        hints=hints, shape_frame_counts=counts,
        segments=segments, frames=frames)


def shape_at(timeline: dict, t: float) -> dict | None:
    """Frame dict active at time t (seconds), or None outside."""
    for fr in timeline["frames"]:
        if fr["t"] <= t < fr["t"] + fr["dur"]:
            return fr
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audio-driven lip-sync timeline")
    ap.add_argument("wav", help="input PCM WAV")
    ap.add_argument("-o", "--out", help="output JSON (default: stdout)")
    ap.add_argument("--frame-ms", type=float, default=40.0)
    ap.add_argument("--text", help="optional EN/Burmese hint text")
    ap.add_argument("--text-file", help="read hint text from file (UTF-8)")
    ap.add_argument("--summary", action="store_true",
                    help="print counts/segments only, no per-frame JSON")
    args = ap.parse_args(argv)
    text = args.text
    if args.text_file:
        with open(args.text_file, encoding="utf-8") as fh:
            text = fh.read().strip()
    timeline = analyze(load_wav(args.wav), frame_ms=args.frame_ms,
                       text=text, source=args.wav)
    if args.summary:
        print(json.dumps({k: timeline[k] for k in
                          ("source", "duration_s", "frame_ms", "gate_rms",
                           "shape_frame_counts", "segments", "limitations")},
                         ensure_ascii=False, indent=2))
        return 0
    payload = json.dumps(timeline, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        print(f"{args.out}: {len(timeline['frames'])} frames, "
              f"{len(timeline['segments'])} segments, "
              f"counts={timeline['shape_frame_counts']}")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
