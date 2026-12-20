// Horizon provides a linear texture colour and straight alpha. A weather
// stage replaces the usual lightmap and fog, so estimate light once here.
// Column opacity already accounts for rain strength and camera distance.
fn weather(input: WeatherInput) -> vec4<f32> {
    let sky = input.light.y * input.light.y;
    let lamp = input.light.x * input.light.x;
    let daylight = mix(0.075, 1.0, sl_day()) * (1.0 - 0.38 * sl_storm());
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
    return vec4<f32>(tint * light, input.color.a * (0.52 * (1.0 - fog)));
}
