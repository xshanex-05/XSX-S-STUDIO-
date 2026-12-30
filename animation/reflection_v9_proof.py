"""Engine v9 part B proof: reflection regularity, cost and
phone contrast.

Same-camera street+props frame (no character: face/hands are
part A) with planar reflection on.  `before` runs on the v8
checkpoint code (copy this file into the extracted checkpoint
and run it there), `after` on v9, `costonly` on v9 geometry
with the v8 wet-reflection parameters (isolates the visual
cost of the rim/sheen changes from the deliberate gain
change), then `sheets` assembles
output/final/reflection-v9-before-after.png (full frame pair
+ street crop pair + 390px phone pair) and
reflection-v9-metrics.json.

Metrics: authored/scene face counts, pool-rim regularity
(rim ring only -- the v8 metric mixed rings and hid a
dominant harmonic; the old mixed-ring numbers are kept as
pool_rim_mixed_* for continuity), sample-pool harmonic
mean/max, C/NumPy composite parity, cold + warm full-frame
time at 720x1280 (warm = median of 5; cold reported too),
planar composite and final-grade time, reflection contrast
(on vs off, street crop, full size and 390px phone), and
pixel diffs before->costonly and before->after.  Visual
approval is owner/GPTWeb, not claimed here.

  python3 -m animation.reflection_v9_proof before   # v8 code
  python3 -m animation.reflection_v9_proof after    # v9 code
  python3 -m animation.reflection_v9_proof costonly # v9, v8 gain
  python3 -m animation.reflection_v9_proof sheets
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
# v8 wet parameters, for the costonly isolation render
# (highlight/smear are v9-only kwargs; costonly runs on v9)
V8_WET = dict(strength=0.94, wet_base=0.29, wet_noise=0.56,
              wet_hero=0.44, alpha_cap=0.84,
              fresnel_base=0.06, fresnel_exp=2.4,
              fade_start=11.0, fade_rate=0.07, distortion=1.9,
              highlight=0.0,
              _smear=((0.0, 3.0, 7.0, 13.0),
                      (0.45, 0.27, 0.18, 0.10)))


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


def _rim_stats(pool, cx, cz, rx, rz):
    """Rim-ring-only radius CV + harmonic shares.  The rim
    ring is the highest-y ring (pool verts rise 0.0012 per
    ring); the v8 metric took rn > 0.8, mixing the outer
    two rings and hiding the dominant harmonic."""
    v = pool.verts
    rim = v[:, 1] >= v[:, 1].max() - 1e-12
    rn = np.sqrt(((v[rim, 0] - cx) / rx) ** 2
                 + ((v[rim, 2] - cz) / rz) ** 2)
    ang = np.arctan2((v[rim, 2] - cz) / rz,
                     (v[rim, 0] - cx) / rx)
    series = rn[np.argsort(ang)]
    power = np.abs(np.fft.rfft(series - series.mean())) ** 2
    power[0] = 0
    return {
        "cv": float(series.std() / series.mean()),
        "max_share": float(power.max() / (power.sum() + 1e-20)),
        "max_k": int(np.argmax(power)),
        "share5": float(power[5] / (power.sum() + 1e-20))
        if len(power) > 5 else None,
    }


# sample pools across names/centres for rim regularity
_SAMPLE_POOLS = (
    ("hero-pool", 0.9, 0.55, 1.05, 1.45),
    ("hero-pool", -0.85, 0.55, 1.15, 1.55),
    ("lamp-pool", -1.35, -4.1, 0.9, 0.9),
    ("sign-pool", -1.35, -4.35, 1.35, 1.5),
    ("puddle", 1.2, 2.0, 0.7, 0.5),
    ("shop-pool", 3.2, -2.0, 1.0, 1.2),
)


def geometry_metrics():
    pool = _ellipse_pool((0.9, 0.013, 0.55), 1.05, 1.45,
                         (140, 210, 240), name="hero-pool",
                         alpha=0.36)
    v, a = pool.verts, pool.alpha
    rn = np.sqrt(((v[:, 0] - 0.9) / 1.05) ** 2
                 + ((v[:, 2] - 0.55) / 1.45) ** 2)
    # old v8 mixed-ring metric, kept for continuity
    rim = rn > 0.8
    rim_r = rn[rim]
    ang = np.arctan2((v[rim, 2] - 0.55) / 1.45,
                     (v[rim, 0] - 0.9) / 1.05)
    order = np.argsort(ang)
    series = rim_r[order] - rim_r.mean()
    power = np.abs(np.fft.rfft(series)) ** 2
    power[0] = 0
    hero_rim = _rim_stats(pool, 0.9, 0.55, 1.05, 1.45)
    samples = [_rim_stats(
        _ellipse_pool((cx, 0.013, cz), rx, rz, (140, 210, 240),
                      name=name, alpha=0.36), cx, cz, rx, rz)
        for name, cx, cz, rx, rz in _SAMPLE_POOLS]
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
        "pool_rim_radius_cv": hero_rim["cv"],
        "pool_rim_5fold_power_share": hero_rim["share5"],
        "pool_rim_max_harmonic_share": hero_rim["max_share"],
        "pool_rim_max_harmonic_k": hero_rim["max_k"],
        "pool_rim_mixed_cv": float(rim_r.std() / rim_r.mean()),
        "pool_rim_mixed_max_harmonic_share": float(
            power.max() / (power.sum() + 1e-20)),
        "sample_pool_rim_cv_mean": float(
            np.mean([s["cv"] for s in samples])),
        "sample_pool_rim_max_share_mean": float(
            np.mean([s["max_share"] for s in samples])),
        "sample_pool_rim_max_share_max": float(
            np.max([s["max_share"] for s in samples])),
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


def parity_metrics():
    """C vs NumPy composite on the proof frame (default wet
    parameters): v8 NumPy truncated where C rounds, a ~0.5
    level bias on every composited pixel."""
    street, props = _scene()
    focal = SIZE[1] * 1.20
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
    a = apply_planar_reflection(img, depth, rimg, rdepth, focal,
                                center=CENTER, cam_dist=12.5,
                                time=TIME)
    b = apply_planar_reflection(img, depth, rimg, rdepth, focal,
                                center=CENTER, cam_dist=12.5,
                                time=TIME, _force_numpy=True)
    d = np.abs(np.asarray(a, float) - np.asarray(b, float))
    return {"c_numpy_mean_abs": float(d.mean()),
            "c_numpy_max_abs": float(d.max())}


def render_set(tag):
    os.makedirs(PREVIEW, exist_ok=True)
    wet = V8_WET if tag == "costonly" else None
    img = render_frame(wet=wet)
    img.save(os.path.join(PREVIEW, f"reflection-v9-{tag}.png"))
    metrics = geometry_metrics()
    metrics.update(parity_metrics())
    metrics.update(_timings(wet=wet))
    off = render_frame(wet=wet, reflection=False)
    metrics["contrast"] = _contrast(img, off)
    with open(os.path.join(
            PREVIEW, f"reflection-v9-{tag}-metrics.json"),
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
            PREVIEW, f"reflection-v9-{tag}.png")).convert("RGB")
    before, after = imgs["before"], imgs["after"]
    y0 = int(SIZE[1] * 0.54)
    phone_h = int(SIZE[1] * 390 / SIZE[0])
    cells = [
        ("v8 full frame", before, "v9 full frame", after),
        ("v8 street crop", before.crop((0, y0, SIZE[0], SIZE[1])),
         "v9 street crop", after.crop((0, y0, SIZE[0], SIZE[1]))),
        ("v8 phone 390px",
         before.resize((390, phone_h), Image.LANCZOS),
         "v9 phone 390px",
         after.resize((390, phone_h), Image.LANCZOS)),
    ]
    cw = SIZE[0]
    header, label_h = 104, 44
    out_h = header + sum(max(a.height, b.height) + label_h
                         for _, a, _, b in cells)
    out = Image.new("RGB", (cw * 2, out_h), (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 18), "XSX STUDIO REFLECTION v9 - RIM + "
           "PHONE CONTRAST", font=_font(32), fill=(240, 228, 205))
    d.text((30, 62), "rim regularity, sheen cost cut, highlight gain; "
           "same camera, planar reflection on",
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
    path = os.path.join(FINAL, "reflection-v9-before-after.png")
    out.save(path)
    out.resize((390, int(out.height * 390 / out.width)),
               Image.LANCZOS).save(os.path.join(
                   PREVIEW, "reflection-v9-before-after-390.png"))
    payload = {"note": "Before = v8 checkpoint code, after = v9, "
               "costonly = v9 geometry with v8 wet gain "
               "(isolates rim/sheen visual change). Rim "
               "metrics are rim-ring only; pool_rim_mixed_* "
               "keeps the old v8 mixed-ring method. Frame times "
               "were load-contaminated (parallel agents); face "
               "counts are the cost claim. Warm frame "
               "time is median of 5 (static-geometry cache "
               "amortised over a multi-frame render); cold "
               "first frame reported too. Visual approval is "
               "owner/GPTWeb, not claimed."}
    for tag in ("before", "after", "costonly"):
        with open(os.path.join(
                PREVIEW, f"reflection-v9-{tag}-metrics.json")) as fh:
            payload[tag] = json.load(fh)
    payload["pixel_diff_before_to_costonly"] = _diff(
        before, imgs["costonly"])
    payload["pixel_diff_before_to_after"] = _diff(before, after)
    with open(os.path.join(FINAL, "reflection-v9-metrics.json"),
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
