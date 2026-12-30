"""Generate sound v13 proof artifacts (ear-proof metrics).

Writes output/final/sound-v13-proof.wav,
sound-v13-spectrogram.png, sound-v13-metrics.json with before
(v12 proof wav measured with the same suite) / after (v13
render). Run: python3 -m audio.make_proof_v13
No deploy/publish/commit. Still synthesized, NOT ear-verified.

v13 claim: siren presence still distant, outro balance,
mono/footstep.  balance_db is 10*log10(L/R), so a negative
outro balance is RIGHT-heavy.  Outro window metrics include
walk-off footsteps and horn tail, not the siren alone.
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
    fig.suptitle("XSX Studio sound v13 proof - synthesized, "
                 "NOT ear-verified", fontsize=14)
    t = np.arange(len(after)) / SR
    ax = axes[0, 0]
    step = 240
    ax.plot(t[::step], after[::step, 0], lw=0.5, label="L")
    ax.plot(t[::step], after[::step, 1], lw=0.5, label="R")
    for x, lab in ((2.2, "train"), (6.3, "paper"),
                   (8.6, "thunder"), (13.0, "siren closest")):
        ax.axvline(x, color="gray", ls="--", lw=0.8)
        ax.text(x + 0.05, 0.72, lab, fontsize=9)
    ax.set_title("v13 waveform"); ax.set_xlabel("s")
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
    ax.set_title("v13 spectrogram (mono)"); ax.set_xlabel("s")
    ax.set_ylabel("Hz")

    ax = axes[0, 2]                      # short-term loudness
    for buf, lab in ((before, "v12"), (after, "v13")):
        st = short_term_loudness(buf)
        ax.plot(np.arange(len(st)) * 0.1 + 1.5, st, label=lab)
    ax.axhline(-14, color="gray", ls="--", lw=0.8)
    ax.set_title("short-term loudness (3 s, LUFS)")
    ax.set_xlabel("s"); ax.legend()

    ax = axes[1, 0]                      # per-step presence proxy
    ff = footfall_windows()
    labels = [f"{w[0]:.1f}s" for w in ff]
    x = np.arange(len(ff))
    for buf, lab, off in ((before, "v12", -0.2), (after, "v13", 0.2)):
        vals = [masking_proxy(buf, w, (7.35, 8.35))
                ["presence_2k_5k"] for w in ff]
        ax.bar(x + off, vals, 0.4, label=lab)
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=30, ha="right", fontsize=8)
    ax.set_title("footstep presence masking proxy dB "
                 "per step (vs rain ref)")
    ax.legend()

    ax = axes[1, 1]                      # event balance
    events = list(rep_a["events"])
    x = np.arange(len(events))
    ax.bar(x - 0.2,
           [rep_b["events"][e]["balance_db"] for e in events],
           0.4, label="v12")
    ax.bar(x + 0.2,
           [rep_a["events"][e]["balance_db"] for e in events],
           0.4, label="v13")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, events, rotation=30, ha="right", fontsize=8)
    ax.set_title("event balance dB, 10log10(L/R) "
                 "(negative = right-heavy)")
    ax.legend()

    ax = axes[1, 2]                      # masking + mono, key bands
    keys = [("outro_siren", "mid_500_2k"),
            ("outro_siren", "presence_2k_5k"),
            ("outro_siren", "harsh_5k_10k"),
            ("footsteps_mean", "presence_2k_5k"),
            ("footsteps_min", "presence_2k_5k")]
    labels = ["siren mid", "siren pres", "siren harsh",
              "steps pres mean", "steps pres min"]
    x = np.arange(len(keys))
    ax.bar(x - 0.2,
           [rep_b["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v12 proxy")
    ax.bar(x + 0.2,
           [rep_a["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v13 proxy")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=20, ha="right", fontsize=8)
    ax.set_title("masking proxy dB vs rain ref (stem ratios "
                 "and mono in JSON)")
    ax.legend()

    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    before = read_wav(OUT / "sound-v12-proof.wav")
    after, stems = render_soundtrack_stems(
        14.0, ((0.0, 5.0), (10.5, 14.0)))
    ff = footfall_windows()
    irs = alley_impulse_response(11)
    rep_before = full_report(before, footfall_windows=ff)
    rep_after = full_report(after, irs=irs, footfall_windows=ff,
                            stems=stems)
    write_wav(str(OUT / "sound-v13-proof.wav"), after)
    spectrogram_png(before, after, rep_before, rep_after,
                    OUT / "sound-v13-spectrogram.png")
    payload = {
        "note": "Synthesized procedural sound, NOT ear-verified. "
                "Before = v12 proof wav measured with the same "
                "suite (stem gates need stems, so they appear "
                "only for v13). balance_db is 10*log10(L/R): "
                "negative is RIGHT-heavy. Outro window metrics "
                "include walk-off footsteps and horn tail, not "
                "the siren alone. The weakest-step presence "
                "proxy minimum moves from the 12.08 s grate "
                "step in v12 to the 10.87 s thunder-tail step "
                "in v13; the footstep stem minimum (1.81 s "
                "intro asphalt step) itself rises this pass, "
                "unlike v12. Whether any of this is audible "
                "masking/presence is NOT ear-verified. Demo "
                "mux loudnorm target -14 LUFS / -1 dBTP "
                "unchanged; in-render normalisation still "
                "lands on -14 LUFS with the 4x-oversampled "
                "true-peak limiter, ceiling -1.78 dBTP.",
        "changes_v13": {
            "siren_presence": "fundamental 0.82 -> 0.74, 2nd "
                              "0.15+0.08prox -> 0.14+0.07prox, "
                              "3rd 0.055+0.31prox -> "
                              "0.05+0.34prox, 4th "
                              "0.01+0.175prox -> "
                              "0.01+0.21prox, new 5th "
                              "0.005+0.10prox (2.4-4.2 kHz, "
                              "inside the presence band), "
                              "noise 0.040 -> 0.036, gain "
                              "0.0192 -> 0.0208, outro rain "
                              "duck 0.35 -> 0.37",
            "outro_balance": "closest approach 13.03 -> "
                             "13.00 s (still between the "
                             "12.69/13.29 s footfalls), fade "
                             "tail 0.85 -> 0.78 s, pan "
                             "extents 0.35/0.65 -> 0.32 "
                             "approaching / 0.70 receding",
            "mono": "event side gain base 1.085 -> 1.13 with "
                    "train/thunder terms 0.06/0.08 -> "
                    "0.02/0.02 (width out of the loud "
                    "windows into the quiet street), wet "
                    "side 1.05 -> 1.00, master side curve "
                    "[0.30,0.56,0.68,0.75,0.78,0.80] -> "
                    "[0.30,0.58,0.68,0.74,0.75,0.77]",
            "footstep": "grate splash 0.80 -> 0.86, slap "
                        "0.50 -> 0.62, spray 0.50 -> 0.65; "
                        "presence slap 0.55 -> 0.60 for "
                        "all materials",
            "arc": "intro -2.4 -> -2.5 dB, thunder peak "
                   "1.45 -> 1.55 dB, partly offsetting the "
                   "LRA the louder outro fills in",
        },
        "trades_v13": [
            "width 0.676 -> 0.667 side/mid and LRA "
            "9.47 -> 9.38 LU: mono fold-down and outro/step "
            "energy are bought with a little width and "
            "dynamics spread (both still pass their gates)",
            "siren mid STEM rises +1.19 -> +1.34 dB "
            "pre-master while the mid PROXY falls "
            "+0.83 -> +0.73: the longer/brighter tail is "
            "real stem energy, held distant in the mix by "
            "the fundamental trim and arc; both reported",
            "siren presence proxy is still below the rain "
            "reference (-0.66 dB) even though its stem is "
            "above the ducked bed (+0.44 dB): nearer, not "
            "near; whether it reads as presence or as a "
            "tone over the steps is not ear-verified",
            "grate material contrast narrows further "
            "toward asphalt (splash/slap/spray floors up "
            "again); the ring/band keep its identity",
            "presence/balance/mono cues are synthesized "
            "from one trajectory model and M/S curves; no "
            "recorded siren or footsteps, no ear check, "
            "asymmetry/duck levels are estimates",
        ],
        "before_v12": _round(rep_before),
        "after_v13": _round(rep_after),
        "gates_v13": _round(quality_gates(rep_after)),
        "gates_v12": _round(quality_gates(rep_before)),
    }
    (OUT / "sound-v13-metrics.json").write_text(
        json.dumps(payload, indent=2))
    print("LUFS", round(rep_after["integrated_lufs"], 2),
          "(v12", round(rep_before["integrated_lufs"], 2), ")",
          "LRA", round(rep_after["lra_lu"], 2),
          "(v12", round(rep_before["lra_lu"], 2), ")",
          "TP", round(rep_after["true_peak_dbtp"], 2),
          "(v12", round(rep_before["true_peak_dbtp"], 2), ")",
          "width", round(rep_after["whole"]["width_side_mid"], 3),
          "(v12", round(rep_before["whole"]["width_side_mid"], 3),
          ")",
          "mono", round(rep_after["whole"]["mono_loss_db"], 3),
          "(v12", round(rep_before["whole"]["mono_loss_db"], 3),
          ")")
    print("outro balance",
          round(rep_after["events"]["outro_siren"]
                ["balance_db"], 3),
          "(v12", round(rep_before["events"]["outro_siren"]
                        ["balance_db"], 3), ")",
          "outro mono",
          round(rep_after["events"]["outro_siren"]
                ["mono_loss_db"], 3),
          "(v12", round(rep_before["events"]["outro_siren"]
                        ["mono_loss_db"], 3), ")",
          "thunder mono",
          round(rep_after["events"]["thunder"]
                ["mono_loss_db"], 3),
          "(v12", round(rep_before["events"]["thunder"]
                        ["mono_loss_db"], 3), ")",
          "train mono",
          round(rep_after["events"]["train_pass"]
                ["mono_loss_db"], 3),
          "(v12", round(rep_before["events"]["train_pass"]
                        ["mono_loss_db"], 3), ")")
    print("siren stem mid/pres",
          round(rep_after["masking_stems_db"]["outro_siren"]
                ["mid_500_2k"], 3),
          round(rep_after["masking_stems_db"]["outro_siren"]
                ["presence_2k_5k"], 3),
          "proxy mid/pres/harsh",
          round(rep_after["masking_proxy_db"]["outro_siren"]
                ["mid_500_2k"], 3),
          round(rep_after["masking_proxy_db"]["outro_siren"]
                ["presence_2k_5k"], 3),
          round(rep_after["masking_proxy_db"]["outro_siren"]
                ["harsh_5k_10k"], 3),
          "(v12 proxy",
          round(rep_before["masking_proxy_db"]["outro_siren"]
                ["mid_500_2k"], 3),
          round(rep_before["masking_proxy_db"]["outro_siren"]
                ["presence_2k_5k"], 3),
          round(rep_before["masking_proxy_db"]["outro_siren"]
                ["harsh_5k_10k"], 3), ")")
    print("step pres proxy min/mean",
          round(rep_after["masking_proxy_db"]["footsteps_min"]
                ["presence_2k_5k"], 3),
          round(rep_after["masking_proxy_db"]["footsteps_mean"]
                ["presence_2k_5k"], 3),
          "(v12",
          round(rep_before["masking_proxy_db"]["footsteps_min"]
                ["presence_2k_5k"], 3),
          round(rep_before["masking_proxy_db"]["footsteps_mean"]
                ["presence_2k_5k"], 3), ")",
          "step pres stem min/mean",
          round(rep_after["masking_stems_db"]["footsteps_min"]
                ["presence_2k_5k"], 3),
          round(rep_after["masking_stems_db"]["footsteps_mean"]
                ["presence_2k_5k"], 3),
          "paper harsh stem",
          round(rep_after["masking_stems_db"]["paper"]
                ["harsh_5k_10k"], 3))
    print("gates", {k: v["pass"] for k, v in
                    quality_gates(rep_after).items()})


if __name__ == "__main__":
    main()
