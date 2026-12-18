// Shared by the material and entity stages. All positions are camera-relative.
override dive_haze: f32 = 1.0;
const SL_CLEAR_PATH: f32 = 0.85;

// Horizon fog = pack. Mirror the documented gamma blend everywhere except
// clear submersion. The near field and fully fogged terrain skip the powers.
fn sl_vanilla_fog(c: vec4<f32>, p: vec3<f32>) -> Surface {
    let f = vanilla_fog(p);
    if f <= 0.0 { return Surface(c); }
    if f >= 1.0 { return Surface(vec4<f32>(frame.fog_color, c.a)); }
    let power = vec3<f32>(1.0 / 2.2);
    let fg = pow(max(c.rgb, vec3<f32>(0.0)), power);
    let bg = pow(max(frame.fog_color, vec3<f32>(0.0)), power);
    return Surface(vec4<f32>(pow(mix(fg, bg, f), vec3<f32>(2.2)), c.a));
}

// The path is continuous across vertical walls.
// No material depends on a guessed water level. Fade the last silhouettes
// before the draw boundary regardless of the user's clarity preference.
fn sl_fog_below(c: vec3<f32>, metres: f32) -> vec3<f32> {
    if metres <= SL_CLEAR_PATH { return c; }
    let d = metres - SL_CLEAR_PATH;
    let vision = clamp(frame.night_vision, 0.0, 1.0);
    let limit = min(76.0 + 22.0 * vision, max(16.0, frame.fog_render.y));
    if metres >= limit { return sl_dive_light(); }
    let optical = d * (0.73 + 0.021 * min(d, 35.0)) * dive_haze * (1.0 - 0.55 * vision);
    let transmission = exp2(-vec3<f32>(0.082, 0.044, 0.036) * optical);
    let fade = 1.0 - smoothstep(0.58 * limit, limit, metres);
    let tint = 1.0 - vec3<f32>(0.26, 0.07, 0.0) * smoothstep(0.0, 6.0, d);
    return mix(sl_dive_light(), c * tint, transmission * fade);
}

fn sl_scene_fog(c: vec4<f32>, p: vec3<f32>) -> Surface {
    if !sl_submerged() {
        return sl_vanilla_fog(c, p);
    }
    let distance = length(p);
    // Upward rays spend part of their path in air. Keep a continuous gradient.
    let up = smoothstep(0.33, 0.73, p.y / max(distance, 0.001));
    let water_path = distance - up * 0.61 * max(0.0, distance - 4.0);
    return Surface(vec4<f32>(sl_fog_below(c.rgb, water_path), c.a));
}
