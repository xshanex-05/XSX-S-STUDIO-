"""Engine v16 FACE proof (track B): eye readability at 390px,
warmer less-waxy skin, defined mouth, sculpted fringe masses,
de-ringed ear profile.  Same cells/camera as v14/v15 proofs
plus a mouth closeup and a smile cell.

  python3 -m animation.v16_face_proof before|after|sheets|metrics

Renders go to /tmp/xsx-v16-face (XSX_PREVIEW_DIR overrides);
nothing is written to output/final by this track.
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.v15_face_proof import metrics_dict as v15_metrics
from character.head3d import (_ear_meshes, _eye_meshes, _lip_meshes,
                              build_head_mesh, compose)
from presets.detective import DETECTIVE

PREVIEW = os.environ.get("XSX_PREVIEW_DIR", "/tmp/xsx-v16-face")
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
    ("determined", "DETERMINED three-quarter",
     dict(state=compose("determined"), yaw=30, mode="painterly",
          wardrobe="sculpt", focal_mult=1.35, center=(0, -0.22))),
    ("smile", "SMILE front",
     dict(state=compose("smile"), yaw=12, mode="painterly",
          wardrobe="sculpt", focal_mult=1.6, center=(0, -0.30))),
    ("eyes-close", "EYES+BROWS close colour",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt", focal_mult=3.2, center=(0, 0.06))),
    ("blink-close", "BLINK close (lids shut, no iris)",
     dict(state=compose("neutral", blink=1.0), yaw=0,
          mode="painterly", wardrobe="sculpt", focal_mult=3.2,
          center=(0, 0.06))),
    ("mouth-close", "MOUTH close front",
     dict(state=compose("neutral"), yaw=8, mode="painterly",
          wardrobe="sculpt", focal_mult=3.2, center=(0, -0.52))),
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
    ("front-clay", "FRONT clay (planes/jaw)",
     dict(state=compose("neutral"), yaw=0, mode="clay",
          wardrobe="sculpt")),
]


def _ext(m, axis):
    return float(m.verts[:, axis].max() - m.verts[:, axis].min())


def metrics_dict():
    p = DETECTIVE
    out = dict(v15_metrics())
    st = compose("neutral")
    eye = {m.name: m for m in _eye_meshes(p, st, 1)}
    out["pupil_x"] = _ext(eye["pupil"], 0)
    out["pupil_iris_ratio"] = out["pupil_x"] / out["iris_x"]
    out["iris_eyeball_ratio"] = out["iris_x"] / out["eyeball_x"]
    out["lash_upper_y"] = _ext(eye["lash-upper"], 1)
    out["lash_upper_lum"] = float(eye["lash-upper"].colors.mean())
    out["iris_lum"] = float(eye["iris"].colors.mean())
    out["sclera_front_lum"] = float(
        eye["eyeball"].colors[
            eye["eyeball"].verts[:, 2]
            > eye["eyeball"].verts[:, 2].max() - 0.05].mean())
    head = build_head_mesh(p)
    out["head_specular"] = float(head.specular)
    out["head_shininess"] = float(head.shininess)
    v, c = head.verts, head.colors
    # front mid-face skin (cheeks/forehead, no lips/nostrils):
    # warmth = R-B spread, level = mean luminance
    sel = (v[:, 2] > 0.45) & (np.abs(v[:, 0]) > 0.22) \
        & (np.abs(v[:, 0]) < 0.55) & (v[:, 1] > -0.45) \
        & (v[:, 1] < 0.45)
    out["skin_mid_rgb"] = tuple(float(q) for q in c[sel].mean(axis=0))
    out["skin_mid_warmth"] = float(c[sel][:, 0].mean()
                                   - c[sel][:, 2].mean())
    out["skin_mid_lum"] = float(c[sel].mean())
    cheek = (v[:, 2] > 0.45) & (np.abs(np.abs(v[:, 0]) - 0.46) < 0.10) \
        & (np.abs(v[:, 1] + 0.26) < 0.08)
    out["cheek_warmth"] = float(c[cheek][:, 0].mean()
                                - c[cheek][:, 2].mean())
    lips = _lip_meshes(p, st)
    lip_c = np.vstack([m.colors for m in lips])
    # vermilion body only: darkest half of lip verts (groove/body),
    # excluding the skin-blended border rows
    lum = lip_c.mean(axis=1)
    body = lip_c[lum < np.median(lum)]
    out["lip_body_rgb"] = tuple(float(q) for q in body.mean(axis=0))
    out["lip_body_warmth"] = float(body[:, 0].mean()
                                   - body[:, 2].mean())
    ears = {m.name: m for m in _ear_meshes(p, 1)}
    out["ear_shell_rgb"] = tuple(
        float(q) for q in ears["ear"].colors.mean(axis=0))
    out["ear_helix_y"] = _ext(ears["ear-helix"], 1)
    out["ear_helix_z"] = _ext(ears["ear-helix"], 2)
    return out


def metrics():
    for k, val in metrics_dict().items():
        if isinstance(val, tuple):
            print(k, " ".join(f"{q:.2f}" for q in val))
        elif isinstance(val, float):
            print(f"{k} {val:.4f}")
        else:
            print(k, val)


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v16-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)
    # true 390px-wide phone renders (not downscaled sheets)
    for name, kw in (("front-390", dict(state=compose("neutral"),
                                        yaw=0, mode="painterly",
                                        wardrobe="sculpt")),
                     ("three-quarter-390",
                      dict(state=compose("neutral"), yaw=38,
                           mode="painterly", wardrobe="sculpt"))):
        cell((390, 390), **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v16-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(PREVIEW, exist_ok=True)
    pairs = []
    for name, label, _ in CELLS:
        pairs.append((f"v15 {label}", _load("before", name)))
        pairs.append((f"v16 {label}", _load("after", name)))
    sheet(os.path.join(PREVIEW, "face-v16-before-after.png"),
          "XSX STUDIO FACE v16 - SAME-CAMERA v15 / v16",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    phone = []
    for name, label in (("front", "FRONT"), ("three-quarter", "3Q"),
                        ("profile", "PROFILE")):
        phone.append((f"v15 {label}", _load("before", name)))
        phone.append((f"v16 {label}", _load("after", name)))
    sheet(os.path.join(PREVIEW, "face-v16-phone.png"),
          "v16 PHONE 390",
          "v15 / v16 same camera, 195px per version",
          phone, cols=2, cw=195, ch=195)
    close = []
    for name, label in (("eyes-close", "EYES"),
                        ("mouth-close", "MOUTH"),
                        ("hair-front", "FRINGE"),
                        ("ear-profile", "EAR")):
        close.append((f"v15 {label}", _load("before", name)))
        close.append((f"v16 {label}", _load("after", name)))
    sheet(os.path.join(PREVIEW, "face-v16-closeups.png"),
          "v16 CLOSEUPS - EYES / MOUTH / FRINGE / EAR",
          "v15 / v16 same camera",
          close, cols=4, cw=SIZE[0], ch=SIZE[1])
    for src in ("face-v16-before-after.png", "face-v16-phone.png",
                "face-v16-closeups.png"):
        img = Image.open(os.path.join(PREVIEW, src))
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
