"""Render v5: shadow tuning (slope bias, PCSS-lite, gap
attenuation, caster LOD), expanded wet-reflection coverage,
C post core vs NumPy fallback agreement, half-res bloom."""
import unittest

import numpy as np
from PIL import Image, ImageFilter

from rendering import grade, shadows
from rendering.grade import (apply_planar_reflection,
                             apply_wet_reflection, mirror_meshes,
                             neon_bloom, prepare_reflectors)
from rendering.mesh_renderer import (Mesh, ellipsoid_proxy,
                                     render_meshes, vertex_normals)
from rendering.post_core import load_post_core
from rendering.shadows import (SHADOW_GAP_FLOOR, SHADOW_LIGHT_DIR,
                               SHADOW_STRENGTH, apply_shadow_map,
                               build_shadow_map)
from scene.props import prop_meshes, prop_reflection_meshes
from scene.street3d import (_box_flat, _ground_quad,
                            neon_text_mesh, reflection_source_meshes,
                            street_meshes)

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


class TestShadowTuningV5(unittest.TestCase):
    def test_defaults_pinned(self):
        # v4 was strength 0.55, constant bias 0.045, 768px/4.8
        self.assertLess(SHADOW_STRENGTH, 0.55)
        self.assertGreater(SHADOW_STRENGTH, 0.35)
        self.assertGreater(SHADOW_GAP_FLOOR, 0.0)
        self.assertLess(SHADOW_GAP_FLOOR, 1.0)
        _g, box = _scene()
        smap = build_shadow_map([box])
        self.assertEqual(smap.resolution, 640)
        self.assertAlmostEqual(smap.radius, 4.2)

    def test_slope_scaled_bias(self):
        _g, box = _scene()
        smap = build_shadow_map([box], resolution=512)
        ground = smap.bias_for(np.array([[0, 1, 0]], float))[0]
        grazing = smap.bias_for(np.array([[0, 0, 1]], float))[0]
        away = smap.bias_for(np.array([[0, 0, -1]], float))[0]
        # ground keeps a small bias (planted contact), grazing
        # receivers get several times more (no acne), capped
        self.assertLess(float(ground), 0.03)
        self.assertGreater(float(grazing), float(ground) * 2.5)
        self.assertLessEqual(float(away),
                             smap.bias + smap.bias_slope
                             * smap.texel * 2.0 + 1e-6)

    def test_light_throw_shorter_than_v4(self):
        lx, ly, lz = SHADOW_LIGHT_DIR
        throw = (lx ** 2 + lz ** 2) ** 0.5 / ly
        v4_throw = (0.55 ** 2 + 0.32 ** 2) ** 0.5 / 1.20
        self.assertLess(throw, v4_throw * 0.8)
        # and the cast shadow's centroid actually lands closer
        _g, box = _scene()
        cents = []
        for light in ((0.55, 1.20, 0.32), SHADOW_LIGHT_DIR):
            smap = build_shadow_map([box], light_dir=light,
                                    resolution=512)
            xs = np.linspace(-2.5, 0.5, 121)
            pts = np.stack([xs, np.zeros_like(xs),
                            np.full_like(xs, -0.3)], axis=1)
            f = smap.shadow_factor(pts)
            cents.append(float((xs * f).sum() / f.sum()))
        self.assertGreater(cents[1], cents[0] + 0.1)

    def test_gap_grows_with_throw_and_attenuates(self):
        # occluder gap: ground beside a low caster (shoe-like,
        # contact) vs ground in a tall caster's thrown shadow
        low = _box_flat((0, 0.2, 0), (0.8, 0.4, 0.8),
                        (205, 85, 60), name="crate-low")
        tall = _box_flat((0, 2.0, 0), (0.8, 4.0, 0.8),
                         (205, 85, 60), name="crate-tall")
        cover_lo, gap_lo = build_shadow_map(
            [low], resolution=512).shadow_factor(
                np.array([[-0.5, 0.0, 0.0]]), return_gap=True)
        cover_hi, gap_hi = build_shadow_map(
            [tall], resolution=512).shadow_factor(
                np.array([[-1.5, 0.0, -0.7]]), return_gap=True)
        self.assertGreater(float(cover_lo[0]), 0.5)
        self.assertGreater(float(cover_hi[0]), 0.5)
        self.assertGreater(float(gap_hi[0]),
                           float(gap_lo[0]) * 3.0)
        _g, box = _scene()
        smap = build_shadow_map([box], resolution=512)
        # apply: far shadow darkens less per unit coverage
        ground, box = _scene()
        img, depth = _render([ground, box])
        out = apply_shadow_map(img, depth, smap, FOCAL,
                               center=CENTER, cam_dist=CAM)
        diff = (np.asarray(img).astype(int).sum(axis=2)
                - np.asarray(out).astype(int).sum(axis=2))
        self.assertGreater(int((diff > 20).sum()), 200)
        ys, xs = np.nonzero(diff > 20)
        self.assertLess(float(np.median(xs)), SIZE[0] // 2)

    def test_caster_lod_proxy(self):
        dense = ellipsoid_proxy(
            _box_flat((0, 1, 0), (1, 2, 1), (200, 80, 60),
                      name="crate-dense"), seg=48, rings=36)
        self.assertGreater(len(dense.faces),
                           shadows.SHADOW_PROXY_TRIS)
        smap = build_shadow_map([dense], resolution=256)
        self.assertEqual(smap.proxy_casters, 1)
        self.assertLess(smap.triangles, 400)
        # proxy preserves bbox extents
        proxy = ellipsoid_proxy(dense)
        np.testing.assert_allclose(
            proxy.verts.max(axis=0) - proxy.verts.min(axis=0),
            dense.verts.max(axis=0) - dense.verts.min(axis=0),
            atol=0.02)


class TestPostCoreAgreement(unittest.TestCase):
    def setUp(self):
        if load_post_core() is None:
            self.skipTest("no C compiler for post core")

    def test_shadow_c_vs_numpy(self):
        ground, box = _scene()
        img, depth = _render([ground, box])
        smap = build_shadow_map([box], resolution=512)
        a = apply_shadow_map(img, depth, smap, FOCAL,
                             center=CENTER, cam_dist=CAM)
        b = apply_shadow_map(img, depth, smap, FOCAL,
                             center=CENTER, cam_dist=CAM,
                             _force_numpy=True)
        d = np.abs(np.asarray(a).astype(int)
                   - np.asarray(b).astype(int))
        self.assertLess(float(d.mean()), 1.0)
        self.assertLessEqual(int(d.max()), 6)

    def test_planar_c_vs_numpy(self):
        ground = _ground_quad(-6, 6, -6, 8, 0.0, (95, 105, 125),
                              "ground")
        neon = neon_text_mesh("BAR", (-1.4, 1.5, -1.6),
                              (255, 70, 105), cell=0.09,
                              name="neon-BAR")
        img, depth = _render([ground, neon])
        rimg, rdepth = render_meshes(
            mirror_meshes([neon]), (160, 210), focal=FOCAL / 2,
            center=CENTER, cam_dist=CAM,
            background=Image.new("RGB", (160, 210), (0, 0, 0)),
            return_depth=True)
        a = apply_planar_reflection(img, depth, rimg, rdepth,
                                    FOCAL, center=CENTER,
                                    cam_dist=CAM, time=1.3)
        b = apply_planar_reflection(img, depth, rimg, rdepth,
                                    FOCAL, center=CENTER,
                                    cam_dist=CAM, time=1.3,
                                    _force_numpy=True)
        d = np.abs(np.asarray(a).astype(int)
                   - np.asarray(b).astype(int))
        self.assertLess(float(d.mean()), 1.0)
        self.assertLessEqual(int(d.max()), 6)
        # reflection actually landed (not both identity)
        changed = np.abs(np.asarray(a).astype(int)
                         - np.asarray(img).astype(int)).sum(axis=2)
        self.assertGreater(int((changed > 25).sum()), 40)


class TestReflectionCoverageV5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.street = street_meshes(time=2.5, scroll=5.0,
                                   planar_reflection=True)
        cls.props = prop_meshes(time=2.5, scroll=5.0,
                                planar_reflection=True)

    def test_street_coverage_expanded(self):
        src = reflection_source_meshes(self.street, extra=[])
        names = {m.name for m in src}
        for expected in ("building", "back-wall", "shopfront-glass",
                         "shopfront-sign", "window-core", "awning",
                         "lamp-pole", "lamp-head", "neon-JAZZ",
                         "sign-board", "pilaster"):
            self.assertIn(expected, names)
        for excluded in ("ground", "rain", "wet-sheen",
                         "sign-pool", "lamp-pool", "window-frame",
                         "window-sill", "fog-sheet", "sidewalk",
                         "puddle"):
            self.assertNotIn(excluded, names)

    def test_diffuse_gain_scaled_emissive_full(self):
        src = {m.name: m for m in
               reflection_source_meshes(self.street, extra=[])}
        orig = {m.name: m for m in self.street}
        self.assertLess(float(src["building"].colors.mean()),
                        float(orig["building"].colors.mean()))
        np.testing.assert_allclose(
            src["neon-JAZZ"].colors, orig["neon-JAZZ"].colors)

    def test_prop_coverage_expanded(self):
        names = {m.name for m in prop_reflection_meshes(self.props)}
        for expected in ("train-car", "train-window",
                         "train-stripe", "train-door", "crate",
                         "barrel", "lantern-post", "lantern-glass",
                         "track-girder", "track-pillar",
                         "flying-car"):
            self.assertIn(expected, names)
        for excluded in ("fg-pillar", "steam", "train-streak",
                         "lantern-pool", "puddle-ripple",
                         "prop-shadow"):
            self.assertNotIn(excluded, names)

    def test_prepare_reflectors_lod_and_cull(self):
        tiny_dark = _box_flat((0, 1, 0), (0.03, 0.03, 0.03),
                              (40, 40, 50), name="button")
        tiny_bright = _box_flat((0.5, 1, 0), (0.03, 0.03, 0.03),
                                (255, 240, 200), name="flame")
        dense = ellipsoid_proxy(
            _box_flat((-0.5, 2, 0), (1, 2, 1), (90, 90, 110),
                      name="head"), seg=48, rings=36)
        off_frame = _box_flat((60, 2, -4), (2, 4, 2),
                              (90, 90, 110), name="far")
        kept = prepare_reflectors(
            [tiny_dark, tiny_bright, dense, off_frame],
            (378, 672), focal=800, center=(0, 3.0), cam_dist=12.5)
        names = [m.name for m in kept]
        self.assertNotIn("button", names)
        self.assertIn("flame", names)
        self.assertNotIn("far", names)
        head = [m for m in kept if m.name == "head"][0]
        self.assertLess(len(head.faces), 400)

    def test_wet_defaults_pinned(self):
        self.assertLess(grade.WET_STRENGTH, 0.95)
        self.assertLess(grade.WET_BASE, 0.50)      # drier asphalt
        self.assertGreater(grade.WET_HERO, 0.32)   # wetter hero
        self.assertLess(grade.WET_ALPHA_CAP, 0.92)
        self.assertGreater(grade.WET_FRESNEL_EXP, 2.0)


class TestSpeedPathsV5(unittest.TestCase):
    def test_vertex_normals_match_reference(self):
        rng = np.random.default_rng(3)
        verts = rng.normal(size=(300, 3))
        faces = rng.integers(0, 300, size=(500, 3))
        tris = verts[faces]
        fn = np.cross(tris[:, 1] - tris[:, 0],
                      tris[:, 2] - tris[:, 0])
        ref = np.zeros_like(verts)
        for k in range(3):
            np.add.at(ref, faces[:, k], fn)
        ln = np.sqrt((ref * ref).sum(axis=1, keepdims=True))
        ln[ln == 0] = 1.0
        np.testing.assert_allclose(vertex_normals(verts, faces),
                                   ref / ln, atol=1e-12)

    def test_bloom_half_res_close_to_full(self):
        img = Image.new("RGB", (540, 960), (16, 22, 36))
        px = np.asarray(img).copy()
        px[200:260, 100:400] = (255, 180, 90)
        px[600:640, 60:200] = (120, 225, 255)
        img = Image.fromarray(px)
        # v4 full-res reference
        a = np.asarray(img).astype(np.float32)
        lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
        mask = np.clip((lum - 165.0) / 90.0, 0, 1)[..., None]
        bright = Image.fromarray(
            np.clip(a * mask, 0, 255).astype(np.uint8))
        glow = np.asarray(bright.filter(
            ImageFilter.GaussianBlur(14))).astype(np.float32)
        glow *= 0.55
        ref = 255.0 - (255.0 - a) * (255.0
                                      - np.clip(glow, 0, 255)) / 255.0
        out = np.asarray(neon_bloom(img)).astype(np.float32)
        self.assertLess(float(np.abs(out - ref).mean()), 2.0)
        self.assertGreater(float(out.max()), 200.0)


if __name__ == "__main__":
    unittest.main()
