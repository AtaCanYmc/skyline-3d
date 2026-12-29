"""Layer colors in 3MF files and the area requested from Overpass."""

from __future__ import annotations

import math
import re
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from pyproj import Transformer

from skyline_3d.cli import main
from skyline_3d.core import build_model, inspect_mesh
from skyline_3d.core.osm import build_overpass_query
from skyline_3d.core.palette import LAYERS, PALETTES, parse_palette
from skyline_3d.core.projection import plate_bounds, utm_epsg_for_wgs84

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
OFFLINE = ["build", "--lat", "38.4237", "--lon", "27.1428", "--radius", "200"]
OFFLINE += ["--input-osm", str(FIXTURE)]
NS = {
    "c": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
    "m": "http://schemas.microsoft.com/3dmanufacturing/material/2015/02",
}

# --- Search area ---


@pytest.mark.parametrize(
    ("lat", "lon"),
    [(41.0256, 28.9742), (0.0, 0.0), (-33.86, 151.21), (69.65, 23.9), (78.22, 15.65), (51.5, 5.99)],
)
@pytest.mark.parametrize("radius_m", [50.0, 400.0, 3000.0])
def test_bounds_cover_the_whole_plate_without_waste(
    lat: float, lon: float, radius_m: float
) -> None:
    south, west, north, east = plate_bounds(lat, lon, radius_m)
    to_utm = Transformer.from_crs("EPSG:4326", utm_epsg_for_wgs84(lat, lon), always_xy=True)
    x, y = to_utm.transform(lon, lat)
    for i in range(21):
        s = radius_m * (i / 10 - 1)
        for px, py in ((s, radius_m), (s, -radius_m), (radius_m, s), (-radius_m, s)):
            p_lon, p_lat = to_utm.transform(x + px, y + py, direction="INVERSE")
            assert west - 2e-6 <= p_lon <= east + 2e-6
            assert south - 2e-6 <= p_lat <= north + 2e-6
    height_m = (north - south) * 111_000
    assert height_m < 2 * radius_m * 1.12 + 1


def test_bounds_across_the_antimeridian() -> None:
    south, west, north, east = plate_bounds(-17.0, 179.9995, 400.0)
    assert south < -17.0 < north
    assert 179.99 < west < 180.0
    assert -180.0 < east < -179.99


def test_query_uses_one_box_for_every_layer() -> None:
    query = build_overpass_query(41.0256, 28.9742, 400.0, include_layers=True)
    box = re.search(r"\[bbox:([-\d.,]+)\]", query)
    assert box is not None
    expected = plate_bounds(41.0256, 28.9742, 400.0)
    assert [float(v) for v in box.group(1).split(",")] == pytest.approx(expected)
    assert "around" not in query


# --- Palette ---


def test_palettes_color_every_layer() -> None:
    for name, colors in PALETTES.items():
        assert set(colors) == set(LAYERS), name
        assert len(set(colors.values())) <= 4, name
        assert all(re.fullmatch(r"#[0-9A-F]{6}", color) for color in colors.values()), name


def test_palette_overrides() -> None:
    assert parse_palette(None) == PALETTES["classic"]
    assert parse_palette("water=#abcdef") == PALETTES["classic"] | {"water": "#ABCDEF"}
    assert parse_palette("night, roads = #ffffff") == PALETTES["night"] | {"roads": "#FFFFFF"}


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ("neon", "Invalid palette"),
        ("", "Invalid palette"),
        ("water=#FFFFFF,night", "Invalid palette"),
        ("trees=#FFFFFF", "Unknown layer"),
        ("water=blue", "Invalid color"),
        ("water=#FFF", "Invalid color"),
    ],
)
def test_invalid_palettes(spec: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_palette(spec)


def read_parts(path: Path) -> dict[str, tuple[str, int]]:
    """Return the color and the filament number of every part."""
    with zipfile.ZipFile(path) as archive:
        model = etree.fromstring(archive.read("3D/3dmodel.model"))
        config = etree.fromstring(archive.read("Metadata/model_settings.config"))
    items = model.findall("c:build/c:item", NS)
    assert len(items) == 1
    city = model.find(f"c:resources/c:object[@id='{items[0].get('objectid')}']", NS)
    group = model.find("c:resources/m:colorgroup", NS)
    colors = [entry.get("color") for entry in group]
    parts = {}
    for component in city.findall("c:components/c:component", NS):
        part_id = component.get("objectid")
        part = model.find(f"c:resources/c:object[@id='{part_id}']", NS)
        assert part.get("pid") == group.get("id")
        slot = config.find(f"object/part[@id='{part_id}']/metadata[@key='extruder']")
        parts[part.get("name")] = (colors[int(part.get("pindex"))], int(slot.get("value")))
    return parts


def test_layered_3mf_is_one_object_with_colored_parts(tmp_path: Path) -> None:
    out = tmp_path / "city.3mf"
    result = build_model(
        38.4237,
        27.1428,
        out,
        radius_m=200,
        layers=True,
        frame_mm=5.0,
        label="Konak",
        palette="night,buildings=#112233",
        input_osm=FIXTURE,
    )
    parts = read_parts(out)
    assert {"base", "buildings", "frame", "label"} <= set(parts)
    assert parts["buildings"][0] == "#112233"
    assert parts["frame"][0] == PALETTES["night"]["frame"]
    # Equal colors share a filament, and numbers start at 1 without gaps.
    assert len(set(parts.values())) == len({slot for _, slot in parts.values()})
    slots = {slot for _, slot in parts.values()}
    assert slots == set(range(1, len(slots) + 1))

    read_back = inspect_mesh(out)
    assert read_back.is_watertight
    assert read_back.triangle_count == result.report.triangle_count
    assert read_back.volume_mm3 == pytest.approx(result.report.volume_mm3, rel=1e-4)
    assert read_back.extents_mm == pytest.approx(result.report.extents_mm, abs=1e-3)


def test_same_color_shares_a_filament(tmp_path: Path) -> None:
    out = tmp_path / "city.3mf"
    palette = ",".join(f"{layer}=#FFFFFF" for layer in LAYERS)
    assert main([*OFFLINE, "--layers", "--palette", palette, "--out", str(out)]) == 0
    assert set(read_parts(out).values()) == {("#FFFFFF", 1)}


@pytest.mark.parametrize("arguments", [["--out", "x.3mf"], ["--layers", "--out", "x.stl"]])
def test_palette_needs_separate_objects(
    arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*OFFLINE, "--palette", "night", *arguments]) == 1
    assert "--layers and .3mf" in capsys.readouterr().err
    assert not Path(arguments[-1]).exists()


def test_bounds_reject_invalid_coordinates() -> None:
    with pytest.raises(ValueError, match="latitude"):
        plate_bounds(math.nan, 0.0, 100.0)
