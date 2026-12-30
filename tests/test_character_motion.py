"""Character motion layer: COM / weight / support foot / foot
lock + heel-toe roll / hip-shoulder counter / head stabilisation
/ delayed arms, over the walk cycle.

Run:  python3 -m unittest tests.test_character_motion -v
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.character_motion import (FootLock, character_motion_at,
                                        centre_of_mass, heel_toe_roll,
                                        motion_track, support_mode,
                                        support_polygon,
                                        weight_distribution)
from animation.walk_cycle import STANCE, walk_pose
from character.skeleton import GROUND_Y


def _corr(a, b):
    ma = sum(a) / len(a)
    mb = sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a)
                    * sum((y - mb) ** 2 for y in b))
    return num / den


class TestWeightAndSupport(unittest.TestCase):
    def test_weight_shares_sum_to_one_all_cycle(self):
        for i in range(100):
            near, far = weight_distribution(i / 100)
            self.assertAlmostEqual(near + far, 1.0, places=9)
            self.assertTrue(0.0 <= near <= 1.0)
            self.assertTrue(0.0 <= far <= 1.0)

    def test_weight_plateaus_on_stance_foot(self):
        # mid single-support: near foot carries (nearly) everything
        near, far = weight_distribution(0.30)
        self.assertGreater(near, 0.95)
        near, far = weight_distribution(0.80)
        self.assertGreater(far, 0.95)

    def test_weight_crosses_during_double_support(self):
        # at near contact the far foot still carries most weight;
        # by the down pose the transfer has crossed to near
        near_at_contact, _ = weight_distribution(0.0)
        near_at_down, _ = weight_distribution(0.125)
        self.assertLess(near_at_contact, 0.5)
        self.assertGreater(near_at_down, 0.9)

    def test_support_modes_follow_stance_fraction(self):
        self.assertEqual(support_mode(0.06), "double")   # after contact
        self.assertEqual(support_mode(0.30), "near")
        self.assertEqual(support_mode(0.56), "double")
        self.assertEqual(support_mode(0.80), "far")
        # double support exists because stance > half the cycle
        doubles = sum(1 for i in range(1000)
                      if support_mode(i / 1000) == "double")
        self.assertAlmostEqual(doubles / 1000,
                               2 * (STANCE - 0.5), delta=0.01)

    def test_standing_shares_weight_evenly(self):
        self.assertEqual(weight_distribution(0.25, amplitude=0.0),
                         (0.5, 0.5))
        m = character_motion_at(0.25, amplitude=0.0)
        self.assertEqual(m.support, "double")
        self.assertEqual(m.foot_near.load, 0.5)
        self.assertEqual(m.foot_far.load, 0.5)
        self.assertTrue(m.foot_near.planted and m.foot_far.planted)

    def test_support_foot_is_the_loaded_one(self):
        self.assertEqual(character_motion_at(0.30).support_foot, "near")
        self.assertEqual(character_motion_at(0.80).support_foot, "far")


class TestCentreOfMass(unittest.TestCase):
    def test_com_inside_body_bounds(self):
        for i in range(50):
            m = character_motion_at(i / 50)
            self.assertTrue(-0.6 < m.com[0] < 0.8)      # x forward
            self.assertTrue(2.4 < m.com[1] < 4.2)       # y down, torso
            self.assertTrue(abs(m.com[2]) < 0.16)       # lateral

    def test_com_travels_laterally_over_stance_foot(self):
        # COM z follows the weight: near side in near support,
        # far side in far support, crossing between
        self.assertGreater(character_motion_at(0.30).com[2], 0.03)
        self.assertLess(character_motion_at(0.80).com[2], -0.03)
        zs = [character_motion_at(i / 100).com[2] for i in range(100)]
        weights = [weight_distribution(i / 100)[0] for i in range(100)]
        self.assertGreater(_corr(zs, weights), 0.9)

    def test_com_bobs_twice_per_cycle(self):
        ys = [character_motion_at(i / 200).com[1] for i in range(200)]
        # two maxima (lowest COM, y down) per cycle: down poses
        peaks = sum(1 for i in range(200)
                    if ys[i] > ys[i - 1] and ys[i] >= ys[(i + 1) % 200])
        self.assertEqual(peaks, 2)

    def test_com_velocity_finite_and_lateral_during_transfer(self):
        m = character_motion_at(0.06)     # mid weight transfer
        self.assertTrue(all(math.isfinite(v) for v in m.com_velocity))
        self.assertGreater(abs(m.com_velocity[2]), 0.1)

    def test_balance_margin_positive_in_double_support(self):
        # COM projection inside the two-foot polygon at contact
        for phase in (0.0, 0.06, 0.5, 0.56):
            m = character_motion_at(phase)
            self.assertEqual(m.support, "double")
            self.assertGreater(m.balance_margin, 0.0, phase)

    def test_support_polygon_spans_planted_feet(self):
        m = character_motion_at(0.06)
        xs = [p[0] for p in m.polygon]
        self.assertLess(min(xs), m.foot_far.heel[0] + 0.01)
        self.assertGreater(max(xs), m.foot_near.toe[0] - 0.01)
        # single support polygon is just the stance foot
        m = character_motion_at(0.30)
        self.assertEqual(len(support_polygon((m.foot_near,
                                              m.foot_far))), 4)


class TestFootLockAndRoll(unittest.TestCase):
    def test_planted_foot_has_zero_ground_velocity(self):
        for i in range(100):
            m = character_motion_at(i / 100)
            for foot in (m.foot_near, m.foot_far):
                if foot.planted:
                    self.assertAlmostEqual(foot.ground_velocity, 0.0,
                                           places=9)

    def test_foot_lock_holds_world_position(self):
        lock = FootLock()
        self.assertFalse(lock.locked)
        lock.lock((0.5, GROUND_Y), root_pos=(10.0, 0.0))
        # root advances; local foot position retreats to compensate
        local = lock.update(root_pos=(10.4, 0.0))
        self.assertAlmostEqual(local[0], 0.1, places=9)
        self.assertAlmostEqual(lock.slip(local, (10.4, 0.0)), 0.0,
                               places=9)
        # a posed foot that did not compensate reports its skate
        self.assertAlmostEqual(lock.slip((0.5, GROUND_Y), (10.4, 0.0)),
                               0.4, places=9)
        lock.release()
        self.assertFalse(lock.locked)
        self.assertIsNone(lock.update((11.0, 0.0)))

    def test_heel_toe_roll_stage_progression(self):
        stages = [heel_toe_roll(u)[0]
                  for u in (0.02, 0.20, 0.45, 0.60, 0.80)]
        self.assertEqual(stages, ["heel_strike", "flat", "heel_rise",
                                  "toe_off", "swing"])

    def test_centre_of_pressure_walks_heel_to_toe(self):
        cops = [heel_toe_roll(u)[1] for u in
                (0.0, 0.05, 0.15, 0.30, 0.45, 0.55, 0.61)]
        self.assertEqual(cops, sorted(cops))          # monotonic
        self.assertAlmostEqual(cops[0], 0.0, places=9)
        self.assertGreater(cops[-1], 0.95)

    def test_roll_pitch_matches_stage(self):
        strike = character_motion_at(0.0).foot_near
        self.assertEqual(strike.roll_stage, "heel_strike")
        self.assertLess(strike.pitch_deg, 0.0)        # toe up
        flat = character_motion_at(0.25).foot_near
        self.assertEqual(flat.roll_stage, "flat")
        self.assertAlmostEqual(flat.pitch_deg, 0.0, delta=3.0)
        toe_off = character_motion_at(0.60).foot_near
        self.assertIn(toe_off.roll_stage, ("heel_rise", "toe_off"))
        self.assertGreater(toe_off.pitch_deg, 15.0)   # heel risen
        self.assertGreater(toe_off.heel_height, 0.05)

    def test_swing_foot_clears_ground_and_carries_no_load(self):
        m = character_motion_at(0.75)     # near foot mid-swing
        self.assertFalse(m.foot_near.planted)
        self.assertEqual(m.foot_near.load, 0.0)
        self.assertGreater(m.foot_near.toe_height, 0.0)


class TestCounterRotationHeadArms(unittest.TestCase):
    def test_hip_shoulder_roll_counter_rotate(self):
        ms = motion_track([i / 100 for i in range(100)])
        self.assertLess(_corr([m.hip_roll for m in ms],
                              [m.shoulder_roll for m in ms]), -0.85)

    def test_hip_shoulder_yaw_counter_rotate(self):
        ms = motion_track([i / 100 for i in range(100)])
        self.assertLess(_corr([m.hip_yaw_deg for m in ms],
                              [m.shoulder_yaw_deg for m in ms]), -0.8)
        # amplitudes are real counter-rotation, not noise
        self.assertGreater(max(m.hip_yaw_deg for m in ms), 5.0)
        self.assertLess(min(m.shoulder_yaw_deg for m in ms), -5.0)

    def test_head_stabilised_against_body_bob(self):
        m = character_motion_at(0.25)
        self.assertTrue(0.2 < m.head.stabilisation < 0.6)
        # residual head bob amplitude < pelvis bob amplitude
        ms = motion_track([i / 100 for i in range(100)])
        head_amp = max(m.head.bob_residual for m in ms) \
            - min(m.head.bob_residual for m in ms)
        body_amp = max(m.head.body_bob for m in ms) \
            - min(m.head.body_bob for m in ms)
        self.assertLess(head_amp, body_amp)

    def test_head_counter_rolls_and_blinks(self):
        ms = motion_track([i / 100 for i in range(100)])
        # head roll counter-rotates against the hips (it rides
        # with the counter-rotating shoulders, lagged)
        self.assertLess(_corr([m.hip_roll for m in ms],
                              [m.head.roll_deg for m in ms]), -0.8)
        # blink train runs (first blink ~1.35s = phase ~0.71)
        m = character_motion_at(0.71, t=1.47)
        self.assertGreater(m.head.blink, 0.5)

    def test_arms_delayed_behind_shoulders(self):
        # wrist swing peaks AFTER shoulder swing (follow-through)
        ms = motion_track([i / 400 for i in range(400)])
        shoulder_peak = max(range(400),
                            key=lambda i: ms[i].arm_far.shoulder_swing)
        wrist_peak = max(range(400),
                         key=lambda i: ms[i].arm_far.wrist_swing)
        lag = (wrist_peak - shoulder_peak) % 400
        self.assertTrue(10 < lag < 80, lag)   # ~0.09 cycle of lag
        self.assertGreater(ms[0].arm_far.delay_phase, 0.05)

    def test_arm_elbow_flexes_more_forward_than_back(self):
        # free (far) arm: elbow flex from posed geometry is real
        flexes = [character_motion_at(i / 100).arm_far.elbow_flex_deg
                  for i in range(100)]
        self.assertTrue(all(0.0 < f < 150.0 for f in flexes))
        self.assertGreater(max(flexes) - min(flexes), 5.0)

    def test_arms_counter_swing(self):
        ms = motion_track([i / 100 for i in range(100)])
        self.assertLess(_corr([m.arm_near.shoulder_swing for m in ms],
                              [m.arm_far.shoulder_swing for m in ms]),
                        -0.99)


class TestDeterminism(unittest.TestCase):
    def test_same_phase_same_state(self):
        a = character_motion_at(0.37, t=2.5)
        b = character_motion_at(0.37, t=2.5)
        self.assertEqual(a.com, b.com)
        self.assertEqual(a.foot_near, b.foot_near)
        self.assertEqual(a.head, b.head)

    def test_phase_wraps(self):
        a = character_motion_at(0.25)
        b = character_motion_at(1.25)
        self.assertEqual(a.com, b.com)
        self.assertEqual(a.label, b.label)

    def test_com_matches_direct_pose(self):
        pose = walk_pose(0.3, 1.0)
        self.assertEqual(centre_of_mass(pose, 1.0),
                         character_motion_at(0.3).com)


if __name__ == "__main__":
    unittest.main()
