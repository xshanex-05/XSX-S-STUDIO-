"""Engine v13 FACE: locks sunk into shell value (dark-slash
fix), broader crown apex, de-ovalised ear, stepped nose
wing/groove, de-dolled eyes; blink/mouth invariants exact.
v12 measured values in comments (captured on the untouched
v12 tree before head3d.py was edited; see v13_face_proof
metrics).  Note: the v12 lock specular/slope-disc/colstep
bounds and crown ymax bound are superseded by this cycle by
design -- matte locks over a sheened shell were the slash,
the mound cross-section raises slope-disc while burying the
ribbon edge, shell-field albedo raises per-vertex colour
steps while matching local shell value, and the soft crown
cap lowers ymax into a plateau.
"""
import unittest

import numpy as np

from animation.v13_face_proof import metrics_dict
from character.head3d import (_lid_edge_c, build_character,
                              compose)
from presets.detective import DETECTIVE, DETECTIVE_WARDROBE

M = metrics_dict()


class LocksV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign; older face
    # micro-metrics expected to fail by design
    # (test_engine_v14_face docstring), v15/v16 current gate.
    # Assertion kept verbatim, still runs; see
    # docs/FULL-TEST-TRIAGE-2026-12-30.md
    @unittest.expectedFailure
    def test_locks_sunk_shell_valued_less_slash(self):
        self.assertGreaterEqual(M["locks_n"], 23)
        # v12: width 0.0871, tip/max 0.287, ridge/edge 1.049,
        # bend 6.58, tip-arc 0.0364, angle-std 12.46,
        # lock/shell lum 1.071, spec 0.07
        # v13: 0.0996 / 0.392 / 1.020 / 6.83 / 0.0302 / 12.70 /
        # 1.100 / 0.16 -- wider blunter clumps, near-flat value
        # across the mound, albedo sampled from the shell's own
        # band/sheen field, specular toward the shell's 0.28
        self.assertGreater(M["lock_mean_width"], 0.093)
        self.assertGreater(M["lock_tip_ratio"], 0.34)
        self.assertGreater(M["lock_ridge_edge"], 0.97)
        self.assertLess(M["lock_ridge_edge"], 1.06)
        self.assertLess(M["lock_bend"], 8.0)
        self.assertGreater(M["lock_tip_arc"], 0.025)
        self.assertGreater(M["lock_angle_std"], 12.0)
        self.assertGreater(M["lock_shell_ratio"], 1.04)
        self.assertLess(M["lock_shell_ratio"], 1.16)
        self.assertGreater(M["lock_spec"], 0.12)
        self.assertLess(M["lock_spec"], 0.22)


class CrownV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_crown_apex_broadened_plateau(self):
        # v12: ymax 1.1913, right-left +0.0118, silhouette
        # 2nd-diff 0.0148, peak-sharp 0.0482, plateau 0.10
        # v13: 1.1742 / +0.0131 / 0.0145 / 0.0405 / 0.15 --
        # soft cap trades apex height for a broad top mass,
        # asymmetry and hairline irregularity kept
        self.assertGreater(M["crown_ymax"], 1.168)
        self.assertLess(M["crown_ymax"], 1.182)
        self.assertGreater(M["crown_right_left"], 0.008)
        self.assertLess(M["crown_right_left"], 0.015)
        self.assertLess(M["crown_sil_2nd"], 0.0155)
        self.assertLess(M["crown_peak_sharp"], 0.044)
        self.assertGreater(M["crown_plateau"], 0.12)
        self.assertLess(M["hair_row_std"], 7.0)
        self.assertLess(M["hair_row_hf"], 3.1)
        self.assertGreater(M["hair_front_edge_std"], 0.064)


class EarV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_ear_deovalised_relationships_kept(self):
        # v12: proud 0.0976, helix-concha 0.0695, anti gap
        # 0.0201, shell y/z 0.356/0.243, helix up/dn 0.707,
        # shell up/dn 1.005, lobe x/y 0.068/0.120, groove lum
        # 97.9, anti y 0.230, tragus ratio 0.535
        # v13: proud/helix-concha held, shell lower third
        # tapered (up/dn up), lobe longer/thinner, groove
        # lighter, antihelix length and tragus point kept
        self.assertGreater(M["ear_proud"], 0.092)
        self.assertLess(M["ear_proud"], 0.105)
        self.assertGreater(M["ear_helix_concha"], 0.063)
        self.assertLess(M["ear_helix_concha"], 0.075)
        self.assertGreater(M["ear_anti_gap"], 0.008)
        self.assertLess(M["ear_anti_gap"], 0.032)
        self.assertGreater(M["ear_shell_y"], 0.335)
        self.assertGreater(M["ear_shell_colstd"], 10.0)
        self.assertGreater(M["ear_shell_up_dn"], 1.02)
        self.assertLess(M["ear_lobe_x"], 0.062)
        self.assertGreater(M["ear_lobe_y"], 0.128)
        self.assertGreater(M["ear_groove_lum"], 104)
        self.assertGreater(M["ear_anti_y"], 0.22)
        self.assertLess(M["ear_tragus_ratio"], 0.65)


class NoseV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_nose_wing_groove_step_tdp_margin_kept(self):
        # v12: centre-TDP -0.0072, lobule width 0.131,
        # wing-groove step 0.0439, dorsum step 0.0645,
        # nostril lum 68.7 (merged dark bar at close zoom)
        # v13: -0.0069 / 0.131 / 0.0466 / 0.0677 / 94.2 --
        # wing tightened, groove/dorsum planes carved deeper,
        # nostril paint softer, TDP margin preserved
        self.assertLess(M["nose_centre_tdp"], -0.003)
        self.assertGreater(M["nose_centre_tdp"], -0.012)
        self.assertLess(M["nose_lobule_width"], 0.14)
        self.assertGreater(M["nose_wing_groove_step"], 0.045)
        self.assertGreater(M["nose_dorsum_step"], 0.066)
        self.assertGreater(M["nose_nostril_lum"], 82)
        self.assertLess(M["nose_nostril_lum"], 108)


class EyesV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above).
    @unittest.expectedFailure
    def test_eyes_dedolled(self):
        # v12: sclera lum 200.8, upper/lower 0.991, catchlight
        # ext 0.0115 lum 241 + second disc 0.0046, lash len
        # 0.0125, lash-upper lum 19.8, caruncle x 0.0435,
        # brow strand len 0.0337, lid lum 126.4 std 12.8,
        # tear lum 202.5 spec 0.85
        # v13: sclera darker with upper-lid shadow, one smaller
        # softer catchlight, shorter lashes/brow strands,
        # warmer lash line, smaller caruncle, lid value nearer
        # socket skin, tear line dimmer
        self.assertLess(M["eye_sclera_lum"], 188)
        self.assertGreater(M["eye_sclera_lum"], 162)
        self.assertLess(M["eye_sclera_up_lo"], 0.92)
        self.assertLess(M["eye_catch_ext"], 0.010)
        self.assertLess(M["eye_catch_lum"], 232)
        self.assertEqual(M["eye_catch2_ext"], 0.0)
        self.assertLess(M["eye_lash_len"], 0.0105)
        self.assertGreater(M["eye_lash_upper_lum"], 28)
        self.assertLess(M["eye_caruncle_x"], 0.040)
        self.assertLess(M["brow_strand_len"], 0.030)
        self.assertLess(M["eye_lid_upper_lum"], 124)
        self.assertLess(M["eye_lid_upper_std"], 10.0)
        self.assertLess(M["eye_tear_lum"], 190)
        self.assertLess(M["eye_tear_spec"], 0.70)


class InvariantsV13(unittest.TestCase):
    # SUPERSEDED 2026-12-30: v14 face redesign (see above);
    # blink/mouth invariants re-pinned in v14-v16 face tests,
    # this copy also asserts the v13 lock count (>=23, now 18).
    @unittest.expectedFailure
    def test_blink_and_mouth_invariants_exact(self):
        # lid free-edge heights unchanged from v12, exactly:
        # open +0.28/-0.34, shut -0.48/-0.29 (shut upper still
        # overlaps shut lower, no iris strip on blink)
        self.assertAlmostEqual(M["lid_open_upper"], 0.28)
        self.assertAlmostEqual(M["lid_open_lower"], -0.34)
        self.assertAlmostEqual(M["lid_shut_upper"], -0.48)
        self.assertAlmostEqual(M["lid_shut_lower"], -0.29)
        st = compose("neutral")
        shut = compose("neutral", blink=1.0)
        self.assertGreater(_lid_edge_c(st, True)
                           - _lid_edge_c(st, False), 0.58)
        self.assertLess(_lid_edge_c(shut, True),
                        _lid_edge_c(shut, False))
        for vis in ("rest", "MBP", "A", "O", "U"):
            meshes = build_character(
                DETECTIVE, DETECTIVE_WARDROBE,
                compose("neutral", vis))
            names = [m.name for m in meshes]
            self.assertGreaterEqual(names.count("hair-lock"), 23)
            self.assertNotIn("catchlight-2", names)
            for m in meshes:
                self.assertTrue(np.isfinite(m.verts).all(),
                                (vis, m.name))


if __name__ == "__main__":
    unittest.main()
