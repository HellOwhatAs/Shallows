<h1 align="center">Shallows</h1>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  一款以自然光照、细腻水体与原版美学为设计理念的 <a href="https://playhorizon.dev/">Horizon</a> 轻量光影。
</p>

<p align="center">
  <a href="docs/screenshots/shallows.webp"><img width="49%" src="docs/screenshots/shallows.webp" alt="丛林倒映在水湾里，近岸浅水下能看清海草和砂砾"></a>
  <a href="docs/screenshots/from-below.webp"><img width="49%" src="docs/screenshots/from-below.webp" alt="从海带丛中仰望水面上方的树和云"></a>
</p>

<p align="center">
  <a href="docs/screenshots/sunlit-beach.webp"><img width="49%" src="docs/screenshots/sunlit-beach.webp" alt="甘蔗和枯灌木在阳光下的沙滩上投下影子"></a>
  <a href="docs/screenshots/seagrass.webp"><img width="49%" src="docs/screenshots/seagrass.webp" alt="海草长在浅滩的沙床上，头顶的水面倒映着水底的景物"></a>
</p>

<p align="center">
  <a href="docs/screenshots/village-rain.webp"><img width="49%" src="docs/screenshots/village-rain.webp" alt="雨中的村庄农田，作物之间的水渠和近处原木顶面泛起涟漪"></a>
  <a href="docs/screenshots/kelp-forest.webp"><img width="49%" src="docs/screenshots/kelp-forest.webp" alt="阳光照进海带林，海带的影子落在沙地上，远处的植株渐渐隐入水色"></a>
</p>

<p align="center">
  <a href="docs/screenshots/evening-shore.webp"><img width="49%" src="docs/screenshots/evening-shore.webp" alt="沙岸尽头的落日，水面映着粉橘色的云霞"></a>
  <a href="docs/screenshots/ocean-monument.webp"><img width="49%" src="docs/screenshots/ocean-monument.webp" alt="小鱼游过海带丛，远处的海底神殿隐入深蓝水色"></a>
</p>

**[下载 Shallows 0.3.70 中文版](https://github.com/HellOwhatAs/Shallows/releases/download/v0.3.70/Shallows-0.3.70-zh-CN.hshader)**

需要支持[动态光源数据](https://github.com/horizon-rust/horizon/commit/c76b1e1320e02f35bf62724d4d350d5f33da543b)的 Horizon。使用旧版 `11cd443` 的玩家请先更新客户端，或继续使用 [Shallows 0.3.52](https://github.com/HellOwhatAs/Shallows/releases/tag/v0.3.52)。

<details>
<summary>安装与升级</summary>

1. 关闭 Horizon，将下载的 `.hshader` 文件放入 `shaderpacks`，无需解压。Windows 默认目录为 `%APPDATA%\horizon\shaderpacks`。
2. 移出旧版 Shallows，只保留一个语言包。中英文包共用设置。
3. 启动游戏，在视频设置里选择 **Shallows**。

本版使用 Shader API `0.2`。从旧版升级时，可以查看 [0.3.70 更新说明](releases/v0.3.70.md#简体中文)。

</details>

## 设置与帮助

在「光照与色彩」中调节方块凹凸与日光调色，在「阴影」中选择阴影边缘或开启彩色透光。更多选项见[设置手册](docs/SETTINGS.zh-CN.md)。

<details>
<summary>怎样降低显卡负担</summary>

- 将「方块凹凸距离」设为 0，或把「阴影边缘」改成「硬朗」。
- 将「阴影分辨率」从 1536 降到 512，「阴影距离」从 64 格降到 32 格。
- 关闭「岸景倒影（SSR）」，跳过岸上景物的反射追踪，仍可保留天空倒影和日光高光。
- 关闭「方块雨滴」可只保留水面雨纹。将「涟漪强度」设为 0 可关闭所有雨纹，空中雨丝仍然可见。

</details>

<details>
<summary>已知限制</summary>

- **雨纹**依靠天光估计遮雨程度，玻璃顶和窄桥下方、浅水河床上都可能出现雨纹。栅栏等窄面只能显示部分圆弧。降水类型取自相机所在的群系，空中雨丝与表面落点独立生成。
- **岸景倒影**只包含屏幕内可见的景物。水下看低桥偶尔有重影，斜看井沿可能出现拉伸，折射也可能遗漏玻璃。水帘厚度按一格估算，多层水体重叠时可能显得过于清澈。
- **光照**在阴影图范围外采用近似计算，远处山脊的投影可能缺失。天光为零的表面没有直射阳光。云层只有一层，地面没有云影。
- **OpenGL** 驱动若不支持深度纹理的 `textureLoad`，可按[构建说明](.github/CONTRIBUTING.md#build-the-packs)生成兼容包。

</details>

[MIT 许可证](LICENSE)
