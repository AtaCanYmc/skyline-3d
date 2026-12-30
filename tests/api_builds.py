"""Builds for the API tests. The API calls them in a new process, where no test can patch."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from skyline_3d import core
from skyline_3d.core import osm, pipeline

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"


def offline(**options: Any) -> core.BuildResult:
    """Build with the map data of the tests instead of the network."""
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    osm.fetch_overpass_payload = lambda *args, **kwargs: payload
    return core.build_model(**options)


def without_mesh(**options: Any) -> core.BuildResult:
    def no_mesh(*args: object, **kwargs: object) -> Any:
        raise AssertionError("A mesh was built.")

    pipeline.build_blocks_mesh = pipeline.build_blocks_layers = no_mesh
    return offline(**options)


def slow(**options: Any) -> core.BuildResult:
    """Wait for a file named "go" in the folder of the job."""
    folder = options["out"].parents[1]
    (folder / "started").touch()
    while not (folder / "go").exists():
        time.sleep(0.02)
    return offline(**options)


def by_label(**options: Any) -> core.BuildResult:
    """Fail in the way that the label names."""
    label = options["label"]
    if label == "busy":
        raise osm.OverpassError("The map server is busy.")
    if label == "bug":
        raise KeyError("secret detail")
    if label == "crash":
        os._exit(3)
    if label == "memory":
        raise MemoryError
    if label == "hungry":
        return [bytearray(50_000_000) for _ in range(100)]  # type: ignore[return-value]
    raise AssertionError(label)
