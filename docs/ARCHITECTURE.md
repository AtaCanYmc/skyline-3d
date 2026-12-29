# Architecture and Data Pipeline

`skyline-3d` is a linear pipeline: each stage hands an immutable data structure or a mesh to the next. This document explains the stages and the rules that span several modules.

## Layers

| Layer | Responsibility |
| :--- | :--- |
| `skyline_3d/core/` | Interface-independent data and geometry pipeline. Does not write to the terminal or parse arguments. |
| `skyline_3d/cli.py` | Command line arguments, text output and exit codes. |
| `skyline_3d/mcp.py` | MCP server for AI assistants. Requires the optional `mcp` package. |

Dependencies point one way: `cli.py` and `mcp.py` use only the `core` package and never import each other. `core` does not import the interfaces either. Both interfaces do the same work through `build_model()` in `core/pipeline.py`.

## Data Flow

```mermaid
flowchart LR
    OSM["Overpass API"] -->|"way / relation"| Fetch["1. Data collection: osm.py"]
    Fetch <-->|"JSON"| Cache[("~/.cache/skyline-3d")]
    Fetch -->|"WGS84 rings"| Norm["2. Normalization: normalize.py"]
    Norm -->|"Print mm polygons and heights"| Mesh["3. Geometry: mesh_blocks.py"]
    Norm -.->|"--preview"| Preview["preview.py: SVG"]
    Mesh -->|"Solid model"| Export["4. Validation and output: export.py"]
    Export --> Out(["STL / 3MF"])
```

## Stages

### 1. Data Collection (`osm.py`)

- Fetches `way` and `relation` records tagged `building` from the Overpass API. With `--layers` it also requests water, parks and roads.
- Skips `way` records that belong to a building relation, so the same building is not produced twice.
- Caches responses under a hash of the query text. When the query changes, the old entry is not used.
- Responses with a `remark` are incomplete and are not cached.
- Cache entries never expire. Use `--no-cache` for fresh data.

### 2. Normalization (`normalize.py`)

All 2D work happens in this stage: UTM projection, scaling, clipping to the base, the thin section filter, height calculation and overlap resolution.

| Priority | Height source | Rule |
| :--- | :--- | :--- |
| 1 | `height` | The value in meters or feet is used directly. |
| 2 | `building:levels` | The number of levels is multiplied by `3.2 m`. |
| 3 | `--default-height-m` | Applied when neither tag is usable. The default is `9 m`. |

A value that cannot be parsed or is not positive falls through to the next source.

### 3. Geometry (`mesh_blocks.py`)

- Turns building polygons into solids with `manifold3d` and unions them with the base.
- In `STL` output, water and roads are carved into the base and parks are raised.
- When `3MF` and `--layers` are used together, `base`, `water`, `roads`, `parks` and `buildings` are produced as separate solids.
- The choice of geometry engine is recorded in [ADR-0001](adr/0001-geometry-engine.md).

### 4. Validation and Output (`export.py`)

- Checks that the model is watertight and has a positive volume, then writes it to disk.
- The `inspect` command runs the same validation on an existing file.

## Cross-Module Rules

| Topic | Rule | Reason |
| :--- | :--- | :--- |
| Units and origin | After `normalize.py` everything is in print millimeters. The origin is the corner of the base. | The scale is applied in one place. |
| Scale | `width_mm / (2 * radius_m)` | The base is always square. |
| Overlaps | The taller building stays and is subtracted from the shorter one. Ties are broken by `osm_id`. | Output is the same on every run. |
| Overlay grid | Shapely operations run on a 1 micron grid (`GRID_MM`). | `difference` can return wrong results for nearly identical edges. |
| Embedding | Buildings are sunk up to `0.2 mm` into the base. Total height does not change. | The union has no coplanar faces. |
| Vertex merging | Validation runs after coincident vertices are merged. | A mesh that looks closed in memory can open up when read from a file. |
| Seam width | If a pinched edge remains, the build is retried with the next value in `SEAMS_MM`. | Parts that touch at a corner are separated. |
| Layered `3MF` | Each object is validated separately. | Neighbouring objects share walls. |

## Error Behavior

`EXPECTED_ERRORS` in `core/pipeline.py` lists the failures that are shown to the user as a message. The CLI turns them into exit code `1`, and the MCP server into a `ToolError` response. Any exception outside this list is a bug and appears as a traceback.

## Not Available Yet

`--mode horizon` is a placeholder and exits with code `2`. The `mesh_horizon.py` module for this mode has not been written. The plan is in the [roadmap](ROADMAP.md).
