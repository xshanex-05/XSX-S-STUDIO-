"""Clip engine tests: tracks, markers/events, blend in/out,
speed/reverse/loop/remap, layered + additive + group-mask
blending over pose dicts.

Run:  python3 -m unittest tests.test_clip_engine -v
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.clip_engine import (Clip, ClipEngine, ClipInstance,
                                   Layer, Marker, TimeRemap, Track,
                                   additive_pose, blend_layers,
                                   blend_poses, channel_group,
                                   crossfade_poses, resolve_mask)
from animation.curves import IDENTITY_QUAT


def wave_clip():
    return Clip("wave", tracks=[
        Track("arm_r_raise", [(0.0, 0.0, "smooth"),
                              (0.5, 120.0, "smooth"),
                              (1.5, 120.0, "smooth"),
                              (2.0, 0.0)]),
        Track("leg_l_swing", [(0.0, 0.0, "linear"),
                              (2.0, 10.0)]),
        Track("face.blink", [(0.0, 0.0, "linear"),
                             (2.0, 1.0)]),
        Track("coat_hem_sway", [(0.0, 0.0, "linear"),
                                (2.0, -4.0)]),
    ], markers=[Marker(0.5, "apex")],
        events=[Marker(0.5, "whoosh"), Marker(1.5, "settle")])


class TestTrackClip(unittest.TestCase):
    def test_track_sampling_and_clamp(self):
        track = Track("x", [(0.0, 0.0, "linear"), (2.0, 10.0)])
        self.assertEqual(track.sample(-1), 0.0)
        self.assertEqual(track.sample(1.0), 5.0)
        self.assertEqual(track.sample(99), 10.0)
        stepped = Track("x", [(0.0, 1.0, "stepped"), (1.0, 2.0)])
        self.assertEqual(stepped.sample(0.999), 1.0)
        self.assertEqual(stepped.sample(1.0), 2.0)
        vec = Track("pos", [(0.0, (0, 0), "linear"),
                            (1.0, (2, 4))])
        self.assertEqual(vec.sample(0.5), (1.0, 2.0))

    def test_quat_track_slerps(self):
        z90 = (math.cos(math.pi / 4), 0, 0, math.sin(math.pi / 4))
        track = Track("head_quat", [(0.0, IDENTITY_QUAT, "linear"),
                                    (1.0, z90)])
        self.assertTrue(track.quat)
        mid = track.sample(0.5)
        self.assertAlmostEqual(mid[0], math.cos(math.pi / 8))
        self.assertAlmostEqual(
            math.sqrt(sum(v * v for v in mid)), 1.0)

    def test_track_validation(self):
        with self.assertRaises(ValueError):
            Track("x", [])
        with self.assertRaises(ValueError):
            Track("x", [(1.0, 0.0), (0.5, 1.0)])
        with self.assertRaises(ValueError):
            Track("x", [(0.0, 0.0), (1.0, (1.0, 2.0))])
        with self.assertRaises(ValueError):
            Track("x", [(0.0, (1.0, 2.0)), (1.0, (1.0, 2.0, 3.0))])
        with self.assertRaises(ValueError):
            Track("head_quat", [(0.0, (1.0, 0.0)),
                                (1.0, (1.0, 0.0))])
        with self.assertRaises(ValueError):
            Track("x", [(0.0, float("nan")), (1.0, 1.0)])

    def test_clip_duration_markers_events(self):
        clip = wave_clip()
        self.assertEqual(clip.duration, 2.0)
        self.assertEqual(clip.marker("apex").time, 0.5)
        with self.assertRaises(KeyError):
            clip.marker("nope")
        pose = clip.sample(1.0)
        self.assertAlmostEqual(pose["arm_r_raise"], 120.0)
        self.assertAlmostEqual(pose["leg_l_swing"], 5.0)
        # half-open event windows chain without double-firing
        first = clip.events_between(0.0, 1.0)
        second = clip.events_between(1.0, 2.0)
        self.assertEqual([e.name for e in first], ["whoosh"])
        self.assertEqual([e.name for e in second], ["settle"])
        self.assertEqual(clip.events_between(0.5, 1.5,
                                             include_start=False),
                         [])
        # explicit longer duration holds the final pose
        held = Clip("held", tracks=clip.tracks, duration=3.0)
        self.assertEqual(held.sample(2.9)["leg_l_swing"], 10.0)
        with self.assertRaises(ValueError):
            Clip("bad", tracks=clip.tracks, duration=2.0,
                 events=[Marker(9.0, "late")])
        with self.assertRaises(ValueError):
            Clip("dup", tracks=[Track("x", [(0, 0)]),
                                Track("x", [(0, 1)])])


class TestPlayback(unittest.TestCase):
    def setUp(self):
        self.clip = Clip("move", tracks=[
            Track("x", [(0.0, 0.0, "linear"), (2.0, 20.0)])],
            events=[Marker(0.0, "start"), Marker(1.0, "mid"),
                    Marker(2.0, "end")])

    def test_speed_and_offset(self):
        fast = ClipInstance(self.clip, start_time=1.0, speed=2.0)
        self.assertEqual(fast.local_time(1.0), 0.0)
        self.assertEqual(fast.local_time(1.5), 1.0)
        self.assertEqual(fast.finish_time, 2.0)
        self.assertFalse(fast.is_active(0.5))
        self.assertFalse(fast.is_active(2.5))
        offset = ClipInstance(self.clip, offset=1.0)
        self.assertEqual(offset.local_time(0.0), 1.0)
        with self.assertRaises(ValueError):
            ClipInstance(self.clip, speed=0)

    def test_reverse(self):
        rev = ClipInstance(self.clip, reverse=True)
        self.assertEqual(rev.local_time(0.0), 2.0)
        self.assertEqual(rev.local_time(2.0), 0.0)
        self.assertAlmostEqual(rev.sample(0.5)[0]["x"], 15.0)
        neg = ClipInstance(self.clip, speed=-1.0)
        self.assertEqual(neg.local_time(0.5), 1.5)
        # events fire in played order: end, mid, start
        fired = rev.events_between(0.0, 3.0)
        self.assertEqual([e.name for _, e in fired],
                         ["end", "mid", "start"])

    def test_loop_and_repeats(self):
        loop = ClipInstance(self.clip, loop="loop")
        self.assertEqual(loop.local_time(2.5), 0.5)
        self.assertEqual(loop.local_time(100.25), 0.25)
        self.assertIsNone(loop.finish_time)
        twice = ClipInstance(self.clip, loop="loop", repeats=2)
        self.assertEqual(twice.finish_time, 4.0)
        self.assertEqual(twice.local_time(99.0), 2.0)   # holds end
        fired = twice.events_between(0.0, 5.0)
        # end-of-cycle and start-of-next are distinct authored
        # events at the seam; both fire, end first
        self.assertEqual([e.name for _, e in fired],
                         ["start", "mid", "end",
                          "start", "mid", "end"])
        with self.assertRaises(ValueError):
            ClipInstance(self.clip, repeats=2)          # once+reps

    def test_pingpong(self):
        ping = ClipInstance(self.clip, loop="pingpong")
        self.assertEqual(ping.local_time(1.0), 1.0)
        self.assertEqual(ping.local_time(3.0), 1.0)     # coming back
        self.assertEqual(ping.local_time(4.0), 0.0)
        self.assertEqual(ping.local_time(5.0), 1.0)
        once = ClipInstance(self.clip, loop="pingpong", repeats=1)
        self.assertEqual(once.finish_time, 4.0)
        self.assertEqual(once.local_time(99.0), 0.0)    # back home
        fired = once.events_between(0.0, 5.0)
        self.assertEqual([e.name for _, e in fired],
                         ["start", "mid", "end", "mid", "start"])

    def test_remap(self):
        remap = TimeRemap([(0.0, 0.0), (0.5, 0.1), (1.0, 1.0)])
        self.assertAlmostEqual(remap(0.5), 0.1)         # slow start
        self.assertAlmostEqual(remap(0.75), 0.55)
        inst = ClipInstance(self.clip, remap=remap)
        self.assertAlmostEqual(inst.local_time(1.0), 0.2)
        self.assertAlmostEqual(inst.local_time(2.0), 2.0)
        with self.assertRaises(ValueError):
            TimeRemap([(0.0, 0.0), (1.0, 0.5), (0.5, 1.0)])
        with self.assertRaises(ValueError):
            TimeRemap([(0.0, 1.0), (1.0, 0.0)])         # backward

    def test_blend_in_out_envelope(self):
        inst = ClipInstance(self.clip, start_time=1.0,
                            blend_in=0.5, blend_out=0.5)
        self.assertEqual(inst.weight_at(0.5), 0.0)      # before
        self.assertEqual(inst.weight_at(1.0), 0.0)      # ramp start
        self.assertAlmostEqual(inst.weight_at(1.25), 0.5)
        self.assertEqual(inst.weight_at(2.0), 1.0)      # full
        self.assertAlmostEqual(inst.weight_at(2.75), 0.5)
        self.assertEqual(inst.weight_at(3.0), 0.0)      # landed
        self.assertEqual(inst.weight_at(4.0), 0.0)
        # looping forever: blend_in applies, blend_out never does
        loop = ClipInstance(self.clip, loop="loop",
                            blend_in=0.5, blend_out=0.5)
        self.assertEqual(loop.weight_at(100.0), 1.0)
        # weight scales the envelope
        half = ClipInstance(self.clip, weight=0.5)
        self.assertEqual(half.weight_at(1.0), 0.5)
        with self.assertRaises(ValueError):
            ClipInstance(self.clip, blend_in=-1)

    def test_events_speed_and_window(self):
        fast = ClipInstance(self.clip, start_time=10.0, speed=2.0)
        fired = fast.events_between(10.0, 11.5)
        self.assertEqual([(t, e.name) for t, e in fired],
                         [(10.0, "start"), (10.5, "mid"),
                          (11.0, "end")])
        self.assertEqual(fast.events_between(0.0, 5.0), [])
        self.assertEqual(fast.events_between(10.0, 10.0), [])
        with self.assertRaises(ValueError):
            fast.events_between(2.0, 1.0)


class TestBlending(unittest.TestCase):
    def test_override_and_rest_fade_in(self):
        base = {"arm_r_raise": 0.0, "leg_l_swing": 3.0}
        over = {"arm_r_raise": 100.0, "face.blink": 1.0}
        out = blend_poses(base, over, 0.5)
        self.assertEqual(out["arm_r_raise"], 50.0)
        self.assertEqual(out["leg_l_swing"], 3.0)       # untouched
        self.assertEqual(out["face.blink"], 0.5)        # from rest
        self.assertEqual(base, {"arm_r_raise": 0.0,
                                "leg_l_swing": 3.0})    # unmutated
        self.assertEqual(blend_poses(base, over, 0.0), base)
        self.assertEqual(crossfade_poses(base, over, 1.0)
                         ["arm_r_raise"], 100.0)

    def test_additive_scalar_vec_quat(self):
        base = {"bob": 1.0, "pos": (1.0, 2.0),
                "head_quat": IDENTITY_QUAT}
        over = {"bob": 0.3, "pos": (0.5, -0.5),
                "head_quat": (math.cos(math.pi / 4), 0, 0,
                              math.sin(math.pi / 4))}
        reference = {"bob": 0.1, "pos": (0.0, 0.0),
                     "head_quat": IDENTITY_QUAT}
        out = blend_poses(base, over, 1.0, mode="additive",
                          reference=reference)
        self.assertAlmostEqual(out["bob"], 1.2)         # +(0.3-0.1)
        self.assertEqual(out["pos"], (1.5, 1.5))
        self.assertAlmostEqual(out["head_quat"][3],
                               math.sin(math.pi / 4))
        half = blend_poses(base, over, 0.5, mode="additive",
                           reference=reference)
        self.assertAlmostEqual(half["bob"], 1.1)
        self.assertAlmostEqual(half["head_quat"][0],
                               math.cos(math.pi / 8))
        delta = additive_pose(over, reference)
        self.assertAlmostEqual(delta["bob"], 0.2)
        with self.assertRaises(ValueError):
            blend_poses(base, over, mode="multiply")

    def test_group_masks(self):
        self.assertEqual(channel_group("arm_r_raise"), "upper")
        self.assertEqual(channel_group("leg_l_swing"), "lower")
        self.assertEqual(channel_group("face.blink"), "face")
        self.assertEqual(channel_group("coat_hem_sway"),
                         "secondary")
        self.assertEqual(channel_group("mystery"), "full")
        pose = wave_clip().sample(1.0)
        upper = blend_poses({}, pose, 1.0, mask="upper")
        self.assertIn("arm_r_raise", upper)
        self.assertNotIn("leg_l_swing", upper)
        self.assertNotIn("face.blink", upper)
        face = blend_poses({}, pose, 1.0, mask="face")
        self.assertEqual(set(face), {"face.blink"})
        secondary = blend_poses({}, pose, 1.0, mask="secondary")
        self.assertEqual(set(secondary), {"coat_hem_sway"})
        # explicit feathered mask (spine split)
        feather = blend_poses({"arm_r_raise": 0.0},
                              {"arm_r_raise": 100.0,
                               "leg_l_swing": 10.0},
                              1.0, mask={"arm_r_raise": 0.25})
        self.assertEqual(feather["arm_r_raise"], 25.0)
        self.assertNotIn("leg_l_swing", feather)
        self.assertEqual(resolve_mask(None, ["a"]), {"a": 1.0})
        with self.assertRaises(ValueError):
            resolve_mask("middle", ["a"])

    def test_blend_layers_order(self):
        out = blend_layers({"x": 0.0}, [
            ({"x": 10.0}, 1.0, "override"),
            ({"x": 2.0}, 1.0, "additive"),      # +2 on top
            ({"x": 100.0}, 0.5, "override"),    # halfway to 100
        ])
        self.assertEqual(out["x"], 56.0)


class TestEngine(unittest.TestCase):
    def test_layered_upper_face_secondary(self):
        idle = Clip("idle", tracks=[
            Track("arm_r_raise", [(0, 5.0), (2, 5.0)]),
            Track("leg_l_swing", [(0, 1.0), (2, 1.0)]),
            Track("face.blink", [(0, 0.0), (2, 0.0)]),
            Track("coat_hem_sway", [(0, 0.0), (2, 0.0)])])
        engine = ClipEngine()
        engine.add_layer(Layer("base", [ClipInstance(
            idle, loop="loop")]))
        engine.add_layer(Layer("upper", [ClipInstance(
            wave_clip(), mask="upper")]))
        engine.add_layer(Layer("face", [ClipInstance(
            wave_clip(), mask="face")]))
        engine.add_layer(Layer("secondary", [ClipInstance(
            wave_clip(), mask="secondary", mode="additive")]))
        pose = engine.sample(1.0)
        self.assertAlmostEqual(pose["arm_r_raise"], 120.0)
        self.assertAlmostEqual(pose["leg_l_swing"], 1.0)  # base
        self.assertAlmostEqual(pose["face.blink"], 0.5)
        self.assertAlmostEqual(pose["coat_hem_sway"], -2.0)
        # after the wave ends, base shows through again
        pose = engine.sample(3.0)
        self.assertAlmostEqual(pose["arm_r_raise"], 5.0)
        self.assertAlmostEqual(pose["face.blink"], 0.0)

    def test_numeric_layers_and_disabled(self):
        clip = wave_clip()
        engine = ClipEngine(base_pose={"arm_r_raise": -1.0})
        engine.add(ClipInstance(clip, layer=2, weight=0.5))
        engine.add(ClipInstance(clip, layer=1))
        pose = engine.sample(1.0)
        # layer 1 full override to 120, layer 2 halfway (same
        # value) stays 120; base -1 fully covered
        self.assertAlmostEqual(pose["arm_r_raise"], 120.0)
        engine.layers[0].enabled = False
        pose = engine.sample(1.0)
        self.assertAlmostEqual(pose["arm_r_raise"], 59.5)

    def test_engine_events_chronological(self):
        engine = ClipEngine()
        engine.add(ClipInstance(wave_clip(), start_time=1.0))
        engine.add(ClipInstance(wave_clip(), start_time=0.0,
                                speed=2.0))
        fired = engine.events_between(0.0, 3.0)
        times = [t for t, _, _ in fired]
        self.assertEqual(times, sorted(times))
        self.assertEqual([(t, e.name) for t, _, e in fired],
                         [(0.25, "whoosh"), (0.75, "settle"),
                          (1.5, "whoosh"), (2.5, "settle")])

    def test_crossfade_between_instances(self):
        # blend_out of A overlapping blend_in of B: no pop in
        # total weight through the handover
        a = Clip("a", tracks=[Track("x", [(0, 0.0), (2, 0.0)])])
        b = Clip("b", tracks=[Track("x", [(0, 10.0), (2, 10.0)])])
        engine = ClipEngine()
        engine.add(ClipInstance(a, blend_out=0.5))
        engine.add(ClipInstance(b, start_time=1.5, blend_in=0.5))
        vals = [engine.sample(1.4 + i / 100)["x"]
                for i in range(71)]
        steps = [abs(vals[i + 1] - vals[i]) for i in range(70)]
        self.assertLess(max(steps), 0.5)        # smooth handover
        self.assertAlmostEqual(engine.sample(1.75)["x"], 5.0,
                               delta=0.6)


if __name__ == "__main__":
    unittest.main()
