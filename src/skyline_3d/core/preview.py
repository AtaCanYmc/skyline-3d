"""Top-down SVG preview of a normalized city."""

from __future__ import annotations

from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon

from skyline_3d.core.normalize import NormalizationResult
from skyline_3d.core.plate import plate_outline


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
