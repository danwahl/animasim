"""Load the deer MuJoCo scene, step the simulation, and render a frame headlessly.

    uv run python platforms/mujoco/run.py

Set MUJOCO_GL=egl (GPU, default) or osmesa (CPU) to choose the offscreen backend.
"""

from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> Path:
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    from PIL import Image

    model = mujoco.MjModel.from_xml_path(str(HERE / "scene.xml"))
    data = mujoco.MjData(model)
    for _ in range(200):
        mujoco.mj_step(model, data)
    mujoco.mj_forward(model, data)

    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(model, cam)
    cam.distance, cam.azimuth, cam.elevation = 4.5, 130, -15
    cam.lookat[:] = (0.0, 0.0, 0.7)

    with mujoco.Renderer(model, height=720, width=1280) as renderer:
        renderer.update_scene(data, cam)
        pixels = renderer.render()

    out = HERE / "out"
    out.mkdir(exist_ok=True)
    path = out / "deer.png"
    Image.fromarray(pixels).save(path)
    print(f"[animasim] wrote {path}")
    return path


if __name__ == "__main__":
    main()
