"""Layer colors for multi-object 3MF files."""

from __future__ import annotations

import re

LAYERS = ("base", "water", "roads", "parks", "buildings", "highlight", "route", "frame", "label")
DEFAULT_PALETTE = "classic"

# Common multi-material units hold four spools, so no palette needs more than four colors.
PALETTES: dict[str, dict[str, str]] = {
    "classic": {
        "base": "#F4F4F0",
        "water": "#0F5C78",
        "roads": "#30383E",
        "parks": "#7B9C76",
        "buildings": "#F4F4F0",
        "highlight": "#0F5C78",
        "route": "#0F5C78",
        "frame": "#30383E",
        "label": "#F4F4F0",
    },
    "night": {
        "base": "#20262B",
        "water": "#1F5F8B",
        "roads": "#E0A43A",
        "parks": "#20262B",
        "buildings": "#7A858D",
        "highlight": "#E0A43A",
        "route": "#1F5F8B",
        "frame": "#20262B",
        "label": "#E0A43A",
    },
    "terracotta": {
        "base": "#E6DCC8",
        "water": "#5B8FA3",
        "roads": "#4A3327",
        "parks": "#E6DCC8",
        "buildings": "#BF6244",
        "highlight": "#5B8FA3",
        "route": "#BF6244",
        "frame": "#4A3327",
        "label": "#E6DCC8",
    },
}


def parse_palette(spec: str | None) -> dict[str, str]:
    """Return a color for every layer from a palette name, layer=#RRGGBB pairs, or both."""
    colors = dict(PALETTES[DEFAULT_PALETTE])
    for position, item in enumerate((DEFAULT_PALETTE if spec is None else spec).split(",")):
        name, separator, color = (part.strip() for part in item.partition("="))
        if not separator:
            if position != 0 or name not in PALETTES:
                raise ValueError(
                    f"Invalid palette {name!r}: expected one of {', '.join(PALETTES)}, "
                    "optionally followed by pairs such as water=#0F5C78."
                )
            colors = dict(PALETTES[name])
        elif name not in LAYERS:
            raise ValueError(f"Unknown layer {name!r}: expected one of {', '.join(LAYERS)}.")
        elif not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(f"Invalid color {color!r} for {name}: expected #RRGGBB.")
        else:
            colors[name] = color.upper()
    return colors
