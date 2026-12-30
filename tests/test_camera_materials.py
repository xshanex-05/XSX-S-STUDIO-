"""Camera rig + material families tests (pure python, no bpy)."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from cinematography import camera_rig as CR
from cinematography import CameraState, SHOT_TYPES, frame_subject
from rendering import material_families as MF


def start():
    return CameraState.look_at((0.0, -6.0, 1.6), (0.0, 0.0, 1.2),
                               focal_mm=50.0, aperture=2.8)


class QuaternionTest(unittest.TestCase):
    def test_look_at_forward_and_basis(self):
        state = start()
        self.assertAlmostEqual(state.forward[1], 0.998, delta=0.01)
        for vec in (state.forward, state.right, state.up):
            self.assertAlmostEqual(CR.vec_len(vec), 1.0, places=6)
        self.assertAlmostEqual(CR.vec_dot(state.forward, state.right),
                               0.0, places=6)
        self.assertAlmostEqual(CR.vec_dot(state.forward, state.up),
                               0.0, places=6)
        # camera at -Y looking +Y: right is +X, up mostly +Z
        self.assertGreater(state.right[0], 0.99)
        self.assertGreater(state.up[2], 0.99)

    def test_look_at_straight_down_does_not_flip(self):
        q = CR.quat_look_at((0.0, 0.0, 5.0), (0.0, 0.0, 0.0))
        forward = CR.quat_rotate(q, (0.0, 0.0, -1.0))
        self.assertAlmostEqual(forward[2], -1.0, places=6)
        # nudging the target keeps orientation continuous
        q2 = CR.quat_look_at((0.0, 0.0, 5.0), (0.05, 0.0, 0.0),
                             reference=q)
        self.assertLess(CR.quat_angle_between(q, q2), 2.0)
        dot = sum(q[i] * q2[i] for i in range(4))
        self.assertGreater(dot, 0.0)

    def test_slerp_shortest_arc_and_sign_continuity(self):
        a = CR.quat_from_axis_angle((0, 0, 1), 170.0)
        b = CR.quat_from_axis_angle((0, 0, 1), -170.0)
        # shortest arc crosses 180, it does not sweep back through 0
        mid = CR.quat_slerp(a, b, 0.5)
        self.assertAlmostEqual(CR.quat_angle_between(a, mid), 10.0,
                               delta=0.5)
        self.assertEqual(CR.quat_slerp(a, b, 0.0), CR.quat_norm(a))
        # negated quaternion is the same rotation; slerp must not spin
        neg = tuple(-c for c in a)
        self.assertAlmostEqual(
            CR.quat_angle_between(a, CR.quat_slerp(a, neg, 0.5)),
            0.0, places=5)
        with self.assertRaises(ValueError):
            CR.quat_norm((0, 0, 0, 0))

    def test_pan_tilt_roll_directions_and_no_flip_over_180(self):
        state = start()
        left = CR.pan(state, 30.0)
        self.assertLess(left.forward[0], state.forward[0])
        up = CR.tilt(state, 20.0)
        self.assertGreater(up.forward[2], state.forward[2])
        rolled = CR.roll(state, 90.0)
        self.assertAlmostEqual(
            CR.vec_dot(rolled.forward, state.forward), 1.0, places=6)
        self.assertGreater(abs(rolled.right[2]), 0.9)
        # panning in small steps through 360 never sign-flips
        current, previous_q = state, state.quaternion
        for _ in range(72):
            current = CR.pan(current, 5.0)
            dot = sum(previous_q[i] * current.quaternion[i]
                      for i in range(4))
            self.assertGreater(dot, 0.99)
            previous_q = current.quaternion
        self.assertAlmostEqual(
            CR.vec_dot(current.forward, state.forward), 1.0, places=5)


class MoveTest(unittest.TestCase):
    def test_dolly_truck_pedestal_axes(self):
        state = start()
        closer = CR.dolly(state, 2.0)
        self.assertLess(CR.vec_len(CR.vec_sub(closer.position,
                                              state.target)),
                        CR.vec_len(CR.vec_sub(state.position,
                                              state.target)))
        right = CR.truck(state, 1.5)
        self.assertAlmostEqual(right.position[0], 1.5, delta=0.01)
        self.assertAlmostEqual(right.position[1], state.position[1],
                               delta=0.01)
        raised = CR.pedestal(state, 0.8)
        self.assertAlmostEqual(raised.position[2],
                               state.position[2] + 0.8)

    def test_crane_and_orbit_keep_subject(self):
        state = start()
        craned = CR.crane(state, 2.0)
        self.assertAlmostEqual(craned.position[2],
                               state.position[2] + 2.0)
        # still aimed at the target
        to_target = CR.vec_norm(CR.vec_sub(state.target,
                                           craned.position))
        self.assertAlmostEqual(CR.vec_dot(craned.forward, to_target),
                               1.0, places=5)
        orbited = CR.orbit(state, state.target, 90.0)
        self.assertAlmostEqual(
            CR.vec_len(CR.vec_sub(orbited.position, state.target)),
            CR.vec_len(CR.vec_sub(state.position, state.target)),
            places=6)
        self.assertGreater(orbited.position[0], 5.0)  # swung to +X side
        to_target = CR.vec_norm(CR.vec_sub(state.target,
                                           orbited.position))
        self.assertAlmostEqual(CR.vec_dot(orbited.forward, to_target),
                               1.0, places=5)

    def test_tracking_push_pull_zoom_distinctions(self):
        state = start()
        tracked = CR.track_to(state, (3.0, 0.0, 1.2))
        self.assertAlmostEqual(tracked.position[0], 3.0, places=6)
        self.assertAlmostEqual(tracked.focus_distance,
                               state.focus_distance, delta=0.01)
        pushed = CR.push_in(state, 0.5)
        self.assertAlmostEqual(pushed.focus_distance,
                               state.focus_distance / 2, delta=0.05)
        self.assertEqual(pushed.focal_mm, state.focal_mm)
        pulled = CR.pull_out(state, 0.5)
        self.assertGreater(pulled.focus_distance, state.focus_distance)
        zoomed = CR.zoom(state, 100.0)
        self.assertEqual(zoomed.position, state.position)
        self.assertLess(zoomed.horizontal_fov_deg,
                        state.horizontal_fov_deg)
        # push never passes through the subject
        self.assertGreater(CR.push_in(state, 5.0).focus_distance, 0.0)
        with self.assertRaises(ValueError):
            CR.zoom(state, 0)

    def test_sampled_moves_and_trajectory(self):
        state = start()
        move = CR.CameraMove("orbit", 60.0, duration=4.0)
        self.assertEqual(CR.sample_move(state, move, 0).position,
                         state.position)
        end = CR.sample_move(state, move, 99.0)  # holds at end
        self.assertEqual(end.position,
                         CR.orbit(state, state.target, 60.0).position)
        moves = [CR.CameraMove("dolly", 1.0, duration=2.0),
                 CR.CameraMove("pan", 20.0, duration=2.0)]
        mid = CR.sample_trajectory(state, moves, 2.0)
        self.assertAlmostEqual(
            CR.vec_len(CR.vec_sub(mid.position, state.position)), 1.0,
            delta=0.01)
        final = CR.sample_trajectory(state, moves, 10.0)
        self.assertLess(final.forward[0], state.forward[0])
        # rack focus + zoom moves
        racked = CR.sample_move(
            state, CR.CameraMove("rack_focus", 2.0, duration=2.0), 2.0)
        self.assertAlmostEqual(racked.focus_distance, 2.0)
        zoomed = CR.sample_move(
            state, CR.CameraMove("zoom", 85.0, duration=2.0), 2.0)
        self.assertAlmostEqual(zoomed.focal_mm, 85.0)
        with self.assertRaises(ValueError):
            CR.CameraMove("teleport", 1.0)
        with self.assertRaises(KeyError):
            CR.ease("bounce", 0.5)

    def test_interpolate_state_slerps_orientation(self):
        a, b = start(), CR.orbit(start(), start().target, 90.0)
        mid = CR.interpolate_state(a, b, 0.5, easing="linear")
        self.assertAlmostEqual(
            CR.quat_angle_between(a.quaternion, mid.quaternion), 45.0,
            delta=1.0)


class FocusLensShotTest(unittest.TestCase):
    def test_depth_of_field_physics(self):
        state = start()
        dof = CR.depth_of_field(state)
        self.assertLess(dof["near_m"], state.focus_distance)
        self.assertGreater(dof["far_m"], state.focus_distance)
        # stopping down deepens focus; opening up shallows it
        deep = CR.depth_of_field(
            CR.CameraState.look_at(state.position, state.target,
                                   focal_mm=50.0, aperture=11.0))
        shallow = CR.depth_of_field(
            CR.CameraState.look_at(state.position, state.target,
                                   focal_mm=50.0, aperture=1.4))
        self.assertGreater(deep["total_m"], shallow["total_m"])
        # focused at hyperfocal: far limit is infinity
        hyper = CR.depth_of_field(state)["hyperfocal_m"]
        far_state = CR.CameraState.look_at(
            (0.0, -hyper, 1.6), (0.0, 0.0, 1.2), focal_mm=50.0,
            aperture=2.8, focus_distance=hyper)
        self.assertTrue(math.isinf(
            CR.depth_of_field(far_state)["far_m"]))

    def test_lenses_and_fov_round_trip(self):
        self.assertGreater(CR.LENSES["wide_24"].horizontal_fov_deg,
                           CR.LENSES["tele_135"].horizontal_fov_deg)
        focal = CR.focal_from_fov(
            CR.LENSES["normal_50"].horizontal_fov_deg)
        self.assertAlmostEqual(focal, 50.0, delta=0.01)
        state = start().with_lens("portrait_85")
        self.assertEqual(state.focal_mm, 85.0)
        self.assertGreaterEqual(state.aperture, 1.8)
        with self.assertRaises(ValueError):
            CR.focal_from_fov(190.0)

    def test_shot_types_frame_subject(self):
        self.assertGreaterEqual(len(SHOT_TYPES), 10)
        wide = frame_subject("wide", subject_height=1.7)
        close = frame_subject("close_up", subject_height=1.7)
        self.assertGreater(
            CR.vec_len(CR.vec_sub(wide.position, wide.target)),
            CR.vec_len(CR.vec_sub(close.position, close.target)))
        self.assertEqual(close.focal_mm, 85.0)
        top = frame_subject("top_down", subject_height=1.7)
        self.assertLess(top.forward[2], -0.85)  # genuinely overhead
        for name, shot in SHOT_TYPES.items():
            self.assertIn(shot.typical_move, CR.MOVE_KINDS, name)
            framed = frame_subject(name, subject_height=0.35)
            to_target = CR.vec_norm(CR.vec_sub(framed.target,
                                               framed.position))
            self.assertAlmostEqual(
                CR.vec_dot(framed.forward, to_target), 1.0,
                places=5, msg=name)
        with self.assertRaises(KeyError):
            CR.shot_config("dutch_master")


class HandheldStopMotionTest(unittest.TestCase):
    def test_handheld_deterministic_and_smooth(self):
        state = start()
        a = CR.apply_handheld(state, 1.25, seed=7)
        self.assertEqual(a, CR.apply_handheld(state, 1.25, seed=7))
        b = CR.apply_handheld(state, 1.29, seed=7)
        # 1/24 s later the shake has barely moved (no jitter jumps)
        self.assertLess(CR.vec_len(CR.vec_sub(a.position, b.position)),
                        0.002)
        still = CR.apply_handheld(state, 1.25, seed=7, amplitude=0.0)
        self.assertEqual(still.position, state.position)
        self.assertAlmostEqual(
            CR.quat_angle_between(still.quaternion, state.quaternion),
            0.0, places=5)

    def test_stop_motion_holds_then_steps(self):
        self.assertEqual(CR.quantize_time(0.0, fps=12, hold_frames=2),
                         0.0)
        self.assertAlmostEqual(
            CR.quantize_time(0.20, fps=12, hold_frames=2), 1.0 / 6.0)
        state = start()
        moves = [CR.CameraMove("dolly", 2.0, duration=4.0)]
        held_a = CR.sample_stop_motion(state, moves, 1.01, seed=3)
        held_b = CR.sample_stop_motion(state, moves, 1.10, seed=3)
        self.assertEqual(held_a, held_b)  # same held frame, same pose
        next_frame = CR.sample_stop_motion(state, moves, 1.20, seed=3)
        self.assertNotEqual(held_a.position, next_frame.position)
        # imperfection is small: pose stays near the clean trajectory
        clean = CR.sample_trajectory(state, moves, 1.0)
        self.assertLess(
            CR.vec_len(CR.vec_sub(held_a.position, clean.position)),
            0.01)


class MaterialFamilyTest(unittest.TestCase):
    EXPECTED = {"felt", "clay", "yarn", "wood", "moss", "stone",
                "water", "glass", "metal", "skin", "fabric", "fur",
                "snow", "wet"}

    def test_all_families_present_and_plausible(self):
        self.assertEqual(set(MF.FAMILY_NAMES), self.EXPECTED)
        for name, fam in MF.FAMILIES.items():
            self.assertEqual(MF.family_errors(fam), [], name)
            self.assertLess(fam.micro_scale, fam.bump_scale, name)
            self.assertLess(fam.bump_scale, fam.displacement_scale,
                            name)

    def test_family_character(self):
        f = MF.FAMILIES
        self.assertEqual(f["metal"].metallic, 1.0)
        self.assertGreater(f["glass"].transmission, 0.9)
        self.assertGreater(f["water"].fresnel_strength, 0.9)
        self.assertGreater(f["felt"].roughness, 0.9)
        self.assertGreater(f["fur"].sheen, f["stone"].sheen)
        self.assertGreater(f["skin"].subsurface, f["wood"].subsurface)
        self.assertGreater(f["snow"].glint, f["clay"].glint)
        self.assertGreater(f["moss"].displacement_strength,
                           f["glass"].displacement_strength)
        with self.assertRaises(KeyError):
            MF.get_family("cardboard")
        with self.assertRaises(ValueError):
            MF.MaterialFamily("bad", (0, 0, 0), roughness=2.0)

    def test_blend_and_wet_variant(self):
        self.assertIs(MF.blend_families("stone", "moss", 0.0),
                      MF.FAMILIES["stone"])
        mid = MF.blend_families("stone", "moss", 0.5)
        self.assertAlmostEqual(
            mid.roughness,
            (MF.FAMILIES["stone"].roughness
             + MF.FAMILIES["moss"].roughness) / 2)
        self.assertEqual(MF.family_errors(mid), [])
        dry = MF.FAMILIES["stone"]
        self.assertIs(MF.wet_variant(dry, 0.0), dry)
        wet = MF.wet_variant(dry, 1.0)
        self.assertLess(wet.roughness, dry.roughness)
        self.assertLess(sum(wet.base_color), sum(dry.base_color))
        self.assertGreater(wet.clearcoat, dry.clearcoat)
        self.assertLess(wet.bump_strength, dry.bump_strength)
        self.assertEqual(wet.metallic, dry.metallic)
        # monotonic in wetness
        half = MF.wet_variant(dry, 0.5)
        self.assertLess(wet.roughness, half.roughness)
        self.assertLess(half.roughness, dry.roughness)

    def test_principled_params_mapping(self):
        params = MF.principled_bsdf_params("skin")
        self.assertEqual(len(params["Base Color"]), 4)
        self.assertEqual(params["Roughness"],
                         MF.FAMILIES["skin"].roughness)
        self.assertEqual(len(params["Subsurface Radius"]), 3)
        self.assertIn("_micro_scale", params)
        glass = MF.principled_bsdf_params(MF.FAMILIES["glass"])
        self.assertEqual(glass["Transmission Weight"], 1.0)
        self.assertAlmostEqual(glass["IOR"], 1.5)

    def test_light_response_behaviour(self):
        # wrap: felt still catches light past the terminator, metal
        # has no diffuse at all
        felt = MF.evaluate_light_response("felt", n_dot_l=-0.2)
        self.assertGreater(felt["diffuse"], 0.0)
        metal = MF.evaluate_light_response("metal", n_dot_l=1.0)
        self.assertEqual(metal["diffuse"], 0.0)
        self.assertGreater(metal["specular"], 0.0)
        # Fresnel: grazing water reflects far more than head-on
        head_on = MF.evaluate_light_response("water", 0.8, n_dot_v=1.0)
        grazing = MF.evaluate_light_response("water", 0.8, n_dot_v=0.05)
        self.assertGreater(grazing["fresnel"], head_on["fresnel"] * 3)
        # backlit moss glows, backlit stone barely does
        moss = MF.evaluate_light_response("moss", -0.5, backlit=1.0)
        stone = MF.evaluate_light_response("stone", -0.5, backlit=1.0)
        self.assertGreater(moss["translucency"],
                           stone["translucency"])
        # fur sheen rim at grazing angles
        fur = MF.evaluate_light_response("fur", 0.6, n_dot_v=0.1)
        self.assertGreater(fur["sheen_rim"], 0.1)


if __name__ == "__main__":
    unittest.main()
