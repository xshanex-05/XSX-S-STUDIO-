"""Layered noir city (Phase 6 integration).

Three parallax plates built once, cropped with different offsets per
frame so the street scrolls at stance-foot speed while the skyline
barely moves:

  far   sky gradient, moon, distant towers, HOTEL / BAR / JAZZ neon
        (flicker is a glow overlay sampled per frame, signs are baked)
  mid   nearer Deco buildings with cornices, fire escapes, lit
        shopfronts, street lamps, and the elevated train track
  ground wet asphalt with broken reflection streaks (scrolls 1:1)

Dynamic per frame: elevated train crossing against the walk, flying
cars with light trails, two sweeping searchlight cones, lamp breath
glow, neon flicker glow.  Everything procedural PIL geometry; the
Phase 5 plate was one flat skyline of confetti windows, which is why
the figure read as a cut-out in front of wallpaper.
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

PLATE_W = 3600
PLATE_H = 1920
HORIZON = 1732          # street surface line in frame space
TRACK_Y = 640           # elevated track deck

_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

NEON = {
    "HOTEL": (255, 92, 96),
    "BAR": (255, 176, 84),
    "JAZZ": (96, 216, 255),
}


def _font(size):
    return ImageFont.truetype(_FONT, size)


def _sky(width, height):
    img = Image.new("RGB", (width, height), (8, 13, 26))
    d = ImageDraw.Draw(img)
    stops = [(0.0, (5, 8, 20)), (0.34, (10, 18, 38)),
             (0.62, (20, 30, 54)), (0.82, (34, 38, 58)),
             (1.0, (26, 26, 40))]
    for y in range(height):
        f = y / height
        for (f0, c0), (f1, c1) in zip(stops, stops[1:]):
            if f0 <= f <= f1:
                u = (f - f0) / max(f1 - f0, 1e-9)
                col = tuple(int(c0[i] + (c1[i] - c0[i]) * u)
                            for i in range(3))
                break
        d.line([0, y, width, y], fill=col)
    # amber city-glow wash low on the right, cyan wash left
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([width * 0.45, height * 0.30, width * 1.25, height * 1.05],
               fill=(255, 150, 70, 34))
    gd.ellipse([-width * 0.35, height * 0.05, width * 0.45, height * 0.75],
               fill=(60, 140, 210, 26))
    img = Image.alpha_composite(img.convert("RGBA"),
                                glow.filter(ImageFilter.GaussianBlur(180)))
    # moon + halo: small, high, veiled -- a big striped disc read as
    # a logo in the first Phase 6 preview, not as sky.  Drawn on an
    # overlay: PIL direct drawing REPLACES alpha instead of blending,
    # so translucent shapes on the opaque sky punch holes that show
    # as full-bright discs after convert("RGB").
    moon_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(moon_layer)
    mx, my, mr = width * 0.13, 150, 30
    d.ellipse([mx - 78, my - 78, mx + 78, my + 78],
              fill=(190, 210, 238, 26))
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr],
              fill=(206, 219, 238, 215))
    d.ellipse([mx - mr * 0.2, my - mr * 1.02, mx + mr * 1.3,
               my + mr * 0.85], fill=(14, 22, 42, 74))
    img.alpha_composite(moon_layer.filter(ImageFilter.GaussianBlur(6)))
    return img


def _windows(d, x, y, w, h, r, lit=0.30, cell=(26, 38), warm_bias=0.72,
             overlay=None):
    if overlay is not None:
        layer = Image.new("RGBA", overlay.size, (0, 0, 0, 0))
        _windows(ImageDraw.Draw(layer), x, y, w, h, r, lit, cell,
                 warm_bias)
        overlay.alpha_composite(layer)
        return
    cols = max(1, int(w // cell[0]))
    rows = max(1, int(h // cell[1]))
    for cx in range(cols):
        for cy in range(rows):
            if r.random() > lit:
                continue
            wx = x + 9 + cx * cell[0]
            wy = y + 12 + cy * cell[1]
            warm = r.random() < warm_bias
            base = (255, 196, 128) if warm else (150, 205, 240)
            a = r.randint(30, 118)
            d.rectangle([wx, wy, wx + 9, wy + 14], fill=base + (a,))
            if r.random() < 0.35:      # half-blind
                d.rectangle([wx, wy, wx + 9, wy + 6],
                            fill=(8, 12, 22, 150))


def _neon_baked(img, text, centre, size, colour, vertical=False):
    """Bake a neon sign into a plate; flicker glow is added per frame
    from SIGN_SPOTS so the lettering itself never has to redraw."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    font = _font(size)
    if vertical:
        step = size * 1.12
        spots = [(centre[0], centre[1] - step * (len(text) - 1) / 2
                  + i * step) for i in range(len(text))]
        items = list(zip(text, spots))
    else:
        items = [(text, centre)]
    for blur, alpha in ((26, 70), (12, 110), (4, 150), (0, 242)):
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for s, pos in items:
            gd.text(pos, s, font=font, anchor="mm",
                    fill=colour + (alpha,))
        if blur:
            glow = glow.filter(ImageFilter.GaussianBlur(blur))
        layer.alpha_composite(glow)
    img.alpha_composite(layer)
    return centre


# sign centres in far-plate space, for per-frame flicker glow
SIGN_SPOTS = []


def _far_plate():
    img = _sky(PLATE_W, PLATE_H)
    d = ImageDraw.Draw(img, "RGBA")
    r = random.Random(41)
    # distant towers: two depth rows, varied crowns
    for row, (base_y, tone, lit) in enumerate(
            ((HORIZON, (13, 20, 36), 0.14), (HORIZON, (17, 26, 46), 0.18))):
        x = -80 + row * 190
        while x < PLATE_W + 80:
            w = r.uniform(190, 380)
            h = r.uniform(620, 1380) * (0.82 if row == 0 else 1.0)
            top = base_y - h
            d.rectangle([x, top, x + w, base_y], fill=tone + (255,))
            crown = r.random()
            if crown < 0.4:            # stepped Deco crown
                d.rectangle([x + w * 0.18, top - 54, x + w * 0.82, top],
                            fill=tone + (255,))
                d.rectangle([x + w * 0.34, top - 104, x + w * 0.66,
                             top - 54], fill=tone + (255,))
                d.line([x + w / 2, top - 104, x + w / 2, top - 168],
                       fill=tone + (255,), width=5)
                d.ellipse([x + w / 2 - 5, top - 176, x + w / 2 + 5,
                           top - 166], fill=(255, 80, 80, 200))
            elif crown < 0.62:         # water tower
                tx = x + w * r.uniform(0.25, 0.65)
                d.polygon([(tx - 34, top - 88), (tx + 34, top - 88),
                           (tx + 26, top - 26), (tx - 26, top - 26)],
                          fill=tone + (255,))
                d.polygon([(tx - 40, top - 88), (tx, top - 122),
                           (tx + 40, top - 88)], fill=tone + (255,))
                for lx in (-24, 24):
                    d.line([tx + lx, top - 26, tx + lx * 1.3, top],
                           fill=tone + (255,), width=5)
            elif crown < 0.8:          # antenna + beacon
                ax = x + w * r.uniform(0.3, 0.7)
                d.line([ax, top, ax, top - r.uniform(70, 150)],
                       fill=tone + (255,), width=4)
                d.ellipse([ax - 4, top - 156, ax + 4, top - 148],
                          fill=(255, 80, 80, 170))
            _windows(d, x, top + 16, w, h - 30, r, lit=lit, overlay=img)
            d = ImageDraw.Draw(img, "RGBA")
            x += w + r.uniform(14, 70)
    # neon signs on the far towers (kept clear of frame centre band
    # where the detective walks: signs sit high or to the sides)
    # sign x positions are chosen against the far-plate crop travel
    # (offset 240 -> ~570 over the film): BAR starts frame-left, HOTEL
    # frame-right, JAZZ enters late for the walk-away/hero beat.
    SIGN_SPOTS.clear()
    SIGN_SPOTS.append(("BAR", _neon_baked(
        img, "BAR", (640, 400), 84, NEON["BAR"]), NEON["BAR"], 230))
    SIGN_SPOTS.append(("HOTEL", _neon_baked(
        img, "HOTEL", (1180, 540), 68, NEON["HOTEL"], vertical=True),
        NEON["HOTEL"], 280))
    SIGN_SPOTS.append(("JAZZ", _neon_baked(
        img, "JAZZ", (1580, 460), 82, NEON["JAZZ"]), NEON["JAZZ"], 250))
    # fog band at the tower bases
    fog = Image.new("RGBA", (PLATE_W, PLATE_H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fog)
    fd.rectangle([0, HORIZON - 330, PLATE_W, HORIZON],
                 fill=(30, 44, 68, 66))
    img.alpha_composite(fog.filter(ImageFilter.GaussianBlur(70)))
    return img.convert("RGB")


def _mid_plate():
    img = Image.new("RGBA", (PLATE_W, PLATE_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    r = random.Random(97)
    tone = (10, 16, 29)
    x = -60
    lamps = []
    while x < PLATE_W + 60:
        w = r.uniform(330, 560)
        top = r.uniform(760, 1080)
        d.rectangle([x, top, x + w, HORIZON], fill=tone + (255,))
        # cornice + parapet
        d.rectangle([x - 8, top - 16, x + w + 8, top + 6],
                    fill=(14, 22, 38, 255))
        d.line([x - 8, top - 16, x + w + 8, top - 16],
               fill=(255, 196, 128, 46), width=3)
        _windows(d, x + 14, top + 26, w - 28, HORIZON - top - 330, r,
                 lit=0.22, cell=(44, 62))
        # fire escape on some buildings
        if r.random() < 0.55:
            fx = x + w * r.uniform(0.15, 0.55)
            fy = top + 120
            while fy < HORIZON - 380:
                d.line([fx, fy, fx + 150, fy], fill=(5, 8, 15, 230),
                       width=6)
                for rx in range(0, 151, 25):
                    d.line([fx + rx, fy, fx + rx, fy - 34],
                           fill=(5, 8, 15, 200), width=3)
                d.line([fx + 12, fy, fx + 138, fy + 96],
                       fill=(5, 8, 15, 200), width=5)
                fy += 96
        # shopfront: warm glass, mullions, awning -- street level life
        sy = HORIZON - 214
        sw = w * r.uniform(0.55, 0.8)
        sx = x + (w - sw) / 2
        glow = Image.new("RGBA", (PLATE_W, PLATE_H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.rectangle([sx - 26, sy - 26, sx + sw + 26, HORIZON],
                     fill=(255, 170, 90, 26))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(34)))
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle([sx, sy, sx + sw, HORIZON], fill=(88, 58, 34, 255))
        closed = r.random() < 0.30
        glass = (38, 48, 66) if closed else (140, 90, 52)
        d.rectangle([sx + 8, sy + 10, sx + sw - 8, HORIZON - 6],
                    fill=glass + (255,))
        # interior silhouettes: counter, shelves, a seated figure blob
        d.rectangle([sx + 14, HORIZON - 92, sx + sw - 14, HORIZON - 6],
                    fill=(70, 42, 26, 255))
        for k in range(3):
            d.rectangle([sx + 22, sy + 42 + k * 40, sx + sw * 0.52,
                         sy + 50 + k * 40], fill=(84, 50, 30, 220))
        fx2 = sx + sw * r.uniform(0.62, 0.8)
        d.ellipse([fx2 - 17, HORIZON - 168, fx2 + 17, HORIZON - 134],
                  fill=(52, 32, 22, 255))
        d.polygon([(fx2 - 30, HORIZON - 84), (fx2 + 30, HORIZON - 84),
                   (fx2 + 18, HORIZON - 140), (fx2 - 18, HORIZON - 140)],
                  fill=(52, 32, 22, 255))
        for mx in range(int(sx) + 44, int(sx + sw) - 20, 64):
            d.line([mx, sy + 8, mx, HORIZON - 4], fill=(40, 26, 18, 255),
                   width=7)
        d.line([sx, sy + 8, sx + sw, sy + 8], fill=(40, 26, 18, 255),
               width=8)
        # awning with scalloped edge
        d.polygon([(sx - 16, sy - 6), (sx + sw + 16, sy - 6),
                   (sx + sw + 30, sy + 40), (sx - 30, sy + 40)],
                  fill=(76, 26, 33, 255))
        for ax in range(int(sx) - 24, int(sx + sw) + 24, 36):
            d.pieslice([ax, sy + 26, ax + 36, sy + 56], 0, 180,
                       fill=(76, 26, 33, 255))
        d.line([sx - 16, sy - 6, sx + sw + 16, sy - 6],
               fill=(255, 196, 128, 90), width=3)
        lamps.append(x + w + r.uniform(30, 90))
        x += w + r.uniform(26, 90)
    # elevated train track: deck, girders, pillars (train is dynamic)
    d.rectangle([0, TRACK_Y, PLATE_W, TRACK_Y + 26], fill=(7, 11, 20, 255))
    d.line([0, TRACK_Y, PLATE_W, TRACK_Y], fill=(120, 150, 190, 90),
           width=3)
    d.line([0, TRACK_Y + 26, PLATE_W, TRACK_Y + 26],
           fill=(255, 196, 128, 34), width=3)
    for gx in range(0, PLATE_W, 120):
        d.line([gx, TRACK_Y + 26, gx + 60, TRACK_Y + 74],
               fill=(7, 11, 20, 220), width=7)
        d.line([gx + 60, TRACK_Y + 26, gx, TRACK_Y + 74],
               fill=(7, 11, 20, 180), width=6)
    d.line([0, TRACK_Y + 74, PLATE_W, TRACK_Y + 74],
           fill=(7, 11, 20, 230), width=8)
    for px in range(180, PLATE_W, 620):
        d.rectangle([px - 12, TRACK_Y + 74, px + 12, HORIZON],
                    fill=(8, 13, 24, 242))
        d.line([px - 17, TRACK_Y + 74, px - 17, HORIZON],
               fill=(110, 160, 210, 52), width=3)
        d.polygon([(px - 34, TRACK_Y + 74), (px + 34, TRACK_Y + 74),
                   (px + 12, TRACK_Y + 140), (px - 12, TRACK_Y + 140)],
                  fill=(8, 13, 24, 255))
    # street lamps (heads dynamic-glow in composite; poles baked)
    lamp_spots = []
    for lx in lamps[::2]:
        if lx > PLATE_W - 60:
            continue
        hy = 470
        d.line([lx, HORIZON, lx, hy + 26], fill=(6, 10, 18, 255), width=11)
        d.line([lx, hy + 26, lx - 96, hy + 8], fill=(6, 10, 18, 255),
               width=9)
        d.polygon([(lx - 128, hy + 16), (lx - 64, hy + 16),
                   (lx - 80, hy - 14), (lx - 112, hy - 14)],
                  fill=(6, 10, 18, 255))
        lamp_spots.append((lx - 96, hy + 20))
    img.info["lamps"] = lamp_spots
    return img


def _ground_plate():
    h = PLATE_H - HORIZON
    img = Image.new("RGBA", (PLATE_W, h), (0, 0, 0, 255))
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(h):
        f = y / h
        col = (int(13 - 6 * f), int(19 - 8 * f), int(32 - 13 * f))
        d.line([0, y, PLATE_W, y], fill=col + (255,))
    d.line([0, 1, PLATE_W, 1], fill=(255, 205, 150, 110), width=3)
    d.line([0, 7, PLATE_W, 7], fill=(140, 190, 230, 36), width=2)
    r = random.Random(123)
    streaks = Image.new("RGBA", (PLATE_W, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(streaks)
    # broken horizontal reflection streaks, longer nearer the viewer
    for _ in range(340):
        x = r.uniform(0, PLATE_W)
        y = r.uniform(8, h - 8)
        f = y / h
        ln = r.uniform(16, 130) * (0.35 + f)
        col = r.choice([(255, 196, 128), (255, 220, 168), (110, 210, 255),
                        (255, 110, 110), (196, 60, 72)])
        d.line([x, y, x + ln, y], fill=col + (r.randint(14, 66),),
               width=2 if f < 0.5 else 3)
    # vertical neon smears under where signs reflect
    for sx, col in ((1180, NEON["HOTEL"]), (640, NEON["BAR"]),
                    (1580, NEON["JAZZ"])):
        for _ in range(46):
            x = sx + r.gauss(0, 90)
            y = r.uniform(6, h * 0.8)
            ln = r.uniform(10, 54) * (0.4 + y / h)
            d.line([x, y, x + ln, y], fill=col + (r.randint(20, 70),),
                   width=3)
    # puddle ellipses catching sky light
    for _ in range(26):
        x, y = r.uniform(0, PLATE_W), r.uniform(24, h - 16)
        rw = r.uniform(50, 190)
        d.ellipse([x - rw, y - rw * 0.10, x + rw, y + rw * 0.10],
                  fill=(90, 130, 180, r.randint(12, 30)))
    img.alpha_composite(streaks)
    img.putalpha(255)
    return img


class City:
    """Parallax noir city: build plates once, composite per frame."""

    def __init__(self):
        self.far = _far_plate()
        self.mid = _mid_plate()
        self.lamps = self.mid.info.get("lamps", [])
        self.ground = _ground_plate()
        self._cone = self._make_cone()
        self._glow = self._make_glow()
        self._cone_cache = {}
        # pre-blurred lamp cone + train beam sprites (per-frame blur
        # of these was a top film-render cost)
        cone = Image.new("RGBA", (640, HORIZON + 40 - 490), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cone)
        cd.polygon([(320, 0), (20, cone.height), (530, cone.height)],
                   fill=(255, 196, 128, 20))
        self._lamp_cone = cone.filter(ImageFilter.GaussianBlur(26))
        beam = Image.new("RGBA", (470, 260), (0, 0, 0, 0))
        bd = ImageDraw.Draw(beam)
        bd.polygon([(460, 130), (10, 30), (10, 230)],
                   fill=(255, 226, 170, 34))
        self._beam = beam.filter(ImageFilter.GaussianBlur(22))

    @staticmethod
    def _make_cone():
        # soft searchlight cone sprite, apex at top-centre
        s = 900
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i in range(28):
            f = i / 28
            half = 30 + f * 300
            y = f * s
            d.line([s / 2 - half, y, s / 2 + half, y],
                   fill=(190, 220, 250, int(26 * (1 - f) + 4)), width=34)
        return img.filter(ImageFilter.GaussianBlur(26))

    @staticmethod
    def _make_glow():
        s = 256
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for rad in range(126, 0, -6):
            a = int(120 * (1 - rad / 128) ** 1.8)
            d.ellipse([128 - rad, 128 - rad, 128 + rad, 128 + rad],
                      fill=(255, 255, 255, a))
        return img

    def _tinted_glow(self, colour, size, alpha):
        g = self._glow.resize((size, size), Image.BILINEAR)
        solid = Image.new("RGBA", (size, size), colour + (255,))
        solid.putalpha(g.split()[3].point(lambda a: int(a * alpha)))
        return solid

    def _crop(self, plate, offset, width, height):
        max_off = max(plate.width - width, 0)
        ox = int(min(max(offset, 0), max_off))
        return plate.crop((ox, 0, ox + width, height)), ox

    def composite(self, width, height, scroll, t, train=True):
        """scroll = ground-plane px travelled; t = film seconds."""
        far, far_ox = self._crop(self.far, 240 + scroll * 0.16,
                                 width, height)
        frame = far.convert("RGBA")
        # searchlights sweeping from far rooftops (behind mid layer)
        for i, (bx, phase, speed) in enumerate(
                ((150, 0.0, 0.21), (width - 130, 2.4, 0.16))):
            ang = round(math.sin(t * speed * math.tau + phase) * 17) * 2
            cone = self._cone_cache.get(ang)
            if cone is None:
                cone = self._cone.rotate(ang, resample=Image.BILINEAR,
                                         center=(450, 30))
                self._cone_cache[ang] = cone
            frame.alpha_composite(cone, (int(bx - 450), 120))
            frame.alpha_composite(
                self._tinted_glow((200, 226, 252), 90, 0.8),
                (int(bx - 45), 105))
        # flying cars: light capsules with trails, two lanes (overlay:
        # translucent trails drawn directly would punch frame alpha)
        car_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        d = ImageDraw.Draw(car_layer)
        for lane, (ly, speed, col) in enumerate(
                ((238, 560, (255, 214, 160)), (312, -430, (140, 220, 255)),
                 (182, 720, (255, 140, 140)))):
            period = width + 900
            x = ((t * speed + lane * 733) % period) - 450
            direction = 1 if speed > 0 else -1
            for k in range(6):
                tx = x - direction * k * 20
                a = int(74 * (1 - k / 6))
                d.line([tx, ly, tx - direction * 30, ly],
                       fill=col + (a,), width=max(2, 7 - k // 2))
            d.rounded_rectangle([x - 34, ly - 8, x + 34, ly + 8],
                                radius=8, fill=(16, 24, 40, 235))
            d.rounded_rectangle([x - 16, ly - 13, x + 18, ly - 4],
                                radius=6, fill=(30, 44, 66, 235))
            hx = x + direction * 36
            d.ellipse([hx - 7, ly - 5, hx + 7, ly + 5],
                      fill=col + (255,))
            d.ellipse([x - direction * 38 - 5, ly - 4,
                       x - direction * 38 + 5, ly + 4],
                      fill=(255, 70, 70, 230))
        frame.alpha_composite(car_layer)
        # neon flicker glow over baked signs
        for name, (sx, sy), col, rad in SIGN_SPOTS:
            fx = sx - far_ox
            if -rad < fx < width + rad:
                flick = 0.82 + 0.18 * math.sin(t * 23 + sx)
                if name == "BAR" and (t % 3.7) > 3.55:
                    flick = 0.25          # BAR buzzes out briefly
                frame.alpha_composite(
                    self._tinted_glow(col, rad, 0.34 * flick),
                    (int(fx - rad / 2), int(sy - rad / 2)))
        mid, mid_ox = self._crop(self.mid, 300 + scroll * 0.48,
                                 width, height)
        frame.alpha_composite(mid)
        # elevated train crossing against the walk (right to left)
        if train:
            self._draw_train(frame, t, mid_ox)
        # lamp breath glow
        for i, (lx, ly) in enumerate(self.lamps):
            fx = lx - mid_ox
            if -160 < fx < width + 160:
                breath = 0.86 + 0.14 * math.sin(t * 1.7 + i * 2.1)
                frame.alpha_composite(
                    self._tinted_glow((255, 205, 140), 300, 0.55 * breath),
                    (int(fx - 150), int(ly - 150)))
                dd = ImageDraw.Draw(frame, "RGBA")
                dd.ellipse([fx - 11, ly - 11, fx + 11, ly + 11],
                           fill=(255, 234, 196, 255))
                frame.alpha_composite(self._lamp_cone,
                                      (int(fx - 320), int(ly)))
        # wet ground, scrolling 1:1 with the stance feet
        ground, _ = self._crop(self.ground, 260 + scroll,
                               width, PLATE_H - HORIZON)
        frame.alpha_composite(ground, (0, HORIZON))
        return frame

    def _draw_train(self, frame, t, mid_ox):
        """Five-car elevated train, lit windows, passenger silhouettes,
        headlight beam.  Crosses every ~13 s against the walk."""
        width = frame.width
        cycle = 13.0
        u = (t % cycle) / cycle
        train_len = 5 * 330 + 4 * 26
        # enters right, exits left; parked off-screen between passes
        x_head = width + 500 - u * (width + train_len + 1100)
        if x_head < -train_len - 200 or x_head > width + 600:
            return
        train_layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(train_layer)
        y0, y1 = TRACK_Y - 118, TRACK_Y - 6
        frame.alpha_composite(
            self._beam,
            (int(x_head - train_len - 460), int((y0 + y1) / 2 - 130)))
        d = ImageDraw.Draw(train_layer)
        r = random.Random(7)
        for car in range(5):
            cx1 = x_head - car * (330 + 26)
            cx0 = cx1 - 330
            if cx1 < -60 or cx0 > width + 60:
                continue
            body = (26, 36, 54) if car % 2 == 0 else (30, 40, 58)
            d.rounded_rectangle([cx0, y0, cx1, y1], radius=20,
                                fill=body + (255,))
            d.rectangle([cx0, y0, cx1, y0 + 20], fill=(16, 24, 40, 255))
            d.line([cx0 + 8, y1 - 14, cx1 - 8, y1 - 14],
                   fill=(255, 176, 84, 160), width=5)
            # lit window band with mullions + passenger heads
            for k in range(6):
                wx = cx0 + 26 + k * 50
                lit = r.random() < 0.85
                col = (232, 184, 122) if lit else (40, 54, 78)
                d.rounded_rectangle([wx, y0 + 38, wx + 36, y0 + 78],
                                    radius=7, fill=col + (205,))
                if lit and r.random() < 0.55:
                    hx = wx + r.uniform(11, 27)
                    d.ellipse([hx - 8, y0 + 52, hx + 8, y0 + 70],
                              fill=(58, 38, 28, 235))
                    d.polygon([(hx - 13, y0 + 82), (hx + 13, y0 + 82),
                               (hx + 8, y0 + 68), (hx - 8, y0 + 68)],
                              fill=(58, 38, 28, 235))
            # wheels / bogies
            for bx in (cx0 + 52, cx1 - 52):
                d.ellipse([bx - 17, y1 - 8, bx + 17, y1 + 22],
                          fill=(6, 9, 16, 255))
                d.ellipse([bx - 6, y1 + 1, bx + 6, y1 + 13],
                          fill=(90, 110, 140, 255))
        # headlight + tail light
        hx = x_head - train_len
        d.ellipse([hx - 13, (y0 + y1) / 2 - 13, hx + 13,
                   (y0 + y1) / 2 + 13], fill=(255, 240, 200, 255))
        d.ellipse([x_head - 8, (y0 + y1) / 2 - 8, x_head + 8,
                   (y0 + y1) / 2 + 8], fill=(255, 70, 70, 240))
        frame.alpha_composite(train_layer)
