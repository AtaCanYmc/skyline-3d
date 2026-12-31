"""Coordinate projection, height normalization, and 2D polygon cleanup."""

from __future__ import annotations

import hashlib
import math
import re
import statistics
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, replace
from itertools import groupby

from shapely import STRtree, difference, intersection, union_all
from shapely.geometry import LineString, MultiPolygon, Polygon

from skyline_3d.core.coastline import sea_from_coastlines
from skyline_3d.core.geometry import GRID_MM, clean_geometry, extract_polygonal
from skyline_3d.core.osm import RawBuilding, RawFeature
from skyline_3d.core.plate import Shape, city_area
from skyline_3d.core.projection import CityGrid, validate_coordinates
from skyline_3d.core.roofs import (
    MIN_ROOF_MM,
    Roof,
    build_roof,
    resolve_roof_height_m,
    roof_shape,
    roof_span,
    stagger_roof,
)

DEFAULT_HEIGHT_M = 9.0
DEFAULT_LEVEL_HEIGHT_M = 3.2
# With fewer known heights, their median was no better than the default. See ADR-0002.
MIN_KNOWN_HEIGHTS = 20
FEET_TO_METERS = 0.3048
# Estimated heights stay within this share of the default height.
HEIGHT_VARIATION = 0.2
# Only tagged buildings at least this tall count as towers.
TOWER_MIN_HEIGHT_M = 15.0
# From this share on, the parts describe the building and its outline only fills the gaps.
PARTS_COVER_SHARE = 0.5
MIN_BUILDING_MM = 0.2
DEFAULT_PIER_WIDTH_M = 4.0
DEFAULT_ROUTE_MM = 1.2
MIN_ROUTE_MM = 0.4
# Bridges keep this much ground next to the road, so the deck stands out from the water.
BRIDGE_EDGE_MM = 0.4
ROAD_WIDTHS_M: dict[str, float] = {
    "motorway": 14.0,
    "trunk": 13.0,
    "primary": 11.0,
    "secondary": 9.0,
    "tertiary": 7.0,
    "residential": 5.5,
    "unclassified": 5.0,
    "living_street": 5.0,
    "pedestrian": 5.0,
}
TRACK_WIDTH_M = 3.0

_HEIGHT_RE = re.compile(
    r"^\s*(?P<value>[+-]?\d+(?:[.,]\d+)?)\s*(?P<unit>m|meter|meters|ft|feet|')?\s*$",
    re.IGNORECASE,
)


class NormalizationError(ValueError):
    """Raised when building footprints cannot be normalized into printable geometry."""


@dataclass(frozen=True, slots=True)
class NormalizedBuilding:
    """Cleaned building footprint in millimeter print coordinates."""

    osm_id: str
    geometry: Polygon | MultiPolygon
    height_mm: float
    height_m: float
    height_source: str
    roof: Roof | None = None
    # The building a part belongs to. Empty for a building of its own.
    owner_id: str = ""
    highlighted: bool = False

    @property
    def walls_mm(self) -> float:
        """Height up to the eaves."""
        return self.height_mm - (self.roof.height_mm if self.roof is not None else 0.0)


@dataclass(frozen=True, slots=True)
class NormalizationResult:
    """Normalized building collection and print-space scaling metadata."""

    buildings: list[NormalizedBuilding]
    scale_mm_per_m: float
    width_mm: float
    depth_mm: float
    utm_epsg: int
    total_input: int
    missing_height_count: int
    filtered_count: int
    water: Polygon | MultiPolygon | None = None
    parks: Polygon | MultiPolygon | None = None
    roads: Polygon | MultiPolygon | None = None
    shape: Shape = "square"
    route: Polygon | MultiPolygon | None = None
    rotate_deg: float = 0.0
    # Height given to buildings without one in the map, before it is varied.
    default_height_m: float = DEFAULT_HEIGHT_M
    # Printable buildings with a height in the map. Counted only to estimate the others.
    known_height_count: int = 0

    @property
    def building_count(self) -> int:
        """Number of buildings, with all parts of one building counted once."""
        return len({b.owner_id or b.osm_id for b in self.buildings})

    @property
    def height_sources(self) -> dict[str, int]:
        """Number of buildings per source of their height, which add up to building_count.

        A building with parts from several sources counts for the least certain one.
        """
        ranks = {"height": 0, "building:levels": 1, "default": 2}
        worst: dict[str, str] = {}
        for b in self.buildings:
            key = b.owner_id or b.osm_id
            worst[key] = max(worst.get(key, "height"), b.height_source, key=ranks.__getitem__)
        counts = Counter(worst.values())
        estimated = self.known_height_count >= MIN_KNOWN_HEIGHTS
        return {
            "height": counts["height"],
            "building:levels": counts["building:levels"],
            "estimate": counts["default"] if estimated else 0,
            "default": 0 if estimated else counts["default"],
        }


def _parse_length_m(value: str) -> float | None:
    """Parse a positive length in meters or feet."""
    match = _HEIGHT_RE.match(value)
    if match is None:
        return None
    length = float(match.group("value").replace(",", "."))
    if (match.group("unit") or "m").lower() in ("ft", "feet", "'"):
        length *= FEET_TO_METERS
    return length if math.isfinite(length) and length > 0.0 else None


def parse_height_meters(
    tags: dict[str, str],
    *,
    default_height_m: float = DEFAULT_HEIGHT_M,
    level_height_m: float = DEFAULT_LEVEL_HEIGHT_M,
) -> tuple[float, str]:
    """Resolve building height in meters using height > building:levels * 3.2 > default."""
    tagged = _parse_length_m(tags.get("height", ""))
    if tagged is not None:
        return tagged, "height"

    raw_levels = tags.get("building:levels")
    if raw_levels:
        cleaned = raw_levels.strip().replace(",", ".")
        try:
            levels = float(cleaned)
        except ValueError:
            levels = 0.0
        if math.isfinite(levels) and levels > 0.0:
            return levels * level_height_m, "building:levels"

    return default_height_m, "default"


def vary_height(height_m: float, *, osm_id: str, area_m2: float) -> float:
    """Spread a default height within HEIGHT_VARIATION, the same way on every run.

    Larger footprints lean towards taller buildings. The rest comes from a hash of the OSM id.
    """
    digest = hashlib.sha256(osm_id.encode("utf-8")).digest()
    noise = int.from_bytes(digest[:4], "big") / 0xFFFFFFFF
    size = min(area_m2 / 600.0, 1.0)
    return height_m * (1.0 + HEIGHT_VARIATION * (2.0 * (0.7 * noise + 0.3 * size) - 1.0))


def _widen_tower(
    footprint: Polygon | MultiPolygon, min_tower_mm: float
) -> Polygon | MultiPolygon | None:
    """Return a round footprint of min_tower_mm if the original is narrower than that."""
    corners = list(footprint.minimum_rotated_rectangle.exterior.coords)
    longest = max(math.dist(a, b) for a, b in zip(corners, corners[1:], strict=False))
    if longest >= min_tower_mm:
        return None
    return clean_geometry(footprint.centroid.buffer(min_tower_mm / 2.0, quad_segs=8))


def _project_ring(
    ring: list[tuple[float, float]],
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
) -> list[tuple[float, float]]:
    lons = [pt[0] for pt in ring]
    lats = [pt[1] for pt in ring]
    xs, ys = grid.from_wgs84(lons, lats)
    return [
        (x * scale_mm_per_m + half_width_mm, y * scale_mm_per_m + half_width_mm)
        for x, y in zip(xs.tolist(), ys.tolist(), strict=True)
    ]


def _build_footprint(
    raw: RawBuilding | RawFeature,
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
) -> Polygon | MultiPolygon | None:
    outer_polys: list[Polygon | MultiPolygon] = []
    for ring in raw.outer_rings:
        projected = _project_ring(ring, grid, scale_mm_per_m, half_width_mm)
        if len(projected) < 4:
            continue
        poly = clean_geometry(Polygon(projected))
        if poly is not None:
            outer_polys.append(poly)

    if not outer_polys:
        return None

    footprint = extract_polygonal(union_all(outer_polys, grid_size=GRID_MM))
    if footprint is None:
        return None

    if raw.inner_rings:
        hole_polys: list[Polygon | MultiPolygon] = []
        for ring in raw.inner_rings:
            projected = _project_ring(ring, grid, scale_mm_per_m, half_width_mm)
            if len(projected) < 4:
                continue
            hole = clean_geometry(Polygon(projected))
            if hole is not None:
                hole_polys.append(hole)
        if hole_polys:
            footprint = extract_polygonal(
                difference(footprint, union_all(hole_polys), grid_size=GRID_MM)
            )

    return clean_geometry(footprint) if footprint is not None else None


def _apply_min_wall_filter(
    geom: Polygon | MultiPolygon,
    min_wall_mm: float,
) -> Polygon | MultiPolygon | None:
    """Filter or clean sub-threshold thin sections using morphological opening."""
    if min_wall_mm <= 0.0:
        return geom
    half = min_wall_mm / 2.0
    opened = geom.buffer(-half, join_style="mitre").buffer(half, join_style="mitre")
    # Mitred buffers are occasionally self-intersecting, which GEOS overlays reject.
    opened = clean_geometry(opened)
    if opened is None:
        return None
    # Mitred corners can also overshoot the source footprint and re-enter a neighbour.
    kept = extract_polygonal(intersection(opened, geom, grid_size=GRID_MM))
    cleaned = clean_geometry(kept) if kept is not None else None
    if cleaned is None or cleaned.area < (min_wall_mm * min_wall_mm * 0.5):
        return None
    return cleaned


def _normalize_polygon_layer(
    features: list[RawFeature] | None,
    *,
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
    clip_box: Polygon,
    subtract: list[Polygon | MultiPolygon],
    extra: Polygon | MultiPolygon | None = None,
) -> Polygon | MultiPolygon | None:
    polys: list[Polygon | MultiPolygon] = [] if extra is None else [extra]
    for feat in features or []:
        geom = _build_footprint(feat, grid, scale_mm_per_m, half_width_mm)
        if geom is None:
            continue
        clipped = extract_polygonal(geom.intersection(clip_box))
        if clipped is not None and not clipped.is_empty:
            polys.append(clipped)
    if not polys:
        return None
    merged = extract_polygonal(union_all(polys, grid_size=GRID_MM))
    if merged is None:
        return None
    for mask in subtract:
        merged = extract_polygonal(difference(merged, mask, grid_size=GRID_MM))
        if merged is None or merged.is_empty:
            return None
    return clean_geometry(merged)


def _street_width_m(tags: dict[str, str]) -> float:
    """Return the drawn width of a street or a railway track."""
    return ROAD_WIDTHS_M.get(tags.get("highway", ""), TRACK_WIDTH_M)


def _close_gaps(geom: Polygon | MultiPolygon, min_wall_mm: float) -> Polygon | MultiPolygon:
    """Fill gaps that would leave ground too thin to print, such as between parallel tracks."""
    if min_wall_mm <= 0.0:
        return geom
    half = min_wall_mm / 2.0
    grown = geom.buffer(half, join_style="mitre", mitre_limit=2.0).buffer(
        -half, join_style="mitre", mitre_limit=2.0
    )
    cleaned_grown = clean_geometry(grown)
    if cleaned_grown is None:
        return geom
    closed = extract_polygonal(union_all([geom, cleaned_grown], grid_size=GRID_MM))
    return geom if closed is None else closed


def _add_squares(
    streets: Polygon | MultiPolygon | None,
    features: list[RawFeature] | None,
    parks: list[RawFeature] | None,
    *,
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
    clip_box: Polygon,
    min_wall_mm: float,
    subtract: list[Polygon | MultiPolygon],
) -> Polygon | MultiPolygon | None:
    """Add pedestrian areas to the streets. Lawns on a square stay, and so does a square in a park.

    Of two areas that overlap, the smaller one lies on top of the larger one.
    """
    frame = (grid, scale_mm_per_m, half_width_mm)
    areas = [_build_footprint(feat, *frame) for feat in features or [] if feat.is_area]
    squares = [area for area in areas if area is not None and area.intersects(clip_box)]
    if not squares:
        return streets
    lawns = [lawn for feat in parks or [] if (lawn := _build_footprint(feat, *frame)) is not None]
    tree = STRtree(lawns)
    shapes: list[Polygon | MultiPolygon] = []
    for square in squares:
        smaller = [
            lawns[int(i)] for i in sorted(tree.query(square)) if lawns[int(i)].area < square.area
        ]
        shape: Polygon | MultiPolygon | None = square
        if smaller:
            covered = union_all(smaller, grid_size=GRID_MM)
            shape = extract_polygonal(difference(square, covered, grid_size=GRID_MM))
        if shape is not None:
            shape = extract_polygonal(intersection(shape, clip_box, grid_size=GRID_MM))
        if shape is not None:
            shape = _apply_min_wall_filter(shape, min_wall_mm)
        if shape is not None:
            shapes.append(shape)
    if not shapes:
        return streets
    merged = extract_polygonal(
        union_all(shapes if streets is None else [streets, *shapes], grid_size=GRID_MM)
    )
    if merged is not None:
        merged = _close_gaps(merged, min_wall_mm)
    for mask in subtract:
        merged = extract_polygonal(difference(merged, mask, grid_size=GRID_MM))
    return None if merged is None else clean_geometry(merged)


def _normalize_road_layer(
    features: list[RawFeature] | None,
    *,
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
    clip_box: Polygon,
    min_wall_mm: float,
    subtract: list[Polygon | MultiPolygon],
) -> Polygon | MultiPolygon | None:
    if not features:
        return None
    min_half_mm = max(0.35, min_wall_mm * 0.5)
    buffered: list[Polygon | MultiPolygon] = []
    for feat in features:
        if feat.is_area:
            continue
        half_road_mm = max(min_half_mm, (_street_width_m(feat.tags) * scale_mm_per_m) / 2.0)
        for line_coords in feat.outer_rings:
            projected = _project_ring(line_coords, grid, scale_mm_per_m, half_width_mm)
            if len(projected) < 2:
                continue
            line = LineString(projected)
            if line.is_empty or line.length <= 0.0:
                continue
            poly = extract_polygonal(line.buffer(half_road_mm, cap_style="round"))
            if poly is None:
                continue
            clipped = extract_polygonal(poly.intersection(clip_box))
            if clipped is not None and not clipped.is_empty:
                buffered.append(clipped)
    if not buffered:
        return None
    merged = extract_polygonal(union_all(buffered, grid_size=GRID_MM))
    if merged is None:
        return None
    merged = _close_gaps(merged, min_wall_mm)
    for mask in subtract:
        merged = extract_polygonal(difference(merged, mask, grid_size=GRID_MM))
        if merged is None or merged.is_empty:
            return None
    return clean_geometry(merged)


def _bridge_decks(
    decks: list[RawFeature] | None,
    roads: list[RawFeature] | None,
    *,
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
    min_wall_mm: float,
) -> Polygon | MultiPolygon | None:
    """Return piers and bridges, which keep the ground level where they cross water."""
    frame = (grid, scale_mm_per_m, half_width_mm)
    min_half_mm = max(0.35, min_wall_mm * 0.5)
    lines: list[tuple[list[tuple[float, float]], float]] = []
    shapes: list[Polygon | MultiPolygon] = []
    for feat in decks or []:
        ring = feat.outer_rings[0]
        if ring[0] == ring[-1]:
            area = _build_footprint(feat, *frame)
            if area is not None:
                shapes.append(area)
        else:
            width_m = _parse_length_m(feat.tags.get("width", "")) or DEFAULT_PIER_WIDTH_M
            lines.append((ring, max(min_half_mm, width_m * scale_mm_per_m / 2.0)))
    for feat in roads or []:
        if feat.tags.get("bridge", "no") == "no":
            continue
        if feat.is_area:
            area = _build_footprint(feat, *frame)
            if area is not None:
                shapes.append(area)
            continue
        width_m = _street_width_m(feat.tags)
        half_mm = max(min_half_mm, width_m * scale_mm_per_m / 2.0) + BRIDGE_EDGE_MM
        lines.extend((line, half_mm) for line in feat.outer_rings)
    for line, half_mm in lines:
        deck = LineString(_project_ring(line, *frame)).buffer(half_mm, cap_style="flat")
        if not deck.is_empty:
            shapes.append(deck)
    return extract_polygonal(union_all(shapes, grid_size=GRID_MM)) if shapes else None


def _normalize_route(
    lines: list[list[tuple[float, float]]],
    *,
    grid: CityGrid,
    scale_mm_per_m: float,
    half_width_mm: float,
    clip_box: Polygon,
    route_mm: float,
    subtract: list[Polygon | MultiPolygon],
) -> Polygon | MultiPolygon:
    """Widen a route to a printable strip that runs around the buildings."""
    nearby = clip_box.buffer(2.0 * route_mm)
    strips: list[Polygon | MultiPolygon] = []
    for line in lines:
        points = _project_ring(line, grid, scale_mm_per_m, half_width_mm)
        # Points on the far side of the world have no position on this grid.
        for usable, run in groupby(points, key=lambda p: math.isfinite(p[0] + p[1])):
            path = list(run)
            if usable and len(path) >= 2:
                # Recorders store far more points than a printer can show.
                part = LineString(path).simplify(route_mm / 20.0).intersection(nearby)
                if part.length > 0.0:
                    strips.append(part.buffer(route_mm / 2.0))
    route = None
    if strips:
        route = extract_polygonal(union_all(strips, grid_size=GRID_MM))
        route = extract_polygonal(intersection(route, clip_box, grid_size=GRID_MM))
    if route is None or route.is_empty:
        points = [point for line in lines for point in line]
        lon, lat = points[len(points) // 2]
        raise NormalizationError(
            f"The route does not cross the plate. Its middle is at {lat:.5f}, {lon:.5f}."
        )
    for mask in subtract:
        route = extract_polygonal(difference(route, mask, grid_size=GRID_MM))
        # Recorded positions stray into buildings, which leaves slivers along the walls.
        route = None if route is None else _apply_min_wall_filter(route, MIN_ROUTE_MM)
        if route is None:
            raise NormalizationError("The route is completely covered by buildings.")
    return route


def _mark_highlights(
    buildings: list[NormalizedBuilding], highlight: Collection[str]
) -> list[NormalizedBuilding]:
    """Mark buildings by OSM id. The id of an outline includes all of its parts."""
    present = {b.osm_id for b in buildings} | {b.owner_id for b in buildings if b.owner_id}
    for osm_id in highlight:
        if osm_id not in present:
            raise NormalizationError(
                f"Building {osm_id!r} is not on the plate. Expected an id such as way/123 of a "
                "building in the area that is large enough to print."
            )
    return [
        replace(b, highlighted=True) if b.osm_id in highlight or b.owner_id in highlight else b
        for b in buildings
    ]


def validate_city_options(
    *,
    width_mm: float,
    min_wall_mm: float,
    z_scale: float,
    default_height_m: float,
    min_tower_mm: float,
    route_mm: float,
    level_height_m: float = DEFAULT_LEVEL_HEIGHT_M,
) -> None:
    """Reject numbers that no city can be built with."""
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        raise ValueError(f"Invalid width_mm {width_mm!r}: expected finite value > 0.")
    if not math.isfinite(min_wall_mm) or min_wall_mm < 0.0:
        raise ValueError(f"Invalid min_wall_mm {min_wall_mm!r}: expected finite value >= 0.")
    if not math.isfinite(z_scale) or z_scale <= 0.0:
        raise ValueError(f"Invalid z_scale {z_scale!r}: expected finite value > 0.")
    if not math.isfinite(default_height_m) or default_height_m <= 0.0:
        raise ValueError(
            f"Invalid default_height_m {default_height_m!r}: expected finite value > 0."
        )
    if not math.isfinite(level_height_m) or level_height_m <= 0.0:
        raise ValueError(f"Invalid level_height_m {level_height_m!r}: expected finite value > 0.")
    if not math.isfinite(min_tower_mm) or min_tower_mm < 0.0:
        raise ValueError(f"Invalid min_tower_mm {min_tower_mm!r}: expected finite value >= 0.")
    if not math.isfinite(route_mm) or route_mm < MIN_ROUTE_MM:
        raise ValueError(f"Invalid route_mm {route_mm!r}: expected {MIN_ROUTE_MM} mm or more.")


def normalize_buildings(
    raw_buildings: list[RawBuilding],
    *,
    lat: float,
    lon: float,
    radius_m: float,
    width_mm: float,
    min_wall_mm: float = 0.8,
    default_height_m: float = DEFAULT_HEIGHT_M,
    level_height_m: float = DEFAULT_LEVEL_HEIGHT_M,
    z_scale: float = 1.0,
    water_features: list[RawFeature] | None = None,
    park_features: list[RawFeature] | None = None,
    road_features: list[RawFeature] | None = None,
    coastline_features: list[RawFeature] | None = None,
    part_features: list[RawBuilding] | None = None,
    deck_features: list[RawFeature] | None = None,
    shape: Shape = "square",
    estimate_heights: bool = False,
    vary_default_height: bool = False,
    min_tower_mm: float = 0.0,
    uneven_ground: bool = False,
    rotate_deg: float = 0.0,
    highlight: Collection[str] = (),
    route_lines: list[list[tuple[float, float]]] | None = None,
    route_mm: float = DEFAULT_ROUTE_MM,
) -> NormalizationResult:
    """Project, clip, scale, filter, and resolve overlapping OSM building footprints."""
    validate_coordinates(lat, lon, radius_m)
    validate_city_options(
        width_mm=width_mm,
        min_wall_mm=min_wall_mm,
        z_scale=z_scale,
        default_height_m=default_height_m,
        level_height_m=level_height_m,
        min_tower_mm=min_tower_mm,
        route_mm=route_mm,
    )
    clip_box = city_area(shape, width_mm)
    if not raw_buildings and not part_features:
        raise NormalizationError(
            "No OSM buildings found in the requested area. "
            "Try increasing --radius or checking coordinates."
        )

    grid = CityGrid(lat, lon, rotate_deg)

    scale_mm_per_m = width_mm / (2.0 * radius_m)
    half_width_mm = width_mm / 2.0

    filtered_count = 0

    def project(raw: RawBuilding) -> Polygon | MultiPolygon | None:
        return _build_footprint(raw, grid, scale_mm_per_m, half_width_mm)

    def measure(
        raw: RawBuilding,
        geom: Polygon | MultiPolygon,
        inherited: tuple[float, str] | None = None,
    ) -> tuple[Polygon | MultiPolygon, float, float, str]:
        """Return the footprint, total height, roof height and height source of a building."""
        height_m, source = parse_height_meters(
            raw.tags,
            default_height_m=default_height_m,
            level_height_m=level_height_m,
        )
        # An inherited height is already a total, with the roof included.
        excludes_roof = source == "building:levels"
        if source == "default" and inherited is not None:
            height_m, source = inherited
        elif source == "default" and vary_default_height:
            area_m2 = geom.area / scale_mm_per_m**2
            height_m = vary_height(height_m, osm_id=raw.osm_id, area_m2=area_m2)
        elif source != "default" and height_m >= TOWER_MIN_HEIGHT_M and min_tower_mm > 0.0:
            geom = _widen_tower(geom, min_tower_mm) or geom

        shape = roof_shape(raw.tags)
        roof_m = 0.0
        if shape is not None:
            roof_m = resolve_roof_height_m(
                raw.tags,
                shape,
                span_m=roof_span(geom) / scale_mm_per_m,
                walls_m=height_m,
                level_height_m=level_height_m,
                parse_length=_parse_length_m,
            )
            if excludes_roof:
                height_m += roof_m
        return geom, height_m, roof_m, source

    def fit(
        raw: RawBuilding,
        measured: tuple[Polygon | MultiPolygon, float, float, str],
        owner_id: str = "",
    ) -> NormalizedBuilding | None:
        """Clip and clean a measured footprint, or return None if nothing printable remains."""
        geom, height_m, roof_m, source = measured
        clipped = extract_polygonal(intersection(geom, clip_box, grid_size=GRID_MM))
        if clipped is None or clipped.is_empty:
            return None
        filtered = _apply_min_wall_filter(clipped, min_wall_mm)
        if filtered is None:
            return None

        mm_per_m = scale_mm_per_m * z_scale
        height_mm = max(MIN_BUILDING_MM, height_m * mm_per_m)
        roof_mm = min(roof_m * mm_per_m, height_mm - MIN_BUILDING_MM)
        shape = roof_shape(raw.tags)
        roof = None
        if shape is not None and roof_mm >= MIN_ROOF_MM:
            roof = build_roof(raw.tags, shape, geom, roof_mm, north_deg=rotate_deg)
        return NormalizedBuilding(
            osm_id=raw.osm_id,
            geometry=filtered,
            height_mm=height_mm,
            height_m=height_m,
            height_source=source,
            roof=roof,
            owner_id=owner_id,
        )

    footprints = [(raw, project(raw)) for raw in raw_buildings]
    outlines: list[tuple[RawBuilding, Polygon | MultiPolygon]] = [
        (raw, geom) for raw, geom in footprints if geom is not None
    ]
    filtered_count += len(footprints) - len(outlines)

    known_heights: list[float] = []
    if estimate_heights:
        # Kiosks and sheds that are too small to print would pull the median down.
        for known in outlines:
            size = measure(*known)
            if size[3] != "default" and fit(known[0], size) is not None:
                known_heights.append(size[1])
        if len(known_heights) >= MIN_KNOWN_HEIGHTS:
            # measure() reads this variable for every building below.
            default_height_m = statistics.median(known_heights)

    # Parts replace the outline that holds most of them.
    parts_by_outline: dict[int | None, list[tuple[RawBuilding, Polygon | MultiPolygon]]] = {}
    outline_tree = STRtree([geom for _, geom in outlines])
    for raw in part_features or []:
        geom = project(raw)
        if geom is None:
            continue
        shares = {
            int(i): outlines[int(i)][1].intersection(geom).area / geom.area
            for i in sorted(outline_tree.query(geom))
        }
        best = max(shares, key=lambda i: shares[i], default=None)
        if best is not None and shares[best] < 0.5:
            best = None
        parts_by_outline.setdefault(best, []).append((raw, geom))

    candidates: list[NormalizedBuilding] = []
    for raw, geom in parts_by_outline.get(None, []):
        part = fit(raw, measure(raw, geom))
        if part is not None:
            candidates.append(part)
    for index, (raw, geom) in enumerate(outlines):
        measured = measure(raw, geom)
        outline = fit(raw, measured)
        inherited = (measured[1], measured[3])
        parts = [
            part
            for part_raw, part_geom in parts_by_outline.get(index, [])
            if (part := fit(part_raw, measure(part_raw, part_geom, inherited), raw.osm_id))
            is not None
        ]
        candidates.extend(parts)
        if outline is None:
            # A narrow outline can still have parts wide enough to print.
            filtered_count += not parts
            continue
        if parts:
            covered = union_all([part.geometry for part in parts], grid_size=GRID_MM)
            rest = extract_polygonal(difference(outline.geometry, covered, grid_size=GRID_MM))
            rest = None if rest is None else _apply_min_wall_filter(rest, min_wall_mm)
            if rest is None:
                continue
            if rest.area <= outline.geometry.area * (1.0 - PARTS_COVER_SHARE):
                lowest = min(parts, key=lambda part: part.height_mm)
                if lowest.height_mm < outline.height_mm:
                    outline = replace(
                        outline,
                        height_mm=lowest.height_mm,
                        height_m=lowest.height_m,
                        height_source=lowest.height_source,
                        roof=None,
                    )
            outline = replace(outline, geometry=rest)
        candidates.append(outline)

    if not candidates:
        raise NormalizationError(
            "All buildings were filtered out after clipping and min_wall_mm cleanup. "
            "Try reducing --min-wall-mm or increasing --width-mm."
        )

    # Resolve overlapping footprints deterministically: taller buildings take precedence.
    candidates.sort(key=lambda b: (-b.height_mm, b.osm_id))
    # Only neighbours can overlap, so subtract those instead of everything placed so far.
    neighbours = STRtree([b.geometry for b in candidates])
    placed: dict[int, Polygon | MultiPolygon] = {}
    resolved: list[NormalizedBuilding] = []

    for idx, bldg in enumerate(candidates):
        geom = bldg.geometry
        # A building can show below the slope of a taller roof. The solids are fused there.
        # On uneven ground only parts of one building share a level, so heights of different
        # buildings cannot be compared yet. Their solids are fused as well.
        taller = [
            placed[int(i)]
            for i in sorted(neighbours.query(geom))
            if int(i) in placed
            and candidates[int(i)].walls_mm >= bldg.height_mm
            and (
                not uneven_ground
                or (candidates[int(i)].owner_id or candidates[int(i)].osm_id)
                == (bldg.owner_id or bldg.osm_id)
            )
        ]
        if taller:
            occupied = union_all(taller, grid_size=GRID_MM)
            diff = extract_polygonal(difference(geom, occupied, grid_size=GRID_MM))
            if diff is None or diff.is_empty:
                filtered_count += 1
                continue
            geom = clean_geometry(diff)
            if geom is None:
                filtered_count += 1
                continue
            if min_wall_mm > 0.0:
                geom = _apply_min_wall_filter(geom, min_wall_mm)
                if geom is None:
                    filtered_count += 1
                    continue

        roof = None if bldg.roof is None else stagger_roof(bldg.roof, idx)
        resolved.append(replace(bldg, geometry=geom, roof=roof))
        placed[idx] = geom

    if not resolved:
        raise NormalizationError("No valid building geometry remained after overlap resolution.")

    resolved = _mark_highlights(resolved, frozenset(highlight))

    missing_height_count = len(
        {b.owner_id or b.osm_id for b in resolved if b.height_source == "default"}
    )

    building_union = extract_polygonal(union_all(list(placed.values()), grid_size=GRID_MM))
    building_masks = [building_union] if building_union is not None else []
    roads_geom = _normalize_road_layer(
        road_features,
        grid=grid,
        scale_mm_per_m=scale_mm_per_m,
        half_width_mm=half_width_mm,
        clip_box=clip_box,
        min_wall_mm=min_wall_mm,
        subtract=building_masks,
    )
    water_masks = list(building_masks)
    if roads_geom is not None:
        water_masks.append(roads_geom)
    coastlines = [
        _project_ring(line, grid, scale_mm_per_m, half_width_mm)
        for feat in coastline_features or []
        for line in feat.outer_rings
    ]
    water_geom = _normalize_polygon_layer(
        water_features,
        grid=grid,
        scale_mm_per_m=scale_mm_per_m,
        half_width_mm=half_width_mm,
        clip_box=clip_box,
        subtract=water_masks,
        extra=sea_from_coastlines(coastlines, clip_box),
    )
    # Parks keep clear of the water below a deck too, so nothing grows on a bridge.
    all_water = water_geom
    if water_geom is not None:
        decks_geom = _bridge_decks(
            deck_features,
            road_features,
            grid=grid,
            scale_mm_per_m=scale_mm_per_m,
            half_width_mm=half_width_mm,
            min_wall_mm=min_wall_mm,
        )
        if decks_geom is not None:
            water_geom = extract_polygonal(difference(water_geom, decks_geom, grid_size=GRID_MM))
    roads_geom = _add_squares(
        roads_geom,
        road_features,
        park_features,
        grid=grid,
        scale_mm_per_m=scale_mm_per_m,
        half_width_mm=half_width_mm,
        clip_box=clip_box,
        min_wall_mm=min_wall_mm,
        subtract=building_masks if water_geom is None else [*building_masks, water_geom],
    )
    park_masks = list(building_masks)
    if roads_geom is not None:
        park_masks.append(roads_geom)
    if all_water is not None:
        park_masks.append(all_water)
    route_geom = None
    if route_lines is not None:
        route_geom = _normalize_route(
            route_lines,
            grid=grid,
            scale_mm_per_m=scale_mm_per_m,
            half_width_mm=half_width_mm,
            clip_box=clip_box,
            route_mm=route_mm,
            subtract=building_masks,
        )
        park_masks.append(route_geom)
    parks_geom = _normalize_polygon_layer(
        park_features,
        grid=grid,
        scale_mm_per_m=scale_mm_per_m,
        half_width_mm=half_width_mm,
        clip_box=clip_box,
        subtract=park_masks,
    )

    return NormalizationResult(
        buildings=resolved,
        scale_mm_per_m=scale_mm_per_m,
        width_mm=width_mm,
        depth_mm=width_mm,
        utm_epsg=grid.epsg,
        total_input=len(raw_buildings) + len(parts_by_outline.get(None, [])),
        missing_height_count=missing_height_count,
        filtered_count=filtered_count,
        water=water_geom,
        parks=parks_geom,
        roads=roads_geom,
        shape=shape,
        route=route_geom,
        rotate_deg=rotate_deg,
        default_height_m=default_height_m,
        known_height_count=len(known_heights),
    )
