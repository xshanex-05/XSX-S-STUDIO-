"""Engine v8 part B proof: reflection cost + phone readability.

Same-camera street+props frame (no character: face/hands are
part A) with planar reflection on.  `before` runs on the v7
checkpoint code, `after` on v8, `costonly` on v8 geometry/cache
with the v7 wet-reflection parameters (isolates the visual cost
of the face/cache cuts from the deliberate gain change), then
`sheets` assembles output/final/reflection-v8-before-after.png
(full frame pair + street crop pair + 390px phone pair) and
reflection-v8-metrics.json.

Metrics: authored/scene face counts, geometry regularity (v7
suite), cold + warm full-frame time at 720x1280 (warm = median
of 5, the demo renders hundreds of frames so the static-geometry
cache amortises; cold is reported too), planar composite and
final-grade time, reflection contrast (reflection on vs off,
mean |diff| and luminance std in the street crop, full size and
downscaled to 390px wide), and pixel diffs before->costonly
(cost cuts only) and before->after (cost + gain).  Visual
approval is owner/GPTWeb, not claimed here.

  python3 -m animation.reflection_v8_proof before   # v7 code
  python3 -m animation.reflection_v8_proof after    # v8 code
  python3 -m animation.reflection_v8_proof costonly # v8, v7 gain
  python3 -m animation.reflection_v8_proof sheets
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import scene.street3d as street3d
from rendering.grade import (apply_planar_reflection,
                             apply_wet_reflection, final_grade,
                             mirror_meshes, prepare_reflectors)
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
CENTER = (-0.38, 3.08)
# v7 wet parameters, for the costonly isolation render
V7_WET = dict(strength=0.88, wet_base=0.34, wet_noise=0.46,
              wet_hero=0.38, alpha_cap=0.80,
              fresnel_base=0.06, fresnel_exp=2.4,
              fade_start=11.0, fade_rate=0.07, distortion=1.9)


def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/" + name, size)


def _scene():
    street = street_meshes(time=TIME, scroll=SCROLL,
                           planar_reflection=True)
    props = prop_meshes(time=TIME, scroll=SCROLL,
                        planar_reflection=True)
    return street, props


def render_frame(wet=None, reflection=True):
    street, props = _scene()
    focal = SIZE[1] * 1.20
    img, depth = render_meshes(
        street + props, SIZE, focal=focal, center=CENTER,
        cam_dist=12.5,
        background=Image.new("RGB", SIZE, (13, 18, 30)),
        mode="painterly", return_depth=True)
    if reflection:
        kw = dict(wet) if wet else {}
        strength = kw.pop("strength", None)
        extra = {}
        if strength is not None:
            extra["strength"] = strength
        img = apply_wet_reflection(
            img, depth,
            reflection_source_meshes(street)
            + prop_reflection_meshes(props),
            focal, center=CENTER, cam_dist=12.5, time=TIME,
            scale=0.35, **extra, **kw)
    img = apply_fog(img, depth)
    return painterly_finish(final_grade(img), grain=3.0,
                            vignette=0.30)


def geometry_metrics():
    pool = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                         (140, 210, 240), name="hero-pool",
                         alpha=0.36)
    v, a = pool.verts, pool.alpha
    rn = np.sqrt(((v[:, 0] - 0.9) / 1.05) ** 2
                 + ((v[:, 2] - 0.55) / 1.45) ** 2)
    rim = rn > 0.8
    rim_r = rn[rim]
    ang = np.arctan2((v[rim, 2] - 0.55) / 1.45,
                     (v[rim, 0] - 0.9) / 1.05)
    order = np.argsort(ang)
    series = rim_r[order] - rim_r.mean()
    power = np.abs(np.fft.rfft(series)) ** 2
    power[0] = 0
    ring_t = np.unique(np.round(rn[rn > 0.05], 3))
    t_mid = ring_t[np.argmin(np.abs(ring_t - 0.66))]
    ring_a = a[np.abs(rn - t_mid) < 0.09]
    streaks = _reflection_streaks(
        -1.35, -5.15, np.array((120, 225, 255.0)), alpha=0.64,
        length=5.4, width=0.46, seed=12)
    core = [m for m in streaks if m.name == "wet-streak"]
    core_alpha = np.concatenate([m.alpha for m in core])
    street, props = _scene()
    sheen = [m for m in street if m.name == "wet-sheen"][0]
    authored = [m for m in street + props
                if m.name.endswith(("-pool", "-sheen", "-streak"))
                or m.name in ("puddle", "wet-sheen")]
    by_name = {}
    for m in authored:
        by_name[m.name] = by_name.get(m.name, 0) + len(m.faces)
    return {
        "pool_rim_radius_cv": float(rim_r.std() / rim_r.mean()),
        "pool_rim_5fold_power_share": float(
            power[5] / (power.sum() + 1e-20))
        if len(power) > 5 else None,
        "pool_rim_max_harmonic_share": float(
            power.max() / (power.sum() + 1e-20)),
        "pool_ring_alpha_cv": float(
            ring_a.std() / (ring_a.mean() + 1e-20)),
        "pool_faces": int(len(pool.faces)),
        "streak_core_meshes": len(core),
        "streak_core_alpha_cv": float(
            core_alpha.std() / (core_alpha.mean() + 1e-20)),
        "wet_sheen_verts": int(len(sheen.verts)),
        "wet_sheen_faces": int(len(sheen.faces)),
        "authored_faces_total": int(
            sum(len(m.faces) for m in authored)),
        "authored_faces_by_name": dict(
            sorted(by_name.items(), key=lambda kv: -kv[1])),
        "scene_meshes_total": int(len(street) + len(props)),
        "scene_faces_total": int(
            sum(len(m.faces) for m in street + props)),
    }


def _contrast(on, off):
    """Reflection readability: on-vs-off difference and street
    luminance spread, full size and at 390px phone width."""
    out = {}
    for tag, a, b in (("full", on, off),
                      ("phone390",
                       on.resize((390, int(SIZE[1] * 390
                                           / SIZE[0])),
                                 Image.LANCZOS),
                       off.resize((390, int(SIZE[1] * 390
                                            / SIZE[0])),
                                  Image.LANCZOS))):
        y0 = int(a.height * 0.54)
        ca = np.asarray(a.crop((0, y0, a.width, a.height)),
                        float)
        cb = np.asarray(b.crop((0, y0, b.width, b.height)),
                        float)
        lum = ca @ np.array([0.299, 0.587, 0.114])
        out[tag] = {
            "refl_mean_abs_diff_street": float(
                np.abs(ca - cb).mean()),
            "refl_p95_abs_diff_street": float(
                np.percentile(np.abs(ca - cb), 95)),
            "street_lum_std": float(lum.std()),
            "street_lum_mean": float(lum.mean()),
        }
    return out


def _timings(wet=None):
    clear = getattr(street3d, "_clear_authored_cache", None)
    if clear:
        clear()
    t0 = time.perf_counter()
    render_frame(wet=wet)
    cold = time.perf_counter() - t0
    warm = []
    for _ in range(5):
        t0 = time.perf_counter()
        render_frame(wet=wet)
        warm.append(time.perf_counter() - t0)
    # stage timings on the warm scene
    street, props = _scene()
    focal = SIZE[1] * 1.20
    t0 = time.perf_counter()
    for _ in range(5):
        _scene()
    build = (time.perf_counter() - t0) / 5
    img, depth = render_meshes(
        street + props, SIZE, focal=focal, center=CENTER,
        cam_dist=12.5,
        background=Image.new("RGB", SIZE, (13, 18, 30)),
        mode="painterly", return_depth=True)
    src = reflection_source_meshes(street) \
        + prop_reflection_meshes(props)
    rw, rh = int(SIZE[0] * 0.35), int(SIZE[1] * 0.35)
    prep = prepare_reflectors(src, (rw, rh), focal * 0.35,
                              center=CENTER, cam_dist=12.5)
    rimg, rdepth = render_meshes(
        mirror_meshes(prep), (rw, rh), focal=focal * 0.35,
        center=CENTER, cam_dist=12.5,
        background=Image.new("RGB", (rw, rh), (0, 0, 0)),
        return_depth=True)
    kw = dict(wet) if wet else {}
    strength = kw.pop("strength", 0.88)
    comp_times = []
    for _ in range(10):
        t0 = time.perf_counter()
        apply_planar_reflection(
            img, depth, rimg, rdepth, focal, center=CENTER,
            cam_dist=12.5, time=TIME, strength=strength, **kw)
        comp_times.append(time.perf_counter() - t0)
    grade_times = []
    for _ in range(10):
        t0 = time.perf_counter()
        final_grade(img)
        grade_times.append(time.perf_counter() - t0)
    return {
        "frame_cold_s_720x1280": round(cold, 4),
        "frame_warm_median_s_720x1280": round(
            statistics.median(warm), 4),
        "frame_warm_min_s_720x1280": round(min(warm), 4),
        "frame_warm_all_s": [round(w, 4) for w in warm],
        "scene_build_warm_s": round(build, 4),
        "planar_composite_median_s": round(
            statistics.median(comp_times), 4),
        "planar_composite_min_s": round(min(comp_times), 4),
        "final_grade_median_s": round(
            statistics.median(grade_times), 4),
        "final_grade_min_s": round(min(grade_times), 4),
    }


def render_set(tag):
    os.makedirs(PREVIEW, exist_ok=True)
    wet = V7_WET if tag == "costonly" else None
    img = render_frame(wet=wet)
    img.save(os.path.join(PREVIEW, f"reflection-v8-{tag}.png"))
    metrics = geometry_metrics()
    metrics.update(_timings(wet=wet))
    off = render_frame(wet=wet, reflection=False)
    metrics["contrast"] = _contrast(img, off)
    with open(os.path.join(
            PREVIEW, f"reflection-v8-{tag}-metrics.json"),
            "w") as fh:
        json.dump(metrics, fh, indent=2)
    print(tag, json.dumps(metrics, indent=1), flush=True)


def _diff(a, b):
    d = np.abs(np.asarray(a, float) - np.asarray(b, float))
    y0 = int(a.height * 0.54)
    street = d[y0:]
    phone_a = a.resize((390, int(a.height * 390 / a.width)),
                       Image.LANCZOS)
    phone_b = b.resize((390, int(b.height * 390 / b.width)),
                       Image.LANCZOS)
    pd = np.abs(np.asarray(phone_a, float)
                - np.asarray(phone_b, float))
    return {
        "mean_abs": float(d.mean()),
        "p95_abs": float(np.percentile(d, 95)),
        "max_abs": float(d.max()),
        "frac_px_gt8": float((d.max(axis=2) > 8).mean()),
        "street_mean_abs": float(street.mean()),
        "phone390_mean_abs": float(pd.mean()),
        "phone390_p95_abs": float(np.percentile(pd, 95)),
    }


def sheets():
    os.makedirs(FINAL, exist_ok=True)
    imgs = {}
    for tag in ("before", "after", "costonly"):
        imgs[tag] = Image.open(os.path.join(
            PREVIEW, f"reflection-v8-{tag}.png")).convert("RGB")
    before, after = imgs["before"], imgs["after"]
    y0 = int(SIZE[1] * 0.54)
    phone_h = int(SIZE[1] * 390 / SIZE[0])
    cells = [
        ("v7 full frame", before, "v8 full frame", after),
        ("v7 street crop", before.crop((0, y0, SIZE[0], SIZE[1])),
         "v8 street crop", after.crop((0, y0, SIZE[0], SIZE[1]))),
        ("v7 phone 390px",
         before.resize((390, phone_h), Image.LANCZOS),
         "v8 phone 390px",
         after.resize((390, phone_h), Image.LANCZOS)),
    ]
    cw = SIZE[0]
    header, label_h = 104, 44
    out_h = header + sum(max(a.height, b.height) + label_h
                         for _, a, _, b in cells)
    out = Image.new("RGB", (cw * 2, out_h), (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 18), "XSX STUDIO REFLECTION v8 - COST CUT + "
           "WET GAIN", font=_font(32), fill=(240, 228, 205))
    d.text((30, 62), "cached/reduced authored geometry, stronger "
           "wet contrast; same camera, planar reflection on",
           font=_font(19, bold=False), fill=(158, 178, 205))
    y = header
    for lab_a, img_a, lab_b, img_b in cells:
        row_h = max(img_a.height, img_b.height)
        for col, (label, img) in enumerate(
                ((lab_a, img_a), (lab_b, img_b))):
            x = col * cw + (cw - img.width) // 2
            out.paste(img, (x, y))
            d.rectangle([col * cw, y + row_h, col * cw + cw,
                         y + row_h + label_h], fill=(13, 19, 33))
            d.text((col * cw + 14, y + row_h + 10), label,
                   font=_font(21), fill=(235, 220, 200))
            d.rectangle([col * cw, y, col * cw + cw - 1,
                         y + row_h + label_h - 1],
                        outline=(38, 56, 80), width=2)
        y += row_h + label_h
    path = os.path.join(FINAL, "reflection-v8-before-after.png")
    out.save(path)
    out.resize((390, int(out.height * 390 / out.width)),
               Image.LANCZOS).save(os.path.join(
                   PREVIEW, "reflection-v8-before-after-390.png"))
    payload = {"note": "Before = v7 checkpoint code, after = v8, "
               "costonly = v8 geometry/cache with v7 wet gain "
               "(isolates cost-cut visual change). Warm frame "
               "time is median of 5 (static-geometry cache "
               "amortised over a multi-frame render); cold "
               "first frame reported too. Visual approval is "
               "owner/GPTWeb, not claimed."}
    for tag in ("before", "after", "costonly"):
        with open(os.path.join(
                PREVIEW, f"reflection-v8-{tag}-metrics.json")) as fh:
            payload[tag] = json.load(fh)
    payload["pixel_diff_before_to_costonly"] = _diff(
        before, imgs["costonly"])
    payload["pixel_diff_before_to_after"] = _diff(before, after)
    with open(os.path.join(FINAL, "reflection-v8-metrics.json"),
              "w") as fh:
        json.dump(payload, fh, indent=2)
    print("wrote", path, out.size, flush=True)
    print(json.dumps(payload["pixel_diff_before_to_costonly"],
                     indent=1))
    print(json.dumps(payload["pixel_diff_before_to_after"],
                     indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "after"
    if cmd in ("before", "after", "costonly"):
        render_set(cmd)
    elif cmd == "sheets":
        sheets()
    else:
        raise SystemExit(f"unknown command {cmd}")
