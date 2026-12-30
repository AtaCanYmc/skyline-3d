# Architecture and Data Pipeline

`skyline-3d` is a linear pipeline: each stage hands an immutable data structure or a mesh to the next. This document explains the stages and the rules that span several modules.

## Layers

| Layer | Responsibility |
| :--- | :--- |
| `skyline_3d/core/` | Interface-independent data and geometry pipeline. Does not write to the terminal or parse arguments. |
| `skyline_3d/cli.py` | Command line arguments, text output and exit codes. |
| `skyline_3d/recipe.py` | Reads the options of a build from a `TOML` file for the CLI, and describes them as a JSON schema. |
| `skyline_3d/wizard.py` | Questions of `skyline-3d new`. The answers become a recipe. |
| `skyline_3d/completion.py` | Shell completion scripts, generated from the argument parser. |
| `skyline_3d/mcp.py` | MCP server for AI assistants. Requires the optional `mcp` package. |
| `skyline_3d/api.py` | HTTP API with background jobs. Requires the optional `fastapi` package. `api.html` is its map page. |
| `skyline_3d/worker.py` | Runs each build of the HTTP API in its own process, with limits for time and memory. |

Dependencies point one way: `cli.py`, `mcp.py` and `api.py` use the `core` package and never import each other. Only the CLI uses `recipe.py` and `wizard.py`. `core` does not import the interfaces either. All interfaces do the same work through `build_model()` in `core/pipeline.py`.

## Data Flow

```mermaid
flowchart LR
    OSM["Overpass API"] -->|"way / relation"| Fetch["1. Data collection: osm.py"]
    Fetch <-->|"JSON"| Cache[("~/.cache/skyline-3d")]
    Fetch -->|"WGS84 rings"| Norm["2. Normalization: normalize.py"]
    Norm -->|"Print mm polygons and heights"| Mesh["3. Geometry: mesh_blocks.py"]
    Norm -->|"--mode horizon"| Horizon["3. Geometry: mesh_horizon.py"]
    Horizon -->|"Solid model"| Export
    Ground["terrain.py: ground surface"] -.->|"--terrain"| Mesh
    Ground -.-> Horizon
    Plate["plate.py: outline, frame, label, keyhole"] --> Mesh
    Norm -.->|"--preview .svg"| Preview["preview.py, render.py: previews"]
    Mesh -.->|"--preview .html / .png"| Preview
    Mesh -->|"Solid model"| Export["4. Validation and output: export.py"]
    Export --> Out(["STL / 3MF"])
```

## Stages

### 1. Data Collection (`osm.py`)

- Fetches `way` and `relation` records tagged `building` or `building:part` from the Overpass API. With `--layers` it also requests water, parks, streets, squares, rail and tram tracks, coastlines, piers and bridges.
- Streets and tracks in tunnels are dropped here. A `building_passage` stays, because it starts and ends on the surface.
- Requests the bounding box of the square base from `projection.py`, so the corners are filled as well.
- Skips `way` records that belong to a building relation, so the same building is not produced twice.
- Caches responses under a hash of the query text. When the query changes, the old entry is not used.
- Repeats a failed request once after a pause, then asks a second public server. A custom endpoint is only repeated. Rejected queries are not repeated.
- Responses with a `remark` are incomplete. They count as a failed attempt, are used only when no attempt was complete, and are not cached.
- Cache entries never expire. `build` prints the age of the map data. Use `--no-cache` for fresh data.
- `data_file.py` keeps the downloads of one model in a file of its own (`--data`). Unlike the cache it does not depend on the query text, so it stays valid after an update.

### 2. Normalization (`normalize.py`)

All 2D work happens in this stage: UTM projection, scaling, clipping to the base, the thin section filter, height calculation and overlap resolution.

| Priority | Height source | Rule |
| :--- | :--- | :--- |
| 1 | `height` | The value in meters or feet is used directly. |
| 2 | `building:levels` | The number of levels is multiplied by `3.2 m`. |
| 3 | `--default-height-m` | Applied when neither tag is usable. The default is `9 m`. |

A value that cannot be parsed or is not positive falls through to the next source.

- `--estimate-heights` replaces the value of the third source with the median height of the printable outlines that have a usable tag. It needs 20 of them. [ADR-0002](adr/0002-building-height-sources.md) has the measurements. `height_source` stays `default`.
- `--vary-default-height` changes only the third source, by up to 20%. The offset combines the footprint area with a hash of the OSM id, so it repeats on every run. `height_source` stays `default`.
- `--min-tower-mm` replaces the footprint of a tagged building of `15 m` or more with a circle when its longest side is below the limit. Long thin walls and untagged buildings are left to the thin section filter.
- A `building:part` belongs to the building outline that holds at least half of it. The parts replace that area of the outline. When they cover half of the building or more, the rest drops to the lowest part, because the outline height is that of the tallest part.
- `min_height` is not needed. Every part stands on the ground, and the taller one wins where parts overlap, so there are no overhangs.
- `roofs.py` describes a roof as a convex envelope over the whole footprint, before clipping. The roof height comes from `roof:height`, `roof:levels` or `roof:angle`, or is estimated from the width of the building.
- Pedestrian areas join the `roads` layer after the water is known, and leave out buildings and water. Where a square and a park overlap, the smaller one lies on top.
- Gaps in the `roads` layer narrower than `--min-wall-mm` are closed, for example between parallel tracks.
- Piers, `man_made=bridge` areas and roads tagged `bridge` are cut out of the water layer, so the base shows through as a deck.
- `CityGrid` in `projection.py` is the only place that converts between WGS84 and the plate. `--rotate` turns this grid, so the search area, the map and the elevation samples always agree.
- `area.py` reads the outline of the base from a `GeoJSON` file or object. The square around the area is the search area, so everything after this step works as for a square base and is clipped to the outline.
- `route.py` reads `GPX` files. The route is simplified, widened and clipped, then buildings are cut out of it. Parks make room for the route.
- `--highlight` marks buildings by OSM id after overlaps are resolved. An id that is not on the base is an error.
- `coastline.py` splits the base along the coastlines. OSM draws land on the left and sea on the right, so each face takes the side that most of its coastline votes for. A line that ends inside the base votes for both sides equally and adds no sea.

### Option Groups (`options.py`)

`build_model()` accepts groups such as `PlateOptions` after the output path, and turns them back into its keywords. A test compares every field with its keyword, so names and defaults cannot drift apart.

### Checks, Dry Runs and Progress (`pipeline.py`)

- `build_model()` checks every option before the first download. The checks live next to the code that needs them, as `validate_...()` functions, and the later stages call them again.
- A dry run stops after the 2D city and the ground. `BuildResult.built` is `None` then, and `report` raises an error.
- `core` never prints. It calls the `progress` function with the name of each step, and the CLI shows it on the error stream.

### 3. Geometry (`mesh_blocks.py`)

- Turns building polygons into solids with `manifold3d` and unions them with the base.
- Cuts a building that has a roof with the convex hull of its envelope.
- In `STL` output, water and roads are carved into the base and parks are raised.
- When `3MF` and `--layers` are used together, `base`, `water`, `roads`, `parks` and `buildings` are produced as separate solids.
- The route stands `0.6 mm` above the ground. In a single solid it reaches down to the bed of the water that it crosses.
- Highlighted buildings become the `highlight` part. Where solids overlap, it stays complete and `buildings` is cut one seam wider.
- `plate.py` owns the base outline, the frame, the label and the keyhole. `lettering.py` holds a built-in stroke font, so no font file or font dependency is needed. Greek and Cyrillic capitals that look like Latin ones share their strokes.
- A free outline can be concave, so its frame is the grown outline with straight walls. The keyhole goes above the center of gravity, and the engraved credit shrinks until it fits.
- Water that reaches a curved edge is cut slightly beyond it. The city area ends just inside the outline, and a wall of a few microns would stay there otherwise.
- `mesh_horizon.py` projects each building onto the axis across the viewing direction and extrudes the union of the resulting outlines, roofs included. Its label lies flat on the foot. As separate parts, the foot is the `frame` layer, because every palette sets the label off from the frame.
- `inlays.py` turns layers into loose pieces. It works in 2D, then reuses the solid model with one deep recess for all pockets. Offsets use round corners, because mitred ones can return an invalid outline for street networks.
- `tiles.py` cuts the finished meshes along shared planes, after everything else. Neighbouring tiles therefore match in every layer, and options need no special case for tiles. The only exception is text: `PlateStyle.tile_grid` tells `plate.py` where the cuts will be, and the text moves along the frame to avoid them.
- `fit_tiles()` chooses the layout from the size of the framed base before the download, so the text knows the cuts. The height is checked on the finished mesh.
- The holes between tiles are cut before the split, so both halves line up. They stay inside the area where the base has its full thickness.
- A cut can leave microscopic edges between parts. `tiles.py` tries other edge limits for a part, then moves the plane by a few microns for both neighbours.
- The choice of geometry engine is recorded in [ADR-0001](adr/0001-geometry-engine.md).

#### Terrain (`terrain.py`)

- Reads single blocks of the Copernicus GLO-30 GeoTIFF files with HTTP range requests, and decodes them with `zlib` and `numpy`. No GDAL is needed.
- The sampled grid is cached next to the map data. A tile that is not published counts as sea when the land around it is low. Otherwise the base stays flat.
- GLO-30 measures roofs and trees. A morphological opening cuts off bumps narrower than about `150 m`, and a smoothing pass follows.
- `Ground` holds heights on an 80 x 80 grid. `Ground.at()` interpolates on the same triangles as the mesh, so positions computed in 2D match the solid.
- Roads and parks are the space between two copies of the ground, shifted up and down. They follow every slope with a constant thickness.
- Water is level. Pieces of water less than `3 mm` apart share the lowest level among them, so bridges do not split a river into steps.
- A building stands on the lowest ground below it, and all its parts share that level. On steep slopes it is raised until up to `1 mm` of wall shows on the high side.
- `--terrain-style steps` stacks horizontal slices of the smooth ground. Heights very close to a level are moved away from it, or the outline of a step could touch itself.

### Recipes (`recipe.py`)

- A recipe belongs to the command line, not to `core`. Its keys become flags and pass through the same `argparse` options, so a new flag works in recipes without extra code.
- `recipe_schema()` reads the same options. The website serves its output, and a test fails while `site/recipe.schema.json` is out of date.
- `wizard.py` only writes a recipe. The build that follows reads this file, so running it again gives the same model.
- Values are merged in the order defaults, recipe, flags. A center given as a flag replaces every center option of the recipe.

### 4. Validation and Output (`export.py`)

- Checks that the model is watertight and has a positive volume, then writes it to disk.
- A layered `3MF` holds one object with a part per layer. Colors use the color group of the materials extension. `Metadata/model_settings.config` gives slicers based on Bambu Studio and OrcaSlicer the filament number of each part. `palette.py` holds the colors, and equal colors share a filament.
- The `inspect` command runs the same validation on an existing file and adds the measurements of `print_report.py`.
- The thinnest wall is measured in 24 horizontal sections, straight from each upright surface to the parallel surface behind it. Surfaces shorter than `0.4 mm` and pointed corners do not count.

### 5. Previews (`preview.py`, `render.py`)

- `.svg` is drawn from the 2D city. `.html` and `.png` show the finished solids.
- The page is `viewer.html` with the model packed into it. A content security policy blocks every request, so it works offline and sends nothing. Hiding a part draws the height map for the shadows again.
- `render.py` draws the picture with `numpy` alone, so no image library or graphics card is needed.

### Place Names (`places.py`)

`find_place()` runs before the pipeline and returns coordinates and an OSM id. It follows the usage policy of the public Nominatim server: one request per second within a process, a user agent that names the project, and cached answers. The interfaces show the match, because a name can fit several places.

`find_area()` asks for ten matches and returns the first one with a border of `100 m` or more, because the best match is often a station or a building. The border is a `GeoJSON` object, which `area.py` reads in the same way as a file.

## Cross-Module Rules

| Topic | Rule | Reason |
| :--- | :--- | :--- |
| Units and origin | After `normalize.py` everything is in print millimeters. The origin is the corner of the base, or of the frame when there is one. | The scale is applied in one place. |
| Scale | `width_mm / (2 * radius_m)` | The base is always square. |
| Overlaps | The taller building stays and is subtracted from the shorter one. Ties are broken by `osm_id`. With terrain, only parts of one building are subtracted from each other. Different buildings stand at different levels, so their solids are fused instead. | Output is the same on every run. |
| Overlay grid | Shapely operations run on a 1 micron grid (`GRID_MM`). | `difference` can return wrong results for nearly identical edges. |
| Plate edge | On circles and octagons the city is clipped `0.02 mm` inside the outline. The frame reaches `0.05 mm` into the base in single-solid output. A route ends `0.01 mm` outside the city area there. | Equal distances would let walls and frame touch at single points. |
| Embedding | Buildings are sunk up to `0.2 mm` into the base. Total height does not change. | The union has no coplanar faces. |
| Vertex merging | Validation runs after coincident vertices are merged. | A mesh that looks closed in memory can open up when read from a file. |
| Seam width | If a pinched edge remains, the build is retried with the next values in `SEAMS_MM` and `MIN_EDGES_MM`. | Parts that touch at a corner are separated, and very short edges are removed. |
| Seam growth | In a single solid, water, roads, parks and buildings each grow by a different number of seams. | Equal growth can end two corners in the same vertical line. |
| Layered `3MF` | Each object is validated separately. | Neighbouring objects share walls. |

## Error Behavior

`EXPECTED_ERRORS` in `core/pipeline.py` lists the failures that are shown to the user as a message. The CLI turns them into exit code `1`, the MCP server into a `ToolError` response, and the HTTP API into a status code or a failed job. Any exception outside this list is a bug and appears as a traceback.
