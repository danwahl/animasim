# AnimaSim — guidance for Claude

AnimaSim ports open animal assets by Quaternius (ten quadrupeds from "Ultimate Animated
Animals", plus a rat and a spider from Poly Pizza) and its own chicken into robotics/AV simulators
that ship almost no animal assets: **MuJoCo**, **esmini**, **Isaac Sim**, and **CARLA**. Pilot
animal: **Deer**.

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
  config.py        animal registry (source pack + licence, rig, size) + asset paths
  cli.py           `animasim` CLI: list / convert / shade / validate
  pipeline.py      glTF->glb (pygltflib, or Blender for a rig weld or a fixup), OBJ vendor or
                   export, creased smooth normals, osgconv (docker), metadata
  blender/         scripts Blender runs: export_glb, export_obj, rig welds, fixups (per-animal
                   corrections such as the rat's eyes)
  shading.py       USD shading variant set: flat / smooth / textured (default)
  hulls.py         convex colliders (per clip, per bone with poses), loop periods and gait
                   speeds from the generated glb; `write` regenerates generated/hulls/
  gaits.py         which gait clip to play at a given speed, and its playback rate
  injury.py        simulator-agnostic injury scorer (impact work, crush) and thresholds
  mujoco.py        Animation: plays the animated MJCF's clips on its mocap bones
  sapien.py        fur: restores the fur texture on a loaded URDF animal
  calibration.py   primitive cases (stand/drop/press/pin) that check a simulator's adapter
  validators/      gltf (clip count), usd (SkelAnimation count, shading variants), mjcf, openscenario
assets/source/     vendored source by pack, then format: <pack>/gltf|glb|obj|fbx/ (LFS)
assets/generated/  derived, grouped by format: glb/ obj/ osgb/ metadata/ mjcf/<animal>/ fbx/
                   (mjcf/<animal>/ also holds <animal>_skin.xml/.npz, the animated model)
                   urdf/<animal>/ (the MJCF's twin: its meshes, plus the collider OBJ)
                   hulls/<animal>.json (from the glb: rerun `hulls.write` when a glb changes)
                   usd/animals/<animal>/ (props per shading variant + one file per clip),
                   usd/materials/ (fur MDL), textures/ (fur textures every platform shares)
platforms/<name>/  per-platform assets + example scene + run.sh + README; mujoco/ and
                   isaacsim/ also hold calibrate.py, the injury adapter and its cases;
                   sapien/ holds run.py, menagerie.py and calibrate.py
docker/            pipeline.Dockerfile (osgconv), esmini.Dockerfile
scripts/animals/   Blender scripts that build the chicken and its clips
                   (docs/animals.md); scripts/feathers.py and scripts/scales.py make its textures
tests/             pytest (cheap; runs in CI)
.github/workflows/ ci.yml, commitlint.yml, sim-integration.yml (gated)
```

## Common commands

```bash
uv sync --extra pipeline && uv run pytest && uv run ruff check   # dev loop (pipeline = full toolchain)
uv run animasim list                              # the registered animals
uv run animasim convert deer                      # glb + osgb + metadata (needs Docker for osgb)
uv run animasim shade deer                        # USD shading variants (run.sh convert runs it)
uv run animasim validate deer                     # glTF/USD clip-count + shading checks
uv run python platforms/mujoco/run.py             # MuJoCo: render a frame
uv run python platforms/mujoco/animate.py Idle 6  # MuJoCo: the animated menagerie, to MP4 (ffmpeg)
uv run --with sapien --with pillow python platforms/sapien/run.py   # SAPIEN: render a frame (Vulkan GPU)
bash platforms/esmini/run.sh [headless|window]    # esmini: deer crossing
bash platforms/isaacsim/run.sh {convert|spawn|pilot|calibrate}   # Isaac Sim (NVIDIA GPU)
uv run --extra mujoco python platforms/mujoco/calibrate.py   # injury calibration (docs/calibration.md)
uv run --with sapien python platforms/sapien/calibrate.py     # the same in SAPIEN (PhysX, CPU)
```

## Asset gotchas

- Source models are **Y-up** and ~3× oversized. **Scale is baked once per animal at
  pipeline-generation time** — into the glb root node (pygltflib), into the osgb (osgconv
  `-s`), into the MJCF mesh `scale` attribute. Consumers (Isaac spawn, esmini scenarios,
  MuJoCo scenes) just load the artifact at unit scale. Orientation is still per-platform:
  esmini osgconv `-o 90-0,0,1` yaw; MuJoCo visual geoms' `quat` and the URDF visuals' `rpy` +90° X (the body frame is Z-up, as the hulls'); Isaac USD-converter handles
  Y-up→Z-up automatically. The per-animal scale factor + source bbox are in
  `assets/generated/metadata/<animal>.json` as a record of what was baked in.
- **Animation fidelity:** `glb` keeps all clips natively; **USD** must keep one
  `SkelAnimation` prim per clip (validated); MuJoCo's `<animal>_skin.xml` keeps them all as
  skins on mocap bones, with the poses in `<animal>_skin.npz`. esmini is static by design.
- **Shading:** glb, OBJ (so osgb and MJCF) and the CARLA FBX get creased smooth normals
  (`shading.CREASE_DEG`). The USD's `flat` variant is Isaac's import itself, so
  `run.sh convert` imports `platforms/isaacsim/out/flat/<animal>.glb` (the source's
  normals, written by `animasim convert`), not the committed glb.
- Add a new animal: a row in `_ANIMALS` in `config.py` (with its `Source` and `Rig`,
  defining new ones for a new pack or skeleton), then `animasim convert` with
  `ANIMASIM_SOURCE_PACK` pointing at that animal's pack (nothing checks the directory
  matches its `Source`). Three hand-kept tables repeat registry data and need the animal
  too: the esmini catalog (`platforms/esmini/catalogs/AnimalCatalog.xosc`), the CARLA prop
  list (`platforms/carla/AnimaSim.json`) and Isaac's `BODY_LENGTH_M`
  (`platforms/isaacsim/menagerie.py`); the MuJoCo, SAPIEN, Isaac and CARLA menageries place
  animals by hand.
- The pipeline reads an animated source per animal, plus an OBJ and an FBX when the pack
  ships them (`Source.formats`): the Ultimate Animated Animals pack keeps them in `glTF/`, `OBJ/` and `FBX/`
  subdirectories, and a single-model download is a glb at the top of the pack directory.
  Without an OBJ the pipeline exports the glTF's rest pose to `generated/obj/` (Blender);
  without an FBX, CARLA's prep bakes from the glTF.
- **MuJoCo skins:** `pipeline._add_skin` builds them from the glb, not the OBJ (some packs
  vendor an OBJ in another pose), after `_add_collider`; rerun it after a glb or hulls change.
  A skin vertex is a position and crease group (MuJoCo derives skin normals itself), and bind
  translations are in metres. Clip frame times are stored: some clips end off the 30 fps grid.
- **MJCF and URDF colliders:** `pipeline._add_collider` gives both the trunk's rest-pose hull
  standing (`hulls.rest`) and the animal's mass; rerun it alone after a glb or MJCF change.
  obj2mjcf re-triangulates some meshes differently each run, so restore unchanged OBJs.
  URDF visuals carry the coat colour (half a furred MJCF material's, docs/fur.md). SAPIEN's
  shaders draw a texture in place of the base colour, so `animasim.sapien.fur` tints a copy
  of the fur texture per material after loading.
- **SAPIEN:** a URDF's root is pinned unless `loader.fix_root_link = False`; a single-link
  URDF loads as an actor (`load_multiple` or `parse`), not through `load`. One process
  makes at most 15 render scenes (deleting them frees none), so `calibrate.py --record`
  runs one animal per process.

## Status & next steps

**Verified:** All 13 animals import cleanly across esmini/MuJoCo/SAPIEN/Isaac/CARLA 1.0: glTF clip
counts and USD SkelAnimation counts preserved by the validators. Runtime renders verified
for Deer specifically: MuJoCo (loads, steps, renders), esmini (headless run exits 0,
deer.osgb loads via the AnimalCatalog), Isaac Sim on GPU (`run.sh convert`→13
SkelAnimation prims; `spawn` renders an upright real-world deer; `pilot` plays the Walk
clip while driving the deer along a path — both headless screenshots), CARLA on GPU
(cooked `AnimaSim.tar.gz` drops into the public `carlasim/carla:0.9.16` image, where
all 13 spawn and render as `static.prop.<animal>`). Pipeline, validators/tests, CI green.

**Open / next:**
1. **Shared quadruped skeleton + animation library** in USD (one skeleton + clip library
   reused across all animals, mirroring Isaac's human-character pattern) — currently each
   animal converts to a self-contained UsdSkel.
2. **Example scenes for non-Deer animals** (all 13 are imported, discoverable via each
   platform's idiomatic mechanism and shown in the menageries; only Deer has runnable
   example scenes).
3. **CARLA animation tiers** — current static prop is Tier 1; Tier 2 (`walker.pedestrian.*`
   variant with quadruped AnimBP, content-only) and Tier 3 (new `walker.animal.*` family,
   CARLA fork + upstream PR) are open. See platforms/carla/README.md for the staircase.
4. **Richer Isaac "actor" layer** for quadrupeds (behaviour/commands), and optionally a
   physics-articulated animal (joints/actuators) — distinct from skeletal animation.
