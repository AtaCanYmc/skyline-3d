"""Mesh validation, inspection, and STL/3MF export."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import trimesh

SUPPORTED_EXTENSIONS = {".stl", ".3mf"}


class MeshValidationError(RuntimeError):
    """Raised when a mesh fails watertight or positive-volume validation."""


@dataclass(frozen=True, slots=True)
class MeshReport:
    """Summary metrics for an exported or inspected 3D mesh."""

    path: str | None
    is_watertight: bool
    volume_mm3: float
    bounds_min_mm: tuple[float, float, float]
    bounds_max_mm: tuple[float, float, float]
    extents_mm: tuple[float, float, float]
    triangle_count: int
    vertex_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_mesh(
    mesh: trimesh.Trimesh,
    *,
    path: Path | None = None,
    allow_non_manifold: bool = False,
) -> MeshReport:
    """Compute mesh diagnostics and enforce watertight + positive-volume invariants."""
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise MeshValidationError("Mesh is empty or not a valid triangle mesh.")

    is_watertight = bool(mesh.is_watertight)
    volume = float(mesh.volume)
    bounds = mesh.bounds
    extents = mesh.extents

    report = MeshReport(
        path=str(path) if path is not None else None,
        is_watertight=is_watertight,
        volume_mm3=volume,
        bounds_min_mm=(float(bounds[0][0]), float(bounds[0][1]), float(bounds[0][2])),
        bounds_max_mm=(float(bounds[1][0]), float(bounds[1][1]), float(bounds[1][2])),
        extents_mm=(float(extents[0]), float(extents[1]), float(extents[2])),
        triangle_count=int(len(mesh.faces)),
        vertex_count=int(len(mesh.vertices)),
    )

    if not allow_non_manifold:
        if not is_watertight:
            raise MeshValidationError(
                "Mesh is not watertight (open edges or non-manifold geometry detected). "
                "Pass --allow-non-manifold to inspect or export anyway."
            )
        if not math.isfinite(volume) or volume <= 0.0:
            raise MeshValidationError(
                f"Mesh volume must be positive (got {volume:.4f} mm^3). "
                "Check face winding or input polygons."
            )

    return report


def validate_output_path(out_path: Path) -> str:
    """Validate that out_path has a supported extension and return normalized file type."""
    suffix = out_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"Unsupported output format {suffix!r}. Expected one of: {supported}.")
    return suffix.lstrip(".")


def export_mesh(
    mesh: trimesh.Trimesh,
    out_path: Path,
    *,
    allow_non_manifold: bool = False,
) -> MeshReport:
    """Validate and export a mesh to STL or 3MF."""
    file_type = validate_output_path(out_path)
    report = validate_mesh(mesh, path=out_path, allow_non_manifold=allow_non_manifold)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        mesh.export(str(out_path), file_type=file_type)
    except Exception as exc:
        if file_type == "3mf":
            raise RuntimeError(f"3MF export failed: {exc}") from exc
        raise

    return report


def inspect_mesh(path: Path, *, allow_non_manifold: bool = False) -> MeshReport:
    """Load an STL or 3MF file and validate its geometry."""
    if not path.exists():
        raise FileNotFoundError(f"Mesh file not found: {path}")

    loaded = trimesh.load(str(path), force="mesh")
    if isinstance(loaded, trimesh.Scene):
        meshes = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not meshes:
            raise MeshValidationError(f"No triangle mesh found in {path}.")
        mesh = trimesh.util.concatenate(meshes)
    elif isinstance(loaded, trimesh.Trimesh):
        mesh = loaded
    else:
        raise MeshValidationError(
            f"Unsupported geometry loaded from {path}: {type(loaded).__name__}"
        )

    return validate_mesh(mesh, path=path, allow_non_manifold=allow_non_manifold)
