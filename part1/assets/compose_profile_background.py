#!/usr/bin/env python3
"""Compose the XSX Studio profile (1080x1080) and background (1080x1920) v1.

Overlays the XSX logo and "XSX STUDIO" text on two supplied base images.

Dependencies:
    Python 3.10+ and Pillow >= 10.1 (see requirements.txt at the repo root).
    No other third-party packages are needed.

Paths are portable: every default is resolved relative to this script's
directory, never to a personal home/workspace location. Override any of
them from the command line, for example:

    python3 compose_profile_background.py \
        --input profile-base.webp --background-input background-base.webp \
        --logo logo.jpg --output out/profile.png \
        --background-output out/background.png

Fonts: --font / --font-regular take explicit font files. Without them the
script searches common system font locations (Noto, DejaVu, Liberation,
Arial) and finally falls back to Pillow's built-in default font, printing
a warning to stderr when it does.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_OUTPUT_DIR = SCRIPT_DIR / "output"

DEFAULT_PROFILE_INPUT = (
    SCRIPT_DIR
    / "media-generation-square-neo-noir-retro-future-c-0-"
      "472f9ba4-f0d7-4ca5-8d7b-f9c78fce491d.webp"
)
DEFAULT_BACKGROUND_INPUT = (
    SCRIPT_DIR
    / "media-generation-vertical-9-16-neo-noir-retro-f-0-"
      "e07c804e-9913-4729-a04f-bde844e8294e.webp"
)
DEFAULT_LOGO = SCRIPT_DIR / "xshanex-logo-main.jpg"
DEFAULT_PROFILE_OUTPUT = DEFAULT_OUTPUT_DIR / "xsx-studio-profile.png"
DEFAULT_BACKGROUND_OUTPUT = DEFAULT_OUTPUT_DIR / "xsx-studio-background.png"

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
    # The tagline was originally set in NotoSans-Bold (not Display, not
    # Regular); keep that first so default output is unchanged, then fall
    # back through regular-weight faces.
    "regular": [
        SCRIPT_DIR / "fonts" / "NotoSans-Bold.ttf",
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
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
}

# Resolved font sources (path/name string, or None for Pillow's default).
# Set by main() before rendering; neon_sign() reads FONT_BOLD.
FONT_BOLD: str | None = None
FONT_REGULAR: str | None = None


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


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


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


def spaced_text(draw, center_x, y, text, font, fill, tracking=0):
    widths = [draw.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = center_x - total / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill)
        x += w + tracking
    return total


def neon_sign(img, cx, cy, word, color):
    """Small integrated neon sign (drawn, spelled exactly)."""
    font = load_font(FONT_BOLD, 34)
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


def save_image(im: Image.Image, path: Path, **kwargs) -> None:
    ensure_parent(path)
    im.save(path, **kwargs)
    print(path, im.size, path.stat().st_size)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compose XSX Studio profile + background v1 from base images and a logo.",
        epilog="Defaults are resolved relative to this script's directory "
               f"({SCRIPT_DIR}). Output directories are created automatically.",
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_PROFILE_INPUT,
                        help="square profile base image (default: %(default)s)")
    parser.add_argument("--background-input", type=Path, default=DEFAULT_BACKGROUND_INPUT,
                        help="vertical background base image (default: %(default)s)")
    parser.add_argument("--logo", type=Path, default=DEFAULT_LOGO,
                        help="logo image, near-black background keyed out "
                             "(default: %(default)s)")
    parser.add_argument("--output", type=Path, default=DEFAULT_PROFILE_OUTPUT,
                        help="profile output PNG (default: %(default)s)")
    parser.add_argument("--background-output", type=Path, default=DEFAULT_BACKGROUND_OUTPUT,
                        help="background output PNG (default: %(default)s)")
    parser.add_argument("--font", type=Path, default=None,
                        help="bold/display font file (default: search system fonts, "
                             "then Pillow's built-in font)")
    parser.add_argument("--font-regular", "--font-tagline", dest="font_regular",
                        type=Path, default=None,
                        help="font file for the tagline (default: NotoSans-Bold if "
                             "present, else search system fonts, then Pillow's "
                             "built-in font)")
    parser.add_argument("--qc-dir", type=Path, default=None,
                        help="directory for QC preview images "
                             "(default: a qc/ folder next to --output)")
    parser.add_argument("--no-qc", action="store_true",
                        help="skip writing QC preview images")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global FONT_BOLD, FONT_REGULAR
    args = parse_args(argv)
    for attr in ("input", "background_input", "logo", "output",
                 "background_output", "font", "font_regular", "qc_dir"):
        value = getattr(args, attr)
        if value is not None:
            setattr(args, attr, value.expanduser())

    require_files([
        (args.input, "profile base image", "--input"),
        (args.background_input, "background base image", "--background-input"),
        (args.logo, "logo image", "--logo"),
    ])
    validate_output(args.output, "--output")
    validate_output(args.background_output, "--background-output")
    FONT_BOLD = resolve_font(args.font, "bold", "--font")
    FONT_REGULAR = resolve_font(args.font_regular, "regular", "--font-regular")

    # ---------- Profile 1080x1080 ----------
    prof = cover(open_image(args.input, "profile base"), 1080, 1080)
    logo = logo_rgba(args.logo, 640)
    prof_rgba = prof.convert("RGBA")
    # Logo dominant centre, no backing, no glow. Centre of logo slightly above middle
    # so XSX STUDIO fits inside the circle crop.
    lx = (1080 - logo.width) // 2
    ly = 385 - logo.height // 2
    prof_rgba.alpha_composite(logo, (lx, ly))
    d = ImageDraw.Draw(prof_rgba)
    font_studio = load_font(FONT_BOLD, 66)
    spaced_text(d, 540, 696, "XSX STUDIO", font_studio, (255, 255, 255, 255), tracking=14)
    # thin teal rule under text
    d.rectangle([390, 790, 690, 796], fill=(45, 212, 191, 255))
    prof_out = prof_rgba.convert("RGB")
    save_image(prof_out, args.output, optimize=True)

    # ---------- Background 1080x1920 ----------
    bg = cover(open_image(args.background_input, "background base"), 1080, 1920).convert("RGBA")
    # subtle top gradient for title readability only
    grad = Image.new("L", (1, 560), 0)
    for yy in range(560):
        grad.putpixel((0, yy), int(150 * (1 - yy / 560) ** 1.6))
    grad = grad.resize((1080, 560))
    black = Image.new("RGBA", (1080, 560), (2, 10, 16, 255))
    black.putalpha(grad)
    bg.alpha_composite(black, (0, 0))

    d = ImageDraw.Draw(bg)
    font_title = load_font(FONT_BOLD, 96)
    spaced_text(d, 540, 158, "XSX STUDIO", font_title, (255, 255, 255, 255), tracking=10)
    d.rectangle([400, 292, 680, 298], fill=(45, 212, 191, 255))
    font_tag = load_font(FONT_REGULAR, 42)
    spaced_text(d, 540, 322, "Experiment. Study. Execute.", font_tag, (214, 240, 238, 255), tracking=2)

    neon_sign(bg, 52, 1010, "HOTEL", (255, 176, 72))
    neon_sign(bg, 1028, 820, "NOIR", (45, 212, 191))

    bg_out = bg.convert("RGB")
    save_image(bg_out, args.background_output, optimize=True)

    # ---------- QC previews ----------
    if not args.no_qc:
        qc_dir = args.qc_dir if args.qc_dir is not None else args.output.parent / "qc"
        qc_dir.mkdir(parents=True, exist_ok=True)
        prof_out.resize((390, 390), Image.LANCZOS).save(qc_dir / "xsx-profile-390.png")
        bg_out.resize((390, 693), Image.LANCZOS).save(qc_dir / "xsx-background-390.png")
        # circle crop at phone size
        circle = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
        mask = Image.new("L", (1080, 1080), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, 1080, 1080], fill=255)
        circle.paste(prof_out, (0, 0))
        circle.putalpha(mask)
        bgc = Image.new("RGBA", (1080, 1080), (24, 24, 28, 255))
        bgc.alpha_composite(circle)
        bgc.convert("RGB").resize((390, 390), Image.LANCZOS).save(qc_dir / "xsx-profile-circle-390.png")
        # 1:1 logo edge crop for rectangle check
        prof_out.crop((140, 180, 940, 700)).save(qc_dir / "xsx-profile-logo-crop.png")
        print("qc previews in", qc_dir)

    print("logo placed", logo.size, "at", lx, ly)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
