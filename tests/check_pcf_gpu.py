"""Verify the effective shadow kernels, including subtexel interpolation and fade."""
from itertools import product
import unittest

import numpy as np
from wgpu.utils.compute import compute_with_buffers

from check_pipeline_gpu import PRE
from check_sun_gpu import COMPARE, SOLAR, SUN


# One invocation per lit texel in the footprint. A bilinear depth comparison
# on a map with one passing texel gives that texel's interpolation weight.
# The 36 results together measure every coefficient of the effective filter.
PROBE = PRE + SOLAR + """
var<private> lit_center: vec2f;
var<private> taps: f32;
fn single_lit_texel(q: vec3f) -> f32 {
    taps += 1.;
    let d = abs(q.xy * frame.shadow_resolution - lit_center);
    let w = max(vec2f(0.), vec2f(1.) - d);
    return select(-1., w.x * w.y, q.z == 0.375);
}
""" + SUN.replace(COMPARE, "single_lit_texel(q)") + """
@group(0) @binding(0) var<storage, read> cases: array<vec4f>;
@group(0) @binding(1) var<storage, read_write> results: array<vec2f>;
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let c = cases[id.x / 36u];
    let i = id.x % 36u;
    frame.shadow_resolution = c.w;
    lit_center = floor(c.xy) + vec2f(f32(i % 6u), f32(i / 6u)) - 1.5;
    let q = vec3f((c.xy + 0.5) / c.w, 0.375);
    let v = sl_shadow_visibility(q, c.z * c.z);
    results[id.x] = vec2f(v, taps);
}
"""


def reference(mode, x, y, distance):
    # Apply the full discrete kernel before bilinear interpolation, without
    # using the shader's optimized pairing of adjacent texels.
    if mode == 1:
        t = np.clip((distance**2 - 8**2) / (14**2 - 8**2), 0., 1.)
        radius = .82 * (1. - t*t*(3 - 2*t))
        # Construct the ideal positions from angles. Splat each onto the
        # nearest four texels instead of reusing the shader's formula.
        out = np.zeros((6, 6))
        for theta in np.arange(3) * (2*np.pi/3):
            px = x % 1 + radius*np.cos(theta)
            py = y % 1 + radius*np.sin(theta)
            axis = np.arange(-2, 4)
            out += np.outer(np.maximum(0, 1 - abs(axis - py)),
                            np.maximum(0, 1 - abs(axis - px))) / 3.
        return out
    mode = max(0, mode-1)
    kernel = np.array(((1,), (1, 2, 1))[mode], dtype=float)
    kernel /= kernel.sum()
    t = np.clip((distance**2 - 24**2) / (32**2 - 24**2), 0., 1.)
    fade = t * t * (3 - 2 * t)
    kernel *= 1 - fade
    kernel[mode] += fade

    def axis(p):
        f = p % 1
        return np.pad(np.convolve(kernel, [1 - f, f]), 2 - mode)

    return np.outer(axis(y), axis(x))


class ShadowFilter(unittest.TestCase):
    def test_pcf_footprint_and_tap_count(self):
        positions = ((16., 45.), (37.5, 65.5), (102.125, 22.75),
                     (43.875, 12.25), (86.984375, 66.015625))
        distances = (0., 8., 10., 12., 13.99, 14., 21., 24., 25., 27., 29., 31.75, 32., 56.)
        cases = np.array([(x, y, d, size) for (x, y), d, size in
                          product(positions, distances, (256, 1536, 4096))], dtype="f")
        count = len(cases) * 36
        for override in (None, 0, 1, 2):
            mode = 1 if override is None else override
            taps = (1, 3, 4)[mode]
            constants = {} if override is None else {"shadow_filter": override}
            result = compute_with_buffers(
                {0: cases}, {1: (count, 2, "f")}, PROBE,
                constants=constants, n=count,
            )[1]
            footprints = np.asarray(result).reshape(-1, 6, 6, 2)
            for case, values in zip(cases, footprints):
                x, y, distance, size = map(float, case)
                with self.subTest(override=override, size=size, x=x, y=y, distance=distance):
                    expected = reference(mode, x, y, distance)
                    np.testing.assert_array_equal(values[:, :, 1], taps if distance < (14 if mode == 1 else 32) else 1)
                    np.testing.assert_allclose(values[:, :, 0], expected, atol=2e-5, rtol=0.)
                    self.assertAlmostEqual(values[:, :, 0].sum(), 1., places=5)
