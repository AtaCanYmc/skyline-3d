"""Serve the API with the map data of the tests, so that the Bruno collection needs no network.

Run: python tests/offline_api.py [port]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import uvicorn

from skyline_3d.api import create_app
from skyline_3d.core import osm, places

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
MATCH = {
    "display_name": "Konak, İzmir",
    "lat": "38.4237",
    "lon": "27.1428",
    "osm_type": "relation",
    "osm_id": 7,
}


def main() -> None:
    def fetch(*args: Any, **kwargs: Any) -> Any:
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    osm.fetch_overpass_payload = fetch
    places._request = lambda *args: json.dumps([MATCH]).encode()
    uvicorn.run(create_app(), port=int(sys.argv[1]) if len(sys.argv) > 1 else 8000)


if __name__ == "__main__":
    main()
