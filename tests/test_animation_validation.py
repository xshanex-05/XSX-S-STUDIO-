import unittest
from animation.validation import (frame_jumps, foot_slide,
                                  ground_penetration, loop_continuity,
                                  held_frame_consistency, brightness_pops,
                                  validate_motion)


class TestValidation(unittest.TestCase):
    def test_jumps(self):
        self.assertEqual(frame_jumps([(0, 0), (0.1, 0), (2, 0)], 0.5),
                         [(2, 1.9)])

    def test_foot_slide(self):
        bad = foot_slide([(0, 0), (0.05, 0), (0.05, 0)], [1, 1, 1])
        self.assertEqual(len(bad), 1)

    def test_penetration(self):
        self.assertEqual(ground_penetration([0.1, -0.05]), [(1, -0.05)])

    def test_loop(self):
        self.assertTrue(loop_continuity((1, 2), (1, 2)))
        self.assertFalse(loop_continuity((1, 2), (1, 3)))

    def test_held(self):
        self.assertEqual(held_frame_consistency(["a", "a", "b", "b"]), [])
        self.assertEqual(held_frame_consistency(["a", "b", "c", "c"]), [0])

    def test_brightness(self):
        self.assertEqual(len(brightness_pops([0.5, 0.55, 0.95])), 1)

    def test_validate(self):
        self.assertTrue(validate_motion([(0, 0), (0.1, 0)])["ok"])


if __name__ == "__main__":
    unittest.main()
