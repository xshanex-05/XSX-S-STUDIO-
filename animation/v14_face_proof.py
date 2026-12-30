"""Engine v14 FACE proof: major premium-stylised redesign.

Same-camera before/after. `before` rendered on the untouched v13
tree BEFORE head3d.py was edited for v14; `after` on the live
tree; `sheets` assembles face-v14-sheet, face-v14-before-after
and face-v14-phone (390px-wide phone check) in output/final.
Face/head only.

  python3 -m animation.v14_face_proof before
  python3 -m animation.v14_face_proof after
  python3 -m animation.v14_face_proof sheets
  python3 -m animation.v14_face_proof metrics
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from character.head3d import (_brow_mesh, _ear_meshes, _eye_meshes,
                              _hair_locks, _lid_edge_c,
                              _lip_meshes, build_head_mesh, compose)
from presets.detective import DETECTIVE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)

CELLS = [
    ("front", "FRONT colour neutral",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt")),
    ("three-quarter", "THREE-QUARTER colour",
     dict(state=compose("neutral"), yaw=38, mode="painterly",
          wardrobe="sculpt")),
    ("profile", "PROFILE colour",
     dict(state=compose("neutral"), yaw=86, mode="painterly",
          wardrobe="sculpt")),
    ("front-clay", "FRONT clay (planes/jaw)",
     dict(state=compose("neutral"), yaw=0, mode="clay",
          wardrobe="sculpt")),
    ("three-quarter-clay", "THREE-QUARTER clay",
     dict(state=compose("neutral"), yaw=38, mode="clay",
          wardrobe="sculpt")),
    ("profile-clay", "PROFILE clay (nose/chin)",
     dict(state=compose("neutral"), yaw=86, mode="clay",
          wardrobe="sculpt")),
    ("determined", "DETERMINED three-quarter",
     dict(state=compose("determined"), yaw=30, mode="painterly",
          wardrobe="sculpt", focal_mult=1.35, center=(0, -0.22))),
    ("eyes-close", "EYES+BROWS close colour",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt", focal_mult=3.2, center=(0, 0.06))),
    ("blink-close", "BLINK close (lids shut, no iris)",
     dict(state=compose("neutral", blink=1.0), yaw=0,
          mode="painterly", wardrobe="sculpt", focal_mult=3.2,
          center=(0, 0.06))),
    ("nose-close", "NOSE+MOUTH three-quarter close",
     dict(state=compose("neutral"), yaw=34, mode="painterly",
          wardrobe="sculpt", focal_mult=3.0, center=(0.10, -0.34))),
    ("hair-front", "HAIR front colour (swept masses)",
     dict(state=compose("neutral"), yaw=8, pitch=6,
          mode="painterly", wardrobe="sculpt", focal_mult=2.0,
          center=(0, 0.55))),
    ("ear-profile", "EAR+HAIR profile colour",
     dict(state=compose("neutral"), yaw=86, mode="painterly",
          wardrobe="sculpt", focal_mult=2.6, center=(-0.02, 0.0))),
    ("viseme-a", "VISEME A three-quarter",
     dict(state=compose("neutral", "A"), yaw=20, mode="painterly",
          wardrobe="sculpt", focal_mult=1.8, center=(0, -0.38))),
    ("viseme-o", "VISEME O front",
     dict(state=compose("neutral", "O"), yaw=0, mode="painterly",
          wardrobe="sculpt", focal_mult=1.8, center=(0, -0.38))),
]


def _ext(m, axis):
    return float(m.verts[:, axis].max() - m.verts[:, axis].min())


def _width_at(verts, y, half=0.035):
    sel = verts[np.abs(verts[:, 1] - y) < half]
    return float(sel[:, 0].max() - sel[:, 0].min())


def metrics_dict():
    p = DETECTIVE
    head = build_head_mesh(p)
    v = head.verts
    st = compose("neutral")
    shut = compose("neutral", blink=1.0)
    eye = {m.name: m for m in _eye_meshes(p, st, 1)}
    brow = _brow_mesh(p, st, 1)
    lips = _lip_meshes(p, st)
    lip_v = np.vstack([m.verts for m in lips])
    locks = _hair_locks(p)
    lock_v = np.vstack([m.verts for m in locks])
    ears = {m.name: m for m in _ear_meshes(p, 1)}
    ear_v = np.vstack([m.verts for m in ears.values()])
    # nose base width: verts near wing height proud of cheek plane
    tip_y = -0.10 - 0.245 * p.nose_length
    wing = v[(np.abs(v[:, 1] - (tip_y - 0.072)) < 0.03)
             & (v[:, 2] > 0.62)]
    out = dict(
        head_w_forehead=_width_at(v, 0.46),
        head_w_cheek=_width_at(v, -0.24),
        head_w_jaw=_width_at(v, -0.72),
        head_w_chin=_width_at(v, -0.85),
        head_h=float(v[:, 1].max() - (-0.85)),
        eyeball_x=_ext(eye["eyeball"], 0),
        iris_x=_ext(eye["iris"], 0),
        lid_upper_x=_ext(eye["lid-upper"], 0),
        brow_y=_ext(brow, 1),
        brow_x=_ext(brow, 0),
        mouth_x=float(lip_v[:, 0].max() - lip_v[:, 0].min()),
        mouth_y=float(lip_v[:, 1].max() - lip_v[:, 1].min()),
        nose_wing_x=float(wing[:, 0].max() - wing[:, 0].min())
        if len(wing) else float("nan"),
        locks_n=len(locks),
        locks_x=float(lock_v[:, 0].max() - lock_v[:, 0].min()),
        ear_xmax=float(ear_v[:, 0].max()),
        ear_y=_ext(ears["ear"], 1),
        lid_open_upper=float(_lid_edge_c(st, True)),
        lid_open_lower=float(_lid_edge_c(st, False)),
        lid_shut_upper=float(_lid_edge_c(shut, True)),
        lid_shut_lower=float(_lid_edge_c(shut, False)),
    )
    out["jaw_cheek_ratio"] = out["head_w_jaw"] / out["head_w_cheek"]
    out["chin_cheek_ratio"] = out["head_w_chin"] / out["head_w_cheek"]
    out["width_height_ratio"] = out["head_w_cheek"] / out["head_h"]
    return out


def metrics():
    for k, val in metrics_dict().items():
        print(f"{k} {val:.4f}" if isinstance(val, float)
              else f"{k} {val}")


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v14-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v14-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v14-sheet.png"),
          "XSX STUDIO FACE v14 - PREMIUM STYLISED REDESIGN",
          "wider squared jaw/cheek planes, larger readable eyes, "
          "narrower nose, swept hair masses, seated ears; clay = geometry",
          [(label, _load("after", name)) for name, label, _ in CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in CELLS:
        pairs.append((f"v13 {label}", _load("before", name)))
        pairs.append((f"v14 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v14-before-after.png"),
          "XSX STUDIO FACE v14 - SAME-CAMERA v13 / v14",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    # phone check: exactly 390px wide, before/after front+3q+profile
    phone_cells = []
    for name, label in (("front", "FRONT"), ("three-quarter", "3Q"),
                        ("profile", "PROFILE")):
        phone_cells.append((f"v13 {label}", _load("before", name)))
        phone_cells.append((f"v14 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v14-phone.png"),
          "v14 PHONE 390",
          "v13 / v14 same camera",
          phone_cells, cols=2, cw=195, ch=195)
    for src in ("face-v14-sheet.png", "face-v14-before-after.png",
                "face-v14-phone.png"):
        img = Image.open(os.path.join(FINAL, src))
        print("wrote", src, img.size, flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    elif cmd == "metrics":
        metrics()
    else:
        raise SystemExit(f"unknown command {cmd}")
