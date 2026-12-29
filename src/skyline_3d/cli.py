"""Command-line interface for skyline-3d."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from shapely.errors import ShapelyError

from skyline_3d import __version__
from skyline_3d.export import (
    MeshReport,
    export_mesh,
    export_scene_3mf,
    inspect_mesh,
    render_preview_svg,
    validate_output_path,
)
from skyline_3d.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.normalize import DEFAULT_HEIGHT_M, normalize_buildings
from skyline_3d.osm import fetch_buildings, fetch_map_data


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skyline-3d",
        description="Generate 3D-printable STL/3MF city block models from OpenStreetMap data.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    build_p = subparsers.add_parser("build", help="Fetch OSM buildings and export a 3D mesh.")
    build_p.add_argument("--lat", type=float, required=True, help="Center latitude (WGS84).")
    build_p.add_argument("--lon", type=float, required=True, help="Center longitude (WGS84).")
    build_p.add_argument(
        "--radius",
        type=float,
        default=500.0,
        help="Search radius in meters (default: 500).",
    )
    build_p.add_argument(
        "--mode",
        choices=("blocks", "horizon"),
        default="blocks",
        help="Geometry mode: blocks (v0.1) or horizon (v0.2).",
    )
    build_p.add_argument(
        "--width-mm",
        type=float,
        default=160.0,
        help="Target base width in millimeters (default: 160).",
    )
    build_p.add_argument(
        "--base-mm",
        type=float,
        default=2.5,
        help="Base plate thickness in millimeters (default: 2.5).",
    )
    build_p.add_argument(
        "--min-wall-mm",
        type=float,
        default=0.8,
        help="Minimum feature width in millimeters (default: 0.8).",
    )
    build_p.add_argument(
        "--z-scale",
        type=float,
        default=1.0,
        help="Vertical exaggeration multiplier (default: 1.0).",
    )
    build_p.add_argument(
        "--default-height-m",
        type=float,
        default=DEFAULT_HEIGHT_M,
        help=f"Fallback building height in meters (default: {DEFAULT_HEIGHT_M}).",
    )
    build_p.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Custom Overpass cache directory (default: ~/.cache/skyline-3d).",
    )
    build_p.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass local Overpass disk cache.",
    )
    build_p.add_argument(
        "--input-osm",
        type=Path,
        default=None,
        help="Read Overpass JSON from a local file instead of querying the network.",
    )
    build_p.add_argument(
        "--layers",
        action="store_true",
        help="Include water, parks, and roads (relief/recess in STL; multi-object in 3MF).",
    )
    build_p.add_argument(
        "--preview",
        type=Path,
        default=None,
        help="Write a top-down 2D SVG verification preview to this path.",
    )
    build_p.add_argument(
        "--allow-non-manifold",
        action="store_true",
        help="Allow exporting even if watertight validation fails.",
    )
    build_p.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output mesh path (.stl or .3mf).",
    )

    inspect_p = subparsers.add_parser("inspect", help="Inspect an STL or 3MF mesh file.")
    inspect_p.add_argument("path", type=Path, help="Path to the mesh file.")
    inspect_p.add_argument(
        "--allow-non-manifold",
        action="store_true",
        help="Return exit code 0 even if the mesh is not watertight.",
    )
    inspect_p.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Print inspection metrics as JSON.",
    )

    return parser


def _format_report(report: MeshReport) -> str:
    ex, ey, ez = report.extents_mm
    lines = [
        f"Path:       {report.path or '<memory>'}",
        f"Watertight: {report.is_watertight}",
        f"Volume:     {report.volume_mm3:.2f} mm^3",
        f"Extents:    {ex:.2f} x {ey:.2f} x {ez:.2f} mm",
        f"Triangles:  {report.triangle_count}",
        f"Vertices:   {report.vertex_count}",
    ]
    return "\n".join(lines)


def _cmd_build(args: argparse.Namespace) -> int:
    if args.mode == "horizon":
        print(
            "Error: --mode horizon is planned for v0.2 and is not implemented yet. "
            "Use --mode blocks.",
            file=sys.stderr,
        )
        return 2

    file_type = validate_output_path(args.out)

    if args.layers:
        map_data = fetch_map_data(
            args.lat,
            args.lon,
            args.radius,
            cache_dir=args.cache_dir,
            use_cache=not args.no_cache,
            fixture_path=args.input_osm,
            include_layers=True,
        )
        normalized = normalize_buildings(
            map_data.buildings,
            lat=args.lat,
            lon=args.lon,
            radius_m=args.radius,
            width_mm=args.width_mm,
            min_wall_mm=args.min_wall_mm,
            default_height_m=args.default_height_m,
            z_scale=args.z_scale,
            water_features=map_data.water,
            park_features=map_data.parks,
            road_features=map_data.roads,
        )
    else:
        raw_buildings = fetch_buildings(
            args.lat,
            args.lon,
            args.radius,
            cache_dir=args.cache_dir,
            use_cache=not args.no_cache,
            fixture_path=args.input_osm,
        )
        normalized = normalize_buildings(
            raw_buildings,
            lat=args.lat,
            lon=args.lon,
            radius_m=args.radius,
            width_mm=args.width_mm,
            min_wall_mm=args.min_wall_mm,
            default_height_m=args.default_height_m,
            z_scale=args.z_scale,
        )

    if args.preview is not None:
        render_preview_svg(normalized, args.preview)

    if args.layers and file_type == "3mf":
        layers = build_blocks_layers(normalized, base_mm=args.base_mm)
        report = export_scene_3mf(layers, args.out, allow_non_manifold=args.allow_non_manifold)
    else:
        mesh = build_blocks_mesh(normalized, base_mm=args.base_mm)
        report = export_mesh(mesh, args.out, allow_non_manifold=args.allow_non_manifold)

    missing_pct = (
        100.0 * normalized.missing_height_count / len(normalized.buildings)
        if normalized.buildings
        else 0.0
    )
    print(_format_report(report))
    print(
        f"Buildings:  {len(normalized.buildings)} "
        f"(filtered: {normalized.filtered_count}, default height: {missing_pct:.1f}%)"
    )
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    report = inspect_mesh(args.path, allow_non_manifold=args.allow_non_manifold)
    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(_format_report(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )

    try:
        if args.command == "build":
            return _cmd_build(args)
        if args.command == "inspect":
            return _cmd_inspect(args)
    except (RuntimeError, ValueError, OSError, ShapelyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
