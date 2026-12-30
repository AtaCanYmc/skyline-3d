"""Free plate outlines from GeoJSON files, and the second line, arrow and bar on the frame."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
import trimesh
from shapely.geometry import MultiPolygon, Polygon, box

from skyline_3d.cli import main
from skyline_3d.core import build_model
from skyline_3d.core.area import Area, AreaError, area_outline, read_area
from skyline_3d.core.export import read_parts, validate_mesh
from skyline_3d.core.mesh_blocks import (
    SEAMS_MM,
    _build_layers,
    _build_mesh,
    _survives_file_roundtrip,
    build_blocks_layers,
    build_blocks_mesh,
)
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding
from skyline_3d.core.plate import (
    PlateStyle,
    back_text_geometry,
    city_area,
    keyhole_area,
    keyhole_place,
    label_geometry,
    marks_geometry,
)
from skyline_3d.core.projection import CityGrid
from skyline_3d.core.terrain import build_ground

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428
# A concave outline in meters: a square with a bay on its right side.
BAY = [(-200, -150), (200, -150), (200, -60), (20, 0), (200, 60), (200, 150), (-200, 150)]


def ring(points: list[tuple[float, float]], rotate_deg: float = 0.0) -> list[list[float]]:
    """Return a closed GeoJSON ring from points in meters around the center."""
    closed = [*points, points[0]]
    lons, lats = CityGrid(LAT, LON, rotate_deg).to_wgs84(
        [x for x, _ in closed], [y for _, y in closed]
    )
    return [[float(lon), float(lat)] for lon, lat in zip(lons, lats, strict=True)]


def square(x: float, y: float, half: float) -> list[tuple[float, float]]:
    return [(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)]


def write(path: Path, document: object) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def polygon(*rings: list[list[float]]) -> dict[str, object]:
    return {"type": "Polygon", "coordinates": list(rings)}


def bay_shape(width_mm: float = 160.0) -> Polygon:
    outline = Polygon(BAY)
    return area_outline(Area(LAT, LON, 200.0, outline), width_mm)


def plate(shape: object, **parts: object) -> NormalizationResult:
    """Return a city with one building on a plate."""
    block = NormalizedBuilding("way/1", box(30.0, 60.0, 50.0, 90.0), 8.0, 20.0, "height")
    return NormalizationResult(
        buildings=[block],
        scale_mm_per_m=0.4,
        width_mm=160.0,
        depth_mm=160.0,
        utm_epsg=32635,
        total_input=1,
        missing_height_count=0,
        filtered_count=0,
        shape=shape,
        **parts,
    )


def assert_printable(mesh: trimesh.Trimesh) -> None:
    validate_mesh(mesh)
    assert mesh.is_watertight
    assert mesh.volume > 0.0
    assert _survives_file_roundtrip(mesh)
    np.testing.assert_allclose(mesh.bounds[0], 0.0, atol=2e-3)


# --- Reading an area ------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["Polygon", "Feature", "FeatureCollection", "MultiPolygon"])
def test_read_area_accepts_every_container(kind: str, tmp_path: Path) -> None:
    shape = polygon(ring(BAY))
    documents = {
        "Polygon": shape,
        "Feature": {"type": "Feature", "properties": None, "geometry": shape},
        "FeatureCollection": {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": None},
                {"type": "Feature", "geometry": {"type": "Point", "coordinates": [LON, LAT]}},
                {"type": "Feature", "geometry": shape},
            ],
        },
        "MultiPolygon": {"type": "MultiPolygon", "coordinates": [[ring(BAY)]]},
    }
    area = read_area(write(tmp_path / "a.geojson", documents[kind]))
    assert area.lat == pytest.approx(LAT, abs=1e-5)
    assert area.lon == pytest.approx(LON, abs=1e-5)
    assert area.radius_m == pytest.approx(200.0, abs=0.1)
    assert area.outline_m.area == pytest.approx(Polygon(BAY).area, rel=1e-3)
    assert area.piece_count == 1


def test_read_area_keeps_the_largest_piece_and_fills_holes(tmp_path: Path) -> None:
    pieces = [
        [ring(square(900, 0, 30))],
        [ring(square(0, 0, 100)), ring(square(0, 0, 20))],
    ]
    path = write(tmp_path / "a.json", {"type": "MultiPolygon", "coordinates": pieces})
    area = read_area(path)
    assert area.piece_count == 2
    assert area.lon == pytest.approx(LON, abs=1e-5)
    assert area.outline_m.area == pytest.approx(200.0**2, rel=1e-3)


def test_touching_districts_become_one_area(tmp_path: Path) -> None:
    features = [{"type": "Feature", "geometry": polygon(ring(square(x, 0, 50)))} for x in (-50, 50)]
    area = read_area(
        write(tmp_path / "a.json", {"type": "FeatureCollection", "features": features})
    )
    assert area.piece_count == 1
    assert area.radius_m == pytest.approx(100.0, abs=0.1)


def test_area_turns_with_the_city(tmp_path: Path) -> None:
    path = write(
        tmp_path / "a.json", polygon(ring([(-20, -100), (20, -100), (20, 100), (-20, 100)]))
    )
    west, south, east, north = read_area(path, rotate_deg=90.0).outline_m.bounds
    assert east - west == pytest.approx(200.0, abs=0.2)
    assert north - south == pytest.approx(40.0, abs=0.2)


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ("{", "not valid GeoJSON"),
        ("[1, 2]", "no polygon"),
        ('{"type": "LineString", "coordinates": [[27, 38], [28, 39]]}', "no polygon"),
        ('{"type": "Polygon", "coordinates": []}', "no polygon"),
        ('{"type": "Polygon", "coordinates": [[["a", 1], [2, 3], [4, 5], [6, 7]]]}', "coordinates"),
        ('{"type": "Polygon", "coordinates": [[1, 2, 3, 4]]}', "coordinates"),
        (
            '{"type": "Polygon", "coordinates": [[[500000, 4200000], [500100, 4200000],'
            " [500100, 4200100], [500000, 4200000]]]}",
            "outside the world",
        ),
        ('{"type": "Polygon", "coordinates": [[[27, 38], [28, 38], [27, 38], [27, 38]]]}', "area"),
        (
            '{"type": "Polygon", "coordinates": [[[27, 38], [28, 38], [28, 39], [27, 38]]]}',
            "km wide",
        ),
    ],
)
def test_bad_area_files(document: str, message: str, tmp_path: Path) -> None:
    path = tmp_path / "bad.geojson"
    path.write_text(document, encoding="utf-8")
    with pytest.raises(AreaError, match=message):
        read_area(path)


def test_outline_drops_necks_that_are_too_thin() -> None:
    # Two blocks joined by a neck of 0.4 mm.
    outline = Polygon(square(-60, 0, 40)).union(Polygon(square(70, 0, 30)))
    outline = outline.union(box(-25.0, -0.25, 45.0, 0.25))
    assert isinstance(outline, Polygon)
    cleaned = area_outline(Area(LAT, LON, 100.0, outline), 160.0)
    assert cleaned.area == pytest.approx((80 * 0.8) ** 2, rel=0.01)
    with pytest.raises(AreaError, match="too thin"):
        area_outline(Area(LAT, LON, 100.0, box(-100, -0.5, 100, 0.5)), 160.0)


# --- Meshes with a free outline ---------------------------------------------------------------


@pytest.mark.parametrize("frame_mm", [0.0, 5.0])
def test_free_outline_is_printable(frame_mm: float) -> None:
    shape = bay_shape()
    style = PlateStyle(frame_mm=frame_mm, wall_mount=True, back_text=("© OpenStreetMap", "1:2500"))
    result = plate(shape)
    mesh = build_blocks_mesh(result, base_mm=5.0, style=style)
    assert_printable(mesh)
    # The longer side of the area is the width of the model, plus the frame.
    assert mesh.extents[0] == pytest.approx(160.0 + 2.0 * frame_mm, abs=0.01)
    assert mesh.extents[1] == pytest.approx(120.0 + 2.0 * frame_mm, abs=0.01)
    # The bay stays open, also with a frame around it.
    mouth = (150.0 + frame_mm, 60.0 + frame_mm)
    hits = mesh.triangles[:, :, :2]
    inside = (np.abs(hits - mouth) < 1.0).all(axis=2).any()
    assert not inside
    for part in build_blocks_layers(result, base_mm=5.0, style=style).values():
        validate_mesh(part)


@pytest.mark.parametrize("style_name", ["smooth", "steps"])
def test_free_outline_on_terrain(style_name: str) -> None:
    shape = bay_shape()
    # A slope with a deep valley below the plate, outside the outline.
    y, x = np.mgrid[0:60, 0:60]
    elevation = 100.0 + x * 1.0 - np.where(y < 8, 80.0, 0.0)
    ground = build_ground(
        elevation.astype(float), radius_m=200.0, width_mm=160.0, style=style_name, outline=shape
    )
    whole = build_ground(elevation.astype(float), radius_m=200.0, width_mm=160.0, style=style_name)
    assert ground is not None
    assert whole is not None
    assert ground.relief_mm < whole.relief_mm
    assert ground.range_below(shape)[0] == pytest.approx(0.0, abs=0.01)
    assert_printable(build_blocks_mesh(plate(shape), base_mm=3.0, ground=ground))


@pytest.mark.parametrize("shape", ["circle", "area"])
def test_water_reaches_the_edge_of_a_curved_plate(shape: str) -> None:
    outline = bay_shape() if shape == "area" else shape
    # The corners of the water lie on the rim, where a thin wall used to stay.
    water = MultiPolygon([box(-5.0, 20.0, 170.0, 45.0), box(70.0, 90.0, 90.0, 170.0)])
    result = plate(outline, water=water.intersection(city_area(outline, 160.0)))
    for seam in SEAMS_MM:
        mesh = _build_mesh(result, base_mm=2.5, style=PlateStyle(), seam_overlap_mm=seam)
        assert _survives_file_roundtrip(mesh)
        layers = _build_layers(result, base_mm=2.5, style=PlateStyle(), seam_overlap_mm=seam)
        assert all(_survives_file_roundtrip(layer) for layer in layers.values())
    # Nothing is left standing above the water bed at the edge.
    south = 0.0 if isinstance(outline, str) else outline.bounds[1]
    top = mesh.vertices[mesh.vertices[:, 2] > 2.0] + (0.0, south, 0.0)
    assert not ((top[:, 1] > 21.0) & (top[:, 1] < 44.0) & (top[:, 0] < 5.0)).any()


def test_keyhole_and_credit_stay_inside_the_outline() -> None:
    shape = bay_shape()
    hole = keyhole_area(keyhole_place(shape, 160.0))
    assert shape.contains(hole)
    assert hole.centroid.x == pytest.approx(shape.centroid.x)
    assert hole.centroid.y > shape.centroid.y
    text = back_text_geometry(("© OpenStreetMap", "1:2500"), 160.0, room=shape.difference(hole))
    assert shape.difference(hole).contains(text)


def test_small_outlines_have_no_room() -> None:
    strip = box(0.0, 76.0, 160.0, 84.0)
    with pytest.raises(ValueError, match="no room for a wall mount"):
        keyhole_place(strip, 160.0)
    with pytest.raises(ValueError, match="too small for the engraved credit"):
        back_text_geometry(("© OpenStreetMap contributors",) * 3, 160.0, room=box(0, 0, 12, 12))


# --- Text and marks on the frame ----------------------------------------------------------------


@pytest.mark.parametrize("shape", ["square", "circle", "octagon"])
def test_labels_and_marks_are_printable(shape: str) -> None:
    style = PlateStyle(
        frame_mm=10.0, label="Konak", sublabel="Izmir", north_deg=30.0, bar_mm_per_m=0.4
    )
    result = plate(shape)
    assert_printable(build_blocks_mesh(result, base_mm=2.5, style=style))
    layers = build_blocks_layers(result, base_mm=2.5, style=style)
    for part in layers.values():
        validate_mesh(part)
    # Text on both strips, all of it on the frame.
    label = layers["label"]
    middle = 90.0
    assert label.bounds[0][1] < 10.0
    assert label.bounds[1][1] > 170.0
    assert label.bounds[0].min() > 0.0
    assert label.bounds[1][:2].max() < 180.0
    assert label.bounds[0][0] < middle < label.bounds[1][0]


def test_second_line_is_smaller_and_below() -> None:
    options = {"shape": "square", "width_mm": 160.0}
    one, _ = label_geometry(PlateStyle(frame_mm=10.0, label="II"), **options)
    two, _ = label_geometry(PlateStyle(frame_mm=10.0, label="II", sublabel="II"), **options)
    ys = sorted({round(piece.centroid.y, 1) for piece in two.geoms})
    heights = {round(piece.centroid.y, 1): piece.bounds[3] - piece.bounds[1] for piece in two.geoms}
    assert len(ys) == 2
    assert heights[ys[0]] < heights[ys[1]] < one.bounds[3] - one.bounds[1]


@pytest.mark.parametrize("north_deg", [0.0, 90.0, -45.0, 180.0])
def test_arrow_points_north(north_deg: float) -> None:
    style = PlateStyle(frame_mm=8.0, north_deg=north_deg)
    marks, _ = marks_geometry(style, shape="square", width_mm=160.0)
    arrow = max(marks.geoms, key=lambda piece: piece.centroid.x)
    # The head makes the arrow heavier on the side it points to.
    box_x = (arrow.bounds[0] + arrow.bounds[2]) / 2.0
    box_y = (arrow.bounds[1] + arrow.bounds[3]) / 2.0
    angle = math.degrees(math.atan2(arrow.centroid.x - box_x, arrow.centroid.y - box_y))
    assert (angle - north_deg + 180.0) % 360.0 - 180.0 == pytest.approx(0.0, abs=3.0)


def test_grid_knows_true_north() -> None:
    assert abs(CityGrid(LAT, LON).north_deg) < 2.0
    turned = CityGrid(LAT, LON, 30.0).north_deg - CityGrid(LAT, LON).north_deg
    assert turned == pytest.approx(30.0, abs=0.01)


@pytest.mark.parametrize(("mm_per_m", "meters"), [(0.4, 100.0), (0.16, 200.0), (0.016, 2000.0)])
def test_scale_bar_has_a_round_length(mm_per_m: float, meters: float) -> None:
    style = PlateStyle(frame_mm=8.0, bar_mm_per_m=mm_per_m)
    marks, _ = marks_geometry(style, shape="square", width_mm=160.0)
    bar = max(marks.geoms, key=lambda piece: piece.bounds[2] - piece.bounds[0])
    pen = (min(8.0 - 2.0, 6.0)) / 7.0
    assert bar.bounds[2] - bar.bounds[0] == pytest.approx(meters * mm_per_m + pen, abs=0.4)


@pytest.mark.parametrize(
    ("style", "message"),
    [
        (PlateStyle(north_deg=0.0), "Add --frame"),
        (PlateStyle(bar_mm_per_m=0.4), "Add --frame"),
        (PlateStyle(frame_mm=10.0, sublabel="Izmir"), "Add --label"),
        (PlateStyle(frame_mm=6.0, label="Konak", sublabel="Izmir"), "--frame 9"),
        (PlateStyle(frame_mm=2.0, north_deg=0.0), "--frame 5"),
        (PlateStyle(frame_mm=8.0, bar_mm_per_m=500.0), "scale bar"),
    ],
)
def test_marks_that_do_not_fit(style: PlateStyle, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        build_blocks_mesh(plate("square"), base_mm=2.5, style=style)


def test_text_is_refused_on_a_free_outline() -> None:
    with pytest.raises(ValueError, match="named shape"):
        build_blocks_mesh(
            plate(bay_shape()), base_mm=2.5, style=PlateStyle(frame_mm=8.0, label="Konak")
        )


# --- Interfaces ---------------------------------------------------------------------------------


def test_cli_builds_an_area(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pieces = [[ring(BAY)], [ring(square(600, 0, 20))]]
    path = write(tmp_path / "a.geojson", {"type": "MultiPolygon", "coordinates": pieces})
    out, preview = tmp_path / "a.3mf", tmp_path / "a.svg"
    args = ["build", "--area", str(path), "--input-osm", str(FIXTURE), "--layers", "--frame"]
    assert main([*args, "--out", str(out), "--preview", str(preview)]) == 0
    printed = capsys.readouterr().out
    assert "Area:       400 m across" in printed
    assert "1 smaller piece was left out" in printed
    for part in read_parts(out).values():
        validate_mesh(part)
    assert preview.stat().st_size > 0


def test_cli_writes_the_marks(tmp_path: Path) -> None:
    out = tmp_path / "a.3mf"
    args = ["build", "--lat", str(LAT), "--lon", str(LON), "--radius", "200", "--layers"]
    args += [
        "--input-osm",
        str(FIXTURE),
        "--frame",
        "10",
        "--label",
        "Konak",
        "--sublabel",
        "Izmir",
    ]
    assert main([*args, "--north-arrow", "--scale-bar", "--out", str(out)]) == 0
    assert "label" in read_parts(out)


@pytest.mark.parametrize(
    "extra",
    [
        ["--lat", "38"],
        ["--radius", "300"],
        ["--shape", "circle"],
        ["--place", "Konak"],
        ["--mode", "horizon"],
        ["--frame", "10", "--label", "Konak"],
        ["--frame", "10", "--scale-bar"],
    ],
)
def test_area_conflicts(
    extra: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path / "a.geojson", polygon(ring(BAY)))
    args = ["build", "--area", str(path), "--input-osm", str(FIXTURE)]
    assert main([*args, *extra, "--out", str(tmp_path / "a.stl")]) == 1
    assert "--area" in capsys.readouterr().err


def test_missing_area_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["build", "--area", str(tmp_path / "none.geojson"), "--out", str(tmp_path / "a.stl")]
    assert main(args) == 1
    assert "none.geojson" in capsys.readouterr().err


def test_build_model_needs_a_center(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Set the center"):
        build_model(None, None, tmp_path / "a.stl", input_osm=FIXTURE)
