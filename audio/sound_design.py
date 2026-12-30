"""Procedural sound design v4 (XSX Studio): every sound synthesized
in code from noise/sines -- no samples, no recorded foley, no
copyrighted music. v3 rebalance (FFT-measured, see
tests/test_sound_v3.py): thunder crack/body moved out of the sub
(85% of v2 thunder energy sat under 60 Hz), rain rumble cut and
mid body added, train brightest at the pass point instead of
dullest, neon on 100 Hz (50 Hz mains country) with decorrelated
fizz, gentler master saturation so transients keep their crest.

v4 (tests/test_sound_v4.py): a generated stereo alley impulse
response (discrete wall taps + frequency-dependent diffuse tail)
fed by per-event sends -- thunder wettest, paper driest -- so
events share one street instead of each faking its own echo;
event-tied stereo width (wide at the train pass and thunder,
narrow/close for the envelope); rain split roof/street/drips
with a tin-awning resonance and puddle bubbles; train clacks
Doppler-shifted like the motor tones plus an air-brake hiss
release; footstep material variation (puddle / wet asphalt /
metal grate / concrete slab); a distant wailing siren under the
horn; and a master bus compressor + BS.1770 gated loudness
normalisation to -14 LUFS integrated inside the render itself
(v3 measured -16.7 LUFS and left the lift to ffmpeg loudnorm,
which then had to crush peaks to get there). Still synthesized,
still NOT ear-verified: every claim below is a measurement.

v5 (tests/test_sound_v5.py, audio/metrics.py ear-proof suite):
dynamics restored after v4's loudness lift flattened LRA
9.1 -> 5.9 LU -- a scene-tied macro gain arc (quiet intro /
paper valley / outro, train and thunder peaks), gentler bus
compression and saturation, and a higher limiter knee, still
-14 LUFS integrated. The alley IR tail is shortened (measured
RT60 was 3.4 s, a hall, not a street; low-mid tau 0.55 -> 0.34)
to cut mud; rain hiss is tilted down and street body up; the
rain bed is sidechain-ducked around footfalls and the envelope
grip so steps/paper stand out of the bed (masking proxy in
metrics.py); a gentle master EQ scoops 320 Hz mud and shelves
>6 kHz harshness. Still synthesized, still NOT ear-verified.

v6 (tests/test_sound_v6.py): mono compatibility and rain
texture, the two weakest v5 measurements. Broadband width was
0.96 side/mid with thunder losing -3.5 dB summed to mono
(phone speaker) -- a frequency-dependent M/S side curve in
the master (0.30 under 150 Hz rising to 0.90 above 3 kHz)
keeps the street wide up top and coherent in the bass. The
rain window's 10 ms envelope CV was 0.107 (steady hiss, not
patter): grain-envelope contrast is deepened on patter/roof/
street layers and a quiet 5.5-13 kHz patter layer restores
the missing air band (v5 rain air share 0.5%, sub 5.4% --
traffic/hum trimmed, master high-pass raised 22 -> 34 Hz).
The outro siren was buried (masking proxy -1.1 dB mid-band):
+6 dB and a shallow rain duck under the outro. Footstep/
paper ducks deepened slightly; alley IR HF tail shortened
again (RT60 HF was still 1.27 s); saturation eased a touch
for transient crest (bus compression kept at v5 settings:
easing both broke the v4 dynamics-spread ceiling). Still
-14 LUFS integrated in-render, still synthesized, still
NOT ear-verified.

v7 (tests/test_sound_v7.py): the v6 footstep masking PROXY
regression (presence mean +1.36 -> +0.99 dB, min -1.22 ->
-1.94 vs the rain reference) while the duck-aware stem ratio
improved.  The proxy numerator is step + ducked rain, so a
deeper duck alone lowers it; the honest fix is more step
energy where the ear locates a wet footfall: a presence-band
(1.9-5.2 kHz) slap component in the splash and stronger
droplet spray, with the rain duck deepened a touch more for
true masking.  The outro siren, which passed its masking
gate by only 0.16 dB in v6, is rebalanced +0.8 dB with less
broadband noise and a stronger second harmonic, so it reads
as a distant wail rather than hiss.  New layers draw from
their own RNG stream; -14 LUFS in-render unchanged; still
synthesized, still NOT ear-verified.

v8 (tests/test_sound_v8.py): the weakest v7 measurements.
LRA slipped 9.54 -> 9.22 LU (the v7 outro lift flattened the
arc), HF mono fold-down was still -2.45/-2.53 dB in the
presence/harsh bands (train window worst at -2.04), thunder
sat 0.77 dB left-heavy, paper 0.35 dB left-heavy and narrow
(width 0.24), the siren's presence band was -2.16 dB proxy,
and the weakest footstep (12.1 s outro) was -1.32 dB.  The
macro arc deepens at intro/paper-valley and lifts at the
train/thunder peaks and the outro step, the M/S side curve
comes down above 1 kHz (coherent where mono sums live; a
small width cost, reported), thunder/paper channel gains
equalise, the siren gains a third harmonic, paper crinkles
pan wider, and grate/concrete steps splash harder.  No new
RNG draws; -14 LUFS in-render unchanged; still synthesized,
still NOT ear-verified.

v9 (tests/test_sound_v9.py): the v8 costs.  Width narrowed
0.70 -> 0.66 side/mid and true-peak headroom shrank
(-1.69 -> -1.54 dBTP at the same -2.11 dBFS sample peak:
intersample overshoot the sample limiter cannot see), and
the siren stem ratio was only +0.39 dB in the mid band.
The M/S side curve rises again only where mono fold-down
has headroom (bass/mud, -0.64/-1.33 dB in v8, vs -2.18 in
presence), the master gains a 4x-oversampled true-peak
limiter inside the loudness loop, and the siren lifts a
touch with a deeper outro rain duck.  No new RNG draws;
-14 LUFS in-render unchanged; still synthesized, still
NOT ear-verified.

v13 (tests/test_sound_v13.py): siren presence still
distant, outro balance, mono/footstep.  v12 left the
siren presence proxy at -1.05 dB (stem -0.49), the outro
-0.11 dB right-heavy, whole-file mono -1.64 dB (thunder
-1.88, train -1.76, presence/harsh band mono
-2.02/-2.08) and the weakest-step presence proxy at
+1.43 with its stem minimum flat since v11.  v13 funds
presence from the fundamental again and adds a small
prox-riding 5th harmonic (2.4-4.2 kHz, inside the
presence band where the 3rd only reaches its edge):
fundamental 0.82 -> 0.74, 2nd trimmed, 3rd/4th opening
up, 5th 0.005+0.10prox, noise breath trimmed, gain
0.0192 -> 0.0208, outro rain duck 0.35 -> 0.37.
Balance completes the pass further: closest approach
13.03 -> 13.00 s, fade tail 0.85 -> 0.78 s, pan extents
0.35/0.65 -> 0.32 approaching / 0.70 receding.  Mono:
width shifts further out of the loud windows (event
side gain base 1.085 -> 1.13, train/thunder terms
0.06/0.08 -> 0.02/0.02), wet side 1.05 -> 1.00, and
the master side curve trades HF side for a touch of
bass side.  Footstep: grate splash/slap/spray up and
the presence slap 0.55 -> 0.60, so the step stem
minimum itself finally moves.  Measured: outro balance
-0.11 -> -0.03 dB, siren presence proxy -1.05 -> -0.66
(stem -0.49 -> +0.44) with mid proxy +0.83 -> +0.73
(presence, not broadband nearness), weakest-step
presence proxy +1.43 -> +1.81 (stem min +2.52 -> +2.61,
mean +4.19 -> +4.56), whole mono -1.64 -> -1.60 dB,
thunder mono -1.88 -> -1.85, train -1.76 -> -1.69,
presence/harsh band mono -2.02/-2.08 -> -1.93/-1.98.
Trades: width 0.676 -> 0.667 and LRA 9.47 -> 9.38 LU
(the outro/step energy fills the quiet), siren mid
STEM rises +1.19 -> +1.34 pre-master, grate material
contrast narrows further toward asphalt.  No new RNG
draws; -14 LUFS in-render unchanged; still
synthesized, still NOT ear-verified.

v12 (tests/test_sound_v12.py): outro balance / siren
presence.  v11's outro window measured balance_db
-0.32 dB; balance_db is 10*log10(L/R), so that is
RIGHT-heavy, not left as the v11 notes labelled it --
the loudest approach sits right of centre before the
pass and the 1.3 s envelope fade truncates the left
receding tail, so the crossing never balances.  v12
completes the pass instead of just turning it down:
closest approach moves 13.10 -> 13.03 s (still between
the 12.69/13.29 s footfalls), the fade tail shortens
1.3 -> 0.85 s so the receding leg carries energy, and
the pan law goes asymmetric (approaching extent 0.35,
receding 0.65 -- the approach leg reads partly
occluded by the corner, the recede opens into the
cross-street).  Presence is funded from the mid band:
fundamental 0.935 -> 0.82, 2nd harmonic and building
taps trimmed, 3rd/4th harmonic opening raised, noise
breath trimmed, overall gain 0.0223 -> 0.0192 so the
longer tail does not make it nearer.  Measured: outro
balance -0.32 -> -0.11 dB, siren presence stem
-0.88 -> -0.49 dB and proxy -1.34 -> -1.05, mid proxy
+0.97 -> +0.83 (more distant, not louder), weakest-step
presence proxy +0.81 -> +1.43 (partly siren presence
energy inside that window and less mid-band bus
compression; the step stem minimum is unchanged, so
the step itself is not louder).  Trade: mid STEM rises
+0.99 -> +1.19 (pre-master, before arc/fade suppress
the outro) and the approaching pan extent narrows.
No new RNG draws; -14 LUFS in-render unchanged; still
synthesized, still NOT ear-verified.

v11 (tests/test_sound_v11.py): siren presence/approach.
The v10 siren presence stem was still -1.44 dB and the
wail was a static-distance tone: fixed harmonic recipe,
linear pan, no pitch or brightness change as it crossed
the street.  v11 gives it a distance trajectory (closest
approach ~13.1 s): approach gain, air-absorption
brightness (2nd/3rd/4th harmonics open as it nears and
close as it recedes), a Doppler-ish pitch glide through
the pass point (+1.4% approaching to -1.3% receding,
from the radial-velocity shape of the same trajectory),
angular pan concentrated near the pass, two darker
building reflections whose relative level falls as the
direct sound nears (direct/reverb distance cue), and
less broadband noise so presence comes from the tonal
harmonics, not hiss over the footsteps.  The approach
is kept late so its loudest mid-band moment lands in
the outro, not over the weakest 12.08 s footstep.
No new RNG draws (the noise layer keeps
its v4 draw); -14 LUFS in-render unchanged; still
synthesized, still NOT ear-verified.

v10 (tests/test_sound_v10.py): the weakest v9 measurements.
The weakest footstep (12.08 s outro grate step) sat at
-0.00 dB presence masking proxy, rain envelope CV was
0.130 (still steady-hiss territory; discrete patter should
fluctuate more), the siren presence stem was -1.99 dB,
HF band mono loss was -2.18/-2.25 dB, and width 0.678 /
whole mono -1.64 dB both sat on their test margins (the
two are one metric: mono = -10log10(1+width^2), so the
win has to come from WHERE the width lives).  Grate/
concrete splash floors rise, rain grain contrast deepens
power-held, the siren third harmonic strengthens,
the M/S side curve trades HF side for bass/mud side, and
event-tied width shifts from the loud train/thunder
windows toward the quiet street.  True-peak ceiling
-1.65 -> -1.78 dBTP for AAC margin.  No new RNG draws;
-14 LUFS in-render unchanged; still synthesized, still
NOT ear-verified.

Layers, all synced to scene.props event constants:
  * rain in three depths: near drops (individual splat grains),
    mid patter (granular-amplitude noise), far wash (correlated
    low hiss), all under a slow random intensity drift
  * distant city: traffic wash, mains hum, one far horn
  * neon buzz (harmonic stack) gated by the same flicker function
    as the signs, with crackle grains on flicker dips
  * elevated train pass: Doppler pitch fall on motor/rail tones,
    filter sweep by band crossfade (bright approaching, dark
    receding), bogie clack pairs whose spacing tightens toward
    the pass point then opens out, carriage rattle, faint brake
    squeal, constant-power pan L->R
  * thunder: initial crack, rolling multi-swell body, pitch-
    dropping sub, decorrelated echo tails that darken as they go
  * footsteps: heel thud + splash + droplet spray + coat swish,
    alternating L/R pitch, gain and pan
  * envelope paper: dense micro-crinkle grains over a low paper
    body and a slide swish at the grip
  * awning/puddle drips with a resonant body and a faint echo

`render_soundtrack(duration, walk_spans)` returns float32 stereo
at 48 kHz. For full-length scenes (>= 10 s) it is normalised to
-14 LUFS integrated (BS.1770 gated, measured in-code) with the
sample peak still capped at -1.9 dBFS, so the demo's ffmpeg
loudnorm pass becomes a near-unity trim instead of a 2.7 dB lift
into a limiter. Short renders skip loudness normalisation (a 3 s
rain-only clip forced to -14 LUFS would be crushed nonsense) and
keep the v3 peak-cap-only master.
"""
from __future__ import annotations

import math
import wave

import numpy as np

from scene.props import PAPER_T, THUNDER_T, TRAIN_END, TRAIN_START, \
    footfall_times, train_x
from scene.street3d import _flicker

SR = 48000
PEAK_CAP = 0.80          # -1.9 dBFS sample peak, TP headroom
TARGET_LUFS = -14.0      # integrated, BS.1770 gated (full scenes)


def _band_noise(rng, n, lo, hi, sr=SR, slope=0.0):
    """Noise FFT-shaped to [lo, hi] Hz, soft edges, optional
    spectral tilt (slope<0 darkens toward the top of the band)."""
    x = rng.normal(0, 1, n)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / sr)
    m = (f >= lo) & (f <= hi)
    edge = np.clip(np.minimum(f / max(lo, 1), hi / np.maximum(f, 1)),
                   0, 1)
    gain = np.where(m, 1.0, edge ** 2)
    if slope:
        gain = gain * np.clip(f / max(lo, 1), 1.0, 64.0) ** slope
    y = np.fft.irfft(spec * gain, n)
    # RMS-normalise (not peak): wide HF bands and narrow LF bands
    # then carry comparable energy per unit gain, so layer gains
    # mean the same thing across the spectrum.
    return y * (0.22 / (np.sqrt((y ** 2).mean()) + 1e-9))


def _env(n, attack, decay, sr=SR):
    t = np.arange(n) / sr
    return np.minimum(t / max(attack, 1e-4), 1.0) \
        * np.exp(-t / max(decay, 1e-4))


def _place(buf, sig, t0, gain_l, gain_r):
    i0 = int(t0 * SR)
    if i0 >= len(buf) or i0 + len(sig) <= 0:
        return
    if i0 < 0:
        sig = sig[-i0:]
        i0 = 0
    seg = sig[:len(buf) - i0]
    buf[i0:i0 + len(seg), 0] += seg * gain_l
    buf[i0:i0 + len(seg), 1] += seg * gain_r


def _pan_gains(pan):
    """Constant-power pan, pan in [-1, 1]."""
    a = (pan + 1.0) * math.pi / 4.0
    return math.cos(a), math.sin(a)


def _slow_env(rng, n, rate_hz, sr=SR):
    """Smoothed random envelope in ~[0, 1], wandering at rate_hz."""
    x = _band_noise(rng, n, 0.01, rate_hz, sr)
    x = x / (np.abs(x).max() + 1e-9)
    return np.clip(0.5 + 0.5 * x, 0.0, 1.0)


def _chirp(freq_t, sr=SR):
    """Sine whose instantaneous frequency follows freq_t (Hz)."""
    phase = 2 * np.pi * np.cumsum(freq_t) / sr
    return np.sin(phase)


# ================= v4: alley reverb, loudness, bus dynamics ======

def alley_impulse_response(seed=11, sr=SR, length_s=1.5):
    """Generated stereo alley IR, shape (2 out, 2 in, N).

    A narrow street between hard walls: discrete early taps
    (opposite wall ~3 m, then 6/9/14/21 m returns, each darker
    and panned alternately as the reflection crosses the street)
    over a diffuse tail whose decay is frequency-dependent --
    HF dies in ~0.12 s, low-mid rolls for ~0.55 s -- which is
    what makes a tail read as "wet street" instead of a hall.
    Cross terms (L->R, R->L) are quieter, later and darker than
    the direct terms. Each direct IR is energy-normalised
    (sum of squares = 1) so the wet gain means the same thing
    regardless of IR length. Deterministic in `seed`; uses its
    own RNG stream so v3's dry layers keep their exact noise.
    """
    rng = np.random.default_rng(seed + 99991)
    n = int(length_s * sr)
    t = np.arange(n) / sr
    build = 1.0 - np.exp(-t / 0.009)          # diffuse build-up
    # v5: taus shortened -- Schroeder RT60 measured 3.4 s
    # broadband in v4 (hall, not alley) and the long low-mid
    # tail was a mud source; HF still dies fastest.
    # v6: HF taus shortened again -- v5 RT60 was still 1.27 s
    # at 5-11 kHz (a hall tail on a street); low-mid stays the
    # longest decay so the alley still rolls.
    bands = ((90, 420, 0.30, 0.80), (420, 1600, 0.22, 0.95),
             (1600, 5000, 0.12, 0.60), (5000, 11000, 0.06, 0.28))
    # (delay s, gain, band top Hz, cross-channel emphasis)
    taps = ((0.018, 0.55, 7000, 0.75), (0.037, 0.42, 5600, 1.0),
            (0.058, 0.33, 4400, 0.8), (0.083, 0.25, 3400, 1.0),
            (0.121, 0.18, 2600, 0.85), (0.173, 0.12, 2000, 1.0))
    irs = np.zeros((2, 2, n))
    for out_ch in (0, 1):
        for in_ch in (0, 1):
            cross = out_ch != in_ch
            tail = np.zeros(n)
            for lo, hi, tau, g in bands:
                if cross and hi > 5000:
                    g *= 0.35                 # crossing eats HF
                tail += g * _band_noise(rng, n, lo, hi,
                                        slope=-0.25) \
                    * np.exp(-t / tau) * build
            ir = 0.85 * tail
            for delay, g, top, emph in taps:
                bn = int(0.012 * sr)
                burst = _band_noise(rng, bn, 220, top,
                                    slope=-0.4) \
                    * _env(bn, 0.0015, 0.004)
                i0 = int((delay + (0.009 if cross else 0.0)) * sr)
                gg = g * (emph if cross else 1.15 - 0.4 * emph)
                ir[i0:i0 + bn] += gg * burst
            if cross:
                ir *= 0.55
            irs[out_ch, in_ch] = ir
    # energy-normalise on the direct terms; cross keeps its ratio
    for in_ch in (0, 1):
        e = np.sqrt((irs[in_ch, in_ch] ** 2).sum()) + 1e-12
        irs[:, in_ch] /= e
    return irs


def _convolve_send(send, irs):
    """Stereo-in/stereo-out FFT convolution of `send` with the
    2x2 IR set, truncated to the send length (tails past the
    scene end are cut by the master fade anyway)."""
    n = len(send)
    size = 1 << int(np.ceil(np.log2(n + irs.shape[2])))
    wet = np.zeros((n, 2))
    send_spec = [np.fft.rfft(send[:, ch], size) for ch in (0, 1)]
    for out_ch in (0, 1):
        acc = None
        for in_ch in (0, 1):
            prod = send_spec[in_ch] \
                * np.fft.rfft(irs[out_ch, in_ch], size)
            acc = prod if acc is None else acc + prod
        wet[:, out_ch] = np.fft.irfft(acc, size)[:n]
    return wet


# BS.1770 K-weighting biquads at 48 kHz (pre-filter shelf +
# RLB high-pass), applied via FFT frequency response: exact
# enough for a gated integrated measurement over seconds, and
# keeps the engine numpy-only.
_K_SHELF_B = (1.53512485958697, -2.69169618940638, 1.19839281085285)
_K_SHELF_A = (1.0, -1.69065929318241, 0.73248077421585)
_K_HP_B = (1.0, -2.0, 1.0)
_K_HP_A = (1.0, -1.99004745483398, 0.99007225036621)


def integrated_lufs(buf, sr=SR):
    """BS.1770 gated integrated loudness (LUFS) of stereo `buf`.

    K-weighted, 400 ms blocks at 75% overlap, absolute gate
    -70 LUFS then relative gate -10 LU, -0.691 offset. Validated
    against ffmpeg loudnorm's input_i in tests/test_sound_v4.py
    (agreement within ~0.3 LU on this material).
    """
    x = np.asarray(buf, dtype=np.float64)
    n = len(x)
    freqs = np.fft.rfftfreq(n, 1 / sr)
    z = np.exp(-2j * np.pi * freqs / sr)

    def resp(b, a):
        return (b[0] + b[1] * z + b[2] * z ** 2) \
            / (a[0] + a[1] * z + a[2] * z ** 2)

    h = resp(_K_SHELF_B, _K_SHELF_A) * resp(_K_HP_B, _K_HP_A)
    kw = np.fft.irfft(np.fft.rfft(x, axis=0) * h[:, None], n,
                      axis=0)
    block = int(0.400 * sr)
    hop = int(0.100 * sr)
    if n < block:
        ms = float((kw ** 2).mean(axis=0).sum())
        return -0.691 + 10 * np.log10(ms + 1e-12)
    powers = []
    for i in range(0, n - block + 1, hop):
        seg = kw[i:i + block]
        # channel-summed mean square (BS.1770 channel weights 1.0)
        powers.append(float((seg ** 2).mean(axis=0).sum()))
    powers = np.array(powers)
    loud = -0.691 + 10 * np.log10(powers + 1e-12)
    keep = loud > -70.0
    if not keep.any():
        return float(loud.max())
    rel = -0.691 + 10 * np.log10(powers[keep].mean()) - 10.0
    keep &= loud > rel
    return float(-0.691 + 10 * np.log10(powers[keep].mean()
                                        + 1e-12))


def _bus_compress(buf, thresh_db=-13.0, ratio=1.8,
                  attack_s=0.012, release_s=0.19, sr=SR):
    """Feedforward bus compressor, linked stereo, block-rate
    envelope (64-sample blocks). Tames the sustained train /
    thunder body so the loudness lift does not have to come
    from peak limiting alone; attack is slow enough that the
    thunder crack transient passes mostly uncompressed."""
    block = 64
    n_blocks = int(np.ceil(len(buf) / block))
    padded = np.zeros((n_blocks * block, 2))
    padded[:len(buf)] = buf
    peak = np.abs(padded).reshape(n_blocks, block, 2).max(axis=(1, 2))
    a_att = math.exp(-block / (attack_s * sr))
    a_rel = math.exp(-block / (release_s * sr))
    env = np.empty(n_blocks)
    cur = 0.0
    for i, p in enumerate(peak):
        a = a_att if p > cur else a_rel
        cur = a * cur + (1 - a) * p
        env[i] = cur
    env_db = 20 * np.log10(env + 1e-9)
    over = np.maximum(env_db - thresh_db, 0.0)
    gain_db = -over * (1.0 - 1.0 / ratio)
    gain = np.repeat(10 ** (gain_db / 20), block)[:len(buf)]
    # smooth gain steps (1 ms) so block rate cannot zipper
    ker = np.ones(48) / 48
    gain = np.convolve(gain, ker, mode="same")
    return buf * gain[:, None]


def _soft_limit(buf, knee=0.62, ceil=0.785):  # v5 knee up
    """Soft-knee peak limiter: identity below `knee`, tanh
    approach to `ceil` above it. Asymptote under PEAK_CAP."""
    over = np.abs(buf) - knee
    return np.where(over > 0,
                    np.sign(buf) * (knee + (ceil - knee)
                                    * np.tanh(over / (ceil - knee))),
                    buf)


# v9 true-peak ceiling: v8 measured -1.54 dBTP at a
# -2.11 dBFS sample peak -- 0.57 dB of intersample overshoot
# the sample-domain limiter cannot see, eating the AAC
# headroom the -1 dBTP gate exists to protect.
# v10: -1.65 -> -1.78 -- v9 measured -1.69 dBTP; a little
# more AAC margin, bought with slightly deeper peak shaving
# (crest cost reported in tests/test_sound_v10.py).
TRUE_PEAK_CEIL_DB = -1.78


def _true_peak_limit(buf, ceil_db=TRUE_PEAK_CEIL_DB, factor=4):
    """Soft-knee limiter in the 4x-oversampled domain (v9).

    FFT-oversample, tanh-limit above 90% of the ceiling,
    FFT-downsample.  The brickwall downsample can re-create
    a little overshoot, so the ceiling sits below the
    measured target and the loudness loop iterates it;
    measured result is in tests/test_sound_v9.py.  Whole-file
    FFT assumes periodic ends -- the master fade already
    takes both ends to ~0 before this runs."""
    x = np.asarray(buf, dtype=np.float64)
    n = len(x)
    ceil = 10 ** (ceil_db / 20.0)
    knee = 0.90 * ceil
    spec = np.fft.rfft(x, axis=0)
    up = np.fft.irfft(spec, factor * n, axis=0) * factor
    over = np.abs(up) - knee
    up = np.where(over > 0,
                  np.sign(up) * (knee + (ceil - knee)
                                 * np.tanh(over / (ceil - knee))),
                  up)
    down_spec = np.fft.rfft(up, axis=0)[:n // 2 + 1] / factor
    return np.fft.irfft(down_spec, n, axis=0)


def render_soundtrack(duration=14.0, walk_spans=((0.0, 5.0),
                                                 (10.5, 14.0)),
                      seed=11):
    """Public API (unchanged since v3). See module docstring."""
    return _render_impl(duration, walk_spans, seed)


def render_soundtrack_stems(duration=14.0,
                            walk_spans=((0.0, 5.0), (10.5, 14.0)),
                            seed=11):
    """(mix, stems) for ear-proof masking measurement (v5).

    Stems are pre-master (before arc/EQ/compression): `rain`
    is the ducked rain bed, `events` is everything else dry,
    `wet` is the alley-reverb return. rain+events+wet is the
    pre-width mix; ratios between stems are what masking
    checks need and survive the master chain approximately.
    """
    return _render_impl(duration, walk_spans, seed,
                        return_stems=True)


def _render_impl(duration, walk_spans, seed, return_stems=False):
    rng = np.random.default_rng(seed)
    # v4 layers draw from their own stream so every v3 dry layer
    # keeps its exact v3 noise (before/after stays attributable).
    rng_v4 = np.random.default_rng(seed + 7919)
    # v6 layers likewise draw from their own stream.
    rng_v6 = np.random.default_rng(seed + 31337)
    # v7 presence-slap layer likewise.
    rng_v7 = np.random.default_rng(seed + 424243)
    n = int(duration * SR)
    t = np.arange(n) / SR
    buf = np.zeros((n, 2))
    # v4 alley-reverb send. Each event section snapshots the dry
    # bus before it renders and commits its difference at its own
    # send level, so placement/pan code stays untouched and the
    # send is exactly "what that event added".
    send = np.zeros((n, 2))

    def _mark():
        return buf.copy()

    def _commit(before, amount):
        send[:] += (buf - before) * amount

    rain_mark = _mark()

    # ================= rain: three depths, drifting intensity ====
    # Slow intensity: incommensurate swells + a random walk, so the
    # rain breathes over ~5-10 s instead of looping audibly.
    intensity = (0.82
                 + 0.13 * np.sin(2 * np.pi * 0.061 * t + 1.0)
                 + 0.09 * np.sin(2 * np.pi * 0.023 * t + 4.0)
                 + 0.22 * (_slow_env(rng, n, 0.15) - 0.5))
    intensity = np.clip(intensity, 0.55, 1.2)

    # far wash: mostly correlated between ears (distant = narrow),
    # dark, gives the rain its body under the hiss.
    wash_common = _band_noise(rng, n, 380, 2600, slope=-0.45)
    for ch in (0, 1):
        wash = 0.65 * wash_common \
            + 0.35 * _band_noise(rng, n, 380, 2600, slope=-0.45)
        buf[:, ch] += 0.052 * wash * intensity

    # mid patter: decorrelated, granular amplitude (thousands of
    # small hits averaged by the ear, but not a steady hiss).
    # v3: band pulled down (700-5600, steeper tilt) so the body
    # sits in 500 Hz-2 kHz and 4-8 kHz hiss stops dominating.
    for ch in (0, 1):
        patter = _band_noise(rng, n, 700, 5600, slope=-0.50)  # v6 tilt
        # v6: deeper grain contrast (was 0.45+0.75e) -- rain
        # envelope CV measured 0.107, steady-hiss territory;
        # mean level is held (~0.80 vs 0.825) so only the
        # texture changes, not the bed loudness.
        # v10: contrast deepened again (v9 rain CV 0.130),
        # layer gain trimmed so grain POWER (not just mean)
        # is held -- holding only the mean raised bed RMS
        # +0.17 dB and cost 0.27 LU of LRA in the first pass.
        grain = 1.61 * _slow_env(rng, n, 28.0)
        buf[:, ch] += 0.105 * patter * grain * intensity
    # v6 air patter: the finest drops on hard surfaces, 5.5-13
    # kHz, heavily grained. v5 rain had 0.5% of energy in the
    # 10-16 kHz air band (dull top); this restores a top octave
    # without lifting the 2-5 kHz presence band. Own RNG stream.
    for ch in (0, 1):
        air = _band_noise(rng_v6, n, 5500, 13000, slope=-0.35)
        grain = 1.60 * _slow_env(rng_v6, n, 34.0)  # v10 power-held
        buf[:, ch] += 0.0232 * air * grain * intensity
    # awning/roof layer: a harder, more resonant patter overhead,
    # amplitude-gated in patches as gusts move across the roof.
    for ch in (0, 1):
        roof = _band_noise(rng, n, 1100, 4200, slope=-0.42)
        patch = 1.50 * _slow_env(rng, n, 0.6) ** 2  # v10 power-held
        buf[:, ch] += 0.0246 * roof * patch * intensity
    # v4 tin-awning resonance: three inharmonic sheet modes rung
    # by the roof patter, amplitude following the same gust
    # patches, phase-split per ear. Quiet -- it should read as
    # "metal overhead", not as a tone. Not ear-verified.
    for ch, ph in ((0, 0.0), (1, 1.7)):
        ring_env = (0.25 + 0.9 * _slow_env(rng_v4, n, 0.6) ** 2) \
            * (0.6 + 0.4 * _slow_env(rng_v4, n, 3.0))
        ring = sum(a * np.sin(2 * np.pi * f * t + ph + 0.9 * k)
                   for k, (f, a) in enumerate(
                       ((317, 1.0), (523, 0.6), (791, 0.35))))
        buf[:, ch] += 0.008 * ring * ring_env * intensity
    # v4 street layer: rain hitting asphalt/standing water at
    # ground level -- darker and grainier than the mid patter,
    # the layer that puts the listener IN the street rather than
    # under the awning. Plus sparse puddle bubbles (short
    # pitch-rising sine blips) near the feet.
    for ch in (0, 1):
        street = _band_noise(rng_v4, n, 260, 1900, slope=-0.5)
        grain = 1.49 * _slow_env(rng_v4, n, 19.0)  # v10 power-held
        buf[:, ch] += 0.0365 * street * grain * intensity
    bubble_t = 0.35
    while bubble_t < duration - 0.3:
        bn = int(rng_v4.uniform(0.05, 0.11) * SR)
        f0 = rng_v4.uniform(380, 640)
        bubble = _chirp(f0 * (1 + 0.9 * np.arange(bn) / bn)) \
            * _env(bn, 0.004, bn / SR * 0.4)
        gl, gr = _pan_gains(rng_v4.uniform(-0.7, 0.7))
        g = rng_v4.uniform(0.012, 0.030)
        _place(buf, bubble, bubble_t, g * gl, g * gr)
        bubble_t += rng_v4.uniform(0.25, 0.9)

    # near drops: individual splat grains, density follows the
    # intensity drift; a sparse loud layer over a denser quiet one.
    splats = []
    for _ in range(18):
        sn = int(rng.uniform(0.035, 0.09) * SR)
        lo = rng.uniform(900, 1800)
        g = _band_noise(rng, sn, lo, rng.uniform(3800, 6500),
                        slope=-0.55) * _env(sn, 0.002, sn / SR * 0.32)
        # tiny resonant ping inside the splat (drop on hard surface)
        f0 = rng.uniform(1400, 2600)
        g = g + 0.15 * np.sin(2 * np.pi * f0 * np.arange(sn) / SR) \
            * _env(sn, 0.001, 0.012)
        splats.append(g)
    for rate, g_lo, g_hi in ((42.0, 0.024, 0.062),
                             (7.0, 0.055, 0.105)):  # v5 splat top
        tt_drop = rng.uniform(0, 0.1)
        while tt_drop < duration - 0.15:
            k = min(int(tt_drop * SR), n - 1)
            if rng.random() < intensity[k]:
                g = rng.uniform(g_lo, g_hi)
                gl, gr = _pan_gains(rng.uniform(-0.85, 0.85))
                _place(buf, splats[rng.integers(len(splats))],
                       tt_drop, g * gl, g * gr)
            tt_drop += rng.exponential(1.0 / rate)

    # rain is already diffuse; a whisper of send glues it to the
    # same street the events echo in (more would just muddy it)
    _commit(rain_mark, 0.05)
    # v5: lift the rain bed out of the dry bus so it can be
    # sidechain-ducked around footfalls / the envelope grip
    # before the reverb stage. Addition is commutative, so every
    # later layer is unchanged; the bed returns (ducked) below.
    rain_bed = buf.copy()
    buf[:] = 0.0

    # ================= distant city ==============================
    # v3: hum halved -- at v2 level it plus the traffic wash put
    # 27% of quiet-rain energy under 120 Hz, a rumble bed the ear
    # reads as machinery, not weather.
    # v6: hum/traffic trimmed again -- v5 rain window still
    # carried 5.4% sub (20-60 Hz) energy, machinery under rain.
    hum = 0.004 * np.sin(2 * np.pi * 50 * t) \
        + 0.0025 * np.sin(2 * np.pi * 100 * t + 0.7) \
        + 0.0010 * np.sin(2 * np.pi * 150 * t + 1.9)
    buf[:, 0] += hum
    buf[:, 1] += hum
    # traffic wash: low, slow surges, slightly wider than the hum
    for ch in (0, 1):
        surge = 0.5 + 0.7 * _slow_env(rng, n, 0.08)
        buf[:, ch] += 0.016 * _band_noise(rng, n, 60, 260,
                                          slope=-0.3) * surge
    # one far horn, well under the rain, left of centre
    city_mark = _mark()
    if duration >= 9.0:
        ht = min(duration - 2.4, 11.7)
        hn = int(0.85 * SR)
        ht_arr = np.arange(hn) / SR
        horn_env = np.minimum(ht_arr / 0.16, 1.0) \
            * np.exp(-np.maximum(ht_arr - 0.45, 0) / 0.22)
        # dual-tone horn: two fundamentals with a short harmonic
        # series each and a breath of valve noise; distance eats
        # the top, so harmonics roll off fast. Not ear-verified.
        horn = (np.sin(2 * np.pi * 392 * ht_arr)
                + 0.8 * np.sin(2 * np.pi * 494 * ht_arr)
                + 0.30 * np.sin(2 * np.pi * 784 * ht_arr + 0.4)
                + 0.22 * np.sin(2 * np.pi * 988 * ht_arr + 1.1)
                + 0.10 * np.sin(2 * np.pi * 1176 * ht_arr + 2.0)
                + 0.06 * np.sin(2 * np.pi * 1482 * ht_arr + 0.2)
                + 0.12 * _band_noise(rng, hn, 700, 2400,
                                     slope=-0.5)) * horn_env
        gl, gr = _pan_gains(-0.55)
        _place(buf, horn, ht, 0.013 * gl, 0.013 * gr)
        # faint street reflection, later and darker-side swapped
        _place(buf, horn, ht + 0.19, 0.004 * gr, 0.004 * gl)
        # v4 distant siren: a slow wail far down the cross-street
        # after the thunder, drifting R->L. Peak ~-40 dBFS
        # pre-master: felt in the rain gaps, never a story beat.
        # v11: it now APPROACHES. One distance trajectory drives
        # every cue so they agree with each other: along-track
        # position x (0 at closest approach, ~13.1 s, between
        # the 12.69/13.29 s footfalls; the approach is kept
        # late so the weakest 12.08 s grate step is not under
        # the loudest siren -- earlier/wider approaches cost
        # that step 0.3-0.7 dB of presence proxy, apparently
        # via bus-compressor gain reduction from the sustained
        # mid-band wail, since its harsh band fell too), prox =
        # 1/sqrt(1+x^2) for a unit lateral offset. Gain follows
        # prox, harmonics open with prox (air absorption lifts
        # as it nears), pitch carries the radial-velocity
        # Doppler shape -x/(1+x^2) (+1.4% approaching, 0 at the
        # pass, -1.3% receding -- a cross-street radial
        # component, not a head-on pass), pan is tanh(x) so
        # angular motion concentrates near the pass instead of
        # the old linear drift, and two darker building
        # reflections sit at a relative level that FALLS as the
        # direct sound nears (direct/reverb distance cue).
        # Presence therefore arrives as narrowband 3rd/4th
        # harmonic opening, not broadband level over the
        # footsteps; the noise breath is trimmed for the same
        # reason. Not ear-verified: cues are measured, not heard.
        # v12: balance/presence rebalance of that trajectory
        # (see module docstring): closest approach 13.10 ->
        # 13.03 s, fade tail 1.3 -> 0.85 s, asymmetric pan
        # extents 0.35 approaching / 0.65 receding, mid-band
        # recipe trimmed to fund the 3rd/4th opening.  The
        # v11 outro balance was -0.32 dB = right-heavy
        # (10*log10(L/R)); the loud approach plus truncated
        # left recede is what v12 completes.
        # v13: presence was still distant in v12 (proxy
        # -1.05 dB) and the outro still -0.11 dB right:
        # closest approach 13.03 -> 13.00 s, fade tail
        # 0.85 -> 0.78 s, pan extents 0.32/0.70, and a
        # small prox-riding 5th harmonic funded from the
        # fundamental (see module docstring).
        _commit(city_mark, 0.50)  # horn: distant = wet ratio
        siren_mark = _mark()
        st0, st1 = 10.05, min(duration - 0.15, 13.85)
        if st1 > st0 + 1.0:
            sn_n = int((st1 - st0) * SR)
            st_arr = np.arange(sn_n) / SR
            u_s = st_arr / (st1 - st0)
            x_s = (u_s - 0.775) / 0.22
            prox = 1.0 / np.sqrt(1.0 + x_s ** 2)
            dop_s = 1.0 + 0.028 * (-x_s / (1.0 + x_s ** 2))
            wail_f = (660 + 185 * np.sin(2 * np.pi * 0.14 * st_arr
                                         - 0.6)) * dop_s
            fund = _chirp(wail_f)
            harm2 = _chirp(2 * wail_f)
            # harmonic gains ride prox: far = fundamental only
            # (v11 spans roughly 0.19/0.12 far to 0.26/0.32
            # at closest for 2nd/3rd; v12 spans 0.17/0.13 far
            # to 0.23/0.37, 4th 0.06 -> 0.19, fundamental
            # 0.935 -> 0.82: presence comes from harmonic
            # share, mid from less -- a first v12 pass with
            # the longer tail at v11 recipe pushed mid proxy
            # to +1.30, past the distant cap, while presence
            # stem only reached -0.55; v13 fundamental
            # 0.82 -> 0.74, 3rd far/closest 0.10/0.39,
            # 4th 0.04/0.22, new 5th 0.03/0.11 -- the 5th
            # sits at 2.4-4.2 kHz, inside the presence
            # band, where the 3rd (1.4-2.5 kHz) only
            # reaches its edge)
            siren = 0.74 * fund \
                + (0.14 + 0.07 * prox) * harm2 \
                + (0.05 + 0.34 * prox) * _chirp(3 * wail_f) \
                + (0.01 + 0.21 * prox) * _chirp(4 * wail_f) \
                + (0.005 + 0.10 * prox) * _chirp(5 * wail_f) \
                + 0.036 * _band_noise(rng_v4, sn_n, 500, 1400,
                                      slope=-0.5)
            # building-occlusion flutter: slow, shallow, and
            # incommensurate so it never reads as tremolo
            occ = 0.95 + 0.05 * np.sin(2 * np.pi * 0.53 * st_arr
                                       + 1.3) \
                * np.sin(2 * np.pi * 0.21 * st_arr)
            siren_env = np.minimum(st_arr / 1.1, 1.0) \
                * np.minimum((st1 - st0 - st_arr) / 0.78, 1.0) \
                * (0.64 + 0.40 * prox) * occ
            siren = siren * siren_env
            pan_s = -np.where(x_s < 0, 0.32, 0.70) \
                * np.tanh(0.9 * x_s)
            i0 = int(st0 * SR)
            # v11 gain was 0.0223; v12 uses 0.0192 -- the
            # shorter fade tail adds ~2 dB of siren energy
            # inside the outro window, so the trim keeps the
            # mid proxy distant (+0.83 vs v11 +0.97) while
            # the early approach over the 12.08 s step gets
            # quieter, not louder.  v13 gain 0.0208: the
            # fundamental trim pays for it in the mid band
            # (proxy +0.83 -> +0.73) while presence rises.
            buf[i0:i0 + sn_n, 0] += 0.0208 * siren \
                * np.cos((pan_s + 1) * math.pi / 4)
            buf[i0:i0 + sn_n, 1] += 0.0208 * siren \
                * np.sin((pan_s + 1) * math.pi / 4)
            # building reflections: darker (fundamental + a
            # little 2nd, no presence harmonics), delayed
            # 85/190 ms, panned across the street, relative
            # gain (1.25-0.55*prox) so they loom when far and
            # yield to the direct sound as it approaches
            # tap gains kept low: reflections are coherent
            # copies of the tone, and at 0.14/0.08 they summed
            # constructively in the mono spectrum over the
            # 12.08/12.69 s steps (+1 dB mid share, step
            # presence/harsh proxies down ~0.5-1.2 dB);
            # v12 trims them 0.08/0.045 -> 0.07/0.04 as part
            # of the mid-band funding above
            refl = (fund + 0.20 * harm2) * siren_env
            for delay_s, tap_g, pan_flip in ((0.085, 0.07, -0.8),
                                             (0.190, 0.04, 0.5)):
                d_n = int(delay_s * SR)
                seg = refl[:-d_n] * tap_g \
                    * (1.25 - 0.55 * prox[:-d_n])
                pan_r = pan_flip * pan_s[:-d_n]
                j0 = i0 + d_n
                buf[j0:j0 + len(seg), 0] += 0.0208 * seg \
                    * np.cos((pan_r + 1) * math.pi / 4)
                buf[j0:j0 + len(seg), 1] += 0.0208 * seg \
                    * np.sin((pan_r + 1) * math.pi / 4)
        _commit(siren_mark, 0.50)  # same alley send as v10 city
    else:
        _commit(city_mark, 0.50)   # distant = wettest ratio

    # ================= neon buzz + flicker crackle ===============
    neon_mark = _mark()
    flick = np.array([_flicker(tt, 0.0) for tt in t[::240]])
    flick = np.repeat(flick, 240)[:n]
    # smooth the gate so brightness steps do not click
    gate_raw = 0.30 + 1.7 * np.clip(0.95 - flick, 0, 0.7)
    ker = np.ones(480) / 480
    buzz_gate = np.convolve(gate_raw, ker, mode="same")
    # 100 Hz fundamental: neon ballast buzz is 2x mains, and the
    # mains here is 50 Hz (v2 used the US 120 Hz stack).
    buzz = sum(a * np.sin(2 * np.pi * 100 * k * t + 0.3 * k)
               for k, a in ((1, 1.0), (2, 0.50), (3, 0.30),
                            (4, 0.16), (6, 0.08), (8, 0.04)))
    # breathy fizz on top, decorrelated per ear (v2 shared one
    # fizz between channels, which pinned the sign to centre)
    for ch, g in ((0, 0.0085), (1, 0.0055)):
        fizz = 0.35 * _band_noise(rng, n, 3000, 8000)
        buf[:, ch] += g * (buzz + fizz) * buzz_gate
    # crackle grains where the sign actually dips
    dip_idx = np.flatnonzero(flick[::240] < 0.82)
    crackle = _band_noise(rng, int(0.02 * SR), 2500, 11000) \
        * _env(int(0.02 * SR), 0.001, 0.006)
    for idx in dip_idx[::3]:
        if rng.random() < 0.75:
            g = rng.uniform(0.015, 0.045)
            _place(buf, crackle, idx * 240 / SR + rng.uniform(0, 0.01),
                   g, g * 0.7)

    _commit(neon_mark, 0.16)      # sign is close, mostly dry

    # ================= elevated train pass =======================
    train_mark = _mark()
    span = TRAIN_END - TRAIN_START
    tt = np.clip((t - TRAIN_START) / span, 0, 1)
    inside = (t >= TRAIN_START - 0.7) & (t <= TRAIN_END + 0.9)
    # distance gain: slower build on approach, longer recede tail
    dist = np.where(tt < 0.5,
                    np.sin(np.pi * tt) ** 1.35,
                    np.sin(np.pi * np.clip(tt, 0, 0.985)) ** 0.95)
    dist = np.where(inside, dist, 0.0)
    # widen the tails a touch beyond the frame-crossing constants
    tail = np.exp(-np.maximum(TRAIN_START - t, 0) / 0.35) \
        * np.exp(-np.maximum(t - TRAIN_END, 0) / 0.55)
    dist = dist * np.where((t >= TRAIN_START) & (t <= TRAIN_END),
                           1.0, tail)
    pan_t = np.clip(2 * tt - 1, -1, 1) * 0.82
    pan_l = np.cos((pan_t + 1) * math.pi / 4)
    pan_r = np.sin((pan_t + 1) * math.pi / 4)

    # Doppler factor: +5.5% approaching, -5.5% receding, crossing
    # zero at the pass point; tones glide, they do not step.
    doppler = 1.0 + 0.055 * np.cos(np.pi * tt)
    # Filter sweep by band crossfade. v3: brightness peaks AT the
    # pass point (closest = least air absorption) and falls both
    # ways, steeper on the recede; v2 was brightest far away and
    # dullest (6% energy 4-8 kHz) right at the pass.
    bright = 0.40 + 0.85 * np.sin(np.pi * np.clip(tt, 0, 1)) ** 0.8 \
        * (1.0 - 0.35 * tt)
    dark = 0.80 + 0.50 * tt                  # 0.80 -> 1.30
    for ch, pan_g in ((0, pan_l), (1, pan_r)):
        lo = _band_noise(rng, n, 90, 650, slope=-0.2)
        mid = _band_noise(rng, n, 650, 2400, slope=-0.3)
        hi = _band_noise(rng, n, 2400, 7500, slope=-0.5)
        whoosh = 0.11 * lo * dark + 0.32 * mid \
            + 0.30 * hi * bright
        buf[:, ch] += whoosh * dist * pan_g
        # carriage rumble with bogie-rate amplitude ripple
        ripple = 0.75 + 0.45 * np.sin(2 * np.pi * 2.3 * t
                                      + 1.7 * ch)
        buf[:, ch] += 0.085 * _band_noise(rng, n, 40, 150) \
            * dist * ripple * (0.55 + 0.45 * pan_g)
    # motor hum + rail sing, pitch gliding with the Doppler factor
    motor = (0.55 * _chirp(88 * doppler)
             + 0.34 * _chirp(176 * doppler)
             + 0.16 * _chirp(264 * doppler)
             + 0.07 * _chirp(352 * doppler)
             + 0.06 * _chirp(940 * doppler)
             + 0.04 * _chirp(1410 * doppler))
    buf[:, 0] += 0.050 * motor * dist * pan_l
    buf[:, 1] += 0.050 * motor * dist * pan_r
    # faint brake squeal on the approach: two wavering partials
    # with slow AM so it breathes instead of sitting as a test
    # tone; mostly left. Not ear-verified.
    sq_env = dist * np.clip(1 - tt * 1.6, 0, 1) \
        * (0.55 + 0.45 * np.sin(2 * np.pi * 5.1 * t)) \
        * (0.7 + 0.3 * np.sin(2 * np.pi * 0.9 * t + 1.0))
    squeal = _chirp((2900 - 500 * tt) * doppler
                    + 45 * np.sin(2 * np.pi * 6.3 * t)) \
        + 0.45 * _chirp((4350 - 750 * tt) * doppler
                        + 60 * np.sin(2 * np.pi * 6.3 * t + 0.5))
    buf[:, 0] += 0.008 * squeal * sq_env
    buf[:, 1] += 0.005 * squeal * sq_env
    # v4 air-brake release: a breathy HF hiss swell just after
    # the pass point (brakes easing as it clears the station
    # throat), panned with the train, AM-chopped by the bogies
    # passing. Sits under the whoosh; the squeal is the pitch
    # cue, this is the air. Not ear-verified.
    brake_env = dist * np.exp(-((tt - 0.62) / 0.13) ** 2) \
        * (0.65 + 0.35 * np.sin(2 * np.pi * 2.3 * t))
    for ch, pan_g in ((0, pan_l), (1, pan_r)):
        hiss = _band_noise(rng_v4, n, 2200, 6800, slope=-0.45)
        buf[:, ch] += 0.020 * hiss * brake_env * pan_g

    # bogie clacks: pairs of metallic hits; pair spacing tightens
    # toward the pass point, then opens out as it recedes.
    def clack_grain(pitch):
        cn = int(0.16 * SR)
        ct_arr = np.arange(cn) / SR
        g = _band_noise(rng, cn, 900, 7000, slope=-0.3) \
            * _env(cn, 0.002, 0.028)
        for f0, a, dec in ((185, 0.50, 0.055), (430, 0.38, 0.040),
                           (960, 0.28, 0.026), (2100, 0.16, 0.014),
                           (3400, 0.08, 0.008)):
            g = g + a * np.sin(2 * np.pi * f0 * pitch * ct_arr) \
                * _env(cn, 0.001, dec)
        return g

    clacks = [clack_grain(p) for p in (0.94, 1.0, 1.07)]
    rattle = _band_noise(rng, int(0.05 * SR), 900, 6000,
                         slope=-0.4) \
        * _env(int(0.05 * SR), 0.003, 0.016)
    ct = TRAIN_START + 0.15
    ci = 0
    while ct < TRAIN_END + 0.45:
        k = np.clip((ct - TRAIN_START) / span, 0, 1)
        g = 0.32 * float(np.sin(math.pi * min(k, 0.99)) ** 0.8)
        if ct > TRAIN_END:
            g *= math.exp(-(ct - TRAIN_END) / 0.4)
        pan = 0.82 * (2 * k - 1)
        gl, gr = _pan_gains(pan)
        pair_gap = 0.16 - 0.06 * math.sin(math.pi * k)
        grain = clacks[ci % len(clacks)]
        # v4: clacks Doppler-shift with the motor tones (resample
        # by the same factor) instead of sitting at fixed pitch
        # while everything else glides
        dop = 1.0 + 0.055 * math.cos(math.pi * k)
        grain = np.interp(np.arange(int(len(grain) / dop)) * dop,
                          np.arange(len(grain)), grain)
        _place(buf, grain, ct, g * gl, g * gr)
        _place(buf, grain, ct + pair_gap, g * 0.82 * gl,
               g * 0.82 * gr)
        # carriage rattle: a short burst of ticks after each pair
        for j in range(4):
            rg = g * rng.uniform(0.10, 0.22)
            _place(buf, rattle,
                   ct + pair_gap + 0.05 + j * rng.uniform(0.035, 0.06),
                   rg * gl, rg * gr)
        # spacing: 0.58 s far out, 0.36 s at the pass point
        ct += 0.58 - 0.22 * math.sin(math.pi * k)
        ci += 1

    _commit(train_mark, 0.30)     # elevated: street slap below it

    # ================= thunder ===================================
    thunder_mark = _mark()
    # crack first (broadband snap), then a rolling body of several
    # darkening swells, a pitch-dropping sub, and decorrelated
    # echo tails so it fills the street instead of sitting mono.
    # v3 rebalance: v2 measured 85% of thunder energy under
    # 60 Hz (centroid 149 Hz, crest 8.8 dB) -- a sub wall with
    # the crack buried. Now the crack and a 180 Hz-1.8 kHz body
    # carry the strike, the sub is support only, and the rolling
    # swells live in 60-650 Hz instead of 26-420 Hz.
    crack_n = int(0.6 * SR)
    # shared component keeps the strike located; per-ear noise
    # around it gives width without phasey full decorrelation
    crack_common = _band_noise(rng, crack_n, 500, 11000,
                               slope=-0.35) \
        * _env(crack_n, 0.002, 0.075)
    # v8: channel gains equalised (v7 thunder balance was
    # +0.77 dB left; the strike should sit centre, width comes
    # from the decorrelated noise, not a level tilt)
    for ch, cg in ((0, 0.52), (1, 0.51)):  # v5 crack crest up
        crack = 0.65 * _band_noise(rng, crack_n, 500, 11000,
                                   slope=-0.35) \
            * _env(crack_n, 0.002, 0.075) + 0.45 * crack_common
        crack += 0.72 * _band_noise(rng, crack_n, 180, 1800,
                                    slope=-0.3) \
            * _env(crack_n, 0.004, 0.28)
        crack += 0.45 * _band_noise(rng, crack_n, 90, 500) \
            * _env(crack_n, 0.006, 0.40)
        seg = np.zeros((crack_n, 2))
        seg[:, ch] = crack * cg
        i0 = int((THUNDER_T + 0.13) * SR)
        end = min(len(buf), i0 + crack_n)
        if end > i0:
            buf[i0:end] += seg[:end - i0]
    # cracklet echoes off the buildings: short, darker, panned
    # away from the strike, so the crack has a street to live in
    for dt_c, cg, pan_c, top_c in ((0.38, 0.16, 0.55, 5200),
                                   (0.72, 0.10, -0.6, 3400),
                                   (1.15, 0.06, 0.35, 2200)):
        cn_c = int(0.35 * SR)
        echo = _band_noise(rng, cn_c, 300, top_c, slope=-0.5) \
            * _env(cn_c, 0.004, 0.11)
        echo += 0.7 * _band_noise(rng, cn_c, 140, 900, slope=-0.3) \
            * _env(cn_c, 0.006, 0.20)
        gl, gr = _pan_gains(pan_c)
        _place(buf, echo, THUNDER_T + dt_c, cg * gl, cg * gr)

    th_n = int(4.2 * SR)
    th_t = np.arange(th_n) / SR
    sub = _chirp(52 - 18 * np.clip(th_t / 1.6, 0, 1)) \
        * _env(th_n, 0.025, 0.70)
    _place(buf, sub, THUNDER_T + 0.15, 0.055, 0.055)  # v5 sub
    # rolling swells: (delay, length, band top, gain); each later
    # swell is darker and quieter -- the echo tail.
    for ch in (0, 1):
        for delay, length, top, g in (
                (0.16, 2.2, 650, 0.26),
                (0.55, 2.4, 480, 0.19),
                (1.05, 2.6, 340, 0.13),
                (1.70, 2.4, 220, 0.09),
                (2.45, 1.6, 140, 0.05)):
            sn = int(length * SR)
            swell_env = np.minimum(np.arange(sn) / SR / 0.16, 1.0) \
                * _env(sn, 0.16, length * 0.34)
            swell_env *= 0.7 + 0.5 * _slow_env(rng, sn, 1.6)
            body = 0.48 * _band_noise(rng, sn, 38, top, slope=-0.25) \
                * swell_env
            # v5: flatter tilt + less gain = less 250-500 mud
            body += 1.05 * _band_noise(rng, sn, 90, 900,
                                       slope=-0.15) * swell_env
            gg = g * (1.0 if ch == 0
                      else rng.uniform(0.90, 1.06))  # v8 balance
            seg = np.zeros((len(body), 2))
            seg[:, ch] = body * gg
            i0 = int((THUNDER_T + delay) * SR)
            end = min(len(buf), i0 + len(seg))
            if end > i0:
                buf[i0:end] += seg[:end - i0]

    # v4 rolling-tail cracklets: small secondary snaps scattered
    # through the roll, darkening and quietening as they go --
    # the strike re-breaking off rooftops, not one smooth swell.
    for j in range(14):
        dt_j = 0.35 + 1.9 * (j + rng_v4.uniform(0, 0.8)) / 14
        top_j = 6200 * math.exp(-dt_j / 1.1) + 900
        cn_j = int(0.22 * SR)
        snap = _band_noise(rng_v4, cn_j, 260, top_j, slope=-0.5) \
            * _env(cn_j, 0.003, 0.07)
        snap += 0.6 * _band_noise(rng_v4, cn_j, 120, 800,
                                  slope=-0.3) \
            * _env(cn_j, 0.005, 0.14)
        gl, gr = _pan_gains(rng_v4.uniform(-0.75, 0.75))
        g = 0.055 * math.exp(-dt_j / 1.3)
        _place(buf, snap, THUNDER_T + dt_j, g * gl, g * gr)
    _commit(thunder_mark, 0.55)   # wettest event in the scene

    # ================= footsteps =================================
    steps_mark = _mark()
    # heel thud, splash body, droplet spray, coat swish; L/R feet
    # differ in pitch, weight and pan, with a faint street echo.
    # v4 material variation: the walk crosses puddle -> wet
    # asphalt -> metal grate -> concrete slab, each with its own
    # heel weight/pitch, splash band/level, spray amount and
    # (grate/concrete) a resonant ring or hard slap. Sequence is
    # fixed so the surface story is the same every render.
    materials = {
        #            heel_g heel_f splash_g splash band   slap_g spray ring
        "puddle":   (0.75, 0.88, 1.25, (420, 4600), 0.55, 1.5, 0.0),
        "asphalt":  (1.00, 1.00, 1.00, (500, 5200), 0.55, 1.0, 0.0),
        # v8: grate/concrete splash up -- the weakest measured
        # footstep (12.1 s outro, -1.32 dB presence proxy) is a
        # hard-surface step with the least splash in the table
        # v10: floors up again -- that same grate step was
        # still the weakest in v9 (-0.00 dB presence proxy,
        # next step +1.05); splash/slap/spray rise, ring and
        # band keep the material identity.  Trade: material
        # splash contrast narrows toward asphalt.
        # v13: grate splash 0.80 -> 0.86, slap 0.50 ->
        # 0.62, spray 0.50 -> 0.65 -- the 12.08 s grate
        # step was again the weakest proxy in v12 (+1.43);
        # it measures +1.96 in v13 and the proxy minimum
        # moves to the 10.87 s thunder-tail step (+1.81).
        "grate":    (0.85, 1.12, 0.86, (700, 6000), 0.62, 0.65, 1.0),
        "concrete": (1.15, 1.06, 0.68, (800, 6500), 1.00, 0.35, 0.35),
    }
    material_seq = ("asphalt", "puddle", "asphalt", "asphalt",
                    "grate", "asphalt", "puddle", "concrete",
                    "asphalt", "puddle", "grate", "asphalt",
                    "concrete", "puddle", "asphalt", "asphalt")
    step_counter = 0
    for span_walk in walk_spans:
        for i, ft in enumerate(footfall_times(*span_walk)):
            if ft < 0.05 or ft > duration - 0.35:
                continue
            left = (i % 2 == 0)
            pan = -0.34 if left else 0.34
            gl, gr = _pan_gains(pan + rng.uniform(-0.06, 0.06))
            weight = rng.uniform(0.88, 1.12) * (1.0 if left else 0.93)
            pitch = rng.uniform(0.94, 1.04) * (0.97 if left else 1.03)
            (heel_g, heel_f, splash_g, splash_band, slap_g,
             spray_g, ring_g) = materials[
                 material_seq[step_counter % len(material_seq)]]
            step_counter += 1

            # v3: heel thud pulled up and down in gain (v2 put
            # 25% of the early segment in 60-120 Hz); the wet
            # slap/splash now carries the step.
            hn = int(0.16 * SR)
            heel = _chirp((95 - 35 * np.arange(hn) / hn)
                          * pitch * heel_f) \
                * _env(hn, 0.003, 0.035)
            heel += 0.7 * _band_noise(rng, hn, 120, 650) \
                * _env(hn, 0.002, 0.030)
            _place(buf, heel, ft, 0.075 * heel_g * weight * gl,
                   0.075 * heel_g * weight * gr)
            # grate/concrete ring: inharmonic metal modes (grate)
            # or a short hard slab resonance (concrete, quieter)
            if ring_g > 0:
                rn = int(0.28 * SR)
                rt = np.arange(rn) / SR
                ring = sum(a * np.sin(2 * np.pi * f * pitch * rt)
                           * _env(rn, 0.001, dec)
                           for f, a, dec in
                           ((618, 0.5, 0.09), (1244, 0.34, 0.06),
                            (1871, 0.22, 0.04), (2630, 0.12, 0.025)))
                _place(buf, ring, ft + 0.004,
                       0.045 * ring_g * weight * gl,
                       0.045 * ring_g * weight * gr)

            sn = int(0.30 * SR)
            splash = _band_noise(rng, sn, splash_band[0],
                                 splash_band[1], slope=-0.30) \
                * _env(sn, 0.005, 0.075)
            # v6: wet-slap HF up (0.45 -> 0.55) for step clarity
            splash += 0.55 * _band_noise(rng, sn, 1800, 9000,
                                         slope=-0.5) \
                * _env(sn, 0.003, 0.035)
            # wet slap: the flat of the shoe hitting standing water
            splash += slap_g * _band_noise(rng, sn, 700, 2600,
                                           slope=-0.2) \
                * _env(sn, 0.002, 0.022)
            # v7 presence slap: the v6 footstep masking proxy
            # regressed in the 2-5 kHz band (mean +0.99, min
            # -1.94 dB vs rain ref) even as the stem ratio
            # improved -- the step needs energy where the ear
            # locates it, not just a deeper rain duck (which
            # lowers the proxy numerator).  Own RNG stream so
            # every existing layer keeps its exact noise.
            # v13: 0.55 -> 0.60 -- the footstep stem minimum
            # (1.81 s intro asphalt step) was flat at +2.52
            # through v11/v12 while proxies moved around it;
            # it measures +2.61 in v13, mean +4.19 -> +4.56.
            splash += 0.60 * _band_noise(rng_v7, sn, 1900, 5200,
                                         slope=-0.35) \
                * _env(sn, 0.002, 0.042)
            _place(buf, splash, ft + 0.012,
                   0.24 * splash_g * weight * gl,
                   0.24 * splash_g * weight * gr)
            # droplet spray kicked up after the splash
            # (v7: +40% -- spray is the presence/harsh tail of
            # the step inside the masking window)
            for _ in range(8):
                g = rng.uniform(0.028, 0.084) * weight * spray_g
                dgl, dgr = _pan_gains(pan + rng.uniform(-0.3, 0.3))
                _place(buf, splats[rng.integers(len(splats))],
                       ft + rng.uniform(0.05, 0.24),
                       g * dgl, g * dgr)
            # coat swish just before the heel lands, opposite side
            wn = int(0.34 * SR)
            swish_env = np.sin(np.pi * np.arange(wn) / wn) ** 1.6
            swish = _band_noise(rng, wn, 300, 1600, slope=-0.3) \
                * swish_env
            # cloth top: wet fabric has a faint HF edge over the
            # low swish body
            swish += 0.35 * _band_noise(rng, wn, 1600, 3800,
                                        slope=-0.5) * swish_env
            sgl, sgr = _pan_gains(-pan * 0.7)
            _place(buf, swish, ft - 0.20, 0.055 * sgl, 0.055 * sgr)
            # faint slap echo off the street wall
            _place(buf, splash, ft + 0.11, 0.028 * gr, 0.028 * gl)

    _commit(steps_mark, 0.28)     # feet in the street canyon

    # ================= envelope paper ============================
    paper_mark = _mark()
    # dense micro-crinkles (short HF grains with irregular gaps)
    # over a low paper body, plus a slide as it leaves the coat.
    for dt, g, dur in ((0.0, 0.40, 0.34), (0.30, 0.31, 0.30),
                       (0.58, 0.21, 0.26)):
        pn = int(dur * SR)
        body = _band_noise(rng, pn, 300, 1100, slope=-0.3) \
            * _env(pn, 0.02, dur * 0.38)
        # v8: paper centred (v7 balance +0.35 dB left, width
        # 0.24 -- a close-up should be centred, not tilted)
        _place(buf, body, PAPER_T + dt, g * 0.30, g * 0.30)
        slide = _band_noise(rng, pn, 1100, 5200, slope=-0.45) \
            * (np.sin(np.pi * np.arange(pn) / pn) ** 1.4)
        _place(buf, slide, PAPER_T + dt, g * 0.315, g * 0.315)
        # v3 crinkle: shorter, brighter, denser grains -- paper
        # reads from fast HF ticks, not from the low body.
        ct_p = 0.0
        while ct_p < dur:
            cn = int(rng.uniform(0.008, 0.030) * SR)
            crinkle = _band_noise(rng, cn, 3000, 12000, slope=-0.35) \
                * _env(cn, 0.0012, cn / SR * 0.30)
            # v5 crinkle up
            cg = g * rng.uniform(0.48, 1.20) \
                * math.exp(-ct_p / (dur * 0.55))
            cgl, cgr = _pan_gains(rng.uniform(-0.65, 0.65))
            _place(buf, crinkle, PAPER_T + dt + ct_p,
                   cg * cgl, cg * cgr)
            ct_p += rng.uniform(0.006, 0.030)

    _commit(paper_mark, 0.10)     # close-up: driest event

    # ================= drips with a resonant body ================
    drips_mark = _mark()
    drip_t = 0.8
    while drip_t < duration - 0.5:
        dn = int(0.30 * SR)
        dt_arr = np.arange(dn) / SR
        if rng.random() < 0.45:
            # puddle plop: low, pitch falls fast, soft splash edge
            f0 = rng.uniform(520, 820)
            drip = _chirp(f0 * (1 - 0.55 * np.clip(dt_arr / 0.09,
                                                   0, 1))) \
                * _env(dn, 0.002, 0.055)
            drip += 0.35 * _band_noise(rng, dn, 600, 3800,
                                       slope=-0.4) \
                * _env(dn, 0.002, 0.025)
            g = rng.uniform(0.035, 0.065)
        else:
            # awning metal: higher ping with two modes
            f0 = rng.uniform(1500, 2300)
            drip = _chirp(f0 * (1 - 0.30 * np.clip(dt_arr / 0.16,
                                                   0, 1))) \
                * _env(dn, 0.0015, 0.05)
            drip += 0.4 * np.sin(2 * np.pi * f0 * 2.76 * dt_arr) \
                * _env(dn, 0.001, 0.02)
            drip += 0.25 * _band_noise(rng, dn, 1200, 6000,
                                       slope=-0.5) \
                * _env(dn, 0.001, 0.012)
            g = rng.uniform(0.025, 0.050)
        gl, gr = _pan_gains(rng.uniform(-0.6, 0.6))
        _place(buf, drip, drip_t, g * gl, g * gr)
        _place(buf, drip, drip_t + rng.uniform(0.13, 0.21),
               g * 0.30 * gr, g * 0.30 * gl)   # wall echo, swapped
        drip_t += rng.uniform(0.7, 1.9)

    _commit(drips_mark, 0.35)

    # ================= v5 rain sidechain duck ===================
    # Dip the bed ~4 dB around each footfall and ~5 dB through
    # the envelope grip: the events stay, the masker moves.
    # Gaussian dips, min-combined, no pumping steps.
    # v6: dips deepened slightly (0.38->0.44 steps, 0.45->0.50
    # paper) and a shallow outro dip added under the siren.
    # v7: step dip 0.44->0.50 for true masking; the proxy
    # regression is fixed by step presence energy above, not
    # by shallowing this duck to flatter the proxy numerator.
    duck = np.ones(n)
    for span_walk in walk_spans:
        for ft in footfall_times(*span_walk):
            if 0.05 < ft < duration - 0.1:
                duck = np.minimum(
                    duck, 1.0 - 0.50 * np.exp(
                        -((t - ft - 0.08) / 0.17) ** 2))
    if duration > PAPER_T + 1.0:
        duck = np.minimum(
            duck, 1.0 - 0.50 * np.exp(
                -((t - PAPER_T - 0.42) / 0.36) ** 2))
    if duration > 13.0:
        # v9: outro dip 0.30 -> 0.35 under the lifted siren
        # v13: 0.35 -> 0.37 (v12 duck depth; centre/width
        # kept so the 12.08 s step keeps its duck)
        duck = np.minimum(
            duck, 1.0 - 0.37 * np.exp(-((t - 12.7) / 0.9) ** 2))
    rain_final = rain_bed * duck[:, None]
    events_dry = buf.copy() if return_stems else None
    buf += rain_final

    # ================= v4 alley reverb + width ===================
    # One shared street: every event's send convolved with the
    # generated 2x2 alley IR. Wet side channel boosted so the
    # reflections wrap wider than the dry sources.
    wet = _convolve_send(send, alley_impulse_response(seed))
    wet_mid = 0.5 * (wet[:, 0] + wet[:, 1])
    wet_side = 0.5 * (wet[:, 0] - wet[:, 1]) * 1.00  # v13 mono
    wet_stereo = np.column_stack([0.38 * (wet_mid + wet_side),
                                  0.38 * (wet_mid - wet_side)])
    buf += wet_stereo
    # Event-tied stereo width (M/S side gain, smoothed): the
    # street opens up for the train pass and the thunder, and
    # pulls in close/narrow for the envelope grip -- width as a
    # camera move, tied to the same event constants.
    thunder_env = np.where(
        t >= THUNDER_T + 0.13,
        np.exp(-(t - THUNDER_T - 0.13) / 1.1), 0.0)
    paper_env = np.exp(-((t - PAPER_T - 0.42) / 0.55) ** 2)
    # v10: width shifts from loud windows to the quiet
    # street -- train/thunder mono loss (-1.87/-1.80 dB in
    # v9) is what a phone speaker actually loses; rain/intro
    # width costs little in mono.  Paper net unchanged.
    # v13: further the same way -- base 1.085 -> 1.13,
    # train/thunder terms 0.06/0.08 -> 0.02/0.02, wet
    # side 1.05 -> 1.00 above: thunder mono -1.88 ->
    # -1.85 dB, train -1.76 -> -1.69, whole -1.64 ->
    # -1.60, at a width cost 0.676 -> 0.667.
    side_gain = 1.13 + 0.02 * dist + 0.02 * thunder_env \
        - 0.38 * paper_env
    side_gain = np.convolve(side_gain, np.ones(7200) / 7200,
                            mode="same")
    mid = 0.5 * (buf[:, 0] + buf[:, 1])
    side = 0.5 * (buf[:, 0] - buf[:, 1]) * side_gain
    buf[:, 0] = mid + side
    buf[:, 1] = mid - side

    # ================= v5 macro dynamics arc ====================
    # Scene-tied gain riding (full scenes only): quiet intro,
    # train peak, paper valley, thunder peak, settled outro.
    # This is what restores LRA -- v4's flat bed + bus glue
    # measured 5.9 LU against v3's 9.1 at the same -14 LUFS.
    if duration >= 10.0:
        arc_t = [0.0, TRAIN_START, 4.3, PAPER_T, 7.4, THUNDER_T,
                 THUNDER_T + 0.6, 11.0, 12.5, duration]
        # v7: outro lifted 0.35 dB -- the weakest footstep
        # masking window is the 12.1 s outro step, which the
        # old arc sank 1.3 dB under the rain reference level.
        # v8: LRA slipped to 9.22 in v7, so the arc deepens
        # where nothing competes (intro, post-paper valley)
        # and lifts at the peaks and the outro step instead
        # of flattening overall.
        # v10: intro deepens and peaks lift a touch -- the
        # deeper TP ceiling + outro step/siren energy cost
        # LRA (9.50 -> 9.24 first pass); rain-ref valley at
        # 7.4 s is NOT deepened (that would flatter masking
        # proxies instead of improving the mix).
        # v13: intro -2.4 -> -2.5, thunder peak 1.45 ->
        # 1.55, partly offsetting the LRA the louder outro
        # fills in (9.47 -> 9.38 LU, reported as a trade;
        # deeper intro/paper valleys were tried and cost
        # intro-step/paper proxy for less LRA than this).
        arc_db = [-2.5, -0.9, 0.85, -1.15, -2.3, -0.5,
                  1.55, -0.1, -1.05, -1.8]
        arc = np.interp(t, arc_t, arc_db)
        arc = np.convolve(arc, np.ones(16800) / 16800, mode="same")
        buf *= (10 ** (arc / 20))[:, None]

    # ================= master ====================================
    fade = np.minimum(t / 0.4, 1.0) \
        * np.minimum((duration - t) / 0.8, 1.0)
    buf *= fade[:, None]
    # FFT high-pass: kills DC and subsonic energy
    # the thunder sub/traffic leave behind (wasted loudnorm
    # headroom, inaudible on anything but a subwoofer).
    spec = np.fft.rfft(buf, axis=0)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    # v6: high-pass corner 22 -> 34 Hz (rain-window sub share
    # was 5.4%; thunder sub is support, not the strike).
    hp_gain = 1.0 - np.exp(-(freqs / 34.0) ** 2)
    # v5 master EQ: -1.8 dB mud scoop at 320 Hz, shelf above
    # ~6 kHz (harshness; v6 -1.2 -> -1.7 dB, the new air-patter
    # layer puts energy back above the shelf), both smooth in
    # log-frequency.
    logf = np.log2(np.maximum(freqs, 1.0))
    eq_db = -1.8 * np.exp(-((logf - np.log2(320.0)) / 0.55) ** 2) \
        - 1.7 / (1.0 + np.exp(-(logf - np.log2(6000.0)) / 0.35))
    spec = spec * (hp_gain * 10 ** (eq_db / 20))[:, None]
    # v6 mono-compatibility side curve: decorrelated bass/mid
    # was cancelling on fold-down (thunder -3.5 dB mono loss,
    # train -2.9, whole-file side/mid 0.96). Side gain rises
    # with frequency -- coherent where phone speakers and mono
    # sums live, wide where width is heard. Applied before
    # saturation/limiting so the -14 LUFS loop and true-peak
    # cap absorb the coherent-mid level rise.
    # v8: curve down above 400 Hz -- HF band mono loss was
    # still -2.45 dB (presence) / -2.53 (harsh) in v7; width
    # above 3 kHz is the cheapest to trade for fold-down.
    # v9: width back where fold-down has headroom -- v8 band
    # mono loss was only -0.64 dB (bass) / -1.33 (mud)
    # against -2.18 (presence), so the curve rises at
    # 150/400 Hz and stays at the v8 values above 1 kHz;
    # sub stays coherent (0.30 at 20 Hz).
    side_pts_f = [20.0, 150.0, 400.0, 1000.0, 3000.0, 16000.0]
    # v10: HF side down (presence/harsh mono -2.18/-2.25 dB
    # in v9), bass/mud side up where fold-down has headroom
    # (-0.83/-1.52) -- width held, cancellation moved down
    # v13: HF side down again (1k/3k/16k 0.75/0.78/0.80 ->
    # 0.74/0.75/0.77; presence/harsh band mono was still
    # -2.02/-2.08 in v12), bass side 0.56 -> 0.58 where
    # fold-down headroom is largest (-0.94 dB in v12)
    side_pts_g = [0.30, 0.58, 0.68, 0.74, 0.75, 0.77]
    side_curve = np.interp(
        logf, [math.log2(f) for f in side_pts_f], side_pts_g)
    mid_spec = 0.5 * (spec[:, 0] + spec[:, 1])
    side_spec = 0.5 * (spec[:, 0] - spec[:, 1]) * side_curve
    buf = np.column_stack([
        np.fft.irfft(mid_spec + side_spec, n),
        np.fft.irfft(mid_spec - side_spec, n)])
    # Gentle saturation for glue (v4 drive 1.35, a touch less
    # than v3's 1.5 now that the bus compressor shares the work),
    # then bus compression of the sustained train/thunder body.
    # v6: drive 1.18 -> 1.10 for transient crest.
    buf = np.tanh(buf * 1.10) / math.tanh(1.10) * 0.94 * 1.40
    # v5: gentler glue (was thresh -13, ratio 1.8) so the arc
    # and transients survive to the loudness stage; v6 ratio
    # kept at v5 settings -- easing it (with the lighter
    # saturation) pushed the 400 ms short-term spread past
    # the v4 dynamics ceiling (14 dB; measured 14.27).
    buf = _bus_compress(buf, thresh_db=-11.0, ratio=1.45,
                        attack_s=0.020, release_s=0.26)
    if duration >= 10.0:
        # Loudness-normalise to -14 LUFS integrated in-render:
        # measure (BS.1770 gated), gain, soft-limit, re-measure.
        # The limiter eats a little of each lift, so iterate;
        # three passes land within ~0.1 LU. Peak stays under
        # PEAK_CAP by the limiter asymptote (0.795).
        # v9: each pass also true-peak limits (4x oversampled)
        # so the loudness lift cannot spend the intersample
        # headroom; one extra pass for the TP limiter's bite.
        for _ in range(4):
            err = TARGET_LUFS - integrated_lufs(buf)
            if abs(err) < 0.03:
                break
            buf = _true_peak_limit(
                _soft_limit(buf * 10 ** (err / 20)))
    else:
        buf = _true_peak_limit(_soft_limit(buf))
    peak = float(np.abs(buf).max())
    if peak > PEAK_CAP:
        buf *= PEAK_CAP / peak
    mix = buf.astype(np.float32)
    if return_stems:
        return mix, {"rain": rain_final.astype(np.float32),
                     "events": events_dry.astype(np.float32),
                     "wet": wet_stereo.astype(np.float32)}
    return mix


def write_wav(path, buf, sr=SR):
    pcm = np.clip(buf, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((pcm * 32767).astype(np.int16).tobytes())
    return path
