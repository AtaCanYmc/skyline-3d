"""Shaded PNG picture of a finished model, drawn with numpy alone."""

from __future__ import annotations

import math
import struct
import zlib
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import trimesh

IMAGE_SIZE = (1600, 1200)
BACKGROUND = "#0F4A58"
# Drawn larger and averaged down, which smooths the edges.
_SUPERSAMPLE = 2
_MARGIN = 0.92
_HEIGHT_CELLS = 1024
_SHADOW_STEPS = 48
_CHUNK = 4_000_000
_LIGHT = np.array([-0.18, -0.72, 0.62]) / math.sqrt(0.18**2 + 0.72**2 + 0.62**2)


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    """Convert #RRGGBB to numbers from 0 to 1."""
    red, green, blue = (int(color[i : i + 2], 16) / 255.0 for i in (1, 3, 5))
    return red, green, blue


def view_angles(extents: np.ndarray) -> tuple[float, float]:
    """Return yaw and pitch that suit a plate, or a skyline that stands upright."""
    upright = min(extents[:2]) < 0.3 * max(extents[:2])
    return (-0.35, 0.25) if upright else (-0.5, 0.65)


def _chunks(sizes: np.ndarray) -> Iterator[slice]:
    """Split items into runs whose sizes add up to about one chunk."""
    groups = np.cumsum(sizes) // _CHUNK
    edges = np.flatnonzero(np.diff(groups)) + 1
    for start, stop in zip([0, *edges], [*edges, len(sizes)], strict=True):
        yield slice(int(start), int(stop))


def _expand(first: np.ndarray, count: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """List every integer of many ranges, with the index of the range it belongs to."""
    owner = np.repeat(np.arange(len(count)), count)
    offset = np.arange(len(owner)) - np.repeat(np.cumsum(count) - count, count)
    return owner, first[owner] + offset


def rasterize(
    corners: np.ndarray, nearness: np.ndarray, width: int, height: int
) -> tuple[np.ndarray, np.ndarray]:
    """Return the nearest triangle (or -1) and its nearness for every pixel.

    Corners are pixel positions with the shape (n, 3, 2). Nearness must be linear on the screen.
    """
    owner_buffer = np.full(width * height, -1, dtype=np.int64)
    near_buffer = np.full(width * height, -np.inf)
    x, y = corners[..., 0], corners[..., 1]
    edge1, edge2 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    twice_area = edge1[:, 0] * edge2[:, 1] - edge1[:, 1] * edge2[:, 0]
    near1, near2 = nearness[:, 1] - nearness[:, 0], nearness[:, 2] - nearness[:, 0]
    safe = np.where(np.abs(twice_area) < 1e-9, np.inf, twice_area)
    slope_x = (near1 * edge2[:, 1] - near2 * edge1[:, 1]) / safe
    slope_y = (near2 * edge1[:, 0] - near1 * edge2[:, 0]) / safe

    first = np.clip(np.ceil(y.min(axis=1) - 0.5), 0, height).astype(np.int64)
    last = np.clip(np.ceil(y.max(axis=1) - 0.5), 0, height).astype(np.int64)
    rows = np.where(np.isfinite(safe), last - first, 0)
    for part in _chunks(rows):
        triangle, row = _expand(first[part], rows[part])
        triangle += part.start
        line = row + 0.5
        left, right = np.full(len(row), np.inf), np.full(len(row), -np.inf)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            ya, yb = y[triangle, a], y[triangle, b]
            hit = (ya <= line) != (yb <= line)
            rise = np.where(hit, yb - ya, 1.0)
            cross = x[triangle, a] + (line - ya) / rise * (x[triangle, b] - x[triangle, a])
            left = np.where(hit, np.minimum(left, cross), left)
            right = np.where(hit, np.maximum(right, cross), right)
        found = np.isfinite(left)
        triangle, row, left, right = triangle[found], row[found], left[found], right[found]
        start = np.clip(np.ceil(left - 0.5), 0, width).astype(np.int64)
        stop = np.clip(np.ceil(right - 0.5), 0, width).astype(np.int64)
        for spans in _chunks(stop - start):
            span, column = _expand(start[spans], (stop - start)[spans])
            span += spans.start
            owner = triangle[span]
            near = (
                nearness[owner, 0]
                + (column + 0.5 - x[owner, 0]) * slope_x[owner]
                + (row[span] + 0.5 - y[owner, 0]) * slope_y[owner]
            )
            pixel = row[span] * width + column
            np.maximum.at(near_buffer, pixel, near)
            wins = near == near_buffer[pixel]
            owner_buffer[pixel[wins]] = owner[wins]
    return owner_buffer, near_buffer


def _shade(
    points: np.ndarray, normals: np.ndarray, heights: np.ndarray, cell_mm: float, size_mm: float
) -> np.ndarray:
    """Return the brightness of surface points, with shadows from a top-down height map."""

    def height_at(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        column = np.floor(x / cell_mm).astype(np.int64)
        row = np.floor(y / cell_mm).astype(np.int64)
        inside = (column >= 0) & (row >= 0) & (column < _HEIGHT_CELLS) & (row < _HEIGHT_CELLS)
        return np.where(inside, heights[row * inside, column * inside], -np.inf)

    start = points + normals * (size_mm / 1000.0)
    lit = np.ones(len(points))
    for step in range(1, _SHADOW_STEPS + 1):
        probe = start + _LIGHT * (step * size_mm / 350.0)
        cover = np.clip((height_at(probe[:, 0], probe[:, 1]) - probe[:, 2]) / 0.25, 0.0, 1.0)
        lit = np.minimum(lit, 1.0 - cover)
    crowded = np.zeros(len(points))
    for step in range(8):
        angle = step * math.pi / 4.0
        x = start[:, 0] + math.cos(angle) * size_mm / 100.0
        y = start[:, 1] + math.sin(angle) * size_mm / 100.0
        crowded += np.clip((height_at(x, y) - start[:, 2]) / 3.0, 0.0, 1.0)
    direct = np.maximum(normals @ _LIGHT, 0.0) * lit
    return (0.5 + 0.12 * normals[:, 2]) * (1.0 - 0.055 * crowded) + 0.52 * direct


def render_image(layers: dict[str, trimesh.Trimesh], colors: dict[str, str]) -> np.ndarray:
    """Draw the layers in perspective and return an image of 8-bit RGB pixels."""
    if not layers:
        raise ValueError("Cannot render image for an empty model.")
    corners = np.concatenate([mesh.triangles for mesh in layers.values()])
    if len(corners) == 0:
        raise ValueError("Cannot render image for a model with no triangles.")
    tint = np.concatenate(
        [np.tile(hex_to_rgb(colors[name]), (len(m.faces), 1)) for name, m in layers.items()]
    )
    low, high = corners.min(axis=(0, 1)), corners.max(axis=(0, 1))
    corners = corners - [low[0], low[1], 0.0]
    extents = high - low
    size_mm = float(extents[:2].max())
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)

    yaw, pitch = view_angles(extents)
    right = np.array([math.cos(yaw), -math.sin(yaw), 0.0])
    forward = np.array(
        [math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), -math.sin(pitch)]
    )
    up = np.cross(right, forward)
    center = extents / 2.0
    camera = center - forward * 3.0 * float(np.linalg.norm(extents))

    facing = np.einsum("ij,ij->i", normals, camera - corners[:, 0]) > 0.0
    if not facing.any():
        raise ValueError("Model has no visible front-facing triangles.")
    corners, tint, normals = corners[facing], tint[facing], normals[facing]
    relative = corners - camera
    distance = relative @ forward
    flat = np.stack([relative @ right, -(relative @ up)], axis=-1) / distance[..., None]

    width, height = (side * _SUPERSAMPLE for side in IMAGE_SIZE)
    left_top, right_bottom = flat.min(axis=(0, 1)), flat.max(axis=(0, 1))
    zoom = _MARGIN * float(np.min([width, height] / (right_bottom - left_top)))
    shift = np.array([width, height]) / 2.0 - (left_top + right_bottom) / 2.0 * zoom
    owner, _ = rasterize(flat * zoom + shift, 1.0 / distance, width, height)

    cell_mm = size_mm / _HEIGHT_CELLS
    _, heights = rasterize(
        corners[..., :2] / cell_mm, corners[..., 2], _HEIGHT_CELLS, _HEIGHT_CELLS
    )
    heights = heights.reshape(_HEIGHT_CELLS, _HEIGHT_CELLS)

    image = np.tile(np.array(hex_to_rgb(BACKGROUND)), (width * height, 1))
    covered = np.flatnonzero(owner >= 0)
    for begin in range(0, len(covered), 500_000):
        pixel = covered[begin : begin + 500_000]
        triangle = owner[pixel]
        screen = np.column_stack([pixel % width, pixel // width]) + 0.5
        across, down = ((screen - shift) / zoom).T
        ray = forward + across[:, None] * right - down[:, None] * up
        normal = normals[triangle]
        reach = np.einsum("ij,ij->i", normal, corners[triangle, 0] - camera) / np.einsum(
            "ij,ij->i", normal, ray
        )
        points = camera + ray * reach[:, None]
        image[pixel] = tint[triangle] * _shade(points, normal, heights, cell_mm, size_mm)[:, None]

    blocks = np.clip(image, 0.0, 1.0).reshape(
        IMAGE_SIZE[1], _SUPERSAMPLE, IMAGE_SIZE[0], _SUPERSAMPLE, 3
    )
    return np.round(blocks.mean(axis=(1, 3)) * 255.0).astype(np.uint8)


def encode_png(image: np.ndarray) -> bytes:
    """Encode 8-bit RGB pixels as a PNG file."""
    height, width, _ = image.shape

    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    rows = image.reshape(height, width * 3)
    # Filter 2 stores the difference to the row above, which compresses far better.
    above = np.diff(rows, axis=0, prepend=np.zeros((1, width * 3), dtype=np.uint8))
    lines = np.column_stack([np.full(height, 2, dtype=np.uint8), above])
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", header),
            chunk(b"IDAT", zlib.compress(lines.tobytes(), 9)),
            chunk(b"IEND", b""),
        ]
    )


def render_preview_png(
    layers: dict[str, trimesh.Trimesh], out_path: Path, *, colors: dict[str, str]
) -> Path:
    """Write a picture of the model."""
    data = encode_png(render_image(layers, colors))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    return out_path
