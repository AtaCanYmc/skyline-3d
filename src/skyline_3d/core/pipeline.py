"""End-to-end model build shared by every interface."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Collection
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from shapely.errors import ShapelyError
from shapely.geometry import Polygon

from skyline_3d.core.area import Area, area_outline, read_area
from skyline_3d.core.data_file import DataFile
from skyline_3d.core.export import (
    MeshReport,
    export_mesh,
    export_scene_3mf,
    validate_output_path,
    validate_parts,
)
from skyline_3d.core.inlays import build_inlays, inlay_paths, validate_inlays
from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh, estimated_roofs
from skyline_3d.core.mesh_horizon import (
    FOOT_DEPTH_FACTOR,
    build_horizon_layers,
    build_horizon_mesh,
    validate_horizon_options,
)
from skyline_3d.core.normalize import (
    DEFAULT_HEIGHT_M,
    DEFAULT_ROUTE_MM,
    NormalizationResult,
    normalize_buildings,
    validate_city_options,
)
from skyline_3d.core.options import ModelOptions
from skyline_3d.core.osm import fetch_map_data, fetch_overpass_payload, parse_overpass_map_data
from skyline_3d.core.palette import parse_palette
from skyline_3d.core.plate import (
    PlateStyle,
    Shape,
    back_layout,
    frame_text,
    plate_outline,
    solid_area,
    validate_plate_style,
)
from skyline_3d.core.preview import render_preview_html, render_preview_svg, validate_preview_path
from skyline_3d.core.print_report import parse_bed
from skyline_3d.core.projection import CityGrid, validate_coordinates
from skyline_3d.core.render import render_preview_png
from skyline_3d.core.route import read_gpx
from skyline_3d.core.terrain import (
    TERRAIN_CREDIT,
    Ground,
    build_ground,
    fetch_elevation,
    validate_terrain_options,
)
from skyline_3d.core.tiles import (
    AUTO,
    TileLayout,
    fit_tiles,
    parse_tiles,
    split_tiles,
    tile_path,
    validate_tiles,
)

DEFAULT_RADIUS_M = 500.0
MODES = ("blocks", "horizon")

# Failures an interface should report as a message rather than a traceback. The project's own
# exceptions derive from RuntimeError or ValueError.
EXPECTED_ERRORS = (RuntimeError, ValueError, OSError, ShapelyError)

OSM_CREDIT = "© OpenStreetMap contributors"


@dataclass(frozen=True, slots=True)
class BuildResult:
    """Exported mesh metrics together with the city they were built from."""

    # None after a dry run, which stops before the mesh. See also the report property.
    built: MeshReport | None
    city: NormalizationResult
    map_timestamp: str | None = None
    ground: Ground | None = None
    area: Area | None = None
    # One report per file when the model is cut into tiles. The report above covers all of it.
    tiles: tuple[MeshReport, ...] = ()
    # One report per file of loose pieces. The report above covers the city without them.
    inlays: tuple[MeshReport, ...] = ()
    # Whether text on the frame is longer than a tile, so that a cut runs through it.
    split_text: bool = False
    # Width and depth of the whole model, with its frame.
    size_mm: tuple[float, float] = (0.0, 0.0)
    # The model is this many times smaller than the city.
    scale: float = 0.0
    layout: TileLayout | None = None

    @property
    def report(self) -> MeshReport:
        """Metrics of the exported mesh."""
        if self.built is None:
            raise ValueError("A dry run builds no mesh, so it has no report.")
        return self.built

    @property
    def default_height_percent(self) -> float:
        """Share of buildings without a usable height tag."""
        if self.city.building_count == 0:
            return 0.0
        return 100.0 * self.city.missing_height_count / self.city.building_count

    def facts(self) -> dict[str, Any]:
        """Return the building counts and the origin of the data, for a JSON answer."""
        return {
            "building_count": self.city.building_count,
            "filtered_count": self.city.filtered_count,
            "default_height_percent": round(self.default_height_percent, 1),
            "default_height_m": round(self.city.default_height_m, 1),
            "height_sources": self.city.height_sources,
            "map_data_timestamp": self.map_timestamp,
            "terrain_relief_mm": 0.0 if self.ground is None else round(self.ground.relief_mm, 1),
            "terrain_credit": None if self.ground is None else TERRAIN_CREDIT,
        }

    def map_age_days(self, now: datetime | None = None) -> int | None:
        """Days since the server state that the map data comes from, or None if unknown."""
        try:
            taken = datetime.fromisoformat(self.map_timestamp or "")
        except ValueError:
            return None
        if taken.tzinfo is None:
            taken = taken.replace(tzinfo=UTC)
        return max(0, ((now or datetime.now(UTC)) - taken).days)


def _coordinates(lat: float, lon: float) -> str:
    north, east = "N" if lat >= 0 else "S", "E" if lon >= 0 else "W"
    return f"{abs(lat):.4f}°{north} {abs(lon):.4f}°{east}"


def _merge(flat: dict[str, Any], groups: Collection[ModelOptions]) -> dict[str, Any]:
    """Add the values of option groups to the keyword arguments of build_model()."""
    parameters = inspect.signature(build_model).parameters
    merged, owners = dict(flat), {}
    for group in groups:
        for field in fields(group):
            name = field.name
            if name in owners:
                raise TypeError(f"{type(group).__name__} was passed twice.")
            if flat[name] != parameters[name].default:
                raise TypeError(f"{name} was set as a keyword and in {type(group).__name__}.")
            owners[name] = group
            merged[name] = getattr(group, name)
    return merged


def build_model(
    lat: float | None,
    lon: float | None,
    out: Path,
    *groups: ModelOptions,
    radius_m: float | None = None,
    area: Path | dict[str, Any] | None = None,
    width_mm: float = 160.0,
    base_mm: float = 2.5,
    min_wall_mm: float = 0.8,
    z_scale: float = 1.0,
    default_height_m: float = DEFAULT_HEIGHT_M,
    estimate_heights: bool = False,
    vary_default_height: bool = False,
    min_tower_mm: float = 0.0,
    layers: bool = False,
    palette: str | None = None,
    inlay_gap_mm: float = 0.0,
    shape: str = "square",
    frame_mm: float = 0.0,
    label: str | None = None,
    sublabel: str | None = None,
    north_arrow: bool = False,
    scale_bar: bool = False,
    terrain: bool = False,
    terrain_scale: float = 1.0,
    terrain_style: str = "smooth",
    terrain_step_mm: float = 1.0,
    wall_mount: bool = False,
    engrave_credit: bool = False,
    rotate_deg: float = 0.0,
    highlight: Collection[str] = (),
    route: Path | None = None,
    route_mm: float = DEFAULT_ROUTE_MM,
    mode: str = "blocks",
    bearing_deg: float = 0.0,
    depth_mm: float = 6.0,
    tiles: str | None = None,
    tile_holes: str | None = None,
    bed: str | None = None,
    preview: Path | None = None,
    data: Path | None = None,
    input_osm: Path | None = None,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    allow_non_manifold: bool = False,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> BuildResult:
    """Fetch OSM data around a point and export a printable STL or 3MF model.

    An area is a GeoJSON file, or a GeoJSON object such as find_area(name).outline. It replaces
    lat, lon, radius_m and shape. Pass None as lat and lon with it.
    With tiles, out is the pattern for one file per tile, such as city-r1c2.stl. The value "auto"
    cuts the model into as few tiles as fit the bed, or writes out itself if it fits whole.
    With inlay_gap_mm, water, parks, roads and the route become loose pieces with this gap around
    them. They are written next to out, such as city-water.stl, and out has pockets for them.
    A dry run downloads the data and prepares the city, but builds no mesh and writes no file.
    A data file keeps the downloads. It is written once and read by every later build.
    Progress is called with a short text at the start of each step.

    Related options can also be passed as groups, for example
    build_model(lat, lon, out, PlateOptions(frame_mm=5, label="Konak"), TerrainOptions()).
    Every field has the name of the keyword that it replaces.
    """
    if groups:
        flat = {name: value for name, value in locals().items() if name != "groups"}
        return build_model(**_merge(flat, groups))
    step = progress or (lambda text: None)
    file_type = validate_output_path(out)
    if mode not in MODES:
        raise ValueError(f"Invalid mode {mode!r}: expected one of {', '.join(MODES)}.")
    outline: Shape = shape
    site = None
    if area is not None:
        if lat is not None or lon is not None or radius_m is not None or shape != "square":
            raise ValueError(
                "The area sets the center, the size and the outline of the plate. "
                "Use --area without --lat, --lon, --place, --radius and --shape."
            )
        if mode == "horizon":
            raise ValueError("Horizon mode has no city plate, so it cannot use --area.")
        if label is not None or sublabel is not None or north_arrow or scale_bar:
            raise ValueError(
                "Text needs a frame with a named shape. Use --area without --label, --sublabel, "
                "--north-arrow and --scale-bar."
            )
        site = read_area(area, rotate_deg=rotate_deg)
        lat, lon, radius_m = site.lat, site.lon, site.radius_m
        outline = area_outline(site, width_mm)
    if lat is None or lon is None:
        raise ValueError("Set the center with lat and lon, or use an area.")
    if radius_m is None:
        radius_m = DEFAULT_RADIUS_M
    # Every option is checked before the first download, which can take minutes.
    validate_coordinates(lat, lon, radius_m)
    grid = CityGrid(lat, lon, rotate_deg)
    validate_city_options(
        width_mm=width_mm,
        min_wall_mm=min_wall_mm,
        z_scale=z_scale,
        default_height_m=default_height_m,
        min_tower_mm=min_tower_mm,
        route_mm=route_mm,
    )
    preview_type = None if preview is None else validate_preview_path(preview)
    back_text: tuple[str, ...] = ()
    if engrave_credit:
        back_text = (OSM_CREDIT, f"1:{2000.0 * radius_m / width_mm:.0f}  {_coordinates(lat, lon)}")
        if terrain:
            back_text += ("Elevation: Copernicus WorldDEM-30",)
    style = PlateStyle(
        frame_mm=frame_mm,
        label=label,
        wall_mount=wall_mount,
        back_text=back_text,
        sublabel=sublabel,
        north_deg=grid.north_deg if north_arrow else None,
        bar_mm_per_m=width_mm / (2.0 * radius_m) if scale_bar else None,
    )
    if mode == "horizon" and (
        highlight or shape != "square" or replace(style, label=None) != PlateStyle()
    ):
        raise ValueError(
            "Horizon mode has no city plate, so it cannot be combined with "
            "--shape, --frame, --sublabel, --north-arrow, --scale-bar, --wall-mount, "
            "--engrave-credit or --highlight."
        )

    if mode == "horizon" and (rotate_deg != 0.0 or route is not None):
        raise ValueError(
            "Horizon mode cannot be combined with --rotate or --route. "
            "Use --bearing to choose the viewing direction."
        )
    if inlay_gap_mm:
        if not layers or terrain or mode == "horizon" or tiles is not None or highlight:
            raise ValueError(
                "Inlays are the flat layers of a city plate. Use --inlay-gap-mm with --layers and "
                "without --terrain, --tiles, --highlight and --mode horizon."
            )
        validate_inlays(inlay_gap_mm, base_mm=base_mm)
    if highlight and not (layers and file_type == "3mf"):
        raise ValueError(
            "A highlighted building is a separate object. Use --highlight with --layers and .3mf."
        )
    if mode == "horizon":
        validate_horizon_options(
            bearing_deg=bearing_deg,
            base_mm=base_mm,
            depth_mm=depth_mm,
            width_mm=width_mm,
            label=label,
        )
        size = (width_mm, depth_mm * FOOT_DEPTH_FACTOR)
    else:
        validate_plate_style(style, width_mm=width_mm, base_mm=base_mm)
        west, south, east, north = plate_outline(outline, width_mm).bounds
        size = (east - west + 2.0 * frame_mm, north - south + 2.0 * frame_mm)
    if tile_holes is not None and tiles is None:
        raise ValueError("Holes join neighbouring tiles. Add --tiles to use --tile-holes.")
    if (tiles == AUTO) != (bed is not None):
        raise ValueError("Use --tiles auto together with --bed, for example --bed 220x220x250.")
    layout = None
    if tiles is not None:
        if mode == "horizon":
            raise ValueError("Horizon mode has no city plate, so it cannot use --tiles.")
        if wall_mount:
            raise ValueError("A keyhole holds one piece only. Use --tiles without --wall-mount.")
        if bed is None:
            layout = parse_tiles(tiles, tile_holes)
        else:
            layout = fit_tiles(size, parse_bed(bed), tile_holes)
    if layout is not None:
        footprint = solid_area(outline, width_mm, frame_mm)
        validate_tiles(layout, size=size, footprint=footprint, base_mm=base_mm)
        style = replace(style, tile_grid=(layout.columns, layout.rows))
    split_text = False
    if mode != "horizon":
        back_layout(style, shape=outline, width_mm=width_mm)
        if isinstance(outline, str):
            _, split_text = frame_text(style, shape=outline, width_mm=width_mm)
    route_lines = None if route is None else read_gpx(route)

    if not terrain and (terrain_scale, terrain_style, terrain_step_mm) != (1.0, "smooth", 1.0):
        raise ValueError("Terrain options have no effect on a flat base. Add --terrain.")
    validate_terrain_options(
        style=terrain_style, vertical_scale=z_scale * terrain_scale, step_mm=terrain_step_mm
    )
    if palette is not None and not (layers and file_type == "3mf"):
        raise ValueError("Colors need separate objects. Use --palette with --layers and .3mf.")
    colors = parse_palette(palette)
    if data is not None and input_osm is not None:
        raise ValueError("Use either --data or --input-osm, not both.")
    saved = None if data is None else DataFile(data, read_only=dry_run)
    request = {"lat": lat, "lon": lon, "radius_m": radius_m, "rotate_deg": rotate_deg}
    source: dict[str, Any] = {**request, "cache_dir": cache_dir, "use_cache": use_cache}

    step("Loading map data")
    if saved is None:
        map_data = fetch_map_data(
            **source, fixture_path=input_osm, include_layers=layers and mode != "horizon"
        )
    else:
        # The file holds every layer, so that they can be switched on later.
        payload = saved.get(
            "map",
            request,
            lambda: fetch_overpass_payload(**source, include_layers=True),
            is_complete=lambda value: not value.get("remark"),
        )
        map_data = parse_overpass_map_data(payload)
    elevation = None
    if terrain:
        step("Loading elevation data")
        if saved is None:
            elevation = fetch_elevation(**source)
        else:

            def rows() -> list[list[float]] | None:
                heights = fetch_elevation(**source)
                return None if heights is None else heights.tolist()

            heights = saved.get("elevation", request, rows)
            elevation = None if heights is None else np.array(heights, dtype=float)
    step(f"Preparing {len(map_data.buildings)} buildings")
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
        coastline_features=map_data.coastlines if layers else None,
        part_features=map_data.parts,
        deck_features=map_data.decks if layers else None,
        shape=outline,
        estimate_heights=estimate_heights,
        vary_default_height=vary_default_height,
        min_tower_mm=min_tower_mm,
        uneven_ground=elevation is not None,
        rotate_deg=rotate_deg,
        highlight=highlight,
        route_lines=route_lines,
        route_mm=route_mm,
    )

    ground = None
    if elevation is not None:
        ground = build_ground(
            elevation,
            radius_m=radius_m,
            width_mm=width_mm,
            vertical_scale=z_scale * terrain_scale,
            style=terrain_style,
            step_mm=terrain_step_mm,
            water=city.water,
            outline=outline if isinstance(outline, Polygon) else None,
        )

    result = BuildResult(
        built=None,
        city=city,
        map_timestamp=map_data.timestamp,
        ground=ground,
        area=site,
        split_text=split_text,
        size_mm=size,
        scale=2000.0 * radius_m / width_mm,
        layout=layout,
    )
    if dry_run:
        return result

    if preview is not None and preview_type == "svg":
        render_preview_svg(city, preview)

    layered = layers and file_type == "3mf"
    step("Building the model")
    if mode == "horizon":
        options: dict[str, Any] = {
            "bearing_deg": bearing_deg,
            "base_mm": base_mm,
            "depth_mm": depth_mm,
            "ground": ground,
            "label": label,
        }
        if layered:
            meshes = build_horizon_layers(city, **options)
        else:
            meshes = {"buildings": build_horizon_mesh(city, **options)}
    elif inlay_gap_mm:
        body, loose, depth = build_inlays(city, gap_mm=inlay_gap_mm, base_mm=base_mm, style=style)
        meshes = {"buildings": body}
        for name, piece in loose.items():
            # Previews and colors show the finished city, with every piece in its pocket.
            meshes[name] = piece.copy().apply_translation((0.0, 0.0, base_mm - depth))
    elif layered:
        meshes = build_blocks_layers(city, base_mm=base_mm, style=style, ground=ground)
    else:
        # A single solid is one color, whatever it contains.
        meshes = {"buildings": build_blocks_mesh(city, base_mm=base_mm, style=style, ground=ground)}

    if bed is not None:
        height, limit = max(mesh.bounds[1][2] for mesh in meshes.values()), parse_bed(bed)[2]
        if height > limit:
            raise ValueError(
                f"The model is {height:.0f} mm tall, but the printer allows {limit:g} mm. "
                "Reduce --z-scale or --width-mm."
            )

    def write(parts: dict[str, trimesh.Trimesh], path: Path) -> MeshReport:
        if layered:
            return export_scene_3mf(
                parts,
                path,
                colors=colors,
                all_layers=tuple(meshes),
                allow_non_manifold=allow_non_manifold,
            )
        (mesh,) = parts.values()
        return export_mesh(mesh, path, allow_non_manifold=allow_non_manifold)

    tile_reports: tuple[MeshReport, ...] = ()
    inlay_reports: tuple[MeshReport, ...] = ()
    if inlay_gap_mm:
        step("Writing the model and its inlays")
        report = write({"buildings": body}, out)
        paths = inlay_paths(out)
        inlay_reports = tuple(write({name: piece}, paths[name]) for name, piece in loose.items())
    elif layout is None:
        step("Writing the model")
        report = write(meshes, out)
    else:
        step(f"Cutting {layout.columns}x{layout.rows} tiles")
        pieces = split_tiles(meshes, layout, footprint=footprint, base_mm=base_mm)
        step("Writing the tiles")
        tile_reports = tuple(
            write(tile.parts, tile_path(out, tile.row, tile.column)) for tile in pieces
        )
        report = validate_parts(
            list(meshes.values()), path=None, allow_non_manifold=allow_non_manifold
        )
    if preview is not None and preview_type != "svg":
        step("Rendering the preview")
    if preview is not None and preview_type == "png":
        render_preview_png(meshes, preview, colors=colors)
    elif preview is not None and preview_type == "html":
        credit = OSM_CREDIT if ground is None else f"{OSM_CREDIT}. Terrain {TERRAIN_CREDIT}"
        estimated = None
        if mode != "horizon":
            estimated = estimated_roofs(city, base_mm=base_mm, style=style, ground=ground)
        render_preview_html(
            meshes,
            preview,
            colors=colors,
            title=label or out.stem,
            credit=credit,
            heights=f". {city.building_count} buildings, {city.missing_height_count} of them "
            "without a height in the map",
            estimated=estimated,
        )
    return replace(result, built=report, tiles=tile_reports, inlays=inlay_reports)
