"""Command-line interface for skyline-3d."""

from __future__ import annotations

import argparse
import io
import json
import logging
import shlex
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from skyline_3d import __version__
from skyline_3d.completion import SHELLS, completion_script
from skyline_3d.core import (
    EXPECTED_ERRORS,
    BuildResult,
    MeshReport,
    PrintReport,
    build_model,
    find_area,
    find_place,
    inspect_print,
)
from skyline_3d.core.area import read_area
from skyline_3d.core.data_file import DataFile
from skyline_3d.core.inlays import inlay_paths
from skyline_3d.core.normalize import DEFAULT_HEIGHT_M, DEFAULT_ROUTE_MM, MIN_KNOWN_HEIGHTS
from skyline_3d.core.palette import DEFAULT_PALETTE, PALETTES
from skyline_3d.core.pipeline import DEFAULT_RADIUS_M
from skyline_3d.core.places import DEFAULT_NOMINATIM_URL
from skyline_3d.core.plate import SHAPES
from skyline_3d.core.print_report import parse_bed
from skyline_3d.core.terrain import TERRAIN_CREDIT, TERRAIN_STYLES
from skyline_3d.core.tiles import AUTO, MAX_TILES, TileLayout, parse_tiles, tile_paths
from skyline_3d.recipe import (
    RecipeError,
    clear_defaults,
    given,
    merge,
    read_recipe,
    recipe_schema,
)
from skyline_3d.wizard import ask_recipe

DEFAULT_FRAME_MM = 5.0
OLD_DATA_DAYS = 90
# Values that shell completion offers for options that also take other ones.
SUGGESTIONS = {"--palette": tuple(PALETTES), "--tiles": (AUTO,)}


def _add_build_options(parser: argparse.ArgumentParser) -> None:
    """Add the options that describe a model, shared by the command line and recipes."""
    parser.add_argument("--lat", type=float, default=None, help="Center latitude (WGS84).")
    parser.add_argument("--lon", type=float, default=None, help="Center longitude (WGS84).")
    parser.add_argument(
        "--place",
        default=None,
        help="Center on a place name instead of --lat and --lon. Sends the name to the geocoder.",
    )
    parser.add_argument(
        "--geocoder-url",
        default=DEFAULT_NOMINATIM_URL,
        help="Nominatim search URL for --place and --area-name "
        "(default: the public OpenStreetMap server).",
    )
    parser.add_argument(
        "--rotate",
        type=float,
        default=0.0,
        metavar="DEG",
        help="Turn the city clockwise on the base by this angle in degrees (default: 0).",
    )
    parser.add_argument(
        "--route",
        type=Path,
        default=None,
        help="Raise the tracks and routes of a GPX file on the ground.",
    )
    parser.add_argument(
        "--route-mm",
        type=float,
        default=DEFAULT_ROUTE_MM,
        help=f"Width of the route in millimeters (default: {DEFAULT_ROUTE_MM}).",
    )
    parser.add_argument(
        "--highlight",
        action="append",
        default=[],
        metavar="ID",
        help="OSM id of a building that becomes its own part, such as way/123. Can be repeated. "
        "Requires --layers and .3mf.",
    )
    parser.add_argument(
        "--radius",
        type=float,
        default=None,
        help=f"Half the side length of the area in meters (default: {DEFAULT_RADIUS_M:g}).",
    )
    parser.add_argument(
        "--area",
        type=Path,
        default=None,
        help="Use the polygon of a GeoJSON file, such as a district or an island, as the base. "
        "Replaces --lat, --lon, --place, --radius and --shape.",
    )
    parser.add_argument(
        "--area-name",
        default=None,
        metavar="NAME",
        help="Like --area, but takes the border of a named district or island from OpenStreetMap. "
        "Sends the name to the geocoder.",
    )
    parser.add_argument(
        "--mode",
        choices=("blocks", "horizon"),
        default="blocks",
        help="Geometry mode: blocks (city plate) or horizon (skyline silhouette).",
    )
    parser.add_argument(
        "--palette",
        default=None,
        help=f"Layer colors of a layered 3MF: {', '.join(PALETTES)}, or pairs such as "
        f"water=#0F5C78 (default: {DEFAULT_PALETTE}).",
    )
    parser.add_argument(
        "--bearing",
        type=float,
        default=0.0,
        help="Horizon viewing direction in degrees clockwise from north (default: 0).",
    )
    parser.add_argument(
        "--depth-mm",
        type=float,
        default=6.0,
        help="Horizon silhouette thickness in millimeters (default: 6).",
    )
    parser.add_argument(
        "--tiles",
        default=None,
        metavar="COLSxROWS",
        help="Cut the finished model into tiles, for example 3x3. Writes one file per tile. "
        "Use auto with --bed to get as few tiles as fit the printer.",
    )
    parser.add_argument(
        "--bed",
        default=None,
        metavar="WxDxH",
        help="Printer size for --tiles auto, for example 220x220x250 (millimeters).",
    )
    parser.add_argument(
        "--tile-holes",
        default=None,
        metavar="DxDEPTH",
        help="Holes for pins or magnets between tiles, diameter x depth in millimeters, "
        "for example 1.9x6 or 6.2x2.2. Requires --tiles.",
    )
    parser.add_argument(
        "--inlay-gap-mm",
        type=float,
        default=0.0,
        metavar="MM",
        help="Write water, parks, roads and the route as loose pieces to print in their own color "
        "and press into the base, with this gap around them, for example 0.15. Requires --layers "
        "(default: 0, off).",
    )
    parser.add_argument(
        "--shape",
        choices=SHAPES,
        default="square",
        help="Base plate shape (default: square).",
    )
    parser.add_argument(
        "--frame",
        type=float,
        nargs="?",
        const=DEFAULT_FRAME_MM,
        default=0.0,
        metavar="MM",
        help="Add a chamfered frame around the plate "
        f"(width in millimeters, {DEFAULT_FRAME_MM:g} if omitted).",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="Raised text on the lower frame strip, which requires --frame, or on the foot of "
        "--mode horizon.",
    )
    parser.add_argument(
        "--sublabel",
        default=None,
        help="Smaller second line below --label. Requires --frame 9 or more.",
    )
    parser.add_argument(
        "--north-arrow",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Raised north arrow on the upper frame strip. Requires --frame.",
    )
    parser.add_argument(
        "--scale-bar",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Raised scale bar on the upper frame strip. Requires --frame.",
    )
    parser.add_argument(
        "--terrain",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Shape the ground from Copernicus elevation data instead of a flat plate.",
    )
    parser.add_argument(
        "--terrain-scale",
        type=float,
        default=1.0,
        help="Extra vertical exaggeration for the ground only (default: 1.0).",
    )
    parser.add_argument(
        "--terrain-style",
        choices=TERRAIN_STYLES,
        default="smooth",
        help="Smooth slopes, or steps as in a layered cardboard model (default: smooth).",
    )
    parser.add_argument(
        "--terrain-step-mm",
        type=float,
        default=1.0,
        help="Height of one step with --terrain-style steps (default: 1.0).",
    )
    parser.add_argument(
        "--wall-mount",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Cut a keyhole into the back of the plate. Requires --base-mm 5 or more.",
    )
    parser.add_argument(
        "--engrave-credit",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Engrave the map credit, scale and coordinates into the underside of the plate.",
    )
    parser.add_argument(
        "--width-mm",
        type=float,
        default=160.0,
        help="Target base width in millimeters (default: 160).",
    )
    parser.add_argument(
        "--base-mm",
        type=float,
        default=2.5,
        help="Base plate thickness in millimeters (default: 2.5).",
    )
    parser.add_argument(
        "--min-wall-mm",
        type=float,
        default=0.8,
        help="Minimum feature width in millimeters (default: 0.8).",
    )
    parser.add_argument(
        "--z-scale",
        type=float,
        default=1.0,
        help="Vertical exaggeration multiplier (default: 1.0).",
    )
    parser.add_argument(
        "--default-height-m",
        type=float,
        default=DEFAULT_HEIGHT_M,
        help=f"Fallback building height in meters (default: {DEFAULT_HEIGHT_M}).",
    )
    parser.add_argument(
        "--estimate-heights",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Give buildings without a height the median of the known heights in the area. "
        f"Needs {MIN_KNOWN_HEIGHTS} of them, or the default height stays.",
    )
    parser.add_argument(
        "--vary-default-height",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Vary fallback heights by up to 20%% per building. Tagged heights are kept.",
    )
    parser.add_argument(
        "--min-tower-mm",
        type=float,
        default=0.0,
        help="Widen tagged towers narrower than this to a printable width (default: off).",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Custom Overpass cache directory (default: ~/.cache/skyline-3d).",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass local Overpass disk cache.",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="JSON file that keeps the downloaded data. Later builds read it and need no network.",
    )
    parser.add_argument(
        "--input-osm",
        type=Path,
        default=None,
        help="Read Overpass JSON from a local file instead of querying the network.",
    )
    parser.add_argument(
        "--layers",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Include water, parks, and roads (relief/recess in STL; multi-object in 3MF).",
    )
    parser.add_argument(
        "--preview",
        type=Path,
        default=None,
        help="Write a preview: .svg for a top-down plan, .html for an offline 3D page, "
        ".png for a picture.",
    )
    parser.add_argument(
        "--allow-non-manifold",
        action="store_true",
        help="Allow exporting even if watertight validation fails.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output mesh path (.stl or .3mf). Required, here or in the recipe.",
    )


def _add_quiet(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Do not show the progress on a terminal."
    )


def _build_parser(*, only_given: bool = False) -> argparse.ArgumentParser:
    """Return the parser. With only_given, build options that are left out are None."""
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
    build_p.add_argument(
        "--config",
        type=Path,
        default=None,
        metavar="RECIPE",
        help="Read options from a TOML file. Flags given here win over the file.",
    )
    build_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Check the options and the map data, and show the size of the model. Writes no file.",
    )
    _add_quiet(build_p)
    _add_build_options(build_p)

    new_p = subparsers.add_parser(
        "new", help="Answer a few questions to get a recipe and a first model."
    )
    _add_quiet(new_p)

    batch_p = subparsers.add_parser("batch", help="Build several TOML recipes in one run.")
    batch_p.add_argument("recipes", type=Path, nargs="+", help="Recipe files.")
    _add_quiet(batch_p)

    subparsers.add_parser("schema", help="Print a JSON schema that lets editors check recipes.")

    completion_p = subparsers.add_parser(
        "completion", help="Print a script that completes commands and flags in a shell."
    )
    completion_p.add_argument("shell", choices=SHELLS, help="The shell to complete in.")

    inspect_p = subparsers.add_parser("inspect", help="Inspect an STL or 3MF mesh file.")
    inspect_p.add_argument("path", type=Path, help="Path to the mesh file.")
    inspect_p.add_argument(
        "--allow-non-manifold",
        action="store_true",
        help="Return exit code 0 even if the mesh is not watertight.",
    )
    inspect_p.add_argument(
        "--bed",
        default=None,
        metavar="WxDxH",
        help="Check the size against a printer, for example 220x220x250 (millimeters).",
    )
    inspect_p.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Print inspection metrics as JSON.",
    )

    if only_given:
        clear_defaults(build_p)
    return parser


def _format_report(report: MeshReport) -> str:
    ex, ey, ez = report.extents_mm
    lines = [
        f"Path:       {report.path or 'see tiles'}",
        f"Watertight: {report.is_watertight}",
        f"Volume:     {report.volume_mm3:.2f} mm^3",
        f"Extents:    {ex:.2f} x {ey:.2f} x {ez:.2f} mm",
        f"Triangles:  {report.triangle_count}",
        f"Vertices:   {report.vertex_count}",
    ]
    return "\n".join(lines)


def _format_checks(checks: PrintReport, bed: str | None) -> str:
    lines = []
    if len(checks.part_volumes_mm3) > 1:
        volumes = checks.part_volumes_mm3.items()
        parts = ", ".join(f"{name} {volume / 1000.0:.1f}" for name, volume in volumes)
        lines.append(f"Parts:      {parts} cm^3")
    if checks.thinnest_wall_mm is not None and checks.thinnest_wall_at_mm is not None:
        x, y, z = checks.thinnest_wall_at_mm
        lines.append(
            f"Thin wall:  {checks.thinnest_wall_mm:.2f} mm at x {x:.1f}, y {y:.1f}, z {z:.1f}"
        )
    if checks.flat_levels:
        levels = ", ".join(f"{level.z_mm:.2f}" for level in checks.flat_levels)
        lines.append(f"Levels:     {levels} mm")
    if checks.fits_bed is not None:
        lines.append(f"Bed:        {'fits' if checks.fits_bed else 'does not fit'} {bed} mm")
    return "\n".join(lines)


def _resolve_area(args: argparse.Namespace, data: DataFile | None) -> Path | dict[str, Any] | None:
    """Return the area, after looking up its name and showing the match."""
    if args.area_name is None:
        return args.area
    if any(value is not None for value in (args.area, args.place, args.lat, args.lon)):
        raise ValueError("Use --area-name without --area, --place, --lat and --lon.")
    match = find_area(
        args.area_name,
        data=data,
        cache_dir=args.cache_dir,
        use_cache=not args.no_cache,
        endpoint=args.geocoder_url,
    )
    # A whole district can take minutes, so show its size before the download starts.
    width_km = 2.0 * read_area(match.outline, rotate_deg=args.rotate).radius_m / 1000.0
    print(f"Place:      {match.place.name}", flush=True)
    print(f"Border:     {match.place.osm_id}, {width_km:.1f} km across", flush=True)
    return match.outline


def _resolve_center(
    args: argparse.Namespace, data: DataFile | None
) -> tuple[float | None, float | None]:
    """Return the coordinates, after looking up a place name and showing the match."""
    if args.area is not None or args.area_name is not None:
        if args.place is not None:
            raise ValueError("Use either --area or --place, not both.")
        return args.lat, args.lon
    if args.place is None:
        if args.lat is None or args.lon is None:
            raise ValueError(
                "Set the center with --lat and --lon, with --place, --area or --area-name."
            )
        return args.lat, args.lon
    if args.lat is not None or args.lon is not None:
        raise ValueError("Use either --place or --lat and --lon, not both.")
    place = find_place(
        args.place,
        data=data,
        cache_dir=args.cache_dir,
        use_cache=not args.no_cache,
        endpoint=args.geocoder_url,
    )
    print(f"Place:      {place.name}", flush=True)
    print(f"Center:     --lat {place.lat:.6f} --lon {place.lon:.6f} ({place.osm_id})", flush=True)
    return place.lat, place.lon


def _with_recipe(path: Path, flags: dict[str, Any]) -> argparse.Namespace:
    """Return the options of a recipe, completed with defaults and overridden by flags."""
    parser = argparse.ArgumentParser(add_help=False)
    _add_build_options(parser)
    args = merge(vars(parser.parse_args([])), read_recipe(path, _add_build_options), flags)
    if args.out is None:
        raise RecipeError(f"Recipe {path}: set the output file with out")
    return args


def _output_paths(args: argparse.Namespace) -> list[Path]:
    """Return the files that a build writes."""
    if args.tiles is None:
        paths = [args.out]
    else:
        # The number of tiles is not known before the build, so reserve every possible name.
        auto = args.tiles == AUTO
        layout = TileLayout(MAX_TILES, MAX_TILES) if auto else None
        paths = [args.out] if auto else []
        paths += tile_paths(args.out, layout or parse_tiles(args.tiles, args.tile_holes))
    if args.inlay_gap_mm:
        paths += inlay_paths(args.out).values()
    return paths if args.preview is None else [*paths, args.preview]


class _Progress:
    """Shows the current step and its elapsed time while the error stream is a terminal."""

    def __init__(self, *, quiet: bool) -> None:
        self._active = not quiet and sys.stderr.isatty()
        self._text = ""
        self._started = 0.0
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._tick, daemon=True)

    def __enter__(self) -> _Progress:
        if self._active:
            self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        if self._active:
            self._done.set()
            self._thread.join()
            print("\r\033[K", end="", file=sys.stderr, flush=True)

    def __call__(self, text: str) -> None:
        self._text, self._started = text, time.monotonic()
        self._draw()

    def _draw(self) -> None:
        if self._active and self._text:
            seconds = time.monotonic() - self._started
            elapsed = f" {seconds:.0f} s" if seconds >= 1.0 else ""
            print(f"\r\033[K{self._text} ...{elapsed}", end="", file=sys.stderr, flush=True)

    def _tick(self) -> None:
        while not self._done.wait(1.0):
            self._draw()


def _cmd_batch(args: argparse.Namespace) -> int:
    """Build every recipe, also after one fails, and end with a summary."""
    lines: list[str] = []
    written: dict[Path, Path] = {}
    failures = 0
    for recipe in args.recipes:
        print(f"== {recipe}", flush=True)
        try:
            options = _with_recipe(recipe, {})
            targets = _output_paths(options)
            for target in targets:
                if target.resolve() in written:
                    owner = written[target.resolve()]
                    raise RecipeError(f"{target} is already an output of {owner}")
            written.update((target.resolve(), recipe) for target in targets)
            _cmd_build(options, quiet=args.quiet)
            lines.append(f"ok      {recipe}: {options.out}")
        except EXPECTED_ERRORS as exc:
            failures += 1
            print(f"Error: {exc}", file=sys.stderr, flush=True)
            reason = str(exc).removeprefix(f"Recipe {recipe}: ")
            lines.append(f"failed  {recipe}: {reason}")
        print()
    print(f"Built {len(lines) - failures} of {len(lines)} recipes")
    print("\n".join(lines))
    return 1 if failures else 0


def _format_plan(result: BuildResult) -> str:
    """Describe a model that was checked but not built."""
    width, depth = result.size_mm
    lines = ["Dry run:    the options are valid, no file was written"]
    lines.append(f"Scale:      1:{result.scale:.0f}")
    lines.append(f"Size:       {width:.1f} x {depth:.1f} mm")
    if result.layout is not None:
        columns, rows = result.layout.columns, result.layout.rows
        lines.append(
            f"Tiles:      {columns}x{rows}, each {width / columns:.1f} x {depth / rows:.1f} mm"
        )
    return "\n".join(lines)


def _cmd_new(args: argparse.Namespace) -> int:
    """Write a recipe from the answers to a few questions, and build it."""
    recipe, build = ask_recipe()
    print(f"\nRecipe:     {recipe}", flush=True)
    command = f"skyline-3d build --config {shlex.quote(str(recipe))}"
    if build:
        _cmd_build(_with_recipe(recipe, {}), quiet=args.quiet)
        print(f"\nEdit the recipe to change the model, then run:\n  {command}")
    else:
        print(f"Build it with:\n  {command}")
    return 0


def _cmd_build(args: argparse.Namespace, *, quiet: bool = False, dry_run: bool = False) -> int:
    data = None if args.data is None else DataFile(args.data, read_only=dry_run)
    area = _resolve_area(args, data)
    lat, lon = _resolve_center(args, data)
    with _Progress(quiet=quiet) as progress:
        result = build_model(
            lat,
            lon,
            args.out,
            radius_m=args.radius,
            area=area,
            width_mm=args.width_mm,
            base_mm=args.base_mm,
            min_wall_mm=args.min_wall_mm,
            z_scale=args.z_scale,
            default_height_m=args.default_height_m,
            estimate_heights=args.estimate_heights,
            vary_default_height=args.vary_default_height,
            min_tower_mm=args.min_tower_mm,
            layers=args.layers,
            palette=args.palette,
            shape=args.shape,
            frame_mm=args.frame,
            label=args.label,
            sublabel=args.sublabel,
            north_arrow=args.north_arrow,
            scale_bar=args.scale_bar,
            wall_mount=args.wall_mount,
            engrave_credit=args.engrave_credit,
            terrain=args.terrain,
            terrain_scale=args.terrain_scale,
            terrain_style=args.terrain_style,
            terrain_step_mm=args.terrain_step_mm,
            rotate_deg=args.rotate,
            route=args.route,
            route_mm=args.route_mm,
            highlight=args.highlight,
            mode=args.mode,
            bearing_deg=args.bearing,
            depth_mm=args.depth_mm,
            tiles=args.tiles,
            tile_holes=args.tile_holes,
            inlay_gap_mm=args.inlay_gap_mm,
            bed=args.bed,
            preview=args.preview,
            data=args.data,
            input_osm=args.input_osm,
            cache_dir=args.cache_dir,
            use_cache=not args.no_cache,
            allow_non_manifold=args.allow_non_manifold,
            dry_run=dry_run,
            progress=progress,
        )
    if data is not None:
        data.save_pending()
    print(_format_plan(result) if result.built is None else _format_report(result.report))
    for tile in result.tiles:
        x, y, z = tile.extents_mm
        print(f"Tile:       {tile.path} ({x:.1f} x {y:.1f} x {z:.1f} mm)")
    for inlay in result.inlays:
        print(f"Inlay:      {inlay.path} ({inlay.extents_mm[2]:.1f} mm thick)")
    if result.split_text:
        print("Note:       the text on the frame is longer than a tile, so a cut runs through it.")
    if result.area is not None:
        used = result.area
        dropped = used.piece_count - 1
        note = ""
        if dropped:
            pieces = "piece was" if dropped == 1 else "pieces were"
            note = f". {dropped} smaller {pieces} left out"
        print(
            f"Area:       {2.0 * used.radius_m:.0f} m across, center {used.lat:.6f}, "
            f"{used.lon:.6f}{note}"
        )
    print(
        f"Buildings:  {result.city.building_count} "
        f"(filtered: {result.city.filtered_count}, "
        f"default height: {result.default_height_percent:.1f}%)"
    )
    sources = result.city.height_sources.items()
    print("Sources:    heights from " + ", ".join(f"{key} ({n})" for key, n in sources if n))
    if args.estimate_heights and result.city.missing_height_count:
        known = result.city.known_height_count
        text = f"Heights:    {result.city.default_height_m:.1f} m where the map has none"
        if known >= MIN_KNOWN_HEIGHTS:
            print(f"{text}, the median of {known} buildings")
        else:
            print(
                f"{text}. An estimate needs {MIN_KNOWN_HEIGHTS} buildings with a height, "
                f"and the model has {known}."
            )
    age = result.map_age_days()
    if age is not None:
        fix = "Use --no-cache" if args.data is None else f"Delete {args.data} and use --no-cache"
        hint = "" if age <= OLD_DATA_DAYS else f". {fix} for fresh data"
        print(f"Map data:   {result.map_timestamp} ({age} days old{hint})")
    if result.ground is not None:
        print(
            f"Terrain:    {result.ground.relief_m:.0f} m relief, "
            f"{result.ground.relief_mm:.1f} mm on the model"
        )
        print(f"Credit:     {TERRAIN_CREDIT}")
    elif args.terrain:
        print(
            "Terrain:    none. The area is flat at this scale or has no published "
            "elevation data, so the base is flat."
        )
    if args.vary_default_height and result.city.missing_height_count:
        print(
            f"Note:       {result.city.missing_height_count} default heights were varied. "
            "They are estimates, not map data."
        )
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    report, checks = inspect_print(
        args.path,
        allow_non_manifold=args.allow_non_manifold,
        bed=None if args.bed is None else parse_bed(args.bed),
    )
    if args.as_json:
        print(json.dumps({**report.to_dict(), "print": checks.to_dict()}, indent=2))
    else:
        print(_format_report(report))
        checks_text = _format_checks(checks, args.bed)
        if checks_text:
            print(checks_text)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    quiet, dry_run = getattr(args, "quiet", False), getattr(args, "dry_run", False)

    # Place names can hold letters that a redirected Windows console cannot write.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )

    try:
        if args.command == "build":
            if args.config is not None:
                flags = given(_build_parser(only_given=True).parse_args(argv))
                args = _with_recipe(args.config, flags)
            elif args.out is None:
                parser.error("the following arguments are required: --out")
            return _cmd_build(args, quiet=quiet, dry_run=dry_run)
        if args.command == "new":
            return _cmd_new(args)
        if args.command == "completion":
            print(completion_script(args.shell, parser, SUGGESTIONS))
            return 0
        if args.command == "schema":
            print(json.dumps(recipe_schema(_add_build_options), indent=2))
            return 0
        if args.command == "batch":
            return _cmd_batch(args)
        if args.command == "inspect":
            return _cmd_inspect(args)
    except EXPECTED_ERRORS as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped", file=sys.stderr)
        return 130

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
