"""Analytic checks of the underwater projection and shore mask, in block units."""
from math import cos, radians, hypot, sqrt, isfinite
from pathlib import Path
import unittest

code = (Path(__file__).resolve().parents[1] / "pack" / "underwater.wgsl").read_text(encoding="utf-8")
window = code.split("fn sl_window_shape(")[1].split("fn sl_underside(")[0]


def smooth(a, b, x):
    assert b > a
    v = min(1.0, max(0.0, (x - a) / (b - a)))
    return v * v * (3 - 2 * v)


def reach(up, camera_up):
    raised = smooth(0.57, 0.96, abs(camera_up))
    return 1 - smooth(0.49, 0.72, up + 0.26 * raised)


def fold(h, amount):
    return 1 - smooth(0.0, 0.08 * amount, h) if amount > 0 else 0.0


class Underwater(unittest.TestCase):
    def test_shader_parameters(self):
        for value in ["smoothstep(0.57, 0.96, abs(frame.view_inverse[2].y))",
                      "smoothstep(0.49, 0.72, dir.y + 0.26 * raised)",
                      "smoothstep(0.0, 0.08 * reach, height)",
                      "shape.reach / (1.0 + dist * 0.078)"]:
            self.assertIn(value, window)

    def test_overhead_opening(self):
        # The farthest corner has the smallest up component in each well.
        for x, z, depth, tilt in [(0.5, 0.5, 1.02, 0), (0.5, 0.5, 0.5, 14),
                                  (0.66, 0.66, 0.8, 12), (0.5, 0.5, 1.85, 11)]:
            far = hypot(max(x, 1-x), max(z, 1-z))
            self.assertEqual(reach(depth / hypot(depth, far), cos(radians(tilt))), 0)
        self.assertEqual(reach(0.48, 0.25), 1.0)

    def test_continuous_displacement(self):
        for pitch in range(0, 91, 3):
            factors = [reach(i / 1000, cos(radians(pitch))) for i in range(1001)]
            for a, b in zip(factors, factors[1:]):
                self.assertTrue(0 <= b <= a <= 1.0)
                self.assertLessEqual(a - b, 0.001 * 1.5 / (0.72 - 0.49) + 1e-9)

    def test_bank(self):
        # The lip extends 1/9 block above a still pool. It must not become
        # a reflected pixel just because it is close to the surface.
        for amount in (0.0, 1e-9, 0.02, 0.42, 0.99, 1.0):
            self.assertEqual(fold(1/9, amount), 0.0)
            self.assertEqual(fold(-1.0, amount), float(amount > 0))
            self.assertEqual(fold(0.0, amount), float(amount > 0))
            self.assertAlmostEqual(fold(0.04 * amount, amount), 0.5 if amount else 0.0)

    def test_maximum_screen_travel(self):
        # r / (1 + c*r*r) peaks at r = 1/sqrt(c).
        for c in (1.85, 0.28, 0.28 + 1.80):
            for r in (0, 1e-8, 0.1, 1, 1/sqrt(c), 5, 1e6):
                distance = r / (1 + c * r * r)
                self.assertTrue(isfinite(distance) and 0 <= distance < 1.0)
                self.assertLessEqual(distance, 0.5 / sqrt(c) + 1e-9)

    def test_waterline_contributions(self):
        # Check all reflection settings, including the limiting behaviour
        # near full reflection where the earlier double mix jumped.
        self.assertIn("((1.0 - folded) * (1.0 - weight))", window)
        self.assertIn("(folded * (1.0 - dive_reflection))", window)
        self.assertIn("mix(weight, dive_reflection, folded)", window)
        for strength in [n / 10 for n in range(11)] + [1 - 1e-8]:
            for f in (0, 0.09, 0.5, 0.95, 1):
                for angle_weight in (0.0204, 0.1, 0.58, 1):
                    w = angle_weight * strength
                    bent = (1 - f) * (1 - w)
                    original = f * (1 - strength)
                    reflected = (1 - f) * w + f * strength
                    self.assertAlmostEqual(bent + original + reflected, 1.)
                    self.assertGreaterEqual(min(bent, original, reflected), 0.)
                    self.assertLessEqual(original, 1 - strength)
                    if strength in (0, 1) or f in (0, 1):
                        # For full reflection the old code skipped the original tap.
                        prev = 0 if strength == 1 else f * (1 - reflected)
                        self.assertAlmostEqual(original, prev)
                    else:
                        excess = f * (1 - reflected) - original
                        self.assertAlmostEqual(excess, strength * (1 - angle_weight) * f * (1 - f))
