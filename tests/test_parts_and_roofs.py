"""Building parts, roof shapes, piers and bridges, and repeated downloads."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from skyline_3d.cli import main
from skyline_3d.core import osm
from skyline_3d.core.export import export_mesh, inspect_mesh
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.mesh_horizon import build_horizon_mesh, horizon_profile
from skyline_3d.core.normalize import NormalizationResult, normalize_buildings
from skyline_3d.core.osm import OverpassError, RawBuilding, RawFeature, parse_overpass_map_data
from skyline_3d.core.pipeline import BuildResult
from skyline_3d.core.roofs import ROOF_SHAPES, build_roof, parse_direction, resolve_roof_height_m

LAT, LON = 38.42, 27.14
KX = 111_320 * math.cos(math.radians(LAT))
KY = 110_950
Ring = list[tuple[float, float]]
# An L-shape with a slanted wing: concave and without parallel sides.
IRREGULAR = [(-40, -30), (45, -25), (40, 5), (5, 8), (10, 40), (-35, 35), (-40, -30)]
FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"


def ring(points: list[tuple[float, float]]) -> Ring:
    """Convert meters from the center into (lon, lat)."""
    return [(LON + x / KX, LAT + y / KY) for x, y in points]


def rect(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return ring([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])


def building(name: str, outline: Ring, **tags: str) -> RawBuilding:
    named = {key.replace("__", ":"): value for key, value in tags.items()}
    return RawBuilding(f"way/{name}", [outline], [], named)


def city(buildings: list[RawBuilding], **options: object) -> NormalizationResult:
    settings = {"lat": LAT, "lon": LON, "radius_m": 100.0, "width_mm": 100.0, **options}
    return normalize_buildings(buildings, **settings)  # type: ignore[arg-type]


# --- Building parts ---


def test_parts_replace_the_outline_block() -> None:
    outline = building("1", rect(-40, -40, 40, 40), height="60")
    podium = building("2", rect(-40, -40, 40, 0), height="10")
    tower = building("3", rect(-10, 0, 10, 40), height="60", min_height="10")
    result = city([outline], part_features=[podium, tower])

    heights = {b.osm_id: b.height_m for b in result.buildings}
    # The gap next to the tower takes the lowest part height instead of the full 60 m.
    assert heights == {"way/1": 10.0, "way/2": 10.0, "way/3": 60.0}
    assert result.building_count == 1
    mesh = build_blocks_mesh(result)
    assert mesh.is_watertight
    # Tower 20 x 40 m, everything else 10 m, at 0.5 mm per meter.
    expected = 100 * 100 * 2.5 + 10 * 20 * 30 + (40 * 40 - 10 * 20) * 5
    assert mesh.volume == pytest.approx(expected, rel=0.002)


def test_a_small_part_keeps_the_rest_of_the_building() -> None:
    church = building("1", rect(-40, -20, 40, 20), height="20")
    porch = building("2", rect(30, -10, 40, 10), height="4")
    result = city([church], part_features=[porch])
    areas = {b.osm_id: (b.height_m, b.geometry.area) for b in result.buildings}
    assert areas["way/2"] == (4.0, pytest.approx(5 * 10, rel=0.01))
    assert areas["way/1"] == (20.0, pytest.approx(40 * 20 - 50, rel=0.01))


def test_part_without_height_uses_the_building_height() -> None:
    outline = building("1", rect(-40, -40, 40, 40), building__levels="10")
    part = building("2", rect(-40, -40, 40, 40))
    (only,) = city([outline], part_features=[part]).buildings
    assert (only.osm_id, only.height_m, only.height_source) == ("way/2", 32.0, "building:levels")


def test_parts_without_an_outline_are_kept() -> None:
    result = city([], part_features=[building("2", rect(-20, -20, 20, 20), height="12")])
    assert [b.height_m for b in result.buildings] == [12.0]
    assert result.building_count == 1


def test_parser_separates_parts_from_outlines() -> None:
    square = [{"lon": lon, "lat": lat} for lon, lat in rect(-20, -20, 20, 20)]
    payload = {
        "osm3s": {"timestamp_osm_base": "2026-12-01T00:00:00Z"},
        "elements": [
            {
                "type": "relation",
                "id": 9,
                "tags": {"type": "building", "building": "yes"},
                "members": [
                    {"type": "way", "ref": 1, "role": "outline", "geometry": square},
                    {"type": "way", "ref": 2, "role": "part", "geometry": square},
                ],
            },
            {"type": "way", "id": 1, "tags": {"building": "yes"}, "geometry": square},
            {"type": "way", "id": 2, "tags": {"building:part": "yes"}, "geometry": square},
            {"type": "way", "id": 3, "tags": {"building:part": "no"}, "geometry": square},
            {"type": "way", "id": 4, "tags": {"man_made": "pier"}, "geometry": square[:2]},
            {"type": "way", "id": 5, "tags": {"man_made": "bridge"}, "geometry": square},
        ],
    }
    data = parse_overpass_map_data(payload)
    assert [(b.osm_id, len(b.outer_rings)) for b in data.buildings] == [("relation/9", 1)]
    assert [p.osm_id for p in data.parts] == ["way/2"]
    assert [d.osm_id for d in data.decks] == ["way/4", "way/5"]
    assert data.timestamp == "2026-12-01T00:00:00Z"


# --- Roofs ---


@pytest.mark.parametrize("shape", ROOF_SHAPES)
def test_roof_on_irregular_footprint_is_watertight(shape: str, tmp_path: Path) -> None:
    def build(**tags: str) -> NormalizationResult:
        return city([building("1", ring(IRREGULAR), height="40", **tags)])

    flat = build_blocks_mesh(build())
    result = build(roof__shape=shape, roof__height="20")
    mesh = build_blocks_mesh(result)
    assert mesh.is_watertight
    assert 0.0 < mesh.volume < flat.volume
    # Walls end at 20 m, so at least that part of the block remains.
    footprint = result.buildings[0].geometry.area
    assert flat.volume - mesh.volume < footprint * 10.0
    assert mesh.bounds[1][2] <= 2.5 + 20.0 + 1e-6

    for name, layer in build_blocks_layers(result).items():
        assert layer.is_watertight, name
        assert layer.volume > 0.0, name
    export_mesh(build_horizon_mesh(result), tmp_path / "h.stl")
    assert inspect_mesh(tmp_path / "h.stl").is_watertight


@pytest.mark.parametrize("shape", ["mansard", "flat", "onion", ""])
def test_unknown_roofs_stay_flat(shape: str) -> None:
    (only,) = city([building("1", rect(-20, -20, 20, 20), roof__shape=shape)]).buildings
    assert only.roof is None


def test_gabled_roof_volume_and_silhouette() -> None:
    result = city(
        [
            building(
                "1", rect(-40, -20, 40, 20), height="30", roof__shape="gabled", roof__height="20"
            )
        ]
    )
    mesh = build_blocks_mesh(result)
    # 40 x 20 mm footprint, 5 mm walls and a 10 mm gable.
    assert mesh.volume - 100 * 100 * 2.5 == pytest.approx(40 * 20 * (5 + 10 / 2), rel=0.01)
    # Seen along the ridge the gable is a triangle, seen from the side it is a rectangle.
    front = horizon_profile(result, bearing_deg=90.0, base_mm=2.5).area - 100 * 2.5
    side = horizon_profile(result, bearing_deg=0.0, base_mm=2.5).area - 100 * 2.5
    assert front == pytest.approx(20 * 5 + 20 * 10 / 2, rel=0.02)
    assert side == pytest.approx(40 * 15, rel=0.02)


def test_levels_exclude_the_roof_but_height_includes_it() -> None:
    tags = {"roof__shape": "gabled", "roof__height": "5"}
    by_levels, by_height = city(
        [
            building("1", rect(-50, -20, -10, 20), building__levels="5", **tags),
            building("2", rect(10, -20, 50, 20), height="15", **tags),
        ]
    ).buildings
    assert (by_levels.height_m, by_height.height_m) == (21.0, 15.0)


def _ridge_direction(points: tuple[tuple[float, float, float], ...]) -> tuple[float, float]:
    (x0, y0, _), (x1, y1, _) = [p for p in points if p[2] > 0.0]
    return abs(x1 - x0), abs(y1 - y0)


def test_roof_direction_and_orientation_turn_the_roof() -> None:
    from shapely.geometry import box

    footprint = box(0, 0, 20, 10)
    along = _ridge_direction(build_roof({}, "gabled", footprint, 3.0).points)
    assert along[0] > 19.0 and along[1] < 0.01
    for tags in ({"roof:orientation": "across"}, {"roof:direction": "E"}):
        turned = _ridge_direction(build_roof(tags, "gabled", footprint, 3.0).points)
        assert turned[0] < 0.01 and turned[1] > 9.0
    # A skillion roof facing south is high in the north.
    points = build_roof({"roof:direction": "180"}, "skillion", footprint, 3.0).points
    assert min(y for _, y, z in points if z == 3.0) > max(y for _, y, z in points if z == 0.0)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("NW", 315.0), ("90°", 90.0), ("-90", 270.0), ("up", None), ("nan", None), (None, None)],
)
def test_parse_direction(value: str | None, expected: float | None) -> None:
    assert parse_direction(value) == expected


@pytest.mark.parametrize(
    ("tags", "shape", "expected"),
    [
        ({"roof:height": "4", "roof:levels": "3"}, "gabled", 4.0),
        ({"roof:levels": "2"}, "gabled", 6.4),
        ({"roof:angle": "45"}, "gabled", 5.0),
        ({"roof:angle": "45"}, "skillion", 10.0),
        ({"roof:height": "abc", "roof:levels": "x", "roof:angle": "89"}, "gabled", 3.0),
        ({}, "dome", 5.0),
    ],
)
def test_roof_height_priority(tags: dict[str, str], shape: str, expected: float) -> None:
    def parse(value: str) -> float | None:
        return float(value) if value.isdigit() else None

    height = resolve_roof_height_m(
        tags, shape, span_m=10.0, walls_m=30.0, level_height_m=3.2, parse_length=parse
    )
    assert height == pytest.approx(expected)


# --- Piers and bridges ---


def test_piers_and_bridges_cross_water() -> None:
    def feature(layer: str, line: Ring, **tags: str) -> RawFeature:
        return RawFeature("way/1", layer, [line], [], tags)

    lake = feature("water", rect(-90, -50, 90, 50))
    house = building("h", rect(-90, 70, -70, 90))
    pier = feature("decks", ring([(-60, 60), (-60, 0)]), width="10")
    jetty = feature("decks", rect(-20, -20, 0, 0))
    bridge = feature("roads", ring([(50, -90), (50, 90)]), highway="residential", bridge="yes")
    options = {"water_features": [lake], "road_features": [bridge]}

    plain = city([house], water_features=[lake])
    crossed = city([house], **options, deck_features=[pier, jetty])
    assert plain.water is not None and crossed.water is not None
    # In print units: pier 5 x 25, jetty 10 x 10, and the bridge with its two edges.
    road_mm = 5.5 * 0.5 + 0.8
    expected = 5 * 25 + 10 * 10 + road_mm * 50
    assert plain.water.area - crossed.water.area == pytest.approx(expected, rel=0.01)
    assert build_blocks_mesh(crossed).is_watertight
    assert all(mesh.is_watertight for mesh in build_blocks_layers(crossed).values())


# --- Downloads ---


@pytest.fixture
def overpass(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    """Replace the network with a list of replies and record the servers that were asked."""

    def install(*replies: object) -> list[str]:
        queue, asked = list(replies), []

        def post(query: str, endpoint: str, timeout: float) -> object:
            asked.append(endpoint)
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(osm, "_post_overpass", post)
        monkeypatch.setattr(osm.time, "sleep", lambda seconds: None)
        return asked

    return install


BUSY = osm.OverpassUnavailableError("busy")
FULL = {"elements": [{"type": "node", "id": 1}]}
PARTIAL = {"elements": [{"type": "node", "id": 1}], "remark": "timed out"}
EMPTY = {"elements": [], "remark": "timed out"}


def test_download_retries_and_falls_back(overpass: Callable[..., list[str]]) -> None:
    asked = overpass(BUSY, PARTIAL, FULL)
    assert osm._download("q", osm.DEFAULT_OVERPASS_URL, 1.0) is FULL
    assert asked == [osm.DEFAULT_OVERPASS_URL] * 2 + [osm.FALLBACK_OVERPASS_URL]


def test_download_keeps_the_best_partial_reply(overpass: Callable[..., list[str]]) -> None:
    overpass(EMPTY, PARTIAL, BUSY)
    assert osm._download("q", osm.DEFAULT_OVERPASS_URL, 1.0) is PARTIAL


def test_download_gives_up_with_the_last_error(overpass: Callable[..., list[str]]) -> None:
    asked = overpass(BUSY, BUSY)
    with pytest.raises(OverpassError, match="busy"):
        osm._download("q", "https://example.test", 1.0)
    assert asked == ["https://example.test"] * 2


def test_a_rejected_query_is_not_repeated(overpass: Callable[..., list[str]]) -> None:
    asked = overpass(OverpassError("HTTP error 400"))
    with pytest.raises(OverpassError, match="400"):
        osm._download("q", osm.DEFAULT_OVERPASS_URL, 1.0)
    assert len(asked) == 1


def test_map_data_age(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)

    def age(timestamp: str | None) -> int | None:
        return BuildResult(None, None, timestamp).map_age_days(now)  # type: ignore[arg-type]

    assert age("2026-12-20T00:00:00Z") == 10
    assert age("2027-01-20T00:00:00Z") == 0
    assert age("2026-12-20T00:00:00") == 10
    assert age(None) is None
    assert age("unknown") is None

    old = tmp_path / "old.json"
    text = FIXTURE.read_text(encoding="utf-8").strip()
    old.write_text(
        '{"osm3s": {"timestamp_osm_base": "2020-01-01T00:00:00Z"},' + text[1:], encoding="utf-8"
    )
    command = ["build", "--lat", "38.4237", "--lon", "27.1428", "--radius", "200"]
    assert main([*command, "--input-osm", str(old), "--out", str(tmp_path / "a.stl")]) == 0
    assert "days old. Use --no-cache" in capsys.readouterr().out


# --- Overlaps, clipping and inheritance ---


def test_part_does_not_add_its_roof_to_an_inherited_height() -> None:
    roof = {"roof__shape": "gabled", "roof__height": "5"}
    outline = building("1", rect(-40, -40, 40, 40), building__levels="5", **roof)
    part = building("2", rect(-40, -40, 40, 40), **roof)
    (only,) = city([outline], part_features=[part]).buildings
    assert (only.osm_id, only.height_m) == ("way/2", 21.0)


def test_building_below_a_taller_roof_slope_stays_visible() -> None:
    gabled = building(
        "1", rect(-40, -20, 40, 20), height="30", roof__shape="gabled", roof__height="20"
    )
    flat = building("2", rect(-40, -20, 40, 20), height="20")
    mesh = build_blocks_mesh(city([gabled, flat]))
    assert mesh.is_watertight
    # Flat up to 10 mm, then the upper half of the gable: a 10 x 5 mm triangle.
    expected = 40 * 20 * 10 + 40 * 10 * 5 / 2
    assert mesh.volume - 100 * 100 * 2.5 == pytest.approx(expected, rel=0.01)


def test_horizon_ignores_the_roof_outside_the_plate() -> None:
    # The ridge runs along y = 120 m, which is 20 m past the northern edge.
    gabled = building(
        "1", rect(-60, 80, 60, 160), height="60", roof__shape="gabled", roof__height="40"
    )
    result = city([gabled])
    top = horizon_profile(result, bearing_deg=0.0, base_mm=2.5).bounds[3]
    assert top == pytest.approx(build_blocks_mesh(result).bounds[1][2], abs=0.01)
    assert top == pytest.approx(2.5 + 10 + 10, abs=0.1)
    for bearing in (0.0, 37.0, 90.0, 215.0):
        assert build_horizon_mesh(result, bearing_deg=bearing).is_watertight


def test_parts_survive_an_outline_that_is_too_narrow() -> None:
    outline = building("1", rect(-0.7, -20, 0.7, 20), height="20")
    part = building("2", rect(-1.0, -20, 1.0, 20))
    result = city([outline], part_features=[part])
    assert [(b.osm_id, b.height_m) for b in result.buildings] == [("way/2", 20.0)]
    assert (result.building_count, result.filtered_count) == (1, 0)


def test_crossing_ridges_of_equal_height_are_watertight(tmp_path: Path) -> None:
    roof = {"height": "30", "roof__shape": "gabled", "roof__height": "10"}
    nave = building("1", ring([(-40, -12), (38, -9), (37, 13), (-41, 10), (-40, -12)]), **roof)
    transept = building("2", ring([(-9, -40), (11, -38), (9, 41), (-11, 39), (-9, -40)]), **roof)
    result = city([nave, transept])
    export_mesh(build_blocks_mesh(result), tmp_path / "church.stl")
    assert inspect_mesh(tmp_path / "church.stl").is_watertight
    assert all(mesh.is_watertight for mesh in build_blocks_layers(result).values())
