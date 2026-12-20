// Air-side view: bed transmission, screen-space reflections and sky highlights.

override screen_reflection: bool = true;
override water_opacity: f32 = 0.54;
override water_reflect: f32 = 1.00;

// A mirror turns a ray through twice the local slope angle. Allow a small
// extra filtering margin for high-contrast reflections. Width is in pixels.
const SL_REFLECTION_WIDTH = 2.5;

// Exact unpolarised dielectric reflectance, air to water. There is no
// critical angle on this side of the interface. Both denominators stay positive.
fn sl_water_fresnel(cos_i: f32) -> f32 {
    let eta = 1.333;
    let cos_t = sqrt(1.0 - (1.0 - cos_i * cos_i) / (eta * eta));
    let rs = (cos_i - eta * cos_t) / (cos_i + eta * cos_t);
    let rp = (eta * cos_i - cos_t) / (eta * cos_i + cos_t);
    return 0.5 * (rs * rs + rp * rp);
}

// Incoming light in one reflected direction. Reuse the sky gradient and
// cloud coverage without the sky pass's detailed cloud lighting.
fn sl_environment(ray: vec3<f32>, occ: f32) -> vec3<f32> {
    let day = sl_day();
    let dusk = sl_sunset();
    let mu = max(0.0, dot(ray, frame.sun_direction));
    var env = sl_sky_base(ray, day, dusk, mu);
    let rainy = 1.0 - frame.rain;
    let halo = 0.21 / (1.0 + 29.0 * (1.0 - mu));
    env += sl_solar() * (halo * rainy * smoothstep(-0.15, 0.04, frame.sun_direction.y));
    var clouds = 0.0;
    if sl_cloud_visible(ray.y) {
        clouds = sl_cloud_profile(sl_cloud_uv(ray), ray, sl_cover()).x;
        let warm = mix(vec3<f32>(0.74, 0.81, 0.91), vec3<f32>(0.98, 0.48, 0.25), dusk);
        // The storm deck reflects less light. Share the sky coverage function.
        let reflected_light = (0.23 + 0.77 * rainy) * (1.0 - 0.48 * sl_storm());
        let cloud = mix(vec3<f32>(0.026, 0.036, 0.063), warm, day) * reflected_light;
        env = mix(env, cloud, clouds * 0.78);
    }
    // The small bright discs are radiance, so they share Fresnel and
    // occlusion by reflected terrain with the rest of the sky.
    let sun = smoothstep(0.9971, 0.99976, mu)
            * smoothstep(-0.025, 0.082, frame.sun_direction.y);
    let moon = smoothstep(0.9977, 0.99985, dot(ray, frame.moon_direction))
             * smoothstep(0.0, 0.12, frame.moon_direction.y) * sl_moon_light();
    let discs = sl_solar() * (4.0 * sun) + vec3<f32>(0.53, 0.71, 1.075) * moon;
    return env + discs * (rainy * (1.0 - clouds) * (1.0 - occ));
}

// Reversed Z. Inverse clip w varies linearly with screen depth. Work
// relative to the water surface, including a finite far plane if present.
fn sl_path(depth: f32, surface: f32, scale: f32, dist: f32) -> f32 {
    let a = clamp((surface - depth) * scale, 0.0, 0.9999);
    return min(64.0, dist * a / (1.0 - a));
}

fn sl_through_layer(uv: vec2<f32>, size: vec2<f32>, clip: vec4<f32>, dist: f32,
                  slope: vec3<f32>, body: vec3<f32>, limit: f32) -> vec3<f32> {
    let sheet = limit < 64.0;
    let z = clip.z / clip.w;
    let scale = clip.w * abs(frame.projection_inverse[2].w);
    var px = sl_pixel(uv, size);
    var depth = sl_depth(px);
    var path = min(limit, sl_path(depth, z, scale, dist));
    // A short projected offset scales with the amount of water behind this pixel.
    // Reject a bent lookup in front of the surface to keep the bank out of the bed.
    if water_bend > 0.0 && dist < 40.0 && path > 0.02 && any(slope != vec3<f32>(0.0)) {
        let offset = frame.projection * (frame.view * vec4<f32>(slope, 0.0));
        let delta = offset.xy - (clip.xy / clip.w) * offset.w;
        let fade = 1.0 - smoothstep(25.0, 40.0, dist);
        let bend = min(path / (dist + path), 0.46) * (0.52 * water_bend * fade);
        let shifted = uv + delta * vec2<f32>(-0.5, 0.5) * bend;
        if sl_room(shifted) > 0.0 {
            let sample_px = sl_pixel(shifted, size);
            let d = sl_depth(sample_px);
            // Shift the reference plane along with the lookup. A tangent
            // perturbation changes its reciprocal clip w by offset.w * bend / clip.w.
            let corr = offset.w * bend;
            let bent_surface = z + corr / scale;
            if (d > 0.0 || sheet) && (bent_surface - d) * scale > 0.0008 {
                px = sample_px;
                depth = d;
                path = min(limit, sl_path(d, bent_surface, scale / (1.0 + corr), dist));
            }
        }
    }
    if (!sheet && depth <= 0.0) || path >= 48.0 { return body; }
    // Per-channel absorption, measured along the light path through the water.
    let transmission = exp2(-vec3<f32>(0.66, 0.278, 0.17) * (path * (water_opacity / 0.54)));
    return mix(body, sl_scene(px), transmission);
}

fn sl_transmitted(uv: vec2<f32>, size: vec2<f32>, clip: vec4<f32>, dist: f32,
                  slope: vec2<f32>, body: vec3<f32>) -> vec3<f32> {
    return sl_through_layer(uv, size, clip, dist, vec3<f32>(slope.x, 0.0, slope.y), body, 64.0);
}

// Reject sky, foreground and large depth jumps on either side independently.
fn sl_coast_delta(px: vec2<i32>, center: vec3<f32>, hit: f32) -> vec3<f32> {
    let dz = abs(sl_depth(px) - hit);
    let w = 1.0 - smoothstep(0.15 * hit, 0.45 * hit, dz);
    return (sl_scene(px) - center) * w;
}

fn sl_coast_color(uv: vec2<f32>, size: vec2<f32>, hit: f32, travel: f32,
                  footprint: f32) -> vec3<f32> {
    let px = sl_pixel(uv, size);
    let center = sl_scene(px);
    // Fade at the contact line and preserve deliberately flat water.
    let spread = smoothstep(SL_SWELL_START, 23.0, footprint) * min(1.0, wave_scale / 0.90)
               * smoothstep(0.0, 0.16, travel);
    if spread <= 0.0 { return center; }

    // Subpixel interpolation of a four-row kernel yields five taps.
    // Rejected neighbours return their weight to the centre via the deltas.
    let frac = fract(uv.y * size.y);
    let last = i32(size.y) - 1;
    let up = vec2<i32>(px.x, max(px.y - 1, 0));
    let down = vec2<i32>(px.x, min(px.y + 1, last));
    let upper = vec2<i32>(px.x, max(px.y - 2, 0));
    let lower = vec2<i32>(px.x, min(px.y + 2, last));
    let delta = (0.36 - 0.22 * frac) * sl_coast_delta(up, center, hit)
              + (0.14 + 0.22 * frac) * sl_coast_delta(down, center, hit)
              + (0.14 * (1.0 - frac)) * sl_coast_delta(upper, center, hit)
              + (0.14 * frac) * sl_coast_delta(lower, center, hit);
    return center + spread * delta;
}

// Larger standing waves shared by distant terrain and sky reflections. Cross-fade
// fixed world-space frequencies so camera motion cannot drag the pattern.
fn sl_residual(xz: vec2<f32>, view: vec3<f32>, footprint: f32) -> vec2<f32> {
    if footprint >= 540.0 { return vec2<f32>(0.0); }
    let p = xz * (0.018 / wave_size);
    let phase = fract(frame.time * (wave_speed / 3600.0) * 430.0) * 6.28318531;
    let axis = vec2<f32>(cos(phase), sin(phase));
    var swell = vec2<f32>(0.0);
    if footprint < 96.0 {
        swell = textureSampleLevel(sl_wave_mip, sl_wave_mip_sampler, p, 0.0).zw - 0.5;
    }
    if footprint > 43.0 {
        let wide = textureSampleLevel(sl_wave_mip, sl_wave_mip_sampler, p * 0.25, 0.0).zw - 0.5;
        swell = mix(swell, wide, smoothstep(43.0, 96.0, footprint));
    }
    let rise = smoothstep(SL_SWELL_START, 22.0, footprint) * (1.0 - smoothstep(255.0, 540.0, footprint));
    // Attenuate long waves in both directions near the horizon. The separate
    // slope limit below only affects facets that turn a ray towards the water.
    let amp = min(0.115, -1.15 * view.y);
    let slope = vec2<f32>(dot(swell, axis), dot(swell, vec2<f32>(-axis.y, axis.x)));
    return slope * (amp * rise * wave_scale);
}

// A normal map has no wave geometry to intercept downward reflections.
// For slope t and h = -view.y > 0, ray.y = (h - drop) / (1 + dot(t, t)).
// Leave normal waves alone and ease the drop towards 0.90 h. Scaling t by
// g in (0, 1) reduces the quadratic term by g², so the bound is conservative.
fn sl_limit_reflection_slope(view: vec3<f32>, slope: vec2<f32>) -> vec2<f32> {
    let sin_depression = -view.y;
    let drop = 2.0 * dot(view.xz, slope) + sin_depression * dot(slope, slope);
    let knee = 0.70 * sin_depression;
    if drop <= knee { return slope; }
    let headroom = 0.20 * sin_depression;
    let excess = drop - knee;
    let gain = (knee + headroom * excess / (headroom + excess)) / drop;
    return slope * gain;
}

struct SlCoastEdge {
    dx: f32,
    confidence_floor: f32,
}

// x and dx are in viewport widths. Preserve short, nearly vertical traces
// close to either side. Confidence stays continuous when dx changes sign.
// Only an outward ray needs its horizontal displacement shortened.
fn sl_coast_edge(x: f32, dx: f32) -> SlCoastEdge {
    let side = min(x, 1.0 - x);
    let near_side = 1.0 - smoothstep(0.018, 0.092, side);
    let short_dx = 1.0 - smoothstep(0.04, 0.13, abs(dx));
    let protection = near_side * short_dx;
    let outward = (x - 0.5) * dx > 0.0;
    return SlCoastEdge(select(dx, dx * (1.0 - protection), outward), protection);
}

// Linear interpolation of post-divide depth directly along the *projected*
// ray. Six probes cover the screen segment, even across distant LOD.
// A clear-sky sample can be past a narrow ridge, so refine that bracket too.
fn sl_coast(uv: vec2<f32>, size: vec2<f32>, start: vec4<f32>, direction: vec3<f32>,
            footprint: f32) -> vec4<f32> {
    let none = vec4<f32>(0.0);
    if direction.y <= 0.0 { return none; }
    let delta = frame.projection * (frame.view * vec4<f32>(direction, 0.0));
    // A straight line in view space projects to a straight line in screen
    // XY and post-divide depth. Bound it by the frustum, not a block radius.
    let origin = start.xyz / start.w;
    let tangent = (delta.xyz - delta.w * origin) * vec3<f32>(0.5, -0.5, 1.0);
    // This parameter is t/(start.w + t*delta.w). For rays going toward the
    // camera the near plane is found by clipping the Z component below.
    let endpoint = max(0.0, 1.0 - start.w / frame.far) / max(0.00001, delta.w);
    let raw = tangent * endpoint;
    let side = sl_coast_edge(uv.x, raw.x);
    let line = vec3<f32>(side.dx, raw.yz);
    let ray0 = vec3<f32>(uv, origin.z);
    // Clip the trace to the viewport. All probes remain on screen.
    let to_edge = select(-ray0, 1.0 - ray0, line > vec3<f32>(0.0));
    let fraction = abs(to_edge) / max(abs(line), vec3<f32>(0.00000001));
    let segment = line * min(min(1.0, fraction.z), min(fraction.x, fraction.y));
    let inv_near = abs(frame.projection_inverse[2].w);
    // Reversed depth is linear along this projected segment. Anything
    // nearer than both endpoints (e.g. grass in front of the river) cannot
    // be the reflected bank. Keep the last unoccluded lower bound.
    let nearest = ray0.z + max(0.0, segment.z);
    var lo = ray0;
    // Low overhead in open water. Keep more samples at both ends.
    for (var i = 0u; i < 6u; i++) {
        let f = (f32(i) + 0.82) * (1.0 / 5.82);
        var hi = ray0 + segment * (f * f * (3.0 - 2.0 * f));
        var hit = sl_depth(sl_pixel(hi.xy, size));
        if hit > nearest { continue; }
        if hit > hi.z || hit <= 0.0 {
            // The search bound can pass through occluded pixels. The
            // candidate UV and depth must stay paired on a visible sample.
            var upper = hi;
            for (var j = 0u; j < 3u; j++) {
                let mid = (lo + upper) * 0.5;
                let dz = sl_depth(sl_pixel(mid.xy, size));
                if dz > nearest {
                    // Use the last visible candidate's depth to choose a
                    // half, without taking colour from the obstruction.
                    if hit > mid.z { upper = mid; } else { lo = mid; }
                } else if dz > mid.z || dz <= 0.0 {
                    upper = mid;
                    hi = mid;
                    hit = dz;
                } else {
                    lo = mid;
                }
            }
            if hit <= 0.0 { return none; }
            let residual = (hit - hi.z) * inv_near * start.w;
            let edge = min(hi.xy, 1.0 - hi.xy);
            let horizontal = max(side.confidence_floor, smoothstep(0.0001, 0.0065, edge.x));
            let a = (1.0 - smoothstep(0.045, 0.16, residual))
                  * smoothstep(0.001, 0.020, edge.y) * horizontal;
            if a <= 0.0 { return none; }
            let travel = (origin.z - hit) * inv_near * start.w;
            return vec4<f32>(sl_coast_color(hi.xy, size, hit, travel, footprint), a);
        }
        lo = hi;
    }
    return none;
}

// Static light is constant across a water quad. Compress the bright steps in
// its bulk scatter in low ambient light. One scale keeps the RGB ratios intact.
// Do not filter or clamp the bed, reflected scenery or sun/moon highlights.
fn sl_lit_water(body: vec3<f32>, level: vec2<f32>, lm: vec3<f32>) -> vec3<f32> {
    if level.x <= 0.0 { return body; }
    let outdoor = sl_day() * level.y / (4.0 - 3.0 * level.y);
    let fade = (1.0 - smoothstep(0.05, 0.88, outdoor)) * (1.0 - frame.night_vision);
    let gamma = frame.brightness;
    let ambient = 0.006 + level.y * (0.030 + gamma * (0.064 + 0.22 * gamma)) + 0.85 * outdoor;
    let energy = dot(lm, vec3<f32>(0.12, 0.64, 0.24));
    let excess = max(energy - ambient, 0.0);
    let knee = 0.078 + 0.030 * gamma;
    let weight = excess * excess / ((excess + knee) * max(energy, 0.0001));
    let lamp = smoothstep(0.0, 0.20, level.x);
    return body * (1.0 - 0.95 * lamp * fade * weight);
}

// Air looking through an exposed water wall or up at a suspended layer.
// The opaque scene contains no water exit depth. Approximate one block
// of water along the face normal and stop sooner at a nearby solid.
fn sl_outer_water(input: MaterialInput, body: vec3<f32>, occ: f32) -> vec4<f32> {
    let p = input.position;
    let dims = textureDimensions(opaque_depth);
    let clip = frame.projection * (frame.view * vec4<f32>(p, 1.0));
    if !sl_opaque_ready(input.translucent, dims) || clip.w <= 0.05 {
        return vec4<f32>(body, water_opacity);
    }

    let n = input.normal;
    let dist = max(0.001, length(p));
    let view = p / dist;
    let sky = smoothstep(0.27, 0.94, input.light.y);
    var waves = SlFaceWaves(n, vec3<f32>(0.0));
    if (water_bend > 0.0 && dist < 40.0) || water_reflect > 0.0 {
        waves = sl_face_waves(p, n, dist);
    }
    let optical = waves.optical;
    let cosine = clamp(-dot(optical, view), 0.0, 1.0);
    // Snell's law gives the angle inside the sheet. Its path stays
    // finite even when the view from air is almost parallel to the wall.
    let limit = inverseSqrt(1.0 - (1.0 - cosine * cosine) / (1.333 * 1.333));
    let filtered = sl_lit_water(body, input.light, input.lightmap);
    let slope = waves.bend;
    let base = sl_through_layer(input.screen, vec2<f32>(dims), clip, dist, slope, filtered, limit);
    if water_reflect <= 0.0 { return vec4<f32>(base, 1.0); }

    // No second SSR search. A sky reflection needs both local skylight
    // and an upward ray. In caves, approximate the surroundings locally.
    let ray = reflect(view, optical);
    let access = sky * smoothstep(0.0, 0.16, ray.y);
    var reflected = filtered;
    if access > 0.0 {
        reflected = mix(filtered, sl_environment(ray, occ), access);
    }
    let amount = min(1.0, sl_water_fresnel(cosine) * water_reflect);
    return vec4<f32>(mix(base, reflected, amount), 1.0);
}

fn sl_surface(input: MaterialInput, body: vec3<f32>, occ: f32) -> vec4<f32> {
    let p = input.position;
    if frame.eye_in != 0u {
        return vec4<f32>(body, select(water_opacity, 0.28, frame.eye_in == 1u));
    }
    if input.normal.y < 0.70 || p.y >= 0.0 {
        return sl_outer_water(input, body, occ);
    }
    let dist = max(0.001, length(p));
    let view = p / dist;
    let world = p + frame.camera_position;
    let skylight = smoothstep(0.27, 0.94, input.light.y);
    let oblique = 1.0 - clamp(-view.y, 0.0, 1.0);
    var alpha = mix(water_opacity, 0.95, oblique * oblique);
    let pixel = sl_footprint(dist, -p.y);
    let footprint = select(pixel, SL_REFLECTION_WIDTH * pixel, water_reflect > 0.0);
    let dims = textureDimensions(opaque_depth);
    let size = vec2<f32>(dims);
    let clip = frame.projection * (frame.view * vec4<f32>(p, 1.0));
    let ready = sl_opaque_ready(input.translucent, dims) && clip.w > 0.05;
    let trace = screen_reflection && ready;
    let reflection_enabled = water_reflect > 0.0 && (trace || skylight > 0.0);
    let bend = ready && water_bend > 0.0 && dist < 40.0;
    var waves = SlSlopes();
    if reflection_enabled || bend {
        waves = sl_slopes(world.xz, dist, select(footprint, pixel, bend), footprint);
        let rain = sl_rain_slope(world.xz, dist, p, input.light.y);
        waves.specular += rain;
        waves.bend += 0.85 * rain;
    }
    let filtered = sl_lit_water(body, input.light, input.lightmap);
    var base = filtered;
    if ready {
        base = sl_transmitted(input.screen, size, clip, dist, waves.bend, filtered);
        alpha = 1.0;
    }
    if !reflection_enabled {
        return vec4<f32>(base, alpha);
    }

    // The local interface determines both the reflected direction and
    // the fraction reflected, before we know what the ray can see.
    var tilt = waves.specular + input.normal.xz * 0.42;
    if footprint > SL_SWELL_START && wave_scale > 0.0 {
        tilt += sl_residual(world.xz, view, footprint);
    }
    let slope = sl_limit_reflection_slope(view, tilt);
    let normal = normalize(vec3<f32>(slope.x, 1.0, slope.y));
    let ray = reflect(view, normal);
    let cosine = clamp(-dot(normal, view), 0.0, 1.0);
    let fresnel = min(1.0, sl_water_fresnel(cosine) * water_reflect);

    // SSR confidence selects only the source of reflected light.
    var nearby = vec4<f32>(0.0);
    if trace {
        nearby = sl_coast(input.screen, size, clip, ray, footprint);
    }
    var reflected = nearby.rgb;
    if nearby.a < 1.0 {
        // Without sky access, fall back to the local colour on a miss.
        var sky = base;
        if skylight > 0.0 {
            sky = mix(base, sl_environment(ray, occ), skylight);
        }
        reflected = mix(sky, nearby.rgb, nearby.a);
    }
    // Rain changes the two rays and their Fresnel balance upstream.
    // A crest over a dark reflection should stay dark.
    return vec4<f32>(mix(base, reflected, fresnel), alpha);
}
