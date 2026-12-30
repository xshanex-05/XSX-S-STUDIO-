"""Hands v13 proof: fist lobes domed through the dorsal
bridge, stylised thumb, palm dorsal form.

Same-camera before/after (camera/framing/skin/background match
animation/hands_v11_proof.py cell3d, as in v12).  `before`
runs on the unedited v12 tree, `after` on the v13 tree, then
`sheets` assembles output/final/hands-v13-before-after.png
and hands-v13-metrics.json.  Metrics are computed generically
from the returned meshes, so the same code measures both
trees.  No demo render, no visual approval claimed.

  python3 -m animation.hands_v13_proof before   # v12 tree
  python3 -m animation.hands_v13_proof after    # v13 tree
  python3 -m animation.hands_v13_proof sheets
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
from PIL import Image

from animation.hands_v10_proof import _palm_dorsal
from animation.hands_v11_proof import CELLS, _sheet
from animation.hands_v12_proof import _bridge, _delta, \
    _grip_metrics, _mesh_hash, _thumb
from character.body3d import _envelope_grip_meshes, _hand

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])
HEAD_X = (0.0705, 0.0235, -0.0235, -0.0705)
VALLEY_X = (0.047, 0.0, -0.047)


def _r(x):
    return round(float(x), 6)


def _hand_meshes(grip, side=1, detail=1.0):
    return _hand(np.zeros(3), FWD, side, SKIN, grip=grip,
                 detail=detail)


def _ymax_at(verts, x, zlo, zhi, xw=0.008):
    sel = verts[(np.abs(verts[:, 0] - x) < xw)
                & (verts[:, 2] >= zlo) & (verts[:, 2] < zhi)]
    return float(sel[:, 1].max()) if len(sel) else 0.0


def _domes(meshes):
    """Fist lobes through the bridge: are the four MCP lobes
    domes IN the bridge skin (head relief + longitudinal
    crest bulge + distal roll, bridge surface above the MCP
    heads, finger tubes barely protruding past its edge) or
    separate toes standing on a flat ramp (v12: relief
    0.0016, finger zmax up to 0.0076 past the bridge edge)?
    """
    bridge = [m for m in meshes if m.name == "dorsal-bridge"][0]
    bv = bridge.verts
    info = _bridge(meshes)
    knuckles = [m for m in meshes if m.name == "knuckle"]
    mcp = [knuckles[3 * i] for i in range(4)]
    fingers = [m for m in meshes if m.name == "finger"]
    # longitudinal profile over the head centres: proximal
    # slope / crest / distal roll bins
    prof = []
    for zlo, zhi in ((0.125, 0.155), (0.155, 0.185),
                     (0.185, 0.215), (0.215, 0.245)):
        prof.append(float(np.mean([
            _ymax_at(bv, x, zlo, zhi) for x in HEAD_X])))
    head_y = [_ymax_at(bv, x, 0.20, 0.26) for x in HEAD_X]
    valley_y = [_ymax_at(bv, x, 0.20, 0.26) for x in VALLEY_X]
    return {
        "relief_mean": info["distal_relief_mean"],
        "head_y": [_r(x) for x in head_y],
        "valley_y": [_r(x) for x in valley_y],
        "head_profile_y_by_z": [_r(x) for x in prof],
        # crest bin against its neighbours: a domed crest
        # bulges above the straight slope, a ramp does not
        "crest_bulge": _r(prof[2] - 0.5 * (prof[1] + prof[3])),
        "crest_rise_over_proximal": _r(prof[2] - prof[1]),
        "distal_roll_drop": _r(prof[2] - prof[3]),
        "bridge_zmax": _r(bv[:, 2].max()),
        "bridge_ymax": _r(bv[:, 1].max()),
        # skin over the heads: bridge head surface minus the
        # MCP knuckle mesh top (negative = head pokes through)
        "skin_over_mcp_mean": _r(np.mean([
            head_y[i] - float(mcp[i].verts[:, 1].max())
            for i in range(4)])),
        "skin_over_mcp_min": _r(min(
            head_y[i] - float(mcp[i].verts[:, 1].max())
            for i in range(4))),
        # finger tube protrusion past the bridge distal edge
        "finger_z_protrusion": [_r(
            float(f.verts[:, 2].max()) - float(bv[:, 2].max()))
            for f in fingers],
        "finger_z_protrusion_max": _r(max(
            float(f.verts[:, 2].max()) - float(bv[:, 2].max())
            for f in fingers)),
        "plate_frac": info["plate_frac"],
    }


def _thumb_style(meshes):
    """Stylised thumb: a clean arc with a paddle distal and
    a blunt tip, not a straight stick.  v12 open thumb is
    near-straight (joint bends ~7+5 deg, chord deviation
    tiny), tapers in two abrupt steps and ends in a point
    (tip ring 0.58 of the ring before it)."""
    thumb = [m for m in meshes if m.name == "thumb"][0]
    seg = (len(thumb.verts) - 2) // 9
    centres = np.array([
        thumb.verts[i * seg:(i + 1) * seg].mean(0)
        for i in range(9)])
    base = _thumb(meshes)
    widths = np.array(base["ring_widths"])
    depths = np.array(base["ring_depths"])
    chord = centres[6] - centres[0]
    chord_len = max(np.linalg.norm(chord), 1e-9)
    dev = [float(np.linalg.norm(
        (centres[i] - centres[0])
        - chord * ((centres[i] - centres[0]) @ chord)
        / chord_len ** 2)) for i in range(7)]

    def bend(a, b, c):
        v1 = centres[b] - centres[a]
        v2 = centres[c] - centres[b]
        cosang = float(v1 @ v2 / max(
            np.linalg.norm(v1) * np.linalg.norm(v2), 1e-9))
        return math.degrees(math.acos(min(max(cosang, -1), 1)))

    # taper steps over the phalanx rings only; the tip cap
    # step is tip_fullness below, not a taper step
    steps = widths[2:7] / widths[1:6]
    return {
        "ring_widths": base["ring_widths"],
        "ring_depths": base["ring_depths"],
        "chord_deviation_max": _r(max(dev)),
        "chord_deviation_over_length": _r(
            max(dev) / chord_len),
        "mcp_bend_deg": _r(bend(0, 2, 4)),
        "ip_bend_deg": _r(bend(2, 4, 6)),
        "prox_width": _r(widths[1]),
        "paddle_distal_over_prox": _r(widths[6] / widths[1]),
        "tip_fullness_ring7_over_ring6": _r(
            widths[7] / widths[6]),
        "tip_over_prox_width": base["tip_over_prox_width"],
        "across_over_deep": [_r(widths[i] / depths[i])
                             for i in (1, 3, 5)],
        "belly_over_mcp_joint": base["belly_over_mcp_joint"],
        "belly_over_ip_joint": base["belly_over_ip_joint"],
        "taper_step_min": _r(steps.min()),
        "taper_step_max_drop": _r(1.0 - steps.min()),
        "path_length": base["path_length"],
        "span": base["span"],
    }


def _dorsal(meshes):
    """Palm dorsal form (v10 sampler): eminence relief,
    central hollow, metacarpal plane/valley depth, arch,
    plus the loft width profile (slab vs shaped sides)."""
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    v = palm.verts
    widths = []
    for zlo, zhi in ((-0.06, -0.02), (-0.02, 0.03),
                     (0.03, 0.09), (0.09, 0.15),
                     (0.15, 0.20), (0.20, 0.23)):
        sel = v[(v[:, 2] >= zlo) & (v[:, 2] < zhi)]
        widths.append(float(sel[:, 0].max() - sel[:, 0].min())
                      if len(sel) else 0.0)
    out = {k: _r(x) for k, x in _palm_dorsal(palm).items()}
    out["width_by_z"] = [_r(x) for x in widths]
    out["palm_ymax"] = _r(v[:, 1].max())
    out["palm_span"] = [_r(x) for x in v.max(0) - v.min(0)]
    return out


def _grip_v13(grip):
    meshes = _hand_meshes(grip)
    out = _grip_metrics(grip)
    out["domes"] = _domes(meshes)
    out["thumb_style"] = _thumb_style(meshes)
    out["dorsal"] = _dorsal(meshes)
    return out


def metrics():
    env = _envelope_grip_meshes(np.zeros(3), SKIN,
                                tightness=0.85)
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
        "grip_0.05": _grip_v13(0.05),
        "grip_0.55": _grip_v13(0.55),
        "grip_0.8": _grip_v13(0.8),
        "grip_1.0": _grip_v13(1.0),
        "lod": lod,
        "envelope": {
            "verts": int(sum(len(m.verts) for m in env)),
            "faces": int(sum(len(m.faces) for m in env)),
            "sha256": _mesh_hash(env),
        },
    }


def render_set(tag):
    out = os.path.join(PREVIEW, f"hands-v13-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, fn in CELLS:
        fn().save(os.path.join(out, name + ".png"))
        print(tag, name, flush=True)
    with open(os.path.join(out, "metrics.json"), "w") as fh:
        json.dump(metrics(), fh, indent=1, sort_keys=True)
    print(tag, "metrics", flush=True)


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    pairs = []
    for name, label, _fn in CELLS:
        for tag, ver in (("before", "v12"), ("after", "v13")):
            path = os.path.join(PREVIEW, f"hands-v13-{tag}",
                                name + ".png")
            pairs.append((f"{ver} {label}",
                          Image.open(path).convert("RGB")))
    _sheet(os.path.join(FINAL, "hands-v13-before-after.png"),
           "XSX STUDIO HANDS v13 - SAME-CAMERA v12 / v13",
           "fist lobes domed through bridge, stylised thumb, "
           "palm dorsal; clay = geometry",
           pairs, cols=4)
    merged = {}
    for tag in ("before", "after"):
        with open(os.path.join(PREVIEW, f"hands-v13-{tag}",
                               "metrics.json")) as fh:
            merged[tag] = json.load(fh)
    merged["delta_after_minus_before"] = _delta(
        merged["before"], merged["after"])
    merged["envelope_identical"] = (
        merged["before"]["envelope"]["sha256"]
        == merged["after"]["envelope"]["sha256"])
    out = os.path.join(FINAL, "hands-v13-metrics.json")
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
