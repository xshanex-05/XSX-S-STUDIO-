"""Generate sound v9 proof artifacts (ear-proof metrics).

Writes output/final/sound-v9-proof.wav,
sound-v9-spectrogram.png, sound-v9-metrics.json with before
(v8 proof wav measured with the same suite) / after (v9
render). Run: python3 -m audio.make_proof_v9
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
    fig.suptitle("XSX Studio sound v9 proof - synthesized, "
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
    ax.set_title("v9 waveform"); ax.set_xlabel("s")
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
    ax.set_title("v9 spectrogram (mono)"); ax.set_xlabel("s")
    ax.set_ylabel("Hz")

    ax = axes[0, 2]                      # short-term loudness
    for buf, lab in ((before, "v8"), (after, "v9")):
        st = short_term_loudness(buf)
        ax.plot(np.arange(len(st)) * 0.1 + 1.5, st, label=lab)
    ax.axhline(-14, color="gray", ls="--", lw=0.8)
    ax.set_title("short-term loudness (3 s, LUFS)")
    ax.set_xlabel("s"); ax.legend()

    ax = axes[1, 0]                      # per-step presence proxy
    ff = footfall_windows()
    labels = [f"{w[0]:.1f}s" for w in ff]
    x = np.arange(len(ff))
    for buf, lab, off in ((before, "v8", -0.2), (after, "v9", 0.2)):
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
           0.4, label="v8")
    ax.bar(x + 0.2,
           [rep_a["events"][e]["mono_loss_db"] for e in events],
           0.4, label="v9")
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
           0.4, label="v8 proxy")
    ax.bar(x + 0.2,
           [rep_a["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v9 proxy")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=20, ha="right", fontsize=8)
    ax.set_title("masking proxy dB vs rain ref (stem ratios "
                 "in JSON)")
    ax.legend()

    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    before = read_wav(OUT / "sound-v8-proof.wav")
    after, stems = render_soundtrack_stems(
        14.0, ((0.0, 5.0), (10.5, 14.0)))
    ff = footfall_windows()
    irs = alley_impulse_response(11)
    rep_before = full_report(before, footfall_windows=ff)
    rep_after = full_report(after, irs=irs, footfall_windows=ff,
                            stems=stems)
    write_wav(str(OUT / "sound-v9-proof.wav"), after)
    spectrogram_png(before, after, rep_before, rep_after,
                    OUT / "sound-v9-spectrogram.png")
    payload = {
        "note": "Synthesized procedural sound, NOT ear-verified. "
                "Before = v8 proof wav measured with the same "
                "suite (including the v9 width gate; the siren "
                "stem gate needs stems, so it appears only for "
                "v9). Masking proxy has no isolated stems for "
                "the before file; v9 stem ratios (duck-aware) "
                "are in after_v9.masking_stems_db. Outro window "
                "metrics include walk-off footsteps and horn "
                "tail, not the siren alone. Demo mux loudnorm "
                "target -14 LUFS / -1 dBTP unchanged; in-render "
                "normalisation still lands on -14 LUFS, now "
                "with a 4x-oversampled true-peak limiter.",
        "before_v8": _round(rep_before),
        "after_v9": _round(rep_after),
        "gates_v9": _round(quality_gates(rep_after)),
        "gates_v8": _round(quality_gates(rep_before)),
    }
    (OUT / "sound-v9-metrics.json").write_text(
        json.dumps(payload, indent=2))
    print("LUFS", round(rep_after["integrated_lufs"], 2),
          "(v8", round(rep_before["integrated_lufs"], 2), ")",
          "LRA", round(rep_after["lra_lu"], 2),
          "(v8", round(rep_before["lra_lu"], 2), ")",
          "TP", round(rep_after["true_peak_dbtp"], 2),
          "(v8", round(rep_before["true_peak_dbtp"], 2), ")",
          "width", round(rep_after["whole"]["width_side_mid"], 3),
          "(v8", round(rep_before["whole"]["width_side_mid"], 3),
          ")")
    print("gates", {k: v["pass"] for k, v in
                    quality_gates(rep_after).items()})


if __name__ == "__main__":
    main()
