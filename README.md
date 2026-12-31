<h1 align="center">Shallows</h1>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  A lightweight shader for <a href="https://playhorizon.dev/">Horizon</a>, designed around natural lighting, expressive water, and a faithful vanilla aesthetic.
</p>

<p align="center">
  <a href="docs/screenshots/shallows.webp"><img width="49%" src="docs/screenshots/shallows.webp" alt="Jungle trees reflected in a clear inlet, with seagrass visible through the shallows"></a>
  <a href="docs/screenshots/from-below.webp"><img width="49%" src="docs/screenshots/from-below.webp" alt="Looking up through the water at a tree and clouds above the kelp"></a>
</p>

<p align="center">
  <a href="docs/screenshots/sunlit-beach.webp"><img width="49%" src="docs/screenshots/sunlit-beach.webp" alt="Sugar cane and a dead bush casting shadows on a sunlit beach"></a>
  <a href="docs/screenshots/seagrass.webp"><img width="49%" src="docs/screenshots/seagrass.webp" alt="Seagrass growing on a sandy bed, reflected in the rippling surface above"></a>
</p>

<p align="center">
  <a href="docs/screenshots/village-rain.webp"><img width="49%" src="docs/screenshots/village-rain.webp" alt="Rain falling on a village farm with ripples on the log border and water between rows of crops"></a>
  <a href="docs/screenshots/kelp-forest.webp"><img width="49%" src="docs/screenshots/kelp-forest.webp" alt="Kelp casts long shadows across the sand and fades into blue water in the distance"></a>
</p>

<p align="center">
  <a href="docs/screenshots/evening-shore.webp"><img width="49%" src="docs/screenshots/evening-shore.webp" alt="A low sun over a sandy shoreline, with peach clouds reflected in the water"></a>
  <a href="docs/screenshots/ocean-monument.webp"><img width="49%" src="docs/screenshots/ocean-monument.webp" alt="Small fish and strands of kelp in front of a distant ocean monument"></a>
</p>

**[Download Shallows 0.3.70](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.70/Shallows-0.3.70.hshader)**

Requires Horizon with [dynamic light data](https://github.com/horizon-rust/horizon/commit/c76b1e1320e02f35bf62724d4d350d5f33da543b). If you use `11cd443`, update Horizon or keep [Shallows 0.3.52](https://github.com/HellOwhatAs/Shallows/releases/tag/v0.3.52).

<details>
<summary>Installation and upgrades</summary>

1. Close Horizon and put the `.hshader` file in `shaderpacks` without unzipping it. On Windows the default folder is `%APPDATA%\horizon\shaderpacks`.
2. Remove any older copy of Shallows. Keep just one language pack. Both editions share your settings.
3. Start Horizon and select **Shallows** in the video settings.

This version uses Shader API `0.2`. If you're upgrading, see [what changed in 0.3.70](releases/v0.3.70.md).

</details>

## Settings and help

Adjust block relief and daylight toning under **Lighting & Color**. Choose shadow edges and enable tinted sunlight under **Shadows**. See the [settings guide](docs/SETTINGS.md) for all options.

<details>
<summary>Performance tips</summary>

- Set **Block Relief Distance** to 0 or choose **Crisp** for **Shadow Edges**.
- Lower **Shadow Resolution** from 1536 to 512 and **Shadow Distance** from 64 to 32 blocks.
- Turn off **Shore Reflections (SSR)** to keep sky reflections and sun glints while skipping the search for reflected terrain.
- Turn off **Raindrops on Blocks** to keep ripples on water only. Set **Ripple Strength** to 0 to keep just the falling rain.

</details>

<details>
<summary>Known limitations</summary>

- **Rain** uses skylight to estimate shelter. Ripples can appear under glass, narrow bridges or in shallow water. A narrow fence top shows only part of a ring. Rain type follows the camera's biome, and falling streaks and impacts are independent.
- **Shore reflections** can miss hidden or off-screen objects. A low bridge can appear twice underwater, well edges can stretch and refraction can miss glass. Water walls assume a thickness of one block, so overlapping layers can look too clear.
- **Lighting** uses an approximation beyond the shadow map. Distant ridges may cast no shadow. Surfaces with zero skylight receive no direct sun. Clouds use a single layer and cast no shadows on the ground.
- **OpenGL** drivers that reject depth `textureLoad` need a [compatibility build](.github/CONTRIBUTING.md#build-the-packs).

</details>

[MIT license](LICENSE)
