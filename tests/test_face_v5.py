"""Face v5 near-real invariants: feathered strand brows (not
bars), skin zones + asymmetry, tear line/caruncle/lash strands,
plane-break value, lip texture, hair clumps, ear anatomy, and
the blink/viseme/expression rig unchanged."""
import unittest

import numpy as np

from character.head3d import build_character, build_head_mesh, compose
from presets.detective import PRESETS


def _named(meshes, name):
    return [m for m in meshes if m.name == name]


class TestFaceV5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.wd = PRESETS["detective"]
        cls.meshes = build_character(cls.p, cls.wd, compose("neutral"))
        cls.head = build_head_mesh(cls.p)

    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_brow_feathered_not_bar(self):
        for m in _named(self.meshes, "brow"):
            self.assertEqual(len(m.verts) % 5, 0)     # 5 rows
            rows = m.colors.reshape(-1, 5, 3).mean(axis=2)
            centre = rows[:, 2].mean()
            # edge rows blend toward skin: much lighter than mass
            self.assertGreater(rows[:, 0].mean(), centre + 25)
            self.assertGreater(rows[:, 4].mean(), centre + 18)
            # mass itself is hair-dark but not near-black bar
            self.assertGreater(centre, 28)
            self.assertLess(centre, 95)

    def test_brow_strands_exist_and_vary(self):
        strands = _named(self.meshes, "brow-strands")
        self.assertEqual(len(strands), 2)
        for m in strands:
            self.assertGreaterEqual(len(m.verts), 120)  # >=30 strokes
            self.assertGreater(m.colors.std(), 6)       # value variety
            # strokes rise above the ribbon centreline (hair, not bar)
            brow = _named(self.meshes, "brow")[0]
            self.assertGreater(m.verts[:, 1].max(),
                               brow.verts[:, 1].mean())

    def test_brow_morph_still_moves_strands(self):
        def inner_y(state):
            ms = build_character(self.p, self.wd, state)
            ys = []
            for m in _named(ms, "brow-strands"):
                inner = np.abs(m.verts[:, 0]) < 0.22
                ys.append(m.verts[inner, 1].mean())
            return np.mean(ys)
        self.assertLess(inner_y(compose("angry")),
                        inner_y(compose("neutral")) - 0.02)
        self.assertGreater(inner_y(compose("surprised")),
                           inner_y(compose("neutral")) + 0.02)

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_eye_moisture_parts(self):
        for name in ("tear-line", "caruncle", "lash-strands"):
            self.assertEqual(len(_named(self.meshes, name)), 2, name)
        for m in _named(self.meshes, "tear-line"):
            self.assertGreater(m.specular, 0.6)         # wet gloss
            self.assertGreater(m.colors.mean(), 150)    # bright meniscus
        for m in _named(self.meshes, "caruncle"):
            # pink: red channel clearly above blue
            self.assertGreater(m.colors[:, 0].mean()
                               - m.colors[:, 2].mean(), 50)

    def test_lash_strands_shrink_on_blink(self):
        def span(state):
            ms = build_character(self.p, self.wd, state)
            return np.mean([m.verts[:, 2].max() - m.verts[:, 2].min()
                            for m in _named(ms, "lash-strands")])
        self.assertLess(span(compose("neutral", blink=1.0)),
                        span(compose("neutral")))

    def test_skin_zones_and_plane_value(self):
        v, c = self.head.verts, self.head.colors.mean(axis=1)

        def zone(x0, y0, dx=0.07, dy=0.06):
            m = (np.abs(np.abs(v[:, 0]) - x0) < dx) \
                & (np.abs(v[:, 1] - y0) < dy) & (v[:, 2] > 0.32)
            self.assertTrue(m.any(), (x0, y0))
            return c[m].mean()
        cheek_top = zone(0.47, -0.20)
        cheek_hollow = zone(0.46, -0.50)
        self.assertGreater(cheek_top, cheek_hollow + 4)   # plane break
        # v8: chin raised -0.905 -> -0.85 (thirds), so the
        # jaw-underside shadow plane moved up with it
        jaw_under = zone(0.34, -0.92, dy=0.05)
        jawline = zone(0.40, -0.80, dy=0.05)
        self.assertLess(jaw_under, jawline - 8)           # shadow plane
        self.assertLess(jaw_under, cheek_top - 4)
        forehead = zone(0.0, 0.48, dx=0.12)
        temple = zone(0.58, -0.05, dy=0.12)
        self.assertGreater(forehead, temple)              # T-zone lighter

    def test_skin_and_geometry_asymmetry(self):
        v, c = self.head.verts, self.head.colors
        # mirror pairs by rounded (y, |x|) on the front: left and
        # right cheek colour must differ a little, not a lot
        def cheek(side):
            m = (np.sign(v[:, 0]) == side) \
                & (np.abs(np.abs(v[:, 0]) - 0.40) < 0.08) \
                & (np.abs(v[:, 1] + 0.34) < 0.08) & (v[:, 2] > 0.5)
            return c[m].mean(axis=0)
        diff = np.abs(cheek(-1) - cheek(1)).max()
        self.assertGreater(diff, 0.8)
        self.assertLess(diff, 14)
        # geometry: left cheekbone prouder than right
        def cheek_z(side):
            m = (np.sign(v[:, 0]) == side) \
                & (np.abs(np.abs(v[:, 0]) - 0.48) < 0.07) \
                & (np.abs(v[:, 1] + 0.18) < 0.07)
            return v[m, 2].max()
        self.assertGreater(cheek_z(-1), cheek_z(1))

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_lip_texture_and_moisture(self):
        for name in ("lip-upper", "lip-lower"):
            m = _named(self.meshes, name)[0]
            self.assertGreater(m.colors.std(), 14)      # striations
            self.assertGreaterEqual(m.specular, 0.38)   # moist sheen

    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_hair_clumps(self):
        hair = _named(self.meshes, "hair")[0]
        self.assertGreater(hair.colors.std(), 9)
        # clump relief: radius from head axis varies around the
        # crown ring (not a smooth shell)
        v = hair.verts
        ring = (v[:, 1] > 0.75) & (v[:, 1] < 0.95)
        rad = np.hypot(v[ring, 0], v[ring, 2] + 0.05)
        self.assertGreater(rad.std(), 0.012)

    def test_ear_v5_parts(self):
        for name in ("ear-concha", "ear-antitragus", "ear-crus-upper",
                     "ear-crus-lower", "ear-lobe-crease"):
            self.assertEqual(len(_named(self.meshes, name)), 2, name)
        concha = _named(self.meshes, "ear-concha")[0]
        lobe = _named(self.meshes, "ear-lobe")[0]
        self.assertLess(concha.colors.mean(), lobe.colors.mean() - 25)

    def test_blink_and_viseme_invariants_kept(self):
        shut = build_character(self.p, self.wd,
                               compose("neutral", blink=1.0))
        for lid in _named(shut, "lid-upper"):
            self.assertLess(lid.verts[:, 1].min(), -0.02)

        def lip_span(state):
            ms = build_character(self.p, self.wd, state)
            lips = _named(ms, "lip-upper") + _named(ms, "lip-lower")
            ys = np.concatenate([m.verts[:, 1] for m in lips])
            xs = np.concatenate([m.verts[:, 0] for m in lips])
            return ys.max() - ys.min(), xs.max() - xs.min()
        rest_h, rest_w = lip_span(compose("neutral"))
        o_h, o_w = lip_span(compose("neutral", "O"))
        self.assertGreater(o_h, rest_h + 0.04)
        self.assertLess(o_w, rest_w)
        a_h, _ = lip_span(compose("neutral", "A"))
        self.assertGreater(a_h, rest_h + 0.04)


if __name__ == "__main__":
    unittest.main()
