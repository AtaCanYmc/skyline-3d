# HTTP API Guide

`skyline-3d-api` offers the model builder over HTTP, for scripts, web applications and tools in other languages. It runs on your own computer or server and has no accounts.

- [Start the Server](#start-the-server)
- [Map Page](#map-page)
- [Run It in a Container](#run-it-in-a-container)
- [Build a Model](#build-a-model)
- [Endpoints](#endpoints)
- [Options](#options)
- [Job](#job)
- [Check a File](#check-a-file)
- [Errors](#errors)
- [Limits](#limits)
- [Security and Privacy](#security-and-privacy)
- [Bruno Collection](#bruno-collection)

## Start the Server

The server is an optional extra and needs Python 3.11 or newer:

```bash
pip install "skyline-3d[api]"
skyline-3d-api
```

| Option | Description | Default |
| :--- | :--- | :--- |
| `--host` | Address to listen on. | `127.0.0.1` |
| `--port` | Port to listen on. | `8000` |
| `--allowed-host` | Host name that clients use in the URL. Repeatable. | `localhost`, `127.0.0.1` |
| `--max-radius` | Refuses areas with a larger radius, in meters. | `5000` |
| `--max-minutes` | Stops a build that takes longer. | `30` |
| `--max-memory` | Stops a build that needs more memory, in MB, at least 1024. Works on Linux only. | `4096` on Linux, else off |
| `--openapi` | Prints the OpenAPI description as JSON and exits. | Off |

Interactive documentation is at `http://localhost:8000/docs`. The page loads its scripts from a public CDN. The description at `/openapi.json` needs no network.

## Map Page

Open `http://localhost:8000` in a browser to build a model without a command:

1. Search for a place or enter coordinates, then drag the map until the square holds your area. The square is the base of the model.
2. Set the size of the area and the model, and choose layers, terrain, a label or the size of your printer.
3. Press **Build model**. The finished model opens in the page, where you can turn it and download the files.

The arrow keys move the map, and `+` and `-` change the zoom. The page offers the most common options. The [endpoints](#endpoints) offer all of them.

## Run It in a Container

Each release from `0.1.6` on has an [image on GitHub Packages](https://github.com/AtaCanYmc/skyline-3d/pkgs/container/skyline-3d) for Intel, AMD and ARM processors. With Docker, one command starts the server:

```bash
docker run --rm --publish 127.0.0.1:8000:8000 ghcr.io/atacanymc/skyline-3d
```

Options of the server follow the name of the image:

```bash
docker run --rm --publish 127.0.0.1:8000:8000 \
  --volume skyline-3d-cache:/home/app/.cache ghcr.io/atacanymc/skyline-3d --max-radius 1000
```

- `127.0.0.1` in `--publish` keeps the server on your own computer. Without it, other computers can reach the port.
- The volume keeps downloaded map data when the container is replaced.
- The server runs as a user without rights on the system. It writes only to `/tmp` and its cache.
- The computer needs about the memory of the [command line](CLI.md#system-requirements).
- Give the container more memory than `--max-memory`, or the system ends the whole server instead of one build.
- Without a tag, Docker takes `latest` and keeps the copy it has. `docker pull ghcr.io/atacanymc/skyline-3d` gets the newest one. To stay on one version, add it as a tag, such as `ghcr.io/atacanymc/skyline-3d:0.1.6`.
- In a clone of the repository, `make docker` builds the image `skyline-3d-api` from the source.

## Build a Model

A build takes seconds to minutes, so it runs as a job. Create it, ask for its state until `status` is `done` or `failed`, then download the files:

```bash
curl -s http://localhost:8000/models -H 'Content-Type: application/json' \
  -d '{"lat": 41.0256, "lon": 28.9742, "radius_m": 250, "layers": true}'
curl -s http://localhost:8000/models/ID
curl -o galata.3mf http://localhost:8000/models/ID/files/city.3mf
```

Replace `ID` with the `id` of the first answer.

## Endpoints

| Request | Answer | Description |
| :--- | :--- | :--- |
| `GET /` | `200` | The [map page](#map-page). |
| `GET /health` | `200` | State and version of the server, and the largest radius it accepts. |
| `GET /places?name=NAME` | `200` | Best match for a place name, with coordinates and OSM id. |
| `POST /models` | `202` | Checks the options and queues a build. The `Location` header holds the address of the job. |
| `GET /models/{id}` | `200` | State of a job, and its files and metrics once it is done. |
| `GET /models/{id}/files/{name}` | `200` | Download of a file. With `?view=true`, the browser shows it instead. |
| `POST /inspect?format=stl` | `200` | Checks an `STL` or `3MF` file. See [Check a File](#check-a-file). |
| `DELETE /models/{id}` | `204` | Deletes a job with its files, and stops it if it runs. |

## Options

The body of `POST /models` is a JSON object. Set the place with `lat` and `lon`, with `area` or with `area_name`. Names and defaults are those of `build_model()` in Python. The [command line guide](CLI.md#which-options-work-together) explains which options work together.

### Place

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `lat` | number | `null` | Latitude of the center, WGS84. |
| `lon` | number | `null` | Longitude of the center, WGS84. |
| `radius_m` | number | `null` | Half the side length of the area in meters, 500 if not set. |
| `area` | object | `null` | GeoJSON polygon in WGS84 that becomes the outline of the base. |
| `area_name` | string | `null` | Name of a district or island. Its border becomes the outline. |

### Files

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `format` | `stl`, `3mf` | `3mf` | File type of the model. |
| `preview` | `html`, `png`, `svg` | `null` | Also write an offline 3D page, a picture or a plan. |
| `tiles` | string | `null` | Columns x rows such as "3x2", or "auto". |
| `bed` | string | `null` | Printer size for "auto", such as "220x220x250". |
| `tile_holes` | string | `null` | Holes between tiles, such as "6.2x2.2". |
| `inlay_gap_mm` | number | `0.0` | Gap around loose layers to press into the base, such as 0.15. `0` is off. |

### Buildings

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `z_scale` | number | `1.0` | Vertical scale of the buildings. |
| `min_wall_mm` | number | `0.8` | Thinner building sections are left out. |
| `default_height_m` | number | `9.0` | Height of buildings without a height tag. |
| `estimate_heights` | boolean | `false` | Use the median of the known heights in the area as the default. Needs 20 of them. |
| `vary_default_height` | boolean | `false` | Vary the default height by up to 20%. |
| `min_tower_mm` | number | `0.0` | Widen thin towers to this width. |
| `highlight` | list of strings | `[]` | OSM ids such as "way/123" to set apart. |

### Base and frame

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `width_mm` | number | `160.0` | Width of the base without the frame. |
| `base_mm` | number | `2.5` | Thickness of the base. |
| `shape` | `square`, `circle`, `octagon` | `square` | Outline. |
| `frame_mm` | number | `0.0` | Width of the frame. |
| `label` | string | `null` | Raised text on the frame. |
| `sublabel` | string | `null` | Second line of text, needs a 9 mm frame. |
| `north_arrow` | boolean | `false` | North arrow on the frame. |
| `scale_bar` | boolean | `false` | Scale bar on the frame. |
| `wall_mount` | boolean | `false` | Keyhole on the back, needs a 5 mm base. |
| `engrave_credit` | boolean | `false` | Engrave the map credit into the underside. |
| `rotate_deg` | number | `0.0` | Turn the city clockwise on the base. |

### Layers and ground

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `layers` | boolean | `false` | Add sea, water, parks, and roads with rails. |
| `palette` | string | `null` | Colors of a layered 3MF: classic, night, terracotta or water=#0F5C78. |
| `route` | string | `null` | Content of a GPX file, raised on the ground. |
| `route_mm` | number | `1.2` | Width of the route. |
| `terrain` | boolean | `false` | Shape the ground from elevation data. |
| `terrain_scale` | number | `1.0` | Vertical scale of the ground. |
| `terrain_style` | `smooth`, `steps` | `smooth` | Slopes or steps. |
| `terrain_step_mm` | number | `1.0` | Height of one step. |

### Skyline

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `mode` | `blocks`, `horizon` | `blocks` | City plate or skyline. |
| `bearing_deg` | number | `0.0` | Viewing direction of the skyline. |
| `depth_mm` | number | `6.0` | Thickness of the skyline. |

### Data

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `use_cache` | boolean | `true` | False requests fresh map data. |
| `dry_run` | boolean | `false` | Load the data and report scale, size and buildings without a model. |

`area` and `route` hold the content of a file. The API never takes a path on the server.

## Job

| Field | Meaning |
| :--- | :--- |
| `id` | Identifies the job. |
| `status` | `queued`, `running`, `done` or `failed`. |
| `step` | What a running build is doing, such as `Loading map data`. |
| `error` | Why a build failed. |
| `area_place` | Place that matched `area_name`. Check it. |
| `files` | `name`, `size_bytes` and `url` of each file. Tiles are named like `city-r1c2.3mf`. |
| `result` | Metrics of the finished model. |

`result` has the mesh and building fields of the [MCP server](MCP.md#result) without its paths. It adds these:

| Field | Meaning |
| :--- | :--- |
| `scale` | The model is this many times smaller than the city. |
| `size_mm` | Width and depth of the whole model with its frame. |
| `tile_grid` | Columns and rows, or `null` for one piece. |
| `tiles` | Metrics of each tile and the name of its file. |
| `inlays` | Metrics of each file of loose pieces and its name, such as `city-water.3mf`. |
| `map_credit` | Credit that must be kept when a model is shared. |

With `dry_run`, the job ends without files, and `result` has no mesh fields.

## Check a File

Send the content of the file as the body. `format` is `stl` or `3mf`. `bed` is optional and fills `fits_bed`:

```bash
curl -s 'http://localhost:8000/inspect?format=3mf&bed=220x220x250' \
  -H 'Content-Type: application/octet-stream' --data-binary @galata.3mf
```

The answer has the fields of [`inspect_model`](MCP.md#inspect_model) without the path. The file is deleted right after the check. A file that is not watertight is reported with `is_watertight: false` instead of an error.

## Errors

| Status | Reason |
| :--- | :--- |
| `400` | The host name in the URL is not allowed. See `--allowed-host`. |
| `404` | Unknown job or file, or no match for a place name. |
| `413` | The options are larger than 10 MB, or the file to check is larger than 100 MB. |
| `415` | The file to check was not sent as `application/octet-stream`. |
| `422` | A file that cannot be read, wrong options, or an area above `--max-radius`. No map data was downloaded. |
| `502` | The place server did not answer. |
| `503` | Too many builds are waiting, or three files are being checked. |

`detail` holds the reason. It is a text, or a list with one entry per field when a field has the wrong name or type. Some texts name the flag of the command line: `--frame` means `frame_mm`, for example.

Problems that appear later, such as a busy map server or a build above the limits, end the job with `failed` and a text in `error`.

## Limits

- One build runs at a time, because a large one can need gigabytes of memory. Up to 10 more wait.
- Each build runs in its own process. One that crashes or exceeds `--max-minutes` or `--max-memory` fails alone, and the server goes on. Galata with `radius_m` 1500, layers and terrain needed about 2 GB.
- The memory limit works on Linux only, which includes containers on every system.
- The options of a request can have 10 MB, with the content of `GPX` and `GeoJSON` files.
- Three files can be uploaded at once, and further ones are refused until one is done. One file is checked at a time, in its own process with the same limits. It can have 100 MB, and a `3MF` can unpack to 1 GB.
- The files of the latest 20 finished jobs are kept. All files are deleted when the server stops.
- The radius of an area is at most 5000 m. Change it with `--max-radius`. For `area` and `area_name`, it is half the longer side.
- A build ends at once when it is deleted or the server stops.

## Security and Privacy

- **No login:** everyone who reaches the server can use it. It listens on your own computer by default. Put a proxy with a login in front of it before you open it to a network.
- **Host names:** requests with another host name are refused, so a website cannot reach the local server through a name of its own. Name yours with `--allowed-host`.
- **Browsers:** the server sends no CORS headers, so pages from other origins cannot call it.
- **Map page:** the browser loads map images from `tile.openstreetmap.org`, which therefore sees the area you look at. Nothing is loaded until you open the page. Map images are for looking around by hand, under the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
- **Network:** place names go to the public Nominatim server, and the coordinates of the area to Overpass and Copernicus. `GPX` content stays on the server. See [the command line guide](CLI.md#network-cache-and-privacy).

## Bruno Collection

The folder [`bruno/`](../bruno) is a collection for [Bruno](https://www.usebruno.com/). Open it in the application, choose the environment `local` and start the server. The requests build, check, download and delete a small model of Konak, plan a second one, check a file, and show the common errors.

`make api-test` runs the collection on the command line against a server with sample data. It needs no map server, but `bru` from `npm install -g @usebruno/cli`. `make docker-test` does the same against the container.
