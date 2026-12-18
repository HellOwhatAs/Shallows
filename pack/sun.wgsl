// Horizon supplies the same shadow map to terrain and block entities.
override cast_shadows: bool = true;

struct SlSun {
    occlusion: f32,
    beam: f32,
}

// The vanilla sky channel estimates diffuse fill. Test direct visibility
// separately, even when torchlight outweighs this fill near a window.
fn sl_sun(p: vec3<f32>, n: vec3<f32>, light: vec2<f32>, receiver: bool) -> SlSun {
    let none = SlSun(0.0, 0.0);
    let r = frame.shadow_distance;
    let d2 = dot(p, p);
    if d2 >= r * r || light.y <= 0.0 { return none; }
    let l = frame.light_direction;
    let facing = dot(n, l);
    if facing <= 0.0 || l.y <= 0.02 { return none; }

    // Fill in the range where the original shadow term gets lost. Taper
    // near zero sky (deep interior) and keep open daylight unchanged.
    let daylight = receiver && frame.sun_direction.y > 0.0 && frame.eye_in == 0u;
    var access = 0.0;
    if daylight {
        access = smoothstep(0.0, 0.32, light.y) * (1.0 - smoothstep(0.58, 0.96, light.y))
               * (1.0 - frame.rain);
    }
    if light.y <= 0.32 && access <= 0.0 { return none; }
    let t = sqrt(d2) / max(r, 1.0);
    let fade = 1.0 - smoothstep(0.68, 0.97, t);
    if fade <= 0.0 { return none; }
    let day = select(0.24, 1.0, frame.sun_direction.y > 0.0);
    let strength = day * (1.0 - 0.85 * frame.rain) * smoothstep(0.02, 0.16, l.y);
    let skylit = smoothstep(0.32, 0.95, light.y) * (1.0 - 0.8 * light.x * light.x);
    let bias = frame.shadow_center_texel * (1.0 + (1.5 + 2.0 * t) * t);
    let q = shadow_position(p + (n * (1.15 - 0.45 * facing) + 0.65 * l) * bias);
    // One bilinear hardware comparison (2 x 2 PCF).
    let sun = textureSampleCompareLevel(shadow_map, shadow_sampler, q.xy, q.z);
    let occ = (1.0 - sun) * fade * strength * skylit * smoothstep(0.0, 0.22, facing);
    let beam = sun * fade * access * smoothstep(0.02, 0.18, min(l.y, facing));
    return SlSun(occ, beam);
}

// Preserve the texture and locally baked lighting, with a material-relative
// cap so that bright torchlit surfaces do not wash out in the sun.
fn sl_sunlit(lit: vec3<f32>, albedo: vec3<f32>, beam: f32) -> vec3<f32> {
    let extra = min(1.35 * lit, 0.36 * albedo);
    return lit + extra * vec3<f32>(1.0, 0.90, 0.74) * beam;
}
