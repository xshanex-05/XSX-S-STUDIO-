"""Hands v10 proof: palm dorsal anatomy + finger lobes + cost.

Same-camera before/after.  `before` is run on the unedited v9
tree (captures preview/hands-v10-before + metrics first),
`after` on the v10 tree, then `sheets` assembles
output/final/hands-v10-before-after.png and
hands-v10-metrics.json.  Camera/framing/skin/background match
animation/hands_v9_3d_proof.py cell3d exactly, so v9/v10 cells
are directly comparable.  Metrics are computed generically
from the returned meshes (no v10-only internals), so the same
code measures the before tree; the LOD probe falls back
cleanly when _hand has no `detail` parameter yet (v9).
No demo render, no visual approval claimed.

  python3 -m animation.hands_v10_proof before   # v9 tree
  python3 -m animation.hands_v10_proof after    # v10 tree
  python3 -m animation.hands_v10_proof sheets
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time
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
    """Free hand, fingers up (hands_v9_3d_proof camera)."""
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


def _palm_dorsal(palm):
    """Dorsal height samples over the palm loft (side=1 hand,
    wrist at origin, fingers +z, dorsal +y; palm centre z=0.10,
    loft z = -0.045 + 0.260*t, x ~ uu * half-width(t)).
    Height at a target (uu, t) = inverse-distance weighted
    dorsal surface height at that loft parameter (x follows
    the loft's superellipse across mapping |uu|^0.84, so
    metacarpal plane/valley targets land on the ridges and
    grooves, not beside them).  Eminence/arch/valley relief
    is read off these samples, so a smooth slab scores
    near zero."""
    v = palm.verts
    hw_prof = ((0.0, 0.046), (0.30, 0.080), (0.62, 0.090),
               (1.0, 0.084))
    dorsal = v[v[:, 1] > 0.002]

    def height(uu, t):
        hw = float(np.interp(t, [p[0] for p in hw_prof],
                             [p[1] for p in hw_prof]))
        tx = math.copysign(abs(uu) ** 0.84, uu) * hw
        tz = -0.045 + 0.260 * t
        d = np.hypot((dorsal[:, 0] - tx) / 0.012,
                     (dorsal[:, 2] - tz) / 0.016)
        idx = np.argsort(d)[:6]
        w = 1.0 / (d[idx] + 0.25) ** 2
        return float((dorsal[idx, 1] * w).sum() / w.sum())

    pts = {
        "thenar_dorsal": height(0.68, 0.34),
        "hypothenar_dorsal": height(-0.72, 0.42),
        "centre_proximal": height(0.0, 0.38),
        "mc2_plane": height(0.26, 0.62),
        "mc3_plane": height(-0.26, 0.62),
        "radial_border": height(0.92, 0.62),
        "ulnar_border": height(-0.92, 0.62),
        "distal_plane_mean": float(np.mean([
            height(u, 0.86) for u in (0.78, 0.26, -0.26, -0.78)])),
        "distal_valley_mean": float(np.mean([
            height(u, 0.86) for u in (0.52, 0.0, -0.52)])),
        "mid_plane_mean": float(np.mean([
            height(u, 0.62) for u in (0.78, 0.26, -0.26, -0.78)])),
        "mid_valley_mean": float(np.mean([
            height(u, 0.62) for u in (0.52, 0.0, -0.52)])),
    }
    pts["thenar_relief"] = pts["thenar_dorsal"] \
        - pts["centre_proximal"]
    pts["hypothenar_relief"] = pts["hypothenar_dorsal"] \
        - pts["centre_proximal"]
    # eminence shoulders: proximal border fullness against
    # the same border distally (a slab border falls smoothly
    # with the loft profile; an eminence holds up proximally
    # then steps down), plus radial/ulnar asymmetry
    pts["thenar_shoulder"] = pts["thenar_dorsal"] \
        - height(0.68, 0.78)
    pts["hypothenar_shoulder"] = pts["hypothenar_dorsal"] \
        - height(-0.72, 0.80)
    pts["eminence_asymmetry"] = pts["thenar_dorsal"] \
        - pts["hypothenar_dorsal"]
    pts["transverse_arch"] = 0.5 * (pts["mc2_plane"]
                                    + pts["mc3_plane"]) \
        - 0.5 * (pts["radial_border"] + pts["ulnar_border"])
    pts["knuckle_valley_depth"] = pts["distal_plane_mean"] \
        - pts["distal_valley_mean"]
    pts["mid_valley_depth"] = pts["mid_plane_mean"] \
        - pts["mid_valley_mean"]
    # adjacent valley depth: each valley against its own
    # neighbouring ridges (the plane/valley means above mix
    # in the transverse arch slope, so outer planes drag the
    # mean down; this is the local groove depth).  Added
    # after the v9 before-capture, so before/after delta
    # has no entry for these -- after values only.
    for label, t in (("mid", 0.62), ("distal", 0.86)):
        planes = {u: height(u, t)
                  for u in (0.78, 0.26, -0.26, -0.78)}
        valleys = {u: height(u, t) for u in (0.52, 0.0, -0.52)}
        pts[f"adjacent_valley_depth_{label}"] = float(np.mean([
            0.5 * (planes[0.78] + planes[0.26]) - valleys[0.52],
            0.5 * (planes[0.26] + planes[-0.26]) - valleys[0.0],
            0.5 * (planes[-0.26] + planes[-0.78])
            - valleys[-0.52]]))
    # dorsal relief: std of height-map bins after removing the
    # per-t mean (longitudinal slope) -- slab ~0, anatomy >0
    bins = []
    for t in (0.25, 0.40, 0.55, 0.70, 0.85):
        row = [height(u, t) for u in
               (-0.85, -0.62, -0.38, -0.13, 0.13, 0.38, 0.62, 0.85)]
        row = np.array([x for x in row if x is not None])
        bins.extend((row - row.mean()).tolist())
    pts["dorsal_relief_std"] = float(np.std(bins))
    return {k: _r(x) for k, x in pts.items()}


def _finger_profile(finger):
    """Ring radii of a tapered digit: 9 profile rings (joint /
    mid alternating + 2 tip rings) + 2 cap verts, whatever the
    circumferential seg count is."""
    n = len(finger.verts)
    seg = (n - 2) // 9
    radii = []
    for i in range(9):
        ring = finger.verts[i * seg:(i + 1) * seg]
        c = ring.mean(0)
        radii.append(float(np.linalg.norm(
            ring - c, axis=1).max()))
    return {
        "seg": int(seg),
        "ring_radii": [_r(x) for x in radii],
        # segment taper: mid-ring of proximal -> middle -> distal
        "taper_mid_prox": _r(radii[3] / radii[1]),
        "taper_dist_mid": _r(radii[5] / radii[3]),
        # crease constriction at PIP (ring2) / DIP (ring4)
        # against the neighbouring segment bellies
        "pip_constriction": _r(radii[2]
                               / (0.5 * (radii[1] + radii[3]))),
        "dip_constriction": _r(radii[4]
                               / (0.5 * (radii[3] + radii[5]))),
        "tip_round": _r(radii[8] / radii[6]),
    }


def _plate_frac(mesh):
    """Share of verts in the top 15% of the mesh's thinnest
    PCA axis -- a flat plate/disc scores high, a domed ridge
    low.  PIP/DIP facet plate-ness."""
    v = mesh.verts - mesh.verts.mean(0)
    cov = v.T @ v / len(v)
    _w, axes = np.linalg.eigh(cov)
    proj = v @ axes[:, 0]
    span = proj.max() - proj.min()
    if span <= 0:
        return 0.0
    return float((proj > proj.max() - 0.15 * span).mean())


def _hand_metrics(grip):
    meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
                   grip=grip)
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    v = palm.verts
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
                "verts": int(len(m.verts)),
                "span": [_r(s) for s in span],
                "aspect_z_x": _r(span[2] / span[0]),
                "ymax": _r(m.verts[:, 1].max()),
                "zmax": _r(m.verts[:, 2].max()),
                "lum_std": _r(kl.std()),
                "lum_range": _r(kl.max() - kl.min()),
                "plate_frac": _r(_plate_frac(m)),
            })
        joints[label] = rows
    fingers = [m for m in meshes if m.name == "finger"]
    nails = [m for m in meshes if m.name == "nail"]
    thumb = [m for m in meshes if m.name == "thumb"][0]
    per_name = {}
    for m in meshes:
        a = per_name.setdefault(m.name, [0, 0, 0])
        a[0] += 1
        a[1] += len(m.verts)
        a[2] += len(m.faces)
    return {
        "mesh_count": len(meshes),
        "verts": int(sum(len(m.verts) for m in meshes)),
        "faces": int(sum(len(m.faces) for m in meshes)),
        "counts": dict(sorted(Counter(
            m.name for m in meshes).items())),
        "verts_by_name": {k: a[1] for k, a in
                          sorted(per_name.items())},
        "palm_verts": int(len(palm.verts)),
        "palm_length_width_ratio": _r(
            (v[:, 2].max() - v[:, 2].min())
            / (v[:, 0].max() - v[:, 0].min())),
        "palm_dorsal": _palm_dorsal(palm),
        "metacarpal_stripe_diff_lum": _r(plane - valley),
        "dorsal_lum_std": _r(lum[sel].std()),
        "joints": joints,
        "finger_profiles": [_finger_profile(f) for f in fingers],
        "nails": [{
            "span": [_r(s) for s in
                     (m.verts.max(0) - m.verts.min(0))],
            "centre": [_r(s) for s in m.verts.mean(0)],
            "verts": int(len(m.verts)),
        } for m in nails],
        "finger_zmax": [_r(m.verts[:, 2].max())
                        for m in fingers],
        "finger_ymin": [_r(m.verts[:, 1].min())
                        for m in fingers],
        "thumb_xmin": _r(thumb.verts[:, 0].min()),
        "thumb_ymin": _r(thumb.verts[:, 1].min()),
        "bbox_min": [_r(x) for x in
                     np.vstack([m.verts for m in meshes]).min(0)],
        "bbox_max": [_r(x) for x in
                     np.vstack([m.verts for m in meshes]).max(0)],
    }


def _mesh_hash(meshes):
    h = hashlib.sha256()
    for m in meshes:
        h.update(m.name.encode())
        h.update(np.round(m.verts, 6).tobytes())
        h.update(np.round(m.colors, 4).tobytes())
        h.update(np.asarray(m.faces, int).tobytes())
    return h.hexdigest()


def _lod_metrics():
    """Adaptive tessellation probe.  On the v9 tree _hand has
    no detail parameter: record that honestly instead of
    failing the before capture."""
    out = {"detail_supported": False}
    base = _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
                 grip=1.0)
    base_v = np.vstack([m.verts for m in base])
    for detail in (0.6, 0.4):
        try:
            meshes = _hand(np.zeros(3), np.array([0, 0, 1.0]),
                           1, SKIN, grip=1.0, detail=detail)
        except TypeError:
            return out
        out["detail_supported"] = True
        vv = np.vstack([m.verts for m in meshes])
        out[f"detail_{detail}"] = {
            "verts": int(sum(len(m.verts) for m in meshes)),
            "faces": int(sum(len(m.faces) for m in meshes)),
            "mesh_count": len(meshes),
            "counts": dict(sorted(Counter(
                m.name for m in meshes).items())),
            "bbox_delta_max": _r(np.abs(
                np.concatenate([vv.min(0), vv.max(0)])
                - np.concatenate([base_v.min(0),
                                  base_v.max(0)])).max()),
        }
    return out


def _build_ms(grip, reps=15):
    _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN, grip=grip)
    t0 = time.perf_counter()
    for _ in range(reps):
        _hand(np.zeros(3), np.array([0, 0, 1.0]), 1, SKIN,
              grip=grip)
    return _r((time.perf_counter() - t0) / reps * 1000.0)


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
            "faces": int(sum(len(m.faces) for m in meshes)),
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
        "lod": _lod_metrics(),
        "hand_build_ms": {"grip_0.05": _build_ms(0.05),
                          "grip_1.0": _build_ms(1.0)},
        "envelope": {
            "mesh_count": len(env),
            "verts": int(sum(len(m.verts) for m in env)),
            "faces": int(sum(len(m.faces) for m in env)),
            "sha256": _mesh_hash(env),
            "counts": dict(sorted(Counter(
                m.name for m in env).items())),
        },
        "body": body,
    }


def render_set(tag):
    out = os.path.join(PREVIEW, f"hands-v10-{tag}")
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
        for tag, ver in (("before", "v9"), ("after", "v10")):
            path = os.path.join(PREVIEW, f"hands-v10-{tag}",
                                name + ".png")
            pairs.append((f"{ver} {label}",
                          Image.open(path).convert("RGB")))
    _sheet(os.path.join(FINAL, "hands-v10-before-after.png"),
           "XSX STUDIO HANDS v10 - SAME-CAMERA v9 / v10",
           "dorsal eminences/arch/valleys, finger taper+crease "
           "constriction, PIP de-plated, verts cut; clay = "
           "geometry only",
           pairs, cols=4)
    merged = {}
    for tag in ("before", "after"):
        with open(os.path.join(PREVIEW, f"hands-v10-{tag}",
                               "metrics.json")) as fh:
            merged[tag] = json.load(fh)
    merged["delta_after_minus_before"] = _delta(
        merged["before"], merged["after"])
    merged["envelope_identical"] = (
        merged["before"]["envelope"]["sha256"]
        == merged["after"]["envelope"]["sha256"])
    out = os.path.join(FINAL, "hands-v10-metrics.json")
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
