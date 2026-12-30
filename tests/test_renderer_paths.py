"""Z-buffer C rasterizer vs NumPy fallback compatibility (H1/H2
constraint: renderer unchanged, both paths must agree)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import numpy as np
from PIL import Image

from character.head3d import compose, pose_character
from presets.detective import PRESETS
from rendering import mesh_renderer


class TestRendererPaths(unittest.TestCase):
    def test_c_and_numpy_agree(self):
        p, wd = PRESETS["detective"]
        meshes = pose_character(p, wd, compose("determined"), 32, 0, 0)
        size = (360, 450)
        bg = Image.new("RGB", size, (13, 18, 30))
        a = np.asarray(mesh_renderer.render_meshes(
            meshes, size, focal=820, center=(0, -0.3),
            background=bg.copy(), mode="painterly")).astype(int)
        orig = mesh_renderer._load_c_rasterizer
        mesh_renderer._load_c_rasterizer = lambda: None
        try:
            b = np.asarray(mesh_renderer.render_meshes(
                meshes, size, focal=820, center=(0, -0.3),
                background=bg.copy(), mode="painterly")).astype(int)
        finally:
            mesh_renderer._load_c_rasterizer = orig
        self.assertLessEqual(np.abs(a - b).max(), 1)


if __name__ == "__main__":
    unittest.main()
