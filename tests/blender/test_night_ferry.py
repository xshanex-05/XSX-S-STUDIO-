"""Real Blender headless integration test: The Night Ferry.

Run: blender -b --factory-startup --python \
    tests/blender/test_night_ferry.py
Prints FERRY_BLENDER_PASS with check count, or raises.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import bpy  # noqa: E402
from blender import night_ferry as NF  # noqa: E402
from animation import ferry_performance as P  # noqa: E402

checks = []


def check(name, cond):
    checks.append(name)
    if not cond:
        raise AssertionError(f"FAILED: {name}")


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


S = NF.build_scene("stop")
check("director report ok", S["director_report"].get("ok"))
check("objects built", len(bpy.data.objects) > 150)

# hand locked to pole grip exactly
for t in (1.0, 3.0, 5.5, 7.0):
    rep = NF.apply_frame(S, t)
    hand = tuple(S["f_hand_near"].location)
    check(f"grip lock t={t}", dist(hand, rep["grip"]) < 1e-6)

# star follows performance world path; release no pop in scene
NF.apply_frame(S, 8.0)
before = tuple(S["star"].location)
NF.apply_frame(S, 8.5)
after = tuple(S["star"].location)
check("star moved after release", dist(before, after) > 0.02)
check("star matches performance",
      dist(after, P.star_pos(P.pose_time(8.5, 2))) < 1e-6)

# determinism: out-of-order scrub returns identical transforms
NF.apply_frame(S, 10.5)
star_a = tuple(S["star"].location)
boat_a = tuple(S["boat"].location)
cam_a = tuple(S["cam"].location)
NF.apply_frame(S, 2.0)
NF.apply_frame(S, 10.5)
check("scrub deterministic star",
      dist(star_a, tuple(S["star"].location)) < 1e-9)
check("scrub deterministic boat",
      dist(boat_a, tuple(S["boat"].location)) < 1e-9)
check("scrub deterministic camera",
      dist(cam_a, tuple(S["cam"].location)) < 1e-9)

# cuts: camera jumps at 4.0 and 8.0 (new shot), smooth inside
NF.apply_frame(S, 3.9)
c1 = tuple(S["cam"].location)
NF.apply_frame(S, 4.1)
check("cut 1 reframes", dist(c1, tuple(S["cam"].location)) > 0.5)
NF.apply_frame(S, 7.9)
c2 = tuple(S["cam"].location)
NF.apply_frame(S, 8.1)
check("cut 2 reframes", dist(c2, tuple(S["cam"].location)) > 0.5)

# stop holds: consecutive held frames identical pose
NF.apply_frame(S, 5.0)
h1 = tuple(S["star"].location)
NF.apply_frame(S, 5.0 + 1 / 24)
check("stop hold identical",
      dist(h1, tuple(S["star"].location)) < 1e-9)

# boat crosses left to right; lantern swings; blink squashes eye
NF.apply_frame(S, 0.5)
x0 = S["boat"].location.x
NF.apply_frame(S, 11.5)
check("boat crossed", S["boat"].location.x > x0 + 2.0)
NF.apply_frame(S, 1.2)
check("blink squashes eye",
      S["f_eyes"][0].scale.z < 0.030)

print(f"FERRY_BLENDER_PASS {len(checks)} checks")
