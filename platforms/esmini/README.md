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
./run.sh record                     # offscreen render -> out/deer_crossing.{mp4,gif,png}
```

`run.sh` stages `deer.osgb` into `models/` (where the catalog's `model3d` points) and
mounts the repo into the container.

## Notes

- The deer starts crossing at ~t=5 s and is in the ego's lane (s≈90 m) just as the 10 m/s
  car arrives (~t=9 s) — a deer–vehicle conflict.
- The car renders as a bounding box unless `car_white.osgb` is on esmini's model path; the
  deer is the asset of interest here.
- esmini logs a benign `moose_cc0.osgb not located` line — that is esmini probing its
  default pedestrian model; the deer object itself uses `deer.osgb`.
- `./run.sh record` renders **headlessly with software GL** — a virtual display (Xvfb) plus
  Mesa **llvmpipe** inside the container, so no GPU or host X server is needed. It runs
  esmini windowed, captures frames with `--capture_screen`, and stitches them with ffmpeg.
  The README gallery clip comes from this.
