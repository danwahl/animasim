# AnimaSim — esmini

A deer crossing a road in [esmini](https://github.com/esmini/esmini), the lightweight OpenSCENARIO / OpenDRIVE player.

## Files

| File | Purpose |
|------|---------|
| `catalogs/AnimalCatalog.xosc` | Reusable asset library: every animal as an OpenSCENARIO `Pedestrian` (`pedestrianCategory="animal"`). |
| `scenarios/deer_crossing.xosc` | Example scene — a deer crosses a highway and the ego car brakes for it. |
| `roads/straight_500m.xodr` | A straight OpenDRIVE road. |
| `run.sh` | Builds the esmini container and runs the scenario. |

## The scenario

`deer_crossing.xosc` is esmini's bundled `alks_pedestrian.xosc` with the pedestrian replaced by a deer from our catalog: the ego approaches at 16 m/s, the deer walks across its lane, and the ego's UN R157 **ALKS** reference-driver controller brakes to avoid it. It is a realistic VRU/AEB conflict, with an animal as the vulnerable road user.

## How animals are modelled

Animals use OpenSCENARIO's first-class representation — a `Pedestrian` with `pedestrianCategory="animal"` — the same pattern esmini uses for its own bundled moose. Defining the animals in a **catalog** and referencing them from a scenario is esmini's idiomatic shared-asset mechanism. esmini's referenced asset pack ([bounverif/openx-assets](https://github.com/bounverif/openx-assets)) is vehicles-only; **AnimaSim is the only animal asset pack in the OpenX ecosystem.**

## Run

The engine runs in a container (`docker/esmini.Dockerfile`); nothing is installed on the host. First generate the asset, then run:

```bash
uv run animasim convert deer        # produces assets/generated/osgb/deer.osgb
./run.sh                            # headless — runs the scenario and exits 0 (CI)
./run.sh window                     # open a viewer window (needs a local X server)
./run.sh record                     # offscreen render -> out/deer_crossing.{mp4,gif,png}
```

`run.sh` stages `deer.osgb` into `models/` (where the catalog's `model3d` points) and the fur textures into `textures/` beside it, and mounts the repo into the container. The ego car model and the textured road come from esmini's demo model pack, baked into the image at build time.

## Notes

- esmini renders static scene-graph models — there is no skeletal animation, so the deer translates and rotates as a rigid body (the same as esmini's own pedestrians). Motion comes from OpenSCENARIO actions, not a walk cycle.
- `./run.sh record` renders headlessly — no GPU or host X server needed (Xvfb + software GL).
