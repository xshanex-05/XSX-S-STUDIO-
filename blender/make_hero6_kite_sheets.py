"""Hero6 kite strip (batch6 part B): hero5 still-b vs hero6 stills a/b/c.
Run: python3 blender/make_hero6_kite_sheets.py"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero6")
HERO5 = os.path.join(HERE, "output", "hero5")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def label(img, text, size=26):
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, size)
    d.rectangle([0, 0, d.textbbox((0, 0), text, font=f)[2] + 20, size + 16],
                fill=(0, 0, 0))
    d.text((10, 7), text, font=f, fill=(255, 255, 255))
    return img


panels = []
for path, text in ((os.path.join(HERO5, "hero5-kite-still-b.png"), "HERO5 B"),
                   (os.path.join(OUT, "hero6-kite-still-a.png"), "HERO6 A f30"),
                   (os.path.join(OUT, "hero6-kite-still-b.png"), "HERO6 B f90"),
                   (os.path.join(OUT, "hero6-kite-still-c.png"), "HERO6 C f120")):
    im = Image.open(path).convert("RGB").resize((405, 720), Image.LANCZOS)
    panels.append(label(im, text))
sheet = Image.new("RGB", (405 * 4, 720), (18, 18, 22))
for i, p in enumerate(panels):
    sheet.paste(p, (i * 405, 0))
sheet.save(os.path.join(OUT, "hero6-kite-strip.png"))
sheet.resize((390, int(720 * 390 / sheet.width)), Image.LANCZOS).save(
    os.path.join(OUT, "hero6-kite-strip-phone390.png"))
print("hero6 kite strip", sheet.size)
