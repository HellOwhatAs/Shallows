"""A low bank seen through flat water must not repeat itself in the sky."""
from itertools import product
import unittest

import build
import numpy as np
import wgpu
from check_pipeline_gpu import PRE, inactive_glass, VS, unpack


H = 640
W = H + 1  # Centre column exactly on the camera axis.
SCENE = f"""
@group(0) @binding(1) var<uniform> bank:vec4f; // wall distance, water height, exposed lip, marker
const resolution = vec2f({W}.,{H}.);
// Looking up by 53 degrees. The centre column is a vertical slice
// through a well or riverbank. The exposed lip is one ninth of a block.
fn ray(y: f32) -> vec3f {{
    let v = (1. - 2. * y / resolution.y) / 1.5;
    return vec3f(0., .8 + .6 * v, -.6 + .8 * v);
}}
"""
BACKGROUND = VS + SCENE + """
struct Hit { @location(0) color:vec4f, @builtin(frag_depth) depth:f32 }
@fragment fn scene(@builtin(position) p:vec4f) -> Hit {
    let d = ray(p.y);
    let t = -bank.x / d.z;
    // Blue sky, green exposed lip, red or black submerged wall.
    let gap = t * d.y - bank.y;
    if gap > bank.z { return Hit(vec4f(0.,0.,1.,1.), 0.); }
    return Hit(select(vec4f(bank.w,0.,0.,1.), vec4f(0.,1.,0.,1.), gap >= 0.), .05 / t);
}
"""
PROBE = SCENE + """
@group(0) @binding(0) var<storage,read_write> out:array<vec4f>;
@compute @workgroup_size(32)
fn probe(@builtin(global_invocation_id) id:vec3u) {
    frame.resolution = resolution;
    frame.eye_in = 1u;
    frame.fog_environment.x = -1.;
    frame.fog_render.y = 128.;
    frame.projection = mat4x4f(1.5,0.,0.,0., 0.,1.5,0.,0., 0.,0.,0.,-1., 0.,0.,.05,0.);
    frame.projection_inverse = mat4x4f(2./3.,0.,0.,0., 0.,2./3.,0.,0., 0.,0.,0.,20., 0.,0.,-1.,0.);
    frame.view_inverse = mat4x4f(1.,0.,0.,0., 0.,.6,.8,0., 0.,-.8,.6,0., 0.,0.,0.,1.);
    frame.view = transpose(frame.view_inverse);
    let y = f32(id.x) + .5;
    let d = ray(y);
    let p = d * (bank.y / d.y);
    // The submerged wall occludes the water surface here.
    if -p.z > bank.x { out[id.x] = vec4f(0.); return; }
    var m:MaterialInput;
    m.position = p;
    m.normal = vec3f(0.,-1.,0.);
    m.screen = vec2f(.5, y / resolution.y);
    m.fluid = 1u;
    m.translucent = true;
    out[id.x] = material(m).color;
}
"""


class Shore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.dev = wgpu.gpu.request_adapter_sync().request_device_sync()
        gl = d.adapter.info["backend_type"] in ("OpenGL", "OpenGLES")
        _, stages = unpack(next(iter(build.build(opengl=gl).values())), compute=True)
        scene = d.create_shader_module(code=BACKGROUND)
        cls.raster = d.create_render_pipeline(
            layout="auto", vertex={"module": scene, "entry_point": "vs"},
            fragment={"module": scene, "entry_point": "scene", "targets": [{"format": "rgba8unorm"}]},
            depth_stencil={"format": "depth32float", "depth_write_enabled": True, "depth_compare": "always"},
        )
        shader = d.create_shader_module(code=PRE + stages["material"] + PROBE)
        cls.cfg = d.create_buffer(size=16, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
        cls.out = d.create_buffer(size=16 * H, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)

        def texture(fmt):
            return d.create_texture(
                size=(W, H, 1), format=fmt,
                usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.TEXTURE_BINDING,
            ).create_view()

        def group(pipe, resources):
            return d.create_bind_group(
                layout=pipe.get_bind_group_layout(0),
                entries=[{"binding": k, "resource": v} for k, v in resources.items()],
            )

        z, c = cls.depth, cls.color = texture("depth32float"), texture("rgba8unorm")
        smp = d.create_sampler()
        cls.first = group(cls.raster, {1: {"buffer": cls.cfg}})
        cls.passes = {}
        for bend in (1., 2.):
            water = d.create_compute_pipeline(layout="auto", compute={
                "module": shader, "entry_point": "probe",
                "constants": {"wave_scale": 0., "dive_reflection": 0., "water_bend": bend},
            })
            bindings = group(water, {
                0: {"buffer": cls.out}, 1: {"buffer": cls.cfg}, 2: z, 3: d.create_sampler(compare="less"),
                **inactive_glass(z, c),
                4: c, 5: smp, 9: c, 10: smp, 11: z, 12: c, 13: c, 14: smp,
            })
            cls.passes[bend] = water, bindings

    def draw(self, distance, height, bend, marker=1.):
        d = self.dev
        d.queue.write_buffer(self.cfg, 0, np.array([distance, height, 1/9, marker], "f"))
        enc = d.create_command_encoder()
        rs = enc.begin_render_pass(
            color_attachments=[{"view": self.color, "load_op": "clear", "store_op": "store",
                                "clear_value": (0, 0, 0, 0)}],
            depth_stencil_attachment={"view": self.depth, "depth_clear_value": 0.,
                                      "depth_load_op": "clear", "depth_store_op": "store"},
        )
        rs.set_pipeline(self.raster)
        rs.set_bind_group(0, self.first)
        rs.draw(3)
        rs.end()
        cs = enc.begin_compute_pass()
        water, bindings = self.passes[bend]
        cs.set_pipeline(water)
        cs.set_bind_group(0, bindings)
        cs.dispatch_workgroups(H // 32)
        cs.end()
        d.queue.submit([enc.finish()])
        data = np.frombuffer(d.queue.read_buffer(self.out), "f").reshape(H, 4)
        self.assertTrue(np.isfinite(data).all())
        return data[data[:, 3] > .5, :3]

    def test_flat_water_single_silhouette(self):
        # Scan down through the sky into the exposed lip of a well and
        # a riverbank. An extra sky band above the waterline is a fold.
        distances = (.18, .31, .5, .67, .81, .9, 1.1, 1.5, 2., 4.)
        ratios = (.55, .6, .75, .9, 1., 1.3, 1.8, 2., 2.5, 3., 4., 5.)
        for bend, x, ratio in product(self.passes, distances, ratios):
            h = x * ratio
            if h > 4.:
                continue
            with self.subTest(bend=bend, distance=x, height=h):
                rgb = self.draw(x, h, bend)
                # Only the marker on the submerged part changes between draws.
                np.testing.assert_allclose(rgb, self.draw(x, h, bend, 0.), atol=1e-5)
                green = rgb[:, 1] > rgb[:, 2]
                self.assertFalse(green[0])
                self.assertTrue(green[-1])
                edges = np.flatnonzero(np.diff(green)) + 1
                self.assertEqual(len(edges), 1, f"sky/shore transitions at {edges}")
