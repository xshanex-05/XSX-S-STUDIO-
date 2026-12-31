"""Cinematic-rebuild frame-sequence validation.

Every validator gets a positive case (clean motion passes) and
negative controls (intentionally broken motion is caught, by
code).  A validator that cannot fail is decoration.

Run:  python3 -m unittest tests.test_animation_validation_rebuild -v
"""
import copy
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.validation import (
    ValidationConfig, check_camera_continuity,
    check_exposure_continuity, check_finite, check_frame_jumps,
    check_frame_timing, check_ground_penetration,
    check_hand_prop_contact, check_ik_chains,
    check_planted_foot_slide, check_repeatability,
    check_stop_motion_holds, check_velocity_discontinuities,
    compare_frame_sequences, frame_fingerprint, normalize_frame,
    validate_frame_sequence)


def clean_frames(count=6):
    """One honest little shot: slow root drift, planted left
    foot, swinging right foot, solved arm IK holding a prop,
    slow dolly, steady exposure."""
    frames = []
    for i in range(count):
        frames.append({
            "frame": i, "time": i / 24.0,
            "positions": {"hips": (0.01 * i, 0.0, 1.0),
                          "head": (0.01 * i, 0.0, 1.7)},
            "channels": {"blink": 0.02 * i},
            "feet": {
                "L": {"position": (0.0, 0.12, 0.0),
                      "heel": (-0.08, 0.12, 0.0),
                      "toe": (0.12, 0.12, 0.0),
                      "planted": True, "load": 0.85},
                "R": {"position": (0.05 * i, -0.12, 0.15),
                      "planted": False, "load": 0.0},
            },
            "ik": [{"name": "arm_R", "root": (0.0, 0.0, 1.4),
                    "mid": (0.15, 0.0, 1.15),
                    "end": (0.35, 0.0, 1.0),
                    "target": (0.35, 0.0, 1.0),
                    "reached": True, "limited": False,
                    "limits": (2.0, 150.0)}],
            "hand": {"position": (0.35, 0.0, 1.0),
                     "prop_position": (0.42, 0.0, 1.0),
                     "hand_radius": 0.03, "prop_radius": 0.04,
                     "holding": True, "prop_verdict": "contact",
                     "prop_penetration": 0.01},
            "camera": {"location": (0.01 * i, -6.0, 1.6),
                       "rotation_quaternion": (1.0, 0.0, 0.0, 0.0),
                       "lens_mm": 50.0, "focus_distance": 6.0},
            "exposure": 1.0 + 0.001 * i,
            "lighting": {"exposure": 0.0,
                         "lights": [{"name": "key", "energy": 100.0}]},
        })
    return frames


def codes(issues):
    return [issue.code for issue in issues]


class TestAggregate(unittest.TestCase):
    def test_clean_shot_passes_and_reports_checks(self):
        report = validate_frame_sequence(clean_frames())
        self.assertTrue(report.ok, report.summary())
        self.assertEqual(report.frames, 6)
        for check in ("finite", "timing", "frame_jumps", "velocity",
                      "foot_slide", "ground", "ik", "hand_prop",
                      "camera", "exposure"):
            self.assertIn(check, report.checks)
        report.assert_ok()
        self.assertTrue(report.to_dict()["ok"])

    def test_empty_sequence_is_not_a_pass(self):
        report = validate_frame_sequence([])
        self.assertFalse(report.ok)
        self.assertEqual(report.codes(), ("empty_sequence",))

    def test_config_override_relaxes_threshold(self):
        frames = clean_frames()
        frames[3]["positions"]["hips"] = (0.6, 0.0, 1.0)
        strict = validate_frame_sequence(frames)
        self.assertIn("frame_jump", strict.codes())
        relaxed = validate_frame_sequence(
            frames, max_position_step=2.0, max_acceleration=5.0)
        self.assertNotIn("frame_jump", relaxed.codes())

    def test_assert_ok_raises_with_summary(self):
        frames = clean_frames()
        frames[2]["exposure"] = 2.0
        with self.assertRaises(AssertionError):
            validate_frame_sequence(frames).assert_ok()


class TestJumpsAndVelocity(unittest.TestCase):
    def test_teleport_caught(self):
        frames = clean_frames()
        frames[3]["positions"]["hips"] = (2.0, 0.0, 1.0)
        issues = check_frame_jumps(frames)
        self.assertIn("frame_jump", codes(issues))
        jump = [i for i in issues if i.code == "frame_jump"][0]
        self.assertEqual(jump.channel, "hips")
        self.assertEqual(jump.frame, 3)

    def test_scalar_and_rotation_jumps_caught(self):
        frames = clean_frames()
        frames[4]["channels"]["blink"] = 1.0
        issues = check_frame_jumps(
            frames, channel_limits={"blink": 0.25})
        self.assertIn("scalar_jump", codes(issues))

        frames = clean_frames()
        for frame in frames:
            frame["transforms"] = [{
                "name": "head", "location": (0.0, 0.0, 1.7),
                "rotation_quaternion": (1.0, 0.0, 0.0, 0.0)}]
        s = math.sqrt(0.5)
        frames[3]["transforms"][0]["rotation_quaternion"] = (s, 0, 0, s)
        self.assertIn("rotation_jump",
                      codes(check_frame_jumps(frames)))

    def test_channel_dropout_caught(self):
        frames = clean_frames()
        del frames[4]["positions"]["head"]
        self.assertIn("channel_dropout",
                      codes(check_frame_jumps(frames)))

    def test_cut_seam_is_exempt(self):
        frames = clean_frames()
        frames[3]["positions"]["hips"] = (5.0, 0.0, 1.0)
        frames[3]["cut"] = True
        # only the return seam (frame 4) may flag, not the cut
        jumps = [i for i in check_frame_jumps(frames)
                 if i.code == "frame_jump"]
        self.assertTrue(all(i.frame != 3 for i in jumps))
        frames[4]["cut"] = True
        frames[5]["positions"]["hips"] = (5.05, 0.0, 1.0)
        frames[4]["positions"]["hips"] = (5.04, 0.0, 1.0)
        self.assertEqual(check_frame_jumps(frames), [])

    def test_teleport_and_return_caught_by_velocity(self):
        # steps of 0.3 stay under the 0.35 jump limit; the snap
        # back is a velocity discontinuity of 0.6
        frames = [{"frame": i, "positions": {"hips": (x, 0.0, 1.0)}}
                  for i, x in enumerate([0.0, 0.0, 0.3, 0.0, 0.0])]
        self.assertEqual(check_frame_jumps(frames), [])
        self.assertIn("velocity_discontinuity",
                      codes(check_velocity_discontinuities(frames)))

    def test_smooth_acceleration_passes(self):
        frames = [{"frame": i,
                   "positions": {"hips": (0.01 * i * i, 0.0, 1.0)}}
                  for i in range(8)]
        self.assertEqual(check_velocity_discontinuities(frames), [])


class TestFeetAndGround(unittest.TestCase):
    def test_planted_slide_caught_swing_ignored(self):
        frames = clean_frames()
        for i in range(3, 6):
            frames[i]["feet"]["L"]["position"] = (0.05, 0.12, 0.0)
        self.assertIn("foot_slide",
                      codes(check_planted_foot_slide(frames)))
        # the swinging right foot moves fast and must not flag
        clean = check_planted_foot_slide(clean_frames())
        self.assertEqual(clean, [])

    def test_slow_skate_caught_by_drift(self):
        # 0.008/frame is under max_slide=0.01 but drifts 0.04
        frames = [{"frame": i, "feet": {"L": {
            "position": (0.008 * i, 0.1, 0.0), "planted": True}}}
            for i in range(7)]
        issues = check_planted_foot_slide(frames)
        self.assertNotIn("foot_slide", codes(issues))
        self.assertIn("foot_drift", codes(issues))

    def test_heel_toe_roll_is_not_slide_but_drag_is(self):
        roll = []
        for i, heel_z in enumerate([0.0, 0.0, 0.03, 0.07, 0.12]):
            roll.append({"frame": i, "feet": {"L": {
                "heel": (-0.08, 0.1, heel_z),
                "toe": (0.12, 0.1, 0.0), "planted": True}}})
        self.assertEqual(check_planted_foot_slide(roll), [])
        drag = copy.deepcopy(roll)
        for i in range(2, 5):
            drag[i]["feet"]["L"]["toe"] = (0.17, 0.1, 0.0)
        self.assertIn("foot_slide",
                      codes(check_planted_foot_slide(drag)))

    def test_ground_penetration_caught(self):
        frames = clean_frames()
        frames[2]["positions"]["hips"] = (0.0, 0.0, -0.1)
        issues = check_ground_penetration(frames)
        self.assertIn("ground_penetration", codes(issues))
        self.assertEqual(check_ground_penetration(clean_frames()), [])

    def test_body_space_ground_config(self):
        # y-down head units, sole at 7.25: y beyond it penetrates
        frames = [{"frame": 0, "positions": {"toe": (0.0, 7.4)}},
                  {"frame": 1, "positions": {"toe": (0.0, 7.25)}}]
        issues = check_ground_penetration(
            frames, ground=7.25, axis=1, up_sign=-1.0)
        self.assertEqual(codes(issues), ["ground_penetration"])
        self.assertEqual(issues[0].frame, 0)

    def test_planted_float_opt_in(self):
        frames = clean_frames()
        for frame in frames:
            frame["feet"]["L"]["position"] = (0.0, 0.12, 0.2)
        self.assertEqual(check_ground_penetration(frames), [])
        self.assertIn("foot_float", codes(check_ground_penetration(
            frames, max_planted_float=0.03)))


class TestIK(unittest.TestCase):
    def test_clean_chain_passes(self):
        self.assertEqual(check_ik_chains(clean_frames()), [])

    def test_unreachable_target_caught(self):
        frames = clean_frames()
        frames[2]["ik"][0]["target"] = (3.0, 0.0, 1.0)
        found = codes(check_ik_chains(frames))
        self.assertIn("ik_unreachable", found)
        self.assertIn("ik_error", found)

    def test_end_missing_reachable_target_caught(self):
        frames = clean_frames()
        frames[2]["ik"][0]["target"] = (0.30, 0.0, 1.0)
        found = codes(check_ik_chains(frames))
        self.assertIn("ik_error", found)
        self.assertNotIn("ik_unreachable", found)

    def test_joint_limits_caught_both_ends(self):
        folded = [{"frame": 0, "ik": [{
            "name": "arm", "root": (0.0, 0.0, 1.0),
            "mid": (0.3, 0.0, 1.0), "end": (0.05, 0.0, 1.05),
            "target": (0.05, 0.0, 1.05), "limits": (2.0, 90.0)}]}]
        self.assertIn("joint_limit", codes(check_ik_chains(folded)))
        straight = [{"frame": 0, "ik": [{
            "name": "leg", "root": (0.0, 0.0, 1.0),
            "mid": (0.0, 0.0, 0.5), "end": (0.0, 0.0, 0.0),
            "target": (0.0, 0.0, 0.0), "limits": (2.0, 145.0)}]}]
        self.assertIn("joint_limit", codes(check_ik_chains(straight)))

    def test_segment_stretch_and_limited_and_pole_flip(self):
        frames = clean_frames()
        frames[3]["ik"][0]["mid"] = (0.25, 0.0, 1.15)   # longer upper
        self.assertIn("segment_stretch",
                      codes(check_ik_chains(frames)))

        frames = clean_frames()
        frames[3]["ik"][0]["limited"] = True
        self.assertIn("ik_limited", codes(check_ik_chains(frames)))
        self.assertEqual(
            check_ik_chains(frames, flag_limited=False), [])

        frames = clean_frames()
        # mirror the elbow across the root->end line, same lengths
        root, mid, end = ((0.0, 0.0, 1.4), (0.15, 0.0, 1.15),
                          (0.35, 0.0, 1.0))
        axis = tuple(e - r for e, r in zip(end, root))
        rel = tuple(m - r for m, r in zip(mid, root))
        k = sum(x * y for x, y in zip(rel, axis)) \
            / sum(x * x for x in axis)
        foot = tuple(r + k * a for r, a in zip(root, axis))
        frames[3]["ik"][0]["mid"] = tuple(
            2.0 * f - m for f, m in zip(foot, mid))
        self.assertIn("pole_flip", codes(check_ik_chains(frames)))

    def test_reported_flexion_cross_checked(self):
        frames = clean_frames()
        frames[1]["ik"][0]["flexion_deg"] = 120.0
        self.assertIn("flexion_mismatch",
                      codes(check_ik_chains(frames)))


class TestHandProp(unittest.TestCase):
    def test_clean_grip_passes(self):
        self.assertEqual(check_hand_prop_contact(clean_frames()), [])

    def test_holding_but_far_caught(self):
        frames = clean_frames()
        frames[3]["hand"]["prop_position"] = (0.9, 0.0, 1.0)
        self.assertIn("hand_prop_distance",
                      codes(check_hand_prop_contact(frames)))

    def test_sphere_overlap_caught_even_not_holding(self):
        frames = clean_frames()
        frames[3]["hand"]["prop_position"] = (0.38, 0.0, 1.0)
        frames[3]["hand"]["holding"] = False
        self.assertIn("prop_penetration",
                      codes(check_hand_prop_contact(frames)))

    def test_explicit_fit_verdicts(self):
        frames = clean_frames()
        frames[2]["hand"]["prop_penetration"] = 0.09
        self.assertIn("prop_penetration",
                      codes(check_hand_prop_contact(frames)))
        frames = clean_frames()
        frames[2]["hand"]["prop_verdict"] = "no_contact"
        self.assertIn("hand_prop_distance",
                      codes(check_hand_prop_contact(frames)))

    def test_grip_slip_caught(self):
        frames = clean_frames()
        for i in range(3, 6):
            frames[i]["hand"]["prop_position"] = (0.47, 0.0, 1.0)
        self.assertIn("grip_slip",
                      codes(check_hand_prop_contact(frames)))

    def test_empty_hand_away_from_prop_passes(self):
        frames = clean_frames()
        for frame in frames:
            frame["hand"]["holding"] = False
            frame["hand"]["prop_position"] = (2.0, 0.0, 1.0)
            frame["hand"]["prop_verdict"] = ""
        self.assertEqual(check_hand_prop_contact(frames), [])


class TestCameraExposure(unittest.TestCase):
    def test_camera_jump_and_rotation_caught(self):
        frames = clean_frames()
        frames[3]["camera"]["location"] = (3.0, -6.0, 1.6)
        self.assertIn("camera_jump",
                      codes(check_camera_continuity(frames)))
        frames = clean_frames()
        s = math.sqrt(0.5)
        frames[3]["camera"]["rotation_quaternion"] = (s, 0.0, 0.0, s)
        self.assertIn("camera_rotation_jump",
                      codes(check_camera_continuity(frames)))
        self.assertEqual(check_camera_continuity(clean_frames()), [])

    def test_lens_jump_opt_in_and_dropout(self):
        frames = clean_frames()
        frames[3]["camera"]["lens_mm"] = 85.0
        self.assertEqual(check_camera_continuity(frames), [])
        self.assertIn("lens_jump", codes(check_camera_continuity(
            frames, max_lens_step_mm=5.0)))
        frames = clean_frames()
        frames[4]["camera"] = None
        self.assertIn("camera_dropout",
                      codes(check_camera_continuity(frames)))

    def test_exposure_and_light_pops_caught(self):
        frames = clean_frames()
        frames[3]["exposure"] = 1.6
        self.assertIn("exposure_pop",
                      codes(check_exposure_continuity(frames)))
        frames = clean_frames()
        frames[3]["lighting"]["lights"][0]["energy"] = 220.0
        self.assertIn("light_energy_pop",
                      codes(check_exposure_continuity(frames)))
        self.assertEqual(check_exposure_continuity(clean_frames()), [])

    def test_cut_may_relight_and_reposition(self):
        frames = clean_frames()
        frames[3]["cut"] = True
        frames[3]["exposure"] = 1.8
        frames[3]["camera"]["location"] = (4.0, -3.0, 2.0)
        for i in (4, 5):
            frames[i]["exposure"] = 1.8
            frames[i]["camera"]["location"] = (4.0, -3.0, 2.0)
        self.assertEqual(check_exposure_continuity(frames), [])
        self.assertEqual(check_camera_continuity(frames), [])


class TestStopMotionHolds(unittest.TestCase):
    def held_frames(self):
        frames = []
        for pose in range(4):
            for repeat in range(2):
                frames.append({
                    "frame": pose * 2 + repeat,
                    "time": (pose * 2 + repeat) / 24.0,
                    "pose_index": pose,
                    "positions": {"hips": (0.05 * pose, 0.0, 1.0)},
                    "exposure": 1.0})
        return frames

    def test_identical_holds_pass(self):
        self.assertEqual(
            check_stop_motion_holds(self.held_frames()), [])

    def test_drift_inside_hold_caught(self):
        frames = self.held_frames()
        frames[3]["positions"]["hips"] = (0.09, 0.0, 1.0)
        issues = check_stop_motion_holds(frames)
        self.assertIn("hold_inconsistency", codes(issues))
        self.assertEqual(issues[0].frame, 3)

    def test_dropped_and_reversed_pose_caught(self):
        frames = self.held_frames()
        for frame in frames[4:]:
            frame["pose_index"] += 1          # pose 2 never shown
        self.assertIn("pose_dropped",
                      codes(check_stop_motion_holds(frames)))
        frames = self.held_frames()
        frames[6]["pose_index"] = 1
        frames[7]["pose_index"] = 1
        self.assertIn("pose_index_reversed",
                      codes(check_stop_motion_holds(frames)))

    def test_fixed_hold_chunks_and_frozen_pose(self):
        frames = [{"frame": i,
                   "positions": {"hips": (0.05 * (i // 2), 0.0, 1.0)}}
                  for i in range(6)]
        self.assertEqual(check_stop_motion_holds(frames, hold=2), [])
        frames[1]["positions"]["hips"] = (0.02, 0.0, 1.0)
        self.assertIn("hold_inconsistency",
                      codes(check_stop_motion_holds(frames, hold=2)))
        frozen = [{"frame": i, "pose_index": i // 2,
                   "positions": {"hips": (0.0, 0.0, 1.0)}}
                  for i in range(6)]
        self.assertEqual(check_stop_motion_holds(frozen), [])
        self.assertIn("frozen_pose", codes(check_stop_motion_holds(
            frozen, require_pose_change=True)))


class TestFiniteTimingRepeatability(unittest.TestCase):
    def test_nan_caught_not_silently_passed(self):
        frames = clean_frames()
        frames[2]["positions"]["hips"] = (float("nan"), 0.0, 1.0)
        self.assertIn("non_finite", codes(check_finite(frames)))
        self.assertIn("non_finite",
                      validate_frame_sequence(frames).codes())

    def test_timing_gap_and_duplicate_caught(self):
        frames = clean_frames()
        for i in range(3, 6):
            frames[i]["frame"] += 6       # gap: 2 -> 9
        self.assertIn("frame_timing", codes(check_frame_timing(frames)))
        self.assertEqual(check_frame_timing(
            frames, expected_frame_step=None), [])
        frames = clean_frames()
        frames[3]["time"] = frames[2]["time"]
        self.assertIn("frame_timing", codes(check_frame_timing(frames)))

    def test_repeatability_deterministic_sampler_passes(self):
        def sample(frame):
            return {"frame": frame,
                    "positions": {"hips": (0.01 * frame, 0.0, 1.0)}}
        report = check_repeatability(sample, range(10))
        self.assertTrue(report.ok, report.summary())

    def test_repeatability_stateful_sampler_caught(self):
        state = {"calls": 0}

        def sample(frame):
            state["calls"] += 1
            return {"frame": frame, "positions": {
                "hips": (0.01 * frame + 0.001 * state["calls"],
                         0.0, 1.0)}}
        report = check_repeatability(sample, range(6))
        self.assertFalse(report.ok)
        self.assertIn("non_deterministic", report.codes())

    def test_fingerprint_and_sequence_compare(self):
        a = clean_frames()
        b = copy.deepcopy(a)
        self.assertEqual(frame_fingerprint(a[0]),
                         frame_fingerprint(b[0]))
        b[2]["exposure"] = 1.5
        self.assertNotEqual(frame_fingerprint(a[2]),
                            frame_fingerprint(b[2]))
        self.assertEqual(compare_frame_sequences(a, a), [])
        issues = compare_frame_sequences(a, b)
        self.assertEqual(codes(issues), ["non_deterministic"])
        self.assertEqual(issues[0].frame, 2)


class TestWiringShapes(unittest.TestCase):
    """The shapes the parent actually samples: contract
    dataclasses, their to_dict() form, clip pose dicts and
    MotionState attributes."""

    def shot_samples(self):
        from blender.adapters.contracts import (
            CameraContract, HandGripContract, IKTargetContract,
            LightContract, LightingFrameContract, PoseFrame,
            Transform)
        from blender.adapters.shot import ShotSample
        samples = []
        for i in range(6):
            samples.append(ShotSample(
                time=i / 24.0, frame=i,
                pose=PoseFrame(
                    time=i / 24.0, frame=i,
                    transforms=(Transform(
                        "hips", (0.01 * i, 0.0, 1.0)),),
                    scalars={"blink": 0.02 * i}),
                ik=(IKTargetContract(
                    name="arm_R", root=(0.0, 0.0, 1.4),
                    mid=(0.15, 0.0, 1.15), end=(0.35, 0.0, 1.0),
                    target=(0.35, 0.0, 1.0), reached=True,
                    limited=False),),
                hand=HandGripContract(
                    side="R", grip=0.8, contact=0.8,
                    prop_verdict="contact", prop_penetration=0.01),
                lighting=LightingFrameContract(
                    time=i / 24.0, frame=i, exposure=0.0,
                    lights=(LightContract(name="key", energy=100.0),)),
                camera=CameraContract(
                    location=(0.01 * i, -6.0, 1.6), lens_mm=50.0),
                exposure=1.0))
        return samples

    def test_shot_sample_dataclasses_and_dicts_pass(self):
        samples = self.shot_samples()
        report = validate_frame_sequence(samples)
        self.assertTrue(report.ok, report.summary())
        report = validate_frame_sequence(
            [s.to_dict() for s in samples])
        self.assertTrue(report.ok, report.summary())

    def test_shot_sample_broken_camera_caught(self):
        from dataclasses import replace
        samples = self.shot_samples()
        samples[3] = replace(
            samples[3],
            camera=replace(samples[3].camera,
                           location=(3.0, -6.0, 1.6)))
        report = validate_frame_sequence(samples)
        self.assertIn("camera_jump", report.codes())

    def test_clip_pose_dicts(self):
        from animation.clip_engine import Clip, Track
        clip = Clip("wave", tracks=(
            Track("arm_raise", ((0.0, 0.0), (1.0, 40.0))),
            Track("blink", ((0.0, 0.0), (1.0, 0.1)))))
        frames = [{"frame": i, "time": i / 24.0,
                   "pose": clip.sample(i / 24.0)} for i in range(12)]
        config = ValidationConfig(
            channel_limits={"arm_raise": 5.0, "blink": 0.05})
        report = validate_frame_sequence(frames, config)
        self.assertTrue(report.ok, report.summary())
        frames[6]["pose"] = {"arm_raise": 90.0, "blink": 0.0}
        report = validate_frame_sequence(frames, config)
        self.assertIn("scalar_jump", report.codes())

    def test_motion_state_normalizes_feet_and_com(self):
        from animation.character_motion import character_motion_at
        nf = normalize_frame(character_motion_at(0.1), 0)
        self.assertIn("com", nf["positions"])
        self.assertEqual(set(nf["feet"]), {"near", "far"})
        self.assertIn("heel", nf["feet"]["near"]["points"])


if __name__ == "__main__":
    unittest.main()
