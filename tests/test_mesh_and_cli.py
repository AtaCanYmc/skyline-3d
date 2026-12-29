"""End-to-end tests for mesh generation, validation, export, and CLI."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
import trimesh
from shapely.geometry import MultiPolygon, Polygon

from skyline_3d.cli import main
from skyline_3d.core import pipeline
from skyline_3d.core.export import MeshValidationError, export_mesh, inspect_mesh, validate_mesh
from skyline_3d.core.mesh_blocks import build_blocks_mesh
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding, normalize_buildings
from skyline_3d.core.osm import fetch_buildings

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"


def test_blocks_mesh_is_watertight_with_positive_volume() -> None:
    raw = fetch_buildings(38.4237, 27.1428, 200.0, fixture_path=FIXTURE_PATH)
    normalized = normalize_buildings(
        raw,
        lat=38.4237,
        lon=27.1428,
        radius_m=200.0,
        width_mm=160.0,
        min_wall_mm=0.8,
    )
    mesh = build_blocks_mesh(normalized, base_mm=2.5)

    assert mesh.is_watertight
    assert mesh.volume > 160.0 * 160.0 * 2.5
    assert mesh.extents[0] == pytest.approx(160.0, abs=0.1)
    assert mesh.extents[1] == pytest.approx(160.0, abs=0.1)
    # Tallest building is 24m * (160/400) = 9.6mm + 2.5mm base = 12.1mm
    assert mesh.extents[2] == pytest.approx(12.1, abs=0.1)


def test_blocks_mesh_handles_multipolygon_and_invalid_inputs() -> None:
    mp = MultiPolygon(
        [
            Polygon([(10, 10), (30, 10), (30, 30), (10, 30)]),
            Polygon([(50, 50), (70, 50), (70, 70), (50, 70)]),
        ]
    )
    norm = NormalizationResult(
        buildings=[
            NormalizedBuilding(
                osm_id="relation/1",
                geometry=mp,
                height_mm=10.0,
                height_m=25.0,
                height_source="height",
            )
        ],
        scale_mm_per_m=0.4,
        width_mm=100.0,
        depth_mm=100.0,
        utm_epsg=32635,
        total_input=1,
        missing_height_count=0,
        filtered_count=0,
    )
    mesh = build_blocks_mesh(norm, base_mm=2.0)
    assert mesh.is_watertight
    # Base (100*100*2=20000) + 2 cubes (20*20*10*2=8000) = 28000 mm^3
    assert mesh.volume == pytest.approx(28000.0, rel=1e-3)

    for bad_base in (0.0, -1.0, math.nan, math.inf):
        with pytest.raises(ValueError, match="base_mm"):
            build_blocks_mesh(norm, base_mm=bad_base)

    empty_norm = NormalizationResult(
        buildings=[],
        scale_mm_per_m=0.4,
        width_mm=100.0,
        depth_mm=100.0,
        utm_epsg=32635,
        total_input=0,
        missing_height_count=0,
        filtered_count=0,
    )
    with pytest.raises(ValueError, match="empty building set"):
        build_blocks_mesh(empty_norm, base_mm=2.0)


def test_corner_touching_same_height_buildings_stay_watertight_after_stl_roundtrip(
    tmp_path: Path,
) -> None:
    # Two squares touching at a single corner (30, 30) with identical height used to
    # create a 4-face non-manifold pinch edge after STL float32 vertex deduplication.
    norm = NormalizationResult(
        buildings=[
            NormalizedBuilding(
                osm_id="way/a",
                geometry=Polygon([(10, 10), (30, 10), (30, 30), (10, 30)]),
                height_mm=5.0,
                height_m=12.5,
                height_source="height",
            ),
            NormalizedBuilding(
                osm_id="way/b",
                geometry=Polygon([(30, 30), (50, 30), (50, 50), (30, 50)]),
                height_mm=5.0,
                height_m=12.5,
                height_source="height",
            ),
        ],
        scale_mm_per_m=0.4,
        width_mm=80.0,
        depth_mm=80.0,
        utm_epsg=32635,
        total_input=2,
        missing_height_count=0,
        filtered_count=0,
    )
    mesh = build_blocks_mesh(norm, base_mm=2.5)
    out_stl = tmp_path / "corner_touch.stl"
    export_mesh(mesh, out_stl)
    report = inspect_mesh(out_stl)
    assert report.is_watertight is True
    assert report.volume_mm3 > 80.0 * 80.0 * 2.5


def test_cli_build_and_inspect_roundtrip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_stl = tmp_path / "konak-blocks.stl"
    exit_code = main(
        [
            "-v",
            "build",
            "--lat",
            "38.4237",
            "--lon",
            "27.1428",
            "--radius",
            "200",
            "--mode",
            "blocks",
            "--width-mm",
            "160",
            "--base-mm",
            "2.5",
            "--input-osm",
            str(FIXTURE_PATH),
            "--out",
            str(out_stl),
        ]
    )
    assert exit_code == 0
    assert out_stl.exists()
    build_out = capsys.readouterr().out
    assert "Watertight: True" in build_out

    # Plain-text inspect output
    inspect_plain = main(["inspect", str(out_stl)])
    assert inspect_plain == 0
    assert "Watertight: True" in capsys.readouterr().out

    # JSON inspect output
    inspect_code = main(["inspect", str(out_stl), "--json"])
    assert inspect_code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["is_watertight"] is True
    assert report["volume_mm3"] > 0.0
    assert report["triangle_count"] > 0


def test_3mf_roundtrip_preserves_geometry(tmp_path: Path) -> None:
    box = trimesh.creation.box(extents=(10.0, 20.0, 5.0))
    out_3mf = tmp_path / "box.3mf"
    export_mesh(box, out_3mf)

    report = inspect_mesh(out_3mf)
    assert report.is_watertight
    assert report.volume_mm3 == pytest.approx(1000.0)
    assert report.extents_mm == pytest.approx((10.0, 20.0, 5.0))


def test_export_and_inspect_validation_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = trimesh.Trimesh()
    with pytest.raises(MeshValidationError, match="empty"):
        validate_mesh(empty)

    inverted = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    inverted.invert()
    with pytest.raises(MeshValidationError, match="volume must be positive"):
        validate_mesh(inverted)

    box = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    with pytest.raises(ValueError, match="Unsupported output format"):
        export_mesh(box, tmp_path / "model.obj")

    with pytest.raises(FileNotFoundError, match="Mesh file not found"):
        inspect_mesh(tmp_path / "missing.stl")

    # Scene containing a mesh and an empty scene.
    dummy = tmp_path / "scene.stl"
    dummy.write_bytes(b"placeholder")
    scene = trimesh.Scene([box])
    monkeypatch.setattr(trimesh, "load", lambda *a, **k: scene)
    scene_report = inspect_mesh(dummy)
    assert scene_report.is_watertight
    assert scene_report.volume_mm3 == pytest.approx(1000.0)

    monkeypatch.setattr(trimesh, "load", lambda *a, **k: trimesh.Scene())
    with pytest.raises(MeshValidationError, match="No triangle mesh found"):
        inspect_mesh(dummy)

    monkeypatch.setattr(trimesh, "load", lambda *a, **k: object())
    with pytest.raises(MeshValidationError, match="Unsupported geometry"):
        inspect_mesh(dummy)


def test_cli_validates_output_extension_before_fetching(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def must_not_fetch(*args: object, **kwargs: object) -> object:
        raise AssertionError("fetch_buildings should not be called for unsupported --out format")

    monkeypatch.setattr(pipeline, "fetch_map_data", must_not_fetch)
    code = main(
        [
            "build",
            "--lat",
            "38.4237",
            "--lon",
            "27.1428",
            "--out",
            str(tmp_path / "bad.obj"),
        ]
    )
    assert code == 1
    assert "Unsupported output format" in capsys.readouterr().err


def test_cli_reports_3mf_export_failure_without_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_export(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(trimesh.Trimesh, "export", fail_export)
    code = main(
        [
            "build",
            "--lat",
            "38.4237",
            "--lon",
            "27.1428",
            "--radius",
            "200",
            "--input-osm",
            str(FIXTURE_PATH),
            "--out",
            str(tmp_path / "out.3mf"),
        ]
    )
    assert code == 1
    assert "3MF export failed: disk full" in capsys.readouterr().err


def test_non_manifold_mesh_rejected_unless_allowed(tmp_path: Path) -> None:
    open_mesh = trimesh.Trimesh(
        vertices=[[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    bad_path = tmp_path / "open.stl"
    with pytest.raises(MeshValidationError, match="not watertight"):
        export_mesh(open_mesh, bad_path)

    report = export_mesh(open_mesh, bad_path, allow_non_manifold=True)
    assert report.is_watertight is False
    assert bad_path.exists()

    with pytest.raises(MeshValidationError, match="not watertight"):
        inspect_mesh(bad_path)

    allowed = inspect_mesh(bad_path, allow_non_manifold=True)
    assert allowed.is_watertight is False


def test_cli_horizon_mode_and_inspect_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "build",
            "--lat",
            "38.4237",
            "--lon",
            "27.1428",
            "--mode",
            "horizon",
            "--out",
            "out.stl",
        ]
    )
    assert code == 2
    assert "v0.2" in capsys.readouterr().err

    missing_code = main(["inspect", str(tmp_path / "nope.stl")])
    assert missing_code == 1
    assert "Mesh file not found" in capsys.readouterr().err
