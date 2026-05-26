# AnimaSim — Isaac Sim

The deer as an animated USD (UsdSkel) in [Isaac Sim](https://developer.nvidia.com/isaac/sim),
spawned and "piloted" on a ground plane.

## Files

| File | Purpose |
|------|---------|
| `convert_glb_to_usd.py` | Convert `deer.glb` → USD, **preserving the skeleton and all animation clips** (`omni.kit.asset_converter`). |
| `spawn_deer.py` | Spawn the deer USD on a ground plane (`UsdFileCfg`). |
| `pilot_deer.py` | The **actor demo**: play a clip (UsdSkel) and drive the deer along a path. |
| `run.sh` | Run any of the above inside the IsaacLab container. |

## Getting the Isaac Sim image

The scripts run inside NVIDIA's stock **Isaac Sim** container (no IsaacLab needed — they
use only the base `isaacsim.core` API). Pull it once from NGC (free account, accept the
Isaac Sim license):

```bash
docker pull nvcr.io/nvidia/isaac-sim:6.0.0-dev2
```

Any recent `isaac-sim` tag works; override with `ISAAC_IMAGE=<repo:tag> ./run.sh ...`. We
don't ship a Dockerfile here because the base is NVIDIA's licensed image — you pull it
directly rather than rebuild it. An NVIDIA GPU is required.

## Run (local NVIDIA GPU)

Nothing is installed on the host; the engine runs in the container. First launch is slow
(Isaac compiles shaders; the cache persists in named volumes for later runs).

```bash
uv run animasim convert deer          # produce assets/generated/glb/deer.glb
./run.sh convert                      # glb -> assets/generated/usd/animals/deer/deer.usd
./run.sh spawn                        # spawn the deer (headless screenshot to out/)
./run.sh pilot --clip Walk            # play a clip and walk the deer forward (still to out/)
./run.sh pilot --record               # also capture frames -> out/deer_pilot.{mp4,gif}
./run.sh spawn --windowed             # interactive (needs display / Omniverse livestream)
```

`--record` writes PNG frames and `run.sh` encodes them into the mp4/gif with `ffmpeg`.

Then validate that no animation clips were dropped:

```bash
uv run animasim validate deer         # checks the USD has one SkelAnimation prim per clip
```

## Animation architecture

Isaac's human-character system (`omni.anim.people`, and its successor IRA) is **biped-only
and deprecated**, so animals use **UsdSkel + the animation timeline** directly. All 12
Quaternius animals share one skeleton (`AnimalArmature`) and clip set per rig variant
(hoofed = 13 clips, canine = 12), so a single shared animation library can drive many
animal meshes — mirroring how human characters share one skeleton across many bodies.

`pilot_deer.py` binds a chosen `SkelAnimation` as the active `skel:animationSource` and
advances the timeline while translating the deer prim.

## Notes & future work

- `omni.kit.asset_converter` converts glTF Y-up to USD; if the deer spawns lying down on
  your Isaac version, pass an orientation to the spawn (rotate +90° about X).
- **Future work:** a richer behaviour/command layer (a quadruped "actor framework"
  analogous to IRA, but non-biped); a truly shared skeleton + animation-library USD reused
  across all animals; and a physics-articulated animal (joints + actuators, RL-controllable
  like the ANYmal/Spot robots) — a distinct effort from skeletal animation.
