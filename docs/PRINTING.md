# 3D Printing Guide

This guide gives starting settings for printing `skyline-3d` models on an FDM printer. The values follow general FDM practice. Two models have been printed so far, see [Printed Examples](#printed-examples). Try a small model on your own printer first.

## Starting Settings

| Setting | Recommendation | Reason |
| :--- | :--- | :--- |
| Material | PLA | Low risk of lifting corners on a wide, flat base. |
| Nozzle | `0.4 mm` | The default `--min-wall-mm 0.8` equals two extrusion widths. |
| Layer height | `0.16 mm` to `0.20 mm` | Keeps small differences between roofs. |
| Wall generator | `Arachne` | Leaves no gaps in narrow building sections. |
| Supports | Off | Buildings have no overhangs, because parts that hang over are filled down to the ground, frame chamfers are `45°`, and the keyhole ceiling is a short bridge of `8.5 mm`. |
| Placement | Base on the plate, as exported | The model is produced on the `Z = 0` plane. |

## Printed Examples

### Paris

| From above | From the front |
| :---: | :---: |
| ![White print of the Île de la Cité in Paris from above, with the Seine, its bridges and Notre-Dame](assets/paris-print-top.jpg) | ![The same print on the plate of the printer, with the towers and the spire of Notre-Dame](assets/paris-print-front.jpg) |

The Île de la Cité in Paris, `160 x 160 x 23 mm`, printed in one color:

```bash
skyline-3d build --lat 48.8542 --lon 2.3480 --radius 350 --width-mm 150 \
  --layers --frame 5 --label "Paris" --engrave-credit --out paris.stl
```

| Setting | Value |
| :--- | :--- |
| Printer | Anycubic Kobra S1, `0.4 mm` nozzle |
| Material | White PLA, `210 °C`, plate at `55 °C` |
| Layer height | `0.20 mm`, calculated from 115 layers |
| Slicer estimate | `4 h 53 min`, `83.6 g` |
| Not recorded | Wall generator, infill, filament brand, real print time |

What the photos show:

- The spire of Notre-Dame and its two towers are complete, and no corner has lifted.
- Water, bridges and streets can be told apart without a second color.
- The label is hard to read. Its capitals are about `3 mm` tall and have the color of the frame. Use a wider frame or another color for the text.
- There are a few fine strings between buildings, and small roofs have soft edges.

The engraving on the underside has not been checked yet.

### Sultanahmet

| From above | Hagia Sophia, with damaged minarets |
| :---: | :---: |
| ![White print of the Sultanahmet square in Istanbul from above, with two mosques and stepped ground](assets/sultanahmet-print-top.jpg) | ![Hagia Sophia on the same print: one minaret is complete, others are broken off](assets/sultanahmet-print-minarets.jpg) |

Hagia Sophia, the Blue Mosque and the square between them, `176 x 176 x 32 mm`, with terrain and in one color:

```bash
skyline-3d build --lat 41.0070 --lon 28.9783 --radius 270 --width-mm 160 \
  --terrain --layers --frame 8 --label "SULTANAHMET" --engrave-credit \
  --min-tower-mm 2 --vary-default-height --out sultanahmet.stl
```

It was printed on the same Anycubic Kobra S1 with a `0.4 mm` nozzle. Layer height, wall generator, infill, filament brand and real print time were not recorded. With `0.16 mm` layers the slicer estimates `5 h 35 min` and `137 g`.

What the photos show:

- Domes, blocks and the slope of the ground are clean.
- Three of the ten minarets are damaged. The damage in the photos is on Hagia Sophia, whose minarets stand free for about `20 mm` at a width of `2 mm`. Those of the Blue Mosque have the same width but stand free for `12 mm` to `16 mm`, and most of them look intact.
- The label is still hard to read in the color of the frame, even with `--frame 8`.

The nozzle is an unlikely cause, because `2 mm` is five extrusion widths. A slim tower has little plastic per layer and little time to cool, so the nozzle can bend it. `--min-tower-mm 3` makes these minarets wider for about six more minutes of printing. That version has been sliced but not printed.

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

A `3MF` built with `--layers` contains one object with up to nine parts. Each part has a color from `--palette` and a filament number, and parts with the same color share a filament.

| Object | Example filament | Position on the default base |
| :--- | :--- | :--- |
| `buildings` | Matte white | On top of the base |
| `highlight` | Gold or another accent | On top of the base, like `buildings` |
| `route` | Red or another accent | `0.6 mm` above the base |
| `label` | Matte white or gold | `0.4 mm` above the frame |
| `frame` | Black or wood | Around the base, `2 mm` higher than its surface |
| `parks` | Matte sage green | `0.3 mm` above the base |
| `roads` | Dark grey | Flush with the base surface, `0.3 mm` thick. Includes squares and rails |
| `water` | Dark petrol blue | Flush with the base surface, `0.6 mm` thick |
| `base` | Light grey | On the plate |

Load your filaments in the order of the part numbers, or change the assignment in the slicer. The built-in palettes need at most four filaments, because common multi-material units hold four spools:

| Filament in `classic` | Parts |
| :--- | :--- |
| White | `base`, `buildings`, `label` |
| Dark grey | `roads`, `frame` |
| Sage green | `parks` |
| Petrol blue | `water`, `highlight`, `route` |

To give the route or a highlighted building its own filament, set its color, for example `--palette classic,route=#D9442E`. This can need a fifth filament.

Numbers follow the parts in the file and skip missing layers, so check them in the slicer.

Tested with Anycubic Slicer Next 1.4.1 on the command line: part names, alignment and filament numbers arrive, and sample models slice without repairs. Two limits apply:

- The filament colors in that slicer come from its own filament settings, not from the file.
- Its command line crashes with more than four filaments, even on plain boxes. Its window was not tested.

Bambu Studio, OrcaSlicer and PrusaSlicer have not been tested.

On a printer without multi-material support, use `STL` and change the filament at the top of the base. That is `2.5 mm` with the default base.

## Surface Finish

| Setting | Where | Reason |
| :--- | :--- | :--- |
| Matte PLA in white, stone or marble tones | Whole model | Hides layer lines and keeps shadows sharp. |
| Ironing, top surfaces only | Base, parks and wide roofs | Removes nozzle marks. Turn it off for `label`, whose strokes are too narrow. |
| `0.2 mm` nozzle with `0.12 mm` layers | Dense areas at a small scale | Keeps narrow streets and sharp corners. Prints take much longer. |
| Fuzzy skin at a low amplitude | Outer walls of `frame` | Hides the Z seam and vertical banding. |

Fuzzy skin and per-object settings need the layered `3MF`, because an `STL` is a single part.

## Frame, Label and Wall Mount

- The frame is added outside `--width-mm`. A `160 mm` base with `--frame 5` measures `170 mm`.
- A label needs a frame of at least `4 mm`. With `--frame 5` the capitals are about `3 mm` tall.
- `--sublabel` needs `--frame 9` or more. With `--frame 10` its capitals are about `2.5 mm` tall, so print the frame with a `0.4 mm` nozzle or smaller.
- With `--area`, the frame has straight walls and no text. A wall mount needs about `15 mm` of free width above the center of gravity, and `build` reports an error when there is none.
- `--wall-mount` fits a screw with a head of up to `8 mm` and a shank of up to `4 mm`. The head needs `2.2 mm` of depth, so leave the screw about `1.5 mm` to `3 mm` out of the wall.
- Print the keyhole side on the plate. Check the hold with the finished weight before you hang the model over a bed or a seat.

## Tiles

- `--tiles auto --bed 220x220x250` chooses the tiles for your printer, including the frame. Use a bed size a few millimeters smaller if the slicer needs room for a brim. `build` prints the size of every tile.
- Print all tiles with the same filament, layer height and orientation. Shrinkage then stays the same on both sides of a joint.
- An elephant foot keeps tiles apart. Turn on its compensation in the slicer.
- Test the fit of pins or magnets on one tile first. Holes come out smaller on many printers, and `--tile-holes` accepts any diameter from `1 mm`.
- Check the polarity of magnets before you glue them.
- With an even number of columns, the label moves to the left so that no cut runs through it.

## Inlays

`--inlay-gap-mm` gives a city several colors on a printer with one filament. The gap has not been tested in print yet, so treat these values as a start:

- Find your gap with the test print below. Without it, begin with `0.15`, and raise the gap by `0.05` if a piece does not go in.
- Turn on the compensation for the elephant foot. The first layer of a piece is its tightest one.
- Pieces lie flat in the file and need no supports. Keep their orientation, because parks and the route are thicker than their pocket and stand out at the top.
- A street network is one large piece with holes for the blocks. Wide streets at a small `--radius` are easier to handle than a whole district.

### Find Your Gap

![Plate with five pockets marked 0.10 to 0.30, and two loose pieces](assets/inlay-gauge.png)

[`inlay-gauge.stl`](assets/inlay-gauge.stl) is one plate with the same pocket five times and two equal pieces, one of them a spare. A slicer estimates 23 minutes and `9 g` on an Anycubic Kobra S1.

1. Print it with the filament, layer height and wall generator that you use for the city.
2. Press a piece into the pocket marked `0.30`, then into the next smaller one. The corner without a tip and the narrow lane show which way round it goes.
3. Use the smallest gap that closes flush by hand and holds when you turn the plate over: `--inlay-gap-mm 0.20`, for example.

The hole in the floor lets you push the piece out with a pen. Another filament can need another gap. Please share your result in [issue 57](https://github.com/AtaCanYmc/skyline-3d/issues/57).

## Low Data Areas and Towers

- `--estimate-heights` gives untagged buildings the median of the known heights in the area. It suits cities where at least 20 buildings on the model have a height.
- `--vary-default-height` gives untagged buildings heights within 20% of the default. These are estimates, and the `build` output says so.
- `--min-tower-mm 1.6` keeps minarets and clock towers that would be thinner than four extrusion widths. It applies only to buildings with a height tag of `15 m` or more. For towers that stand free for about ten times their width, use a larger value: `2` was too thin for `20 mm` tall minarets in the [Sultanahmet print](#sultanahmet).

## Terrain

- Terrain adds height and filament. Galata at `--radius 400` grows from a `2.5 mm` base to `17.1 mm` at its highest ground. Low infill is enough below the surface.
- Gentle smooth slopes show layer lines like a contour map. A layer height of `0.12 mm`, or variable layer height in the slicer, makes them finer.
- For `--terrain-style steps`, choose a `--terrain-step-mm` that is a multiple of the layer height.
- With a layered `3MF`, slopes mix several colors in one layer, so the number of filament changes rises. A single-color `STL` avoids this.
- The frame keeps its height, so hills rise above it.

## Skyline Mode

`--mode horizon` stands upright on a foot that is three times as deep as the silhouette. City outlines are low at this scale, so `--z-scale 2` or more usually reads better. `--bearing 90` looks east, with north on the left.

`--label` puts raised text on the foot in front of the silhouette. It faces up, so it prints without supports, and needs `--depth-mm 3` or more. With one extruder, change the filament at the top of the foot to give the letters and the skyline another color.

## Checks Before Printing

```bash
skyline-3d inspect galata.3mf
```

- `Watertight: True` is required. Otherwise the command exits with code `1`.
- Compare `Extents` with the plate size of your printer.
- `Thin wall` is the thinnest upright wall and its position. Two extrusion widths, `0.8 mm` with a `0.4 mm` nozzle, print reliably. The value can fall slightly below `--min-wall-mm` where buildings of different heights overlap.
- `--bed 220x220x250` tells whether the model fits your printer.
- The `default height` share in the `build` output shows how much height data is missing. `inspect` does not report it.

### Two Colors Without a Multi-Material Unit

`Levels` in the `inspect` output lists the heights with a large flat surface. In a flat model without `--layers`, the first one is the top of the base. Set a filament change in the slicer at the first layer above it, and the buildings get their own color. Models with terrain have few flat levels, so this does not work for them.

### Before You Slice

`--preview model.html` shows the finished model with a layer slider. It can also mark the buildings without a height in the map, whose height is not real. In a layered model you can also hide parts, for example to look at the roads below the buildings, and compare the palettes. For a top-down check, add `--preview preview.svg` when building. Buildings with a tagged height are blue, and buildings at the default height are dark grey.

## Sharing

Map data is licensed under ODbL. Add the credit `© OpenStreetMap contributors` when you publish a model or a photo of it. `--engrave-credit` also puts it on the object. A model with terrain needs the full Copernicus credit from the `build` output as well, because the engraving only names the source.
