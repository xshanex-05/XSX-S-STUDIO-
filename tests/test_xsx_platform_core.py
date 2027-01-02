"""XSX Studio platform core tests.

Run: python3 -m unittest tests.test_xsx_platform_core
(or python3 tests/test_xsx_platform_core.py from the repo root)
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xsx import (  # noqa: E402
    AnimationGraph, Camera, Canvas2D, Character, Director, Element2D,
    EventSpec, FrameRange, GraphState, Key, Motion, Node, Placement,
    ProceduralNode, Project, RenderQueue, Rig, Scene, SceneGraph,
    ShotSpec, Timeline, TimelineLayer, Transform, Transition,
    ValidationError, Vector2DBackend, BlenderBackend, build_sample_project,
    build_template, capability_report, ffmpeg_command, humanoid_rig,
    parse_ffprobe, preview, project_type_report, quadruped_rig, render,
    rig_from_bvh, sample_2d_motion_graphics, sample_3d_character,
    sample_3d_mechanical_product, sample_3d_quadruped_creature,
    solve_chain_ik, facial_pose, hand_pose_channels, register_backend,
    get_backend, register_rig_template, get_rig_template,
)
from xsx.render import ExportSpec, RenderSpec  # noqa: E402
from xsx.samples import SAMPLE_BUILDERS  # noqa: E402


class LifecycleTests(unittest.TestCase):
    def test_save_load_reopen_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = sample_3d_character()
            manifest = project.save(Path(tmp) / "hero_project")
            self.assertTrue(manifest.exists())
            reopened = Project.open(Path(tmp) / "hero_project")
            self.assertEqual(reopened.name, project.name)
            self.assertEqual(reopened.content_hash(), project.content_hash())
            self.assertEqual(reopened.to_dict(), project.to_dict())
            # save() with no path writes back; reopen() discards edits
            reopened.idea = "changed in memory"
            reopened.save()
            again = reopened.reopen()
            self.assertEqual(again.idea, "changed in memory")

    def test_save_as_and_single_file_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = sample_2d_motion_graphics()
            target = Path(tmp) / "ident.xsx.json"
            project.save_as(target)
            self.assertTrue(target.exists())
            loaded = Project.open(target)
            self.assertEqual(loaded.dimension, "2d")
            self.assertEqual(loaded.content_hash(), project.content_hash())

    def test_deterministic_serialization_and_hash(self):
        a, b = sample_3d_character(), sample_3d_character()
        self.assertEqual(a.content_hash(), b.content_hash())
        with tempfile.TemporaryDirectory() as tmp:
            first = a.save(Path(tmp) / "one").read_bytes()
            second = b.save(Path(tmp) / "two").read_bytes()
            self.assertEqual(first, second)

    def test_tampered_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = sample_2d_motion_graphics()
            manifest = project.save(Path(tmp) / "p")
            data = json.loads(manifest.read_text())
            data["project"]["name"] = "Tampered"
            manifest.write_text(json.dumps(data))
            with self.assertRaises(Exception):
                Project.open(Path(tmp) / "p")

    def test_create_and_validation_errors_are_loud(self):
        with self.assertRaises(ValidationError):
            Project.create("")
        with self.assertRaises(ValidationError):
            Project.create("x", dimension="4d")
        with self.assertRaises(ValidationError):
            Project.create("x", project_types=("underwater_basket",))
        with self.assertRaises(ValidationError):
            Project.create("x", dimension="2d")  # needs a canvas

    def test_asset_import_missing_and_relink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = sample_3d_mechanical_product()
            project.save(root / "mech")
            # declared asset is missing until imported/placed
            self.assertEqual([a.id for a in project.missing_assets()],
                             ["product_mesh"])
            source = root / "elsewhere" / "product.glb"
            source.parent.mkdir()
            source.write_bytes(b"glTF-fake-but-real-bytes")
            report = project.relink_assets([root / "elsewhere"])
            self.assertIn("product_mesh", report["relinked"])
            self.assertEqual(project.missing_assets(), [])
            # import copies + checksums
            extra = root / "texture.png"
            extra.write_bytes(b"\x89PNG\r\n\x1a\n")
            asset = project.import_asset(extra, "product_texture",
                                         kind="texture")
            self.assertTrue((project.root / asset.path).exists())
            self.assertEqual(project.verify_assets()["product_texture"], "ok")
            project.save()
            reopened = Project.open(root / "mech")
            self.assertEqual(reopened.verify_assets()["product_texture"], "ok")
            with self.assertRaises(ValidationError):
                project.import_asset(extra, "product_texture")

    def test_relink_ambiguous_is_reported_not_guessed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = sample_3d_mechanical_product()
            project.save(root / "mech")
            for folder in ("a", "b"):
                path = root / folder / "product.glb"
                path.parent.mkdir()
                path.write_bytes(b"x")
            report = project.relink_assets([root / "a", root / "b"])
            self.assertIn("product_mesh", report["ambiguous"])
            self.assertEqual(report["relinked"], {})


class SceneGraphTests(unittest.TestCase):
    def test_hierarchy_world_transform_and_cycle(self):
        graph = SceneGraph([
            Node(id="root", transform=Transform(location=(1, 0, 0))),
            Node(id="child", parent_id="root",
                 transform=Transform(location=(0, 2, 0))),
            Node(id="leaf", parent_id="child",
                 transform=Transform(location=(0, 0, 3))),
        ])
        self.assertEqual(graph.world_position("leaf"), (1.0, 2.0, 3.0))
        self.assertEqual([n.id for n in graph.ancestors("leaf")],
                         ["child", "root"])
        with self.assertRaises(ValidationError):
            graph.set_parent("root", "leaf")
        with self.assertRaises(ValidationError):
            graph.add(Node(id="orphan", parent_id="missing"))
        with self.assertRaises(ValidationError):
            graph.add(Node(id="child"))
        graph.remove("child")
        self.assertEqual(graph.get("leaf").parent_id, "root")

    def test_rotation_composes(self):
        graph = SceneGraph([
            Node(id="root",
                 transform=Transform(rotation_deg=(0, 0, 90))),
            Node(id="child", parent_id="root",
                 transform=Transform(location=(1, 0, 0))),
        ])
        x, y, z = graph.world_position("child")
        self.assertAlmostEqual(x, 0.0, places=6)
        self.assertAlmostEqual(y, 1.0, places=6)


class RigTests(unittest.TestCase):
    def test_templates_all_build_and_validate(self):
        for template in ("humanoid", "cartoon", "quadruped", "bird",
                         "mechanical", "facial_morph"):
            rig = build_template(template)
            rig.validate()
            self.assertTrue(rig.bones, template)
        self.assertTrue(quadruped_rig().ik_chains)
        self.assertTrue(humanoid_rig().facial)
        self.assertTrue(humanoid_rig().fingers)

    def test_ik_facial_hand_adapters(self):
        rig = humanoid_rig()
        result = solve_chain_ik(rig, "leg.L", (0.12, 0.1, 0.12))
        self.assertIn("flexion_deg", result)
        pose = facial_pose(rig, "smile", viseme="A")
        self.assertGreater(pose["mouth_open"], 0.5)
        channels = hand_pose_channels("L", 1.0)
        self.assertGreater(channels["finger.L.index.base_deg"], 50)
        with self.assertRaises(ValidationError):
            solve_chain_ik(rig, "nope", (0, 0, 0))

    def test_bvh_import(self):
        bvh = """HIERARCHY
ROOT Hips
{
 OFFSET 0 100 0
 CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
 JOINT Spine
 {
  OFFSET 0 10 0
  CHANNELS 3 Zrotation Xrotation Yrotation
  End Site
  {
   OFFSET 0 10 0
  }
 }
}
MOTION
Frames: 1
"""
        rig = rig_from_bvh(bvh, name="mocap")
        self.assertIn("Spine", rig.bone_names)
        self.assertEqual(rig.bone("Spine").parent, "Hips")

    def test_rig_validation(self):
        from xsx import Bone, IKChain
        with self.assertRaises(ValidationError):
            Rig(name="bad", bones=[Bone("a", "missing", (0, 0, 0), (0, 0, 1))])
        with self.assertRaises(ValidationError):
            Rig(name="bad",
                bones=[Bone("a", None, (0, 0, 0), (0, 0, 1)),
                       Bone("b", None, (0, 0, 1), (0, 0, 2))],
                ik_chains=[IKChain("chain", ("a", "b"))])


class MotionTimelineTests(unittest.TestCase):
    def _motions(self):
        base = Motion(name="base", duration=2.0, tracks={
            "arm.L.raise": [Key(0, 0.0, "linear"), Key(2, 100.0)],
            "leg.L.swing": [Key(0, 10.0, "linear"), Key(2, 20.0)],
            "face.smile": [Key(0, 0.0, "linear"), Key(2, 1.0)]},
            events=[EventSpec(1.0, "midpoint")])
        add = Motion(name="add", duration=2.0, tracks={
            "arm.L.raise": [Key(0, 10.0, "linear"), Key(2, 10.0)]})
        return {"base": base, "add": add}

    def test_layers_additive_and_mask(self):
        timeline = Timeline(duration=2.0, fps=24, layers=[
            TimelineLayer(name="base", placements=[
                Placement(id="p1", motion="base")]),
            TimelineLayer(name="upper_add", placements=[
                Placement(id="p2", motion="add", mode="additive",
                          mask="upper")]),
        ])
        pose = timeline.sample(2.0, self._motions())
        # additive upper layer adds 10 to the arm, leg untouched
        self.assertAlmostEqual(pose["arm.L.raise"], 110.0)
        self.assertAlmostEqual(pose["leg.L.swing"], 20.0)

    def test_retime_loop_reverse_and_remap(self):
        motions = self._motions()
        fast = Timeline(duration=2.0, layers=[TimelineLayer(
            name="l", placements=[Placement(id="p", motion="base",
                                            speed=2.0)])])
        self.assertAlmostEqual(
            fast.sample(1.0, motions)["arm.L.raise"], 100.0)
        looped = Timeline(duration=6.0, layers=[TimelineLayer(
            name="l", placements=[Placement(id="p", motion="base",
                                            loop="loop", repeats=3)])])
        self.assertAlmostEqual(
            looped.sample(5.0, motions)["arm.L.raise"], 50.0)
        reversed_tl = Timeline(duration=2.0, layers=[TimelineLayer(
            name="l", placements=[Placement(id="p", motion="base",
                                            reverse=True)])])
        self.assertAlmostEqual(
            reversed_tl.sample(0.0, motions)["arm.L.raise"], 100.0)
        remapped = Timeline(duration=2.0, layers=[TimelineLayer(
            name="l", placements=[Placement(
                id="p", motion="base",
                remap=((0.0, 0.0), (0.5, 0.25), (1.0, 1.0)))])])
        self.assertAlmostEqual(
            remapped.sample(1.0, motions)["arm.L.raise"], 25.0)

    def test_events_and_scrub(self):
        timeline = Timeline(duration=4.0, fps=10, layers=[
            TimelineLayer(name="l", placements=[
                Placement(id="p", motion="base", loop="loop", repeats=2)])])
        events = timeline.events_between(0.0, 4.0, self._motions())
        self.assertEqual([e["name"] for e in events],
                         ["midpoint", "midpoint"])
        self.assertAlmostEqual(
            timeline.sample_frame(10, self._motions())["arm.L.raise"], 50.0)
        with self.assertRaises(ValidationError):
            timeline.sample(99.0, self._motions())

    def test_keyframe_editing(self):
        motion = Motion(name="m", duration=2.0, tracks={
            "x": [Key(0, 0.0), Key(2, 10.0)]})
        motion.set_key("x", 1.0, 4.0)
        self.assertAlmostEqual(motion.sample(1.0)["x"], 4.0)
        motion.move_key("x", 1.0, 0.5)
        self.assertAlmostEqual(motion.sample(0.5)["x"], 4.0)
        motion.delete_key("x", 0.5)
        with self.assertRaises(ValidationError):
            motion.set_key("x", 3.0, 1.0)
        retimed = motion.retimed(2.0)
        self.assertEqual(retimed.duration, 1.0)
        reversed_motion = motion.reversed()
        self.assertAlmostEqual(reversed_motion.sample(0.0)["x"], 10.0)

    def test_procedural_deterministic(self):
        node = ProceduralNode(id="n", channel="x", kind="noise", seed=3)
        self.assertEqual(node.value_at(0.37), node.value_at(0.37))
        sine = ProceduralNode(id="s", channel="y", kind="sine",
                              amplitude=2.0, frequency=0.25)
        self.assertAlmostEqual(sine.value_at(1.0), 2.0)

    def test_animation_graph_state_transitions(self):
        motions = self._motions()
        graph = AnimationGraph(
            states=[GraphState(name="idle", motion="base"),
                    GraphState(name="act", motion="add", loop="once")],
            transitions=[Transition(source="idle", destination="act",
                                    parameter="go", value=True,
                                    duration=0.0),
                         Transition(source="*", destination="idle",
                                    parameter="reset", value=True,
                                    duration=0.0, priority=-1)],
            entry="idle")
        player = graph.player(motions)
        player.update(0.1, {"go": False, "reset": False})
        self.assertEqual(player.current, "idle")
        player.update(0.1, {"go": True, "reset": False})
        self.assertEqual(player.current, "act")
        player.update(0.1, {"go": True, "reset": True})
        self.assertEqual(player.current, "idle")
        with self.assertRaises(ValidationError):
            graph.next_state("idle", {})


class DirectorTests(unittest.TestCase):
    def test_valid_and_invalid_shot_lists(self):
        project = sample_3d_character()
        self.assertEqual(project.director.validate(), [])
        sample = project.director.sample(1.0)
        self.assertEqual(sample["shot_id"], "wide")
        broken = Director(duration=4.0, shots=[
            ShotSpec(id="a", start=0.0, end=1.0, subject="hero",
                     purpose="x", scale="wide"),
            ShotSpec(id="b", start=2.0, end=4.0, subject="hero",
                     purpose="y", scale="wide",
                     cam_start=(0, 6, 1.6))])
        errors = broken.validate()
        self.assertTrue(any("gap" in e for e in errors))
        with self.assertRaises(ValidationError):
            broken.require_valid()

    def test_camera_spec(self):
        camera = Camera(name="cam", lens_mm=50.0)
        self.assertGreater(camera.horizontal_fov_deg, 30)
        state = camera.to_camera_state()
        self.assertEqual(state.focal_mm, 50.0)
        with self.assertRaises(ValidationError):
            Camera(name="bad", position=(0, 0, 0), target=(0, 0, 0))


class RenderTests(unittest.TestCase):
    def test_preview_and_render_plans(self):
        project = sample_3d_character()
        plan = preview(project, frame=12)
        self.assertEqual(plan.kind, "preview")
        self.assertEqual(plan.frames, (12,))
        full = render(project)
        self.assertEqual(len(full.frames), 96)
        self.assertIn("ffmpeg", full.ffmpeg[0])
        self.assertEqual(full.id, render(project).id)  # deterministic
        ranged = render(project, frames="1-10,15")
        self.assertEqual(ranged.frames[-1], 15)

    def test_frame_range_parse_and_chunks(self):
        self.assertEqual(FrameRange.parse("1-3,5,5"), (1, 2, 3, 5))
        self.assertEqual([len(c) for c in FrameRange(1, 10).chunks(4)],
                         [4, 4, 2])
        with self.assertRaises(ValidationError):
            FrameRange.parse("banana")

    def test_ffmpeg_and_ffprobe(self):
        command = ffmpeg_command(
            RenderSpec(fps=24), ExportSpec(audio_path="audio/mix.wav"),
            FrameRange(1, 48))
        self.assertIn("-start_number", command)
        self.assertIn("audio/mix.wav", command)
        probe = parse_ffprobe(json.dumps({
            "streams": [
                {"codec_type": "video", "codec_name": "h264",
                 "width": 1080, "height": 1920,
                 "avg_frame_rate": "24/1", "nb_frames": "96"},
                {"codec_type": "audio", "codec_name": "aac"}],
            "format": {"duration": "4.0", "filename": "x.mp4"}}))
        self.assertEqual((probe.width, probe.fps, probe.frame_count),
                         (1080, 24.0, 96))
        with self.assertRaises(Exception):
            parse_ffprobe('{"streams": []}')

    def test_render_queue_resume_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = sample_2d_motion_graphics()
            plan = render(project, frames="1-4", export=False)
            calls = []

            def provider(plan_, frame, output):
                calls.append(frame)
                return f"frame-{frame}".encode()

            state = Path(tmp) / "state.json"
            queue = RenderQueue([plan], state_path=state, root=tmp)
            first = queue.execute(provider, max_frames=2)
            self.assertEqual(first["completed"], 2)
            self.assertEqual(first["remaining"], 2)
            # new queue instance resumes from state; cached frames skip
            queue2 = RenderQueue([plan], state_path=state, root=tmp)
            second = queue2.execute(provider)
            self.assertEqual(second["skipped"], 2)
            self.assertEqual(second["completed"], 2)
            self.assertEqual(calls, [1, 2, 3, 4])
            third = RenderQueue([plan], state_path=state,
                                root=tmp).execute(provider)
            self.assertEqual(third["skipped"], 4)
            self.assertEqual(calls, [1, 2, 3, 4])  # nothing re-rendered

    def test_render_queue_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = sample_2d_motion_graphics()
            plan = render(project, frames="1-2", export=False)

            def broken(plan_, frame, output):
                raise RuntimeError("provider exploded")

            report = RenderQueue([plan], root=tmp).execute(broken)
            self.assertEqual(report["failed"], 1)
            self.assertIn("provider exploded",
                          report["jobs"][plan.id]["failed"][0]["error"])


class BackendAndSampleTests(unittest.TestCase):
    def test_vector_backend_renders_svg_and_png(self):
        project = sample_2d_motion_graphics()
        backend = Vector2DBackend()
        self.assertEqual(backend.validate_project(project), [])
        svg = backend.render_svg(project, 1.5)
        self.assertIn("<svg", svg)
        self.assertIn("XSX STUDIO", svg)
        png = backend.render_png(project, 1.5, width=270, height=270)
        self.assertTrue(png.startswith(b"\x89PNG"))
        with tempfile.TemporaryDirectory() as tmp:
            report = backend.export_frames(project, tmp, frames="1-3")
            self.assertEqual(report["completed"], 3)
            self.assertTrue((Path(tmp) / "render" / "frame_0001.png").exists())

    def test_blender_backend_plans_but_does_not_fake(self):
        project = sample_3d_character()
        backend = BlenderBackend()
        self.assertEqual(backend.validate_project(project), [])
        self.assertIsNone(backend.frame_provider(project))
        self.assertEqual(backend.plan_render(project).backend, "blender")
        problems = backend.validate_project(sample_2d_motion_graphics())
        self.assertTrue(problems)

    def test_four_samples_same_api(self):
        builders = [sample_2d_motion_graphics, sample_3d_character,
                    sample_3d_mechanical_product,
                    sample_3d_quadruped_creature]
        with tempfile.TemporaryDirectory() as tmp:
            for builder in builders:
                project = builder()
                project.validate()
                self.assertTrue(preview(project).id)
                self.assertTrue(render(project).frames)
                project.save(Path(tmp) / project.name.replace(" ", "_"))
                reopened = Project.open(
                    Path(tmp) / project.name.replace(" ", "_"))
                self.assertEqual(reopened.content_hash(),
                                 project.content_hash())
        self.assertEqual(set(SAMPLE_BUILDERS),
                         {"2d_motion_graphics", "3d_character",
                          "3d_mechanical_product",
                          "3d_quadruped_creature"})
        self.assertEqual(build_sample_project().name,
                         "Character Performance")

    def test_extension_registry(self):
        self.assertIn("blender", [get_backend("blender").name])
        self.assertIn("vector2d", [get_backend("vector2d").name])
        with self.assertRaises(ValidationError):
            register_backend(BlenderBackend())  # duplicate
        register_rig_template("test_quad", lambda name=None: quadruped_rig(
            name or "test_quad"))
        self.assertEqual(get_rig_template("test_quad")().name, "test_quad")

    def test_capability_matrix_is_honest(self):
        report = capability_report()
        statuses = {entry["status"] for entry in report.values()}
        self.assertTrue(statuses <= {"Implemented", "Partial", "Not"})
        self.assertEqual(report["ui"]["status"], "Partial")  # desktop+addon+Android exist; hardware NOT TESTED
        types = project_type_report()
        for expected in ("2d_vector", "3d_realistic", "creature",
                         "mechanical", "motion_graphics", "vfx"):
            self.assertIn(expected, types)

    def test_project_cross_reference_validation(self):
        project = sample_3d_character()
        project.director.shots[0].camera_id = "missing_cam"
        with self.assertRaises(ValidationError):
            project.validate()

    def test_2d_rigged_hierarchy_and_cels(self):
        canvas = Canvas2D(width=400, height=400, elements=[
            Element2D(id="arm", kind="rect", x=100, y=100, width=120,
                      height=30),
            Element2D(id="hand", kind="circle", parent_id="arm",
                      x=210, y=95, width=40, height=40)])
        self.assertEqual([e.id for e in canvas.ordered_elements()],
                         ["arm", "hand"])
        with self.assertRaises(ValidationError):
            Element2D(id="bad", kind="rect", bindings={"color": "x"})


if __name__ == "__main__":
    unittest.main()
