# Injury calibration

`animasim.injury` scores an animal's contacts in any rigid-body simulator; only the adapter that feeds it contacts and body states is per simulator. `animasim.calibration` checks an adapter with primitive cases scaled to each animal's thresholds (`injury.thresholds(animal)`), so one table covers every animal:

| Case | Setup | Reading | Expected |
|---|---|---|---|
| stand | the animal rests on the ground | crush | 0, no injury |
| drop x0.5, x2 | a cube lands on its back at 4 m/s with 0.5 or 2 times `impact_j` | the contact work, the cube's and the ground's | the cube's energy; injury at x2 |
| press x0.5, x2 | a plate pushes it onto the ground with 0.5 or 2 times `clamp_n` | the steady crush | the plate's force; injury at x2 |
| pin x0.5, x2 | two plates squeeze its sides, each with 0.5 or 2 times `clamp_n` | the steady crush | one plate's force; injury at x2 |

The animal is one rigid body, its Idle clip's end hull standing on the ground (`hulls.standing`, 64 vertices at most), of the thresholds' mass (`injury.thresholds(animal, mass)` to override it). The physics step is 1 ms for the rat, scaled with size (M^(1/3)) within 0.1 to 2 ms.

```bash
uv run --extra mujoco python platforms/mujoco/calibrate.py [animal ...] [--record]
platforms/isaacsim/run.sh calibrate [animal ...]
uv run --with sapien python platforms/sapien/calibrate.py [animal ...]
```

## Results

All 91 cases pass in each simulator: every x2 case injures by its own cause and no x0.5 case injures. Readings over loads, MuJoCo 3.8 / Isaac Sim 6.0 (PhysX, CPU, TGS) / SAPIEN 3.0 (PhysX, CPU, TGS):

| Animal | drop x0.5 | drop x2 | press x0.5 | press x2 | pin x0.5 | pin x2 |
|---|---|---|---|---|---|---|
| alpaca | 0.78 / 0.81 / 0.84 | 0.78 / 0.84 / 0.86 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.99 / 0.99 | 0.97 / 0.98 / 1.00 |
| cow | 1.03 / 0.98 / 0.98 | 1.07 / 0.98 / 0.98 | 1.01 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.99 / 0.96 | 0.97 / 1.00 / 1.00 |
| deer | 1.02 / 0.94 / 0.95 | 0.98 / 0.96 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.99 / 0.99 | 0.98 / 0.99 / 1.00 |
| donkey | 1.02 / 0.94 / 0.92 | 1.00 / 0.95 / 0.89 | 1.01 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.98 / 0.99 | 0.97 / 0.99 / 1.00 |
| horse | 1.09 / 1.03 / 0.90 | 1.00 / 0.94 / 0.90 | 1.01 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.97 / 0.99 | 0.97 / 1.00 / 0.99 |
| stag | 0.92 / 0.85 / 0.82 | 0.87 / 0.94 / 0.86 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.99 / 0.99 | 0.94 / 1.00 / 1.00 |
| fox | 0.98 / 0.88 / 0.92 | 0.99 / 0.89 / 0.90 | 1.01 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.98 / 1.00 / 0.99 | 0.98 / 1.00 / 0.99 |
| husky | 0.92 / 0.92 / 0.89 | 0.93 / 0.95 / 0.91 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 0.98 / 1.00 | 0.98 / 1.00 / 1.00 |
| shibainu | 0.86 / 0.90 / 0.91 | 0.93 / 0.91 / 0.92 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 |
| wolf | 1.08 / 0.99 / 0.94 | 1.02 / 0.95 / 0.94 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 |
| chicken | 0.88 / 0.91 / 0.82 | 0.94 / 0.94 / 0.84 | 1.00 / 1.00 / 1.00 | 1.01 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 |
| rat | 0.81 / 0.86 / 0.88 | 0.88 / 0.91 / 0.90 | 1.01 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.98 / 1.02 / 0.99 | 0.97 / 1.02 / 1.00 |
| spider | 0.91 / 0.66 / 0.94 | 0.93 / 0.65 / 0.93 | 0.98 / 1.00 / 1.00 | 0.97 / 1.00 / 1.00 | 0.98 / 0.99 / 0.99 | 0.97 / 1.00 / 0.99 |

A stand reads 0 in each, and a press or pin its force to within 6%. A drop reads 78% to 109% of the cube's energy, but for the spider in Isaac Sim at 65%: the rest leaves as the cube's rebound and the animal's motion, which the simulators resolve differently. The spider is under 5 cm long and 2 cm tall, and the cube glances off its back: in Isaac Sim the cube keeps 28% of its energy, in SAPIEN 3%. Isaac's contact report matches the spider's change of momentum, so its reading is faithful to that glance.

## Simulator settings

- **MuJoCo:** contacts stiffened to `solref="2*timestep 1"`. With the default (0.02 s) a plate under a few hundred times its weight sinks into the animal and the press reads short. After `mj_step`, body velocities are those of the step's start: refresh them (`mj_kinematics`, `mj_comPos`, `mj_comVel`) before reading the state after the step.
- **PhysX:** contact offset 2% of the animal's smallest dimension and rest offset 0. The default 2 cm is larger than the spider. The contact report's impulse acts on `actor0`. PhysX reports each contact point's normal impulse alone, in Isaac Sim and SAPIEN both: friction is missing from their readings (MuJoCo's include it).
- **SAPIEN:** PhysX as in Isaac Sim, with its default material (friction 0.5, no restitution). A plate is a link on a prismatic joint whose drive damping holds its speed: a rigid body's linear damping is explicit, and at the rat's plate mass it stops the plate dead. Nothing sleeps, or a plate creeping at `PRESS_SPEED` would. The scene has no render system (`sapien.Scene([physx.PhysxCpuSystem()])`), so it needs no GPU. A contact's impulse acts on `bodies[0]`.
