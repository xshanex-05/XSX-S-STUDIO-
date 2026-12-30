"""Engine v15 FACE proof: de-puff cheeks, break helmet fringe,
de-ring ears.  Same cells/camera as v14 proof.

  python3 -m animation.v15_face_proof before|after|sheets|metrics
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.v14_face_proof import CELLS, metrics_dict as v14_metrics
from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              build_head_mesh)
from presets.detective import DETECTIVE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)


def _width_at(verts, y, half=0.035):
    sel = verts[np.abs(verts[:, 1] - y) < half]
    return float(sel[:, 0].max() - sel[:, 0].min())


def _front_z(v, x0, x1, y0, y1):
    sel = v[(np.abs(v[:, 0]) >= x0) & (np.abs(v[:, 0]) <= x1)
            & (v[:, 1] >= y0) & (v[:, 1] <= y1)]
    return float(sel[:, 2].max())


def metrics_dict():
    p = DETECTIVE
    out = dict(v14_metrics())
    v = build_head_mesh(p).verts
    out["head_w_lowcheek"] = _width_at(v, -0.42)
    out["head_w_mid"] = _width_at(v, -0.52)
    out["cheek_apple_z"] = _front_z(v, 0.30, 0.58, -0.42, -0.24)
    out["cheek_hollow_z"] = _front_z(v, 0.30, 0.58, -0.60, -0.44)
    out["cheek_plane_break"] = out["cheek_apple_z"] - out["cheek_hollow_z"]
    out["lowcheek_cheek_ratio"] = (out["head_w_lowcheek"]
                                   / out["head_w_cheek"])
    locks = _hair_locks(p)
    tips = np.array([m.verts[:, 1].min() for m in locks])
    out["lock_tip_y_std"] = float(tips.std())
    out["lock_tip_y_range"] = float(tips.max() - tips.min())
    hair = _hair_mesh(p)
    hv = hair.verts
    # front fringe edge: lowest hair verts with z>0.45, |x|<0.55
    front = hv[(hv[:, 2] > 0.45) & (np.abs(hv[:, 0]) < 0.55)]
    edge = []
    for x0 in np.linspace(-0.5, 0.4, 10):
        sel = front[(front[:, 0] >= x0) & (front[:, 0] < x0 + 0.1)]
        if len(sel):
            edge.append(sel[:, 1].min())
    out["fringe_edge_y_std"] = float(np.std(edge))
    out["fringe_edge_y_range"] = float(max(edge) - min(edge))
    ears = {m.name: m for m in _ear_meshes(p, 1)}
    shell_lum = float(ears["ear"].colors.mean())
    out["ear_shell_lum"] = shell_lum
    for name in ("ear-helix", "ear-antihelix", "ear-concha",
                 "inner-ear", "ear-crus-upper"):
        if name in ears:
            out[f"{name}_lum_ratio"] = float(
                ears[name].colors.mean() / shell_lum)
    out["ear_parts_n"] = len(ears)
    return out


def metrics():
    for k, val in metrics_dict().items():
        print(f"{k} {val:.4f}" if isinstance(val, float)
              else f"{k} {val}")


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v15-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v15-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v15-sheet.png"),
          "XSX STUDIO FACE v15 - DE-PUFF / FRINGE / EAR",
          "flatter cheek planes, broken fringe sweep, de-ringed ear; "
          "clay = geometry",
          [(label, _load("after", name)) for name, label, _ in CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in CELLS:
        pairs.append((f"v14 {label}", _load("before", name)))
        pairs.append((f"v15 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v15-before-after.png"),
          "XSX STUDIO FACE v15 - SAME-CAMERA v14 / v15",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    phone_cells = []
    for name, label in (("front", "FRONT"), ("three-quarter", "3Q"),
                        ("profile", "PROFILE")):
        phone_cells.append((f"v14 {label}", _load("before", name)))
        phone_cells.append((f"v15 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v15-phone.png"),
          "v15 PHONE 390",
          "v14 / v15 same camera",
          phone_cells, cols=2, cw=195, ch=195)
    # closeup sheet: the three named faults, before/after
    close = []
    for name, label in (("hair-front", "FRINGE"),
                        ("ear-profile", "EAR"),
                        ("nose-close", "CHEEK 3Q"),
                        ("front-clay", "FRONT CLAY")):
        close.append((f"v14 {label}", _load("before", name)))
        close.append((f"v15 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v15-closeups.png"),
          "v15 CLOSEUPS - FRINGE / EAR / CHEEK",
          "v14 / v15 same camera",
          close, cols=4, cw=SIZE[0], ch=SIZE[1])
    for src in ("face-v15-sheet.png", "face-v15-before-after.png",
                "face-v15-phone.png", "face-v15-closeups.png"):
        img = Image.open(os.path.join(FINAL, src))
        print("wrote", src, img.size, flush=True)


def compare():
    """v13 / v14 / v15 same camera, pose, lighting, scale.
    Sources are the untouched-tree 'before' renders of the
    v14 and v15 proofs (identical CELLS) + v15 'after', so
    only head3d.py differs between columns.  Cinematic frame
    is rendered separately (cinematic()), never in this grid,
    so scene scale/grade cannot flatter the comparison."""
    os.makedirs(FINAL, exist_ok=True)
    sets = (("v13", os.path.join(PREVIEW, "face-v14-before")),
            ("v14", os.path.join(PREVIEW, "face-v15-before")),
            ("v15", os.path.join(PREVIEW, "face-v15-after")))
    rows = (("front", "FRONT"), ("three-quarter", "3Q"),
            ("profile", "PROFILE"), ("determined", "DETERMINED"),
            ("hair-front", "FRINGE"), ("ear-profile", "EAR"),
            ("front-clay", "FRONT CLAY"))
    cells = []
    for name, label in rows:
        for ver, folder in sets:
            img = Image.open(os.path.join(
                folder, name + ".png")).convert("RGB")
            cells.append((f"{ver} {label}", img))
    sheet(os.path.join(FINAL, "face-v13-v14-v15-compare.png"),
          "XSX STUDIO FACE v13 / v14 / v15 - SAME CAMERA",
          "identical pose, lighting, scale, background; "
          "only character/head3d.py differs",
          cells, cols=3, cw=SIZE[0], ch=SIZE[1])
    phone = []
    for name, label in (("front", "FR"), ("three-quarter", "3Q"),
                        ("profile", "PR")):
        for ver, folder in sets:
            img = Image.open(os.path.join(
                folder, name + ".png")).convert("RGB")
            phone.append((f"{ver} {label}", img))
    sheet(os.path.join(FINAL, "face-v13-v14-v15-phone.png"),
          "PHONE 390",
          "same camera, 130px per version",
          phone, cols=3, cw=130, ch=130)
    for src in ("face-v13-v14-v15-compare.png",
                "face-v13-v14-v15-phone.png"):
        img = Image.open(os.path.join(FINAL, src))
        print("wrote", src, img.size, flush=True)


def cinematic():
    """Separate cinematic still (v15 head in the v14 demo
    scene/grade), kept out of the comparison grid."""
    from animation.props_sound_demo_v14 import render_frame
    from presets.detective import PRESETS
    p, wd = PRESETS["detective"]
    os.makedirs(FINAL, exist_ok=True)
    img = render_frame(6.3, p, wd)
    img.save(os.path.join(FINAL, "face-v15-cinematic.png"))
    img.resize((390, int(390 * img.height / img.width))).save(
        os.path.join(FINAL, "face-v15-cinematic-390.png"))
    print("wrote face-v15-cinematic.png", img.size, flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    elif cmd == "compare":
        compare()
    elif cmd == "cinematic":
        cinematic()
    elif cmd == "metrics":
        metrics()
    else:
        raise SystemExit(f"unknown command {cmd}")
