# Shallows

[Download the latest release](https://github.com/HellOwhatAs/Shallows/releases/latest) · [简体中文](README.zh-CN.md)

Shallows is a native shader pack for Horizon. It keeps the familiar block textures, biome colors and base lighting, with moving clouds, real-time shadows and ripples that change what you see above and below the water.

The rendering in **v0.3.31** was tested on Horizon `11cd443` with Shader API `0.2`.

[Settings guide](docs/SETTINGS.md) · [简体中文设置手册](docs/SETTINGS.zh-CN.md)

## Install

1. Download **one** pack from the [release assets](https://github.com/HellOwhatAs/Shallows/releases/latest). Choose the plain `.hshader` for English or `-zh-CN.hshader` for Simplified Chinese.
2. Place it in the client's `shaderpacks` folder. On Windows the default path is `%APPDATA%\horizon\shaderpacks`. Leave the file packed.
3. Select **Shallows** in Horizon's video settings.

Horizon `11cd443` reads the menu text from the pack. To switch languages, close the game and replace the old file. Both editions share a settings ID. Keep just one installed. No server changes are required.

## What to look for

- **Sky and weather.** Clouds drift and change shape, thicken in the rain and darken during thunderstorms. At night you can see stars and moon phases.
- **Light and shadow.** A tilted sun path keeps shadows and reflections aligned with the sun. In the morning, sunlight can cast the pattern of window bars onto a floor.
- **Water.** Look straight down to see the riverbed through the ripples. Look toward the far bank and the reflection of the sky and shoreline grows stronger. Underwater, look up to see the shore through a refracted window.
- **Ore glow.** An optional setting makes exposed ore veins easier to see in the dark. It defaults to off and leaves light levels unchanged.

## Tuning and limits

Shadows default to **1536 × 1536** over **64 blocks**. To reduce rendering work, try **512 × 512** over **32 blocks**. You can also turn off **Shore Reflections (SSR)** while keeping ripples and reflections of the sky, clouds, sun and moon.

Screen-space reflections can miss objects outside the frame or hidden behind other blocks. Underwater, you may see a double image beneath a low bridge or a seam near the corner of a well. Clouds use a single projected layer and cast no shadows on the ground.

## Build and test

Run these commands from the repository root with Python 3.11 or later. Both use only the standard library. The pack is written to `dist/`.

```sh
python build.py
python -m unittest discover -s tests -v
```

Edit `pack/horizon-shaders.toml` for English labels and `locales/zh-CN.toml` for Chinese. After changing settings, run `python build.py --update-docs` to regenerate both guides. Keep the pack ID `shallows_031` stable across versions so that existing settings are preserved.

For optional reflection tests, use a machine with a WebGPU backend. The tests compile the reflection functions from the pack and check reflection directions and screen edges against a simulated riverbank.

```sh
python -m pip install wgpu==0.33.0
python tests/check_reflection_gpu.py -v
```

The three data textures are generated procedurally and included in the repository. To verify their pixel data, install the optional dependencies from `tools/requirements-textures.txt` and run `python tools/generate_textures.py --check pack`.

## License

[MIT](LICENSE)
