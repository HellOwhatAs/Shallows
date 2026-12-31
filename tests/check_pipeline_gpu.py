"""Compile the actual, assembled .hshader stages and create render pipelines.

Uses wgpu-native with a minimal Horizon API 0.2 interface including dynamic lights. This checks WGSL
and backend translation. Horizon's bind layouts and render passes are not emulated.
Run via python -m unittest discover -s tests -p 'check_*gpu.py' -v
"""

from __future__ import annotations

import re
import struct
import tomllib
import unittest
from io import BytesIO
from zipfile import ZipFile

import build
import wgpu


def unpack(blob, *, compute=False):
    with ZipFile(BytesIO(blob)) as z:
        cfg = tomllib.loads(z.read(build.MANIFEST).decode())
        stages = {
            k: "\n".join(z.read(f).decode() for f in build.stage_paths(cfg, k)) for k in build.STAGES
        }
        if compute:
            # Compute probes have no fragment quads. Use the terrain probe's
            # planar grid (one texel per step, with optional mirrored U).
            # Leave tangent reconstruction and mip selection in the pack.
            gradients = {
                "dpdx(input.uv)": "vec2f(input.tangent.x, 0.) / 16.",
                "dpdy(input.uv)": "vec2f(0., 1.) / 16.",
                "dpdx(p)": "vec3f(1., 0., 0.) / 16.",
                "dpdy(p)": "vec3f(0., 0., 1.) / 16.",
            }
            for expr, value in gradients.items():
                stages["material"] = stages["material"].replace(expr, value)
        return cfg, stages


# The test uses the names and types read by this pack. It is not Horizon's
# bind group layout. Its stub camera does not represent an in-game scene.
PRE = """
struct Frame {
    shadow_view_proj: mat4x4f, jitter: vec2f, brightness: f32, far: f32, resolution: vec2f,
    projection: mat4x4f, view: mat4x4f, projection_inverse: mat4x4f, view_inverse: mat4x4f,
    dimension: i32, eye_in: u32, has_shadow: u32, shadow_distance: f32, shadow_center_texel: f32,
    shadow_resolution: f32, dynamic_lights: array<vec4f, 16>, dynamic_light_count: u32,
    light_direction: vec3f, sun_direction: vec3f, moon_direction: vec3f, moon_phase: u32,
    camera_position: vec3f, time: f32, fog_color: vec3f, fog_environment: vec4f, fog_render: vec4f,
    eye_light_smooth: vec2f, rain: f32, thunder: f32, night_vision: f32, blindness: f32, darkness: f32,
    precipitation: u32,
}
var<private> frame: Frame;
struct WeatherInput { color: vec4f, light: vec2f, position: vec3f, snow: bool }
struct SkyInput { direction: vec3f, color: vec4f }
struct Surface { color: vec4f }
struct MaterialInput {
    albedo: vec4f, lit_tint: vec3f, normal: vec3f, position: vec3f, screen: vec2f,
    light: vec2f, lightmap: vec3f, emission: f32, material: u32, translucent: bool,
    fluid: u32, tint: vec4f, shaded_tint: vec4f, uv: vec2f, tangent: vec4f,
}
struct EntityInput {
    albedo: vec4f, tint: vec4f, shade: f32, overlay: vec4f, lightmap: vec3f, colored_light: vec3f,
    kind: u32, full_light: bool, translucent: bool, screen: vec2f, position: vec3f,
    normal: vec3f, light: vec2f,
}
fn shadow_position(p: vec3f) -> vec3f {
    let q = vec2f(p.x, -p.y) / 64.;
    return vec3f(.5 + .5*q / (.375 + .625 * length(q)), .5 - p.z/512.);
}
fn vanilla_fog(p: vec3f) -> f32 { return smoothstep(39., 108., length(p)); }
@group(0) @binding(2) var shadow_map: texture_depth_2d;
@group(0) @binding(3) var shadow_sampler: sampler_comparison;
@group(0) @binding(4) var sl_field: texture_2d<f32>;
@group(0) @binding(5) var sl_field_sampler: sampler;
@group(0) @binding(6) var sl_extent: texture_2d<f32>;
@group(0) @binding(7) var sl_extent_sampler: sampler;
@group(0) @binding(9) var sl_wave_mip: texture_2d<f32>;
@group(0) @binding(10) var sl_wave_mip_sampler: sampler;
@group(0) @binding(11) var opaque_depth: texture_depth_2d;
@group(0) @binding(12) var opaque_color: texture_2d<f32>;
@group(0) @binding(13) var sl_rain_map: texture_2d<f32>;
@group(0) @binding(14) var sl_rain_map_sampler: sampler;
@group(0) @binding(15) var shadow_map_translucent: texture_depth_2d;
@group(0) @binding(16) var shadow_color: texture_2d<f32>;
// DROPS ATLAS STUB
// Real terrain supplies these sprite-local functions. The dedicated rain tests
// use a patterned surface and matching albedo in place of the constant sprite.
fn block_texture_level(uv: vec2f, level: f32) -> vec4f { return vec4f(0.5,0.5,0.5,1.0); }
fn block_texture_size() -> vec2f { return vec2f(16.0); }
"""
VS = """@vertex fn vs(@builtin(vertex_index) i:u32) -> @builtin(position) vec4f {
    return vec4f(select(-1.,3.,i==1u),select(-1.,3.,i==2u),0.,1.);
}"""
FS = {
    "weather": "return weather(WeatherInput(p, p.xy, p.xyz, p.x > 2.));",
    "sky": "return sky(SkyInput(normalize(p.xyz),vec4f(.4)));",
    "entity": """var m:EntityInput;
       m.kind=u32(p.x)%2u; m.position=p.xyz; m.normal=normalize(p.xyz);
       m.albedo=p; m.tint=p; m.shade=p.z; m.light=p.xy; m.lightmap=p.xyz;
       return entity(m).color;""",
    "material": """var m:MaterialInput;
       m.albedo=p; m.light=p.xy; m.lightmap=p.xyz; m.shaded_tint=p; m.lit_tint=p.xyz;
       m.position=p.xyz-vec3f(0.,1.,0.); m.translucent=p.x>2.;
       m.fluid=u32(p.x)%2u; m.normal=vec3f(0.,select(1.,-1.,frame.eye_in==1u),0.);
       m.screen=p.xy; return material(m).color;""",
}


def inactive_glass(depth, color):
    # The auto layout requires typed shadow views even with tinting off.
    return {15: depth, 16: color}


def variants(cfg, stage, source):
    yield "default", {}
    if stage == "material":
        yield "glass_on", {"glass_sun": True}
        yield "glass_no_waves", {"glass_sun": True, "sky_sheen": False, "wave_scale": 0.0}
        yield "no_water", {"sky_sheen": False}
        yield "no_ssr", {"screen_reflection": False}
        yield "no_rain_ripples", {"rain_ripples": 0.0}
        yield "no_ground_rain", {"ground_drops": False}
        yield "refraction_only", {"drop_glint": False}
        yield "ores", {"ore_glow": True}
    if stage in ("material", "entity"):
        yield "no_shadows", {"cast_shadows": False}
        yield "shadows_only", {"direct_sun": 0.0}
    for edge in ("min", "max"):
        constants = {}
        for opt in cfg["options"]:
            key = opt["id"]
            if not re.search(r"override " + key + r"\b", source):
                continue
            if opt["type"] == "float":
                constants[key] = opt[edge]
            elif opt["type"] == "choice":
                constants[key] = 0 if edge == "min" else len(opt["values"]) - 1
        yield edge, constants


class PackedPipelines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.device = wgpu.gpu.request_adapter_sync().request_device_sync()
        cls.vertex = cls.device.create_shader_module(code=VS)
        print(cls.device.adapter.info)

    def test_actual_stages(self):
        # The GL writer rejects depth textureLoad at translation time. Validate
        # its gather build on GL. Other backends can exercise both paths.
        gl = self.device.adapter.info["backend_type"] in ("OpenGL", "OpenGLES")
        for compat in (True,) if gl else (False, True):
            packs = build.build(opengl=compat)
            baseline = None
            for name, data in packs.items():
                cfg, stages = unpack(data)
                if baseline is not None:
                    self.assertEqual(stages, baseline, name)
                    continue  # Same code, settings translation only.
                baseline = stages
                for stage, code in stages.items():
                    src = (
                        PRE.replace("var<private> frame", "@group(0) @binding(0) var<uniform> frame")
                        + code
                        + "\n@fragment fn fs(@builtin(position) p:vec4f)->@location(0) vec4f{"
                        + FS[stage]
                        + "}"
                    )
                    with self.subTest(pack=name, stage=stage):
                        fragment = self.device.create_shader_module(label=stage, code=src)
                        for label, params in variants(cfg, stage, code):
                            with self.subTest(variant=label):
                                self.device.create_render_pipeline(
                                    label=f"{name}/{stage}/{label}",
                                    layout="auto",
                                    vertex={"module": self.vertex, "entry_point": "vs"},
                                    primitive={"topology": "triangle-list"},
                                    fragment={
                                        "module": fragment,
                                        "entry_point": "fs",
                                        "targets": [{"format": "rgba8unorm"}],
                                        "constants": params,
                                    },
                                )

    def test_undeclared_wgsl_value_is_rejected(self):
        _, stages = unpack(next(iter(build.build().values())))
        broken = stages["sky"].replace("return input.color;", "return undeclared_sky_value;")
        self.assertIn("undeclared_sky_value", broken)
        with self.assertRaises(wgpu.GPUValidationError):
            self.device.create_shader_module(code=PRE + broken)

    def test_gather_depth_texel_addressing(self):
        # Decode a unique depth at each pixel, including the four corners.
        # An incorrect gather swizzle or boundary wrap fails on this small grid.
        size = (27, 17, 1)
        d = self.device
        blob = next(iter(build.build(opengl=True).values()))
        _, stages = unpack(blob)
        fn = re.search(r"fn sl_depth\(.*?\n}", stages["material"], re.DOTALL)[0]
        mod = d.create_shader_module(
            code=VS
            + """
        @fragment fn source(@builtin(position) p:vec4f) -> @builtin(frag_depth) f32 {
            return (floor(p.x) + 27.*floor(p.y)) / 512.;
        }
        struct F { resolution: vec2f }
        var<private> frame:F;
        @group(0) @binding(0) var opaque_depth:texture_depth_2d;
        @group(0) @binding(1) var sl_field_sampler:sampler;
        """
            + fn
            + """
        @fragment fn test(@builtin(position) p:vec4f) -> @location(0) vec4f {
            frame.resolution=vec2f(textureDimensions(opaque_depth));
            return vec4f(sl_depth(vec2i(p.xy)));
        }
        """
        )
        src = d.create_render_pipeline(
            layout="auto",
            vertex={"module": mod, "entry_point": "vs"},
            fragment={"module": mod, "entry_point": "source", "targets": []},
            depth_stencil={
                "format": "depth32float",
                "depth_write_enabled": True,
                "depth_compare": "always",
            },
        )
        target = d.create_render_pipeline(
            layout="auto",
            vertex={"module": mod, "entry_point": "vs"},
            fragment={"module": mod, "entry_point": "test", "targets": [{"format": "rgba16float"}]},
        )

        dep = d.create_texture(
            size=size,
            format="depth32float",
            usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.TEXTURE_BINDING,
        )
        out = d.create_texture(
            size=size,
            format="rgba16float",
            usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.COPY_SRC,
        )
        smp = d.create_sampler(
            mag_filter="linear", min_filter="linear", address_mode_u="repeat", address_mode_v="repeat"
        )
        g = d.create_bind_group(
            layout=target.get_bind_group_layout(0),
            entries=[{"binding": 0, "resource": dep.create_view()}, {"binding": 1, "resource": smp}],
        )
        enc = d.create_command_encoder()
        rp = enc.begin_render_pass(
            color_attachments=[],
            depth_stencil_attachment={
                "view": dep.create_view(),
                "depth_load_op": "clear",
                "depth_clear_value": 0.0,
                "depth_store_op": "store",
            },
        )
        rp.set_pipeline(src)
        rp.draw(3)
        rp.end()
        rp = enc.begin_render_pass(
            color_attachments=[
                {
                    "view": out.create_view(),
                    "load_op": "clear",
                    "clear_value": (0.0, 0.0, 0.0, 0.0),
                    "store_op": "store",
                    "resolve_target": None,
                }
            ]
        )
        rp.set_pipeline(target)
        rp.set_bind_group(0, g)
        rp.draw(3)
        rp.end()
        d.queue.submit([enc.finish()])
        raw = d.queue.read_texture({"texture": out}, {"bytes_per_row": size[0] * 8}, size)
        for i, (z,) in enumerate(struct.iter_unpack("<e6x", raw)):
            self.assertEqual(z, i / 512.0)
