"""Post: stop-motion hold to 24fps, upscale, grain, loudnorm, sheets."""
import os, subprocess, glob
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "leap")
FR = os.path.join(OUT, "frames")

def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)

frames = sorted(glob.glob(os.path.join(FR, "*.png")))
assert len(frames) == 96, f"expected 96 frames, got {len(frames)}"

# video: 12 unique poses held x2 -> 24fps, 720x1280, film grain + vignette
run(["ffmpeg", "-y", "-framerate", "12", "-i", os.path.join(FR, "f_%04d.png"),
     "-i", os.path.join(OUT, "leap-audio.wav"),
     "-filter_complex",
     "[0:v]fps=24,scale=720:1280:flags=lanczos,"
     "noise=alls=7:allf=t,vignette=angle=0.42,format=yuv420p[v];"
     "[1:a]loudnorm=I=-14:TP=-1.5:LRA=9[a]",
     "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow",
     "-crf", "17", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
     "-t", "8", "-movflags", "+faststart",
     os.path.join(OUT, "xsx-leap-seedkeeper.mp4")])

# contact strip (8 beats) at phone width
picks = [1, 18, 34, 48, 60, 72, 84, 96]
strip = Image.new("RGB", (390 * 4, 693 * 2), (10, 14, 16))
for i, fr in enumerate(picks):
    im = Image.open(os.path.join(FR, f"f_{fr:04d}.png")).resize((390, 693))
    strip.paste(im, ((i % 4) * 390, (i // 4) * 693))
strip.save(os.path.join(OUT, "leap-strip-phone390.png"))

# before/after: batch7 kite (old direction) vs leap final, both 390 wide
old = os.path.join(HERE, "output", "hero7", "hero7-kite-strip-phone390.png")
new = Image.open(os.path.join(FR, "f_0096.png")).resize((390, 693))
sheet = Image.new("RGB", (390 * 2 + 12, 693 + 44), (10, 14, 16))
d = ImageDraw.Draw(sheet)
if os.path.exists(old):
    o = Image.open(old).convert("RGB")
    o.thumbnail((390, 693))
    sheet.paste(o, (0, 44))
sheet.paste(new, (402, 44))
d.text((8, 12), "BEFORE  batch7 kite (small tweaks)", fill=(235, 230, 220))
d.text((410, 12), "LEAP  Seed Keeper (new world)", fill=(255, 210, 140))
sheet.save(os.path.join(OUT, "leap-vs-batch7-phone390.png"))

# poster from final frame, upscaled
Image.open(os.path.join(FR, "f_0096.png")).resize(
    (720, 1280), Image.LANCZOS).save(os.path.join(OUT, "leap-poster.png"))
print("POST DONE")
