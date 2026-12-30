"""Dry runs, progress, the guided start, the recipe schema and the controls of the preview."""

from __future__ import annotations

import base64
import io
import json
import tomllib
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from skyline_3d import cli, wizard
from skyline_3d.cli import main
from skyline_3d.core import pipeline
from skyline_3d.core.export import inspect_mesh
from skyline_3d.core.mesh_horizon import build_horizon_layers
from skyline_3d.core.normalize import normalize_buildings
from skyline_3d.core.osm import RawBuilding
from skyline_3d.core.palette import PALETTES
from skyline_3d.core.pipeline import build_model
from skyline_3d.core.places import Place, PlaceError
from skyline_3d.core.terrain import Ground
from skyline_3d.recipe import recipe_schema

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
SCHEMA = Path(__file__).parent.parent / "site" / "recipe.schema.json"
LAT, LON = 38.4237, 27.1428
OFFLINE = ["build", "--lat", str(LAT), "--lon", str(LON), "--radius", "200"]
OFFLINE += ["--input-osm", str(FIXTURE)]
PLACE = Place("Konak Meydanı, Konak, İzmir, Türkiye", LAT, LON, "way/5")


# --- Dry run ---


def test_dry_run_reports_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, preview = tmp_path / "c.stl", tmp_path / "c.svg"
    args = [*OFFLINE, "--frame", "8", "--tiles", "auto", "--bed", "100x100x100", "--dry-run"]
    assert main([*args, "--out", str(out), "--preview", str(preview)]) == 0
    printed = capsys.readouterr().out
    assert "no file was written" in printed
    assert "Scale:      1:2500" in printed
    assert "Size:       176.0 x 176.0 mm" in printed
    assert "Tiles:      2x2, each 88.0 x 88.0 mm" in printed
    assert "Buildings:  " in printed
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("options", [{}, {"mode": "horizon", "depth_mm": 4.0}, {"frame_mm": 6.0}])
def test_dry_run_predicts_the_size(options: dict[str, Any], tmp_path: Path) -> None:
    options |= {"radius_m": 200.0, "input_osm": FIXTURE}
    plan = build_model(LAT, LON, tmp_path / "c.stl", dry_run=True, **options)
    built = build_model(LAT, LON, tmp_path / "c.stl", **options)
    assert plan.built is None
    with pytest.raises(ValueError, match="dry run"):
        _ = plan.report
    assert plan.size_mm == pytest.approx(built.report.extents_mm[:2], abs=0.01)
    assert plan.city.building_count == built.city.building_count


@pytest.mark.parametrize(
    "options",
    [
        {"min_wall_mm": -1.0},
        {"z_scale": 0.0},
        {"default_height_m": 0.0},
        {"min_tower_mm": -1.0},
        {"route_mm": 0.1},
        {"base_mm": 0.0},
        {"base_mm": 1.0, "engrave_credit": True},
        {"base_mm": 2.5, "wall_mount": True},
        {"width_mm": 20.0, "engrave_credit": True},
        {"frame_mm": 1.0},
        {"frame_mm": 3.0, "label": "Konak"},
        {"frame_mm": 5.0, "label": "K" * 80},
        {"frame_mm": 5.0, "label": "東京"},
        {"frame_mm": 5.0, "label": "A", "sublabel": "B"},
        {"terrain": True, "terrain_scale": 0.0},
        {"terrain": True, "terrain_style": "steps", "terrain_step_mm": 0.1},
        {"terrain": True, "terrain_style": "round"},
        {"mode": "horizon", "depth_mm": 0.0},
        {"mode": "horizon", "base_mm": 0.0},
        {"mode": "horizon", "bearing_deg": float("nan")},
        {"mode": "horizon", "depth_mm": 2.0, "label": "A"},
        {"tiles": "10x10"},
        {"tiles": "2x2", "tile_holes": "2x90", "base_mm": 5.0},
        {"inlay_gap_mm": 0.15},
        {"layers": True, "inlay_gap_mm": -1.0},
        {"layers": True, "inlay_gap_mm": float("nan")},
        {"layers": True, "inlay_gap_mm": 0.15, "base_mm": 1.5},
        {"layers": True, "inlay_gap_mm": 0.15, "terrain": True},
        {"layers": True, "inlay_gap_mm": 0.15, "tiles": "2x2"},
        {"radius_m": -5.0},
        {"rotate_deg": float("inf")},
        {"data": Path("data.txt")},
        {"data": Path("data.json"), "input_osm": FIXTURE},
    ],
)
def test_wrong_options_fail_before_the_download(
    options: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        pytest.fail("The download started before the options were checked.")

    monkeypatch.setattr(pipeline, "fetch_map_data", refuse)
    if options.get("width_mm") == 20.0:
        options = {"radius_m": 200.0, **options}
    with pytest.raises(ValueError):
        build_model(LAT, LON, tmp_path / "c.stl", **options)


# --- Progress ---


def test_progress_names_each_step(tmp_path: Path) -> None:
    steps: list[str] = []
    build_model(
        LAT,
        LON,
        tmp_path / "c.stl",
        radius_m=200.0,
        input_osm=FIXTURE,
        tiles="2x1",
        preview=tmp_path / "c.html",
        progress=steps.append,
    )
    assert steps == [
        "Loading map data",
        "Preparing 5 buildings",
        "Building the model",
        "Cutting 2x1 tiles",
        "Writing the tiles",
        "Rendering the preview",
    ]


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_progress_only_on_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [*OFFLINE, "--out", str(tmp_path / "c.stl")]
    assert main(args) == 0
    assert capsys.readouterr().err == ""

    terminal = _Terminal()
    monkeypatch.setattr(cli.sys, "stderr", terminal)
    assert main([*args, "--quiet"]) == 0
    assert terminal.getvalue() == ""
    assert main(args) == 0
    assert "Building the model ..." in terminal.getvalue()
    # The line is cleared, so the report starts on an empty one.
    assert terminal.getvalue().endswith("\r\033[K")


def test_progress_shows_the_elapsed_time(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = _Terminal()
    monkeypatch.setattr(cli.sys, "stderr", terminal)
    clock = iter([10.0, 10.0, 75.0])
    monkeypatch.setattr(cli.time, "monotonic", lambda: next(clock))
    progress = cli._Progress(quiet=False)
    progress("Loading map data")
    progress._draw()
    assert terminal.getvalue().endswith("Loading map data ... 65 s")


# --- Guided start ---


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[list[str]]:
    """Answers that are given in order. The questions run in an empty folder."""
    given: list[str] = []

    def answer(prompt: str) -> str:
        print(prompt)
        if not given:
            raise EOFError
        return given.pop(0)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(wizard, "find_place", lambda name: PLACE)
    yield given
    assert given == []


def _use_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = pipeline.fetch_map_data
    monkeypatch.setattr(
        pipeline,
        "fetch_map_data",
        lambda *args, **options: fetch(*args, **{**options, "fixture_path": FIXTURE}),
    )


def test_enter_builds_a_model_and_a_recipe(
    answers: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_fixture(monkeypatch)
    answers += ["Konak", *[""] * 10]
    assert main(["new"]) == 0
    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == ["konak-meydani.3mf", "konak-meydani.html", "konak-meydani.toml"]
    recipe = next(tmp_path.glob("*.toml"))
    options = tomllib.loads(recipe.read_text(encoding="utf-8"))
    assert options["label"] == "Konak Meydanı"
    assert options["layers"] is True
    assert "way/5" in recipe.read_text(encoding="utf-8")
    assert inspect_mesh(next(tmp_path.glob("*.3mf"))).is_watertight
    assert f"skyline-3d build --config {recipe.name}" in capsys.readouterr().out
    # The recipe alone builds the same model again.
    assert main(["build", "--config", str(recipe)]) == 0


def test_other_answers_reach_the_recipe(answers: list[str], tmp_path: Path) -> None:
    answers += ["Konak", "y", "600", "120", "n", "y", 'My "home"', "-", "180x180x180", "home", "n"]
    # Quotes are not in the font, so the label is asked again.
    assert main(["new"]) == 0
    options = tomllib.loads((tmp_path / "home.toml").read_text(encoding="utf-8"))
    assert options == {
        "lat": LAT,
        "lon": LON,
        "radius": 300.0,
        "width-mm": 120.0,
        "terrain": True,
        "tiles": "auto",
        "bed": "180x180x180",
        "out": "home.stl",
        "preview": "home.html",
    }


def test_wrong_answers_are_asked_again(
    answers: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def find(name: str) -> Place:
        if name == "Nowhere":
            raise PlaceError("No place matches 'Nowhere'.")
        return PLACE

    monkeypatch.setattr(wizard, "find_place", find)
    (tmp_path / "taken-r1c1.stl").write_text("mine")
    answers += ["", "Nowhere", "Izmir", "n", "Konak", "maybe", "y"]
    answers += ["many", "5", "500", "", "y", "pink", "night", "", "-", "big", "", "a/b", "taken"]
    answers += ["ok", "n"]
    assert main(["new"]) == 0
    printed = capsys.readouterr().out
    for message in (
        "Enter a name",
        "No place matches",
        "Answer y or n",
        "Enter a number from 100 to 10000",
        "Choose one of classic",
        "Invalid bed size",
        "without a file extension",
        "taken-r1c1.stl already exists",
    ):
        assert message in printed
    assert tomllib.loads((tmp_path / "ok.toml").read_text())["palette"] == "night"


def test_new_without_a_terminal(
    answers: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["new"]) == 1
    assert "need a terminal" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_ctrl_c_ends_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def stop(prompt: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", stop)
    assert main(["new"]) == 130
    assert "Stopped" in capsys.readouterr().err


# --- Recipe schema ---


def test_website_serves_the_current_schema(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema"]) == 0
    printed = capsys.readouterr().out
    # Run `skyline-3d schema > site/recipe.schema.json` after changing a build option.
    assert SCHEMA.read_text(encoding="utf-8") == printed


def test_schema_covers_every_option() -> None:
    parser = cli.argparse.ArgumentParser(add_help=False)
    cli._add_build_options(parser)
    properties = recipe_schema(cli._add_build_options)["properties"]
    assert {name.replace("-", "_") for name in properties} == set(vars(parser.parse_args([])))
    assert properties["layers"]["type"] == "boolean"
    assert properties["frame"]["type"] == ["number", "boolean"]
    assert properties["highlight"]["type"] == ["string", "array"]
    assert properties["shape"]["enum"] == ["square", "circle", "octagon"]
    assert not any("%%" in entry["description"] for entry in properties.values())


# --- Preview ---


def test_preview_offers_parts_and_palettes(tmp_path: Path) -> None:
    preview = tmp_path / "c.html"
    build_model(
        LAT,
        LON,
        tmp_path / "c.3mf",
        radius_m=200.0,
        input_osm=FIXTURE,
        layers=True,
        preview=preview,
    )
    page = preview.read_text(encoding="utf-8")
    text = page.split('<script id="model" type="application/json">')[1].split("</script>")[0]
    model = json.loads(text)
    names = {layer["name"] for layer in model["layers"]}
    assert set(model["palettes"]) == set(PALETTES)
    assert all(set(colors) == names for colors in model["palettes"].values())
    classic = {layer["name"]: layer["color"] for layer in model["layers"]}
    assert model["palettes"]["classic"] == classic
    assert "http" not in page.split("<script type=")[0].replace("http-equiv", "")


# --- Skyline ---


def test_skyline_that_touches_the_foot_in_one_point_stays_closed() -> None:
    west, east, south, north = LON + 0.001, LON + 0.0012, LAT, LAT + 0.0002
    ring = [(west, south), (east, south), (east, north), (west, north), (west, south)]
    raw = [RawBuilding("way/1", [ring], [], {"height": "20"})]
    city = normalize_buildings(raw, lat=LAT, lon=LON, radius_m=200.0, width_mm=160.0)
    side = np.abs(np.linspace(-4.0, 4.0, 17))
    # A valley whose lowest line is level with the foot.
    ground = Ground(np.tile(side, (17, 1)), width_mm=160.0, relief_m=10.0, step_mm=0.0)
    layers = build_horizon_layers(city, ground=ground)
    for mesh in layers.values():
        mesh.merge_vertices()
        assert mesh.is_watertight
        assert mesh.volume > 0.0


# --- Estimated heights in the 3D preview ---


def _estimated_roofs(tmp_path: Path, elements: list[dict[str, Any]], **options: Any) -> np.ndarray:
    """Build a model with a preview and return the triangles that the page can mark."""
    source, page = tmp_path / "map.json", tmp_path / "model.html"
    source.write_text(json.dumps({"elements": elements}), encoding="utf-8")
    options = {"out": tmp_path / "c.stl", "radius_m": 200.0, "frame_mm": 5.0} | options
    build_model(38.0005, 27.0, input_osm=source, preview=page, **options)
    text = page.read_text(encoding="utf-8")
    assert "2 buildings, 1 of them without a height in the map" in text
    model = json.loads(text.split('type="application/json">')[1].split("</script>")[0])
    mask, blob = model["estimated"], zlib.decompress(base64.b64decode(model["data"]))
    points = np.frombuffer(blob, "<u2", mask["vertices"] * 3, mask["positionOffset"])
    corners = np.frombuffer(blob, "<u4", mask["indices"], mask["indexOffset"])
    return points.reshape(-1, 3)[corners].reshape(-1, 3, 3) * model["step"]


def _square(number: int, west: float, **tags: str) -> dict[str, Any]:
    ring = [(38.0, west), (38.0, west + 0.001), (38.001, west + 0.001), (38.001, west)]
    points = [{"lat": lat, "lon": lon} for lat, lon in [*ring, ring[0]]]
    return {
        "type": "way",
        "id": number,
        "tags": {"building": "yes"} | {key.replace("__", ":"): tag for key, tag in tags.items()},
        "geometry": points,
    }


@pytest.mark.parametrize("suffix", ["stl", "3mf"])
def test_preview_marks_the_buildings_without_a_height(tmp_path: Path, suffix: str) -> None:
    # The two buildings share a wall. The untagged one is in the east.
    elements = [_square(1, 26.999, height="30"), _square(2, 27.0)]
    out = tmp_path / f"city.{suffix}"
    roofs = _estimated_roofs(tmp_path, elements, out=out, layers=suffix == "3mf")
    # The frame moves the center to 85 mm. The default height is 9 m, on a base of 2.5 mm.
    assert roofs.min(axis=(0, 1)) == pytest.approx((85.0, 62.8, 6.1), abs=0.1)
    assert roofs.max(axis=(0, 1)) == pytest.approx((120.1, 107.2, 6.1), abs=0.1)
    sides = np.cross(roofs[:, 1] - roofs[:, 0], roofs[:, 2] - roofs[:, 0])
    assert abs(sides[:, 2]).sum() / 2 == pytest.approx(35.1 * 44.4, rel=0.01)


def test_marked_roofs_stay_below_a_taller_roof_with_a_known_height(tmp_path: Path) -> None:
    # Both cover the same ground. The page marks only what lies on top, so it needs the heights.
    gable = _square(1, 27.0, height="30", roof__shape="gabled", roof__height="20")
    roofs = _estimated_roofs(tmp_path, [gable, _square(2, 27.0)], default_height_m=20.0)
    assert len(roofs)
    assert roofs[:, :, 2] == pytest.approx(2.5 + 20.0 * 0.4, abs=0.01)


def test_preview_has_nothing_to_mark_when_every_height_is_known(tmp_path: Path) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for element in payload["elements"]:
        element.setdefault("tags", {})["height"] = "12"
    source, page = tmp_path / "map.json", tmp_path / "model.html"
    source.write_text(json.dumps(payload), encoding="utf-8")
    build_model(LAT, LON, tmp_path / "c.stl", radius_m=200.0, input_osm=source, preview=page)
    text = page.read_text(encoding="utf-8")
    assert '"estimated": null' in text
    assert "0 of them without a height" in text
