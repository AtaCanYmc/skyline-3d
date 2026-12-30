"""Roof shapes from OSM tags, described as a convex envelope over the footprint."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon

ROOF_SHAPES = ("gabled", "hipped", "pyramidal", "dome", "skillion")
# Below one print layer a slope is invisible, and walls must keep some height.
MIN_ROOF_MM = 0.2
# The envelope reaches past the walls, so that it never shares a face with them.
ENVELOPE_MARGIN_MM = 0.05
_DOME_STEPS = 6
_STAGGER_MM = 0.002
_STAGGER_COUNT = 25
_COMPASS: tuple[str, ...] = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE")
_COMPASS += ("S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")


@dataclass(frozen=True, slots=True)
class Roof:
    """Envelope corners as (x, y, height above the top of the walls), in print millimeters."""

    shape: str
    height_mm: float
    points: tuple[tuple[float, float, float], ...]


def stagger_roof(roof: Roof, index: int) -> Roof:
    """Lower a roof by a few microns, so that crossing ridges never meet at the same height.

    Ridges that touch in a single point leave a non-manifold edge there.
    """
    if roof.height_mm <= 0.0:
        return roof
    factor = 1.0 - (index % _STAGGER_COUNT) * _STAGGER_MM / roof.height_mm
    return replace(roof, points=tuple((x, y, rise * factor) for x, y, rise in roof.points))


def roof_shape(tags: dict[str, str]) -> str | None:
    """Return a supported roof shape, or None for flat and unknown roofs."""
    shape = tags.get("roof:shape", "").strip().lower()
    return shape if shape in ROOF_SHAPES else None


def parse_direction(value: str | None) -> float | None:
    """Parse degrees clockwise from north or a compass point."""
    if not value:
        return None
    text = value.strip().upper()
    if text in _COMPASS:
        return _COMPASS.index(text) * 22.5
    try:
        degrees = float(text.rstrip("°"))
    except ValueError:
        return None
    return degrees % 360.0 if math.isfinite(degrees) else None


def _positive(value: str | None) -> float | None:
    try:
        number = float((value or "").strip().rstrip("°").replace(",", "."))
    except ValueError:
        return None
    return number if math.isfinite(number) and number > 0.0 else None


def resolve_roof_height_m(
    tags: dict[str, str],
    shape: str,
    *,
    span_m: float,
    walls_m: float,
    level_height_m: float,
    parse_length: Callable[[str], float | None],
) -> float:
    """Resolve roof height using roof:height > roof:levels > roof:angle > an estimate."""
    tagged = parse_length(tags.get("roof:height", ""))
    if tagged is not None:
        return tagged
    levels = _positive(tags.get("roof:levels"))
    if levels is not None:
        return levels * level_height_m
    run = span_m if shape == "skillion" else span_m / 2.0
    angle = _positive(tags.get("roof:angle"))
    if angle is not None and angle < 80.0:
        return run * math.tan(math.radians(angle))
    rise = {"dome": 1.0, "skillion": 0.15}.get(shape, 0.6)
    return min(run * rise, walls_m / 2.0)


def _axes(
    footprint: Polygon | MultiPolygon,
) -> tuple[tuple[float, float], tuple[float, float], float, float]:
    """Return the long unit axis, the short unit axis and both lengths."""
    rect = footprint.minimum_rotated_rectangle
    if not isinstance(rect, Polygon) or rect.is_empty:
        raise ValueError("Cannot compute roof axes for a degenerate footprint.")
    corners = list(rect.exterior.coords)
    sides = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(corners[:2], corners[1:3], strict=True)]
    (long, long_mm), (short, short_mm) = sorted(
        ((side, math.hypot(*side)) for side in sides), key=lambda item: -item[1]
    )
    if short_mm <= 0.0 or long_mm <= 0.0:
        raise ValueError("Cannot compute roof axes for a zero-width footprint.")
    return (
        (long[0] / long_mm, long[1] / long_mm),
        (short[0] / short_mm, short[1] / short_mm),
        long_mm,
        short_mm,
    )


def roof_span(footprint: Polygon | MultiPolygon) -> float:
    """Return the shorter side of the smallest rectangle around a footprint."""
    return _axes(footprint)[3]


def build_roof(
    tags: dict[str, str],
    shape: str,
    footprint: Polygon | MultiPolygon,
    height_mm: float,
    *,
    north_deg: float = 0.0,
) -> Roof:
    """Describe the roof envelope of a footprint.

    north_deg is the direction of north on the plate, in degrees clockwise from up.
    """
    direction = parse_direction(tags.get("roof:direction"))

    if shape in ("pyramidal", "dome"):
        hull = footprint.convex_hull.buffer(ENVELOPE_MARGIN_MM, join_style="mitre")
        center = hull.centroid
        steps = _DOME_STEPS if shape == "dome" else 1
        points = [(center.x, center.y, height_mm)]
        for step in range(steps):
            angle = math.pi / 2.0 * step / steps
            ring = affinity.scale(hull, math.cos(angle), math.cos(angle), origin=center)
            rise = height_mm * math.sin(angle)
            points.extend((x, y, rise) for x, y in ring.exterior.coords[:-1])
        return Roof(shape, height_mm, tuple(points))

    ridge, across, _, _ = _axes(footprint)
    if direction is not None:
        # The tag gives the way the slope faces, which is across the ridge.
        direction += north_deg
        facing = (math.sin(math.radians(direction)), math.cos(math.radians(direction)))
        if shape == "skillion":
            across, ridge = facing, (-facing[1], facing[0])
        elif abs(facing[0] * ridge[0] + facing[1] * ridge[1]) > abs(
            facing[0] * across[0] + facing[1] * across[1]
        ):
            ridge, across = across, ridge
    elif tags.get("roof:orientation", "").strip().lower() == "across":
        ridge, across = across, ridge

    outline = footprint.convex_hull.exterior.coords
    along = [x * ridge[0] + y * ridge[1] for x, y in outline]
    aside = [x * across[0] + y * across[1] for x, y in outline]
    a0, a1 = min(along) - ENVELOPE_MARGIN_MM, max(along) + ENVELOPE_MARGIN_MM
    b0, b1 = min(aside) - ENVELOPE_MARGIN_MM, max(aside) + ENVELOPE_MARGIN_MM

    def at(a: float, b: float, rise: float) -> tuple[float, float, float]:
        return (a * ridge[0] + b * across[0], a * ridge[1] + b * across[1], rise)

    if shape == "skillion":
        # The slope falls towards the facing side.
        points = [at(a, b0, height_mm) for a in (a0, a1)] + [at(a, b1, 0.0) for a in (a0, a1)]
    else:
        inset = min((b1 - b0) / 2.0, (a1 - a0) / 2.0) if shape == "hipped" else 0.0
        middle = (b0 + b1) / 2.0
        points = [at(a, b, 0.0) for a in (a0, a1) for b in (b0, b1)]
        points += [at(a0 + inset, middle, height_mm), at(a1 - inset, middle, height_mm)]
    return Roof(shape, height_mm, tuple(points))
