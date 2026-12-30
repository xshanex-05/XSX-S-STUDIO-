"""Scene v3: building depth, wet reflections, dynamic shadow
API, depth fog, C/NumPy translucent agreement, merge budget.

Run: python3 -m unittest tests.test_scene_v3 -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import numpy as np
from PIL import Image

from rendering import mesh_renderer
from rendering.grade import (character_shadow_meshes,
                             contact_shadow_mesh,
                             projected_shadow_mesh)
from rendering.mesh_renderer import Mesh, render_meshes
from scene.props import prop_meshes
from scene.street3d import apply_fog, street_meshes


def _by_name(meshes, name):
    return [m for m in meshes if m.name == name]


class TestBuildingDepth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.street = street_meshes(time=3.5, scroll=4.0)
        cls.props = prop_meshes(time=3.5, scroll=4.0)
        cls.names = {m.name for m in cls.street + cls.props}

    def test_architecture_detail_present(self):
        for expected in (
                "building", "back-building", "back-wall",
                "building-plinth", "cornice", "parapet",
                "pilaster", "floor-band", "pipe", "fire-escape",
                "water-tower", "ghost-sign", "window",
                "window-frame", "window-reveal", "window-core",
                "window-curtain", "window-sill", "window-lintel",
                "window-grime", "mullion", "shopfront-glass",
                "shopfront-sign-glow", "awning", "awning-valance",
                "sidewalk", "curb", "crosswalk", "manhole",
                "puddle", "hero-pool", "asphalt-patch",
                "wet-sheen", "lamp-cone", "sign-wash",
                "sign-shaft", "sign-bracket", "train-passenger",
                "train-curtain", "fg-poster", "prop-shadow"):
            self.assertIn(expected, self.names)

    def test_window_parts_merged_and_many(self):
        window = _by_name(self.street, "window")
        self.assertEqual(len(window), 1)  # merged, not 276 meshes
        # hundreds of window units across front/side/back facades
        self.assertGreater(len(window[0].faces), 400)
        frame = _by_name(self.street, "window-frame")
        self.assertEqual(len(frame), 1)
        self.assertGreater(len(frame[0].faces),
                           len(window[0].faces))

    def test_side_wall_windows_exist(self):
        # inner side facades sit near |x| ~= 3.15 (nearest
        # buildings); front-facade windows alone would not put
        # glass vertices there at varied z
        v = _by_name(self.street, "window")[0].verts
        side = v[(np.abs(v[:, 0]) > 3.0) & (np.abs(v[:, 0]) < 3.4)]
        self.assertGreater(len(side), 40)
        self.assertGreater(side[:, 2].max() - side[:, 2].min(),
                           1.5)

    def test_back_slabs_at_varied_depths(self):
        v = np.concatenate(
            [m.verts for m in self.street
             if m.name in ("back-building", "back-wall")])
        fronts = np.unique(np.round(v[:, 2], 2))
        self.assertGreaterEqual(len(fronts), 4)
        self.assertGreater(v[:, 1].max(), 10.5)  # varied heights

    def test_lit_and_dark_glass_variety(self):
        cols = _by_name(self.street, "window")[0].colors
        lum = cols.mean(axis=1)
        self.assertGreater((lum > 120).sum(), 100)   # lit glass
        self.assertGreater((lum < 60).sum(), 100)    # dark glass
        warm = (cols[:, 0] > cols[:, 2] + 40).sum()
        cool = (cols[:, 2] > cols[:, 0] + 20).sum()
        self.assertGreater(warm, 50)
        self.assertGreater(cool, 20)

    def test_merge_budget(self):
        # v2 was 840 meshes for far less detail
        self.assertLess(len(self.street) + len(self.props), 340)

    def test_deterministic(self):
        a = street_meshes(time=3.5, scroll=4.0)
        wa = _by_name(a, "window")[0].verts
        wb = _by_name(self.street, "window")[0].verts
        self.assertTrue(np.array_equal(wa, wb))


class TestReflectionsAndFog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.street = street_meshes(time=3.5, scroll=4.0)
        cls.props = prop_meshes(time=3.5, scroll=4.0)

    def test_wet_streaks_have_sheen_and_core(self):
        core = _by_name(self.street, "wet-streak")
        sheen = _by_name(self.street, "wet-streak-sheen")
        self.assertEqual(len(core), 1)
        self.assertEqual(len(sheen), 1)
        self.assertTrue(core[0].translucent)
        self.assertGreater(len(core[0].faces), 200)
        # sheen fades to zero at its rim
        self.assertAlmostEqual(float(sheen[0].alpha.min()), 0.0,
                               places=6)
        for name in ("shop-streak", "puddle-streak",
                     "train-streak", "lantern-streak"):
            found = _by_name(self.street + self.props, name)
            self.assertTrue(found, name)
            self.assertTrue(all(m.translucent for m in found))

    def test_puddles_translucent(self):
        puddles = _by_name(self.street + self.props, "puddle")
        self.assertGreaterEqual(len(puddles), 8)
        for m in puddles:
            self.assertTrue(m.translucent)
            self.assertLess(m.alpha.max(), 0.5)

    def test_light_cones_fade_to_ground(self):
        for name in ("lamp-cone", "lantern-cone", "sign-shaft"):
            cones = _by_name(self.street + self.props, name)
            self.assertTrue(cones, name)
            for m in cones:
                self.assertTrue(m.translucent)
                self.assertAlmostEqual(float(m.alpha.min()), 0.0,
                                       places=6)
                self.assertLess(m.alpha.max(), 0.2)

    def test_steam_stronger_but_soft(self):
        steam = _by_name(self.props, "steam")
        self.assertGreaterEqual(len(steam), 36)
        for m in steam:
            self.assertTrue(m.translucent)
            self.assertLess(m.alpha.max(), 0.45)

    def test_depth_fog_monotonic_and_hero_clear(self):
        # depth w for z = 2 (foreground), 0 (character),
        # -6.9 (train), -8.8 (back slab), background
        img = Image.new("RGB", (5, 4), (200, 200, 200))
        zs = [2.0, 0.0, -6.9, -8.8]
        w = np.zeros((4, 5), np.float32)
        for i, z in enumerate(zs):
            w[:, i] = 1.0 / (12.5 - z)
        out = np.asarray(apply_fog(img, w)).astype(int)
        lum = out[1].mean(axis=1)
        # nearer = less fogged = brighter (fog colour is dark)
        self.assertTrue(all(lum[i] > lum[i + 1]
                            for i in range(4)))
        self.assertGreater(lum[1], 185)   # character ~clear
        self.assertLess(lum[3], 165)      # back slab fogged
        self.assertLess(lum[4], lum[3])   # background most


class TestShadowAPI(unittest.TestCase):
    def test_contact_shadow_alpha_falloff(self):
        m = contact_shadow_mesh()
        self.assertTrue(m.translucent)
        self.assertGreater(m.alpha.max(), 0.5)
        self.assertAlmostEqual(float(m.alpha.min()), 0.0, places=6)
        self.assertTrue(np.allclose(m.verts[:, 1], 0.006))
        self.assertGreater(len(m.faces), 50)

    def test_shadow_follows_xz(self):
        a = contact_shadow_mesh(0.0, 0.0)
        b = contact_shadow_mesh(1.25, -0.75)
        self.assertAlmostEqual(
            float(b.verts[:, 0].mean() - a.verts[:, 0].mean()),
            1.25, places=5)
        self.assertAlmostEqual(
            float(b.verts[:, 2].mean() - a.verts[:, 2].mean()),
            -0.75, places=5)

    def test_projected_shadow_throws_away_from_key(self):
        m = projected_shadow_mesh(0.0, 0.0, height=3.4)
        # key light is upper-right-front: shadow falls left-back
        self.assertLess(m.verts[:, 0].mean(), -0.15)
        self.assertLess(m.verts[:, 2].mean(), -0.15)
        taller = projected_shadow_mesh(0.0, 0.0, height=5.0)
        self.assertLess(taller.verts[:, 2].mean(),
                        m.verts[:, 2].mean())
        self.assertTrue(m.translucent)
        self.assertAlmostEqual(float(m.alpha.min()), 0.0, places=6)

    def test_character_shadow_pair_and_strength(self):
        pair = character_shadow_meshes(0.5, 0.25)
        self.assertEqual([m.name for m in pair],
                         ["projected-shadow", "contact-shadow"])
        faint = character_shadow_meshes(0.5, 0.25, strength=0.5)
        for strong, weak in zip(pair, faint):
            self.assertAlmostEqual(float(weak.alpha.max()),
                                   float(strong.alpha.max()) / 2,
                                   places=5)

    def test_shadow_darkens_ground_where_character_is(self):
        ground = Mesh(
            np.array([[-4, 0, 3], [4, 0, 3], [4, 0, -4],
                      [-4, 0, -4]], float),
            np.array([(0, 1, 2), (0, 2, 3)]),
            np.tile(np.array([120.0, 130, 145]), (4, 1)),
            double_sided=True, name="ground")
        size = (200, 200)
        kw = dict(focal=300, center=(0, 0.6), cam_dist=12.5,
                  background=Image.new("RGB", size, (0, 0, 0)))
        plain = np.asarray(render_meshes([ground], size, **kw)) \
            .astype(int)
        shadowed = np.asarray(render_meshes(
            [ground] + character_shadow_meshes(1.0, 0.0),
            size, **kw)).astype(int)
        # find the darkest shadowed-vs-plain pixel: it must be
        # right of centre (shadow follows x=+1), and much darker
        diff = plain.mean(axis=2) - shadowed.mean(axis=2)
        y, x = np.unravel_index(np.argmax(diff), diff.shape)
        self.assertGreater(diff[y, x], 25)
        self.assertGreater(x, size[0] // 2)


class TestTranslucentPaths(unittest.TestCase):
    def test_c_and_numpy_translucent_exact_random(self):
        if mesh_renderer._load_c_rasterizer() is None \
                or mesh_renderer._C_TRANS is None:
            self.skipTest("no C rasterizer on this machine")
        rng = np.random.default_rng(11)
        n = 400
        xy = rng.uniform(-20, 220, (n, 3, 2))
        w = rng.uniform(0.03, 0.12, (n, 3))
        col = rng.uniform(0, 255, (n, 3, 3))
        alpha = rng.uniform(0, 0.9, (n, 3))
        depth = rng.uniform(0, 0.05, (200, 200)).astype(np.float32)
        base = rng.integers(0, 255, (200, 200, 3)).astype(np.uint8)
        a = base.copy()
        mesh_renderer._rasterize_translucent(
            xy, w, col, alpha, a, depth)
        b = base.copy()
        mesh_renderer._rasterize_translucent_numpy(
            xy, w, col, alpha, b, depth)
        self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()
