// Underwater view of a water surface. No screen-space marching.

override dive_reflection: f32 = 1.0;
override dive_angle: f32 = 62.0;

// Horizon's projection omits the current TAA offset. Add it in y-up NDC
// when projecting into the snapshot. input.screen already includes it.
fn sl_uv(h: vec4<f32>) -> vec2<f32> {
    let ndc = h.xy / max(0.0001, h.w) + frame.jitter;
    return ndc * vec2<f32>(0.5, -0.5) + 0.5;
}

// A depth load returns the texel's centre sample, even for a fractional probe.
fn sl_center(px: vec2<i32>, size: vec2<f32>) -> vec2<f32> {
    return (vec2<f32>(px) + 0.5) / size;
}

// Reconstruct a camera-relative point from the original reversed depth.
// Position is camera-relative. Use homogeneous vectors so no translation is added.
fn sl_relative(uv: vec2<f32>, depth: f32) -> vec3<f32> {
    let ndc = (uv - 0.5) * vec2<f32>(2.0, -2.0) - frame.jitter;
    let local = frame.projection_inverse * vec4<f32>(ndc, depth, 1.0);
    let relative = frame.view_inverse * vec4<f32>(local.xyz, 0.0);
    return relative.xyz / max(0.000001, local.w);
}

fn sl_height(uv: vec2<f32>, depth: f32) -> f32 {
    return sl_relative(uv, depth).y;
}

// Below the interface, estimate the visible bottom with a projected plane,
// then correct its depth once. Never march the above-water SSR path here.
fn sl_bed_return(p: vec3<f32>, clip: vec4<f32>, r: vec3<f32>, size: vec2<f32>) -> vec4<f32> {
    let fallback = vec4<f32>(0.0);
    if r.y >= -0.024 { return fallback; }
    let slope = frame.projection * (frame.view * vec4<f32>(r, 0.0));
    let t0 = min(46.0, (p.y + 1.15) / -r.y);
    let estimate = clip + slope * t0;
    let uv0 = sl_uv(estimate);
    let margin = sl_room(uv0);
    if estimate.w < 0.07 || margin <= 0.0 { return fallback; }
    let px0 = sl_pixel(uv0, size);
    let first = sl_depth(px0);
    if first <= 0.0 { return fallback; }
    let floor_y = sl_height(sl_center(px0, size), first);
    if floor_y >= p.y { return fallback; }
    let t = min(56.0, (p.y - floor_y) / -r.y);
    let probe = clip + slope * t;
    let uv = sl_uv(probe);
    let room = min(margin, sl_room(uv));
    if probe.w < 0.07 || room <= 0.0 { return fallback; }
    let px = sl_pixel(uv, size);
    let z = sl_depth(px);
    if z <= 0.0 { return fallback; }
    let h = sl_height(sl_center(px, size), z);
    let error = abs(z - probe.z / probe.w) * abs(frame.projection_inverse[2].w) * probe.w;
    let certainty = smoothstep(0.0, 0.045, room) * smoothstep(0.02, 0.47, p.y - h)
                  * (1.0 - smoothstep(0.13, 0.80, error));
    if certainty <= 0.0 { return fallback; }
    return vec4<f32>(sl_scene(px) * vec3<f32>(0.78, 0.95, 0.98), certainty);
}

// A reflected sample already includes world fog. Only the substitute water
// colour needs fog here. The small, untextured glint below 3.5% is intentional.
fn sl_return_light(p: vec3<f32>, clip: vec4<f32>, r: vec3<f32>, size: vec2<f32>,
                   dist: f32, dark: vec3<f32>, open: f32, weight: f32) -> vec3<f32> {
    if weight <= 0.035 { return dark; }
    let local = sl_bed_return(p, clip, r, size);
    if local.a >= 1.0 { return local.rgb; }
    var reflected = dark;
    // Where the bottom is missing, vary its brightness in shallow, sunlit water.
    let down = clamp(-r.y, 0.0, 1.0);
    let near = (1.0 - smoothstep(3.0, 11.0, dist)) * smoothstep(0.035, 0.35, down);
    let sunlit = open * (1.0 - 0.78 * frame.rain) * near;
    if local.a < 0.999 && sunlit > 0.002 {
        let uv = (p.xz + frame.camera_position.xz + r.xz * (3.9 / max(0.15, down))) * 0.067;
        let lobe = textureSampleLevel(sl_field, sl_field_sampler, uv, 0.0).ba;
        let luma = dot(lobe, vec2<f32>(0.32, 0.68));
        let fleck = smoothstep(0.25, 0.86, luma);
        let bottom = vec3<f32>(0.087, 0.174, 0.128) * fleck;
        reflected = dark * (1.0 - 0.42 * sunlit) + bottom * (sunlit * down);
    }
    return mix(sl_fog_below(reflected, dist), local.rgb, local.a);
}

// Shape the broad bend with 1/sin(halfAngle) near the window centre.
// Ease it towards 1.6 at the rim instead of chasing an off-screen horizon.
// Only the ray angle matters. Looking straight up still leaves local ripples.
fn sl_window_uv(uv: vec2<f32>, dir: vec3<f32>, outward: vec3<f32>,
                slope: vec3<f32>, limit: f32, dist: f32) -> vec2<f32> {
    let mu = clamp(dot(dir, outward), 0.0, 1.0);
    let center = inverseSqrt(1.0 - limit * limit);
    let magnify = mix(1.60, center, smoothstep(limit, 1.0, mu));
    // Keep broad angular distortion small without weakening local ripples.
    let spread = (magnify - 1.0) * 0.15 * water_bend / (1.0 + dist * 0.078);
    let pull = mu * spread / (1.0 + spread);

    // Bound the wave term independently of the broad angular displacement.
    let ripple = slope * (0.33 * water_bend);
    let tilt = ripple * inverseSqrt(1.0 + dot(ripple, ripple) / (0.012 * 0.012));
    let ray = dir - outward * pull - tilt;
    let proj = frame.projection * (frame.view * vec4<f32>(ray, 0.0));
    let delta = sl_uv(proj) - uv;
    // Compress travel monotonically to at most 45% of the remaining screen.
    let room = select(uv, 1.0 - uv, delta > vec2<f32>(0.0));
    let ratio = delta / max(0.45 * room, vec2<f32>(0.00001));
    return uv + delta * inverseSqrt(1.0 + ratio * ratio);
}

// The actual exit is known only on water fragments. Recover the scene
// from the original pixel's fog model and fog it up to this interface.
// This assumes one exit: the snapshot cannot describe another water layer.
fn sl_exit_fog(c: vec3<f32>, source: vec3<f32>, path: f32) -> vec3<f32> {
    let before = sl_water_fog(sl_water_path(source));
    let signal = before.transmission * before.tint;
    // Red attenuates first. Fade all channels together when the source
    // carries too little information to recover or approaches the draw edge.
    if signal.r <= 0.02 { return c; }
    var trust = smoothstep(0.02, 0.30, signal.r);
    if frame.fog_render.y > frame.fog_render.x {
        let far = max(length(source.xz), abs(source.y));
        trust *= 1.0 - smoothstep(frame.fog_render.x, frame.fog_render.y, far);
    }
    if trust <= 0.0 { return c; }
    let light = sl_dive_light();
    let scene = max(c - light * (1.0 - before.transmission), vec3<f32>(0.0)) / signal;
    let after = sl_water_fog(path);
    let corrected = mix(light, scene * after.tint, after.transmission);
    return mix(c, corrected, trust);
}

// An actual exit (e.g. the side of a waterfall) can look directly at the
// low sky. Restore only the missing background gradient, then fog the water
// segment once. The full dome stays in the sky pass. No extra scene reads.
fn sl_exit_sky(c: vec3<f32>, ray: vec3<f32>) -> vec3<f32> {
    if ray.y <= -0.014 || ray.y >= 0.22 { return c; }
    let fog = sl_dive_light();
    let air = sl_sky_base(ray, sl_day(), sl_sunset(), dot(ray, frame.sun_direction));
    let gradient = (air - fog) * smoothstep(-0.014, 0.105, ray.y);
    let missing = gradient * (1.0 - sl_dive_sky_weight(ray.y));
    // Depth zero may already contain a highlight or a partially covered edge.
    // Limit the correction to the gradient still absent from this sample.
    let needed = (fog + gradient) - c;
    return c + clamp(needed, min(missing, vec3<f32>(0.0)), max(missing, vec3<f32>(0.0)));
}

// Approximate the broad forward-scattered component of direct sunlight.
// Use the transmitted direction to keep it aligned with the original sun.
// Only the solar neighbourhood checks clouds, at the same UV for every ray.
fn sl_solar_scatter(ray: vec3<f32>, optical: f32) -> vec3<f32> {
    let sun = frame.sun_direction;
    if sun.y <= 0.02 || frame.rain >= 1.0 || optical >= 54.0 { return vec3<f32>(0.0); }
    let width = 0.048 + 0.21 * smoothstep(8.0, 47.0, optical);
    let offset = max(0.0, 1.0 - dot(ray, sun));
    if offset >= width { return vec3<f32>(0.0); }
    let t = 1.0 - offset / width;
    var visible = (1.0 - frame.rain) * smoothstep(0.02, 0.45, sun.y);
    if sl_cloud_visible(sun.y) {
        visible *= 1.0 - sl_cloud_profile(sl_cloud_uv(sun), sun, sl_cover()).x;
    }
    let energy = 0.54 * (1.0 - smoothstep(26.0, 54.0, optical));
    return sl_solar() * (energy * visible * t * t * t);
}

// The sky image, including the sharp disc, loses contrast first. A faint
// diffuse sky and a broader solar lobe share the original water transmission.
// Keep the reflection threshold, shoreline, water walls and terrain intact.
fn sl_sky_through_water(c: vec3<f32>, ray: vec3<f32>, depth: f32, path: f32) -> vec3<f32> {
    if depth <= 8.0 || dive_haze <= 0.0 { return sl_fog_below(c, path); }
    let vision = clamp(frame.night_vision, 0.0, 1.0);
    let optical = path * dive_haze * (1.0 - 0.55 * vision);
    let loss = smoothstep(8.0, 16.0, depth) * smoothstep(10.0, 26.0, optical);
    if loss <= 0.0 { return sl_fog_below(c, path); }
    let base = sl_dive_light();
    if optical >= 54.0 && loss >= 1.0 { return base; }
    let fog = sl_water_fog(path);
    if fog.transmission.b <= 0.0 { return base; }
    let zenith = sl_sky_base(vec3<f32>(0.0, 1.0, 0.0), sl_day(), 0.0, 0.0);
    let up = clamp(depth / path, 0.0, 1.0);
    let ambient = zenith * ((0.08 + 0.26 * up * up) * (1.0 - smoothstep(14.0, 36.0, optical)));
    let scattered = ambient + sl_solar_scatter(ray, optical);
    let light = mix(c * fog.tint, base + scattered * fog.tint, loss);
    return mix(base, light, fog.transmission);
}

fn sl_straight(px: vec2<i32>, z: f32, size: vec2<f32>, dist: f32, depth_to_top: f32) -> vec3<f32> {
    let c = sl_scene(px);
    if z <= 0.0 {
        let ray = normalize(sl_relative(sl_center(px, size), 0.0));
        return sl_sky_through_water(sl_exit_sky(c, ray), ray, depth_to_top, dist);
    }
    return sl_exit_fog(c, sl_relative(sl_center(px, size), z), dist);
}

// Estimate the bank contact from the intended texel alone. Assume the
// bank is a wall perpendicular to the exit plane and facing the camera.
fn sl_exit_color(input: MaterialInput, dest: vec2<f32>, size: vec2<f32>,
                 clip: vec4<f32>, dist: f32) -> vec3<f32> {
    let depth_to_top = select(0.0, input.position.y, input.normal.y < -0.70);
    let center = sl_pixel(input.screen, size);
    let px = sl_pixel(dest, size);
    let z = sl_depth(px);
    if all(px == center) || z <= 0.0 {
        return sl_straight(px, z, size, dist, depth_to_top);
    }
    let p = input.position;
    let n = -input.normal;
    let hit = sl_relative(sl_center(px, size), z);
    let gap = dot(hit - p, n);
    // k lies in the exit plane. q converts the view-space depth ratio
    // to a screen-space intersection, including finite reversed Z.
    let k = hit - n * dot(hit, n);
    let q = max(0.0, 1.0 - (clip.z - z * clip.w) * abs(frame.projection_inverse[2].w));
    let reach = dot(p, n) * dot(hit - p, k);
    let margin = gap * q * dot(k, k);
    // s is the estimated distance to the waterline in units of one
    // requested shift. It can exceed one when the target is in air.
    // Smoothly retain half the shift at contact and all of it at s >= 2.
    let s = 1.0 + margin / max(reach - margin, 1e-9);
    let u = clamp(s * 0.5, 0.0, 1.0);
    let scale = u * u * (3.0 - 2.0 * u);
    let corrected = sl_pixel(mix(input.screen, sl_center(px, size), scale), size);
    if all(corrected == px) {
        if gap >= 0.0 { return sl_exit_fog(sl_scene(px), hit, dist); }
        return sl_straight(center, sl_depth(center), size, dist, depth_to_top);
    }
    // A second wall can invalidate the estimate at a corner. Validate
    // the final texel before using its color and correcting its fog.
    let depth = sl_depth(corrected);
    if depth <= 0.0 || all(corrected == center) {
        return sl_straight(corrected, depth, size, dist, depth_to_top);
    }
    let source = sl_relative(sl_center(corrected, size), depth);
    if dot(source - p, n) < 0.0 {
        return sl_straight(center, sl_depth(center), size, dist, depth_to_top);
    }
    return sl_exit_fog(sl_scene(corrected), source, dist);
}

// Resolved sides and bottoms use the same water path as the top. Retain
// the old translucent sheet only when no usable snapshot exists.
fn sl_inner_face(input: MaterialInput, body: vec3<f32>) -> vec4<f32> {
    let p = input.position;
    let dims = textureDimensions(opaque_depth);
    let clip = frame.projection * (frame.view * vec4<f32>(p, 1.0));
    if !sl_opaque_ready(input.translucent, dims) || clip.w <= 0.05 {
        return sl_scene_fog(vec4<f32>(body, 0.28), p).color;
    }
    let dist = max(0.001, length(p));
    var dest = input.screen;
    if water_bend > 0.0 {
        let outward = -input.normal;
        let face = sl_face_waves(p, outward, dist);
        let limit = cos(radians(62.0));
        dest = sl_window_uv(input.screen, p / dist, outward, face.bend, limit, dist);
    }
    return vec4<f32>(sl_exit_color(input, dest, vec2<f32>(dims), clip, dist), 1.0);
}

fn sl_underside(input: MaterialInput, body: vec3<f32>) -> vec4<f32> {
    let p = input.position;
    let dist = max(0.001, length(p));
    let dir = p / dist;
    let dims = textureDimensions(opaque_depth);
    let size = vec2<f32>(dims);
    let clip = frame.projection * (frame.view * vec4<f32>(p, 1.0));
    let ready = sl_opaque_ready(input.translucent, dims) && clip.w > 0.05;
    let warp = water_bend > 0.0;
    if ready && !warp && dive_reflection == 0.0 {
        let px = sl_pixel(input.screen, size);
        return vec4<f32>(sl_straight(px, sl_depth(px), size, dist, p.y), 1.0);
    }

    let pixel = sl_footprint(dist, max(0.01, p.y));
    let xz = p.xz + frame.camera_position.xz;
    let rain = sl_rain_slope(xz, dist, p, input.light.y);
    let slope = sl_slopes(xz, dist, pixel, pixel).bend + 0.85 * rain;
    let tilt = slope - input.normal.xz * 0.42;
    let n = normalize(vec3<f32>(tilt.x, 1.0, tilt.y));
    let cosine = clamp(dot(n, dir), 0.0, 1.0);
    // An adjustable apparent critical angle. Use the same value for
    // the transition and for the transmitted ray, never for the reflected ray.
    let limit = cos(radians(dive_angle));
    let k = (cosine * cosine - limit * limit) / (1.0 - limit * limit);
    let tir = 1.0 - smoothstep(-0.028, 0.047, k);
    let edge = 1.0 - sqrt(clamp(k, 0.0, 1.0));
    let fresnel = 0.0204 + 0.9796 * edge * edge * edge * edge * edge;
    let specular = mix(fresnel, 1.0, tir);
    let weight = (specular + (1.0 - specular) * sl_rain_gloss(rain)) * dive_reflection;

    var through = vec3<f32>(0.0);
    if ready && weight < 0.9999 {
        var dest = input.screen;
        if warp {
            dest = sl_window_uv(input.screen, dir, -input.normal, vec3<f32>(slope.x, 0.0, slope.y), limit, dist);
        }
        through = sl_exit_color(input, dest, size, clip, dist);
        if weight <= 0.0 { return vec4<f32>(through, 1.0); }
    }

    let r = reflect(dir, n);
    let open = clamp(frame.eye_light_smooth.y * sl_day(), 0.0, 1.0);
    let deep = sl_dive_light() * (0.62 + 0.35 * clamp(-r.y, 0.0, 1.0));
    let dark = deep + body * (0.17 + 0.25 * open);
    if !ready {
        return vec4<f32>(sl_fog_below(dark, dist), mix(0.13, 1.0, weight));
    }
    let reflected = sl_return_light(p, clip, r, size, dist, dark, open, specular * dive_reflection);
    return vec4<f32>(mix(through, reflected, weight), 1.0);
}
