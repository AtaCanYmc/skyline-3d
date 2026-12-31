# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`skyline-3d` is a Python 3.11+ CLI and library that turns OpenStreetMap building footprints around a coordinate into watertight, print-ready STL/3MF models. The import package is `skyline_3d`.

## Commands

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# CI runs these four on Python 3.11, 3.12, 3.13 and 3.15, plus macOS and Windows on 3.13
ruff check .
ruff format --check .
mypy
pytest

# Single test
pytest tests/test_normalize.py::test_height_fallback_priority

# Offline end-to-end run (no Overpass request)
skyline-3d build --lat 38.4237 --lon 27.1428 --radius 200 \
  --input-osm tests/fixtures/sample_overpass.json --out /tmp/konak.stl
skyline-3d inspect /tmp/konak.stl   # --json for machine-readable output
```

`make dist-check` builds the package and tests the installed wheel; CI runs it too. PyPI publishing and the container image on `ghcr.io` are jobs inside `release-please.yml`, not in a separate `on: release` workflow, because a release created with `GITHUB_TOKEN` does not trigger other workflows. PyPI's Trusted Publisher is bound to that file name and to the `pypi` environment, so do not rename them.

`site/` is the landing page of the GitHub Pages site: static files without a build step. `mkdocs.yml` publishes `docs/` below it at `docs/`. `make site-build` puts both into `_site/`, `pages.yml` deploys that from `main`, and CI builds it with `--strict`. `scripts/mkdocs_hooks.py` makes page addresses lowercase, sends links that leave `docs/` to GitHub, takes the icon and fonts from `site/assets/`, and fails for a page without a description in `mkdocs.yml`. The files in `docs/` must stay readable on GitHub, so use no syntax that only MkDocs understands. Its models are real pipeline output; rerun `python scripts/build_site_models.py` after geometry changes, then update the `inspect` figures quoted in both HTML pages. That script calls Overpass on a cold cache. Title, description, hreflang and `sitemap.xml` belong together, and `tests/test_site.py` checks them. `site/assets/social.png` is the picture of shared links and the banner of both READMEs. The hero picture `galata.webp` has a second size, `galata-800.webp`. The pictures in `site/assets/gallery/` are JPEG copies of the ones in `docs/assets/`; replace both together.

## Architecture

`core/` holds everything that does not depend on an interface. `cli.py`, `mcp.py` and `api.py` are thin adapters that import `core`, never each other. `recipe.py` and `wizard.py` belong to the CLI. Both call `core.build_model()` in `core/pipeline.py`, so new build options belong there first.

The pipeline is linear; each stage hands a frozen dataclass or mesh to the next (paths are relative to `core/`):

1. `osm.py`: Overpass JSON (from `--input-osm`, disk cache, or network) to `RawBuilding`, with rings in WGS84 `(lon, lat)` order. Ways that belong to a building relation are skipped so they are not emitted twice.
2. `normalize.py`: `RawBuilding` to `NormalizationResult`. All 2D work happens here: UTM projection, scaling, clipping, thin-wall filtering, height resolution, overlap removal.
3. `mesh_blocks.py`: extrudes footprints with `manifold3d`, unions them with the base plate, returns a `trimesh.Trimesh`.
4. `export.py`: validates, then writes. `inspect` uses the same `validate_mesh`.

Details that span modules:

- **Units and origin**: everything after `normalize.py` is in print millimeters, with the origin at the base plate corner. Scale is `width_mm / (2 * radius_m)`, so the base is always square and `--radius` changes both the area and the scale.
- **Overlaps**: resolved in 2D before extrusion. Taller buildings win and are subtracted from shorter ones, with ties broken by `osm_id` to keep output deterministic.
- **Streets**: `RawFeature.is_area` separates squares from street lines. Squares are added after the water is known, because fountains win over squares and the smaller of a square and a park wins. Tunnels are dropped in `osm.py`.
- **Saved data**: `data_file.py` (`--data`) stores downloads by request, not by query text. New downloads of a build must go through `DataFile.get()`, or a saved model needs the network again. Place matches use `wait=True` and are saved after the build, because only the build knows whether they fit the saved map.
- **Building parts**: `normalize.py` assigns each `building:part` to the outline holding at least half of it and subtracts it there. Parts always start at the ground, so `min_height` is ignored on purpose. Count buildings with `building_count`, not `len(buildings)`, which includes parts.
- **Roofs**: `Roof.points` is a convex envelope relative to the top of the walls. `mesh_blocks.py` intersects the extrusion with its hull, and `mesh_horizon.py` projects it. Build it from the full footprint, before clipping. `height` includes the roof, `building:levels` does not.
- **Bridges and piers**: "decks" are only subtracted from the water layer. Parks still avoid the water below them.
- **Plate options**: `plate.py` owns the outline, frame, label and keyhole. City geometry is clipped to `city_area()`, slightly inside a curved outline, and `FRAME_OVERLAP_MM` must stay larger than that inset. With a frame, the final mesh is shifted so its corner is the origin.
- **Terrain**: `terrain.py` returns a `Ground` or `None`. With `None` the flat code path must stay as it is. Heights computed in 2D must use `Ground.at()`, which interpolates on the mesh triangles. Tests monkeypatch `terrain._request` or `pipeline.fetch_elevation`.
- **Overlaps on terrain**: `uneven_ground=True` keeps overlapping footprints of different buildings, because their heights cannot be compared before the ground is known.
- **Search area and rotation**: `projection.CityGrid` is the only WGS84 to plate conversion, and `rotate_deg` is part of it. Tags with a compass direction, such as `roof:direction`, need the angle too. `plate_bounds()` turns the square plate into the Overpass bounding box. Without rotation the query text must not change, or every cache entry is lost.
- **Route and highlight**: the route is cut by buildings and cuts parks. In layered files `highlight` is subtracted from `buildings`, so the two parts never overlap, and `buildings` can be missing.
- **Free outlines**: `shape` is a name or, with `--area`, a polygon in plate millimeters that can be concave. Do not use convex hulls on it. `build_ground(outline=...)` anchors the ground inside the outline, and `_to_plate_origin` shifts the mesh by the bounds of the outline.
- **Water at a curved rim**: use `_Site.water_cut()` to carve the plate. A cut that stops at `city_area()` leaves a wall of microns that pinches. Its reach must depend on the seam, or retries fail at the same point.
- **Tiles**: `tiles.py` cuts the finished meshes, so new geometry needs nothing for tiles. Both neighbours must use the same plane. Never move or simplify only one side. Text is the exception: `PlateStyle.tile_grid` must match the layout, so that labels avoid the cuts. `--tiles auto` can write `out` itself or any tile name, and both batch and MCP protect all of them.
- **Inlays**: `inlays.py` (`--inlay-gap-mm`) writes `out` and one file per layer from `inlay_paths()`. Batch and MCP protect all of them. New layers belong in `LAYER_RISE_MM`.
- **Recipes**: `recipe.py` turns TOML keys into flags. Define build options in `_add_build_options()` with a default that is not `None` unless unset means unset, and use `BooleanOptionalAction` for switches so a flag can undo a recipe. Then run `skyline-3d schema > site/recipe.schema.json`, or a test fails.
- **Option checks**: every option error must appear before `fetch_map_data()`. Put checks into a `validate_...()` function that `build_model()` calls early, and add a case to `test_wrong_options_fail_before_the_download`.
- **Option groups**: a new `build_model()` keyword about the plate, buildings, terrain, skyline, tiles or data also belongs in `core/options.py`, with the same name and default.
- **Command builder**: `site/assets/builder.js` serves both pages. Both forms need the same field names.
- **Progress**: `core` reports steps through the `progress` callback. The CLI draws them only when stderr is a terminal, so captured output stays unchanged.
- **Place lookup**: `places.find_place()` and `find_area()` run before `build_model()`, because interfaces show the match first. Tests monkeypatch `places._request`.
- **Previews**: `.svg` comes from the 2D city, `.html` and `.png` from the finished meshes. `viewer.html` is a `string.Template`, so a literal dollar sign is written twice. It must stay free of network requests. The site has its own viewer in `site/assets/viewer.js`.
- **3MF colors**: `export.py` rewrites the file from trimesh into one object with a part per layer. Slicers in the Bambu/Orca family ignore core `basematerials` and read filament numbers from `Metadata/model_settings.config`. Keep built-in palettes at four colors or fewer.
- **Coastline**: OSM direction (land left, sea right) decides which side is sea. Lines must keep their direction, so do not pass them through `_stitch_rings`.
- **Fusion**: buildings are sunk up to 0.2 mm into the base plate to avoid coplanar faces in the boolean union. Total height is still `base_mm + height_mm`.
- **Overlay grid**: Shapely overlays in `normalize.py` run on a 1-micron grid (`GRID_MM`). Without it, `difference` can return wrong results for footprints with nearly identical edges.
- **Watertight means after vertex merging**: a mesh can be closed in memory yet get a non-manifold edge once a file reader merges coincident vertices. `validate_mesh` merges first, and `mesh_blocks.py` retries with the next `SEAMS_MM` width and `MIN_EDGES_MM` limit if an edge is pinched. In the fused solid each layer grows by its own multiple of the seam. Equal growth pinches corners. In layered 3MF files each object is validated separately, because neighbouring objects share walls.
- **Height priority**: `height` tag (m or ft), then `building:levels` * 3.2 m, then the default (9 m, optionally varied). Unparseable or non-positive values fall through to the next source. `--estimate-heights` replaces the default with the median of the printable tagged outlines, before parts are read; `height_source` stays `default`.
- **Cache**: keyed by a hash of the full Overpass query text, so changing the query misses the old entries in `~/.cache/skyline-3d`. The endpoint is not part of the key. `_download` retries and then asks `FALLBACK_OVERPASS_URL`; tests that make it fail must patch `osm.time.sleep`. Responses with a `remark` are partial and are not cached. Entries never expire; use `--no-cache` to force fresh data.
- **Expected errors**: `EXPECTED_ERRORS` in `pipeline.py` lists what interfaces report as a message. The CLI turns them into exit code 1, the MCP server into a `ToolError`. Anything else is a bug and surfaces as a traceback.
- **HTTP API**: `fastapi` is an optional extra like `mcp`. `worker.py` runs each build in a spawned process, so tests cannot monkeypatch it: pass a function of `tests/api_builds.py` as `create_app(build=...)`. `ModelRequest` must offer every option of `build_model()`, or a test fails. Clients never send a path. Options are checked by a dry run that stops at its first progress step, so nothing may be downloaded or reported before the last check in `build_model()`. `make api-test` runs the Bruno collection against `tests/offline_api.py`, and `make docker-test` against the container.
- **Map page**: `api.html` is served at `/` with a strict `Content-Security-Policy` and loads only OSM map images from elsewhere. Previews contain text of a request, so they stay in a sandbox without `allow-same-origin`.
- **Public interface**: `docs/STABILITY.md` promises to keep flags, defaults, `core.__all__`, MCP parameters and API fields. After adding one, run `python tests/public_interface.py`, or a test fails. Never record a removal or another default without a deprecation.
- **Reference cities**: `tests/reference_models.py` holds four real areas with saved data. If a geometry change is intended, run it to record the new measurements and name the difference in the PR.
- **Skills**: `plugins/skyline-3d/` is a Claude Code plugin for users, listed in `.claude-plugin/marketplace.json`. `.claude/skills/` is for work in this repository. They explain decisions and leave option lists to `--help` and the guides. `tests/test_skills.py` checks the names in them.
- **MCP**: `mcp` is an optional extra, so `core` and `cli.py` must not import it. The server uses the 2.x SDK (`MCPServer`, not `FastMCP`) and talks over stdout, so never print from `core`. `build_model` refuses to overwrite files because the path is chosen by a model.

`--mode horizon` replaces stage 3 with `mesh_horizon.py` and takes no plate options except `label`. Open milestones are in `docs/ROADMAP.md`.

## Project rules

- Changes to mesh generation or fusion need a test asserting `is_watertight` and positive volume.
- Tests must not call the live Overpass API. Use `tests/fixtures/`, or monkeypatch `osm._post_overpass`.
- When adding or changing a CLI flag, update `docs/CLI.md`, and `docs/EXAMPLES.md` if it is worth showing. The READMEs stay short: they show examples and link to the guides, without option tables. New MCP parameters go into `docs/MCP.md`, new API fields into `docs/API.md`. `tests/test_guides.py` fails if an option or a default is missing there.
- `README.md` and `README.tr.md`, and `site/en/index.html` and `site/index.html`, are English and Turkish translations of each other. Change both.
- Docs, code, comments, CLI output and commit messages are in English. The only Turkish files are `README.tr.md` and `site/index.html`.
- Commits follow Conventional Commits with a scope, e.g. `fix(normalize): ...`. Branches are `feat/...`, `fix/...`, `docs/...`, `refactor/...`.
- PRs that affect mesh output include a slicer screenshot and `skyline-3d inspect` output.
