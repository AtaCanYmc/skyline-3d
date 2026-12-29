"""MCP server exposing the build and inspect operations to AI assistants over stdio."""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError as exc:
    raise SystemExit("MCP support is not installed. Run: pip install 'skyline-3d[mcp]'") from exc

from skyline_3d import __version__, core

server = MCPServer("skyline-3d", version=__version__)


@server.tool()
def build_model(
    lat: float,
    lon: float,
    out: str,
    radius_m: float = 500.0,
    width_mm: float = 160.0,
    base_mm: float = 2.5,
    z_scale: float = 1.0,
    layers: bool = False,
) -> dict[str, Any]:
    """Build a 3D-printable city model from OpenStreetMap buildings around a WGS84 point.

    Writes a watertight .stl or .3mf file to `out`, which must not exist yet. `layers` adds
    water, parks and roads. Returns mesh metrics in millimeters and building counts.
    """
    path = Path(out).expanduser().resolve()
    # The path is chosen by a model, so never let it replace a user's file.
    if path.exists():
        raise ToolError(f"Output already exists: {path}. Choose another path.")
    try:
        result = core.build_model(
            lat,
            lon,
            path,
            radius_m=radius_m,
            width_mm=width_mm,
            base_mm=base_mm,
            z_scale=z_scale,
            layers=layers,
        )
    except core.EXPECTED_ERRORS as exc:
        raise ToolError(str(exc)) from exc
    return {
        **result.report.to_dict(),
        "building_count": len(result.city.buildings),
        "filtered_count": result.city.filtered_count,
        "default_height_percent": round(result.default_height_percent, 1),
    }


@server.tool()
def inspect_model(path: str) -> dict[str, Any]:
    """Report watertightness, volume and dimensions of an existing .stl or .3mf file."""
    try:
        report = core.inspect_mesh(Path(path).expanduser().resolve(), allow_non_manifold=True)
    except core.EXPECTED_ERRORS as exc:
        raise ToolError(str(exc)) from exc
    return report.to_dict()


def main() -> None:
    """Run the server on stdio."""
    server.run()


if __name__ == "__main__":
    main()
