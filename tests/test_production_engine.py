"""Production engine (multi-story milestone): kit tracks,
camera, acting, primitives, grades, cast data, and the
LightRig default == legacy Jazz rig guarantee.

Fast suite: one real character assembly (hand_detail 0.3)
and one tiny 270x480 render pair; everything else is maths.
production/sets.py and production/score.py are deliberately
not imported here.
"""
import unittest

import numpy as np
from PIL import Image

from character.body3d import BodyPose, assemble_character
from character.head3d import compose
from production.cast import CAST
from production.kit import (CAM_DEFAULT, Shot, Track, VecTrack,
                            apply_camera, box, clamp, cyl, disc,
                            ellipsoid, face_at, fade, gradient_bg,
                            grade_golden, grade_warm, grid_plane,
                            hand_anchor, lerp, place, pose_at,
                            pulse, quad, shot_at, smoother, sstep,
                            transform_point, tube, wall_plane)
from rendering import mesh_renderer as mr
from rendering.mesh_renderer import LightRig, render_meshes


def assert_valid_mesh(case, mesh):
    case.assertEqual(mesh.verts.ndim, 2)
    case.assertEqual(mesh.verts.shape[1], 3)
    case.assertGreater(len(mesh.verts), 0)
    case.assertTrue(np.isfinite(mesh.verts).all(),
                    f"{mesh.name}: non-finite verts")
    case.assertEqual(mesh.faces.ndim, 2)
    case.assertEqual(mesh.faces.shape[1], 3)
    case.assertGreater(len(mesh.faces), 0)
    case.assertGreaterEqual(int(mesh.faces.min()), 0)
    case.assertLess(int(mesh.faces.max()), len(mesh.verts),
                    f"{mesh.name}: face index out of range")
    case.assertEqual(mesh.colors.shape, (len(mesh.verts), 3))
    case.assertTrue(np.isfinite(mesh.colors).all())
    case.assertGreaterEqual(float(mesh.colors.min()), 0.0)
    case.assertLessEqual(float(mesh.colors.max()), 255.0)
    case.assertEqual(mesh.alpha.shape, (len(mesh.verts),))


class EasingTracks(unittest.TestCase):
    def test_clamp_lerp_sstep_smoother(self):
        self.assertEqual(clamp(-1), 0.0)
        self.assertEqual(clamp(2), 1.0)
        self.assertEqual(lerp(2, 6, 0.25), 3.0)
        self.assertEqual(sstep(0, 1, 0), 0.0)
        self.assertEqual(sstep(0, 1, 1), 1.0)
        self.assertAlmostEqual(sstep(0, 1, 0.5), 0.5)
        self.assertEqual(smoother(0, 1, 0), 0.0)
        self.assertEqual(smoother(0, 1, 1), 1.0)
        self.assertAlmostEqual(smoother(0, 1, 0.5), 0.5)

    def test_track_endpoints_and_clamp(self):
        tr = Track([(1.0, 10.0), (3.0, 20.0), (4.0, 5.0)])
        self.assertEqual(tr(-5.0), 10.0)   # before first key
        self.assertEqual(tr(1.0), 10.0)    # at first key
        self.assertEqual(tr(3.0), 20.0)    # at middle key
        self.assertEqual(tr(4.0), 5.0)     # at last key
        self.assertEqual(tr(99.0), 5.0)    # after last key
        self.assertAlmostEqual(tr(2.0), 15.0)  # smoother midpoint

    def test_track_monotonic_segment(self):
        tr = Track([(0.0, 0.0), (2.0, 10.0)])
        vals = [tr(t) for t in np.linspace(0, 2, 41)]
        self.assertTrue(all(b >= a for a, b in zip(vals, vals[1:])))
        down = Track([(0.0, 10.0), (2.0, 0.0)])
        vals = [down(t) for t in np.linspace(0, 2, 41)]
        self.assertTrue(all(b <= a for a, b in zip(vals, vals[1:])))

    def test_track_unsorted_keys(self):
        tr = Track([(3.0, 30.0), (0.0, 0.0)])
        self.assertEqual(tr(0.0), 0.0)
        self.assertEqual(tr(3.0), 30.0)

    def test_vectrack_endpoints_midpoint_monotonic(self):
        vt = VecTrack([(0.0, (0.0, 10.0, -4.0)),
                       (2.0, (4.0, 20.0, 4.0))])
        np.testing.assert_allclose(vt(-1.0), [0, 10, -4])
        np.testing.assert_allclose(vt(0.0), [0, 10, -4])
        np.testing.assert_allclose(vt(2.0), [4, 20, 4])
        np.testing.assert_allclose(vt(9.0), [4, 20, 4])
        np.testing.assert_allclose(vt(1.0), [2, 15, 0])
        xs = [vt(t)[0] for t in np.linspace(0, 2, 21)]
        self.assertTrue(all(b >= a for a, b in zip(xs, xs[1:])))

    def test_pulse(self):
        self.assertEqual(pulse(0.0, 1, 2, 3, 4), 0.0)
        self.assertEqual(pulse(1.0, 1, 2, 3, 4), 0.0)
        self.assertEqual(pulse(2.0, 1, 2, 3, 4), 1.0)
        self.assertEqual(pulse(2.5, 1, 2, 3, 4), 1.0)  # plateau
        self.assertEqual(pulse(3.0, 1, 2, 3, 4), 1.0)
        self.assertEqual(pulse(4.0, 1, 2, 3, 4), 0.0)
        self.assertEqual(pulse(9.0, 1, 2, 3, 4), 0.0)
        rise = [pulse(t, 1, 2, 3, 4) for t in np.linspace(1, 2, 21)]
        self.assertTrue(all(b >= a for a, b in zip(rise, rise[1:])))
        fall = [pulse(t, 1, 2, 3, 4) for t in np.linspace(3, 4, 21)]
        self.assertTrue(all(b <= a for a, b in zip(fall, fall[1:])))
        self.assertTrue(all(0.0 <= v <= 1.0 for v in rise + fall))


class Camera(unittest.TestCase):
    def test_shot_interp_endpoints_midpoint(self):
        shot = Shot(2.0, 6.0,
                    cam_from=dict(cx=-1.0, cy=2.0, focal_k=1.0),
                    cam_to=dict(cx=1.0, cy=4.0, focal_k=2.0,
                                yaw=20.0))
        a, b, mid = (shot.camera_at(2.0), shot.camera_at(6.0),
                     shot.camera_at(4.0))
        self.assertEqual(a["cx"], -1.0)
        self.assertEqual(a["yaw"], CAM_DEFAULT["yaw"])  # default
        self.assertEqual(b["cx"], 1.0)
        self.assertEqual(b["yaw"], 20.0)
        self.assertAlmostEqual(mid["cx"], 0.0)
        self.assertAlmostEqual(mid["cy"], 3.0)
        self.assertAlmostEqual(mid["focal_k"], 1.5)
        self.assertAlmostEqual(mid["yaw"], 10.0)
        # clamped outside the shot window
        self.assertEqual(shot.camera_at(-10.0), a)
        self.assertEqual(shot.camera_at(99.0), b)
        for cam in (a, b, mid):
            self.assertEqual(set(cam), set(CAM_DEFAULT))

    def test_shot_static_when_no_cam_to(self):
        shot = Shot(0.0, 5.0, cam_from=dict(cx=0.5, yaw=12.0))
        self.assertEqual(shot.camera_at(0.0), shot.camera_at(2.5))
        self.assertEqual(shot.camera_at(2.5), shot.camera_at(5.0))

    def test_shot_at(self):
        s1 = Shot(0.0, 3.0, cam_from={}, name="one")
        s2 = Shot(3.0, 6.0, cam_from={}, name="two")
        self.assertIs(shot_at([s1, s2], 0.0), s1)
        self.assertIs(shot_at([s1, s2], 2.99), s1)
        self.assertIs(shot_at([s1, s2], 3.0), s2)
        self.assertIs(shot_at([s1, s2], 99.0), s2)

    def test_apply_camera_identity(self):
        meshes = [box((0, 3, 0), (1, 2, 1), (200, 100, 50)),
                  ellipsoid((1, 3, 0), (0.5, 0.5, 0.5),
                            (50, 100, 200))]
        out = apply_camera(meshes, dict(cx=0.0, cy=3.0, yaw=0.0,
                                        pitch=0.0))
        self.assertIs(out, meshes)  # identity: untouched list
        for before, after in zip(meshes, out):
            np.testing.assert_array_equal(after.verts, before.verts)

    def test_apply_camera_orbit_moves_verts_keeps_topology(self):
        meshes = [box((2, 3, 0), (1, 1, 1), (200, 100, 50),
                      name="crate")]
        out = apply_camera(meshes, dict(cx=0.0, cy=3.0, yaw=90.0,
                                        pitch=0.0))
        self.assertEqual(len(out), 1)
        self.assertFalse(np.allclose(out[0].verts, meshes[0].verts))
        np.testing.assert_array_equal(out[0].faces, meshes[0].faces)
        self.assertEqual(out[0].name, "crate")
        # a vertex on the pivot axis is invariant under yaw
        pivot_mesh = [box((0, 5, 0), (0.2, 0.2, 0.2), (1, 2, 3))]
        moved = apply_camera(pivot_mesh,
                             dict(cx=0.0, cy=3.0, yaw=45.0,
                                  pitch=0.0))[0]
        np.testing.assert_allclose(
            moved.verts[:, 1], pivot_mesh[0].verts[:, 1], atol=1e-9)


class Acting(unittest.TestCase):
    KEYS = [(0.0, "neutral", 1.0, (0.0, 0.0)),
            (2.0, "smile", 1.0, (0.4, 0.2))]

    def test_face_at_blend(self):
        start = face_at(self.KEYS, 0.0, blink=False, breath=False)
        end = face_at(self.KEYS, 2.0, blink=False, breath=False)
        mid = face_at(self.KEYS, 1.0, blink=False, breath=False)
        self.assertEqual(start.smile, 0.0)
        self.assertAlmostEqual(end.smile,
                               compose("smile").smile)
        self.assertAlmostEqual(mid.smile, end.smile / 2, places=6)
        self.assertAlmostEqual(mid.gaze_x, 0.2)
        self.assertAlmostEqual(mid.gaze_y, 0.1)
        # clamped outside the key range
        self.assertEqual(
            face_at(self.KEYS, -5.0, blink=False,
                    breath=False).smile, 0.0)
        self.assertAlmostEqual(
            face_at(self.KEYS, 99.0, blink=False,
                    breath=False).smile, end.smile)

    def test_face_at_weight(self):
        half = face_at([(0.0, "smile", 0.5, (0.0, 0.0))], 0.0,
                       blink=False, breath=False)
        self.assertAlmostEqual(half.smile, 0.5, places=6)

    def test_face_at_blink(self):
        # first blink starts at t=1.35, peak closure ~35% in
        open_ = face_at(self.KEYS, 1.434, blink=False, breath=False)
        shut = face_at(self.KEYS, 1.434, blink=True, breath=False)
        self.assertGreater(open_.lid_open, 0.8)
        self.assertLess(shut.lid_open, 0.15 * open_.lid_open)
        # between blinks the lid is untouched
        calm = face_at(self.KEYS, 0.5, blink=True, breath=False)
        self.assertAlmostEqual(
            calm.lid_open,
            face_at(self.KEYS, 0.5, blink=False,
                    breath=False).lid_open)

    def test_pose_at_fields(self):
        tracks = {"arm_r_raise": Track([(0.0, 0.0), (2.0, 60.0)]),
                  "head_yaw": Track([(0.0, -10.0), (2.0, 10.0)])}
        base = BodyPose(elbow_l=33.0, hand_detail=0.3)
        pose = pose_at(tracks, 1.0, base=base, breath=False)
        self.assertAlmostEqual(pose.arm_r_raise, 30.0)
        self.assertAlmostEqual(pose.head_yaw, 0.0)
        self.assertEqual(pose.elbow_l, 33.0)      # base preserved
        self.assertEqual(pose.hand_detail, 0.3)
        self.assertEqual(pose.time, 1.0)
        self.assertEqual(base.arm_r_raise, 0.0)    # base not mutated
        end = pose_at(tracks, 2.0, breath=False)
        self.assertEqual(end.arm_r_raise, 60.0)
        self.assertEqual(end.head_yaw, 10.0)

    def test_pose_at_breath_layer(self):
        tracks = {"bob": Track([(0.0, 0.0), (4.0, 0.0)])}
        still = pose_at(tracks, 1.0, breath=False)
        breathing = pose_at(tracks, 1.0, breath=True)
        self.assertEqual(still.bob, 0.0)
        self.assertNotEqual(breathing.bob, 0.0)


class HandAnchor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = CAST["mina"]
        cls.meshes = assemble_character(
            spec.params, spec.wardrobe, compose("neutral"),
            BodyPose(hand_detail=0.3))

    def test_left_right_sign(self):
        left = hand_anchor(self.meshes, -1)
        right = hand_anchor(self.meshes, 1)
        self.assertLess(left[0], 0.0)
        self.assertGreater(right[0], 0.0)
        self.assertTrue(np.isfinite(left).all())
        self.assertTrue(np.isfinite(right).all())
        # roughly mirror-symmetric standing pose, hands at hip height
        self.assertAlmostEqual(abs(left[0]), abs(right[0]), delta=0.15)
        for anchor in (left, right):
            self.assertGreater(anchor[1], 2.0)
            self.assertLess(anchor[1], 4.5)

    def test_no_hands_raises(self):
        with self.assertRaises(ValueError):
            hand_anchor([box((0, 0, 0), (1, 1, 1), (9, 9, 9))], 1)
        with self.assertRaises(ValueError):
            hand_anchor([], -1)


class Cast(unittest.TestCase):
    def test_four_distinct_specs(self):
        self.assertEqual(len(CAST), 4)
        specs = list(CAST.values())
        self.assertEqual(len({s.name for s in specs}), 4)
        self.assertEqual(set(CAST), {s.name for s in specs})
        for spec in specs:
            self.assertEqual(spec.params.name, spec.name)
            self.assertTrue(spec.role)
            self.assertGreater(spec.scale, 0.5)
            self.assertLessEqual(spec.scale, 1.1)

    def test_scales_distinct(self):
        scales = [s.scale for s in CAST.values()]
        self.assertEqual(len(set(scales)), 4)

    def test_params_differ_pairwise(self):
        specs = list(CAST.values())
        numeric = [k for k, v in vars(specs[0].params).items()
                   if isinstance(v, (int, float))]
        self.assertGreater(len(numeric), 15)
        for i, a in enumerate(specs):
            for b in specs[i + 1:]:
                differing = [k for k in numeric
                             if getattr(a.params, k)
                             != getattr(b.params, k)]
                self.assertGreaterEqual(
                    len(differing), 5,
                    f"{a.name} vs {b.name}: only {differing} differ")

    def test_wardrobe_distinct(self):
        specs = list(CAST.values())
        self.assertEqual(
            len({s.wardrobe.shirt_color for s in specs}), 4)
        self.assertEqual(
            len({s.wardrobe.coat_color for s in specs}), 4)
        self.assertEqual(
            len({s.params.skin for s in specs}), 4)
        self.assertEqual(
            len({s.params.hair_color for s in specs}), 4)
        # exactly one hat in the cast (arun's cap), no coats/scarves
        self.assertEqual([s.name for s in specs if s.wardrobe.hat],
                         ["arun"])
        for spec in specs:
            self.assertFalse(spec.wardrobe.coat)
            self.assertFalse(spec.wardrobe.scarf)


class Primitives(unittest.TestCase):
    def test_box(self):
        assert_valid_mesh(self, box((0, 1, 0), (2, 2, 2),
                                    (200, 80, 40)))
        assert_valid_mesh(self, box((1, 2, 3), (1, 3, 0.5),
                                    (10, 20, 30), yaw=30, pitch=10,
                                    roll=5, top_color=(250, 240, 220),
                                    alpha=0.8))

    def test_disc_and_ring(self):
        assert_valid_mesh(self, disc((0, 2, 0), 1.0, (240, 200, 90)))
        assert_valid_mesh(self, disc((0, 2, 0), 1.0, (240, 200, 90),
                                     inner=0.5, yaw=20, pitch=40))

    def test_tube_and_cyl(self):
        assert_valid_mesh(self, tube(
            [(0, 0, 0), (0.5, 1, 0.2), (1.2, 1.6, 0)],
            0.08, (120, 90, 60)))
        assert_valid_mesh(self, tube(
            [(0, 0, 0), (0, 2, 0)], 0.1, (120, 90, 60),
            radii=[0.2, 0.05]))
        assert_valid_mesh(self, cyl((0, 0, 0), (1, 1, 0), 0.06,
                                    (80, 80, 90)))

    def test_ellipsoid(self):
        assert_valid_mesh(self, ellipsoid((0, 2, 0), (0.6, 0.8, 0.5),
                                          (90, 140, 200)))

    def test_grid_and_wall_plane(self):
        floor = grid_plane(-3, 3, -3, 3, 0.0,
                           lambda x, z: (100 + 10 * x, 90, 70))
        assert_valid_mesh(self, floor)
        self.assertTrue(np.allclose(floor.verts[:, 1], 0.0))
        wall = wall_plane(-3, 3, 0, 4, -2.0,
                          lambda x, y: (70, 80 + 10 * y, 100))
        assert_valid_mesh(self, wall)
        self.assertTrue(np.allclose(wall.verts[:, 2], -2.0))

    def test_quad(self):
        assert_valid_mesh(self, quad(
            [(-1, 0, 0), (1, 0, 0), (1, 2, 0), (-1, 2, 0)],
            (200, 200, 210)))

    def test_place_and_transform_point_agree(self):
        meshes = [box((1, 2, 0), (0.4, 0.4, 0.4), (1, 2, 3))]
        moved = place(meshes, yaw=35.0, offset=(0.5, 0, -1.0),
                      scale=1.5)[0]
        expected = transform_point(meshes[0].verts[0], yaw=35.0,
                                   offset=(0.5, 0, -1.0), scale=1.5)
        np.testing.assert_allclose(moved.verts[0], expected,
                                   atol=1e-9)
        assert_valid_mesh(self, moved)


class LightRigDefaults(unittest.TestCase):
    def test_defaults_equal_legacy_constants(self):
        rig = LightRig()
        np.testing.assert_array_equal(rig.key_dir, mr.KEY_DIR)
        np.testing.assert_array_equal(rig.key_col, mr._KEY_COL)
        self.assertEqual(rig.key_gain, mr._KEY_GAIN)
        np.testing.assert_array_equal(rig.rim_dir, mr.RIM_DIR)
        np.testing.assert_array_equal(rig.rim_col, mr._RIM_COL)
        self.assertEqual(rig.rim_gain, mr._RIM_GAIN)
        self.assertEqual(rig.edge_warm, mr._EDGE_WARM)
        np.testing.assert_array_equal(rig.fill_dir, mr._FILL_DIR)
        np.testing.assert_array_equal(rig.fill_col, mr._FILL_COL)
        self.assertEqual(rig.fill_gain, mr._FILL_GAIN)
        np.testing.assert_array_equal(rig.amb, mr._AMB_TERM)
        np.testing.assert_array_equal(rig.half_dir, mr._HALF_DIR)
        self.assertEqual(rig.exposure, 1.20)  # legacy hardcode

    def test_rig_none_vs_default_identical_render(self):
        scene = [
            grid_plane(-4, 4, -4, 2, 0.0,
                       lambda x, z: (80, 72, 64), name="floor"),
            box((-0.7, 1.0, 0), (1.0, 2.0, 1.0), (190, 90, 60),
                name="crate", top_color=(230, 170, 110)),
            ellipsoid((0.8, 1.4, 0.3), (0.55, 0.7, 0.55),
                      (70, 130, 200), name="mass"),
            disc((0.1, 3.0, -0.5), 0.7, (245, 205, 110),
                 name="sun-disc"),
            tube([(-1.4, 0.0, 0.6), (-1.1, 1.8, 0.4),
                  (-0.4, 2.6, 0.2)], 0.07, (120, 160, 90),
                 name="stem"),
        ]
        size = (270, 480)
        bg = gradient_bg(size, (30, 36, 58), (52, 48, 66),
                         (24, 22, 30))
        legacy = render_meshes(scene, size, focal=480 * 1.4,
                               center=(0.0, 1.8), cam_dist=11.0,
                               background=bg, light_rig=None)
        rigged = render_meshes(scene, size, focal=480 * 1.4,
                               center=(0.0, 1.8), cam_dist=11.0,
                               background=bg, light_rig=LightRig())
        self.assertEqual(legacy.size, size)
        self.assertEqual(np.asarray(legacy).tobytes(),
                         np.asarray(rigged).tobytes())
        # the scene actually drew something
        arr = np.asarray(legacy).astype(float)
        self.assertGreater(arr.std(), 5.0)
        self.assertGreater(len(np.unique(arr.reshape(-1, 3),
                                         axis=0)), 50)


class BackdropGrades(unittest.TestCase):
    def test_gradient_bg_size_and_endpoints(self):
        img = gradient_bg((270, 480), (10, 20, 30), (100, 110, 120),
                          (200, 190, 180))
        self.assertEqual(img.size, (270, 480))
        self.assertEqual(img.mode, "RGB")
        top = np.asarray(img)[0, 135].astype(int)
        bottom = np.asarray(img)[-1, 135].astype(int)
        self.assertTrue(np.allclose(top, (10, 20, 30), atol=3))
        self.assertTrue(np.allclose(bottom, (200, 190, 180), atol=3))

    def test_gradient_bg_sun_glow(self):
        plain = gradient_bg((180, 320), (40, 40, 60), (60, 55, 70),
                            (30, 28, 36))
        sunny = gradient_bg((180, 320), (40, 40, 60), (60, 55, 70),
                            (30, 28, 36),
                            sun=(0.5, 0.35, 0.4, (90, 60, 20)))
        self.assertEqual(sunny.size, plain.size)
        self.assertGreater(float(np.asarray(sunny).mean()),
                           float(np.asarray(plain).mean()))

    def test_grades_preserve_size(self):
        img = gradient_bg((180, 320), (70, 80, 120), (150, 120, 90),
                          (60, 45, 40),
                          sun=(0.6, 0.3, 0.35, (120, 80, 30)))
        for grade in (grade_warm, grade_golden):
            out = grade(img)
            self.assertEqual(out.size, img.size)
            self.assertEqual(out.mode, "RGB")
            self.assertFalse(np.array_equal(np.asarray(out),
                                            np.asarray(img)))

    def test_fade(self):
        img = Image.new("RGB", (32, 32), (200, 100, 50))
        self.assertIs(fade(img, 1.0), img)
        self.assertEqual(np.asarray(fade(img, 0.0)).max(), 0)
        half = np.asarray(fade(img, 0.5)).astype(int)
        self.assertTrue(np.allclose(half[0, 0], (100, 50, 25),
                                    atol=1))


if __name__ == "__main__":
    unittest.main()
