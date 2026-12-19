// Both sides of the interface use the same standing waves and scene snapshot.

override wave_scale: f32 = 0.90;
override wave_size: f32 = 1.60;
override wave_filter: f32 = 1.00;
override wave_speed: f32 = 1.00;

// Filter widths in texels of the 512-wide base wave field. The reflection
// and transmission paths share samples but can cross these bands separately.
const SL_DETAIL_END = 2.55;
const SL_COARSE_END = 8.4;
const SL_SWELL_START = 7.6;
const SL_BASE_END = 47.0;

fn sl_footprint(dist: f32, eye_height: f32) -> f32 {
    // On a nearly horizontal surface, one pixel spans approximately
    // 2 * distance / (projection_y * height * cos(incidence)) blocks.
    // Use this analytic extent inside the divergent water branch.
    let focal = max(1.0, abs(frame.projection[1].y) * frame.resolution.y);
    return wave_filter * (2.0 * 512.0 * 0.048) * dist * dist
         / (wave_size * focal * max(0.001, eye_height));
}

// One set of wave samples supplies the optical slope and the gentler screen-space
// warp. Keep the existing warp on both sides of the water.
struct SlSlopes {
    specular: vec2<f32>,
    bend: vec2<f32>,
}

// Both widths use the same samples. The low-frequency channels in ZW
// were encoded at twice the gain of XY.
fn sl_wave_band(high: vec2<f32>, low: vec4<f32>, footprint: f32) -> vec2<f32> {
    let smooth_slope = mix(low.xy, 0.5 * low.zw, smoothstep(SL_SWELL_START, 20.0, footprint));
    let coarser = smooth_slope * (1.0 - smoothstep(18.0, SL_BASE_END, footprint));
    return mix(high, coarser, smoothstep(SL_DETAIL_END, SL_COARSE_END, footprint));
}

// Four fixed slope maps, two pairs of standing modes with independent periods.
// Time affects only the weights. No texture coordinates travel with the clock.
// Integer cycles per hour also at every 0.1 speed increment.
fn sl_slopes(xz: vec2<f32>, dist: f32, footprint: f32, spec_width: f32) -> SlSlopes {
    // Both base bands vanish here. Air-side reflections share a broader band.
    if wave_scale == 0.0 || footprint >= SL_BASE_END { return SlSlopes(); }
    let base = xz / wave_size;
    let p = base * 0.048;
    let phase = fract((frame.time * (wave_speed / 3600.0)) * vec2<f32>(730.0, 1260.0));
    let a = phase * 6.28318531 + vec2<f32>(0.28, 1.17);
    let s = sin(a);
    let c = cos(a);
    // The warp width is always the smaller or equal one.
    var low = vec4<f32>(0.0);
    var coarse = vec2<f32>(0.0);
    if footprint < SL_COARSE_END {
        let h0 = textureSampleLevel(sl_field, sl_field_sampler, p, 0.0).rg - 0.5;
        let h1 = textureSampleLevel(sl_field, sl_field_sampler, p + vec2<f32>(0.372, 0.511), 0.0).rg - 0.5;
        coarse = c.x * h0 + s.x * h1;
    }
    if spec_width > SL_DETAIL_END {
        let t0 = textureSampleLevel(sl_wave_mip, sl_wave_mip_sampler, p, 0.0) - 0.5;
        let t1 = textureSampleLevel(sl_wave_mip, sl_wave_mip_sampler, p + vec2<f32>(0.372, 0.511), 0.0) - 0.5;
        low = c.x * t0 + s.x * t1;
    }
    var detail = vec2<f32>(0.0);
    if dist < 28.0 && footprint < SL_DETAIL_END {
        let x = vec2<f32>(0.689, -0.725);
        let y = vec2<f32>(0.725, 0.689);
        let q = vec2<f32>(dot(base, x), dot(base, y)) * 0.115;
        let h2 = textureSampleLevel(sl_field, sl_field_sampler, q, 0.0).rg - 0.5;
        let h3 = textureSampleLevel(sl_field, sl_field_sampler, q + vec2<f32>(0.217, 0.649), 0.0).rg - 0.5;
        let b = c.y * h2 + s.y * h3;
        detail = (x * b.x + y * b.y) * (0.103 * (1.0 - smoothstep(5.0, 28.0, dist)) / (1.0 + dist * 0.112));
    }
    let optical = sl_wave_band(coarse, low, spec_width) * 0.230
                + detail * (1.0 - smoothstep(0.88, SL_DETAIL_END, spec_width));
    let bend = sl_wave_band(coarse, low, footprint) * (0.230 / (1.0 + dist * 0.032))
             + detail * (1.0 - smoothstep(0.88, SL_DETAIL_END, footprint));
    return SlSlopes(optical * wave_scale, bend * wave_scale);
}

// World-anchored tangents on a water wall or bottom. Use the same outward
// normal on both sides so crossing a sheet does not mirror the wave field.
struct SlFaceWaves {
    optical: vec3<f32>,
    bend: vec3<f32>,
}

fn sl_face_waves(p: vec3<f32>, n: vec3<f32>, dist: f32) -> SlFaceWaves {
    let axis = select(vec3<f32>(0., 1., 0.), vec3<f32>(0., 0., 1.), abs(n.y) > 0.5);
    let u = normalize(cross(axis, n));
    let v = cross(n, u);
    let world = p + frame.camera_position;
    let coord = vec2<f32>(dot(world, u), dot(world, v));
    let pixel = sl_footprint(dist, abs(dot(p, n)));
    let waves = sl_slopes(coord, dist, pixel, pixel);
    return SlFaceWaves(normalize(n + u * waves.specular.x + v * waves.specular.y),
                       u * waves.bend.x + v * waves.bend.y);
}

override water_bend: f32 = 1.00;

// Only the transparent pass has a full-size opaque-scene snapshot.
fn sl_opaque_ready(translucent: bool, dims: vec2<u32>) -> bool {
    return translucent && all(dims > vec2<u32>(1u)) && all(dims == vec2<u32>(frame.resolution))
        && all(textureDimensions(opaque_color) == dims);
}

fn sl_depth(px: vec2<i32>) -> f32 {
    return textureLoad(opaque_depth, px, 0);
}

fn sl_scene(px: vec2<i32>) -> vec3<f32> {
    return textureLoad(opaque_color, px, 0).rgb;
}

fn sl_pixel(uv: vec2<f32>, size: vec2<f32>) -> vec2<i32> {
    return vec2<i32>(clamp(uv * size, vec2<f32>(0.0), size - 1.0));
}

fn sl_room(uv: vec2<f32>) -> f32 {
    let e = min(uv, 1.0 - uv);
    return min(e.x, e.y);
}
