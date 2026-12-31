"""Validate and package the native Horizon shaders from one shared source."""
from __future__ import annotations

import argparse
import json
import math
import re
import tomllib
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
PACK = ROOT / "pack"
MANIFEST = "horizon-shaders.toml"
ZH_CN = ROOT / "locales" / "zh-CN.toml"
STAGES = ("sky", "material", "entity", "weather")
# Mirror SHADOW_RESOLUTIONS and SHADOW_DISTANCES in horizon-shader-api.
SHADOW_LIMITS = {"resolution": (256, 8192), "distance": (32, 512)}
OVERRIDE = re.compile(r"^override (\w+): (bool|f32|u32) = ([^;]+);", re.MULTILINE)


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def index(entries: list[dict]) -> dict:
    by_id = {o["id"]: o for o in entries}
    require(len(by_id) == len(entries), "duplicate ID")
    for key in by_id:
        require(bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", key))
                and not key.startswith("horizon_"), f"invalid ID {key!r}")
    return by_id


def validate_pages(cfg: dict) -> None:
    """Shallows uses a single level of pages, each setting shown once."""
    options = index(cfg["options"])
    pages = index(cfg["pages"])
    require(0 < len(options) <= 64 and 1 < len(pages) <= 32, "wrong menu size")
    main, *groups = pages.values()
    require(main["items"] == ["page:" + g["id"] for g in groups],
            "root links must match category order")
    for page in pages.values():
        require(page["name"].strip() and page["columns"] in (1, 2)
                and 0 < len(page["items"]) <= 64, f"invalid page {page['id']}")
    shown = [key for group in groups for key in group["items"]]
    require(Counter(shown) == Counter(options.keys()), "missing, repeated or unknown control")


def stage_paths(cfg: dict, stage: str) -> list[str]:
    data = cfg[stage]
    return cfg["shared"] + data.get("files", []) + [data["file"]]


def inputs(cfg: dict) -> dict[str, bytes]:
    files = set()
    for stage in STAGES:
        group = stage_paths(cfg, stage)
        require(len(set(group)) == len(group), f"repeated include in {stage}")
        files.update(group)
    index(cfg["textures"])
    files.update(t["file"] for t in cfg["textures"])
    stale = {f.name for f in PACK.glob("*.wgsl")} - files
    require(not stale, f"unlisted shader modules: {sorted(stale)}")
    contents = {}
    for name in sorted(files):
        require(Path(name).name == name and name.endswith((".wgsl", ".png")),
                f"invalid pack path {name!r}")
        blob = (PACK / name).read_bytes()
        require(0 < len(blob) <= (1 << (18 if name.endswith(".wgsl") else 20)),
                f"unexpected file size {name}")
        contents[name] = blob
    return contents


def valid_labels(values) -> bool:
    return (isinstance(values, list) and 2 <= len(values) <= 32
            and all(isinstance(v, str) and v.strip() for v in values)
            and len(set(values)) == len(values))


def validate_option(opt: dict) -> None:
    key, kind = opt["id"], opt["type"]
    fields = {"bool": set(), "float": {"min", "max", "step"}, "choice": {"values"}}
    base = {"id", "name", "description", "type", "default"}
    require(kind in fields and opt.keys() == base | fields[kind], f"invalid option fields for {key}")
    if kind == "bool":
        require(type(opt["default"]) is bool, f"invalid switch for {key}")
    elif kind == "float":
        # Python considers True == 1, but a TOML boolean isn't a number.
        require(all(type(opt[k]) in (float, int) and math.isfinite(opt[k])
                    for k in ("default", "min", "max", "step")),
                f"invalid slider for {key}")
    else:
        require(valid_labels(opt["values"]) and opt["default"] in opt["values"],
                f"invalid choice labels for {key}")


def validate(cfg: dict, files: dict[str, bytes]) -> None:
    require(cfg["api"] == "0.2" and cfg["schema"] == 1, "unexpected shader API")
    require(bool(re.fullmatch(r"\d+\.\d+\.\d+", cfg["version"])), "invalid version")
    require(cfg["sky"].get("sun_path_rotation") == -15.0 and "scale" not in cfg["sky"],
            "expected a full-resolution sky with a -15 degree orbit")
    require("reflection" not in cfg, "unexpected planar pass dependency")
    # This builder only packages the declared native raster stages. Never
    # silently discard a newly declared pass, resource or include.
    allowed = {"schema", "id", "name", "version", "api", "authors", "license",
               "description", "shared", "materials", "textures", "frame",
               "shadow", "pages", "options", *STAGES}
    require(not (cfg.keys() - allowed), f"unsupported pack keys: {sorted(cfg.keys() - allowed)}")
    for stage in STAGES:
        keys = {"file", "files", "name"}
        if stage == "sky":
            keys.update(("sun_path_rotation", "clouds", "sun", "moon", "stars"))
        unknown = cfg[stage].keys() - keys
        require(not unknown, f"unsupported stage keys in {stage}: {sorted(unknown)}")
    validate_pages(cfg)
    options = index(cfg["options"])
    for opt in options.values():
        validate_option(opt)
    source = "\n".join(b.decode() for k, b in files.items() if k.endswith(".wgsl"))
    # Validate calls in each actual stage. A global symbol table would hide a
    # missing include if a different stage happened to load the same module.
    for stage in STAGES:
        unit = "\n".join(files[name].decode() for name in stage_paths(cfg, stage))
        unit = re.sub(r"//.*", "", unit)
        defined = re.findall(r"\bfn (\w+)", unit)
        require(len(defined) == len(set(defined)) and stage in defined,
                f"duplicate functions or missing entry point in {stage}")
        missing = set(re.findall(r"\b(sl_\w+)\s*\(", unit)) - set(defined)
        require(not missing, f"missing functions in {stage}: {sorted(missing)}")
    names = []
    for key, kind, value in OVERRIDE.findall(source):
        names.append(key)
        require(key in options, f"undeclared shader option {key}")
        opt = options[key]
        if kind == "u32":
            # A choice override is the zero-based index of its display label.
            require(opt["type"] == "choice" and value == f"{opt['values'].index(opt['default'])}u",
                    f"WGSL and choice differ for {key}")
            continue
        actual = tomllib.loads("value = " + value)["value"]
        require(opt["type"] == {"bool": "bool", "f32": "float"}[kind]
                and opt["default"] == actual, f"WGSL and option differ for {key}")
        if kind == "f32":
            require(opt["min"] <= actual <= opt["max"]
                    and 0 < opt["step"] <= opt["max"] - opt["min"], key)
            for bound in (actual, opt["max"]):
                steps = (bound - opt["min"]) / opt["step"]
                require(abs(steps - round(steps)) < 1e-5, f"misaligned slider {key}")
    for k, (lo, hi) in SHADOW_LIMITS.items():
        key = cfg["shadow"][k + "_option"]
        opt = options[key]
        require(opt["type"] == "choice" and all(v.isdecimal() for v in opt["values"])
                and int(opt["default"]) == cfg["shadow"][k], key)
        values = [int(value) for value in opt["values"]]
        require(2 <= len(values) <= 32 and values == sorted(set(values))
                and lo <= values[0] and values[-1] <= hi, f"invalid shadow choices for {key}")
        names.append(key)
    require(Counter(names) == Counter(options.keys()), "unbound or duplicate options")
    require(cfg["shadow"]["option"] == "cast_shadows", "wrong shadow pass switch")
    # Horizon also enables the planar pass if the material reads its texture
    # without a manifest entry. Keep both the declaration and the binding out.
    require(not re.search(
        r"\b(?:reflection|reflection_sampler|has_reflection|water_plane|reflection_resolution)\b",
        re.sub(r"//.*", "", source)), "unexpected planar pass dependency")
    for t in cfg["textures"]:
        require(t["id"] in source and files[t["file"]].startswith(b"\x89PNG\r\n\x1a\n"),
                f"unreferenced or invalid data texture {t['id']}")


def localize(source: str, translations: dict) -> str:
    """Change only visible strings. Native Horizon manifests have no locale lookup."""
    expected = tomllib.loads(source)
    require(translations.keys() == {"description", "pages", "options"}, "invalid locale keys")
    expected["description"] = translations["description"]
    numeric = {expected["shadow"][k + "_option"] for k in SHADOW_LIMITS}
    translated_choices = {}
    for section in ("pages", "options"):
        entries = index(expected[section])
        require(entries.keys() == translations[section].keys(), f"locale IDs differ for {section}")
        for key, entry in entries.items():
            labels = translations[section][key]
            fields = {"name", "description"}
            if entry.get("type") == "choice" and key not in numeric:
                # Translate by index. The engine saves the index, not the label.
                values = labels.get("values")
                require(valid_labels(values) and len(values) == len(entry["values"]),
                        f"invalid choice labels for {key}")
                fields.add("values")
                entry["default"] = values[entry["values"].index(entry["default"])]
                translated_choices[key] = {"values": values, "default": entry["default"]}
            require(labels.keys() == fields, f"invalid labels for {key}")
            entry.update(labels)

    # Keep the original TOML layout, comments and numeric spelling. Validate
    # the result against the full parsed manifest before packaging it.
    section, key = "", ""
    lines = []
    for line in source.splitlines():
        if line.startswith("["):
            section = line.strip("[]")
            key = ""
        field, sep, _ = line.partition(" = ")
        if section in ("pages", "options") and field == "id":
            key = tomllib.loads(line)["id"]
        if (not section and field == "description") or (
                section in ("pages", "options") and field in ("name", "description")):
            label = translations[section][key][field] if section else translations[field]
            require(isinstance(label, str) and bool(label.strip()), f"empty translation for {key}.{field}")
            line = field + sep + json.dumps(label, ensure_ascii=False)
        elif (section == "options" and field in ("values", "default")
              and key in translated_choices):
            line = field + sep + json.dumps(translated_choices[key][field], ensure_ascii=False)
        lines.append(line)
    result = "\n".join(lines) + "\n"
    require(tomllib.loads(result) == expected, "unexpected localized manifest changes")
    return result


def settings(cfg: dict, chinese: bool) -> str:
    on, off, sep = ("开", "关", "、") if chinese else ("On", "Off", ", ")

    def label(v):
        if isinstance(v, bool):
            return on if v else off
        return f"{v:.2f}" if isinstance(v, float) else str(v)

    opts = index(cfg["options"])
    title = "设置" if chinese else "settings"
    header = ("| 选项 | 默认 | 可选值或范围 | 作用 |" if chinese else
              "| Setting | Default | Options or range | Effect |")
    lines = [f"# {cfg['name']} {cfg['version']} {title}", "", cfg["pages"][0]["description"], ""]
    for group in cfg["pages"][1:]:
        lines.extend(["## " + group["name"], "", group["description"], "",
                      header, "|---|---|---|---|"])
        for key in group["items"]:
            opt = opts[key]
            values = sep.join((on, off))
            if opt["type"] == "choice":
                values = sep.join(opt["values"])
            elif opt["type"] == "float":
                step = "，步长 " if chinese else ", step "
                values = f"{opt['min']:g}–{opt['max']:g}{step}{opt['step']:g}"
            lines.append(f"| {opt['name']} | {label(opt['default'])} | {values} | {opt['description']} |")
        lines.append("")
    return "\n".join(lines)


def repository_guide(guide: str, chinese: bool) -> str:
    # The companion page is available on GitHub only. Leave the standalone
    # guide inside each .hshader free of links to files it doesn't contain.
    languages = ("[English](SETTINGS.md) · **简体中文**" if chinese else
                 "**English** · [简体中文](SETTINGS.zh-CN.md)")
    heading, _, body = guide.partition("\n\n")
    return f"{heading}\n\n{languages}\n\n{body}"


def archive(files: dict[str, bytes]) -> bytes:
    buf = BytesIO()
    with ZipFile(buf, "w") as out:
        for name, content in sorted(files.items()):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            out.writestr(info, content, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(buf) as result:
        require(result.testzip() is None and set(result.namelist()) == files.keys(),
                "archive verification failed")
    return buf.getvalue()


def gl_depth_readers(data: dict[str, bytes]) -> None:
    # GLSL backends may reject depth textureLoad even in a disabled branch.
    # Offset .75 places pixel px in the .w lane of the gather footprint.
    for path, texture, vector, size in (
        ("water.wgsl", "opaque_depth", "vec2<f32>", "frame.resolution"),
        ("glass.wgsl", "shadow_map_translucent", "vec2f", "frame.shadow_resolution"),
    ):
        load = f"textureLoad({texture}, px, 0)".encode()
        gather = f"textureGather({texture}, sl_field_sampler, ({vector}(px) + 0.75) / {size}).w".encode()
        require(data[path].count(load) == 1, f"expected a single depth accessor in {path}")
        data[path] = data[path].replace(load, gather)


def build(update_docs: bool = False, *, opengl: bool = False, preview: bool = False) -> dict[str, bytes]:
    text = (PACK / MANIFEST).read_text(encoding="utf-8")
    cfg = tomllib.loads(text)
    data = inputs(cfg)
    if opengl:
        gl_depth_readers(data)
    validate(cfg, data)
    translations = tomllib.loads(ZH_CN.read_text(encoding="utf-8"))
    data["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    packages = {}
    for suffix, source in (("", text), ("-zh-CN", localize(text, translations))):
        cfg_local = tomllib.loads(source)
        guide = settings(cfg_local, chinese=bool(suffix))
        page = repository_guide(guide, chinese=bool(suffix))
        path = ROOT / "docs" / ("SETTINGS.zh-CN.md" if suffix else "SETTINGS.md")
        if update_docs:
            path.write_text(page, encoding="utf-8", newline="\n")
        require(path.read_text(encoding="utf-8") == page, "run python build.py --update-docs")
        backend = "-OpenGL" if opengl else ""
        stem = "Shallows"
        if preview:
            # Keep one stable preview identity across trials, without changing
            # the saved settings of the release pack or the repository guides.
            stem = "Shallows-Preview"
            source = source.replace('id = "shallows"', 'id = "shallows_preview"', 1)
            source = source.replace('name = "Shallows"', 'name = "Shallows Preview"', 1)
            preview_cfg = tomllib.loads(source)
            require(preview_cfg == dict(cfg_local, id="shallows_preview", name="Shallows Preview"),
                    "unexpected preview manifest changes")
            guide = settings(preview_cfg, chinese=bool(suffix))
        filename = f"{stem}-{cfg['version']}{backend}{suffix}.hshader"
        packages[filename] = archive({**data, MANIFEST: source.encode(), "README.md": guide.encode()})
    return packages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update-docs", action="store_true", help="refresh both settings guides")
    parser.add_argument("--check", action="store_true", help="verify without writing archives")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--opengl", action="store_true", help="build an optional GLSL-compatible depth reader")
    parser.add_argument("--preview", action="store_true", help="use a separate Shallows Preview ID and filename")
    args = parser.parse_args()
    artifacts = build(args.update_docs, opengl=args.opengl, preview=args.preview)
    if not args.check:
        args.out.mkdir(exist_ok=True, parents=True)
    for filename, content in artifacts.items():
        if not args.check:
            (args.out / filename).write_bytes(content)
        print(sha256(content).hexdigest(), filename)


if __name__ == "__main__":
    main()
