"""Engine v12 FACE proof (track B): subdivided smooth lock
ribbons (less shard), reduced/broadened crown crest (less
quiff), ear tuck rebalanced between v10 proud and v11 tucked.

Same-camera before/after reusing the v11 cell set verbatim.
`before` rendered on the untouched v11 tree BEFORE head3d.py
was edited for v12; `after` on the live tree; `sheets`
assembles face-v12-sheet + face-v12-before-after in
output/final.  Face only.  `metrics` prints measured numbers.

  python3 -m animation.v12_face_proof before   # pre-edit tree
  python3 -m animation.v12_face_proof after
  python3 -m animation.v12_face_proof sheets
  python3 -m animation.v12_face_proof metrics
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.v11_face_proof import ALL_FACE_CELLS
from character.head3d import (_ear_meshes, _hair_locks, _hair_mesh,
                              _profile_at)
from presets.detective import DETECTIVE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)


def _lock_grid(lk):
    """(rows, cols, 3) for a lock; v11 = 4x5, v12 = 9x7
    (temple locks 3x5 -> 7x7)."""
    n = len(lk.verts)
    cols = 7 if n % 7 == 0 and n > 35 else 5
    return lk.verts.reshape(-1, cols, 3), \
        lk.colors.reshape(-1, cols, 3), cols


def metrics():
    p = DETECTIVE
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
    discs, colsteps, tip_arcs, seglens, longsteps = [], [], [], [], []
    for lk in locks:
        vv, cc3, cols = _lock_grid(lk)
        widths = [float(np.hypot(*(vv[r, -1, :2]
                                   - vv[r, 0, :2])))
                  for r in range(len(vv))]
        ratios.append(widths[-1] / max(widths))
        maxw.append(max(widths))
        cc = cc3.mean(axis=2)
        contrasts.append(float((cc[:, cols // 2]
                                / cc[:, 0]).mean()))
        c = vv[:, cols // 2, :2]
        d = np.diff(c, axis=0)
        seglens.append(float(np.linalg.norm(d, axis=1).mean()))
        dn = d / np.linalg.norm(d, axis=1, keepdims=True)
        bends.append(float(np.degrees(np.arccos(np.clip(
            (dn[:-1] * dn[1:]).sum(axis=1), -1, 1))).mean()))
        longsteps.append(float(np.abs(np.diff(
            cc[:, cols // 2])).max()))
        for r in range(len(vv)):
            slopes = np.diff(vv[r, :, 2]) / np.maximum(
                np.abs(np.diff(vv[r, :, 0])), 1e-6)
            discs.append(float(np.abs(np.diff(slopes)).mean()))
            colsteps.append(float(np.abs(np.diff(cc[r])).max()))
        tip_arcs.append(float(0.5 * (vv[-1, 0, 1] + vv[-1, -1, 1])
                              - vv[-1, cols // 2, 1]))
    print(f"locks n {len(locks)} verts/lock "
          f"{len(locks[0].verts)} faces/lock {len(locks[0].faces)} "
          f"mean max width {np.mean(maxw):.4f} tip/max "
          f"{np.mean(ratios):.3f} ridge/edge "
          f"{np.mean(contrasts):.3f} bend deg/seg "
          f"{np.mean(bends):.1f} seg-len {np.mean(seglens):.4f} "
          f"slope-disc {np.mean(discs):.3f} colstep "
          f"{np.mean(colsteps):.2f} long-colstep "
          f"{np.mean(longsteps):.2f} tip-arc "
          f"{np.mean(tip_arcs):.4f} spec {locks[0].specular} "
          f"shininess {locks[0].shininess}")
    ears = {m.name: m for m in _ear_meshes(p, 1)}
    for name in ("ear", "inner-ear", "ear-helix",
                 "ear-helix-groove", "ear-antihelix", "ear-tragus",
                 "ear-concha", "ear-crus-helix"):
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
    out = os.path.join(PREVIEW, f"face-v12-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in ALL_FACE_CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v12-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v12-sheet.png"),
          "XSX STUDIO FACE v12 - LOCKS / CROWN / EAR",
          "subdivided smooth lock ribbons, broadened lower crown "
          "crest, ear tuck rebalanced; clay = geometry",
          [(label, _load("after", name))
           for name, label, _ in ALL_FACE_CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in ALL_FACE_CELLS:
        pairs.append((f"v11 {label}", _load("before", name)))
        pairs.append((f"v12 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v12-before-after.png"),
          "XSX STUDIO FACE v12 - SAME-CAMERA v11 / v12",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    for src in ("face-v12-sheet.png",
                "face-v12-before-after.png"):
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
