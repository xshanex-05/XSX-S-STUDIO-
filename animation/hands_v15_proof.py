"""Hands/body v15 proof: fist domes, envelope sausages,
pointy shoulders, orange hands.

Renders (output/final/):
  hands-v15-sheet.png         open/mid/fist/envelope + body
  hands-v15-phone-compare.png v14 body vs v15 body at 390px
  hands-v15-metrics.json      v15 metrics with v14 baselines

No demo render, no Part 1 integration, no visual approval claimed.

  python3 -m animation.hands_v15_proof          # sheets+metrics
  python3 -m animation.hands_v15_proof metrics  # metrics only
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
from PIL import Image

from animation.hands_v11_proof import cell3d
from animation.hands_v14_proof import (_body_cell, _envelope_cell,
                                       _r, _ring_widths, _sheet,
                                       body_metrics,
                                       deformation_metrics,
                                       envelope_metrics,
                                       hand_metrics)
from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand_skin, assemble_character)
from character.head3d import compose
from presets.detective import PRESETS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
SKIN = np.array([196, 152, 118.0])

# v14 baselines (hands-v14-metrics.json + measured geometry)
V14 = {
    "fist_relief_mean": 0.002379,
    "fist_crest_bulge": 0.001922,
    "envelope_finger_front_diameters":
        [0.046371, 0.048334, 0.046585, 0.039649],
    "envelope_finger_gap_mean": 0.016024,
    "envelope_thumb_prox_width": 0.059046,
    "skin_raw": [196, 152, 118],
    "skin_raw_r_minus_b": 78.0,
    "shoulder_outer_width": 1.654761,
}


def shoulder_metrics():
    """Shoulder-point silhouette: widest |x| in the top band
    (y > 4.85) among sleeve/deltoid/cap/trapezius, and the
    highest sleeve vertex -- the v14 spike lived there."""
    p, wd = PRESETS["detective"]
    out = {}
    for label, pose in (("stand", BodyPose()),
                        ("envelope", BodyPose(hold_envelope=0.85)),
                        ("raise", BodyPose(arm_l_raise=80,
                                           arm_r_raise=55,
                                           elbow_l=30, elbow_r=95,
                                           grip_l=1.0,
                                           grip_r=0.15))):
        meshes = assemble_character(p, wd, compose("neutral"),
                                    pose)
        top = [m for m in meshes if m.name in
               ("upper-arm", "deltoid", "shoulder-cap",
                "trapezius")]
        v = np.vstack([m.verts for m in top])
        band = v[v[:, 1] > 4.85]
        sleeve = np.vstack([m.verts for m in meshes
                            if m.name == "upper-arm"])
        out[label] = {
            "top_band_max_abs_x": _r(np.abs(band[:, 0]).max()),
            "sleeve_max_y": _r(sleeve[:, 1].max()),
            "finite": bool(np.isfinite(v).all()),
        }
    return out


def skin_metrics():
    """Albedo warmth: raw preset skin vs face formula
    (head3d _skin_colors) vs v15 hand skin."""
    face = (SKIN * 0.90 + SKIN.mean() * 0.10) * 1.01
    hand = _hand_skin(SKIN)

    def stats(c):
        return {
            "rgb": [_r(x) for x in c],
            "r_minus_b": _r(c[0] - c[2]),
            "saturation": _r((c.max() - c.min()) / c.max()),
        }

    return {"raw": stats(SKIN), "face": stats(face),
            "hand_v15": stats(hand)}


def envelope_taper():
    """Base vs fingertip ring diameter per grip finger:
    sausages measure ~1.0, tapered fingers well under."""
    meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                   tightness=0.85)
    fingers = [m for m in meshes if m.name == "grip-finger"
               and m.verts[:, 0].mean() > 0]
    fingers.sort(key=lambda f: -f.verts[:, 1].mean())
    ratios = []
    for f in fingers:
        # 11 rings: 1 = base belly, 9 = fingertip ring
        widths = _ring_widths(f, 14, axis=1)
        ratios.append(_r(widths[9] / widths[1]))
    thumbs = [m for m in meshes if m.name == "grip-thumb"]
    tw = _ring_widths(thumbs[0], 14, axis=1)
    # 9 rings: 1 = base belly, 7 = fingertip ring
    return {"finger_tip_over_base": ratios,
            "thumb_tip_over_base": _r(tw[7] / tw[1])}


def metrics():
    return {
        "v14_baseline": V14,
        "grip_0.05": hand_metrics(0.05),
        "grip_0.55": hand_metrics(0.55),
        "grip_1.0": hand_metrics(1.0),
        "envelope": envelope_metrics(),
        "envelope_taper": envelope_taper(),
        "skin": skin_metrics(),
        "shoulder": shoulder_metrics(),
        "body_envelope_pose": body_metrics(),
        "body_stand": body_metrics(BodyPose()),
        "deformation": deformation_metrics(),
    }


def render_all():
    os.makedirs(FINAL, exist_ok=True)
    cells = [
        ("v15 OPEN dorsal", cell3d(0.05)),
        ("v15 MID GRIP dorsal 0.55", cell3d(0.55)),
        ("v15 FIST dorsal grip 1.0", cell3d(1.0)),
        ("v15 FIST clay (dome check)", cell3d(1.0, clay=True)),
        ("v15 FIST front wrap + thumb",
         cell3d(1.0, palm=True, yaw=18, pitch=6)),
        ("v15 FIST side profile", cell3d(1.0, yaw=78, pitch=-6)),
        ("v15 ENVELOPE grip front", _envelope_cell()),
        ("v15 ENVELOPE grip 3/4",
         _envelope_cell(yaw=-26, pitch=8)),
        ("v15 BODY stand (shoulders)", _body_cell(BodyPose())),
        ("v15 BODY envelope", _body_cell(
            BodyPose(hold_envelope=0.85))),
        ("v15 BODY walk", _body_cell(BodyPose(
            walk_phase=1.0, walk_amp=1.0))),
        ("v15 BODY raise + fist", _body_cell(BodyPose(
            arm_l_raise=80, arm_r_raise=55, elbow_l=30,
            elbow_r=95, grip_l=1.0, grip_r=0.15))),
    ]
    _sheet(os.path.join(FINAL, "hands-v15-sheet.png"),
           "XSX STUDIO HANDS/BODY v15",
           "flat fist back, tapered envelope digits, rounded "
           "shoulders, cooled hand skin",
           cells, cols=4)

    # phone-size compare: v14 phone cell vs v15 renders, 390px
    prev = Image.open(os.path.join(
        FINAL, "hands-v14-phone-compare.png")).convert("RGB")
    # last cell of the v14 sheet (4 cols x 390, header 104)
    v14_cell = prev.crop((3 * 390, 104, 4 * 390, 104 + 860))
    phone = [
        ("v14 body phone 390", v14_cell),
        ("v15 body envelope phone 390",
         _body_cell(BodyPose(hold_envelope=0.85),
                    cw=680, ch=1500).resize((390, 860))),
        ("v15 body stand phone 390",
         _body_cell(BodyPose(), cw=680,
                    ch=1500).resize((390, 860))),
        ("v15 fist+envelope phone 390",
         _envelope_cell().resize((390, 860))),
    ]
    _sheet(os.path.join(FINAL, "hands-v15-phone-compare.png"),
           "XSX STUDIO PHONE COMPARE 390px",
           "v14 body vs v15 body (envelope/stand) + envelope "
           "grip closeup at phone width",
           phone, cols=4, cw=390, ch=860)

    out = os.path.join(FINAL, "hands-v15-metrics.json")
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
