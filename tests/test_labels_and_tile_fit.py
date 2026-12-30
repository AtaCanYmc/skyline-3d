"""Tiles sized for a printer, labels that stay whole, text on the skyline and new alphabets."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from skyline_3d.cli import main
from skyline_3d.core.export import inspect_mesh, read_parts
from skyline_3d.core.lettering import text_strokes
from skyline_3d.core.pipeline import build_model
from skyline_3d.core.plate import PlateStyle, frame_text, tile_cuts
from skyline_3d.core.print_report import fits_bed
from skyline_3d.core.tiles import TileLayout, fit_tiles

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428
OFFLINE = ["build", "--lat", str(LAT), "--lon", str(LON), "--radius", "200"]
OFFLINE += ["--input-osm", str(FIXTURE)]
CITY = {"radius_m": 200.0, "input_osm": FIXTURE}


# --- Tiles that fit the printer ---


@pytest.mark.parametrize(
    ("size", "bed", "expected"),
    [
        ((160.0, 160.0), (220.0, 220.0, 250.0), None),
        ((200.0, 150.0), (160.0, 210.0, 200.0), None),
        ((380.0, 380.0), (220.0, 220.0, 250.0), (2, 2)),
        ((380.0, 380.0), (180.0, 180.0, 180.0), (3, 3)),
        # Turned tiles need fewer pieces here.
        ((400.0, 200.0), (210.0, 140.0, 200.0), (3, 1)),
        # The cut can move by a few microns, so an exact fit is not enough.
        ((440.0, 100.0), (220.0, 220.0, 250.0), (3, 1)),
        # A side without a cut may fit exactly.
        ((220.0, 400.0), (220.0, 220.0, 250.0), (1, 2)),
        # 12x3 would be fewer tiles, but it is over the limit for one side.
        ((1000.0, 890.0), (90.0, 300.0, 250.0), (4, 10)),
    ],
)
def test_fewest_tiles_that_fit(
    size: tuple[float, float],
    bed: tuple[float, float, float],
    expected: tuple[int, int] | None,
) -> None:
    layout = fit_tiles(size, bed)
    assert (None if layout is None else (layout.columns, layout.rows)) == expected


def test_auto_tiles_fit_the_bed_with_their_frame(tmp_path: Path) -> None:
    bed = (120.0, 100.0, 60.0)
    result = build_model(
        LAT, LON, tmp_path / "c.stl", tiles="auto", bed="120x100x60", frame_mm=8.0, **CITY
    )
    assert len(result.tiles) == 4
    assert all(tile.is_watertight and tile.volume_mm3 > 0.0 for tile in result.tiles)
    assert all(fits_bed(tile.extents_mm, bed) for tile in result.tiles)


def test_auto_writes_one_file_when_the_model_fits(tmp_path: Path) -> None:
    out = tmp_path / "c.stl"
    result = build_model(LAT, LON, out, tiles="auto", bed="220x220x250", **CITY)
    assert result.tiles == ()
    assert [path.name for path in tmp_path.iterdir()] == ["c.stl"]
    assert result.report.is_watertight


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"tiles": "auto"}, "together with --bed"),
        ({"tiles": "2x2", "bed": "100x100x100"}, "together with --bed"),
        ({"bed": "100x100x100"}, "together with --bed"),
        ({"tiles": "auto", "bed": "100x100"}, "Invalid bed size"),
        ({"tiles": "auto", "bed": "100x100x3"}, "mm tall"),
        ({"tiles": "auto", "bed": "10x10x100"}, "Reduce --width-mm"),
        ({"tiles": "auto", "bed": "100x100x100", "tile_holes": "x"}, "Invalid tile holes"),
    ],
)
def test_invalid_beds(options: dict[str, str], message: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=message):
        build_model(LAT, LON, tmp_path / "c.stl", **options, **CITY)
    assert list(tmp_path.iterdir()) == []


def test_batch_protects_the_names_of_automatic_tiles(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    common = f'lat = {LAT}\nlon = {LON}\nradius = 200\ninput-osm = "{FIXTURE.as_posix()}"\n'
    first, second = tmp_path / "a.toml", tmp_path / "b.toml"
    first.write_text(common + 'out = "c.stl"\ntiles = "auto"\nbed = "100x100x100"\n')
    second.write_text(common + 'out = "c-r1c1.stl"\n')
    assert main(["batch", str(first), str(second)]) == 1
    assert "already an output of" in capsys.readouterr().out


# --- Whole labels ---


@pytest.mark.parametrize("shape", ["square", "circle", "octagon"])
@pytest.mark.parametrize("grid", [(2, 2), (3, 2), (4, 3)])
def test_text_avoids_the_cuts(shape: str, grid: tuple[int, int]) -> None:
    frame, width = 8.0, 320.0
    style = PlateStyle(
        frame_mm=frame, label="Rio", north_deg=20.0, bar_mm_per_m=0.2, tile_grid=grid
    )
    texts, split = frame_text(style, shape=shape, width_mm=width)
    assert not split
    for text in texts:
        west, south, east, north = text.bounds
        for low, high, count in ((west, east, grid[0]), (south, north, grid[1])):
            cuts = tile_cuts(-frame, width + frame, count)
            assert not any(low - 0.9 < cut < high + 0.9 for cut in cuts)


def test_text_stays_in_the_middle_when_it_can() -> None:
    style = PlateStyle(frame_mm=8.0, label="Rio", north_deg=0.0)
    plain, _ = frame_text(style, shape="square", width_mm=320.0)
    odd, _ = frame_text(
        PlateStyle(frame_mm=8.0, label="Rio", north_deg=0.0, tile_grid=(3, 3)),
        shape="square",
        width_mm=320.0,
    )
    assert [text.wkb for text in plain] == [text.wkb for text in odd]


def test_label_on_two_columns_is_centered_on_the_left_tile() -> None:
    style = PlateStyle(frame_mm=8.0, label="OHO", tile_grid=(2, 1))
    (label,), _ = frame_text(style, shape="square", width_mm=320.0)
    west, _, east, _ = label.bounds
    # Between the left end of the strip and the margin at the cut.
    assert (west + east) / 2.0 == pytest.approx(80.0, abs=2.0)


def test_text_longer_than_a_tile_is_cut_and_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [*OFFLINE, "--frame", "8", "--tiles", "2x2", "--out", str(tmp_path / "c.stl")]
    assert main([*args, "--label", "A LONG NAME 1234567"]) == 0
    assert "longer than a tile" in capsys.readouterr().out
    assert main([*args, "--label", "Konak"]) == 0
    assert "longer than a tile" not in capsys.readouterr().out


def test_label_is_on_one_tile_of_the_file(tmp_path: Path) -> None:
    result = build_model(
        LAT,
        LON,
        tmp_path / "c.3mf",
        layers=True,
        frame_mm=8.0,
        label="Konak",
        north_arrow=True,
        scale_bar=True,
        tiles="2x2",
        **CITY,
    )
    assert not result.split_text
    owners = [Path(t.path).stem for t in result.tiles if "label" in read_parts(Path(t.path))]
    assert owners == ["c-r1c1", "c-r2c1"]


# --- Text on the skyline ---


@pytest.mark.parametrize("terrain_free_depth", [3.0, 6.0, 12.0])
def test_skyline_label_lies_on_the_foot(tmp_path: Path, terrain_free_depth: float) -> None:
    depth = terrain_free_depth
    out = tmp_path / "s.3mf"
    options = {"mode": "horizon", "depth_mm": depth, "label": "Κonak", **CITY}
    build_model(LAT, LON, out, layers=True, palette="night", **options)
    parts = read_parts(out)
    assert set(parts) == {"buildings", "frame", "label"}
    assert all(part.is_watertight and part.volume > 0.0 for part in parts.values())
    label, foot, city = parts["label"].bounds, parts["frame"].bounds, parts["buildings"].bounds
    # It starts on the flat top of the foot, so it needs no supports.
    assert label[0][2] == pytest.approx(foot[1][2], abs=1e-3)
    assert foot[0][1] < label[0][1]
    assert label[1][1] < city[0][1]
    assert city[0][2] >= foot[1][2] - 1e-3

    solid = tmp_path / "s.stl"
    build_model(LAT, LON, solid, **options)
    report = inspect_mesh(solid)
    assert report.is_watertight
    # One solid holds the same plastic as the parts.
    assert report.volume_mm3 == pytest.approx(sum(p.volume for p in parts.values()), rel=1e-3)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"label": "Konak", "depth_mm": 2.5}, "--depth-mm 3"),
        ({"label": "K" * 60}, "Shorten the text"),
        ({"label": "Konak", "sublabel": "Izmir"}, "--sublabel"),
        ({"label": "Konak", "frame_mm": 5.0}, "--frame"),
    ],
)
def test_invalid_skyline_text(options: dict[str, object], message: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=message):
        build_model(LAT, LON, tmp_path / "s.stl", mode="horizon", **options, **CITY)


def test_skyline_does_not_highlight(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="--highlight"):
        build_model(
            LAT, LON, tmp_path / "s.3mf", mode="horizon", layers=True, highlight=["way/1"], **CITY
        )


# --- Greek and Cyrillic ---

ALPHABETS = {
    "greek": "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ",
    "russian": "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ",
    "ukrainian": "АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ",
    "serbian": "АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ",
    "macedonian": "АБВГДЃЕЖЗЅИЈКЛЉМНЊОПРСТЌУФХЦЧЏШ",
    "belarusian": "АБВГДЕЁЖЗІЙКЛМНОПРСТУЎФХЦЧШЫЬЭЮЯ",
}


@pytest.mark.parametrize("name", ALPHABETS)
def test_every_letter_is_drawn_differently(name: str) -> None:
    letters = ALPHABETS[name]
    drawings = {repr(text_strokes(letter)) for letter in letters}
    assert len(drawings) == len(letters)
    assert text_strokes(letters.lower()) == text_strokes(letters)


def test_greek_capitals_have_no_stress_mark() -> None:
    assert text_strokes("Αθήνα") == text_strokes("ΑΘΗΝΑ")
    # The dieresis separates two vowels, so it stays. Latin letters keep their accents.
    assert text_strokes("Ϊ") != text_strokes("Ι")
    assert text_strokes("É") != text_strokes("E")


@pytest.mark.parametrize("text", ["Αθήνα", "София", "Київ", "Београд", "Скопје"])
def test_labels_in_other_scripts_are_watertight(text: str, tmp_path: Path) -> None:
    result = build_model(LAT, LON, tmp_path / "c.stl", frame_mm=6.0, label=text, **CITY)
    assert result.report.is_watertight
    assert result.report.volume_mm3 > 0.0


def test_letters_stay_on_the_grid() -> None:
    for letters in ALPHABETS.values():
        for letter in letters:
            points = np.vstack([np.asarray(stroke) for stroke in text_strokes(letter)])
            assert points[:, 0].min() >= -1.0
            assert points[:, 1].min() == 0.0


def test_layout_type() -> None:
    assert fit_tiles((300.0, 300.0), (200.0, 200.0, 200.0), "6x2") == TileLayout(2, 2, 6.0, 2.0)
