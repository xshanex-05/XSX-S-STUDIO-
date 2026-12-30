"""Hands v9 3D proof (Part C): fist/palm in character/body3d.py.

Same-camera before/after.  `before` renders on the v8
checkpoint extract (copy this file into the extract's
animation/ and point XSX_PREVIEW_DIR at the package
output/preview), `after` on the live tree, then `sheets`
assembles output/final/hands-v9-3d-before-after.png and
hands-v9-3d-metrics.json.  Camera/framing/skin/background
match animation/hands_v5_proof.py cell3d exactly.  The 2D
painter (character/hands.py) is not touched or imported.
No demo render, no visual approval claimed.

  XSX_PREVIEW_DIR=<pkg>/output/preview \
      python3 -m animation.hands_v9_3d_proof before
  python3 -m animation.hands_v9_3d_proof after
  python3 -m animation.hands_v9_3d_proof sheets
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, build_body)
from presets.detective import PRESETS
from rendering.mesh_renderer import Mesh, painterly_finish, \
    render_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
BG = (13, 18, 30)
SKIN = np.array([196, 152, 118.0])
CW, CH = 560, 640


def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(
        f"/usr/share/fonts/truetype/dejavu/{name}", size)


def _rot(meshes, yaw=0.0, pitch=0.0, roll=0.0):
    def m(axis, deg):
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        if axis == "y":
            return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        if axis == "x":
            return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
        return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    r = m("z", roll) @ m("x", pitch) @ m("y", yaw)
    return [Mesh(mesh.verts @ r.T, mesh.faces, mesh.colors,
                 mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name)
            for mesh in meshes]


def cell3d(grip, palm=False, yaw=0.0, pitch=0.0, clay=False):
    """Free hand, fingers up (hands_v5_proof camera)."""
    meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
                   grip=grip)
    if palm:
        meshes = _rot(meshes, yaw=yaw, pitch=-78 + pitch, roll=4)
    else:
        meshes = _rot(meshes, yaw=180)
        meshes = _rot(meshes, yaw=yaw, pitch=78 + pitch, roll=-4)
    img = render_meshes(
        meshes, (CW, CH), focal=CH * 4.4, center=(0, 0.14),
        cam_dist=3.2, background=Image.new("RGB", (CW, CH), BG),
        mode="clay" if clay else "painterly")
    return img if clay else painterly_finish(
        img, grain=3.5, vignette=0.25)


CELLS = [
    ("fist-dorsal", "3D FIST dorsal grip 1.0",
     lambda: cell3d(1.0)),
    ("fist-dorsal-3q", "3D FIST dorsal three-quarter",
     lambda: cell3d(1.0, yaw=32, pitch=-14)),
    ("fist-front", "3D FIST front wrap + thumb",
     lambda: cell3d(1.0, palm=True, yaw=18, pitch=6)),
    ("fist-side", "3D FIST side profile",
     lambda: cell3d(1.0, yaw=78, pitch=-6)),
    ("open-dorsal", "3D OPEN dorsal",
     lambda: cell3d(0.05)),
    ("open-palm", "3D OPEN palm side",
     lambda: cell3d(0.05, palm=True)),
    ("mid-grip-dorsal", "3D MID GRIP dorsal 0.55",
     lambda: cell3d(0.55)),
    ("fist-dorsal-clay", "3D FIST dorsal clay geometry",
     lambda: cell3d(1.0, clay=True)),
]


# ---------------------------------------------------------------- metrics
def _lum(colors):
    return np.asarray(colors, float) @ np.array(
        [0.299, 0.587, 0.114])


def _r(x):
    return round(float(x), 6)


def _hand_metrics(grip):
    meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
                   grip=grip)
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    v = palm.verts
    widths, dorsal_ymax = {}, {}
    for z0, z1 in ((-0.03, 0.0), (0.0, 0.04), (0.04, 0.08),
                   (0.08, 0.12), (0.12, 0.16), (0.16, 0.20),
                   (0.20, 0.22)):
        sel = v[(v[:, 2] >= z0) & (v[:, 2] < z1)]
        key = f"z{z0:+.2f}_{z1:+.2f}"
        widths[key] = _r(sel[:, 0].max() - sel[:, 0].min()) \
            if len(sel) else None
        dorsal_ymax[key] = _r(sel[:, 1].max()) if len(sel) \
            else None
    # metacarpal stripe amplitude: dorsal vertex luminance at
    # plane centres vs valley centres, mid/distal palm
    sel = (v[:, 1] > 0.014) & (v[:, 2] > 0.0) & (v[:, 2] < 0.16)
    lum = _lum(palm.colors)

    def _bin_mean(centers):
        vals = []
        for c in centers:
            s = sel & (np.abs(v[:, 0] - c) < 0.008)
            if s.sum():
                vals.append(lum[s].mean())
        return float(np.mean(vals)) if vals else float("nan")

    plane = _bin_mean((0.07, 0.023, -0.023, -0.07))
    valley = _bin_mean((0.047, 0.0, -0.047))
    knuckles = [m for m in meshes if m.name == "knuckle"]
    joints = {}
    for label, idx in (("mcp", range(0, 12, 3)),
                       ("pip", range(1, 12, 3)),
                       ("dip", range(2, 12, 3))):
        rows = []
        for i in idx:
            m = knuckles[i]
            span = m.verts.max(0) - m.verts.min(0)
            kl = _lum(m.colors)
            rows.append({
                "span": [_r(s) for s in span],
                "aspect_z_x": _r(span[2] / span[0]),
                "ymax": _r(m.verts[:, 1].max()),
                "zmax": _r(m.verts[:, 2].max()),
                "lum_std": _r(kl.std()),
                "lum_range": _r(kl.max() - kl.min()),
            })
        joints[label] = rows
    fingers = [m for m in meshes if m.name == "finger"]
    thumb = [m for m in meshes if m.name == "thumb"][0]
    return {
        "mesh_count": len(meshes),
        "verts": int(sum(len(m.verts) for m in meshes)),
        "faces": int(sum(len(m.faces) for m in meshes)),
        "counts": dict(sorted(Counter(
            m.name for m in meshes).items())),
        "palm_verts": int(len(palm.verts)),
        "palm_bbox_min": [_r(x) for x in v.min(0)],
        "palm_bbox_max": [_r(x) for x in v.max(0)],
        "palm_length_width_ratio": _r(
            (v[:, 2].max() - v[:, 2].min())
            / (v[:, 0].max() - v[:, 0].min())),
        "palm_width_slices": widths,
        "palm_dorsal_ymax_slices": dorsal_ymax,
        "metacarpal_plane_lum": _r(plane),
        "metacarpal_valley_lum": _r(valley),
        "metacarpal_stripe_diff_lum": _r(plane - valley),
        "dorsal_lum_std": _r(lum[sel].std()),
        "joints": joints,
        "finger_zmax": [_r(m.verts[:, 2].max())
                        for m in fingers],
        "finger_ymin": [_r(m.verts[:, 1].min())
                        for m in fingers],
        "thumb_xmin": _r(thumb.verts[:, 0].min()),
        "thumb_ymin": _r(thumb.verts[:, 1].min()),
    }


def _mesh_hash(meshes):
    h = hashlib.sha256()
    for m in meshes:
        h.update(m.name.encode())
        h.update(np.round(m.verts, 6).tobytes())
        h.update(np.round(m.colors, 4).tobytes())
        h.update(np.asarray(m.faces, int).tobytes())
    return h.hexdigest()


def metrics():
    env = _envelope_grip_meshes(np.zeros(3), SKIN, tightness=0.85)
    p, wd = PRESETS["detective"]
    body = {}
    for label, pose in (
            ("stand", BodyPose()),
            ("walk", BodyPose(walk_phase=1.3, walk_amp=1.0)),
            ("envelope", BodyPose(hold_envelope=0.85))):
        meshes = build_body(p, wd, pose)
        allv = np.vstack([m.verts for m in meshes])
        body[label] = {
            "mesh_count": len(meshes),
            "verts": int(sum(len(m.verts) for m in meshes)),
            "bbox_min": [_r(x) for x in allv.min(0)],
            "bbox_max": [_r(x) for x in allv.max(0)],
            "finger_count": sum(1 for m in meshes
                                if m.name == "finger"),
            "grip_finger_count": sum(
                1 for m in meshes if m.name == "grip-finger"),
        }
    return {
        "grip_1.0": _hand_metrics(1.0),
        "grip_0.55": _hand_metrics(0.55),
        "grip_0.05": _hand_metrics(0.05),
        "envelope": {
            "mesh_count": len(env),
            "verts": int(sum(len(m.verts) for m in env)),
            "sha256": _mesh_hash(env),
            "counts": dict(sorted(Counter(
                m.name for m in env).items())),
        },
        "body": body,
    }


def render_set(tag):
    out = os.path.join(PREVIEW, f"hands-v9-3d-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, fn in CELLS:
        fn().save(os.path.join(out, name + ".png"))
        print(tag, name, flush=True)
    with open(os.path.join(out, "metrics.json"), "w") as fh:
        json.dump(metrics(), fh, indent=1, sort_keys=True)
    print(tag, "metrics", flush=True)


def _sheet(path, title, subtitle, cells, cols=4):
    rows = math.ceil(len(cells) / cols)
    header, label_h = 104, 44
    out = Image.new("RGB", (cols * CW,
                            header + rows * (CH + label_h)),
                    (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 22), title, font=_font(34),
           fill=(240, 230, 210))
    d.text((28, 66), subtitle, font=_font(19, bold=False),
           fill=(150, 170, 200))
    for i, (label, img) in enumerate(cells):
        x = (i % cols) * CW
        y = header + (i // cols) * (CH + label_h)
        out.paste(img.resize((CW, CH)), (x, y))
        d.rectangle([x, y + CH, x + CW, y + CH + label_h],
                    fill=(10, 16, 28))
        d.text((x + 14, y + CH + 11), label, font=_font(19),
               fill=(235, 225, 205))
        d.rectangle([x, y, x + CW - 1, y + CH + label_h - 1],
                    outline=(38, 58, 84), width=2)
    out.save(path)
    print("wrote", path, out.size)


def _delta(before, after):
    if isinstance(before, dict) and isinstance(after, dict):
        return {k: _delta(before[k], after[k])
                for k in before if k in after}
    if isinstance(before, list) and isinstance(after, list) \
            and len(before) == len(after):
        return [_delta(b, a) for b, a in zip(before, after)]
    if isinstance(before, (int, float)) \
            and isinstance(after, (int, float)):
        return round(after - before, 6)
    return None


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    pairs = []
    for name, label, _fn in CELLS:
        for tag, ver in (("before", "v8"), ("after", "v9")):
            path = os.path.join(PREVIEW, f"hands-v9-3d-{tag}",
                                name + ".png")
            pairs.append((f"{ver} {label}",
                          Image.open(path).convert("RGB")))
    _sheet(os.path.join(FINAL, "hands-v9-3d-before-after.png"),
           "XSX STUDIO HANDS v9 3D - SAME-CAMERA v8 / v9",
           "knuckles re-axed to anatomy, palm de-egged, "
           "metacarpal planes broad/faint/converging; "
           "clay = geometry only",
           pairs, cols=4)
    merged = {}
    for tag in ("before", "after"):
        with open(os.path.join(PREVIEW, f"hands-v9-3d-{tag}",
                               "metrics.json")) as fh:
            merged[tag] = json.load(fh)
    merged["delta_after_minus_before"] = _delta(
        merged["before"], merged["after"])
    ckpt = os.path.join(ROOT, "checkpoints",
                        "xsx-studio-v8-source.tar.gz")
    if os.path.exists(ckpt):
        with open(ckpt, "rb") as fh:
            merged["v8_checkpoint_sha256"] = hashlib.sha256(
                fh.read()).hexdigest()
    merged["envelope_identical"] = (
        merged["before"]["envelope"]["sha256"]
        == merged["after"]["envelope"]["sha256"])
    out = os.path.join(FINAL, "hands-v9-3d-metrics.json")
    with open(out, "w") as fh:
        json.dump(merged, fh, indent=1, sort_keys=True)
    print("wrote", out,
          "envelope_identical", merged["envelope_identical"])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    else:
        raise SystemExit(f"unknown command {cmd}")
