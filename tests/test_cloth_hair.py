"""Cloth material profiles + hair strand groups.

Run:  python3 -m unittest tests.test_cloth_hair -v
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from physics.cloth_profiles import (
    PROFILES, ClothMaterial, ClothSim, get_profile, profile_names)
from physics.collision import CircleCollider, FloorCollider
from physics.hair_system import (
    HairGroupSpec, HairSystem, detective_hair)
from physics.wind import WindField


def _chain(profile="scarf", wind=None, n=9, **kw):
    pts = [(0.12 * i, 0.0) for i in range(n)]
    return ClothSim.chain(pts, profile=profile, wind=wind, **kw)


class TestClothProfiles(unittest.TestCase):
    def test_all_materials_present_and_distinct(self):
        self.assertEqual(
            set(profile_names()),
            {"scarf", "coat", "dress", "cape", "ribbon", "flag",
             "felt"})
        # the art direction in numbers: ribbon flies, felt does not;
        # coat is the heavy one, ribbon the light one
        self.assertGreater(PROFILES["ribbon"].wind_response,
                           PROFILES["felt"].wind_response)
        self.assertGreater(PROFILES["coat"].mass,
                           PROFILES["ribbon"].mass)
        self.assertLess(PROFILES["felt"].damping,
                        PROFILES["scarf"].damping)
        for mat in PROFILES.values():
            self.assertGreaterEqual(mat.bend_straightness, 0.95)

    def test_get_profile_and_validation(self):
        self.assertIs(get_profile("cape"), PROFILES["cape"])
        mat = get_profile("cape").with_overrides(mass=2.0)
        self.assertEqual(mat.mass, 2.0)
        self.assertNotEqual(PROFILES["cape"].mass, 2.0)
        with self.assertRaises(KeyError):
            get_profile("velvet")
        with self.assertRaises(ValueError):
            ClothMaterial("bad", damping=1.5)
        with self.assertRaises(ValueError):
            ClothMaterial("bad", substeps=0)


class TestClothSim(unittest.TestCase):
    def test_gravity_pulls_free_end_down_pin_holds(self):
        sim = _chain()
        sim.simulate(1.0)
        state = sim.state()
        self.assertEqual(state[0], (0.0, 0.0))
        self.assertGreater(state[-1][1], 0.3)

    def test_fixed_timestep_frame_rate_independent(self):
        a, b = _chain(wind=WindField.from_left(2.0)), \
            _chain(wind=WindField.from_left(2.0))
        for _ in range(60):
            a.step(1.0 / 60.0)
        for _ in range(30):
            b.step(1.0 / 30.0)
        self.assertAlmostEqual(a.time, b.time, places=9)
        for pa, pb in zip(a.state(), b.state()):
            self.assertAlmostEqual(pa[0], pb[0], places=9)
            self.assertAlmostEqual(pa[1], pb[1], places=9)
        # sub-fixed-step time is carried, not dropped or run early
        c = _chain()
        self.assertEqual(c.step(1.0 / 120.0), 0)
        self.assertEqual(c.step(1.0 / 120.0), 1)

    def test_wind_moves_ribbon_more_than_felt(self):
        def tip_x(profile):
            sim = _chain(profile=profile, wind=(3.0, 0.0))
            sim.simulate(1.5)
            return sim.state()[-1][0]
        self.assertGreater(tip_x("ribbon"), tip_x("felt") + 0.15)

    def test_distance_constraints_hold_length(self):
        sim = _chain(profile="flag", wind=WindField.from_left(3.0))
        sim.simulate(2.0)
        state = sim.state()
        for (ax, ay), (bx, by) in zip(state, state[1:]):
            self.assertAlmostEqual(math.hypot(bx - ax, by - ay), 0.12,
                                   delta=0.02)

    def test_grid_flag_pinned_edge_and_shear(self):
        rows = [[(0.15 * c, 0.15 * r) for c in range(6)]
                for r in range(4)]
        sim = ClothSim.grid(rows, profile="flag",
                            pinned_points={(r, 0) for r in range(4)},
                            wind=(2.5, 0.0))
        sim.simulate(1.0)
        state = sim.state()
        for r in range(4):                    # hoist edge never moves
            self.assertEqual(state[r * 6], (0.0, 0.15 * r))
        self.assertGreater(state[-1][0], 0.5)  # fly end streams out
        with self.assertRaises(ValueError):
            ClothSim.grid([[(0, 0)], [(0, 0), (1, 0)]])

    def test_anchors_move_and_cloth_trails(self):
        sim = _chain()
        sim.simulate(0.8)                     # settle hanging
        before = sim.state()[-1]
        sim.move_anchor(0, 0.6, 0.0)
        sim.step_fixed()
        state = sim.state()
        self.assertEqual(state[0], (0.6, 0.0))
        self.assertLess(state[-1][0], before[0] + 0.6)   # tip lags
        with self.assertRaises(ValueError):
            sim.move_anchor(3, 0.0, 0.0)      # not pinned
        # anchor_fn form, as a walk cycle would drive it
        sim2 = _chain()
        sim2.simulate(0.5,
                      anchor_fn=lambda t: {0: (0.3 * t, 0.0)})
        self.assertAlmostEqual(sim2.state()[0][0], 0.3 * 29 / 60,
                               delta=0.02)

    def test_body_and_floor_collision(self):
        sim = _chain(n=7)
        head = CircleCollider(0.36, 0.55, 0.3)
        sim.simulate(1.5, colliders=[head, FloorCollider(1.1)])
        for x, y in sim.state()[1:]:
            self.assertGreaterEqual(
                math.hypot(x - 0.36, y - 0.55), 0.3 - 1e-6)
            self.assertLessEqual(y, 1.1 + 1e-6)

    def test_self_collision_separates_folded_points(self):
        # a chain folded back on itself: tip starts on top of point 2
        pts = [(0.0, 0.0), (0.1, 0.0), (0.2, 0.0), (0.2, 0.1),
               (0.2, 0.02)]
        sim = ClothSim.chain(pts, profile="felt")
        sim.step_fixed()
        state = sim.state()
        d = math.hypot(state[4][0] - state[2][0],
                       state[4][1] - state[2][1])
        self.assertGreater(d, 0.03)

    def test_damping_settles_to_rest(self):
        sim = _chain(profile="coat")
        sim.simulate(4.0)
        self.assertLess(sim.kinetic_energy(), 1e-4)


class TestClothBake(unittest.TestCase):
    def test_bake_deterministic_random_access_and_cache(self):
        def make():
            return _chain(wind=WindField.from_left(2.2, seed=9))
        bake_a = make().bake(1.0, fps=24)
        bake_b = make().bake(1.0, fps=24)
        self.assertEqual(len(bake_a), 25)
        self.assertEqual(bake_a.frames, bake_b.frames)
        # random access: any order, same frames, clamped ends
        self.assertEqual(bake_a.frame_at(0.5), bake_a.frames[12])
        self.assertEqual(bake_a.frame_at(99), bake_a.frames[-1])
        self.assertEqual(bake_a.frame_at(-1), bake_a.frames[0])
        mid = bake_a.sample(0.5 + 0.5 / 24)
        for (mx, my), (ax, ay), (bx, by) in zip(
                mid, bake_a.frames[12], bake_a.frames[13]):
            self.assertAlmostEqual(mx, (ax + bx) / 2, places=9)
            self.assertAlmostEqual(my, (ay + by) / 2, places=9)
        # cache: same inputs, same object; sim left at rest
        sim = make()
        first = sim.bake(0.5, fps=24)
        self.assertIs(first, sim.bake(0.5, fps=24))
        self.assertEqual(sim.time, 0.0)
        self.assertEqual(sim.state(), first.frames[0])


def _hair(mode="smooth", wind=None, **kw):
    groups = [HairGroupSpec(
        "fall", roots=tuple((-0.2 + 0.1 * i, 0.0) for i in range(5)),
        length=0.9, segments=7, clump=0.5)]
    return HairSystem(groups, wind=wind, mode=mode, **kw)


class TestHair(unittest.TestCase):
    def test_roots_pinned_strands_hang_and_keep_length(self):
        hair = _hair()
        hair.simulate(1.5)
        strands = hair.pose()["fall"]
        self.assertEqual(len(strands), 5)
        for strand, root_x in zip(strands,
                                  (-0.2, -0.1, 0.0, 0.1, 0.2)):
            self.assertAlmostEqual(strand[0][0], root_x, places=9)
            self.assertAlmostEqual(strand[0][1], 0.0, places=9)
            self.assertGreater(strand[-1][1], 0.55)   # tip hangs
            total = sum(math.hypot(bx - ax, by - ay)
                        for (ax, ay), (bx, by)
                        in zip(strand, strand[1:]))
            self.assertAlmostEqual(total, 0.9, delta=0.12)

    def test_wind_and_head_motion_sway_tips(self):
        calm, windy = _hair(sway=0.0), _hair(wind=(2.5, 0.0), sway=0.0)
        calm.simulate(1.5)
        windy.simulate(1.5)
        tip = lambda h: h.pose()["fall"][2][-1][0]
        self.assertGreater(tip(windy), tip(calm) + 0.1)
        # head shift: roots move exactly, tips trail behind
        hair = _hair(sway=0.0)
        hair.simulate(1.0)
        hair.move_roots(0.5, 0.0)
        hair.step(1.0 / 60.0)
        strand = hair.pose()["fall"][2]
        self.assertAlmostEqual(strand[0][0], 0.5, places=9)
        self.assertLess(strand[-1][0], 0.45)

    def test_clump_pulls_strands_together(self):
        def spread(clump):
            groups = [HairGroupSpec(
                "g", roots=tuple((-0.3 + 0.15 * i, 0.0)
                                 for i in range(5)),
                length=0.9, segments=7, spread=0.25, clump=clump)]
            hair = HairSystem(groups, wind=(1.8, 0.0), sway=0.0)
            hair.simulate(1.2)
            tips = [s[-1][0] for s in hair.pose()["g"]]
            return max(tips) - min(tips)
        self.assertLess(spread(0.9), spread(0.0))

    def test_head_collision_keeps_hair_outside_skull(self):
        hair = detective_hair(sway=0.0)
        skull = CircleCollider(0.0, 0.85, 0.62)
        hair.simulate(1.5, colliders=[skull])
        for strands in hair.pose().values():
            for strand in strands:
                for x, y in strand[1:]:
                    self.assertGreaterEqual(
                        math.hypot(x, y - 0.85), 0.62 - 1e-6)

    def test_held_mode_steps_pose_smooth_does_not(self):
        held = _hair(mode="held", hold_fps=12.0, wind=(2.0, 0.0))
        poses = []
        for _ in range(10):                   # 10 steps at 60fps
            held.step(1.0 / 60.0)
            poses.append(held.pose())
        # on twos: pose repeats between hold boundaries, then jumps
        self.assertEqual(poses[0], poses[3])
        self.assertNotEqual(poses[3], poses[9])
        self.assertEqual(held.quantized_time(0.31), 0.25)
        smooth = _hair(mode="smooth", wind=(2.0, 0.0))
        smooth.step(1.0 / 60.0)
        first = smooth.pose()
        smooth.step(1.0 / 60.0)
        self.assertNotEqual(first, smooth.pose())
        self.assertEqual(smooth.quantized_time(0.31), 0.31)
        with self.assertRaises(ValueError):
            _hair(mode="steppy")

    def test_bake_deterministic_and_held_frames_repeat(self):
        bake_a = _hair(wind=(1.5, 0.0)).bake(1.0, fps=24)
        bake_b = _hair(wind=(1.5, 0.0)).bake(1.0, fps=24)
        self.assertEqual(bake_a.frames, bake_b.frames)
        self.assertEqual(bake_a.frame_at(0.5), bake_a.frames[12])
        held = _hair(mode="held", hold_fps=12.0,
                     wind=(1.5, 0.0)).bake(0.5, fps=24)
        self.assertEqual(held.mode, "held")
        repeats = sum(1 for a, b in zip(held.frames, held.frames[1:])
                      if a == b)
        self.assertGreaterEqual(repeats, 4)   # half the frames held

    def test_detective_hair_groups(self):
        hair = detective_hair()
        self.assertEqual(set(hair.pose()),
                         {"fringe", "left-fall", "right-fall"})
        hair.simulate(0.5)
        self.assertTrue(all(math.isfinite(x) and math.isfinite(y)
                            for strands in hair.pose().values()
                            for strand in strands for x, y in strand))


if __name__ == "__main__":
    unittest.main()
