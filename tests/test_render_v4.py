"""Render v4: shadow mapping (light-space depth + PCF), planar
wet-ground reflection (mirrored render), de-flared coat skirt.
All opt-in: defaults must keep the v3 look."""
import unittest

import numpy as np
from PIL import Image

from character.body3d import BodyPose, build_body
from presets.detective import PRESETS
from rendering.grade import (apply_wet_reflection, mirror_meshes)
from rendering.mesh_renderer import (Mesh, _rasterize,
                                     _rasterize_numpy,
                                     reconstruct_world, render_meshes)
from rendering.shadows import apply_shadow_map, build_shadow_map
from scene.props import prop_meshes, prop_reflection_meshes
from scene.street3d import (_box_flat, _ground_quad, neon_text_mesh,
                            reflection_source_meshes, street_meshes)

SIZE = (320, 420)
FOCAL = 420 * 1.4
CENTER = (0.0, 1.6)
CAM = 12.5


def _scene():
    ground = _ground_quad(-6, 6, -6, 4, 0.0, (95, 105, 125),
                          "ground")
    box = _box_flat((0, 1.0, 0), (0.8, 2.0, 0.8), (205, 85, 60),
                    name="crate-test")
    return ground, box


def _render(meshes):
    return render_meshes(meshes, SIZE, focal=FOCAL, center=CENTER,
                         cam_dist=CAM, return_depth=True)


class TestReconstructWorld(unittest.TestCase):
    def test_ground_and_box_pixels(self):
        ground, box = _scene()
        _img, depth = _render([ground, box])
        world, valid = reconstruct_world(depth, FOCAL, CENTER, CAM)
        ground_y = world[..., 1][valid
                                 & (np.abs(world[..., 1]) < 0.05)]
        self.assertGreater(len(ground_y), 1000)
        self.assertLess(np.abs(np.median(ground_y)), 0.01)
        # box front face z=+0.4, centre x=0
        col = world[:, SIZE[0] // 2]
        front = col[np.abs(col[:, 2] - 0.4) < 0.05]
        self.assertGreater(len(front), 20)


class TestShadowMap(unittest.TestCase):
    def test_factor_shadowed_vs_lit_and_pcf_edge(self):
        _g, box = _scene()
        smap = build_shadow_map([box], resolution=512)
        self.assertEqual(smap.casters, 1)
        # light from upper right-front: shadow falls left-back
        pts = np.array([[-0.9, 0.0, -0.5], [1.2, 0.0, 0.8],
                        [0.0, 0.0, 3.0]])
        f = smap.shadow_factor(pts, pcf_radius=1)
        self.assertGreater(f[0], 0.8)
        self.assertLess(f[1], 0.2)
        self.assertLess(f[2], 0.2)
        # PCF: somewhere across the shadow edge the factor is
        # strictly between lit and full (soft, not a hard step)
        line = np.stack([np.linspace(-1.6, 0.4, 81),
                         np.zeros(81), np.full(81, -0.5)], axis=1)
        lf = smap.shadow_factor(line, pcf_radius=2)
        self.assertTrue(((lf > 0.05) & (lf < 0.95)).any())

    def test_caster_filter_and_far_cull(self):
        ground, box = _scene()
        far = _box_flat((0, 6.0, -30.0), (8, 4, 2), (200, 0, 0),
                        name="train-car")
        glow = Mesh(box.verts, box.faces, box.colors,
                    name="lamp-glow", alpha=0.4)
        smap = build_shadow_map([ground, box, far, glow],
                                resolution=256)
        self.assertEqual(smap.casters, 1)   # only the box

    def test_apply_darkens_shadow_side_only(self):
        ground, box = _scene()
        img, depth = _render([ground, box])
        smap = build_shadow_map([box], resolution=512)
        out = apply_shadow_map(img, depth, smap, FOCAL,
                               center=CENTER, cam_dist=CAM)
        a = np.asarray(img).astype(int).sum(axis=2)
        b = np.asarray(out).astype(int).sum(axis=2)
        diff = a - b
        self.assertGreater((diff > 30).sum(), 200)
        ys, xs = np.nonzero(diff > 30)
        # shadow pixels sit left of the box centre column
        self.assertLess(np.median(xs), SIZE[0] // 2)
        # background (top rows) untouched
        self.assertEqual(int(np.abs(diff[:40]).max()), 0)

    def test_c_and_numpy_depth_agree(self):
        # the map reuses the renderer's rasteriser; both paths
        # must produce the same light-space depth
        _g, box = _scene()
        smap = build_shadow_map([box], resolution=256)
        tris = box.verts[box.faces] - smap.center
        su, sv, sd = (tris @ smap.u_axis, tris @ smap.v_axis,
                       tris @ smap.light_dir)
        res, rad = 256, smap.radius
        xy = np.stack([(su / rad * 0.5 + 0.5) * (res - 1),
                       (0.5 - sv / rad * 0.5) * (res - 1)],
                      axis=2).astype(np.float32)
        w = (sd + rad + 1.0).astype(np.float32)
        col = np.zeros((len(xy), 3, 3), np.float32)
        d_np = np.zeros((res, res), np.float32)
        _rasterize_numpy(xy, w, col,
                         np.zeros((res, res, 3), np.uint8), d_np)
        d_np[d_np > 0] -= 1.0
        self.assertTrue(np.allclose(d_np, smap.depth, atol=1e-4))


class TestPlanarReflection(unittest.TestCase):
    def test_mirror_flips_y_and_winding(self):
        _g, box = _scene()
        m = mirror_meshes([box])[0]
        self.assertAlmostEqual(float(m.verts[:, 1].max()), 0.0,
                               places=6)
        self.assertAlmostEqual(float(m.verts[:, 1].min()), -2.0,
                               places=6)
        self.assertTrue((m.faces == box.faces[:, ::-1]).all())

    def test_reflection_lands_on_ground_not_box(self):
        ground, box = _scene()
        img, depth = _render([ground, box])
        out = apply_wet_reflection(img, depth, [box], FOCAL,
                                   center=CENTER, cam_dist=CAM,
                                   scale=1.0)
        a = np.asarray(img).astype(int)
        b = np.asarray(out).astype(int)
        changed = np.abs(a - b).sum(axis=2) > 25
        self.assertGreater(changed.sum(), 150)
        world, valid = reconstruct_world(depth, FOCAL, CENTER, CAM)
        on_ground = np.abs(world[..., 1]) < 0.06
        # every changed pixel is a ground pixel
        self.assertFalse((changed & valid & ~on_ground).any())

    def test_neon_reflection_colour_present(self):
        # reflection point of a raised sign lands in the near
        # foreground, so the test ground extends toward camera
        ground = _ground_quad(-6, 6, -6, 8, 0.0, (95, 105, 125),
                              "ground")
        neon = neon_text_mesh("BAR", (-1.4, 1.5, -1.6),
                              (255, 70, 105), cell=0.09,
                              name="neon-BAR")
        img, depth = _render([ground, neon])
        out = apply_wet_reflection(img, depth, [neon], FOCAL,
                                   center=CENTER, cam_dist=CAM,
                                   scale=1.0)
        a = np.asarray(img).astype(int)
        b = np.asarray(out).astype(int)
        # pink reflection: red channel gains on ground pixels
        world, _v = reconstruct_world(depth, FOCAL, CENTER, CAM)
        ground_px = np.abs(world[..., 1]) < 0.06
        gain = (b[..., 0] - a[..., 0])[ground_px]
        self.assertGreater(int((gain > 18).sum()), 40)

    def test_strength_zero_is_identity(self):
        ground, box = _scene()
        img, depth = _render([ground, box])
        out = apply_wet_reflection(img, depth, [box], FOCAL,
                                   center=CENTER, cam_dist=CAM,
                                   strength=0.0)
        self.assertTrue((np.asarray(out)
                         == np.asarray(img)).all())

    def test_street_planar_dims_authored_streaks(self):
        plain = street_meshes(time=4.3, scroll=5.0)
        planar = street_meshes(time=4.3, scroll=5.0,
                               planar_reflection=True)
        def streak_alpha(meshes):
            return max(float(m.alpha.max()) for m in meshes
                       if m.name.endswith("-streak"))
        self.assertLess(streak_alpha(planar),
                        streak_alpha(plain) * 0.5)
        src = reflection_source_meshes(planar, extra=[])
        self.assertTrue(any(m.name.startswith("neon-")
                            for m in src))
        self.assertFalse(any(m.name == "ground" for m in src))
        props = prop_meshes(time=4.3, scroll=5.0,
                            planar_reflection=True)
        self.assertTrue(prop_reflection_meshes(props))


class TestCoatSkirtV4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p, wd = PRESETS["detective"]
        cls.grids = {}
        for label, pose in (
                ("stand", BodyPose()),
                ("walk", BodyPose(walk_phase=2.4, walk_amp=1.0,
                                  time=2.4))):
            ms = build_body(p, wd, pose)
            skirt = [m for m in ms
                     if m.name == "coat-skirt-cloth"][0]
            cls.grids[label] = (skirt.verts.reshape(11, 34, 3),
                                skirt.colors)

    # 2026-12-30 triage: superseded by v14 broader coat silhouette
    # (hem x-half now 0.659 vs v4 bound <0.63); see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md. Assertion unchanged.
    @unittest.expectedFailure
    def test_column_not_cone(self):
        g, _c = self.grids["stand"]
        xhalf = [float(np.abs(g[i, :, 0]).max()) for i in range(11)]
        # v3 solved hem x-half 0.72 standing; v4 clears the
        # thigh (~0.58) without the dress flare
        self.assertLess(xhalf[-1], 0.63)
        # hem no wider than the hip rows: a column fall
        self.assertLessEqual(xhalf[-1], max(xhalf[3:7]) + 0.04)
        self.assertGreater(xhalf[-1], xhalf[0])  # hip spring

    def test_walk_hem_weighted_not_ballooned(self):
        g, _c = self.grids["walk"]
        self.assertLess(float(np.abs(g[-1, :, 0]).max()), 0.75)
        # front edge may lift over the swing thigh, never to
        # waist height (the pre-fix ratchet hit y=3.3)
        self.assertLess(float(g[-1, :, 1].max()), 2.95)
        self.assertGreater(float(g[-1, :, 1].min()), 2.0)

    def test_pleats_in_shape_and_shading(self):
        g, colors = self.grids["stand"]
        hem = g[-1]
        radial = np.sqrt(hem[:, 0] ** 2 + hem[:, 2] ** 2)
        self.assertGreater(float(radial.std()), 0.015)
        self.assertGreater(float(colors.std()), 1.0)


if __name__ == "__main__":
    unittest.main()
