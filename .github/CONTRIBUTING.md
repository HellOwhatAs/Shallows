# Maintaining Shallows

Run commands from the repository root. Python 3.11 or newer is sufficient for the standard build and unit tests. Use a recent Python version with wheels for the optional GPU and texture dependencies.

## Build and check

```sh
python build.py --check
python -m unittest discover -s tests -v
python build.py
```

The builder assembles both language packs in `dist/`. The English manifest at `pack/horizon-shaders.toml` defines option IDs, types, order, ranges and defaults. Keep the pack ID `shallows_031`, existing option IDs and choice indices stable across releases. Edit `[[pages]]` to change the display order. Leave the `[[options]]` order intact for existing users. Translate labels and descriptions in `locales/zh-CN.toml`. Run `python build.py --update-docs` after editing the settings. Each pack includes its own generated settings guide.

## Renderer checks

Run the GPU suite on a WebGPU backend. Software Vulkan works for these tests.

```sh
python -m pip install -r tools/requirements-gpu.txt
python -m unittest discover -s tests -p "check_*gpu.py" -v
```

The tests compile the packed stages and exercise lighting, sky, water and rain with controlled inputs. They use a minimal Horizon interface. Check bindings with the matching Horizon CLI when available, then verify rendering in the client.

```sh
horizon-shader check dist/*.hshader --json
```

For OpenGL backends that reject depth loads, `python build.py --opengl --out dist-gl` builds a variant using a single component of a depth gather. The GPU suite exercises that path on OpenGL and both paths on Vulkan.

When changing data textures, verify the included pixels against the generator.

```sh
python -m pip install -r tools/requirements-textures.txt
python tools/generate_textures.py --check pack
```

## Publishing

1. Update the manifest name and version. Refresh the generated guides and versioned links in both READMEs. Write bilingual notes in `releases/vX.Y.Z.md` covering changes since the previous public release. Use tag-pinned, absolute image URLs in release notes.
2. Review the packs on the target Horizon build. Confirm both editions still share settings and that older settings load.
3. Push a matching version tag **or** push a commit to `main` whose first line is exactly `Release Shallows vX.Y.Z`. Use one trigger per release.
4. Check the Actions run. After the build checks and unit tests pass, the release job publishes both packs and `SHA256SUMS`, downloads the assets and verifies their hashes.

Other pushes to `main` and pull requests run checks only.
