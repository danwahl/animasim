"""Validate a MuJoCo scene loads, steps, and (optionally) renders."""

from __future__ import annotations

import os
from pathlib import Path


def validate_mjcf(xml_path: Path, steps: int = 50, render: bool = False) -> tuple[bool, str]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(xml_path))
    data = mujoco.MjData(model)
    for _ in range(steps):
        mujoco.mj_step(model, data)
    msg = f"mjcf: loaded ({model.ngeom} geoms, {model.nmesh} meshes), stepped {steps}"
    if render:
        os.environ.setdefault("MUJOCO_GL", "egl")
        mujoco.mj_forward(model, data)
        with mujoco.Renderer(model) as renderer:
            renderer.update_scene(data)
            renderer.render()
        msg += ", rendered"
    return True, msg
