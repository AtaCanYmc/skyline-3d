"""Elevation tiles, the ground surface, and models that stand on it."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box

from skyline_3d.cli import main
from skyline_3d.core import build_model, inspect_mesh, terrain
from skyline_3d.core.export import export_mesh, export_scene_3mf
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.mesh_horizon import build_horizon_mesh, horizon_profile
from skyline_3d.core.normalize import NormalizationResult, normalize_buildings
from skyline_3d.core.osm import RawBuilding, RawFeature
from skyline_3d.core.plate import PlateStyle
from skyline_3d.core.terrain import (
    MARGIN_SAMPLES,
    Ground,
    TerrainError,
    build_ground,
    building_feet,
    fetch_elevation,
    remove_buildings,
)

LAT, LON = 38.42, 27.14
KX = 111_320 * math.cos(math.radians(LAT))
KY = 110_950
FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
OFFLINE = ["build", "--lat", "38.4237", "--lon", "27.1428", "--radius", "200"]
OFFLINE += ["--input-osm", str(FIXTURE), "--terrain"]
SAMPLES = 14 + 1 + 2 * MARGIN_SAMPLES


def rect(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return [(LON + x / KX, LAT + y / KY) for x, y in corners]


def house(name: str, *where: float, **tags: str) -> RawBuilding:
    named = {key.replace("__", ":"): value for key, value in tags.items()}
    return RawBuilding(f"way/{name}", [rect(*where)], [], named)


def feature(layer: str, *where: float, **tags: str) -> RawFeature:
    return RawFeature("way/9", layer, [rect(*where)], [], tags)


def slope(rise_m: float = 60.0) -> np.ndarray:
    """Return ground that rises evenly from west to east across the 400 m plate."""
    columns = (np.arange(SAMPLES) - MARGIN_SAMPLES) / 14 * rise_m
    return np.tile(columns, (SAMPLES, 1))


def hills(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:SAMPLES, 0:SAMPLES]
    total = rng.normal(0.0, 2.0, (SAMPLES, SAMPLES))
    for _ in range(4):
        distance = (x - rng.uniform(5, 26)) ** 2 + (y - rng.uniform(5, 26)) ** 2
        total += rng.uniform(20, 80) * np.exp(-distance / rng.uniform(10, 90))
    return total


def city(buildings: list[RawBuilding], **options: object) -> NormalizationResult:
    settings = {"lat": LAT, "lon": LON, "radius_m": 200.0, "width_mm": 100.0, **options}
    return normalize_buildings(buildings, **settings)  # type: ignore[arg-type]


def ground_for(result: NormalizationResult, elevation: np.ndarray, **options: object) -> Ground:
    ground = build_ground(
        elevation,
        radius_m=200.0,
        width_mm=result.width_mm,
        water=result.water,
        **options,  # type: ignore[arg-type]
    )
    assert ground is not None
    return ground


# --- Elevation tiles ---


def make_tile(values: np.ndarray, west: float, north: float, block: int) -> bytes:
    """Encode a tile the way Copernicus publishes it: deflate with predictor 3."""
    rows, cols = values.shape
    payloads = []
    for top in range(0, rows, block):
        for left in range(0, cols, block):
            part = np.zeros((block, block), dtype=">f4")
            piece = values[top : top + block, left : left + block]
            part[: piece.shape[0], : piece.shape[1]] = piece
            raw = part.view(np.uint8).reshape(block, block, 4)
            planes = raw.transpose(0, 2, 1).reshape(block, block * 4)
            differences = np.diff(planes, axis=1, prepend=np.zeros((block, 1), dtype=np.uint8))
            payloads.append(zlib.compress(differences.astype(np.uint8).tobytes()))
    count = len(payloads)
    step = 1.0 / rows
    entries = [
        (256, 3, (cols,)),
        (257, 3, (rows,)),
        (258, 3, (32,)),
        (259, 3, (8,)),
        (317, 3, (3,)),
        (322, 3, (block,)),
        (323, 3, (block,)),
        (324, 4, None),
        (325, 4, tuple(len(p) for p in payloads)),
        (339, 3, (3,)),
        (33550, 12, (step, step, 0.0)),
        (33922, 12, (0.0, 0.0, 0.0, west, north, 0.0)),
    ]
    data_start = 8 + 2 + 12 * len(entries) + 4 + 8 * count + 72
    offsets = tuple(data_start + sum(len(p) for p in payloads[:i]) for i in range(count))
    directory, extra = b"", b""
    extra_start = 8 + 2 + 12 * len(entries) + 4
    for tag, kind, numbers in entries:
        numbers = offsets if numbers is None else numbers
        code = {3: "H", 4: "I", 12: "d"}[kind]
        body = struct.pack(f"<{len(numbers)}{code}", *numbers)
        if len(body) <= 4:
            field = body.ljust(4, b"\0")
        else:
            field = struct.pack("<I", extra_start + len(extra))
            extra += body
        directory += struct.pack("<HHI", tag, kind, len(numbers)) + field
    head = b"II*\0" + struct.pack("<IH", 8, len(entries)) + directory + b"\0\0\0\0" + extra
    return head.ljust(data_start, b"\0") + b"".join(payloads)


@pytest.fixture
def tiles(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """Serve elevation tiles from memory. A name that is missing answers like a 404."""
    published: dict[str, bytes] = {}

    def request(url: str, start: int, length: int, timeout: float) -> bytes | None:
        data = published.get(url.rsplit("/", 1)[1].removesuffix(".tif"))
        return None if data is None else data[start : start + length]

    monkeypatch.setattr(terrain, "_request", request)
    return published


N38E027 = "Copernicus_DSM_COG_10_N38_00_E027_00_DEM"
N38E026 = "Copernicus_DSM_COG_10_N38_00_E026_00_DEM"


def plane(rows: int = 720) -> np.ndarray:
    """Return elevations of 1000 m per degree east and 500 m per degree south."""
    row, col = np.mgrid[0:rows, 0:rows] / rows
    return (1000.0 * col + 500.0 * row).astype(np.float32)


def test_tile_values_and_position(tiles: dict[str, bytes], tmp_path: Path) -> None:
    tiles[N38E027] = make_tile(plane(), 27.0, 39.0, 256)
    grid = fetch_elevation(38.42, 27.14, 200.0, cache_dir=tmp_path)
    assert grid is not None and grid.shape == (SAMPLES, SAMPLES)
    middle = grid[SAMPLES // 2, SAMPLES // 2]
    assert middle == pytest.approx(140.0 + 500 * 0.58, abs=0.01)
    # Columns run east and rows run north.
    assert grid[15, -1] > grid[15, 0]
    assert grid[-1, 15] < grid[0, 15]

    tiles.clear()
    cached = fetch_elevation(38.42, 27.14, 200.0, cache_dir=tmp_path)
    assert cached is not None and np.array_equal(cached, grid)
    assert fetch_elevation(38.42, 27.14, 200.0, cache_dir=tmp_path, use_cache=False) is None


def test_corrupt_terrain_cache_is_replaced(tiles: dict[str, bytes], tmp_path: Path) -> None:
    tiles[N38E027] = make_tile(plane(), 27.0, 39.0, 256)
    first = fetch_elevation(38.42, 27.14, 200.0, cache_dir=tmp_path)
    (cache_file,) = tmp_path.glob("terrain-*.npy")
    cache_file.write_bytes(b"broken")
    again = fetch_elevation(38.42, 27.14, 200.0, cache_dir=tmp_path)
    assert first is not None and again is not None and np.array_equal(first, again)


def test_missing_neighbour_is_sea_only_next_to_low_land(tiles: dict[str, bytes]) -> None:
    # The plate crosses 27 degrees east, and only the eastern tile is published.
    tiles[N38E027] = make_tile(np.full((720, 720), 4.0, np.float32), 27.0, 39.0, 256)
    grid = fetch_elevation(38.42, 27.0, 200.0, use_cache=False)
    assert grid is not None
    assert (grid[:, 0] == 0.0).all() and (grid[:, -1] == 4.0).all()

    tiles[N38E027] = make_tile(np.full((720, 720), 900.0, np.float32), 27.0, 39.0, 256)
    assert fetch_elevation(38.42, 27.0, 200.0, use_cache=False) is None
    tiles[N38E026] = make_tile(np.full((720, 720), 900.0, np.float32), 26.0, 39.0, 256)
    assert fetch_elevation(38.42, 27.0, 200.0, use_cache=False) is not None


def test_tile_names() -> None:
    assert terrain._tile_name(-34, 151) == "Copernicus_DSM_COG_10_S34_00_E151_00_DEM"
    assert terrain._tile_name(40, -74) == "Copernicus_DSM_COG_10_N40_00_W074_00_DEM"


@pytest.mark.parametrize("header", [b"", b"MM\0*" + b"\0" * 60, b"II*\0\x08\0\0\0\0\0" + b"\0" * 9])
def test_unreadable_tile_is_an_expected_error(header: bytes) -> None:
    with pytest.raises(TerrainError, match="Unreadable elevation tile"):
        terrain.parse_tile_header(header)
    with pytest.raises(TerrainError, match="Unreadable elevation block"):
        terrain.decode_block(b"not deflate", 256)


# --- Ground surface ---


def test_narrow_bumps_are_removed_but_slopes_stay() -> None:
    ground = slope()
    with_block = ground.copy()
    with_block[12:15, 12:15] += 40.0
    inner = np.s_[6:-6, 6:-6]
    assert remove_buildings(ground)[inner] == pytest.approx(ground[inner], abs=0.01)
    assert np.abs(remove_buildings(with_block) - ground)[inner].max() < 5.0


def test_ground_scale_and_heights() -> None:
    ground = ground_for(city([house("1", -10, -10, 10, 10)]), slope(60.0))
    # 60 m at 0.25 mm per meter.
    assert ground.relief_mm == pytest.approx(15.0, abs=0.05)
    assert ground.relief_m == pytest.approx(60.0, abs=0.2)
    xs = np.array([0.0, 50.0, 100.0])
    assert ground.at(xs, np.full(3, 33.0)) == pytest.approx([0.0, 7.5, 15.0], abs=0.05)
    assert ground.range_below(box(20, 20, 40, 40)) == pytest.approx((3.0, 6.0), abs=0.05)


def test_flat_ground_gives_no_surface() -> None:
    assert build_ground(slope(0.1), radius_m=200.0, width_mm=100.0) is None


@pytest.mark.parametrize(
    "options",
    [{"style": "spiky"}, {"vertical_scale": 0.0}, {"step_mm": 0.0}, {"step_mm": math.nan}],
)
def test_invalid_terrain_options(options: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="Invalid terrain"):
        build_ground(slope(), radius_m=200.0, width_mm=100.0, **options)  # type: ignore[arg-type]


# --- Buildings on the ground ---


def test_buildings_stand_on_their_lowest_ground() -> None:
    result = city([house("1", -100, -20, -60, 20, height="40"), house("2", 60, -20, 100, 20)])
    ground = ground_for(result, slope())
    feet = dict(
        zip((b.osm_id for b in result.buildings), building_feet(result.buildings, ground))  # noqa: B905
    )
    assert feet["way/1"] == pytest.approx(3.75, abs=0.05)
    # 9 m are 2.25 mm. The ground rises by 1.5 mm below the house, so 1 mm needs a small lift.
    assert feet["way/2"] == pytest.approx(9.75 + 0.25, abs=0.05)

    mesh = build_blocks_mesh(result, ground=ground)
    assert mesh.is_watertight
    assert mesh.bounds[1][2] == pytest.approx(2.5 + 15.0, abs=0.05)


def test_uphill_building_shows_above_a_taller_neighbour_that_overlaps_it() -> None:
    downhill = house("1", -100, -20, -20, 20, height="24")
    uphill = house("2", -40, -20, 100, 20, height="20")
    result = city([downhill, uphill], uneven_ground=True)
    ground = ground_for(result, slope())
    assert build_blocks_mesh(result, ground=ground).is_watertight
    mesh = build_blocks_layers(result, ground=ground)["buildings"]
    assert mesh.is_watertight
    # The uphill roof is higher, and it covers the overlap at 40 mm to 45 mm.
    top = mesh.bounds[1][2]
    roof = mesh.vertices[mesh.vertices[:, 2] > top - 0.01]
    assert roof[:, 0].min() == pytest.approx(40.0, abs=0.1)
    profile = horizon_profile(result, bearing_deg=0.0, base_mm=2.5, ground=ground)
    assert profile.contains(box(41, 1, 44, top - 0.1))


def test_parts_of_a_building_share_a_level() -> None:
    outline = house("1", -80, -40, 80, 40, height="60")
    parts = [house("2", -80, -40, 0, 40, height="30"), house("3", 0, -40, 80, 40, height="60")]
    result = city([outline], part_features=parts)
    feet = building_feet(result.buildings, ground_for(result, slope()))
    assert len(feet) == 2
    assert feet[0] == feet[1]


def test_water_is_level_and_the_shore_is_not_below_it() -> None:
    lake = feature("water", -60, -60, 60, 60)
    # A bridge splits the lake, and both halves keep one level.
    bridge = RawFeature(
        "way/8",
        "roads",
        [[(LON, LAT - 150 / KY), (LON, LAT + 150 / KY)]],
        [],
        {"highway": "residential", "bridge": "yes"},
    )
    result = city([house("1", 100, 100, 140, 140)], water_features=[lake], road_features=[bridge])
    assert result.water is not None and len(result.water.geoms) == 2
    ground = ground_for(result, slope())
    layers = build_blocks_layers(result, ground=ground)
    water = layers["water"]
    assert water.is_watertight
    level = 2.5 + ground.range_below(result.water)[0]
    assert water.bounds[:, 2] == pytest.approx([level - 0.6, level], abs=0.01)
    assert water.volume == pytest.approx(result.water.area * 0.6, rel=0.01)


@pytest.mark.parametrize("style", terrain.TERRAIN_STYLES)
@pytest.mark.parametrize("shape", ["square", "circle", "octagon"])
def test_terrain_files_are_watertight(shape: str, style: str, tmp_path: Path) -> None:
    buildings = [
        house("1", -150, -40, -90, 0, height="30"),
        house("2", -90, 0, -40, 50, height="12"),
        house("3", 20, 20, 90, 70, height="25", roof__shape="gabled", roof__height="10"),
        house("4", 60, -120, 80, -100),
    ]
    result = city(
        buildings,
        shape=shape,
        water_features=[feature("water", -40, -120, 40, -40)],
        park_features=[feature("parks", -40, 50, 20, 120)],
        road_features=[feature("roads", -170, -170, 120, 130, highway="primary")],
    )
    plate = PlateStyle(frame_mm=5.0, label="HILL", wall_mount=True)
    for seed in range(3):
        ground = ground_for(result, hills(seed), style=style, step_mm=1.5)
        solid = build_blocks_mesh(result, base_mm=5.0, style=plate, ground=ground)
        export_mesh(solid, tmp_path / "a.stl")
        assert inspect_mesh(tmp_path / "a.stl").volume_mm3 > 0.0

        layers = build_blocks_layers(result, base_mm=5.0, style=plate, ground=ground)
        assert set(layers) == {"base", "water", "roads", "parks", "buildings", "frame", "label"}
        export_scene_3mf(layers, tmp_path / "a.3mf")
        assert inspect_mesh(tmp_path / "a.3mf").is_watertight
        # Recesses are open in the single solid and filled in the layers, nothing overlaps.
        recessed = layers["water"].volume + layers["roads"].volume
        total = sum(mesh.volume for mesh in layers.values())
        assert solid.volume == pytest.approx(total - recessed, rel=0.01)


def test_steps_have_level_treads() -> None:
    result = city([house("1", -150, 100, -140, 110)])
    ground = ground_for(result, slope(), style="steps", step_mm=2.0)
    mesh = build_blocks_layers(result, ground=ground)["base"]
    upward = mesh.face_normals[:, 2] > 0.01
    treads = np.unique(mesh.triangles_center[upward][:, 2].round(2))
    assert treads == pytest.approx([2.5, 4.5, 6.5, 8.5, 10.5, 12.5, 14.5, 16.5], abs=0.02)


def test_horizon_includes_the_hill() -> None:
    result = city([house("1", -20, -20, 20, 20, height="20")])
    ground = ground_for(result, slope())
    from_south = horizon_profile(result, bearing_deg=0.0, base_mm=2.5, ground=ground)
    # Looking north the hill rises to the right. Looking south it rises to the left.
    assert from_south.contains(box(99, 1, 99.5, 17.0))
    assert not from_south.intersects(box(0.5, 4, 1, 10))
    from_north = horizon_profile(result, bearing_deg=180.0, base_mm=2.5, ground=ground)
    assert from_north.contains(box(0.5, 1, 1, 17.0))
    assert build_horizon_mesh(result, bearing_deg=30.0, ground=ground).is_watertight


# --- Interfaces ---


@pytest.mark.parametrize("name", ["hill.stl", "hill.3mf"])
def test_cli_terrain(
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "skyline_3d.core.pipeline.fetch_elevation", lambda *args, **options: slope()
    )
    out = tmp_path / name
    assert main([*OFFLINE, "--layers", "--terrain-scale", "0.5", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Terrain:    60 m relief, 12.0 mm on the model" in text
    assert "Copernicus" in text
    assert inspect_mesh(out).is_watertight


def test_missing_elevation_falls_back_to_a_flat_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("skyline_3d.core.pipeline.fetch_elevation", lambda *args, **options: None)
    assert main([*OFFLINE, "--out", str(tmp_path / "flat.stl")]) == 0
    assert "the base is flat" in capsys.readouterr().out
    result = build_model(
        38.4237, 27.1428, tmp_path / "b.stl", radius_m=200, input_osm=FIXTURE, terrain=True
    )
    assert result.ground is None


def test_terrain_options_need_terrain(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command = [value for value in OFFLINE if value != "--terrain"]
    command += ["--terrain-style", "steps", "--out", str(tmp_path / "a.stl")]
    assert main(command) == 1
    assert "--terrain" in capsys.readouterr().err
