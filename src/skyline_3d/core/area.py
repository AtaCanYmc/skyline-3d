"""A district or an island in GeoJSON as the outline of the plate."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from shapely import affinity, set_precision, union_all
from shapely.geometry import MultiPolygon, Polygon, box

from skyline_3d.core.geometry import GRID_MM, clean_geometry, extract_polygonal
from skyline_3d.core.projection import CityGrid

# Narrow necks break off, and pointed corners are too thin to print.
MIN_NECK_MM = 2.0
# Borders have far more points than a printer can show.
SIMPLIFY_MM = 0.05
MAX_RADIUS_M = 20_000.0
_MAX_DEPTH = 20


class AreaError(ValueError):
    """Raised when an area file cannot be used."""


@dataclass(frozen=True, slots=True)
class Area:
    """An outline in meters around the center of the square that encloses it."""

    lat: float
    lon: float
    radius_m: float
    outline_m: Polygon
    piece_count: int = 1


def _largest(geom: Polygon | MultiPolygon) -> Polygon:
    pieces = geom.geoms if isinstance(geom, MultiPolygon) else [geom]
    return Polygon(max(pieces, key=lambda piece: piece.area).exterior)


def _outer_rings(node: object, depth: int = 0) -> list[object]:
    """Collect the outer ring of every polygon in a GeoJSON object."""
    if not isinstance(node, dict) or depth > _MAX_DEPTH:
        return []
    kind = node.get("type")
    if kind == "Feature":
        return _outer_rings(node.get("geometry"), depth + 1)
    if kind in ("FeatureCollection", "GeometryCollection"):
        children = node.get("features" if kind == "FeatureCollection" else "geometries")
        children = children if isinstance(children, list) else []
        return [ring for child in children for ring in _outer_rings(child, depth + 1)]
    coordinates = node.get("coordinates")
    if kind not in ("Polygon", "MultiPolygon") or not isinstance(coordinates, list):
        return []
    polygons = [coordinates] if kind == "Polygon" else coordinates
    return [polygon[0] for polygon in polygons if isinstance(polygon, list) and polygon]


def _read_document(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise AreaError(f"Area file {path} is not valid GeoJSON: {exc}") from exc


def _read_rings(document: object, label: str) -> list[np.ndarray]:
    rings = []
    for ring in _outer_rings(document):
        try:
            points = np.array([(point[0], point[1]) for point in ring], dtype=float)
        except (TypeError, ValueError, IndexError, KeyError) as exc:
            raise AreaError(f"{label} has a point without coordinates.") from exc
        if len(points) < 4:
            continue
        if not (np.abs(points) <= (180.0, 90.0)).all():
            raise AreaError(
                f"{label} has a point outside the world. "
                "Expected longitude and latitude in degrees (WGS84)."
            )
        rings.append(points)
    if not rings:
        raise AreaError(f"{label} has no polygon.")
    return rings


def read_area(source: Path | dict[str, Any], *, rotate_deg: float = 0.0) -> Area:
    """Read the largest connected piece of a GeoJSON file or object. Holes in it are filled."""
    if isinstance(source, dict):
        label, document = "The GeoJSON area", source
    else:
        label, document = f"Area file {source}", _read_document(source)
    rings = _read_rings(document, label)

    def project(grid: CityGrid) -> Polygon | MultiPolygon | None:
        pieces = []
        for ring in rings:
            points = np.column_stack(grid.from_wgs84(ring[:, 0], ring[:, 1]))
            if np.isfinite(points).all():
                pieces.append(clean_geometry(Polygon(points)))
        return extract_polygonal(union_all([piece for piece in pieces if piece is not None]))

    lon, lat = rings[0][0].tolist()
    # The first grid only finds the center. The second one is the grid of the model.
    first = project(CityGrid(lat, lon, rotate_deg))
    if first is None:
        raise AreaError(f"{label} has no polygon with an area.")
    west, south, east, north = _largest(first).bounds
    if max(east - west, north - south) > 2.0 * MAX_RADIUS_M:
        raise AreaError(
            f"The area is {max(east - west, north - south) / 1000.0:.0f} km wide. "
            f"Use one of {2.0 * MAX_RADIUS_M / 1000.0:.0f} km or less."
        )
    lons, lats = CityGrid(lat, lon, rotate_deg).to_wgs84(
        [(west + east) / 2.0], [(south + north) / 2.0]
    )
    lat, lon = float(lats[0]), float(lons[0])
    placed = project(CityGrid(lat, lon, rotate_deg))
    if placed is None:
        raise AreaError(f"{label} has no polygon with an area.")
    outline = _largest(placed)
    return Area(
        lat=lat,
        lon=lon,
        radius_m=max(abs(value) for value in outline.bounds),
        outline_m=outline,
        piece_count=len(placed.geoms) if isinstance(placed, MultiPolygon) else 1,
    )


def area_outline(area: Area, width_mm: float) -> Polygon:
    """Scale an area to the plate, without necks and corners that are too thin to print."""
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        raise ValueError(f"Invalid width_mm {width_mm!r}: expected finite value > 0.")
    if not math.isfinite(area.radius_m) or area.radius_m <= 0.0:
        raise ValueError(f"Invalid area radius {area.radius_m!r}: expected finite value > 0.")
    scale, half = width_mm / (2.0 * area.radius_m), width_mm / 2.0
    placed = affinity.affine_transform(area.outline_m, [scale, 0.0, 0.0, scale, half, half])
    opened = placed.buffer(-MIN_NECK_MM / 2.0).buffer(MIN_NECK_MM / 2.0)
    smooth = opened.simplify(SIMPLIFY_MM).intersection(box(0.0, 0.0, width_mm, width_mm))
    outline = extract_polygonal(set_precision(smooth, GRID_MM))
    if outline is None:
        raise AreaError("The area is too thin to print at this size. Increase --width-mm.")
    return _largest(outline)
