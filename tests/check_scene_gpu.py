"""Controlled receiver and celestial-light regressions with the packaged WGSL."""

import unittest
from io import BytesIO
from zipfile import ZipFile

import build
import numpy as np
import wgpu
from check_pipeline_gpu import PRE, unpack
from PIL import Image


def sky_tests(dev, sky, textures):
    def tex(key):
        data = np.array(Image.open(BytesIO(textures[key])).convert("RGBA"), dtype=np.uint8)
        h, w, _ = data.shape
        obj = dev.create_texture(
            size=(w, h, 1),
            format="rgba8unorm",
            usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.COPY_DST,
        )
        dev.queue.write_texture(
            {"texture": obj}, data, {"bytes_per_row": 4 * w, "rows_per_image": h}, (w, h, 1)
        )
        return obj.create_view()

    # 0 disables only the stars for the moon occlusion control.
    src = (
        PRE
        + sky.replace("sl_stars(d) * night", "sl_stars(d) * stars * night")
        + """
    @group(0) @binding(0) var<storage,read_write> output:array<u32>;
    override stars:f32=1.0;
    override degrees:f32=90.0;

    override rain:f32=0.;
    override phase:u32=0u;
    @compute @workgroup_size(8,8)
    fn test(@builtin(global_invocation_id) id:vec3u) {
        let a=radians(degrees); let tilt=radians(15.);
        let y=(f32(id.y)+.5)/512.;
        let az=(f32(id.x)+.5)/1024.*6.28318530718;
        let b=sqrt(1.-y*y);
        let d=vec3f(b*cos(az),y,b*sin(az));
        frame.camera_position=vec3f(128.,64.,-96.);
        frame.rain=rain; frame.time=123.; frame.moon_phase=phase;
        frame.sun_direction=vec3f(-sin(a),cos(a)*cos(tilt),cos(a)*sin(tilt));
        frame.moon_direction=-frame.sun_direction;
        frame.light_direction=select(frame.sun_direction,frame.moon_direction,frame.sun_direction.y<0.);
        let c=sky(SkyInput(d,vec4f(.3,.2,.1,1.)));
        let s=pow(max(vec3f(0.),c.rgb),vec3f(1./2.2));
        output[id.x+id.y*1024u]=pack4x8unorm(vec4f(s,1.));
    }
    """
    )
    mod = dev.create_shader_module(code=src)
    out = dev.create_buffer(
        size=1024 * 512 * 4, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC
    )
    smp = dev.create_sampler(
        mag_filter="linear", min_filter="linear", address_mode_u="repeat", address_mode_v="repeat"
    )
    bind = {0: {"buffer": out}, 4: tex("field"), 5: smp, 6: tex("extent"), 7: smp}

    def draw(degrees, **overrides):
        p = dev.create_compute_pipeline(
            layout="auto",
            compute={
                "module": mod,
                "entry_point": "test",
                "constants": dict(degrees=degrees, **overrides),
            },
        )
        g = dev.create_bind_group(
            layout=p.get_bind_group_layout(0),
            entries=[{"binding": i, "resource": v} for i, v in bind.items()],
        )
        e = dev.create_command_encoder()
        c = e.begin_compute_pass()
        c.set_pipeline(p)
        c.set_bind_group(0, g)
        c.dispatch_workgroups(128, 64, 1)
        c.end()
        dev.queue.submit([e.finish()])
        return (
            np.frombuffer(dev.queue.read_buffer(out), np.uint8)
            .reshape(512, 1024, 4)[:, :, :3]
            .astype(int)
        )

    for time in (90.0, 270.0):
        for rain in (0.0, 1.0):
            before = draw(time - 0.001, rain=rain)
            after = draw(time + 0.001, rain=rain)
            yield time, rain, int(np.max(abs(before - after)))
    # Compare a star-free sky against the new moon. Use the inner 80%
    # of its squared radius so the anti-aliased edge is not sampled.
    y, x = np.mgrid[0:512, 0:1024]
    y = (y + 0.5) / 512
    az = (x + 0.5) / 1024 * 2 * np.pi
    tilt = np.radians(15.0)
    mu = np.cos(tilt) * y + np.sin(tilt) * np.sin(az) * np.sqrt(1 - y * y)
    disk = mu > np.sqrt(1 - 0.8 / (20.4**2))
    first = draw(180.0, phase=4, cloud_amount=0.0)
    second = draw(180.0, phase=4, cloud_amount=0.0, stars=0.0)
    dif = abs(first[disk] - second[disk]).max(axis=1)
    yield 180.0, 0.0, int(dif.max())
    if abs(first - second).max() < 10 or not disk.any():
        raise AssertionError("The test needs both a moon and a visible star field")


def dry_terrain(stages):
    """Use the packaged material with a controlled shadow map and no scene bindings."""
    # Exclude the water and rain texture branches (no scene bindings in this compute test).
    mat = stages["material"].replace("sl_drop(input)", "vec4f(input.albedo.rgb, 0.)")
    mat = mat[: mat.index("    if input.fluid == 1u && sky_sheen")] + mat[mat.index("    let lit = drop.rgb") :]
    # This fixture compares untextured dry receivers under identical light.
    glass = "sl_glass_tint(input.position, sun)"
    assert mat.count(glass) == 1
    mat = mat.replace(glass, "vec3f(1.0)")
    cmp = "textureSampleCompareLevel(shadow_map, shadow_sampler, q.xy, q.z)"
    assert mat.count(cmp) == 1
    return PRE + "var<private> test_shadow_sample:f32;\n" + mat.replace(cmp, "test_shadow_sample")


def receiver_tests(dev, stages, strength, stage=0.):
    # Compare both entry points under identical lighting.
    ent = stages["entity"]
    src = (
        dry_terrain(stages) + "\n" + ent[ent.index("fn entity(") :]
        + """
    @group(0) @binding(0) var<storage,read_write> colors:array<vec4f>;
    @compute @workgroup_size(1)
    fn test(@builtin(global_invocation_id) id:vec3u){
        let i=id.x;
        frame.has_shadow=1u;frame.sun_direction=vec3f(0.,1.,0.);
        frame.light_direction=frame.sun_direction;
        frame.shadow_distance=64.;frame.shadow_center_texel=1./32.;frame.shadow_resolution=1536.;
        test_shadow_sample=select(1.,0.,i==0u);frame.eye_in=select(0u,1u,i==2u||i==4u);
        let sky=select(1.,0.,i==3u || i==4u);
        let lm=select(.5,.05,sky==0.);
        if i==5u {frame.has_shadow=0u;}
        if i==6u {frame.rain=1.;}
        var m:MaterialInput;
        m.position=vec3f(0.,0.,3.);m.normal=vec3f(0.,1.,0.);
        m.albedo=vec4f(.8,.8,.8,1.);m.light=vec2f(0.,sky);
        m.lightmap=vec3f(lm);m.shaded_tint=vec4f(1.);m.lit_tint=vec3f(lm);
        // Same dim lightmap behind an open window, behind a bar and
        // in a sealed cave with a nearby lamp. Include a back face.
        if i==10u || i==11u {
            m.light.y=1./15.;m.lightmap=vec3f(.05);m.lit_tint=m.lightmap;
            test_shadow_sample=select(1.,0.,i==11u);
        }
        if i==12u {m.light=vec2f(1.,0.);}
        if i==13u {m.normal=vec3f(0.,-1.,0.);}
        if i>=14u {
            m.albedo=vec4f(.25,.25,.25,1.);
            m.light.x=select(0.,.8,i%2u==1u);
            m.lightmap=vec3f(1.);m.lit_tint=m.lightmap;
            test_shadow_sample=select(1.,0.,i>=16u);
        }
        var e:EntityInput;
        e.position=m.position;e.normal=m.normal;e.albedo=m.albedo;
        e.light=m.light;e.lightmap=m.lightmap;e.tint=vec4f(1.);e.shade=1.;e.kind=1u;
        e.translucent=i==7u;
        e.full_light=i==8u;
        // A chroma-aware receiver also reads G and B for the red output.
        // Match the complete entity overlay on the terrain comparison swatch.
        if i==9u {
            e.overlay=vec4f(.3,.4,.2,.5);
            let tint=mix(pow(m.albedo.rgb,vec3f(1./2.2)),pow(e.overlay.rgb,vec3f(1./2.2)),e.overlay.a);
            m.albedo=vec4f(pow(tint,vec3f(2.2)),1.);
        }
        let block=entity(e).color.r;
        e.kind=0u;
        let surface=material(m).color;
        colors[i]=vec4f(surface.r,block,entity(e).color.r,surface.a);
    }
    """
    )
    mod = dev.create_shader_module(code=src)
    p = dev.create_compute_pipeline(
        layout="auto",
        compute={"module": mod, "entry_point": "test", "constants": {"direct_sun": strength, "daylight_stage": stage}},
    )
    count = 18
    out = dev.create_buffer(size=16 * count, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
    g = dev.create_bind_group(
        layout=p.get_bind_group_layout(0), entries=[{"binding": 0, "resource": {"buffer": out}}]
    )
    enc = dev.create_command_encoder()
    cs = enc.begin_compute_pass()
    cs.set_pipeline(p)
    cs.set_bind_group(0, g)
    cs.dispatch_workgroups(count)
    cs.end()
    dev.queue.submit([enc.finish()])
    rgb = np.frombuffer(dev.queue.read_buffer(out), dtype="f").reshape((count, 4))
    return rgb


class SceneLighting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = wgpu.gpu.request_adapter_sync().request_device_sync()
        blob = next(iter(build.build().values()))
        _, cls.stages = unpack(blob, compute=True)
        with ZipFile(BytesIO(blob)) as z:
            cls.textures = {k: z.read(k + ".png") for k in ("extent", "field")}

    def test_twilight_and_new_moon(self):
        for time, rain, difference in sky_tests(self.dev, self.stages["sky"], self.textures):
            with self.subTest(sun_angle=time, rain=rain):
                self.assertLessEqual(difference, 0 if time == 180 else 4)

    def test_windows_sealed_caves_and_back_faces(self):
        off = receiver_tests(self.dev, self.stages, 0.)
        on = receiver_tests(self.dev, self.stages, 1.)
        # Terrain, block entities, entities and alpha stay unchanged
        # in closed areas, under a bar and on the back of a solid.
        keep = [3, 4, 11, 12, 13]
        np.testing.assert_allclose(on[keep], off[keep], atol=1e-5)
        # At level one the original directional shade attenuates the
        # ambient term. The whole direct term still reaches the gap.
        ambient = .04 * (1 - .31/15)
        np.testing.assert_allclose(on[10, :3], ambient + (.84*.8 - .6*ambient), atol=1e-5)
        np.testing.assert_allclose(on[11, :3], ambient, atol=1e-5)
        np.testing.assert_allclose(on[12, :3], .4, atol=1e-5)
        np.testing.assert_allclose(on[:, 3], 1., atol=1e-5)

    def test_same_shadow_and_light_on_opaque_receivers(self):
        for strength in (1.0, 0.0):
            values = receiver_tests(self.dev, self.stages, strength)
            # Red channels of terrain, block entity and ordinary entity.
            direct = 0.832 if strength else 0.4
            dark_sky = 0.04
            for row, expected in zip(values, (0.2, direct, direct, dark_sky, dark_sky, 0.4, 0.4)):
                np.testing.assert_allclose(row[:3], expected, atol=0.00001)
            # Blended and full-light layers are not relit.
            np.testing.assert_allclose(values[7:9, 1:3], 0.4, atol=0.00001)
            # Hurt overlays are applied in display space before lighting.
            np.testing.assert_allclose(values[9, 1:3], values[9, 0], atol=0.00001)
