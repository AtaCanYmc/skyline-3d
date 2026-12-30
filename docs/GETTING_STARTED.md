# Getting Started

- [Install](#install)
- [Build Your First Model](#build-your-first-model)
- [Check the File](#check-the-file)
- [Choose the Area on a Map](#choose-the-area-on-a-map)
- [Try It Without a Network](#try-it-without-a-network)
- [Next Steps](#next-steps)

## Install

Python `3.11+` and `2 GB` of free memory are enough for most models. See the [system requirements](CLI.md#system-requirements).

```bash
python -m venv .venv
source .venv/bin/activate
pip install skyline-3d
```

On Windows, activate the environment with `.venv\Scripts\activate`.

## Build Your First Model

Answer a few questions. Enter accepts the suggested value:

```bash
skyline-3d new
```

It looks up the place, writes a [recipe](CLI.md#recipes) into the current folder, and builds the model with a 3D preview if you like.

Or write the command yourself:

```bash
skyline-3d build --place "Galata Tower" --radius 250 --layers \
  --preview galata.html --out galata.3mf
```

Open `galata.html` in a browser to turn the model and step through its print layers. The [form on the website](https://atacanymc.com.tr/skyline-3d/en/#builder) puts a command together for you.

## Check the File

`build` only writes a model that is watertight and has a positive volume. `inspect` repeats the check and compares the size with your printer:

```bash
skyline-3d inspect galata.3mf --bed 220x220x250
```

The [printing guide](PRINTING.md) has starting settings for the slicer.

## Choose the Area on a Map

![Page with a map of Galata, a square that marks the area, and a form for the size and the layers](assets/map-page.jpg)

The optional server has a page to pick the area, build the model and download it. It runs on your own computer:

```bash
pip install "skyline-3d[api]"
skyline-3d-api
```

Open `http://localhost:8000`. The [HTTP API guide](API.md#map-page) describes the page.

## Try It Without a Network

The repository contains sample map data:

```bash
git clone https://github.com/AtaCanYmc/skyline-3d.git
cd skyline-3d
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Then build and check the sample:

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

## Next Steps

- [Examples](EXAMPLES.md): terrain, routes, districts, skylines, tiles and frames, each with its command.
- [Command line guide](CLI.md): every option, recipes, batch builds and troubleshooting.
- [MCP server](MCP.md): build models from an AI assistant.
