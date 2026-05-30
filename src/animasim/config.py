"""Animal registry and asset paths.

This module is the single extension point of the pipeline: adding a new animal is a
data change here, not a code change. All 12 animals in the Quaternius "Ultimate Animated
Animals" pack share one skeleton ("AnimalArmature") but split into two rig variants by
their animation clip set.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# --- Rig variants -----------------------------------------------------------------

RIG_HOOFED = "quadruped_hoofed"
RIG_CANINE = "quadruped_canine"

# Canonical animation clip names per rig, as they appear in the source glTF.
# Hoofed animals ship 13 clips; canines ship 12 (~9 shared). Validators check these.
RIG_CLIPS: dict[str, tuple[str, ...]] = {
    RIG_HOOFED: (
        "Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump",
        "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact1", "Idle_HitReact2",
        "Jump_toIdle", "Walk",
    ),
    RIG_CANINE: (
        "Attack", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2",
        "Idle_2_HeadLow", "Idle_HitReact1", "Idle_HitReact2", "Jump_ToIdle", "Walk",
    ),
}


@dataclass(frozen=True)
class Animal:
    """One source animal and the metadata needed to port it.

    real_height_m drives the uniform scale baked into every generated artifact (glb/osgb
    /mjcf/usd/fbx): the pipeline picks ``s = real_height_m / source_bbox_height``. bbox_m
    is the resulting world-space (width, length, height) and is also published in the
    esmini Pedestrian catalog.
    """

    name: str  # lowercase key used on the CLI, e.g. "deer"
    source_stem: str  # filename stem in the source pack, e.g. "Deer"
    rig: str  # RIG_HOOFED | RIG_CANINE
    real_height_m: float  # baked bbox height after scaling, metres (see _ANIMALS)
    bbox_m: tuple[float, float, float]  # (width, length, height) after scaling, metres

    @property
    def clips(self) -> tuple[str, ...]:
        return RIG_CLIPS[self.rig]

    @property
    def clip_count(self) -> int:
        return len(self.clips)


# real_height_m and bbox_m are the geometric-mean compromise between matching real-world
# head-top height and real-world head-and-body length under the pipeline's single uniform
# scale factor: ratios in the source meshes don't always match real proportions, so we
# split the difference instead of nailing one dimension and grossly missing the other.
_ANIMALS: tuple[Animal, ...] = (
    Animal("alpaca", "Alpaca", RIG_HOOFED, 1.69, (0.39, 1.33, 1.69)),
    Animal("bull", "Bull", RIG_HOOFED, 1.62, (0.93, 2.86, 1.62)),
    Animal("cow", "Cow", RIG_HOOFED, 1.50, (0.76, 2.64, 1.50)),
    Animal("deer", "Deer", RIG_HOOFED, 1.53, (0.51, 1.56, 1.53)),
    Animal("donkey", "Donkey", RIG_HOOFED, 1.42, (0.41, 1.68, 1.42)),
    Animal("horse", "Horse", RIG_HOOFED, 2.07, (0.60, 2.44, 2.07)),
    Animal("horse_white", "Horse_White", RIG_HOOFED, 2.07, (0.60, 2.44, 2.07)),
    Animal("stag", "Stag", RIG_HOOFED, 2.11, (1.00, 1.90, 2.11)),
    Animal("fox", "Fox", RIG_CANINE, 0.45, (0.19, 0.93, 0.45)),
    Animal("husky", "Husky", RIG_CANINE, 0.78, (0.24, 0.96, 0.78)),
    Animal("shibainu", "ShibaInu", RIG_CANINE, 0.53, (0.18, 0.71, 0.53)),
    Animal("wolf", "Wolf", RIG_CANINE, 0.80, (0.31, 1.57, 0.80)),
)

REGISTRY: dict[str, Animal] = {a.name: a for a in _ANIMALS}


def all_animals() -> tuple[Animal, ...]:
    return _ANIMALS


def get(name: str) -> Animal:
    """Look up an animal by name, raising a helpful error for unknown names."""
    try:
        return REGISTRY[name.lower()]
    except KeyError:
        known = ", ".join(REGISTRY)
        raise KeyError(f"Unknown animal {name!r}. Known animals: {known}") from None


# --- Paths ------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = REPO_ROOT / "assets"
VENDORED_SOURCE_DIR = ASSETS_DIR / "source"

# Installed wheels bundle the generated assets under animasim/_assets/; a checkout uses
# assets/generated/.
_BUNDLED_GENERATED = Path(__file__).resolve().parent / "_assets"
GENERATED_DIR = (
    _BUNDLED_GENERATED if (_BUNDLED_GENERATED / "mjcf").is_dir() else ASSETS_DIR / "generated"
)

# Source files are vendored in-repo (Git LFS) so the project never depends on upstream
# hosting. The original pack is only needed to add *new* animals; point at it with the
# ANIMASIM_SOURCE_PACK environment variable.
_SOURCE_KINDS: dict[str, tuple[str, str, str]] = {
    # kind: (vendored subdir, pack subdir, extension)
    "gltf": ("gltf", "glTF", ".gltf"),
    "obj": ("obj", "OBJ", ".obj"),
    "fbx": ("fbx", "FBX", ".fbx"),
}


def source_pack_dir() -> Path | None:
    """The original Quaternius pack directory from ANIMASIM_SOURCE_PACK, or None."""
    env = os.environ.get("ANIMASIM_SOURCE_PACK")
    return Path(env).expanduser() if env else None


def vendored_path(animal: Animal, kind: str) -> Path:
    vsub, _, ext = _SOURCE_KINDS[kind]
    return VENDORED_SOURCE_DIR / vsub / f"{animal.source_stem}{ext}"


def source_file(animal: Animal, kind: str, pack_override: Path | None = None) -> Path:
    """Resolve a source file: vendored copy first, else the source pack, else error."""
    vendored = vendored_path(animal, kind)
    if vendored.exists():
        return vendored
    _, psub, ext = _SOURCE_KINDS[kind]
    pack = Path(pack_override).expanduser() if pack_override else source_pack_dir()
    if pack is not None:
        candidate = pack / psub / f"{animal.source_stem}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"No {kind} source for {animal.name!r}: not vendored at "
        f"{vendored.relative_to(REPO_ROOT)} and ANIMASIM_SOURCE_PACK is unset or missing it. "
        "Vendored assets cover the committed animals; set ANIMASIM_SOURCE_PACK to the "
        "Quaternius pack directory to convert additional animals."
    )


# Generated artifacts are grouped by format (mirroring assets/source/<format>/), so each
# format is its own top-level dir under generated/. USD is itself a tree: animals/<animal>/
# holds per-animal meshes and rigs/<variant>/ is reserved for the planned shared rig library
# (one skeleton + clip set per rig variant), kept siblings so animal USD references
# ../../rigs/<variant>/ with clean relative paths. See the shared-quadruped-skeleton next
# step in CLAUDE.md.
def generated_glb(animal: Animal) -> Path:
    return GENERATED_DIR / "glb" / f"{animal.name}.glb"


def generated_osgb(animal: Animal) -> Path:
    return GENERATED_DIR / "osgb" / f"{animal.name}.osgb"


def generated_metadata(animal: Animal) -> Path:
    return GENERATED_DIR / "metadata" / f"{animal.name}.json"


def generated_fbx(animal: Animal) -> Path:
    # CARLA-ready static-mesh FBX (real-world scale, Z-up, origin at the feet), baked from
    # the vendored source FBX by platforms/carla/prep.sh.
    return GENERATED_DIR / "fbx" / f"{animal.name}.fbx"


def generated_mjcf(animal: Animal) -> Path:
    # A tree (like usd/): the MJCF plus one split mesh per material live together.
    return GENERATED_DIR / "mjcf" / animal.name / f"{animal.name}.xml"


def generated_usd(animal: Animal) -> Path:
    return GENERATED_DIR / "usd" / "animals" / animal.name / f"{animal.name}.usd"
