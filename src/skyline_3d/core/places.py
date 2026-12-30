"""Place name lookup with Nominatim, the geocoder of OpenStreetMap."""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, TypeVar

from skyline_3d.core.data_file import DataFile, DataFileError
from skyline_3d.core.osm import DEFAULT_CACHE_DIR, USER_AGENT, _write_cache
from skyline_3d.core.projection import validate_coordinates

logger = logging.getLogger(__name__)

DEFAULT_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
# The usage policy of the public server allows one request per second.
MIN_INTERVAL_S = 1.0
# A name can match a single building, which is no useful base.
MIN_AREA_M = 100.0
METERS_PER_DEGREE = 111_320.0
# The server drops points of a border that are closer than about a meter.
BORDER_TOLERANCE_DEG = 0.00001

_lock = threading.Lock()
_last_request_s = -math.inf


class PlaceError(RuntimeError):
    """Raised when a place cannot be looked up."""


class PlaceNotFoundError(PlaceError):
    """Raised when the server knows no place, or no border, for a name."""


@dataclass(frozen=True, slots=True)
class Place:
    """The best match for a place name."""

    name: str
    lat: float
    lon: float
    osm_id: str


@dataclass(frozen=True, slots=True)
class NamedArea:
    """The best match that has a border, with the border as a GeoJSON geometry."""

    place: Place
    outline: dict[str, Any]


_Match = TypeVar("_Match", Place, NamedArea)


def _request(url: str, timeout: float) -> bytes:
    """Send one request, at least MIN_INTERVAL_S after the previous one."""
    global _last_request_s
    with _lock:
        time.sleep(max(0.0, _last_request_s + MIN_INTERVAL_S - time.monotonic()))
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            raise PlaceError(f"Place lookup failed: HTTP {exc.code} {exc.reason}") from exc
        except (OSError, http.client.HTTPException) as exc:
            reason = getattr(exc, "reason", None) or str(exc) or "request timed out"
            raise PlaceError(f"Place lookup failed: {reason}") from exc
        finally:
            _last_request_s = time.monotonic()


def _read_cached(cache_file: Path) -> dict[str, Any] | None:
    try:
        entry = json.loads(cache_file.read_text(encoding="utf-8"))
        if not isinstance(entry, dict):
            raise TypeError("expected an object")
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Ignoring corrupt cache file %s: %s", cache_file, exc)
        return None
    return entry


def _place(name: Any, lat: Any, lon: Any, osm_id: Any) -> Place:
    place = Place(name=str(name), lat=float(lat), lon=float(lon), osm_id=str(osm_id))
    validate_coordinates(place.lat, place.lon, 1.0)
    return place


def _place_of(match: dict[str, Any]) -> Place:
    osm_id = f"{match.get('osm_type', 'unknown')}/{match.get('osm_id', '')}"
    return _place(match["display_name"], match["lat"], match["lon"], osm_id)


def _look_up(
    query: str,
    options: dict[str, Any],
    choose: Callable[[list[Any], str], _Match],
    load: Callable[[dict[str, Any]], _Match],
    *,
    prefix: str,
    data: DataFile | None,
    cache_dir: Path | None,
    use_cache: bool,
    endpoint: str,
    timeout: float,
) -> _Match:
    """Return the chosen match for a name, from the disk cache or the server."""
    query = " ".join(query.split())
    if not query:
        raise ValueError("The place name is empty.")
    parts = urllib.parse.urlsplit(endpoint)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"Invalid geocoder URL {endpoint!r}: expected http:// or https://.")
    if data is not None:

        def look_up() -> dict[str, Any]:
            match = _look_up(
                query,
                options,
                choose,
                load,
                prefix=prefix,
                data=None,
                cache_dir=cache_dir,
                use_cache=use_cache,
                endpoint=endpoint,
                timeout=timeout,
            )
            return asdict(match)

        saved_value = data.get(prefix, {"name": query}, look_up, wait=True)
        try:
            return load(saved_value)
        except (KeyError, TypeError, ValueError) as exc:
            raise DataFileError(f"Data file has a damaged {prefix!r} entry: {exc}") from exc
    parameters = urllib.parse.urlencode({"q": query, "format": "jsonv2", **options})
    separator = "&" if parts.query else "?"
    url = f"{endpoint}{separator}{parameters}"
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    cache_file = (cache_dir or DEFAULT_CACHE_DIR) / f"{prefix}-{name}.json"
    if use_cache and (entry := _read_cached(cache_file)) is not None:
        try:
            return load(entry)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            logger.warning("Ignoring corrupt cache file %s: %s", cache_file, exc)

    try:
        matches = json.loads(_request(url, timeout))
        if not isinstance(matches, list):
            raise TypeError("expected a list")
        if not matches:
            raise PlaceNotFoundError(f"No place found for {query!r}. Try a more complete name.")
        result = choose(matches, query)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        raise PlaceError(f"The place server returned an unexpected answer: {exc}") from exc

    if use_cache:
        try:
            _write_cache(cache_file, asdict(result))
        except OSError as exc:
            logger.warning("Could not write cache file %s: %s", cache_file, exc)
    return result


def find_place(
    query: str,
    *,
    data: DataFile | None = None,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    endpoint: str = DEFAULT_NOMINATIM_URL,
    timeout: float = 30.0,
) -> Place:
    """Return the best match for a place name, from the disk cache or the server.

    Call ``data.save_pending()`` after the build to keep the match in the data file.
    """
    return _look_up(
        query,
        {"limit": 1},
        lambda matches, _: _place_of(matches[0]),
        lambda entry: _place(**entry),
        prefix="place",
        data=data,
        cache_dir=cache_dir,
        use_cache=use_cache,
        endpoint=endpoint,
        timeout=timeout,
    )


def _is_area(match: dict[str, Any]) -> bool:
    """Tell whether a match has a border and is larger than a building."""
    if match.get("geojson", {}).get("type") not in ("Polygon", "MultiPolygon"):
        return False
    south, north, west, east = (float(value) for value in match["boundingbox"])
    width_m = (east - west) * math.cos(math.radians(south)) * METERS_PER_DEGREE
    return max(width_m, (north - south) * METERS_PER_DEGREE) >= MIN_AREA_M


def _first_area(matches: list[Any], query: str) -> NamedArea:
    match = next(filter(_is_area, matches), None)
    if match is None:
        raise PlaceNotFoundError(
            f"OpenStreetMap has no border for {query!r}. Try a more complete name, "
            "use a GeoJSON file with --area, or center on the place with --place."
        )
    return NamedArea(_place_of(match), match["geojson"])


def find_area(
    query: str,
    *,
    data: DataFile | None = None,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    endpoint: str = DEFAULT_NOMINATIM_URL,
    timeout: float = 30.0,
) -> NamedArea:
    """Return the best match for a name that has a border, such as a district or an island.

    Call ``data.save_pending()`` after the build to keep the match in the data file.
    """
    return _look_up(
        query,
        {"limit": 10, "polygon_geojson": 1, "polygon_threshold": BORDER_TOLERANCE_DEG},
        _first_area,
        lambda entry: NamedArea(_place(**entry["place"]), dict(entry["outline"])),
        prefix="area",
        data=data,
        cache_dir=cache_dir,
        use_cache=use_cache,
        endpoint=endpoint,
        timeout=timeout,
    )
