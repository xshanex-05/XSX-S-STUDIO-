"""Hero4 proof sheets: face v2/v3 before-after (full + phone390)
and kite hero strip. Run: python3 blender/make_hero4_sheets.py"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero4")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def label(img, text, size=30):
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, size)
    d.rectangle([0, 0, d.textbbox((0, 0), text, font=f)[2] + 24, size + 20],
                fill=(0, 0, 0))
    d.text((12, 9), text, font=f, fill=(255, 255, 255))
    return img


# face sheet: v2 front | v3 front | v3 three-quarter, cropped to head/shoulders
panels = []
for name, text in (("face-v2-front.png", "V2 BEFORE"),
                   ("face-v3-front.png", "V3 AFTER"),
                   ("face-v3-threequarter.png", "V3 3/4")):
    im = Image.open(os.path.join(OUT, name)).convert("RGB")
    im = im.crop((40, 90, 500, 700)).resize((460, 610), Image.LANCZOS)
    panels.append(label(im, text))
sheet = Image.new("RGB", (460 * 3 + 16, 610), (18, 18, 22))
for i, p in enumerate(panels):
    sheet.paste(p, (i * 468, 0))
sheet.save(os.path.join(OUT, "hero4-face-sheet.png"))
sheet.resize((390, int(610 * 390 / sheet.width)), Image.LANCZOS).save(
    os.path.join(OUT, "hero4-face-sheet-phone390.png"))
print("face sheet", sheet.size)

# kite strip from rendered frames 1/40/80/120
strip = Image.new("RGB", (405 * 4 + 24, 720), (18, 18, 22))
for i, fr in enumerate((1, 40, 80, 120)):
    im = Image.open(os.path.join(OUT, "kite4", f"f_{fr:04d}.png")).convert("RGB")
    strip.paste(label(im, f"f{fr}", 24), (i * 413, 0))
strip.save(os.path.join(OUT, "hero4-kite-strip.png"))
strip.resize((390, int(720 * 390 / strip.width)), Image.LANCZOS).save(
    os.path.join(OUT, "hero4-kite-strip-phone390.png"))
print("kite strip", strip.size)
