// Sparse stars in stereographic coordinates. The moon and clouds cover them.
fn sl_stars(d: vec3<f32>) -> f32 {
    let grid = d.xz * (94.0 / (1.0 + d.y));
    let cell = floor(grid);
    var h = fract(vec3<f32>(cell.xyx) * vec3<f32>(0.1031, 0.1137, 0.0973));
    h += dot(h, h.yzx + 29.71);
    let seeds = fract((h.xxy + h.yzz) * h.zyx);
    let delta = fract(grid) - (0.16 + 0.68 * seeds.xy);
    let glow = max(0.0, 1.0 - dot(delta, delta) * 34.0);
    return glow * glow * smoothstep(0.936, 1.0, seeds.z) * 0.71;
}

// RGB is the lit or dark lunar surface. Alpha is geometric coverage, even at new moon.
fn sl_lunar_disc(d: vec3<f32>, sky_color: vec3<f32>) -> vec4<f32> {
    let m = frame.moon_direction;
    let pole = select(vec3<f32>(0.0, 0.0, 1.0), vec3<f32>(1.0, 0.0, 0.0), abs(m.z) > 0.98);
    let x_axis = normalize(cross(pole, m));
    let y_axis = cross(m, x_axis);
    let q = vec2<f32>(dot(d, x_axis), dot(d, y_axis)) * 20.4;
    let r2 = dot(q, q);
    let phase = f32(frame.moon_phase) * 0.7853981634;
    let facing = q.x * sin(phase) + sqrt(max(0.0, 1.0 - r2)) * cos(phase);
    let spots = textureSampleLevel(sl_field, sl_field_sampler, q * 0.31 + 0.27, 0.0).b;
    let stone = vec3<f32>(0.76, 0.867, 1.0) * (0.69 + 0.39 * spots);
    let lit = smoothstep(-0.04, 0.14, facing);
    let edge = 1.0 - smoothstep(0.926, 1.03, r2);
    return vec4<f32>(mix(sky_color * 0.76, stone, lit), edge);
}

fn sl_clouds(d: vec3<f32>, air: vec3<f32>, day: f32, dusk: f32, mu: f32) -> vec3<f32> {
    if !sl_cloud_visible(d.y) {
        return air;
    }
    let p = sl_cloud_uv(d);
    let cover = sl_cover();
    let profile = sl_cloud_profile(p, d, cover);
    let opacity = profile.x;
    if opacity <= 0.001 {
        return air;
    }
    // The dominant light flips from sun to moon at the horizon. Let the
    // directional sample converge on the cap before changing sides.
    let lamp = frame.light_direction;
    let directional = smoothstep(0.0, 0.12, abs(frame.sun_direction.y));
    let up = -d.xz * (0.032 / (0.59 + d.y));
    let light_step = lamp.xz * (0.048 * directional / (0.64 + max(0.0, lamp.y)));
    // R approximates overhead mass. G is coverage pooled over three radii.
    // B is independent, slowly varying vertical development within a cloud bank.
    let bank = textureSampleLevel(sl_extent, sl_extent_sampler, p + up, 0.0);
    let hi = textureSampleLevel(sl_field, sl_field_sampler, p + up * 1.23 + light_step, 0.0).ab;
    let lit = dot(hi, vec2<f32>(0.70, 0.30));
    let path = max(0.0, 0.56 * bank.r + 0.44 * lit - cover + 0.013);
    let occlusion = path * path * ((9.25 - 4.75 * frame.rain) * cloud_thickness) + profile.y * 0.067;
    // Coverage only permits shadows. It cannot cause deep shadows alone.
    let broad = smoothstep(0.235, 0.525, bank.g - cover);
    let tall = smoothstep(0.44, 0.88, bank.b + 0.24 * (cloud_thickness - 1.0));
    let core = broad * tall * smoothstep(0.37, 0.97, opacity) * 0.64;
    let overcast = smoothstep(0.14, 1.0, frame.rain);
    let light = exp2(-occlusion);
    let soft = 0.733 + 0.345 * light;
    let fair = mix(soft, 0.067 + 1.19 * light, core);
    let sunlit = mix(fair, 0.060 + 0.84 * light + 0.14 * (1.0 - bank.g), overcast);
    let forward = smoothstep(0.62, 1.0, mu) * (1.0 - frame.rain);
    let edge = (1.0 - opacity) * forward;
    let shadow = mix(vec3<f32>(0.008, 0.013, 0.03), vec3<f32>(0.109, 0.197, 0.390), day);
    let bright = mix(vec3<f32>(0.045, 0.072, 0.116), vec3<f32>(1.02, 0.995, 0.965), day);
    let backlight = mix(vec3<f32>(0.49, 0.202, 0.27), vec3<f32>(1.0, 0.48, 0.236), max(0.0, mu));
    let cloud_base = mix(shadow, vec3<f32>(0.154, 0.119, 0.21), dusk);
    let cloud_lit = mix(bright, backlight, dusk * 0.91);
    var cloud = mix(cloud_base, cloud_lit, sunlit) + cloud_lit * (edge * 0.44);
    // Diffuse grey illumination in wet weather, with a deeper thunder base.
    let grey = dot(cloud, vec3<f32>(0.28, 0.60, 0.12));
    cloud = mix(cloud, grey * vec3<f32>(0.87, 0.98, 1.12), 0.76 * overcast);
    cloud *= (1.0 - 0.62 * frame.rain) * (1.0 - 0.47 * sl_storm());
    return mix(air, cloud, opacity);
}

// Full sky pass. Water reflections use a cheaper approximation in sl_environment.
fn sl_dome(d: vec3<f32>, horizon: vec3<f32>) -> vec3<f32> {
    let visibility = 1.0 - max(frame.blindness, 0.81 * frame.darkness);
    // Below the lowest celestial fade, the gradient and clouds are also absent.
    if d.y <= -0.037 { return horizon * visibility; }
    let day = sl_day();
    let dusk = sl_sunset();
    let mu = dot(d, frame.sun_direction);
    let moon_dot = dot(d, frame.moon_direction);
    let clear_air = 1.0 - frame.rain;
    var col = sl_sky_base(d, day, dusk, mu);
    col = mix(horizon, col, smoothstep(-0.014, 0.105, d.y));
    if clear_air > 0.0 {
        let visible = clear_air * smoothstep(-0.037, 0.007, d.y);
        if frame.sun_direction.y > -0.17 {
            let x = max(0.0, 1.0 - mu);
            let rim = 0.12 / (1.0 + 25.0 * x) + 0.47 / (1.0 + 334.0 * x);
            let light = sl_solar();
            let solar_disc = smoothstep(0.99893, 0.99910, mu);
            let hot = mix(vec3<f32>(1.0, 0.795, 0.35), vec3<f32>(1.0, 0.987, 0.87), day);
            let atm = visible * smoothstep(-0.17, 0.015, frame.sun_direction.y);
            col += light * (rim * atm);
            col = mix(col, hot * 1.12, solar_disc * visible);
        }
        if frame.sun_direction.y < 0.05 {
            let night = (1.0 - smoothstep(-0.134, 0.050, frame.sun_direction.y)) * visible;
            let phase_light = sl_moon_light();
            col += vec3<f32>(0.061, 0.091, 0.16) * (night * phase_light / (1.0 + 98.0 * max(0.0, 1.0 - moon_dot)));
            var open_sky = 1.0;
            if moon_dot > 0.9984 {
                let disc = sl_lunar_disc(d, col);
                col = mix(col, disc.rgb, disc.a * clear_air * night);
                open_sky = 1.0 - disc.a;
            }
            col += vec3<f32>(0.79, 0.874, 1.0) * (sl_stars(d) * night * open_sky * smoothstep(0.015, 0.25, d.y));
        }
    }
    col = sl_clouds(d, col, day, dusk, mu);
    return col * visibility;
}
