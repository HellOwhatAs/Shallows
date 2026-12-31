// Shared by terrain, opaque entities and block entities. One visibility estimate gives both
// the shadow on existing skylight and the visibility of incident sunlight.
override sun_shading: bool = true;
override cast_shadows: bool = true;
// Choice indices: Crisp, Soft, Softer. Horizon specializes this per pipeline.
override shadow_filter: u32 = 1u;
override direct_sun: f32 = 1.50;
// Off, Warm & Cool, Vivid. Toning never controls the shadow pass.
override daylight_stage: u32 = 2u;

struct SlSun {
    occlusion: f32,
    direct: f32,
    projected: vec3f,   // existing biased shadow position, zero outside the map
}

// A tap is one hardware-filtered comparison (2x2 PCF). Pair consecutive
// texels along each axis so wider kernels still use that interpolation.
fn sl_shadow_tap(q: vec3<f32>) -> f32 {
    return textureSampleCompareLevel(shadow_map, shadow_sampler, q.xy, q.z);
}

fn sl_shadow_visibility(q: vec3<f32>, d2: f32) -> f32 {
    let limit = select(32.0, 14.0, shadow_filter == 1u);
    if shadow_filter == 0u || d2 >= limit * limit {
        return sl_shadow_tap(q);
    }
    let size = max(frame.shadow_resolution, 1.0);
    if shadow_filter == 1u {
        // Fixed equilateral triangle in shadow texels. Its centre stays at q
        // and its second moment is independent of the edge orientation.
        // Shrinking all three offsets to zero gives the original sample.
        let r = (0.82 / size) * (1.0 - smoothstep(8.0 * 8.0, 14.0 * 14.0, d2));
        let a = sl_shadow_tap(q + r * vec3<f32>( 1.0,  0.0,        0.0));
        let b = sl_shadow_tap(q + r * vec3<f32>(-0.5,  0.8660254,  0.0));
        let c = sl_shadow_tap(q + r * vec3<f32>(-0.5, -0.8660254,  0.0));
        return (a + b + c) * (1.0 / 3.0);
    }
    // Pair adjacent taps of a separable [1, 2, 1] tent using bilinear PCF.
    // Fade the weights to the original sample between 24 and 32 blocks.
    let uv = q.xy * size - 0.5;
    let f = fract(uv);
    let origin = q.xy - f / size;
    let h = max(0.0001, 1.0 - smoothstep(24.0 * 24.0, 32.0 * 32.0, d2));
    // [h, 4-2h, h]. The small lower bound on h keeps both pairs nonzero.
    let lo = (4.0 - h) - (4.0 - 2.0 * h) * f;
    let hi = 4.0 - lo;
    let a = origin + ((f - 1.0) * h / lo) / size;
    let b = origin + (1.0 + f * h / hi) / size;
    let top = lo.x * sl_shadow_tap(vec3<f32>(a, q.z)) +
              hi.x * sl_shadow_tap(vec3<f32>(b.x, a.y, q.z));
    let bottom = lo.x * sl_shadow_tap(vec3<f32>(a.x, b.y, q.z)) +
                 hi.x * sl_shadow_tap(vec3<f32>(b, q.z));
    return (lo.y * top + hi.y * bottom) * (1.0 / 16.0);
}

// Nearby surfaces use the shadow map. Beyond its reach, estimate
// exposure from the lightmap and keep the same directional response.
fn sl_sun(p: vec3<f32>, n: vec3<f32>, light: vec2<f32>, receiver: bool) -> SlSun {
    let none = SlSun();
    let l = frame.light_direction;
    let facing = dot(n, l);
    let daylight = receiver && frame.sun_direction.y > 0.0;
    let direct = daylight && direct_sun > 0.0 && frame.rain < 1.0;
    if l.y <= 0.02 || facing <= 0.0 { return none; }
    if light.y <= 0.32 && !direct { return none; }

    let d2 = dot(p, p);
    let r = frame.shadow_distance;
    let elevation = smoothstep(0.02, 0.16, l.y);
    var visibility = smoothstep(0.68, 1.0, light.y);
    var occ = 0.0;
    var projected = vec3f(0.0);
    if d2 < (0.97 * r) * (0.97 * r) {
        let t = sqrt(d2) / max(r, 1.0);
        let fade = 1.0 - smoothstep(0.68, 0.97, t);
        let bias = frame.shadow_center_texel * (1.0 + (1.5 + 2.0 * t) * t);
        let q = shadow_position(p + (n * (1.15 - 0.45 * facing) + 0.65 * l) * bias);
        let sun = sl_shadow_visibility(q, d2);
        projected = q;
        // Interpolated skylight can be fractional. Restore the full
        // shadow test by level one, even in a dim window recess.
        let access = smoothstep(0.0, 1.0 / 15.0, light.y);
        visibility = mix(visibility, sun * access, fade);
        let day = select(0.24, 1.0, frame.sun_direction.y > 0.0);
        let strength = day * (1.0 - 0.85 * frame.rain) * elevation;
        let skylit = smoothstep(0.32, 0.95, light.y);
        occ = (1.0 - sun) * fade * strength * skylit * smoothstep(0.0, 0.22, facing);
    }
    if !direct || visibility <= 0.0 { return SlSun(occ, 0.0, projected); }
    let incidence = facing * (2.0 - facing);
    let irradiance = direct_sun * (1.0 - frame.rain) * elevation * incidence;
    return SlSun(occ, visibility * irradiance, projected);
}

// Diffuse contrast from data the original world already supplies. No texture reads.
// The mask fades in caves, at night, near lamps and during rain.
fn sl_shade(n: vec3<f32>, light: vec2<f32>, glow: f32) -> f32 {
    let day = clamp(5.0 * frame.sun_direction.y, 0.0, 1.0) * (1.0 - frame.rain);
    let behind = max(0.0, -dot(n, frame.sun_direction));
    let cover = min(1.0, 3.2 * (1.0 - light.y));
    let outdoor = light.y * (1.0 - light.x * light.x) * (1.0 - glow);
    return (0.17 * behind + 0.31 * cover) * outdoor * day;
}

struct SlLighting {
    darkening: f32,   // shadow on the existing lightmap, including back faces
    occlusion: f32,   // only mapped occlusion masks reflected sun and moon
    direct: f32,
    projected: vec3f,   // existing biased shadow position, zero outside the map
}

// Only the direct term needs an opaque receiver. Water still uses the
// visibility of the light source. Don't multiply the two shade estimates.
fn sl_lighting(p: vec3<f32>, n: vec3<f32>, light: vec2<f32>, glow: f32,
               receiver: bool) -> SlLighting {
    // At low sun, the enclosing terrain can fall outside the caster
    // list. An empty map sample alone cannot prove a way out of a cave.
    // Use the receiver's skylight, independent of torches and the camera.
    if light.y <= 0.0 { return SlLighting(); }
    var sun = SlSun();
    if cast_shadows && frame.has_shadow == 1u && glow <= 0.0 {
        sun = sl_sun(p, n, light, receiver);
    }
    var shade = 0.0;
    if sun_shading && frame.sun_direction.y > 0.0 && frame.rain < 1.0 {
        shade = sl_shade(n, light, glow);
    }
    // A lamp can fill a diffuse shadow without revealing a blocked sun or moon.
    let mapped = 0.50 * sun.occlusion * (1.0 - 0.8 * light.x * light.x);
    return SlLighting(max(shade, mapped), sun.occlusion, sun.direct, sun.projected);
}

fn sl_tone_room(c: vec3f) -> f32 {
    return max(0.0, 1.0 - 1.15 * max(c.r, max(c.g, c.b)));
}

// Keep the baked face contrast in the lightmap and its fill. Only the
// sun's diffuse colour and warm tint use the direction-neutral surface.
fn sl_sunlit(lit: vec3f, surface: vec3f, sun_surface: vec3f, sun: SlLighting,
             skylight: f32, apply_tone: bool, transmission: vec3f) -> vec3f {
    let direct = sun.direct;
    if direct <= 0.0 && sun.darkening <= 0.0 { return lit; }

    var ambient = lit;
    var tone = 0.0;
    if daylight_stage > 0u && apply_tone && frame.eye_in == 0u {
        let clear = (1.0 - max(frame.blindness, frame.darkness)) * (1.0 - frame.rain);
        let day = smoothstep(0.0, 0.32, frame.sun_direction.y) * clear;
        tone = skylight * day;
        // Local lights already soften darkening in sl_lighting.
        ambient += lit * vec3<f32>(-0.30, 0.0, 0.42) * (sun.darkening * (tone * sl_tone_room(surface)));
    }
    if direct <= 0.0 { return ambient; }

    var tint = vec3<f32>(0.0);
    if tone > 0.0 {
        const WARM = vec3<f32>(0.78, 0.67, 0.41);
        var warm = sun_surface * WARM;
        if daylight_stage == 2u {
            const SAT = 0.25;
            let grey = dot(sun_surface, SAT * vec3<f32>(0.213, 0.715, 0.072));
            warm = max(sun_surface * (WARM + SAT) - grey, sun_surface * (WARM - 0.31));
        }
        tint = warm * (tone * sl_tone_room(sun_surface) * min(direct * (2.0 / 3.0), 1.0));
    }

    // Limit the fill after relief so brighter texel edges cannot subtract
    // more light than a torch adds. The sun itself stays additive.
    let incoming = direct * transmission;
    let fill = min(0.60 * incoming, vec3f(0.90)) * (surface - ambient);
    let diffuse = max(vec3f(0.0), fill + 0.24 * incoming * sun_surface);
    let limit = 0.82 * max(vec3<f32>(0.0), vec3<f32>(1.0) - ambient);
    return ambient + min(diffuse * sl_solar() + tint * transmission, limit);
}
