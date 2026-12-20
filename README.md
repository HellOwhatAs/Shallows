# Shallows 0.3.51

[Download](https://github.com/HellOwhatAs/Shallows/releases/tag/v0.3.51) · [Settings](docs/SETTINGS.md) · [Release notes](releases/v0.3.51.md) · [简体中文](README.zh-CN.md)

Shallows is a lightweight native shader pack for [Horizon](https://playhorizon.dev/). Watch rain bend the reflection of a tree, follow a ripple across the grain of a log, or dive below the surface to see the sky soften with depth. Shallows keeps the original block textures and biome colors.

![A jungle reflected in a sheltered inlet, captured in Shallows 0.3.41](docs/screenshots/shallows.webp)

## Install

For Horizon `11cd443` with Shader API `0.2`. Choose one download for your preferred menu language. Both packs share the same settings.

1. Download [Shallows-0.3.51.hshader](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.51/Shallows-0.3.51.hshader) or [Shallows-0.3.51-zh-CN.hshader](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.51/Shallows-0.3.51-zh-CN.hshader).
2. Close Horizon. Move the old Shallows file out of `shaderpacks` and put the new file there without unzipping it. The default Windows folder is `%APPDATA%\horizon\shaderpacks`.
3. Select **Shallows 0.3.51**. In rain, look at a log or stone path two or three blocks away. Toggle **Rain Ripples → Block Ripple Highlights** to compare the texture distortion with and without glints.

## Find a setting

The home page groups 25 settings into six categories. Existing settings keep their IDs, storage order and defaults.

| Category | Controls |
| --- | --- |
| [Water & Reflections](docs/SETTINGS.md#water--reflections) | Water switch, refraction, absorption, reflection strength and shore reflections (SSR) |
| [Underwater View](docs/SETTINGS.md#underwater-view) | Fog, window half-angle and reflections from below |
| [Water Waves](docs/SETTINGS.md#water-waves) | Strength, spacing, speed and filtering |
| [Rain Ripples](docs/SETTINGS.md#rain-ripples) | Shared ripple strength and density, raindrops on blocks and their highlights |
| [Clouds](docs/SETTINGS.md#clouds) | Cover, thickness and speed |
| [Lighting & Shadows](docs/SETTINGS.md#lighting--shadows) | Shadows, direct sunlight, shadow resolution and range, directional shading and glowing ores |

## Above and below the surface

These screenshots were taken in-game with Shallows 0.3.41. Select an image to see it at full size.

<table>
  <tr>
    <td width="50%"><a href="docs/screenshots/sunlit-beach.webp"><img src="docs/screenshots/sunlit-beach.webp" alt="A dead bush casts a shadow on sunlit sand beside the shade of the forest"></a><br><strong>Sunlight on the beach</strong><br>Sunlight reaches through gaps in leaves and casts the outlines of plants on the sand.</td>
    <td width="50%"><a href="docs/screenshots/seagrass.webp"><img src="docs/screenshots/seagrass.webp" alt="Green seagrass below a rippling reflection of the sandy riverbed"></a><br><strong>Shallow water</strong><br>Near the surface, ripples break up the reflection of the riverbed overhead.</td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/screenshots/kelp-forest.webp"><img src="docs/screenshots/kelp-forest.webp" alt="Kelp casts long shadows on the seabed and fades into blue water in the distance"></a><br><strong>Kelp forest</strong><br>Nearby kelp keeps its green as distant plants fade into the water.</td>
    <td width="50%"><a href="docs/screenshots/from-below.webp"><img src="docs/screenshots/from-below.webp" alt="Looking up through the water at a shoreline tree and clouds above the kelp"></a><br><strong>Looking up</strong><br>The sky and shoreline bend through the surface, with reflections around the edge of the view.</td>
  </tr>
</table>

The sun follows a tilted path, so shadows move across the block grid. Clouds drift and thicken with rain, and the night sky follows the moon's phases. The same wave pattern shapes the view from both sides of the water, including waterfalls and exposed bottom faces.

## Tuning

| Goal | Settings to try |
| --- | --- |
| Reduce shadow cost | Lower **Shadow Resolution** from 1536 to 512 and **Shadow Distance** from 64 to 32 blocks. |
| Keep sky reflections on slower GPUs | Turn off **Shore Reflections (SSR)**. Waves, clouds and sun glints remain. |
| Keep ripples on water only | Turn off **Raindrops on Blocks**. |
| Keep falling rain without any ripples | Set **Ripple Strength** to 0. |
| Keep shadows with softer light | Leave **Real-Time Shadows** on and lower **Direct Sunlight** from 1.5 toward 0. |
| See farther underwater | Lower **Underwater Fog**. Use **Refraction** to adjust distortion separately. |
| Find exposed ore veins | Enable **Glowing Ores**. It starts off and does not light neighboring blocks. |

The [settings guide](docs/SETTINGS.md) lists all 25 controls, defaults and ranges.

### Known limits

- Skylight estimates rain exposure. Narrow bridges, shallow riverbeds and glass roofs can be misclassified. Rain type follows the camera biome, and impacts are independent of rain streaks.
- Narrow tops such as fence rails show only the part of a ripple that crosses them. Texture contrast and viewing angle affect visibility.
- Shore reflections use the visible scene. Hidden or off-screen objects may be missing. Only the top surface seen from air uses SSR.
- A low bridge can appear twice through the water. Corners of narrow wells can stretch, and refraction may miss transparent objects. Water walls assume roughly one block of thickness. Multiple layers can look too clear.
- Beyond the shadow map, skylight and surface orientation approximate sun exposure. Distant ridges may cast no shadow. Surfaces with zero skylight receive no direct sun, even through a long tunnel.
- Clouds use one projected layer and cast no ground shadows.

## Build from source

Run these commands in the repository root with Python 3.11 or newer. The standard library is sufficient to build both editions in `dist/` and run the unit tests.

```sh
python build.py
python -m unittest discover -s tests -v
```

If an OpenGL driver rejects depth `textureLoad`, run `python build.py --opengl --out dist-gl` and install one of the resulting packs. See [Contributing](.github/CONTRIBUTING.md) for GPU checks, texture verification and translations.

[MIT license](LICENSE)
