"""UTM projection and the geographic area that the base plate covers."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import ArrayLike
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


class CityGrid:
    """Meters from the center of the plate, on the UTM grid turned clockwise by rotate_deg."""

    def __init__(self, lat: float, lon: float, rotate_deg: float = 0.0) -> None:
        if not math.isfinite(rotate_deg):
            raise ValueError(f"Invalid rotation {rotate_deg!r}: expected a finite value.")
        self.epsg = utm_epsg_for_wgs84(lat, lon)
        self._to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{self.epsg}", always_xy=True)
        self._x, self._y = self._to_utm.transform(lon, lat)
        angle = math.radians(rotate_deg)
        self._turned = rotate_deg % 360.0 != 0.0
        self._cos, self._sin = math.cos(angle), math.sin(angle)

    @property
    def north_deg(self) -> float:
        """Direction of true north at the center, in degrees clockwise from up."""
        lons, lats = self.to_wgs84([0.0], [0.0])
        x, y = self.from_wgs84(lons, lats + 1e-3)
        return math.degrees(math.atan2(float(x[0]), float(y[0])))

    def from_wgs84(self, lons: ArrayLike, lats: ArrayLike) -> tuple[np.ndarray, np.ndarray]:
        """Return x to the right and y to the top of the plate."""
        x, y = self._to_utm.transform(np.asarray(lons, float), np.asarray(lats, float))
        x, y = x - self._x, y - self._y
        if self._turned:
            x, y = x * self._cos + y * self._sin, y * self._cos - x * self._sin
        return x, y

    def to_wgs84(self, x: ArrayLike, y: ArrayLike) -> tuple[np.ndarray, np.ndarray]:
        """Return longitudes and latitudes."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        if self._turned:
            x, y = x * self._cos - y * self._sin, y * self._cos + x * self._sin
        return self._to_utm.transform(x + self._x, y + self._y, direction="INVERSE")


def plate_bounds(
    lat: float, lon: float, radius_m: float, rotate_deg: float = 0.0
) -> tuple[float, float, float, float]:
    """Return (south, west, north, east) in degrees around the whole square plate.

    The plate is square on the UTM grid, which is slightly rotated against the meridians, so
    its bounds come from points along its outline. West is larger than east when the plate
    crosses the antimeridian.
    """
    steps = [radius_m * (i / 4.0 - 1.0) for i in range(9)]
    outline = [(s, side) for s in steps for side in (-radius_m, radius_m)]
    outline += [(side, s) for s in steps for side in (-radius_m, radius_m)]
    lons, lats = CityGrid(lat, lon, rotate_deg).to_wgs84(*zip(*outline, strict=True))
    # Offsets from the center stay small even when the longitudes jump from 180 to -180.
    offsets = [(value - lon + 180.0) % 360.0 - 180.0 for value in lons.tolist()]

    west = math.floor((lon + min(offsets)) * 1e6) / 1e6
    east = math.ceil((lon + max(offsets)) * 1e6) / 1e6
    return (
        max(math.floor(min(lats.tolist()) * 1e6) / 1e6, -90.0),
        west + 360.0 if west < -180.0 else west,
        min(math.ceil(max(lats.tolist()) * 1e6) / 1e6, 90.0),
        east - 360.0 if east > 180.0 else east,
    )
