fn sky(input: SkyInput) -> vec4<f32> {
    if frame.dimension != 0 || frame.eye_in > 1u {
        return input.color;
    }
    let d = input.direction;
    if sl_submerged() {
        // A sky pixel can be visible without any water fragment in front
        // of it. Gate the whole dome, including low sun, moon and clouds.
        let fog = sl_dive_light();
        let w = sl_dive_sky_weight(d.y);
        if w <= 0.0 { return vec4<f32>(fog, 1.0); }
        return vec4<f32>(mix(fog, sl_dome(d, fog), w), 1.0);
    }
    return vec4<f32>(sl_dome(d, input.color.rgb), 1.0);
}
