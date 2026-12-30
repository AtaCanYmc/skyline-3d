---
name: add-build-option
description: Add, rename, change or remove a build option of skyline-3d, such as a CLI flag, a build_model() keyword, an MCP parameter or an API field. Use this in this repository whenever a feature needs a new switch or value, or when test_guides, test_public_interface or a test about missing options fails.
---

# Add a Build Option

One option appears in five interfaces and three guides, and tests compare them. Work from the core outwards, so every interface only passes the value on. The reasons behind these rules are in `CLAUDE.md`.

First ask whether the option is needed. Every flag is a promise under `docs/STABILITY.md`. A recipe, a better default or an existing option is often enough, and `docs/ROADMAP.md` lists ideas that were turned down.

## Order of work

1. **Core.** Add the keyword to `build_model()` in `src/skyline_3d/core/pipeline.py`. Options about the plate, buildings, terrain, skyline, tiles or data also go into their group in `src/skyline_3d/core/options.py`, with the same name and default.
2. **Checks.** Put the validation into a `validate_...()` function that runs before `fetch_map_data()`. Users should not wait for a download to learn about a typo. Add cases to `test_wrong_options_fail_before_the_download` in `tests/test_easy_to_use.py`, including `nan` and conflicts with other options.
3. **Command line.** Add the flag in `_add_build_options()` in `src/skyline_3d/cli.py`. Use a default that is not `None`, unless unset means unset, and `BooleanOptionalAction` for switches, so that a flag can undo a recipe.
4. **HTTP API.** Add the field to `ModelRequest` in `src/skyline_3d/api.py`. A client never sends a path, so files arrive as content.
5. **MCP.** Add the parameter in `src/skyline_3d/mcp.py` if an assistant would need it. If not, list the flag under "Differences from the Command Line" in `docs/MCP.md`. If the option writes more files, protect them from being overwritten there and in batch builds.
6. **Guides.** Update `docs/CLI.md`, `docs/API.md` and `docs/MCP.md` with the real default, and `docs/EXAMPLES.md` if it is worth a picture.
7. **Records.** Regenerate both files:

```bash
skyline-3d schema > site/recipe.schema.json
python tests/public_interface.py
```

Read the diff of `tests/fixtures/public_interface.json`. Only additions are fine. A removed name or another default needs a deprecation first.

## Proof

- A test shows the effect of the option on the model, not only that the flag is accepted.
- With the option left out, the model is unchanged. `tests/test_reference_models.py` checks this against real cities.
- If the option changes the mesh, follow the `change-geometry` skill as well.

```bash
pytest tests/test_guides.py tests/test_public_interface.py tests/test_easy_to_use.py tests/test_api.py tests/test_mcp.py tests/test_reference_models.py
make ci
```
