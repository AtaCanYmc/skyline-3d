"""2.5D city block extrusion and manifold boolean fusion onto a base plate."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable

import numpy as np
import trimesh
from manifold3d import CrossSection, Manifold, OpType
from shapely import set_precision
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.polygon import orient

from skyline_3d.core.geometry import GRID_MM, extract_polygonal
from skyline_3d.core.normalize import NormalizationResult

logger = logging.getLogger(__name__)

# Seam widths tried in order. A seam can, rarely, line up two unrelated corners into a
# pinched edge; a different width moves them apart.
SEAMS_MM = (0.005, 0.008, 0.013)


def _iter_polygons(geom: Polygon | MultiPolygon | None) -> Iterable[Polygon]:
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


def _offset_seam(
    geom: Polygon | MultiPolygon, seam_mm: float, clip_box: Polygon
) -> Polygon | MultiPolygon | None:
    """Grow (positive) or shrink (negative) a footprint by a hairline seam."""
    if seam_mm < 0.0:
        # Overshoot and step back, which drops slivers too narrow for 32-bit STL coordinates.
        offset = geom.buffer(2.0 * seam_mm, join_style="mitre", mitre_limit=2.0).buffer(
            -seam_mm, join_style="mitre", mitre_limit=2.0
        )
    else:
        offset = geom.buffer(seam_mm, join_style="mitre", mitre_limit=2.0)
    # Clipping at the plate edge can add stray lines next to the polygon; keep the polygon.
    return extract_polygonal(set_precision(offset.intersection(clip_box), GRID_MM))


def _extrude_layer(
    geom: Polygon | MultiPolygon | None,
    *,
    z_bottom: float,
    height: float,
    clip_box: Polygon,
    seam_overlap_mm: float,
) -> Manifold | None:
    if geom is None or geom.is_empty:
        return None
    expanded = _offset_seam(geom, seam_overlap_mm, clip_box)
    solids: list[Manifold] = []
    for poly in _iter_polygons(expanded):
        solid = _extrude_polygon(poly, z_bottom=z_bottom, height=height)
        if solid is not None:
            solids.append(solid)
    if not solids:
        return None
    fused = solids[0] if len(solids) == 1 else Manifold.batch_boolean(solids, OpType.Add)
    return None if fused.is_empty() else fused


def _to_validated_trimesh(solid: Manifold) -> trimesh.Trimesh:
    mesh = _manifold_to_trimesh(solid)
    if mesh.volume < 0.0:
        mesh.invert()
    return mesh


def _survives_file_roundtrip(mesh: trimesh.Trimesh) -> bool:
    """Check watertightness with coincident vertices merged, as mesh files are read back."""
    merged = mesh.copy()
    merged.merge_vertices()
    return bool(merged.is_watertight)


def build_blocks_mesh(
    normalized: NormalizationResult,
    *,
    base_mm: float = 2.5,
) -> trimesh.Trimesh:
    """Extrude normalized footprints and context layers into one watertight solid."""
    for seam_mm in SEAMS_MM:
        mesh = _build_mesh(normalized, base_mm=base_mm, seam_overlap_mm=seam_mm)
        if _survives_file_roundtrip(mesh):
            break
        logger.debug("Pinched edge with %s mm seam, trying the next width", seam_mm)
    return mesh


def build_blocks_layers(
    normalized: NormalizationResult,
    *,
    base_mm: float = 2.5,
) -> dict[str, trimesh.Trimesh]:
    """Build separate watertight meshes per layer for multi-color 3MF printing."""
    for seam_mm in SEAMS_MM:
        layers = _build_layers(normalized, base_mm=base_mm, seam_overlap_mm=seam_mm)
        if all(_survives_file_roundtrip(mesh) for mesh in layers.values()):
            break
        logger.debug("Pinched edge with %s mm seam, trying the next width", seam_mm)
    return layers


def _build_mesh(
    normalized: NormalizationResult,
    *,
    base_mm: float,
    seam_overlap_mm: float,
) -> trimesh.Trimesh:
    if not math.isfinite(base_mm) or base_mm <= 0.0:
        raise ValueError(f"Invalid base_mm {base_mm!r}: expected finite value > 0.")
    if not normalized.buildings:
        raise ValueError("Cannot build mesh from an empty building set.")

    base_plate = Manifold.cube((normalized.width_mm, normalized.depth_mm, base_mm), center=False)
    clip_box = box(0.0, 0.0, normalized.width_mm, normalized.depth_mm)

    # Carve water and road recesses into the base plate for single-color relief readability.
    water_depth_mm = min(0.6, base_mm * 0.4)
    road_depth_mm = min(0.3, base_mm * 0.25)
    park_height_mm = 0.3

    water_cut = _extrude_layer(
        normalized.water,
        z_bottom=base_mm - water_depth_mm,
        height=water_depth_mm + 0.5,
        clip_box=clip_box,
        seam_overlap_mm=seam_overlap_mm,
    )
    if water_cut is not None:
        base_plate = base_plate - water_cut

    road_cut = _extrude_layer(
        normalized.roads,
        z_bottom=base_mm - road_depth_mm,
        height=road_depth_mm + 0.5,
        clip_box=clip_box,
        seam_overlap_mm=seam_overlap_mm,
    )
    if road_cut is not None:
        base_plate = base_plate - road_cut

    # Embed buildings and parks into the base plate with a micron-scale seam overlap so
    # corner-touching footprints fuse cleanly without 4-face pinch edges in STL.
    embed_mm = min(0.2, base_mm * 0.5)
    z_bottom = base_mm - embed_mm

    solids: list[Manifold] = [base_plate]

    parks_solid = _extrude_layer(
        normalized.parks,
        z_bottom=z_bottom,
        height=park_height_mm + embed_mm,
        clip_box=clip_box,
        seam_overlap_mm=seam_overlap_mm,
    )
    if parks_solid is not None:
        solids.append(parks_solid)

    for bldg in normalized.buildings:
        extrude_height = bldg.height_mm + embed_mm
        expanded = _offset_seam(bldg.geometry, seam_overlap_mm, clip_box)
        for poly in _iter_polygons(expanded):
            solid = _extrude_polygon(poly, z_bottom=z_bottom, height=extrude_height)
            if solid is not None:
                solids.append(solid)
            else:
                logger.debug("Skipped empty extrusion for %s", bldg.osm_id)

    fused = Manifold.batch_boolean(solids, OpType.Add)
    if fused.is_empty():
        raise RuntimeError("Manifold boolean union produced an empty mesh.")

    return _to_validated_trimesh(fused)


def _build_layers(
    normalized: NormalizationResult,
    *,
    base_mm: float,
    seam_overlap_mm: float,
) -> dict[str, trimesh.Trimesh]:
    if not math.isfinite(base_mm) or base_mm <= 0.0:
        raise ValueError(f"Invalid base_mm {base_mm!r}: expected finite value > 0.")
    if not normalized.buildings:
        raise ValueError("Cannot build mesh from an empty building set.")

    base_plate = Manifold.cube((normalized.width_mm, normalized.depth_mm, base_mm), center=False)
    clip_box = box(0.0, 0.0, normalized.width_mm, normalized.depth_mm)

    water_depth_mm = min(0.6, base_mm * 0.4)
    road_depth_mm = min(0.3, base_mm * 0.25)
    park_height_mm = 0.3
    # Inlays shrink by the seam width so parts touching at one point separate instead of
    # sharing a non-manifold edge.
    layers: dict[str, trimesh.Trimesh] = {}

    water_inlay = _extrude_layer(
        normalized.water,
        z_bottom=base_mm - water_depth_mm,
        height=water_depth_mm,
        clip_box=clip_box,
        seam_overlap_mm=-seam_overlap_mm,
    )
    if water_inlay is not None:
        base_plate = base_plate - water_inlay
        layers["water"] = _to_validated_trimesh(water_inlay)

    road_inlay = _extrude_layer(
        normalized.roads,
        z_bottom=base_mm - road_depth_mm,
        height=road_depth_mm,
        clip_box=clip_box,
        seam_overlap_mm=-seam_overlap_mm,
    )
    if road_inlay is not None:
        base_plate = base_plate - road_inlay
        layers["roads"] = _to_validated_trimesh(road_inlay)

    parks_solid = _extrude_layer(
        normalized.parks,
        z_bottom=base_mm,
        height=park_height_mm,
        clip_box=clip_box,
        seam_overlap_mm=-seam_overlap_mm,
    )
    if parks_solid is not None:
        layers["parks"] = _to_validated_trimesh(parks_solid)

    building_solids: list[Manifold] = []
    for bldg in normalized.buildings:
        expanded = _offset_seam(bldg.geometry, seam_overlap_mm, clip_box)
        for poly in _iter_polygons(expanded):
            solid = _extrude_polygon(poly, z_bottom=base_mm, height=bldg.height_mm)
            if solid is not None:
                building_solids.append(solid)

    if not building_solids:
        raise RuntimeError("No building solids produced for 3MF export.")

    buildings_fused = (
        building_solids[0]
        if len(building_solids) == 1
        else Manifold.batch_boolean(building_solids, OpType.Add)
    )
    layers["base"] = _to_validated_trimesh(base_plate)
    layers["buildings"] = _to_validated_trimesh(buildings_fused)
    return layers
