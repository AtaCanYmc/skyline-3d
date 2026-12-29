"""Base plate outline, frame, label and wall mount."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from manifold3d import Manifold
from shapely import set_precision, union_all
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box

from skyline_3d.core.geometry import GRID_MM, extract_polygonal
from skyline_3d.core.lettering import text_strokes

SHAPES = ("square", "circle", "octagon")

FRAME_RISE_MM = 2.0
FRAME_MIN_MM = 2.0
FRAME_MAX_MM = 30.0
# The frame reaches this far into the plate in single-solid output, so both fuse cleanly. It
# must exceed _CLIP_INSET_MM, or buildings at the edge touch the frame at single points.
FRAME_OVERLAP_MM = 0.05

LABEL_RISE_MM = 0.4
LABEL_MARGIN_MM = 0.5
LABEL_MAX_HEIGHT_MM = 6.0
LABEL_MIN_HEIGHT_MM = 2.0

# Keyhole for a screw with a head of up to 8 mm and a shank of up to 4 mm.
KEYHOLE_HEAD_RADIUS_MM = 4.25
KEYHOLE_SHANK_RADIUS_MM = 2.25
KEYHOLE_TRAVEL_MM = 9.0
KEYHOLE_LIP_MM = 1.2
KEYHOLE_DEPTH_MM = 3.4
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


def plate_outline(shape: str, width_mm: float) -> Polygon:
    """Return the plate outline inside the square from the origin to width_mm."""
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


def city_area(shape: str, width_mm: float) -> Polygon:
    """Return the area that city geometry is clipped to."""
    outline = plate_outline(shape, width_mm)
    if shape == "square":
        return outline
    return set_precision(outline.buffer(-_CLIP_INSET_MM, join_style="mitre"), GRID_MM)


def route_area(shape: str, width_mm: float) -> Polygon:
    """Return the area of a route in a single solid.

    On a curved plate it ends halfway into the rim outside the city area. Ending on the same line
    as the water below it would pinch the solid there.
    """
    area = city_area(shape, width_mm)
    return area if shape == "square" else area.buffer(_CLIP_INSET_MM / 2.0, join_style="mitre")


def validate_plate_style(style: PlateStyle, *, width_mm: float, base_mm: float) -> None:
    """Reject options that cannot produce a printable plate."""
    frame = style.frame_mm
    if frame != 0.0 and not (math.isfinite(frame) and FRAME_MIN_MM <= frame <= FRAME_MAX_MM):
        raise ValueError(
            f"Invalid frame width {frame!r}: expected {FRAME_MIN_MM:g} to {FRAME_MAX_MM:g} mm."
        )
    if style.label is not None and frame == 0.0:
        raise ValueError("A label is placed on the frame. Add --frame to use --label.")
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
    """Return the full framed block, chamfered at 45 degrees, before the city is cut out."""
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
    # Every plate shape is convex, so the hull of the four rings is exactly the framed block.
    return Manifold.hull_points(np.vstack(rings))


def label_geometry(
    text: str, *, shape: str, width_mm: float, frame_mm: float
) -> Polygon | MultiPolygon:
    """Lay the text out on the lower strip of the frame."""
    flat = frame_mm - _chamfer_mm(frame_mm)
    height = min(flat - 2.0 * LABEL_MARGIN_MM, LABEL_MAX_HEIGHT_MM)
    if height < LABEL_MIN_HEIGHT_MM:
        raise ValueError("The frame is too narrow for a label. Use --frame 5 or more.")

    strokes = text_strokes(text)
    points = np.vstack([np.asarray(stroke) for stroke in strokes])
    (x0, y0), (x1, y1) = points.min(axis=0), points.max(axis=0)
    # Font units: capitals are 6 units tall and strokes are 1 unit thick.
    scale = height / (max(y1 - y0, 6.0) + 1.0)
    # Accents share the strip height, so keep the pen printable when they shrink the letters.
    pen = max(scale, 0.45)
    length = (x1 - x0) * scale + pen

    half = width_mm / 2.0
    radius = half + flat / 2.0
    if shape == "circle":
        available = radius * math.pi / 2.0
    elif shape == "octagon":
        available = width_mm * (math.sqrt(2.0) - 1.0)
    else:
        available = width_mm
    if length > available:
        raise ValueError(
            f"The label needs {length:.0f} mm but only {available:.0f} mm is available. "
            "Shorten the text or increase --width-mm."
        )

    def place(x: float, y: float) -> tuple[float, float]:
        along = (x - (x0 + x1) / 2.0) * scale
        up = (y - (y0 + y1) / 2.0) * scale
        if shape != "circle":
            return half + along, up - flat / 2.0
        angle = -math.pi / 2.0 + along / radius
        r = radius - up
        return half + r * math.cos(angle), half + r * math.sin(angle)

    parts = []
    for stroke in strokes:
        placed = [place(x, y) for x, y in stroke]
        line = Point(placed[0]) if len(placed) == 1 else LineString(placed)
        parts.append(line.buffer(pen / 2.0, quad_segs=4))
    merged = parts[0]
    for part in parts[1:]:
        merged = merged.union(part, grid_size=GRID_MM)
    # Close hairline gaps between neighbouring letters so that none touch at a single point.
    closed = merged.buffer(0.03).buffer(-0.03)
    geometry = extract_polygonal(set_precision(closed, GRID_MM))
    if geometry is None:
        raise ValueError("The label has no printable characters.")
    return geometry


def back_text_geometry(lines: tuple[str, ...], width_mm: float) -> Polygon | MultiPolygon:
    """Lay out centered lines for the underside, readable when the model is turned over."""
    if not lines:
        raise ValueError("Engraved credit requires at least one line of text.")
    layouts = []
    for line in lines:
        strokes = text_strokes(line)
        xs = [x for stroke in strokes for x, _ in stroke]
        layouts.append((strokes, (min(xs) + max(xs)) / 2.0, max(xs) - min(xs) + 1.0))
    # Every plate shape contains the area below the keyhole at this width.
    scale = min(
        width_mm * 0.7 / max(length for _, _, length in layouts), BACK_TEXT_MAX_HEIGHT_MM / 7
    )
    if scale * 7.0 < BACK_TEXT_MIN_HEIGHT_MM:
        raise ValueError("The base is too small for the engraved credit. Increase --width-mm.")
    pen = max(scale, 0.45)
    shapes = []
    for row, (strokes, middle, _) in enumerate(layouts):
        up = width_mm / 2.0 - (row - (len(layouts) - 1) / 2.0) * 11.0 * scale - 3.0 * scale
        for stroke in strokes:
            # Mirrored from left to right, because it is read from below.
            placed = [(width_mm / 2.0 - (x - middle) * scale, up + y * scale) for x, y in stroke]
            line = Point(placed[0]) if len(placed) == 1 else LineString(placed)
            shapes.append(line.buffer(pen / 2.0, quad_segs=4))
    text = union_all(shapes, grid_size=GRID_MM).buffer(0.03).buffer(-0.03)
    geometry = extract_polygonal(set_precision(text, GRID_MM))
    if geometry is None:
        raise ValueError("The engraved credit has no printable characters.")
    return geometry


def build_keyhole(width_mm: float) -> Manifold:
    """Return the cutter for a keyhole slot in the back of the plate, near the top edge."""
    x = width_mm / 2.0
    top = width_mm * 0.88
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
