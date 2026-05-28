# AnimaSim

Animal models and animations for robotics/AV simulators — **esmini**, **MuJoCo**,
**Isaac Sim**, and **CARLA** — which today ship almost no animal assets. When animals are
missing from the asset libraries, they tend to be left out of the algorithms engineers
build and the scenarios regulators design, even though real-world deer-on-highway and
dog-in-driveway interactions are common. AnimaSim ports an open animal pack into these
platforms with a small, dockerized conversion pipeline plus a runnable example per
platform.

Pilot animal: **Deer**. The pipeline handles all 12 animals in the pack via a registry.

## Quickstart

```bash
git lfs install && git lfs pull     # fetch vendored + generated assets (Git LFS)
uv sync                             # create the environment
uv run animasim list                # the 12 animals and their rigs
uv run animasim validate deer       # check the generated artifacts
```

Regenerate the assets (needs Docker for the `osgconv` step):

```bash
uv run animasim convert deer        # -> assets/generated/deer/{deer.glb,deer.osgb,metadata.json}
```

## Platform support

| Platform | Status | How it runs | Example |
|----------|--------|-------------|---------|
| **MuJoCo** | ✅ verified (runs + renders) | uv (Python lib) | deer on a ground plane — [`platforms/mujoco`](platforms/mujoco) |
| **esmini** | ✅ verified (headless run + offscreen recording) | esmini container | deer crosses a road (OpenSCENARIO) — [`platforms/esmini`](platforms/esmini) |
| **Isaac Sim** | ✅ verified (GPU: convert + spawn + pilot) | Isaac Sim container (NGC) | spawn + pilot the deer — [`platforms/isaacsim`](platforms/isaacsim) |
| **CARLA** | ✅ verified (GPU: drop-in cooked package + spawn) | prebuilt CARLA container | [`platforms/carla`](platforms/carla) |

Sim **engines run in Docker** (esmini, Isaac, CARLA); Python (the `animasim` CLI,
validators, MuJoCo) runs in the **uv** environment.

## Gallery

| Simulator | Deer |
|:---------:|:-----|
| **Isaac Sim** | ![12 animals marching in Isaac Sim](docs/images/isaac_menagerie.gif) |
| **CARLA** | ![12 animals in CARLA](docs/images/carla_menagerie.png) |
| **MuJoCo** | ![12 animals in MuJoCo](docs/images/mujoco_menagerie.png) |
| **esmini** | ![Deer crossing in esmini](docs/images/esmini_deer.gif) |

The Isaac Sim clip is all 12 animals marching together
(`platforms/isaacsim/run.sh menagerie --record`, GPU), each Walk cycle paced relative to the
animal's body length (the canines visibly cycle their legs faster than the horses). The
single-deer pilot still runs at `platforms/isaacsim/run.sh pilot --record`. The esmini clip
is rendered headlessly with **software GL** (`platforms/esmini/run.sh record`) — no GPU or
X server needed; the car shows as a bounding box (no vehicle model on the path), the deer
is the asset of interest.

## Animation fidelity

The source models share one skeleton and carry ~13 animation clips each (Idle, Walk,
Gallop, Eating, …). Clips are preserved where the target supports skeletal animation:

| Target | Skinned animation | Clips |
|--------|-------------------|-------|
| `glb` (interchange) | yes | **all** (native) |
| Isaac Sim / USD | yes (UsdSkel) | **all** — one `SkelAnimation` prim per clip, CI-validated |
| esmini (`.osgb`) | no (static scene-graph model) | n/a |
| MuJoCo (mesh) | no (physics engine) | n/a |
| CARLA (`.fbx` prop) | no (static prop) | n/a |

## How it fits together

```
assets/source/      vendored source (glTF/OBJ/FBX, Git LFS) — no dependency on upstream hosting
assets/generated/   derived artifacts (glb, osgb, usd, metadata)
src/animasim/       CLI + animal registry (config.py) + pipeline + validators
platforms/<name>/   per-platform assets, example scene, and runner
docker/             pipeline (osgconv) and esmini images
```

## Adding an animal

The pipeline is data-driven: add an entry to the registry in
[`src/animasim/config.py`](src/animasim/config.py) (name, source file, height, bbox, rig
variant) and run `uv run animasim convert <animal>`. No code changes required. Converting
an animal not already vendored needs the source pack via `ANIMASIM_SOURCE_PACK`.

## License & assets

Project code: MIT (see [`LICENSE`](LICENSE)). The bundled animal models are from the
Quaternius "Ultimate Animated Animals" pack, released under CC0 (public domain); they are
vendored and redistributed here under those terms.
