"""Director system tests: coverage, 180-degree rule, eyeline,
match-on-action, scale progression, sampling, cut list, report.
Negative controls prove each rule actually bites.

Run:  python3 -m unittest tests.test_director -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from production.director import (Shot, ShotList, camera_side_sign,
                                 continuity_report, scale_rank,
                                 validate_shots)


def shot(id, start, end, **over):
    base = dict(subject="keeper", purpose="beat",
                scale="medium", cam_start=(0.0, -5.0, 1.6),
                target=(0.0, 0.0, 1.2), lens_mm=50.0,
                eyeline_deg=20.0, screen_side="left",
                action_phase=(0.0, 0.4))
    base.update(over)
    return Shot(id, start, end, **base)


def three_shot_film():
    """Valid 12s coverage: wide -> medium -> close-up, one subject,
    camera always at -Y (side -1), phases butt-joined."""
    return [
        shot("s1_wide", 0.0, 5.0, scale="wide", lens_mm=35.0,
             cam_start=(-2.5, -6.0, 1.8),
             cam_end=(-2.0, -5.0, 1.7),
             eyeline_deg=30.0, action_phase=(0.0, 0.4)),
        shot("s2_medium", 5.0, 9.0, scale="medium",
             cam_start=(-1.0, -4.0, 1.6),
             cam_end=(-0.6, -3.4, 1.6),
             eyeline_deg=25.0, action_phase=(0.42, 0.75)),
        shot("s3_close", 9.0, 12.0, scale="close_up",
             lens_mm=85.0, cam_start=(0.4, -2.2, 1.55),
             eyeline_deg=15.0, action_phase=(0.78, 1.0)),
    ]


class TestValidCoverage(unittest.TestCase):
    def test_three_shot_film_validates_clean(self):
        film = ShotList(three_shot_film(), 12.0)
        self.assertEqual(film.validate(), [])
        self.assertEqual(len(film), 3)
        report = film.continuity_report()
        self.assertTrue(report["ok"])
        self.assertEqual(report["coverage"]["covered_seconds"], 12.0)
        self.assertEqual(report["coverage"]["gaps"], [])
        self.assertEqual(report["axis"]["established_side"], -1)
        self.assertEqual(
            [p["rank"] for p in report["scale_progression"]],
            [1, 3, 5])

    def test_sample_mid_shot_interpolates_camera(self):
        film = ShotList(three_shot_film(), 12.0)
        mid = film.sample(2.5)  # halfway through s1's dolly
        self.assertEqual(mid.shot.id, "s1_wide")
        self.assertEqual(mid.local_time, 2.5)
        self.assertAlmostEqual(mid.fraction, 0.5)
        # smootherstep(0.5) == 0.5, so exact midpoint of the dolly
        self.assertEqual(mid.camera_position, (-2.25, -5.5, 1.75))
        self.assertAlmostEqual(mid.action_phase, 0.2)
        self.assertEqual(mid.time_to_cut, 2.5)

    def test_sample_smooth_dolly_eases_at_ends(self):
        film = ShotList(three_shot_film(), 12.0)
        early = film.sample(0.5)   # 10% in, eased fraction < 10%
        self.assertLess(early.eased_fraction, 0.1)
        self.assertGreater(early.camera_position[1], -6.0)
        self.assertLess(early.camera_position[1], -5.9)

    def test_sample_on_cut_belongs_to_incoming_shot(self):
        film = ShotList(three_shot_film(), 12.0)
        at_cut = film.sample(5.0)
        self.assertEqual(at_cut.shot.id, "s2_medium")
        self.assertEqual(at_cut.local_time, 0.0)
        self.assertEqual(at_cut.camera_position, (-1.0, -4.0, 1.6))

    def test_sample_at_duration_is_last_frame(self):
        film = ShotList(three_shot_film(), 12.0)
        last = film.sample(12.0)
        self.assertEqual(last.shot.id, "s3_close")
        self.assertEqual(last.fraction, 1.0)
        self.assertEqual(last.action_phase, 1.0)
        self.assertEqual(last.time_to_cut, 0.0)

    def test_sample_out_of_range_raises(self):
        film = ShotList(three_shot_film(), 12.0)
        for bad in (-0.1, 12.1):
            with self.assertRaises(ValueError):
                film.sample(bad)

    def test_sample_is_deterministic(self):
        film = ShotList(three_shot_film(), 12.0)
        self.assertEqual(film.sample(7.3).as_dict(),
                         film.sample(7.3).as_dict())

    def test_lens_and_target_interpolate(self):
        shots = [shot("push", 0.0, 4.0, lens_mm=35.0,
                      lens_end_mm=85.0, target=(0.0, 0.0, 1.0),
                      target_end=(0.5, 0.0, 1.4),
                      easing="linear")]
        film = ShotList(shots, 4.0)
        mid = film.sample(2.0)
        self.assertEqual(mid.lens_mm, 60.0)
        self.assertEqual(mid.target, (0.25, 0.0, 1.2))

    def test_static_shot_defaults_hold_camera(self):
        film = ShotList(three_shot_film(), 12.0)
        a, b = film.sample(9.5), film.sample(11.5)
        self.assertTrue(a.shot.is_static)
        self.assertEqual(a.camera_position, b.camera_position)

    def test_cut_list_contents(self):
        film = ShotList(three_shot_film(), 12.0)
        cuts = film.cut_list()
        self.assertEqual(len(cuts), 2)
        self.assertEqual(cuts[0]["time"], 5.0)
        self.assertEqual((cuts[0]["from_shot"], cuts[0]["to_shot"]),
                         ("s1_wide", "s2_medium"))
        self.assertAlmostEqual(cuts[0]["phase_delta"], 0.02)
        self.assertEqual(cuts[0]["scale_steps"], 2)
        self.assertEqual((cuts[0]["side_from"], cuts[0]["side_to"]),
                         (-1, -1))
        self.assertFalse(cuts[0]["axis_crossing"])

    def test_camera_state_bridge(self):
        film = ShotList(three_shot_film(), 12.0)
        state = film.sample(2.5).camera_state()
        self.assertEqual(state.position, (-2.25, -5.5, 1.75))
        self.assertEqual(state.focal_mm, 35.0)

    def test_scale_rank_order_and_unknown(self):
        self.assertLess(scale_rank("wide"), scale_rank("medium"))
        self.assertLess(scale_rank("medium"),
                        scale_rank("close_up"))
        with self.assertRaises(ValueError):
            scale_rank("drone_shot")


class TestCoverageNegativeControls(unittest.TestCase):
    def test_gap_rejected(self):
        shots = three_shot_film()
        shots[1] = shot("s2_medium", 5.5, 9.0,
                        action_phase=(0.42, 0.75))
        with self.assertRaisesRegex(ValueError, "coverage gap"):
            ShotList(shots, 12.0)

    def test_overlap_rejected(self):
        shots = three_shot_film()
        shots[1] = shot("s2_medium", 4.5, 9.0,
                        action_phase=(0.42, 0.75))
        with self.assertRaisesRegex(ValueError, "overlap"):
            ShotList(shots, 12.0)

    def test_head_and_tail_coverage_rejected(self):
        shots = three_shot_film()
        shots[0] = shot("s1_wide", 1.0, 5.0, scale="wide")
        with self.assertRaisesRegex(ValueError, "head"):
            ShotList(shots, 12.0)
        with self.assertRaisesRegex(ValueError, "does not reach"):
            ShotList(three_shot_film(), 13.0)

    def test_too_short_shot_rejected(self):
        shots = [shot("a", 0.0, 5.0, scale="wide",
                      action_phase=(0.0, 0.5)),
                 shot("flash", 5.0, 5.3, scale="medium",
                      action_phase=(0.52, 0.55)),
                 shot("b", 5.3, 10.0, scale="close_up",
                      action_phase=(0.57, 1.0))]
        with self.assertRaisesRegex(ValueError,
                                    "minimum shot length"):
            ShotList(shots, 10.0)
        # ...but an explicitly lowered floor permits it
        ShotList(shots, 10.0, min_shot_length=0.25)

    def test_duplicate_id_and_empty_list_rejected(self):
        shots = three_shot_film()
        shots[1] = shot("s1_wide", 5.0, 9.0,
                        action_phase=(0.42, 0.75))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            ShotList(shots, 12.0)
        with self.assertRaisesRegex(ValueError, "empty"):
            ShotList([], 12.0)


class TestContinuityNegativeControls(unittest.TestCase):
    def test_axis_cross_unflagged_rejected(self):
        shots = three_shot_film()
        shots[1] = shot("s2_medium", 5.0, 9.0,
                        cam_start=(-1.0, 4.0, 1.6),  # other side
                        action_phase=(0.42, 0.75))
        with self.assertRaisesRegex(ValueError, "180-degree"):
            ShotList(shots, 12.0)

    def test_axis_cross_flagged_reestablishes_side(self):
        shots = [
            shot("a", 0.0, 4.0, scale="wide",
                 action_phase=(0.0, 0.3)),
            shot("cross", 4.0, 8.0, scale="medium",
                 cam_start=(0.0, 5.0, 1.6), crosses_axis=True,
                 action_phase=(0.32, 0.6)),
            shot("b", 8.0, 12.0, scale="close_up",
                 cam_start=(0.0, 3.0, 1.6),
                 action_phase=(0.62, 1.0)),
        ]
        film = ShotList(shots, 12.0)  # new side now established
        report = film.continuity_report()
        self.assertEqual(report["axis"]["crossings"], ["cross"])
        self.assertEqual(report["axis"]["established_side"], 1)
        # crossing back without a flag now fails
        shots.append(shot("back", 12.0, 14.0, scale="medium",
                          action_phase=(1.0, 1.0)))
        with self.assertRaisesRegex(ValueError, "180-degree"):
            ShotList(shots, 14.0)

    def test_crossing_during_shot_needs_flag(self):
        moving = dict(cam_start=(0.0, -5.0, 1.6),
                      cam_end=(0.0, 5.0, 1.6))
        with self.assertRaisesRegex(ValueError, "during the shot"):
            ShotList([shot("orbit", 0.0, 6.0, **moving)], 6.0)
        ShotList([shot("orbit", 0.0, 6.0, crosses_axis=True,
                       **moving)], 6.0)

    def test_neutral_on_axis_camera_allowed(self):
        self.assertEqual(camera_side_sign((2.0, 0.0, 1.6)), 0)
        shots = [shot("a", 0.0, 4.0, scale="wide",
                      action_phase=(0.0, 0.4)),
                 shot("pov", 4.0, 8.0, scale="pov",
                      cam_start=(2.0, 0.0, 1.6),
                      screen_side="center", eyeline_deg=0.0,
                      action_phase=(0.42, 1.0))]
        film = ShotList(shots, 8.0)
        self.assertEqual(
            film.continuity_report()["axis"]["neutral_shots"],
            ["pov"])

    def test_eyeline_mismatch_rejected(self):
        # framed left but looking further left, out of frame
        with self.assertRaisesRegex(ValueError, "eyeline"):
            ShotList([shot("a", 0.0, 4.0, eyeline_deg=-30.0)], 4.0)
        # framed right must look left
        with self.assertRaisesRegex(ValueError, "eyeline"):
            ShotList([shot("a", 0.0, 4.0, screen_side="right",
                           eyeline_deg=30.0)], 4.0)
        # centred subject staring far off lens
        with self.assertRaisesRegex(ValueError, "eyeline"):
            ShotList([shot("a", 0.0, 4.0, screen_side="center",
                           eyeline_deg=60.0)], 4.0)
        # correct pairings pass
        ShotList([shot("a", 0.0, 4.0, screen_side="right",
                       eyeline_deg=-30.0)], 4.0)
        ShotList([shot("a", 0.0, 4.0, screen_side="center",
                       eyeline_deg=10.0)], 4.0)

    def test_phase_jump_rejected(self):
        shots = three_shot_film()
        shots[1] = shot("s2_medium", 5.0, 9.0,
                        action_phase=(0.9, 1.0))
        shots[2] = shot("s3_close", 9.0, 12.0, scale="close_up",
                        action_phase=(1.0, 1.0))
        with self.assertRaisesRegex(ValueError,
                                    "match-on-action"):
            ShotList(shots, 12.0)

    def test_insert_exempts_phase_eyeline_and_scale(self):
        shots = [
            shot("a", 0.0, 4.0, scale="wide",
                 action_phase=(0.0, 0.3)),
            shot("key_insert", 4.0, 6.0, scale="insert",
                 subject="brass key", is_insert=True,
                 screen_side="left", eyeline_deg=-80.0,
                 action_phase=(0.0, 0.0)),
            shot("b", 6.0, 10.0, scale="close_up",
                 action_phase=(0.85, 1.0)),
        ]
        film = ShotList(shots, 10.0)
        self.assertTrue(film.cut_list()[0]["insert"])

    def test_same_scale_same_subject_is_jump_cut(self):
        shots = [shot("a", 0.0, 4.0, action_phase=(0.0, 0.4)),
                 shot("b", 4.0, 8.0, action_phase=(0.42, 1.0))]
        with self.assertRaisesRegex(ValueError, "jump cut"):
            ShotList(shots, 8.0)
        # same scale, different subject: normal dialogue reverse
        shots[1] = shot("b", 4.0, 8.0, subject="visitor",
                        screen_side="right", eyeline_deg=-20.0,
                        action_phase=(0.0, 1.0))
        ShotList(shots, 8.0)

    def test_scale_leap_rejected(self):
        shots = [shot("a", 0.0, 4.0, scale="extreme_wide",
                      action_phase=(0.0, 0.4)),
                 shot("b", 4.0, 8.0, scale="extreme_close_up",
                      action_phase=(0.42, 1.0))]
        with self.assertRaisesRegex(ValueError, "scale leap"):
            ShotList(shots, 8.0)


class TestShotFieldsAndReport(unittest.TestCase):
    def test_shot_field_validation(self):
        with self.assertRaisesRegex(ValueError, "purpose"):
            shot("a", 0.0, 4.0, purpose="  ")
        with self.assertRaisesRegex(ValueError, "end"):
            shot("a", 4.0, 4.0)
        with self.assertRaisesRegex(ValueError, "unknown shot scale"):
            shot("a", 0.0, 4.0, scale="drone")
        with self.assertRaisesRegex(ValueError, "screen_side"):
            shot("a", 0.0, 4.0, screen_side="middle")
        with self.assertRaisesRegex(ValueError, "eyeline_deg"):
            shot("a", 0.0, 4.0, eyeline_deg=120.0)
        with self.assertRaisesRegex(ValueError, "phase_in"):
            shot("a", 0.0, 4.0, action_phase=(1.2, 1.2))
        with self.assertRaisesRegex(ValueError, "backwards"):
            shot("a", 0.0, 4.0, action_phase=(0.8, 0.2))
        with self.assertRaisesRegex(ValueError, "lens_mm"):
            shot("a", 0.0, 4.0, lens_mm=0.0)

    def test_bare_float_phase_is_held_phase(self):
        held = shot("a", 0.0, 4.0, action_phase=0.5)
        self.assertEqual(held.action_phase, (0.5, 0.5))

    def test_report_on_broken_list_without_raising(self):
        shots = three_shot_film()
        shots[1] = shot("s2_medium", 5.5, 9.0,
                        cam_start=(0.0, 4.0, 1.6),
                        action_phase=(0.9, 1.0))
        shots[2] = shot("s3_close", 9.0, 12.0, scale="close_up",
                        action_phase=(1.0, 1.0))
        report = continuity_report(shots, 12.0)
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["coverage"]["gaps"]), 1)
        self.assertEqual(report["axis"]["violations"],
                         ["s2_medium"])
        self.assertEqual(len(report["phase_jumps"]), 1)
        # non-strict construction keeps the same evidence
        film = ShotList(shots, 12.0, strict=False)
        self.assertTrue(film.validate())
        self.assertEqual(validate_shots(shots, 12.0),
                         film.validate())

    def test_timeline_rows(self):
        film = ShotList(three_shot_film(), 12.0)
        rows = film.timeline()
        self.assertEqual([r["id"] for r in rows],
                         ["s1_wide", "s2_medium", "s3_close"])
        self.assertEqual(rows[0]["duration"], 5.0)


if __name__ == "__main__":
    unittest.main()
