"""The test print for inlays must have the gaps that are written on it."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest
import trimesh
from manifold3d import Manifold, Mesh

from skyline_3d.core.export import validate_mesh
from skyline_3d.core.inlays import POCKET_DEPTH_MM, _offset, _solid

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts/build_inlay_gauge.py"

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="the package has no scripts")


@pytest.fixture(scope="module")
def gauge() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_inlay_gauge", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _manifold(mesh: trimesh.Trimesh) -> Manifold:
    return Manifold(Mesh(np.asarray(mesh.vertices, np.float32), np.asarray(mesh.faces, np.uint32)))


def test_every_pocket_has_its_gap(gauge: ModuleType) -> None:
    plate, _ = gauge.build_gauge()
    solid = _manifold(plate)
    floor = gauge.BASE_MM - POCKET_DEPTH_MM
    for index, gap_mm in enumerate(gauge.GAPS_MM):
        place = (gauge.PITCH_MM * (index + 0.5), gauge.PIECE_Y_MM, floor + 0.01)
        for grow, fits in ((gap_mm - 0.01, True), (gap_mm + 0.01, False)):
            outline = _offset(gauge.piece_outline(), grow)
            assert outline is not None
            piece = _manifold(_solid(outline, POCKET_DEPTH_MM)).translate(place)
            assert ((solid ^ piece).volume() < 1e-3) is fits, (gap_mm, grow)


def test_saved_file_is_current_and_watertight(gauge: ModuleType) -> None:
    saved = trimesh.load(ROOT / gauge.OUT)
    assert validate_mesh(saved, path=gauge.OUT).is_watertight
    plate, piece = gauge.build_gauge()
    assert plate.is_watertight and piece.is_watertight
    assert saved.volume == pytest.approx(plate.volume + 2.0 * piece.volume, rel=1e-4)
    assert saved.volume > 0.0
