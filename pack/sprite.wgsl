// A repeated face ends at the last texel of its tile. Match Horizon's
// tile_uv at integer boundaries, including the far edge of a merged quad.
// Always differentiate the original unwrapped UVs before calling this.
fn sl_tile_uv(uv: vec2f) -> vec2f {
    return uv - max(ceil(uv) - 1.0, vec2f(0.0));
}

// Squared width of a screen pixel in texels on the requested grid.
// Rain samples the stored sprite. Relief uses the selected source grid.
fn sl_texel_span2(tx: vec2f, ty: vec2f, size: vec2f) -> f32 {
    let dx = tx * size;
    let dy = ty * size;
    return max(dot(dx, dx), dot(dy, dy));
}
