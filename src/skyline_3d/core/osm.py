"""Overpass API client, disk cache, and OSM building polygon parser."""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skyline_3d import __version__
from skyline_3d.core.projection import plate_bounds, validate_coordinates

logger = logging.getLogger(__name__)

DEFAULT_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
FALLBACK_OVERPASS_URL = "https://overpass.private.coffee/api/interpreter"
# Pauses before the second attempt at the main server and before the fallback server.
RETRY_DELAYS_S = (10.0, 1.0)
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "skyline-3d"
_ROAD_HIGHWAY_VALUES = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
    "living_street",
    "pedestrian",
)
_RAILWAY_VALUES = ("rail", "light_rail", "subway", "tram", "narrow_gauge", "funicular")
USER_AGENT = f"skyline-3d/{__version__} (+https://github.com/AtaCanYmc/skyline-3d)"


class OverpassError(RuntimeError):
    """Raised when Overpass API fetching or payload parsing fails."""


class OverpassUnavailableError(OverpassError):
    """Raised when a server is busy or unreachable, so another attempt can succeed."""


@dataclass(frozen=True, slots=True)
class RawBuilding:
    """Raw OSM building footprint in WGS84 (lon, lat) coordinates."""

    osm_id: str
    outer_rings: list[list[tuple[float, float]]]
    inner_rings: list[list[tuple[float, float]]]
    tags: dict[str, str]


@dataclass(frozen=True, slots=True)
class RawFeature:
    """Raw OSM context feature (water, park, or road) in WGS84 (lon, lat) coordinates."""

    osm_id: str
    layer: str
    outer_rings: list[list[tuple[float, float]]]
    inner_rings: list[list[tuple[float, float]]]
    tags: dict[str, str]
    # Streets are lines, but a square is mapped as an area.
    is_area: bool = False


@dataclass(frozen=True, slots=True)
class RawMapData:
    """Parsed OSM buildings and optional map context layers."""

    buildings: list[RawBuilding]
    water: list[RawFeature]
    parks: list[RawFeature]
    roads: list[RawFeature]
    coastlines: list[RawFeature] = field(default_factory=list)
    parts: list[RawBuilding] = field(default_factory=list)
    decks: list[RawFeature] = field(default_factory=list)
    timestamp: str | None = None


def build_overpass_query(
    lat: float,
    lon: float,
    radius_m: float,
    timeout_s: int = 45,
    *,
    include_layers: bool = False,
    rotate_deg: float = 0.0,
) -> str:
    """Build an Overpass QL query for buildings and optional context layers."""
    validate_coordinates(lat, lon, radius_m)
    # The plate is square, so a search circle would leave its corners empty.
    south, west, north, east = plate_bounds(lat, lon, radius_m, rotate_deg)
    lines = [
        f"[out:json][timeout:{timeout_s}][bbox:{south:.6f},{west:.6f},{north:.6f},{east:.6f}];",
        "(",
        '  way["building"];',
        '  relation["building"];',
        '  way["building:part"];',
        '  relation["building:part"];',
    ]
    if include_layers:
        lines.extend(
            [
                '  way["natural"="coastline"];',
                '  way["natural"="water"];',
                '  relation["natural"="water"];',
                '  way["waterway"="riverbank"];',
                '  relation["waterway"="riverbank"];',
                '  way["man_made"~"^(pier|bridge)$"];',
                '  relation["man_made"~"^(pier|bridge)$"];',
                '  way["leisure"="park"];',
                '  relation["leisure"="park"];',
                '  way["landuse"~"^(grass|forest|recreation_ground|meadow)$"];',
                '  relation["landuse"~"^(grass|forest|recreation_ground|meadow)$"];',
                f'  way["highway"~"^({"|".join(_ROAD_HIGHWAY_VALUES)})$"];',
                '  relation["highway"="pedestrian"];',
                f'  way["railway"~"^({"|".join(_RAILWAY_VALUES)})$"];',
            ]
        )
    lines.extend([");", "out body;", ">;", "out skel qt;", ""])
    return "\n".join(lines)


def cache_key(query: str) -> str:
    """Return a deterministic cache key for an Overpass query."""
    return hashlib.sha256(query.encode("utf-8")).hexdigest()[:24]


def _read_cache(cache_file: Path) -> dict[str, Any] | None:
    if not cache_file.exists():
        return None
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Ignoring corrupt cache file %s: %s", cache_file, exc)
        return None
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        return None
    if data.get("remark"):
        logger.warning("Ignoring partial Overpass response in cache file %s", cache_file)
        return None
    return data


def _write_cache(cache_file: Path, payload: dict[str, Any]) -> None:
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=cache_file.parent,
            prefix=f"{cache_file.stem}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            json.dump(payload, tmp, separators=(",", ":"))
        tmp_path.replace(cache_file)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _post_overpass(query: str, endpoint: str, timeout: float) -> dict[str, Any]:
    encoded = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=encoded,
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            logger.warning("Overpass API rate limit hit (HTTP 429) at %s", endpoint)
            raise OverpassUnavailableError(
                "Overpass API rate limit exceeded (HTTP 429). Retry later or use cached data."
            ) from exc
        if exc.code == 504:
            logger.warning("Overpass API gateway timeout (HTTP 504) at %s", endpoint)
            raise OverpassUnavailableError(
                "Overpass API timed out (HTTP 504). Try reducing --radius."
            ) from exc
        error = OverpassUnavailableError if exc.code >= 500 else OverpassError
        raise error(f"Overpass API HTTP error {exc.code}: {exc.reason}") from exc
    except (OSError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", None) or str(exc) or "request timed out"
        raise OverpassUnavailableError(f"Overpass API network error: {reason}") from exc

    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise OverpassUnavailableError(f"Overpass API returned invalid JSON: {exc}") from exc

    if not isinstance(payload, dict) or "elements" not in payload:
        raise OverpassError("Overpass API response missing 'elements' array.")

    remark = payload.get("remark")
    if remark:
        logger.warning("Overpass API remark (possible partial response): %s", remark)

    return payload


def _download(query: str, endpoint: str, timeout: float) -> dict[str, Any]:
    """Try the server twice, then the fallback server. A custom endpoint has no fallback."""
    endpoints = [endpoint, endpoint]
    if endpoint == DEFAULT_OVERPASS_URL:
        endpoints.append(FALLBACK_OVERPASS_URL)
    partial: dict[str, Any] | None = None
    error: OverpassUnavailableError | None = None
    for attempt, url in enumerate(endpoints):
        if attempt:
            delay = RETRY_DELAYS_S[attempt - 1]
            logger.warning("Overpass request failed, trying %s in %g s", url, delay)
            time.sleep(delay)
        try:
            payload = _post_overpass(query, endpoint=url, timeout=timeout)
        except OverpassUnavailableError as exc:
            error = exc
            continue
        # A remark marks a truncated result. Keep it only if no server does better.
        if not payload.get("remark"):
            return payload
        if partial is None or len(payload["elements"]) > len(partial["elements"]):
            partial = payload
    if partial is not None:
        return partial
    assert error is not None
    raise error


def fetch_overpass_payload(
    lat: float,
    lon: float,
    radius_m: float,
    *,
    rotate_deg: float = 0.0,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    endpoint: str = DEFAULT_OVERPASS_URL,
    timeout: float = 60.0,
    fixture_path: Path | None = None,
    include_layers: bool = False,
) -> dict[str, Any]:
    """Fetch Overpass JSON payload from fixture, disk cache, or remote API."""
    validate_coordinates(lat, lon, radius_m)

    if fixture_path is not None:
        try:
            payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise OverpassError(f"Failed to read OSM fixture {fixture_path}: {exc}") from exc
        if not isinstance(payload, dict) or "elements" not in payload:
            raise OverpassError(f"Fixture {fixture_path} missing 'elements' array.")
        return payload

    query = build_overpass_query(
        lat, lon, radius_m, include_layers=include_layers, rotate_deg=rotate_deg
    )
    resolved_cache_dir = cache_dir if cache_dir is not None else DEFAULT_CACHE_DIR
    cache_file = resolved_cache_dir / f"{cache_key(query)}.json"

    if use_cache:
        cached = _read_cache(cache_file)
        if cached is not None:
            logger.debug("Cache hit: %s", cache_file)
            return cached

    payload = _download(query, endpoint=endpoint, timeout=timeout)

    # A remark marks a truncated result, so caching it would make the gap permanent.
    if use_cache and not payload.get("remark"):
        try:
            _write_cache(cache_file, payload)
        except OSError as exc:
            logger.warning("Could not write cache file %s: %s", cache_file, exc)

    return payload


def _way_coords(
    way: dict[str, Any],
    nodes_by_id: dict[int, tuple[float, float]],
) -> list[tuple[float, float]]:
    """Extract (lon, lat) coordinates from a way via inline geometry or node IDs."""
    geometry = way.get("geometry")
    if isinstance(geometry, list) and geometry:
        return [
            (float(pt["lon"]), float(pt["lat"])) for pt in geometry if "lon" in pt and "lat" in pt
        ]

    coords: list[tuple[float, float]] = []
    for node_id in way.get("nodes", []):
        pt = nodes_by_id.get(int(node_id))
        if pt is not None:
            coords.append(pt)
    return coords


def _stitch_rings(segments: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """Stitch open or closed way coordinate segments into closed linear rings."""
    rings: list[list[tuple[float, float]]] = []
    remaining: list[list[tuple[float, float]]] = []

    for seg in segments:
        if len(seg) < 2:
            continue
        if seg[0] == seg[-1] and len(seg) >= 4:
            rings.append(seg)
        else:
            remaining.append(list(seg))

    while remaining:
        current = remaining.pop(0)
        progressed = True
        while progressed and current[0] != current[-1]:
            progressed = False
            start = current[0]
            end = current[-1]
            for idx, candidate in enumerate(remaining):
                if candidate[0] == end:
                    current.extend(candidate[1:])
                    remaining.pop(idx)
                    progressed = True
                    break
                if candidate[-1] == end:
                    current.extend(reversed(candidate[:-1]))
                    remaining.pop(idx)
                    progressed = True
                    break
                if candidate[-1] == start:
                    current = candidate[:-1] + current
                    remaining.pop(idx)
                    progressed = True
                    break
                if candidate[0] == start:
                    current = list(reversed(candidate[1:])) + current
                    remaining.pop(idx)
                    progressed = True
                    break
        if current[0] != current[-1] and len(current) >= 3:
            current.append(current[0])
        if len(current) >= 4:
            rings.append(current)

    return rings


_NON_BUILDING_VALUES = {"", "no", "false", "0"}


def _is_building_tags(tags: dict[str, Any]) -> bool:
    if "building" not in tags:
        return False
    return str(tags["building"]).strip().lower() not in _NON_BUILDING_VALUES


_PARK_LANDUSE_VALUES = {"grass", "forest", "recreation_ground", "meadow"}


def _is_multipolygon(tags: dict[str, Any]) -> bool:
    return bool(tags.get("type") == "multipolygon")


def _is_underground(tags: dict[str, Any]) -> bool:
    # A passage through a building starts and ends on the surface.
    if tags.get("tunnel", "no") not in ("no", "building_passage"):
        return True
    return tags.get("location") == "underground"


def _is_part_tags(tags: dict[str, Any]) -> bool:
    return str(tags.get("building:part", "")).strip().lower() not in _NON_BUILDING_VALUES


def _classify_context_layer(tags: dict[str, Any]) -> str | None:
    if tags.get("man_made") in ("pier", "bridge"):
        return "decks"
    if tags.get("natural") == "water" or tags.get("waterway") == "riverbank":
        return "water"
    if tags.get("leisure") == "park" or tags.get("landuse") in _PARK_LANDUSE_VALUES:
        return "parks"
    if tags.get("highway") in _ROAD_HIGHWAY_VALUES or tags.get("railway") in _RAILWAY_VALUES:
        return None if _is_underground(tags) else "roads"
    return None


def _feature_kind(tags: dict[str, Any]) -> str | None:
    if _is_building_tags(tags):
        return "buildings"
    return "parts" if _is_part_tags(tags) else _classify_context_layer(tags)


# Relations of type building also list parts, entrances and labels, which are not outlines.
_OUTLINE_ROLES = ("outer", "", "outline")


def _extract_relation_rings(
    elem: dict[str, Any],
    ways_by_id: dict[int, dict[str, Any]],
    nodes_by_id: dict[int, tuple[float, float]],
) -> tuple[list[list[tuple[float, float]]], list[list[tuple[float, float]]]]:
    outer_segments: list[list[tuple[float, float]]] = []
    inner_segments: list[list[tuple[float, float]]] = []
    for member in elem.get("members", []):
        if member.get("type") != "way":
            continue
        role = member.get("role", "outer")
        if role != "inner" and role not in _OUTLINE_ROLES:
            continue
        if "geometry" in member and isinstance(member["geometry"], list):
            coords = [
                (float(pt["lon"]), float(pt["lat"]))
                for pt in member["geometry"]
                if "lon" in pt and "lat" in pt
            ]
        else:
            if "ref" not in member:
                continue
            ref_way = ways_by_id.get(int(member["ref"]))
            if ref_way is None:
                continue
            coords = _way_coords(ref_way, nodes_by_id)
        if not coords:
            continue
        if role == "inner":
            inner_segments.append(coords)
        else:
            outer_segments.append(coords)
    return _stitch_rings(outer_segments), _stitch_rings(inner_segments)


def parse_overpass_map_data(payload: dict[str, Any]) -> RawMapData:
    """Parse Overpass JSON elements into buildings plus water, park, and road layers."""
    elements = payload.get("elements", [])
    if not isinstance(elements, list):
        raise OverpassError("Overpass payload 'elements' must be a list.")

    nodes_by_id: dict[int, tuple[float, float]] = {}
    ways_by_id: dict[int, dict[str, Any]] = {}
    # Outer ways repeat their relation's own feature. Inner ways, and ways of another kind
    # (a building inside a park relation), are features in their own right.
    relation_outline_ids: dict[str, set[int]] = {
        kind: set() for kind in ("buildings", "parts", "water", "parks", "roads", "decks")
    }

    for elem in elements:
        if not isinstance(elem, dict):
            continue
        elem_type = elem.get("type")
        if elem_type == "node" and "lat" in elem and "lon" in elem and "id" in elem:
            nodes_by_id[int(elem["id"])] = (float(elem["lon"]), float(elem["lat"]))
        elif elem_type == "way" and "id" in elem:
            ways_by_id[int(elem["id"])] = elem
        elif elem_type == "relation":
            relation_tags = elem.get("tags") or {}
            outline_ids = relation_outline_ids.get(_feature_kind(relation_tags) or "")
            if outline_ids is relation_outline_ids["roads"] and not _is_multipolygon(relation_tags):
                continue
            if outline_ids is not None:
                for member in elem.get("members", []):
                    if (
                        member.get("type") == "way"
                        and "ref" in member
                        and member.get("role", "outer") in _OUTLINE_ROLES
                    ):
                        outline_ids.add(int(member["ref"]))

    buildings: list[RawBuilding] = []
    water: list[RawFeature] = []
    parks: list[RawFeature] = []
    roads: list[RawFeature] = []
    coastlines: list[RawFeature] = []
    parts: list[RawBuilding] = []
    decks: list[RawFeature] = []
    layer_buckets = {"water": water, "parks": parks, "roads": roads, "decks": decks}

    for elem in elements:
        if not isinstance(elem, dict) or "id" not in elem:
            continue
        elem_type = elem.get("type")
        tags = elem.get("tags") or {}
        str_tags = {str(k): str(v) for k, v in tags.items()}

        # A coastline can carry other tags as well, for example on a park that is an island.
        if elem_type == "way" and tags.get("natural") == "coastline":
            coords = _way_coords(elem, nodes_by_id)
            if len(coords) >= 2:
                coastlines.append(
                    RawFeature(
                        osm_id=f"way/{elem['id']}",
                        layer="coastline",
                        outer_rings=[coords],
                        inner_rings=[],
                        tags=str_tags,
                    )
                )

        kind = _feature_kind(tags)
        if kind in ("buildings", "parts"):
            bucket = buildings if kind == "buildings" else parts
            if elem_type == "way":
                way_id = int(elem["id"])
                if way_id in relation_outline_ids[kind]:
                    continue
                coords = _way_coords(elem, nodes_by_id)
                if len(coords) < 3:
                    continue
                if coords[0] != coords[-1]:
                    coords.append(coords[0])
                if len(coords) >= 4:
                    bucket.append(
                        RawBuilding(
                            osm_id=f"way/{way_id}",
                            outer_rings=[coords],
                            inner_rings=[],
                            tags=str_tags,
                        )
                    )
            elif elem_type == "relation":
                outer_rings, inner_rings = _extract_relation_rings(elem, ways_by_id, nodes_by_id)
                if outer_rings:
                    bucket.append(
                        RawBuilding(
                            osm_id=f"relation/{elem['id']}",
                            outer_rings=outer_rings,
                            inner_rings=inner_rings,
                            tags=str_tags,
                        )
                    )
            continue

        layer = kind
        if layer is None:
            continue

        if elem_type == "way":
            way_id = int(elem["id"])
            # A street along the edge of a square is not a copy of the square.
            is_copy = layer != "roads" or tags.get("area") == "yes"
            if is_copy and way_id in relation_outline_ids.get(layer, ()):
                continue
            coords = _way_coords(elem, nodes_by_id)
            # Most piers are mapped as a line. A closed pier is an area.
            is_open = len(coords) < 4 or coords[0] != coords[-1]
            # A closed street is a loop unless it is marked as an area.
            is_square = layer == "roads" and tags.get("area") == "yes" and not is_open
            if (layer == "roads" and not is_square) or (layer == "decks" and is_open):
                if len(coords) >= 2:
                    layer_buckets[layer].append(
                        RawFeature(
                            osm_id=f"way/{way_id}",
                            layer=layer,
                            outer_rings=[coords],
                            inner_rings=[],
                            tags=str_tags,
                        )
                    )
            else:
                if len(coords) < 3:
                    continue
                if coords[0] != coords[-1]:
                    coords.append(coords[0])
                if len(coords) >= 4:
                    layer_buckets[layer].append(
                        RawFeature(
                            osm_id=f"way/{way_id}",
                            layer=layer,
                            outer_rings=[coords],
                            inner_rings=[],
                            tags=str_tags,
                            is_area=True,
                        )
                    )
        elif elem_type == "relation" and (layer != "roads" or _is_multipolygon(tags)):
            outer_rings, inner_rings = _extract_relation_rings(elem, ways_by_id, nodes_by_id)
            if outer_rings:
                layer_buckets[layer].append(
                    RawFeature(
                        osm_id=f"relation/{elem['id']}",
                        layer=layer,
                        outer_rings=outer_rings,
                        inner_rings=inner_rings,
                        tags=str_tags,
                        is_area=True,
                    )
                )

    source = payload.get("osm3s")
    timestamp = source.get("timestamp_osm_base") if isinstance(source, dict) else None
    return RawMapData(
        buildings=buildings,
        water=water,
        parks=parks,
        roads=roads,
        coastlines=coastlines,
        parts=parts,
        decks=decks,
        timestamp=str(timestamp) if timestamp else None,
    )


def parse_overpass_json(payload: dict[str, Any]) -> list[RawBuilding]:
    """Parse Overpass JSON elements into RawBuilding footprints."""
    return parse_overpass_map_data(payload).buildings


def fetch_map_data(
    lat: float,
    lon: float,
    radius_m: float,
    *,
    rotate_deg: float = 0.0,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    endpoint: str = DEFAULT_OVERPASS_URL,
    timeout: float = 60.0,
    fixture_path: Path | None = None,
    include_layers: bool = True,
) -> RawMapData:
    """Fetch and parse OSM buildings and optional context layers around (lat, lon)."""
    payload = fetch_overpass_payload(
        lat,
        lon,
        radius_m,
        rotate_deg=rotate_deg,
        cache_dir=cache_dir,
        use_cache=use_cache,
        endpoint=endpoint,
        timeout=timeout,
        fixture_path=fixture_path,
        include_layers=include_layers,
    )
    return parse_overpass_map_data(payload)


def fetch_buildings(
    lat: float,
    lon: float,
    radius_m: float,
    *,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    endpoint: str = DEFAULT_OVERPASS_URL,
    timeout: float = 60.0,
    fixture_path: Path | None = None,
) -> list[RawBuilding]:
    """Fetch and parse OSM building footprints around (lat, lon)."""
    return fetch_map_data(
        lat,
        lon,
        radius_m,
        cache_dir=cache_dir,
        use_cache=use_cache,
        endpoint=endpoint,
        timeout=timeout,
        fixture_path=fixture_path,
        include_layers=False,
    ).buildings
