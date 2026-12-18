# Maintaining Shallows

Use Python 3.11 or newer. Follow the build and test steps in the [README](../README.md).
The English manifest is the source of truth for option IDs, types, order, ranges and defaults.
Keep IDs and choice indices stable. Translate new labels and descriptions in `locales/zh-CN.toml`.
Regenerate both guides with `python build.py --update-docs`.

## Publishing

Set the manifest name and version and add bilingual notes at `releases/vX.Y.Z.md`.
Review both built packs on the target Horizon client before publishing.

Pushing a version tag or pushing a commit to `main` with the exact subject
`Release Shallows vX.Y.Z` publishes the matching version after checks pass.
Use one method per version. All other pushes to `main` and pull requests run checks only.
The release job downloads both published packs and verifies their SHA-256 checksums.
