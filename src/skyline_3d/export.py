"""Mesh validation, inspection, and STL/3MF export."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import trimesh

if TYPE_CHECKING:
    from shapely.geometry import MultiPolygon, Polygon

    from skyline_3d.normalize import NormalizationResult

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


def _svg_polygons(
    geom: Polygon | MultiPolygon | None,
    *,
    height_mm: float,
    fill: str,
    stroke: str = "none",
    stroke_width: float = 0.0,
    opacity: float = 1.0,
) -> list[str]:
    if geom is None or geom.is_empty:
        return []
    polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
    elements: list[str] = []
    for poly in polys:
        if poly.is_empty:
            continue
        ext = " ".join(f"{x:.2f},{height_mm - y:.2f}" for x, y in poly.exterior.coords)
        d_parts = [f"M {ext} Z"]
        for hole in poly.interiors:
            pts = " ".join(f"{x:.2f},{height_mm - y:.2f}" for x, y in hole.coords)
            d_parts.append(f"M {pts} Z")
        d_attr = " ".join(d_parts)
        elements.append(
            f'<path d="{d_attr}" fill="{fill}" fill-rule="evenodd" '
            f'stroke="{stroke}" stroke-width="{stroke_width}" opacity="{opacity}"/>'
        )
    return elements


def render_preview_svg(normalized: NormalizationResult, out_path: Path) -> Path:
    """Render a top-down 2D SVG verification preview of buildings and context layers."""
    w = normalized.width_mm
    h = normalized.depth_mm
    parts: list[str] = [f'<rect width="{w:.2f}" height="{h:.2f}" fill="#f8fafc"/>']

    parts.extend(_svg_polygons(normalized.water, height_mm=h, fill="#60a5fa", opacity=0.8))
    parts.extend(_svg_polygons(normalized.parks, height_mm=h, fill="#86efac", opacity=0.85))
    parts.extend(_svg_polygons(normalized.roads, height_mm=h, fill="#cbd5e1", opacity=0.9))

    for bldg in normalized.buildings:
        fill = "#2563eb" if bldg.height_source != "default" else "#475569"
        parts.extend(
            _svg_polygons(
                bldg.geometry,
                height_mm=h,
                fill=fill,
                stroke="#0f172a",
                stroke_width=0.2,
                opacity=0.92,
            )
        )

    cx, cy = w / 2.0, h / 2.0
    parts.append(
        f'<line x1="{cx:.2f}" y1="{cy - 4:.2f}" x2="{cx:.2f}" y2="{cy + 4:.2f}" '
        'stroke="#dc2626" stroke-width="0.6"/>'
    )
    parts.append(
        f'<line x1="{cx - 4:.2f}" y1="{cy:.2f}" x2="{cx + 4:.2f}" y2="{cy:.2f}" '
        'stroke="#dc2626" stroke-width="0.6"/>'
    )
    parts.append(
        '<text x="3" y="7" font-family="sans-serif" font-size="4.5" fill="#0f172a">'
        "N ↑ · blue=tagged height · gray=default · green=park · light-blue=water</text>"
    )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.2f} {h:.2f}" '
        f'width="800" height="800">\n' + "\n".join(parts) + "\n</svg>\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    return out_path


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
