# Shallows 0.3.51

[下载光影包](https://github.com/HellOwhatAs/Shallows/releases/tag/v0.3.51) · [设置手册](docs/SETTINGS.zh-CN.md) · [更新说明](releases/v0.3.51.md#简体中文) · [English](README.md)

Shallows 是一款轻量的 [Horizon](https://playhorizon.dev/) 原生光影，保留原版方块贴图和生物群系的颜色。雨天可以看见雨点打散水里的树影，也能看见原木上的纹理随涟漪短暂弯曲。潜入深水，天空和云朵会逐渐淡去。

![Shallows 0.3.41 实机画面，丛林倒映在水湾里，近岸浅水下的砂砾和海草清晰可见](docs/screenshots/shallows.webp)

## 安装

适用于 Horizon `11cd443`、Shader API `0.2`。中英文包共用设置，任选一个安装即可。

1. 下载[简体中文版](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.51/Shallows-0.3.51-zh-CN.hshader)或[英文版](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.51/Shallows-0.3.51.hshader)。
2. 关闭 Horizon，把旧版 Shallows 移出 `shaderpacks`，将新的光影包放入该文件夹，无需解压。Windows 默认路径为 `%APPDATA%\horizon\shaderpacks`。
3. 选择 **Shallows 0.3.51**。雨天斜看两三格外的原木或石砖路，切换「雨滴涟漪 → 方块雨纹微光」，可以对比仅扭动纹理和带反光的效果。

## 设置导航

首页将 25 项设置分为六组。原有设置的 ID、存储顺序和默认值保持不变。

| 分组 | 可调内容 |
| --- | --- |
| [水体与倒影](docs/SETTINGS.zh-CN.md#水体与倒影) | 自然水面总开关、双向折射、吸光、水面反光、岸景倒影（SSR） |
| [水下视野](docs/SETTINGS.zh-CN.md#水下视野) | 水下距离雾、视窗半角、水下反射 |
| [水波](docs/SETTINGS.zh-CN.md#水波) | 水波强度、波峰间距、起伏速度、抗闪烁 |
| [雨滴涟漪](docs/SETTINGS.zh-CN.md#雨滴涟漪) | 水面和方块共用的涟漪强度与密度、方块雨滴、方块雨纹微光 |
| [云层](docs/SETTINGS.zh-CN.md#云层) | 云量、云层厚度、云速 |
| [光照与阴影](docs/SETTINGS.zh-CN.md#光照与阴影) | 实时投影、直射阳光、阴影分辨率和距离、背阴明暗、矿石发光 |

## 水上与水下

以下画面均为 Shallows 0.3.41 实机截图，点击图片可查看大图。

<table>
  <tr>
    <td width="50%"><a href="docs/screenshots/sunlit-beach.webp"><img src="docs/screenshots/sunlit-beach.webp" alt="林荫旁的沙滩上，枯灌木投下清晰的影子"></a><br><strong>沙滩日照</strong><br>阳光从枝叶间漏下来，沙地上能辨出草木的轮廓。</td>
    <td width="50%"><a href="docs/screenshots/seagrass.webp"><img src="docs/screenshots/seagrass.webp" alt="浅水中的海草和沙质河床映在头顶的波纹里"></a><br><strong>浅滩海草</strong><br>潜到水面下，抬头能看见波纹揉碎了河床的倒影。</td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/screenshots/kelp-forest.webp"><img src="docs/screenshots/kelp-forest.webp" alt="海带在海底投下长影，远处的植株逐渐隐入蓝色的水中"></a><br><strong>海带林</strong><br>近处的海带保留了原本的绿色，远处的植株渐渐融入水色。</td>
    <td width="50%"><a href="docs/screenshots/from-below.webp"><img src="docs/screenshots/from-below.webp" alt="从海带丛中仰望岸边的大树和天上的云"></a><br><strong>水下仰视</strong><br>透过水面看岸上的树和天空，越往视窗边缘，水下的倒影越明显。</td>
  </tr>
</table>

太阳沿倾斜的轨迹运行，树影斜着掠过方块。云层会随风飘动，雨天逐渐变厚，夜晚能看到月相变化。水面内外共用同一组波纹，透过瀑布侧面或悬空水层的底面也能看到折射。

## 常用调整

| 想要的效果 | 建议设置 |
| --- | --- |
| 降低阴影开销 | 将**阴影分辨率**从 1536 降到 512，**阴影距离**从 64 格降到 32 格。 |
| 减轻显卡负担，同时保留天空倒影 | 关闭**岸景倒影（SSR）**，保留水波、云层倒影和日光高光。 |
| 只保留水面雨纹 | 关闭**方块雨滴**。 |
| 保留空中雨丝，关闭全部雨纹 | 将**涟漪强度**设为 0。 |
| 保留阴影，让日照柔和些 | 保持**实时投影**开启，将**直射阳光**从 1.5 逐步调低，最低可设为 0。 |
| 在水下看得更远 | 调低**水下距离雾**。如果还想改变景物的扭曲程度，可单独调整**双向折射**。 |
| 让裸露的矿纹更显眼 | 开启**矿石发光**。默认关闭，开启后不会照亮周围方块。 |

[设置手册](docs/SETTINGS.zh-CN.md)列出了全部 25 项设置、默认值和调节范围。

### 已知限制

- 根据表面的天空光估计遮雨程度，窄桥、玻璃顶和浅水河床可能误判。降水类型取自相机所在的生物群系。涟漪与游戏中的雨丝独立生成。
- 栅栏等窄面上只显示与表面相交的那一段弧线。纹理对比度和视角会影响雨纹的可见程度。
- 只有从水上看水体顶面时才使用屏幕空间反射（SSR）。画面外或被遮挡的景物可能不会出现在倒影里。
- 水下看低桥偶尔有重影，斜看狭窄井口时纹理可能拉伸。折射可能漏掉玻璃等透明物体。水帘厚度按约一格估算，多层水体重叠时可能显得过于清澈。
- 超出阴影图范围后，根据天空光和表面朝向估算日照，远处山脊的投影可能缺失。天空光为零的表面不接收直射阳光，长隧道深处也会受此限制。
- 云层采用单层投影，地面没有云影。

## 从源码构建

在仓库根目录使用 Python 3.11 或更高版本执行以下命令。构建和单元测试只需标准库，两个语言包都会生成在 `dist/` 中。

```sh
python build.py
python -m unittest discover -s tests -v
```

若 OpenGL 驱动不支持深度纹理的 `textureLoad`，可运行 `python build.py --opengl --out dist-gl`，再选择其中一个兼容包安装。GPU 测试、纹理校验和翻译流程见[贡献指南](.github/CONTRIBUTING.md)。

[MIT 许可证](LICENSE)
