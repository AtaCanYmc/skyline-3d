"""2.5D city block extrusion and manifold boolean fusion onto a base plate."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable

import numpy as np
import trimesh
from manifold3d import CrossSection, Manifold, OpType
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.polygon import orient

from skyline_3d.normalize import NormalizationResult

logger = logging.getLogger(__name__)


def _iter_polygons(geom: Polygon | MultiPolygon) -> Iterable[Polygon]:
    if isinstance(geom, Polygon):
        if not geom.is_empty:
            yield geom
    elif isinstance(geom, MultiPolygon):
        for poly in geom.geoms:
            if not poly.is_empty:
                yield poly


def _polygon_to_contours(poly: Polygon) -> list[np.ndarray]:
    """Convert a Shapely Polygon into CCW-outer / CW-inner contours for manifold3d."""
    oriented = orient(poly, sign=1.0)
    contours: list[np.ndarray] = []

    ext = np.asarray(oriented.exterior.coords[:-1], dtype=np.float64)
    if len(ext) >= 3:
        contours.append(ext)

    for interior in oriented.interiors:
        hole = np.asarray(interior.coords[:-1], dtype=np.float64)
        if len(hole) >= 3:
            contours.append(hole)

    return contours


def _extrude_polygon(
    poly: Polygon,
    *,
    z_bottom: float,
    height: float,
) -> Manifold | None:
    contours = _polygon_to_contours(poly)
    if not contours:
        return None
    cross_section = CrossSection(contours)
    if cross_section.is_empty():
        return None
    solid = Manifold.extrude(cross_section, height)
    if solid.is_empty():
        return None
    return solid.translate((0.0, 0.0, z_bottom))


def _manifold_to_trimesh(solid: Manifold) -> trimesh.Trimesh:
    mesh_data = solid.to_mesh()
    vertices = np.asarray(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh_data.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def build_blocks_mesh(
    normalized: NormalizationResult,
    *,
    base_mm: float = 2.5,
) -> trimesh.Trimesh:
    """Extrude normalized building footprints and fuse them onto a solid base plate."""
    if not math.isfinite(base_mm) or base_mm <= 0.0:
        raise ValueError(f"Invalid base_mm {base_mm!r}: expected finite value > 0.")
    if not normalized.buildings:
        raise ValueError("Cannot build mesh from an empty building set.")

    base_plate = Manifold.cube((normalized.width_mm, normalized.depth_mm, base_mm), center=False)
    clip_box = box(0.0, 0.0, normalized.width_mm, normalized.depth_mm)

    # Embed buildings into the base plate and overlap neighbors by 5 microns so
    # corner-touching footprints fuse cleanly without 4-face pinch edges in STL.
    embed_mm = min(0.2, base_mm * 0.5)
    z_bottom = base_mm - embed_mm
    seam_overlap_mm = 0.005

    solids: list[Manifold] = [base_plate]
    for bldg in normalized.buildings:
        extrude_height = bldg.height_mm + embed_mm
        expanded = bldg.geometry.buffer(
            seam_overlap_mm, join_style="mitre", mitre_limit=2.0
        ).intersection(clip_box)
        for poly in _iter_polygons(expanded):
            solid = _extrude_polygon(poly, z_bottom=z_bottom, height=extrude_height)
            if solid is not None:
                solids.append(solid)
            else:
                logger.debug("Skipped empty extrusion for %s", bldg.osm_id)

    fused = Manifold.batch_boolean(solids, OpType.Add)
    if fused.is_empty():
        raise RuntimeError("Manifold boolean union produced an empty mesh.")

    mesh = _manifold_to_trimesh(fused)
    if mesh.volume < 0.0:
        mesh.invert()
    return mesh
