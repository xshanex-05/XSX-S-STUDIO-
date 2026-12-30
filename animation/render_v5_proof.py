"""Render v5 proof: shadow tuning + reflection coverage + speed.

Renders the demo frames at t=5.8 (poster) and t=2.5 (wide walk)
twice from the SAME meshes: once with v4 shadow/reflection
parameters and the v4 reflector list, once with v5 defaults and
expanded coverage.  Also renders the v5 shadow map and the
mirrored reflection scene as debug panels, and times the
reflection+shadow+grade passes interleaved (v4-emulated vs v5;
the v4 composite here runs on the v5 C core, so the v4 side is
flattered -- see the workstream report for true v4-code timings).

Run: python3 -m animation.render_v5_proof
Outputs: output/final/render-v5-sheet.png
         output/final/render-v5-before-after.png
         output/preview/render-v5-sheet-390.png
"""
from __future__ import annotations

import os
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from animation.props_sound_demo import SIZE, frame_state
from character.body3d import assemble_character, transform_meshes
from presets.detective import PRESETS
from rendering.grade import (apply_planar_reflection,
                             apply_wet_reflection, final_grade,
                             mirror_meshes, prepare_reflectors)
from rendering.mesh_renderer import painterly_finish, render_meshes
from rendering.shadows import apply_shadow_map, build_shadow_map
from scene.props import prop_meshes, prop_reflection_meshes
from scene.street3d import (apply_fog, reflection_source_meshes,
                            street_meshes)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
PREVIEW = os.path.join(ROOT, "output", "preview")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# v4 parameter set, for the before side of the sheet.
V4_WET = dict(strength=0.95, distortion=2.4, wet_base=0.50,
              wet_noise=0.42, wet_hero=0.32, alpha_cap=0.92,
              fresnel_base=0.08, fresnel_exp=2.0,
              fade_start=13.0, fade_rate=0.055)


def _v4_reflectors(street, props, char):
    keep = [m for m in street
            if m.name.startswith("neon-")
            or m.name in ("lamp-head", "lamp-glow",
                          "sign-border-glow")]
    keep += [m for m in props if m.name in (
        "lantern-glass", "lantern-flame", "lantern-glow",
        "train-headlight", "train-taillight", "train-glow")]
    return keep + list(char)


def _frame_meshes(t, p, wd):
    pose, face, yaw, focal_k, cy, scroll = frame_state(t)
    street = street_meshes(time=t, scroll=scroll,
                           planar_reflection=True)
    props = prop_meshes(time=t, scroll=scroll,
                        planar_reflection=True)
    char = transform_meshes(assemble_character(p, wd, face, pose),
                            yaw=yaw)
    return street, props, char, SIZE[1] * focal_k, cy


def _render(t, street, props, char, focal, cy, version):
    img, depth = render_meshes(
        street + props + char, SIZE, focal=focal,
        center=(-0.38, cy), cam_dist=12.5,
        background=Image.new("RGB", SIZE, (13, 18, 30)),
        mode="painterly", return_depth=True)
    if version == 4:
        # v4: sparse reflectors, no LOD/cull, old wet params;
        # old light/bias/strength, fixed 3x3 PCF, no gap fade
        rw, rh = int(SIZE[0] * 0.35), int(SIZE[1] * 0.35)
        rimg, rdepth = render_meshes(
            mirror_meshes(_v4_reflectors(street, props, char)),
            (rw, rh), focal=focal * 0.35, center=(-0.38, cy),
            cam_dist=12.5,
            background=Image.new("RGB", (rw, rh), (0, 0, 0)),
            return_depth=True)
        img = apply_planar_reflection(
            img, depth, rimg, rdepth, focal, center=(-0.38, cy),
            cam_dist=12.5, time=t, **V4_WET)
        smap = build_shadow_map(
            char + props, light_dir=(0.55, 1.20, 0.32),
            center=(-0.7, 2.7, -0.5), radius=4.8, resolution=768,
            bias=0.045, bias_slope=0.0, normal_offset=0.0,
            proxy_tris=0)
        img = apply_shadow_map(
            img, depth, smap, focal, center=(-0.38, cy),
            cam_dist=12.5, strength=0.55, pcf_radius=1,
            gap_floor=1.0)
    else:
        img = apply_wet_reflection(
            img, depth,
            reflection_source_meshes(street, char)
            + prop_reflection_meshes(props),
            focal, center=(-0.38, cy), cam_dist=12.5, time=t,
            scale=0.35)
        img = apply_shadow_map(
            img, depth, build_shadow_map(char + props), focal,
            center=(-0.38, cy), cam_dist=12.5)
    img = apply_fog(img, depth)
    return painterly_finish(final_grade(img), grain=3.0,
                            vignette=0.30)


def _label(draw, xy, text, size=26, colour=(235, 240, 248)):
    font = ImageFont.truetype(FONT, size)
    width = draw.textlength(text, font=font)
    draw.rectangle([xy[0], xy[1], xy[0] + width + 14,
                    xy[1] + size + 12], fill=(8, 10, 16))
    draw.text((xy[0] + 7, xy[1] + 5), text, font=font,
              fill=colour)


def main():
    os.makedirs(FINAL, exist_ok=True)
    os.makedirs(PREVIEW, exist_ok=True)
    p, wd = PRESETS["detective"]
    frames = {}
    debug = {}
    for t in (5.8, 2.5):
        street, props, char, focal, cy = _frame_meshes(t, p, wd)
        for version in (4, 5):
            frames[(t, version)] = _render(
                t, street, props, char, focal, cy, version)
            print(f"t={t} v{version} rendered", flush=True)
        if t == 2.5:
            smap = build_shadow_map(char + props)
            debug["smap"] = smap
            refl = reflection_source_meshes(street, char) \
                + prop_reflection_meshes(props)
            prepared = prepare_reflectors(
                refl, (378, 672), focal * 0.35,
                center=(-0.38, cy), cam_dist=12.5)
            debug["refl_counts"] = (
                len(_v4_reflectors(street, props, char)),
                sum(len(m.faces)
                    for m in _v4_reflectors(street, props, char)),
                len(refl), sum(len(m.faces) for m in refl),
                len(prepared),
                sum(len(m.faces) for m in prepared))
            rimg, _ = render_meshes(
                mirror_meshes(prepared), (378, 672),
                focal=focal * 0.35, center=(-0.38, cy),
                cam_dist=12.5,
                background=Image.new("RGB", (378, 672), (0, 0, 0)),
                return_depth=True)
            debug["refl_img"] = rimg
            # interleaved pass timing, min of 5 (see docstring)
            img, depth = render_meshes(
                street + props + char, SIZE, focal=focal,
                center=(-0.38, cy), cam_dist=12.5,
                background=Image.new("RGB", SIZE, (13, 18, 30)),
                return_depth=True)

            def passes(version):
                if version == 4:
                    rw, rh = int(SIZE[0] * 0.35), int(SIZE[1] * 0.35)
                    rimg2, rdepth2 = render_meshes(
                        mirror_meshes(
                            _v4_reflectors(street, props, char)),
                        (rw, rh), focal=focal * 0.35,
                        center=(-0.38, cy), cam_dist=12.5,
                        background=Image.new(
                            "RGB", (rw, rh), (0, 0, 0)),
                        return_depth=True)
                    out = apply_planar_reflection(
                        img, depth, rimg2, rdepth2, focal,
                        center=(-0.38, cy), cam_dist=12.5, time=t,
                        **V4_WET)
                    smap4 = build_shadow_map(
                        char + props, light_dir=(0.55, 1.20, 0.32),
                        center=(-0.7, 2.7, -0.5), radius=4.8,
                        resolution=768, bias=0.045, bias_slope=0.0,
                        normal_offset=0.0, proxy_tris=0)
                    out = apply_shadow_map(
                        out, depth, smap4, focal,
                        center=(-0.38, cy), cam_dist=12.5,
                        strength=0.55, pcf_radius=1, gap_floor=1.0)
                else:
                    out = apply_wet_reflection(
                        img, depth, refl, focal,
                        center=(-0.38, cy), cam_dist=12.5, time=t,
                        scale=0.35)
                    out = apply_shadow_map(
                        out, depth, build_shadow_map(char + props),
                        focal, center=(-0.38, cy), cam_dist=12.5)
                return final_grade(apply_fog(out, depth))

            times = {4: [], 5: []}
            for i in range(5):
                for version in ((4, 5) if i % 2 == 0 else (5, 4)):
                    t0 = time.perf_counter()
                    passes(version)
                    times[version].append(
                        (time.perf_counter() - t0) * 1000)
            debug["times"] = (min(times[4]), min(times[5]))
            print("pass timing ms v4/v5 (v4 flattered, see "
                  "docstring):", debug["times"], flush=True)

    # ---- sheet: 4 frame panels + debug/metrics band
    pw, ph = 432, 768
    band = 400
    sheet = Image.new("RGB", (pw * 4, ph + band), (10, 12, 18))
    draw = ImageDraw.Draw(sheet)
    labels = [(5.8, 4, "V4 PARAMS  t=5.8 poster"),
              (5.8, 5, "V5  t=5.8 poster"),
              (2.5, 4, "V4 PARAMS  t=2.5 wide"),
              (2.5, 5, "V5  t=2.5 wide")]
    for i, (t, version, text) in enumerate(labels):
        panel = frames[(t, version)].resize((pw, ph))
        sheet.paste(panel, (i * pw, 0))
        _label(draw, (i * pw + 8, ph - 48), text, size=24)

    smap = debug["smap"]
    depth_vis = np.clip(smap.depth / max(smap.depth.max(), 1e-6),
                        0, 1)
    smap_img = Image.fromarray(np.stack([
        (depth_vis * 200).astype(np.uint8),
        (depth_vis * 160).astype(np.uint8),
        np.full_like(depth_vis, 90, dtype=np.uint8)],
        axis=2)).resize((band - 40, band - 40))
    sheet.paste(smap_img, (8, ph + 32))
    _label(draw, (8, ph + 4),
           f"SHADOW MAP {smap.resolution}px  {smap.casters} casters",
           size=19)
    # mirrored scene lives below the horizon: crop + brighten
    refl_crop = debug["refl_img"].crop((30, 400, 348, 672))
    refl_arr = np.clip(
        np.asarray(refl_crop).astype(np.float32) * 1.7,
        0, 255).astype(np.uint8)
    refl_panel = Image.fromarray(refl_arr).resize(
        (int((band - 40) * 318 / 272), band - 40))
    sheet.paste(refl_panel, (band + 16, ph + 32))
    _label(draw, (band + 16, ph + 4), "MIRRORED SCENE x1.7",
           size=19)

    c = debug["refl_counts"]
    t4, t5 = debug["times"]
    lines = [
        "SHADOW  light (0.55,1.20,0.32)->(0.42,1.35,0.26) throw -31%",
        "  strength 0.55->0.45, slope bias 0.018+1.6*texel*tan,",
        "  normal offset 1.2 texel, PCSS disk 2.2+0.9*gap texel,",
        "  gap attenuation floor 0.50 scale 1.6, map 768/4.8->640/4.2",
        f"  casters {smap.casters} ({smap.proxy_casters} ellipsoid"
        f" proxy) {smap.triangles} tris",
        "REFLECTION  +buildings/shopfronts/windows/awnings/signs/",
        "  lamps/train body+windows+stripe/track/crates/barrel/cars",
        "  diffuse gain 0.4-0.65, emissive 1.0; wet base 0.50->0.34,",
        "  hero 0.32->0.38, fresnel exp 2.0->2.4, alpha cap 0.92->0.80",
        f"  reflectors v4 {c[0]} meshes/{c[1]} tris -> v5 {c[2]}/"
        f"{c[3]} -> LOD/cull {c[4]}/{c[5]}",
        "SPEED  C post core (shadow apply + planar composite),",
        "  ellipsoid LOD proxies, sub-pixel reflector cull,",
        "  half-res bloom, in-place split-tone, bincount normals",
        f"  passes here: v4-params {t4:.0f}ms vs v5 {t5:.0f}ms "
        "(min of 5,",
        "  v4 side flattered: runs on the v5 C composite)",
    ]
    tx = band + 16 + refl_panel.size[0] + 24
    font = ImageFont.truetype(FONT_R, 20)
    for i, line in enumerate(lines):
        draw.text((tx, ph + 40 + i * 25), line, font=font,
                  fill=(220, 228, 240))
    sheet_path = os.path.join(FINAL, "render-v5-sheet.png")
    sheet.save(sheet_path)
    sheet.resize((390, int(390 * sheet.size[1] / sheet.size[0]))) \
        .save(os.path.join(PREVIEW, "render-v5-sheet-390.png"))

    # ---- before/after poster pair
    pair = Image.new("RGB", (1440, 1328), (10, 12, 18))
    pair.paste(frames[(5.8, 4)].resize((720, 1280)), (0, 48))
    pair.paste(frames[(5.8, 5)].resize((720, 1280)), (720, 48))
    d2 = ImageDraw.Draw(pair)
    _label(d2, (8, 8), "BEFORE  v4 shadow+reflection", size=26)
    _label(d2, (728, 8), "AFTER  v5 shadow+reflection", size=26)
    pair.save(os.path.join(FINAL, "render-v5-before-after.png"))
    print("wrote", sheet_path)


if __name__ == "__main__":
    main()
