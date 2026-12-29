"""Tests for water, park, and road context layers, multi-object 3MF, and SVG preview."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import trimesh

from skyline_3d.cli import main
from skyline_3d.core import osm
from skyline_3d.core.export import (
    MeshValidationError,
    export_mesh,
    export_scene_3mf,
    inspect_mesh,
)
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.normalize import normalize_buildings
from skyline_3d.core.preview import render_preview_svg


def _sample_layers_payload() -> dict[str, object]:
    return {
        "version": 0.6,
        "elements": [
            # Building in center-left
            {
                "type": "way",
                "id": 100,
                "geometry": [
                    {"lat": 38.42350, "lon": 27.14240},
                    {"lat": 38.42350, "lon": 27.14275},
                    {"lat": 38.42380, "lon": 27.14275},
                    {"lat": 38.42380, "lon": 27.14240},
                    {"lat": 38.42350, "lon": 27.14240},
                ],
                "tags": {"building": "yes", "height": "20"},
            },
            # Water pond in bottom-right
            {
                "type": "way",
                "id": 200,
                "geometry": [
                    {"lat": 38.42300, "lon": 27.14300},
                    {"lat": 38.42300, "lon": 27.14360},
                    {"lat": 38.42340, "lon": 27.14360},
                    {"lat": 38.42340, "lon": 27.14300},
                    {"lat": 38.42300, "lon": 27.14300},
                ],
                "tags": {"natural": "water"},
            },
            # Park in top-right (as multipolygon relation)
            {
                "type": "relation",
                "id": 300,
                "members": [
                    {
                        "type": "way",
                        "role": "outer",
                        "geometry": [
                            {"lat": 38.42390, "lon": 27.14290},
                            {"lat": 38.42390, "lon": 27.14360},
                            {"lat": 38.42430, "lon": 27.14360},
                            {"lat": 38.42430, "lon": 27.14290},
                            {"lat": 38.42390, "lon": 27.14290},
                        ],
                    }
                ],
                "tags": {"leisure": "park"},
            },
            # Primary road running north-south
            {
                "type": "way",
                "id": 400,
                "geometry": [
                    {"lat": 38.42280, "lon": 27.14282},
                    {"lat": 38.42450, "lon": 27.14282},
                ],
                "tags": {"highway": "primary"},
            },
        ],
    }


def test_overpass_query_and_parser_with_layers() -> None:
    q_default = osm.build_overpass_query(38.4237, 27.1428, 200.0)
    q_layers = osm.build_overpass_query(38.4237, 27.1428, 200.0, include_layers=True)
    assert 'natural"="water' not in q_default
    assert 'natural"="water' in q_layers
    assert 'leisure"="park' in q_layers
    assert 'highway"~' in q_layers
    assert osm.cache_key(q_default) != osm.cache_key(q_layers)

    data = osm.parse_overpass_map_data(_sample_layers_payload())
    assert len(data.buildings) == 1
    assert len(data.water) == 1
    assert len(data.parks) == 1
    assert len(data.roads) == 1


def test_layers_stl_relief_and_3mf_multi_object(tmp_path: Path) -> None:
    data = osm.parse_overpass_map_data(_sample_layers_payload())
    norm = normalize_buildings(
        data.buildings,
        lat=38.4237,
        lon=27.1428,
        radius_m=200.0,
        width_mm=160.0,
        water_features=data.water,
        park_features=data.parks,
        road_features=data.roads,
    )
    assert norm.water is not None and not norm.water.is_empty
    assert norm.parks is not None and not norm.parks.is_empty
    assert norm.roads is not None and not norm.roads.is_empty

    # Single-color STL with engraved water/roads + raised parks
    stl_mesh = build_blocks_mesh(norm, base_mm=2.5)
    stl_path = tmp_path / "layers.stl"
    export_mesh(stl_mesh, stl_path)
    stl_report = inspect_mesh(stl_path)
    assert stl_report.is_watertight is True
    assert stl_report.volume_mm3 > 0.0

    # Multi-object 3MF with separate named meshes per layer
    layers = build_blocks_layers(norm, base_mm=2.5)
    assert set(layers) == {"base", "water", "roads", "parks", "buildings"}
    for name, layer_mesh in layers.items():
        assert layer_mesh.is_watertight, f"layer {name} must be watertight"
        assert layer_mesh.volume > 0.0

    out_3mf = tmp_path / "layers.3mf"
    export_scene_3mf(layers, out_3mf)
    loaded = trimesh.load(str(out_3mf))
    assert isinstance(loaded, trimesh.Scene)
    assert set(loaded.geometry) == {"base", "water", "roads", "parks", "buildings"}

    # SVG preview includes all layers
    svg_path = render_preview_svg(norm, tmp_path / "preview.svg")
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "#60a5fa" in svg_text  # water
    assert "#86efac" in svg_text  # parks
    assert "#cbd5e1" in svg_text  # roads
    assert "#2563eb" in svg_text  # height-tagged building


def test_export_scene_3mf_errors(tmp_path: Path) -> None:
    box = trimesh.creation.box((10.0, 10.0, 2.0))
    with pytest.raises(ValueError, match=r"requires \.3mf"):
        export_scene_3mf({"base": box}, tmp_path / "bad.stl")
    with pytest.raises(MeshValidationError, match="empty layer"):
        export_scene_3mf({}, tmp_path / "empty.3mf")


def test_cli_layers_and_preview_flags(tmp_path: Path) -> None:
    fixture = tmp_path / "layers_osm.json"
    fixture.write_text(json.dumps(_sample_layers_payload()), encoding="utf-8")

    out_3mf = tmp_path / "city.3mf"
    preview_svg = tmp_path / "city.svg"
    code = main(
        [
            "build",
            "--lat",
            "38.4237",
            "--lon",
            "27.1428",
            "--radius",
            "200",
            "--layers",
            "--preview",
            str(preview_svg),
            "--input-osm",
            str(fixture),
            "--out",
            str(out_3mf),
        ]
    )
    assert code == 0
    assert out_3mf.exists()
    assert preview_svg.exists()
    loaded = trimesh.load(str(out_3mf))
    assert isinstance(loaded, trimesh.Scene)
    assert set(loaded.geometry) == {"base", "water", "roads", "parks", "buildings"}
