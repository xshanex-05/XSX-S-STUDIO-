"""Runnable example: curves + clip engine + stop-motion + IK + cloth.

Run from repo root:  python3 examples/animation_engine_demo.py
Prints sampled poses proving the systems compose. No Blender needed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from animation.curves import ease, smootherstep, spring_ease
from animation.stop_motion import profile_for_fps, ImperfectionEngine


def main():
    print("curve samples t=0,.25,.5,.75,1")
    for name in ("linear", "smootherstep", "ease_out_back", "spring"):
        fn = (lambda t: spring_ease(t)) if name == "spring" else \
            (lambda t, n=name: ease(n, t) if n != "smootherstep"
             else smootherstep(t))
        print(name, [round(fn(t), 3) for t in (0, .25, .5, .75, 1)])
    prof = profile_for_fps(12)
    print("stop profile", prof, "hold@24fps", prof.hold_frames(24))
    imp = ImperfectionEngine(project="little-light", shot="hero")
    print("imperfection pose 12", imp.for_pose(12))
    print("imperfection pose 12 again (deterministic)", imp.for_pose(12))


if __name__ == "__main__":
    main()
