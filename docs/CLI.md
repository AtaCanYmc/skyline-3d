# Command Line Guide

`skyline-3d` turns OpenStreetMap data into `STL` and `3MF` city models. This guide covers every command and option. For print settings, see the [printing guide](PRINTING.md). To let an AI assistant run the same tool, see the [MCP guide](MCP.md).

- [Installation](#installation)
- [Commands](#commands)
- [First Model](#first-model)
- [Build Options](#build-options)
- [Which Options Work Together](#which-options-work-together)
- [Output](#output)
- [Recipes](#recipes)
- [Batch Builds](#batch-builds)
- [Checking a Model](#checking-a-model)
- [Shell Completion](#shell-completion)
- [Network, Cache and Privacy](#network-cache-and-privacy)
- [Scripts and Exit Codes](#scripts-and-exit-codes)
- [Troubleshooting](#troubleshooting)

## Installation

Python 3.11 or newer is required.

```bash
python -m venv .venv
source .venv/bin/activate
pip install skyline-3d
skyline-3d --version
```

On Windows, activate the environment with `.venv\Scripts\activate`.

### System Requirements

| Resource | Needed |
| :--- | :--- |
| System | 64-bit Linux, macOS or Windows. All three are tested. |
| Memory | `1 GB` free for a radius up to `500 m`, `2 GB` up to `1500 m`, on the default width of `160 mm`. |
| Disk | About `150 MB` for the package and its libraries, and a few megabytes per area for cached map data. |
| Network | Only for areas that are not saved yet. See [Network, Cache and Privacy](#network-cache-and-privacy). |
| Graphics card | Not used. The `.html` preview needs a browser with WebGL2. |

Measured with Galata in Istanbul, a dense area, as a `3MF` with `--layers`. The computer was an Apple M5 Pro with cached map data, so expect longer times on older ones:

| Radius | Time | Peak memory | File |
| ---: | ---: | ---: | ---: |
| `250 m` | `0.8 s` | `0.3 GB` | `0.6 MB` |
| `500 m` | `2.3 s` | `0.8 GB` | `1.8 MB` |
| `1000 m` | `4.2 s` | `1.4 GB` | `3.4 MB` |
| `1500 m` | `5.7 s` | `1.3 GB` | `4.6 MB` |
| `1500 m` with `--terrain` | `6.7 s` | `1.5 GB` | `7.4 MB` |

Memory hardly grows above `1000 m`, because more buildings become too small to print and are left out. A larger `--width-mm` keeps more of them: `--radius 1000 --width-mm 400` needed `2.6 GB`. The first download of an area can take longer than the build.

## Commands

| Command | Purpose |
| :--- | :--- |
| `skyline-3d new` | Asks a few questions, writes a recipe and builds it. |
| `skyline-3d build` | Builds one model from flags, a recipe or both. |
| `skyline-3d batch` | Builds several recipes in one run. |
| `skyline-3d inspect` | Checks an existing `STL` or `3MF` file. |
| `skyline-3d schema` | Prints the JSON schema of recipes. |
| `skyline-3d completion` | Prints a completion script for `bash`, `zsh` or `fish`. |

`skyline-3d COMMAND --help` lists the options of a command. `-v` or `--verbose` turns on debug messages and goes before the command: `skyline-3d -v build ...`.

## First Model

The guided start needs no flags:

```bash
skyline-3d new
```

It asks for the place, the size, the layers, the terrain, the label and the printer. Press Enter to accept a value in brackets. It writes a recipe such as `galata-kulesi.toml` into the current folder and offers to build it. Existing files are never replaced. The questions need a terminal, so use `build` in scripts.

The same kind of model as a single command:

```bash
skyline-3d build --place "Galata Tower" --radius 250 \
  --layers --frame --label "Galata" \
  --preview galata.html --out galata.3mf
```

Open `galata.html` in a browser to look at the model, and `galata.3mf` in your slicer to print it.

To check the options and the size first, add `--dry-run`. It downloads the map data but writes no model or preview.

The [form on the website](https://atacanymc.com.tr/skyline-3d/en/#builder) puts a command or a recipe together in the browser.

## Build Options

`--out` is always required, as a flag or in the recipe. The center is required as well: use exactly one of `--lat` with `--lon`, `--place`, `--area` or `--area-name`.

### Place and Area

| Option | Description | Default |
| :--- | :--- | :--- |
| `--lat` | Center latitude in WGS84 degrees. | None |
| `--lon` | Center longitude in WGS84 degrees. | None |
| `--place` | Place name to center on. The match is printed with its coordinates and OSM id. | None |
| `--radius` | Half the side length of the square area in meters. | `500` |
| `--area` | `GeoJSON` file with a polygon in WGS84 that becomes the outline of the base. | None |
| `--area-name` | Name of a district, neighborhood or island whose border becomes the outline of the base. | None |
| `--rotate` | Turns the city clockwise on the base, in degrees. | `0` |
| `--geocoder-url` | Nominatim search URL for `--place` and `--area-name`. | Public OpenStreetMap server |

- The scale is `width_mm / (2 * radius)`. A larger radius puts more city on the same base, so buildings get smaller.
- `--area-name` uses the first match that has a border and is at least `100 m` wide. An area can be up to `40 km` across. Large districts take minutes to download and build.
- Of an area with separate pieces, only the largest is used. Holes are filled, and necks thinner than `2 mm` on the model are removed.
- Check the printed match. Many names exist more than once, so add the city: `--place "Konak, Izmir"`.

### Size and Heights

| Option | Description | Default |
| :--- | :--- | :--- |
| `--width-mm` | Side length of the base in millimeters. With `--area`, the longer side. | `160` |
| `--base-mm` | Base thickness in millimeters. | `2.5` |
| `--z-scale` | Vertical scale of the whole model. | `1.0` |
| `--min-wall-mm` | Building sections thinner than this are dropped, in millimeters. | `0.8` |
| `--min-tower-mm` | Widens tagged towers of `15 m` or more that are narrower than this, in millimeters. `0` is off. | `0` |
| `--default-height-m` | Height of buildings without a height tag, in meters. | `9.0` |
| `--estimate-heights` | Gives buildings without a height the median of the known heights in the area. Needs 20 of them. | Off |
| `--vary-default-height` | Varies default heights by up to 20% per building. Tagged heights are kept. | Off |

A height comes from the `height` tag, then from `building:levels` at `3.2 m` per level, then from `--default-height-m`. `build` prints the share of buildings with the default height. Where that share is high, two options help. Both give estimates, not map data:

- `--estimate-heights` replaces the default with the median of the buildings on the model that have a height. `build` prints the value and the number of buildings behind it. With fewer than 20 of them, the default stays.
- `--vary-default-height` makes the model less flat. It works on top of `--estimate-heights`.

### Layers and Colors

| Option | Description | Default |
| :--- | :--- | :--- |
| `--layers` | Adds sea, water, parks, and roads with squares and rails. | Off |
| `--palette` | Colors of a layered `3MF`: a palette, `layer=#RRGGBB` pairs, or both. | `classic` |
| `--route` | `GPX` file whose tracks and routes are raised `0.6 mm` above the ground. | None |
| `--route-mm` | Width of the route in millimeters, `0.4` or more. | `1.2` |
| `--highlight` | OSM id of a building that becomes its own part, such as `way/123`. Can be repeated. | None |

The `roads` layer holds streets, pedestrian streets and squares, and rail and tram tracks on the surface. Tunnels, footpaths and cycleways are left out. Ground between two tracks or lanes that is thinner than `--min-wall-mm` is filled.

In an `STL`, water and roads are recessed and parks are raised. In a `3MF`, every layer is its own part with a color and a filament number.

The built-in palettes are `classic`, `night` and `terracotta`. Each uses at most four filaments. Single layers can be changed after the palette name:

```bash
skyline-3d build --place "Galata Tower" --radius 400 --layers \
  --route walk.gpx --highlight way/23236783 \
  --palette "night,route=#D9442E,highlight=#F4F4F0" --out walk.3mf
```

Layer names are `base`, `water`, `roads`, `parks`, `buildings`, `highlight`, `route`, `frame` and `label`. Layers of the same color share a filament. Quote the value, because `#` starts a comment in some shells.

### Terrain

| Option | Description | Default |
| :--- | :--- | :--- |
| `--terrain` | Shapes the ground from Copernicus elevation data. | Off |
| `--terrain-scale` | Extra vertical scale for the ground only. Multiplies with `--z-scale`. | `1.0` |
| `--terrain-style` | `smooth` slopes or level `steps`. | `smooth` |
| `--terrain-step-mm` | Height of one step in millimeters, `0.2` or more. | `1.0` |

`build` prints the relief in meters and on the model. It also prints the credit that you must keep when you share a terrain model. The base stays flat where the relief is below `0.2 mm` on the model or no data is published.

### Base, Frame and Text

| Option | Description | Default |
| :--- | :--- | :--- |
| `--shape` | `square`, `circle` or `octagon`. | `square` |
| `--frame` | Chamfered frame around the base, `2` to `30` mm wide. `5` without a value. | Off |
| `--label` | Raised text on the lower side of the frame, or on the foot of a skyline. | None |
| `--sublabel` | Smaller second line below `--label`. | None |
| `--north-arrow` | Arrow to true north on the upper side of the frame. | Off |
| `--scale-bar` | Scale bar on the upper side of the frame. | Off |
| `--wall-mount` | Keyhole in the back, to hang the model on a screw. | Off |
| `--engrave-credit` | Map credit, scale and coordinates on the underside. | Off |

The frame is added outside `--width-mm`. A `160 mm` model with a `5 mm` frame is `170 mm` wide. Text uses Latin, Greek and Cyrillic letters, digits and common punctuation, and is written in capitals.

### Skyline

| Option | Description | Default |
| :--- | :--- | :--- |
| `--mode` | `blocks` for a city plate, `horizon` for a skyline silhouette. | `blocks` |
| `--bearing` | Viewing direction in degrees clockwise from north. | `0` |
| `--depth-mm` | Thickness of the silhouette in millimeters. | `6` |

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 \
  --mode horizon --bearing 0 --z-scale 2 --label "Istanbul" --out skyline.stl
```

### Tiles

| Option | Description | Default |
| :--- | :--- | :--- |
| `--tiles` | Cuts the model into `COLUMNSxROWS` tiles, up to `10x10`, or `auto`. | None |
| `--bed` | Printer size for `--tiles auto`, such as `220x220x250` in millimeters. | None |
| `--tile-holes` | Holes for pins or magnets between tiles, `DIAMETERxDEPTH` in millimeters. | None |

`--tiles 2x3 --out city.3mf` writes `city-r1c1.3mf` to `city-r3c2.3mf`. Row 1 is at the top and column 1 on the left. Tiles outside a round or free outline are left out. `--width-mm` is the width of all tiles together, and each tile must be at least `20 mm` wide and deep.

`--tiles auto` uses as few tiles as fit the bed, including the frame. A model that fits whole is written to `--out` itself.

### Inlays

| Option | Description | Default |
| :--- | :--- | :--- |
| `--inlay-gap-mm` | Gap around loose pieces for water, parks, roads and the route, `0.05` to `1` mm. `0` is off. | `0` |

`--inlay-gap-mm 0.15 --out city.stl` writes the city with pockets to `city.stl`, and up to four files with flat pieces: `city-water.stl`, `city-parks.stl`, `city-roads.stl` and `city-route.stl`. Print each in its own color and press the pieces into the pockets. The pockets are `1.2 mm` deep, or half of a base thinner than `2.4 mm`. Strips narrower than `0.8 mm` and pieces below `10 mm²` stay part of the base. See [the printing guide](PRINTING.md#inlays).

### Files, Data and Runs

| Option | Description | Default |
| :--- | :--- | :--- |
| `--out` | Output path, `.stl` or `.3mf`. Missing folders are created. | Required |
| `--preview` | Second output: `.html` 3D page, `.png` picture or `.svg` plan. | None |
| `--config` | `TOML` recipe with any of these options. | None |
| `--dry-run` | Checks options and map data, and shows the size. Writes no model or preview. | Off |
| `--quiet` | Hides the progress on a terminal. Short form `-q`. | Off |
| `--data` | JSON file that keeps the downloaded data. Later builds read it and need no network. | None |
| `--input-osm` | Overpass JSON file to read instead of the network. | None |
| `--cache-dir` | Folder for cached map, elevation and place data. | `~/.cache/skyline-3d` |
| `--no-cache` | Requests fresh data for this run. Neither reads nor updates the cache. | Off |
| `--allow-non-manifold` | Also writes a model that fails validation. | Off |

`build` replaces an existing file at `--out` or `--preview` without asking.

## Which Options Work Together

Wrong combinations are reported before the map data is downloaded.

| Option | Needs |
| :--- | :--- |
| `--palette`, `--highlight` | `--layers` and a `.3mf` output |
| `--label` | `--frame 5` or more, or `--mode horizon` with `--depth-mm 3` or more |
| `--sublabel` | `--label` and `--frame 9` or more |
| `--north-arrow`, `--scale-bar` | `--frame 5` or more |
| `--wall-mount` | `--base-mm 5` and `--width-mm 60` or more |
| `--engrave-credit` | `--base-mm 1.5` or more |
| `--terrain-scale`, `--terrain-style`, `--terrain-step-mm` | `--terrain` |
| `--tiles auto` | `--bed` |
| `--inlay-gap-mm` | `--layers`, and `--base-mm 2` or more |
| `--bed` | `--tiles auto` |
| `--tile-holes` | `--tiles`, and a base at least `2.2 mm` thicker than the hole is wide |

The frame widths are the recommended values. Text and marks are accepted from a `4 mm` frame, but such small letters are hard to print.

| Option | Cannot be combined with |
| :--- | :--- |
| `--area`, `--area-name` | `--lat`, `--lon`, `--place`, `--radius`, `--shape`, `--label`, `--sublabel`, `--north-arrow`, `--scale-bar` |
| `--tiles` | `--wall-mount` |
| `--inlay-gap-mm` | `--terrain`, `--tiles`, `--highlight`, `--mode horizon` |
| `--mode horizon` | `--shape`, `--area`, `--area-name`, `--frame`, `--sublabel`, `--north-arrow`, `--scale-bar`, `--wall-mount`, `--engrave-credit`, `--rotate`, `--route`, `--highlight`, `--tiles` |

## Output

A build ends with a report:

```text
Place:      Galata Kulesi, Büyük Hendek Caddesi, ..., İstanbul, ..., Türkiye
Center:     --lat 41.025641 --lon 28.974213 (way/23236783)
Path:       galata.3mf
Watertight: True
Volume:     115279.50 mm^3
Extents:    170.00 x 170.00 x 22.53 mm
Triangles:  37054
Vertices:   19143
Buildings:  604 (filtered: 28, default height: 98.7%)
Sources:    heights from height (2), building:levels (6), default (596)
Map data:   2026-12-29T22:34:30Z (0 days old)
```

| Line | Meaning |
| :--- | :--- |
| `Place`, `Center` | The match for `--place`. The id in brackets works with `--highlight` if it is a building. |
| `Watertight` | The mesh has no open edges. A model that fails is not written without `--allow-non-manifold`. |
| `Volume` | Volume of the solid model. The slicer adds infill, so the print uses less. |
| `Extents` | Width, depth and height, including the frame. |
| `Buildings` | Buildings on the model. `filtered` counts those that were too small or thin to print. |
| `Sources` | Where the heights come from. `estimate` replaces `default` with `--estimate-heights`. A building with parts from several sources counts for the least certain one. |
| `Map data` | Time and age of the OpenStreetMap data. |

Some options add lines:

| Line | Appears with |
| :--- | :--- |
| `Area` | `--area` or `--area-name`: width, center and pieces that were left out |
| `Tile` | `--tiles`: path and size of every tile |
| `Terrain`, `Credit` | `--terrain`: relief, and the credit to keep |
| `Note` | Default heights that were varied, or text that a tile cut runs through |

While a build runs in a terminal, the current step and its elapsed time appear on the error stream. They never appear in redirected output.

## Recipes

A recipe keeps the options of a model in a `TOML` file. The keys are the flags without the leading dashes:

```toml
#:schema https://atacanymc.com.tr/skyline-3d/recipe.schema.json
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
skyline-3d build --config konak.toml --palette night --out konak-night.3mf
```

- **Order:** flags on the command line win over the recipe, and the recipe wins over the defaults.
- **Switches:** write `true` or `false`. Turn one off again on the command line with its `--no-` form, such as `--no-layers`. `frame` takes a width or `true`.
- **Center:** a flag such as `--place` replaces `lat`, `lon`, `place`, `area` and `area-name` of the recipe together.
- **Paths:** paths in a recipe are relative to the recipe file. Paths in flags are relative to the current folder.
- **Lists:** `highlight` takes a list, such as `["way/123", "way/456"]`. Every other option takes one value.
- **Data:** `data = "konak-data.json"` keeps the downloads next to the recipe. See [Saved Data](#saved-data).
- **Mistakes:** an unknown or repeated option stops the build and names the option.

Editors with JSON schema support for `TOML`, such as VS Code with Even Better TOML, use the first line of the example to complete and check the file. `skyline-3d schema > recipe.schema.json` saves the schema for work without a network.

## Batch Builds

```bash
skyline-3d batch konak.toml galata.toml
```

Recipes are built in order. If one fails, the rest still run. The summary comes last:

```text
Built 1 of 2 recipes
ok      konak.toml: konak.3mf
failed  galata.toml: unknown option radus
```

Each recipe needs an `out` of its own. A recipe that would write to a file of an earlier one, including tiles and previews, is not built. The exit code is `1` if any recipe failed.

## Checking a Model

`inspect` reads any `STL` or `3MF`, not only files from `skyline-3d`:

```bash
skyline-3d inspect sample.3mf --bed 220x220x250
```

```text
Path:       sample.3mf
Watertight: True
Volume:     83310.64 mm^3
Extents:    170.00 x 170.00 x 12.10 mm
Triangles:  1996
Vertices:   1010
Parts:      base 64.0, label 0.0, frame 14.2, buildings 5.1 cm^3
Thin wall:  4.90 mm at x 88.5, y 68.4, z 5.7
Levels:     2.50, 4.50 mm
Bed:        fits 220x220x250 mm
```

| Option | Description |
| :--- | :--- |
| `--bed` | Compares the size with a printer, `WIDTHxDEPTHxHEIGHT` in millimeters. |
| `--json` | Prints the report as JSON. |
| `--allow-non-manifold` | Reports a model that is not watertight and exits with `0`. |

`Thin wall` is the thinnest wall and its position. Compare it with your nozzle. `Levels` are flat heights that suit a filament change on a printer with one extruder. A model that does not fit the bed is reported but does not change the exit code.

In the JSON, the print checks are under `print`:

```bash
skyline-3d inspect sample.3mf --bed 220x220x250 --json | jq .print.fits_bed
```

| Field | Content |
| :--- | :--- |
| `is_watertight` | `true` if the mesh has no open edges |
| `volume_mm3`, `extents_mm` | Volume and size |
| `bounds_min_mm`, `bounds_max_mm` | Corners of the bounding box |
| `triangle_count`, `vertex_count` | Size of the mesh |
| `print.part_volumes_mm3` | Volume of each part |
| `print.flat_levels` | `z_mm` and `area_mm2` of each flat level |
| `print.thinnest_wall_mm`, `print.thinnest_wall_at_mm` | Thinnest wall and its position |
| `print.fits_bed` | Result of `--bed`, or `null` without it |

## Shell Completion

Completion covers commands, flags and choices such as palette names.

| Shell | Setup |
| :--- | :--- |
| `zsh` | Add `eval "$(skyline-3d completion zsh)"` to `~/.zshrc`, after `compinit`. |
| `bash` | Add `eval "$(skyline-3d completion bash)"` to `~/.bashrc`. |
| `fish` | Run `skyline-3d completion fish > ~/.config/fish/completions/skyline-3d.fish`. |

The command must be on the `PATH` when the shell starts. The `fish` script has not been tried in a real shell yet.

## Network, Cache and Privacy

| Data | Server | Sent |
| :--- | :--- | :--- |
| Map | `overpass-api.de`, or `overpass.private.coffee` when it is busy | Bounding box of the area |
| Place names | `nominatim.openstreetmap.org`, or `--geocoder-url` | The name, at most one request per second |
| Elevation | Public Copernicus bucket on AWS | Which elevation blocks are read |

`GPX`, `GeoJSON` and recipe files are read locally and never uploaded.

Answers are cached in `~/.cache/skyline-3d` and never expire. A repeated build of the same area therefore needs no network. Use `--no-cache` for fresh data in a single run. It does not update the cache, so the next build without it uses the old data again. To refresh the cache itself, delete the folder. Everything in it is downloaded again when it is needed.

### Saved Data

`--data FILE.json` keeps everything that a build downloads: the map, the elevation and the match of a place name. The first build writes the file. Every later build reads it, needs no network and gives the same model with the same version of `skyline-3d`.

```bash
skyline-3d build --config konak.toml --data konak-data.json
```

- The file always holds every layer, so `--layers` can be switched on later. Terrain is added when `--terrain` is used for the first time.
- It belongs to one area. A build with another center, radius or rotation stops with an error and leaves the file as it is.
- To get newer map data, delete the file and build once with `--no-cache`. Without the flag, the new file is filled from the cache, which can be just as old.
- `--dry-run` reads the file but does not write it.
- `GPX` and `GeoJSON` files are not copied into it. Keep them next to the recipe.
- It contains OpenStreetMap data under ODbL, so keep the credit when you share it.

With `--input-osm`, map data comes from a file. Together with `--lat` and `--lon`, and without `--terrain`, the build is fully offline. The file must hold the Overpass JSON of the area, with the geometry of its elements.

## Scripts and Exit Codes

| Code | Meaning |
| :--- | :--- |
| `0` | Success |
| `1` | Data, network or geometry error, or a wrong combination of options |
| `2` | Invalid usage, such as an unknown flag |
| `130` | Stopped with Ctrl+C |

Reports go to standard output. Errors and progress go to the error stream.

```bash
if skyline-3d build --config konak.toml --quiet; then
  echo "ready to print"
fi
```

## Troubleshooting

| Problem | What to do |
| :--- | :--- |
| The wrong place was built | Add the city or country to `--place`, or use `--lat` and `--lon`. |
| `OpenStreetMap has no border for ...` | The place is only a point on the map. Use `--place`, or draw the outline on [geojson.io](https://geojson.io/) and use `--area`. |
| `Building ... is not on the plate` | The id is outside the area, or the building is too small to print. Raise `--width-mm` or lower `--radius`. |
| Nearly all buildings have the same height | The map has few heights there. Try `--estimate-heights` and `--vary-default-height`. |
| Many buildings are missing | See `filtered` in the report. Raise `--width-mm`, lower `--radius`, or lower `--min-wall-mm` if your nozzle allows it. |
| `The label needs ... mm` | Shorten the text or raise `--width-mm`. |
| The sea is missing | Sea needs a coastline that crosses the base. Move or enlarge the area. |
| The base is flat with `--terrain` | The relief is small. Try `--terrain-scale 2`. |
| The map server is busy | The tool retries and then asks a second server. Wait a few minutes and run it again. |
| `Data file ... belongs to another area` | Use another `--data` file for this model, or delete the old one. |
| Recent map edits do not appear | If you use a `--data` file, delete it and build once with `--no-cache`. Otherwise use `--no-cache` for one run, or delete the cache folder to refresh it for good. |

If a command ends with a Python traceback, it is a bug. Please [report it](https://github.com/AtaCanYmc/skyline-3d/issues/new/choose) with the full command.
