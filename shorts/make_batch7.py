"""XSX batch7 shorts (part B): 4 variants, 6s 1080x1920, from the 4s
hero7 kite take (character_v6 (alar groove + ear pass) in the kite shot; full-frame variants keep top caption (lower-third covered the faces at poster time, checked); punched variants lower). Each variant slows
the 4s action slightly and/or holds the end frame with a slow push-in
(no hero loop). Sound/loudnorm/caption helpers reused from
make_batch3 (two-pass measured loudnorm to -14 LUFS, TP <= -1.5).
Sound synthesized, not ear-verified. Continuing work, not a finish
claim. Run after hero7 frames exist: python3 shorts/make_batch7.py
"""
import hashlib, json, math, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_batch3 import (synth_mix, write_wav, loudnorm_measure,
                         loudnorm_filter, caption_filters, run, ffprobe,
                         SAFE, FONT)
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.expanduser("~/workspace/your_files/xsx-studio-part1/xsx_studio")
HERO_DIR = os.path.join(ROOT, "blender/output/hero7")
FRAMES = os.path.join(HERO_DIR, "kite7")
OUT = os.path.join(ROOT, "shorts/output/batch7")
os.makedirs(os.path.join(OUT, "audio"), exist_ok=True)
W, H, DUR = 1080, 1920, 6.0

# speed: 4s source played at this rate, remainder is held end frame.
# punch: static crop zoom around focal (fx, fy); zoom: animated
# punch-in z0->z1 over the action, hold continues the push.
VARIANTS = [
    dict(id="01-kite-front", hook="SHE|LOOKED UP", sub="WIND ABOVE THE CITY",
         caption="top", speed=1.0, punch=1.0, focal=(0.5, 0.45),
         sound=[("wind", -12), ("sting", -10, {"at": 2.55})]),
    dict(id="02-catch-wind", hook="CATCH|THE WIND", sub="WIND ABOVE THE CITY",
         caption="lower", speed=0.85, punch=1.25, focal=(0.48, 0.42),
         pan=(0.03, -0.02),
         sound=[("wind", -11), ("footsteps", -16, {"interval": 0.5})]),
    dict(id="03-one-sky", hook="HOLD ON|TO THE SKY", sub="WIND ABOVE THE CITY",
         caption="top", speed=0.80, zoom=(1.0, 1.18), focal=(0.5, 0.45),
         sound=[("wind", -13), ("sting", -10, {"at": "end-1.2"})]),
    dict(id="04-dont-let-go", hook="DO NOT|LET GO", sub="XSX STUDIO",
         caption="lower", speed=0.90, punch=1.32, focal=(0.52, 0.42),
         pan=(-0.02, -0.02),
         sound=[("wind", -12), ("sting", -10, {"at": 2.2})]),
]


def video_stream_ok(probe, dur, fps=30):
    """(ok, video_duration, nb_frames) from the VIDEO stream alone.
    Format duration is satisfied by the audio track, so it must never
    be the only duration check (freeze defect, audit 2026-12-30 #5)."""
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    vdur = float(vs.get("duration") or 0)
    frames = int(vs.get("nb_frames") or 0)
    ok = abs(vdur - dur) < 0.15 and frames >= int(round(dur * fps)) - 1
    return ok, vdur, frames


def punch_chain(v, label_in, label_out, dur, at_end=False):
    """Scale to 1080x1920 then static-punch crop (with optional pan).
    at_end: hold segment, crop fixed at the pan's end position so the
    main->hold concat does not jump back."""
    p = v.get("punch", 1.0)
    if p <= 1.0:
        return f"[{label_in}]scale={W}:{H}:flags=lanczos[{label_out}]"
    fx, fy = v["focal"]
    dx, dy = v.get("pan", (0.0, 0.0))
    if at_end:
        fx, fy, dx, dy = fx + dx, fy + dy, 0.0, 0.0
    sw, sh = int(W * p / 2) * 2, int(H * p / 2) * 2
    x0 = min(max(fx * sw - W / 2, 0), sw - W)
    y0 = min(max(fy * sh - H / 2, 0), sh - H)
    x1 = min(max((fx + dx) * sw - W / 2, 0), sw - W)
    y1 = min(max((fy + dy) * sh - H / 2, 0), sh - H)
    return (f"[{label_in}]scale={sw}:{sh}:flags=lanczos,"
            f"crop={W}:{H}:x='{x0:.1f}+({x1 - x0:.1f})*min(t/{dur:.3f},1)'"
            f":y='{y0:.1f}+({y1 - y0:.1f})*min(t/{dur:.3f},1)'[{label_out}]")


def video_filter(v):
    main_dur = 4.0 / v["speed"]
    hold_dur = DUR - main_dur
    hold_frames = int(round(hold_dur * 30))
    parts = ["[0:v]split[a][b]",
             f"[a]trim=0:4,setpts=(PTS-STARTPTS)/{v['speed']},fps=30[main0]",
             # last hero frame by index: trim=3.9667:4.0 excluded it
             # (its PTS is 119/30=3.96667), leaving an empty hold.
             "[b]trim=start_frame=119:end_frame=120,setpts=PTS-STARTPTS,"
             f"loop=loop={hold_frames - 1}:size=1,fps=30[hold0]"]
    if "zoom" in v:
        z0, z1 = v["zoom"]
        fx, fy = v["focal"]
        parts.append(
            f"[main0]scale={W}:{H}:flags=lanczos,scale={2 * W}:{2 * H},"
            f"zoompan=z='{z0}+({z1 - z0})*on/{int(main_dur * 30)}'"
            f":x='iw*{fx}-(iw/zoom/2)':y='ih*{fy}-(ih/zoom/2)'"
            f":d=1:s={W}x{H}:fps=30[main]")
        parts.append(
            f"[hold0]scale={W}:{H}:flags=lanczos,scale={2 * W}:{2 * H},"
            f"zoompan=z='{z1}+0.05*on/{hold_frames}'"
            f":x='iw*{fx}-(iw/zoom/2)':y='ih*{fy}-(ih/zoom/2)'"
            # loop+fps yields hold_frames+1; cap to exact count
            f":d=1:s={W}x{H}:fps=30,trim=end_frame={hold_frames}[hold]")
    else:
        parts.append(punch_chain(v, "main0", "main", main_dur))
        # hold: same punch, then slow push-in on the frozen frame
        parts.append(punch_chain(v, "hold0", "holdp", hold_dur, at_end=True))
        parts.append(
            f"[holdp]scale={2 * W}:{2 * H},"
            f"zoompan=z='1+0.055*on/{hold_frames}'"
            f":x='iw/2-(iw/zoom/2)':y='ih*0.42-(ih/zoom/2)'"
            # loop+fps yields hold_frames+1; cap to exact count
            f":d=1:s={W}x{H}:fps=30,trim=end_frame={hold_frames}[hold]")
    cap, cap_info = caption_filters(v)
    parts.append("[main][hold]concat=n=2:v=1:a=0,"
                 "eq=contrast=1.05:saturation=1.12,vignette=PI/5,"
                 + ",".join(cap)
                 + ",fade=t=out:st=5.70:d=0.30,format=yuv420p[vout]")
    return ";".join(parts), cap_info


def build(v, hero_mp4):
    wav = os.path.join(OUT, "audio", f"xsx-b7-{v['id']}-sound.wav")
    write_wav(wav, synth_mix(v, DUR))
    meas = loudnorm_measure(wav)
    vf, cap_info = video_filter(v)
    out = os.path.join(OUT, f"xsx-b7-{v['id']}.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", hero_mp4, "-i", wav,
         "-filter_complex", vf, "-map", "[vout]", "-map", "1:a",
         "-af", loudnorm_filter(meas),
         "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-r", "30",
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", str(DUR),
         "-movflags", "+faststart", out])
    final = loudnorm_measure(out)
    corrected = False
    for _ in range(2):
        if abs(final["input_i"] - (-14.0)) <= 0.6 and final["input_tp"] <= -1.5:
            break
        tmp = out + ".tmp.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", out, "-map", "0:v",
             "-map", "0:a", "-c:v", "copy", "-af", loudnorm_filter(final),
             "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
             "-movflags", "+faststart", tmp])
        os.replace(tmp, out)
        final = loudnorm_measure(out)
        corrected = True
    poster = os.path.join(OUT, f"xsx-b7-{v['id']}-poster.png")
    run(["ffmpeg", "-y", "-v", "error", "-ss", "3.4", "-i", out,
         "-frames:v", "1", poster])
    probe = ffprobe(out)
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    aus = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    video_ok, video_dur, video_frames = video_stream_ok(probe, DUR)
    checks = dict(
        resolution=(vs["width"], vs["height"]) == (W, H),
        fps=abs(eval(vs["avg_frame_rate"]) - 30) < 0.1,
        duration=abs(float(probe["format"]["duration"]) - DUR) < 0.15,
        video_duration=abs(video_dur - DUR) < 0.15,
        video_frames=video_frames >= int(round(DUR * 30)) - 1,
        audio=aus["codec_name"] == "aac" and int(aus["sample_rate"]) == 48000,
        loudness=abs(final["input_i"] + 14.0) <= 1.0,
        true_peak=final["input_tp"] <= -1.5)
    rec = dict(id=v["id"], file=os.path.basename(out), hook=v["hook"],
               caption=v["caption"], caption_info=cap_info,
               speed=v["speed"], punch=v.get("punch"), zoom=v.get("zoom"),
               focal=v["focal"], sound=[list(s) for s in v["sound"]],
               duration=float(probe["format"]["duration"]),
               video_duration=video_dur, video_frames=video_frames,
               loudnorm_pre={k: meas[k] for k in ("input_i", "input_tp", "input_lra")},
               loudnorm_final={k: final[k] for k in ("input_i", "input_tp", "input_lra")},
               loudnorm_corrected=corrected, poster=os.path.basename(poster),
               size_bytes=os.path.getsize(out),
               sha256=hashlib.sha256(open(out, "rb").read()).hexdigest(),
               checks=checks, pass_all=all(checks.values()))
    print(f"{v['id']:16s} {rec['size_bytes']/1e6:5.2f}MB  "
          f"I={final['input_i']:.2f} LUFS  TP={final['input_tp']:.2f} dBTP  "
          f"{'PASS' if rec['pass_all'] else 'FAIL ' + str([k for k, ok in checks.items() if not ok])}",
          flush=True)
    return rec


def qc_sheet(records, path, safe_overlay=False):
    cols, tw = 4, 390
    th = round(tw * H / W)
    label_h = 58
    rows = math.ceil(len(records) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * (th + label_h)), (18, 18, 20))
    draw = ImageDraw.Draw(sheet)
    f_id = ImageFont.truetype(FONT, 18)
    f_sub = ImageFont.truetype(FONT, 14)

    def clip(text, font, max_w=tw - 16):
        while text and font.getbbox(text)[2] > max_w:
            text = text[:-1]
        return text

    for i, rec in enumerate(records):
        x, y = (i % cols) * tw, (i // cols) * (th + label_h)
        im = Image.open(os.path.join(OUT, rec["poster"])).resize((tw, th))
        sheet.paste(im, (x, y))
        if safe_overlay:
            d = ImageDraw.Draw(sheet)
            s = tw / W
            d.rectangle([x, y, x + tw, y + SAFE["top"] * s],
                        outline=(255, 70, 70), width=2)
            d.rectangle([x + (W - SAFE["right_rail"]) * s, y, x + tw, y + th],
                        outline=(255, 70, 70), width=2)
            d.rectangle([x, y + (H - SAFE["bottom_ui"]) * s, x + tw, y + th],
                        outline=(255, 70, 70), width=2)
            bx, by, bw, bh = rec["caption_info"]["hook_box"]
            d.rectangle([x + bx * s, y + by * s, x + (bx + bw) * s,
                         y + (by + bh) * s], outline=(80, 255, 140), width=2)
        move = (f"zoom {rec['zoom'][0]}->{rec['zoom'][1]}" if rec["zoom"]
                else f"punch {rec['punch'] or 1.0}x")
        snd = "+".join(s[0] for s in rec["sound"])
        draw.text((x + 8, y + th + 7), clip(f"{rec['id']}  {snd}", f_id),
                  font=f_id, fill=(255, 255, 255))
        draw.text((x + 8, y + th + 33),
                  clip(f"{move} spd{rec['speed']} cap:{rec['caption']} "
                       f"I={rec['loudnorm_final']['input_i']:.1f} "
                       f"TP={rec['loudnorm_final']['input_tp']:.1f}", f_sub),
                  font=f_sub, fill=(170, 180, 190))
    sheet.save(path)
    print("QC sheet:", path, sheet.size)


def main():
    hero_mp4 = os.path.join(HERO_DIR, "hero7-kite.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-framerate", "30",
         "-i", os.path.join(FRAMES, "f_%04d.png"),
         "-vf", "scale=720:1280:flags=lanczos,format=yuv420p",
         "-c:v", "libx264", "-crf", "18", "-preset", "medium",
         "-r", "30", hero_mp4])
    print("hero", hero_mp4, flush=True)
    records = [build(v, hero_mp4) for v in VARIANTS]
    qc_sheet(records, os.path.join(OUT, "xsx-shorts-batch7-phone390.png"))
    qc_sheet(records, os.path.join(OUT, "xsx-shorts-batch7-phone390-safearea.png"),
             safe_overlay=True)
    doc = dict(batch=7, hero="blender/output/hero7/hero7-kite.mp4",
               target=dict(lufs=-14.0, true_peak_max=-1.5,
                           resolution=[W, H], fps=30),
               safe_area=SAFE, variants=records,
               all_pass=all(r["pass_all"] for r in records))
    with open(os.path.join(OUT, "verification.json"), "w") as fh:
        json.dump(doc, fh, indent=2)
    print(f"{len(records)} variants, all_pass={doc['all_pass']}")
    if not doc["all_pass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
