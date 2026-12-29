"""Shared 2D polygon helpers and the overlay precision grid."""

from __future__ import annotations

from shapely import make_valid, set_precision, union_all
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon

# Overlays on a 1-micron grid stay correct where footprints share almost identical edges;
# full floating-point precision can return a wrong difference there.
GRID_MM = 0.001


def extract_polygonal(geom: object) -> Polygon | MultiPolygon | None:
    """Return only the polygonal components of a Shapely geometry."""
    if geom is None or geom.is_empty:  # type: ignore[attr-defined]
        return None
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom
    if isinstance(geom, GeometryCollection):
        polys: list[Polygon] = []
        for item in geom.geoms:
            if isinstance(item, Polygon) and not item.is_empty:
                polys.append(item)
            elif isinstance(item, MultiPolygon):
                polys.extend(p for p in item.geoms if not p.is_empty)
        if not polys:
            return None
        merged = union_all(polys, grid_size=GRID_MM)
        if isinstance(merged, (Polygon, MultiPolygon)) and not merged.is_empty:
            return merged
    return None


def clean_geometry(geom: Polygon | MultiPolygon) -> Polygon | MultiPolygon | None:
    """Repair self-intersections and degenerate rings, then snap to the overlay grid."""
    if geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    cleaned = extract_polygonal(geom)
    if cleaned is None or cleaned.is_empty:
        return None
    if not cleaned.is_valid:
        cleaned = extract_polygonal(cleaned.buffer(0))
        if cleaned is None:
            return None
    return extract_polygonal(set_precision(cleaned, GRID_MM))
