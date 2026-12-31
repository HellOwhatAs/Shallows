// A symmetric directional difference estimates
// the slope that matters for direct light. No stored normal or height maps.
override relief_distance: f32 = 8.0; // Blocks from the camera, 0 disables relief
override relief_grid: u32 = 0u; // Source grid, 16/32/64/128 texels per tile

// Standard UVs give a radius of 0.12 s / sqrt(s*s + 0.25*0.25),
// where s is the length of sunlight projected onto the face. The offset
// fades to zero at normal incidence. The outer ramp ends within 0.20 texel.
const SL_RELIEF_HALF_RAMP: f32 = 0.08;
const SL_RELIEF_OFFSET: f32 = 0.12;

// Horizon reports the storage dimensions, not the native sprite resolution.
fn sl_relief_size(extent: vec2f) -> vec2f {
    return min(extent, vec2f(f32(16u << min(relief_grid, 3u))));
}

// Keep the middle of a texel flat and soften the step at its edge.
// q is in texels, with integer coordinates at the texel centres.
fn sl_relief_uv(q: vec2f, size: vec2f) -> vec2f {
    let start = 0.5 - SL_RELIEF_HALF_RAMP;
    let v = floor(q) + 0.5 + smoothstep(vec2f(start), vec2f(1.0 - start), fract(q));
    return clamp(v, vec2f(0.5), size - 0.5) / size;
}

fn sl_relief(input: MaterialInput, sun: SlLighting) -> f32 {
    // Air and water share the same relief. The fluid surface itself is excluded below.
    if relief_distance <= 0.0 || !cast_shadows || direct_sun <= 0.0 ||
       frame.has_shadow == 0u || frame.eye_in > 1u || frame.sun_direction.y <= 0.0 ||
       frame.rain >= 1.0 { return 1.0; }

    // Only frame-wide exits may precede the quad derivatives. Differentiate
    // unwrapped coordinates so an atlas repeat has no seam in the tangent.
    let p = input.position;
    let tx = dpdx(input.uv);
    let ty = dpdy(input.uv);
    let px = dpdx(p);
    let py = dpdy(p);
    let d2 = dot(p, p);
    let limit2 = relief_distance * relief_distance;
    if sun.direct <= 0.0 || d2 >= limit2 || input.translucent ||
       input.fluid != 0u || input.emission > 0.0 || input.albedo.a < 0.99 { return 1.0; }

    // Use the same grid for sampling and the projected footprint.
    let extent = block_texture_size();
    let size = sl_relief_size(extent);
    let span2 = sl_texel_span2(tx, ty, size);
    // Stop before mip 1. Fade earlier for high-res packs and grazing views.
    if span2 >= 0.25 { return 1.0; }

    // Invert the screen-to-surface Jacobian only along the sunlight vector.
    // The signed area carries mirrored UVs. Cap stretched UVs and collapse
    // degenerate projections to zero instead of normalizing a zero vector.
    let n = input.normal;
    let t = cross(n, frame.light_direction);
    let det = dot(px, cross(py, n));
    let grad = tx * dot(py, t) - ty * dot(px, t);
    let norm2 = max(0.0625 * det * det + dot(grad, grad), 1.0e-24);
    let delta = grad * (sign(det) * SL_RELIEF_OFFSET * inverseSqrt(norm2));
    let uv = sl_tile_uv(input.uv);
    let q = uv * size - 0.5;
    let lod = log2(extent.x / size.x);
    let back = block_texture_level(sl_relief_uv(q - delta, size), lod);
    let front = block_texture_level(sl_relief_uv(q + delta, size), lod);

    // Lighter texels stand proud. Compress extreme contrasts (e.g. birch
    // bark), ignore transparent cutouts and keep the original albedo.
    let luma = vec3f(0.25, 0.625, 0.125);
    let diff = dot(back.rgb - front.rgb, luma);
    let avg = dot(back.rgb + front.rgb, luma) + 0.075;
    let slope = diff * inverseSqrt(avg * avg + 20.0 * diff * diff);
    // Distances are squared. At the default 8 blocks the fade still spans 4–8.
    let fade = (1.0 - smoothstep(0.25 * limit2, limit2, d2))
             * (1.0 - smoothstep(0.018, 0.25, span2));
    // Only ease the dark side of relief near normal incidence. The squared
    // tangent length reaches 0.5 at 45 degrees. Keep the shadow map untouched.
    let fill = 0.25 * (1.0 - smoothstep(0.0, 0.5, dot(t, t)));
    let detail = slope - fill * min(slope, 0.0);
    return 1.0 + 4.2 * detail * fade * (back.a * front.a);
}
