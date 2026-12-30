"""Phase 7 proof renders for GPTWeb review (isolated, not film).

Every deliverable GPTWeb required, each rendered from the same
procedural mesh + depth-buffered renderer, detective preset only:
topology/wireframe, front/three-quarter/profile, independent
yaw/pitch/roll axes, expression sheet, viseme sheet, clay/normals/
depth-buffer geometry proof, direct v6.9 comparison, turntable
animation and a separate speaking animation.  Nothing here is
integrated into the full film; proof passes or fails on its own.
"""
from __future__ import annotations

import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from animation.head3d_motion import blink_train, noir_backdrop, track, \
    viseme_at
from character.head3d import compose, pose_character
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes
from story.episode import SPEAKING_PROOF

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
BG_DARK = (16, 21, 32)


def _font(size, bold=True):
    path = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    return ImageFont.truetype(path, size)


def render_cell(size=(540, 620), preset="detective", state=None,
                yaw=0, pitch=0, roll=0, mode="painterly",
                wireframe=False, wire_stride=6, backdrop=None,
                focal_mult=1.0, center=(0, -0.34), mesh_names=None,
                finish=True, return_depth=False):
    """One proof cell through the depth-buffered renderer."""
    p, wd = PRESETS[preset]
    st = state or compose("determined")
    meshes = pose_character(p, wd, st, yaw, pitch, roll)
    if mesh_names is not None:
        meshes = [m for m in meshes if m.name in mesh_names]
    w, h = size
    bg = backdrop if backdrop is not None else \
        Image.new("RGB", size, BG_DARK)
    if bg.size != size:
        bg = bg.resize(size, Image.LANCZOS)
    out = render_meshes(meshes, size, focal=h * 1.82 * focal_mult,
                        center=center, background=bg, mode=mode,
                        wireframe=wireframe, wire_stride=wire_stride,
                        return_depth=return_depth)
    if return_depth:
        img, depth = out
        return (painterly_finish(img, grain=4.5, vignette=0.30)
                if finish and mode == "painterly" else img), depth
    if finish and mode == "painterly":
        out = painterly_finish(out, grain=4.5, vignette=0.30)
    return out


def _sheet(path, title, subtitle, cells, cols, cw, ch):
    """cells: [(label, PIL image cw x ch), ...]"""
    rows = math.ceil(len(cells) / cols)
    header, label_h = 112, 48
    sheet = Image.new("RGB", (cols * cw, header + rows * (ch + label_h)),
                      (8, 12, 22))
    d = ImageDraw.Draw(sheet)
    d.text((30, 22), title, font=_font(36), fill=(240, 228, 205))
    d.text((32, 68), subtitle, font=_font(20, bold=False),
           fill=(158, 178, 205))
    for i, (label, img) in enumerate(cells):
        x = (i % cols) * cw
        y = header + (i // cols) * (ch + label_h)
        sheet.paste(img.resize((cw, ch), Image.LANCZOS), (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(13, 19, 33))
        d.text((x + 16, y + ch + 11), label, font=_font(22),
               fill=(235, 220, 200))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 56, 80), width=2)
    sheet.save(path)
    return path


def _mesh_stats():
    p, wd = PRESETS["detective"]
    meshes = pose_character(p, wd, compose("determined"))
    head = [m for m in meshes if m.name == "head"][0]
    return (f"head mesh {len(head.verts):,} verts / "
            f"{len(head.faces):,} tris (150 density-warped rows; v7 was "
            f"92+46=138 sampled rows, x 120 around)  |  "
            f"full character {sum(len(m.faces) for m in meshes):,} tris"
            f" in {len(meshes)} meshes")


# ---------------------------------------------------------------- sheets

def render_wireframe(path):
    cw, ch = 640, 720
    cells = []
    for label, yaw in (("HEAD ONLY / FRONT", 0),
                       ("HEAD ONLY / THREE-QUARTER", 38),
                       ("HEAD ONLY / PROFILE", 82)):
        cells.append((label, render_cell(
            (cw, ch), yaw=yaw, mode="clay", wireframe=True,
            wire_stride=6, mesh_names=("head", "ear", "inner-ear"),
            finish=False)))
    for label, yaw in (("FULL CHARACTER / FRONT", 0),
                       ("FULL CHARACTER / THREE-QUARTER", 38),
                       ("FULL CHARACTER / PROFILE", 82)):
        cells.append((label, render_cell(
            (cw, ch), yaw=yaw, mode="clay", wireframe=True,
            wire_stride=6, finish=False)))
    return _sheet(path, "XSX STUDIO v7  -  HEAD TOPOLOGY / WIREFRAME",
                  _mesh_stats() + "  |  clay + wireframe, no texture",
                  cells, cols=3, cw=cw, ch=ch)


def render_axes(path):
    cw, ch = 432, 500
    bg = noir_backdrop((cw, ch), seed=5)
    cells = []
    for yaw in (-90, -45, 0, 45, 90):
        cells.append((f"YAW {yaw:+d}  (pitch 0, roll 0)", render_cell(
            (cw, ch), yaw=yaw, backdrop=bg)))
    for pitch in (-30, -15, 0, 15, 30):
        cells.append((f"PITCH {pitch:+d}  (yaw 0, roll 0)", render_cell(
            (cw, ch), pitch=pitch, backdrop=bg)))
    for roll in (-30, -15, 0, 15, 30):
        cells.append((f"ROLL {roll:+d}  (yaw 0, pitch 0)", render_cell(
            (cw, ch), roll=roll, backdrop=bg)))
    return _sheet(path, "XSX STUDIO v7  -  INDEPENDENT AXIS TESTS",
                  "one axis moves at a time; the other two stay at 0  |  "
                  "true 3D rotation, depth-buffered",
                  cells, cols=5, cw=cw, ch=ch)


def render_expressions(path):
    cw, ch = 540, 620
    bg = noir_backdrop((cw, ch), seed=5)
    cells = []
    for name in ("neutral", "determined", "angry", "grief",
                 "smile", "tired", "surprised"):
        cells.append((name.upper(), render_cell(
            (cw, ch), state=compose(name), yaw=24, pitch=3,
            backdrop=bg)))
    cells.append(("BLINK (neutral, lids shut)", render_cell(
        (cw, ch), state=compose("neutral", blink=1.0), yaw=24,
        pitch=3, backdrop=bg)))
    return _sheet(path, "XSX STUDIO v7  -  EXPRESSION SHEET",
                  "expression morphs on the 3D mesh, same camera "
                  "(yaw +24) for every cell",
                  cells, cols=4, cw=cw, ch=ch)


def render_visemes(path):
    cw, ch = 432, 500
    bg = noir_backdrop((cw, ch), seed=5)
    cells = []
    for name in ("rest", "MBP", "A", "E", "I",
                 "O", "U", "FV", "closed"):
        cells.append((f"VISEME {name}", render_cell(
            (cw, ch), state=compose("neutral", name), yaw=16, pitch=2,
            backdrop=bg, focal_mult=1.22, center=(0, -0.16))))
    cells.append(("SMILE + A (compose)", render_cell(
        (cw, ch), state=compose("smile", "A"), yaw=16, pitch=2,
        backdrop=bg, focal_mult=1.22, center=(0, -0.16))))
    return _sheet(path, "XSX STUDIO v7  -  VISEME SHEET",
                  "lip-sync targets: jaw rotation + lip morphs + mouth "
                  "cavity/teeth/tongue, closer framing",
                  cells, cols=5, cw=cw, ch=ch)


def render_clay(path):
    cw, ch = 640, 720
    cells = []
    for label, yaw in (("CLAY / FRONT", 0),
                       ("CLAY / THREE-QUARTER", 38),
                       ("CLAY / PROFILE", 82)):
        cells.append((label, render_cell(
            (cw, ch), yaw=yaw, mode="clay", finish=False)))
    cells.append(("NORMALS / THREE-QUARTER", render_cell(
        (cw, ch), yaw=38, mode="normals", finish=False)))
    img, depth = render_cell((cw, ch), yaw=38, mode="clay",
                             finish=False, return_depth=True)
    # depth buffer visualised: near = bright.  w = 1/(cam_dist - z)
    d = depth.copy()
    hit = d > 0
    lo, hi = np.percentile(d[hit], [2, 98]) if hit.any() else (0, 1)
    grey = np.zeros_like(d)
    grey[hit] = np.clip((d[hit] - lo) / max(hi - lo, 1e-9), 0, 1)
    cells.append(("DEPTH BUFFER / THREE-QUARTER (near = bright)",
                  Image.fromarray((grey * 255).astype(np.uint8))
                  .convert("RGB")))
    cells.append(("CLAY / BACK YAW 170 PITCH 25 (occlusion)",
                  render_cell((cw, ch), yaw=170, pitch=25, mode="clay",
                              finish=False)))
    return _sheet(path, "XSX STUDIO v7  -  CLAY / NORMALS / DEPTH PROOF",
                  "geometry with no texture, colour or post to hide "
                  "behind  |  per-pixel z-buffer, order-independent",
                  cells, cols=3, cw=cw, ch=ch)


def render_vs_v69(path):
    """Direct comparison at matching angles.  v6.9 left column is
    cropped from the shipped v6.9 face-closeup sheet (determined,
    2D morph yaw 0.55 / 1.0); its front cell does not exist, so the
    front row uses the v6 r3 sheet front/neutral cell and says so.
    v7 right column renders the same nominal angles (0 / +38 / +82
    degrees -- the angles the v7 sheet used for 3/4 and profile)."""
    cw, ch = 640, 720
    closeup = Image.open(os.path.join(FINAL, "face-closeup-v6-9.png"))
    # closeup layout: header 104, cells 720x860, cell0 profile, cell1 3/4
    prof69 = closeup.crop((60, 144, 660, 904))
    tq69 = closeup.crop((780, 144, 1380, 904))
    r3 = Image.open(os.path.join(FINAL, "face-sheet-v6-r3.png"))
    front69 = r3.crop((20, 124, 520, 804))  # FRONT / NEUTRAL cell
    bg = noir_backdrop((cw, ch), seed=5)
    cells = [
        ("v6.9 2D / FRONT (r3 sheet, neutral*)", front69),
        ("v7 3D / FRONT yaw 0 (determined)", render_cell(
            (cw, ch), yaw=0, backdrop=bg, focal_mult=1.48,
            center=(0, -0.02))),
        ("v6.9 2D / THREE-QUARTER (morph yaw 0.55)", tq69),
        ("v7 3D / THREE-QUARTER yaw +38", render_cell(
            (cw, ch), yaw=38, backdrop=bg, focal_mult=1.48,
            center=(0, -0.02))),
        ("v6.9 2D / PROFILE (morph yaw 1.0)", prof69),
        ("v7 3D / PROFILE yaw +82", render_cell(
            (cw, ch), yaw=82, backdrop=bg, focal_mult=1.48,
            center=(0, -0.02))),
    ]
    return _sheet(
        path, "XSX STUDIO  -  v6.9 2D RIG  vs  v7 TRUE 3D HEAD",
        "*v6.9 closeup sheet has no front cell; front-left is the v6 r3 "
        "front/neutral cell (same 2D rig).  Angles matched nominally.",
        cells, cols=2, cw=cw, ch=ch)


# ---------------------------------------------------------------- videos

def _write_video(path, frames, size, fps=30):
    w, h = size
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-crf", "17", "-preset", "medium",
           "-g", str(fps * 2), "-movflags", "+faststart", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        for img in frames:
            proc.stdin.write(np.asarray(img, np.uint8).tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed rc={proc.returncode}")
    return path


def _overlay(img, top, bottom=None):
    d = ImageDraw.Draw(img, "RGBA")
    w, h = img.size
    d.rectangle([0, 0, w, 64], fill=(6, 10, 18, 190))
    d.text((28, 16), top, font=_font(30), fill=(240, 228, 205))
    if bottom:
        d.rectangle([0, h - 72, w, h], fill=(6, 10, 18, 190))
        d.text((28, h - 56), bottom, font=_font(30),
               fill=(160, 220, 255))
    return img


def render_turntable_v7(path, seconds=8.0, fps=30, size=(1080, 1920)):
    """Pure rotation proof: yaw sweep, then pitch, then roll, each
    isolated and labelled.  No speaking (that is its own video)."""
    bg = noir_backdrop(size, seed=11)

    def frames():
        for i in range(int(seconds * fps)):
            t = i / fps
            if t < 4.0:
                yaw = track(t, [(0, -80), (4.0, 80)])
                pitch = roll = 0.0
                label = f"TURNTABLE  -  YAW {yaw:+.0f} deg"
            elif t < 5.0:
                yaw = track(t, [(4.0, 80), (5.0, 24)])
                pitch = roll = 0.0
                label = "TURNTABLE  -  RETURN"
            elif t < 6.4:
                yaw, roll = 24.0, 0.0
                pitch = track(t, [(5.0, 0), (5.5, 24), (6.0, -14),
                                  (6.4, 0)])
                label = f"PITCH {pitch:+.0f} deg  (yaw held +24)"
            elif t < 7.4:
                yaw, pitch = 24.0, 0.0
                roll = track(t, [(6.4, 0), (6.8, -16), (7.15, 16),
                                 (7.4, 0)])
                label = f"ROLL {roll:+.0f} deg  (yaw held +24)"
            else:
                yaw = track(t, [(7.4, 24), (8.0, 34)])
                pitch, roll = -3.0, 2.0
                label = "SETTLE  -  DETERMINED"
            st = compose("determined", blink=blink_train(
                t, starts=(1.4, 3.6, 5.8, 7.6)))
            img = render_cell(size, state=st, yaw=yaw, pitch=pitch,
                              roll=roll, backdrop=bg)
            yield _overlay(img, label,
                           "XSX v7  -  depth-buffered 3D head")
    return _write_video(path, frames(), size, fps)


def render_speaking_v7(path, fps=30, size=(1080, 1350)):
    """Speaking proof driven by story/episode.py data: dialogue
    viseme track + expression arc + small head motion + blink/gaze.
    Viseme label burned in so motion can be inspected frame by
    frame.  Silent: lip-sync shapes only, no audio claim."""
    ep = SPEAKING_PROOF
    bg = noir_backdrop(size, signs=ep.signs, seed=7)

    def frames():
        for i in range(int(ep.seconds * fps)):
            t = i / fps
            prev, cur, w = viseme_at(t, dialogue=ep.dialogue)
            expr = "determined" if t >= 5.6 else "neutral"
            ew = 1.0 if t < 5.6 else min(1.0, (t - 5.6) / 0.5)
            blink = blink_train(t, starts=(0.9, 2.6, 4.3, 5.9))
            gaze = (track(t, [(0, 0), (2.0, -0.45), (3.8, 0.4),
                              (5.6, 0.1), (6.5, 0.25)]),
                    track(t, [(0, 0), (3.0, -0.25), (5.6, 0.15)]))
            base = compose(expr, prev, expr_w=ew, blink=blink,
                           gaze=gaze)
            target = compose(expr, cur, expr_w=ew, blink=blink,
                             gaze=gaze)
            st = base.blended(target, w)
            yaw = track(t, [(0, -10), (2.2, 12), (4.4, -6),
                            (6.5, 18)])
            pitch = track(t, [(0, 3), (1.8, 7), (3.6, 0),
                              (5.6, 2), (6.5, -3)])
            roll = track(t, [(0, 0), (2.6, -4), (4.8, 3), (6.5, 0)])
            img = render_cell(size, preset=ep.preset, state=st,
                              yaw=yaw, pitch=pitch, roll=roll,
                              backdrop=bg, focal_mult=1.12,
                              center=(0, -0.22))
            yield _overlay(
                img, "SPEAKING PROOF  -  VISEME LIP-SYNC (silent)",
                f"viseme {cur}   expression {expr}   t={t:.1f}s")
    return _write_video(path, frames(), size, fps)


PROOF_SHEETS = [
    ("head3d-wireframe-v7.png", render_wireframe),
    ("head3d-axes-v7.png", render_axes),
    ("head3d-expressions-v7.png", render_expressions),
    ("head3d-visemes-v7.png", render_visemes),
    ("head3d-clay-v7.png", render_clay),
    ("head3d-vs-v69-v7.png", render_vs_v69),
]


def render_all_proof(final_dir=FINAL, videos=True):
    os.makedirs(final_dir, exist_ok=True)
    out = []
    for name, fn in PROOF_SHEETS:
        out.append(fn(os.path.join(final_dir, name)))
        print("wrote", out[-1], flush=True)
    if videos:
        out.append(render_turntable_v7(os.path.join(
            final_dir, "head3d-turntable-v7.mp4")))
        print("wrote", out[-1], flush=True)
        out.append(render_speaking_v7(os.path.join(
            final_dir, "head3d-speaking-v7.mp4")))
        print("wrote", out[-1], flush=True)
    return out
