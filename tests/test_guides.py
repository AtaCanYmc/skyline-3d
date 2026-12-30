"""The CLI and MCP guides must list every option with its real default."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from skyline_3d import cli

DOCS = Path(__file__).parent.parent / "docs"

pytestmark = pytest.mark.skipif(not (DOCS / "CLI.md").exists(), reason="the package has no guides")


def _rows(text: str, columns: int) -> dict[str, list[str]]:
    """Return the table rows that start with one name in code style."""
    rows = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        name = re.fullmatch(r"`([\w-]+)`", cells[0])
        if line.startswith("|") and name and len(cells) == columns:
            assert name[1] not in rows, f"{name[1]} is listed twice"
            rows[name[1]] = cells[1:]
    return rows


def _section(name: str, start: str, end: str) -> str:
    text = (DOCS / name).read_text(encoding="utf-8")
    return text.split(f"\n## {start}\n")[1].split(f"\n## {end}\n")[0]


def test_cli_guide_lists_every_build_option() -> None:
    rows = _rows(_section("CLI.md", "Build Options", "Which Options Work Together"), 3)
    build = next(
        action.choices["build"]
        for action in cli._build_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    options = {
        next(flag for flag in action.option_strings if flag.startswith("--")): action
        for action in build._actions
        if action.dest != "help"
    }
    assert set(rows) == set(options)
    for flag, action in options.items():
        documented = rows[flag][1].strip("`")
        if isinstance(action.default, (int, float)) and not isinstance(action.default, bool):
            expected = "Off" if flag == "--frame" else f"{action.default:g}"
            assert documented == expected or float(documented) == action.default, flag
        elif action.default is False:
            assert documented == "Off", flag
        elif flag == "--geocoder-url":
            assert documented == "Public OpenStreetMap server"
        elif isinstance(action.default, str):
            assert documented == action.default, flag


def test_mcp_guide_lists_every_parameter() -> None:
    pytest.importorskip("mcp")
    import inspect
    import json

    from skyline_3d import mcp

    text = (DOCS / "MCP.md").read_text(encoding="utf-8")
    for tool, columns in ((mcp.build_model, 4), (mcp.inspect_model, 4), (mcp.find_place, 3)):
        section = text.split(f"\n## {tool.__name__}\n")[1].split("\n## ")[0]
        rows = _rows(section, columns)
        parameters = inspect.signature(tool).parameters
        assert set(rows) == set(parameters), tool.__name__
        if columns == 4:
            for name, parameter in parameters.items():
                default = parameter.default
                expected = (
                    "Required"
                    if default is inspect.Parameter.empty
                    else default
                    if isinstance(default, str)
                    else json.dumps(default)
                )
                assert rows[name][1].strip("`") == expected, name


def test_api_guide_lists_every_option() -> None:
    pytest.importorskip("fastapi")
    import json

    from skyline_3d.api import ModelRequest

    rows = _rows(_section("API.md", "Options", "Job"), 4)
    fields = ModelRequest.model_fields
    assert set(rows) == set(fields)
    for name, field in fields.items():
        default = field.default
        expected = default if isinstance(default, str) else json.dumps(default)
        assert rows[name][1].strip("`") == expected, name
