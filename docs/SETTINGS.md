# Shallows 0.3.70 settings

**English** · [简体中文](SETTINGS.zh-CN.md)

Direct Sunlight needs Real-Time Shadows. Natural Water controls waves, reflections and underwater effects.

## Lighting & Color

Direct Sunlight needs Real-Time Shadows. Directional Shading and Glowing Ores work independently.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Daylight Toning | Vivid | Off, Warm & Cool, Vivid | Off keeps direct sunlight and shadows. Warm & Cool warms sunlight and cools shade. Vivid also enhances sunlit colors. |
| Direct Sunlight | 1.50 | 0–3, step 0.1 | Requires Real-Time Shadows. Adjusts the light on sunlit surfaces. Set to 0 to keep shadows and their cool tones. |
| Block Relief Distance | 8.00 | 0–48, step 1 | Adds relief to sunlit block textures. Set to 0 to turn it off. Fades from half the range or sooner on fine textures. Requires Real-Time Shadows and Direct Sunlight. |
| Relief Resolution | 16x | 16x, 32x, 64x, 128x | Select the original block texture resolution. One setting applies to all sprites eligible for relief. Leave at 16x for vanilla. This does not resize the color texture. |
| Directional Shading | On | On, Off | Darkens shaded terrain and entities during daylight. Works independently of Real-Time Shadows. |
| Glowing Ores | Off | On, Off | Brightens exposed veins, including deepslate ores, Nether ores and ancient debris. Emits no light onto nearby blocks. |

## Shadows

Enable Real-Time Shadows to adjust the edges, resolution and range, or to try tinted sunlight.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Real-Time Shadows | On | On, Off | Casts shadows from terrain, trees and window bars. Controls direct sunlight on surfaces. Turn off to skip the shadow map. |
| Shadow Edges | Soft | Crisp, Soft, Softer | Requires Real-Time Shadows. Crisp uses one sample. Soft smooths edges up close, and Softer extends smoothing farther. Shadow distance stays the same. |
| Shadow Resolution | 1536 | 256, 512, 768, 1024, 1536, 2048, 3072, 4096 | Requires Real-Time Shadows. At a fixed distance, higher resolutions sharpen fine shadows but use more video memory. |
| Shadow Distance (blocks) | 64 | 32, 48, 64, 96, 128, 160, 192, 256 | Requires Real-Time Shadows. At a fixed resolution, longer distances reduce shadow detail up close. |
| Tinted Sunlight | Off | On, Off | Tint sunlit terrain through one layer of colored glass. Fades from 12 to 20 blocks. Requires Real-Time Shadows and Direct Sunlight. |

## Water & Reflections

Natural Water enables water effects on both sides. Adjust refraction here and underwater visibility on the Underwater View page.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Natural Water | On | On, Off | Enables water waves, rain on water, absorption, refraction, reflections and underwater fog. Rain on blocks stays independent. |
| Refraction | 1.00 | 0–2, step 0.05 | Bends the view through water from either side, including walls and exposed bottoms. At 0, absorption and reflections still work. |
| Water Absorption | 0.54 | 0.3–0.9, step 0.02 | Higher values make the bottom harder to see from above. For visibility while diving, adjust Underwater Fog. |
| Surface Reflection Strength | 1.00 | 0–1.3, step 0.05 | Controls reflections seen from above. Set to 0 to skip sky, sun, moon and shore reflections while keeping absorption and refraction. |
| Shore Reflections (SSR) | On | On, Off | Requires Natural Water and a positive surface reflection strength. Turn off to skip tracing on-screen terrain and keep sky reflections. |

## Water Waves

Adjust the waves visible in any weather. Rain impacts have their own controls under Rain Ripples.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Wave Strength | 0.90 | 0–1.5, step 0.05 | Controls the height of ordinary waves. At 0, rain ripples and underwater refraction can still distort the view. |
| Wave Spacing | 1.60 | 0.6–3, step 0.1 | Higher values move wave crests farther apart. Rain ripples keep their size. |
| Wave Speed | 1.00 | 0–2, step 0.1 | Set to 0 to freeze ordinary waves. Rain ripples continue to spread. |
| Wave Filtering | 1.00 | 0–2, step 0.1 | Filters fine ripples and softens distant reflections. Higher values start filtering sooner. At 0, distant water may shimmer. |

## Underwater View

Adjust underwater visibility, the view of the sky and reflections on the underside of the water.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Underwater Fog | 1.00 | 0–2, step 0.1 | Controls underwater fog and loss of sky detail on long paths. At 0, a slight tint and the far fade remain. |
| Window Half-Angle (°) | 62.00 | 45–72, step 1 | Measured from straight up. This angle stays fixed as you dive. Wider angles reveal more shore and affect refraction. Default is 62°. |
| Underwater Reflections | 1.00 | 0–1, step 0.1 | Controls riverbed reflections. Set to 0 to skip them. Midrange values may compute both transmission and reflection. |

## Rain Ripples

Water and blocks share strength and density. Block exposure uses skylight, so ripples may appear under glass.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Ripple Strength | 1.20 | 0–2, step 0.05 | Applies to water and blocks. Ripples fade between 6 and 8 blocks. Set to 0 to disable both without hiding falling rain. |
| Ripple Density | 1.50 | 0.5–2, step 0.5 | Sets the number of impacts on water and blocks. Higher values require more samples. Falling rain stays the same. |
| Raindrops on Blocks | On | On, Off | Adds impacts and spreading ripples to exposed block tops. Turn off to keep ripples only on natural water. |
| Block Ripple Highlights | On | On, Off | Requires Raindrops on Blocks. Turn off to keep only the brief texture distortion on blocks. |

## Clouds

Clouds change with the weather. These controls also shape the clouds reflected on water.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Cloud Cover | 0.45 | 0–1, step 0.05 | Sets cloud cover in fair weather. Rain adds more clouds. Set to 0 to hide clouds and their reflections in all weather. |
| Cloud Thickness | 1.00 | 0.3–2, step 0.1 | Thicker clouds let less light through and appear denser in the sky and on the water. |
| Cloud Speed | 1.00 | 0–2, step 0.1 | Controls cloud movement and shape changes. At 0, clouds stay still while weather and lighting can still change. |
