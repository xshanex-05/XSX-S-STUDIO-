"""Engine v11 FACE proof: soft wrapped hair locks, asymmetric
crown crest, seated ear with proud antihelix + pointed tragus,
narrower nose lobule with a clear TDP margin.

Same-camera before/after, adapted from animation/v10_face_proof.py.
`before` was rendered on the untouched v10 tree BEFORE head3d.py
was edited for v11; `after` on the live tree; `sheets` assembles
face-v11-sheet + face-v11-before-after in output/final.  Face
only (no hands/demo).  `metrics` prints the measured geometry /
colour numbers the v11 tests assert, for before/after reporting.

  python3 -m animation.v11_face_proof before   # pre-edit tree
  python3 -m animation.v11_face_proof after
  python3 -m animation.v11_face_proof sheets
  python3 -m animation.v11_face_proof metrics
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.face_v5_proof import CELLS as FACE_CELLS
from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              _profile_at, build_head_mesh, compose)
from presets.detective import DETECTIVE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)

_KEEP = ("front-nohat", "three-quarter", "profile", "front-clay",
         "three-quarter-clay", "ear-hair")
BASE_CELLS = [c for c in FACE_CELLS if c[0] in _KEEP]

EXTRA_FACE_CELLS = [
    ("crown-front", "CROWN front colour (asymmetric crest)",
     dict(state=compose("neutral"), yaw=0, pitch=8,
          mode="painterly", wardrobe="sculpt", focal_mult=1.9,
          center=(0, 0.62))),
    ("crown-clay", "CROWN front clay (silhouette)",
     dict(state=compose("neutral"), yaw=0, pitch=8, mode="clay",
          wardrobe="sculpt", focal_mult=1.9, center=(0, 0.62))),
    ("locks-close", "LOCKS close colour (wrapped soft clumps)",
     dict(state=compose("neutral"), yaw=12, pitch=6,
          mode="painterly", wardrobe="sculpt", focal_mult=3.0,
          center=(-0.10, 0.62))),
    ("locks-clay", "LOCKS close clay (cross-section)",
     dict(state=compose("neutral"), yaw=12, pitch=6, mode="clay",
          wardrobe="sculpt", focal_mult=3.0,
          center=(-0.10, 0.62))),
    ("ears-front", "EARS front colour (seated, not sticking out)",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt", focal_mult=1.7, center=(0, -0.05))),
    ("ear-close", "EAR close colour profile (antihelix/tragus)",
     dict(state=compose("neutral"), yaw=86, mode="painterly",
          wardrobe="sculpt", focal_mult=3.2, center=(-0.02, 0.02))),
    ("ear-clay", "EAR close clay profile",
     dict(state=compose("neutral"), yaw=86, mode="clay",
          wardrobe="sculpt", focal_mult=2.8, center=(-0.02, 0.02))),
    ("nose-front-close", "NOSE front close colour (TDP margin)",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt", focal_mult=3.0, center=(0, -0.28))),
    ("nose-close", "NOSE close three-quarter colour",
     dict(state=compose("neutral"), yaw=34, mode="painterly",
          wardrobe="sculpt", focal_mult=3.0, center=(0.12, -0.30))),
    ("nose-profile-clay", "NOSE profile clay (tip plateau)",
     dict(state=compose("neutral"), yaw=86, mode="clay",
          wardrobe="sculpt", focal_mult=2.6, center=(0.48, -0.42))),
]
ALL_FACE_CELLS = BASE_CELLS + EXTRA_FACE_CELLS


def metrics():
    p = DETECTIVE
    v = build_head_mesh(p).verts
    tip_y = -0.10 - 0.245 * p.nose_length
    sel = v[np.abs(v[:, 1] - tip_y) < 0.015]

    def z_at(x0, half=0.02):
        m = sel[np.abs(sel[:, 0] - x0) < half]
        return float(m[:, 2].max())

    centre, tdp, flank = z_at(0.0), z_at(0.05), z_at(0.10)
    true_centre = z_at(0.0, 0.0125)
    band = v[(np.abs(v[:, 1] - tip_y) < 0.06)
             & (np.abs(v[:, 0]) < 0.16)]
    top = band[int(np.argmax(band[:, 2]))]
    lob = v[np.abs(v[:, 1] - tip_y) < 0.04]
    lob = lob[lob[:, 2] > tdp - 0.02]
    print(f"nose centre {centre:.4f} true-centre {true_centre:.4f} "
          f"TDP {tdp:.4f} flank {flank:.4f} centre-TDP "
          f"{centre - tdp:.4f} lobule-width-TDP-0.02 "
          f"{lob[:, 0].max() - lob[:, 0].min():.4f} "
          f"tip-band max vert x {top[0]:.4f} y {top[1]:.4f} "
          f"z {top[2]:.4f}")
    hm = _hair_mesh(p)
    hv, hc = hm.verts, hm.colors
    lum = hc.mean(axis=1)
    row = lum[16 * 128:17 * 128]
    bins = np.linspace(-0.75, 0.75, 31)
    tops = []
    for i in range(30):
        m = (hv[:, 0] >= bins[i]) & (hv[:, 0] < bins[i + 1])
        tops.append(hv[m, 1].max() if m.any() else np.nan)
    tops = np.array(tops)
    centres = (bins[:-1] + bins[1:]) / 2
    left = np.nanmean(tops[(centres >= -0.45) & (centres < -0.15)])
    right = np.nanmean(tops[(centres >= 0.15) & (centres < 0.45)])
    peak = hv[int(np.argmax(hv[:, 1]))]
    edge = hv[-128:]
    front = edge[edge[:, 2] > 0.45]
    print(f"hair row16 lum std {row.std():.2f} hf "
          f"{np.abs(np.diff(row)).mean():.2f} front-edge y std "
          f"{front[:, 1].std():.4f} silhouette 2nd-diff "
          f"{np.nanmean(np.abs(np.diff(tops, 2))):.4f} "
          f"ymax {hv[:, 1].max():.4f} peak-x {peak[0]:.4f} "
          f"crown right-left {right - left:.4f} "
          f"(R {right:.4f} L {left:.4f})")
    locks = _hair_locks(p)
    ratios, contrasts, maxw, bends = [], [], [], []
    discs, colsteps, tip_arcs = [], [], []
    for lk in locks:
        vv = lk.verts.reshape(-1, 5, 3)
        widths = [float(np.hypot(*(vv[r, -1, :2]
                                   - vv[r, 0, :2])))
                  for r in range(len(vv))]
        ratios.append(widths[-1] / max(widths))
        maxw.append(max(widths))
        cc = lk.colors.reshape(-1, 5, 3).mean(axis=2)
        contrasts.append(float((cc[:, 2] / cc[:, 0]).mean()))
        c = vv[:, 2, :2]
        d = np.diff(c, axis=0)
        d = d / np.linalg.norm(d, axis=1, keepdims=True)
        bends.append(float(np.degrees(np.arccos(np.clip(
            (d[:-1] * d[1:]).sum(axis=1), -1, 1))).mean()))
        for r in range(len(vv)):
            slopes = np.diff(vv[r, :, 2]) / np.maximum(
                np.abs(np.diff(vv[r, :, 0])), 1e-6)
            discs.append(float(np.abs(np.diff(slopes)).mean()))
            colsteps.append(float(np.abs(np.diff(cc[r])).max()))
        # tip arc: edge tips sit higher (shorter) than centre tip
        tip_arcs.append(float(0.5 * (vv[-1, 0, 1] + vv[-1, -1, 1])
                              - vv[-1, 2, 1]))
    print(f"locks n {len(locks)} mean max width "
          f"{np.mean(maxw):.4f} tip/max {np.mean(ratios):.3f} "
          f"ridge/edge {np.mean(contrasts):.3f} bend deg "
          f"{np.mean(bends):.1f} slope-disc {np.mean(discs):.3f} "
          f"colstep {np.mean(colsteps):.2f} tip-arc "
          f"{np.mean(tip_arcs):.4f} spec {locks[0].specular} "
          f"shininess {locks[0].shininess}")
    ears = {m.name: m for m in _ear_meshes(p, 1)}
    for name in ("ear", "inner-ear", "ear-helix",
                 "ear-helix-groove", "ear-antihelix", "ear-tragus",
                 "ear-concha", "ear-crus-helix"):
        if name not in ears:
            print(f"ear {name} absent")
            continue
        m = ears[name]
        ext = m.verts.max(axis=0) - m.verts.min(axis=0)
        print(f"ear {name} ext xyz {ext[0]:.3f} {ext[1]:.3f} "
              f"{ext[2]:.3f} xmax {m.verts[:, 0].max():.4f} "
              f"colmean {m.colors.mean():.1f} "
              f"colstd {m.colors.mean(axis=1).std():.2f}")
    trag = ears["ear-tragus"].verts
    z0, z1 = trag[:, 2].min(), trag[:, 2].max()
    back = trag[trag[:, 2] < z0 + (z1 - z0) / 3]
    fwd = trag[trag[:, 2] > z1 - (z1 - z0) / 3]
    print(f"tragus back-third/front-third yext "
          f"{(back[:, 1].max() - back[:, 1].min()):.4f}/"
          f"{(fwd[:, 1].max() - fwd[:, 1].min()):.4f}")
    depth = (ears["ear-helix"].verts[:, 0].max()
             - ears["ear-concha"].verts[:, 0].max())
    allv = np.vstack([m.verts for m in ears.values()])
    w, *_ = _profile_at(np.array([-0.05]), p)
    print(f"ear helix-concha depth {depth:.4f} meshes "
          f"{len(ears)} all-xmax {allv[:, 0].max():.4f} "
          f"proud-of-profile {allv[:, 0].max() - w[0]:.4f} "
          f"antihelix-helix xmax gap "
          f"{ears['ear-helix'].verts[:, 0].max() - ears['ear-antihelix'].verts[:, 0].max():.4f}")


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v11-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in ALL_FACE_CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v11-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v11-sheet.png"),
          "XSX STUDIO FACE v11 - LOCKS / CROWN / EAR / NOSE",
          "wrapped soft locks, asymmetric crown crest, seated ear "
          "with proud antihelix + pointed tragus, narrower lobule "
          "with TDP margin; clay = geometry",
          [(label, _load("after", name))
           for name, label, _ in ALL_FACE_CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in ALL_FACE_CELLS:
        pairs.append((f"v10 {label}", _load("before", name)))
        pairs.append((f"v11 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v11-before-after.png"),
          "XSX STUDIO FACE v11 - SAME-CAMERA v10 / v11",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    for src in ("face-v11-sheet.png",
                "face-v11-before-after.png"):
        img = Image.open(os.path.join(FINAL, src))
        img.resize((390, int(img.height * 390 / img.width)),
                   Image.LANCZOS).save(os.path.join(
                       PREVIEW, src.replace(".png", "-390.png")))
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
