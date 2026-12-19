# Shallows

[Download v0.3.41](https://github.com/HellOwhatAs/Shallows/releases/tag/v0.3.41) · [Settings](docs/SETTINGS.md) · [Release notes](releases/v0.3.41.md) · [简体中文](README.zh-CN.md)

Shallows is a lightweight native shader pack for [Horizon](https://playhorizon.dev/). It keeps the original block textures and biome colors. Look down through the ripples to see the riverbed, then lift your gaze to catch the trees and clouds reflected across the water.

![A jungle reflected in a sheltered inlet, with gravel and seagrass visible through the shallows](docs/screenshots/shallows.webp)

## Install

Tested on Horizon `11cd443` with Shader API `0.2`. Shallows runs on the client and needs no server changes.

1. Download **one** pack for your preferred settings language.
   [English](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.41/Shallows-0.3.41.hshader) · [简体中文](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.41/Shallows-0.3.41-zh-CN.hshader)
2. Close Horizon and place the unopened `.hshader` file in the client's `shaderpacks` folder. On Windows, the default location is `%APPDATA%\horizon\shaderpacks`.
3. Start Horizon and select **Shallows 0.3.41** in video settings.

Upgrading from v0.3.31 or switching languages? Replace the old Shallows file. Both editions use the same saved settings. The menu language follows the file you install.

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
| Keep shadows with softer light | Leave **Real-Time Shadows** on and lower **Direct Sunlight** from 1.5 toward 0. |
| See farther underwater | Lower **Underwater Fog**. Use **Refraction** to adjust distortion separately. |
| Find exposed ore veins | Enable **Glowing Ores**. It starts off and does not light neighboring blocks. |

The [settings guide](docs/SETTINGS.md) lists all 21 controls, defaults and ranges.

### Known limits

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
