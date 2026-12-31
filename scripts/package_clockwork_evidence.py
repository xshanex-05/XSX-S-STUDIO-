"""Package Clockwork Garden evidence: contact sheets + summary.

Usage:
  python3 scripts/package_clockwork_evidence.py \
      --frames DIR --out DIR [--video MP4] [--fps 24]
Builds a phone-width (390px) story contact sheet from sampled
frames, a full-size keyframe sheet, and summary.json with frame
count, hashes of keyframes and (if given) video sha256.
Fails loudly if expected frames are missing.
"""
import argparse
import hashlib
import json
import os
import sys

from PIL import Image, ImageDraw

KEY_TIMES = [0.5, 2.0, 4.4, 6.8, 8.6, 10.0, 11.8, 13.8, 15.5]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sheet(paths, labels, width, cols, out):
    imgs = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        h = int(im.height * width / im.width)
        imgs.append(im.resize((width, h), Image.LANCZOS))
    rows = (len(imgs) + cols - 1) // cols
    cell_h = imgs[0].height + 22
    canvas = Image.new("RGB", (cols * width, rows * cell_h),
                       (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    for i, (im, label) in enumerate(zip(imgs, labels)):
        x, y = (i % cols) * width, (i // cols) * cell_h
        canvas.paste(im, (x, y + 22))
        draw.text((x + 6, y + 5), label, fill=(240, 240, 240))
    canvas.save(out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frames", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--video", default=None)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--expected-frames", type=int, default=384)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    paths, labels = [], []
    for t in KEY_TIMES:
        idx = min(int(t * a.fps), a.expected_frames - 1)
        p = os.path.join(a.frames, f"f{idx:04d}.png")
        if not os.path.isfile(p):
            print("MISSING FRAME", p, file=sys.stderr)
            return 1
        paths.append(p)
        labels.append(f"t={t:.1f}s f{idx}")
    phone = sheet(paths, labels, 390, 3,
                  os.path.join(a.out, "contact-phone390.png"))
    full = sheet(paths, labels, 480, 3,
                 os.path.join(a.out, "keyframes-full.png"))
    summary = {
        "keyframes": [{"time": t, "file": os.path.basename(p),
                       "sha256": sha256(p)}
                      for t, p in zip(KEY_TIMES, paths)],
        "contact_phone390": os.path.basename(phone),
        "keyframes_full": os.path.basename(full),
    }
    if a.video:
        if not os.path.isfile(a.video):
            print("MISSING VIDEO", a.video, file=sys.stderr)
            return 1
        summary["video"] = {"file": os.path.basename(a.video),
                            "bytes": os.path.getsize(a.video),
                            "sha256": sha256(a.video)}
    with open(os.path.join(a.out, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=2)
    print("EVIDENCE_DONE", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
