"""Coordinate projection, height normalization, and 2D polygon cleanup."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass

from pyproj import Transformer
from shapely import STRtree, difference, intersection, union_all
from shapely.geometry import LineString, MultiPolygon, Polygon

from skyline_3d.core.coastline import sea_from_coastlines
from skyline_3d.core.geometry import GRID_MM, clean_geometry, extract_polygonal
from skyline_3d.core.osm import RawBuilding, RawFeature, validate_coordinates
from skyline_3d.core.plate import city_area

DEFAULT_HEIGHT_M = 9.0
DEFAULT_LEVEL_HEIGHT_M = 3.2
FEET_TO_METERS = 0.3048
# Estimated heights stay within this share of the default height.
HEIGHT_VARIATION = 0.2
# Only tagged buildings at least this tall count as towers.
TOWER_MIN_HEIGHT_M = 15.0
ROAD_WIDTHS_M: dict[str, float] = {
    "motorway": 14.0,
    "trunk": 13.0,
    "primary": 11.0,
    "secondary": 9.0,
    "tertiary": 7.0,
    "residential": 5.5,
    "unclassified": 5.0,
}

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
    shape: str = "square"


def utm_epsg_for_wgs84(lat: float, lon: float) -> int:
    """Return the EPSG code for the local WGS84 UTM zone."""
    validate_coordinates(lat, lon, 1.0)
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return (32600 if lat >= 0.0 else 32700) + zone


def parse_height_meters(
    tags: dict[str, str],
    *,
    default_height_m: float = DEFAULT_HEIGHT_M,
    level_height_m: float = DEFAULT_LEVEL_HEIGHT_M,
) -> tuple[float, str]:
    """Resolve building height in meters using height > building:levels * 3.2 > default."""
    raw_height = tags.get("height")
    if raw_height:
        match = _HEIGHT_RE.match(raw_height)
        if match:
            val = float(match.group("value").replace(",", "."))
            unit = (match.group("unit") or "m").lower()
            if unit in ("ft", "feet", "'"):
                val *= FEET_TO_METERS
            if math.isfinite(val) and val > 0.0:
                return val, "height"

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
    transformer: Transformer,
    center_x: float,
    center_y: float,
    scale_mm_per_m: float,
    half_width_mm: float,
) -> list[tuple[float, float]]:
    lons = [pt[0] for pt in ring]
    lats = [pt[1] for pt in ring]
    xs, ys = transformer.transform(lons, lats)
    return [
        (
            (x - center_x) * scale_mm_per_m + half_width_mm,
            (y - center_y) * scale_mm_per_m + half_width_mm,
        )
        for x, y in zip(xs, ys, strict=True)
    ]


def _build_footprint(
    raw: RawBuilding | RawFeature,
    transformer: Transformer,
    center_x: float,
    center_y: float,
    scale_mm_per_m: float,
    half_width_mm: float,
) -> Polygon | MultiPolygon | None:
    outer_polys: list[Polygon | MultiPolygon] = []
    for ring in raw.outer_rings:
        projected = _project_ring(
            ring, transformer, center_x, center_y, scale_mm_per_m, half_width_mm
        )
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
            projected = _project_ring(
                ring, transformer, center_x, center_y, scale_mm_per_m, half_width_mm
            )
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
    transformer: Transformer,
    center_x: float,
    center_y: float,
    scale_mm_per_m: float,
    half_width_mm: float,
    clip_box: Polygon,
    subtract: list[Polygon | MultiPolygon],
    extra: Polygon | MultiPolygon | None = None,
) -> Polygon | MultiPolygon | None:
    polys: list[Polygon | MultiPolygon] = [] if extra is None else [extra]
    for feat in features or []:
        geom = _build_footprint(
            feat, transformer, center_x, center_y, scale_mm_per_m, half_width_mm
        )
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


def _normalize_road_layer(
    features: list[RawFeature] | None,
    *,
    transformer: Transformer,
    center_x: float,
    center_y: float,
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
        road_width_m = ROAD_WIDTHS_M.get(feat.tags.get("highway", ""), 5.5)
        half_road_mm = max(min_half_mm, (road_width_m * scale_mm_per_m) / 2.0)
        for line_coords in feat.outer_rings:
            projected = _project_ring(
                line_coords, transformer, center_x, center_y, scale_mm_per_m, half_width_mm
            )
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
    for mask in subtract:
        merged = extract_polygonal(difference(merged, mask, grid_size=GRID_MM))
        if merged is None or merged.is_empty:
            return None
    return clean_geometry(merged)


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
    shape: str = "square",
    vary_default_height: bool = False,
    min_tower_mm: float = 0.0,
) -> NormalizationResult:
    """Project, clip, scale, filter, and resolve overlapping OSM building footprints."""
    validate_coordinates(lat, lon, radius_m)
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
    clip_box = city_area(shape, width_mm)
    if not raw_buildings:
        raise NormalizationError(
            "No OSM buildings found in the requested area. "
            "Try increasing --radius or checking coordinates."
        )

    epsg = utm_epsg_for_wgs84(lat, lon)
    transformer = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    center_x, center_y = transformer.transform(lon, lat)

    scale_mm_per_m = width_mm / (2.0 * radius_m)
    half_width_mm = width_mm / 2.0

    candidates: list[NormalizedBuilding] = []
    filtered_count = 0

    for raw in raw_buildings:
        geom = _build_footprint(raw, transformer, center_x, center_y, scale_mm_per_m, half_width_mm)
        if geom is None:
            filtered_count += 1
            continue

        height_m, source = parse_height_meters(
            raw.tags,
            default_height_m=default_height_m,
            level_height_m=level_height_m,
        )
        if source == "default" and vary_default_height:
            area_m2 = geom.area / scale_mm_per_m**2
            height_m = vary_height(height_m, osm_id=raw.osm_id, area_m2=area_m2)
        elif source != "default" and height_m >= TOWER_MIN_HEIGHT_M and min_tower_mm > 0.0:
            geom = _widen_tower(geom, min_tower_mm) or geom

        clipped = extract_polygonal(intersection(geom, clip_box, grid_size=GRID_MM))
        if clipped is None or clipped.is_empty:
            filtered_count += 1
            continue

        filtered = _apply_min_wall_filter(clipped, min_wall_mm)
        if filtered is None:
            filtered_count += 1
            continue

        height_mm = max(0.2, height_m * scale_mm_per_m * z_scale)
        candidates.append(
            NormalizedBuilding(
                osm_id=raw.osm_id,
                geometry=filtered,
                height_mm=height_mm,
                height_m=height_m,
                height_source=source,
            )
        )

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
        taller = [placed[int(i)] for i in sorted(neighbours.query(geom)) if int(i) in placed]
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

        resolved.append(
            NormalizedBuilding(
                osm_id=bldg.osm_id,
                geometry=geom,
                height_mm=bldg.height_mm,
                height_m=bldg.height_m,
                height_source=bldg.height_source,
            )
        )
        placed[idx] = geom

    if not resolved:
        raise NormalizationError("No valid building geometry remained after overlap resolution.")

    missing_height_count = sum(1 for b in resolved if b.height_source == "default")

    building_union = extract_polygonal(union_all(list(placed.values()), grid_size=GRID_MM))
    building_masks = [building_union] if building_union is not None else []
    roads_geom = _normalize_road_layer(
        road_features,
        transformer=transformer,
        center_x=center_x,
        center_y=center_y,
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
        _project_ring(line, transformer, center_x, center_y, scale_mm_per_m, half_width_mm)
        for feat in coastline_features or []
        for line in feat.outer_rings
    ]
    water_geom = _normalize_polygon_layer(
        water_features,
        transformer=transformer,
        center_x=center_x,
        center_y=center_y,
        scale_mm_per_m=scale_mm_per_m,
        half_width_mm=half_width_mm,
        clip_box=clip_box,
        subtract=water_masks,
        extra=sea_from_coastlines(coastlines, clip_box),
    )
    park_masks = list(water_masks)
    if water_geom is not None:
        park_masks.append(water_geom)
    parks_geom = _normalize_polygon_layer(
        park_features,
        transformer=transformer,
        center_x=center_x,
        center_y=center_y,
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
        utm_epsg=epsg,
        total_input=len(raw_buildings),
        missing_height_count=missing_height_count,
        filtered_count=filtered_count,
        water=water_geom,
        parks=parks_geom,
        roads=roads_geom,
        shape=shape,
    )
