"""Exercise terrain rain through the packaged material with a synthetic block sprite."""

import unittest
from io import BytesIO
from zipfile import ZipFile

import build
import numpy as np
import wgpu
from check_pipeline_gpu import PRE, inactive_glass, unpack
from PIL import Image


SIZE = 256
PROBE = """
@group(0) @binding(0) var<storage,read_write> pixels:array<vec4f>;
override test_light:f32 = 0.7;
override test_u:f32 = -1.;
struct Case {
    weather:vec4f, // rain, precipitation, skylight, time
    block:vec4f,   // material, normal.y, translucent, emission
    camera:vec4f,  // distance, eye_in, dimension, fluid
    sprite:vec4f,  // solid colour, mirrored U, alpha, world-space surface height
}
@group(0) @binding(1) var<uniform> c:Case;
@group(0) @binding(19) var sprite:texture_2d<f32>;

fn block_texture_size() -> vec2f { return vec2f(textureDimensions(sprite)); }
fn block_texture_level(uv:vec2f, level:f32) -> vec4f {
    if c.sprite.x > 0. { return vec4f(.31,.24,.17,c.sprite.z); }
    let u = select(uv.x, 1. - uv.x, c.sprite.y > 0.);
    // Sample one clamped sprite, unlike the repeating wave field.
    return vec4f(textureSampleLevel(sprite, sl_rain_map_sampler, vec2f(u,uv.y), level).rgb, c.sprite.z);
}

@compute @workgroup_size(8,8)
fn probe(@builtin(global_invocation_id) id:vec3u) {
    frame.rain = c.weather.x;
    frame.precipitation = u32(c.weather.y);
    frame.sun_direction = vec3f(0.,1.,0.);
    frame.moon_direction = -frame.sun_direction;
    frame.light_direction = frame.sun_direction;
    frame.eye_in = u32(c.camera.y);
    frame.dimension = i32(c.camera.z);
    frame.time = c.weather.w;
    frame.fog_environment.x = -1.;
    frame.fog_render.y = 512.;
    frame.resolution = vec2f(1920.,1080.);
    frame.projection[1].y = 1.428148;
    frame.eye_light_smooth.y = 1.;
    // One point per texel across a 16 x 16 block patch, at fixed incidence.
    let xz = (vec2f(id.xy) + vec2f(.125,.25)) / 16. + vec2f(-11.,37.);
    var m:MaterialInput;
    m.position = vec3f(0.,-.6,-.8) * c.camera.x;
    frame.camera_position = vec3f(xz.x,c.sprite.w,xz.y) - m.position;
    m.normal = vec3f(0.,c.block.y,1.-abs(c.block.y));
    let sign_u = select(1., -1., c.sprite.y > 0.);
    m.tangent = vec4f(sign_u,0.,0.,-sign_u);
    m.uv = fract(vec2f(sign_u * xz.x, xz.y));
    if test_u >= 0. { m.uv.x = test_u; }
    m.material = u32(c.block.x);
    m.translucent = c.block.z > 0.;
    m.emission = c.block.w;
    m.fluid = u32(c.camera.w);
    m.screen = vec2f(.5);
    // Preserve nearest filtering for the original texel.
    m.albedo = block_texture_level((min(floor(m.uv * 16.), vec2f(15.)) + .5) / 16., 0.);
    m.shaded_tint = vec4f(1.);
    m.light = vec2f(.1,c.weather.z);
    m.lightmap = vec3f(test_light);
    m.lit_tint = m.lightmap;
    pixels[id.x + id.y*256u] = material(m).color;
}
"""


class TerrainDrops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.dev = wgpu.gpu.request_adapter_sync().request_device_sync()
        gl = d.adapter.info["backend_type"] in ("OpenGL", "OpenGLES")
        blob = next(iter(build.build(opengl=gl).values()))
        _, stages = unpack(blob, compute=True)
        src = PRE.split("// DROPS ATLAS STUB")[0] + stages["material"] + PROBE
        cls.shader = d.create_shader_module(code=src)
        cls.out = d.create_buffer(size=16 * SIZE**2, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
        cls.cfg = d.create_buffer(size=64, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
        depth = d.create_texture(size=(1, 1, 1), format="depth32float",
                                 usage=wgpu.TextureUsage.TEXTURE_BINDING).create_view()
        repeat = d.create_sampler(min_filter="linear", mag_filter="linear",
                                  address_mode_u="repeat", address_mode_v="repeat")

        def upload(data):
            h, w, _ = data.shape
            tex = d.create_texture(size=(w, h, 1), format="rgba8unorm",
                                   usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.COPY_DST)
            d.queue.write_texture({"texture": tex}, data, {"bytes_per_row": 4*w}, (w, h, 1))
            return tex.create_view()

        res = {0: {"buffer": cls.out}, 1: {"buffer": cls.cfg},
               2: depth, 3: d.create_sampler(compare="less"), 5: repeat, 10: repeat,
               11: depth, 14: d.create_sampler(min_filter="linear", mag_filter="linear"),
               19: upload(np.random.default_rng(48).integers(35, 185, (16, 16, 4), dtype=np.uint8))}
        with ZipFile(BytesIO(blob)) as z:
            for slot, name in [(4, "field.png"), (9, "wave_mip.png"), (13, "rain.png")]:
                res[slot] = upload(np.array(Image.open(BytesIO(z.read(name))).convert("RGBA")))
        res[12] = res[4]
        res.update(inactive_glass(depth, res[4]))
        cls.entries = [{"binding": k, "resource": v} for k, v in res.items()]
        cls.pipelines = {}

    def draw(self, block=0, *, rain=1., kind=1, sky=1., time=3.125, normal=1., translucent=False,
             emission=0., dist=3., eye=0, dimension=0, fluid=0, solid=False, mirrored=False,
             alpha=1., height=64., **settings):
        d = self.dev
        key = tuple(sorted(settings.items()))
        if key not in self.pipelines:
            pipe = d.create_compute_pipeline(layout="auto", compute={
                "module": self.shader, "entry_point": "probe", "constants": settings,
            })
            group = d.create_bind_group(layout=pipe.get_bind_group_layout(0), entries=self.entries)
            self.pipelines[key] = pipe, group
        pipe, group = self.pipelines[key]
        params = [rain, kind, sky, time, block, normal, translucent, emission,
                  dist, eye, dimension, fluid, solid, mirrored, alpha, height]
        d.queue.write_buffer(self.cfg, 0, np.array(params, "f"))
        enc = d.create_command_encoder()
        cs = enc.begin_compute_pass()
        cs.set_pipeline(pipe)
        cs.set_bind_group(0, group)
        cs.dispatch_workgroups(SIZE // 8, SIZE // 8)
        cs.end()
        d.queue.submit([enc.finish()])
        rgba = np.frombuffer(d.queue.read_buffer(self.out), "f").reshape(SIZE, SIZE, 4)
        self.assertTrue(np.isfinite(rgba).all())
        np.testing.assert_allclose(rgba[..., 3], alpha, atol=1e-6)
        return rgba[..., :3]

    def test_gates(self):
        for case in (dict(rain=0.), dict(kind=0), dict(kind=2), dict(sky=.87), dict(eye=1),
                     dict(dimension=-1), dict(normal=0.), dict(normal=-1.), dict(fluid=2),
                     dict(translucent=True, alpha=.65), dict(dist=8.), dict(dist=16.),
                     dict(fluid=1, sky_sheen=False), dict(sky=.9)):
            with self.subTest(case=case):
                np.testing.assert_allclose(self.draw(**case), self.draw(ground_drops=False, **case), atol=1e-6)
        np.testing.assert_allclose(self.draw(rain_ripples=0.), self.draw(ground_drops=False), atol=1e-6)

    def test_local_refraction(self):
        for block in range(6):
            with self.subTest(block=block):
                base = self.draw(block, ground_drops=False)
                bent = self.draw(block, drop_glint=False)
                changed = np.max(abs(bent - base), axis=2) > 1e-5
                self.assertTrue(changed.any() and not changed.all())
        self.draw(alpha=.81)

    def test_same_field_across_sprites_and_heights(self):
        # Freeze the texture, time, incidence and lighting. Only the sprite
        # ID or absolute elevation changes. ID 0 includes unregistered logs.
        ref = self.draw()
        base = self.draw(ground_drops=False)
        self.assertGreater(abs(ref - base).max(), 1e-5)
        for block in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 255):
            with self.subTest(block=block):
                np.testing.assert_allclose(self.draw(block), ref, atol=1e-6)
        for height in (64.9375, 64.5, 64.0625, 64.375, -7.5):
            with self.subTest(height=height):
                np.testing.assert_allclose(self.draw(height=height), ref, atol=1e-6)

    def test_opaque_light_sources_also_receive_drops(self):
        wet = self.draw(emission=1.)
        dry = self.draw(emission=1., ground_drops=False)
        self.assertGreater(abs(wet - dry).max(), 1e-5)

    def test_glowing_veins_follow_displaced_texels(self):
        # In dim light, strongly coloured iron texels use 0.72 * albedo.
        # A stale emission mask would pin those texels to their dry position.
        args = dict(block=1, test_light=.01, drop_glint=False)
        wet = self.draw(**args, ore_glow=False) / .01
        dry = self.draw(**args, ore_glow=False, ground_drops=False) / .01
        lit = self.draw(**args, ore_glow=True)
        chroma = (wet.max(axis=2) - wet.min(axis=2)) / np.maximum(.055, wet.max(axis=2))
        moving = (chroma > .34) & (np.max(abs(wet - dry), axis=2) > .025)
        self.assertTrue(moving.any())
        np.testing.assert_allclose(lit[moving], .72 * wet[moving], atol=2e-5)

    def test_transient_impacts(self):
        base = self.draw(ground_drops=False)
        now = self.draw()
        later = self.draw(time=4.)
        self.assertGreater(abs(now - self.draw(rain_density=.5)).max(), 1e-5)
        # Both newly hit and newly quiet pixels must exist.
        active = np.max(abs(now - base), axis=2) > 1e-5
        after = np.max(abs(later - base), axis=2) > 1e-5
        self.assertTrue((active & ~after).any() and (~active & after).any())

    def test_uniform_surface(self):
        base = self.draw(solid=True, ground_drops=False)
        np.testing.assert_allclose(self.draw(solid=True, drop_glint=False), base, atol=1e-6)
        changed = np.max(abs(self.draw(solid=True, drop_glint=True) - base), axis=2) > 1e-5
        self.assertTrue(changed.any() and not changed.all())

    def test_mirrored_sprite(self):
        # An identical world texture mapped with the opposite U direction must
        # still deform the same way. This also checks tangent handedness.
        np.testing.assert_allclose(self.draw(drop_glint=False),
                                   self.draw(drop_glint=False, mirrored=True), atol=2e-5)

    def test_exact_tile_end_keeps_last_column(self):
        # The right edge of a tile is the left edge of its mirror.
        ref = self.draw(test_u=0., mirrored=True, drop_glint=False)
        dry = self.draw(test_u=0., mirrored=True, ground_drops=False)
        self.assertGreater(abs(ref - dry).max(), 1e-5)
        for u in (1., 2.):
            with self.subTest(u=u):
                np.testing.assert_allclose(self.draw(test_u=u, drop_glint=False), ref, atol=2e-5)
