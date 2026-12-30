"""Tunnels, pedestrian streets, squares, rails and the saved map data."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from shapely.geometry import Point

from skyline_3d import cli
from skyline_3d.core import DataFile, build_model, osm, pipeline, places, terrain
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.normalize import NormalizationResult, normalize_buildings

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428
KX, KY = 111_320.0 * math.cos(math.radians(LAT)), 110_950.0


def _points(*xy: tuple[float, float]) -> list[dict[str, float]]:
    return [{"lat": LAT + y / KY, "lon": LON + x / KX} for x, y in xy]


def _box(x: float, y: float, w: float, h: float) -> list[dict[str, float]]:
    return _points((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))


def _way(number: int, points: list[dict[str, float]], **tags: str) -> dict[str, Any]:
    named = {key.replace("__", ":"): value for key, value in tags.items()}
    return {"type": "way", "id": number, "geometry": points, "tags": named}


HOUSE = _way(1, _box(-150, -150, 20, 20), building="yes")


def _city(*elements: dict[str, Any]) -> NormalizationResult:
    data = osm.parse_overpass_map_data({"elements": [HOUSE, *elements]})
    return normalize_buildings(
        data.buildings,
        lat=LAT,
        lon=LON,
        radius_m=200.0,
        width_mm=160.0,
        water_features=data.water,
        park_features=data.parks,
        road_features=data.roads,
        deck_features=data.decks,
    )


def _covers(layer: Any, x: float, y: float) -> bool:
    """Tell whether a layer covers a point given in meters from the center."""
    return layer is not None and layer.contains(Point(80.0 + x * 0.4, 80.0 + y * 0.4))


def _assert_solid(city: NormalizationResult) -> None:
    layers = build_blocks_layers(city, base_mm=2.5)
    for mesh in (build_blocks_mesh(city, base_mm=2.5), *layers.values()):
        merged = mesh.copy()
        merged.merge_vertices()
        assert merged.is_watertight
        assert merged.volume > 0.0


# --- Streets and rails ---


def test_query_asks_for_streets_squares_and_rails_only_with_layers() -> None:
    query = osm.build_overpass_query(LAT, LON, 200.0, include_layers=True)
    assert "|living_street|pedestrian)$" in query
    assert 'relation["highway"="pedestrian"]' in query
    assert 'way["railway"~"^(rail|' in query
    assert "railway" not in osm.build_overpass_query(LAT, LON, 200.0)


@pytest.mark.parametrize(
    ("tags", "on_surface"),
    [
        ({"highway": "primary"}, True),
        ({"highway": "primary", "tunnel": "yes"}, False),
        ({"highway": "primary", "tunnel": "no"}, True),
        ({"highway": "primary", "bridge": "yes", "layer": "1"}, True),
        ({"highway": "residential", "tunnel": "building_passage"}, True),
        ({"highway": "pedestrian"}, True),
        ({"highway": "living_street"}, True),
        ({"highway": "footway"}, False),
        ({"railway": "tram"}, True),
        ({"railway": "rail", "tunnel": "yes"}, False),
        ({"railway": "subway", "location": "underground"}, False),
        ({"railway": "abandoned"}, False),
        ({"railway": "platform"}, False),
    ],
)
def test_only_surface_streets_and_rails_are_drawn(tags: dict[str, str], on_surface: bool) -> None:
    city = _city(_way(2, _points((-300, 50), (300, 50)), **tags))
    assert _covers(city.roads, 0, 50) is on_surface


def test_parallel_tracks_merge_and_distant_ones_do_not() -> None:
    def tracks(gap: float) -> NormalizationResult:
        lines = [_points((-300, y), (300, y)) for y in (0.0, gap)]
        return _city(*(_way(2 + i, line, railway="rail") for i, line in enumerate(lines)))

    near, far = tracks(3.8), tracks(12.0)
    assert near.roads is not None and near.roads.geom_type == "Polygon"
    assert _covers(near.roads, 0, 1.9)
    assert far.roads is not None and far.roads.geom_type == "MultiPolygon"
    assert not _covers(far.roads, 0, 6.0)
    _assert_solid(near)


def test_a_square_keeps_its_buildings_fountain_and_lawn() -> None:
    city = _city(
        _way(2, _box(-60, -60, 120, 120), highway="pedestrian", area="yes"),
        _way(3, _box(-50, -50, 20, 20), building="yes"),
        _way(4, _box(10, -50, 30, 30), natural="water"),
        _way(5, _box(10, 10, 30, 30), landuse="grass"),
    )
    assert _covers(city.roads, 0, 0)
    for x, y in ((-40, -40), (25, -35), (25, 25)):
        assert not _covers(city.roads, x, y)
    assert _covers(city.water, 25, -35)
    assert _covers(city.parks, 25, 25)
    assert any(_covers(b.geometry, -40, -40) for b in city.buildings)
    _assert_solid(city)


def test_a_square_inside_a_park_stays_visible() -> None:
    city = _city(
        _way(2, _box(-20, -20, 40, 40), highway="pedestrian", area="yes"),
        _way(3, _box(-100, -100, 200, 200), leisure="park"),
    )
    assert _covers(city.roads, 0, 0)
    assert not _covers(city.parks, 0, 0)
    assert _covers(city.parks, 60, 60)


def test_a_closed_pedestrian_street_is_a_loop_and_a_relation_is_an_area() -> None:
    ring = _box(-60, -60, 120, 120)
    loop = _city(_way(2, ring, highway="pedestrian"))
    assert _covers(loop.roads, -60, 0)
    assert not _covers(loop.roads, 0, 0)

    members = [
        {"type": "way", "role": "outer", "geometry": ring},
        {"type": "way", "role": "inner", "geometry": _box(-20, -20, 40, 40)},
    ]
    tags = {"type": "multipolygon", "highway": "pedestrian"}
    area = _city({"type": "relation", "id": 9, "members": members, "tags": tags})
    assert _covers(area.roads, -40, 0)
    assert not _covers(area.roads, 0, 0)

    # The outer way often repeats the tags. A street along the edge is a feature of its own.
    members[0]["ref"] = 5
    relation = {"type": "relation", "id": 9, "members": members, "tags": tags}
    repeated = _city(relation, _way(5, ring, highway="pedestrian", area="yes"))
    assert repeated.roads.equals(area.roads)
    edge = _city(relation, _way(5, ring, highway="residential"))
    assert _covers(edge.roads, -61.5, 0)
    assert not _covers(edge.roads, 0, 0)


@pytest.mark.parametrize("area", [False, True])
def test_a_pedestrian_bridge_crosses_the_water(area: bool) -> None:
    points = _box(-10, -150, 20, 300) if area else _points((0, -150), (0, 150))
    tags = {"area": "yes"} if area else {}
    city = _city(
        _way(2, _box(-150, -50, 300, 100), natural="water"),
        _way(3, points, highway="pedestrian", bridge="yes", **tags),
    )
    assert _covers(city.roads, 0, 0)
    assert _covers(city.water, 80, 0)
    assert not _covers(city.water, 0, 0)
    _assert_solid(city)


def test_stepped_ground_keeps_away_from_the_levels() -> None:
    side = terrain._sample_points(LAT, LON, 200.0)[2]
    x, y = np.meshgrid(np.arange(side), np.arange(side))
    saddle = 40.0 + 0.4 * (x - side // 2) * (y - side // 2)
    ground = terrain.build_ground(
        saddle, radius_m=200.0, width_mm=160.0, style="steps", step_mm=0.4
    )
    assert ground is not None
    steps = ground.heights / 0.4
    distance = np.abs(steps - np.round(steps))[np.round(steps) > 0]
    assert distance.min() >= terrain.STEP_MARGIN - 1e-9


# --- Saved data ---


def _no_network(*args: object, **kwargs: object) -> Any:
    pytest.fail("The network was used.")


def _served(monkeypatch: pytest.MonkeyPatch, **extra: Any) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8")) | extra
    monkeypatch.setattr(osm, "_post_overpass", lambda *args, **kwargs: payload)
    side = terrain._sample_points(LAT, LON, 200.0)[2]
    hill = np.add.outer(np.arange(side), np.arange(side)) * 1.1
    monkeypatch.setattr(pipeline, "fetch_elevation", lambda *args, **kwargs: hill)


def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(osm, "_post_overpass", _no_network)
    monkeypatch.setattr(pipeline, "fetch_elevation", _no_network)
    monkeypatch.setattr(places, "_request", _no_network)


def test_saved_data_builds_the_same_model_without_a_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "maps" / "konak.json"
    first, second = tmp_path / "a.stl", tmp_path / "b.stl"
    options: dict[str, Any] = {"radius_m": 200.0, "terrain": True, "data": data}
    _served(monkeypatch)
    build_model(LAT, LON, first, cache_dir=tmp_path / "one", **options)
    _offline(monkeypatch)
    build_model(LAT, LON, second, cache_dir=tmp_path / "two", **options)
    assert first.read_bytes() == second.read_bytes()
    # Layers can be switched on later, because the file always holds them.
    build_model(LAT, LON, tmp_path / "c.3mf", layers=True, **options)


def test_data_of_another_area_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "konak.json"
    _served(monkeypatch)
    options: dict[str, Any] = {"data": data, "cache_dir": tmp_path / "cache"}
    build_model(LAT, LON, tmp_path / "a.stl", radius_m=200.0, **options)
    before = data.read_bytes()
    with pytest.raises(ValueError, match="another area"):
        build_model(LAT, LON, tmp_path / "b.stl", radius_m=300.0, **options)
    assert data.read_bytes() == before


@pytest.mark.parametrize("content", ["{broken", '{"type": "Polygon"}', "[1]"])
def test_a_file_of_another_kind_is_never_replaced(content: str, tmp_path: Path) -> None:
    path = tmp_path / "area.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        DataFile(path)
    assert path.read_text(encoding="utf-8") == content


def test_partial_data_and_dry_runs_are_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "konak.json"
    options: dict[str, Any] = {"radius_m": 200.0, "data": data, "cache_dir": tmp_path / "cache"}
    monkeypatch.setattr(osm.time, "sleep", lambda seconds: None)
    _served(monkeypatch)
    build_model(LAT, LON, tmp_path / "a.stl", dry_run=True, **options)
    assert not data.exists()
    _served(monkeypatch, remark="runtime error: Query timed out")
    build_model(LAT, LON, tmp_path / "a.stl", **options | {"use_cache": False})
    assert not data.exists()


@pytest.mark.parametrize("option", ["place", "area-name"])
def test_a_recipe_with_a_place_name_works_offline(
    option: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ring = [[p["lon"], p["lat"]] for p in _box(-200, -200, 400, 400)]
    match = {
        "display_name": "Konak, İzmir",
        "lat": str(LAT),
        "lon": str(LON),
        "osm_type": "relation",
        "osm_id": 7,
        "geojson": {"type": "Polygon", "coordinates": [ring]},
        "boundingbox": [LAT - 0.0018, LAT + 0.0018, LON - 0.0023, LON + 0.0023],
    }
    recipe = tmp_path / "konak.toml"
    size = "radius = 200\n" if option == "place" else ""
    recipe.write_text(
        f'{option} = "Konak"\n{size}data = "konak.json"\nout = "k.stl"\n'
        f'cache-dir = "{(tmp_path / "cache").as_posix()}"\n',
        encoding="utf-8",
    )
    _served(monkeypatch)
    monkeypatch.setattr(places, "_request", lambda *args: json.dumps([match]).encode())
    assert cli.main(["build", "--config", str(recipe)]) == 0
    first = (tmp_path / "k.stl").read_bytes()
    _offline(monkeypatch)
    again = ["build", "--config", str(recipe), "--cache-dir", str(tmp_path / "empty")]
    assert cli.main(again) == 0
    assert (tmp_path / "k.stl").read_bytes() == first
    assert "Konak, İzmir" in capsys.readouterr().out


def test_old_saved_data_says_how_to_refresh_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _served(monkeypatch, osm3s={"timestamp_osm_base": "2020-01-01T00:00:00Z"})
    data = tmp_path / "konak.json"
    flags = ["--lat", str(LAT), "--lon", str(LON), "--radius", "200", "--out"]
    flags += [str(tmp_path / "k.stl"), "--data", str(data), "--cache-dir", str(tmp_path / "c")]
    assert cli.main(["build", *flags]) == 0
    assert f"Delete {data} and use --no-cache for fresh data" in capsys.readouterr().out


@pytest.mark.parametrize("option", ["place", "area-name"])
def test_a_refused_name_leaves_the_saved_data_as_it_is(
    option: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "konak.json"
    common = ["--data", str(data), "--cache-dir", str(tmp_path / "c")]
    flags = [*common, "--radius", "200", "--out", str(tmp_path / "k.stl")]
    _served(monkeypatch)
    assert cli.main(["build", "--lat", str(LAT), "--lon", str(LON), *flags]) == 0
    before = data.read_bytes()

    ring = [[1.0, 1.0], [1.004, 1.0], [1.004, 1.004], [1.0, 1.004], [1.0, 1.0]]
    match = {
        "display_name": "Elsewhere",
        "lat": "1.002",
        "lon": "1.002",
        "osm_type": "relation",
        "osm_id": 8,
        "geojson": {"type": "Polygon", "coordinates": [ring]},
        "boundingbox": ["1.0", "1.004", "1.0", "1.004"],
    }
    monkeypatch.setattr(places, "_request", lambda *args: json.dumps([match]).encode())
    wrong = flags if option == "place" else [*common, "--out", str(tmp_path / "k.stl")]
    assert cli.main(["build", f"--{option}", "Elsewhere", *wrong]) == 1
    assert "another area" in capsys.readouterr().err
    assert data.read_bytes() == before


# --- Platforms ---


def test_sample_model_has_the_same_measurements_on_every_platform(tmp_path: Path) -> None:
    result = build_model(
        LAT,
        LON,
        tmp_path / "sample.3mf",
        radius_m=200.0,
        input_osm=FIXTURE,
        layers=True,
        frame_mm=5.0,
        label="Konak",
    )
    report = result.report
    assert report.volume_mm3 == pytest.approx(83310.64, abs=0.01)
    assert report.extents_mm == pytest.approx((170.0, 170.0, 12.1), abs=0.001)
    assert (report.triangle_count, report.vertex_count) == (1996, 1010)


def test_letters_outside_the_console_encoding_are_replaced(tmp_path: Path) -> None:
    code = "import sys; from skyline_3d.cli import main; sys.exit(main(sys.argv[1:]))"
    done = subprocess.run(
        [sys.executable, "-c", code, "inspect", str(tmp_path / "İzmir.stl")],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )
    assert done.returncode == 1
    assert b"zmir.stl" in done.stderr and b"Traceback" not in done.stderr
