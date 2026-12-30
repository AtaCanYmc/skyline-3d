"""2.5D city block extrusion and manifold boolean fusion onto a base plate."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace

import numpy as np
import trimesh
from manifold3d import CrossSection, Manifold, Mesh, OpType
from shapely import set_precision
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

from skyline_3d.core.geometry import GRID_MM, extract_polygonal
from skyline_3d.core.normalize import NormalizationResult, NormalizedBuilding
from skyline_3d.core.plate import (
    BACK_TEXT_DEPTH_MM,
    FRAME_OVERLAP_MM,
    FRAME_RISE_MM,
    LABEL_RISE_MM,
    PlateStyle,
    Shape,
    back_layout,
    build_frame_body,
    build_keyhole,
    city_area,
    frame_text,
    plate_outline,
    route_area,
    validate_plate_style,
)
from skyline_3d.core.terrain import Ground, building_feet, water_groups

logger = logging.getLogger(__name__)

# Seam widths tried in order. A seam can, rarely, line up two unrelated corners into a
# pinched edge; a different width moves them apart.
SEAMS_MM = (0.005, 0.008, 0.013, 0.021)
# Shorter edges come from almost equal surfaces and can close up when a file is read.
# Later attempts remove longer ones, up to the seam width.
MIN_EDGES_MM = (0.0005, 0.002, 0.005, 0.008)
_STEP_OVERLAP_MM = 0.1
_RIM_REACH_MM = 0.06
PARK_HEIGHT_MM = 0.3
ROUTE_HEIGHT_MM = 0.6
# Cutting one building with another can leave flakes that are far too small to print.
MIN_PIECE_MM3 = 0.01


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


def extrude_polygon(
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
        solid = extrude_polygon(poly, z_bottom=z_bottom, height=height)
        if solid is not None:
            solids.append(solid)
    if not solids:
        return None
    fused = solids[0] if len(solids) == 1 else Manifold.batch_boolean(solids, OpType.Add)
    return None if fused.is_empty() else fused


def building_solids(
    building: NormalizedBuilding,
    *,
    z_bottom: float,
    base_mm: float,
    clip_box: Polygon | None = None,
    seam_overlap_mm: float = 0.0,
) -> list[Manifold]:
    """Extrude a footprint to its full height and cut it with the envelope of its roof."""
    top = base_mm + building.height_mm
    envelope = None
    if building.roof is not None:
        walls = top - building.roof.height_mm
        corners = [(x, y, walls + rise) for x, y, rise in building.roof.points]
        corners += [(x, y, z_bottom - 1.0) for x, y, _ in building.roof.points]
        envelope = Manifold.hull_points(np.asarray(corners, dtype=np.float64))
    solids: list[Manifold] = []
    footprint = building.geometry
    grown = footprint if clip_box is None else _offset_seam(footprint, seam_overlap_mm, clip_box)
    for poly in _iter_polygons(grown):
        solid = extrude_polygon(poly, z_bottom=z_bottom, height=top - z_bottom)
        if solid is None:
            logger.debug("Skipped empty extrusion for %s", building.osm_id)
            continue
        solids.append(solid if envelope is None else solid ^ envelope)
    return solids


def to_trimesh(solid: Manifold, min_edge_mm: float = MIN_EDGES_MM[0]) -> trimesh.Trimesh:
    """Convert a solid, without the edges that would collapse in a 32-bit mesh file."""
    mesh = _manifold_to_trimesh(solid.simplify(min_edge_mm))
    if mesh.volume < 0.0:
        mesh.invert()
    return mesh


def _ground_solid(ground: Ground, *, base_mm: float) -> Manifold:
    """Build the square block below the ground surface."""
    size = ground.heights.shape[0]
    axis = np.linspace(0.0, ground.width_mm, size)
    grid_x, grid_y = np.meshgrid(axis, axis)
    count = size * size
    top = np.column_stack([grid_x.ravel(), grid_y.ravel(), base_mm + ground.heights.ravel()])
    bottom = np.column_stack([grid_x.ravel(), grid_y.ravel(), np.zeros(count)])
    nodes = np.arange(count).reshape(size, size)
    a, b = nodes[:-1, :-1].ravel(), nodes[:-1, 1:].ravel()
    c, d = nodes[1:, 1:].ravel(), nodes[1:, :-1].ravel()
    surface = np.concatenate([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    rim = np.concatenate([nodes[0], nodes[1:, -1], nodes[-1, -2::-1], nodes[-2:0:-1, 0]])
    ahead = np.roll(rim, -1)
    walls = np.concatenate(
        [
            np.column_stack([rim, rim + count, ahead]),
            np.column_stack([ahead, rim + count, ahead + count]),
        ]
    )
    faces = np.concatenate([surface, surface[:, ::-1] + count, walls])
    solid = Manifold(
        Mesh(
            vert_properties=np.concatenate([top, bottom]).astype(np.float32),
            tri_verts=faces.astype(np.uint32),
        )
    )
    if solid.is_empty():
        raise RuntimeError("The ground surface produced an empty mesh.")
    if ground.step_mm == 0.0:
        return solid
    # Each step is the outline of the smooth ground at that height, one step thick.
    steps = [solid ^ Manifold.cube((ground.width_mm, ground.width_mm, base_mm))]
    for index in range(1, math.floor(ground.relief_mm / ground.step_mm + 1e-6) + 1):
        level = base_mm + index * ground.step_mm
        outline = solid.slice(level - 1e-4)
        if not outline.is_empty():
            step = Manifold.extrude(outline, level - base_mm + _STEP_OVERLAP_MM)
            steps.append(step.translate((0.0, 0.0, base_mm - _STEP_OVERLAP_MM)))
    return Manifold.batch_boolean(steps, OpType.Add)


def without_flakes(solid: Manifold) -> Manifold:
    """Drop loose pieces that are too small to print."""
    pieces = solid.decompose()
    kept = [piece for piece in pieces if piece.volume() >= MIN_PIECE_MM3]
    return solid if len(kept) == len(pieces) else Manifold.batch_boolean(kept, OpType.Add)


@dataclass(frozen=True, slots=True)
class _Site:
    """The surface that layers follow: a flat plate, or the ground above it."""

    base_mm: float
    clip_box: Polygon
    seam_mm: float
    ground: Ground | None = None
    solid: Manifold | None = None
    outline: Polygon | None = None

    def water_cut(
        self, geom: Polygon | MultiPolygon | None, *, depth: float, grow: float
    ) -> Manifold | None:
        """Return everything above the water bed, to be removed from the plate.

        The city area ends just inside a curved outline. The cut goes on to the outside, or a wall
        of a few microns would stay between the water and the edge.
        """
        cut = self.water(geom, depth=depth, above=None, grow=grow)
        if cut is None or geom is None or self.outline is None:
            return cut
        rim = self.clip_box.boundary.buffer(_RIM_REACH_MM / 5.0)
        solids = [cut]
        # One level per group of water, as in water().
        for group in [geom] if self.ground is None else water_groups(geom):
            level = 0.0 if self.ground is None else self.ground.range_below(group)[0]
            # Grown from the water itself, so the two cuts overlap and never meet at one point.
            # It follows the seam, so that the next attempt moves its corners too.
            distance = _RIM_REACH_MM + grow * self.seam_mm
            reach = group.intersection(rim).buffer(distance, quad_segs=2)
            outside = extract_polygonal(set_precision(reach, GRID_MM))
            for poly in _iter_polygons(outside):
                low = self.base_mm + level - depth
                solid = extrude_polygon(poly, z_bottom=low, height=self.ceiling_mm - low)
                if solid is not None:
                    solids.append(solid)
        return Manifold.batch_boolean(solids, OpType.Add)

    def slab(
        self, geom: Polygon | MultiPolygon | None, *, low: float, high: float, grow: float
    ) -> Manifold | None:
        """Return the layer between two offsets from the surface, grown by a number of seams."""
        flat = self.solid is None
        prism = _extrude_layer(
            geom,
            z_bottom=self.base_mm + low if flat else 0.0,
            height=high - low if flat else self.ceiling_mm,
            clip_box=self.clip_box,
            seam_overlap_mm=self.seam_mm * grow,
        )
        if self.solid is None or prism is None:
            return prism
        layer = (prism ^ self.solid.translate((0.0, 0.0, high))) - self.solid.translate(
            (0.0, 0.0, low)
        )
        return None if layer.is_empty() else layer

    @property
    def ceiling_mm(self) -> float:
        return self.base_mm + 1.0 + (0.0 if self.ground is None else self.ground.relief_mm)

    def water(
        self, geom: Polygon | MultiPolygon | None, *, depth: float, above: float | None, grow: float
    ) -> Manifold | None:
        """Return level water, or with above=None everything from its bed upwards."""
        if geom is None or geom.is_empty:
            return None
        if self.ground is None:
            return self.slab(geom, low=-depth, high=0.5 if above is None else above, grow=grow)
        solids = []
        for group in water_groups(geom):
            level = self.base_mm + self.ground.range_below(group)[0]
            top = self.ceiling_mm if above is None else level + above
            solids.append(
                _extrude_layer(
                    group,
                    z_bottom=level - depth,
                    height=top - level + depth,
                    clip_box=self.clip_box,
                    seam_overlap_mm=self.seam_mm * grow,
                )
            )
        solids = [solid for solid in solids if solid is not None]
        return Manifold.batch_boolean(solids, OpType.Add) if solids else None


def survives_file_roundtrip(mesh: trimesh.Trimesh) -> bool:
    """Check watertightness with coincident vertices merged, as mesh files are read back."""
    merged = mesh.copy()
    merged.merge_vertices()
    return bool(merged.is_watertight)


def _checked_style(
    normalized: NormalizationResult, *, base_mm: float, style: PlateStyle | None
) -> PlateStyle:
    if not normalized.buildings:
        raise ValueError("Cannot build mesh from an empty building set.")
    style = style or PlateStyle()
    validate_plate_style(style, width_mm=normalized.width_mm, base_mm=base_mm)
    return style


def _build_plate(
    normalized: NormalizationResult, *, base_mm: float, style: PlateStyle, ground: Ground | None
) -> tuple[Manifold, Manifold | None]:
    """Build the plate with its keyhole, and the bare ground solid if there is terrain."""
    outline = plate_outline(normalized.shape, normalized.width_mm)
    plate = extrude_polygon(outline, z_bottom=0.0, height=base_mm)
    if plate is None:
        raise RuntimeError("The plate outline produced an empty mesh.")
    surface = None
    if ground is not None:
        surface = _ground_solid(ground, base_mm=base_mm)
        plate = surface
        if normalized.shape != "square":
            column = extrude_polygon(
                outline, z_bottom=-1.0, height=base_mm + ground.relief_mm + 2.0
            )
            plate = surface ^ column
    keyhole, text = back_layout(style, shape=normalized.shape, width_mm=normalized.width_mm)
    if keyhole is not None:
        plate = plate - build_keyhole(keyhole)
    if text is not None:
        letters = [
            extrude_polygon(poly, z_bottom=-1.0, height=BACK_TEXT_DEPTH_MM + 1.0)
            for poly in _iter_polygons(text)
        ]
        plate = plate - Manifold.batch_boolean([s for s in letters if s is not None], OpType.Add)
    return plate, surface


def raised_text(texts: list[Polygon | MultiPolygon], top: float, *, fused: bool) -> Manifold:
    """Extrude letters on a flat surface, or slightly into it when they will be fused."""
    embed = 0.2 if fused else 0.0
    letters = [
        extrude_polygon(poly, z_bottom=top - embed, height=LABEL_RISE_MM + embed)
        for text in texts
        for poly in _iter_polygons(text)
    ]
    return Manifold.batch_boolean([s for s in letters if s is not None], OpType.Add)


def _build_trim(
    normalized: NormalizationResult, *, base_mm: float, style: PlateStyle, fused: bool
) -> dict[str, Manifold]:
    """Build the frame and its label, overlapping their neighbours when they will be fused."""
    if style.frame_mm == 0.0:
        return {}
    outline = plate_outline(normalized.shape, normalized.width_mm)
    opening = outline.buffer(-FRAME_OVERLAP_MM, join_style="mitre") if fused else outline
    top = base_mm + FRAME_RISE_MM
    if isinstance(normalized.shape, Polygon):
        # The hull of a chamfered block would fill the bays of a free outline.
        rim = Polygon(outline.buffer(style.frame_mm).exterior)
        body = extrude_polygon(set_precision(rim, GRID_MM), z_bottom=0.0, height=top)
    else:
        body = build_frame_body(outline, frame_mm=style.frame_mm, base_mm=base_mm)
    hole = extrude_polygon(opening, z_bottom=-1.0, height=top + 2.0)
    if body is None or hole is None:
        raise RuntimeError("The frame produced an empty mesh.")
    trim = {"frame": body - hole}
    texts: list[Polygon | MultiPolygon] = []
    if style.has_text:
        if isinstance(normalized.shape, Polygon):
            raise ValueError(
                "Text needs a frame with a named shape. It cannot be used with --area."
            )
        texts, _ = frame_text(style, shape=normalized.shape, width_mm=normalized.width_mm)
    if texts:
        trim["label"] = raised_text(texts, top, fused=fused)
    return trim


def to_plate_origin(style: PlateStyle, shape: Shape) -> tuple[float, float, float]:
    """Return the move that puts the corner of a framed or free plate at the origin."""
    west, south = shape.bounds[:2] if isinstance(shape, Polygon) else (0.0, 0.0)
    return (style.frame_mm - west, style.frame_mm - south, 0.0)


def _to_plate_origin(solid: Manifold, style: PlateStyle, shape: Shape) -> Manifold:
    move = to_plate_origin(style, shape)
    return solid.translate(move) if any(move) else solid


def build_blocks_mesh(
    normalized: NormalizationResult,
    *,
    base_mm: float = 2.5,
    style: PlateStyle | None = None,
    ground: Ground | None = None,
    recess_mm: float | None = None,
) -> trimesh.Trimesh:
    """Extrude normalized footprints and context layers into one watertight solid.

    Water is carved 0.6 mm deep unless recess_mm sets another depth.
    """
    style = _checked_style(normalized, base_mm=base_mm, style=style)
    for seam_mm, min_edge_mm in zip(SEAMS_MM, MIN_EDGES_MM, strict=True):
        mesh = _build_mesh(
            normalized,
            base_mm=base_mm,
            style=style,
            seam_overlap_mm=seam_mm,
            min_edge_mm=min_edge_mm,
            ground=ground,
            recess_mm=recess_mm,
        )
        if survives_file_roundtrip(mesh):
            break
        logger.debug("Pinched edge with %s mm seam, trying the next width", seam_mm)
    return mesh


def build_blocks_layers(
    normalized: NormalizationResult,
    *,
    base_mm: float = 2.5,
    style: PlateStyle | None = None,
    ground: Ground | None = None,
) -> dict[str, trimesh.Trimesh]:
    """Build separate watertight meshes per layer for multi-color 3MF printing."""
    style = _checked_style(normalized, base_mm=base_mm, style=style)
    for seam_mm, min_edge_mm in zip(SEAMS_MM, MIN_EDGES_MM, strict=True):
        layers = _build_layers(
            normalized,
            base_mm=base_mm,
            style=style,
            seam_overlap_mm=seam_mm,
            min_edge_mm=min_edge_mm,
            ground=ground,
        )
        if all(survives_file_roundtrip(mesh) for mesh in layers.values()):
            break
        logger.debug("Pinched edge with %s mm seam, trying the next width", seam_mm)
    return layers


def estimated_roofs(
    normalized: NormalizationResult,
    *,
    base_mm: float,
    style: PlateStyle,
    ground: Ground | None = None,
) -> trimesh.Trimesh | None:
    """Return the top surfaces of the buildings whose height is not in the map.

    They lie where the finished model has them, so a preview can tell these buildings from
    others that rise above them.
    """
    feet = building_feet(normalized.buildings, ground)
    corners: list[np.ndarray] = []
    for bldg, foot in zip(normalized.buildings, feet, strict=True):
        if bldg.height_source != "default":
            continue
        for solid in building_solids(bldg, z_bottom=base_mm + foot, base_mm=base_mm + foot):
            mesh = _manifold_to_trimesh(_to_plate_origin(solid, style, normalized.shape))
            corners.append(mesh.triangles[mesh.face_normals[:, 2] > 1e-3])
    if not corners:
        return None
    points = np.concatenate(corners).reshape(-1, 3)
    return trimesh.Trimesh(points, np.arange(len(points)).reshape(-1, 3))


def _build_mesh(
    normalized: NormalizationResult,
    *,
    base_mm: float,
    style: PlateStyle,
    seam_overlap_mm: float,
    min_edge_mm: float = MIN_EDGES_MM[0],
    ground: Ground | None = None,
    recess_mm: float | None = None,
) -> trimesh.Trimesh:
    base_plate, surface = _build_plate(normalized, base_mm=base_mm, style=style, ground=ground)
    clip_box = city_area(normalized.shape, normalized.width_mm)
    outline = None
    if normalized.shape != "square":
        outline = plate_outline(normalized.shape, normalized.width_mm)
    site = _Site(base_mm, clip_box, seam_overlap_mm, ground, surface, outline)

    # Each layer grows by its own number of seams. With equal growth, the corner of a building
    # and the corner of a recess could end in the same vertical line and pinch it.
    # Carve water and road recesses into the base plate for single-color relief readability.
    water_depth_mm = min(0.6, base_mm * 0.4) if recess_mm is None else recess_mm
    water_cut = site.water_cut(normalized.water, depth=water_depth_mm, grow=2.0)
    if water_cut is not None:
        base_plate = base_plate - water_cut

    road_cut = site.slab(normalized.roads, low=-min(0.3, base_mm * 0.25), high=0.5, grow=3.0)
    if road_cut is not None:
        base_plate = base_plate - road_cut

    # Embed buildings and parks into the base plate with a micron-scale seam overlap so
    # corner-touching footprints fuse cleanly without 4-face pinch edges in STL.
    embed_mm = min(0.2, base_mm * 0.5)
    solids: list[Manifold] = [base_plate]

    parks_solid = site.slab(normalized.parks, low=-embed_mm, high=PARK_HEIGHT_MM, grow=1.5)
    if parks_solid is not None:
        solids.append(parks_solid)

    # The route has to reach the bed of the water that it crosses.
    route_site = replace(site, clip_box=route_area(normalized.shape, normalized.width_mm))
    route_solid = route_site.slab(
        normalized.route,
        low=-min(0.6, base_mm * 0.4) - embed_mm,
        high=ROUTE_HEIGHT_MM,
        grow=2.5,
    )
    if route_solid is not None:
        solids.append(route_solid)

    feet = building_feet(normalized.buildings, ground)
    for bldg, foot in zip(normalized.buildings, feet, strict=True):
        # A raised building still has to reach the lowest ground below it.
        low = foot if ground is None else ground.range_below(bldg.geometry)[0]
        solids.extend(
            building_solids(
                bldg,
                z_bottom=base_mm + low - embed_mm,
                base_mm=base_mm + foot,
                clip_box=clip_box,
                seam_overlap_mm=seam_overlap_mm,
            )
        )

    solids.extend(_build_trim(normalized, base_mm=base_mm, style=style, fused=True).values())

    fused = Manifold.batch_boolean(solids, OpType.Add)
    if fused.is_empty():
        raise RuntimeError("Manifold boolean union produced an empty mesh.")

    return to_trimesh(_to_plate_origin(fused, style, normalized.shape), min_edge_mm)


def _build_layers(
    normalized: NormalizationResult,
    *,
    base_mm: float,
    style: PlateStyle,
    seam_overlap_mm: float,
    min_edge_mm: float = MIN_EDGES_MM[0],
    ground: Ground | None = None,
) -> dict[str, trimesh.Trimesh]:
    base_plate, surface = _build_plate(normalized, base_mm=base_mm, style=style, ground=ground)
    clip_box = city_area(normalized.shape, normalized.width_mm)
    outline = None
    if normalized.shape != "square":
        outline = plate_outline(normalized.shape, normalized.width_mm)
    site = _Site(base_mm, clip_box, seam_overlap_mm, ground, surface, outline)

    # Inlays shrink by the seam width so parts touching at one point separate instead of
    # sharing a non-manifold edge.
    solids: dict[str, Manifold] = {}

    water_depth_mm = min(0.6, base_mm * 0.4)
    water_inlay = site.water(normalized.water, depth=water_depth_mm, above=0.0, grow=-1.0)
    if water_inlay is not None:
        base_plate = base_plate - site.water_cut(normalized.water, depth=water_depth_mm, grow=-1.0)
        solids["water"] = water_inlay

    road_inlay = site.slab(normalized.roads, low=-min(0.3, base_mm * 0.25), high=0.0, grow=-1.0)
    if road_inlay is not None:
        base_plate = base_plate - road_inlay
        solids["roads"] = road_inlay

    parks_solid = site.slab(normalized.parks, low=0.0, high=PARK_HEIGHT_MM, grow=-1.0)
    if parks_solid is not None:
        solids["parks"] = parks_solid

    route_solid = site.slab(normalized.route, low=0.0, high=ROUTE_HEIGHT_MM, grow=-1.0)
    if route_solid is not None:
        solids["route"] = route_solid

    blocks: dict[str, list[Manifold]] = {"highlight": [], "buildings": []}
    # Buildings can overlap below roofs and on slopes. A highlighted one stays complete, and the
    # others are cut a seam wider. With equal growth, corners of both could end in the same line.
    below_ground = [] if surface is None else [surface]
    cutters: dict[str, list[Manifold]] = {"highlight": [], "buildings": []}
    feet = building_feet(normalized.buildings, ground)
    for bldg, foot in zip(normalized.buildings, feet, strict=True):
        below = 0.0 if ground is None else foot - ground.range_below(bldg.geometry)[0] + 0.2

        def grown(
            seams: float,
            bldg: NormalizedBuilding = bldg,
            foot: float = foot,
            below: float = below,
        ) -> list[Manifold]:
            return building_solids(
                bldg,
                z_bottom=base_mm + foot - below,
                base_mm=base_mm + foot,
                clip_box=clip_box,
                seam_overlap_mm=seam_overlap_mm * seams,
            )

        blocks["highlight" if bldg.highlighted else "buildings"].extend(grown(1.0))
        if bldg.highlighted:
            cutters["buildings"].extend(grown(2.0))

    if not any(blocks.values()):
        raise RuntimeError("No building solids produced for 3MF export.")

    solids["base"] = base_plate
    for name, group in blocks.items():
        if not group:
            continue
        fused = Manifold.batch_boolean(group, OpType.Add)
        cut = [fused, *below_ground, *cutters[name]]
        solid = without_flakes(Manifold.batch_boolean(cut, OpType.Subtract))
        if not solid.is_empty():
            solids[name] = solid
    solids.update(_build_trim(normalized, base_mm=base_mm, style=style, fused=False))
    return {
        name: to_trimesh(_to_plate_origin(solid, style, normalized.shape), min_edge_mm)
        for name, solid in solids.items()
    }
