"""Animation v3 numeric regression tests.

Run:  python3 -m unittest tests.test_animation_v3 -v
  or: python3 -m unittest discover -s tests -v

These pin the *timing* claims of the v3 pass, not pixels:
foot plant (no stance slide, pawback into contact), weight
transfer plateau during single support, hip/shoulder
counter-rotation with shoulder lag, arm follow-through, easing
shapes, envelope grip sequencing, blink train that never stops,
and clip continuity (no per-frame pops).
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.clips import CLIPS, secondary_motion as clip_secondary
from animation.hand_actions import (catmull_track, ease, finger_adjust,
                                    grip_curl, keyframe_track,
                                    pat_lift, pat_press)
from animation.head_motion import blink_at, breath_at, head_state
from animation.walk_cycle import (STANCE, _bob_curve, _foot_trajectory,
                                  _swing_curve, _transfer,
                                  secondary_motion, standing_pose,
                                  walk_pose)
from character.skeleton import GROUND_Y


def _argmax(fn, lo, hi, n=2000):
    best = max(range(n + 1), key=lambda i: fn(lo + (hi - lo) * i / n))
    return lo + (hi - lo) * best / n


class TestFootPlant(unittest.TestCase):
    def test_stance_foot_constant_speed_no_slide(self):
        xs = [_foot_trajectory(i / 200 * STANCE, 1.0)[0]
              for i in range(201)]
        steps = [xs[i + 1] - xs[i] for i in range(200)]
        self.assertAlmostEqual(min(steps), max(steps), delta=1e-9)
        self.assertLess(max(steps), 0.0)      # travels backward

    def test_stance_sole_on_ground(self):
        for i in range(100):
            _, sole_y, _, planted = _foot_trajectory(
                i / 100 * STANCE, 1.0)
            self.assertEqual(sole_y, GROUND_Y)
            self.assertEqual(planted, 1.0)
        for ph in (0.0, 0.1, 0.3, 0.5, 0.6):
            pose = walk_pose(ph)
            for leg in (pose.leg_near, pose.leg_far):
                if leg.contact > 0:
                    self.assertLessEqual(leg.toe[1], GROUND_Y + 1e-9)
                    self.assertLessEqual(leg.heel[1], GROUND_Y + 1e-9)

    def test_swing_pawback_and_clearance(self):
        # foot reaches past plant point then retracts onto it
        self.assertGreater(max(_swing_curve(i / 1000)
                               for i in range(1001)), 1.005)
        self.assertAlmostEqual(_swing_curve(1.0), 1.0, delta=1e-9)
        # arriving velocity is backward (pawback), toe-off forward
        eps = 1e-4
        self.assertLess((_swing_curve(1.0) - _swing_curve(1 - eps))
                        / eps, -0.2)
        self.assertGreater((_swing_curve(eps) - _swing_curve(0.0))
                           / eps, 0.3)
        # early-swing toe clearance (no drag after toe-off)
        for f, min_lift in ((0.05, 0.04), (0.10, 0.09), (0.20, 0.17)):
            u = STANCE + f * (1 - STANCE)
            lift = GROUND_Y - _foot_trajectory(u, 1.0)[1]
            self.assertGreater(lift, min_lift, f"f={f}")


class TestWeightTransfer(unittest.TestCase):
    def test_plateau_during_single_support(self):
        # near single support ~0.15..0.45: weight ON near foot
        for i in range(15, 46):
            self.assertGreater(_transfer(i / 100), 0.78)
        for i in range(65, 96):
            self.assertLess(_transfer(i / 100), -0.78)

    def test_transfer_crosses_in_double_support(self):
        # zero crossing inside double support 0.00..0.12 / 0.50..0.62
        self.assertLess(_transfer(0.0), 0.0)
        self.assertGreater(_transfer(0.12), 0.0)
        self.assertGreater(_transfer(0.50), 0.0)
        self.assertLess(_transfer(0.62), 0.0)

    def test_graded_contact_loads_sum_to_one(self):
        for i in range(0, 12):               # double support
            pose = walk_pose(i / 100)
            self.assertAlmostEqual(
                pose.leg_near.contact + pose.leg_far.contact,
                1.0, delta=0.02)
        pose = walk_pose(0.25)               # near single support
        self.assertGreater(pose.leg_near.contact, 0.9)
        self.assertEqual(pose.leg_far.contact, 0.0)   # swing

    def test_bob_lowest_at_down_highest_at_passing(self):
        # bob > 0 = pelvis lower (y-down body space)
        self.assertGreater(_bob_curve(0.10), _bob_curve(0.0))
        self.assertGreater(_bob_curve(0.10), _bob_curve(0.25) + 0.05)
        self.assertLess(_bob_curve(0.25), 0.0)
        ph_max = _argmax(_bob_curve, 0.0, 0.5)
        self.assertTrue(0.04 < ph_max < 0.18, ph_max)


class TestCounterRotation(unittest.TestCase):
    def test_hip_shoulder_oppose_with_shoulder_lag(self):
        for ph in (0.25, 0.375, 0.75, 0.875):
            pose = walk_pose(ph)
            self.assertLess(pose.hip_roll * pose.shoulder_roll, 0.0)
        hip_peak = _argmax(lambda p: walk_pose(p).hip_roll, 0.1, 0.6)
        sh_peak = _argmax(lambda p: -walk_pose(p).shoulder_roll,
                          0.1, 0.6)
        self.assertGreater(sh_peak, hip_peak)   # shoulders dragged

    def test_clip_twist_peaks_near_contact_not_passing(self):
        # walk_phase = t*5.2; contact at phase 0, passing at pi/2
        twist = lambda ph: CLIPS["walk"](ph / 5.2)[0].twist
        peak = _argmax(twist, -0.6, 1.2)
        self.assertTrue(-0.3 < peak < 0.9, peak)
        self.assertGreater(abs(twist(0.2)), abs(twist(math.pi / 2)))

    def test_head_counter_rotates_against_twist(self):
        ts = [i / 50 for i in range(200)]
        twists = [CLIPS["walk"](t)[0].twist for t in ts]
        # remove slow scan by differencing against twist correlation
        yaws = [CLIPS["walk"](t)[0].head_yaw for t in ts]
        mt = sum(twists) / len(twists)
        my = sum(yaws) / len(yaws)
        cov = sum((a - mt) * (b - my) for a, b in zip(twists, yaws))
        self.assertLess(cov, 0.0)


class TestArmFollowThrough(unittest.TestCase):
    def test_2d_far_arm_forward_at_near_contact(self):
        dx = lambda ph: (walk_pose(ph).arm_far.end[0]
                         - walk_pose(ph).arm_far.root[0])
        self.assertGreater(dx(0.0), 0.15)     # forward
        self.assertLess(dx(0.5), -0.15)       # back at far contact

    def test_2d_wrist_lags_and_rises_forward(self):
        # wrist x peak after shoulder-swing peak (phase 0.056)
        dx = lambda ph: (walk_pose(ph).arm_far.end[0]
                         - walk_pose(ph).arm_far.root[0])
        self.assertGreater(_argmax(dx, 0.0, 0.4), 0.08)
        fwd = walk_pose(0.14).arm_far
        back = walk_pose(0.64).arm_far
        self.assertLess(fwd.end[1] - fwd.root[1],
                        back.end[1] - back.root[1])   # rises fwd

    def test_clip_elbow_flexes_when_arm_forward(self):
        # sample over two cycles; elbow_r larger when total swing
        # (body3d -cos(phase-0.35)*24) is forward
        fwd, back = [], []
        for i in range(400):
            t = i / 100
            pose, _ = CLIPS["walk"](t)
            total = -24 * math.cos(t * 5.2 - 0.35) + pose.arm_r_raise
            (fwd if total > 12 else back if total < -12
             else []).append(pose.elbow_r)
        self.assertGreater(sum(fwd) / len(fwd),
                           sum(back) / len(back) + 6)

    def test_total_arm_swing_peak_phase(self):
        # pins body3d internal swing (-cos(ph-0.35)*24): peak at
        # opposite contact (~pi+0.35), not passing
        total = lambda ph: (-24 * math.cos(ph - 0.35)
                            + CLIPS["walk"](ph / 5.2)[0].arm_r_raise)
        peak = _argmax(total, 0.0, math.tau)
        self.assertTrue(math.radians(170) < peak
                        < math.radians(215), math.degrees(peak))
        # clip raise must stay under body3d's swing cutoff
        for i in range(200):
            pose, _ = CLIPS["walk"](i / 50)
            self.assertLess(max(pose.arm_l_raise, pose.arm_r_raise),
                            20.0)


class TestEasing(unittest.TestCase):
    def test_ease_endpoints_and_shapes(self):
        for name in ("linear", "smooth", "smoother", "ease_in",
                     "ease_out", "ease_in_out", "back_out",
                     "anticipate", "settle"):
            self.assertAlmostEqual(ease(name, 0.0), 0.0, delta=1e-9,
                                   msg=name)
            self.assertAlmostEqual(ease(name, 1.0), 1.0, delta=1e-9,
                                   msg=name)
        self.assertGreater(max(ease("back_out", i / 100)
                               for i in range(101)), 1.03)
        self.assertLess(min(ease("anticipate", i / 100)
                            for i in range(101)), -0.03)
        self.assertGreater(max(ease("settle", i / 200)
                               for i in range(201)), 1.01)

    def test_keyframe_track_legacy_compat(self):
        keys = [(0.0, 0.0), (1.0, 10.0), (2.0, 4.0)]
        self.assertEqual(keyframe_track(keys, -1.0), 0.0)
        self.assertEqual(keyframe_track(keys, 3.0), 4.0)
        self.assertAlmostEqual(keyframe_track(keys, 0.5), 5.0)
        # tuple values still work
        self.assertEqual(
            keyframe_track([(0.0, (0.0, 2.0)), (1.0, (2.0, 4.0))],
                           0.5), (1.0, 3.0))
        # per-segment ease opt-in overshoots
        over = keyframe_track([(0.0, 0.0, "back_out"), (1.0, 10.0)],
                              0.75)
        self.assertGreater(over, 10.0)

    def test_catmull_velocity_continuous_through_keys(self):
        keys = [(0.0, 0.0), (0.5, 1.0), (1.0, 1.2), (1.5, 2.0)]
        eps = 1e-4
        for u in (0.5, 1.0):
            v_before = (catmull_track(keys, u)
                        - catmull_track(keys, u - eps)) / eps
            v_after = (catmull_track(keys, u + eps)
                       - catmull_track(keys, u)) / eps
            self.assertAlmostEqual(v_before, v_after, delta=0.05)
            self.assertGreater(abs(v_before), 0.1)   # not stopped


class TestHandActions(unittest.TestCase):
    def test_grip_anticipation_and_regrip_overshoot(self):
        self.assertGreater(grip_curl(0.09), grip_curl(0.0))
        self.assertLess(grip_curl(0.25), 0.6)         # loosen
        self.assertGreater(grip_curl(0.33), 0.9)      # regrip
        self.assertLess(grip_curl(0.43), grip_curl(0.33))  # settle
        self.assertLess(grip_curl(0.80), 0.2)         # released

    def test_finger_adjust_sequential(self):
        peaks = [_argmax(lambda u, i=i: finger_adjust(u)[i],
                         0.15, 0.45) for i in range(4)]
        self.assertEqual(peaks, sorted(peaks))        # index first
        self.assertTrue(all(0.0 <= v <= 1.0
                            for u in (0.0, 0.25, 0.5, 1.0)
                            for v in finger_adjust(u)))

    def test_pat_anticipation(self):
        self.assertGreater(pat_lift(0.825), 0.9)      # wind-up
        self.assertAlmostEqual(pat_lift(0.86), 0.0, delta=0.05)
        self.assertGreater(pat_press(0.86), 0.95)
        self.assertGreater(pat_press(0.95), 0.6)
        self.assertLess(pat_press(0.905), 0.2)        # rebound gap


class TestHeadMotion(unittest.TestCase):
    def test_blinks_never_stop_and_are_asymmetric(self):
        for window in ((0, 10), (20, 30), (55, 65)):
            vals = [blink_at(window[0] + i / 100)
                    for i in range(1000)]
            self.assertGreater(max(vals), 0.9, window)
        # close faster than open: peak before blink midpoint
        start = 1.35
        peak_t = _argmax(blink_at, start, start + 0.24, n=480)
        self.assertLess(peak_t - start, 0.12)

    def test_breath_asymmetric(self):
        vals = [(breath_at(i / 100), i / 100) for i in range(430)]
        peak_t = max(vals)[1]
        self.assertLess(peak_t, 4.3 * 0.5)    # inhale is shorter

    def test_gaze_sequence_pitch_leads_yaw_roll(self):
        mid = head_state(2.0, gaze_down=0.5)
        self.assertGreater(mid.pitch_deg, 8.0)        # pitch mostly
        self.assertGreater(mid.yaw, 0.66)             # yaw not yet
        full = head_state(2.0, gaze_down=1.0)
        self.assertAlmostEqual(full.pitch_deg, 13.0, delta=0.1)
        self.assertAlmostEqual(full.yaw, 0.62, delta=0.01)
        self.assertGreater(full.roll_deg, 3.0)

    def test_head_counter_bob(self):
        # head bob (y-down +) opposes pelvis drop at down pose
        hs = head_state(0.0, walk_phase=0.10, amplitude=1.0)
        self.assertLess(hs.bob, 0.0)


class TestClips(unittest.TestCase):
    def test_all_clips_set_cloth_time(self):
        for name, fn in CLIPS.items():
            pose, _ = fn(2.37)
            self.assertAlmostEqual(pose.time, 2.37, msg=name)

    def test_no_per_frame_pops(self):
        fields = ("bob", "lean", "twist", "arm_l_raise",
                  "arm_r_raise", "elbow_l", "elbow_r", "head_yaw",
                  "head_pitch", "hold_envelope")
        limits = {"bob": 0.01, "hold_envelope": 0.06}
        for name, fn in CLIPS.items():
            prev = None
            for i in range(60 * 6):
                pose, _ = fn(i / 60)
                cur = {k: getattr(pose, k) for k in fields}
                if prev is not None:
                    for k in fields:
                        self.assertLess(
                            abs(cur[k] - prev[k]),
                            limits.get(k, 9.0),
                            f"{name}.{k} pop at t={i / 60:.2f}")
                prev = cur

    def test_wave_anticipation_overshoot_settle(self):
        self.assertLess(CLIPS["wave"](0.24)[0].arm_r_raise, -4.0)
        self.assertGreater(CLIPS["wave"](0.68)[0].arm_r_raise, 130.0)
        self.assertAlmostEqual(CLIPS["wave"](1.6)[0].arm_r_raise,
                               128.0, delta=1.0)
        self.assertAlmostEqual(CLIPS["wave"](3.45)[0].arm_r_raise,
                               0.0, delta=0.5)

    def test_point_head_leads_arm(self):
        early = CLIPS["point"](0.30)[0]
        self.assertGreater(early.head_yaw, 13.0)      # head arrived
        self.assertLess(early.arm_r_raise, 40.0)      # arm not yet
        self.assertGreater(CLIPS["point"](0.62)[0].arm_r_raise, 86.0)

    def test_envelope_sequencing(self):
        at = lambda t: CLIPS["hold-envelope"](t)[0]
        self.assertAlmostEqual(at(0.0).head_pitch, 0.0, delta=0.1)
        self.assertGreater(at(0.45).head_pitch, 10.0)  # head first
        self.assertLess(at(0.45).arm_r_raise, 18.0)  # arm lags head
        self.assertEqual(at(0.45).hold_envelope, 0.0)  # not yet
        self.assertGreater(at(0.80).hold_envelope, 0.5)  # contact
        self.assertGreater(at(1.15).hold_envelope,
                           at(0.80).hold_envelope)      # grip firms
        # release: grip loosens while arms still up, head last
        self.assertLess(at(3.58).hold_envelope, 0.5)
        self.assertGreater(at(3.58).arm_r_raise, 25.0)
        self.assertGreater(at(3.95).head_pitch, 10.0)

    def test_walk_envelope_carry_damps_twist(self):
        free = max(abs(CLIPS["walk"](i / 50)[0].twist)
                   for i in range(200))
        carry = max(abs(CLIPS["walk"](i / 50, envelope=1.0)[0].twist)
                    for i in range(200))
        self.assertLess(carry, free * 0.6)
        self.assertAlmostEqual(
            CLIPS["walk"](1.0, envelope=1.0)[0].hold_envelope, 0.85)

    def test_secondary_motion_params(self):
        sec = secondary_motion(0.25, 1.0)
        self.assertEqual(set(sec), {"coat_hem_sway", "coat_hem_lift",
                                    "scarf_flutter", "scarf_sway"})
        self.assertTrue(all(abs(v) <= 1.0 for v in sec.values()))
        # hem lags weight transfer: still swinging after crossing
        self.assertLess(secondary_motion(0.02)["coat_hem_sway"],
                        secondary_motion(0.30)["coat_hem_sway"])
        csec = clip_secondary(1.0, walk_phase=1.0, walk_amp=1.0)
        self.assertTrue(all(abs(v) <= 1.0 for v in csec.values()))
        pose = walk_pose(0.25)
        self.assertEqual(set(pose.secondary), set(sec))

    def test_standing_pose_settled(self):
        pose = standing_pose()
        self.assertEqual(pose.label, "STANDING")
        self.assertAlmostEqual(pose.bob, 0.0, delta=1e-9)
        self.assertAlmostEqual(pose.leg_near.contact, 0.5)


if __name__ == "__main__":
    unittest.main()
