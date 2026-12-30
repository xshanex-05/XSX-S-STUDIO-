"""Audio-timed dialogue system (XSX Studio cycle 3, workstream D).

Script / phoneme list -> viseme timing, optionally warped onto the
speech regions of a real narration wav.  Procedural only: no voice
generation, no cloning, no external audio, no ASR.

Viseme names match ``character/head3d.py`` VISEMES exactly:
    rest, closed, MBP, A, E, I, O, U, FV
so a timeline can drive ``head3d.compose(expression, viseme, vis_w=w)``
directly, and ``DialogueTimeline.dialogue_track()`` emits the legacy
``[(time, viseme), ...]`` list that ``animation.head3d_motion`` uses.

Quick start
-----------
>>> tl = build_timeline([
...     {"text": "The city never sleeps.",
...      "phonemes": "DH AH0 S IH1 T IY0 N EH1 V ER0 S L IY1 P S"},
...     "But tonight, it blinked.",          # grapheme fallback
...     {"text": "ma-ga-lar-bar", "lang": "my-roman"},
... ], fps=24)
>>> tl.viseme_at(0.42)        # (viseme, weight, jaw_open)
>>> tl.frames()               # per-frame dominant viseme + weights
>>> tl2, report = align_to_wav(tl, "narration.wav")   # optional

Input lines may be:
  * a plain string                -> grapheme fallback (English)
  * {"text": ..., "phonemes": "ARPAbet tokens"}   (stress digits ok,
    per-token duration override "AA1:0.20", pauses "_" / "SIL" / "PAU",
    punctuation tokens "," "." "!" "?" "...")
  * {"text": "hy-phen-a-ted", "lang": "my-roman"}  romanised Burmese
    syllables (hyphenate or space-separate syllables; see
    ``romanised_burmese_to_phonemes``)
  * any dict may carry "start" (absolute seconds) and "speaker".
A bare list of phoneme tokens is also accepted as one line.

Known limits (honest): the grapheme fallback is a rough English
letter-to-sound guesser, and romanised-Burmese handling is a syllable
parser, NOT a Burmese phonemizer.  There is no ASR / forced alignment:
wav alignment warps whole phrases onto detected speech spans, it does
not recognise words.  For hero lines, hand-write the phoneme list.
"""
from __future__ import annotations

import json
import math
import re
import wave
from dataclasses import dataclass, field

import numpy as np

# ------------------------------------------------------------ visemes
# Jaw targets mirror character/head3d.py VISEMES jaw_drop values.
VISEME_JAW = {
    "rest": 0.0, "closed": 0.0, "MBP": 0.0,
    "A": 0.85, "E": 0.35, "I": 0.22, "O": 0.62, "U": 0.22, "FV": 0.18,
}
VISEMES = tuple(VISEME_JAW)

# ------------------------------------------------------------ phonemes
# ARPAbet -> (viseme, class, base seconds, peak weight).
# Diphthongs expand to two viseme sub-segments (see DIPHTHONGS).
_PHON = {
    # vowels
    "AA": ("A", "vowel", 0.115, 1.0), "AE": ("A", "vowel", 0.110, 1.0),
    "AH": ("A", "vowel", 0.095, 0.95), "AO": ("O", "vowel", 0.115, 1.0),
    "EH": ("E", "vowel", 0.100, 0.95), "ER": ("E", "vowel", 0.110, 0.9),
    "IH": ("I", "vowel", 0.085, 0.9), "IY": ("I", "vowel", 0.105, 0.95),
    "UH": ("U", "vowel", 0.090, 0.9), "UW": ("U", "vowel", 0.110, 0.95),
    # closures / labials: the shapes an audience actually reads
    "P": ("MBP", "plosive", 0.075, 1.0), "B": ("MBP", "plosive", 0.070, 1.0),
    "M": ("MBP", "nasal", 0.085, 1.0),
    "F": ("FV", "fricative", 0.090, 0.9), "V": ("FV", "fricative", 0.080, 0.9),
    "W": ("U", "glide", 0.075, 0.85),
    # teeth / tongue shapes -> I or E at reduced weight (coarticulated)
    "TH": ("I", "fricative", 0.085, 0.7), "DH": ("I", "fricative", 0.070, 0.65),
    "S": ("I", "fricative", 0.095, 0.7), "Z": ("I", "fricative", 0.085, 0.65),
    "SH": ("U", "fricative", 0.100, 0.7), "ZH": ("U", "fricative", 0.090, 0.65),
    "CH": ("U", "affricate", 0.110, 0.75), "JH": ("U", "affricate", 0.100, 0.7),
    "T": ("E", "plosive", 0.065, 0.6), "D": ("E", "plosive", 0.060, 0.55),
    "K": ("E", "plosive", 0.070, 0.55), "G": ("E", "plosive", 0.065, 0.5),
    "N": ("E", "nasal", 0.075, 0.7), "NG": ("E", "nasal", 0.085, 0.65),
    "L": ("E", "liquid", 0.070, 0.65), "R": ("O", "liquid", 0.075, 0.6),
    "Y": ("I", "glide", 0.065, 0.7), "HH": ("A", "fricative", 0.050, 0.4),
    # checked-syllable / glottal closure (romanised Burmese codas)
    "Q": ("closed", "closure", 0.070, 0.9),
}
DIPHTHONGS = {  # phoneme -> ((viseme, share), (viseme, share))
    "AW": (("A", 0.55), ("U", 0.45)), "AY": (("A", 0.55), ("I", 0.45)),
    "EY": (("E", 0.6), ("I", 0.4)), "OW": (("O", 0.6), ("U", 0.4)),
    "OY": (("O", 0.55), ("I", 0.45)),
}
_DIPH_DUR = 0.165
PAUSE_TOKENS = {"_": 0.16, "SIL": 0.25, "PAU": 0.25, "SP": 0.12}
PUNCT_PAUSE = {",": 0.18, ";": 0.22, ":": 0.22, ".": 0.38, "!": 0.38,
               "?": 0.42, "...": 0.55, "…": 0.55, "—": 0.30, "-": 0.10}
_VOWELS = {p for p, v in _PHON.items() if v[1] == "vowel"} | set(DIPHTHONGS)


@dataclass
class Segment:
    t_start: float
    t_end: float
    viseme: str
    weight: float = 1.0          # peak dominance 0..1
    phoneme: str = ""
    word: str = ""
    speaker: str = ""

    @property
    def duration(self):
        return max(0.0, self.t_end - self.t_start)

    @property
    def jaw_open(self):
        return VISEME_JAW[self.viseme] * self.weight

    def as_tuple(self):
        return (round(self.t_start, 4), round(self.t_end, 4),
                self.viseme, round(self.weight, 3))

    def to_dict(self):
        return {"t_start": round(self.t_start, 4),
                "t_end": round(self.t_end, 4), "viseme": self.viseme,
                "weight": round(self.weight, 3),
                "jaw_open": round(self.jaw_open, 3),
                "phoneme": self.phoneme, "word": self.word,
                "speaker": self.speaker}


def _smoothstep(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


# ------------------------------------------------- grapheme fallback: EN
_EN_DIGRAPHS = [
    ("tch", ["CH"]), ("dge", ["JH"]), ("sh", ["SH"]), ("ch", ["CH"]),
    ("th", ["TH"]), ("ph", ["F"]), ("ng", ["NG"]), ("ck", ["K"]),
    ("qu", ["K", "W"]), ("wh", ["W"]), ("gh", []),
    ("ee", ["IY"]), ("ea", ["IY"]), ("oo", ["UW"]), ("ou", ["AW"]),
    ("ow", ["AW"]), ("ai", ["EY"]), ("ay", ["EY"]), ("oa", ["OW"]),
    ("oi", ["OY"]), ("oy", ["OY"]), ("au", ["AO"]), ("aw", ["AO"]),
    ("ei", ["EY"]), ("ie", ["AY"]), ("ue", ["UW"]), ("eu", ["Y", "UW"]),
    ("er", ["ER"]), ("ar", ["AA", "R"]), ("or", ["AO", "R"]),
    ("ir", ["ER"]), ("ur", ["ER"]),
]
_EN_SINGLE = {"a": "AE", "e": "EH", "i": "IH", "o": "AA", "u": "AH",
              "b": "B", "d": "D", "f": "F", "h": "HH", "j": "JH",
              "k": "K", "l": "L", "m": "M", "n": "N", "p": "P",
              "r": "R", "s": "S", "t": "T", "v": "V", "w": "W",
              "z": "Z"}
_MAGIC_E = {"a": "EY", "e": "IY", "i": "AY", "o": "OW", "u": "UW"}


def english_word_to_phonemes(word):
    """Rough letter-to-sound guess.  Wrong on irregular words by
    design; hand-write phonemes for hero lines."""
    w = re.sub(r"[^a-z']", "", word.lower()).replace("'", "")
    if not w:
        return []
    magic = None
    m = re.match(r"^(.*?)([aeiou])([^aeiou])e$", w)
    if m and len(w) > 3 and not w.endswith(("ee", "ye", "oe")):
        magic = (len(m.group(1)), _MAGIC_E[m.group(2)])
        w = w[:-1]                                   # drop silent e
    out, i = [], 0
    while i < len(w):
        if magic and i == magic[0]:
            out.append(magic[1]); i += 1; continue
        for dig, phs in _EN_DIGRAPHS:
            if w.startswith(dig, i):
                out.extend(phs); i += len(dig); break
        else:
            c = w[i]
            if c == "c":
                out.append("S" if i + 1 < len(w) and w[i + 1] in "eiy"
                           else "K")
            elif c == "g":
                out.append("JH" if i + 1 < len(w) and w[i + 1] in "ei"
                           else "G")
            elif c == "n" and i + 1 < len(w) and w[i + 1] in "kg":
                out.append("NG")
            elif c == "x":
                out.extend(["K", "S"])
            elif c == "y":
                out.append("Y" if i == 0 else "IY")
            elif c in _EN_SINGLE:
                if not (out and i > 0 and w[i - 1] == c
                        and c not in "aeiou"):
                    out.append(_EN_SINGLE[c])       # collapse doubles
            i += 1
    return out


# --------------------------------------- grapheme fallback: romanised MY
# Onset clusters first (longest match wins).  Burmese "th/ph/kh" are
# aspirated stops, not English fricatives, so they map to T/P/K.
_MY_ONSETS = [
    ("hng", ["NG"]), ("hny", ["N"]), ("kh", ["K"]), ("gh", ["G"]),
    ("ng", ["NG"]), ("ny", ["N"]), ("th", ["T"]), ("dh", ["D"]),
    ("ph", ["P"]), ("bh", ["B"]), ("sh", ["SH"]), ("ch", ["CH"]),
    ("jh", ["JH"]), ("hl", ["L"]), ("hm", ["M"]), ("hn", ["N"]),
    ("hr", ["R"]), ("hw", ["W"]),
    ("ky", ["K", "Y"]), ("gy", ["G", "Y"]), ("py", ["P", "Y"]),
    ("by", ["B", "Y"]), ("my", ["M", "Y"]), ("ty", ["T", "Y"]),
    ("dy", ["D", "Y"]), ("kw", ["K", "W"]), ("gw", ["G", "W"]),
    ("pw", ["P", "W"]), ("bw", ["B", "W"]), ("mw", ["M", "W"]),
    ("tw", ["T", "W"]), ("dw", ["D", "W"]), ("nw", ["N", "W"]),
    ("k", ["K"]), ("g", ["G"]), ("c", ["S"]), ("s", ["S"]),
    ("z", ["Z"]), ("t", ["T"]), ("d", ["D"]), ("n", ["N"]),
    ("p", ["P"]), ("b", ["B"]), ("m", ["M"]), ("y", ["Y"]),
    ("r", ["R"]), ("l", ["L"]), ("w", ["W"]), ("h", ["HH"]),
]
_MY_NUCLEI = [  # longest first; aa/ee/oo spellings are long vowels
    ("aung", ["AW", "NG"]), ("ain", ["AY", "N"]), ("ein", ["EY", "N"]),
    ("oun", ["OW", "N"]), ("aa", ["AA"]), ("ee", ["IY"]),
    ("ii", ["IY"]), ("oo", ["UW"]), ("uu", ["UW"]), ("ei", ["EY"]),
    ("ai", ["AY"]), ("au", ["AW"]), ("aw", ["AO"]), ("ou", ["OW"]),
    ("ar", ["AA"]), ("or", ["AO"]),  # lar/bar/kar = long a
    ("a", ["AH"]), ("e", ["EH"]), ("i", ["IH"]), ("o", ["AO"]),
    ("u", ["UH"]),
]
_MY_CODAS = {"ng": "NG", "n": "N", "m": "M",
             "t": "Q", "k": "Q", "p": "Q", "'": "Q"}  # checked -> closure


def romanised_burmese_syllable(syllable):
    """One romanised Burmese syllable -> ARPAbet-ish phoneme list.

    Accepts common spellings (ma-ga-lar, kyaung, thein, hma...).
    Tone digits / ':' length marks are stripped (tone does not change
    the viseme much); a trailing -t/-k/-p is a checked syllable and
    becomes a glottal closure.  This is a spelling parser, not a
    phonemizer: unhyphenated multi-syllable words will mis-split."""
    s = re.sub(r"[0-9:]", "", syllable.strip().lower())
    if not s:
        return []
    out, i = [], 0
    for onset, phs in _MY_ONSETS:
        if s.startswith(onset, i):
            # don't eat the 'n' of a bare nasal syllable etc.
            out.extend(phs); i += len(onset); break
    for nuc, phs in _MY_NUCLEI:
        if s.startswith(nuc, i):
            out.extend(phs); i += len(nuc); break
    else:
        if i < len(s) and s[i] in "aeiou":
            out.append("AH"); i += 1
    rest = s[i:]
    if rest in _MY_CODAS:
        out.append(_MY_CODAS[rest])
    elif rest:  # unknown tail: keep any nasal/closure letters found
        for tail in ("ng", "n", "m", "t", "k", "p"):
            if rest.endswith(tail):
                out.append(_MY_CODAS[tail]); break
    return out


def romanised_burmese_to_phonemes(text):
    """Hyphen/space separated syllables -> phoneme list."""
    out = []
    for syl in re.split(r"[\s\-]+", text.strip()):
        if syl:
            out.extend(romanised_burmese_syllable(syl))
    return out


# ------------------------------------------------- Burmese Unicode
# H5: actual Myanmar-script input (not only romanised).  This is a
# grapheme-cluster viseme parser, NOT a phonemizer: onset consonant
# class + vowel sign + asat coda are enough to drive readable mouth
# shapes (labial closure, round vowels, open vowels).  Tone marks
# (့ း) and medials (ျ ြ) barely change the viseme and are folded in.
_MY_ONSET = {
    "က": "K", "ခ": "K", "ဂ": "G", "ဃ": "G", "င": "NG",
    "စ": "S", "ဆ": "S", "ဇ": "Z", "ဈ": "Z", "ည": "Y",
    "ဋ": "T", "ဌ": "T", "ဍ": "D", "ဎ": "D", "ဏ": "N",
    "တ": "T", "ထ": "T", "ဒ": "D", "ဓ": "D", "န": "N",
    "ပ": "P", "ဖ": "P", "ဗ": "B", "ဘ": "B", "မ": "M",
    "ယ": "Y", "ရ": "R", "လ": "L", "ဝ": "W",
    "သ": "TH", "ဟ": "HH", "ဠ": "L", "အ": None,
    "ဥ": "UH", "ဦ": "UW", "ဧ": "EH", "ဩ": "AO", "ဪ": "AO",
}
_MY_VOWEL_SIGN = {
    "ာ": "AA", "ါ": "AA", "ိ": "IH", "ီ": "IY",
    "ု": "UH", "ူ": "UW", "ေ": "EH", "ဲ": "EH",
    "ော": "AO", "ော်": "AO", "ို": "OW", "ိုး": "OW",
    "ွ": "W", "ှ": None, "ျ": "Y", "ြ": "Y",
}
_MY_CODA = {  # consonant + asat (်): checked/nasal coda
    "က": "Q", "ခ": "Q", "ဂ": "Q", "စ": "Q", "တ": "Q", "ပ": "Q",
    "င": "NG", "ည": "N", "ဏ": "N", "န": "N", "မ": "M",
}
_MY_CONSONANTS = set(_MY_ONSET)


def burmese_unicode_to_phonemes(text):
    """Myanmar-script text -> ARPAbet-ish phoneme list for visemes.

    Scans grapheme clusters: onset consonant, optional medials,
    vowel sign (default inherent AH), optional coda consonant+asat,
    anusvara (ံ) nasalises, visarga/tone dots ignored.  Punctuation
    ၊ ။ map to pause tokens.  Approximation for mouth shapes only.
    """
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "၊,":
            out.append(","); i += 1; continue
        if ch in "။.":
            out.append("."); i += 1; continue
        if ch.isspace():
            i += 1; continue
        if ch not in _MY_CONSONANTS:
            i += 1; continue
        # coda? consonant directly followed by asat, and we already
        # have a vowel in this syllable is handled by lookahead in
        # the main cluster parse below; a bare coda here means the
        # previous cluster ended -- emit closure/nasal.
        if i + 1 < n and text[i + 1] == "်":
            out.append(_MY_CODA.get(ch, "Q"))
            i += 2
            continue
        onset = _MY_ONSET.get(ch)
        i += 1
        # stacked consonant (္) -- skip stacker + stacked letter
        while i + 1 < n and text[i] == "္":
            i += 2
        # medials
        medial_w = False
        while i < n and text[i] in "ျြွှ":
            if text[i] == "ွ":
                medial_w = True
            i += 1
        # vowel sign (check two-char signs first: ော ို)
        vowel = None
        if i + 1 < n and text[i:i + 2] in _MY_VOWEL_SIGN:
            vowel = _MY_VOWEL_SIGN[text[i:i + 2]]
            i += 2
        elif i < n and text[i] in _MY_VOWEL_SIGN:
            vowel = _MY_VOWEL_SIGN[text[i]]
            i += 1
        # kinzi / anusvara / tone marks
        nasal = False
        while i < n and text[i] in "ံး့":
            if text[i] == "ံ":
                nasal = True
            i += 1
        if onset in ("UH", "UW", "EH", "AO"):  # independent vowel
            out.append(onset)
            continue
        if onset:
            out.append(onset)
        if medial_w and vowel is None:
            out.append("W")
        out.append(vowel if vowel else "AH")
        if nasal:
            out.append("NG")
        # coda: next consonant + asat belongs to this syllable
        if i + 1 < n and text[i] in _MY_CONSONANTS \
                and text[i + 1] == "်":
            out.append(_MY_CODA.get(text[i], "Q"))
            i += 2
            while i < n and text[i] in "း့":
                i += 1
    return out


def text_to_phonemes(text, lang="en"):
    """Words -> [(word, [phonemes]), ...] plus punctuation pauses
    returned as (punct, None)."""
    if lang in ("my-roman", "burmese-roman"):
        return [(text, romanised_burmese_to_phonemes(text))]
    if lang in ("my", "burmese") or any(
            "\u1000" <= c <= "\u109f" for c in text):
        # Myanmar script auto-detected (H5)
        return [(text, burmese_unicode_to_phonemes(text))]
    parts = re.findall(r"[A-Za-z']+|\.\.\.|[.,;:!?…—-]", text)
    out = []
    for p in parts:
        if p in PUNCT_PAUSE:
            out.append((p, None))
        else:
            out.append((p, english_word_to_phonemes(p)))
    return out


# ------------------------------------------------------------- timeline
class DialogueTimeline:
    """Timed viseme segments with coarticulation smoothing.

    ``viseme_at(t)`` -> (dominant_viseme, weight, jaw_open).
    ``weights_at(t)`` -> {viseme: weight} for blending several
    VISEMES targets; weights are raw coarticulation bumps, so they
    may sum above 1 mid-transition (normalise, or blend dominant
    over rest with the returned weight)."""

    def __init__(self, segments, fps=24, coarticulation=0.05,
                 envelope=None):
        self.segments = sorted(segments, key=lambda s: s.t_start)
        self.fps = fps
        self.coarticulation = coarticulation
        # envelope: (times np.array, normalised values) or None; when
        # set, jaw_open is scaled by local speech energy.
        self.envelope = envelope

    @property
    def duration(self):
        return max((s.t_end for s in self.segments), default=0.0)

    def _bump(self, seg, t):
        """Trapezoid coarticulation bump for one segment at time t.
        Closures (MBP/closed) attack fast so lips actually meet;
        vowels ease in/out over the coarticulation window."""
        if t < seg.t_start - self.coarticulation or \
                t > seg.t_end + self.coarticulation:
            return 0.0
        fast = seg.viseme in ("MBP", "closed", "FV")
        attack = 0.022 if fast else self.coarticulation
        release = 0.030 if fast else self.coarticulation
        attack = min(attack, max(seg.duration * 0.6, 0.012))
        release = min(release, max(seg.duration * 0.6, 0.012))
        rise = _smoothstep((t - (seg.t_start - attack * 0.5)) / attack)
        fall = 1.0 - _smoothstep(
            (t - (seg.t_end - release * 0.5)) / release)
        return seg.weight * min(rise, fall)

    def weights_at(self, t):
        w = {}
        for seg in self.segments:
            b = self._bump(seg, t)
            if b > 0.003:
                w[seg.viseme] = max(w.get(seg.viseme, 0.0), b)
        return w

    def _envelope_scale(self, t):
        if self.envelope is None:
            return 1.0
        times, vals = self.envelope
        if len(times) == 0 or t < times[0] or t > times[-1]:
            return 1.0
        v = float(np.interp(t, times, vals))
        return 0.35 + 0.65 * min(1.0, v * 1.6)

    def viseme_at(self, t):
        """(viseme, weight, jaw_open) at time t (seconds)."""
        w = self.weights_at(t)
        if not w:
            return ("rest", 0.0, 0.0)
        viseme, weight = max(w.items(), key=lambda kv: kv[1])
        total = sum(w.values())
        jaw = sum(VISEME_JAW[v] * x for v, x in w.items())
        jaw /= max(1.0, total)          # remainder blends toward rest
        jaw *= self._envelope_scale(t)
        return (viseme, round(min(weight, 1.0), 4), round(jaw, 4))

    def jaw_at(self, t):
        return self.viseme_at(t)[2]

    def frames(self, fps=None):
        """Per-frame sampler: [{frame, t, viseme, weight, jaw_open,
        weights}, ...] at fps (default: timeline fps)."""
        fps = fps or self.fps
        n = int(math.ceil(self.duration * fps)) + 1
        out = []
        for i in range(n):
            t = i / fps
            viseme, weight, jaw = self.viseme_at(t)
            out.append({"frame": i, "t": round(t, 4), "viseme": viseme,
                        "weight": weight, "jaw_open": jaw,
                        "weights": {k: round(v, 3) for k, v in
                                    self.weights_at(t).items()}})
        return out

    def dialogue_track(self):
        """Legacy [(time, viseme), ...] for head3d_motion.viseme_at."""
        track, last = [], None
        for seg in self.segments:
            if seg.viseme != last:
                track.append((round(seg.t_start, 4), seg.viseme))
                last = seg.viseme
        return track

    def segment_tuples(self):
        """[(t_start, t_end, viseme, weight), ...]"""
        return [s.as_tuple() for s in self.segments]

    def to_dict(self):
        return {"fps": self.fps, "duration": round(self.duration, 4),
                "coarticulation": self.coarticulation,
                "segments": [s.to_dict() for s in self.segments],
                "dialogue_track": self.dialogue_track()}

    def to_json(self, path=None, indent=2):
        text = json.dumps(self.to_dict(), indent=indent)
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")
        return text


def _phoneme_segments(phonemes, t, word, speaker, rate, final=False):
    """Phoneme tokens -> segments starting at t.  Returns (segs, t)."""
    segs = []
    toks = []
    for raw in phonemes:
        tok = str(raw).strip()
        if not tok:
            continue
        dur_override = None
        if ":" in tok:
            tok, _, d = tok.partition(":")
            try:
                dur_override = float(d)
            except ValueError:
                pass
        stress = None
        m = re.match(r"^([A-Za-z]+)([0-2])$", tok)
        if m:
            tok, stress = m.group(1), int(m.group(2))
        toks.append((tok.upper(), stress, dur_override))
    for idx, (tok, stress, dur_override) in enumerate(toks):
        if tok in PAUSE_TOKENS or tok in PUNCT_PAUSE:
            dur = dur_override or PAUSE_TOKENS.get(
                tok, PUNCT_PAUSE.get(tok, 0.2))
            segs.append(Segment(t, t + dur / rate,
                                "closed" if dur < 0.3 else "rest",
                                0.85, tok, word, speaker))
            t += dur / rate
            continue
        if tok in DIPHTHONGS:
            dur = dur_override or _DIPH_DUR
            if stress == 1:
                dur *= 1.2
            elif stress == 0:
                dur *= 0.8
            if final and idx == len(toks) - 1:
                dur *= 1.25
            dur /= rate
            cur = t
            for viseme, share in DIPHTHONGS[tok]:
                d = dur * share
                segs.append(Segment(cur, cur + d, viseme, 0.95,
                                    tok, word, speaker))
                cur += d
            t += dur
            continue
        if tok not in _PHON:
            raise ValueError(
                f"unknown phoneme token {tok!r} (word {word!r}); "
                f"known: {sorted(_PHON) + sorted(DIPHTHONGS)}")
        viseme, cls, dur, weight = _PHON[tok]
        dur = dur_override or dur
        if cls == "vowel":
            if stress == 1:
                dur *= 1.30; weight = 1.0
            elif stress == 0:
                dur *= 0.72; weight *= 0.85
            if final and idx == len(toks) - 1:
                dur *= 1.30            # phrase-final lengthening
        dur /= rate
        segs.append(Segment(t, t + dur, viseme, weight, tok, word,
                            speaker))
        t += dur
    return segs, t


def build_timeline(lines, fps=24, rate=1.0, coarticulation=0.05,
                   line_gap=0.28, word_gap=0.018):
    """Script lines -> DialogueTimeline (script timing only).

    rate > 1 speaks faster.  See module docstring for line formats."""
    if isinstance(lines, (str, dict)):
        lines = [lines]
    segments, t = [], 0.0
    for line in lines:
        if isinstance(line, (list, tuple)):      # bare phoneme list
            line = {"phonemes": list(line)}
        if isinstance(line, str):
            line = {"text": line}
        text = line.get("text", "")
        lang = line.get("lang", "en")
        speaker = line.get("speaker", "")
        if "start" in line:
            t = max(t, float(line["start"]))
        if line.get("phonemes"):
            ph = line["phonemes"]
            toks = ph.split() if isinstance(ph, str) else list(ph)
            # split punctuation glued to tokens, e.g. "S." / "S,"
            split = []
            for tok in toks:
                m = re.match(r"^(.*?)(\.\.\.|[.,;:!?])$", tok)
                if m and m.group(1):
                    split += [m.group(1), m.group(2)]
                else:
                    split.append(tok)
            segs, t = _phoneme_segments(split, t, text, speaker, rate,
                                        final=True)
            segments.extend(segs)
        else:
            words = text_to_phonemes(text, lang)
            spoken = [w for w in words if w[1]]
            for wi, (word, phs) in enumerate(words):
                if phs is None:                  # punctuation pause
                    dur = PUNCT_PAUSE[word] / rate
                    segments.append(Segment(
                        t, t + dur, "closed" if dur < 0.3 else "rest",
                        0.85, word, "", speaker))
                    t += dur
                    continue
                last = (word == spoken[-1][0]
                        and wi == len(words) - 1)
                segs, t = _phoneme_segments(phs, t, word, speaker,
                                            rate, final=last)
                segments.extend(segs)
                if wi < len(words) - 1 and words[wi + 1][1]:
                    t += word_gap / rate
        # line gap -> rest (unless the line already ends in a pause)
        if segments and segments[-1].viseme not in ("rest", "closed"):
            segments.append(Segment(t, t + line_gap / rate, "rest",
                                    0.8, "LINE_GAP", "", speaker))
            t += line_gap / rate
        elif segments:
            t = max(t, segments[-1].t_end)
    return DialogueTimeline(segments, fps=fps,
                            coarticulation=coarticulation)


# ------------------------------------------------------------ wav input
def read_wav(path):
    """Stdlib wave + numpy.  Returns (sample_rate, mono float32
    samples in -1..1).  PCM 8/16/24/32-bit, any channel count."""
    with wave.open(str(path), "rb") as wf:
        sr, n_ch, width, n = (wf.getframerate(), wf.getnchannels(),
                              wf.getsampwidth(), wf.getnframes())
        raw = wf.readframes(n)
    if width == 1:
        data = (np.frombuffer(raw, np.uint8).astype(np.float32)
                - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        data = v.astype(np.float32) / float(1 << 23)
    elif width == 4:
        data = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"unsupported wav sample width {width}")
    if n_ch > 1:
        data = data[:len(data) // n_ch * n_ch].reshape(-1, n_ch)
        data = data.mean(axis=1)
    return sr, np.ascontiguousarray(data, dtype=np.float32)


def amplitude_envelope(samples, sr, hop_ms=5.0, win_ms=20.0):
    """RMS envelope.  Returns (times, rms) with hop_ms spacing."""
    hop = max(1, int(sr * hop_ms / 1000.0))
    win = max(hop, int(sr * win_ms / 1000.0))
    if len(samples) < win:
        return np.array([0.0]), np.array(
            [float(np.sqrt(np.mean(samples ** 2))) if len(samples)
             else 0.0])
    sq = np.concatenate([[0.0], np.cumsum(samples.astype(np.float64) ** 2)])
    starts = np.arange(0, len(samples) - win + 1, hop)
    rms = np.sqrt(np.maximum(sq[starts + win] - sq[starts], 0.0) / win)
    times = (starts + win / 2.0) / sr
    if len(rms) >= 3:                       # light smoothing
        rms = np.convolve(rms, [0.25, 0.5, 0.25], mode="same")
    return times, rms


def detect_speech(samples, sr, min_span=0.06, merge_gap=0.12):
    """Energy-based speech segmentation + onset detection.

    Adaptive thresholds from the envelope noise floor (10th
    percentile) and
    peak (99th percentile), noise floor at the 10th percentile, hysteresis (high threshold finds speech,
    low threshold finds its true edges), short gaps merged, blips
    dropped.  Onsets are then refined by walking back from the
    high-threshold crossing to the local energy minimum / low
    crossing -- the energy-rise point.

    Returns {"spans": [(start, end), ...], "onsets": [...],
             "offsets": [...], "envelope": (times, rms),
             "noise_floor": f, "peak": f, "thresholds": (lo, hi)}.
    This is energy VAD, not ASR: breaths/clicks/music will fool it.
    """
    times, rms = amplitude_envelope(samples, sr, hop_ms=2.5,
                                    win_ms=12.0)
    if len(rms) == 0 or float(rms.max()) <= 1e-6:
        return {"spans": [], "onsets": [], "offsets": [],
                "envelope": (times, rms), "noise_floor": 0.0,
                "peak": 0.0, "thresholds": (0.0, 0.0)}
    # 10th percentile, not median: speech can fill >50% of a take,
    # which would put the "noise floor" inside the speech itself.
    noise = float(np.percentile(rms, 10))
    peak = float(np.percentile(rms, 99))
    noise = min(noise, 0.25 * peak)
    lo = noise + 0.06 * (peak - noise)
    hi = noise + 0.22 * (peak - noise)
    above_hi = rms >= hi
    regions, i = [], 0
    while i < len(rms):
        if above_hi[i]:
            j = i
            while j + 1 < len(rms) and (above_hi[j + 1]
                                        or rms[j + 1] >= lo):
                j += 1
                if not above_hi[j] and j + 1 < len(rms) \
                        and rms[j + 1] < lo:
                    break
            # expand edges to the low threshold (energy rise/fall)
            a = i
            while a > 0 and rms[a - 1] >= lo:
                a -= 1
            b = j
            while b + 1 < len(rms) and rms[b + 1] >= lo:
                b += 1
            regions.append([float(times[a]), float(times[b])])
            i = b + 1
        else:
            i += 1
    merged = []
    for span in regions:
        if merged and span[0] - merged[-1][1] <= merge_gap:
            merged[-1][1] = span[1]
        else:
            merged.append(list(span))
    spans = [(a, b) for a, b in merged if b - a >= min_span]
    return {"spans": spans,
            "onsets": [a for a, _ in spans],
            "offsets": [b for _, b in spans],
            "envelope": (times, rms),
            "noise_floor": noise, "peak": peak,
            "thresholds": (lo, hi)}


def _speech_groups(segments, pause_min=0.14):
    """Split segments into spoken phrases at long pauses."""
    groups, cur = [], []
    for seg in segments:
        if seg.viseme in ("rest", "closed") \
                and seg.duration >= pause_min:
            if cur:
                groups.append(cur); cur = []
        elif seg.viseme in ("rest", "closed") and not cur:
            continue                      # leading pause: drop
        else:
            cur.append(seg)
    if cur:
        groups.append(cur)
    # trailing short pause inside a group is not speech
    for g in groups:
        while g and g[-1].viseme in ("rest", "closed"):
            g.pop()
    return [g for g in groups if g]


def align_to_wav(timeline, wav_path=None, samples=None, sr=None,
                 use_envelope_jaw=True, closure=0.05):
    """Warp script timing onto detected speech spans of a wav.

    Phrase groups (split at script pauses >= 0.14 s) map 1:1 onto
    detected spans when counts match -- each phrase is linearly
    warped into its span, so onsets/offsets land exactly.  When
    counts differ, cumulative script speech time is mapped piecewise
    across the detected spans (silences skipped).  A short MBP
    closure is inserted in the silence just before each onset
    (unless the phrase already starts with MBP) and a "closed"
    segment after each offset; remaining silence becomes "rest".

    Returns (aligned DialogueTimeline, report dict).  With no speech
    detected the script timeline is returned unchanged and the
    report says so -- never silently pretend alignment happened.
    """
    if samples is None:
        if wav_path is None:
            raise ValueError("align_to_wav needs wav_path or samples+sr")
        sr, samples = read_wav(wav_path)
    det = detect_speech(samples, sr)
    spans = det["spans"]
    report = {"spans": [(round(a, 4), round(b, 4)) for a, b in spans],
              "onsets": [round(a, 4) for a in det["onsets"]],
              "noise_floor": round(det["noise_floor"], 5),
              "peak": round(det["peak"], 5),
              "method": "none", "aligned": False}
    if not spans:
        report["note"] = "no speech detected; script timing kept"
        return timeline, report
    groups = _speech_groups(timeline.segments)
    if not groups:
        report["note"] = "no spoken segments in script; kept as-is"
        return timeline, report

    def warp(seg, src0, src1, dst0, dst1):
        scale = (dst1 - dst0) / max(src1 - src0, 1e-6)
        return Segment(dst0 + (seg.t_start - src0) * scale,
                       dst0 + (seg.t_end - src0) * scale,
                       seg.viseme, seg.weight, seg.phoneme, seg.word,
                       seg.speaker)

    out = []
    if len(groups) == len(spans):
        report["method"] = "phrase-to-span warp"
        for group, (dst0, dst1) in zip(groups, spans):
            src0, src1 = group[0].t_start, group[-1].t_end
            out.extend(warp(s, src0, src1, dst0, dst1) for s in group)
    else:
        report["method"] = ("cumulative speech-time warp "
                            f"({len(groups)} phrases vs "
                            f"{len(spans)} spans)")
        flat = [s for g in groups for s in g]
        src0 = flat[0].t_start
        # cumulative spoken seconds at each segment edge
        edges, acc, prev_end = [], 0.0, src0
        for s in flat:
            acc += max(0.0, s.t_start - prev_end) * 0.0  # pauses skipped
            edges.append((acc, acc + s.duration))
            acc += s.duration
            prev_end = s.t_end
        total_src = acc
        span_lens = [b - a for a, b in spans]
        total_dst = sum(span_lens)

        def map_t(u):                     # spoken-seconds -> wav time
            x = u / max(total_src, 1e-6) * total_dst
            for (a, b), ln in zip(spans, span_lens):
                if x <= ln:
                    return a + x
                x -= ln
            return spans[-1][1]

        for s, (u0, u1) in zip(flat, edges):
            out.append(Segment(map_t(u0), max(map_t(u1), map_t(u0) + 0.01),
                               s.viseme, s.weight, s.phoneme, s.word,
                               s.speaker))

    # closures at silence/onset boundaries + rest fill
    out.sort(key=lambda s: s.t_start)
    final, cursor = [], 0.0
    span_starts = {round(a, 3) for a, _ in spans}
    for seg in out:
        gap = seg.t_start - cursor
        near_onset = any(abs(seg.t_start - a) < 0.03 for a, _ in spans)
        if gap > 0.02:
            if near_onset and seg.viseme != "MBP" and gap >= 0.03:
                c0 = max(cursor, seg.t_start - closure)
                if c0 > cursor + 0.01:
                    final.append(Segment(cursor, c0, "rest", 0.8,
                                         "SIL", "", seg.speaker))
                final.append(Segment(c0, seg.t_start, "MBP", 0.95,
                                     "MBP-boundary", "", seg.speaker))
            else:
                final.append(Segment(cursor, seg.t_start, "rest", 0.8,
                                     "SIL", "", seg.speaker))
        final.append(seg)
        cursor = max(cursor, seg.t_end)
    # closed settle after last offset
    final.append(Segment(cursor, cursor + 0.12, "closed", 0.85,
                         "SIL-end", "", ""))
    envelope = None
    if use_envelope_jaw:
        times, rms = det["envelope"]
        norm = rms / max(det["peak"], 1e-6)
        envelope = (times, np.clip(norm, 0.0, 1.0))
    aligned = DialogueTimeline(final, fps=timeline.fps,
                               coarticulation=timeline.coarticulation,
                               envelope=envelope)
    report["aligned"] = True
    report["phrases"] = len(groups)
    return aligned, report
