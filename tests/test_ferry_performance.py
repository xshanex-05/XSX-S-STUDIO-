import math
import unittest

from animation import ferry_performance as P

FRAMES = [i / P.FPS for i in range(int(P.DURATION * P.FPS) + 1)]


def max_step(fn):
    return max(math.dist(fn(a), fn(b))
               for a, b in zip(FRAMES, FRAMES[1:]))


def assert_all_finite(case, value, path="frame"):
    if isinstance(value, dict):
        for key, item in value.items():
            assert_all_finite(case, item, f"{path}.{key}")
    elif isinstance(value, (tuple, list)):
        for i, item in enumerate(value):
            assert_all_finite(case, item, f"{path}[{i}]")
    elif isinstance(value, (int, float)):
        case.assertTrue(math.isfinite(value), path)


class FerryPerformanceTests(unittest.TestCase):
    def test_duration_fps_and_shot_table(self):
        self.assertEqual(P.DURATION, 12.0)
        self.assertEqual(P.FPS, 24)
        self.assertEqual(len(P.SHOTS), 3)
        self.assertEqual(P.SHOTS[0][1:], (0.0, 4.0))
        self.assertEqual(P.SHOTS[1][1:], (4.0, 8.0))
        self.assertEqual(P.SHOTS[2][1:], (8.0, 12.0))
        # release is the ~8 s beat, just after cut 2
        self.assertGreater(P.STAR_RELEASE_T, P.CUT_2_T)
        self.assertLess(P.STAR_RELEASE_T, P.CUT_2_T + 0.5)

    def test_channels_and_events_present(self):
        for t in (0, 4.0, 8.15, 12.0):
            c = P.channels(t)
            for key in ("boat_x", "pole_amt", "star_raise",
                        "passenger_grip", "hero_hold",
                        "star_glow_base", "lantern_glow"):
                self.assertIn(key, c)
        events = P.ENGINE.events_between(0, P.DURATION)
        self.assertEqual([(round(e[0], 2), e[2].name) for e in events],
                         [(P.STAR_RELEASE_T, "prop_release")])

    def test_boat_crosses_monotonically(self):
        self.assertAlmostEqual(P.boat_pos(0)[0], -1.6)
        self.assertAlmostEqual(P.boat_pos(P.DURATION)[0], 1.6)
        xs = [P.boat_pos(t)[0] for t in FRAMES]
        for a, b in zip(xs, xs[1:]):
            self.assertLessEqual(a, b + 1e-9)
        self.assertEqual(P.WATER_Z, 0.0)
        self.assertAlmostEqual(P.DECK_Z, 0.35)

    def test_boat_continuity_and_rock_bounds(self):
        self.assertLess(max_step(P.boat_pos), 0.03)
        for t in FRAMES:
            self.assertLessEqual(abs(P.boat_rock(t)), 3.5)
            self.assertLessEqual(abs(P.boat_pitch(t)), 2.0)
            self.assertLessEqual(abs(P.boat_pos(t)[2]), 0.06)

    def test_pole_grip_continuity_and_on_pole_line(self):
        self.assertLess(max_step(P.pole_grip), 0.05)
        for t in FRAMES:
            grip = P.pole_grip(t)
            # grip lies on the pole line through the water pivot
            rel = tuple(grip[i] - P.POLE_PIVOT_LOCAL[i]
                        for i in range(3))
            slide = math.dist(grip, P.POLE_PIVOT_LOCAL)
            d = P.pole_dir(t)
            for i in range(3):
                self.assertAlmostEqual(rel[i], d[i] * slide,
                                       places=9)
            # and it slides along the pole during the stroke
            self.assertGreaterEqual(
                slide, P.GRIP_SLIDE_CENTER - P.GRIP_SLIDE_AMP - 1e-9)
            self.assertLessEqual(
                slide, P.GRIP_SLIDE_CENTER + P.GRIP_SLIDE_AMP + 1e-9)

    def test_pole_grip_slides_and_within_arm_reach(self):
        slides = [math.dist(P.pole_grip(t), P.POLE_PIVOT_LOCAL)
                  for t in FRAMES if t < 8.0]
        self.assertGreater(max(slides) - min(slides), 0.2)
        for t in FRAMES:
            reach = math.dist(P.SHOULDER_LOCAL, P.pole_grip(t))
            self.assertLessEqual(reach, P.ARM_REACH)
            self.assertGreater(reach, 0.30)   # elbow never folds flat

    def test_pole_stroke_matches_across_cut_1(self):
        eps = 1.0 / P.FPS
        # mid-stroke at the cut: angle near rest, moving fastest
        self.assertAlmostEqual(P.pole_angle(P.CUT_1_T),
                               P.POLE_REST_ANGLE_DEG, delta=0.5)
        step = abs(P.pole_angle(P.CUT_1_T + eps)
                   - P.pole_angle(P.CUT_1_T - eps))
        self.assertLess(step, 2.5)            # no phase reset jump
        self.assertLess(
            math.dist(P.pole_grip(P.CUT_1_T - eps),
                      P.pole_grip(P.CUT_1_T + eps)), 0.07)

    def test_pole_winds_down_for_hero_hold(self):
        self.assertAlmostEqual(P.channels(6.0)["pole_amt"], 1.0)
        self.assertLess(P.channels(11.0)["pole_amt"], 0.2)
        self.assertGreater(P.channels(11.0)["hero_hold"], 0.95)
        # boat still glides during the hold
        self.assertGreater(P.boat_pos(12.0)[0] - P.boat_pos(10.0)[0],
                           0.2)

    def test_star_held_rides_boat_and_raises(self):
        for t in FRAMES:
            if t < 6.8:
                # held star stays near the passenger, riding the hull
                self.assertLess(
                    math.dist(P.star_pos(t), P.passenger_world(t)),
                    0.85)
        held_z = P.star_pos(6.0)[2] - P.boat_pos(6.0)[2]
        raised_z = P.star_pos(P.STAR_RELEASE_T)[2] \
            - P.boat_pos(P.STAR_RELEASE_T)[2]
        self.assertGreater(raised_z - held_z, 0.25)

    def test_star_release_has_no_pop(self):
        eps = 1.0 / P.FPS
        before = P.star_pos(P.STAR_RELEASE_T - eps)
        at = P.star_pos(P.STAR_RELEASE_T)
        after = P.star_pos(P.STAR_RELEASE_T + eps)
        self.assertLess(math.dist(before, at), 0.03)
        self.assertLess(math.dist(at, after), 0.03)
        self.assertLess(math.dist(before, after), 0.045)

    def test_star_floats_up_and_drifts_after_release(self):
        release = P.star_pos(P.STAR_RELEASE_T)
        end = P.star_pos(P.DURATION)
        self.assertGreater(end[2] - release[2], 0.35)
        self.assertGreater(end[0], release[0])       # keeps drifting +x
        zs = [P.star_pos(t)[2] for t in FRAMES
              if t >= P.STAR_RELEASE_T]
        for a, b in zip(zs, zs[1:]):
            self.assertGreaterEqual(b, a - 0.005)    # never falls back

    def test_star_continuity_all_frames(self):
        self.assertLess(max_step(P.star_pos), 0.04)

    def test_star_glow_range_and_release_flare(self):
        for t in FRAMES:
            self.assertGreaterEqual(P.star_glow(t), 0.0)
            self.assertLessEqual(P.star_glow(t), 1.0)
        self.assertGreater(P.star_glow(8.45), P.star_glow(4.0) + 0.2)
        self.assertGreater(P.star_glow(11.5), 0.75)

    def test_passenger_hands_cradle_then_open(self):
        hands = P.passenger_hands(6.0)
        self.assertAlmostEqual(hands["grip"], 0.85)
        star_local_z = P.STAR_HELD_LOCAL[2]
        self.assertLess(hands["L"][2], star_local_z)
        self.assertLess(hands["R"][2], star_local_z)
        self.assertLess(P.passenger_hands(9.0)["grip"], 0.2)
        # hands reach up after the star, then settle to the lap
        self.assertGreater(P.passenger_hands(8.9)["L"][2],
                           P.passenger_hands(11.5)["L"][2])

    def test_camera_shot_boundaries_exact(self):
        self.assertEqual(P.camera_at(0.0)["shot"], 0)
        self.assertEqual(P.camera_at(3.999)["shot"], 0)
        self.assertEqual(P.camera_at(4.0)["shot"], 1)
        self.assertEqual(P.camera_at(7.999)["shot"], 1)
        self.assertEqual(P.camera_at(8.0)["shot"], 2)
        self.assertEqual(P.camera_at(12.0)["shot"], 2)
        names = [P.camera_at(t)["name"] for t in (0.0, 4.0, 8.0)]
        self.assertEqual(names, ["wide_crossing", "close_two_shot",
                                 "reverse_hero"])

    def test_camera_axis_lens_and_within_shot_continuity(self):
        for t in FRAMES:
            cam = P.camera_at(t)
            self.assertLess(cam["pos"][1], 0.0)      # axis kept (-y)
            self.assertGreaterEqual(cam["lens"], 30.0)
            self.assertLessEqual(cam["lens"], 65.0)
            self.assertGreater(math.dist(cam["pos"], cam["target"]),
                               1.5)
        for a, b in zip(FRAMES, FRAMES[1:]):
            if P.camera_at(a)["shot"] == P.camera_at(b)["shot"]:
                self.assertLess(
                    math.dist(P.camera_at(a)["pos"],
                              P.camera_at(b)["pos"]), 0.06)
                self.assertLess(
                    math.dist(P.camera_at(a)["target"],
                              P.camera_at(b)["target"]), 0.06)

    def test_gaze_targets_follow_story(self):
        # ferryman: river ahead early, locked to star after release
        self.assertGreater(
            math.dist(P.ferryman_gaze_target(2.0), P.star_pos(2.0)),
            1.0)
        for t in (8.15, 10.0, 12.0):
            self.assertLess(
                math.dist(P.ferryman_gaze_target(t), P.star_pos(t)),
                1e-6)
        # his gaze rises with the star (looks up)
        self.assertGreater(P.ferryman_gaze_target(12.0)[2],
                           P.ferryman_gaze_target(8.15)[2] + 0.3)
        # passenger watches the star outside the glance beat
        for t in (2.0, 4.5, 9.0, 12.0):
            self.assertLess(
                math.dist(P.passenger_gaze_target(t), P.star_pos(t)),
                1e-6)
        self.assertGreater(
            math.dist(P.passenger_gaze_target(6.0), P.star_pos(6.0)),
            0.3)

    def test_blink_range_seed_and_release_beat(self):
        fine = [i / 240 for i in range(int(P.DURATION * 240) + 1)]
        for seed in (P.BLINK_SEED_FERRYMAN, P.BLINK_SEED_PASSENGER):
            values = [P.blink(t, seed) for t in fine]
            self.assertGreaterEqual(min(values), 0.0)
            self.assertLessEqual(max(values), 1.0)
            self.assertGreater(max(values), 0.95)    # blinks happen
            self.assertEqual(P.blink(P.STAR_RELEASE_T, seed), 0.0)
        # seeds desynchronise the two characters
        self.assertNotEqual(
            [round(P.blink(t, P.BLINK_SEED_FERRYMAN), 6)
             for t in fine[::37]],
            [round(P.blink(t, P.BLINK_SEED_PASSENGER), 6)
             for t in fine[::37]])
        self.assertEqual(P.blink(5.0, 0.0), P.blink(5.0, 0.0))

    def test_lantern_pendulum_and_ripple_and_shimmer(self):
        for t in FRAMES:
            self.assertLessEqual(abs(P.lantern_swing(t)), 10.0)
            lantern = P.lantern_pos(t)
            self.assertAlmostEqual(
                math.dist(lantern["local"], P.LANTERN_PIVOT_LOCAL),
                P.LANTERN_LENGTH, places=9)
            self.assertGreaterEqual(P.ripple_phase(t), 0.0)
            self.assertLess(P.ripple_phase(t), 1.0)
            self.assertGreaterEqual(P.moon_shimmer(t), 0.0)
            self.assertLessEqual(P.moon_shimmer(t), 1.0)
        # ripple phase advances (wrapping), lantern actually swings
        self.assertNotAlmostEqual(P.ripple_phase(1.0),
                                  P.ripple_phase(2.0))
        swings = [P.lantern_swing(t) for t in FRAMES]
        self.assertGreater(max(swings) - min(swings), 8.0)

    def test_deterministic_scrub_out_of_order(self):
        first = P.validation_frame(10.37)
        P.validation_frame(1.23)
        P.validation_frame(8.15)
        P.channels(0.0)
        self.assertEqual(first, P.validation_frame(10.37))
        self.assertEqual(P.star_pos(9.5), P.star_pos(9.5))
        self.assertEqual(P.camera_at(5.5), P.camera_at(5.5))

    def test_stop_on_twos_from_same_data(self):
        # twos: consecutive frame pairs hold one pose
        for frame in range(0, 288, 2):
            self.assertEqual(P.sample_frame(frame, hold_frames=2),
                             P.sample_frame(frame + 1, hold_frames=2))
        # smooth: neighbouring frames differ
        self.assertNotEqual(P.sample_frame(100, hold_frames=1),
                            P.sample_frame(101, hold_frames=1))
        self.assertEqual(P.pose_time(4.0, 2), 4.0)
        self.assertEqual(P.pose_time(8.0, 2), 8.0)
        # cuts land on held-pose boundaries, not inside a hold
        self.assertEqual(P.sample_frame(95, 2)["camera"]["shot"], 0)
        self.assertEqual(P.sample_frame(96, 2)["camera"]["shot"], 1)
        self.assertEqual(P.sample_frame(191, 2)["camera"]["shot"], 1)
        self.assertEqual(P.sample_frame(192, 2)["camera"]["shot"], 2)

    def test_finite_all_channels_288_frames(self):
        for i in range(288):
            frame = P.validation_frame(i / P.FPS)
            assert_all_finite(self, frame, f"frame{i}")
            for value in frame["channels"].values():
                self.assertTrue(math.isfinite(value))


if __name__ == "__main__":
    unittest.main()
