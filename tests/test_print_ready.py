"""Previews, print checks and the engraved credit."""

from __future__ import annotations

import base64
import json
import re
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
import trimesh

from skyline_3d.cli import main
from skyline_3d.core import build_model, inspect_print
from skyline_3d.core.export import export_mesh, export_scene_3mf
from skyline_3d.core.lettering import text_strokes
from skyline_3d.core.palette import parse_palette
from skyline_3d.core.plate import back_text_geometry
from skyline_3d.core.print_report import fits_bed, parse_bed, print_report
from skyline_3d.core.render import IMAGE_SIZE, hex_to_rgb, rasterize, render_image

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
BUILD = ["build", "--lat", "38.4237", "--lon", "27.1428", "--radius", "200"]
BUILD += ["--input-osm", str(FIXTURE)]


def block(size: tuple[float, float, float], corner: tuple[float, float, float]) -> trimesh.Trimesh:
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(np.array(corner) + np.array(size) / 2.0)
    return mesh


def read_png(path: Path) -> np.ndarray:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    position, body, size = 8, b"", (0, 0)
    while position < len(data):
        length, kind = struct.unpack_from(">I4s", data, position)
        content = data[position + 8 : position + 8 + length]
        checksum = struct.unpack_from(">I", data, position + 8 + length)[0]
        assert checksum == zlib.crc32(kind + content)
        if kind == b"IHDR":
            size = struct.unpack_from(">II", content)
        elif kind == b"IDAT":
            body += content
        position += 12 + length
    lines = np.frombuffer(zlib.decompress(body), dtype=np.uint8).reshape(size[1], -1)
    assert (lines[:, 0] == 2).all()
    return np.cumsum(lines[:, 1:], axis=0, dtype=np.uint8).reshape(size[1], size[0], 3)


# --- Pictures ---


def test_rasterizer_keeps_the_nearest_triangle() -> None:
    square = np.array([[[0, 0], [8, 0], [0, 8]], [[8, 0], [8, 8], [0, 8]]], dtype=float)
    small = np.array([[[2, 2], [6, 2], [2, 6]]], dtype=float)
    corners = np.concatenate([square, small])
    near = np.array([[1.0] * 3, [1.0] * 3, [2.0] * 3])
    owner, nearness = rasterize(corners, near, 8, 8)
    owner = owner.reshape(8, 8)
    assert (owner >= 0).all()
    assert owner[3, 3] == 2 and nearness.reshape(8, 8)[3, 3] == 2.0
    assert owner[0, 0] == 0 and owner[7, 7] == 1

    behind, _ = rasterize(corners, near * [[1], [1], [0.25]], 8, 8)
    assert 2 not in behind


def test_image_shows_layers_in_their_colors() -> None:
    layers = {
        "base": block((100, 100, 5), (0, 0, 0)),
        "buildings": block((40, 40, 30), (30, 30, 5)),
    }
    image = render_image(layers, {"base": "#FF0000", "buildings": "#0000FF"})
    assert image.shape == (IMAGE_SIZE[1], IMAGE_SIZE[0], 3)
    red, green, blue = image.astype(int).transpose(2, 0, 1)
    is_base, is_building = (red > 90) & (blue < 10), (blue > 100) & (red < 10) & (green < 10)
    assert 0.1 < is_base.mean() < 0.7
    assert 0.05 < is_building.mean() < 0.4
    # The block stands in the middle, above the front of the plate.
    assert np.flatnonzero(is_building.any(axis=1)).min() < np.flatnonzero(is_base.any(axis=1)).min()
    # The corners show the background.
    assert np.abs(image[0, 0] / 255.0 - hex_to_rgb("#0F4A58")).max() < 0.01


@pytest.mark.parametrize("mode", ["blocks", "horizon"])
def test_png_preview_file(mode: str, tmp_path: Path) -> None:
    picture = tmp_path / "new" / "city.png"
    command = [*BUILD, "--mode", mode, "--preview", str(picture)]
    assert main([*command, "--out", str(tmp_path / "a.stl")]) == 0
    image = read_png(picture)
    assert image.shape == (IMAGE_SIZE[1], IMAGE_SIZE[0], 3)
    assert len(np.unique(image.reshape(-1, 3), axis=0)) > 20


# --- Browser page ---


def test_html_preview_holds_the_whole_model(tmp_path: Path) -> None:
    out, page = tmp_path / "city.3mf", tmp_path / "city.html"
    result = build_model(
        38.4237,
        27.1428,
        out,
        radius_m=200,
        input_osm=FIXTURE,
        layers=True,
        frame_mm=5,
        label="A/B'(1)",
        palette="night",
        preview=page,
    )
    text = page.read_text(encoding="utf-8")
    # Nothing is loaded from a network, and the title cannot break out of its element.
    assert not re.search(r"(src|href)=|https?://", text)
    assert "A/B&#x27;(1)" in text
    assert "OpenStreetMap contributors" in text
    assert "$$" not in text

    model = json.loads(re.search(r'type="application/json">(.*?)</script>', text, re.S)[1])
    data = zlib.decompress(base64.b64decode(model["data"]))
    assert sum(layer["indices"] for layer in model["layers"]) == 3 * result.report.triangle_count
    assert model["size"] == pytest.approx(result.report.extents_mm, abs=0.01)
    colors = {layer["name"]: layer["color"] for layer in model["layers"]}
    assert colors["buildings"] == pytest.approx(hex_to_rgb(parse_palette("night")["buildings"]))
    volume = 0.0
    for layer in model["layers"]:
        points = np.frombuffer(data, "<u2", layer["vertices"] * 3, layer["positionOffset"])
        faces = np.frombuffer(data, "<u4", layer["indices"], layer["indexOffset"])
        mesh = trimesh.Trimesh(points.reshape(-1, 3) * model["step"], faces.reshape(-1, 3))
        volume += mesh.volume
    assert volume == pytest.approx(result.report.volume_mm3, rel=1e-3)


def test_unknown_preview_format_is_rejected_before_any_work(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "a.stl"
    assert main([*BUILD, "--preview", str(tmp_path / "a.gif"), "--out", str(out)]) == 1
    assert "Unsupported preview format '.gif'" in capsys.readouterr().err
    assert not out.exists()


# --- Print checks ---


def test_bed_size() -> None:
    assert parse_bed("220X180x250") == (220.0, 180.0, 250.0)
    assert fits_bed((170.0, 200.0, 20.0), (220.0, 180.0, 250.0))
    assert not fits_bed((190.0, 200.0, 20.0), (220.0, 180.0, 250.0))
    assert not fits_bed((100.0, 100.0, 251.0), (220.0, 180.0, 250.0))
    for spec in ("", "220x220", "axbxc", "0x1x1", "nanx1x1", "1x1x1x1"):
        with pytest.raises(ValueError, match="Invalid bed size"):
            parse_bed(spec)


def test_thinnest_wall_and_levels(tmp_path: Path) -> None:
    plate = block((60, 60, 2), (0, 0, 0))
    walls = trimesh.util.concatenate(
        [block((20, 20, 8), (5, 5, 2)), block((1.2, 20, 10), (40, 20, 2))]
    )
    checks = print_report({"base": plate, "buildings": walls}, bed=(100.0, 100.0, 100.0))
    assert checks.thinnest_wall_mm == pytest.approx(1.2, abs=1e-3)
    assert checks.thinnest_wall_at_mm is not None
    assert 40.0 <= checks.thinnest_wall_at_mm[0] <= 41.2
    assert [level.z_mm for level in checks.flat_levels] == [2.0, 10.0]
    assert checks.part_volumes_mm3["buildings"] == pytest.approx(3200 + 240)
    assert checks.fits_bed is True

    export_mesh(plate, tmp_path / "plate.stl")
    _, alone = inspect_print(tmp_path / "plate.stl")
    assert alone.thinnest_wall_mm is None or alone.thinnest_wall_mm > 9.0
    assert alone.fits_bed is None


def test_thin_walls_are_found_in_every_part() -> None:
    wide = block((60, 60, 2), (0, 0, 0))
    thin = block((0.3, 20, 10), (40, 20, 2))
    # A file from another program can use any names.
    assert print_report({"plate": wide, "wall": thin}).thinnest_wall_mm == pytest.approx(0.3)
    # The same object can be placed several times, which read_parts numbers by node.
    tower = block((20, 20, 8), (5, 5, 2))
    placed = print_report({"base": wide, "buildings": tower, "buildings (n2)": thin})
    assert placed.thinnest_wall_mm == pytest.approx(0.3)
    # Thin lettering next to buildings is intended and does not count.
    assert print_report({"buildings": tower, "label": thin}).thinnest_wall_mm is None


def test_low_steps_and_pointed_corners_are_not_walls() -> None:
    from shapely.geometry import Polygon

    from skyline_3d.core.mesh_blocks import extrude_polygon, to_trimesh

    wedge = extrude_polygon(Polygon([(0, 0), (30, 0), (0, 9)]), z_bottom=0.0, height=5.0)
    assert wedge is not None
    report = print_report({"model": to_trimesh(wedge)})
    assert report.thinnest_wall_mm is None
    low = print_report({"model": block((0.3, 20, 0.5), (0, 0, 0))})
    assert low.thinnest_wall_mm is None


def test_inspect_prints_the_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    layers = {
        "base": block((60, 60, 2), (0, 0, 0)),
        "buildings": block((3, 20, 8), (5, 5, 2)),
    }
    out = tmp_path / "a.3mf"
    export_scene_3mf(layers, out)
    assert main(["inspect", str(out), "--bed", "50x220x250"]) == 0
    text = capsys.readouterr().out
    assert "base 7.2" in text and "buildings 0.5" in text
    assert "Thin wall:  3.00 mm" in text
    assert "Levels:     2.00 mm" in text
    assert "does not fit 50x220x250 mm" in text

    assert main(["inspect", str(out), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["is_watertight"] is True
    assert data["print"]["fits_bed"] is None


# --- Engraved credit ---


def test_back_text_is_mirrored_and_centered() -> None:
    geometry = back_text_geometry(("L",), 160.0)
    west, south, east, north = geometry.bounds
    assert (west + east) / 2.0 == pytest.approx(80.0, abs=0.05)
    assert (south + north) / 2.0 == pytest.approx(80.0, abs=0.05)
    # Seen from above, the upright stroke of the L is on the right.
    assert geometry.centroid.x > 80.0
    assert text_strokes("©")


@pytest.mark.parametrize("name", ["a.stl", "a.3mf"])
@pytest.mark.parametrize("shape", ["square", "circle", "octagon"])
def test_engraved_model_is_watertight(name: str, shape: str, tmp_path: Path) -> None:
    options = {"radius_m": 200, "input_osm": FIXTURE, "layers": True, "shape": shape}
    options |= {"base_mm": 5.0, "wall_mount": True, "frame_mm": 5.0}
    plain = build_model(38.4237, 27.1428, tmp_path / f"plain-{name}", **options)
    engraved = build_model(38.4237, 27.1428, tmp_path / name, engrave_credit=True, **options)
    report, _ = inspect_print(tmp_path / name)
    assert report.is_watertight
    assert engraved.report.extents_mm == pytest.approx(plain.report.extents_mm, abs=1e-3)
    removed = plain.report.volume_mm3 - engraved.report.volume_mm3
    text = back_text_geometry(("© OpenStreetMap contributors", "1:2500  38.4237°N 27.1428°E"), 160)
    assert removed == pytest.approx(text.area * 0.4, rel=0.01)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--base-mm", "1.2"], "at least 1.5 mm"),
        (["--width-mm", "40"], "too small for the engraved credit"),
        (["--mode", "horizon"], "--engrave-credit"),
    ],
)
def test_credit_that_cannot_be_engraved(
    options: list[str], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command = [*BUILD, *options, "--engrave-credit", "--out", str(tmp_path / "a.stl")]
    assert main(command) == 1
    assert message in capsys.readouterr().err
