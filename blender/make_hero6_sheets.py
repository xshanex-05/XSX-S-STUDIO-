"""Hero6 face proof sheet: v4/v5 front + three-quarter (full + phone390).
Run: python3 blender/make_hero6_sheets.py"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "hero6")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def label(img, text, size=30):
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, size)
    d.rectangle([0, 0, d.textbbox((0, 0), text, font=f)[2] + 24, size + 20],
                fill=(0, 0, 0))
    d.text((12, 9), text, font=f, fill=(255, 255, 255))
    return img


panels = []
for name, text in (("face-v4-front.png", "V4 FRONT"),
                   ("face-v5-front.png", "V5 FRONT"),
                   ("face-v4-threequarter.png", "V4 3/4"),
                   ("face-v5-threequarter.png", "V5 3/4")):
    im = Image.open(os.path.join(OUT, name)).convert("RGB")
    im = im.crop((40, 90, 500, 700)).resize((460, 610), Image.LANCZOS)
    panels.append(label(im, text))
sheet = Image.new("RGB", (460 * 4 + 24, 610), (18, 18, 22))
for i, p in enumerate(panels):
    sheet.paste(p, (i * 468, 0))
sheet.save(os.path.join(OUT, "hero6-face-sheet.png"))
sheet.resize((390, int(610 * 390 / sheet.width)), Image.LANCZOS).save(
    os.path.join(OUT, "hero6-face-sheet-phone390.png"))
print("face sheet", sheet.size)
