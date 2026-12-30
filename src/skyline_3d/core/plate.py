"""Base plate outline, frame, label and wall mount."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import numpy as np
from manifold3d import Manifold
from shapely import affinity, prepare, set_precision, union_all
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box

from skyline_3d.core.geometry import GRID_MM, extract_polygonal
from skyline_3d.core.lettering import Stroke, text_strokes

SHAPES = ("square", "circle", "octagon")
# A named shape, or the outline of an area in plate coordinates.
Shape = str | Polygon

FRAME_RISE_MM = 2.0
FRAME_MIN_MM = 2.0
FRAME_MAX_MM = 30.0
# The frame reaches this far into the plate in single-solid output, so both fuse cleanly. It
# must exceed _CLIP_INSET_MM, or buildings at the edge touch the frame at single points.
FRAME_OVERLAP_MM = 0.05

LABEL_RISE_MM = 0.4
LABEL_MARGIN_MM = 0.5
# Distance between text and the cut to the next tile.
CUT_MARGIN_MM = 1.0
LABEL_MAX_HEIGHT_MM = 6.0
LABEL_MIN_HEIGHT_MM = 2.0
# Height of the second line and of the space above it, relative to the first line.
SUBLABEL_SIZE = 0.6
LINE_GAP = 0.35
BAR_MAX_SHARE = 0.3
BAR_MIN_MM = 4.0

# Keyhole for a screw with a head of up to 8 mm and a shank of up to 4 mm.
KEYHOLE_HEAD_RADIUS_MM = 4.25
KEYHOLE_SHANK_RADIUS_MM = 2.25
KEYHOLE_TRAVEL_MM = 9.0
KEYHOLE_LIP_MM = 1.2
KEYHOLE_DEPTH_MM = 3.4
KEYHOLE_MARGIN_MM = 3.0
WALL_MOUNT_MIN_BASE_MM = 5.0
WALL_MOUNT_MIN_WIDTH_MM = 60.0

BACK_TEXT_DEPTH_MM = 0.4
# Water is cut up to 0.6 mm deep from above, so this leaves at least 0.5 mm in between.
BACK_TEXT_MIN_BASE_MM = 1.5
BACK_TEXT_MIN_HEIGHT_MM = 2.0
BACK_TEXT_MAX_HEIGHT_MM = 5.0

# Curved and slanted plate edges do not lie on the overlay grid, so the city stays this far
# inside them. Otherwise clipped walls would be almost, but not exactly, flush with the plate.
_CLIP_INSET_MM = 0.02


@dataclass(frozen=True, slots=True)
class PlateStyle:
    """Optional finishing of the base plate."""

    frame_mm: float = 0.0
    label: str | None = None
    wall_mount: bool = False
    back_text: tuple[str, ...] = ()
    sublabel: str | None = None
    # Direction of north in degrees clockwise from up, for an arrow on the upper strip.
    north_deg: float | None = None
    # Print millimeters per meter, for a scale bar on the upper strip.
    bar_mm_per_m: float | None = None
    # Columns and rows that the finished model is cut into. Text avoids the cuts.
    tile_grid: tuple[int, int] = (1, 1)

    @property
    def has_text(self) -> bool:
        """Whether anything is written on the frame."""
        marks = (self.label, self.sublabel, self.north_deg, self.bar_mm_per_m)
        return any(mark is not None for mark in marks)


def plate_outline(shape: Shape, width_mm: float) -> Polygon:
    """Return the plate outline inside the square from the origin to width_mm."""
    if isinstance(shape, Polygon):
        return shape
    if shape not in SHAPES:
        raise ValueError(f"Invalid shape {shape!r}: expected one of {', '.join(SHAPES)}.")
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        raise ValueError(f"Invalid width_mm {width_mm!r}: expected finite value > 0.")
    if shape == "square":
        return box(0.0, 0.0, width_mm, width_mm)
    half = width_mm / 2.0
    if shape == "circle":
        return set_precision(Point(half, half).buffer(half, quad_segs=48), GRID_MM)
    cut = width_mm * (1.0 - math.sqrt(0.5))
    far = width_mm - cut
    octagon = Polygon(
        [
            (cut, 0.0),
            (far, 0.0),
            (width_mm, cut),
            (width_mm, far),
            (far, width_mm),
            (cut, width_mm),
            (0.0, far),
            (0.0, cut),
        ]
    )
    return set_precision(octagon, GRID_MM)


def tile_cuts(low: float, high: float, count: int, shift: float = 0.0) -> list[float]:
    """Return the positions that cut a length into equal tiles."""
    return [low + (high - low) * index / count + shift for index in range(1, count)]


def solid_area(shape: Shape, width_mm: float, frame_mm: float) -> Polygon:
    """Return the area of the finished model where the base has its full thickness."""
    outline = plate_outline(shape, width_mm)
    west, south = outline.bounds[:2] if isinstance(shape, Polygon) else (0.0, 0.0)
    if frame_mm > 0.0:
        outline = outline.buffer(frame_mm - _chamfer_mm(frame_mm))
    return affinity.translate(outline, frame_mm - west, frame_mm - south)


def city_area(shape: Shape, width_mm: float) -> Polygon:
    """Return the area that city geometry is clipped to."""
    outline = plate_outline(shape, width_mm)
    if shape == "square":
        return outline
    return set_precision(outline.buffer(-_CLIP_INSET_MM, join_style="mitre"), GRID_MM)


def route_area(shape: Shape, width_mm: float) -> Polygon:
    """Return the area of a route in a single solid.

    On a curved plate it ends halfway into the rim outside the city area. Ending on the same line
    as the water below it would pinch the solid there.
    """
    area = city_area(shape, width_mm)
    return area if shape == "square" else area.buffer(_CLIP_INSET_MM / 2.0, join_style="mitre")


def validate_plate_style(style: PlateStyle, *, width_mm: float, base_mm: float) -> None:
    """Reject options that cannot produce a printable plate."""
    if not math.isfinite(base_mm) or base_mm <= 0.0:
        raise ValueError(f"Invalid base_mm {base_mm!r}: expected finite value > 0.")
    frame = style.frame_mm
    if frame != 0.0 and not (math.isfinite(frame) and FRAME_MIN_MM <= frame <= FRAME_MAX_MM):
        raise ValueError(
            f"Invalid frame width {frame!r}: expected {FRAME_MIN_MM:g} to {FRAME_MAX_MM:g} mm."
        )
    if style.label is not None and frame == 0.0:
        raise ValueError("A label is placed on the frame. Add --frame to use --label.")
    if style.has_text and frame == 0.0:
        raise ValueError("Add --frame to use --north-arrow, --scale-bar or --sublabel.")
    if style.sublabel is not None and style.label is None:
        raise ValueError("A second line needs a first one. Add --label to use --sublabel.")
    if style.wall_mount and base_mm < WALL_MOUNT_MIN_BASE_MM:
        raise ValueError(
            f"A wall mount needs a base of at least {WALL_MOUNT_MIN_BASE_MM:g} mm. "
            "Increase --base-mm."
        )
    if style.back_text and base_mm < BACK_TEXT_MIN_BASE_MM:
        raise ValueError(
            f"An engraved credit needs a base of at least {BACK_TEXT_MIN_BASE_MM:g} mm. "
            "Increase --base-mm."
        )
    if style.wall_mount and width_mm < WALL_MOUNT_MIN_WIDTH_MM:
        raise ValueError(
            f"A wall mount needs a width of at least {WALL_MOUNT_MIN_WIDTH_MM:g} mm. "
            "Increase --width-mm."
        )


def _chamfer_mm(frame_mm: float) -> float:
    return min(1.0, frame_mm / 4.0)


def build_frame_body(outline: Polygon, *, frame_mm: float, base_mm: float) -> Manifold:
    """Return the full framed block of a convex plate, chamfered at 45 degrees.

    The city is cut out of it later.
    """
    top = base_mm + FRAME_RISE_MM
    chamfer = min(_chamfer_mm(frame_mm), top / 4.0)
    rings = []
    for offset, z in (
        (frame_mm - chamfer, 0.0),
        (frame_mm, chamfer),
        (frame_mm, top - chamfer),
        (frame_mm - chamfer, top),
    ):
        xy = np.asarray(outline.buffer(offset, join_style="mitre").exterior.coords[:-1])
        rings.append(np.column_stack([xy, np.full(len(xy), z)]))
    # Every named shape is convex, so the hull of the four rings is exactly the framed block.
    return Manifold.hull_points(np.vstack(rings))


@dataclass(frozen=True, slots=True)
class _Strip:
    """The flat top of the frame along the lower or upper side of a named shape."""

    shape: str
    width_mm: float
    flat_mm: float
    upper: bool = False

    @property
    def length_mm(self) -> float:
        if self.shape == "circle":
            return (self.width_mm + self.flat_mm) / 2.0 * math.pi / 2.0
        if self.shape == "octagon":
            return self.width_mm * (math.sqrt(2.0) - 1.0)
        return self.width_mm

    @property
    def text_mm(self) -> float:
        """Height that is left for text."""
        return self.flat_mm - 2.0 * LABEL_MARGIN_MM

    def place(self, along: float, up: float) -> tuple[float, float]:
        """Return the plate position of a point measured from the middle of the strip."""
        half = self.width_mm / 2.0
        if self.shape != "circle":
            middle = self.width_mm + self.flat_mm / 2.0 if self.upper else -self.flat_mm / 2.0
            return half + along, middle + up
        radius = half + self.flat_mm / 2.0
        side = 1.0 if self.upper else -1.0
        angle = side * (math.pi / 2.0 - along / radius)
        r = radius + side * up
        return half + r * math.cos(angle), half + r * math.sin(angle)


def _tile_of_text(
    draw: Callable[[float], list[Stroke]],
    *,
    length_mm: float,
    strip: _Strip,
    pen: float,
    style: PlateStyle,
) -> float | None:
    """Return how far text moves along the strip to stay on one tile, or None if it cannot.

    The text stays in the middle if it can. Otherwise it goes to the middle of the free stretch
    that is closest, on the left if two are equally close.
    """
    low, high = -style.frame_mm, strip.width_mm + style.frame_mm
    cuts = [np.asarray(tile_cuts(low, high, count)) for count in style.tile_grid]

    def fits(offset: float) -> bool:
        points = np.vstack([np.asarray(stroke) for stroke in draw(offset)])
        reach = pen / 2.0 + CUT_MARGIN_MM
        before, after = points.min(axis=0) - reach, points.max(axis=0) + reach
        return not any(
            np.any((lines > before[axis]) & (lines < after[axis]))
            for axis, lines in enumerate(cuts)
        )

    if fits(0.0):
        return 0.0
    room = max(strip.length_mm - length_mm, 0.0) / 2.0
    runs: list[list[float]] = [[]]
    for offset in np.linspace(-room, room, 121).tolist():
        if fits(offset):
            runs[-1].append(offset)
        elif runs[-1]:
            runs.append([])
    middles = [(run[0] + run[-1]) / 2.0 for run in runs if run]
    return min(middles, key=lambda middle: (round(abs(middle), 3), middle), default=None)


def _line_layout(text: str, height: float) -> tuple[list[Stroke], float, float]:
    """Return centered strokes in millimeters, their pen width and their total length."""
    strokes = text_strokes(text)
    points = np.vstack([np.asarray(stroke) for stroke in strokes])
    (x0, y0), (x1, y1) = points.min(axis=0), points.max(axis=0)
    # Font units: capitals are 6 units tall and strokes are 1 unit thick.
    scale = height / (max(y1 - y0, 6.0) + 1.0)
    # Accents share the strip height, so keep the pen printable when they shrink the letters.
    pen = max(scale, 0.45)
    centered = [
        [((x - (x0 + x1) / 2.0) * scale, (y - (y0 + y1) / 2.0) * scale) for x, y in stroke]
        for stroke in strokes
    ]
    return centered, pen, float(x1 - x0) * scale + pen


def _draw(strokes: list[Stroke], pen: float) -> list[Polygon]:
    return [
        (Point(stroke[0]) if len(stroke) == 1 else LineString(stroke)).buffer(
            pen / 2.0, quad_segs=4
        )
        for stroke in strokes
    ]


def _join_letters(parts: list[Polygon]) -> Polygon | MultiPolygon:
    merged = parts[0]
    for part in parts[1:]:
        merged = merged.union(part, grid_size=GRID_MM)
    # Close hairline gaps between neighbouring letters so that none touch at a single point.
    closed = merged.buffer(0.03).buffer(-0.03)
    geometry = extract_polygonal(set_precision(closed, GRID_MM))
    if geometry is None:
        raise ValueError("The label has no printable characters.")
    return geometry


def label_geometry(
    style: PlateStyle, *, shape: str, width_mm: float
) -> tuple[Polygon | MultiPolygon, bool]:
    """Lay one or two lines of text out on the lower strip, and tell if they are on one tile."""
    text, sublabel = style.label or "", style.sublabel
    strip = _Strip(shape, width_mm, style.frame_mm - _chamfer_mm(style.frame_mm))
    if strip.text_mm < LABEL_MIN_HEIGHT_MM:
        raise ValueError("The frame is too narrow for a label. Use --frame 5 or more.")
    lines = [(text, min(strip.text_mm, LABEL_MAX_HEIGHT_MM), 0.0)]
    if sublabel is not None:
        first = min(strip.text_mm / (1.0 + LINE_GAP + SUBLABEL_SIZE), LABEL_MAX_HEIGHT_MM)
        second = first * SUBLABEL_SIZE
        if second < LABEL_MIN_HEIGHT_MM:
            raise ValueError("The frame is too narrow for two lines. Use --frame 9 or more.")
        total = first * (1.0 + LINE_GAP + SUBLABEL_SIZE)
        lines = [
            (text, first, (total - first) / 2.0),
            (sublabel, second, (second - total) / 2.0),
        ]
    layouts = []
    for line, height, up in lines:
        strokes, pen, length = _line_layout(line, height)
        if length > strip.length_mm:
            raise ValueError(
                f"The label needs {length:.0f} mm but only {strip.length_mm:.0f} mm is available. "
                "Shorten the text or increase --width-mm."
            )
        layouts.append((strokes, pen, length, up))

    def place(strokes: list[Stroke], up: float, offset: float) -> list[Stroke]:
        return [[strip.place(x + offset, y + up) for x, y in stroke] for stroke in strokes]

    offset = _tile_of_text(
        lambda offset: [s for strokes, _, _, up in layouts for s in place(strokes, up, offset)],
        length_mm=max(length for _, _, length, _ in layouts),
        strip=strip,
        pen=max(pen for _, pen, _, _ in layouts),
        style=style,
    )
    parts: list[Polygon] = []
    for strokes, pen, _, up in layouts:
        parts += _draw(place(strokes, up, offset or 0.0), pen)
    return _join_letters(parts), offset is not None


def foot_label_geometry(text: str, *, width_mm: float, depth_mm: float) -> Polygon | MultiPolygon:
    """Lay one line of text out on the foot in front of a skyline."""
    height = min(depth_mm - 2.0 * LABEL_MARGIN_MM, LABEL_MAX_HEIGHT_MM)
    if height < LABEL_MIN_HEIGHT_MM:
        raise ValueError("The foot is too narrow for a label. Use --depth-mm 3 or more.")
    strokes, pen, length = _line_layout(text, height)
    room = width_mm - 2.0 * LABEL_MARGIN_MM
    if length > room:
        raise ValueError(
            f"The label needs {length:.0f} mm but only {room:.0f} mm is available. "
            "Shorten the text or increase --width-mm."
        )
    x0, y0 = width_mm / 2.0, depth_mm / 2.0
    return _join_letters(_draw([[(x0 + x, y0 + y) for x, y in s] for s in strokes], pen))


def _bar_lengths_m(longest_m: float) -> list[tuple[float, str]]:
    """Return round lengths up to a limit with their text, longest first."""
    lengths = []
    for power in range(5, -1, -1):
        for digit in (5, 2, 1):
            meters = digit * 10**power
            if meters <= longest_m:
                text = f"{meters} m" if meters < 1000 else f"{meters // 1000} km"
                lengths.append((float(meters), text))
    return lengths


def marks_geometry(
    style: PlateStyle, *, shape: str, width_mm: float
) -> tuple[Polygon | MultiPolygon, bool]:
    """Lay the north arrow and the scale bar out on the upper strip of the frame.

    Also tell if they are on one tile. A shorter bar is used if the longest one is not.
    """
    strip = _Strip(shape, width_mm, style.frame_mm - _chamfer_mm(style.frame_mm), upper=True)
    height = min(strip.text_mm, LABEL_MAX_HEIGHT_MM)
    if height < LABEL_MIN_HEIGHT_MM:
        raise ValueError(
            "The frame is too narrow for a north arrow or a scale bar. Use --frame 5 or more."
        )
    unit = height / 7.0
    pen = max(unit, 0.45)
    # The letter N, a gap and the arrow, which needs a circle to turn in.
    arrow_mm = 0.0 if style.north_deg is None else 13.0 * unit
    gap = 6.0 * unit if style.north_deg is not None and style.bar_mm_per_m is not None else 0.0

    def draw(
        offset: float, bar_mm: float, caption: list[Stroke], caption_mm: float
    ) -> list[Stroke]:
        cursor = offset - total_mm(bar_mm, caption_mm) / 2.0
        strokes: list[Stroke] = []
        if style.north_deg is not None:
            letter, _, letter_mm = _line_layout("N", height)
            middle = cursor + letter_mm / 2.0
            strokes += [[strip.place(middle + x, y) for x, y in stroke] for stroke in letter]
            # The arrow is not bent along the strip, so it points exactly north.
            x0, y0 = strip.place(cursor + arrow_mm - 3.5 * unit, 0.0)
            turn = math.radians(style.north_deg)
            for stroke in ([(0.0, -3.0), (0.0, 3.0)], [(-2.0, 0.8), (0.0, 3.0), (2.0, 0.8)]):
                strokes.append(
                    [
                        (
                            x0 + (x * math.cos(turn) + y * math.sin(turn)) * unit,
                            y0 + (y * math.cos(turn) - x * math.sin(turn)) * unit,
                        )
                        for x, y in stroke
                    ]
                )
            cursor += arrow_mm + gap
        if caption:
            left, right = cursor + pen / 2.0, cursor + pen / 2.0 + bar_mm
            # Short pieces follow the curve of a round frame.
            strokes.append([strip.place(float(x), 0.0) for x in np.linspace(left, right, 33)])
            for x in (left, right):
                strokes.append([strip.place(x, -2.0 * unit), strip.place(x, 2.0 * unit)])
            middle = right + pen / 2.0 + 3.0 * unit + (caption_mm - 3.0 * unit) / 2.0
            strokes += [[strip.place(middle + x, y) for x, y in stroke] for stroke in caption]
        return strokes

    def total_mm(bar_mm: float, caption_mm: float) -> float:
        return arrow_mm + gap + bar_mm + (pen if bar_mm else 0.0) + caption_mm

    choices: list[tuple[float, list[Stroke], float]] = [(0.0, [], 0.0)]
    if style.bar_mm_per_m is not None:
        choices = []
        for meters, text in _bar_lengths_m(width_mm * BAR_MAX_SHARE / style.bar_mm_per_m):
            caption, _, length = _line_layout(text, height)
            choice = (meters * style.bar_mm_per_m, caption, length + 3.0 * unit)
            if choice[0] >= BAR_MIN_MM and total_mm(choice[0], choice[2]) <= strip.length_mm:
                choices.append(choice)
        if not choices:
            raise ValueError("There is no room for a scale bar. Increase --width-mm.")
    for choice in choices:
        offset = _tile_of_text(
            partial(draw, bar_mm=choice[0], caption=choice[1], caption_mm=choice[2]),
            length_mm=total_mm(choice[0], choice[2]),
            strip=strip,
            pen=pen,
            style=style,
        )
        if offset is not None:
            return _join_letters(_draw(draw(offset, *choice), pen)), True
    return _join_letters(_draw(draw(0.0, *choices[0]), pen)), False


def frame_text(
    style: PlateStyle, *, shape: str, width_mm: float
) -> tuple[list[Polygon | MultiPolygon], bool]:
    """Return everything written on the frame, and whether a tile cut runs through any of it."""
    texts = []
    if style.label is not None:
        texts.append(label_geometry(style, shape=shape, width_mm=width_mm))
    if style.north_deg is not None or style.bar_mm_per_m is not None:
        texts.append(marks_geometry(style, shape=shape, width_mm=width_mm))
    return [geometry for geometry, _ in texts], not all(whole for _, whole in texts)


def _roomiest_place(room: Polygon, width: float, height: float) -> tuple[float, float] | None:
    """Return where a rectangle fits, as close to the centroid as possible."""
    west, south, east, north = room.bounds
    middle = room.centroid
    places = [
        (float(x), float(y))
        for x in np.linspace(west, east, 41)
        for y in np.linspace(south, north, 41)
    ]
    places.sort(key=lambda place: math.dist(place, (middle.x, middle.y)))
    prepare(room)
    for x, y in [(middle.x, middle.y), *places]:
        if room.contains(box(x - width / 2.0, y - height / 2.0, x + width / 2.0, y + height / 2.0)):
            return x, y
    return None


def back_text_geometry(
    lines: tuple[str, ...], width_mm: float, *, room: Polygon | MultiPolygon | None = None
) -> Polygon | MultiPolygon:
    """Lay out centered lines for the underside, readable when the model is turned over.

    With room, the text shrinks and moves until it fits into that area.
    """
    if not lines:
        raise ValueError("Engraved credit requires at least one line of text.")
    layouts = []
    for line in lines:
        strokes = text_strokes(line)
        xs = [x for stroke in strokes for x, _ in stroke]
        layouts.append((strokes, (min(xs) + max(xs)) / 2.0, max(xs) - min(xs) + 1.0))
    # Every named shape contains the area below the keyhole at this width.
    scale = min(
        width_mm * 0.7 / max(length for _, _, length in layouts), BACK_TEXT_MAX_HEIGHT_MM / 7
    )
    center_x = center_y = width_mm / 2.0
    if room is not None:
        length, rows = max(length for _, _, length in layouts), 11.0 * (len(layouts) - 1) + 10.0
        place = None
        while place is None and scale * 7.0 >= BACK_TEXT_MIN_HEIGHT_MM:
            place = _roomiest_place(room, length * scale + 2.0, rows * scale + 2.0)
            if place is None:
                scale *= 0.92
        if place is not None:
            center_x, center_y = place
    if scale * 7.0 < BACK_TEXT_MIN_HEIGHT_MM:
        raise ValueError("The base is too small for the engraved credit. Increase --width-mm.")
    pen = max(scale, 0.45)
    shapes = []
    for row, (strokes, middle, _) in enumerate(layouts):
        up = center_y - (row - (len(layouts) - 1) / 2.0) * 11.0 * scale - 3.0 * scale
        for stroke in strokes:
            # Mirrored from left to right, because it is read from below.
            placed = [(center_x - (x - middle) * scale, up + y * scale) for x, y in stroke]
            line = Point(placed[0]) if len(placed) == 1 else LineString(placed)
            shapes.append(line.buffer(pen / 2.0, quad_segs=4))
    text = union_all(shapes, grid_size=GRID_MM).buffer(0.03).buffer(-0.03)
    geometry = extract_polygonal(set_precision(text, GRID_MM))
    if geometry is None:
        raise ValueError("The engraved credit has no printable characters.")
    return geometry


def keyhole_place(shape: Shape, width_mm: float) -> tuple[float, float]:
    """Return the upper end of the keyhole, where the screw rests."""
    if not isinstance(shape, Polygon):
        return width_mm / 2.0, width_mm * 0.88
    # The plate hangs straight when the screw is above its center of gravity.
    middle = shape.centroid
    lowest = middle.y + KEYHOLE_TRAVEL_MM
    prepare(shape)
    for top in np.arange(shape.bounds[3], lowest, -0.5).tolist():
        if shape.contains(keyhole_area((middle.x, top))):
            return middle.x, top
    raise ValueError("The area has no room for a wall mount above its center of gravity.")


def keyhole_area(place: tuple[float, float]) -> Polygon:
    """Return the area around a keyhole that has to stay solid."""
    x, top = place
    return LineString([(x, top - KEYHOLE_TRAVEL_MM), (x, top)]).buffer(
        KEYHOLE_HEAD_RADIUS_MM + KEYHOLE_MARGIN_MM
    )


def back_layout(
    style: PlateStyle, *, shape: Shape, width_mm: float
) -> tuple[tuple[float, float] | None, Polygon | MultiPolygon | None]:
    """Return the place of the keyhole and the engraved text on the underside."""
    keyhole = keyhole_place(shape, width_mm) if style.wall_mount else None
    if not style.back_text:
        return keyhole, None
    room = shape if isinstance(shape, Polygon) else None
    if room is not None and keyhole is not None:
        room = room.difference(keyhole_area(keyhole))
    return keyhole, back_text_geometry(style.back_text, width_mm, room=room)


def build_keyhole(place: tuple[float, float]) -> Manifold:
    """Return the cutter for a keyhole slot in the back of the plate."""
    x, top = place
    entry = top - KEYHOLE_TRAVEL_MM
    segments = 48
    # The entry hole is a hair wider than the cavity so that their walls do not coincide.
    hole = Manifold.cylinder(
        KEYHOLE_DEPTH_MM + 1.0, KEYHOLE_HEAD_RADIUS_MM + 0.05, -1.0, segments
    ).translate((x, entry, -1.0))

    def slot(radius: float, z: float, height: float) -> Manifold:
        ends = [
            Manifold.cylinder(height, radius, -1.0, segments).translate((x, y, z))
            for y in (entry, top)
        ]
        return Manifold.batch_hull(ends)

    shank = slot(KEYHOLE_SHANK_RADIUS_MM, -1.0, KEYHOLE_LIP_MM + 1.5)
    head = slot(KEYHOLE_HEAD_RADIUS_MM, KEYHOLE_LIP_MM, KEYHOLE_DEPTH_MM - KEYHOLE_LIP_MM)
    return hole + shank + head
