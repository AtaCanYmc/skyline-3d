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
    merge_vertices: bool = True,
) -> MeshReport:
    """Compute mesh diagnostics and enforce watertight + positive-volume invariants."""
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise MeshValidationError("Mesh is empty or not a valid triangle mesh.")

    if merge_vertices:
        # Files are read back with coincident vertices merged, which exposes pinched edges.
        mesh = mesh.copy()
        mesh.merge_vertices()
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


def _validate_parts(
    parts: list[trimesh.Trimesh],
    *,
    path: Path,
    allow_non_manifold: bool,
) -> MeshReport:
    """Validate each object on its own, then report on all of them together.

    Neighbouring objects share wall positions by design, so vertices are never merged
    across objects.
    """
    merged_parts: list[trimesh.Trimesh] = []
    for part in parts:
        validate_mesh(part, path=path, allow_non_manifold=allow_non_manifold)
        merged = part.copy()
        merged.merge_vertices()
        merged_parts.append(merged)
    combined = trimesh.util.concatenate(merged_parts)
    return validate_mesh(
        combined, path=path, allow_non_manifold=allow_non_manifold, merge_vertices=False
    )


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


def export_scene_3mf(
    layers: dict[str, trimesh.Trimesh],
    out_path: Path,
    *,
    allow_non_manifold: bool = False,
) -> MeshReport:
    """Validate and export named layer meshes as a multi-object 3MF scene."""
    file_type = validate_output_path(out_path)
    if file_type != "3mf":
        raise ValueError(f"Multi-object layer export requires .3mf output, got {out_path.suffix!r}")
    if not layers:
        raise MeshValidationError("Cannot export empty layer dictionary.")

    scene = trimesh.Scene()
    for name, layer_mesh in layers.items():
        scene.add_geometry(layer_mesh, node_name=name, geom_name=name)

    report = _validate_parts(
        list(layers.values()), path=out_path, allow_non_manifold=allow_non_manifold
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        scene.export(str(out_path), file_type="3mf")
    except Exception as exc:
        raise RuntimeError(f"3MF export failed: {exc}") from exc

    return report


def inspect_mesh(path: Path, *, allow_non_manifold: bool = False) -> MeshReport:
    """Load an STL or 3MF file and validate its geometry."""
    if not path.exists():
        raise FileNotFoundError(f"Mesh file not found: {path}")

    try:
        loaded = trimesh.load(str(path))
        parts = loaded.dump() if isinstance(loaded, trimesh.Scene) else [loaded]
    except Exception as exc:
        raise MeshValidationError(f"Could not read mesh file {path}: {exc}") from exc

    if not isinstance(loaded, (trimesh.Scene, trimesh.Trimesh)):
        raise MeshValidationError(
            f"Unsupported geometry loaded from {path}: {type(loaded).__name__}"
        )
    meshes = [part for part in parts if isinstance(part, trimesh.Trimesh)]
    if not meshes:
        raise MeshValidationError(f"No triangle mesh found in {path}.")
    return _validate_parts(meshes, path=path, allow_non_manifold=allow_non_manifold)
