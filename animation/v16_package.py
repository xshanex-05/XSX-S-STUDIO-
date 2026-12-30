"""v16 package sheets + checkpoint + evidence zip (flat)."""
import os
import tarfile
import zipfile

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = os.path.join(ROOT, "output", "final")
FRAMES = os.path.join(ROOT, "output", "preview",
                      "props-sound-v16-frames")


def font(s):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(p, s) if os.path.exists(p) \
        else ImageFont.load_default()


def sheet(out, title, items, cols=4, w=390):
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


def build_sheets():
    v15 = Image.open(os.path.join(
        F, "xsx-props-sound-demo-v15.png"))
    v16 = Image.open(os.path.join(
        F, "xsx-props-sound-demo-v16.png"))
    sheet("xsx-v16-before-after-phone.png",
          "XSX v15 / v16 SIDE-BY-SIDE PHONE 390",
          [("v15", v15), ("v16", v16)], cols=2, w=390)
    v16.resize((390, 693)).save(os.path.join(
        F, "xsx-v16-cinematic-390.png"))
    print("wrote xsx-v16-cinematic-390.png")
    upper = (140, 300, 940, 1300)
    lower = (140, 900, 940, 1920)
    sheet("xsx-v16-strip-envelope-pocket.png",
          "ENVELOPE INTO POCKET 7.70-9.20s",
          [(f"{t:.2f}s", frame_at(t).crop(upper))
           for t in (7.70, 7.90, 8.10, 8.25, 8.40, 8.55,
                     8.70, 8.90, 9.10)],
          cols=5, w=312)
    sheet("xsx-v16-strip-walk-start-stop.png",
          "WALK START / STOP / RESTART",
          [(f"start {t:.1f}s", frame_at(t).crop(lower))
           for t in (0.0, 0.4, 0.8, 1.2)]
          + [(f"stop {t:.1f}s", frame_at(t).crop(lower))
             for t in (4.3, 4.7, 5.1, 5.5)]
          + [(f"restart {t:.1f}s", frame_at(t).crop(lower))
             for t in (10.3, 10.7, 11.1, 11.5)],
          cols=4, w=390)
    sheet("xsx-v16-character-sheet.png",
          "XSX v16 CHARACTER SHEET",
          [("FULL READ", v16),
           ("FACE", v16.crop((330, 180, 800, 650))),
           ("ENVELOPE HANDS", v16.crop((300, 620, 820, 1050))),
           ("WALK CARRY", frame_at(2.0))], cols=2, w=780)


SOURCE_DIRS = ("animation", "audio", "character", "core",
               "physics", "presets", "rendering", "rig",
               "scene", "story", "tests")


def build_checkpoint():
    out = os.path.join(ROOT, "checkpoints",
                       "xsx-studio-v16-source.tar.gz")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for d in SOURCE_DIRS:
            for base, dirs, files in os.walk(os.path.join(ROOT, d)):
                dirs[:] = [x for x in dirs if x != "__pycache__"]
                for fn in sorted(files):
                    if fn.endswith((".pyc", ".zip", ".tar.gz")):
                        continue
                    path = os.path.join(base, fn)
                    tar.add(path, arcname=os.path.relpath(path, ROOT))
        for fn in sorted(os.listdir(ROOT)):
            if fn.endswith(".md") or fn == "main.py":
                tar.add(os.path.join(ROOT, fn), arcname=fn)
    print("wrote", out, os.path.getsize(out))
    return out


def build_evidence(checkpoint):
    out = os.path.join(F, "xsx-v16-evidence.zip")
    names = [
        "xsx-props-sound-demo-v16.mp4",
        "xsx-props-sound-demo-v16.png",
        "xsx-v16-before-after-phone.png",
        "xsx-v16-cinematic-390.png",
        "xsx-v16-strip-envelope-pocket.png",
        "xsx-v16-strip-walk-start-stop.png",
        "xsx-v16-character-sheet.png",
        "xsx-v16-report.md",
        "xsx-v16-audio-metrics.json",
    ]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.write(os.path.join(F, name), arcname=name)
        z.write(checkpoint, arcname="xsx-studio-v16-source.tar.gz")
    print("wrote", out, os.path.getsize(out))
    return out


if __name__ == "__main__":
    build_sheets()
    build_evidence(build_checkpoint())
