# AnimaSim — CARLA (future work)

CARLA support is **documented but not yet runnable** in the MVP, because adding a *new*
prop/mesh to CARLA requires building the simulator (Unreal Engine) from source — there is
no path to ingest a new asset into a stock CARLA release. This is the honest difficulty
ranking from the AnimaSim plan: CARLA is the heaviest target (~130 GB UE build).

## What's here

| File | Purpose |
|------|---------|
| `spawn_deer.py` | Client script that spawns `static.prop.deer` once it has been imported into a CARLA build. |

The import artifact is the vendored **`assets/source/fbx/Deer.fbx`** (CARLA's importer is
Unreal's FBX importer).

## Importing the deer (requires a CARLA source build)

CARLA's idiomatic mechanism for reusable assets is a **standalone prop package** (a
`.json` manifest + FBX). The outline:

1. Build CARLA from source (Unreal Engine). See the CARLA docs:
   <https://carla.readthedocs.io/en/latest/build_linux/>.
2. Place `Deer.fbx` under `Import/` with a package `.json`, then run
   `./util/ImportAssets.sh` (or `make import`). See
   <https://carla.readthedocs.io/en/latest/tuto_A_add_props/>.
3. Confirm scale (~1.4 m), origin at the feet, and Z-up before importing — the source
   model is oversized and Y-up (see `assets/generated/metadata/deer.json`).
4. The prop becomes available as the blueprint `static.prop.deer`.

## Running the client (after import)

```bash
# with a CARLA server running and the deer prop imported:
python platforms/carla/spawn_deer.py --host 127.0.0.1 --port 2000
```

## Reusing the OpenSCENARIO scene

CARLA's ScenarioRunner consumes OpenSCENARIO, so `platforms/esmini/scenarios/
deer_crossing.xosc` can be adapted to drive the deer in CARLA once the prop exists — a
natural follow-up.
