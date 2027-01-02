"""Character pipeline + sim/VFX backend + Qt evaluation +
benchmark generator tests.

Run: python3 -m unittest tests.test_v1_character_sim_benchmark
The benchmark test builds a small/fast film in a temp directory
(160x90, 8 fps, 4 frames per shot) and verifies the MP4 with
ffprobe through the evidence manifest.
"""
import importlib.util
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xsx.character_pipeline import (  # noqa: E402
    FootLocker, MotionLibrary, PartSpec, Pose, PoseLibrary,
    assemble_character, auto_bone_map, blend_chains,
    blend_expressions, character_template, expression_names,
    expression_pose, finger_grasp_pose, fk_chain_3d,
    grasp_for_prop, hand_contact_solve, mirror_part, parse_bvh,
    pole_position, retarget_bvh, retime_motion, solve_limb,
    transfer_motion, validate_rig, viseme_names)
from xsx.deform import SkinWeights  # noqa: E402
from xsx.errors import ValidationError  # noqa: E402
from xsx.motion import Key, Motion  # noqa: E402
from xsx.rig import humanoid_rig  # noqa: E402
from xsx.sim_vfx import (  # noqa: E402
    BlenderOperatorBackend, CustomSolverBackend, SimRequest,
    bake_metadata, capability, capability_matrix, diff_bake_metadata,
    get_backend, load_bake_metadata, plan_bakes, recommend_backend,
    write_bake_metadata)
from xsx.specs import PhysicsBodySpec, VFXSpec  # noqa: E402

BVH_TEXT = """HIERARCHY
ROOT Hips
{
 OFFSET 0 100 0
 CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
 JOINT Spine
 {
  OFFSET 0 10 0
  CHANNELS 3 Zrotation Xrotation Yrotation
  JOINT Head
  {
   OFFSET 0 20 0
   CHANNELS 3 Zrotation Xrotation Yrotation
   End Site
   {
    OFFSET 0 10 0
   }
  }
  JOINT LeftArm
  {
   OFFSET 15 8 0
   CHANNELS 3 Zrotation Xrotation Yrotation
   End Site
   {
    OFFSET 25 0 0
   }
  }
 }
}
MOTION
Frames: 3
Frame Time: 0.5
0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
10 0 0 0 90 0 0 0 0 0 0 0 0 0 45
20 5 0 0 90 0 0 0 30 0 0 0 0 0 90
"""


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


class TemplateAndPartTests(unittest.TestCase):
    def test_all_template_kinds_build_with_parts(self):
        for kind in ("humanoid", "cartoon", "quadruped", "bird",
                     "mechanical", "facial_morph"):
            template = character_template(kind, f"{kind}_char")
            self.assertTrue(template.parts, kind)
            self.assertTrue(validate_rig(template.rig).ok, kind)
            character = template.build()
            self.assertEqual(character.rig.name, f"{kind}_char")
            self.assertIn("parts", character.metadata)

    def test_template_round_trip(self):
        template = character_template("humanoid", "hero")
        clone = type(template).from_dict(template.to_dict())
        self.assertEqual(clone.to_dict(), template.to_dict())

    def test_modular_swap_and_mirror(self):
        template = character_template("humanoid", "hero")
        arm = template.part("arm.L")
        mirrored = mirror_part(arm)
        self.assertEqual(mirrored.name, "arm.R")
        self.assertIn("upper_arm.R", mirrored.bones)
        self.assertEqual(mirrored.mirror_of, "arm.L")
        swapped = template.with_part(PartSpec(
            name="arm.L", kind="mechanical", bones=arm.bones,
            attach_bone=arm.attach_bone,
            metadata={"variant": "prosthetic"}))
        self.assertEqual(swapped.part("arm.L").kind, "mechanical")
        self.assertEqual(template.part("arm.L").kind, "arm")
        with self.assertRaises(ValidationError):
            template.without_part("no_such_part")

    def test_part_validation_is_loud(self):
        template = character_template("humanoid", "hero")
        with self.assertRaises(ValidationError):
            template.with_part(PartSpec(
                name="extra", bones=("ghost_bone",)))
        with self.assertRaises(ValidationError):
            assemble_character("bad", "humanoid", parts=[
                PartSpec(name="a", bones=("spine",)),
                PartSpec(name="b", bones=("spine",))])
        with self.assertRaises(ValidationError):
            character_template("dragon")


class RigValidationTests(unittest.TestCase):
    def test_clean_rig_passes(self):
        report = validate_rig(humanoid_rig(),
                              required_bones=["pelvis", "head"],
                              skin=SkinWeights.normalized(
                                  {"torso": {"spine": 1.0}}))
        self.assertTrue(report.ok, report.errors)
        report.raise_if_invalid()

    def test_raw_dict_reports_everything_at_once(self):
        rig = humanoid_rig().to_dict()
        rig["bones"].append(dict(rig["bones"][1]))  # duplicate pelvis
        rig["bones"].append({
            "name": "orphan", "parent": "ghost_parent",
            "head": [0, 0, 0], "tail": [0, 0, 0.1],
            "roll_deg": 0.0, "deform": True})
        report = validate_rig(
            rig, required_bones=["tail_tip"],
            skin={"bad_group": {"spine": 0.4, "ghost": -0.2,
                                "chest": 0.4, "neck": 0.1,
                                "head": 0.1, "pelvis": 0.1}})
        self.assertFalse(report.ok)
        self.assertIn("pelvis", report.duplicate_bones)
        self.assertIn("ghost_parent", report.missing_parents)
        self.assertIn("tail_tip", report.missing_bones)
        self.assertIn("ghost", report.missing_bones)
        joined = " ".join(report.errors)
        self.assertIn("duplicate bone", joined)
        self.assertIn("parent 'ghost_parent' is missing", joined)
        self.assertIn("weights sum to", joined)
        self.assertIn("negative", joined)
        self.assertIn("influences", joined)
        with self.assertRaises(ValidationError):
            report.raise_if_invalid()

    def test_cycle_and_missing_chain_bone(self):
        report = validate_rig({
            "name": "broken",
            "bones": [
                {"name": "a", "parent": "b", "head": [0, 0, 0],
                 "tail": [0, 0, 1]},
                {"name": "b", "parent": "a", "head": [0, 0, 1],
                 "tail": [0, 0, 2]}],
            "ik_chains": [{"name": "chain", "bones": ["a", "nope"]}]})
        self.assertFalse(report.ok)
        self.assertTrue(any("cycle" in e for e in report.errors))
        self.assertIn("nope", report.missing_bones)


class IkFkTests(unittest.TestCase):
    def setUp(self):
        self.rig = humanoid_rig()

    def test_fk_chain_exact_lengths(self):
        root, mid, end = fk_chain_3d(
            (0, 0, 1), 0.4, 0.3, direction=(0, 0, -1),
            bend_direction=(0, 1, 0), flexion_deg=90)
        self.assertAlmostEqual(_dist(root, mid), 0.4)
        self.assertAlmostEqual(_dist(mid, end), 0.3)
        self.assertAlmostEqual(end[1], -0.3, places=6)

    def test_blend_chains_exact_lengths_and_endpoints(self):
        fk = fk_chain_3d((0, 0, 1), 0.4, 0.3, (0, 0, -1),
                         (0, 1, 0), 20)
        ik = fk_chain_3d((0, 0, 1), 0.4, 0.3, (0, 1, -0.4),
                         (0, 1, 0), 80)
        for weight in (0.0, 0.25, 0.5, 0.75, 1.0):
            root, mid, end = blend_chains(fk, ik, weight)
            self.assertAlmostEqual(_dist(root, mid), 0.4, places=6)
            self.assertAlmostEqual(_dist(mid, end), 0.3, places=6)
        self.assertAlmostEqual(
            _dist(blend_chains(fk, ik, 0.0)[2], fk[2]), 0.0, places=6)
        self.assertAlmostEqual(
            _dist(blend_chains(fk, ik, 1.0)[2], ik[2]), 0.0, places=6)

    def test_pole_position_is_off_axis(self):
        pole = pole_position((0, 0, 1), (0, 0, 0.2), (0, 1, 0),
                             distance=0.5)
        self.assertAlmostEqual(pole[1], 0.5)
        self.assertAlmostEqual(pole[2], 0.6)
        with self.assertRaises(ValidationError):
            pole_position((0, 0, 1), (0, 0, 0.2), (0, 0, 1))

    def test_solve_limb_ik_fk_and_pole_side(self):
        target = (0.25, 0.35, 1.25)
        pure_ik = solve_limb(self.rig, "arm.R", target, ik_fk=1.0)
        self.assertTrue(pure_ik.reached)
        self.assertAlmostEqual(_dist(pure_ik.end, target), 0.0,
                               places=6)
        half = solve_limb(self.rig, "arm.R", target, ik_fk=0.5)
        self.assertEqual(half.ik_fk, 0.5)
        first = self.rig.bone("upper_arm.R")
        second = self.rig.bone("forearm.R")
        self.assertAlmostEqual(_dist(half.root, half.mid),
                               first.length, places=6)
        self.assertAlmostEqual(_dist(half.mid, half.end),
                               second.length, places=6)
        # Pole in front (+y) puts the elbow on the +y side of the
        # root->target line; pole behind flips it.
        front = solve_limb(self.rig, "leg.L", (0.12, 0.1, 0.12),
                           pole=(0.12, 2.0, 0.5), ik_fk=1.0)
        back = solve_limb(self.rig, "leg.L", (0.12, 0.1, 0.12),
                          pole=(0.12, -2.0, 0.5), ik_fk=1.0)
        self.assertGreater(front.mid[1], back.mid[1])

    def test_unreachable_target_reports_limited(self):
        solve = solve_limb(self.rig, "arm.L", (5.0, 5.0, 5.0),
                           ik_fk=1.0)
        self.assertFalse(solve.reached)
        self.assertTrue(solve.limited)


class FootHandFacialTests(unittest.TestCase):
    def setUp(self):
        self.rig = humanoid_rig()

    def test_foot_lock_prevents_slide(self):
        locker = FootLocker()
        locker.plant("L", (0.12, 0.0, 0.0), time=0.0)
        result = locker.solve(self.rig, "L", hip=(0.12, 0, 0.92),
                              proposed_ankle=(0.12, 0.4, 0.09))
        self.assertTrue(result["planted"])
        self.assertAlmostEqual(result["ankle_target"][1], 0.0)
        self.assertAlmostEqual(result["slide_prevented_m"], 0.4)
        self.assertAlmostEqual(
            _dist(result["solve"].end, result["ankle_target"]), 0.0,
            places=6)
        locker.release("L")
        free = locker.solve(self.rig, "L", hip=(0.12, 0, 0.92),
                            proposed_ankle=(0.12, 0.3, 0.09))
        self.assertFalse(free["planted"])
        self.assertEqual(free["slide_prevented_m"], 0.0)

    def test_finger_grasp_clamped_to_rig(self):
        channels = finger_grasp_pose(self.rig, "R", grip=1.0)
        for spec in self.rig.fingers:
            if spec.side != "R":
                continue
            for index, joint in enumerate(("base", "mid", "tip")):
                key = f"finger.{spec.side}.{spec.finger}.{joint}_deg"
                if key in channels:
                    self.assertLessEqual(
                        channels[key], spec.max_curl_deg[index] + 1e-9)

    def test_grasp_for_prop_contact_verdict(self):
        grasp = grasp_for_prop(self.rig, "R", (0, 0.8, 0.3), 0.12)
        self.assertEqual(grasp["verdict"], "contact")
        self.assertGreater(grasp["contact_count"], 0)
        self.assertGreater(grasp["grip"], 0.0)
        self.assertIn("finger.R.index.base_deg", grasp["channels"])

    def test_hand_contact_solve(self):
        result = hand_contact_solve(
            self.rig, "R", shoulder=(-0.22, 0, 1.42),
            target=(0.1, 0.45, 1.25),
            prop_center=(0, 0.8, 0.3), prop_radius=0.12)
        self.assertTrue(result["reached"])
        self.assertEqual(result["grasp"]["verdict"], "contact")
        plain = hand_contact_solve(
            self.rig, "L", shoulder=(0.22, 0, 1.42),
            target=(0.45, 0.3, 1.2), grip=0.5)
        self.assertEqual(plain["grasp"]["grip"], 0.5)

    def test_expression_pose_weight_viseme_blink(self):
        self.assertIn("smile", expression_names())
        self.assertIn("A", viseme_names())
        neutral = expression_pose(self.rig, "neutral")
        smile = expression_pose(self.rig, "smile")
        half = expression_pose(self.rig, "smile", weight=0.5)
        self.assertGreater(smile["smile"], half["smile"])
        self.assertGreater(half["smile"], neutral["smile"])
        talking = expression_pose(self.rig, "smile", viseme="A")
        self.assertGreater(talking["mouth_open"], smile["mouth_open"])
        blinked = expression_pose(self.rig, "smile", blink=1.0)
        self.assertAlmostEqual(blinked["lid_open"], 0.0)
        mixed = blend_expressions(
            self.rig, {"determined": 2.0, "tired": 1.0})
        self.assertIn("brow_anger", mixed)


class LibraryTests(unittest.TestCase):
    def test_pose_library(self):
        library = PoseLibrary()
        self.assertIn("neutral", library.names())
        blended = library.blend("neutral", "crouch", 0.5)
        self.assertAlmostEqual(
            blended.channels["root.position"][2], (0.95 + 0.62) / 2)
        library.register(Pose("custom_pose", {"x": 1.0}))
        with self.assertRaises(ValidationError):
            library.register(Pose("custom_pose", {"x": 2.0}))
        clone = PoseLibrary.from_dict(library.to_dict())
        self.assertEqual(clone.names(), library.names())

    def test_motion_library(self):
        library = MotionLibrary()
        for name in ("idle_breath", "wave", "walk_in_place",
                     "reach_grasp", "head_turn", "mechanical_sweep"):
            self.assertIn(name, library.names())
            motion = library.get(name)
            self.assertTrue(motion.sample(0.0))
        clone = MotionLibrary.from_dict(library.to_dict())
        self.assertEqual(clone.names(), library.names())
        with self.assertRaises(ValidationError):
            library.get("moonwalk")


class BvhTests(unittest.TestCase):
    def test_parse_hierarchy_and_motion(self):
        data = parse_bvh(BVH_TEXT)
        self.assertEqual(data.joint_names,
                         ("Hips", "Spine", "Head", "LeftArm"))
        self.assertEqual(data.channel_count, 15)
        self.assertEqual(len(data.frames), 3)
        self.assertAlmostEqual(data.duration, 1.0)
        self.assertEqual(data.joint("Head").end_site_offset,
                         (0.0, 10.0, 0.0))
        rest = data.joint_positions(0)
        self.assertEqual(rest["Hips"], (0.0, 100.0, 0.0))
        self.assertEqual(rest["Head"], (0.0, 130.0, 0.0))
        # Frame 1: Hips rotated 90 deg about X, so +Y offsets
        # point along +Z.
        posed = data.joint_positions(1)
        self.assertAlmostEqual(posed["Spine"][2], 10.0, places=6)
        self.assertAlmostEqual(posed["Head"][2], 30.0, places=6)
        # Channels are Z/X/Y ordered; frame 2 ends "... 0 0 90",
        # so the 90 lands on Yrotation.
        self.assertEqual(data.local_rotation_deg(2, "LeftArm"),
                         (0.0, 90.0, 0.0))

    def test_parse_rejects_malformed(self):
        with self.assertRaises(ValidationError):
            parse_bvh("not a bvh")
        with self.assertRaises(ValidationError):
            parse_bvh(BVH_TEXT.replace("Xrotation", "Wrotation", 1))
        with self.assertRaises(ValidationError):
            parse_bvh(BVH_TEXT.replace("Frames: 3", "Frames: 9"))
        with self.assertRaises(ValidationError):
            parse_bvh(BVH_TEXT.replace(
                "20 5 0 0 90 0 0 0 30 0 0 0 0 0 90", "20 5 0"))

    def test_to_rig_and_retarget(self):
        data = parse_bvh(BVH_TEXT)
        rig = data.to_rig(scale=0.01)
        self.assertIn("Hips", rig.bone_names)
        self.assertTrue(validate_rig(rig).ok)
        target = humanoid_rig()
        mapping = auto_bone_map(data.joint_names, target)
        self.assertEqual(mapping["Hips"], "pelvis")
        self.assertEqual(mapping["LeftArm"], "upper_arm.L")
        result = retarget_bvh(data, target, scale=0.01)
        self.assertEqual(result.unmapped_source, [])
        self.assertAlmostEqual(result.motion.duration, 1.0)
        sample = result.motion.sample(0.5)
        self.assertEqual(sample["pelvis.position"], (0.1, 1.0, 0.0))
        self.assertEqual(sample["pelvis.rotation_deg"], (90.0, 0.0, 0.0))
        with self.assertRaises(ValidationError):
            retarget_bvh(data, target,
                         mapping={"Hips": "no_such_bone"})


class TransferRetimeTests(unittest.TestCase):
    def test_transfer_scales_translation_and_renames(self):
        motion = Motion(name="reach", duration=1.0, tracks={
            "upper_arm.L.rotation_deg": [Key(0, (0, 0, 0)),
                                         Key(1, (0, 0, 40))],
            "hand.L.target": [Key(0, (0.2, 0.3, 1.0)),
                              Key(1, (0.4, 0.3, 1.2))],
            "ghost_bone.rotation_deg": [Key(0, (0, 0, 0)),
                                        Key(1, (0, 0, 10))]})
        result = transfer_motion(
            motion, target_rig=humanoid_rig(), scale=2.0,
            bone_map={"upper_arm.L": "upper_arm.R"})
        self.assertIn("upper_arm.R.rotation_deg",
                      result.motion.tracks)
        self.assertEqual(
            result.motion.sample(1.0)["hand.L.target"],
            (0.8, 0.6, 2.4))
        self.assertEqual(result.dropped_channels,
                         ["ghost_bone.rotation_deg"])

    def test_retime_modes(self):
        motion = MotionLibrary().get("wave")  # 2 seconds
        self.assertAlmostEqual(
            retime_motion(motion, speed=2.0).duration, 1.0)
        self.assertAlmostEqual(
            retime_motion(motion, target_duration=5.0).duration, 5.0)
        warped = retime_motion(
            motion, warp=[(0.0, 0.0), (1.0, 0.25), (2.0, 2.0)])
        self.assertAlmostEqual(warped.duration, 2.0)
        key_times = [k.time for k in
                     warped.tracks["arm.R.raise_deg"]]
        self.assertIn(0.125, key_times)  # 0.5s source -> 0.125 dest
        with self.assertRaises(ValidationError):
            retime_motion(motion)
        with self.assertRaises(ValidationError):
            retime_motion(motion, speed=2.0, target_duration=1.0)
        with self.assertRaises(ValidationError):
            retime_motion(motion, warp=[(0.0, 0.0), (1.0, 1.0)])


class SimVfxTests(unittest.TestCase):
    def test_capability_matrix_is_honest(self):
        matrix = capability_matrix()
        self.assertEqual(len(matrix), 30)  # 15 kinds x 2 backends
        self.assertEqual(capability("cloth", "blender").operator,
                         "xsx.add_cloth")
        self.assertEqual(capability("particles", "custom").solver,
                         "ParticleEmitter")
        for kind in ("fire", "destruction", "glow"):
            self.assertIsNone(recommend_backend(kind), kind)
            self.assertFalse(capability(kind, "custom").runnable)
            self.assertFalse(capability(kind, "blender").runnable)
        self.assertEqual(recommend_backend("smoke"), "custom")
        self.assertIsNone(capability("smoke", "blender").operator)

    def test_request_validation_and_adapters(self):
        with self.assertRaises(ValidationError):
            SimRequest(id="x", kind="particles",
                       parameters={"nonsense": 1})
        from_vfx = SimRequest.from_vfx_spec(VFXSpec(
            id="sparks", kind="particles", seed=3,
            parameters={"count": 50}))
        self.assertEqual(from_vfx.seed, 3)
        from_body = SimRequest.from_physics_body(PhysicsBodySpec(
            node_id="crate", kind="rigid", mass_kg=2.0))
        self.assertEqual(from_body.id, "physics:crate")
        self.assertEqual(from_body.execution["mass_kg"], 2.0)

    def test_custom_backend_executes_deterministically(self):
        request = SimRequest(
            id="sparks", kind="particles", seed=7,
            parameters={"count": 120, "lifetime": 1.5,
                        "velocity": 2.0},
            execution={"origin": (0, 0, 1.0), "rate": 80.0})
        backend = CustomSolverBackend()
        first = backend.run(request, fps=12, duration=1.0)
        second = backend.run(request, fps=12, duration=1.0)
        self.assertTrue(first.executed)
        self.assertEqual(len(first.document["frames"]), 12)
        self.assertEqual(first.document["bake_hash"],
                         second.document["bake_hash"])
        self.assertGreater(
            first.document["frames"][-1]["state"]["count"], 0)

    def test_preview_and_final_differ(self):
        request = SimRequest(
            id="sparks", kind="particles", seed=7,
            parameters={"count": 400, "lifetime": 2.0},
            execution={"origin": (0, 0, 1.0), "rate": 200.0})
        backend = CustomSolverBackend()
        preview = backend.run(request, quality="preview", fps=12,
                              duration=1.0)
        final = backend.run(request, quality="final", fps=12,
                            duration=1.0)
        self.assertNotEqual(preview.metadata.spec_hash,
                            final.metadata.spec_hash)
        self.assertLess(
            preview.document["frames"][-1]["state"]["count"],
            final.document["frames"][-1]["state"]["count"])

    def test_custom_kinds_execute(self):
        backend = CustomSolverBackend()
        cases = [
            SimRequest(id="ball", kind="rigid",
                       execution={"origin": (0, 0, 1.0),
                                  "radius": 0.2}),
            SimRequest(id="cape", kind="cloth",
                       parameters={"quality": 5},
                       execution={"origin": (0, 0, 1.4),
                                  "cols": 5, "rows": 4}),
            SimRequest(id="hair", kind="hair",
                       parameters={"count": 12, "length": 0.3},
                       execution={"origin": (0, 0, 1.6)}),
            SimRequest(id="smoke", kind="smoke",
                       parameters={"resolution": 32},
                       execution={"origin": (0, 0, 0.5)}),
            SimRequest(id="water", kind="water",
                       parameters={"resolution": 36},
                       execution={"origin": (-0.3, -0.3, 0.8)}),
        ]
        for request in cases:
            result = backend.run(request, fps=12, duration=0.5)
            self.assertTrue(result.executed, request.kind)
            self.assertEqual(len(result.document["frames"]), 6)

    def test_unsupported_kind_refuses(self):
        fire = SimRequest(id="fire", kind="fire",
                          parameters={"resolution": 64})
        self.assertEqual(bake_metadata(fire).status, "unsupported")
        with self.assertRaises(ValidationError):
            CustomSolverBackend().run(fire, fps=12, duration=0.5)
        plan = BlenderOperatorBackend().plan(fire)
        self.assertEqual(plan.status, "unsupported")
        self.assertIsNone(plan.operator)

    def test_blender_plan_maps_operator_properties(self):
        cloth = SimRequest(id="cape", kind="cloth",
                           parameters={"quality": 7, "mass": 0.4,
                                       "pin_group": "pins"})
        plan = BlenderOperatorBackend().plan(cloth, fps=24,
                                             duration=2.0)
        self.assertEqual(plan.operator, "xsx.add_cloth")
        self.assertEqual(plan.properties["quality"], 7)
        self.assertEqual(plan.properties["pin_group"], "pins")
        self.assertEqual(plan.unmapped_parameters, [])
        particles = SimRequest(
            id="sparks", kind="particles", seed=9,
            parameters={"count": 1000, "lifetime": 2.0,
                        "velocity": 1.5})
        plan = BlenderOperatorBackend().plan(
            particles, quality="preview", fps=24, duration=2.0)
        self.assertEqual(plan.operator, "xsx.add_particles")
        self.assertEqual(plan.properties["count"], 250)  # preview
        self.assertEqual(plan.properties["lifetime"], 48.0)  # frames
        self.assertEqual(plan.properties["seed"], 9)
        if importlib.util.find_spec("bpy") is None:
            with self.assertRaises(ValidationError) as caught:
                BlenderOperatorBackend().run(cloth)
            self.assertIn("No bake was produced", str(caught.exception))

    def test_bake_metadata_hash_invalidation(self):
        request = SimRequest(id="sparks", kind="particles",
                             parameters={"count": 100})
        base = plan_bakes([request], fps=24, duration=1.0)
        same = plan_bakes([request], fps=24, duration=1.0)
        self.assertEqual(diff_bake_metadata(base, same)["unchanged"],
                         ["sparks"])
        changed_param = SimRequest(id="sparks", kind="particles",
                                   parameters={"count": 101})
        diff = diff_bake_metadata(
            base, plan_bakes([changed_param], fps=24, duration=1.0))
        self.assertEqual(diff["changed"], ["sparks"])
        # Quality, fps and world changes also invalidate.
        for kwargs in ({"quality": "preview"}, {"fps": 12},
                       {"world": {"gravity": [0, 0, -3.7]}},
                       {"asset_hashes": {"tex": "abc"}}):
            merged = {"fps": 24, "duration": 1.0, **kwargs}
            diff = diff_bake_metadata(base, plan_bakes([request],
                                                       **merged))
            self.assertEqual(diff["changed"], ["sparks"], kwargs)
        diff = diff_bake_metadata(base, [])
        self.assertEqual(diff["removed"], ["sparks"])

    def test_bake_metadata_file_round_trip_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "metadata.json"
            write_bake_metadata(
                plan_bakes([SimRequest(id="a", kind="cloth")],
                           fps=24, duration=1.0), path)
            entries = load_bake_metadata(path)
            self.assertEqual(entries[0]["request_id"], "a")
            document = json.loads(path.read_text())
            document["entries"][0]["spec_hash"] = "0" * 64
            path.write_text(json.dumps(document))
            with self.assertRaises(ValidationError):
                load_bake_metadata(path)

    def test_get_backend(self):
        self.assertIsInstance(get_backend("custom"),
                              CustomSolverBackend)
        self.assertIsInstance(get_backend("blender"),
                              BlenderOperatorBackend)
        with self.assertRaises(ValidationError):
            get_backend("houdini")


def _load_qt_evaluate():
    path = (Path(__file__).resolve().parents[1]
            / "scripts" / "qt_evaluate.py")
    spec = importlib.util.spec_from_file_location("qt_evaluate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class QtEvaluateTests(unittest.TestCase):
    def test_report_never_fakes_measurements(self):
        module = _load_qt_evaluate()
        report = module.evaluate(smoke=True, rows=50)
        self.assertIn(report["decision"],
                      ("blocked", "defer", "trial", "adopt_candidate"))
        if importlib.util.find_spec("PySide6") is None:
            # This environment: availability is the measured
            # failure, performance checks are unknown, not passed.
            self.assertEqual(report["decision"], "blocked")
            self.assertFalse(report["availability"]["importable"])
            statuses = {c["name"]: c["status"]
                        for c in report["checks"]}
            self.assertEqual(statuses["pyside6_importable"], "fail")
            self.assertEqual(statuses["app_startup_ms"], "unknown")
            self.assertIsNone(report["availability"]["import_ms"])
        markdown = module.render_markdown(report)
        self.assertIn(report["decision"], markdown)
        self.assertIn("No number in this report is estimated",
                      markdown)

    def test_cli_writes_reports(self):
        module = _load_qt_evaluate()
        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "qt.json"
            md_path = Path(tmp) / "qt.md"
            code = module.main(["--json", str(json_path),
                                "--markdown", str(md_path)])
            self.assertEqual(code, 0)
            report = json.loads(json_path.read_text())
            self.assertEqual(report["format"], "xsx-qt-evaluation")
            self.assertTrue(md_path.read_text().startswith(
                "# PySide6 evaluation"))
            if importlib.util.find_spec("PySide6") is None:
                self.assertEqual(module.main(["--require"]), 1)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "benchmark export needs ffmpeg/ffprobe")
@unittest.skipUnless(importlib.util.find_spec("PIL"),
                     "benchmark rendering needs Pillow")
class BenchmarkTests(unittest.TestCase):
    def test_small_benchmark_end_to_end(self):
        from benchmark.build_benchmark import build_benchmark

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "signal_garden"
            evidence = build_benchmark(
                out, width=160, height=90, fps=8,
                frames_per_shot=4, seed=11)
            self.assertTrue(evidence["ok"], evidence["checks"])
            self.assertEqual(evidence["parameters"]["total_frames"], 12)
            self.assertEqual(evidence["parameters"]["shots"],
                             ["establish", "handoff", "signal"])
            # Project JSON exists and round-trips.
            project_file = out / "project" / "project.xsx.json"
            self.assertTrue(project_file.exists())
            from xsx.project import Project

            project = Project.open(out / "project")
            self.assertEqual(project.content_hash(),
                             evidence["project"]["content_hash"])
            self.assertEqual([c.name for c in project.characters],
                             ["courier", "gate_arm"])
            # Frames, audio, MP4 + probe.
            frames = sorted((out / "frames").glob("frame_*.png"))
            self.assertEqual(len(frames), 12)
            self.assertTrue((out / "audio" / "mix.wav").exists())
            probe = evidence["export"]["ffprobe"]
            self.assertEqual(probe["video_codec"], "h264")
            self.assertEqual(probe["audio_codec"], "aac")
            self.assertEqual((probe["width"], probe["height"]),
                             (160, 90))
            self.assertAlmostEqual(probe["duration"], 1.5, delta=0.35)
            # Evidence manifest on disk matches the return value.
            on_disk = json.loads((out / "evidence.json").read_text())
            self.assertEqual(on_disk["checks"], evidence["checks"])
            self.assertTrue(all(on_disk["checks"].values()))

    def test_benchmark_script_runnable(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            completed = subprocess.run(
                [sys.executable,
                 str(repo / "benchmark" / "build_benchmark.py"),
                 "--out", str(out), "--width", "160",
                 "--height", "90", "--fps", "8",
                 "--frames-per-shot", "4"],
                capture_output=True, text=True, timeout=180,
                cwd=str(repo))
            self.assertEqual(completed.returncode, 0,
                             completed.stderr[-2000:])
            self.assertIn("checks ok=True", completed.stdout)
            self.assertTrue((out / "evidence.json").exists())


if __name__ == "__main__":
    unittest.main()
