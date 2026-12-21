// Short-lived rain on solid top faces. Terrain stays opaque and never reads
// the scene buffers. Return the bent albedo plus a signed Fresnel change.
override ground_drops: bool = true;
override drop_glint: bool = true;

fn sl_drop(input: MaterialInput) -> vec4<f32> {
    let still = vec4<f32>(input.albedo.rgb, 0.0);
    if !ground_drops || rain_ripples <= 0.0 || frame.rain <= 0.0 ||
        frame.precipitation != 1u || frame.eye_in != 0u { return still; }
    // These derivatives are reached only under a uniform weather condition.
    let p = input.position;
    let tx = dpdx(input.uv);
    let ty = dpdy(input.uv);
    let px = dpdx(p);
    let py = dpdy(p);
    let dimens = block_texture_size();
    let ux = dpdx(input.uv * dimens);
    let uy = dpdy(input.uv * dimens);
    // Material IDs describe sprites, not the shape of the surface. A log,
    // a crop bed and a fence rail sample the same field at any elevation.
    if input.translucent || input.fluid != 0u || input.normal.y < 0.95 ||
       input.light.y <= 0.9 || p.y >= 0.0 || dot(p,p) >= 64.0 {
        return still;
    }

    let dist = max(0.001, length(p));
    let xz = p.xz + frame.camera_position.xz;
    let slope = sl_rain_slope(xz, dist, p, input.light.y);
    let energy = dot(slope, slope);
    if energy <= 0.00000025 { return still; }

    // A faint crest can still catch the light after UV distortion has faded.
    let strength = smoothstep(0.004, 0.041, sqrt(energy));
    var tint = input.albedo.rgb;
    if strength > 0.0 {
        // Project the same world-space ring onto rotated and mirrored sprites.
        // The effective optical depth is exaggerated for the 16 px art. The
        // soft limit keeps even a close impact below 0.045 blocks of travel.
        let cx = cross(py, input.normal);
        let cy = cross(input.normal, px);
        let handed = select(-1.0, 1.0, dot(px, cx) >= 0.0);
        let a = (cx * tx.x + cy * ty.x) * handed;
        let b = (cx * tx.y + cy * ty.y) * handed;
        var u = vec3<f32>(1.0, 0.0, 0.0);
        var side = 1.0;
        if length(a) >= 1e-12 {
            u = normalize(a - input.normal * dot(input.normal, a));
            side = select(-1.0, 1.0, dot(cross(input.normal, u), b) >= 0.0);
        }
        let v = cross(input.normal, u) * side;
        let level = max(0.5 * log2(max(max(dot(ux,ux), dot(uy,uy)), 1e-8)), 0.0);
        let shift = -0.54 * slope * inverseSqrt(1.0 + 144.0 * energy);
        let delta = vec2<f32>(dot(shift, u.xz), dot(shift, v.xz));
        let uv = input.uv - floor(input.uv);
        let moved = clamp(uv + delta, vec2<f32>(0.0), vec2<f32>(1.0));

        // One filtered sample at the sprite's native mip. Contract the linear
        // interpolation region around texel edges to retain pixel-art contours.
        // A continuous LOD blend avoids changes of grid when a mip changes.
        let size = block_texture_size();
        let q = moved * size - vec2<f32>(0.5);
        let smooth_uv = (floor(q) + 0.5 + smoothstep(vec2<f32>(0.26), vec2<f32>(0.74), fract(q))) / size;
        let target_uv = mix(smooth_uv, moved, smoothstep(0.0, 1.0, level));
        let sample_color = block_texture_level(clamp(target_uv, vec2<f32>(0.0), vec2<f32>(1.0)), level);
        let weight = strength * sample_color.a;
        tint = mix(input.albedo.rgb, sample_color.rgb, weight);
    }

    var glint = 0.0;
    if drop_glint {
        let eye = -p / dist;
        let n = normalize(vec3<f32>(slope.x, 1.0, slope.y));
        let angle = clamp(dot(n, eye), 0.0, 1.0);
        let change = sl_water_fresnel(angle) - sl_water_fresnel(eye.y);
        // Signed change alone. No flat film in the pauses between drops.
        glint = 0.70 * change / (1.0 + 4.0 * abs(change));
    }
    return vec4<f32>(tint, glint);
}

fn sl_drop_light(lit: vec3<f32>, glint: f32) -> vec3<f32> {
    if glint == 0.0 { return lit; }
    // Approximate the broad rainy sky. Bound the dark side on black material.
    let sky = mix(vec3<f32>(0.008, 0.013, 0.024), vec3<f32>(0.24, 0.29, 0.34),
                  sl_day()) * (1.0 - 0.51 * sl_storm());
    let change = (sky - lit) * glint;
    return lit + max(-0.33 * lit, change);
}
