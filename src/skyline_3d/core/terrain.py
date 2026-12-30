"""Ground elevation from Copernicus GLO-30, prepared as a surface in print millimeters."""

from __future__ import annotations

import hashlib
import http.client
import logging
import math
import struct
import tempfile
import urllib.error
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon

from skyline_3d.core.normalize import NormalizedBuilding
from skyline_3d.core.osm import DEFAULT_CACHE_DIR, USER_AGENT
from skyline_3d.core.projection import CityGrid, plate_bounds

logger = logging.getLogger(__name__)

TILE_URL = "https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
TERRAIN_CREDIT = (
    "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space "
    "GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"
)
TERRAIN_STYLES = ("smooth", "steps")
# Share of a step that keeps the ground away from the levels.
STEP_MARGIN = 0.05

# Distance between elevation samples before smoothing, close to the source resolution.
SAMPLE_M = 30.0
# GLO-30 measures roofs and trees. Bumps narrower than this many samples are removed.
OPENING_SAMPLES = 5
# Extra samples around the plate keep the filters from bending the ground at its edge.
MARGIN_SAMPLES = 8
# Number of cells along each side of the printed surface.
GROUND_CELLS = 80
MIN_RELIEF_MM = 0.2
MIN_VISIBLE_WALL_MM = 1.0
# Water pieces closer together than this, such as a river below its bridges, share a level.
WATER_GROUP_MM = 3.0
# A missing tile is open sea when the land next to it is this low. Otherwise it is a data gap.
SEA_NEIGHBOUR_M = 30.0
_HEADER_BYTES = 32_768


class TerrainError(RuntimeError):
    """Raised when elevation data cannot be downloaded or read."""


@dataclass(frozen=True, slots=True)
class Ground:
    """Height above the plate at the nodes of a square grid, indexed as heights[row_y, col_x]."""

    heights: np.ndarray
    width_mm: float
    relief_m: float
    step_mm: float = 0.0

    @property
    def cell_mm(self) -> float:
        return self.width_mm / (self.heights.shape[0] - 1)

    @property
    def relief_mm(self) -> float:
        return float(self.heights.max())

    def at(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Return the surface height, on the same triangles that the mesh uses."""
        cells = self.heights.shape[0] - 1
        u = np.clip(np.asarray(x, dtype=float) / self.cell_mm, 0.0, cells)
        v = np.clip(np.asarray(y, dtype=float) / self.cell_mm, 0.0, cells)
        col = np.minimum(u.astype(int), cells - 1)
        row = np.minimum(v.astype(int), cells - 1)
        u, v = u - col, v - row
        h00, h10 = self.heights[row, col], self.heights[row, col + 1]
        h01, h11 = self.heights[row + 1, col], self.heights[row + 1, col + 1]
        # Cells are split along the diagonal from (0, 0) to (1, 1).
        height = np.where(
            u >= v,
            h00 + u * (h10 - h00) + v * (h11 - h10),
            h00 + v * (h01 - h00) + u * (h11 - h01),
        )
        if self.step_mm > 0.0:
            height = np.floor(height / self.step_mm + 1e-6) * self.step_mm
        return height

    def range_below(self, geom: Polygon | MultiPolygon) -> tuple[float, float]:
        """Return the lowest and highest ground below a footprint."""
        outline = shapely.get_coordinates(shapely.segmentize(geom, self.cell_mm / 2.0))
        west, south, east, north = geom.bounds
        axis = np.arange(self.heights.shape[0]) * self.cell_mm
        xs = axis[(axis >= west) & (axis <= east)]
        ys = axis[(axis >= south) & (axis <= north)]
        grid_x, grid_y = (a.ravel() for a in np.meshgrid(xs, ys))
        inside = shapely.contains_xy(geom, grid_x, grid_y)
        heights = self.at(
            np.concatenate([outline[:, 0], grid_x[inside]]),
            np.concatenate([outline[:, 1], grid_y[inside]]),
        )
        return float(heights.min()), float(heights.max())


def _request(url: str, start: int, length: int, timeout: float) -> bytes | None:
    """Read a byte range, or return None if the file does not exist."""
    request = urllib.request.Request(
        url,
        headers={"Range": f"bytes={start}-{start + length - 1}", "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(length)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404):
            return None
        raise TerrainError(f"Elevation server error {exc.code}: {exc.reason}") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise TerrainError(f"Elevation download failed: {exc}") from exc


@dataclass(frozen=True, slots=True)
class _TileLayout:
    """The parts of a GeoTIFF header that are needed to read single blocks."""

    width: int
    height: int
    block: int
    offsets: tuple[int, ...]
    sizes: tuple[int, ...]
    lon_step: float
    lat_step: float
    west: float
    north: float


def parse_tile_header(header: bytes) -> _TileLayout:
    """Read the first image directory of a Copernicus Cloud Optimized GeoTIFF."""
    formats = {3: ("H", 2), 4: ("I", 4), 12: ("d", 8)}
    tags: dict[int, tuple] = {}
    try:
        if header[:4] != b"II*\x00":
            raise ValueError("not a little-endian TIFF")
        start = struct.unpack_from("<I", header, 4)[0]
        for index in range(struct.unpack_from("<H", header, start)[0]):
            entry = start + 2 + 12 * index
            tag, kind, count = struct.unpack_from("<HHI", header, entry)
            if kind not in formats:
                continue
            code, size = formats[kind]
            at = entry + 8
            if size * count > 4:
                at = struct.unpack_from("<I", header, at)[0]
            tags[tag] = struct.unpack_from(f"<{count}{code}", header, at)
        # 32-bit float samples, deflate compression, floating point predictor, square blocks.
        layout = (tags[258], tags[259], tags[317], tags[339], tags[322] == tags[323])
        if layout != ((32,), (8,), (3,), (3,), True):
            raise ValueError("unexpected sample format")
        width, height, block = tags[256][0], tags[257][0], tags[322][0]
        offsets, sizes = tags[324], tags[325]
        lon_step, lat_step = tags[33550][0], tags[33550][1]
        if (
            width < 2
            or height < 2
            or block <= 0
            or not offsets
            or len(offsets) != len(sizes)
            or not math.isfinite(lon_step)
            or lon_step <= 0.0
            or not math.isfinite(lat_step)
            or lat_step <= 0.0
        ):
            raise ValueError("invalid tile dimensions or steps")
        return _TileLayout(
            width=width,
            height=height,
            block=block,
            offsets=offsets,
            sizes=sizes,
            lon_step=lon_step,
            lat_step=lat_step,
            west=tags[33922][3],
            north=tags[33922][4],
        )
    except (struct.error, KeyError, IndexError, ValueError) as exc:
        raise TerrainError(f"Unreadable elevation tile: {exc}") from exc


def decode_block(data: bytes, size: int) -> np.ndarray:
    """Undo deflate and the floating point predictor of one square block."""
    try:
        raw = np.frombuffer(zlib.decompress(data), dtype=np.uint8).reshape(size, size * 4)
    except (zlib.error, ValueError) as exc:
        raise TerrainError(f"Unreadable elevation block: {exc}") from exc
    # Rows hold byte differences, with the most significant bytes of all samples first.
    planes = np.cumsum(raw, axis=1, dtype=np.uint8).reshape(size, 4, size)
    return planes.transpose(0, 2, 1).copy().view(">f4").reshape(size, size).astype(np.float64)


def _tile_name(south: int, west: int) -> str:
    lat = f"{'N' if south >= 0 else 'S'}{abs(south):02d}_00"
    lon = f"{'E' if west >= 0 else 'W'}{abs(west):03d}_00"
    return f"Copernicus_DSM_COG_10_{lat}_{lon}_DEM"


def _read_tile(
    south: int, west: int, lats: np.ndarray, lons: np.ndarray, timeout: float
) -> np.ndarray | None:
    """Sample one tile bilinearly, or return None if it is not published."""
    url = TILE_URL.format(name=_tile_name(south, west))
    header = _request(url, 0, _HEADER_BYTES, timeout)
    if header is None:
        return None
    layout = parse_tile_header(header)
    # The files anchor values to the center of a sample. The last half sample repeats.
    cols = np.clip((lons - layout.west) / layout.lon_step, 0.0, layout.width - 1.0)
    rows = np.clip((layout.north - lats) / layout.lat_step, 0.0, layout.height - 1.0)
    col0 = np.minimum(cols.astype(int), layout.width - 2)
    row0 = np.minimum(rows.astype(int), layout.height - 2)
    blocks_across = math.ceil(layout.width / layout.block)
    blocks: dict[int, np.ndarray] = {}

    def values(row: np.ndarray, col: np.ndarray) -> np.ndarray:
        numbers = row // layout.block * blocks_across + col // layout.block
        result = np.empty(row.shape)
        for number in np.unique(numbers):
            index = int(number)
            if index not in blocks:
                data = _request(url, layout.offsets[index], layout.sizes[index], timeout)
                if data is None:
                    raise TerrainError("The elevation tile disappeared during the download.")
                blocks[index] = decode_block(data, layout.block)
            mask = numbers == number
            result[mask] = blocks[index][row[mask] % layout.block, col[mask] % layout.block]
        return result

    fx, fy = cols - col0, rows - row0
    top = values(row0, col0) * (1.0 - fx) + values(row0, col0 + 1) * fx
    bottom = values(row0 + 1, col0) * (1.0 - fx) + values(row0 + 1, col0 + 1) * fx
    return top * (1.0 - fy) + bottom * fy


def _sample_points(
    lat: float, lon: float, radius_m: float, rotate_deg: float = 0.0
) -> tuple[np.ndarray, np.ndarray, int]:
    """Return latitudes and longitudes of a square sample grid around the plate."""
    cells = max(4, math.ceil(2.0 * radius_m / SAMPLE_M))
    step = 2.0 * radius_m / cells
    axis = (np.arange(-MARGIN_SAMPLES, cells + MARGIN_SAMPLES + 1) * step) - radius_m
    grid_x, grid_y = np.meshgrid(axis, axis)
    lons, lats = CityGrid(lat, lon, rotate_deg).to_wgs84(grid_x.ravel(), grid_y.ravel())
    return lats, (lons + 180.0) % 360.0 - 180.0, len(axis)


def fetch_elevation(
    lat: float,
    lon: float,
    radius_m: float,
    *,
    rotate_deg: float = 0.0,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    timeout: float = 60.0,
) -> np.ndarray | None:
    """Return elevations in meters around the plate, or None where no data is published."""
    bounds = plate_bounds(lat, lon, radius_m, rotate_deg)
    key = f"glo30 {bounds} {SAMPLE_M} {MARGIN_SAMPLES}"
    if rotate_deg % 360.0 != 0.0:
        # Different angles can share the same bounds.
        key += f" {rotate_deg % 360.0}"
    name = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    cache_file = (cache_dir or DEFAULT_CACHE_DIR) / f"terrain-{name}.npy"
    lats, lons, size = _sample_points(lat, lon, radius_m, rotate_deg)
    if use_cache and cache_file.exists():
        try:
            cached = np.load(cache_file, allow_pickle=False)
            if cached.shape == (size, size) and np.isfinite(cached).all():
                return cached
        except (OSError, ValueError, EOFError, zipfile.BadZipFile) as exc:
            logger.warning("Ignoring corrupt cache file %s: %s", cache_file, exc)

    souths, wests = np.floor(lats).astype(int), np.floor(lons).astype(int)
    elevation = np.full(lats.shape, np.nan)
    for south, west in sorted(set(zip(souths.tolist(), wests.tolist(), strict=True))):
        mask = (souths == south) & (wests == west)
        values = _read_tile(south, west, lats[mask], lons[mask], timeout)
        if values is not None:
            elevation[mask] = values
    gaps = ~np.isfinite(elevation)
    if gaps.all() or (gaps.any() and np.nanmin(elevation) > SEA_NEIGHBOUR_M):
        return None
    elevation[gaps] = 0.0
    grid = elevation.reshape(size, size)

    if use_cache:
        tmp_path: Path | None = None
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=cache_file.parent, suffix=".tmp", delete=False
            ) as tmp:
                tmp_path = Path(tmp.name)
                np.save(tmp, grid)
            tmp_path.replace(cache_file)
        except OSError as exc:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            logger.warning("Could not write cache file %s: %s", cache_file, exc)
    return grid


def _window(values: np.ndarray, size: int) -> np.ndarray:
    padded = np.pad(values, size // 2, mode="edge")
    return np.lib.stride_tricks.sliding_window_view(padded, (size, size))


def remove_buildings(elevation: np.ndarray) -> np.ndarray:
    """Turn a surface model into approximate ground: cut off narrow bumps, then smooth."""
    lowest = _window(elevation, OPENING_SAMPLES).min(axis=(2, 3))
    opened = _window(lowest, OPENING_SAMPLES).max(axis=(2, 3))
    line = np.array([1.0, 4.0, 6.0, 4.0, 1.0]) / 16.0
    smooth = opened
    for _ in range(2):
        smooth = np.einsum("ijkl,k,l->ij", _window(smooth, 5), line, line)
    return smooth


def _resample(values: np.ndarray, positions: np.ndarray) -> np.ndarray:
    """Interpolate along the first axis with Catmull-Rom curves."""
    base = np.clip(np.floor(positions).astype(int), 1, len(values) - 3)
    t = (positions - base)[:, None]
    p0, p1, p2, p3 = (values[base + offset] for offset in (-1, 0, 1, 2))
    return p1 + 0.5 * t * (
        p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0))
    )


def _flatten_water(
    heights: np.ndarray, water: Polygon | MultiPolygon, cell_mm: float
) -> np.ndarray:
    """Lower the ground below each body of water to one level."""
    heights = heights.copy()
    axis = np.arange(heights.shape[0]) * cell_mm
    grid_x, grid_y = np.meshgrid(axis, axis)
    for group in water_groups(water):
        area = group.buffer(cell_mm * 0.75)
        nodes = shapely.contains_xy(area, grid_x, grid_y)
        if nodes.any():
            heights[nodes] = heights[nodes].min()
    return heights


def water_groups(water: Polygon | MultiPolygon) -> list[Polygon | MultiPolygon]:
    """Group water pieces that belong together, such as a river that bridges divide."""
    pieces = list(getattr(water, "geoms", [water]))
    joined = water.buffer(WATER_GROUP_MM / 2.0)
    groups = [
        MultiPolygon([piece for piece in pieces if zone.intersects(piece)])
        for zone in getattr(joined, "geoms", [joined])
    ]
    return [group for group in groups if not group.is_empty]


def building_feet(buildings: list[NormalizedBuilding], ground: Ground | None) -> list[float]:
    """Return the height above the plate at which each building stands.

    Buildings stand on their lowest ground. On a steep slope they move up until some wall shows
    on the high side. All parts of one building share a level.
    """
    if ground is None:
        return [0.0] * len(buildings)
    lowest: dict[str, float] = {}
    needed: dict[str, float] = {}
    for item in buildings:
        owner = item.owner_id or item.osm_id
        low, high = ground.range_below(item.geometry)
        visible = min(item.walls_mm / 2.0, MIN_VISIBLE_WALL_MM)
        lowest[owner] = min(low, lowest.get(owner, math.inf))
        needed[owner] = max(high + visible - item.walls_mm, needed.get(owner, -math.inf))
    owners = (item.owner_id or item.osm_id for item in buildings)
    return [max(lowest[owner], needed[owner]) for owner in owners]


def validate_terrain_options(*, style: str, vertical_scale: float, step_mm: float) -> None:
    """Reject options that no ground can be built with."""
    if style not in TERRAIN_STYLES:
        raise ValueError(
            f"Invalid terrain style {style!r}: expected one of {', '.join(TERRAIN_STYLES)}."
        )
    if not math.isfinite(vertical_scale) or vertical_scale <= 0.0:
        raise ValueError(f"Invalid terrain scale {vertical_scale!r}: expected finite value > 0.")
    if not math.isfinite(step_mm) or step_mm < 0.2:
        raise ValueError(f"Invalid terrain step {step_mm!r}: expected 0.2 mm or more.")


def build_ground(
    elevation: np.ndarray,
    *,
    radius_m: float,
    width_mm: float,
    vertical_scale: float = 1.0,
    style: str = "smooth",
    step_mm: float = 1.0,
    water: Polygon | MultiPolygon | None = None,
    outline: Polygon | None = None,
) -> Ground | None:
    """Scale elevations to the plate. Returns None if the ground is flat in print.

    With an outline, the plate starts at the lowest ground inside it. A valley next to a district
    would otherwise make the whole base thicker.
    """
    validate_terrain_options(style=style, vertical_scale=vertical_scale, step_mm=step_mm)
    if not math.isfinite(radius_m) or radius_m <= 0.0:
        raise ValueError(f"Invalid radius {radius_m!r}: expected finite value > 0 meters.")
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        raise ValueError(f"Invalid width_mm {width_mm!r}: expected finite value > 0.")
    min_grid = 2 * MARGIN_SAMPLES + 4
    if (
        elevation.ndim != 2
        or elevation.shape[0] != elevation.shape[1]
        or elevation.shape[0] < min_grid
    ):
        raise ValueError(
            f"Invalid elevation grid shape {elevation.shape}: "
            f"expected square 2D array with side >= {min_grid}."
        )
    ground = remove_buildings(elevation)
    inner = elevation.shape[0] - 1 - 2 * MARGIN_SAMPLES
    positions = MARGIN_SAMPLES + np.linspace(0.0, inner, GROUND_CELLS + 1)
    surface = _resample(_resample(ground, positions).T, positions).T
    mm_per_m = width_mm / (2.0 * radius_m) * vertical_scale
    heights = (surface - surface.min()) * mm_per_m
    cell_mm = width_mm / GROUND_CELLS
    if water is not None:
        heights = _flatten_water(heights, water, cell_mm)
        heights -= heights.min()
    if outline is not None:
        low, high = Ground(heights, width_mm, 0.0).range_below(outline)
        heights = np.clip(heights, low, high) - low
    if heights.max() < MIN_RELIEF_MM:
        return None
    if style == "steps":
        # Ground exactly on a level makes the outline of the step touch itself at that point.
        level = np.round(heights / step_mm) * step_mm
        margin = STEP_MARGIN * step_mm
        on_level = (level > 0.0) & (np.abs(heights - level) < margin)
        heights = np.where(on_level, level + margin, heights)
    return Ground(
        heights=heights,
        width_mm=width_mm,
        relief_m=float(heights.max() / mm_per_m),
        step_mm=step_mm if style == "steps" else 0.0,
    )
