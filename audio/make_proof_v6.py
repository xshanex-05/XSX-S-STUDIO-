"""Generate sound v6 proof artifacts (ear-proof metrics).

Writes output/final/sound-v6-proof.wav,
sound-v6-spectrogram.png, sound-v6-metrics.json with before
(v5 proof wav measured with the same suite) / after (v6
render). Run: python3 -m audio.make_proof_v6
No deploy/publish/commit. Still synthesized, NOT ear-verified.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from audio.make_proof_v5 import footfall_windows, read_wav
from audio.metrics import (BANDS, full_report, quality_gates,
                           short_term_loudness)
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
    fig.suptitle("XSX Studio sound v6 proof — synthesized, "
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
    ax.set_title("v6 waveform"); ax.set_xlabel("s")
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
    ax.set_title("v6 spectrogram (mono)"); ax.set_xlabel("s")
    ax.set_ylabel("Hz")

    ax = axes[0, 2]                      # short-term loudness
    for buf, lab in ((before, "v5"), (after, "v6")):
        st = short_term_loudness(buf)
        ax.plot(np.arange(len(st)) * 0.1 + 1.5, st, label=lab)
    ax.axhline(-14, color="gray", ls="--", lw=0.8)
    ax.set_title("short-term loudness (3 s, LUFS)")
    ax.set_xlabel("s"); ax.legend()

    ax = axes[1, 0]                      # rain-window band shares
    names = [b[0] for b in BANDS]
    x = np.arange(len(names))
    ax.bar(x - 0.2,
           [rep_b["events"]["rain_ref"]["band_shares"][n]
            for n in names], 0.4, label="v5 rain")
    ax.bar(x + 0.2,
           [rep_a["events"]["rain_ref"]["band_shares"][n]
            for n in names], 0.4, label="v6 rain")
    ax.set_xticks(x, names, rotation=30, ha="right", fontsize=8)
    ax.set_title("rain window band energy share"); ax.legend()

    ax = axes[1, 1]                      # mono fold-down loss
    events = list(rep_a["events"])
    x = np.arange(len(events))
    ax.bar(x - 0.2,
           [rep_b["events"][e]["mono_loss_db"] for e in events],
           0.4, label="v5")
    ax.bar(x + 0.2,
           [rep_a["events"][e]["mono_loss_db"] for e in events],
           0.4, label="v6")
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
           0.4, label="v5 proxy")
    ax.bar(x + 0.2,
           [rep_a["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v6 proxy")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=20, ha="right", fontsize=8)
    ax.set_title("masking proxy dB vs rain ref (stem ratios "
                 "in JSON)")
    ax.legend()

    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    before = read_wav(OUT / "sound-v5-proof.wav")
    after, stems = render_soundtrack_stems(
        14.0, ((0.0, 5.0), (10.5, 14.0)))
    ff = footfall_windows()
    irs = alley_impulse_response(11)
    rep_before = full_report(before, footfall_windows=ff)
    # v5 IR no longer exists in code; measured from the v5
    # alley_impulse_response before the v6 shortening
    rep_before["reverb"] = {
        "rt60_broadband_s": 2.10,
        "rt60_by_band_s": {"90_420": 2.2363, "420_1600": 1.9453,
                           "1600_5000": 1.6966,
                           "5000_11000": 1.2691},
        "source": "measured from v5 IR pre-v6 "
                  "(sound-v5-metrics.json)"}
    rep_after = full_report(after, irs=irs, footfall_windows=ff,
                            stems=stems)
    write_wav(str(OUT / "sound-v6-proof.wav"), after)
    spectrogram_png(before, after, rep_before, rep_after,
                    OUT / "sound-v6-spectrogram.png")
    payload = {
        "note": "Synthesized procedural sound, NOT ear-verified. "
                "Before = v5 proof wav measured with the same "
                "suite. Masking proxy has no isolated stems for "
                "the before file; v6 stem ratios (duck-aware) "
                "are in after_v6.masking_stems_db. Known "
                "regression: footstep presence masking PROXY "
                "mean/min fell (rain-reference variance rose "
                "with grain contrast) while the stem ratio "
                "improved. Demo mux loudnorm target -14 LUFS "
                "/ -1 dBTP unchanged; in-render normalisation "
                "still lands on -14 LUFS.",
        "before_v5": _round(rep_before),
        "after_v6": _round(rep_after),
        "gates_v6": _round(quality_gates(rep_after)),
        "gates_v5": _round(quality_gates(rep_before)),
    }
    (OUT / "sound-v6-metrics.json").write_text(
        json.dumps(payload, indent=2))
    print("LUFS", round(rep_after["integrated_lufs"], 2),
          "(v5", round(rep_before["integrated_lufs"], 2), ")",
          "LRA", round(rep_after["lra_lu"], 2),
          "(v5", round(rep_before["lra_lu"], 2), ")",
          "TP", round(rep_after["true_peak_dbtp"], 2))
    print("gates", {k: v["pass"] for k, v in
                    quality_gates(rep_after).items()})


if __name__ == "__main__":
    main()
