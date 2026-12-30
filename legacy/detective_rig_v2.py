#!/usr/bin/env python3
"""XSX Studio detective rig v2 — painterly code animation.
Smooth spline construction, gradient planes, ink line weight, simulated scarf,
Williams gait, hand acting. Renders test video + character sheet.
"""
import math, random, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, Hh = 1080, 1920
SS = 1.5                      # supersample for antialiasing
INK = (8, 10, 18)
SKIN = (222, 168, 128); SKIN_SH = (168, 112, 78); SKIN_HI = (245, 205, 165)
COAT = (34, 48, 78); COAT_SH = (16, 24, 44); COAT_HI = (74, 96, 140)
TROU = (44, 52, 72); TROU_SH = (24, 30, 46)
SHIRT = (238, 232, 218); TIE = (150, 30, 42)
SCARF = (196, 34, 48); SCARF_SH = (128, 18, 32); SCARF_HI = (238, 84, 92)
HAT = (20, 24, 38); HAT_HI = (52, 62, 92)
SHOE = (74, 46, 30); SHOE_HI = (140, 96, 60)
HAIR = (26, 20, 18)
AMBER = (255, 176, 66)

def font(sz, bold=True):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else "")
    return ImageFont.truetype(p, int(sz))

def lerp(a, b, t): return a + (b - a) * t
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def ease(t): t = clamp(t); return t * t * (3 - 2 * t)
def mix(c1, c2, t): return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))

def spline(pts, closed=True, samples=10):
    """Catmull-Rom through pts -> smooth polygon points."""
    p = list(pts); n = len(p); out = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = p[(i - 1) % n] if closed else p[max(i - 1, 0)]
        p1 = p[i]; p2 = p[(i + 1) % n] if closed else p[min(i + 1, n - 1)]
        p3 = p[(i + 2) % n] if closed else p[min(i + 2, n - 1)]
        for j in range(samples):
            t = j / samples; t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t +
                (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 +
                (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3) for k in (0, 1)))
    if not closed: out.append(p[-1])
    return out

class Canvas:
    """Draws in logical 1080x1920 coords on a supersampled image."""
    def __init__(self, w=W, h=Hh, bg=(10, 13, 26)):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (int(w * SS), int(h * SS)), bg)
        self.d = ImageDraw.Draw(self.img, "RGBA")
    def S(self, pts): return [(x * SS, y * SS) for x, y in pts]
    def poly(self, pts, fill, outline=None, ow=2.2):
        self.d.polygon(self.S(pts), fill=fill)
        if outline:
            self.d.line(self.S(pts) + [self.S(pts)[0]], fill=outline,
                        width=max(1, int(ow * SS)), joint="curve")
    def grad_poly(self, pts, top, bot, outline=None, ow=2.2, diag=0.35):
        """Polygon filled with a diagonal painterly gradient."""
        sp = self.S(pts)
        xs = [p[0] for p in sp]; ys = [p[1] for p in sp]
        x0, y0, x1, y1 = int(min(xs)), int(min(ys)), int(max(xs)) + 1, int(max(ys)) + 1
        if x1 <= x0 or y1 <= y0: return
        mask = Image.new("L", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in sp], fill=255)
        yy, xx = np.mgrid[0:y1 - y0, 0:x1 - x0]
        t = clamp(0, 0, 1) + (yy / max(y1 - y0, 1)) * (1 - diag) + (xx / max(x1 - x0, 1)) * diag
        t = np.clip(t, 0, 1)[..., None]
        grad = (np.array(top) * (1 - t) + np.array(bot) * t).astype(np.uint8)
        self.img.paste(Image.fromarray(grad), (x0, y0), mask)
        self.d = ImageDraw.Draw(self.img, "RGBA")
        if outline:
            self.d.line(sp + [sp[0]], fill=outline, width=max(1, int(ow * SS)), joint="curve")
    def line(self, pts, fill, w=3.0):
        self.d.line(self.S(pts), fill=fill, width=max(1, int(w * SS)), joint="curve")
    def capsule(self, a, b, w0, w1, fill, outline=None):
        """Tapered limb segment with round joints."""
        dx, dy = b[0] - a[0], b[1] - a[1]; L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L
        pts = [(a[0] + nx * w0 / 2, a[1] + ny * w0 / 2), (b[0] + nx * w1 / 2, b[1] + ny * w1 / 2),
               (b[0] - nx * w1 / 2, b[1] - ny * w1 / 2), (a[0] - nx * w0 / 2, a[1] - ny * w0 / 2)]
        self.poly(spline(pts, samples=6), fill, outline, 1.8)
        for c, r in ((a, w0 / 2), (b, w1 / 2)):
            self.d.ellipse([ (c[0]-r)*SS, (c[1]-r)*SS, (c[0]+r)*SS, (c[1]+r)*SS ], fill=fill)
    def ellipse(self, box, fill=None, outline=None, ow=2.0):
        self.d.ellipse([v * SS for v in box], fill=fill, outline=outline,
                       width=max(1, int(ow * SS)))
    def text(self, xy, s, fnt, fill):
        self.d.text((xy[0] * SS, xy[1] * SS), s, font=fnt, fill=fill)
    def finish(self):
        return self.img.resize((self.w, self.h), Image.LANCZOS)

def ik(a, b, l1, l2, bend=1):
    """Two-bone IK: joint position for a->joint->b."""
    dx, dy = b[0] - a[0], b[1] - a[1]; d = min(math.hypot(dx, dy), l1 + l2 - 0.01)
    ang = math.atan2(dy, dx)
    cos = clamp((l1*l1 + d*d - l2*l2) / (2 * l1 * d), -1, 1)
    ja = ang + bend * math.acos(cos)
    return (a[0] + l1 * math.cos(ja), a[1] + l1 * math.sin(ja))

# ---------------- hand ----------------
def draw_hand(cv, wrist, ang, u, curl=0.3, fist=False, skin=SKIN, shade=SKIN_SH, flip=1):
    """Hand pointing along ang (radians, 0=right, pi/2=down). u = head unit.
    Palm wedge + 3-segment fingers with knuckles/nails, opposed thumb."""
    hl = 0.68 * u                       # hand length
    ca, sa = math.cos(ang), math.sin(ang)
    def P(x, y):  # local: x along fingers, y across (flip mirrors)
        return (wrist[0] + (x * ca - y * flip * sa), wrist[1] + (x * sa + y * flip * ca))
    pw = 0.36 * u                       # palm width
    palm = [P(-0.05*u, -pw*0.42), P(0.30*u, -pw*0.52), P(0.42*u, -pw*0.40),
            P(0.42*u, pw*0.40), P(0.28*u, pw*0.52), P(-0.05*u, pw*0.42)]
    if fist:
        # tight fist: four curled finger bumps across the front, thumb locked over
        cv.grad_poly(spline(palm, samples=8), mix(skin, SKIN_HI, .3), shade, INK, 2.0)
        for i in range(4):
            yy = -pw * 0.36 + i * pw * 0.24
            cx, cy = P(0.46 * u, yy)
            r = 0.115 * u
            cv.ellipse([cx-r, cy-r*0.92, cx+r, cy+r*0.92], mix(skin, SKIN_HI, .18), INK, 1.8)
            cv.line([P(0.40*u, yy-0.05*u), P(0.50*u, yy-0.02*u)], shade, 1.6)  # knuckle crease
        # thumb across the fingers
        cv.capsule(P(0.08*u, pw*0.46), P(0.46*u, pw*0.05), 0.13*u, 0.10*u, skin, INK)
        tx, ty = P(0.47*u, pw*0.03)
        cv.ellipse([tx-0.045*u, ty-0.03*u, tx+0.045*u, ty+0.03*u], (240, 214, 196), INK, 1.2)
        return P(0.5*u, 0)
    # fingers first (behind palm edge), 3 segments each
    flens = [0.34, 0.39, 0.37, 0.28]    # index..pinky, in u
    for i in range(4):
        yy = -pw * 0.36 + i * pw * 0.24
        base = P(0.40 * u, yy)
        seg = [0.42, 0.32, 0.26]
        a = ang + flip * (i - 1.5) * 0.055
        pt = base; wdt = 0.102 * u
        for s_i, sf in enumerate(seg):
            a2 = a + flip * curl * (0.55 + 0.75 * s_i)   # curl toward palm
            nxt = (pt[0] + flens[i] * u * sf * math.cos(a2),
                   pt[1] + flens[i] * u * sf * math.sin(a2))
            cv.capsule(pt, nxt, wdt, wdt * 0.82, skin if s_i < 2 else mix(skin, SKIN_HI, .25), INK)
            pt = nxt; wdt *= 0.82
        if curl < 0.55:  # nail
            cv.ellipse([pt[0]-0.035*u, pt[1]-0.028*u, pt[0]+0.035*u, pt[1]+0.028*u],
                       (242, 216, 198))
    cv.grad_poly(spline(palm, samples=8), mix(skin, SKIN_HI, .35), shade, INK, 2.0)
    # thenar mound + palm crease
    cv.line(spline([P(0.02*u, pw*0.30), P(0.20*u, pw*0.18), P(0.34*u, pw*0.26)], False, 8), shade, 1.7)
    # thumb, opposed
    tb = P(0.10*u, pw*0.44)
    ta = ang + flip * (0.85 - curl * 0.55)
    mid = (tb[0] + 0.17*u*math.cos(ta), tb[1] + 0.17*u*math.sin(ta))
    ta2 = ta - flip * (0.25 + curl * 0.5)
    tip = (mid[0] + 0.15*u*math.cos(ta2), mid[1] + 0.15*u*math.sin(ta2))
    cv.capsule(tb, mid, 0.15*u, 0.12*u, skin, INK)
    cv.capsule(mid, tip, 0.12*u, 0.10*u, mix(skin, SKIN_HI, .2), INK)
    if curl < 0.55:
        cv.ellipse([tip[0]-0.04*u, tip[1]-0.03*u, tip[0]+0.04*u, tip[1]+0.03*u],
                   (242, 216, 198))
    return P(hl, 0)

# ---------------- shoe ----------------
def draw_shoe(cv, ankle, pitch, u, far=False):
    """Shoe with heel/arch/toe; pitch radians, toe down positive."""
    L = 0.80 * u
    ca, sa = math.cos(pitch), math.sin(pitch)
    def P(x, y): return (ankle[0] + x * ca - y * sa, ankle[1] + x * sa + y * ca)
    base = mix(SHOE, (10, 12, 20), 0.45) if far else SHOE
    hi = mix(SHOE_HI, (10, 12, 20), 0.45) if far else SHOE_HI
    pts = [P(-0.30*L, -0.30*u), P(-0.34*L, -0.02*u), P(-0.30*L, 0.10*u),   # heel back
           P(-0.05*L, 0.13*u), P(0.45*L, 0.12*u), P(0.72*L, 0.06*u),      # sole to toe
           P(0.70*L, -0.06*u), P(0.38*L, -0.16*u), P(0.05*L, -0.24*u),    # vamp
           P(-0.10*L, -0.34*u)]                                            # ankle collar
    cv.grad_poly(spline(pts, samples=7), hi, mix(base, INK, .35), INK, 2.0)
    cv.line(spline([P(-0.32*L, 0.08*u), P(0.0, 0.13*u), P(0.68*L, 0.05*u)], False, 8),
            (30, 20, 14), 3.2)                                             # sole
    cv.line(spline([P(-0.28*L, 0.10*u), P(-0.26*L, 0.20*u), P(-0.12*L, 0.20*u),
                    P(-0.10*L, 0.11*u)], False, 6), (24, 16, 12), 4.0)    # heel block
    for i in range(3):                                                     # laces
        x = 0.02 * L + i * 0.13 * L
        cv.line([P(x, -0.235*u + i*0.02*u), P(x + 0.09*L, -0.19*u + i*0.02*u)], hi, 2.0)
    cv.line(spline([P(0.30*L, -0.17*u), P(0.55*L, -0.10*u)], False, 6),
            mix(hi, (255, 220, 180), .5), 2.4)                             # toe shine
    return P(0.72*L, 0.08*u)

# ---------------- head / face ----------------
def draw_head(cv, neck_top, u, nod=0.0, turn=0.0, blink=0.0, brow=0.0, mouth=0.0, hat_tilt=0.0):
    """Profile head (turn 0) -> three-quarter (turn 1). neck_top = base of skull.
    Head height = u. Returns crown point."""
    hh = u
    cx, cy = neck_top[0], neck_top[1] - hh * 0.46
    rot = nod
    def P(x, y):
        x, y = x * hh, y * hh
        c, s = math.cos(rot), math.sin(rot)
        return (cx + x * c - y * s, cy + x * s + y * c)
    nose_x = lerp(0.345, 0.25, turn)
    face = [(-0.30, -0.36), (-0.10, -0.48), (0.13, -0.45), (0.24, -0.33),   # skull/forehead
            (0.255, -0.18), (0.225, -0.10),                                 # brow, socket
            (0.25, 0.00), (nose_x, 0.09), (0.245, 0.15),                    # nose bridge/tip/under
            (0.255, 0.20), (0.28, 0.235), (0.245, 0.27),                    # philtrum/upper lip/mouth
            (0.275, 0.31), (0.24, 0.35), (0.27, 0.42),                      # lower lip/crease/chin
            (0.13, 0.48), (-0.09, 0.42), (-0.22, 0.28), (-0.30, 0.04)]      # jaw underside/angle/occiput
    pts = [P(x, y) for x, y in face]
    cv.grad_poly(spline(pts, samples=7), SKIN_HI, SKIN_SH, INK, 2.4, diag=0.55)
    # cheek plane + jaw shadow (painterly planes, soft edges via alpha)
    cheek = [P(0.02, -0.02), P(0.22, 0.06), P(0.16, 0.30), P(-0.04, 0.34), P(-0.10, 0.10)]
    cv.poly(spline(cheek, samples=8), SKIN_SH + (42,))
    jawsh = [P(-0.20, 0.18), P(0.02, 0.40), P(0.16, 0.50), P(-0.08, 0.44), P(-0.22, 0.30)]
    cv.poly(spline(jawsh, samples=8), SKIN_SH + (58,))
    # amber rim light on face edge
    rim = [P(0.24, -0.33), P(0.255, -0.18), P(0.25, 0.00), P(nose_x, 0.09),
           P(0.28, 0.235), P(0.27, 0.42)]
    cv.line(spline(rim, False, 8), AMBER + (200,), 2.6)
    # hair mass + sideburn
    hair = [(-0.32, -0.30), (-0.18, -0.52), (0.10, -0.52), (0.22, -0.40),
            (0.10, -0.34), (-0.06, -0.38), (-0.14, -0.16), (-0.16, 0.02),
            (-0.24, -0.06), (-0.30, -0.12)]
    cv.grad_poly(spline([P(x, y) for x, y in hair], samples=7), mix(HAIR, (90, 70, 60), .45), HAIR, INK, 2.0)
    # ear (brow-to-nose band)
    ex, ey = P(lerp(-0.10, -0.20, turn), 0.02)
    cv.ellipse([ex-0.045*hh, ey-0.072*hh, ex+0.045*hh, ey+0.072*hh], mix(SKIN, SKIN_SH, .35), INK, 1.6)
    cv.line(spline([P(lerp(-0.11,-0.21,turn), -0.03), P(lerp(-0.06,-0.16,turn), 0.02),
                    P(lerp(-0.11,-0.21,turn), 0.07)], False, 8), SKIN_SH, 1.8)
    # eyes
    def eye(exx, scale=1.0):
        c = P(exx, -0.075)
        wdt, hgt = 0.072 * hh * scale, 0.042 * hh * (1 - blink * 0.92)
        almond = [(c[0]-wdt, c[1]), (c[0]-wdt*0.3, c[1]-hgt), (c[0]+wdt*0.6, c[1]-hgt*0.8),
                  (c[0]+wdt, c[1]+hgt*0.1), (c[0]+wdt*0.3, c[1]+hgt*0.75), (c[0]-wdt*0.5, c[1]+hgt*0.7)]
        cv.poly(spline(almond, samples=8), (246, 242, 234), INK, 1.7)
        if blink < 0.7:
            ix = c[0] + wdt * 0.35
            cv.ellipse([ix-0.032*hh, c[1]-0.034*hh, ix+0.032*hh, c[1]+0.034*hh], (52, 36, 26))
            cv.ellipse([ix-0.014*hh, c[1]-0.015*hh, ix+0.014*hh, c[1]+0.015*hh], (12, 10, 10))
            cv.ellipse([ix+0.008*hh, c[1]-0.02*hh, ix+0.02*hh, c[1]-0.008*hh], (255, 255, 255))
        cv.line(spline([(c[0]-wdt, c[1]-hgt*0.2), (c[0], c[1]-hgt*1.15), (c[0]+wdt, c[1]-hgt*0.3)],
                       False, 8), INK, 2.6)                                # upper lid, heavy
        by = -0.165 - brow * 0.03
        cv.line(spline([P(exx-0.10, by+0.012+brow*0.02), P(exx+0.01, by-brow*0.015),
                        P(exx+0.11, by+0.02)], False, 8), HAIR, 4.2)      # brow
    eye(lerp(0.15, 0.10, turn))
    if turn > 0.25:
        eye(lerp(-0.02, -0.13, turn), 0.82)
    # nose shading + nostril
    cv.line(spline([P(0.245, 0.02), P(nose_x-0.02, 0.09), P(0.245, 0.145)], False, 8), SKIN_SH, 2.0)
    nx, ny = P(0.265, 0.14)
    cv.ellipse([nx-0.016*hh, ny-0.01*hh, nx+0.016*hh, ny+0.01*hh], SKIN_SH)
    # mouth: line with expression (mouth>0 slight smile, <0 grim)
    my = 0.27
    mpts = [P(0.17, my + 0.012 - mouth * 0.01), P(0.24, my + mouth * 0.008),
            P(0.28, my - 0.004 - mouth * 0.02)]
    if turn > 0.25:
        mpts = [P(-0.06, my + 0.01 - mouth*0.012), P(0.08, my + 0.016),
                P(0.24, my - mouth * 0.02)]
    cv.line(spline(mpts, False, 8), (120, 62, 52), 2.8)
    cv.line(spline([P(0.21, my+0.045), P(0.265, my+0.04)], False, 6),
            (176, 96, 80, 160), 2.2)                                       # lower lip light
    # fedora: crown with pinch + curved brim, amber rim
    tilt = hat_tilt
    def HP(x, y):
        x, y = x * hh, y * hh
        c, s = math.cos(rot + tilt), math.sin(rot + tilt)
        return (cx + x * c - y * s, cy + x * s + y * c)
    brim = [HP(-0.50, -0.315), HP(-0.20, -0.385), HP(0.24, -0.365), HP(0.55, -0.27),
            HP(0.38, -0.235), HP(0.05, -0.27), HP(-0.34, -0.255)]
    cv.grad_poly(spline(brim, samples=8), HAT_HI, mix(HAT, INK, .4), INK, 2.2)
    crown = [HP(-0.30, -0.34), HP(-0.27, -0.72), HP(-0.10, -0.80), HP(0.06, -0.72),
             HP(0.20, -0.78), HP(0.30, -0.66), HP(0.31, -0.36), HP(0.05, -0.30), HP(-0.18, -0.31)]
    cv.grad_poly(spline(crown, samples=8), mix(HAT_HI, (110, 128, 170), .35), HAT, INK, 2.4)
    band = [HP(-0.295, -0.44), HP(0.305, -0.44), HP(0.31, -0.345), HP(-0.29, -0.345)]
    cv.poly(spline(band, samples=3), TIE, INK, 1.6)
    cv.line(spline([HP(-0.12, -0.76), HP(0.02, -0.70), HP(0.16, -0.74)], False, 8),
            mix(HAT_HI, (160, 180, 220), .6), 3.0)                         # crown pinch light
    cv.line(spline([HP(0.24, -0.365), HP(0.55, -0.27)], False, 8), AMBER + (220,), 2.8)
    return P(0, -0.5)

def draw_neck(cv, neck_top, collar_y, u, turn=0.0):
    hh = u
    x, y = neck_top
    pts = [(x - 0.16*hh, y - 0.30*hh), (x + 0.10*hh, y - 0.26*hh),
           (x + 0.13*hh, collar_y), (x - 0.20*hh, collar_y)]
    cv.grad_poly(spline(pts, samples=7), mix(SKIN, SKIN_SH, .25), SKIN_SH, INK, 2.0)
    shadow = [(x - 0.16*hh, y - 0.30*hh), (x + 0.10*hh, y - 0.26*hh),
              (x + 0.06*hh, y - 0.10*hh), (x - 0.14*hh, y - 0.12*hh)]
    cv.poly(spline(shadow, samples=7), SKIN_SH + (110,))                   # jaw cast shadow

# ---------------- scarf simulation ----------------
class Scarf:
    def __init__(self, n=9):
        self.pts = None; self.prev = None; self.n = n
    def step(self, anchor, u, wind, t):
        seg = 0.15 * u
        if self.pts is None:
            self.pts = [(anchor[0] - i * seg, anchor[1] + i * 2) for i in range(self.n)]
            self.prev = list(self.pts)
        new = [anchor]
        for i in range(1, self.n):
            x, y = self.pts[i]; px, py = self.prev[i]
            vx, vy = (x - px) * 0.86, (y - py) * 0.86
            gust = math.sin(t * 2.7 + i * 0.9) * 0.35 + math.sin(t * 5.3 + i) * 0.15
            nx = x + vx - wind * (1.6 + gust) - 0.4
            ny = y + vy + 1.9 + gust * 1.4          # gravity vs wind lift
            new.append((nx, ny))
        self.prev = self.pts; self.pts = new
        for _ in range(3):                            # distance constraints
            self.pts[0] = anchor
            for i in range(1, self.n):
                ax, ay = self.pts[i-1]; bx, by = self.pts[i]
                dx, dy = bx - ax, by - ay; d = math.hypot(dx, dy) or 1
                self.pts[i] = (ax + dx / d * seg, ay + dy / d * seg)
        return self.pts
    def draw(self, cv, u):
        pts = self.pts; w0 = 0.17 * u
        top, bot = [], []
        for i, (x, y) in enumerate(pts):
            wdt = w0 * (1 - i / (self.n * 1.6))
            top.append((x, y - wdt / 2)); bot.append((x, y + wdt / 2))
        cv.grad_poly(spline(top + bot[::-1], samples=6), SCARF_HI, SCARF_SH, INK, 2.0)
        for i in range(2, self.n, 2):                 # fold stripes
            x, y = pts[i]
            cv.line([(x, y - w0*0.32), (x - 3, y + w0*0.32)], SCARF_SH + (150,), 2.4)
        ex, ey = pts[-1]                              # fringe
        for k in range(-2, 3):
            cv.line([(ex, ey + k * 3), (ex - 0.10*u, ey + k * 5 + 4)], SCARF, 2.6)

# ---------------- gait ----------------
def foot_traj(mode, s, u):
    """Returns (fx, lift, pitch) for one leg, s in 0..1 cycle."""
    if mode == "walk":
        stride, lift_h = 0.74 * u, 0.22 * u
        if s < 0.55:                                  # stance
            k = s / 0.55
            fx = lerp(stride, -stride, k)
            pitch = lerp(-0.32, 0.55, ease(clamp((k - 0.55) / 0.45))) if k > 0.55 else lerp(-0.32, 0.0, k / 0.3)
            return fx, 0.0, pitch
        k = (s - 0.55) / 0.45                         # swing
        fx = lerp(-stride, stride, ease(k))
        return fx, math.sin(math.pi * k) * lift_h, lerp(0.55, -0.32, ease(k))
    if mode == "run":
        stride, lift_h = 1.05 * u, 0.62 * u
        if s < 0.32:
            k = s / 0.32
            return lerp(stride*0.8, -stride, k), 0.0, lerp(-0.15, 0.75, ease(k))
        k = (s - 0.32) / 0.68
        fx = lerp(-stride, stride*0.8, ease(k))
        lift = math.sin(math.pi * clamp(k * 1.06)) * lift_h
        return fx, lift, lerp(0.75, -0.15, ease(k))
    return 0.0, 0.0, 0.0

def draw_leg(cv, hip, ankle, u, far, pitch):
    l1, l2 = 1.48 * u, 1.44 * u
    knee = ik(hip, ankle, l1, l2, bend=1)
    base = mix(TROU, (8, 10, 18), 0.5) if far else TROU
    hi = mix(TROU, COAT_HI, 0.45) if not far else mix(TROU, (8, 10, 18), 0.3)
    cv.capsule(hip, knee, 0.42*u, 0.32*u, base, INK)          # thigh, wider
    cv.capsule(knee, ankle, 0.31*u, 0.21*u, base, INK)        # shin/calf
    if not far:                                                # crease + rim
        cv.line(spline([hip, knee, ankle], False, 8), hi + (170,), 2.2)
    draw_shoe(cv, ankle, pitch, u, far)
    return knee

def draw_arm(cv, shoulder, wrist, u, far, curl=0.3, fist=False):
    l1, l2 = 1.02 * u, 0.94 * u
    elbow = ik(shoulder, wrist, l1, l2, bend=-1)
    base = mix(COAT, (8, 10, 18), 0.5) if far else COAT
    cv.capsule(shoulder, elbow, 0.31*u, 0.25*u, base, INK)    # upper arm sleeve
    cv.capsule(elbow, wrist, 0.24*u, 0.19*u, base, INK)       # forearm
    # cuff
    dx, dy = wrist[0]-elbow[0], wrist[1]-elbow[1]; L = math.hypot(dx, dy) or 1
    cuff = (wrist[0] - dx/L*0.10*u, wrist[1] - dy/L*0.10*u)
    cv.capsule(cuff, wrist, 0.23*u, 0.22*u, SHIRT, INK)
    ang = math.atan2(dy, dx)
    skin = mix(SKIN, (40, 30, 40), 0.35) if far else SKIN
    shade = mix(SKIN_SH, (30, 24, 34), 0.35) if far else SKIN_SH
    draw_hand(cv, wrist, ang, u, curl=curl, fist=fist, skin=skin, shade=shade)
    return elbow

# ---------------- detective ----------------
def draw_detective(cv, cx, ground_y, H, mode="idle", phase=0.0, t=0.0, scarf=None,
                   head_turn=0.0, nod=0.0, blink=0.0, brow=0.0, mouth=0.0,
                   hand_target=None, hand_curl=0.3, hand_fist=False,
                   far_hand_target=None, lean_extra=0.0, shadow=True):
    u = H / 6.4
    # gait state
    if mode == "walk":
        bob = -abs(math.sin(phase * math.pi * 2)) * 0.05*u + math.sin(phase*math.pi*4) * 0.018*u
        lean, sway = 0.06, math.sin(phase * math.pi * 2) * 0.05 * u
        arm_swing = math.sin(phase * math.pi * 2) * 0.42 * u
        wind = 1.7
    elif mode == "run":
        bob = abs(math.sin(phase * math.pi * 2)) * 0.16*u - 0.05*u
        lean, sway = 0.30, math.sin(phase * math.pi * 2) * 0.03 * u
        arm_swing = math.sin(phase * math.pi * 2) * 0.55 * u
        wind = 6.5
    else:
        bob = math.sin(t * 1.7) * 0.016 * u                  # breathing
        lean, sway, arm_swing, wind = 0.02, 0.0, 0.0, 0.55
    lean += lean_extra
    hip = (cx + sway, ground_y - 2.98*u + bob)
    chest = (hip[0] + math.sin(lean) * 1.38*u, hip[1] - math.cos(lean) * 1.38*u)
    neck = (chest[0] + math.sin(lean) * 0.34*u, chest[1] - math.cos(lean) * 0.34*u)
    shoulder_n = (chest[0] + 0.10*u, chest[1] + 0.06*u)
    shoulder_f = (chest[0] - 0.22*u, chest[1] + 0.10*u)
    hip_n = (hip[0] + 0.14*u, hip[1]); hip_f = (hip[0] - 0.16*u, hip[1] + 0.03*u)
    # feet
    if mode in ("walk", "run"):
        fxn, liftn, pitchn = foot_traj(mode, phase % 1.0, u)
        fxf, liftf, pitchf = foot_traj(mode, (phase + 0.5) % 1.0, u)
        ankle_n = (cx + fxn, ground_y - 0.16*u - liftn)
        ankle_f = (cx + fxf, ground_y - 0.16*u - liftf)
    else:  # contrapposto idle: weight on near leg, far foot relaxed
        ankle_n = (cx + 0.30*u, ground_y - 0.16*u); pitchn = 0.0
        ankle_f = (cx - 0.42*u, ground_y - 0.16*u); pitchf = 0.12
        liftn = liftf = 0.0
    # cast shadow
    if shadow:
        sh = Image.new("RGBA", (int(W*SS), int(0.5*u*SS)), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        for ank, lift in ((ankle_n, liftn), (ankle_f, liftf)):
            r = 0.55*u * (1 - clamp(lift / (0.7*u)) * 0.45)
            sd.ellipse([(ank[0]-r)*SS, (0.14*u)*SS, (ank[0]+r*1.25)*SS, (0.30*u)*SS],
                       fill=(0, 0, 0, 130))
        sd.ellipse([(cx-0.85*u)*SS, (0.12*u)*SS, (cx+0.95*u)*SS, (0.32*u)*SS],
                   fill=(0, 0, 0, 90))
        sh = sh.filter(ImageFilter.GaussianBlur(8 * SS))
        y0 = int((ground_y-0.24*u)*SS)
        base = cv.img.crop((0, y0, int(W*SS), y0 + sh.size[1])).convert("RGBA")
        if base.size == sh.size and y0 < cv.img.size[1]:
            cv.img.paste(Image.alpha_composite(base, sh).convert("RGB"), (0, y0))
        cv.d = ImageDraw.Draw(cv.img, "RGBA")
    # far limbs + near leg (coat covers thigh tops)
    draw_leg(cv, hip_f, ankle_f, u, True, pitchf)
    draw_leg(cv, hip_n, ankle_n, u, False, pitchn)
    if far_hand_target:
        wrist_f = far_hand_target
    elif mode == "run":
        wrist_f = (chest[0] - arm_swing, chest[1] + 1.15*u)
    elif mode == "walk":
        wrist_f = (shoulder_f[0] - arm_swing, shoulder_f[1] + 1.78*u)
    else:
        wrist_f = (shoulder_f[0] - 0.18*u, shoulder_f[1] + 1.82*u)
    draw_arm(cv, shoulder_f, wrist_f, u, True, curl=0.45)
    # coat back panel with waving hem (phase-delayed follow-through)
    hem_y = hip[1] + 1.28*u
    wave = (math.sin(t * 3.1) * 0.06 + (0.30 if mode == "run" else 0.10 if mode == "walk" else 0.03)) * u
    hem = []
    for i in range(7):
        k = i / 6
        hem.append((lerp(hip[0]-0.62*u-wave, hip[0]+0.55*u, k),
                    hem_y + math.sin(t*4.2 - k*3.4) * 0.05*u - k*0.10*u))
    coat = [(shoulder_f[0]-0.30*u, shoulder_f[1]-0.12*u), (neck[0]-0.30*u, neck[1]+0.05*u),
            (neck[0]+0.34*u, neck[1]+0.02*u), (shoulder_n[0]+0.34*u, shoulder_n[1]-0.05*u),
            (hip[0]+0.44*u, hip[1]+0.10*u), (hip[0]+0.52*u, hip[1]+0.62*u)] + hem[::-1] + \
           [(hip[0]-0.60*u-wave*0.7, hip[1]+0.50*u), (hip[0]-0.50*u, hip[1]-0.05*u)]
    cv.grad_poly(spline(coat, samples=6), mix(COAT, COAT_HI, .45), COAT_SH, INK, 2.6, diag=0.3)
    # coat fold lines following cloth flow
    for k, fx in enumerate((-0.38, -0.12, 0.30)):
        top = (lerp(neck[0], hip[0], 0.25) + fx*u, lerp(neck[1], hip[1], 0.25))
        mid = (hip[0] + fx*u*1.25 - wave*0.4, hip[1] + 0.85*u)
        bot = (hip[0] + fx*u*1.45 - wave*(0.8-k*0.2), hem_y - 0.12*u + math.sin(t*4.2-k)*0.04*u)
        cv.line(spline([top, mid, bot], False, 10), COAT_SH + (150,), 2.6)
        cv.line(spline([(top[0]+4, top[1]), (mid[0]+4, mid[1]), (bot[0]+4, bot[1])], False, 10),
                COAT_HI + (110,), 1.8)
    cv.line(spline([(shoulder_f[0]-0.28*u, shoulder_f[1]-0.08*u),
                    (hip[0]-0.52*u, hip[1]-0.02*u), (hip[0]-0.62*u-wave*0.7, hip[1]+0.55*u)], False, 10),
            AMBER + (120,), 2.4)  # back rim light
    # shirt + tie in coat opening
    opening = [(neck[0]-0.16*u, neck[1]+0.10*u), (neck[0]+0.30*u, neck[1]+0.08*u),
               (hip[0]+0.34*u, hip[1]+0.75*u), (hip[0]+0.02*u, hip[1]+0.85*u)]
    cv.grad_poly(spline(opening, samples=6), (255, 250, 240), (196, 188, 172), INK, 2.0)
    tie = [(neck[0]+0.08*u, neck[1]+0.12*u), (neck[0]+0.20*u, neck[1]+0.12*u),
           (hip[0]+0.22*u, hip[1]+0.62*u), (hip[0]+0.15*u, hip[1]+0.74*u), (hip[0]+0.09*u, hip[1]+0.60*u)]
    cv.grad_poly(spline(tie, samples=6), mix(TIE, (255, 120, 120), .3), mix(TIE, INK, .4), INK, 1.8)
    # lapels
    lapel = [(neck[0]+0.30*u, neck[1]+0.06*u), (shoulder_n[0]+0.30*u, shoulder_n[1]+0.28*u),
             (hip[0]+0.36*u, hip[1]+0.30*u), (neck[0]+0.16*u, neck[1]+0.55*u)]
    cv.grad_poly(spline(lapel, samples=6), mix(COAT, COAT_HI, .55), COAT, INK, 2.2)
    for i in range(3):  # buttons
        bx, by = hip[0] + 0.40*u, hip[1] - 0.15*u + i * 0.42*u
        cv.ellipse([bx-0.045*u, by-0.045*u, bx+0.045*u, by+0.045*u], AMBER, INK, 1.6)
    belt = [(hip[0]-0.52*u, hip[1]-0.06*u), (hip[0]+0.46*u, hip[1]-0.08*u),
            (hip[0]+0.48*u, hip[1]+0.10*u), (hip[0]-0.54*u, hip[1]+0.12*u)]
    cv.grad_poly(belt, mix(COAT_SH, COAT_HI, .25), COAT_SH, INK, 2.0)
    cv.ellipse([hip[0]+0.30*u, hip[1]-0.03*u, hip[0]+0.44*u, hip[1]+0.07*u], None, AMBER, 2.4)
    cv.line(spline([(shoulder_n[0]-0.05*u, shoulder_n[1]-0.10*u),
                    (shoulder_n[0]+0.30*u, shoulder_n[1]+0.05*u)], False, 8),
            COAT_HI + (170,), 3.2)  # shoulder light
    # pocket (envelope target) on near hip
    pocket = (hip[0] + 0.30*u, hip[1] + 0.62*u)
    flap = [(pocket[0]-0.30*u, pocket[1]), (pocket[0]+0.30*u, pocket[1]),
            (pocket[0]+0.26*u, pocket[1]+0.20*u), (pocket[0]-0.26*u, pocket[1]+0.20*u)]
    cv.grad_poly(flap, mix(COAT, COAT_HI, .3), COAT_SH, INK, 2.2)
    # scarf wrap + simulated tail
    if scarf is not None:
        anchor = (neck[0] - 0.18*u, neck[1] + 0.16*u)
        scarf.step(anchor, u, wind, t)
        scarf.draw(cv, u)
    wrap = [(neck[0]-0.34*u, neck[1]-0.02*u), (neck[0]+0.34*u, neck[1]-0.04*u),
            (neck[0]+0.30*u, neck[1]+0.30*u), (neck[0]-0.28*u, neck[1]+0.32*u)]
    cv.grad_poly(spline(wrap, samples=7), SCARF_HI, SCARF_SH, INK, 2.2)
    cv.line(spline([(neck[0]-0.30*u, neck[1]+0.14*u), (neck[0]+0.32*u, neck[1]+0.12*u)], False, 8),
            SCARF_SH + (160,), 2.6)
    # neck + head (head lag behind body bob)
    head_lag = math.sin(phase * math.pi * 4 - 0.7) * 0.02*u if mode in ("walk", "run") else 0
    neck_top = (neck[0] + 0.04*u, neck[1] - 0.06*u + head_lag)
    draw_neck(cv, neck_top, neck[1] + 0.12*u, u, head_turn)
    draw_head(cv, neck_top, u, nod=nod + lean*0.35, turn=head_turn, blink=blink,
              brow=brow, mouth=mouth, hat_tilt=-0.03)
    # near arm last (acting hand reads on top)
    if hand_target:
        wrist_n = hand_target
    elif mode == "run":
        wrist_n = (chest[0] + arm_swing + 0.25*u, chest[1] + 1.05*u)
    elif mode == "walk":
        wrist_n = (shoulder_n[0] + arm_swing, shoulder_n[1] + 1.78*u)
    else:
        wrist_n = (shoulder_n[0] + 0.30*u, shoulder_n[1] + 1.80*u)
    draw_arm(cv, shoulder_n, wrist_n, u, False, curl=hand_curl, fist=hand_fist)
    return {"u": u, "hip": hip, "chest": chest, "neck": neck, "pocket": pocket,
            "wrist_n": wrist_n, "wrist_f": wrist_f, "shoulder_n": shoulder_n,
            "ankle_n": ankle_n, "ankle_f": ankle_f}

# ---------------- envelope ----------------
def draw_envelope(cv, cx, cy, w, ang, bend=0.0, clip_below=None):
    h = w * 0.62
    ca, sa = math.cos(ang), math.sin(ang)
    def P(x, y):
        y2 = y + bend * h * (x / w) ** 2
        return (cx + x * ca - y2 * sa, cy + x * sa + y2 * ca)
    body = [P(-w/2, -h/2), P(w/2, -h/2), P(w/2, h/2), P(-w/2, h/2)]
    cv.grad_poly(body, (250, 244, 228), (206, 192, 166), INK, 2.4)
    cv.line(spline([P(-w/2, -h/2), P(0, h*0.08), P(w/2, -h/2)], False, 10), (150, 132, 104), 2.4)
    cv.line(spline([P(-w/2, h/2), P(-w*0.12, h*0.02)], False, 8), (170, 152, 122), 2.0)
    cv.line(spline([P(w/2, h/2), P(w*0.12, h*0.02)], False, 8), (170, 152, 122), 2.0)
    sx, sy = P(0, h*0.10)                                     # wax seal
    cv.ellipse([sx-w*0.075, sy-w*0.075, sx+w*0.075, sy+w*0.075], SCARF, INK, 2.0)
    cv.ellipse([sx-w*0.04, sy-w*0.045, sx+w*0.015, sy+w*0.01], SCARF_HI)
    st = [P(w*0.34, -h*0.42), P(w*0.46, -h*0.42), P(w*0.46, -h*0.18), P(w*0.34, -h*0.18)]
    cv.poly(st, (70, 96, 150), INK, 1.6)                      # stamp
    cv.line([P(-w*0.40, h*0.30), P(-w*0.10, h*0.30)], (140, 124, 100), 2.2)
    return P

def grip_over_envelope(cv, P, w, u, wrap=1.0):
    """Fingertips wrapping the top edge + thumb pressing front."""
    for i in range(4):
        x = -w * 0.22 + i * w * 0.14
        top = P(x, -w * 0.34)
        mid = P(x + w*0.015, -w * 0.34 + w * 0.13 * wrap)
        tip = P(x + w*0.035, -w * 0.34 + w * 0.20 * wrap)
        cv.capsule(top, mid, 0.12*u, 0.105*u, SKIN, INK)
        cv.capsule(mid, tip, 0.105*u, 0.09*u, mix(SKIN, SKIN_HI, .25), INK)
        cv.ellipse([tip[0]-0.034*u, tip[1]-0.027*u, tip[0]+0.034*u, tip[1]+0.027*u],
                   (242, 216, 198))
    tb = P(w * 0.42, w * 0.18); tt = P(w * 0.16, w * 0.02)
    cv.capsule(tb, tt, 0.135*u, 0.105*u, SKIN, INK)
    cv.ellipse([tt[0]-0.04*u, tt[1]-0.03*u, tt[0]+0.04*u, tt[1]+0.03*u],
               (242, 216, 198))

# ---------------- background ----------------
_rng = random.Random(23)
BUILDINGS = []
for layer, (base_y, hmin, hmax, col) in enumerate([
        (1500, 500, 1050, (16, 22, 42)), (1560, 380, 820, (12, 17, 34)), (1620, 260, 600, (8, 12, 26))]):
    x = -80
    while x < W + 80:
        bw = _rng.uniform(90, 210); bh = _rng.uniform(hmin, hmax)
        wins = [( _rng.uniform(0.08, 0.9), _rng.uniform(0.06, 0.92),
                  _rng.choice([(255, 196, 92), (140, 220, 255), (255, 150, 90)]),
                  _rng.uniform(0.25, 1.0)) for _ in range(int(bw * bh / 4200))]
        BUILDINGS.append((layer, x, base_y - bh, bw, bh, col, wins))
        x += bw + _rng.uniform(6, 40)

_bg_cache = {}
def draw_bg(cv, t=0.0, scroll=0.0, hotel_l=True):
    key = (int(scroll // 60), hotel_l, int(t * 2) % 4)
    if key in _bg_cache:
        cv.img.paste(_bg_cache[key], (0, 0))
        cv.d = ImageDraw.Draw(cv.img, "RGBA")
        _rain(cv, t)
        return
    _draw_bg_static(cv, t, scroll, hotel_l)
    _bg_cache[key] = cv.img.copy()
    _rain(cv, t)

def _rain(cv, t):
    rng = random.Random(int(t * 8))
    for i in range(50):
        rx, ry = rng.uniform(0, W), rng.uniform(1640, 1890)
        r = rng.uniform(6, 26)
        cv.ellipse([rx-r, ry-r*0.28, rx+r, ry+r*0.28], None, (150, 180, 220, 70), 1.6)
    for layer, (n, ln, alpha, spd) in enumerate([(150, 26, 90, 900), (90, 44, 150, 1300)]):
        rng = random.Random(1000 + layer)
        for i in range(n):
            rx = (rng.uniform(0, W + 200) - (t * spd * 0.22) % (W + 200))
            ry = (rng.uniform(0, Hh) + t * spd) % Hh
            cv.line([(rx, ry), (rx - ln * 0.22, ry + ln)], (170, 200, 235, alpha), 1.7 if layer else 1.2)

def _draw_bg_static(cv, t=0.0, scroll=0.0, hotel_l=True):
    # sky gradient
    yy = np.linspace(0, 1, int(Hh * SS))[:, None]
    sky = (np.array([8, 12, 30]) * (1 - yy) + np.array([26, 30, 58]) * yy).astype(np.uint8)
    cv.img.paste(Image.fromarray(np.repeat(sky[:, None, :], int(W * SS), axis=1)), (0, 0))
    cv.d = ImageDraw.Draw(cv.img, "RGBA")
    # moon + glow
    glow = Image.new("RGBA", cv.img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([(830-150)*SS, (120-150)*SS, (830+150)*SS, (120+150)*SS], fill=(190, 210, 255, 60))
    cv.img.paste(Image.alpha_composite(cv.img.convert("RGBA"),
                 glow.filter(ImageFilter.GaussianBlur(40 * SS))).convert("RGB"), (0, 0))
    cv.d = ImageDraw.Draw(cv.img, "RGBA")
    cv.ellipse([788, 78, 872, 162], (232, 238, 250))
    cv.ellipse([812, 66, 892, 150], (14, 19, 40))
    # buildings with parallax scroll
    for layer, x, y, bw, bh, col, wins in BUILDINGS:
        ox = -((scroll * (0.25 + layer * 0.35)) % (W + 320))
        for xx in (x + ox, x + ox + W + 320):
            if xx + bw < -40 or xx > W + 40: continue
            cv.d.rectangle([xx*SS, y*SS, (xx+bw)*SS, (y+bh)*SS], fill=col)
            cv.line([(xx, y), (xx + bw, y)], mix(col, COAT_HI, .5) + (120,), 2.0)
            for wx, wy, wc, wa in wins:
                if math.sin(t * 0.7 + wx * 40 + wy * 31) > 0.96: continue  # flicker off
                px, py = xx + wx * bw, y + wy * bh
                cv.d.rectangle([px*SS, py*SS, (px+6)*SS, (py+9)*SS],
                               fill=mix(wc, col, 1 - wa))
    # neon signs with glow
    signs = [("HOTEL" if hotel_l else "HOTE", 70, 560, (255, 176, 66), 54),
             ("BAR", 880, 700, (255, 80, 110), 48),
             ("JAZZ", 120, 900, (90, 220, 255), 44),
             ("NOIR", 860, 1020, (170, 130, 255), 44)]
    for s, x, y, col, sz in signs:
        flick = 0.55 + 0.45 * (1 if math.sin(t * 13 + x) > -0.85 else 0.15)
        layer_img = Image.new("RGBA", cv.img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer_img)
        ld.text((x*SS, y*SS), s, font=font(sz * SS), fill=col + (int(255 * flick),))
        cv.img.paste(Image.alpha_composite(cv.img.convert("RGBA"),
                     layer_img.filter(ImageFilter.GaussianBlur(9 * SS))).convert("RGB"), (0, 0))
        cv.d = ImageDraw.Draw(cv.img, "RGBA")
        cv.text((x, y), s, font(sz * SS), mix(col, (255, 255, 255), 0.35) + (int(255 * flick),))
    if not hotel_l:  # the missing L glitches
        cv.text((70 + 4 * 34, 560), "L", font(54 * SS), (255, 176, 66, int(120 + 100 * math.sin(t * 30))))
    # code-city wall text
    if math.sin(t * 1.3) > 0.2:
        cv.text((640, 1330), "delete(girl);", font(30 * SS), (120, 255, 190, 130))
    # street + wet reflections
    cv.d.rectangle([0, 1620*SS, W*SS, Hh*SS], fill=(10, 13, 24))
    cv.line([(0, 1620), (W, 1620)], (60, 74, 110, 160), 2.5)
    rng = random.Random(int(t * 8))
    for s, x, y, col, sz in signs:
        for i in range(26):
            rx = x + rng.uniform(-10, len(s) * sz * 0.62)
            ry = 1640 + rng.uniform(0, 230)
            cv.line([(rx, ry), (rx + rng.uniform(14, 46), ry)], col + (rng.randint(40, 130),), 3.0)
_yy, _xx = np.mgrid[0:Hh, 0:W]
_vig = np.clip(1.12 - np.sqrt(((_xx-W/2)/(W*0.72))**2 + ((_yy-Hh/2)/(Hh*0.62))**2) * 0.42, 0.55, 1.0)
_grain = [np.random.default_rng(i).integers(0, 255, (Hh // 2, W // 2), dtype=np.uint8) for i in range(6)]
def finish_frame(cv, t):
    img = cv.finish()
    arr = np.asarray(img).astype(np.int16)
    g = _grain[int(t * 24) % 6].astype(np.int16)
    g = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)[:Hh, :W]
    arr = np.clip(arr + (g[..., None] - 128) * 0.055, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    # vignette
    vig = _vig
    img = Image.fromarray((np.asarray(img) * vig[..., None]).astype(np.uint8))
    # occasional glitch slice (XSX signature)
    if math.sin(t * 0.9 + 2.0) > 0.985:
        y0 = int((math.sin(t * 7) * 0.5 + 0.5) * Hh * 0.8)
        strip = img.crop((0, y0, W, y0 + 26))
        img.paste(strip, (14, y0))
    return img

# ---------------- front view (sheet) ----------------
def draw_front(cv, cx, ground_y, H, t=0.0):
    u = H / 6.4
    hip = (cx - 0.06*u, ground_y - 2.98*u)
    chest = (cx + 0.05*u, hip[1] - 1.38*u)                     # contrapposto S-curve
    neck = (cx + 0.08*u, chest[1] - 0.34*u)
    sh_l, sh_r = (chest[0]-0.78*u, chest[1]+0.10*u), (chest[0]+0.80*u, chest[1]-0.02*u)
    hip_l, hip_r = (hip[0]-0.34*u, hip[1]), (hip[0]+0.34*u, hip[1]-0.06*u)
    ank_r = (cx + 0.38*u, ground_y - 0.16*u)                  # weight leg
    ank_l = (cx - 0.62*u, ground_y - 0.16*u)                  # relaxed leg
    # shadow
    sh = Image.new("RGBA", cv.img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([(cx-0.9*u)*SS, (ground_y-0.12*u)*SS,
                                (cx+0.95*u)*SS, (ground_y+0.08*u)*SS], fill=(0, 0, 0, 110))
    cv.img.paste(Image.alpha_composite(cv.img.convert("RGBA"),
                 sh.filter(ImageFilter.GaussianBlur(10 * SS))).convert("RGB"), (0, 0))
    cv.d = ImageDraw.Draw(cv.img, "RGBA")
    # legs: weight leg straight, relaxed leg bent with toe turned out
    knee_r = ik(hip_r, ank_r, 1.48*u, 1.44*u, bend=1)
    knee_l = (hip_l[0] - 0.30*u, hip_l[1] + 1.42*u)
    for hip_p, knee, ank, far in ((hip_l, knee_l, ank_l, True), (hip_r, knee_r, ank_r, False)):
        base = mix(TROU, (8, 10, 18), 0.35) if far else TROU
        cv.capsule(hip_p, knee, 0.42*u, 0.31*u, base, INK)
        cv.capsule(knee, ank, 0.30*u, 0.20*u, base, INK)
    draw_shoe(cv, ank_l, 0.10, u, True)
    # front shoe: foreshortened toe toward viewer
    toe = [(ank_r[0]-0.24*u, ank_r[1]-0.10*u), (ank_r[0]+0.24*u, ank_r[1]-0.10*u),
           (ank_r[0]+0.30*u, ground_y-0.02*u), (ank_r[0]-0.30*u, ground_y-0.02*u)]
    cv.grad_poly(spline(toe, samples=7), SHOE_HI, mix(SHOE, INK, .4), INK, 2.2)
    cv.line(spline([(ank_r[0]-0.28*u, ground_y-0.05*u), (ank_r[0]+0.28*u, ground_y-0.05*u)], False, 6),
            (30, 20, 14), 3.4)
    # coat body, tapered, open front
    hem_y = hip[1] + 1.42*u
    coat = [sh_l, (neck[0]-0.30*u, neck[1]), (neck[0]+0.32*u, neck[1]), sh_r,
            (hip[0]+0.72*u, hip[1]+0.6*u), (hip[0]+0.78*u, hem_y), (hip[0]+0.10*u, hem_y+0.06*u),
            (hip[0]-0.55*u, hem_y), (hip[0]-0.74*u, hip[1]+0.55*u)]
    cv.grad_poly(spline(coat, samples=6), mix(COAT, COAT_HI, .45), COAT_SH, INK, 2.6, diag=0.25)
    opening = [(neck[0]-0.26*u, neck[1]+0.08*u), (neck[0]+0.28*u, neck[1]+0.08*u),
               (hip[0]+0.20*u, hip[1]+0.95*u), (hip[0]-0.16*u, hip[1]+0.95*u)]
    cv.grad_poly(spline(opening, samples=6), (255, 250, 240), (196, 188, 172), INK, 2.0)
    tie = [(neck[0]-0.07*u, neck[1]+0.10*u), (neck[0]+0.09*u, neck[1]+0.10*u),
           (hip[0]+0.10*u, hip[1]+0.70*u), (hip[0]+0.01*u, hip[1]+0.84*u), (hip[0]-0.08*u, hip[1]+0.68*u)]
    cv.grad_poly(spline(tie, samples=6), mix(TIE, (255, 120, 120), .3), mix(TIE, INK, .4), INK, 1.8)
    for side in (-1, 1):  # lapels + folds
        lap = [(neck[0]+side*0.28*u, neck[1]+0.05*u), (neck[0]+side*0.62*u, chest[1]+0.42*u),
               (hip[0]+side*0.30*u, hip[1]+0.25*u), (neck[0]+side*0.14*u, neck[1]+0.60*u)]
        cv.grad_poly(spline(lap, samples=6), mix(COAT, COAT_HI, .55), COAT, INK, 2.2)
        cv.line(spline([(hip[0]+side*0.55*u, hip[1]+0.3*u), (hip[0]+side*0.66*u, hem_y-0.15*u)], False, 10),
                COAT_SH + (150,), 2.6)
    # arms: left relaxed, right hand in pocket
    draw_arm(cv, sh_l, (sh_l[0]-0.28*u, sh_l[1]+1.84*u), u, True, curl=0.35)
    pocket = (hip[0] + 0.52*u, hip[1] + 0.55*u)
    flap = [(pocket[0]-0.28*u, pocket[1]), (pocket[0]+0.28*u, pocket[1]),
            (pocket[0]+0.24*u, pocket[1]+0.19*u), (pocket[0]-0.24*u, pocket[1]+0.19*u)]
    cv.grad_poly(flap, mix(COAT, COAT_HI, .3), COAT_SH, INK, 2.2)
    elbow = (sh_r[0] + 0.34*u, sh_r[1] + 1.08*u)
    cv.capsule(sh_r, elbow, 0.31*u, 0.25*u, COAT, INK)
    cv.capsule(elbow, (pocket[0]+0.05*u, pocket[1]-0.05*u), 0.24*u, 0.20*u, COAT, INK)
    # scarf wrap + neck + three-quarter head
    wrap = [(neck[0]-0.36*u, neck[1]-0.04*u), (neck[0]+0.38*u, neck[1]-0.06*u),
            (neck[0]+0.32*u, neck[1]+0.30*u), (neck[0]-0.30*u, neck[1]+0.32*u)]
    cv.grad_poly(spline(wrap, samples=7), SCARF_HI, SCARF_SH, INK, 2.2)
    tail = [(neck[0]-0.30*u, neck[1]+0.25*u), (neck[0]-0.52*u, neck[1]+0.85*u),
            (neck[0]-0.38*u, neck[1]+1.35*u), (neck[0]-0.16*u, neck[1]+0.80*u)]
    cv.grad_poly(spline(tail, samples=7), SCARF, SCARF_SH, INK, 2.2)
    neck_top = (neck[0] + 0.02*u, neck[1] - 0.06*u)
    draw_neck(cv, neck_top, neck[1] + 0.10*u, u, 0.65)
    draw_head(cv, neck_top, u, nod=0.03, turn=0.65, brow=0.2, mouth=0.15)

# ---------------- sheet ----------------
def make_sheet(path):
    cv = Canvas(1800, 2420, (9, 12, 24))
    cv.text((60, 46), "XSX STUDIO DETECTIVE — RIG V3", font(58 * SS), (240, 238, 232))
    cv.text((62, 122), "painterly planes · ink weight · simulated scarf · Williams gait · hand acting",
            font(30 * SS, False), (150, 165, 200))
    scarf = Scarf()
    for i in range(90):  # settle scarf sim
        scarf.step((300, 700), 1080/6.4, 0.55, i/30)
    draw_detective(cv, 330, 1420, 1080, "idle", t=1.2, scarf=scarf, head_turn=0.08)
    draw_front(cv, 900, 1420, 1080)
    # face three-quarter + profile closeups
    draw_neck(cv, (1470, 560), 640, 330, 0.65)
    draw_head(cv, (1470, 560), 330, turn=0.65, brow=0.3, mouth=0.2)
    cv.text((1240, 640), "FACE 3/4", font(36 * SS), AMBER)
    draw_neck(cv, (1470, 1010), 1090, 330, 0.0)
    draw_head(cv, (1470, 1010), 330, turn=0.0, brow=-0.2)
    cv.text((1300, 1150), "FACE PROFILE", font(36 * SS), AMBER)
    for txt, x in (("PROFILE", 240), ("FRONT", 830)):
        cv.text((x, 1460), txt, font(38 * SS), AMBER)
    # hands row
    u = 190
    draw_hand(cv, (180, 1620), math.pi/2 - 0.25, u, curl=0.18)
    cv.text((110, 1830), "HAND", font(34 * SS), AMBER)
    draw_hand(cv, (480, 1620), math.pi/2 - 0.15, u, fist=True)
    cv.text((420, 1830), "FIST", font(34 * SS), AMBER)
    P = draw_envelope(cv, 800, 1700, 300, -0.12, bend=0.25)
    grip_over_envelope(cv, P, 300, u, 1.0)
    cv.text((700, 1830), "GRIP", font(34 * SS), AMBER)
    # shoes row
    for i, (pitch, label) in enumerate(((-0.32, "HEEL STRIKE"), (0.0, "FLAT"), (0.62, "TOE-OFF"))):
        draw_shoe(cv, (1120 + i * 230, 1700), pitch, 190)
        cv.text((1040 + i * 230, 1830), label, font(30 * SS), (190, 200, 225))
    # walk poses
    cv.line([(60, 1920), (1740, 1920)], (70, 84, 120), 2.5)
    cv.text((60, 1946), "WALK — CONTACT / DOWN / PASSING / UP  (Williams)", font(36 * SS), (240, 238, 232))
    for i, ph in enumerate((0.0, 0.14, 0.30, 0.44)):
        s2 = Scarf()
        for j in range(60):
            s2.step((260 + i*440, 2120), 330/6.4, 1.7, j/30)
        draw_detective(cv, 260 + i * 440, 2360, 330, "walk", phase=ph, t=ph * 2, scarf=s2, shadow=False)
    img = cv.finish()
    img.save(path)
    return path

# ---------------- video timeline ----------------
DUR = 20.0
def frame(t, scarf):
    cv = Canvas()
    # section plan
    if t < 3.2:      label, sub = "IDLE", "breathing · blink · head turn"
    elif t < 8.2:    label, sub = "WALK", "contact · down · passing · up"
    elif t < 14.2:   label, sub = "HAND ACTING", "envelope to pocket"
    elif t < 18.0:   label, sub = "RUN", "gripping the letter"
    else:            label, sub = "FACE · FIST", "expression closeup"
    hotel_l = not (10.5 < t < 13.5)
    scroll = 0
    if 3.2 <= t < 8.2: scroll = (t - 3.2) * 260
    if 14.2 <= t < 18.0: scroll = 1300 + (t - 14.2) * 620
    draw_bg(cv, t, scroll, hotel_l)
    blink = 1.0 if (t % 3.7) > 3.55 else 0.0
    if t < 3.2:
        turn = ease(clamp((t - 0.7) / 1.3)) * 0.75
        draw_detective(cv, 540, 1660, 1180, "idle", t=t, scarf=scarf,
                       head_turn=turn, blink=blink, brow=0.25, mouth=0.1)
    elif t < 8.2:
        ph = (t - 3.2) / 1.05
        draw_detective(cv, 540, 1660, 1180, "walk", phase=ph, t=t, scarf=scarf, blink=blink)
    elif t < 14.2:
        # envelope acting, slower to read: reach/grip/lift/to pocket/insert/withdraw/pat
        k = (t - 8.2) / 6.0
        H = 1420; u = H / 6.4; ground = 1980
        # hand path keyframes (relative cx, ground)
        keys = [(0.00, (0.82, -3.38)), (0.16, (1.22, -3.18)), (0.30, (1.28, -3.16)),
                (0.46, (0.98, -3.48)), (0.62, (0.60, -3.18)), (0.74, (0.50, -2.92)),
                (0.84, (0.82, -3.32)), (0.92, (0.58, -3.02)), (1.00, (0.70, -3.46))]
        def key_at(kk):
            for i in range(len(keys) - 1):
                if keys[i][0] <= kk <= keys[i+1][0]:
                    f = ease((kk - keys[i][0]) / (keys[i+1][0] - keys[i][0]))
                    return (lerp(keys[i][1][0], keys[i+1][1][0], f),
                            lerp(keys[i][1][1], keys[i+1][1][1], f))
            return keys[-1][1]
        hx, hy = key_at(k)
        hand = (540 + hx * u, ground + hy * u)
        curl = 0.25 + ease(clamp((k - 0.16) / 0.14)) * 0.75 if k < 0.74 else 0.3
        joints = draw_detective(cv, 540, ground, H, "idle", t=t, scarf=scarf,
                                head_turn=0.15, nod=0.10, blink=blink,
                                hand_target=hand, hand_curl=curl)
        pocket = joints["pocket"]
        if k < 0.16:      # envelope resting on ledge, hand reaching
            P = draw_envelope(cv, 540 + 1.58*u, ground - 3.12*u, 1.28*u, -0.10)
            cv.line([(540+0.9*u, ground-2.95*u), (1080, ground-2.95*u)], (70, 84, 120), 5)
        elif k < 0.74:    # carried, bending under grip
            bend = 0.35 * math.sin(clamp((k-0.3)/0.32) * math.pi)
            P = draw_envelope(cv, hand[0] + 0.34*u, hand[1] + 0.34*u, 1.28*u,
                              -0.10 + bend * 0.25, bend=bend)
            grip_over_envelope(cv, P, 1.28*u, u, ease(clamp((k-0.16)/0.14)))
        elif k < 0.84:    # sliding into pocket, envelope sinks behind flap
            sink = ease((k - 0.74) / 0.10)
            P = draw_envelope(cv, pocket[0] + 0.1*u, pocket[1] - 0.55*u + sink * 0.85*u,
                              1.28*u, -0.06)
            flap = [(pocket[0]-0.32*u, pocket[1]), (pocket[0]+0.32*u, pocket[1]),
                    (pocket[0]+0.27*u, pocket[1]+0.22*u), (pocket[0]-0.27*u, pocket[1]+0.22*u)]
            cv.grad_poly(flap, mix(COAT, COAT_HI, .35), COAT_SH, INK, 2.2)
    elif t < 18.0:
        ph = (t - 14.2) / 0.62
        H = 1180; u = H / 6.4
        joints = draw_detective(cv, 500, 1660, H, "run", phase=ph, t=t, scarf=scarf,
                                blink=blink, brow=-0.3, hand_curl=0.95)
        w = joints["wrist_n"]
        P = draw_envelope(cv, w[0] + 0.42*u, w[1] + 0.30*u, 1.25*u, -0.28)
        grip_over_envelope(cv, P, 1.25*u, u, 1.0)
    else:
        k = (t - 18.0) / 2.0
        H = 1560; u = H / 6.4
        fist = k < 0.55
        hand = (720, 1080 + math.sin(k * math.pi) * -50)
        draw_detective(cv, 430, 2050, H, "idle", t=t, scarf=scarf, head_turn=0.55,
                       blink=blink, brow=0.5, mouth=0.25,
                       hand_target=hand, hand_curl=0.2 if not fist else 1.0, hand_fist=fist)
    cv.text((48, 52), "DETECTIVE RIG TEST V3", font(40 * SS), (240, 238, 232))
    cv.text((50, 104), label + "  ·  " + sub, font(30 * SS), AMBER)
    return finish_frame(cv, t)

def make_video(path, fps=30):
    scarf = Scarf()
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{Hh}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17", "-preset", "medium",
         "-movflags", "+faststart", path], stdin=subprocess.PIPE)
    n = int(DUR * fps)
    for i in range(n):
        img = frame(i / fps, scarf)
        proc.stdin.write(np.asarray(img).tobytes())
        if i % 60 == 0: print(f"frame {i}/{n}", flush=True)
    proc.stdin.close(); proc.wait()
    print("done", path)

if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    if len(sys.argv) > 1 and sys.argv[1] == "sheet":
        print(make_sheet(os.path.join(here, "detective-character-sheet-v2.png")))
    elif len(sys.argv) > 1 and sys.argv[1] == "frames":
        scarf = Scarf()
        for t in [float(x) for x in sys.argv[2:]]:
            # warm scarf sim up to t
            tt = 0.0
            while tt < t:
                frame(tt, scarf); tt += 1/30
            frame(t, scarf).save(f"/tmp/rigv2/key_{t}.png")
            print("saved", t)
    else:
        make_video(os.path.join(here, "detective-rig-test-v2.mp4"))
