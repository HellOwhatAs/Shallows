// Red and green hold water slopes. Blue and alpha hold cloud relief and column density.
override cloud_amount: f32 = 0.45;

fn sl_day() -> f32 {
    return smoothstep(-0.125, 0.19, frame.sun_direction.y);
}

fn sl_sunset() -> f32 {
    let sy = frame.sun_direction.y;
    return (1.0 - smoothstep(0.04, 0.38, abs(sy))) * smoothstep(-0.16, 0.015, sy);
}

fn sl_solar() -> vec3<f32> {
    return mix(vec3<f32>(1.0, 0.38, 0.12), vec3<f32>(1.0, 0.94, 0.79),
               smoothstep(0.01, 0.43, frame.sun_direction.y));
}

fn sl_sky_base(d: vec3<f32>, day: f32, dusk: f32, mu: f32) -> vec3<f32> {
    let low = 1.0 - max(0.0, d.y);
    let low2 = low * low;
    let haze = low2 * low2;
    let toward = max(0.0, mu);
    let lens = toward * toward * toward;
    let top = mix(vec3<f32>(0.0021, 0.0046, 0.017), vec3<f32>(0.044, 0.182, 0.51), day);
    let rim = mix(vec3<f32>(0.014, 0.031, 0.074), vec3<f32>(0.49, 0.72, 0.91), day);
    var air = mix(top, rim, haze);
    let rose = mix(vec3<f32>(0.34, 0.197, 0.39), vec3<f32>(1.0, 0.303, 0.106), lens);
    air = mix(air, rose, dusk * low2 * (0.65 + 0.32 * lens));
    let veil = mix(vec3<f32>(0.008, 0.013, 0.024), vec3<f32>(0.24, 0.29, 0.34), day)
             * (1.0 - 0.51 * frame.thunder);
    return mix(air, veil, frame.rain * 0.87);
}

override cloud_speed: f32 = 1.00;

fn sl_cloud_uv(d: vec3<f32>) -> vec2<f32> {
    // Advect 5.92 blocks per second. Integer wind cycles avoid jumps on
    // the hourly clock wrap at every 0.1 speed increment.
    let drift = vec2<f32>(-20.0, 10.0) * (frame.time * (cloud_speed / 3600.0));
    let proj = d.xz * (0.338 / (max(d.y, 0.0) + 0.275));
    return proj + frame.camera_position.xz * 0.00105 + drift;
}

override cloud_thickness: f32 = 1.00;

// Coverage changes on the existing moving field, including in reflections.
// A thunder signal left over when rain stops must not darken a clear sky.
fn sl_storm() -> f32 {
    return frame.rain * frame.thunder;
}

fn sl_cover() -> f32 {
    let fair = 0.720 - 0.61 * cloud_amount;
    let wet = -0.094 - 0.11 * cloud_amount - 0.055 * frame.thunder;
    return mix(fair, wet, frame.rain);
}

// Column mass and a moving erosion field. Thin channels can cross the core.
fn sl_cloud_profile(p: vec2<f32>, d: vec3<f32>, cut: f32) -> vec2<f32> {
    let low = textureSampleLevel(sl_field, sl_field_sampler, p, 0.0).ab;
    // The remaining terms add at most 0.46 * 0.19 + 0.50 * 0.43.
    if low.x < cut - 0.31 {
        return vec2<f32>(0.0);
    }
    let wind = vec2<f32>(-10.0, 0.0) * (frame.time * (cloud_speed / 3600.0));
    let skew = vec2<f32>(2.0 * p.x - p.y, p.x + 2.0 * p.y);
    let erode = textureSampleLevel(sl_field, sl_field_sampler, skew + wind, 0.0).ab;
    let detail = dot(erode, vec2<f32>(0.55, 0.45));
    // Ease fine erosion as gaps fill in. Retain the large-scale silhouette.
    let column = max(0.0, low.x + (low.y - 0.54) * 0.19 + (detail - 0.50) * (0.43 - 0.25 * frame.rain) - cut);
    // Optical depth in base-2 units. No opaque plateau at the coverage cut.
    let tau = column * column * (16.5 - 3.0 * d.y + 5.5 * frame.rain) * cloud_thickness;
    let opacity = (1.0 - exp2(-tau)) * smoothstep(0.026, 0.18, d.y);
    return vec2<f32>(opacity, tau);
}

fn sl_cloud_visible(y: f32) -> bool {
    return cloud_amount > 0.0 && y > 0.026;
}

fn sl_moon_light() -> f32 {
    return abs(1.0 - f32(frame.moon_phase) * 0.25);
}

// Shared by submerged sky, surface, terrain and entity lighting.
// Keep a little biome tint but bound even the fully adapted blue channel.
fn sl_dive_light() -> vec3<f32> {
    let skylight = clamp(frame.eye_light_smooth.y, 0.0, 1.0);
    let day = sl_day() * (1.0 - 0.43 * frame.rain);
    let light = max(0.050 + day * (0.045 + 0.90 * skylight), frame.night_vision * 0.74);
    return (vec3<f32>(0.008, 0.095, 0.143) + 0.009 * min(frame.fog_color, vec3<f32>(1.0))) * light;
}

// Shared by the water surface, submerged sky, terrain and entities.
override sky_sheen: bool = true;

fn sl_submerged() -> bool {
    return sky_sheen && frame.dimension == 0 && frame.eye_in == 1u && frame.fog_environment.x < 0.0
        && frame.blindness <= 0.0 && frame.darkness <= 0.0;
}

// Bare background beyond finite water and terrain should meet the same fog.
// Finish the blend before the widest normal underwater viewing window (72 deg).
fn sl_dive_sky_weight(up: f32) -> f32 {
    return smoothstep(0.12, 0.22, up);
}
