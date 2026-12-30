#!/usr/bin/env python3
"""XSX Studio v2 profile + background. Hand-built flat vector shapes only.
Original Studio mark: film-frame corners + geometric X + play-triangle cutout.
No TFT monogram, no AI art. Palette: ink navy, amber, red accent, off-white.

Dependencies:
    Python 3.10+ and Pillow >= 10.1 (see requirements.txt at the repo root).
    No other third-party packages are needed, and no input images are
    required: both canvases are drawn entirely in code.

Paths are portable: defaults are resolved relative to this script's
directory, never to a personal home/workspace location. Optional overrides:

    python3 compose_profile_background_v2.py \
        --output out/profile.png --background-output out/background.png

    --input PATH   use this image (cover-cropped) as the base of both
                   canvases instead of the flat navy fill; all drawn
                   elements are still rendered on top.
    --logo PATH    composite this logo image (near-black background keyed
                   out) in place of the drawn Studio mark.
    --font PATH    bold/display font file; --font-regular and
                   --font-medium cover the other weights. Without them the
                   script searches common system font locations (Noto,
                   DejaVu, Liberation, Arial) and finally falls back to
                   Pillow's built-in default font, with a stderr warning.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_OUTPUT_DIR = SCRIPT_DIR / "output"
DEFAULT_PROFILE_OUTPUT = DEFAULT_OUTPUT_DIR / "xsx-studio-profile-v2.png"
DEFAULT_BACKGROUND_OUTPUT = DEFAULT_OUTPUT_DIR / "xsx-studio-background-v2.png"

# Font fallback candidates, searched in order when no explicit font is given.
# A local fonts/ folder next to this script wins over system locations.
FONT_CANDIDATES = {
    "bold": [
        SCRIPT_DIR / "fonts" / "NotoSansDisplay-Bold.ttf",
        Path("/usr/share/fonts/truetype/noto/NotoSansDisplay-Bold.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        "NotoSansDisplay-Bold.ttf",
        "DejaVuSans-Bold.ttf",
        "Arial Bold.ttf",
    ],
    "regular": [
        SCRIPT_DIR / "fonts" / "NotoSans-Regular.ttf",
        Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        "NotoSans-Regular.ttf",
        "DejaVuSans.ttf",
        "Arial.ttf",
    ],
    "medium": [
        SCRIPT_DIR / "fonts" / "NotoSansDisplay-Medium.ttf",
        Path("/usr/share/fonts/truetype/noto/NotoSansDisplay-Medium.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Medium.ttf"),
        # No true medium in DejaVu/Liberation/Arial: regular is closest.
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        "NotoSansDisplay-Medium.ttf",
        "DejaVuSans.ttf",
        "Arial.ttf",
    ],
}

S = 4  # supersample
NAVY   = (10, 14, 28)
NAVY2  = (16, 22, 42)
NAVY3  = (24, 33, 58)
INK    = (6, 8, 16)
AMBER  = (232, 164, 65)
AMBER2 = (198, 124, 38)
RED    = (199, 44, 52)
WHITE  = (242, 238, 228)
GREY   = (140, 150, 175)

# Resolved font sources (path/name string, or None for Pillow's default).
# Set by main() before rendering.
BOLD: str | None = None
REG: str | None = None
MED: str | None = None


def fail(message: str) -> SystemExit:
    print(f"error: {message}", file=sys.stderr)
    return SystemExit(2)


def require_files(items: list[tuple[Path, str, str]]) -> None:
    """Exit with a clear message listing every missing input file."""
    missing = [(p, label, flag) for p, label, flag in items if not p.is_file()]
    if missing:
        lines = ["missing input file(s):"]
        for path, label, flag in missing:
            lines.append(f"  {label} not found: {path}  (pass {flag} PATH)")
        raise fail("\n".join(lines))


def validate_output(path: Path, flag: str) -> None:
    if path.exists() and path.is_dir():
        raise fail(f"{flag} path is a directory, expected a file: {path}")


def open_image(path: Path, label: str) -> Image.Image:
    try:
        with Image.open(path) as im:
            im.load()
            return im.copy()
    except (OSError, ValueError) as exc:
        raise fail(f"could not read {label} image {path}: {exc}") from exc


def resolve_font(explicit: Path | None, weight: str, flag: str) -> str | None:
    """Return a usable font source, or None for Pillow's built-in default."""
    if explicit is not None:
        if not explicit.is_file():
            raise fail(f"font file not found: {explicit}  (pass {flag} PATH)")
        return str(explicit)
    for candidate in FONT_CANDIDATES[weight]:
        if isinstance(candidate, Path):
            if candidate.is_file():
                return str(candidate)
        else:  # bare name: let Pillow search the system font folders
            try:
                ImageFont.truetype(candidate, 12)
                return candidate
            except OSError:
                continue
    print(
        f"warning: no {weight} font found in the usual locations; "
        "falling back to Pillow's built-in default font. "
        f"Pass {flag} PATH for the intended look.",
        file=sys.stderr,
    )
    return None


def load_font(source: str | None, size: int) -> ImageFont.ImageFont:
    if source is None:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow < 10.1 has no size argument
            return ImageFont.load_default()
    return ImageFont.truetype(source, size)


def font(source, size): return load_font(source, size * S)
def sc(v): return v * S
def pts(p): return [(x * S, y * S) for x, y in p]


def cover(im: Image.Image, w: int, h: int) -> Image.Image:
    im = im.convert("RGB")
    scale = max(w / im.width, h / im.height)
    nw, nh = round(im.width * scale), round(im.height * scale)
    im = im.resize((nw, nh), Image.LANCZOS)
    x = (nw - w) // 2
    y = (nh - h) // 2
    return im.crop((x, y, x + w, y + h))


def base_canvas(input_path: Path | None, w: int, h: int) -> Image.Image:
    """Flat navy canvas, or the --input image cover-cropped to w x h (supersampled)."""
    if input_path is None:
        return Image.new("RGB", (w * S, h * S), NAVY)
    return cover(open_image(input_path, "base"), w * S, h * S)


def logo_rgba(logo_path: Path, target_w: int) -> Image.Image:
    im = open_image(logo_path, "logo").convert("RGB")
    # Hard threshold: near-black JPG background (~22) -> transparent, logo pixels kept exact.
    gray = im.convert("L")
    alpha = gray.point(lambda p: 0 if p <= 40 else 255)
    rgba = im.convert("RGBA")
    rgba.putalpha(alpha)
    bbox = alpha.getbbox()
    if bbox is None:
        raise fail(f"logo image appears to be entirely near-black: {logo_path}")
    rgba = rgba.crop(bbox)
    h = round(rgba.height * target_w / rgba.width)
    return rgba.resize((target_w, h), Image.LANCZOS)


def place_mark(img, d, logo_path, cx, cy, size, **mark_kwargs):
    """Draw the Studio mark, or composite --logo in its place when given."""
    if logo_path is None:
        mark(d, cx, cy, size, **mark_kwargs)
        return
    logo = logo_rgba(logo_path, size * S)
    img.paste(logo, (cx * S - logo.width // 2, cy * S - logo.height // 2), mask=logo)


def text_center(d, cx, y, s, f, fill, tracking=0):
    if tracking:
        widths = [d.textlength(ch, font=f) for ch in s]
        total = sum(widths) + tracking * S * (len(s) - 1)
        x = cx * S - total / 2
        for ch, w in zip(s, widths):
            d.text((x, y * S), ch, font=f, fill=fill)
            x += w + tracking * S
        return total / S
    w = d.textlength(s, font=f)
    d.text((cx * S - w / 2, y * S), s, font=f, fill=fill)
    return w / S

def mark(d, cx, cy, size, frame=AMBER, xcol=WHITE, accent=RED, bg=NAVY):
    """Original XSX Studio emblem centred at cx,cy with bounding size."""
    h = size / 2
    # film-frame corners
    L, t = size * 0.30, max(6, size * 0.045)
    for sx, sy in ((-1,-1),(1,-1),(-1,1),(1,1)):
        x0, y0 = cx + sx * h, cy + sy * h
        d.line(pts([(x0, y0), (x0 - sx * L, y0)]), fill=frame, width=int(t * S))
        d.line(pts([(x0, y0), (x0, y0 - sy * L)]), fill=frame, width=int(t * S))
    # geometric X: two crossing bars, true rotated rectangles
    a = size * 0.29          # half extent of X
    t2 = size * 0.082        # bar half-thickness
    def bar(p1, p2, fill):
        dx, dy = p2[0]-p1[0], p2[1]-p1[1]
        ln = math.hypot(dx, dy); nx, ny = -dy/ln*t2, dx/ln*t2
        d.polygon(pts([(p1[0]+nx, p1[1]+ny),(p2[0]+nx, p2[1]+ny),
                       (p2[0]-nx, p2[1]-ny),(p1[0]-nx, p1[1]-ny)]), fill=fill)
    bar((cx-a, cy-a), (cx+a, cy+a), xcol)
    bar((cx+a, cy-a), (cx-a, cy+a), xcol)
    # red tip: last stretch of lower-left arm, same bar geometry
    bar((cx-a*0.62, cy+a*0.62), (cx-a, cy+a), accent)
    # play-triangle cutout in centre (negative space)
    r = size * 0.080
    d.polygon(pts([(cx-r*0.75, cy-r),(cx-r*0.75, cy+r),(cx+r*1.15, cy)]), fill=bg)

def skyline(d, W, base_y, colour, seed_h, win=AMBER, win_alpha=True):
    """Flat Art Deco towers along base_y. Deterministic heights."""
    x = -20
    i = 0
    while x < W + 20:
        bw = 70 + (i * 53) % 90
        bh = seed_h + (i * 137) % 260
        top = base_y - bh
        d.rectangle([sc(x), sc(top), sc(x + bw), sc(base_y)], fill=colour)
        # deco setback + spire on some towers
        if i % 3 == 0:
            d.rectangle([sc(x + bw*0.22), sc(top - 34), sc(x + bw*0.78), sc(top)], fill=colour)
            d.polygon(pts([(x+bw*0.5, top-78),(x+bw*0.38, top-34),(x+bw*0.62, top-34)]), fill=colour)
        elif i % 3 == 1:
            d.rectangle([sc(x + bw*0.3), sc(top - 22), sc(x + bw*0.7), sc(top)], fill=colour)
        # lit windows, sparse grid
        if win_alpha:
            for wy in range(int(top) + 26, int(base_y) - 18, 34):
                for wx in range(int(x) + 14, int(x + bw) - 12, 26):
                    if (wx * 7 + wy * 13 + i * 31) % 5 == 0:
                        d.rectangle([sc(wx), sc(wy), sc(wx+7), sc(wy+10)], fill=win)
        x += bw + 10
        i += 1

def rain(d, W, H, n=90, col=(70, 84, 120)):
    for i in range(n):
        x = (i * 173) % W
        y = (i * 291) % H
        d.line(pts([(x, y), (x - 9, y + 34)]), fill=col, width=int(2.2 * S))

def detective(d, cx, ground, hgt):
    """Clean flat silhouette: fedora, head profile, trench coat, red scarf."""
    u = hgt / 100.0
    # coat body
    d.polygon(pts([
        (cx-16*u, ground), (cx-13*u, ground-52*u), (cx-9*u, ground-66*u),
        (cx+9*u, ground-66*u), (cx+14*u, ground-50*u), (cx+18*u, ground)]), fill=INK)
    # coat opening line + belt
    d.line(pts([(cx+1*u, ground-60*u), (cx+3*u, ground)]), fill=NAVY3, width=int(2.4*u*S/4))
    d.rectangle([sc(cx-14.5*u), sc(ground-34*u), sc(cx+15.5*u), sc(ground-30*u)], fill=NAVY3)
    d.rectangle([sc(cx-2*u), sc(ground-34*u), sc(cx+3*u), sc(ground-30*u)], fill=AMBER)
    # arm holding letter down at side
    d.polygon(pts([(cx+11*u, ground-62*u),(cx+17*u, ground-60*u),(cx+20*u, ground-36*u),(cx+15*u, ground-34*u)]), fill=INK)
    d.rectangle([sc(cx+13*u), sc(ground-38*u), sc(cx+25*u), sc(ground-29*u)], fill=WHITE)
    d.line(pts([(cx+13*u, ground-38*u),(cx+19*u, ground-33*u),(cx+25*u, ground-38*u)]), fill=GREY, width=int(1.6*u*S/4))
    # head (profile-ish, simple)
    d.ellipse([sc(cx-7*u), sc(ground-82*u), sc(cx+7*u), sc(ground-64*u)], fill=INK)
    # fedora
    d.polygon(pts([(cx-8*u, ground-80*u),(cx-6*u, ground-92*u),(cx+6*u, ground-92*u),(cx+8*u, ground-80*u)]), fill=INK)
    d.ellipse([sc(cx-15*u), sc(ground-83*u), sc(cx+15*u), sc(ground-77*u)], fill=INK)
    d.rectangle([sc(cx-7.4*u), sc(ground-84*u), sc(cx+7.4*u), sc(ground-80.5*u)], fill=RED)
    # red scarf flowing left
    d.polygon(pts([(cx-6*u, ground-66*u),(cx+7*u, ground-66*u),(cx+6*u, ground-59*u),(cx-5*u, ground-59*u)]), fill=RED)
    d.polygon(pts([(cx-5*u, ground-64*u),(cx-26*u, ground-56*u),(cx-30*u, ground-48*u),(cx-8*u, ground-57*u)]), fill=RED)
    d.polygon(pts([(cx-8*u, ground-57*u),(cx-24*u, ground-47*u),(cx-20*u, ground-42*u),(cx-5*u, ground-52*u)]), fill=(158, 32, 40))

def drone(d, cx, cy, s=1.0):
    u = s
    d.rounded_rectangle([sc(cx-34*u), sc(cy-10*u), sc(cx+34*u), sc(cy+12*u)], radius=sc(9*u), fill=NAVY3, outline=GREY, width=int(2*S))
    for sx in (-1, 1):
        d.line(pts([(cx+sx*30*u, cy-8*u),(cx+sx*52*u, cy-20*u)]), fill=GREY, width=int(3*S))
        d.line(pts([(cx+sx*74*u, cy-22*u),(cx+sx*32*u, cy-22*u)]), fill=WHITE, width=int(4*S))
    d.ellipse([sc(cx-7*u), sc(cy-6*u), sc(cx+7*u), sc(cy+8*u)], fill=RED)
    # envelope hanging below
    d.line(pts([(cx, cy+12*u),(cx, cy+30*u)]), fill=GREY, width=int(2*S))
    d.rectangle([sc(cx-26*u), sc(cy+30*u), sc(cx+26*u), sc(cy+64*u)], fill=WHITE)
    d.line(pts([(cx-26*u, cy+30*u),(cx, cy+50*u),(cx+26*u, cy+30*u)]), fill=GREY, width=int(2.4*S))
    d.ellipse([sc(cx-5*u), sc(cy+45*u), sc(cx+5*u), sc(cy+55*u)], fill=RED)

def sign(d, x, y, label, col):
    f = font(BOLD, 34)
    w = d.textlength(label, font=f) / S
    d.rounded_rectangle([sc(x), sc(y), sc(x+w+36), sc(y+58)], radius=sc(8), outline=col, width=int(3*S))
    d.text((sc(x+18), sc(y+9)), label, font=f, fill=col)

def save(img, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = img.resize((img.width // S, img.height // S), Image.LANCZOS)
    img.save(path)
    print(path, img.size, path.stat().st_size)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Draw XSX Studio profile + background v2 (no input images required).",
        epilog="Defaults are resolved relative to this script's directory "
               f"({SCRIPT_DIR}). Output directories are created automatically.",
    )
    parser.add_argument("--input", type=Path, default=None,
                        help="optional base image for both canvases, cover-cropped "
                             "(default: flat navy fill drawn in code)")
    parser.add_argument("--logo", type=Path, default=None,
                        help="optional logo image composited in place of the drawn "
                             "Studio mark (default: drawn mark)")
    parser.add_argument("--output", type=Path, default=DEFAULT_PROFILE_OUTPUT,
                        help="profile output PNG (default: %(default)s)")
    parser.add_argument("--background-output", type=Path, default=DEFAULT_BACKGROUND_OUTPUT,
                        help="background output PNG (default: %(default)s)")
    parser.add_argument("--font", type=Path, default=None,
                        help="bold/display font file (default: search system fonts, "
                             "then Pillow's built-in font)")
    parser.add_argument("--font-regular", type=Path, default=None,
                        help="regular font file (default: search system fonts, "
                             "then Pillow's built-in font)")
    parser.add_argument("--font-medium", type=Path, default=None,
                        help="medium font file (default: search system fonts, "
                             "then Pillow's built-in font)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global BOLD, REG, MED
    args = parse_args(argv)
    for attr in ("input", "logo", "output", "background_output",
                 "font", "font_regular", "font_medium"):
        value = getattr(args, attr)
        if value is not None:
            setattr(args, attr, value.expanduser())

    optional_inputs = []
    if args.input is not None:
        optional_inputs.append((args.input, "base image", "--input"))
    if args.logo is not None:
        optional_inputs.append((args.logo, "logo image", "--logo"))
    require_files(optional_inputs)
    validate_output(args.output, "--output")
    validate_output(args.background_output, "--background-output")
    BOLD = resolve_font(args.font, "bold", "--font")
    REG = resolve_font(args.font_regular, "regular", "--font-regular")
    MED = resolve_font(args.font_medium, "medium", "--font-medium")

    # ---------- PROFILE 1080x1080 ----------
    W = H = 1080
    img = base_canvas(args.input, W, H)
    d = ImageDraw.Draw(img)
    # amber moon, flat
    d.ellipse([sc(800), sc(96), sc(944), sc(240)], fill=AMBER)
    d.ellipse([sc(764), sc(78), sc(892), sc(206)], fill=NAVY)
    skyline(d, W, 1080, NAVY2, 60)
    skyline(d, W, 1080, INK, 10, win_alpha=True)
    rain(d, W, H, 46)
    place_mark(img, d, args.logo, 540, 452, 470)
    text_center(d, 540, 748, "XSX STUDIO", font(BOLD, 92), WHITE, tracking=6)
    d.rectangle([sc(470), sc(872), sc(610), sc(880)], fill=RED)
    text_center(d, 540, 900, "ANIMATION MADE WITH CODE", font(MED, 33), GREY, tracking=5)
    save(img, args.output)

    # ---------- BACKGROUND 1080x1920 ----------
    W, H = 1080, 1920
    img = base_canvas(args.input, W, H)
    d = ImageDraw.Draw(img)
    d.ellipse([sc(836), sc(120), sc(1004), sc(288)], fill=AMBER)
    d.ellipse([sc(796), sc(100), sc(946), sc(250)], fill=NAVY)
    # searchlight beams, flat translucent-ish wedges (solid muted navy)
    d.polygon(pts([(150, 1180),(440, 320),(500, 340),(240, 1180)]), fill=(13, 18, 36))
    d.polygon(pts([(950, 1220),(720, 400),(775, 380),(1020, 1180)]), fill=(13, 18, 36))
    place_mark(img, d, args.logo, 540, 300, 250)
    text_center(d, 540, 472, "XSX STUDIO", font(BOLD, 96), WHITE, tracking=6)
    d.rectangle([sc(475), sc(600), sc(605), sc(608)], fill=RED)
    text_center(d, 540, 632, "Experiment. Study. Execute.", font(MED, 42), AMBER, tracking=1)
    drone(d, 790, 830, 1.15)
    sign(d, 84, 900, "HOTEL", AMBER)
    sign(d, 96, 1010, "NOIR", RED)
    skyline(d, W, 1920, NAVY2, 300)
    skyline(d, W, 1920, INK, 120)
    rain(d, W, H, 110)
    # street
    d.rectangle([0, sc(1780), sc(W), sc(H)], fill=INK)
    d.line(pts([(0, 1780), (W, 1780)]), fill=NAVY3, width=int(4*S))
    for i, x in enumerate(range(60, W, 150)):
        d.rectangle([sc(x), sc(1852), sc(x+64), sc(1860)], fill=AMBER2)
    detective(d, 340, 1896, 600)
    # small robot-police silhouettes far right, outlined so they read on the street
    for rx, rh in ((800, 300), (945, 240)):
        u = rh/100
        d.polygon(pts([(rx-15*u,1900),(rx-12*u,1900-54*u),(rx+12*u,1900-54*u),(rx+15*u,1900)]), fill=NAVY3, outline=GREY)
        d.rounded_rectangle([sc(rx-11*u), sc(1900-82*u), sc(rx+11*u), sc(1900-56*u)], radius=sc(6*u), fill=NAVY3, outline=GREY, width=int(2*S))
        d.ellipse([sc(rx-4.5*u), sc(1900-74*u), sc(rx+4.5*u), sc(1900-65*u)], fill=RED)
        d.line(pts([(rx, 1900-82*u),(rx, 1900-94*u)]), fill=GREY, width=int(2.4*S))
        d.ellipse([sc(rx-3*u), sc(1900-98*u), sc(rx+3*u), sc(1900-92*u)], fill=AMBER)
    save(img, args.background_output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
