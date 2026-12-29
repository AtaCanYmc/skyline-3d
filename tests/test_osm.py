"""Tests for Overpass query construction, caching, and OSM parsing."""

from __future__ import annotations

import io
import json
import logging
import math
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from skyline_3d.core import osm

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"


class _FakeHTTPResponse:
    def __init__(self, body: str) -> None:
        self._body = body.encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_validate_coordinates_rejects_invalid() -> None:
    for bad_lat in (95.0, -90.1, math.nan, math.inf):
        with pytest.raises(ValueError, match="latitude"):
            osm.validate_coordinates(bad_lat, 27.0, 500.0)
    for bad_lon in (190.0, -180.1, math.nan, -math.inf):
        with pytest.raises(ValueError, match="longitude"):
            osm.validate_coordinates(38.0, bad_lon, 500.0)
    for bad_r in (0.0, -10.0, math.nan, math.inf):
        with pytest.raises(ValueError, match="radius"):
            osm.validate_coordinates(38.0, 27.0, bad_r)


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

    first = osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path, use_cache=True)
    assert len(calls) == 1
    assert len(first) == 5

    second = osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path, use_cache=True)
    assert len(calls) == 1
    assert len(second) == 5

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
        osm,
        "build_overpass_query",
        lambda *args, **options: original(*args, **options) + "// changed query\n",
    )
    osm.fetch_buildings(38.4237, 27.1428, 250.0, cache_dir=tmp_path)
    assert len(calls) == 2


def test_corrupt_and_invalid_cache_ignored(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    query = osm.build_overpass_query(38.4237, 27.1428, 200.0)
    cache_file = tmp_path / f"{osm.cache_key(query)}.json"
    cache_file.write_text("{not-valid-json", encoding="utf-8")

    calls = 0

    def fake_post(q: str, endpoint: str, timeout: float) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {"elements": []}

    monkeypatch.setattr(osm, "_post_overpass", fake_post)

    with caplog.at_level(logging.WARNING):
        res = osm.fetch_overpass_payload(38.4237, 27.1428, 200.0, cache_dir=tmp_path)
    assert res == {"elements": []}
    assert calls == 1
    assert "corrupt cache" in caplog.text.lower()

    # Overwrite cache with JSON missing 'elements' key.
    cache_file.write_text('{"foo": 1}', encoding="utf-8")
    osm.fetch_overpass_payload(38.4237, 27.1428, 200.0, cache_dir=tmp_path)
    assert calls == 2


def test_fixture_error_handling(tmp_path: Path) -> None:
    with pytest.raises(osm.OverpassError, match="Failed to read OSM fixture"):
        osm.fetch_overpass_payload(38.0, 27.0, 100.0, fixture_path=tmp_path / "missing.json")

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("not json", encoding="utf-8")
    with pytest.raises(osm.OverpassError, match="Failed to read OSM fixture"):
        osm.fetch_overpass_payload(38.0, 27.0, 100.0, fixture_path=bad_json)

    no_elements = tmp_path / "no_elements.json"
    no_elements.write_text('{"version": 0.6}', encoding="utf-8")
    with pytest.raises(osm.OverpassError, match="missing 'elements'"):
        osm.fetch_overpass_payload(38.0, 27.0, 100.0, fixture_path=no_elements)


def test_post_overpass_success_and_remark_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = json.dumps({"elements": [], "remark": "runtime error: Query timed out"})
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: _FakeHTTPResponse(body))

    with caplog.at_level(logging.WARNING):
        payload = osm._post_overpass("query", osm.DEFAULT_OVERPASS_URL, 10.0)
    assert payload["elements"] == []
    assert "partial response" in caplog.text.lower()


@pytest.mark.parametrize(
    ("status_code", "expected_msg"),
    [
        (429, "rate limit"),
        (504, "timed out"),
        (500, "HTTP error 500"),
    ],
)
def test_post_overpass_http_errors(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    expected_msg: str,
) -> None:
    def raise_http(req: object, timeout: float) -> object:
        raise urllib.error.HTTPError(
            osm.DEFAULT_OVERPASS_URL, status_code, "err", {}, io.BytesIO(b"")
        )

    monkeypatch.setattr(urllib.request, "urlopen", raise_http)
    with pytest.raises(osm.OverpassError, match=expected_msg):
        osm._post_overpass("query", osm.DEFAULT_OVERPASS_URL, 10.0)


def test_post_overpass_network_timeout_and_malformed_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_url(req: object, timeout: float) -> object:
        raise urllib.error.URLError("dns failure")

    monkeypatch.setattr(urllib.request, "urlopen", raise_url)
    with pytest.raises(osm.OverpassError, match="network error"):
        osm._post_overpass("query", osm.DEFAULT_OVERPASS_URL, 10.0)

    def raise_timeout(req: object, timeout: float) -> object:
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", raise_timeout)
    with pytest.raises(osm.OverpassError, match="network error"):
        osm._post_overpass("query", osm.DEFAULT_OVERPASS_URL, 10.0)

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, timeout: _FakeHTTPResponse("{broken")
    )
    with pytest.raises(osm.OverpassError, match="invalid JSON"):
        osm._post_overpass("query", osm.DEFAULT_OVERPASS_URL, 10.0)

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, timeout: _FakeHTTPResponse('{"ok": true}')
    )
    with pytest.raises(osm.OverpassError, match="missing 'elements'"):
        osm._post_overpass("query", osm.DEFAULT_OVERPASS_URL, 10.0)


def test_stitch_rings_handles_mixed_and_reversed_segments() -> None:
    a, b, c, d = (0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)
    # Segments out of order and reversed so both start and end attachment paths run.
    segments = [
        [b, c],
        [b, a],  # reversed, attaches to start (b)
        [d, c],  # reversed, attaches to end (c)
        [d, a],  # closes ring
    ]
    rings = osm._stitch_rings(segments)
    assert len(rings) == 1
    assert rings[0][0] == rings[0][-1]
    assert len(rings[0]) == 5


def test_stitch_rings_prepends_matching_start_and_ignores_tiny() -> None:
    a, b, c = (0.0, 0.0), (1.0, 0.0), (0.5, 1.0)
    rings = osm._stitch_rings([[(9.0, 9.0)], [b, c], [a, b]])
    assert len(rings) == 1
    assert rings[0] == [a, b, c, a]


def test_parse_overpass_edge_cases_and_building_no() -> None:
    with pytest.raises(osm.OverpassError, match="must be a list"):
        osm.parse_overpass_json({"elements": "invalid"})

    payload = {
        "elements": [
            "not-a-dict",
            # Non-building tags must be skipped.
            {
                "type": "way",
                "id": 1,
                "geometry": [
                    {"lon": 0.0, "lat": 0.0},
                    {"lon": 1.0, "lat": 0.0},
                    {"lon": 1.0, "lat": 1.0},
                    {"lon": 0.0, "lat": 0.0},
                ],
                "tags": {"building": "no"},
            },
            {
                "type": "way",
                "id": 2,
                "geometry": [
                    {"lon": 0.0, "lat": 0.0},
                    {"lon": 1.0, "lat": 0.0},
                ],
                "tags": {"building": "yes"},
            },
            # Open way with 3 distinct points should be auto-closed.
            {
                "type": "way",
                "id": 3,
                "geometry": [
                    {"lon": 0.0, "lat": 0.0},
                    {"lon": 1.0, "lat": 0.0},
                    {"lon": 0.5, "lat": 1.0},
                ],
                "tags": {"building": "yes"},
            },
            # Relation with inline geometry, missing ref member, missing way ref, and node member.
            {
                "type": "relation",
                "id": 9,
                "members": [
                    {"type": "node", "ref": 999, "role": "label"},
                    {"type": "way", "role": "outer"},
                    {"type": "way", "ref": 888, "role": "outer"},
                    {
                        "type": "way",
                        "role": "outer",
                        "geometry": [
                            {"lon": 2.0, "lat": 2.0},
                            {"lon": 3.0, "lat": 2.0},
                            {"lon": 3.0, "lat": 3.0},
                            {"lon": 2.0, "lat": 3.0},
                            {"lon": 2.0, "lat": 2.0},
                        ],
                    },
                ],
                "tags": {"building": "yes"},
            },
        ]
    }
    buildings = osm.parse_overpass_json(payload)
    ids = {b.osm_id for b in buildings}
    assert ids == {"way/3", "relation/9"}
