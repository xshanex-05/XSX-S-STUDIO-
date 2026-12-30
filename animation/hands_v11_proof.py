"""Hands v11 proof: open-finger thickness, fist lobe/toe
separation, side-profile groove strength, PIP plate-ness.

Same-camera before/after (camera/framing/skin/background match
animation/hands_v10_proof.py cell3d).  `before` runs on the
unedited v10 tree, `after` on the v11 tree, then `sheets`
assembles output/final/hands-v11-before-after.png and
hands-v11-metrics.json.  Metrics are computed generically
from the returned meshes, so the same code measures both
trees.  No demo render, no visual approval claimed.

  python3 -m animation.hands_v11_proof before   # v10 tree
  python3 -m animation.hands_v11_proof after    # v11 tree
  python3 -m animation.hands_v11_proof sheets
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

from animation.hands_v10_proof import _palm_dorsal
from character.body3d import _envelope_grip_meshes, _hand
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
    """Free hand, fingers up (hands_v10_proof camera)."""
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
    ("open-dorsal", "3D OPEN dorsal",
     lambda: cell3d(0.05)),
    ("open-palm", "3D OPEN palm side",
     lambda: cell3d(0.05, palm=True)),
    ("open-clay", "3D OPEN dorsal clay geometry",
     lambda: cell3d(0.05, clay=True)),
    ("mid-grip-dorsal", "3D MID GRIP dorsal 0.55",
     lambda: cell3d(0.55)),
    ("fist-dorsal", "3D FIST dorsal grip 1.0",
     lambda: cell3d(1.0)),
    ("fist-front", "3D FIST front wrap + thumb",
     lambda: cell3d(1.0, palm=True, yaw=18, pitch=6)),
    ("fist-side", "3D FIST side profile",
     lambda: cell3d(1.0, yaw=78, pitch=-6)),
    ("fist-clay", "3D FIST dorsal clay geometry",
     lambda: cell3d(1.0, clay=True)),
]


# ---------------------------------------------------------------- metrics
def _lum(colors):
    return np.asarray(colors, float) @ np.array(
        [0.299, 0.587, 0.114])


def _r(x):
    return round(float(x), 6)


def _plate_frac(mesh):
    """Share of verts in the top 15% of the mesh's thinnest
    PCA axis -- a flat plate/disc scores high, a domed ridge
    low (same definition as hands_v10_proof)."""
    v = mesh.verts - mesh.verts.mean(0)
    cov = v.T @ v / len(v)
    _w, axes = np.linalg.eigh(cov)
    proj = v @ axes[:, 0]
    span = proj.max() - proj.min()
    if span <= 0:
        return 0.0
    return float((proj > proj.max() - 0.15 * span).mean())


def _finger_open(finger):
    """Open-finger thickness: per-ring across width (x span)
    and dorsal thickness (y span) over the 9 profile rings,
    against the finger's z length.  A stick scores a low
    width/length and a needle distal; a finger keeps width
    into the distal phalanx and a round tip."""
    n = len(finger.verts)
    seg = (n - 2) // 9
    widths, thicks, centres = [], [], []
    for i in range(9):
        ring = finger.verts[i * seg:(i + 1) * seg]
        widths.append(float(ring[:, 0].max() - ring[:, 0].min()))
        thicks.append(float(ring[:, 1].max() - ring[:, 1].min()))
        centres.append(ring.mean(0))
    length = float(finger.verts[:, 2].max()
                   - finger.verts[:, 2].min())
    return {
        "length_z": _r(length),
        "ring_widths_across": [_r(x) for x in widths],
        "ring_thickness_dorsal": [_r(x) for x in thicks],
        "prox_width_over_length": _r(widths[1] / length),
        "mid_width_over_length": _r(widths[3] / length),
        "distal_width_over_length": _r(widths[5] / length),
        "distal_over_prox_width": _r(widths[5] / widths[1]),
        "across_over_dorsal_prox": _r(widths[1] / thicks[1]),
        "tip_width_over_distal": _r(widths[7] / widths[5]),
        "pip_constriction_width": _r(
            widths[2] / (0.5 * (widths[1] + widths[3]))),
        "centre_x_ring1": _r(centres[1][0]),
    }


def _hand_metrics(grip):
    meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
                   grip=grip)
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    fingers = [m for m in meshes if m.name == "finger"]
    knuckles = [m for m in meshes if m.name == "knuckle"]
    grooves = [m for m in meshes if m.name == "finger-groove"]
    skin_lum = float(_lum(SKIN[None, :])[0])

    # MCP lobe/toe separation: neighbouring head width against
    # centre spacing (overlap >= 1 = one merged arc, < 1 =
    # separated toe lobes), dorsal/distal protrusion past the
    # palm loft, and lobe roundness (y span / x span).
    mcp = [knuckles[3 * i] for i in range(4)]
    mcp_c = [m.verts.mean(0) for m in mcp]
    mcp_span = [m.verts.max(0) - m.verts.min(0) for m in mcp]
    overlaps, gaps = [], []
    for i in range(3):
        spacing = abs(mcp_c[i][0] - mcp_c[i + 1][0])
        mean_w = 0.5 * (mcp_span[i][0] + mcp_span[i + 1][0])
        overlaps.append(mean_w / spacing)
        gaps.append(spacing - mean_w)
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
                "verts": int(len(m.verts)),
                "span": [_r(s) for s in span],
                "plate_frac": _r(_plate_frac(m)),
                "lum_range": _r(kl.max() - kl.min()),
                "ymax": _r(m.verts[:, 1].max()),
                "zmax": _r(m.verts[:, 2].max()),
            })
        joints[label] = rows
    dorsal = _palm_dorsal(palm)
    return {
        "verts": int(sum(len(m.verts) for m in meshes)),
        "faces": int(sum(len(m.faces) for m in meshes)),
        "counts": dict(sorted(Counter(
            m.name for m in meshes).items())),
        "bbox_min": [_r(x) for x in
                     np.vstack([m.verts for m in meshes]).min(0)],
        "bbox_max": [_r(x) for x in
                     np.vstack([m.verts for m in meshes]).max(0)],
        "fingers_open_profile": [_finger_open(f)
                                 for f in fingers],
        "mcp_lobe": {
            "overlap_width_over_spacing": [_r(x)
                                           for x in overlaps],
            "overlap_mean": _r(np.mean(overlaps)),
            "gap_mean": _r(np.mean(gaps)),
            "dorsal_protrusion_over_palm": _r(
                max(m.verts[:, 1].max() for m in mcp)
                - palm.verts[:, 1].max()),
            "distal_protrusion_over_palm": _r(
                max(m.verts[:, 2].max() for m in mcp)
                - palm.verts[:, 2].max()),
            "roundness_y_over_x_mean": _r(np.mean(
                [s[1] / s[0] for s in mcp_span])),
            "plate_frac_mean": _r(np.mean(
                [_plate_frac(m) for m in mcp])),
        },
        "joints": joints,
        "pip_plate_frac_mean": _r(np.mean(
            [r["plate_frac"] for r in joints["pip"]])),
        "dip_plate_frac_mean": _r(np.mean(
            [r["plate_frac"] for r in joints["dip"]])),
        "grooves": {
            # side-profile groove strength, components:
            # palm-loft valley depth (geometry) + the dark
            # finger-groove slot meshes (size x darkness)
            "adjacent_valley_depth_mid":
                dorsal["adjacent_valley_depth_mid"],
            "adjacent_valley_depth_distal":
                dorsal["adjacent_valley_depth_distal"],
            "knuckle_valley_depth":
                dorsal["knuckle_valley_depth"],
            "finger_groove_count": len(grooves),
            "finger_groove_darkness_mean": _r(np.mean([
                1.0 - _lum(m.colors).mean() / skin_lum
                for m in grooves])) if grooves else 0.0,
            "finger_groove_span_mean": [
                _r(x) for x in np.mean(
                    [m.verts.max(0) - m.verts.min(0)
                     for m in grooves], axis=0)]
            if grooves else [0.0, 0.0, 0.0],
        },
        "palm_dorsal": dorsal,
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
    lod = {}
    for detail in (1.0, 0.6, 0.4):
        meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1,
                       SKIN, grip=1.0, detail=detail)
        lod[f"detail_{detail}"] = {
            "verts": int(sum(len(m.verts) for m in meshes)),
            "faces": int(sum(len(m.faces) for m in meshes)),
            "counts": dict(sorted(Counter(
                m.name for m in meshes).items())),
        }
    open_m = _hand_metrics(0.05)
    profs = open_m["fingers_open_profile"]
    gaps = []
    for i in range(3):
        spacing = abs(profs[i]["centre_x_ring1"]
                      - profs[i + 1]["centre_x_ring1"])
        mean_w = 0.5 * (profs[i]["ring_widths_across"][1]
                        + profs[i + 1]["ring_widths_across"][1])
        gaps.append(spacing - mean_w)
    open_m["open_interfinger_gap_mean"] = _r(np.mean(gaps))
    open_m["mean_prox_width_over_length"] = _r(np.mean(
        [p["prox_width_over_length"] for p in profs]))
    open_m["mean_distal_width_over_length"] = _r(np.mean(
        [p["distal_width_over_length"] for p in profs]))
    return {
        "grip_0.05": open_m,
        "grip_0.55": _hand_metrics(0.55),
        "grip_1.0": _hand_metrics(1.0),
        "lod": lod,
        "envelope": {
            "verts": int(sum(len(m.verts) for m in env)),
            "faces": int(sum(len(m.faces) for m in env)),
            "sha256": _mesh_hash(env),
        },
    }


def render_set(tag):
    out = os.path.join(PREVIEW, f"hands-v11-{tag}")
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
            and isinstance(after, (int, float)) \
            and not isinstance(before, bool):
        return round(after - before, 6)
    return None


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    pairs = []
    for name, label, _fn in CELLS:
        for tag, ver in (("before", "v10"), ("after", "v11")):
            path = os.path.join(PREVIEW, f"hands-v11-{tag}",
                                name + ".png")
            pairs.append((f"{ver} {label}",
                          Image.open(path).convert("RGB")))
    _sheet(os.path.join(FINAL, "hands-v11-before-after.png"),
           "XSX STUDIO HANDS v11 - SAME-CAMERA v10 / v11",
           "thicker open fingers, merged fist knuckle arc, "
           "softer side grooves, PIP ridge not plate; "
           "clay = geometry only",
           pairs, cols=4)
    merged = {}
    for tag in ("before", "after"):
        with open(os.path.join(PREVIEW, f"hands-v11-{tag}",
                               "metrics.json")) as fh:
            merged[tag] = json.load(fh)
    merged["delta_after_minus_before"] = _delta(
        merged["before"], merged["after"])
    merged["envelope_identical"] = (
        merged["before"]["envelope"]["sha256"]
        == merged["after"]["envelope"]["sha256"])
    out = os.path.join(FINAL, "hands-v11-metrics.json")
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
