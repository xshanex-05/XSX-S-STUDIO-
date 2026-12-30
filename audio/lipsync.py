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
        first ~80 ms of a pause after
          speech (configurable)           -> CLOSED (mouth shuts,
                                                   then relaxes to REST)
        silence / very low, short gap
          flanked by voiced frames        -> MBP  (M/B/P closure)
        low centroid, low openness        -> U    (rounded, small)
        low centroid, higher openness     -> O    (rounded, open)
        mid centroid, high openness       -> A    (open jaw)
        mid-high centroid                 -> E    (spread, mid)
        high centroid / high ZCR          -> I    (spread, narrow;
                                                   also fricative-ish)
  * short vowel segments (< min_hold_ms, default 80 ms) are absorbed
    into a voiced neighbour; MBP/CLOSED/FV beats are never absorbed
    or smoothed away.
  * coarticulation: jaw/round/width are kernel-smoothed over
    +/- coarticulation_ms (default 60 ms) across voiced frames only,
    and each frame carries normalised `weights` over neighbouring
    shapes for blending.  Closures stay hard: jaw 0, weight 1.
  * offset_ms shifts the whole timeline (positive = mouth later)
    to line up against picture / a trimmed take.

Honest limits: this is an envelope/spectrum heuristic, NOT phoneme
recognition and NOT forced alignment.  It cannot tell /m/ from a
pause, or /u/ from a dark /o/, without help.  The optional text
hint (`--text`, English graphemes + Burmese script clusters) or
ARPAbet list (`--phonemes "M AH N ..."`) supplies the shape
sequence and the audio only gates *when* the mouth is open vs
closed -- hints are spread evenly over voiced frames, which is a
rough timing guess, not alignment.  Judge it on a real owner voice
take at phone size before trusting it in a talking short;
synthetic-tone unit tests prove the plumbing, not the acting.
Every timeline carries ``audio_verified: false`` until that review
exists; nothing in this module can set it true.

Shape names match the studio viseme set
(REST/CLOSED/MBP/A/E/I/O/U/FV; cf. animation/dialogue_timing.py,
which uses lowercase rest/closed/MBP/A/E/I/O/U/FV for the
code-engine head).  audio/lipsync_blender.py adapts a timeline to
blender/handmade_system.py ReplacementFaces schedules.

CLI:
    python3 -m audio.lipsync voice.wav -o timeline.json
    python3 audio/lipsync.py voice.wav --text "မင်္ဂလာပါ hello"
    python3 audio/lipsync.py voice.wav --phonemes "HH AH L OW"
    python3 audio/lipsync.py voice.wav --frame-ms 40 --offset-ms -40
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import wave
from dataclasses import dataclass

SHAPES = ("REST", "CLOSED", "MBP", "A", "E", "I", "O", "U", "FV")

# Shapes whose jaw is forced shut and which coarticulation /
# min-hold smoothing must never soften or absorb.
CLOSURE_SHAPES = frozenset(("REST", "CLOSED", "MBP"))
# Vowel shapes eligible for min-hold absorption (FV is a readable
# consonant beat, closures are beats; neither is ever absorbed).
_VOWEL_SHAPES = frozenset(("A", "E", "I", "O", "U"))

# Renderer-facing targets per shape (0..1).  jaw_open mirrors the
# dialogue_timing VISEME_JAW scale; round/width let a puppet or
# replacement-face picker distinguish O/U from E/I at equal jaw.
SHAPE_PARAMS = {
    "REST":   dict(jaw_open=0.0, lip_round=0.0, lip_width=0.45),
    "CLOSED": dict(jaw_open=0.0, lip_round=0.0, lip_width=0.42),
    "MBP":    dict(jaw_open=0.0, lip_round=0.0, lip_width=0.40),
    "A":      dict(jaw_open=0.85, lip_round=0.10, lip_width=0.55),
    "E":      dict(jaw_open=0.35, lip_round=0.0, lip_width=0.80),
    "I":      dict(jaw_open=0.22, lip_round=0.0, lip_width=0.95),
    "O":      dict(jaw_open=0.62, lip_round=0.85, lip_width=0.35),
    "U":      dict(jaw_open=0.22, lip_round=1.0, lip_width=0.25),
    "FV":     dict(jaw_open=0.18, lip_round=0.0, lip_width=0.70),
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
    "sh": "U", "ch": "U", "th": "I", "ph": "FV", "ng": "E",
    "qu": "U", "wh": "U",
    "a": "A", "e": "E", "i": "I", "o": "O", "u": "U", "y": "I",
    "m": "MBP", "b": "MBP", "p": "MBP", "w": "U",
    "f": "FV", "v": "FV", "s": "I", "z": "I", "t": "E", "d": "E",
    "n": "E", "l": "E", "r": "E", "k": "A", "g": "A", "h": "A",
    "c": "A", "j": "U", "x": "E",
}

# ARPAbet phoneme -> shape tuple (diphthongs expand to two beats).
# Mirrors animation/dialogue_timing.py's viseme choices so a hint
# list means the same mouth in both systems.  Q = checked/glottal
# closure (romanised Burmese codas); SIL/PAU/SP/_ = pause.
PHONEME_TO_SHAPES = {
    "AA": ("A",), "AE": ("A",), "AH": ("A",), "AO": ("O",),
    "EH": ("E",), "ER": ("E",), "IH": ("I",), "IY": ("I",),
    "UH": ("U",), "UW": ("U",),
    "AW": ("A", "U"), "AY": ("A", "I"), "EY": ("E", "I"),
    "OW": ("O", "U"), "OY": ("O", "I"),
    "P": ("MBP",), "B": ("MBP",), "M": ("MBP",),
    "F": ("FV",), "V": ("FV",), "W": ("U",),
    "TH": ("I",), "DH": ("I",), "S": ("I",), "Z": ("I",),
    "SH": ("U",), "ZH": ("U",), "CH": ("U",), "JH": ("U",),
    "T": ("E",), "D": ("E",), "K": ("E",), "G": ("E",),
    "N": ("E",), "NG": ("E",), "L": ("E",), "R": ("O",),
    "Y": ("I",), "HH": ("A",), "Q": ("CLOSED",),
    "SIL": ("REST",), "PAU": ("REST",), "SP": ("REST",),
    "_": ("REST",),
}


def phonemes_to_hints(phonemes) -> list:
    """ARPAbet tokens (str or iterable) -> [{token, shape, lang}].

    Stress digits are stripped (AH0 -> AH).  Unknown tokens raise
    ValueError rather than being silently dropped: a typo in a
    hand-written phoneme list should surface before rendering.
    """
    tokens = phonemes.split() if isinstance(phonemes, str) else list(phonemes)
    hints, unknown = [], []
    for raw in tokens:
        tok = str(raw).strip().strip(",.!?;:").upper().rstrip("012")
        if not tok:
            continue
        if tok not in PHONEME_TO_SHAPES:
            unknown.append(raw)
            continue
        for shape in PHONEME_TO_SHAPES[tok]:
            hints.append(dict(token=tok, shape=shape, lang="phoneme"))
    if unknown:
        raise ValueError(
            "unknown phoneme token(s): %s (ARPAbet expected, e.g. "
            "'HH AH L OW'; use --text for Burmese/English script)"
            % ", ".join(str(u) for u in unknown))
    return hints


# Burmese script -> shape, parsed by grapheme cluster (onset +
# medials + vowel sign), not per codepoint: a bare consonant carries
# its inherent -a vowel, so က is A and ကာ is still one A, while a
# labial onset keeps its closure beat (မာ -> MBP, A).  A consonant
# killed by asat (်) is a coda: MBP for labials, CLOSED otherwise
# (မနက် -> MBP A A CLOSED).  Vowel signs: ာ/ါ -a, ေ e-, ိ/ီ -i/-ii,
# ု/ူ -u/-uu, ို -o, ော/ော -aw, ဲ -ai.  Medial ွ is a -wa glide (U);
# ျ/ြ/ှ barely change the visible mouth and are folded in.  This is
# still a rough order hint, not a Burmese phonemizer: stacked
# consonants, tone and nasalisation are not modelled.
_MY_LABIALS = frozenset("မပဖဗဘ")          # m p ph b bh
_MY_INDEPENDENT = {                        # independent vowels
    "ဣ": "I", "ဤ": "I", "ဥ": "U", "ဦ": "U",
    "ဧ": "E", "ဩ": "O", "ဪ": "O",
}
_MY_VOWEL_SIGNS = {                        # longest match first;
    "ို": "O",                            # ို -o (U+102D U+102F)
    "ော": "O", "ေါ": "O",                # ော/ေါ -aw
    "ာ": "A", "ါ": "A", "ေ": "E", "ိ": "I", "ီ": "I",
    "ု": "U", "ူ": "U", "ဲ": "E",
}
_MY_MEDIALS = frozenset("ျြွှ")            # ျ ြ ွ ှ
_MY_WA_MEDIAL = "ွ"
_MY_ASAT = "်"                             # kills the vowel (coda)
_MY_VIRAMA = "္"                           # stacks next consonant
_MY_TONES = frozenset("့းံ")               # ့ း ံ (tone/anusvara)


def _is_my_consonant(ch: str) -> bool:
    return "က" <= ch <= "အ"                # U+1000..U+1021


def _my_cluster_hints(text: str, i: int):
    """Parse one Burmese cluster at i -> (hints, next_index)."""
    base = text[i]
    j = i + 1
    # Stacked consonants (င်္ဂ etc.): consume virama + consonant pairs;
    # the visible mouth is the syllable vowel, handled below.
    while j + 1 < len(text) and text[j] == _MY_VIRAMA \
            and _is_my_consonant(text[j + 1]):
        j += 2
    medials = ""
    while j < len(text) and text[j] in _MY_MEDIALS:
        medials += text[j]
        j += 1
    # Coda check: asat may follow a tone mark (သင့် = င + ့ + ်).
    k = j
    while k < len(text) and text[k] in _MY_TONES:
        k += 1
    if k < len(text) and text[k] == _MY_ASAT:
        # Coda consonant: mouth shuts, no vowel beat.
        shape = "MBP" if base in _MY_LABIALS else "CLOSED"
        return [dict(token=text[i:k + 1], shape=shape, lang="my")], k + 1
    vowel, vlen = None, 0
    for sign in sorted(_MY_VOWEL_SIGNS, key=len, reverse=True):
        if text.startswith(sign, j):
            vowel, vlen = _MY_VOWEL_SIGNS[sign], len(sign)
            break
    j += vlen
    while j < len(text) and text[j] in _MY_TONES:
        j += 1
    token = text[i:j]
    hints = []
    if base in _MY_LABIALS:
        hints.append(dict(token=token, shape="MBP", lang="my"))
    elif base == "ဝ":                      # wa onset: rounded glide
        hints.append(dict(token=token, shape="U", lang="my"))
    if _MY_WA_MEDIAL in medials and vowel not in ("U", "O"):
        hints.append(dict(token=token, shape="U", lang="my"))
    # Vowel sign shape, or inherent -a when there is no sign.  A wa
    # onset with inherent vowel is just U (ဝ alone), not U+A.
    if vowel is not None:
        hints.append(dict(token=token, shape=vowel, lang="my"))
    elif base != "ဝ" or medials:
        hints.append(dict(token=token, shape="A", lang="my"))
    return hints, j


def text_to_hints(text: str) -> list:
    """Ordered [{token, shape, lang}] hints from EN + Burmese text."""
    hints, i, low = [], 0, text.lower()
    while i < len(text):
        ch = text[i]
        if ch in _MY_INDEPENDENT:
            hints.append(dict(token=ch, shape=_MY_INDEPENDENT[ch],
                              lang="my"))
            i += 1
        elif _is_my_consonant(ch):
            cluster, i = _my_cluster_hints(text, i)
            hints.extend(cluster)
        elif ch in _MY_VOWEL_SIGNS or ch == _MY_WA_MEDIAL:
            # Orphan vowel sign / medial (malformed or split input):
            # keep the old per-codepoint behaviour as a fallback.
            shape = _MY_VOWEL_SIGNS.get(ch, "U")
            hints.append(dict(token=ch, shape=shape, lang="my"))
            i += 1
        elif low[i:i + 2] in EN_HINTS:
            hints.append(dict(token=low[i:i + 2],
                              shape=EN_HINTS[low[i:i + 2]], lang="en"))
            i += 2
        elif low[i] in EN_HINTS:
            hints.append(dict(token=low[i], shape=EN_HINTS[low[i]],
                              lang="en"))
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
            source: str = "", *, phonemes=None, offset_ms: float = 0.0,
            coarticulation_ms: float = 60.0, closure_max_ms: float = 120.0,
            silence_closure_ms: float = 80.0,
            min_hold_ms: float = 80.0) -> dict:
    """Return the JSON-serialisable lip-sync timeline dict.

    offset_ms: shift every frame/segment time (positive = mouth
        later than the audio; use to line up against picture).
    coarticulation_ms: half-window for jaw/round/width smoothing
        and per-frame shape `weights` (0 = hard per-frame shapes).
    closure_max_ms: longest flanked low gap still read as an MBP
        closure instead of a pause.
    silence_closure_ms: after speech, this much of a longer pause
        is CLOSED before relaxing to REST (0 = straight to REST).
    min_hold_ms: vowel segments shorter than this are absorbed
        into a voiced neighbour (closures/FV are never absorbed).
    phonemes: ARPAbet string/list hint, alternative to `text`.
    """
    if frame_ms <= 0:
        raise ValueError("frame_ms must be > 0")
    for name, val in (("coarticulation_ms", coarticulation_ms),
                      ("closure_max_ms", closure_max_ms),
                      ("silence_closure_ms", silence_closure_ms),
                      ("min_hold_ms", min_hold_ms)):
        if val < 0 or not math.isfinite(val):
            raise ValueError(f"{name} must be a finite number >= 0")
    if not math.isfinite(offset_ms):
        raise ValueError("offset_ms must be finite")
    if text and phonemes:
        raise ValueError("pass text or phonemes, not both")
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

    # Silence handling.  Short low gap flanked by voiced frames =
    # M/B/P closure.  Longer pause after speech: mouth shuts
    # (CLOSED for silence_closure_ms) then relaxes to REST; leading
    # silence is plain REST (nothing to close from).
    n = len(raw_frames)
    i = 0
    while i < n:
        if raw_frames[i]["voiced"]:
            i += 1
            continue
        j = i
        while j < n and not raw_frames[j]["voiced"]:
            j += 1
        gap_ms = sum(raw_frames[k]["dur"] for k in range(i, j)) * 1000.0
        if 0 < i and j < n and gap_ms <= closure_max_ms:
            for k in range(i, j):
                raw_frames[k]["shape"] = "MBP"
        elif i > 0 and silence_closure_ms > 0:
            shut = 0.0
            for k in range(i, j):
                if shut >= silence_closure_ms:
                    break
                raw_frames[k]["shape"] = "CLOSED"
                shut += raw_frames[k]["dur"] * 1000.0
        i = j

    # Optional hints: shape order from text/phonemes, timing gated
    # by audio.  Voiced frames are split evenly among hints;
    # closures and rests from the audio always win.
    if phonemes:
        hints = phonemes_to_hints(phonemes)
    elif text:
        hints = text_to_hints(text)
    else:
        hints = []
    if hints:
        voiced_idx = [k for k, f in enumerate(raw_frames) if f["voiced"]]
        for pos, k in enumerate(voiced_idx):
            h = hints[min(len(hints) - 1,
                          pos * len(hints) // max(1, len(voiced_idx)))]
            raw_frames[k]["shape"] = h["shape"]
            raw_frames[k]["source"] = "text_hint+audio_gate"
            raw_frames[k]["hint_token"] = h["token"]

    # Min-hold de-flutter: a vowel segment shorter than
    # min_hold_ms is absorbed into the previous voiced shape (or
    # the next, at the start).  Closures and FV are readable beats
    # and are never absorbed; a short vowel flanked only by
    # closures/silence is kept (it may be a real short syllable).
    if min_hold_ms > 0 and n:
        shapes = [f["shape"] for f in raw_frames]
        absorbed = list(shapes)
        i = 0
        while i < n:
            j = i
            while j < n and shapes[j] == shapes[i]:
                j += 1
            dur_ms = sum(raw_frames[k]["dur"]
                         for k in range(i, j)) * 1000.0
            if shapes[i] in _VOWEL_SHAPES and dur_ms < min_hold_ms:
                prev = shapes[i - 1] if i > 0 else None
                nxt = shapes[j] if j < n else None
                donor = None
                if prev is not None and prev not in CLOSURE_SHAPES:
                    donor = prev
                elif nxt is not None and nxt not in CLOSURE_SHAPES:
                    donor = nxt
                if donor is not None:
                    for k in range(i, j):
                        absorbed[k] = donor
            i = j
        for f, shape in zip(raw_frames, absorbed):
            f["shape"] = shape

    # Per-frame renderer params, then coarticulation smoothing.
    # Jaw follows the envelope inside the shape's ceiling, so a
    # quiet "A" does not open as wide as a shouted one.  Smoothing
    # blends voiced non-closure frames with a triangular kernel;
    # closure frames neither give nor receive blend, so an MBP /
    # CLOSED beat stays a hard shut mouth.
    raw_params = []
    for f in raw_frames:
        p = SHAPE_PARAMS[f["shape"]]
        jaw = (p["jaw_open"] * (0.35 + 0.65 * f["openness"])
               if f["voiced"] and f["shape"] not in CLOSURE_SHAPES
               else 0.0)
        raw_params.append((jaw, p["lip_round"], p["lip_width"]))
    radius = int(round(coarticulation_ms / frame_ms)) \
        if coarticulation_ms > 0 else 0
    smooth_params, frame_weights = [], []
    for idx, f in enumerate(raw_frames):
        if radius == 0 or f["shape"] in CLOSURE_SHAPES or not f["voiced"]:
            smooth_params.append(raw_params[idx])
            frame_weights.append({f["shape"]: 1.0})
            continue
        acc = [0.0, 0.0, 0.0]
        weights = {}
        total_w = 0.0
        for k in range(max(0, idx - radius), min(n, idx + radius + 1)):
            g = raw_frames[k]
            if not g["voiced"] or g["shape"] in CLOSURE_SHAPES:
                continue
            w = 1.0 / (1.0 + abs(k - idx))
            total_w += w
            weights[g["shape"]] = weights.get(g["shape"], 0.0) + w
            for a in range(3):
                acc[a] += w * raw_params[k][a]
        if total_w == 0:                  # isolated voiced frame
            smooth_params.append(raw_params[idx])
            frame_weights.append({f["shape"]: 1.0})
            continue
        smooth_params.append(tuple(a / total_w for a in acc))
        frame_weights.append({s: round(w / total_w, 3)
                              for s, w in sorted(weights.items())})

    offset_s = offset_ms / 1000.0
    frames = []
    for f, (jaw, lip_round, lip_width), weights in zip(
            raw_frames, smooth_params, frame_weights):
        frames.append(dict(
            t=round(f["t"] + offset_s, 4), dur=f["dur"],
            shape=f["shape"], voiced=f["voiced"],
            jaw_open=round(jaw, 3), lip_round=round(lip_round, 3),
            lip_width=round(lip_width, 3), weights=weights,
            rms=round(f["rms"], 5),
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
            segments[-1]["_jaw_sum"] += fr["jaw_open"]
        else:
            segments.append(dict(shape=fr["shape"], start=fr["t"],
                                 end=round(fr["t"] + fr["dur"], 4),
                                 frames=1, _jaw_sum=fr["jaw_open"]))
    for seg in segments:
        seg["mean_jaw_open"] = round(seg.pop("_jaw_sum") / seg["frames"], 3)
    counts = {s: sum(1 for fr in frames if fr["shape"] == s) for s in SHAPES}
    config = dict(frame_ms=frame_ms, offset_ms=offset_ms,
                  coarticulation_ms=coarticulation_ms,
                  closure_max_ms=closure_max_ms,
                  silence_closure_ms=silence_closure_ms,
                  min_hold_ms=min_hold_ms,
                  hint_source=("phonemes" if phonemes else
                               "text" if text else None))
    return dict(
        format="xsx-lipsync/1", source=source, sample_rate=rate,
        channels=wav.channels, duration_s=round(wav.duration, 4),
        frame_ms=frame_ms, offset_ms=offset_ms, config=config,
        gate_rms=round(gate, 5),
        noise_floor_rms=round(noise_floor, 5),
        audio_verified=False,
        method=("%gms RMS envelope + ZCR + Goertzel spectral-centroid "
                "proxy; heuristic shape map; short flanked gap -> MBP "
                "closure, pause after speech -> CLOSED then REST; "
                "coarticulation smoothing over voiced frames only"
                % frame_ms
                + ("; hint shape order gated by audio" if hints else "")),
        limitations=("Heuristic, not phoneme recognition or forced "
                     "alignment. Validate on a real owner voice take "
                     "at phone size; synthetic tests prove plumbing "
                     "only. audio_verified stays false until then."),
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
    ap.add_argument("--phonemes",
                    help="optional ARPAbet hint list, e.g. 'HH AH L OW'")
    ap.add_argument("--offset-ms", type=float, default=0.0,
                    help="shift timeline; positive = mouth later")
    ap.add_argument("--coarticulation-ms", type=float, default=60.0,
                    help="smoothing half-window (0 = hard shapes)")
    ap.add_argument("--closure-max-ms", type=float, default=120.0,
                    help="longest flanked gap read as MBP closure")
    ap.add_argument("--silence-closure-ms", type=float, default=80.0,
                    help="CLOSED beat at the start of a pause (0=off)")
    ap.add_argument("--min-hold-ms", type=float, default=80.0,
                    help="absorb vowel segments shorter than this")
    ap.add_argument("--summary", action="store_true",
                    help="print counts/segments only, no per-frame JSON")
    args = ap.parse_args(argv)
    text = args.text
    if args.text_file:
        with open(args.text_file, encoding="utf-8") as fh:
            text = fh.read().strip()
    try:
        timeline = analyze(
            load_wav(args.wav), frame_ms=args.frame_ms, text=text,
            phonemes=args.phonemes, source=args.wav,
            offset_ms=args.offset_ms,
            coarticulation_ms=args.coarticulation_ms,
            closure_max_ms=args.closure_max_ms,
            silence_closure_ms=args.silence_closure_ms,
            min_hold_ms=args.min_hold_ms)
    except ValueError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2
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
