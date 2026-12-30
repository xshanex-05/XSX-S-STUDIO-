"""Hands v12 proof: dorsal bridge loft over the fist MCP arc,
thumb volume/taper, thenar alignment.

Same-camera before/after (camera/framing/skin/background match
animation/hands_v11_proof.py cell3d).  `before` runs on the
unedited v11 tree, `after` on the v12 tree, then `sheets`
assembles output/final/hands-v12-before-after.png and
hands-v12-metrics.json.  Metrics are computed generically
from the returned meshes, so the same code measures both
trees (the bridge mesh is simply absent in v11).  No demo
render, no visual approval claimed.

  python3 -m animation.hands_v12_proof before   # v11 tree
  python3 -m animation.hands_v12_proof after    # v12 tree
  python3 -m animation.hands_v12_proof sheets
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import Counter

import numpy as np
from PIL import Image

from animation.hands_v11_proof import CELLS, _finger_open, \
    _plate_frac, _sheet
from character.body3d import _envelope_grip_meshes, _hand

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])


def _r(x):
    return round(float(x), 6)


def _hand_meshes(grip, side=1, detail=1.0):
    return _hand(np.zeros(3), FWD, side, SKIN, grip=grip,
                 detail=detail)


def _notch(meshes):
    """Dorsal notch at the palm distal edge (fist): how far
    the dorsal surface (palm loft + MCP heads + webbing +
    bridge if present, y > -0.01 layer) falls back in z at
    the valleys between fingers vs at the finger centres.
    v11: palm shelf ends ~0.21, MCP lobes poke to ~0.23, so
    the valleys notch deep and the lobes read as toes."""
    knuckles = [m for m in meshes if m.name == "knuckle"]
    dorsal = [m for m in meshes if m.name in
              ("hand-palm", "dorsal-bridge")]
    dorsal += [knuckles[3 * i] for i in range(4)]
    verts = np.vstack([m.verts for m in dorsal])
    verts = verts[verts[:, 1] > -0.01]

    def zmax_at(x):
        sel = verts[np.abs(verts[:, 0] - x) < 0.006]
        return float(sel[:, 2].max()) if len(sel) else 0.0

    heads = [zmax_at(x) for x in
             (0.0705, 0.0235, -0.0235, -0.0705)]
    valleys = [zmax_at(x) for x in (0.047, 0.0, -0.047)]
    # surface coverage past the palm edge: area-weighted face
    # samples of the dorsal skin (palm + MCP heads + bridge)
    # in the z band where v11's lobes stand separated; x bins
    # with no dorsal surface are the notches between toes
    rng = np.random.default_rng(7)
    samples = []
    for m in dorsal:
        tris = m.verts[np.asarray(m.faces)]
        area = 0.5 * np.linalg.norm(
            np.cross(tris[:, 1] - tris[:, 0],
                     tris[:, 2] - tris[:, 0]), axis=1)
        if area.sum() <= 0:
            continue
        pick = rng.choice(len(tris), size=9000,
                          p=area / area.sum())
        u = np.sqrt(rng.random(9000))[:, None]
        w = rng.random(9000)[:, None]
        samples.append(tris[pick, 0] * (1 - u)
                       + tris[pick, 1] * (u * (1 - w))
                       + tris[pick, 2] * (u * w))
    pts = np.vstack(samples)
    band = pts[(pts[:, 2] >= 0.215) & (pts[:, 2] < 0.235)
               & (pts[:, 1] > -0.012)]
    bins = np.arange(-0.08, 0.0801, 0.004)
    covered = [bool(np.any(np.abs(band[:, 0] - b) < 0.002))
               for b in bins]
    ymax_bins = []
    for z0 in np.arange(0.18, 0.241, 0.01):
        sel = pts[(pts[:, 2] >= z0) & (pts[:, 2] < z0 + 0.01)]
        ymax_bins.append(float(sel[:, 1].max())
                         if len(sel) else 0.0)
    return {
        "head_zmax": [_r(x) for x in heads],
        "valley_zmax": [_r(x) for x in valleys],
        "notch_depth_mean": _r(np.mean(heads)
                               - np.mean(valleys)),
        "pair_notch_mean": _r(np.mean([
            0.5 * (heads[i] + heads[i + 1]) - valleys[i]
            for i in range(3)])),
        "distal_coverage": _r(np.mean(covered)),
        "ymax_by_z_0.18_0.24": [_r(x) for x in ymax_bins],
        "height_drop_palm_to_distal": _r(
            max(ymax_bins[1:3]) - max(ymax_bins[4:6])),
    }


def _bridge(meshes):
    bridge = [m for m in meshes if m.name == "dorsal-bridge"]
    if not bridge:
        return {"present": False, "verts": 0}
    m = bridge[0]
    v = m.verts
    # distal band relief: dorsal height at finger centres vs
    # valleys -- a bridge with shallow valleys, not 4 domes
    band = v[v[:, 2] > 0.20]

    def ymax_at(x, src):
        sel = src[np.abs(src[:, 0] - x) < 0.008]
        return float(sel[:, 1].max()) if len(sel) else 0.0

    head_y = [ymax_at(x, band) for x in
              (0.0705, 0.0235, -0.0235, -0.0705)]
    valley_y = [ymax_at(x, band) for x in (0.047, 0.0, -0.047)]
    # longitudinal slope of the dorsal surface (ymax per z bin)
    bins = []
    for z0 in np.arange(0.05, 0.241, 0.02):
        sel = v[(v[:, 2] >= z0) & (v[:, 2] < z0 + 0.02)]
        bins.append(float(sel[:, 1].max()) if len(sel)
                    else None)
    slopes = [abs(bins[i + 1] - bins[i]) / 0.02
              for i in range(len(bins) - 1)
              if bins[i] is not None and bins[i + 1] is not None]
    return {
        "present": True,
        "verts": int(len(v)),
        "faces": int(len(m.faces)),
        "span": [_r(x) for x in v.max(0) - v.min(0)],
        "bbox_min": [_r(x) for x in v.min(0)],
        "bbox_max": [_r(x) for x in v.max(0)],
        "distal_head_y": [_r(x) for x in head_y],
        "distal_valley_y": [_r(x) for x in valley_y],
        "distal_relief_mean": _r(np.mean(head_y)
                                 - np.mean(valley_y)),
        "ymax_by_z_bin": [None if b is None else _r(b)
                          for b in bins],
        "max_slope_dy_dz": _r(max(slopes)) if slopes else 0.0,
        "plate_frac": _r(_plate_frac(m)),
    }


def _thumb(meshes):
    """Thumb tube profile over its 9 rings: PCA ring spans
    (across/deep in the ring plane), belly vs joint pinch,
    taper to the tip.  A stick scores near-uniform spans and
    pinch ~1.0; a thumb bellies at the metacarpal/proximal,
    pinches at MCP/IP and keeps a fuller pad tip."""
    thumb = [m for m in meshes if m.name == "thumb"][0]
    n = len(thumb.verts)
    seg = (n - 2) // 9
    spans, centres = [], []
    for i in range(9):
        ring = thumb.verts[i * seg:(i + 1) * seg]
        c = ring.mean(0)
        centres.append(c)
        cov = (ring - c).T @ (ring - c) / len(ring)
        _w, axes = np.linalg.eigh(cov)
        proj = (ring - c) @ axes[:, 1:]
        spans.append(proj.max(0) - proj.min(0))
    spans = np.array(spans)
    width = spans.max(1)          # across (ellipse major)
    deep = spans.min(1)
    path = float(sum(np.linalg.norm(centres[i + 1] - centres[i])
                     for i in range(8)))
    return {
        "verts": int(n),
        "ring_widths": [_r(x) for x in width],
        "ring_depths": [_r(x) for x in deep],
        "path_length": _r(path),
        "prox_width_over_seg": _r(width[1] / 0.090),
        "across_over_deep_prox": _r(width[1] / deep[1]),
        "belly_over_mcp_joint": _r(width[1] / width[2]),
        "belly_over_ip_joint": _r(width[3] / width[4]),
        "tip_over_prox_width": _r(width[7] / width[1]),
        "span": [_r(x) for x in
                 thumb.verts.max(0) - thumb.verts.min(0)],
        "centre": [_r(x) for x in thumb.verts.mean(0)],
    }


def _palm(meshes):
    out = {}
    thumb = [m for m in meshes if m.name == "thumb"][0]
    seg = (len(thumb.verts) - 2) // 9
    ring_c = [thumb.verts[i * seg:(i + 1) * seg].mean(0)
              for i in range(9)]
    thumb_dir = ring_c[2] - ring_c[0]
    thumb_dir /= np.linalg.norm(thumb_dir)
    for name in ("thenar", "hypothenar", "thumb-base",
                 "wrist", "palm-heel"):
        m = [x for x in meshes if x.name == name][0]
        v = m.verts
        cov = (v - v.mean(0)).T @ (v - v.mean(0)) / len(v)
        _w, axes = np.linalg.eigh(cov)
        long_ax = axes[:, 2]
        out[name] = {
            "span": [_r(x) for x in v.max(0) - v.min(0)],
            "centre": [_r(x) for x in v.mean(0)],
            "volume_proxy": _r(np.prod(v.max(0) - v.min(0))),
        }
        if name == "thenar":
            cosang = abs(float(long_ax @ thumb_dir))
            out[name]["long_axis_vs_thumb_deg"] = _r(
                math.degrees(math.acos(min(cosang, 1.0))))
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    wrist = [m for m in meshes if m.name == "wrist"][0]
    out["wrist_palm_z_overlap"] = _r(
        wrist.verts[:, 2].max() - palm.verts[:, 2].min())
    out["palm_span"] = [_r(x) for x in
                        palm.verts.max(0) - palm.verts.min(0)]
    return out


def _grip_metrics(grip):
    meshes = _hand_meshes(grip)
    fingers = [m for m in meshes if m.name == "finger"]
    profs = [_finger_open(f) for f in fingers]
    knuckles = [m for m in meshes if m.name == "knuckle"]
    mcp = [knuckles[3 * i] for i in range(4)]
    mcp_c = [m.verts.mean(0) for m in mcp]
    mcp_span = [m.verts.max(0) - m.verts.min(0) for m in mcp]
    overlaps = []
    for i in range(3):
        spacing = abs(mcp_c[i][0] - mcp_c[i + 1][0])
        mean_w = 0.5 * (mcp_span[i][0] + mcp_span[i + 1][0])
        overlaps.append(mean_w / spacing)
    return {
        "verts": int(sum(len(m.verts) for m in meshes)),
        "faces": int(sum(len(m.faces) for m in meshes)),
        "counts": dict(sorted(Counter(
            m.name for m in meshes).items())),
        "bbox_min": [_r(x) for x in
                     np.vstack([m.verts for m in meshes]).min(0)],
        "bbox_max": [_r(x) for x in
                     np.vstack([m.verts for m in meshes]).max(0)],
        "mean_prox_width_over_length": _r(np.mean(
            [p["prox_width_over_length"] for p in profs])),
        "mcp_overlap_mean": _r(np.mean(overlaps)),
        "notch": _notch(meshes),
        "bridge": _bridge(meshes),
        "thumb": _thumb(meshes),
        "palm": _palm(meshes),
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
        meshes = _hand_meshes(1.0, detail=detail)
        lod[f"detail_{detail}"] = {
            "verts": int(sum(len(m.verts) for m in meshes)),
            "faces": int(sum(len(m.faces) for m in meshes)),
            "bridge_verts": int(sum(
                len(m.verts) for m in meshes
                if m.name == "dorsal-bridge")),
        }
    return {
        "grip_0.05": _grip_metrics(0.05),
        "grip_0.55": _grip_metrics(0.55),
        "grip_0.8": _grip_metrics(0.8),
        "grip_1.0": _grip_metrics(1.0),
        "lod": lod,
        "envelope": {
            "verts": int(sum(len(m.verts) for m in env)),
            "faces": int(sum(len(m.faces) for m in env)),
            "sha256": _mesh_hash(env),
        },
    }


def render_set(tag):
    out = os.path.join(PREVIEW, f"hands-v12-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, fn in CELLS:
        fn().save(os.path.join(out, name + ".png"))
        print(tag, name, flush=True)
    with open(os.path.join(out, "metrics.json"), "w") as fh:
        json.dump(metrics(), fh, indent=1, sort_keys=True)
    print(tag, "metrics", flush=True)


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
        for tag, ver in (("before", "v11"), ("after", "v12")):
            path = os.path.join(PREVIEW, f"hands-v12-{tag}",
                                name + ".png")
            pairs.append((f"{ver} {label}",
                          Image.open(path).convert("RGB")))
    _sheet(os.path.join(FINAL, "hands-v12-before-after.png"),
           "XSX STUDIO HANDS v12 - SAME-CAMERA v11 / v12",
           "dorsal bridge loft over fist MCP arc, thumb "
           "volume/taper, thenar alignment; clay = geometry",
           pairs, cols=4)
    merged = {}
    for tag in ("before", "after"):
        with open(os.path.join(PREVIEW, f"hands-v12-{tag}",
                               "metrics.json")) as fh:
            merged[tag] = json.load(fh)
    merged["delta_after_minus_before"] = _delta(
        merged["before"], merged["after"])
    merged["envelope_identical"] = (
        merged["before"]["envelope"]["sha256"]
        == merged["after"]["envelope"]["sha256"])
    out = os.path.join(FINAL, "hands-v12-metrics.json")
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
