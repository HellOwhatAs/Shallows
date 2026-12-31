"""Sweep the actual daylight shader with independently varied light inputs."""
from itertools import product
import unittest

import numpy as np
from wgpu.utils.compute import compute_with_buffers

from check_sun_gpu import HEADER


PROBE = HEADER + """
struct Sample { environment:vec4f, surface:vec3f, distance:f32, lightmap:vec3f, }
@group(0) @binding(0) var<storage, read> cases: array<Sample>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id:vec3u) {
    let c = cases[id.x];
    let light = c.environment.xy;
    visibility = c.environment.z;
    frame.rain = c.environment.w;
    frame.light_direction = vec3f(0., 1., 0.);
    frame.sun_direction = frame.light_direction;
    frame.shadow_distance = 64.;
    frame.shadow_center_texel = 1./32.; frame.shadow_resolution = 1536.;
    frame.has_shadow = 1u;
    let sun = sl_lighting(vec3f(0.,0.,c.distance), vec3f(0.,1.,0.), light, 0., true);
    let lit = c.surface * c.lightmap * (1. - sun.darkening);
    results[id.x] = vec4f(sl_sunlit(lit, c.surface, c.surface, sun, light.y, true, vec3f(1.0)), lookups);
}
"""


def lamp_sweep(probe=PROBE):
    # Vary just block light, both inputs, just the lightmap, and a warm
    # lamp with a fixed blue channel. A red gain must not dim green or blue.
    cases = []
    for surface, sky, vis, rain, dist, mode in product(
        ((.25,.25,.25), (.14,.32,.045), (.91,.89,.82), (.02,.04,.07)),
        (0., 1/15, .78, 1.), (1., .5, 0.), (0., .4, 1.), (3., 90.), ("saturated", "both", "map", "warm")
    ):
        for k in range(16):
            t = k / 15
            block = 0. if mode == "map" else t
            intensity = 1. if mode == "saturated" else .2 + .8 * t
            lightmap = (intensity, .2 + .4 * t, .2) if mode == "warm" else (intensity,) * 3
            cases.append((block, sky, vis, rain, *surface, dist, *lightmap, 0.))
    data = np.asarray(cases, dtype=np.float32)
    for strength, stage in product((0., 1.5, 3.), (0., 1., 2.)):
        result = compute_with_buffers(
            {0: data}, {1: (len(data), 4, "f")}, probe,
            constants=dict(direct_sun=strength, daylight_stage=stage), n=len(data)
        )[1]
        yield strength, stage, np.asarray(result).reshape(-1, 16, 4)


class TorchLighting(unittest.TestCase):
    def test_increasing_light_keeps_rgb_monotone(self):
        for strength, stage, series in lamp_sweep():
            with self.subTest(direct_sun=strength, daylight_stage=stage):
                rgb = series[:, :, :3]
                self.assertTrue(np.isfinite(rgb).all())
                self.assertGreaterEqual(rgb.min(), 0.)
                self.assertLessEqual(rgb.max(), 1.)
                self.assertGreaterEqual(np.diff(rgb, axis=1).min(), -1e-6)
                self.assertEqual(series[:, :, 3].max(), 3.)
