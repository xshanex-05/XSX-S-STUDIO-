"""XSX v1 additive modules: node graph, pro timeline, director QC.

Run: python3 -m unittest tests.test_v1_nodes_timeline_qc
"""
import json
import math
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from xsx.node_graph import (  # noqa: E402
    EvalContext, NodeGraph, NodeGraphError, NodeRegistry, NodeTypeDef,
    SocketDef, builtin_node_types, migrate_graph_dict, types_compatible,
)
from xsx.timeline_pro import (  # noqa: E402
    Autosaver, Clip, Keyframe, TimelineError, TimelinePro, Track,
    cubic_bezier, migrate_timeline_dict,
)
from xsx.director_qc import (  # noqa: E402
    Box, FootSample, LocalHeuristicProvider, PrivacyPolicy, QCError,
    Shot, analyze_audio, analyze_frames, check_audio, check_box_clipping,
    check_export, check_foot_slide, check_frame_bounds, check_frames,
    check_shot_continuity, make_contact_sheet, read_wav_samples,
    run_ai_qc, run_director_qc, save_contact_sheet,
)


def solid(color, size=(64, 36)):
    return Image.new("RGB", size, color)


# ----------------------------------------------------------------------
class NodeGraphStructureTests(unittest.TestCase):
    def test_registry_has_all_families(self):
        registry = NodeRegistry()
        for family in ("animation", "scene", "effects", "production"):
            self.assertTrue(registry.type_ids(family), family)
        self.assertEqual(len(builtin_node_types()),
                         len(registry.type_ids()))

    def test_type_compatibility_rules(self):
        self.assertTrue(types_compatible("float", "float"))
        self.assertTrue(types_compatible("int", "float"))   # promotion
        self.assertFalse(types_compatible("float", "int"))
        self.assertTrue(types_compatible("pose", "any"))
        self.assertFalse(types_compatible("pose", "scene"))

    def test_connect_type_mismatch_is_loud(self):
        graph = NodeGraph()
        graph.add_node("animation.pose_constant", "pose")
        graph.add_node("animation.ease", "ease")
        with self.assertRaises(NodeGraphError) as ctx:
            graph.connect("pose", "pose", "ease", "t")
        self.assertIn("type mismatch", str(ctx.exception))

    def test_connect_unknown_socket_and_node(self):
        graph = NodeGraph()
        graph.add_node("animation.constant", "a")
        graph.add_node("animation.ease", "b")
        with self.assertRaises(NodeGraphError):
            graph.connect("a", "nope", "b", "t")
        with self.assertRaises(NodeGraphError):
            graph.connect("ghost", "value", "b", "t")
        with self.assertRaises(NodeGraphError):
            graph.connect("a", "value", "a", "value")

    def test_single_input_rule_and_multi_input(self):
        graph = NodeGraph()
        graph.add_node("animation.constant", "a", {"value": 1.0})
        graph.add_node("animation.constant", "b", {"value": 2.0})
        graph.add_node("animation.ease", "ease")
        graph.connect("a", "value", "ease", "t")
        with self.assertRaises(NodeGraphError):
            graph.connect("b", "value", "ease", "t")
        # multi socket accepts several
        graph.add_node("scene.transform", "t1")
        graph.add_node("scene.light", "l1")
        graph.add_node("scene.merge", "merge")
        graph.connect("t1", "scene", "merge", "items")
        graph.connect("l1", "scene", "merge", "items")
        result = graph.evaluate(targets=["merge"])
        self.assertEqual(len(result.output("merge", "scene")["children"]), 2)

    def test_cycle_detection_at_connect(self):
        graph = NodeGraph()
        graph.add_node("animation.math", "m1")
        graph.add_node("animation.math", "m2")
        graph.connect("m1", "value", "m2", "a")
        with self.assertRaises(NodeGraphError) as ctx:
            graph.connect("m2", "value", "m1", "a")
        self.assertIn("cycle", str(ctx.exception))
        self.assertIsNone(graph.find_cycle())

    def test_cycle_in_loaded_file_is_reported(self):
        data = {
            "schema_version": 2, "name": "bad",
            "nodes": [
                {"node_id": "m1", "type_id": "animation.math", "params": {}},
                {"node_id": "m2", "type_id": "animation.math", "params": {}},
            ],
            "connections": [
                {"from_node": "m1", "from_socket": "value",
                 "to_node": "m2", "to_socket": "a"},
                {"from_node": "m2", "from_socket": "value",
                 "to_node": "m1", "to_socket": "a"},
            ],
            "groups": [],
        }
        with self.assertRaises(NodeGraphError):
            NodeGraph.from_dict(data)
        graph = NodeGraph.from_dict(data, validate=False)
        cycle = graph.find_cycle()
        self.assertIsNotNone(cycle)
        self.assertEqual(cycle[0], cycle[-1])
        codes = {i.code for i in graph.validate()}
        self.assertIn("cycle", codes)
        with self.assertRaises(NodeGraphError):
            graph.evaluate()

    def test_validate_missing_required_and_unknown_param(self):
        graph = NodeGraph()
        graph.add_node("animation.blend_pose", "blend")
        issues = graph.validate()
        self.assertEqual({i.code for i in issues}, {"missing_input"})
        self.assertFalse(graph.is_valid())
        with self.assertRaises(NodeGraphError):
            graph.add_node("animation.ease", "e", {"bogus": 1})
        with self.assertRaises(NodeGraphError):
            graph.set_param("blend", "bogus", 1)

    def test_remove_node_cleans_connections_and_group(self):
        graph = NodeGraph()
        graph.add_node("animation.constant", "a")
        graph.add_node("animation.ease", "b")
        graph.connect("a", "value", "b", "t")
        graph.create_group("g", "Group", ["a", "b"])
        graph.remove_node("a")
        self.assertEqual(graph.connections, [])
        self.assertEqual(graph.groups["g"].node_ids, ["b"])

    def test_groups_membership_rules_and_bounds(self):
        graph = NodeGraph()
        graph.add_node("animation.constant", "a", position=(0, 0))
        graph.add_node("animation.constant", "b", position=(10, 5))
        graph.create_group("g1", "One", ["a"])
        graph.create_group("g2", "Two")
        with self.assertRaises(NodeGraphError):
            graph.add_to_group("g2", "a")  # already grouped
        graph.add_to_group("g1", "b")
        self.assertEqual(graph.group_bounds("g1"), (0.0, 0.0, 10.0, 5.0))
        graph.dissolve_group("g1")
        self.assertIsNone(graph.nodes["a"].group_id)
        self.assertTrue(graph.is_valid())


class NodeGraphEvalTests(unittest.TestCase):
    def build_pose_graph(self):
        graph = NodeGraph("pose")
        graph.add_node("animation.pose_constant", "idle",
                       {"channels": {"arm": 0.0, "leg": 10.0}})
        graph.add_node("animation.pose_constant", "wave",
                       {"channels": {"arm": 90.0, "head": 5.0}})
        graph.add_node("animation.constant", "w", {"value": 0.25})
        graph.add_node("animation.blend_pose", "blend")
        graph.connect("idle", "pose", "blend", "a")
        graph.connect("wave", "pose", "blend", "b")
        graph.connect("w", "value", "blend", "weight")
        return graph

    def test_real_evaluation_pose_blend(self):
        result = self.build_pose_graph().evaluate()
        pose = result.output("blend", "pose")
        self.assertAlmostEqual(pose["arm"], 22.5)
        self.assertAlmostEqual(pose["leg"], 7.5)   # missing in b -> 0
        self.assertAlmostEqual(pose["head"], 1.25)

    def test_deterministic_order_and_values(self):
        graph = self.build_pose_graph()
        first = graph.evaluate(use_cache=False)
        second = graph.evaluate(use_cache=False)
        self.assertEqual(first.order, second.order)
        self.assertEqual(first.outputs, second.outputs)
        # topological: sources before blend
        self.assertLess(first.order.index("idle"), first.order.index("blend"))

    def test_cache_and_downstream_invalidation(self):
        graph = self.build_pose_graph()
        graph.evaluate()
        again = graph.evaluate()
        self.assertEqual(again.cache_misses, 0)
        self.assertEqual(again.cache_hits, 4)
        counts = {n: graph.eval_count(n) for n in graph.nodes}
        graph.set_param("w", "value", 0.5)
        result = graph.evaluate()
        # only w and its downstream (blend) re-evaluate
        self.assertEqual(graph.eval_count("idle"), counts["idle"])
        self.assertEqual(graph.eval_count("wave"), counts["wave"])
        self.assertEqual(graph.eval_count("w"), counts["w"] + 1)
        self.assertEqual(graph.eval_count("blend"), counts["blend"] + 1)
        self.assertAlmostEqual(result.output("blend", "pose")["arm"], 45.0)
        # no-op param edit keeps cache
        graph.set_param("w", "value", 0.5)
        self.assertEqual(graph.evaluate().cache_misses, 0)

    def test_context_time_node_and_cache_key(self):
        graph = NodeGraph()
        graph.add_node("animation.time", "time",
                       {"speed": 2.0, "loop": True})
        graph.add_node("animation.ease", "ease", {"mode": "linear"})
        graph.connect("time", "phase", "ease", "t")
        r1 = graph.evaluate(context=EvalContext(frame=6, time=0.25, fps=24))
        self.assertAlmostEqual(r1.output("time", "time"), 0.5)
        self.assertEqual(r1.output("time", "frame"), 6)
        r2 = graph.evaluate(context=EvalContext(frame=12, time=0.5, fps=24))
        self.assertAlmostEqual(r2.output("ease", "value"), 0.0)  # phase wraps
        self.assertEqual(r2.cache_hits, 0)  # context change invalidates

    def test_int_promotion_and_math_and_clamp(self):
        graph = NodeGraph()
        graph.add_node("animation.constant_int", "n", {"value": 3})
        graph.add_node("animation.clamp", "clamp",
                       {"minimum": 0.0, "maximum": 2.0})
        graph.connect("n", "value", "clamp", "value")
        result = graph.evaluate()
        self.assertEqual(result.output("clamp", "value"), 2.0)
        self.assertIsInstance(result.output("clamp", "value"), float)

    def test_ease_modes_and_curve(self):
        graph = NodeGraph()
        graph.add_node("animation.constant", "half", {"value": 0.5})
        for mode, expected in (("linear", 0.5), ("ease_in", 0.25),
                               ("ease_out", 0.75), ("smoothstep", 0.5),
                               ("stepped", 0.0)):
            graph.add_node("animation.ease", f"e_{mode}", {"mode": mode})
            graph.connect("half", "value", f"e_{mode}", "t")
            result = graph.evaluate(targets=[f"e_{mode}"])
            self.assertAlmostEqual(result.output(f"e_{mode}", "value"),
                                   expected, msg=mode)
        graph.add_node("animation.keyframe_curve", "curve",
                       {"keys": [[0, 0], [1, 10], [2, 10]], "mode": "linear"})
        graph.add_node("animation.constant", "t", {"value": 0.5})
        graph.connect("t", "value", "curve", "time")
        self.assertAlmostEqual(
            graph.evaluate(targets=["curve"]).output("curve", "value"), 5.0)

    def test_scene_transform_matrix_and_camera_basis(self):
        graph = NodeGraph()
        graph.add_node("scene.vec3_constant", "pos", {"value": [1, 2, 3]})
        graph.add_node("scene.transform", "obj", {"name": "hero"})
        graph.connect("pos", "value", "obj", "position")
        scene = graph.evaluate().output("obj", "scene")
        self.assertEqual(scene["matrix"][0][3], 1.0)
        self.assertEqual(scene["matrix"][3], [0.0, 0.0, 0.0, 1.0])
        graph.add_node("scene.camera", "cam")
        camera = graph.evaluate(targets=["cam"]).output("cam", "scene")
        forward = camera["forward"]
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in forward)), 1.0)
        self.assertLess(forward[2], 0)  # looking from +z toward origin

    def test_effects_grade_and_particles_deterministic(self):
        graph = NodeGraph()
        graph.add_node("scene.color_constant", "col",
                       {"color": [0.5, 0.25, 0.0]})
        graph.add_node("effects.color_grade", "grade",
                       {"exposure": 2.0, "saturation": 1.0, "contrast": 1.0})
        graph.connect("col", "color", "grade", "color")
        graded = graph.evaluate().output("grade", "color")
        self.assertEqual(graded, (1.0, 0.5, 0.0))
        graph.add_node("effects.particle_burst", "burst",
                       {"count": 8, "seed": 7, "lifetime": 2.0})
        graph.add_node("animation.constant", "t", {"value": 1.0})
        graph.connect("t", "value", "burst", "time")
        first = graph.evaluate(targets=["burst"], use_cache=False)
        second = graph.evaluate(targets=["burst"], use_cache=False)
        self.assertEqual(first.outputs, second.outputs)
        particles = first.output("burst", "effect")["particles"]
        self.assertEqual(len(particles), 8)
        self.assertAlmostEqual(particles[0]["alpha"], 0.5)

    def test_production_settings_export_and_qc_gate(self):
        graph = NodeGraph()
        graph.add_node("production.render_settings", "render",
                       {"width": 1920, "height": 1080, "fps": 24.0})
        graph.add_node("animation.constant", "dur", {"value": 2.5})
        graph.add_node("production.export_plan", "export",
                       {"format": "mp4", "path": "out.mp4"})
        graph.connect("render", "settings", "export", "settings")
        graph.connect("dur", "value", "export", "duration")
        result = graph.evaluate()
        settings = result.output("render", "settings")
        self.assertAlmostEqual(settings["aspect"], 16 / 9)
        self.assertEqual(result.output("export", "frames"), 60)
        graph.add_node("animation.constant", "score", {"value": 0.9})
        graph.add_node("production.qc_gate", "gate", {"threshold": 0.8})
        graph.connect("score", "value", "gate", "value")
        gate = graph.evaluate(targets=["gate"])
        self.assertTrue(gate.output("gate", "passed"))
        self.assertAlmostEqual(gate.output("gate", "margin"), 0.1)

    def test_muted_bypass(self):
        graph = NodeGraph()
        graph.add_node("animation.constant", "a", {"value": 0.5})
        graph.add_node("animation.ease", "ease", {"mode": "ease_in"})
        graph.connect("a", "value", "ease", "t")
        self.assertAlmostEqual(
            graph.evaluate().output("ease", "value"), 0.25)
        graph.set_muted("ease", True)
        self.assertAlmostEqual(
            graph.evaluate().output("ease", "value"), 0.5)

    def test_profiling_report(self):
        result = self.build_pose_graph().evaluate()
        profile = result.profile_dict()
        self.assertEqual(len(profile["nodes"]), 4)
        self.assertGreaterEqual(profile["total_milliseconds"], 0.0)
        self.assertEqual(len(result.slowest(2)), 2)

    def test_custom_node_type_registration(self):
        registry = NodeRegistry()
        registry.register(NodeTypeDef(
            "utility.double", "utility",
            (SocketDef("value", "float", default=0.0),),
            (SocketDef("value", "float"),),
            lambda i, p, c: {"value": i["value"] * 2}))
        with self.assertRaises(NodeGraphError):
            registry.register(registry.get("utility.double"))
        graph = NodeGraph(registry=registry)
        graph.add_node("animation.constant", "a", {"value": 21.0})
        graph.add_node("utility.double", "d")
        graph.connect("a", "value", "d", "value")
        self.assertEqual(graph.evaluate().output("d", "value"), 42.0)


class NodeGraphSerializationTests(unittest.TestCase):
    def test_round_trip_and_hash(self):
        graph = NodeGraph("rt")
        graph.add_node("animation.constant", "a", {"value": 0.5},
                       position=(3, 4))
        graph.add_node("animation.ease", "b")
        graph.connect("a", "value", "b", "t")
        graph.create_group("g", "Group", ["a", "b"])
        data = graph.to_dict()
        json.dumps(data)  # must be JSON-safe
        loaded = NodeGraph.from_dict(json.loads(json.dumps(data)))
        self.assertEqual(loaded.content_hash(), graph.content_hash())
        self.assertEqual(loaded.evaluate().output("b", "value"),
                         graph.evaluate().output("b", "value"))

    def test_v1_migration(self):
        v1 = {
            "version": 1, "name": "legacy",
            "nodes": [
                {"id": "a", "kind": "animation.constant",
                 "props": {"value": 0.5}, "pos": [0, 0]},
                {"id": "b", "kind": "anim.ease",
                 "props": {"mode": "linear", "amount": 2.0}},
            ],
            "links": [["a", "value", "b", "t"]],
        }
        migrated = migrate_graph_dict(v1)
        self.assertEqual(migrated["schema_version"], 2)
        graph = NodeGraph.from_dict(v1)
        self.assertEqual(graph.nodes["b"].type_id, "animation.ease")
        self.assertEqual(graph.nodes["b"].params["strength"], 2.0)
        self.assertAlmostEqual(graph.evaluate().output("b", "value"), 1.0)

    def test_future_version_refused(self):
        with self.assertRaises(NodeGraphError):
            migrate_graph_dict({"schema_version": 99, "nodes": []})


# ----------------------------------------------------------------------
class TimelineInterpolationTests(unittest.TestCase):
    def track(self, mode="linear"):
        track = Track("arm")
        track.add_key(0.0, 0.0, interpolation=mode)
        track.add_key(1.0, 10.0)
        return track

    def test_linear_stepped_eased(self):
        self.assertAlmostEqual(self.track("linear").sample(0.5), 5.0)
        self.assertAlmostEqual(self.track("stepped").sample(0.99), 0.0)
        self.assertAlmostEqual(self.track("stepped").sample(1.0), 10.0)
        self.assertAlmostEqual(self.track("ease_in").sample(0.5), 2.5)
        self.assertAlmostEqual(self.track("ease_out").sample(0.5), 7.5)
        self.assertAlmostEqual(self.track("smoothstep").sample(0.5), 5.0)

    def test_clamp_outside_range_and_empty(self):
        track = self.track()
        self.assertEqual(track.sample(-5), 0.0)
        self.assertEqual(track.sample(99), 10.0)
        self.assertIsNone(Track("empty").sample(0.0))
        track.muted = True
        self.assertIsNone(track.sample(0.5))

    def test_bezier_handles(self):
        track = Track("curve")
        # Symmetric handles -> midpoint is the value midpoint.
        track.add_key(0.0, 0.0, interpolation="bezier",
                      out_handle=(0.25, 0.0))
        track.add_key(1.0, 10.0, in_handle=(-0.25, 0.0))
        self.assertAlmostEqual(track.sample(0.5), 5.0, places=6)
        self.assertLess(track.sample(0.25), 2.5)  # slow start
        self.assertAlmostEqual(cubic_bezier(0, 0, 1, 1, 0.5), 0.5)
        # Overshoot handles push past the end value mid-segment.
        track2 = Track("over")
        track2.add_key(0.0, 0.0, interpolation="bezier",
                       out_handle=(0.2, 1.4))
        track2.add_key(1.0, 10.0, in_handle=(-0.2, 0.4))
        self.assertGreater(track2.sample(0.6), 10.0)

    def test_tuple_values(self):
        track = Track("pos")
        track.add_key(0.0, (0.0, 0.0, 0.0))
        track.add_key(2.0, (2.0, 4.0, 6.0))
        self.assertEqual(track.sample(1.0), (1.0, 2.0, 3.0))

    def test_key_editing_guards(self):
        track = self.track()
        track.add_key(0.0, 99.0)  # replace
        self.assertEqual(track.sample(0.0), 99.0)
        with self.assertRaises(TimelineError):
            track.add_key(0.0, 1.0, replace=False)
        with self.assertRaises(TimelineError):
            track.move_key(0.0, 1.0)  # collision
        track.move_key(0.0, 0.25)
        self.assertEqual([k.time for k in track.keys], [0.25, 1.0])
        track.delete_key(0.25)
        with self.assertRaises(TimelineError):
            track.delete_key(0.25)
        track.locked = True
        with self.assertRaises(TimelineError):
            track.add_key(2.0, 1.0)


class TimelineOpsTests(unittest.TestCase):
    def build(self):
        timeline = TimelinePro("shot", fps=24, duration=4.0)
        arm = timeline.add_track("arm")
        arm.add_key(0.0, 0.0)
        arm.add_key(1.0, 10.0)
        arm.add_key(2.0, 0.0)
        timeline.add_track("leg").add_key(0.0, 5.0)
        return timeline

    def test_sample_and_frame(self):
        timeline = self.build()
        self.assertEqual(timeline.sample(0.5), {"arm": 5.0, "leg": 5.0})
        self.assertEqual(timeline.sample_frame(12)["arm"], 5.0)
        self.assertEqual(timeline.frame_count, 96)

    def test_copy_shift_scale_delete_keys(self):
        timeline = self.build()
        copied = timeline.copy_keys("arm", 0.0, 1.0, dest_time=3.0)
        self.assertEqual([k.time for k in copied], [3.0, 4.0])
        timeline.shift_keys("arm", 0.5, t0=3.0, t1=4.0)
        self.assertEqual(timeline.track("arm").keys[-1].time, 4.5)
        with self.assertRaises(TimelineError):
            timeline.shift_keys("arm", -10.0)
        timeline.scale_keys("arm", 2.0, anchor=0.0, t0=0.0, t1=2.0)
        times = [k.time for k in timeline.track("arm").keys]
        self.assertIn(2.0, times)
        self.assertIn(4.0, times)
        removed = timeline.delete_keys("arm", 3.0, 5.0)
        self.assertTrue(removed)
        # copy to another track
        timeline.copy_keys("arm", 0.0, 0.0, dest_time=1.0, dest_track="leg")
        self.assertEqual(timeline.track("leg").sample(1.0), 0.0)

    def test_retime_everything(self):
        timeline = self.build()
        timeline.add_clip(Clip("walk", "body", start=1.0, duration=2.0,
                               source_in=0.5, blend_in=0.2))
        timeline.add_marker(1.0, "hit")
        timeline.retime(2.0)
        self.assertEqual(timeline.duration, 8.0)
        self.assertEqual(timeline.track("arm").keys[1].time, 2.0)
        clip = timeline.clip("walk")
        self.assertEqual((clip.start, clip.duration), (2.0, 4.0))
        self.assertEqual(clip.source_in, 0.5)      # source time unmoved
        self.assertAlmostEqual(clip.speed, 0.5)    # same source range
        self.assertEqual(timeline.markers[0].time, 2.0)
        with self.assertRaises(TimelineError):
            timeline.retime(0)

    def test_markers(self):
        timeline = self.build()
        timeline.add_marker(2.0, "b")
        timeline.add_marker(1.0, "a", note="contact")
        self.assertEqual([m.name for m in timeline.markers], ["a", "b"])
        self.assertEqual(timeline.next_marker(1.0).name, "b")
        self.assertEqual(timeline.previous_marker(2.0).name, "a")
        self.assertEqual(len(timeline.markers_between(0, 1.5)), 1)
        timeline.remove_marker("a")
        with self.assertRaises(TimelineError):
            timeline.remove_marker("a")

    def test_serialization_round_trip_and_v1(self):
        timeline = self.build()
        timeline.add_clip(Clip("walk", "body", 0.0, 2.0, loop=True))
        timeline.add_marker(0.5, "start")
        data = json.loads(json.dumps(timeline.to_dict()))
        loaded = TimelinePro.from_dict(data)
        self.assertEqual(loaded.content_hash(), timeline.content_hash())
        v1 = {"version": 1, "name": "old", "fps": 30, "duration": 2,
              "tracks": {"arm": [[0, 0, "stepped"], [1, 10]]}}
        migrated = TimelinePro.from_dict(v1)
        self.assertEqual(migrated.track("arm").sample(0.5), 0.0)
        self.assertEqual(migrate_timeline_dict(v1)["schema_version"], 2)
        with self.assertRaises(TimelineError):
            migrate_timeline_dict({"schema_version": 99})


class ClipTests(unittest.TestCase):
    def test_trim_loop_reverse_speed(self):
        clip = Clip("walk", "body", start=1.0, duration=2.0,
                    source_in=0.5, source_duration=10.0)
        self.assertEqual(clip.source_time_at(1.0), 0.5)
        self.assertEqual(clip.source_time_at(2.0), 1.5)
        self.assertIsNone(clip.source_time_at(3.0))
        clip.trim(start_delta=0.5)
        self.assertEqual((clip.start, clip.duration, clip.source_in),
                         (1.5, 1.5, 1.0))
        looped = Clip("loop", "body", 0.0, 4.0, source_in=1.0, loop=True,
                      source_duration=3.0)
        # trimmed source is 2s (1..3); t=3.5 wraps to 1 + 1.5
        self.assertEqual(looped.loop_span, 2.0)
        self.assertEqual(looped.source_time_at(3.5), 2.5)
        self.assertEqual(looped.source_time_at(2.0), 1.0)  # wrap point
        explicit = Clip("loop2", "body", 0.0, 4.0, loop=True,
                        loop_length=0.5)
        self.assertEqual(explicit.source_time_at(1.25), 0.25)
        fast = Clip("fast", "body", 0.0, 1.0, speed=2.0)
        self.assertEqual(fast.source_time_at(0.5), 1.0)
        reversed_clip = Clip("rev", "body", 0.0, 2.0, source_in=1.0,
                             reverse=True)
        self.assertEqual(reversed_clip.source_time_at(0.0), 3.0)
        self.assertAlmostEqual(reversed_clip.source_time_at(1.0), 2.0)

    def test_trim_past_source_refused(self):
        clip = Clip("a", "body", 0.0, 2.0, source_duration=2.0)
        with self.assertRaises(TimelineError):
            clip.trim(end_delta=1.0)
        clip.loop = True
        clip.trim(end_delta=1.0)  # loop makes extension legal
        self.assertEqual(clip.duration, 3.0)

    def test_blend_fades_and_lane_blending(self):
        timeline = TimelinePro(duration=4.0)
        timeline.add_clip(Clip("a", "body", 0.0, 2.0, blend_out=1.0))
        timeline.add_clip(Clip("b", "body", 1.0, 2.0, blend_in=1.0))
        values = {"a": 0.0, "b": 10.0}
        blended, total = timeline.sample_lane(
            "body", 1.5, lambda clip, t: values[clip.name])
        self.assertAlmostEqual(blended, 5.0)  # equal smoothstep weights
        self.assertAlmostEqual(total, 1.0)
        self.assertIsNone(timeline.sample_lane("body", 3.5,
                                               lambda c, t: 0.0))
        self.assertEqual(len(timeline.overlapping_clips("body")), 1)

    def test_split_clip(self):
        timeline = TimelinePro(duration=4.0)
        timeline.add_clip(Clip("walk", "body", 0.0, 2.0, source_in=1.0))
        left, right = timeline.split_clip("walk", 0.5)
        self.assertEqual(left.duration, 0.5)
        self.assertEqual(right.start, 0.5)
        self.assertEqual(right.source_in, 1.5)
        with self.assertRaises(TimelineError):
            timeline.split_clip("walk", 5.0)


class AutosaveTests(unittest.TestCase):
    def build(self, value=1.0):
        timeline = TimelinePro("auto", duration=2.0)
        timeline.add_track("arm").add_key(0.0, value)
        return timeline

    def test_save_load_and_backup_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shot.autosave.json"
            saver = Autosaver(path, interval_seconds=10)
            saver.save(self.build(1.0), saved_at=100.0)
            loaded, source = saver.load()
            self.assertEqual(source, "main")
            self.assertEqual(loaded.track("arm").sample(0.0), 1.0)
            saver.save(self.build(2.0), saved_at=200.0)
            self.assertTrue(saver.backup_path.exists())
            # Simulate a torn/corrupt main file after a crash.
            path.write_bytes(b'{"payload": corrupted')
            recovered, source = saver.load()
            self.assertEqual(source, "backup")
            self.assertEqual(recovered.track("arm").sample(0.0), 1.0)
            # Corrupt both -> loud failure, recoverable() False.
            saver.backup_path.write_bytes(b"junk")
            self.assertFalse(saver.recoverable())
            with self.assertRaises(TimelineError):
                saver.load()

    def test_checksum_tamper_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.json"
            saver = Autosaver(path)
            saver.save(self.build(), saved_at=0.0)
            envelope = json.loads(path.read_text())
            envelope["payload"]["duration"] = 999.0  # tamper, stale checksum
            path.write_text(json.dumps(envelope))
            with self.assertRaises(TimelineError):
                saver.load()

    def test_maybe_save_interval_and_dirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            saver = Autosaver(Path(tmp) / "a.json", interval_seconds=60)
            timeline = self.build()
            self.assertTrue(saver.maybe_save(timeline, now=0.0))
            self.assertFalse(saver.maybe_save(timeline, now=30.0))  # clean
            timeline.track("arm").add_key(1.0, 5.0)
            self.assertFalse(saver.maybe_save(timeline, now=30.0))  # too soon
            self.assertTrue(saver.maybe_save(timeline, now=61.0))
            self.assertTrue(saver.maybe_save(timeline, now=62.0, force=True))

    def test_no_temp_files_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            saver = Autosaver(Path(tmp) / "sub" / "a.json")
            saver.save(self.build(), saved_at=0.0)
            saver.save(self.build(2.0), saved_at=1.0)
            names = sorted(p.name for p in Path(tmp, "sub").iterdir())
            self.assertEqual(names, ["a.json", "a.json.bak"])


# ----------------------------------------------------------------------
class ShotContinuityTests(unittest.TestCase):
    def test_clean_sequence_passes(self):
        shots = [
            Shot("s1", 0, 48, camera="A", characters=("hero",),
                 screen_direction="left_to_right", axis_side="left",
                 framing="wide"),
            Shot("s2", 48, 96, camera="B", characters=("hero",),
                 screen_direction="left_to_right", axis_side="left",
                 framing="closeup"),
        ]
        report = check_shot_continuity(shots)
        self.assertTrue(report.passed)
        self.assertEqual(report.issues, [])

    def test_axis_direction_jumpcut_prop_and_gap(self):
        shots = [
            Shot("s1", 0, 48, camera="A", characters=("hero", "villain"),
                 props={"cup": "full"}, screen_direction="left_to_right",
                 axis_side="left", framing="medium"),
            Shot("s2", 60, 66, camera="A", characters=("hero",),
                 props={"cup": "empty"}, screen_direction="right_to_left",
                 axis_side="right", framing="medium"),
        ]
        report = check_shot_continuity(shots)
        codes = {i.code for i in report.issues}
        self.assertTrue({"axis_crossed", "screen_direction_flip",
                         "prop_state_change", "timeline_gap",
                         "shot_too_short", "character_exits"} <= codes)

    def test_overlap_is_error(self):
        shots = [Shot("a", 0, 50), Shot("b", 40, 90)]
        report = check_shot_continuity(shots)
        self.assertFalse(report.passed)
        self.assertEqual(len(report.by_code("shots_overlap")), 1)


class FootAndClippingTests(unittest.TestCase):
    def test_foot_slide_grouped_and_clean_contact(self):
        samples = []
        for frame in range(10):
            samples.append(FootSample(frame, "left", x=frame * 0.02, y=0.0,
                                      contact=True))  # 0.48 u/s slide
            samples.append(FootSample(frame, "right", x=1.0, y=0.0,
                                      contact=True))  # planted
        report = check_foot_slide(samples, fps=24)
        slides = report.by_code("foot_slide")
        self.assertEqual(len(slides), 1)
        self.assertEqual(slides[0].details["foot"], "left")
        self.assertAlmostEqual(report.metrics["peak_contact_speed"], 0.48)

    def test_penetration_and_floating(self):
        samples = [FootSample(0, "left", 0, -0.05, contact=True),
                   FootSample(1, "left", 0, 0.10, contact=True)]
        report = check_foot_slide(samples)
        self.assertEqual(len(report.by_code("foot_penetration")), 1)
        self.assertEqual(len(report.by_code("foot_floating")), 1)
        self.assertFalse(report.passed)

    def test_box_clipping_and_ignore_pairs(self):
        boxes = [
            Box("hero", 0, (0, 0, 0), (1, 2, 1)),
            Box("wall", 0, (0.5, 0, 0), (2, 2, 1)),
            Box("far", 0, (5, 0, 0), (6, 2, 1)),
            Box("hero", 1, (0, 0, 0), (1, 2, 1)),
            Box("wall", 1, (2, 0, 0), (3, 2, 1)),  # touching, no overlap
        ]
        report = check_box_clipping(boxes)
        self.assertEqual(len(report.by_code("box_clipping")), 1)
        ignored = check_box_clipping(boxes, ignore_pairs=[("hero", "wall")])
        self.assertEqual(ignored.issues, [])

    def test_frame_bounds(self):
        report = check_frame_bounds([
            {"name": "hero", "frame": 0, "x": 0.5, "y": 0.5},
            {"name": "hand", "frame": 0, "x": 1.05, "y": 0.5},
        ], margin=0.05)
        self.assertEqual(len(report.by_code("out_of_frame")), 1)


class FrameMetricTests(unittest.TestCase):
    def test_black_duplicate_flicker_blown(self):
        frames = [solid((100, 100, 100)), solid((100, 100, 100)),
                  solid((0, 0, 0)), solid((120, 120, 120)),
                  solid((40, 40, 40)), solid((120, 120, 120)),
                  solid((255, 255, 255))]
        report, metrics = check_frames(frames)
        codes = [i.code for i in report.issues]
        self.assertIn("duplicate_frame", codes)
        self.assertIn("black_frame", codes)
        self.assertIn("flicker", codes)
        self.assertIn("blown_frame", codes)
        self.assertFalse(report.passed)  # black frame is an error
        self.assertEqual(metrics[2].black_fraction, 1.0)
        self.assertEqual(metrics[1].diff_from_previous, 0.0)

    def test_moving_frames_are_clean_and_sharpness(self):
        frames = []
        for i in range(6):
            image = solid((30, 30, 30))
            for x in range(i * 8, i * 8 + 8):
                for y in range(36):
                    image.putpixel((x, y), (220, 220, 220))
            frames.append(image)
        report, metrics = check_frames(frames)
        self.assertEqual(report.issues, [])
        self.assertGreater(metrics[0].sharpness, 0)

    def test_size_mismatch_and_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, size in enumerate(((64, 36), (32, 36))):
                path = Path(tmp) / f"f{i}.png"
                solid((90, 90, 90), size).save(path)
                paths.append(path)
            report, _ = check_frames(paths, expected_size=(64, 36))
            codes = {i.code for i in report.issues}
            self.assertIn("frame_size_varies", codes)
            self.assertIn("frame_size_mismatch", codes)
            with self.assertRaises(QCError):
                analyze_frames([Path(tmp) / "missing.png"])


class AudioQCTests(unittest.TestCase):
    def test_clipping_silence_dc(self):
        loud = [1.0, -1.0] * 500
        report, metrics = check_audio(samples=loud)
        self.assertEqual(len(report.by_code("audio_clipping")), 1)
        self.assertAlmostEqual(metrics.peak, 1.0)
        quiet = [0.0001] * 1000
        report, _ = check_audio(samples=quiet)
        self.assertEqual(len(report.by_code("audio_mostly_silent")), 1)
        offset = [0.2 + 0.01 * math.sin(i) for i in range(1000)]
        report, metrics = check_audio(samples=offset)
        self.assertEqual(len(report.by_code("audio_dc_offset")), 1)
        healthy = [0.5 * math.sin(i / 10) for i in range(2000)]
        report, metrics = check_audio(samples=healthy)
        self.assertEqual(report.issues, [])
        self.assertLess(metrics.peak_dbfs, -0.3)

    def test_wav_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tone.wav"
            samples = [int(0.5 * 32767 * math.sin(i / 8))
                       for i in range(4800)]
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(48000)
                handle.writeframes(struct.pack(f"<{len(samples)}h", *samples))
            read, rate, channels = read_wav_samples(path)
            self.assertEqual((rate, channels, len(read)), (48000, 1, 4800))
            report, metrics = check_audio(wav_path=path)
            self.assertEqual(report.issues, [])
            self.assertAlmostEqual(
                report.metrics["audio"]["duration_seconds"], 0.1)
            with self.assertRaises(QCError):
                check_audio()  # neither input
            with self.assertRaises(QCError):
                analyze_audio([])


class ExportAndContactSheetTests(unittest.TestCase):
    def test_export_match_and_mismatches(self):
        expected = {"width": 1920, "height": 1080, "fps": 24.0,
                    "duration_frames": 240, "codec": "h264",
                    "has_audio": True}
        self.assertTrue(check_export(expected, dict(expected)).passed)
        actual = dict(expected, width=1280, fps=30.0,
                      duration_frames=200, codec="vp9")
        del actual["has_audio"]
        report = check_export(expected, actual)
        codes = {i.code for i in report.issues}
        self.assertTrue({"export_width_mismatch", "export_fps_mismatch",
                         "export_duration_mismatch",
                         "export_codec_mismatch",
                         "export_missing_field"} <= codes)
        # within tolerance passes
        near = dict(expected, fps=24.005, duration_frames=241)
        self.assertTrue(check_export(expected, near).passed)

    def test_contact_sheet_grid_and_labels(self):
        frames = [solid((i * 30, 0, 0)) for i in range(7)]
        sheet = make_contact_sheet(frames, columns=4, thumb_width=80,
                                   thumb_height=45,
                                   labels=[f"f{i}" for i in range(7)])
        self.assertEqual(sheet.size, (320, 2 * (45 + 18)))
        with tempfile.TemporaryDirectory() as tmp:
            path = save_contact_sheet(frames, Path(tmp) / "sheet.png",
                                      columns=2)
            self.assertTrue(path.exists())
        with self.assertRaises(QCError):
            make_contact_sheet([])
        with self.assertRaises(QCError):
            make_contact_sheet(frames, labels=["only one"])


class AIProviderPrivacyTests(unittest.TestCase):
    class UploadProvider:
        name = "cloud-eyes"
        requires_upload = True

        def analyze(self, context):  # pragma: no cover - must not run
            raise AssertionError("upload provider was called")

    def test_upload_provider_blocked_by_default(self):
        report = run_ai_qc(self.UploadProvider(), {"frame_metrics": []})
        self.assertEqual(
            len(report.by_code("ai_provider_blocked_privacy")), 1)

    def test_pixels_scrubbed_unless_allowed(self):
        seen = {}

        class Spy:
            name = "spy"
            requires_upload = False

            def analyze(self, context):
                seen.update(context)
                return []

        run_ai_qc(Spy(), {"frames": [1, 2, 3], "frame_metrics": []})
        self.assertNotIn("frames", seen)
        seen.clear()
        run_ai_qc(Spy(), {"frames": [1, 2, 3]},
                  PrivacyPolicy(allow_frame_pixels=True, max_frames=2))
        self.assertEqual(seen["frames"], [1, 2])

    def test_local_heuristic_findings(self):
        context = {
            "frame_metrics": [
                {"index": 0, "sharpness": 20.0, "mean_luminance": 100.0},
                {"index": 1, "sharpness": 1.0, "mean_luminance": 105.0},
                {"index": 2, "sharpness": 22.0, "mean_luminance": 190.0},
            ],
            "audio": {"rms_dbfs": -40.0},
            "shots": [{"duration_seconds": 2.0}] * 3,
        }
        report = run_ai_qc(LocalHeuristicProvider(), context)
        codes = {i.code for i in report.issues}
        self.assertTrue({"ai_soft_frame", "ai_exposure_drift",
                         "ai_audio_quiet", "ai_metronomic_cutting"} <= codes)


class AggregateQCTests(unittest.TestCase):
    def test_run_director_qc_merges_everything(self):
        shots = [Shot("s1", 0, 48, characters=("hero",))]
        frames = [solid((100, 100, 100)), solid((0, 0, 0))]
        report = run_director_qc(
            shots=shots, frames=frames,
            audio_samples=[0.5 * math.sin(i / 10) for i in range(500)],
            expected_export={"width": 64, "height": 36},
            actual_export={"width": 64, "height": 36},
            ai_provider=LocalHeuristicProvider())
        self.assertFalse(report.passed)  # black frame
        self.assertEqual(len(report.by_code("black_frame")), 1)
        self.assertEqual(report.metrics["ai_provider"], "local-heuristic")
        data = report.to_dict()
        json.dumps(data)
        self.assertIn("FAIL", report.summary())


if __name__ == "__main__":
    unittest.main()
