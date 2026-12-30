"""MCP server exposing the build and inspect operations to AI assistants over stdio."""

from __future__ import annotations

import glob
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError as exc:
    raise SystemExit("MCP support is not installed. Run: pip install 'skyline-3d[mcp]'") from exc

from skyline_3d import __version__, core
from skyline_3d.core.inlays import inlay_paths
from skyline_3d.core.print_report import parse_bed

server = MCPServer("skyline-3d", version=__version__)


@server.tool()
def build_model(
    out: str,
    lat: float | None = None,
    lon: float | None = None,
    radius_m: float | None = None,
    area: str | None = None,
    area_name: str | None = None,
    width_mm: float = 160.0,
    base_mm: float = 2.5,
    z_scale: float = 1.0,
    layers: bool = False,
    palette: str | None = None,
    shape: Literal["square", "circle", "octagon"] = "square",
    frame_mm: float = 0.0,
    label: str | None = None,
    sublabel: str | None = None,
    north_arrow: bool = False,
    scale_bar: bool = False,
    wall_mount: bool = False,
    engrave_credit: bool = False,
    terrain: bool = False,
    terrain_scale: float = 1.0,
    terrain_style: Literal["smooth", "steps"] = "smooth",
    estimate_heights: bool = False,
    vary_default_height: bool = False,
    min_tower_mm: float = 0.0,
    mode: Literal["blocks", "horizon"] = "blocks",
    bearing_deg: float = 0.0,
    preview: str | None = None,
    rotate_deg: float = 0.0,
    route: str | None = None,
    highlight: list[str] | None = None,
    tiles: str | None = None,
    tile_holes: str | None = None,
    inlay_gap_mm: float = 0.0,
    bed: str | None = None,
) -> dict[str, Any]:
    """Build a 3D-printable city model from OpenStreetMap buildings around a WGS84 point.

    Writes a watertight .stl or .3mf file to `out`, which must not exist yet. `layers` adds
    water, parks and roads. `palette` colors a layered 3MF: classic, night, terracotta, or
    pairs such as "water=#0F5C78". `label` is raised text on the frame and needs
    `frame_mm` (5 is a good value). `wall_mount` needs `base_mm` of 5 or more.
    `estimate_heights` gives buildings without a height the median of the known heights in the
    area, and `vary_default_height` varies them by up to 20%. The returned `default_height_m` is
    the height that was used. `terrain` shapes the ground from elevation data, and the returned
    `terrain_relief_mm` is 0 if the base stayed flat.
    Mode "horizon" builds a skyline silhouette seen towards `bearing_deg`. It takes none of the
    plate options except `label`, which lies on its foot and needs no frame.
    `engrave_credit` puts the map credit, scale and coordinates on the underside. `preview` is a
    second path: .html for an offline 3D page, .png for a picture, .svg for a plan.
    `rotate_deg` turns the city clockwise on the base. `route` is the path of a GPX file whose
    tracks are raised on the ground. `highlight` lists OSM ids such as "way/123" of buildings that
    become their own part, which needs `layers` and .3mf. Use `find_place` for coordinates and ids.
    `radius_m` is 500 by default. `area` is the path of a GeoJSON file with a polygon in WGS84,
    such as a district, that becomes the outline of the plate. It replaces `lat`, `lon`, `radius_m`
    and `shape`, and takes no text on the frame. `area_name` does the same with the border of a
    named district or island from OpenStreetMap. Check `area_place` in the result: it is the place
    that matched the name. `sublabel` is a second line below `label` and
    needs `frame_mm` of 9 or more. `north_arrow` and `scale_bar` go on the upper side of the frame.
    `tiles` such as "3x2" (columns x rows) cuts the finished model into one file per tile, named
    like city-r1c2.3mf after `out`. `width_mm` is then the width of all tiles together.
    `tiles` "auto" with the printer size `bed`, such as "220x220x250", uses as few tiles as fit.
    `tile_holes` such as "6.2x2.2" adds holes for magnets or pins between them.
    `inlay_gap_mm` such as 0.15 suits printers with one filament: water, parks, roads and the route
    become separate files such as city-water.stl, to print in their own color and press into the
    base. It needs `layers`, and works without `terrain`, `tiles` and `highlight`.
    Returns mesh metrics in millimeters and building counts.
    """
    path = Path(out).expanduser().resolve()
    preview_path = None if preview is None else Path(preview).expanduser().resolve()
    # The paths are chosen by a model, so never let them replace a user's file.
    taken = [target for target in (path, preview_path) if target is not None and target.exists()]
    if tiles is not None:
        taken += path.parent.glob(f"{glob.escape(path.stem)}-r*c*{glob.escape(path.suffix)}")
    if inlay_gap_mm:
        taken += [target for target in inlay_paths(path).values() if target.exists()]
    if taken:
        raise ToolError(f"Output already exists: {taken[0]}. Choose another path.")
    if area_name is not None and area is not None:
        raise ToolError("Use either area or area_name, not both.")
    try:
        match = None if area_name is None else core.find_area(area_name)
        outline = None if area is None else Path(area).expanduser().resolve()
        result = core.build_model(
            lat,
            lon,
            path,
            radius_m=radius_m,
            area=outline if match is None else match.outline,
            width_mm=width_mm,
            base_mm=base_mm,
            z_scale=z_scale,
            layers=layers,
            palette=palette,
            shape=shape,
            frame_mm=frame_mm,
            label=label,
            sublabel=sublabel,
            north_arrow=north_arrow,
            scale_bar=scale_bar,
            wall_mount=wall_mount,
            engrave_credit=engrave_credit,
            preview=preview_path,
            terrain=terrain,
            terrain_scale=terrain_scale,
            terrain_style=terrain_style,
            estimate_heights=estimate_heights,
            vary_default_height=vary_default_height,
            min_tower_mm=min_tower_mm,
            mode=mode,
            bearing_deg=bearing_deg,
            rotate_deg=rotate_deg,
            route=None if route is None else Path(route).expanduser().resolve(),
            highlight=highlight or (),
            tiles=tiles,
            tile_holes=tile_holes,
            inlay_gap_mm=inlay_gap_mm,
            bed=bed,
        )
    except core.EXPECTED_ERRORS as exc:
        raise ToolError(str(exc)) from exc
    return {
        **result.report.to_dict(),
        "area_place": None if match is None else asdict(match.place),
        "tile_paths": [tile.path for tile in result.tiles],
        "inlay_paths": [inlay.path for inlay in result.inlays],
        **result.facts(),
    }


@server.tool()
def find_place(name: str) -> dict[str, Any]:
    """Look up a place name and return its full name, WGS84 coordinates and OSM id.

    Sends the name to the public Nominatim server of OpenStreetMap. Check that the returned name
    is the place that the user means before building.
    """
    try:
        return asdict(core.find_place(name))
    except core.EXPECTED_ERRORS as exc:
        raise ToolError(str(exc)) from exc


@server.tool()
def inspect_model(path: str, bed: str | None = None) -> dict[str, Any]:
    """Report watertightness, dimensions and print checks of an existing .stl or .3mf file.

    `print` holds the volume of each part, the thinnest wall and the flat levels that suit a
    filament change. `bed` is a printer size such as "220x220x250" and fills `fits_bed`.
    """
    try:
        report, checks = core.inspect_print(
            Path(path).expanduser().resolve(),
            allow_non_manifold=True,
            bed=None if bed is None else parse_bed(bed),
        )
    except core.EXPECTED_ERRORS as exc:
        raise ToolError(str(exc)) from exc
    return {**report.to_dict(), "print": checks.to_dict()}


def main() -> None:
    """Run the server on stdio."""
    server.run()


if __name__ == "__main__":
    main()
