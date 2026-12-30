"""Curve library tests: shapings, eases, bezier/hermite,
spring/elastic, noise envelope, vec/quat slerp, validation.

Run:  python3 -m unittest tests.test_animation_curves -v
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from animation.curves import (EASINGS, IDENTITY_QUAT, Keyframe,
                              ScalarCurve, bezier_point, clamp,
                              cubic_bezier, ease, ease_in_back,
                              ease_in_out_elastic, ease_out_back,
                              ease_out_bounce, ease_out_elastic,
                              fbm_1d, hermite, hermite_interp,
                              interpolate, inverse_lerp, lerp,
                              linear, noise_envelope, quat_multiply,
                              quat_nlerp, quat_normalize,
                              quat_slerp, remap, smooth, smoother,
                              spring_ease, stepped, validate_keys,
                              value_noise_1d, vec_lerp, vec_slerp)


class TestBasics(unittest.TestCase):
    def test_clamp_lerp_remap(self):
        self.assertEqual(clamp(2, 0, 1), 1.0)
        self.assertEqual(lerp(10, 20, 0.25), 12.5)
        self.assertEqual(lerp(10, 20, 2.0), 30.0)   # extrapolates
        self.assertAlmostEqual(inverse_lerp(10, 20, 15), 0.5)
        self.assertAlmostEqual(remap(5, 0, 10, 100, 200), 150.0)
        self.assertAlmostEqual(
            remap(99, 0, 10, 0, 1, clamp_input=True), 1.0)
        with self.assertRaises(ValueError):
            inverse_lerp(1, 1, 1)
        with self.assertRaises(ValueError):
            clamp(0, 2, 1)

    def test_stepped_holds_then_jumps(self):
        self.assertEqual(stepped(0.0), 0.0)
        self.assertEqual(stepped(0.99), 0.0)
        self.assertEqual(stepped(1.0), 1.0)
        vals = [stepped(i / 10, steps=4) for i in range(11)]
        self.assertEqual(vals, [0, 0, 0, .25, .25, .5,
                                .5, .5, .75, .75, 1.0])
        with self.assertRaises(ValueError):
            stepped(0.5, steps=0)
        with self.assertRaises(TypeError):
            stepped(0.5, steps=2.5)

    def test_linear_smooth_smoother(self):
        for fn in (linear, smooth, smoother):
            self.assertEqual(fn(0.0), 0.0)
            self.assertEqual(fn(1.0), 1.0)
            self.assertAlmostEqual(fn(0.5), 0.5)
            self.assertEqual(fn(-3), 0.0)       # input clamped
            self.assertEqual(fn(3), 1.0)
        # smoother is flatter at the ends than smooth
        self.assertLess(smoother(0.1), smooth(0.1))
        self.assertGreater(smoother(0.9), smooth(0.9))
        # monotonic
        for fn in (smooth, smoother):
            vals = [fn(i / 100) for i in range(101)]
            self.assertEqual(vals, sorted(vals))


class TestHermiteBezier(unittest.TestCase):
    def test_hermite_zero_tangents_is_smoothstep(self):
        for i in range(11):
            self.assertAlmostEqual(hermite(i / 10), smooth(i / 10))

    def test_hermite_tangents_shape_attack(self):
        self.assertGreater(hermite(0.25, m0=2.0), hermite(0.25))
        self.assertEqual(hermite(0.0, m0=5, m1=5), 0.0)
        self.assertEqual(hermite(1.0, m0=5, m1=5), 1.0)
        # value form honours duration-scaled tangents
        self.assertAlmostEqual(
            hermite_interp(0, 10, 0, 0, 0.5), 5.0)
        self.assertGreater(hermite_interp(0, 10, 30, 0, 0.25), 2.5)
        with self.assertRaises(ValueError):
            hermite_interp(0, 1, 0, 0, 0.5, duration=0)

    def test_bezier_identity_and_css_ease(self):
        for i in range(11):
            t = i / 10
            self.assertAlmostEqual(
                cubic_bezier(t, 0, 0, 1, 1), t, delta=1e-6)
            self.assertAlmostEqual(
                cubic_bezier(t, 1 / 3, 1 / 3, 2 / 3, 2 / 3), t,
                delta=1e-6)
        # CSS "ease" is fast out of the gate
        self.assertGreater(cubic_bezier(0.25, 0.25, 0.1, 0.25, 1.0),
                           0.4)
        self.assertEqual(cubic_bezier(0, 0.25, 0.1, 0.25, 1), 0.0)
        self.assertEqual(cubic_bezier(1, 0.25, 0.1, 0.25, 1), 1.0)

    def test_bezier_y_overshoot_x_validated(self):
        vals = [cubic_bezier(i / 100, 0.34, 1.56, 0.64, 1.0)
                for i in range(101)]
        self.assertGreater(max(vals), 1.05)     # back-out shape
        with self.assertRaises(ValueError):
            cubic_bezier(0.5, -0.1, 0, 1, 1)
        with self.assertRaises(ValueError):
            cubic_bezier(0.5, 0, 0, 1.2, 1)

    def test_bezier_point_endpoints(self):
        pts = ((0, 0), (0, 1), (1, 1), (1, 0))
        self.assertEqual(bezier_point(0, *pts), (0.0, 0.0))
        self.assertEqual(bezier_point(1, *pts), (1.0, 0.0))
        mid = bezier_point(0.5, *pts)
        self.assertAlmostEqual(mid[0], 0.5)
        self.assertAlmostEqual(mid[1], 0.75)


class TestEases(unittest.TestCase):
    def test_all_named_eases_land_exactly(self):
        for name in EASINGS:
            if name == "spring":
                continue            # physical: approaches 1
            self.assertAlmostEqual(ease(name, 0.0), 0.0,
                                   delta=1e-9, msg=name)
            self.assertAlmostEqual(ease(name, 1.0), 1.0,
                                   delta=1e-9, msg=name)

    def test_in_out_symmetry(self):
        for name in ("ease_in_out_quad", "ease_in_out_cubic",
                     "ease_in_out_sine", "ease_in_out_expo",
                     "ease_in_out_circ", "ease_in_out_back",
                     "ease_in_out_elastic", "smooth", "smoother"):
            self.assertAlmostEqual(ease(name, 0.5), 0.5,
                                   delta=1e-6, msg=name)
            for t in (0.1, 0.3, 0.7, 0.9):
                self.assertAlmostEqual(
                    ease(name, t) + ease(name, 1 - t), 1.0,
                    delta=1e-6, msg=f"{name}@{t}")

    def test_back_anticipation_and_overshoot(self):
        self.assertLess(min(ease_in_back(i / 100)
                            for i in range(101)), -0.05)
        self.assertGreater(max(ease_out_back(i / 100)
                               for i in range(101)), 1.05)
        # bigger overshoot parameter, bigger excursion
        self.assertGreater(
            max(ease_out_back(i / 100, overshoot=3.0)
                for i in range(101)),
            max(ease_out_back(i / 100) for i in range(101)))

    def test_elastic_rings_and_lands(self):
        vals = [ease_out_elastic(i / 200) for i in range(201)]
        self.assertGreater(max(vals), 1.1)
        self.assertLess(min(vals[100:]), 1.0)   # rings below too
        self.assertEqual(ease_out_elastic(1.0), 1.0)
        self.assertAlmostEqual(ease_in_out_elastic(0.5), 0.5)
        with self.assertRaises(ValueError):
            ease_out_elastic(0.5, amplitude=0.5)
        with self.assertRaises(ValueError):
            ease_out_elastic(0.5, period=0)

    def test_bounce(self):
        self.assertEqual(ease_out_bounce(0), 0.0)
        self.assertEqual(ease_out_bounce(1), 1.0)
        vals = [ease_out_bounce(i / 200) for i in range(201)]
        self.assertLessEqual(max(vals), 1.0 + 1e-9)
        # it actually bounces: local dip after first contact
        self.assertLess(min(vals[60:110]), 0.85)

    def test_spring_under_critical_over(self):
        under = [spring_ease(i / 200, stiffness=120, damping=6)
                 for i in range(201)]
        self.assertGreater(max(under), 1.05)        # overshoots
        self.assertAlmostEqual(under[-1], 1.0, delta=0.05)
        self.assertEqual(spring_ease(0), 0.0)
        crit_damping = 2 * math.sqrt(120)
        crit = [spring_ease(i / 200, stiffness=120,
                            damping=crit_damping)
                for i in range(201)]
        self.assertLessEqual(max(crit), 1.0 + 1e-9)  # no overshoot
        over = [spring_ease(i / 200, stiffness=120, damping=60)
                for i in range(201)]
        self.assertLessEqual(max(over), 1.0 + 1e-9)
        self.assertLess(over[-1], crit[-1])          # slower tail
        # stiffer / longer settles closer
        self.assertAlmostEqual(
            spring_ease(1.0, stiffness=400, damping=14,
                        duration=2.0), 1.0, delta=0.01)
        with self.assertRaises(ValueError):
            spring_ease(0.5, stiffness=0)
        with self.assertRaises(ValueError):
            spring_ease(0.5, damping=-1)

    def test_ease_dispatch_and_params(self):
        self.assertAlmostEqual(ease("ease-in-out", 0.5), 0.5)
        self.assertAlmostEqual(ease("Smooth", 0.5), 0.5)
        self.assertEqual(ease("stepped", 0.6, steps=4), 0.5)
        self.assertAlmostEqual(
            ease("bezier", 0.5, x1=0.42, y1=0, x2=0.58, y2=1),
            0.5, delta=1e-6)
        with self.assertRaises(ValueError):
            ease("nope", 0.5)
        with self.assertRaises(ValueError):
            ease("bezier", 0.5, x1=0.1)
        with self.assertRaises(ValueError):
            ease("linear", 0.5, bogus=1)


class TestNoise(unittest.TestCase):
    def test_value_noise_deterministic_bounded(self):
        a = [value_noise_1d(i / 7, seed="shot") for i in range(50)]
        b = [value_noise_1d(i / 7, seed="shot") for i in range(50)]
        self.assertEqual(a, b)
        self.assertTrue(all(-1 <= v <= 1 for v in a))
        c = [value_noise_1d(i / 7, seed="other") for i in range(50)]
        self.assertNotEqual(a, c)
        # continuous: no jumps between close samples
        vals = [value_noise_1d(i / 500, seed=1) for i in range(500)]
        steps = [abs(vals[i + 1] - vals[i]) for i in range(499)]
        self.assertLess(max(steps), 0.05)

    def test_fbm_and_envelope(self):
        self.assertTrue(all(-1 <= fbm_1d(i / 9, seed=2) <= 1
                            for i in range(90)))
        # envelope pins both ends to zero: layerable, no pop
        self.assertEqual(noise_envelope(0.0, seed=3), 0.0)
        self.assertEqual(noise_envelope(1.0, seed=3), 0.0)
        mid = [abs(noise_envelope(i / 100, seed=3))
               for i in range(30, 71)]
        self.assertGreater(max(mid), 0.05)      # alive in middle
        self.assertTrue(all(
            abs(noise_envelope(i / 100, seed=3, amplitude=2)) <= 2
            for i in range(101)))
        with self.assertRaises(ValueError):
            noise_envelope(0.5, attack=0.7, release=0.7)
        with self.assertRaises(ValueError):
            fbm_1d(0.5, octaves=0)


class TestVecQuat(unittest.TestCase):
    def test_vec_lerp_and_validation(self):
        self.assertEqual(vec_lerp((0, 0), (2, 4), 0.5), (1.0, 2.0))
        with self.assertRaises(ValueError):
            vec_lerp((0, 0), (1, 2, 3), 0.5)
        with self.assertRaises(ValueError):
            vec_lerp((0, float("nan")), (1, 2), 0.5)

    def test_vec_slerp_constant_angle(self):
        a, b = (1.0, 0.0), (0.0, 1.0)
        mid = vec_slerp(a, b, 0.5)
        self.assertAlmostEqual(math.hypot(*mid), 1.0)   # no shrink
        self.assertAlmostEqual(mid[0], mid[1])
        self.assertEqual(vec_slerp(a, b, 0), a)
        self.assertEqual(vec_slerp(a, b, 1), b)
        # magnitude lerps while direction rotates
        big = vec_slerp((2, 0), (0, 4), 0.5)
        self.assertAlmostEqual(math.hypot(*big), 3.0, delta=1e-9)
        # antiparallel falls back without NaN
        anti = vec_slerp((1, 0), (-1, 0), 0.5)
        self.assertTrue(all(math.isfinite(v) for v in anti))

    def test_quat_slerp(self):
        z90 = (math.cos(math.pi / 4), 0, 0, math.sin(math.pi / 4))
        mid = quat_slerp(IDENTITY_QUAT, z90, 0.5)
        self.assertAlmostEqual(
            math.sqrt(sum(v * v for v in mid)), 1.0)
        # halfway to 90deg about z is 45deg: w=cos(22.5deg)
        self.assertAlmostEqual(mid[0], math.cos(math.pi / 8))
        self.assertAlmostEqual(mid[3], math.sin(math.pi / 8))
        self.assertEqual(quat_slerp(IDENTITY_QUAT, z90, 0),
                         IDENTITY_QUAT)
        end = quat_slerp(IDENTITY_QUAT, z90, 1)
        for got, want in zip(end, z90):
            self.assertAlmostEqual(got, want)

    def test_quat_shortest_arc_and_sign(self):
        z90 = (math.cos(math.pi / 4), 0, 0, math.sin(math.pi / 4))
        neg = tuple(-v for v in z90)       # same rotation
        a = quat_slerp(IDENTITY_QUAT, z90, 0.5)
        b = quat_slerp(IDENTITY_QUAT, neg, 0.5)
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y)
        # unnormalised input is normalised, zero rejected
        self.assertEqual(quat_normalize((2, 0, 0, 0)),
                         IDENTITY_QUAT)
        with self.assertRaises(ValueError):
            quat_normalize((0, 0, 0, 0))
        with self.assertRaises(ValueError):
            quat_slerp((1, 0, 0), IDENTITY_QUAT, 0.5)

    def test_quat_multiply_and_nlerp(self):
        z90 = (math.cos(math.pi / 4), 0, 0, math.sin(math.pi / 4))
        z180 = quat_multiply(z90, z90)
        self.assertAlmostEqual(z180[0], 0.0, delta=1e-9)
        self.assertAlmostEqual(z180[3], 1.0)
        mid = quat_nlerp(IDENTITY_QUAT, z90, 0.5)
        self.assertAlmostEqual(
            math.sqrt(sum(v * v for v in mid)), 1.0)


class TestInterpolateAndCurve(unittest.TestCase):
    def test_interpolate_modes(self):
        self.assertEqual(interpolate(0, 10, 0.5, "linear"), 5.0)
        self.assertEqual(interpolate(0, 10, 0.99, "stepped"), 0.0)
        self.assertEqual(interpolate((0, 0), (2, 2), 0.5, "smooth"),
                         (1.0, 1.0))
        z90 = (math.cos(math.pi / 4), 0, 0, math.sin(math.pi / 4))
        mid = interpolate(IDENTITY_QUAT, z90, 0.5, "quat")
        self.assertAlmostEqual(mid[0], math.cos(math.pi / 8))
        direction = interpolate((1, 0), (0, 1), 0.5, "vec_slerp")
        self.assertAlmostEqual(math.hypot(*direction), 1.0)
        with self.assertRaises(TypeError):
            interpolate(0, (1, 2), 0.5)
        with self.assertRaises(TypeError):
            interpolate(0, 1, 0.5, "vec_slerp")

    def test_scalar_curve_sampling(self):
        curve = ScalarCurve([(0.0, 0.0, "linear"),
                             (1.0, 10.0, "smooth"),
                             (2.0, 10.0)])
        self.assertEqual(curve.sample(-5), 0.0)     # held flat
        self.assertEqual(curve.sample(99), 10.0)
        self.assertAlmostEqual(curve.sample(0.5), 5.0)
        self.assertAlmostEqual(curve.sample(1.5), 10.0)
        self.assertEqual(curve.duration, 2.0)
        stepped_curve = ScalarCurve([(0, 1, "stepped"), (1, 2)])
        self.assertEqual(stepped_curve.sample(0.999), 1.0)
        self.assertEqual(stepped_curve.sample(1.0), 2.0)

    def test_scalar_curve_hermite_and_bezier_keys(self):
        curve = ScalarCurve([
            Keyframe(0.0, 0.0, "hermite", tangent=20.0),
            Keyframe(1.0, 10.0, "hermite", tangent=0.0)])
        self.assertGreater(curve.sample(0.25), 2.5)
        bez = ScalarCurve([
            Keyframe(0.0, 0.0, "bezier",
                     controls=(0.42, 0.0, 0.58, 1.0)),
            Keyframe(1.0, 10.0)])
        self.assertAlmostEqual(bez.sample(0.5), 5.0, delta=1e-6)

    def test_validation_rejects_garbage(self):
        for bad in (float("nan"), float("inf"), True, "1", None):
            with self.assertRaises((TypeError, ValueError)):
                lerp(bad, 1, 0.5)
        with self.assertRaises(ValueError):
            validate_keys([])
        with self.assertRaises(ValueError):
            validate_keys([(1.0, 0.0), (1.0, 1.0)])   # duplicate t
        with self.assertRaises(ValueError):
            validate_keys([(2.0, 0.0), (1.0, 1.0)])   # decreasing
        with self.assertRaises(ValueError):
            validate_keys([(0.0, 0.0, "nope"), (1.0, 1.0)])
        with self.assertRaises(ValueError):
            Keyframe(0.0, 0.0, "bezier",
                     controls=(2.0, 0.0, 0.5, 1.0))
        with self.assertRaises(ValueError):
            ScalarCurve([(0.0, float("nan"))])


if __name__ == "__main__":
    unittest.main()
