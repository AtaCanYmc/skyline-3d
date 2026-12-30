"""Tests for the MCP server through a real stdio client session."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from skyline_3d import mcp as mcp_module
from skyline_3d.core import osm
from skyline_3d.core.places import NamedArea, Place

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_overpass.json"
PLACE = {"lat": 38.4237, "lon": 27.1428, "radius_m": 200.0}


@pytest.fixture(autouse=True)
def offline_osm(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = osm.fetch_overpass_payload(38.4237, 27.1428, 200.0, fixture_path=FIXTURE_PATH)
    monkeypatch.setattr(osm, "fetch_overpass_payload", lambda *args, **kwargs: payload)


@pytest.mark.parametrize(("name", "layers"), [("city.stl", False), ("city.3mf", True)])
def test_build_then_inspect(name: str, layers: bool, tmp_path: Path) -> None:
    out = tmp_path / name
    built = mcp_module.build_model(**PLACE, out=str(out), layers=layers)
    assert built["path"] == str(out.resolve())
    assert built["building_count"] == 4

    inspected = mcp_module.inspect_model(str(out))
    assert inspected["is_watertight"] is True
    assert inspected["volume_mm3"] == pytest.approx(built["volume_mm3"], rel=1e-4)


def test_build_never_overwrites_a_file(tmp_path: Path) -> None:
    existing = tmp_path / "city.stl"
    existing.write_text("keep me", encoding="utf-8")
    with pytest.raises(ToolError, match="already exists"):
        mcp_module.build_model(**PLACE, out=str(existing))
    assert existing.read_text(encoding="utf-8") == "keep me"


def test_expected_failures_become_tool_errors(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="Unsupported output format"):
        mcp_module.build_model(**PLACE, out=str(tmp_path / "city.obj"))
    with pytest.raises(ToolError, match="not found"):
        mcp_module.inspect_model(str(tmp_path / "missing.stl"))


def test_stdio_server_lists_and_runs_tools(tmp_path: Path) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def talk() -> tuple[set[str], Any]:
        params = StdioServerParameters(command=sys.executable, args=["-m", "skyline_3d.mcp"])
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            tools = await session.list_tools()
            missing = str(tmp_path / "missing.stl")
            result = await session.call_tool("inspect_model", {"path": missing})
            return {tool.name for tool in tools.tools}, result

    names, result = asyncio.run(asyncio.wait_for(talk(), timeout=30))
    assert names == {"build_model", "find_place", "inspect_model"}
    assert result.is_error
    assert "Mesh file not found" in result.content[0].text


def test_core_and_cli_do_not_need_the_mcp_package() -> None:
    code = (
        "import sys; sys.modules['mcp'] = None\n"
        "import skyline_3d.cli\n"
        "try:\n    import skyline_3d.mcp\n"
        "except SystemExit as exc:\n    print(exc)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert "skyline-3d[mcp]" in done.stdout


def test_preview_and_print_checks(tmp_path: Path) -> None:
    out, page = tmp_path / "city.3mf", tmp_path / "city.html"
    mcp_module.build_model(
        **PLACE, out=str(out), layers=True, engrave_credit=True, preview=str(page)
    )
    checks = mcp_module.inspect_model(str(out), bed="220x220x250")["print"]
    assert checks["fits_bed"] is True
    assert set(checks["part_volumes_mm3"]) >= {"base", "buildings"}
    with pytest.raises(ToolError, match="already exists"):
        mcp_module.build_model(**PLACE, out=str(tmp_path / "new.stl"), preview=str(page))
    with pytest.raises(ToolError, match="Invalid bed size"):
        mcp_module.inspect_model(str(out), bed="big")


def test_find_place(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from skyline_3d.core import places

    monkeypatch.setattr(places, "DEFAULT_CACHE_DIR", tmp_path)
    answer = b'[{"display_name":"Galata","lat":"41","lon":"29","osm_type":"way","osm_id":7}]'
    monkeypatch.setattr(places, "_request", lambda url, timeout: answer)
    expected = {"name": "Galata", "lat": 41.0, "lon": 29.0, "osm_id": "way/7"}
    assert mcp_module.find_place("Galata") == expected
    with pytest.raises(ToolError, match="empty"):
        mcp_module.find_place("")


def test_terrain_reports_its_relief_and_credit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slope = np.tile(np.arange(31.0) * 4.0, (31, 1))
    monkeypatch.setattr("skyline_3d.core.pipeline.fetch_elevation", lambda *args, **kwargs: slope)
    built = mcp_module.build_model(**PLACE, out=str(tmp_path / "hill.stl"), terrain=True)
    assert built["terrain_relief_mm"] > 10.0
    assert "Copernicus" in built["terrain_credit"]
    flat = mcp_module.build_model(**PLACE, out=str(tmp_path / "flat.stl"))
    assert flat["terrain_relief_mm"] == 0.0
    assert flat["terrain_credit"] is None


def test_build_by_area_name(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    place = Place("Konak", PLACE["lat"], PLACE["lon"], "relation/7")
    west, south, east, north = 27.141, 38.422, 27.1445, 38.425
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    border = NamedArea(place, {"type": "Polygon", "coordinates": [ring]})
    monkeypatch.setattr(mcp_module.core, "find_area", lambda name: border)
    built = mcp_module.build_model(out=str(tmp_path / "a.stl"), area_name="Konak")
    assert built["is_watertight"] is True
    assert built["area_place"]["osm_id"] == "relation/7"
    with pytest.raises(ToolError, match="Use either area or area_name"):
        mcp_module.build_model(out=str(tmp_path / "b.stl"), area_name="Konak", area="a.geojson")


def test_automatic_tiles_never_replace_a_tile(tmp_path: Path) -> None:
    (tmp_path / "c-r2c1.stl").write_text("mine")
    with pytest.raises(ToolError, match="already exists"):
        mcp_module.build_model(
            **PLACE, out=str(tmp_path / "c.stl"), tiles="auto", bed="100x100x100"
        )
    assert (tmp_path / "c-r2c1.stl").read_text() == "mine"


def test_inlays_never_replace_existing_inlay_file(tmp_path: Path) -> None:
    (tmp_path / "d-water.stl").write_text("mine")
    with pytest.raises(ToolError, match="already exists"):
        mcp_module.build_model(**PLACE, out=str(tmp_path / "d.stl"), layers=True, inlay_gap_mm=0.15)
    assert (tmp_path / "d-water.stl").read_text() == "mine"
