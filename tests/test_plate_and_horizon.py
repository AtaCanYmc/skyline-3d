"""Coastlines, estimated heights, towers, plate finishing and horizon mode."""

from __future__ import annotations

import gzip
import json
import math
import re
from dataclasses import replace
from pathlib import Path

import pytest
import trimesh
from shapely.geometry import Point, box

from skyline_3d.cli import main
from skyline_3d.core import build_model, inspect_mesh
from skyline_3d.core.coastline import sea_from_coastlines
from skyline_3d.core.lettering import text_strokes
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.mesh_horizon import build_horizon_mesh, horizon_profile
from skyline_3d.core.normalize import (
    MIN_KNOWN_HEIGHTS,
    NormalizationResult,
    normalize_buildings,
    vary_height,
)
from skyline_3d.core.osm import (
    RawBuilding,
    RawFeature,
    build_overpass_query,
    parse_overpass_map_data,
)
from skyline_3d.core.plate import SHAPES, PlateStyle, label_geometry, plate_outline

LAT, LON, RADIUS_M = 38.42, 27.14, 200.0
FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
AREA = box(0.0, 0.0, 100.0, 100.0)


def lonlat(x_m: float, y_m: float) -> tuple[float, float]:
    return LON + x_m / (111_320 * math.cos(math.radians(LAT))), LAT + y_m / 110_950


def building(name: str, x: float, y: float, half: float, height: str | None = None) -> RawBuilding:
    corners = [(-half, -half), (half, -half), (half, half), (-half, half), (-half, -half)]
    ring = [lonlat(x + dx, y + dy) for dx, dy in corners]
    return RawBuilding(f"way/{name}", [ring], [], {"height": height} if height else {})


def city(*buildings: RawBuilding, **options: object) -> NormalizationResult:
    return normalize_buildings(
        list(buildings) or [building("1", 0, 0, 20, "20"), building("2", 80, 60, 15)],
        lat=LAT,
        lon=LON,
        radius_m=RADIUS_M,
        width_mm=160.0,
        **options,  # type: ignore[arg-type]
    )


def assert_printable(mesh: trimesh.Trimesh) -> None:
    merged = mesh.copy()
    merged.merge_vertices()
    assert merged.is_watertight
    assert merged.volume > 0.0


# --- Coastline ---


def test_sea_is_on_the_right_of_the_coastline() -> None:
    eastward = [(-10.0, 40.0), (110.0, 40.0)]
    south = sea_from_coastlines([eastward], AREA)
    north = sea_from_coastlines([eastward[::-1]], AREA)
    assert south is not None and north is not None
    assert south.area == pytest.approx(4000.0)
    assert south.contains(Point(50, 10))
    assert north.area == pytest.approx(6000.0)


def test_split_coastline_ways_and_islands() -> None:
    coast = [[(-10.0, 80.0), (50.0, 80.0)], [(50.0, 80.0), (110.0, 80.0)]]
    # Counter-clockwise, so the land is inside.
    island = [(40.0, 30.0), (60.0, 30.0), (60.0, 50.0), (40.0, 50.0), (40.0, 30.0)]
    sea = sea_from_coastlines([*coast, island], AREA)
    assert sea is not None
    assert sea.area == pytest.approx(8000.0 - 400.0)
    assert not sea.intersects(Point(50, 40))


@pytest.mark.parametrize(
    "lines",
    [
        [],
        [[(200.0, 200.0), (300.0, 300.0)]],
        [[(-10.0, 50.0), (50.0, 50.0)]],  # ends inside the plate, so the sides are unknown
        [[(10.0, 10.0)]],
    ],
)
def test_missing_or_incomplete_coastline_does_not_flood(lines: list) -> None:
    assert sea_from_coastlines(lines, AREA) is None


def test_coastline_is_queried_and_parsed_even_on_a_park() -> None:
    assert '"natural"="coastline"' in build_overpass_query(LAT, LON, 100, include_layers=True)
    assert "coastline" not in build_overpass_query(LAT, LON, 100)
    geometry = [{"lon": lon, "lat": lat} for lon, lat in (lonlat(0, 0), lonlat(9, 0), lonlat(9, 9))]
    tags = {"natural": "coastline", "leisure": "park"}
    data = parse_overpass_map_data(
        {"elements": [{"type": "way", "id": 1, "tags": tags, "geometry": geometry}]}
    )
    assert len(data.coastlines) == 1
    assert len(data.parks) == 1


def test_sea_becomes_water_without_covering_buildings() -> None:
    coast = RawFeature("way/9", "coastline", [[lonlat(-400, 0), lonlat(400, 0)]], [], {})
    result = city(building("pier", 0, -40, 20), coastline_features=[coast])
    assert result.water is not None
    pier = result.buildings[0].geometry
    assert result.water.area == pytest.approx(160.0 * 80.0 - pier.area, rel=0.01)
    assert result.water.intersection(pier).area == pytest.approx(0.0, abs=1e-6)
    assert_printable(build_blocks_mesh(result))


# --- Heights and towers ---


def test_varied_heights_stay_in_band_and_repeat() -> None:
    heights = [vary_height(9.0, osm_id=f"way/{i}", area_m2=i * 5.0) for i in range(300)]
    assert heights == [vary_height(9.0, osm_id=f"way/{i}", area_m2=i * 5.0) for i in range(300)]
    assert min(heights) >= 9.0 * 0.8 - 1e-9
    assert max(heights) <= 9.0 * 1.2 + 1e-9
    assert max(heights) - min(heights) > 2.0


def test_variation_never_touches_tagged_heights() -> None:
    raw = [building("a", -50, 0, 10, "20"), building("b", 50, 0, 10)]
    by_id = {b.osm_id: b for b in city(*raw, vary_default_height=True).buildings}
    assert by_id["way/a"].height_m == 20.0
    assert by_id["way/b"].height_m != 9.0
    assert by_id["way/b"].height_source == "default"
    assert {b.height_m for b in city(*raw).buildings} == {20.0, 9.0}


def tagged_grid(count: int, height: str = "18") -> list[RawBuilding]:
    """Small buildings with a height, in the south of the plate."""
    return [
        building(f"known{i}", -180 + 40 * (i % 10), -180 + 40 * (i // 10), 10, height)
        for i in range(count)
    ]


def test_missing_heights_follow_the_known_ones() -> None:
    raw = [*tagged_grid(MIN_KNOWN_HEIGHTS), building("tower", 0, 0, 10, "200")]
    # Buildings that are not on the model do not count: too far away, or too small to print.
    raw += [building("far", 900, 0, 10, "90"), building("new", 60, 60, 10)]
    raw += [building(f"kiosk{i}", -100 + 5 * i, 100, 0.5, "3") for i in range(40)]
    result = city(*raw, estimate_heights=True)
    by_id = {b.osm_id: b for b in result.buildings}
    assert (result.default_height_m, result.known_height_count) == (18.0, MIN_KNOWN_HEIGHTS + 1)
    assert by_id["way/new"].height_m == 18.0
    assert by_id["way/new"].height_source == "default"
    assert result.missing_height_count == 1
    assert by_id["way/tower"].height_m == 200.0
    assert city(*raw).default_height_m == 9.0
    assert_printable(build_blocks_mesh(result))

    varied = city(*raw, estimate_heights=True, vary_default_height=True)
    height = next(b.height_m for b in varied.buildings if b.osm_id == "way/new")
    assert height != 18.0
    assert 18.0 * 0.8 <= height <= 18.0 * 1.2


def test_too_few_known_heights_keep_the_default() -> None:
    raw = [*tagged_grid(MIN_KNOWN_HEIGHTS - 1), building("new", 60, 60, 10)]
    result = city(*raw, estimate_heights=True, default_height_m=7.0)
    assert (result.default_height_m, result.known_height_count) == (7.0, MIN_KNOWN_HEIGHTS - 1)
    assert {b.height_m for b in result.buildings} == {18.0, 7.0}


def test_output_names_the_estimated_height(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "mitte.json"
    data.write_bytes(gzip.decompress((FIXTURE.parent / "cities" / "mitte.json.gz").read_bytes()))
    options = ["--estimate-heights", "--dry-run", "--out", str(tmp_path / "c.stl")]
    mitte = ["--lat", "52.5219", "--lon", "13.4010", "--radius", "150", "--rotate", "20"]
    assert main(["build", *mitte, "--layers", "--data", str(data), *options]) == 0
    out = capsys.readouterr().out
    assert "where the map has none, the median of" in out
    assert re.search(r"Sources: .*building:levels \(\d+\), estimate \(\d+\)\n", out)

    sample = ["--lat", "38.4237", "--lon", "27.1428", "--radius", "200"]
    assert main(["build", *sample, "--input-osm", str(FIXTURE), *options]) == 0
    assert f"needs {MIN_KNOWN_HEIGHTS} buildings with a height" in capsys.readouterr().out


def test_narrow_tagged_tower_is_widened() -> None:
    raw = [
        building("minaret", 0, 0, 0.8, "40"),
        building("shed", 40, 0, 0.8),
        building("kiosk", -40, 0, 0.8, "4"),
        building("house", 90, 0, 10, "40"),
    ]
    assert {b.osm_id for b in city(*raw).buildings} == {"way/house"}
    widened = {b.osm_id: b for b in city(*raw, min_tower_mm=2.0).buildings}
    assert set(widened) == {"way/minaret", "way/house"}
    left, _, right, _ = widened["way/minaret"].geometry.bounds
    assert right - left == pytest.approx(2.0, abs=0.01)


# --- Plate ---


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("wall_mount", [False, True])
def test_finished_plate_is_watertight_as_one_solid_and_as_layers(
    shape: str, wall_mount: bool
) -> None:
    raw = [building(str(i), i * 45 - 180, (i % 5) * 80 - 160, 18, "15") for i in range(9)]
    coast = RawFeature("way/9", "coastline", [[lonlat(-400, -90), lonlat(400, -60)]], [], {})
    result = city(*raw, shape=shape, coastline_features=[coast])
    style = PlateStyle(frame_mm=5.0, label="İzmir 38.42°N", wall_mount=wall_mount)
    mesh = build_blocks_mesh(result, base_mm=5.0, style=style)
    assert_printable(mesh)
    assert mesh.bounds[0] == pytest.approx([0.0, 0.0, 0.0], abs=0.01)
    assert mesh.extents[:2] == pytest.approx([170.0, 170.0], abs=0.01)

    layers = build_blocks_layers(result, base_mm=5.0, style=style)
    assert {"base", "buildings", "water", "frame", "label"} == set(layers)
    for layer in layers.values():
        assert_printable(layer)
    assert layers["label"].bounds[0][2] == pytest.approx(layers["frame"].bounds[1][2], abs=1e-3)


def test_buildings_at_the_edge_do_not_pinch_the_frame() -> None:
    """Found by fuzzing: clip edge and frame wall used to lie at the same distance."""
    raw = [
        building(str(i), 195 * math.cos(i / 6.4), 195 * math.sin(i / 6.4), 11, "30")
        for i in range(40)
    ]
    result = city(*raw, shape="circle")
    assert_printable(build_blocks_mesh(result, style=PlateStyle(frame_mm=3.0)))


def test_shape_clips_the_city() -> None:
    raw = [building("corner", 185, 185, 10), building("centre", 0, 0, 10)]
    assert len(city(*raw).buildings) == 2
    for shape in ("circle", "octagon"):
        assert [b.osm_id for b in city(*raw, shape=shape).buildings] == ["way/centre"]
    assert plate_outline("circle", 160).area == pytest.approx(math.pi * 80**2, rel=0.01)


def test_keyhole_removes_material_from_the_back_only() -> None:
    result = city()
    plain = build_blocks_mesh(result, base_mm=5.0)
    mounted = build_blocks_mesh(result, base_mm=5.0, style=PlateStyle(wall_mount=True))
    assert 200.0 < plain.volume - mounted.volume < 700.0
    assert mounted.bounds == pytest.approx(plain.bounds)


@pytest.mark.parametrize(
    ("style", "message"),
    [
        (PlateStyle(frame_mm=1.0), "frame width"),
        (PlateStyle(frame_mm=math.nan), "frame width"),
        (PlateStyle(label="A"), "--frame"),
        (PlateStyle(frame_mm=3.0, label="A"), "too narrow"),
        (PlateStyle(frame_mm=5.0, label="A" * 90), "Shorten"),
        (PlateStyle(frame_mm=5.0, label="  "), "empty"),
        (PlateStyle(frame_mm=5.0, label="東京"), "Unsupported character"),
        (PlateStyle(wall_mount=True), "--base-mm"),
    ],
)
def test_unprintable_plate_options_are_rejected(style: PlateStyle, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        build_blocks_mesh(city(), style=style)


def test_unknown_shape_is_rejected() -> None:
    with pytest.raises(ValueError, match="Invalid shape"):
        city(shape="star")


@pytest.mark.parametrize("shape", SHAPES)
def test_label_stays_on_the_lower_frame_strip(shape: str) -> None:
    style = PlateStyle(frame_mm=5.0, label="ÇĞİÖŞÜ 41.0")
    text, _ = label_geometry(style, shape=shape, width_mm=160.0)
    outline = plate_outline(shape, 160.0)
    strip = outline.buffer(5.0, join_style="mitre").difference(outline)
    assert strip.covers(text)
    assert text.centroid.y < 80.0


def test_every_letter_has_strokes() -> None:
    for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:-+/'()·°ÇĞİÖŞÜÉÈÊÑÅŽ":
        assert text_strokes(char)
    assert len(text_strokes("İ")) == len(text_strokes("I")) + 1


# --- Horizon ---


@pytest.mark.parametrize(("bearing", "expected"), [(0, 120), (90, 80), (180, 40), (270, 80)])
def test_horizon_mirrors_with_the_viewing_direction(bearing: float, expected: float) -> None:
    """A tower in the east is on the right looking north and on the left looking south."""
    result = city(building("east", 100, 0, 10, "60"))
    profile = horizon_profile(result, bearing_deg=bearing, base_mm=2.5)
    tower = profile.intersection(box(0, 3, 160, 100))
    assert tower.centroid.x == pytest.approx(expected, abs=0.5)
    assert tower.bounds[3] == pytest.approx(2.5 + 60 * 0.4, abs=0.01)


def test_horizon_mesh_stands_on_its_foot() -> None:
    result = city()
    for bearing in (0.0, 33.0, 200.0):
        mesh = build_horizon_mesh(result, bearing_deg=bearing, depth_mm=5.0)
        assert_printable(mesh)
        assert mesh.bounds[0] == pytest.approx([0.0, 0.0, 0.0], abs=1e-3)
        assert mesh.extents == pytest.approx([160.0, 15.0, 2.5 + 20 * 0.4], abs=1e-3)


@pytest.mark.parametrize(
    "options", [{"bearing_deg": math.inf}, {"depth_mm": 0.0}, {"base_mm": -1.0}]
)
def test_horizon_rejects_invalid_values(options: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="Invalid"):
        build_horizon_mesh(city(), **options)


# --- Interfaces ---

BUILD = ["build", "--lat", "38.4237", "--lon", "27.1428", "--radius", "200"]
OFFLINE = [*BUILD, "--input-osm", str(FIXTURE)]


@pytest.mark.parametrize("suffix", ["stl", "3mf"])
def test_cli_builds_every_plate_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], suffix: str
) -> None:
    out, preview = tmp_path / f"plate.{suffix}", tmp_path / "plate.svg"
    options = ["--shape", "circle", "--frame", "--label", "Konak", "--wall-mount"]
    options += ["--base-mm", "5", "--vary-default-height", "--min-tower-mm", "2", "--layers"]
    assert main([*OFFLINE, *options, "--preview", str(preview), "--out", str(out)]) == 0
    assert "estimates, not map data" in capsys.readouterr().out
    assert inspect_mesh(out).extents_mm[0] == pytest.approx(170.0, abs=0.01)
    assert preview.exists()


def test_cli_builds_horizon_and_rejects_plate_options(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "skyline.stl"
    horizon = [*OFFLINE, "--mode", "horizon", "--bearing", "45", "--out", str(out)]
    assert main(horizon) == 0
    assert inspect_mesh(out).extents_mm[1] == pytest.approx(18.0, abs=1e-3)
    assert main([*horizon, "--frame"]) == 1
    assert "cannot be combined" in capsys.readouterr().err


def test_build_model_rejects_unknown_mode(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid mode"):
        build_model(LAT, LON, tmp_path / "a.stl", mode="globe", input_osm=FIXTURE)


def test_coastline_reaches_the_model_through_the_pipeline(tmp_path: Path) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    lat, lon = 38.4237, 27.1428
    coast = [{"lon": lon + dx, "lat": lat - 0.0015} for dx in (-0.01, 0.01)]
    way = {"type": "way", "id": 99, "tags": {"natural": "coastline"}, "geometry": coast}
    payload["elements"].append(way)
    source = tmp_path / "coast.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    result = build_model(
        lat, lon, tmp_path / "coast.3mf", radius_m=200, layers=True, input_osm=source
    )
    assert result.city.water is not None
    assert result.report.is_watertight


def test_every_height_is_counted_by_its_source() -> None:
    raw = [building("tagged", 0, 0, 10, "20"), building("new", 40, 0, 10)]
    raw.append(replace(building("floors", 80, 0, 10), tags={"building:levels": "4"}))
    sources = city(*raw).height_sources
    assert sources == {"height": 1, "building:levels": 1, "estimate": 0, "default": 1}

    # A part without a height of its own makes the whole building uncertain.
    result = city(*raw)
    part = replace(result.buildings[0], osm_id="way/part", owner_id="way/tagged")
    mixed = replace(result, buildings=[*result.buildings, replace(part, height_source="default")])
    assert mixed.height_sources == {"height": 0, "building:levels": 1, "estimate": 0, "default": 2}
    assert sum(mixed.height_sources.values()) == mixed.building_count

    known = [*tagged_grid(MIN_KNOWN_HEIGHTS), building("new", 60, 60, 10)]
    estimated = city(*known, estimate_heights=True).height_sources
    assert (estimated["estimate"], estimated["default"]) == (1, 0)
