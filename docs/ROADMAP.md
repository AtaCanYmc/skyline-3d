# Roadmap

This document defines the milestones of `skyline-3d` from `v0.1` to `v0.4` and the technical cause and effect behind each feature.

## v0.1: Working CLI MVP (`blocks` Mode)

Goal: Produce a print-ready, watertight manifold city block `STL` file from a coordinate with a single command.

- [x] Overpass API client and local disk cache in `~/.cache/skyline-3d`.
- [x] UTM metric projection from WGS84 coordinates and 2D polygon cleanup based on `shapely`.
- [x] Height fallback order: `height`, `building:levels * 3.2`, default height.
- [x] Union of base and buildings with `manifold3d` and `trimesh`, `STL` output.
- [x] `skyline-3d build` and basic `skyline-3d inspect` commands: volume, bounding box, watertight check.
- [x] `pytest`, `ruff`, an `80%+` coverage gate and a GitHub Actions CI pipeline.

## v0.2: Layers, Multi-Color 3MF, MCP and `horizon` Mode

Goal: City models that are readable through water, park and road context, multi-color printing, and single-direction skyline silhouettes.

- [x] Multi-object `3MF` export: `base`, `water`, `roads`, `parks` and `buildings` are produced as separate watertight objects.
- [x] Water, park and road layers (`--layers`): recessed water and roads and raised parks in single-color `STL` output.
- [x] Top-down 2D `SVG` verification preview (`--preview`).
- [x] `min_wall_mm` filter and cleanup of overlap leftovers.
- [x] MCP server (`skyline-3d-mcp`): `build_model` and `inspect_model` tools.
- [x] `horizon` mode: a silhouette extruded from the maximum height envelope for a given `--bearing`.
- [x] Version and changelog automation with Release Please.
- [x] Automated PyPI publishing with Trusted Publishing.
- [x] First PyPI release: `0.1.1`.

## v0.3: Premium Print Quality and Architectural Model Features

Goal: Take raw data output to the level of an architectural model or wall piece that can be displayed as is.

### Geometry and Data Improvements (Cause and Effect Matrix)

| Feature | Status | Cause (Observed Problem) | Intervention (Technical Solution) | Effect (Print and Perception) |
| :--- | :--- | :--- | :--- | :--- |
| Framed base with 45° chamfer (`--frame`) | [x] | The sharp edges of a flat rectangular base are prone to lifting corners (warping) on the plate and look like a raw cut. | A `3–5 mm` raised outer frame is added around the base with `45°` chamfers on the top and bottom edges. In `3MF` output it is a separate `frame` object. | Structural stiffness increases, warping decreases, and the print looks like a framed architectural model. |
| Bottom/front typography and coordinate label (`--label`) | [x] | Once printed, the physical object does not show which area and coordinate the model belongs to. | A place name and coordinate text (e.g. `IZMIR · 38.455N 27.189E`) is raised on the lower frame strip with a built-in stroke font. | Geographic context becomes permanent for collectible and gift prints. |
| Circular base and wall hanging slot (`--shape circle --wall-mount`) | [x] | A square base only suits desktop display. Wall mounting needs adhesive or external hardware. | The clip mask and base geometry can be circular or octagonal. A recessed keyhole slot is cut into the back of the base. | The model can hang on a single nail or screw, and the medallion form creates a visual focus. |
| Coastline processing (`natural=coastline`) | [x] | The current water layer only fetches closed `natural=water` and `riverbank` polygons. Open sea and bay shores look like empty ground. | Open OSM `natural=coastline` lines are closed against the base bounding box by the direction rule (land on the left, sea on the right) and turned into a sea polygon. | In coastal cities such as Izmir and Istanbul, the bay and shoreline gain physical depth. |
| Controlled height variation (`--vary-default-height`) | [x] | In regions with sparse OSM level data, such as Turkey (`default height > 90%`), all buildings look uniform on the same `9 m` plane. | Only buildings without real `height` and `building:levels` tags get a height variation in a narrow band (`±20%`), based on footprint area and a deterministic hash. Real tags are not touched. | Light breaks into shadows and the texture gains depth. The `build` output still counts these buildings as default height. |
| Slim tower reinforcement (`--min-tower-mm`) | [x] | Narrow but tall structures such as clock towers or minarets can be dropped by the `min_wall_mm` filter or break in print. | Narrow structures above a certain height threshold are widened to the minimum printable diameter instead of being removed. | Landmarks in the city silhouette are kept and the risk of breakage after printing decreases. |

### Slicer and Filament Finish Profiles (`docs/PRINTING.md` Extension)

| Setting | Cause (Observed Problem) | Intervention | Effect |
| :--- | :--- | :--- | :--- |
| Matte PLA (`Matte White` / `Stone` / `Marble`) | Glossy PLA reflects light and emphasizes layer lines and the plastic look. | A matte filament palette in architectural plaster tones is documented. | Layer lines are hidden and shadow contrast is sharp. |
| Multi-color layer palette (`3MF --layers`) | In single-color prints, road, park and water texture is visible only up close. | The separate objects in the `3MF` are assigned matte white buildings, dark grey roads, matte sage green parks, dark petrol blue water and a black or wood frame. | Map layers can be told apart at once from a distance. |
| Ironing | Nozzle marks stay visible on flat bases, parks and wide terrace roofs. | An ironing profile is recommended for top flat surfaces only. | Surfaces become smoother and the finish of the model improves. |
| `Arachne` wall generator + `0.12–0.16 mm` layers | The classic fixed-width wall generator leaves gaps in thin walls and street spacing. | `Arachne` and a `0.2 mm` nozzle profile for small details are defined. | Narrow streets, roundabouts and sharp building corners print intact. |
| `Fuzzy Skin` on the outer frame edge | Wide vertical frame walls show vertical banding (VFA) or the Z seam. | Low-amplitude `Fuzzy Skin` is applied only to the outer side wall of the `frame`. | The frame gets a stone or concrete texture and the Z seam is hidden. |

## v0.4: Configuration Profiles and Batch Production

Goal: Repeatable city profiles and automation workflows.

- [ ] TOML configuration file support: `skyline-3d build --config izmir.toml`.
- [ ] Lightweight 3D preview output: standalone HTML that opens in a browser, or an isometric PNG render.
- [ ] Tiled grid output: splitting large city areas into modular parts with magnet slots.
