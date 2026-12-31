"""Blender adapter integration tests (pure python, no bpy).

The adapters connect every pure-python system -- curves, clip
engine, character motion, IK, hand, facial, stop motion, cloth,
hair, environment/weather, VFX, lighting, camera -- to stable
Blender-safe contracts.  These tests prove the composition, not
just the pieces: clip -> pose -> hand IK -> prop event -> seated
grip, deterministic cloth/hair/weather bakes, lighting timeline,
camera transform, and a full ShotSampler frame.

Run:  python3 -m unittest tests.test_adapter_integration -v
"""
import ast
import json
import math
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.character_motion import character_motion_at
from animation.clip_engine import (
    Clip, ClipEngine, ClipInstance, Marker, Track)
from animation.curves import ScalarCurve
from animation.ik import FootTarget, HandTarget
from animation.stop_motion import ImperfectionEngine, StopMotionSampler
from blender.adapters import (
    ShotSampler, SpaceMapping, Transform, channels_to_shape_keys,
    cloth_bake_frames, cloth_frame_at, curve_to_fcurve_points,
    easing_to_blender_interp, facial_contract_at, fit_grip_contract,
    frame_timing, grip_contract, grip_from_event, hair_frame_at,
    layer_contracts, lighting_contract_at, motion_state_to_frame,
    pose_to_frame, pose_to_transform_dict, props_to_contracts,
    sample_camera_stop_motion, sample_camera_trajectory,
    sample_clip_frame, sample_stop_motion_frame,
    sample_weather_particles, shot_camera_contract,
    solve_foot_target, solve_hand_target, transform_dict_to_pose,
    weather_contract_at, weather_emitter_preset)
from blender.adapters import apply as adapter_apply
from blender.adapters.contracts import quat_look_at, quat_rotate
from cinematography.camera_rig import (
    CameraMove, CameraState, quat_look_at as rig_look_at)
from environment import default_stack, forest
from environment.weather import WeatherSystem, profile_names
from physics.cloth_profiles import ClothSim
from physics.hair_system import detective_hair

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPPING = SpaceMapping(scale=0.25, ground_y=7.25)
PROP_CENTER = (0.0, 0.9, 0.4)
PROP_RADIUS = 0.125


def reach_clip():
    return Clip("reach", tracks=[
        Track("hand_r.location_2d",
              [(0.0, (0.2, 2.8), "smooth"),
               (0.5, (0.9, 2.2), "smooth"),
               (1.0, (0.9, 2.2))]),
        Track("grip_amount",
              [(0.0, 0.0, "linear"), (0.5, 0.8, "linear"),
               (1.0, 0.8)]),
    ], events=[Marker(0.5, "prop_grab",
                      {"prop": "lantern",
                       "prop_center": PROP_CENTER,
                       "prop_radius": PROP_RADIUS, "side": "R"})],
        duration=1.0)


def reach_engine():
    engine = ClipEngine()
    engine.add(ClipInstance(reach_clip()))
    return engine


def scarf_bake():
    sim = ClothSim.chain([(0.12 * i, 0.0) for i in range(9)],
                         profile="scarf", wind=(0.6, 0.0))
    return sim.bake(1.0, fps=24.0)


class TestImportSafety(unittest.TestCase):
    def test_package_import_never_imports_bpy(self):
        code = ("import sys; import blender.adapters; "
                "import blender.adapters.apply; "
                "assert 'bpy' not in sys.modules, 'bpy imported'; "
                "assert 'mathutils' not in sys.modules; "
                "print('IMPORT_SAFE')")
        result = subprocess.run([sys.executable, "-c", code],
                                cwd=ROOT, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("IMPORT_SAFE", result.stdout)

    def test_no_top_level_bpy_import_in_package(self):
        package = os.path.join(ROOT, "blender", "adapters")
        for name in sorted(os.listdir(package)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(package, name)) as handle:
                tree = ast.parse(handle.read())
            for node in tree.body:
                if isinstance(node, ast.Import):
                    modules = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                for module in modules:
                    self.assertNotIn(
                        module.split(".")[0], ("bpy", "mathutils"),
                        "%s imports %s at top level" % (name, module))

    def test_require_bpy_fails_clearly_outside_blender(self):
        if adapter_apply.bpy_available():
            self.skipTest("running inside Blender")
        with self.assertRaises(RuntimeError):
            adapter_apply.require_bpy()


class TestContractsAndSpace(unittest.TestCase):
    def test_body_space_mapping_and_inverse(self):
        # feet on the ground plane, head high, near side toward
        # the camera at -Y
        self.assertEqual(MAPPING.point2d((0.0, 7.25)), (0.0, 0.0, 0.0))
        head = MAPPING.point2d((0.0, 0.25), lateral=0.16)
        self.assertAlmostEqual(head[2], 1.75)
        self.assertLess(head[1], 0.0)
        body = MAPPING.inverse2d(MAPPING.point3d((1.2, 3.4, -0.2)))
        for got, want in zip(body, (1.2, 3.4, -0.2)):
            self.assertAlmostEqual(got, want, places=9)

    def test_look_at_matches_camera_rig(self):
        for pos, target in (((0, -6, 1.6), (0, 0, 1.2)),
                            ((3, -4, 2), (0, 0, 1)),
                            ((0, -6, 5), (0, 0, 0))):
            mine = quat_look_at(pos, target)
            theirs = rig_look_at(pos, target)
            dot = abs(sum(a * b for a, b in zip(mine, theirs)))
            self.assertAlmostEqual(dot, 1.0, places=9)
            forward = quat_rotate(mine, (0.0, 0.0, -1.0))
            want = tuple(t - p for t, p in zip(target, pos))
            norm = math.sqrt(sum(c * c for c in want))
            for got, expected in zip(forward,
                                     (c / norm for c in want)):
                self.assertAlmostEqual(got, expected, places=9)

    def test_transform_dict_round_trip_and_validation(self):
        transform = Transform("prop", (1, 2, 3), (1, 0, 0, 0),
                              scale=2.0, frame=7, time=0.25)
        self.assertEqual(Transform.from_dict(transform.to_dict()),
                         transform)
        json.dumps(transform.to_dict())
        with self.assertRaises(ValueError):
            Transform("bad", (float("nan"), 0, 0))
        with self.assertRaises(ValueError):
            Transform("bad", (0, 0, 0), (0, 0, 0, 0))


class TestPoseAndClip(unittest.TestCase):
    def test_channel_routing_scalars_never_dropped(self):
        pose = {
            "hand_r.location_2d": (0.9, 2.2),
            "hand_r.rotation_euler_deg": (0.0, 0.0, 90.0),
            "coat.scale": 1.2,
            "grip_amount": 0.8,
            "mystery_vec": (1.0, 2.0, 3.0),
        }
        frame = pose_to_frame(pose, 0.5, frame=12, mapping=MAPPING)
        transforms = frame.transform_dict()
        self.assertEqual(set(transforms), {"hand_r", "coat"})
        self.assertAlmostEqual(transforms["hand_r"].location[0], 0.225)
        self.assertAlmostEqual(transforms["hand_r"].location[2], 1.2625)
        scalars = frame.scalar_dict()
        self.assertEqual(scalars["grip_amount"], 0.8)
        self.assertEqual(scalars["mystery_vec[2]"], 3.0)
        json.dumps(frame.to_dict())

    def test_channel_map_and_base_merge(self):
        base = {"Arm.R": Transform("Arm.R", (0.1, 0.0, 1.4))}
        transforms = pose_to_transform_dict(
            {"arm_raise": (0.0, 0.0, 45.0)}, base=base,
            channel_map={"arm_raise": ("Arm.R",
                                       "rotation_euler_deg")})
        self.assertEqual(transforms["Arm.R"].location, (0.1, 0.0, 1.4))
        self.assertNotEqual(
            transforms["Arm.R"].rotation_quaternion, (1, 0, 0, 0))
        pose = transform_dict_to_pose(transforms)
        self.assertIn("Arm.R.location", pose)
        self.assertIn("Arm.R.rotation_quat", pose)

    def test_curve_and_easing_to_fcurve(self):
        curve = ScalarCurve([(0.0, 0.0, "linear"),
                             (0.5, 1.0, "stepped"),
                             (1.0, 0.0)])
        points = curve_to_fcurve_points(curve, fps=24.0)
        self.assertEqual(points[0], (0, 0.0, "LINEAR"))
        self.assertEqual(points[1], (12, 1.0, "CONSTANT"))
        self.assertEqual(easing_to_blender_interp("ease_out_back"),
                         "BACK")
        self.assertEqual(easing_to_blender_interp("smootherstep"),
                         "BEZIER")

    def test_clip_frame_event_interval(self):
        engine = reach_engine()
        frame = sample_clip_frame(engine, 0.5, event_until=0.5 + 1 / 24,
                                  mapping=MAPPING)
        self.assertEqual(frame.frame, 12)
        self.assertEqual([e.name for e in frame.events], ["prop_grab"])
        self.assertEqual(frame.events[0].clip, "reach")
        self.assertEqual(frame.scalar_dict()["grip_amount"], 0.8)
        # half-open chaining [previous, time): the event at 0.5
        # fires in the interval starting at 0.5, exactly once
        later = sample_clip_frame(engine, 0.75, previous_time=0.5,
                                  mapping=MAPPING)
        self.assertEqual([e.name for e in later.events],
                         ["prop_grab"])
        after = sample_clip_frame(engine, 1.0, previous_time=0.75,
                                  mapping=MAPPING)
        self.assertEqual(after.events, ())


class TestMotionAndStopMotion(unittest.TestCase):
    def test_character_motion_frame(self):
        frame = motion_state_to_frame(character_motion_at(0.25), 0.5,
                                      frame=12, mapping=MAPPING)
        transforms = frame.transform_dict()
        for name in ("hip", "head", "foot_near", "foot_far",
                     "hand_near", "com"):
            self.assertIn(name, transforms)
        # near foot toward camera (-Y), far foot away: no collapse
        self.assertLess(transforms["foot_near"].location[1],
                        transforms["foot_far"].location[1])
        scalars = frame.scalar_dict()
        self.assertAlmostEqual(
            scalars["weight_near"] + scalars["weight_far"], 1.0,
            places=6)
        self.assertIn("secondary_scarf_flutter", scalars)

    def test_frame_timing_holds(self):
        timings = [frame_timing(i, 12, 24) for i in range(5)]
        self.assertEqual([t.pose_index for t in timings],
                         [0, 0, 1, 1, 2])
        self.assertTrue(timings[0].is_first_of_hold)
        self.assertFalse(timings[1].is_first_of_hold)
        self.assertEqual(timings[3].first_frame_of_hold, 2)
        # 15 poses into 24 fps: no pose dropped, holds alternate
        poses = [frame_timing(i, 15, 24).pose_index
                 for i in range(24)]
        self.assertEqual(sorted(set(poses)), list(range(15)))

    def test_stop_motion_sampler_holds_and_imperfection(self):
        engine = reach_engine()
        sampler = StopMotionSampler(
            lambda t: engine.sample(t), profile=12, output_fps=24,
            imperfection=ImperfectionEngine(project="test",
                                            shot="reach"))
        first = sample_stop_motion_frame(sampler, 12, mapping=MAPPING)
        held = sample_stop_motion_frame(sampler, 13, mapping=MAPPING)
        pose_a, timing_a, reg_a, exposure_a = first
        pose_b, timing_b, reg_b, _ = held
        self.assertEqual(timing_a.pose_index, timing_b.pose_index)
        loc_a = pose_a.transform_dict()["hand_r"].location
        loc_b = pose_b.transform_dict()["hand_r"].location
        self.assertEqual(loc_a, loc_b)      # identical inside hold
        self.assertIsNotNone(reg_a)
        self.assertEqual(reg_a.location, reg_b.location)
        self.assertGreater(exposure_a, 0.9)
        # deterministic: a fresh engine reproduces the registration
        again = sample_stop_motion_frame(
            StopMotionSampler(
                lambda t: engine.sample(t), profile=12,
                output_fps=24,
                imperfection=ImperfectionEngine(project="test",
                                                shot="reach")),
            12, mapping=MAPPING)
        self.assertEqual(again[2], reg_a)


class TestIKHandProp(unittest.TestCase):
    def test_clip_pose_hand_ik_prop_event_chain(self):
        engine = reach_engine()
        frame = sample_clip_frame(engine, 0.5, event_until=0.5 + 1 / 24,
                                  mapping=MAPPING)
        hand_transform = frame.transform_dict()["hand_r"]
        ik = solve_hand_target(
            (0.2, 1.6),
            HandTarget((0.9, 2.2), orientation=(10.0, 0.0, 0.0)),
            1.12, 1.04, name="hand_r_ik", mapping=MAPPING,
            frame=frame.frame, time=frame.time)
        self.assertTrue(ik.reached)
        self.assertFalse(ik.limited)
        self.assertAlmostEqual(ik.error, 0.0, places=9)
        # IK end lands exactly where the clip posed the hand
        for got, want in zip(ik.end, hand_transform.location):
            self.assertAlmostEqual(got, want, places=9)
        self.assertEqual(ik.pitch_deg, 10.0)
        # the prop event seats the fingers geometrically
        grip = grip_from_event(frame.events[0])
        self.assertIsNotNone(grip)
        self.assertTrue(grip.holding)
        self.assertEqual(grip.prop_verdict, "contact")
        self.assertGreaterEqual(grip.prop_contact_count, 4)
        self.assertGreater(grip.prop_wrap_deg, 60.0)
        rotations = grip.joint_rotations_rad()
        self.assertIn("finger_index_base.R", rotations)
        self.assertIn("thumb_tip.R", rotations)
        self.assertGreater(rotations["finger_middle_mid.R"][0], 1.0)

    def test_grip_without_prop_is_not_holding(self):
        grip = grip_contract(1.0)
        self.assertFalse(grip.holding)
        self.assertEqual(grip.prop_verdict, "")
        # crushing a fist through a fat prop must not read as held
        crush = grip_contract(1.0, prop_center=(0.0, 1.0, 0.35),
                              prop_radius=0.3)
        self.assertEqual(crush.prop_verdict, "penetrating")
        self.assertFalse(crush.holding)
        fitted = fit_grip_contract(PROP_CENTER, PROP_RADIUS)
        self.assertTrue(fitted.holding)
        self.assertLess(fitted.grip, 1.0)

    def test_foot_ik_and_unreachable_target(self):
        foot = solve_foot_target(
            (0.0, 3.38), FootTarget((0.5, 6.94), pitch_deg=5.0),
            1.82, 1.84, mapping=MAPPING)
        self.assertTrue(foot.reached)
        self.assertEqual(foot.pitch_deg, 5.0)
        self.assertAlmostEqual(foot.end[2],
                               MAPPING.point2d((0.5, 6.94))[2])
        far = solve_hand_target((0.0, 0.0), (10.0, 0.0), 1.0, 1.0,
                                mapping=MAPPING)
        self.assertFalse(far.reached)
        self.assertTrue(far.limited)
        self.assertGreater(far.error, 1.0)


class TestFacial(unittest.TestCase):
    def test_shape_keys_split_signed_channels(self):
        keys = channels_to_shape_keys(
            {"smile": -0.4, "brow_raise": -0.3, "lid_open": 0.25,
             "gaze_x": -0.6, "jaw_drop": 0.5})
        self.assertAlmostEqual(keys["face_frown"], 0.4)
        self.assertEqual(keys["face_smile"], 0.0)
        self.assertAlmostEqual(keys["face_brow_lower"], 0.3)
        self.assertAlmostEqual(keys["face_lid_close"], 0.75)
        self.assertAlmostEqual(keys["face_gaze_left"], 0.6)
        for value in keys.values():
            self.assertTrue(0.0 <= value <= 1.0)

    def test_replacement_parts_from_performance(self):
        contract = facial_contract_at(
            0.5, expression="determined",
            viseme_keys=[(0.0, "rest"), (0.4, "A")],
            mode="replacement", blink=False)
        self.assertEqual(contract.mouth_part, "mouth_viseme_a")
        self.assertEqual(contract.brow_part, "brow_angry")
        self.assertEqual(contract.eye_part, "eyes_open")
        self.assertEqual(contract.gaze_part, "gaze_right")
        self.assertIn("mouth_viseme_a", contract.replacement_key)
        self.assertEqual(contract.shape_key_dict()["face_jaw_drop"],
                         0.85)
        json.dumps(contract.to_dict())
        # dead zone: a mild expression keeps neutral pieces
        calm = facial_contract_at(0.0, expression="calm",
                                  mode="replacement", blink=False,
                                  saccades=False)
        self.assertEqual(calm.brow_part, "brow_neutral")
        self.assertEqual(calm.mouth_part, "mouth_rest")


class TestClothHair(unittest.TestCase):
    def test_cloth_bake_deterministic_and_held(self):
        bake_a, bake_b = scarf_bake(), scarf_bake()
        frame_a = cloth_frame_at(bake_a, 0.5, mapping=MAPPING,
                                 pinned=(0,))
        frame_b = cloth_frame_at(bake_b, 0.5, mapping=MAPPING,
                                 pinned=(0,))
        self.assertEqual(frame_a, frame_b)   # bit-for-bit replay
        self.assertEqual(frame_a.profile, "scarf")
        self.assertTrue(frame_a.pinned[0])
        self.assertFalse(any(frame_a.pinned[1:]))
        self.assertEqual(len(frame_a.points), 9)
        # held sampling: both output frames of a twos hold agree
        held_a = cloth_frame_at(bake_a, 12 / 24, mapping=MAPPING,
                                held=True)
        held_b = cloth_frame_at(bake_a, 13 / 24, mapping=MAPPING,
                                held=True)
        self.assertEqual(held_a.points, held_b.points)
        # the free end actually moved under wind/gravity
        frames = cloth_bake_frames(bake_a, mapping=MAPPING)
        self.assertEqual(len(frames), 25)
        self.assertNotEqual(frames[0].points[-1],
                            frames[-1].points[-1])
        json.dumps(frame_a.to_dict())

    def test_hair_bake_groups_deterministic_held(self):
        bake_a = detective_hair(mode="held",
                                wind=(0.4, 0.0)).bake(0.5, fps=24.0)
        bake_b = detective_hair(mode="held",
                                wind=(0.4, 0.0)).bake(0.5, fps=24.0)
        frame_a = hair_frame_at(bake_a, 0.25, mapping=MAPPING)
        frame_b = hair_frame_at(bake_b, 0.25, mapping=MAPPING)
        self.assertEqual(frame_a, frame_b)
        self.assertEqual(frame_a.mode, "held")
        self.assertEqual(set(frame_a.group_dict()),
                         {"fringe", "left-fall", "right-fall"})
        self.assertEqual(frame_a.strand_count, 13)
        for strands in frame_a.group_dict().values():
            for strand in strands:
                self.assertGreaterEqual(len(strand), 5)
                # roots sit above tips in Blender Z
                self.assertGreater(strand[0][2], strand[-1][2])
        held = hair_frame_at(bake_a, 1 / 24, mapping=MAPPING,
                             held=True)
        first = hair_frame_at(bake_a, 0.0, mapping=MAPPING,
                              held=True)
        self.assertEqual(held.groups, first.groups)


class TestWeatherParticlesEnvironment(unittest.TestCase):
    def test_weather_contract_units(self):
        weather = WeatherSystem("storm", seed=5)
        contract = weather_contract_at(weather, 1.0, mapping=MAPPING)
        self.assertEqual(contract.profile, "storm")
        self.assertEqual(contract.particle, "rain")
        self.assertGreater(contract.emission_rate, 0.0)
        for colour in (contract.colour, contract.fog_colour):
            for component in colour:
                self.assertTrue(0.0 <= component <= 1.0)
        # wind is a Blender vector: storm blows +X, slight -Z
        self.assertGreater(contract.wind[0], 0.0)
        self.assertEqual(contract.wind[1], 0.0)
        # every weather particle kind resolves to a vfx preset
        for name in profile_names():
            sample = WeatherSystem(name, seed=1).sample(0.0)
            self.assertIsNotNone(
                weather_emitter_preset(sample["particle"]), name)

    def test_weather_particles_deterministic_and_growing(self):
        frames_a, weather_a = sample_weather_particles(
            WeatherSystem("storm", seed=5), 1.0, fps=24.0, seed=3,
            mapping=MAPPING)
        frames_b, _ = sample_weather_particles(
            WeatherSystem("storm", seed=5), 1.0, fps=24.0, seed=3,
            mapping=MAPPING)
        self.assertEqual(frames_a, frames_b)
        self.assertEqual(len(frames_a), 25)
        self.assertEqual(len(frames_a[0]), 0)
        self.assertGreater(len(frames_a[-1]), 100)
        self.assertEqual(len(weather_a), 25)
        particle = frames_a[-1].particles[0]
        self.assertTrue(0.0 <= particle.opacity <= 1.0)
        self.assertEqual(len(particle.colour), 4)
        json.dumps(frames_a[-1].to_dict())

    def test_layers_and_props(self):
        layers = layer_contracts(default_stack(), camera_x=1.0)
        self.assertEqual(layers[0].name, "sky")       # far first
        self.assertEqual(layers[-1].name, "foreground")
        by_name = {layer.name: layer for layer in layers}
        self.assertGreater(by_name["sky"].location_y, 0.0)
        self.assertLess(by_name["foreground"].location_y, 0.0)
        self.assertEqual(by_name["character"].parallax_factor, 1.0)
        props_a = props_to_contracts(forest(seed=7, trees=6))
        props_b = props_to_contracts(forest(seed=7, trees=6))
        self.assertEqual(props_a, props_b)
        self.assertTrue(all(p.transform.name for p in props_a))
        for prop in props_a:
            for component in prop.colour:
                self.assertTrue(0.0 <= component <= 1.0)


class TestLightingCamera(unittest.TestCase):
    TIMELINE = [(0.0, "dawn"), (2.6, "golden"), (5.2, "dusk"),
                (8.0, "moon_night")]

    def test_lighting_timeline_contract(self):
        dawn = lighting_contract_at(self.TIMELINE, 0.0)
        golden = lighting_contract_at(self.TIMELINE, 2.6)
        night = lighting_contract_at(self.TIMELINE, 99.0)
        self.assertEqual(len(dawn.sky), 4)
        self.assertEqual(set(dawn.light_dict()),
                         {"light_key", "light_rim", "light_fill",
                          "light_bounce"})
        self.assertAlmostEqual(
            golden.light_dict()["light_key"].energy, 300.0)
        self.assertGreater(night.stars, dawn.stars)
        self.assertGreater(night.practical, dawn.practical)
        # rig lights aim at the subject: -Z toward target
        key = dawn.light_dict()["light_key"]
        forward = quat_rotate(key.rotation_quaternion,
                              (0.0, 0.0, -1.0))
        want = tuple(t - p for t, p in zip(key.target, key.location))
        norm = math.sqrt(sum(c * c for c in want))
        dot = sum(f * w / norm for f, w in zip(forward, want))
        self.assertAlmostEqual(dot, 1.0, places=9)
        json.dumps(dawn.to_dict())
        with self.assertRaises(ValueError):
            lighting_contract_at([(0.0, "nope")], 0.0)

    def test_weather_modulates_lighting(self):
        weather = weather_contract_at(WeatherSystem("storm", seed=5),
                                      1.0, mapping=MAPPING)
        plain = lighting_contract_at(self.TIMELINE, 1.0)
        stormy = lighting_contract_at(self.TIMELINE, 1.0,
                                      weather=weather)
        self.assertLess(stormy.sky_strength, plain.sky_strength)
        self.assertGreaterEqual(stormy.fog_density,
                                plain.fog_density)
        self.assertLess(stormy.light_dict()["light_key"].energy,
                        plain.light_dict()["light_key"].energy)

    def test_camera_transform_trajectory_and_holds(self):
        state = CameraState.look_at((0.0, -6.0, 1.6), (0.0, 0.0, 1.2),
                                    focal_mm=44.0, aperture=2.8)
        moves = [CameraMove("push_in", 0.3, duration=2.0)]
        start = sample_camera_trajectory(state, moves, 0.0)
        end = sample_camera_trajectory(state, moves, 2.0)
        self.assertEqual(start.lens_mm, 44.0)
        self.assertLess(abs(end.location[1]), abs(start.location[1]))
        # forward points at the target, +Y-ish on the set
        self.assertGreater(start.forward[1], 0.9)
        self.assertAlmostEqual(
            math.sqrt(sum(c * c for c in start.forward)), 1.0,
            places=9)
        # held camera: identical inside a pose hold, moves after
        held_a = sample_camera_stop_motion(state, moves, 12 / 24,
                                           pose_fps=12.0,
                                           hold_frames=1)
        held_b = sample_camera_stop_motion(state, moves, 13 / 24,
                                           pose_fps=12.0,
                                           hold_frames=1)
        self.assertEqual(held_a.location, held_b.location)
        self.assertEqual(held_a.rotation_quaternion,
                         held_b.rotation_quaternion)
        shot = shot_camera_contract("medium", subject_height=1.75)
        self.assertEqual(shot.lens_mm, 50.0)
        self.assertLess(shot.location[1], 0.0)
        json.dumps(shot.to_dict())


class FakeObject:
    def __init__(self, name="obj"):
        self.name = name
        self.location = None
        self.rotation_quaternion = None
        self.rotation_euler = None
        self.rotation_mode = "XYZ"
        self.scale = None
        self.hide_viewport = False
        self.hide_render = False
        self.data = None
        self.keyframes = []

    def keyframe_insert(self, data_path, frame=None):
        self.keyframes.append((data_path, frame))


class TestApplyDuckTyped(unittest.TestCase):
    def test_apply_pose_hand_facial(self):
        frame = pose_to_frame({"hand_r.location_2d": (0.9, 2.2)},
                              0.5, frame=12, mapping=MAPPING)
        obj = FakeObject("hand_r")
        applied, missing = adapter_apply.apply_pose_frame(
            {"hand_r": obj}, frame, keyframe=True)
        self.assertEqual(applied, ("hand_r",))
        self.assertEqual(missing, ())
        self.assertEqual(obj.rotation_mode, "QUATERNION")
        self.assertIn(("location", 12), obj.keyframes)
        with self.assertRaises(KeyError):
            adapter_apply.apply_pose_frame({}, frame)

        grip = fit_grip_contract(PROP_CENTER, PROP_RADIUS)
        bones = {name: FakeObject(name)
                 for name in grip.joint_rotations_rad()}
        applied, missing = adapter_apply.apply_hand_grip(bones, grip)
        self.assertEqual(missing, ())
        self.assertEqual(len(applied), len(bones))

        facial = facial_contract_at(0.5, expression="determined",
                                    mode="replacement", blink=False)

        class Block:
            value = None

            def keyframe_insert(self, path, frame=None):
                pass

        blocks = {name: Block() for name in facial.shape_key_dict()}

        class ShapeKeys:
            key_blocks = blocks

        class Data:
            shape_keys = ShapeKeys()

        face = FakeObject("face")
        face.data = Data()
        parts = {name: FakeObject(name) for name in
                 facial.visible_parts() + ("mouth_open", "eyes_wide")}
        applied, missing, shown = adapter_apply.apply_facial(
            face, facial, parts=parts)
        self.assertEqual(missing, ())
        self.assertEqual(set(shown), set(facial.visible_parts()))
        self.assertTrue(parts["mouth_open"].hide_render)
        self.assertFalse(parts[facial.mouth_part].hide_render)

    def test_apply_points_hair_camera_lighting_particles(self):
        bake = scarf_bake()
        cloth = cloth_frame_at(bake, 0.5, mapping=MAPPING)

        class Vertex:
            co = None

        class Mesh:
            vertices = [Vertex() for _ in cloth.points]

            def update(self):
                pass

        mesh = Mesh()
        self.assertEqual(adapter_apply.apply_point_frame(mesh, cloth),
                         9)
        self.assertEqual(mesh.vertices[0].co, cloth.points[0])
        with self.assertRaises(ValueError):
            adapter_apply.apply_point_frame(
                type("M", (), {"vertices": []})(), cloth)

        hair_bake = detective_hair(mode="held").bake(0.25, fps=24.0)
        hair = hair_frame_at(hair_bake, 0.0, mapping=MAPPING)

        class SplinePoint:
            co = None

        curves = {}
        for group, strands in hair.groups:
            for i, strand in enumerate(strands):
                points = [SplinePoint() for _ in strand]
                spline = type("S", (), {"points": points})()
                curves["%s_%d" % (group, i)] = type(
                    "C", (), {"splines": [spline]})()
        applied, missing = adapter_apply.apply_hair_frame(curves, hair)
        self.assertEqual(missing, ())
        self.assertEqual(len(applied), hair.strand_count)

        camera = shot_camera_contract("medium", subject_height=1.75,
                                      frame=3)
        cam_obj = FakeObject("Cam")

        class Dof:
            use_dof = False
            aperture_fstop = None
            focus_distance = None

        class CamData:
            dof = Dof()

            def keyframe_insert(self, path, frame=None):
                pass

        cam_obj.data = CamData()
        adapter_apply.apply_camera(cam_obj, camera, keyframe=True)
        self.assertEqual(cam_obj.data.lens, 50.0)
        self.assertTrue(cam_obj.data.dof.use_dof)

        lighting = lighting_contract_at([(0.0, "dawn")], 0.0)
        lights = {}
        for light in lighting.lights:
            obj = FakeObject(light.name)
            obj.data = type("L", (), {
                "energy": None, "color": None, "shape": None,
                "size": None,
                "keyframe_insert": lambda self, p, frame=None: None,
            })()
            lights[light.name] = obj
        applied, missing = adapter_apply.apply_lighting(
            lights, lighting, keyframe=True)
        self.assertEqual(missing, ())
        self.assertGreater(lights["light_key"].data.energy, 0)

        frames, _ = sample_weather_particles(
            WeatherSystem("rain", seed=2), 0.25, fps=24.0, seed=1,
            mapping=MAPPING)
        pool = [FakeObject("p%d" % i) for i in range(4)]
        shown, overflow = adapter_apply.apply_particles(
            pool, frames[-1])
        self.assertEqual(shown, min(4, len(frames[-1])))
        self.assertEqual(overflow, len(frames[-1]) - shown)


class TestShotIntegration(unittest.TestCase):
    def make_shot(self):
        weather = WeatherSystem("storm", seed=5)
        return ShotSampler(
            pose_source=reach_engine(),
            motion_phase=lambda t: (t / 1.9) % 1.0,
            hand_ik=dict(shoulder=(0.2, 1.6), target=(0.9, 2.2),
                         upper_arm=1.12, forearm=1.04, side="R",
                         name="hand_r_ik"),
            grip=lambda t: 0.2,
            facial=dict(expression="determined",
                        viseme_keys=[(0.0, "rest"), (0.4, "A")],
                        mode="replacement", blink=False),
            cloth_bake=scarf_bake(), cloth_name="scarf",
            cloth_pinned=(0,),
            hair_bake=detective_hair(mode="held",
                                     wind=(0.4, 0.0)).bake(
                                         1.0, fps=24.0),
            weather=weather, weather_particles=(1.0, 3),
            lighting=[(0.0, "dawn"), (2.6, "golden")],
            camera=(CameraState.look_at((0.0, -6.0, 1.6),
                                        (0.0, 0.0, 1.2)),
                    [CameraMove("push_in", 0.3, duration=2.0)]),
            mapping=MAPPING, stop_motion=12,
            imperfection=ImperfectionEngine(project="test",
                                            shot="reach"))

    def test_full_shot_frame(self):
        shot = self.make_shot()
        before = shot.sample_frame(11)
        grab = shot.sample_frame(12)
        held = shot.sample_frame(13)
        # prop event fires on its frame, grip latches after it
        self.assertEqual(before.events, ())
        self.assertFalse(before.hand.holding)
        self.assertEqual([e.name for e in grab.events], ["prop_grab"])
        self.assertTrue(grab.hand.holding)
        self.assertTrue(held.hand.holding)
        # every system present on one clock
        for sample in (before, grab, held):
            self.assertIsNotNone(sample.pose)
            self.assertEqual(len(sample.ik), 1)
            self.assertTrue(sample.ik[0].reached)
            self.assertIsNotNone(sample.facial)
            self.assertIsNotNone(sample.cloth)
            self.assertIsNotNone(sample.hair)
            self.assertIsNotNone(sample.weather)
            self.assertIsNotNone(sample.particles)
            self.assertIsNotNone(sample.lighting)
            self.assertIsNotNone(sample.camera)
            self.assertIsNotNone(sample.registration)
        self.assertEqual(grab.facial.mouth_part, "mouth_viseme_a")
        self.assertGreater(len(grab.particles), 0)
        # held pose: frame 13 shows frame 12's pose exactly
        loc = lambda s: s.pose.transform_dict()["hand_r"].location
        self.assertEqual(loc(grab), loc(held))
        self.assertEqual(grab.timing.pose_index,
                         held.timing.pose_index)
        self.assertTrue(grab.timing.is_first_of_hold)
        self.assertFalse(held.timing.is_first_of_hold)
        json.dumps(grab.to_dict())

    def test_events_fire_once_and_scrub_safe(self):
        shot = self.make_shot()
        samples = shot.sample_range(1.0)
        fired = [event.name for sample in samples
                 for event in sample.events]
        self.assertEqual(fired, ["prop_grab"])
        # sampling out of order gives identical frames
        late_first = shot.sample_frame(20)
        shot.sample_frame(3)
        late_again = shot.sample_frame(20)
        self.assertEqual(late_first.to_dict(), late_again.to_dict())
        self.assertTrue(late_first.hand.holding)


if __name__ == "__main__":
    unittest.main()
