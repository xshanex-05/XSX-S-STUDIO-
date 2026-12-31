"""Lantern Keeper v2 tests (pure python, no bpy).

v2 is a Blender script, so import safety is checked statically (AST):
no scene work at import, build only under main(). The post bloom is
pure PIL/numpy and tested directly: warm bright pixels glow, dark
pixels stay dark.
"""
import ast
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_post():
    spec = importlib.util.spec_from_file_location(
        "lantern_keeper_v2_post",
        os.path.join(ROOT, "blender", "lantern_keeper_v2_post.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestV2ImportSafety(unittest.TestCase):
    def test_no_top_level_scene_work(self):
        src = open(os.path.join(
            ROOT, "blender", "lantern_keeper_v2.py")).read()
        tree = ast.parse(src)
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(
                    node.value, ast.Call):
                func = node.value.func
                name = getattr(func, "attr", getattr(func, "id", ""))
                self.assertNotIn(
                    name, ("build_world", "build_world_v2", "pose",
                            "pose_v2", "render", "reset_scene"),
                    f"top-level call {name} breaks import safety")

    def test_main_guard_present(self):
        src = open(os.path.join(
            ROOT, "blender", "lantern_keeper_v2.py")).read()
        self.assertIn('if __name__ == "__main__":', src)


class TestBloom(unittest.TestCase):
    def test_warm_bright_glows_dark_stays(self):
        import tempfile
        import numpy as np
        from PIL import Image
        post = load_post()
        a = np.zeros((64, 64, 3), dtype=np.uint8)
        a[18:46, 24:40] = (255, 205, 110)     # lantern-sized warm bright
        a[:, :8] = (8, 14, 30)                # night sky dark
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "in.png"), os.path.join(d, "out.png")
            Image.fromarray(a).save(src)
            post.bloom_frame(src, dst)
            out = np.asarray(Image.open(dst)).astype(int)
        # glow spreads beyond the bright block
        self.assertGreater(out[14, 32, 0], 15)
        # dark sky is not lifted into grey
        self.assertLess(out[32, 2].max(), 60)
        # bright core stays bright
        self.assertGreater(out[32, 32, 0], 240)


if __name__ == "__main__":
    unittest.main()
