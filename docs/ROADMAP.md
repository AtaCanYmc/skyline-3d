# Roadmap

`skyline-3d` should turn any place in the world into a model that is accurate enough to recognize and clean enough to put on a shelf, without manual repair in between.

Milestones have names instead of version numbers, because Release Please sets the version from the commits. Shipped work is listed in the [changelog](../CHANGELOG.md). Order shows priority, not a date.

| Milestone | Result for the user | Status |
| :--- | :--- | :--- |
| [1. Complete City](#1-complete-city) | Full corners, real building shapes and dependable downloads. | In progress |
| [2. Real Ground](#2-real-ground) | Hills, slopes and shores under the buildings. | Planned |
| [3. Ready to Print](#3-ready-to-print) | Colors, previews and print checks without extra tools. | Planned |
| [4. Personal Pieces](#4-personal-pieces) | A model of your place, your route, your landmark. | Planned |
| [5. Series and Large Formats](#5-series-and-large-formats) | Repeatable recipes and wall-sized cities. | Planned |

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

Three conclusions follow:

- **Corners came first.** With a circular search area, buildings covered 37% of the Galata base at `--radius 400`, but only 1% to 10% of its corners. The square query raised the corners to between 11% and 45%.
- **Terrain changes the model more than any other feature in hilly cities.** The Galata relief is larger than most of its buildings are tall.
- **Building parts and roofs pay off where they are mapped.** They matter in Paris, Berlin and Manhattan, and do nothing for Galata.

## 1. Complete City

Fixes what is wrong or missing in the models of today.

- [x] **Full corners.** Query the square that the base covers instead of a circle.
- [ ] **Building parts.** Read `building:part` with `min_height` and `building:min_level`, so towers get setbacks and podiums. *Done when* a building with parts is not also extruded as one block, and overhanging parts stay printable.
- [ ] **Roof shapes.** Build `gabled`, `hipped`, `pyramidal`, `dome` and `skillion` roofs from `roof:shape` and `roof:height`. Unknown shapes stay flat. *Done when* each shape has a watertight test on an irregular footprint.
- [ ] **Bridges and piers.** Draw piers and bridge decks above water instead of cutting roads off at the shore.
- [ ] **Dependable downloads.** Retry with a delay and fall back to a second Overpass endpoint. State the age of cached data in the output.
- [ ] **Better heights where tags are missing.** Evaluate Overture Maps and GHS-OBAT as an opt-in source, and record the decision in an ADR. *Done when* accuracy is checked against tagged buildings in Ankara, and license and credit are settled. The output must keep tagged, external and default heights apart.

## 2. Real Ground

- [ ] **Terrain base (`--terrain`).** Replace the flat plate with a ground surface from Copernicus GLO-30, with `--terrain-scale` for flat cities. Buildings stand on the lowest ground under their footprint, and roads and parks follow the slope. *Done when* fuzzed cities stay watertight as `STL` and as layered `3MF`.
- [ ] **Level water.** Sea, lakes and rivers stay flat, and the ground meets them at the shore.
- [ ] **Terrain in `horizon` mode.** The silhouette includes the hill below the buildings.
- [ ] **Contour style.** Optional stepped ground, as in a cardboard architectural model.

Known risk: GLO-30 is a `30 m` surface model, so roofs in dense areas lift the ground. It needs smoothing before use. Some tiles are not public, and those areas must fall back to a flat base with a clear message.

## 3. Ready to Print

- [x] **Colors in `3MF` (`--palette`).** Write layer colors and filament numbers into the file, with built-in palettes and custom values.
- [ ] **Slicer compatibility.** Anycubic Slicer Next is tested. *Done when* Bambu Studio, OrcaSlicer and PrusaSlicer have been tried and the result is documented for each.
- [ ] **Browser preview (`--preview model.html`).** One offline file with the 3D viewer from the project website. It can be sent to someone before printing.
- [ ] **Image output (`--preview model.png`).** A rendered picture for listings and documentation.
- [ ] **Print report.** `inspect` shows whether the model fits a given bed, the thinnest wall, material volume per layer and the height for a filament change.
- [ ] **Verified print profiles.** Test prints of one small and one dense model, with photos and measured settings. The [printing guide](PRINTING.md) has general values today.
- [ ] **Credit on the back.** Engrave `© OpenStreetMap contributors`, scale and coordinates into the underside, so the credit stays with the object.

## 4. Personal Pieces

- [ ] **Place names (`--place "Galata Tower"`).** Look up the coordinate and print the match before building. The public Nominatim server has strict usage rules, so results are cached, requests are limited, and the endpoint can be changed.
- [ ] **Routes (`--route run.gpx`).** Raise a run, ride or walk as its own object, on the ground or the roads. *Done when* a route that leaves the base is clipped without open edges.
- [ ] **Highlighted buildings (`--highlight way/123`).** Put a home, school or landmark into its own `3MF` part, so it can have its own color.
- [ ] **Rotation (`--rotate`).** Turn the city on the base, to align a street grid or a shoreline with the frame.
- [ ] **Free outline (`--area district.geojson`).** Use a district or an island as the shape of the base.
- [ ] **Richer labels.** A second line, a north arrow and a scale bar on the frame.

## 5. Series and Large Formats

- [ ] **Recipes (`--config izmir.toml`).** Keep every option of a model in one file. Flags override the file.
- [ ] **Batch builds.** Build several recipes in one run, with a summary and a clear exit code when some fail.
- [ ] **Tiles (`--tiles 3x3`).** Split a large city into parts with alignment pins or magnet holes. *Done when* neighbouring tiles meet without a step or a gap in buildings, roads and terrain.
- [ ] **Size presets.** Named sets for a coaster, a desk piece, a wall medallion and a keychain, each with tested wall and frame values.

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
| Google 3D Tiles or scraped map data | The license terms do not fit files that people store and share. |
| A hosted service with accounts | The project stays a local tool and library. |

## How a Feature Gets In

Every feature must improve the printed object, work on real map data in at least two cities, and keep output watertight. New geometry needs a test and a fuzz run. Suggestions are welcome as [feature requests](https://github.com/AtaCanYmc/skyline-3d/issues/new/choose).
