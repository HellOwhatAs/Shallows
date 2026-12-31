"""Exercise the packed water material through a one-block opening on WebGPU."""

import unittest
from io import BytesIO
from zipfile import ZipFile

import build
import numpy as np
import wgpu
from check_pipeline_gpu import PRE, inactive_glass, VS, unpack
from PIL import Image


# The opening spans the centre third of the frame, at two blocks from the eye.
# A foreground rim at one block surrounds the visible area. The checked target
# is a wall at 3.5 blocks on the left and a sky sample (zero depth) on the right.
OPENING = 128
SIZE = 3 * OPENING
DEPTH = VS + f"""
@fragment fn depth(@builtin(position) p:vec4f) -> @builtin(frag_depth) f32 {{
    return select(0., .05 / 3.5, p.x < {SIZE / 2});
}}
"""
CAMERA = """
@group(0) @binding(0) var<storage,read_write> output:array<vec4f>;
struct Camera {
    face:vec4f,     // seconds, eye_in, normal.y, normal.x
    weather:vec4f,  // rainfall, precipitation type, skylight, unused
}
@group(0) @binding(1) var<uniform> camera:Camera;

@compute @workgroup_size(8,8)
fn test(@builtin(global_invocation_id) id:vec3u) {
    let params = camera.face;
    frame.rain = camera.weather.x;
    frame.precipitation = u32(camera.weather.y);
    let size = textureDimensions(opaque_depth);
    let width = size.x / 3u;
    frame.resolution = vec2f(size);
    frame.projection = mat4x4f(4./3.,0.,0.,0., 0.,4./3.,0.,0., 0.,0.,0.,-1., 0.,0.,.05,0.);
    frame.projection_inverse = mat4x4f(.75,0.,0.,0., 0.,.75,0.,0., 0.,0.,0.,20., 0.,0.,-1.,0.);
    let n = vec3f(params.w, params.z, 1. - abs(params.z) - abs(params.w));
    let up = select(vec3f(0.,1.,0.), vec3f(0.,0.,-n.y), n.y != 0.);
    let right = cross(up,n);
    frame.view_inverse = mat4x4f(vec4f(right,0.),vec4f(up,0.),vec4f(n,0.),vec4f(0,0,0,1));
    frame.view = transpose(frame.view_inverse);
    frame.time = params.x;
    frame.eye_in = u32(params.y);
    frame.fog_environment.x = -1.;
    frame.camera_position = vec3f(-117.,22.,58.);
    var m:MaterialInput;
    m.screen = (vec2f(id.xy + width) + .5) / frame.resolution;
    let xy = (m.screen - .5) * vec2f(1.5, -1.5);
    m.position = (right * xy.x + up * xy.y - n) * 2.;
    m.normal = n;
    m.translucent = true;
    m.fluid = 1u;
    m.light = vec2f(.7,camera.weather.z);
    m.lightmap = vec3f(.36,.31,.25);
    m.lit_tint = vec3f(.12,.17,.19);
    output[id.x + id.y * width] = material(m).color;
}
"""

# Parameters following time in the camera uniform.
EXITS = {
    "overhead": (1, -1, 0), "wall Z": (1, 0, 0), "wall X": (1, 0, 1), "floor": (1, 1, 0),
}
OUTSIDE = {"surface": (0, 1, 0), "bottom": (0, -1, 0), "outer wall": (0, 0, 0)}


def depth_view(dev):
    depth = dev.create_texture(
        size=(SIZE, SIZE, 1), format="depth32float",
        usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.TEXTURE_BINDING,
    ).create_view()
    mod = dev.create_shader_module(code=DEPTH)
    pipe = dev.create_render_pipeline(
        layout="auto", vertex={"module": mod, "entry_point": "vs"},
        fragment={"module": mod, "entry_point": "depth", "targets": []},
        depth_stencil={
            "format": "depth32float", "depth_write_enabled": True, "depth_compare": "always",
        },
    )
    enc = dev.create_command_encoder()
    render = enc.begin_render_pass(
        color_attachments=[],
        depth_stencil_attachment={
            "view": depth, "depth_clear_value": .05,
            "depth_load_op": "clear", "depth_store_op": "store",
        },
    )
    render.set_pipeline(pipe)
    render.set_scissor_rect(OPENING, OPENING, OPENING, OPENING)
    render.draw(3)
    render.end()
    dev.queue.submit([enc.finish()])
    return depth


class WaterExits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.dev = wgpu.gpu.request_adapter_sync().request_device_sync()
        gl = d.adapter.info["backend_type"] in ("OpenGL", "OpenGLES")
        blob = next(iter(build.build(opengl=gl).values()))
        _, stages = unpack(blob, compute=True)
        cls.shader = d.create_shader_module(code=PRE + stages["material"] + CAMERA)

        def texture(data):
            h, w, _ = data.shape
            tex = d.create_texture(
                size=(w, h, 1), format="rgba8unorm",
                usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.COPY_DST,
            )
            d.queue.write_texture({"texture": tex}, data, {"bytes_per_row": 4 * w}, (w, h, 1))
            return tex.create_view()

        with ZipFile(BytesIO(blob)) as z:
            field, waves, rain = [
                texture(np.array(Image.open(BytesIO(z.read(f))).convert("RGBA")))
                for f in ("field.png", "wave_mip.png", "rain.png")
            ]
        y, x = np.indices((OPENING, OPENING))
        cls.background = (24 + 192 * ((x // 6 + y // 6) % 2)).astype("uint8")
        cls.scenes = []
        for rim in ((255, 0, 0, 255), (0, 255, 255, 255)):
            image = np.full((SIZE, SIZE, 4), rim, "uint8")
            image[OPENING:-OPENING, OPENING:-OPENING, :3] = cls.background[..., None]
            cls.scenes.append(texture(image))
        cls.out = d.create_buffer(
            size=16 * OPENING**2, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC
        )
        cls.cfg = d.create_buffer(
            size=32, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST
        )
        repeat = d.create_sampler(
            min_filter="linear", mag_filter="linear", address_mode_u="repeat", address_mode_v="repeat"
        )
        depth = depth_view(d)
        cls.resources = {
            0: {"buffer": cls.out}, 1: {"buffer": cls.cfg},
            2: depth, 3: d.create_sampler(compare="less"),  # shadows disabled
            **inactive_glass(depth, field),
            4: field, 5: repeat, 9: waves, 10: repeat, 11: depth,
            13: rain, 14: d.create_sampler(min_filter="linear", mag_filter="linear"),
        }
        cls.pipelines = {}

    def draw(self, face, time=3.125, rim=0, weather=(0., 0., 0.), **settings):
        # Suppress reflected motion so only movement of transmitted detail counts.
        constants = dict(water_reflect=0., dive_reflection=0., **settings)
        key = tuple(constants.items())
        if key not in self.pipelines:
            self.pipelines[key] = self.dev.create_compute_pipeline(
                layout="auto",
                compute={"module": self.shader, "entry_point": "test", "constants": constants},
            )
        p = self.pipelines[key]
        resources = {**self.resources, 12: self.scenes[rim]}
        group = self.dev.create_bind_group(
            layout=p.get_bind_group_layout(0),
            entries=[{"binding": k, "resource": v} for k, v in resources.items()],
        )
        self.dev.queue.write_buffer(self.cfg, 0, np.array([time, *face, *weather, 0.], "f"))
        enc = self.dev.create_command_encoder()
        cs = enc.begin_compute_pass()
        cs.set_pipeline(p)
        cs.set_bind_group(0, group)
        cs.dispatch_workgroups(OPENING // 8, OPENING // 8)
        cs.end()
        self.dev.queue.submit([enc.finish()])
        rgba = np.frombuffer(self.dev.queue.read_buffer(self.out), "f").reshape(OPENING, OPENING, 4)
        self.assertTrue(np.isfinite(rgba).all())
        # A pass with no bend may rely on hardware blending rather than
        # precomposing the scene. Compare the actual displayed green channel.
        alpha = rgba[..., 3]
        self.assertTrue(((alpha >= 0.) & (alpha <= 1.)).all())
        return rgba[..., 1] * alpha + self.background / 255. * (1. - alpha)

    def test_distortion_inside_the_window(self):
        for name, face in (EXITS | OUTSIDE).items():
            with self.subTest(face=name):
                moved = abs(self.draw(face) - self.draw(face, time=4.06)) > .18
                self.assertGreater(moved[:, :OPENING // 2].mean(), .01)
                if name in EXITS:
                    self.assertGreater(moved[:, OPENING // 2:].mean(), .01)

    def test_controls(self):
        for name, face in EXITS.items():
            with self.subTest(face=name):
                frozen = self.draw(face, wave_speed=0.)
                later = self.draw(face, time=4.06, wave_speed=0.)
                np.testing.assert_allclose(frozen, later, atol=1e-6)
                flat = self.draw(face, water_bend=0.)
                np.testing.assert_array_equal(flat > .4, self.background > 128)

    def test_bending_without_ripples(self):
        # Even when the slope field is flat, off-axis rays inside the opening
        # should move the checkerboard relative to a straight-through view.
        for name, face in EXITS.items():
            with self.subTest(face=name):
                smooth = self.draw(face, wave_scale=0.)
                moved = (smooth > .4) != (self.background > 128)
                self.assertGreater(moved.mean(), .01)

    def test_rain_on_top_surface_only(self):
        # With ordinary waves off, the transmitted checkerboard should move
        # only on the upper surface, from either side and in exposed rain.
        for name, face in (EXITS | OUTSIDE).items():
            with self.subTest(face=name):
                def difference(time, weather):
                    args = dict(weather=weather, wave_scale=0., time=time)
                    return abs(self.draw(face, rain_ripples=1., **args)
                               - self.draw(face, rain_ripples=0., **args))

                # Rain is sparse. A single frame may have no impacts above
                # the left half of this small opening, where the bed is visible.
                wet = np.maximum.reduce([difference(t, (1., 1., 1.)) for t in (3.125, 3.75, 4.3)])
                if name in ("overhead", "surface"):
                    self.assertGreater((wet > .1).mean(), .001)
                else:
                    np.testing.assert_allclose(wet, 0., atol=1e-6)
                for weather in ((1., 1., .8), (1., 2., 1.), (0., 1., 1.)):
                    np.testing.assert_allclose(difference(4.3, weather), 0., atol=1e-6)

    def test_foreground_rim_never_enters_the_opening(self):
        for name, face in (EXITS | OUTSIDE).items():
            with self.subTest(face=name):
                red = self.draw(face, water_bend=2.)
                cyan = self.draw(face, water_bend=2., rim=1)
                np.testing.assert_allclose(red, cyan, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
