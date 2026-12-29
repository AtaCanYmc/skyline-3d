"""Tests for UTM projection, height fallback, and 2D polygon cleanup."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon

from skyline_3d.core.geometry import clean_geometry, extract_polygonal
from skyline_3d.core.normalize import (
    NormalizationError,
    normalize_buildings,
    parse_height_meters,
)
from skyline_3d.core.osm import RawBuilding, fetch_buildings
from skyline_3d.core.projection import utm_epsg_for_wgs84

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"


def test_height_fallback_priority() -> None:
    assert parse_height_meters({"height": "24 m", "building:levels": "3"}) == (24.0, "height")
    assert parse_height_meters({"height": "12,5"}) == (pytest.approx(12.5), "height")
    assert parse_height_meters({"height": "10 ft"}) == (pytest.approx(3.048), "height")
    assert parse_height_meters({"height": "20'"}) == (pytest.approx(6.096), "height")
    assert parse_height_meters({"building:levels": "5"}) == (pytest.approx(16.0), "building:levels")
    assert parse_height_meters({"height": "unknown", "building:levels": "4"}) == (
        pytest.approx(12.8),
        "building:levels",
    )
    assert parse_height_meters({"building:levels": "abc"}) == (9.0, "default")
    assert parse_height_meters({}) == (9.0, "default")
    assert parse_height_meters({"height": "-5", "building:levels": "0"}) == (9.0, "default")


def test_utm_epsg_selection() -> None:
    assert utm_epsg_for_wgs84(38.4237, 27.1428) == 32635
    assert utm_epsg_for_wgs84(-33.8688, 151.2093) == 32756
    assert utm_epsg_for_wgs84(0.0, 180.0) == 32660
    assert utm_epsg_for_wgs84(-0.1, -180.0) == 32701


def test_normalize_scales_filters_and_resolves_overlaps() -> None:
    raw = fetch_buildings(38.4237, 27.1428, 200.0, fixture_path=FIXTURE_PATH)
    result = normalize_buildings(
        raw,
        lat=38.4237,
        lon=27.1428,
        radius_m=200.0,
        width_mm=160.0,
        min_wall_mm=0.8,
    )

    assert result.utm_epsg == 32635
    assert result.scale_mm_per_m == pytest.approx(160.0 / 400.0)
    ids = {b.osm_id for b in result.buildings}
    assert "way/104" not in ids
    assert {"way/100", "way/101", "way/102", "relation/300"} <= ids
    assert result.missing_height_count == 1

    by_id = {b.osm_id: b for b in result.buildings}
    overlap_area = by_id["way/100"].geometry.intersection(by_id["way/101"].geometry).area
    assert overlap_area == pytest.approx(0.0, abs=1e-6)


def test_normalize_rejects_invalid_and_non_finite_parameters() -> None:
    raw = fetch_buildings(38.4237, 27.1428, 200.0, fixture_path=FIXTURE_PATH)
    with pytest.raises(ValueError, match="width_mm"):
        normalize_buildings(raw, lat=38.4, lon=27.1, radius_m=200.0, width_mm=math.nan)
    with pytest.raises(ValueError, match="min_wall_mm"):
        normalize_buildings(raw, lat=38.4, lon=27.1, radius_m=200.0, width_mm=100.0, min_wall_mm=-1)
    with pytest.raises(ValueError, match="z_scale"):
        normalize_buildings(raw, lat=38.4, lon=27.1, radius_m=200.0, width_mm=100.0, z_scale=0.0)
    with pytest.raises(ValueError, match="default_height_m"):
        normalize_buildings(
            raw, lat=38.4, lon=27.1, radius_m=200.0, width_mm=100.0, default_height_m=math.inf
        )
    with pytest.raises(ValueError, match="level_height_m"):
        normalize_buildings(
            raw, lat=38.4, lon=27.1, radius_m=200.0, width_mm=100.0, level_height_m=-3.0
        )


def test_normalize_empty_and_all_filtered_fail_loudly() -> None:
    with pytest.raises(NormalizationError, match="No OSM buildings"):
        normalize_buildings([], lat=38.4237, lon=27.1428, radius_m=200.0, width_mm=160.0)

    # Building far outside the clip radius.
    far_bldg = RawBuilding(
        osm_id="way/999",
        outer_rings=[
            [(28.0, 39.0), (28.001, 39.0), (28.001, 39.001), (28.0, 39.001), (28.0, 39.0)]
        ],
        inner_rings=[],
        tags={"building": "yes"},
    )
    with pytest.raises(NormalizationError, match="filtered out"):
        normalize_buildings([far_bldg], lat=38.4237, lon=27.1428, radius_m=200.0, width_mm=160.0)


def test_missing_height_count_excludes_completely_covered_buildings() -> None:
    # Tall building with explicit height completely covers a shorter building using default height.
    ring = [
        (27.1425, 38.4235),
        (27.1430, 38.4235),
        (27.1430, 38.4240),
        (27.1425, 38.4240),
        (27.1425, 38.4235),
    ]
    tall = RawBuilding(osm_id="way/tall", outer_rings=[ring], inner_rings=[], tags={"height": "30"})
    short = RawBuilding(osm_id="way/short", outer_rings=[ring], inner_rings=[], tags={})

    result = normalize_buildings(
        [tall, short],
        lat=38.4237,
        lon=27.1428,
        radius_m=200.0,
        width_mm=160.0,
        min_wall_mm=0.0,
    )
    assert [b.osm_id for b in result.buildings] == ["way/tall"]
    assert result.missing_height_count == 0
    assert result.filtered_count == 1


def test_overlap_sliver_removed_by_min_wall_mm() -> None:
    # Short building extends only ~0.5m (~0.2mm at 160mm/400m) past tall building -> must drop.
    tall_ring = [
        (27.14250, 38.42350),
        (27.14290, 38.42350),
        (27.14290, 38.42390),
        (27.14250, 38.42390),
        (27.14250, 38.42350),
    ]
    short_ring = [
        (27.14250, 38.42350),
        (27.142905, 38.42350),
        (27.142905, 38.42390),
        (27.14250, 38.42390),
        (27.14250, 38.42350),
    ]
    tall = RawBuilding(
        osm_id="way/tall", outer_rings=[tall_ring], inner_rings=[], tags={"height": "30"}
    )
    short = RawBuilding(
        osm_id="way/short", outer_rings=[short_ring], inner_rings=[], tags={"height": "10"}
    )
    result = normalize_buildings(
        [tall, short],
        lat=38.4237,
        lon=27.1428,
        radius_m=200.0,
        width_mm=160.0,
        min_wall_mm=0.8,
    )
    assert [b.osm_id for b in result.buildings] == ["way/tall"]


def test_self_intersecting_bowtie_and_geometry_collection_cleanup() -> None:
    bowtie = Polygon([(0, 0), (10, 10), (10, 0), (0, 10), (0, 0)])
    cleaned = clean_geometry(bowtie)
    assert cleaned is not None
    assert cleaned.is_valid
    assert cleaned.area == pytest.approx(50.0)

    gc = GeometryCollection(
        [
            LineString([(0, 0), (5, 5)]),
            Polygon([(0, 0), (2, 0), (2, 2), (0, 2)]),
            MultiPolygon([Polygon([(4, 4), (6, 4), (6, 6), (4, 6)])]),
        ]
    )
    extracted = extract_polygonal(gc)
    assert isinstance(extracted, MultiPolygon)
    assert extracted.area == pytest.approx(8.0)

    assert extract_polygonal(LineString([(0, 0), (1, 1)])) is None
    assert extract_polygonal(GeometryCollection([LineString([(0, 0), (1, 1)])])) is None
    assert clean_geometry(Polygon()) is None
