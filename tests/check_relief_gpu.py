"""Render sl_relief with real fragment derivatives and a synthetic sprite mip chain."""
import unittest

import numpy as np
import wgpu

from check_pipeline_gpu import PRE, VS
from check_sun_gpu import ROOT, SOLAR, SUN


RELIEF = "\n".join((ROOT / path).read_text(encoding="utf-8")
                   for path in ("sprite.wgsl", "relief.wgsl"))

# Each pair of rows occupies complete fragment quads. Cases 1 and 2 transform
# the sprite and its UVs together so the edge stays fixed in world space.
PROBE = PRE.split("// DROPS ATLAS STUB")[0] + VS + SOLAR + SUN + """
override probe_distance: f32 = 2.;
override probe_scale: f32 = 128.;
override probe_extent: f32 = 16.;
override sun_x: f32 = 0.8;
override test_eye: u32 = 0u;
override test_rain: f32 = 0.;
override test_night: bool = false;
override test_shadow: u32 = 1u;
var<private> row: u32;
var<private> taps: f32;
var<private> sampled_lod: f32;
fn block_texture_size() -> vec2f { return vec2f(probe_extent); }
fn block_texture_level(uv: vec2f, lod: f32) -> vec4f {
    taps += 1.;
    sampled_lod = lod;
    var u = uv.x;
    if row == 1u { u = 1. - u; }
    if row == 2u { u = uv.y; }
    // The central dark-to-light boundary stays aligned at every mip level.
    let size = probe_extent * exp2(-lod);
    let c = select(0.1 + 0.5 * clamp((u - .5) * size + .5, 0., 1.), 0.3, row == 3u);
    return vec4f(vec3f(c), select(1., 0., row == 4u));
}
""" + RELIEF + """
@fragment fn fs(@builtin(position) pixel: vec4f) -> @location(0) vec4f {
    frame.light_direction = vec3f(sun_x, sqrt(max(1. - sun_x * sun_x, 0.)), 0.);
    frame.sun_direction = select(frame.light_direction, -frame.light_direction, test_night);
    frame.has_shadow = test_shadow;
    frame.eye_in = test_eye;
    frame.rain = test_rain;
    row = u32(pixel.y) / 2u;
    var input: MaterialInput;
    let xz = (pixel.xy - 16.) / probe_scale;
    input.position = vec3f(xz.x, -probe_distance, xz.y);
    input.normal = vec3f(0., 1., 0.);
    input.albedo = vec4f(1.);
    input.uv = .5 + xz;
    var sun: SlLighting;
    sun.direct = 1.;
    switch row {
        case 1u: { input.uv.x = 1. - input.uv.x; }
        case 2u: { input.uv = vec2f(1. - input.uv.y, input.uv.x); }
        case 5u: { input.position.y = -6.; }
        case 6u: { input.position.y = -8.; }
        case 7u: { input.translucent = true; }
        case 8u: { input.fluid = 1u; }
        case 9u: { input.emission = 1.; }
        case 10u: { input.albedo.a = .5; }
        case 11u: { sun.direct = 0.; }
        case 12u: { input.uv *= 8.; } // One pixel covers an entire texel.
        default: {}
    }
    let relief = sl_relief(input, sun);
    // Store the signed contribution separately to avoid half-float bias around 1.
    return vec4f(relief, taps, relief - 1., sampled_lod);
}
"""


class BlockRelief(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.dev = wgpu.gpu.request_adapter_sync().request_device_sync()
        cls.shader = d.create_shader_module(code=PROBE)
        cls.out = d.create_texture(size=(32, 26, 1), format="rgba16float",
                                   usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.COPY_SRC)

    def draw(self, **constants):
        d = self.dev
        pipeline = d.create_render_pipeline(
            layout="auto", vertex={"module": self.shader, "entry_point": "vs"},
            fragment={"module": self.shader, "entry_point": "fs", "constants": constants,
                      "targets": [{"format": self.out.format}]})
        enc = d.create_command_encoder()
        render = enc.begin_render_pass(color_attachments=[{
            "view": self.out.create_view(), "load_op": "clear", "store_op": "store",
            "clear_value": (0., 0., 0., 0.)}])
        render.set_pipeline(pipeline)
        render.draw(3)
        render.end()
        d.queue.submit([enc.finish()])
        data = d.queue.read_texture({"texture": self.out}, {"bytes_per_row": 256}, self.out.size)
        pixels = np.frombuffer(data, dtype=np.float16).astype(np.float32).reshape(13, 2, 32, 4)
        self.assertTrue(np.isfinite(pixels).all())
        return pixels

    def test_direction_and_strength(self):
        base = self.draw()
        np.testing.assert_array_equal(base, self.draw(relief_distance=8., relief_grid=0))
        value = base[..., 0]
        self.assertLess(value[0].min(), 1.)
        for i in (1, 2):
            np.testing.assert_allclose(value[i], value[0], atol=1e-3)
        np.testing.assert_allclose(value[0] + self.draw(sun_x=-.8)[0, ..., 0], 2., atol=1e-3)
        for grid in range(1, 4):
            np.testing.assert_array_equal(self.draw(relief_grid=grid), base)
        self.assertLess(value[0].min(), value[5].min())
        self.assertLess(value[5].min(), 1.)
        np.testing.assert_array_equal(value[3:5], 1.)
        np.testing.assert_array_equal(base[:6, ..., 1], 2.)
        np.testing.assert_array_equal(value[6:], 1.)
        np.testing.assert_array_equal(base[6:, ..., 1], 0.)

    def test_mip_selection_and_dense_grids(self):
        # A 128-wide atlas layer can hold upscaled low-resolution sprites.
        # At eight pixels per chosen texel, all grids should give the same edge.
        reference = self.draw()[0]
        for grid, size in enumerate((16, 32, 64, 128)):
            with self.subTest(size=size):
                settings = dict(probe_extent=128., relief_grid=grid)
                edge = self.draw(**settings, probe_scale=8. * size)[0]
                np.testing.assert_array_equal(edge[..., 1], 2.)
                np.testing.assert_array_equal(edge[..., 3], 3 - grid)
                np.testing.assert_allclose(edge[..., 0], reference[..., 0], atol=1e-3)

                # At a fixed 128 pixels per block the two finest grids hit
                # the half-texel footprint cutoff and must skip both reads.
                fixed = self.draw(**settings, probe_scale=128.)[0]
                np.testing.assert_array_equal(fixed[..., 1], 0. if size >= 64 else 2.)
                if size >= 64:
                    np.testing.assert_array_equal(fixed[..., 0], 1.)

    def test_relief_response(self):
        # 64 screen pixels per texel with a single boundary at the centre.
        x = (np.arange(32) + .5 - 16.) / 64.
        def curve(sun):
            p = self.draw(probe_scale=16. * 64., sun_x=sun)[0, 0]
            np.testing.assert_array_equal(p[:, 1], 2.)
            return abs(p[:, 0] - 1.)
        np.testing.assert_array_equal(curve(0.), 0.)
        for direction in (-1, 1):
            near = curve(direction * .258819)  # 15 degrees
            grazing = curve(direction * .965926)  # 75 degrees
            for change in (near, grazing):
                np.testing.assert_array_equal(change[abs(x) >= .20], 0.)
                self.assertGreater(change[abs(x) < .09].min(), 0.)
            # Compare effective widths independently of the dark-edge gain.
            near_width = near.sum() / near.max()
            grazing_width = grazing.sum() / grazing.max()
            self.assertGreater(grazing_width, near_width)
            self.assertLess(grazing_width, 1.55 * near_width)

    def test_dark_relief_only_near_normal_incidence(self):
        for sine in (.1, .258819, .5, .707107, .8, .965926):
            dark = -self.draw(sun_x=sine, probe_scale=1024.)[0, 0, :, 2]
            bright = self.draw(sun_x=-sine, probe_scale=1024.)[0, 0, :, 2]
            x = min(1., 2. * sine**2)
            weight = 1. - .25 * (1. - x*x*(3. - 2.*x))
            self.assertGreater(bright.max(), .05)
            np.testing.assert_allclose(dark, bright * weight, atol=1.e-3)

    def test_adjustable_cutoff_and_fade(self):
        # Hold the projected texel footprint fixed to isolate the range fade.
        for limit in (1., 4., 8., 16., 48.):
            with self.subTest(limit=limit):
                def probe(ratio):
                    return self.draw(probe_distance=ratio * limit, relief_distance=limit)[0]
                near, middle, far = probe(.4), probe(.75), probe(1.)
                np.testing.assert_array_equal(near[..., 1], 2.)
                np.testing.assert_array_equal(middle[..., 1], 2.)
                self.assertLess(near[..., 0].min(), middle[..., 0].min())
                self.assertLess(middle[..., 0].min(), 1.)
                np.testing.assert_array_equal(far[..., 0], 1.)
                np.testing.assert_array_equal(far[..., 1], 0.)

    def test_submerged_camera_keeps_sunlit_relief(self):
        # Same receiver, light, distance and UVs on both sides of the waterline.
        # Compare the modulation before water fog, including all excluded rows.
        air, water = self.draw(test_eye=0), self.draw(test_eye=1)
        self.assertLess(water[0, ..., 0].min(), 1.)
        np.testing.assert_array_equal(water, air)
        np.testing.assert_array_equal(self.draw(test_eye=1, relief_distance=0.)[..., 1], 0.)

    def test_inactive_never_reads_sprite(self):
        for options in (dict(relief_distance=0.), dict(cast_shadows=False), dict(direct_sun=0.),
                        dict(test_eye=2), dict(test_eye=3), dict(test_rain=1.), dict(test_night=True), dict(test_shadow=0)):
            with self.subTest(options=options):
                result = self.draw(**options)
                np.testing.assert_array_equal(result[..., 0], 1.)
                np.testing.assert_array_equal(result[..., 1], 0.)
