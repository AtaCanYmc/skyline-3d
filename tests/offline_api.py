"""Serve the API with the map data of the tests, so that the Bruno collection needs no network.

Run: python tests/offline_api.py [port] [host]
"""

from __future__ import annotations

import json
import sys

import uvicorn

from api_builds import offline
from skyline_3d.api import create_app
from skyline_3d.core import places

MATCH = {
    "display_name": "Konak, İzmir",
    "lat": "38.4237",
    "lon": "27.1428",
    "osm_type": "relation",
    "osm_id": 7,
}


def main(port: str = "8000", host: str = "127.0.0.1") -> None:
    places._request = lambda *args: json.dumps([MATCH]).encode()
    uvicorn.run(create_app(build=offline), host=host, port=int(port))


if __name__ == "__main__":
    main(*sys.argv[1:])
