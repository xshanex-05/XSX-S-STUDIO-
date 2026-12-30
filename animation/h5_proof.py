"""H5 proof: Burmese audio-driven visemes + scene production.

Audio honesty: NO owner voice is uploaded, cloned or used here.
Timing comes from the Burmese script (Myanmar Unicode parser in
dialogue_timing) warped onto a SYNTHETIC amplitude wav (generated
tone/noise bursts with known speech spans) via align_to_wav --
the same code path a real local narration wav would take.
Videos are silent proofs.

Run: python3 -m animation.h5_proof
Outputs: h5-viseme-timeline.png, h5-dialogue-closeup.mp4,
h5-scene-production.mp4 (12s vertical: walk -> envelope grip ->
Burmese dialogue closeup), h5-alignment-report.json
"""
from __future__ import annotations

import json
import math
import os
import wave

import numpy as np
from PIL import Image, ImageDraw

from animation.clips import CLIPS
from animation.dialogue_timing import (align_to_wav,
                                       amplitude_envelope,
                                       build_timeline)
from animation.head3d_motion import blink_train
from animation.head3d_proof import _write_video
from character.body3d import assemble_character, ground_speed, \
    transform_meshes
from character.head3d import FaceState, compose
from presets.detective import PRESETS
from rendering.grade import contact_shadow_mesh, final_grade
from rendering.mesh_renderer import painterly_finish, render_meshes
from scene.street3d import street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")

# Part 1 opening lines (owner script, 23 Dec 2026)
LINES = [
    "ဒီမြို့မှာ လူသားတွေ မရှိတော့ဘူး။",
    "ငါတစ်ယောက်ပဲ ကျန်တယ်။",
    "မင်းအတိတ်ကို မယုံနဲ့။",
]
# synthetic speech spans the bursts will occupy (offset + stretched
# vs script timing, so alignment has real work to do)
SYNTH_SPANS = [(0.45, 2.75), (3.15, 4.55), (4.95, 6.35)]


def synth_wav(path, sr=16000):
    """Amplitude-burst wav: filtered noise + tone inside spans,
    silence between.  NOT a voice -- an alignment test signal."""
    dur = SYNTH_SPANS[-1][1] + 0.5
    n = int(dur * sr)
    rng = np.random.default_rng(5)
    sig = rng.normal(0, 0.004, n)
    t = np.arange(n) / sr
    for a, b in SYNTH_SPANS:
        m = (t >= a) & (t <= b)
        env = np.sin(np.pi * (t[m] - a) / (b - a)) ** 0.5
        # syllable-rate amplitude modulation ~5 Hz
        env *= 0.65 + 0.35 * np.sin(2 * np.pi * 5.0 * t[m])
        sig[m] += env * (0.30 * np.sin(2 * np.pi * 140 * t[m])
                         + 0.12 * rng.normal(0, 1, m.sum()))
    pcm = np.clip(sig, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((pcm * 32767).astype(np.int16).tobytes())
    return pcm, sr


def face_from_timeline(tl, t, expression="determined", blink=0.0):
    """Weighted viseme blend (coarticulation) over expression."""
    weights = tl.weights_at(t)
    total = sum(weights.values())
    base = compose(expression, "rest", blink=blink)
    if total <= 1e-6:
        return base
    fields = {}
    for k in FaceState.__dataclass_fields__:
        v = getattr(base, k)
        if k in ("jaw_drop", "mouth_open", "lip_round", "lip_wide",
                 "lip_press"):
            v = sum(getattr(compose(expression, vis), k) * w
                    for vis, w in weights.items()) / total
            # scale by dominance so transitions pass through
            # near-rest instead of snapping full-strength
            v *= min(total, 1.0)
        fields[k] = v
    fields["lid_open"] = base.lid_open
    return FaceState(**fields)


def timeline_sheet(tl, samples, sr, path):
    W, H = 1600, 760
    img = Image.new("RGB", (W, H), (8, 12, 22))
    d = ImageDraw.Draw(img)
    d.text((28, 18), "XSX STUDIO H5 - BURMESE VISEME TIMELINE "
           "(synthetic amplitude alignment, silent proof)",
           fill=(240, 228, 205))
    d.text((28, 48), "script: di-myo-hma lu-tha-twe ma-shi-daw-bu / "
           "nga ta-youk-pe kyan-de / min a-teik-ko ma-yon-ne",
           fill=(150, 170, 200))
    dur = max(tl.duration, SYNTH_SPANS[-1][1] + 0.5)
    x0, x1 = 40, W - 40

    def X(t):
        return x0 + (x1 - x0) * t / dur

    # waveform envelope
    times, rms = amplitude_envelope(samples, sr, hop_ms=5)
    peak = max(rms.max(), 1e-6)
    for tt, r in zip(times, rms):
        h = 130 * r / peak
        d.line([(X(tt), 250 - h), (X(tt), 250 + h)],
               fill=(90, 160, 220))
    d.text((40, 92), "synthetic amplitude envelope + detected spans",
           fill=(200, 215, 235))
    for a, b in SYNTH_SPANS:
        d.rectangle([X(a), 108, X(b), 262], outline=(255, 190, 90))
    # viseme segments
    colors = {"A": (255, 170, 80), "E": (140, 220, 140),
              "I": (120, 200, 255), "O": (255, 110, 140),
              "U": (200, 140, 255), "MBP": (255, 240, 160),
              "FV": (160, 255, 220), "closed": (120, 130, 150),
              "rest": (60, 70, 90)}
    d.text((40, 300), "aligned viseme segments (Myanmar Unicode "
           "script -> phoneme classes -> visemes)",
           fill=(200, 215, 235))
    for seg in tl.segments:
        c = colors.get(seg.viseme, (180, 180, 180))
        d.rectangle([X(seg.t_start), 340, X(seg.t_end), 430],
                    fill=c, outline=(10, 14, 24))
        if seg.t_end - seg.t_start > 0.09:
            d.text((X(seg.t_start) + 3, 372), seg.viseme,
                   fill=(10, 14, 24))
    # jaw curve
    d.text((40, 470), "jaw_open (envelope-scaled)", fill=(200, 215, 235))
    pts = [(X(t / 30), 640 - 130 * tl.jaw_at(t / 30))
           for t in range(int(dur * 30))]
    d.line(pts, fill=(255, 190, 90), width=3)
    for sec in range(int(dur) + 1):
        d.line([(X(sec), 660), (X(sec), 680)], fill=(120, 140, 170))
        d.text((X(sec) - 4, 688), f"{sec}s", fill=(150, 170, 200))
    img.save(path)
    print("wrote", path)


def _render(meshes, size, focal, center, cam=12.5):
    img = render_meshes(meshes, size, focal=focal, center=center,
                        cam_dist=cam,
                        background=Image.new("RGB", size, (13, 18, 30)),
                        mode="painterly")
    return painterly_finish(final_grade(img), grain=3.0,
                            vignette=0.30)


def main():
    os.makedirs(FINAL, exist_ok=True)
    script_tl = build_timeline(
        [{"text": line, "lang": "my"} for line in LINES], fps=30)
    wav_path = "/tmp/h5_synth.wav"
    samples, sr = synth_wav(wav_path)
    tl, report = align_to_wav(script_tl, wav_path=wav_path)
    report["audio"] = ("SYNTHETIC amplitude bursts, not a voice; "
                       "no owner audio used/uploaded/cloned")
    report["script_lines"] = LINES
    report["script_duration_s"] = round(script_tl.duration, 3)
    report["aligned_duration_s"] = round(tl.duration, 3)
    with open(os.path.join(FINAL, "h5-alignment-report.json"),
              "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))
    timeline_sheet(tl, samples, sr,
                   os.path.join(FINAL, "h5-viseme-timeline.png"))

    p, wd = PRESETS["detective"]
    fps = 30

    # --- dialogue closeup (silent): face driven by aligned timeline
    size = (720, 900)
    dur = tl.duration + 0.4

    def close_frames():
        for i in range(int(dur * fps)):
            t = i / fps
            pose, _st = CLIPS["dialogue"](t)
            pose.hold_envelope = 0.0
            st = face_from_timeline(
                tl, t, blink=blink_train(t, (1.4, 3.8, 5.6)))
            meshes = street_meshes(time=t)
            meshes += transform_meshes(
                assemble_character(p, wd, st, pose), yaw=10)
            yield _render(meshes, size, size[1] * 2.5, (0, 4.72))

    _write_video(os.path.join(FINAL, "h5-dialogue-closeup.mp4"),
                 close_frames(), size, fps)

    # --- scene production: walk -> envelope -> dialogue (silent)
    size = (720, 1280)
    total = 4.0 + 2.5 + dur

    def scene_frames():
        for i in range(int(total * fps)):
            t = i / fps
            if t < 4.0:  # walk, street scrolls at ground speed
                pose, st = CLIPS["walk"](t)
                pose.time = t
                meshes = street_meshes(
                    time=t, scroll=ground_speed() * t)
                meshes += [contact_shadow_mesh()]
                meshes += transform_meshes(
                    assemble_character(p, wd, st, pose), yaw=34)
                yield _render(meshes, size, size[1] * 1.42, (0, 2.75))
            elif t < 6.5:  # stop, envelope grip medium shot
                lt = 1.8 + (t - 4.0) * 0.25
                pose, st = CLIPS["hold-envelope"](lt)
                pose.time = t
                meshes = street_meshes(time=t)
                meshes += [contact_shadow_mesh()]
                meshes += transform_meshes(
                    assemble_character(p, wd, st, pose), yaw=16)
                yield _render(meshes, size, size[1] * 1.85, (0, 3.55))
            else:  # Burmese dialogue closeup
                lt = t - 6.5
                pose, _st = CLIPS["dialogue"](lt)
                pose.time = t
                st = face_from_timeline(
                    tl, lt, blink=blink_train(lt, (1.4, 3.8, 5.6)))
                meshes = street_meshes(time=t)
                meshes += transform_meshes(
                    assemble_character(p, wd, st, pose), yaw=10)
                yield _render(meshes, size, size[1] * 2.35, (0, 4.72))

    _write_video(os.path.join(FINAL, "h5-scene-production.mp4"),
                 scene_frames(), size, fps)
    print("h5 proof done, scene seconds", round(total, 2))


if __name__ == "__main__":
    main()
