"""Regenerate the real models shown on the project website.

Run from the repository root: python scripts/build_site_models.py
Uses the normal Overpass cache, so a repeated run needs no network access.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from skyline_3d.core.mesh_blocks import build_blocks_layers, build_blocks_mesh
from skyline_3d.core.normalize import normalize_buildings
from skyline_3d.core.osm import fetch_map_data

OUT_DIR = Path("site/models")
WIDTH_MM = 160.0
LAYER_ORDER = ("base", "water", "roads", "parks", "buildings")
PLACES = {
    "galata": (41.0256, 28.9742, 250.0),
    "konak": (38.4189, 27.1286, 300.0),
}


def build_place(name: str, lat: float, lon: float, radius_m: float) -> dict[str, object]:
    """Write one binary model and return its description for the page."""
    data = fetch_map_data(lat, lon, radius_m)
    city = normalize_buildings(
        data.buildings,
        lat=lat,
        lon=lon,
        radius_m=radius_m,
        width_mm=WIDTH_MM,
        water_features=data.water,
        park_features=data.parks,
        road_features=data.roads,
        coastline_features=data.coastlines,
        part_features=data.parts,
        deck_features=data.decks,
    )
    solid = build_blocks_mesh(city)
    meshes = build_blocks_layers(city)
    # 16-bit coordinates over the model width give steps of about 2.5 microns.
    step = WIDTH_MM / 65535
    blob = bytearray()
    layers = []
    for layer in LAYER_ORDER:
        if layer not in meshes:
            continue
        mesh = meshes[layer]
        positions = np.clip(np.round(mesh.vertices / step), 0, 65535).astype("<u2")
        faces = mesh.faces.astype("<u4")
        entry = {"name": layer, "vertices": len(positions), "indices": int(faces.size)}
        entry["positionOffset"] = len(blob)
        blob += positions.tobytes()
        blob += b"\0" * (-len(blob) % 4)
        entry["indexOffset"] = len(blob)
        blob += faces.tobytes()
        layers.append(entry)
    (OUT_DIR / f"{name}.bin").write_bytes(blob)
    return {
        "lat": lat,
        "lon": lon,
        "radius": radius_m,
        "step": step,
        "height": float(solid.extents[2]),
        "buildings": city.building_count,
        "defaultHeightPercent": round(100 * city.missing_height_count / city.building_count, 1),
        "volume": float(solid.volume),
        "triangles": len(solid.faces),
        "vertices": len(solid.vertices),
        "watertight": bool(solid.is_watertight),
        "layers": layers,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    index = {name: build_place(name, *place) for name, place in PLACES.items()}
    (OUT_DIR / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
