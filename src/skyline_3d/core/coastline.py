"""Turn open OSM coastline ways into sea polygons."""

from __future__ import annotations

import math

from shapely import STRtree, union_all
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import polygonize

from skyline_3d.core.geometry import GRID_MM, extract_polygonal

_PROBE_MM = 0.02


def sea_from_coastlines(
    lines: list[list[tuple[float, float]]], area: Polygon
) -> Polygon | MultiPolygon | None:
    """Return the part of area that lies on the sea side of the coastlines.

    OSM draws coastlines with land on the left and sea on the right. The coast splits the area
    into faces, and each face takes the side that most of its coastline votes for. A coastline
    that ends inside the area votes for both sides equally, so incomplete data never floods it.
    """
    coast = [LineString(points) for points in lines if len(points) >= 2]
    coast = [line for line in coast if line.length > 0.0 and line.intersects(area)]
    if not coast:
        return None
    edges = union_all(
        [line.intersection(area) for line in coast] + [area.exterior], grid_size=GRID_MM
    )
    faces = list(polygonize(edges))
    if not faces:
        return None

    tree = STRtree(faces)
    votes = [0.0] * len(faces)
    for line in coast:
        points = list(line.coords)
        for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
            clipped = LineString([(ax, ay), (bx, by)]).intersection(area)
            length = math.hypot(bx - ax, by - ay)
            if clipped.length <= 0.0 or length <= 0.0:
                continue
            pieces = (
                [clipped]
                if isinstance(clipped, LineString)
                else [g for g in getattr(clipped, "geoms", ()) if isinstance(g, LineString)]
            )
            right_x, right_y = (by - ay) / length, -(bx - ax) / length
            for piece in pieces:
                if piece.length <= 0.0:
                    continue
                middle = piece.interpolate(0.5, normalized=True)
                for side in (1.0, -1.0):
                    probe = Point(
                        middle.x + side * right_x * _PROBE_MM,
                        middle.y + side * right_y * _PROBE_MM,
                    )
                    for index in tree.query(probe, predicate="within"):
                        votes[int(index)] += side * piece.length

    sea = [face for face, vote in zip(faces, votes, strict=True) if vote > GRID_MM]
    return extract_polygonal(union_all(sea, grid_size=GRID_MM)) if sea else None
