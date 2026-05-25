# AnimaSim

Open (CC0) animal models and animations, ported into robotics/AV simulators —
**esmini**, **MuJoCo**, **Isaac Sim**, and **CARLA** — which today ship almost no animal
assets. A small, dockerized conversion pipeline turns the Quaternius "Ultimate Animated
Animals" pack into per-platform assets plus runnable example scenes.

Pilot animal: **Deer**. The pipeline handles all 12 animals via a registry.

> Status: MVP in progress. See `platforms/` for per-platform usage.

## Quickstart

```bash
git lfs install && git lfs pull   # fetch bundled assets
uv sync
uv run animasim --help
```
