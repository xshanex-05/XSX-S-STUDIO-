"""v15 package sheets + checkpoint + evidence zip.

Evidence zip layout (flat, no nesting): demo mp4, poster,
before/after sheets, frame strips, character sheet, report,
audio metrics, and the source checkpoint tarball as a single
top-level file.  The checkpoint itself contains only source
(no output/, no checkpoints/, no archives), so nothing is
nested inside itself.
"""
import os
import tarfile
import zipfile

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = os.path.join(ROOT, "output", "final")
FRAMES = os.path.join(ROOT, "output", "preview",
                      "props-sound-v15-frames")


def font(s):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(p, s) if os.path.exists(p) \
        else ImageFont.load_default()


def sheet(out, title, items, cols=4, w=390):
    """items: [(label, PIL.Image)] at column width w."""
    cells = []
    for label, im in items:
        im = im.convert("RGB")
        cells.append((label, im.resize(
            (w, int(w * im.height / im.width)))))
    h = max(c[1].height for c in cells)
    rows = (len(cells) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * w, 90 + rows * (h + 42)),
                       (8, 12, 22))
    d = ImageDraw.Draw(canvas)
    d.text((18, 18), title, font=font(30), fill=(255, 240, 210))
    for i, (label, im) in enumerate(cells):
        x = (i % cols) * w
        y = 90 + (i // cols) * (h + 42)
        canvas.paste(im, (x, y))
        d.text((x + 10, y + h + 8), label, font=font(20),
               fill=(255, 240, 210))
    canvas.save(os.path.join(F, out))
    print("wrote", out, canvas.size)


def frame_at(t):
    return Image.open(os.path.join(
        FRAMES, f"frame_{int(round(t * 30)):04d}.jpg"))


def crop(im, box):
    return im.crop(box)


def build_sheets():
    v14 = Image.open(os.path.join(
        F, "xsx-props-sound-demo-v14.png"))
    v15 = Image.open(os.path.join(
        F, "xsx-props-sound-demo-v15.png"))
    # v14/v15 side-by-side at phone width
    sheet("xsx-v15-before-after-phone.png",
          "XSX v14 / v15 SIDE-BY-SIDE PHONE 390",
          [("v14", v14), ("v15", v15)], cols=2, w=390)
    # v13/v14/v15 same camera (checkpoint renders if present)
    items = []
    for v in ("v13", "v14", "v15"):
        same = os.path.join(F, f"xsx-{v}-samecam.png")
        if os.path.exists(same):
            items.append((f"{v} same camera", Image.open(same)))
        else:
            items.append((f"{v} poster", Image.open(os.path.join(
                F, f"xsx-props-sound-demo-{v}.png"))))
    sheet("xsx-v15-before-after.png",
          "XSX v13 / v14 / v15 PHONE 390", items, cols=3, w=390)
    # cinematic still separate at 390
    v15.resize((390, 693)).save(os.path.join(
        F, "xsx-v15-cinematic-390.png"))
    print("wrote xsx-v15-cinematic-390.png (390, 693)")
    # frame strips: envelope out/away, walk start, stop, restart
    upper = (140, 300, 940, 1300)
    lower = (140, 900, 940, 1920)
    sheet("xsx-v15-strip-envelope-away.png",
          "ENVELOPE OUT / AWAY 7.90-8.60s (every 2 frames)",
          [(f"{t:.2f}s", crop(frame_at(t), upper))
           for t in [7.9 + i * 2 / 30 for i in range(11)]],
          cols=6, w=260)
    sheet("xsx-v15-strip-walk-start-stop.png",
          "WALK START / STOP / RESTART",
          [(f"start {t:.1f}s", crop(frame_at(t), lower))
           for t in (0.0, 0.4, 0.8, 1.2)]
          + [(f"stop {t:.1f}s", crop(frame_at(t), lower))
             for t in (4.3, 4.7, 5.1, 5.5)]
          + [(f"restart {t:.1f}s", crop(frame_at(t), lower))
             for t in (10.3, 10.7, 11.1, 11.5)],
          cols=4, w=390)
    # character sheet from current demo frames (honest, post-
    # integration): full, face crop, envelope hands crop, walk
    poster = v15
    sheet("xsx-v15-character-sheet.png",
          "XSX v15 CHARACTER SHEET",
          [("FULL READ", poster),
           ("FACE", crop(poster, (330, 180, 800, 650))),
           ("ENVELOPE HANDS", crop(poster, (300, 620, 820, 1050))),
           ("WALK CARRY", frame_at(2.0))], cols=2, w=780)


SOURCE_DIRS = ("animation", "audio", "character", "core",
               "physics", "presets", "rendering", "rig",
               "scene", "story", "tests")


def build_checkpoint():
    out = os.path.join(ROOT, "checkpoints",
                       "xsx-studio-v15-source.tar.gz")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for d in SOURCE_DIRS:
            for base, dirs, files in os.walk(os.path.join(ROOT, d)):
                dirs[:] = [x for x in dirs
                           if x != "__pycache__"]
                for fn in sorted(files):
                    if fn.endswith((".pyc", ".zip", ".tar.gz")):
                        continue
                    path = os.path.join(base, fn)
                    tar.add(path, arcname=os.path.relpath(
                        path, ROOT))
        for fn in sorted(os.listdir(ROOT)):
            if fn.endswith(".md") or fn == "main.py":
                tar.add(os.path.join(ROOT, fn), arcname=fn)
    print("wrote", out, os.path.getsize(out))
    return out


def build_evidence(checkpoint):
    out = os.path.join(F, "xsx-v15-evidence.zip")
    names = [
        "xsx-props-sound-demo-v15.mp4",
        "xsx-props-sound-demo-v15.png",
        "xsx-v15-before-after-phone.png",
        "xsx-v15-before-after.png",
        "xsx-v15-cinematic-390.png",
        "xsx-v15-strip-envelope-away.png",
        "xsx-v15-strip-walk-start-stop.png",
        "xsx-v15-character-sheet.png",
        "xsx-v15-report.md",
        "xsx-v15-audio-metrics.json",
    ]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.write(os.path.join(F, name), arcname=name)
        # source checkpoint: one top-level file, not nested
        z.write(checkpoint,
                arcname="xsx-studio-v15-source.tar.gz")
    print("wrote", out, os.path.getsize(out))
    return out


if __name__ == "__main__":
    build_sheets()
