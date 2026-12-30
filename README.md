# skyline-3d

![skyline-3d: 3D printable city models from OpenStreetMap, with a model of Midtown Manhattan](site/assets/social.png)

[![CI](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/skyline-3d?color=0f4a58)](https://pypi.org/project/skyline-3d/)
[![License: MIT](https://img.shields.io/badge/license-MIT-0f4a58.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f4a58.svg)](pyproject.toml)

**English** | [Türkçe](README.tr.md) | [Website](https://atacanymc.com.tr/skyline-3d/en/)

`skyline-3d` makes 3D printable city models from OpenStreetMap. Give it a place name or a coordinate, and this Python CLI and library builds a watertight `STL` or `3MF` file of the buildings, with streets, water, parks and terrain if you like.

This command produces the model in the banner:

```bash
skyline-3d build --lat 40.7527 --lon -73.9772 --radius 350 --rotate 29 --layers --out manhattan.3mf
```

## Contents

- [Quick Start](#quick-start)
- [What It Produces](#what-it-produces)
- [CLI Usage](#cli-usage)
- [Python Library](#python-library)
- [MCP Server](#mcp-server)
- [HTTP API](#http-api)
- [How It Works](#how-it-works)
- [Limits](#limits)
- [Development](#development)
- [Documentation](#documentation)
- [License and Data Credit](#license-and-data-credit)

## Quick Start

Python `3.11+` and `2 GB` of free memory are enough for most models. See the [system requirements](docs/CLI.md#system-requirements).

```bash
pip install skyline-3d
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 250 --out galata.stl
```

Or answer a few questions instead of choosing flags. Enter accepts the suggested value:

```bash
skyline-3d new
```

The [form on the website](https://atacanymc.com.tr/skyline-3d/en/#builder) puts a command together in the browser. `skyline-3d new` looks up the place, writes a [recipe](#recipes-and-batch-builds) into the current folder, and builds the model with a 3D preview.

To work from the source instead:

```bash
git clone https://github.com/AtaCanYmc/skyline-3d.git
cd skyline-3d
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

From the repository folder, try it without a network request using the sample data:

```bash
skyline-3d build \
  --lat 38.4237 --lon 27.1428 --radius 200 \
  --input-osm tests/fixtures/sample_overpass.json \
  --out sample.stl

skyline-3d inspect sample.stl
```

`inspect` prints this report:

```text
Path:       sample.stl
Watertight: True
Volume:     69131.53 mm^3
Extents:    160.00 x 160.00 x 12.10 mm
Triangles:  96
Vertices:   50
Thin wall:  4.90 mm at x 88.4, y 63.1, z 8.9
Levels:     2.50 mm
```

## What It Produces

| `3MF` with `--layers` | `STL` with `--layers` |
| :---: | :---: |
| ![Galata model with coloured layers](docs/assets/galata-3mf.png) | ![Galata model in a single colour](docs/assets/galata-stl.png) |
| Base, water, roads, parks and buildings are separate parts of one object. Each has a color and a filament number. | A single solid. Water and roads are recessed, parks are raised. |

- Without `--layers` the model contains only the base and the buildings.
- By default, a model with open edges or without a positive volume is not written.

### Frame, Label and Skyline

| `--frame --label` | `--mode horizon` |
| :---: | :---: |
| ![Konak model with the bay, a dark frame and a raised label](docs/assets/konak-frame.png) | ![Skyline silhouette with Galata Tower in the middle](docs/assets/galata-horizon.png) |
| The frame and the label are separate parts in a layered `3MF`. | The tallest outline of the city seen from one direction, on a foot. |

```bash
skyline-3d build --lat 38.4189 --lon 27.1286 --radius 300 --layers \
  --frame --label "Izmir 38.419N 27.129E" --out konak.3mf

skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 \
  --mode horizon --bearing 0 --z-scale 2 --layers --label "Istanbul" --out skyline.3mf
```

The label of a skyline lies on the foot in front of it. With `--layers` and `.3mf` the skyline, the foot and the label are separate parts with their own colors, and the foot uses the `frame` color.

The images also use `--vary-default-height` and are drawn with the colors of the website viewer. The file itself uses `--palette`. For a wall piece, combine `--shape circle --frame --wall-mount --base-mm 5`.

### Streets, Squares and Rails

![Berlin Mitte with Hackescher Markt, wide streets and bridges over the Spree](docs/assets/mitte-streets.png)

The `roads` layer holds streets up to living streets, pedestrian streets and squares, and rail and tram tracks on the surface. Lawns, fountains and buildings on a square stay visible. Tunnels, footpaths and cycleways are left out. Tracks and lanes that lie too close together to print the ground between them are merged.

### Building Parts, Roofs and Bridges

| Manhattan | Île de la Cité, Paris |
| :---: | :---: |
| ![Midtown Manhattan with stepped towers](docs/assets/manhattan-setbacks.png) | ![Notre-Dame with its roof, and the bridges over the Seine](docs/assets/paris-bridges.png) |
| Towers with mapped `building:part` elements get their setbacks. | Mapped roofs get their shape. Bridges and piers cross the water. |

This needs no flag, but it depends on the map. Galata has no building parts, for example. Overhanging parts are filled down to the ground, so the model prints without supports. Bridges and piers need `--layers`.

### Terrain

| `--terrain` | `--terrain --terrain-style steps` |
| :---: | :---: |
| ![Galata on its hill, with streets that follow the slope](docs/assets/galata-terrain.png) | ![Kadifekale in Izmir as a stepped model](docs/assets/kadifekale-steps.png) |
| Streets and parks follow the slope, and water stays level. | Level steps, like a layered cardboard model. |

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 --layers \
  --terrain --out galata-terrain.3mf

skyline-3d build --lat 38.4137 --lon 27.1445 --radius 500 --layers \
  --terrain --terrain-style steps --terrain-step-mm 2 --out kadifekale.3mf
```

The ground comes from the Copernicus GLO-30 elevation model. Galata rises by `73 m`, which is `14.6 mm` on this model. Use `--terrain-scale 2` to bring out the ground of a flat city. `--terrain` also works with `--mode horizon`, where the hill becomes part of the silhouette.

When you share a terrain model, add this credit: "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved".

### Your Place, Route and Landmark

| `--route --highlight --rotate` | The same walk with `--palette night` |
| :---: | :---: |
| ![Rotated Galata model with a red walking route and Galata Tower in yellow](docs/assets/personal-route.png) | ![Galata in dark colors with a blue route and a yellow tower](docs/assets/personal-night.png) |
| The route and the building are parts of their own, so each can have its own color. | Built-in palettes stay within four filaments. |

```bash
skyline-3d build --place "Galata Tower" --radius 400 --layers --terrain \
  --rotate 20 --route walk.gpx --highlight way/23236783 \
  --palette "classic,route=#D9442E,highlight=#E0A43A" --out my-galata.3mf
```

- `--place` prints the match with its coordinates and OSM id before it builds. Check that it is the right place.
- `--route` reads tracks and routes from a `GPX` file and raises them `0.6 mm` above the ground. Sections under a building are hidden, and the route is cut at the edge of the base.
- `--highlight` takes the OSM id of a building. `--place` prints it, and so does the address bar of [openstreetmap.org](https://www.openstreetmap.org/) when you select a building there. An outline includes all of its parts.
- `--rotate` turns the city clockwise, for example to align a street grid with the frame.

The walk in the images is invented.

### A District as the Base

| `--area` | `--sublabel --north-arrow --scale-bar` |
| :---: | :---: |
| ![The Bereketzade district of Istanbul, cut out along its border, with Galata Tower](docs/assets/area-district.png) | ![Round Konak model with two lines of text, a north arrow and a scale bar on the frame](docs/assets/frame-marks.png) |
| The base follows the border of a district or the shore of an island. | The frame has room for a second line, true north and a scale. |

```bash
skyline-3d build --area-name "Bereketzade, Istanbul" --layers --terrain \
  --frame --wall-mount --base-mm 5 --out district.3mf

skyline-3d build --lat 38.4189 --lon 27.1286 --radius 300 --layers --shape circle \
  --frame 10 --label "Konak" --sublabel "38.419N 27.129E" \
  --north-arrow --scale-bar --palette night --out konak-round.3mf
```

- `--area-name` takes the border of a named district, neighborhood or island from OpenStreetMap. It uses the first match that has a border and is at least `100 m` wide, and prints its full name, OSM id and size before it builds. Large districts take minutes to download and build.
- `--area` reads polygons from a `GeoJSON` file in WGS84. You can draw one on [geojson.io](https://geojson.io/) or export a boundary from [Overpass Turbo](https://overpass-turbo.eu/).
- The area sets the center and the scale. `--width-mm` is its longer side, and it can be up to `40 km` across.
- Polygons that touch become one. Of separate pieces only the largest is used, and holes are filled. Necks thinner than `2 mm` on the model are removed.
- The frame around an area has straight walls and carries no text.

### Large Models in Tiles

![Six tiles of a Galata model, pulled apart](docs/assets/galata-tiles.png)

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 --layers --terrain \
  --width-mm 360 --base-mm 6 --frame 10 --label "Galata" \
  --tiles 2x3 --tile-holes 1.9x6 --out galata.3mf
```

- `--tiles 2x3` cuts the finished model into 2 columns and 3 rows, and writes one file per tile: `galata-r1c1.3mf` is the top left one. Buildings, streets and slopes continue in the next tile without a step.
- `--tiles auto --bed 220x220x250` chooses the smallest number of tiles that fit the printer, including the frame. A model that fits whole is written to one file.
- `--width-mm` is the width of all tiles together, without the frame.
- The label, and the arrow with the scale bar, move along the frame to stay on one tile. Text that is longer than a tile stays in the middle and is cut, and `build` says so.
- `--tile-holes` adds two holes to each shared side. `1.9x6` fits pieces of `1.75 mm` filament as pins, and `6.2x2.2` fits `6 x 2 mm` magnets. The base must be `2.2 mm` thicker than the hole is wide.
- The preview shows the whole model.

### Colors Without a Multi-Color Printer

```bash
skyline-3d build --lat 38.4189 --lon 27.1286 --radius 250 --layers \
  --inlay-gap-mm 0.15 --out konak.stl
```

- `konak.stl` is the city with pockets. `konak-water.stl`, `konak-parks.stl` and `konak-roads.stl` hold flat pieces to print in their own color and press into the pockets.
- `--inlay-gap-mm` is the gap on every side of a piece. `0.15` is a starting point that has not been tested in print yet, so try one small piece first.
- Strips narrower than `0.8 mm` and pieces below `10 mm²` stay part of the base.
- It needs a flat base of `2 mm` or more, and does not work with `--terrain`, `--tiles` or `--highlight`.

### Recipes and Batch Builds

Keep the options of a model in a `TOML` file. The keys are the flags without the leading dashes:

```toml
# konak.toml
lat = 38.4189
lon = 27.1286
radius = 300
layers = true
frame = 10
label = "Konak"
north-arrow = true
out = "out/konak.3mf"
```

```bash
skyline-3d build --config konak.toml
skyline-3d build --config konak.toml --palette night --out out/konak-night.3mf
skyline-3d batch konak.toml galata.toml
```

- Flags on the command line win over the recipe. Switches can be turned off again, for example with `--no-layers`.
- Paths in a recipe are relative to the recipe file.
- The map changes every day. Add `data = "konak-data.json"` to keep the map, elevation and place data of the first build. Later builds use this file, need no network and give the same model with the same version of `skyline-3d`.
- `batch` builds all recipes, also after one fails, and ends with a summary. The exit code is `1` if any recipe failed.
- Editors that support JSON schemas for `TOML`, such as VS Code with Even Better TOML, complete and check a recipe that starts with this line:

```toml
#:schema https://atacanymc.com.tr/skyline-3d/recipe.schema.json
```

### Quick Check

`--dry-run` checks every option before the first download, then reports the scale, the size, the tiles, the number of buildings and the share of default heights. It downloads the map data but writes no model or preview:

```bash
skyline-3d build --place "Galata Tower" --layers --tiles auto --bed 180x180x180 --out galata.3mf --dry-run
```

While a build runs in a terminal, the current step and its elapsed time appear on the error stream. `--quiet` hides them, and output that goes to a file or another program never contains them.

### Previews and Print Checks

| `--preview city.html` | `--preview city.png` |
| :---: | :---: |
| ![Browser page with a 3D model of Konak, switches for its parts, a palette menu and a slider for print layers](docs/assets/preview-html.png) | ![Shaded picture of Galata on its hill](docs/assets/preview-png.png) |
| One file that opens in any current browser, without a network. Turn, zoom, step through the print layers, hide parts and try the palettes. | A `1600 x 1200` picture in the colors of `--palette`. |

- The `.html` page tells how many buildings have no height in the map, and can mark them.
- `--preview city.svg` draws a top-down plan. Buildings with a tagged height are blue in it.
- `inspect` lists the volume of each part, the thinnest wall, and the flat levels that suit a filament change. Add `--bed 220x220x250` to check the size against your printer.
- `--engrave-credit` puts the map credit, the scale and the coordinates on the underside, so they stay with the object.

## CLI Usage

The [command line guide](docs/CLI.md) explains the options in groups, the combinations that work, the output and the recipes.

### `skyline-3d build`

| Flag | Description | Default |
| :--- | :--- | :--- |
| `--config` | `TOML` recipe with any of the options below. Flags win over it. | None |
| `--dry-run` | Checks the options and the map data and shows the size of the model. Writes no model or preview. | Off |
| `-q`, `--quiet` | Hides the progress on a terminal. | Off |
| `--lat` | Center latitude, WGS84 degrees. | Required without `--place`, `--area` or `--area-name` |
| `--lon` | Center longitude, WGS84 degrees. | Required without `--place`, `--area` or `--area-name` |
| `--place` | Place name to use as the center, instead of `--lat` and `--lon`. | None |
| `--area` | `GeoJSON` file with a polygon that becomes the outline of the base. Replaces `--lat`, `--lon`, `--place`, `--radius` and `--shape`. | None |
| `--area-name` | Name of a district or an island whose border becomes the outline of the base. Replaces the same flags as `--area`. | None |
| `--geocoder-url` | Nominatim search URL for `--place` and `--area-name`. | Public OpenStreetMap server |
| `--out` | Output path: `.stl` or `.3mf`. | Required |
| `--radius` | Half the side length of the square area, in meters. | `500` |
| `--width-mm` | Side length of the base in millimeters. | `160` |
| `--base-mm` | Base thickness in millimeters. | `2.5` |
| `--min-wall-mm` | Building sections thinner than this are dropped, in millimeters. | `0.8` |
| `--z-scale` | Vertical scale multiplier. | `1.0` |
| `--default-height-m` | Height for buildings without a height tag, in meters. | `9.0` |
| `--estimate-heights` | Gives buildings without a height the median of the known heights in the area. Needs 20 of them. | Off |
| `--vary-default-height` | Varies default heights by up to 20% per building. Tagged heights are kept. | Off |
| `--min-tower-mm` | Widens tagged towers of `15 m` or more that are narrower than this, in millimeters. `0` is off. | `0` |
| `--layers` | Adds sea, water, parks, and roads with squares and rails. | Off |
| `--palette` | Colors of a layered `3MF`: `classic`, `night`, `terracotta`, or pairs such as `night,water=#0F5C78`. | `classic` |
| `--rotate` | Turns the city clockwise on the base, in degrees. | `0` |
| `--route` | `GPX` file whose tracks and routes are raised on the ground. | None |
| `--route-mm` | Width of the route in millimeters, `0.4` or more. | `1.2` |
| `--highlight` | OSM id of a building that becomes its own part, such as `way/123`. Can be repeated. Requires `--layers` and `.3mf`. | None |
| `--tiles` | Cuts the model into `COLUMNSxROWS` tiles, up to `10x10`, with one file per tile. `auto` fits them to `--bed`. | None |
| `--bed` | Printer size for `--tiles auto`, such as `220x220x250` in millimeters. | None |
| `--tile-holes` | Holes for pins or magnets between tiles, `DIAMETERxDEPTH` in millimeters. Requires `--tiles`. | None |
| `--inlay-gap-mm` | Writes water, parks, roads and the route as loose pieces to press into the base, with this gap around them, `0.05` to `1` mm. Requires `--layers`. `0` is off. | `0` |
| `--shape` | Base shape: `square`, `circle` or `octagon`. | `square` |
| `--frame` | Adds a chamfered frame around the base. Takes a width from `2` to `30` mm, or `5` without a value. | Off |
| `--label` | Raised text on the lower frame strip, which requires `--frame`, or on the foot of `horizon`. | None |
| `--sublabel` | Smaller second line below `--label`. Requires `--frame 9` or more. | None |
| `--north-arrow` | Raised arrow to true north on the upper frame strip. Requires `--frame 5` or more. | Off |
| `--scale-bar` | Raised scale bar on the upper frame strip. Requires `--frame 5` or more. | Off |
| `--wall-mount` | Cuts a keyhole into the back. Requires `--base-mm 5` or more. | Off |
| `--terrain` | Shapes the ground from elevation data instead of a flat base. | Off |
| `--terrain-scale` | Extra vertical scale for the ground only. Multiplies with `--z-scale`. | `1.0` |
| `--terrain-style` | `smooth` slopes or level `steps`. | `smooth` |
| `--terrain-step-mm` | Height of one step in millimeters, `0.2` or more. | `1.0` |
| `--engrave-credit` | Engraves the map credit, scale and coordinates into the underside. Requires `--base-mm 1.5` or more. | Off |
| `--preview` | Path for a preview: `.html` page, `.png` picture or `.svg` plan. | None |
| `--data` | `JSON` file that keeps the downloaded data. Later builds read it and need no network. | None |
| `--input-osm` | Reads a local Overpass JSON file instead of the network. | None |
| `--cache-dir` | Cache directory for map and elevation data. | `~/.cache/skyline-3d` |
| `--no-cache` | Skips the cache and requests fresh data. | Off |
| `--allow-non-manifold` | Also writes a model that fails validation. | Off |
| `--mode` | `blocks` for a city plate, `horizon` for a skyline silhouette. | `blocks` |
| `--bearing` | Viewing direction of `horizon`, in degrees clockwise from north. | `0` |
| `--depth-mm` | Thickness of the `horizon` silhouette in millimeters. | `6` |

The scale is `width_mm / (2 * radius)`. A larger radius fits a wider area on the same base, so buildings get smaller. A frame is added outside `--width-mm`.

`horizon` cannot be combined with `--shape`, `--area`, `--area-name`, `--frame`, `--sublabel`, `--north-arrow`, `--scale-bar`, `--wall-mount`, `--engrave-credit`, `--rotate`, `--route`, `--highlight` or `--tiles`. `--tiles` cannot be combined with `--wall-mount`.

### `skyline-3d new`

Asks for the place, the size, the layers, the terrain, the label and the printer, then writes a recipe and builds it. Existing files are never replaced. `--quiet` hides the progress.

### `skyline-3d batch`

Takes one or more recipe files: `skyline-3d batch a.toml b.toml`. Each recipe needs an `out` of its own. `--quiet` hides the progress.

### `skyline-3d schema`

Prints the JSON schema of recipes, for editors without access to the website.

### `skyline-3d completion`

Prints a script that completes commands, flags and choices in `bash`, `zsh` or `fish`. To load it in every new shell, add this line to `~/.zshrc`, after `compinit`:

```bash
eval "$(skyline-3d completion zsh)"
```

In `~/.bashrc`, use `bash` instead of `zsh`. For fish, save the output as `~/.config/fish/completions/skyline-3d.fish`.

### `skyline-3d inspect`

| Flag | Description |
| :--- | :--- |
| `--json` | Prints the report as JSON. |
| `--bed` | Checks the size against a printer, such as `220x220x250` in millimeters. |
| `--allow-non-manifold` | Exits with `0` even if the model is not watertight. |

Exit codes: `0` success, `1` data or geometry error, `2` invalid usage.

## Python Library

The same pipeline is available through `skyline_3d.core`:

```python
from pathlib import Path

from skyline_3d.core import build_model

result = build_model(
    38.4237,
    27.1428,
    Path("sample.3mf"),
    radius_m=200,
    layers=True,
    input_osm=Path("tests/fixtures/sample_overpass.json"),
)
print(result.report.volume_mm3, result.default_height_percent)
```

Related options can be passed as groups instead of single keywords. Every field has the name of its keyword, and both forms can be mixed:

```python
from pathlib import Path

from skyline_3d.core import BuildingOptions, PlateOptions, TerrainOptions, build_model

result = build_model(
    41.0256,
    28.9742,
    Path("galata.3mf"),
    PlateOptions(frame_mm=5, label="Galata"),
    BuildingOptions(z_scale=1.2),
    TerrainOptions(),
    radius_m=250,
    layers=True,
)
```

| Group | Content |
| :--- | :--- |
| `PlateOptions` | Size, shape, frame, text, wall mount and engraved credit. |
| `BuildingOptions` | Vertical scale, default heights, wall limits and highlighted buildings. |
| `TerrainOptions` | Shape of the ground. Passing it turns the terrain on. |
| `SkylineOptions` | Bearing and depth. Passing it selects `horizon`. |
| `TileOptions` | Tiles, printer size and holes. |
| `DataOptions` | Saved data, local input file and cache. |

The package ships type annotations, so editors and type checkers know every option.

Without `input_osm` the data comes from the Overpass API. When the main server is busy, the same query goes to a second public server, `overpass.private.coffee`. With `terrain=True`, elevation blocks come from the public Copernicus bucket on AWS. `skyline-3d new`, `--place`, `--area-name`, `find_place()` and `find_area()` send the place name to the public [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) server, at most once per second, and cache the answer. `GPX` files are read locally and never uploaded. Expected failures are listed in `skyline_3d.core.EXPECTED_ERRORS`.

## MCP Server

AI assistants can build and check models over MCP. Support is an optional extra:

```bash
pip install "skyline-3d[mcp]"
```

Add this to your MCP client configuration:

```json
{
  "mcpServers": {
    "skyline-3d": { "command": "/full/path/to/skyline-3d-mcp" }
  }
}
```

| Tool | Description |
| :--- | :--- |
| `build_model` | Builds an `STL` or `3MF` from a coordinate or a named district. Never overwrites an existing file. |
| `find_place` | Looks up a place name and returns its coordinates and OSM id. |
| `inspect_model` | Returns watertightness, volume, size and print checks of an existing file. |

The [MCP guide](docs/MCP.md) covers the setup of common clients, every parameter, the results and security.

## HTTP API

Other programs can build models over HTTP. Support is an optional extra:

```bash
pip install "skyline-3d[api]"
skyline-3d-api
```

Open `http://localhost:8000` to choose the area on a map, build the model, turn it and download it. The server has no login.

Programs use the same address. A build runs as a job:

| Request | Description |
| :--- | :--- |
| `POST /models` | Checks the options and queues a build. |
| `GET /models/{id}` | Returns its state, files and metrics. |
| `GET /models/{id}/files/{name}` | Downloads a file. |
| `GET /places?name=` | Looks up a place name. |
| `POST /inspect` | Checks an `STL` or `3MF` file. |

Each build runs in its own process with limits for time and memory. The [API guide](docs/API.md) lists every option, the errors and the limits, and shows how to run the server [in a container](docs/API.md#run-it-in-a-container). The folder [`bruno/`](bruno) has ready requests for [Bruno](https://www.usebruno.com/).

## How It Works

```mermaid
flowchart LR
    A["OpenStreetMap"] --> B["osm.py<br/>data and cache"]
    B --> C["normalize.py<br/>2D cleanup, scale, heights"]
    C --> D["mesh_blocks.py / mesh_horizon.py<br/>solid model"]
    D --> E["export.py<br/>validation"]
    E --> F["STL / 3MF"]
```

Building height is read from these sources, in order:

1. The `height` tag, in meters or feet.
2. The `building:levels` tag, at `3.2 m` per level.
3. The `--default-height-m` value.

The `height` tag includes the roof. With `building:levels`, the roof is added on top. `gabled`, `hipped`, `pyramidal`, `dome` and `skillion` roofs are supported, and every other shape stays flat.

Every `build` prints the share of buildings that use the default height. It is `98.7%` in the Galata example, which is why most of its buildings are equally tall. `--vary-default-height` breaks up that flat look with estimated heights. Where at least 20 buildings on the model have a height, `--estimate-heights` uses their median instead of `9 m`. The share still counts these buildings as default.

## Limits

- **Sea:** Sea needs a coastline that crosses the base. A base entirely in open water, or an incomplete coastline, stays dry.
- **Terrain:** The elevation data has a `30 m` grid and includes roofs and trees. Smoothing removes most of them, and also small cuttings and embankments. Where no data is published, such as Armenia, the base stays flat and `build` says so.
- **Bridges:** Decks lie at ground level. The space below them is solid.
- **Labels:** Latin, Greek and Cyrillic letters, digits and common punctuation, written in capitals. Other scripts are rejected.
- **Out of scope:** Textures, a browser editor, trees, vehicles and street furniture.

## Development

| Command | What it does |
| :--- | :--- |
| `make setup` | Creates `.venv` and installs development dependencies. |
| `make ci` | Runs lint, format check, type check, and tests with at least `85%` coverage. |
| `make demo-layers` | Builds and checks a layered `3MF` from the sample data. |
| `make dist-check` | Builds the package and tests the installed wheel. |
| `make help` | Lists every target. |

```text
.
├── bruno/                requests for the HTTP API
├── docs/                 architecture, printing guide, roadmap, ADR
├── scripts/              generates the models on the website
├── site/                 GitHub Pages site
├── src/skyline_3d/
│   ├── cli.py            command line interface
│   ├── recipe.py         TOML recipes for the CLI
│   ├── wizard.py         questions of skyline-3d new
│   ├── completion.py     shell completion scripts
│   ├── mcp.py            MCP server
│   ├── api.py            HTTP API
│   ├── worker.py         processes of the HTTP API
│   └── core/             interface-independent data and geometry pipeline
└── tests/                offline tests and sample data
```

Contribution rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

- [Command line guide](docs/CLI.md)
- [MCP server guide](docs/MCP.md)
- [HTTP API guide](docs/API.md)
- [Architecture and data pipeline](docs/ARCHITECTURE.md)
- [3D printing guide](docs/PRINTING.md)
- [Roadmap](docs/ROADMAP.md)
- [ADR-0001: Manifold geometry and boolean union](docs/adr/0001-geometry-engine.md)
- [ADR-0002: Sources for missing building heights](docs/adr/0002-building-height-sources.md)
- [Security policy](SECURITY.md)

## License and Data Credit

The code is licensed under the [MIT License](LICENSE).

Map data is [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), licensed under [ODbL](https://opendatacommons.org/licenses/odbl/). Include this credit when you share a model or an image of it. The sample models and images in this repository come from the same data. Images with terrain also use Copernicus elevation data, credited under [Terrain](#terrain).

The Archivo typeface on the website is distributed under the [SIL Open Font License](site/assets/fonts/LICENSE).
