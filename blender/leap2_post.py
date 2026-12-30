"""Leap 2 post: hold to 24fps, upscale, grain, loudnorm, sheets, poster.

Poster: hero raw still + title treatment (THE FIRST LIGHT / XSX STUDIO)
with a soft bottom gradient -- thumbnail/poster ready at 720x1280.
Face sheet: five replacement expressions side by side with labels.
"""
import os, subprocess, glob
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "leap2")
FR = os.path.join(OUT, "frames")

def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)

def font(size, bold=True):
    paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
             else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

frames = sorted(glob.glob(os.path.join(FR, "*.png")))
assert len(frames) == 96, f"expected 96 frames, got {len(frames)}"

run(["ffmpeg", "-y", "-framerate", "12", "-i", os.path.join(FR, "f_%04d.png"),
     "-i", os.path.join(OUT, "leap2-audio.wav"),
     "-filter_complex",
     "[0:v]fps=24,scale=720:1280:flags=lanczos,"
     "noise=alls=7:allf=t,vignette=angle=0.42,format=yuv420p[v];"
     "[1:a]loudnorm=I=-14:TP=-1.5:LRA=9[a]",
     "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow",
     "-crf", "17", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
     "-t", "8", "-movflags", "+faststart",
     os.path.join(OUT, "xsx-leap2-firstlight.mp4")])

# contact strip (8 beats) at phone width
picks = [1, 18, 34, 48, 60, 72, 84, 96]
strip = Image.new("RGB", (390 * 4, 693 * 2), (8, 12, 22))
for i, fr in enumerate(picks):
    im = Image.open(os.path.join(FR, f"f_{fr:04d}.png")).resize((390, 693))
    strip.paste(im, ((i % 4) * 390, (i // 4) * 693))
strip.save(os.path.join(OUT, "leap2-strip-phone390.png"))

# world 1 vs world 2 (same puppet system, two handmade worlds)
old_p = os.path.join(HERE, "output", "leap", "frames", "f_0096.png")
sheet = Image.new("RGB", (390 * 2 + 12, 693 + 44), (8, 12, 22))
d = ImageDraw.Draw(sheet)
if os.path.exists(old_p):
    sheet.paste(Image.open(old_p).convert("RGB").resize((390, 693)), (0, 44))
sheet.paste(Image.open(os.path.join(FR, "f_0096.png")).resize((390, 693)),
            (402, 44))
d.text((8, 12), "WORLD 1  Seed Keeper (forest)", fill=(190, 235, 200),
       font=font(19))
d.text((410, 12), "WORLD 2  First Light (snow village)",
       fill=(255, 214, 150), font=font(19))
sheet.save(os.path.join(OUT, "leap2-vs-leap1-phone390.png"))

# replacement-face sheet
names = ["neutral", "surprised", "determined", "wonder", "joy"]
imgs = []
for n in names:
    p = os.path.join(OUT, f"face-{n}.png")
    if os.path.exists(p):
        imgs.append((n, Image.open(p).convert("RGB")))
if imgs:
    w, h = 312, 386
    sheet = Image.new("RGB", (w * len(imgs), h + 40), (8, 12, 22))
    d = ImageDraw.Draw(sheet)
    for i, (n, im) in enumerate(imgs):
        sheet.paste(im.resize((w, h)), (i * w, 40))
        d.text((i * w + 10, 10), n.upper(), fill=(255, 220, 170),
               font=font(20))
    sheet.save(os.path.join(OUT, "leap2-faces-phone390.png"))

# hero poster with title treatment
hero_p = os.path.join(OUT, "leap2-hero-raw.png")
if os.path.exists(hero_p):
    poster = Image.open(hero_p).convert("RGB").resize((720, 1280),
                                                       Image.LANCZOS)
    grad = Image.new("L", (1, 1280))
    for y in range(1280):
        grad.putpixel((0, y), int(215 * max(0.0, (y - 860) / 420.0) ** 1.4))
    dark = Image.new("RGB", (720, 1280), (5, 8, 18))
    poster = Image.composite(dark, poster,
                             grad.resize((720, 1280)).filter(
                                 ImageFilter.GaussianBlur(2)))
    d = ImageDraw.Draw(poster)
    title, sub = "THE FIRST LIGHT", "XSX  STUDIO"
    for text, fnt, y, fill in ((title, font(64), 1062, (255, 232, 190)),
                               (sub, font(30), 1152, (190, 215, 240))):
        tw = d.textlength(text, font=fnt)
        d.text(((720 - tw) / 2 + 2, y + 3), text, font=fnt, fill=(0, 0, 0))
        d.text(((720 - tw) / 2, y), text, font=fnt, fill=fill)
    # small lantern dot over the I of LIGHT feel: warm accent rule
    d.rectangle([300, 1042, 420, 1047], fill=(255, 190, 90))
    poster.save(os.path.join(OUT, "leap2-hero-poster.png"))
print("POST DONE")
