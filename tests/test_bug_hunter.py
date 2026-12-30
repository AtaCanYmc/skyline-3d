"""Regression and adversarial edge-case tests from bug-hunter audit."""

from __future__ import annotations

import argparse
import io
import json
import math
import struct
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest
import trimesh
from shapely.geometry import Polygon, box

from skyline_3d import completion
from skyline_3d import recipe as recipe_mod
from skyline_3d.cli import _add_build_options, main
from skyline_3d.core import (
    area,
    coastline,
    data_file,
    normalize,
    palette,
    pipeline,
    places,
    plate,
    preview,
    print_report,
    render,
    roofs,
    tiles,
)
from skyline_3d.core import terrain as terrain_mod
from skyline_3d.core.export import MeshReport
from skyline_3d.core.normalize import NormalizationResult


def _build_minimal_tiff_header(
    *,
    width: int = 16,
    height: int = 16,
    block: int = 16,
    lon_step: float = 0.001,
    lat_step: float = 0.001,
) -> bytes:
    """Construct a minimal little-endian COG GeoTIFF header for parser edge-case testing."""
    buf = bytearray(512)
    buf[0:4] = b"II*\x00"
    struct.pack_into("<I", buf, 4, 8)
    # 12 IFD entries
    entries = [
        (256, 4, 1, width),
        (257, 4, 1, height),
        (258, 3, 1, 32),
        (259, 3, 1, 8),
        (317, 3, 1, 3),
        (322, 4, 1, block),
        (323, 4, 1, block),
        (324, 4, 1, 256),
        (325, 4, 1, 64),
        (339, 3, 1, 3),
        (33550, 12, 3, 300),
        (33922, 12, 6, 340),
    ]
    struct.pack_into("<H", buf, 8, len(entries))
    for i, (tag, kind, count, val) in enumerate(entries):
        struct.pack_into("<HHII", buf, 10 + 12 * i, tag, kind, count, val)
    struct.pack_into("<3d", buf, 300, lon_step, lat_step, 0.0)
    struct.pack_into("<6d", buf, 340, 0.0, 0.0, 0.0, 27.0, 39.0, 0.0)
    return bytes(buf)


def test_pipeline_validates_width_and_radius_before_engrave_credit(tmp_path: Path) -> None:
    out = tmp_path / "out.stl"
    with pytest.raises(ValueError, match="width_mm"):
        pipeline.build_model(38.4, 27.1, out, width_mm=0.0, engrave_credit=True)
    with pytest.raises(ValueError, match="radius"):
        pipeline.build_model(38.4, 27.1, out, radius_m=0.0, engrave_credit=True)
    with pytest.raises(ValueError, match="width_mm"):
        pipeline.build_model(38.4, 27.1, out, width_mm=math.nan, engrave_credit=True)


def test_build_result_default_height_percent_zero_buildings() -> None:
    empty_city = NormalizationResult(
        buildings=[],
        scale_mm_per_m=0.4,
        width_mm=100.0,
        depth_mm=100.0,
        utm_epsg=32635,
        total_input=0,
        missing_height_count=0,
        filtered_count=0,
    )
    report = MeshReport(
        path=None,
        is_watertight=True,
        volume_mm3=1.0,
        bounds_min_mm=(0.0, 0.0, 0.0),
        bounds_max_mm=(1.0, 1.0, 1.0),
        extents_mm=(1.0, 1.0, 1.0),
        triangle_count=12,
        vertex_count=8,
    )
    res = pipeline.BuildResult(built=report, city=empty_city)
    assert res.default_height_percent == 0.0


def test_terrain_parse_tile_header_rejects_zero_block_or_step() -> None:
    bad_block = _build_minimal_tiff_header(block=0)
    with pytest.raises(terrain_mod.TerrainError, match="invalid tile dimensions"):
        terrain_mod.parse_tile_header(bad_block)

    bad_step = _build_minimal_tiff_header(lon_step=0.0)
    with pytest.raises(terrain_mod.TerrainError, match="invalid tile dimensions"):
        terrain_mod.parse_tile_header(bad_step)

    bad_width = _build_minimal_tiff_header(width=1)
    with pytest.raises(terrain_mod.TerrainError, match="invalid tile dimensions"):
        terrain_mod.parse_tile_header(bad_width)


def test_terrain_request_handles_404_500_and_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_404(req: object, timeout: float) -> object:
        raise urllib.error.HTTPError("https://example.test", 404, "Not Found", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", raise_404)
    assert terrain_mod._request("https://example.test", 0, 10, 5.0) is None

    def raise_500(req: object, timeout: float) -> object:
        raise urllib.error.HTTPError("https://example.test", 500, "Server Err", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", raise_500)
    with pytest.raises(terrain_mod.TerrainError, match="server error 500"):
        terrain_mod._request("https://example.test", 0, 10, 5.0)

    def raise_os(req: object, timeout: float) -> object:
        raise OSError("connection reset")

    monkeypatch.setattr(urllib.request, "urlopen", raise_os)
    with pytest.raises(terrain_mod.TerrainError, match="download failed"):
        terrain_mod._request("https://example.test", 0, 10, 5.0)


def test_terrain_cache_write_failure_cleans_up_tmp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        terrain_mod,
        "_read_tile",
        lambda south, west, lats, lons, timeout: np.full(lats.shape, 10.0),
    )

    def fail_replace(self: Path, target: Path) -> Path:
        raise OSError("read-only filesystem")

    monkeypatch.setattr(Path, "replace", fail_replace)
    grid = terrain_mod.fetch_elevation(38.4, 27.1, 200.0, cache_dir=tmp_path, use_cache=True)
    assert grid is not None
    # Ensure no leaked .tmp file remains in cache_dir.
    assert list(tmp_path.glob("*.tmp")) == []


def test_build_ground_validates_grid_and_dimensions() -> None:
    valid_grid = np.linspace(0.0, 50.0, 24 * 24).reshape(24, 24)
    with pytest.raises(ValueError, match="radius"):
        terrain_mod.build_ground(valid_grid, radius_m=0.0, width_mm=160.0)
    with pytest.raises(ValueError, match="width_mm"):
        terrain_mod.build_ground(valid_grid, radius_m=200.0, width_mm=-10.0)
    with pytest.raises(ValueError, match="elevation grid shape"):
        terrain_mod.build_ground(np.zeros((4, 4)), radius_m=200.0, width_mm=160.0)
    with pytest.raises(ValueError, match="elevation grid shape"):
        terrain_mod.build_ground(np.zeros((24, 20)), radius_m=200.0, width_mm=160.0)


def test_roofs_degenerate_footprint_and_zero_height_stagger() -> None:
    collinear = Polygon([(0.0, 0.0), (5.0, 0.0), (10.0, 0.0), (0.0, 0.0)])
    with pytest.raises(ValueError, match="degenerate|zero-width"):
        roofs.roof_span(collinear)

    zero_roof = roofs.Roof(shape="gabled", height_mm=0.0, points=((0.0, 0.0, 0.0),))
    assert roofs.stagger_roof(zero_roof, 5) == zero_roof


def test_coastline_handles_non_convex_area_multi_intersection() -> None:
    # C-shaped non-convex area where a single coastline segment crosses twice (MultiLineString).
    c_shape = box(0.0, 0.0, 20.0, 20.0).difference(box(0.0, 6.0, 12.0, 14.0))
    # Coastline runs south-to-north at x=5 (left=west=land, right=east=sea).
    sea = coastline.sea_from_coastlines([[(5.0, -2.0), (5.0, 22.0)]], c_shape)
    assert sea is not None
    assert sea.area == pytest.approx(c_shape.difference(box(0.0, 0.0, 5.0, 20.0)).area, rel=1e-2)


def test_print_report_rejects_empty_parts() -> None:
    with pytest.raises(ValueError, match="empty model"):
        print_report.print_report({})


def test_preview_html_escapes_script_tag_and_rejects_empty(tmp_path: Path) -> None:
    colors = palette.parse_palette(None)
    with pytest.raises(ValueError, match="empty model"):
        preview.render_preview_html(
            {}, tmp_path / "empty.html", colors=colors, title="t", credit="c"
        )

    zero_mesh = trimesh.Trimesh(vertices=[[0, 0, 0], [0, 0, 0], [0, 0, 0]], faces=[[0, 1, 2]])
    with pytest.raises(ValueError, match="zero-size"):
        preview.render_preview_html(
            {"buildings": zero_mesh}, tmp_path / "zero.html", colors=colors, title="t", credit="c"
        )

    box_mesh = trimesh.creation.box((10.0, 10.0, 5.0))
    out_html = preview.render_preview_html(
        {"</script><img src=x>": box_mesh},
        tmp_path / "safe.html",
        colors={"</script><img src=x>": "#FFFFFF"},
        title="</script>",
        credit="</script>",
    )
    html_text = out_html.read_text(encoding="utf-8")
    # Embedded JSON must not contain a raw </script> closing tag.
    assert '"</script>' not in html_text
    assert r"<\/script>" in html_text


def test_render_image_rejects_empty_and_backface_only() -> None:
    colors = palette.parse_palette(None)
    with pytest.raises(ValueError, match="empty model"):
        render.render_image({}, colors)
    with pytest.raises(ValueError, match="no triangles"):
        render.render_image({"buildings": trimesh.Trimesh()}, colors)


def test_plate_validation_edge_cases() -> None:
    for bad_w in (0.0, -5.0, math.nan, math.inf):
        with pytest.raises(ValueError, match="width_mm"):
            plate.plate_outline("square", bad_w)
    with pytest.raises(ValueError, match="at least one line"):
        plate.back_text_geometry((), 160.0)


def test_cli_inspect_omits_blank_line_when_no_checks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A thin horizontal triangle plate with no vertical walls has no thin-wall report.
    flat = trimesh.creation.box((10.0, 10.0, 0.2))
    p = tmp_path / "flat.stl"
    flat.export(str(p), file_type="stl")
    code = main(["inspect", str(p)])
    assert code == 0
    out = capsys.readouterr().out
    assert not out.endswith("\n\n")


def test_places_endpoint_query_merging_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="Invalid geocoder URL"):
        places.find_place("Izmir", endpoint="https://", cache_dir=tmp_path)

    seen_urls: list[str] = []

    def fake_request(url: str, timeout: float) -> bytes:
        seen_urls.append(url)
        return (
            b'[{"display_name": "Izmir, TR", "lat": "38.42", "lon": "27.14", '
            b'"osm_type": "relation", "osm_id": 1}]'
        )

    monkeypatch.setattr(places, "_request", fake_request)
    res = places.find_place(
        "Izmir",
        endpoint="https://geo.example/search?email=test@example.com",
        cache_dir=tmp_path,
        use_cache=False,
    )
    assert res.name == "Izmir, TR"
    assert len(seen_urls) == 1
    assert seen_urls[0].count("?") == 1
    assert "&q=Izmir" in seen_urls[0]


def test_places_request_http_network_and_cache_write_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(places, "MIN_INTERVAL_S", 0.0)

    def raise_http(req: object, timeout: float) -> object:
        raise urllib.error.HTTPError("https://geo.example", 503, "Busy", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", raise_http)
    with pytest.raises(places.PlaceError, match="HTTP 503"):
        places._request("https://geo.example/search?q=x", 5.0)

    def raise_os(req: object, timeout: float) -> object:
        raise OSError("network unreachable")

    monkeypatch.setattr(urllib.request, "urlopen", raise_os)
    with pytest.raises(places.PlaceError, match="network unreachable"):
        places._request("https://geo.example/search?q=x", 5.0)

    monkeypatch.setattr(
        places,
        "_request",
        lambda url, timeout: b'[{"display_name": "Konak", "lat": "38.4", "lon": "27.1"}]',
    )

    def fail_write(path: Path, payload: dict[str, object]) -> None:
        raise OSError("read-only")

    monkeypatch.setattr(places, "_write_cache", fail_write)
    p = places.find_place("Konak", cache_dir=tmp_path, use_cache=True)
    assert p.name == "Konak"


def test_tiles_empty_meshes_and_non_finite_base() -> None:
    layout = tiles.parse_tiles("2x2", "4x2")
    with pytest.raises(ValueError, match="need a base"):
        tiles.validate_tiles(
            layout, size=(100.0, 100.0), footprint=box(0, 0, 100, 100), base_mm=math.nan
        )
    with pytest.raises(ValueError, match="empty model"):
        tiles.split_tiles({}, tiles.parse_tiles("2x2"), footprint=box(0, 0, 100, 100), base_mm=2.5)


def test_area_outline_rejects_invalid_radius() -> None:
    bad_area = area.Area(lat=38.4, lon=27.1, radius_m=0.0, outline_m=box(-10.0, -10.0, 10.0, 10.0))
    with pytest.raises(ValueError, match="area radius"):
        area.area_outline(bad_area, 160.0)


def test_recipe_rejects_duplicate_underscore_and_hyphen_keys(tmp_path: Path) -> None:
    dup = tmp_path / "dup.toml"
    dup.write_text('base_mm = 3.0\nbase-mm = 4.0\nout = "city.stl"\n', encoding="utf-8")
    with pytest.raises(recipe_mod.RecipeError, match="duplicate option"):
        recipe_mod.read_recipe(dup, _add_build_options)


def test_data_file_rejects_damaged_entry_and_cleans_tmp_on_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    damaged = tmp_path / "damaged.json"
    damaged.write_text(
        json.dumps({data_file.FORMAT_KEY: data_file.FORMAT_VERSION, "map": "not-a-dict"}),
        encoding="utf-8",
    )
    df = data_file.DataFile(damaged)
    with pytest.raises(data_file.DataFileError, match="damaged 'map' entry"):
        df.get("map", {"lat": 38.4}, lambda: {})

    # Damaged place value inside DataFile raises DataFileError instead of KeyError/TypeError.
    bad_place = tmp_path / "bad_place.json"
    bad_place.write_text(
        json.dumps(
            {
                data_file.FORMAT_KEY: data_file.FORMAT_VERSION,
                "place": {"request": {"name": "Izmir"}, "value": {"wrong": 1}},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(data_file.DataFileError, match="damaged 'place' entry"):
        places.find_place("Izmir", data=data_file.DataFile(bad_place))

    # Write failure must not leak a .tmp file.
    fresh = tmp_path / "fresh.json"

    def fail_replace(self: Path, target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="disk full"):
        data_file.DataFile(fresh).get("map", {"a": 1}, lambda: {"ok": True})
    assert list(tmp_path.glob("*.tmp")) == []


def test_completion_script_rejects_unknown_shell() -> None:
    with pytest.raises(ValueError, match="Unsupported shell"):
        completion.completion_script("powershell", argparse.ArgumentParser(), {})


def test_close_gaps_zero_min_wall_returns_original() -> None:
    square = box(0.0, 0.0, 10.0, 10.0)
    assert normalize._close_gaps(square, 0.0) is square
