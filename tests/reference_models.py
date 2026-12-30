"""Real cities whose measurements are recorded, to notice changes of the geometry.

After an intended change, record the new measurements and explain them in the pull request:

    python tests/reference_models.py
"""

from __future__ import annotations

import gzip
import json
import tempfile
from pathlib import Path
from typing import Any

from skyline_3d.core import build_model, inspect_print

CITIES = Path(__file__).parent / "fixtures" / "cities"
MEASUREMENTS = CITIES / "measurements.json"

# Each city adds geometry that the others do not have.
MODELS: dict[str, dict[str, Any]] = {
    # A frame with text, parks between large blocks.
    "konak": {
        "lat": 38.4189,
        "lon": 27.1286,
        "radius_m": 150.0,
        "frame_mm": 5.0,
        "label": "Konak",
    },
    # Dense blocks on a steep hill.
    "galata": {"lat": 41.0256, "lon": 28.9742, "radius_m": 120.0, "terrain": True},
    # Building parts, roofs, a river with bridges, a round base.
    "paris": {"lat": 48.8530, "lon": 2.3499, "radius_m": 150.0, "shape": "circle"},
    # A rotated grid beside a river.
    "mitte": {"lat": 52.5219, "lon": 13.4010, "radius_m": 150.0, "rotate_deg": 20.0},
}


def measure(name: str, folder: Path) -> dict[str, Any]:
    """Build a city from its saved data and measure the file that was written."""
    data = folder / f"{name}.json"
    data.write_bytes(gzip.decompress((CITIES / f"{name}.json.gz").read_bytes()))
    options = dict(MODELS[name])
    out = folder / f"{name}.3mf"
    result = build_model(
        options.pop("lat"), options.pop("lon"), out, layers=True, data=data, **options
    )
    report, checks = inspect_print(out)
    return {
        "building_count": result.city.building_count,
        "filtered_count": result.city.filtered_count,
        "extents_mm": [round(value, 3) for value in report.extents_mm],
        "part_volumes_mm3": {
            part: round(volume, 2) for part, volume in sorted(checks.part_volumes_mm3.items())
        },
    }


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        measured = {name: measure(name, Path(folder)) for name in MODELS}
    MEASUREMENTS.write_text(json.dumps(measured, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Recorded {len(measured)} cities in {MEASUREMENTS}")


if __name__ == "__main__":
    main()
