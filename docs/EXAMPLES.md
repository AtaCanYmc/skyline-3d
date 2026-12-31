# Examples

Every picture shows a model built from real map data. Copy a command, change the place, and add options from the [command line guide](CLI.md).

- [Colors and Layers](#colors-and-layers)
- [Frame, Label and Skyline](#frame-label-and-skyline)
- [Streets, Squares and Rails](#streets-squares-and-rails)
- [Building Parts, Roofs and Bridges](#building-parts-roofs-and-bridges)
- [Terrain](#terrain)
- [Your Place, Route and Landmark](#your-place-route-and-landmark)
- [A District as the Base](#a-district-as-the-base)
- [Large Models in Tiles](#large-models-in-tiles)
- [Colors Without a Multi-Color Printer](#colors-without-a-multi-color-printer)
- [Recipes and Batch Builds](#recipes-and-batch-builds)
- [Quick Check](#quick-check)
- [Previews and Print Checks](#previews-and-print-checks)

## Colors and Layers

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 250 --layers --out galata.3mf
```

| `3MF` with `--layers` | `STL` with `--layers` |
| :---: | :---: |
| ![Galata model with coloured layers](assets/galata-3mf.png) | ![Galata model in a single colour](assets/galata-stl.png) |
| Base, water, roads, parks and buildings are separate parts of one object. Each has a color and a filament number. | A single solid. Water and roads are recessed, parks are raised. |

- Without `--layers` the model contains only the base and the buildings.
- By default, a model with open edges or without a positive volume is not written.

## Frame, Label and Skyline

| `--frame --label` | `--mode horizon` |
| :---: | :---: |
| ![Konak model with the bay, a dark frame and a raised label](assets/konak-frame.png) | ![Skyline silhouette with Galata Tower in the middle](assets/galata-horizon.png) |
| The frame and the label are separate parts in a layered `3MF`. | The tallest outline of the city seen from one direction, on a foot. |

```bash
skyline-3d build --lat 38.4189 --lon 27.1286 --radius 300 --layers \
  --frame --label "Izmir 38.419N 27.129E" --out konak.3mf

skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 \
  --mode horizon --bearing 0 --z-scale 2 --layers --label "Istanbul" --out skyline.3mf
```

The label of a skyline lies on the foot in front of it. With `--layers` and `.3mf` the skyline, the foot and the label are separate parts with their own colors, and the foot uses the `frame` color.

The images also use `--vary-default-height` and are drawn with the colors of the website viewer. The file itself uses `--palette`. For a wall piece, combine `--shape circle --frame --wall-mount --base-mm 5`.

## Streets, Squares and Rails

![Berlin Mitte with Hackescher Markt, wide streets and bridges over the Spree](assets/mitte-streets.png)

The `roads` layer holds streets up to living streets, pedestrian streets and squares, and rail and tram tracks on the surface. Lawns, fountains and buildings on a square stay visible. Tunnels, footpaths and cycleways are left out. Tracks and lanes that lie too close together to print the ground between them are merged.

## Building Parts, Roofs and Bridges

| Manhattan | Île de la Cité, Paris |
| :---: | :---: |
| ![Midtown Manhattan with stepped towers](assets/manhattan-setbacks.png) | ![Notre-Dame with its roof, and the bridges over the Seine](assets/paris-bridges.png) |
| Towers with mapped `building:part` elements get their setbacks. | Mapped roofs get their shape. Bridges and piers cross the water. |

This needs no flag, but it depends on the map. Galata has no building parts, for example. Overhanging parts are filled down to the ground, so the model prints without supports. Bridges and piers need `--layers`.

## Terrain

| `--terrain` | `--terrain --terrain-style steps` |
| :---: | :---: |
| ![Galata on its hill, with streets that follow the slope](assets/galata-terrain.png) | ![Kadifekale in Izmir as a stepped model](assets/kadifekale-steps.png) |
| Streets and parks follow the slope, and water stays level. | Level steps, like a layered cardboard model. |

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 --layers \
  --terrain --out galata-terrain.3mf

skyline-3d build --lat 38.4137 --lon 27.1445 --radius 500 --layers \
  --terrain --terrain-style steps --terrain-step-mm 2 --out kadifekale.3mf
```

The ground comes from the Copernicus GLO-30 elevation model. Galata rises by `73 m`, which is `14.6 mm` on this model. Use `--terrain-scale 2` to bring out the ground of a flat city. `--terrain` also works with `--mode horizon`, where the hill becomes part of the silhouette.

When you share a terrain model, add this credit: "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved".

## Your Place, Route and Landmark

| `--route --highlight --rotate` | The same walk with `--palette night` |
| :---: | :---: |
| ![Rotated Galata model with a red walking route and Galata Tower in yellow](assets/personal-route.png) | ![Galata in dark colors with a blue route and a yellow tower](assets/personal-night.png) |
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

## A District as the Base

| `--area` | `--sublabel --north-arrow --scale-bar` |
| :---: | :---: |
| ![The Bereketzade district of Istanbul, cut out along its border, with Galata Tower](assets/area-district.png) | ![Round Konak model with two lines of text, a north arrow and a scale bar on the frame](assets/frame-marks.png) |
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

## Large Models in Tiles

![Six tiles of a Galata model, pulled apart](assets/galata-tiles.png)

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

## Colors Without a Multi-Color Printer

```bash
skyline-3d build --lat 38.4189 --lon 27.1286 --radius 250 --layers \
  --inlay-gap-mm 0.15 --out konak.stl
```

- `konak.stl` is the city with pockets. `konak-water.stl`, `konak-parks.stl` and `konak-roads.stl` hold flat pieces to print in their own color and press into the pockets.
- `--inlay-gap-mm` is the gap on every side of a piece. `0.15` is a starting point that has not been tested in print yet, so print the [test plate](PRINTING.md#find-your-gap) first.
- Strips narrower than `0.8 mm` and pieces below `10 mm²` stay part of the base.
- It needs a flat base of `2 mm` or more, and does not work with `--terrain`, `--tiles` or `--highlight`.

## Recipes and Batch Builds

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

## Quick Check

`--dry-run` checks every option before the first download, then reports the scale, the size, the tiles, the number of buildings and the share of default heights. It downloads the map data but writes no model or preview:

```bash
skyline-3d build --place "Galata Tower" --layers --tiles auto --bed 180x180x180 --out galata.3mf --dry-run
```

While a build runs in a terminal, the current step and its elapsed time appear on the error stream. `--quiet` hides them, and output that goes to a file or another program never contains them.

## Previews and Print Checks

| `--preview city.html` | `--preview city.png` |
| :---: | :---: |
| ![Browser page with a 3D model of Konak, switches for its parts, a palette menu and a slider for print layers](assets/preview-html.png) | ![Shaded picture of Galata on its hill](assets/preview-png.png) |
| One file that opens in any current browser, without a network. Turn, zoom, step through the print layers, hide parts and try the palettes. | A `1600 x 1200` picture in the colors of `--palette`. |

- The `.html` page tells how many buildings have no height in the map, and can mark them.
- `--preview city.svg` draws a top-down plan. Buildings with a tagged height are blue in it.
- `inspect` lists the volume of each part, the thinnest wall, and the flat levels that suit a filament change. Add `--bed 220x220x250` to check the size against your printer.
- `--engrave-credit` puts the map credit, the scale and the coordinates on the underside, so they stay with the object.
