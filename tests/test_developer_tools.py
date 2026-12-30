"""Option groups, shell completion and the command builder of the website."""

from __future__ import annotations

import argparse
import inspect
import json
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import fields
from importlib.resources import files
from pathlib import Path
from typing import Any, get_args

import pytest

from skyline_3d import cli, core
from skyline_3d.cli import main
from skyline_3d.completion import completion_script
from skyline_3d.core.options import (
    BuildingOptions,
    DataOptions,
    ModelOptions,
    PlateOptions,
    SkylineOptions,
    TerrainOptions,
    TileOptions,
)
from skyline_3d.recipe import read_recipe, recipe_schema

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
SITE = Path(__file__).parent.parent / "site"
PAGES = [SITE / "index.html", SITE / "en" / "index.html"]
LAT, LON = 38.4237, 27.1428

needs_site = pytest.mark.skipif(not SITE.exists(), reason="the package has no website")


# --- Option groups ---


def test_groups_match_the_keywords() -> None:
    parameters = inspect.signature(core.build_model).parameters
    # Passing one of these groups is what selects the feature.
    selected = {"terrain": True, "mode": "horizon", "tiles": "auto"}
    names: list[str] = []
    for group in get_args(ModelOptions):
        for field in fields(group):
            names.append(field.name)
            assert field.default == selected.get(field.name, parameters[field.name].default)
    assert len(names) == len(set(names))


@pytest.mark.parametrize("suffix", ["stl", "3mf"])
def test_groups_build_the_same_model(suffix: str, tmp_path: Path) -> None:
    layers = {"radius_m": 200.0, "layers": True}
    flat = core.build_model(
        LAT,
        LON,
        tmp_path / f"flat.{suffix}",
        frame_mm=5.0,
        label="Konak",
        z_scale=1.5,
        tiles="2x1",
        input_osm=FIXTURE,
        **layers,
    )
    grouped = core.build_model(
        LAT,
        LON,
        tmp_path / f"grouped.{suffix}",
        PlateOptions(frame_mm=5.0, label="Konak"),
        BuildingOptions(z_scale=1.5),
        TileOptions(tiles="2x1"),
        DataOptions(input_osm=FIXTURE),
        **layers,
    )
    assert grouped.report.is_watertight
    assert grouped.report.volume_mm3 == flat.report.volume_mm3 > 0.0
    assert grouped.report.extents_mm == flat.report.extents_mm
    assert len(grouped.tiles) == 2


def test_skyline_and_terrain_groups_select_the_feature(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, data = tmp_path / "c.stl", DataOptions(input_osm=FIXTURE)
    result = core.build_model(LAT, LON, out, SkylineOptions(depth_mm=4.0), data, radius_m=200.0)
    assert result.size_mm == (160.0, 12.0)

    asked = []
    monkeypatch.setattr(core.pipeline, "fetch_elevation", lambda *a, **o: asked.append(a))
    core.build_model(LAT, LON, out, TerrainOptions(), data, radius_m=200.0, dry_run=True)
    assert len(asked) == 1


def test_conflicting_groups_are_rejected(tmp_path: Path) -> None:
    out = tmp_path / "c.stl"
    with pytest.raises(TypeError, match="PlateOptions was passed twice"):
        core.build_model(LAT, LON, out, PlateOptions(), PlateOptions())
    with pytest.raises(TypeError, match="label was set as a keyword and in PlateOptions"):
        core.build_model(LAT, LON, out, PlateOptions(), label="Konak")


def test_package_announces_its_types() -> None:
    assert files("skyline_3d").joinpath("py.typed").is_file()


# --- Shell completion ---


def _shell(name: str) -> str | None:
    # The bash of a Windows runner can belong to a Linux subsystem that is not installed.
    return None if sys.platform == "win32" else shutil.which(name)


def _complete_bash(*words: str) -> list[str]:
    script = completion_script("bash", cli._build_parser(), cli.SUGGESTIONS)
    listed = " ".join(shlex.quote(word) for word in words)
    script += f"""
COMP_WORDS=({listed}); COMP_CWORD={len(words) - 1}
_skyline_3d; printf '%s\\n' "${{COMPREPLY[@]}}"
"""
    bash = _shell("bash")
    if bash is None:
        pytest.skip("bash is not installed")
    done = subprocess.run([bash, "-c", script], capture_output=True, text=True, check=True)
    assert done.stderr == ""
    return done.stdout.split()


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (["ba"], ["batch"]),
        (["build", "--shape", ""], ["square", "circle", "octagon"]),
        (["build", "--shape", "=", "ci"], ["circle"]),
        (["build", "--shape", "="], ["square", "circle", "octagon"]),
        (["build", "--palette", "n"], ["night"]),
        (["build", "--frame", "--lab"], ["--label"]),
        (["build", "--no-la"], ["--no-layers"]),
        (["build", "--out", ""], []),
        (["-v", "inspect", "--js"], ["--json"]),
        (["completion", "z"], ["zsh"]),
    ],
)
def test_bash_completion(words: list[str], expected: list[str]) -> None:
    assert _complete_bash("skyline-3d", *words) == expected


@pytest.mark.parametrize("shell", ["bash", "zsh", "fish"])
def test_completion_covers_every_flag(shell: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["completion", shell]) == 0
    script = capsys.readouterr().out
    parser = argparse.ArgumentParser(add_help=False)
    cli._add_build_options(parser)
    for action in parser._actions:
        for flag in action.option_strings:
            assert re.search(
                rf"-l {flag[2:]} " if shell == "fish" else rf"{flag}\b(?!-)", script
            ), flag
    interpreter = _shell(shell)
    if interpreter is not None:
        subprocess.run([interpreter, "-n"], input=script, text=True, check=True)


# --- Command builder ---


def _run_builder(form: dict[str, Any]) -> dict[str, str]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    source = (SITE / "assets" / "builder.js").read_text(encoding="utf-8")
    source += f"""
const options = modelOptions({json.dumps(form)});
console.log(JSON.stringify({{ command: command(options), recipe: recipe(options) }}));
"""
    done = subprocess.run(
        [node, "--input-type=module"],
        input=source,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(done.stdout)


FORM = {
    "place": "Galata Kulesi, İstanbul",
    "across": 500,
    "width": 160,
    "shape": "square",
    "layers": True,
    "palette": "classic",
    "terrain": False,
    "frame": True,
    "label": "Galata",
    "bed": "",
    "preview": True,
}
PLAIN = {"layers": False, "frame": False, "preview": False}


@needs_site
@pytest.mark.parametrize(
    "changes",
    [
        {},
        {**PLAIN, "place": 'O\'Connell "$HOME" `id` \\ !x'},
        {"palette": "night", "terrain": True, "bed": "220x220x250", "shape": "circle"},
        {"width": 200.5, "across": 755, "label": "It's 5 $"},
    ],
)
def test_builder_output_is_read_by_the_cli(changes: dict[str, Any], tmp_path: Path) -> None:
    form = {**FORM, **changes}
    built = _run_builder(form)
    # The shell reads the command, so that the quotes are tested as well.
    bash = _shell("bash") or pytest.skip("bash is not installed")
    show = "skyline-3d() { printf '%s\\0' \"$@\"; }\n" + built["command"]
    done = subprocess.run([bash, "-c", show], capture_output=True, text=True, check=True)
    words = done.stdout.split("\0")[:-1]
    args = vars(cli._build_parser().parse_args(words))
    assert args["place"] == form["place"]
    assert args["radius"] == form["across"] / 2
    assert args["layers"] is form["layers"]
    assert args["label"] == (form["label"] if form["frame"] else None)

    path = tmp_path / "model.toml"
    path.write_text(built["recipe"], encoding="utf-8")
    recipe = read_recipe(path, cli._add_build_options)
    for name, value in recipe.items():
        same = tmp_path / args[name] if isinstance(value, Path) else args[name]
        assert value == same, name


@needs_site
def test_builder_offers_real_choices_on_both_pages() -> None:
    properties = recipe_schema(cli._add_build_options)["properties"]
    found = []
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        form = text.split('<form id="builder-form"')[1].split("</form>")[0]
        shapes, palettes = (part.split("</select>")[0] for part in form.split("<select name=")[1:])
        assert re.findall(r'value="(\w+)"', shapes) == properties["shape"]["enum"]
        assert re.findall(r"<option>(\w+)", palettes) == list(cli.PALETTES)
        found.append(re.findall(r'name="(\w+)"', form))
    assert found[0] == found[1]
