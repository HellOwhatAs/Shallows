# Shallows 0.3.41 settings

Choose a category. Water & Refraction controls water on both sides of the surface. Each side has its own reflection settings.

## Sky & Weather

Clouds change with the weather in both the sky and its reflection.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Cloud Cover | 0.45 | 0–1, step 0.05 | Sets cloud cover in fair weather. Rain adds more clouds. Set to 0 to hide clouds and their reflections in all weather. |
| Cloud Thickness | 1.00 | 0.3–2, step 0.1 | Thicker clouds let less light through and appear denser in the sky and on the water. |
| Cloud Speed | 1.00 | 0–2, step 0.1 | Controls cloud movement and shape changes. At 0, clouds stay still while weather and lighting can still change. |

## Lighting & Shadows

Enable Real-Time Shadows for direct sunlight. Directional Shading and Glowing Ores work independently.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Directional Shading | On | On, Off | Darkens shaded terrain and entities using orientation, skylight and block light. Works even with Real-Time Shadows off. |
| Real-Time Shadows | On | On, Off | Casts shadows from terrain, trees and window bars. Controls direct sunlight on surfaces. Turn off to skip the shadow map. |
| Direct Sunlight | 1.50 | 0–3, step 0.1 | Requires Real-Time Shadows. Surfaces with zero skylight receive no direct sun. Set to 0 to keep shadows alone. |
| Shadow Resolution | 1536 | 256, 512, 768, 1024, 1536, 2048, 3072, 4096 | Requires Real-Time Shadows. At a fixed distance, higher resolutions sharpen fine shadows but use more video memory. |
| Shadow Distance (blocks) | 64 | 32, 48, 64, 96, 128, 160, 192, 256 | Requires Real-Time Shadows. At a fixed resolution, longer distances reduce shadow detail up close. |
| Glowing Ores | Off | On, Off | Brightens exposed veins, including deepslate ores, Nether ores and ancient debris. Emits no light onto nearby blocks. |

## Water & Refraction

Natural Water toggles all water effects. Refraction works on both sides. Absorption affects how deep you can see from above.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Natural Water | On | On, Off | Toggles waves, absorption, refraction, reflections and underwater fog. Turn off for vanilla water and fog with custom lighting. |
| Refraction | 1.00 | 0–2, step 0.05 | Bends the view through water from either side, including walls and exposed bottoms. At 0, absorption and reflections still work. |
| Water Absorption | 0.54 | 0.3–0.9, step 0.02 | Controls absorption through open water and exposed water sheets. Underwater Fog controls visibility when diving. |

## Surface Reflections

These settings apply above water. Use Underwater View to adjust reflections when diving.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Reflection Strength | 1.00 | 0–1.3, step 0.05 | At 1.00, sky and shore reflections follow the Fresnel equations. At 0, reflections stop. Absorption and refraction remain. |
| Shore Reflections (SSR) | On | On, Off | Requires Natural Water and Reflection Strength above 0. Reflects on-screen scenery. Waves, sky and highlights remain when off. |

## Waves & Filtering

Waves affect both sides of the surface. Increase Wave Filtering if open water shimmers as you move.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Wave Strength | 0.90 | 0–1.5, step 0.05 | Controls ripples above and below water. At 0, the waves disappear, but refraction can still bend the view from below. |
| Wave Size | 1.60 | 0.6–3, step 0.1 | Higher values space wave crests farther apart. |
| Wave Speed | 1.00 | 0–2, step 0.1 | Set to 0 to freeze the waves. Reflections still respond to your viewing angle and changes in lighting. |
| Wave Filtering | 1.00 | 0–2, step 0.1 | Filters fine ripples and softens distant reflections. Higher values start filtering sooner. At 0, distant water may shimmer. |

## Underwater View

Adjust visibility, the view overhead and riverbed reflections. Set shoreline distortion under Water & Refraction.

| Setting | Default | Options or range | Effect |
|---|---|---|---|
| Underwater Fog | 1.00 | 0–2, step 0.1 | Controls fog along the underwater part of the view. At 0, a slight tint and a fade in the distance remain. |
| Window Half-Angle (°) | 62.00 | 45–72, step 1 | Measured from straight up. Wider angles reveal more shore, change refraction and shift where reflections begin. Default is 62°. |
| Underwater Reflections | 1.00 | 0–1, step 0.1 | Controls riverbed reflections. Set to 0 to skip them. Midrange values may compute both transmission and reflection. |
