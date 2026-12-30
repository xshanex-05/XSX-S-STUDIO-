#!/usr/bin/env python3
"""XSX Studio detective - final code animation engine.
Silhouette-first profile detective, painterly noir city, envelope hand acting.
All shapes are code: bezier paths, gradient planes, glow, grain, halftone.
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
        if r.random() < 0.5:  # spire
            cx = x + bw / 2
            d.polygon(P([(cx - bw*0.28, top), (cx, top - r.uniform(60, 150)), (cx + bw*0.28, top)]), fill=color)
            d.line([S(cx), S(top - 140), S(cx), S(top - 190)], fill=color, width=int(S(3)))
        # window grid
        for wy in range(int(top + 26), int(base_y - 20), 34):
            for wx in range(int(x + 12), int(x + bw - 14), 24):
                if r.random() < 0.34:
                    warm = r.choice([(255, 190, 110), (255, 214, 150), (170, 220, 255)])
                    d.rectangle([S(wx), S(wy), S(wx + 9), S(wy + 13)],
                                fill=warm + (win_alpha,))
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

def background(t=0.0):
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
    # elevated train diagonal
    tx = (t * 260) % 1500 - 420
    train = [(330 + tx * 0.25, 985), (1080, 845), (1080, 925), (330 + tx * 0.25, 1075)]
    grad_shape(img, train, (52, 76, 100), (16, 28, 44))
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(11):
        wx = 390 + i * 64 + tx * 0.25; wy = 974 - i * 12
        if wx < 1060:
            d.rounded_rectangle([S(wx), S(wy), S(wx + 40), S(wy + 28)], radius=S(6),
                                fill=(255, 205, 130, 200))
    stroke(d, [(330 + tx * 0.25, 985), (1080, 845)], (150, 200, 230, 200), 6)
    stroke(d, [(330, 1085), (1080, 935)], (255, 190, 115, 170), 5)
    for px in (430, 700, 950):  # pillars
        d.rectangle([S(px), S(1010 - (px - 430) * 0.18), S(px + 26), S(1400)], fill=(8, 14, 24, 255))
    # flying cars + trails
    for i, (cy, sp, col) in enumerate([(215, 190, (255, 90, 90)), (400, 140, (110, 220, 255))]):
        cx = ((t * sp + i * 620) % 1500) - 220
        for k in range(8):
            a = int(130 * (1 - k / 8))
            stroke(d, [(cx - k * 26, cy + k * 7), (cx - (k + 1) * 26, cy + (k + 1) * 7)],
                   col + (a,), 5 - k * 0.3)
        d.ellipse([S(cx - 26), S(cy - 8), S(cx + 32), S(cy + 9)], fill=(30, 48, 68, 255))
        d.ellipse([S(cx + 18), S(cy - 5), S(cx + 38), S(cy + 5)], fill=col + (255,))
    # street
    grad_shape(img, [(0, 1400), (1080, 1360), (1080, 1920), (0, 1920)], (14, 26, 40), (4, 8, 15))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, [(0, 1400), (1080, 1360)], (110, 170, 200, 90), 3)
    signs = []
    signs.append(neon_sign(img, 52, 300, "HOTEL", (255, 45, 120), 62,
                           0.55 if (t * 7) % 5 < 0.12 else 1.0))
    signs.append(neon_sign(img, 918, 430, "BAR", (60, 210, 255), 62))
    signs.append(neon_sign(img, 905, 1010, "JAZZ", (255, 180, 60), 58))
    signs.append(neon_sign(img, 66, 1010, "NOIR", (175, 110, 255), 54))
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
        for k in range(46):
            y = 1420 + k * 11 + rr.uniform(-3, 3)
            wdt = rr.uniform(20, 92) * (1 - k / 70)
            x = sx + math.sin(k * 0.9 + t * 3) * 9 + rr.uniform(-8, 8)
            rd.line([S(x - wdt/2), S(y), S(x + wdt/2), S(y)],
                    fill=col + (int(210 * (1 - k / 52)),), width=int(S(6)))
    for sx, sy, col in signs:
        rd.ellipse([S(sx - 90), S(1420), S(sx + 90), S(1830)], fill=col + (26,))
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
    """Palm wedge + 4 tapered fingers + opposed thumb. ang = pointing dir rad."""
    ca, sa = math.cos(ang), math.sin(ang)
    def tr(lx, ly):
        return (wrist[0] + (lx * ca - ly * sa) * scale,
                wrist[1] + (lx * sa + ly * ca) * scale)
    palm = [tr(-6, -20), tr(34, -24), tr(46, -6), tr(44, 16), tr(8, 24), tr(-8, 10)]
    d.polygon(P(palm), fill=skin + (255,))
    lens = [52, 60, 56, 42]
    for i, ln in enumerate(lens):
        y0 = -18 + i * 12
        curl = grip * 1.9 + 0.25
        p0 = tr(42, y0)
        p1 = tr(42 + ln * 0.55 * math.cos(curl * 0.4), y0 + ln * 0.55 * math.sin(curl * 0.4) * 0.4)
        p2 = tr(42 + ln * math.cos(curl * 0.55), y0 + ln * math.sin(curl * 0.55) * 0.75)
        capsule(d, p0, p1, 13 * scale, 11 * scale, skin + (255,))
        capsule(d, p1, p2, 11 * scale, 8 * scale, skin + (255,))
    th0, th1 = tr(16, 20), tr(52, 34 - grip * 16)
    capsule(d, th0, th1, 15 * scale, 10 * scale, mix(skin, SKIN_SH, 0.25) + (255,))
    return tr(46, 0)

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

def detective(img, cx, ground, phase, t, scale=1.0, envelope=True):
    """Profile walking right. phase 0..1 gait. Returns hand pos."""
    u = scale
    bob = -abs(math.sin(phase * math.pi * 2)) * 10 * u
    hip = (cx, ground - 560 * u + bob)
    sho = (cx + 26 * u, ground - 920 * u + bob)          # shoulder, lean fwd
    head_c = (cx + 56 * u, ground - 1045 * u + bob * 0.7)
    d = ImageDraw.Draw(img, "RGBA")
    # shadow
    d.ellipse([S(cx - 250*u), S(ground - 16*u), S(cx + 280*u), S(ground + 30*u)],
              fill=(0, 0, 0, 150))
    legs = []
    for side in (0, 1):  # 0 far, 1 near
        ph = phase + side * 0.5
        swing = math.sin(ph * math.pi * 2)
        lift = max(0.0, math.cos(ph * math.pi * 2)) ** 1.5
        fx = cx + swing * 215 * u + (18 if side else -14) * u
        fy = ground - lift * 58 * u
        knee = ((hip[0] + fx) / 2 + (40 + lift * 34) * u, (hip[1] + fy) / 2 - 6 * u)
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
        bez((sho[0] - 118*u, sho[1] + 6*u), (sho[0] - 150*u, sho[1] + 260*u),
            (cx - 185*u, ground - 430*u), (cx - 235*u + hem_wave, ground - 300*u)),
        bez((cx - 235*u + hem_wave, ground - 300*u), (cx - 110*u, ground - 255*u),
            (cx + 60*u, ground - 185*u), (cx + 150*u, ground - 320*u)),
        bez((cx + 150*u, ground - 320*u), (cx + 168*u, ground - 520*u),
            (sho[0] + 108*u, sho[1] + 230*u), (sho[0] + 84*u, sho[1] - 6*u)),
        bez((sho[0] + 84*u, sho[1] - 6*u), (sho[0] + 20*u, sho[1] - 44*u),
            (sho[0] - 70*u, sho[1] - 40*u), (sho[0] - 118*u, sho[1] + 6*u)))
    grad_shape(img, coat, COAT_T, COAT_B)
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
    capsule(d, (hip[0] + 14*u, hip[1] + 30*u), knee, 112*u, 82*u, (36, 52, 74, 255))
    capsule(d, knee, (foot[0], foot[1] - 30*u), 78*u, 54*u, (36, 52, 74, 255))
    stroke(d, [(knee[0] + 26*u, knee[1]), (foot[0] + 16*u, foot[1] - 44*u)],
           (255, 190, 120, 110), 5*u)
    shoe(d, (foot[0], foot[1] - 12*u), -swing * 0.3 + lift * 0.4)
    # scarf: flowing ribbon behind, wave lag
    neck = (head_c[0] - 34*u, head_c[1] + 98*u)
    pts_top, pts_bot = [], []
    for i in range(13):
        f = i / 12
        x = neck[0] - f * 430 * u
        y = neck[1] + math.sin(f * 5.2 - t * 6) * 34 * u * f + f * 46 * u
        wdt = (58 - f * 26) * u
        pts_top.append((x, y - wdt / 2)); pts_bot.append((x, y + wdt / 2))
    grad_shape(img, pts_top + pts_bot[::-1], SCARF_T, SCARF_B)
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, pts_top, (255, 120, 110, 200), 5*u)
    for k in range(5):  # fringe
        fx, fy = pts_bot[0][0] if False else pts_top[-1][0], pts_top[-1][1] + k * 11 * u
        stroke(d, [(fx, fy), (fx - 34*u, fy + 12*u)], SCARF_B + (255,), 5*u)
    # neck + face profile
    capsule(d, (head_c[0] - 18*u, head_c[1] + 52*u), (sho[0] + 6*u, sho[1] + 6*u),
            62*u, 74*u, SKIN_SH + (255,))
    hx, hy = head_c
    face = chain(
        bez((hx - 62*u, hy - 88*u), (hx + 6*u, hy - 108*u), (hx + 52*u, hy - 84*u), (hx + 58*u, hy - 44*u)),
        bez((hx + 58*u, hy - 44*u), (hx + 54*u, hy - 30*u), (hx + 50*u, hy - 24*u), (hx + 56*u, hy - 14*u)),
        bez((hx + 56*u, hy - 14*u), (hx + 74*u, hy + 4*u), (hx + 78*u, hy + 16*u), (hx + 64*u, hy + 27*u)),
        bez((hx + 68*u, hy + 28*u), (hx + 60*u, hy + 34*u), (hx + 62*u, hy + 40*u), (hx + 66*u, hy + 48*u)),
        bez((hx + 66*u, hy + 48*u), (hx + 58*u, hy + 56*u), (hx + 64*u, hy + 64*u), (hx + 60*u, hy + 74*u)),
        bez((hx + 62*u, hy + 72*u), (hx + 52*u, hy + 96*u), (hx + 10*u, hy + 102*u), (hx - 22*u, hy + 88*u)),
        bez((hx - 22*u, hy + 88*u), (hx - 58*u, hy + 70*u), (hx - 70*u, hy + 10*u), (hx - 62*u, hy - 88*u)))
    grad_shape(img, face, mix(SKIN, (255, 220, 190), 0.35), SKIN_SH)
    d = ImageDraw.Draw(img, "RGBA")
    # jaw shadow, ear, eye, brow, nose line, lips
    stroke(d, chain(bez((hx - 20*u, hy + 86*u), (hx + 18*u, hy + 96*u),
                        (hx + 48*u, hy + 84*u), (hx + 58*u, hy + 72*u))), (120, 76, 50, 160), 5*u)
    d.ellipse([S(hx - 34*u), S(hy - 6*u), S(hx - 6*u), S(hy + 38*u)], fill=SKIN_SH + (255,))
    d.arc([S(hx - 28*u), S(hy + 2*u), S(hx - 12*u), S(hy + 30*u)], 300, 120,
          fill=(110, 70, 46, 255), width=int(S(4*u)))
    eye = (hx + 38*u, hy - 16*u)
    d.polygon(P([(eye[0] - 17*u, eye[1]), (eye[0], eye[1] - 9*u),
                 (eye[0] + 18*u, eye[1] - 1*u), (eye[0], eye[1] + 7*u)]), fill=(250, 244, 235, 255))
    d.ellipse([S(eye[0] + 2*u), S(eye[1] - 7*u), S(eye[0] + 15*u), S(eye[1] + 6*u)],
              fill=(24, 18, 16, 255))
    d.ellipse([S(eye[0] + 9*u), S(eye[1] - 5*u), S(eye[0] + 14*u), S(eye[1])],
              fill=(255, 255, 255, 255))
    stroke(d, [(hx + 16*u, hy - 36*u), (hx + 52*u, hy - 30*u)], (38, 26, 20, 255), 9*u)
    stroke(d, [(hx + 54*u, hy + 49*u), (hx + 67*u, hy + 51*u)], (146, 84, 66, 255), 7*u)
    stroke(d, [(hx + 56*u, hy + 62*u), (hx + 64*u, hy + 63*u)], (170, 110, 84, 200), 5*u)
    # hair back + fedora
    d.polygon(P([(hx - 66*u, hy - 80*u), (hx - 30*u, hy - 96*u), (hx - 34*u, hy + 30*u),
                 (hx - 62*u, hy + 44*u)]), fill=(22, 16, 14, 255))
    crown = chain(bez((hx - 68*u, hy - 62*u), (hx - 62*u, hy - 150*u),
                      (hx - 44*u, hy - 182*u), (hx - 8*u, hy - 176*u)),
                  bez((hx - 8*u, hy - 176*u), (hx + 30*u, hy - 186*u),
                      (hx + 60*u, hy - 152*u), (hx + 66*u, hy - 62*u)))
    grad_shape(img, crown + [(hx - 70*u, hy - 62*u)], (58, 70, 90), (12, 16, 26))
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon(P([(hx - 70*u, hy - 94*u), (hx + 72*u, hy - 94*u),
                 (hx + 72*u, hy - 62*u), (hx - 70*u, hy - 62*u)]), fill=(165, 28, 40, 255))
    brim = chain(bez((hx - 118*u, hy - 60*u), (hx - 50*u, hy - 88*u),
                     (hx + 80*u, hy - 82*u), (hx + 140*u, hy - 26*u)),
                 bez((hx + 140*u, hy - 26*u), (hx + 70*u, hy - 12*u),
                     (hx - 60*u, hy - 22*u), (hx - 118*u, hy - 60*u)))
    grad_shape(img, brim, (44, 54, 72), (10, 14, 22))
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, chain(bez((hx - 118*u, hy - 60*u), (hx - 50*u, hy - 88*u),
                        (hx + 80*u, hy - 82*u), (hx + 140*u, hy - 26*u))),
           (255, 190, 115, 220), 5*u)
    # scarf wrap at neck
    wrap = chain(bez((neck[0] - 58*u, neck[1] - 24*u), (neck[0] + 26*u, neck[1] - 46*u),
                     (neck[0] + 92*u, neck[1] - 18*u), (neck[0] + 84*u, neck[1] + 30*u)),
                 bez((neck[0] + 78*u, neck[1] + 24*u), (neck[0] + 8*u, neck[1] + 52*u),
                     (neck[0] - 62*u, neck[1] + 44*u), (neck[0] - 66*u, neck[1] - 30*u)))
    grad_shape(img, wrap, SCARF_T, SCARF_B)
    d = ImageDraw.Draw(img, "RGBA")
    stroke(d, chain(bez((neck[0] - 40*u, neck[1] + 34*u), (neck[0] + 20*u, neck[1] + 52*u),
                        (neck[0] + 70*u, neck[1] + 28*u), (neck[0] + 84*u, neck[1] + 6*u))),
           (255, 130, 115, 180), 5*u)
    # near arm swinging, holding envelope down at side
    swing_a = math.sin(phase * math.pi * 2)
    elb = (sho[0] + 44*u - swing_a * 46*u, sho[1] + 238*u)
    wri = (elb[0] - swing_a * 120*u + 26*u, elb[1] + 218*u)
    capsule(d, (sho[0] + 30*u, sho[1] + 36*u), elb, 88*u, 66*u, (46, 66, 92, 255))
    capsule(d, elb, wri, 64*u, 48*u, (46, 66, 92, 255))
    stroke(d, [(sho[0] + 62*u, sho[1] + 60*u), (elb[0] + 26*u, elb[1])],
           (255, 190, 115, 150), 6*u)
    capsule(d, (wri[0] - 4*u, wri[1] - 20*u), wri, 50*u, 48*u, (235, 230, 220, 255))  # cuff
    if envelope:
        ex, ey = wri[0] + 6*u, wri[1] + 30*u
        env = [(ex - 86*u, ey), (ex + 92*u, ey - 14*u), (ex + 98*u, ey + 104*u), (ex - 78*u, ey + 118*u)]
        grad_shape(img, env, (240, 226, 196), (196, 172, 138))
        d = ImageDraw.Draw(img, "RGBA")
        stroke(d, [env[0], (ex + 4*u, ey + 52*u), env[1]], (150, 124, 92, 255), 4*u)
        d.ellipse([S(ex - 12*u), S(ey + 40*u), S(ex + 20*u), S(ey + 72*u)], fill=(165, 28, 40, 255))
    stroke(d, [(sho[0] + 68*u, sho[1] + 70*u), (elb[0] + 30*u, elb[1]), (wri[0] + 22*u, wri[1] - 10*u)],
           (10, 16, 26, 220), 5*u)
    hand(d, wri, math.pi/2 - swing_a * 0.3, 1.18*u, grip=0.85 if envelope else 0.25)
    if envelope:  # finger separations over envelope
        for k in range(3):
            fx = wri[0] - 6*u + k * 17*u
            stroke(d, [(fx, wri[1] + 34*u), (fx + 4*u, wri[1] + 74*u)], (120, 76, 50, 200), 4*u)
    return wri

def pocket_scene(img, t, f):
    """Closeup: hand slides envelope into coat pocket. f 0..1."""
    d = ImageDraw.Draw(img, "RGBA")
    grad_shape(img, [(0, 0), (W, 0), (W, H), (0, H)], (20, 34, 52), (6, 10, 18))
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
    capsule(d, (hx + 66, hy - 76), (hx + 30, hy - 26), 104, 96, (235, 230, 220, 255))
    hand(d, (hx, hy), math.pi / 2 + 0.25, 2.05, grip=0.95 - withdraw * 0.6)
    for k in range(3):
        fx = hx - 34 + k * 30
        stroke(d, [(fx, hy + 66), (fx + 6, hy + 128)], (120, 76, 50, 170), 5)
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

def hero(t=0.6, phase=0.03):
    img = background(t)
    detective(img, 540, 1715, phase, t, scale=1.06)
    rain_layer(img, t)
    return finish(img, t)

def pocket_still(f=0.55):
    img = Image.new("RGBA", (S(W), S(H)), (10, 18, 30, 255))
    pocket_scene(img, 0, f)
    rain_layer(img, 0.4, n=40)
    return finish(img)

def render_video():
    fps, dur = 30, 11.0
    bg = background(0.6)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "17", "-preset", "medium", "-movflags", "+faststart",
         f"{OUT}/detective-rig-test-final.mp4"],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for i in range(int(fps * dur)):
        t = i / fps
        if t < 6.5:  # walk
            img = bg.copy()
            phase = (t / 1.15) % 1.0
            detective(img, 540, 1715, phase, t, scale=1.06)
            rain_layer(img, t)
            if int(t * 2) % 7 == 0 and (t * 30) % 3 < 1:  # glitch slice
                arr = img.crop((0, S(700), S(W), S(760)))
                img.paste(arr, (S(14), S(700)))
            frame = finish(img, t)
        else:  # envelope into pocket
            f = min(1.0, (t - 6.5) / 4.2)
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
    for ph in (0.03, 0.28, 0.53, 0.78):
        img = background(0.6)
        detective(img, 540, 1715, ph, 0.6, scale=1.06)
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
    sh.save(f"{OUT}/detective-character-sheet-final.png")
    print("sheet done")

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "hero"
    if mode == "hero":
        hero().save(f"{OUT}/detective-hero-final.png"); print("hero done")
    elif mode == "pocket":
        pocket_still(float(sys.argv[2]) if len(sys.argv) > 2 else 0.55).save("/tmp/pocket.png"); print("pocket done")
    elif mode == "video":
        render_video()
    elif mode == "sheet":
        sheet()
