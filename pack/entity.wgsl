// Use Horizon's lightmap, tint and directional shade. In particular a hit
// flash is composited in display space, before the lightmap is applied.
fn entity(input: EntityInput) -> Surface {
    var base = input.albedo.rgb * input.tint.rgb * input.shade;
    let gamma = vec3<f32>(1.0 / 2.2);
    let power = vec3<f32>(2.2);
    if input.overlay.a > 0.0 {
        let surface = pow(max(base, vec3<f32>(0.0)), gamma);
        let flash = pow(max(input.overlay.rgb, vec3<f32>(0.0)), gamma);
        base = pow(mix(surface, flash, input.overlay.a), power);
    }
    var light = input.lightmap;
    if any(input.colored_light > vec3<f32>(0.0)) {
        let sum = pow(light, gamma) + pow(max(input.colored_light, vec3<f32>(0.0)), gamma);
        light = pow(min(vec3<f32>(1.0), sum), power);
    }
    var rgb = base * light;
    // Horizon routes ordinary entities (0) and block entities (1)
    // here. Leave emissive layers, blended effects and other kinds alone.
    if frame.dimension == 0 && input.kind <= 1u && !input.full_light && !input.translucent {
        let sun = sl_lighting(input.position, input.normal, input.light, 0.0, true);
        rgb = sl_sunlit(rgb * (1.0 - sun.darkening), base, base, sun, input.light.y, true, vec3f(1.0));
    }
    let c = vec4<f32>(rgb, input.albedo.a * input.tint.a);
    // Hands are drawn in a separate projection after the world.
    if input.kind == 3u { return sl_vanilla_fog(c, input.position); }
    return sl_scene_fog(c, input.position);
}
