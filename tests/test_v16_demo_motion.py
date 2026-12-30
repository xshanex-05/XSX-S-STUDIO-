"""v16 demo motion: pocket insertion occlusion, single-hand
release (no crossfade ghost), planted feet at start / full /
stop / restart.

v15 weaknesses fixed here: envelope put-away read as a slide
to the hip with a hand crossfade ghost (~8.23-8.37 s), and
the stride-length ramp made feet skate during the first/last
steps (planted exactly only at full stride).
"""
import math
import unittest

import numpy as np

from animation.envelope_action import (POCKET_AXIS,
                                       POCKET_CLIP_NORMAL,
                                       POCKET_MOUTH,
                                       pocket_insertion,
                                       pocket_takeout)
from animation.props_sound_demo_v15 import (frame_state,
                                           pocket_postprocess,
                                           speed_at)
from character.body3d import (STANCE_FRAC, assemble_character,
                              foot_trajectory, ground_speed)
from presets.detective import PRESETS

FPS = 30
NORMAL_PALM = "hand-palm"
GRIP_PALM = "grip-palm"


def _states():
    return [frame_state(i / FPS) for i in range(14 * FPS + 1)]


def _u(phase, side):
    return ((phase + (math.pi if side < 0 else 0.0))
            / (2 * math.pi)) % 1.0


def _skates(states, t0, t1):
    """|stance-foot backward speed - scroll speed| per frame."""
    out = []
    for i in range(int(t0 * FPS), int(t1 * FPS)):
        a, b = states[i], states[i + 1]
        scroll_rate = (b[5] - a[5]) * FPS
        for side in (-1, 1):
            u0 = _u(a[0].walk_phase, side)
            u1 = _u(b[0].walk_phase, side)
            if u0 < STANCE_FRAC and u1 < STANCE_FRAC and u1 > u0:
                z0, _, _ = foot_trajectory(
                    a[0].walk_phase, side, a[0].walk_amp)
                z1, _, _ = foot_trajectory(
                    b[0].walk_phase, side, b[0].walk_amp)
                out.append(abs((z0 - z1) * FPS - scroll_rate))
    return out


class TestPlantedFeet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.states = _states()

    def test_no_skate_start_stop_restart(self):
        # v15 mean |skate| in these ramps was 0.23-0.34 u/s,
        # worst 1.24; compensated gait must be an order better
        for label, t0, t1 in (("start", 0.0, 1.2),
                               ("stop", 4.2, 5.1),
                               ("restart", 10.35, 11.6)):
            sk = _skates(self.states, t0, t1)
            self.assertTrue(sk, label)
            mean = sum(sk) / len(sk)
            p90 = sorted(sk)[int(len(sk) * 0.9)]
            self.assertLess(mean, 0.05, f"{label} mean {mean}")
            self.assertLess(p90, 0.15, f"{label} p90 {p90}")

    def test_planted_exact_at_full_speed(self):
        for label, t0, t1 in (("full", 1.2, 4.2),
                               ("off", 11.6, 14.0)):
            sk = _skates(self.states, t0, t1)
            self.assertLess(max(sk), 0.01, label)

    def test_short_steps_at_low_speed(self):
        # stride amp = sqrt(speed): shorter steps while slow,
        # full stride only at full speed
        for i in range(0, 14 * FPS + 1, 15):
            pose = self.states[i][0]
            self.assertAlmostEqual(
                pose.walk_amp, math.sqrt(speed_at(i / FPS)),
                places=6)
        self.assertLess(frame_state(0.45)[0].walk_amp, 0.75)
        self.assertAlmostEqual(frame_state(2.0)[0].walk_amp,
                               1.0, places=6)

    def test_passing_pose_at_start_stop_restart(self):
        # feet together (passing) at standstill, so no planted
        # foot is dragged into/out of standing
        for t in (0.0, 5.1, 10.35):
            pose = frame_state(t)[0]
            self.assertAlmostEqual(pose.walk_amp, 0.0, places=6)
            frac = (pose.walk_phase / math.pi) % 1.0
            self.assertAlmostEqual(frac, 0.58, delta=0.05,
                                   msg=f"t={t} frac={frac}")

    def test_phase_monotonic_scroll_matches_speed(self):
        phases = [s[0].walk_phase for s in self.states]
        scrolls = [s[5] for s in self.states]
        for a, b in zip(phases, phases[1:]):
            self.assertGreaterEqual(b, a)       # never rewinds
            self.assertLess(b - a, 0.25)        # no spin jump
        gs = ground_speed()
        for i in range(1, len(self.states)):
            expect = gs * speed_at((i - 0.5) / FPS) / FPS
            self.assertAlmostEqual(scrolls[i] - scrolls[i - 1],
                                   expect, delta=0.01)

    def test_weight_over_stance_foot(self):
        # hip sway (body3d sin(phase)*0.055*amp) peaks toward
        # the stance side at passing; counter-rotation twist
        # opposes the hip swing sign at full stride
        pose = frame_state(2.0)[0]
        self.assertAlmostEqual(pose.walk_amp, 1.0, places=6)
        # find a passing frame in full walk and check sway sign
        # matches the stance foot side via assembled torso
        p, wd = PRESETS["detective"]
        checked = 0
        for i in range(60, 120):
            pose, face, *_ = self.states[i]
            if abs(math.sin(pose.walk_phase)) < 0.92:
                continue
            meshes = assemble_character(p, wd, face, pose)
            torso = [m for m in meshes if m.name == "torso"][0]
            sway = torso.verts[:, 0].mean()
            stance_side = 1 if math.sin(pose.walk_phase) > 0 \
                else -1
            self.assertEqual(math.copysign(1, sway),
                             stance_side)
            checked += 1
        self.assertGreater(checked, 0)


class TestPocketInsertionState(unittest.TestCase):
    def test_corner_contacts_mouth(self):
        st = pocket_insertion(8.20)
        # leading (bottom-left) corner of the 0.66x0.44 envelope
        a = math.radians(st.roll_deg)
        corner = np.array(st.centre) + np.array([
            -0.33 * math.cos(a) + 0.22 * math.sin(a),
            -0.33 * math.sin(a) - 0.22 * math.cos(a), 0.0])
        mouth = np.array(POCKET_MOUTH)
        self.assertLess(np.linalg.norm(corner[:2] - mouth[:2]),
                        0.08)
        self.assertGreater(st.centre[2], mouth[2])  # in front

    def test_insert_along_pocket_axis(self):
        axis = np.array(POCKET_AXIS)
        prev = None
        for i in range(int(8.20 * FPS), int(8.62 * FPS) + 1):
            c = np.array(pocket_insertion(i / FPS).centre)
            along = float(c @ axis)
            if prev is not None:
                self.assertGreaterEqual(along, prev - 1e-9)
            prev = along
        # centre ends well inside the coat, not at the hip side
        end = pocket_insertion(8.62).centre
        self.assertLess(end[1], 3.10)
        self.assertLess(end[2], 0.30)
        self.assertLess(abs(end[0]), 0.45)

    def test_flap_lifts_then_settles_and_pat(self):
        self.assertGreater(pocket_insertion(8.40).flap_lift, 0.8)
        self.assertLess(pocket_insertion(8.95).flap_lift, 0.05)
        self.assertGreater(pocket_insertion(8.94).pat, 0.8)
        self.assertGreater(pocket_insertion(9.06).pat, 0.8)

    def test_release_order(self):
        # left releases at contact, right pushes then releases
        self.assertGreater(pocket_insertion(8.34).left_release,
                           0.95)
        self.assertLess(pocket_insertion(8.34).right_release,
                        0.05)
        self.assertGreater(pocket_insertion(8.86).right_release,
                           0.95)

    def test_takeout_is_symmetric_reverse(self):
        for t in (7.9, 8.2, 8.4, 8.62, 8.9):
            fwd = pocket_insertion(t)
            rev = pocket_takeout(7.70 + 9.20 - t)
            self.assertEqual(fwd.centre, rev.centre)
            self.assertEqual(fwd.roll_deg, rev.roll_deg)


class TestPocketMeshes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.wd = PRESETS["detective"]
        cls.frames = {}
        for i in range(int(7.7 * FPS), int(9.2 * FPS) + 1):
            t = i / FPS
            pose, face, *_ = frame_state(t)
            cls.frames[t] = pocket_postprocess(
                assemble_character(cls.p, cls.wd, face, pose), t)
        # palm tracks by nearest-centroid assignment (the right
        # palm crosses the body to the left pocket, so x sign
        # alone cannot label sides during the insert)
        cls.palm_tracks = {-1: {}, 1: {}}
        prev = {}
        for t in sorted(cls.frames):
            palms = [m for m in cls.frames[t]
                     if m.name in (NORMAL_PALM, GRIP_PALM)]
            cents = [m.verts.mean(axis=0) for m in palms]
            if not prev:
                order = sorted(range(len(cents)),
                               key=lambda i: cents[i][0])
                assign = {order[0]: -1, order[1]: 1}
            else:
                # two palms: pick the cheaper assignment
                direct = (np.linalg.norm(cents[0] - prev[-1])
                          + np.linalg.norm(cents[1] - prev[1]))
                crossed = (np.linalg.norm(cents[0] - prev[1])
                           + np.linalg.norm(cents[1] - prev[-1]))
                assign = {0: -1, 1: 1} if direct <= crossed \
                    else {0: 1, 1: -1}
            for i, side in assign.items():
                cls.palm_tracks[side][t] = cents[i]
                prev[side] = cents[i]

    def test_no_alpha_crossfade_ghost(self):
        # exactly one opaque palm per side at every frame;
        # envelope/grip/hand meshes never translucent
        for t, meshes in self.frames.items():
            palms = [m for m in meshes
                     if m.name in (NORMAL_PALM, GRIP_PALM)]
            self.assertEqual(len(palms), 2, f"t={t}")
            self.assertIn(t, self.palm_tracks[-1])
            self.assertIn(t, self.palm_tracks[1])
            for m in meshes:
                if m.name.startswith(("envelope-", "grip-")) \
                        or m.name == NORMAL_PALM:
                    self.assertGreaterEqual(
                        float(m.alpha.min()), 0.999,
                        f"t={t} {m.name} alpha {m.alpha.min()}")

    def test_envelope_occluded_progressively(self):
        # visible envelope bbox shrinks through the insert and
        # reaches zero by clipping, with a small last stub
        heights = []
        for i in range(int(8.23 * FPS), int(8.70 * FPS) + 1, 2):
            meshes = self.frames[i / FPS]
            env = [m for m in meshes
                   if m.name.startswith("envelope-")]
            if env:
                v = np.concatenate([m.verts for m in env])
                heights.append(
                    (i / FPS, float(v[:, 1].max()
                                    - v[:, 1].min())))
        self.assertGreater(len(heights), 4)
        for (t0, h0), (t1, h1) in zip(heights, heights[1:]):
            self.assertLessEqual(h1, h0 + 0.02,
                                 f"{t0}->{t1} {h0}->{h1}")
        self.assertLess(heights[-1][1], 0.16,
                        f"last stub {heights[-1]}")
        # gone after the insert, present before it
        gone = self.frames[int(8.70 * FPS) / FPS]
        self.assertFalse([m for m in gone
                          if m.name.startswith("envelope-")])
        present = self.frames[int(8.37 * FPS) / FPS]
        self.assertTrue([m for m in present
                         if m.name.startswith("envelope-")])

    def test_envelope_clipped_at_mouth_plane(self):
        n = np.array(POCKET_CLIP_NORMAL, float)
        n /= np.linalg.norm(n)
        for i in range(int(8.23 * FPS), int(8.62 * FPS) + 1, 3):
            t = i / FPS
            meshes = self.frames[t]
            flap = [m for m in meshes if m.name == "pocket-flap"
                    and m.verts[:, 0].mean() < 0][0]
            # mouth point rides the same torso offset as flap;
            # recover it from the slit mesh instead
            slit = [m for m in meshes
                    if m.name == "pocket-mouth"][0]
            mouth = slit.verts.mean(axis=0) \
                + np.array([0, -0.005, 0.035])
            for m in meshes:
                if m.name.startswith("envelope-"):
                    d = (m.verts - mouth) @ n
                    self.assertGreaterEqual(
                        float(d.min()), -0.02,
                        f"t={t} below mouth plane {d.min()}")
            self.assertIsNotNone(flap)

    def test_flap_lift_visible_in_meshes(self):
        def flap_yrange(t):
            meshes = self.frames[t]
            flap = [m for m in meshes if m.name == "pocket-flap"
                    and m.verts[:, 0].mean() < 0][0]
            return float(flap.verts[:, 1].max()
                         - flap.verts[:, 1].min())
        self.assertGreater(flap_yrange(int(8.40 * FPS) / FPS),
                           flap_yrange(int(7.80 * FPS) / FPS)
                           + 0.04)

    def test_hand_joint_continuity(self):
        # palm centroid per side: no teleporting joint through
        # approach / insert / release morph / pat
        worst = 0.0
        worst_t = None
        for side, track in self.palm_tracks.items():
            times = sorted(track)
            for t0, t1 in zip(times, times[1:]):
                step = float(np.linalg.norm(track[t1]
                                            - track[t0]))
                if step > worst:
                    worst, worst_t = step, (side, t0, t1)
        self.assertLess(worst, 0.16,
                        f"palm jump {worst} at {worst_t}")


if __name__ == "__main__":
    unittest.main()
