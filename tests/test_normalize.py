"""Tests for UTM projection, height fallback, and 2D polygon cleanup."""

from __future__ import annotations

from pathlib import Path

import pytest

from skyline_3d.normalize import (
    NormalizationError,
    normalize_buildings,
    parse_height_meters,
    utm_epsg_for_wgs84,
)
from skyline_3d.osm import fetch_buildings

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"


def test_height_fallback_priority() -> None:
    assert parse_height_meters({"height": "24 m", "building:levels": "3"}) == (24.0, "height")
    assert parse_height_meters({"height": "10 ft"}) == (pytest.approx(3.048), "height")
    assert parse_height_meters({"building:levels": "5"}) == (pytest.approx(16.0), "building:levels")
    assert parse_height_meters({"height": "unknown", "building:levels": "4"}) == (
        pytest.approx(12.8),
        "building:levels",
    )
    assert parse_height_meters({}) == (9.0, "default")
    assert parse_height_meters({"height": "-5", "building:levels": "0"}) == (9.0, "default")


def test_utm_epsg_selection() -> None:
    assert utm_epsg_for_wgs84(38.4237, 27.1428) == 32635
    assert utm_epsg_for_wgs84(-33.8688, 151.2093) == 32756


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
    # way/104 is ~1m wide (~0.4mm) and should be filtered out by min_wall_mm=0.8.
    ids = {b.osm_id for b in result.buildings}
    assert "way/104" not in ids
    assert {"way/100", "way/101", "way/102", "relation/300"} <= ids
    assert result.missing_height_count == 1

    # Overlap between way/100 (24m) and way/101 (9m) should be subtracted from way/101.
    by_id = {b.osm_id: b for b in result.buildings}
    overlap_area = by_id["way/100"].geometry.intersection(by_id["way/101"].geometry).area
    assert overlap_area == pytest.approx(0.0, abs=1e-6)


def test_normalize_empty_input_fails_loudly() -> None:
    with pytest.raises(NormalizationError, match="No OSM buildings"):
        normalize_buildings([], lat=38.4237, lon=27.1428, radius_m=200.0, width_mm=160.0)
