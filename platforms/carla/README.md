# AnimaSim — CARLA

Animals as CARLA **static props** (`static.prop.<animal>`, e.g. `static.prop.deer`), packaged as a drop-in **standalone asset package** (`animasim-carla-0.4.1.tar.gz`, built for CARLA 0.9.16).

CARLA can't ingest a new mesh at runtime — an FBX must be *cooked* into an Unreal asset. The cooked package drops into a **prebuilt** CARLA with no build on the consumer's side.

This targets the **0.9.x / UE 4.26** line, the version whose asset pipeline is mature (see *UE5 / 0.10* below).

## Files

| File | Purpose |
|------|---------|
| `prep.sh` / `prep_fbx.py` | Bake the source FBX (or glTF, for packs without one) into a CARLA-ready static mesh and assemble the import package (needs Blender). |
| `AnimaSim.json` | Package manifest: declares every prop for CARLA's cooker. |
| `patch_carla_import.sh` | One-line patch to a CARLA source checkout's `Import.py` (needed before Phase 1; see below). |
| `spawn_deer.py` / `spawn_menagerie.py` | Client scripts: spawn `static.prop.deer`, or the full menagerie grid, once the package is imported. |

## The three phases

| Phase | Who runs it | Needs |
|-------|-------------|-------|
| **1. Build** a CARLA cooker (once per machine) | you | Epic↔GitHub link, ~130 GB, hours |
| **2. Cook** the animals → `AnimaSim.tar.gz` | you | the Phase-1 build (headless) |
| **3. Consume**: drop the package into a prebuilt CARLA, spawn | anyone | nothing (public image) |

Phases 1–2 happen once and produce a release artifact; Phase 3 is all a downstream user ever does.

### Phase 0 — prep the asset (no CARLA needed)

```bash
BLENDER=/path/to/blender bash platforms/carla/prep.sh             # every animal
BLENDER=/path/to/blender bash platforms/carla/prep.sh deer wolf   # specific animals
```

Bakes `assets/generated/fbx/<animal>.fbx` (real-world scale, Z-up, origin at the feet, materials preserved, skeleton dropped, so a static mesh) and assembles the import tree at `platforms/carla/out/import/AnimaSim/`. The import tree's FBXs are textured: UE's FBX import sets material inputs other than base colour only from a texture, so each material gets a flat roughness texture to stay matte, and each furred material a baked colour texture ([docs/fur.md](../../docs/fur.md)). The colour textures are too large to commit, so the committed FBXs stay untextured. All sources are vendored, so this runs offline in seconds.

### Phase 1 — build a CARLA cooker

Get UE 4.26 access (a [GitHub account linked to Epic](https://www.unrealengine.com/en-US/ue4-on-github)), then either build from source ([build_linux](https://carla.readthedocs.io/en/latest/build_linux/)) or build the Docker images ([build_docker_unreal](https://carla.readthedocs.io/en/latest/build_docker_unreal/)). The Docker route is preferred here — it keeps the engine off the host (project convention) and gives a clean headless cook in Phase 2.

Before building, apply our one-line patch to the CARLA checkout's `Util/BuildTools/Import.py` so the cook bakes single-mesh FBXs into the asset path the manifest expects (required for spawns to succeed):

```bash
bash platforms/carla/patch_carla_import.sh /path/to/carla
```

### Phase 2 — cook the standalone package

With the Docker cooker (`Util/Docker` in the CARLA repo), point it at the assembled import tree:

```bash
./docker_tools.py \
    --input  /path/to/animasim/platforms/carla/out/import \
    --output /path/to/dist \
    --packages AnimaSim
```

(Native equivalent on a source build: copy the tree into `carla/Import/`, then `make import && make package ARGS="--packages=AnimaSim"`.) Either produces `AnimaSim*.tar.gz` (~240 MB). It ships as a **GitHub Release asset** under the standardized name, so consumers skip Phases 0–2:

```bash
cp /path/to/dist/AnimaSim*.tar.gz animasim-carla-0.4.1.tar.gz
gh release upload v0.4.1 animasim-carla-0.4.1.tar.gz
```

### Phase 3 — consume in a prebuilt CARLA

No build, no Epic account — just a stock CARLA (e.g. the public `carlasim/carla:0.9.16` image or a release package). Download the cooked package from the release, then import it:

```bash
gh release download v0.4.1 -p 'animasim-carla-0.4.1.tar.gz'   # or grab it from the Releases page
cp animasim-carla-0.4.1.tar.gz "$CARLA_ROOT/Import/"
cd "$CARLA_ROOT" && ./ImportAssets.sh        # ingests the cooked package
./CarlaUE4.sh                                 # start the server, then:
python platforms/carla/spawn_deer.py --host 127.0.0.1 --port 2000
```

## Asset notes

- All animals are **static** props: they carry no skeletal animation (CARLA animation is on the roadmap below). They spawn standing on the ground; set `--yaw` to face them.
- The manifest tags every animal `Dynamic` (a movable object) for semantic segmentation — CARLA has no animal class, so this is the closest fit.

## Animation roadmap

CARLA's Python API only exposes skeletal animation through `walker.pedestrian.*`, which is biped-only. Two follow-up tiers from here:

- **Tier 2 — `walker.pedestrian.deer` variant.** Content-only (no engine fork): author a UE Blueprint that derives from CARLA's walker `Character`, swap in our SkeletalMesh + a quadruped AnimBP driven by movement speed. Buys spawn + `WalkerControl(direction, speed)` + likely the AI nav-mesh controller. Semantic-seg class is wrong (tagged Pedestrian).
- **Tier 3 — `walker.animal.deer` family.** New actor class, AI controller, semantic tag, Python binding in CARLA's C++ side. Full parity with pedestrians including correct perception labels. CARLA fork + upstream PR.

## UE5 / 0.10 (future work)

CARLA 0.10 (UE 5.5) has a nicer renderer but its scriptable import is disabled — `make import` is gone in the CMake migration ([#8601](https://github.com/carla-simulator/carla/issues/8601)), and prop authoring is currently an in-editor drag-and-drop, with no standalone-package cook confirmed. So 0.10 can't yet produce the drop-in deliverable above. Two follow-ups: validate the editor import path on 0.10, and watch for the cook pipeline returning so the same `AnimaSim` package can target UE5.

## Reusing the OpenSCENARIO scene

CARLA's ScenarioRunner consumes OpenSCENARIO, so `platforms/esmini/scenarios/deer_crossing.xosc` can be adapted to drive the deer in CARLA once the prop exists — a natural follow-up.
