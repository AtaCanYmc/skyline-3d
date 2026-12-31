# skyline-3d

![skyline-3d: 3D printable city models from OpenStreetMap, with a model of Midtown Manhattan](site/assets/social.png)

[![CI](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/skyline-3d?color=0f4a58)](https://pypi.org/project/skyline-3d/)
[![License: MIT](https://img.shields.io/badge/license-MIT-0f4a58.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f4a58.svg)](pyproject.toml)
[![Documentation](https://img.shields.io/badge/docs-website-0f4a58.svg)](https://atacanymc.com.tr/skyline-3d/docs/)

**English** | [Türkçe](README.tr.md) | [Website](https://atacanymc.com.tr/skyline-3d/en/) | [Documentation](https://atacanymc.com.tr/skyline-3d/docs/)

`skyline-3d` makes 3D printable city models from OpenStreetMap. Give it a place name or a coordinate, and this Python CLI and library builds a watertight `STL` or `3MF` file of the buildings, with streets, water, parks and terrain if you like.

This command produces the model in the banner:

```bash
skyline-3d build --lat 40.7527 --lon -73.9772 --radius 350 --rotate 29 --layers --out manhattan.3mf
```

## Quick Start

Python `3.11+` and `2 GB` of free memory are enough for most models.

```bash
pip install skyline-3d
skyline-3d new
```

`new` asks for the place, the size and your printer, then builds the model with a 3D preview. Enter accepts the suggested value. You can also write the command yourself, or put it together with the [form on the website](https://atacanymc.com.tr/skyline-3d/en/#builder):

```bash
skyline-3d build --place "Galata Tower" --radius 250 --layers \
  --preview galata.html --out galata.3mf
```

By default, no model is written unless it is watertight and has a positive volume. [Getting started](docs/GETTING_STARTED.md) explains each step and has a sample that needs no network.

## Examples

Every picture shows a model built from real map data. The titles lead to the commands.

| [Colors and layers](docs/EXAMPLES.md#colors-and-layers) | [Towers](docs/EXAMPLES.md#building-parts-roofs-and-bridges) | [Roofs and bridges](docs/EXAMPLES.md#building-parts-roofs-and-bridges) |
| :---: | :---: | :---: |
| ![Galata model with colored layers](docs/assets/galata-3mf.png) | ![Midtown Manhattan with stepped towers](docs/assets/manhattan-setbacks.png) | ![Notre-Dame with its roof, and the bridges over the Seine](docs/assets/paris-bridges.png) |
| Streets, water and parks are parts with their own filament. | Mapped building parts keep their setbacks. | Mapped roofs get their shape. |

| [Terrain](docs/EXAMPLES.md#terrain) | [Route and landmark](docs/EXAMPLES.md#your-place-route-and-landmark) | [District or island](docs/EXAMPLES.md#a-district-as-the-base) |
| :---: | :---: | :---: |
| ![Galata on its hill, with streets that follow the slope](docs/assets/galata-terrain.png) | ![Rotated Galata model with a red walking route and Galata Tower in yellow](docs/assets/personal-route.png) | ![The Bereketzade district of Istanbul, cut out along its border](docs/assets/area-district.png) |
| `--terrain` raises the ground from elevation data. | `--route` reads a `GPX` file, `--highlight` marks a building. | `--area-name` uses the border as the base. |

| [Skyline](docs/EXAMPLES.md#frame-label-and-skyline) | [Tiles](docs/EXAMPLES.md#large-models-in-tiles) | [Frame and text](docs/EXAMPLES.md#a-district-as-the-base) |
| :---: | :---: | :---: |
| ![Skyline silhouette with Galata Tower in the middle](docs/assets/galata-horizon.png) | ![Six tiles of a Galata model, pulled apart](docs/assets/galata-tiles.png) | ![Round Konak model with two lines of text, a north arrow and a scale bar on the frame](docs/assets/frame-marks.png) |
| `--mode horizon` builds the silhouette. | `--tiles auto` fits a large model to your printer. | `--frame` has room for text, north and a scale. |

## Ways to Use It

| Interface | Install | Start |
| :--- | :--- | :--- |
| [Command line](docs/CLI.md) | `pip install skyline-3d` | `skyline-3d new` |
| [Map page and HTTP API](docs/API.md) | `pip install "skyline-3d[api]"` | `skyline-3d-api`, then open `http://localhost:8000` |
| [MCP server](docs/MCP.md) for AI assistants | `pip install "skyline-3d[mcp]"` | `skyline-3d-mcp`, started by your client |
| [Python library](docs/PYTHON.md) | `pip install skyline-3d` | `from skyline_3d.core import build_model` |

All of them run on your own computer and build the same models. There is no account.

![Page with a map of Galata, a square that marks the area, and a form for the size and the layers](docs/assets/map-page.jpg)

On the map page you drag the map until the square holds your area, build the model, turn it and download it.

## How It Works

![Pipeline: OpenStreetMap, osm.py, normalize.py, mesh_blocks.py or mesh_horizon.py, export.py, then STL or 3MF](docs/assets/diagrams/pipeline.svg)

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
- **Prints:** The files have been sliced with Anycubic Slicer Next only, and [two cities](docs/PRINTING.md#printed-examples) have been printed so far. Start with a small model.

## Documentation

The [documentation website](https://atacanymc.com.tr/skyline-3d/docs/) has a search and shows the files in [`docs/`](docs).

- [Getting started](docs/GETTING_STARTED.md) and [examples](docs/EXAMPLES.md)
- [Printing guide](docs/PRINTING.md)
- Reference: [command line](docs/CLI.md), [Python library](docs/PYTHON.md), [HTTP API](docs/API.md), [MCP server](docs/MCP.md), [AI skills](docs/SKILLS.md)
- Project: [architecture](docs/ARCHITECTURE.md), [roadmap](docs/ROADMAP.md), [changelog](CHANGELOG.md), [security policy](SECURITY.md)

## Community

- [Q&A](https://github.com/AtaCanYmc/skyline-3d/discussions/categories/q-a) for questions, and [Show and tell](https://github.com/AtaCanYmc/skyline-3d/discussions/categories/show-and-tell) for your models and prints.
- [Wiki](https://github.com/AtaCanYmc/skyline-3d/wiki) with city recipes, slicer results and tips for better map data.
- [Issues](https://github.com/AtaCanYmc/skyline-3d/issues/new/choose) for bugs and feature requests. Those with [`help wanted`](https://github.com/AtaCanYmc/skyline-3d/labels/help%20wanted) are a good place to start.

## Development

| Command | What it does |
| :--- | :--- |
| `make setup` | Creates `.venv` and installs development dependencies. |
| `make ci` | Runs lint, format check, type check, and tests with at least `85%` coverage. |
| `make demo-layers` | Builds and checks a layered `3MF` from the sample data. |
| `make dist-check` | Builds the package and tests the installed wheel. |
| `make site` | Builds the website with the documentation and serves it. |
| `make help` | Lists every target. |

```text
.
├── bruno/                requests for the HTTP API
├── docs/                 guides, published with mkdocs.yml and docs-theme/
├── plugins/              skills for AI assistants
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

## License and Data Credit

The code is licensed under the [MIT License](LICENSE).

Map data is [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), licensed under [ODbL](https://opendatacommons.org/licenses/odbl/). Include this credit when you share a model or an image of it. The sample models and images in this repository come from the same data.

Models and images with `--terrain` need this credit as well: "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved".

The Archivo typeface on the website is distributed under the [SIL Open Font License](site/assets/fonts/LICENSE).
