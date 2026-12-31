"""Check submerged sightlines using real opaque and water material calls."""
import unittest

import build
import numpy as np
import wgpu
from check_pipeline_gpu import PRE, inactive_glass, unpack


# Put the tested ray at the centre texel. Disable reflection and wave slope
# so a difference between these two calls can only come from the exit optics.
PROBE = """
@group(0) @binding(0) var<storage,read_write> out:array<vec4f>;
@group(0) @binding(1) var<uniform> params:vec4f; // object, exit, up, night vision
@compute @workgroup_size(1)
fn probe() {
    frame.resolution=vec2f(3.);
    frame.eye_in=1u; frame.fog_environment.x=-1.; frame.fog_render.x=192.; frame.fog_render.y=256.;
    frame.eye_light_smooth.y=.8; frame.sun_direction.y=1.; frame.night_vision=params.w;
    frame.projection=mat4x4f(1.,0.,0.,0., 0.,1.,0.,0., 0.,0.,0.,-1., 0.,0.,.05,0.);
    frame.projection_inverse=mat4x4f(1.,0.,0.,0., 0.,1.,0.,0., 0.,0.,0.,20., 0.,0.,-1.,0.);
    let n=vec3f(0.,-params.z,1.-params.z);
    let up=vec3f(0.,n.z,-n.y);
    frame.view_inverse=mat4x4f(vec4f(1.,0.,0.,0.),vec4f(up,0.),vec4f(n,0.),vec4f(0.,0.,0.,1.));
    frame.view=transpose(frame.view_inverse);
    var m:MaterialInput;
    m.position=-n*params.x; m.normal=n; m.screen=vec2f(.5);
    m.albedo=vec4f(.74,.46,.21,1.); m.lightmap=vec3f(1.); m.lit_tint=vec3f(1.);
    var e:EntityInput;
    e.position=m.position; e.normal=n; e.albedo=m.albedo;
    e.lightmap=m.lightmap; e.tint=vec4f(1.); e.shade=1.;
    out[0]=material(m).color;
    out[1]=entity(e).color;
    m.position=-n*params.y; m.fluid=1u; m.translucent=true; m.lit_tint=vec3f(.16);
    out[2]=material(m).color;
    out[3]=vec4f(sl_dive_light(),1.);
}
"""


class SubmergedFog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.d = wgpu.gpu.request_adapter_sync().request_device_sync()
        gl = d.adapter.info['backend_type'] in ('OpenGL', 'OpenGLES')
        _, stages = unpack(next(iter(build.build(opengl=gl).values())), compute=True)
        entity = stages['entity']
        src = PRE + stages['material'] + entity[entity.index('fn entity('):] + PROBE
        cls.mod = d.create_shader_module(code=src)
        cls.pipes = {}
        cls.buf = d.create_buffer(size=64, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
        cls.cfg = d.create_buffer(size=16, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
        cls.depth = d.create_texture(
            size=(3, 3, 1), format='depth32float',
            usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.RENDER_ATTACHMENT,
        ).create_view()
        cls.color = d.create_texture(
            size=(3, 3, 1), format='rgba16float',
            usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.COPY_DST,
        )
        view, smp = cls.color.create_view(), d.create_sampler()
        cls.bindings = {
            0: {'buffer': cls.buf}, 1: {'buffer': cls.cfg},
            2: cls.depth, 3: d.create_sampler(compare='less'),
            **inactive_glass(cls.depth, view),
            4: view, 5: smp, 9: view, 10: smp, 11: cls.depth, 12: view, 13: view, 14: smp,
        }

    def draw(self, obj=10., exit_at=.5, up=False, vision=0., bend=1., haze=1., sky=None):
        d = self.d
        key = bend, haze
        if key not in self.pipes:
            constants = dict(dive_reflection=0., wave_scale=0., water_bend=bend, dive_haze=haze, cloud_amount=0.)
            p = d.create_compute_pipeline(layout='auto', compute={
                'module': self.mod, 'entry_point': 'probe', 'constants': constants,
            })
            g = d.create_bind_group(layout=p.get_bind_group_layout(0), entries=[
                {'binding': i, 'resource': x} for i, x in self.bindings.items()
            ])
            self.pipes[key] = p, g
        p, g = self.pipes[key]
        d.queue.write_buffer(self.cfg, 0, np.array([obj, exit_at, up, vision], 'f'))
        enc = d.create_command_encoder()
        enc.begin_render_pass(color_attachments=[], depth_stencil_attachment={
            'view': self.depth, 'depth_clear_value': .05 / obj if obj else 0.,
            'depth_load_op': 'clear', 'depth_store_op': 'store',
        }).end()

        def run(encoder):
            cs = encoder.begin_compute_pass()
            cs.set_pipeline(p)
            cs.set_bind_group(0, g)
            cs.dispatch_workgroups(1)
            cs.end()
            d.queue.submit([encoder.finish()])
            return np.frombuffer(d.queue.read_buffer(self.buf), 'f').reshape(4, 4)

        # First call represents an uninterrupted water column. Feed the packed
        # stage's result back as the opaque snapshot for a second, shorter ray.
        wall, entity, _, fog = run(enc)
        np.testing.assert_allclose(wall, entity, atol=1e-5)
        sample = entity if up else wall
        if sky is not None:
            self.assertEqual(obj, 0.)
            sample = [sky, sky, sky, 1.]
        image = np.tile(sample, (3, 3, 1)).astype('f2')
        d.queue.write_texture({'texture': self.color}, image, {'bytes_per_row': 24}, (3, 3, 1))
        c = run(d.create_command_encoder())[2]
        self.assertTrue(np.isfinite(c).all() and (c >= 0.).all() and c[3] <= 1.)
        return wall[:3], c[:3] * c[3] + wall[:3] * (1 - c[3]), fog[:3]

    def test_thin_water_and_overhead_entity(self):
        for up in (False, True):
            for options in ({}, {'bend': 0.}, {'haze': 0.}, {'vision': 1.}):
                with self.subTest(up=up, **options):
                    continuous, through, _ = self.draw(up=up, **options)
                    self.assertGreater(through[0], continuous[0] + .10)
                    np.testing.assert_allclose(through, [.74, .46, .21], atol=.003)

    def test_sky_and_partial_paths(self):
        # At zero scene depth the snapshot has plain unattenuated sky colour.
        # The correct target is a horizontal, uninterrupted ray to the exit.
        # At 8 blocks the upward ray must regain fog lost to the initial
        # 6.34-block estimate. At 3 blocks it must shed the excess.
        for dist in (3., 8.):
            target = self.draw(obj=dist)[0]
            for up in (False, True):
                for obj in (0., 10.):
                    with self.subTest(up=up, obj=obj, dist=dist):
                        through = self.draw(obj=obj, exit_at=dist, up=up)[1]
                        np.testing.assert_allclose(through, target, atol=.003)

    def test_continuous_water_and_fully_fogged_background(self):
        continuous = self.draw()[0]
        self.assertAlmostEqual(continuous[0], .34147, delta=.0002)
        for up in (False, True):
            wall, far, fog = self.draw(obj=220., up=up)
            np.testing.assert_allclose(wall, fog, atol=1e-5)
            np.testing.assert_allclose(far, fog, atol=.001)

    def test_overhead_sky_detail(self):
        # Compare two uniform sky patches through the packed material.
        # A flat view of the same length provides the fog-only reference.
        def contrast(d, up, **options):
            def patch(c):
                return self.draw(obj=0., exit_at=d, up=up, sky=c, **options)[1]
            # Keep both inputs above the low-sky restoration floor.
            return patch(.875) - patch(.25)
        for bend in (0., 1.):
            for d in (4., 8., 10., 12., 16., 23., 26., 30., 36., 40.):
                raw = contrast(d, False, bend=bend)
                self.assertGreater(raw[2], .1)
                def smooth(a, b):
                    t = np.clip((d-a)/(b-a), 0., 1.)
                    return t*t*(3.-2.*t)
                keep = 1. - smooth(8., 16.) * smooth(10., 26.)
                np.testing.assert_allclose(contrast(d, True, bend=bend), raw * keep, atol=2e-5)
        np.testing.assert_allclose(contrast(40., True, haze=0.), contrast(40., False, haze=0.), atol=2e-5)
        self.assertGreater(contrast(40., True, vision=1.)[2], .15)
        _, glow, fog = self.draw(obj=0., exit_at=40., up=True, sky=.125)
        self.assertGreater(glow[2], fog[2] + .04)
        _, far, fog = self.draw(obj=0., exit_at=54., up=True, sky=.875)
        np.testing.assert_allclose(far, fog, atol=1e-5)

    def test_lossy_recovery_fades_without_color_spikes(self):
        # The source loses red first. The whole correction must back off
        # smoothly rather than magnifying an almost zero transmission.
        original = np.array([.74, .46, .21])
        previous = 1.
        for dist in (10., 18., 22., 25., 30., 35., 40., 48., 65., 80.):
            raw, recovered, _ = self.draw(obj=dist)
            self.assertTrue(np.all(recovered <= original + .003))
            self.assertTrue(np.all(recovered >= raw - .003))
            self.assertLessEqual(recovered[0], previous + .003)
            previous = recovered[0]
            if dist == 25.:
                self.assertTrue(raw[0] + .05 < recovered[0] < original[0] - .05)
