"""Body sculpt v3 invariants: outward winding, continuous
joint tubes, matte loose trousers, S-curve scarf, hat
proportion, torso front profile, coat detail kit."""
import unittest

import numpy as np

from character.body3d import BodyPose, _tube, assemble_character, \
    build_body
from character.head3d import compose
from presets.detective import PRESETS
from rendering.mesh_renderer import vertex_normals


def _outward_frac(mesh):
    vn = vertex_normals(mesh.verts, mesh.faces)
    radial = mesh.verts - mesh.verts.mean(0)
    rl = np.linalg.norm(radial, axis=1)
    ok = rl > 1e-6
    dot = (vn[ok] * radial[ok]).sum(1) / rl[ok]
    return float((dot > 0).mean())


def _named(meshes, name):
    return [m for m in meshes if m.name == name]


class TestWinding(unittest.TestCase):
    def test_tube_outward_both_directions(self):
        for pts in ([(0, 0, 0), (0, 1, 0)], [(0, 1, 0), (0, 0, 0)]):
            m = _tube(pts, 0.2, (200, 200, 200))
            self.assertGreater(_outward_frac(m), 0.85)

    def test_torso_and_deltoid_outward(self):
        p, wd = PRESETS["detective"]
        ms = build_body(p, wd, BodyPose())
        self.assertGreater(_outward_frac(_named(ms, "torso")[0]), 0.95)
        self.assertGreater(_outward_frac(_named(ms, "deltoid")[0]), 0.95)


class TestContinuousJoints(unittest.TestCase):
    def test_leg_single_tube_no_joint_meshes(self):
        p, wd = PRESETS["detective"]
        ms = build_body(p, wd, BodyPose(walk_phase=1.0, walk_amp=1.0))
        self.assertEqual(len(_named(ms, "thigh")), 2)
        for gone in ("shin", "knee-blend", "knee", "elbow"):
            self.assertEqual(_named(ms, gone), [], gone)
        # coat sleeve is one tube too: no separate forearm
        self.assertEqual(len(_named(ms, "upper-arm")), 2)
        self.assertEqual(_named(ms, "forearm"), [])

    def test_alt_girl_keeps_skin_forearm(self):
        p, wd = PRESETS["alt-girl"]
        ms = build_body(p, wd, BodyPose())
        self.assertEqual(len(_named(ms, "forearm")), 2)
        self.assertEqual(len(_named(ms, "sleeve-hem")), 2)
        self.assertEqual(len(_named(ms, "shirt-button")), 5)


class TestTrousers(unittest.TestCase):
    def test_matte_and_loose_cuff(self):
        p, wd = PRESETS["detective"]
        ms = build_body(p, wd, BodyPose())
        for leg in _named(ms, "thigh"):
            self.assertLessEqual(leg.specular, 0.03)
            low = leg.verts[leg.verts[:, 1] < 0.45]
            # loose straight leg: cuff span stays wide (v2 shin
            # tapered to a 0.18-wide ankle tube)
            self.assertGreater(low[:, 0].max() - low[:, 0].min(), 0.30)
        self.assertEqual(len(_named(ms, "trouser-cuff")), 2)
        self.assertEqual(len(_named(ms, "trouser-side-seam")), 2)


class TestScarf(unittest.TestCase):
    def test_s_curve_taper_and_fringe(self):
        p, wd = PRESETS["detective"]
        ms = build_body(p, wd, BodyPose())
        tail = _named(ms, "scarf-tail-cloth")[0]
        self.assertLessEqual(tail.specular, 0.04)
        grid = tail.verts.reshape(11, 5, 3)
        cx = grid.mean(1)[:, 0]
        self.assertGreater(cx.max() - cx.min(), 0.18)   # diagonal drape
        widths = np.linalg.norm(grid[:, -1] - grid[:, 0], axis=1)
        self.assertGreater(widths[0], widths[-1] * 1.3)  # taper
        fringe = _named(ms, "scarf-fringe")
        self.assertGreaterEqual(len(fringe), 9)
        lengths = [float(np.linalg.norm(f.verts.max(0)
                                         - f.verts.min(0)))
                   for f in fringe]
        self.assertGreater(max(lengths) - min(lengths), 0.03)
        self.assertEqual(len(_named(ms, "scarf-wrap")), 3)
        self.assertEqual(len(_named(ms, "scarf-tail-short")), 1)


class TestTorsoAndCoat(unittest.TestCase):
    def test_front_profile_chest_abdomen_waist(self):
        p, wd = PRESETS["detective"]
        torso = _named(build_body(p, wd, BodyPose()), "torso")[0]
        v = torso.verts

        def front(y0, y1):
            band = v[(v[:, 1] >= y0) & (v[:, 1] <= y1)]
            return band[:, 2].max()
        self.assertGreater(front(4.15, 4.45), front(3.42, 3.62))
        self.assertGreater(front(3.42, 3.62), front(3.70, 3.90))
        # torso top stays behind the chin (y4.85, z0.18)
        self.assertLess(front(4.90, 5.30), 0.26)

    def test_coat_detail_kit(self):
        p, wd = PRESETS["detective"]
        ms = build_body(p, wd, BodyPose())
        for name, count in (("lapel", 2), ("coat-collar", 1),
                            ("coat-button", 3), ("chest-pocket", 1),
                            ("pocket-square", 1), ("pocket-flap", 2),
                            ("coat-front-piping", 2),
                            ("coat-back-seam", 1),
                            ("coat-half-belt", 1),
                            ("coat-back-vent", 1)):
            self.assertEqual(len(_named(ms, name)), count, name)
        self.assertGreaterEqual(len(_named(ms, "coat-fold-line")), 4)
        torso = _named(ms, "torso")[0]
        self.assertLessEqual(torso.specular, 0.05)


class TestHat(unittest.TestCase):
    def test_brim_wide_crown_raised_matte(self):
        p, wd = PRESETS["detective"]
        ms = assemble_character(p, wd, compose("neutral"), BodyPose())
        brim = _named(ms, "hat-brim")[0]
        crown = _named(ms, "hat-crown")[0]
        self.assertGreater(brim.verts[:, 0].max()
                           - brim.verts[:, 0].min(), 0.95)
        self.assertGreater(crown.verts[:, 1].max()
                           - np.median(brim.verts[:, 1]), 0.24)
        self.assertLessEqual(brim.specular, 0.08)
        self.assertLessEqual(crown.specular, 0.08)


if __name__ == "__main__":
    unittest.main()
