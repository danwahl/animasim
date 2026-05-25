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

## Run (local NVIDIA GPU)

The engine runs in the IsaacLab container (`isaac-lab-base`), so nothing is installed on
the host. First launch is slow (Isaac compiles shaders).

```bash
uv run animasim convert deer          # produce assets/generated/deer/deer.glb
./run.sh convert                      # glb -> assets/generated/usd/animals/deer/deer.usd
./run.sh spawn                        # spawn the deer (headless screenshot to out/)
./run.sh pilot --clip Walk            # play a clip and walk the deer forward
./run.sh spawn --windowed             # interactive (needs display / Omniverse livestream)
```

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
