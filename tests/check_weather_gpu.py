"""Probe the packed weather entry point with linear, straight-alpha streaks."""
import unittest

import build
import numpy as np
from wgpu.utils.compute import compute_with_buffers

from check_pipeline_gpu import PRE, unpack


PROBE = """
struct Streak { color: vec4f, light: vec2f, sun: f32, snow: f32 }
@group(0) @binding(0) var<storage, read> streaks: array<Streak>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let s = streaks[id.x];
    frame.sun_direction.y = s.sun;
    frame.rain = 1.;
    frame.precipitation = 1u;
    results[id.x] = weather(WeatherInput(s.color, s.light, vec3f(1., 2., -3.), s.snow > 0.));
}
"""


class WeatherStreaks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, stages = unpack(next(iter(build.build().values())))
        cls.shader = PRE + stages["weather"] + PROBE

    def draw(self, cases):
        rows = np.asarray(cases, dtype=np.float32)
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
