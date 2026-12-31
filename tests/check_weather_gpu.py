"""Probe the packed weather entry point with linear, straight-alpha streaks."""
import unittest

import build
import numpy as np
from wgpu.utils.compute import compute_with_buffers

from check_pipeline_gpu import PRE, unpack


PROBE = """
struct Streak {
    color: vec4f, light: vec2f, sun: f32, snow: f32,
    position: vec3f, count: f32, lamp_a: vec4f, lamp_b: vec4f,
}
@group(0) @binding(0) var<storage, read> streaks: array<Streak>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let s = streaks[id.x];
    frame.sun_direction.y = s.sun;
    frame.rain = 1.;
    frame.precipitation = 1u;
    frame.dynamic_light_count = u32(s.count);
    frame.dynamic_lights[0] = s.lamp_a;
    frame.dynamic_lights[1] = s.lamp_b;
    results[id.x] = weather(WeatherInput(s.color, s.light, s.position, s.snow > 0.));
}
"""


class WeatherStreaks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, stages = unpack(next(iter(build.build().values())))
        cls.shader = PRE + stages["weather"] + PROBE

    def draw(self, cases, positions=(1., 2., -3.), lights=()):
        rows = np.zeros((len(cases), 20), dtype=np.float32)
        rows[:, :8] = cases
        rows[:, 8:11] = positions
        rows[:, 11] = len(lights)
        for i, lamp in enumerate(lights):
            rows[:, 12+4*i:16+4*i] = lamp
        out = compute_with_buffers({0: rows}, {1: (len(rows), 4, "f")}, self.shader, n=len(rows))[1]
        pixels = np.asarray(out)
        self.assertTrue(np.isfinite(pixels).all() and (pixels >= 0).all())
        return pixels

    def test_snow_keeps_hue_and_alpha(self):
        # The streak type can differ from the biome at the camera.
        # Native weather receives unlit colour, including at night.
        cases = np.array([[.71, .82, .96, .61, 0, 1, 1, 1],
                          [.71, .82, .96, .15, 0, 1, -1, 1]], dtype=np.float32)
        day, night = self.draw(cases)
        np.testing.assert_allclose(day, cases[0, :4], atol=1e-6)
        self.assertEqual(night[3], cases[1, 3])
        self.assertTrue((night[:3] < day[:3]).all())
        np.testing.assert_allclose(night[:3] / day[:3], night[0] / day[0], atol=1e-6)

    def test_rain_color_and_alpha(self):
        rgb = (.015, .032, .32)
        alpha = np.array([0., .1, .5, 1.])
        rain = self.draw([(*rgb, a, 0, 1, 1, 0) for a in alpha])
        self.assertEqual(rain[0, 3], 0.)
        self.assertTrue((np.diff(rain[:, 3]) > 0).all() and (rain[1:, 3] < alpha[1:]).all())
        np.testing.assert_allclose(np.diff(rain[1:, :3], axis=0), 0., atol=1e-6)
        color = rain[-1, :3]
        self.assertGreater(color.max(), 0.)
        self.assertLess(np.ptp(color) / color.max(), np.ptp(rgb) / max(rgb))

    def test_dim_rain(self):
        unlit, dim, day = self.draw([(0., 0., 0., .5, 0, 0, -1, 0),
                                     (.001, .002, .013, .5, 0, .2, -1, 0),
                                     (.015, .032, .32, .5, 0, 1, 1, 0)])
        self.assertLess(max(unlit[:3].max(), dim[:3].max()), day[:3].max())

    def test_torch_falloff_and_range(self):
        night = (.015, .032, .32, .6, 0, 1, -1, 0)
        # A torch slightly below the player. Include a far, fogged streak
        # to catch negative light accidentally becoming positive on squaring.
        positions = [(0, -.5, -d) for d in (0, 2, 6, 9, 14, 70)]
        cases = [night] * len(positions)
        dark = self.draw(cases, positions)
        lit = self.draw(cases, positions, [(0, -.5, 0, 14)])
        np.testing.assert_array_equal(lit[:, 3], dark[:, 3])
        np.testing.assert_array_equal(lit[4:], dark[4:])
        self.assertTrue((np.diff(lit[:5, :3], axis=0) < 0.).all())
        tint = dark[1, :3] / .075
        glint = min(.48, 2.4 * np.dot(night[:3], [.24, .44, .32]))
        np.testing.assert_allclose(lit[1, :3], (tint + (1 - tint)*glint) * (12/15)**2, atol=1e-6)

    def test_torch_preserves_daytime_and_streak_details(self):
        day = (.028, .07, .45, .67, 0., 1., 1., 0.)
        dark = (0., 0., 0., .67, 0., 1., -1., 0.)
        white = (1., 1., 1., .67, 0., 1., -1., 0.)
        ref = self.draw([day, dark])
        lit = self.draw([day, dark, white], lights=[(1, 2, -3, 14)])
        np.testing.assert_array_equal(lit[:2], ref)
        self.assertLessEqual(lit[2,:3].max(), 1.)
        ramp = [(*day[:4], v, 1., -1., 0.) for v in np.linspace(0, 1, 16)]
        pts = self.draw(ramp, lights=[(1, 2, -1, 14)])
        self.assertTrue((np.diff(pts[:, :3], axis=0) >= 0.).all())

    def test_light_sources_never_stack_or_affect_snow(self):
        rgb = (.015, .032, .32, .6)
        cases = [(*rgb, 0, 1, -1, 0), (*rgb, 0, 1, 1, 0),
                 (*rgb, 0, 1, -1, 1), (*rgb, 1, 0, -1, 0)]
        # The second source is farther from the camera but nearer the streak.
        a = (0, 0, 0, 14)
        b = (0, 0, -8, 14)
        baseline, first, second, both = [
            self.draw(cases, (0, 0, -7), lamps) for lamps in ((), (a,), (b,), (a, b))
        ]
        self.assertTrue((both[0, :3] > first[0, :3]).all())
        np.testing.assert_array_equal(both[0], second[0])
        np.testing.assert_array_equal(both[1:3], baseline[1:3])
        # Static lighting can reach maximum, but at night a nearby torch
        # can still add a brighter glint. Never sum the two contributions.
        np.testing.assert_allclose(both[3], np.maximum(baseline[3], second[0]), atol=1e-6)
        np.testing.assert_array_equal(first[3], baseline[3])
