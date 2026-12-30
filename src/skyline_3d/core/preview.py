"""Previews: a top-down SVG drawing and a 3D page that opens in a browser."""

from __future__ import annotations

import base64
import html
import json
import zlib
from pathlib import Path
from string import Template
from typing import Any

import manifold3d
import numpy as np
import shapely
import trimesh
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient

from skyline_3d.core.normalize import NormalizationResult
from skyline_3d.core.palette import PALETTES
from skyline_3d.core.plate import plate_outline
from skyline_3d.core.render import hex_to_rgb, view_angles

PREVIEW_SUFFIXES = (".svg", ".html", ".png")
_TEMPLATE = Path(__file__).with_name("viewer.html")


def validate_preview_path(path: Path) -> str:
    """Return the preview format, or reject an unknown file extension."""
    suffix = path.suffix.lower()
    if suffix not in PREVIEW_SUFFIXES:
        raise ValueError(
            f"Unsupported preview format {suffix!r}. "
            f"Expected one of: {', '.join(PREVIEW_SUFFIXES)}."
        )
    return suffix.lstrip(".")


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
    parts = _svg_polygons(plate_outline(normalized.shape, w), height_mm=h, fill="#f8fafc")

    parts.extend(_svg_polygons(normalized.water, height_mm=h, fill="#60a5fa", opacity=0.8))
    parts.extend(_svg_polygons(normalized.parks, height_mm=h, fill="#86efac", opacity=0.85))
    parts.extend(_svg_polygons(normalized.roads, height_mm=h, fill="#cbd5e1", opacity=0.9))

    parts.extend(_svg_polygons(normalized.route, height_mm=h, fill="#dc2626"))

    for bldg in normalized.buildings:
        fill = "#2563eb" if bldg.height_source != "default" else "#475569"
        if bldg.highlighted:
            fill = "#f59e0b"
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
    turn = normalized.rotate_deg % 360.0
    north = "N ↑" if turn == 0.0 else f"N ↻ {turn:g}°"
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
        f"{north} · blue=tagged height · gray=default · green=park · light-blue=water</text>"
    )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.2f} {h:.2f}" '
        f'width="800" height="800">\n' + "\n".join(parts) + "\n</svg>\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    return out_path


def _triangles(area: BaseGeometry) -> tuple[np.ndarray, np.ndarray]:
    """Return the corners and the triangles of a flat area."""
    corners, triangles, count = [np.empty((0, 2))], [np.empty((0, 3), dtype=np.int64)], 0
    for polygon in shapely.get_parts(area):
        rings = [orient(polygon).exterior, *orient(polygon).interiors]
        points = [np.asarray(ring.coords)[:-1] for ring in rings]
        triangles.append(np.asarray(manifold3d.triangulate(points)) + count)
        corners += points
        count += sum(len(ring) for ring in points)
    return np.concatenate(corners), np.concatenate(triangles)


def render_preview_html(
    layers: dict[str, trimesh.Trimesh],
    out_path: Path,
    *,
    colors: dict[str, str],
    title: str,
    credit: str,
    heights: str = "",
    estimated: BaseGeometry | None = None,
) -> Path:
    """Write one self-contained page that shows the model in 3D without a network.

    Heights is added to the size and tells where the heights come from. Estimated covers the
    buildings whose height is not in the map, in the coordinates of the model. The page can
    mark them.
    """
    if not layers:
        raise ValueError("Cannot render HTML preview for an empty model.")
    bounds = np.array([mesh.bounds for mesh in layers.values()])
    low, high = bounds[:, 0].min(axis=0), bounds[:, 1].max(axis=0)
    size = high - low
    max_extent = float(size.max())
    if max_extent <= 0.0:
        raise ValueError("Cannot render HTML preview for a zero-size model.")
    # 16-bit coordinates keep the page small and are finer than any printer.
    step = max_extent / 65535.0
    blob = bytearray()
    entries = []
    for name, mesh in layers.items():
        positions = np.clip(np.round((mesh.vertices - low) / step), 0, 65535).astype("<u2")
        entry: dict[str, Any] = {"name": name, "color": hex_to_rgb(colors[name])}
        entry |= {"vertices": len(positions), "indices": int(mesh.faces.size)}
        entry["positionOffset"] = len(blob)
        blob += positions.tobytes()
        blob += b"\0" * (-len(blob) % 4)
        entry["indexOffset"] = len(blob)
        blob += mesh.faces.astype("<u4").tobytes()
        entries.append(entry)
    mask = None
    if estimated is not None:
        # Buildings that touch share triangles, so the page marks an area and not triangles.
        corners, triangles = _triangles(estimated)
        flat = np.zeros((len(corners), 3))
        flat[:, :2] = corners - low[:2]
        mask = {"vertices": len(corners), "indices": int(triangles.size)}
        blob += b"\0" * (-len(blob) % 4)
        mask["positionOffset"] = len(blob)
        blob += np.clip(np.round(flat / step), 0, 65535).astype("<u2").tobytes()
        blob += b"\0" * (-len(blob) % 4)
        mask["indexOffset"] = len(blob)
        blob += triangles.astype("<u4").tobytes()
    yaw, pitch = view_angles(size)
    model = {
        "size": size.tolist(),
        "step": step,
        "yaw": yaw,
        "pitch": pitch,
        "layers": entries,
        "estimated": mask,
        "palettes": {
            palette: {name: hex_to_rgb(tones.get(name, colors[name])) for name in layers}
            for palette, tones in PALETTES.items()
        },
        "data": base64.b64encode(zlib.compress(bytes(blob), 9)).decode("ascii"),
    }
    page = Template(_TEMPLATE.read_text(encoding="utf-8")).substitute(
        title=html.escape(title),
        details=html.escape(f"{size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm{heights}"),
        credit=html.escape(credit),
        model=json.dumps(model).replace("</", "<\\/"),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    return out_path
