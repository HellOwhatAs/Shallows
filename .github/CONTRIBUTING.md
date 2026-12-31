# Working on Shallows

## Build the packs

Run these commands in the repository root with Python 3.11 or newer. The standard build and unit tests use only the standard library.

```sh
python build.py
python -m unittest discover -s tests -v
```

Choose one of the two language packs in `dist/`. If an OpenGL driver rejects depth `textureLoad`, build the compatibility packs with `python build.py --opengl --out dist-gl`. These read one component of a depth gather instead.

For a side-by-side client test, run `python build.py --preview --out dist/preview`. Select **Shallows Preview** in Horizon. Its settings use a separate ID. Keep preview files out of release assets. Shallows 0.3.70 requires Horizon with [dynamic light fields](https://github.com/horizon-rust/horizon/commit/c76b1e1320e02f35bf62724d4d350d5f33da543b), even when dynamic lighting is off.

## Edit settings and translations

1. Edit [the manifest](../pack/horizon-shaders.toml). Use `[[pages]]` to rearrange the menu. Preserve the pack ID `shallows`, option IDs, `[[options]]` order and choice indices so saved settings still load.
2. Update [the Chinese labels and descriptions](../locales/zh-CN.toml).
3. Run `python build.py --update-docs` and commit both generated guides in `docs/`. The language switch appears only on GitHub. Each pack still includes its own standalone guide.

## Check rendering

The GPU tests compile the packaged shaders against a minimal Horizon interface. They cover sky, water, rain and lighting. Software Vulkan works for these tests.

```sh
python -m pip install -r tools/requirements-gpu.txt
python -m unittest discover -s tests -p "check_*gpu.py" -v
```

The OpenGL suite checks the compatibility path. Vulkan checks both depth readers. If the matching Horizon CLI is available, run `horizon-shader check dist/*.hshader --json` to verify bindings. Check the result in the client as well.

After changing data textures, verify that the packaged pixels match the generator.

```sh
python -m pip install -r tools/requirements-textures.txt
python tools/generate_textures.py --check pack
```

## Publish a release

1. Update the manifest version, regenerate the guides and refresh the download links in both READMEs. Keep language links together and put each download in its own language section.
2. Write bilingual notes in `releases/vX.Y.Z.md` covering changes since the previous release. Pin any image URLs to the release tag.
3. Check each release file with the registry’s [pinned checker](https://github.com/horizon-rust/horizon-mods#submit) using `cargo horizon-mod check <file.hshader> --kind shader --json`. Test both editions in the target client, including language switching.
4. Trigger publication once. Push a matching version tag or push a commit to `main` with the exact subject `Release Shallows vX.Y.Z`. Other commits to `main` and pull requests run checks only.
5. Check the [Actions run](https://github.com/HellOwhatAs/Shallows/actions). The workflow tests the build, publishes both packs and `SHA256SUMS`, then downloads and verifies all three files.
