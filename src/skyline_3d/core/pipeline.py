"""End-to-end model build shared by every interface."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from shapely.errors import ShapelyError

from skyline_3d.core.export import (
    MeshReport,
    export_mesh,
    export_scene_3mf,
    validate_output_path,
)
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.normalize import DEFAULT_HEIGHT_M, NormalizationResult, normalize_buildings
from skyline_3d.core.osm import fetch_map_data
from skyline_3d.core.preview import render_preview_svg

# Failures an interface should report as a message rather than a traceback. The project's own
# exceptions derive from RuntimeError or ValueError.
EXPECTED_ERRORS = (RuntimeError, ValueError, OSError, ShapelyError)


@dataclass(frozen=True, slots=True)
class BuildResult:
    """Exported mesh metrics together with the city they were built from."""

    report: MeshReport
    city: NormalizationResult

    @property
    def default_height_percent(self) -> float:
        """Share of buildings without a usable height tag."""
        return 100.0 * self.city.missing_height_count / len(self.city.buildings)


def build_model(
    lat: float,
    lon: float,
    out: Path,
    *,
    radius_m: float = 500.0,
    width_mm: float = 160.0,
    base_mm: float = 2.5,
    min_wall_mm: float = 0.8,
    z_scale: float = 1.0,
    default_height_m: float = DEFAULT_HEIGHT_M,
    layers: bool = False,
    preview: Path | None = None,
    input_osm: Path | None = None,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    allow_non_manifold: bool = False,
) -> BuildResult:
    """Fetch OSM data around a point and export a printable STL or 3MF model."""
    file_type = validate_output_path(out)

    map_data = fetch_map_data(
        lat,
        lon,
        radius_m,
        cache_dir=cache_dir,
        use_cache=use_cache,
        fixture_path=input_osm,
        include_layers=layers,
    )
    # A local input file can contain context features even when layers are off.
    city = normalize_buildings(
        map_data.buildings,
        lat=lat,
        lon=lon,
        radius_m=radius_m,
        width_mm=width_mm,
        min_wall_mm=min_wall_mm,
        default_height_m=default_height_m,
        z_scale=z_scale,
        water_features=map_data.water if layers else None,
        park_features=map_data.parks if layers else None,
        road_features=map_data.roads if layers else None,
    )

    if preview is not None:
        render_preview_svg(city, preview)

    if layers and file_type == "3mf":
        report = export_scene_3mf(
            build_blocks_layers(city, base_mm=base_mm), out, allow_non_manifold=allow_non_manifold
        )
    else:
        report = export_mesh(
            build_blocks_mesh(city, base_mm=base_mm), out, allow_non_manifold=allow_non_manifold
        )
    return BuildResult(report=report, city=city)
