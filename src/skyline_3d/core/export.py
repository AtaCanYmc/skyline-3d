"""Mesh validation, inspection, and STL/3MF export."""

from __future__ import annotations

import io
import math
import zipfile
from collections.abc import Collection
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import trimesh
from lxml import etree

from skyline_3d.core.palette import parse_palette
from skyline_3d.core.print_report import PrintReport, print_report

SUPPORTED_EXTENSIONS = {".stl", ".3mf"}
_MODEL_PATH = "3D/3dmodel.model"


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


def validate_parts(
    parts: list[trimesh.Trimesh],
    *,
    path: Path | None,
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
    assert isinstance(combined, trimesh.Trimesh)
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


def _assemble_3mf(data: bytes, colors: dict[str, str], filaments: Collection[str]) -> bytes:
    """Join the objects of a 3MF file into one colored object with a part per layer.

    A single object keeps the layers aligned in every slicer. The color group follows the
    materials extension. Slicers based on Bambu Studio and OrcaSlicer take the filament number
    of each part from model_settings.config, where equal colors share a filament.
    """
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        files = {name: source.read(name) for name in source.namelist()}

    root = etree.fromstring(files[_MODEL_PATH], etree.XMLParser(huge_tree=True))
    core, materials = (f"{{{root.nsmap[prefix]}}}" for prefix in (None, "m"))
    resources = root.find(f"{core}resources")
    parts = resources.findall(f"{core}object")
    palette = list(dict.fromkeys([*filaments, *(colors[part.get("name")] for part in parts)]))
    group_id = str(max(int(part.get("id")) for part in parts) + 1)
    city_id = str(int(group_id) + 1)

    group = etree.Element(f"{materials}colorgroup", id=group_id)
    for color in palette:
        etree.SubElement(group, f"{materials}color", color=color)
    city = etree.SubElement(resources, f"{core}object", id=city_id, name="city", type="model")
    components = etree.SubElement(city, f"{core}components")
    config = etree.Element("config")
    settings = etree.SubElement(config, "object", id=city_id)
    etree.SubElement(settings, "metadata", key="name", value="city")
    for part in parts:
        slot = palette.index(colors[part.get("name")])
        part.set("pid", group_id)
        part.set("pindex", str(slot))
        etree.SubElement(components, f"{core}component", objectid=part.get("id"))
        entry = etree.SubElement(settings, "part", id=part.get("id"), subtype="normal_part")
        etree.SubElement(entry, "metadata", key="name", value=part.get("name"))
        etree.SubElement(entry, "metadata", key="extruder", value=str(slot + 1))
    # Resources must be defined before the objects that refer to them.
    resources.insert(0, group)
    build = root.find(f"{core}build")
    for item in list(build):
        build.remove(item)
    etree.SubElement(build, f"{core}item", objectid=city_id)

    files[_MODEL_PATH] = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    files["Metadata/model_settings.config"] = etree.tostring(
        config, xml_declaration=True, encoding="UTF-8"
    )
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in files.items():
            target.writestr(name, content)
    return out.getvalue()


def export_scene_3mf(
    layers: dict[str, trimesh.Trimesh],
    out_path: Path,
    *,
    colors: dict[str, str] | None = None,
    all_layers: Collection[str] = (),
    allow_non_manifold: bool = False,
) -> MeshReport:
    """Validate and export named layer meshes as one 3MF object with a colored part per layer.

    Filaments are numbered by layer. Pass all_layers when several files share the same filaments
    but not every file has every layer.
    """
    file_type = validate_output_path(out_path)
    if file_type != "3mf":
        raise ValueError(f"Multi-object layer export requires .3mf output, got {out_path.suffix!r}")
    if not layers:
        raise MeshValidationError("Cannot export empty layer dictionary.")

    scene = trimesh.Scene()
    for name, layer_mesh in layers.items():
        scene.add_geometry(layer_mesh, node_name=name, geom_name=name)

    report = validate_parts(
        list(layers.values()), path=out_path, allow_non_manifold=allow_non_manifold
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = scene.export(file_type="3mf")
        colors = colors or parse_palette(None)
        filaments = [colors[name] for name in all_layers]
        out_path.write_bytes(_assemble_3mf(data, colors, filaments))
    except OSError:
        raise
    except Exception as exc:
        raise RuntimeError(f"3MF export failed: {exc}") from exc

    return report


def read_parts(path: Path) -> dict[str, trimesh.Trimesh]:
    """Load an STL or 3MF file as named parts in one coordinate system."""
    if not path.exists():
        raise FileNotFoundError(f"Mesh file not found: {path}")

    parts: dict[str, trimesh.Trimesh] = {}
    try:
        loaded = trimesh.load(str(path))
        if isinstance(loaded, trimesh.Scene):
            for node in loaded.graph.nodes_geometry:
                transform, source = loaded.graph[node]
                name = str(source)
                geometry = loaded.geometry[source].copy()
                geometry.apply_transform(transform)
                # A file from another program can place the same object several times.
                parts[name if name not in parts else f"{name} ({node})"] = geometry
        elif isinstance(loaded, trimesh.Trimesh):
            parts["model"] = loaded
    except Exception as exc:
        raise MeshValidationError(f"Could not read mesh file {path}: {exc}") from exc

    if not isinstance(loaded, (trimesh.Scene, trimesh.Trimesh)):
        raise MeshValidationError(
            f"Unsupported geometry loaded from {path}: {type(loaded).__name__}"
        )
    meshes = {name: part for name, part in parts.items() if isinstance(part, trimesh.Trimesh)}
    if not meshes:
        raise MeshValidationError(f"No triangle mesh found in {path}.")
    return meshes


def inspect_mesh(path: Path, *, allow_non_manifold: bool = False) -> MeshReport:
    """Load an STL or 3MF file and validate its geometry."""
    parts = list(read_parts(path).values())
    return validate_parts(parts, path=path, allow_non_manifold=allow_non_manifold)


def inspect_print(
    path: Path,
    *,
    allow_non_manifold: bool = False,
    bed: tuple[float, float, float] | None = None,
) -> tuple[MeshReport, PrintReport]:
    """Validate a file and also measure what matters for printing it."""
    parts = read_parts(path)
    report = validate_parts(list(parts.values()), path=path, allow_non_manifold=allow_non_manifold)
    return report, print_report(parts, bed=bed)
