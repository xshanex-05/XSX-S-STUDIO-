"""Objective ear-proof metric suite for XSX Studio sound (v5).

The soundtrack is fully synthesized and has never been ear-verified,
so every quality claim needs a number that can fail. This module is
that number factory: pure numpy, deterministic, reusable on any
stereo float buffer (render output, a wav read back, or a synthetic
test signal with known properties).

Measured per event window and for the whole file:
  * spectral balance -- energy shares in 7 bands (sub / bass / mud /
    mid / presence / harsh / air), centroid, 85% rolloff
  * stereo -- L/R correlation, side/mid width ratio, mono fold-down
    loss, L/R balance
  * transients -- crest factor (peak vs RMS), onset contrast
    (loudest 10 ms vs the RMS just before it)
  * reverb -- RT60 estimate from an impulse response via Schroeder
    backward integration, broadband and per band
  * loudness -- BS.1770 gated integrated LUFS (shared meter with
    sound_design), EBU R128 loudness range (LRA) from gated 3 s
    short-term loudness, short-term percentiles, true peak by 4x
    FFT oversampling, sample peak, clipping / DC checks
  * masking proxy -- event-window band energy vs a rain-only
    reference window, per band. This is a PROXY: without isolated
    stems it measures "how far the event stands out of the bed in
    each band", not true simultaneous-masking thresholds. Labelled
    as such in every report.
  * thunder sub share -- <60 Hz energy fraction in the thunder
    window (v2 was 85%, v4 ~21%; sub eats headroom inaudibly on
    phone speakers, so it is gated)

`quality_gates(report)` turns a report into pass/fail checks with
the thresholds stated next to the measured value, so a regression
names itself. Thresholds are engineering targets for a 14 s
phone-first cinematic short, not psychoacoustic truth.

v6 additions (tests/test_sound_v6.py): spectral slope (dB/octave,
octave-band PSD fit 500 Hz-8 kHz; pink noise is -3.0) and spectral
flatness for rain-shape realism, envelope texture (10 ms RMS
coefficient of variation + 4-25 Hz modulation share; steady hiss
scores near zero, pattering rain does not), and per-band mono
fold-down loss (broadband mono loss hides WHERE cancellation
lives -- v5 lost most in the decorrelated bass/sub).

v9 gates: whole-file width floor (v8 mono-compatibility work
narrowed side/mid 0.70 -> 0.66 with no gate watching it) and
a siren stem-ratio gate when stems are supplied (the proxy
alone was inflated by the macro-arc valley under the rain
reference window).
"""
from __future__ import annotations

import math

import numpy as np

from audio.sound_design import SR, integrated_lufs

# (name, lo Hz, hi Hz). "mud" 250-500 and "harsh" 5-10k are the two
# bands the v5 rebalance explicitly tries to pull down.
BANDS = (
    ("sub_20_60", 20, 60),
    ("bass_60_250", 60, 250),
    ("mud_250_500", 250, 500),
    ("mid_500_2k", 500, 2000),
    ("presence_2k_5k", 2000, 5000),
    ("harsh_5k_10k", 5000, 10000),
    ("air_10k_16k", 10000, 16000),
)

# Default event windows (seconds) for the 14 s scene, from
# scene.props constants: train 2.2-6.4, paper 6.3, thunder 8.6.
DEFAULT_EVENTS = {
    "intro_steps": (0.3, 2.1),
    "train_pass": (3.8, 4.9),
    "paper": (6.3, 7.15),
    "rain_ref": (7.35, 8.35),      # rain + neon only, masking ref
    "thunder": (8.73, 11.0),
    "outro_siren": (12.5, 13.7),
}
FOOTSTEP_BANDS = ("mid_500_2k", "presence_2k_5k", "harsh_5k_10k")


def _seg(buf, t0, t1, sr=SR):
    x = np.asarray(buf, dtype=np.float64)
    return x[max(int(t0 * sr), 0):min(int(t1 * sr), len(x))]


def _power_spectrum(seg, sr=SR):
    """Hann-windowed power spectrum of the mono sum (both ears'
    energy; stereo metrics are computed separately in time)."""
    if len(seg) < 64:
        return np.zeros(1), np.zeros(1)
    mono = seg.sum(axis=1) if seg.ndim == 2 else seg
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) ** 2
    return spec, np.fft.rfftfreq(len(mono), 1 / sr)


def band_shares(seg, sr=SR):
    """Fraction of 20 Hz-16 kHz energy in each BANDS band."""
    spec, f = _power_spectrum(seg, sr)
    total = spec[(f >= 20) & (f < 16000)].sum() + 1e-20
    return {name: float(spec[(f >= lo) & (f < hi)].sum() / total)
            for name, lo, hi in BANDS}


def spectral_slope_db_per_oct(seg, sr=SR, lo=500.0, hi=8000.0):
    """PSD slope (dB/octave) from octave-band power densities.

    Octave bands (not raw bins) so a tonal partial cannot tilt
    the fit. Reference points: white noise 0, pink noise -3.01,
    brown noise -6.02. The v5 rain window measured -3.54
    (near-pink) but with 5.4% sub energy and only 0.5% air --
    slope alone does not describe the shape, hence band shares
    are gated alongside it."""
    spec, f = _power_spectrum(seg, sr)
    centers, levels = [], []
    c = lo
    while c <= hi:
        m = (f >= c / math.sqrt(2)) & (f < c * math.sqrt(2))
        if m.sum() >= 4:
            psd = float(spec[m].sum()) / float(f[m][-1] - f[m][0]
                                               + 1e-9)
            centers.append(math.log2(c))
            levels.append(10 * math.log10(psd + 1e-20))
        c *= 2.0
    if len(centers) < 3:
        return 0.0
    slope = np.polyfit(np.array(centers), np.array(levels), 1)[0]
    return float(slope)


def spectral_flatness(seg, sr=SR, lo=300.0, hi=8000.0):
    """Geometric/arithmetic mean of the PSD in [lo, hi).

    1.0 = white-noise-like, near 0 = tonal. Rain should sit
    high (broadband patter); a siren/hum window sits low."""
    spec, f = _power_spectrum(seg, sr)
    m = (f >= lo) & (f < hi)
    s = spec[m] + 1e-20
    if len(s) < 16:
        return 0.0
    return float(np.exp(np.log(s).mean()) / s.mean())


def spectral(seg, sr=SR):
    spec, f = _power_spectrum(seg, sr)
    band = (f >= 20) & (f < 16000)
    s, fb = spec[band], f[band]
    total = s.sum() + 1e-20
    centroid = float((fb * s).sum() / total)
    cum = np.cumsum(s) / total
    rolloff = float(fb[min(int(np.searchsorted(cum, 0.85)),
                           len(fb) - 1)])
    shares = band_shares(seg, sr)
    return {
        "band_shares": shares,
        "centroid_hz": centroid,
        "rolloff85_hz": rolloff,
        "spectral_slope_db_oct": spectral_slope_db_per_oct(seg, sr),
        "spectral_flatness": spectral_flatness(seg, sr),
        # single-number summaries the mix is tuned against
        "mud_share": shares["mud_250_500"],
        "harsh_share": shares["presence_2k_5k"]
        + shares["harsh_5k_10k"],
        "sub_share": shares["sub_20_60"],
    }


def band_mono_loss_db(seg, sr=SR):
    """Mono fold-down loss per band (dB, 0 = mono-perfect).

    Broadband mono loss can look acceptable while the bass
    cancels on a phone speaker; this locates the loss. FFT
    brick-wall bands (measurement only, not a filter design)."""
    x = np.asarray(seg, dtype=np.float64)
    if x.ndim != 2 or len(x) < 256:
        return {name: 0.0 for name, _, _ in BANDS}
    spec = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    mid_e = np.abs(0.5 * (spec[:, 0] + spec[:, 1])) ** 2
    chan_e = 0.5 * (np.abs(spec[:, 0]) ** 2
                    + np.abs(spec[:, 1]) ** 2)
    return {name: float(10 * math.log10(
                (mid_e[(f >= lo) & (f < hi)].sum() + 1e-20)
                / (chan_e[(f >= lo) & (f < hi)].sum() + 1e-20)))
            for name, lo, hi in BANDS}


def stereo(seg, sr=SR):
    x = np.asarray(seg, dtype=np.float64)
    if x.ndim != 2 or len(x) < 16:
        return {"correlation": 1.0, "width_side_mid": 0.0,
                "mono_loss_db": 0.0, "balance_db": 0.0,
                "band_mono_loss_db": {n: 0.0 for n, _, _ in BANDS}}
    l, r = x[:, 0], x[:, 1]
    denom = math.sqrt(float((l ** 2).mean() * (r ** 2).mean())) + 1e-20
    corr = float((l * r).mean() / denom)
    mid, side = 0.5 * (l + r), 0.5 * (l - r)
    mid_e = float((mid ** 2).mean()) + 1e-20
    side_e = float((side ** 2).mean())
    # mono fold-down: energy of (L+R)/2 vs mean channel energy;
    # 0 dB = perfectly mono-compatible, negative = cancellation
    chan_e = 0.5 * (float((l ** 2).mean()) + float((r ** 2).mean())) \
        + 1e-20
    return {
        "correlation": corr,
        "width_side_mid": math.sqrt(side_e / mid_e),
        "mono_loss_db": 10 * math.log10(mid_e / chan_e),
        "balance_db": 10 * math.log10(
            (float((l ** 2).mean()) + 1e-20)
            / (float((r ** 2).mean()) + 1e-20)),
        "band_mono_loss_db": band_mono_loss_db(x, sr),
    }


def transient(seg, sr=SR):
    """Crest factor and onset contrast (transient audibility)."""
    x = np.asarray(seg, dtype=np.float64)
    if len(x) < int(0.05 * sr):
        return {"crest_db": 0.0, "peak_dbfs": -120.0,
                "rms_dbfs": -120.0, "onset_contrast_db": 0.0,
                "envelope_cv": 0.0, "modulation_share_4_25hz": 0.0}
    peak = float(np.abs(x).max())
    rms = float(np.sqrt((x ** 2).mean())) + 1e-20
    # onset contrast: loudest 10 ms RMS vs median 100 ms RMS of the
    # window -- how far the sharpest hit stands out of its own bed
    hop = int(0.01 * sr)
    frames = np.array([float(np.sqrt((x[i:i + hop] ** 2).mean()))
                       for i in range(0, len(x) - hop, hop)])
    bed = float(np.median(frames)) + 1e-20
    # envelope texture (v6): patter granularity. Steady hiss has
    # near-constant 10 ms RMS (CV ~0.05); rain made of discrete
    # hits fluctuates (CV > 0.2) with modulation energy in the
    # 4-25 Hz band where drop-rate texture lives.
    env_cv = float(frames.std() / (frames.mean() + 1e-20))
    env = (frames - frames.mean()) * np.hanning(len(frames))
    espec = np.abs(np.fft.rfft(env)) ** 2
    efreq = np.fft.rfftfreq(len(frames), 0.01)
    mod_total = espec[(efreq >= 0.5) & (efreq < 40)].sum() + 1e-20
    mod_share = float(espec[(efreq >= 4) & (efreq < 25)].sum()
                      / mod_total)
    return {
        "crest_db": 20 * math.log10(peak / rms),
        "peak_dbfs": 20 * math.log10(peak + 1e-20),
        "rms_dbfs": 20 * math.log10(rms),
        "onset_contrast_db": 20 * math.log10(
            (float(frames.max()) + 1e-20) / bed),
        "envelope_cv": env_cv,
        "modulation_share_4_25hz": mod_share,
    }


def rt60_estimate(ir, sr=SR, lo=None, hi=None):
    """RT60 (s) of a mono IR via Schroeder backward integration.

    Fits the decay slope between -5 and -25 dB (T20 x 3); if the
    curve never reaches -25 dB, fits to the deepest point reached
    and extrapolates (flagged by the caller comparing bands).
    Optional [lo, hi) band-limits the IR first (FFT brick wall with
    soft edges) for frequency-dependent decay.
    """
    x = np.asarray(ir, dtype=np.float64).ravel()
    if lo is not None and hi is not None:
        spec = np.fft.rfft(x)
        f = np.fft.rfftfreq(len(x), 1 / sr)
        edge = np.clip(np.minimum(f / max(lo, 1),
                                  hi / np.maximum(f, 1)), 0, 1)
        x = np.fft.irfft(spec * edge ** 2, len(x))
    energy = x ** 2
    schroeder = np.cumsum(energy[::-1])[::-1]
    schroeder /= schroeder[0] + 1e-20
    db = 10 * np.log10(schroeder + 1e-12)
    t = np.arange(len(x)) / sr

    def _t_at(level):
        idx = np.flatnonzero(db <= level)
        return float(t[idx[0]]) if len(idx) else None

    t5, t25 = _t_at(-5.0), _t_at(-25.0)
    if t5 is None:
        return 0.0
    if t25 is None:                      # shallow tail: extrapolate
        depth = float(db.min())
        if depth > -8.0:
            return float(t[-1] * 60.0 / max(-depth, 1e-6))
        t25 = _t_at(depth + 1.0)
        return float(60.0 * (t25 - t5) / (-(depth + 1.0) + 5.0))
    return float(3.0 * (t25 - t5))


def ir_report(irs, sr=SR):
    """RT60 of the direct IRs, broadband + per band (alley check:
    HF must die much faster than low-mid or it reads as a hall)."""
    direct = 0.5 * (np.asarray(irs[0, 0]) + np.asarray(irs[1, 1]))
    bands = {"90_420": (90, 420), "420_1600": (420, 1600),
             "1600_5000": (1600, 5000), "5000_11000": (5000, 11000)}
    return {
        "rt60_broadband_s": rt60_estimate(direct, sr),
        "rt60_by_band_s": {k: rt60_estimate(direct, sr, lo, hi)
                           for k, (lo, hi) in bands.items()},
    }


def _k_weighted(buf, sr=SR):
    """BS.1770 K-weighting via FFT response (same biquads as
    sound_design.integrated_lufs, duplicated coefficients are
    imported from there to stay in lock-step)."""
    from audio.sound_design import (_K_HP_A, _K_HP_B, _K_SHELF_A,
                                    _K_SHELF_B)
    x = np.asarray(buf, dtype=np.float64)
    n = len(x)
    freqs = np.fft.rfftfreq(n, 1 / sr)
    z = np.exp(-2j * np.pi * freqs / sr)

    def resp(b, a):
        return (b[0] + b[1] * z + b[2] * z ** 2) \
            / (a[0] + a[1] * z + a[2] * z ** 2)

    h = resp(_K_SHELF_B, _K_SHELF_A) * resp(_K_HP_B, _K_HP_A)
    return np.fft.irfft(np.fft.rfft(x, axis=0) * h[:, None], n, axis=0)


def short_term_loudness(buf, sr=SR, window_s=3.0, hop_s=0.1):
    """EBU R128 short-term loudness series (LUFS), K-weighted."""
    kw = _k_weighted(buf, sr)
    win, hop = int(window_s * sr), int(hop_s * sr)
    if len(kw) < win:
        ms = float((kw ** 2).mean(axis=0).sum())
        return np.array([-0.691 + 10 * math.log10(ms + 1e-12)])
    # cumulative power for O(n) sliding windows
    power = (kw ** 2).sum(axis=1)
    csum = np.concatenate(([0.0], np.cumsum(power)))
    starts = np.arange(0, len(kw) - win + 1, hop)
    ms = (csum[starts + win] - csum[starts]) / win
    return -0.691 + 10 * np.log10(ms + 1e-12)


def loudness_range(buf, sr=SR):
    """EBU R128 LRA: 10th-95th percentile of gated short-term
    loudness. Gates: absolute -70 LUFS, relative -20 LU below the
    ungated (absolute-gated) power average, per Tech 3342.
    Validated against ffmpeg ebur128 on the v4 proof (5.9 LU)."""
    st = short_term_loudness(buf, sr)
    keep = st > -70.0
    if keep.sum() < 2:
        return {"lra_lu": 0.0, "lra_low_lufs": float(st.min()),
                "lra_high_lufs": float(st.max()),
                "st_p10": float(np.percentile(st, 10)),
                "st_p50": float(np.percentile(st, 50)),
                "st_p95": float(np.percentile(st, 95))}
    ungated = 10 * math.log10(
        float(np.mean(10 ** (st[keep] / 10))) + 1e-12)
    gated = st[keep & (st > ungated - 20.0)]
    if len(gated) < 2:
        gated = st[keep]
    low, high = np.percentile(gated, [10, 95])
    return {"lra_lu": float(high - low),
            "lra_low_lufs": float(low), "lra_high_lufs": float(high),
            "st_p10": float(np.percentile(st, 10)),
            "st_p50": float(np.percentile(st, 50)),
            "st_p95": float(np.percentile(st, 95))}


def true_peak_dbtp(buf):
    """4x FFT-oversampled true-peak estimate (dBTP)."""
    x = np.asarray(buf, dtype=np.float64)
    spec = np.fft.rfft(x, axis=0)
    up = np.fft.irfft(spec, 4 * len(x), axis=0) * 4
    return float(20 * math.log10(float(np.abs(up).max()) + 1e-20))


def masking_proxy(buf, event_window, ref_window, sr=SR):
    """Per-band event-vs-bed energy ratio (dB). PROXY, not a true
    masking threshold (no isolated stems): >0 dB means the event
    window carries more energy than the rain reference in that
    band, i.e. the event is not buried under the bed there."""
    ev = band_shares(_seg(buf, *event_window, sr), sr)
    ref_seg = _seg(buf, *ref_window, sr)
    ref = band_shares(ref_seg, sr)
    # shares alone hide level: scale by each window's total RMS
    def _rms_db(seg):
        if len(seg) == 0:
            return -120.0
        return 20 * math.log10(
            float(np.sqrt((seg ** 2).mean())) + 1e-20)
    ev_db = _rms_db(_seg(buf, *event_window, sr))
    ref_db = _rms_db(ref_seg)
    return {name: float((ev_db + 10 * math.log10(ev[name] + 1e-12))
                        - (ref_db + 10 * math.log10(ref[name]
                                                    + 1e-12)))
            for name, _, _ in BANDS}


def masking_excess_db(proxy_db):
    """Event-only energy estimate from a masking proxy value:
    if the event window totals X dB over the bed, the event
    itself carries (10^(X/10)-1) x the bed energy in that band.
    0 dB excess = event as loud as the bed in that band.
    Caveat: if the bed is ducked under the event (v5 rain
    sidechain), the reference overestimates the local bed and
    this UNDERSTATES true event-to-bed ratio -- conservative."""
    ratio = 10 ** (proxy_db / 10) - 1.0
    return float(10 * math.log10(max(ratio, 0.01)))


def masking_stems(rain, events_buf, window, sr=SR):
    """True event-to-rain band energy ratio (dB) from isolated
    pre-master stems: >0 dB means the non-rain stem carries more
    energy than the (ducked) rain bed in that band and window.
    Still not a psychoacoustic masking threshold, but unlike the
    proxy it sees the sidechain duck."""
    def _levels(buf):
        seg = _seg(buf, *window, sr)
        shares = band_shares(seg, sr)
        rms_db = -120.0 if len(seg) == 0 else 20 * math.log10(
            float(np.sqrt((seg ** 2).mean())) + 1e-20)
        return {name: rms_db + 10 * math.log10(shares[name] + 1e-12)
                for name, _, _ in BANDS}
    ev, rn = _levels(events_buf), _levels(rain)
    return {name: float(ev[name] - rn[name]) for name, _, _ in BANDS}


def full_report(buf, sr=SR, events=None, irs=None,
                footfall_windows=None, stems=None):
    """Complete ear-proof report for a stereo buffer."""
    x = np.asarray(buf, dtype=np.float64)
    events = events or DEFAULT_EVENTS
    report = {
        "duration_s": len(x) / sr,
        "integrated_lufs": float(integrated_lufs(x, sr)),
        "true_peak_dbtp": true_peak_dbtp(x),
        "sample_peak_dbfs": float(
            20 * math.log10(float(np.abs(x).max()) + 1e-20)),
        "dc_offset": float(np.abs(x.mean(axis=0)).max()),
        "clipped_samples": int((np.abs(x) >= 0.999).sum()),
        **loudness_range(x, sr),
        "whole": {**spectral(x, sr), **stereo(x),
                  **transient(x, sr)},
        "events": {},
    }
    for name, (t0, t1) in events.items():
        seg = _seg(x, t0, t1, sr)
        report["events"][name] = {
            "window_s": [t0, t1],
            **spectral(seg, sr), **stereo(seg),
            **transient(seg, sr),
        }
    ref = events.get("rain_ref", (7.35, 8.35))
    report["masking_proxy_db"] = {
        name: masking_proxy(x, win, ref, sr)
        for name, win in events.items() if name != "rain_ref"}
    if footfall_windows:
        # average masking over individual footfalls (0.3 s each)
        per_band = {b: [] for b in FOOTSTEP_BANDS}
        for win in footfall_windows:
            m = masking_proxy(x, win, ref, sr)
            for b in FOOTSTEP_BANDS:
                per_band[b].append(m[b])
        report["masking_proxy_db"]["footsteps_mean"] = {
            b: float(np.mean(v)) for b, v in per_band.items()}
        report["masking_proxy_db"]["footsteps_min"] = {
            b: float(np.min(v)) for b, v in per_band.items()}
    report["masking_excess_db"] = {
        name: {b: masking_excess_db(v) for b, v in bands.items()}
        for name, bands in report["masking_proxy_db"].items()}
    if stems is not None:
        rain, ev_buf = stems["rain"], stems["events"]
        report["masking_stems_db"] = {
            name: masking_stems(rain, ev_buf, win, sr)
            for name, win in events.items() if name != "rain_ref"}
        if footfall_windows:
            per_band = {b: [] for b in FOOTSTEP_BANDS}
            for win in footfall_windows:
                m = masking_stems(rain, ev_buf, win, sr)
                for b in FOOTSTEP_BANDS:
                    per_band[b].append(m[b])
            report["masking_stems_db"]["footsteps_mean"] = {
                b: float(np.mean(v)) for b, v in per_band.items()}
            report["masking_stems_db"]["footsteps_min"] = {
                b: float(np.min(v)) for b, v in per_band.items()}
    thunder = report["events"].get("thunder", {})
    report["thunder_sub_share"] = thunder.get("sub_share")
    # sub share in the first 0.5 s of the strike, where the sub
    # chirp lives (v4: 0.33 here vs 0.07 over the whole roll --
    # the window matters, so both are reported and gated)
    t0 = events.get("thunder", (8.73, 11.0))[0]
    report["thunder_crack_sub_share"] = band_shares(
        _seg(x, t0, t0 + 0.5, sr))["sub_20_60"]
    if irs is not None:
        report["reverb"] = ir_report(irs, sr)
    return report


# Engineering gates for a 14 s phone-first cinematic short.
# (metric path, comparison, threshold, why)
GATES = (
    ("integrated_lufs", "between", (-14.5, -13.5),
     "platform loudness target -14 LUFS"),
    ("true_peak_dbtp", "<=", -1.0, "AAC encode headroom"),
    ("lra_lu", ">=", 7.0,
     "dynamics restored toward v3's 9.1 (v4 fell to 5.9)"),
    ("thunder_sub_share", "<=", 0.25,
     "sub support only over the roll; v2 was 0.85"),
    ("thunder_crack_sub_share", "<=", 0.25,
     "sub support only at the strike; v4 measured 0.33"),
    ("clipped_samples", "==", 0, "no hard clipping"),
)


def quality_gates(report):
    """Pass/fail per gate plus event-level stereo/masking checks.
    Returns {name: {value, threshold, pass, why}}."""
    out = {}
    for path, cmp_, thresh, why in GATES:
        value = report.get(path)
        if value is None:
            ok = False
        elif cmp_ == "between":
            ok = thresh[0] <= value <= thresh[1]
        elif cmp_ == "<=":
            ok = value <= thresh
        elif cmp_ == ">=":
            ok = value >= thresh
        else:
            ok = value == thresh
        out[path] = {"value": value, "threshold": str(thresh),
                     "pass": bool(ok), "why": why}
    # mono compatibility: no event may cancel hard in fold-down
    worst_corr = min(e["correlation"]
                     for e in report["events"].values())
    out["worst_event_correlation"] = {
        "value": worst_corr, "threshold": "> -0.35",
        "pass": bool(worst_corr > -0.35),
        "why": "phone-speaker mono fold-down must not cancel"}
    # v6 gates (v5 values in tests/test_sound_v6.py docstring)
    worst_mono = min(e["mono_loss_db"]
                     for e in report["events"].values())
    out["worst_event_mono_loss_db"] = {
        "value": worst_mono, "threshold": "> -3.0 dB",
        "pass": bool(worst_mono > -3.0),
        "why": "no event loses >3 dB summed to mono (v5 thunder "
               "-3.50, train -2.94)"}
    rain = report["events"].get("rain_ref", {})
    slope = rain.get("spectral_slope_db_oct")
    out["rain_spectral_slope_db_oct"] = {
        "value": slope, "threshold": "between -5.2 and -3.2",
        "pass": bool(slope is not None and -5.2 <= slope <= -3.2),
        "why": "rain PSD between pink (-3.0) and brown (-6.0), "
               "not a dull mid wall"}
    siren_mid = report.get("masking_proxy_db", {}).get(
        "outro_siren", {}).get("mid_500_2k")
    out["siren_masking_mid_proxy_db"] = {
        "value": siren_mid, "threshold": "> -0.5 dB vs rain ref",
        "pass": bool(siren_mid is not None and siren_mid > -0.5),
        "why": "distant siren not buried under the rain bed "
               "(v5 -1.10 dB)"}
    # v9: width floor -- mono compatibility must not be bought
    # by collapsing the street (v8 width 0.66, v7 0.70)
    width = report.get("whole", {}).get("width_side_mid")
    out["width_side_mid"] = {
        "value": width, "threshold": ">= 0.62",
        "pass": bool(width is not None and width >= 0.62),
        "why": "street stays wide while mono-safe (v8 0.66)"}
    # Masking gates prefer stem ratios (see the duck); fall back
    # to proxy excess when no stems were supplied (e.g. v4 wav).
    stems = report.get("masking_stems_db")
    if stems:
        siren_stem = stems.get("outro_siren", {}).get(
            "mid_500_2k")
        out["siren_masking_mid_stem_db"] = {
            "value": siren_stem,
            "threshold": "> 0.3 dB vs rain stem",
            "pass": bool(siren_stem is not None
                         and siren_stem > 0.3),
            "why": "arc-independent siren audibility "
                   "(v8 stem +0.39 dB)"}
        paper_hf = stems["paper"]["harsh_5k_10k"]
        out["paper_masking_hf_stem_db"] = {
            "value": paper_hf, "threshold": "> 0 dB vs rain stem",
            "pass": bool(paper_hf > 0.0),
            "why": "envelope crinkle over the ducked rain bed"}
        step_mid = stems["footsteps_mean"]["presence_2k_5k"]
        out["footstep_masking_presence_stem_db"] = {
            "value": step_mid, "threshold": "> -3 dB vs rain stem",
            "pass": bool(step_mid > -3.0),
            "why": "wet slap comparable to bed in presence band"}
    else:
        paper_hf = report["masking_excess_db"]["paper"][
            "harsh_5k_10k"]
        out["paper_masking_hf_excess_db"] = {
            "value": paper_hf,
            "threshold": "> 1.5 dB excess over bed",
            "pass": bool(paper_hf > 1.5),
            "why": "envelope crinkle over rain (proxy, no stems)"}
    return out
