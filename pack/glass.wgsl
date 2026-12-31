// Colour only the existing direct solar term, never ambient or local light.
override glass_sun: bool = false;

fn sl_glass_tint(p: vec3f, sun: SlLighting) -> vec3f {
    const CLEAR = vec3f(1.0);
    if !glass_sun || sun.direct <= 0.0 { return CLEAR; }
    let d2 = dot(p, p);
    // Keep inside the unfaded region of the shortest shadow range.
    if d2 >= 400.0 || frame.light_direction.y <= 0.16 { return CLEAR; }

    let q = sun.projected;
    let px = vec2i(q.xy * frame.shadow_resolution);
    let cover = textureLoad(shadow_color, px, 0);
    // Empty and fluid texels have alpha 1. Other casters have alpha <= .99.
    if cover.a >= 0.995 || cover.a <= 0.04 { return CLEAR; }

    // Horizon's built-in caster gives us a transmission colour, not an ID.
    let peak = max(cover.r, max(cover.g, cover.b));
    // Clamping only the denominator would make near-black greys look saturated.
    if peak <= 0.001 { return CLEAR; }
    let tint = cover.rgb / peak;
    let chroma = 1.0 - min(tint.r, min(tint.g, tint.b));
    if chroma <= 0.24 { return CLEAR; }

    // Only fetch depth for a coloured layer, and only tint receivers behind it.
    let z = textureLoad(shadow_map_translucent, px, 0);
    if z >= q.z { return CLEAR; }
    let near = 1.0 - smoothstep(144.0, 400.0, d2);
    // Direct light already reaches full strength on a sun-facing wall here.
    // Ease in the tint above the low-sun cutoff to avoid a sudden colour jump.
    let elevation = smoothstep(0.16, 0.22, frame.light_direction.y);
    let amount = smoothstep(0.24, 0.67, chroma) * smoothstep(0.04, 0.31, cover.a);
    return mix(CLEAR, tint, 0.94 * amount * near * elevation);
}
