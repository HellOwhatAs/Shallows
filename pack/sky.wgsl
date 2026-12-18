fn sky(input: SkyInput) -> vec4<f32> {
    if frame.dimension != 0 || frame.eye_in > 1u {
        return input.color;
    }
    let d = input.direction;
    var horizon = input.color.rgb;
    if sl_submerged() { horizon = sl_dive_light(); }
    return vec4<f32>(sl_dome(d, horizon), 1.0);
}
