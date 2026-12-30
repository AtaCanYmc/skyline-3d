"""Groups of related options for build_model(). Every field is named like its keyword."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from skyline_3d.core.normalize import DEFAULT_HEIGHT_M


@dataclass(frozen=True, slots=True, kw_only=True)
class PlateOptions:
    """Size, outline and finishing of the base. The label also works on a skyline."""

    width_mm: float = 160.0
    base_mm: float = 2.5
    shape: str = "square"
    frame_mm: float = 0.0
    label: str | None = None
    sublabel: str | None = None
    north_arrow: bool = False
    scale_bar: bool = False
    wall_mount: bool = False
    engrave_credit: bool = False
    inlay_gap_mm: float = 0.0


@dataclass(frozen=True, slots=True, kw_only=True)
class BuildingOptions:
    """Heights and wall limits of the buildings."""

    z_scale: float = 1.0
    min_wall_mm: float = 0.8
    min_tower_mm: float = 0.0
    default_height_m: float = DEFAULT_HEIGHT_M
    estimate_heights: bool = False
    vary_default_height: bool = False
    highlight: Collection[str] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class TerrainOptions:
    """Shape of the ground. Passing this group turns the terrain on."""

    terrain: bool = True
    terrain_scale: float = 1.0
    terrain_style: str = "smooth"
    terrain_step_mm: float = 1.0


@dataclass(frozen=True, slots=True, kw_only=True)
class SkylineOptions:
    """View and thickness of a skyline. Passing this group selects the horizon mode."""

    mode: str = "horizon"
    bearing_deg: float = 0.0
    depth_mm: float = 6.0


@dataclass(frozen=True, slots=True, kw_only=True)
class TileOptions:
    """Layout of the tiles, such as "2x3", or "auto" together with the size of the bed."""

    tiles: str = "auto"
    bed: str | None = None
    tile_holes: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DataOptions:
    """Where the map data comes from."""

    data: Path | None = None
    input_osm: Path | None = None
    cache_dir: Path | None = None
    use_cache: bool = True


ModelOptions = (
    PlateOptions | BuildingOptions | TerrainOptions | SkylineOptions | TileOptions | DataOptions
)
