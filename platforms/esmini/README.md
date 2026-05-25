# AnimaSim — esmini

A deer crossing a road in [esmini](https://github.com/esmini/esmini), the lightweight
OpenSCENARIO / OpenDRIVE player.

## Files

| File | Purpose |
|------|---------|
| `catalogs/AnimalCatalog.xosc` | Reusable asset library: the **deer** as an OpenSCENARIO `Pedestrian` with `pedestrianCategory="animal"`. |
| `scenarios/deer_crossing.xosc` | Example scene — a car approaches as the deer crosses the road. |
| `roads/straight_500m.xodr` | A straight OpenDRIVE road. |
| `run.sh` | Builds the esmini container and runs the scenario. |

## How animals are modelled

Animals use OpenSCENARIO's first-class representation — a `Pedestrian` with
`pedestrianCategory="animal"` — the same pattern esmini uses for its own bundled moose.
`scaleMode="ModelToBB"` scales the (oversized) source model down to the real-world
`BoundingBox`, so no manual scale factor is needed. Defining the deer in a **catalog** and
referencing it from the scenario is esmini's idiomatic shared-asset mechanism.

## Run

The engine runs in a container (`docker/esmini.Dockerfile`); nothing is installed on the
host. First generate the asset, then run:

```bash
uv run animasim convert deer        # produces assets/generated/deer/deer.osgb
./run.sh                            # headless — runs the scenario and exits 0 (CI)
./run.sh window                     # open a viewer window (needs a local X server)
```

`run.sh` stages `deer.osgb` into `models/` (where the catalog's `model3d` points) and
mounts the repo into the container.

## Notes

- The deer crosses from ~t=6 s to t=12 s (mid-road ≈ t=9 s), timed to meet the 10 m/s car
  near s≈90 m — a deer–vehicle encounter.
- The car renders as a bounding box unless `car_white.osgb` is on esmini's model path; the
  deer is the asset of interest here.
- esmini logs a benign `moose_cc0.osgb not located` line — that is esmini probing its
  default pedestrian model; the deer object itself uses `deer.osgb`.
