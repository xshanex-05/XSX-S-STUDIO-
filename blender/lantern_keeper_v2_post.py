"""Lantern Keeper v2 post: controlled warm bloom + encode + contact sheets.

In-scene halo was rejected (ring/balloon); bloom here only lifts pixels
already bright and warm (lantern glass, hut window), so the glow follows
the practical light without covering the face. Native render 360x640,
encoded 720x1280 labelled upscale. Reuses v1 synthesized score (not
ear-verified, placeholder) so the two modes stay comparable to v1.
"""
import glob, json, os, subprocess, sys
import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.expanduser(
    "~/workspace/your_files/xsx-studio-part1/lantern-keeper")
V2 = os.path.join(ROOT, "v2")

def bloom_frame(path, out_path, strength=0.85):
    img = Image.open(path).convert("RGB")
    a = np.asarray(img).astype(np.float32) / 255.0
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    warm = np.clip(a[..., 0] - a[..., 2], 0, 1)  # R>B: lantern/window
    mask = np.clip((lum - 0.45) / 0.55, 0, 1) ** 1.5 * (0.35 + 0.65 * warm)
    bright = Image.fromarray(
        np.clip(a * mask[..., None] * 255, 0, 255).astype(np.uint8))
    glow = bright.filter(ImageFilter.GaussianBlur(9))
    g = np.asarray(glow).astype(np.float32) / 255.0
    out = 1.0 - (1.0 - a) * (1.0 - g * strength)  # screen blend
    Image.fromarray(np.clip(out * 255, 0, 255).astype(np.uint8)).save(out_path)

def bloom_dir(src, dst):
    os.makedirs(dst, exist_ok=True)
    files = sorted(glob.glob(os.path.join(src, "f*.png")))
    for f in files:
        bloom_frame(f, os.path.join(dst, os.path.basename(f)))
    print("bloomed", len(files), src)
    return len(files)

def encode(profile, fps_in):
    frames = os.path.join(V2, f"frames-{profile}-bloom", "f%04d.png")
    out = os.path.join(V2, f"lantern-keeper-v2-{profile}.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-framerate", str(fps_in), "-i", frames,
         "-i", os.path.join(ROOT, "score.m4a"),
         "-vf", "scale=720:1280:flags=lanczos,fps=24,format=yuv420p",
         "-c:v", "libx264", "-crf", "18", "-preset", "medium",
         "-c:a", "aac", "-shortest", "-movflags", "+faststart", out],
        check=True, capture_output=True)
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_streams", "-show_format", "-count_frames", out],
        capture_output=True, text=True, check=True).stdout
    open(os.path.join(V2, f"ffprobe-v2-{profile}.json"), "w").write(probe)
    d = json.loads(probe)
    v = [s for s in d["streams"] if s["codec_type"] == "video"][0]
    print(profile, v["width"], v["height"], v.get("nb_read_frames"),
          d["format"]["duration"])
    return out

def contact(profile, times=(1.5, 4.8, 6.8, 9.2, 11.4)):
    """Phone-width contact: each frame 234px wide in a 3+2 grid, plus a
    v1-vs-v2 hero pair at 390px each."""
    fps = 12 if profile == "stop" else 24
    imgs = []
    for t in times:
        p = os.path.join(V2, f"frames-{profile}-bloom",
                         f"f{int(t * fps):04d}.png")
        imgs.append(Image.open(p).convert("RGB").resize((234, 416)))
    sheet = Image.new("RGB", (234 * 3, 416 * 2), (10, 10, 14))
    for i, im in enumerate(imgs):
        sheet.paste(im, ((i % 3) * 234, (i // 3) * 416))
    sheet.save(os.path.join(V2, f"contact-v2-{profile}-phone390.png"))
    v1 = Image.open(os.path.join(
        ROOT, "frames-stop", "f0136.png")).convert("RGB").resize((390, 693))
    v2 = Image.open(os.path.join(
        V2, f"frames-{profile}-bloom",
        f"f{int(11.4 * fps):04d}.png")).convert("RGB").resize((390, 693))
    pair = Image.new("RGB", (780, 693), (10, 10, 14))
    pair.paste(v1, (0, 0)); pair.paste(v2, (390, 0))
    pair.save(os.path.join(V2, f"hero-v1-vs-v2-{profile}-phone390.png"))
    print("contact", profile)

if __name__ == "__main__":
    for profile, fps_in in (("stop", 12), ("smooth", 24)):
        bloom_dir(os.path.join(V2, f"frames-{profile}"),
                  os.path.join(V2, f"frames-{profile}-bloom"))
        encode(profile, fps_in)
        contact(profile)
    print("POST_DONE")
