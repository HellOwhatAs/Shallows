"""Source and package checks. No Horizon installation is required."""
from copy import deepcopy
from io import BytesIO
import re
import tomllib
import unittest
from zipfile import ZipFile

import build


class ShallowsRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = tomllib.loads((build.PACK / build.MANIFEST).read_text(encoding="utf-8"))
        cls.files = build.inputs(cls.cfg)
        cls.material = "\n".join(cls.files[path].decode() for path in build.stage_paths(cls.cfg, "material"))

    def test_release_defaults(self):
        opts = build.index(self.cfg["options"])
        self.assertEqual(len(opts), 30)
        self.assertNotIn("terrain_mirror", opts)
        self.assertNotIn("reflection", self.cfg)
        self.assertNotIn("post", self.cfg)
        self.assertEqual(self.cfg["sky"]["sun_path_rotation"], -15.0)
        self.assertNotIn("scale", self.cfg["sky"])
        for key, default in {"relief_distance": 8.0, "relief_grid": "16x", "glass_sun": False, "shadow_filter": "Soft",
                             "daylight_stage": "Vivid", "sky_sheen": True, "cast_shadows": True, "sun_shading": True,
                             "screen_reflection": True, "ore_glow": False,
                             "dive_reflection": 1.0, "water_bend": 1.0,
                             "map_size": "1536", "map_range": "64", "dive_angle": 62.0,
                             "wave_size": 1.6, "wave_scale": 0.9, "wave_filter": 1.0,
                             "wave_speed": 1.0, "water_reflect": 1.0, "rain_ripples": 1.2, "rain_density": 1.5}.items():
            self.assertEqual(opts[key]["default"], default, key)

    def test_relief_range_controls_direct_only(self):
        opts = build.index(self.cfg["options"])
        self.assertNotIn("block_relief", opts)
        self.assertNotIn("sl_edge_detail", self.material)
        slider = opts["relief_distance"]
        self.assertEqual(slider["type"], "float")
        self.assertEqual((slider["min"], slider["max"], slider["step"]), (0.0, 48.0, 1.0))

    def test_localized_choices_keep_indices(self):
        text = (build.PACK / build.MANIFEST).read_text(encoding="utf-8")
        zh = tomllib.loads(build.ZH_CN.read_text(encoding="utf-8"))
        choices = {
            "shadow_filter": (1, ["Crisp", "Soft", "Softer"], ["硬朗", "柔和", "更柔和"]),
            "daylight_stage": (2, ["Off", "Warm & Cool", "Vivid"], ["关闭", "冷暖", "鲜明"]),
            "relief_grid": (0, ["16x", "32x", "64x", "128x"], ["16×", "32×", "64×", "128×"]),
        }
        for lang, source in enumerate((text, build.localize(text, zh))):
            cfg = tomllib.loads(source)
            build.validate(cfg, self.files)
            for key, (default, *labels) in choices.items():
                opt = build.index(cfg["options"])[key]
                self.assertEqual(opt["type"], "choice")
                self.assertEqual(opt["values"], labels[lang])
                self.assertEqual(opt["default"], labels[lang][default])

    def test_malformed_option_types_and_fields(self):
        for key, field, value in (("cast_shadows", "default", 1), ("cloud_thickness", "default", True),
                                  ("relief_distance", "max", float("inf")), ("direct_sun", "step", float("nan")),
                                  ("shadow_filter", "min", 0), ("sun_shading", "values", ["A", "B"]),
                                  ("map_size", "values", [256, 512, 1536])):
            cfg = deepcopy(self.cfg)
            build.index(cfg["options"])[key][field] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                build.validate(cfg, self.files)

    def test_unknown_override_identifies_the_setting(self):
        broken = self.files.copy()
        broken["relief.wgsl"] += b"\noverride bogus_option: bool = true;\n"
        with self.assertRaisesRegex(ValueError, "bogus_option"):
            build.validate(self.cfg, broken)

    def test_missing_choice_translation(self):
        text = (build.PACK / build.MANIFEST).read_text(encoding="utf-8")
        for key in ("daylight_stage", "shadow_filter", "relief_grid"):
            zh = tomllib.loads(build.ZH_CN.read_text(encoding="utf-8"))
            del zh["options"][key]["values"]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                build.localize(text, zh)

    def test_choice_indices_and_labels_are_checked(self):
        cfg = deepcopy(self.cfg)
        build.index(cfg["options"])["shadow_filter"]["default"] = "Crisp"
        with self.assertRaisesRegex(ValueError, "choice differ"):
            build.validate(cfg, self.files)
        text = (build.PACK / build.MANIFEST).read_text(encoding="utf-8")
        for bad in (["硬朗", "柔和"], ["硬朗", "柔和", "柔和"], ["硬朗", "", "更柔和"]):
            zh = tomllib.loads(build.ZH_CN.read_text(encoding="utf-8"))
            zh["options"]["shadow_filter"]["values"] = bad
            with self.assertRaisesRegex(ValueError, "choice labels"):
                build.localize(text, zh)

    def test_daylight_is_a_colour_adjustment(self):
        sun = self.files["sun.wgsl"].decode()
        response = sun[sun.index("fn sl_sunlit("):]
        self.assertNotRegex(response, r"texture(?:Load|Sample|Gather)|fog_color|sl_sun\(|sl_lighting\(")
        self.assertNotIn("highlight_test", sun)
        self.assertNotIn("light.x", response)
        self.assertIn("skylight: f32", response)
        self.assertEqual(response.count("sl_solar("), 1)
        for stage in ("material", "entity"):
            code = self.files[self.cfg[stage]["file"]].decode()
            self.assertEqual(code.count("sl_sunlit("), 1)
            self.assertNotRegex(code, r"sl_(?:tone|direct)\(")

    def test_menu_and_saved_settings(self):
        # The order of controls on screen is independent of the persisted slots.
        saved = [
            "cloud_amount", "cloud_thickness", "cloud_speed",
            "sun_shading", "cast_shadows", "map_size", "map_range",
            "sky_sheen", "screen_reflection", "water_reflect", "water_bend", "water_opacity",
            "wave_scale", "wave_size", "wave_speed", "wave_filter",
            "dive_haze", "dive_reflection", "dive_angle", "ore_glow", "direct_sun",
            "rain_ripples", "rain_density", "ground_drops", "drop_glint", "daylight_stage", "shadow_filter", "glass_sun",
            "relief_distance", "relief_grid",
        ]
        self.assertEqual([o["id"] for o in self.cfg["options"]], saved)
        groups = {
            "lighting": ["daylight_stage", "direct_sun", "relief_distance", "relief_grid", "sun_shading", "ore_glow"],
            "shadows": ["cast_shadows", "shadow_filter", "map_size", "map_range", "glass_sun"],
            "surface": ["sky_sheen", "water_bend", "water_opacity", "water_reflect", "screen_reflection"],
            "waves": ["wave_scale", "wave_size", "wave_speed", "wave_filter"],
            "dive": ["dive_haze", "dive_angle", "dive_reflection"],
            "rain": ["rain_ripples", "rain_density", "ground_drops", "drop_glint"],
            "sky": ["cloud_amount", "cloud_thickness", "cloud_speed"],
        }
        home, *pages = self.cfg["pages"]
        self.assertEqual((home["id"], home["columns"]), ("main", 2))
        self.assertEqual(home["items"], ["page:" + key for key in groups])
        self.assertEqual({p["id"]: p["items"] for p in pages}, groups)
        self.assertTrue(all(p["columns"] == 1 for p in pages))

    def test_rain_control_and_texture(self):
        # Saved setting indices up to and including Direct Sunlight must not move.
        slider = self.cfg["options"][21]
        self.assertEqual(slider["id"], "rain_ripples")
        self.assertEqual([slider[k] for k in ("min", "default", "max", "step")], [0, 1.2, 2, .05])
        density = self.cfg["options"][22]
        self.assertEqual(density["id"], "rain_density")
        self.assertEqual([density[k] for k in ("min", "default", "max", "step")], [.5, 1.5, 2, .5])
        self.assertEqual(build.index(self.cfg["pages"])["rain"]["items"][:2],
                         ["rain_ripples", "rain_density"])
        rain = build.index(self.cfg["textures"])["sl_rain_map"]
        self.assertEqual([rain[k] for k in ("file", "filter", "wrap")], ["rain.png", "linear", "clamp"])
        image = self.files[rain["file"]]
        # PNG IHDR. Alpha stores the rank-biased second moment of crest arrival.
        self.assertEqual(image[16:26], (8 * 162).to_bytes(4, "big") + (8 * 162 + 8).to_bytes(4, "big") + bytes((8, 6)))

    def test_air_side_ripples_use_only_reflection_and_transmission(self):
        top = self.files["surface.wgsl"].decode().split("fn sl_surface(")[1]
        self.assertIn("waves.specular += rain", top)
        self.assertIn("waves.bend += 0.85 * rain", top)
        self.assertNotIn("sl_rain_gloss(", top)
        self.assertNotIn("sl_sky_base(", top)
        self.assertIn("sl_rain_gloss(rain)", self.files["underwater.wgsl"].decode())
        self.assertEqual(self.cfg["weather"]["file"], "weather.wgsl")
        self.assertNotIn(b"textureSample", self.files["weather.wgsl"])

    def test_rain_range_guard_precedes_sampling(self):
        slope = self.files["water.wgsl"].decode().split("fn sl_rain_slope(")[1].split("fn sl_rain_gloss(")[0]
        early, rest = slope.split("return vec2<f32>(0.0);", 1)
        self.assertIn("dist >= 8.0", early)
        self.assertNotRegex(early, r"texture|sl_rain_|sl_contact")
        self.assertIn("smoothstep(6.0, 8.0, dist)", rest)
        self.assertIn("sl_rain_layer(", rest)

    def test_fixed_window_and_sky_only_scattering(self):
        dive = self.files["underwater.wgsl"].decode()
        view = dive.split("fn sl_underside(")[1]
        self.assertIn("let limit = cos(radians(dive_angle));", view)
        self.assertIn("let k = (cosine * cosine - limit * limit) / (1.0 - limit * limit);", view)
        self.assertEqual(dive.count("sl_sky_through_water("), 2)
        scatter, straight = dive.split("fn sl_sky_through_water(")[1].split("fn sl_straight(")
        self.assertNotRegex(scatter, r"texture|sl_(?:depth|scene|dome|clouds)\(")
        block = straight.split("if z <= 0.0 {")[1].split("}")[0]
        self.assertIn("sl_sky_through_water(", block)

    def test_ore_sprites_and_control(self):
        self.assertEqual(self.cfg["options"][19]["id"], "ore_glow")
        self.assertIn("ore_glow", build.index(self.cfg["pages"])["lighting"]["items"])
        self.assertNotIn("lights", self.cfg)
        expected = {
            "block/nether_gold_ore": 3, "block/nether_quartz_ore": 3,
            "block/ancient_debris_side": 4, "block/ancient_debris_top": 4,
        }
        for host in ("", "deepslate_"):
            for ore in ("coal", "diamond", "iron", "gold", "copper", "emerald", "lapis", "redstone"):
                expected[f"block/{host}{ore}_ore"] = {"coal": 2, "iron": 1, "copper": 1}.get(ore, 5)
        pairs = [(sprite, group["id"]) for group in self.cfg["materials"] if group["id"] <= 5
                 for sprite in group["sprites"]]
        self.assertCountEqual(pairs, expected.items())
        m = self.files["material.wgsl"].decode()
        self.assertIn("if !ore_glow || input.material == 0u", m)
        self.assertIn("sl_ore(original.rgb, input.albedo.rgb, input)", m)
        self.assertIn("sl_ore(sunlit, drop.rgb, input)", m)

    def test_no_plant_material_path(self):
        self.assertNotIn("foliage_light", build.index(self.cfg["options"]))
        self.assertNotIn("sl_translucency", self.material)

    def test_ground_rain_is_independent_of_sprite(self):
        # Only the five existing ore glow groups need sprite IDs.
        self.assertEqual([m["id"] for m in self.cfg["materials"]], list(range(1, 6)))
        drops = self.files["drops.wgsl"].decode()
        self.assertNotRegex(drops, r"input[.](?:material|tags|emission)\b")
        self.assertIn("let slope = sl_rain_slope(xz, dist, p, input.light.y);", drops)

    def test_ground_resources(self):
        ids = ["ground_drops", "drop_glint"]
        self.assertEqual(build.index(self.cfg["pages"])["rain"]["items"][-2:], ids)
        self.assertEqual([o["id"] for o in self.cfg["options"][23:25]], ids)
        drops = self.files["drops.wgsl"].decode()
        self.assertNotRegex(drops, r"opaque_(color|depth)|sl_(scene|depth|trace|environment)\(")
        self.assertLess(drops.index("dot(p,p)"), drops.index("sl_rain_slope("))
        self.assertEqual(drops.count("block_texture_level("), 1)
        sample = drops.index("block_texture_level(")
        self.assertLess(drops.index("sl_rain_slope("), sample)
        self.assertLess(drops.index("if strength > 0.0"), sample)
        self.assertLess(sample, drops.index("if drop_glint"))
        self.assertEqual(len(self.cfg["textures"]), 4)

    def test_ground_rain_derivatives(self):
        # Avoid requesting Horizon's eager per-fragment tangent and sprite LOD.
        self.assertNotRegex(self.material, r"\.tangent\b|\bblock_texture(?:_lod)?\s*\(")
        entry = self.files["material.wgsl"].decode().split("fn material(")[1]
        self.assertLess(entry.index("sl_drop(input)"), entry.index("if input.fluid"))
        drops = self.files["drops.wgsl"].decode()
        # All lanes must reach derivatives together, before per-surface exits.
        weather = drops.index("return still;")
        surface = drops.index("if input.translucent")
        gradients = list(re.finditer(r"\bdpd[xy]\(", drops))
        self.assertEqual(len(gradients), 4)
        self.assertEqual(drops.count("block_texture_size()"), 1)
        self.assertLess(drops.index("if strength > 0.0"), drops.index("block_texture_size()"))
        for grad in gradients:
            self.assertLess(weather, grad.start())
            self.assertLess(grad.start(), surface)
        self.assertLess(drops.index("if strength > 0.0"), drops.index("let level ="))

    def test_ore_edge_emission(self):
        src = self.files["material.wgsl"].decode().split("fn sl_ore(")[1].split("fn material(")[0]
        self.assertNotIn("textureSample", src)
        self.assertNotIn("textureLoad", src)
        self.assertIn("return max(lit, glow);", src)
        self.assertIn("input.material == 5u", src)
        limit = float(re.search(r"lo - ([0-9.]+) [*] chroma", src)[1])
        # With a neutral host, the gray component of light emitted at a
        # filtered edge stays bounded by the vein colour mixed into it.
        for colour in ((45, 89, 201), (65, 226, 211), (45, 226, 108), (246, 210, 72), (229, 13, 12)):
            for i in range(33):
                t = i / 32
                sample = [((126 * (1 - t) + t * v) / 255) ** 2.2 for v in colour]
                chroma = max(sample) - min(sample)
                reduced = [x - max(0, min(sample) - limit * chroma) for x in sample]
                self.assertGreaterEqual(min(reduced), 0)
                self.assertLessEqual(min(reduced), limit * chroma + 1e-6)
                if i == 32:
                    self.assertEqual(sample, reduced)

    def test_window_and_reflection_budget(self):
        self.assertIn("dome.wgsl", self.cfg["sky"]["files"])
        self.assertIn(b"sl_dome(", self.files["sky.wgsl"])
        self.assertNotIn("sl_dome(", self.material)
        self.assertNotIn("sl_crossing(", self.material)
        dive = self.files["underwater.wgsl"].decode()
        self.assertNotRegex(re.sub(r"//.*", "", dive), r"\b(?:for|while|loop)\b")
        bed = dive.split("fn sl_bed_return(")[1].split("fn sl_return_light(")[0]
        self.assertEqual(bed.count("sl_depth("), 2)
        self.assertEqual(bed.count("sl_scene("), 1)
        self.assertLess(bed.index("if certainty <= 0.0"), bed.index("sl_scene("))
        uv = dive.split("fn sl_window_uv(")[1].split("fn sl_exit_fog(")[0]
        self.assertNotRegex(uv, r"sl_(?:depth|scene|height)\(")
        fog, straight = dive.split("fn sl_exit_fog(")[1].split("fn sl_exit_color(")[0].split("fn sl_straight(")
        self.assertNotRegex(fog, r"sl_(?:depth|scene|height)\(")
        self.assertNotRegex(straight, r"sl_(?:depth|height)\(")
        self.assertEqual(straight.count("sl_scene("), 1)
        exit_color = dive.split("fn sl_exit_color(")[1].split("fn sl_inner_face(")[0]
        self.assertNotIn("sl_contact_scale(", dive)
        self.assertNotRegex(exit_color, r"texture(?:Load|Sample|Gather)|sl_height\(")
        # A single destination depth drives the shift. Sky and zero travel
        # return immediately without fetching another depth.
        target, rest = exit_color.split("if all(corrected == px)")
        self.assertIn("let center = sl_pixel(input.screen, size);", target)
        self.assertIn("let px = sl_pixel(dest, size);", target)
        self.assertIn("let z = sl_depth(px);", target)
        self.assertEqual(target.count("sl_depth("), 1)
        self.assertNotIn("sl_scene(", target)
        self.assertIn("if all(px == center) || z <= 0.0", target)
        self.assertIn("return sl_straight(px, z, size, dist, depth_to_top);", target)
        self.assertIn("let hit = sl_relative(sl_center(px, size), z);", target)
        self.assertIn("let n = -input.normal;", target)
        self.assertIn("let corrected = sl_pixel(mix(input.screen, sl_center(px, size), scale), size);", target)
        self.assertNotIn("if gap", target)
        # An unchanged texel reuses its depth. A moved texel needs one
        # new read. Either branch can reject a submerged sample, using
        # one last centre read. Only the selected colour is loaded.
        same, moved = rest.split("let depth = sl_depth(corrected);")
        fallback = "return sl_straight(center, sl_depth(center), size, dist, depth_to_top);"
        for branch in (same, moved):
            self.assertEqual(branch.count("sl_depth("), 1)
            self.assertIn(fallback, branch)
            self.assertEqual(branch.count("sl_scene("), 1)
        self.assertIn("if gap >= 0.0 { return sl_exit_fog(sl_scene(px), hit, dist); }", same)
        self.assertIn("if depth <= 0.0 || all(corrected == center)", moved)
        self.assertIn("return sl_straight(corrected, depth, size, dist, depth_to_top);", moved)
        self.assertIn("let source = sl_relative(sl_center(corrected, size), depth);", moved)
        self.assertIn("if dot(source - p, n) < 0.0 { " + fallback + " }", " ".join(moved.split()))
        self.assertIn("return sl_exit_fog(sl_scene(corrected), source, dist);", moved)
        self.assertLess(moved.index(fallback), moved.index("sl_scene(corrected)"))
        self.assertNotIn("mix(original", exit_color)
        self.assertNotIn("sl_return_light(", exit_color)
        self.assertIn("return Surface(sl_inner_face(input, body))", self.material)
        self.assertNotIn("sl_coast(", dive)
        self.assertNotIn("sl_underside(", self.files["surface.wgsl"].decode())

    def test_dive_modes(self):
        code = self.files["underwater.wgsl"].decode()
        for key in ("dive_ssr", "dive_depth", "screen_reflection"):
            self.assertNotIn(key, code)
        self.assertIn("let warp = water_bend > 0.0;", code)
        self.assertNotIn("frame.view_inverse[2].y", code)
        self.assertIn("if weight <= 0.035", code)
        self.assertLess(code.index("ready && !warp && dive_reflection == 0.0"), code.index("sl_slopes("))

    def test_independent_stage_dependencies(self):
        cfg = deepcopy(self.cfg)
        cfg["material"]["files"].remove("fog.wgsl")  # still present in entity
        with self.assertRaisesRegex(ValueError, "missing functions in material"):
            build.validate(cfg, build.inputs(cfg))
        cfg = deepcopy(self.cfg)
        cfg["material"]["files"].append("water.wgsl")
        with self.assertRaisesRegex(ValueError, "repeated include"):
            build.inputs(cfg)

    def test_shortcuts(self):
        above = self.files["surface.wgsl"].decode().split("fn sl_surface(")[1]
        self.assertLess(above.index("if nearby.a < 1.0"), above.index("sl_environment("))
        self.assertLess(above.index("if reflection_enabled || bend"), above.index("sl_slopes("))
        entry = self.files["material.wgsl"].decode().split("fn material(")[1]
        self.assertLess(entry.index("sl_surface("), entry.index("sl_sunlit("))
        self.assertIn("return Surface(sl_underside(input, body))", entry)
        sun = self.files["sun.wgsl"].decode()
        self.assertLess(sun.index("if d2 <"), sun.index("let sun = sl_shadow_visibility("))
        self.assertIn("if metres <= SL_CLEAR_PATH { return c; }", self.files["fog.wgsl"].decode())

    def test_every_control_once(self):
        build.validate_pages(self.cfg)
        for defect in ("duplicate", "missing", "unknown", "cycle"):
            with self.subTest(defect=defect):
                cfg = deepcopy(self.cfg)
                page = cfg["pages"][-1]["items"]
                if defect == "duplicate":
                    page.append(cfg["pages"][1]["items"][0])
                elif defect == "missing":
                    page.pop()
                elif defect == "unknown":
                    page[0] = "missing_option"
                else:
                    cfg["pages"][0]["items"][0] = "page:main"
                with self.assertRaises(ValueError):
                    build.validate_pages(cfg)

    def test_wrong_default_is_rejected(self):
        cfg = deepcopy(self.cfg)
        build.index(cfg["options"])["dive_angle"]["default"] = 49.0
        with self.assertRaises(ValueError):
            build.validate(cfg, self.files)

    def test_functions_and_overrides_are_used(self):
        src = "\n".join(data.decode() for p, data in self.files.items() if p.endswith(".wgsl"))
        src = re.sub(r"//.*", "", src)
        for name in re.findall(r"\b(?:fn|override) (\w+)", src):
            if name not in build.STAGES:
                self.assertGreater(len(re.findall(rf"\b{name}\b", src)), 1, name)

    def test_no_planar_pass(self):
        cfg = deepcopy(self.cfg)
        cfg["reflection"] = {}
        with self.assertRaisesRegex(ValueError, "planar pass"):
            build.validate(cfg, self.files)
        files = self.files.copy()
        files["material.wgsl"] += b"\nfn leak() -> vec2<u32> { return textureDimensions(reflection); }"
        with self.assertRaisesRegex(ValueError, "planar pass"):
            build.validate(self.cfg, files)

    def test_ssr_and_shared_water_gate(self):
        # Structural checks for rules spanning several independent shader stages.
        air = self.files["air.wgsl"].decode()
        self.assertIn("return sky_sheen &&", air)
        self.assertIn("if sl_submerged()", self.files["sky.wgsl"].decode())
        self.assertIn("if !sl_submerged()", self.files["fog.wgsl"].decode())
        material = self.material
        self.assertIn("if input.fluid == 1u && sky_sheen", material)
        self.assertIn("let trace = screen_reflection && ready", material)
        self.assertEqual(material.count("sl_coast("), 2)
        self.assertIn("sl_underside(input, body)", material)

    def test_packages_share_settings_and_rendering(self):
        packs = build.build()
        base = f"Shallows-{self.cfg['version']}"
        self.assertEqual(set(packs), {base + ".hshader", base + "-zh-CN.hshader"})
        self.assertEqual(self.cfg["id"], "shallows")
        self.assertEqual(self.cfg["name"], "Shallows")
        self.assertEqual(self.cfg["license"], "MIT")
        zh = tomllib.loads(build.ZH_CN.read_text(encoding="utf-8"))
        for filename, content in packs.items():
            chinese = filename.endswith("-zh-CN.hshader")
            expected = deepcopy(self.cfg)
            if chinese:
                expected["description"] = zh["description"]
                for section in ("pages", "options"):
                    for item in expected[section]:
                        labels = zh[section][item["id"]]
                        if "values" in labels:
                            index = item["values"].index(item["default"])
                            item["default"] = labels["values"][index]
                        item.update(labels)
            with self.subTest(filename=filename), ZipFile(BytesIO(content)) as z:
                self.assertIsNone(z.testzip())
                self.assertCountEqual(z.namelist(), [*self.files, build.MANIFEST, "README.md", "LICENSE"])
                self.assertEqual(z.read("LICENSE"), (build.ROOT / "LICENSE").read_bytes())
                for path, source in self.files.items():
                    self.assertEqual(z.read(path), source)
                actual = tomllib.loads(z.read(build.MANIFEST).decode())
                self.assertEqual(actual, expected)
                guide = z.read("README.md").decode()
                self.assertIn(self.cfg["name"], guide)
                self.assertIn("矿石发光" if chinese else "Glowing Ores", guide)
                self.assertIn("方块凹凸感" if chinese else "Block Relief", guide)
                for section in ("options", "pages"):
                    for item in actual[section]:
                        for field in ("name", "description"):
                            self.assertEqual(any("\u4e00" <= c <= "\u9fff" for c in item[field]), chinese)

    def test_preview_keeps_release_rendering_and_separate_settings(self):
        for gl in (False, True):
            regular = build.build(opengl=gl)
            preview = build.build(opengl=gl, preview=True)
            self.assertEqual(len(preview), len(regular))
            for name, blob in regular.items():
                filename = name.replace("Shallows-", "Shallows-Preview-", 1)
                with ZipFile(BytesIO(blob)) as a, ZipFile(BytesIO(preview[filename])) as b:
                    self.assertEqual(a.namelist(), b.namelist())
                    changed = {f for f in a.namelist() if a.read(f) != b.read(f)}
                    self.assertEqual(changed, {build.MANIFEST, "README.md"})
                    cfg = tomllib.loads(a.read(build.MANIFEST).decode())
                    cfg.update(id="shallows_preview", name="Shallows Preview")
                    self.assertEqual(tomllib.loads(b.read(build.MANIFEST).decode()), cfg)
                    self.assertTrue(b.read("README.md").startswith(b"# Shallows Preview "))

    def test_translation_constraints(self):
        source = (build.PACK / build.MANIFEST).read_text(encoding="utf-8")
        zh = tomllib.loads(build.ZH_CN.read_text(encoding="utf-8"))
        del zh["pages"]["main"]
        with self.assertRaisesRegex(ValueError, "locale IDs"):
            build.localize(source, zh)
        zh = tomllib.loads(build.ZH_CN.read_text(encoding="utf-8"))
        zh["options"]["ore_glow"]["default"] = True
        with self.assertRaisesRegex(ValueError, "invalid labels"):
            build.localize(source, zh)

    def test_shadow_choices(self):
        opts = build.index(self.cfg["options"])
        # Preserve the choice indices saved by older clients.
        self.assertEqual(opts["map_size"]["values"],
                         ["256", "512", "768", "1024", "1536", "2048", "3072", "4096"])
        self.assertEqual(opts["map_range"]["values"],
                         ["32", "48", "64", "96", "128", "160", "192", "256"])
        for key, value in (("map_size", "16384"), ("map_range", "513"), ("map_size", "512")):
            cfg = deepcopy(self.cfg)
            build.index(cfg["options"])[key]["values"].append(value)
            with self.assertRaisesRegex(ValueError, "shadow choices|choice labels"):
                build.validate(cfg, self.files)

    def test_one_visibility_estimate_per_receiver(self):
        self.assertFalse(self.cfg["shadow"].get("solid_materials"))
        for stage in ("entity", "material"):
            cfg = self.cfg[stage]
            body = b"\n".join(self.files[f] for f in self.cfg["shared"] + cfg["files"] + [cfg["file"]])
            self.assertEqual(body.count(b"textureSampleCompareLevel("), 1)
            self.assertEqual(body.count(b"sl_shadow_visibility("), 2)  # definition and call
            self.assertIn(b"cast_shadows && frame.has_shadow == 1u", body)
            self.assertIn(b"sun.direct", body)
        self.assertIn(b"input.kind <= 1u", self.files["entity.wgsl"])
        self.assertIn(b"!input.full_light", self.files["entity.wgsl"])

    def test_coast_filter(self):
        m = self.material
        self.assertEqual(m.count("sl_coast_color("), 2)
        self.assertIn("if spread <= 0.0 { return center; }", m)
        self.assertIn("sl_depth(px) - hit", m)
        self.assertIn("footprint >= SL_BASE_END", m)
        self.assertEqual(m.count("sl_coast_delta("), 5)

    def test_shared_reflection_direction(self):
        above = self.files["surface.wgsl"].decode().split("fn sl_surface(")[1]
        self.assertEqual(above.count("reflect("), 1)
        self.assertEqual(above.count("sl_environment("), 1)
        self.assertIn("let ray = reflect(view, normal)", above)
        self.assertIn("sl_coast(input.screen, size, clip, ray, footprint)", above)
        self.assertIn("sl_environment(ray, occ)", above)
        self.assertIn("clamp(-dot(normal, view), 0.0, 1.0)", above)
        self.assertLess(above.index("sl_water_fresnel(cosine)"), above.index("if trace {"))
        self.assertIn("mix(sky, nearby.rgb, nearby.a)", above)
        self.assertIn("mix(base, reflected, fresnel)", above)
        self.assertNotIn("far_water", above)
        self.assertNotIn("far_ripple", self.material)
        self.assertEqual(self.material.count("sl_residual("), 2)
        self.assertIn("i < 6u", self.material)
        self.assertIn("j < 3u", self.material)
        self.assertIn("dist, waves.bend, filtered", above)
        self.assertIn(").bend", self.files["underwater.wgsl"].decode())

    def test_air_to_water_reflectance(self):
        # Lock the scalar formula and verify its range and reference angles.
        from math import sqrt
        body = self.files["surface.wgsl"].decode().split("fn sl_water_fresnel(")[1].split("{")[1].split("}")[0]
        eta = float(re.search(r"let eta = ([0-9.]+);", body).group(1))
        self.assertIn("sqrt(1.0 - (1.0 - cos_i * cos_i) / (eta * eta))", body)
        self.assertIn("(cos_i - eta * cos_t) / (cos_i + eta * cos_t)", body)
        self.assertIn("(eta * cos_i - cos_t) / (eta * cos_i + cos_t)", body)
        self.assertIn("return 0.5 * (rs * rs + rp * rp)", body)
        values = []
        for i in range(101):
            ci = i / 100
            ct = sqrt(1 - (1 - ci * ci) / (eta * eta))
            rs = (ci - eta * ct) / (ci + eta * ct)
            rp = (eta * ci - ct) / (eta * ci + ct)
            values.append((rs**2 + rp**2) / 2)
        self.assertAlmostEqual(values[0], 1.0)
        self.assertAlmostEqual(values[50], 0.0596909, places=6)
        self.assertAlmostEqual(values[100], (0.333 / 2.333)**2)
        self.assertTrue(all(0 <= b <= a <= 1 for a, b in zip(values, values[1:])))

    def test_separate_pixel_footprints(self):
        water = self.files["water.wgsl"].decode()
        self.assertIn("sl_wave_band(coarse, low, spec_width)", water)
        self.assertIn("sl_wave_band(coarse, low, footprint)", water)
        self.assertIn("if spec_width > SL_DETAIL_END", water)
        self.assertIn("if footprint < SL_COARSE_END", water)
        self.assertIn("dist, pixel, pixel).bend", self.material)
        self.assertIn("select(footprint, pixel, bend), footprint", self.material)
        self.assertIn("select(pixel, SL_REFLECTION_WIDTH * pixel, water_reflect > 0.0)", self.material)
        # Six original samples and one tap per active rain layer.
        self.assertEqual(water.count("textureSampleLevel(sl_field,") +
                         water.count("textureSampleLevel(sl_wave_mip,"), 6)
        self.assertEqual(water.count("textureSampleLevel(sl_rain_map,"), 1)
        self.assertEqual(water.count("sl_rain_tile("), 2)  # definition + layer body
        self.assertEqual(water.count("sl_rain_layer("), 5)  # definition + at most four layers
        self.assertEqual(self.material.count("sl_rain_slope("), 4)  # definition + above + below + ground

    def test_reflection_filter_widths(self):
        constants = dict(re.findall(r"const (SL_\w+) = ([0-9.]+);", self.material))
        for name, width in (("DETAIL_END", 2.55), ("COARSE_END", 8.4), ("SWELL_START", 7.6),
                            ("BASE_END", 47.0), ("REFLECTION_WIDTH", 2.5)):
            self.assertEqual(float(constants["SL_" + name]), width)

    def test_edge_protection_is_symmetric(self):
        # Exercise the compiled functions separately in check_reflection_gpu.py.
        edge = self.material.split("fn sl_coast_edge(")[1].split("}")[0]
        self.assertIn("min(x, 1.0 - x)", edge)
        self.assertIn("abs(dx)", edge)
        self.assertIn("select(dx, dx * (1.0 - protection), outward), protection", edge)
        coast = self.material.split("fn sl_coast(")[1].split("fn sl_lit_water(")[0]
        self.assertIn("sl_coast_edge(uv.x, raw.x)", coast)
        self.assertIn("vec3<f32>(side.dx, raw.yz)", coast)
        self.assertIn("max(side.confidence_floor, smoothstep(0.0001, 0.0065, edge.x))", coast)
        self.assertIn("smoothstep(0.001, 0.020, edge.y) * horizontal", coast)

    def test_reflected_ray_stays_above_water(self):
        from math import sqrt

        self.assertIn("let slope = sl_limit_reflection_slope(view, tilt);", self.material)
        self.assertIn("let normal = normalize(vec3<f32>(slope.x, 1.0, slope.y));", self.material)
        self.assertIn("let knee = 0.70 * sin_depression;", self.material)
        self.assertIn("let headroom = 0.20 * sin_depression;", self.material)
        self.assertNotIn("0.00084, direction.y", self.material)
        # Rotate around the vertical so the incident direction is (v, -h, 0).
        for h in (1e-6, 1e-4, .002, .01, .04, .12, .35, .7, 1.0):
            v = sqrt(1.0 - h * h)
            for x in (-1., -.3, -.02, 0., .2*h, .35*h, .45*h, .5*h, .02, .3, 1.):
                for z in (0., .01, .2, .7, 1.):
                    q = x*x + z*z
                    loss = 2.0*v*x + h*q
                    knee, room = .70*h, .20*h
                    gain = 1.0
                    if loss > knee:
                        excess = loss - knee
                        gain = (knee + room*excess/(room + excess)) / loss
                    ry = -h - 2.0*(v*x*gain - h)/(1.0 + q*gain*gain)
                    self.assertGreater(ry, 0.0)
                    self.assertTrue(0.0 < gain <= 1.0)
                    if loss <= knee:
                        self.assertAlmostEqual(ry, (h - loss)/(1.0 + q))

    def test_coast_weights(self):
        # Four neighbouring rows contribute deltas. The centre receives
        # everything left over, including any rejected samples at a depth edge.
        m = self.material
        kernel = m.split("fn sl_coast_color(")[1].split("fn sl_residual(")[0]
        terms = re.findall(r"\(([0-9.]+)(.*?)\) \* sl_coast_delta\((\w+), center, hit\)", kernel)
        self.assertEqual([t[2] for t in terms], ["up", "down", "upper", "lower"])
        self.assertEqual([t[1] for t in terms], [" - 0.22 * frac", " + 0.22 * frac",
                                               " * (1.0 - frac)", " * frac"])
        a, b, c, d = [float(t[0]) for t in terms]

        def weights(f):
            up, down = a - .22 * f, b + .22 * f
            far_up, far_down = c * (1 - f), d * f
            return [far_up, up, 1 - up - down - far_up - far_down, down, far_down]

        for step in range(33):
            taps = weights(step / 32)
            self.assertGreaterEqual(min(taps), 0)
            self.assertAlmostEqual(taps[2], .36)
            self.assertAlmostEqual(sum(taps), 1)
        # Crossing a row boundary must preserve the filter in image space.
        for left, right in zip(weights(1) + [0], [0] + weights(0)):
            self.assertAlmostEqual(left, right)

    def test_indoor_receivers(self):
        sun = self.files["sun.wgsl"].decode()
        self.assertIn("receiver && frame.sun_direction.y > 0.0", sun)
        self.assertNotIn("frame.eye_in", sun[:sun.index("fn sl_sunlit(")])
        self.assertNotIn(b"frame.eye_in", self.files["entity.wgsl"])
        self.assertIn("visibility * irradiance", sun)
        self.assertIn("mix(visibility, sun * access, fade)", sun)
        for stage in ("entity", "material"):
            self.assertIn("sun.wgsl", self.cfg[stage]["files"])
            code = self.files[self.cfg[stage]["file"]].decode()
            self.assertEqual(code.count("sl_lighting("), 1)
            self.assertIn("sun.darkening", code)
            self.assertEqual(code.count("sl_sunlit("), 1)
            self.assertIn("!input.translucent", code)

    def test_direct_sunlight(self):
        # Append the slider without renumbering settings from v0.3.31.
        slider = self.cfg["options"][20]
        self.assertEqual(slider["id"], "direct_sun")
        self.assertEqual([slider[k] for k in ("min", "default", "max", "step")], [0, 1.5, 3, .1])
        self.assertIn("direct_sun", build.index(self.cfg["pages"])["lighting"]["items"])
        sun = self.files["sun.wgsl"].decode()
        self.assertIn("light.y <= 0.32 && !direct", sun)
        self.assertIn("direct_sun > 0.0 && frame.rain < 1.0", sun)
        self.assertIn("if light.y <= 0.0 { return SlLighting(); }", sun)
        self.assertNotIn("eye_light", sun)
        self.assertNotIn("1.35 * lit", sun)
        self.assertIn("drop.rgb * input.shaded_tint.rgb", self.material)
        self.assertIn("let still = vec4<f32>(input.albedo.rgb, 0.0)", self.material)
        # No extra terrain look buffers on low-end hardware.
        self.assertNotRegex(self.material, r"input[.](?:tint|ao|face|shade)\b")
        self.assertIn("!input.translucent && input.fluid == 0u", self.material)
        self.assertIn("if direct <= 0.0 && sun.darkening <= 0.0 { return lit; }", sun)

    def test_undeclared_passes_and_resources(self):
        for name in ("before_world", "resource", "post", "compute", "tonemap", "ray_tracing"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unsupported pack"):
                build.validate({**self.cfg, name: [{"compute": True, "file": "missing.wgsl"}]}, self.files)
        for name in build.STAGES:
            cfg = deepcopy(self.cfg)
            cfg[name]["compute"] = True
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unsupported stage"):
                build.validate(cfg, self.files)

    def test_gl_compatibility_changes_only_depth_reader(self):
        normal = build.build()
        for name, data in build.build(opengl=True).items():
            self.assertIn("-OpenGL", name)
            with ZipFile(BytesIO(normal[name.replace("-OpenGL", "")])) as a, ZipFile(BytesIO(data)) as b:
                self.assertEqual(a.namelist(), b.namelist())
                readers = {
                    "glass.wgsl": ("shadow_map_translucent", "vec2f", "frame.shadow_resolution"),
                    "water.wgsl": ("opaque_depth", "vec2<f32>", "frame.resolution"),
                }
                self.assertEqual([n for n in a.namelist() if a.read(n) != b.read(n)], sorted(readers))
                for path, (texture, vector, size) in readers.items():
                    load = f"textureLoad({texture}, px, 0)".encode()
                    gather = (f"textureGather({texture}, sl_field_sampler, "
                              f"({vector}(px) + 0.75) / {size}).w").encode()
                    self.assertEqual(a.read(path).count(load), 1)
                    self.assertNotIn(f"textureLoad({texture}".encode(), b.read(path))
                    self.assertEqual(b.read(path).count(gather), 1)
                    self.assertEqual(a.read(path).replace(load, gather), b.read(path))

    def test_reproducible(self):
        self.assertEqual(build.build(), build.build())


if __name__ == "__main__":
    unittest.main()
