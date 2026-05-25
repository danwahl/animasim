# AnimaSim — guidance for Claude

AnimaSim ports an open animal-asset pack (Quaternius "Ultimate Animated Animals", 12
quadrupeds) into robotics/AV simulators that ship almost no animal assets: **MuJoCo**,
**esmini**, **Isaac Sim**, and **CARLA**. Pilot animal: **Deer**.

## Conventions (important)

- **Python → uv.** Use `uv sync`, `uv run …`, `uv add …`. No bare `pip`. Package lives in
  `src/animasim/`.
- **Sim engines → Docker.** esmini and Isaac Sim run in containers; never install engines
  on the host. MuJoCo is a Python lib and runs in the uv venv.
- **Assets → Git LFS.** `assets/**` and `docs/images/*.png` are LFS (see `.gitattributes`).
  Run `git lfs pull` after cloning.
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
assets/source/     vendored source: gltf/ obj/ fbx/ (LFS) — no upstream dependency
assets/generated/  derived: <animal>/{glb,osgb,metadata.json} + usd/animals/<animal>/
platforms/<name>/  per-platform assets + example scene + run.sh + README
docker/            pipeline.Dockerfile (osgconv), esmini.Dockerfile
tests/             pytest (cheap; runs in CI)
.github/workflows/ ci.yml, commitlint.yml, sim-integration.yml (gated)
```

## Common commands

```bash
uv sync && uv run pytest && uv run ruff check     # dev loop
uv run animasim list                              # the 12 animals
uv run animasim convert deer                      # glb + osgb + metadata (needs Docker for osgb)
uv run animasim validate deer                     # glTF/USD clip-count + checks
uv run python platforms/mujoco/run.py             # MuJoCo: render a frame
bash platforms/esmini/run.sh [headless|window]    # esmini: deer crossing
bash platforms/isaacsim/run.sh {convert|spawn|pilot}   # Isaac Sim (NVIDIA GPU)
```

## Asset gotchas

- Source models are **Y-up** and ~3× oversized. Scale/orient **per platform**, not by
  editing the mesh: esmini `scaleMode=ModelToBB` **+ osgconv `-o 90-0,0,1`** (yaw so the
  model's nose points along esmini's forward +X, which ModelToBB maps to the BoundingBox
  length); MuJoCo mesh `scale` + `euler` +90° X; Isaac/USD
  rotate +90° X if it spawns lying down. The factor (~0.32 for Deer) and source bbox are in
  `assets/generated/<animal>/metadata.json`.
- **Animation fidelity:** `glb` keeps all clips natively; **USD** must keep one
  `SkelAnimation` prim per clip (validated). esmini and MuJoCo are static by design (no
  skeletal animation).
- Add a new animal = add a row to `_ANIMALS` in `config.py`, then `animasim convert`.
  Animals not yet vendored need the source pack via `ANIMASIM_SOURCE_PACK=<dir>`.

## Status & next steps

**Verified:** MuJoCo (loads, steps, renders), esmini (headless run exits 0, deer.osgb
loads via the AnimalCatalog), the pipeline, validators/tests (8 pass, 1 skip), CI.

**Open / next:**
1. **Isaac Sim GPU verification.** Scripts (`convert`/`spawn`/`pilot`) are complete and use
   the public `nvcr.io/nvidia/isaac-sim` image + base `isaacsim.core` API, but the cold
   Isaac startup exceeded the dev sandbox's time budget, so the end-to-end GPU run wasn't
   verified. On a workstation: run `run.sh convert` (warm shader cache helps a lot), then
   `uv run animasim validate deer` (expect 13 `SkelAnimation` prims), then `run.sh spawn`/
   `pilot`. The `run.sh` mounts named cache volumes so only the first run is slow.
2. **Shared quadruped skeleton + animation library** in USD (one skeleton + clip library
   reused across all animals, mirroring Isaac's human-character pattern) — currently each
   animal converts to a self-contained UsdSkel.
3. **More animals / example scenes** (registry already supports all 12; only Deer has
   example scenes).
4. **CARLA** prop import (requires an Unreal source build — documented in
   `platforms/carla`).
5. **Screenshots/clips** for esmini & Isaac in the README gallery — these need a display or
   GPU EGL context (offscreen capture didn't work under llvmpipe in the sandbox).
6. **Richer Isaac "actor" layer** for quadrupeds (behaviour/commands), and optionally a
   physics-articulated animal (joints/actuators) — distinct from skeletal animation.

The approved plan lives at `~/.claude/plans/hey-claude-so-the-concurrent-starfish.md`.
