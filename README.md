# AnimaSim

[![PyPI](https://img.shields.io/pypi/v/animasim)](https://pypi.org/project/animasim/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25578850.svg)](https://doi.org/10.5281/zenodo.25578850)

A standard set of animal models and animations for robotics/AV simulators (**esmini**, **MuJoCo**, **SAPIEN**, **Isaac Sim**, and **CARLA**) which today ship almost no animal assets. When animals are missing from the asset libraries, they tend to be left out of the algorithms engineers build and the scenarios regulators design, even though real-world deer-on-highway and dog-in-driveway interactions are common. AnimaSim ports open animal models into these platforms with a small, dockerized conversion pipeline plus a runnable example per platform.

## Install

`pip install animasim` ships the asset-locator API and CLI, with the generated assets
bundled in the wheel — resolve a path and hand it to your simulator:

```python
from animasim import get_mjcf, get_urdf, get_usd, get_osgb, get_glb, list_animals
import mujoco

model = mujoco.MjModel.from_xml_path(str(get_mjcf("deer")))   # MuJoCo
# get_urdf("deer") -> SAPIEN/URDF   get_usd("deer") -> Isaac Sim/USD
# get_osgb("deer") -> esmini        get_glb("deer") -> Blender/glTF
```

From the shell: `animasim path deer -f usd`. The CARLA cooked packages are distributed
separately as a release asset (see [`platforms/carla`](platforms/carla)).

## Quickstart (from source)

```bash
git lfs install && git lfs pull     # fetch vendored + generated assets (Git LFS)
uv sync --extra pipeline            # environment + conversion/validation toolchain
uv run animasim list                # the animals and their rigs
uv run animasim validate deer       # check the generated artifacts
```

Regenerate the assets (needs Docker for the `osgconv` step):

```bash
uv run animasim convert deer        # -> assets/generated/{glb,osgb,mjcf,urdf,metadata}/deer.*
```

## Platform support

| Platform | Status | How it runs | Example |
|----------|--------|-------------|---------|
| **MuJoCo** | ✅ verified (runs + renders) | uv (Python lib) | deer on a ground plane; animals as `<include>` models, or skinned and animated — [`platforms/mujoco`](platforms/mujoco) |
| **SAPIEN** | ✅ verified (runs + renders) | uv (Python lib) | deer on a ground plane; animals as URDF models — [`platforms/sapien`](platforms/sapien) |
| **esmini** | ✅ verified (headless run + offscreen recording) | esmini container | deer crosses a highway, ego brakes (OpenSCENARIO); animals in the catalog — [`platforms/esmini`](platforms/esmini) |
| **Isaac Sim** | ✅ verified (GPU: convert + spawn + pilot) | Isaac Sim container (NGC) | spawn + pilot the deer; animals as UsdSkel — [`platforms/isaacsim`](platforms/isaacsim) |
| **CARLA** | ✅ verified (GPU: drop-in cooked package + spawn, 1.0 and 0.9.16) | prebuilt CARLA container | animals as `static.prop.<animal>` — [`platforms/carla`](platforms/carla) |

Sim **engines run in Docker** (esmini, Isaac, CARLA); Python (the `animasim` CLI, validators, MuJoCo, SAPIEN) runs in the **uv** environment.

## Gallery

| Simulator | Menagerie |
|:---------:|:-----|
| **Isaac Sim** | ![Animals marching in Isaac Sim](https://raw.githubusercontent.com/danwahl/animasim/main/docs/images/isaac_menagerie.gif) |
| **CARLA** | ![Animals in CARLA](https://raw.githubusercontent.com/danwahl/animasim/main/docs/images/carla_menagerie.png) |
| **MuJoCo** | ![Animals idling in MuJoCo](https://raw.githubusercontent.com/danwahl/animasim/main/docs/images/mujoco_menagerie.gif) |
| **SAPIEN** | ![Animals in SAPIEN](https://raw.githubusercontent.com/danwahl/animasim/main/docs/images/sapien_menagerie.png) |
| **esmini** | ![Deer crossing in esmini](https://raw.githubusercontent.com/danwahl/animasim/main/docs/images/esmini_deer.gif) |

Each platform's README has the commands to reproduce its clip.

## Animation fidelity

The ten Ultimate Animated Animals share one skeleton and the rat, spider and chicken each have their own; every animal carries 5 to 13 animation clips (Idle, Walk, Gallop, Eating, …). Clips are preserved where the target supports skeletal animation:

| Target | Skinned animation | Clips |
|--------|-------------------|-------|
| `glb` (interchange) | yes | **all** (native) |
| Isaac Sim / USD | yes (UsdSkel) | **all** — one `SkelAnimation` prim per clip, CI-validated |
| esmini (`.osgb`) | no (static scene-graph model) | n/a |
| MuJoCo (MJCF) | yes (`<skin>` on a mocap body per bone) | **all** — `get_mjcf(name, skinned=True)`, played by `animasim.mujoco.Animation` |
| SAPIEN | yes (the MJCF's skins, skinned into GPU vertex buffers) | **all** — played by `animasim.sapien.Animation` |
| CARLA (`.fbx`) | walkers yes, props no | walkers: Idle, Walk, Gallop (Run for the rat and chicken) and Death |

Every format is smooth-shaded, with edges sharper than 80° (hooves, horns, antlers) kept crisp, and every format but the glTF is textured with fur or feathers scaled to the species ([docs/fur.md](docs/fur.md)). The USD also carries the untextured and the source's faceted looks as [variants](platforms/isaacsim/README.md#shading).

## Colliders, gaits and injury

For a simulation where animals get touched, the wheel ships per-animal data and a simulator-agnostic injury scorer:

```python
from animasim import gaits, hulls, injury

rat = hulls.load("rat")
body = hulls.standing(rat["clips"]["Walk"]["clip"])  # one rigid convex hull, on the ground
injured = hulls.lying(rat["clips"]["Death"]["end"])  # the Death clip's last pose, on the ground
speed = rat["gaits"]["Walk"]["speed"]                # m/s that keeps the planted feet still
period = rat["loops"]["Walk"]                        # s per loop of the clip
clip, rate = gaits.at("deer", 2.0)                   # the gait for 2 m/s, and its playback rate

scorer = injury.Scorer(injury.thresholds("rat"))     # or thresholds("horse", mass=50) for a foal
records = scorer.step(dt, contacts, before, after, others_before, others_after)
```

- **Hulls** (`hulls.load`): each clip's trunk hull, over the whole clip and in its last frame, plus a hull per trunk bone with its pose per frame, for a body of several rigid parts. Every hull has at most 64 vertices, Isaac's limit, so every simulator collides with the same shape.
- **Gaits:** each Walk, Run and Gallop clip's body speed, from the feet's backward speed while planted, and each clip's loop period. `gaits.at` picks the clip for any other speed: the one whose strides per second come nearer a real animal's of that mass ([Heglund & Taylor 1988](https://doi.org/10.1242/jeb.138.1.301); for the chicken, [a hen's](docs/animals.md)), starting at least 10% below the clip's own speed, and played at the rate that keeps the feet planted. A deer walks up to 3.2 m/s and gallops from there. The assets have no trot, so a fast walk stands in for it and large animals gallop sooner than real ones (a horse from 3.0 m/s).
- **Injury** (`injury.Scorer`): judges each physics step from the contact impulses on the animal and the body velocities. An impact injures at `impact_j` of contact work, a crush at `clamp_n` held over `clamp_s`. The thresholds are the rat's, scaled to each animal's mass, except the chicken's impact threshold, which is [measured on hens](docs/animals.md). `injury.crush` and `Thresholds` are there to call directly, for another mass or other limits.

[docs/calibration.md](docs/calibration.md) checks the scorer against drop, press and pin cases for every animal in MuJoCo, Isaac Sim and SAPIEN (both PhysX), with adapters in `platforms/mujoco/calibrate.py`, `platforms/isaacsim/calibrate.py` and `platforms/sapien/calibrate.py`.

## How it fits together

```
assets/source/      vendored source by pack (glTF/OBJ/FBX, Git LFS)
assets/generated/   derived artifacts grouped by format (glb, osgb, usd, mjcf, urdf, fbx, carla, metadata, hulls)
src/animasim/       CLI + animal registry (config.py) + pipeline + validators + hulls/injury/calibration
platforms/<name>/   per-platform assets, example scene, and runner
docker/             pipeline (osgconv) and esmini images
```

## Adding an animal

Add an entry to the registry in [`src/animasim/config.py`](src/animasim/config.py) (name, source pack, source file, rig, height, bbox) and run `uv run animasim convert <animal>`, pointing `ANIMASIM_SOURCE_PACK` at the original pack (or passing `--source`); `convert` vendors the source files on the way. The esmini catalog, the CARLA prop list and Isaac's `BODY_LENGTH_M` are kept by hand and need the new animal added too. Animals already in the registry ship with their source files vendored, so converting them needs no pack.

The chicken is built by script: `scripts/animals/build_chicken.py` makes the hen, her skeleton and her clips, following the measurements in [docs/animals.md](docs/animals.md).

## License & assets

Project code: MIT (see [`LICENSE`](LICENSE)). Twelve of the bundled animal models are by Quaternius, released under CC0 (public domain): ten from the "Ultimate Animated Animals" [pack](https://quaternius.com/packs/ultimateanimatedanimals.html), and the [rat](https://poly.pizza/m/iltq5bVNaV) and [spider](https://poly.pizza/m/yRYJiAJyiM) from Poly Pizza. They are vendored and redistributed here under those terms. The chicken is original to this project and, like the code, MIT; its leg-scale texture is too, and its feather texture is derived from 3D Textures' ["Stylized Feathers 002"](https://3dtextures.me/2024/09/03/stylized-feathers-002/), released under CC0. The fur and fleece textures in `assets/generated/textures/` are derived from TextureCan's ["Fur Texture of Animals"](https://www.texturecan.com/details/266/) (Fabrics 0037) and ["Stylized Fur and Hair Texture"](https://www.texturecan.com/details/219/) (Fabric 0034), released under CC0.
