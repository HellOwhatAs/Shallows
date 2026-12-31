// Shallows / native Horizon Shader API 0.2
// Keep the original light at each corner. Use the engine's fog curve in air and a single optical path in water.
override ore_glow: bool = false;

// The atlas supplies a sprite ID. Gate the effect before looking at albedo.
// Apply a minimum radiance after lighting but before fog, without a light pass.
fn sl_ore(lit: vec3<f32>, albedo: vec3<f32>, input: MaterialInput) -> vec3<f32> {
    if !ore_glow || input.material == 0u || input.material > 5u || input.fluid != 0u || input.translucent { return lit; }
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

// Undo the baked wall shade for sunlight. The reciprocals of 0.6^2.2 (E/W)
// and 0.8^2.2 (N/S) are the same for near and distant terrain. Keep the
// sprite as a ceiling for models that opt out of vanilla face shading.
fn sl_sun_surface(albedo: vec3f, shaded: vec3f, normal: vec3f) -> vec3f {
    let ew = select(1.0, 3.076573, abs(normal.x) > 0.998);
    let gain = select(ew, 1.633812, abs(normal.z) > 0.998);
    return min(albedo, shaded * gain);
}

fn material(input: MaterialInput) -> Surface {
    let original = input.albedo * vec4<f32>(input.lit_tint, 1.0);
    if frame.dimension != 0 {
        return sl_vanilla_fog(vec4<f32>(sl_ore(original.rgb, input.albedo.rgb, input), original.a), input.position);
    }
    let opaque = !input.translucent && input.fluid == 0u;
    let sun = sl_lighting(input.position, input.normal, input.light, input.emission, opaque);
    let relief = sl_relief(input, sun);
    // Leave the rain lookup after relief to shorten the lifetime of its colour.
    // Both helpers take derivatives before any divergent water exit.
    let drop = sl_drop(input);
    if input.fluid == 1u && sky_sheen {
        let scatter = input.lightmap * vec3<f32>(0.002, 0.038, 0.052)
                    + input.lit_tint * vec3<f32>(0.085, 0.112, 0.062);
        let body = scatter * (1.0 - sun.darkening);
        if sl_submerged() {
            // The opaque scene already includes underwater fog.
            if input.position.y > 0.0 && input.normal.y < -0.70 {
                return Surface(sl_underside(input, body));
            }
            return Surface(sl_inner_face(input, body));
        }
        return sl_scene_fog(sl_surface(input, body, sun.occlusion), input.position);
    }
    let lit = drop.rgb * input.lit_tint * (1.0 - sun.darkening);
    // The baked vertex colour carries biome tint, face shading and AO.
    let surface = drop.rgb * input.shaded_tint.rgb;
    let sun_surface = sl_sun_surface(drop.rgb, surface, input.normal);
    let transmission = sl_glass_tint(input.position, sun) * relief;
    let sunlit = sl_sunlit(lit, surface, sun_surface, sun, input.light.y,
                           opaque && input.emission <= 0.0, transmission);
    // Use the same displaced texel for the vein mask and the lit surface.
    let c = vec4<f32>(sl_drop_light(sl_ore(sunlit, drop.rgb, input), drop.a), original.a);
    return sl_scene_fog(c, input.position);
}
