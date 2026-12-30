"""Engine v7 part B proof: authored pool/sheen regularity.

Same-camera street+props frame (no character: face/hands are
part A) with planar reflection on, rendered `before` on v6
geometry and `after` on v7, then `sheets` assembles
output/final/reflection-v7-before-after.png (full frame pair +
street crop pair) and reflection-v7-metrics.json.

Regularity metrics are geometry-level and can fail: pool rim
radius variation and its 5-fold Fourier share (v6 rim wobble
was sin(5a), one harmonic), alpha variation around a fixed
pool ring (v6: exactly radial, CV 0), streak vertex-alpha
variation, and wet-sheen vertex/alpha structure (v6: one quad,
4 verts).  Visual approval is owner/GPTWeb, not claimed here.

  python3 -m animation.reflection_v7_proof before
  python3 -m animation.reflection_v7_proof after
  python3 -m animation.reflection_v7_proof sheets
"""
from __future__ import annotations

import json
import math
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from rendering.grade import apply_wet_reflection, final_grade
from rendering.mesh_renderer import painterly_finish, render_meshes
from scene.props import prop_meshes, prop_reflection_meshes
from scene.street3d import (apply_fog, reflection_source_meshes,
                            street_meshes, _ellipse_pool,
                            _reflection_streaks)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.path.join(ROOT, "output", "preview")
SIZE = (720, 1280)
TIME, SCROLL = 3.5, 4.0


def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/" + name, size)


def render_frame():
    street = street_meshes(time=TIME, scroll=SCROLL,
                           planar_reflection=True)
    props = prop_meshes(time=TIME, scroll=SCROLL,
                        planar_reflection=True)
    focal = SIZE[1] * 1.20
    img, depth = render_meshes(
        street + props, SIZE, focal=focal, center=(-0.38, 3.08),
        cam_dist=12.5,
        background=Image.new("RGB", SIZE, (13, 18, 30)),
        mode="painterly", return_depth=True)
    img = apply_wet_reflection(
        img, depth,
        reflection_source_meshes(street)
        + prop_reflection_meshes(props),
        focal, center=(-0.38, 3.08), cam_dist=12.5, time=TIME,
        scale=0.35)
    img = apply_fog(img, depth)
    return painterly_finish(final_grade(img), grain=3.0,
                            vignette=0.30)


def geometry_metrics():
    """Regularity numbers for the authored breakup layer."""
    pool = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                         (140, 210, 240), name="hero-pool",
                         alpha=0.36)
    v, a = pool.verts, pool.alpha
    # normalised radius of every vertex; rim = outer ring
    rn = np.sqrt(((v[:, 0] - 0.9) / 1.05) ** 2
                 + ((v[:, 2] - 0.55) / 1.45) ** 2)
    rim = rn > 0.8
    rim_r = rn[rim]
    # angular order around the centre for the Fourier share
    ang = np.arctan2((v[rim, 2] - 0.55) / 1.45,
                     (v[rim, 0] - 0.9) / 1.05)
    order = np.argsort(ang)
    series = rim_r[order] - rim_r.mean()
    power = np.abs(np.fft.rfft(series)) ** 2
    power[0] = 0
    # alpha around the ring nearest t=2/3 (v6: constant)
    ring_t = np.unique(np.round(rn[rn > 0.05], 3))
    t_mid = ring_t[np.argmin(np.abs(ring_t - 0.66))]
    ring_a = a[np.abs(rn - t_mid) < 0.09]
    streaks = _reflection_streaks(
        -1.35, -5.15, np.array((120, 225, 255.0)), alpha=0.64,
        length=5.4, width=0.46, seed=12)
    core = [m for m in streaks if m.name == "wet-streak"]
    core_alpha = np.concatenate([m.alpha for m in core])
    core_verts = sum(len(m.verts) for m in core)
    street = street_meshes(time=TIME, scroll=SCROLL,
                           planar_reflection=True)
    props = prop_meshes(time=TIME, scroll=SCROLL,
                        planar_reflection=True)
    sheen = [m for m in street if m.name == "wet-sheen"][0]
    authored = [m for m in street + props
                if m.name.endswith(("-pool", "-sheen", "-streak"))
                or m.name in ("puddle", "wet-sheen")]
    return {
        "pool_rim_radius_cv": float(rim_r.std() / rim_r.mean()),
        "pool_rim_radius_min": float(rim_r.min()),
        "pool_rim_radius_max": float(rim_r.max()),
        "pool_rim_5fold_power_share": float(
            power[5] / (power.sum() + 1e-20))
        if len(power) > 5 else None,
        "pool_rim_max_harmonic_share": float(
            power.max() / (power.sum() + 1e-20)),
        "pool_ring_alpha_cv": float(
            ring_a.std() / (ring_a.mean() + 1e-20)),
        "pool_alpha_max": float(a.max()),
        "pool_alpha_min": float(a.min()),
        "pool_faces": int(len(pool.faces)),
        "streak_core_meshes": len(core),
        "streak_core_verts": int(core_verts),
        "streak_core_alpha_cv": float(
            core_alpha.std() / (core_alpha.mean() + 1e-20)),
        "streak_core_alpha_min": float(core_alpha.min()),
        "wet_sheen_verts": int(len(sheen.verts)),
        "wet_sheen_faces": int(len(sheen.faces)),
        "wet_sheen_alpha_cv": float(
            sheen.alpha.std() / (sheen.alpha.mean() + 1e-20)),
        "authored_faces_total": int(
            sum(len(m.faces) for m in authored)),
        "scene_meshes_total": int(len(street) + len(props)),
        "scene_faces_total": int(
            sum(len(m.faces) for m in street + props)),
    }


def render_set(tag):
    os.makedirs(PREVIEW, exist_ok=True)
    t0 = time.time()
    img = render_frame()
    secs = time.time() - t0
    img.save(os.path.join(PREVIEW, f"reflection-v7-{tag}.png"))
    metrics = geometry_metrics()
    metrics["frame_render_s_720x1280"] = round(secs, 3)
    with open(os.path.join(
            PREVIEW, f"reflection-v7-{tag}-metrics.json"),
            "w") as fh:
        json.dump(metrics, fh, indent=2)
    print(tag, "frame", round(secs, 2), "s", metrics, flush=True)


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    before = Image.open(os.path.join(
        PREVIEW, "reflection-v7-before.png")).convert("RGB")
    after = Image.open(os.path.join(
        PREVIEW, "reflection-v7-after.png")).convert("RGB")
    # street crop: lower 46% where pools/sheen/streaks live
    y0 = int(SIZE[1] * 0.54)
    cells = [("v6 full frame", before), ("v7 full frame", after),
             ("v6 street crop", before.crop((0, y0, SIZE[0],
                                             SIZE[1]))),
             ("v7 street crop", after.crop((0, y0, SIZE[0],
                                            SIZE[1])))]
    cw = SIZE[0]
    header, label_h = 104, 44
    heights = [SIZE[1], SIZE[1] - y0]
    out_h = header + sum(h + label_h for h in heights)
    out = Image.new("RGB", (cw * 2, out_h), (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 18), "XSX STUDIO REFLECTION v7 - AUTHORED "
           "POOL/SHEEN BREAKUP", font=_font(32),
           fill=(240, 228, 205))
    d.text((30, 62), "noise-shaped pool rims/alpha, tapered "
           "streak strips, subdivided wet sheen; same camera, "
           "planar reflection on", font=_font(19, bold=False),
           fill=(158, 178, 205))
    y = header
    for row in range(2):
        for col in range(2):
            label, img = cells[row * 2 + col]
            x = col * cw
            out.paste(img, (x, y))
            d.rectangle([x, y + img.height, x + cw,
                         y + img.height + label_h],
                        fill=(13, 19, 33))
            d.text((x + 14, y + img.height + 10), label,
                   font=_font(21), fill=(235, 220, 200))
            d.rectangle([x, y, x + cw - 1,
                         y + img.height + label_h - 1],
                        outline=(38, 56, 80), width=2)
        y += heights[row] + label_h
    path = os.path.join(FINAL, "reflection-v7-before-after.png")
    out.save(path)
    out.resize((390, int(out.height * 390 / out.width)),
               Image.LANCZOS).save(os.path.join(
                   PREVIEW, "reflection-v7-before-after-390.png"))
    payload = {"note": "Geometry regularity metrics; visual "
               "approval is owner/GPTWeb, not claimed. Before "
               "= v6 authored pool/sheen/streak geometry, "
               "after = v7, same camera/time/scroll."}
    for tag in ("before", "after"):
        with open(os.path.join(
                PREVIEW, f"reflection-v7-{tag}-metrics.json")) as fh:
            payload[tag] = json.load(fh)
    with open(os.path.join(FINAL, "reflection-v7-metrics.json"),
              "w") as fh:
        json.dump(payload, fh, indent=2)
    print("wrote", path, out.size, flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    else:
        raise SystemExit(f"unknown command {cmd}")
