# skyline-3d Documentation

`skyline-3d` turns any place on the map into a 3D printable city model. It reads OpenStreetMap data and writes a watertight `STL` or `3MF` file.

![Midtown Manhattan with stepped towers](assets/manhattan-setbacks.png)

```bash
pip install skyline-3d
skyline-3d new
```

These pages describe the current `main` branch. The [changelog](../CHANGELOG.md) lists what each release contains.

## Start Here

| Page | What you find there |
| :--- | :--- |
| [Getting started](GETTING_STARTED.md) | Installation, a first model and how to check it. |
| [Examples](EXAMPLES.md) | Terrain, routes, districts, skylines, tiles and frames, each with a picture and its command. |
| [Printing guide](PRINTING.md) | Slicer settings, scale, colors and tiles. |

## Reference

| Page | What you find there |
| :--- | :--- |
| [Command line](CLI.md) | Every option, recipes, batch builds, exit codes and troubleshooting. |
| [Python library](PYTHON.md) | `build_model()` and its option groups. |
| [HTTP API](API.md) | Map page, endpoints, limits and the container. |
| [MCP server](MCP.md) | Setup for AI assistants and every tool parameter. |
| [AI skills](SKILLS.md) | Teach an assistant to choose, check and print a model. |
| [Stability](STABILITY.md) | What you can build on, and how options are deprecated. |

## Project

| Page | What you find there |
| :--- | :--- |
| [Architecture](ARCHITECTURE.md) | The stages from map data to mesh, and the rules between modules. |
| [ADR-0001](adr/0001-geometry-engine.md) | Why the geometry uses Manifold and boolean unions. |
| [ADR-0002](adr/0002-building-height-sources.md) | Which sources fill in missing building heights. |
| [Roadmap](ROADMAP.md) | Open work, and what is not planned. |
| [Contributing](../CONTRIBUTING.md) | Setup, tests and commit rules. |
