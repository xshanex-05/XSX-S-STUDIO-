"""Validate The Clockwork Garden sampled animation (pure python).

Samples every output frame from animation.clockwork_performance,
solves the same two-bone IK the Blender scene applies, and runs
animation.validation.validate_frame_sequence over the result:
frame jumps, velocity discontinuities, planted-foot slide,
ground penetration, IK reach/limits, hand-prop contact (pod
carry + crank grip), camera and exposure continuity.  Also
checks stop-motion hold consistency on the on-twos sampling and
deterministic repeatability out of order.

Usage: python3 scripts/validate_clockwork.py [--json OUT]
Exit 0 = all checks pass, 1 = issues found.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation import clockwork_performance as P
from animation.ik import two_bone_ik
from animation.validation import (
    ValidationConfig, check_repeatability, check_stop_motion_holds,
    validate_frame_sequence)


def _body(p):
    return (p[0], -p[2], -p[1])


def _unbody(p):
    return (p[0], -p[2], -p[1])


def _chain(name, root, target, len_a, len_b, pole):
    r = two_bone_ik(_body(root), _body(target), len_a, len_b,
                    pole=_body(pole), limits=None)
    return {"name": name, "root": root, "mid": _unbody(r.mid),
            "end": _unbody(r.end), "target": target,
            "flexion_deg": r.flexion_deg, "reached": r.reached,
            "limited": r.limited, "limits": (0.0, 165.0)}


def frame_at(i, pose_t=None):
    t = i / P.FPS
    pt = t if pose_t is None else pose_t
    c = P.channels(pt)
    com = P.com_state(pt)
    feet, ik = {}, []
    for side in "LR":
        pos, _pitch, stance = P.foot_target(side, pt)
        feet[side] = {"position": pos, "planted": stance}
        hip = (com["x"] + (P.HIP_DX if side == "R" else -P.HIP_DX),
               c["root_y"], P.HIP_Z + com["z"])
        ik.append(_chain(f"leg_{side.lower()}", hip, pos,
                         P.THIGH, P.SHIN,
                         (pos[0], pos[1] - 0.7, pos[2] + 0.3)))
        shoulder = P._shoulder(side, pt)
        hand = P.hand_target(side, pt)
        sgn = 1 if side == "R" else -1
        ik.append(_chain(f"arm_{side.lower()}", shoulder, hand,
                         P.UPPER_ARM, P.FOREARM,
                         (shoulder[0] + sgn * 0.45,
                          shoulder[1] + 0.55, shoulder[2] - 0.6)))
    # hand-prop contact: crank grip window is the strict one;
    # pod carry is checked through the grip channel + pod distance
    hand_l = P.hand_target("L", pt)
    holding = P.CRANK_GRAB_T <= pt <= P.CRANK_RELEASE_T
    return {
        "frame": i, "time": t,
        "positions": {"root": (com["x"], c["root_y"], P.HIP_Z + com["z"]),
                      "pod": P.pod_state(pt),
                      "hand_l": hand_l,
                      "hand_r": P.hand_target("R", pt)},
        "channels": {"grip": c["grip"], "flow": c["flow"],
                     "bloom": c["bloom"]},
        "feet": feet, "ik": ik,
        "hand": {"position": hand_l,
                 "prop_position": P.crank_handle(pt),
                 "prop_radius": 0.032, "hand_radius": 0.05,
                 "holding": holding},
        "camera": {"location": (c["cam_x"], c["cam_y"], c["cam_z"]),
                   "lens_mm": c["lens"]},
        "exposure": 0.85 + c["sun"] * 0.3,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    n = int(P.DURATION * P.FPS)
    frames = [frame_at(i) for i in range(n)]
    cfg = ValidationConfig(
        max_position_step=0.12, max_acceleration=0.08,
        max_foot_slide=0.001, max_foot_drift=0.01,
        ground=0.0, ground_tol=0.09,
        max_ik_error=0.02, ik_length_tol=0.01,
        segment_lengths={"leg_l": (P.THIGH, P.SHIN),
                         "leg_r": (P.THIGH, P.SHIN),
                         "arm_l": (P.UPPER_ARM, P.FOREARM),
                         "arm_r": (P.UPPER_ARM, P.FOREARM)},
        max_hand_prop_distance=0.09,
        # wrist target sits ON the handle axis by design
        # (fingers wrap it); sphere-proxy overlap = radii sum
        max_prop_penetration=0.085,
        max_camera_step=0.12, max_lens_step_mm=2.0,
        max_exposure_delta=0.02)
    report = validate_frame_sequence(frames, cfg)
    # stop-motion on twos: held pose_t must repeat exactly
    stop_frames = []
    for i in range(n):
        f = frame_at(i, pose_t=math.floor(i / 2) * 2 / P.FPS)
        f["pose_index"] = i // 2
        stop_frames.append(f)
    hold_issues = check_stop_motion_holds(stop_frames, hold=2)
    repeat = check_repeatability(
        lambda i: frame_at(i), [0, 100, 200, 383])
    result = {
        "frames": n, "checks": list(report.checks),
        "issues": [vars(i) for i in report.issues],
        "hold_issues": [vars(i) for i in hold_issues],
        "repeatability_ok": not repeat,
        "ok": report.ok and not hold_issues and not repeat,
    }
    print("VALIDATION", "PASS" if result["ok"] else "FAIL",
          "frames", n, "checks", ",".join(report.checks))
    for issue in report.issues[:20]:
        print(" ISSUE", issue)
    for issue in hold_issues[:10]:
        print(" HOLD", issue)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(result, fh, indent=2, default=str)
        print("JSON", a.json)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
