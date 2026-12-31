"""Probe the Daylight preview in isolation and on the two actual receivers."""
import unittest
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import wgpu
import build
from check_pipeline_gpu import PRE, unpack
from check_scene_gpu import receiver_tests


class DaylightPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.dev = wgpu.gpu.request_adapter_sync().request_device_sync()
        blob = next(iter(build.build().values()))
        _, cls.stages = unpack(blob, compute=True)
        with ZipFile(BytesIO(blob)) as z:
            code = "\n".join(z.read(f).decode() for f in ("air.wgsl", "sun.wgsl"))
        shader = d.create_shader_module(code=PRE + code + """
        @group(0) @binding(0) var<storage,read_write> colors:array<vec4f>;
        @compute @workgroup_size(1)
        fn sample_land(@builtin(global_invocation_id) id:vec3u) {
            let i=id.x;
            frame.sun_direction.y=1.;
            frame.eye_light_smooth.y=1.;
            frame.fog_color=vec3f(.5,.7,.95);
            var c=vec3f(.15,.31,.06);
            var sun=SlLighting(0.,0.,1.5,vec3f(0.));
            let sky=1.;
            if i==1u {sun=SlLighting(.5,1.,0.,vec3f(0.));}
            if i==2u {c=vec3f(.99,.97,.9);}
            if i==3u {c=vec3f(.77,0.,.01);}
            if i==4u {c=vec3f(0.);}
            if i==5u {sun=SlLighting(0.,0.,0.,vec3f(0.));}
            if i==6u {frame.fog_color=vec3f(1.,0.,0.);}
            if i==7u {frame.eye_light_smooth.y=0.;}
            if i==8u {frame.rain=1.;}
            if i==9u {frame.eye_in=1u;}
            if i==10u {frame.sun_direction.y=-1.;}
            if i==11u {frame.blindness=1.;}
            if i==12u {frame.darkness=1.;}
            if i==13u {frame.rain=.5;}
            if i>=14u {
                let samples = array<vec3f,4>(
                    vec3f(.13,.25,.04), vec3f(.8,.95,1.2),
                    vec3f(.6,.001,.04), vec3f(.01,.3,.28));
                let surface = vec3f(.34,.50,.1);
                let terms = SlLighting(.25,.5,1.35,vec3f(0.));
                let rgb = sl_sunlit(samples[i-14u],surface,surface,terms,sky,i!=17u,vec3f(1.0));
                colors[i]=vec4f(rgb,1.);
                return;
            }
            colors[i]=vec4f(sl_sunlit(c,c,c,sun,sky,true,vec3f(1.0)),1.);
        }""")
        out=d.create_buffer(size=18*16,usage=wgpu.BufferUsage.STORAGE|wgpu.BufferUsage.COPY_SRC)
        cls.views=[]
        for i in (0, 1, 2, None):
            settings = {} if i is None else {'daylight_stage':i}
            pipe=d.create_compute_pipeline(layout='auto',compute={'module':shader,'entry_point':'sample_land',
                'constants':settings})
            g=d.create_bind_group(layout=pipe.get_bind_group_layout(0),entries=[{'binding':0,'resource':{'buffer':out}}])
            e=d.create_command_encoder()
            q=e.begin_compute_pass()
            q.set_pipeline(pipe)
            q.set_bind_group(0,g)
            q.dispatch_workgroups(18)
            q.end()
            d.queue.submit([e.finish()])
            cls.views.append(np.frombuffer(d.queue.read_buffer(out),'f').reshape(-1,4)[:,:3].copy())

    def test_sun_and_shadow(self):
        base, lit, color, final = self.views
        self.assertTrue((lit[0] > base[0]).all())
        self.assertTrue(lit[1,0] < base[1,0] and lit[1,2] > base[1,2])
        self.assertGreater(color[0,1] - color[0,2],lit[0,1] - lit[0,2])
        np.testing.assert_array_equal(lit[1],color[1])
        np.testing.assert_array_equal(final, color)
        self.assertTrue((np.asarray(self.views) >= 0.).all())
        self.assertTrue((np.asarray(self.views)[:, :14] <= 1.).all())
        np.testing.assert_array_equal(final[4], base[4])
        self.assertLess(float(final[2,0]),1.)

    def test_combined_response(self):
        # Independent arithmetic for a partially shadowed receiver. Include
        # saturated and HDR inputs and one sample bypassing daylight tone.
        lit = np.array([[.13,.25,.04], [.8,.95,1.2], [.6,.001,.04], [.01,.3,.28]])
        surface = np.array([.34,.50,.1])
        room = 1 - 1.15 * surface.max()
        grey = surface @ np.array([.213,.715,.072])
        for stage, view in enumerate(self.views[:3]):
            ambient = lit.copy()
            tint = np.zeros_like(lit)
            if stage:
                warm = surface * [.78,.67,.41]
                if stage == 2:
                    warm += np.maximum(.25 * (surface - grey), -.31 * surface)
                ambient[:-1] *= 1 + .25 * room * np.array([-.30,0,.42])
                tint[:-1] = .9 * room * warm
            diffuse = np.maximum(0, .84 * surface - .60 * ambient) * 1.35
            delta = diffuse * [1,.94,.79] + tint
            expected = ambient + np.minimum(delta, .82 * np.maximum(0, 1 - ambient))
            np.testing.assert_allclose(view[14:], expected, atol=1e-6, rtol=0)

    def test_no_extra_haze_or_tint_without_light(self):
        base, _, _, final = self.views
        np.testing.assert_array_equal(final[5], base[5])
        np.testing.assert_array_equal(final[6], final[0])
        np.testing.assert_array_equal(final[7], final[0])
        np.testing.assert_array_equal(final[8:13], base[8:13])
        np.testing.assert_allclose(final[13], (final[0]+base[0])*0.5, atol=1e-6)

    def test_held_light_on_opaque_receivers(self):
        for strength in (1.5, 3.):
            a = receiver_tests(self.dev, self.stages, strength, 2.)
            # Full daylight already fills the lightmap. Only the block
            # light field changes. Check terrain and both entity kinds.
            np.testing.assert_array_equal(a[14,:3], a[15,:3])
            self.assertTrue((a[17,:3] > a[16,:3]).all())  # cast shadow
            np.testing.assert_allclose(a[14:,:3], np.repeat(a[14:,0:1], 3, axis=1), atol=1e-6)

    def test_daylight_receiver_parity(self):
        base=receiver_tests(self.dev,self.stages,1.5,0.)
        dim=receiver_tests(self.dev,self.stages,.5,0.)
        for step in (1.,2.):
            a=receiver_tests(self.dev,self.stages,1.5,step)
            # The .8 white patch reaches the shared limit on direct alone.
            # Verify that toning lifts midtones but can't exceed that cap.
            self.assertAlmostEqual(a[1,0], .4 + .82 * .6, places=6)
            self.assertAlmostEqual(a[1,0], base[1,0], places=6)
            mid=receiver_tests(self.dev,self.stages,.5,step)
            self.assertGreater(mid[1,0], dim[1,0])
            np.testing.assert_allclose(mid[1,:3],mid[1,0],atol=1e-5)
            self.assertLess(a[0,0], base[0,0])
            for i in (0,1,2,3,4,5,6,9,10,11,12,13):
                np.testing.assert_allclose(a[i,:3],a[i,0],atol=1e-5)
            np.testing.assert_allclose(a[2:7],base[2:7],atol=1e-5)
            np.testing.assert_allclose(a[7:9,1:3],base[7:9,1:3],atol=1e-5)
            np.testing.assert_array_equal(a[:,3],base[:,3])
