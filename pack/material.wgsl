// Shallows / native Horizon Shader API 0.2
// Keep the original light at each corner. Use the engine's fog curve in air and a single optical path in water.
override sun_shading: bool = true;
override ore_glow: bool = false;

// The atlas supplies a sprite ID. Gate the effect before looking at albedo.
// Apply a minimum radiance after lighting but before fog, without a light pass.
fn sl_ore(lit: vec3<f32>, input: MaterialInput) -> vec3<f32> {
    if !ore_glow || input.material == 0u || input.fluid != 0u || input.translucent { return lit; }
    let albedo = input.albedo.rgb;
    var glow = vec3<f32>(0.0);
    switch input.material {
        case 1u, 5u: {
            // Coloured veins in neutral stone or slightly blue deepslate.
            let hi = max(albedo.r, max(albedo.g, albedo.b));
            let lo = min(albedo.r, min(albedo.g, albedo.b));
            let chroma = hi - lo;
            let mask = smoothstep(0.12, 0.32, chroma / max(0.055, hi));
            // Filtered vein edges carry neutral host rock. Limit that component
            // in emission only. Iron and copper retain their pale metal tones.
            let excess = select(0.0, max(0.0, lo - 0.12 * chroma), input.material == 5u);
            glow = (albedo - vec3<f32>(excess)) * (0.72 * mask);
        }
        case 2u: {
            // Coal is darker than the host rock. Keep the glint subdued.
            let mask = 1.0 - smoothstep(0.017, 0.041, max(albedo.r, max(albedo.g, albedo.b)));
            let dim = 1.0 - smoothstep(0.05, 0.46, input.lit_tint.g);
            glow = (albedo + vec3<f32>(0.053, 0.062, 0.076)) * (mask * dim);
        }
        case 3u: {
            // Quartz and gold are much less green-deficient than netherrack.
            glow = albedo * (0.72 * smoothstep(0.084, 0.22, albedo.g));
        }
        case 4u: {
            // Only the lighter ridges on the two ancient debris sprites.
            glow = albedo * (0.68 * smoothstep(0.074, 0.18, albedo.g));
        }
        default: {}
    }
    return max(lit, glow);
}

// Diffuse contrast from data the original world already supplies. No texture reads.
// The mask fades in caves, at night, near lamps and during rain.
fn sl_shade(n: vec3<f32>, light: vec2<f32>, glow: f32) -> f32 {
    let day = clamp(5.0 * frame.sun_direction.y, 0.0, 1.0) * (1.0 - frame.rain);
    let behind = max(0.0, -dot(n, frame.sun_direction));
    let cover = min(1.0, 3.2 * (1.0 - light.y));
    let outdoor = light.y * (1.0 - light.x * light.x) * (1.0 - glow);
    return (0.17 * behind + 0.31 * cover) * outdoor * day;
}

fn material(input: MaterialInput) -> Surface {
    let original = input.albedo * vec4<f32>(input.lit_tint, 1.0);
    if frame.dimension != 0 {
        return sl_vanilla_fog(vec4<f32>(sl_ore(original.rgb, input), original.a), input.position);
    }
    var sun = SlSun(0.0, 0.0);
    if cast_shadows && frame.has_shadow == 1u && input.emission <= 0.0 {
        sun = sl_sun(input.position, input.normal, input.light, !input.translucent && input.fluid == 0u);
    }
    let occ = sun.occlusion;
    var shade = 0.0;
    if sun_shading {
        shade = sl_shade(input.normal, input.light, input.emission);
    }
    let shadow_factor = max(shade, 0.50 * occ);
    if input.fluid == 1u && sky_sheen {
        let scatter = input.lightmap * vec3<f32>(0.002, 0.038, 0.052)
                    + input.lit_tint * vec3<f32>(0.085, 0.112, 0.062);
        let body = scatter * (1.0 - shadow_factor);
        if sl_submerged() && input.position.y > 0.0 && input.normal.y < -0.70 {
            // All optical paths have already accounted for fog.
            return Surface(sl_underside(input, body));
        }
        return sl_scene_fog(sl_surface(input, body, occ), input.position);
    }
    let lit = original.rgb * (1.0 - shadow_factor);
    let sunlit = sl_sunlit(lit, input.albedo.rgb, sun.beam);
    let c = vec4<f32>(sl_ore(sunlit, input), original.a);
    return sl_scene_fog(c, input.position);
}
