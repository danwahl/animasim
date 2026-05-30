# AnimaSim — guidance for Claude

AnimaSim ports an open animal-asset pack (Quaternius "Ultimate Animated Animals", 12
quadrupeds) into robotics/AV simulators that ship almost no animal assets: **MuJoCo**,
**esmini**, **Isaac Sim**, and **CARLA**. Pilot animal: **Deer**.

## Conventions (important)

- **Python → uv.** Use `uv sync`, `uv run …`, `uv add …`. No bare `pip`. Package lives in
  `src/animasim/`.
- **Sim engines → Docker.** esmini and Isaac Sim run in containers; never install engines
  on the host. MuJoCo is a Python lib and runs in the uv venv.
- **Assets → Git LFS.** `assets/**` are LFS (see `.gitattributes`); images under
  `docs/images/` are regular blobs so they render on GitHub/PyPI. Run `git lfs pull` after
  cloning.
- **Conventional Commits**, linted in CI. Scopes: `cli pipeline blender esmini mujoco
  isaacsim carla assets docker ci docs deps`.
- **Don't describe assets as "CC0" in prose** — keep licensing to LICENSE/provenance docs.
- Keep it parsimonious; avoid over-built files.

## Layout

```
src/animasim/
  config.py        ANIMAL REGISTRY (the single extension point) + asset paths
  cli.py           `animasim` CLI: list / convert / validate
  pipeline.py      glTF->glb (pygltflib), OBJ vendor, osgconv (docker), metadata
  validators/      gltf (clip count), usd (SkelAnimation count), mjcf, openscenario
assets/source/     vendored source by format: gltf/ obj/ fbx/ (LFS) — no upstream dependency
assets/generated/  derived, grouped by format (mirrors source/): glb/ osgb/ metadata/ usd/
                   usd/ is a tree — animals/<animal>/ (per-animal meshes) + rigs/<variant>/
                   (reserved for the shared rig library; see "shared quadruped skeleton" in
                   next steps), kept siblings for clean relative references
platforms/<name>/  per-platform assets + example scene + run.sh + README
docker/            pipeline.Dockerfile (osgconv), esmini.Dockerfile
tests/             pytest (cheap; runs in CI)
.github/workflows/ ci.yml, commitlint.yml, sim-integration.yml (gated)
```

## Common commands

```bash
uv sync --extra pipeline && uv run pytest && uv run ruff check   # dev loop (pipeline = full toolchain)
uv run animasim list                              # the 12 animals
uv run animasim convert deer                      # glb + osgb + metadata (needs Docker for osgb)
uv run animasim validate deer                     # glTF/USD clip-count + checks
uv run python platforms/mujoco/run.py             # MuJoCo: render a frame
bash platforms/esmini/run.sh [headless|window]    # esmini: deer crossing
bash platforms/isaacsim/run.sh {convert|spawn|pilot}   # Isaac Sim (NVIDIA GPU)
```

## Asset gotchas

- Source models are **Y-up** and ~3× oversized. **Scale is baked once per animal at
  pipeline-generation time** — into the glb root node (pygltflib), into the osgb (osgconv
  `-s`), into the MJCF mesh `scale` attribute. Consumers (Isaac spawn, esmini scenarios,
  MuJoCo scenes) just load the artifact at unit scale. Orientation is still per-platform:
  esmini osgconv `-o 90-0,0,1` yaw; MuJoCo `euler` +90° X; Isaac USD-converter handles
  Y-up→Z-up automatically. The per-animal scale factor + source bbox are in
  `assets/generated/metadata/<animal>.json` as a record of what was baked in.
- **Animation fidelity:** `glb` keeps all clips natively; **USD** must keep one
  `SkelAnimation` prim per clip (validated). esmini and MuJoCo are static by design (no
  skeletal animation).
- Add a new animal = add a row to `_ANIMALS` in `config.py`, then `animasim convert`.
  Animals not yet vendored need the source pack via `ANIMASIM_SOURCE_PACK=<dir>`.

## Status & next steps

**Verified:** All 12 animals import cleanly across esmini/MuJoCo/Isaac/CARLA — glTF clip
counts and USD SkelAnimation counts preserved by the validators. Runtime renders verified
for Deer specifically: MuJoCo (loads, steps, renders), esmini (headless run exits 0,
deer.osgb loads via the AnimalCatalog), Isaac Sim on GPU (`run.sh convert`→13
SkelAnimation prims; `spawn` renders an upright real-world deer; `pilot` plays the Walk
clip while driving the deer along a path — both headless screenshots), CARLA on GPU
(cooked `AnimaSim.tar.gz` drops into the public `carlasim/carla:0.9.16` image, all 12
`static.prop.<animal>` spawn and render). Pipeline, validators/tests, CI green.

**Open / next:**
1. **Shared quadruped skeleton + animation library** in USD (one skeleton + clip library
   reused across all animals, mirroring Isaac's human-character pattern) — currently each
   animal converts to a self-contained UsdSkel. The `usd/rigs/<variant>/` tree is reserved
   for this.
2. **Example scenes for non-Deer animals** (all 12 are imported and discoverable via each
   platform's idiomatic mechanism; only Deer has runnable example scenes).
3. **CARLA animation tiers** — current static prop is Tier 1; Tier 2 (`walker.pedestrian.*`
   variant with quadruped AnimBP, content-only) and Tier 3 (new `walker.animal.*` family,
   CARLA fork + upstream PR) are open. See platforms/carla/README.md for the staircase.
4. **Richer Isaac "actor" layer** for quadrupeds (behaviour/commands), and optionally a
   physics-articulated animal (joints/actuators) — distinct from skeletal animation.

The approved plan lives at `~/.claude/plans/hey-claude-so-the-concurrent-starfish.md`.
