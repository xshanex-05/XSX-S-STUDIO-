"""Leap 3 post: grade frames (grade_post), hold to 24fps, upscale,
loudnorm, contact strip, phase sheet, hero poster with title."""
import glob, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont
from grade_post import grade_dir, grade_frame

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "leap3")
FR = os.path.join(OUT, "frames")
GR = os.path.join(OUT, "frames_graded")

def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)

def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

frames = sorted(glob.glob(os.path.join(FR, "*.png")))
assert len(frames) == 96, f"expected 96 frames, got {len(frames)}"
grade_dir(FR, GR)

run(["ffmpeg", "-y", "-framerate", "12",
     "-i", os.path.join(GR, "f_%04d.png"),
     "-i", os.path.join(OUT, "leap3-audio.wav"),
     "-filter_complex",
     "[0:v]fps=24,scale=720:1280:flags=lanczos,format=yuv420p[v];"
     "[1:a]loudnorm=I=-14:TP=-1.5:LRA=9[a]",
     "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow",
     "-crf", "17", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
     "-t", "8", "-movflags", "+faststart",
     os.path.join(OUT, "xsx-leap3-daykeeper.mp4")])

# contact strip, phone width
picks = [1, 18, 34, 48, 60, 72, 84, 96]
strip = Image.new("RGB", (390 * 4, 693 * 2), (8, 12, 22))
for i, fr in enumerate(picks):
    im = Image.open(os.path.join(GR, f"f_{fr:04d}.png")).resize((390, 693))
    strip.paste(im, ((i % 4) * 390, (i // 4) * 693))
strip.save(os.path.join(OUT, "leap3-strip-phone390.png"))

# phase sheet: dawn / golden / dusk / night, labelled
labels = [(6, "DAWN"), (36, "GOLDEN"), (62, "DUSK"), (90, "NIGHT")]
sheet = Image.new("RGB", (390 * 4 + 36, 693 + 48), (8, 12, 22))
d = ImageDraw.Draw(sheet)
for i, (fr, lab) in enumerate(labels):
    im = Image.open(os.path.join(GR, f"f_{fr:04d}.png")).resize((390, 693))
    sheet.paste(im, (i * 402, 48))
    d.text((i * 402 + 10, 12), lab, fill=(255, 224, 170), font=font(24))
sheet.save(os.path.join(OUT, "leap3-phases-phone390.png"))

# hero poster from hero raw still (graded + title)
hero_raw = os.path.join(OUT, "leap3-hero-raw.png")
if os.path.exists(hero_raw):
    poster = grade_frame(Image.open(hero_raw), seed=7).resize((720, 1280))
    grad = Image.new("L", (1, 1280))
    for y in range(1280):
        grad.putpixel((0, y), int(190 * max(0.0, (y - 880) / 400) ** 1.5))
    black = Image.new("RGB", (720, 1280), (4, 8, 16))
    poster = Image.composite(black, poster, grad.resize((720, 1280)))
    d = ImageDraw.Draw(poster)
    title, sub = "THE DAY KEEPER", "XSX STUDIO"
    for text, size, y, col in ((title, 54, 1090, (255, 240, 214)),
                               (sub, 26, 1165, (255, 205, 140))):
        f = font(size)
        w = d.textlength(text, font=f)
        d.text(((720 - w) / 2, y), text, fill=col, font=f)
    poster.save(os.path.join(OUT, "leap3-hero-poster.png"))
    print("POSTER done")
print("POST DONE")
