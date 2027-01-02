# AnimaSim — CARLA

Animals as CARLA **static props** (`static.prop.<animal>`, e.g. `static.prop.deer`) and, in CARLA 1.0, as animated **walkers** (`walker.pedestrian.<animal>`). CARLA can't ingest a new mesh at runtime: an FBX must be *cooked* into Unreal assets, so each CARLA line gets a cooked package that drops into a **prebuilt** CARLA with no build on the consumer's side:

| CARLA | Engine | Package | Install |
|-------|--------|---------|---------|
| **1.0** | UE 5.8 | content pack `AnimaSim-<version>-carla-1.0-Linux.tar.gz` | `Tools/carla_pack.py install --server` |
| **0.9.16** | UE 4.26 | standalone package `animasim-carla-0.4.1.tar.gz` (without the chicken) | `ImportAssets.sh` |

## Files

| File | Purpose |
|------|---------|
| `prep.sh` / `prep_fbx.py` | Bake the source FBX (or glTF, for packs without one) into a CARLA-ready static mesh and a skinned mesh with every clip, and assemble the import package (needs Blender). |
| `AnimaSim.json` | Package manifest: declares every prop for CARLA's cooker. |
| `pack.sh` / `ue5_import.py` | CARLA 1.0: import the FBXs into a content pack as props and walkers, and cook it. |
| `patch_carla_import.sh` | CARLA 0.9.16: one-line patch to a CARLA source checkout's `Import.py` (needed before Phase 1; see below). |
| `spawn_deer.py` / `spawn_menagerie.py` | Client scripts: spawn `static.prop.deer`, or the full menagerie grid, once the package is installed. |
| `cross_road.py` | Client script (CARLA 1.0): an animal walks or runs across the road, after a delay or once a vehicle is near. |
| `render_menagerie.py` | Client script: renders the README's CARLA still. |

## CARLA 1.0

### Install and spawn

In a CARLA 1.0 release (the `carlasim/carla:1.0` image, or the Linux package), with the pack from the release:

```bash
gh release download v0.10.0 -p 'AnimaSim-*-carla-1.0-Linux.tar.gz'
python3 "$CARLA_ROOT/Tools/carla_pack.py" install --server "$CARLA_ROOT" AnimaSim-0.10.0-carla-1.0-Linux.tar.gz
"$CARLA_ROOT/CarlaUnreal.sh" &                # start the server, then:
python platforms/carla/spawn_menagerie.py --x -47.8 --y 20.4   # a Town10HD junction
```

The client needs the release's Python API (`PythonAPI/carla/dist/carla-1.0-*.whl`).

Each animal is also a walker, driven like a pedestrian: `WalkerControl(direction, speed)`, or CARLA's AI walker controller. Its `speed` attribute recommends 0, its walk and its run (gallop) speed:

```bash
python platforms/carla/cross_road.py --animal deer --x -47.8 --y 20.4 --gait run --trigger 30
```

A walker's animation blueprint plays Idle, Walk or Gallop (Run for the rat and chicken; the spider only walks) by ground speed, changing gait where `animasim.gaits` does over 0.2 s, and advances each gait at speed / its gait speed, as in Isaac Sim, so planted feet stay put. Collision is CARLA's pedestrian setup: an upright capsule spanning half the body's length, and `sensor.other.collision` reports a car's hit. The hit kills the animal as it does a pedestrian, by the world setting `deterministic_ragdolls`: true, the default and what the leaderboard and ScenarioRunner set, plays the animal's Death clip, so it falls the same way every run; false makes it a ragdoll, thrown at the car's speed. Either way CARLA removes the body 10 s later. CARLA's deterministic death is a human animation, which an animal skeleton cannot play, so each walker checks every frame whether it has died and plays its own Death clip instead. The ragdoll's bodies are the editor's generated physics asset; the rat's is one rigid box, as a lone capsule rolls on without stopping. Semantic segmentation labels walkers `Pedestrian`; CARLA has no animal class.

### Build the pack

Phase 0 below prepares the import tree. The cook needs a CARLA 1.0 source build in its dev container, following CARLA's [Linux build](https://carla.readthedocs.io/en/latest/build_linux_ue5/): the `1.0` branches of CARLA, its UE 5.8 fork and its content, the editor (`cmake --build Build --target carla-unreal-editor`) and `UnrealPak` (`make UnrealPak` in the engine), plus `CARLA_1.0_release-metadata.tar.gz` from CARLA's downloads, which the pack is cooked against. With those under one folder:

```bash
CARLA1=/path/with/carla+UnrealEngine5_carla bash platforms/carla/pack.sh
```

`ue5_import.py` imports each prop FBX as a static mesh and each walker FBX as a skeletal mesh with its clips, an animation blueprint and a child of CARLA's `BP_Walker`. It makes each of their materials an instance of CARLA's `M_SimpleMaster` with the same base colour. The importer's own materials derive from an Interchange material that a CARLA release doesn't ship; cooked into a pack, they don't draw. `pack.sh` then cooks the pack with CARLA's `carla-pack`.

## CARLA 0.9.16

This line uses the 0.9.x / UE 4.26 import pipeline, which cooks a standalone package.

### The three phases

| Phase | Who runs it | Needs |
|-------|-------------|-------|
| **1. Build** a CARLA cooker (once per machine) | you | Epic↔GitHub link, ~130 GB, hours |
| **2. Cook** the animals → `AnimaSim.tar.gz` | you | the Phase-1 build (headless) |
| **3. Consume**: drop the package into a prebuilt CARLA, spawn | anyone | nothing (public image) |

Phases 1–2 happen once and produce a release artifact; Phase 3 is all a downstream user ever does.

#### Phase 0 — prep the asset (no CARLA needed)

```bash
BLENDER=/path/to/blender bash platforms/carla/prep.sh             # every animal
BLENDER=/path/to/blender bash platforms/carla/prep.sh deer wolf   # specific animals
```

Bakes `assets/generated/fbx/<animal>.fbx` (real-world scale, Z-up, origin at the feet, materials preserved, skeleton dropped, so a static mesh) and assembles the import tree at `platforms/carla/out/import/AnimaSim/`. The import tree's FBXs are textured: UE's FBX import sets material inputs other than base colour only from a texture, so each material gets a flat roughness texture to stay matte, and each furred material a baked colour texture ([docs/fur.md](../../docs/fur.md)). The colour textures are too large to commit, so the committed FBXs stay untextured. All sources are vendored, so this runs offline in seconds.

#### Phase 1 — build a CARLA cooker

Get UE 4.26 access (a [GitHub account linked to Epic](https://www.unrealengine.com/en-US/ue4-on-github)), then either build from source ([build_linux](https://carla.readthedocs.io/en/latest/build_linux/)) or build the Docker images ([build_docker_unreal](https://carla.readthedocs.io/en/latest/build_docker_unreal/)). The Docker route is preferred here — it keeps the engine off the host (project convention) and gives a clean headless cook in Phase 2.

Before building, apply our one-line patch to the CARLA checkout's `Util/BuildTools/Import.py` so the cook bakes single-mesh FBXs into the asset path the manifest expects (required for spawns to succeed):

```bash
bash platforms/carla/patch_carla_import.sh /path/to/carla
```

#### Phase 2 — cook the standalone package

With the Docker cooker (`Util/Docker` in the CARLA repo), point it at the assembled import tree:

```bash
./docker_tools.py \
    --input  /path/to/animasim/platforms/carla/out/import \
    --output /path/to/dist \
    --packages AnimaSim
```

(Native equivalent on a source build: copy the tree into `carla/Import/`, then `make import && make package ARGS="--packages=AnimaSim"`.) Either produces `AnimaSim*.tar.gz` (~240 MB). It ships as a **GitHub Release asset** under the standardized name, so consumers skip Phases 0–2:

```bash
gunzip -c /path/to/dist/AnimaSim_<commit>.tar.gz > AnimaSim.tar
tar -rf AnimaSim.tar --transform 's,^,CarlaUE4/Content/AnimaSim/,' LICENSE   # from the repo's root
gzip -c AnimaSim.tar > animasim-carla-0.4.1.tar.gz
gh release upload v0.4.1 animasim-carla-0.4.1.tar.gz
```

#### Phase 3 — consume in a prebuilt CARLA

No build, no Epic account — just a stock CARLA (e.g. the public `carlasim/carla:0.9.16` image or a release package). Download the cooked package from the release, then import it:

```bash
gh release download v0.4.1 -p 'animasim-carla-0.4.1.tar.gz'   # or grab it from the Releases page
cp animasim-carla-0.4.1.tar.gz "$CARLA_ROOT/Import/"
cd "$CARLA_ROOT" && ./ImportAssets.sh        # ingests the cooked package
./CarlaUE4.sh                                 # start the server, then:
python platforms/carla/spawn_deer.py --host 127.0.0.1 --port 2000
```

## Asset notes

- Props are **static**: they carry no skeletal animation. In CARLA 1.0 the walkers animate (above). Their origin is at the feet and they face the same way in both packages; set `--yaw` to turn them. Roads sit a few cm above z=0, so `spawn_menagerie.py` stands each animal on the surface below it; at z=0 the spider would be buried.
- CARLA 1.0's RGB camera defaults to the `AutomotiveHDR` post-process profile, which imitates a car camera. `render_menagerie.py` uses `Cinematic`, as CARLA's docs advise for overview shots.
- The manifest tags every animal `Dynamic` (a movable object) for semantic segmentation — CARLA has no animal class, so this is the closest fit.

## Animation roadmap

CARLA's Python API only exposes skeletal animation through `walker.pedestrian.*`, built for people. Two tiers:

- **Tier 2 — `walker.pedestrian.<animal>`.** Done for CARLA 1.0 (above): content only, no engine fork. The semantic class is Pedestrian, and the capsule is upright.
- **Tier 3 — `walker.animal.deer` family.** New actor class, AI controller, semantic tag, Python binding in CARLA's C++ side. Full parity with pedestrians including correct perception labels. CARLA fork + upstream PR.

## Reusing the OpenSCENARIO scene

CARLA's ScenarioRunner consumes OpenSCENARIO, so `platforms/esmini/scenarios/deer_crossing.xosc` can be adapted to drive the deer in CARLA once the prop exists — a natural follow-up.
