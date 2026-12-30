#!/usr/bin/env python3
"""XSX Studio profile v3: profile-only, logo mark + XSX STUDIO only.
No tagline, no Made with text. Flat code-drawn noir, original Studio mark."""
from PIL import Image, ImageDraw, ImageFont
import math, os

S = 4
NAVY = (10, 14, 28)
NAVY2 = (16, 22, 42)
INK = (6, 8, 16)
AMBER = (232, 164, 65)
RED = (199, 44, 52)
WHITE = (242, 238, 228)
BOLD = "/usr/share/fonts/truetype/noto/NotoSansDisplay-Bold.ttf"

def sc(v): return v * S
def pts(p): return [(x * S, y * S) for x, y in p]

def mark(d, cx, cy, size):
    h = size / 2
    L, t = size * 0.30, max(6, size * 0.045)
    for sx, sy in ((-1,-1),(1,-1),(-1,1),(1,1)):
        x0, y0 = cx + sx * h, cy + sy * h
        d.line(pts([(x0, y0), (x0 - sx * L, y0)]), fill=AMBER, width=int(t * S))
        d.line(pts([(x0, y0), (x0, y0 - sy * L)]), fill=AMBER, width=int(t * S))
    a = size * 0.29
    t2 = size * 0.082
    def bar(p1, p2, fill):
        dx, dy = p2[0]-p1[0], p2[1]-p1[1]
        ln = math.hypot(dx, dy); nx, ny = -dy/ln*t2, dx/ln*t2
        d.polygon(pts([(p1[0]+nx, p1[1]+ny),(p2[0]+nx, p2[1]+ny),
                       (p2[0]-nx, p2[1]-ny),(p1[0]-nx, p1[1]-ny)]), fill=fill)
    bar((cx-a, cy-a), (cx+a, cy+a), WHITE)
    bar((cx+a, cy-a), (cx-a, cy+a), WHITE)
    bar((cx-a*0.62, cy+a*0.62), (cx-a, cy+a), RED)
    r = size * 0.080
    d.polygon(pts([(cx-r*0.75, cy-r),(cx-r*0.75, cy+r),(cx+r*1.15, cy)]), fill=NAVY)

def skyline(d, W, base_y, colour, seed_h):
    x, i = -20, 0
    while x < W + 20:
        bw = 70 + (i * 53) % 90
        bh = seed_h + (i * 137) % 170
        top = base_y - bh
        d.rectangle([sc(x), sc(top), sc(x + bw), sc(base_y)], fill=colour)
        if i % 3 == 0:
            d.rectangle([sc(x + bw*0.22), sc(top - 26), sc(x + bw*0.78), sc(top)], fill=colour)
            d.polygon(pts([(x+bw*0.5, top-58),(x+bw*0.38, top-26),(x+bw*0.62, top-26)]), fill=colour)
        for wy in range(int(top) + 24, int(base_y) - 16, 36):
            for wx in range(int(x) + 14, int(x + bw) - 12, 28):
                if (wx * 7 + wy * 13 + i * 31) % 6 == 0:
                    d.rectangle([sc(wx), sc(wy), sc(wx+7), sc(wy+10)], fill=AMBER)
        x += bw + 10
        i += 1

W = H = 1080
img = Image.new("RGB", (W*S, H*S), NAVY)
d = ImageDraw.Draw(img)
# sparse rain, kept away from centre mark area
for i in range(34):
    x = (i * 173) % W
    y = (i * 291) % 760
    if 250 < x < 830 and 130 < y < 720:
        continue
    d.line(pts([(x, y), (x - 9, y + 34)]), fill=(70, 84, 120), width=int(2.2 * S))
skyline(d, W, 1080, NAVY2, 30)
skyline(d, W, 1080, INK, 0)
mark(d, 540, 428, 540)
# XSX STUDIO only, tracked, clean
f = ImageFont.truetype(BOLD, 88 * S)
s, tracking = "XSX STUDIO", 6
widths = [d.textlength(ch, font=f) for ch in s]
total = sum(widths) + tracking * S * (len(s) - 1)
x = 540 * S - total / 2
for ch, w in zip(s, widths):
    d.text((x, 756 * S), ch, font=f, fill=WHITE)
    x += w + tracking * S
d.rectangle([sc(478), sc(884), sc(602), sc(892)], fill=RED)

out = os.path.expanduser("~/workspace/your_files/xsx-studio-part1/xsx-studio-profile-v3.png")
img = img.resize((1080, 1080), Image.LANCZOS)
img.save(out)
print(out, img.size, os.path.getsize(out))
