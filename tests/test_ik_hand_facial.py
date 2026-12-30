"""IK (pole / foot+hand targets / FK-IK blend / joint limits),
hand system (curl / spread / grip / relax / contact / release /
prop fit) and facial (expression library / gaze saccades /
blink / brows / jaw / viseme blend / replacement+smooth modes).

Run:  python3 -m unittest tests.test_ik_hand_facial -v
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.facial import (EXPRESSIONS, VISEMES, FacialController,
                              apply_blink, apply_viseme, blend_channels,
                              brow_state, expression_at,
                              expression_channels, facial_state_at,
                              gaze_at, jaw_open, sample_track,
                              viseme_at, weighted_expressions)
from animation.hand_system import (FINGER_NAMES, HandSystem,
                                   blend_hand_poses, check_prop_fit,
                                   finger_curl, fingertip_positions,
                                   fit_grip_to_prop, grip_pose,
                                   open_pose, pointing_pose, relaxed_pose,
                                   spread_angles)
from animation.ik import (ELBOW_LIMITS, KNEE_LIMITS, FootTarget,
                          HandTarget, JointLimits, apply_joint_limits,
                          blend_fk_ik, distance, fk_chain,
                          flexion_angle, solve_foot_ik, solve_hand_ik,
                          two_bone_ik)


class TestTwoBoneIK(unittest.TestCase):
    def test_exact_lengths_and_reached_target(self):
        r = two_bone_ik((0.0, 0.0), (1.5, 1.5), 1.82, 1.84,
                        pole=(3.0, 0.0))
        self.assertTrue(r.reached)
        self.assertFalse(r.limited)
        self.assertAlmostEqual(distance(r.root, r.mid), 1.82, places=9)
        self.assertAlmostEqual(distance(r.mid, r.end), 1.84, places=9)
        self.assertAlmostEqual(r.error, 0.0, places=9)

    def test_pole_orients_bend_plane(self):
        # pole in front -> knee forward of the root->target line;
        # pole behind -> knee behind it.  Same target, same lengths.
        fwd = two_bone_ik((0.0, 0.0), (0.4, 3.0), 1.82, 1.84,
                          pole=(3.0, 1.5))
        back = two_bone_ik((0.0, 0.0), (0.4, 3.0), 1.82, 1.84,
                           pole=(-3.0, 1.5))
        self.assertGreater(fwd.mid[0], 0.4)
        self.assertLess(back.mid[0], 0.0)
        self.assertAlmostEqual(distance(fwd.root, fwd.mid),
                               distance(back.root, back.mid), places=9)

    def test_bend_fallback_matches_skeleton_convention(self):
        knee = two_bone_ik((0.0, 3.38), (0.5, 6.94), 1.82, 1.84,
                           bend=1.0)
        elbow = two_bone_ik((0.0, 1.62), (0.56, 2.86), 1.12, 1.04,
                            bend=-1.0)
        self.assertGreater(knee.mid[0], 0.25)     # knee forward
        self.assertLess(elbow.mid[0], 0.0)        # elbow behind

    def test_3d_solve_with_pole(self):
        r = two_bone_ik((0.0, 3.0, 0.0), (0.2, 0.2, 0.5), 1.5, 1.5,
                        pole=(0.0, 1.5, 3.0))
        self.assertTrue(r.reached)
        self.assertAlmostEqual(distance(r.root, r.mid), 1.5, places=9)
        self.assertAlmostEqual(distance(r.mid, r.end), 1.5, places=9)
        self.assertGreater(r.mid[2], 0.5)         # toward the pole

    def test_unreachable_target_clamped_not_stretched(self):
        r = two_bone_ik((0.0, 0.0), (10.0, 0.0), 1.0, 1.0)
        self.assertFalse(r.reached)
        self.assertTrue(r.limited)
        self.assertLess(distance(r.root, r.end), 2.0)   # anti-pop bend
        self.assertAlmostEqual(distance(r.root, r.mid), 1.0, places=9)
        self.assertAlmostEqual(distance(r.mid, r.end), 1.0, places=9)
        self.assertGreater(r.error, 8.0)

    def test_joint_limits_clamp_flexion(self):
        limits = JointLimits(min_flexion_deg=10.0, max_flexion_deg=90.0)
        # target very close: would need >90 flexion, clamped out
        r = two_bone_ik((0.0, 0.0), (0.3, 0.0), 1.0, 1.0, limits=limits)
        self.assertTrue(r.limited)
        self.assertAlmostEqual(r.flexion_deg, 90.0, delta=0.5)
        # target at full reach: min flexion keeps a bend
        r = two_bone_ik((0.0, 0.0), (2.0, 0.0), 1.0, 1.0, limits=limits)
        self.assertAlmostEqual(r.flexion_deg, 10.0, delta=0.5)
        clamped, was = apply_joint_limits(200.0, KNEE_LIMITS)
        self.assertTrue(was)
        self.assertEqual(clamped, KNEE_LIMITS.max_flexion_deg)
        with self.assertRaises(ValueError):
            JointLimits(50.0, 40.0)

    def test_flexion_angle(self):
        self.assertAlmostEqual(
            flexion_angle((0, 0), (1, 0), (2, 0)), 0.0, places=9)
        self.assertAlmostEqual(
            flexion_angle((0, 0), (1, 0), (1, 1)), 90.0, places=9)

    def test_degenerate_target_on_root(self):
        r = two_bone_ik((1.0, 1.0), (1.0, 1.0), 1.0, 1.0,
                        pole=(3.0, 1.0))
        self.assertAlmostEqual(distance(r.root, r.mid), 1.0, places=9)
        self.assertAlmostEqual(distance(r.mid, r.end), 1.0, places=9)


class TestFKIKBlendAndTargets(unittest.TestCase):
    def test_fk_chain_lengths_and_flexion(self):
        fk = fk_chain((0.0, 0.0), 1.82, 1.84, 80.0, 30.0, bend=1.0)
        self.assertAlmostEqual(distance(fk.root, fk.mid), 1.82, places=9)
        self.assertAlmostEqual(distance(fk.mid, fk.end), 1.84, places=9)
        self.assertAlmostEqual(
            flexion_angle(fk.root, fk.mid, fk.end), 30.0, places=6)

    def test_blend_preserves_lengths_and_endpoints(self):
        fk = fk_chain((0.0, 0.0), 1.82, 1.84, 80.0, 30.0, bend=1.0)
        ik = two_bone_ik((0.0, 0.0), (1.0, 2.5), 1.82, 1.84,
                         pole=(3.0, 1.0))
        for w in (0.0, 0.25, 0.5, 0.75, 1.0):
            b = blend_fk_ik(fk, ik, w)
            self.assertAlmostEqual(distance(b.root, b.mid), 1.82,
                                   places=9)
            self.assertAlmostEqual(distance(b.mid, b.end), 1.84,
                                   places=9)
        self.assertAlmostEqual(distance(blend_fk_ik(fk, ik, 0.0).end,
                                        fk.end), 0.0, places=9)
        self.assertAlmostEqual(distance(blend_fk_ik(fk, ik, 1.0).end,
                                        ik.end), 0.0, places=9)
        mid = blend_fk_ik(fk, ik, 0.5).end
        self.assertTrue(min(fk.end[0], ik.end[0]) <= mid[0]
                        <= max(fk.end[0], ik.end[0]))

    def test_foot_target_ankle_offset_and_pitch(self):
        sol = solve_foot_ik(
            (0.0, 3.38),
            FootTarget((0.5, 7.25), pitch_deg=-11.0,
                       ankle_offset=(0.0, -0.31)),
            1.82, 1.84)
        self.assertTrue(sol.reached)
        self.assertAlmostEqual(sol.end[1], 6.94, places=9)  # ankle
        self.assertEqual(sol.pitch_deg, -11.0)              # heel strike
        self.assertGreater(sol.mid[0], 0.25)                # knee fwd

    def test_hand_target_and_fk_blend_weight(self):
        fk = fk_chain((0.0, 1.62), 1.12, 1.04, 95.0, 20.0, bend=-1.0)
        target = HandTarget((0.56, 2.86), orientation=(10.0, 0.0, 5.0),
                            weight=0.0)
        sol = solve_hand_ik((0.0, 1.62), target, 1.12, 1.04, fk=fk)
        # weight 0 = pure FK end
        self.assertAlmostEqual(distance(sol.end, fk.end), 0.0, places=9)
        target = HandTarget((0.56, 2.86), orientation=(10.0, 0.0, 5.0),
                            weight=1.0)
        sol = solve_hand_ik((0.0, 1.62), target, 1.12, 1.04, fk=fk)
        self.assertTrue(sol.reached)
        self.assertEqual((sol.pitch_deg, sol.roll_deg), (10.0, 5.0))
        self.assertLess(sol.mid[0], 0.0)                    # elbow back


class TestHandSystem(unittest.TestCase):
    def test_grip_curl_sequencing_base_mid_tip(self):
        # at half grip the base has travelled further (fraction of
        # its range) than the tip: knuckle wraps first
        base, mid, tip = finger_curl(0.5, 0)
        self.assertGreater(base / 82.0, tip / 62.0)
        # full grip reaches the fist angles, relaxed is the floor
        self.assertEqual(finger_curl(1.0, 0), (82.0, 104.0, 62.0))
        self.assertEqual(finger_curl(0.0, 0), (16.0, 26.0, 16.0))

    def test_curl_monotonic_in_grip(self):
        prev = grip_pose(0.0)
        for i in range(1, 21):
            pose = grip_pose(i / 20)
            for a, b in zip(prev.fingers, pose.fingers):
                self.assertGreaterEqual(b.total_curl_deg,
                                        a.total_curl_deg - 1e-9)
            prev = pose

    def test_spread_fans_and_collapses_with_grip(self):
        open_spread = spread_angles(1.0, grip=0.0)
        self.assertLess(open_spread[0], 0.0)      # index one way
        self.assertGreater(open_spread[3], 0.0)   # pinky the other
        gripped = spread_angles(1.0, grip=1.0)
        self.assertLess(abs(gripped[3]), abs(open_spread[3]) * 0.5)

    def test_relax_open_point_presets(self):
        relaxed = relaxed_pose()
        opened = open_pose()
        self.assertLess(opened.finger("index").total_curl_deg,
                        relaxed.finger("index").total_curl_deg)
        self.assertGreater(opened.spread, relaxed.spread)
        point = pointing_pose()
        self.assertLess(point.finger("index").total_curl_deg, 20.0)
        self.assertGreater(point.finger("middle").total_curl_deg, 200.0)

    def test_thumb_opposes_as_grip_closes(self):
        self.assertLess(grip_pose(0.0).thumb.oppose,
                        grip_pose(0.6).thumb.oppose)
        self.assertAlmostEqual(grip_pose(1.0).thumb.oppose, 1.0)

    def test_blend_hand_poses(self):
        a, b = relaxed_pose(), grip_pose(1.0)
        mid = blend_hand_poses(a, b, 0.5)
        for fa, fm, fb in zip(a.fingers, mid.fingers, b.fingers):
            self.assertTrue(fa.total_curl_deg < fm.total_curl_deg
                            < fb.total_curl_deg)
        self.assertEqual(blend_hand_poses(a, b, 0.0).grip, a.grip)

    def test_fingertips_curl_back_toward_palm(self):
        open_tip = fingertip_positions(open_pose())["middle"]
        fist_tip = fingertip_positions(grip_pose(1.0))["middle"]
        self.assertLess(fist_tip[1], open_tip[1])   # v retreats
        self.assertEqual(set(fingertip_positions(relaxed_pose())),
                         set(FINGER_NAMES))

    def test_prop_fit_verdicts(self):
        center, radius = (0.0, 0.9, 0.4), 0.125   # slim handle
        pose, fit = fit_grip_to_prop(center, radius)
        self.assertEqual(fit.verdict, "contact")
        self.assertGreaterEqual(fit.contact_count, 4)
        self.assertGreater(fit.wrap_deg, 60.0)
        self.assertLessEqual(fit.penetration, 0.03)
        self.assertGreater(pose.contact, 0.4)
        # crushing a fist through a fat prop penetrates
        crush = check_prop_fit(grip_pose(1.0), (0.0, 1.0, 0.35), 0.3)
        self.assertEqual(crush.verdict, "penetrating")
        self.assertGreater(crush.penetration, 0.03)
        self.assertLess(crush.min_clearance, 0.0)
        # open hand around a thin prop touches nothing
        loose = check_prop_fit(open_pose(), center, 0.05)
        self.assertEqual(loose.verdict, "no_contact")
        self.assertGreater(loose.mean_clearance, 0.0)

    def test_hand_system_grip_contact_release_cycle(self):
        hand = HandSystem()
        self.assertEqual(hand.state, "relaxed")
        fit = hand.contact((0.0, 0.9, 0.4), 0.125)
        self.assertEqual(hand.state, "contact")
        for _ in range(20):
            pose = hand.update(0.1)
        self.assertTrue(hand.settled)
        self.assertGreater(hand.grip_amount, 0.4)
        self.assertGreater(pose.contact, 0.4)
        held = hand.grip_amount
        hand.update(0.5)
        self.assertEqual(hand.grip_amount, held)   # contact holds
        hand.release()
        self.assertEqual(hand.state, "releasing")
        for _ in range(30):
            hand.update(0.1)
        self.assertEqual(hand.grip_amount, 0.0)
        self.assertEqual(hand.state, "relaxed")    # peel finished

    def test_hand_system_rates_and_relax(self):
        hand = HandSystem()
        hand.grip(1.0)
        hand.update(0.1)
        closing = hand.grip_amount
        self.assertTrue(0.0 < closing < 1.0)       # travels, no snap
        hand.relax()
        hand.update(0.1)
        # opening is slower than closing (peel, not spring)
        self.assertLess(closing - hand.grip_amount, closing)
        hand.open()
        for _ in range(30):
            pose = hand.update(0.1)
        self.assertEqual(pose.name, "open")
        self.assertEqual(pose.spread, 1.0)

    def test_hand_deterministic(self):
        a, b = HandSystem(), HandSystem()
        for hand in (a, b):
            hand.grip(0.8)
            for _ in range(5):
                hand.update(0.07)
        self.assertEqual(a.pose(), b.pose())


class TestFacial(unittest.TestCase):
    def test_expression_library_complete_and_clamped(self):
        for name in ("neutral", "determined", "angry", "grief",
                     "surprised", "smile", "shout", "tired", "fear",
                     "disgust", "focused", "calm"):
            chans = expression_channels(name)
            self.assertTrue(0.0 <= chans["lid_open"] <= 1.25)
        self.assertEqual(expression_channels("angry")["brow_anger"], 1.0)
        with self.assertRaises(ValueError):
            expression_channels("nope")

    def test_weighted_expressions_normalise(self):
        mix = weighted_expressions({"determined": 2.0, "tired": 1.0})
        det = expression_channels("determined")
        tired = expression_channels("tired")
        self.assertAlmostEqual(
            mix["lid_open"],
            (2 * det["lid_open"] + tired["lid_open"]) / 3, places=9)
        self.assertEqual(weighted_expressions({})["lid_open"], 1.0)

    def test_blend_channels(self):
        mid = blend_channels(expression_channels("neutral"),
                             expression_channels("angry"), 0.5)
        self.assertAlmostEqual(mid["brow_anger"], 0.5, places=9)

    def test_brow_state_anger_vs_grief(self):
        angry = brow_state(expression_channels("angry"))
        grief = brow_state(expression_channels("grief"))
        self.assertLess(angry["inner_raise"], 0.0)     # inners down
        self.assertGreater(grief["inner_raise"], 0.0)  # inners up
        self.assertGreater(angry["squeeze"], grief["squeeze"])

    def test_gaze_saccades_jump_and_hold(self):
        # fixation holds still, then the eye jumps to a new point
        a = gaze_at(0.2, (0.4, 0.1))
        b = gaze_at(0.5, (0.4, 0.1))
        self.assertEqual((a.x, a.y), (b.x, b.y))
        points = {(round(gaze_at(t / 10, (0.4, 0.1)).x, 3),
                   round(gaze_at(t / 10, (0.4, 0.1)).y, 3))
                  for t in range(100)}
        self.assertGreater(len(points), 3)             # several fixations
        for x, y in points:
            self.assertTrue(-1.0 <= x <= 1.0 and -1.0 <= y <= 1.0)
        # deterministic for a seed, different seed differs
        self.assertEqual(gaze_at(3.3, (0.4, 0.1), seed=7),
                         gaze_at(3.3, (0.4, 0.1), seed=7))
        self.assertNotEqual(gaze_at(3.3, (0.4, 0.1), seed=7),
                            gaze_at(3.3, (0.4, 0.1), seed=99))

    def test_blink_scales_lids(self):
        chans = expression_channels("determined")
        closed = apply_blink(chans, 1.0)
        self.assertEqual(closed["lid_open"], 0.0)
        half = apply_blink(chans, 0.5)
        self.assertAlmostEqual(half["lid_open"],
                               chans["lid_open"] * 0.5, places=9)
        # blink train is alive in composed state (~1.47s mid-blink)
        state = facial_state_at(1.47, expression="determined",
                                saccades=False)
        self.assertGreater(state.blink, 0.5)
        self.assertLess(state.lid_open, chans["lid_open"] * 0.6)

    def test_viseme_overlay_keeps_brows(self):
        chans = expression_channels("angry")
        speaking = apply_viseme(chans, "A", 1.0)
        self.assertEqual(speaking["brow_anger"], chans["brow_anger"])
        self.assertAlmostEqual(speaking["jaw_drop"], 0.85, places=9)
        self.assertGreater(speaking["mouth_open"], 0.8)
        mbp = apply_viseme(chans, "MBP", 1.0)
        self.assertEqual(mbp["lip_press"], 1.0)
        self.assertEqual(mbp["mouth_open"], 0.0)

    def test_jaw_is_max_not_sum(self):
        shout = expression_channels("shout")           # jaw 0.9
        self.assertAlmostEqual(jaw_open(shout, "A"), 0.9, places=9)
        neutral = expression_channels("neutral")
        self.assertAlmostEqual(jaw_open(neutral, "O"), 0.62, places=9)
        self.assertAlmostEqual(jaw_open(neutral, "MBP"), 0.0, places=9)

    def test_viseme_track_smooth_vs_replacement(self):
        keys = [(0.0, "rest"), (1.0, "A"), (1.4, "MBP")]
        # smooth: mid-blend just after the key
        mouth, name, w = viseme_at(1.045, keys, mode="smooth")
        self.assertEqual(name, "A")
        self.assertTrue(0.0 < w < 1.0)
        self.assertTrue(0.0 < mouth["jaw_drop"] < 0.85)
        # replacement: full pose from the key instant, held
        mouth, name, w = viseme_at(1.001, keys, mode="replacement")
        self.assertEqual((name, w), ("A", 1.0))
        self.assertAlmostEqual(mouth["jaw_drop"], 0.85, places=9)
        mouth, name, w = viseme_at(1.399, keys, mode="replacement")
        self.assertEqual(name, "A")                    # still held
        mouth, name, w = viseme_at(1.4, keys, mode="replacement")
        self.assertEqual(name, "MBP")                  # instant swap

    def test_expression_track_modes(self):
        keys = [(0.0, "neutral"), (2.0, "angry")]
        chans, name, w = expression_at(2.1, keys, mode="smooth")
        self.assertTrue(0.0 < chans["brow_anger"] < 1.0)
        chans, name, w = expression_at(2.1, keys, mode="replacement")
        self.assertEqual(chans["brow_anger"], 1.0)
        with self.assertRaises(ValueError):
            sample_track(keys, 0.0, mode="steppy")

    def test_facial_state_composition(self):
        state = facial_state_at(
            3.0, expression="determined",
            viseme_keys=[(0.0, "rest"), (2.9, "O")],
            gaze_target=(0.5, 0.2), mode="smooth")
        self.assertEqual(state.expression, "determined")
        self.assertEqual(state.viseme, "O")
        self.assertGreater(state.channels["lip_round"], 0.5)
        self.assertEqual(state.channels["brow_anger"], 0.45)
        kwargs = state.to_face_rig_kwargs()
        self.assertNotIn("lip_round", kwargs)
        self.assertIn("brow_anger", kwargs)

    def test_controller_smooth_eases_replacement_snaps(self):
        smooth = FacialController(mode="smooth", expression="neutral")
        smooth.set_expression("angry")
        first = smooth.update(0.016)
        self.assertTrue(0.0 < first["brow_anger"] < 1.0)
        for _ in range(60):
            state = smooth.update(0.05)
        self.assertAlmostEqual(state["brow_anger"], 1.0, delta=0.01)

        repl = FacialController(mode="replacement",
                                expression="neutral")
        repl.set_expression("angry")
        self.assertEqual(repl.update(0.016)["brow_anger"], 1.0)
        repl.set_viseme("A")
        self.assertAlmostEqual(repl.update(0.016)["jaw_drop"], 0.85,
                               places=9)

    def test_viseme_names_match_dialogue_layer(self):
        self.assertEqual(set(VISEMES),
                         {"rest", "closed", "MBP", "A", "E", "I",
                          "O", "U", "FV"})
        self.assertTrue(set(EXPRESSIONS) >= {"determined", "grief"})


if __name__ == "__main__":
    unittest.main()
