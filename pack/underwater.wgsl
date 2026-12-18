// Underwater view of a water surface. No screen-space marching.

override dive_reflection: f32 = 1.0;
override dive_angle: f32 = 62.0;

// Reconstruct the height above the camera from the original reversed depth.
// Position is camera-relative. Use homogeneous vectors so no translation is added.
fn sl_height(uv: vec2<f32>, depth: f32) -> f32 {
    let ndc = (uv - 0.5) * vec2<f32>(2.0, -2.0);
    let local = frame.projection_inverse * vec4<f32>(ndc, depth, 1.0);
    let relative = frame.view_inverse * vec4<f32>(local.xyz, 0.0);
    return relative.y / max(0.000001, local.w);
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
    let first = sl_depth(sl_pixel(uv0, size));
    if first <= 0.0 { return fallback; }
    let floor_y = sl_height(uv0, first);
    if floor_y >= p.y { return fallback; }
    let t = min(56.0, (p.y - floor_y) / -r.y);
    let probe = clip + slope * t;
    let uv = sl_uv(probe);
    let room = min(margin, sl_room(uv));
    if probe.w < 0.07 || room <= 0.0 { return fallback; }
    let px = sl_pixel(uv, size);
    let z = sl_depth(px);
    if z <= 0.0 { return fallback; }
    let h = sl_height(uv, z);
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

// Keep the camera pitch and ray direction separate. In a narrow well, easing
// towards the original image overhead prevents dragging the walls into the sky.
struct SlWindowShape {
    raised: f32,  // camera looking up
    reach: f32,   // fraction of the displacement retained for this ray
    limit: f32,   // cosine of the apparent critical angle
}

fn sl_window_shape(dir: vec3<f32>) -> SlWindowShape {
    let raised = smoothstep(0.57, 0.96, abs(frame.view_inverse[2].y));
    let reach = 1.0 - smoothstep(0.49, 0.72, dir.y + 0.26 * raised);
    return SlWindowShape(raised, reach, cos(radians(dive_angle)));
}

// Use one displacement for all layers. Scene depth never steers the lookup.
fn sl_window_uv(uv: vec2<f32>, dir: vec3<f32>, n: vec3<f32>, cosine: f32,
                k: f32, dist: f32, shape: SlWindowShape) -> vec2<f32> {
    let limit = shape.limit;
    let tilt = (cosine - dir.y) * water_bend;
    let incidence = clamp(dir.y + tilt, 0.0, 1.0);
    let elevation = max(0.0, incidence - limit) * (0.83 / (1.0 - limit));
    let bend = min(1.0, water_bend) * smoothstep(-0.41, -0.005, k);
    let normal = vec3<f32>(n.x * water_bend, n.y, n.z * water_bend);
    let ray = dir - normal * ((incidence - elevation) * bend);
    let proj = frame.projection * (frame.view * vec4<f32>(ray, 0.0));
    let delta = sl_uv(proj) - uv;
    // Each axis travels at most 1/(2*sqrt(curve)) of the available space.
    let room = select(uv, 1.0 - uv, delta > vec2<f32>(0.0));
    let ratio = abs(delta) / max(room, vec2<f32>(0.00001));
    let curve = vec2<f32>(1.85, 0.28 + shape.raised * 1.80);
    let scale = 1.0 / (1.0 + curve * ratio * ratio);
    let travel = delta * scale * select(0.0, 1.0, proj.w > 0.001);
    let projection = travel * (shape.reach / (1.0 + dist * 0.078));
    return uv + projection;
}

// Only sky lacks world fog. Within the clear zone even sky is unchanged.
fn sl_straight(px: vec2<i32>, dist: f32) -> vec3<f32> {
    let original = sl_scene(px);
    if dist > SL_CLEAR_PATH && sl_depth(px) <= 0.0 { return sl_fog_below(original, dist); }
    return original;
}

struct SlWindow {
    through: vec3<f32>, // weighted contribution, ready to add
    weight: f32,  // final reflected fraction
}

// A displaced sample below the surface would repeat the bank upright.
// Allocate its share to the reflected bed and, for reduced reflection,
// the unshifted pixel. Keep this decision out of the projection itself.
fn sl_window(input: MaterialInput, dest: vec2<f32>, size: vec2<f32>,
             dist: f32, reach: f32, weight: f32) -> SlWindow {
    let px = sl_pixel(dest, size);
    let z = sl_depth(px);
    if z <= 0.0 {
        return SlWindow(sl_fog_below(sl_scene(px), dist) * (1.0 - weight), weight);
    }
    let center = (vec2<f32>(px) + 0.5) / size;
    let height = sl_height(center, z) - input.position.y;
    let folded = 1.0 - smoothstep(0.0, 0.08 * reach, height);
    // The visible part uses the warped image. In the folded part, any
    // fraction left after reflection belongs to the original pixel.
    var through = vec3<f32>(0.0);
    if folded < 1.0 {
        through = sl_scene(px) * ((1.0 - folded) * (1.0 - weight));
    }
    if folded > 0.0 && dive_reflection < 1.0 {
        let original = sl_straight(sl_pixel(input.screen, size), dist);
        through += original * (folded * (1.0 - dive_reflection));
    }
    return SlWindow(through, mix(weight, dive_reflection, folded));
}

fn sl_underside(input: MaterialInput, body: vec3<f32>) -> vec4<f32> {
    let p = input.position;
    let dist = max(0.001, length(p));
    let dir = p / dist;
    let dims = textureDimensions(opaque_depth);
    let size = vec2<f32>(dims);
    let clip = frame.projection * (frame.view * vec4<f32>(p, 1.0));
    let ready = sl_opaque_ready(input.translucent, dims) && clip.w > 0.05;
    let shape = sl_window_shape(dir);
    let warp = water_bend > 0.0 && shape.reach > 0.0;
    if ready && !warp && dive_reflection == 0.0 {
        return vec4<f32>(sl_straight(sl_pixel(input.screen, size), dist), 1.0);
    }

    let pixel = sl_footprint(dist, max(0.01, p.y));
    let slope = sl_slopes(p.xz + frame.camera_position.xz, dist, pixel, pixel).bend;
    let tilt = slope - input.normal.xz * 0.42;
    let n = normalize(vec3<f32>(tilt.x, 1.0, tilt.y));
    let cosine = clamp(dot(n, dir), 0.0, 1.0);
    // An adjustable apparent critical angle. Use the same value for
    // the transition and for the transmitted ray, never for the reflected ray.
    let limit = shape.limit;
    let k = (cosine * cosine - limit * limit) / (1.0 - limit * limit);
    let tir = 1.0 - smoothstep(-0.028, 0.047, k);
    let edge = 1.0 - sqrt(clamp(k, 0.0, 1.0));
    let fresnel = 0.0204 + 0.9796 * edge * edge * edge * edge * edge;
    let weight = mix(fresnel, 1.0, tir) * dive_reflection;

    var window = SlWindow(vec3<f32>(0.0), weight);
    if ready && weight < 0.9999 {
        if warp {
            let dest = sl_window_uv(input.screen, dir, n, cosine, k, dist, shape);
            window = sl_window(input, dest, size, dist, shape.reach, weight);
        } else {
            window.through = sl_straight(sl_pixel(input.screen, size), dist) * (1.0 - weight);
        }
        if window.weight <= 0.0 { return vec4<f32>(window.through, 1.0); }
    }

    let r = reflect(dir, n);
    let open = clamp(frame.eye_light_smooth.y * sl_day(), 0.0, 1.0);
    let deep = sl_dive_light() * (0.62 + 0.35 * clamp(-r.y, 0.0, 1.0));
    let dark = deep + body * (0.17 + 0.25 * open);
    if !ready {
        return vec4<f32>(sl_fog_below(dark, dist), mix(0.13, 1.0, weight));
    }
    let reflected = sl_return_light(p, clip, r, size, dist, dark, open, window.weight);
    return vec4<f32>(window.through + reflected * window.weight, 1.0);
}
