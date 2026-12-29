"""GPX tracks and routes, such as a run or a ride."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path


class RouteError(ValueError):
    """Raised when a route file cannot be used."""


def read_gpx(path: Path) -> list[list[tuple[float, float]]]:
    """Return the lines of a GPX file as (lon, lat) points: track segments, then routes."""
    data = path.read_bytes()
    # GPX has no use for a document type, and entities in it can expand without limit.
    if re.search(rb"<!DOCTYPE|<!ENTITY", data.replace(b"\0", b""), re.IGNORECASE):
        raise RouteError(f"Route file {path} contains a document type, which is not allowed.")
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as exc:
        raise RouteError(f"Route file {path} is not valid GPX: {exc}") from exc

    lines: list[list[tuple[float, float]]] = []
    for line_tag, point_tag in (("trkseg", "trkpt"), ("rte", "rtept")):
        for element in root.iterfind(f".//{{*}}{line_tag}"):
            line: list[tuple[float, float]] = []
            for point in element.iterfind(f"{{*}}{point_tag}"):
                try:
                    lon, lat = float(point.get("lon", "")), float(point.get("lat", ""))
                except ValueError as exc:
                    raise RouteError(f"Route file {path} has a point without coordinates.") from exc
                if not (math.isfinite(lon) and abs(lon) <= 180.0 and abs(lat) <= 90.0):
                    raise RouteError(f"Route file {path} has a point outside the world.")
                line.append((lon, lat))
            if len(line) >= 2:
                lines.append(line)
    if not lines:
        raise RouteError(f"Route file {path} has no track or route with two or more points.")
    return lines
