"""Tests for Overpass query construction, caching, and OSM parsing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skyline_3d import osm

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"


def test_validate_coordinates_rejects_invalid() -> None:
    with pytest.raises(ValueError, match="latitude"):
        osm.validate_coordinates(95.0, 27.0, 500.0)
    with pytest.raises(ValueError, match="longitude"):
        osm.validate_coordinates(38.0, 190.0, 500.0)
    with pytest.raises(ValueError, match="radius"):
        osm.validate_coordinates(38.0, 27.0, 0.0)


def test_parse_overpass_fixture_handles_ways_and_multipolygons() -> None:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    buildings = osm.parse_overpass_json(payload)

    by_id = {b.osm_id: b for b in buildings}
    assert set(by_id) == {"way/100", "way/101", "way/102", "relation/300", "way/104"}
    assert len(by_id["relation/300"].outer_rings) == 1
    assert len(by_id["relation/300"].inner_rings) == 1
    assert by_id["way/102"].tags["building:levels"] == "5"


def test_cache_hit_and_miss_without_live_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    calls: list[str] = []

    def fake_post(query: str, endpoint: str, timeout: float) -> dict[str, object]:
        calls.append(query)
        return payload

    monkeypatch.setattr(osm, "_post_overpass", fake_post)

    # First call: cache miss -> calls fake_post and writes cache file.
    first = osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path, use_cache=True)
    assert len(calls) == 1
    assert len(first) == 5

    # Second call: cache hit -> does not invoke network.
    second = osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path, use_cache=True)
    assert len(calls) == 1
    assert len(second) == 5

    # Bypass cache -> invokes network again.
    third = osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path, use_cache=False)
    assert len(calls) == 2
    assert len(third) == 5


def test_changed_query_misses_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_post(query: str, endpoint: str, timeout: float) -> dict[str, object]:
        calls.append(query)
        return {"elements": []}

    monkeypatch.setattr(osm, "_post_overpass", fake_post)
    osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path)

    original = osm.build_overpass_query
    monkeypatch.setattr(
        osm, "build_overpass_query", lambda *args: original(*args) + "// changed query\n"
    )
    osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path)
    assert len(calls) == 2
