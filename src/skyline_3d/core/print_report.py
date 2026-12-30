"""Checks that matter before printing: size, wall thickness, material and flat levels."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import shapely
import trimesh

# Lower steps are recesses and parks, not walls that stand on their own.
_MIN_WALL_HEIGHT_MM = 0.8
# Shorter surfaces are corners where buildings touch, and slanted pairs are pointed corners.
_MIN_WALL_LENGTH_MM = 0.4
_PARALLEL = -math.cos(math.radians(10.0))
_WALL_SECTIONS = 24
_WALL_REACH_MM = 10.0
_LEVEL_SHARE = 0.05


@dataclass(frozen=True, slots=True)
class FlatLevel:
    """A height with a large horizontal surface, where a filament change stays clean."""

    z_mm: float
    area_mm2: float


@dataclass(frozen=True, slots=True)
class PrintReport:
    """Print checks for a finished model."""

    part_volumes_mm3: dict[str, float]
    flat_levels: tuple[FlatLevel, ...]
    thinnest_wall_mm: float | None
    thinnest_wall_at_mm: tuple[float, float, float] | None
    fits_bed: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_bed(spec: str) -> tuple[float, float, float]:
    """Read a printer size such as 220x220x250 in millimeters."""
    try:
        sizes = [float(part) for part in spec.lower().split("x")]
    except ValueError:
        sizes = []
    if len(sizes) != 3 or not all(math.isfinite(size) and size > 0.0 for size in sizes):
        raise ValueError(f"Invalid bed size {spec!r}: expected WIDTHxDEPTHxHEIGHT in mm.")
    return sizes[0], sizes[1], sizes[2]


def fits_bed(extents: tuple[float, float, float], bed: tuple[float, float, float]) -> bool:
    """Check the size of the model, which may be turned by 90 degrees on the bed."""
    model, plate = sorted(extents[:2]), sorted(bed[:2])
    return model[0] <= plate[0] and model[1] <= plate[1] and extents[2] <= bed[2]


def _flat_levels(parts: dict[str, trimesh.Trimesh]) -> tuple[FlatLevel, ...]:
    areas: dict[float, float] = {}
    for mesh in parts.values():
        up = mesh.face_normals[:, 2] > 0.9999
        levels = np.round(mesh.triangles_center[up][:, 2], 2)
        for level, area in zip(levels.tolist(), mesh.area_faces[up].tolist(), strict=True):
            areas[level] = areas.get(level, 0.0) + area
    limit = _LEVEL_SHARE * sum(areas.values())
    return tuple(FlatLevel(z, area) for z, area in sorted(areas.items()) if area >= limit)


def _wall_segments(mesh: trimesh.Trimesh, z: float) -> tuple[np.ndarray, np.ndarray]:
    """Cut the upright walls at one height. Returns segments and their outward normals."""
    segments, faces = trimesh.intersections.mesh_plane(
        mesh, plane_normal=(0.0, 0.0, 1.0), plane_origin=(0.0, 0.0, z), return_faces=True
    )
    if len(segments) == 0:
        return np.empty((0, 2, 2)), np.empty((0, 2))
    segments = segments[:, :, :2]
    long = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1) >= _MIN_WALL_LENGTH_MM
    return segments[long], mesh.face_normals[faces][long, :2]


def _thinnest_wall(
    mesh: trimesh.Trimesh,
) -> tuple[float | None, tuple[float, float, float] | None]:
    """Measure straight through the walls, from each surface to the one that faces away from it."""
    z_values = mesh.triangles[:, :, 2]
    tall = np.ptp(z_values, axis=1) >= _MIN_WALL_HEIGHT_MM
    upright = tall & (np.abs(mesh.face_normals[:, 2]) < 0.001)
    if not upright.any():
        return None, None
    walls = mesh.submesh([np.flatnonzero(upright)], append=True, repair=False)
    assert isinstance(walls, trimesh.Trimesh)
    middles = z_values[upright].mean(axis=1)
    sections = np.unique(np.quantile(middles, np.linspace(0.02, 0.98, _WALL_SECTIONS)))
    best, place = math.inf, None
    for z in sections.tolist():
        segments, normals = _wall_segments(walls, z)
        if len(segments) == 0:
            continue
        starts = segments.mean(axis=1)
        rays = shapely.linestrings(
            np.stack([starts - normals * 1e-3, starts - normals * _WALL_REACH_MM], axis=1)
        )
        ray, other = shapely.STRtree(shapely.linestrings(segments)).query(
            rays, predicate="intersects"
        )
        opposite = np.einsum("ij,ij->i", normals[ray], normals[other]) < _PARALLEL
        ray, other = ray[opposite], other[opposite]
        if len(ray) == 0:
            continue
        along = np.einsum("ij,ij->i", segments[other, 0] - starts[ray], normals[other])
        width = along / np.einsum("ij,ij->i", -normals[ray], normals[other])
        valid = np.isfinite(width) & (width > 0.0)
        if not valid.any():
            continue
        ray, width = ray[valid], width[valid]
        index = int(np.argmin(width))
        if width[index] < best:
            best = float(width[index])
            x, y = starts[ray[index]].tolist()
            place = (x, y, z)
    return (None, None) if place is None else (best, place)


def print_report(
    parts: dict[str, trimesh.Trimesh], *, bed: tuple[float, float, float] | None = None
) -> PrintReport:
    """Measure the parts of a model. All parts must share one coordinate system."""
    if not parts:
        raise ValueError("Cannot generate print report for an empty model.")
    bounds = np.array([mesh.bounds for mesh in parts.values()])
    extents = bounds[:, 1].max(axis=0) - bounds[:, 0].min(axis=0)
    # In our own files, only buildings count: lettering is thin on purpose. Files without
    # that part name are measured completely.
    buildings = [
        mesh
        for name, mesh in parts.items()
        if name.partition(" (")[0] in ("buildings", "highlight")
    ]
    measured = [_thinnest_wall(mesh) for mesh in buildings or parts.values()]
    wall, place = min(measured, key=lambda result: math.inf if result[0] is None else result[0])
    return PrintReport(
        part_volumes_mm3={name: float(mesh.volume) for name, mesh in parts.items()},
        flat_levels=_flat_levels(parts),
        thinnest_wall_mm=wall,
        thinnest_wall_at_mm=place,
        fits_bed=None if bed is None else fits_bed(tuple(extents.tolist()), bed),
    )
