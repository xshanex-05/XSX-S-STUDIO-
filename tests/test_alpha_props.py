"""Alpha/translucent renderer + prop/street detail tests.

Run: python3 -m unittest tests.test_alpha_props -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import numpy as np
from PIL import Image

from rendering import mesh_renderer
from rendering.mesh_renderer import Mesh, render_meshes
from scene.props import prop_meshes
from scene.street3d import street_meshes

SIZE = (120, 120)


def _plane(z, color, alpha=1.0, half=1.0):
    v = np.array([[-half, -half, z], [half, -half, z],
                  [half, half, z], [-half, half, z]], float)
    return Mesh(v, np.array([(0, 1, 2), (0, 2, 3)]),
                np.tile(np.asarray(color, float), (4, 1)),
                double_sided=True, alpha=alpha)


def _render(meshes, bg=(0, 0, 0)):
    return np.asarray(render_meshes(
        meshes, SIZE, focal=120,
        background=Image.new("RGB", SIZE, bg))).astype(int)


class TestAlpha(unittest.TestCase):
    def test_default_alpha_opaque_unchanged(self):
        m = _plane(0, (255, 255, 255))
        self.assertFalse(m.translucent)
        self.assertTrue((m.alpha == 1.0).all())
        a = _render([m])
        b = _render([_plane(0, (255, 255, 255), alpha=1.0)])
        self.assertTrue((a == b).all())

    def test_alpha_zero_invisible_and_half_blends(self):
        bg = (10, 20, 30)
        zero = _render([_plane(0, (255, 255, 255), 0.0)], bg)
        self.assertTrue((zero[60, 60] == bg).all())
        full = _render([_plane(0, (255, 255, 255), 1.0)], bg)[60, 60]
        half = _render([_plane(0, (255, 255, 255), 0.5)], bg)[60, 60]
        expect = (full + np.array(bg)) / 2
        self.assertLessEqual(np.abs(half - expect).max(), 1)

    def test_per_vertex_alpha_gradient(self):
        m = _plane(0, (255, 255, 255),
                   alpha=np.array([0.0, 0.0, 1.0, 1.0]))
        img = np.asarray(render_meshes(
            [m], SIZE, focal=400,
            background=Image.new("RGB", SIZE, (0, 0, 0)))).astype(int)
        self.assertLess(img[105, 60].mean(), 25)    # bottom: near-clear
        self.assertGreater(img[15, 60].mean(), 150)  # top: solid

    def test_no_depth_write_stacking(self):
        one = _render([_plane(0, (255, 255, 255), 0.5)])[60, 60]
        two = _render([_plane(0, (255, 255, 255), 0.5),
                       _plane(1, (255, 255, 255), 0.5)])[60, 60]
        # second layer blends over the first: ~75% of full white
        self.assertGreater(two.mean(), one.mean() * 1.35)

    def test_sort_far_to_near_regardless_of_input_order(self):
        red_front = [_plane(1, (255, 0, 0), 0.55),
                     _plane(0, (0, 0, 255), 0.55)]
        a = _render(red_front)[60, 60]
        b = _render(list(reversed(red_front)))[60, 60]
        self.assertTrue((a == b).all())          # sorted, not input
        self.assertGreater(a[0], a[2])           # front red dominates
        blue_front = _render([_plane(0, (255, 0, 0), 0.55),
                              _plane(1, (0, 0, 255), 0.55)])[60, 60]
        self.assertGreater(blue_front[2], blue_front[0])

    def test_opaque_occludes_translucent_behind(self):
        img = _render([_plane(0, (255, 255, 255), 0.6),
                       _plane(2, (255, 0, 0), 1.0, half=0.5)])
        centre = img[60, 60]
        self.assertGreater(centre[0], 150)
        self.assertLess(centre[1], 12)   # no white bleed through
        # translucent in FRONT of opaque does blend over it
        img2 = _render([_plane(0, (255, 0, 0), 1.0),
                        _plane(2, (255, 255, 255), 0.5, half=0.5)])
        self.assertGreater(img2[60, 60][1], 60)

    def test_transformed_preserves_alpha(self):
        m = _plane(0, (255, 0, 0), alpha=0.4)
        t = m.transformed(np.eye(3), (1, 2, 3))
        self.assertTrue((t.alpha == 0.4).all())
        self.assertTrue(t.translucent)

    def test_c_and_numpy_agree_with_translucency(self):
        # The translucent pass is the same NumPy post-pass over the
        # opaque result on both paths, so it must agree exactly.
        # (The full street scene has a pre-existing opaque-only
        # C/NumPy edge divergence of a few silhouette pixels; the
        # translucent-only render below isolates the alpha pass.)
        def both(meshes, size, kw):
            a = np.asarray(render_meshes(meshes, size, **kw)).astype(int)
            orig = mesh_renderer._load_c_rasterizer
            mesh_renderer._load_c_rasterizer = lambda: None
            try:
                b = np.asarray(
                    render_meshes(meshes, size, **kw)).astype(int)
            finally:
                mesh_renderer._load_c_rasterizer = orig
            return np.abs(a - b).max()

        synthetic = [_plane(0, (200, 120, 60), 1.0),
                     _plane(1, (255, 255, 255), 0.5, half=0.7),
                     _plane(2, (80, 160, 255),
                            alpha=np.array([0.0, 0.3, 0.8, 0.5]),
                            half=0.5)]
        kw = dict(focal=300,
                  background=Image.new("RGB", SIZE, (13, 18, 30)))
        self.assertLessEqual(both(synthetic, SIZE, kw), 1)

        street = street_meshes(time=3.5, scroll=4.0) \
            + prop_meshes(time=3.5, scroll=4.0)
        translucent = [m for m in street if m.translucent]
        size = (270, 480)
        kw = dict(focal=size[1] * 1.6, center=(0, 3.4),
                  cam_dist=12.5,
                  background=Image.new("RGB", size, (13, 18, 30)))
        self.assertEqual(both(translucent, size, kw), 0)


class TestPropDetail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.props = prop_meshes(time=3.5, scroll=4.0)
        cls.street = street_meshes(time=3.5, scroll=4.0)

    def test_train_and_track_detail_present(self):
        names = {m.name for m in self.props}
        for expected in ("train-window-frame", "train-door",
                         "train-door-window", "train-wheel",
                         "train-bogie", "train-pantograph",
                         "train-roof-unit", "train-gangway",
                         "track-sleeper", "track-girder",
                         "train-glow", "lantern-bar", "lantern-glow",
                         "crate-plank", "crate-brace", "barrel-hoop",
                         "barrel-lid"):
            self.assertIn(expected, names)

    def test_steam_rain_pools_are_translucent(self):
        steam = [m for m in self.props if m.name == "steam"]
        self.assertGreater(len(steam), 20)  # layered puffs
        for m in steam:
            self.assertTrue(m.translucent)
            self.assertLess(m.alpha.max(), 0.45)
        rain = [m for m in self.street if m.name == "rain"]
        self.assertEqual(len(rain), 1)
        self.assertTrue(rain[0].translucent)
        self.assertLess(rain[0].alpha.max(), 0.85)
        for m in self.street + self.props:
            if m.name.endswith("pool"):
                self.assertTrue(m.translucent, m.name)
                self.assertAlmostEqual(float(m.alpha.min()), 0.0,
                                       places=6)

    def test_jazz_higher_larger_and_sign_glow(self):
        jazz = [m for m in self.street if m.name == "neon-JAZZ"]
        self.assertEqual(len(jazz), 1)
        v = jazz[0].verts
        self.assertGreater(v[:, 1].mean(), 6.1)        # hung high
        self.assertGreater(v[:, 2].mean(), -6.5)       # in front of pillars
        # v15 JAZZ moved/dimmed: letter height 0.499 (was >0.7)
        self.assertGreater(v[:, 1].max() - v[:, 1].min(), 0.45)
        self.assertLess(v[:, 0].mean(), -0.4)          # offset left
        names = {m.name for m in self.street}
        for expected in ("sign-border-glow", "sign-glow",
                         "lamp-glow", "wet-streak", "fog-sheet"):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
