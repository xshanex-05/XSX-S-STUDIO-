"""Phase 7 head motion + proof renders (engine layer).

Generic timeline helpers (keyframe tracks, blink train, dialogue
viseme track) that any character/story can drive; the proof sheet /
hero / turntable below happen to use the detective preset.  A
future episode script would supply its own tracks: head pose keys,
expression keys and a (time, viseme) dialogue list.
"""
from __future__ import annotations

import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from character.head3d import FaceState, compose, pose_character
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes


def _smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def track(t, keys):
    """Smooth keyframe track: keys = [(time, value), ...]."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * _smooth((t - t0) / max(t1 - t0, 1e-6))
    return keys[-1][1]


def blink_train(t, starts=(1.2, 2.7, 4.4, 6.1, 7.8, 9.3)):
    for s in starts:
        dt = t - s
        if 0 <= dt <= 0.24:
            return math.sin(dt / 0.24 * math.pi)
    return 0.0


# Dialogue example: (start, viseme).  Real episodes generate this
# from the narration script / audio timing.
DIALOGUE = [(5.5, "MBP"), (5.85, "A"), (6.25, "E"), (6.6, "I"),
            (6.95, "O"), (7.35, "U"), (7.7, "MBP"), (8.05, "A"),
            (8.45, "O"), (8.8, "E"), (9.15, "closed")]


def viseme_at(t, dialogue=DIALOGUE, blend=0.09):
    """Current viseme + blend weight toward it (coarticulation)."""
    cur, prev, t_cur = "rest", "rest", 0.0
    for start, vis in dialogue:
        if t >= start:
            prev, cur, t_cur = cur, vis, start
    w = _smooth((t - t_cur) / blend) if t_cur else 1.0
    return prev, cur, w


def state_at(t):
    """Proof-film performance: turntable -> nod -> tilt/smile ->
    speaking visemes -> determined settle.  Returns
    (FaceState, yaw, pitch, roll) in degrees."""
    yaw = track(t, [(0, -60), (3.0, 60), (4.2, -16), (5.5, 10),
                    (9.0, 14), (10.0, 30)])
    pitch = track(t, [(0, 2), (3.0, 2), (3.7, 16), (4.4, -3),
                      (5.5, 4), (9.0, 3), (10.0, -4)])
    roll = track(t, [(0, 0), (4.4, 0), (4.9, -11), (5.4, 8),
                     (6.0, 0), (10.0, 3)])
    if t < 4.4:
        expr, ew = "determined", 1.0
    elif t < 5.5:
        expr, ew = "smile", _smooth((t - 4.4) / 0.5)
    elif t < 9.2:
        expr, ew = "neutral", 1.0
    else:
        expr, ew = "determined", _smooth((t - 9.2) / 0.6)
    prev, cur, w = viseme_at(t)
    gaze = (track(t, [(0, 0), (5.5, 0), (6.5, -0.5), (7.8, 0.45),
                      (9.0, 0.1), (10.0, 0.25)]),
            track(t, [(0, 0), (3.7, -0.7), (4.4, 0.25), (10.0, 0.1)]))
    base = compose(expr, prev, expr_w=ew, blink=blink_train(t),
                   gaze=gaze)
    target = compose(expr, cur, expr_w=ew, blink=blink_train(t),
                     gaze=gaze)
    return base.blended(target, w), yaw, pitch, roll

# ---------------------------------------------------------------- scene


def noir_backdrop(size, seed=11, signs=(("HOTEL", (255, 176, 92), 0.10),
                                        ("BAR", (255, 92, 110), 0.82))):
    """Generic procedural noir street backdrop (scene kit seed):
    gradient sky, building silhouettes with lit windows, neon sign
    glow, moon, rain.  Signs/colours are parameters, not story."""
    w, h = size
    rng = np.random.default_rng(seed)
    top = np.array([13, 20, 38], float)
    mid = np.array([24, 34, 58], float)
    bot = np.array([8, 10, 18], float)
    grad = np.zeros((h, w, 3))
    for i in range(h):
        t = i / max(h - 1, 1)
        grad[i, :, :] = top * (1 - t) + mid * t if t < 0.62 else \
            mid * (1 - (t - 0.62) / 0.38) + bot * ((t - 0.62) / 0.38)
    img = Image.fromarray(grad.astype(np.uint8))
    d = ImageDraw.Draw(img, "RGBA")
    # moon + halo
    mx, my, mr = int(w * 0.87), int(h * 0.10), int(min(w, h) * 0.055)
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr],
              fill=(226, 232, 244, 235))
    # buildings, two depths
    for depth, col, win_a in ((0, (18, 26, 44, 255), 120),
                              (1, (10, 15, 28, 255), 200)):
        x = -int(w * 0.05)
        while x < w:
            bw = int(rng.uniform(0.10, 0.20) * w)
            bh = int(rng.uniform(0.38, 0.72) * h) * (1 - depth * 0.12)
            by = int(h - bh - h * 0.10 * (1 - depth))
            d.rectangle([x, by, x + bw, h], fill=col)
            for wy in range(by + 14, h - 20, max(22, h // 46)):
                for wx in range(x + 10, x + bw - 12, max(18, w // 52)):
                    if rng.random() < 0.17:
                        warm = rng.random() < 0.75
                        c = (255, 196, 120, win_a) if warm else \
                            (150, 210, 255, win_a)
                        d.rectangle([wx, wy, wx + 5, wy + 8], fill=c)
            x += bw + int(rng.uniform(2, 14))
    # neon signs (vertical, glowing)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            max(20, int(min(w, h) * 0.045)))
    except Exception:
        font = ImageFont.load_default()
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for text, col, fx in signs:
        sx = int(w * fx)
        sy = int(h * 0.20)
        for ch in text:
            gd.text((sx, sy), ch, font=font, fill=col + (255,),
                    anchor="mm")
            sy += int(min(w, h) * 0.052)
    img = Image.alpha_composite(
        img.convert("RGBA"),
        glow.filter(ImageFilter.GaussianBlur(max(6, w // 90))))
    img = Image.alpha_composite(img, glow)
    # street sheen + rain
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, int(h * 0.90), w, h], fill=(16, 22, 38, 160))
    for _ in range(int(w * h / 9000)):
        rx, ry = rng.uniform(0, w), rng.uniform(0, h)
        ln = rng.uniform(14, 42) * h / 1400
        d.line([rx, ry, rx - ln * 0.18, ry + ln],
               fill=(180, 205, 235, int(rng.uniform(28, 80))), width=1)
    return img.convert("RGB")


def render_pose(preset="detective", state=None, yaw=0, pitch=0, roll=0,
                size=(1080, 1350), backdrop=None, supersample=1):
    p, wd = PRESETS[preset]
    st = state or compose("determined")
    meshes = pose_character(p, wd, st, yaw, pitch, roll)
    w, h = size
    ss = supersample
    if backdrop is None:
        bg = noir_backdrop((w * ss, h * ss))
    elif backdrop.size == (w * ss, h * ss):
        bg = backdrop
    else:
        bg = backdrop.resize((w * ss, h * ss), Image.LANCZOS)
    img = render_meshes(meshes, (w * ss, h * ss),
                        focal=h * ss * 1.82, center=(0, -0.34),
                        background=bg)
    if ss > 1:
        img = img.resize(size, Image.LANCZOS)
    return painterly_finish(img, grain=4.5, vignette=0.30)

# ---------------------------------------------------------------- proof


def _font(size, bold=True):
    path = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    return ImageFont.truetype(path, size)


SHEET_CELLS = [
    ("FRONT", "detective", compose("determined"), 0, 0, 0),
    ("3/4 LEFT", "detective", compose("determined"), -38, 0, 0),
    ("3/4 RIGHT", "detective", compose("determined"), 38, 0, 0),
    ("PROFILE", "detective", compose("determined"), 82, 0, 0),
    ("PITCH DOWN", "detective", compose("grief", gaze=(0, -0.6)), 18, 20, 0),
    ("PITCH UP", "detective", compose("determined", gaze=(0, 0.5)), 18, -16, 0),
    ("ROLL", "detective", compose("smile"), 14, 2, -14),
    ("ANGRY", "detective", compose("angry", gaze=(-0.3, 0)), 24, 4, 0),
    ("GRIEF", "detective", compose("grief", gaze=(0.2, -0.5)), 24, 10, 4),
    ("SMILE", "detective", compose("smile"), 20, 0, -4),
    ("TIRED / BLINK", "detective", compose("tired", blink=0.55), 16, 8, 0),
    ("ALT PRESET (same engine)", "alt-girl", compose("smile"), -26, 0, 3),
    ("VISEME A", "detective", compose("neutral", "A"), 16, 2, 0),
    ("VISEME E/I", "detective", compose("neutral", "I"), 16, 2, 0),
    ("VISEME O", "detective", compose("neutral", "O"), 16, 2, 0),
    ("VISEME MBP", "detective", compose("neutral", "MBP"), 16, 2, 0),
]


def render_sheet(path):
    cols, cw, ch, label_h = 4, 540, 560, 44
    rows = math.ceil(len(SHEET_CELLS) / cols)
    sheet = Image.new("RGB", (cols * cw, rows * (ch + label_h) + 92),
                      (10, 14, 24))
    d = ImageDraw.Draw(sheet)
    d.text((28, 20), "XSX STUDIO v7  -  TRUE 3D HEAD (procedural mesh)",
           font=_font(34), fill=(240, 228, 205))
    d.text((28, 60), "engine: parameterised head + rig + software renderer"
           "   |   detective = preset #1   |   no AI images/textures",
           font=_font(19, bold=False), fill=(160, 178, 205))
    bg = noir_backdrop((cw, ch), seed=5)
    for i, (label, preset, st, yaw, pitch, roll) in enumerate(SHEET_CELLS):
        cx, cy = (i % cols) * cw, 92 + (i // cols) * (ch + label_h)
        cell = render_pose(preset, st, yaw, pitch, roll,
                           size=(cw, ch), backdrop=bg)
        sheet.paste(cell, (cx, cy))
        d.rectangle([cx, cy + ch, cx + cw, cy + ch + label_h],
                    fill=(14, 20, 34))
        d.text((cx + 16, cy + ch + 9), label, font=_font(21),
               fill=(235, 220, 200))
        d.rectangle([cx, cy, cx + cw - 1, cy + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def render_hero(path):
    img = render_pose("detective",
                      compose("determined", gaze=(0.25, 0.05)),
                      yaw=34, pitch=-3, roll=2, size=(1080, 1350),
                      supersample=2)
    img.save(path)
    return path


def render_turntable(path, seconds=10.0, fps=30, size=(1080, 1920)):
    """Yaw sweep + nod + tilt + blink + speaking visemes."""
    w, h = size
    bg = noir_backdrop(size, seed=11)
    frames = int(seconds * fps)
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-crf", "17", "-preset", "medium",
           "-g", str(fps * 2), "-movflags", "+faststart", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        for i in range(frames):
            t = i / fps
            st, yaw, pitch, roll = state_at(t)
            img = render_pose("detective", st, yaw, pitch, roll,
                              size=size, backdrop=bg)
            proc.stdin.write(np.asarray(img, np.uint8).tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed rc={proc.returncode}")
    return path
