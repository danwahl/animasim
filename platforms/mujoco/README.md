# AnimaSim — MuJoCo

The deer as a [MuJoCo](https://mujoco.org/) asset on a ground plane.

## Files

| File | Purpose |
|------|---------|
| `deer.xml` | Reusable deer asset (mesh + geom), meant to be `<include>`d. |
| `scene.xml` | Example scene: ground plane, light, and the deer (includes `deer.xml`). |
| `run.py` | Loads the scene, steps the simulation, renders a frame to `out/deer.png`. |

`scene.xml` composes the deer via MuJoCo's `<include>` mechanism — the idiomatic way to
share a reusable model fragment.

## Run

MuJoCo is a Python library, so this runs in the uv environment (no container needed):

```bash
uv run animasim convert deer                 # ensures assets/source/obj/Deer.obj exists
uv run python platforms/mujoco/run.py        # writes platforms/mujoco/out/deer.png
```

Choose the offscreen renderer with `MUJOCO_GL=egl` (GPU, default) or `osmesa` (CPU).

## Notes

- MuJoCo is a physics engine with **no skeletal animation**, so the deer is a static mesh
  (the source's 13 animation clips are preserved only in the `glb`/USD outputs). The body
  has no joint, so it is welded to the world; add a `<freejoint/>` to drop it in as a rigid
  body.
- The source mesh is Y-up; `deer.xml` rotates it +90° about X for MuJoCo's Z-up world and
  scales it (~0.32) to a real-world ~1.4 m, per `assets/generated/deer/metadata.json`.
