"""XSX batch4 proof short: one 6s vertical from the 4s hero4 kite take.
4s action + 2s held end frame with slow push-in (no hero loop).
Sound/loudnorm/caption helpers reused from make_batch3 (two-pass
measured loudnorm to -14 LUFS, TP <= -1.5). Sound synthesized,
not ear-verified. Continuing work, not a finish claim.
Run after hero frames exist: python3 shorts/make_batch4.py
"""
import json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_batch3 import (synth_mix, write_wav, loudnorm_measure,
                         loudnorm_filter, caption_filters, run, ffprobe)

ROOT = os.path.expanduser("~/workspace/your_files/xsx-studio-part1/xsx_studio")
HERO_DIR = os.path.join(ROOT, "blender/output/hero4")
FRAMES = os.path.join(HERO_DIR, "kite4")
OUT = os.path.join(ROOT, "shorts/output/batch4")
os.makedirs(os.path.join(OUT, "audio"), exist_ok=True)

VARIANT = dict(id="01-kite-front", hook="IT FLEW|AT LAST",
               sub="WIND ABOVE THE CITY", caption="top",
               sound=[("wind", -12), ("sting", -10, {"at": 2.55})])
DUR = 6.0


def main():
    hero_mp4 = os.path.join(HERO_DIR, "hero4-kite.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-framerate", "30",
         "-i", os.path.join(FRAMES, "f_%04d.png"),
         "-vf", "scale=720:1280:flags=lanczos,format=yuv420p",
         "-c:v", "libx264", "-crf", "18", "-preset", "medium",
         "-r", "30", hero_mp4])
    print("hero", hero_mp4)

    wav = os.path.join(OUT, "audio", "xsx-b4-01-kite-front-sound.wav")
    write_wav(wav, synth_mix(VARIANT, DUR))
    meas = loudnorm_measure(wav)
    cap, cap_info = caption_filters(VARIANT)
    vf = ("[0:v]scale=1080:1920:flags=lanczos,split[a][b];"
          "[a]trim=0:4,setpts=PTS-STARTPTS,fps=30[main];"
          "[b]trim=3.9667:4.0,setpts=PTS-STARTPTS,"
          "zoompan=z='1+0.055*on/60':x='iw/2-(iw/zoom/2)':y='ih*0.42-(ih/zoom/2)'"
          ":d=60:s=1080x1920:fps=30[hold];"
          "[main][hold]concat=n=2:v=1:a=0,"
          "eq=contrast=1.05:saturation=1.12,vignette=PI/5,"
          + ",".join(cap)
          + ",fade=t=out:st=5.70:d=0.30,format=yuv420p[vout]")
    out = os.path.join(OUT, "xsx-b4-01-kite-front.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", hero_mp4, "-i", wav,
         "-filter_complex", vf, "-map", "[vout]", "-map", "1:a",
         "-af", loudnorm_filter(meas),
         "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-r", "30",
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", str(DUR), out])
    final = loudnorm_measure(out)
    corrected = False
    if abs(final["input_i"] - (-14.0)) > 0.6 or final["input_tp"] > -1.5:
        tmp = out + ".tmp.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", out, "-map", "0:v",
             "-map", "0:a", "-c:v", "copy", "-af", loudnorm_filter(final),
             "-c:a", "aac", "-b:a", "160k", "-ar", "48000", tmp])
        os.replace(tmp, out)
        final = loudnorm_measure(out)
        corrected = True
    poster = os.path.join(OUT, "xsx-b4-01-kite-front-poster.png")
    run(["ffmpeg", "-y", "-v", "error", "-ss", "3.4", "-i", out,
         "-frames:v", "1", poster])
    probe = ffprobe(out)
    rec = dict(id=VARIANT["id"], file=out, poster=poster,
               duration=float(probe["format"]["duration"]),
               loudnorm_pre={k: meas[k] for k in ("input_i", "input_tp", "input_lra")},
               loudnorm_final={k: final[k] for k in ("input_i", "input_tp", "input_lra")},
               loudnorm_corrected=corrected, caption_info=cap_info,
               pass_loudnorm=abs(final["input_i"] + 14.0) <= 0.6
               and final["input_tp"] <= -1.5)
    with open(os.path.join(OUT, "verification.json"), "w") as fh:
        json.dump(rec, fh, indent=2)
    print(json.dumps(rec, indent=2))


if __name__ == "__main__":
    main()
