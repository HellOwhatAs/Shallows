"""Check uncovered sky between the last water surface and distant terrain."""
from io import BytesIO
from zipfile import ZipFile
import unittest

import numpy as np
from PIL import Image
import wgpu

import build
from check_pipeline_gpu import PRE, unpack

# Rows include noon, low sun, low moon, rain, night vision, air, special fog,
# and blindness. Columns sweep from just below the horizon to the zenith.
PROBE = """
@group(0) @binding(0) var<storage,read_write> results:array<vec4f>;
@compute @workgroup_size(64)
fn probe(@builtin(global_invocation_id) id:vec3u) {
    let i = id.y;
    let y = (f32(id.x) - 100.) / 1000.;
    let ray = vec3f(0., y, -sqrt(max(0., 1.-y*y)));
    frame.eye_in = select(1u, 0u, i==5u);
    frame.fog_environment.x = select(-1., 1., i==6u);
    frame.blindness = select(0., .35, i==7u);
    frame.fog_render.y = 256.;
    frame.eye_light_smooth.y = .08;
    frame.rain = select(0.,1.,i==3u);
    frame.night_vision = select(0.,1.,i==4u);
    frame.sun_direction = vec3f(0.,1.,0.);
    let low = normalize(vec3f(0.,.05,-1.));
    if i==1u { frame.sun_direction = low; }
    if i==2u { frame.sun_direction = -low; }
    frame.moon_direction = -frame.sun_direction;
    frame.light_direction = select(frame.sun_direction,frame.moon_direction,i==2u);
    frame.projection_inverse=mat4x4f(1.,0.,0.,0., 0.,1.,0.,0., 0.,0.,0.,20., 0.,0.,-1.,0.);
    frame.view_inverse=mat4x4f(vec4f(1.,0.,0.,0.),vec4f(0.,-ray.z,ray.y,0.),
                               vec4f(-ray,0.),vec4f(0.,0.,0.,1.));
    let input = SkyInput(ray, vec4f(.39,.58,.85,1.));
    let sample = sky(input);
    let horizon = select(input.color.rgb, sl_dive_light(), sl_submerged());
    let k = (i * 1088u + id.x) * 7u;
    results[k] = sample;
    results[k+1u] = vec4f(sl_dome(ray,horizon),1.);
    results[k+2u] = vec4f(sl_fog_below(vec3f(.7),200.),1.);
    results[k+3u] = vec4f(sl_exit_sky(sample.rgb,normalize(sl_relative(vec2f(.5),0.0))),1.);
    // Decouple optical depth and angle to check the scatter profile.
    let sun = frame.sun_direction;
    let radial = sl_solar_scatter(ray,30.);
    let mid = sl_solar_scatter(sun,30.);
    let late = sl_solar_scatter(sun,46.);
    let end = sl_solar_scatter(sun,54.);
    results[k+4u] = vec4f(radial.b,mid.b,late.b,end.b);
    // Move the cloud field across the light while holding the view fixed.
    frame.time = f32(id.x) * 3.25;
    let opacity = sl_cloud_profile(sl_cloud_uv(sun),sun,sl_cover()).x;
    results[k+5u] = vec4f(sl_solar_scatter(sun,30.),opacity);
    let path = 4. + f32(id.x)*0.05;
    let on = sl_sky_through_water(vec3f(1.0),sun,path,path);
    let off = sl_sky_through_water(vec3f(1.0),normalize(vec3f(0.,1.,1.)),path*.7071,path);
    results[k+6u] = vec4f(on.b,off.b,sl_dive_light().b,1.);
}
"""


class SubmergedHorizon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = wgpu.gpu.request_adapter_sync().request_device_sync()
        gl = d.adapter.info['backend_type'] in ('OpenGL', 'OpenGLES')
        blob = next(iter(build.build(opengl=gl).values()))
        cfg, stages = unpack(blob)
        with ZipFile(BytesIO(blob)) as z:
            shared = '\n'.join(z.read(f).decode() for f in cfg['shared'])
            code = PRE + stages['sky'] + '\n' + stages['material'].removeprefix(shared) + PROBE
            shader = d.create_shader_module(code=code)
            count = 8 * 1088 * 7
            out = d.create_buffer(size=16*count, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
            sampler = d.create_sampler(min_filter='linear', mag_filter='linear',
                                       address_mode_u='repeat', address_mode_v='repeat')
            res = {0: {'buffer': out}, 5: sampler, 7: sampler}
            for slot, name in ((4, 'field.png'), (6, 'extent.png')):
                a = np.array(Image.open(BytesIO(z.read(name))).convert('RGBA'))
                h, w = a.shape[:2]
                tex = d.create_texture(size=(w,h,1), format='rgba8unorm',
                                       usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.COPY_DST)
                d.queue.write_texture({'texture':tex},a,{'bytes_per_row':w*4},(w,h,1))
                res[slot] = tex.create_view()

        def draw(**options):
            pipe = d.create_compute_pipeline(layout='auto', compute={
                'module': shader, 'entry_point': 'probe', 'constants': options})
            group = d.create_bind_group(layout=pipe.get_bind_group_layout(0),
                                        entries=[{'binding':k,'resource':v} for k,v in res.items()])
            enc = d.create_command_encoder()
            c = enc.begin_compute_pass()
            c.set_pipeline(pipe)
            c.set_bind_group(0,group)
            c.dispatch_workgroups(17,8)
            c.end()
            d.queue.submit([enc.finish()])
            return np.frombuffer(d.queue.read_buffer(out), 'f').reshape(8,1088,7,4).copy()

        cls.normal = draw()
        cls.thick = draw(cloud_thickness=2.)
        cls.disabled = draw(sky_sheen=False)
        cls.clear = draw(cloud_amount=0.)

    def test_diffuse_sun_and_weather(self):
        clear = self.clear[:, :, 4]
        bright = clear[0,0,1]
        self.assertGreater(bright, .35)
        self.assertTrue(0. < clear[0,0,2] < bright)
        self.assertEqual(clear[0,0,3], 0.)
        # No hard disc. At cos(angle)=.98 a broad glow is still visible.
        self.assertTrue(.45 * bright < clear[0,1080,0] < bright)
        self.assertTrue(np.all(np.diff(clear[0,:,0]) >= -1e-6))
        self.assertTrue(0. < clear[1,0,1] < .05 * bright)  # low sun
        self.assertFalse(clear[2:4].any())  # moon, rain
        self.assertGreater(self.thick[0,:,5,3].max(), .95)
        for sky in (self.normal, self.thick):
            samples = sky[0,:,5]
            self.assertLess(samples[:,3].min(), .05)
            np.testing.assert_allclose(samples[:,2], bright*(1.-samples[:,3]), atol=1e-5)

    def test_detail_then_solar_glow_then_water(self):
        on, off, base, _ = self.clear[0,:,6].T
        np.testing.assert_allclose(on[:81], off[:81], atol=1e-6)
        self.assertGreater(on[520], off[520] + .10)  # 30 blocks
        np.testing.assert_allclose(off[640:], base[640:], atol=1e-6)
        np.testing.assert_allclose(on[1000:], base[1000:], atol=1e-6)
        self.assertLess(np.abs(np.diff(on)).max(), .006)
        self.assertLess(np.abs(np.diff(off)).max(), .006)

    def test_background_meets_distant_fog(self):
        self.assertTrue(np.isfinite(self.normal).all())
        # Guard against a vacuous comparison with no bright sky in the fixture.
        self.assertGreater(self.normal[0,150,1,2], .35)
        self.assertGreater(self.normal[1,150,1,0], 1.)
        np.testing.assert_allclose(self.normal[:5,:221,0], self.normal[:5,:221,2], atol=1e-6)
        np.testing.assert_allclose(self.normal[:5,320:,0], self.normal[:5,320:,1], atol=1e-6)
        # Even a low sun must fade continuously at both ends of the band.
        for j in (220,320):
            self.assertLess(abs(self.normal[:5,j-1:j+2,0]-self.normal[:5,j-1:j+2,1 if j==320 else 2]).max(), .001)

    def test_air_special_fog_and_disabled_water(self):
        np.testing.assert_allclose(self.normal[5:,:,0], self.normal[5:,:,1], atol=1e-6)
        np.testing.assert_allclose(self.disabled[:,:,0], self.disabled[:,:,1], atol=1e-6)

    def test_exit_recovers_low_sky_gradient(self):
        # A real, short exit through the side of water should retain sky colour.
        # At noon the separate sun halo is tiny on these horizontal rays.
        before = self.clear[0,:320,1,:3]
        restored = self.clear[0,:320,3,:3]
        self.assertGreater(restored[150,2], .35)
        np.testing.assert_allclose(restored, before, atol=.01)
        np.testing.assert_allclose(self.normal[:5,320:,3], self.normal[:5,320:,0], atol=1e-6)
