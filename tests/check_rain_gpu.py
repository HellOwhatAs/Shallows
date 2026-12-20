"""Sample the packed rain field on a four-block square through the production WGSL."""
import unittest
from io import BytesIO
from zipfile import ZipFile

import build
import numpy as np
import wgpu
from check_pipeline_gpu import PRE, unpack
from PIL import Image
from tools.rain_atlas import drops, activation_rank


PROBE = """
struct RainCase {
    t: f32, rain: f32, thunder: f32, kind: f32,
    sky: f32, dist: f32, height: f32, azimuth: f32,
}
@group(0) @binding(0) var<storage,read_write> slopes:array<vec2f>;
@group(0) @binding(1) var<uniform> weather:array<RainCase,192>;
@compute @workgroup_size(8,8)
fn sample_rain(@builtin(global_invocation_id) id:vec3u) {
    let w = weather[id.z / 2u];
    frame.time = w.t;
    frame.rain = w.rain;
    frame.thunder = w.thunder;
    frame.precipitation = u32(w.kind);
    frame.resolution = vec2f(1920.,1080.);
    frame.projection[1].y = 1.428148; // 70 degree vertical field of view
    let xz = (vec2f(id.xy) + 0.5) / 16. - 2.;
    let dist = select(w.dist, 34., id.z % 2u == 1u);
    let d = sqrt(max(0., dist * dist - w.height * w.height));
    let p = vec3f(sin(w.azimuth) * d, -w.height, cos(w.azimuth) * d);
    slopes[id.x + 64u * (id.y + 64u * id.z)] =
        sl_rain_slope(xz, dist, p, w.sky / 15.);
}

@compute @workgroup_size(64)
fn impact_probe(@builtin(global_invocation_id) id:vec3u) {
    let w = weather[id.x];
    slopes[id.x] = sl_contact(vec2f(w.rain, w.thunder), w.t, w.kind);
}

@compute @workgroup_size(64)
fn density_hour(@builtin(global_invocation_id) id:vec3u) {
    let t = 0.25 * f32(id.x);
    slopes[id.x] = vec2f(sl_rain_density(t, 0.), sl_rain_density(t, 1.));
}
"""


class RainRipples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.device = wgpu.gpu.request_adapter_sync().request_device_sync()
        gl = d.adapter.info["backend_type"] in ("OpenGL", "OpenGLES")
        blob = next(iter(build.build(opengl=gl).values()))
        cfg, stages = unpack(blob)
        params = build.index(cfg["textures"])["sl_rain_map"]
        with ZipFile(BytesIO(blob)) as package:
            with Image.open(BytesIO(package.read(params["file"]))) as image:
                data = np.array(image.convert("RGBA"))
        size = (data.shape[1], data.shape[0], 1)
        tex = d.create_texture(size=size, format="rgba8unorm",
                               usage=wgpu.TextureUsage.COPY_DST | wgpu.TextureUsage.TEXTURE_BINDING)
        d.queue.write_texture({"texture": tex}, data, {"bytes_per_row": size[0] * 4}, size)
        sampler = d.create_sampler(min_filter=params["filter"], mag_filter=params["filter"])
        mod = d.create_shader_module(code=PRE + stages["material"] + PROBE)
        # Dispatch many times together to avoid per-frame GPU synchronization.
        cls.weather = d.create_buffer(size=192 * 32, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
        cls.out = d.create_buffer(size=192 * 64 * 64 * 2 * 8,
                                  usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
        resources = {0: {"buffer": cls.out}, 1: {"buffer": cls.weather},
                     13: tex.create_view(), 14: sampler}
        cls.pipelines = {}
        for strength, density in ([(s, 1.5) for s in (0., 1., 1.5, 2.)]
                                  + [(1.2, n) for n in (.5, 1., 1.5, 2.)]):
            pipe = d.create_compute_pipeline(layout="auto", compute={
                "module": mod, "entry_point": "sample_rain", "constants": {"rain_ripples": strength, "rain_density": density},
            })
            group = d.create_bind_group(layout=pipe.get_bind_group_layout(0),
                                        entries=[{"binding": k, "resource": v} for k, v in resources.items()])
            cls.pipelines[strength, density] = pipe, group
        pipe = d.create_compute_pipeline(layout="auto", compute={"module": mod, "entry_point": "impact_probe"})
        group = d.create_bind_group(layout=pipe.get_bind_group_layout(0),
                                    entries=[{"binding": k, "resource": resources[k]} for k in (0, 1, 13)])
        cls.pipelines["impact"] = pipe, group
        pipe = d.create_compute_pipeline(layout="auto", compute={"module": mod, "entry_point": "density_hour"})
        group = d.create_bind_group(layout=pipe.get_bind_group_layout(0),
                                    entries=[{"binding": 0, "resource": resources[0]}])
        cls.pipelines["density"] = pipe, group

    def dispatch(self, key, groups, nbytes):
        d = self.device
        pipe, group = self.pipelines[key]
        enc = d.create_command_encoder()
        compute = enc.begin_compute_pass()
        compute.set_pipeline(pipe)
        compute.set_bind_group(0, group)
        compute.dispatch_workgroups(*groups)
        compute.end()
        d.queue.submit([enc.finish()])
        return np.frombuffer(d.queue.read_buffer(self.out, 0, nbytes), np.float32)

    def fields(self, t=0., rain=1., kind=1, sky=15, strength=1., thunder=0.,
               distance=2., height=1.5, azimuth=0., density=1.5):
        rows = np.column_stack(np.broadcast_arrays(t, rain, thunder, kind, sky, distance, height, azimuth)).astype("f")
        n = len(rows)
        self.assertLessEqual(n, 192)
        self.device.queue.write_buffer(self.weather, 0, rows)
        data = self.dispatch((strength, density), (8, 8, 2 * n), n * 64 * 64 * 2 * 8).reshape(n, 2, -1, 2)
        near, far = data[:, 0], data[:, 1]
        self.assertFalse(far.any())
        self.assertTrue(np.isfinite(near).all())
        return near

    def contacts(self, xyz, cutoff=80.):
        n = len(xyz)
        assert n <= 192
        rows = np.zeros((192, 8), dtype="f")
        rows[:n, 0] = xyz[:, 2]
        rows[:n, 1:3] = xyz[:, :2]
        rows[:n, 3] = cutoff
        self.device.queue.write_buffer(self.weather, 0, rows)
        return self.dispatch("impact", (3, 1, 1), n * 8).reshape(n, 2)

    def test_impact_profile(self):
        # Check the real packed lookup, including periodic boundaries and the
        # two events which can share a bin. Drop 1 has no close neighbour.
        event = drops()[1, :3]
        scale = np.array([18., 18., 16.])
        centre = np.rint(event * scale * 128.) / (scale * 128.)
        phase = np.array([-.001, 0., .15, .56, 1., 1.001])
        points = centre + np.column_stack([np.full(6, .011), np.zeros(6), phase * .875 / 16.])
        normal = self.contacts(points)
        self.assertLess(normal[2, 0], -.3)
        self.assertAlmostEqual(normal[3, 0] / normal[2, 0], -.62, delta=.001)
        np.testing.assert_allclose(normal[[0, 1, 4, 5]], 0., atol=1e-6)
        np.testing.assert_allclose(normal[:, 1], 0., atol=1e-5)
        np.testing.assert_allclose(self.contacts(points + [-1., 1., 1.]), normal, atol=2e-5)
        spatial = centre + np.array([[0., 0., .01], [.025, 0., .01], [-.025, 0., .01]])
        np.testing.assert_allclose(self.contacts(spatial), 0., atol=1e-5)

    def test_all_impact_cells(self):
        # Compare the accelerated table to a brute-force sum. Test all 84
        # drops, both responses and the same locations under lighter rain.
        events = drops()
        size = np.array([18., 18., 16.])
        centres = np.rint(events[:, :3] * size * 128.) / (size * 128.)
        ranks = np.array([activation_rank(i) for i in range(len(events))])
        for cutoff in (20., 80.):
            strength = np.where(ranks > 0, .8, np.round(events[:, 5], 1))
            u = np.clip(.5 + (cutoff - ranks) / 11., 0., 1.)
            strength *= u*u*(3.-2.*u)
            for phase in (.15, .56):
                # Include contacts near edges of lookup cells.
                for axis in ([.011, 0.], [0., -.011], [-.017, .008]):
                    points = centres + [*axis, phase * .875 / 16.]
                    delta = (points[:, None] - centres + .5) % 1. - .5
                    d = delta[:, :, :2] / .025
                    r = np.maximum(0., 1. - np.square(d).sum(axis=-1))
                    t = delta[:, :, 2] * 16. / .875
                    def smooth(a, b):
                        x = np.clip((t-a)/(b-a), 0., 1.)
                        return x*x*(3.-2.*x)
                    pulse = .62*smooth(.33,.56)*(1.-smooth(.56,1.)) - smooth(0.,.15)*(1.-smooth(.15,.40))
                    expected = (d * (1.90 * strength * r*r * pulse)[..., None]).sum(axis=1)
                    np.testing.assert_allclose(self.contacts(points, cutoff), expected, atol=1e-5)

    def test_impact_distance_and_angle(self):
        # At three blocks the footprint stays small even for grazing views.
        # Use the low-angle sample to isolate the rings from the impact.
        times = np.arange(16) / 16.
        def at(d, h):
            return self.fields(times, distance=d, height=h, strength=1.5)
        full, mid, zero = at(3., 2.), at(5., 4.), at(3., .65)
        self.assertGreater(np.linalg.norm(full-zero), .1)
        np.testing.assert_allclose(mid, (full+zero)*.5, atol=2e-6)
        np.testing.assert_allclose(at(7., 6.), zero*.5, atol=2e-6)
        np.testing.assert_allclose(at(3., -2.), full, atol=2e-6)
        np.testing.assert_allclose(at(3., 3.*.385), (full+zero)*.5, atol=2e-6)
        np.testing.assert_allclose(self.fields(times, distance=2., strength=2.), full*(2./1.5), atol=2e-6)

    def test_eight_block_range(self):
        # A vertical ray keeps the pixel footprint below the filter threshold.
        # Check both fades independently, including their overlap from 6 to 7.
        distances = np.array([5., 6., 6.5, 7., 7.5, 7.95, 8., 8.01, 9., 31.])
        def fade(start, end):
            u = np.clip((distances-start)/(end-start), 0., 1.)[:, None, None]
            return 1. - u*u*(3. - 2.*u)
        for storm in (0., 1.):
            args = dict(t=2.35, thunder=storm, strength=1.2)
            rings, full = self.fields(distance=3., height=[.65, 3.], **args)
            self.assertGreater(np.linalg.norm(full-rings), .01)
            expected = fade(6., 8.) * (rings + fade(3., 7.) * (full-rings))
            for side in (1., -1.):
                with self.subTest(storm=storm, side=side):
                    actual = self.fields(distance=distances, height=side*distances, **args)
                    np.testing.assert_allclose(actual, expected, atol=2e-6)
                    self.assertFalse(actual[distances >= 8.].any())

    def test_weather_and_shelter(self):
        for case in (dict(rain=0.), dict(kind=0), dict(kind=2), dict(sky=0), dict(strength=0.)):
            with self.subTest(case=case):
                self.assertFalse(self.fields(thunder=[0., 1.], **case).any())
        open_water, half = self.fields(rain=[1., 0.5])
        self.assertGreater(abs(open_water).max(), 0.01)
        self.assertLess(abs(open_water).max(), 0.2)
        np.testing.assert_allclose(half, open_water * 0.5, atol=1e-6)
        for storm in (0., 1.):
            dim, edge, full = map(np.linalg.norm, self.fields(sky=[13, 14, 15], thunder=storm))
            self.assertTrue(dim < edge < full)
            self.assertLess(dim, 0.05 * full)

    def test_oblique_range_and_filter(self):
        # Keep the patch and clock fixed while crossing the range boundary.
        distances = np.array([2., 5., 6., 6.5, 7., 7.5, 7.9, 8.])
        times = np.linspace(260., 261., 16, endpoint=False)
        profiles = self.fields(np.tile(times, len(distances)),
                               distance=np.repeat(distances, len(times)), height=1.6)
        bands = profiles.reshape(len(distances), -1, 2)
        relative = np.linalg.norm(bands, axis=(1, 2))
        relative /= relative[0]
        # The new contact fades at five blocks. Confirm that its amplitude
        # is the only change, with the same full-strength rings underneath.
        control = self.fields(times, distance=2., height=.4).reshape(-1, 2)
        amount = .5 * ((.32 - .22) / .33)**2 * (3. - 2. * (.32 - .22) / .33)
        np.testing.assert_allclose(bands[1], control + amount * (bands[0]-control), atol=2e-6)
        self.assertGreater(relative[3], .65)
        self.assertGreater(relative[4], .35)
        self.assertGreater(relative[5], .09)
        self.assertTrue(0. < relative[6] < .01)
        self.assertEqual(relative[7], 0.)
        self.assertTrue(np.all(np.diff(relative[1:]) < 0.))
        # A low eye height gives a long pixel footprint inside six blocks.
        # Along Z the X-facing arcs are better resolved. Rotate by 90 degrees.
        for angle, across in [(0., 0), (np.pi / 2., 1)]:
            def view(h):
                return self.fields(times, height=h, distance=6., azimuth=angle)
            a = view(.30)
            magnitudes = np.linalg.norm(a, axis=(0, 1))
            self.assertGreater(magnitudes[across], 1.35 * magnitudes[1 - across])
            np.testing.assert_allclose(view(-.30), a, atol=1e-6)
        self.assertFalse(self.fields(times, height=.001, distance=6.).any())

    def test_midrange_tile_wrap(self):
        # Widened pulses must stay inside the atlas phase guards.
        for period in (2.5, 3600 / 1279):
            t = np.arange(1, 65) * period / 64
            before, after, next_frame = np.split(self.fields(
                np.concatenate((t - 1e-6, t + 1e-6, t + 1 / 60)),
                distance=6., height=.4, thunder=1.), 3)
            jumps = np.square(after - before).sum()
            motion = np.square(next_frame - after).sum()
            self.assertGreater(motion, .01)
            self.assertLess(jumps / motion, .001)

    def test_density_and_coverage(self):
        # One hour at 4 Hz, including the last quarter second across the clock wrap.
        ordinary, storm = self.dispatch("density", (225, 1, 1), 14400 * 8).reshape(-1, 2).T
        self.assertTrue(np.all((ordinary >= 1.099) & (ordinary <= 1.501)))
        self.assertAlmostEqual(float(ordinary.mean()), 1.3, delta=0.035)
        self.assertGreater(np.ptp(ordinary), 0.15)
        self.assertLess(abs(np.roll(ordinary, 1) - ordinary).max(), 0.05)
        np.testing.assert_allclose(storm, 2., atol=1e-5)

        # Count newly occupied portions of the surface. A uniform gain alone
        # cannot create an impact where the ordinary surface was undisturbed.
        rng = np.random.default_rng(44)
        low, high = np.quantile(ordinary, (0.20, 0.80))
        times = np.concatenate([rng.choice(np.flatnonzero(mask), 80, replace=False)
                                for mask in (ordinary <= low, ordinary >= high)]) * 0.25
        normal = np.linalg.norm(self.fields(times), axis=-1)
        storm = np.linalg.norm(self.fields(times, thunder=1.), axis=-1)
        sparse, dense = np.split(normal, 2)
        self.assertGreater(np.mean(dense > 0.005), 1.04 * np.mean(sparse > 0.005))
        self.assertGreater(np.mean((normal < 1e-6) & (storm > 0.005)), 0.10 * np.mean(normal > 0.005))

    def test_independent_density(self):
        # A gain would not leave the original drops intact and fill empty pixels.
        times = np.arange(80) * .137
        for storm in (0., 1.):
            for dist in (2., 7.):
                with self.subTest(storm=storm, dist=dist):
                    half, base, more, double = [
                        self.fields(t=times, thunder=storm, distance=dist, strength=1.2, density=x)
                        for x in (.5, 1., 1.5, 2.)]
                    np.testing.assert_allclose(more, base + half, atol=1e-6)
                    active = [np.linalg.norm(a, axis=-1) > .005 for a in (half, base, more, double)]
                    self.assertTrue(np.all(np.diff([a.sum() for a in active]) > 0))
                    for old, new in zip(active[1:-1], active[2:]):
                        self.assertGreater((~old & new).sum(), .18 * old.sum())
        for args in (dict(rain=0.), dict(sky=0.), dict(kind=2)):
            self.assertFalse(self.fields(t=times, strength=1.2, density=2., **args).any())

    def test_extra_layer_wrap(self):
        for cycles in (1361, 1399):
            t = np.arange(1, 65) * (3600. / cycles) / 64.
            before, after, later = np.split(self.fields(
                t=np.concatenate((t-1e-6, t+1e-6, t+1/60)), thunder=1.,
                strength=1.2, density=2.), 3)
            self.assertLess(np.linalg.norm(after-before), .032 * np.linalg.norm(later-after))
        for density in (.5, 1., 1.5, 2.):
            a, b, c = self.fields(t=[0., 3600., 1./30.], thunder=1., strength=1.2, density=density)
            self.assertLess(np.linalg.norm(a-b), .04 * np.linalg.norm(c-a))

    def test_thunder_ramp(self):
        # Freeze the clock. A one-tick weather step must not switch all drops at once.
        for t in (0.2, 24.75):
            steps = self.fields(t, thunder=np.linspace(0., 1., 101))
            total = np.linalg.norm(steps[-1] - steps[0])
            self.assertGreater(total, 0.01)
            self.assertLess(np.linalg.norm(np.diff(steps, axis=0), axis=(1, 2)).max(), 0.15 * total)

    def test_hourly_wrap(self):
        # One f32 clock tick at 3600 seconds should be much smaller than one movie frame.
        for storm in (0., 1.):
            start, later, *seam = self.fields([0., 1 / 30, 3600. - 2**-12, 3600., 2**-12], thunder=storm)
            motion = np.linalg.norm(later - start)
            self.assertGreater(motion, 0.01)
            for field in seam:
                self.assertLess(np.linalg.norm(field - start), motion * 0.04)

    def test_phase_boundaries(self):
        # Sample before and after every tile boundary for each layer.
        # Compare the total discontinuity to ordinary motion over 1/60 s.
        for period in (2.5, 3600 / 1279):
            t = np.arange(1, 65) * period / 64
            for storm in (0., 1.):
                with self.subTest(period=period, thunder=storm):
                    times = np.concatenate((t - 1e-6, t + 1e-6, t + 1 / 60))
                    before, after, later = np.split(self.fields(times, thunder=storm), 3)
                    jump = np.square(before - after).sum()
                    motion = np.square(later - after).sum()
                    self.assertGreater(motion, 0.1)
                    self.assertLess(jump / motion, 0.001)
