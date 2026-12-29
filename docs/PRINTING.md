# 3D Printing Guide

This guide gives starting settings for printing `skyline-3d` models on an FDM printer. The values follow general FDM practice and have not been measured with test prints in this repository. Try a small model on your own printer first.

## Starting Settings

| Setting | Recommendation | Reason |
| :--- | :--- | :--- |
| Material | PLA | Low risk of lifting corners on a wide, flat base. |
| Nozzle | `0.4 mm` | The default `--min-wall-mm 0.8` equals two extrusion widths. |
| Layer height | `0.16 mm` to `0.20 mm` | Keeps small differences between roofs. |
| Wall generator | `Arachne` | Leaves no gaps in narrow building sections. |
| Supports | Off | The model is 2.5D and has no overhangs. |
| Placement | Base on the plate, as exported | The model is produced on the `Z = 0` plane. |

## Choosing a Scale

Effect of the radius with a `160 mm` base:

| `--radius` | Scale | `9 m` building | Real size of a `0.8 mm` wall |
| :--- | :--- | :--- | :--- |
| `250` | 1:3125 | `2.88 mm` | `2.5 m` |
| `500` | 1:6250 | `1.44 mm` | `5 m` |
| `1000` | 1:12500 | `0.72 mm` | `10 m` |

- In dense areas, start with a radius between `250` and `350`.
- If buildings look too low, try a multiplier such as `--z-scale 1.5`. This distorts the real proportions.
- If the `filtered` count in the `build` output is high, reduce the radius or increase `--width-mm`.

## Multi-Color Printing

A `3MF` built with `--layers` contains up to five separate objects. Assign filaments to them in your slicer. No color information is written to the file.

| Object | Example filament | Position on the default base |
| :--- | :--- | :--- |
| `buildings` | Matte white | On top of the base |
| `parks` | Matte green | `0.3 mm` above the base |
| `roads` | Dark grey | Flush with the base surface, `0.3 mm` thick |
| `water` | Dark blue | Flush with the base surface, `0.6 mm` thick |
| `base` | Light grey | On the plate |

If the slicer offers to open the file as parts of a single model, accept. Otherwise the parts can shift relative to each other.

On a printer without multi-material support, use `STL` and change the filament at the top of the base. That is `2.5 mm` with the default base.

## Checks Before Printing

```bash
skyline-3d inspect galata.3mf
```

- `Watertight: True` is required. Otherwise the command exits with code `1`.
- Compare `Extents` with the plate size of your printer.
- The `default height` share in the `build` output shows how much height data is missing. `inspect` does not report it.

For a top-down check, add `--preview preview.svg` when building. Buildings with a tagged height are blue, and buildings at the default height are dark grey.

## Sharing

Map data is licensed under ODbL. Add the credit `© OpenStreetMap contributors` when you publish a model or a photo of it.
