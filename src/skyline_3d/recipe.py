"""Read the options of a build from a TOML file."""

from __future__ import annotations

import argparse
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

# Options that each set the center. A flag for one of them replaces all of them in the recipe.
CENTER_OPTIONS = ("lat", "lon", "place", "area", "area_name")


class RecipeError(ValueError):
    """Raised when a recipe file cannot be used."""


class _RecipeParser(argparse.ArgumentParser):
    """Checks recipe values with the rules of the flags, but reports errors as exceptions."""

    def error(self, message: str) -> NoReturn:
        raise RecipeError(message)


def clear_defaults(parser: argparse.ArgumentParser) -> None:
    """Set every default to None, so that given() can tell which options were set."""
    parser.set_defaults(**dict.fromkeys(vars(parser.parse_args([]))))


def given(args: argparse.Namespace) -> dict[str, Any]:
    """Return the options that were set, after clear_defaults()."""
    return {name: value for name, value in vars(args).items() if value is not None}


def _flags(options: dict[str, Any]) -> list[str]:
    """Write the options of a recipe as command-line flags."""
    # Every switch is off by default, so false adds nothing.
    flags = []
    for key, value in options.items():
        flag = "--" + key.replace("_", "-")
        if isinstance(value, list) and flag != "--highlight":
            raise RecipeError(f"{key} takes one value, not a list")
        for item in value if isinstance(value, list) else [value]:
            if item is True:
                flags.append(flag)
            elif isinstance(item, (str, int, float)) and item is not False:
                flags.append(f"{flag}={item}")
            elif item is not False:
                raise RecipeError(f"{key} has a value of an unsupported type")
    return flags


def read_recipe(
    path: Path, add_options: Callable[[argparse.ArgumentParser], None]
) -> dict[str, Any]:
    """Return the options that a recipe sets. Paths in it are relative to the recipe."""
    parser = _RecipeParser(add_help=False, allow_abbrev=False)
    add_options(parser)
    known = vars(parser.parse_args([]))
    clear_defaults(parser)
    try:
        options = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        seen: set[str] = set()
        for key in options:
            normalized = key.replace("-", "_")
            if normalized not in known:
                raise RecipeError(f"unknown option {key}")
            if normalized in seen:
                raise RecipeError(f"duplicate option {key}")
            seen.add(normalized)
        values = given(parser.parse_args(_flags(options)))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, RecipeError) as exc:
        raise RecipeError(f"Recipe {path}: {exc}") from exc
    return {
        name: path.parent / value.expanduser() if isinstance(value, Path) else value
        for name, value in values.items()
    }


def merge(
    defaults: dict[str, Any], recipe: dict[str, Any], flags: dict[str, Any]
) -> argparse.Namespace:
    """Combine all options. Flags win over the recipe, and the recipe over the defaults."""
    if any(name in flags for name in CENTER_OPTIONS):
        recipe = {name: value for name, value in recipe.items() if name not in CENTER_OPTIONS}
    return argparse.Namespace(**{**defaults, **recipe, **flags})
