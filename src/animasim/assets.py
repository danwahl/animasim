"""Locate bundled animal assets by name and format.

The installed package bundles the generated assets, so consumers resolve a
path with one call and hand it to their simulator::

    from animasim import get_usd, get_mjcf, get_urdf, list_animals

    import mujoco
    model = mujoco.MjModel.from_xml_path(str(get_mjcf("deer")))

    # Isaac Sim
    add_reference_to_stage(usd_path=str(get_usd("deer")), prim_path="/World/Deer")

Every getter returns a :class:`pathlib.Path` to a real file on disk. The CARLA cooked
package is distributed separately as a GitHub Release asset (too large to bundle).
"""

from __future__ import annotations

from pathlib import Path

from . import config

_RESOLVERS = {
    "glb": config.generated_glb,
    "osgb": config.generated_osgb,
    "usd": config.generated_usd,
    "mjcf": config.generated_mjcf,
    "urdf": config.generated_urdf,
    "fbx": config.generated_fbx,
    "metadata": config.generated_metadata,
}

FORMATS: tuple[str, ...] = tuple(_RESOLVERS)

# Formats whose asset is a tree: the entry file references meshes or clips beside it.
_TREE_FORMATS = ("mjcf", "urdf", "usd")


def list_animals() -> list[str]:
    """Names of the animals in the pack, in registry order."""
    return [a.name for a in config.all_animals()]


def get_asset(name: str, fmt: str) -> Path:
    """Path to ``name``'s asset in ``fmt`` (one of :data:`FORMATS`).

    Raises ``KeyError`` for an unknown animal, ``ValueError`` for an unknown format, and
    ``FileNotFoundError`` if the artifact is absent, or is or contains Git LFS pointers because a
    source checkout skipped ``git lfs pull``.
    """
    try:
        resolver = _RESOLVERS[fmt]
    except KeyError:
        raise ValueError(f"Unknown format {fmt!r}. Known formats: {', '.join(FORMATS)}") from None
    path = resolver(config.get(name))
    if not path.exists():
        raise FileNotFoundError(
            f"No {fmt} asset for {name!r} at {path}. In a source checkout run `git lfs pull`."
        )
    files = [f for f in path.parent.rglob("*") if f.is_file()] if fmt in _TREE_FORMATS else [path]
    shared = {
        "usd": ["usd/materials", "textures"],
        "mjcf": ["textures"],
        "osgb": ["textures"],
        "urdf": [f"mjcf/{name}", "textures"],
    }
    for d in shared.get(fmt, []):  # the materials and textures every animal references
        files += [f for f in (config.GENERATED_DIR / d).rglob("*") if f.is_file()]
    pointers = [f for f in files if config.is_lfs_pointer(f)]
    if pointers:
        raise FileNotFoundError(
            f"The {fmt} asset for {name!r} has {len(pointers)} Git LFS pointer(s) in place of "
            f"files, e.g. {pointers[0]}. In a source checkout run `git lfs pull`."
        )
    return path


def get_glb(name: str) -> Path:
    """glTF-binary mesh + animation clips (interchange / Blender / web)."""
    return get_asset(name, "glb")


def get_osgb(name: str) -> Path:
    """OpenSceneGraph mesh for esmini. It reads its fur texture from ``../textures``."""
    return get_asset(name, "osgb")


def get_urdf(name: str) -> Path:
    """URDF model (SAPIEN, PyBullet and other URDF readers), the MJCF's twin: the same meshes,
    read from ``mjcf/<name>/``, and collider. Copy the whole asset tree, not one folder."""
    return get_asset(name, "urdf")


def get_usd(name: str) -> Path:
    """UsdSkel asset (mesh + one SkelAnimation per clip) for Isaac Sim / USD tools."""
    return get_asset(name, "usd")


def get_mjcf(name: str, skinned: bool = False) -> Path:
    """MJCF model for MuJoCo, beside its meshes: one rigid body, or with ``skinned`` the
    animated model, posed by ``animasim.mujoco.Animation``. Its fur texture is shared by every
    animal in ``textures/`` two levels up, so copy the whole asset tree, not one animal's
    folder."""
    path = get_asset(name, "mjcf")
    return path.with_name(f"{path.stem}_skin.xml") if skinned else path


def get_fbx(name: str) -> Path:
    """CARLA-ready static-mesh FBX (real-world scale, Z-up, origin at the feet)."""
    return get_asset(name, "fbx")


def get_metadata(name: str) -> Path:
    """Per-animal metadata JSON (baked scale factor, source bbox)."""
    return get_asset(name, "metadata")
