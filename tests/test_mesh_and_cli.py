"""End-to-end tests for mesh generation, validation, export, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import trimesh

from skyline_3d.cli import main
from skyline_3d.export import MeshValidationError, export_mesh, inspect_mesh
from skyline_3d.mesh_blocks import build_blocks_mesh
from skyline_3d.normalize import normalize_buildings
from skyline_3d.osm import fetch_buildings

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


def test_cli_build_and_inspect_roundtrip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_stl = tmp_path / "konak-blocks.stl"
    exit_code = main(
        [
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
    # Single open triangle is non-watertight.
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


def test_cli_horizon_mode_returns_clear_error(capsys: pytest.CaptureFixture[str]) -> None:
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
