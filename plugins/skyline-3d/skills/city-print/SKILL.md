---
name: city-print
description: Prepare a skyline-3d city model for a 3D printer and improve prints of it. Use this whenever someone wants to print a city model, asks for slicer settings, filament colors, multicolor without an AMS or color unit, a model larger than the print bed, tiles, inlay pieces, a filament change height or a wall mount, or shows a failed or ugly print of a city model.
---

# Print a City Model

A mesh that passes every check can still print badly. Check the file against the real printer, choose settings that suit small vertical walls, and be honest about what has not been tested.

## 1. Know the printer

Ask for what you do not know: bed size, nozzle diameter, material, and whether it can change filament by itself. The answers decide between the options below.

## 2. Check the file

```bash
skyline-3d inspect galata.3mf --bed 220x220x250
```

| Line | How to read it |
| :--- | :--- |
| `Watertight` | Must be `True`. |
| `Extents` | Includes the frame. A brim needs a few millimeters more. |
| `Bed` | Whether the model fits. It does not change the exit code. |
| `Thin wall` | The single thinnest spot. Below two extrusion widths, 0.8 mm with a 0.4 mm nozzle, look at that spot in the slicer. It is not a reason to reject the model. |
| `Levels` | Flat heights that suit a filament change. |

## 3. Starting settings

| Setting | Value | Reason |
| :--- | :--- | :--- |
| Material | PLA, matte if available | Little warping on a wide base. Matte hides layer lines. |
| Nozzle | 0.4 mm | Matches the default wall limit of 0.8 mm. |
| Layer height | 0.16 to 0.20 mm | Keeps small differences between roofs. |
| Wall generator | Arachne | Classic walls leave gaps in narrow buildings. Many profiles start with Classic, so check it. |
| Supports | Off | The models have no overhangs that need them. |
| Infill | 10 to 15% | The base is thin and carries nothing. |

These values follow common FDM practice. The project has published two test prints so far, Paris and Sultanahmet on an Anycubic Kobra S1, so call them a start and suggest a small model first.

## 4. Colors

| Printer | Way |
| :--- | :--- |
| Changes filament by itself | Build with `--layers` as `.3mf`. Built-in palettes need at most four filaments. Check the filament of every part in the slicer, because the numbers skip missing layers. |
| One filament, flat model | Build an `STL` without `--layers`. Set a filament change at the first layer above the first value of `Levels`, which is the top of the base. |
| One filament, colored water and parks | Build with `--layers --inlay-gap-mm 0.15`. Loose pieces are printed in their own color and pressed in. The gap has not been tested in print, so print the test plate `inlay-gauge.stl` from the printing guide first, and use the smallest gap that closes flush. |

Filament changes cost time and material. When the user cares about time, compare the estimates of the one-color and the multicolor file in the slicer before they decide.

## 5. Larger than the bed

```bash
skyline-3d build --place "Acropolis, Athens" --radius 500 --width-mm 400 \
  --tiles auto --bed 220x220x250 --out athens.stl
```

Print every tile with the same filament, layer height and orientation, and turn on the compensation for the elephant foot, or the joints stay open. `--tile-holes 3x5` adds holes for pins and needs a base at least 2.2 mm thicker than the hole is wide, such as `--base-mm 6`.

## 6. Hand over

Give the user the file, the settings from step 3 that differ from their profile, and what to look at after the print: thin towers, gaps in walls, the letters, and lifted corners. Starting a print moves and heats a machine, so leave that step to the user unless they ask for it and confirm that the bed is empty.

Use slicer estimates for time and weight. `Volume` from `inspect` is the solid model and overstates the filament.

## Fixing a print

Ask for a photo and the settings that were used. Change one thing at a time, otherwise nobody learns what helped.

| Symptom | Likely cause | First thing to try |
| :--- | :--- | :--- |
| Gaps in narrow buildings | Classic walls | Arachne |
| Buildings missing in the slicer | Walls below the line width | Lower `--radius` or raise `--width-mm`, then build again |
| Thin towers break or lean | Too little plastic per layer | A larger `--min-tower-mm` for tagged towers: `2` broke on minarets that stood free for `20 mm`, so try `3`. Then slower small layers |
| Corners lift | Cooling of a wide base | Clean bed, brim, no draft |
| City looks flat | Low buildings at this scale | `--z-scale 1.5`, smaller radius. This distorts the proportions. |
| Letters are blurred | Small capitals or ironing | `--frame 10`, no ironing on the label |
| Tiles do not close | Elephant foot | Compensation in the slicer |
| Inlay does not go in | Gap too small | Raise `--inlay-gap-mm` by `0.05` |

Printing guide: <https://atacanymc.com.tr/skyline-3d/docs/printing/>. Results from real printers are welcome in the project's [issue on print profiles](https://github.com/AtaCanYmc/skyline-3d/issues/56).
