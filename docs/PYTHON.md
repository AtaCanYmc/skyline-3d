# Python Library

The functions behind the command line are available in `skyline_3d.core`. The package ships type annotations, so editors and type checkers know every option.

- [Build a Model](#build-a-model)
- [Option Groups](#option-groups)
- [Network and Errors](#network-and-errors)

## Build a Model

This example uses the sample data of the [repository](https://github.com/AtaCanYmc/skyline-3d), so it needs no network. Leave out `input_osm` to download the map of any place:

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

The keywords have the names and defaults of the options in the [command line guide](CLI.md#build-options), with units spelled out, such as `radius_m` and `frame_mm`.

## Option Groups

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

## Stability

Names in `skyline_3d.core.__all__` follow the [deprecation policy](STABILITY.md). Import from `skyline_3d.core`, because the modules below it can change in any release.

## Network and Errors

Without `input_osm` the data comes from the Overpass API. When the main server is busy, the same query goes to a second public server, `overpass.private.coffee`. With `terrain=True`, elevation blocks come from the public Copernicus bucket on AWS. `skyline-3d new`, `--place`, `--area-name`, `find_place()` and `find_area()` send the place name to the public [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) server, at most once per second, and cache the answer. `GPX` files are read locally and never uploaded. Expected failures are listed in `skyline_3d.core.EXPECTED_ERRORS`.
