"""Engine v13 FACE proof: locks slash softened at close zoom,
crown apex broadened, ear de-ovalised, nose front blob reduced,
eyes de-dolled; blink/mouth invariants preserved.

Same-camera before/after reusing the v11/v12 cell set plus an
eyes close-up and a blink close-up.  `before` rendered on the
untouched v12 tree BEFORE head3d.py was edited for v13; `after`
on the live tree; `sheets` assembles face-v13-sheet +
face-v13-before-after in output/final.  Face only.  `metrics`
prints the measured numbers the v13 tests assert.

  python3 -m animation.v13_face_proof before   # pre-edit tree
  python3 -m animation.v13_face_proof after
  python3 -m animation.v13_face_proof sheets
  python3 -m animation.v13_face_proof metrics
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

from animation.cycle3_head_proof import cell, sheet
from animation.v11_face_proof import ALL_FACE_CELLS as _V11_CELLS
from character.head3d import (_brow_strands, _ear_meshes,
                              _eye_meshes, _hair_locks, _hair_mesh,
                              _lash_strands, _lid_edge_c,
                              _profile_at, build_head_mesh, compose)
from presets.detective import DETECTIVE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.environ.get(
    "XSX_PREVIEW_DIR", os.path.join(ROOT, "output", "preview"))
SIZE = (640, 640)

ALL_FACE_CELLS = _V11_CELLS + [
    ("eyes-close", "EYES close colour (sclera/lash/catchlight)",
     dict(state=compose("neutral"), yaw=0, mode="painterly",
          wardrobe="sculpt", focal_mult=3.4, center=(0, 0.04))),
    ("blink-close", "BLINK close colour (lids shut, no iris)",
     dict(state=compose("neutral", blink=1.0), yaw=0,
          mode="painterly", wardrobe="sculpt", focal_mult=3.4,
          center=(0, 0.04))),
]


def _ext(m, axis):
    return float(m.verts[:, axis].max() - m.verts[:, axis].min())


def _third_widths(verts, axis=2):
    """Width along `axis` in the upper vs lower y-third."""
    y = verts[:, 1]
    lo, hi = y.min(), y.max()
    up = verts[y > hi - (hi - lo) / 3]
    dn = verts[y < lo + (hi - lo) / 3]
    return (float(up[:, axis].max() - up[:, axis].min()),
            float(dn[:, axis].max() - dn[:, axis].min()))


def metrics_dict():
    p = DETECTIVE
    out = {}

    # --- locks vs shell (the dark-slash read) ---
    hm = _hair_mesh(p)
    hv, hc = hm.verts, hm.colors
    front_shell = hc[(hv[:, 2] > 0.30) & (hv[:, 1] > 0.55)]
    out["shell_front_lum"] = float(front_shell.mean())
    locks = _hair_locks(p)
    ratios, contrasts, maxw, bends, discs = [], [], [], [], []
    colsteps, longsteps, tip_arcs, angles = [], [], [], []
    lock_lums, edge_lums = [], []
    for lk in locks:
        vv = lk.verts.reshape(-1, 7, 3)
        cc = lk.colors.reshape(-1, 7, 3).mean(axis=2)
        widths = [float(np.hypot(*(vv[r, -1, :2]
                                   - vv[r, 0, :2])))
                  for r in range(len(vv))]
        ratios.append(widths[-1] / max(widths))
        maxw.append(max(widths))
        contrasts.append(float((cc[:, 3] / cc[:, 0]).mean()))
        c = vv[:, 3, :2]
        d = np.diff(c, axis=0)
        dn = d / np.linalg.norm(d, axis=1, keepdims=True)
        bends.append(float(np.degrees(np.arccos(np.clip(
            (dn[:-1] * dn[1:]).sum(axis=1), -1, 1))).mean()))
        whole = c[-1] - c[0]
        angles.append(float(np.degrees(
            np.arctan2(whole[0], -whole[1]))))
        longsteps.append(float(np.abs(np.diff(cc[:, 3])).max()))
        for r in range(len(vv)):
            slopes = np.diff(vv[r, :, 2]) / np.maximum(
                np.abs(np.diff(vv[r, :, 0])), 1e-6)
            discs.append(float(np.abs(np.diff(slopes)).mean()))
            colsteps.append(float(np.abs(np.diff(cc[r])).max()))
        tip_arcs.append(float(0.5 * (vv[-1, 0, 1]
                                     + vv[-1, -1, 1])
                              - vv[-1, 3, 1]))
        lock_lums.append(float(lk.colors.mean()))
        edge_lums.append(float(
            lk.colors.reshape(-1, 7, 3)[:, [0, 6]].mean()))
    out.update(
        locks_n=len(locks),
        lock_mean_width=float(np.mean(maxw)),
        lock_tip_ratio=float(np.mean(ratios)),
        lock_ridge_edge=float(np.mean(contrasts)),
        lock_bend=float(np.mean(bends)),
        lock_slope_disc=float(np.mean(discs)),
        lock_colstep=float(np.mean(colsteps)),
        lock_longstep=float(np.mean(longsteps)),
        lock_tip_arc=float(np.mean(tip_arcs)),
        lock_angle_std=float(np.std(angles)),
        lock_lum=float(np.mean(lock_lums)),
        lock_edge_lum=float(np.mean(edge_lums)),
        lock_shell_ratio=float(np.mean(lock_lums)
                               / out["shell_front_lum"]),
        lock_spec=float(locks[0].specular),
    )

    # --- crown silhouette ---
    bins = np.linspace(-0.75, 0.75, 31)
    tops = []
    for i in range(30):
        m = (hv[:, 0] >= bins[i]) & (hv[:, 0] < bins[i + 1])
        tops.append(hv[m, 1].max() if m.any() else np.nan)
    tops = np.array(tops)
    centres = (bins[:-1] + bins[1:]) / 2
    left = np.nanmean(tops[(centres >= -0.45) & (centres < -0.15)])
    right = np.nanmean(tops[(centres >= 0.15) & (centres < 0.45)])
    ymax = float(hv[:, 1].max())
    lum = hc.mean(axis=1)
    row = lum[16 * 128:17 * 128]
    edge = hv[-128:]
    front = edge[edge[:, 2] > 0.45]
    out.update(
        crown_ymax=ymax,
        crown_peak_x=float(hv[int(np.argmax(hv[:, 1])), 0]),
        crown_right_left=float(right - left),
        crown_sil_2nd=float(
            np.nanmean(np.abs(np.diff(tops, 2)))),
        crown_peak_sharp=float(
            ymax - np.nanmean(tops[np.abs(centres) < 0.30])),
        crown_plateau=float(
            np.nansum(tops > ymax - 0.02) * 0.05),
        hair_row_std=float(row.std()),
        hair_row_hf=float(np.abs(np.diff(row)).mean()),
        hair_front_edge_std=float(front[:, 1].std()),
    )

    # --- ear ---
    ears = {m.name: m for m in _ear_meshes(p, 1)}
    allv = np.vstack([m.verts for m in ears.values()])
    w, *_ = _profile_at(np.array([-0.05]), p)
    helix_up, helix_dn = _third_widths(ears["ear-helix"].verts)
    shell_up, shell_dn = _third_widths(ears["ear"].verts)
    trag = ears["ear-tragus"].verts
    z0, z1 = trag[:, 2].min(), trag[:, 2].max()
    back = trag[trag[:, 2] < z0 + (z1 - z0) / 3]
    fwd = trag[trag[:, 2] > z1 - (z1 - z0) / 3]
    out.update(
        ear_proud=float(allv[:, 0].max() - w[0]),
        ear_helix_concha=float(
            ears["ear-helix"].verts[:, 0].max()
            - ears["ear-concha"].verts[:, 0].max()),
        ear_anti_gap=float(
            ears["ear-helix"].verts[:, 0].max()
            - ears["ear-antihelix"].verts[:, 0].max()),
        ear_shell_y=_ext(ears["ear"], 1),
        ear_shell_z=_ext(ears["ear"], 2),
        ear_shell_colstd=float(
            ears["ear"].colors.mean(axis=1).std()),
        ear_helix_up_dn=float(helix_up / max(helix_dn, 1e-9)),
        ear_shell_up_dn=float(shell_up / max(shell_dn, 1e-9)),
        ear_lobe_x=_ext(ears["ear-lobe"], 0),
        ear_lobe_y=_ext(ears["ear-lobe"], 1),
        ear_groove_lum=float(
            ears["ear-helix-groove"].colors.mean()),
        ear_anti_y=_ext(ears["ear-antihelix"], 1),
        ear_tragus_ratio=float(
            (back[:, 1].max() - back[:, 1].min())
            / max(fwd[:, 1].max() - fwd[:, 1].min(), 1e-9)),
    )

    # --- nose ---
    head = build_head_mesh(p)
    v, col = head.verts, head.colors
    tip_y = -0.10 - 0.245 * p.nose_length
    sel = v[np.abs(v[:, 1] - tip_y) < 0.015]

    def z_at(x0, y0, half_x=0.02, half_y=0.03):
        m = v[(np.abs(v[:, 0] - x0) < half_x)
              & (np.abs(v[:, 1] - y0) < half_y)]
        return float(m[:, 2].max())

    centre = float(sel[np.abs(sel[:, 0]) < 0.02, 2].max())
    tdp = float(sel[np.abs(sel[:, 0] - 0.05) < 0.02, 2].max())
    lob = sel[sel[:, 2] > tdp - 0.02]
    wing_y = tip_y - 0.072
    nostril = col[(np.abs(np.abs(v[:, 0]) - 0.074) < 0.03)
                  & (np.abs(v[:, 1] - (wing_y - 0.050)) < 0.03)
                  & (v[:, 2] > 0.4)]
    out.update(
        nose_centre=centre,
        nose_tdp=tdp,
        nose_centre_tdp=float(centre - tdp),
        nose_lobule_width=float(lob[:, 0].max()
                                - lob[:, 0].min()),
        nose_wing_z=z_at(0.148, wing_y, 0.03, 0.04),
        nose_groove_z=z_at(0.205, wing_y, 0.025, 0.04),
        nose_nostril_lum=float(nostril.mean())
        if len(nostril) else float("nan"),
        nose_dorsum_side_z=z_at(0.122, -0.10, 0.025, 0.05),
        nose_dorsum_centre_z=z_at(0.0, -0.10, 0.02, 0.05),
    )
    out["nose_wing_groove_step"] = float(
        out["nose_wing_z"] - out["nose_groove_z"])
    out["nose_dorsum_step"] = float(
        out["nose_dorsum_centre_z"] - out["nose_dorsum_side_z"])

    # --- eyes / brows ---
    st = compose("neutral")
    shut = compose("neutral", blink=1.0)
    eye = {m.name: m for m in _eye_meshes(p, st, 1)}
    ball = eye["eyeball"]
    cz = float(ball.verts[:, 2].mean())
    r = p.eye_size
    front_ball = ball.verts[:, 2] > cz + 0.55 * r
    upper = front_ball & (ball.verts[:, 1] > 0.35 * r)
    lower = front_ball & (ball.verts[:, 1] < -0.35 * r)
    lash = _lash_strands(p, st, 1).verts.reshape(-1, 3, 3)
    lash_len = np.linalg.norm(
        lash[:, 2] - lash[:, :2].mean(axis=1), axis=1)
    brow = _brow_strands(p, st, 1).verts.reshape(-1, 4, 3)
    brow_len = np.linalg.norm(
        brow[:, 2:].mean(axis=1) - brow[:, :2].mean(axis=1),
        axis=1)
    out.update(
        eye_sclera_lum=float(ball.colors[front_ball].mean()),
        eye_sclera_up_lo=float(ball.colors[upper].mean()
                               / ball.colors[lower].mean()),
        eye_iris_lum_std=float(
            eye["iris"].colors.mean(axis=1).std()),
        eye_catch_ext=_ext(eye["catchlight"], 0),
        eye_catch_lum=float(eye["catchlight"].colors.mean()),
        eye_catch2_ext=(_ext(eye["catchlight-2"], 0)
                        if "catchlight-2" in eye else 0.0),
        eye_lash_len=float(lash_len.mean()),
        eye_lash_upper_lum=float(
            eye["lash-upper"].colors.mean()),
        eye_caruncle_x=_ext(eye["caruncle"], 0),
        eye_caruncle_lum=float(eye["caruncle"].colors.mean()),
        brow_strand_len=float(brow_len.mean()),
        eye_lid_upper_lum=float(eye["lid-upper"].colors.mean()),
        eye_lid_upper_std=float(
            eye["lid-upper"].colors.mean(axis=1).std()),
        eye_tear_lum=float(eye["tear-line"].colors.mean()),
        eye_tear_spec=float(eye["tear-line"].specular),
        lid_open_upper=float(_lid_edge_c(st, True)),
        lid_open_lower=float(_lid_edge_c(st, False)),
        lid_shut_upper=float(_lid_edge_c(shut, True)),
        lid_shut_lower=float(_lid_edge_c(shut, False)),
    )
    return out


def metrics():
    for k, val in metrics_dict().items():
        print(f"{k} {val:.4f}" if isinstance(val, float)
              else f"{k} {val}")


def render_set(tag):
    out = os.path.join(PREVIEW, f"face-v13-{tag}")
    os.makedirs(out, exist_ok=True)
    for name, _label, kw in ALL_FACE_CELLS:
        cell(SIZE, **kw).save(os.path.join(out, name + ".png"))
        print(tag, "face", name, flush=True)


def _load(tag, name):
    return Image.open(os.path.join(
        PREVIEW, f"face-v13-{tag}", name + ".png")).convert("RGB")


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    sheet(os.path.join(FINAL, "face-v13-sheet.png"),
          "XSX STUDIO FACE v13 - LOCKS / CROWN / EAR / NOSE / EYES",
          "locks sunk into shell value, broader crown apex, "
          "de-ovalised ear, stepped nose wing/groove, de-dolled eyes; "
          "clay = geometry",
          [(label, _load("after", name))
           for name, label, _ in ALL_FACE_CELLS],
          cols=4, cw=SIZE[0], ch=SIZE[1])
    pairs = []
    for name, label, _ in ALL_FACE_CELLS:
        pairs.append((f"v12 {label}", _load("before", name)))
        pairs.append((f"v13 {label}", _load("after", name)))
    sheet(os.path.join(FINAL, "face-v13-before-after.png"),
          "XSX STUDIO FACE v13 - SAME-CAMERA v12 / v13",
          "identical camera, framing, lighting, background",
          pairs, cols=4, cw=SIZE[0], ch=SIZE[1])
    for src in ("face-v13-sheet.png",
                "face-v13-before-after.png"):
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
