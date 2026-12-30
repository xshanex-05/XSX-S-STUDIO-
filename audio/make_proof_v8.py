"""Generate sound v8 proof artifacts (ear-proof metrics).

Writes output/final/sound-v8-proof.wav,
sound-v8-spectrogram.png, sound-v8-metrics.json with before
(v7 proof wav measured with the same suite) / after (v8
render). Run: python3 -m audio.make_proof_v8
No deploy/publish/commit. Still synthesized, NOT ear-verified.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from audio.make_proof_v5 import footfall_windows, read_wav
from audio.metrics import (full_report, masking_proxy,
                           quality_gates, short_term_loudness)
from audio.sound_design import SR, alley_impulse_response, \
    render_soundtrack_stems, write_wav

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output" / "final"


def _round(obj):
    if isinstance(obj, float):
        return round(obj, 4)
    if isinstance(obj, dict):
        return {k: _round(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round(v) for v in obj]
    return obj


def spectrogram_png(before, after, rep_b, rep_a, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(18, 9))
    fig.suptitle("XSX Studio sound v8 proof - synthesized, "
                 "NOT ear-verified", fontsize=14)
    t = np.arange(len(after)) / SR
    ax = axes[0, 0]
    step = 240
    ax.plot(t[::step], after[::step, 0], lw=0.5, label="L")
    ax.plot(t[::step], after[::step, 1], lw=0.5, label="R")
    for x, lab in ((2.2, "train"), (6.3, "paper"),
                   (8.6, "thunder")):
        ax.axvline(x, color="gray", ls="--", lw=0.8)
        ax.text(x + 0.05, 0.72, lab, fontsize=9)
    ax.set_title("v8 waveform"); ax.set_xlabel("s")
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
    ax.pcolormesh(np.arange(spec.shape[1]) * hop / SR,
                  freqs[keep], db, shading="auto", cmap="magma",
                  vmin=np.percentile(db, 55),
                  vmax=np.percentile(db, 99.5))
    ax.set_yscale("log"); ax.set_ylim(40, 16000)
    ax.set_title("v8 spectrogram (mono)"); ax.set_xlabel("s")
    ax.set_ylabel("Hz")

    ax = axes[0, 2]                      # short-term loudness
    for buf, lab in ((before, "v7"), (after, "v8")):
        st = short_term_loudness(buf)
        ax.plot(np.arange(len(st)) * 0.1 + 1.5, st, label=lab)
    ax.axhline(-14, color="gray", ls="--", lw=0.8)
    ax.set_title("short-term loudness (3 s, LUFS)")
    ax.set_xlabel("s"); ax.legend()

    ax = axes[1, 0]                      # per-step presence proxy
    ff = footfall_windows()
    labels = [f"{w[0]:.1f}s" for w in ff]
    x = np.arange(len(ff))
    for buf, lab, off in ((before, "v7", -0.2), (after, "v8", 0.2)):
        vals = [masking_proxy(buf, w, (7.35, 8.35))
                ["presence_2k_5k"] for w in ff]
        ax.bar(x + off, vals, 0.4, label=lab)
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=30, ha="right", fontsize=8)
    ax.set_title("footstep presence masking proxy dB "
                 "per step (vs rain ref)")
    ax.legend()

    ax = axes[1, 1]                      # mono fold-down loss
    events = list(rep_a["events"])
    x = np.arange(len(events))
    ax.bar(x - 0.2,
           [rep_b["events"][e]["mono_loss_db"] for e in events],
           0.4, label="v7")
    ax.bar(x + 0.2,
           [rep_a["events"][e]["mono_loss_db"] for e in events],
           0.4, label="v8")
    ax.axhline(-3.0, color="red", ls="--", lw=0.8)
    ax.set_xticks(x, events, rotation=30, ha="right", fontsize=8)
    ax.set_title("mono fold-down loss dB (0 = perfect)")
    ax.legend()

    ax = axes[1, 2]                      # masking proxy, key bands
    keys = [("paper", "harsh_5k_10k"), ("outro_siren", "mid_500_2k"),
            ("footsteps_mean", "presence_2k_5k"),
            ("footsteps_min", "presence_2k_5k")]
    labels = ["paper HF", "siren mid", "steps pres mean",
              "steps pres min"]
    x = np.arange(len(keys))
    ax.bar(x - 0.2,
           [rep_b["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v7 proxy")
    ax.bar(x + 0.2,
           [rep_a["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v8 proxy")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=20, ha="right", fontsize=8)
    ax.set_title("masking proxy dB vs rain ref (stem ratios "
                 "in JSON)")
    ax.legend()

    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    before = read_wav(OUT / "sound-v7-proof.wav")
    after, stems = render_soundtrack_stems(
        14.0, ((0.0, 5.0), (10.5, 14.0)))
    ff = footfall_windows()
    irs = alley_impulse_response(11)
    rep_before = full_report(before, footfall_windows=ff)
    rep_after = full_report(after, irs=irs, footfall_windows=ff,
                            stems=stems)
    write_wav(str(OUT / "sound-v8-proof.wav"), after)
    spectrogram_png(before, after, rep_before, rep_after,
                    OUT / "sound-v8-spectrogram.png")
    payload = {
        "note": "Synthesized procedural sound, NOT ear-verified. "
                "Before = v7 proof wav measured with the same "
                "suite. Masking proxy has no isolated stems for "
                "the before file; v8 stem ratios (duck-aware) "
                "are in after_v8.masking_stems_db. The v8 macro "
                "arc deepens the post-paper valley the rain-ref "
                "window sits in, which inflates proxy values "
                "for intro/outro windows relative to v7; stem "
                "ratios are the arc-independent comparison. "
                "Outro window metrics include walk-off "
                "footsteps and horn tail, not the siren alone. "
                "Demo mux loudnorm target -14 LUFS / -1 dBTP "
                "unchanged; in-render normalisation still "
                "lands on -14 LUFS.",
        "before_v7": _round(rep_before),
        "after_v8": _round(rep_after),
        "gates_v8": _round(quality_gates(rep_after)),
        "gates_v7": _round(quality_gates(rep_before)),
    }
    (OUT / "sound-v8-metrics.json").write_text(
        json.dumps(payload, indent=2))
    print("LUFS", round(rep_after["integrated_lufs"], 2),
          "(v7", round(rep_before["integrated_lufs"], 2), ")",
          "LRA", round(rep_after["lra_lu"], 2),
          "(v7", round(rep_before["lra_lu"], 2), ")",
          "TP", round(rep_after["true_peak_dbtp"], 2))
    print("gates", {k: v["pass"] for k, v in
                    quality_gates(rep_after).items()})


if __name__ == "__main__":
    main()
