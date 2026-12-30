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
from dataclasses import asdict, dataclass
from pathlib import Path

from skyline_3d.core.osm import DEFAULT_CACHE_DIR, USER_AGENT, _write_cache
from skyline_3d.core.projection import validate_coordinates

logger = logging.getLogger(__name__)

DEFAULT_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
# The usage policy of the public server allows one request per second.
MIN_INTERVAL_S = 1.0

_lock = threading.Lock()
_last_request_s = -math.inf


class PlaceError(RuntimeError):
    """Raised when a place cannot be looked up."""


@dataclass(frozen=True, slots=True)
class Place:
    """The best match for a place name."""

    name: str
    lat: float
    lon: float
    osm_id: str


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


def _read_cached(cache_file: Path) -> Place | None:
    try:
        place = Place(**json.loads(cache_file.read_text(encoding="utf-8")))
        validate_coordinates(place.lat, place.lon, 1.0)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Ignoring corrupt cache file %s: %s", cache_file, exc)
        return None
    return place


def find_place(
    query: str,
    *,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    endpoint: str = DEFAULT_NOMINATIM_URL,
    timeout: float = 30.0,
) -> Place:
    """Return the best match for a place name, from the disk cache or the server."""
    query = " ".join(query.split())
    if not query:
        raise ValueError("The place name is empty.")
    parts = urllib.parse.urlsplit(endpoint)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"Invalid geocoder URL {endpoint!r}: expected http:// or https://.")
    parameters = urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 1})
    separator = "&" if parts.query else "?"
    url = f"{endpoint}{separator}{parameters}"
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    cache_file = (cache_dir or DEFAULT_CACHE_DIR) / f"place-{name}.json"
    if use_cache and (cached := _read_cached(cache_file)) is not None:
        return cached

    try:
        matches = json.loads(_request(url, timeout))
        if not isinstance(matches, list):
            raise TypeError("expected a list")
        if not matches:
            raise PlaceError(f"No place found for {query!r}. Try a more complete name.")
        match = matches[0]
        place = Place(
            name=str(match["display_name"]),
            lat=float(match["lat"]),
            lon=float(match["lon"]),
            osm_id=f"{match.get('osm_type', 'unknown')}/{match.get('osm_id', '')}",
        )
        validate_coordinates(place.lat, place.lon, 1.0)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise PlaceError(f"The place server returned an unexpected answer: {exc}") from exc

    if use_cache:
        try:
            _write_cache(cache_file, asdict(place))
        except OSError as exc:
            logger.warning("Could not write cache file %s: %s", cache_file, exc)
    return place
