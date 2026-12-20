// Shared by terrain, opaque entities and block entities. One map lookup gives both
// the shadow on existing skylight and the visibility of incident sunlight.
override sun_shading: bool = true;
override cast_shadows: bool = true;
override direct_sun: f32 = 1.50;

struct SlSun {
    occlusion: f32,
    direct: f32,
}

// Nearby surfaces use the shadow map. Beyond its reach, estimate
// exposure from the lightmap and keep the same directional response.
fn sl_sun(p: vec3<f32>, n: vec3<f32>, light: vec2<f32>, receiver: bool) -> SlSun {
    let none = SlSun(0.0, 0.0);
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
    if d2 < (0.97 * r) * (0.97 * r) {
        let t = sqrt(d2) / max(r, 1.0);
        let fade = 1.0 - smoothstep(0.68, 0.97, t);
        let bias = frame.shadow_center_texel * (1.0 + (1.5 + 2.0 * t) * t);
        let q = shadow_position(p + (n * (1.15 - 0.45 * facing) + 0.65 * l) * bias);
        let sun = textureSampleCompareLevel(shadow_map, shadow_sampler, q.xy, q.z);
        // Interpolated skylight can be fractional. Restore the full
        // shadow test by level one, even in a dim window recess.
        let access = smoothstep(0.0, 1.0 / 15.0, light.y);
        visibility = mix(visibility, sun * access, fade);
        let day = select(0.24, 1.0, frame.sun_direction.y > 0.0);
        let strength = day * (1.0 - 0.85 * frame.rain) * elevation;
        let skylit = smoothstep(0.32, 0.95, light.y) * (1.0 - 0.8 * light.x * light.x);
        occ = (1.0 - sun) * fade * strength * skylit * smoothstep(0.0, 0.22, facing);
    }
    if !direct || visibility <= 0.0 { return SlSun(occ, 0.0); }
    let incidence = facing * (2.0 - facing);
    let irradiance = direct_sun * (1.0 - frame.rain) * elevation * incidence;
    return SlSun(occ, visibility * irradiance);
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
}

// Only the direct term needs an opaque receiver. Water still uses the
// visibility of the light source. Don't multiply the two shade estimates.
fn sl_lighting(p: vec3<f32>, n: vec3<f32>, light: vec2<f32>, glow: f32,
               receiver: bool) -> SlLighting {
    // At low sun, the enclosing terrain can fall outside the caster
    // list. An empty map sample alone cannot prove a way out of a cave.
    // Use the receiver's skylight, independent of torches and the camera.
    if light.y <= 0.0 { return SlLighting(0.0, 0.0, 0.0); }
    var sun = SlSun(0.0, 0.0);
    if cast_shadows && frame.has_shadow == 1u && glow <= 0.0 {
        sun = sl_sun(p, n, light, receiver);
    }
    var shade = 0.0;
    if sun_shading && frame.sun_direction.y > 0.0 && frame.rain < 1.0 {
        shade = sl_shade(n, light, glow);
    }
    return SlLighting(max(shade, 0.50 * sun.occlusion), sun.occlusion, sun.direct);
}

// The lightmap already includes much of the daylight on an open plain.
// Credit part of the lightmap against the direct term and preserve highlights.
fn sl_sunlit(lit: vec3<f32>, surface: vec3<f32>, direct: f32) -> vec3<f32> {
    if direct <= 0.0 { return lit; }
    let extra = max(vec3<f32>(0.0), 0.84 * surface - 0.60 * lit);
    let headroom = max(vec3<f32>(0.0), vec3<f32>(1.0) - lit);
    return lit + min(extra * sl_solar() * direct, 0.82 * headroom);
}
