import math
import unittest

from animation import clockwork_performance as P


class ClockworkPerformanceTests(unittest.TestCase):
    def test_duration_and_channels(self):
        self.assertEqual(P.DURATION, 16.0)
        for t in (0, 4.4, 8.55, 12, 16):
            c = P.channels(t)
            for key in ("root_x", "grip", "flow", "bloom", "cam_x"):
                self.assertIn(key, c)

    def test_stance_feet_do_not_slide(self):
        for side in "LR":
            prev = None
            for i in range(int(P.DURATION * P.FPS) + 1):
                pos, _pitch, stance = P.foot_target(side, i / P.FPS)
                if prev and stance and prev[1] and i / P.FPS < 12.6:
                    self.assertLess(math.dist(pos, prev[0]), 1e-9)
                prev = (pos, stance)

    def test_feet_never_below_ground(self):
        for side in "LR":
            for i in range(int(P.DURATION * P.FPS) + 1):
                pos, _p, _s = P.foot_target(side, i / P.FPS)
                self.assertGreaterEqual(pos[2], 0.08)

    def test_hand_locked_to_crank_handle(self):
        for i in range(int(P.CRANK_GRAB_T * P.FPS),
                       int(P.CRANK_RELEASE_T * P.FPS) + 1):
            t = i / P.FPS
            self.assertLess(
                math.dist(P.hand_target("L", t), P.crank_handle(t)),
                1e-4)

    def test_pod_release_has_no_jump(self):
        before = P.pod_state(P.POD_RELEASE_T - 1 / P.FPS)
        after = P.pod_state(P.POD_RELEASE_T + 1 / P.FPS)
        self.assertLess(math.dist(before, after), 0.02)
        self.assertEqual(P.pod_state(16)[:2], P.POD_REST[:2])

    def test_reach_within_arm_and_leg_limits(self):
        for i in range(int(P.DURATION * P.FPS) + 1):
            t = i / P.FPS
            for side in "LR":
                self.assertLessEqual(
                    math.dist(P._shoulder(side, t),
                              P.hand_target(side, t)),
                    P.UPPER_ARM + P.FOREARM + 1e-9)

    def test_deterministic_scrub(self):
        a = P.validation_frame(10.0)
        P.validation_frame(2.0)
        self.assertEqual(a, P.validation_frame(10.0))

    def test_events_present(self):
        events = P.ENGINE.events_between(0, P.DURATION)
        names = [e[2].name for e in events]
        self.assertIn("prop_grab", names)
        self.assertEqual(names.count("prop_release"), 2)

    def test_story_beats(self):
        self.assertGreater(P.channels(10)["flow"], 0.9)
        self.assertEqual(P.channels(2)["bloom"], 0)
        self.assertGreater(P.channels(15.5)["bloom"], 0.95)
        self.assertGreater(P.channels(15.5)["celebrate"], 0.8)


if __name__ == "__main__":
    unittest.main()
