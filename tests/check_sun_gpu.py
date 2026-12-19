"""Optional WebGPU regressions for the surface-light model.

Run from the source root with wgpu installed. Replace just the hardware
comparison with a controlled visibility value and count how often it runs.
"""
import re
import unittest
from array import array
from pathlib import Path

from wgpu.utils.compute import compute_with_buffers

ROOT = Path(__file__).resolve().parents[1] / "pack"
SOLAR = re.search(r"fn sl_solar\(\).*?\n}", (ROOT / "air.wgsl").read_text(encoding="utf-8"), re.DOTALL)[0]
SUN = (ROOT / "sun.wgsl").read_text(encoding="utf-8")
COMPARE = "textureSampleCompareLevel(shadow_map, shadow_sampler, q.xy, q.z)"
assert SUN.count(COMPARE) == 1

SHADER = """
struct Frame {
    sun_direction: vec3f, light_direction: vec3f, shadow_distance: f32,
    shadow_center_texel: f32, eye_in: u32, rain: f32, has_shadow: u32,
}
var<private> frame:Frame;
var<private> lookups:f32;
var<private> visibility:f32;
fn shadow_position(p:vec3f)->vec3f { return p; }
fn sample_test()->f32 { lookups += 1.; return visibility; }
struct Case { environment:vec4f, surface:vec4f, normal:vec4f, position:vec4f, }
@group(0) @binding(0) var<storage, read> cases: array<Case>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
""" + SOLAR + "\n" + SUN.replace(COMPARE, "sample_test()") + """
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id:vec3u) {
    let c = cases[id.x];
    let sky = c.environment.x;
    visibility = c.environment.y;
    frame.rain = c.environment.z;
    let x = c.surface.w;
    frame.light_direction = vec3f(x, sqrt(1. - x*x), 0.);
    frame.sun_direction = c.environment.w * frame.light_direction;
    frame.shadow_distance = 64.;
    frame.shadow_center_texel = 0.03125;
    frame.has_shadow = 1u;
    frame.eye_in = u32(c.surface.y);
    let sun = sl_lighting(c.position.xyz, c.normal.xyz, vec2f(c.surface.z, sky), 0., true);
    let rgb = sl_sunlit(vec3f(c.surface.x), vec3f(.8), sun.direct);
    results[id.x] = vec4f(rgb.r, sun.direct, sun.occlusion, lookups);
}
"""


def case(sky=1/15, visible=1, rain=0, sun=1, lit=.02, water=0, distance=3,
         block=0, light_x=0, normal=(0, 1, 0), view=(0, 0, 1)):
    return (sky, visible, rain, sun, lit, water, block, light_x,
            *normal, 0, *(v * distance for v in view), 0)


def run(*rows, **constants):
    data = array("f", (x for row in rows for x in row))
    return compute_with_buffers({0: data}, {1: (len(rows), 4, "f")}, SHADER,
                                constants=constants, n=len(rows))[1].tolist()


class DirectSun(unittest.TestCase):
    def test_full_direct_from_first_sky_level(self):
        rows = run(*(case(sky=k/15) for k in range(1,16)))
        for red, sun, occ, taps in rows:
            self.assertEqual((sun, occ, taps), (1.5, 0, 1))
            self.assertAlmostEqual(red, rows[0][0])
        self.assertGreater(rows[0][0], .5)

    def test_sealed_cave_never_looks_up_sun_or_moon(self):
        # A low sun can miss every caster above the cave. Vary visibility
        # independently to check false bright patches and false silhouettes.
        samples = [case(sky=0, block=b, visible=v, light_x=x, normal=n,
                        distance=d, sun=t, lit=.16)
                   for b in (0, 1) for v in (0, .5, 1)
                   for x, n in ((.996, (1, 0, 0)), (.996, (0, 1, 0)), (0, (0, 1, 0)))
                   for d in (3, 53, 105) for t in (-1, 1)]
        for red, direct, occ, taps in run(*samples, direct_sun=3.):
            self.assertEqual((direct, occ, taps), (0, 0, 0))
            self.assertAlmostEqual(red, .16)

    def test_interpolated_window_and_occluder(self):
        # Light falls off smoothly only over the first sky-light level.
        for k, (_, direct, occ, taps) in enumerate(run(*(case(sky=i/60) for i in range(5)))):
            t = k / 4
            self.assertAlmostEqual(direct, 1.5*t*t*(3-2*t), places=5)
            self.assertEqual((occ, taps), (0, int(k>0)))
        near = [case(sky=1/15, visible=v, normal=(1,0,0), light_x=.996) for v in (0,1)]
        blocked, lit = run(*near)
        self.assertEqual(blocked[1], 0)
        self.assertGreater(lit[1], 0.1)

    def test_darkness_and_cutoff(self):
        for red, sun, occ, taps in run(case(rain=1), case(sun=-1),
                                        case(normal=(0, -1, 0)), case(distance=63), case(distance=65)):
            self.assertEqual((sun, occ, taps), (0, 0, 0))
            self.assertAlmostEqual(red, .02)

    def test_receiver_is_independent_of_camera_medium(self):
        for sky in (0.0, .5, 1.0):
            for visibility in (0.0, .5, 1.0):
                air, water = run(case(sky, visibility), case(sky, visibility, water=1))
                self.assertEqual(air, water)
                self.assertEqual(water[3], int(sky > 0))

    def test_penumbra(self):
        for k, (red, sun, occ, taps) in enumerate(run(*(case(sky=1, visible=i/4) for i in range(5)))):
            self.assertEqual(taps, 1)
            self.assertAlmostEqual(sun, 1.5 * k/4)
            self.assertAlmostEqual(occ, 1 - k/4)
            if k == 0:
                self.assertAlmostEqual(red, .02)

    def test_open_plain_has_no_bright_ring(self):
        # Hold lightmap and surface constant from the camera to distant LOD.
        distances = (3, 43, 49, 53, 61, 62, 63, 64, 128, 1024)
        for strength in (0., 1., 1.5, 3.):
            rows = run(*(case(distance=d, sky=1, lit=.4) for d in distances), direct_sun=strength)
            for d, (red, sun, occ, taps) in zip(distances, rows):
                self.assertAlmostEqual(red, rows[0][0])
                self.assertEqual((sun, occ), (strength, 0))
                self.assertEqual(taps, int(d < .97 * 64))

    def test_distant_cliffs_and_sky_exposure(self):
        # At the same skylight a vertical cliff can face toward or away from the sun.
        def cliff(x, sky=1):
            return case(sky=sky, light_x=.8, normal=(x, 0, 0), distance=128, visible=0)

        dark, covered, partial, open_face, back = run(
            cliff(1, 0), cliff(1, .5), cliff(1, .84), cliff(1), cliff(-1))
        for row in (dark, covered, partial, open_face, back):
            self.assertEqual(row[2:], [0, 0])  # no mapped occlusion or texture reads
        for row in (dark, covered, back):
            self.assertEqual(row[1], 0)
        self.assertGreater(partial[1], 0)
        self.assertLess(partial[1], open_face[1])
        self.assertAlmostEqual(open_face[1], 1.5 * .8 * 1.2, places=5)

    def test_disabled_sun_and_weather(self):
        for controls in ({"direct_sun": 0.}, {"cast_shadows": False}):
            near, far = run(case(sky=1, visible=0), case(sky=1, distance=128), **controls)
            self.assertEqual(near[1], 0)
            # Disabling just the direct term must preserve real shadows.
            self.assertEqual(near[2:], [1, 1] if "direct_sun" in controls else [0, 0])
            self.assertEqual(far[1:], [0, 0, 0])
        for params in ({"sun": -1}, {"rain": 1}):
            rows = run(*(case(sky=1, distance=d, **params)
                         for d in (3, 128)))
            for red, sun, occ, taps in rows:
                self.assertAlmostEqual(red, .02)
                self.assertEqual(sun, 0)

    def test_highlights_and_fade(self):
        levels = (.0, .8, .99, 1., 1.2)
        rows = run(*(case(lit=i) for i in levels), direct_sun=3.)
        for lit, (red, sun, occ, taps) in zip(levels, rows):
            self.assertEqual(sun, 3.)
            self.assertAlmostEqual(red, lit + .82 * max(0, 1 - lit), places=5)
        a, b, c = run(case(), case(distance=53), case(rain=.8))
        self.assertGreater(a[1], b[1])
        self.assertGreater(b[1], 0)
        self.assertAlmostEqual(c[1], .3)


if __name__ == "__main__":
    unittest.main()
