"""Single-stroke lettering for labels, so no font file is needed."""

from __future__ import annotations

import unicodedata

Stroke = list[tuple[float, float]]

LETTER_GAP = 2.0
SPACE_WIDTH = 2.5

# Each pair of digits is an x, y point on a grid that is 4 wide and 6 tall. Strokes are
# separated by semicolons, and a stroke with one point is a dot.
_GLYPHS = {
    "A": "00 26 40;12 32",
    "B": "00 06 36 45 44 33 03;33 42 41 30 00",
    "C": "45 36 16 05 01 10 30 41",
    "D": "00 06 26 44 42 20 00",
    "E": "46 06 00 40;03 33",
    "F": "46 06 00;03 33",
    "G": "45 36 16 05 01 10 30 41 43 23",
    "H": "00 06;40 46;03 43",
    "I": "00 06",
    "J": "01 10 20 31 36",
    "K": "00 06;46 03 40",
    "L": "06 00 40",
    "M": "00 06 23 46 40",
    "N": "00 06 40 46",
    "O": "10 30 41 45 36 16 05 01 10",
    "P": "00 06 36 45 44 33 03",
    "Q": "10 30 41 45 36 16 05 01 10;22 40",
    "R": "00 06 36 45 44 33 03;23 40",
    "S": "45 36 16 05 04 13 33 42 41 30 10 01",
    "T": "06 46;26 20",
    "U": "06 01 10 30 41 46",
    "V": "06 20 46",
    "W": "06 10 23 30 46",
    "X": "00 46;06 40",
    "Y": "06 23 46;23 20",
    "Z": "06 46 00 40",
    "0": "10 20 31 35 26 16 05 01 10",
    "1": "05 16 10",
    "2": "05 16 36 45 44 00 40",
    "3": "05 16 36 45 44 33 42 41 30 10 01;33 13",
    "4": "30 36 02 42",
    "5": "46 06 04 34 43 41 30 10 01",
    "6": "45 36 16 05 01 10 30 41 42 33 03",
    "7": "06 46 10",
    "8": "13 04 05 16 36 45 44 33 13 02 01 10 30 41 42 33",
    "9": "01 10 30 41 45 36 16 05 04 13 43",
    ".": "00",
    ",": "11 00",
    ":": "01;04",
    "-": "03 23",
    "+": "03 43;21 25",
    "/": "00 46",
    "'": "06 05",
    "(": "16 05 01 10",
    ")": "06 15 11 00",
    "·": "03",
    "°": "05 06 16 15 05",
    "©": "10 30 41 45 36 16 05 01 10;34 24 13 22 32",
}

# Combining marks, relative to the centre of the letter.
_MARKS: dict[str, list[Stroke]] = {
    "\u0300": [[(-1.0, 8.6), (0.5, 7.6)]],  # grave
    "\u0301": [[(1.0, 8.6), (-0.5, 7.6)]],  # acute
    "\u0302": [[(-1.0, 7.6), (0.0, 8.6), (1.0, 7.6)]],  # circumflex
    "\u0303": [[(-1.3, 7.7), (-0.5, 8.3), (0.5, 7.7), (1.3, 8.3)]],  # tilde
    "\u0306": [[(-1.2, 8.6), (-0.6, 7.7), (0.6, 7.7), (1.2, 8.6)]],  # breve
    "\u0307": [[(0.0, 8.0)]],  # dot above
    "\u0308": [[(-1.0, 8.0)], [(1.0, 8.0)]],  # diaeresis
    "\u030a": [[(-0.6, 7.7), (0.6, 7.7), (0.6, 8.7), (-0.6, 8.7), (-0.6, 7.7)]],  # ring
    "\u030c": [[(-1.0, 8.6), (0.0, 7.6), (1.0, 8.6)]],  # caron
    "\u0327": [[(0.0, 0.0), (0.0, -1.0), (-0.8, -1.8)]],  # cedilla
}

_REPLACEMENTS = str.maketrans({"ß": "SS", "–": "-", "—": "-", "’": "'", "º": "°"})


def text_strokes(text: str) -> list[Stroke]:
    """Return the strokes of a single line of text in font units, in capitals."""
    strokes: list[Stroke] = []
    cursor = 0.0
    centre = 0.0
    # NFD, not NFKD: compatibility forms would turn signs such as the degree sign into letters.
    for char in unicodedata.normalize("NFD", text.strip().translate(_REPLACEMENTS).upper()):
        if char.isspace():
            cursor += SPACE_WIDTH
            continue
        if char in _MARKS and strokes:
            strokes.extend([(centre + x, y) for x, y in mark] for mark in _MARKS[char])
            continue
        glyph = _GLYPHS.get(char)
        if glyph is None:
            raise ValueError(f"Unsupported character {char!r} in label {text!r}.")
        letter = [
            [(float(point[0]), float(point[1])) for point in stroke.split()]
            for stroke in glyph.split(";")
        ]
        width = max(x for stroke in letter for x, _ in stroke)
        strokes.extend([(cursor + x, y) for x, y in stroke] for stroke in letter)
        centre = cursor + width / 2.0
        cursor += width + LETTER_GAP
    if not strokes:
        raise ValueError("The label is empty.")
    return strokes
