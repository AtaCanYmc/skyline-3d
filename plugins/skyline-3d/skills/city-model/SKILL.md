---
name: city-model
description: Build a 3D printable city model (STL or 3MF) of any real place with the skyline-3d command line. Use this whenever someone wants a 3D map, city model, skyline, relief or wall piece of a city, district, island, street or landmark, wants a running or travel route on a map model, or asks about skyline-3d options, recipes, flat buildings or missing buildings, even if they do not name the tool.
---

# Build a City Model

`skyline-3d` turns OpenStreetMap data into a watertight mesh. The work is to choose an area and scale that still show detail at print size, and to check the result before anyone spends hours printing it.

## 1. Check the tool

```bash
skyline-3d --version
```

If the command is missing, ask before you install it. It needs Python 3.11 or newer:

```bash
python -m venv .venv
.venv/bin/pip install skyline-3d
```

`skyline-3d build --help` lists the options of the installed version. Trust it over this file and over memory. If the `skyline-3d` MCP server is connected and there is no shell, use its `find_place`, `build_model` and `inspect_model` tools instead. They have fewer options and never overwrite a file.

## 2. Settle the request

Find out what is missing from the request, and use these defaults instead of asking about each one:

| Question | Default |
| :--- | :--- |
| Which place? | Ask. Everything else has a default. |
| One color or several? | One, as `STL`. Several colors need `--layers` and a `.3mf` file. |
| How large is the printer? | Assume nothing. Ask before you go above the default 160 mm base. |
| Table or wall? | Table. `--wall-mount` needs `--base-mm 5`. |

## 3. Choose the area

The scale is `width_mm / (2 * radius)`. A larger radius does not show more, it makes every building smaller, and walls below 0.8 mm are dropped.

- Dense old town: `--radius 250` to `350`. Start here when unsure.
- Wide blocks or towers: up to `--radius 500`.
- Beyond that, use a larger `--width-mm` with tiles.

| Wish | Options |
| :--- | :--- |
| Around a landmark | `--place "Galata Tower, Istanbul"` |
| A district or island in its real outline | `--area-name "Bereketzade, Istanbul"` |
| Hills | `--terrain` |
| Round piece for the wall | `--shape circle --wall-mount --base-mm 5` |
| Skyline from the side | `--mode horizon --bearing 0 --z-scale 2` |
| A run or a walk | `--layers --route run.gpx` |
| One building in its own color | `--layers --highlight way/23236783` |
| Name on the frame | `--frame 5 --label "Galata"` |

## 4. Check before building

```bash
skyline-3d build --place "Galata Tower, Istanbul" --radius 250 --layers \
  --frame 5 --label "Galata" --out galata.3mf --dry-run
```

`--dry-run` downloads the map, checks the options and writes no model. Read these lines:

- `Place`: names are ambiguous. Compare the city and country with the request, and tell the user which match was used.
- `filtered`: buildings too small to print. If it is a large share, lower the radius or raise the width.
- `default height`: buildings without a height in the map. They all become 9 m tall. The `Sources` line counts the buildings per source.

A high `default height` share is normal in many countries, and it is the main reason for a flat, dull model. Say so. Then offer `--estimate-heights`, which uses the median of the known heights and needs 20 of them, or `--vary-default-height`. Both are guesses, so never present the result as real heights.

## 5. Build

`build` replaces existing files without asking. Check that `--out` and `--preview` are free first.

```bash
skyline-3d build --place "Galata Tower, Istanbul" --radius 250 --layers \
  --frame 5 --label "Galata" --preview galata.html --out galata.3mf
```

Look at the result yourself: write a second preview as `.png` and open the picture. A model can be watertight and still show an empty square or half a lake.

For a model that will be repeated, or for a series, put the options into a recipe and keep the data next to it:

```toml
place = "Galata Tower, Istanbul"
radius = 250
layers = true
frame = 5
label = "Galata"
data = "galata-data.json"
out = "galata.3mf"
```

```bash
skyline-3d build --config galata.toml
```

The map changes every day. With `data`, the same recipe gives the same model later and needs no network. `skyline-3d batch` builds several recipes.

## 6. Report

Tell the user the place that was matched, the size in millimeters, the share of guessed heights, and where the files are. When they share a model or a picture, the credit `© OpenStreetMap contributors` is required. A model with `--terrain` needs the longer credit that `build` prints as well.

For slicer settings, printer size, tiles or a failed print, continue with the `city-print` skill.

## When something fails

Errors name the option or the reason, so read them before you change anything.

| Message or symptom | What to do |
| :--- | :--- |
| Wrong place | Add the city and country, or use `--lat` and `--lon`. |
| No border for a name | The place is only a point. Use `--place`, or `--area` with a GeoJSON polygon. |
| Map server is busy | Wait a few minutes. Do not loop: it is a free public service. Build one model at a time, because parallel downloads hit its limit. |
| Sea is missing | The coastline has to cross the base. Move or enlarge the area. |
| Old map data | `--no-cache` for one run. |
| Python traceback | A bug. Offer to prepare a report with the full command. |

`--allow-non-manifold` only hides a failed check. Do not use it to get a file out.

Every option: <https://atacanymc.com.tr/skyline-3d/docs/cli/>
