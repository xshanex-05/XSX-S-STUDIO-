#!/usr/bin/env python3
"""XSX Studio detective v5 - code animation engine.
Painterly brush texture inside shapes, articulated fingers, moving train/cars,
coat folds, three-quarter head turn, stronger stride, detailed buildings.
All shapes are code: bezier paths, brush strokes, glow, grain, halftone.
"""
import math, random, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageEnhance

import os
W, H, SS = 1080, 1920, int(os.environ.get('SS','2'))
OUT = "output-legacy"
rng = random.Random(23)

def S(v): return v * SS
def P(pts): return [(S(x), S(y)) for x, y in pts]

def bez(p0, p1, p2, p3, n=24):
    out = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        out.append((u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0],
                    u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]))
    return out

def chain(*segs):
    out = []
    for s in segs:
        out += s[1:] if out else s
    return out

def lerp(a, b, t): return a + (b - a) * t
def mix(c1, c2, t): return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))

def grad_shape(base, pts, top, bottom, alpha=255):
    """Polygon filled with vertical gradient via mask."""
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = max(2, int(S(x1 - x0)) + 2), max(2, int(S(y1 - y0)) + 2)
    import numpy as np
    t = np.linspace(0, 1, h)[:, None]
    arr = (np.array(top)[None, :] * (1 - t) + np.array(bottom)[None, :] * t).astype('uint8')
    g = Image.fromarray(np.repeat(arr[:, None, :], w, axis=1))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon([(S(x - x0), S(y - y0)) for x, y in pts], fill=alpha)
    base.paste(g, (int(S(x0)), int(S(y0))), mask)
    return mask

def brush_shape(base, pts, top, bottom, seed=1, density=90, angle=-0.5):
    """Gradient shape + clipped painterly brush strokes inside it."""
    grad_shape(base, pts, top, bottom)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = max(2, int(S(x1 - x0)) + 2), max(2, int(S(y1 - y0)) + 2)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer, "RGBA")
    r = random.Random(seed)
    light = mix(top, (255, 235, 210), 0.28)
    dark = mix(bottom, (0, 0, 0), 0.35)
    for i in range(density):
        cx = r.uniform(0, x1 - x0); cy = r.uniform(0, y1 - y0)
        ln = r.uniform(28, 120); wd = r.uniform(4, 13)
        a = angle + r.uniform(-0.22, 0.22)
        col = light if r.random() < 0.42 else dark
        alpha = r.randint(22, 68)
        # tapered brush dab: thick middle, thin ends
        for k in range(5):
            f = k / 4
            px = cx + math.cos(a) * ln * (f - 0.5)
            py = cy + math.sin(a) * ln * (f - 0.5)
            rr = wd * (0.35 + 0.65 * math.sin(f * math.pi))
            ld.ellipse([S(px - rr), S(py - rr * 0.55), S(px + rr), S(py + rr * 0.55)],
                       fill=col + (alpha,))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon([(S(x - x0), S(y - y0)) for x, y in pts], fill=255)
    base.paste(layer, (int(S(x0)), int(S(y0))), Image.composite(
        layer.split()[3], Image.new("L", (w, h), 0), mask))
    return mask

def stroke(d, pts, fill, width=3, joint="curve"):
    d.line(P(pts), fill=fill, width=int(S(width)), joint=joint)

def capsule(d, a, b, w0, w1, fill):
    """Tapered limb segment a->b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = max(1.0, math.hypot(dx, dy)); nx, ny = -dy / L, dx / L
    pts = [(a[0] + nx*w0/2, a[1] + ny*w0/2), (b[0] + nx*w1/2, b[1] + ny*w1/2),
           (b[0] - nx*w1/2, b[1] - ny*w1/2), (a[0] - nx*w0/2, a[1] - ny*w0/2)]
    d.polygon(P(pts), fill=fill)
    for c, w in ((a, w0), (b, w1)):
        d.ellipse([S(c[0]-w/2), S(c[1]-w/2), S(c[0]+w/2), S(c[1]+w/2)], fill=fill)

def font(sz, bold=True):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else \
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(p, int(S(sz)))

# ---------------------------------------------------------------- background
def skyline(d, base_y, color, seed, hmin, hmax, win_alpha=140):
    r = random.Random(seed); x = -40
    while x < W + 40:
        bw = r.uniform(70, 150); bh = r.uniform(hmin, hmax)
        top = base_y - bh
        d.rectangle([S(x), S(top), S(x + bw), S(base_y)], fill=color)
        # cornice + parapet detail
        d.rectangle([S(x - 5), S(top - 8), S(x + bw + 5), S(top + 4)], fill=color)
        d.line([S(x - 5), S(top + 4), S(x + bw + 5), S(top + 4)],
               fill=(120, 170, 200, 70), width=int(S(2)))
        if r.random() < 0.3:  # water tower
            tx2 = x + bw * r.uniform(0.25, 0.65)
            d.polygon(P([(tx2 - 26, top - 58), (tx2 + 26, top - 58),
                         (tx2 + 20, top - 8), (tx2 - 20, top - 8)]), fill=color)
            d.polygon(P([(tx2 - 30, top - 58), (tx2, top - 92), (tx2 + 30, top - 58)]), fill=color)
            for lx in (-18, 18):
                d.line([S(tx2 + lx), S(top - 10), S(tx2 + lx * 1.4), S(top + 26)],
                       fill=color, width=int(S(4)))
        if r.random() < 0.4:  # antenna + beacon
            ax = x + bw * r.uniform(0.2, 0.8)
            ah = r.uniform(50, 110)
            d.line([S(ax), S(top), S(ax), S(top - ah)],
                   fill=color, width=int(S(3)))
            d.ellipse([S(ax - 4), S(top - ah - 4), S(ax + 4), S(top - ah + 4)],
                      fill=(255, 70, 70, 200))
        if r.random() < 0.5:  # spire
            cx = x + bw / 2
            d.polygon(P([(cx - bw*0.28, top), (cx, top - r.uniform(60, 150)), (cx + bw*0.28, top)]), fill=color)
            d.line([S(cx), S(top - 140), S(cx), S(top - 190)], fill=color, width=int(S(3)))
        # window grid
        for wy in range(int(top + 26), int(base_y - 20), 34):
            for wx in range(int(x + 12), int(x + bw - 14), 24):
                if r.random() < 0.34:
                    warm = r.choice([(255, 190, 110), (255, 214, 150), (170, 220, 255)])
                    d.rectangle([S(wx), S(wy), S(wx + 10), S(wy + 15)],
                                fill=warm + (win_alpha,))
                    d.line([S(wx + 5), S(wy), S(wx + 5), S(wy + 15)],
                           fill=(10, 18, 30, 160), width=int(S(1.6)))  # mullion
                    if r.random() < 0.3:  # half blind
                        d.rectangle([S(wx), S(wy), S(wx + 10), S(wy + 7)],
                                    fill=(20, 30, 44, 170))
        if r.random() < 0.45 and bw > 95:  # fire escape
            fx0 = x + bw * 0.18
            for lvl in range(3):
                fy = top + 90 + lvl * 120
                if fy < base_y - 60:
                    d.line([S(fx0), S(fy), S(fx0 + 62), S(fy)],
                           fill=(6, 10, 18, 220), width=int(S(4)))
                    for bx in range(0, 63, 12):
                        d.line([S(fx0 + bx), S(fy - 22), S(fx0 + bx), S(fy)],
                               fill=(6, 10, 18, 200), width=int(S(2)))
                    d.line([S(fx0 + 6), S(fy), S(fx0 + 56), S(fy + 118)],
                           fill=(6, 10, 18, 180), width=int(S(3)))
        x += bw + r.uniform(4, 26)

def neon_sign(img, x, y, text, color, fh=64, flicker=1.0):
    f = font(fh); pad = 16
    tw = max(f.getbbox(c)[2] for c in text) / SS
    bh = fh * 1.28; w = tw + pad * 2; h = bh * len(text) + pad
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([S(x), S(y), S(x + w), S(y + h)], radius=S(26),
                         fill=color + (int(90 * flicker),))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(S(22))))
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([S(x), S(y), S(x + w), S(y + h)], radius=S(26),
                        fill=(8, 10, 18, 235), outline=color + (255,), width=int(S(3)))
    for i, c in enumerate(text):
        bb = f.getbbox(c); cw = bb[2] / SS
        d.text((S(x + (w - cw) / 2), S(y + pad/2 + i * bh)), c, font=f,
               fill=mix(color, (255, 255, 255), 0.35) + (int(255 * flicker),))
    return (x + w / 2, y + h, color)

def draw_dynamic(img, t):
    """Moving elevated train + flying cars, drawn per frame over static bg."""
    d = ImageDraw.Draw(img, "RGBA")
    # elevated track bed (static geometry, train moves along it)
    stroke(d, [(300, 1095), (1080, 945)], (10, 16, 26, 255), 14)
    stroke(d, [(300, 1085), (1080, 935)], (255, 190, 115, 150), 4)
    for px in (430, 700, 950):
        d.rectangle([S(px), S(1010 - (px - 430) * 0.18), S(px + 26), S(1400)],
                    fill=(8, 14, 24, 255))
        d.line([S(px + 26), S(1010 - (px - 430) * 0.18), S(px + 26), S(1400)],
               fill=(110, 170, 200, 70), width=int(S(2)))
    # train: 5 cars moving right-to-left along diagonal, windows lit, headlight
    span = 1750
    head_x = 1250 - ((t * 330) % span)
    for car in range(5):
        cx0 = head_x + car * 235
        if cx0 > 1150 or cx0 < -280:
            continue
        def ty(x): return 985 - (x - 330) * 0.187
        body = [(cx0, ty(cx0)), (cx0 + 220, ty(cx0 + 220)),
                (cx0 + 220, ty(cx0 + 220) + 82), (cx0, ty(cx0) + 82)]
        grad_shape(img, body, (62, 88, 112), (18, 30, 48))
        d = ImageDraw.Draw(img, "RGBA")
        stroke(d, [body[0], body[1]], (170, 215, 240, 220), 5)
        for wi in range(4):
            wx = cx0 + 22 + wi * 50; wy = ty(wx) + 18
            flick = 0.75 + 0.25 * math.sin(t * 9 + car * 3 + wi)
            d.rounded_rectangle([S(wx), S(wy), S(wx + 36), S(wy + 34)], radius=S(6),
                                fill=(255, 208, 135, int(225 * flick)))
            # passenger silhouettes in some windows
            if (car + wi) % 3 == 0:
                d.ellipse([S(wx + 11), S(wy + 10), S(wx + 25), S(wy + 26)],
                          fill=(30, 24, 20, 220))
                d.rectangle([S(wx + 8), S(wy + 24), S(wx + 28), S(wy + 34)],
                            fill=(30, 24, 20, 220))
        if car == 0:  # headlight beam
            beam = Image.new("RGBA", img.size, (0, 0, 0, 0))
            bd = ImageDraw.Draw(beam)
            bd.polygon(P([(cx0, ty(cx0) + 46), (cx0 - 260, ty(cx0) + 96),
                          (cx0 - 260, ty(cx0) + 10)]), fill=(255, 225, 170, 60))
            img.alpha_composite(beam.filter(ImageFilter.GaussianBlur(S(16))))
            d = ImageDraw.Draw(img, "RGBA")
            d.ellipse([S(cx0 - 10), S(ty(cx0) + 36), S(cx0 + 12), S(ty(cx0) + 58)],
                      fill=(255, 240, 200, 255))
    # flying cars with trails, two lanes opposite directions
    for i, (cy, sp, col, dirn) in enumerate([(215, 230, (255, 90, 90), 1),
                                             (400, 175, (110, 220, 255), -1),
                                             (300, 150, (255, 190, 90), 1)]):
        raw = (t * sp + i * 620) % 1560
        cx = raw - 240 if dirn > 0 else 1320 - raw
        for k in range(9):
            a = int(140 * (1 - k / 9))
            x1 = cx - dirn * k * 27; x2 = cx - dirn * (k + 1) * 27
            stroke(d, [(x1, cy + k * 6), (x2, cy + (k + 1) * 6)], col + (a,), 5 - k * 0.35)
        capsule(d, (cx - dirn * 34, cy + 2), (cx + dirn * 34, cy - 2), 15, 11,
                (34, 54, 76, 255))
        d.ellipse([S(cx - 12), S(cy - 14), S(cx + 16), S(cy - 3)], fill=(90, 140, 175, 255))
        lx = cx + dirn * 30
        d.ellipse([S(lx - 9), S(cy - 6), S(lx + 11), S(cy + 6)], fill=col + (255,))

def background(t=0.0, dynamic=True):
    img = Image.new("RGBA", (S(W), S(H)), (6, 12, 24, 255))
    # sky gradient + horizon glow
    import numpy as np
    f = np.linspace(0, 1, S(H))[:, None]
    top = np.array([5, 10, 22]); mid = np.array([16, 42, 58]); bot = np.array([4, 8, 16])
    arr = np.where(f < 0.62, top * (1 - np.minimum(1, f*1.6)) + mid * np.minimum(1, f*1.6),
                   mid * (1 - (f-0.62)/0.38) + bot * ((f-0.62)/0.38)).astype('uint8')
    img.paste(Image.fromarray(np.repeat(arr[:, None, :], S(W), axis=1)), (0, 0))
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.ellipse([S(240), S(560), S(860), S(1240)], fill=(70, 150, 180, 70))   # city haze
    gd.ellipse([S(600), S(90), S(900), S(390)], fill=(190, 215, 235, 120))  # moon halo
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(S(60))))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([S(665), S(140), S(845), S(320)], fill=(214, 228, 240, 255))  # moon
    for cx, cy, cw in [(560, 150, 420), (760, 250, 380), (300, 90, 460)]:    # clouds
        for k in range(7):
            ox = cx + (k - 3) * cw / 7; oy = cy + math.sin(k * 1.7) * 16
            d.ellipse([S(ox - 90), S(oy - 34), S(ox + 90), S(oy + 34)], fill=(10, 18, 32, 235))
    # searchlight soft cones
    beams = Image.new("RGBA", img.size, (0, 0, 0, 0)); bd = ImageDraw.Draw(beams)
    sway = math.sin(t * 0.5) * 30
    for tip, top in [((585, 880), (430 + sway, 300)), ((600, 880), (760 - sway, 330))]:
        bd.polygon(P([tip, (top[0] - 55, top[1]), (top[0] + 55, top[1])]), fill=(200, 225, 245, 46))
    img.alpha_composite(beams.filter(ImageFilter.GaussianBlur(S(18))))
    d = ImageDraw.Draw(img, "RGBA")
    skyline(d, 1180, (13, 26, 42, 255), 7, 380, 760, 120)     # far
    skyline(d, 1260, (9, 18, 32, 255), 13, 300, 620, 150)     # mid
    # framing buildings (perspective slabs at edges)
    for pts, col in [([(0, 0), (215, 90), (215, 1420), (0, 1500)], (7, 13, 24)),
                     ([(1080, 0), (880, 110), (880, 1400), (1080, 1480)], (7, 13, 24))]:
        grad_shape(img, pts, mix(col, (40, 70, 95), 0.35), col)
    d = ImageDraw.Draw(img, "RGBA")
    r = random.Random(31)
    for side in (0, 1):  # edge building windows in perspective rows
        for row in range(16):
            y = 150 + row * 78
            for col_i in range(3):
                if r.random() < 0.45:
                    x = 26 + col_i * 58 if side == 0 else 902 + col_i * 58
                    warm = r.choice([(255, 186, 105), (255, 216, 155), (160, 215, 255)])
                    d.rectangle([S(x), S(y), S(x + 24), S(y + 34)], fill=warm + (150,))
                    d.line([S(x + 12), S(y), S(x + 12), S(y + 34)],
                           fill=(10, 18, 30, 170), width=int(S(2)))
                    d.rectangle([S(x - 3), S(y + 34), S(x + 27), S(y + 40)],
                                fill=(16, 28, 44, 255))  # sill
    # brick courses + awnings + pipes on framing buildings
    for side in (0, 1):
        bx0 = 0 if side == 0 else 880
        for y in range(120, 1400, 46):
            d.line([S(bx0 + 6), S(y), S(bx0 + 200), S(y + (10 if side == 0 else -10))],
                   fill=(90, 130, 160, 26), width=int(S(2)))
        for ay in (760, 1180):
            ax0 = 18 if side == 0 else 896
            d.polygon(P([(ax0, ay), (ax0 + 168, ay - 14), (ax0 + 150, ay + 34),
                         (ax0 + 12, ay + 44)]), fill=(64, 22, 34, 255) if side == 0
                      else (18, 52, 66, 255))
            for k in range(6):
                sx2 = ax0 + 14 + k * 26
                d.line([S(sx2), S(ay - 2), S(sx2 - 4), S(ay + 40)],
                       fill=(235, 220, 200, 42), width=int(S(3)))
        pipe_x = 196 if side == 0 else 892
        d.line([S(pipe_x), S(140), S(pipe_x), S(1400)], fill=(8, 13, 22, 255),
               width=int(S(9)))
        d.line([S(pipe_x - 3), S(140), S(pipe_x - 3), S(1400)],
               fill=(130, 180, 210, 80), width=int(S(2)))
    if dynamic:
        draw_dynamic(img, t)
    # street
    grad_shape(img, [(0, 1400), (1080, 1360), (1080, 1920), (0, 1920)], (14, 26, 40), (4, 8, 15))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [(0, 1400), (1080, 1360)], (110, 170, 200, 90), 3)
    signs = []
    signs.append(neon_sign(img, 58, 330, "HOTEL", (255, 45, 120), 44,
                           0.55 if (t * 7) % 5 < 0.12 else 1.0))
    signs.append(neon_sign(img, 934, 470, "BAR", (60, 210, 255), 44))
    signs.append(neon_sign(img, 930, 1040, "JAZZ", (255, 180, 60), 40))
    # lamp
    lamp_glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); lg = ImageDraw.Draw(lamp_glow)
    lg.ellipse([S(150), S(880), S(390), S(1120)], fill=(255, 180, 90, 110))
    img.alpha_composite(lamp_glow.filter(ImageFilter.GaussianBlur(S(45))))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [(270, 1005), (270, 1450)], (5, 8, 14, 255), 10)
    d.polygon(P([(238, 1005), (302, 1005), (288, 945), (252, 945)]), fill=(255, 205, 130, 255))
    d.polygon(P([(232, 948), (308, 948), (270, 912)]), fill=(10, 16, 26, 255))
    signs.append((270, 1450, (255, 185, 95)))
    # wet reflections: vertical wobbly streaks under each light
    refl = Image.new("RGBA", img.size, (0, 0, 0, 0)); rd = ImageDraw.Draw(refl)
    rr = random.Random(5)
    for sx, sy, col in signs:
        for k in range(64):
            if rr.random() < 0.38:
                continue
            y = 1412 + k * 8 + rr.uniform(-2, 2)
            wdt = rr.uniform(12, 58) * (1 - k / 95)
            x = sx + math.sin(k * 0.75 + t * 3) * 12 + rr.uniform(-14, 14)
            rd.line([S(x - wdt/2), S(y), S(x + wdt/2), S(y)],
                    fill=col + (int(150 * (1 - k / 72)),), width=int(S(3.2)))
    img.alpha_composite(refl.filter(ImageFilter.GaussianBlur(S(6))))
    return img

def rain_layer(img, t, n=260, seed=9):
    d = ImageDraw.Draw(img, "RGBA"); r = random.Random(seed)
    for i in range(n):
        x = r.uniform(-60, W + 60); y = (r.uniform(0, H) + t * r.uniform(700, 1050)) % H
        ln = r.uniform(18, 42)
        d.line([S(x), S(y), S(x - ln * 0.22), S(y + ln)],
               fill=(185, 220, 240, r.randint(50, 130)), width=int(S(1.6)))
    for i in range(46):  # splashes / ripples
        x = r.uniform(20, W - 20); y = r.uniform(1420, 1900)
        ph = (t * 1.6 + r.random()) % 1
        rw = 8 + ph * 34
        d.ellipse([S(x - rw), S(y - rw * 0.24), S(x + rw), S(y + rw * 0.24)],
                  outline=(170, 215, 240, int(120 * (1 - ph))), width=int(S(2)))

# ---------------------------------------------------------------- character
SKIN, SKIN_SH = (216, 164, 124), (158, 108, 76)
COAT_T, COAT_B = (38, 56, 78), (9, 15, 26)
SCARF_T, SCARF_B = (225, 45, 55), (120, 16, 28)

def hand(d, wrist, ang, scale=1.0, grip=0.0, skin=SKIN):
    """Articulated hand: palm wedge, thenar mound, 4 fingers x 3 segments
    with knuckles and nails, opposed thumb with 2 segments.
    ang = finger pointing direction rad. grip 0 open .. 1 tight curl."""
    ca, sa = math.cos(ang), math.sin(ang)
    def tr(lx, ly):
        return (wrist[0] + (lx * ca - ly * sa) * scale,
                wrist[1] + (lx * sa + ly * ca) * scale)
    shadow = mix(skin, SKIN_SH, 0.45)
    # palm with knuckle ridge
    palm = [tr(-8, -17), tr(20, -21), tr(40, -16), tr(46, -2), tr(42, 14),
            tr(18, 21), tr(-5, 16), tr(-11, 1)]
    d.polygon(P(palm), fill=skin + (255,))
    # thenar (thumb mound) shading
    mound = [tr(-4, 6), tr(20, 2), tr(34, 16), tr(18, 27), tr(-2, 22)]
    d.polygon(P(mound), fill=mix(skin, SKIN_SH, 0.22) + (255,))
    # palm creases
    stroke(d, [tr(2, -14), tr(30, -6), tr(46, -12)], shadow + (80,), 2.4 * scale)
    stroke(d, [tr(4, 8), tr(28, 14)], shadow + (70,), 2.4 * scale)
    # fingers: index..pinky, each 3 phalanges curling progressively
    lens = [(27, 19, 14), (30, 21, 15), (28, 20, 14), (21, 15, 11)]
    spreads = [-17, -6, 5, 15]
    for i, segs in enumerate(lens):
        y0 = spreads[i]
        # slight fan when open, closes together when gripping
        fan = (i - 1.5) * (1 - grip) * 0.09
        a = fan
        p = tr(42, y0)
        widths = [11, 9.5, 7.8]
        for j, ln in enumerate(segs):
            curl_j = grip * (0.30 + j * 0.38) + 0.04
            a2 = a + curl_j
            q = (p[0] + math.cos(ang + a2) * ln * scale,
                 p[1] + math.sin(ang + a2) * ln * scale)
            col = skin if j < 2 else mix(skin, SKIN_SH, 0.15)
            capsule(d, p, q, widths[j] * scale, widths[j] * 0.86 * scale, col + (255,))
            # knuckle crease
            kx = p[0] + math.cos(ang + a2 + math.pi / 2) * 5 * scale
            ky = p[1] + math.sin(ang + a2 + math.pi / 2) * 5 * scale
            stroke(d, [(kx, ky), (p[0] - math.cos(ang + a2 + math.pi / 2) * 5 * scale,
                                  p[1] - math.sin(ang + a2 + math.pi / 2) * 5 * scale)],
                   shadow + (170,), 2.6 * scale)
            p = q
            a = a2
        # fingernail at tip
        nx = p[0] - math.cos(ang + a) * 6 * scale
        ny = p[1] - math.sin(ang + a) * 6 * scale
        d.ellipse([S(nx - 5 * scale), S(ny - 4 * scale),
                   S(nx + 5 * scale), S(ny + 4 * scale)],
                  fill=mix(skin, (255, 235, 220), 0.55) + (255,))
    # thumb: 2 segments opposing fingers, presses across when gripping
    t0 = tr(14, 24)
    ta = 0.85 - grip * 0.75
    t1 = (t0[0] + math.cos(ang + ta) * 34 * scale,
          t0[1] + math.sin(ang + ta) * 34 * scale)
    ta2 = ta - 0.35 - grip * 0.55
    t2 = (t1[0] + math.cos(ang + ta2) * 27 * scale,
          t1[1] + math.sin(ang + ta2) * 27 * scale)
    capsule(d, t0, t1, 11 * scale, 9 * scale, mix(skin, SKIN_SH, 0.12) + (255,))
    capsule(d, t1, t2, 9 * scale, 7 * scale, skin + (255,))
    d.ellipse([S(t2[0] - 6 * scale), S(t2[1] - 5 * scale),
               S(t2[0] + 6 * scale), S(t2[1] + 5 * scale)],
              fill=mix(skin, (255, 235, 220), 0.5) + (255,))
    # rim light on knuckle ridge
    stroke(d, [tr(48, -20), tr(54, -2), tr(50, 16)], (255, 205, 150, 190), 3.5 * scale)
    return tr(52, 0)

def shoe(d, ankle, pitch, col=(24, 18, 16)):
    """Heel block + arch + toe box. pitch rad, toe direction +x rotated."""
    ca, sa = math.cos(pitch), math.sin(pitch)
    def tr(lx, ly):
        return (ankle[0] + lx * ca - ly * sa, ankle[1] + lx * sa + ly * ca)
    pts = [tr(-26, -34), tr(6, -40), tr(34, -26), tr(78, -14), tr(96, -2),
           tr(94, 8), tr(40, 10), tr(6, 2), tr(-14, 10), tr(-28, 10), tr(-30, -8)]
    d.polygon(P(pts), fill=col + (255,))
    stroke(d, [tr(-28, 10), tr(94, 8)], (210, 170, 120, 200), 4)
    stroke(d, [tr(30, -24), tr(76, -13)], (255, 190, 120, 130), 4)

def detective(img, cx, ground, phase, t, scale=1.0, envelope=True, head_turn=0.0):
    """Profile walking right. phase 0..1 gait. head_turn 0 profile..1 three-quarter.
    Returns hand pos."""
    u = scale
    bob = -abs(math.sin(phase * math.pi * 2)) * 17 * u
    hip = (cx, ground - 560 * u + bob)
    sho = (cx + 26 * u, ground - 920 * u + bob)          # shoulder, lean fwd
    head_c = (cx + 56 * u, ground - 1045 * u + bob * 0.7)
    d = ImageDraw.Draw(img, "RGBA")
    # shadow
    d.ellipse([S(cx - 230*u), S(ground - 14*u), S(cx + 255*u), S(ground + 26*u)],
              fill=(0, 0, 0, 165))
    # broken wet reflection of coat/scarf: short horizontal streaks below feet
    rr = random.Random(77)
    for k in range(42):
        y = ground + 18*u + k * 4.6*u
        if rr.random() < 0.35:
            continue
        col = (200, 40, 52) if k % 5 == 0 else (70, 110, 145) if k % 3 else (255, 185, 105)
        x = cx + math.sin(k * 0.8 + t * 4) * 26*u + rr.uniform(-70, 70) * u
        wdt = rr.uniform(26, 110) * u * (1 - k / 70)
        stroke(d, [(x - wdt/2, y), (x + wdt/2, y)], col + (int(95 * (1 - k/48)),), 3.2*u)
    legs = []
    for side in (0, 1):  # 0 far, 1 near
        ph = phase + side * 0.5
        swing = math.sin(ph * math.pi * 2)
        lift = max(0.0, math.cos(ph * math.pi * 2)) ** 1.5
        fx = cx + swing * 272 * u + (18 if side else -14) * u
        fy = ground - lift * 92 * u
        knee = ((hip[0] + fx) / 2 + (52 + lift * 58) * u, (hip[1] + fy) / 2 - 6 * u)
        legs.append((knee, (fx, fy), swing, lift))
    # far arm (behind coat), swings opposite near leg
    arm_ph = math.sin((phase + 0.5) * math.pi * 2)
    far_elb = (sho[0] - 30*u + arm_ph * 40*u, sho[1] + 215*u)
    far_wri = (far_elb[0] + arm_ph * 95*u, far_elb[1] + 205*u)
    capsule(d, (sho[0] - 26*u, sho[1] + 30*u), far_elb, 74*u, 58*u, mix(COAT_B, (0,0,0), 0.3) + (255,))
    capsule(d, far_elb, far_wri, 56*u, 42*u, mix(COAT_B, (0,0,0), 0.3) + (255,))
    hand(d, far_wri, math.pi/2 + arm_ph * 0.35, 0.92*u, grip=0.25, skin=SKIN_SH)
    # far leg
    knee, foot, swing, lift = legs[0]
    capsule(d, hip, knee, 104*u, 76*u, (20, 30, 46, 255))
    capsule(d, knee, (foot[0], foot[1] - 30*u), 72*u, 50*u, (20, 30, 46, 255))
    shoe(d, (foot[0], foot[1] - 12*u), -swing * 0.28 + lift * 0.35, (14, 12, 12))
    # coat body: flowing silhouette, hem waves with phase lag
    hem_wave = math.sin(phase * math.pi * 2 - 1.1) * 26 * u
    coat = chain(
        bez((sho[0] - 92*u, sho[1] + 18*u), (sho[0] - 104*u, sho[1] + 250*u),
            (cx - 128*u, ground - 470*u), (cx - 188*u + hem_wave, ground - 285*u)),
        bez((cx - 188*u + hem_wave, ground - 285*u), (cx - 92*u, ground - 250*u),
            (cx + 42*u, ground - 205*u), (cx + 128*u, ground - 330*u)),
        bez((cx + 128*u, ground - 330*u), (cx + 138*u, ground - 540*u),
            (sho[0] + 92*u, sho[1] + 230*u), (sho[0] + 72*u, sho[1] + 2*u)),
        bez((sho[0] + 72*u, sho[1] + 2*u), (sho[0] + 18*u, sho[1] - 34*u),
            (sho[0] - 52*u, sho[1] - 28*u), (sho[0] - 92*u, sho[1] + 18*u)))
    brush_shape(img, coat, COAT_T, COAT_B, seed=41, density=260, angle=1.25)
    d = ImageDraw.Draw(img, "RGBA")
    # cloth folds: long tapered curves following gravity + hem lag, no wedges
    for fx_top, fx_hem, dark, wd in [(-66,-158,True,13),(-38,-104,False,7),
                                      (-8,-48,True,10),(24,8,False,6),(50,58,True,8)]:
        pts = chain(bez((sho[0]+fx_top*u, sho[1]+86*u),
                        (cx+(fx_top-18)*u, ground-590*u),
                        (cx+(fx_hem+22)*u, ground-410*u),
                        (cx+fx_hem*u+hem_wave*0.75, ground-292*u)))
        for k in range(len(pts)-1):
            f=k/(len(pts)-1)
            stroke(d,[pts[k],pts[k+1]],
                   (5,9,16,150) if dark else (92,128,158,105),
                   wd*u*(0.35+0.65*math.sin(f*math.pi)))
    # hem lining glimpse (deep red) along bottom edge
    lining = chain(bez((cx - 228 * u + hem_wave, ground - 302 * u),
                       (cx - 110 * u, ground - 258 * u),
                       (cx + 60 * u, ground - 192 * u), (cx + 146 * u, ground - 318 * u)),
                   bez((cx + 146 * u, ground - 318 * u), (cx + 60 * u, ground - 228 * u),
                       (cx - 110 * u, ground - 292 * u),
                       (cx - 214 * u + hem_wave, ground - 330 * u)))
    grad_shape(img, lining, (120, 24, 36), (62, 10, 20), alpha=200)
    d = ImageDraw.Draw(img, "RGBA")
    # coat shadow plane + folds + front opening + belt
    fold = chain(bez((sho[0] - 40*u, sho[1] + 60*u), (cx - 90*u, ground - 560*u),
                     (cx - 150*u, ground - 360*u), (cx - 185*u + hem_wave, ground - 300*u)))
    stroke(d, fold, (6, 10, 18, 170), 9*u)
    fold2 = chain(bez((sho[0] + 30*u, sho[1] + 120*u), (cx + 10*u, ground - 540*u),
                      (cx - 30*u, ground - 340*u), (cx - 55*u + hem_wave * 0.6, ground - 285*u)))
    stroke(d, fold2, (70, 100, 130, 110), 6*u)
    opening = chain(bez((sho[0] + 84*u, sho[1] + 10*u), (cx + 150*u, ground - 520*u),
                        (cx + 152*u, ground - 360*u), (cx + 150*u, ground - 320*u)))
    stroke(d, opening, (255, 185, 105, 235), 6*u)                     # amber rim front
    back = chain(bez((sho[0] - 118*u, sho[1] + 6*u), (sho[0] - 150*u, sho[1] + 260*u),
                     (cx - 185*u, ground - 430*u), (cx - 235*u + hem_wave, ground - 300*u)))
    stroke(d, back, (90, 215, 255, 200), 6*u)                          # cyan rim back
    belt_y = ground - 585*u + bob
    d.polygon(P([(cx - 148*u, belt_y), (cx + 152*u, belt_y - 6*u),
                 (cx + 150*u, belt_y + 34*u), (cx - 146*u, belt_y + 40*u)]), fill=(8, 11, 18, 255))
    d.rectangle([S(cx + 96*u), S(belt_y - 2*u), S(cx + 140*u), S(belt_y + 32*u)],
                outline=(215, 175, 110, 255), width=int(S(5*u)))
    panel = chain(bez((sho[0] + 84*u, sho[1] + 10*u), (cx + 150*u, ground - 520*u),
                      (cx + 152*u, ground - 360*u), (cx + 150*u, ground - 320*u)),
                  bez((cx + 150*u, ground - 320*u), (cx + 60*u, ground - 210*u),
                      (cx + 44*u, ground - 520*u), (sho[0] + 6*u, sho[1] + 90*u)))
    grad_shape(img, panel, (52, 74, 100), (20, 32, 50))
    d = ImageDraw.Draw(img, "RGBA")
    for by in (300, 420, 540):
        d.ellipse([S(cx + 118*u), S(ground - by*u), S(cx + 134*u), S(ground - by*u + 16*u)],
                  fill=(215, 175, 110, 255))
    d.polygon(P([(cx + 52*u, ground - 430*u), (cx + 146*u, ground - 436*u),
                 (cx + 140*u, ground - 392*u), (cx + 58*u, ground - 386*u)]), fill=(16, 26, 42, 255))
    stroke(d, [(cx + 58*u, ground - 386*u), (cx + 140*u, ground - 392*u)], (255, 190, 115, 160), 4*u)
    # collar
    collar = [(sho[0] - 92*u, sho[1] + 44*u), (sho[0] - 30*u, sho[1] - 58*u),
              (sho[0] + 62*u, sho[1] - 34*u), (sho[0] + 88*u, sho[1] + 52*u),
              (sho[0] + 10*u, sho[1] + 26*u), (sho[0] - 50*u, sho[1] + 66*u)]
    grad_shape(img, collar, mix(COAT_T, (90, 120, 150), 0.4), COAT_B)
    d = ImageDraw.Draw(img, "RGBA")
    # near leg over coat hem
    knee, foot, swing, lift = legs[1]
    capsule(d, (hip[0] + 14*u, hip[1] + 30*u), knee, 122*u, 88*u, (36, 52, 74, 255))
    capsule(d, knee, (foot[0], foot[1] - 30*u), 84*u, 56*u, (36, 52, 74, 255))
    stroke(d, [(knee[0] + 26*u, knee[1]), (foot[0] + 16*u, foot[1] - 44*u)],
           (255, 190, 120, 110), 5*u)
    shoe(d, (foot[0], foot[1] - 12*u), -swing * 0.3 + lift * 0.4)
    # scarf: flowing ribbon behind, wave lag
    neck = (head_c[0] - 34*u, head_c[1] + 98*u)
    # verlet-style chain: each point lags the one before, wind + gravity sag
    pts_top, pts_bot, centres = [], [], []
    px, py = neck[0] - 20*u, neck[1] + 6*u
    vx, vy = -34*u, 2*u
    for i in range(15):
        f = i / 14
        centres.append((px, py))
        wdt = (52 - f * 30) * u
        pts_top.append((px, py - wdt/2)); pts_bot.append((px, py + wdt/2))
        wind = math.sin(t*5.2 - i*0.85) * 11*u + math.sin(phase*math.pi*2 - i*0.6)*8*u
        vx = vx*0.88 - 5*u
        vy = vy*0.70 + (13*f*f - 2.0)*u
        px += vx; py += vy + wind*0.55
    brush_shape(img, pts_top + pts_bot[::-1], SCARF_T, SCARF_B, seed=7,
                density=150, angle=0.05)
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, pts_top, (255, 135, 120, 210), 4.5*u)
    for i in range(2, 14, 2):  # fold creases across ribbon
        stroke(d, [pts_top[i], centres[i], pts_bot[i]], (105,12,24,150), 3.5*u)
    for k in range(6):
        fx, fy = pts_top[-1][0], pts_top[-1][1] + k * 7 * u
        stroke(d, [(fx, fy), (fx - 30*u, fy + 10*u + k*2*u)], SCARF_B + (255,), 4*u)
    # neck + face profile
    capsule(d, (head_c[0] - 18*u, head_c[1] + 52*u), (sho[0] + 6*u, sho[1] + 6*u),
            62*u, 74*u, SKIN_SH + (255,))
    hx, hy = head_c
    # sculpted profile: forehead slope, brow dip, nose, lips, chin, jaw taper
    face = chain(
        bez((hx - 54*u, hy - 86*u), (hx - 8*u, hy - 104*u), (hx + 34*u, hy - 92*u), (hx + 46*u, hy - 58*u)),
        bez((hx + 46*u, hy - 58*u), (hx + 50*u, hy - 42*u), (hx + 44*u, hy - 34*u), (hx + 48*u, hy - 22*u)),
        bez((hx + 48*u, hy - 22*u), (hx + 62*u, hy - 2*u), (hx + 70*u, hy + 12*u), (hx + 58*u, hy + 24*u)),
        bez((hx + 58*u, hy + 24*u), (hx + 50*u, hy + 30*u), (hx + 52*u, hy + 36*u), (hx + 58*u, hy + 42*u)),
        bez((hx + 58*u, hy + 42*u), (hx + 52*u, hy + 48*u), (hx + 56*u, hy + 54*u), (hx + 54*u, hy + 62*u)),
        bez((hx + 54*u, hy + 62*u), (hx + 58*u, hy + 76*u), (hx + 44*u, hy + 90*u), (hx + 18*u, hy + 94*u)),
        bez((hx + 18*u, hy + 94*u), (hx - 16*u, hy + 96*u), (hx - 42*u, hy + 78*u), (hx - 50*u, hy + 38*u)),
        bez((hx - 50*u, hy + 38*u), (hx - 58*u, hy - 6*u), (hx - 60*u, hy - 48*u), (hx - 54*u, hy - 86*u)))
    brush_shape(img, face, mix(SKIN, (255, 224, 196), 0.42), mix(SKIN_SH,(90,52,34),0.35),
                seed=3, density=22, angle=0.65)
    d = ImageDraw.Draw(img, "RGBA")
    # cheek plane + jaw shadow (graphic shadow shape, Arcane-style)
    cheek = chain(bez((hx - 34*u, hy + 6*u), (hx + 6*u, hy - 6*u),
                      (hx + 34*u, hy + 22*u), (hx + 22*u, hy + 62*u)),
                  bez((hx + 22*u, hy + 62*u), (hx - 8*u, hy + 82*u),
                      (hx - 38*u, hy + 62*u), (hx - 34*u, hy + 6*u)))
    grad_shape(img, cheek, mix(SKIN_SH,(255,190,140),0.18), SKIN_SH, alpha=52)
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [(hx - 30*u, hy + 58*u), (hx - 8*u, hy + 86*u), (hx + 30*u, hy + 90*u), (hx + 50*u, hy + 72*u)],
           (105, 64, 42, 170), 4.5*u)
    # brim shadow band across forehead
    grad_shape(img, [(hx-52*u,hy-58*u),(hx+52*u,hy-52*u),(hx+48*u,hy-30*u),(hx-50*u,hy-34*u)],
               (70,44,32),(70,44,32), alpha=85)
    d = ImageDraw.Draw(img, "RGBA")
    # ear: smaller, in brow-nose band, inner helix
    d.ellipse([S(hx - 28*u), S(hy - 6*u), S(hx - 12*u), S(hy + 24*u)], fill=mix(SKIN,SKIN_SH,0.35) + (255,))
    d.arc([S(hx - 24*u), S(hy - 1*u), S(hx - 15*u), S(hy + 18*u)], 290, 130,
          fill=(105, 66, 44, 255), width=int(S(3*u)))
    # eye: almond, heavy upper lid, iris looking forward
    eye = (hx + 30*u, hy - 12*u)
    d.polygon(P([(eye[0] - 17*u, eye[1] + 1*u), (eye[0] - 4*u, eye[1] - 7*u),
                 (eye[0] + 16*u, eye[1] - 3*u), (eye[0] + 6*u, eye[1] + 5*u),
                 (eye[0] - 8*u, eye[1] + 5*u)]), fill=(248, 240, 230, 255))
    d.ellipse([S(eye[0] + 2*u), S(eye[1] - 6*u), S(eye[0] + 14*u), S(eye[1] + 5*u)],
              fill=(74, 44, 26, 255))
    d.ellipse([S(eye[0] + 6*u), S(eye[1] - 3*u), S(eye[0] + 11*u), S(eye[1] + 2*u)],
              fill=(14, 10, 8, 255))
    d.ellipse([S(eye[0] + 9*u), S(eye[1] - 5*u), S(eye[0] + 13*u), S(eye[1] - 1*u)],
              fill=(255, 255, 255, 255))
    stroke(d, chain(bez((eye[0]-18*u, eye[1]+1*u),(eye[0]-4*u, eye[1]-8*u),
                        (eye[0]+10*u, eye[1]-7*u),(eye[0]+17*u, eye[1]-2*u))),
           (34, 24, 20, 255), 4.5*u)
    stroke(d, [(eye[0]-14*u, eye[1]+7*u),(eye[0]+8*u, eye[1]+7*u)], (130,84,58,160), 2.6*u)
    # brow: tapered, angled down toward nose (determined)
    brow = [(hx+8*u,hy-30*u),(hx+34*u,hy-34*u),(hx+52*u,hy-27*u),(hx+50*u,hy-21*u),(hx+20*u,hy-23*u)]
    d.polygon(P(brow), fill=(34,24,20,255))
    # nose shadow + nostril, lips two shapes
    stroke(d, [(hx+50*u,hy+22*u),(hx+58*u,hy+24*u)], (110,68,46,220), 3.5*u)
    d.polygon(P([(hx+46*u,hy+44*u),(hx+59*u,hy+45*u),(hx+57*u,hy+51*u),(hx+48*u,hy+51*u)]),
              fill=(158,92,72,255))
    d.polygon(P([(hx+47*u,hy+53*u),(hx+57*u,hy+53*u),(hx+54*u,hy+61*u),(hx+48*u,hy+60*u)]),
              fill=(178,112,86,255))
    stroke(d, [(hx+46*u,hy+52*u),(hx+58*u,hy+52*u)], (96,52,40,255), 3*u)
    if head_turn > 0.03:
        # three-quarter turn: far eye/brow emerge, nose bridge, cheek plane
        ht = head_turn
        cheek = chain(bez((hx - 6*u, hy - 60*u), (hx + 30*u, hy - 40*u),
                          (hx + 34*u, hy + 30*u), (hx + 6*u, hy + 84*u)),
                      bez((hx + 6*u, hy + 84*u), (hx - 26*u, hy + 60*u),
                          (hx - 30*u, hy - 20*u), (hx - 6*u, hy - 60*u)))
        grad_shape(img, cheek, mix(SKIN, (255, 214, 180), 0.22), SKIN_SH,
                   alpha=int(150 * ht))
        d = ImageDraw.Draw(img, "RGBA")
        eye2 = (hx + lerp(20, -16, ht) * u, hy - 15 * u)
        ew = lerp(3, 13, ht) * u
        d.polygon(P([(eye2[0] - ew, eye2[1]), (eye2[0], eye2[1] - 8 * u),
                     (eye2[0] + ew, eye2[1] - 1 * u), (eye2[0], eye2[1] + 6 * u)]),
                  fill=(250, 244, 235, int(255 * ht)))
        d.ellipse([S(eye2[0] - 4*u), S(eye2[1] - 5*u), S(eye2[0] + 6*u), S(eye2[1] + 5*u)],
                  fill=(52, 34, 24, int(255 * ht)))
        d.ellipse([S(eye2[0] - 1*u), S(eye2[1] - 2*u), S(eye2[0] + 4*u), S(eye2[1] + 2*u)],
                  fill=(16, 12, 10, int(255 * ht)))
        stroke(d, [(eye2[0] - ew - 2*u, hy - 29*u), (eye2[0] + ew + 4*u, hy - 29*u)],
               (38, 26, 20, int(255 * ht)), 8 * u)
        stroke(d, [(eye2[0] - ew, eye2[1]), (eye2[0], eye2[1] - 7*u),
                   (eye2[0] + ew, eye2[1] - 1*u)], (40, 28, 22, int(255 * ht)), 3.5 * u)
        # nose bridge down centre as head turns
        stroke(d, chain(bez((hx + lerp(52, 26, ht)*u, hy - 22*u),
                            (hx + lerp(58, 30, ht)*u, hy + 8*u),
                            (hx + lerp(64, 34, ht)*u, hy + 24*u),
                            (hx + lerp(58, 26, ht)*u, hy + 34*u))),
               (130, 84, 56, int(55 * ht)), 2.4 * u)
        # mouth widens slightly
        stroke(d, [(hx + lerp(54, 14, ht)*u, hy + 52*u), (hx + 64*u, hy + 52*u)],
               (146, 84, 66, int(220 * ht)), 6 * u)
    # hair back + fedora
    d.polygon(P([(hx - 66*u, hy - 80*u), (hx - 30*u, hy - 96*u), (hx - 34*u, hy + 30*u),
                 (hx - 62*u, hy + 44*u)]), fill=(22, 16, 14, 255))
    crown = chain(bez((hx - 58*u, hy - 62*u), (hx - 54*u, hy - 128*u),
                      (hx - 36*u, hy - 152*u), (hx - 4*u, hy - 146*u)),
                  bez((hx - 4*u, hy - 146*u), (hx + 26*u, hy - 154*u),
                      (hx + 50*u, hy - 126*u), (hx + 54*u, hy - 62*u)))
    grad_shape(img, crown + [(hx - 60*u, hy - 62*u)], (58, 70, 90), (12, 16, 26))
    d = ImageDraw.Draw(img, "RGBA")
    # crown pinch crease
    stroke(d, chain(bez((hx-34*u,hy-148*u),(hx-6*u,hy-132*u),(hx+22*u,hy-134*u),(hx+42*u,hy-148*u))),
           (8,12,20,160), 7*u)
    d.polygon(P([(hx - 60*u, hy - 90*u), (hx + 56*u, hy - 90*u),
                 (hx + 56*u, hy - 62*u), (hx - 60*u, hy - 62*u)]), fill=(150, 26, 38, 255))
    brim = chain(bez((hx - 104*u, hy - 58*u), (hx - 44*u, hy - 82*u),
                     (hx + 66*u, hy - 78*u), (hx + 122*u, hy - 30*u)),
                 bez((hx + 122*u, hy - 30*u), (hx + 62*u, hy - 16*u),
                     (hx - 52*u, hy - 24*u), (hx - 104*u, hy - 58*u)))
    grad_shape(img, brim, (44, 54, 72), (10, 14, 22))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, chain(bez((hx - 104*u, hy - 58*u), (hx - 44*u, hy - 82*u),
                        (hx + 66*u, hy - 78*u), (hx + 122*u, hy - 30*u))),
           (255, 190, 115, 220), 5*u)
    # scarf wrap at neck: lower + smaller so jaw reads
    wrap = chain(bez((neck[0] - 52*u, neck[1] + 2*u), (neck[0] + 18*u, neck[1] - 16*u),
                     (neck[0] + 76*u, neck[1] + 2*u), (neck[0] + 70*u, neck[1] + 38*u)),
                 bez((neck[0] + 64*u, neck[1] + 34*u), (neck[0] + 4*u, neck[1] + 58*u),
                     (neck[0] - 54*u, neck[1] + 50*u), (neck[0] - 58*u, neck[1] - 4*u)))
    grad_shape(img, wrap, SCARF_T, SCARF_B)
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, chain(bez((neck[0] - 40*u, neck[1] + 34*u), (neck[0] + 20*u, neck[1] + 52*u),
                        (neck[0] + 70*u, neck[1] + 28*u), (neck[0] + 84*u, neck[1] + 6*u))),
           (255, 130, 115, 180), 5*u)
    # near arm swinging, holding envelope down at side
    swing_a = math.sin(phase * math.pi * 2)
    elb = (sho[0] + 38*u - swing_a * 40*u, sho[1] + 232*u)
    wri = (elb[0] - swing_a * 105*u + 44*u, elb[1] + 205*u)
    capsule(d, (sho[0] + 26*u, sho[1] + 34*u), elb, 64*u, 48*u, (46, 66, 92, 255))
    capsule(d, elb, wri, 46*u, 36*u, (46, 66, 92, 255))
    stroke(d, [(sho[0] + 62*u, sho[1] + 60*u), (elb[0] + 26*u, elb[1])],
           (255, 190, 115, 150), 6*u)
    # shirt cuff band (not a ball): flat tapered band + button
    d.polygon(P([(wri[0] - 24*u, wri[1] - 40*u), (wri[0] + 30*u, wri[1] - 34*u),
                 (wri[0] + 26*u, wri[1] - 4*u), (wri[0] - 26*u, wri[1] - 10*u)]),
              fill=(232, 226, 214, 255))
    d.ellipse([S(wri[0] + 16*u), S(wri[1] - 26*u), S(wri[0] + 26*u), S(wri[1] - 16*u)],
              fill=(120, 90, 60, 255))
    if envelope:
        ex, ey = wri[0] + 10*u, wri[1] + 26*u
        env = [(ex - 72*u, ey), (ex + 78*u, ey - 12*u), (ex + 84*u, ey + 88*u), (ex - 66*u, ey + 100*u)]
        grad_shape(img, env, (240, 226, 196), (196, 172, 138))
        d = ImageDraw.Draw(img, "RGBA")
        stroke(d, [env[0], (ex + 4*u, ey + 52*u), env[1]], (150, 124, 92, 255), 4*u)
        d.ellipse([S(ex - 12*u), S(ey + 40*u), S(ex + 20*u), S(ey + 72*u)], fill=(165, 28, 40, 255))
    stroke(d, [(sho[0] + 68*u, sho[1] + 70*u), (elb[0] + 30*u, elb[1]), (wri[0] + 22*u, wri[1] - 10*u)],
           (10, 16, 26, 220), 5*u)
    # articulated fingers wrap over the envelope front face
    hand(d, (wri[0] - 6*u, wri[1] - 22*u), math.pi/2 - swing_a * 0.3, 0.92*u,
         grip=0.36 if envelope else 0.25)
    return wri

def pocket_scene(img, t, f):
    """Closeup: hand slides envelope into coat pocket. f 0..1."""
    d = ImageDraw.Draw(img, "RGBA")
    brush_shape(img, [(0, 0), (W, 0), (W, H), (0, H)], (24, 40, 60), (6, 10, 18),
                seed=19, density=420, angle=1.2)
    d = ImageDraw.Draw(img, "RGBA")
    # coat folds background
    for i, x in enumerate(range(-100, 1200, 190)):
        pts = chain(bez((x, 0), (x + 90, 620), (x - 60, 1280), (x + 40, 1920)))
        stroke(d, pts, (8, 13, 22, 150) if i % 2 else (64, 92, 120, 90), 16)
    # pocket
    px, py, pw, ph = 300, 1050, 500, 430
    flap_lift = math.sin(min(1, max(0, (f - 0.25) / 0.4)) * math.pi) * 46
    grad_shape(img, [(px, py), (px + pw, py), (px + pw - 36, py + ph), (px + 36, py + ph)],
               (30, 46, 68), (12, 20, 34))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [(px, py), (px + pw, py)], (255, 190, 115, 220), 7)
    # envelope descending into pocket
    ease = f * f * (3 - 2 * f)
    ex = 550; ey = lerp(430, 1010, ease)
    env = [(ex - 230, ey), (ex + 230, ey - 26), (ex + 238, ey + 300), (ex - 222, ey + 326)]
    # clip envelope below pocket mouth by drawing pocket front after
    grad_shape(img, env, (243, 229, 199), (198, 174, 140))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [env[0], (ex, ey + 150), env[1]], (150, 124, 92, 255), 6)
    d.ellipse([S(ex - 34), S(ey + 118), S(ex + 34), S(ey + 186)], fill=(165, 28, 40, 255))
    # pocket front covers inserted part
    front = [(px, py + 6), (px + pw, py + 6), (px + pw - 36, py + ph), (px + 36, py + ph)]
    grad_shape(img, front, (34, 52, 76), (13, 22, 38))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [(px + 26, py + 40), (px + pw - 26, py + 40), (px + pw - 56, py + ph - 30),
               (px + 56, py + ph - 30), (px + 26, py + 40)], (215, 175, 110, 170), 4)
    # flap
    flap = [(px - 16, py - 8 - flap_lift), (px + pw + 16, py - 8 - flap_lift),
            (px + pw - 30, py + 96 - flap_lift), (px + 30, py + 96 - flap_lift)]
    grad_shape(img, flap, (44, 64, 90), (18, 28, 46))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [flap[3], flap[2]], (255, 190, 115, 200), 6)
    # sleeve + hand gripping envelope top, withdraws at end
    withdraw = max(0.0, (f - 0.78) / 0.22)
    hx = ex + 120 + withdraw * 330; hy = ey - 70 - withdraw * 260
    capsule(d, (hx + 330, hy - 430), (hx + 60, hy - 60), 190, 140, (30, 44, 64, 255))
    # flat shirt cuff band along sleeve direction
    d.polygon(P([(hx + 96, hy - 118), (hx + 150, hy - 66), (hx + 84, hy - 6),
                 (hx + 26, hy - 52)]), fill=(235, 230, 220, 255))
    hand(d, (hx - 16, hy - 10), math.pi / 2 + 0.18, 2.05, grip=0.58 - withdraw * 0.35)
    # belt hint top
    d.rectangle([0, S(120), S(W), S(215)], fill=(8, 11, 18, 255))
    d.rectangle([S(760), S(132), S(880), S(203)], outline=(215, 175, 110, 255), width=int(S(7)))

def finish(img, t=0.0):
    # halftone shadow dots
    ht = Image.new("RGBA", img.size, (0, 0, 0, 0)); hd = ImageDraw.Draw(ht)
    for y in range(0, H, 26):
        for x in range((y // 26 % 2) * 13, W, 26):
            if y > 1250 or x < 130 or x > 950:
                hd.ellipse([S(x), S(y), S(x + 5), S(y + 5)], fill=(0, 0, 0, 46))
    img.alpha_composite(ht)
    # grain
    noise = Image.effect_noise((S(W) // 2, S(H) // 2), 26).convert("L").resize(img.size)
    img.paste(Image.merge("RGBA", (noise, noise, noise, Image.new("L", img.size, 14))),
              (0, 0), Image.new("L", img.size, 14))
    # vignette
    vig = Image.new("L", img.size, 0); vd = ImageDraw.Draw(vig)
    vd.ellipse([S(-260), S(-240), S(W + 260), S(H + 240)], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(S(180)))
    black = Image.new("RGBA", img.size, (0, 0, 0, 255))
    img.paste(black, (0, 0), vig.point(lambda v: int((255 - v) * 0.55)))
    return img.convert("RGB").resize((W, H), Image.LANCZOS)

def hero(t=1.4, phase=0.10, head_turn=0.22):
    img = background(t)
    detective(img, 540, 1715, phase, t, scale=1.06, head_turn=head_turn)
    rain_layer(img, t)
    return finish(img, t)

def pocket_still(f=0.55):
    img = Image.new("RGBA", (S(W), S(H)), (10, 18, 30, 255))
    pocket_scene(img, 0, f)
    rain_layer(img, 0.4, n=40)
    return finish(img)

def render_video():
    fps, dur = 30, 12.5
    bg = background(0.6, dynamic=False)  # static city; train/cars drawn per frame
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "17", "-preset", "medium", "-movflags", "+faststart",
         f"{OUT}/detective-rig-test-v5.mp4"],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for i in range(int(fps * dur)):
        t = i / fps
        if t < 8.0:  # head turn, then walk; train/cars move every frame
            img = bg.copy()
            draw_dynamic(img, t)
            if t < 2.0:  # standing, head turns profile -> three-quarter -> profile
                ht = math.sin(min(1.0, t / 2.0) * math.pi) ** 1.2
                detective(img, 540, 1715, 0.03, t, scale=1.06, head_turn=ht)
            else:
                phase = ((t - 2.0) / 1.05) % 1.0
                detective(img, 540, 1715, phase, t, scale=1.06,
                          head_turn=0.18 + 0.12 * math.sin(t * 1.4))
            rain_layer(img, t)
            if int(t * 2) % 7 == 0 and (t * 30) % 3 < 1:  # glitch slice
                arr = img.crop((0, S(700), S(W), S(760)))
                img.paste(arr, (S(14), S(700)))
            frame = finish(img, t)
        else:  # envelope into pocket
            f = min(1.0, (t - 8.0) / 4.2)
            img = Image.new("RGBA", (S(W), S(H)), (10, 18, 30, 255))
            pocket_scene(img, t, f)
            rain_layer(img, t, n=90)
            frame = finish(img, t)
        proc.stdin.write(frame.tobytes())
        if i % 60 == 0:
            print(f"frame {i}", flush=True)
    proc.stdin.close(); proc.wait()
    print("video done")

def sheet():
    hero_img = hero()
    cells = []
    for ph, ht in ((0.03, 0.0), (0.28, 0.35), (0.53, 0.7), (0.78, 1.0)):
        img = background(0.6 + ph * 3)
        detective(img, 540, 1715, ph, 0.6 + ph * 3, scale=1.06, head_turn=ht)
        rain_layer(img, 0.6)
        cells.append(finish(img).resize((360, 640)))
    face = hero_img.crop((300, 360, 900, 960)).resize((600, 600))
    hand_c = hero_img.crop((360, 1020, 900, 1560)).resize((600, 600))
    pockets = [pocket_still(f).resize((360, 640)) for f in (0.15, 0.55, 0.95)]
    sh = Image.new("RGB", (1440, 2560), (8, 12, 20))
    sh.paste(hero_img.resize((720, 1280)), (0, 0))
    sh.paste(face, (720, 0)); sh.paste(hand_c, (720, 620))
    for i, c in enumerate(cells):
        sh.paste(c, (i * 360, 1280))
    for i, c in enumerate(pockets):
        sh.paste(c, (i * 360, 1920))
    sh.save(f"{OUT}/detective-character-sheet-v5.png")
    print("sheet done")

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "hero"
    if mode == "hero":
        hero().save(f"{OUT}/detective-hero-v5.png"); print("hero done")
    elif mode == "pocket":
        pocket_still(float(sys.argv[2]) if len(sys.argv) > 2 else 0.55).save("/tmp/pocket.png"); print("pocket done")
    elif mode == "video":
        render_video()
    elif mode == "sheet":
        sheet()
