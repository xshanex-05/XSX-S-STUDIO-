"""H1 regression: bob applied exactly once.

Run:  python3 -m unittest discover -s tests -v
Tolerance: 1e-6 world units (float64 vertex means; cloth is
excluded from the strict table because verlet replay is
nonlinear, but its pin ring is checked via belt/scarf-wrap).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from character.body3d import BodyPose, assemble_character, build_body
from character.head3d import compose
from presets.detective import PRESETS

P, WD = PRESETS["detective"]
TOL = 1e-6
PARTS = ("torso", "belt", "neck", "scarf-wrap", "deltoid")
# thigh excluded from strict table: hip rises by bob, ankle is
# planted, IK mean therefore moves by a fraction of bob (correct)


def _means(bob, **kw):
    pose = BodyPose(bob=bob, **kw)
    out = {}
    for m in build_body(P, WD, pose):
        out.setdefault(m.name, []).append(m.verts[:, 1].mean())
    full = assemble_character(P, WD, compose(), pose)
    out["head"] = [[m.verts[:, 1].mean() for m in full
                    if m.name == "head"][0]]
    return {k: sum(v) / len(v) for k, v in out.items()
            if k in PARTS + ("head",)}


class TestBobAppliedOnce(unittest.TestCase):
    def test_displacement_equals_bob(self):
        base = _means(0.0)
        for bob in (0.05, 0.10, -0.04):
            got = _means(bob)
            for part in PARTS + ("head",):
                self.assertAlmostEqual(
                    got[part] - base[part], bob, delta=TOL,
                    msg=f"{part} displaced {got[part]-base[part]} "
                        f"for bob={bob} (double-bob would be "
                        f"{2*bob})")

    def test_thigh_partial_planted_ankle(self):
        base = _means(0.0)
        # _means filters PARTS; recompute thigh directly
        from character.body3d import BodyPose, build_body
        def thigh(bob):
            ms = [m for m in build_body(P, WD, BodyPose(bob=bob))
                  if m.name == "thigh"]
            return sum(m.verts[:, 1].mean() for m in ms) / len(ms)
        d = thigh(0.10) - thigh(0.0)
        self.assertGreater(d, 0.0)
        self.assertLess(d, 0.10)   # ankle planted: not full bob

    def test_walk_bob_component_also_once(self):
        # walk_amp adds its own bob term inside build_body and
        # assemble_character; torso and head must move together
        a = _means(0.0, walk_amp=1.0, walk_phase=0.7)
        b = _means(0.0, walk_amp=0.0, walk_phase=0.7)
        self.assertAlmostEqual(a["torso"] - b["torso"],
                               a["head"] - b["head"], delta=1e-6)

    def test_crouch_once(self):
        a = _means(0.0, crouch=0.5)
        b = _means(0.0)
        for part in ("torso", "head"):
            self.assertAlmostEqual(a[part] - b[part], -0.17,
                                   delta=TOL)


if __name__ == "__main__":
    unittest.main()
