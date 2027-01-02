# AnimaSim — Isaac Sim

The deer as an animated USD (UsdSkel) in [Isaac Sim](https://developer.nvidia.com/isaac/sim), spawned and "piloted" on a ground plane.

`pip install animasim` exposes the USD path for any animal — `add_reference_to_stage(usd_path=str(animasim.get_usd("deer")), prim_path="/World/Deer")` — or reference the USD release pack by local path or HTTPS URL.

## Shading

Each animal's USD has a `shading` variant set:

| Variant | Look |
|---------|------|
| `flat` | the source's faceted low-poly shading |
| `smooth` | welded with smooth normals, edges sharper than 80° kept; matte |
| `textured` (default) | smooth plus fur (fleece on the alpaca) scaled to the species' hair length ([docs/fur.md](../../docs/fur.md)) or feathers (chicken); the spider is glossy instead |

Every variant deforms identically (`animasim validate` checks it). Select one on the referenced prim:

```python
prim.GetVariantSet("shading").SetVariantSelection("smooth")
```

The fur is an MDL material (OmniSurface), so it renders in Isaac Sim / Omniverse RTX.

## Files

| File | Purpose |
|------|---------|
| `convert_glb_to_usd.py` | Convert a glb → USD, **preserving the skeleton and all animation clips** (`omni.kit.asset_converter`). |
| `spawn_deer.py` | Spawn the deer USD on a ground plane (`UsdFileCfg`). |
| `pilot_deer.py` | The **actor demo**: play a clip (UsdSkel) and drive the deer along a path. |
| `menagerie.py` | Spawn the animals and march them together (the gallery clip). |
| `run.sh` | Run any of the above inside the Isaac Sim container. |

## Getting the Isaac Sim image

The scripts run inside NVIDIA's stock **Isaac Sim** container. Pull it once from NGC (free account, accept the Isaac Sim license):

```bash
docker pull nvcr.io/nvidia/isaac-sim:6.0.0-dev2
```

Any recent `isaac-sim` tag works; override with `ISAAC_IMAGE=<repo:tag> ./run.sh ...`. We don't ship a Dockerfile here because the base is NVIDIA's licensed image — you pull it directly rather than rebuild it. An NVIDIA GPU is required.

## Run (local NVIDIA GPU)

Nothing is installed on the host; the engine runs in the container. First launch is slow (Isaac compiles shaders; the cache persists in named volumes for later runs).

```bash
uv run animasim convert deer          # produce out/flat/deer.glb, the glb with the source's normals
./run.sh convert                      # out/flat/deer.glb -> assets/generated/usd/animals/deer/deer.usd + shading
./run.sh spawn                        # spawn the deer (headless screenshot to out/)
./run.sh pilot --clip Walk            # play a clip and walk the deer forward (still to out/)
./run.sh pilot --record               # also capture frames -> out/deer_pilot.{mp4,gif}
./run.sh menagerie --record           # all marching -> out/menagerie.{mp4,gif}
./run.sh spawn --windowed             # interactive (needs display / Omniverse livestream)
```

`--record` writes PNG frames and `run.sh` encodes them into the mp4/gif with `ffmpeg`.

Then validate that no animation clips were dropped:

```bash
uv run animasim validate deer         # checks the USD has one SkelAnimation prim per clip
```

## Animation architecture

Isaac's built-in human-character system is biped-only, so animals use **UsdSkel + the animation timeline** directly. The ten Ultimate Animated Animals share one skeleton (`AnimalArmature`) and use one of two clip sets (hoofed, 13 clips; canine, 12); the rat (`RatArmature`, 6 clips), spider (`SpiderArmature`, 5 clips) and chicken (`ChickenArmature`, 12 clips) have their own.

## Notes & future work

- **Future work:** a richer behaviour/command layer (a quadruped "actor framework" analogous to IRA, but non-biped); a truly shared skeleton + animation-library USD reused across all animals; and a physics-articulated animal (joints + actuators, RL-controllable like the ANYmal/Spot robots) — a distinct effort from skeletal animation.
