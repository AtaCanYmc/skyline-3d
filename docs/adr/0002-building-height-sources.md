# ADR-0002: Sources for Missing Building Heights

| Field | Value |
| :--- | :--- |
| **Status** | Overture Maps rejected. GHS-OBAT open until it can be measured |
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

## Decision

1. Overture Maps is not added. It would cost a large dependency for reading its files and give no new height in the areas that need it most. Other countries, where it includes measured heights, were not checked.
2. GHS-OBAT is not added yet. Its server was unavailable on the day of the measurement. The [catalog entry](https://gee-community-catalog.org/projects/ghs_obat/) states a mean error of `2.89 m` with a tendency to be too low, taken from a height grid and not from single buildings. It is published as one file per country, which does not suit a tool that downloads small areas.
3. A default height from the tagged buildings nearby is tried first. It needs no other source, license or download.

## Consequences

- GHS-OBAT must beat the median of the tagged buildings in Ankara, and its license must be read, before any code uses it.
- An estimate stays an estimate: the output counts these buildings as default heights, and the preview can mark them.
