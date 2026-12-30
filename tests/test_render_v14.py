"""Render v14 (track C): material-aware cinematic rig, contrast
grade, depth fog, contact shadow, closer demo camera.

v5/v8/v13 posters were value-identical (mean lum ~49.4, p10
~27.6): flat ambient + no contrast curve + bright fog washed
the figure into the buildings.  These tests pin the separation
mechanisms, not exact pixels."""
import unittest

import numpy as np
from PIL import Image

from rendering.grade import (character_shadow_meshes, split_tone)
from rendering.mesh_renderer import (_shade_vertices, material_for)
from scene.street3d import apply_fog


def _shade(normal, albedo, material, spec=0.1, shin=20.0):
    return _shade_vertices(np.array([normal], float),
                           np.array([albedo], float),
                           spec, shin, material=material)[0]


def _lum(c):
    return float(np.dot(c, [0.299, 0.587, 0.114]))


class TestMaterialClasses(unittest.TestCase):
    def test_name_classes(self):
        self.assertEqual(material_for("head"), "skin")
        self.assertEqual(material_for("grip-knuckle"), "skin")
        self.assertEqual(material_for("hair-lock"), "hair")
        self.assertEqual(material_for("torso"), "cloth")
        self.assertEqual(material_for("scarf-wrap"), "cloth")
        self.assertEqual(material_for("envelope-prop"), "paper")
        self.assertEqual(material_for("shoe"), "leather")
        self.assertEqual(material_for("eyeball"), "eye")
        self.assertEqual(material_for("building-slab"), "generic")
        self.assertEqual(material_for(""), "generic")


class TestCinematicRig(unittest.TestCase):
    COAT = (38, 56, 80)

    def test_key_shadow_contrast(self):
        # lit coat plane vs shadow-side plane: strong modelling,
        # not the old flat ambient wash
        lit = _shade((0.45, 0.35, 0.82), self.COAT, "cloth")
        shadow = _shade((0.05, -0.85, 0.5), self.COAT, "cloth")
        self.assertGreater(_lum(lit), 1.8 * _lum(shadow))

    def test_rim_separates_silhouette(self):
        # back-left silhouette normal gets a cyan edge well above
        # the shadow-side coat value
        rim = _shade((-0.95, 0.15, 0.05), self.COAT, "cloth")
        shadow = _shade((-0.85, 0.1, 0.35), self.COAT, "cloth")
        self.assertGreater(rim[2], shadow[2] + 25)   # blue channel
        self.assertGreater(_lum(rim), _lum(shadow) + 15)

    def test_hair_rim_stronger_than_cloth(self):
        n = (-0.95, 0.15, 0.05)
        hair = _shade(n, (30, 22, 19), "hair", spec=0.28, shin=22)
        cloth = _shade(n, (30, 22, 19), "cloth")
        self.assertGreater(_lum(hair), _lum(cloth) + 10)

    def test_skin_terminator_warmth(self):
        # plane at the key terminator: red channel lifted
        # relative to a generic surface of the same albedo
        n = (-0.55, 0.2, 0.75)
        skin = _shade(n, (201, 141, 99), "skin", spec=0.22, shin=34)
        gen = _shade(n, (201, 141, 99), "generic")
        self.assertGreater(skin[0] - skin[2], gen[0] - gen[2] + 8)

    def test_paper_not_blown(self):
        # envelope facing camera/key stays warm paper, not the
        # near-white blob that bloomed in v13
        paper = _shade((0.2, 0.25, 0.95), (232, 214, 182),
                       "paper")
        self.assertLess(_lum(paper), 205)
        self.assertGreater(paper[0], paper[2] + 15)  # still warm

    def test_clay_unchanged_shape(self):
        # clay proof path keeps its own wrap/exposure
        c = _shade_vertices(np.array([[0.0, 0.0, 1.0]]),
                            np.array([[10.0, 200.0, 10.0]]),
                            0.1, 20.0, mode="clay")[0]
        self.assertLess(max(c) - min(c), 12)  # neutral grey


class TestGradeContrast(unittest.TestCase):
    def test_s_curve_deepens_shadows(self):
        img = Image.new("RGB", (4, 1))
        img.putdata([(28, 34, 48), (90, 100, 120),
                     (170, 150, 120), (235, 220, 200)])
        out = np.asarray(split_tone(img)).astype(float)
        lum = (out @ [0.299, 0.587, 0.114]).ravel()
        # shadow darker than input, highlight held/lifted:
        # spread wider than the input spread
        self.assertLess(lum[0], 34)
        self.assertGreater(lum[3] - lum[0], 200 - 34)

    def test_blacks_not_lifted(self):
        out = np.asarray(split_tone(
            Image.new("RGB", (2, 2), (4, 5, 8))))
        self.assertLess(int(out.max()), 16)


class TestDepthFog(unittest.TestCase):
    def test_hero_clear_background_sinks(self):
        img = Image.new("RGB", (3, 1), (70, 80, 95))
        # w = 1/dist: hero 12.5, midground 16.5, background 0
        depth = np.array([[1 / 12.5, 1 / 16.5, 0.0]], np.float32)
        out = np.asarray(apply_fog(img, depth)).astype(float)
        lum = out[0] @ [0.299, 0.587, 0.114]
        self.assertGreater(lum[0], 72)          # hero ~untouched
        self.assertLess(lum[1], lum[0] - 6)     # mid sinks back
        self.assertLess(lum[2], lum[1] - 8)     # bg sinks further


class TestContactShadow(unittest.TestCase):
    def test_pair_strong_core(self):
        meshes = character_shadow_meshes(0.0, 0.0, height=4.2)
        self.assertEqual(len(meshes), 2)
        contact = meshes[1]
        self.assertGreater(float(contact.alpha.max()), 0.75)
        self.assertTrue(contact.translucent)


class TestDemoCamera(unittest.TestCase):
    def test_closer_than_v13(self):
        from animation.props_sound_demo_v14 import frame_state
        # v13: walk 1.20, envelope peak 1.68
        self.assertGreater(frame_state(2.5)[3], 1.28)
        self.assertGreater(frame_state(7.5)[3], 1.80)
        self.assertGreater(frame_state(9.3)[3], 1.50)


if __name__ == "__main__":
    unittest.main()
