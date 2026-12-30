"""Skyline silhouette seen from one direction, as a standing strip on a foot."""

from __future__ import annotations

import math

import numpy as np
import trimesh
from manifold3d import Manifold
from shapely import union_all
from shapely.geometry import Polygon, box

from skyline_3d.core.geometry import GRID_MM
from skyline_3d.core.mesh_blocks import (
    SEAMS_MM,
    _survives_file_roundtrip,
    building_solids,
    extrude_polygon,
    raised_text,
    to_trimesh,
)
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding
from skyline_3d.core.plate import foot_label_geometry
from skyline_3d.core.terrain import Ground, building_feet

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


def _ground_outline(ground: Ground, *, bearing_deg: float, base_mm: float) -> Polygon:
    """Return the highest ground along each line of sight."""
    angle = math.radians(bearing_deg)
    half = ground.width_mm / 2.0
    count = ground.heights.shape[0]
    across, depth = np.meshgrid(
        np.linspace(-half, half, count), np.linspace(-half * 1.5, half * 1.5, count * 2)
    )
    x = half + across * math.cos(angle) + depth * math.sin(angle)
    y = half - across * math.sin(angle) + depth * math.cos(angle)
    on_plate = (x >= 0.0) & (x <= ground.width_mm) & (y >= 0.0) & (y <= ground.width_mm)
    tops = np.where(on_plate, ground.at(x, y), 0.0).max(axis=0)
    line = [(float(a) + half, base_mm + float(z)) for a, z in zip(across[0], tops, strict=True)]
    return Polygon([(0.0, 0.0), *line, (ground.width_mm, 0.0)])


def horizon_profile(
    city: NormalizationResult,
    *,
    bearing_deg: float,
    base_mm: float,
    ground: Ground | None = None,
) -> Polygon:
    """Return the maximum height envelope for a viewer looking towards bearing_deg."""
    angle = math.radians(bearing_deg)
    # Bearings run clockwise from north, so this is the viewer's right-hand direction.
    right_x, right_y = math.cos(angle), -math.sin(angle)
    half = city.width_mm / 2.0
    boxes = [box(0.0, 0.0, city.width_mm, base_mm)]
    if ground is not None:
        boxes.append(_ground_outline(ground, bearing_deg=bearing_deg, base_mm=base_mm))
    for building, foot in zip(city.buildings, building_feet(city.buildings, ground), strict=True):
        foot_mm = base_mm + foot
        geometry = building.geometry
        for polygon in getattr(geometry, "geoms", [geometry]):
            across = [
                (x - half) * right_x + (y - half) * right_y + half
                for x, y in polygon.exterior.coords
            ]
            left, right = max(min(across), 0.0), min(max(across), city.width_mm)
            if right - left > GRID_MM:
                boxes.append(box(left, 0.0, right, foot_mm + building.walls_mm))
        if building.roof is not None:
            boxes.extend(_roof_outline(building, city, bearing_deg=bearing_deg, base_mm=foot_mm))
    return union_all(boxes, grid_size=GRID_MM)


def validate_horizon_options(
    *, bearing_deg: float, base_mm: float, depth_mm: float, width_mm: float, label: str | None
) -> None:
    """Reject options that no skyline can be built with."""
    if not math.isfinite(bearing_deg):
        raise ValueError(f"Invalid bearing {bearing_deg!r}: expected a finite angle in degrees.")
    if not math.isfinite(base_mm) or base_mm <= 0.0:
        raise ValueError(f"Invalid base_mm {base_mm!r}: expected finite value > 0.")
    if not math.isfinite(depth_mm) or depth_mm <= 0.0:
        raise ValueError(f"Invalid depth_mm {depth_mm!r}: expected finite value > 0.")
    if label is not None:
        foot_label_geometry(label, width_mm=width_mm, depth_mm=depth_mm)


def _horizon_solids(
    city: NormalizationResult,
    *,
    bearing_deg: float,
    base_mm: float,
    depth_mm: float,
    ground: Ground | None,
    label: str | None,
    fused: bool,
) -> dict[str, Manifold]:
    """Extrude the height envelope into a strip that stands on a wider foot.

    The label lies on the foot in front of the strip, so it prints without supports.
    """
    validate_horizon_options(
        bearing_deg=bearing_deg,
        base_mm=base_mm,
        depth_mm=depth_mm,
        width_mm=city.width_mm,
        label=label,
    )
    if not city.buildings:
        raise ValueError("Cannot build a horizon from an empty building set.")

    profile = horizon_profile(city, bearing_deg=bearing_deg, base_mm=base_mm, ground=ground)
    strip = extrude_polygon(profile, z_bottom=0.0, height=depth_mm)
    if strip is None:
        raise RuntimeError("The horizon profile produced an empty mesh.")
    foot_depth = depth_mm * FOOT_DEPTH_FACTOR
    # Standing the profile up turns its extrusion direction towards -y.
    strip = strip.rotate((90.0, 0.0, 0.0)).translate((0.0, (foot_depth + depth_mm) / 2.0, 0.0))
    foot = extrude_polygon(box(0.0, 0.0, city.width_mm, foot_depth), z_bottom=0.0, height=base_mm)
    solids = {"buildings": strip, "frame": foot}
    if label is not None:
        text = foot_label_geometry(label, width_mm=city.width_mm, depth_mm=depth_mm)
        solids["label"] = raised_text([text], base_mm, fused=fused)
    return solids


def build_horizon_mesh(
    city: NormalizationResult,
    *,
    bearing_deg: float = 0.0,
    base_mm: float = 2.5,
    depth_mm: float = 6.0,
    ground: Ground | None = None,
    label: str | None = None,
) -> trimesh.Trimesh:
    """Build the skyline, its foot and its label as one solid."""
    solids = _horizon_solids(
        city,
        bearing_deg=bearing_deg,
        base_mm=base_mm,
        depth_mm=depth_mm,
        ground=ground,
        label=label,
        fused=True,
    )
    solid = solids["frame"] + solids["buildings"]
    return to_trimesh(solid + solids["label"] if "label" in solids else solid)


def build_horizon_layers(
    city: NormalizationResult,
    *,
    bearing_deg: float = 0.0,
    base_mm: float = 2.5,
    depth_mm: float = 6.0,
    ground: Ground | None = None,
    label: str | None = None,
) -> dict[str, trimesh.Trimesh]:
    """Build the skyline, its foot and its label as separate parts.

    The foot is the frame layer, because every palette sets the label off from the frame.
    """
    solids = _horizon_solids(
        city,
        bearing_deg=bearing_deg,
        base_mm=base_mm,
        depth_mm=depth_mm,
        ground=ground,
        label=label,
        fused=False,
    )
    strip = solids["buildings"]
    # Ground that is level with the foot in one point leaves two pieces that touch in a line.
    # A slightly higher cut separates them.
    for lift_mm in (0.0, *SEAMS_MM):
        solids["buildings"] = strip.trim_by_plane((0.0, 0.0, 1.0), base_mm + lift_mm)
        layers = {name: to_trimesh(solid) for name, solid in solids.items()}
        if _survives_file_roundtrip(layers["buildings"]):
            break
    return layers
