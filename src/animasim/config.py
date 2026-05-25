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

    real_height_m and bbox_m are approximate real-world dimensions (the source models are
    ~3x oversized and unitless). They drive scale-to-meters in the pipeline and the esmini
    ``scaleMode=ModelToBB`` bounding box. Approximations are fine for a proof-of-concept.
    """

    name: str  # lowercase key used on the CLI, e.g. "deer"
    source_stem: str  # filename stem in the source pack, e.g. "Deer"
    rig: str  # RIG_HOOFED | RIG_CANINE
    real_height_m: float  # approx standing height (top of head), metres
    bbox_m: tuple[float, float, float]  # (width, length, height), metres

    @property
    def clips(self) -> tuple[str, ...]:
        return RIG_CLIPS[self.rig]

    @property
    def clip_count(self) -> int:
        return len(self.clips)


# Approximate dimensions; refine per-animal as needed. Deer (the pilot) is measured-ish.
_ANIMALS: tuple[Animal, ...] = (
    Animal("alpaca", "Alpaca", RIG_HOOFED, 1.50, (0.45, 1.30, 1.50)),
    Animal("bull", "Bull", RIG_HOOFED, 1.50, (0.70, 2.40, 1.50)),
    Animal("cow", "Cow", RIG_HOOFED, 1.50, (0.70, 2.40, 1.50)),
    Animal("deer", "Deer", RIG_HOOFED, 1.40, (0.50, 1.80, 1.40)),
    Animal("donkey", "Donkey", RIG_HOOFED, 1.25, (0.50, 1.80, 1.25)),
    Animal("horse", "Horse", RIG_HOOFED, 1.60, (0.60, 2.40, 1.60)),
    Animal("horse_white", "Horse_White", RIG_HOOFED, 1.60, (0.60, 2.40, 1.60)),
    Animal("stag", "Stag", RIG_HOOFED, 1.50, (0.50, 1.90, 1.50)),
    Animal("fox", "Fox", RIG_CANINE, 0.50, (0.20, 0.90, 0.50)),
    Animal("husky", "Husky", RIG_CANINE, 0.60, (0.30, 1.10, 0.60)),
    Animal("shibainu", "ShibaInu", RIG_CANINE, 0.40, (0.25, 0.80, 0.40)),
    Animal("wolf", "Wolf", RIG_CANINE, 0.80, (0.35, 1.30, 0.80)),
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
GENERATED_DIR = ASSETS_DIR / "generated"

# Default location of the original (un-vendored) Quaternius pack on this machine.
_DEFAULT_PACK = (
    Path.home()
    / "Downloads"
    / "Ultimate Animated Animals - July 2021-20260525T041324Z-3-001"
    / "Ultimate Animated Animals - July 2021"
)


def source_pack_dir() -> Path:
    """Original source pack dir, overridable via ANIMASIM_SOURCE_PACK."""
    env = os.environ.get("ANIMASIM_SOURCE_PACK")
    return Path(env).expanduser() if env else _DEFAULT_PACK


def source_gltf(animal: Animal) -> Path:
    """Resolve the source glTF for an animal.

    Prefer the vendored copy (assets/source/gltf/) so conversions reproduce offline; fall
    back to the original pack (or ANIMASIM_SOURCE_PACK).
    """
    vendored = VENDORED_SOURCE_DIR / "gltf" / f"{animal.source_stem}.gltf"
    if vendored.exists():
        return vendored
    return source_pack_dir() / "glTF" / f"{animal.source_stem}.gltf"


def generated_dir(animal: Animal) -> Path:
    return GENERATED_DIR / animal.name
