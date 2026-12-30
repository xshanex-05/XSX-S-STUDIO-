"""Cycle 3 workstream D proof: audio-timed dialogue (silent).

Builds a detective line from mixed input (hand phonemes + grapheme
fallback), generates a SYNTHETIC test wav (sine bursts + silence --
clearly NOT voice, no cloning, no external audio) with known ground
-truth speech spans, detects onsets, warps the script timing onto
the detected spans, and renders a timing sheet: waveform envelope,
viseme blocks, jaw curve.  Also writes JSON + TXT timing sheets.

Run:  python3 -m animation.cycle3_dialogue_proof
  or: python3 animation/cycle3_dialogue_proof.py
Outputs (output/preview/): v73-dialogue-sheet.png,
v73-dialogue-timing.json, v73-dialogue-timing.txt,
v73-dialogue-synthetic-test.wav (synthetic bursts, not voice).
"""
from __future__ import annotations

import json
import math
import os
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from animation.dialogue_timing import (  # noqa: E402
    VISEMES, align_to_wav, amplitude_envelope, build_timeline,
    detect_speech)

PREVIEW = os.path.join(BASE, "output", "preview")
LINE = "The city never sleeps. But tonight, it blinked."
# Ground-truth synthetic speech spans (seconds).
GT_SPANS = [(0.30, 1.55), (1.90, 2.80), (3.15, 4.45)]
WAV_SECONDS = 4.8
SR = 16000

VISEME_COLORS = {
    "rest": (70, 76, 92), "closed": (110, 116, 134),
    "MBP": (232, 84, 96), "A": (255, 176, 66), "E": (120, 220, 140),
    "I": (90, 200, 235), "O": (196, 140, 255), "U": (110, 130, 255),
    "FV": (255, 120, 190),
}


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageDraw and ImageFont.truetype(
        f"/usr/share/fonts/truetype/dejavu/{name}", size)


def make_synthetic_wav(path):
    """Sine bursts + silence.  SYNTHETIC TEST SIGNAL, NOT VOICE."""
    n = int(WAV_SECONDS * SR)
    t = np.arange(n) / SR
    sig = np.zeros(n, dtype=np.float64)
    for (a, b), freq in zip(GT_SPANS, (175.0, 235.0, 150.0)):
        m = (t >= a) & (t < b)
        tt = t[m] - a
        # syllable-like amplitude pulses, floor 0.35 so the span
        # stays one speech region (dips, never silence)
        pulses = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(
            2 * math.pi * 4.2 * tt - math.pi / 2)) ** 1.5
        fade = np.minimum(1.0, np.minimum(tt, (b - a) - tt) / 0.008)
        sig[m] = 0.75 * pulses * np.maximum(fade, 0.0) * np.sin(
            2 * math.pi * freq * tt)
    pcm = (np.clip(sig, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return sig.astype(np.float32)


def build():
    script = build_timeline([
        {"text": "The city never sleeps.", "speaker": "detective",
         "phonemes": "DH AH0 S IH1 T IY0 N EH1 V ER0 S L IY1 P S ."},
        {"text": "But tonight, it blinked.", "speaker": "detective"},
    ], fps=24)
    burmese = build_timeline([
        {"text": "ma-ga-lar-bar", "lang": "my-roman"},
        {"text": "kyaung-tha hma", "lang": "my-roman"},
    ], fps=24)
    return script, burmese


def draw_sheet(path, aligned, samples, det, onset_err_ms, burmese):
    W, H = 1800, 1180
    img = Image.new("RGB", (W, H), (16, 19, 28))
    d = ImageDraw.Draw(img)
    x0, x1 = 90, W - 50
    T = WAV_SECONDS

    def X(t):
        return x0 + (x1 - x0) * t / T

    d.text((x0, 34), "XSX Studio v7.3 - dialogue timing proof",
           font=font(36, True), fill=(240, 242, 248))
    d.text((x0, 84), f'Detective: "{LINE}"',
           font=font(25), fill=(190, 200, 220))
    d.text((x0, 120),
           "Waveform = SYNTHETIC sine bursts + silence (test signal, "
           "NOT voice). Script timing warped onto detected spans.",
           font=font(20), fill=(255, 190, 110))

    # ---- panel 1: envelope + spans + onsets
    py0, py1 = 175, 400
    d.text((x0, py0 - 30), "1  Amplitude envelope, speech spans, onsets",
           font=font(22, True), fill=(230, 235, 245))
    d.rectangle([x0, py0, x1, py1], fill=(24, 29, 42),
                outline=(70, 80, 105))
    for a, b in GT_SPANS:
        d.rectangle([X(a), py0, X(b), py1], fill=(32, 52, 44))
    times, rms = amplitude_envelope(samples, SR, hop_ms=4, win_ms=16)
    peak = max(float(rms.max()), 1e-6)
    mid, amp = (py0 + py1) / 2, (py1 - py0) / 2 - 14
    pts = [(X(float(t)), mid - amp * float(v) / peak)
           for t, v in zip(times, rms)]
    d.line(pts, fill=(140, 230, 180), width=3)
    d.line([(x, 2 * mid - y) for x, y in pts], fill=(80, 140, 110),
           width=2)
    for a, _ in GT_SPANS:
        d.line([X(a), py0, X(a), py1], fill=(255, 220, 120), width=3)
    for onset in det["onsets"]:
        d.line([X(onset), py0 + 26, X(onset), py1],
               fill=(255, 110, 110), width=3)
        d.polygon([(X(onset) - 8, py0 + 4), (X(onset) + 8, py0 + 4),
                   (X(onset), py0 + 24)], fill=(255, 110, 110))
    d.text((x0 + 12, py0 + 10),
           "yellow = ground-truth onset    red = detected onset    "
           "green band = ground-truth speech",
           font=font(19), fill=(220, 228, 240))

    # ---- panel 2: viseme blocks
    py0, py1 = 490, 650
    d.text((x0, py0 - 34),
           "2  Viseme blocks (aligned) - label = viseme, small = phoneme",
           font=font(22, True), fill=(230, 235, 245))
    d.rectangle([x0, py0, x1, py1], fill=(24, 29, 42),
                outline=(70, 80, 105))
    for i, seg in enumerate(aligned.segments):
        a, b = X(seg.t_start), X(min(seg.t_end, T))
        if b - a < 2:
            continue
        col = VISEME_COLORS[seg.viseme]
        d.rectangle([a + 1, py0 + 34, b - 1, py1 - 44], fill=col)
        label = seg.viseme
        tw = d.textlength(label, font=font(17, True))
        if b - a > tw + 6:
            d.text(((a + b - tw) / 2, py0 + 58), label,
                   font=font(17, True), fill=(18, 20, 28))
        elif b - a > 14:
            d.text((a + 2, py0 + 58), label[:1], font=font(17, True),
                   fill=(18, 20, 28))
        ph = seg.phoneme.replace("-boundary", "*")
        tw = d.textlength(ph, font=font(15))
        if b - a > tw + 2 and ph not in ("SIL",):
            y = py1 - 40 if i % 2 == 0 else py1 - 20
            d.text(((a + b - tw) / 2, y), ph, font=font(15),
                   fill=(200, 208, 224))
    # legend
    lx = x0
    for name in VISEMES:
        d.rectangle([lx, py0 + 6, lx + 20, py0 + 24],
                    fill=VISEME_COLORS[name])
        d.text((lx + 26, py0 + 5), name, font=font(17),
               fill=(220, 228, 240))
        lx += 34 + d.textlength(name, font=font(17)) + 26

    # ---- panel 3: jaw + weight curves
    py0, py1 = 735, 955
    d.text((x0, py0 - 34),
           "3  Jaw-open curve (amber) and dominant viseme weight (cyan), "
           "coarticulation-smoothed",
           font=font(22, True), fill=(230, 235, 245))
    d.rectangle([x0, py0, x1, py1], fill=(24, 29, 42),
                outline=(70, 80, 105))
    for gv in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = py1 - 18 - gv * (py1 - py0 - 40)
        d.line([x0, y, x1, y], fill=(48, 56, 76), width=1)
        d.text((x0 - 46, y - 10), f"{gv:.2f}", font=font(16),
               fill=(160, 170, 190))
    jaw_pts, w_pts = [], []
    for i in range(int(T * 120) + 1):
        t = i / 120.0
        _, weight, jaw = aligned.viseme_at(t)
        jaw_pts.append((X(t), py1 - 18 - jaw * (py1 - py0 - 40)))
        w_pts.append((X(t), py1 - 18 - weight * (py1 - py0 - 40)))
    d.line(w_pts, fill=(90, 200, 235), width=2)
    d.line(jaw_pts, fill=(255, 176, 66), width=4)

    # shared time axis
    for k in range(int(T * 2) + 1):
        t = k * 0.5
        d.line([X(t), py1, X(t), py1 + 10], fill=(120, 130, 155),
               width=2)
        d.text((X(t) - 16, py1 + 14), f"{t:.1f}s", font=font(17),
               fill=(170, 180, 200))

    errs = ", ".join(f"{e:+.1f} ms" for e in onset_err_ms)
    my_segs = "  ".join(f"{s.phoneme}->{s.viseme}"
                        for s in burmese.segments
                        if s.phoneme != "LINE_GAP")
    d.text((x0, 1015),
           f"Onset error (detected - ground truth): {errs}   |   "
           f"spans detected {len(det['spans'])}/{len(GT_SPANS)}",
           font=font(21, True), fill=(150, 240, 190))
    d.text((x0, 1055),
           "Romanised Burmese fallback  ma-ga-lar-bar / kyaung-tha hma:",
           font=font(19), fill=(190, 200, 220))
    d.text((x0, 1085), my_segs, font=font(19), fill=(150, 200, 235))
    d.text((x0, 1125),
           "API: build_timeline(lines) -> viseme_at(t) = (viseme, "
           "weight, jaw_open);  align_to_wav(tl, path) warps to speech.",
           font=font(19), fill=(170, 180, 200))
    img.save(path)
    return img


def main():
    os.makedirs(PREVIEW, exist_ok=True)
    wav_path = os.path.join(PREVIEW, "v73-dialogue-synthetic-test.wav")
    samples = make_synthetic_wav(wav_path)
    script, burmese = build()
    det = detect_speech(samples, SR)
    aligned, report = align_to_wav(script, wav_path=wav_path)

    onset_err_ms = []
    for (gt_a, _), onset in zip(GT_SPANS, det["onsets"]):
        onset_err_ms.append((onset - gt_a) * 1000.0)
    print("SYNTHETIC test wav (sine bursts, NOT voice):", wav_path)
    print("ground-truth spans:", GT_SPANS)
    print("detected spans:    ",
          [(round(a, 3), round(b, 3)) for a, b in det["spans"]])
    print("onset errors ms (detected - ground truth):",
          [round(e, 1) for e in onset_err_ms])
    if onset_err_ms:
        print(f"mean |onset error| = "
              f"{np.mean(np.abs(onset_err_ms)):.1f} ms, "
              f"max |error| = {np.max(np.abs(onset_err_ms)):.1f} ms")
    print("align report:", report)
    print("script duration %.2fs -> aligned %.2fs, %d segments, "
          "%d frames @%dfps" % (script.duration, aligned.duration,
                                len(aligned.segments),
                                len(aligned.frames()), aligned.fps))
    for t in (0.1, 0.45, 0.8, 1.7, 2.1, 2.95, 3.4, 4.0, 4.6):
        print(f"  viseme_at({t:.2f}) = {aligned.viseme_at(t)}")
    assert all(s.viseme in VISEMES for s in aligned.segments)
    assert len(det["spans"]) == len(GT_SPANS), "span count mismatch"

    sheet = os.path.join(PREVIEW, "v73-dialogue-sheet.png")
    draw_sheet(sheet, aligned, samples, det, onset_err_ms, burmese)

    payload = {
        "proof": "cycle3 dialogue timing, silent, synthetic test wav "
                 "(sine bursts + silence, NOT voice)",
        "line": LINE,
        "ground_truth_spans": GT_SPANS,
        "detected_spans": report["spans"],
        "onset_error_ms": [round(e, 2) for e in onset_err_ms],
        "align_report": report,
        "script_timeline": script.to_dict(),
        "aligned_timeline": aligned.to_dict(),
        "aligned_frames_24fps": aligned.frames(),
        "romanised_burmese_example": {
            "text": "ma-ga-lar-bar / kyaung-tha hma",
            "segments": [s.to_dict() for s in burmese.segments]},
    }
    json_path = os.path.join(PREVIEW, "v73-dialogue-timing.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")

    txt_path = os.path.join(PREVIEW, "v73-dialogue-timing.txt")
    lines = [
        "XSX Studio v7.3 dialogue timing sheet (silent proof)",
        f'Line: "{LINE}"',
        "Audio: SYNTHETIC sine bursts + silence, NOT voice.",
        f"Ground-truth spans: {GT_SPANS}",
        f"Detected spans:     {report['spans']}",
        "Onset error ms (detected - ground truth): "
        + ", ".join(f"{e:+.1f}" for e in onset_err_ms),
        "",
        f"{'start':>7} {'end':>7} {'viseme':<8} {'weight':>6} "
        f"{'jaw':>5}  phoneme  word",
    ]
    for s in aligned.segments:
        lines.append(f"{s.t_start:7.3f} {s.t_end:7.3f} "
                     f"{s.viseme:<8} {s.weight:6.2f} "
                     f"{s.jaw_open:5.2f}  {s.phoneme:<8} {s.word}")
    lines += ["", "Romanised Burmese fallback example "
              "(ma-ga-lar-bar / kyaung-tha hma):"]
    for s in burmese.segments:
        lines.append(f"{s.t_start:7.3f} {s.t_end:7.3f} "
                     f"{s.viseme:<8} {s.weight:6.2f} "
                     f"{s.jaw_open:5.2f}  {s.phoneme}")
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("wrote:", sheet)
    print("wrote:", json_path)
    print("wrote:", txt_path)


if __name__ == "__main__":
    main()
