"""XSX Studio multi-story scores: Story B and Story C.

Every sound is synthesized in code from noise and sines -- no samples,
no recorded foley, no copyrighted music.  Self-contained numpy synth:
the helpers below mirror the semantics of audio/sound_design.py
(SR, _band_noise RMS-normalised to 0.22, _place, constant-power
_pan_gains, 16-bit stereo write_wav) without importing it, because
that module pulls in the noir scene (scene.props / scene.street3d)
and production scores must stay story-agnostic.

API:
    render_story_b(duration=36.0) -> float64 stereo buffer (n, 2)
    render_story_c(duration=36.0) -> float64 stereo buffer (n, 2)
    write_wav(path, buf, sr=SR)

Both renders are deterministic (fixed seeds), peak-normalised to
about -3 dBFS with no clipping, and fade out over the last 2 s.
The renderer/mux stage owns loudnorm to -14 LUFS; this module
deliberately does NOT loudness-normalise, so the mux has clean
headroom to work with.  Synthesized, NOT ear-verified: levels and
timings below are design values checked numerically, not by ear.
"""

import math
import wave

import numpy as np

SR = 48000
PEAK_DBFS = -3.0                 # pre-loudnorm peak target
_PEAK = 10.0 ** (PEAK_DBFS / 20.0)   # ~0.7079


# ------------------------------------------------------------------
# Helpers (mirroring audio/sound_design.py semantics)
# ------------------------------------------------------------------

def _band_noise(rng, n, lo, hi, sr=SR, slope=0.0):
    """Noise FFT-shaped to [lo, hi] Hz, soft edges, optional tilt.
    RMS-normalised to 0.22 so layer gains mean the same thing
    across bands (same convention as sound_design._band_noise)."""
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
    return y * (0.22 / (np.sqrt((y ** 2).mean()) + 1e-9))


def _env(n, attack, decay, sr=SR):
    t = np.arange(n) / sr
    return np.minimum(t / max(attack, 1e-4), 1.0) \
        * np.exp(-t / max(decay, 1e-4))


def _place(buf, sig, t0, gain_l, gain_r):
    i0 = int(round(t0 * SR))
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
    a = (float(np.clip(pan, -1.0, 1.0)) + 1.0) * math.pi / 4.0
    return math.cos(a), math.sin(a)


def _place_pan(buf, sig, t0, gain, pan=0.0):
    gl, gr = _pan_gains(pan)
    _place(buf, sig, t0, gain * gl, gain * gr)


def _slow_env(rng, n, rate_hz, sr=SR):
    """Smoothed random envelope in ~[0, 1], wandering at rate_hz."""
    x = _band_noise(rng, n, 0.01, rate_hz, sr)
    x = x / (np.abs(x).max() + 1e-9)
    return np.clip(0.5 + 0.5 * x, 0.0, 1.0)


def _chirp(freq_t, sr=SR):
    """Sine whose instantaneous frequency follows freq_t (Hz)."""
    return np.sin(2 * np.pi * np.cumsum(freq_t) / sr)


def _midi(m):
    return 440.0 * 2.0 ** ((m - 69) / 12.0)


def _tone(freq, dur, harmonics=(1.0, 0.35, 0.12), attack=0.01,
          decay=None, sr=SR):
    """Sine + harmonics.  decay=None sustains (pad-style, caller
    shapes the tail); otherwise exponential decay with that tau."""
    n = max(1, int(dur * sr))
    t = np.arange(n) / sr
    y = np.zeros(n)
    for k, amp in enumerate(harmonics, start=1):
        if amp:
            y += amp * np.sin(2 * np.pi * freq * k * t)
    y *= np.minimum(t / max(attack, 1e-4), 1.0)
    if decay is not None:
        y *= np.exp(-t / max(decay, 1e-4))
    return y


def _pad_chord(buf, midis, t0, dur, gain, attack=1.6, release=1.8):
    """Warm chord pad: slow attack, cosine release, notes spread
    gently across the stereo field."""
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    env = np.minimum(t / attack, 1.0)
    rel = np.clip((dur - t) / release, 0.0, 1.0)
    env = env * (0.5 - 0.5 * np.cos(np.pi * rel))
    env = env ** 1.2
    pans = np.linspace(-0.45, 0.45, len(midis)) if len(midis) > 1 \
        else [0.0]
    for m, pan in zip(midis, pans):
        # Low notes darker, top note a touch brighter.
        harm = (1.0, 0.32, 0.10, 0.03) if m < 64 else \
            (1.0, 0.38, 0.14, 0.04)
        sig = _tone(_midi(m), dur, harm, attack=0.02) * env
        _place_pan(buf, sig, t0, gain, float(pan))


def _pluck(freq, dur=1.0, bright=0.5):
    """Plucked string-ish tone: harmonic stack, fast attack,
    exponential decay, higher harmonics dying first."""
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    y = np.zeros(n)
    for k in range(1, 7):
        amp = bright ** (k - 1) / k
        y += amp * np.sin(2 * np.pi * freq * k * t) \
            * np.exp(-t / (0.55 / (1.0 + 0.55 * (k - 1))))
    y *= np.minimum(t / 0.004, 1.0)
    return y


def _click(rng, freq, dur=0.045, noise_amt=0.6):
    """Short mechanical tick: resonant ping + filtered noise snap."""
    n = max(1, int(dur * SR))
    ping = _tone(freq, dur, (1.0, 0.45, 0.18), attack=0.001,
                 decay=dur * 0.32)
    snap = _band_noise(rng, n, freq * 0.7, min(freq * 3.2, 16000))
    snap = snap * _env(n, 0.001, dur * 0.22) * noise_amt
    return ping + snap


def _thump(freq0, freq1, dur=0.16, decay=0.055):
    """Low body thump with a downward pitch glide (foot / bench)."""
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    f = freq0 + (freq1 - freq0) * (t / dur)
    return _chirp(f) * _env(n, 0.004, decay)


def _finalize(buf, duration):
    """Fade in 60 ms, fade out last 2 s (cosine), peak-normalise
    to PEAK_DBFS.  Returns float64 (n, 2), no clipping."""
    n = len(buf)
    t = np.arange(n) / SR
    fade_in = np.minimum(t / 0.06, 1.0)
    out_len = min(2.0, duration * 0.25)
    rel = np.clip((duration - t) / out_len, 0.0, 1.0)
    fade_out = 0.5 - 0.5 * np.cos(np.pi * rel)
    buf = buf * (fade_in * fade_out)[:, None]
    peak = np.abs(buf).max()
    if peak > 1e-9:
        buf = buf * (_PEAK / peak)
    return buf


def write_wav(path, buf, sr=SR):
    """16-bit stereo WAV (same format as sound_design.write_wav)."""
    pcm = np.clip(np.asarray(buf, dtype=np.float64), -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((pcm * 32767).astype(np.int16).tobytes())
    return path


# ------------------------------------------------------------------
# Story B -- "The Last Tick" (clockmaker workshop, morning)
# ------------------------------------------------------------------

def render_story_b(duration=36.0):
    """Emotional workshop morning.  Timeline (seconds, 36 s cut):
    warm room tone + many soft wall clocks throughout; door bell
    ~2.5; wooden footsteps 3-6; pocket watch set on the bench
    ~9.5; winding ratchet 20-23; THE tick, clear and steady with
    a heartbeat thump under it, 24 to the end while the wall
    clocks recede; warm pad progression underneath; chime
    arpeggio at the peak 28-32; fade out over the last 2 s."""
    if duration <= 0:
        raise ValueError("duration must be positive")
    rng = np.random.default_rng(7101)
    n = int(round(duration * SR))
    buf = np.zeros((n, 2))
    t_axis = np.arange(n) / SR

    # -- Warm room tone: low, dark, decorrelated stereo ----------
    for ch in range(2):
        room = _band_noise(rng, n, 55, 420, slope=-0.55)
        room *= 0.55 + 0.45 * _slow_env(rng, n, 0.08)
        buf[:, ch] += room * 0.13
    # Faint warm body so the room does not feel empty on a phone.
    buf[:, 0] += _tone(98.0, duration, (1.0, 0.25), 2.0) * 0.006
    buf[:, 1] += _tone(98.0, duration, (1.0, 0.25), 2.0) * 0.006

    # -- Piano-ish warm pad progression (low, slow attack) -------
    # Cmaj7 - Am7 - Fmaj7 - G6 - Am7 - Fmaj7 -> Cmaj7 resolve.
    chords = [
        (48, 55, 59, 64),   # C3 G3 B3 E4
        (45, 52, 55, 60),   # A2 E3 G3 C4
        (41, 48, 53, 57),   # F2 C3 F3 A3
        (43, 50, 55, 59),   # G2 D3 G3 B3
        (45, 52, 55, 60),   # Am7 again, softer return
        (48, 55, 59, 64),   # Cmaj7 resolve
    ]
    chord_len = 6.0
    t0 = 0.0
    i = 0
    while t0 < duration:
        gain = 0.045 if i else 0.040
        _pad_chord(buf, chords[i % len(chords)], t0,
                   chord_len + 1.8, gain)
        t0 += chord_len
        i += 1

    # -- Many soft wall clocks, different rates and pans ---------
    # (rate Hz, pan, pitch Hz, gain, phase s)
    clocks = [
        (1.00, -0.75, 2100, 0.040, 0.13),
        (0.80, -0.45, 1750, 0.034, 0.41),
        (1.25, -0.20, 2600, 0.030, 0.07),
        (0.50,  0.15, 1450, 0.042, 0.62),
        (1.60,  0.40, 3050, 0.024, 0.29),
        (0.67,  0.65, 1900, 0.034, 0.85),
        (2.00,  0.85, 3400, 0.017, 0.18),
    ]
    for rate, pan, pitch, gain, phase in clocks:
        tick = _click(rng, pitch, 0.040, noise_amt=0.45)
        tock = _click(rng, pitch * 0.82, 0.046, noise_amt=0.40)
        k = 0
        tt = phase
        while tt < duration:
            # Wall clocks recede once THE tick takes over (24 s+),
            # easing down over ~3 s so the focus shift is felt,
            # not announced.
            recede = 1.0
            if tt > 24.0:
                recede = max(0.30, 1.0 - 0.70 * (tt - 24.0) / 3.0)
            sig = tick if k % 2 == 0 else tock
            _place_pan(buf, sig, tt, gain * recede, pan)
            tt += 1.0 / rate
            k += 1

    # -- Door bell chime ~2.5 s (small shop bell, three strikes) -
    for dt, pitch, gain in ((0.0, 1568, 0.10), (0.16, 1319, 0.075),
                            (0.38, 1568, 0.055)):
        bell = _tone(pitch, 1.4, (1.0, 0.55, 0.28, 0.12),
                     attack=0.002, decay=0.42)
        _place_pan(buf, bell, 2.5 + dt, gain, -0.35)

    # -- Footsteps on wood, 3-6 s, walking in --------------------
    step_times = [3.1, 3.68, 4.24, 4.82, 5.38, 5.92]
    for j, tt in enumerate(step_times):
        pan = -0.55 + 0.15 * j          # approaches centre bench
        gain = 0.16 + 0.018 * j
        _place_pan(buf, _thump(105, 62, 0.18, 0.060), tt, gain, pan)
        scuff_n = int(0.09 * SR)
        scuff = _band_noise(rng, scuff_n, 320, 1100, slope=-0.4)
        scuff *= _env(scuff_n, 0.006, 0.035)
        _place_pan(buf, scuff, tt + 0.012, gain * 0.55, pan)
        if j in (1, 4):                 # floorboard creak
            cn = int(0.28 * SR)
            ct = np.arange(cn) / SR
            creak = _chirp(430 + 260 * np.sin(np.pi * ct / 0.28))
            creak *= np.sin(np.pi * ct / 0.28) ** 2
            _place_pan(buf, creak, tt + 0.05, 0.018, pan)

    # -- Pocket watch placed on the bench ~9.5 s -----------------
    _place_pan(buf, _thump(150, 85, 0.14, 0.045), 9.5, 0.13, 0.05)
    for dt, gain in ((0.0, 0.085), (0.22, 0.038)):
        clink = (_tone(4200, 0.5, (1.0,), 0.001, 0.16)
                 + 0.6 * _tone(6150, 0.5, (1.0,), 0.001, 0.11)
                 + 0.35 * _tone(8350, 0.5, (1.0,), 0.001, 0.07))
        _place_pan(buf, clink, 9.5 + dt, gain, 0.05)

    # -- Winding ratchet clicks, 20-23 s (three winds) -----------
    ratchet = _click(rng, 2700, 0.030, noise_amt=0.8)
    for wind_start, wind_len, clicks in ((20.0, 0.75, 14),
                                         (21.05, 0.75, 15),
                                         (22.1, 0.85, 17)):
        for k in range(clicks):
            frac = k / max(clicks - 1, 1)
            # Clicks bunch slightly as the spring tightens.
            tt = wind_start + wind_len * (frac ** 0.92)
            gain = 0.045 + 0.035 * frac
            _place_pan(buf, ratchet, tt, gain, 0.10)

    # -- THE tick: clear, steady, centred, 24 s to the end -------
    # 1 Hz tick/tock with a soft heartbeat thump under each beat;
    # slightly louder than everything else in the room.
    the_tick = _click(rng, 2350, 0.060, noise_amt=0.55)
    the_tock = _click(rng, 1950, 0.066, noise_amt=0.50)
    beat = 24.0
    k = 0
    while beat < duration:
        sig = the_tick if k % 2 == 0 else the_tock
        gain = 0.30 if k == 0 else 0.26
        _place_pan(buf, sig, beat, gain, 0.0)
        _place_pan(buf, _thump(82, 55, 0.22, 0.075), beat, 0.16, 0.0)
        beat += 1.0
        k += 1

    # -- Chime arpeggio at the emotional peak, 28-32 s -----------
    arp = [76, 79, 84, 88, 91, 88]      # E5 G5 C6 E6 G6 E6
    for j, m in enumerate(arp):
        chime = _tone(_midi(m), 1.6, (1.0, 0.42, 0.15),
                      attack=0.003, decay=0.55)
        pan = -0.3 + 0.12 * j
        _place_pan(buf, chime, 28.0 + 0.72 * j, 0.075, pan)

    return _finalize(buf, duration)


# ------------------------------------------------------------------
# Story C -- "Wind Above the City" (rooftop, golden hour)
# ------------------------------------------------------------------

def render_story_c(duration=36.0):
    """Rooftop adventure at golden hour.  Timeline (36 s cut):
    filtered wind with slow stereo gusts and fabric flutter
    throughout; sparse birds; distant city hum low underneath;
    hopeful pad + rising plucked melody; running footsteps on
    concrete 14-20; gust swell and kite-string twang/hum at the
    catch ~21 (swell 20-24); calm warm resolve; fade last 2 s."""
    if duration <= 0:
        raise ValueError("duration must be positive")
    rng = np.random.default_rng(7202)
    n = int(round(duration * SR))
    buf = np.zeros((n, 2))
    t_axis = np.arange(n) / SR

    # -- Wind: filtered noise, slow gusts, stereo movement -------
    # Gust envelope: wandering base + a deliberate swell centred
    # on the kite catch (20-24 s) + calm-down toward the resolve.
    gust = 0.38 + 0.62 * _slow_env(rng, n, 0.07)
    gust += 0.85 * np.exp(-((t_axis - 22.0) / 2.1) ** 2)
    calm = np.clip((duration - 4.0 - t_axis) / 6.0, 0.35, 1.0)
    gust = gust * calm
    # Slow stereo drift: the wind leans left, then right, then back.
    drift = 0.55 * np.sin(2 * np.pi * t_axis / 17.0 + 0.6)
    gl = np.sqrt(np.clip(1.0 - drift, 0.05, 1.6))
    gr = np.sqrt(np.clip(1.0 + drift, 0.05, 1.6))
    for ch, gpan in ((0, gl), (1, gr)):
        wind = _band_noise(rng, n, 90, 850, slope=-0.65)
        buf[:, ch] += wind * gust * gpan * 0.34
        # Thin high whistle that only shows inside stronger gusts.
        whistle = _band_noise(rng, n, 750, 2300, slope=-0.5)
        buf[:, ch] += whistle * np.clip(gust - 0.75, 0, None) \
            * gpan * 0.10

    # -- Distant city hum, low -----------------------------------
    for ch in range(2):
        city = _band_noise(rng, n, 48, 210, slope=-0.5)
        city *= 0.6 + 0.4 * _slow_env(rng, n, 0.05)
        buf[:, ch] += city * 0.090

    # -- Hopeful pad (D major) -----------------------------------
    # D - Bm - G - A - Bm - D resolve.
    chords = [
        (50, 57, 62, 66),   # D3 A3 D4 F#4
        (47, 54, 59, 62),   # B2 F#3 B3 D4
        (43, 50, 55, 59),   # G2 D3 G3 B3
        (45, 52, 57, 61),   # A2 E3 A3 C#4
        (47, 54, 59, 62),   # Bm
        (50, 57, 62, 66),   # D resolve
    ]
    chord_len = 6.0
    t0 = 0.0
    i = 0
    while t0 < duration:
        _pad_chord(buf, chords[i % len(chords)], t0,
                   chord_len + 1.8, 0.042, attack=1.4)
        t0 += chord_len
        i += 1

    # -- Fabric flutter bursts (kite cloth / jacket in the wind) -
    for tt, dur, pan, rate in ((4.5, 0.8, -0.4, 13.0),
                               (9.2, 0.65, 0.35, 16.0),
                               (13.0, 0.9, -0.2, 12.0),
                               (18.6, 0.8, 0.45, 17.0),
                               (21.6, 1.1, 0.1, 15.0),
                               (26.5, 0.7, -0.35, 12.5)):
        fn = int(dur * SR)
        ft = np.arange(fn) / SR
        flutter = _band_noise(rng, fn, 520, 3400, slope=-0.35)
        am = 0.35 + 0.65 * np.abs(np.sin(np.pi * rate * ft
                                         + rng.uniform(0, 3)))
        flutter *= am * np.sin(np.pi * ft / dur) ** 1.5
        _place_pan(buf, flutter, tt, 0.16, pan)

    # -- Sparse birds --------------------------------------------
    for tt, pan, base in ((3.2, -0.6, 3400), (7.8, 0.55, 3900),
                          (11.6, -0.3, 3200), (27.6, 0.6, 3700),
                          (31.2, -0.5, 3500)):
        for s in range(3):
            bn = int(0.13 * SR)
            bt = np.arange(bn) / SR
            f = base * (1.0 + 0.28 * np.sin(np.pi * bt / 0.13)
                        - 0.10 * bt / 0.13)
            chirp = _chirp(f) * np.sin(np.pi * bt / 0.13) ** 2
            _place_pan(buf, chirp, tt + 0.19 * s, 0.028, pan)

    # -- Running footsteps on concrete, 14-20 s ------------------
    tt = 14.0
    j = 0
    while tt < 20.0:
        frac = (tt - 14.0) / 6.0
        pan = -0.55 + 0.95 * frac + (0.14 if j % 2 else -0.14)
        gain = 0.13 + 0.10 * np.sin(np.pi * min(frac, 1.0))
        _place_pan(buf, _thump(125, 72, 0.13, 0.042), tt, gain, pan)
        sn = int(0.055 * SR)
        slap = _band_noise(rng, sn, 750, 4200, slope=-0.3)
        slap *= _env(sn, 0.002, 0.018)
        _place_pan(buf, slap, tt + 0.004, gain * 0.7, pan)
        tt += 0.34
        j += 1

    # -- Kite string twang + hum at the catch, ~21 s -------------
    for dt, gain, freq in ((0.0, 0.20, 196.0), (0.42, 0.11, 247.0)):
        pn = int(1.3 * SR)
        pt = np.arange(pn) / SR
        # Pitch pulls up a few percent as the string takes tension.
        bend = 1.0 + 0.045 * (1.0 - np.exp(-pt / 0.25))
        twang = np.zeros(pn)
        for k in range(1, 7):
            twang += (0.55 ** (k - 1) / k) \
                * _chirp(freq * k * bend) \
                * np.exp(-pt / (0.85 / (1.0 + 0.5 * (k - 1))))
        twang *= np.minimum(pt / 0.003, 1.0)
        _place_pan(buf, twang, 21.0 + dt, gain, 0.08)
    # Sustained string hum riding the gust, fading as it calms.
    hn = int(5.5 * SR)
    ht = np.arange(hn) / SR
    hum = _tone(392.0, 5.5, (1.0, 0.35, 0.12), attack=0.35)
    hum *= (0.55 + 0.45 * np.sin(2 * np.pi * 5.5 * ht)) \
        * np.exp(-ht / 2.6)
    _place_pan(buf, hum, 21.1, 0.045, 0.08)

    # -- Plucked melody, rising (D major pentatonic) -------------
    melody = [(5.0, 66), (7.0, 69), (9.0, 71), (11.0, 74),
              (12.6, 71), (22.6, 74), (24.2, 76), (25.8, 78),
              (27.4, 81), (29.2, 78), (30.8, 74), (32.4, 66)]
    for tt, m in melody:
        pan = -0.25 + 0.05 * ((m - 66) % 5)
        _place_pan(buf, _pluck(_midi(m), 1.1), tt, 0.085, pan)
    # Warm final tonic, held into the fade.
    final = _tone(_midi(62), 3.6, (1.0, 0.4, 0.15), attack=0.25,
                  decay=1.6)
    _place_pan(buf, final, 32.4, 0.06, 0.0)

    return _finalize(buf, duration)


__all__ = ["SR", "PEAK_DBFS", "render_story_b", "render_story_c",
           "write_wav"]
