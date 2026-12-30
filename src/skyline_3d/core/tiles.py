"""Cut a finished model into tiles that fit a small printer and line up again."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh64, OpType
from shapely import prepare
from shapely.geometry import LineString, Polygon, box

from skyline_3d.core.mesh_blocks import MIN_PIECE_MM3, to_trimesh, without_flakes
from skyline_3d.core.plate import tile_cuts

MAX_TILES = 10
AUTO = "auto"
MIN_TILE_MM = 20.0
# Solid plastic that stays around a joint hole.
HOLE_MARGIN_MM = 0.8
# Water and roads are carved into the top of the base.
RECESS_MM = 0.6
# A cut exactly through a corner can pinch it. Both neighbours move together, so no gap opens.
CUT_SHIFTS_MM = (0.0, 0.003, -0.004, 0.007, -0.011)
# Parts are microns apart, and a cut leaves short edges there. Removing them can close such a gap
# at one point, so other lengths are tried until the part is closed.
CUT_EDGES_MM = (0.0005, 0.0, 0.002, 0.005, 0.008, 0.04)

Parts = dict[str, trimesh.Trimesh]


@dataclass(frozen=True, slots=True)
class TileLayout:
    """Number of tiles, and the holes for pins or magnets in the faces between them."""

    columns: int
    rows: int
    hole_mm: float = 0.0
    hole_depth_mm: float = 0.0


@dataclass(frozen=True, slots=True)
class Tile:
    """One piece of the model, moved to the origin. Row 1 is at the top of the map."""

    row: int
    column: int
    parts: Parts


def _parse_holes(holes: str | None) -> tuple[float, float]:
    size = (0.0, 0.0) if holes is None else _pair(holes)
    if size is None or (holes is not None and not (1.0 <= size[0] <= 20.0 and size[1] >= 1.0)):
        raise ValueError(
            f"Invalid tile holes {holes!r}: expected DIAMETERxDEPTH in mm such as 6.2x2.2, "
            "each 1 mm or more."
        )
    return size


def _pair(spec: str) -> tuple[float, float] | None:
    try:
        first, second = (float(part) for part in spec.lower().split("x"))
    except ValueError:
        return None
    return (first, second) if math.isfinite(first) and math.isfinite(second) else None


def parse_tiles(tiles: str, holes: str | None = None) -> TileLayout:
    """Read a layout such as 3x2 (columns x rows) and holes such as 6.2x2.2 (width x depth)."""
    counts = _pair(tiles)
    if (
        counts is None
        or not all(count.is_integer() and 1 <= count <= MAX_TILES for count in counts)
        or counts == (1.0, 1.0)
    ):
        raise ValueError(
            f"Invalid tiles {tiles!r}: expected COLUMNSxROWS such as 3x2, "
            f"up to {MAX_TILES}x{MAX_TILES}, or {AUTO}."
        )
    return TileLayout(int(counts[0]), int(counts[1]), *_parse_holes(holes))


def fit_tiles(
    size: tuple[float, float], bed: tuple[float, float, float], holes: str | None = None
) -> TileLayout | None:
    """Return the layout with the fewest tiles that fit a bed, or None if the model fits whole.

    Tiles may be turned by 90 degrees on the bed.
    """
    hole = _parse_holes(holes)
    width, depth = size
    # A cut can move by a few microns, which makes the tile on one side of it larger.
    margin = 2.0 * max(abs(shift) for shift in CUT_SHIFTS_MM)

    def count(length: float, limit: float) -> int:
        return 1 if length <= limit else math.ceil((length + margin) / limit)

    layouts = [(count(width, x), count(depth, y)) for x, y in ((bed[0], bed[1]), (bed[1], bed[0]))]
    if (1, 1) in layouts:
        return None
    allowed = [layout for layout in layouts if max(layout) <= MAX_TILES]
    if not allowed:
        columns, rows = min(layouts, key=math.prod)
        raise ValueError(
            f"A model of {width:.0f} x {depth:.0f} mm needs {columns}x{rows} tiles on this bed, "
            f"but the limit is {MAX_TILES}x{MAX_TILES}. Reduce --width-mm."
        )
    columns, rows = min(allowed, key=math.prod)
    return TileLayout(columns, rows, *hole)


def validate_tiles(
    layout: TileLayout, *, size: tuple[float, float], footprint: Polygon, base_mm: float
) -> None:
    """Check the size of the tiles, and that the holes fit into the base."""
    width, depth = size
    if min(width / layout.columns, depth / layout.rows) < MIN_TILE_MM:
        raise ValueError(
            f"Tiles of {width / layout.columns:.0f} x {depth / layout.rows:.0f} mm are too small. "
            f"Each side needs {MIN_TILE_MM:g} mm or more."
        )
    needed = layout.hole_mm + 2.0 * HOLE_MARGIN_MM + RECESS_MM
    if layout.hole_mm and (not math.isfinite(base_mm) or base_mm < needed):
        raise ValueError(
            f"Holes of {layout.hole_mm:g} mm need a base of {needed:.1f} mm. "
            "Increase --base-mm or use smaller --tile-holes."
        )
    if layout.hole_mm:
        xs, ys = tile_cuts(0.0, width, layout.columns), tile_cuts(0.0, depth, layout.rows)
        _holes(layout, xs, ys, footprint, base_mm)


def tile_path(out: Path, row: int, column: int) -> Path:
    """Return the file name of a tile, such as city-r1c2.3mf."""
    return out.with_name(f"{out.stem}-r{row}c{column}{out.suffix}")


def tile_paths(out: Path, layout: TileLayout) -> list[Path]:
    """Return every file that a layout can write. Tiles without any part are left out later."""
    return [
        tile_path(out, row, column)
        for row in range(1, layout.rows + 1)
        for column in range(1, layout.columns + 1)
    ]


def _holes(
    layout: TileLayout, xs: list[float], ys: list[float], footprint: Polygon, base_mm: float
) -> Manifold:
    """Return horizontal cylinders across the cuts, two for each shared side if they fit."""
    west, south, east, north = footprint.bounds
    radius, reach = layout.hole_mm / 2.0, layout.hole_depth_mm
    z = (base_mm - RECESS_MM) / 2.0
    prepare(footprint)
    placed: list[Polygon] = []
    cutters: list[Manifold] = []
    for upright, cuts, stops in (
        (True, xs, [south, *ys, north]),
        (False, ys, [west, *xs, east]),
    ):
        rod = Manifold.cylinder(2.0 * reach, radius, radius, 48).translate((0.0, 0.0, -reach))
        # Along x for an upright cut, along y otherwise.
        rod = rod.rotate((0.0, 90.0, 0.0) if upright else (90.0, 0.0, 0.0))
        for cut in cuts:
            for start, end in zip(stops, stops[1:], strict=False):
                ends = [(cut, start), (cut, end)] if upright else [(start, cut), (end, cut)]
                shared = LineString(ends).intersection(footprint)
                lines = [line for line in getattr(shared, "geoms", [shared]) if line.length > 0.0]
                if not lines:
                    continue
                side = max(lines, key=lambda line: line.length)
                found = False
                for share in (0.25, 0.75, 0.5):
                    if share == 0.5 and found:
                        continue
                    spot = side.interpolate(share, normalized=True)
                    dx, dy = (reach, radius) if upright else (radius, reach)
                    dx, dy = dx + HOLE_MARGIN_MM, dy + HOLE_MARGIN_MM
                    room = box(spot.x - dx, spot.y - dy, spot.x + dx, spot.y + dy)
                    if not footprint.contains(room) or any(room.intersects(p) for p in placed):
                        continue
                    placed.append(room)
                    cutters.append(rod.translate((spot.x, spot.y, z)))
                    found = True
    if not cutters:
        raise ValueError("The tile holes do not fit between the tiles. Use smaller --tile-holes.")
    return Manifold.batch_boolean(cutters, OpType.Add)


def _to_manifold(mesh: trimesh.Trimesh) -> Manifold:
    solid = Manifold(
        Mesh64(
            vert_properties=np.asarray(mesh.vertices, dtype=np.float64),
            tri_verts=np.asarray(mesh.faces, dtype=np.uint64),
        )
    )
    if solid.is_empty():
        raise RuntimeError("The model cannot be cut into tiles because it is not watertight.")
    return solid


def _split(solid: Manifold, axis: tuple[float, float, float], cuts: list[float]) -> list[Manifold]:
    """Cut a solid at rising positions along an axis."""
    pieces = []
    for cut in cuts:
        ahead, behind = solid.split_by_plane(axis, cut)
        pieces.append(behind)
        solid = ahead
    return [*pieces, solid]


def _is_closed(mesh: trimesh.Trimesh) -> bool:
    merged = mesh.copy()
    merged.merge_vertices()
    return bool(merged.is_watertight)


def _to_closed_mesh(solid: Manifold) -> trimesh.Trimesh:
    """Convert a piece with the first edge limit that gives a closed mesh."""
    for min_edge_mm in CUT_EDGES_MM:
        mesh = to_trimesh(solid, min_edge_mm)
        if _is_closed(mesh):
            break
    return mesh


def _cut(
    solids: dict[str, Manifold], layout: TileLayout, xs: list[float], ys: list[float]
) -> list[Tile]:
    grid: dict[tuple[int, int], dict[str, Manifold]] = {}
    for name, solid in solids.items():
        for column, strip in enumerate(_split(solid, (1.0, 0.0, 0.0), xs), start=1):
            for index, piece in enumerate(_split(strip, (0.0, 1.0, 0.0), ys)):
                piece = without_flakes(piece)
                if piece.volume() >= MIN_PIECE_MM3:
                    grid.setdefault((layout.rows - index, column), {})[name] = piece
    tiles = []
    for (row, column), pieces in sorted(grid.items()):
        boxes = [piece.bounding_box() for piece in pieces.values()]
        corner = (-min(b[0] for b in boxes), -min(b[1] for b in boxes), 0.0)
        parts = {name: _to_closed_mesh(piece.translate(corner)) for name, piece in pieces.items()}
        tiles.append(Tile(row, column, parts))
    return tiles


def split_tiles(
    meshes: Parts, layout: TileLayout, *, footprint: Polygon, base_mm: float
) -> list[Tile]:
    """Cut every part of a model along the same planes.

    The whole model is finished before the cut, so buildings, roads and terrain continue in the
    next tile without a step. The footprint is the solid area of the base in model coordinates.
    """
    if not meshes:
        raise ValueError("Cannot split an empty model into tiles.")
    low = np.min([mesh.bounds[0] for mesh in meshes.values()], axis=0)
    high = np.max([mesh.bounds[1] for mesh in meshes.values()], axis=0)
    width, depth = (high - low)[:2]
    validate_tiles(layout, size=(width, depth), footprint=footprint, base_mm=base_mm)
    solids = {name: _to_manifold(mesh) for name, mesh in meshes.items()}
    for shift in CUT_SHIFTS_MM:
        xs = tile_cuts(low[0], high[0], layout.columns, shift)
        ys = tile_cuts(low[1], high[1], layout.rows, shift)
        ready = solids
        if layout.hole_mm:
            holes = _holes(layout, xs, ys, footprint, base_mm)
            ready = {name: solid - holes for name, solid in solids.items()}
        tiles = _cut(ready, layout, xs, ys)
        if all(_is_closed(mesh) for tile in tiles for mesh in tile.parts.values()):
            break
    return tiles
