"""Regression tests for data loss, cache, I/O, and non-manifold geometry bugs."""

from __future__ import annotations

import http.client
import json
import random
import urllib.request
from pathlib import Path

import pytest
import trimesh
from shapely.errors import GEOSException
from shapely.geometry import MultiPolygon, Polygon, box

from skyline_3d.cli import main
from skyline_3d.core import geometry, mesh_blocks, normalize, osm, pipeline
from skyline_3d.core.export import (
    MeshValidationError,
    export_mesh,
    export_scene_3mf,
    inspect_mesh,
)
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.normalize import (
    NormalizationError,
    NormalizationResult,
    NormalizedBuilding,
    normalize_buildings,
)
from skyline_3d.core.osm import OverpassError, RawBuilding, RawFeature

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428
BUILD_ARGS = [
    "build",
    "--lat",
    str(LAT),
    "--lon",
    str(LON),
    "--radius",
    "200",
    "--input-osm",
    str(FIXTURE_PATH),
    "--out",
]


def _point(x_m: float, y_m: float) -> tuple[float, float]:
    return (LON + x_m / 87300.0, LAT + y_m / 111000.0)


def _square_way(
    way_id: int, x_m: float, size_m: float, tags: dict[str, str]
) -> list[dict[str, object]]:
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    ids = [way_id * 10 + i for i in range(4)]
    nodes: list[dict[str, object]] = []
    for node_id, (dx, dy) in zip(ids, corners, strict=True):
        lon, lat = _point(x_m + dx * size_m, dy * size_m)
        nodes.append({"type": "node", "id": node_id, "lon": lon, "lat": lat})
    return [*nodes, {"type": "way", "id": way_id, "nodes": [*ids, ids[0]], "tags": tags}]


def _relation_payload(
    relation_tags: dict[str, str], member_tags: dict[str, str], role: str
) -> dict[str, object]:
    return {
        "elements": [
            *_square_way(1, 0.0, 100.0, {}),
            *_square_way(2, 20.0, 20.0, member_tags),
            {
                "type": "relation",
                "id": 9,
                "tags": relation_tags,
                "members": [
                    {"type": "way", "ref": 1, "role": "outer"},
                    {"type": "way", "ref": 2, "role": role},
                ],
            },
        ]
    }


# --- OSM parsing -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("relation_tags", "member_tags", "role", "bucket"),
    [
        ({"leisure": "park"}, {"building": "yes"}, "inner", "buildings"),
        ({"leisure": "park"}, {"building": "yes"}, "outer", "buildings"),
        ({"leisure": "park"}, {"natural": "water"}, "inner", "water"),
        ({"natural": "water"}, {"leisure": "park"}, "inner", "parks"),
        ({"building": "yes"}, {"building": "yes"}, "inner", "buildings"),
    ],
)
def test_relation_members_with_their_own_feature_are_kept(
    relation_tags: dict[str, str], member_tags: dict[str, str], role: str, bucket: str
) -> None:
    data = osm.parse_overpass_map_data(_relation_payload(relation_tags, member_tags, role))
    assert "way/2" in {feature.osm_id for feature in getattr(data, bucket)}


@pytest.mark.parametrize(
    ("tags", "bucket"),
    [({"building": "yes"}, "buildings"), ({"natural": "water"}, "water")],
)
def test_relation_outline_is_not_emitted_twice(tags: dict[str, str], bucket: str) -> None:
    data = osm.parse_overpass_map_data(_relation_payload(tags, tags, "outer"))
    assert [feature.osm_id for feature in getattr(data, bucket)] == ["relation/9"]


# --- Cache and network -----------------------------------------------------------------


def test_partial_response_is_not_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    complete = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    replies = [{"elements": [], "remark": "runtime error: Query timed out"}] * 3 + [complete]
    monkeypatch.setattr(osm, "_post_overpass", lambda *args, **kwargs: replies.pop(0))
    monkeypatch.setattr(osm.time, "sleep", lambda seconds: None)

    assert osm.fetch_buildings(LAT, LON, 200.0, cache_dir=tmp_path) == []
    assert len(osm.fetch_buildings(LAT, LON, 200.0, cache_dir=tmp_path)) == 5


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe\x00",
        b'{"elements": null}',
        b'{"elements": [], "remark": "runtime error: Query timed out"}',
    ],
)
def test_unusable_cache_file_is_refetched(
    content: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    complete = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    monkeypatch.setattr(osm, "_post_overpass", lambda *args, **kwargs: complete)
    key = osm.cache_key(osm.build_overpass_query(LAT, LON, 200.0))
    (tmp_path / f"{key}.json").write_bytes(content)

    assert len(osm.fetch_buildings(LAT, LON, 200.0, cache_dir=tmp_path)) == 5


def test_unwritable_cache_does_not_discard_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    complete = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    monkeypatch.setattr(osm, "_post_overpass", lambda *args, **kwargs: complete)
    blocker = tmp_path / "file"
    blocker.write_text("not a directory", encoding="utf-8")

    assert len(osm.fetch_buildings(LAT, LON, 200.0, cache_dir=blocker / "cache")) == 5
    assert "Could not write cache file" in caplog.text


@pytest.mark.parametrize(
    "outcome",
    [ConnectionResetError("reset"), http.client.IncompleteRead(b"{"), b"\xff\xfe\x00"],
)
def test_broken_transfer_raises_overpass_error(
    outcome: Exception | bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Response:
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(OverpassError):
        osm._post_overpass("query", "https://example.test", 1.0)


def test_non_utf8_input_file_raises_overpass_error(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(OverpassError, match="Failed to read"):
        osm.fetch_buildings(LAT, LON, 200.0, fixture_path=bad)


# --- CLI errors ------------------------------------------------------------------------


def test_cli_reports_unwritable_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    occupied = tmp_path / "model.stl"
    occupied.mkdir()
    assert main([*BUILD_ARGS, str(occupied)]) == 1
    assert capsys.readouterr().err.startswith("Error: ")


def test_cli_reports_corrupt_3mf(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    corrupt = tmp_path / "corrupt.3mf"
    corrupt.write_bytes(b"not a zip archive")
    assert main(["inspect", str(corrupt)]) == 1
    assert "Could not read mesh file" in capsys.readouterr().err


def test_cli_reports_geometry_engine_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise GEOSException("TopologyException")

    monkeypatch.setattr(pipeline, "normalize_buildings", fail)
    assert main([*BUILD_ARGS, str(tmp_path / "out.stl")]) == 1
    assert "TopologyException" in capsys.readouterr().err


# --- Geometry --------------------------------------------------------------------------


def _normalized(**layers: object) -> NormalizationResult:
    return NormalizationResult(
        buildings=[NormalizedBuilding("way/1", box(2, 2, 8, 8), 5.0, 12.5, "height")],
        scale_mm_per_m=0.4,
        width_mm=40.0,
        depth_mm=40.0,
        utm_epsg=32635,
        total_input=1,
        missing_height_count=0,
        filtered_count=0,
        **layers,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("layer", ["water", "roads", "parks"])
def test_corner_touching_inlays_survive_3mf_roundtrip(layer: str, tmp_path: Path) -> None:
    touching = MultiPolygon([box(10, 10, 20, 20), box(20, 20, 30, 30)])
    out = tmp_path / "layers.3mf"
    export_scene_3mf(build_blocks_layers(_normalized(**{layer: touching})), out)
    assert inspect_mesh(out).is_watertight


def test_validation_rejects_edges_pinched_by_vertex_merging(tmp_path: Path) -> None:
    # Two boxes sharing one vertical edge look closed until the file merges their vertices.
    first = trimesh.creation.box(bounds=[[0, 0, 0], [10, 10, 5]])
    second = trimesh.creation.box(bounds=[[10, 10, 0], [20, 20, 5]])
    pinched = trimesh.util.concatenate([first, second])
    assert pinched.is_watertight
    with pytest.raises(MeshValidationError, match="not watertight"):
        export_mesh(pinched, tmp_path / "pinched.stl")


@pytest.mark.parametrize(
    ("builder", "inner"),
    [(build_blocks_mesh, "_build_mesh"), (build_blocks_layers, "_build_layers")],
)
def test_pinched_result_is_rebuilt_with_another_seam(
    builder: object, inner: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = getattr(mesh_blocks, inner)
    seams: list[float] = []

    def record(*args: object, **kwargs: object) -> object:
        seams.append(kwargs["seam_overlap_mm"])  # type: ignore[arg-type]
        return original(*args, **kwargs)

    monkeypatch.setattr(mesh_blocks, inner, record)
    monkeypatch.setattr(mesh_blocks, "_survives_file_roundtrip", lambda mesh: len(seams) > 1)
    builder(_normalized())  # type: ignore[operator]
    assert seams == list(mesh_blocks.SEAMS_MM[:2])


def test_min_wall_filter_never_grows_a_footprint() -> None:
    rng = random.Random(7)
    checked = 0
    for _ in range(200):
        points = [(rng.uniform(0, 20), rng.uniform(0, 20)) for _ in range(5)]
        source = geometry.clean_geometry(Polygon(points))
        opened = normalize._apply_min_wall_filter(source, 0.8) if source is not None else None
        if source is None or opened is None:
            continue
        checked += 1
        # The overlay grid may move an edge by a micron, but no spike may leave the source.
        assert opened.difference(source.buffer(0.002)).area == pytest.approx(0.0, abs=1e-6)
    assert checked > 100


def _random_city(seed: int) -> NormalizationResult:
    """Build a dense city whose grid-aligned shapes often share edges and corners."""
    rng = random.Random(seed)

    def ring() -> list[tuple[float, float]]:
        x, y = rng.uniform(-220, 220), rng.uniform(-220, 220)
        if rng.random() < 0.6:
            x, y = round(x / 20) * 20, round(y / 20) * 20
            w, h = rng.choice([20, 40]), rng.choice([20, 40])
            corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        else:
            corners = [(x + rng.uniform(-40, 40), y + rng.uniform(-40, 40)) for _ in range(5)]
        points = [_point(*corner) for corner in corners]
        return [*points, points[0]]

    def features(layer: str) -> list[RawFeature]:
        return [RawFeature(f"way/{layer}{i}", layer, [ring()], [], {}) for i in range(4)]

    roads = [
        RawFeature(
            f"way/road{i}",
            "roads",
            [[_point(rng.uniform(-250, 250), rng.uniform(-250, 250)) for _ in range(3)]],
            [],
            {"highway": "primary"},
        )
        for i in range(4)
    ]
    return normalize_buildings(
        [
            RawBuilding(f"way/{i}", [ring()], [], {"height": str(rng.choice([5, 9, 24]))})
            for i in range(20)
        ],
        lat=LAT,
        lon=LON,
        radius_m=200.0,
        width_mm=160.0,
        water_features=features("water"),
        park_features=features("parks"),
        road_features=roads,
    )


@pytest.mark.parametrize("seed", range(12))
def test_random_city_files_are_watertight_and_disjoint(seed: int, tmp_path: Path) -> None:
    city = _random_city(seed)
    footprints = [b.geometry for b in city.buildings]
    for i, first in enumerate(footprints):
        for second in footprints[:i]:
            assert first.intersection(second).area < 0.05

    stl, scene = tmp_path / "city.stl", tmp_path / "city.3mf"
    export_mesh(build_blocks_mesh(city), stl)
    export_scene_3mf(build_blocks_layers(city), scene)
    for path in (stl, scene):
        report = inspect_mesh(path)
        assert report.is_watertight
        assert report.volume_mm3 > 0.0
        assert report.extents_mm[:2] == pytest.approx((160.0, 160.0), abs=0.01)


def test_building_cut_by_plate_edge_is_not_dropped() -> None:
    # Clipping this outline yields a polygon plus a stray line along the plate edge.
    outline = Polygon([(4.805, 158.501), (0, 157.594), (0, 160), (3.293, 160)])
    city = NormalizationResult(
        buildings=[NormalizedBuilding("way/1", outline, 5.0, 12.5, "height")],
        scale_mm_per_m=0.4,
        width_mm=160.0,
        depth_mm=160.0,
        utm_epsg=32635,
        total_input=1,
        missing_height_count=0,
        filtered_count=0,
    )
    assert build_blocks_mesh(city).extents[2] == pytest.approx(7.5, abs=0.001)
    assert build_blocks_layers(city)["buildings"].volume == pytest.approx(
        outline.area * 5, rel=0.02
    )


def test_building_outside_area_is_filtered() -> None:
    far = [_point(x, y) for x, y in ((900, 900), (950, 900), (950, 950), (900, 950), (900, 900))]
    with pytest.raises(NormalizationError, match="filtered out"):
        normalize_buildings(
            [RawBuilding("way/1", [far], [], {})], lat=LAT, lon=LON, radius_m=200.0, width_mm=160.0
        )
