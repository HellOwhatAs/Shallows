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

HEADER = """
struct Frame {
    sun_direction: vec3f, light_direction: vec3f, shadow_distance: f32,
    shadow_center_texel: f32, shadow_resolution: f32, eye_in: u32, rain: f32, has_shadow: u32, blindness: f32, darkness: f32,
}
var<private> frame:Frame;
var<private> lookups:f32;
var<private> visibility:f32;
fn shadow_position(p:vec3f)->vec3f { return p; }
fn sample_test()->f32 { lookups += 1.; return visibility; }
""" + SOLAR + "\n" + SUN.replace(COMPARE, "sample_test()")

SHADER = HEADER + """
override water_receiver: bool = false;
struct Case { environment:vec4f, surface:vec4f, normal:vec4f, position:vec4f, }
@group(0) @binding(0) var<storage, read> cases: array<Case>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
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
    frame.shadow_center_texel = 0.03125; frame.shadow_resolution = 1536.;
    frame.has_shadow = 1u;
    frame.eye_in = u32(c.surface.y);
    let sun = sl_lighting(c.position.xyz, c.normal.xyz, vec2f(c.surface.z, sky), 0., !water_receiver);
    let rgb = sl_sunlit(vec3f(c.surface.x), vec3f(.8), vec3f(.8), sun, sky, false, vec3f(1.0));
    results[id.x] = vec4f(select(rgb.r, sun.darkening, water_receiver), sun.direct, sun.occlusion, lookups);
}
"""


def case(sky=1/15, visible=1, rain=0, sun=1, lit=.02, water=0, distance=3,
         block=0, light_x=0, normal=(0, 1, 0), view=(0, 0, 1)):
    return (sky, visible, rain, sun, lit, water, block, light_x,
            *normal, 0, *(v * distance for v in view), 0)


def run(*rows, **constants):
    constants.setdefault("shadow_filter", 0)  # reference single-tap checks
    data = array("f", (x for row in rows for x in row))
    return compute_with_buffers({0: data}, {1: (len(rows), 4, "f")}, SHADER,
                                constants=constants, n=len(rows))[1].tolist()


class DirectSun(unittest.TestCase):
    def test_only_filter_nearby_visible_receivers(self):
        distances = (1, 8, 11, 13.99, 14, 24, 28, 31.9, 32, 54, 80)
        for mode, taps in enumerate((1, 3, 4)):
            rows = run(*(case(sky=1, distance=d) for d in distances),
                       shadow_filter=mode)
            radius = 14 if mode == 1 else 32
            self.assertEqual([r[3] for r in rows],
                             [taps if d < radius else int(d < .97 * 64) for d in distances])
            for _, sun, occ, _ in rows:
                self.assertAlmostEqual(sun, 1.5, delta=1e-6)
                self.assertAlmostEqual(occ, 0., delta=1e-6)

    def test_lamp_fills_shadow_without_unmasking_reflections(self):
        # Report diffuse darkening and reflected-disc occlusion separately.
        for day in (1, -1):
            shaded = run(*(case(sky=1, visible=0, block=l, sun=day) for l in (0, 14/15, 1)),
                         water_receiver=True, shadow_filter=1)
            for darkness, direct, occ, taps in shaded:
                self.assertAlmostEqual(occ, 1 if day == 1 else .24, delta=1e-6)
                self.assertEqual((direct, taps), (0, 3))
            self.assertGreater(shaded[0][0], shaded[1][0])
            self.assertGreater(shaded[1][0], shaded[2][0])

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


class TransmittedSun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Inject deterministic shadow texels and count lookups in the real WGSL.
        glass = (ROOT / "glass.wgsl").read_text(encoding="utf-8")
        glass = glass.replace("textureLoad(shadow_color, px, 0)", "test_color()")
        glass = glass.replace("textureLoad(shadow_map_translucent, px, 0)", "test_depth()")
        cls.header = HEADER + """
        var<private> transmission: vec4f;
        var<private> z_test: f32;
        fn test_color() -> vec4f { lookups += 1.; return transmission; }
        fn test_depth() -> f32 { lookups += 1.; return z_test; }
        """ + glass + """
        @group(0) @binding(0) var<storage, read_write> rows: array<vec4f>;
        """

    def test_glass_tints_only_direct_light_behind_coloured_panes(self):
        code = self.header + """
        @compute @workgroup_size(1)
        fn main(@builtin(global_invocation_id) id:vec3u) {
            let i = id.x;
            frame.light_direction = vec3f(0.,1.,0.);
            frame.sun_direction = frame.light_direction;
            frame.shadow_resolution = 1536.;
            var sun = SlLighting(0.,0.,1.5,vec3f(.5));
            var pos = vec3f(0.,0.,2.);
            transmission = vec4f(.88,.02,.02,.6);
            z_test = .496;
            if i==1u { transmission = vec4f(.05,.4,.7,1.); } // water
            if i==2u { transmission = vec4f(1.); }             // empty
            if i==3u { transmission = vec4f(.9,.9,.9,.6); }   // neutral glass
            if i==4u { z_test = .52; }                        // receiver above glass
            if i==5u { sun.direct = 0.; }                     // no sunlight
            if i==6u { pos.z = 24.; }                         // outside range
            if i==7u { transmission.a = .02; }                // very faint texel
            if i==8u { frame.light_direction.y = .1; }         // low light
            if i==9u { pos.z = 16.; }                          // partial fade
            if i==10u { transmission = vec4f(0.,0.,0.,.6); }
            if i==11u { transmission = vec4f(.0005,.0005,.0005,.6); }
            if i==12u { transmission = vec4f(.088,.002,.002,.6); } // same hue, darker
            let gain = sl_glass_tint(pos, sun);
            let rgb = sl_sunlit(vec3f(.1), vec3f(.3), vec3f(.3), sun, 1., true, gain);
            rows[i] = vec4f(rgb, lookups);
        }
        """

        taps = [2, 1, 1, 1, 2, 0, 0, 1, 0, 2, 1, 1, 2]

        def probe(**options):
            return compute_with_buffers({}, {0: (len(taps), 4, "f")}, code,
                                        constants=options, n=len(taps))[0].tolist()

        off = probe(glass_sun=False)
        on = probe(glass_sun=True)
        self.assertEqual(probe(), off)
        self.assertEqual([row[3] for row in off], [0] * len(taps))
        self.assertEqual([row[3] for row in on], taps)
        self.assertAlmostEqual(on[0][0], off[0][0])
        for channel in (1, 2):
            self.assertTrue(.1 <= on[0][channel] < on[9][channel] < off[0][channel])
        for i in (*range(1, 9), 10, 11):
            self.assertEqual(on[i][:3], off[i][:3])
        for channel in range(3):
            self.assertAlmostEqual(on[12][channel], on[0][channel], places=6)

    def test_low_sun_tint_fades_in_without_changing_direct_light(self):
        # A wall facing the sun still receives strong direct light near the horizon.
        # Keep the pane fixed and measure the transition against an untinted wall.
        code = self.header + """
        @compute @workgroup_size(1)
        fn main(@builtin(global_invocation_id) id:vec3u) {
            let i = id.x;
            let y = array(.1599, .16, .1601, .19, .22, .2201)[i];
            frame.light_direction = vec3f(sqrt(1. - y*y), y, 0.);
            frame.sun_direction = frame.light_direction;
            frame.shadow_distance = 64.;
            frame.shadow_resolution = 1536.;
            frame.has_shadow = 1u;
            visibility = 1.;
            let pos = vec3f(0., 0., .5);
            let sun = sl_lighting(pos, vec3f(1.,0.,0.), vec2f(0.,1.), 0., true);
            lookups = 0.;
            transmission = vec4f(.88,.02,.02,.6);
            z_test = .496;
            let gain = sl_glass_tint(pos, sun);
            let rgb = sl_sunlit(vec3f(.1), vec3f(.1), vec3f(.3), sun, 1., true, gain);
            rows[i] = vec4f(rgb, lookups);
        }
        """

        def probe(enabled):
            return compute_with_buffers({}, {0: (6, 4, "f")}, code,
                                        constants={"glass_sun": enabled}, n=6)[0].tolist()

        off, on = probe(False), probe(True)
        self.assertEqual([row[3] for row in on], [0, 0, 2, 2, 2, 2])
        self.assertEqual(on[:2], off[:2])
        for untinted, tinted in zip(off, on):
            self.assertAlmostEqual(untinted[0], tinted[0], places=6)
        for channel in (1, 2):
            # Compare the fraction of incident light removed after subtracting ambient.
            loss = [(a[channel] - b[channel]) / (a[channel] - .1) for a, b in zip(off, on)]
            self.assertLess(loss[2], .001)
            self.assertGreater(loss[4], .8)
            self.assertAlmostEqual(loss[3], .5 * loss[4], delta=.001)
            self.assertAlmostEqual(loss[4], loss[5], delta=.001)


if __name__ == "__main__":
    unittest.main()
