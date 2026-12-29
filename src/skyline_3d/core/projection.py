"""UTM projection and the geographic area that the base plate covers."""

from __future__ import annotations

import math

from pyproj import Transformer


def validate_coordinates(lat: float, lon: float, radius_m: float) -> None:
    """Validate geographic coordinates and search radius."""
    if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        raise ValueError(f"Invalid latitude {lat!r}: expected finite value in [-90, 90].")
    if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Invalid longitude {lon!r}: expected finite value in [-180, 180].")
    if not math.isfinite(radius_m) or radius_m <= 0:
        raise ValueError(f"Invalid radius {radius_m!r}: expected finite value > 0 meters.")


def utm_epsg_for_wgs84(lat: float, lon: float) -> int:
    """Return the EPSG code for the local WGS84 UTM zone."""
    validate_coordinates(lat, lon, 1.0)
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return (32600 if lat >= 0.0 else 32700) + zone


def plate_bounds(lat: float, lon: float, radius_m: float) -> tuple[float, float, float, float]:
    """Return (south, west, north, east) in degrees around the whole square plate.

    The plate is square on the UTM grid, which is slightly rotated against the meridians, so
    its bounds come from points along its outline. West is larger than east when the plate
    crosses the antimeridian.
    """
    epsg = utm_epsg_for_wgs84(lat, lon)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    x, y = to_utm.transform(lon, lat)
    steps = [radius_m * (i / 4.0 - 1.0) for i in range(9)]
    outline = [(x + s, y + side) for s in steps for side in (-radius_m, radius_m)]
    outline += [(x + side, y + s) for s in steps for side in (-radius_m, radius_m)]
    lons, lats = to_utm.transform(*zip(*outline, strict=True), direction="INVERSE")
    # Offsets from the center stay small even when the longitudes jump from 180 to -180.
    offsets = [(value - lon + 180.0) % 360.0 - 180.0 for value in lons]

    west = math.floor((lon + min(offsets)) * 1e6) / 1e6
    east = math.ceil((lon + max(offsets)) * 1e6) / 1e6
    return (
        max(math.floor(min(lats) * 1e6) / 1e6, -90.0),
        west + 360.0 if west < -180.0 else west,
        min(math.ceil(max(lats) * 1e6) / 1e6, 90.0),
        east - 360.0 if east > 180.0 else east,
    )
