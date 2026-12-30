"""Water, parks, roads and the route as loose pieces that are pressed into the base.

A printer with one filament prints each layer in its own color, and the city with pockets for them.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import trimesh
from manifold3d import Manifold, OpType
from shapely import difference, intersection, union_all
from shapely.geometry import MultiPolygon, Polygon

from skyline_3d.core.geometry import GRID_MM, clean_geometry, extract_polygonal
from skyline_3d.core.mesh_blocks import (
    PARK_HEIGHT_MM,
    ROUTE_HEIGHT_MM,
    SEAMS_MM,
    build_blocks_mesh,
    extrude_polygon,
    survives_file_roundtrip,
    to_plate_origin,
    to_trimesh,
)
from skyline_3d.core.normalize import NormalizationResult
from skyline_3d.core.plate import FRAME_OVERLAP_MM, PlateStyle, plate_outline

# Height of each piece above the ground. The first layer wins where the route crosses a road.
LAYER_RISE_MM = {"route": ROUTE_HEIGHT_MM, "water": 0.0, "roads": 0.0, "parks": PARK_HEIGHT_MM}
MIN_GAP_MM, MAX_GAP_MM = 0.05, 1.0
POCKET_DEPTH_MM = 1.2
MIN_BASE_MM = 2.0
# Narrower strips break, and smaller pieces are hard to pick up. They stay part of the base.
MIN_WIDTH_MM = 0.8
MIN_AREA_MM2 = 10.0

Area = Polygon | MultiPolygon


def validate_inlays(gap_mm: float, *, base_mm: float) -> None:
    """Reject a gap that does not fit, or a base that is too thin for the pockets."""
    if not math.isfinite(gap_mm) or not MIN_GAP_MM <= gap_mm <= MAX_GAP_MM:
        raise ValueError(
            f"Invalid inlay gap {gap_mm!r}: expected {MIN_GAP_MM:g} to {MAX_GAP_MM:g} mm."
        )
    if not math.isfinite(base_mm) or base_mm < MIN_BASE_MM:
        raise ValueError(f"Inlays need a base of {MIN_BASE_MM:g} mm or more. Increase --base-mm.")


def inlay_paths(out: Path) -> dict[str, Path]:
    """Return every file that inlays can write next to the city, such as city-water.stl."""
    return {name: out.with_name(f"{out.stem}-{name}{out.suffix}") for name in LAYER_RISE_MM}


def _offset(geom: Area, distance_mm: float) -> Area | None:
    """Grow or shrink an outline. Mitred corners can return an invalid outline for road networks."""
    return clean_geometry(geom.buffer(distance_mm, quad_segs=4))


def _pieces_and_pockets(
    city: NormalizationResult, *, gap_mm: float, framed: bool
) -> tuple[dict[str, Area], Area]:
    """Return the outlines of the pieces, and one outline of all pockets around them."""
    pieces: dict[str, Area] = {}
    pockets: list[Area] = []
    taken: list[Area] = []
    # A frame reaches a little over the edge of the plate.
    room = plate_outline(city.shape, city.width_mm)
    if framed:
        room = room.buffer(-FRAME_OVERLAP_MM, join_style="mitre")
    for name in LAYER_RISE_MM:
        layer = getattr(city, name)
        if layer is None:
            continue
        layer = extract_polygonal(intersection(layer, room, grid_size=GRID_MM))
        if layer is None:
            continue
        layer = extract_polygonal(difference(layer, union_all(taken), grid_size=GRID_MM))
        if layer is None:
            continue
        taken.append(layer)
        shrunk = _offset(layer, -gap_mm)
        core = None if shrunk is None else _offset(shrunk, -MIN_WIDTH_MM / 2.0)
        wide = None if core is None else _offset(core, MIN_WIDTH_MM / 2.0)
        if shrunk is not None and wide is not None:
            wide = extract_polygonal(intersection(wide, shrunk, grid_size=GRID_MM))
        if wide is None:
            continue
        parts = wide.geoms if isinstance(wide, MultiPolygon) else [wide]
        kept = [part for part in parts if part.area >= MIN_AREA_MM2]
        if not kept:
            continue
        pieces[name] = MultiPolygon(kept)
        around = _offset(pieces[name], gap_mm)
        pocket = (
            None
            if around is None
            else extract_polygonal(intersection(around, layer, grid_size=GRID_MM))
        )
        if pocket is None:
            del pieces[name]
            continue
        pockets.append(pocket)
    if not pieces:
        raise ValueError(
            "No water, park, road or route is wide enough for an inlay. "
            "Use a smaller --radius or a larger --width-mm."
        )
    # Ground between two pockets that is too thin to print is removed.
    joined = union_all(pockets, grid_size=GRID_MM)
    grown = _offset(joined, MIN_WIDTH_MM / 2.0)
    closed = None if grown is None else _offset(grown, -MIN_WIDTH_MM / 2.0)
    buildings = union_all([building.geometry for building in city.buildings], grid_size=GRID_MM)
    to_merge = [joined] if closed is None else [joined, closed]
    filled = extract_polygonal(
        difference(union_all(to_merge, grid_size=GRID_MM), buildings, grid_size=GRID_MM)
    )
    if filled is None:
        raise ValueError(
            "No water, park, road or route pocket remains outside the buildings. "
            "Use a smaller --radius or a larger --width-mm."
        )
    return pieces, filled


def _solid(outline: Area, height: float) -> trimesh.Trimesh:
    mesh: trimesh.Trimesh | None = None
    for seam_mm in (0.0, *SEAMS_MM):
        # A hole that touches the outline at one point pinches an edge until the piece shrinks.
        shrunk = outline if seam_mm == 0.0 else _offset(outline, -seam_mm)
        if shrunk is None:
            break
        parts = shrunk.geoms if isinstance(shrunk, MultiPolygon) else [shrunk]
        solids = [extrude_polygon(part, z_bottom=0.0, height=height) for part in parts]
        valid = [s for s in solids if s is not None]
        if not valid:
            break
        mesh = to_trimesh(Manifold.batch_boolean(valid, OpType.Add))
        if survives_file_roundtrip(mesh):
            break
    if mesh is None:
        raise RuntimeError("An inlay piece produced an empty mesh.")
    return mesh


def build_inlays(
    city: NormalizationResult, *, gap_mm: float, base_mm: float, style: PlateStyle
) -> tuple[trimesh.Trimesh, dict[str, trimesh.Trimesh], float]:
    """Return the city with pockets, the pieces lying on the bed, and the depth of the pockets.

    The pieces keep their position, so raising them by the base minus the depth puts them in place.
    """
    validate_inlays(gap_mm, base_mm=base_mm)
    depth_mm = min(POCKET_DEPTH_MM, base_mm / 2.0)
    outlines, pockets = _pieces_and_pockets(city, gap_mm=gap_mm, framed=style.frame_mm > 0.0)
    # Pockets are cut like water, which also opens them at a curved rim.
    carved = replace(city, water=pockets, roads=None, parks=None, route=None)
    body = build_blocks_mesh(carved, base_mm=base_mm, style=style, recess_mm=depth_mm)
    pieces = {}
    for name, outline in outlines.items():
        mesh = _solid(outline, depth_mm + LAYER_RISE_MM[name])
        mesh.apply_translation(to_plate_origin(style, city.shape))
        pieces[name] = mesh
    return body, pieces, depth_mm
