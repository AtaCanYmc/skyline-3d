"""The border of a named district or island as the outline of the base."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from skyline_3d.cli import main
from skyline_3d.core import build_model, find_area, find_place, places
from skyline_3d.core.export import read_parts, validate_mesh
from skyline_3d.core.places import PlaceError

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
LAT, LON = 38.4237, 27.1428


def match(
    name: str, osm_id: int, *, size_deg: float = 0.0, kind: str = "Polygon"
) -> dict[str, Any]:
    """Return a Nominatim match, with a diamond as the border unless its size is zero."""
    west, east = LON - size_deg, LON + size_deg
    south, north = LAT - size_deg, LAT + size_deg
    ring = [[LON, south], [east, LAT], [LON, north], [west, LAT], [LON, south]]
    shape: dict[str, Any] = {"type": "Point", "coordinates": [LON, LAT]}
    if size_deg:
        shape = {"type": kind, "coordinates": [ring] if kind == "Polygon" else [[ring]]}
    return {
        "osm_type": "relation",
        "osm_id": osm_id,
        "lat": str(LAT),
        "lon": str(LON),
        "display_name": name,
        "boundingbox": [str(south), str(north), str(west), str(east)],
        "geojson": shape,
    }


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Answer lookups with state["answer"] and record the requests."""
    state: dict[str, Any] = {"answer": [match("Konak", 7, size_deg=0.0015)], "urls": []}

    def request(url: str, timeout: float) -> bytes:
        state["urls"].append(url)
        return json.dumps(state["answer"]).encode()

    monkeypatch.setattr(places, "_request", request)
    return state


def test_skips_matches_without_a_useful_border(server: dict[str, Any], tmp_path: Path) -> None:
    server["answer"] = [
        match("Station", 1),
        match("Tower", 2, size_deg=0.0001),
        match("District", 3, size_deg=0.0015, kind="MultiPolygon"),
        match("City", 4, size_deg=0.1),
    ]
    found = find_area("Konak", cache_dir=tmp_path)
    assert found.place.osm_id == "relation/3"
    assert found.outline["type"] == "MultiPolygon"
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(server["urls"][0]).query)
    assert query["q"] == ["Konak"]
    assert query["polygon_geojson"] == ["1"]


def test_answers_are_cached_apart_from_places(server: dict[str, Any], tmp_path: Path) -> None:
    first = find_area("Konak", cache_dir=tmp_path)
    assert find_area(" Konak ", cache_dir=tmp_path) == first
    assert len(server["urls"]) == 1
    assert find_place("Konak", cache_dir=tmp_path) == first.place
    assert len(server["urls"]) == 2


@pytest.mark.parametrize("content", ["[]", "{", '{"place": {}}', '{"place": 1, "outline": 2}'])
def test_corrupt_cache_is_replaced(content: str, server: dict[str, Any], tmp_path: Path) -> None:
    find_area("Konak", cache_dir=tmp_path)
    file = next(tmp_path.glob("area-*.json"))
    file.write_text(content, encoding="utf-8")
    assert find_area("Konak", cache_dir=tmp_path).place.name == "Konak"
    assert len(server["urls"]) == 2


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ([], "No place found"),
        ([match("Station", 1)], "has no border for 'Konak'"),
        ([match("Tower", 1, size_deg=0.0001)], "has no border"),
        ({"error": "busy"}, "unexpected answer"),
        ([1], "unexpected answer"),
        ([{**match("X", 1, size_deg=0.1), "boundingbox": []}], "unexpected answer"),
        ([{**match("X", 1, size_deg=0.1), "geojson": None}], "unexpected answer"),
    ],
)
def test_unusable_answers(
    answer: object, message: str, server: dict[str, Any], tmp_path: Path
) -> None:
    server["answer"] = answer
    with pytest.raises(PlaceError, match=message):
        find_area("Konak", cache_dir=tmp_path)
    assert not list(tmp_path.iterdir())


def test_cli_builds_the_border(
    server: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "a.stl"
    args = ["build", "--area-name", "Konak", "--input-osm", str(FIXTURE), "--out", str(out)]
    assert main([*args, "--cache-dir", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    assert "Place:      Konak\nBorder:     relation/7, 0.3 km across" in printed
    mesh = next(iter(read_parts(out).values()))
    validate_mesh(mesh)
    assert mesh.is_watertight
    # A diamond fills half of its square.
    assert 0.0 < mesh.volume < 0.75 * mesh.extents[0] * mesh.extents[1] * mesh.extents[2]


def test_a_border_equals_the_same_file(server: dict[str, Any], tmp_path: Path) -> None:
    border = find_area("Konak", cache_dir=tmp_path).outline
    file = tmp_path / "konak.geojson"
    file.write_text(json.dumps(border), encoding="utf-8")
    for name, area in (("a.stl", border), ("b.stl", file)):
        build_model(None, None, tmp_path / name, area=area, input_osm=FIXTURE)
    assert (tmp_path / "a.stl").read_bytes() == (tmp_path / "b.stl").read_bytes()


@pytest.mark.parametrize(
    "extra", [["--place", "Konak"], ["--lat", "1", "--lon", "1"], ["--area", "a.geojson"]]
)
def test_conflicts_are_found_before_the_lookup(
    extra: list[str],
    server: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["build", "--area-name", "Konak", *extra, "--out", str(tmp_path / "a.stl")]) == 1
    assert "Use --area-name without" in capsys.readouterr().err
    assert not server["urls"]


def test_recipe_and_flag(server: dict[str, Any], tmp_path: Path) -> None:
    recipe = tmp_path / "a.toml"
    recipe.write_text(
        f"area-name = 'Konak'\ninput-osm = '{FIXTURE}'\nout = 'a.stl'\ncache-dir = 'cache'\n",
        encoding="utf-8",
    )
    assert main(["build", "--config", str(recipe)]) == 0
    assert len(server["urls"]) == 1
    # A center given as a flag replaces the name in the recipe.
    args = ["--lat", str(LAT), "--lon", str(LON), "--radius", "200"]
    assert main(["build", "--config", str(recipe), *args]) == 0
    assert len(server["urls"]) == 1


def test_size_check_uses_the_rotation(
    server: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A level strip of 45 km is too wide, but its diagonal fits into a square of 40 km.
    strip = match("Strip", 9, size_deg=0.2)
    ring = [[26.90, 38.41], [27.416, 38.41], [27.416, 38.43], [26.90, 38.43], [26.90, 38.41]]
    strip["geojson"]["coordinates"] = [ring]
    server["answer"] = [strip]
    args = ["build", "--area-name", "Strip", "--input-osm", str(FIXTURE), "--no-cache"]
    args += ["--out", str(tmp_path / "a.stl")]
    assert main(args) == 1
    assert "km wide" in capsys.readouterr().err
    main([*args, "--rotate", "45"])
    printed = capsys.readouterr()
    assert "km wide" not in printed.err
    assert "Border:     relation/9, " in printed.out
