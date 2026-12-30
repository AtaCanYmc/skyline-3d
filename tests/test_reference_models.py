"""Real cities keep their measurements, unless a change of the geometry is intended."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from reference_models import MEASUREMENTS, MODELS, measure
from skyline_3d.core import osm, terrain

HINT = "The geometry changed. If that is intended, run: python tests/reference_models.py"


@pytest.mark.parametrize("name", list(MODELS))
def test_city_keeps_its_measurements(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_network(*args: object, **kwargs: object) -> Any:
        pytest.fail("The saved data of the city is incomplete.")

    monkeypatch.setattr(osm, "_post_overpass", no_network)
    monkeypatch.setattr(terrain, "_request", no_network)
    expected = json.loads(MEASUREMENTS.read_text(encoding="utf-8"))[name]
    measured = measure(name, tmp_path)
    for count in ("building_count", "filtered_count"):
        assert measured[count] == expected[count], HINT
    assert measured["extents_mm"] == pytest.approx(expected["extents_mm"], abs=0.01), HINT
    volumes = expected["part_volumes_mm3"]
    assert measured["part_volumes_mm3"] == pytest.approx(volumes, rel=1e-4, abs=0.05), HINT
