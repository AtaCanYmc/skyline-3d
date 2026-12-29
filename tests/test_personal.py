"""Place names, routes, highlighted buildings and rotation."""

from __future__ import annotations

import json
import math
import urllib.error
from pathlib import Path

import numpy as np
import pytest
import trimesh
from pyproj import Transformer
from shapely.geometry import Point

from skyline_3d.cli import main
from skyline_3d.core import build_model, find_place, osm, places, terrain
from skyline_3d.core.export import read_parts, validate_mesh
from skyline_3d.core.mesh_blocks import (
    SEAMS_MM,
    _build_layers,
    _build_mesh,
    _survives_file_roundtrip,
    build_blocks_layers,
    build_blocks_mesh,
)
from skyline_3d.core.normalize import NormalizationError, NormalizationResult, normalize_buildings
from skyline_3d.core.osm import RawBuilding, RawFeature
from skyline_3d.core.places import PlaceError
from skyline_3d.core.plate import PlateStyle
from skyline_3d.core.projection import CityGrid, plate_bounds, utm_epsg_for_wgs84
from skyline_3d.core.route import RouteError, read_gpx

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428
BUILD = ["build", "--lat", str(LAT), "--lon", str(LON), "--radius", "200"]
BUILD += ["--input-osm", str(FIXTURE)]
ANSWER = [
    {
        "display_name": "Galata Kulesi, Istanbul",
        "lat": "41.0256",
        "lon": "28.9742",
        "osm_type": "way",
        "osm_id": 23236783,
    }
]


def at(x: float, y: float) -> tuple[float, float]:
    """Return (lon, lat) of a point in meters from the center."""
    lons, lats = CityGrid(LAT, LON).to_wgs84([x], [y])
    return float(lons[0]), float(lats[0])


def house(osm_id: str, x: float, y: float, size: float = 20.0, **tags: str) -> RawBuilding:
    ring = [(0, 0), (size, 0), (size, size), (0, size), (0, 0)]
    return RawBuilding(osm_id, [[at(x + u, y + v) for u, v in ring]], [], tags)


def city(buildings: list[RawBuilding], **options: object) -> NormalizationResult:
    return normalize_buildings(
        buildings, lat=LAT, lon=LON, radius_m=100.0, width_mm=100.0, **options
    )


def write_gpx(path: Path, points: list[tuple[float, float]], *, version: str = "1/1") -> Path:
    body = "".join(f'<trkpt lat="{lat:.8f}" lon="{lon:.8f}"/>' for lon, lat in points)
    path.write_text(
        f'<gpx xmlns="http://www.topografix.com/GPX/{version}" version="1.1">'
        f"<trk><trkseg>{body}</trkseg></trk></gpx>",
        encoding="utf-8",
    )
    return path


def assert_printable(mesh: trimesh.Trimesh) -> None:
    assert validate_mesh(mesh).is_watertight
    assert mesh.volume > 0.0


# --- Places ---


class FakeServer:
    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        self.urls.append(url)
        return self.answer if isinstance(self.answer, bytes) else json.dumps(self.answer).encode()


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> FakeServer:
    fake = FakeServer(ANSWER)
    monkeypatch.setattr(places, "_request", fake)
    return fake


def test_place_is_looked_up_once(server: FakeServer, tmp_path: Path) -> None:
    place = find_place("  Galata   Tower ", cache_dir=tmp_path)
    assert (place.lat, place.lon, place.osm_id) == (41.0256, 28.9742, "way/23236783")
    assert "q=Galata+Tower&" in server.urls[0]
    assert find_place("Galata Tower", cache_dir=tmp_path) == place
    assert len(server.urls) == 1
    find_place("Galata Tower", cache_dir=tmp_path, use_cache=False)
    # Another server can know other places.
    find_place("Galata Tower", cache_dir=tmp_path, endpoint="http://localhost/search")
    assert len(server.urls) == 3


def test_corrupt_place_cache_is_replaced(server: FakeServer, tmp_path: Path) -> None:
    find_place("Galata Tower", cache_dir=tmp_path)
    [cache_file] = tmp_path.glob("place-*.json")
    for content in ("", "[]", '{"name": "x"}', '{"name":"x","lat":999,"lon":0,"osm_id":""}'):
        cache_file.write_text(content, encoding="utf-8")
        assert find_place("Galata Tower", cache_dir=tmp_path).lat == 41.0256
    assert len(server.urls) == 5


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ([], "No place found for 'Nowhere'"),
        (b"<html>", "unexpected answer"),
        ({"error": "x"}, "unexpected answer"),
        ([{"display_name": "x"}], "unexpected answer"),
        ([{"display_name": "x", "lat": "95", "lon": "0"}], "unexpected answer"),
    ],
)
def test_bad_place_answers(
    server: FakeServer, answer: object, message: str, tmp_path: Path
) -> None:
    server.answer = answer
    with pytest.raises(PlaceError, match=message):
        find_place("Nowhere", cache_dir=tmp_path)
    assert not list(tmp_path.iterdir())


def test_invalid_place_requests(server: FakeServer) -> None:
    with pytest.raises(ValueError, match="empty"):
        find_place("  ")
    with pytest.raises(ValueError, match="Invalid geocoder URL"):
        find_place("Galata", endpoint="file:///etc/hosts")
    assert not server.urls


def test_place_requests_are_spaced_and_fail_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    def refuse(request: object, timeout: float) -> None:
        raise urllib.error.HTTPError("http://x", 429, "Too Many Requests", None, None)

    monkeypatch.setattr(places, "_last_request_s", -math.inf)
    monkeypatch.setattr(places.time, "sleep", waits.append)
    monkeypatch.setattr(places.urllib.request, "urlopen", refuse)
    for _ in range(2):
        with pytest.raises(PlaceError, match="HTTP 429"):
            find_place("Galata", use_cache=False)
    assert waits[0] == 0.0
    assert 0.5 < waits[1] <= places.MIN_INTERVAL_S


def test_cli_shows_the_match_and_builds_there(
    server: FakeServer, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answer = [ANSWER[0] | {"lat": str(LAT), "lon": str(LON)}]
    options = ["--radius", "200", "--input-osm", str(FIXTURE), "--cache-dir", str(tmp_path)]
    out = ["--out", str(tmp_path / "a.stl")]
    assert main(["build", "--place", "Konak", *options, *out]) == 0
    text = capsys.readouterr().out
    assert "Place:      Galata Kulesi, Istanbul" in text
    assert "--lat 38.423700 --lon 27.142800 (way/23236783)" in text
    assert main(["build", "--place", "Konak", "--lat", "1", *options, *out]) == 1
    assert "not both" in capsys.readouterr().err
    assert main(["build", "--lat", "1", *options, *out]) == 1
    assert "--place" in capsys.readouterr().err


# --- Rotation ---


def test_grid_turns_clockwise_and_back() -> None:
    lon, lat = at(0.0, 50.0)
    x, y = CityGrid(LAT, LON, 90.0).from_wgs84([lon], [lat])
    # What was north of the center is now on the right.
    assert (x[0], y[0]) == pytest.approx((50.0, 0.0), abs=1e-6)
    grid = CityGrid(LAT, LON, 33.0)
    assert grid.to_wgs84(*grid.from_wgs84([lon], [lat]))[0][0] == pytest.approx(lon, abs=1e-10)
    with pytest.raises(ValueError, match="Invalid rotation"):
        CityGrid(LAT, LON, math.nan)


def test_grid_matches_utm_without_rotation() -> None:
    to_utm = Transformer.from_crs("EPSG:4326", utm_epsg_for_wgs84(LAT, LON), always_xy=True)
    lon, lat = at(70.0, -20.0)
    x, y = np.subtract(to_utm.transform(lon, lat), to_utm.transform(LON, LAT))
    assert (x, y) == pytest.approx((70.0, -20.0), abs=1e-6)


def test_search_area_covers_a_rotated_plate() -> None:
    straight, turned = plate_bounds(LAT, LON, 200.0), plate_bounds(LAT, LON, 200.0, 45.0)
    assert turned[0] < straight[0] and turned[1] < straight[1]
    assert turned[2] > straight[2] and turned[3] > straight[3]
    assert plate_bounds(LAT, LON, 200.0, 360.0) == straight
    query = osm.build_overpass_query(LAT, LON, 200.0, rotate_deg=45.0)
    assert f"{turned[0]:.6f}" in query
    # Existing cache entries stay valid without rotation.
    assert osm.build_overpass_query(LAT, LON, 200.0) == osm.build_overpass_query(
        LAT, LON, 200.0, rotate_deg=0.0
    )


def test_rotation_moves_buildings_and_keeps_their_size() -> None:
    raw = [house("way/1", 40.0, 40.0)]
    before, after = city(raw).buildings[0], city(raw, rotate_deg=90.0).buildings[0]
    assert before.geometry.centroid.coords[0] == pytest.approx((75.0, 75.0), abs=0.01)
    assert after.geometry.centroid.coords[0] == pytest.approx((75.0, 25.0), abs=0.01)
    assert after.geometry.area == pytest.approx(before.geometry.area, rel=1e-3)


@pytest.mark.parametrize("shape", ["skillion", "gabled", "hipped"])
@pytest.mark.parametrize("direction", ["N", "90", "200"])
def test_roof_direction_turns_with_the_city(shape: str, direction: str) -> None:
    ring = [at(x, y) for x, y in ((-20, -10), (20, -10), (20, 10), (-20, 10), (-20, -10))]
    tags = {"height": "20", "roof:shape": shape, "roof:height": "6", "roof:direction": direction}
    raw = [RawBuilding("way/1", [ring], [], tags)]

    def ridge(rotate_deg: float) -> np.ndarray:
        roof = city(raw, rotate_deg=rotate_deg).buildings[0].roof
        assert roof is not None
        top = max(z for _, _, z in roof.points)
        return np.array(sorted((x - 50.0, y - 50.0) for x, y, z in roof.points if z > top - 0.01))

    for turn in (90.0, 30.0):
        angle = math.radians(turn)
        x, y = ridge(0.0).T
        expected = np.column_stack(
            [x * math.cos(angle) + y * math.sin(angle), y * math.cos(angle) - x * math.sin(angle)]
        )
        distances = np.linalg.norm(ridge(turn)[:, None] - expected[None], axis=2)
        assert distances.min(axis=1).max() < 0.05
        assert distances.min(axis=0).max() < 0.05


def test_elevation_turns_with_the_city(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # The ground rises to the north.
    monkeypatch.setattr(
        terrain, "_read_tile", lambda south, west, lats, lons, timeout: (lats - LAT) * 111_000
    )
    straight = terrain.fetch_elevation(LAT, LON, 300.0, cache_dir=tmp_path)
    turned = terrain.fetch_elevation(LAT, LON, 300.0, rotate_deg=90.0, cache_dir=tmp_path)
    assert straight is not None and turned is not None
    assert straight[-1].mean() > straight[0].mean() + 500.0
    assert turned[:, -1].mean() > turned[:, 0].mean() + 500.0
    # A quarter turn has the same bounds, so the cache has to tell the two apart.
    again = terrain.fetch_elevation(LAT, LON, 300.0, cache_dir=tmp_path)
    assert np.array_equal(again, straight)


# --- Routes ---


@pytest.mark.parametrize("version", ["1/0", "1/1"])
def test_read_gpx_versions(version: str, tmp_path: Path) -> None:
    path = write_gpx(tmp_path / "a.gpx", [(27.0, 38.0), (27.1, 38.1)], version=version)
    assert read_gpx(path) == [[(27.0, 38.0), (27.1, 38.1)]]


def test_read_gpx_routes_without_namespace(tmp_path: Path) -> None:
    path = tmp_path / "a.gpx"
    points = '<rtept lat="1" lon="2"/><rtept lat="3" lon="4"/>'
    path.write_text(f'<gpx><wpt lat="9" lon="9"/><rte>{points}</rte></gpx>', encoding="utf-8")
    assert read_gpx(path) == [[(2.0, 1.0), (4.0, 3.0)]]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not xml", "not valid GPX"),
        ("<gpx/>", "no track or route"),
        ('<gpx><rte><rtept lat="1" lon="2"/></rte></gpx>', "no track or route"),
        ('<gpx><rte><rtept lat="1"/><rtept/></rte></gpx>', "without coordinates"),
        ('<gpx><rte><rtept lat="nan" lon="2"/></rte></gpx>', "outside the world"),
        ('<gpx><rte><rtept lat="91" lon="2"/></rte></gpx>', "outside the world"),
        ('<!DOCTYPE g [<!ENTITY a "b">]><gpx>&a;</gpx>', "document type"),
    ],
)
def test_bad_gpx_files(content: str, message: str, tmp_path: Path) -> None:
    path = tmp_path / "a.gpx"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(RouteError, match=message):
        read_gpx(path)
    path.write_text(content, encoding="utf-16")
    with pytest.raises(RouteError):
        read_gpx(path)


def test_route_is_clipped_and_avoids_buildings_and_parks() -> None:
    park = RawFeature(
        "way/9", "parks", house("way/9", -90.0, -40.0, 80.0).outer_rings, [], {"leisure": "park"}
    )
    result = city(
        [house("way/1", 0.0, -10.0)],
        route_lines=[[at(-500.0, 0.0), at(500.0, 0.0)]],
        park_features=[park],
    )
    assert result.route is not None and result.parks is not None
    west, south, east, north = result.route.bounds
    assert west == pytest.approx(0.0, abs=0.01) and east == pytest.approx(100.0, abs=0.01)
    assert north - south == pytest.approx(1.2, abs=0.02)
    assert not result.route.contains(Point(55.0, 50.0))
    assert result.route.intersection(result.buildings[0].geometry).area < 1e-3
    assert result.route.intersection(result.parks).area < 1e-3


def test_route_that_cannot_be_shown() -> None:
    raw = [house("way/1", 0.0, 0.0)]
    with pytest.raises(NormalizationError, match="does not cross the plate. Its middle is at 10.0"):
        city(raw, route_lines=[[(20.0, 10.0), (20.1, 10.0)]])
    with pytest.raises(NormalizationError, match="covered by buildings"):
        city(raw, route_lines=[[at(8.0, 8.0), at(12.0, 12.0)]])
    with pytest.raises(ValueError, match="Invalid route_mm"):
        city(raw, route_lines=[[at(0.0, 0.0), at(9.0, 9.0)]], route_mm=0.1)


def test_route_stands_above_ground_and_water() -> None:
    lake = RawFeature(
        "way/9", "water", house("way/9", -60.0, -40.0, 50.0).outer_rings, [], {"natural": "water"}
    )
    result = city(
        [house("way/1", 50.0, 50.0, height="20")],
        water_features=[lake],
        route_lines=[[at(-500.0, -20.0), at(0.0, -20.0), at(20.0, -500.0)]],
    )
    solid = build_blocks_mesh(result, base_mm=2.5)
    assert_printable(solid)
    # Also above the lake, whose bed is lower in the single solid.
    cut = trimesh.intersections.mesh_plane(solid, plane_normal=(0, 0, 1), plane_origin=(0, 0, 3))
    assert cut[:, :, 0].min() == pytest.approx(0.0, abs=0.01)
    layers = build_blocks_layers(result, base_mm=2.5)
    assert layers["route"].bounds[:, 2] == pytest.approx([2.5, 3.1], abs=1e-3)
    for mesh in layers.values():
        assert_printable(mesh)


@pytest.mark.parametrize("shape", ["circle", "octagon"])
def test_route_leaves_a_curved_plate_across_water(shape: str) -> None:
    ring = [at(-130, -130), at(130, -130), at(130, 130), at(-130, 130), at(-130, -130)]
    sea = RawFeature("way/9", "water", [ring], [], {"natural": "water"})
    pinched = 0
    for degrees in range(0, 90, 3):
        angle = math.radians(degrees)
        route = [at(0.0, 0.0), at(150.0 * math.cos(angle), 150.0 * math.sin(angle))]
        result = city(
            [house("way/1", -40.0, -40.0)],
            water_features=[sea],
            route_lines=[route],
            shape=shape,
        )
        # Without the retries, which can hide a pinched edge at the rim.
        mesh = _build_mesh(result, base_mm=2.5, style=PlateStyle(), seam_overlap_mm=SEAMS_MM[0])
        pinched += not _survives_file_roundtrip(mesh)
    assert pinched == 0


# --- Highlighted buildings ---


def test_highlight_includes_all_parts_of_a_building() -> None:
    raw = [house("way/1", 0.0, 0.0, 40.0, height="20"), house("way/2", -60.0, -60.0)]
    parts = [house("way/5", 0.0, 0.0, 20.0, height="60")]
    result = city(raw, part_features=parts, highlight=["way/1"])
    assert {b.osm_id for b in result.buildings if b.highlighted} == {"way/1", "way/5"}
    only_part = city(raw, part_features=parts, highlight=["way/5"])
    assert {b.osm_id for b in only_part.buildings if b.highlighted} == {"way/5"}

    plain = build_blocks_layers(city(raw, part_features=parts))
    marked = build_blocks_layers(result)
    assert "highlight" not in plain
    assert marked["highlight"].bounds[1][2] == pytest.approx(plain["buildings"].bounds[1][2])
    total = marked["highlight"].volume + marked["buildings"].volume
    assert total == pytest.approx(plain["buildings"].volume, rel=1e-3)
    for mesh in marked.values():
        assert_printable(mesh)


def test_highlight_shares_a_corner_with_an_overlapping_neighbour() -> None:
    # On terrain, footprints of different buildings may overlap.
    def block(osm_id: str, width: float, depth: float, angle: float, height: str) -> RawBuilding:
        cos, sin = math.cos(angle), math.sin(angle)
        corners = ((0, 0), (-width, 0), (-width, -depth), (0, -depth), (0, 0))
        ring = [at(20 + u * cos - v * sin, 10 + u * sin + v * cos) for u, v in corners]
        return RawBuilding(osm_id, [ring], [], {"height": height})

    pinched = []
    for degrees in range(0, 180, 2):
        angle = math.radians(degrees)
        raw = [block("way/1", 20, 10, angle, "8"), block("way/2", 6, 30, angle, "40")]
        result = city(raw, highlight=["way/1"], uneven_ground=True)
        # Without the retries, which can hide a pinched edge.
        layers = _build_layers(result, base_mm=2.5, style=PlateStyle(), seam_overlap_mm=SEAMS_MM[0])
        assert layers["highlight"].volume > 0.0
        if not all(_survives_file_roundtrip(mesh) for mesh in layers.values()):
            pinched.append(degrees)
    assert not pinched


def test_every_building_can_be_highlighted() -> None:
    layers = build_blocks_layers(city([house("way/1", 0.0, 0.0)], highlight=["way/1"]))
    assert "buildings" not in layers
    assert_printable(layers["highlight"])


@pytest.mark.parametrize("osm_id", ["way/99", "1", ""])
def test_unknown_highlight(osm_id: str) -> None:
    with pytest.raises(NormalizationError, match="is not on the plate"):
        city([house("way/1", 0.0, 0.0)], highlight=[osm_id])


# --- Everything together ---


def test_cli_builds_a_personal_piece(tmp_path: Path) -> None:
    gpx = write_gpx(tmp_path / "run.gpx", [at(-300.0, -120.0), at(0.0, -150.0), at(300.0, -90.0)])
    out = tmp_path / "a.3mf"
    options = ["--layers", "--rotate", "30", "--route", str(gpx), "--route-mm", "2"]
    options += ["--highlight", "way/100", "--highlight", "relation/300"]
    for suffix in ("svg", "png", "html"):
        preview = tmp_path / f"a.{suffix}"
        assert main([*BUILD, *options, "--preview", str(preview), "--out", str(out)]) == 0
    assert "N ↻ 30°" in (tmp_path / "a.svg").read_text(encoding="utf-8")
    parts = read_parts(out)
    assert {"route", "highlight", "buildings", "base"} <= set(parts)
    for mesh in parts.values():
        assert_printable(mesh)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--mode", "horizon", "--rotate", "10"], "--bearing"),
        (["--highlight", "way/100"], "--layers and .3mf"),
        (["--rotate", "nan"], "Invalid rotation"),
        (["--route", "missing.gpx"], "missing.gpx"),
    ],
)
def test_invalid_combinations(
    options: list[str], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*BUILD, *options, "--out", str(tmp_path / "a.stl")]) == 1
    assert message in capsys.readouterr().err


def test_build_model_keeps_the_default_output(tmp_path: Path) -> None:
    options = {"radius_m": 200.0, "input_osm": FIXTURE}
    build_model(LAT, LON, tmp_path / "a.stl", **options)
    build_model(LAT, LON, tmp_path / "b.stl", rotate_deg=360.0, **options)
    assert (tmp_path / "a.stl").read_bytes() == (tmp_path / "b.stl").read_bytes()
