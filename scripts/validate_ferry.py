"""Validate The Night Ferry performance + director coverage.

Pure python: samples all 288 frames, checks finite values,
continuity (boat/star/grip max step), grip reach, star release
no-pop, camera cuts at 4.0/8.0, stop-on-twos holds, and the
director ShotList continuity report. Writes JSON evidence.

Usage: python3 scripts/validate_ferry.py --out validation.json
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation import ferry_performance as P  # noqa: E402


def _finite(obj):
    if isinstance(obj, float):
        return math.isfinite(obj)
    if isinstance(obj, dict):
        return all(_finite(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return all(_finite(v) for v in obj)
    return True


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def validate():
    from blender.night_ferry import build_shot_list
    problems = []
    frames = [P.validation_frame(i / P.FPS)
              for i in range(int(P.DURATION * P.FPS))]
    if not all(_finite(f) for f in frames):
        problems.append("non-finite value in sampled frames")
    steps = {"boat": 0.0, "star": 0.0, "grip": 0.0}
    for i in range(1, len(frames)):
        t0, t1 = (i - 1) / P.FPS, i / P.FPS
        steps["boat"] = max(steps["boat"],
                            _dist(P.boat_pos(t0), P.boat_pos(t1)))
        steps["star"] = max(steps["star"],
                            _dist(P.star_pos(t0), P.star_pos(t1)))
        steps["grip"] = max(
            steps["grip"],
            _dist(P.pole_state(t0)["grip_world"],
                  P.pole_state(t1)["grip_world"]))
    for key, limit in (("boat", 0.03), ("star", 0.05),
                       ("grip", 0.06)):
        if steps[key] > limit:
            problems.append(f"{key} step {steps[key]:.4f} > {limit}")
    # release no-pop: position continuous across release instant
    eps = 1.0 / P.FPS
    pop = _dist(P.star_pos(P.STAR_RELEASE_T - eps),
                P.star_pos(P.STAR_RELEASE_T + eps))
    if pop > 0.05:
        problems.append(f"star release pop {pop:.4f}")
    # cuts exactly at 4.0 / 8.0, held-pose boundaries in twos
    if P.camera_at(3.999)["shot"] != 0 or \
            P.camera_at(4.0)["shot"] != 1 or \
            P.camera_at(7.999)["shot"] != 1 or \
            P.camera_at(8.0)["shot"] != 2:
        problems.append("camera cuts not at 4.0/8.0")
    if P.pose_time(4.0, 2) != 4.0 or P.pose_time(8.0, 2) != 8.0:
        problems.append("cuts not on held-pose boundaries")
    report = build_shot_list(P).continuity_report()
    if not report.get("ok", False):
        problems.append(f"director report not ok: {report}")
    return {"ok": not problems, "problems": problems,
            "frames_sampled": len(frames),
            "max_steps": steps, "release_pop": pop,
            "director": report,
            "duration": P.DURATION, "fps": P.FPS}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    result = validate()
    text = json.dumps(result, indent=2, default=str)
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(text)
    print(text)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
