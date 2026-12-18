# Shallows

[下载最新版本](https://github.com/HellOwhatAs/Shallows/releases/latest) · [English](README.md)

Shallows 是一款 Horizon 原生光影包。它保留了原版的方块贴图、群系颜色和基础光照，加入随天气变化的云层、实时阴影，以及从水上和水下都能看到的波纹与倒影。

**v0.3.31** 的渲染效果已在 Horizon `11cd443` 上实测，使用 Shader API `0.2`。

[设置手册](docs/SETTINGS.zh-CN.md) · [English settings guide](docs/SETTINGS.md)

## 安装

1. 在[发布页](https://github.com/HellOwhatAs/Shallows/releases/latest)的 Assets 中**任选一个**光影包。文件名以 `-zh-CN.hshader` 结尾的是简体中文版，另一个是英文版。
2. 将文件直接放入客户端的 `shaderpacks` 文件夹，无需解压。Windows 默认路径为 `%APPDATA%\horizon\shaderpacks`。
3. 在 Horizon 的视频设置中选择 **Shallows**。

Horizon `11cd443` 从光影包读取菜单文字。切换语言时，请关闭游戏后替换文件。两个语言包共用设置，目录里只保留一个即可。无需改动服务端。

## 画面变化

- **天空与天气**　云层会随风移动、变形，下雨时变厚，雷暴时云底变暗。夜晚能看到星空与月相变化。
- **光照与阴影**　太阳沿倾斜的轨迹运行，阴影和水面高光随之移动。清晨，阳光可以穿过窗户，在地板上投出栏杆的影子。
- **水体**　低头看脚下，能透过波纹看到河床。把视线抬向对岸，天空与岸景的倒影会逐渐变得明显。潜入水中再抬头，能透过折射视窗看到岸上的景物。
- **矿石发光**　开启后，暗处裸露的矿纹更容易辨认。默认关闭，不改变游戏内的光照等级。

## 调节建议与已知限制

阴影分辨率默认为 **1536 × 1536**，距离为 **64 格**。想降低开销，可以先试试 **512 × 512** 和 **32 格**。也可以单独关闭「岸景倒影（SSR）」，仍然保留水波和天空、云层、日月的倒影。

屏幕空间反射可能遗漏画面外或被其他方块遮挡的物体。在水下看贴近水面的窄桥时，桥身可能出现重影。斜看井口时，井角偶尔会有接缝。云层采用单层投影，不会在地面投下云影。

## 构建与测试

在仓库根目录用 Python 3.11 或更高版本执行以下命令。构建与单元测试只依赖标准库，生成的光影包位于 `dist/`。

```sh
python build.py
python -m unittest discover -s tests -v
```

英文设置文字在 `pack/horizon-shaders.toml`，中文翻译在 `locales/zh-CN.toml`。修改设置后，运行 `python build.py --update-docs` 同步生成两份手册。后续版本沿用同一个包 ID `shallows_031`，以保留已有设置。

如果设备有可用的 WebGPU 后端，还可以运行水面反射测试。测试会编译包内的 WGSL 反射函数，在模拟河岸场景中检查反射方向和屏幕边缘的表现。

```sh
python -m pip install wgpu==0.33.0
python tests/check_reflection_gpu.py -v
```

仓库已包含程序生成的三张数据纹理。如需验证纹理像素，安装 `tools/requirements-textures.txt` 中的可选依赖，然后运行 `python tools/generate_textures.py --check pack`。

## 许可证

[MIT](LICENSE)
