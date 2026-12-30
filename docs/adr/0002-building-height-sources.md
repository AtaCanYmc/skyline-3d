# ADR-0002: Sources for Missing Building Heights

| Field | Value |
| :--- | :--- |
| **Status** | Median of the known heights accepted. Overture Maps and GlobalBuildingAtlas rejected. GHS-OBAT open until it can be measured |
| **Date** | 2026-12-30 |
| **Decision owner** | AtaCanYmc |

## Context

Buildings without `height` and `building:levels` get a default height of `9 m`. In many cities that is most of them, so models look flatter than the city. Overture Maps and GHS-OBAT were candidates for an optional second source.

## Measurements

All buildings in a square around each center, on 2026-12-30. Overture is release `2026-12-16.0`.

| Area | Radius | Buildings in OpenStreetMap | With a height or levels | Heights that Overture adds |
| :--- | ---: | ---: | ---: | ---: |
| Kızılay, Ankara | `2500 m` | 15013 | 1118 | 0 |
| Galata, Istanbul | `1500 m` | 9206 | 309 | 0 |
| Konak, Izmir | `1500 m` | 20711 | 138 | 0 |

Every height in the Overture data of these areas comes from OpenStreetMap. The additional buildings from Microsoft have none.

The error of the default height, measured on the buildings that have a tag:

| Area | Median height | Mean error of `9 m` | Mean error of the median |
| :--- | ---: | ---: | ---: |
| Kızılay, Ankara | `18.0 m` | `10.2 m` | `5.2 m` |
| Galata, Istanbul | `16.0 m` | `8.1 m` | `5.7 m` |
| Konak, Izmir | `7.8 m` | `6.8 m` | `6.7 m` |

Tall buildings may be tagged more often than others, so the median can be too high for the rest. The error of the median is also measured on the buildings it comes from.

A second test left buildings out. For plates with a radius of `400 m`, each tagged building was estimated from the tagged buildings outside its own `100 m` block. "Nearest 10" is the median of the ten closest ones:

| Area | Tests | Error of `9 m` | Error of the plate median | Error of the nearest 10 |
| :--- | ---: | ---: | ---: | ---: |
| Kızılay, Ankara | 4082 | `9.6 m` | `4.0 m` | `3.8 m` |
| Galata, Istanbul | 594 | `8.3 m` | `5.7 m` | `5.9 m` |
| Konak, Izmir | 457 | `6.3 m` | `7.0 m` | `8.2 m` |
| Mitte, Berlin | 2695 | `7.0 m` | `4.9 m` | `4.8 m` |
| Île de la Cité, Paris | 6412 | `9.1 m` | `4.3 m` | `4.2 m` |
| Midtown, Manhattan | 3612 | `26.9 m` | `20.3 m` | `19.7 m` |

With 5 to 19 known heights, the median was about as wrong as `9 m`. With 20 to 49, its error was `5.6 m` instead of `9.5 m`. Plates overlap in this test, so a building can count more than once.

A third test asked whether kiosks and sheds pull the median down. It used one plate per area with `--radius 400`, and measured the error on the buildings that are large enough to print:

| Area | Known heights | On printed buildings | Error of `9 m` | Median of all | Median of the printed ones |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Kızılay, Ankara | 301 | 298 | `12.5 m` | `4.3 m` | `4.3 m` |
| Galata, Istanbul | 34 | 33 | `7.5 m` | `6.4 m` | `6.1 m` |
| Konak, Izmir | 87 | 19 | `8.8 m` | `9.2 m` | `10.4 m` |
| Mitte, Berlin | 265 | 254 | `7.2 m` | `5.0 m` | `5.3 m` |
| Île de la Cité, Paris | 581 | 518 | `9.4 m` | `4.2 m` | `3.8 m` |
| Midtown, Manhattan | 290 | 288 | `33.6 m` | `26.7 m` | `26.7 m` |

In Konak, 68 of the 87 known heights belong to buildings that are not printed. Without them it sits at the limit of 20: a build there finds 20 heights, with buildings at the edge included, and uses `9.8 m`. That is close to the default, where all heights together would give `7.5 m`. The other areas hardly change.

## Decision

1. Overture Maps is not added. It would cost a large dependency for reading its files and give no new height in the areas that need it most. Other countries, where it includes measured heights, were not checked.
2. GHS-OBAT is not added yet. Its server was unavailable on the day of the measurement, also on a second try after release `0.1.6`: every address of the data leads to a page about unavailable services. The catalog names `CC BY 4.0` as its license. The [catalog entry](https://gee-community-catalog.org/projects/ghs_obat/) states a mean error of `2.89 m` with a tendency to be too low, taken from a height grid and not from single buildings. It is published as one file per country, which does not suit a tool that downloads small areas.
3. GlobalBuildingAtlas is not added, not even as an option. It estimates a height for single buildings from satellite images, and was looked at on 2026-12-30. It was not measured, because three findings settle the question without a measurement:
   - **License.** The heights are `CC BY-NC 4.0`. Its [authors](https://github.com/zhu-xlab/GlobalBuildingAtlas#why-are-there-no-lod1-geojson-files-anymore-why-is-the-dataset-split) say that this conflicts with the ODbL of OpenStreetMap, and split their own files for that reason. Filling gaps in OpenStreetMap buildings is the same combination. That `skyline-3d` is free does not change it, and people who sell their prints could not use such models.
   - **Access.** The authors ask not to query their map service automatically. The files are tiles of 5 by 5 degrees. The buildings and heights of the tile with Ankara are `2.6 GB`, and of the tile with Istanbul `4.2 GB`.
   - **Accuracy.** The [paper](https://essd.copernicus.org/articles/17/6647/2025/) states a root mean square error of `5.5 m` on average and `5.9 m` in Asia, and that tall districts come out too low. This is another measure than the mean error in the tables above, so the figures cannot be compared directly.
4. `--estimate-heights` uses the median of the tagged buildings that are printed. It needs no other source, license or download. The nearest buildings were not clearly better, so the simpler rule was chosen. It needs 20 known heights.
5. The option is off by default. It does not help in every city, as Konak shows, and existing commands should keep their models.

## Consequences

- GHS-OBAT must beat the median of the tagged buildings in Ankara, and its license must be read, before any code uses it.
- An estimate stays an estimate: the output counts these buildings as default heights, and the preview can mark them.
