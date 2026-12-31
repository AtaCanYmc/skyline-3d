"""Build the test print that shows which --inlay-gap-mm fits a printer.

Run from the repository root: python scripts/build_inlay_gauge.py
One plate has the same pocket with a different gap each time. The loose piece is tried in all
of them. Depth, corners and extrusion come from the code that makes the inlays of a city.
"""

from __future__ import annotations

from pathlib import Path

import trimesh
from manifold3d import Manifold, OpType
from shapely import affinity
from shapely.geometry import MultiPolygon, Point, Polygon, box

from skyline_3d.core.export import export_mesh
from skyline_3d.core.inlays import POCKET_DEPTH_MM, _offset, _solid
from skyline_3d.core.mesh_blocks import extrude_polygon, to_trimesh
from skyline_3d.core.plate import _draw, _join_letters, _line_layout

OUT = Path("docs/assets/inlay-gauge.stl")
GAPS_MM = (0.10, 0.15, 0.20, 0.25, 0.30)
BASE_MM = 2.5
TEXT_MM, TEXT_RISE_MM = 5.0, 0.6
PITCH_MM, DEPTH_MM = 24.0, 32.0
PIECE_Y_MM = 20.0
# Small enough to keep the piece on its floor, large enough to push it out with a pen.
PUSH_HOLE_MM = 5.0


def piece_outline() -> Polygon:
    """Return a street corner with a block inside, a wide end and a narrow lane."""
    street = box(-9.0, -7.0, 9.0, 7.0) - box(-1.5, -3.0, 5.5, 3.0)
    lane = box(-6.0, 7.0, -4.5, 9.0)
    slant = Polygon([(9.0, -7.0), (9.0, -2.0), (4.0, -7.0)])
    return (street - slant).union(lane)


def _extrude(outline: Polygon | MultiPolygon, z: float, height: float) -> Manifold:
    parts = outline.geoms if isinstance(outline, MultiPolygon) else [outline]
    solids = [extrude_polygon(part, z_bottom=z, height=height) for part in parts]
    return Manifold.batch_boolean([solid for solid in solids if solid is not None], OpType.Add)


def build_gauge() -> tuple[trimesh.Trimesh, trimesh.Trimesh]:
    """Return the plate with its pockets, and the piece at the origin."""
    piece = piece_outline()
    plate = _extrude(box(0.0, 0.0, PITCH_MM * len(GAPS_MM), DEPTH_MM), 0.0, BASE_MM)
    floor = BASE_MM - POCKET_DEPTH_MM
    for index, gap_mm in enumerate(GAPS_MM):
        x = PITCH_MM * (index + 0.5)
        pocket = _offset(piece, gap_mm)
        assert pocket is not None
        plate -= _extrude(affinity.translate(pocket, x, PIECE_Y_MM), floor, BASE_MM)
        hole = Point(x - 5.0, PIECE_Y_MM).buffer(PUSH_HOLE_MM / 2.0)
        plate -= _extrude(hole, -1.0, BASE_MM + 2.0)
        strokes, pen, _ = _line_layout(f"{gap_mm:.2f}", TEXT_MM)
        text = affinity.translate(_join_letters(_draw(strokes, pen)), x, 5.5)
        plate += _extrude(text, BASE_MM - 0.2, TEXT_RISE_MM + 0.2)
    return to_trimesh(plate), _solid(piece, POCKET_DEPTH_MM)


def main() -> None:
    """Write the plate and two pieces, one of them as a spare, side by side."""
    plate, piece = build_gauge()
    pieces = [piece.copy().apply_translation((x, -13.0, 0.0)) for x in (12.0, 36.0)]
    report = export_mesh(trimesh.util.concatenate([plate, *pieces]), OUT)
    print(report)


if __name__ == "__main__":
    main()
