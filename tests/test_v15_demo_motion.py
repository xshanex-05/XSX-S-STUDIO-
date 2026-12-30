"""v15 demo motion: no popping, envelope put-away, planted
foot, hand joint continuity.

The v14 demo blended walk_phase between clips (phase rewound
at the stop, spun at the restart) and switched the envelope
on a boolean (prop popped in/out, wrists jumped between FK
and IK).  v15 integrates one speed envelope for phase/scroll
and parents the envelope to both hands continuously.
"""
import math
import unittest

import numpy as np

from animation.props_sound_demo_v15 import frame_state, speed_at
from character.body3d import (_envelope_state, assemble_character,
                              foot_trajectory, ground_speed)
from character.head3d import compose
from presets.detective import PRESETS

FPS = 30


def _states():
    return [frame_state(i / FPS) for i in range(14 * FPS + 1)]


class TestNoPop(unittest.TestCase):
    def test_phase_monotonic_and_scroll_matches_speed(self):
        states = _states()
        phases = [s[0].walk_phase for s in states]
        scrolls = [s[5] for s in states]
        for a, b in zip(phases, phases[1:]):
            self.assertGreaterEqual(b, a)          # never rewinds
            self.assertLess(b - a, 0.25)           # no spin jump
        gs = ground_speed()
        for i in range(1, len(states)):
            t = i / FPS
            expect = gs * speed_at(t - 0.5 / FPS) / FPS
            self.assertAlmostEqual(scrolls[i] - scrolls[i - 1],
                                   expect, delta=0.01)

    def test_pose_fields_continuous_per_frame(self):
        states = _states()
        limits = {"walk_amp": 0.08, "bob": 0.03, "lean": 1.2,
                  "twist": 1.9, "head_pitch": 2.2,
                  "head_yaw": 2.2, "envelope_carry": 0.08,
                  "envelope_away": 0.12, "hold_envelope": 0.15}
        for f, lim in limits.items():
            vals = [getattr(s[0], f) for s in states]
            worst = max(abs(b - a) for a, b in zip(vals, vals[1:]))
            self.assertLess(worst, lim, f"{f} jump {worst}")

    def test_planted_stance_foot_matches_ground(self):
        # at full stride the stance foot travels back at
        # exactly ground speed, so it stays planted
        states = _states()
        gs = ground_speed()
        checked = 0
        for i in range(60, 120):       # full-speed walk-in
            pose = states[i][0]
            self.assertAlmostEqual(pose.walk_amp, 1.0, places=3)
            for side in (-1, 1):
                z0, y0, p0 = foot_trajectory(
                    states[i - 1][0].walk_phase, side, 1.0)
                z1, y1, p1 = foot_trajectory(
                    pose.walk_phase, side, 1.0)
                # flat stance only (exclude heel-strike frame)
                if p0 == 0.0 and p1 == 0.0 and z0 > z1:
                    dz = (z0 - z1) * FPS
                    self.assertAlmostEqual(dz, gs, delta=0.05)
                    checked += 1
        self.assertGreater(checked, 20)


class TestEnvelopeAway(unittest.TestCase):
    def test_prop_away_ease_continuous(self):
        # away runs 8.0-8.5s (15 frames); centre, hand ease
        # and alphas move in small steps, prop ends hidden
        prev = None
        for i in range(int(7.9 * FPS), int(8.8 * FPS) + 1):
            pose = frame_state(i / FPS)[0]
            center, hand_k, prop_a, grip_a = _envelope_state(pose)
            if prev is not None:
                self.assertLess(np.linalg.norm(center - prev[0]),
                                0.10)
                self.assertLess(abs(hand_k - prev[1]), 0.16)
                self.assertLess(abs(prop_a - prev[2]), 0.22)
                self.assertLess(abs(grip_a - prev[3]), 0.22)
            prev = (center, hand_k, prop_a, grip_a)
        self.assertLess(prev[2], 0.01)   # prop fully away
        self.assertLess(prev[3], 0.01)   # grip hands released

    def test_hand_joint_no_jump(self):
        # wrist/elbow proxy: grip-palm + sleeve-cuff centroids
        # per frame through the put-away; no teleporting joint
        p, wd = PRESETS["detective"]
        prev = None
        worst = 0.0
        for i in range(int(7.9 * FPS), int(8.8 * FPS) + 1):
            pose, face, *_ = frame_state(i / FPS)
            meshes = assemble_character(p, wd, face, pose)
            pts = []
            for name in ("sleeve-cuff", "grip-palm", "hand-palm"):
                sel = [m for m in meshes if m.name == name]
                if sel:
                    pts.append(np.mean(
                        [m.verts.mean(axis=0) for m in sel],
                        axis=0))
            cur = np.mean(pts, axis=0)
            if prev is not None:
                worst = max(worst, float(np.linalg.norm(
                    cur - prev)))
            prev = cur
        self.assertLess(worst, 0.13)

    def test_envelope_parented_during_walk_and_read(self):
        for t in (1.0, 3.0, 6.3, 7.5):
            pose = frame_state(t)[0]
            _c, hand_k, prop_a, grip_a = _envelope_state(pose)
            self.assertGreater(hand_k, 0.95, t)
            self.assertGreater(prop_a, 0.95, t)
            self.assertGreater(grip_a, 0.95, t)


class TestReadability(unittest.TestCase):
    def test_scarf_below_mouth_reading_pose(self):
        p, wd = PRESETS["detective"]
        pose, face, *_ = frame_state(6.3)
        meshes = assemble_character(p, wd, face, pose)
        scarf_top = max(m.verts[:, 1].max() for m in meshes
                        if m.name.startswith("scarf-"))
        mouth = [m for m in meshes if "lip" in m.name
                 or "mouth" in m.name]
        self.assertTrue(mouth)
        mouth_y = np.mean([m.verts[:, 1].mean() for m in mouth])
        self.assertLess(scarf_top, mouth_y)

    def test_jazz_clear_of_head_and_dim(self):
        from scene.street3d import street_meshes
        street = street_meshes(time=6.3, scroll=6.59,
                               planar_reflection=True)
        jazz = [m for m in street if m.name == "neon-JAZZ"]
        self.assertEqual(len(jazz), 1)
        v = jazz[0].verts
        self.assertLess(v[:, 0].max(), -0.9)   # left of head
        self.assertGreater(v[:, 1].mean(), 6.1)
        self.assertLess(float(jazz[0].colors.max()), 200.0)


if __name__ == "__main__":
    unittest.main()
