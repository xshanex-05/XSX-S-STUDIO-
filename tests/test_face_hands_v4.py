"""Face+hands v4 invariants: lash/iris/brow/ear/hair anatomy,
expression+viseme rig still works, hand taper/webbing/grip contact."""
import unittest

import numpy as np

from character.hands import POSES, SEG_TAPER, draw_envelope, draw_hand
from character.head3d import build_character, build_head_mesh, compose
from core.renderer import Canvas
from presets.detective import PRESETS


def _named(meshes, name):
    return [m for m in meshes if m.name == name]


class TestFaceV4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.wd = PRESETS["detective"]
        cls.meshes = build_character(cls.p, cls.wd, compose("neutral"))

    def test_lash_ribbons_both_eyes(self):
        self.assertEqual(len(_named(self.meshes, "lash-upper")), 2)
        self.assertEqual(len(_named(self.meshes, "lash-lower")), 2)
        for m in _named(self.meshes, "lash-upper"):
            self.assertLess(m.colors.mean(), 90)      # dark lash line
            self.assertGreater(m.verts[:, 0].max()
                               - m.verts[:, 0].min(), 0.15)

    def test_iris_striated_not_flat_disc(self):
        irises = _named(self.meshes, "iris")
        self.assertEqual(len(irises), 2)
        for m in irises:
            self.assertGreater(len(m.verts), 200)
            self.assertGreater(m.colors.std(), 8)     # limbal/striae bands
            self.assertEqual(len(_named(self.meshes, "pupil")), 2)

    def test_brow_has_volume(self):
        for m in _named(self.meshes, "brow"):
            self.assertGreater(m.verts[:, 2].max()
                               - m.verts[:, 2].min(), 0.03)
            self.assertGreater(m.verts[:, 1].max()
                               - m.verts[:, 1].min(), 0.035)

    def test_ear_anatomy_parts(self):
        for name in ("ear-helix", "ear-antihelix", "ear-tragus",
                     "ear-lobe"):
            self.assertEqual(len(_named(self.meshes, name)), 2, name)

    def test_hair_parting_and_strand_variation(self):
        hair = _named(self.meshes, "hair")[0]
        self.assertGreater(hair.colors.std(), 6)
        # parting groove: some upper-front verts notably darker
        v, c = hair.verts, hair.colors.mean(axis=1)
        upper = v[:, 1] > 0.75
        self.assertLess(c[upper].min(), 0.55 * np.median(c[upper]))

    def test_skin_variation_and_nostril_value(self):
        head = build_head_mesh(self.p)
        self.assertGreater(head.colors.std(), 10)
        v, c = head.verts, head.colors.mean(axis=1)
        nostril = (np.abs(np.abs(v[:, 0]) - 0.075) < 0.03) \
            & (np.abs(v[:, 1] + 0.47) < 0.04) & (v[:, 2] > 0.55)
        cheek = (np.abs(np.abs(v[:, 0]) - 0.42) < 0.06) \
            & (np.abs(v[:, 1] + 0.34) < 0.06) & (v[:, 2] > 0.5)
        self.assertTrue(nostril.any() and cheek.any())
        self.assertLess(c[nostril].mean(), c[cheek].mean())

    def test_blink_lid_covers_iris(self):
        shut = build_character(self.p, self.wd,
                               compose("neutral", blink=1.0))
        for lid in _named(shut, "lid-upper"):
            # free edge travels below eye centre when shut
            self.assertLess(lid.verts[:, 1].min(), -0.02)

    def test_visemes_and_expressions_still_move_mouth(self):
        def lip_span(state):
            ms = build_character(self.p, self.wd, state)
            lips = _named(ms, "lip-upper") + _named(ms, "lip-lower")
            ys = np.concatenate([m.verts[:, 1] for m in lips])
            xs = np.concatenate([m.verts[:, 0] for m in lips])
            return ys.max() - ys.min(), xs.max() - xs.min()
        rest_h, rest_w = lip_span(compose("neutral"))
        o_h, o_w = lip_span(compose("neutral", "O"))
        self.assertGreater(o_h, rest_h + 0.04)        # O opens
        self.assertLess(o_w, rest_w)                  # and narrows
        a_h, _ = lip_span(compose("neutral", "A"))
        self.assertGreater(a_h, rest_h + 0.04)
        smile = build_character(self.p, self.wd, compose("smile"))
        corner = _named(smile, "lip-upper")[0].verts
        edge = np.abs(corner[:, 0]) > 0.24
        self.assertGreater(corner[edge, 1].max(),
                           self.p.mouth_y + 0.03)     # corners lift


class TestHandsV4(unittest.TestCase):
    def _render(self, pose, view="back", layer="all", envelope=False):
        c = Canvas(360, 360, ss=2, bg=(14, 20, 32, 255))
        if envelope:
            draw_hand(c, (165, 180), 112, rotation=-7, pose=pose,
                      view=view, layer="behind")
            draw_envelope(c, (187, 130), 310, rotation=-6)
            draw_hand(c, (165, 180), 112, rotation=-7, pose=pose,
                      view=view, layer="front")
        else:
            draw_hand(c, (180, 245), 112, rotation=3, pose=pose,
                      view=view, layer=layer)
        return np.asarray(c.finish().convert("RGB"), float)

    def test_finger_taper_monotonic(self):
        self.assertGreater(SEG_TAPER[0], SEG_TAPER[1])
        self.assertGreater(SEG_TAPER[1], SEG_TAPER[2])
        self.assertLess(SEG_TAPER[2], 0.75)

    def test_all_poses_render_skin(self):
        for pose in POSES:
            for view in ("back", "palm"):
                img = self._render(pose, view)
                skin = (img[:, :, 0] > 120) & (img[:, :, 0] > img[:, :, 2] + 25)
                self.assertGreater(skin.mean(), 0.03, (pose, view))

    def test_grip_contact_shadow_darkens_paper(self):
        with_front = self._render("grip_envelope", envelope=True)
        c = Canvas(360, 360, ss=2, bg=(14, 20, 32, 255))
        draw_hand(c, (165, 180), 112, rotation=-7,
                  pose="grip_envelope", view="back", layer="behind")
        draw_envelope(c, (187, 130), 310, rotation=-6)
        no_front = np.asarray(c.finish().convert("RGB"), float)
        # front fingers + their contact shadow cover/darken paper
        self.assertLess(with_front[40:170, 60:220].mean(),
                        no_front[40:170, 60:220].mean() - 3)

    def test_open_hand_wider_than_fist(self):
        def skin_width(pose):
            img = self._render(pose)
            skin = (img[:, :, 0] > 120) & (img[:, :, 0] > img[:, :, 2] + 25)
            cols = np.where(skin.any(axis=0))[0]
            return cols.max() - cols.min()
        self.assertGreater(skin_width("open"), skin_width("fist"))


if __name__ == "__main__":
    unittest.main()
