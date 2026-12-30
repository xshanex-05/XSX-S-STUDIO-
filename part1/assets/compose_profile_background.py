from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
import os

BASE = "~/workspace/your_files/xsx-studio-part1"
ASSETS = os.path.join(BASE, "assets")
PROFILE_BASE = os.path.join(ASSETS, "media-generation-square-neo-noir-retro-future-c-0-472f9ba4-f0d7-4ca5-8d7b-f9c78fce491d.webp")
BG_BASE = os.path.join(ASSETS, "media-generation-vertical-9-16-neo-noir-retro-f-0-e07c804e-9913-4729-a04f-bde844e8294e.webp")
LOGO = "~/workspace/brand/xshanex-logo-main.jpg"
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSansDisplay-Bold.ttf"
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"

def cover(im, w, h):
    im = im.convert("RGB")
    scale = max(w / im.width, h / im.height)
    nw, nh = round(im.width * scale), round(im.height * scale)
    im = im.resize((nw, nh), Image.LANCZOS)
    x = (nw - w) // 2
    y = (nh - h) // 2
    return im.crop((x, y, x + w, y + h))

def logo_rgba(target_w):
    im = Image.open(LOGO).convert("RGB")
    # Hard threshold: near-black JPG background (~22) -> transparent, logo pixels kept exact.
    gray = im.convert("L")
    alpha = gray.point(lambda p: 0 if p <= 40 else 255)
    rgba = im.convert("RGBA")
    rgba.putalpha(alpha)
    bbox = alpha.getbbox()
    rgba = rgba.crop(bbox)
    h = round(rgba.height * target_w / rgba.width)
    return rgba.resize((target_w, h), Image.LANCZOS)

def spaced_text(draw, center_x, y, text, font, fill, tracking=0):
    widths = [draw.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = center_x - total / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill)
        x += w + tracking
    return total

# ---------- Profile 1080x1080 ----------
prof = cover(Image.open(PROFILE_BASE), 1080, 1080)
logo = logo_rgba(640)
prof_rgba = prof.convert("RGBA")
# Logo dominant centre, no backing, no glow. Centre of logo slightly above middle
# so XSX STUDIO fits inside the circle crop.
lx = (1080 - logo.width) // 2
ly = 385 - logo.height // 2
prof_rgba.alpha_composite(logo, (lx, ly))
d = ImageDraw.Draw(prof_rgba)
font_studio = ImageFont.truetype(FONT_BOLD, 66)
spaced_text(d, 540, 696, "XSX STUDIO", font_studio, (255, 255, 255, 255), tracking=14)
# thin teal rule under text
d.rectangle([390, 790, 690, 796], fill=(45, 212, 191, 255))
prof_out = prof_rgba.convert("RGB")
prof_out.save(os.path.join(BASE, "xsx-studio-profile.png"), optimize=True)

# ---------- Background 1080x1920 ----------
bg = cover(Image.open(BG_BASE), 1080, 1920).convert("RGBA")
# subtle top gradient for title readability only
grad = Image.new("L", (1, 560), 0)
for yy in range(560):
    grad.putpixel((0, yy), int(150 * (1 - yy / 560) ** 1.6))
grad = grad.resize((1080, 560))
black = Image.new("RGBA", (1080, 560), (2, 10, 16, 255))
black.putalpha(grad)
bg.alpha_composite(black, (0, 0))

d = ImageDraw.Draw(bg)
font_title = ImageFont.truetype(FONT_BOLD, 96)
spaced_text(d, 540, 158, "XSX STUDIO", font_title, (255, 255, 255, 255), tracking=10)
d.rectangle([400, 292, 680, 298], fill=(45, 212, 191, 255))
font_tag = ImageFont.truetype(FONT, 42)
spaced_text(d, 540, 322, "Experiment. Study. Execute.", font_tag, (214, 240, 238, 255), tracking=2)

# Small integrated neon signs (drawn, spelled exactly)
def neon_sign(img, cx, cy, word, color):
    font = ImageFont.truetype(FONT_BOLD, 34)
    # vertical sign plate
    w, h = 58, len(word) * 44 + 36
    plate = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    pd = ImageDraw.Draw(plate)
    pd.rounded_rectangle([20, 20, 20 + w, 20 + h], radius=14, fill=(4, 12, 18, 215), outline=color + (255,), width=3)
    y = 38
    for ch in word:
        tw = pd.textlength(ch, font=font)
        pd.text((20 + (w - tw) / 2, y), ch, font=font, fill=color + (255,))
        y += 44
    glow = plate.filter(ImageFilter.GaussianBlur(10))
    img.alpha_composite(glow, (cx - plate.width // 2, cy - plate.height // 2))
    img.alpha_composite(plate, (cx - plate.width // 2, cy - plate.height // 2))

neon_sign(bg, 52, 1010, "HOTEL", (255, 176, 72))
neon_sign(bg, 1028, 820, "NOIR", (45, 212, 191))

bg_out = bg.convert("RGB")
bg_out.save(os.path.join(BASE, "xsx-studio-background.png"), optimize=True)

# ---------- QC previews in /tmp ----------
prof_out.resize((390, 390), Image.LANCZOS).save("/tmp/xsx-profile-390.png")
bg_out.resize((390, 693), Image.LANCZOS).save("/tmp/xsx-background-390.png")
# circle crop at phone size
circle = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
mask = Image.new("L", (1080, 1080), 0)
ImageDraw.Draw(mask).ellipse([0, 0, 1080, 1080], fill=255)
circle.paste(prof_out, (0, 0))
circle.putalpha(mask)
bgc = Image.new("RGBA", (1080, 1080), (24, 24, 28, 255))
bgc.alpha_composite(circle)
bgc.convert("RGB").resize((390, 390), Image.LANCZOS).save("/tmp/xsx-profile-circle-390.png")
# 1:1 logo edge crop for rectangle check
prof_out.crop((140, 180, 940, 700)).save("/tmp/xsx-profile-logo-crop.png")

for name in ["xsx-studio-profile.png", "xsx-studio-background.png"]:
    p = os.path.join(BASE, name)
    im = Image.open(p)
    print(name, im.size, os.path.getsize(p))
print("logo placed", logo.size, "at", lx, ly)
