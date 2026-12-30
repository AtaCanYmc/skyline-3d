"""TOML recipes, batch builds and models that are cut into tiles."""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path

import numpy as np
import pytest
import trimesh
from shapely.geometry import Polygon, box

from skyline_3d.cli import main
from skyline_3d.core import build_model
from skyline_3d.core.export import read_parts, validate_mesh
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding
from skyline_3d.core.plate import PlateStyle, solid_area
from skyline_3d.core.terrain import build_ground
from skyline_3d.core.tiles import Tile, TileLayout, parse_tiles, split_tiles

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428


def recipe(folder: Path, name: str = "a.toml", **options: object) -> Path:
    """Write a recipe for the fixture city. None removes an option."""
    values = {
        "lat": LAT,
        "lon": LON,
        "radius": 200,
        "input-osm": str(FIXTURE),
        "out": Path(name).stem + ".stl",
        **{key.replace("_", "-"): value for key, value in options.items()},
    }
    # JSON writes numbers, strings, lists and booleans in the same way as TOML.
    lines = [f"{key} = {json.dumps(value)}" for key, value in values.items() if value is not None]
    path = folder / name
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def city(shape: str | Polygon = "square", **parts: object) -> NormalizationResult:
    """Return a city with buildings and a road across the cuts of a 2x2 layout."""
    blocks = [
        NormalizedBuilding("way/1", box(70.0, 60.0, 95.0, 100.0), 8.0, 20.0, "height"),
        NormalizedBuilding("way/2", box(20.0, 30.0, 40.0, 50.0), 5.0, 12.5, "height"),
    ]
    return NormalizationResult(
        buildings=blocks,
        scale_mm_per_m=0.4,
        width_mm=160.0,
        depth_mm=160.0,
        utm_epsg=32635,
        total_input=2,
        missing_height_count=0,
        filtered_count=0,
        shape=shape,
        roads=box(0.0, 20.0, 160.0, 24.0),
        **parts,
    )


def volume(tiles: list[Tile]) -> float:
    return sum(mesh.volume for tile in tiles for mesh in tile.parts.values())


def face_area(mesh: trimesh.Trimesh, axis: int, position: float) -> float:
    """Return the area of the flat face of a mesh at a position along an axis."""
    on_plane = np.abs(mesh.triangles[:, :, axis] - position).max(axis=1) < 1e-3
    return float(mesh.area_faces[on_plane].sum())


# --- Recipes ------------------------------------------------------------------------------------


def test_recipe_builds_next_to_the_file(tmp_path: Path) -> None:
    path = recipe(tmp_path, out="models/a.3mf", layers=True, frame=True, label="Konak")
    assert main(["build", "--config", str(path)]) == 0
    parts = read_parts(tmp_path / "models" / "a.3mf")
    assert "label" in parts
    # A bare frame has the default width of 5 mm.
    assert parts["frame"].extents[0] == pytest.approx(170.0, abs=0.01)


def test_recipe_gives_the_same_model_as_flags(tmp_path: Path) -> None:
    path = recipe(tmp_path, width_mm=120, z_scale=1.5, terrain=False)
    assert main(["build", "--config", str(path)]) == 0
    args = ["build", "--lat", str(LAT), "--lon", str(LON), "--radius", "200"]
    args += ["--input-osm", str(FIXTURE), "--width-mm", "120", "--z-scale", "1.5"]
    assert main([*args, "--out", str(tmp_path / "b.stl")]) == 0
    assert (tmp_path / "a.stl").read_bytes() == (tmp_path / "b.stl").read_bytes()


def test_flags_win_over_the_recipe(tmp_path: Path) -> None:
    path = recipe(tmp_path, width_mm=120, frame=10, layers=True, out="a.3mf")
    out = tmp_path / "b.3mf"
    args = ["build", "--config", str(path), "--width-mm", "100", "--no-layers", "--frame", "4"]
    assert main([*args, "--out", str(out)]) == 0
    parts = read_parts(out)
    assert len(parts) == 1
    assert next(iter(parts.values())).extents[0] == pytest.approx(108.0, abs=0.01)
    assert not (tmp_path / "a.3mf").exists()


def test_a_center_flag_replaces_the_place_of_the_recipe(tmp_path: Path) -> None:
    path = recipe(tmp_path, lat=None, lon=None, place="Galata Tower")
    args = ["build", "--config", str(path), "--lat", str(LAT), "--lon", str(LON)]
    assert main(args) == 0
    assert (tmp_path / "a.stl").exists()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"raduis": 300}, "unknown option raduis"),
        ({"config": "b.toml"}, "unknown option config"),
        ({"radius": "wide"}, "--radius"),
        ({"shape": "star"}, "--shape"),
        ({"label": True}, "--label"),
        ({"lat": [1.0, 2.0]}, "lat takes one value"),
        ({"out": None}, "set the output file"),
    ],
)
def test_bad_recipes(
    options: dict[str, object],
    message: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["build", "--config", str(recipe(tmp_path, **options))]) == 1
    error = capsys.readouterr().err
    assert message in error
    assert "a.toml" in error


@pytest.mark.parametrize("content", ["lat = ", "[city]\nlat = 1", "day = 2026-01-01"])
def test_files_that_are_not_recipes(
    content: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(content, encoding="utf-8")
    assert main(["build", "--config", str(path)]) == 1
    assert "bad.toml" in capsys.readouterr().err
    assert main(["build", "--config", str(tmp_path / "none.toml")]) == 1


def test_unsupported_value_type(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "bad.toml"
    path.write_text("label = 2026-01-01", encoding="utf-8")
    assert main(["build", "--config", str(path)]) == 1
    assert "label has a value of an unsupported type" in capsys.readouterr().err


def test_values_that_start_with_a_dash(tmp_path: Path) -> None:
    path = recipe(tmp_path, frame=8, label="-A-", rotate=-15.5)
    assert main(["build", "--config", str(path)]) == 0


def test_build_still_requires_an_output() -> None:
    with pytest.raises(SystemExit) as stop:
        main(["build", "--lat", "1", "--lon", "1"])
    assert stop.value.code == 2


# --- Batch builds ---------------------------------------------------------------------------------


def test_batch_continues_after_a_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = [
        recipe(tmp_path, "one.toml"),
        recipe(tmp_path, "two.toml", radius=-1),
        recipe(tmp_path, "three.toml", shape="circle"),
    ]
    assert main(["batch", *map(str, paths)]) == 1
    printed = capsys.readouterr()
    assert "Built 2 of 3 recipes" in printed.out
    assert f"failed  {paths[1]}: Invalid radius" in printed.out
    assert "Invalid radius" in printed.err
    assert (tmp_path / "one.stl").exists()
    assert (tmp_path / "three.stl").exists()


def test_batch_succeeds(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    paths = [recipe(tmp_path, "one.toml"), recipe(tmp_path, "two.toml")]
    assert main(["batch", *map(str, paths)]) == 0
    assert "Built 2 of 2 recipes" in capsys.readouterr().out


def test_batch_does_not_overwrite_its_own_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = [
        recipe(tmp_path, "one.toml", out="same.stl"),
        recipe(tmp_path, "two.toml", out="same.stl", width_mm=80),
    ]
    assert main(["batch", *map(str, paths)]) == 1
    assert "is already an output of" in capsys.readouterr().out
    assert read_parts(tmp_path / "same.stl")
    size = next(iter(read_parts(tmp_path / "same.stl").values())).extents[0]
    assert size == pytest.approx(160.0, abs=0.01)


# --- Tiles ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("shape", ["square", "circle", "bay"])
@pytest.mark.parametrize("frame_mm", [0.0, 6.0])
@pytest.mark.parametrize("hilly", [False, True])
def test_tiles_are_closed_and_complete(shape: str, frame_mm: float, hilly: bool) -> None:
    outline: str | Polygon = shape
    if shape == "bay":
        outline = Polygon(
            [(0, 10), (160, 10), (160, 60), (90, 80), (160, 100), (160, 150), (0, 150)]
        )
    ground = None
    if hilly:
        y, x = np.mgrid[0:60, 0:60]
        ground = build_ground((x + 0.5 * y).astype(float), radius_m=200.0, width_mm=160.0)
    result, style = city(outline), PlateStyle(frame_mm=frame_mm)
    whole = build_blocks_mesh(result, base_mm=5.0, style=style, ground=ground)
    layers = build_blocks_layers(result, base_mm=5.0, style=style, ground=ground)
    for meshes in ({"buildings": whole}, layers):
        tiles = split_tiles(
            meshes,
            TileLayout(2, 2),
            footprint=solid_area(outline, 160.0, frame_mm),
            base_mm=5.0,
        )
        assert [(tile.row, tile.column) for tile in tiles] == [(1, 1), (1, 2), (2, 1), (2, 2)]
        for tile in tiles:
            for mesh in tile.parts.values():
                validate_mesh(mesh)
                assert mesh.is_watertight
                assert mesh.volume > 0.0
            corner = np.min([mesh.bounds[0] for mesh in tile.parts.values()], axis=0)
            np.testing.assert_allclose(corner, 0.0, atol=2e-3)
        # Nothing is lost at the cuts.
        assert volume(tiles) == pytest.approx(sum(m.volume for m in meshes.values()), rel=1e-5)


def test_neighbours_meet_without_a_step() -> None:
    mesh = build_blocks_mesh(city(), base_mm=5.0)
    tiles = split_tiles(
        {"buildings": mesh}, TileLayout(2, 1), footprint=box(0, 0, 160, 160), base_mm=5.0
    )
    left, right = (tile.parts["buildings"] for tile in tiles)
    seam = face_area(left, 0, 80.0)
    # The base, less the recess of the road, and the building that stands on the cut.
    assert seam == pytest.approx(160.0 * 5.0 + 40.0 * 8.0 - 4.0 * 0.3, abs=0.1)
    assert face_area(right, 0, 0.0) == pytest.approx(seam, rel=1e-4)
    assert left.extents[2] == pytest.approx(right.extents[2])


def test_rows_start_at_the_top_of_the_map() -> None:
    meshes = {"buildings": build_blocks_mesh(city(), base_mm=5.0)}
    tiles = split_tiles(meshes, TileLayout(1, 4), footprint=box(0, 0, 160, 160), base_mm=5.0)
    heights = [tile.parts["buildings"].extents[2] for tile in tiles]
    # Only the lowest quarter and the two in the middle have buildings.
    assert heights[0] == pytest.approx(5.0)
    assert min(heights[1:]) > 9.0


def test_holes_line_up_in_both_neighbours() -> None:
    meshes = {"buildings": build_blocks_mesh(city(), base_mm=5.0)}
    footprint = box(0, 0, 160, 160)
    plain = split_tiles(meshes, TileLayout(2, 1), footprint=footprint, base_mm=5.0)
    joined = split_tiles(meshes, TileLayout(2, 1, 2.0, 6.0), footprint=footprint, base_mm=5.0)
    # Two holes on the shared side, half of each rod in either tile.
    removed = 2 * math.pi * 1.0**2 * 6.0
    for before, after in zip(plain, joined, strict=True):
        a, b = before.parts["buildings"], after.parts["buildings"]
        validate_mesh(b)
        assert a.volume - b.volume == pytest.approx(removed, rel=0.01)
    left, right = (tile.parts["buildings"] for tile in joined)
    assert face_area(left, 0, 80.0) == pytest.approx(face_area(right, 0, 0.0), rel=1e-4)


@pytest.mark.parametrize("shape", ["circle", "octagon"])
def test_holes_stay_inside_a_round_base(shape: str) -> None:
    style = PlateStyle(frame_mm=5.0)
    layers = build_blocks_layers(city(shape), base_mm=5.0, style=style)
    tiles = split_tiles(
        layers, TileLayout(3, 3, 1.9, 6.0), footprint=solid_area(shape, 160.0, 5.0), base_mm=5.0
    )
    for tile in tiles:
        for mesh in tile.parts.values():
            validate_mesh(mesh)
    assert volume(tiles) < sum(mesh.volume for mesh in layers.values())


@pytest.mark.parametrize("spec", ["3", "1x1", "0x2", "2.5x2", "11x2", "axb", "2x2x2", "nanx2"])
def test_invalid_layouts(spec: str) -> None:
    with pytest.raises(ValueError, match="Invalid tiles"):
        parse_tiles(spec)


@pytest.mark.parametrize("spec", ["3", "0x2", "0.5x2", "30x2", "2x0", "infx2"])
def test_invalid_holes(spec: str) -> None:
    with pytest.raises(ValueError, match="Invalid tile holes"):
        parse_tiles("2x2", spec)


def test_parse_tiles() -> None:
    assert parse_tiles("3X2", "6.2x2.2") == TileLayout(3, 2, 6.2, 2.2)


def test_tiles_that_do_not_fit() -> None:
    meshes = {"buildings": build_blocks_mesh(city(), base_mm=5.0)}
    footprint = box(0, 0, 160, 160)
    with pytest.raises(ValueError, match="too small"):
        split_tiles(meshes, TileLayout(10, 1), footprint=footprint, base_mm=5.0)
    with pytest.raises(ValueError, match="do not fit"):
        split_tiles(meshes, TileLayout(2, 1, 2.0, 90.0), footprint=footprint, base_mm=5.0)
    with pytest.raises(ValueError, match="need a base of 8.4 mm"):
        split_tiles(meshes, TileLayout(2, 1, 6.2, 2.2), footprint=footprint, base_mm=5.0)


def test_cli_writes_one_file_per_tile(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = recipe(tmp_path, out="a.3mf", layers=True, frame=5, tiles="2x2", base_mm=5)
    assert main(["build", "--config", str(path), "--tile-holes", "1.9x6"]) == 0
    printed = capsys.readouterr().out
    names = sorted(file.name for file in tmp_path.glob("*.3mf"))
    assert names == ["a-r1c1.3mf", "a-r1c2.3mf", "a-r2c1.3mf", "a-r2c2.3mf"]
    assert printed.count("Tile: ") == 4
    configs = set()
    for name in names:
        for part in read_parts(tmp_path / name).values():
            validate_mesh(part)
        with zipfile.ZipFile(tmp_path / name) as archive:
            configs.add(archive.read("3D/3dmodel.model").decode().count("<m:color "))
    # Every file lists the same filaments, also when a tile lacks a layer.
    assert len(configs) == 1


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"tile_holes": "1.9x6"}, "Add --tiles"),
        ({"tiles": "2x2", "mode": "horizon"}, "Horizon mode"),
        ({"tiles": "2x2", "wall_mount": True, "base_mm": 5.0}, "without --wall-mount"),
        ({"tiles": "2x2", "tile_holes": "1.9x6"}, "need a base of"),
    ],
)
def test_tile_conflicts(options: dict[str, object], message: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=message):
        build_model(LAT, LON, tmp_path / "a.stl", radius_m=200, input_osm=FIXTURE, **options)


@pytest.mark.parametrize("tiled_first", [True, False])
def test_batch_protects_the_files_of_tiles(
    tiled_first: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tiled = recipe(tmp_path, "tiled.toml", out="city.stl", tiles="2x1")
    single = recipe(tmp_path, "single.toml", out="city-r1c1.stl")
    paths = [tiled, single] if tiled_first else [single, tiled]
    assert main(["batch", *map(str, paths)]) == 1
    printed = capsys.readouterr().out
    assert "Built 1 of 2 recipes" in printed
    assert f"city-r1c1.stl is already an output of {paths[0]}" in printed
    width = next(iter(read_parts(tmp_path / "city-r1c1.stl").values())).extents[0]
    assert width == pytest.approx(80.0 if tiled_first else 160.0, abs=0.01)


def test_batch_allows_the_unused_name_of_a_tiled_model(tmp_path: Path) -> None:
    tiled = recipe(tmp_path, "tiled.toml", out="city.stl", tiles="2x1")
    single = recipe(tmp_path, "single.toml", out="city.stl")
    assert main(["batch", str(tiled), str(single)]) == 0
    assert len(list(tmp_path.glob("*.stl"))) == 3
