# MCP Server Guide

`skyline-3d-mcp` lets an AI assistant look up places, build city models and check mesh files. It speaks the [Model Context Protocol](https://modelcontextprotocol.io/) over standard input and output, runs on your computer and needs no account or API key.

- [Installation](#installation)
- [Connecting a Client](#connecting-a-client)
- [What to Ask For](#what-to-ask-for)
- [find_place](#find_place)
- [build_model](#build_model)
- [inspect_model](#inspect_model)
- [Differences from the Command Line](#differences-from-the-command-line)
- [Security and Privacy](#security-and-privacy)
- [Troubleshooting](#troubleshooting)

## Installation

The server is an optional extra and needs Python 3.11 or newer:

```bash
python -m venv .venv
source .venv/bin/activate
pip install "skyline-3d[mcp]"
which skyline-3d-mcp
```

The last command prints the full path that the client needs. On Windows, use `where skyline-3d-mcp`.

With [uv](https://docs.astral.sh/uv/) no installation is needed. Use `uvx` as the command, with these arguments:

```text
--python 3.13 --from skyline-3d[mcp] skyline-3d-mcp
```

The first start downloads the dependencies, which can take longer than a client waits. Run the command once in a terminal before you connect it, and stop it with Ctrl+C.

## Connecting a Client

The client starts and stops the server itself. Give it the full path, because desktop applications often do not see the `PATH` of your shell.

**Claude Code**

```bash
claude mcp add skyline-3d -- /full/path/to/skyline-3d-mcp
```

Add `--scope user` before the name to use it in every project.

**Claude Desktop, Cursor and other clients with an `mcpServers` file**

```json
{
  "mcpServers": {
    "skyline-3d": {
      "command": "/full/path/to/skyline-3d-mcp"
    }
  }
}
```

| Client | File |
| :--- | :--- |
| Claude Desktop on macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Claude Desktop on Windows | `%APPDATA%\Claude\claude_desktop_config.json` |
| Cursor | `~/.cursor/mcp.json`, or `.cursor/mcp.json` in a project |

In JSON, write the backslashes of a Windows path twice.

**VS Code**, in `.vscode/mcp.json`:

```json
{
  "servers": {
    "skyline-3d": {
      "type": "stdio",
      "command": "/full/path/to/skyline-3d-mcp"
    }
  }
}
```

**Codex**, in `~/.codex/config.toml`:

```toml
[mcp_servers.skyline-3d]
command = "/full/path/to/skyline-3d-mcp"
```

Restart the client after a change. It should list the tools `find_place`, `build_model` and `inspect_model`.

## What to Ask For

Name the place, the size and the folder for the files:

- "Build a layered 3MF of the area around Galata Tower, 500 m across, with a frame and the label Galata. Save it in `~/models` with an HTML preview."
- "Make a round wall piece of Konak in Izmir with hills, a scale bar and a north arrow."
- "Use the border of Bereketzade in Istanbul as the base."
- "Split a 400 mm wide model of central Athens into tiles for my 220x220x250 printer."
- "Is `~/models/galata.3mf` watertight, and does it fit a 180x180x180 printer?"

A typical run has three calls. `find_place` returns the coordinates and the id of the place. `build_model` writes the files. `inspect_model` reports the thinnest wall and the levels for a filament change.

## find_place

Looks up a place name with the public Nominatim server.

| Parameter | Type | Description |
| :--- | :--- | :--- |
| `name` | string, required | Place name. A city or country makes the match more certain. |

```json
{
  "name": "Galata Kulesi, Büyük Hendek Caddesi, ..., İstanbul, ..., Türkiye",
  "lat": 41.0256406,
  "lon": 28.9742134,
  "osm_id": "way/23236783"
}
```

Only the best match is returned, so the assistant should compare the name with what you meant. If the match is a building, `osm_id` works in `highlight`.

## build_model

Builds a model and writes it to `out`. The center is required: either `lat` with `lon`, `area` or `area_name`.

### Parameters

**Files**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `out` | string | Required | Output path, `.stl` or `.3mf`. The file must not exist yet. |
| `preview` | string | `null` | Second output: `.html` 3D page, `.png` picture or `.svg` plan. Must not exist yet. |

**Place and area**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `lat` | number | `null` | Center latitude in WGS84 degrees. |
| `lon` | number | `null` | Center longitude in WGS84 degrees. |
| `radius_m` | number | `null` | Half the side length of the square area in meters. `null` means `500`. |
| `area` | string | `null` | Path of a `GeoJSON` file whose polygon becomes the outline of the base. |
| `area_name` | string | `null` | Name of a district or an island whose border becomes the outline of the base. |
| `rotate_deg` | number | `0.0` | Turns the city clockwise on the base. |

**Size and heights**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `width_mm` | number | `160.0` | Side length of the base in millimeters, without the frame. |
| `base_mm` | number | `2.5` | Base thickness in millimeters. |
| `z_scale` | number | `1.0` | Vertical scale of the whole model. |
| `estimate_heights` | boolean | `false` | Gives buildings without a height the median of the known heights in the area. Needs 20 of them. |
| `vary_default_height` | boolean | `false` | Varies the height of buildings without a height tag. |
| `min_tower_mm` | number | `0.0` | Widens tagged towers that are narrower than this. |

**Layers, colors and personal parts**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `layers` | boolean | `false` | Adds sea, water, parks, and roads with squares and rails. |
| `palette` | string | `null` | `classic`, `night`, `terracotta`, or pairs such as `night,water=#0F5C78`. `null` means `classic`. |
| `route` | string | `null` | Path of a `GPX` file whose tracks are raised on the ground. |
| `highlight` | list of strings | `null` | OSM ids of buildings that become their own part, such as `["way/123"]`. |

**Terrain**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `terrain` | boolean | `false` | Shapes the ground from elevation data. |
| `terrain_scale` | number | `1.0` | Extra vertical scale for the ground only. |
| `terrain_style` | string | `smooth` | `smooth` or `steps`. |

**Base, frame and text**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `shape` | string | `square` | `square`, `circle` or `octagon`. |
| `frame_mm` | number | `0.0` | Width of the frame, from `2` to `30`. `0` is off. |
| `label` | string | `null` | Raised text on the frame, or on the foot of a skyline. |
| `sublabel` | string | `null` | Second line below `label`. Needs `frame_mm` of 9 or more. |
| `north_arrow` | boolean | `false` | North arrow on the frame. |
| `scale_bar` | boolean | `false` | Scale bar on the frame. |
| `wall_mount` | boolean | `false` | Keyhole in the back. Needs `base_mm` of 5 or more. |
| `engrave_credit` | boolean | `false` | Map credit, scale and coordinates on the underside. |

**Skyline**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `mode` | string | `blocks` | `blocks` for a city plate, `horizon` for a skyline silhouette. |
| `bearing_deg` | number | `0.0` | Viewing direction of `horizon`, clockwise from north. |

**Tiles**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `tiles` | string | `null` | `COLUMNSxROWS` such as `2x3`, or `auto` with `bed`. |
| `bed` | string | `null` | Printer size for `auto`, such as `220x220x250`. |
| `tile_holes` | string | `null` | Holes for pins or magnets, such as `1.9x6`. |

**Inlays**

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `inlay_gap_mm` | number | `0.0` | Gap around loose pieces for water, parks, roads and the route, such as `0.15`. `0` is off. |

The options follow the same rules as on the command line. See [which options work together](CLI.md#which-options-work-together).

### Example

```json
{
  "out": "/Users/me/models/galata.3mf",
  "preview": "/Users/me/models/galata.html",
  "lat": 41.0256,
  "lon": 28.9742,
  "radius_m": 250,
  "layers": true,
  "frame_mm": 5,
  "label": "Galata"
}
```

```json
{
  "path": "/Users/me/models/galata.3mf",
  "is_watertight": true,
  "volume_mm3": 115279.5,
  "bounds_min_mm": [0.0, 0.0, 0.0],
  "bounds_max_mm": [170.0, 170.0, 22.53],
  "extents_mm": [170.0, 170.0, 22.53],
  "triangle_count": 37054,
  "vertex_count": 19143,
  "area_place": null,
  "tile_paths": [],
  "inlay_paths": [],
  "building_count": 604,
  "filtered_count": 28,
  "default_height_percent": 98.7,
  "default_height_m": 9.0,
  "height_sources": {"height": 2, "building:levels": 6, "estimate": 0, "default": 596},
  "map_data_timestamp": "2026-12-29T22:34:30Z",
  "terrain_relief_mm": 0.0,
  "terrain_credit": null
}
```

Numbers are rounded in this example.

### Result

| Field | Meaning |
| :--- | :--- |
| `path` | Written file. With tiles, the files are in `tile_paths`. |
| `is_watertight` | Always `true`. A model that fails validation is not written and returns an error. |
| `volume_mm3`, `extents_mm` | Volume and size of the whole model, including the frame. |
| `bounds_min_mm`, `bounds_max_mm` | Corners of the bounding box. |
| `triangle_count`, `vertex_count` | Size of the mesh. |
| `area_place` | Place that matched `area_name`, with the fields of `find_place`. Check it. |
| `tile_paths` | One path per tile, or an empty list. |
| `inlay_paths` | One path per file of loose pieces, or an empty list. |
| `building_count` | Buildings on the model. |
| `filtered_count` | Buildings that were too small or thin to print. |
| `default_height_percent` | Share of buildings without a height in the map. These heights are not real. |
| `default_height_m` | Height that these buildings got, before `vary_default_height`. |
| `height_sources` | Buildings per source of the height: the `height` tag, `building:levels`, the median of `estimate_heights`, or the default. A building with parts counts for its least certain one. |
| `map_data_timestamp` | Time of the OpenStreetMap data. |
| `terrain_relief_mm` | Height of the terrain on the model. `0` means that the base stayed flat. |
| `terrain_credit` | Credit that must be kept when a terrain model is shared. |

## inspect_model

Checks an existing `STL` or `3MF` file and changes nothing.

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `path` | string | Required | File to check. |
| `bed` | string | `null` | Printer size such as `220x220x250`. Fills `fits_bed`. |

The result has the mesh fields from `path` to `vertex_count` above, and the print checks under `print`:

```json
{
  "part_volumes_mm3": { "base": 62861.5, "buildings": 37065.6, "frame": 14172.7 },
  "flat_levels": [{ "z_mm": 2.5, "area_mm2": 25599.9 }],
  "thinnest_wall_mm": 0.72,
  "thinnest_wall_at_mm": [84.3, 5.7, 3.5],
  "fits_bed": true
}
```

This example is shortened. A file that is not watertight is reported with `is_watertight: false` instead of an error.

## Differences from the Command Line

- **No overwriting:** `build_model` refuses a path that exists, including previews and tiles, because the path is chosen by an AI model. The command line replaces files.
- **Paths:** use absolute paths, or paths that start with `~`. Relative paths start at the folder in which the client started the server.
- **Fewer options:** these are only available on the [command line](CLI.md): `--min-wall-mm`, `--default-height-m`, `--route-mm`, `--terrain-step-mm`, `--depth-mm`, `--geocoder-url`, `--data`, `--input-osm`, `--cache-dir`, `--no-cache`, `--allow-non-manifold`, `--dry-run` and recipes.
- **Flag names in errors:** some messages name the flag of the command line. `--frame` means `frame_mm`, for example.
- **Shared cache:** both use `~/.cache/skyline-3d`, so an area that was built once needs no second download. Entries never expire. To get newer map data, delete the folder and build again. Building on the command line with `--no-cache` does not help, because it leaves the old entries in place.

## Security and Privacy

- The server runs with your user rights. It can write new `STL`, `3MF`, `HTML`, `PNG` and `SVG` files, and create folders, wherever you can. It cannot replace or delete your files.
- `inspect_model`, `area` and `route` read the files whose paths they get. Results of `inspect_model` go to the assistant, and so to its provider.
- The bounding box of the area goes to the Overpass servers, place names go to Nominatim, and terrain comes from the Copernicus bucket on AWS. Details are in the [CLI guide](CLI.md#network-cache-and-privacy).
- `GPX` and `GeoJSON` files are not uploaded by the server.
- Keep the confirmation of tool calls turned on in your client, and look at the output path before you allow a call.

## Troubleshooting

| Problem | What to do |
| :--- | :--- |
| The client does not list the tools | Check that the path is absolute and that the command starts in a terminal. It prints nothing and waits for input, which is correct. Then restart the client. |
| `MCP support is not installed` | Install the extra in the same environment: `pip install "skyline-3d[mcp]"`. |
| `Output already exists` | Ask for another file name, or move the old file. |
| The call times out | Large areas and terrain can take minutes, and the server sends no progress. Start with a radius of `250` to `500`, or raise the time limit of the client. Downloads that finished are cached, so a second try is faster. |
| The wrong place was built | Ask for the coordinates from `find_place` first, and add the city to the name. |
| `OpenStreetMap has no border for ...` | Use the coordinates with `radius_m` instead of `area_name`. |

To try the server without an assistant, open it in the [MCP Inspector](https://github.com/modelcontextprotocol/inspector):

```bash
npx @modelcontextprotocol/inspector /full/path/to/skyline-3d-mcp
```
