"""Exercise the actual terrain material with the native pack's baked face tints."""
import unittest

import numpy as np
from wgpu.utils.compute import compute_with_buffers

import build
from check_pipeline_gpu import unpack
from check_scene_gpu import dry_terrain


PROBE = """
struct Case { normal: vec3f, shade: f32, sun: vec3f, vis: f32,
              lamp: f32, sky: f32, rain: f32, grey: f32,
              distance: f32, radius: f32, _padding: vec2f, }
@group(0) @binding(0) var<storage, read> cases: array<Case>;
@group(0) @binding(1) var<storage, read_write> colors: array<vec4f>;
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let c = cases[id.x];
    frame.has_shadow = 1u;
    frame.sun_direction = normalize(c.sun);
    frame.light_direction = select(frame.sun_direction, -frame.sun_direction, c.sun.y < 0.);
    frame.shadow_resolution = 1536.;
    frame.shadow_distance = c.radius;
    frame.shadow_center_texel = 1./32.;
    test_shadow_sample = c.vis;
    frame.rain = c.rain;
    var m: MaterialInput;
    m.position = vec3f(0.,0.,c.distance);
    m.normal = normalize(c.normal);
    m.albedo = vec4f(vec3f(pow(c.grey,2.2)),1.);
    m.shaded_tint = vec4f(vec3f(pow(c.shade,2.2)),1.);
    m.light = vec2f(c.lamp,c.sky);
    m.lightmap = vec3f(1.) - (1.-c.lamp)*vec3f(.2,.35,.5);
    m.lit_tint = m.shaded_tint.rgb * m.lightmap;
    colors[id.x] = material(m).color;
}
"""


def sample(normal=(1, 0, 0), shade=.6, sun=(.94, 1, -.25), vis=1, lamp=1,
           sky=1, rain=0, grey=.4, distance=3., radius=64.):
    return (*normal, shade, *sun, vis, lamp, sky, rain, grey, distance, radius, 0., 0.)


def render(shader, cases, **opts):
    data = np.asarray(cases, np.float32)
    result = compute_with_buffers({0: data}, {1: (len(data), 4, "f")}, shader,
                                  constants=opts, n=len(data))[1]
    return np.asarray(result).copy()[:, :3]


class WallLight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, stages = unpack(next(iter(build.build().values())), compute=True)
        # Observe the face before fog, including LOD distances well beyond
        # the short fog range used by the rest of the mock renderer.
        cls.shader = dry_terrain(stages).replace("smoothstep(39., 108., length(p))", "0.") + PROBE
        # A control with the same baked surface for ambient and direct light.
        neutral = "sl_sun_surface(drop.rgb, surface, input.normal)"
        assert cls.shader.count(neutral) == 1
        cls.reference = cls.shader.replace(neutral, "surface")

    def test_equal_incidence_removes_only_the_baked_shade(self):
        # Sky and lightmap are full, so there is no ambient deficit to fill.
        # Keep some AO/tint in the baked colour and stay below the highlight cap.
        rows = [sample(n, k * tint, (sx, 1, sz), distance=d)
                for d in (3, 512, 2048) for tint in (1., .7)
                for sx, sz in ((1, 1), (-1, -1))
                for n, k in [((sx, 0, 0), .6), ((0, 0, sz), .8), ((0, 1, 0), 1.)]]
        base = render(self.shader, rows, direct_sun=0.)
        self.assertTrue((np.diff(base.reshape(-1, 3, 3), axis=1) > 0).all())
        for stage in (0, 1, 2):
            added = (render(self.shader, rows, daylight_stage=stage) - base).reshape(-1, 3, 3)
            self.assertTrue((added > 0.).all())
            np.testing.assert_allclose(added[:, 0], added[:, 2], atol=1e-6)
            np.testing.assert_allclose(added[:, 1], added[:, 2], atol=1e-6)
            self.assertTrue((added[0] > added[2]).all())

    def test_sun_reverses_across_walls(self):
        for sign in (-1, 1):
            sun = (.94 * sign, 1, -.25)
            rows = [sample(n, k, sun) for n, k in [
                ((sign, 0, 0), .6), ((0, 0, 1), .8), ((0, 1, 0), 1.), ((-sign, 0, 0), .6)]]
            current = render(self.shader, rows)
            old = render(self.reference, rows)
            np.testing.assert_array_equal(current[1:], old[1:])
            y = current ** (1 / 2.2) @ np.array([.2126, .7152, .0722])
            self.assertGreater(y[0], y[1] + .035)
            self.assertLess(y[0], y[2])

    def test_unlit_faces_slopes_and_unshaded_models_are_unchanged(self):
        rows = [sample(vis=0), sample(sky=0), sample(rain=1), sample(sun=(-1,-1,0)),
                sample(normal=(1,0,1)), sample(shade=1.), sample(normal=(0,0,-1), shade=1.)]
        np.testing.assert_array_equal(render(self.shader, rows), render(self.reference, rows))
        for opts in (dict(cast_shadows=False), dict(direct_sun=0.)):
            np.testing.assert_array_equal(render(self.shader, [sample()], **opts),
                                          render(self.reference, [sample()], **opts))

    def test_far_tiles_keep_the_same_direction_response(self):
        # Horizon's distant quads also carry the cardinal shade. The shadow
        # map and the geometry LOD switch need not end at the same distance.
        distances = (3, 32, 48, 63.99, 64.01, 96, 128, 256, 512, 1024, 2048)
        rows = [sample(distance=d, radius=r) for r in (32, 64, 256) for d in distances]
        current = render(self.shader, rows)
        self.assertGreater(current[0, 0], .10)
        np.testing.assert_allclose(current, np.broadcast_to(current[0], current.shape), atol=1e-6)
        # Far away, sky light takes over even if a dummy shadow tap is black.
        far = [sample(vis=0, distance=1024, sky=k / 15) for k in range(16)]
        response = render(self.shader, far)
        np.testing.assert_allclose(response[-1], current[0], atol=1e-6)
        np.testing.assert_array_equal(response[:11], render(self.reference, far)[:11])
        self.assertGreaterEqual(np.diff(response[:, 0]).min(), -1e-6)

    def test_shadow_to_skylight_blend(self):
        # For a blocked near face with full sky light, the two estimates
        # disagree. Its brightness must approach the far result smoothly.
        for r in (32, 64, 256):
            rows = [sample(vis=0, distance=r*t, radius=r) for t in np.linspace(.65, 1., 351)]
            rgb = render(self.shader, rows)
            step = np.diff(rgb, axis=0)
            self.assertGreaterEqual(step.min(), -1e-6)
            self.assertLess(step.max(), .002)
            self.assertGreater(rgb[-1,0] - rgb[0,0], .04)

    def test_no_dimming_with_torch_or_highlight_clipping(self):
        rows = [sample(n, k, (1, 1, 1), lamp=t / 15, grey=c, vis=v)
                for n, k in [((1, 0, 0), .6), ((0, 0, 1), .8), ((0, 1, 0), 1.)]
                for c in (.15, .4, .75, 1.) for v in (0., .5, 1.) for t in range(16)]
        # Simulate the bright edge of a texel. The fragment-derivative
        # test covers the actual generation of the relief multiplier.
        edge = self.shader.replace("vec3f(1.0) * relief;", "vec3f(1.9);")
        self.assertNotEqual(edge, self.shader)
        for shader in (self.shader, edge):
            for opts in ({}, dict(direct_sun=3.), dict(daylight_stage=0)):
                rgb = render(shader, rows, **opts).reshape(-1, 16, 3)
                self.assertTrue(np.all((rgb >= 0.) & (rgb <= 1.)))
                self.assertTrue((rgb[:24] < 1.).all())  # shaded walls
                self.assertGreaterEqual(np.diff(rgb, axis=1).min(), -1e-6)
