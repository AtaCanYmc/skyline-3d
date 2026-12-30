"""Questions of `skyline-3d new`, which turn into a recipe."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from skyline_3d.core import Place, find_place
from skyline_3d.core.palette import DEFAULT_PALETTE, PALETTES
from skyline_3d.core.places import PlaceError
from skyline_3d.core.plate import PlateStyle, frame_text
from skyline_3d.core.print_report import parse_bed
from skyline_3d.recipe import SCHEMA_URL, RecipeError

DEFAULT_ACROSS_M = 1000.0
MAX_ACROSS_M = 10_000.0
DEFAULT_WIDTH_MM = 160.0
FRAME_MM = 5.0

T = TypeVar("T")


def _ask(question: str, default: str, read: Callable[[str], T]) -> T:
    """Ask until the answer can be read. An empty answer means the default."""
    prompt = f"{question} [{default}]: " if default else f"{question}: "
    while True:
        try:
            return read(input(prompt).strip() or default)
        except EOFError:
            raise RecipeError(
                "The questions need a terminal. Write a recipe or use skyline-3d build instead."
            ) from None
        except (ValueError, PlaceError) as exc:
            print(f"  {exc}")


def _yes(answer: str) -> bool:
    if answer.lower() in ("y", "yes"):
        return True
    if answer.lower() in ("n", "no"):
        return False
    raise ValueError("Answer y or n.")


def _between(low: float, high: float) -> Callable[[str], float]:
    def read(answer: str) -> float:
        try:
            value = float(answer)
        except ValueError:
            value = low - 1.0
        if not low <= value <= high:
            raise ValueError(f"Enter a number from {low:g} to {high:g}.")
        return value

    return read


def _ask_place() -> Place:
    def read(answer: str) -> Place:
        if not answer:
            raise ValueError("Enter a name, such as Galata Tower, Istanbul.")
        return find_place(answer)

    while True:
        place = _ask("Which place", "", read)
        print(f"  {place.name}")
        if _ask("Is this the right place? (y/n)", "y", _yes):
            return place


def _palette(answer: str) -> str:
    if answer not in PALETTES:
        raise ValueError(f"Choose one of {', '.join(PALETTES)}.")
    return answer


def _label(width_mm: float) -> Callable[[str], str | None]:
    def read(answer: str) -> str | None:
        if answer in ("", "-"):
            return None
        frame_text(PlateStyle(frame_mm=FRAME_MM, label=answer), shape="square", width_mm=width_mm)
        return answer

    return read


def _bed(answer: str) -> str | None:
    if not answer:
        return None
    parse_bed(answer)
    return answer


def _slug(name: str) -> str:
    """Return a short file name for a place."""
    plain = unicodedata.normalize("NFKD", name.replace("ı", "i")).encode("ascii", "ignore")
    return re.sub(r"[^a-z0-9]+", "-", plain.decode().lower()).strip("-")[:40] or "model"


def _file_name(answer: str) -> str:
    if re.fullmatch(r"[\w-]+", answer) is None:
        raise ValueError("Use letters, digits, - and _ only, without a file extension.")
    taken = [
        path
        for path in Path().glob(f"{answer}*")
        if re.fullmatch(r"(-r\d+c\d+)?\.(toml|stl|3mf|html)", path.name[len(answer) :])
    ]
    if taken:
        raise ValueError(f"{taken[0]} already exists. Choose another name.")
    return answer


def _write(path: Path, comment: str, options: dict[str, object]) -> None:
    # A JSON string, number or boolean is also valid TOML.
    lines = [f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in options.items()]
    text = "\n".join([f"#:schema {SCHEMA_URL}", f"# {' '.join(comment.split())}", *lines, ""])
    with path.open("x", encoding="utf-8") as file:
        file.write(text)


def ask_recipe() -> tuple[Path, bool]:
    """Ask for a model, write its recipe into the current folder, and tell if it is to be built."""
    print("Press Enter to accept the value in brackets.\n")
    place = _ask_place()
    across = _ask("How many meters across", f"{DEFAULT_ACROSS_M:g}", _between(100.0, MAX_ACROSS_M))
    width = _ask("Width of the model in millimeters", f"{DEFAULT_WIDTH_MM:g}", _between(40, 2000))
    options: dict[str, object] = {
        "lat": round(place.lat, 6),
        "lon": round(place.lon, 6),
        "radius": across / 2.0,
        "width-mm": width,
    }
    suffix = ".stl"
    if _ask("Add water, parks and roads in their own colors? (y/n)", "y", _yes):
        suffix = ".3mf"
        options["layers"] = True
        options["palette"] = _ask(f"Colors ({', '.join(PALETTES)})", DEFAULT_PALETTE, _palette)
    if _ask("Shape the ground with real hills? (y/n)", "n", _yes):
        options["terrain"] = True

    read_label = _label(width)
    short = place.name.split(",")[0].strip()
    try:
        read_label(short)
    except ValueError:
        short = "-"
    label = _ask("Text on the frame, or - for no frame", short, read_label)
    if label is not None:
        options |= {"frame": FRAME_MM, "label": label}
    bed = _ask("Printer size such as 220x220x250, or Enter to skip", "", _bed)
    if bed is not None:
        options |= {"tiles": "auto", "bed": bed}

    name = _ask("File name", _slug(short if short != "-" else place.name), _file_name)
    options |= {"out": f"{name}{suffix}", "preview": f"{name}.html"}
    recipe = Path(f"{name}.toml")
    _write(recipe, f"{place.name} ({place.osm_id})", options)
    return recipe, _ask("Build it now? (y/n)", "y", _yes)
