"""The names that commands, scripts and programs of users depend on.

docs/STABILITY.md promises to keep them. After an intended change, record it and
explain it in the pull request:

    python tests/public_interface.py
"""

from __future__ import annotations

import argparse
import dataclasses
import inspect
import json
from pathlib import Path
from typing import Any

from skyline_3d import cli, core

RECORD = Path(__file__).parent / "fixtures" / "public_interface.json"


def _value(value: object) -> Any:
    """Return a default as JSON. Paths differ between computers."""
    if value is inspect.Parameter.empty:
        return "required"
    if isinstance(value, Path):
        return "a path"
    return value if isinstance(value, (bool, int, float, str, type(None))) else repr(value)


def _parameters(function: Any) -> dict[str, Any]:
    """Describe what a caller relies on: names, defaults, and the order of positional arguments."""
    factories = {
        field.name: field.default_factory
        for field in (dataclasses.fields(function) if dataclasses.is_dataclass(function) else ())
        if field.default_factory is not dataclasses.MISSING
    }
    described: dict[str, Any] = {}
    for position, parameter in enumerate(inspect.signature(function).parameters.values()):
        factory = factories.get(parameter.name)
        entry = {
            "default": _value(factory() if factory else parameter.default),
            "kind": parameter.kind.name,
        }
        if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            entry["position"] = position
        described[parameter.name] = entry
    return described


def _cli() -> dict[str, Any]:
    commands = next(
        action
        for action in cli._build_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    return {
        name: {
            " ".join(action.option_strings) or action.dest: {
                "default": _value(action.default),
                **({"choices": list(action.choices)} if action.choices else {}),
            }
            for action in parser._actions
            if action.dest != "help"
        }
        for name, parser in commands.choices.items()
    }


def _python() -> dict[str, Any]:
    items = {name: getattr(core, name) for name in core.__all__}
    return {
        name: _parameters(item) if callable(item) else "exported" for name, item in items.items()
    }


def _mcp() -> dict[str, Any]:
    from skyline_3d import mcp

    return {
        tool.__name__: _parameters(tool)
        for tool in (mcp.build_model, mcp.find_place, mcp.inspect_model)
    }


def _api() -> dict[str, Any]:
    from skyline_3d.api import create_app

    schema = create_app().openapi()
    return {
        "endpoints": sorted(
            f"{method.upper()} {path}" for path, item in schema["paths"].items() for method in item
        ),
        "fields": {
            name: {
                field: "required" if field in model.get("required", []) else "optional"
                for field in model.get("properties", {})
            }
            for name, model in sorted(schema["components"]["schemas"].items())
            if "ValidationError" not in name
        },
    }


def describe() -> dict[str, Any]:
    """Collect the public names of all four interfaces."""
    return {"cli": _cli(), "python": _python(), "mcp": _mcp(), "api": _api()}


if __name__ == "__main__":
    RECORD.write_text(json.dumps(describe(), indent=2) + "\n", encoding="utf-8")
