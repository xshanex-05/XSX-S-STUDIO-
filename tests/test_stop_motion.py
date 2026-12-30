"""Stop-motion tests: 12/15/18 profiles, ones/twos mapping
with no dropped poses, deterministic seeded imperfection,
quality profiles.

Run:  python3 -m unittest tests.test_stop_motion -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.stop_motion import (FPS_PROFILES, QUALITY_PROFILES,
                                   ImperfectionEngine,
                                   StopMotionSampler,
                                   allocate_holds,
                                   apply_imperfection,
                                   frame_schedule, hold_profile,
                                   pose_frame_ranges,
                                   pose_index_at_time,
                                   profile_for_fps, quality_profile,
                                   quantize_time)


class TestProfiles(unittest.TestCase):
    def test_named_fps_profiles(self):
        self.assertEqual(sorted(FPS_PROFILES), [12, 15, 18])
        for fps in (12, 15, 18):
            profile = profile_for_fps(fps)
            self.assertEqual(profile.pose_fps, float(fps))
            self.assertAlmostEqual(profile.pose_duration, 1 / fps)
        self.assertEqual(profile_for_fps(10).name, "custom-10")
        with self.assertRaises(ValueError):
            profile_for_fps(0)
        with self.assertRaises(ValueError):
            profile_for_fps(-12)

    def test_ones_twos_holds(self):
        twos = hold_profile(2, output_fps=24)
        self.assertEqual(twos.pose_fps, 12.0)       # classic twos
        ones = hold_profile(1, output_fps=24)
        self.assertEqual(ones.pose_fps, 24.0)
        self.assertEqual(hold_profile(2, 30).pose_fps, 15.0)
        self.assertEqual(twos.hold_frames(24), 2.0)
        self.assertAlmostEqual(
            profile_for_fps(15).hold_frames(24), 1.6)
        with self.assertRaises(ValueError):
            hold_profile(0)


class TestMapping(unittest.TestCase):
    def test_pose_index_and_quantize(self):
        self.assertEqual(pose_index_at_time(0.0, 12), 0)
        self.assertEqual(pose_index_at_time(1 / 12 - 0.001, 12), 0)
        self.assertEqual(pose_index_at_time(1 / 12, 12), 1)
        self.assertEqual(pose_index_at_time(1.0, 15), 15)
        self.assertAlmostEqual(quantize_time(0.51, 12), 0.5)
        self.assertAlmostEqual(quantize_time(0.51, "15"), 7 / 15)
        with self.assertRaises(ValueError):
            pose_index_at_time(-0.1, 12)
        with self.assertRaises(ValueError):
            pose_index_at_time(0.0, "banana")

    def test_twos_schedule_holds_pairs(self):
        schedule = frame_schedule(1.0, 12, output_fps=24)
        self.assertEqual(len(schedule), 24)
        self.assertEqual([m.pose_index for m in schedule],
                         [i // 2 for i in range(24)])
        self.assertAlmostEqual(schedule[2].pose_time, 1 / 12)
        self.assertAlmostEqual(schedule[2].output_time, 2 / 24)

    def test_ones_schedule_every_frame_new_pose(self):
        schedule = frame_schedule(0.5, hold_profile(1, 24),
                                  output_fps=24)
        self.assertEqual([m.pose_index for m in schedule],
                         list(range(12)))

    def test_no_dropped_poses_any_profile(self):
        for fps in (12, 15, 18):
            for output in (24, 25, 30, 60):
                schedule = frame_schedule(2.0, fps,
                                          output_fps=output)
                poses = [m.pose_index for m in schedule]
                # advances by at most one: nothing skipped
                steps = [poses[i + 1] - poses[i]
                         for i in range(len(poses) - 1)]
                self.assertTrue(all(s in (0, 1) for s in steps),
                                (fps, output))
                # every authored pose in the window appears
                self.assertEqual(set(poses),
                                 set(range(fps * 2)), (fps, output))

    def test_15_into_24_alternates_holds(self):
        ranges = pose_frame_ranges(15, 15, output_fps=24)
        holds = [count for _, _, count in ranges]
        self.assertEqual(sum(holds), 24)
        self.assertTrue(all(h in (1, 2) for h in holds))
        self.assertEqual(len(ranges), 15)           # none dropped

    def test_output_below_pose_rate_refused(self):
        with self.assertRaises(ValueError):
            frame_schedule(1.0, 18, output_fps=12)
        with self.assertRaises(ValueError):
            StopMotionSampler(lambda t: {}, profile=18,
                              output_fps=12)

    def test_allocate_holds(self):
        self.assertEqual(allocate_holds(12, 24), [2] * 12)
        holds = allocate_holds(15, 24)
        self.assertEqual(sum(holds), 24)
        self.assertTrue(all(h in (1, 2) for h in holds))
        self.assertEqual(allocate_holds(10, 10), [1] * 10)
        with self.assertRaises(ValueError):
            allocate_holds(24, 12)                  # would drop


class TestImperfection(unittest.TestCase):
    def test_deterministic_per_project_shot_pose(self):
        a = ImperfectionEngine("xsx", "shot-01", "classic")
        b = ImperfectionEngine("xsx", "shot-01", "classic")
        for pose in range(30):
            self.assertEqual(a.for_pose(pose), b.for_pose(pose))
        # different shot or project re-rolls
        other_shot = ImperfectionEngine("xsx", "shot-02", "classic")
        other_proj = ImperfectionEngine("other", "shot-01",
                                        "classic")
        self.assertNotEqual(
            [a.for_pose(i).dx for i in range(10)],
            [other_shot.for_pose(i).dx for i in range(10)])
        self.assertNotEqual(
            [a.for_pose(i).dx for i in range(10)],
            [other_proj.for_pose(i).dx for i in range(10)])
        # consecutive poses differ (the boil) but stay bounded
        dxs = [a.for_pose(i).dx for i in range(60)]
        self.assertGreater(len({round(v, 6) for v in dxs}), 50)
        q = QUALITY_PROFILES["classic"]
        self.assertTrue(all(abs(v) <= q.position for v in dxs))

    def test_quality_profiles_scale_amplitude(self):
        classic = ImperfectionEngine(quality="classic")
        refined = ImperfectionEngine(quality="refined")
        hybrid = ImperfectionEngine(quality="hybrid")
        for engine in (classic, refined, hybrid):
            q = engine.quality
            for i in range(40):
                imp = engine.for_pose(i)
                self.assertLessEqual(abs(imp.dx), q.position)
                self.assertLessEqual(abs(imp.rotation_deg),
                                     q.rotation)
                self.assertLessEqual(abs(imp.exposure - 1),
                                     q.exposure)
                self.assertLessEqual(abs(imp.scale - 1), q.scale)
        # classic wanders more than refined on the same seed
        spread = lambda e: max(abs(e.for_pose(i).dx)
                               for i in range(60))
        self.assertGreater(spread(classic), spread(refined))
        # hybrid: secondary looser than face, per group scale
        imp = hybrid.for_pose(3, channels=["coat_hem_sway",
                                           "face.blink"])
        self.assertIn("coat_hem_sway", imp.channel_offsets)
        self.assertGreater(
            hybrid.quality.group_scale["secondary"],
            hybrid.quality.group_scale["face"])
        with self.assertRaises(ValueError):
            quality_profile("wobbly")

    def test_scale_zero_is_clean_and_validation(self):
        clean = ImperfectionEngine(quality="classic", scale=0)
        imp = clean.for_pose(5, channels=["arm_r_raise"])
        self.assertEqual((imp.dx, imp.dy, imp.rotation_deg),
                         (0.0, 0.0, 0.0))
        self.assertEqual((imp.scale, imp.exposure), (1.0, 1.0))
        self.assertEqual(imp.channel_offsets["arm_r_raise"], 0.0)
        with self.assertRaises(ValueError):
            ImperfectionEngine(scale=-1)
        with self.assertRaises(ValueError):
            ImperfectionEngine().for_pose(-1)
        with self.assertRaises(TypeError):
            ImperfectionEngine(project="")

    def test_channel_offsets_apply_without_mutating(self):
        engine = ImperfectionEngine(quality="classic")
        pose = {"arm_r_raise": 90.0, "pos": (1.0, 2.0)}
        imp = engine.for_pose(2, channels=pose.keys())
        out = apply_imperfection(pose, imp)
        self.assertAlmostEqual(
            out["arm_r_raise"],
            90.0 + imp.channel_offsets["arm_r_raise"])
        self.assertEqual(out["pos"], (1.0, 2.0))    # tuples skipped
        self.assertEqual(pose["arm_r_raise"], 90.0)  # unmutated

    def test_timing_jitter_stays_in_pose(self):
        engine = ImperfectionEngine(quality="classic", scale=50)
        for pose in range(20):
            t = engine.jittered_pose_time(pose, 12)
            self.assertEqual(pose_index_at_time(t, 12), pose)


class TestSampler(unittest.TestCase):
    def test_held_frames_identical(self):
        calls = []

        def pose_fn(t):
            calls.append(t)
            return {"arm_r_raise": t * 100.0, "face.blink": 0.0}

        sampler = StopMotionSampler(
            pose_fn, profile=12, output_fps=24,
            imperfection=ImperfectionEngine("xsx", "s1", "hybrid"))
        pose_a, imp_a, idx_a = sampler.sample_frame(4)
        pose_b, imp_b, idx_b = sampler.sample_frame(5)
        self.assertEqual(idx_a, idx_b)              # same hold
        self.assertEqual(pose_a, pose_b)            # identical
        self.assertEqual(imp_a, imp_b)
        pose_c, _, idx_c = sampler.sample_frame(6)
        self.assertEqual(idx_c, idx_a + 1)
        self.assertNotEqual(pose_a["arm_r_raise"],
                            pose_c["arm_r_raise"])

    def test_sample_time_quantizes(self):
        sampler = StopMotionSampler(lambda t: {"x": t}, profile=15,
                                    output_fps=24)
        pose, imp, idx = sampler.sample_time(0.51)
        self.assertEqual(idx, 7)
        self.assertAlmostEqual(pose["x"], 7 / 15)
        self.assertIsNone(imp)
        schedule = sampler.schedule(1.0)
        self.assertEqual(len(schedule), 24)
        self.assertEqual({m.pose_index for m in schedule},
                         set(range(15)))


if __name__ == "__main__":
    unittest.main()
