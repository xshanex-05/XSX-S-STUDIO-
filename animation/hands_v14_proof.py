"""Hands/body v14 proof: silhouette upgrade + deformation.

Renders (output/final/):
  hands-v14-sheet.png        open/grip/fist/envelope + full body
  hands-v14-deformation.png  grip sweep, walk phases, arm poses
  hands-v14-phone-compare.png v5/v8/v13 demo posters vs v14 body
                              at 390px phone width (character crop)
  hands-v14-metrics.json     hand/envelope/body/deformation metrics
                             with v13 baselines for the headline reads

No demo render, no Part 1 integration, no visual approval claimed.

  python3 -m animation.hands_v14_proof          # all sheets+metrics
  python3 -m animation.hands_v14_proof metrics  # metrics only
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from animation.hands_v11_proof import BG, CW, CH, _rot, cell3d
from animation.hands_v13_proof import _domes, _dorsal
from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, assemble_character, build_body)
from character.head3d import compose
from presets.detective import PRESETS
from rendering.mesh_renderer import painterly_finish, render_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
SKIN = np.array([196, 152, 118.0])
FWD = np.array([0, 0, 1.0])

# v13 baselines (hands-v13-metrics.json "after" + measured
# v13 poster geometry; see character/body3d.py v14 notes)
V13 = {
    "palm_span": [0.183997, 0.064968, 0.276],
    "valley_mid_open": 0.000555,
    "valley_distal_open": 0.001258,
    "fist_relief": 0.003023,
    "envelope_finger_spacing": 0.079,
    "envelope_finger_diameter": 0.043,
    "torso_width": 1.116,
    "coat_hem_y": 2.234,
    "body_width": 1.510,
    "body_height": 6.098,
}


def _r(x):
    return round(float(x), 6)


def _span(meshes):
    v = np.vstack([m.verts for m in meshes])
    return v.max(0) - v.min(0), v.min(0), v.max(0)


def _ring_widths(mesh, seg, axis=0):
    """Per-ring span along `axis` for a _tapered_digit mesh
    (rings of `seg` verts, then 2 cap centres)."""
    n_rings = (len(mesh.verts) - 2) // seg
    return [float(mesh.verts[i * seg:(i + 1) * seg, axis].max()
                  - mesh.verts[i * seg:(i + 1) * seg, axis].min())
            for i in range(n_rings)]


def hand_metrics(grip):
    meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=grip)
    span, lo, hi = _span(meshes)
    fingers = [m for m in meshes if m.name == "finger"]
    thumb = [m for m in meshes if m.name == "thumb"][0]
    palm = [m for m in meshes if m.name == "hand-palm"][0]
    prox = [_ring_widths(f, 16)[1] for f in fingers]
    distal = [_ring_widths(f, 16)[5] for f in fingers]
    tip = [_ring_widths(f, 16)[7] for f in fingers]
    lengths = [float(f.verts[:, 2].max() - f.verts[:, 2].min())
               for f in fingers]
    centres = [float(f.verts[16:32, 0].mean()) for f in fingers]
    gaps = [abs(centres[i] - centres[i + 1])
            - 0.5 * (prox[i] + prox[i + 1]) for i in range(3)]
    out = {
        "verts": int(sum(len(m.verts) for m in meshes)),
        "counts": dict(sorted(Counter(
            m.name for m in meshes).items())),
        "span": [_r(x) for x in span],
        "palm_span": [_r(x) for x in
                      palm.verts.max(0) - palm.verts.min(0)],
        "finger_prox_widths": [_r(x) for x in prox],
        "finger_distal_widths": [_r(x) for x in distal],
        "finger_tip_widths": [_r(x) for x in tip],
        "finger_lengths_z": [_r(x) for x in lengths],
        "prox_width_over_length_mean": _r(np.mean(
            [p / l for p, l in zip(prox, lengths)])),
        "distal_over_prox_mean": _r(np.mean(
            [d / p for d, p in zip(distal, prox)])),
        "interfinger_gap_mean": _r(np.mean(gaps)),
        "thumb_span": [_r(x) for x in
                       thumb.verts.max(0) - thumb.verts.min(0)],
        "thumb_prox_width": _r(_ring_widths(thumb, 16)[1]),
        "dorsal": _dorsal(meshes),
        "finite": bool(all(np.isfinite(m.verts).all()
                           for m in meshes)),
    }
    if grip > 0.9:
        out["domes"] = _domes(meshes)
    return out


def envelope_metrics(tightness=0.85):
    meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                   tightness=tightness)
    fingers = [m for m in meshes if m.name == "grip-finger"]
    thumbs = [m for m in meshes if m.name == "grip-thumb"]
    # right hand (x>0) finger rings: vertical diameter + centre
    right = [f for f in fingers if f.verts[:, 0].mean() > 0]
    right.sort(key=lambda f: -f.verts[:, 1].mean())
    diams, centres = [], []
    for f in right:
        # ring 6 = front segment belly (11 rings, seg 14)
        ring = f.verts[6 * 14:7 * 14]
        diams.append(float(ring[:, 1].max() - ring[:, 1].min()))
        centres.append(float(ring[:, 1].mean()))
    spacing = [abs(centres[i] - centres[i + 1]) for i in range(3)]
    gaps = [spacing[i] - 0.5 * (diams[i] + diams[i + 1])
            for i in range(3)]
    span, lo, hi = _span(meshes)
    return {
        "verts": int(sum(len(m.verts) for m in meshes)),
        "counts": dict(sorted(Counter(
            m.name for m in meshes).items())),
        "span": [_r(x) for x in span],
        "finger_front_diameters": [_r(x) for x in diams],
        "finger_spacing": [_r(x) for x in spacing],
        "finger_gap_mean": _r(np.mean(gaps)),
        "finger_gap_max": _r(max(gaps)),
        "thumb_span": [_r(x) for x in
                       thumbs[0].verts.max(0)
                       - thumbs[0].verts.min(0)],
        "thumb_prox_width": _r(_ring_widths(thumbs[0], 14, axis=1)[1]),
        "finite": bool(all(np.isfinite(m.verts).all()
                           for m in meshes)),
    }


def body_metrics(pose=None):
    p, wd = PRESETS["detective"]
    pose = pose or BodyPose(hold_envelope=0.85)
    meshes = assemble_character(p, wd, compose("neutral"), pose)
    span, lo, hi = _span(meshes)

    def named(name):
        return [m for m in meshes if m.name == name]

    torso = named("torso")[0]
    chest = torso.verts[(torso.verts[:, 1] > 4.3)
                        & (torso.verts[:, 1] < 4.75)]
    waist = torso.verts[(torso.verts[:, 1] > 3.6)
                        & (torso.verts[:, 1] < 3.95)]
    skirt = named("coat-skirt-cloth")[0]
    lapels = named("lapel")
    lapel_v = np.vstack([m.verts for m in lapels])
    buttons = named("coat-button")
    shoes = named("shoe")
    shoe_v = np.vstack([m.verts for m in shoes])
    arms = named("upper-arm") + named("deltoid")
    arm_v = np.vstack([m.verts for m in arms])
    return {
        "verts": int(sum(len(m.verts) for m in meshes)),
        "meshes": len(meshes),
        "span": [_r(x) for x in span],
        "width_over_height": _r(span[0] / span[1]),
        "torso_chest_width": _r(chest[:, 0].max()
                                - chest[:, 0].min()),
        "torso_waist_width": _r(waist[:, 0].max()
                                - waist[:, 0].min()),
        "shoulder_outer_width": _r(arm_v[:, 0].max()
                                   - arm_v[:, 0].min()),
        "coat_hem_y": _r(skirt.verts[:, 1].min()),
        "coat_skirt_width": _r(skirt.verts[:, 0].max()
                               - skirt.verts[:, 0].min()),
        "lapel_span_x": _r(lapel_v[:, 0].max()
                           - lapel_v[:, 0].min()),
        "lapel_front_z": _r(lapel_v[:, 2].max()),
        "coat_buttons": len(buttons),
        "coat_button_width": _r(buttons[0].verts[:, 0].max()
                                - buttons[0].verts[:, 0].min()),
        "shoe_min_y": _r(shoe_v[:, 1].min()),
        "shoe_width_total": _r(shoe_v[:, 0].max()
                               - shoe_v[:, 0].min()),
        "finite": bool(all(np.isfinite(m.verts).all()
                           for m in meshes)),
    }


def deformation_metrics():
    """Grip sweep continuity, walk grounding, arm/crouch poses:
    deformation must stay finite, smooth and grounded."""
    spans = []
    for i in range(11):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=i / 10)
        span, _lo, _hi = _span(meshes)
        spans.append(span)
    steps = [float(np.linalg.norm(spans[i + 1] - spans[i]))
             for i in range(10)]
    p, wd = PRESETS["detective"]
    walk = []
    for phase in np.linspace(0, 2 * math.pi, 9)[:-1]:
        meshes = build_body(p, wd, BodyPose(
            walk_phase=float(phase), walk_amp=1.0))
        shoe_v = np.vstack([m.verts for m in meshes
                            if m.name == "shoe"])
        walk.append({
            "phase": _r(phase),
            "shoe_min_y": _r(shoe_v[:, 1].min()),
            "finite": bool(all(np.isfinite(m.verts).all()
                               for m in meshes)),
        })
    poses = {
        "raise_fist": BodyPose(arm_l_raise=80, arm_r_raise=55,
                               elbow_l=30, elbow_r=95,
                               grip_l=1.0, grip_r=0.15),
        "crouch_twist": BodyPose(crouch=0.7, lean=10, twist=18,
                                 arm_l_raise=35, arm_r_raise=35,
                                 elbow_l=70, elbow_r=70),
        "envelope": BodyPose(hold_envelope=0.85),
        "alt_girl": None,
    }
    pose_out = {}
    for label, pose in poses.items():
        if label == "alt_girl":
            pa, wa = PRESETS["alt-girl"]
            meshes = assemble_character(pa, wa, compose("neutral"),
                                        BodyPose(arm_l_raise=40,
                                                 grip_l=0.8))
        else:
            meshes = assemble_character(p, wd, compose("neutral"),
                                        pose)
        span, lo, hi = _span(meshes)
        pose_out[label] = {
            "span": [_r(x) for x in span],
            "min_y": _r(lo[1]),
            "finite": bool(all(np.isfinite(m.verts).all()
                               for m in meshes)),
        }
    return {
        "grip_sweep_span_steps": [_r(x) for x in steps],
        "grip_sweep_max_step": _r(max(steps)),
        "walk": walk,
        "walk_shoe_min_y_range": [
            _r(min(w["shoe_min_y"] for w in walk)),
            _r(max(w["shoe_min_y"] for w in walk))],
        "poses": pose_out,
    }


def metrics():
    return {
        "v13_baseline": V13,
        "grip_0.05": hand_metrics(0.05),
        "grip_0.55": hand_metrics(0.55),
        "grip_1.0": hand_metrics(1.0),
        "envelope": envelope_metrics(),
        "body_envelope_pose": body_metrics(),
        "body_stand": body_metrics(BodyPose()),
        "deformation": deformation_metrics(),
    }


# ---------------------------------------------------------------- renders
def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(
        f"/usr/share/fonts/truetype/dejavu/{name}", size)


def _sheet(path, title, subtitle, cells, cols=4, cw=CW, ch=CH):
    rows = math.ceil(len(cells) / cols)
    header, label_h = 104, 44
    out = Image.new("RGB", (cols * cw,
                            header + rows * (ch + label_h)),
                    (8, 12, 22))
    d = ImageDraw.Draw(out)
    d.text((28, 22), title, font=_font(34), fill=(240, 230, 210))
    d.text((28, 66), subtitle, font=_font(19, bold=False),
           fill=(150, 170, 200))
    for i, (label, img) in enumerate(cells):
        x = (i % cols) * cw
        y = header + (i // cols) * (ch + label_h)
        out.paste(img.resize((cw, ch)), (x, y))
        d.rectangle([x, y + ch, x + cw, y + ch + label_h],
                    fill=(10, 16, 28))
        d.text((x + 14, y + ch + 11), label, font=_font(19),
               fill=(235, 225, 205))
        d.rectangle([x, y, x + cw - 1, y + ch + label_h - 1],
                    outline=(38, 58, 84), width=2)
    out.save(path)
    print("wrote", path, out.size)
    return out


def _envelope_cell(yaw=0.0, pitch=0.0):
    meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                   tightness=0.85)
    if yaw or pitch:
        meshes = _rot(meshes, yaw=yaw, pitch=pitch)
    img = render_meshes(
        meshes, (CW, CH), focal=CH * 3.2, center=(0, 0),
        cam_dist=3.2, background=Image.new("RGB", (CW, CH), BG),
        mode="painterly")
    return painterly_finish(img, grain=3.5, vignette=0.25)


def _body_cell(pose, preset="detective", cw=CW, ch=CH):
    p, wd = PRESETS[preset]
    meshes = assemble_character(p, wd, compose("neutral"), pose)
    img = render_meshes(
        meshes, (cw, ch), focal=ch * 1.55, center=(0, 3.0),
        cam_dist=11, background=Image.new("RGB", (cw, ch), BG),
        mode="painterly")
    return painterly_finish(img, grain=3.5, vignette=0.25)


def render_all():
    os.makedirs(FINAL, exist_ok=True)
    cells = [
        ("v14 OPEN dorsal", cell3d(0.05)),
        ("v14 OPEN palm side", cell3d(0.05, palm=True)),
        ("v14 MID GRIP dorsal 0.55", cell3d(0.55)),
        ("v14 FIST dorsal grip 1.0", cell3d(1.0)),
        ("v14 FIST front wrap + thumb",
         cell3d(1.0, palm=True, yaw=18, pitch=6)),
        ("v14 FIST side profile", cell3d(1.0, yaw=78, pitch=-6)),
        ("v14 ENVELOPE grip front", _envelope_cell()),
        ("v14 ENVELOPE grip 3/4",
         _envelope_cell(yaw=-26, pitch=8)),
        ("v14 BODY stand", _body_cell(BodyPose())),
        ("v14 BODY envelope", _body_cell(
            BodyPose(hold_envelope=0.85))),
        ("v14 BODY walk", _body_cell(BodyPose(
            walk_phase=1.0, walk_amp=1.0))),
        ("v14 BODY raise + fist", _body_cell(BodyPose(
            arm_l_raise=80, arm_r_raise=55, elbow_l=30,
            elbow_r=95, grip_l=1.0, grip_r=0.15))),
    ]
    _sheet(os.path.join(FINAL, "hands-v14-sheet.png"),
           "XSX STUDIO HANDS/BODY v14",
           "thicker natural digits, tendon ridges cut, envelope "
           "fingers touch, broader tailored body",
           cells, cols=4)

    deform = []
    for grip in (0.0, 0.25, 0.5, 0.75, 1.0):
        deform.append((f"grip {grip:.2f}", cell3d(grip)))
    deform.append(("grip 1.0 clay", cell3d(1.0, clay=True)))
    for phase in (0.0, 1.6, 3.1, 4.7):
        deform.append((f"walk phase {phase}",
                       _body_cell(BodyPose(walk_phase=phase,
                                           walk_amp=1.0))))
    deform.append(("crouch + twist", _body_cell(BodyPose(
        crouch=0.7, lean=10, twist=18, arm_l_raise=35,
        arm_r_raise=35, elbow_l=70, elbow_r=70))))
    deform.append(("alt-girl raise", _body_cell(
        BodyPose(arm_l_raise=40, grip_l=0.8), preset="alt-girl")))
    _sheet(os.path.join(FINAL, "hands-v14-deformation.png"),
           "XSX STUDIO v14 DEFORMATION",
           "grip sweep continuity, walk grounding, arm/crouch/"
           "alt-preset deformation",
           deform, cols=4)

    # phone-size compare: v5/v8/v13 demo posters (character crop)
    # vs the v14 envelope body, all at 390px wide
    phone = []
    for ver in ("v5", "v8", "v13"):
        path = os.path.join(
            FINAL, f"xsx-props-sound-demo-{ver}.png")
        img = Image.open(path).convert("RGB")
        crop = img.crop((300, 250, 980, 1750))
        phone.append((f"{ver} poster phone 390",
                      crop.resize((390, 860))))
    v14 = _body_cell(BodyPose(hold_envelope=0.85), cw=680, ch=1500)
    phone.append(("v14 body phone 390", v14.resize((390, 860))))
    _sheet(os.path.join(FINAL, "hands-v14-phone-compare.png"),
           "XSX STUDIO PHONE COMPARE 390px",
           "v5 / v8 / v13 demo posters vs v14 body (envelope "
           "pose, plain background)",
           phone, cols=4, cw=390, ch=860)

    out = os.path.join(FINAL, "hands-v14-metrics.json")
    with open(out, "w") as fh:
        json.dump(metrics(), fh, indent=1, sort_keys=True)
    print("wrote", out)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "metrics":
        print(json.dumps(metrics(), indent=1, sort_keys=True))
    elif cmd == "all":
        render_all()
    else:
        raise SystemExit(f"unknown command {cmd}")
