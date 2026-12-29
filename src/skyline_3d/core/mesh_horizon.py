"""Skyline silhouette seen from one direction, as a standing strip on a foot."""

from __future__ import annotations

import math

import trimesh
from shapely import union_all
from shapely.geometry import Polygon, box

from skyline_3d.core.geometry import GRID_MM
from skyline_3d.core.mesh_blocks import building_solids, extrude_polygon, to_trimesh
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding

FOOT_DEPTH_FACTOR = 3.0


def _roof_outline(
    building: NormalizedBuilding, city: NormalizationResult, *, bearing_deg: float, base_mm: float
) -> list[Polygon]:
    """Project the part of a roofed building that is on the plate."""
    half = city.width_mm / 2.0
    outlines: list[Polygon] = []
    for solid in building_solids(building, z_bottom=0.0, base_mm=base_mm):
        # Turn the view direction towards +y, then lay the model on its back.
        turned = solid.translate((-half, -half, 0.0)).rotate((0.0, 0.0, bearing_deg))
        silhouette = turned.translate((half, 0.0, 0.0)).rotate((-90.0, 0.0, 0.0)).project()
        for contour in silhouette.to_polygons():
            if len(contour) >= 3:
                outlines.append(Polygon(contour).buffer(0))
    visible = box(0.0, 0.0, city.width_mm, base_mm + building.height_mm)
    return [outline.intersection(visible) for outline in outlines]


def horizon_profile(city: NormalizationResult, *, bearing_deg: float, base_mm: float) -> Polygon:
    """Return the maximum height envelope for a viewer looking towards bearing_deg."""
    angle = math.radians(bearing_deg)
    # Bearings run clockwise from north, so this is the viewer's right-hand direction.
    right_x, right_y = math.cos(angle), -math.sin(angle)
    half = city.width_mm / 2.0
    boxes = [box(0.0, 0.0, city.width_mm, base_mm)]
    for building in city.buildings:
        geometry = building.geometry
        for polygon in getattr(geometry, "geoms", [geometry]):
            across = [
                (x - half) * right_x + (y - half) * right_y + half
                for x, y in polygon.exterior.coords
            ]
            left, right = max(min(across), 0.0), min(max(across), city.width_mm)
            if right - left > GRID_MM:
                boxes.append(box(left, 0.0, right, base_mm + building.walls_mm))
        if building.roof is not None:
            boxes.extend(_roof_outline(building, city, bearing_deg=bearing_deg, base_mm=base_mm))
    return union_all(boxes, grid_size=GRID_MM)


def build_horizon_mesh(
    city: NormalizationResult,
    *,
    bearing_deg: float = 0.0,
    base_mm: float = 2.5,
    depth_mm: float = 6.0,
) -> trimesh.Trimesh:
    """Extrude the height envelope into a strip that stands on a wider foot."""
    if not math.isfinite(bearing_deg):
        raise ValueError(f"Invalid bearing {bearing_deg!r}: expected a finite angle in degrees.")
    if not math.isfinite(base_mm) or base_mm <= 0.0:
        raise ValueError(f"Invalid base_mm {base_mm!r}: expected finite value > 0.")
    if not math.isfinite(depth_mm) or depth_mm <= 0.0:
        raise ValueError(f"Invalid depth_mm {depth_mm!r}: expected finite value > 0.")
    if not city.buildings:
        raise ValueError("Cannot build a horizon from an empty building set.")

    profile = horizon_profile(city, bearing_deg=bearing_deg, base_mm=base_mm)
    strip = extrude_polygon(profile, z_bottom=0.0, height=depth_mm)
    if strip is None:
        raise RuntimeError("The horizon profile produced an empty mesh.")
    foot_depth = depth_mm * FOOT_DEPTH_FACTOR
    # Standing the profile up turns its extrusion direction towards -y.
    strip = strip.rotate((90.0, 0.0, 0.0)).translate((0.0, (foot_depth + depth_mm) / 2.0, 0.0))
    foot = extrude_polygon(box(0.0, 0.0, city.width_mm, foot_depth), z_bottom=0.0, height=base_mm)
    return to_trimesh(foot + strip)
