"""Water, parks, roads and the route as loose pieces for printers with one filament."""

from __future__ import annotations

import gzip
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import trimesh
from manifold3d import Manifold, Mesh
from shapely.geometry import box

from reference_models import CITIES, MODELS
from skyline_3d.cli import main
from skyline_3d.core import build_model
from skyline_3d.core.export import read_parts
from skyline_3d.core.inlays import _pieces_and_pockets, validate_inlays
from skyline_3d.core.inlays import _solid as build_inlay_solid
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428
GAP_MM = 0.15
DEPTH_MM = 1.2


def _saved(name: str, folder: Path) -> Path:
    data = folder / "data.json"
    data.write_bytes(gzip.decompress((CITIES / f"{name}.json.gz").read_bytes()))
    return data


def _solid(path: str | Path | None) -> Manifold:
    mesh = trimesh.load(str(path))
    assert isinstance(mesh, trimesh.Trimesh)
    mesh.merge_vertices()
    assert mesh.is_watertight and mesh.volume > 0.0
    return Manifold(
        Mesh(mesh.vertices.astype(np.float32), mesh.faces.astype(np.uint32))  # type: ignore[arg-type]
    )


# A frame, a round base with roofs and bridges, and dense blocks.
@pytest.mark.parametrize("name", ["konak", "paris", "galata"])
def test_pieces_fit_into_the_pockets_of_real_cities(name: str, tmp_path: Path) -> None:
    options: dict[str, Any] = {**MODELS[name], "terrain": False}
    out = tmp_path / "city.stl"
    result = build_model(
        options.pop("lat"),
        options.pop("lon"),
        out,
        layers=True,
        data=_saved(name, tmp_path),
        inlay_gap_mm=GAP_MM,
        **options,
    )
    assert result.report.is_watertight and result.report.volume_mm3 > 0.0
    body = _solid(out)
    names = {Path(piece.path or "").name for piece in result.inlays}
    assert {"city-roads.stl", "city-parks.stl"} <= names
    for piece in result.inlays:
        assert piece.bounds_min_mm[2] == pytest.approx(0.0, abs=0.001)
        # Raised a little, so that only the sides can touch.
        placed = _solid(piece.path).translate((0.0, 0.0, 2.5 - DEPTH_MM + 0.01))
        play = GAP_MM * 0.8
        for x, y in ((0.0, 0.0), (play, 0.0), (-play, 0.0), (0.0, play), (0.0, -play)):
            assert (placed.translate((x, y, 0.0)) ^ body).volume() < 0.001, (piece.path, x, y)
        # The pocket holds the piece: one gap further, it does touch.
        assert (placed.translate((GAP_MM * 3.0, 0.0, 0.0)) ^ body).volume() > 0.01


def test_command_writes_one_named_part_per_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "city.3mf"
    command = ["build", "--lat", "38.4189", "--lon", "27.1286", "--radius", "150", "--layers"]
    command += ["--data", str(_saved("konak", tmp_path)), "--inlay-gap-mm", "0.2"]
    command += ["--out", str(out)]
    assert main([*command, "--preview", str(tmp_path / "city.html")]) == 0
    text = capsys.readouterr().out
    pieces = sorted(tmp_path.glob("city-*.3mf"))
    assert len(pieces) == 3
    for path in pieces:
        assert str(path) in text
        assert list(read_parts(path)) == [path.stem.removeprefix("city-")]
    assert list(read_parts(out)) == ["buildings"]


def test_batch_protects_the_files_of_inlays(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    place = f'lat = {LAT}\nlon = {LON}\nradius = 200\ninput-osm = "{FIXTURE.as_posix()}"\n'
    first, second = tmp_path / "a.toml", tmp_path / "b.toml"
    first.write_text(place + 'layers = true\ninlay-gap-mm = 0.2\nout = "city.stl"\n')
    second.write_text(place + 'out = "city-water.stl"\n')
    assert main(["batch", str(first), str(second)]) == 1
    assert "city-water.stl" in capsys.readouterr().err


def test_a_city_without_wide_layers_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="wide enough"):
        build_model(
            LAT,
            LON,
            tmp_path / "a.stl",
            radius_m=200,
            width_mm=20.0,
            min_wall_mm=0.1,
            layers=True,
            input_osm=FIXTURE,
            inlay_gap_mm=1.0,
        )


def test_validate_inlays_and_incompatible_options(tmp_path: Path) -> None:
    for bad_gap in (0.01, 1.5, -0.1, math.nan, math.inf):
        with pytest.raises(ValueError, match="inlay gap"):
            validate_inlays(bad_gap, base_mm=2.5)
    for bad_base in (1.5, 0.0, -1.0, math.nan, math.inf):
        with pytest.raises(ValueError, match="Inlays need a base"):
            validate_inlays(0.15, base_mm=bad_base)

    out = tmp_path / "city.stl"
    # Without --layers
    with pytest.raises(ValueError, match="Use --inlay-gap-mm with --layers"):
        build_model(LAT, LON, out, layers=False, inlay_gap_mm=0.15)
    # With --terrain
    with pytest.raises(ValueError, match="without --terrain"):
        build_model(LAT, LON, out, layers=True, terrain=True, inlay_gap_mm=0.15)
    # With --tiles
    with pytest.raises(ValueError, match="without --terrain"):
        build_model(LAT, LON, out, layers=True, tiles="2x2", inlay_gap_mm=0.15)
    # With --mode horizon
    with pytest.raises(ValueError, match="without --terrain"):
        build_model(LAT, LON, out, layers=True, mode="horizon", inlay_gap_mm=0.15)
    # With --highlight
    with pytest.raises(ValueError, match="without --terrain"):
        build_model(
            LAT, LON, tmp_path / "city.3mf", layers=True, highlight=["way/100"], inlay_gap_mm=0.15
        )


def test_inlays_route_precedence_and_filtered_small_layers() -> None:
    # Route covers roads completely; water lies outside the plate; parks is too small (< 10 mm^2).
    city = NormalizationResult(
        buildings=[
            NormalizedBuilding(
                osm_id="way/1",
                geometry=box(10.0, 10.0, 20.0, 20.0),
                height_mm=5.0,
                height_m=12.5,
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
        route=box(30.0, 30.0, 50.0, 50.0),
        roads=box(30.0, 30.0, 50.0, 50.0),  # completely covered by route
        water=box(120.0, 120.0, 140.0, 140.0),  # outside plate
        parks=box(60.0, 60.0, 62.0, 62.0),  # area 4 mm^2 < MIN_AREA_MM2
    )
    pieces, pockets = _pieces_and_pockets(city, gap_mm=0.15, framed=False)
    assert set(pieces) == {"route"}
    assert not pockets.is_empty

    # _solid produces a watertight mesh cleanly even on a simple square.
    mesh = build_inlay_solid(box(30.0, 30.0, 50.0, 50.0), 1.5)
    assert mesh.is_watertight and mesh.volume > 0.0
