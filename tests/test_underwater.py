"""Analytic checks for the underwater window, in block and screen units."""
from math import atan2, cos, hypot, isfinite, radians, sin, sqrt
from pathlib import Path
import unittest

code = (Path(__file__).resolve().parents[1] / "pack" / "underwater.wgsl").read_text(encoding="utf-8")
projection = code.split("fn sl_window_uv(")[1].split("fn sl_exit_fog(")[0]
exit_color = code.split("fn sl_exit_color(")[1].split("fn sl_inner_face(")[0]


def smooth(a, b, x):
    v = min(1.0, max(0.0, (x - a) / (b - a)))
    return v * v * (3 - 2 * v)


def bent(theta, half_angle=62, strength=1, distance=1):
    """World-space outgoing angle for a flat face, before the screen limit."""
    mu = cos(radians(theta))
    limit = cos(radians(half_angle))
    center = 1 / sqrt(1 - limit * limit)
    magnify = 1.6 + (center - 1.6) * smooth(limit, 1, mu)
    spread = (magnify - 1) * .15 * strength / (1 + distance * .078)
    pull = mu * spread / (1 + spread)
    return atan2(sin(radians(theta)), mu - pull)


class Underwater(unittest.TestCase):
    def test_direction_only(self):
        self.assertIn("dot(dir, outward)", projection)
        self.assertNotIn("frame.view_inverse", projection)
        self.assertIn("mix(1.60, center, smoothstep(limit, 1.0, mu))", projection)
        self.assertIn("(magnify - 1.0) * 0.15 * water_bend / (1.0 + dist * 0.078)", projection)
        self.assertIn("mu * spread / (1.0 + spread)", projection)
        self.assertIn("dir - outward * pull - tilt", projection)
        self.assertIn("mix(through, reflected, weight)", code)
        self.assertNotIn("dive_reflection", exit_color)

    def test_continuous_displacement(self):
        # No unwarped central cone, hard angular cutoff, reversal or singularity.
        for aperture in (45, 62, 72):
            for strength in (0, .05, 1, 2):
                previous = bent(0, aperture, strength)
                self.assertEqual(previous, 0.)
                for i in range(1, 900):
                    theta = i / 10
                    angle = bent(theta, aperture, strength)
                    self.assertGreater(angle, previous)
                    self.assertLess(angle - previous, radians(.3))
                    if strength == 0:
                        self.assertAlmostEqual(angle, radians(theta))
                    else:
                        self.assertGreater(angle, radians(theta))
                    previous = angle

    def test_ripple_limit(self):
        self.assertIn("slope * (0.33 * water_bend)", projection)
        self.assertIn("0.012 * 0.012", projection)
        for s in (0, .001, .03, .1, 1, 10):
            v = s * .33
            tilt = v / sqrt(1 + v * v / .012**2)
            self.assertTrue(0 <= tilt < .012)
            self.assertEqual(tilt > 0, s > 0)

    def test_maximum_screen_travel(self):
        self.assertIn("0.45 * room", projection)
        for room in (1/8192, .01, .25, .5, 1):
            previous = -1.
            for delta in (0, 1e-8, .1, 1, 5, 1e4):
                travel = delta / hypot(1., delta / (.45 * room))
                self.assertTrue(isfinite(travel))
                self.assertGreater(travel, previous)
                self.assertLessEqual(travel, .45 * room + 1e-12)
                previous = travel

    def test_perspective_at_contact(self):
        # Project a cross-section into a camera pitched above the horizon.
        # The screen position of the waterline should match the estimate
        # from the destination depth, even for a finite reversed-Z far plane.
        self.assertIn("let gap = dot(hit - p, n);", exit_color)
        self.assertIn("let k = hit - n * dot(hit, n);", exit_color)
        self.assertIn("1.0 - (clip.z - z * clip.w) * abs(frame.projection_inverse[2].w)", exit_color)
        self.assertIn("let reach = dot(p, n) * dot(hit - p, k);", exit_color)
        self.assertIn("let margin = gap * q * dot(k, k);", exit_color)
        self.assertIn("1.0 + margin / max(reach - margin, 1e-9)", exit_color)
        for near, far in ((.05, float("inf")), (.1, 128.)):
            a = near / (1 - near / far)
            b = -a / far
            for pitch in (15, 45, 80, 90):
                c, s = cos(radians(pitch)), sin(radians(pitch))

                def project(x, y):
                    w = c * x + s * y
                    return (s * x - c * y) / w, w

                for radius, height in ((.5, .5), (1.25, 1.), (4., 2.)):
                    edge, _ = project(radius, height)
                    for fraction in (.05, .5, .9, 1.):
                        p = radius * fraction
                        uv, w = project(p, height)
                        for gap in (-.9 * height, -.1 * height, -.001, 0., .001, 1/9, .9 * height):
                            target, depth = project(radius, height + gap)
                            z = a / depth + b
                            q = 1 - (a + b * w - z * w) / a
                            self.assertAlmostEqual(q, w / depth)
                            reach = height * (radius - p) * radius
                            margin = gap * q * radius**2
                            t = 1 + margin / max(reach - margin, 1e-9)
                            self.assertTrue(isfinite(t))
                            if gap < 0:
                                self.assertTrue(0 <= t < 1)
                            elif gap == 0:
                                self.assertEqual(t, 1.)
                            else:
                                self.assertGreater(t, 1.)
                            if reach - margin > 1e-9 or gap == 0:
                                self.assertAlmostEqual(uv + t * (target - uv), edge)
                            else:
                                # A parallel or receding ray has no forward
                                # intersection. Keep the destination.
                                self.assertLessEqual(target, uv + 1e-12)
                                self.assertEqual(smooth(0, 2, t), 1.)

    def test_single_wall_no_fold(self):
        # Vary distance from a fixed wall in units of full displacement.
        # The chosen pixel may approach the wall but never pass it or
        # double back as the centre pixel moves away from the wall.
        self.assertIn("let u = clamp(s * 0.5, 0.0, 1.0);", exit_color)
        self.assertIn("let scale = u * u * (3.0 - 2.0 * u);", exit_color)
        self.assertIn("mix(input.screen, sl_center(px, size), scale)", exit_color)
        self.assertEqual(smooth(0, 2, 1.), .5)
        old = 0.
        for i in range(3001):
            distance = i / 1000
            travel = smooth(0, 2, distance)
            left = distance - travel
            self.assertGreaterEqual(left, 0)
            if i:
                # The maximum slope of smoothstep over [0, 2] is 3/4.
                # This also bounds the step across the signed gap at 1.
                self.assertGreaterEqual(left - old, .00025 - 1e-12)
                self.assertLessEqual(left - old, .001 + 1e-12)
            self.assertLessEqual(travel, 1.)
            if distance >= 2:
                self.assertEqual(travel, 1.)
            old = left
