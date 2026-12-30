"""AnimaSim: animal assets for robotics simulators."""

from .assets import (
    FORMATS,
    get_asset,
    get_fbx,
    get_glb,
    get_metadata,
    get_mjcf,
    get_osgb,
    get_urdf,
    get_usd,
    list_animals,
)

__version__ = "0.10.0"

__all__ = [
    "FORMATS",
    "get_asset",
    "get_fbx",
    "get_glb",
    "get_mjcf",
    "get_metadata",
    "get_osgb",
    "get_urdf",
    "get_usd",
    "list_animals",
]
