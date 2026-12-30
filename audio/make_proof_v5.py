"""Generate sound v5 proof artifacts (ear-proof metrics).

Writes output/final/sound-v5-proof.wav, sound-v5-spectrogram.png,
sound-v5-metrics.json with before (v4 proof wav measured with the
same suite + known v4 demo values) / after (v5 render).

Run: python3 -m audio.make_proof_v5
No deploy/publish/commit. Still synthesized, NOT ear-verified.
"""
from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np

from audio.metrics import (BANDS, full_report, quality_gates,
                           short_term_loudness)
from audio.sound_design import SR, alley_impulse_response, \
    render_soundtrack_stems, write_wav
from scene.props import footfall_times

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output" / "final"


def read_wav(path):
    with wave.open(str(path)) as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).reshape(-1, 2) / 32767.0


def footfall_windows():
    # Steps outside the train pass (train energy would inflate the
    # masking proxy) and before the master fade-out.
    return [(ft, ft + 0.3)
            for ft in footfall_times(0.0, 5.0)
            + footfall_times(10.5, 14.0)
            if 0.3 < ft < 2.1 or 10.5 < ft <= 12.8]


def _round(obj):
    if isinstance(obj, float):
        return round(obj, 4)
    if isinstance(obj, dict):
        return {k: _round(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round(v) for v in obj]
    return obj


def spectrogram_png(before, after, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(16, 9))
    fig.suptitle("XSX Studio sound v5 proof — synthesized, "
                 "NOT ear-verified", fontsize=14)
    t = np.arange(len(after)) / SR
    ax = axes[0, 0]
    step = 240
    ax.plot(t[::step], after[::step, 0], lw=0.5, label="L")
    ax.plot(t[::step], after[::step, 1], lw=0.5, label="R")
    for x, lab in ((2.2, "train"), (6.3, "paper"), (8.6, "thunder")):
        ax.axvline(x, color="gray", ls="--", lw=0.8)
        ax.text(x + 0.05, 0.72, lab, fontsize=9)
    ax.set_title("v5 waveform"); ax.set_xlabel("s")
    ax.set_ylim(-0.85, 0.85); ax.legend(loc="lower left")

    ax = axes[0, 1]                      # STFT spectrogram, log f
    mono = after.mean(axis=1).astype(np.float64)
    win, hop = 2048, 512
    frames = [mono[i:i + win] * np.hanning(win)
              for i in range(0, len(mono) - win, hop)]
    spec = np.abs(np.fft.rfft(np.array(frames), axis=1)).T
    freqs = np.fft.rfftfreq(win, 1 / SR)
    keep = (freqs >= 40) & (freqs <= 16000)
    db = 20 * np.log10(spec[keep] + 1e-9)
    ax.pcolormesh(np.arange(spec.shape[1]) * hop / SR, freqs[keep],
                  db, shading="auto", cmap="magma",
                  vmin=np.percentile(db, 55),
                  vmax=np.percentile(db, 99.5))
    ax.set_yscale("log"); ax.set_ylim(40, 16000)
    ax.set_title("v5 spectrogram (mono)"); ax.set_xlabel("s")
    ax.set_ylabel("Hz")

    ax = axes[1, 0]                      # short-term loudness
    for buf, lab in ((before, "v4"), (after, "v5")):
        st = short_term_loudness(buf)
        ax.plot(np.arange(len(st)) * 0.1 + 1.5, st, label=lab)
    ax.axhline(-14, color="gray", ls="--", lw=0.8)
    ax.set_title("short-term loudness (3 s, LUFS) — LRA spread")
    ax.set_xlabel("s"); ax.legend()

    ax = axes[1, 1]                      # whole-file band shares
    from audio.metrics import band_shares
    names = [b[0] for b in BANDS]
    x = np.arange(len(names))
    ax.bar(x - 0.2, [band_shares(before)[n] for n in names],
           0.4, label="v4")
    ax.bar(x + 0.2, [band_shares(after)[n] for n in names],
           0.4, label="v5")
    ax.set_xticks(x, names, rotation=30, ha="right", fontsize=8)
    ax.set_title("whole-file band energy share"); ax.legend()

    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    before = read_wav(OUT / "sound-v4-proof.wav")
    after, stems = render_soundtrack_stems(
        14.0, ((0.0, 5.0), (10.5, 14.0)))
    ff = footfall_windows()
    irs = alley_impulse_response(11)
    rep_before = full_report(before, footfall_windows=ff)
    # v4 IR no longer exists in code; these RT60s were measured
    # from the v4 alley_impulse_response before the v5 shortening
    rep_before["reverb"] = {
        "rt60_broadband_s": 3.44,
        "rt60_by_band_s": {"90_420": 3.66, "420_1600": 3.19,
                           "1600_5000": 2.59, "5000_11000": 1.92},
        "source": "measured from v4 IR pre-v5"}
    rep_after = full_report(after, irs=irs, footfall_windows=ff,
                            stems=stems)
    write_wav(str(OUT / "sound-v5-proof.wav"), after)
    spectrogram_png(before, after, OUT / "sound-v5-spectrogram.png")
    payload = {
        "note": "Synthesized procedural sound, NOT ear-verified. "
                "Before = v4 proof wav measured with the same "
                "suite; demo values are the known v4 mp4 figures. "
                "Masking is a proxy (no isolated stems).",
        "v4_demo_known": {"integrated_lufs": -13.33,
                          "true_peak_dbtp": -1.01,
                          "lra_lu_ebur128": 5.9,
                          "lra_lu_v3_ebur128": 9.1},
        "before_v4": _round(rep_before),
        "after_v5": _round(rep_after),
        "gates_v5": _round(quality_gates(rep_after)),
        "gates_v4": _round(quality_gates(rep_before)),
    }
    (OUT / "sound-v5-metrics.json").write_text(
        json.dumps(payload, indent=2))
    print("LUFS", round(rep_after["integrated_lufs"], 2),
          "LRA", round(rep_after["lra_lu"], 2),
          "(v4", round(rep_before["lra_lu"], 2), ")",
          "TP", round(rep_after["true_peak_dbtp"], 2))
    print("gates", {k: v["pass"]
                    for k, v in quality_gates(rep_after).items()})


if __name__ == "__main__":
    main()
