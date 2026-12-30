#!/usr/bin/env python3
"""XSX Studio profile v3: profile-only, logo mark + XSX STUDIO only.
No tagline, no Made with text. Flat code-drawn noir, original Studio mark.

Dependencies:
    Python 3.10+ and Pillow >= 10.1 (see requirements.txt at the repo root).
    No other third-party packages are needed, and no input images are
    required: the canvas is drawn entirely in code.

Paths are portable: defaults are resolved relative to this script's
directory, never to a personal home/workspace location. Optional overrides:

    python3 compose_profile_v3.py --output out/profile-v3.png

    --input PATH   use this image (cover-cropped) as the base instead of
                   the flat navy fill; drawn elements still render on top.
    --logo PATH    composite this logo image (near-black background keyed
                   out) in place of the drawn Studio mark.
    --font PATH    bold/display font file. Without it the script searches
                   common system font locations (Noto, DejaVu, Liberation,
                   Arial) and finally falls back to Pillow's built-in
                   default font, with a warning on stderr.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_OUTPUT = SCRIPT_DIR / "output" / "xsx-studio-profile-v3.png"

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
}

S = 4
NAVY = (10, 14, 28)
NAVY2 = (16, 22, 42)
INK = (6, 8, 16)
AMBER = (232, 164, 65)
RED = (199, 44, 52)
WHITE = (242, 238, 228)

# Resolved bold font source (path/name string, or None for Pillow's default).
# Set by main() before rendering.
BOLD: str | None = None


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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Draw XSX Studio profile v3 (no input images required).",
        epilog="Defaults are resolved relative to this script's directory "
               f"({SCRIPT_DIR}). Output directories are created automatically.",
    )
    parser.add_argument("--input", type=Path, default=None,
                        help="optional base image, cover-cropped "
                             "(default: flat navy fill drawn in code)")
    parser.add_argument("--logo", type=Path, default=None,
                        help="optional logo image composited in place of the drawn "
                             "Studio mark (default: drawn mark)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="profile output PNG (default: %(default)s)")
    parser.add_argument("--font", type=Path, default=None,
                        help="bold/display font file (default: search system fonts, "
                             "then Pillow's built-in font)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global BOLD
    args = parse_args(argv)
    for attr in ("input", "logo", "output", "font"):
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
    BOLD = resolve_font(args.font, "bold", "--font")

    W = H = 1080
    if args.input is None:
        img = Image.new("RGB", (W * S, H * S), NAVY)
    else:
        img = cover(open_image(args.input, "base"), W * S, H * S)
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
    if args.logo is None:
        mark(d, 540, 428, 540)
    else:
        logo = logo_rgba(args.logo, 540 * S)
        img.paste(logo, (540 * S - logo.width // 2, 428 * S - logo.height // 2), mask=logo)
    # XSX STUDIO only, tracked, clean
    f = load_font(BOLD, 88 * S)
    s, tracking = "XSX STUDIO", 6
    widths = [d.textlength(ch, font=f) for ch in s]
    total = sum(widths) + tracking * S * (len(s) - 1)
    x = 540 * S - total / 2
    for ch, w in zip(s, widths):
        d.text((x, 756 * S), ch, font=f, fill=WHITE)
        x += w + tracking * S
    d.rectangle([sc(478), sc(884), sc(602), sc(892)], fill=RED)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    img = img.resize((1080, 1080), Image.LANCZOS)
    img.save(args.output)
    print(args.output, img.size, args.output.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
