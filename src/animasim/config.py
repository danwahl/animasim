"""Animal registry and asset paths.

Each animal records the pack it came from (``Source``: author, URL, licence, download
date) and the rig it is animated with (``Rig``: skeleton root and clip names). Ten of
Quaternius's "Ultimate Animated Animals" share one skeleton ("AnimalArmature") and split
into two rigs by clip set; the rat and spider are single Quaternius models from Poly Pizza.
The chicken is AnimaSim's own, built by scripts/animals/build_chicken.py.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# --- Sources and rigs ---------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """An upstream asset pack, and the terms its files are redistributed under."""

    key: str  # directory under assets/source/ holding this pack's vendored files
    title: str
    author: str
    url: str
    licence: str  # SPDX identifier
    retrieved: str  # ISO date the pack was downloaded
    animated: str = "gltf"  # source format carrying the skeleton and clips
    # Formats the pack ships per animal. The pipeline exports an OBJ from the animated
    # source when there is none, and CARLA bakes from the animated source when there is no
    # FBX.
    formats: tuple[str, ...] = ("gltf", "obj", "fbx")


@dataclass(frozen=True)
class Rig:
    """A skeleton and the animation clips authored for it, as named in the source glTF."""

    name: str
    skeleton: str  # name of the skeleton's root node
    clips: tuple[str, ...]
    # Joints whose vertices are left out of the trunk's collider (animasim.hulls), by
    # pattern: the legs below the thigh and upper arm, the tail past its base, the ears.
    limbs: str


QUATERNIUS_UAA = Source(
    key="quaternius_uaa",
    title="Ultimate Animated Animals",
    author="Quaternius",
    url="https://quaternius.com/packs/ultimateanimatedanimals.html",
    licence="CC0-1.0",
    retrieved="2026-05-25",
)

# Poly Pizza hosts single models, so each is its own Source; they share one directory.
POLY_PIZZA_RAT = Source(
    key="polypizza",
    title="Rat",
    author="Quaternius",
    url="https://poly.pizza/m/iltq5bVNaV",
    licence="CC0-1.0",
    retrieved="2026-12-01",
    animated="glb",
    formats=("glb",),
)
POLY_PIZZA_SPIDER = Source(
    key="polypizza",
    title="Spider",
    author="Quaternius",
    url="https://poly.pizza/m/yRYJiAJyiM",
    licence="CC0-1.0",
    retrieved="2026-12-01",
    animated="glb",
    formats=("glb",),
)

# Built by scripts/animals/build_chicken.py; the vendored glb is the script's output.
ANIMASIM_CHICKEN = Source(
    key="animasim",
    title="Chicken",
    author="AnimaSim",
    url="https://github.com/danwahl/animasim",
    licence="MIT",
    retrieved="2026-12-31",
    animated="glb",
    formats=("glb",),
)

# AnimalArmature's forelegs run FrontShoulder, FrontUpperLeg, FrontLowerLeg and its hind
# legs BackShoulder, BackLeg, BackUpperLeg, BackLowerLeg; IK targets and poles weigh nothing.
_QUADRUPED_LIMBS = r"LowerLeg|BackUpperLeg|Tail[2-9]|Ear|^IK|^FF|Pole"

# Hoofed animals ship 13 clips and canines 12, about 9 of them shared.
RIG_HOOFED = Rig(
    "quadruped_hoofed",
    "AnimalArmature",
    (
        "Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump",
        "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact1", "Idle_HitReact2",
        "Jump_toIdle", "Walk",
    ),
    _QUADRUPED_LIMBS,
)
RIG_CANINE = Rig(
    "quadruped_canine",
    "AnimalArmature",
    (
        "Attack", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2",
        "Idle_2_HeadLow", "Idle_HitReact1", "Idle_HitReact2", "Jump_ToIdle", "Walk",
    ),
    _QUADRUPED_LIMBS,
)

RIG_CHICKEN = Rig(
    "chicken",
    "ChickenArmature",
    (
        "Attack", "Death", "Eating", "Flap", "Idle", "Idle_2", "Jump", "Preen", "Run",
        "Scratch", "Sit", "Walk",
    ),
    r"Tibia|Metatarsus|Toes|HindToe|Wing|Tail",  # the legs below the thigh, and the feathers
)

RIG_RAT = Rig(
    "rat",
    "RatArmature",
    tuple(f"RatArmature|Rat_{c}" for c in ("Attack", "Death", "Idle", "Jump", "Run", "Walk")),
    r"LowLeg|Foot|Tail[2-9]",  # legs run Leg, UpLeg, LowLeg, Foot
)
RIG_SPIDER = Rig(
    "spider",
    "SpiderArmature",
    tuple(f"SpiderArmature|Spider_{c}" for c in ("Attack", "Death", "Idle", "Jump", "Walk")),
    r"Leg|Foot",  # all eight legs: the trunk is the cephalothorax and abdomen
)


@dataclass(frozen=True)
class Animal:
    """One source animal and the metadata needed to port it.

    real_height_m drives the uniform scale baked into every generated artifact (glb/osgb
    /mjcf/usd/fbx): the pipeline picks ``s = real_height_m / source_bbox_height``. bbox_m
    is the resulting world-space (width, length, height) and is also published in the
    esmini Pedestrian catalog.
    """

    name: str  # lowercase key used on the CLI, e.g. "deer"
    source: Source
    source_stem: str  # filename stem in the source pack, e.g. "Deer"
    rig: Rig
    real_height_m: float  # baked bbox height after scaling, metres (see _ANIMALS)
    bbox_m: tuple[float, float, float]  # (width, length, height) after scaling, metres
    mass_kg: float  # a typical adult's: what it weighs in simulation, and its injury scale

    @property
    def clips(self) -> tuple[str, ...]:
        return self.rig.clips

    @property
    def clip_count(self) -> int:
        return len(self.clips)


# mass_kg is a typical adult's (deer: a white-tailed deer; stag: a red deer stag; spider: a
# giant house spider), not the mesh's volume: the stylised meshes run up to 1.8x heavier.
# real_height_m and bbox_m are the geometric-mean compromise between matching real-world
# head-top height and real-world length (nose to tail tip, when the mesh has a tail) under
# the pipeline's single uniform scale factor: ratios in the source meshes don't always
# match real proportions, so we split the difference instead of nailing one dimension and
# grossly missing the other.
_ANIMALS: tuple[Animal, ...] = (
    Animal("alpaca", QUATERNIUS_UAA, "Alpaca", RIG_HOOFED, 1.69, (0.39, 1.33, 1.69), 65),
    Animal("cow", QUATERNIUS_UAA, "Cow", RIG_HOOFED, 1.50, (0.76, 2.64, 1.50), 600),
    Animal("deer", QUATERNIUS_UAA, "Deer", RIG_HOOFED, 1.53, (0.51, 1.56, 1.53), 70),
    Animal("donkey", QUATERNIUS_UAA, "Donkey", RIG_HOOFED, 1.42, (0.41, 1.68, 1.42), 250),
    Animal("horse", QUATERNIUS_UAA, "Horse", RIG_HOOFED, 2.07, (0.60, 2.44, 2.07), 500),
    Animal("stag", QUATERNIUS_UAA, "Stag", RIG_HOOFED, 2.11, (1.00, 1.90, 2.11), 190),
    Animal("fox", QUATERNIUS_UAA, "Fox", RIG_CANINE, 0.45, (0.19, 0.93, 0.45), 6),
    Animal("husky", QUATERNIUS_UAA, "Husky", RIG_CANINE, 0.78, (0.24, 0.96, 0.78), 23),
    Animal("shibainu", QUATERNIUS_UAA, "ShibaInu", RIG_CANINE, 0.53, (0.18, 0.71, 0.53), 10),
    Animal("wolf", QUATERNIUS_UAA, "Wolf", RIG_CANINE, 0.80, (0.31, 1.57, 0.80), 40),
    # A white laying hen, to the top of her comb.
    Animal("chicken", ANIMASIM_CHICKEN, "Chicken", RIG_CHICKEN, 0.416, (0.20, 0.40, 0.416), 2.0),
    # Brown rat (0.10 m tall, 0.40 m with tail) and a large house spider (20 mm standing,
    # 60 mm front to back). Given to the millimetre: at this size, two decimals would be off
    # by 5-10%.
    Animal("rat", POLY_PIZZA_RAT, "Rat", RIG_RAT, 0.115, (0.075, 0.350, 0.115), 0.3),
    Animal("spider", POLY_PIZZA_SPIDER, "Spider", RIG_SPIDER, 0.021, (0.064, 0.057, 0.021), 0.0005),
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

# Source files are vendored in-repo (Git LFS) under assets/source/<source key>/<format>/,
# so the project never depends on upstream hosting and two packs can share a file stem.
# The original pack is only needed to add *new* animals; point at it with the
# ANIMASIM_SOURCE_PACK environment variable.
_SOURCE_KINDS: dict[str, tuple[str, str, str]] = {
    # kind: (vendored subdir, pack subdir, extension)
    "gltf": ("gltf", "glTF", ".gltf"),
    "glb": ("glb", "", ".glb"),  # single-model downloads sit at the top of the pack dir
    "obj": ("obj", "OBJ", ".obj"),
    "fbx": ("fbx", "FBX", ".fbx"),
}


_LFS_POINTER = b"version https://git-lfs.github.com/spec/"


def is_lfs_pointer(path: Path) -> bool:
    """True if ``path`` is a Git LFS pointer standing in for a file that was never pulled."""
    with path.open("rb") as fh:
        return fh.read(len(_LFS_POINTER)) == _LFS_POINTER


def source_pack_dir() -> Path | None:
    """The original pack directory from ANIMASIM_SOURCE_PACK, or None."""
    env = os.environ.get("ANIMASIM_SOURCE_PACK")
    return Path(env).expanduser() if env else None


def vendored_path(animal: Animal, kind: str) -> Path:
    vsub, _, ext = _SOURCE_KINDS[kind]
    return VENDORED_SOURCE_DIR / animal.source.key / vsub / f"{animal.source_stem}{ext}"


def source_file(animal: Animal, kind: str, pack_override: Path | None = None) -> Path:
    """Resolve a source file: vendored copy first, else the source pack, else error."""
    vendored = vendored_path(animal, kind)
    if vendored.exists():
        if is_lfs_pointer(vendored):
            raise FileNotFoundError(
                f"{vendored.relative_to(REPO_ROOT)} is a Git LFS pointer; run `git lfs pull`."
            )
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
        f"Vendored assets cover the committed animals; set ANIMASIM_SOURCE_PACK to the "
        f"{animal.source.title!r} pack directory to convert {animal.name!r}."
    )


# Generated artifacts are grouped by format, each its own top-level dir under generated/.
# MJCF and USD are trees: the entry file references meshes (MJCF) or per-clip
# animation files (USD) stored beside it.
def generated_glb(animal: Animal) -> Path:
    return GENERATED_DIR / "glb" / f"{animal.name}.glb"


def generated_osgb(animal: Animal) -> Path:
    return GENERATED_DIR / "osgb" / f"{animal.name}.osgb"


def generated_metadata(animal: Animal) -> Path:
    return GENERATED_DIR / "metadata" / f"{animal.name}.json"


def generated_hulls(animal: Animal) -> Path:
    # The trunk's convex hulls per clip, for colliders (animasim.hulls).
    return GENERATED_DIR / "hulls" / f"{animal.name}.json"


def isaac_flat_glb(animal: Animal) -> Path:
    # The glb with the source's flat normals that Isaac imports (gitignored; `animasim convert`).
    # Isaac names the props and clip files it writes after this file, so it keeps the animal's.
    return REPO_ROOT / "platforms" / "isaacsim" / "out" / "flat" / f"{animal.name}.glb"


def generated_obj(animal: Animal) -> Path:
    # Rest-pose OBJ exported from the animated source, for packs that ship no OBJ.
    return GENERATED_DIR / "obj" / f"{animal.name}.obj"


def generated_fbx(animal: Animal) -> Path:
    # CARLA-ready static-mesh FBX (real-world scale, Z-up, origin at the feet), baked by
    # platforms/carla/prep.sh from the vendored source FBX, else the animated glTF/glb.
    return GENERATED_DIR / "fbx" / f"{animal.name}.fbx"


def generated_mjcf(animal: Animal) -> Path:
    # A tree (like usd/): the MJCF plus one split mesh per material live together.
    return GENERATED_DIR / "mjcf" / animal.name / f"{animal.name}.xml"


def generated_urdf(animal: Animal) -> Path:
    # The URDF and its collider OBJ; its visual meshes are the MJCF's, in mjcf/<animal>/.
    return GENERATED_DIR / "urdf" / animal.name / f"{animal.name}.urdf"


def generated_usd(animal: Animal) -> Path:
    return GENERATED_DIR / "usd" / "animals" / animal.name / f"{animal.name}.usd"
