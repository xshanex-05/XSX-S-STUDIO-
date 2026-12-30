"""Generate sound v12 proof artifacts (ear-proof metrics).

Writes output/final/sound-v12-proof.wav,
sound-v12-spectrogram.png, sound-v12-metrics.json with before
(v11 proof wav measured with the same suite) / after (v12
render). Run: python3 -m audio.make_proof_v12
No deploy/publish/commit. Still synthesized, NOT ear-verified.

v12 claim: outro balance and siren presence.  balance_db is
10*log10(L/R), so v11's outro -0.32 dB is RIGHT-heavy (the
v11 notes mislabelled it left): the loud approach sits right
of centre and the 1.3 s fade truncates the left recede.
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
    fig.suptitle("XSX Studio sound v12 proof - synthesized, "
                 "NOT ear-verified", fontsize=14)
    t = np.arange(len(after)) / SR
    ax = axes[0, 0]
    step = 240
    ax.plot(t[::step], after[::step, 0], lw=0.5, label="L")
    ax.plot(t[::step], after[::step, 1], lw=0.5, label="R")
    for x, lab in ((2.2, "train"), (6.3, "paper"),
                   (8.6, "thunder"), (13.03, "siren closest")):
        ax.axvline(x, color="gray", ls="--", lw=0.8)
        ax.text(x + 0.05, 0.72, lab, fontsize=9)
    ax.set_title("v12 waveform"); ax.set_xlabel("s")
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
    ax.set_title("v12 spectrogram (mono)"); ax.set_xlabel("s")
    ax.set_ylabel("Hz")

    ax = axes[0, 2]                      # short-term loudness
    for buf, lab in ((before, "v11"), (after, "v12")):
        st = short_term_loudness(buf)
        ax.plot(np.arange(len(st)) * 0.1 + 1.5, st, label=lab)
    ax.axhline(-14, color="gray", ls="--", lw=0.8)
    ax.set_title("short-term loudness (3 s, LUFS)")
    ax.set_xlabel("s"); ax.legend()

    ax = axes[1, 0]                      # per-step presence proxy
    ff = footfall_windows()
    labels = [f"{w[0]:.1f}s" for w in ff]
    x = np.arange(len(ff))
    for buf, lab, off in ((before, "v11", -0.2), (after, "v12", 0.2)):
        vals = [masking_proxy(buf, w, (7.35, 8.35))
                ["presence_2k_5k"] for w in ff]
        ax.bar(x + off, vals, 0.4, label=lab)
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=30, ha="right", fontsize=8)
    ax.set_title("footstep presence masking proxy dB "
                 "per step (vs rain ref)")
    ax.legend()

    ax = axes[1, 1]                      # event balance, the v12 claim
    events = list(rep_a["events"])
    x = np.arange(len(events))
    ax.bar(x - 0.2,
           [rep_b["events"][e]["balance_db"] for e in events],
           0.4, label="v11")
    ax.bar(x + 0.2,
           [rep_a["events"][e]["balance_db"] for e in events],
           0.4, label="v12")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, events, rotation=30, ha="right", fontsize=8)
    ax.set_title("event balance dB, 10log10(L/R) "
                 "(negative = right-heavy)")
    ax.legend()

    ax = axes[1, 2]                      # masking proxy, key bands
    keys = [("paper", "harsh_5k_10k"), ("outro_siren", "mid_500_2k"),
            ("outro_siren", "presence_2k_5k"),
            ("outro_siren", "harsh_5k_10k"),
            ("footsteps_mean", "presence_2k_5k"),
            ("footsteps_min", "presence_2k_5k")]
    labels = ["paper HF", "siren mid", "siren pres",
              "siren harsh", "steps pres mean", "steps pres min"]
    x = np.arange(len(keys))
    ax.bar(x - 0.2,
           [rep_b["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v11 proxy")
    ax.bar(x + 0.2,
           [rep_a["masking_proxy_db"][e][b] for e, b in keys],
           0.4, label="v12 proxy")
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xticks(x, labels, rotation=20, ha="right", fontsize=8)
    ax.set_title("masking proxy dB vs rain ref (stem ratios "
                 "in JSON)")
    ax.legend()

    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    before = read_wav(OUT / "sound-v11-proof.wav")
    after, stems = render_soundtrack_stems(
        14.0, ((0.0, 5.0), (10.5, 14.0)))
    ff = footfall_windows()
    irs = alley_impulse_response(11)
    rep_before = full_report(before, footfall_windows=ff)
    rep_after = full_report(after, irs=irs, footfall_windows=ff,
                            stems=stems)
    write_wav(str(OUT / "sound-v12-proof.wav"), after)
    spectrogram_png(before, after, rep_before, rep_after,
                    OUT / "sound-v12-spectrogram.png")
    payload = {
        "note": "Synthesized procedural sound, NOT ear-verified. "
                "Before = v11 proof wav measured with the same "
                "suite (stem gates need stems, so they appear "
                "only for v12). balance_db is 10*log10(L/R): "
                "negative is RIGHT-heavy, so v11's outro "
                "-0.32 dB was a right tilt (loud approach "
                "right of centre, 1.3 s fade truncating the "
                "left recede), mislabelled left in the v11 "
                "notes. Outro window metrics include walk-off "
                "footsteps and horn tail, not the siren alone. "
                "The weakest-step presence proxy recovery is "
                "partly siren presence energy inside that "
                "window and less mid-band bus compression: "
                "the footstep stem minimum is unchanged, so "
                "the step itself is not louder, and whether "
                "any of this is audible masking is NOT "
                "ear-verified. Demo mux loudnorm target "
                "-14 LUFS / -1 dBTP unchanged; in-render "
                "normalisation still lands on -14 LUFS with "
                "the 4x-oversampled true-peak limiter, "
                "ceiling -1.78 dBTP.",
        "outro_balance_v12": {
            "trajectory": "closest approach 13.10 -> 13.03 s "
                          "(still between the 12.69/13.29 s "
                          "footfalls), fade tail 1.3 -> 0.85 s "
                          "so the receding leg carries energy",
            "pan": "asymmetric tanh extents 0.35 approaching "
                   "/ 0.65 receding (was symmetric 0.52): "
                   "approach leg partly occluded by the "
                   "corner, recede opens into the cross-street",
            "recipe": "fundamental 0.935 -> 0.82, 2nd "
                      "0.17+0.09prox -> 0.15+0.08prox, 3rd "
                      "0.06+0.26prox -> 0.055+0.31prox, 4th "
                      "0.01+0.13prox -> 0.01+0.175prox, noise "
                      "0.045 -> 0.040, building taps "
                      "0.08/0.045 -> 0.07/0.04, gain "
                      "0.0223 -> 0.0192",
        },
        "trades_v12": [
            "siren mid STEM rises (pre-master, before the "
            "arc/fade suppress the outro) while the mid "
            "PROXY falls: the longer tail is real energy "
            "in the stem, held distant in the mix by the "
            "gain trim; both numbers are reported",
            "approaching pan extent narrows 0.52 -> 0.35: "
            "the approach leg travels less, in exchange "
            "for a completed, balanced crossing",
            "weakest-step presence proxy recovery is partly "
            "siren energy in that window, not a louder "
            "step (stem minimum unchanged)",
            "thunder/bass mono fold-down trades from v10 "
            "are unchanged, not fixed: this pass spent its "
            "budget on the outro",
            "balance/presence cues are synthesized from one "
            "trajectory model; no recorded siren, no ear "
            "check, occlusion/asymmetry levels are estimates",
        ],
        "before_v11": _round(rep_before),
        "after_v12": _round(rep_after),
        "gates_v12": _round(quality_gates(rep_after)),
        "gates_v11": _round(quality_gates(rep_before)),
    }
    (OUT / "sound-v12-metrics.json").write_text(
        json.dumps(payload, indent=2))
    print("LUFS", round(rep_after["integrated_lufs"], 2),
          "(v11", round(rep_before["integrated_lufs"], 2), ")",
          "LRA", round(rep_after["lra_lu"], 2),
          "(v11", round(rep_before["lra_lu"], 2), ")",
          "TP", round(rep_after["true_peak_dbtp"], 2),
          "(v11", round(rep_before["true_peak_dbtp"], 2), ")",
          "width", round(rep_after["whole"]["width_side_mid"], 3),
          "(v11", round(rep_before["whole"]["width_side_mid"], 3),
          ")")
    print("outro balance",
          round(rep_after["events"]["outro_siren"]
                ["balance_db"], 3),
          "(v11", round(rep_before["events"]["outro_siren"]
                        ["balance_db"], 3), ")",
          "outro mono",
          round(rep_after["events"]["outro_siren"]
                ["mono_loss_db"], 3),
          "(v11", round(rep_before["events"]["outro_siren"]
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
          "(v11 proxy",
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
          "(v11",
          round(rep_before["masking_proxy_db"]["footsteps_min"]
                ["presence_2k_5k"], 3),
          round(rep_before["masking_proxy_db"]["footsteps_mean"]
                ["presence_2k_5k"], 3), ")",
          "paper harsh stem",
          round(rep_after["masking_stems_db"]["paper"]
                ["harsh_5k_10k"], 3))
    print("gates", {k: v["pass"] for k, v in
                    quality_gates(rep_after).items()})


if __name__ == "__main__":
    main()
