"""Hands v5 invariants (workstream C): fist wrap + thumb across,
palm loft/mounds/creases, nail beds, knuckle variation,
caterpillar reduction, envelope grip contact kept.  2D + 3D."""
import unittest
from collections import Counter

import numpy as np

from character.body3d import _envelope_grip_meshes, _hand
from character.hands import (_FIST_KNUCKLE, _FIST_MID, _FIST_PROX,
                             draw_envelope, draw_hand)
from core.renderer import Canvas

SKIN = np.array([201, 141, 99.0])
FWD = np.array([0, 0, 1.0])     # fingers +z, dorsal +y, thumb +x


def _names(meshes):
    return Counter(m.name for m in meshes)


class TestHand3DV5(unittest.TestCase):
    def test_palm_loft_shape_and_creases(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.05)
        n = _names(meshes)
        self.assertEqual(n["palm-crease"], 22)       # life/head/heart
        self.assertEqual(n["finger-base-pad"], 4)
        # v7: valleys baked into loft colour/geometry
        self.assertEqual(n["metacarpal-valley"], 0)
        self.assertEqual(n["keratin-bed"], 5)        # 4 + thumb
        self.assertEqual(n["cuticle"], 5)
        self.assertEqual(n["finger-crease"], 8)
        self.assertEqual(n["thumb-base"], 1)
        palm = [m for m in meshes if m.name == "hand-palm"][0]
        self.assertGreater(len(palm.verts), 300)     # loft, not egg
        self.assertGreater(palm.colors.std(), 5)     # crease shading
        v = palm.verts
        proximal = v[v[:, 2] < 0.0]
        mid = v[(v[:, 2] > 0.08) & (v[:, 2] < 0.16)]
        width = lambda a: a[:, 0].max() - a[:, 0].min()
        # narrow wrist flaring to a wide distal palm
        self.assertGreater(width(mid), width(proximal) + 0.05)
        for m in meshes:
            self.assertTrue(np.isfinite(m.verts).all(), m.name)

    def test_fist_wraps_and_thumb_crosses(self):
        fist = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        n = _names(fist)
        self.assertEqual(n["finger-groove"], 3)
        self.assertEqual(n["fingertip-contact"], 4)
        self.assertEqual(n["thumb-contact-shadow"], 1)
        thumb = [m for m in fist if m.name == "thumb"][0]
        # thumb crosses the palm centre onto the folded fingers
        # (palmar front face y < -0.09), not buried in the palm
        self.assertLess(thumb.verts[:, 0].min(), -0.02)
        self.assertLess(thumb.verts[:, 1].min(), -0.10)
        nail = [m for m in fist if m.name == "thumb-nail"][0]
        self.assertLess(nail.verts[:, 1].mean(), -0.08)
        open_h = _hand(np.zeros(3), FWD, 1, SKIN, grip=0.0)
        self.assertEqual(_names(open_h)["finger-groove"], 0)
        self.assertEqual(_names(open_h)["thumb-contact-shadow"], 0)
        reach = lambda ms: max(m.verts[:, 2].max() for m in ms
                               if m.name == "finger")
        # fingertips tuck back toward the palm in a fist
        self.assertLess(reach(fist), reach(open_h) - 0.12)

    def test_knuckle_variation_middle_leads(self):
        meshes = _hand(np.zeros(3), FWD, 1, SKIN, grip=1.0)
        knuckles = [m for m in meshes if m.name == "knuckle"]
        mcp = knuckles[0::3]                          # per finger
        span = [m.verts[:, 0].max() - m.verts[:, 0].min()
                for m in mcp]
        self.assertGreater(span[1], span[0])          # middle > index
        self.assertGreater(span[0], span[3])          # index > pinky

    def test_envelope_grip_nail_beds_and_contact(self):
        meshes = _envelope_grip_meshes(np.zeros(3), SKIN,
                                       tightness=0.85)
        n = _names(meshes)
        self.assertEqual(n["grip-keratin-bed"], 10)
        self.assertEqual(n["cuticle"], 10)
        self.assertEqual(n["grip-contact-shadow"], 20)
        self.assertEqual(n["grip-fingertip-pad"], 10)
        env = [m for m in meshes if m.name == "envelope-prop"][0]
        front_z = env.verts[:, 2].max()
        for pad in [m for m in meshes
                    if m.name == "grip-fingertip-pad"]:
            self.assertLessEqual(pad.verts[:, 2].min(),
                                 front_z + 0.002)


class TestHand2DV5(unittest.TestCase):
    def _render(self, pose, view="back", envelope=False):
        c = Canvas(360, 360, ss=2, bg=(14, 20, 32, 255))
        if envelope:
            draw_hand(c, (165, 180), 112, rotation=-7, pose=pose,
                      view=view, layer="behind")
            draw_envelope(c, (187, 130), 310, rotation=-6)
            draw_hand(c, (165, 180), 112, rotation=-7, pose=pose,
                      view=view, layer="front")
        else:
            draw_hand(c, (180, 255), 112, rotation=3, pose=pose,
                      view=view)
        return np.asarray(c.finish().convert("RGB"), float)

    @staticmethod
    def _skin(img):
        return (img[:, :, 0] > 120) & (img[:, :, 0] > img[:, :, 2] + 25)

    def test_fist_wrap_geometry_constants(self):
        # middle proximal/middle longest, pinky shortest;
        # knuckle mass varied, middle largest
        self.assertEqual(int(np.argmax(_FIST_PROX)), 1)
        self.assertEqual(int(np.argmin(_FIST_PROX)), 3)
        self.assertEqual(int(np.argmax(_FIST_MID)), 1)
        self.assertGreater(_FIST_KNUCKLE[1], _FIST_KNUCKLE[3])

    def test_fist_and_pointing_render_wrap(self):
        for pose in ("fist", "pointing"):
            for view in ("back", "palm"):
                img = self._render(pose, view)
                self.assertGreater(self._skin(img).mean(), 0.03,
                                   (pose, view))
        # fist is compact: narrower than the open hand, and the
        # thumb-across puts skin across the folded-finger band
        def width(pose):
            cols = np.where(self._skin(self._render(pose))
                            .any(axis=0))[0]
            return cols.max() - cols.min()
        self.assertLess(width("fist"), width("open"))
        fist = self._render("fist")
        # folded-finger band + thumb across (origin y 255,
        # scale 112: band v 0.5..0.9 -> rows ~155..200)
        band = self._skin(fist)[155:200, 132:232]
        self.assertGreater(band.mean(), 0.55)

    def test_open_palm_creases_dark_pixels(self):
        img = self._render("open", view="palm")
        palm = img[120:240, 120:240]
        dark = (palm.mean(axis=2) < 105) & self._skin(
            np.pad(img, ((0, 0), (0, 0), (0, 0))))[120:240, 120:240]
        # incised life/head/heart lines leave dark crease pixels
        # inside the palm, not just at the silhouette
        self.assertGreater(dark.sum(), 60)

    def test_grip_envelope_contact_kept(self):
        with_front = self._render("grip_envelope", envelope=True)
        c = Canvas(360, 360, ss=2, bg=(14, 20, 32, 255))
        draw_hand(c, (165, 180), 112, rotation=-7,
                  pose="grip_envelope", view="back", layer="behind")
        draw_envelope(c, (187, 130), 310, rotation=-6)
        no_front = np.asarray(c.finish().convert("RGB"), float)
        self.assertLess(with_front[40:170, 60:220].mean(),
                        no_front[40:170, 60:220].mean() - 3)


if __name__ == "__main__":
    unittest.main()
