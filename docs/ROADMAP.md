# Roadmap

`skyline-3d` should turn any place in the world into a model that is accurate enough to recognize and clean enough to put on a shelf, without manual repair in between.

Milestones have names instead of version numbers, because Release Please sets the version from the commits. Shipped work is listed in the [changelog](../CHANGELOG.md). Order shows priority, not a date.

| Milestone | Result for the user | Status |
| :--- | :--- | :--- |
| [1. Complete City](#1-complete-city) | Full corners, real building shapes and dependable downloads. | In progress |
| [2. Real Ground](#2-real-ground) | Hills, slopes and shores under the buildings. | Done |
| [3. Ready to Print](#3-ready-to-print) | Colors, previews and print checks without extra tools. | In progress |
| [4. Personal Pieces](#4-personal-pieces) | A model of your place, your route, your landmark. | Done |
| [5. Series and Large Formats](#5-series-and-large-formats) | Repeatable recipes and wall-sized cities. | In progress |
| [6. Easy to Use](#6-easy-to-use) | A first model without reading the flag list, and a library that is easy to build on. | In progress |

## What the Data Supports

These figures decide the order. They were measured on 2026-12-30.

OpenStreetMap elements within `400 m` of each center, counted with the Overpass API:

| Area | Buildings | `height` | `building:levels` | `building:part` | Parts with a roof shape other than flat |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Galata, Istanbul | 1291 | 2 | 32 | 0 | 0 |
| Konak, Izmir | 507 | 73 | 13 | 15 | 6 |
| Kızılay, Ankara | 454 | 231 | 261 | 0 | 0 |
| Mitte, Berlin | 225 | 3 | 135 | 129 | 14 |
| Île de la Cité, Paris | 692 | 12 | 562 | 308 | 239 |
| Midtown, Manhattan | 386 | 312 | 60 | 487 | 41 |

Ground relief, sampled on a 7 x 7 grid with the Open-Meteo elevation API and scaled to a `160 mm` base:

| Area | Radius | Relief | On the model |
| :--- | ---: | ---: | ---: |
| Galata, Istanbul | `400 m` | `83 m` | `16.6 mm` |
| Kadifekale, Izmir | `500 m` | `167 m` | `26.7 mm` |
| Ankara Castle | `500 m` | `126 m` | `20.2 mm` |
| Mitte, Berlin | `500 m` | `22 m` | `3.5 mm` |

Mapped features that `--layers` leaves out today, inside the square base at `--radius 400`:

| Area | Pedestrian and living streets | Pedestrian areas, share of the base | Rail and tram on the surface |
| :--- | ---: | ---: | ---: |
| Galata, Istanbul | `5.6 km` | 0.3% | `1.6 km` |
| Konak, Izmir | `4.3 km` | 0.6% | `1.9 km` |
| Kızılay, Ankara | `2.8 km` | 0% | none |
| Mitte, Berlin | `4.6 km` | 5.3% | `7.0 km` |
| Île de la Cité, Paris | `3.5 km` | 3.5% | none |
| Midtown, Manhattan | `0.6 km` | 3.3% | none |

Four conclusions follow:

- **Corners came first.** With a circular search area, buildings covered 37% of the Galata base at `--radius 400`, but only 1% to 10% of its corners. The square query raised the corners to between 11% and 45%.
- **Terrain changes the model more than any other feature in hilly cities.** The Galata relief is larger than most of its buildings are tall.
- **Building parts and roofs pay off where they are mapped.** They matter in Paris, Berlin and Manhattan, and do nothing for Galata.
- **Pedestrian streets are the largest gap in the street layer.** They are missing in all six areas. Gardens, pitches, cemeteries and woods that are not drawn yet cover at most 2.2% of a base, so they can wait.

## 1. Complete City

Fixes what is wrong or missing in the models of today.

- [x] **Full corners.** Query the square that the base covers instead of a circle.
- [x] **Building parts.** Read `building:part`, so towers get setbacks and podiums. Overhanging parts are filled down to the ground to stay printable.
- [x] **Roof shapes.** Build `gabled`, `hipped`, `pyramidal`, `dome` and `skillion` roofs from `roof:shape` and `roof:height`. Unknown shapes stay flat.
- [x] **Bridges and piers.** Draw piers and bridge decks across the water at ground level.
- [x] **Dependable downloads.** Retry with a delay and fall back to a second Overpass endpoint. State the age of cached data in the output.
- [ ] **No tunnels on the surface.** Roads tagged as tunnels are drawn as if they were streets, for example `0.5 km` in central Paris and `0.2 km` in Konak. *Done when* they are left out and roads on bridges stay.
- [ ] **Pedestrian streets and squares.** Add `highway=pedestrian` and `living_street` to the roads, including mapped areas. *Done when* the pedestrian streets of Galata and Mitte appear, and squares do not swallow the buildings on them.
- [ ] **Rail and tram lines.** Draw surface tracks with the roads, so that the built-in palettes stay within four filaments. Tracks in tunnels stay out. *Done when* Mitte and Konak show their lines, and parallel tracks merge instead of leaving walls that are too thin to print.
- [ ] **Better heights where tags are missing.** Evaluate Overture Maps and GHS-OBAT as an opt-in source, and record the decision in an ADR. *Done when* accuracy is checked against tagged buildings in Ankara, and license and credit are settled. The output must keep tagged, external and default heights apart.

## 2. Real Ground

- [x] **Terrain base (`--terrain`).** The ground comes from Copernicus GLO-30, with `--terrain-scale` for flat cities. Buildings stand on the lowest ground under their footprint, and roads and parks follow the slope.
- [x] **Level water.** Sea, lakes and rivers stay flat, and the ground meets them at the shore.
- [x] **Terrain in `horizon` mode.** The silhouette includes the hill below the buildings.
- [x] **Contour style (`--terrain-style steps`).** Stepped ground, as in a cardboard architectural model.

GLO-30 is a `30 m` surface model, so roofs in dense areas lift the ground. Smoothing lowers the measured relief of Galata from `81 m` to `73 m`. A finer open terrain model would be the next step where one exists.

## 3. Ready to Print

- [x] **Colors in `3MF` (`--palette`).** Write layer colors and filament numbers into the file, with built-in palettes and custom values.
- [ ] **Slicer compatibility.** Anycubic Slicer Next is tested. *Done when* Bambu Studio, OrcaSlicer and PrusaSlicer have been tried and the result is documented for each.
- [x] **Browser preview (`--preview model.html`).** One offline file with a 3D viewer. It can be sent to someone before printing.
- [x] **Image output (`--preview model.png`).** A rendered picture for listings and documentation.
- [x] **Print report.** `inspect` shows whether the model fits a given bed, the thinnest wall, the volume of each part and the flat levels for a filament change.
- [ ] **Inlays for printers with one filament.** Export water, parks and roads as separate pieces with a clearance, to print in their own color and press into the base. *Done when* a test print fits without glue or sanding, and the clearance that worked is documented.
- [ ] **Verified print profiles.** Test prints of one small and one dense model, with photos and measured settings. The [printing guide](PRINTING.md) has general values today.
- [x] **Credit on the back (`--engrave-credit`).** The map credit, scale and coordinates are engraved into the underside, so they stay with the object.

## 4. Personal Pieces

- [x] **Place names (`--place "Galata Tower"`).** Looks up the coordinate and prints the match before building. Results are cached, requests are limited, and the endpoint can be changed.
- [x] **Routes (`--route run.gpx`).** Raises a run, ride or walk as its own object on the ground.
- [x] **Highlighted buildings (`--highlight way/123`).** Puts a home, school or landmark into its own `3MF` part, so it can have its own color.
- [x] **Rotation (`--rotate`).** Turns the city on the base, to align a street grid or a shoreline with the frame.
- [x] **Free outline (`--area district.geojson`).** Uses a district or an island as the shape of the base.
- [x] **Richer labels.** A second line (`--sublabel`), a north arrow (`--north-arrow`) and a scale bar (`--scale-bar`) on the frame.
- [x] **Areas by name (`--area-name "Bereketzade, Istanbul"`).** Takes the border of a district or an island straight from OpenStreetMap, without a `GeoJSON` file.
- [x] **Text on the skyline (`--mode horizon --label`).** Raised letters on the foot, which print without supports and are their own part in a layered `3MF`.
- [x] **Labels in other scripts.** The built-in font covers Greek and Cyrillic, so Athens and Sofia can be labeled in their own script.

## 5. Series and Large Formats

- [x] **Recipes (`--config izmir.toml`).** Keeps every option of a model in one file. Flags override the file.
- [x] **Batch builds (`skyline-3d batch`).** Builds several recipes in one run, with a summary and exit code `1` when some fail.
- [x] **Tiles (`--tiles 3x3`).** Splits a large city into parts with holes for pins or magnets. Neighbouring tiles share the same cut, so buildings, roads and terrain continue without a step.
- [x] **Tiles that fit the printer (`--tiles auto --bed 220x220x250`).** Chooses the smallest number of tiles that fit the bed, including the frame.
- [x] **Whole labels on tiles.** The label, the arrow and the scale bar move along the frame, so that no cut runs through them.
- [ ] **Map data kept with the recipe.** Save the map and elevation data of a build next to its recipe. Today `--input-osm` reads such a file, but no command writes one, and the map changes every day. *Done when* the recipe and the saved data give the same model later, without a network.
- [ ] **Size presets.** Named sets for a coaster, a desk piece, a wall medallion and a keychain, each with tested wall and frame values.

## 6. Easy to Use

For people who make a model:

- [x] **Guided start (`skyline-3d new`).** Asks for the place, the size, the layers and the label, shows the match, then writes a recipe and builds it. *Done when* someone who knows no flag gets a watertight model and a recipe to reuse from one command.
- [x] **Quick check (`--dry-run`).** Reports the match, the scale, the number of buildings, the share of missing heights and the tiles without building the mesh. *Done when* every option error appears before the first download.
- [x] **Progress.** Names the current step, such as download, geometry or export, on the error stream. *Done when* a build of several minutes is never silent for more than a few seconds, and scripts can turn it off.
- [x] **Layers and palettes in the preview.** Switch parts on and off and try the built-in palettes in `model.html`, then copy the matching `--palette` value. It stays one offline file.
- [x] **Command builder on the website.** A form that turns choices into a command or a recipe to copy. It runs in the browser and sends nothing anywhere.

For people who build on it:

- [x] **Recipe schema.** A `JSON` schema generated from the build options, so editors complete and check `TOML` recipes. *Done when* a test fails if an option is missing from it.
- [x] **Type information.** Ship `py.typed` and check the public API of `skyline_3d.core` with a type checker in CI.
- [x] **Grouped options in Python.** `build_model()` has more than 40 parameters. Group them into small option classes, and keep the current call working until the deprecation policy allows a change.
- [x] **Shell completion.** Flags and their choices complete in Bash, Zsh and Fish. The Fish script has not been tried in a real shell yet.
- [ ] **Tests on macOS and Windows.** CI runs on Linux only. *Done when* the test suite passes on all three systems, and one sample model has the same measurements on each. The requirements for 1.0 depend on it.

## Requirements for 1.0

- Milestones 1 to 3 are complete.
- CLI flags, `build_model()` and the MCP tools follow a documented deprecation policy.
- The same input data and options produce the same model on every supported platform.
- At least three cities have been printed, and the photos and settings are published.

## Not Planned

| Idea | Reason |
| :--- | :--- |
| Textures and photorealistic facades | They do not survive a print at city scale. |
| Trees, vehicles and street furniture | Thinner than one extrusion width at common scales. |
| Footpaths, stairs and cycleways | They would fill the ground between the buildings. The Paris area above has `54 km` of them. |
| Google 3D Tiles or scraped map data | The license terms do not fit files that people store and share. |
| A full-screen terminal interface | A terminal cannot show the model, and it would be a third interface to keep in step. `skyline-3d new` and the preview cover the need. |
| A hosted service with accounts | The project stays a local tool and library. |

## How a Feature Gets In

Every feature must improve the printed object or make it clearly easier to get one, work on real map data in at least two cities, and keep output watertight. New geometry needs a test and a fuzz run. Suggestions are welcome as [feature requests](https://github.com/AtaCanYmc/skyline-3d/issues/new/choose).
