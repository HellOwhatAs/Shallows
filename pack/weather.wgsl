// Horizon provides a linear texture colour and straight alpha. A weather
// stage replaces the usual lightmap and fog, so estimate light once here.
// Column opacity already accounts for rain strength and camera distance.
fn weather(input: WeatherInput) -> vec4<f32> {
    let sky = input.light.y * input.light.y;
    let lamp = input.light.x * input.light.x;
    let day = sl_day();
    let daylight = mix(0.075, 1.0, day) * (1.0 - 0.38 * sl_storm());
    let light = max(max(lamp, sky * daylight), max(0.028, frame.night_vision * 0.78));
    let fog = vanilla_fog(input.position);
    if input.snow {
        // Keep the texture's hue and alpha, including across biome edges.
        return vec4<f32>(mix(input.color.rgb * light, frame.fog_color, fog), input.color.a);
    }
    // Desaturate toward a slightly cool grey. Preserve differences in
    // texture brightness without brightening every drop to paper white.
    let c = input.color.rgb;
    let grey = dot(c, vec3<f32>(0.24, 0.44, 0.32));
    let tint = mix(grey * vec3<f32>(0.88, 0.96, 1.03), c, 0.085);
    var rain = tint * light;
    // Rain columns lack the terrain's dynamic light. Both positions are
    // camera-relative. Match one level per block for the two nearest lights.
    // At full daylight and full local light, glint is zero and local * local <= 1.
    if frame.dynamic_light_count > 0u && (day < 1.0 || light < 1.0) {
        let a = frame.dynamic_lights[0];
        var level = a.w - distance(input.position, a.xyz);
        if frame.dynamic_light_count > 1u {
            let b = frame.dynamic_lights[1];
            level = max(level, b.w - distance(input.position, b.xyz));
        }
        let local = clamp(level, 0.0, 15.0) * (1.0 / 15.0);
        // Dark rain textures can silhouette against a lit ground plane even
        // at full light. Give droplets a bounded neutral highlight at night.
        let glint = min(0.48, 2.4 * grey) * (1.0 - day);
        let response = tint + (vec3<f32>(1.0) - tint) * glint;
        rain = max(rain, response * (local * local));
    }
    return vec4<f32>(rain, input.color.a * (0.52 * (1.0 - fog)));
}
